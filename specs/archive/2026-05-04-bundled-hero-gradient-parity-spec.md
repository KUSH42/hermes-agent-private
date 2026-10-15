# Skins — Bundled Hero/Logo Gradient Parity Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-04
**Branch base:** `feat/textual-migration`
**Addresses:** Visual regression — bundled `banner_hero` arts use scattered/hardcoded color stops that defeat or contradict the skin's intended top-to-bottom gradient. `banner_logo` arts in the same 4 skins use off-palette per-row ramps unrelated to the skin's declared `banner-title`/`banner-accent`/`banner-dim` vars.
**Test file:** `tests/tui/test_bundled_skin_gradients.py`
**Estimated tests:** 23

---

## Summary

Five bundled skins (`ares`, `charizard`, `poseidon`, `sisyphus`, `matrix`) ship `banner_hero` (and four of them `banner_logo`) with hardcoded `[#XXXXXX]` color markup per row. `render_banner_hero_text()` in `banner.py:184` keeps any line that already has style/spans, so the per-row 3-stop accent→text→dim gradient never runs on those skins. Several of the hardcoded palettes drift from the rest of the skin (e.g. `ares` jumps to a tan `#C7A96B` mid-figure, `poseidon` toggles dark→light→dark→darker→bright). The other six skins have no `banner_hero` and rely on the rendered gradient over `HERMES_CADUCEUS` — they look correct and we want to preserve that path.

This spec normalizes the 5 hardcoded heroes/logos to a **monotonic top-to-bottom gradient** drawn from each skin's own `banner-title` / `banner-accent` / `banner-text` / `banner-dim` palette. No code changes — DESIGN.md only.

---

## HG-1 — `ares` hero stops drift to off-palette tan

### Problem

`hermes_cli/skins/ares/DESIGN.md:95-122` rows alternate `#9F1C1C` (mid-red) → `#C7A96B` (tan) → `#DD4A3A` (bright red) → `#9F1C1C` → `#6B1717` → `#C7A96B` → `#DD4A3A` → dim. The tan rows (3, 4, 11, 12) are the tier-read accent and read as a different theme; the bright/mid red sequence does not monotonically resolve to the dim base.

### Fix

The ares hero has 14 non-blank content rows in `banner_hero` (DESIGN.md `banner_hero` string). Replace all 14 colored row prefixes with a monotonic top→bottom gradient:

| Row band | Color |
|---|---|
| Rows 1–2 (crown) | `#F1E6CF` (banner-text, parchment highlight) |
| Rows 3–4 (upper arc) | `#DD4A3A` (banner-accent) |
| Rows 5–6 (mid bright) | `#C93C24` (gradient intermediate) |
| Rows 7–8 (lower body) | `#9F1C1C` (gradient intermediate) |
| Rows 9–10 (base) | `#6B1717` (banner-dim) |
| Rows 11–12 (foot wash) | `dim #6B1717` |
| Row 13 (⚔ glyph) | `#DD4A3A` (accent — sword reads as accent regardless of band) |
| Row 14 (caption) | `dim #6B1717` |

Note: `#C93C24` and `#9F1C1C` are intentional gradient intermediates interpolating between `banner-accent` (#DD4A3A) and `banner-dim` (#6B1717). They are not declared named banner vars but are listed in the stop whitelist for `test_ares_hero_uses_only_palette_stops`.

### Tests

- `test_ares_hero_no_offpalette_tan` — `#C7A96B` substring not present in `banner_hero`.
- `test_ares_hero_uses_only_palette_stops` — every hex code extracted by `_stops()` is one of `{F1E6CF, DD4A3A, C93C24, 9F1C1C, 6B1717}` (including from `dim #…` and bare `#…` forms).
- `test_ares_hero_monotonic_top_down_lightness` — extracted per-row hex relative luminance is non-increasing across rows 1→10 (rows 11–14 excluded: foot/⚔/caption are intentional motif rows).

---

## HG-2 — `poseidon` hero non-monotonic stops

### Problem

`hermes_cli/skins/poseidon/DESIGN.md:98-122` row sequence: `#2A6FB9, #5DB8F5, #5DB8F5, #A9DFFF, #A9DFFF, #5DB8F5, #2A6FB9, #2A6FB9, #153C73, #153C73, #5DB8F5, #A9DFFF, dim #153C73`. The bottom waves (rows 11–12) jump back to bright/light after the figure has resolved to `#153C73` — reads as a second "head" instead of base wash.

### Fix

Top→bottom monotonic, with the bottom wave band intentionally distinct (sea highlights below the trident):

| Row band | Color |
|---|---|
| Row 1 (trident crown) | `#EAF7FF` (banner-text, highest luminance) |
| Rows 2–3 (upper trident) | `#A9DFFF` (banner-title) |
| Rows 4–5 (body + waves L/R) | `#5DB8F5` (banner-accent) |
| Rows 6–7 (lower body) | `#2A6FB9` |
| Rows 8–9 (foot) | `#153C73` (banner-dim) |
| Row 10 (terminator) | `dim #153C73` |
| Row 11 (bottom wave low) | `#2A6FB9` |
| Row 12 (bottom wave high) | `#5DB8F5` (rising swell) |
| Row 13 (caption) | `dim #153C73` |

The bottom wave reversal (11→12 lighter) is allowed because the rows visually represent a separate motif (water surface below the foot). Row indices are 1-based throughout this spec; the Python implementation skips `lines[10]` and `lines[11]` (0-based) from the monotonic window.

Note: `#2A6FB9` is an intentional gradient intermediate interpolating between `banner-accent` (#5DB8F5) and `banner-dim` (#153C73); it is not a declared named banner var but is listed in the stop whitelist for `test_poseidon_hero_uses_only_palette_stops`.

### Tests

- `test_poseidon_hero_uses_only_palette_stops` — every hex code extracted by `_stops()` is one of `{A9DFFF, EAF7FF, 5DB8F5, 2A6FB9, 153C73}` (including from `dim #…` forms).
- `test_poseidon_hero_trident_monotonic` — rows 1–10 luminance non-increasing. For `[dim #RRGGBB]` rows (row 10), the `dim` modifier is ignored — extract hex via `_stops(line)[0]` and pass directly to `_luminance()`. Rows 11–12 excluded (wave motif). Luminance values are indicative only (EAF7FF≈0.91, A9DFFF≈0.68, 5DB8F5≈0.45, 2A6FB9≈0.15, 153C73≈0.03); the test must compute them via `_luminance()`, not compare against hardcoded thresholds.
- `test_poseidon_hero_caption_dim` — last colored row is `dim #153C73`.

---

## HG-3 — `charizard` hero already coherent — verify only

### Problem

None known. `hermes_cli/skins/charizard/DESIGN.md:107-131` is a hand-tuned flame palette that *intentionally* re-brightens around the tail-flame band. We do not touch it but lock it down with a regression assertion.

### Fix

No edit. Add a pinning test to prevent silent drift.

### Tests

- `test_charizard_hero_palette_locked` — exact set of color stops equals `{FFD39A, F29C38, E2832B, C75B1D, 7A3511}`; fails if anyone adds an off-palette stop. The `[dim #7A3511]` caption row is extracted by `_stops()` as `7A3511` (modifier stripped) — it does not expand the set.

---

## HG-4 — `sisyphus` hero uses 3 off-palette greys

### Problem

`hermes_cli/skins/sisyphus/DESIGN.md:100-126` uses `#656565` and `#4A4A4A` for the base/boulder which match `rule-start`/`rule-end` but diverge from the `banner-dim: #4A4A4A` declared palette. Rows 9–10 use `#656565` which is not declared anywhere as a banner stop. Row 13 (horizontal rule ━━━) also uses `#656565` in the current art.

### Fix

Restrict to declared banner palette + one rule color:

| Row band | Color |
|---|---|
| Row 1 (crown) | `#B7B7B7` |
| Row 2 | `#D3D3D3` |
| Rows 3–4 (boulder peak) | `#F5F5F5` (banner-title) → `#E7E7E7` (banner-accent) |
| Row 5 | `#E7E7E7` |
| Row 6 | `#D3D3D3` |
| Row 7 | `#B7B7B7` |
| Row 8 (gap) | `#919191` |
| Rows 9–10 (base accumulation) | `#4A4A4A` (banner-dim, was `#656565`) |
| Rows 11–12 (final base) | `#4A4A4A` |
| Row 13 (rule) | `#4A4A4A` (was `#656565`) |
| Row 14 (caption) | `dim #4A4A4A` |

**Delta from current art:** 5 rows change — rows 3 and 4 swap order (`#E7E7E7` ↔ `#F5F5F5`, moving the boulder peak from row 4 in the source to row 3 in the fixed art), and rows 9, 10, and 13 replace `#656565` with `#4A4A4A`. All other rows (1–2, 5–8, 11–12, 14) are already correct in the source.

Note: The fix table has an intentional ascending arc in rows 1–3 (crown → boulder peak = `#B7B7B7 → #D3D3D3 → #F5F5F5`), reflecting the boulder rising before Sisyphus releases it. Row 4 = `#E7E7E7` begins the descent. The monotonic test covers rows 4→12 only. `#B7B7B7` and `#919191` are intentional gradient intermediates interpolating between `banner-accent` (#E7E7E7) and `banner-dim` (#4A4A4A); they are not declared named banner vars but are listed in the stop whitelist for `test_sisyphus_hero_uses_only_palette_stops`.

### Tests

- `test_sisyphus_hero_no_offpalette_grey` — `#656565` substring not present anywhere in `banner_hero`.
- `test_sisyphus_hero_uses_only_palette_stops` — every hex code extracted by `_stops()` is one of `{F5F5F5, E7E7E7, D3D3D3, B7B7B7, 919191, 4A4A4A}` (including from `dim #…` forms).
- `test_sisyphus_hero_monotonic_top_down_lightness` — luminance non-increasing rows 4→12 (rows 1–3 excluded: intentional ascending arc peaking at row 3 = F5F5F5; Python slices `lines[3:12]`). Monotonic sequence: E7E7E7 (0.799) → E7E7E7 → D3D3D3 (0.651) → B7B7B7 (0.474) → 919191 (0.283) → 4A4A4A (0.069) ×4.

---

## HG-5 — `matrix` hero has no color markup → relies on render gradient

### Problem

`hermes_cli/skins/matrix/DESIGN.md:204-211` is a plain ASCII pyramid with no `[#…]` spans. `render_banner_hero_text()` will apply the `accent→text→dim` lerp = `#00ff41 → #00d849 → #00a839`. That is correct. But the `matrix` `banner_logo` at line 197 is also plain — same path. We want a regression assert that no one adds hardcoded color markup later (which would defeat the per-row gradient and break the matrix "phosphor decay" look).

### Fix

No edit. Pin the no-markup invariant.

### Tests

- `test_matrix_hero_has_no_color_markup` — `re.search(r"\[(?:dim |bold )?#[0-9A-Fa-f]{6}\]", banner_hero)` returns `None` (catches bare, dim, and bold color markup — all forms defeat the render gradient).
- `test_matrix_logo_has_no_color_markup` — same for `banner_logo`.

---

## HG-6 — `ares`, `charizard`, `poseidon`, `sisyphus` `banner_logo` off-palette per-row ramps

### Problem

All four skins have per-row `[bold #XXXXXX]` / `[#XXXXXX]` stops in `banner_logo` (6 rows each), but the hex values are drawn from independent, off-palette ramps not derived from the skin's declared `banner-title`/`banner-accent`/`banner-dim` vars:

- `ares` logo uses an ascending warm-red ramp (`#A3261F` → `#EB6C32`) unrelated to the `ares` banner palette
- `charizard` logo uses a 6-stop flame gradient (`#FFF0D4` → `#7A3511`) that matches the banner palette only by coincidence (it was hand-tuned separately)
- `poseidon` logo uses a 6-stop blue ramp (`#B8E8FF` → `#1B4F95`) whose stops are not the declared banner vars
- `sisyphus` logo uses a 6-stop grey ramp (`#F5F5F5` → `#626262`) where `#D7D7D7`, `#BFBFBF`, `#8F8F8F`, `#626262` are not declared banner stops

`render_banner_logo_text` uses `Text.from_markup` directly with no per-line lerp — it renders whatever markup is present. The fix normalizes all four logos to a 3-band title→accent→dim split, giving them the same palette-coherent gradient the other 7 skins get through the render lerp.

### Fix

Replace the existing off-palette per-row stops with a 3-band split that uses each skin's `banner-title → banner-accent → banner-dim`. Split the existing 6 logo rows into 3 even bands (2 rows each) and color them with the skin's title/accent/dim respectively. Keep the `bold` style on all rows.

Worked example (`ares`, 6 logo rows):

| Rows | Color |
|---|---|
| 1–2 | `bold #C7A96B` (banner-title) |
| 3–4 | `bold #DD4A3A` (banner-accent) |
| 5–6 | `bold #6B1717` (banner-dim) |

Same band split applied to charizard / poseidon / sisyphus using their own banner-title/accent/dim values.

Alternative considered: strip color markup entirely so `render_banner_logo_text` does its own per-row lerp. **Rejected** — verified by reading `banner.py`: `render_banner_logo_text` exists but uses `Text.from_markup` directly with no per-line gradient walk, unlike `render_banner_hero_text` which lerps plain-text rows.

### Tests

- `test_ares_logo_three_band_gradient` — extracted per-row hex contains all of `{C7A96B, DD4A3A, 6B1717}`.
- `test_charizard_logo_three_band_gradient` — contains `{FFD39A, F29C38, 7A3511}`.
- `test_poseidon_logo_three_band_gradient` — contains `{A9DFFF, 5DB8F5, 153C73}`.
- `test_sisyphus_logo_three_band_gradient` — contains `{F5F5F5, E7E7E7, 4A4A4A}`.
- `test_logos_no_offpalette_stops` — all logo stops in each of the 4 skins ∈ that skin's banner palette set (`{banner-title, banner-accent, banner-dim}` — the three vars used in the 3-band split; `banner-text` is not used in logos).
- `test_logos_bold_preserved` — for each of the 4 skins, every non-blank logo row contains `[bold #` (all 6 rows use `bold` styling, not bare `[#`).

---

## HG-7 — Caduceus-fallback skins (6) gradient sanity gate

### Problem

`hermes`, `catppuccin`, `mono`, `slate`, `solarized-dark`, `tokyo-night` have no `banner_hero` and fall back to `HERMES_CADUCEUS`. `render_banner_hero_text` lerps accent→text→dim. We want a gate test that catches a future skin author setting `banner-text == banner-accent == banner-dim` (collapses to flat color) or omitting one of those vars (forces hardcoded `#FFBF00` default in the lerp).

### Fix

No edit to skins. Add gate test.

### Tests

- `test_fallback_skins_have_distinct_banner_lerp_stops` — for each of the 6 fallback skins, resolved `banner-accent`, `banner-text`, `banner-dim` are all defined as hex strings and pairwise distinct (Hamming ≥ 1 hex digit). Requires `{colors.X}` alias resolution: `_load()` must substitute any value matching `r'^\{colors\.(.+)\}$'` by looking up the key in the `colors:` block of the same DESIGN.md before running the distinctness check. `catppuccin` uses `{colors.foreground}` / `{colors.accent-dim}` / `{colors.accent}` — all resolvable from its `colors:` block.
- `test_fallback_skins_have_no_banner_hero` — none of the 6 set a `banner_hero` key (regression — adding a hardcoded one would silently disable the lerp).

---

## Implementation order

1. HG-3, HG-5, HG-7 (gates only — zero risk, lock in current good state)
2. HG-1, HG-2, HG-4 (hero rewrites — independent, any one revertable)
3. HG-6 (logo rewrites — depends on agreement that 3-band split is the chosen direction; revertable per-skin)

---

## Test file layout

```python
# tests/tui/test_bundled_skin_gradients.py

import re, yaml
from pathlib import Path

SKIN_DIR = Path(__file__).resolve().parents[2] / "hermes_cli" / "skins"

def _load(name): ...
# Parses DESIGN.md YAML frontmatter. Resolves {colors.X} aliases by
# substituting values from the `colors:` block of the same file before
# returning — required for catppuccin's banner-* vars.

def _stops(markup): ...
# Returns list of uppercase hex strings (no '#') in source order.
# Matches ALL of: [#RRGGBB], [dim #RRGGBB], [bold #RRGGBB].
# Regex: re.findall(r'\[(?:dim |bold )?#([0-9A-Fa-f]{6})\]', markup)
# Callers that need per-row luminance must split the hero/logo string by
# '\n' first, filter out blank lines, then call _stops(line) per line:
#   rows = [l for l in hero.split('\n') if l.strip()]
# All row-indexed tests (monotonic, exclusion windows, caption checks)
# operate on this filtered list.

def _luminance(hex6): ...             # WCAG relative luminance (0.0–1.0)

class TestAresHero: ...               # HG-1, 3 tests
class TestPoseidonHero: ...           # HG-2, 3 tests
class TestCharizardHeroLocked: ...    # HG-3, 1 test
class TestSisyphusHero: ...           # HG-4, 3 tests
class TestMatrixNoMarkup: ...         # HG-5, 2 tests
class TestBannerLogos: ...            # HG-6, 6 tests
class TestFallbackSkinsGate: ...      # HG-7, 2 tests
# Total: 20 tests + 3 helper-tests for _stops/_luminance/_load = 23
```

All tests parse YAML directly. No app or skin engine needed.
