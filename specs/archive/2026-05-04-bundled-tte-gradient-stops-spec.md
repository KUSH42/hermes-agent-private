# Skins — Bundled TTE `final_gradient_stops` Parity Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-04
**Branch base:** `feat/textual-migration`
**Addresses:** Visual regression — when the startup TTE finishes, the animated text snaps from TTE's default per-effect gradient to the skin's settled banner colors. Only `charizard` ships an explicit `startup_tte.params.final_gradient_stops` matching its hero palette; the other 10 bundled skins fall through to `tte_runner.py`'s 3-stop default `(banner_title, banner_accent, banner_dim)`. That default is *better than nothing* but for skins whose hero art uses 4–7 distinct stops (ares, poseidon, sisyphus) the TTE→settle transition still snaps because the TTE gradient and the rendered hero gradient have different stop counts and intermediate colors.
**Test file:** `tests/tui/test_bundled_skin_tte_stops.py`
**Estimated tests:** 19

---

## Summary

`hermes_cli/tui/tte_runner.py:148-155` builds a 3-tuple `(banner_title, banner_accent, banner_dim)` and assigns it to `effect_config.final_gradient_stops` *only when no explicit override is provided*. For skins whose settled hero/logo art uses a wider palette, the TTE finishes on a 3-stop gradient and the user immediately sees a colour pop when the rendered hero/logo replaces the TTE frame.

`charizard` already solves this with an explicit 7-stop list in `startup_tte.params.final_gradient_stops`. This spec adds equivalent palette-matched stop lists to the other 10 bundled skins, sized to match the actual visible color count of each skin's settled hero/logo.

Primarily DESIGN.md edits. Two `tte_runner.py` changes are required:

1. **`_apply_effect_params` silent-discard bug** (TG-7): `_apply_effect_params` currently sets `has_colors_override = True` and `continue`s when it sees `final_gradient_stops` in params, but never calls `setattr` — so every skin YAML stop list is silently discarded at runtime. Without fixing this, all DESIGN.md edits in TG-1..TG-6 (including the pre-existing `charizard` 7-stop list) have no runtime effect; TTE falls back to its own internal default gradient and the visual snap is unchanged. Fix: add `setattr(cfg, key, ...)` inside the `final_gradient_stops` branch before `continue`.

2. **Testability extraction** (TG-7): extract line 155 (the default-fallback assignment) into `tte_runner._apply_skin_gradient(cfg, gradient, color_cls)` and call it from `iter_frames`. The if-condition at line 154 stays in `iter_frames` as the call-site guard.

---

## TG-1 — `ares` TTE→settle color snap

### Problem

`hermes_cli/skins/ares/DESIGN.md:28-31` defines `startup_tte: effect: laseretch` with no `params`. The settled hero (updated by HG-1) uses 5 distinct stops `{F1E6CF, DD4A3A, C93C24, 9F1C1C, 6B1717}`. Default 3-stop TTE gradient `(C7A96B, DD4A3A, 6B1717)` (a) starts on `#C7A96B` (banner-title), which does not match the hero's top-row highlight `#F1E6CF` (banner-text), (b) skips the mid-bright `#C93C24` used in hero rows, (c) undershoots the hero's luminance spread.

### Fix

Add to `startup_tte`:

```yaml
    params:
      final_gradient_stops:
        - '#F1E6CF'
        - '#DD4A3A'
        - '#C93C24'
        - '#9F1C1C'
        - '#6B1717'
        - '#9F1C1C'
        - '#DD4A3A'
```

Mirror tail (last two stops) re-brighten so `laseretch` finishes on a hot edge before settling. Same shape as charizard's mirrored tail.

Insert the `params:` block immediately after the existing `max_frames:` line, at the same indentation level as `effect:`, `max_wall_s:`, `max_frames:` (4 spaces inside `startup_tte:`). The same indentation convention applies to TG-2, TG-3, and TG-5.

### Tests

- `test_ares_tte_has_final_gradient_stops` — list present and length == 7.
- `test_ares_tte_stops_subset_of_skin_palette` — every stop ∈ ares skin palette set (`_palette()` scans both `banner_logo` and `banner_hero` markup; `#C93C24` is present in the current `ares/DESIGN.md` as inline markup at lines 103 and 105 of `banner_logo` — no HG-1 prerequisite for this test to pass).

---

## TG-2 — `poseidon` TTE→settle color snap

### Problem

`hermes_cli/skins/poseidon/DESIGN.md:28-31` defines `startup_tte: effect: waves` with no `params`. The settled hero uses a 5-colour palette: `#A9DFFF` (banner-title, top highlight), `#EAF7FF` (banner-text, near-white crest), `#5DB8F5` (banner-accent, mid-water), `#2A6FB9` (trident-body mid-band, already present as `banner-border` line 7 and inline hero markup lines 108, 110, 118 — no HG-2 prerequisite), `#153C73` (banner-dim, deep base). The default 3-stop TTE gradient `(#A9DFFF, #5DB8F5, #153C73)` (banner_title, banner_accent, banner_dim) omits `#EAF7FF` (the bright wave-crest) and `#2A6FB9` (the trident-body mid-band). TTE finishes without the crest-to-trident transition the settled hero has — visible snap on every trident-body row.

### Fix

```yaml
    params:
      final_gradient_stops:
        - '#A9DFFF'
        - '#EAF7FF'
        - '#5DB8F5'
        - '#2A6FB9'
        - '#153C73'
        - '#2A6FB9'
        - '#5DB8F5'
```

`waves` effect benefits from the rising-swell tail for a symmetric finish — the tail mirrors the wave-crest ascent at the top of the hero. (The "[HG-2] bottom-band wave reversal" rationale referred to the hero redesign, which has since landed; the tail is valid independently of HG-2.)

### Tests

- `test_poseidon_tte_has_final_gradient_stops` — list present and length == 7.
- `test_poseidon_tte_stops_subset_of_skin_palette` — every stop ∈ poseidon skin palette set.

---

## TG-3 — `sisyphus` TTE→settle color snap

### Problem

`hermes_cli/skins/sisyphus/DESIGN.md:28-31` defines `startup_tte: effect: crumble` with no `params`. The settled hero uses a 6-tone radial gradient from bright highlight to dark base. The default 3-stop TTE gradient `(#F5F5F5, #E7E7E7, #4A4A4A)` (banner_title, banner_accent, banner_dim) skips the boulder's mid-grey descent (`#D3D3D3` at `banner-text` line 11; `#B7B7B7` at `banner-border` line 7 and inline `banner_hero` markup; `#919191` at `ui-ok` line 17), producing a 3-band step snap when the rendered 6-tone hero replaces the TTE frame. All three mid-grey values are verbatim hex literals in `sisyphus/DESIGN.md` and will be collected by `_palette()` without template resolution.

### Fix

```yaml
    params:
      final_gradient_stops:
        - '#F5F5F5'
        - '#E7E7E7'
        - '#D3D3D3'
        - '#B7B7B7'
        - '#919191'
        - '#4A4A4A'
```

Monotonic descent — `crumble` reads as boulder eroding to base, no tail re-brighten.

### Tests

- `test_sisyphus_tte_has_final_gradient_stops` — list present and length == 6.
- `test_sisyphus_tte_stops_subset_of_skin_palette` — every stop ∈ sisyphus skin palette set.
- `test_sisyphus_tte_stops_monotonic_descent` — luminance (Rec. 601) strictly decreasing across all 6 stops: `{F5F5F5: 245.0, E7E7E7: 231.0, D3D3D3: 211.0, B7B7B7: 183.0, 919191: 145.0, 4A4A4A: 74.0}`. All six stops are achromatic (R=G=B), so Rec. 601 luminance equals the R value exactly. Channel values are in `[0, 255]`; luminance = `0.299*R + 0.587*G + 0.114*B` with integer channel values; the result is in `[0, 255]`. For achromatic values this simplifies to the channel value itself — no rounding ambiguity.

---

## TG-4 — `matrix` TTE effect swap + color snap

### Problem

Two issues bundled because both touch the same `startup_tte` block:

1. **Effect collision with skin name.** `hermes_cli/skins/matrix/DESIGN.md:25-28` defines `startup_tte: effect: matrix`. Every other bundled skin uses a TTE effect distinct from its own skin name, so the startup look is recognizable as "the matrix-effect on top of skin X". On the matrix skin this collapses — the user gets matrix-on-matrix, no contrast, and the TTE effect catalogue loses one slot of variety across the bundled set.
2. **TTE→settle color snap.** No `params` block, so the runner falls back to default 3-stop `(banner_title=#aaffc8, banner_accent=#00ff41, banner_dim=#00a839)`. `#aaffc8` (pale mint title) appears prominently during TTE but is absent from the hero's rendered 3-tone lerp `(#00ff41, #00d849, #00a839)` — luminance snap when the rendered hero replaces the TTE frame.

### Fix

Switch `effect: matrix` → `effect: rain` (TTE effect not used by any other bundled skin — see effect-uniqueness audit below) and add the matched stop list. `rain` is registered in `tte_runner.EFFECT_MAP` at line 34 as `('terminaltexteffects.effects.effect_rain', 'Rain')` — EFFECT_MAP is the runtime lookup path; no library version check is needed beyond confirming the EFFECT_MAP entry. Note: `max_wall_s: 7.0` and `max_frames: 360` are already present in `matrix/DESIGN.md`; the only net changes are the `effect:` value (`matrix` → `rain`) and the new `params:` block. In `matrix/DESIGN.md`, `startup_tte:` sits at 2-space indent under `x-hermes:` (line 24–25); `effect:`, `max_wall_s:`, `max_frames:`, and the new `params:` block are at 4-space indent inside `startup_tte:` — consistent with all other bundled skins.

```yaml
  startup_tte:
    effect: rain
    max_wall_s: 7.0        # pre-existing — unchanged
    max_frames: 360        # pre-existing — unchanged
    params:
      final_gradient_stops:
        - '#aaffc8'
        - '#00ff41'
        - '#00d849'
        - '#00a839'
```

`rain` ("characters fall like rain") preserves the cascading digital-precipitation feel that gave the skin its identity, without literally re-using the `matrix` TTE name. Title→accent→text→dim stops settle into the same phosphor decay the rendered hero uses.

**Bundled-skin TTE effect map after this change** (uniqueness gate, used by TG-8 below):
`ares=laseretch`, `catppuccin=bubbles`, `charizard=burn`, `hermes=vhstape`, `matrix=rain`, `mono=print`, `poseidon=waves`, `sisyphus=crumble`, `slate=binarypath`, `solarized-dark=spotlights`, `tokyo-night=decrypt`. All 11 distinct; `matrix` no longer appears as a TTE effect on any bundled skin.

### Tests

- `test_matrix_skin_uses_rain_effect` — `startup_tte.effect == "rain"`.
- `test_matrix_skin_does_not_use_matrix_effect` — `startup_tte.effect != "matrix"` (regression guard — anyone reverting TG-4 must update both halves deliberately). Note: `test_no_bundled_skin_uses_its_own_name_as_effect` (TG-8) subsumes this check once the full suite runs; this test is kept as a targeted, fast-failing sentinel for the specific matrix revert scenario.
- `test_matrix_tte_has_final_gradient_stops` — list present and length == 4.
- `test_matrix_tte_stops_phosphor_descent` — luminance (Rec. 601) strictly decreasing across all 4 stops: `{aaffc8: 223.3, 00ff41: 157.1, 00d849: 135.1, 00a839: 105.1}`. Values are rounded to 1 decimal place; test should use `pytest.approx` with `abs=0.1` or `round(..., 1)` to avoid float precision failures.

---

## TG-5 — `hermes` TTE→settle color snap (default skin)

### Problem

`hermes_cli/skins/hermes/DESIGN.md:28-31` defines `startup_tte: effect: vhstape` with no `params`. `HERMES_CADUCEUS` uses per-row Rich colour markup — `#CD7F32` (top/bottom rows), `#FFBF00` (mid rows), `#FFD700` (peak row), `#B8860B` (base row). `render_banner_hero_text()` preserves these existing spans; it does not apply the `accent→text→dim` lerp. The default 3-stop gradient `(#FFD700, #FFBF00, #B8860B)` omits `#CD7F32`, so the TTE finishes without the bronze border tone present in the top and bottom rows of the settled hero. Visible snap on the top and bottom rows when the hero replaces the TTE frame.

### Fix

```yaml
    params:
      final_gradient_stops:
        - '#FFD700'
        - '#FFBF00'
        - '#CD7F32'
        - '#B8860B'
```

4-stop list ordered by descending Rec. 601 luminance: `#FFD700` (202.5), `#FFBF00` (188.4), `#CD7F32` (141.5), `#B8860B` (134.9) — matches the HERMES_CADUCEUS peak-row→mid-row→border-row→base-row tone descent.

### Tests

- `test_hermes_tte_has_final_gradient_stops` — list present and length == 4.
- `test_hermes_tte_includes_banner_border_bronze` — `#CD7F32` is one of the stops.

---

## TG-6 — `mono` / `slate` / `catppuccin` / `solarized-dark` / `tokyo-night` TTE→settle parity

### Problem

Each of these five skins defines `startup_tte:` with an effect name but no `params:` block, so `tte_runner.py` falls back to the 3-stop default and the TTE→settle snap occurs (same root cause as TG-1..TG-5). `startup_tte` blocks to edit:

| Skin | File | Lines |
|---|---|---|
| `mono` | `hermes_cli/skins/mono/DESIGN.md` | 28-31 |
| `slate` | `hermes_cli/skins/slate/DESIGN.md` | 28-31 |
| `catppuccin` | `hermes_cli/skins/catppuccin/DESIGN.md` | 43-46 |
| `solarized-dark` | `hermes_cli/skins/solarized-dark/DESIGN.md` | 38-41 |
| `tokyo-night` | `hermes_cli/skins/tokyo-night/DESIGN.md` | 37-40 |

### Fix

For each, add a 4–5 stop `final_gradient_stops` ordered by descending Rec. 601 luminance. The authoritative order for each skin is the table below — do not derive order from the variable name list. An optional 5th deep tone is included where the skin defines a darker rule/border color that extends the luminance spread below `banner-dim`.

| Skin | Stops (descending Rec. 601 luminance) |
|---|---|
| `mono` | `#e6edf3` (235.6), `#c9d1d9` (207.5), `#aaaaaa` (170.0), `#444444` (68.0) ³ |
| `slate` | `#c9d1d9` (207.5), `#7eb8f6` (173.7), `#8EA8FF` (170.1), `#4b5563` (83.6), `#1a2a40` (39.7) |
| `catppuccin` | `#cdd6f4` (214.7), `#f5c2e7` (213.5), `#cba6f7` (186.3), `#7f57b4` (109.6) ¹ |
| `solarized-dark` | `#839496` (143.1), `#2aa198` (124.4), `#268bd2` (116.9), `#1a5c99` (79.2) ² |
| `tokyo-night` | `#c0caf5` (203.9), `#bb9af7` (174.5), `#7aa2f7` (159.7), `#3d5994` (87.4) ⁴ |

¹ `catppuccin` stop sources — all verbatim hex literals collected by `_palette()` at the stated lines: `#cdd6f4` at `colors: foreground:` (line 7) — `colors: banner-text:` at line 24 is `'{colors.foreground}'` (a template ref skipped by `_palette()`); `#f5c2e7` at `colors: banner-accent:` (line 21); `#cba6f7` at `colors: accent:` (line 9); `#7f57b4` at `colors: accent-dim:` (line 10). Stop order is foreground-alias → banner-accent → accent-alias → accent-dim (descending luminance: 214.7, 213.5, 186.3, 109.6). Note: `colors: banner-title:` at line 20 is `'{colors.accent}'` (a template ref skipped by `_palette()`); `#cba6f7` is collected via `colors: accent:` at line 9 instead — exactly once.

`slate` stop sources — all verbatim hex literals: `#c9d1d9` at `colors: banner-text:` (line 11); `#7eb8f6` at `colors: banner-title:` (line 8); `#8EA8FF` at `colors: banner-accent:` (line 9); `#4b5563` at `colors: banner-dim:` (line 10); `#1a2a40` at `colors: rule-end:` (line 26). `#1a2a40` does not appear in `slate`'s `banner_logo`/`banner_hero` markup — it is a CSS rule-color variable, not a hero art literal. Its inclusion as the 5th stop is a luminance anchor that extends the TTE gradient to the full dark-end of the skin's UI palette, preventing a residual banding artifact between `banner-dim` (lum 83.6) and true black.

² `solarized-dark` stop sources — all verbatim hex literals: `#839496` at `colors: foreground:` (line 8) and `colors: banner-text:` (line 25); `#2aa198` at `colors: banner-accent:` (line 22); `#268bd2` at `colors: accent:` (line 10) and `colors: banner-title:` (line 21); `#1a5c99` at `colors: accent-dim:` (line 11) and `colors: banner-dim:` (line 23). Note: luminance order places banner-text first (143.1), then banner-accent (124.4), then banner-title (116.9), then banner-dim (79.2) — deviating from alphabetical variable order per the spec rule.

³ `mono` stop sources — all verbatim hex literals: `#e6edf3` at `colors: banner-title:` (line 8); `#c9d1d9` at `colors: banner-text:` (line 11); `#aaaaaa` at `colors: banner-accent:` (line 9); `#444444` at `colors: banner-dim:` (line 10). Stop order is title → text → accent → dim (descending luminance; mono's title lum > text lum > accent lum > dim lum).

⁴ `tokyo-night` stop sources — all verbatim hex literals: `#c0caf5` at `colors: banner-text:` (line 24); `#bb9af7` at `colors: banner-accent:` (line 21); `#7aa2f7` at `colors: banner-title:` (line 20, also `colors: accent:` line 9); `#3d5994` at `colors: banner-dim:` (line 22, also `colors: accent-dim:` line 10). Stop order is text → accent → title → dim (descending luminance; tokyo-night's banner-text is brighter than banner-title).

### Tests

- `test_all_bundled_skins_have_tte_final_gradient_stops` — all 11 skins (incl. existing charizard) declare `startup_tte.params.final_gradient_stops` of length ≥ 4. The ≥ 4 threshold proves an explicit override was written (the default was exactly 3 stops; any deliberate list is ≥ 4). Exact per-skin counts are enforced by the individual tests in TG-1 through TG-5 (`length==7`, `length==6`, `length==4`); this global gate is a floor check only, not a strict-length assertion. **Known gap:** charizard's 7-stop list passes this check as a free pass — there is no separate charizard ≥ 4 assertion in TG-6 by design (charizard is the pre-existing implementation baseline that proves the pattern works; it is verified by `test_each_tte_stop_set_subset_of_skin_palette` below).
- `test_each_tte_stop_set_subset_of_skin_palette` — for each skin, every TTE stop appears in that skin's DESIGN.md palette. `_palette()` must collect hex values from: `colors:`, `vars:`, and inline Rich markup tokens inside `banner_logo` / `banner_hero` strings (regex `#[0-9A-Fa-f]{6}`). The inline-markup scan is required because stops like `#C93C24` (ares) are defined as hero-art colors in the body of those fields, not promoted to named `colors:` entries. Charizard's existing 7 stops are all in `_palette()` scope: `#FFD39A, #F29C38, #C75B1D, #7A3511` are in `colors:` vars (lines 7–10); `#E2832B` appears in `banner_hero` markup (lines 113, 115) — confirmed verbatim. Note: `slate`'s 5th stop `#1a2a40` is in `vars: rule-end:` which `_palette()` collects via the `vars:` scan — the subset test passes even though `#1a2a40` does not appear in banner markup. Note: this global test subsumes the individual `test_<skin>_tte_stops_subset_of_skin_palette` tests in TG-1..TG-5. Those per-skin tests are kept as fast-failing sentinels — a failure names the specific skin and stop immediately, without iterating all 11 skins.

---

## TG-8 — Bundled-skin TTE effect uniqueness + no-name-collision gate

### Problem

See `hermes_cli/skins/matrix/DESIGN.md:26` (`startup_tte: effect: matrix`, TG-4) for the motivating collision. Generalization: two related invariants need regression gates now that TG-4 has swapped `matrix`'s effect:

1. **Uniqueness across bundled skins.** Each of the 11 bundled skins should pick a distinct TTE effect — that's what gives the bundled set visual variety as the user cycles skins. Today this is true by accident (no test enforces it); a future skin add/edit could silently collide.
2. **No skin-name == effect-name collision.** A skin should not pick the TTE effect that shares its name (e.g. matrix-skin running matrix-effect) — that produces the contrast collapse described in TG-4. The matrix-skin special case is what motivated TG-4; the gate generalizes the rule so the next "name-collision skin" (e.g. a future `waves` or `burn` skin) is caught at test time.

### Fix

No DESIGN.md edit. Two test gates only.

### Tests

- `test_bundled_skins_use_distinct_tte_effects` — collect `startup_tte.effect` from each of the 11 bundled DESIGN.md files; assert `len(set(effects)) == 11`. After TG-4: `{laseretch, bubbles, burn, vhstape, rain, print, waves, crumble, binarypath, spotlights, decrypt}`.
- `test_no_bundled_skin_uses_its_own_name_as_effect` — for each skin name `S`, assert `_skin_data(S)["x-hermes"]["startup_tte"]["effect"] != S`. Catches the matrix-on-matrix collision and any future repeat. For hyphenated skin names (`solarized-dark`, `tokyo-night`), the assertion is trivially true since no TTE effect name contains a hyphen; those skins are still included in the loop for completeness and to document the convention explicitly. `# NOTE: assumes no TTE effect name contains a hyphen; revisit if terminaltexteffects adds hyphenated effect names.`

---

## TG-7 — Default-fallback retention

### Problem

If we add explicit stops to all 11 skins, the `tte_runner.py:148-155` default-stops branch becomes only reachable when a *user* skin omits `final_gradient_stops`. We must keep that branch alive so user skins continue to work without ceremony.

### Fix

**Part A — fix `_apply_effect_params` silent discard.**

`_apply_effect_params` lines 232–236 currently read:

```python
if key == "final_gradient_stops":
    print(f"  Using custom colors from config (will override skin palette).")
    has_colors_override = True
    continue
```

The `continue` skips `setattr`, so the stops from `params["final_gradient_stops"]` are never applied to `cfg`. Fix by inserting the `setattr` before `continue`:

```python
if key == "final_gradient_stops":
    print(f"  Using custom colors from config (will override skin palette).")
    has_colors_override = True
    if color_cls is not None and isinstance(raw, (list, tuple)):
        setattr(cfg, key, tuple(color_cls(str(c)) for c in raw))
    continue
```

The `color_cls is not None` guard mirrors the guard at the default-fallback call site (line 154). The `isinstance(raw, (list, tuple))` guard prevents a TypeError if a malformed params value reaches this branch before `continue`. `str(c)` normalises items (the YAML parser may deliver plain strings, so `str()` is a no-op in practice). Note: `_apply_effect_params` is annotated `-> None` but returns `bool | None` (implicit `None` on early return; `True` or `False` from `return has_colors_override` at line 248). This annotation lie is a pre-existing issue not introduced by this spec; callers treat the return as truthy-only so runtime behaviour is correct. A future cleanup should change the annotation to `-> bool`.

**Part B — testability extraction.**

Extract line 155 (the assignment) of `iter_frames` in `tte_runner.py` into a new internal helper. The if-condition at line 154 stays in `iter_frames` as the call-site guard. Line 154 currently reads verbatim:

```python
if color_cls is not None and cfg and hasattr(cfg, "final_gradient_stops") and not has_colors_override:
```

The `cfg` truthy-check is the null guard (prevents AttributeError when `getattr` returns `None`). `has_colors_override` is set at line 142 from `_apply_effect_params(effect_name, effect, color_cls, params)`, which returns `True` when the skin's `startup_tte.params` dict includes a `final_gradient_stops` key (and, after Part A, also applies those stops via `setattr`). So `not has_colors_override` means "the skin has not provided an explicit `final_gradient_stops` in its `startup_tte.params`" — confirmed by `_apply_effect_params` returning `True` at line 235 for the `key == "final_gradient_stops"` branch (`return has_colors_override` is at line 248). Both guards remain at the call site — the helper is only called when the full condition is met.

```python
def _apply_skin_gradient(cfg, gradient: tuple[str, ...], color_cls) -> None:
    """Apply gradient stops to effect config.

    Precondition: only call when cfg is not None, has a final_gradient_stops
    attribute, and the skin has not supplied an explicit override (i.e. the
    full guard at the call site has already been evaluated).
    """
    cfg.final_gradient_stops = tuple(color_cls(c) for c in gradient)
```

Lines 148–155 of `iter_frames` currently read verbatim:

```python
gradient = (
    skin.get_color("banner_title", "#FFD700"),
    skin.get_color("banner_accent", "#FFBF00"),
    skin.get_color("banner_dim", "#CD7F32"),
)
cfg = getattr(effect, "effect_config", None)
if color_cls is not None and cfg and hasattr(cfg, "final_gradient_stops") and not has_colors_override:
    effect.effect_config.final_gradient_stops = tuple(color_cls(c) for c in gradient)
```

Replace line 155 (the `effect.effect_config.final_gradient_stops = ...` assignment) with: `_apply_skin_gradient(cfg, gradient, color_cls)`. `gradient` is the 3-tuple of hex strings assigned at lines 148–152; `color_cls` is the parameter passed to `iter_frames`; `cfg` is the variable assigned at line 153. The if-condition at line 154 stays in `iter_frames` unchanged — no signature change needed. **The `_apply_skin_gradient(cfg, gradient, color_cls)` call must remain inside the existing `try:` block** (lines 144–160 of `iter_frames`; the block closes with `except Exception: _log.debug("tte_runner: skin/gradient apply failed", exc_info=True)`). Moving it outside the try would leave unhandled exceptions from a bad `color_cls` call propagating to callers that expect graceful degradation. No other `tte_runner.py` changes beyond Part A and Part B. This extraction makes the branch directly testable without a `terminaltexteffects` import. Note: `color_cls` is applied to each stop element — matching the original `tuple(color_cls(c) for c in gradient)` semantics — so production callers passing a real TTE `Color` class continue to work correctly.

`run_effect()` (~line 324) has an equivalent-semantics gradient-apply block with slightly different if-nesting (the guard is split across two `if` statements rather than one compound condition); it is out of scope for this spec. `run_effect` is used in the suspend/animate path (`_app_utils._run_effect_sync`, called from inside `App.suspend()`), not the startup-banner TTE path (which uses `iter_frames` via `tte_widget.py`), so its fallback does not affect the visual regression addressed here. If a future spec consolidates both callers, `_apply_skin_gradient` is already the right extraction point.

### Tests

- `test_runner_default_branch_still_reachable` — create `FakeEffectConfig` (plain object with `final_gradient_stops = None`); call `tte_runner._apply_skin_gradient(cfg, ('#111111', '#222222', '#333333'), lambda x: f"wrapped:{x}")`; assert `cfg.final_gradient_stops == ('wrapped:#111111', 'wrapped:#222222', 'wrapped:#333333')`. The transforming `color_cls` proves the callable is applied to each element (not bypassed). No `terminaltexteffects` import required.
- `test_runner_apply_effect_params_sets_explicit_stops` — create `FakeEffect` whose `effect_config` has `final_gradient_stops = None`; call `tte_runner._apply_effect_params("matrix", effect, lambda x: f"C:{x}", {"final_gradient_stops": ["#aaffc8", "#00ff41"]})`; assert `effect.effect_config.final_gradient_stops == ("C:#aaffc8", "C:#00ff41")` and return value is `True`. Proves Part A applies the stops and returns the override flag. No `terminaltexteffects` import required.

---

## Implementation order

1. TG-7 first — confirm the default branch survives the rollout.
2. TG-5 — default skin (highest visibility).
3. TG-1, TG-2, TG-3 — can proceed immediately. All stop hex values are present verbatim in the current DESIGN.md files (`#C93C24` in `ares/DESIGN.md` lines 103/105; `#2A6FB9` in `poseidon/DESIGN.md` lines 7, 108, 110, 118). HG-1..HG-7 have already landed (commit 3f5fd7e97) and confirm these values are correct.
4. TG-4 — matrix (effect swap + stops, single block edit).
5. TG-6 — remaining 5 fallback skins.
6. TG-8 — `test_bundled_skins_use_distinct_tte_effects` can be added at any point (passes before and after TG-4). `test_no_bundled_skin_uses_its_own_name_as_effect` will fail until TG-4 is applied (matrix still has `effect: matrix`); add it to the test file in step 4 alongside TG-4, not in a separate later step.

Each TG-N is independently revertable per skin (single YAML block per file).

---

## Test file layout

```python
# tests/tui/test_bundled_skin_tte_stops.py

import yaml
from pathlib import Path

SKIN_DIR = Path(__file__).resolve().parents[2] / "hermes_cli" / "skins"
ALL_SKINS = ["ares", "catppuccin", "charizard", "hermes", "matrix",
             "mono", "poseidon", "sisyphus", "slate",
             "solarized-dark", "tokyo-night"]

def _stops(skin): ...     # parse startup_tte.params.final_gradient_stops → list[str]; returns [] (empty list) if startup_tte, startup_tte.params, or final_gradient_stops is absent at any level of the path — never returns None; callers assert len(stops) >= 4 directly without a None guard
def _palette(skin): ...   # collect hex values from colors:, vars:, and inline banner_logo/banner_hero Rich markup (regex #[0-9A-Fa-f]{6}); does NOT resolve {colors.*} template refs — values containing {…} template syntax are skipped entirely; only verbatim #RRGGBB hex literals are collected → set[str]
def _skin_data(skin): ... # parse DESIGN.md YAML front-matter as a dict; extract via content.split('---')[1] (all 11 DESIGN.md files start with '---' as their first line) then yaml.safe_load() on that slice — returns only the front-matter block, not the markdown body. Top-level keys: version, name, description, stream_effect, colors, x-hermes. `x-hermes` is a nested dict with keys `vars`, `startup_tte`, and others; access as data['x-hermes']['startup_tte']['effect'] and data['x-hermes']['vars'].

class TestAresStops: ...           # TG-1, 2 tests  (length==7, skin palette subset)
class TestPoseidonStops: ...       # TG-2, 2 tests  (length==7, skin palette subset)
class TestSisyphusStops: ...       # TG-3, 3 tests  (length==6, skin palette subset, monotonic)
class TestMatrixStops: ...         # TG-4, 4 tests  (effect==rain, effect!=matrix, length==4, phosphor descent)
class TestHermesStops: ...         # TG-5, 2 tests  (length==4, bronze stop present)
class TestAllSkinsStopsGate: ...   # TG-6, 2 tests  (all ≥4, subset)
class TestRunnerDefaultBranch: ... # TG-7, 2 tests  (_apply_skin_gradient stub + _apply_effect_params explicit stops)
class TestEffectUniquenessGate: ...# TG-8, 2 tests  (distinct, no name collision)
# Total: 19 tests
```

Tests parse YAML directly. TG-7 calls `tte_runner._apply_skin_gradient` (extracted helper) with a plain `FakeEffectConfig` stub — no `terminaltexteffects` import required.
