# Widgets / Output Panel — Leak + Drift Fix Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI deep audit 2026-05-16 — H-W-1, H-W-2, H-W-3 + M-W-1..M-W-7
**Test file:** `tests/tui/test_widget_audit_fixes.py`
**Estimated tests:** 11

---

## Summary

Resolve the contradictory `child_panel.py` shim test triple, fix the InlineMedia counter leak on unmount, correct the PlanPanel-vs-spec pane wiring, and reconcile output-panel spec to the trailing-trio mount order.

---

## W-1 — Contradictory tests on `child_panel.py` shim

### Problem

`hermes_cli/tui/child_panel.py` is a 4-line re-export shim with zero production importers.

- `tests/tui/test_arc2_hygiene.py:172-175` asserts the file must not exist.
- `tests/tui/test_dead_code_sweep.py:280-286` asserts live consumers.
- `tests/tui/test_enter_binary_toggle.py:175, 190, 201, 222` imports from the shim.

These three tests cannot all pass simultaneously after the migration completed.

### Fix

1. Delete `hermes_cli/tui/child_panel.py`.
2. Migrate `tests/tui/test_enter_binary_toggle.py` import sites to `from hermes_cli.tui.tool_panel._child import ChildPanel`.
3. Delete the defensive `test_dead_code_sweep.py:280-286` block.
4. Leave `test_arc2_hygiene.py:172-175` as the canonical guard.

### Tests (1)

- `test_no_child_panel_shim` — assert `hermes_cli/tui/child_panel.py` does not exist (covered by existing hygiene test; ensure it stays green after fix).

---

## W-2 — `InlineMediaWidget._active_media_count` leak on unmount during playback

### Problem

`hermes_cli/tui/widgets/media.py:226-280`:

- `_start_playback` (line 230) calls `app._inc_active_media()` / increments counter.
- `_on_end` (line 262) decrements.
- `on_unmount` (line 276-280) stops poller and ctrl but never decrements.

Unmount mid-playback strands the counter; long sessions eventually trip `max_concurrent` and block all future playback.

### Fix

```python
def on_unmount(self) -> None:
    if self._playback_active:
        try:
            self.app._dec_active_media()
        except Exception:
            _log.warning("InlineMedia unmount counter decrement failed", exc_info=True)
        self._playback_active = False
    # ... existing stop logic
```

Introduce `_playback_active: bool` set True in `_start_playback`, set False in `_on_end` AND in the unmount path.

### Tests (2)

- `test_inline_media_unmount_during_playback_decrements_counter` — mount widget, start playback, unmount; assert `app._active_media_count` returns to baseline.
- `test_inline_media_double_decrement_prevented` — start playback, fire `_on_end`, then unmount; assert counter decrements exactly once.

---

## W-3 — PlanPanel mounted in wrong pane vs spec

### Problem

`hermes_cli/tui/pane_manager.py:42` comment: "Right pane hosts PlanPanel". `hermes_cli/tui/app.py:1055` mounts `PlanPanelStub()` (= PlanPanel) into `pane_left`. `start_collapsed_right` therefore collapses the context stub, not the plan panel.

### Fix

Pick one of:

**(A)** Update `app.py:1055-1056` to swap: PlanPanel → `pane_right`, ContextPanelStub → `pane_left`. Update TCSS selectors if any depend on the pane direction.

**(B)** Update `pane_manager.py:42` doc comment to say PlanPanel lives in the left pane; rename `start_collapsed_right` config key to match the actual collapsible (or accept the naming asymmetry).

Recommend (A): the doc was the design intent; the code is the bug.

### Tests (2)

- `test_plan_panel_mounts_in_right_pane` — assert `app.query_one("Pane#pane_right PlanPanel")` finds the widget.
- `test_start_collapsed_right_collapses_plan_panel` — config flag set; assert plan panel hidden, context stub visible.

---

## W-4 — Output panel spec drift (M-W-6)

### Problem

`docs/project_output_pane_spec.md:14` describes trailing pair `[LiveLineWidget, ThinkingWidget]`. `widgets/output_panel.py:273-279` mounts `OutputPanelScrollBadge` immediately before `LiveLineWidget` — trailing trio.

### Fix

Update `docs/project_output_pane_spec.md:14` to:

> Fixed trailing block: `[OutputPanelScrollBadge, LiveLineWidget, ThinkingWidget]`.

Also update `docs/reference_output_panel_mount_order.md:14` to document the `_live_anchor()` fallback chain (ThinkingWidget → LiveLineWidget).

### Tests (1)

- `test_output_panel_trailing_trio` — assert the last three children of the output panel are exactly `[OutputPanelScrollBadge, LiveLineWidget, ThinkingWidget]` in that order.

---

## W-5 — `InlineImage.on_unmount` `_image_id` not reset on failure (M-W-7)

### Problem

`hermes_cli/tui/widgets/inline_media.py:365` calls `_emit_raw` to send the kitty delete sequence. If it raises mid-cleanup, `_image_id` stays set; a second unmount re-emits the delete sequence to a dead stdout.

### Fix

```python
def on_unmount(self) -> None:
    if self._image_id is None:
        return
    try:
        self._emit_raw(...)
    finally:
        self._image_id = None
```

### Tests (1)

- `test_inline_image_unmount_clears_id_on_emit_failure` — patch `_emit_raw` to raise; unmount; assert `_image_id` is None and a second unmount is a no-op.

---

## W-6 — CopyableRichLog `_line_links` annotation (M-W-1)

### Problem

`hermes_cli/tui/widgets/renderers.py:124` declares `_line_links: list[str]` but `None` is appended at line 232 and at write_with_source line 294 when `link=None`.

### Fix

Change annotation to `_line_links: list[str | None]`.

### Tests (0)

Typecheck-only; no runtime test.

---

## W-7 — Misleading `il-ex-1-exempt` comments (M-W-2, M-W-5)

### Problem

- `pane_manager.py:246, 305` — `il-ex-1-exempt: swallow` comments on blocks that actually log via `_log.warning`. IL-8 reason vocabulary (`feedback_il8_reason_vocabulary`) does not include "swallow" for logging blocks.
- `widgets/plan_panel.py:637-654` — three sibling exemption comments with text describing different code paths than the actual block content.

### Fix

Rewrite each comment to match the actual swallow disposition, keeping the `il-ex-1-exempt:` prefix:

- For logging blocks (`pane_manager.py:246, 305`): `# il-ex-1-exempt: query failure; warns and returns` — uses "failure" keyword which is in `_IL8_JUSTIFICATION_RE`.
- For PlanPanel comments (`plan_panel.py:637-654`): rewrite to match the block content and use a valid keyword (e.g. `# il-ex-1-exempt: CSS-only side effect; failure is non-fatal`).

### Tests (1)

- `test_il_ex_1_exempt_comments_have_valid_reason` — grep `il-ex-1-exempt:` markers in `pane_manager.py` and `plan_panel.py` only; assert no comment in those files uses "swallow" as the sole token (i.e. each has at least one `_IL8_JUSTIFICATION_RE` keyword after the colon).

---

## W-8 — `MpvController` silent failures (M-W-3, M-W-4)

### Problem

- `media_player.py:138-140` — mpv launch failure logged at `_log.debug` only.
- `media_player.py:198` — `_ipc_send` swallows all errors with no log.

### Fix

- `start()` failure: bump to `logger.warning(..., exc_info=True)` (note: `media_player.py` uses `logger`, not `_log`). Post a `PlaybackEnded` message so UI exits loading state.
- `_ipc_send` failure: `logger.debug("mpv IPC send failed (likely not ready): %r", exc)` — minimum visibility; debug is OK because IPC failures during startup are common.

### Tests (2)

- `test_mpv_launch_failure_logs_warning` — patch subprocess.Popen to raise; assert `_log.warning` called.
- `test_mpv_launch_failure_posts_playback_ended` — same; assert the PlaybackEnded message is posted so UI exits loading.

---

## W-9 — `MpvPoller` may tick after widget unmount (L6)

### Problem

`media_player.py:204-242` MpvPoller's `_on_tick` does not check `widget.is_mounted` before calling `call_from_thread`.

### Fix

Add `if not self.widget.is_mounted: return` at top of `_on_tick`.

### Tests (1)

- `test_mpv_poller_tick_after_unmount` — mount + unmount widget mid-poll, assert no `NoActiveAppError` raised.

---

## Implementation order

1. **W-1** (shim deletion) — pre-req: it currently breaks targeted test runs.
2. **W-2, W-5, W-9** — media leak/safety; tightly related.
3. **W-3** — pane swap; uses test app mount.
4. **W-4** — spec edits (doc-only).
5. **W-6, W-7** — typing + comment cleanup.
6. **W-8** — mpv visibility.

---

## Files Changed

### Deleted
- `hermes_cli/tui/child_panel.py` — shim with no production importers (W-1)

### Modified
- `tests/tui/test_enter_binary_toggle.py` — migrate import from `child_panel` → `tool_panel._child` at lines 175, 190, 201, 222 (W-1)
- `tests/tui/test_dead_code_sweep.py` — delete the defensive shim-consumer block at lines 280-286 (W-1)
- `hermes_cli/tui/widgets/media.py` — add `_playback_active: bool` field; set True in `_start_playback`, False in `_on_end`; decrement counter and clear flag in `on_unmount` (W-2)
- `hermes_cli/tui/app.py` — swap: PlanPanelStub → `pane_right`, ContextPanelStub → `pane_left` (W-3)
- `docs/project_output_pane_spec.md` — update trailing block description to trio (W-4)
- `docs/reference_output_panel_mount_order.md` — document `_live_anchor()` fallback chain (W-4)
- `hermes_cli/tui/widgets/inline_media.py` — wrap `_emit_raw` in try/finally; reset `_image_id = None` in finally (W-5)
- `hermes_cli/tui/widgets/renderers.py` — change annotation `_line_links: list[str]` → `list[str | None]` (W-6)
- `hermes_cli/tui/pane_manager.py` — fix `il-ex-1-exempt` comments at lines 246, 305 (W-7)
- `hermes_cli/tui/widgets/plan_panel.py` — fix `il-ex-1-exempt` comments at lines 637-654 (W-7)
- `hermes_cli/tui/media_player.py` — bump start() failure to `logger.warning`; add `logger.debug` to `_ipc_send`; post `PlaybackEnded` on launch failure; add `is_mounted` guard in `MpvPoller._on_tick` (W-8, W-9)

### New
- `tests/tui/test_widget_audit_fixes.py` — 11 tests across W-1 through W-9

---

## Test file layout

```python
# tests/tui/test_widget_audit_fixes.py
class TestW1_ChildPanelShim: ...        # 1
class TestW2_InlineMediaCounter: ...    # 2
class TestW3_PlanPanelRightPane: ...    # 2
class TestW4_OutputPanelTrio: ...       # 1
class TestW5_InlineImageUnmount: ...    # 1
class TestW7_IlExemptVocab: ...         # 1
class TestW8_MpvFailures: ...           # 2
class TestW9_MpvPollerUnmount: ...      # 1
# Total: 11 tests
```
