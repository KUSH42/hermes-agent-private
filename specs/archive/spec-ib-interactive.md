# ImageBar — Per-Item Interaction Spec (SPEC-IB-INTERACTIVE)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** IB-UX-1, IB-UX-5 (audit `AUDIT_imagebar_paste_drop_2026-05-09.md`)
**Test file:** `tests/tui/test_image_bar_interactive.py`
**Estimated tests:** ~12

---

## Summary

Promote each input attachment in `ImageBar` from a comma-joined Text label
to an interactive chip that the user can click, focus, and remove individually.
Today the only way to detach an image is `clear_attached_images`, which drops
all of them — a frequent regret for users who staged 3 screenshots and want
to retract just one. The chip carries leading `📎`, truncated filename, and a
trailing ✕ hot-zone; the bar is keyboard reachable; per-remove feedback
(hint-bar flash) provides signal symmetric with the per-add shimmer already
in place. A shimmer-on-remove animation is deferred to SPEC-IB-VISUAL
(IB-UX-5 visual polish).

---

## IB-INT-1 — Attachment chip widget

### Problem

`ImageBar.update_images` rebuilds a single `Text` per change:

```python
# widgets/status_bar.py:1222
def update_images(self, images: list) -> None:
    if images:
        self.display = True
        names = ", ".join(getattr(img, "name", str(img)) for img in images)
        base_text = Text(f"📎 {names}", style="dim")
```

There is no per-image hit target, no focusable element, no remove affordance.

### Fix

Introduce `AttachmentChip` in `hermes_cli/tui/widgets/status_bar.py`, alongside
`ImageBar`. `_truncate` is already defined at line 1258 of that file and is
available in the same module scope. Place the class between the
`_ATTACHMENT_CSS_DEFAULTS` helper block (ends ~line 1140) and the `ImageBar`
class (line 1142), so that `ImageBar.update_images` can reference it.

`can_focus` is passed as a class-keyword argument to match the existing project
pattern (`KindOverrideChip(Static, can_focus=False)` at line 255).

```python
# hermes_cli/tui/widgets/status_bar.py  (add after _check_attachment_tokens, before ImageBar)
class AttachmentChip(Static, can_focus=True):
    DEFAULT_CSS = """
    AttachmentChip {
        height: 1;
        padding: 0 1;
        color: $attachment-chip-fg;
        background: $attachment-chip-bg;
    }
    AttachmentChip:focus {
        text-style: bold reverse;
    }
    """
    BINDINGS = [
        Binding("delete,backspace", "remove", "Remove attachment"),
        Binding("left", "focus_prev_chip", "Previous chip"),
        Binding("right", "focus_next_chip", "Next chip"),
        Binding("escape", "blur_back", "Back to input"),
    ]
    class Removed(Message):
        def __init__(self, path: Path, index: int) -> None:
            super().__init__()
            self.path = path
            self.index = index

    def __init__(self, path: Path, index: int) -> None:
        super().__init__()
        self._path = path
        self._index = index

    def render(self) -> RenderResult:
        name = _truncate(self._path.name, 24)
        return Text.assemble(("📎 ", "dim"), (name, ""), ("  ✕", "dim"))

    def on_click(self, event: events.Click) -> None:
        # Hit-test ✕ tail: last 3 cells of the chip.
        if event.x >= self.region.width - 3:
            self.action_remove()
        # Body click: no action in this spec (IB-INT-1 scope only).

    def action_remove(self) -> None:
        self.post_message(self.Removed(self._path, self._index))

    def action_focus_prev_chip(self) -> None:
        self.screen.focus_previous(AttachmentChip)

    def action_focus_next_chip(self) -> None:
        self.screen.focus_next(AttachmentChip)

    def action_blur_back(self) -> None:
        try:
            self.app.query_one("#input-area").focus()
        except NoMatches:
            # #input-area may not be mounted yet during startup; focus loss is
            # acceptable in that edge case.
            pass
```

`ImageBar.update_images` is rewritten to mount/unmount chips diffed against
the live DOM query, never rebuilding all of them.

### Tests (5)

- `test_attachment_chip_renders_truncated_name` — 40-char name → 24-char + "…"
- `test_attachment_chip_click_on_x_emits_removed`
- `test_attachment_chip_click_on_body_does_not_remove`
- `test_attachment_chip_focusable_and_delete_emits_removed`
- `test_attachment_chip_escape_focuses_input_area`

---

## IB-INT-2 — ImageBar diff-mount + remove wiring

### Problem

`WatchersService.on_attached_images` calls `ImageBar.update_images` on every
change, which rebuilds the full display from scratch. There is no per-chip
diff logic and no path from `AttachmentChip.Removed` back into
`attached_images`.

### Fix

**Required prerequisite change** — add the following constant to
`hermes_cli/tui/services/feedback.py` alongside the other `HINT_KEY_*`
definitions (after `HINT_KEY_IMAGE_NOT_IN_VIEW`):

```python
HINT_KEY_ATTACHMENT_DETACH = "attachment-detach"
```

`IL-HB-1` in `tests/tui/test_hint_channel_discipline.py` enforces that all
`cancel("hint-bar")` calls carry `key=`; the new constant must be present before
any flash call references it.

**`ImageBar.update_images` rewrite** — stays in
`hermes_cli/tui/widgets/status_bar.py`, same file as `ImageBar` and
`AttachmentChip`. The existing shimmer machinery (`_shimmer_once`,
`_shimmer_timer`, `_shimmer_base`, `_static_content`) is **retained** for the
add-path shimmer; only `update_images` is replaced. The new method no longer
calls `_shimmer_once` on bulk update (that path is also deferred to
SPEC-IB-VISUAL). `_recompute_visibility` replaces the inline
`self.display = True/False` logic.

**Implementation note:** `widget.remove()` in Textual schedules DOM removal
asynchronously. The snapshot dict `current` is computed at the start of
`update_images` before any removals, so the mount loop correctly skips paths
already in `current`. The `self.query(AttachmentChip)` call in the mount loop
reflects the live DOM (which may still contain chips being removed), but because
we only compute `anchor` from the desired-order position and skip paths in
`current`, the ordering is stable.

```python
# hermes_cli/tui/widgets/status_bar.py — ImageBar.update_images replacement
def update_images(self, images: list[Path]) -> None:
    # Snapshot before any mutation so the mount loop can detect existing chips.
    current = {chip._path: chip for chip in self.query(AttachmentChip)}
    desired = list(images)
    desired_set = set(desired)

    # Remove chips no longer present.
    for path, chip in current.items():
        if path not in desired_set:
            chip.remove()

    # Mount new chips, preserving order via mount(before=...).
    for i, path in enumerate(desired):
        if path in current:
            current[path]._index = i
            continue
        live = self.query(AttachmentChip)
        anchor = live[i] if i < len(live) else None
        chip = AttachmentChip(path=path, index=i)
        if anchor:
            self.mount(chip, before=anchor)
        else:
            self.mount(chip)
    self._recompute_visibility()

def _recompute_visibility(self) -> None:
    """Show ImageBar when any chip is mounted; hide when empty."""
    self.display = bool(self.query(AttachmentChip))
```

**Remove handler** — `AttachmentChip.Removed` bubbles up the DOM to `HermesApp`
(in `hermes_cli/tui/app.py`), which is the correct ancestor for all bubble
handlers. `WatchersService` is a non-DOM service object and cannot receive
bubbled messages directly.

`AttachmentChip` must be exported from `hermes_cli/tui/widgets/__init__.py`
(alongside `ImageBar`) and added to the `from hermes_cli.tui.widgets import ...`
block in `app.py` (after `ImageBar` at line 82).

```python
# hermes_cli/tui/app.py — add to HermesApp
# Note: _fb is already imported at module level as
#   from hermes_cli.tui.services import feedback as _fb  (line 141)
# Note: AttachmentChip must be added to the widgets import block (after ImageBar)
def on_attachment_chip_removed(self, event: AttachmentChip.Removed) -> None:
    images = [p for p in list(self.attached_images) if p != event.path]
    self.attached_images = images
    self.feedback.flash(
        "hint-bar",
        f"detached {event.path.name}",
        duration=1.2,
        priority=3,
        key=_fb.HINT_KEY_ATTACHMENT_DETACH,
    )
```

### Tests (4)

- `test_image_bar_diff_mount_keeps_existing_chips_on_append`
- `test_image_bar_remove_chip_drops_from_attached_images`
- `test_image_bar_remove_flashes_hint_with_filename`
- `test_image_bar_remove_reindexes_remaining_chips`

---

## IB-INT-3 — Keyboard cycling between chips

### Problem

Tab from `#input-area` skips the bar entirely; chips have `can_focus=True` but
no left/right cycling.

### Fix

`AttachmentChip.BINDINGS` for `left`/`right` are already included in the
IB-INT-1 snippet (`action_focus_prev_chip` / `action_focus_next_chip`).
`Screen.focus_previous(selector)` and `focus_next(selector)` accept either a CSS
selector string or a widget class (`str | type[QueryType]`); passing
`AttachmentChip` directly is valid in Textual 8.x.

Tab order depends on `can_focus` being `True` on chips. When
`attached_images` is empty `ImageBar` contains no chips, so Tab naturally
bypasses the bar. `app.compose` already yields `#input-area` before
`ImageBar` (verified at `app.py` lines 817/821 and 790), so the natural Tab
order is correct.

### Tests (3)

- `test_attachment_chips_left_right_cycle`
- `test_attachment_chips_tab_reaches_first_when_focused_on_input_area`
- `test_attachment_chips_no_focus_when_bar_empty`

---

## Behavior table

| Action                | When                                      | Result |
|-----------------------|-------------------------------------------|--------|
| Click chip body       | always                                    | no action (body click is a no-op in this spec; a future SPEC-IB-VISUAL may add a size tooltip) |
| Click ✕ on chip       | always                                    | remove chip; flash `detached <name>` |
| Delete on focused chip| `attached_images` non-empty               | same as ✕ |
| Escape on focused chip| always                                    | focus `#input-area` |
| Tab from input        | `attached_images` non-empty               | reaches first chip |
| Tab from input        | `attached_images` empty                   | bypasses bar |
| Resize, h<10          | bar hidden, chips not reachable           | StatusBar shows `📎N` (SPEC-IB-VISIBILITY) |

---

## Implementation order

1. **`HINT_KEY_ATTACHMENT_DETACH`** — add constant to `services/feedback.py` first;
   subsequent steps depend on it compiling.
2. **IB-INT-1** — `AttachmentChip` standalone widget (including `left`/`right`
   BINDINGS) + tests pass without ImageBar wiring.
3. **IB-INT-2** — `ImageBar.update_images` diff-mount + `on_attachment_chip_removed`
   handler in `app.py`.
4. **IB-INT-3** — Verify keyboard cycling tests pass; no new code beyond what
   IB-INT-1 already added.

---

## Test file layout

```python
# tests/tui/test_image_bar_interactive.py

class TestAttachmentChipRender:        # 1 test
class TestAttachmentChipClick:         # 2 tests
class TestAttachmentChipKeyboard:      # 2 tests
class TestImageBarDiffMount:           # 2 tests
class TestImageBarRemoveWiring:        # 2 tests
class TestImageBarKeyboardCycling:     # 3 tests
# Total: 12 tests
```

All tests use `_FakeInput` for the input-area focus return path; chip-only tests
use direct Static instantiation without app.run_test.

---

## Risks

- Tab order regression on existing test_app.py focus suite — mitigated by the
  fact that an empty `ImageBar` contains no focusable chips, so Tab naturally
  skips the bar when `attached_images` is empty.
- ✕ hit-test on a 1-row Static depends on `region.width`; may be 0 before mount.
  Defer click tests to post-mount via `app.run_test()`/`pilot.click`.
- `HINT_KEY_ATTACHMENT_DETACH` must be added to `services/feedback.py` before
  any flash call references it. The `IL-HB-1` lint gate in
  `tests/tui/test_hint_channel_discipline.py` enforces that all `cancel("hint-bar")`
  calls carry `key=`; a flash call referencing an undefined constant will fail
  import-time, caught immediately.
- `on_attachment_chip_removed` belongs on `HermesApp` (DOM root), not on
  `WatchersService` (a non-DOM service object). Placing it on a non-DOM object
  will silently never fire.
