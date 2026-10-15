# TUI Spec 35 — Composer/overlays V: single case-policy + super-chain audit + per-instance state for overlays

**Date:** 2026-05-15
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-15-tui-deep-audit-v5.md` (composer/overlays slice CMO5-1..16; cross-slice themes 3, 5)
**Slice findings:** `/home/xush/.hermes/audit-v5-2026-05-15/composer_overlays.md`
**Severity:** HIGH (CMO5-1..4); MED (CMO5-5..12); LOW (CMO5-13..16)
**Test file:** `tests/tui/test_composer_overlays_v.py`
**Estimated tests:** ~26 + 3 new invariant classes (ILCASE-1, ILSUPER-CHAIN-1, ILMIXIN-INIT-1)

---

## Summary

Three classes of issue survived Specs 23/29:

1. **Three case policies for slash-command identity** (CMO5-3, CMO5-6) — submit gate case-sensitive vs autocomplete case-insensitive vs picker case-insensitive. Autocomplete shows what submit rejects.
2. **Super-chain swallow** still appears (CMO5-7, plus HYG5-1/10) — `HermesInput.on_unmount`, `tools_overlay.on_mount`, `nameplate`, `plan_panel` all swallow super. The 28028b57b fix didn't generalise.
3. **Class-attribute-as-instance-default footgun** (CMO5-12, CMO5-14) — `_PathCompletionMixin` and `ContextMenu._show_token` repeat the CMO4-4 pattern.

Plus a cluster of AnimConfigPanel / AnimGalleryOverlay modal protocol bugs (CMO5-1/2) and SkillPicker draft-stash misses (CMO5-4/8/9).

This spec adds **ILCASE-1**, **ILSUPER-CHAIN-1**, **ILMIXIN-INIT-1** as convergence gates.

---

## CMO5-1 [HIGH] AnimConfigPanel / AnimGalleryOverlay push modal AFTER focus + no `_capture_focus_caller`

### Problem

Both overlays grab focus before pushing modal, and never call `_capture_focus_caller`. Esc-restore breaks (`_focus_caller` is None). Both already inherit `ModalOverlayMixin` (lines 151 and 668 of `widgets/anim_config_panel.py`).

### Fix

At the START of `show()` in both classes, call `_capture_focus_caller()` BEFORE pushing modal or grabbing focus. Order: `_capture_focus_caller()` → push modal → grab focus.

### Tests (4)

---

## CMO5-2 [HIGH] AnimConfigPanel / AnimGalleryOverlay never stash live draft

### Problem

CMO3-14 `_stash_draft_before_inject` not applied. Opening either while a draft is in flight loses focus return; any later `inp.value =` from these panels wipes text.

### Fix

`_stash_draft_before_inject` exists in `ConfigOverlay` at `overlays/config.py:826`. The inverse (draft restoration) is done inline at `config.py:853-855` and `config.py:949-951` using `inp.load_text(self._draft_before_inject)`. Extract `_DraftStashMixin` to `hermes_cli/tui/input/_draft_stash_mixin.py`:

```python
class _DraftStashMixin:
    _draft_before_inject: "str | None" = None

    def _stash_draft_before_inject(self) -> None:
        inp = self.app.query_one(HermesInput)
        self._draft_before_inject = inp.text

    def _restore_draft_after_dismiss(self) -> None:
        if self._draft_before_inject is not None:
            inp = self.app.query_one(HermesInput)
            inp.load_text(self._draft_before_inject)
            self._draft_before_inject = None
```

Both `AnimConfigPanel` and `AnimGalleryOverlay` inherit this mixin. `ConfigOverlay` also inherits it — delete the original `_stash_draft_before_inject` method at `config.py:826` and replace the two inline restoration blocks at `config.py:853-855` and `config.py:949-951` with `self._restore_draft_after_dismiss()` calls. No duplication.

### Tests (3)

---

## CMO5-3 [HIGH] `_is_known_slash_command` case policy mismatch

### Problem

`_is_known_slash_command` in `services/keys.py` lowercases `cmd` for comparison:
```python
cmd = parts[0].lower()
known = getattr(inp, "_slash_commands", [])
if cmd not in known:  # but _slash_commands may hold mixed-case keys
```
`_slash_commands` / `_slash_subcommands` (the actual attribute names — not `_slash_registry`) are populated with mixed-case keys. Submit normalises input but compares against un-normalised registry. Autocomplete shows what submit rejects.

### Fix

Single helper `_normalize_slash_key(s: str) -> str` (lowercases + strips). The registry attributes are `_slash_commands` and `_slash_subcommands` (not `_slash_registry` — that name doesn't exist). All three callsites (submit gate in `services/keys.py`, autocomplete, picker) normalise keys via this helper before lookup. Populate `_slash_commands` with lowercased keys at registration time.

### Invariant gate — ILCASE-1

AST walk: every `_is_known_slash_command` / `_show_subcommand_completions` / SkillPicker filter access to `_slash_commands` / `_slash_subcommands` or skill set must route through `_normalize_slash_key`. Direct `.lower()` calls in these methods are flagged.

### Tests (5)

---

## CMO5-4 [HIGH] `SkillPickerOverlay._dispatch_selected` order bug

### Problem

Current order at `skill_picker.py:356`: dismiss overlay → write `inp.value` → call `action_submit()`. The `inp.value =` write re-triggers `_update_autocomplete` while `assist=PICKER` is still the active state (dismiss doesn't clear assist). `_update_autocomplete` then sees PICKER and may re-fire completion. Dismiss fires before the value is set, so autocomplete state is stale for one frame.

### Fix

Reorder: write `inp.value` first → call `action_submit()` (which internally calls `_resolve_assist(NONE)`, transitioning out of PICKER state before submitting). The explicit `self.dismiss_overlay()` at line 356 becomes redundant (picker dismiss happens via `_resolve_assist`) and should be removed.

### Tests (3)

---

## CMO5-5..12 [MED]

### CMO5-5 — CC-12 ASSIST-clear fires before bash-passthrough early return

Move the ASSIST-clear AFTER the bash-passthrough early-return path. Test: 1.

### CMO5-6 — `_show_subcommand_completions` case-insensitive filter vs case-sensitive registry

Resolved by ILCASE-1.

### CMO5-7 — `HermesInput.on_unmount` does not chain `super().on_unmount()`

Add `super().on_unmount()`. ILSUPER-CHAIN-1 enforces.

### CMO5-8 — `_open_skill_picker` reuse path: `set_filter` without re-capturing `focus_caller`

Re-snapshot at every reuse invocation.

### CMO5-9 — SkillPicker Tab path writes `inp.value =` without `_history_loading` guard

The Tab-path `inp.value =` should be guarded to prevent the history watch from firing on a programmatic write. Use inline flag: `self._history_loading = True` → write `inp.value` → `self._history_loading = False` (matching the pattern at `_history.py:240-247`). There is no `_history_loading_ctx()` context manager — use the flag directly.

### CMO5-10 — `InterruptOverlay._activate` render exception leaves overlay visible-but-pushed

Wrap `_render_current` in `try/except`; on exception, call `_teardown_current` and pop modal.

### CMO5-11 — `_resolve_assist` GHOST→GHOST empty-suggestion clears without watch update

Always write watch_assist when suggestion changes (even to empty).

### CMO5-12 — `_PathCompletionMixin` 3 class-level fields not per-instance-initialised

Move `_path_overlay_pending`, `_overlay_commands_only`, `_current_search_cwd` initialisation into `HermesInput.__init__`. ILMIXIN-INIT-1 enforces.

---

## Invariant gates

### ILSUPER-CHAIN-1

Gate already exists in `tests/tui/test_hygiene_v.py` (Spec 37). This spec extends it: verify the gate covers `on_unmount` as well as `on_mount`, and that `HermesInput.on_unmount` (CMO5-7) now passes. No new gate class — add CMO5-7 as a targeted production fix and confirm the existing gate catches the violation.

### ILMIXIN-INIT-1

For every Mixin class with a class-level `_*` attribute holding a mutable type (list, dict, set) or an int/bool that's bumped (`+= 1`), assert the host class's `__init__` re-initialises that attribute per-instance.

### ILCASE-1

See CMO5-3.

---

## CMO5-13..16 [LOW]

### CMO5-13 — `_pre_lock_disabled` initial value hardcoded `False` instead of mirroring `self.disabled`

`_pre_lock_disabled` is initialised to `False` at `__init__` (`widget.py:201`) but the widget may be created with `disabled=True`. If `_set_input_locked(True)` never runs, the saved value is stale. Fix: initialise as `self._pre_lock_disabled = self.disabled` so the first lock/unlock cycle round-trips correctly.

### CMO5-14 — `ContextMenu._show_token` class-level default overlaps per-instance init

Drop class-level default. Caught by ILMIXIN-INIT-1.

### CMO5-15 — `MinSizeBackdrop.dismiss_overlay` no-op but inherits action_dismiss_modal

Override `action_dismiss_modal` to return False (consume + ignore) so the backdrop is non-dismissable.

### CMO5-16 — `_set_overlay_mode(slash_only=True)` race with pending path batch

Cancel the pending batch token on mode change.

---

## Files Changed

**Modified**
- `hermes_cli/tui/input/widget.py` — CMO5-3 `_normalize_slash_key` + registry normalisation, CMO5-4 dispatch order fix, CMO5-5 ASSIST-clear ordering, CMO5-7 `on_unmount` super() call, CMO5-9 Tab-path guard, CMO5-11 watch_assist on GHOST→GHOST, CMO5-12 `_PathCompletionMixin` fields init, CMO5-13 `_pre_lock_disabled` init
- `hermes_cli/tui/input/_path_completion.py` — CMO5-12 remove class-level field defaults
- `hermes_cli/tui/services/keys.py` — CMO5-3 `_is_known_slash_command` uses `_normalize_slash_key`
- `hermes_cli/tui/overlays/skill_picker.py` — CMO5-4 dispatch order, CMO5-8 `set_filter` re-captures focus_caller
- `hermes_cli/tui/widgets/anim_config_panel.py` — CMO5-1 `_capture_focus_caller()` in both `show()` methods, CMO5-2 draft stash/restore
- `hermes_cli/tui/overlays/interrupt.py` — CMO5-10 `_activate` try/except
- `hermes_cli/tui/context_menu.py` — CMO5-14 drop class-level `_show_token` default
- `hermes_cli/tui/min_size_overlay.py` — CMO5-15 `action_dismiss_modal` override
- `hermes_cli/tui/app.py` — CMO5-8 `_open_skill_picker` re-capture on reuse, CMO5-16 cancel pending batch on mode change
- `hermes_cli/tui/overlays/config.py` — CMO5-2 extract `_DraftStashMixin`

**New**
- `hermes_cli/tui/input/_draft_stash_mixin.py` — `_DraftStashMixin` extracted from `ConfigOverlay`
- `tests/tui/test_composer_overlays_v.py`

---

## Implementation order

1. ILSUPER-CHAIN-1 (already exists — verify covers `on_unmount`) + CMO5-7 — production fix for `HermesInput.on_unmount`.
2. ILMIXIN-INIT-1 + CMO5-12 + CMO5-14 — gate + sweep.
3. ILCASE-1 + CMO5-3 + CMO5-6 — gate + sweep.
4. CMO5-1/2 — MODANIM hardening + draft stash extraction.
5. CMO5-4 — dispatch order bug.
6. CMO5-5/8/9/10/11 in parallel.
7. CMO5-13/15/16 polish.

## Convergence criterion

ILCASE-1, ILSUPER-CHAIN-1, ILMIXIN-INIT-1 all green. The 28028b57b super-chain pattern will not silently recur on any future mixin/widget addition.
