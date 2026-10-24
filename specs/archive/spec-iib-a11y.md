# InlineImageBar — Keyboard Navigation + Density Spec (SPEC-IIB-A11Y)

**Status:** DRAFT
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** IIB-UX-4, IIB-DSGN-1
**Test file:** `tests/tui/test_inline_image_bar_a11y.py`
**Estimated tests:** ~7

---

## Summary

`InlineImageBar` thumbnails are mouse-only today. Add keyboard reachability
(Tab into bar, `[` / `]` to cycle, Enter to scroll-to-image, Escape to
return). Add a `--compact` density variant that shrinks the bar from 7 rows
to 5 when the app is in compact mode.

---

## IIB-A11Y-1 — Focusable thumbnails

### Problem

`InlineThumbnail` does not set `can_focus = True`; tab order skips the bar.

### Fix

```python
class InlineThumbnail(TooltipMixin, Widget):
    can_focus = True

    BINDINGS = [
        Binding("enter", "activate", "scroll to image"),
        Binding("[", "prev", "previous thumbnail"),
        Binding("]", "next", "next thumbnail"),
        Binding("escape", "blur_back", "back to output"),
    ]

    def action_activate(self) -> None:
        self.post_message(InlineImageBar.ThumbnailClicked(self._path, self._index))

    def action_prev(self) -> None:
        self.screen.focus_previous(InlineThumbnail)

    def action_next(self) -> None:
        self.screen.focus_next(InlineThumbnail)

    def action_blur_back(self) -> None:
        try:
            self.app.query_one(OutputPanel).focus()
        except NoMatches:
            pass
```

### Tests (4)

- `test_thumbnail_focusable`
- `test_thumbnail_enter_emits_clicked_message`
- `test_thumbnail_bracket_keys_cycle_focus`
- `test_thumbnail_escape_returns_to_output_panel`

---

## IIB-A11Y-2 — Compact density

### Problem

Bar height is fixed at 7 rows. In compact mode the bottom chrome
(image bar + hint bar + nameplate + status bar) eats vertical space the user
needs for the conversation.

### Fix

```css
InlineImageBar {
    height: 7;
    /* ... */
}
InlineImageBar.--compact {
    height: 5;
}
InlineThumbnail {
    width: 10;
    height: 6;
    margin: 0 1;
}
InlineImageBar.--compact InlineThumbnail {
    width: 8;
    height: 4;
}
```

`InlineImageBar` watches `app.compact` and toggles `--compact` class. Thumb
strip decode uses smaller `(8, 4)` dimensions when in compact density.

### Tests (3)

- `test_inline_image_bar_compact_class_synced_with_app_compact`
- `test_inline_thumbnail_dims_reduced_in_compact`
- `test_inline_image_bar_compact_height_5_rows`

---

## Implementation order

1. **IIB-A11Y-1** — focus + bindings.
2. **IIB-A11Y-2** — density.

---

## Test file layout

```python
class TestThumbnailFocus:          # 4 tests
class TestThumbnailDensity:        # 3 tests
# Total: 7 tests
```

---

## Risks

- Existing focus tests (AT-* lint) will break if `InlineThumbnail` is in the
  default tab cycle when bar is empty — mitigate by gating `can_focus` on
  `_paths` non-empty.
- Compact mode strip decode happens twice (once normal, once compact) on
  density toggle; cache by `(path, dims)` tuple to avoid re-decode.
