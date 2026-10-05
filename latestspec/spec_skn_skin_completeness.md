# Skin Parity, Banner Tiers, Drawbraille Defaults (SPEC-SKN)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** SKN-1, SKN-3, SKN-4, SKN-9, SKN-12, SKN-13, SKN-14, SKN-15, SKN-16 (SKN-2, 5, 6, 7, 8, 10, 11 covered by SPEC-TOK)
**Test file:** `tests/tui/test_skin_completeness.py`
**Estimated tests:** ~14
**Concept doc:** `docs/project_skin_palette_spec.md` updated to enumerate required banner tiers + drawbraille defaults.

---

## Summary

Skin layer has structural rather than token-level defects: a repo-root `skins/` tree silently shadows the bundled tree (4 vs 11 themes for users running from the repo, with drifting values between the two `tokyo-night/DESIGN.md` files); banner tiers documented but only 1 skin defines `banner_hero`; drawbraille overlay defaults to firing every turn AND dimming the output behind it. TTE widget's static didn't inherit the `auto_links=False` fix from StartupBannerWidget. Spinner style field documented but unread. PulseMixin refreshes off-screen.

This spec collapses the skin tree, backfills `banner_hero` (or drops the tier story), changes drawbraille defaults to opt-in, and propagates accumulated single-widget fixes across widgets that share the same code patterns.

---

## SKN-1 — Single skin tree

### Problem

`/home/xush/.hermes/hermes-agent/skins/{catppuccin,matrix,solarized-dark,tokyo-night}/DESIGN.md` competes with `hermes_cli/skins/` (11 skins). `hermes_cli/skin_engine.py:809-817` resolves user-dir first. Repo run shows only 4 themes. `tokyo-night/DESIGN.md` *differs* between the trees.

### Fix

Choose one of:

**Option A (preferred):** Delete the repo-root `skins/` tree. Move any genuinely-user-authored content into `~/.hermes/skins/` (user data dir, not repo). Add `.gitignore` for `skins/` at repo root.

**Option B:** Promote repo-root `skins/` to authoritative; delete bundled `hermes_cli/skins/`. Riskier — bundled defaults ship with the package.

Recommend Option A. Add CI gate that fails on any new file appearing under repo-root `skins/`.

**Migration note:** Before deleting `skins/` at repo root, compare `skins/tokyo-night/DESIGN.md` with `hermes_cli/skins/tokyo-night/DESIGN.md` — the bundled version is newer and includes `stream_effect`, `startup_tte`, and expanded `banner_logo` that the repo-root version lacks. Safe to delete repo-root; user skins belong in `~/.hermes/skins/` not repo root.

### Tests

- `test_repo_root_skins_dir_absent`
- `test_bundled_skins_count_eleven`
- `test_no_duplicate_skin_names_across_trees` (defensive even after deletion)

**Note:** The test file `tests/tui/test_skin_completeness.py` exists (82 lines). New SKN-1 structural tests should be added to this file alongside existing token tests.

---

## SKN-3 — Banner tier quality pass

### Problem

All 11 bundled skins define `banner_hero`, so coverage is complete. However, the tier-selection in `hermes_cli/banner.py:829-843` determines HERO/COMPACT/MINI/FALLBACK based on `shutil.get_terminal_size().columns` — verify these column thresholds match the spec in `hermes_cli/banner.py:137-151`. The repo-root `skins/matrix/DESIGN.md` (stale copy) may have a diverged `banner_hero` value — this is resolved by SKN-1 deletion.

**Fix:** No new per-skin content needed. Verify `_select_banner_hero` correctly reads from bundled skins (not repo-root). Add tests that the banner renders without error in all 11 skins.

### Tests

- `test_banner_renders_in_every_skin`
- `test_banner_tier_compact_under_100_cols`
- `test_banner_tier_mini_under_60_cols`

---

## SKN-4 — `auto_links=False` propagated to TTEWidget Static

### Problem

`hermes_cli/tui/widgets/tte_widget.py:36` — `yield Static("", id="tte-frame")` without `auto_links=False`. Same Gen-2 GC pulse problem that StartupBannerWidget fixed.

**Audit first:** Verify TTEWidget actually redraws frames >5Hz before applying this fix. If the TTE render loop is managed externally and frames are pushed at <5Hz, the `auto_links` fix is unnecessary. The `_NoLinksStatic` pattern costs nothing if applied, but should be justified.

### Fix

```python
class _NoLinksStatic(Static):
    auto_links = False

# in compose():
yield _NoLinksStatic("", id="tte-frame")
```

Or set `self.query_one("#tte-frame", Static).auto_links = False` in `on_mount`.

Audit: grep for `Static(` constructions in animation-frame widgets; apply the fix wherever frames are rewritten >5Hz.

### Tests

- `test_tte_frame_static_auto_links_false`
- `test_gc_pulse_absent_during_tte` (integration; can be skipped on CI if too flaky)

---

## SKN-9 — Drawbraille overlay opt-in by default

### Problem

`hermes_cli/tui/drawbraille_overlay.py:82, 90` — `trigger: "agent_running"` and `dim_background: True`. Fires every turn and dims output behind it. Welcome once; noisy on every turn.

### Fix

Change defaults to `trigger: "none"` and `dim_background: False`. Document opt-in via `/anim` or skin config. Add hotkey `F9` (or unused) to toggle on-demand.

### Tests

- `test_drawbraille_default_trigger_none`
- `test_drawbraille_default_no_dim_background`
- `test_drawbraille_toggle_via_command`

**Backward compat:** Users with explicit `trigger: agent_running` or `dim_background: True` in their skin config will not be affected — config-level overrides persist. This change only affects the default values shipped in `drawbraille_overlay.py`.

---

## SKN-12 — Multi-line tooltip

### Problem

`tooltip.py:28` — `height: 1`. Attachment paths + size truncate horizontally.

### Fix

```css
Tooltip {
    height: auto;
    width: auto;
    max-width: 60%;
    padding: 0 1;
}
```

Newlines in tooltip text now honored. Caller may pass `f"{path}\n({size})"`.

### Tests

- `test_tooltip_multiline_renders_two_rows`
- `test_tooltip_max_width_60pct`
- `test_tooltip_attachment_path_full_visible`

---

## SKN-13 — Spinner style field consumed

### Problem

`app.py:494` hard-codes Braille dots. Skins set `spinner.style` (`dots`, `bounce`, `pulse`) and it's ignored.

**Location:** Audit `app.py` initialization for `_spinner_frames` field (set at app.py:497). The fix goes in `app.py` `on_mount` or in `services/theme.py::_refresh_branding`. Grep result: `theme.py` does not currently read spinner style. **Recommended location:** `app.py::_apply_branding()` (or whichever method applies skin tokens to the app after load).

### Fix

`services/theme.py::_refresh_branding` reads `skin.get_spinner_style()`; module-level table:

```python
SPINNER_FRAMES = {
    "dots": ("⠋","⠙","⠹","⠸","⠼","⠴","⠦","⠧","⠇","⠏"),
    "bounce": ("⠁","⠂","⠄","⠂"),
    "pulse": ("·","•","●","•"),
}
```

`app._spinner_frames = SPINNER_FRAMES[style or "dots"]`.

### Tests

- `test_spinner_style_dots_default`
- `test_spinner_style_pulse_overrides`
- `test_spinner_style_unknown_falls_back_to_dots`

---

## SKN-14 — PulseMixin off-screen gate

### Problem

`animation.py:419-425` — refreshes at 15 Hz even when widget clipped/off-screen.

### Fix

```python
def _pulse_step(self) -> None:
    if not self.is_on_screen:
        return
    self.refresh()
```

Use `if not self.is_on_screen: return` — this is the Textual 8.x Widget API (inherited from Widget.is_on_screen). Prefer this over `self.region.area == 0` which is a lower-level approximation.

### Tests

- `test_pulse_skips_off_screen`
- `test_pulse_refreshes_when_visible`

---

## SKN-15 — Collapse `running-indicator-dim` and `spinner-shimmer-dim`

Already in SPEC-TOK TOK-11.

---

## SKN-16 — `lerp_color` oklab variant for thinking gradient

### Problem

`animation.py:181-201`. Linear RGB lerp shows banding on 135-degree hue traversal.

### Fix

Add `lerp_color_oklab(a, b, t)` using oklab interpolation. Thinking widget's chroma_a → chroma_b lerp uses the new function. Linear `lerp_color` retained for other call sites.

```python
def lerp_color_oklab(a: str, b: str, t: float) -> str:
    la = srgb_to_oklab(hex_to_rgb(a))
    lb = srgb_to_oklab(hex_to_rgb(b))
    mid = tuple(la[i] + (lb[i] - la[i]) * t for i in range(3))
    return rgb_to_hex(oklab_to_srgb(mid))
```

**Implementation note:** `srgb_to_oklab`, `oklab_to_srgb`, `hex_to_rgb`, `rgb_to_hex` are new utility functions to add to `hermes_cli/tui/animation.py` (alongside existing `lerp_color`). Implement from the oklab spec (https://bottosson.github.io/posts/oklab/) — no external library needed, the forward/inverse transforms are ~10 lines each.

### Tests

- `test_lerp_oklab_midpoint_perceptual`
- `test_lerp_oklab_no_banding_long_hue`
- `test_thinking_uses_oklab_lerp`

---

## Out of scope

- Token contracts (SPEC-TOK).
- Motion budget (SPEC-MOT).

## Rollout

PR 1: SKN-1 (tree collapse) + SKN-9 (drawbraille defaults) — user-visible quick wins.
PR 2: SKN-3 (banner) + SKN-13 (spinner) + SKN-12 (tooltip) — feature completeness.
PR 3: SKN-4 (TTE links) + SKN-14 + SKN-16 — performance/visual polish.
