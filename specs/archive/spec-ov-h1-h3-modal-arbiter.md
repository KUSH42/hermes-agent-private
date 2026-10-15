# Modal Arbiter — P1 Bypass Bundle Spec (SPEC-OV-H1-H3)

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** OV-H1 (`AnimConfigPanel`), OV-H2 (`AnimGalleryOverlay`), OV-H3 (`KeymapOverlay`), IL-M1 widening (lex/AST detection of the focus-trap triple shape)
**Test file:** `tests/tui/test_ov_h1_h3_modal_arbiter.py` (migrations) + extension to `tests/tui/test_invariants.py::TestModalDiscipline` (lint widening)
**Estimated tests:** 19 (5 + 5 + 5 + 4)

---

## Summary

Three permanently-mounted overlay widgets — `AnimConfigPanel`,
`AnimGalleryOverlay`, and `KeymapOverlay` — declare the focus-trapping triple
(`Binding("escape", …, priority=True)` + `can_focus = True` + `layer: overlay`)
but never inherit `ModalOverlayMixin`, never call `app.push_modal` /
`pop_modal`, and never write the `--modal` CSS class. They are modal by
behaviour but invisible to the modal arbiter: `app.is_modal_active()` returns
`False` while they are open, allowing `SkillPickerOverlay` and other
input-side handlers to mount on top, and allowing global plain-letter bindings
to fire if focus races off the panel.

The existing `IL-M1` lint gate (`tests/tui/test_invariants.py:1479`) keys on
raw `add_class("--modal")` / `remove_class("--modal")` calls — it cannot
detect bypasses that *never* touch the `--modal` class in the first place,
which is precisely the regression these three overlays exhibit. After
migrating each overlay to the established permanent-widget pattern (precedent:
`HistorySearchOverlay`, `ConfigOverlay`), this spec widens IL-M1 with a
companion AST check that flags the focus-trap triple shape on any class that
does not inherit `ModalOverlayMixin` or carry an explicit `# il-m1: <reason>`
exemption.

The lint widening runs **last** so it green-bars after the three migrations
land.

---

## OV-H1 — Migrate `AnimConfigPanel` to `ModalOverlayMixin`

### Problem

`hermes_cli/tui/widgets/anim_config_panel.py:153-657`

`AnimConfigPanel(Widget)` is the drawbraille animation config overlay.
Behaviourally it is a modal:
- `layer: overlay` (line 169) and `align: center middle`
- `can_focus = True` (line 199)
- `BINDINGS` includes `Binding("escape", "dismiss", priority=True)` (line 188)
- `show()` calls `self.focus()` (line 215) and `add_class("--visible")` (line 214)
- `on_blur` re-traps focus (lines 366-383): "while visible, never let focus escape the panel"
- `action_dismiss` (line 357) calls `remove_class("--visible")` then re-focuses `HermesInput`

But:
1. Does **not** inherit `ModalOverlayMixin`.
2. Never calls `self.app.push_modal(self)` / `pop_modal(self)`.
3. Never adds the `--modal` CSS class — `app.is_modal_active()` returns `False`
   while the panel is keyboard-trapping, which means `SkillPickerOverlay`'s
   `top_modal()` guard at `app.py:2822-2828` will let SkillPicker mount
   on top, and a racing `InterruptOverlay` reports itself as `top_modal()`.
4. IL-M1 (`tests/tui/test_invariants.py:1479`) **does not catch this** because
   the rule keys on `--modal` add/remove sites; AnimConfigPanel never adds
   `--modal`.

```python
# hermes_cli/tui/widgets/anim_config_panel.py:153
class AnimConfigPanel(Widget):                    # ← bypass: should be (ModalOverlayMixin, Widget)
    DEFAULT_CSS = """
    AnimConfigPanel { layer: overlay; ... }
    """
    BINDINGS = [
        Binding("escape", "dismiss", "Close", show=False, priority=True),  # focus-trap esc
        ...
    ]
    can_focus = True

    def show(self) -> None:
        ...
        self.add_class("--visible")
        self.focus()                              # ← no push_modal, no --modal

    def action_dismiss(self) -> None:
        self._save_fields_only()
        self.remove_class("--visible")            # ← no pop_modal, no --modal removal
        try:
            from hermes_cli.tui.input_widget import HermesInput
            self.app.query_one(HermesInput).focus()
        except (NoMatches, ImportError):
            pass  # NoMatches: widget absent; ImportError: module not yet loaded — best-effort
```

### Fix

Migrate to the **permanent-widget** `ModalOverlayMixin` pattern. Precedent:
`HistorySearchOverlay` (`hermes_cli/tui/widgets/overlays.py:398`).

Critical caveat (per `feedback_textual_mixin_bindings_invisible.md`): the
mixin's `BINDINGS` are invisible to Textual's `_merge_bindings`. The local
`Binding("escape", "dismiss", priority=True)` MUST remain on the concrete
class. Since `action_dismiss` will be rewritten to delegate to
`dismiss_overlay()`, the binding text does not change.

1. **Class declaration** — add the mixin (MRO: `ModalOverlayMixin` first):

   ```python
   from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

   class AnimConfigPanel(ModalOverlayMixin, Widget):
   ```

2. **Update existing `on_mount` (line 281) and `on_unmount` (line 284)** — both
   already exist; add the permanent-widget comment. `on_mount` body is already
   `pass`; `on_unmount` body must **preserve the existing `_preview_timer`
   cleanup** (lines 285-287) — do NOT replace it with a bare `pass`:

   ```python
   def on_mount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_mount().
       # push_modal / --modal are managed per show() / action_dismiss() cycle.
       pass

   def on_unmount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_unmount().
       # stack/focus cleanup is owned by action_dismiss().
       if self._preview_timer is not None:  # existing timer cleanup — must be preserved
           self._preview_timer.stop()
           self._preview_timer = None
   ```

3. **Update `show()` (line 210)** — capture focus opener, push modal, add
   `--modal`:

   ```python
   def show(self) -> None:
       """Show the panel and refresh fields from current config."""
       if self.has_class("--visible"):
           return  # already open — don't double-push the modal stack
       self._build_fields()
       self._refresh_body()
       self._capture_focus_caller()
       try:
           self.app.push_modal(self)  # il-m1: register in arbiter stack
       except AttributeError:  # push_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("AnimConfigPanel.show: app has no push_modal")
       self.add_class("--modal", "--visible")  # il-m1: owned by show (permanent widget override)
       self.focus()
   ```

4. **Replace `action_dismiss` (line 357)** — delegate stack/CSS/focus
   restore to `dismiss_overlay()`; keep the side-effect (`_save_fields_only`)
   before the dismiss call so persisted config is consistent regardless of
   focus-restore outcome:

   ```python
   def action_dismiss(self) -> None:
       self._save_fields_only()  # persist without re-showing overlay
       self.dismiss_overlay()
   ```

5. **Override `dismiss_overlay()`** (permanent-widget pattern) to handle the
   `remove_class` + `pop_modal` + focus restore. Match the `HistorySearchOverlay`
   precedent (`overlays.py:518-556`) exactly — `_restore_focus_to()` already
   handles the `HermesInput` fallback internally; do NOT add a second inline
   `HermesInput` lookup:

   ```python
   def dismiss_overlay(self) -> None:
       """Permanent-widget dismiss: hide without removing from DOM."""
       target = self._restore_focus_to()
       self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
       try:
           self.app.pop_modal(self)  # il-m1: deregister from arbiter stack
       except AttributeError:  # pop_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("AnimConfigPanel.dismiss_overlay: app has no pop_modal")
       if target is not None:
           try:
               if target.is_mounted:
                   target.focus()
           except Exception:
               _log.debug("AnimConfigPanel.dismiss_overlay: focus restore failed", exc_info=True)
   ```

6. **Keep `BINDINGS["escape"]`** as-is (line 188). Mixin BINDINGS are
   invisible — see feedback note. The local `escape → action_dismiss` binding
   stays on the concrete class.

7. **`on_blur` re-trap (line 366) is preserved** — focus trapping while
   `--visible` is part of the user-experience contract for this panel and is
   compatible with the modal-arbiter pattern (the arbiter governs *opening*
   peer modals; trap behaviour governs intra-modal focus).

### Behavior table

| Sequence | `_modal_stack` after | `--modal` on widget | `app.is_modal_active()` |
|---|---|---|---|
| App mount (widget created) | empty | absent | False |
| `show()` (first time) | `[AnimConfigPanel]` | present | True |
| `action_dismiss()` | empty | absent | False |
| `show()` re-entry (already visible) | `[AnimConfigPanel]` (no double-push) | present | True |
| Focus opener was tool block; dismiss | empty | absent | tool block focused |
| Opener unmounted between show/dismiss | empty | absent | HermesInput focused (fallback) |

### Tests (5)

- `test_anim_config_show_pushes_modal_stack` — calls `show()` on a stub app;
  asserts `app._modal_stack == [overlay]`, `"--modal" in overlay.classes`,
  `app.is_modal_active() is True`.
- `test_anim_config_dismiss_pops_modal_stack` — show then `action_dismiss`;
  asserts `_modal_stack == []` and `"--modal" not in overlay.classes`.
- `test_anim_config_double_show_does_not_double_push` — call `show()` twice;
  assert `_modal_stack` has length 1.
- `test_anim_config_dismiss_restores_captured_opener` — set `app.focused`
  to a fake tool block before `show()`; assert that tool block is `.focus()`-ed
  on dismiss (not `HermesInput`).
- `test_anim_config_dismiss_falls_back_to_input_when_opener_unmounted` —
  capture an opener whose `is_mounted` is False at dismiss time; assert
  `HermesInput.focus()` was called.

---

## OV-H2 — Migrate `AnimGalleryOverlay` to `ModalOverlayMixin`

### Problem

`hermes_cli/tui/widgets/anim_config_panel.py:731-886`

`AnimGalleryOverlay(Widget)` is the gallery picker for animation engines.
Identical bypass shape to OV-H1:
- `layer: overlay` (line 736)
- `can_focus = True` (line 764)
- `Binding("escape", "dismiss", priority=True)` (line 755)
- `show()` calls `self.focus()` (line 779) and `add_class("--visible")` (line 776)
- `action_dismiss` (line 846) only calls `remove_class("--visible")` and
  `HermesInput.focus()`

No `ModalOverlayMixin`, no `push_modal/pop_modal`, no `--modal` class.

```python
# hermes_cli/tui/widgets/anim_config_panel.py:731
class AnimGalleryOverlay(Widget):                # ← bypass
    BINDINGS = [
        Binding("escape", "dismiss", "Close", show=False, priority=True),
        ...
    ]
    can_focus = True

    def show(self) -> None:
        self._focus_idx = 0
        self.add_class("--visible")
        self._refresh_list()
        self._update_preview()
        self.focus()                              # ← no push_modal

    def action_dismiss(self) -> None:
        self.remove_class("--visible")            # ← no pop_modal, no --modal
        try:
            from hermes_cli.tui.input_widget import HermesInput
            self.app.query_one(HermesInput).focus()
        except (NoMatches, ImportError):
            pass
```

### Fix

Apply the same migration as OV-H1. Specifics:

1. `class AnimGalleryOverlay(ModalOverlayMixin, Widget):`
2. **`on_mount` already exists** (line 786) — replace the body with `pass` and
   add the permanent-widget comment. `show()` (step 4) already calls both
   `_refresh_list()` and `_update_preview()`; retaining them in `on_mount`
   causes a double-call on initial DOM mount. Match the OV-H1 pattern and the
   `HistorySearchOverlay` precedent (`overlays.py:461-464`):

   ```python
   def on_mount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_mount().
       # push_modal / --modal are managed per show() / action_dismiss() cycle.
       # show() owns initialization; on_mount must not duplicate those calls.
       pass
   ```

3. Add `on_unmount` stub — `AnimGalleryOverlay` has no timer cleanup so the
   body is `pass` (unlike OV-H1's timer preservation):

   ```python
   def on_unmount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_unmount().
       pass
   ```

4. **Update `show()` (line 773)**:

   ```python
   def show(self) -> None:
       """Show the gallery and focus it."""
       if self.has_class("--visible"):
           return  # already open — don't double-push the modal stack
       self._focus_idx = 0
       self._capture_focus_caller()
       try:
           self.app.push_modal(self)  # il-m1: register in arbiter stack
       except AttributeError:  # push_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("AnimGalleryOverlay.show: app has no push_modal")
       self.add_class("--modal", "--visible")  # il-m1: owned by show (permanent widget override)
       self._refresh_list()
       self._update_preview()
       self.focus()
   ```

5. **Replace `action_dismiss` (line 846)** to delegate to `dismiss_overlay()`:

   ```python
   def action_dismiss(self) -> None:
       self.dismiss_overlay()
   ```

6. **Override `dismiss_overlay()`** using the same simplified shape as OV-H1
   (match the `HistorySearchOverlay` precedent — no secondary inline
   `HermesInput` fallback):

   ```python
   def dismiss_overlay(self) -> None:
       """Permanent-widget dismiss: hide without removing from DOM."""
       target = self._restore_focus_to()
       self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
       try:
           self.app.pop_modal(self)  # il-m1: deregister from arbiter stack
       except AttributeError:  # pop_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("AnimGalleryOverlay.dismiss_overlay: app has no pop_modal")
       if target is not None:
           try:
               if target.is_mounted:
                   target.focus()
           except Exception:
               _log.debug("AnimGalleryOverlay.dismiss_overlay: focus restore failed", exc_info=True)
   ```

7. **Fix `action_open_config` (line 881)** — currently calls
   `self.remove_class("--visible")` without going through `dismiss_overlay()`.
   After migration this leaves the gallery on `_modal_stack` while invisible.
   Replace with a proper dismiss:

   ```python
   def action_open_config(self) -> None:
       self.action_dismiss()  # was: self.remove_class("--visible") — bypassed pop_modal
       try:
           self.app.query_one(AnimConfigPanel).show()
       except NoMatches:
           pass  # AnimConfigPanel not yet mounted — best-effort open
       except Exception:
           _log.debug("AnimGalleryOverlay.action_open_config: show() failed", exc_info=True)
   ```

   This means the gallery **exits** the stack before AnimConfigPanel enters.
   See the updated behavior table below.

8. Keep the local `Binding("escape", …, priority=True)` (mixin-bindings-
   invisible caveat).

`action_select` (line 823) ends with `self.action_dismiss()` — that path now
flows through `dismiss_overlay()` and pop_modal automatically. No additional
change needed.

### Behavior table

| Sequence | `_modal_stack` | `--modal` | Notes |
|---|---|---|---|
| `show()` | `[AnimGalleryOverlay]` | present | focus on widget |
| `action_select()` | empty | absent | engine selected → dismiss_overlay path |
| `action_dismiss()` (Esc) | empty | absent | symmetric pop |
| `action_open_config()` (`s` key) | `[AnimConfigPanel]` | AnimConfigPanel only | gallery dismisses first, then config opens; NOT nested stack |

### Tests (5)

- `test_anim_gallery_show_pushes_modal_stack` — show then assert stack/class.
- `test_anim_gallery_dismiss_pops_modal_stack` — dismiss path.
- `test_anim_gallery_select_pops_modal_stack` — `action_select()` triggers
  pop via dismiss path.
- `test_anim_gallery_double_show_does_not_double_push` — re-entry guard.
- `test_anim_gallery_open_config_dismisses_gallery` — `action_open_config()`:
  assert gallery is dismissed first (`_modal_stack == []` while gallery
  `remove_class` fires), then `AnimConfigPanel.show()` is called; assert final
  `_modal_stack == [AnimConfigPanel]` and gallery has no `--modal`/`--visible`.

---

## OV-H3 — Migrate `KeymapOverlay` to `ModalOverlayMixin`

### Problem

`hermes_cli/tui/widgets/overlays.py:258-391`

`KeymapOverlay(Widget)` is the F1 keyboard reference card. Same shape:
- `layer: overlay` (line 263), `dock: top`
- `BINDINGS` defines three priority Esc-equivalents (escape, F1, q — lines 279-281)
- `action_dismiss` (line 385) only `remove_class("--visible")` + `HermesInput.focus()`
- No `ModalOverlayMixin`, no `push_modal/pop_modal`, no `--modal` class
- `can_focus` **not explicitly set** — this means the IL-M1-W triple check (which
  requires all three of: priority-escape + `can_focus=True` + `layer: overlay`)
  would NOT flag `KeymapOverlay` in its current state. The migration must add
  `can_focus = True` so that future regressions to this class are caught by IL-M1-W.
  (See Fix step 1.)
- peer `HistorySearchOverlay` (line 398) IS migrated

This overlay is in the **same file** as the already-migrated
`HistorySearchOverlay` — H-3 ratifies that the migration sweep missed
`KeymapOverlay`.

```python
# hermes_cli/tui/widgets/overlays.py:258
class KeymapOverlay(Widget):                     # ← bypass
    BINDINGS = [
        Binding("escape", "dismiss", "Close", show=False, priority=True),
        Binding("f1",     "dismiss", "Close", show=False, priority=True),
        Binding("q",      "dismiss", "Close", show=False, priority=True),
    ]

    def action_dismiss(self) -> None:
        self.remove_class("--visible")            # ← no pop_modal, no --modal
        try:
            from hermes_cli.tui.input_widget import HermesInput
            self.app.query_one(HermesInput).focus()
        except (NoMatches, ImportError):
            pass
```

### Fix

Apply the OV-H1 migration shape. Specifics:

1. Class declaration — add mixin **and** `can_focus = True` (needed for IL-M1-W
   triple detection to cover this class):

   ```python
   from hermes_cli.tui.overlays._modal_mixin import ModalOverlayMixin

   class KeymapOverlay(ModalOverlayMixin, Widget):
       can_focus = True
   ```

2. Update existing `on_mount` (line 363) — add permanent-widget comment, do NOT
   call `super().on_mount()`. Preserve the body (`_update_content()`). Also note:
   the `on_resize` handler (line 366) that calls `_update_content()` when the
   terminal is resized must **not** be removed — it is a separate handler and
   remains unchanged:

   ```python
   def on_mount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_mount().
       # push_modal / --modal are managed per show / action_dismiss cycle.
       self._update_content()
   ```

3. Add `on_unmount` stub — body is `pass` (no timer cleanup here):

   ```python
   def on_unmount(self) -> None:
       # Permanent widget: do NOT call ModalOverlayMixin.on_unmount().
       pass
   ```

4. **Add a `show()` method** — `KeymapOverlay` currently has no explicit
   `show` method; it is opened by `app.action_*` adding `--visible`
   externally. Provide a single canonical entry point. Note: `self.focus()` is
   intentionally absent — `KeymapOverlay` is a read-only reference card that
   relies on priority bindings; explicit focus capture is not required:

   ```python
   def show(self) -> None:
       """Open the keymap reference; F1 / Esc / q dismiss."""
       if self.has_class("--visible"):
           return
       self._capture_focus_caller()
       try:
           self.app.push_modal(self)  # il-m1: register in arbiter stack
       except AttributeError:  # push_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("KeymapOverlay.show: app has no push_modal")
       self.add_class("--modal", "--visible")  # il-m1: owned by show (permanent widget override)
       self._update_content()
   ```

5. **Update both `KeymapOverlay` call sites in `app.py`**:

   **a. `action_show_help` (lines 2175-2184)** — replace the raw class mutations
   on both branches. The prose "update to invoke `show()`" covers BOTH the open
   branch (was `add_class("--visible")`) and the close branch (was
   `remove_class("--visible")`, which bypasses `pop_modal`):

   ```python
   # hermes_cli/tui/app.py:2175-2184 — action_show_help
   def action_show_help(self) -> None:
       try:
           km = self.query_one(KeymapOverlay)
           if km.has_class("--visible"):
               km.action_dismiss()         # was: km.remove_class("--visible") — bypassed pop_modal
           else:
               km.show()                   # was: km.add_class("--visible")
       except NoMatches:
           pass
   ```

   **b. `_dismiss_floating_panels` (lines 2297-2314)** — currently calls
   `ko.remove_class("--visible")` directly (line 2312). After migration this
   bypasses `pop_modal`. Replace with `ko.action_dismiss()`:

   ```python
   # hermes_cli/tui/app.py:2310-2313 — _dismiss_floating_panels
   try:
       ko = self.query_one(KeymapOverlay)
       if ko.has_class("--visible"):
           ko.action_dismiss()             # was: ko.remove_class("--visible") — bypassed pop_modal
   except NoMatches:
       pass
   ```

6. **Replace `action_dismiss` (line 385)** to delegate to `dismiss_overlay()`:

   ```python
   def action_dismiss(self) -> None:
       self.dismiss_overlay()
   ```

7. **Override `dismiss_overlay()`** using the simplified precedent pattern
   (same as OV-H1/OV-H2 — no redundant inline HermesInput fallback):

   ```python
   def dismiss_overlay(self) -> None:
       """Permanent-widget dismiss: hide without removing from DOM."""
       target = self._restore_focus_to()
       self.remove_class("--visible", "--modal")  # il-m1: owned by dismiss_overlay (permanent override)
       try:
           self.app.pop_modal(self)  # il-m1: deregister from arbiter stack
       except AttributeError:  # pop_modal absent in tests or pre-patch HermesApp — graceful degrade
           _log.debug("KeymapOverlay.dismiss_overlay: app has no pop_modal")
       if target is not None:
           try:
               if target.is_mounted:
                   target.focus()
           except Exception:
               _log.debug("KeymapOverlay.dismiss_overlay: focus restore failed", exc_info=True)
   ```

8. Keep the three concrete-class BINDINGS (`escape`, `f1`, `q`) — all three
   trigger `action_dismiss` which now flows through `dismiss_overlay()`.

### Behavior table

| Sequence | `_modal_stack` | `--modal` | Focus on dismiss |
|---|---|---|---|
| `show()` (F1) | `[KeymapOverlay]` | present | overlay (or current focus held) |
| `action_dismiss()` (Esc) | empty | absent | recorded opener (or HermesInput fallback) |
| `action_dismiss()` (F1 toggle) | empty | absent | recorded opener |
| `action_dismiss()` (q) | empty | absent | recorded opener |

### Tests (5)

- `test_keymap_show_pushes_modal_stack` — show; assert stack/class.
- `test_keymap_dismiss_via_escape_pops` — Esc path.
- `test_keymap_dismiss_via_f1_pops` — F1 toggle path.
- `test_keymap_dismiss_via_q_pops` — `q` path.
- `test_keymap_dismiss_restores_captured_opener` — opener focused on dismiss.

---

## IL-M1-W — Widen IL-M1 to detect focus-trap triple bypass

### Problem

`tests/tui/test_invariants.py:1445-1501` (`_ilm1_check_source` +
`TestModalDiscipline.test_il_m1_rejects_raw_modal_class_add`) keys solely on
raw `add_class("--modal")` / `remove_class("--modal")` calls. The OV-H1 / OV-H2
/ OV-H3 bypasses **never touch `--modal`** — they are invisible to the
existing IL-M1 gate. The lint must be widened so that any future
focus-trapping overlay that omits the modal-arbiter contract is mechanically
caught.

The diagnostic shape is the **focus-trap triple**:
1. The class has at least one priority Esc binding —
   `Binding("escape", …, priority=True)` (or the literal `priority=True`
   keyword on a Binding for `"escape"`).
2. The class declares `can_focus = True` at the class body (or inherits it
   non-default; for the static check we restrict to literal class-body
   assignment).
3. The class's `DEFAULT_CSS` string contains the rule fragment
   `layer: overlay`.

A class matching all three but **not** inheriting `ModalOverlayMixin` is a
modal-arbiter bypass.

### Fix

Add a companion AST checker `_ilm1w_check_source(src, filename)` and a new
test method `test_il_m1w_rejects_focus_trap_triple_without_mixin` to
`TestModalDiscipline`. Place it adjacent to the existing IL-M1 test in
`tests/tui/test_invariants.py`.

```python
def _ilm1w_check_source(src: str, filename: str) -> list[str]:
    """IL-M1-W: AST walk to find class definitions that exhibit the focus-trap
    triple (priority Esc binding + can_focus=True + 'layer: overlay' in
    DEFAULT_CSS) without inheriting ModalOverlayMixin and without an explicit
    '# il-m1: <reason>' exemption on the class def line.
    """
    tree = ast.parse(src, filename=filename)
    violations: list[str] = []
    lines = src.splitlines()

    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue

        # (a) Inherits ModalOverlayMixin? -> skip
        base_names = {b.id for b in node.bases if isinstance(b, ast.Name)}
        base_names |= {
            b.attr for b in node.bases if isinstance(b, ast.Attribute)
        }
        if "ModalOverlayMixin" in base_names:
            continue

        # (b) Exempt by # il-m1: comment on class def line? -> skip
        defline = lines[node.lineno - 1] if node.lineno <= len(lines) else ""
        if "# il-m1:" in defline:
            continue

        has_priority_escape = False
        has_can_focus_true = False
        has_layer_overlay = False

        for stmt in node.body:
            # can_focus = True
            if isinstance(stmt, ast.Assign):
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "can_focus":
                        if isinstance(stmt.value, ast.Constant) and stmt.value.value is True:
                            has_can_focus_true = True

                # BINDINGS = [...]
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "BINDINGS":
                        if isinstance(stmt.value, (ast.List, ast.Tuple)):
                            for elt in stmt.value.elts:
                                if not isinstance(elt, ast.Call):
                                    continue
                                # Binding("escape", ..., priority=True)
                                if not (isinstance(elt.func, ast.Name) and elt.func.id == "Binding"):
                                    if not (isinstance(elt.func, ast.Attribute) and elt.func.attr == "Binding"):
                                        continue
                                key_arg = elt.args[0] if elt.args else None
                                if not (isinstance(key_arg, ast.Constant) and key_arg.value == "escape"):
                                    continue
                                for kw in elt.keywords:
                                    if (
                                        kw.arg == "priority"
                                        and isinstance(kw.value, ast.Constant)
                                        and kw.value.value is True
                                    ):
                                        has_priority_escape = True

                # DEFAULT_CSS = "..."
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "DEFAULT_CSS":
                        css_val = stmt.value
                        if isinstance(css_val, ast.Constant) and isinstance(css_val.value, str):
                            if "layer: overlay" in css_val.value:
                                has_layer_overlay = True

        if has_priority_escape and has_can_focus_true and has_layer_overlay:
            violations.append(
                f"{filename}:{node.lineno}: class {node.name} exhibits the "
                f"focus-trap triple (priority esc + can_focus=True + layer: overlay) "
                f"without ModalOverlayMixin and without '# il-m1:' exemption"
            )

    return violations
```

```python
def test_il_m1w_rejects_focus_trap_triple_without_mixin(self) -> None:
    """IL-M1-W — every class in hermes_cli/tui that exhibits the focus-trap
    triple must either inherit ModalOverlayMixin or carry an explicit
    '# il-m1: <reason>' annotation on the class def line."""
    tui_dir = _REPO_ROOT / "hermes_cli" / "tui"
    violations: list[str] = []
    for py_file in sorted(tui_dir.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        try:
            source = py_file.read_text(encoding="utf-8")
        except OSError:
            continue
        try:
            file_violations = _ilm1w_check_source(source, str(py_file.relative_to(_REPO_ROOT)))
        except SyntaxError:
            continue
        violations.extend(file_violations)
    assert not violations, (
        "IL-M1-W: focus-trap triple without ModalOverlayMixin or '# il-m1:' exemption:\n"
        + "\n".join(violations)
    )
```

### Allowed bypasses

A class that legitimately exhibits the triple but is NOT a modal (e.g. a
floating preview that genuinely should not register in the arbiter) may
opt out with `# il-m1: <reason>` on the class def line. As of this spec
**no existing classes are expected to need an exemption** — after OV-H1/H2/H3
land, the lint should pass with zero exemptions across `hermes_cli/tui/**/*.py`.

**Note on `KeymapOverlay` coverage:** `KeymapOverlay` lacked `can_focus = True`
in its current form and would NOT have triggered the triple check. OV-H3 Fix
step 1 adds `can_focus = True` to the class body so that after migration (and
for any future regression that strips the mixin), IL-M1-W detects the bypass.

### Behavior table

| Class shape | Has mixin? | Has `# il-m1:` on def line? | Result |
|---|---|---|---|
| Triple + `ModalOverlayMixin` | yes | — | pass |
| Triple, no mixin, no annotation | no | no | **fail** |
| Triple, no mixin, with annotation | no | yes | pass (explicit opt-out) |
| Has only one or two of triple | — | — | pass (out of scope) |
| No `BINDINGS`, no `can_focus`, no `layer: overlay` | — | — | pass |

### Tests (4)

- `test_il_m1w_flags_triple_without_mixin` — synthetic source defining a
  `class Foo(Widget): BINDINGS=[Binding("escape", "dismiss", priority=True)]; can_focus=True; DEFAULT_CSS="""Foo { layer: overlay; }"""`;
  asserts `_ilm1w_check_source` returns one violation.
- `test_il_m1w_passes_with_mixin` — same source but `class Foo(ModalOverlayMixin, Widget)`;
  asserts no violations.
- `test_il_m1w_passes_with_il_m1_annotation` — same source but `class Foo(Widget):  # il-m1: floating preview, not a modal`;
  asserts no violations.
- `test_il_m1w_repo_walk_passes_after_migrations` — runs the full TUI tree
  walk and asserts zero violations (this is the gate that turns green only
  after OV-H1/H2/H3 land; it is the last test in the implementation order).

---

## Implementation order

1. **OV-H1** (`AnimConfigPanel` migration) — first because the panel is the
   most-touched modal of the three (used by `/anim config` and the gallery's
   `s` key) and exercises the focus-trap-with-`on_blur` interaction; landing
   it first surfaces any rough edges in the mixin pattern when combined with
   focus trapping.
2. **OV-H2** (`AnimGalleryOverlay` migration) — second. Includes the
   `action_open_config` fix (step 7) which replaces `remove_class("--visible")`
   with `action_dismiss()` so the gallery properly exits the modal stack before
   AnimConfigPanel opens.
3. **OV-H3** (`KeymapOverlay` migration) — third; mechanical, no nesting.
   Required to land BEFORE the IL-M1-W repo-walk test or the lint gate fails.
4. **IL-M1-W widening** (`tests/tui/test_invariants.py`) — last. The
   synthetic-source tests can land at any point, but
   `test_il_m1w_repo_walk_passes_after_migrations` will fail until OV-H1/H2/H3
   are merged. Order ensures the gate green-bars on PR merge.

---

## Risk / rollback

**Risk surfaces:**
- **Mixin BINDINGS invisibility** — verified gotcha
  (`feedback_textual_mixin_bindings_invisible.md`). All three migrations
  preserve the local `Binding("escape", …, priority=True)` on the concrete
  class, NOT moved to the mixin.
- **`on_blur` re-trap (AnimConfigPanel)** — preserved. Re-trap interacts
  with peer modal opening (e.g. user opens AnimConfigPanel → an
  `InterruptOverlay` mounts). After migration, `top_modal()` correctly
  identifies the topmost modal and the existing `InterruptOverlay`-aware
  branch in `on_blur` (line 371) continues to work.
- **AnimConfigPanel `_save_fields_only` ordering** — moved to BEFORE
  `dismiss_overlay()`. If `dismiss_overlay()` raises, fields are still
  persisted — matches existing behaviour (where save runs before
  `remove_class`).
- **Focus-restore divergence** — old `action_dismiss` always focused
  `HermesInput`; new `dismiss_overlay()` prefers the captured opener and
  falls back to `HermesInput` only when no opener was captured or it has
  unmounted. This is the spec-aligned behaviour per Z-6 / R-1 / R-2 and
  matches the precedent migrations (ConfigOverlay, HistorySearchOverlay).
  No regression for the common case (Esc from a freshly-typed-into composer
  → `_focus_caller` is `HermesInput` → behaviour identical).
- **`KeymapOverlay.show()` is new; two app.py call sites must be updated** —
  `action_show_help` (line 2175) and `_dismiss_floating_panels` (line 2297)
  both manipulate `KeymapOverlay` directly with `add_class`/`remove_class`.
  Both MUST be updated (OV-H3 step 5a and 5b) or `push_modal`/`pop_modal`
  won't fire on the missed path, leaving the stack inconsistent.

**Rollback path:** Each migration is one-class-at-a-time and self-contained.
If OV-H2's `action_open_config` fix causes a regression, revert OV-H2 alone —
OV-H1 and OV-H3 are independent. The IL-M1-W lint can be reverted by deleting the
new test method and helper without touching production code.

**Targeted test command:**

```bash
pytest tests/tui/test_ov_h1_h3_modal_arbiter.py tests/tui/test_invariants.py::TestModalDiscipline -v
```

---

## Test file layout

```python
# tests/tui/test_ov_h1_h3_modal_arbiter.py

class TestOvH1AnimConfigPanel:    # 5 tests
    ...
class TestOvH2AnimGalleryOverlay: # 5 tests
    ...
class TestOvH3KeymapOverlay:      # 5 tests
    ...
# Total in this file: 15 tests

# tests/tui/test_invariants.py — additions to existing TestModalDiscipline
class TestModalDiscipline:        # +4 tests
    test_il_m1_rejects_raw_modal_class_add        # existing
    test_il_m1w_flags_triple_without_mixin        # new
    test_il_m1w_passes_with_mixin                 # new
    test_il_m1w_passes_with_il_m1_annotation      # new
    test_il_m1w_repo_walk_passes_after_migrations # new
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks for
`app.push_modal` / `app.pop_modal` / `app._modal_stack` / `app.focused`.
No full-app runs required; the migrations are testable at the
permanent-widget level by instantiating each class with a stub `app`
attribute exposing the modal-stack contract.

**Out-of-scope reminder:** OV-H4 (`ToolPanelHelpOverlay` in
`hermes_cli/tui/overlays/_legacy.py:310-454`) is a fourth modal-arbiter
bypass plus an R-1/R-2 focus-restore bug (focus is forced to `HermesInput`
instead of the prior tool block). It is NOT covered here — it requires
both a migration AND a focus-restore-target rework, and belongs in a
separate spec.
