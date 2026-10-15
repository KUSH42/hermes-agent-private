# Browse Minimap — Render Correctness Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** MMP-H1, MMP-H2, MMP-H5, MMP-M1, MMP-M2, MMP-M3, MMP-L2, MMP-L3, MMP-L4, MMP-L6, MMP-L7
**Test file:** `tests/tui/test_browse_minimap_render.py` (new) + extensions to `tests/tui/test_browse_minimap.py`
**Estimated tests:** ~22

---

## Summary

The `BrowseMinimap` widget (`hermes_cli/tui/browse_minimap.py`) has a divergent local glyph map, never refreshes when the cursor moves, loses the cursor highlight under band collision, hot-reads CSS variables per row, and silently swallows unmounted-widget errors. This spec consolidates the render loop onto the canonical `_BROWSE_TYPE_GLYPH` map, wires explicit refresh hooks, makes the cursor anchor win band collisions, hoists hot-path lookups out of the per-row loop, and tightens exception handling per project rules.

Out of scope: viewport-rect overlay, dock semantics (see SPEC-MMP-VIEWPORT), mount/toggle race (see SPEC-MMP-LIFECYCLE).

---

## MMP-H1 — Single source of truth for anchor glyphs

### Problem

Two glyph maps:

- `hermes_cli/tui/browse_minimap.py:19-24` — `_TYPE_GLYPH` (4 entries, no `subagent_root`).
- `hermes_cli/tui/_browse_types.py:24-30` — `_BROWSE_TYPE_GLYPH` (5 entries incl. `subagent_root: "🤖"`).

Consequences:
1. `BrowseAnchorType.SUBAGENT_ROOT` anchors emitted by `rebuild_browse_anchors` (`browse.py:199-204`) and targeted by `J/K` (`browse.py:421-425`) render as the fallback `·` in the minimap.
2. `code_block` glyph differs (`‹` vs `‹›`) — same anchor, two appearances.

### Fix

Delete `_TYPE_GLYPH` from `browse_minimap.py`. Import the canonical map and a single-cell variant from `_browse_types.py`.

In `_browse_types.py`, alongside `_BROWSE_TYPE_GLYPH`, add:

```python
# Single-cell variants for the 1-column minimap. Width-2 glyphs collapsed to
# their lead char; emoji collapsed to a single-cell BMP fallback.
_BROWSE_TYPE_GLYPH_NARROW: dict[str, str] = {
    "turn_start":    "▸",
    "code_block":    "‹",
    "tool_block":    "▣",
    "media":         "▶",
    "subagent_root": "◆",   # narrow stand-in for 🤖
}
```

In `browse_minimap.py`:

```python
from hermes_cli.tui._browse_types import _BROWSE_TYPE_GLYPH_NARROW

# in render_line:
glyph = _BROWSE_TYPE_GLYPH_NARROW.get(
    getattr(anchor.anchor_type, "value", ""),
    "·",  # · fallback
)
```

### Behavior table

| anchor_type      | Status-bar glyph (`_BROWSE_TYPE_GLYPH`) | Minimap glyph (`_NARROW`) |
|------------------|------------------------------------------|---------------------------|
| `turn_start`     | `▸`                                      | `▸`                       |
| `code_block`     | `‹›`                                     | `‹`                       |
| `tool_block`     | `▣`                                      | `▣`                       |
| `media`          | `▶`                                      | `▶`                       |
| `subagent_root`  | `🤖`                                     | `◆`                       |
| (unknown)        | `""` (no prefix)                         | `·`                       |

### Tests

- `test_minimap_glyph_subagent_root` — anchor with `SUBAGENT_ROOT` renders `◆`, not `·`.
- `test_minimap_glyph_all_types` — parametrize over all 5 anchor types; each maps to the `_NARROW` value.
- `test_status_bar_glyph_unchanged` — `_BROWSE_TYPE_GLYPH` still returns `‹›` / `🤖` for status bar (no regression).
- `test_minimap_glyph_unknown_type` — unknown enum value falls back to `·`.

---

## MMP-H2 — Refresh on cursor / anchor change

### Problem

`focus_anchor` (`browse.py:265-289`), `on_browse_index` (`browse.py:93-95`), and `rebuild_browse_anchors` (`browse.py:116-233`) update `_browse_cursor` / `_browse_anchors` but never call `BrowseMinimap.refresh()`. The reverse-style cursor row only updates when Textual happens to repaint the widget for an unrelated reason. After every `j`/`k` jump, the minimap shows a stale cursor.

### Fix

Add a helper in `BrowseService`:

```python
def _refresh_minimap(self) -> None:
    """Refresh the minimap if mounted. No-op otherwise."""
    from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
    try:
        self.app.query_one(_BM).refresh()
    except NoMatches:
        pass  # minimap not mounted; nothing to refresh
```

Call it from:
- `focus_anchor` — tail, after `update_browse_status`
- `on_browse_index` — after `apply_browse_focus`
- `rebuild_browse_anchors` — tail, after pip apply
- `on_browse_mode(False)` — to clear stale state when browse exits while the minimap remains mounted (the minimap is toggled independently via `\`; it does not auto-unmount on browse exit)

### Tests

- `test_minimap_refresh_on_focus_anchor` — mount minimap, jump cursor to anchor 1, assert reverse-style row matches anchor 1's band (not anchor 0's).
- `test_minimap_refresh_on_rebuild` — mount minimap, append a new anchor + `rebuild_browse_anchors()`, assert the new glyph appears without manual `refresh()`.
- `test_refresh_minimap_no_match_safe` — call `_refresh_minimap()` with no minimap mounted; no exception.

---

## MMP-H5 — Cursor anchor wins band collisions

### Problem

For long content `band = virtual_h // vh` is large; multiple anchors share a band. `render_line` (`browse_minimap.py:66-83`) returns on the first DOM-order anchor in band. If the cursor anchor isn't first, the user's selection is invisible on the map.

### Fix

Two-pass scan:

```python
# Pass 1: collect all anchors whose wy falls in this row's band.
in_band: list[tuple[int, "BrowseAnchor"]] = []
for i, anchor in enumerate(anchors):
    try:
        wy = anchor.widget.virtual_region.y
    except (AttributeError, NoMatches):
        _log.debug("BrowseMinimap.render_line: virtual_region lookup failed", exc_info=True)
        continue
    if content_y <= wy < content_y + band:
        in_band.append((i, anchor))

if not in_band:
    return Strip([Segment(" ")])

# Pass 2: prefer the cursor anchor; otherwise first in DOM order.
chosen = next(((i, a) for i, a in in_band if i == cursor), in_band[0])
i, anchor = chosen
```

### Tests

- `test_minimap_band_collision_cursor_first` — two anchors share a band, cursor on the second; reverse style appears.
- `test_minimap_band_collision_cursor_outside` — two anchors share a band, cursor on a third anchor in a different band; first DOM-order anchor wins (existing behavior preserved when cursor is elsewhere).
- `test_minimap_band_collision_no_cursor_match` — collision band, cursor index is -1 / out of range; first DOM-order anchor still wins.

---

## MMP-M1 — Cache CSS accent per render pass

### Problem

`browse_minimap.py:78-81` calls `app.get_css_variables()` inside the per-row loop. With 24 viewport rows and one anchor per band, that's 24 calls per repaint; each merges `ThemeManager.css_variables` and is wrapped in `measure(budget_ms=5.0)` (`app.py:2731-2741`).

### Fix

Move the lookup to a cached property invalidated on skin change. Subscribe via `register_skin_callback` (existing pattern, used by `StartupBannerWidget` per memory entry):

```python
class BrowseMinimap(Widget):
    DEFAULT_CSS = """..."""

    def __init__(self) -> None:
        super().__init__()
        self._accent_cached: str = "#7aa2f7"  # bundled default accent
        self._accent_dirty: bool = True
        self._full_miss_warned: bool = False  # set by MMP-M3 full-miss warn latch

    def on_mount(self) -> None:
        try:
            self.app.register_skin_callback(self._on_skin_changed)
        except AttributeError:
            _log.debug("BrowseMinimap: app has no register_skin_callback", exc_info=True)
        self._refresh_accent()

    def _on_skin_changed(self, *_args, **_kwargs) -> None:
        self._accent_dirty = True
        self.refresh()

    def _refresh_accent(self) -> None:
        try:
            self._accent_cached = self.app.get_css_variables().get("accent", "#7aa2f7")
        except Exception:
            _log.debug("BrowseMinimap: accent lookup failed", exc_info=True)
        self._accent_dirty = False

    def render_line(self, y: int) -> Strip:
        if self._accent_dirty:
            self._refresh_accent()
        # ... use self._accent_cached
```

This also closes **MMP-L2** (cyan hardcoded fallback → bundled default `#7aa2f7`).

### Tests

- `test_minimap_accent_cached_once_per_repaint` — patch `app.get_css_variables` to a counting Mock, call `render_line` for 24 rows, assert call count ≤ 1.
- `test_minimap_accent_invalidates_on_skin_change` — call `_on_skin_changed`, assert next render re-reads css vars.
- `test_minimap_accent_default_on_lookup_failure` — make `get_css_variables` raise; cached accent stays at `#7aa2f7`.

---

## MMP-M2 — Hoist `OutputPanel` import out of `render_line`

### Problem

`browse_minimap.py:53` imports `OutputPanel` inside `render_line`. Python caches imports, but the resolution still runs every paint.

### Fix

Hoist to module top. Existing import cycle (if any — `widgets/output_panel.py` imports nothing from `browse_minimap`) does not exist; verified by file scan.

```python
# top of browse_minimap.py
from hermes_cli.tui.widgets import OutputPanel
```

### Tests

- `test_minimap_module_import_no_cycle` — `import hermes_cli.tui.browse_minimap` from a fresh subprocess; no `ImportError`. (Defensive: cycles are usually caught by CI.)

---

## MMP-M3 — Narrow virtual_region exception, warn on full miss

### Problem

`browse_minimap.py:67-71` swallows bare `Exception` on `anchor.widget.virtual_region`. After a fast scroll/rebuild every anchor may be unmounted; user sees a blank minimap with no signal that the rebuild path is broken. Bare `Exception` also masks unrelated bugs.

### Fix

Narrow the catch and log a single WARNING when 100% of anchors fail to resolve in a render pass:

```python
fail_count = 0
for i, anchor in enumerate(anchors):
    try:
        wy = anchor.widget.virtual_region.y
    except (AttributeError, NoMatches) as exc:
        fail_count += 1
        _log.debug(
            "BrowseMinimap: virtual_region lookup failed for anchor %d (%s)",
            i, type(exc).__name__,
        )
        continue
    # ...

if anchors and fail_count == len(anchors) and not self._full_miss_warned:
    _log.warning(
        "BrowseMinimap: all %d anchors failed virtual_region lookup; rebuild_browse_anchors may be broken",
        len(anchors),
    )
    self._full_miss_warned = True
elif fail_count < len(anchors):
    self._full_miss_warned = False  # reset on partial success
```

### Tests

- `test_minimap_partial_unmounted_anchors_render` — 3 anchors, 1 unmounted; remaining 2 render correctly.
- `test_minimap_full_miss_logs_warning_once` — all anchors raise on `virtual_region`; assert WARNING logged exactly once across multiple `render_line` calls.
- `test_minimap_full_miss_resets_after_recovery` — full miss, then partial success; warning latch resets.

---

## MMP-L3 — Last viewport row covers tail of virtual_h

### Problem

`band = max(1, virtual_h // vh)`; for `y = vh - 1`, `content_y + band` can be `< virtual_h` when `virtual_h % vh != 0`. Anchor at the very last virtual row never matches.

### Fix

For the last viewport row, extend the upper bound to `virtual_h`:

```python
content_y = int(y / vh * virtual_h)
band = max(1, virtual_h // vh)
upper = virtual_h if y == vh - 1 else content_y + band
# match: content_y <= wy < upper
```

### Tests

- `test_minimap_last_row_covers_tail` — `virtual_h=25, vh=24`, anchor at `wy=24`; renders on row 23.
- `test_minimap_aliasing_no_double_count` — same setup, anchor at `wy=23`; renders on row 22 only (not also row 23).

---

## MMP-L4 — Audit & narrow bare-`Exception` swallows in `services/browse.py`

### Problem

Three sites **violate** the project exception rule (no comment, no log, no re-raise):

- `:207-208` — `except Exception: pass` wrapping the SubAgentPanel/CollapseState block.
- `:348-349` — `except Exception: pip_cls = "--anchor-pip-tool"` in the `has_class("--diff-header")` check.
- `:435-436` — `except Exception: return` in `focus_tool_panel`'s `app.query(_TP)` call.

Eight additional sites comply (have justifying comments) but use the overly broad `except Exception` where a narrower type is the only realistic failure mode:

- `:154-156` — `child_count` best-effort (`except Exception` → `AttributeError`).
- `:196-198` — `hdr_text` string conversion (`except Exception` → `(AttributeError, TypeError)`).
- `:309-311`, `:315-317`, `:335-337`, `:356-358`, `:366-368`, `:374-376` — pip mutation on potentially-unmounted widgets (`except Exception` → `(AttributeError, NoMatches)`).

### Fix

**Violation sites (must add log or comment):**

- `:207-208` (SubAgentPanel block): narrow to `(ImportError, AttributeError)`, add comment `# SubAgentPanel not available in this build or widget unmounted; skip anchor safely`.
- `:348-349` (pip class fallback): narrow to `AttributeError`, add comment `# has_class() unavailable on unmounted widget; fall back to tool pip`.
- `:435-436` (`focus_tool_panel`): narrow to `AttributeError` (the only realistic failure is `w.is_attached` on a partially-removed widget — `app.query()` itself never raises on a type query). Add `_log.debug("focus_tool_panel: is_attached check failed", exc_info=True)` before `return`.

**Narrowing-only sites (comments already present):**

- `:154-156` (child_count): narrow to `AttributeError`; keep existing comment.
- `:196-198` (str conversion): narrow to `(AttributeError, TypeError)`; keep existing comment.
- pip mutation sites (309/315/335/356/366/374): narrow to `(AttributeError, NoMatches)`; keep existing comments.

### Tests

Lint test only:

- `test_browse_service_no_bare_exception` — assert `services/browse.py` contains zero occurrences of `except Exception:` (bare class). After this fix all handlers will be narrowed to specific types. (Pattern matches the IL-* invariant test family in `tests/tui/test_invariants.py`.)

---

## MMP-L6 — Rename misleading test

### Problem

`tests/tui/test_browse_minimap.py:179-203` is named `test_minimap_handles_zero_height_output` but doesn't induce zero height; the `if virtual_h == 0` branch (`browse_minimap.py:60`) is never taken.

### Fix

Rename and split:

- `test_minimap_does_not_raise_on_default_state` — current behavior preserved.
- `test_minimap_zero_virtual_height_returns_blank` — new; monkey-patch `output.virtual_size` to `Size(0, 0)`; assert `Strip` contains a single space segment.

### Tests

- (rename) `test_minimap_does_not_raise_on_default_state`
- (new) `test_minimap_zero_virtual_height_returns_blank`

---

## MMP-L7 — Tighten `BrowseAnchor.widget` type

### Problem

`_browse_types.py:48` — `widget: object` "to avoid forward-ref issues." `virtual_region` and `is_mounted` accesses elsewhere are unchecked.

### Fix

```python
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from textual.widget import Widget

@dataclasses.dataclass
class BrowseAnchor:
    anchor_type: BrowseAnchorType
    widget: "Widget"
    label: str
    turn_id: int
```

### Tests

No runtime test. Type-only change. `mypy` / `pyright` clean is sufficient.

---

## Implementation order

1. **MMP-L7** first — type-only, unblocks IDE feedback during the rest of the work.
2. **MMP-H1** — glyph map consolidation; trivial; unlocks subagent visibility.
3. **MMP-H5** + **MMP-L3** — render-loop correctness; share the same `render_line` rewrite.
4. **MMP-M1** + **MMP-L2** — accent caching + default; touches `__init__`/`on_mount`.
5. **MMP-M2** — hoist import; trivial.
6. **MMP-M3** — exception narrowing + full-miss warn; same `render_line`.
7. **MMP-H2** — `_refresh_minimap` helper + 4 callsites; ordered last because cursor tests rely on the band-collision fix from H5 to be deterministic.
8. **MMP-L4** — fix 3 violation sites (207/348/435) and narrow 8 compliant-but-broad sites in `services/browse.py`.
9. **MMP-L6** — test rename + zero-height test.

---

## Test file layout

```python
# tests/tui/test_browse_minimap_render.py  (new)

class TestGlyphMapConsolidation:    # MMP-H1 — 4 tests
class TestRefreshHooks:              # MMP-H2 — 3 tests
class TestBandCollision:             # MMP-H5 — 3 tests
class TestAccentCache:               # MMP-M1/L2 — 3 tests
class TestImportHoist:               # MMP-M2 — 1 test
class TestVirtualRegionFailures:     # MMP-M3 — 3 tests
class TestLastRowCoverage:           # MMP-L3 — 2 tests
class TestExceptionNarrowing:        # MMP-L4 — 1 lint test
class TestZeroHeightCoverage:        # MMP-L6 — 2 tests (1 rename + 1 new)
# Total: 22 tests
```

Existing `tests/tui/test_browse_minimap.py` retains its 7 tests (with the L6 rename in place).
