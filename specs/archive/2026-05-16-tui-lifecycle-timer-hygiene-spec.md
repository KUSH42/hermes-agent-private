# Lifecycle/timer hand-rolling cleanup Spec

**Status:** DRAFT
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI audit T4; animation MED-1 + LOW-1,2,4; app+widgets H2, M3-M5, L3
**Test file:** `tests/tui/test_lifecycle_timer_hygiene.py`
**Estimated tests:** 12

---

## Summary

Multiple widgets hand-roll timer lifecycle instead of using `ManagedTimerMixin`, leak workers on unmount, or write reactives before `super().__init__` completes. This spec migrates / fixes each site and adds invariant gates to prevent regression.

---

## LT-1 — `TTEWidget` cancel worker on unmount

### Problem
`hermes_cli/tui/widgets/tte_widget.py:29-119`. `@work(thread=True, exclusive=True)` `_run_animation` keeps spinning `iter_frames()` after unmount (3-40s wasted CPU per TTE animation). `stop()` clears displayed frame only.

### Fix
Add `def on_unmount(self) -> None: self.workers.cancel_node(self)`. Worker body's `if not self.is_mounted: break` check already exists; cancel makes it cooperative.

### Tests
- `test_tte_widget_cancels_worker_on_unmount` — mount, start animation, unmount; assert workers.cancel_node called.

---

## LT-2 — Migrate `AssistantNameplate` to `ManagedTimerMixin`

### Problem
`hermes_cli/tui/widgets/nameplate.py:72` `class AssistantNameplate(Widget):` not `(ManagedTimerMixin, Widget)`. Two timers (`_timer`, `_idle_beat_timer`) hand-stopped via `_stop_all_idle_timers()`. Future-added timer without updating the helper silently leaks.

### Fix
Change class signature to `(ManagedTimerMixin, Widget)`. Convert manual `self._timer = self.set_interval(...)` to `self._managed_set_interval(...)`. Delete `_stop_all_idle_timers` (mixin's on_unmount does it).

### Tests
- `test_nameplate_uses_managed_timers`
- `test_nameplate_all_timers_stopped_on_unmount`

---

## LT-3 — `InterruptOverlay` / `ConfigOverlay` stop timers on unmount

### Problem
`overlays/interrupt.py:217-234` + `overlays/config.py:215-219`. Permanent widgets, theoretical leak only — but if `.remove()` ever fires (hot reload), 3 timers leak.

### Fix
Add explicit `on_unmount` that calls `_managed_stop_all` if mixin used, OR stops each timer by name.

### Tests
- `test_interrupt_overlay_timers_stopped_on_unmount` (force remove)
- `test_config_overlay_timers_stopped_on_unmount`

---

## LT-4 — `turn_warning_banner` double-render fix

### Problem
`widgets/turn_warning_banner.py:50-51`. `on_mount` calls `self.update(...)` immediately AND `watch_count` calls `update(...)` on init-dispatch. Every mount = 2 renders.

### Fix
Remove the `on_mount` call. Rely on `watch_count` init-dispatch only. Document the choice with a one-line comment.

### Tests
- `test_turn_warning_banner_single_render_on_mount` — patch `update`; assert call_count == 1.

---

## LT-5 — `inline_media.InlineImage` reactive init

### Problem
`widgets/inline_media.py:181-198` `__init__` writes `self.max_rows = max_rows` (reactive) before super-init. Mirrors `_pending_image` defer pattern but `max_rows` missed.

### Fix
Apply the `_pending_max_rows` defer pattern: stash in private attr in `__init__`, assign reactive in `on_mount`.

### Tests
- `test_inline_image_max_rows_deferred_to_mount`

---

## LT-6 — `_AnimSurface._Shim` contract enforcement

### Problem
`widgets/thinking.py:222-242`. `_Shim` only forwards `.app`; engines reading `_current_phase`, `gradient`, `_visibility_state` AttributeError, swallowed silently → falls back to dna engine. Whitelist currently safe but contract unenforced.

### Fix
Either:
(a) Promote `_Shim` to a typed Protocol that lists required attrs; `_init_engine` validates engine class introspectively.
(b) Replace `try/except AttributeError` swallow with `_log.exception` so failures are loud.

Recommend (b) — minimal change, surfaces silent fallbacks.

### Tests
- `test_shim_attribute_error_logs` — engine reading missing attr; assert `_log.exception` called.

---

## LT-7 — `inline_media._highlight_existing` contract guard

### Problem
`widgets/inline_media.py:594-595`. `_highlight_existing(key)` only defined on `InlineImageBar` subclass (689-695). `isinstance` guard protects today but contract is fragile.

### Fix
Add `_highlight_existing` no-op on base `InlineMediaBar`; subclass overrides. Delete `isinstance` guard.

### Tests
- `test_base_inline_media_bar_highlight_no_op`

---

## LT-8 — `_make_engine` re-raise for `sdf_morph`

### Problem
`anim_orchestrator.py:84-97`. `on_mount` failures swallowed; SDFMorphEngine bake worker silently stuck.

### Fix
For `sdf_morph` specifically, set `self._sdf_permanently_failed = True` on engine on_mount failure. Other engines keep swallow + warning.

### Tests
- `test_sdf_morph_on_mount_failure_marks_permanently_failed`

---

## LT-9 — Invariant gate: widgets with self-managed timers must use `ManagedTimerMixin`

### Problem
New widgets can hand-roll timers without notice.

### Fix
Add to `test_invariants.py`: AST scan of `hermes_cli/tui/widgets/*.py` for any `self.set_interval(...)` or `self.set_timer(...)` calls in a `class` that doesn't inherit `ManagedTimerMixin`. Exempt sites tag `# il-tmr-1-exempt: <reason>`.

### Tests
- Embedded in gate (positive + negative).

---

## Implementation order
1. LT-9 gate (red)
2. LT-1, LT-2, LT-4 (smallest, highest value)
3. LT-3, LT-5, LT-6, LT-7, LT-8 (parallel-safe)
4. Verify gate green

## Test file layout
```python
# tests/tui/test_lifecycle_timer_hygiene.py
# 1 test per LT-1..LT-8 + gate (LT-9 lives in test_invariants.py)
# Total: 12 with the multi-test items above
```
