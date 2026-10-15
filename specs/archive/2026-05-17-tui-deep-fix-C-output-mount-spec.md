# Spec C — Output Panel Mount + Reflow Fixes

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** OUT-1, OUT-5, OUT-8, OUT-11, OUT-23, OUT-24 (from `audit_2026_05_17_part_output_rendering.md`)
**Test file:** `tests/tui/test_output_mount_reflow.py` (new) + extensions to `test_anim_overlay.py`
**Estimated tests:** ~16
**Owner paths touched:** `hermes_cli/tui/widgets/output_panel.py`, `hermes_cli/tui/widgets/message_panel.py`, `hermes_cli/tui/widgets/prose.py`

---

## Summary

Six fixes restoring output-pane invariants:
- Mount-order spec divergence (OUT-1 scroll badge missing).
- Reflow correctness (OUT-5 cache reset; OUT-8 `clear()` partial state; OUT-11 deferred-write double-increment).
- Exception hygiene in output rendering (OUT-23 lying comment; OUT-24 swallow with no log).

---

## OUT-1 — OutputPanel scroll badge missing from compose (HIGH)

### Problem
`OutputPanel.compose` (`widgets/output_panel.py:348`) does not yield `OutputPanelScrollBadge`. The badge is instead mounted imperatively in `on_mount` at lines 274–281 (`badge = OutputPanelScrollBadge(); self.mount(badge, before=anchor)`). `docs/reference_output_panel_mount_order.md` requires the badge as a fixed child; the imperative mount violates the mount-order contract that downstream tests rely on.

### Fix
Add `yield OutputPanelScrollBadge(id="output-scroll-badge")` in the documented position inside `compose()`. Remove the imperative mount from `on_mount` (lines 274–281 of `output_panel.py`). Initial reactive `count = 0` keeps it hidden until scroll engagement.

### Tests (3)
- `test_output_panel_compose_yields_scroll_badge`
- `test_scroll_badge_mount_position_matches_spec`
- `test_scroll_badge_hidden_when_count_zero` (regression for SCR-1)

---

## OUT-5 — `_do_reflow` doesn't reset `_render_mode_cache` (HIGH)

### Problem
`InlineProseLog._do_reflow` invokes `super()._do_reflow()` without first clearing `_render_mode_cache`. Result: after a width change, stale `cell_px` values persist and break grapheme width calc on the first frame.

### Fix
```python
def _do_reflow(self) -> None:
    self._render_mode_cache.clear()
    super()._do_reflow()
```

### Tests (2)
- `test_do_reflow_clears_render_mode_cache_before_super`
- `test_reflow_after_width_change_uses_fresh_cell_px`

---

## OUT-8 — `clear()` leaves InlineProseLog state inconsistent (MED→HIGH)

### Problem
Per memory `feedback_copyable_rich_log_clear.md`: producers re-rendering must clear all three of `clear()` + `_source_ops` + `_rendered_max_width`. `InlineProseLog.clear()` in `widgets/prose.py` resets only the RichLog base. Also doesn't reset `_visual_row_offsets` / `_logical_count` (defined on `InlineProseLog` at prose.py:59, 65) nor `_render_mode_cache` (prose.py:72). `_source_ops` and `_rendered_max_width` live in the parent class in `widgets/renderers.py`; `super().clear()` should reset them if the parent implements it — verify and only explicitly clear them here if the parent does not.

### Fix
Override `clear()` in `InlineProseLog` (`widgets/prose.py`):
```python
def clear(self) -> None:
    super().clear()          # resets RichLog base + any parent-owned fields
    # prose.py-owned fields only — do not re-clear what super() already handles:
    self._visual_row_offsets.clear()
    self._logical_count = 0
    self._render_mode_cache.clear()
```
If `_source_ops` / `_rendered_max_width` are NOT cleared by `super().clear()` (verify in renderers.py), add explicit clears for them here too.

### Tests (3)
- `test_clear_resets_source_ops`
- `test_clear_resets_visual_row_offsets_and_logical_count`
- `test_clear_followed_by_write_produces_correct_offsets`

---

## OUT-11 — Deferred-write double-increment (HIGH)

### Problem
`InlineProseLog.write` increments `_logical_count` and `_visual_row_offsets` once on the deferred-write enqueue path and again on the replay flush — masked currently by a stale-rebuild guard that emits warnings to the log.

### Fix
Increment exactly once at the actual write site (not on enqueue). The deferred replay path must follow the same code path as a direct write — refactor to share a `_apply_write(strip)` helper.

Remove the stale-rebuild guard's warning suppression once double-increment is gone (the guard becomes a hard assertion).

### Tests (3)
- `test_deferred_write_increments_offsets_exactly_once`
- `test_direct_and_deferred_paths_share_apply_write`
- `test_stale_rebuild_guard_does_not_fire_after_fix`

---

## OUT-23 — Lying comment over silent swallow (HIGH)

### Problem
`MessagePanel.show_response_rule` has comment `# prose render failed` over an `except Exception: pass` that actually swallows metric-refresh exceptions, not prose-render. Violates CLAUDE.md Rule 12 ("fail loud") and the exception rule.

### Fix
Replace with:
```python
except Exception:
    _log.exception("metric refresh failed in show_response_rule")
```

### Tests (1)
- `test_show_response_rule_metric_failure_logs_with_traceback` — patch metric helper to raise; capture log; assert `exc_info` present.

---

## OUT-24 — `LiveLineWidget._commit_lines` NoMatches swallow (HIGH)

### Problem
`except NoMatches: pass` with no log; observability lost when DOM teardown races commit.

### Fix
Add `il-ex-1-exempt: expected during teardown` comment on the preceding line AND change to `_log.debug("...detached during commit; safe to skip")`. (Debug is correct severity — best-effort write during teardown is the documented contract.)

### Tests (2)
- `test_commit_lines_nomatches_logs_debug`
- `test_commit_lines_other_exception_propagates`

---

## Files Changed

**Modified:**
- `hermes_cli/tui/widgets/output_panel.py` — OUT-1 (move badge from on_mount to compose)
- `hermes_cli/tui/widgets/prose.py` — OUT-5 (reflow cache reset), OUT-8 (clear() override), OUT-11 (deferred-write single-increment)
- `hermes_cli/tui/widgets/message_panel.py` — OUT-23 (lying comment + logging)
- `hermes_cli/tui/widgets/renderers.py` — OUT-24 (`LiveLineWidget._commit_lines` NoMatches handler)

**New:**
- `tests/tui/test_output_mount_reflow.py` — 14 new tests
- 2 regression tests added to `tests/tui/test_anim_overlay.py`: `test_scroll_badge_missing_from_compose_regression` and `test_scroll_badge_mount_order_after_fix` (verifying SCR-1 badge-hidden-when-zero from the compose path, not on_mount)

---

## Implementation order

1. OUT-8 first (clear() is a foundation; OUT-11 testing requires it correct).
2. OUT-11 (deferred-write fix).
3. OUT-5 (reflow cache reset).
4. OUT-1 (compose mount-order).
5. OUT-23, OUT-24 (exception hygiene — independent).

---

## Test file layout

```python
# tests/tui/test_output_mount_reflow.py
class TestOutputPanelCompose: ...      # 3 (OUT-1)
class TestInlineProseReflow: ...       # 2 (OUT-5)
class TestInlineProseClear: ...        # 3 (OUT-8)
class TestDeferredWriteOffsets: ...    # 3 (OUT-11)
class TestExceptionHygiene: ...        # 3 (OUT-23, OUT-24)
# Total: 14 new + 2 in test_anim_overlay.py = 16
```
