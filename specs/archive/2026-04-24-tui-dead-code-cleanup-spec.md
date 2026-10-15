# TUI — Dead Code Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** D1–D7 (7 dead-file / dead-method clusters)
**Test file:** `tests/tui/test_dead_code_cleanup.py`
**Estimated tests:** 29 new; 4 existing test files updated; 3 test files deleted

---

## Summary

Removes five dead source files, one unimplemented queue module, one orphaned
probe module, and 21 zero-external-caller DEPRECATED forwarder methods from
`app.py`. All items have zero production callers. No runtime behaviour changes.
The DEPRECATED comment in `app.py` says "do not delete without migrating callers
first" — this spec migrates the handful of test call sites as part of the work.

---

## D1 — Delete `turn_phase.py` + `test_turn_phase.py`

### Problem

`hermes_cli/tui/turn_phase.py` defines three widgets (`AgentThought`,
`ToolSequence`, `AgentFinalResponse`) behind the config flag
`display.tool_panel_v3_turn_phases` (default `False`). Phase E that would
flip the flag was never written. Zero production callers anywhere in the
codebase.

`tests/tui/test_turn_phase.py` (72 lines) only tests these widgets.

### Fix

- Delete `hermes_cli/tui/turn_phase.py`.
- Delete `tests/tui/test_turn_phase.py`.

### Tests (2)

- `test_turn_phase_module_absent` — `import hermes_cli.tui.turn_phase` raises `ModuleNotFoundError`
- `test_turn_phase_test_file_absent` — `(Path(__file__).parent / "test_turn_phase.py").exists()` is `False`

---

## D2 — Delete `input_section.py`, clean up dead refs

### Problem

`hermes_cli/tui/input_section.py` (134L) defines `InputSection` — a Tool Panel
v3 Phase D widget. It was never mounted anywhere. The only production reference
is `tool_panel/_actions.py:569–576` where `action_copy_input` does:

```python
inp = getattr(self, "_input_section", None)
if inp is not None:
    text = getattr(inp, "_build_text", lambda: "")() or ""
```

`_input_section` is never assigned on any widget — `getattr` always returns
`None`, making the branch dead.

`tests/tui/test_input_section.py` (146L) tests only this widget.
`tests/tui/test_detail_levels.py:18` imports `InputSection` (import-only, no
test body uses it — confirmed by grep).
`tests/tui/test_keyboard_nav.py:150–151` sets `p._input_section = MagicMock()`
to test the now-dead branch of `action_copy_input`.

### Fix

1. Delete `hermes_cli/tui/input_section.py`.
2. Delete `tests/tui/test_input_section.py`.
3. In `hermes_cli/tui/tool_panel/_actions.py`, `action_copy_input` (around L568): remove the `_input_section` getattr block. The method becomes:

```python
def action_copy_input(self) -> None:
    text = self._format_arg_summary()
    if text:
        try:
            import pyperclip
            pyperclip.copy(text)
            self.app.notify("Copied input", timeout=1.5)
        except Exception:
            self.app.notify("Copy failed", timeout=3)
```

4. In `tests/tui/test_detail_levels.py:18`: remove `from hermes_cli.tui.input_section import InputSection`. No test body in that file uses `InputSection` (confirmed by grep) — the import line is the only change.
5. In `tests/tui/test_keyboard_nav.py`, the `test_action_copy_input` test: remove the two `_input_section` mock setup lines (L150–151). The test still verifies the `_format_arg_summary` path, which remains valid.

### Tests (3)

- `test_input_section_module_absent` — `import hermes_cli.tui.input_section` raises `ModuleNotFoundError`
- `test_action_copy_input_uses_format_summary` — create `_make_panel()` stub, mock `_format_arg_summary` returning `"ls -la"`, mock `pyperclip.copy`, call `action_copy_input`, assert `pyperclip.copy` received `"ls -la"` (no `_input_section` attribute on stub)
- `test_action_copy_input_no_input_section_attr_needed` — create `_make_panel()` stub with NO `_input_section` attribute, mock `_format_arg_summary` returning `"pwd"`, call `action_copy_input`, assert no `AttributeError` raised and `pyperclip.copy` was called

---

## D3 — Delete `section_divider.py`

### Problem

`hermes_cli/tui/section_divider.py` (96L) defines `SectionDivider` — a companion
widget to `InputSection` (Tool Panel v3 Phase D). Zero callers anywhere in
production code or tests.

### Fix

- Delete `hermes_cli/tui/section_divider.py`.

### Tests (1)

- `test_section_divider_module_absent` — `import hermes_cli.tui.section_divider` raises `ModuleNotFoundError`

---

## D4 — Delete `_hint_fmt.py`, remove `TestHintFmt` from `test_tui_polish.py`

### Problem

`hermes_cli/tui/_hint_fmt.py` (22L) provides `hint_fmt()` — a key/verb
formatter. Zero callers after FeedbackService and overlay rewrites absorbed
all hint formatting. `tests/tui/test_tui_polish.py:246–286` contains
`class TestHintFmt` (8 tests, lines 243–290) that tests this dead utility.

### Fix

1. Delete `hermes_cli/tui/_hint_fmt.py`.
2. In `tests/tui/test_tui_polish.py`, remove:
   - The comment block at L243–244 (`# Step 3 — hint_fmt (D4 partial) — 8 tests`)
   - The entire `class TestHintFmt` (lines 246–286)
   - The module header comment line `Step 3 (D4a) — hint_fmt (8 tests)` at L6.

### Tests (1)

- `test_hint_fmt_module_absent` — `import hermes_cli.tui._hint_fmt` raises `ModuleNotFoundError`

---

## D5 — Delete `finalize_queue.py`

### Problem

`hermes_cli/tui/finalize_queue.py` (85L) implements `enqueue_finalize` /
`drain_one` for deferred `BodyRenderer.finalize()` calls. The module docstring
says "called from `app._on_render_tick` (Phase 3 wiring)" — that wiring was
never added. Zero callers in any production or test file.

### Fix

- Delete `hermes_cli/tui/finalize_queue.py`.

### Tests (1)

- `test_finalize_queue_module_absent` — `import hermes_cli.tui.finalize_queue` raises `ModuleNotFoundError`

---

## D6 — Delete `osc52_probe.py` + `test_osc52_capability.py`

### Problem

`hermes_cli/tui/osc52_probe.py` (128L) provides OSC-52 clipboard capability
detection (`probe_osc52`, `check_clipboard_env`, `find_xclip_cmd`). Production
scan finds zero imports of this module: it is referenced only in a comment in
`osc_progress.py` and in `tests/tui/test_osc52_capability.py` (526L). The
`ThemeService.copy_text_with_hint` (the clipboard path) uses `safe_run` +
`xclip` directly — it does not call the probe.

### Fix

- Delete `hermes_cli/tui/osc52_probe.py`.
- Delete `tests/tui/test_osc52_capability.py`.
- In `osc_progress.py`: remove the stale comment referencing `osc52_probe.py`
  (`grep -n "osc52_probe" hermes_cli/tui/osc_progress.py` locates it; delete
  the entire comment line).

### Tests (1)

- `test_osc52_probe_module_absent` — `import hermes_cli.tui.osc52_probe` raises `ModuleNotFoundError`

---

## D7 — Remove 21 zero-caller DEPRECATED forwarders from `app.py`, update test call sites

### Problem

`app.py` contains 64 DEPRECATED forwarder methods (R4 stubs). R5 deleted 11
zero-external-caller stubs. The remaining 64 were kept because they had live
callers. Subsequent service-layer audits (R4, Audit 1–4) migrated more call
sites. 21 of the remaining 64 now have zero production callers.

**Methods to delete** (with their current line numbers):

| Method | Line | Forwards to |
|---|---|---|
| `_turn_tool_calls` property | 1858 | `_svc_tools._turn_tool_calls` |
| `_turn_tool_calls` setter | 1862 | `_svc_tools._turn_tool_calls` |
| `_tick_fps` | 2221 | `_svc_spinner.tick_fps()` |
| `_set_chevron_phase` | 2236 | `_svc_spinner.set_chevron_phase()` |
| `_apply_browse_focus` | 2334 | `_svc_browse.apply_browse_focus()` |
| `_focus_anchor` | 2355 | `_svc_browse.focus_anchor()` |
| `_clear_browse_highlight` | 2358 | `_svc_browse.clear_browse_highlight()` |
| `_clear_browse_pips` | 2361 | `_svc_browse.clear_browse_pips()` |
| `_apply_browse_pips` | 2364 | `_svc_browse.apply_browse_pips()` |
| `_update_browse_status` | 2367 | `_svc_browse.update_browse_status()` |
| `_has_rollback_checkpoint` | 2591 | `_svc_commands.has_rollback_checkpoint()` |
| `_handle_layout_command` | 2597 | `_svc_commands.handle_layout_command()` |
| `_open_anim_config` | 2600 | `_svc_commands.open_anim_config()` |
| `_handle_anim_command` | 2609 | `_svc_commands.handle_anim_command()` |
| `_try_auto_title` | 2612 | `_svc_commands.try_auto_title()` |
| `_toggle_drawbraille_overlay` | 2615 | `_svc_commands.toggle_drawbraille_overlay()` |
| `_initiate_undo` | 2621 | `_svc_commands.initiate_undo()` |
| `_run_undo_sequence` | 2625 | `@work` async wrapper for `_initiate_undo` |
| `_initiate_rollback` | 2631 | `_svc_commands.initiate_rollback()` |
| `_run_rollback_sequence` | 2635 | `@work` async wrapper for `_initiate_rollback` |
| `_auto_clear_status_error` | 2697 | `_svc_watchers.auto_clear_status_error()` |

Note: `_run_undo_sequence` and `_run_rollback_sequence` are `@work`-decorated
async wrappers — they cannot be called as simple forwarders and have no external
callers outside of their paired `_initiate_*` methods. Both are deleted with the
rest of the cluster; each gets its own absence test.

### Fix

Delete all 21 method bodies from `app.py`.

**Test call-site migrations** — 4 existing test files need updating:

**`tests/tui/test_ux_gaps.py`:**
- Delete `test_set_chevron_phase_method_exists` (L262–265) — tests only that the attribute exists.
- In `test_set_chevron_phase_clears_others` (L268–280): change `app._set_chevron_phase("--phase-shell")` → `app._svc_spinner.set_chevron_phase("--phase-shell")`.

**`tests/tui/test_browse_nav_markers.py`:**
- `test_focus_anchor_adds_class` (L331): `app._focus_anchor(0, anchor)` → `app._svc_browse.focus_anchor(0, anchor)`
- `test_focus_anchor_clears_previous` (L353, L357): same substitution
- `test_focus_anchor_scroll_called` (L385): same substitution
- `test_focus_anchor_unmounted_widget` (L458): same substitution
- `test_clear_browse_highlight_removes_all` (L408): `app._clear_browse_highlight()` → `app._svc_browse.clear_browse_highlight()`

**`tests/tui/test_turn_undo_retry.py`:**
- All 12 `app._initiate_undo()` calls (L90, L113, L138, L168, L207, L234, L264, L291, L318, L337, L562, L613) → `app._svc_commands.initiate_undo()`
- All 3 `app._initiate_rollback(...)` calls (L485, L506, L535) → `app._svc_commands.initiate_rollback(...)`

**`tests/tui/test_tui_ux_audit_e.py`:**
- L40: `app._auto_clear_status_error("original error")` → `app._svc_watchers.auto_clear_status_error("original error")`
- L54: `app._auto_clear_status_error("old error")` → `app._svc_watchers.auto_clear_status_error("old error")`

### Tests (20)

One `test_deprecated_method_absent_<name>` test per deleted method — asserts
`not hasattr(HermesApp, "<method>")`. Groups of similar methods may be collapsed
into parameterized tests to reduce boilerplate.

```
test_deprecated_method_absent_turn_tool_calls
test_deprecated_method_absent_tick_fps
test_deprecated_method_absent_set_chevron_phase
test_deprecated_method_absent_apply_browse_focus
test_deprecated_method_absent_focus_anchor
test_deprecated_method_absent_clear_browse_highlight
test_deprecated_method_absent_clear_browse_pips
test_deprecated_method_absent_apply_browse_pips
test_deprecated_method_absent_update_browse_status
test_deprecated_method_absent_has_rollback_checkpoint
test_deprecated_method_absent_handle_layout_command
test_deprecated_method_absent_open_anim_config
test_deprecated_method_absent_handle_anim_command
test_deprecated_method_absent_try_auto_title
test_deprecated_method_absent_toggle_drawbraille_overlay
test_deprecated_method_absent_initiate_undo
test_deprecated_method_absent_run_undo_sequence
test_deprecated_method_absent_initiate_rollback
test_deprecated_method_absent_run_rollback_sequence
test_deprecated_method_absent_auto_clear_status_error
```

---

## Implementation order

1. **D5, D3** first — standalone files, zero test updates. Lowest risk.
2. **D1** — delete `turn_phase.py` + its test file.
3. **D6** — delete `osc52_probe.py` + its test file.
4. **D4** — delete `_hint_fmt.py`, remove `TestHintFmt` from `test_tui_polish.py`.
5. **D2** — delete `input_section.py`, patch `_actions.py`, update 2 test files.
6. **D7** — delete 21 app.py methods, migrate 4 test files. Do test migrations BEFORE deleting methods (so CI stays green mid-commit).

---

## Test file layout

```python
# tests/tui/test_dead_code_cleanup.py

import pytest

class TestDeletedModules:  # 7 tests
    def test_turn_phase_module_absent(self): ...
    def test_turn_phase_test_file_absent(self): ...
    def test_input_section_module_absent(self): ...
    def test_section_divider_module_absent(self): ...
    def test_hint_fmt_module_absent(self): ...
    def test_finalize_queue_module_absent(self): ...
    def test_osc52_probe_module_absent(self): ...

class TestActionCopyInputNoInputSection:  # 2 tests
    def test_action_copy_input_uses_format_summary(self): ...
    def test_action_copy_input_no_input_section_attr_needed(self): ...

class TestDeprecatedMethodsAbsent:  # 20 tests — parametrize over method name list
    @pytest.mark.parametrize("method", [...])
    def test_deprecated_method_absent(self, method): ...

# Total: 29 tests
```

All tests are pure unit tests — `HermesApp.__new__` (or `not hasattr`) checks,
no running app or async needed.
