# Modal/Focus — Legacy Overlay Migration (SPEC-MOD-LEG)

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** il-m1 annotations in config.py, _legacy.py, widgets/overlays.py; stack-registration gaps for ConfigOverlay, SessionOverlay, HistorySearchOverlay
**Test file:** `tests/tui/test_legacy_overlay_migration.py`
**Estimated tests:** 32

---

## Summary

Three permanently-mounted overlay widgets carry `# il-m1: pre-mixin legacy widget, not yet migrated` annotations and are not registered with `HermesApp._modal_stack`. As a result, `app.is_modal_active()` returns `False` while any of them is open, which means:

- The `InterruptOverlay` stacking guard does not block agent interrupts from overriding a user-facing config/session/search dialog.
- `SkillPickerOverlay` opens without friction when any of these three are active.
- The `--modal` CSS class is added raw (not via mixin), which the `IL-M1` lint gate in `test_invariants.py` already flags.

In addition, `dismiss_all_info_overlays()` in `hermes_cli/tui/services/context_menu.py` calls `remove_class("--visible")` on all three overlays directly, bypassing `pop_modal` — leaving stale entries in `_modal_stack` if any of the three were open when the call fires. This is a cross-cutting bug shared by all three migrations.

All three overlays are **permanently-mounted** (never removed from DOM, shown/hidden via CSS classes). The migration pattern for permanent widgets is established by `ContextMenu` and `InterruptOverlay`:

- Do **not** rely on `ModalOverlayMixin.on_mount` / `on_unmount` lifecycle hooks for class/stack management.
- Call `_capture_focus_caller()` + `app.push_modal(self)` + `add_class("--modal")` explicitly in each **show** path.
- Call `dismiss_overlay()` in each **dismiss** path; `dismiss_overlay()` owns `remove_class("--modal")` + `app.pop_modal(self)` + focus restore.
- The mixin contributes `BINDINGS` (`action_dismiss_modal → Esc`) and helper methods only.

---

## MOD-LEG-1 — Migrate `ConfigOverlay` to `ModalOverlayMixin`

### Problem

`hermes_cli/tui/overlays/config.py`

**Line 186 (`on_mount`):**
```python
self.add_class("--modal")  # il-m1: pre-mixin legacy widget, not yet migrated
```
`--modal` is added raw at mount time and never removed if the widget is never shown. This means `--modal` is stale for the entire lifetime of the app even when the overlay is closed.

**Line 210 (`hide_overlay`):**
```python
self.remove_class("--visible", "--modal")  # il-m1: pre-mixin legacy widget, not yet migrated
```
This removes `--modal` on hide, but the symmetric add-on-show path is missing — `show_overlay()` (line 200) never adds `--modal`. So the sequence is: mount (add `--modal`) → close (remove `--modal`) → re-open (no `--modal` add) → close again (no-op `remove_class`). After the first close, `--modal` is gone and never re-added.

**Lines 102–107 (BINDINGS):**
```python
BINDINGS = [
    Binding("escape", "dismiss", priority=True),
    ...
]
```
Own `Esc` binding `action_dismiss` conflicts with the mixin's `action_dismiss_modal` after migration. Must be consolidated.

**Lines 285–291 (`dismiss` / `action_dismiss`):**
```python
def dismiss(self) -> None:
    self.action_dismiss()

def action_dismiss(self) -> None:
    self._revert_skin_preview_if_any()
    _dismiss_overlay_and_focus_input(self)
```
`_dismiss_overlay_and_focus_input` (defined in `_legacy.py:431`) only calls `remove_class("--visible")` + `HermesInput.focus()`. It does **not** call `pop_modal`. After migration, all dismiss paths must go through `dismiss_overlay()`.

**No `push_modal` / `pop_modal` anywhere.** `app.is_modal_active()` is always `False` while ConfigOverlay is open.

### Fix

1. **Add `ModalOverlayMixin` to class declaration:**

   ```python
   # hermes_cli/tui/overlays/config.py
   from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

   class ConfigOverlay(ModalOverlayMixin, Widget):
   ```

2. **Delete the raw `--modal` add in `on_mount` (line 186).** Replace the entire `on_mount` body so it does NOT call `ModalOverlayMixin.on_mount()` — this is a permanent widget:

   ```python
   def on_mount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_mount().
       # push_modal / --modal are managed per show_overlay() / dismiss_overlay() cycle.
       self.border_title = "Config"
       self._update_tab_bar()
       self._update_body_visibility()
       # Preload verbose options (static)
       try:
           ol = self.query_one("#co-verbose-list", OptionList)
           for value, label in _VERBOSE_CHOICES:
               ol.add_option(Option(f"  {label}", id=f"co-verbose-opt-{value}"))
       except NoMatches:
           pass  # widget not yet in DOM during deferred mount; options absent but non-fatal
   ```

3. **Add `on_unmount` stub** to prevent `ModalOverlayMixin.on_unmount` from firing (permanent widget never unmounts, but the stub documents the intent):

   ```python
   def on_unmount(self) -> None:
       # Permanent widget: never removed from DOM. ModalOverlayMixin.on_unmount must NOT
       # be called here — stack/focus cleanup is owned by dismiss_overlay(), not lifecycle hooks.
       pass
   ```

4. **Update `show_overlay()` (line 200)** to add a re-entrancy guard (prevents double-push), call `_capture_focus_caller()`, `push_modal`, and `add_class("--modal")` before `add_class("--visible")`.

   **Pattern note:** The `if self.has_class("--visible"): return` guard intentionally improves on `ReferenceModal.show_overlay()` (line 86 of `reference.py`), which lacks it. `ReferenceModal` is not updated here (out of scope). A follow-up should add the same guard to `ReferenceModal.show_overlay()` to prevent a latent double-push bug there.

   **Exception pattern note:** The `except AttributeError:  # comment` + `_log.debug(...)` form used throughout this spec is the preferred pattern going forward. `reference.py` uses `except AttributeError: pass  # comment` (comment-only, no log call) — that is grandfathered; both forms satisfy the project exception rule. New permanent-widget migrations should use the `_log.debug` form for observability.

   ```python
   def show_overlay(self, tab: str = "model") -> None:
       """Open ConfigOverlay focused on the given tab."""
       if self.has_class("--visible"):
           return  # already open — don't double-push the modal stack
       if tab not in _TAB_KEYS:
           tab = "model"
       self.active_tab = tab
       self._capture_focus_caller()
       try:
           self.app.push_modal(self)  # il-m1: register in arbiter stack
       except AttributeError:  # push_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("ConfigOverlay.show_overlay: app has no push_modal")
       self.add_class("--modal", "--visible")  # il-m1: owned by show_overlay (permanent widget override)
       self._refresh_active_tab()
       self.call_after_refresh(self._focus_active_tab)
   ```

5. **Replace `hide_overlay()` (line 209)** — delegate to `dismiss_overlay()`:

   ```python
   def hide_overlay(self) -> None:
       self.dismiss_overlay()
   ```

6. **Add `dismiss_overlay()` override** (permanent-widget pattern, same as `ContextMenu`):

   ```python
   def dismiss_overlay(self) -> None:
       """Permanent-widget dismiss: hide without removing from DOM."""
       target = self._restore_focus_to()  # capture focus target before any DOM/CSS mutation
       self._revert_skin_preview_if_any()
       self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
       try:
           self.app.pop_modal(self)  # il-m1: deregister from arbiter stack
       except AttributeError:  # pop_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("ConfigOverlay.dismiss_overlay: app has no pop_modal")
       if target is not None:
           try:
               if target.is_mounted:
                   target.focus()
           except Exception:
               _log.debug("ConfigOverlay.dismiss_overlay: focus restore failed", exc_info=True)
   ```

7. **Replace `action_dismiss` (line 289)** to call `dismiss_overlay()`. The skin-revert is already inside `dismiss_overlay()`:

   ```python
   def action_dismiss(self) -> None:
       self.dismiss_overlay()
   ```
   **Update `dismiss()` wrapper** — keep it as a delegate (matching `SessionOverlay` and `HistorySearchOverlay`) for API symmetry and to avoid breaking any external callers that invoke `.dismiss()` directly on overlay instances:

   ```python
   def dismiss(self) -> None:
       """Public close helper; delegates to dismiss_overlay()."""
       self.dismiss_overlay()
   ```

   The six internal `_dismiss_overlay_and_focus_input(self)` call sites (lines 291, 466, 684, 730, 743, 819) must each be changed to `self.dismiss_overlay()`. These are in `action_dismiss`, `_set_yolo`, `on_button_pressed` (yolo cancel button), `_confirm_model`, `_confirm_verbose`, and `_inject_reasoning_command` respectively. After line 291 is updated, the `action_dismiss` body becomes `self.dismiss_overlay()` which directly handles skin revert (already inside `dismiss_overlay()`).

   **Behavior note — skin revert now fires on all six paths:** Before this migration, only the Esc/`action_dismiss` path called `_revert_skin_preview_if_any()`. After migration, every dismiss path (model confirm, verbose confirm, yolo cancel, etc.) triggers skin revert via `dismiss_overlay()`. This is intentional: any open skin preview should be cancelled regardless of how the overlay closes, not just on Esc.

   **Existing test update required:** Three tests in `tests/tui/test_eh_c_overlays.py` (lines 209, 220, 260 — `test_config_confirm_model_apply_error`, `test_config_confirm_verbose_save_error`, `test_config_set_yolo_save_error`) use `patch("hermes_cli.tui.overlays.config._dismiss_overlay_and_focus_input")`. After this migration removes all six call sites and the import from `config.py`, that patch target no longer exists and the tests fail. Update each: replace `patch("hermes_cli.tui.overlays.config._dismiss_overlay_and_focus_input")` with `patch.object(ConfigOverlay, "dismiss_overlay")`.

   **Dead code to remove:**
   1. Remove `from hermes_cli.tui.overlays._legacy import _dismiss_overlay_and_focus_input` from `config.py`.
   2. Remove `_dismiss_overlay_and_focus_input` from the import list on line 26 of `overlays/__init__.py`.
   3. Remove `"_dismiss_overlay_and_focus_input"` from the `__all__` list on line 103 of `overlays/__init__.py` (leaving it in `__all__` without a corresponding import will cause `ImportError` for any consumer doing `from hermes_cli.tui.overlays import _dismiss_overlay_and_focus_input`).
   4. Verify no remaining external consumers: `grep -r _dismiss_overlay_and_focus_input hermes_cli/`. If none, delete the function body from `_legacy.py` entirely.

8. **Keep the `Binding("escape", "dismiss", priority=True)` in `BINDINGS`** (line 103) — do not remove it. Textual's `_merge_bindings` only visits bases that are `DOMNode` subclasses; `ModalOverlayMixin` is not a `DOMNode` subclass, so its `BINDINGS` are invisible to the framework. The escape binding must remain in the subclass's own `BINDINGS`. Since `action_dismiss` now delegates to `dismiss_overlay()`, the existing `Binding("escape", "dismiss", priority=True)` continues to work correctly with no change. The tab/shift+tab/digit bindings are unaffected.

### Behavior table

| Sequence | `_modal_stack` after | `--modal` on widget |
|---|---|---|
| App mount (widget created) | empty | absent |
| `show_overlay("model")` | `[ConfigOverlay]` | present |
| `dismiss_overlay()` | empty | absent |
| `show_overlay` twice (re-open) | `[ConfigOverlay]` | present |
| `_dismiss_all_info_overlays` (**after MOD-LEG-4**) | empty | absent |

### Tests (8)

- `test_config_overlay_show_pushes_modal_stack` — calls `show_overlay("model")` on a stub app; asserts `app._modal_stack == [overlay]` and `"--modal" in overlay.classes`
- `test_config_overlay_dismiss_pops_modal_stack` — show then `dismiss_overlay()`; asserts `app._modal_stack == []` and `"--modal" not in overlay.classes`
- `test_config_overlay_esc_triggers_dismiss_overlay` — asserts `"escape"` appears in `ConfigOverlay._merge_bindings().key_to_bindings` (catches the silent-binding-loss regression if escape is accidentally removed from BINDINGS), then simulates Esc via `action_dismiss()` and asserts `"--visible" not in overlay.classes`
- `test_config_overlay_double_show_single_stack_entry` — calls `show_overlay()` twice; asserts `app._modal_stack` length is 1 (not 2); test guards that open_sessions guard or `is_modal_active` prevents double-push (NOTE: if `show_overlay` does not guard re-entrancy, the stack will have 2 entries; this test documents the expected behavior — add an early-return guard if already `--visible`)
- `test_config_overlay_skin_revert_on_dismiss` — sets `_snap_css_vars` to sentinel dict, calls `dismiss_overlay()`, asserts `_revert_skin_preview_if_any` was called (mock or spy on `tm.refresh_css`)
- `test_config_overlay_focus_restored_on_dismiss` — `show_overlay()` with a mock focused widget; `dismiss_overlay()`; asserts the previously focused widget receives `.focus()` call
- `test_config_overlay_on_mount_no_raw_modal_class` — mounts ConfigOverlay; asserts `"--modal" not in overlay.classes` immediately after mount (before any `show_overlay`); also asserts `overlay.border_title == "Config"` to verify basic `on_mount` initialization ran
- `test_config_overlay_all_dismiss_paths_call_dismiss_overlay` — parametrized over all six dismiss paths (`action_dismiss`, `_set_yolo`, `on_button_pressed` yolo-cancel, `_confirm_model`, `_confirm_verbose`, `_inject_reasoning_command`) with mocked dependencies; each case calls the path and asserts `patch.object(ConfigOverlay, "dismiss_overlay")` was invoked (guards against any future refactor that moves `_revert_skin_preview_if_any()` back to `action_dismiss` only)

---

## MOD-LEG-2 — Migrate `SessionOverlay` to `ModalOverlayMixin`

### Problem

`hermes_cli/tui/overlays/_legacy.py`

**Line 124 (`open_sessions`):**
```python
self.add_class("--visible", "--modal")  # il-m1: pre-mixin legacy widget, not yet migrated
```
`--modal` is added raw without registering in `_modal_stack`. No `push_modal` call.

**Line 235 (`action_dismiss`) / Line 236 (raw `remove_class`):**
```python
self.remove_class("--visible", "--modal")  # il-m1: pre-mixin legacy widget, not yet migrated
try:
    from hermes_cli.tui.input_widget import HermesInput
    self.app.query_one(HermesInput).focus()
except (NoMatches, ImportError):
    pass
```
`def action_dismiss` starts at line 235; the raw `remove_class` call is at line 236. Removes `--modal` directly, no `pop_modal` call. Focus restore is hardcoded to `HermesInput` without going through `_restore_focus_to()`.

**Lines 101–109 (BINDINGS):**
```python
BINDINGS = [
    Binding("escape", "dismiss", priority=True),
    ...
]
```
Own `Esc` binding `action_dismiss` will duplicate the mixin's `action_dismiss_modal`. After migration, `action_dismiss` must be kept as the canonical entry point but must delegate to `dismiss_overlay()`.

**No `push_modal` / `pop_modal` anywhere.** `app.is_modal_active()` is always `False` while SessionOverlay is open.

### Fix

1. **Add `ModalOverlayMixin` to class declaration:**

   ```python
   # hermes_cli/tui/overlays/_legacy.py
   from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

   class SessionOverlay(ModalOverlayMixin, Widget):
   ```

2. **`SessionOverlay` has no `on_mount` / `on_unmount`** — no body to add. Add explicit stubs to prevent the mixin lifecycle hooks from firing:

   ```python
   def on_mount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_mount().
       # push_modal / --modal are managed per open_sessions() / dismiss_overlay() cycle.
       pass

   def on_unmount(self) -> None:
       # Permanent widget: never removed from DOM. ModalOverlayMixin.on_unmount must NOT
       # be called here — stack/focus cleanup is owned by dismiss_overlay(), not lifecycle hooks.
       pass
   ```

3. **Update `open_sessions()` (line 121)** — replace raw `add_class("--visible", "--modal")` with the mixin-pattern sequence, adding a re-entrancy guard first:

   ```python
   def open_sessions(self) -> None:
       """Show overlay and load sessions in background worker."""
       if self.has_class("--visible"):
           return  # already open — don't double-push the modal stack
       self.border_title = "Sessions"
       self._capture_focus_caller()
       try:
           self.app.push_modal(self)  # il-m1: register in arbiter stack
       except AttributeError:  # push_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("SessionOverlay.open_sessions: app has no push_modal")
       self.add_class("--modal", "--visible")  # il-m1: owned by open_sessions (permanent widget override)
       self._selected_idx = 0
       try:
           self.query_one("#sess-scroll", ScrollableContainer).remove_children()
           self.query_one("#sess-scroll", ScrollableContainer).mount(
               Static("[dim]Loading…[/dim]", id="sess-loading")
           )
       except NoMatches:
           pass
       self._load_sessions()
       self.focus()
   ```

4. **Add `dismiss_overlay()` override:**

   ```python
   def dismiss_overlay(self) -> None:
       """Permanent-widget dismiss: hide without removing from DOM."""
       target = self._restore_focus_to()
       self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
       try:
           self.app.pop_modal(self)  # il-m1: deregister from arbiter stack
       except AttributeError:  # pop_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("SessionOverlay.dismiss_overlay: app has no pop_modal")
       if target is not None:
           try:
               if target.is_mounted:
                   target.focus()
           except Exception:
               _log.debug("SessionOverlay.dismiss_overlay: focus restore failed", exc_info=True)
   ```

5. **Update `action_dismiss` (def at line 235)** to delegate to `dismiss_overlay()`:

   ```python
   def action_dismiss(self) -> None:
       self.dismiss_overlay()
   ```
   Remove the hardcoded `HermesInput.focus()` call — `dismiss_overlay()` now owns focus restore via `_restore_focus_to()`.

6. **Update `dismiss()` public helper (line 231)**:

   ```python
   def dismiss(self) -> None:
       """Public close helper for widget overlays."""
       self.dismiss_overlay()
   ```

7. **Keep the `Binding("escape", "dismiss", priority=True)` in `BINDINGS`** (line 102) — do not remove it. `ModalOverlayMixin` is not a `DOMNode` subclass, so its `BINDINGS` are invisible to Textual's `_merge_bindings`; removing the escape binding here would silently break Esc. Since `action_dismiss` now delegates to `dismiss_overlay()`, the existing binding works correctly as-is. The other navigation bindings (up/down/enter/n) are retained unchanged.

**Pre-existing race note:** `_load_sessions` is a `@work(thread=True)` that calls `self.app.call_from_thread(self._render_rows, sessions)` on completion. If the user opens then immediately dismisses before the DB read returns, `_render_rows` will mount row widgets into the now-hidden overlay. This race pre-exists the migration and is not made worse by these changes: `open_sessions()` unconditionally clears `#sess-scroll` at the start of the show path, so stale children from the previous open are removed on the next open.

### Behavior table

| Sequence | `_modal_stack` after | `--modal` on widget |
|---|---|---|
| App mount | empty | absent |
| `open_sessions()` | `[SessionOverlay]` | present |
| `action_dismiss()` | empty | absent |
| `action_select()` (calls `action_dismiss()` then `action_resume_session`) | empty | absent |
| `action_new_session()` (calls `action_dismiss()` then opens new session) | empty | absent |

### Tests (9)

- `test_session_overlay_open_pushes_modal_stack` — calls `open_sessions()` on stub app; asserts `app._modal_stack == [overlay]` and `"--modal" in overlay.classes`
- `test_session_overlay_dismiss_pops_modal_stack` — open then `dismiss_overlay()`; asserts `app._modal_stack == []` and `"--modal" not in overlay.classes`
- `test_session_overlay_esc_triggers_dismiss_overlay` — asserts `"escape"` appears in `SessionOverlay._merge_bindings().key_to_bindings` (guards against silent binding loss), then calls `action_dismiss()` and asserts `"--visible" not in overlay.classes`
- `test_session_overlay_action_dismiss_delegates_to_dismiss_overlay` — calls `action_dismiss()`; asserts `"--visible" not in overlay.classes` and `"--modal" not in overlay.classes` and `app._modal_stack == []`
- `test_session_overlay_action_select_dismisses_properly` — populates `_sessions` with a mock, calls `action_select()`, asserts stack is empty and classes removed
- `test_session_overlay_focus_restored_on_dismiss` — captures a mock focused widget; calls `open_sessions()` then `dismiss_overlay()`; asserts mock widget receives `.focus()`
- `test_session_overlay_on_mount_no_raw_modal_class` — asserts `"--modal" not in overlay.classes` immediately after widget mount (before `open_sessions`)
- `test_session_overlay_double_open_single_stack_entry` — calls `open_sessions()` twice; asserts `len(app._modal_stack) == 1` (re-entrancy guard prevents double-push)
- `test_session_overlay_action_new_session_dismisses_properly` — calls `action_new_session()` with a mock session store; asserts `app._modal_stack == []` and `"--visible" not in overlay.classes` (completes dismiss-path coverage alongside `test_session_overlay_action_select_dismisses_properly`)

---

## MOD-LEG-3 — Migrate `HistorySearchOverlay` to `ModalOverlayMixin`

### Problem

`hermes_cli/tui/widgets/overlays.py`

**Line 486 (`open_search`):**
```python
self.add_class("--visible", "--modal")  # il-m1: pre-mixin legacy widget, not yet migrated
```
`--modal` added raw, no `push_modal`.

**Line 517 (raw `remove_class` inside `action_dismiss`, which starts at line 496):**
```python
self.remove_class("--visible", "--modal")  # il-m1: pre-mixin legacy widget, not yet migrated
```
`--modal` removed raw, no `pop_modal`. Focus restore at line 524 is hardcoded to `HermesInput` without going through `_restore_focus_to()`.

**Lines 426–436 (BINDINGS):**
```python
BINDINGS = [
    Binding("escape", "dismiss", priority=True),
    Binding("ctrl+f", "dismiss", priority=True),
    Binding("ctrl+g", "dismiss", priority=True),
    Binding("ctrl+c", "dismiss", priority=True),
    ...
]
```
`Binding("escape", "dismiss", priority=True)` will conflict with the mixin's `Binding("escape", "dismiss_modal", priority=True)`. The other three dismiss bindings (ctrl+f / ctrl+g / ctrl+c) are overlay-specific and must be retained.

**No `push_modal` / `pop_modal` anywhere.** `app.is_modal_active()` is always `False` while HistorySearchOverlay is open.

**Additional bug:** `action_dismiss` (line 496) contains a stale `except` annotation:
```python
    except Exception:
        _log.debug("overlay ContentSwitcher toggle failed", exc_info=True)
```
This message references `ContentSwitcher` which does not exist in this class; it's a copy-paste artefact. The message should be updated to reflect the actual operation (clearing `highlighted_candidate`).

### Fix

1. **Add `ModalOverlayMixin` to class declaration:**

   ```python
   # hermes_cli/tui/widgets/overlays.py
   from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

   class HistorySearchOverlay(ModalOverlayMixin, Widget):
   ```

2. **Add `on_mount` and `on_unmount` stubs** (permanent widget):

   ```python
   def on_mount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_mount().
       # push_modal / --modal are managed per open_search() / dismiss_overlay() cycle.
       pass

   def on_unmount(self) -> None:
       # Permanent widget: never removed from DOM. ModalOverlayMixin.on_unmount must NOT
       # be called here — stack/focus cleanup is owned by dismiss_overlay(), not lifecycle hooks.
       pass
   ```

3. **Update `open_search()` (line 460)** — replace raw `add_class("--visible", "--modal")` with the mixin-pattern sequence, adding a re-entrancy guard first:

   ```python
   def open_search(self) -> None:
       """Build frozen snapshot index, show overlay, focus search input."""
       if self.has_class("--visible"):
           return  # already open — don't double-push the modal stack
       # ... (existing config / max_results / index setup unchanged) ...
       self._capture_focus_caller()
       try:
           self.app.push_modal(self)  # il-m1: register in arbiter stack
       except AttributeError:  # push_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("HistorySearchOverlay.open_search: app has no push_modal")
       self.add_class("--modal", "--visible")  # il-m1: owned by open_search (permanent widget override)
       try:
           self.query_one("#history-search-input", Input).focus()
       except NoMatches:
           pass
   ```
   The hint-save, index-build, and `_render_results` calls remain unchanged before this block.

4. **Add `dismiss_overlay()` override:**

   ```python
   def dismiss_overlay(self) -> None:
       """Permanent-widget dismiss: hide without removing from DOM."""
       # Capture focus target FIRST — before any reactive/state mutation that could shift focus
       # (matches FIX-3/MOD-M2 pattern: _restore_focus_to() before all state mutations).
       target = self._restore_focus_to()
       # Save current query to _query_history (non-empty, deduped)
       try:
           query = self.query_one("#history-search-input", Input).value.strip()
           if query:
               if query in self._query_history:
                   self._query_history.remove(query)
               self._query_history.append(query)
       except Exception:
           _log.debug("HistorySearchOverlay.dismiss_overlay: query-history save failed", exc_info=True)
       # Cancel pending debounce
       if self._debounce_handle is not None:
           self._debounce_handle.stop()
           self._debounce_handle = None
       # Clear ghost text
       try:
           self.app.highlighted_candidate = None
       except Exception:
           _log.debug("HistorySearchOverlay.dismiss_overlay: highlighted_candidate clear failed", exc_info=True)
       self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
       # Restore hint bar
       try:
           from .status_bar import HintBar
           self.app.query_one(HintBar).hint = self._saved_hint
       except NoMatches:
           pass
       try:
           self.app.pop_modal(self)  # il-m1: deregister from arbiter stack
       except AttributeError:  # pop_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("HistorySearchOverlay.dismiss_overlay: app has no pop_modal")
       if target is not None:
           try:
               if target.is_mounted:
                   target.focus()
           except Exception:
               _log.debug("HistorySearchOverlay.dismiss_overlay: focus restore failed", exc_info=True)
   ```

5. **Update `action_dismiss` (line 496)** to delegate to `dismiss_overlay()`. The full dismiss logic moves into `dismiss_overlay()`; `action_dismiss` becomes a one-liner:

   ```python
   def action_dismiss(self) -> None:
       """Hide overlay, restore hint, return focus to HermesInput."""
       self.dismiss_overlay()
   ```

6. **Update `dismiss()` public helper (line 492)**:

   ```python
   def dismiss(self) -> None:
       """Public close helper for widget overlays."""
       self.dismiss_overlay()
   ```

7. **Keep `Binding("escape", "dismiss", priority=True)` in `BINDINGS`** — do not remove it. `ModalOverlayMixin` is not a `DOMNode` subclass, so its `BINDINGS` are invisible to Textual's `_merge_bindings`; removing the escape binding here would silently break Esc. Since `action_dismiss` now delegates to `dismiss_overlay()`, the binding continues to work correctly. Retain `ctrl+f`, `ctrl+g`, `ctrl+c` dismiss bindings unchanged (their action target `"dismiss"` still routes to `action_dismiss` → `dismiss_overlay()`).

8. **Fix stale log message (line 516)**:

   ```python
   except Exception:
       _log.debug("HistorySearchOverlay.dismiss_overlay: highlighted_candidate clear failed", exc_info=True)
   ```
   (This is already reflected in the `dismiss_overlay()` snippet above.)

### Behavior table

| Sequence | `_modal_stack` after | `--modal` on widget |
|---|---|---|
| App mount | empty | absent |
| `open_search()` | `[HistorySearchOverlay]` | present |
| `action_dismiss()` | empty | absent |
| `action_jump()` (calls `action_dismiss()` then `_scroll_to_match`) | empty | absent |
| `action_jump_to()` (called from `TurnResultItem.on_click`; calls `action_dismiss()`) | empty | absent |
| `_dismiss_floating_panels` in app.py (**after MOD-LEG-3**) | empty | absent |

### Tests (9)

- `test_history_search_open_pushes_modal_stack` — calls `open_search()` on stub app; asserts `app._modal_stack == [overlay]` and `"--modal" in overlay.classes`
- `test_history_search_dismiss_pops_modal_stack` — open then `dismiss_overlay()`; asserts `app._modal_stack == []` and `"--modal" not in overlay.classes`
- `test_history_search_esc_triggers_dismiss_overlay` — asserts `"escape"` appears in `HistorySearchOverlay._merge_bindings().key_to_bindings` (guards against silent binding loss), then calls `action_dismiss()` and asserts `"--visible" not in overlay.classes`
- `test_history_search_ctrl_f_dismiss_works` — calls `action_dismiss()` (backing action for ctrl+f binding); asserts classes cleared and stack empty
- `test_history_search_debounce_cancelled_on_dismiss` — sets `_debounce_handle` to a mock timer; calls `dismiss_overlay()`; asserts timer's `stop()` was called
- `test_history_search_hint_bar_restored_on_dismiss` — sets `_saved_hint` to sentinel; mocks `HintBar`; calls `dismiss_overlay()`; asserts `HintBar.hint` equals sentinel
- `test_history_search_focus_restored_on_dismiss` — open with a mock focused widget; `dismiss_overlay()`; asserts mock widget receives `.focus()`
- `test_history_search_on_mount_no_raw_modal_class` — mounts widget; asserts `"--modal" not in overlay.classes` before `open_search`
- `test_history_search_double_open_single_stack_entry` — calls `open_search()` twice; asserts `len(app._modal_stack) == 1` (re-entrancy guard `if self.has_class("--visible"): return` prevents double-push)

---

## MOD-LEG-4 — Fix `dismiss_all_info_overlays` stack bypass

### Problem

`hermes_cli/tui/services/context_menu.py`, lines 398–412:

```python
def dismiss_all_info_overlays(self) -> None:
    """Remove --visible from all info overlays."""
    from hermes_cli.tui.overlays import (
        CommandsOverlay, ConfigOverlay, HelpOverlay, SessionOverlay,
        UsageOverlay, WorkspaceOverlay,
        ToolPanelHelpOverlay as _TPHO,
    )
    app = self.app
    for cls in (
        HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay,
        SessionOverlay, ConfigOverlay, _TPHO,
    ):
        for widget in app.query(cls):
            widget.remove_class("--visible")
    app._sync_workspace_polling_state()
```

**Six** of the seven queried classes are modal-registered when open: `HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, and `WorkspaceOverlay` (all `ReferenceModal`-derived, migrated in SPEC-MOD/MOD-6) already push to `_modal_stack`, and after MOD-LEG-1/2/3 so do `ConfigOverlay` and `SessionOverlay`. This function strips `--visible` via `remove_class` without calling `dismiss_overlay()` for any of them, which means:
- `--modal` is left on the widget.
- `pop_modal` is never called, leaving a stale entry in `_modal_stack`.
- `app.is_modal_active()` returns `True` indefinitely after a `dismiss_all_info_overlays` call that caught any of the six open overlays.

`ToolPanelHelpOverlay` does not add `--modal` at all, so `remove_class("--visible")` is correct for it.

The same issue exists in `hermes_cli/tui/app.py:2243–2261` (`_dismiss_floating_panels`), which calls `hs.action_dismiss()` (safe — delegates to `dismiss_overlay()` after MOD-LEG-3) and `ko.remove_class("--visible")` for `KeymapOverlay`. `KeymapOverlay` does not add `--modal`, so that path is safe as-is.

### Fix

Replace the per-widget `remove_class("--visible")` in `dismiss_all_info_overlays` with `dismiss_overlay()` for widgets that have it:

```python
def dismiss_all_info_overlays(self) -> None:
    """Dismiss all info overlays — uses dismiss_overlay() for modal-registered widgets."""
    from hermes_cli.tui.overlays import (
        CommandsOverlay, ConfigOverlay, HelpOverlay, SessionOverlay,
        UsageOverlay, WorkspaceOverlay,
        ToolPanelHelpOverlay as _TPHO,
    )
    app = self.app
    # Widgets with dismiss_overlay() registered in the modal stack
    for cls in (
        HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay,
        SessionOverlay, ConfigOverlay,
    ):
        for widget in app.query(cls):
            if widget.has_class("--visible"):
                try:
                    widget.dismiss_overlay()
                except Exception:
                    _log.debug(
                        "dismiss_all_info_overlays: dismiss_overlay() failed for %r",
                        widget,
                        exc_info=True,
                    )
    # ToolPanelHelpOverlay: not modal-registered; remove --visible only
    for widget in app.query(_TPHO):
        widget.remove_class("--visible")
    app._sync_workspace_polling_state()
```

Note: `HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, and `WorkspaceOverlay` already have `dismiss_overlay()` (migrated in SPEC-MOD). The guard `if widget.has_class("--visible")` prevents calling `dismiss_overlay()` on already-hidden widgets (which would harmlessly no-op for pop_modal but emit a spurious DEBUG log).

### Tests (5 in `TestDismissAllInfoOverlays`)

- `test_dismiss_all_info_overlays_pops_config_overlay_stack` — opens `ConfigOverlay` (push to stack), calls `dismiss_all_info_overlays()`; asserts `app._modal_stack == []` and `"--modal" not in config_overlay.classes`
- `test_dismiss_all_info_overlays_pops_session_overlay_stack` — same pattern for `SessionOverlay`
- `test_dismiss_all_info_overlays_pops_reference_modal_stack` — opens a mock `HelpOverlay` (or minimal `ReferenceModal` subclass) via its `show_overlay()` (push to stack), calls `dismiss_all_info_overlays()`; asserts `app._modal_stack == []` (covers the pre-existing SPEC-MOD bypass for the four `ReferenceModal`-derived overlays)
- `test_dismiss_all_info_overlays_skip_closed_overlays` — calls `dismiss_all_info_overlays()` with all overlays hidden; asserts `dismiss_overlay()` was NOT called (no spurious pop_modal)
- `test_dismiss_all_info_overlays_tpho_still_just_removes_visible` — `ToolPanelHelpOverlay` has `--visible` but no `--modal`; after call, `--visible` removed, `app._modal_stack` unchanged

### `TestDismissFloatingPanels` (1 test — covers `_dismiss_floating_panels` in `app.py`)

- `test_dismiss_floating_panels_pops_history_search_stack` — opens `HistorySearchOverlay` via `open_search()` (push to stack), calls `app._dismiss_floating_panels()`; asserts `app._modal_stack == []` and `"--modal" not in overlay.classes` (verifies `action_dismiss()` → `dismiss_overlay()` chain is clean after MOD-LEG-3; kept in its own class since it covers `app.py`, not `context_menu.py`)

---

## IL-M1 invariant gate — update annotations

### Problem

The `IL-M1` invariant in `tests/tui/test_invariants.py` AST-walks for raw `add_class("--modal")` / `remove_class("--modal")` calls and requires either `ModalOverlayMixin` inheritance or an `# il-m1: <reason>` exemption. After MOD-LEG-1 through MOD-LEG-3, the three files no longer carry raw `--modal` class-manipulation calls. The exemption annotations (`# il-m1: pre-mixin legacy widget, not yet migrated`) are replaced by the new `# il-m1: owned by dismiss_overlay (permanent override)` comments in the `dismiss_overlay()` bodies — which is the correct post-migration annotation pattern already established by `ContextMenu` and `ReferenceModal`.

### Fix

No code change needed to `test_invariants.py` — the existing `IL-M1` gate will naturally go green once MOD-LEG-1 through MOD-LEG-3 are implemented, because:
1. Raw `add_class("--modal")` calls in `on_mount` (for ConfigOverlay) are deleted; the stale mount-time addition is gone.
2. The remaining `add_class("--modal")` / `remove_class("--modal")` calls in `show_overlay` / `open_sessions` / `open_search` / `dismiss_overlay` each carry a `# il-m1: owned by <method> (permanent widget override)` comment, satisfying the gate's same-line exemption check.
3. The old `# il-m1: pre-mixin legacy widget, not yet migrated` annotations in the raw locations are removed; the gate's AST walk will find no un-annotated raw `--modal` mutations.

Note: the IL-M1 gate checks for a `# il-m1:` comment on the **same line** as the `add_class`/`remove_class` call — it does NOT inspect class hierarchy or MRO. All fix snippets in MOD-LEG-1 through MOD-LEG-3 include the required inline annotation.

Verify the gate passes by running:
```
pytest tests/tui/test_invariants.py::TestModalDiscipline -x
```

---

## Implementation order

1. **MOD-LEG-1** — `ConfigOverlay` first; most complex dismiss paths (4 internal call sites), but self-contained in one file.
2. **MOD-LEG-2** — `SessionOverlay` next; simpler dismiss paths, one file (`_legacy.py`).
3. **MOD-LEG-3** — `HistorySearchOverlay` next; most complex `dismiss_overlay` body (debounce cancel, hint restore), but well-understood from reading the existing `action_dismiss`.
4. **MOD-LEG-4** — `dismiss_all_info_overlays` fix last; depends on all three overlay `dismiss_overlay()` overrides existing before the cross-cutting fix makes sense.
5. **IL-M1 gate verification** — run `test_invariants.py::TestModalDiscipline` after MOD-LEG-1 through MOD-LEG-3 to confirm no new raw `--modal` violations.

---

## Test file layout

```python
# tests/tui/test_legacy_overlay_migration.py

class TestConfigOverlayMigration:         # 8  (MOD-LEG-1; +1 all-paths dismiss_overlay)
class TestSessionOverlayMigration:        # 9  (MOD-LEG-2; +1 double-open guard, +1 action_new_session)
class TestHistorySearchOverlayMigration:  # 9  (MOD-LEG-3; +1 double-open guard)
class TestDismissAllInfoOverlays:         # 5  (MOD-LEG-4; includes ReferenceModal coverage)
class TestDismissFloatingPanels:          # 1  (MOD-LEG-4; _dismiss_floating_panels in app.py)
# Total: 32
```

All tests use a minimal stub `_FakeApp` (simulating `HermesApp` with a `_modal_stack: list` and `push_modal`/`pop_modal`/`is_modal_active` methods) and mount the overlay under test in a minimal `App` using Textual's `Pilot`-less `_get_default_screen()` pattern where possible. Tests for `dismiss_all_info_overlays` (MOD-LEG-4) use a single stub `App` that mounts all six overlay types to verify per-class behavior in one `Pilot` run. Focus-restore tests mock `app.focused` to a stub `Widget` that records `.focus()` calls.

Tests do NOT run the full `HermesApp`; all widget interactions go through the minimal stub to keep each test under 200ms.
