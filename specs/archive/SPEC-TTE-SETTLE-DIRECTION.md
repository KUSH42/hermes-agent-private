# TTE Startup — Settle Frame Gradient Direction Fix

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Settle frame color snap at TTE animation end (reported for vhstape; affects 22/37 effects)
**Test file:** `tests/tui/test_tte_settle_direction.py`
**Estimated tests:** 15

---

## Summary

When a TTE startup animation ends, a "settle frame" is appended: a static render of the hero
with the same gradient stops TTE used. This eliminates the color snap that would otherwise occur
when the last animated frame (gradient colors) gives way to the static banner.

The existing `_hero_ansi_with_stops` applies the gradient by **character-count index** (linear
across reading order), but TTE maps its `final_gradient_stops` using a **direction** encoded in
`effect_config.final_gradient_direction` (e.g. `VERTICAL` = all chars in a row share one color,
gradient advances row-to-row). For the 22 of 37 registered effects that use `VERTICAL` direction
(including vhstape), the settle frame's character-count gradient produces visibly different
colors from TTE's final frame, causing a hard snap instead of the intended seamless transition.

This spec fixes the snap by:
1. Adding `get_effect_gradient_direction()` to `tte_runner.py` so callers can read direction
   without re-instantiating the full effect pipeline.
2. Making `_hero_ansi_with_stops` direction-aware (VERTICAL → per-row, HORIZONTAL → per-column,
   DIAGONAL/RADIAL → existing character-count approach).
3. Wiring the extracted direction into both settle-frame call sites inside
   `_play_tte_in_output_panel`.

---

## TTE-SETTLE-M1 — Add `get_effect_gradient_direction` to `tte_runner.py`

### Problem

`_play_tte_in_output_panel` needs to know an effect's `final_gradient_direction` to generate a
direction-matched settle frame. There is no API for this in `tte_runner.py`; callers would have
to duplicate the effect-instantiation logic to read `effect.effect_config.final_gradient_direction`.

### Fix

Add to `hermes_cli/tui/tte_runner.py` (after `_apply_skill_gradient`):

```python
def get_effect_gradient_direction(
    effect_name: str,
    params: dict[str, object] | None = None,
) -> str:
    """Return the final_gradient_direction name for *effect_name*.

    Instantiates the effect, applies *params*, and reads the direction from
    effect_config.  Returns the enum member name ('VERTICAL', 'HORIZONTAL',
    'DIAGONAL', 'RADIAL') or 'DIAGONAL' on any failure.
    """
    import importlib

    spec = resolve_effect(effect_name)
    if spec is None:
        return "DIAGONAL"
    try:
        mod = importlib.import_module(spec[0])
        cls = getattr(mod, spec[1])
    except (ImportError, AttributeError):
        return "DIAGONAL"
    try:
        effect = cls("x")
        color_cls = None
        try:
            color_mod = importlib.import_module("terminaltexteffects.utils.graphics")
            color_cls = getattr(color_mod, "Color")
        except Exception:
            _log.debug("get_effect_gradient_direction: graphics import failed", exc_info=True)
        _apply_effect_params(effect_name, effect, color_cls, params)
        cfg = getattr(effect, "effect_config", None)
        if cfg is None:
            return "DIAGONAL"
        d = getattr(cfg, "final_gradient_direction", None)
        if d is None:
            return "DIAGONAL"
        name = getattr(d, "name", None)
        return name if isinstance(name, str) else "DIAGONAL"
    except Exception:
        _log.debug(
            "get_effect_gradient_direction: failed for %r", effect_name, exc_info=True
        )
        return "DIAGONAL"
```

### Behavior table

| `effect_name` | `params`        | Expected return |
|---------------|-----------------|-----------------|
| `"vhstape"`   | None            | `"VERTICAL"`    |
| `"fireworks"` | None            | `"HORIZONTAL"`  |
| `"swarm"`     | None            | `"HORIZONTAL"`  |
| `"bouncyballs"` | None          | `"DIAGONAL"`    |
| `"matrix"`    | None            | `"RADIAL"`      |
| `"synthgrid"` | None            | `"DIAGONAL"` (no `final_gradient_direction` attr) |
| `"unknown_fx"` | None           | `"DIAGONAL"` (unknown effect) |
| `"beams"`     | `{"final_gradient_direction": "ignored"}` | `"VERTICAL"` (`Direction` enum is not a coercible type; `_coerce_effect_param` raises `ValueError` and skips the setattr, leaving the default `VERTICAL` unchanged) |

### Tests (5)

- `test_vhstape_returns_vertical` — `get_effect_gradient_direction("vhstape")` == `"VERTICAL"`
- `test_fireworks_returns_horizontal` — `get_effect_gradient_direction("fireworks")` == `"HORIZONTAL"`
- `test_bouncyballs_returns_diagonal` — `get_effect_gradient_direction("bouncyballs")` == `"DIAGONAL"`
- `test_unknown_effect_returns_diagonal` — unknown effect name returns `"DIAGONAL"`
- `test_no_direction_attr_returns_diagonal` — monkeypatch `effect_config` without `final_gradient_direction` attr → `"DIAGONAL"`

---

## TTE-SETTLE-H1 — Direction-aware `_hero_ansi_with_stops`

### Problem

`_hero_ansi_with_stops` (`cli.py` ~line 4901) always iterates characters in reading order and
assigns color by `vis_idx / (total - 1)`. For an N-row hero block with `Direction.VERTICAL`
(TTE's most common default), TTE assigns one color per row (all columns in a row identical);
the current character-count approach assigns a unique color per character, producing a
quasi-horizontal gradient that doesn't match what TTE displayed.

```python
# Current — always character-count, mismatches VERTICAL effects
for ch in plain_hero:
    if ch == "\n":
        out.append("\n")
        continue
    t = vis_idx / (total - 1) if total > 1 else 0.0
    ...
    vis_idx += 1
```

### Fix

Add a `direction: str = "DIAGONAL"` parameter to `_hero_ansi_with_stops` and branch on it.

```python
def _hero_ansi_with_stops(
    self,
    plain_hero: str,
    stops: "list[str]",
    direction: str = "DIAGONAL",
) -> str:
    """Return ANSI-colored hero applying multi-stop gradient matching *direction*.

    VERTICAL: all chars in a row share one color; gradient advances row-to-row.
    HORIZONTAL: all chars in a column share one color; gradient advances col-to-col.
    DIAGONAL / RADIAL / default: per-character-index linear gradient (original behaviour).
    """
    from io import StringIO
    from rich.console import Console as _RichConsole
    from rich.text import Text
    from hermes_cli.tui.animation import lerp_color

    if len(stops) < 2:
        return self._hero_ansi_colored(plain_hero)

    n_segs = len(stops) - 1
    out = Text()

    if direction == "VERTICAL":
        lines = plain_hero.split("\n")
        n = len(lines)
        for i, line in enumerate(lines):
            t = i / (n - 1) if n > 1 else 0.0
            seg = min(int(t * n_segs), n_segs - 1)
            color = lerp_color(stops[seg], stops[seg + 1], t * n_segs - seg)
            out.append(line, style=color)
            if i < n - 1:
                out.append("\n")

    elif direction == "HORIZONTAL":
        lines = plain_hero.split("\n")
        max_col = max((len(ln) for ln in lines), default=1)
        for i, line in enumerate(lines):
            for c, ch in enumerate(line):
                t = c / (max_col - 1) if max_col > 1 else 0.0
                seg = min(int(t * n_segs), n_segs - 1)
                color = lerp_color(stops[seg], stops[seg + 1], t * n_segs - seg)
                out.append(ch, style=color)
            if i < len(lines) - 1:
                out.append("\n")

    else:
        # DIAGONAL, RADIAL, unknown — original character-count approach
        visible = [c for c in plain_hero if c != "\n"]
        total = len(visible) or 1
        vis_idx = 0
        for ch in plain_hero:
            if ch == "\n":
                out.append("\n")
                continue
            t = vis_idx / (total - 1) if total > 1 else 0.0
            seg = min(int(t * n_segs), n_segs - 1)
            color = lerp_color(stops[seg], stops[seg + 1], t * n_segs - seg)
            out.append(ch, style=color)
            vis_idx += 1

    buf = StringIO()
    con = _RichConsole(file=buf, force_terminal=True, color_system="truecolor", width=200)
    con.print(out, end="", highlight=False)
    return buf.getvalue()
```

### Behavior table

| `direction` | Hero input  | Expected output |
|-------------|-------------|-----------------|
| `"VERTICAL"` | 3 rows × 5 cols | All chars in row 0 = stops[0] color; row 2 = stops[-1] color |
| `"VERTICAL"` | 1 row | All chars = stops[0] color (t=0.0) |
| `"HORIZONTAL"` | 3 rows × 5 cols | All chars in col 0 = stops[0] color; col 4 = stops[-1] color |
| `"HORIZONTAL"` | Single-char line | Single char = stops[0] (max_col=1 → t=0.0) |
| `"DIAGONAL"` | Same as before | Character-count gradient (backwards compat) |
| `"RADIAL"` | Same as before | Character-count gradient (fallthrough to else) |
| `"DIAGONAL"` | Empty string (`len(stops)<2`) | Delegates to `_hero_ansi_colored` |

### Notes

**Trailing-newline edge case:** `plain_hero.split("\n")` yields a trailing empty string when
`plain_hero` ends with `"\n"` (e.g. `"a\nb\n"` → `["a", "b", ""]`). The VERTICAL and
HORIZONTAL branches append `""` with a gradient color for that phantom row but emit no trailing
`"\n"`. This is safe because downstream `_splice_startup_banner_frame` uses `.splitlines()`,
which absorbs the difference. Tests use hero strings without a trailing newline to avoid
false failures from this benign discrepancy.

### Tests (7)

- `test_vertical_rows_uniform_color` — 3 rows: parse ANSI output, assert chars within each
  row share identical RGB, and row 0 ≠ row 2
- `test_vertical_single_row` — 1-row hero → all chars same color (t=0.0, stops[0])
- `test_horizontal_cols_uniform_color` — 3-row 4-col hero: parse ANSI, assert chars within
  each column share identical RGB, col 0 ≠ col 3
- `test_diagonal_unchanged` — `direction="DIAGONAL"` output equals original
  character-count behavior (compare against reference impl)
- `test_radial_falls_through_to_diagonal` — `direction="RADIAL"` produces same output as
  `direction="DIAGONAL"` (both use char-count else-branch)
- `test_single_stop_delegates` — `stops=["#FFD700"]` (len < 2) → calls
  `_hero_ansi_colored` instead of gradient logic
- `test_vertical_trailing_newline_safe` — hero string ending with `"\n"` (e.g.
  `"abc\ndef\n"`) processed with `direction="VERTICAL"` does not raise and downstream
  `.splitlines()` on the result matches the non-trailing-newline variant

---

## TTE-SETTLE-H2 — Wire direction into settle frame at both call sites

### Problem

`_play_tte_in_output_panel` sets `_settle_stops` correctly but never reads
`final_gradient_direction` from the effect config. Both settle-frame call sites (`cli.py`
~line 5238 in the cache-miss producer, ~line 5352 in the cache-hit background thread) call
`_hero_ansi_with_stops(plain_hero, _settle_stops)` without a `direction` argument, so they
always use `"DIAGONAL"` (the new default), perpetuating the gradient mismatch.

### Fix

**Step 1** — After the `_settle_stops` block (~line 5103), read the direction:

```python
# Gradient direction for the settle frame — must match TTE's final_gradient_direction
# so the settle frame is visually identical to the last animated frame.
try:
    from hermes_cli.tui.tte_runner import get_effect_gradient_direction
    _settle_direction: str = get_effect_gradient_direction(cfg.effect_name, cfg.params)
except Exception:
    logger.debug("TTE: could not read settle direction; falling back to DIAGONAL", exc_info=True)
    _settle_direction = "DIAGONAL"
```

Place this block immediately after the existing `_settle_stops` setup block (the one ending
around line 5103), before the `--- Streaming producer ---` comment block at line 5105.

**Step 2** — Update the cache-miss settle frame (~line 5238):

```python
# Before:
_settle = _process_raw_frame(self._hero_ansi_with_stops(plain_hero, _settle_stops))
# After:
_settle = _process_raw_frame(
    self._hero_ansi_with_stops(plain_hero, _settle_stops, _settle_direction)
)
```

**Step 3** — Update the cache-hit settle frame (~line 5352):

```python
# Before:
anim_frames.append(_process_raw_frame(self._hero_ansi_with_stops(plain_hero, _settle_stops)))
# After:
anim_frames.append(_process_raw_frame(
    self._hero_ansi_with_stops(plain_hero, _settle_stops, _settle_direction)
))
```

### Behavior table

| Effect       | Direction read | Settle frame coloring |
|--------------|----------------|-----------------------|
| `vhstape`    | `VERTICAL`     | Per-row gradient; matches TTE's VERTICAL mapping |
| `fireworks`  | `HORIZONTAL`   | Per-column gradient; matches TTE's HORIZONTAL mapping |
| `bouncyballs`| `DIAGONAL`     | Char-count; matches prior behavior |
| `matrix`     | `RADIAL`       | Char-count (RADIAL → else-branch); acceptable approximation |
| `synthgrid`  | `DIAGONAL`     | Char-count (no direction attr); same as before |
| Any, exception in `get_effect_gradient_direction` | `DIAGONAL` | Char-count fallback; no regression |

### Tests (3)

- `test_settle_direction_extracted_for_vhstape` — mock `get_effect_gradient_direction` to
  return `"VERTICAL"`; mock `_hero_ansi_with_stops` to capture kwargs; run
  `_play_tte_in_output_panel` (mocked app/widget); assert `_hero_ansi_with_stops` called
  with `direction="VERTICAL"` at the cache-miss path
- `test_settle_direction_extracted_cache_hit_path` — same but trigger cache-hit branch;
  assert `_hero_ansi_with_stops` called with `direction="VERTICAL"`
- `test_settle_direction_falls_back_on_exception` — `get_effect_gradient_direction` raises;
  assert `_hero_ansi_with_stops` called with `direction="DIAGONAL"` (no crash)

---

## Implementation order

1. **TTE-SETTLE-M1** — Add `get_effect_gradient_direction` to `tte_runner.py`. No callers yet;
   pure addition. Unblock H2.
2. **TTE-SETTLE-H1** — Extend `_hero_ansi_with_stops` with `direction` param (default `"DIAGONAL"`
   preserves backward compat). No call-site changes yet; safe to ship alone.
3. **TTE-SETTLE-H2** — Wire both call sites in `_play_tte_in_output_panel`. Depends on M1 and H1.

---

## Test file layout

```python
# tests/tui/test_tte_settle_direction.py

class TestGetEffectGradientDirection:  # 5 tests — tte_runner helper
class TestHeroAnsiWithStopsDirection:  # 7 tests — _hero_ansi_with_stops direction branches
class TestSettleDirectionWiring:       # 3 tests — _play_tte_in_output_panel wires direction
# Total: 15 tests
```

All tests unit-level. `TestGetEffectGradientDirection` requires `terminaltexteffects` installed
(skip with `pytest.importorskip`). `TestHeroAnsiWithStopsDirection` uses a minimal `cli`-like
namespace with `_hero_ansi_colored` stubbed. `TestSettleDirectionWiring` patches
`get_effect_gradient_direction`, `_hero_ansi_with_stops`, `iter_frames`, and the Textual app
refs — no full TUI run.
