# Convergence — Merge ImageBar + InlineImageBar Spec (SPEC-X-CONSOLIDATE)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** X-1 (audit `AUDIT_imagebar_paste_drop_2026-05-09.md`)
**Test file:** `tests/tui/test_attachment_bar_unified.py`
**Estimated tests:** ~15

---

## Summary

`ImageBar` (input attachments, `widgets/status_bar.py`) and `InlineImageBar`
(output thumbnails, `widgets/inline_media.py`) live in different modules with
confusingly similar names and partially redundant implementations. After
SPEC-IB-* and SPEC-IIB-* land, both bars share the same dedupe key, the same
visibility resolver, and the same LRU eviction logic. Promote that shared core
into one widget class with a `direction` prop (`outgoing` vs `inbound`) and
retire the two old classes. Two migration strategies (not one shim for each):
- **ImageBar (outgoing)**: replaced by an `ImageBar(AttachmentBar)` shim in
  `widgets/__init__.py` (owns shimmer/render/update_images; status_bar.py block deleted)
- **InlineImageBar (inbound)**: migrated **in-place** in `inline_media.py` to extend
  `AttachmentBar` (stays in same module; avoids circular import with
  `InlineThumbnail.on_click()` which posts `InlineImageBar.ThumbnailClicked`)

**Chip primitives differ by direction and are preserved:**
- `outgoing` mounts `AttachmentChip` (text shimmer, `status_bar.py`)
- `inbound` mounts `InlineThumbnail` (PIL half-block, `inline_media.py`)

The shared container, visibility resolver, dedupe key, and LRU eviction are
what converge — not the chip type.

This is the **convergence** step — runs after Phase 1+2 specs are implemented.

---

## X-CON-1 — `AttachmentBar` unified widget class

### Problem

Two near-identical container widgets:

- `widgets/status_bar.py:1290 ImageBar` — input attachments; mounts `AttachmentChip`
- `widgets/inline_media.py:453 InlineImageBar` — output thumbnails; mounts `InlineThumbnail`

Both run a visibility resolver, both dedupe + LRU evict, both own the same
`_chips_by_key` / `_chip_order` / `_evicted_count` tracking structure.
Naming is the only stable distinguisher.

### Fix

```python
# widgets/inline_media.py
# Prerequisites: add Literal to typing imports in inline_media.py:15
#   from typing import TYPE_CHECKING, Any, Literal

class AttachmentBar(Widget):
    """Unified attachment bar — outgoing (ImageBar) or inbound (InlineImageBar) direction."""

    # H-FIX-1: outgoing needs auto height for chip row; inbound fixed 7 rows for thumbnails.
    DEFAULT_CSS = """
    AttachmentBar {
        width: 100%;
        display: none;
        overflow-x: scroll;
        overflow-y: hidden;
        background: $panel;
        padding: 0 1;
    }
    AttachmentBar.--visible { display: block; }
    AttachmentBar.--outgoing {
        height: auto;
        border-bottom: solid $panel-lighten-1;
    }
    AttachmentBar.--inbound {
        height: 7;
        border-top: solid $panel-lighten-1;
    }
    AttachmentBar.--compact { height: 5; }
    """

    # NOTE: status_attachment_count_hidden lives on HermesApp (app.py:387), NOT
    # on AttachmentBar. StatusBar watches app.status_attachment_count_hidden via
    # self.watch(app, ...) (status_bar.py:692). Do NOT declare it here.
    # recompute_visibility() writes self.app.status_attachment_count_hidden.

    def __init__(self, *, direction: Literal["outgoing", "inbound"], **kwargs) -> None:
        super().__init__(**kwargs)
        self._direction = direction
        self.add_class(f"--{direction}")
        # H-FIX-1: chip type differs by direction — Widget is the correct common type.
        #   outgoing → AttachmentChip; inbound → InlineThumbnail.
        self._chips_by_key: dict[tuple[str, int], Widget] = {}
        self._chip_order: list[tuple[str, int]] = []
        self._evicted_count: int = 0
        # H-FIX-5: monotonic index for chip identity (needed by InlineThumbnail).
        self._next_idx: int = 0
        # backwards-compat attribute; not used for cap or dedupe logic.
        self._paths: list[str] = []
        self._enabled: bool = True

    # --- Internal helpers ---
    def _next_index(self) -> int: ...          # monotonically increasing chip ID

    def _dedupe_key(self, path: str) -> tuple[str, int]: ...
    # Returns (str(Path(path).resolve()), int(path.stat().st_mtime)) — mirrors
    # InlineImageBar._dedupe_key exactly (inline_media.py:501-507).
    # Called by add_image() for both directions.
    # Note: outgoing's primary entry point is update_images() (called by
    # watchers.py:234), which diffs a full list and does NOT call _dedupe_key;
    # add_image() is available for both directions but not currently called for
    # outgoing by watchers — only by tests or future callers.

    def _evict_oldest(self, container: "Horizontal") -> None:
        if self._direction == "outgoing":
            return  # defensive no-op; outgoing's add_image() should never call this
        # inbound: pop oldest key, remove chip from DOM and _chips_by_key.
        # add_image() (inbound) passes the Horizontal child container here;
        # outgoing's add_image() must NOT pass a container (it mounts directly on self).
        ...

    def _recompute_visibility(self) -> None:
        # Toggles --visible class ONLY; does NOT write any reactive.
        # Both directions: has_chips = bool(self._chips_by_key)
        #   add_class("--visible") if has_chips else remove_class("--visible")
        # Migration note: current ImageBar._recompute_visibility (status_bar.py:1408-1410)
        # uses self.display = bool(...) — the merged class MUST use the --visible
        # class pattern instead (matching InlineImageBar, and consistent with DEFAULT_CSS).

    # --- Public API ---

    def add_image(self, path: str) -> None: ...
    # Both directions: dedupe via _dedupe_key; mount chip.
    # Inbound only: enforce _MAX_THUMBNAILS cap and call _evict_oldest before mounting.
    # Outgoing: no cap (user-controlled via remove_image).

    def remove_image(self, path: Path) -> None:
        if self._direction == "inbound":
            raise ValueError("remove_image is not supported for inbound direction")
        # outgoing: remove AttachmentChip whose _path == path; call _recompute_visibility.
        ...

    def clear(self) -> None:
        """Remove all chips and reset tracking state."""
        if self._direction == "inbound":
            container = self.query_one(Horizontal)
            for chip in list(container.query(InlineThumbnail)):
                chip.remove()
            for chip in list(container.query(_OldnessChip)):
                chip.remove()
        else:  # outgoing
            for chip in list(self.query(AttachmentChip)):
                chip.remove()
        self._chips_by_key.clear()
        self._chip_order.clear()
        self._evicted_count = 0
        self._paths.clear()
        # _recompute_visibility() updates the --visible CSS class only.
        # For outgoing, also call public recompute_visibility() so it reads
        # the current app.attached_images count and writes
        # app.status_attachment_count_hidden accordingly.
        # clear() for outgoing is always coordinated with clearing
        # app.attached_images (via watchers.py:254 cli._attached_images.clear()
        # or app.clear_attached_images()); by the time recompute_visibility()
        # runs, len(app.attached_images) == 0 and it correctly writes 0.
        self._recompute_visibility()
        if self._direction == "outgoing":
            self.recompute_visibility()

    def recompute_visibility(self) -> None:
        # Migrates behaviour from two sources:
        #   (a) ImageBar.recompute_visibility (status_bar.py:1317-1324) — toggles --visible
        #   (b) watchers._sync_status_attachment_chip (watchers.py:225-229) — writes app reactive
        # Both responsibilities are absorbed here for outgoing direction.
        #
        # outgoing: count = len(self.app.attached_images); h = self.app.size.height
        #   if count == 0 or h < 10:
        #     remove_class("--visible")
        #     self.app.status_attachment_count_hidden = count if count > 0 else 0
        #   else:
        #     add_class("--visible")
        #     self.app.status_attachment_count_hidden = 0
        # inbound: has_chips = bool(self._chips_by_key)
        #   add_class or remove_class "--visible" accordingly
        #   NEVER writes self.app.status_attachment_count_hidden
        #
        # _recompute_visibility() (private) updates --visible only; recompute_visibility()
        # (public) also writes the app reactive. Always call the public method when
        # the attachment count or terminal height may have changed.
        ...

    def compose(self) -> ComposeResult:
        # Inbound mounts InlineThumbnail into a Horizontal container
        # (matching existing InlineImageBar.compose — inline_media.py:488-489).
        # Outgoing mounts AttachmentChip directly on self
        # (matching existing ImageBar.update_images — status_bar.py:1402-1405);
        # compose is intentionally empty for outgoing.
        if self._direction == "inbound":
            yield Horizontal()

    @property
    def direction(self) -> str:
        return self._direction
```

**`recompute_visibility` contract (H-FIX-4):**

- `outgoing`: reads `len(self.app.attached_images)` and `self.app.size.height`.
  Hides bar if count == 0 or height < 10; shows otherwise.
  When hiding with count > 0, writes count to `self.app.status_attachment_count_hidden`
  so StatusBar can render the "📎N" chip (SPEC-IB-VISIBILITY).
  When showing, writes 0.
- `inbound`: reads `bool(self._chips_by_key)`. Shows when non-empty; hides when empty.
  Never writes `status_attachment_count_hidden`.

**`_evict_oldest` direction-gating (M-FIX-1):**
Only meaningful for `inbound` (cap = `_MAX_THUMBNAILS` = 40). For `outgoing`,
the cap is controlled by user action (remove chips); `_evict_oldest` must be a
no-op if called with `direction == "outgoing"` (guard with early return).

**`clear()` for both directions (M-FIX-2):**
- Both directions: remove all chip children, clear `_chips_by_key`, `_chip_order`,
  `_evicted_count`, `_paths`, call `_recompute_visibility()`.
- `outgoing` additionally: calls `recompute_visibility()` (which clears
  `status_attachment_count_hidden`).
- Template: mirror `InlineImageBar.clear()` at `inline_media.py:582–593`.

Shared methods (post-merge): `add_image`, `clear`, `recompute_visibility`,
`_dedupe_key`, `_evict_oldest`, `_next_index`. Direction-specific behaviour
gated by `if self._direction == "outgoing"`:

| Behaviour                | outgoing | inbound |
|--------------------------|----------|---------|
| Chip type mounted        | `AttachmentChip` | `InlineThumbnail` |
| Children container       | direct on `self` | `Horizontal` child |
| LRU cap                  | (none; ≤8 by user action) | 40 (`_MAX_THUMBNAILS`) |
| `_evict_oldest`          | no-op guard | active |
| Dedupe                   | yes | yes |
| Click chip body          | toast file size | post `InlineImageBar.ThumbnailClicked` → scroll-to-image |
| Click ✕                  | remove from `app.attached_images` | n/a (no ✕ on `InlineThumbnail`) |
| Keyboard delete          | remove | n/a |
| `recompute_visibility`   | reads `app.attached_images` + `app.size.height`; writes `status_attachment_count_hidden` | reads `_chips_by_key`; always-visible when non-empty |
| `clear()` wired to       | user explicit clear action | `clear_conversation` hook |
| `ThumbnailClicked` class | n/a | Stays defined on `InlineImageBar` in `inline_media.py` (in-place migration, NO shim in `widgets/__init__.py` for InlineImageBar). Textual derives handler names from `Message.__qualname__`; InlineImageBar.ThumbnailClicked → handler `on_inline_image_bar_thumbnail_clicked` (app.py:~1458). `InlineThumbnail.on_click()` already posts `InlineImageBar.ThumbnailClicked(...)` in the same module — no change needed. |

### Tests (5)

- `test_attachment_bar_outgoing_mounts_attachment_chips_with_x_button`
- `test_attachment_bar_inbound_mounts_inline_thumbnails_without_x_button`
- `test_attachment_bar_direction_class_applied`
- `test_attachment_bar_outgoing_remove_drops_from_attached_images`
- `test_attachment_bar_inbound_thumbnail_click_posts_thumbnail_clicked`
- `test_attachment_bar_recompute_visibility_writes_hidden_count_when_bar_hidden`
- `test_attachment_bar_recompute_visibility_clears_hidden_count_when_showing`
- `test_image_bar_update_images_calls_both_recompute_methods`

---

## X-CON-2 — Compose-site rewire

### Problem

`app.compose` mounts `InlineImageBar(id="inline-image-bar")` and
`ImageBar(id="image-bar")` separately with the old class names.

### Fix

After X-CON-3 shims land, compose can keep yielding the shim subclasses so
all `query_one(ImageBar)` / `query_one(InlineImageBar)` call sites continue to
work via `isinstance` — **no caller updates needed**:

```python
# app.py compose (shim subclasses route direction internally; ids unchanged)
yield ImageBar(id="image-bar")           # shim → AttachmentBar(direction="outgoing")
yield InlineImageBar(id="inline-image-bar")  # shim → AttachmentBar(direction="inbound")
```

This preserves `query_one(ImageBar)` (watchers.py:97, 232) and
`query_one(InlineImageBar)` (app.py:1454) without modification (H-FIX-2).

**Do NOT change compose to yield `AttachmentBar(direction=...)` directly.**
Doing so would break all `query_one(ImageBar)` call sites (no `ImageBar`
instance in DOM → `NoMatches`). The shim subclasses must be the mounted types.

**Unchanged call sites (no edit required):**
- `hermes_cli/tui/services/watchers.py:97` — `query_one(ImageBar).recompute_visibility()`
- `hermes_cli/tui/services/watchers.py:232` — `query_one(ImageBar).update_images(value)`
- `hermes_cli/tui/app.py:1454` — `query_one(InlineImageBar).add_image(event.path)`

### Tests (3)

- `test_app_composes_two_attachment_bars_with_distinct_directions`
- `test_watcher_targets_outgoing_for_attached_images`
- `test_image_mounted_routes_to_inbound_bar`

---

## X-CON-3 — Backwards-compat: outgoing shim + inbound in-place migration

### Problem

`ImageBar` and `InlineImageBar` are referenced by name across code and tests.
**Two distinct strategies apply:**

- **ImageBar (outgoing)**: Lives in `status_bar.py`; must move to a shim subclass in
  `widgets/__init__.py`. The shim owns outgoing-specific logic (`update_images`,
  `render`, shimmer helpers).
- **InlineImageBar (inbound)**: Lives in `inline_media.py` and posts
  `InlineImageBar.ThumbnailClicked` from `InlineThumbnail.on_click()` in the
  same module. **Moving InlineImageBar to a shim in a different module creates a
  circular import** (`widgets/__init__.py` imports `InlineThumbnail` from
  `inline_media.py`; if `InlineThumbnail` tries to import `InlineImageBar` from
  `widgets/__init__.py`, the module is partially initialised). Therefore,
  InlineImageBar stays in `inline_media.py` and is migrated **in-place** to
  extend `AttachmentBar` rather than `Widget`.

### Fix

**Part A — `ImageBar` shim (outgoing) in `widgets/__init__.py`:**

```python
from hermes_cli.tui.widgets.inline_media import AttachmentBar as _AB

# Backwards-compat alias — deprecated, may be removed in a future version.
class ImageBar(_AB):
    """Shim for outgoing (input attachments) direction.

    Owns outgoing-specific behaviour NOT ported to AttachmentBar:
    - update_images() diff-mount (primary entry point for watchers.py:234)
    - render() shimmer animation
    - _shimmer_once(), _shimmer_stop() helpers
    """

    def __init__(self, **kwargs):
        super().__init__(direction="outgoing", **kwargs)

    # Port verbatim from status_bar.ImageBar (status_bar.py:1340-1411).
    # update_images() must call BOTH methods at the end (dual-call pattern):
    #   self._recompute_visibility()   # toggles --visible CSS class only
    #   self.recompute_visibility()    # also writes app.status_attachment_count_hidden
    def update_images(self, images: list) -> None: ...
    def render(self) -> "RenderResult": ...
    def _shimmer_once(self, base_text: "Text", fps: int = 15, period: int = 15) -> None: ...
    def _shimmer_stop(self) -> None: ...
```

**Part B — `InlineImageBar` in-place migration (inbound) in `inline_media.py`:**

Migrate the existing `InlineImageBar` class declaration to extend `AttachmentBar`
instead of `Widget`. Keep the class definition in `inline_media.py` so
`InlineThumbnail.on_click()` can still reference `InlineImageBar.ThumbnailClicked`
in the same module without a circular import.

```python
# inline_media.py — change class head and remove attrs/methods now on AttachmentBar
class InlineImageBar(AttachmentBar):
    """Attachment bar for agent-output thumbnails (inbound direction).

    ThumbnailClicked is defined here (not on AttachmentBar) so its __qualname__
    remains InlineImageBar.ThumbnailClicked. Textual resolves handler names from
    __qualname__, so the handler app.on_inline_image_bar_thumbnail_clicked (app.py:~1458)
    stays valid. Moving this class to another module would break the handler.
    """

    class ThumbnailClicked(Message):
        """Bubble posted by InlineThumbnail.on_click (inline_media.py:450).

        WARNING: Do NOT move to AttachmentBar or any other module.
        __qualname__ must be InlineImageBar.ThumbnailClicked so Textual routes
        to handler on_inline_image_bar_thumbnail_clicked (app.py:~1458).
        Moving this class silently changes the expected handler name.
        """
        def __init__(self, path: str, index: int) -> None:
            super().__init__()
            self.path = path
            self.index = index

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(direction="inbound", **kwargs)
    # KEEP on InlineImageBar (not yet on AttachmentBar or direction-agnostic):
    #   ThumbnailClicked (inner Message class — must stay here for __qualname__)
    #   __init__ (sets direction="inbound")
    #   _highlight_existing() (inbound-only pulse animation on dedupe hit)
    #   _sync_oldness_chip() (inbound-only "+M earlier images" chip management)
    #
    # REMOVE (now inherited from AttachmentBar base class):
    #   compose(), add_image(), clear(), _recompute_visibility(), _dedupe_key(),
    #   _evict_oldest(), _next_index(), and __init__ fields:
    #   _next_idx, _chip_order, _chips_by_key, _evicted_count, _paths, _enabled
```

`widgets/__init__.py` re-exports `InlineImageBar` from `inline_media` (no shim
class needed):
```python
from .inline_media import InlineImageBar  # still same class, no alias needed
```

`query_one(ImageBar)` works because the shim is an `AttachmentBar` subclass and
`app.compose` yields `ImageBar(id="image-bar")` (the shim instance).
`query_one(InlineImageBar)` works because `InlineImageBar` is still defined in
`inline_media.py` (migrated in-place) and `app.compose` yields
`InlineImageBar(id="inline-image-bar")`.

### Tests (2)

- `test_image_bar_alias_yields_outgoing_attachment_bar`
- `test_inline_image_bar_is_attachment_bar_subclass_with_inbound_direction`

---

## X-CON-4 — Delete `widgets/status_bar.py:ImageBar` block

### Fix

Delete the `ImageBar` class block from `widgets/status_bar.py` (l.1290–1411),
**after** porting its outgoing-specific methods (`update_images`, `render`,
`_shimmer_once`, `_shimmer_stop`) to the `ImageBar` shim in `widgets/__init__.py`
(see X-CON-3 Part A), and after the base class methods (`recompute_visibility`,
`_recompute_visibility`, `clear`, `add_image`, `remove_image`) are on
`AttachmentBar` (X-CON-1). Do not delete the status_bar block until both
migrations are in place and targeted tests pass.

**Note:** `InlineImageBar` is NOT deleted from `inline_media.py` — it is
migrated in-place to extend `AttachmentBar` (X-CON-3 Part B) and stays in
that module to avoid circular imports.

Verify the range with `grep -n "^class " widgets/status_bar.py` before deleting
— stop at the first class boundary after line 1290.

`widgets/__init__.py` re-export changes from:
```python
from .status_bar import ImageBar
```
to the `ImageBar` shim class defined in X-CON-3 Part A (no explicit import from
status_bar). `InlineImageBar` export changes from:
```python
from .inline_media import InlineImageBar  # direct re-export, no shim needed
```
(this may already be present if widgets/__init__.py already exports InlineImageBar;
verify and keep as-is).

### Tests (2)

- `test_image_bar_no_longer_in_status_bar_module`
- `test_image_bar_importable_from_widgets_namespace`

---

## Implementation order

1. **X-CON-1** — `AttachmentBar` class in `widgets/inline_media.py` with all
   shared methods; add `Literal` to imports.
2. **X-CON-3 Part B** — Migrate `InlineImageBar` in-place in `inline_media.py`
   to extend `AttachmentBar`. Run targeted tests.
3. **X-CON-3 Part A** — `ImageBar` shim with `update_images`/`render`/shimmer
   in `widgets/__init__.py`; update `from .status_bar import ImageBar` re-export.
4. **X-CON-2** — Confirm `app.compose` still yields `ImageBar`/`InlineImageBar`;
   confirm `query_one(ImageBar)` / `query_one(InlineImageBar)` still resolve.
5. **X-CON-4** — Delete legacy `ImageBar` block from `status_bar.py`.
   Remove `watchers._sync_status_attachment_chip` and its two call sites.

---

## Test file layout

```python
class TestAttachmentBarDirections:    # 8 tests — direction class, chip type, x-button, remove, click, hidden-count write/clear, dual-call
class TestComposeWiring:              # 3 tests — two bars in DOM, watcher targeting, image_mounted routing
class TestBackwardsCompatAliases:     # 2 tests — shim subclasses set correct direction
class TestModuleStructure:            # 2 tests — ImageBar absent from status_bar, importable from widgets namespace
# Total: 15 tests
```

---

## Risks

- Test sweep across ~30 existing tests — every assertion that does
  `isinstance(w, ImageBar)` continues to pass via subclass shim; every
  assertion on `widgets.status_bar.ImageBar` import path needs path update.
- Memory entries reference `ImageBar` and `InlineImageBar` by name; the
  shim alias keeps these references valid. Audit and update relevant
  `project_*.md` files as part of this spec's skill-hygiene step.
- Skin tokens introduced in SPEC-X-DESIGN-TOKENS are depended on by
  `AttachmentBar` DEFAULT_CSS; coordinate landing order.
- Grep check before merging — confirm no other callers reference these classes
  outside of the identified sites:
  `grep -rn "ImageBar\|InlineImageBar" hermes_cli/tui/ --include="*.py" | grep -v "__pycache__"`
  Expected hits: `app.py:83-84`, `watchers.py:86,97,232`, `widgets/__init__.py` shims,
  `widgets/status_bar.py` (deleted in X-CON-4). Any unexpected hit must be
  updated before merge.
- CSS type-name note: Textual CSS selectors `ImageBar { ... }` in existing test
  CSS strings will stop matching after X-CON-4 deletes the class. Before merge,
  run: `grep -rn '"ImageBar\|InlineImageBar' tests/tui/ --include="*.py"` and
  replace any literal CSS type selectors with `"AttachmentBar"` or `.--outgoing`
  / `.--inbound` as appropriate.
- `ThumbnailClicked` message class must NOT be moved to `AttachmentBar` or to
  any shim in `widgets/__init__.py`. It stays on `InlineImageBar` in
  `inline_media.py` (in-place migration). Textual derives handler names from
  `Message.__qualname__`; moving `ThumbnailClicked` would change the expected
  handler from `on_inline_image_bar_thumbnail_clicked` (app.py:~1458) to
  `on_attachment_bar_thumbnail_clicked`. `InlineThumbnail.on_click`
  (inline_media.py:450) posts `InlineImageBar.ThumbnailClicked(...)` in the same
  module — no change needed there either.
- `watchers._sync_status_attachment_chip` cleanup: After `AttachmentBar.recompute_visibility()`
  absorbs the write to `app.status_attachment_count_hidden`, the call at
  `watchers.py:106` (inside `on_size`) and `watchers.py:237` (inside
  `on_attached_images`) become redundant but harmless (idempotent writes).
  Remove both call sites and delete `_sync_status_attachment_chip()` in the same
  PR as X-CON-1 to avoid the double-write. This is part of the X-CON-1 migration,
  not a separate cleanup step.
