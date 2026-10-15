# InlineImageBar — Lifecycle Hardening Spec (SPEC-IIB-LIFECYCLE)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** IIB-UX-1, IIB-UX-2, IIB-UX-3, IIB-UX-5, IIB-IMPL-1, IIB-IMPL-3
**Test file:** `tests/tui/test_inline_image_bar_lifecycle.py`
**Estimated tests:** ~16

---

## Summary

`InlineImageBar` accumulates thumbnails across the entire conversation with
no cap, no dedupe, no clear-on-conversation-clear, and no user-visible
identifier on each thumbnail. Sessions with many images leak DOM widgets and
their cached half-block strips. This spec adds: LRU cap (40), realpath+mtime
dedupe, `clear()` API hooked into the `/clear` session-reset path in
`services/commands.py`, per-thumbnail tooltip showing the file path, a
`_recompute_visibility` helper called after every mount/remove to keep the
`--visible` class in sync, and a graceful "image no longer in view" hint
when the click target has been unmounted.

---

## IIB-LC-1 — LRU cap on accumulated thumbnails

### Problem

```python
# widgets/inline_media.py:331
def add_image(self, path: str) -> None:
    if not self._enabled: return
    self._paths.append(path)
    idx = len(self._paths)
    self.add_class("--visible")
    self.query_one(Horizontal).mount(InlineThumbnail(path=path, index=idx))
```

`_paths` grows unboundedly. After 50 inline images, 50 `InlineThumbnail`
widgets are mounted, each holding cached `Strip` lists (up to 60 cells × 6
rows) — visible memory cost.

### Fix

Add module-level constant `_MAX_THUMBNAILS = 40`. Replace the `__init__`
instance-state block with three new collections. Replace `add_image` with
the capped version shown below. Introduce three helpers: `_evict_oldest`,
`_sync_oldness_chip`, and `_next_index`.

```python
_MAX_THUMBNAILS = 40

# In InlineImageBar.__init__:
self._chips_by_key: dict[tuple[str, int], InlineThumbnail] = {}
self._chip_order: list[tuple[str, int]] = []   # oldest-first
self._evicted_count: int = 0
self._next_idx: int = 0
# Keep _paths only for backwards-compat attribute access; do not use for cap logic.
self._paths: list[str] = []
self._enabled: bool = True

def _next_index(self) -> int:
    """Return a monotonically increasing stable ID regardless of evictions."""
    idx = self._next_idx
    self._next_idx += 1
    return idx

def _evict_oldest(self, container: Horizontal) -> None:
    """Remove the oldest chip from the DOM and tracking structures."""
    if not self._chip_order:
        return
    oldest_key = self._chip_order.pop(0)
    chip = self._chips_by_key.pop(oldest_key, None)
    if chip is not None:
        chip.remove()   # cancels any in-flight _load_strips worker via on_unmount
    self._evicted_count += 1

def _sync_oldness_chip(self, container: Horizontal) -> None:
    """Mount or update the +M earlier images chip at the left of the bar.

    If _evicted_count == 0, remove any existing chip.  Otherwise, mount
    one the first time and update its label and tooltip on subsequent calls.
    """
    existing = list(container.query(_OldnessChip))
    if self._evicted_count == 0:
        for c in existing:
            c.remove()
        return
    label = f"+{self._evicted_count} earlier images"
    tip = f"{self._evicted_count} images pruned from the start of the bar"
    if existing:
        existing[0].update(label)
        existing[0].tooltip = tip
    else:
        container.mount(
            _OldnessChip(label, tooltip=tip),
            before=container.children[0] if container.children else None,
        )

def add_image(self, path: str) -> None:
    if not self._enabled:
        return
    key = self._dedupe_key(path)
    if key in self._chips_by_key:
        self._highlight_existing(key)              # IIB-LC-2
        return
    self._paths.append(path)
    container = self.query_one(Horizontal)
    if len(self._chips_by_key) >= _MAX_THUMBNAILS:
        self._evict_oldest(container)              # increments _evicted_count
    chip = InlineThumbnail(path=path, index=self._next_index())
    self._chips_by_key[key] = chip
    self._chip_order.append(key)
    container.mount(chip)
    self._sync_oldness_chip(container)
    self._recompute_visibility()                   # IIB-UX-5
```

`_OldnessChip` is a new 1-row `Static` subclass defined in
`widgets/inline_media.py`. It accepts `tooltip` via the standard Textual
`Widget.tooltip` property (set via `**kwargs` passthrough):

```python
class _OldnessChip(Static):
    """Small chip at the left of InlineImageBar showing pruned image count."""
    DEFAULT_CSS = """
    _OldnessChip {
        width: auto;
        height: 1;
        color: $text-muted;
        margin: 0 1;
    }
    """
```

### Tests (4)

- `test_inline_image_bar_lru_cap_at_max_thumbnails` — add 40 images; assert
  `len(container.query(InlineThumbnail)) == 40` and no `_OldnessChip` present.
- `test_inline_image_bar_evict_oldest_when_cap_exceeded` — add 41 images;
  assert 40 `InlineThumbnail` widgets and `bar._evicted_count == 1`; confirm
  the first path is no longer in `_chips_by_key`.
- `test_inline_image_bar_oldness_chip_appears_after_first_eviction` — add 41
  images; assert exactly one `_OldnessChip` is mounted; its rendered text
  starts with `"+1 earlier"`.
- `test_inline_image_bar_oldness_chip_count_grows_with_more_evictions` — add
  50 images; assert `_OldnessChip` text is `"+10 earlier images"`.

---

## IIB-LC-2 — Dedupe on (realpath, mtime)

### Problem

Same image arriving twice (tool re-mount on resize, tool retry, ToolGroup
replay) creates two thumbnails. Indexes drift. (`IIB-IMPL-1`: `idx =
len(self._paths)` after append makes indexes fragile when removes are added.)

### Fix

Compute key once on add. The stable `_next_index()` counter (introduced in
IIB-LC-1) replaces the `len(self._paths)` idiom, addressing IIB-IMPL-1.
Add `_dedupe_key` and `_highlight_existing` to `InlineImageBar`:

```python
def _dedupe_key(self, path: str) -> tuple[str, int]:
    p = Path(path).resolve()
    try:
        mtime = int(p.stat().st_mtime)
    except OSError:
        mtime = 0
    return (str(p), mtime)

def _highlight_existing(self, key: tuple[str, int]) -> None:
    """Pulse the existing chip for the given key (dedupe hit)."""
    chip = self._chips_by_key.get(key)
    if chip is None:
        return
    chip.add_class("--highlight-pulse")
    self.set_timer(0.6, lambda: chip.remove_class("--highlight-pulse"))
```

Re-add of an existing key calls `_highlight_existing` and returns early
without mounting a duplicate (see `add_image` in IIB-LC-1).

### Tests (3)

- `test_inline_image_bar_dedupe_on_realpath` — call `add_image(path)` twice
  with the same file; assert `len(container.query(InlineThumbnail)) == 1`.
- `test_inline_image_bar_dedupe_uses_mtime_to_distinguish_overwritten_files`
  — mock `Path.stat()` to return different mtimes on second call; assert two
  `InlineThumbnail` widgets are mounted.
- `test_inline_image_bar_dedupe_highlight_pulses_existing_chip` — add same
  path twice; assert the chip has CSS class `--highlight-pulse` immediately
  after the second `add_image` call; assert class is removed after 0.6 s
  (advance mock timer).

---

## IIB-LC-3 — `clear()` API + `/clear` session-reset hook

### Problem

No way to wipe the bar when the conversation is cleared. New conversation
inherits stale thumbnails from the previous one. The spec originally
referenced a `clear_conversation` lifecycle hook that does not exist; the
actual clear path is `handle_clear_tui()` in
`hermes_cli/tui/services/commands.py`.

### Fix

Add `clear()` to `InlineImageBar` in `widgets/inline_media.py`:

```python
def clear(self) -> None:
    """Remove all thumbnails and reset tracking state."""
    container = self.query_one(Horizontal)
    for chip in list(container.query(InlineThumbnail)):
        chip.remove()
    for chip in list(container.query(_OldnessChip)):   # type object, not string
        chip.remove()
    self._chips_by_key.clear()
    self._chip_order.clear()
    self._evicted_count = 0
    self._paths.clear()
    self._recompute_visibility()
```

Wire the call into `handle_clear_tui` in
`hermes_cli/tui/services/commands.py`, inside the try block, alongside the
output-panel `remove_children()` call. `NoMatches` is already imported at
the top of `commands.py`:

```python
# services/commands.py  — inside handle_clear_tui, after op.remove_children()
from hermes_cli.tui.widgets.inline_media import InlineImageBar as _IIB
try:
    app.query_one(_IIB).clear()
except NoMatches:
    pass
```

### Tests (3)

- `test_inline_image_bar_clear_removes_all_thumbnails` — add 5 images then
  call `clear()`; assert `container.query(InlineThumbnail)` returns empty.
- `test_inline_image_bar_clear_removes_oldness_chip_and_resets_counter` —
  add 45 images (triggers evictions); call `clear()`; assert no `_OldnessChip`
  present and `bar._evicted_count == 0`.
- `test_clear_conversation_hook_invokes_inline_image_bar_clear` — stub
  `InlineImageBar.clear` as a mock; call `handle_clear_tui()` via the
  CommandsMixin; assert the mock was called exactly once.

---

## IIB-LC-4 — Tooltip = relative-cwd path

### Problem

`InlineThumbnail._tooltip_text = "Click to scroll to image"` — generic; the
user can't distinguish 5 thumbnails.

### Fix

Override `on_mount` in `InlineThumbnail` to compute the tooltip before
delegating to `_load_strips`. The existing `on_mount` body is preserved:

```python
def on_mount(self) -> None:
    # Tooltip: relative-cwd when possible, absolute otherwise.
    cwd = Path(getattr(self.app, "get_working_directory", lambda: Path.cwd())())
    p = Path(self._path)
    try:
        rel = p.relative_to(cwd)
        self._tooltip_text = rel.as_posix()
    except ValueError:
        self._tooltip_text = p.as_posix()
    # Original on_mount body:
    self._load_strips()
```

### Tests (2)

- `test_inline_thumbnail_tooltip_relative_when_under_cwd` — mock
  `app.get_working_directory` to return `/tmp`; create thumbnail with
  `path="/tmp/img/foo.png"`; mount; assert `_tooltip_text == "img/foo.png"`.
- `test_inline_thumbnail_tooltip_absolute_when_outside_cwd` — mock cwd as
  `/tmp`; path is `/home/user/bar.png`; assert `_tooltip_text ==
  "/home/user/bar.png"`.

---

## IIB-LC-5 — Graceful "no longer in view" on click

### Problem

`app.on_inline_image_bar_thumbnail_clicked` in `app.py:1452` walks
`self.query(InlineImage)` and silently no-ops when no match (the InlineImage
was unmounted because its ToolBlock collapsed/got terminalized).

### Fix

In `app.py`, replace the handler with a version that flashes a deduplicated
hint on miss. Introduce a `HINT_KEY_IMAGE_NOT_IN_VIEW` constant in
`services/feedback.py` alongside the existing `HINT_KEY_*` constants:

```python
# services/feedback.py — alongside other HINT_KEY_* constants
HINT_KEY_IMAGE_NOT_IN_VIEW = "image-not-in-view"
```

```python
# app.py — replaces on_inline_image_bar_thumbnail_clicked
async def on_inline_image_bar_thumbnail_clicked(self, event: Any) -> None:
    """Scroll OutputPanel to the InlineImage matching the clicked thumbnail."""
    from hermes_cli.tui.widgets import InlineImage
    from hermes_cli.tui.services import feedback as _fb
    for widget in self.query(InlineImage):
        if getattr(widget, "_src_path", "") == event.path:
            try:
                self.query_one(OutputPanel).scroll_to_widget(widget, animate=True)
            except NoMatches:
                pass
            widget.add_class("--highlight-pulse")
            self.set_timer(0.6, lambda w=widget: w.remove_class("--highlight-pulse"))
            return
    self._flash_hint(
        "image no longer in view — scroll back to find it",
        1.5,
        key=_fb.HINT_KEY_IMAGE_NOT_IN_VIEW,
    )
```

Note: the lambda uses a default-argument capture (`w=widget`) to avoid the
closure-over-loop-variable pitfall.

### Tests (2)

- `test_thumb_click_match_scrolls_and_pulses` — mount a fake `InlineImage`
  with `_src_path="/tmp/a.png"`; fire `ThumbnailClicked(path="/tmp/a.png",
  index=0)`; assert `scroll_to_widget` called; assert `InlineImage` has
  `--highlight-pulse` class; advance timer 0.6 s; assert class removed.
- `test_thumb_click_no_match_flashes_hint` — no `InlineImage` in DOM; fire
  `ThumbnailClicked`; assert `_flash_hint` called with text containing
  `"no longer in view"` and `key == HINT_KEY_IMAGE_NOT_IN_VIEW`.

---

## IIB-LC-6 — Visibility recompute after every mount/remove

### Problem

`IIB-UX-5`: `--visible` class is added in `add_image` but never removed when
the last thumbnail is removed individually (future remove API) or via
`clear()`. The bar remains visually present when empty, which is a latent
regression risk if a remove API is added later.

### Fix

Add `_recompute_visibility` to `InlineImageBar` and call it from `add_image`
(after mounting) and from `clear()` (already shown in IIB-LC-3):

```python
def _recompute_visibility(self) -> None:
    """Add or remove --visible based on whether any chips are mounted."""
    has_chips = bool(self._chips_by_key)
    if has_chips:
        self.add_class("--visible")
    else:
        self.remove_class("--visible")
```

`add_image` replaces the bare `self.add_class("--visible")` call with
`self._recompute_visibility()` (already shown in IIB-LC-1 fix).

### Tests (2)

- `test_inline_image_bar_visible_class_added_on_add` — add one image; assert
  `bar.has_class("--visible")`.
- `test_inline_image_bar_visible_class_removed_on_clear` — add one image then
  call `clear()`; assert `not bar.has_class("--visible")`.

---

## Behavior table

| Scenario                          | Result |
|-----------------------------------|--------|
| `add_image` new key               | mount chip; `_recompute_visibility` → `--visible` |
| `add_image` same key, same mtime  | no mount; pulse existing chip |
| `add_image` same path, new mtime  | mount new chip (different key) |
| `add_image` exceeds cap (41st)    | evict oldest; `_evicted_count` increments; oldness chip updated |
| Click thumb, target mounted       | scroll + `--highlight-pulse` (removed after 0.6 s) |
| Click thumb, target unmounted     | `_flash_hint` with `HINT_KEY_IMAGE_NOT_IN_VIEW` |
| `clear()`                         | bar empty; `--visible` removed; counter 0 |
| `add_image` when `_enabled=False` | no-op |

---

## Implementation order

1. **IIB-LC-2** — `_dedupe_key` + `_highlight_existing` + `_chips_by_key` /
   `_chip_order` dict (foundation for cap and stable indexing; addresses
   IIB-IMPL-1).
2. **IIB-LC-1** — `_MAX_THUMBNAILS` + `_evict_oldest` + `_sync_oldness_chip`
   + `_next_index` + `_OldnessChip` class; replace `add_image`.
3. **IIB-LC-6** — `_recompute_visibility`; thread it through `add_image` and
   prepare for `clear()`.
4. **IIB-LC-3** — `clear()` method + `handle_clear_tui` wiring.
5. **IIB-LC-4** — tooltip in `InlineThumbnail.on_mount`.
6. **IIB-LC-5** — `HINT_KEY_IMAGE_NOT_IN_VIEW` constant + handler replacement
   in `app.py`.

---

## Test file layout

```python
# tests/tui/test_inline_image_bar_lifecycle.py

class TestInlineImageBarLRUCap:        # 4 tests
class TestInlineImageBarDedupe:        # 3 tests
class TestInlineImageBarClear:         # 3 tests
class TestInlineThumbnailTooltip:      # 2 tests
class TestThumbClickNoMatch:           # 2 tests
class TestInlineImageBarVisibility:    # 2 tests
# Total: 16 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks.
Tests that need a mounted DOM (e.g. `add_image`, `clear`) use `run_test`
with a minimal app that mounts `InlineImageBar` directly. No full
`HermesApp` runs required.

---

## Risks

- Pruning during streaming — `_evict_oldest` calls `chip.remove()` which
  triggers `on_unmount`. Textual cancels `@work(thread=True)` workers on
  unmount, so the in-flight `_load_strips` worker will be cancelled
  automatically. No extra guard required, but verify in the LRU cap tests.
- `_dedupe_key` calls `path.resolve()` + `stat()` per add; on slow
  filesystems this can block the event loop. Move to a `@work(thread=True)`
  path if profiling shows >5 ms.
- `/clear` hook firing order — `InlineImageBar.clear()` is called inside
  `handle_clear_tui` after `op.remove_children()`. This is deterministic
  (single coroutine, sequential awaits). No ordering hazard with the
  tool-group clear (which fires via a separate lifecycle hook after
  `new_session`). Verify with `test_clear_conversation_hook_invokes_inline_image_bar_clear`.
