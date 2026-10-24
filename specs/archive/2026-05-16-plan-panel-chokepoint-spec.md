# PlanPanel single-chokepoint + watcher cascade Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** App+widgets H3, M9, M10, M12; plus part of XD-3 (deferred to Spec G)
**Test file:** `tests/tui/test_plan_panel_chokepoint.py`
**Estimated tests:** 11

---

## Summary

`PlanPanel._show_chip` double-writes the title chip when `pending > 0`, violating single-chokepoint hygiene. The four `app.watch(...)` registrations in `on_mount` are each wrapped in independent try/except — if one fails, the others register fine but the panel silently loses updates. The `show_call` query asks for `_PlanEntry` while compose yields `Static`, causing a NoMatches on first call (caught + recovered, but hides a real type mismatch). This spec consolidates the chokepoints and surfaces watcher failures.

---

## PP-1 — `_show_chip` single-write chokepoint

### Problem
`widgets/plan_panel.py:499-530`. First `chip_title.update(title_text)` at line 499. Lines 512-515 (`if pending > 0: … .update(title_text)`) append the pending suffix and write again. Cost segment runs ~lines 516-530 — fine — but the double-write violates single-chokepoint hygiene.

### Fix
Remove lines 512-515 (`if pending > 0: … .update(title_text)`). Move the pending-suffix append (`title_text += f'  {pending}⏵'`) to immediately after the if-elif chain that builds `title_text` (after line ~498) and before the first `self.query_one('#plan-chip-title', Static).update(title_text)` call at line 499. The suffix must be appended AFTER `title_text` is fully built and BEFORE the single `update` call. Keep the type guard `Static` on the single remaining query. Result: exactly one `chip_title.update` call per `_show_chip` invocation. The outer `except (NoMatches, Exception)` at line 531 is left in place — it is narrowed to `except NoMatches` by PP-4.

Line 500 (`self.query_one('#plan-chip-title').display = True`) is unrelated to the double-write fix and stays as-is.

### Tests
- `test_show_chip_single_title_write` — patch `chip_title.update`; assert call_count == 1 regardless of pending.
- `test_show_chip_pending_suffix_included` — when `pending > 0`, assert the string passed to `chip_title.update` contains the substring `'⏵'`.

---

## PP-2 — Watcher cascade safety in `on_mount`

### Problem
`widgets/plan_panel.py:586-613`. Four try/except blocks exist:
1. `planned_calls` watcher (lines 590-593)
2. Grouped budget watchers — `turn_cost_usd`, `turn_tokens_in`, `turn_tokens_out` (lines 595-600)
3. `plan_panel_collapsed` watcher (lines 602-605)
4. Initial `_on_collapse_changed(...)` sync call (lines 609-613)

In the grouped block, if the second or third `watch(...)` call raises, the remaining ones are silently skipped — the panel loses updates with no signal.

### Fix
Wrap lines 590–613 (all five `watch(...)` calls, `self._rebuild()` at line 607, AND the initial `_on_collapse_changed(...)` sync call) in a single outer try/except. The outer try starts at the first `watch(...)` call (line 590) and ends after the final `_on_collapse_changed(...)` call (line ~613). A rebuild or sync failure inside the outer try also triggers `_show_panel_unavailable()`. On any exception, call `_log.exception(...)` and call `self._show_panel_unavailable()` which mounts a `Static('panel unavailable', id='plan-unavailable')` and hides the normal panel content. Delete all four inner try/except blocks and the per-watcher pass clauses. This is the unconditional approach — no option (b).

`_show_panel_unavailable()` is a **new method** to be added to `PlanPanel` (it does not currently exist). Body:
1. For each of `_PlanPanelHeader`, `_NowSection`, `_NextSection`, `_BudgetSection`, hide with: `for cls in (_PlanPanelHeader, _NowSection, _NextSection, _BudgetSection): for w in self.query(cls): w.display = False` — `query()` returns an empty DOMQuery on absent nodes rather than raising `NoMatches`.
2. `self.mount(Static('panel unavailable', id='plan-unavailable'))`.
3. Wrap steps 1–2 in `try/except Exception`: call `_log.exception("_show_panel_unavailable failed")` and return on failure.

Wrap the `_show_panel_unavailable()` call itself in its own `try/except Exception` with `_log.exception(...)` — if even the fallback UI fails to mount, log and return; do not re-raise.

### Tests
- `test_watcher_failure_shows_placeholder` — **This test is written against the FIXED code (single outer try/except from lines 590–613).** Configure `app.watch` to raise `RuntimeError` on the **third** invocation (`turn_tokens_in` — the second budget watcher, previously silently skipped). Use `side_effect=[None, None, RuntimeError('watcher-test')]` (length 3 is sufficient — after the raise the outer except fires immediately; indices 3 and 4 are never consumed); side_effect index mapping: 0=`planned_calls`, 1=`turn_cost_usd`, 2=`turn_tokens_in` (raises RuntimeError). Assert `query_one('#plan-unavailable')` exists in DOM and `_log.exception` was called (patch target: `"hermes_cli.tui.widgets.plan_panel._log.exception"`). Do not patch `query()` or `mount()` — only `app.watch` gets the side_effect. This ensures `_show_panel_unavailable` can execute successfully and mount the placeholder.
- `test_all_watchers_registered_when_no_failure` — Assert `app.watch` called exactly 5 times (once per reactive: `planned_calls`, `turn_cost_usd`, `turn_tokens_in`, `turn_tokens_out`, `plan_panel_collapsed`). Assert `query_one('#plan-unavailable')` raises `NoMatches` (placeholder not mounted). Assert `_log.exception` not called.

---

## PP-3 — Fix `show_call` query type mismatch

### Problem
`widgets/plan_panel.py:171-188`. `query_one("#now-line", _PlanEntry)` but compose yields `Static("", id="now-line")` (line 169). First call → NoMatches → caught → mount path runs and creates `_PlanEntry`. Hidden mount-time-only branch.

### Fix
Make compose yield `_PlanEntry("", id="now-line")` so first call succeeds without exception (option a — eliminates exception path).

After changing compose to yield `_PlanEntry`, update `clear()` at line 195 to query `query_one('#now-line', _PlanEntry)` for type consistency. The `except (NoMatches, Exception)` there will be addressed in PP-4.

Also remove the bare `except Exception: pass` at line 186 in `show_call`. After PP-3, the only remaining failure mode in the try block is covered by the fixed `query_one` — wrap the narrowed call in `except NoMatches: pass` instead, then delete the broad `except Exception` clause.

Cross-spec note: If Spec G (XD-3) has already landed and added `_log.debug` at line 186, delete the entire except-block at lines 186-187 after PP-3's compose fix, since the NoMatches-triggered mount path is eliminated. If Spec H lands first, XD-3 need not address line 186 (it will be gone).

### Tests
- `test_show_call_first_invocation_no_exception` — patch `_NowSection.mount`; mount panel; call `show_call`; assert `_NowSection.mount.call_count == 0` (the NoMatches-triggered mount path was not taken).

---

## PP-4 — Narrow `except (NoMatches, Exception)` blocks

### Problem
`widgets/plan_panel.py` has 10 `except (NoMatches, Exception)` sites at lines 195, 242, 344, 481, 531, 708, 753, 765, 772, 789. Each catches both `NoMatches` AND `Exception` — equivalent to bare `except Exception`. Hides real errors. (Lines 282, 288, 612, 646 are NOT dual-except sites.)

### Fix
For each site, audit the actual expected failure mode and narrow accordingly:

| Line | Context | Expected failure | Narrowed except |
|------|---------|-----------------|-----------------|
| 195 | `_NowSection.clear()` DOM probe | widget not yet mounted | `except NoMatches` only |
| 242 | DOM probe in `_NowSection` | widget absent | `except NoMatches` only |
| 344 | DOM probe | widget absent | `except NoMatches` only |
| 481 | DOM probe | widget absent | `except NoMatches` only |
| 531 | DOM probe after `_show_chip` | widget absent | `except NoMatches` only |
| 708 | DOM probe in `_on_collapse_changed` | widget absent | `except NoMatches` only |
| 753 | DOM probe | widget absent | `except NoMatches` only |
| 765 | DOM probe | widget absent | `except NoMatches` only |
| 772 | DOM probe | widget absent | `except NoMatches` only |
| 789 | DOM probe | widget absent | `except NoMatches` only |

### Tests
- `test_plan_panel_no_double_except_exception` — AST gate.

If Spec G (XD-3) is already merged: skip all code edits in PP-4. Keep `test_plan_panel_no_double_except_exception` in the test file and run it as a regression gate to confirm Spec G did not introduce new dual-except sites in `plan_panel.py`. No new code changes needed for PP-4.

---

## PP-5 — Stop manual `super().on_unmount` calls

### Problem
`widgets/plan_panel.py:216-218 and 622-624`. Manual `getattr` + callable lookup for `super().on_unmount`. The patterns exist in two separate classes: `_NowSection.on_unmount` (lines 216-218) and `PlanPanel.on_unmount` (lines 622-624). `Vertical.on_unmount` is empty; manual call risks double-invoke if a future mixin inserts an on_unmount. Both must be fixed.

### Fix
Delete the manual lookups. `Widget.on_unmount` chain is automatic.

### Tests
- `test_plan_panel_on_unmount_no_manual_super_call` — AST scan; assert no `getattr(super(), "on_unmount", None)` patterns.

---

## Implementation order
1. PP-3 (eliminates first-call exception)
2. PP-1 (single chokepoint)
3. PP-2 (cascade surfacing)
4. PP-5 (manual super cleanup)
5. PP-4 (if not already done by Spec G XD-3)

## Test file layout
```python
# tests/tui/test_plan_panel_chokepoint.py
class TestPP1Chokepoint:  # 2
    def test_show_chip_single_title_write(self): ...
    def test_show_chip_pending_suffix_included(self): ...

class TestPP2WatcherCascade:  # 2
    def test_watcher_failure_shows_placeholder(self): ...
    def test_all_watchers_registered_when_no_failure(self): ...

class TestPP3QueryType:  # 1
    def test_show_call_first_invocation_no_exception(self): ...

class TestPP4NarrowExcept:  # 1 (gate)
    def test_plan_panel_no_double_except_exception(self): ...

class TestPP5OnUnmount:  # 1
    def test_plan_panel_on_unmount_no_manual_super_call(self): ...

class TestPendingStateRegression:  # 4
    def test_show_chip_no_pending_no_suffix(self): ...
    # Assert: when pending==0, title text does not contain "⏵"
    def test_show_chip_pending_zero_does_not_double_write(self): ...
    # Assert: when pending=0, chip_title.update called exactly once
    def test_rebuild_triggers_show_chip(self): ...
    # Assert: _rebuild with a pending call eventually calls _show_chip
    def test_watcher_all_five_fire_on_change(self): ...
    # Assert: each of the 5 watched reactives (planned_calls, turn_cost_usd,
    #         turn_tokens_in, turn_tokens_out, plan_panel_collapsed) triggers its callback

# Total: 11 tests
```
