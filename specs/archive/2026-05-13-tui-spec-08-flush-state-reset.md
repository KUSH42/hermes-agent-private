# TUI Spec 08 — `flush()` state reset hardening + state-machine recovery

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (STR-7, STR-11, STR-20)
**Severity:** MED
**Test file:** `tests/tui/test_flush_state_reset.py`
**Estimated tests:** 6

---

## Summary

`ResponseFlowEngine.flush()` clears some cross-turn state but not all, and `_route_partial`'s exception handler leaves `_state` inconsistent after a partial-feed failure. This spec adds the five missing resets to `flush()` and tightens `_route_partial` to reset `_state` in its exception branch, guarded by a new `TestILFLUSH1` AST invariant gate.

---

## STR-7 / STR-20 — `flush()` leaks 5 state fields

### Problem

`response_flow.py:1854-1858` resets `_guard_last_plain`, `_guard_tracking`, `_dup_body_ring`, `_last_prose_plain`. Five fields that affect line-level parsing are not reset:

- `_section_rule_pending_blank` (bool, init `False`, line 830) — controls blank-line-before-rule gate; a True value from turn N causes turn N+1 to suppress its first `"---"` line.
- `_prev_raw` (str, init `""`, line 788) — prior raw line used by the indented-code blank-line gate; a non-empty value from turn N causes turn N+1 to misclassify the first fence open.
- `_pending_code_intro` (bool, init `False`, line 789) — suppresses intro labels consumed by the next fence; leaks ghost "intro" state into the next turn.
- `_list_cont_indent` (str, init `""`, line 791) — indentation level for list-continuation; non-empty value causes turn N+1 to misclassify leading-space lines.
- `_first_fence_in_turn` (bool, init `True`, line 779) — gate for D5 fence-open entrance cue; `False` from turn N suppresses the entrance cue on turn N+1's first fence.

`reset_first_fence_for_turn()` (line 1784) exists explicitly for per-turn re-use but is never called from `flush()`.

### Fix

Append to the trailing reset block in `flush()` (after line 1858, before the method ends):

```python
# STR-7/STR-20: reset per-line parser state that is not cleared above
self._section_rule_pending_blank = False
self._prev_raw = ""
self._pending_code_intro = False
self._list_cont_indent = ""
self._first_fence_in_turn = True
# Note: do NOT replace the direct assignment above with only
# reset_first_fence_for_turn() — ILFLUSH-1 gate requires the
# literal assignment to be present in this method body.
self.reset_first_fence_for_turn()  # belt-and-braces in case logic moves
```

**Placement note:** `flush()` has an early-return guard at lines 1796-1798 (`if self._detached: return`). The new resets go after line 1858, which is already after the guard — a detached engine exits before reaching them. Re-use of a detached engine is explicitly out of scope; `_detached` is a terminal flag set when the panel is destroyed and is never cleared.

The direct assignment and the call are both intentional: the assignment satisfies the ILFLUSH-1 AST gate; the call remains correct if `reset_first_fence_for_turn()` acquires additional logic later.

### Behavior table

| Field | Default | After flush() |
|---|---|---|
| `_section_rule_pending_blank` | `False` | `False` |
| `_prev_raw` | `""` | `""` |
| `_pending_code_intro` | `False` | `False` |
| `_list_cont_indent` | `""` | `""` |
| `_first_fence_in_turn` | `True` | `True` |

### Tests (5)

Each test constructs a `ResponseFlowEngine` against a minimal stub panel (a `types.SimpleNamespace` with `current_prose_log`, `app`, `call_after_refresh`, and a mock `CopyableRichLog`). To avoid blowing up in the early `flush()` body, set `engine._detached = False`, `engine._partial = ""`, `engine._state = "NORMAL"`, `engine._active_block = None`, `engine._math_lines = []`, `engine._block_buf` as a stub with a no-op `flush()`, and ensure `_flush_pending_heading`, `_flush_code_fence_buffer`, `_drain_cite_partial`, `_render_footnote_section`, `_mount_sources_bar` either exist or are patched out. The simplest approach: patch `ResponseFlowEngine.flush` to call the base implementation but first configure engine state via direct attribute writes before patching. Alternatively, call the real `flush()` on a fully initialised engine where `__init__` ran successfully — set the dirty field AFTER `__init__`.

- `test_section_rule_pending_blank_cleared` — after `__init__`, set `engine._section_rule_pending_blank = True`, call `flush()`, assert `engine._section_rule_pending_blank is False`.
- `test_prev_raw_cleared` — after `__init__`, set `engine._prev_raw = "```py"`, call `flush()`, assert `engine._prev_raw == ""`.
- `test_pending_code_intro_cleared` — after `__init__`, set `engine._pending_code_intro = True`, call `flush()`, assert `engine._pending_code_intro is False`.
- `test_list_cont_indent_cleared` — after `__init__`, set `engine._list_cont_indent = "    "`, call `flush()`, assert `engine._list_cont_indent == ""`.
- `test_first_fence_in_turn_reset` — after `__init__`, set `engine._first_fence_in_turn = False`, call `flush()`, assert `engine._first_fence_in_turn is True`.

---

## STR-11 — `_route_partial` exception handler leaves `_state` stale

### Problem

`response_flow.py:1183-1188`. When `feed_partial` raises, the handler calls `_reset_fence_state()` (which resets `_fence_opened_at`, `_fence_char`, `_fence_depth` only — it does NOT touch `_state`) and then clears `_active_block`. After the handler, `_state` is still `"IN_CODE"` or `"IN_INDENTED_CODE"`. Recovery happens lazily on the next `process_line` call via the `if self._active_block is None: self._state = "NORMAL"` guard. Between the exception and the next line, callers such as `_clear_partial_preview` (line 1190) inspect `_state` and make decisions on stale state.

Current code at lines 1183-1188:

```python
try:
    block.feed_partial(fragment)
except Exception:
    _log.exception("_route_partial: feed_partial raised (block likely unmounted); clearing")
    self._reset_fence_state()
    self._active_block = None
    # BUG: _state is still "IN_CODE" or "IN_INDENTED_CODE" here
```

### Fix

Add `self._state = "NORMAL"` immediately after `self._active_block = None` in the exception handler:

```python
try:
    block.feed_partial(fragment)
except Exception:
    _log.exception("_route_partial: feed_partial raised (block likely unmounted); clearing")
    self._reset_fence_state()
    self._active_block = None
    self._state = "NORMAL"  # STR-11: prevent stale state visible to _clear_partial_preview
```

Placement is after `_active_block = None` so any caller that checks both fields sees a consistent pair.

### Tests (1)

- `test_route_partial_exception_resets_state` — construct engine (same stub panel as STR-7 tests), set `engine._state = "IN_CODE"`, set `engine._active_block` to a `MagicMock(is_mounted=True, spec=["feed_partial", "is_mounted"])` whose `feed_partial` has `side_effect=RuntimeError`, call `engine._route_partial("x")`, assert `engine._state == "NORMAL"` and `engine._active_block is None`. Then call `engine._clear_partial_preview()` and assert no exception is raised; the `_active_block.clear_partial()` path is skipped because `_state == "NORMAL"` causes the outer `if self._state in ("IN_CODE", "IN_INDENTED_CODE")` to be False — only `self._partial = ""` executes.

  Note: the mock needs `is_mounted=True` (or no `is_mounted` attribute, which triggers the `getattr(..., True)` default) so the `if block is None or not getattr(block, "is_mounted", True)` guard at line 1181 does not short-circuit before `feed_partial` is called.

---

## Invariant gate

`TestILFLUSH1` in `tests/tui/test_invariants.py` (AST sweep): parse the `flush()` method body of `ResponseFlowEngine` in `response_flow.py`; assert it contains `ast.Assign` or `ast.AugAssign` nodes whose targets include all five names: `_section_rule_pending_blank`, `_prev_raw`, `_pending_code_intro`, `_list_cont_indent`, `_first_fence_in_turn`. Fail if any name is absent.

---

## Implementation order

1. **STR-7/STR-20** first — additive change to `flush()`, no callers modified.
2. **STR-11** second — independent one-line addition to `_route_partial` exception handler.
3. **ILFLUSH-1** gate last — written after both production changes exist so the gate can be verified green immediately.

---

## Test file layout

```python
# tests/tui/test_flush_state_reset.py

class TestFlushFieldResets:     # 5 tests (STR-7/STR-20)
    def test_section_rule_pending_blank_cleared(self): ...
    def test_prev_raw_cleared(self): ...
    def test_pending_code_intro_cleared(self): ...
    def test_list_cont_indent_cleared(self): ...
    def test_first_fence_in_turn_reset(self): ...

class TestRoutePartialExceptionRecovery:  # 1 test (STR-11)
    def test_route_partial_exception_resets_state(self): ...

# Total: 6 tests
```

All tests construct `ResponseFlowEngine` via `types.SimpleNamespace` or minimal stubs for `panel` — no full app run required. Mocks for `feed_partial` use `unittest.mock.MagicMock(side_effect=RuntimeError)`.

---

## Risks

Very low — adding resets to `flush()` is monotonic against current behaviour (engine is currently constructed per-turn, so these fields are always at their init values on first use). The `_route_partial` fix closes an existing inconsistency window; no caller behaviour changes when `feed_partial` does not raise.

---

## Acceptance

- 6 new tests pass (`tests/tui/test_flush_state_reset.py`).
- `TestILFLUSH1` passes in `tests/tui/test_invariants.py`.
- Existing response_flow-targeting test files unchanged.
