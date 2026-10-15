# Skins — Per-Skin Figlet Banner Art Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-19
**Branch base:** `feat/textual-migration`
**Addresses:** Skin identity drift in `banner_logo` (6/11 skins share identical ANSI Shadow "HERMES AGENT" art, varying only by color)
**Test file:** `tests/tui/test_skin_banner_distinct.py`
**Estimated tests:** ~15

---

## Summary

Each skin's `banner_logo` should express that skin's identity — currently 6 of 11 skins (`hermes`, `mono`, `slate`, `solarized-dark`, `tokyo-night`, `catppuccin`) use the exact same ANSI Shadow figlet rendering of "HERMES AGENT", differing only in the embedded `[bold #xxxxxx]` color tags. The remaining five (`ares`, `charizard`, `poseidon`, `sisyphus`, `matrix`) already use distinct text or fonts and serve as the precedent.

This spec generates a new figlet (font + word choice) for every skin so that the splash banner visually signals the active skin without reading the name. Each skin keeps the existing 6-line gradient layout, the `banner_hero` braille art, the `[bold #color]…[/]` Rich-markup wrapper, and width budget. Only the glyph block is regenerated.

Out of scope: `banner_hero` (braille), `startup_tte` / `logo_startup_tte` sequences, `banner-*` color tokens, splash timing, SDF morph text. Those stay as-is.

---

## SBF-1 — Per-skin figlet font + word assignment

### Problem

`hermes/DESIGN.md:93`, `mono/DESIGN.md:78`, `slate/DESIGN.md:76`, `solarized-dark/DESIGN.md:93`, `tokyo-night/DESIGN.md:92`, `catppuccin/DESIGN.md:98` (and the 6-line gradient block following each) contain byte-identical ANSI Shadow glyphs for "HERMES AGENT" (6 skins total). Diffing the six files for the glyph block shows zero variation outside the `[bold #...]` color codes. A user switching skins sees the same logo silhouette with different colors — skin identity is carried entirely by palette, not by form.

Existing precedent that already differentiates:

| Skin | Word | Font (visual) | Status |
|------|------|--------|--------|
| `ares` | `ARES AGENT` | ANSI Shadow | distinct word, same font |
| `charizard` | `CHARIZARD` | ANSI Shadow | distinct word, same font |
| `poseidon` | `POSEIDON` | ANSI Shadow | distinct word, same font |
| `sisyphus` | `SISYPHUS AGENT` | ANSI Shadow | distinct word, same font |
| `matrix` | `HERMES AGENT` | Standard (Matrix-themed) | distinct font |

### Fix

Add `pyfiglet` as a **build-time** dependency of `scripts/regen_skin_banners.py` (not a runtime dependency of `hermes_cli`). `pyfiglet` ships 571 bundled fonts including every font listed below, so no system `figlet` install and no vendored `.flf` files are required.

Each glyph row is wrapped in `[bold #color]…[/]` using the skin's existing 6-stop gradient palette (top row → brightest, bottom row → dimmest). Stops come from each skin's current `banner_logo` block. The 6 hex stops are the source of truth; gradient is applied to the regenerated figlet rows (see Color gradient rules below).

Final assignment (all fonts sampled against `pyfiglet` 1.0.x; row counts verified):

| Skin | Word | Font | Rows | Rationale |
|------|------|------|------|-----------|
| `hermes` | `HERMES` | `ansi_shadow` | 6 | canonical — keep family signature, drop " AGENT" suffix for uniform short-word treatment across skins |
| `ares` | `ARES` | `slant` | 5 | forward-leaning slope = warlike motion |
| `charizard` | `CHARIZARD` | `shadow` | 4 | crisp angular flame-edge silhouette; pairs with hot orange→red gradient |
| `poseidon` | `POSEIDON` | `ogre` | 5 | rounded heavyweight curves = deep-water mass |
| `sisyphus` | `SISYPHUS` | `colossal` | 8 | maximum visual weight — boulder being pushed; uses full splash height budget |
| `matrix` | `MORPHEUS-AGENT` | `thin` | 4 | thin-line terminal-grid font; fits 80-col width budget (68w); "MORPHEUS-AGENT" per user direction (replaces current "MATRIX-AGENT" hand-art). Rejected `standard` (86w overflows 80-col cap) |
| `mono` | `MONO` | `small` | 4 | minimal ink, low contrast = mono ethos |
| `slate` | `SLATE` | `block` | 5 | flat, solid blocks = stone slab |
| `solarized-dark` | `SOLARIZED` | `chunky` | 4 | heavy warm body = solar mass |
| `tokyo-night` | `TOKYO` | `speed` | 5 | motion-blur slashes = neon city night |
| `catppuccin` | `CATPPUCCIN` | `bubble` | 4 | rounded bubble caps = soft pastel |

All 11 entries are visually distinct (font and/or word differs from every other entry).

### Width and height budget

The splash region must fit inside an 80×24 terminal (minimum supported size). Hard caps applied during regeneration:

- **Width cap: ≤ 80 columns** per glyph row (strip Rich markup, then `max(len(row))`). Verified for every (word, font) pair in the assignment table; widest is `sisyphus`/`colossal`/`SISYPHUS` at 78 cols.
- **Height cap: ≤ 8 rows** of non-blank glyph content.

The regen script (SBF-2) must fail loudly if any rendered output violates either cap; do not silently truncate.

### Color gradient rules

For each skin, extract the 6 existing hex stops from its current `banner_logo` (top → bottom). Then apply to regenerated rows:

| Skin source state | Rule |
|-------------------|------|
| Has 6 existing `[bold #xxxxxx]` stops AND generated rows == 6 | One-to-one mapping, top row → stop 0, bottom row → stop 5 |
| Has 6 existing stops AND generated rows < 6 (4 or 5 rows) | Drop the **dim end**: use stops `0..N-1`. Keeps brightest, most identity-bearing rows |
| Has 6 existing stops AND generated rows > 6 (sisyphus = 8 rows) | HSL-interpolate two intermediate stops between existing stops 2↔3 and 3↔4. Resulting 8-stop sequence: `[stop0, stop1, stop2, interp(stop2, stop3, 0.5), stop3, interp(stop3, stop4, 0.5), stop4, stop5]`. Endpoints (rows 0 and 7) keep stops 0 and 5 |
| Has NO existing Rich-markup stops (e.g. `matrix` — current value is raw escaped ASCII in monochrome green) | Use the per-skin override block in `scripts/skin_banner_assignments.yaml` (key: `gradient_override: [#hex_brightest, #hex_dimmest]`). Script interpolates N stops in HSL between the two endpoints, where N == generated row count |

`matrix` override: `gradient_override: ['#00ff66', '#003311']` (Matrix green, bright → dim).

**Canonical HSL interpolation algorithm** (pin to ensure cross-machine byte-stable output and to let the test re-derive without ambiguity):

```python
def hsl_interp(hex_a: str, hex_b: str, t: float) -> str:
    """Linear interpolation in HSL between two #RRGGBB strings at fraction t∈[0,1].

    Uses stdlib colorsys (no third-party dep). Each channel is interpolated
    linearly, then converted back to RGB and rounded with the built-in round()
    (banker's rounding) per channel. Output format: uppercase '#%02X%02X%02X'.
    """
    import colorsys
    def hex_to_rgb01(h: str) -> tuple[float, float, float]:
        return tuple(int(h[1+2*i:3+2*i], 16) / 255.0 for i in range(3))
    r_a, g_a, b_a = hex_to_rgb01(hex_a)
    r_b, g_b, b_b = hex_to_rgb01(hex_b)
    h_a, l_a, s_a = colorsys.rgb_to_hls(r_a, g_a, b_a)
    h_b, l_b, s_b = colorsys.rgb_to_hls(r_b, g_b, b_b)
    h, l, s = (h_a + (h_b - h_a) * t, l_a + (l_b - l_a) * t, s_a + (s_b - s_a) * t)
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return "#{:02X}{:02X}{:02X}".format(round(r * 255), round(g * 255), round(b * 255))
```

For the matrix override with N rendered rows, the N stops are `hsl_interp('#00ff66', '#003311', i / (N - 1)) for i in range(N)`. For sisyphus row-count > 6, `t=0.5` between adjacent source stops. The test (`test_banner_logo_colors_match_derived_gradient`) imports this function from the script (see Algorithm-access in SBF-2).

### Generation procedure (deterministic, reproducible)

Add a one-shot generator script `scripts/regen_skin_banners.py` (NOT installed at runtime; checked into the repo). Pipeline:

1. Read `scripts/skin_banner_assignments.yaml`. Schema (validated by the script; any deviation is a hard error):

   ```yaml
   # Top-level mapping: skin_name → entry
   hermes:
     word: HERMES                                 # required, non-empty str
     font: ansi_shadow                            # required, str — must be a pyfiglet font name
   matrix:
     word: MORPHEUS-AGENT
     font: thin
     gradient_override: ['#00ff66', '#003311']    # optional; ONLY valid for skins whose existing
                                                  # banner_logo has zero [bold #...] stops.
                                                  # MUST be exactly a 2-element list [brightest, dimmest]
                                                  # of #RRGGBB strings. Length ≠ 2 → hard error.
                                                  # Present on a skin that already has stops → hard error.
   ```

   Fields: `word` (str, required), `font` (str, required, must not raise `pyfiglet.FontNotFound` when passed to `pyfiglet.Figlet(font=font)` — same call used in step 2), `gradient_override` (list of exactly 2 hex strings matching `#[0-9A-Fa-f]{6}`, optional, mutually exclusive with the skin already having Rich-markup stops in its current `banner_logo`). Any extra keys at the entry level → hard error. Top-level keys not corresponding to a directory under `hermes_cli/skins/` → hard error.
2. For each entry, render via `pyfiglet.Figlet(font=font, width=200).renderText(word)`. Drop fully-blank leading/trailing rows. **Strip trailing whitespace per row** (`row.rstrip()`). Do NOT right-pad — verified that all 11 assigned (word, font) pairs produce naturally-uniform-width rows after rstrip, and the test gate `test_banner_logo_no_trailing_whitespace_per_row` asserts `.rstrip() == row` per row so padding would fail that gate. If a future assignment produces ragged-right output, the regen script must error out (do not silently pad).
3. For each glyph row, look up that row's hex color via the gradient rules above (drop-dim-end for <6 rows, HSL interpolation for >6 rows).
4. Format each row as `[bold #RRGGBB]<glyph_row>[/]` and join with blank lines (matching current YAML block-scalar layout — verify against `hermes/DESIGN.md:93-104` for the canonical shape).
5. Read each skin's `DESIGN.md`, locate the YAML key `banner_logo:` and replace its scalar value (do NOT touch any other key — preserve byte-identical surrounding YAML). Use `ruamel.yaml` round-trip mode to preserve quoting style and key ordering. **Detect the existing scalar style per skin and re-use it**: the 10 ANSI-Shadow skins use single-quoted block-style scalars with embedded newlines; `matrix/DESIGN.md:276` uses a double-quoted scalar with explicit `\n` escapes. If `ruamel.yaml` would otherwise emit a style mismatch, force the original style via the scalar's `style` attribute. Acceptance criterion: a unified diff post-regen touches ONLY the `banner_logo` value bytes — no quoting-style changes elsewhere.
6. After write, validate in two steps: (a) `hermes_cli.tui.skin_loader.load_skin_full(path)` parses without error (catches YAML breakage), and (b) per-row regex check `re.fullmatch(r'\[bold #[0-9A-Fa-f]{6}\].*\[/\]', row.rstrip())` on each non-blank row (catches malformed `[bold #...]…[/]` tags, bad hex chars, missing closer). `rich.markup.render` is NOT a sufficient gate — it silently accepts invalid hex (e.g. `#gg0000`), unclosed tags, and unknown tag names without raising; use it only as a non-gating sanity call after the regex passes. Step 6a alone is insufficient because `load_design_md_payload` accepts any string for `banner_logo` without validating Rich markup.

Constraints on the script:
- Never edits the `colors:` map (only `banner_logo`)
- Never edits any skin that is missing from `skin_banner_assignments.yaml`
- Emits a unified diff to stdout; only writes if `--apply` is passed
- Pinned font list — fail loudly with non-zero exit if `pyfiglet.FontNotFound` raises (no silent fallback to default font)
- Pinned `pyfiglet` version in `scripts/requirements-dev.txt` so regenerated output is byte-stable across contributor machines

### Tests (~9 — includes 1 cross-cutting regression gate in `TestSkinLoaderStillParses`)

- `test_no_duplicate_banner_logos` — hash the post-color-strip glyph block of every skin's `banner_logo`; assert all hashes distinct
- `test_banner_logo_height_le_8_rows` — each `banner_logo` has ≤ 8 non-blank rows
- `test_banner_logo_width_le_80_cols` — for each skin, strip Rich markup from every row; assert `max(len(row.rstrip())) <= 80`. Splash region target is 80-col terminal minimum
- `test_banner_logo_rich_markup_valid` — every row matches `r"^\[bold #[0-9A-Fa-f]{6}\].*\[/\]$"` AND `rich.markup.render(row)` returns a `Text` without raising
- `test_banner_logo_colors_match_derived_gradient` — for each skin, re-derive the expected gradient stops by running the same algorithm the regen script uses (drop-dim-end / one-to-one / HSL-interpolate based on row count, OR HSL-interpolate N stops between `gradient_override` endpoints for skins like `matrix` that have no source gradient). Assert the hex stops actually used in `banner_logo` equal the derived list, in row order. This is a fidelity gate, not a format gate — it pins the gradient to a deterministic derivation rather than to whatever stops the file happens to contain
- `test_banner_logo_matches_pyfiglet_render_for_assigned_pair` — **post-regen regression pin** (not a pre-regen contract): for each skin in `skin_banner_assignments.yaml`, call `pyfiglet.Figlet(font=assigned_font).renderText(assigned_word)`, strip trailing whitespace + drop blank leading/trailing rows, hash the result. Strip Rich markup from the skin's `DESIGN.md` `banner_logo`, normalize the same way, hash. Assert the hashes are equal. Purpose: detect any future hand-edit or copy-paste drift that re-introduces shared art or diverges from the pinned (word, font) assignment. Without this gate, an implementer could silently swap fonts in `DESIGN.md` and only `test_no_duplicate_banner_logos` would catch shared art — but font drift to another distinct font would pass uncaught
- `test_skin_loader_parses_each_skin` — `skin_loader.load_skin_full(path)` succeeds for all 11 skins post-regen
- `test_banner_logo_no_trailing_whitespace_per_row` — each row's `.rstrip() == row`
- `test_banner_logo_first_row_brightest` — row 0's hex has higher luminance than row N-1's (top brightest, bottom dimmest) per the gradient rules

---

## SBF-2 — Generator script lands in `scripts/`

### Problem

There is no existing tooling to regenerate banner art. Hand-edits drift; the duplication this spec fixes happened because copy-paste was the path of least resistance.

### Fix

Add `scripts/regen_skin_banners.py` and `scripts/skin_banner_assignments.yaml` (see SBF-1 for the pipeline). The script is a developer tool, not runtime code; it is not imported from `hermes_cli/` and has no production code path.

The `scripts/` directory is the established location for developer tooling — `bench_anim.py`, `build_skills_index.py`, `lint_diff.py`, `perf_report.py` etc. all live there. No file in `tools/` exists at repo root; `scripts/` is the unambiguous home.

**Algorithm-access for tests.** The gradient derivation (`hsl_interp` and the row-count → stops mapping) must be importable from `regen_skin_banners.py` so that `test_banner_logo_colors_match_derived_gradient` and the test of post-regen content can re-derive without duplicating the algorithm. Tests use:

```python
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parents[2] / "scripts"))
from regen_skin_banners import hsl_interp, derive_gradient_stops
```

The script must guard side effects under `if __name__ == "__main__":` so the import has no side effects.

Acceptance:
- Script is runnable as `python3 scripts/regen_skin_banners.py --dry-run` from repo root
- `--apply` writes diff to `DESIGN.md` files
- `--skin <name>` regenerates only one skin
- `--design-root <path>` overrides the skin search root (default: `hermes_cli/skins/`). Required for tmp-path isolated tests; without it, regen tests would have to mutate the real repo
- `--apply` without `--skin <name>`: regenerates every skin present in `scripts/skin_banner_assignments.yaml`. Skins present in `hermes_cli/skins/` but absent from the YAML are silently skipped (this is intentional — opt-in coverage prevents the script from touching skins not yet vetted)
- Imports `pyfiglet` directly (pinned in `scripts/requirements-dev.txt`); exits non-zero with a clear message on `pyfiglet.FontNotFound`
- Exits non-zero if any post-write `load_skin_full` validation or `rich.markup.render` validation fails (see SBF-1 step 6)
- No new **runtime** dependency for `hermes_cli/`; `pyfiglet` is a dev-time dependency for this script only
- No silent fallback to a default font — bad font name is a hard error

### Tests (~6)

- `test_regen_dry_run_emits_diff_only` — invoke with `--dry-run`; assert stdout has diff, no files modified
- `test_regen_apply_updates_banner_logo_only` — diff after `--apply` touches only the `banner_logo:` block; other keys (esp. `colors:`, `startup_tte:`, `banner_hero:`) are byte-identical
- `test_regen_unknown_skin_fails_loudly` — passing `--skin doesnotexist` exits non-zero with a clear message
- `test_regen_bad_font_fails_loudly` — assignments YAML with a bogus font name causes non-zero exit, no partial writes
- `test_regen_script_idempotent` — running `regen_skin_banners.py --apply` twice produces zero diff on second run
- `test_regen_script_dry_run_no_writes_with_override` — pass `--design-root <tmp_path>` (with a copy of the real DESIGN.md fixtures) and run without `--apply`. Snapshot `(path, mtime_ns, content_hash)` for every file under `tmp_path` before invocation; assert all three tuples are identical after. Distinct from `test_regen_dry_run_emits_diff_only` (which checks stdout content), this test specifically pins the no-write property under tmp-path isolation — `git status` cannot be used because `tmp_path` is outside the working tree

---

## Resolved decisions (2026-05-19)

1. **Font availability — resolved.** Use `pyfiglet` (Python lib, ships 571 fonts bundled) instead of system `figlet`. No vendoring needed; no system-package gap. Pinned version in `scripts/requirements-dev.txt`.
2. **Word choice — resolved per skin** (see SBF-1 final assignment table). All skins use a single-word identity treatment except `matrix` which uses `MORPHEUS-AGENT` per user direction.
3. **Color gradient when row count ≠ 6 — resolved.** See "Color gradient rules" in SBF-1: drop-dim-end for <6 rows; HSL-interpolate for >6 rows.
4. **Matrix banner — resolved.** Replace current hand-art with `MORPHEUS-AGENT` rendered in `thin` font (`standard` was rejected because it renders 86 cols wide and overflows the 80-col cap). Keep Matrix green palette (interpolated 4 stops via `gradient_override: ['#00ff66', '#003311']`, brightest → dimmest).

---

## SBF-3 (optional, stretch) — Per-skin startup TTE animation

### Problem

`startup_tte` in each `DESIGN.md` configures the TerminalTextEffects animation that plays the banner in. Currently most skins use the same effect (`expand` or default). Per-skin TTE anims would deepen identity signaling (e.g. `rain` on matrix, `beams` on tokyo-night, `burn` on charizard).

### Fix (deferred — only if SBF-1/SBF-2 land cleanly)

Pick one `effect` per skin from the TTE library that visually matches:

| Skin | TTE effect | Rationale |
|------|------------|-----------|
| hermes | `expand` (keep) | canonical reference |
| ares | `slide` | aggressive entry |
| charizard | `burn` | flame-up reveal |
| poseidon | `wave` | water motion |
| sisyphus | `rise` or `crumble` | heavy ascent |
| matrix | `rain` or `decrypt` | matrix code drop |
| mono | `print` | typewriter, minimal |
| slate | `pour` | stonework drop-in |
| solarized-dark | `glow` | sun emergence |
| tokyo-night | `beams` | neon strafes |
| catppuccin | `bubble` | soft pop-in |

This is OUT OF SCOPE for the primary spec — landing SBF-1+SBF-2 first lets us iterate on TTE choices without re-touching the banner glyph blocks.

### Tests (deferred)

Only `test_startup_tte_effect_per_skin_distinct` — assert no two skins share the same TTE `effect` field (excluding skins that explicitly opt out).

---

## Implementation order

1. **Write tests first** — create `tests/tui/test_skin_banner_distinct.py` with all 15 tests. At this point, `TestRegenScript` tests will be RED (no script yet); `TestBannerLogoDistinct` + `TestSkinLoaderStillParses` tests will be RED until step 4 completes (skins not yet regenerated). RED is expected at this checkpoint
2. **SBF-2** — write `scripts/regen_skin_banners.py` + `scripts/skin_banner_assignments.yaml` + pin `pyfiglet` in `scripts/requirements-dev.txt`. After this step, `TestRegenScript` (6 tests) must be GREEN
3. **Dry-run verification** — run `python3 scripts/regen_skin_banners.py --dry-run` and verify the unified diff for all 11 skins visually matches the assignment table in SBF-1 (each new glyph block matches its target word/font)
4. **SBF-1 apply** — run `--apply` to regenerate all `DESIGN.md` `banner_logo` blocks. Land in one squashed commit (per-skin commits add noise without helping bisect; the regen is mechanical)
5. Run `pytest tests/tui/test_skin_banner_distinct.py` (all 15 GREEN now) + the existing skin-palette invariant gate (`tests/tui/test_invariants.py::test_skin_palette_*`) before merge
6. Sanity-check by launching hermes with each skin (`HERMES_SKIN=<skin> hermes`) and confirming the splash renders without overflow on an 80×24 terminal

---

## Test file layout

```python
# tests/tui/test_skin_banner_distinct.py

class TestBannerLogoDistinct:        # SBF-1 distinctness + format gates
    def test_no_duplicate_banner_logos(self): ...
    def test_banner_logo_height_le_8_rows(self): ...
    def test_banner_logo_width_le_80_cols(self): ...
    def test_banner_logo_rich_markup_valid(self): ...
    def test_banner_logo_colors_match_derived_gradient(self): ...
    def test_banner_logo_matches_pyfiglet_render_for_assigned_pair(self): ...
    def test_banner_logo_no_trailing_whitespace_per_row(self): ...
    def test_banner_logo_first_row_brightest(self): ...

class TestSkinLoaderStillParses:      # SBF-1 regression
    def test_skin_loader_parses_each_skin(self): ...

class TestRegenScript:                # SBF-2
    def test_regen_dry_run_emits_diff_only(self, tmp_path): ...
    def test_regen_apply_updates_banner_logo_only(self, tmp_path): ...
    def test_regen_unknown_skin_fails_loudly(self): ...
    def test_regen_bad_font_fails_loudly(self, tmp_path): ...
    def test_regen_script_idempotent(self, tmp_path): ...
    def test_regen_script_dry_run_no_writes_with_override(self, tmp_path): ...

# Total: 15 tests — 8 SBF-1 distinctness/format + 1 SBF-1 regression + 6 SBF-2
```

All tests are file-IO / subprocess-level; no Textual app mount required.
