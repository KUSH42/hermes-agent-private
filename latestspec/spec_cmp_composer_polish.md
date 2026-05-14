# Composer + Overlay UX Polish (SPEC-CMP)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** CMP-1..17
**Test file:** `tests/tui/test_composer_polish.py`
**Estimated tests:** ~22
**Concept doc:** `docs/composer-concept.md` — close drift §9, §10, §12; add width-conditional placeholder clause and `update_suggestion` legend-respect clause.

---

## Summary

Composer functions correctly but the surface has accumulated 17 polish defects across discoverability, mode visibility, autocomplete behaviour, and overlay redundancy. None require new contract surface.

---

## CMP-1 — Width-conditional placeholder

### Problem

`input/widget.py:153` hard-codes 47-char `Type a message · @file · /cmd · $skill · !shell`. Under ~60 cols clips to `… · /cm`; user loses sigil discovery.

### Fix

Modify `_refresh_placeholder()` at `input/widget.py:272` — the method already exists but lacks the width check. Add width computation and short/long branch; wire to `on_resize`.

```python
def _refresh_placeholder(self) -> None:
    cols = self.app.size.width if self.app else 80
    if cols < 60:
        self.placeholder = "Type a message  ·  ? for help"
    else:
        self.placeholder = "Type a message · @file · /cmd · $skill · !shell"
```

### Concept-doc

`composer-concept.md` §MODE NORMAL — note placeholder is width-conditional.

### Tests

- `test_placeholder_short_under_60`
- `test_placeholder_full_at_80`
- `test_placeholder_refreshes_on_resize`

---

## CMP-2 — Strip dead `Alt+$` chord references

### Problem

`overlays/skill_picker.py:41-45` docstring still mentions removed trigger; `trigger_source="prefix"` parameter has no `chord` caller.

### Fix

Strip the chord mention from the `trigger_source` docstring at `skill_picker.py:41-45` AND hard-default `trigger_source="prefix"` — remove the parameter from the signature entirely, making it a constant. Close composer-concept §10 drift entry.

### Tests

- `test_skill_picker_no_chord_branch_in_docstring`
- `test_trigger_source_param_removed_or_constant`

---

## CMP-3 — Single source for completion-overlay affordances

### Problem

`completion_overlay.py:166` and `widgets/input_legend_bar.py:40` show different verbs ("close" vs "cancel"), different keys (`↑↓` vs `Enter`).

### Fix

Legend bar is the truth. Delete `border_subtitle` from `completion_overlay.py:166`. Standardize legend verb to `cancel` (not `close`) in `input_legend_bar.py:40`. UX channel = legend only.

### Tests

- `test_completion_overlay_no_border_subtitle`
- `test_legend_for_completion_mode_canonical`

---

## CMP-4 — `_set_input_locked` preserves external disabled state

### Problem

`input/widget.py:302-329`. Lock-off unconditionally `self.disabled = False`, ignoring any external state.

### Fix

```python
def _set_input_locked(self, locked: bool) -> None:
    if locked:
        self._pre_lock_disabled = self.disabled
        self.disabled = True
    else:
        self.disabled = self._pre_lock_disabled
```

Also update the docstring at `input/widget.py:305-309` to reflect that external disabled state is now preserved (replacing the existing text "External `disabled` state is not preserved across lock cycles.").

### Concept-doc

`composer-concept.md` Glossary `Lock` — update clause; external `disabled` IS preserved across lock cycles.

### Tests

- `test_lock_preserves_external_disabled_true`
- `test_lock_preserves_external_disabled_false`
- `test_unlock_does_not_clobber_external_disable`

---

## CMP-5 — `update_suggestion` respects mode-owned legend

### Problem

`input/_history.py:384-420` calls `_hide_ghost_legend` unconditionally. During BASH mode the legend flickers on every keystroke.

### Fix

Modify `_hide_ghost_legend()` at `_history.py:34` to check `if not legend.has_class('--legend-ghost'): widget._sync_legend_to_mode(widget._mode); return` before calling `hide_legend()`. This prevents the method from hiding mode-owned legends during BASH mode keystrokes.

### Tests

- `test_hide_ghost_legend_noop_when_legend_is_mode`
- `test_bash_legend_stable_during_keystroke`

---

## CMP-6 — Skill picker empty-state and missing-description

### Problem

`overlays/skill_picker.py:198, 209, 230` — empty state has no action path; `or "no description"` indistinguishable from real description.

### Fix

- Empty install: `No skills installed · see /help skills` (capital N — update line 231 of `skill_picker.py`)
- Empty filter: `No skills match '{q}' · clear filter to see all` (capital N — update line 199 of `skill_picker.py`)
- Missing desc: apply `dim italic` at **two** call sites:
  - `skill_picker.py:210` (list row abbreviation): change `"[italic](undocumented)[/italic]"` → `Text("(undocumented)", style="dim italic")`
  - `skill_picker.py:245` (detail panel, `_NO_DESCRIPTION_FALLBACK`): change `"[dim]no description[/dim]"` → `Text("(undocumented)", style="dim italic")`

(Picks up shared empty-state pattern from SPEC-VOC VOC-5.)

### Tests

- `test_skill_picker_empty_install_message`
- `test_skill_picker_empty_filter_message`
- `test_skill_picker_undocumented_rendering`

---

## CMP-7 — Debounce did-you-mean hint

### Problem

`input/_autocomplete.py:128-138` re-fires per keystroke; mid-deletion flash.

### Fix

Wrap the inline hint logic at `_autocomplete.py:128-138` in a new private method `_maybe_show_dym_hint()`. In the caller, replace the inline call with:

```python
self._dym_timer = self.set_timer(0.5, self._maybe_show_dym_hint)
```

Cancel `_dym_timer` on keystroke so the hint only fires after 400-600 ms idle.

### Tests

- `test_dym_hint_debounced`
- `test_dym_hint_cancelled_on_keystroke`

---

## CMP-8 — Recoverable ERROR_FLASH

### Problem

`input/widget.py:292-294` truncates at 40 chars; user has no path to read the rest.

### Fix

When `len(text) > 40`, also call `self.app._flash_hint(text, level="error", duration=5.0)` so the full message appears in the toast channel. Placeholder still truncates for layout.

### Tests

- `test_long_error_routed_to_toast`
- `test_short_error_no_duplicate_toast`

---

## CMP-9 — Rev-search match counter

### Problem

`input/_history.py:287-320`. No match-count visibility. Close `composer-concept` drift §12.

### Fix

Track `match_idx`, `total_matches`. Placeholder: `reverse-i-search: git_  (3/5)`.

### Tests

- `test_rev_search_counter_initial`
- `test_rev_search_counter_cycles`
- `test_rev_search_no_matches`

---

## CMP-10 — Large-paste undo affordance

### Problem

`services/feedback.py:502-516` flashes `⎘  4096 chars pasted` for 1.2s. No undo hint.

### Fix

When `char_count > 500`, duration 3s + suffix ` · Ctrl+Z to undo`.

### Tests

- `test_big_paste_includes_undo_hint`
- `test_small_paste_no_undo_hint`

---

## CMP-11 — BASH-mode entry guard + first-entry hint

### Problem

`widget.py:771-774`. Leading `!` always enters BASH; `Ctrl+C` to exit wipes input. Close `composer-concept` drift §9.

### Fix

Bash detection requires `!` + word-char (rejects `!important note`). Modify `widget.py:785` — replace `self.text.startswith("!")` with `bool(re.match(r"!\w", self.text))`. First entry per session shows `Backspace at col 1 exits shell mode` in the bash hint (replaces "Ctrl+C to exit").

### Tests

- `test_bash_requires_word_char_after_bang`
- `test_bash_first_entry_hint_backspace`
- `test_bash_backspace_at_col_1_exits`

---

## CMP-12..17 — LOW polish

- **CMP-12** — `_key_color()` literal fallback removed; `input_legend_bar.py:46-52` — subscribe to `ThemeChanged` message; call `_rebuild_legend_bar()` on receipt.
- **CMP-13** — `overlays/skill_picker.py` — add `border_subtitle = 'Enter run · ? docs · Esc cancel'` as class attribute.
- **CMP-14** — `overlays/completion_overlay.py` — on `_path_overlay_pending` reactive change to `False`, add CSS class `--crossfade` with 200ms ease-out transition.
- **CMP-15** — `input_legend_bar.py:40` — add `('Ctrl+U', 'clear line')` and `('Ctrl+K', 'cut to end')` to completion and normal legends with `show=True`.
- **CMP-16** — `overlays/help_overlay.py` — when filter query returns empty results, mount `Static(f"no commands match '{q}'", classes='empty-state')`.
- **CMP-17** — Search `input/widget.py` for `_completion_hint`; if present and unwired, delete the reactive and any assignment sites. If absent, skip.

### Tests

- one per low item (6 total).

---

## Out of scope

- Voice/copy rewrites covered by SPEC-VOC.
- Glyph fixes covered by SPEC-DSR.

## Rollout

Single PR; ~22 tests. If `_pre_lock_disabled` (CMP-4) breaks test stubs, split into CMP-A (CMP-1, 2, 3, 6, 7, 12-17) and CMP-B (CMP-4, 5, 8, 9, 10, 11).
