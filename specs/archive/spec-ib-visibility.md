# ImageBar — Visibility Resolver Spec (SPEC-IB-VISIBILITY)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** IB-UX-3, IB-IMPL-1, IB-IMPL-5
**Test file:** `tests/tui/test_image_bar_visibility.py`
**Estimated tests:** ~9

---

## Summary

Centralise ImageBar visibility into a single resolver
`recompute_visibility()` on `ImageBar` that reads `self.app.size.height` and
`len(self.app.attached_images)` and flips the `--visible` CSS class. When the
bar is forced hidden by short terminal height (`h < 10`) but `attached_images`
is non-empty, the StatusBar grows a `📎N` chip (e.g. `📎2`) so the user is not
silently desynced from their pending payload.

Also adopts the `--visible` class pattern across both image bars (currently
`ImageBar` uses raw `display=` toggle; `InlineImageBar` already uses the class).

---

## IB-VIS-RESOLVER-1 — Single visibility writer

### Problem

`ImageBar.update_images` writes `self.display = True/False` directly
(`hermes_cli/tui/widgets/status_bar.py:1225/1237`) while
`services/watchers.on_size` writes `image_bar.styles.display = "none"/"block"`
based on `_static_content` (a private attr,
`hermes_cli/tui/services/watchers.py:97-101`). The two paths can race on
narrow→wide resize while images are empty, leaving `display=block` with no
content.

```python
# hermes_cli/tui/services/watchers.py:97-101  (current, to be replaced)
image_bar = self.app.query_one(ImageBar)
if h < 10:
    image_bar.styles.display = "none"
elif image_bar._static_content:        # leaks private attr
    image_bar.styles.display = "block"
```

### Fix

Add `recompute_visibility()` to `ImageBar`
(`hermes_cli/tui/widgets/status_bar.py`, after `__init__`). The method reads
app state directly so it can be called from any site without passing arguments:

```python
# hermes_cli/tui/widgets/status_bar.py  (new method on ImageBar)
def recompute_visibility(self) -> None:
    """Single authority for --visible class. Call after any state change."""
    h = self.app.size.height
    count = len(self.app.attached_images)
    if count == 0 or h < 10:
        self.remove_class("--visible")
    else:
        self.add_class("--visible")
```

Replace the `self.display = True/False` calls in `update_images`
(`status_bar.py:1225` and `1237`) with a call to `self.recompute_visibility()`
after content is updated. Replace the block in `watchers.on_size`
(`watchers.py:97-101`) with:

```python
# hermes_cli/tui/services/watchers.py  (replacement for lines 97-101)
try:
    image_bar = self.app.query_one(ImageBar)
    image_bar.recompute_visibility()
except (NoMatches, AttributeError):
    pass  # NoMatches: ImageBar not yet mounted during startup; AttributeError: app.size not set
```

### Tests (4)

- `test_visibility_hidden_when_count_zero_and_h_large` — calls
  `recompute_visibility()` with `attached_images=[]` and `height=20`; asserts
  `not bar.has_class("--visible")`
- `test_visibility_hidden_when_count_nonzero_and_h_small` — calls
  `recompute_visibility()` with `attached_images=[p]` and `height=5`; asserts
  `not bar.has_class("--visible")`
- `test_visibility_visible_when_count_nonzero_and_h_large` — calls
  `recompute_visibility()` with `attached_images=[p]` and `height=20`; asserts
  `bar.has_class("--visible")`
- `test_visibility_recomputed_on_resize_storm_no_residual_visible` — calls
  `recompute_visibility()` ten times alternating `height=5` and `height=20`
  with `attached_images=[]`; asserts `not bar.has_class("--visible")` after
  each call

---

## IB-VIS-RESOLVER-2 — StatusBar `📎N` chip when hidden-with-attachments

### Problem

When the bar is hidden by `h < 10`, the user has no signal that images are
still attached. They submit thinking the slate is clean.

### Fix

**Step A — new reactive on `HermesApp`** (`hermes_cli/tui/app.py`, in the
reactive declarations block near line 383):

```python
# hermes_cli/tui/app.py  (new reactive alongside attached_images)
status_attachment_count_hidden: reactive[int] = reactive(0)
```

**Step B — `_sync_status_attachment_chip` helper on `AppWatchers`**
(`hermes_cli/tui/services/watchers.py`, added after `on_attached_images`):

```python
# hermes_cli/tui/services/watchers.py  (new helper on AppWatchers)
def _sync_status_attachment_chip(self) -> None:
    """Write status_attachment_count_hidden based on current height + count."""
    h = getattr(self.app.size, "height", 0)
    count = len(self.app.attached_images)
    self.app.status_attachment_count_hidden = count if (count > 0 and h < 10) else 0
```

**Step C — call the helper from both write paths in `AppWatchers`:**

- Append a call to `self._sync_status_attachment_chip()` at the end of the
  existing `on_attached_images` method (`watchers.py:227-232`).
- Append a call to `self._sync_status_attachment_chip()` at the end of the
  `on_size` handler (`watchers.py:84-103`) so that a height change (count
  unchanged) also refreshes the chip.

**Step D — `StatusBar` renders the chip** (`hermes_cli/tui/widgets/status_bar.py`,
inside `StatusBar`): add a local field `_attachment_count_hidden: int = 0` and
subscribe to `status_attachment_count_hidden` in `on_mount` (same pattern as
`self.watch(app, "status_cwd", ...)` at line 683). The watch callback updates
`_attachment_count_hidden` and calls `self.refresh()`. Inside `StatusBar.render()`
read `self._attachment_count_hidden`: when non-zero, append `📎{count}` (e.g.
`📎2`) to the right segment between `status_cwd` and `status_provider`, with
tooltip `"{count} image(s) attached — terminal too short to show the image bar"`.

### Tests (3)

- `test_status_chip_appears_when_image_bar_forced_hidden` — sets
  `app.attached_images=[p]` and `size.height=5`; calls
  `_sync_status_attachment_chip()`; asserts
  `app.status_attachment_count_hidden == 1`
- `test_status_chip_disappears_when_terminal_grows` — sets count=1, height=5,
  calls helper; then sets height=20, calls helper; asserts
  `app.status_attachment_count_hidden == 0`
- `test_status_chip_zero_when_count_zero` — sets `app.attached_images=[]`,
  height=5; calls helper; asserts `app.status_attachment_count_hidden == 0`

---

## IB-VIS-RESOLVER-3 — Adopt `--visible` class everywhere

### Problem

`InlineImageBar` uses `--visible` class; `ImageBar` uses `self.display`. This
inconsistency leaks into tests (some assert `.display`, some assert
`has_class("--visible")`).

### Fix

`ImageBar.DEFAULT_CSS` currently has `display: none; height: auto;`
(`status_bar.py:1149-1154`). Add the `--visible` rule so the class toggle from
RESOLVER-1 takes effect:

```css
/* hermes_cli/tui/widgets/status_bar.py — ImageBar.DEFAULT_CSS (delta) */
ImageBar { display: none; height: auto; }
ImageBar.--visible { display: block; }
```

`recompute_visibility` (added in RESOLVER-1) already uses `add_class` /
`remove_class("--visible")` and replaces the `self.display` calls in
`update_images`. This step's scope is therefore:

1. Add the `ImageBar.--visible` CSS rule to `DEFAULT_CSS` (must happen before
   RESOLVER-1's class toggle has any visual effect — see Implementation order).
2. Sweep existing test sites that assert `bar.display` or `bar.styles.display`
   and update them to use `has_class("--visible")` (~6 tests in `test_app.py` /
   `test_drawbraille_v2.py` / `test_image_bar_*`).

No additional production-code `self.display` assignments remain after
RESOLVER-1 is applied.

### Tests (2)

- `test_image_bar_uses_visible_class_pattern` — asserts
  `"ImageBar.--visible" in ImageBar.DEFAULT_CSS`; and that calling
  `bar.add_class("--visible")` is the only path that makes the bar shown (no
  direct `display` assignment survives a grep of `ImageBar.update_images`)
- `test_inline_image_bar_visible_class_removed_when_paths_empty` — defensive:
  clears `_paths` then calls `_update_visibility()` (the existing
  `InlineImageBar` visibility method at `inline_media.py:419`); asserts
  `not bar.has_class("--visible")`

---

## Behavior table

| `h` | `count` | Outcome |
|-----|---------|---------|
| ≥10 | 0       | bar hidden (`--visible` absent), no status chip |
| ≥10 | ≥1      | bar visible (`--visible` present), no status chip |
| <10 | 0       | bar hidden (`--visible` absent), no status chip |
| <10 | ≥1      | bar hidden (`--visible` absent), status chip `📎N` |

---

## Implementation order

1. **IB-VIS-RESOLVER-3** — add `ImageBar.--visible` CSS rule to `DEFAULT_CSS`
   first so the class toggle in step 2 has an effect from the start.
2. **IB-VIS-RESOLVER-1** — add `recompute_visibility()`, replace
   `self.display` calls in `update_images`, rewire `watchers.on_size`. This
   step depends on the CSS rule from step 1.
3. **IB-VIS-RESOLVER-2** — add `status_attachment_count_hidden` reactive to
   `HermesApp`, add `_sync_status_attachment_chip` to `AppWatchers`, wire both
   call sites, wire `StatusBar` subscription. This step depends on
   `recompute_visibility` being stable from step 2.

---

## Test file layout

```python
# tests/tui/test_image_bar_visibility.py

class TestVisibilityResolver:           # 4 tests
class TestStatusBarAttachmentChip:      # 3 tests
class TestVisibleClassAdoption:         # 2 tests
# Total: 9 tests
```

All tests use `types.SimpleNamespace` stubs for `app.size` and
`app.attached_images`. No full app runs required (class toggle and reactive
write are both synchronous).

---

## Risks

- `services/watchers.on_size` is called frequently during resize storms;
  `recompute_visibility` must remain cheap (class toggle + integer len — no
  DOM queries, no layout reads beyond `self.app.size.height`).
- StatusBar already has a busy right segment. The `📎N` chip must be omitted
  (count=0 path) when the terminal is wide enough to show the image bar; this
  is guaranteed by the `h < 10` gate in `_sync_status_attachment_chip`.
- Existing tests that assert `bar.display` or `bar.styles.display` must be
  updated to `bar.has_class("--visible")` during RESOLVER-3. Out-of-scope
  sibling bars (HintBar, VoiceStatusBar) use their own display patterns and
  are not changed by this spec.
