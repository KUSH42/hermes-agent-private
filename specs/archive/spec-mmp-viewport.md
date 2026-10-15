# Browse Minimap — Viewport Pinning & Indicator Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** MMP-H3, MMP-H4, MMP-L1
**Test file:** `tests/tui/test_browse_minimap_viewport.py` (new)
**Estimated tests:** ~13–16 (13 if Phase B skipped, 16 if Phase B executes)

---

## Summary

`BrowseMinimap` claims its `dock: right` keeps it pinned to the viewport edge of `OutputPanel` ("they do not scroll with content", `browse_minimap.py:24-28`), but `OutputPanel` is a `ScrollableContainer` (`widgets/output_panel.py:41`) and Textual's dock semantics on scrollable parents are version-sensitive. This spec (1) verifies behavior with an explicit test, (2) repositions the minimap to a viewport-pinned layer if the verification fails, and (3) adds a viewport-rectangle indicator so the user can see where their visible window sits inside the document overview.

This is the **risky** spec of the three — it changes mount topology if the verification step rejects the current layout. Phased rollout: phase A is verification + indicator (no topology change); phase B is structural relocation (only if A reveals drift).

Out of scope: render-loop correctness (SPEC-MMP-RENDER), toggle/state lifecycle (SPEC-MMP-LIFECYCLE).

---

## MMP-H3 — Verify viewport pinning, relocate if needed

### Problem

`browse_minimap.py:24-28` class docstring asserts: "Textual pins docked widgets to the viewport edge — they do not scroll with content." This is true for direct children of `Screen`, but `BrowseMinimap` is a child of `OutputPanel` (a `ScrollableContainer`). In Textual, `dock` inside a scrollable parent positions the widget within the parent's content area; whether that scrolls is implementation-dependent across 8.x point releases.

If the dock'd minimap *does* scroll with content, the position-to-viewport-row mapping in `render_line` (which assumes `y` is a viewport row) is wrong: the minimap will drift offscreen and the cursor band will be miscomputed.

### Fix — Phase A: verification test

Before any code change, write a test that scrolls `OutputPanel` and asserts the minimap's screen-space `region` is unchanged. Use the production mount path (`_mount_minimap`) so the test covers the real topology, not a hand-crafted mount.

```python
async def test_minimap_is_viewport_pinned():
    # _browse_minimap_default=True means auto-mount fires when browse_mode turns on
    app = _make_app(_browse_markers_enabled=True, _browse_minimap_default=True)
    async with app.run_test(size=(80, 24)) as pilot:
        from hermes_cli.tui.widgets import OutputPanel
        from hermes_cli.tui.browse_minimap import BrowseMinimap
        output = app.query_one(OutputPanel)
        # Pad output with enough content to make scroll possible
        for _ in range(200):
            output.write("filler line\n")
        await pilot.pause()
        # Activate browse mode — on_browse_mode(True) triggers _mount_minimap via call_after_refresh
        app.browse_mode = True
        await pilot.pause()
        await pilot.pause()  # second pause lets call_after_refresh complete
        mm = app.query_one(BrowseMinimap)  # now mounted via production _mount_minimap
        region_before = mm.region
        output.scroll_to(y=output.virtual_size.height - output.size.height, animate=False)
        await pilot.pause()
        region_after = mm.region
        # Screen-space region must be identical: same y, same height.
        assert region_before == region_after, (
            f"BrowseMinimap drifted on scroll: {region_before} → {region_after}. "
            "Dock semantics no longer pin viewport-style; relocate the widget."
        )
```

### Fix — Phase B: structural relocation (conditional)

If Phase A's test fails, change the mount target from `OutputPanel` to its parent `PaneContainer#pane-center`, which *is* viewport-pinned:

1. `OutputPanel`'s direct parent is `PaneContainer#pane-center` (a non-scrolling container; see `hermes.tcss:1180` and `app.py:932` where `pane_center.set_content(self._output_panel)` wires the layout). Update `BrowseService._mount_minimap` (introduced in SPEC-MMP-LIFECYCLE M6) to mount on the parent rather than on `OutputPanel`:
   ```python
   output = app.query_one(OutputPanel)
   parent = output.parent  # PaneContainer#pane-center
   await parent.mount(_BM())
   ```
2. Remove `dock: right` from `BrowseMinimap.DEFAULT_CSS` (it was docking within the scrollable parent; now the widget is a sibling and sized by the parent's layout). Replace with explicit sizing in `hermes.tcss`:
   ```css
   /* hermes_cli/tui/hermes.tcss — append under HermesApp.layout-v2 block */
   HermesApp.layout-v2 PaneContainer#pane-center BrowseMinimap {
       width: 1;
       height: 100%;
   }
   ```
3. Update `render_line`'s virtual-size computation: `OutputPanel.virtual_size` lookup still happens via `app.query_one(OutputPanel)` (already the case — no change needed).
4. Update the docstring at `browse_minimap.py:24-28` to reflect the actual topology (closes **MMP-L1**).

### Behavior table

| Phase A result    | Action                                                                           |
|-------------------|----------------------------------------------------------------------------------|
| test passes       | Update docstring (L1) to state Textual 8.x dock-in-ScrollableContainer behavior. Phase B is skipped. |
| test fails        | Execute Phase B relocation. Update docstring to describe new topology.           |

### Tests (Phase A)

- `test_minimap_is_viewport_pinned` — as above; gates Phase B.
- `test_minimap_render_line_is_document_absolute` — anchor at `wy=0`; scroll output to mid-document; render row 0 still highlights `wy=0`'s glyph (minimap is a full-document overview, not viewport-relative — confirms intended overview semantics are independent of scroll drift).

### Tests (Phase B, only if relocated)

- `test_minimap_mounts_as_output_sibling` — after `_mount_minimap`, `mm.parent is output.parent` (i.e., `PaneContainer#pane-center`), not `output` itself.
- `test_minimap_screen_region_stable_under_scroll` — same scroll scenario as Phase A, now passes post-relocation.
- `test_minimap_unmounts_from_sibling_layer` — toggle off; minimap removed from `PaneContainer#pane-center`, not from `output`.

---

## MMP-H4 — Viewport rectangle indicator (config-gated)

### Problem

The minimap renders the **whole document** scaled (`content_y = int(y / vh * virtual_h)`, `browse_minimap.py:87`), regardless of `OutputPanel.scroll_y`. Combined with MMP-H2 (cursor refresh fix), this gives the user an anchor-density chart but no indication of *where in the document the viewport currently is*. A standard minimap shows a viewport rectangle.

### Decision

Three product positions were considered (overview-only / viewport-rect-added / viewport-relative-rewrite). This spec ships position B (viewport rect added) **behind a config flag**, default ON, so the minimal-overview camp can opt out without code changes and we don't need to litigate the UX call here.

### Config gate

Add to `hermes_cli/config.py` at the existing `browse_markers` block (currently `config.py:935-941`):

```python
"browse_markers": {
    "enabled": True,
    "reasoning": True,
    "turn_boundary_always": True,
    "minimap_default": False,
    "minimap_viewport_rect": True,   # NEW — show viewport-position tint band on the minimap
    "streaming_flash": True,
},
```

Surface it on the app as `app._browse_minimap_viewport_rect: bool`. Wire it in `cli.py` at the existing `_bm_cfg` read block (lines 2364–2369), matching the pattern used by all other `browse_markers.*` flags:

```python
# cli.py:2369 — add after _browse_turn_boundary_always
self._browse_minimap_viewport_rect: bool = bool(_bm_cfg.get("minimap_viewport_rect", True))
```

Then propagate it to the TUI app in the same location where the other `_browse_*` fields are passed (search for `_tui_app._browse_minimap_default =` in cli.py to find the block).

`BrowseMinimap` reads `self.app._browse_minimap_viewport_rect` once at `on_mount` and caches it as `_viewport_rect_enabled`; toggling the config requires a TUI restart (consistent with the other `browse_markers.*` flags, which are not hot-reloaded).

### Fix

When the gate is ON, render a 1-cell wide background-tint band over the rows whose `content_y` band intersects `[output.scroll_y, output.scroll_y + vh)`. Use a subtle accent-tinted background (`$panel-darken-1` or `$boost`), composited under the glyph. When a row falls in both a viewport band and an anchor band, the anchor glyph wins (foreground); when only viewport, render `" "` with the tinted background.

When the gate is OFF, skip the viewport computation entirely — the existing overview-only render path runs unchanged.

```python
def render_line(self, y: int) -> Strip:
    app = self.app
    anchors = app._browse_anchors
    cursor = app._browse_cursor
    vh = self.size.height or 1

    try:
        output = app.query_one(OutputPanel)
        virtual_h = output.virtual_size.height or vh
        scroll_y = int(output.scroll_y)
    except (NoMatches, AttributeError):
        virtual_h = vh
        scroll_y = 0

    if virtual_h == 0:
        return Strip([Segment(" ")])

    content_y = int(y / vh * virtual_h)
    band = max(1, virtual_h // vh)
    upper = virtual_h if y == vh - 1 else content_y + band

    # Config-gated viewport rectangle (MMP-H4). Skip computation entirely when off.
    if self._viewport_rect_enabled:
        in_viewport = not (upper <= scroll_y or content_y >= scroll_y + vh)
        vp_style = Style(bgcolor=self._viewport_bg_cached)  # cached at on_mount
    else:
        in_viewport = False
        vp_style = Style()

    # ... existing anchor lookup (with H5 cursor preference, M3 narrowing, L3 last-row)

    # If anchor in band: return Segment(glyph, anchor_style + bgcolor=vp_style.bgcolor if in_viewport)
    # Else: return Segment(" ", vp_style) if in_viewport else Strip([Segment(" ")])
```

`_viewport_bg_cached` resolves from `app.get_css_variables().get("panel-darken-1", "#1e2030")` at mount time (same caching pattern as MMP-M1's `_accent_cached`). `_viewport_rect_enabled` is read once at `on_mount` from `app._browse_minimap_viewport_rect`.

### Behavior table

| Row's content_y range vs scroll | Anchor in band? | Output                                                       |
|---------------------------------|-----------------|--------------------------------------------------------------|
| outside viewport                | no              | `" "` no bg                                                  |
| outside viewport                | yes             | glyph, accent fg, no bg                                      |
| inside viewport                 | no              | `" "` with viewport bg tint                                  |
| inside viewport                 | yes             | glyph, accent fg, viewport bg tint                           |
| inside viewport, cursor anchor  | yes             | glyph, reverse style (reverse already inverts the bg tint OK) |

### Tests

Gate ON (default):
- `test_viewport_band_renders_bg_tint` — scroll midway; row mapped to mid-viewport renders `" "` with non-default bg.
- `test_viewport_band_outside_no_bg` — row mapped above scroll position renders `" "` with default bg.
- `test_viewport_band_combined_with_anchor` — anchor inside viewport; segment has glyph + viewport bg.
- `test_viewport_band_zero_scroll` — `scroll_y=0`; viewport band starts at row 0.
- `test_viewport_band_at_document_end` — scroll to `virtual_h - vh`; viewport band covers last rows.
- `test_viewport_band_short_document` — `virtual_h <= vh`; entire minimap is viewport-tinted.

Gate OFF:
- `test_viewport_rect_disabled_no_bg_anywhere` — set `_browse_minimap_viewport_rect=False`; render mid-scroll; no segment carries a non-default bg color.
- `test_viewport_rect_disabled_anchor_unaffected` — same gate-off; anchors still render their glyph + accent fg (overview-only path preserved).
- `test_config_default_is_true` — fresh config load; `cfg["browse_markers"]["minimap_viewport_rect"] is True`.

### Refresh trigger

The viewport tint must follow `output.scroll_y`. Subscribe `BrowseMinimap` to `OutputPanel`'s scroll changes:

```python
# in BrowseMinimap.on_mount, after locating output panel
# self.watch(target, attr, callback) is the Textual 8.x API for watching
# a reactive on a foreign widget from the observer's side.
self.watch(output, "scroll_y", self._on_output_scroll, init=False)

def _on_output_scroll(self, *_args) -> None:
    self.refresh()
```

- `test_minimap_refreshes_on_output_scroll` — patch `mm.refresh` to count calls; scroll output; assert at least one refresh.

---

## MMP-L1 — Docstring accuracy

### Problem

Same surface as H3. The class docstring at `browse_minimap.py:24-28` currently says "Textual pins docked widgets to the viewport edge" without qualifying `ScrollableContainer` behavior or the Textual version assumption.

### Fix

After Phase A / Phase B of H3 lands, rewrite the docstring at `browse_minimap.py:24-28` to match the actual topology:

If Phase A passed (no relocation):
> Mounted as a `dock: right` child of `OutputPanel`. In Textual 8.x, dock children of a `ScrollableContainer` are positioned within the container's viewport (not its scroll content), so the minimap stays pinned to the right edge. Verified by `test_minimap_is_viewport_pinned`.

If Phase B executed:
> Mounted as a sibling of `OutputPanel` inside `PaneContainer#pane-center` (the non-scrolling center pane). Sized as a 1-column widget by `hermes.tcss`. The minimap renders an overview of the entire document; viewport position is shown via a tinted background band.

### Tests

No runtime test (docstring change). Covered by lint-style check:

- `test_minimap_docstring_mentions_topology` — `BrowseMinimap.__doc__` contains either "ScrollableContainer" (Phase A) or "sibling of OutputPanel" (Phase B).

---

## Files Changed

**New:**
- `tests/tui/test_browse_minimap_viewport.py` — all tests for this spec

**Modified (Phase A always):**
- `hermes_cli/tui/browse_minimap.py` — `on_mount` scroll observer, `_on_output_scroll`, `_viewport_rect_enabled`/`_viewport_bg_cached` fields, updated docstring (MMP-L1), `render_line` viewport-rect branch (MMP-H4)
- `hermes_cli/config.py` — add `minimap_viewport_rect: True` key to `browse_markers` block (lines 935–941)
- `cli.py` — add `self._browse_minimap_viewport_rect` read from `_bm_cfg` (lines 2364–2369 block) and propagation to TUI app

**Modified (Phase B only, conditional):**
- `hermes_cli/tui/services/browse.py` — `_mount_minimap` mounts on `output.parent` instead of `output` (unmount path uses `app.query_one(_BM).remove()` which is topology-agnostic — no change needed)
- `hermes_cli/tui/browse_minimap.py` — remove `dock: right` from `DEFAULT_CSS`
- `hermes_cli/tui/hermes.tcss` — add `BrowseMinimap` sizing rule under `HermesApp.layout-v2 PaneContainer#pane-center`

---

## Implementation order

1. **MMP-H3 Phase A** first — verification test. Outcome decides whether Phase B is needed.
2. **MMP-H3 Phase B** (conditional) — relocation if Phase A fails.
3. **MMP-H4** — viewport rectangle. Depends on H3 verdict because the bg tint relies on `mm.region` being viewport-stable.
4. **MMP-L1** — docstring rewrite, after H3 outcome is known.

---

## Test file layout

```python
# tests/tui/test_browse_minimap_viewport.py  (new)

class TestViewportPinning:           # MMP-H3 Phase A — 2 tests
                                     #   test_minimap_is_viewport_pinned
                                     #   test_minimap_render_line_is_document_absolute
class TestRelocatedTopology:         # MMP-H3 Phase B — 3 tests (pytest.mark.skip if Phase B not executed)
                                     #   test_minimap_mounts_as_output_sibling
                                     #   test_minimap_screen_region_stable_under_scroll
                                     #   test_minimap_unmounts_from_sibling_layer
class TestViewportRectangle:         # MMP-H4 — 10 tests (6 gate-on + 3 gate-off/config + 1 refresh)
                                     #   test_viewport_band_renders_bg_tint
                                     #   test_viewport_band_outside_no_bg
                                     #   test_viewport_band_combined_with_anchor
                                     #   test_viewport_band_zero_scroll
                                     #   test_viewport_band_at_document_end
                                     #   test_viewport_band_short_document
                                     #   test_viewport_rect_disabled_no_bg_anywhere
                                     #   test_viewport_rect_disabled_anchor_unaffected
                                     #   test_config_default_is_true
                                     #   test_minimap_refreshes_on_output_scroll
class TestDocstringAccuracy:         # MMP-L1 — 1 test
                                     #   test_minimap_docstring_mentions_topology
# Total: 13 (Phase B skipped) or 16 (Phase B executed)
```

---

## Risk & rollback

- Phase B is the only structural change in this spec set; if it lands and breaks layout for other widgets sharing the row, revert by remounting `BrowseMinimap` inside `OutputPanel` (one-line change in `_mount_minimap`).
- The viewport rectangle (H4) is config-gated (`browse_markers.minimap_viewport_rect`, default True). Users who want overview-only set it to `False` and restart the TUI; no code revert needed. Code-level revert is one render-side branch.
- No breaking change to `\` binding, `_browse_minimap` flag, or `_browse_markers_enabled` config. Adds one new key under `browse_markers`.
