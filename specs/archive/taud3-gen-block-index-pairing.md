# TAUD-3 — Gen-Block Index Pairing Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** CORE-3
**Test file:** `tests/tui/test_tool_view_gen_pairing.py`
**Estimated tests:** 5

---

## Summary

`_pop_pending_gen_for(tool_name)` iterates `_tool_views_by_gen_index` in insertion order and picks the oldest matching view. When the model emits two GENERATED blocks for the same tool name back-to-back, the first arriving `tool_call_use` event is mis-paired to the OLDER view even when its `gen_index` belongs to the NEWER one. There is no concept clause pinning FIFO-by-gen_index. The `gen_index` (`idx`) is available at gen-phase time (in `_on_tool_gen_start`) and can be forwarded to `start_tool_call` via a side-channel maintained in the CLI class.

---

## CORE-3 — Route `gen_index` through start_tool_call → `_pop_pending_gen_for`

### Problem

`services/tools.py:816-821`:

```python
def _pop_pending_gen_for(self, tool_name: str) -> "ToolCallViewState | None":
    for gen_index, view in list(self._tool_views_by_gen_index.items()):
        if view.tool_name == tool_name and view.state == ToolCallState.GENERATED:
            del self._tool_views_by_gen_index[gen_index]
            return view
    return None
```

The `gen_index` is available during the gen phase (passed as `idx` to `_on_tool_gen_start` in `cli.py:11160`) but is not forwarded to `start_tool_call`. As a result, when two GENERATED views exist for the same tool name, FIFO selection can pair the wrong view.

### Fix

**Step 1 — `_pop_pending_gen_for` (`services/tools.py:816`)**

Add an optional `gen_index` parameter. Prefer exact match; fall back to FIFO when `gen_index` is `None`.

```python
def _pop_pending_gen_for(
    self, tool_name: str, gen_index: int | None = None
) -> "ToolCallViewState | None":
    if gen_index is not None:
        # Exact match only — do NOT fall back to FIFO when caller knows the index.
        view = self._tool_views_by_gen_index.get(gen_index)
        if view is not None and view.tool_name == tool_name and view.state == ToolCallState.GENERATED:
            del self._tool_views_by_gen_index[gen_index]
            return view
        return None
    # FIFO fallback (only when gen_index is None / unknown)
    for gi, view in list(self._tool_views_by_gen_index.items()):
        if view.tool_name == tool_name and view.state == ToolCallState.GENERATED:
            del self._tool_views_by_gen_index[gi]
            return view
    return None
```

**Step 2 — `start_tool_call` (`services/tools.py:901`, `app.py:2349`)**

Add `gen_index: int | None = None` to both the service method and the `HermesApp` passthrough wrapper. Forward to `_pop_pending_gen_for`.

`services/tools.py:901` updated signature:
```python
def start_tool_call(
    self, tool_call_id: str, tool_name: str, args: "dict[str, Any]",
    gen_index: int | None = None,
) -> None:
```

`services/tools.py:924` updated call site:
```python
gen_view = self._pop_pending_gen_for(tool_name, gen_index=gen_index)
```

`app.py:2349` updated passthrough:
```python
def start_tool_call(
    self, tool_call_id: str, tool_name: str, args: "Any",
    gen_index: int | None = None,
) -> None:
    return self._svc_tools.start_tool_call(tool_call_id, tool_name, args, gen_index=gen_index)
```

**Step 3 — CLI side-channel (`cli.py`)**

`_on_tool_gen_start` (`cli.py:11160`) receives `idx: int` (the gen_index) and `tool_name`. `_on_tool_start` (`cli.py:11291`) receives `tool_call_id` and `tool_name` but not `gen_index`, because `tool_start_callback` in `run_agent.py:10158` calls `self.tool_start_callback(tc.id, name, args)` with no index.

Add a `_pending_gen_index: dict[str, collections.deque[int]]` attribute to the CLI handler class (initialized in `__init__`). In `_on_tool_gen_start`, push `idx` onto `_pending_gen_index[tool_name]`. In `_on_tool_start`, pop the oldest entry for that tool name (FIFO-consistent with gen order) and pass it to `start_tool_call`:

```python
# In __init__ (alongside _pending_gen_queue at cli.py:2500):
self._pending_gen_index: dict[str, collections.deque[int]] = {}

# In _on_tool_gen_start (cli.py:11160), AFTER the `tui is None: return` guard
# so PT-mode runs do not accumulate unconsumed entries:
self._pending_gen_index.setdefault(tool_name, collections.deque()).append(idx)

# In _on_tool_start (cli.py:11291), replace the call at line 11314:
gen_idx = None
queue = self._pending_gen_index.get(function_name)
if queue:
    gen_idx = queue.popleft()
    if not queue:
        del self._pending_gen_index[function_name]
tui.call_from_thread(tui.start_tool_call, tool_call_id, function_name, args_dict, gen_idx)
```

`collections` is already in the standard library; add `import collections` if not already present at the top of `cli.py`.

### Behavior table

`_pop_pending_gen_for` return value:

| Pending views | `gen_index` arg | `tool_name` arg | Returns |
|---|---|---|---|
| `{gi=0: A, gi=1: A}` | `1` | `A` | view at gi=1 (exact match) |
| `{gi=0: A, gi=1: A}` | `0` | `A` | view at gi=0 (exact match) |
| `{gi=0: A}` | `None` | `A` | view at gi=0 (FIFO fallback) |
| `{gi=0: A, gi=1: A}` | `2` | `A` | `None` (exact miss, FIFO skipped when gi given but absent) |
| `{gi=0: B}` | `0` | `A` | `None` (tool name mismatch) |
| `{gi=0: A}` (state=COMPLETING) | `0` | `A` | `None` (wrong state) |

Note: row 4 returns `None`; `start_tool_call` then opens a new block as it does today when no gen view matches.

### Tests (5)

- `test_pop_pending_exact_gen_index_match` — build two `ToolCallViewState` stubs (tool=`bash`, state=`GENERATED`, gi=0 and gi=1) in `_tool_views_by_gen_index`; call `_pop_pending_gen_for("bash", gen_index=1)`; assert returned view has `gen_index=1` and dict no longer contains key 1.
- `test_pop_pending_fifo_fallback_when_no_index` — same two stubs; call `_pop_pending_gen_for("bash", gen_index=None)`; assert returned view has `gen_index=0` (oldest) and key 0 is removed.
- `test_pop_pending_no_match_returns_none` — one stub at gi=0 for tool `bash`; call with `gen_index=2`; assert `None` returned and dict unchanged.
- `test_pop_pending_wrong_tool_name_skipped` — stub at gi=0 for tool `write_file`; call `_pop_pending_gen_for("bash", gen_index=0)`; assert `None` returned and dict unchanged.
- `test_pop_pending_state_filter` — stub at gi=0 for tool `bash` with state `ToolCallState.COMPLETING`; call `_pop_pending_gen_for("bash", gen_index=0)`; assert `None` returned.

### Concept changelog (allowed during freeze as factual correction)

Add one-line entry to `docs/concept.md`:

> v3.6.1 (2026-05-12): Clarify §B — `_pop_pending_gen_for` prefers exact `gen_index` match before FIFO fallback. Multi-gen-block sequences for the same tool name are paired by index, not insertion order.

---

## Implementation order

1. **CORE-3 Step 1** — `_pop_pending_gen_for` signature change (`services/tools.py:816`). Pure additive; no callers broken because `gen_index` defaults to `None` and FIFO path is unchanged.
2. **CORE-3 Step 2** — `start_tool_call` signature change (`services/tools.py:901`) and forwarding call at line 924; then `app.py:2349` passthrough update. Both are additive (default `None`); existing `cli.py` caller at line 11314 continues to work without change until Step 3.
3. **CORE-3 Step 3** — CLI side-channel in `cli.py`: add `_pending_gen_index` dict, populate in `_on_tool_gen_start`, consume in `_on_tool_start`. This is the only step that changes observable call-site behavior.

---

## Test file layout

```python
# tests/tui/test_tool_view_gen_pairing.py

class TestPopPendingGenFor:  # 5 tests
    # All tests construct a ToolRenderingService (or minimal stub with
    # _tool_views_by_gen_index dict) directly — no full app mount needed.
    # Use types.SimpleNamespace or MagicMock(spec=ToolCallViewState) for view stubs.
    def test_pop_pending_exact_gen_index_match(self): ...
    def test_pop_pending_fifo_fallback_when_no_index(self): ...
    def test_pop_pending_no_match_returns_none(self): ...
    def test_pop_pending_wrong_tool_name_skipped(self): ...
    def test_pop_pending_state_filter(self): ...

# Total: 5 tests
```

All tests operate on `_tool_views_by_gen_index` directly via `types.SimpleNamespace` stubs. No full app runs required.
