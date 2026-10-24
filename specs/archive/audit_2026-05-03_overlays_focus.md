# Audit 2026-05-03 — Overlay / Modal / Focus-Nav Surface

**Auditor:** Opus 4.7 deep-audit subagent
**Date:** 2026-05-03
**Scope:** `hermes_cli/tui/overlays/`, `min_size_overlay.py`, `drawbraille_overlay.py`,
`context_menu.py`, `tools_overlay.py`, `browse_minimap.py` and related browse code,
`session_widgets.py`, `session_manager.py`, focus/scroll-related parts of `app.py`.
**Concepts cited:** `2026-04-28-focus-nav-concept.md` (W-1..W-17 / Z- / M- / S- / R- / B- /
F- / D-rules, AT-* tasks), `spec_mod_modal_arbiter.md` (MOD-1..8 + IL-M1),
`spec_mod_legacy_overlay_migration.md`, `feedback_textual_mixin_bindings_invisible.md`.

**Counts:** 4 HIGH · 7 MED · 4 LOW (15 total)

---

## HIGH

### H-1 — `AnimConfigPanel` is a focus-trapping modal but bypasses `ModalOverlayMixin` and `_modal_stack`

**Files:** `hermes_cli/tui/widgets/anim_config_panel.py:153-468`
**Rule:** SPEC-MOD MOD-2 ("Every overlay that uses --modal MUST inherit this mixin"),
focus-nav concept M-3 ("Trap is explicit"), IL-M1 (mixin-only `--modal` writes).

**Finding.** `AnimConfigPanel(Widget)` declares its own `BINDINGS` with
`Binding("escape", "dismiss", priority=True)` and traps focus via `on_blur`
(`anim_config_panel.py:366-379`: "while visible, never let focus escape the panel"
re-calls `self.focus()`). It is shown on the overlay layer
(`layer: overlay`, `anim_config_panel.py:169`), takes app focus
(`self.focus()` in `show()`, line 215), restores `HermesInput` focus on dismiss
(line 362), and is reachable via `ctrl+shift+a` plus `/anim config`. By every
behavioural criterion in the modal-arbiter spec it is a modal overlay.

But:
1. Does **not** inherit from `ModalOverlayMixin`.
2. Never calls `self.app.push_modal(self)` / `pop_modal(self)`.
3. Never adds the `--modal` CSS class — so `app.is_modal_active()` returns False
   and `top_modal()` returns whichever overlay is below it. A modal stack racing
   with this panel (e.g. user opens `AnimConfigPanel` then triggers an
   `InterruptOverlay` from a background-finalising agent) reports the interrupt
   as "top modal" while the AnimConfigPanel keyboard-traps. M-3 (trap is
   explicit) is silently violated; SkillPicker's `is_modal_active()` guard at
   `app.py:2822-2828` will let SkillPicker mount on top of AnimConfigPanel.
4. IL-M1 (test_invariants.py:1479) **does not catch this** because the rule keys
   on `--modal` add/remove sites and AnimConfigPanel never adds `--modal`. The
   gate is too narrow — H-1 is the kind of regression IL-M1 was supposed to
   prevent but does not.

**Fix.** Migrate `AnimConfigPanel` to the `ModalOverlayMixin` permanent-widget
pattern (compare `ConfigOverlay` `overlays/config.py:65-233`):
- Inherit `class AnimConfigPanel(ModalOverlayMixin, Widget):`.
- In `show()` after `self.add_class("--visible")`: `self._capture_focus_caller();
  self.app.push_modal(self); self.add_class("--modal")`.
- In `action_dismiss()`: capture target, `self.remove_class("--visible",
  "--modal"); self.app.pop_modal(self)`, then focus restore via `self._restore_focus_to()`.
- Strip the inline `Binding("escape", "dismiss", priority=True)` from BINDINGS
  *only after* confirming via `_merge_bindings()` that `action_dismiss_modal` is
  visible — per `feedback_textual_mixin_bindings_invisible.md` mixin BINDINGS are
  invisible, so the `escape` binding likely needs to remain on the concrete
  class. Renaming `action_dismiss` → `action_dismiss_modal` is one option;
  another is to keep the local binding but let it call `self.dismiss_overlay()`
  so push/pop bookkeeping runs.

### H-2 — `AnimGalleryOverlay` has the same arbiter bypass

**Files:** `hermes_cli/tui/widgets/anim_config_panel.py:731-865`
**Rule:** Same as H-1 (MOD-2, M-3, IL-M1).

**Finding.** Identical pattern: `class AnimGalleryOverlay(Widget)` with
`Binding("escape", "dismiss", priority=True, ...)` (line 755), `can_focus = True`
(line 764), `self.focus()` in show (line 779), `action_dismiss` restoring
HermesInput (line 850) — but no mixin, no `push_modal`, no `--modal` class.

**Fix.** Same shape as H-1.

### H-3 — `KeymapOverlay` (F1 keymap reference) is modal-by-behaviour but bypasses arbiter

**Files:** `hermes_cli/tui/widgets/overlays.py:258-394`
**Rule:** MOD-2, M-3, IL-M1.

**Finding.** `class KeymapOverlay(Widget)` defines its own
`Binding("escape", "dismiss", "Close", priority=True)` (line 280) and three
priority bindings that swallow escape/F1/q. It is on the overlay layer
(line 263), shown via `--visible`, dismissed by `action_dismiss` that calls
`self.remove_class("--visible")` and focuses HermesInput
(`overlays.py:387-393`). No `ModalOverlayMixin` inheritance, no `push_modal`/
`pop_modal`, no `--modal` class. Same shape as H-1/H-2 — ratifies that
`HistorySearchOverlay` was migrated but `KeymapOverlay` (also in the same file)
was missed.

**Fix.** Migrate to `class KeymapOverlay(ModalOverlayMixin, Widget):` permanent
pattern; toggle `--modal` and stack on each F1 show/dismiss. Keep the explicit
`Binding("escape"…)` on the concrete class for mixin-bindings-invisible reasons.

### H-4 — `ToolPanelHelpOverlay` (?-help over focused ToolPanel) bypasses arbiter and is in `_legacy.py`

**Files:** `hermes_cli/tui/overlays/_legacy.py:310-454`
**Rule:** MOD-2, M-3, IL-M1, R-1 (focus restoration discipline).

**Finding.** `class ToolPanelHelpOverlay(Widget)` (line 310) — base class is
plain `Widget`, not `ModalOverlayMixin`. It owns:
- `on_key` swallowing `escape`/`question_mark` (line 453-455) — inline
  `event.key ==` dispatch outside the B-1 carve-out list.
- `action_dismiss` that calls `self.remove_class("--visible")` and focuses
  HermesInput (line 443-449).
- No `push_modal`/`pop_modal`, no `--modal` class.

R-1 also leaks: this overlay opens *over a focused ToolPanel* (per Z-6 it should
restore focus to the prior tool block), but `action_dismiss` always calls
`self.app.query_one(HermesInput).focus()` — focus is forced to compose, not back
to the tool block. Concept R-1 says "Closing an overlay returns focus to the
zone that opened it (recorded at open time)"; this overlay records nothing.

**Fix.** Migrate to `class ToolPanelHelpOverlay(ModalOverlayMixin, Widget):`,
permanent-widget pattern. Override `_restore_focus_to()` to return the saved
`_focus_caller` (which would be the ToolPanel) rather than forcing
`HermesInput`. Also retire the `on_key` event-key string match and replace with
`BINDINGS` entries (`escape`, `question_mark`) per B-1.

---

## MED

### M-1 — `ContextMenu.dismiss_overlay` focus-restore is gated by `app.focused is self` (regression after `on_blur`)

**Files:** `hermes_cli/tui/context_menu.py:281-304`
**Rule:** R-1 (focus restoration after dismissal), R-2 (context-menu close
returns focus to the recorded opener).

**Finding.** `dismiss_overlay()` ends with:
```python
if target is not None and self.app.focused is self:
    target.focus()
```
The `self.app.focused is self` gate exists to avoid re-focusing during click-on-item dispatch. But `on_blur` (line 310-312) calls `self.dismiss()` → `dismiss_overlay()` after focus has *already* moved off the menu — so by the time the gate is evaluated, `self.app.focused` is not the menu. Result: dismiss-via-blur silently skips focus restore, leaving focus on whatever stole it (which may be a tool block descendant, violating R-2's "return to the recorded opener").

**Fix.** Track the dismissal *cause*. Either:
- Always restore the saved `_prev_focus` / `_focus_caller` regardless of current
  focus owner (the simpler and spec-aligned choice), letting the caller-action
  path opt out by setting a "skip focus restore" flag.
- Or split into `dismiss_overlay(restore_focus: bool = True)` and have
  `on_blur` call it with `restore_focus=False` if blur was caused by user click,
  and `True` if by Esc / programmatic close.

### M-2 — `_user_scrolled_up = False` setter silently coerces `JUMPED` → `PINNED`

**Files:** `hermes_cli/tui/widgets/output_panel.py:89-92`,
write site at `hermes_cli/tui/app.py:1460`.
**Rule:** W-11 (ScrollState tri-state), S-1 (auto-pin only when pinned),
focus-nav concept SCROLL axis.

**Finding.** The setter:
```python
@_user_scrolled_up.setter
def _user_scrolled_up(self, v: bool) -> None:
    self.scroll_state = ScrollState.ANCHORED if v else ScrollState.PINNED
```
collapses three states into two. If `scroll_state` was `JUMPED` (set by
`services/browse.py:305, 429`), any code that writes `panel._user_scrolled_up =
False` (compatibility shim) will downgrade to `PINNED` and re-enable auto-pin —
violating the S-3/S-1 contract that browse-jump cells should remain
non-auto-pinning. The write at `app.py:1460` (`panel._user_scrolled_up = False`
just before user-submit re-pin) is the user-submit re-pin path so it's
intentional, but the setter is also reachable from `OutputPanel.watch_scroll_y`
(line 140: `self._user_scrolled_up = False` when `scroll_y >= max_scroll_y - 1`)
which currently overrides JUMPED state without going through the explicit
catchup binding (S-2 says catchup is explicit; this is implicit reset).

**Fix.** Make the setter assert/clamp by inspecting current `scroll_state`:
```python
@_user_scrolled_up.setter
def _user_scrolled_up(self, v: bool) -> None:
    if v:
        if self.scroll_state == ScrollState.PINNED:
            self.scroll_state = ScrollState.ANCHORED
        # already ANCHORED or JUMPED — preserve
    else:
        self.scroll_state = ScrollState.PINNED  # explicit catchup
```
Then audit `watch_scroll_y` to call `action_scroll_to_latest` semantics rather
than the boolean shim. Add an invariant test: writing
`panel._user_scrolled_up = False` after `panel.scroll_state = JUMPED` and
asserting `scroll_state` did not silently transition.

### M-3 — `_modal_stack` not consulted by `AnimConfigPanel` / `AnimGalleryOverlay` / `KeymapOverlay` / `ToolPanelHelpOverlay`

**Rule:** MOD-1 ("`HermesInput.action_*` and other input-side handlers consult
`app.is_modal_active()` instead of probing individual overlay classes").

**Finding.** Side-effect of H-1..H-4. `HermesInput` and other zone-layer
widgets check `app.is_modal_active()` to suppress global binding fall-through.
With four real overlay types not registering, `is_modal_active()` lies, so a
plain-letter global like `o`/`i` *can* fire while AnimConfigPanel is up
(provided focus moves off the panel for any reason — which `on_blur` re-traps,
but the timing is racy).

**Fix.** Closed by H-1..H-4. List separately so the convergence reviewer can
check that **every** overlay that owns Esc and `priority=True` either inherits
the mixin or carries an explicit `# il-m1: <reason>` exemption.

### M-4 — `ContextMenu` `on_key` inline `event.key` dispatch (B-1 carve-out is for *escape*; up/down/enter went through BINDINGS but blur-restore is missing)

**Files:** `hermes_cli/tui/context_menu.py:310-312`.
**Rule:** B-1 ("Declared, not invented" — `event.key ==` only inside annotated
chord-prefix paths).

**Finding.** `ContextMenu.on_blur` is OK (it's a Textual lifecycle hook, not an
inline key match), but the contextual issue is M-1 above — blur path doesn't
restore. Documenting separately because a fix in M-4 may overlap M-1.

**Fix.** Same as M-1.

### M-5 — Tools overlay `on_key` inline escape match races BINDINGS

**Files:** `hermes_cli/tui/tools_overlay.py:609-615`
**Rule:** B-1 (declared not invented), B-2 (no layer skipping).

**Finding.** `ToolsScreen.on_key` does:
```python
if event.key == "escape":
    fi = self.query_one("#filter-input", Input)
    if fi.display:
        ... event.prevent_default()
```
This is an intentional carve-out (filter-input dismiss before the screen-level
escape binding), but it isn't in the B-1 carve-out list in the concept doc, and
there is no comment naming the layer per B-1 contract. Without
`event.prevent_default()` (only called inside the `if fi.display:` branch),
escape falls through to the BINDINGS-level `action_dismiss_overlay` — but the
filter-input may already be focused and consume escape itself; non-deterministic
race.

**Fix.** Either (a) add a B-1 annotation comment naming the editing layer and
add `event.stop()` after `prevent_default()`, or (b) replace the on_key handler
with a higher-priority filter-input-scoped binding that owns Esc only when
`fi.display`.

### M-6 — `BrowseMinimap.on_mount` silently swallows `register_skin_callback` failure

**Files:** `hermes_cli/tui/browse_minimap.py:48-52`.
**Rule:** Project CLAUDE.md exception-handling discipline ("never silently
swallow exceptions"). Also a soft regression vs `spec-mmp-render.md` (cache
must invalidate on skin change).

**Finding.** `try: self.app.register_skin_callback(self._on_skin_changed) except
AttributeError: _log.debug(...)`. If the test env presents an app shim without
`register_skin_callback`, the minimap will never invalidate `_accent_cached` /
`_viewport_bg_cached` on theme change, and the user will silently see stale
colours. The catch is correct in production (real HermesApp always has the
method), but the fact that `AttributeError` is the only swallowed type
forces a non-Hermes test app to crash on a typo. Concept-doc-wise this is a
regression risk for `spec-mmp-render.md` MMP-H1 (accent cache).

**Fix.** Check `hasattr(self.app, "register_skin_callback")` first; if absent,
log `_log.debug` once at INFO level (to surface during test bring-up) instead
of swallowing the AttributeError. Or document the swallow more loudly with the
project rule's "explicit comment explaining why swallowing is correct."

### M-7 — `ContextMenu.on_mount` no-op makes mount-time browse capture impossible

**Files:** `hermes_cli/tui/context_menu.py:146-150`.
**Rule:** R-2 ("opener … if no Textual focus existed (e.g. opened over a
browse-flashed target — F-2), the fallback is to re-add `--browse-focused` to
the prior target").

**Finding.** `ContextMenu.on_mount` is a no-op pass; the comment says "modal
registration happens lazily in show()". The browse-target capture *is* lazy in
`show()` line 257-259 (`_opener_browse_target = next((w for w in
self.app.query(".--browse-focused")), None)`), which is correct. But the
capture relies on the browse-focused class still being on the prior block at
the time `show()` runs — and various paths (browse cursor advance, tool unmount)
can clear it before `show()` is called. The opener-restore in
`dismiss_overlay()` (line 287-292) re-adds `--browse-focused` blindly without
checking whether the captured widget is still mounted. If unmounted between
show and dismiss, the `add_class` call falls through the broad `except
Exception` (line 291).

**Fix.** Before `add_class`, guard with `is_mounted` check explicitly; log the
unmounted case so the audit-task R-2 forward-gate has telemetry.

---

## LOW

### L-1 — `MinSizeBackdrop.update_size` swallows widget update with bare `except Exception`

**Files:** `hermes_cli/tui/min_size_overlay.py:49-54`.
**Rule:** Project CLAUDE.md: every except block must re-raise, log, or have an
explicit comment.

**Finding.** The `_log.debug(...)` is in MinSizeBox.update_size at line 53-54,
not the outer block — actually OK. False alarm on closer read; left as L-1
documentation note rather than a finding. **No action needed.**

### L-2 — `_SessionsTab` button handlers swallow exceptions with WARN-only telemetry

**Files:** `hermes_cli/tui/session_widgets.py:213-256`.
**Rule:** Exception-handling discipline; not focus-nav per se.

**Finding.** Each button handler ends with `except Exception:
_log.warning(..., exc_info=True)`. Because the user just clicked a button and
nothing happened visibly, a **user-facing flash hint** ("session switch failed
— see log") is the right surface. Currently failures vanish into the log file.

**Fix.** Add `self.app._flash_hint(...)` next to the `_log.warning` call so the
user sees the failure feedback (concept M-1 "no silent consumption").

### L-3 — `BrowseMinimap` falls back to bundled-default colours when `get_css_variables` fails — but only logs at DEBUG

**Files:** `hermes_cli/tui/browse_minimap.py:67-68, 84-85, 94-95`.
**Rule:** SPEC-CSS-1..7 (skin var diagnostic logging at WARNING when fallback
fires). The CSS-1..7 spec promised WARNING-level logs at every fallback site.

**Finding.** Three swallow sites in BrowseMinimap (`_viewport_bg_cached`
fetch, `_refresh_accent`, on-skin-change refresh) all log at DEBUG. The project
memory entry `Skin Var Diagnostics CSS-1..7` says WARNING with `IL-S1` invariant.

**Fix.** Demote the debug→warning at these three sites to align with the
diagnostic contract; add to IL-S1 lint coverage.

### L-4 — `_NotifyListener` (session_manager.py:213) — no graceful unsubscribe path; orphan thread risk

**Files:** `hermes_cli/tui/session_manager.py:213+` (need full read for
confirmation, signal-only finding).
**Rule:** Exception/lifecycle hygiene.

**Finding.** Class name suggests fanout to a notification queue; combined with
the SessionsService teardown ordering, an unsubscribe miss could leave a
listener thread alive past app shutdown. Only flagged here for follow-up
inspection; not validated against a spec.

**Fix.** Confirm unsubscribe is wired in `SessionsService.shutdown()`; add a
`try: listener.stop()` to the teardown path and assert in a regression test.

---

## Summary

- **HIGH (4)** — H-1..H-4 are four overlay classes (`AnimConfigPanel`,
  `AnimGalleryOverlay`, `KeymapOverlay`, `ToolPanelHelpOverlay`) that own
  Esc with `priority=True` and trap focus, but bypass `ModalOverlayMixin`,
  never call `push_modal`/`pop_modal`, and never set `--modal`. IL-M1's
  current shape misses this class because it keys on `--modal` writes.
- **MED (7)** — Top three: M-1 ContextMenu blur dismiss skips focus restore;
  M-2 `_user_scrolled_up` setter coerces JUMPED→PINNED; M-3..M-7 follow-on
  arbiter / B-1 / R-2 / CSS-diagnostics fall-out from H-1..H-4 and minimap
  surface.
- **LOW (4)** — L-1 false alarm; L-2 user-feedback gap; L-3 debug→warning
  upgrade for SPEC-CSS alignment; L-4 listener-teardown follow-up.

### Top three HIGH IDs

1. **H-1** — AnimConfigPanel arbiter bypass (full keyboard-trap modal not in `_modal_stack`)
2. **H-2** — AnimGalleryOverlay arbiter bypass (same shape as H-1)
3. **H-3** — KeymapOverlay arbiter bypass (F1 reference card)

### Recommended IL-M1 widening

The current `IL-M1` AST gate keys on `add_class("--modal")` /
`remove_class("--modal")` calls. Extend it to also flag any class with
**all three** of:
- `BINDINGS` containing `Binding("escape", ..., priority=True, ...)` and
- `can_focus = True` (or `Widget` subclass with `self.focus()` call) and
- `layer: overlay` in `DEFAULT_CSS`.

A class hitting that triple must inherit `ModalOverlayMixin` or carry an
explicit `# il-m1: <reason>` exemption. This catches H-1..H-4 mechanically.
