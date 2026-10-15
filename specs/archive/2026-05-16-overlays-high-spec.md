# Overlays — H-1 Gradient/Multi-Color Fade Plumbing Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** H-1, L-2 from `/home/xush/.hermes/audit_2026-05-16_overlays.md`
**Test file:** `tests/tui/test_drawbraille_renderer_fade.py`
**Estimated tests:** 11

---

## Summary

`DrawbrailleRenderer._render_color` in `render_frame` computes a dimmed
`render_color` to encode fade-out, fade-in, and ambient dimming, but only
the single-color branch (`else:` at line 163-167) consumes it. The
`gradient:` branch (147-162) and `_render_multi_color` (169-227) both read
`self._resolved_color` / `self._resolved_color_b` /
`self._resolved_multi_colors` directly, so gradient and multi-color
overlays do not fade — they remain at full chroma during fade-out and
ambient, then snap-hide when `_fade_step` reaches zero. The "Fade-out
already baked into render_color; rotation preserves the dim" comment
(line 142) is wrong for two of the three color modes.

Fix: compute a single `alpha` scalar in the fade-state block, apply that
scalar to every color the three render branches actually consume
(`render_color`, gradient `color_a`/`color_b`, multi-color stop RGBs).
Fold in L-2 (`hue_delta` is local to single/gradient and is silently
ignored by multi-color — narrow its scope so a future reader doesn't
think it's wired through).

This is renderer-internal; no public surface, no concept-doc impact,
no skin contract change. Other overlay LOWs (L-3 `_legacy` dismiss
chain, L-4 `_modal_mixin` broad except) are out of scope — go to
MED-MISC.

---

## H-1 — Gradient and multi-color paths bypass `render_color`

### Problem

`hermes_cli/tui/drawbraille_renderer.py:107-167`

```python
# lines 107-139: render_color carefully dimmed for fade-out / fade-in / ambient
if self._fade_state == "out" and cfg is not None:
    ...
    render_color = "#{:02x}{:02x}{:02x}".format(round(r*a), round(g*a), round(b*a))
elif self._fade_state == "in" and self._fade_step > 0:
    ...
    render_color = lerp_color("#000000", self._resolved_color, alpha)
elif visibility_state == "ambient" and cfg is not None:
    ...
    render_color = "#{:02x}{:02x}{:02x}".format(round(r*a), round(g*a), round(b*a))

# lines 145-162: gradient + multi-color branches IGNORE render_color
if self._resolved_multi_colors:
    return self._render_multi_color(frame_str, t, hue_shift_speed)   # reads self._resolved_multi_colors raw
elif gradient:
    color_a = self._resolved_color                                    # raw, undimmed
    color_b = self._resolved_color_b                                  # raw, undimmed
    ...
```

Symptom: during fade-out and ambient, gradient and multi-color overlays
stay at full chroma until `_fade_step` decrements to zero, at which
point `render_frame` returns `None` and the caller hides the widget.
The user sees a hard snap instead of a fade.

During fade-in, the same bug — gradient/multi-color show full chroma
from frame one instead of ramping from black.

### Fix

Compute a single `alpha` scalar at the same site that currently mutates
`render_color`, then apply `alpha` uniformly in all three color branches
via a helper. `render_color` for the single-color branch remains
correct (computed via the same scalar). Gradient and multi-color branches
multiply their RGB inputs by `alpha` before lerping.

Concretely:

1. In `render_frame`, replace the fade-state block (107-139) so it
   produces `(alpha: float, base_for_fade_in: str | None)` rather than
   only `render_color`. `alpha=1.0` means "no dim".

   - `fade-out`: `alpha = self._fade_step / max(cfg.fade_out_frames, 1)`
   - `fade-in`: `alpha = 1.0 - self._fade_step / max(fade_in_frames, 1)`,
     and the lerp endpoint is `#000000` rather than scalar dim — handle
     this via a flag (`fade_in_active: bool`) so each branch can lerp
     from black instead of multiplying.
   - `ambient`: `alpha = cfg.ambient_alpha`
   - `stable`: `alpha = 1.0`, `fade_in_active = False`

2. Add a private helper:

   ```python
   def _apply_alpha(self, hex_color: str, alpha: float, fade_in: bool) -> str:
       if fade_in:
           return lerp_color("#000000", hex_color, alpha)
       if alpha >= 1.0:
           return hex_color
       r, g, b = _hex_to_rgb(hex_color)
       return "#{:02x}{:02x}{:02x}".format(round(r*alpha), round(g*alpha), round(b*alpha))
   ```

3. Single-color branch (`else:` at 163-167): set
   `render_color = self._apply_alpha(self._resolved_color, alpha, fade_in_active)`
   then apply `_hue_rotate` if `hue_delta`. Equivalent to today's
   behaviour — kept by the same code path to avoid drift.

4. Gradient branch (147-162):

   ```python
   color_a = self._apply_alpha(self._resolved_color, alpha, fade_in_active)
   color_b = self._apply_alpha(self._resolved_color_b, alpha, fade_in_active)
   if hue_delta:
       color_a = _hue_rotate(color_a, hue_delta)
       color_b = _hue_rotate(color_b, hue_delta)
   # then existing rgb_a / rgb_b / lerp_color_rgb loop unchanged
   ```

5. Multi-color branch (`self._render_multi_color`, line 169):
   update call site (line 146) from:

   ```python
   return self._render_multi_color(frame_str, t, hue_shift_speed)
   ```

   to:

   ```python
   return self._render_multi_color(frame_str, t, hue_shift_speed, alpha, fade_in_active)
   ```

   Add `alpha: float` and `fade_in: bool` parameters to the method signature.
   Inside, build `effective_stop_rgbs` once per frame from `stop_rgbs` by
   applying alpha to each tuple:

   ```python
   def _render_multi_color(self, frame_str, t, hue_shift_speed, alpha, fade_in):
       colors = self._resolved_multi_colors
       ...
       stop_rgbs = self._resolved_multi_color_rgbs or [_rgb_cached(c) for c in colors]
       if fade_in:
           # lerp each stop from black toward original by alpha
           stop_rgbs = [tuple(round(ch * alpha) for ch in rgb) for rgb in stop_rgbs]
       elif alpha < 1.0:
           stop_rgbs = [tuple(round(ch * alpha) for ch in rgb) for rgb in stop_rgbs]
       # rest of method unchanged, but use the local stop_rgbs and
       # update the n_stops==1 fast path:
       #   hex_c = colors[0]  → hex_c = "#%02x%02x%02x" % stop_rgbs[0]
   ```

   Notes:
   - `n_stops == 1` fast path currently returns `colors[0]` (raw hex);
     update it to render from the (already-dimmed) `stop_rgbs[0]` tuple.
   - `fade_in` and `alpha < 1.0` produce identical math here
     (lerp from black == scalar multiply for the black→x case), so
     a single branch is fine. Keeping both signals lets the caller
     stay symmetric with the single-color path.

6. Update the line-142 comment to describe the new contract:
   "Hue-shift applied AFTER alpha; rotation preserves the dim because
   `_hue_rotate` rotates in HSV without changing value when V is
   already scaled."

7. L-2 fold-in: move `hue_delta = (...) % 1.0 if ... else 0.0` out of
   the unconditional pre-branch line and into the two branches that
   read it (single-color + gradient). `_render_multi_color` already
   recomputes drift via `math.sin(t * hue_shift_speed)`; it does not
   read `hue_delta`. Drop the dead-on-multi-color computation.

### Behavior table

`alpha` is the scalar applied to every color stop. `expected` describes
visible chroma at mid-fade (alpha=0.5) for a `#ff0000` (full red) seed,
relative to the same overlay at `alpha=1.0`.

| State          | Mode         | alpha source                                | Expected chroma at mid-fade | Today's bug         |
|----------------|--------------|---------------------------------------------|-----------------------------|---------------------|
| fade-out       | single       | `fade_step / fade_out_frames`               | ~half (e.g. `#7f0000`)      | already correct     |
| fade-out       | gradient     | same                                        | ~half on both endpoints     | full chroma (bug)   |
| fade-out       | multi-color  | same                                        | ~half on every stop         | full chroma (bug)   |
| fade-in        | single       | `1.0 - fade_step / fade_in_frames`          | lerp from black             | already correct     |
| fade-in        | gradient     | same                                        | lerp from black, both stops | full chroma (bug)   |
| fade-in        | multi-color  | same                                        | lerp from black, every stop | full chroma (bug)   |
| ambient        | single       | `cfg.ambient_alpha`                         | dimmed by ambient_alpha     | already correct     |
| ambient        | gradient     | same                                        | dimmed by ambient_alpha     | full chroma (bug)   |
| ambient        | multi-color  | same                                        | dimmed by ambient_alpha     | full chroma (bug)   |
| stable         | any          | 1.0                                         | unchanged                   | already correct     |

All nine non-stable cells must satisfy: the rendered RGB values are
strictly less than the resolved `_resolved_color*` RGB values when
`alpha < 1.0` (mid-fade).

### Tests (11)

All tests construct `DrawbrailleRenderer` directly, set
`_resolved_color`, `_resolved_color_b`, `_resolved_multi_colors`,
`_resolved_multi_color_rgbs` by hand, and stub a minimal
`DrawbrailleOverlayCfg`-shaped `SimpleNamespace`. No mounted app.

Helper: `_max_rgb(text: Text) -> tuple[int,int,int]` parses the rendered
Text spans and returns the channel-wise max RGB across all styles.
A tween is asserted by checking `_max_rgb` at successive `_fade_step`
values strictly decreases (fade-out) or strictly increases (fade-in).

`TestFadeOutSingleColor`
- `test_fade_out_single_color_dims_each_step` — already-passing
  regression: 3-frame fade-out on `#ff0000` produces strictly
  decreasing R channel; final frame returns `None`. Anchors that the
  single-color path is unchanged by the refactor.

`TestFadeOutGradient`
- `test_fade_out_gradient_dims_both_endpoints` — gradient on
  `#ff0000` / `#0000ff`: at `_fade_step=2` (alpha=0.66), red max < 255
  and blue max < 255; at `_fade_step=1` (alpha=0.33), red max
  smaller still and blue max smaller still.

`TestFadeOutMultiColor`
- `test_fade_out_multi_color_dims_every_stop` — three stops
  `["#ff0000", "#00ff00", "#0000ff"]` over a 10-char-wide frame:
  mid-fade run has R_max < 255 AND G_max < 255 AND B_max < 255,
  none of the three stops are at full chroma.

`TestFadeInSingleColor`
- `test_fade_in_single_color_ramps_from_black` — 3-frame fade-in
  from `#ff0000`: frame 1 ~black-dominant (max R < 128), frame 3 at
  full red. Regression for existing path.

`TestFadeInGradient`
- `test_fade_in_gradient_ramps_both_endpoints` — gradient
  `#ff0000` / `#0000ff` with `_fade_state="in"`, `_fade_step` at
  initial value: R_max + B_max each strictly less than they are at
  `_fade_step=0` (stable). Asserts both endpoints lerp from black.

`TestFadeInMultiColor`
- `test_fade_in_multi_color_ramps_every_stop` — three stops; at
  mid-fade-in, each of R_max, G_max, B_max is strictly less than
  stable-state values.

`TestAmbientSingleColor`
- `test_ambient_single_color_uses_ambient_alpha` — visibility
  `"ambient"`, `cfg.ambient_alpha=0.4`, color `#ff0000`: rendered R
  ≈ round(255 * 0.4) = 102. Regression for existing path.

`TestAmbientGradient`
- `test_ambient_gradient_uses_ambient_alpha` — ambient on a red→blue
  gradient with `ambient_alpha=0.4`: R_max ≈ 102 and B_max ≈ 102.

`TestAmbientMultiColor`
- `test_ambient_multi_color_uses_ambient_alpha` — ambient on three
  stops with `ambient_alpha=0.4`: each channel's max ≈ round(255 * 0.4)
  rather than 255.

`TestStableFullChroma`
- `test_stable_state_full_chroma_all_modes` — `_fade_state="stable"`,
  `visibility_state="visible"`: single, gradient, and multi-color all
  render at full chroma (255 in each occupied channel). Guards against
  the fix accidentally dimming the stable path.

`TestHueDeltaScope` (L-2)
- `test_hue_delta_scoped_to_single_and_gradient` — multi-color render
  with `hue_shift_speed > 0` does not change the gradient drift result
  vs. an equivalent single-rotation comparison; i.e. multi-color's
  output is fully determined by its internal `drift` and is invariant
  to whatever `hue_delta` would compute. Asserted by snapshotting the
  rendered hex spans at two `t` values where `hue_delta` differs but
  `t * hue_shift_speed` is held constant via parameter substitution —
  if multi-color silently consumed `hue_delta`, outputs would differ.

Total: 11 tests.

---

## Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/drawbraille_renderer.py` | H-1: add `_apply_alpha` helper; extract `alpha`/`fade_in_active` locals; wire all three color branches; update `_render_multi_color` signature + call site; L-2: scope `hue_delta` into consuming branches only; update line-142 comment |
| `tests/tui/test_drawbraille_renderer_fade.py` | New test file (11 tests) |

---

## Implementation order

1. Add `_apply_alpha` helper and the `alpha` / `fade_in_active` locals
   in `render_frame`. Wire single-color branch to use them. Verify
   `TestFadeOutSingleColor`, `TestFadeInSingleColor`,
   `TestAmbientSingleColor`, `TestStableFullChroma` (single-mode
   assertions) stay green — no behavior change expected.
2. Wire gradient branch through `_apply_alpha`. Verify
   `TestFadeOutGradient`, `TestFadeInGradient`, `TestAmbientGradient`
   go green.
3. Add `alpha` + `fade_in` parameters to `_render_multi_color`;
   apply scalar to `stop_rgbs` and to the `n_stops==1` fast path.
   Verify `TestFadeOutMultiColor`, `TestFadeInMultiColor`,
   `TestAmbientMultiColor` go green.
4. Move `hue_delta` computation into the two branches that consume it;
   verify `TestHueDeltaScope` green.
5. Update the line-142 comment to reflect the new contract.

Ordering rationale: steps 1-3 are independent per render mode, but the
helper from step 1 is shared, so it lands first. Step 4 (L-2) is
cosmetic and could land in any order; placed last so the H-1 fix lands
atomically.

---

## Test file layout

```python
# tests/tui/test_drawbraille_renderer_fade.py

import types
from rich.text import Text
from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer

def _cfg(fade_out=3, fade_in=3, ambient_alpha=0.4):
    return types.SimpleNamespace(
        fade_out_frames=fade_out,
        fade_in_frames=fade_in,
        ambient_alpha=ambient_alpha,
    )

def _max_rgb(text: Text) -> tuple[int, int, int]:
    """Channel-wise max across all styled spans in text."""
    ...

class TestFadeOutSingleColor: ...     # 1 test
class TestFadeOutGradient: ...        # 1 test
class TestFadeOutMultiColor: ...      # 1 test
class TestFadeInSingleColor: ...      # 1 test
class TestFadeInGradient: ...         # 1 test
class TestFadeInMultiColor: ...       # 1 test
class TestAmbientSingleColor: ...     # 1 test
class TestAmbientGradient: ...        # 1 test
class TestAmbientMultiColor: ...      # 1 test
class TestStableFullChroma: ...       # 1 test
class TestHueDeltaScope: ...          # 1 test (L-2 fold-in)
# Total: 11 tests
```

All tests use `types.SimpleNamespace` for `cfg`. No mounted DOM.
Renderer constructed directly; `_resolved_color*` set by attribute
assignment before calling `render_frame`.
