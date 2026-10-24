# Tool Block — MED Cleanup (SPEC-TBM)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** CD-6, CD-7, CD-8 (cross-ref WRK-8), CD-9, CD-10, CD-11, EH-1, EH-2, PERF-1, LOW-1..LOW-5
**Test file:** `tests/tui/test_tool_block_med_cleanup.py`
**Estimated tests:** 22
**Concept doc:** `docs/concept.md` v3.6 (FROZEN through 2026-05-11). All edits remain bug-fix-class.

---

## Summary

The 10 MED + 5 LOW findings against the tool block subsystem are individually small but together account for the second half of convergence criterion 4 (≤3 MED, 0 HIGH). SPEC-TBC has closed the 6 HIGHs (IMPLEMENTED, commit 509188324) and SPEC-WRK has closed CD-8 (IMPLEMENTED). This spec gets the MED count down to 1 (DEAD-1, a cosmetic deletion intentionally not gated) by addressing the remaining MEDs and LOWs in one consolidated PR. None require new contract surface; most are precision tightening.

---

## TBM-1 — Hint priority puts KIND-toggle ahead of contextual extras (closes CD-6)

### Problem

`tool_panel/_actions.py:918-963`. `_collect_hints` builds contextual chips via sequential `contextual.append()` / `contextual.insert(0, ...)` calls. The current append order produces `[e, o, u, E]` as the base list before `t`/`T` are inserted at index 0/1 by a later conditional. When the `t`/`T` branch is not taken (non-error, no next_kind_label), the remaining `e/o/u/E` occupy the leading positions, pushing `t` off-screen on narrow widths once density chips are added. The `docs/concept.md` §Hint pipeline **Hint priority order** list (line 881) ranks KIND-specific affordances (level 3, `[t]`/`[T]`) above density/view controls (level 4) and generic extras; the `e/o/u/E` extras are generic/contextual extras that fall after level 3.

### Fix

Restructure the `rs is not None` block so `t`/`T` are appended to `contextual` before `e/o/u/E`. Replace the `contextual.insert(0, ...)` calls for `t` and `T` with direct appends that run before the `e/o/u/E` appends:

```python
# KO-4 / ML-3: KIND cycle hint first — must precede e/o/u/E appends.
if not _block_streaming and not self._is_error():
    _view = (
        getattr(self, "_view_state", None)
        or (getattr(self, "_lookup_view_state", lambda: None))()
    )
    _current_kind = getattr(_view, "user_kind_override", None) if _view else None
    _next_kind_label = getattr(self, "_next_kind_label", None)
    if _next_kind_label is not None:
        contextual.append(("t", f"as {_next_kind_label(_current_kind)}"))
        if _current_kind is not None:
            contextual.append(("T", "auto"))  # ML-2: revert hint when override active

# e/o/u/E follow KIND hints
if has_copy_err and "copy_err" not in visible_action_kinds:
    contextual.append(("e", "stderr"))
...
```

All appends for `t`, `T`, `e`, `o`, `u`, `E` remain inside the `if rs is not None:` block (variables like `has_copy_err` are in scope there). The `contextual.insert(0, ("r", "retry"))` call for error-state retry is unchanged — it runs before the `t`/`T` block (which is guarded by `not self._is_error()`), so the two paths are mutually exclusive and retry priority is preserved.

Remove the now-redundant `contextual.insert(0, ("t", ...))` and `contextual.insert(1, ("T", ...))` calls from the end of the `rs is not None` block.

### Tests (2)

- `test_hint_order_t_before_e_o_u` — asserts that in a non-error non-streaming block with a next_kind_label, the `t` chip appears earlier in the contextual list than any of `e`/`o`/`u`/`E`
- `test_hint_order_retry_first_when_present` — asserts that in an error block (where `_is_error()` is True), `r` is at index 0 of contextual and `t` does not appear (error and KIND-cycle paths are mutually exclusive)

---

## TBM-2 — Streaming sniff buffer capped at 512 bytes (closes CD-7)

### Problem

`services/tools.py:1555-1577` (`_run_sniff_buffer`). `view._sniff_buffer += chunk` accumulates every streaming chunk before the `_MIN_HINT_PREFIX_BYTES` (= 8) threshold check. A tool emitting megabytes of leading whitespace causes the buffer to grow unbounded; `lstrip()` on a 5 MB string is O(n).

### Fix

Add a module-level cap constant and early-return guard at the top of `_run_sniff_buffer`. Keep `_run_sniff_buffer` as an instance method (existing calling convention unchanged):

```python
_SNIFF_BUFFER_CAP = 512  # module-level constant; _MIN_HINT_PREFIX_BYTES is a class-level int on the same service

def _run_sniff_buffer(self, view: "ToolCallViewState", chunk: str) -> None:
    """Accumulate sniff buffer; fire streaming_kind_hint once at threshold."""
    if view._sniff_buffer is None:
        return  # already fired or cleared
    if len(view._sniff_buffer) >= _SNIFF_BUFFER_CAP:
        # Buffer at cap without threshold reached; discard and suppress hint.
        view._sniff_buffer = None
        return
    view._sniff_buffer += chunk
    if len(view._sniff_buffer) > _SNIFF_BUFFER_CAP:
        view._sniff_buffer = view._sniff_buffer[:_SNIFF_BUFFER_CAP]
    if len(view._sniff_buffer.lstrip()) < self._MIN_HINT_PREFIX_BYTES:
        return
    # existing hint-dispatch logic (lstrip + REGISTRY walk) unchanged from here
    buf = view._sniff_buffer.lstrip()[:256]
    view._sniff_buffer = None
    ...
```

When the buffer reaches 512 bytes without the lstrip threshold being met, set `view._sniff_buffer = None` (the existing sentinel for "already fired") and return without emitting a hint — identical effect to the threshold-never-reached path already handled by the `None` sentinel.

### Tests (3)

- `test_sniff_buffer_caps_at_512_bytes` — asserts that after 513 bytes of whitespace-only chunks, `view._sniff_buffer` is `None` and no `streaming_kind_hint` was emitted
- `test_sniff_buffer_emits_none_hint_when_threshold_not_reached` — asserts that 512 bytes of whitespace-only chunks produce no `streaming_kind_hint` axis write (hint suppressed, not None emitted as a value)
- `test_sniff_buffer_lstrip_correctness_below_cap` — asserts that a 400-byte buffer with 10 bytes of non-whitespace content at the end correctly fires the hint dispatcher (lstrip threshold met within cap)

---

## TBM-3 — `T` revert lifts streaming hint clear into helper (closes CD-9)

### Problem

`tool_panel/_actions.py:1302-1317`. `action_kind_revert` clears `streaming_kind_hint` via `set_axis` (line 1314), then calls `set_user_kind_override(view, None, ...)` (line 1315), then calls `force_renderer(None)` (line 1316) which performs another `set_axis(view, "streaming_kind_hint", None)` guard at line 1170–1171. The double clear is idempotent today but the duplicated guard invites SK-2 contract drift (defensive-clear pattern at `docs/concept.md` line 497) in future refactors.

Note: SPEC-TBC TBC-6 is IMPLEMENTED (commit 509188324). The `set_user_kind_override` helper already exists at `services/tools.py:188-215`. `AxisName` does not include `user_override` (the freeze blocks adding new axis values); the write goes through the helper, not `set_axis`. `docs/concept.md` SK-2 note (line 497) describes the defensive clear pattern: header clears `streaming_kind_hint` on the `"state"` axis transition into terminal states to guard against late axis-write races.

### Fix

Add a private helper method `_clear_streaming_kind_hint` to the mixin that owns `action_kind_revert`. Route both call sites through it:

```python
def _clear_streaming_kind_hint(self, view: "ToolCallViewState") -> None:
    """Single tear-down site for streaming_kind_hint axis. SK-2 contract.

    Use set_axis so watchers fire and the hint clear is observable before
    any subsequent state write.
    """
    from hermes_cli.tui.services.tools import set_axis
    if getattr(view, "streaming_kind_hint", None) is not None:
        set_axis(view, "streaming_kind_hint", None)
```

Replace the inline `if getattr(view, "streaming_kind_hint", None) is not None: set_axis(...)` guard in `action_kind_revert` (line 1313–1314) with `self._clear_streaming_kind_hint(view)`.

Remove the duplicate inline guard from `force_renderer` (lines 1170–1171) and replace with `self._clear_streaming_kind_hint(view)`.

No change to `AxisName`, no new axis value, no dependency outstanding.

### Tests (2)

- `test_clear_streaming_kind_hint_helper_is_single_callsite` — static AST check that `set_axis` is called with `"streaming_kind_hint"` in exactly one function in `_actions.py` (the helper body), and neither `action_kind_revert` nor `force_renderer` contain an inline `set_axis(... "streaming_kind_hint" ...)` call
- `test_action_kind_revert_clears_hint_exactly_once` — calls `action_kind_revert` via `_FakeToolPanel` with a view that has `streaming_kind_hint` set; asserts `set_axis` was called with `"streaming_kind_hint"` exactly once, not twice

---

## TBM-4 — `_set_view_state` recursion guard (closes CD-10)

### Problem

`services/tools.py:324-341` (`_set_view_state`). The `_state_lock` is an `RLock`, which allows recursive entry on the same thread. If a watcher registered via `register_axis_watcher` calls back into `_set_view_state` during the `set_axis(view, "state", new)` dispatch (line 338), the same hint-clear and broker fire execute twice. Plan broker is idempotent today, but the RLock mask makes this a latent correctness footgun.

### Fix

Add a module-level `threading.local()` and a depth counter around the function body. Place `_set_view_state_local` at module scope alongside other module-level state:

```python
_set_view_state_local = threading.local()
```

Wrap the existing `_set_view_state` body:

```python
def _set_view_state(self, view: "ToolCallViewState", new: "ToolCallState") -> None:
    """Single choke-point for all view state changes. Thread-safe via RLock.

    Watchers must not call _set_view_state re-entrantly. Recursion is
    rejected with a WARNING log.
    """
    depth = getattr(_set_view_state_local, "depth", 0)
    if depth >= 1:
        logger.warning(
            "_set_view_state: recursive entry detected; rejecting write to %s", new
        )
        return
    _set_view_state_local.depth = depth + 1
    try:
        with self._state_lock:
            # existing body unchanged
            ...
    finally:
        _set_view_state_local.depth = depth
```

`threading` is already imported in `services/tools.py`.

### Tests (2)

- `test_set_view_state_rejects_recursive_entry` — wires a watcher that calls `_set_view_state` again; asserts only one `set_axis("state", ...)` call fires (the outer), not two
- `test_set_view_state_recursive_entry_logs_warning` — same setup; asserts `logger.warning` is called with a message containing `"recursive entry detected"`

---

## TBM-5 — `apply_layout` queues replay when `_view_state` is None (closes CD-11)

### Problem

`tool_panel/_core.py:394-420` (`_apply_layout`). `vs = self._view_state or self._lookup_view_state()` at line 411 returns `None` during early mount before the service has wired `view._view_state`. When `vs` is `None`, the `set_axis(vs, "density", ...)` call at line 414 is silently skipped; the tier is committed to the widget CSS class but never published on the axis bus. Watchers (header chip refresh, hint pipeline) miss the transition.

### Fix

Add a `_pending_layout_decisions: list[LayoutDecision] = []` instance attribute (initialised in `__init__`) on `ToolPanel`. Modify `_apply_layout` to queue the decision when `vs` is `None`. Add a new method `_replay_pending_layout(vs)` that the service calls immediately after wiring `_view_state` for the first time:

The current `_apply_layout` body already has the structure: axis-bus write (guarded by `if vs is not None:`) then CSS-class mutation (always runs). The fix changes the guarded axis-bus block to queue when `vs` is None, without adding a `return` that would skip the CSS mutation:

```python
# In __init__:
self._pending_layout_decisions: list[LayoutDecision] = []

def _apply_layout(self, decision: LayoutDecision) -> None:
    ...  # existing thread-id guard unchanged

    # 1. Axis-bus write FIRST — deferred if view-state not yet wired.
    vs = self._view_state or self._lookup_view_state()
    if vs is None:
        self._pending_layout_decisions.append(decision)
        # do NOT return here — CSS mutation below must still fire
    else:
        self._publish_layout_axis(vs, decision)  # extracted from existing body

    # SLR-1: CSS tier class mutation continues unchanged (lines 422+)
    ...

def _replay_pending_layout(self, vs: "ToolCallViewState") -> None:
    """Called by service after first _view_state assignment.

    Replays any _apply_layout calls that arrived before view-state was wired.
    CSS-class mutations already fired at queue time; only the axis-bus write
    is replayed.
    """
    while self._pending_layout_decisions:
        decision = self._pending_layout_decisions.pop(0)
        self._publish_layout_axis(vs, decision)
```

`_publish_layout_axis` is a private helper extracted from the existing `_apply_layout` body performing only the `set_axis("density", ...)` + `density_reason` write (lines 413–420). The CSS-class mutation (SLR-1 tier toggle, lines 422–428) and flash logic remain in `_apply_layout` and fire regardless of whether `vs` is `None`.

The service (`services/tools.py`) calls `panel._replay_pending_layout(vs)` immediately after assigning `panel._view_state = vs` for the first time.

### Tests (3)

- `test_apply_layout_queues_when_view_state_missing` — calls `_apply_layout` with `_view_state = None`; asserts `_pending_layout_decisions` has one entry and `set_axis` was not called
- `test_replay_pending_layout_replays_queued_decisions` — calls `_apply_layout` twice with None view-state, then calls `_replay_pending_layout(vs)`; asserts `set_axis` was called twice with `"density"`
- `test_axis_bus_eventually_consistent_after_late_attach` — end-to-end: decision queued before wiring, `_replay_pending_layout` fires, asserts view-state density axis equals the queued tier

---

## TBM-6 — `pick_renderer` streaming branch O(1) lookup (closes PERF-1)

### Problem

`body_renderers/__init__.py:149-156`. The streaming branch loops through `REGISTRY` (17 entries) calling `accepts(phase, density)` + `can_render(cls_result, payload)` for every streamed chunk. Each streaming renderer's `can_render` simply checks `payload.category == ToolCategory.X` (one renderer per category). The O(n) walk per chunk is unnecessary given this one-to-one mapping.

### Fix

Build a `category → renderer class` map at module import time. Each streaming renderer's `can_render` already encodes exactly one category; probe them all once at import. There is no `is_streaming` or `streaming_category` attribute on `BodyRenderer` subclasses — the map is built by calling `can_render` with a sentinel `ClassificationResult` and a synthetic `ToolPayload` for each known `ToolCategory`:

```python
from hermes_cli.tui.tool_category import ToolCategory as _TC

def _build_streaming_lookup() -> "dict[_TC, type[BodyRenderer]]":
    """Build category→renderer map for the streaming branch.

    Calls each REGISTRY entry's can_render with a synthetic payload
    to discover which category it handles. Streaming-tier renderers
    each claim exactly one category; Phase-C renderers return False.
    """
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    _sentinel = ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
    result: "dict[_TC, type[BodyRenderer]]" = {}
    for cls in REGISTRY:
        for cat in _TC:
            class _FakePayload:
                category = cat
            if cls.can_render(_sentinel, _FakePayload()):  # type: ignore[arg-type]
                if cat in result:
                    raise RuntimeError(f"duplicate streaming renderer for {cat}")  # import-time integrity check
                result[cat] = cls
                break
    return result

_STREAMING_RENDERER_BY_CATEGORY: "dict[_TC, type[BodyRenderer]]" = _build_streaming_lookup()
```

In `pick_renderer`, replace the streaming O(n) walk with a dict lookup, keeping the linear walk as fallback for unmapped categories:

```python
if phase in _STREAMING_PHASES:
    cls = _STREAMING_RENDERER_BY_CATEGORY.get(payload.category)
    if cls is not None and cls.accepts(phase, density):
        return cls
    # fallback: linear walk for any category not in the map
    for r in REGISTRY:
        if not r.accepts(phase, density):
            continue
        if r.can_render(cls_result, payload):
            return r
    return PlainBodyRenderer
```

`pick_renderer`'s existing public signature (`cls_result, payload, *, phase, density, user_kind_override`) is unchanged.

### Tests (2)

- `test_streaming_renderer_lookup_is_o1_for_known_categories` — asserts that `_STREAMING_RENDERER_BY_CATEGORY` has one entry per streaming-tier `ToolCategory` and that `pick_renderer` returns the correct renderer class without entering the linear walk (verify by temporarily replacing `REGISTRY` with an empty list; the dict-path must still return a result for a known category)
- `test_streaming_renderer_falls_back_to_linear_walk_for_unknown_categories` — passes a payload with a synthetic category absent from `_STREAMING_RENDERER_BY_CATEGORY`; asserts the linear walk executes and returns `PlainBodyRenderer`

---

## TBM-7 — `action_edit_cmd` logs on exception (closes EH-1)

### Problem

`tool_panel/_actions.py:490-491`. The outer `except Exception:  # noqa: bare-except` at line 490 flashes "edit unavailable" to the user but writes nothing to the log — a silent swallow violating the project exception discipline rule.

### Fix

```python
except Exception:
    _log.exception("action_edit_cmd failed")
    self._flash_header("edit unavailable")
```

`_log` already exists in `_actions.py`.

### Tests (1)

- `test_action_edit_cmd_logs_on_exception` — patches the `inp = self.app.query_one(...)` path to raise; asserts `_log.exception` was called with a message containing `"action_edit_cmd"` and `self._flash_header` was called with `"edit unavailable"`

---

## TBM-8 — `action_copy_ansi/_html` outdated comment removed (closes EH-2)

### Problem

`tool_panel/_actions.py:584, 613`. The `except` blocks in `action_copy_ansi` (line 584) and `action_copy_html` (line 613) carry the inline comment `# CopyableRichLog not yet mounted; falls back to action_copy_body()`. This is misleading: `action_copy_html` does not fall back to `action_copy_body()` — it flashes a warning instead (line 616). The comment describes `action_copy_ansi`'s behaviour but not `action_copy_html`'s, and in both cases the fallback is visible from the subsequent `if not all_rich:` branch without needing the comment.

### Fix

Remove the trailing comment from both `except` lines:

- Line 584: change `except Exception:  # CopyableRichLog not yet mounted; falls back to action_copy_body()` to `except Exception:  # CopyableRichLog not yet mounted`
- Line 613: change `except Exception:  # CopyableRichLog not yet mounted; falls back to action_copy_body()` to `except Exception:  # CopyableRichLog not yet mounted`

### Tests (0)

(Cosmetic comment fix — no test added.)

---

## TBM-9 — LOW cleanups (LOW-1..LOW-5)

### LOW-1 — `_SKELETON_PULSE_S` documentation

`tool_blocks/_streaming.py:54-64`. Add an inline comment on the `_SKELETON_PULSE_S` constant (or the `os.getenv` block that produces it) referencing `docs/concept.md` §perception-budgets table, motion channel, cadence row. Exact text: `# concept.md §perception-budgets: motion channel, streaming cadence row`.

### LOW-2 — `BodyRenderer.summary_line` kwargs

`body_renderers/base.py:103-111`. The base `summary_line` implementation silently ignores `density` and `cls_result` kwargs. Add a comment on the base method: `# Subclasses may use density and cls_result; base is intentionally generic.`

### LOW-3 — `on_key` / `on_click` / `on_mouse_scroll_*` density.value guarded

`tool_panel/_core.py:508, 528, 546, 564`. Each event handler calls `self.density.value` directly. `self.density` is a `reactive[DensityTier]` with default `DensityTier.DEFAULT`, but during the brief window before `on_mount` completes the reactive may still be the uninitialized sentinel. Replace each bare `self.density.value` with `getattr(self.density, "value", "default")` in `on_key`, `on_click`, `on_mouse_scroll_up`, and `on_mouse_scroll_down`.

### LOW-4 — `_register_header_hint_watcher` warns on missing attr

`services/tools.py:1546-1553`. When `attach_stream_axis_watcher` is absent on the header widget (the `hasattr` check at line 1550 returns `False`), the function silently returns with no log — a real type-mismatch would be invisible. Add a `logger.warning` on the missing-attr path so that misrouted header types surface immediately:

```python
if header is not None and hasattr(header, "attach_stream_axis_watcher"):
    header.attach_stream_axis_watcher(view)
elif header is not None:
    logger.warning(
        "_register_header_hint_watcher: header %r missing attach_stream_axis_watcher",
        type(header).__name__,
    )
```

The existing `except Exception: logger.debug(...)` for call-failure on line 1552–1553 is unchanged.

### LOW-5 — Hint render-form 18-char cap invariant test

`docs/concept.md` §microcopy contract clause 3 specifies a 14-character label cap per chip. Rendered chip form is `[X] label` — bracket pair + key (1 char) + `] ` = 4 chars overhead — so the full rendered string must be ≤ 18 characters. Add an invariant test asserting every rendered chip tuple from `_collect_hints()` has `len(key) + len(label) + 4 ≤ 18` (i.e. label ≤ 14 chars). The test name reflects the 18-char rendered bound.

### Tests (5)

- `test_skeleton_pulse_constant_documented` — asserts the source text of `tool_blocks/_streaming.py` contains the string `"concept.md §perception-budgets"` near the `_SKELETON_PULSE_S` definition
- `test_summary_line_base_implementation_carries_todo` — asserts `BodyRenderer.summary_line.__doc__` or the source contains the string `"Subclasses may use density"`
- `test_on_key_handles_unset_density_reactive` — calls `on_key` on a `_FakeToolPanel` where `density` is a plain object without `.value`; asserts no `AttributeError` is raised
- `test_register_header_hint_watcher_warns_on_missing_attr` — calls `_register_header_hint_watcher` with a header object that lacks `attach_stream_axis_watcher`; asserts `logger.warning` was called with a message containing `"missing attach_stream_axis_watcher"`
- `test_il_chip_render_form_under_18_chars` (added to test_invariants.py) — calls `_collect_hints()` under multiple state combinations; asserts every `(key, label)` pair satisfies `len(key) + len(label) + 4 ≤ 18`

---

## TBM-10 — Concept doc 2026-05-02 changelog amendment

Append to the v3.6 changelog block (already added in SPEC-TBC):

```
- 2026-05-02 (bug-fix): hint priority order corrected so [t]/[T] precede e/o/u/E
  contextual extras within the KIND-specific bucket. (TBM-1)
- 2026-05-02 (bug-fix): streaming kind hint clear consolidated into single
  _clear_streaming_kind_hint helper; SK-2 contract reaffirmed. (TBM-3)
- 2026-05-02 (note): _set_view_state now rejects recursive entry with WARNING.
  Watchers must not re-enter the choke-point. (TBM-4)
```

### Tests (1)

- `test_concept_doc_changelog_amendments_present` — reads `docs/concept.md` and asserts all three changelog bullet strings from TBM-10 are present in the file

---

## Implementation order

1. **TBM-7 + TBM-8 + TBM-9** first — small, parallel, no dependencies.
2. **TBM-1** — hint reorder; visible UX win.
3. **TBM-2 + TBM-6** — perf fixes; verify with regression tests.
4. **TBM-3** — no outstanding dependency (SPEC-TBC TBC-6 is already IMPLEMENTED; `set_user_kind_override` helper exists at `services/tools.py:188`).
5. **TBM-4 + TBM-5** — concurrency tightening.
6. **TBM-10** last.

---

## Test file layout

```python
# tests/tui/test_tool_block_med_cleanup.py

class TestHintOrder: ...               # 2   TBM-1
class TestSniffBufferCap: ...          # 3   TBM-2
class TestClearStreamingHint: ...      # 2   TBM-3
class TestSetViewStateRecursion: ...   # 2   TBM-4
class TestApplyLayoutQueue: ...        # 3   TBM-5
class TestStreamingRendererLookup: ... # 2   TBM-6
class TestActionEditLogging: ...       # 1   TBM-7
class TestLowCleanups: ...             # 5   TBM-9 (all 5 tests, including density guard)
class TestConceptDocAmendments: ...    # 1   TBM-10
# Total: 21

# tests/tui/test_invariants.py (extension)
class TestChipRenderForm: ...          # 1   TBM-9 / LOW-5
# Total: 1

# Grand total: 22
```

Tests use `_FakeViewState` / `_FakeToolPanel` for axis-bus paths; rendering tests mount minimal Pilot.

---

## Convergence impact

The audit listed 10 MED findings: DEAD-1, EH-1, EH-2, CD-6, CD-7, CD-8, CD-9, CD-10, CD-11, PERF-1. This spec closes EH-1, EH-2, CD-6, CD-7, CD-9, CD-10, CD-11, PERF-1 (8 items). CD-8 is closed by SPEC-WRK. DEAD-1 (ToolCallHeader dead code) remains — it is a cosmetic deletion and intentionally not gated. After this spec lands the MED count is 1 (DEAD-1), which is ≤3. Combined with SPEC-TBC's HIGH closures, criterion 4 of the convergence definition flips green; after 14 consecutive days of green CI, the convergence plan can be closed per `.claude/CLAUDE.md`.
