# Resize — Media, Prose, Drawbraille Gating

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** RZ-MED-H5, RZ-MED-H6, RZ-MED-M3, RZ-MED-M6
**Test file:** `tests/tui/test_resize_media_prose.py`
**Estimated tests:** 17

---

## Summary

Four widgets execute expensive resize handlers without any delta gate:
`InlineImage` re-transmits Kitty image bytes on every cascade,
`InlineProseLog` resets render-mode caches every cascade,
`MediaPlayerWidget` refreshes its seekbar every cascade, and
`DrawbrailleOverlay` mutates animation params every cascade. During a single
user drag (typically 5–20 events), each does the full work that many times.
This spec gates all four on the dimension(s) they actually consume.

---

## RZ-MED-H5 — InlineImage: gate Kitty re-transmit on size change

### Problem

`widgets/inline_media.py:232-234` (`InlineImage` class):

```python
def on_resize(self, event: object) -> None:
    if self.image is not None:
        self.watch_image(self.image)
```

`watch_image` calls into `kitty_graphics` to re-encode + re-transmit the
image via the Kitty graphics protocol — a full base64-encoded PNG payload
written to stderr. Fires on every Resize event, including height-only and
identical re-cascades. On a 5-event drag with one inline image: 5× full
image transmission.

### Fix

Cache last `(w, h)` on `InlineImage`; only re-transmit when either changes.

```python
def __init__(self, ...) -> None:
    ...
    self._last_resize_size: tuple[int, int] = (-1, -1)

def on_resize(self, event: object) -> None:
    # Use _reactive_image (internal backing attr) to avoid ReactiveError
    # when on_resize fires before the widget is fully mounted.
    img = self._reactive_image  # type: ignore[attr-defined]
    if img is None:
        return
    new_size = (
        getattr(getattr(event, "size", None), "width", 0),
        getattr(getattr(event, "size", None), "height", 0),
    )
    if new_size == self._last_resize_size:
        return
    self._last_resize_size = new_size
    self.watch_image(img)
```

### Tests (5)

All five tests use `__new__` + manual attribute injection. `image` is a
Textual `reactive` on `InlineImage` — do **not** assign it directly on an
unmounted widget. Instead, inject the backing attribute via
`obj._reactive_image = <sentinel>` and stub `watch_image` with
`unittest.mock.patch.object(obj, "watch_image")` before calling
`on_resize`. Resize events are `SimpleNamespace(size=Size(w, h))` where
`Size` is `textual.geometry.Size`.

- `test_first_resize_transmits` — inject `_reactive_image = object()` (truthy),
  `_last_resize_size = (-1, -1)`; fire `Size(40, 20)` event; assert
  `watch_image` called once.
- `test_identical_resize_skips_transmit` — fire `Size(40, 20)` twice; assert
  `watch_image` called once total.
- `test_width_change_transmits` — fire `Size(40, 20)` then `Size(50, 20)`;
  assert called twice.
- `test_height_change_transmits` — fire `Size(40, 20)` then `Size(40, 25)`;
  assert called twice.
- `test_resize_without_image_no_transmit` — inject `_reactive_image = None`;
  fire `Size(40, 20)`; assert `watch_image` not called.

**Note on reactive access.** The fix snippet reads `self._reactive_image`
(Textual's internal backing attribute for the `image` reactive, named
`_reactive_image` per `reactive.internal_name`). This avoids `ReactiveError`
on unmounted widgets and makes the handler safe to call in all lifecycle
phases. Tests inject this attribute directly.

---

## RZ-MED-H6 — Prose: scope render-mode cache reset to cell-px change

### Problem

`widgets/prose.py:132-148` (actual code, abbreviated):

```python
def on_resize(self, event: Any) -> None:
    from hermes_cli.tui.kitty_graphics import _cell_px, _reset_cell_px_cache
    _reset_cell_px_cache()
    self._render_mode_cache = None  # force recompute with new cell dims
    new_px = _cell_px()
    if new_px != self._last_cell_px:
        self._last_cell_px = new_px
        self._image_cache.invalidate_for_resize()
        for idx, iline in list(self._inline_lines.items()):
            ...
    self.refresh()
```

`self._render_mode_cache = None` fires **unconditionally** on every resize
cascade, even when cell pixel dims are identical. The render-mode cache is
then re-computed on the next paint — wasted work on every drag event. That
is the only wasted work: `_reset_cell_px_cache()` and `self.refresh()` must
remain unconditional (see note below).

**Cell-px cache semantics (resolved).** `_cell_px()` itself calls
`TIOCGWINSZ` directly on every invocation and has no internal cache.
`_reset_cell_px_cache()` resets the cache used by the public wrappers
`cell_width_px()` / `cell_height_px()`. Because `_cell_px()` — not the
wrappers — is what `on_resize` calls, `_reset_cell_px_cache()` has no effect
on the correctness of this handler. It is kept (harmlessly) every resize so
the public wrappers reflect updated dims if called from other paths after a
resize. The `TIOCGWINSZ` pixel fields (`ws_xpixel`, `ws_ypixel`) report the
terminal window's physical pixel dimensions divided by the cell grid, so they
**do** change on both font-size changes and window-pixel resizes (dragging the
window frame on a pixel-exact tiling WM). They are stable during pure
column/row reflows with a fixed window size. The existing behavior of probing
on every resize is therefore correct; only the `_render_mode_cache` reset
should be gated.

### Fix

Move only `_render_mode_cache = None` inside the cell-px-changed branch.
Keep `_reset_cell_px_cache()`, the existing probe, and `self.refresh()`
unconditional.

```python
def on_resize(self, event: Any) -> None:
    from hermes_cli.tui.kitty_graphics import _cell_px, _reset_cell_px_cache
    # Reset the public-wrapper cache so cell_width_px()/cell_height_px()
    # reflect new dims after this resize.
    _reset_cell_px_cache()
    new_px = _cell_px()
    if new_px != self._last_cell_px:
        self._last_cell_px = new_px
        self._render_mode_cache = None  # moved inside — only reset when dims change
        self._image_cache.invalidate_for_resize()
        for idx, iline in list(self._inline_lines.items()):
            plan = self._build_paint_plan(iline, self._line_to_text(iline))
            self._inline_paint[idx] = plan
            self._logical_visual_rows[idx] = max(len(plan), 1)
        for idx, iline in list(self._inline_lines.items()):
            self._prerender_line_images(idx, iline)
    self.refresh()
```

**Initialization note.** `_last_cell_px` is initialized to `(0, 0)` in
`__init__` (not `None`). The first resize will always mismatch (ioctl returns
a real pixel size), so initialization runs correctly on the first event.

### Tests (4)

- `test_first_resize_initializes_cell_px` — fresh widget (`_last_cell_px ==
  (0, 0)`), patch `_cell_px` to return `(8, 16)`, fire resize, assert
  `_render_mode_cache is None`, `_last_cell_px == (8, 16)`, and `refresh`
  called.
- `test_resize_with_unchanged_cell_px_skips_rebuild` — set
  `_last_cell_px = (8, 16)`, patch `_cell_px` to return `(8, 16)`, fire
  resize, assert `_render_mode_cache` unchanged (not reset) and
  `_build_paint_plan` not called; assert `refresh` still called.
- `test_resize_with_changed_cell_px_rebuilds` — set `_last_cell_px = (8, 16)`,
  patch `_cell_px` to return `(10, 20)`, fire resize, assert
  `_render_mode_cache is None` and `_build_paint_plan` called.
- `test_cell_px_cache_reset_every_resize` — assert `_reset_cell_px_cache`
  called on each fire (including when dims are unchanged), to keep public
  wrappers current.

---

## RZ-MED-M3 — MediaPlayerWidget: gate seekbar refresh on width change

### Problem

`widgets/media.py:155-157`:

```python
def on_resize(self, event: Any) -> None:
    if hasattr(self, "_seekbar"):
        self._seekbar.refresh()
```

Seekbar render width depends on terminal width; height is irrelevant. Refresh
on every cascade does an unnecessary repaint on height-only resize.

### Fix

```python
def on_resize(self, event: Any) -> None:
    if not hasattr(self, "_seekbar"):
        return
    new_w = getattr(getattr(event, "size", None), "width", 0)
    if new_w == self._last_seekbar_w:
        return
    self._last_seekbar_w = new_w
    self._seekbar.refresh()
```

`_last_seekbar_w: int = 0` added to `MediaPlayerWidget.__init__` (line ~128).
`_seekbar` is set in `on_mount`, so the `hasattr` guard in the fix is still
required for the edge case where `on_resize` fires before mount completes.

### Tests (3)

- `test_first_resize_refreshes_seekbar` — fresh widget, fire (60,20), assert
  refresh called.
- `test_height_only_resize_skips_refresh` — fire (60,20) then (60,25),
  assert refresh called once.
- `test_width_change_refreshes` — fire (60,20) then (80,20), assert refresh
  called twice.

---

## RZ-MED-M6 — DrawbrailleOverlay: gate anim params + refresh on dim change

### Problem

`drawbraille_overlay.py:610-614`:

```python
def on_resize(self, event: Resize) -> None:
    if self._anim_params is not None:
        self._anim_params.width = event.size.width * 2
        self._anim_params.height = event.size.height * 4
        self.refresh()
```

Animation params and refresh fire on every cascade. Drawbraille is the
expensive ambient anim; per-frame refresh queues a full repaint of the
overlay (which already runs at its configured fps via the orchestrator).
A user drag triggers 5–20 redundant refreshes piled on top of the normal
animation cadence.

### Fix

Gate on dimension change.

```python
def on_resize(self, event: Resize) -> None:
    if self._anim_params is None:
        return
    new_w = event.size.width * 2
    new_h = event.size.height * 4
    if new_w == self._anim_params.width and new_h == self._anim_params.height:
        return
    self._anim_params.width = new_w
    self._anim_params.height = new_h
    self.refresh()
```

### Tests (5)

All tests use `__new__` + manual attribute injection. `AnimParams` (from
`hermes_cli.tui.anim_engines._base`) requires `width` and `height` at
construction (no defaults). Inject stubs via
`types.SimpleNamespace(width=N, height=M)` or construct `AnimParams` with
explicit values. Mock `self.refresh` with `unittest.mock.MagicMock`.
`Resize` events: construct as `SimpleNamespace(size=SimpleNamespace(width=W,
height=H))`.

- `test_first_resize_sets_dims_and_refreshes` — inject `_anim_params` stub
  with `width=0, height=0`; fire `Resize(40, 20)`; assert dims become
  `width=80, height=80` and `refresh` called once.
- `test_identical_resize_skips_refresh` — stub `width=80, height=80`; fire
  `Resize(40, 20)` (maps to 80, 80); assert `refresh` not called.
- `test_width_change_refreshes` — stub `width=80, height=80`; fire
  `Resize(60, 20)` (maps to 120, 80); assert `refresh` called.
- `test_height_change_refreshes` — stub `width=80, height=80`; fire
  `Resize(40, 30)` (maps to 80, 120); assert `refresh` called.
- `test_no_anim_params_no_op` — `_anim_params = None`; fire `Resize(40, 20)`;
  assert no `AttributeError` raised and `refresh` not called.

---

## Implementation order

Independent. Land in any order. Suggested:

1. **RZ-MED-H5** (InlineImage) — biggest user-visible win (Kitty bytes).
2. **RZ-MED-H6** (InlineProseLog) — second-largest cost path.
3. **RZ-MED-M3** + **RZ-MED-M6** — small follow-ups.

---

## Test file layout

```python
# tests/tui/test_resize_media_prose.py

class TestInlineImageTransmitGate: ...    # 5 tests (H5)
class TestProseCellPxScope: ...           # 4 tests (H6)
class TestMediaSeekbarGate: ...           # 3 tests (M3)
class TestDrawbrailleResizeGate: ...      # 5 tests (M6)
# Total: 17 tests
```

All tests instantiate the widget with `__new__` + manual attribute injection
so no DOM mount is required. Resize events are constructed as
`SimpleNamespace(size=Size(w, h))` using `textual.geometry.Size` (has
`.width` and `.height` attributes). The M6 tests construct events the same
way (or use `types.SimpleNamespace(size=types.SimpleNamespace(width=W,
height=H))` — both are equivalent since only `.size.width` and `.size.height`
are accessed).
