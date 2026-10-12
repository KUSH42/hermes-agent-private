# Composer Doc/Code Drift Closure (SPEC-CMPDRIFT)

**Status:** APPROVED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** CMP-H1, CMP-H3, CMP-H4 (HIGH), CMP-M1, CMP-M2, CMP-M3, CMP-M4, CMP-M5, CMP-M9, CMP-M10, CMP-M11, CMP-M12 (MED)
**Test file:** `tests/tui/test_composer_doc_code_drift.py`
**Estimated tests:** ~16
**Audit:** `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`

CMP-H2 (anim panels modal arbiter) is handled separately in `spec_mod_anim_panels.md` because it touches the modal arbiter contract.

---

## CMPDRIFT-1 (HIGH) — Close the `Alt+$` decision

### Problem

`docs/composer-concept.md:314` (v1.2 changelog §10) declares `Alt+$` REMOVED 2026-05-02. But:
- `hermes_cli/tui/services/keys.py:105-121` still dispatches `Alt+$ → app._open_skill_picker(trigger_source="chord")`.
- `hermes_cli/tui/services/keys.py:654` microcopy: `"Unknown skill: ${name}  (Alt+$ for picker)"`.
- `hermes_cli/tui/overlays/skill_picker.py:113` parameter comment: `# CMP-2: always "prefix"; parameter kept for call-site compat` — false claim.

### Decision

**Pick (a) remove the chord** — `$`-prefix has shipped, is documented as canonical, and the chord-vs-prefix distinction adds two code paths for one feature. Reverting v1.2 §10 would also work but requires re-justifying the chord's existence.

### Fix

1. Delete the `Alt+$` binding and dispatch in `services/keys.py:105-121`.
2. Rewrite the L654 microcopy: `"Unknown skill: ${name}  (type $ to open picker)"`.
3. Update the `trigger_source` annotation to `Literal["prefix", "banner"]` (chord removed, banner added by CMPDRIFT-3). Existing call sites use `"prefix"`. No parameter removal needed.
4. Update SkillPickerOverlay docstring (`overlays/skill_picker.py:41-45`) to remove chord references and state that valid trigger sources are `"prefix"` (typed `$`) and `"banner"` (startup banner button).

### Tests

- `test_alt_dollar_binding_not_registered`
- `test_unknown_skill_microcopy_does_not_mention_alt`
- `test_skill_picker_overlay_trigger_source_includes_banner_excludes_chord`

---

## CMPDRIFT-2 (HIGH) — Widen ILASSIST-1 to cover `_resolve_assist_to_none`

### Problem

`hermes_cli/tui/input/widget.py:382`. `_resolve_assist_to_none` writes `self.assist = AssistKind.NONE`. The ILASSIST-1 `AssistWriteVisitor` (in `tests/tui/test_composer_assist_consolidation.py:242`) only forbids writes outside `_resolve_assist`, allowing any other helper name to slip through. CC-12's "single write site" invariant is no longer enforced.

### Fix

Two options:

**(a, preferred)** Widen the gate to an allowlist `{"_resolve_assist", "_resolve_assist_to_none"}`. Document that any future helper must be added explicitly.

**(b)** Inline `_resolve_assist_to_none` back into `_resolve_assist` as a `kind=NONE` shortcut branch and delete the helper.

### Tests

- `test_ilassist_1_allowlist_includes_resolve_assist_to_none`
- `test_ilassist_1_rejects_third_helper` (parametric — add a fake helper that writes `self.assist` and assert the gate fails).

---

## CMPDRIFT-3 (HIGH) — Startup banner uses canonical skill-picker entry point

### Problem

`hermes_cli/tui/widgets/startup_banner.py:59-61`:
```python
def action_open_skill_picker(self) -> None:
    from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
    self.app.push_screen(SkillPickerOverlay())
```
`push_screen` puts the overlay on Textual's screen stack — a different lifecycle from the modal arbiter / inline-Widget mounts used by every other call site (MOD-R2).

### Fix

```python
def action_open_skill_picker(self) -> None:
    self.app._open_skill_picker(trigger_source="banner")
```

Tests: `test_startup_banner_skill_picker_uses_app_open_skill_picker`, `test_startup_banner_skill_picker_integrates_with_modal_arbiter` (assert `has_focus_capturing_modal()` is True while the picker is up).

---

## CMPDRIFT-4..12 (MED) — Doc & widget consistency fixes

| ID | File | Fix |
|---|---|---|
| **CMPDRIFT-4** (M1) | `docs/composer-concept.md` L140, 142, 152, 337, 357, 360 | Replace `InputLegendBar.LEGENDS` with `InputLegendBar.LEGEND_ENTRIES`. Add a one-paragraph note that legend strings are programmatically assembled from `[(key, desc), ...]` tuples joined with `_SEP = " [dim]·[/dim] "`, not stored as flat literals. |
| **CMPDRIFT-5** (M2) | `hermes_cli/tui/widgets/input_legend_bar.py:127-129` | Iterate `LEGEND_ENTRIES.keys()` as the strip-class loop, instead of hard-coding 5 of the 6 keys. |
| **CMPDRIFT-6** (M3) | `hermes_cli/tui/input/_history.py:332, 347, 363, 270` | Replace `move_cursor((0, len(text)))` with the multi-line-aware `cursor_pos = len(text)` (the flat-offset setter at widget.py:511). Affects history-load, rev-search find, rev-search exit-without-accept. |
| **CMPDRIFT-7** (M4) | `hermes_cli/tui/tooltip.py:120-129` | Guard `on_unmount` reads with `getattr(self, "_tooltip_timer", None)` OR call `_ensure_tooltip_state()` first. |
| **CMPDRIFT-8** (M5) | `hermes_cli/tui/tools_overlay.py:258` | `class ToolsScreen(ModalOverlayMixin, Screen)` mixes two coordination surfaces. Recommend: keep `Screen` and drop the mixin, relying on Textual's own focus restore. Add a regression test asserting `top_modal()` is consistent across screen push/pop. |
| **CMPDRIFT-9** (M9) | `hermes_cli/tui/input/widget.py:261` (`on_unmount`) | `_cancel_dym_timer()` does not currently exist. Add it: `def _cancel_dym_timer(self) -> None: if self._dym_timer is not None: self._dym_timer.stop(); self._dym_timer = None` (mirroring the `_path_debounce_timer` guard at line 263-265). Then call it in `on_unmount`. |
| **CMPDRIFT-10** (M10) | `docs/composer-concept.md` (body, KIND section) — after the `OVERLAY` sub-bullet, before the `ASSIST` sub-bullet | Add a paragraph: _"Path completions (triggered by a trailing `/` or `~/`) defer the OVERLAY transition: the widget remains in NORMAL MODE until the first completion batch arrives. This avoids a brief flicker to MODE=COMPLETION if the path resolves instantly. CMO3-10."_ |
| **CMPDRIFT-11** (M11) | `tests/tui/test_invariants.py` | Add AST sweep asserting the old action names (`action_history_prev_prompt`, `action_history_next_prompt`) are absent project-wide. |
| **CMPDRIFT-12** (M12) | `hermes_cli/tui/context_menu.py:344-348` | Delete the redundant on_key Esc handler; let `ModalOverlayMixin.action_dismiss_modal` (declared by ContextMenu itself, since mixin BINDINGS are invisible) handle it. Update `_modal_mixin.py:48` docstring to state mixin BINDINGS are invisible; subclasses MUST redeclare. |

Tests: one per MED item, asserting the documented behaviour.

---

## Convergence

After landing this spec:
- `composer-concept.md` v1.3: clean of Alt+$, references to LEGEND_ENTRIES, documents deferred-OVERLAY.
- ILASSIST-1 gate covers both helpers.
- Skill picker has exactly one entry point (`app._open_skill_picker`).
- Re-audit composer surface: target ≤2 MED, 0 HIGH.
