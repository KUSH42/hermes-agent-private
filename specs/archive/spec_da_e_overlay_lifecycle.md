# Spec DA-E — Overlay lifecycle hygiene (modal stack invariants)

Status: **IMPLEMENTED**
Owner: overlays
Audit issues: C1, C2, H6, H7, H8, H10, M7, M8, M9, L1, L2, L3

## Problem

Permanent overlays each independently re-implement show/dismiss/push/pop with
subtle ordering differences. Concrete defects:

- **C1** `app.py:2085` — `action_show_usage` calls undefined
  `_dismiss_all_info_overlays`; F2 raises `AttributeError`.
- **C2** `app.py:2071, 2093` — `action_show_keymap`/`action_show_usage` directly
  manipulate `--visible` CSS class without routing through the overlay's
  `show_overlay()` entry; skip `push_modal` + focus capture.
- **H6** `overlays/interrupt.py:262-294, 423` — the WID2-5 pre-push guard keeps
  the modal stack non-empty during replace/teardown/activate sequencing, which is
  intentional. However, calling `_activate()` directly (bypassing `present()`)
  adds a second push without a preceding pop, leaving a stale entry. The fix
  scope is: make `_activate()` safe to call standalone (add `_modal_registered`
  guard, not a redesign of the pre-push pattern).
- **H7** `overlays/_legacy.py:35-47` — ImportError fallback installs no-op
  config stubs (`_cfg_save_config = pass`, etc.); config writes silently
  discarded instead of failing loud.
- **H8** `overlays/interrupt.py:152, 210` — `InterruptOverlay` declares its own
  `BINDINGS` which shadows the mixin's Esc binding; the mixin's
  `action_dismiss_modal` is thus unreachable. Works by accident (redeclaration
  re-adds Esc) but violates the principle that the mixin owns its binding.
- **H10** `overlays/_legacy.py:177, 680` — `on_unmount = pass` on permanent
  overlays bypasses `ModalOverlayMixin.on_unmount` (lines 108-124), which pops
  modal and restores focus. Permanent overlays manage push/pop manually in
  `show_overlay`/`dismiss_overlay`, so `on_unmount = pass` is intentional —
  but without the `_modal_registered` guard from the fix to H6, a forced
  unmount (e.g., parent widget removed) leaks the push_modal registration.
  The fix: add the `_modal_registered: bool` guard (from criterion #4) to the
  pop path in `on_unmount` so it becomes a safe no-op when already dismissed.
- **M7** `overlays/interrupt.py:556-575` — `_tick_countdown` and `dismiss_current`
  can race; countdown expiry calls `dismiss_current` while a user Enter is
  mid-flight. The timer stop in `_stop_countdown_timer()` prevents most
  re-entrancy, but there is no explicit `_resolving` guard for the narrow window
  between timer tick dispatch and `_stop_countdown_timer()` executing.
- **M8** `hermes_cli/tui/tools_overlay.py:259, 410` — docstring at line 410
  references `ModalOverlayMixin.pop_modal` behaviour that no longer applies after
  CMPDRIFT-8 dropped the mixin from `ToolsScreen`. (Note: this file lives directly
  in `tui/`, not in `tui/overlays/`.)
- **M9** `hermes_cli/tui/drawbraille_overlay.py:580-588` — `on_unmount` calls
  `sdf_morph._noise_grid.cache_clear()` unconditionally; if multiple
  `DrawbrailleWidget` instances coexist, unmounting one wipes the shared cache
  for all. (Note: this file lives directly in `tui/`, not in `tui/overlays/`.)
- **L1** `overlays/config.py:35-41` — imports `_cfg_*` helpers directly from
  `_legacy.py`; increases coupling between config overlay and the legacy module.
- **L2** `pop_modal` vs `remove_class` ordering differs across permanent overlays.
- **L3** `overlays.py:519-529` — `HistorySearchOverlay.BINDINGS` declares
  `Binding("ctrl+c", "action_dismiss", ...)`, colliding with the global interrupt
  convention; users cannot interrupt the agent while the search overlay has focus.

Note: **H9** (`interrupt.py:331-352`) was listed in the audit but is NOT a
defect. Both the "no payload" branch and the normal `dismiss_current()` path
eventually call `_teardown_current()` which restores focus at lines 525-534.
Note: **M6** (`interrupt.py:419-441`) was listed in the audit but is NOT a
defect. `_activate()` has exactly one `push_modal` and one error-path `pop_modal`;
no double-pop exists.

## Acceptance criteria

1. **Single `BaseOverlay` mixin** for permanent overlays — owns:
   - `show_overlay()` / `dismiss_overlay()` canonical sequence
     (push_modal → add `--visible`/`--modal` → focus capture; reverse on dismiss).
   - `on_unmount` that pops modal only when `_modal_registered` is True (no leak,
     no double-pop; safe no-op on permanent overlays that dismissed cleanly).
   - `BINDINGS = [Binding("escape", "dismiss_modal")]` declared on the mixin
     **and** force-merged into subclass `BINDINGS` via metaclass (memory:
     `feedback_textual_mixin_bindings_invisible.md`).
2. Fix C1: `app.action_show_usage` replaces the `_dismiss_all_info_overlays()`
   call with `self._svc_context.dismiss_all_info_overlays()` (canonical path per
   memory `feedback_wave2_gotchas.md`; neither `_dismiss_all_info_overlays` nor
   `self.ctx.dismiss_all_info_overlays()` exist on `HermesApp`).
3. Fix C2: both `action_show_*` route through the overlay's `show_overlay()`.
4. Fix H6: introduce `_modal_registered: bool = False` guard on the base mixin;
   `push_modal` sets it True, teardown/on_unmount clears it and pops at most once.
   This makes `_activate()` safe to call standalone.
5. Fix H7: remove the ImportError fallback in `overlays/_legacy.py:35-47`; let
   the hard import fail loud (per CLAUDE.md Rule 12).
6. Fix H8: re-declare `BINDINGS` on `InterruptOverlay` to explicitly include
   `dismiss_modal` binding so the mixin's Esc behaviour is not load-order dependent.
7. Fix H10: convert `on_unmount = pass` on permanent overlays to a method that
   calls `super().on_unmount()`; the `_modal_registered` guard (criterion #4)
   ensures this is a safe no-op when the overlay was already dismissed cleanly.
8. Fix M7: add `_resolving: bool = False` re-entrancy guard to `InterruptOverlay`.
   Set it `True` at the top of both `_tick_countdown`'s expiry branch
   (line ~573) and `dismiss_current` (before `_teardown_current`); check at entry
   of both and short-circuit if already `True`. Reset to `False` in `_teardown_current`
   after cleanup completes.
9. Fix M8: update stale docstring at `tools_overlay.py:410`; remove references
   to `ModalOverlayMixin.pop_modal` that no longer apply post-CMPDRIFT-8.
10. Fix M9: `drawbraille_overlay.on_unmount` tracks a per-class instance refcount
    (class-level `_instance_count: int`); cache wipe only executes when
    `_instance_count` reaches 0.
11. Fix L3: remove `Binding("ctrl+c", "action_dismiss", ...)` from
    `HistorySearchOverlay.BINDINGS`; interrupt convention takes priority.
12. New invariant gate `test_invariants.py::test_overlay_lifecycle_pattern`:
    every `class *Overlay` defined in `hermes_cli/tui/overlays/` MUST inherit
    `BaseOverlay`; AST sweep confirms. Allowlist for `_AliasMeta`-mapped classes.

## Test plan

- F2 keystroke does not raise `AttributeError`; usage overlay shows; Esc restores
  focus to the previously focused widget.
- F1 keystroke same (keymap overlay).
- `InterruptOverlay.present(replace=True)` called twice → modal stack has exactly
  one `InterruptOverlay` entry; Esc dismisses cleanly with no stale entry.
- Import `overlays._legacy` with the `_cfg_*` imports absent → raises `ImportError`
  (no silent no-op fallback).
- Parametrised: every permanent overlay subclass — show → dismiss → assert
  `_modal_registered` is False and modal stack is empty.
- Forced unmount of a shown permanent overlay → modal stack is empty afterwards
  (no leak via `_modal_registered` guard).
- HistorySearchOverlay focused → Ctrl+C does NOT call `action_dismiss`; global
  interrupt handler sees the event.

## Out of scope

Aliased class metaclass `_AliasMeta` redesign (the latent footgun where
`isinstance` is mode-aware but `query_one` is not) — track separately.
