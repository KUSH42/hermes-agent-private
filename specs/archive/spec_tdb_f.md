# Spec TDB-F: Tool Block PHASE Correctness
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-TB-1..H-TB-5, M-TB-1, M-TB-7; docs/concept.md §PHASE state machine

---

## Problem

Five HIGH and two MED defects in the tool block PHASE state machine:

1. **H-TB-1** — `append_tool_output` transitions state to STREAMING from STARTED, but doesn't guard against lines arriving while the block is in GENERATED, PENDING, or COMPLETING. Those lines are silently appended without a valid PHASE transition (concept §PHASE: STREAMING must only be entered from STARTED).

2. **H-TB-2** — `PlanSyncBroker.on_view_state` raises `AssertionError` on unknown PHASE values using a raw `raise AssertionError(...)` rather than the codebase-standard `assert_exhaustive` helper. A new PHASE value added later will be silently missed by static type checkers instead of producing a type error.

3. **H-TB-3** — `start_tool_call` preemption flash double-swallow: `except Exception: pass` on both the per-block channel and the fallback hint-bar. Both channels failing leaves the user with no feedback.

4. **H-TB-4** — `_render_footer` in `tool_panel/_footer.py` recomputes `_is_streaming` from raw block flags (`_completed`, `_replaced`) rather than reading the axis-bus value `self._is_streaming`. The local recomputation can diverge from the PHASE axis.

5. **H-TB-5** — `append_tool_output` does not route GENERATED→STREAMING explicitly. The concept doc §PHASE says STREAMING is reachable only from STARTED.

6. **M-TB-1** — `error_category` axis is only set when `raw_tail` is non-empty. Empty-stderr error completions never get an `error_category`, so the header renders with no remediation hint.

7. **M-TB-7** — STREAMING PHASE blocks all user overrides in `layout_resolver`. The concept doc says "User override beats the width gate"; this is inconsistently implemented.

---

## Success Criteria

- `append_tool_output` rejects lines in states other than {STARTED, STREAMING} with a warning log (no silent append).
- `PlanSyncBroker.on_view_state` uses `assert_exhaustive` instead of `raise AssertionError`; the pattern is consistent with all other state exhaustiveness checks in the codebase and enables static type-checker feedback when new `ToolCallState` members are added.
- Preemption flash failure logs at `logger.debug` with `exc_info=True` (minimum signal per CLAUDE.md; `services/tools.py` logger is named `logger`).
- `_render_footer._is_streaming` reads from `self._is_streaming` (axis-bus), not from block flags.
- `error_category` is set for all error completions, including those with empty stderr (exit-code classification still applies).
- User overrides are respected during STREAMING (layout resolver checks user override before STREAMING branch).
- `test_tool_call_state_machine.py`, `test_tool_call_lifecycle_regression.py`, `test_invariants.py` green.

---

## Issues Catalogue

### F-1 (HIGH) — append_tool_output accepts lines in wrong PHASE
**File:** `hermes_cli/tui/services/tools.py:1122-1126`  
**Problem:** Early return only for `_TERMINAL_STATES`. Lines arriving in GENERATED, PENDING, or COMPLETING fall through and are appended without a PHASE guard.  
**Fix:** Add `_STREAMING_PERMITTED_PHASES` as a module-level constant immediately after `_TERMINAL_STATES` (line 96), then add a PHASE guard in `append_tool_output`. The full updated method body (unchanged lines shown for ordering clarity):
```python
# Place at module scope, after _TERMINAL_STATES (tools.py line ~96)
_STREAMING_PERMITTED_PHASES = frozenset({
    ToolCallState.STARTED,
    ToolCallState.STREAMING,
})

def append_tool_output(self, tool_call_id: str, line: str) -> None:
    """Append a line to a streaming block; transition STARTED→STREAMING on first call."""
    # TLW-1: guardrail check — unchanged, must remain first
    if _GUARDRAIL_LINE_RE.match(line):
        return
    view = self._tool_views_by_id.get(tool_call_id)
    if view is None:
        return
    if view.state in _TERMINAL_STATES:
        return
    # NEW: reject lines arriving in non-streaming phases (GENERATED, PENDING, COMPLETING)
    if view.state not in _STREAMING_PERMITTED_PHASES:
        logger.warning(
            "append_tool_output: line arrived in unexpected state %s for %s; dropping",
            view.state, tool_call_id,
        )
        return
    ...existing STREAMING transition + append logic (lines 1124-1126 unchanged)...
```  
**Test:** `test_append_in_wrong_phase_rejected` — set view state to COMPLETING, call `append_tool_output`, assert `append_streaming_line` is NOT called and `logger.warning` is called once.

### F-2 (HIGH) — PlanSyncBroker AssertionError on unknown PHASE
**File:** `hermes_cli/tui/services/plan_sync.py:67-68`  
**Problem:** `case _: raise AssertionError(f"unhandled state {new!r}")` — this is functionally equivalent to `assert_exhaustive` at runtime, but does not carry the `Never` type annotation that allows static type checkers (mypy/pyright) to flag unhandled cases at analysis time when a new `ToolCallState` member is added. Consistency with the exhaustiveness-helper pattern used everywhere else in the codebase is also a goal.  
**Fix:** Replace the raw `raise AssertionError` with the canonical helper. Add the import at the top of `plan_sync.py`:
```python
from hermes_cli.tui.tool_blocks._exhaustive import assert_exhaustive
```
Replace the `case _:` body:
```python
case _:
    assert_exhaustive(new)  # type: ignore[arg-type]
```
Note: `assert_exhaustive` raises `AssertionError` (same exception class as the existing code). The value is type-checker exhaustiveness feedback, not a change in runtime behaviour.  
**Test:** `test_plan_sync_unknown_phase_uses_exhaustive` in `tests/tui/test_tool_call_state_machine.py` — call `on_view_state` with a mock state value not in `ToolCallState`; assert `AssertionError` is raised (same contract as before, confirming no regression).

### F-3 (HIGH) — Preemption flash double-swallow
**File:** `hermes_cli/tui/services/tools.py:1282-1304`  
**Problem:** The outer `except Exception: pass` (line 1303, feedback service unavailable) and the inner `except Exception: pass` (line 1301, hint-bar fallback) both silently swallow without logging. The `except KeyError` path (line 1290) is already correct (per-block channel not registered is expected). Only the two bare-swallow branches need fixing.  
**Fix:** Replace both bare `except Exception: pass` with `except Exception` bodies that log at `logger.debug` with `exc_info=True`. The KeyError branch and block structure remain unchanged:
```python
try:
    from hermes_cli.tui.services.feedback import WARN
    self.app.feedback.flash(
        f"tool-header::{tool_call_id}",
        "preempted",
        tone="preempted",
        priority=WARN,
    )
except KeyError:
    # per-block channel not registered; fall through to hint-bar
    try:
        from hermes_cli.tui.services.feedback import WARN
        self.app.feedback.flash(
            "hint-bar",
            "preempted",
            tone="preempted",
            priority=WARN,
        )
    except Exception:  # il-ex-1-exempt: hint-bar fallback is best-effort; intentional_fire_and_forget
        logger.debug("preemption flash hint-bar fallback failed", exc_info=True)
except Exception:  # il-ex-1-exempt: feedback service unavailable; flash is optional; intentional_fire_and_forget
    logger.debug("preemption flash (per-block channel) failed", exc_info=True)
```
Both il-ex-1-exempt comments must be preserved (they satisfy the IL-8 gate). Note: the module-level logger in `services/tools.py` is named `logger` (not `_log`) — use `logger.debug(...)`.  The only change is adding `logger.debug(..., exc_info=True)` before the existing `pass` is removed.  
**Test:** `test_preemption_flash_double_failure_logged` in `tests/tui/test_tool_call_state_machine.py` — mock `self.app.feedback.flash` to raise `Exception("boom")` for all calls; call `start_tool_call` for a duplicate ID; assert the module-level `logger` in `services/tools.py` had `debug` called with `exc_info=True` at least once.

### F-4 (HIGH) — _render_footer recomputes _is_streaming from block flags
**File:** `hermes_cli/tui/tool_panel/_footer.py:616-625`  
**Problem:** `_render_footer` computes a local `_is_streaming` variable at lines 620-625 by reading `_completed`, `_replaced`, and `_alive` from the block instance. This can diverge from `self._is_streaming` (the axis-bus value initialized at line 540 and updated by the panel axis watcher). When the axis watcher fires before `_render_footer` runs, both values agree; but when the block instance's flags lag (e.g. after `mount_static`), the local recomputation can show "not streaming" while the axis bus still shows "streaming", or vice-versa.  
**Fix:** Delete the block-flag local computation (lines 616-625, including the `_block_alive` import, `_parent`/`_block`/`_alive` locals, and the `_is_streaming` assignment); replace with a single read:
```python
_is_streaming = self._is_streaming
```
The `_block_alive` import and `_parent`/`_block` locals are only used for the old computation — remove them entirely. The `_is_streaming` variable name is preserved so the usage at line 653 (`actions_to_render if not _is_streaming else []`) requires no further changes.  
**Test:** `test_footer_streaming_flag_from_axis` in `tests/tui/test_tool_panel.py` — create a FooterPane, set `footer._is_streaming = True`, call `_render_footer` with a mock summary; assert the action buttons list passed to `_rebuild_action_buttons` is empty (streaming suppresses action buttons).

### F-5 (MED) — error_category not set for empty-stderr errors
**File:** `hermes_cli/tui/services/tools.py:1443-1451`  
**Note:** As of current HEAD the `_classify_error` call and `set_axis(view, "error_category", _category)` are already hoisted outside the `if raw_tail:` block (lines 1450-1451 sit at the same indentation level as `if raw_tail:`). The audit issue M-TB-1 has been resolved in a prior commit.  

**Verification:** Confirm the current code reads:
```python
if is_error and summary is not None:
    raw_tail: str = getattr(summary, "stderr_tail", "") or ""
    if raw_tail:
        view.stderr_tail = tuple(raw_tail.splitlines())
        view.payload = raw_tail
    _category = _classify_error(raw_tail or None, getattr(summary, "exit_code", None))
    set_axis(view, "error_category", _category)
```
If the `_classify_error` / `set_axis` lines are inside `if raw_tail:`, apply the hoist as originally specified. If already correct, no change is needed.  

**Test:** `test_error_category_set_for_empty_stderr` in `tests/tui/test_tool_call_lifecycle_regression.py` — complete tool with `is_error=True`, empty stderr (summary.stderr_tail = ""); assert `view.error_category is not None`. This test must be written regardless to lock the behaviour against regression.

### F-6 (MED) — STREAMING phase blocks user overrides in layout_resolver
**File:** `hermes_cli/tui/tool_panel/layout_resolver.py:447-467`  
**Problem:** `elif inp.phase in (ToolCallState.STREAMING, ToolCallState.STARTED): base = DensityTier.DEFAULT` (line 447-450) precedes both user-override branches (lines 451-467). Because these are `elif` clauses, a STREAMING block with a user override never reaches either override check; the user can never select HERO or any other tier during streaming.  
**Fix:** Move BOTH user-override branches (HERO branch at lines 451-464, non-HERO branch at lines 465-467) to before the streaming gate. The streaming gate becomes the fallback after all user-override checks. Replace the current `elif` chain from line 447 onward with:
```python
        elif inp.user_override and inp.user_override_tier == DensityTier.HERO:
            # User override beats the width gate but NOT the pressure gate when
            # pressure is hard (>=0.85). At soft pressure (>=0.6) the user wins;
            # the focused-only restriction is only an automatic-promote rule.
            # User override IS honoured during streaming if explicitly set
            # (concept doc: user beats width gate).
            if (
                inp.kind not in _HERO_KINDS
                or inp.body_line_count == 0
                or inp.body_line_count > THRESHOLDS["HERO_INELIGIBILITY_CEILING"]
                or (inp.pressure >= 0.85 and not inp.has_focus)
            ):
                base = DensityTier.DEFAULT
            else:
                base = DensityTier.HERO
            reason = "user"
        elif inp.user_override and inp.user_override_tier is not None:
            base = inp.user_override_tier
            reason = "user"
        elif inp.phase in (ToolCallState.STREAMING, ToolCallState.STARTED):
            # Active streaming: show body as it arrives at DEFAULT regardless of
            # focus or pressure. No HERO during streaming (no stable body) unless
            # user explicitly overrode — handled above.
            base = DensityTier.DEFAULT
```
The `elif inp.user_scrolled_up:` and later branches remain in their current order after the streaming gate.  
**Test:** `test_layout_user_override_during_streaming` in `tests/tui/test_density_resolver.py` — build a `LayoutResolverInput` with `phase=ToolCallState.STREAMING`, `user_override=True`, `user_override_tier=DensityTier.HERO`, `kind` in `_HERO_KINDS`, `body_line_count=5`, `pressure=0.0`, `has_focus=True`; assert resolver returns `(DensityTier.HERO, "user")` (not DEFAULT).

---

## Implementation Order

1. F-2 (assert_exhaustive — one-line import + call change; no behaviour change at runtime)
2. F-5 (verify error_category hoist already in place; write regression test regardless)
3. F-3 (preemption flash logging — replace two `pass` with `logger.debug(..., exc_info=True)`)
4. F-4 (footer streaming flag — delete local recomputation block; single-line replacement)
5. F-1 (append phase guard — add module-scope constant + guard in append_tool_output)
6. F-6 (layout resolver reorder — move both user-override branches above streaming gate)

F-1 depends on nothing. F-6 is independent of F-1..F-5. F-2 must come before F-6 if plan_sync.py and layout_resolver.py share a test run (but they are independent in production). No hard ordering dependency between F-3/F-4/F-5.

---

## Tests Required

| Test | File | Key assertion |
|---|---|---|
| `test_append_in_wrong_phase_rejected` | `tests/tui/test_tool_call_state_machine.py` | COMPLETING state: `append_streaming_line` not called + `logger.warning` called once |
| `test_plan_sync_unknown_phase_uses_exhaustive` | `tests/tui/test_tool_call_state_machine.py` | `on_view_state` with unknown state raises `AssertionError` (regression lock) |
| `test_preemption_flash_double_failure_logged` | `tests/tui/test_tool_call_state_machine.py` | `logger.debug` called with `exc_info=True` when both flash channels raise |
| `test_footer_streaming_flag_from_axis` | `tests/tui/test_tool_panel.py` | `footer._is_streaming = True` → `_rebuild_action_buttons` receives empty list |
| `test_error_category_set_for_empty_stderr` | `tests/tui/test_tool_call_lifecycle_regression.py` | `view.error_category is not None` when `is_error=True` and stderr is empty |
| `test_layout_user_override_during_streaming` | `tests/tui/test_density_resolver.py` | HERO override with STREAMING phase returns `(DensityTier.HERO, "user")` |
