# ThinkingWidget Gradient + Randomized Animation Pools Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** ThinkingWidget follow-up after
`2026-04-22-thinking-widget-redesign-spec.md`
**Test file:** `tests/tui/test_thinking_widget_v2.py`,
`tests/tui/test_agent_running_ux.py`
**Estimated tests:** 18

---

## Summary

This spec fixes the current spinner-gradient regression in the input area,
adds an actual animated color gradient to the braille surface inside
`ThinkingWidget`, and extends the `tui.thinking.*` config contract so the
short-wait and long-wait engine/effect selections can each be configured as
either a single value or a list of values chosen once at random per phase.
The implementation must remain backward-compatible with existing scalar config
values and existing `activate(engine=..., effect=...)` call sites. The
implementation must also stay cheap on the event loop: no per-tick config
reads, no per-tick whitelist scans, no per-tick random selection, and no
avoidable rich-text rebuilds for unchanged spinner states.

---

## Performance guardrails

The implementation must satisfy these efficiency rules across all issues:

- Read and normalize `tui.thinking.*` config once per widget activation cycle,
  not once per tick.
- Validate engine/effect pools once per phase transition, cache the resulting
  lists, and pick at most one random value per phase.
- Reuse cached parsed colors or pre-parsed RGB tuples where practical; do not
  repeatedly hex-parse the same skin colors inside inner per-character loops.
- Do not allocate animated rich placeholder content for `HermesInput`; the
  running spinner must render on `#spinner-overlay`.
- Avoid overlay updates when the effective spinner text and shimmer frame are
  unchanged.
- Keep all animation work bounded to visible rows and visible columns only; do
  not colorize off-screen or fully padded tails.
- Preserve the existing low-overhead shape of `ThinkingWidget`: one parent
  timer, no new child timers, no background workers, and no per-frame logging
  on success paths.
- New logging for invalid config entries must be DEBUG-only and emitted once
  per normalization pass, not on every tick.

---

## TW-G1 — Move input spinner shimmer off `TextArea.placeholder`

### Problem

The input-area spinner shimmer is built correctly in
`hermes_cli/tui/services/spinner.py:73-94`, but it is written into
`inp.placeholder` as rich `Content`. Textual's `TextArea` placeholder render
path re-stylizes the whole placeholder with the `text-area--placeholder`
visual style, flattening the per-character shimmer colors:

- `hermes_cli/tui/services/spinner.py:82-89`
- `/home/xush/miniconda3/lib/python3.13/site-packages/textual/widgets/_text_area.py:1213-1220`

Current behavior:

```python
shimmer = shimmer_text(...)
inp.placeholder = Content.from_rich_text(shimmer)
```

Textual later does:

```python
content = placeholder_lines[y].stylize(style)
```

This means the animated gradient cannot survive on the placeholder path. The
current code also forces `#spinner-overlay` hidden on every tick, even though
that surface already exists specifically to render transient spinner content:

```python
overlay.display = False
```

### Fix

Stop rendering animated spinner text through `HermesInput.placeholder`. Use
`#spinner-overlay` as the only animated surface for the running spinner.

Required changes:

```python
# spinner.py
overlay.display = bool(spinner_display)
overlay.update(Content.from_rich_text(shimmer))
inp.placeholder = getattr(inp, "_idle_placeholder", "")
```

Implementation requirements:

- `tick_spinner()` must update `#spinner-overlay` instead of
  `inp.placeholder` when animation is enabled.
- `HermesInput.placeholder` must stay plain, static microcopy owned by
  `HermesInput._refresh_placeholder()`.
- When animations are disabled, `#spinner-overlay` may render plain text
  without shimmer, but it still owns the running spinner surface.
- On idle / turn-end / command-end, `#spinner-overlay` must be hidden and
  cleared.
- Existing app-level cleanup in `app.py` that hides `#spinner-overlay` at turn
  end remains valid and should not fight the new path.
- No behavior may regress for static placeholders such as reverse search,
  bash mode, completion help, or error-state placeholder text.
- Cache the last rendered overlay payload. If the computed plain spinner text
  and shimmer tick output are identical to the previous frame, skip `update()`
  to avoid unnecessary layout / repaint churn.
- Keep overlay rendering on the existing spinner tick path. Do not introduce a
  second timer or a separate overlay animation loop.

### Behavior table

These cases define the required runtime behavior for the overlay-driven spinner
path.

| Input | Condition | Expected |
|-------|-----------|----------|
| Agent running, animations on | Spinner label non-empty | Overlay visible with animated rich gradient; `HermesInput.placeholder` stays idle/static |
| Agent running, animations off | Spinner label non-empty | Overlay visible with plain spinner text; no shimmer attempt |
| Agent idle | No spinner text | Overlay hidden and empty; placeholder owned by `HermesInput._refresh_placeholder()` |
| Reverse search / bash / error mode | Any spinner state change | Placeholder microcopy remains correct after overlay clears |

### Tests (6)

These tests pin the non-regression and repaint-avoidance requirements for the
input spinner path.

- `test_tick_spinner_renders_on_overlay_not_placeholder` — asserts
  `#spinner-overlay` is shown, receives the animated `Content`, and
  `inp.placeholder` remains the plain idle placeholder string rather than rich
  spinner content.
- `test_tick_spinner_overlay_hides_when_idle` — asserts idle tick hides and
  clears the overlay, with `overlay.display is False` and overlay content reset
  to empty.
- `test_tick_spinner_plain_overlay_when_animations_disabled` — asserts plain
  overlay text path is used when `_animations_enabled` is false, with no
  shimmer helper call and no rich per-character styling payload.
- `test_tick_spinner_preserves_idle_placeholder_contract` — asserts the input
  placeholder still comes from `_idle_placeholder` after spinner cleanup and
  after mode-specific placeholder refreshes.
- `test_tick_spinner_no_longer_forces_overlay_hidden_each_tick` — guards the
  regression by checking active spinner ticks keep `overlay.display is True`
  whenever spinner text is non-empty.
- `test_tick_spinner_skips_overlay_update_when_frame_unchanged` — asserts the
  overlay is not redundantly updated when the effective rendered frame is
  unchanged, for example by asserting `overlay.update` call count does not
  increase across identical consecutive frames.

---

## TW-G2 — Add a real animated gradient to `_AnimSurface`

### Problem

The actual braille spinner inside `ThinkingWidget` does not render a gradient.
`_AnimSurface.render_line()` currently paints the entire row with one style:

- `hermes_cli/tui/widgets/thinking.py:207-223`

Current behavior:

```python
text = Text(raw, style=f"dim {self._accent_hex}", no_wrap=True, overflow="ellipsis")
```

That produces a monochrome braille surface. The only color animation today is
on the label line, not on the braille surface.

### Fix

Render the braille rows as per-character segments with a traveling gradient.
The gradient must be visible in the actual braille cells, not only the label.

Required changes:

```python
def _render_gradient_line(raw: str, tick: int, dim_hex: str, peak_hex: str) -> Strip:
    # Preserve spaces, color visible braille cells individually, and offset
    # the wave by row index so multi-row modes do not pulse in lockstep.
```

Implementation requirements:

- Add dedicated color inputs for the braille surface:
  `thinking-spinner-dim` and `thinking-spinner-peak`.
- Declare those vars in `hermes_cli/tui/theme_manager.py` defaults and in
  `hermes_cli/tui/hermes.tcss` so `get_css_variables()` can resolve them.
- `_refresh_colors()` must read those vars with fallback to sane defaults if a
  skin does not override them.
- `_AnimSurface.render_line()` must build `Segment`s directly so each visible
  braille character gets its own color.
- The gradient must animate over time. It is not enough to apply a static
  left-to-right ramp.
- Space padding may remain unstyled or use the dim color, but it must not
  create bright bars in the empty tail of short lines.
- Row phase must be offset by `y` so DEEP mode does not look like four
  identical copies of the same wave.
- Pre-parse and cache the dim/peak RGB tuples outside the per-character loop.
  The render path must not re-run hex parsing for every cell on every frame.
- The per-line gradient helper must operate in a single pass over visible
  characters and build `Segment`s directly. Do not materialize multiple full
  intermediate `Text` objects per row.
- If a rendered row is entirely blank/padding, fast-path to a plain blank
  `Strip` without running gradient math.

### Behavior table

These cases define the required visual and fallback behavior for the braille
surface gradient.

| Input | Condition | Expected |
|-------|-----------|----------|
| COMPACT / DEFAULT / DEEP mode | Visible braille cells present | Adjacent cells show different colors from dim→peak across the traveling wave |
| Same frame, padding spaces | Right-side pad only | No bright trailing stripe in the empty pad region |
| Reduced motion / LINE mode | No anim surface mounted | No braille gradient path runs |
| Skin missing new vars | Defaults used | Gradient still renders with fallback colors |

### Tests (6)

These tests pin both the visible gradient output and the cheap-path rendering
requirements for `_AnimSurface`.

- `test_anim_surface_render_line_uses_multiple_segment_colors` — asserts one
  rendered line contains more than one foreground color for visible braille
  cells in the same frame.
- `test_anim_surface_padding_does_not_get_peak_highlight` — asserts padded
  space tail does not inherit the brightest wave color, with trailing padding
  segments either unstyled or dim-only.
- `test_thinking_refresh_colors_reads_spinner_gradient_vars` — asserts
  `thinking-spinner-dim` / `thinking-spinner-peak` are loaded when present and
  cached into the widget's parsed color state.
- `test_thinking_refresh_colors_falls_back_when_spinner_gradient_vars_missing`
  — asserts fallback colors remain valid and produce parseable dim/peak values.
- `test_anim_surface_row_phase_offset_changes_row_wave` — asserts adjacent
  rows do not receive identical color sequences for the same tick when the raw
  visible cells match.
- `test_anim_surface_blank_row_fast_path_skips_gradient_work` — asserts blank
  rows return the cheap blank-strip path, for example by asserting the gradient
  interpolation helper is not called for all-space input.

---

## TW-G3 — Support randomized short/long-wait engine and effect pools

### Problem

`ThinkingWidget` currently supports only scalar engine/effect config values:

- `hermes_cli/tui/widgets/thinking.py:312-320`
- `hermes_cli/tui/widgets/thinking.py:373-383`
- `hermes_cli/tui/widgets/thinking.py:418-441`
- `hermes_cli/tui/widgets/thinking.py:669-687`

Current config contract:

```python
thinking.get("engine", "dna")
thinking.get("effect", "breathe")
thinking.get("long_wait_engine", "wave_function")
thinking.get("long_wait_effect", "shimmer")
```

That means:

- users cannot define a pool for short-wait selection,
- users cannot define a pool for long-wait selection,
- long-wait engine/effect are deterministic singletons only, and
- tests cannot isolate the pick timing because no dedicated normalization/pick
  helper exists.

### Fix

Each of `engine`, `effect`, `long_wait_engine`, and `long_wait_effect` must
accept either a scalar string or a list of strings. Scalars remain backward
compatible; lists become validated pools. One validated choice is picked at
random once per phase.

Required config contract:

```yaml
tui:
  thinking:
    engine: [dna, aurora_ribbon, wave_function]
    effect: [breathe, glow_settle]
    long_wait_engine: [wave_function, neural_pulse]
    long_wait_effect: [shimmer, cosmic]
```

Backward-compatible scalar form stays valid:

```yaml
tui:
  thinking:
    engine: dna
    effect: breathe
    long_wait_engine: wave_function
    long_wait_effect: shimmer
```

Implementation requirements:

- Add a normalization helper that converts scalar-or-list config values into a
  non-empty validated pool.
- Invalid entries must be dropped with DEBUG logging. If all entries are
  invalid, the helper must fall back to the existing default singleton.
- `activate(engine=..., effect=...)` explicit args remain scalar overrides for
  the short-wait phase and must bypass random pool selection for that phase.
- Short-wait engine/effect are picked once in `activate()`.
- Long-wait engine/effect are picked once at the `WORKING -> LONG_WAIT`
  transition.
- No rerolling per tick, per redraw, or per `set_mode()` call.
- Mode-aware engine validation still applies. Deep-only engines in a
  small-mode pool must be dropped for that activation.
- Effect validation still uses the static-safe whitelist.
- Normalized pools must be stored on the widget instance after config load so
  `_tick()` only consumes already-resolved values.
- Random selection must use the normalized pool length only once per phase.
  Do not re-shuffle or re-sample from the same pool during steady-state ticks.
- Validation for scalar config values must share the same normalization code as
  list values so the implementation has one hot-path-free contract surface.

### Behavior table

These cases define the required normalization, fallback, and pick-timing
behavior for randomized engine and effect pools.

| Input | Condition | Expected |
|-------|-----------|----------|
| `engine: "dna"` | Scalar config | Pool normalizes to `["dna"]`; pick is deterministic |
| `engine: ["dna", "wave"]` | Both valid for current mode | One value chosen once at activate |
| `engine: ["vortex", "dna"]` | COMPACT mode | `vortex` dropped; `dna` remains |
| `long_wait_effect: ["shimmer", "cosmic"]` | Long-wait entry | One value chosen once at long-wait transition |
| `effect: ["bad_key"]` | All invalid | Fallback to `["breathe"]` with DEBUG log |

### Tests (6)

These tests pin the one-pick-per-phase contract and guard against hot-path
revalidation or rerandomization.

- `test_load_config_accepts_scalar_or_list_for_short_and_long_wait_fields` —
  asserts normalization accepts both shapes and always returns a non-empty
  validated pool.
- `test_short_wait_choice_picked_once_on_activate` — asserts random selection
  happens once and remains stable across subsequent ticks, with no additional
  `random.choice` call after `activate()`.
- `test_long_wait_choice_picked_once_on_transition` — asserts the long-wait
  reroll happens only at the transition edge, with exactly one new pick when
  entering `LONG_WAIT` and none on later long-wait ticks.
- `test_mode_validation_drops_deep_only_engines_from_small_mode_pool` —
  asserts invalid-for-mode entries are removed before picking and never appear
  in the cached normalized pool for that activation.
- `test_explicit_activate_engine_effect_bypass_pool_randomization` — asserts
  explicit `activate()` args override configured pools for the short phase, and
  the random picker is not consulted for those overridden fields.
- `test_tick_does_not_revalidate_or_rerandomize_cached_pools` — asserts
  steady-state `_tick()` consumes cached choices rather than re-running pool
  normalization, for example by asserting neither the normalization helper nor
  the random picker is called during repeated steady-state ticks.

---

## Implementation order

Apply the work in this sequence so rendering-surface fixes land before the new
gradient and pool-selection behavior that build on them.

1. `TW-G1` first — move the input spinner off the placeholder path so the
   current gradient regression is fixed at the correct rendering layer.
2. `TW-G2` second — add the real braille-surface gradient and its skin vars
   after the input spinner path is stable.
3. `TW-G3` third — extend config normalization and random-pick timing after
   the rendering behavior is nailed down, because the new pools depend on the
   same validation logic used by the gradient-enabled surface.

---

## Test file layout

Place the targeted tests in the existing TUI files below so the implementation
stays aligned with the repo's test-sharding guidance.

```python
# tests/tui/test_agent_running_ux.py

def test_tick_spinner_renders_on_overlay_not_placeholder(): ...
def test_tick_spinner_overlay_hides_when_idle(): ...
def test_tick_spinner_plain_overlay_when_animations_disabled(): ...
def test_tick_spinner_preserves_idle_placeholder_contract(): ...
def test_tick_spinner_no_longer_forces_overlay_hidden_each_tick(): ...
def test_tick_spinner_skips_overlay_update_when_frame_unchanged(): ...


# tests/tui/test_thinking_widget_v2.py

def test_anim_surface_render_line_uses_multiple_segment_colors(): ...
def test_anim_surface_padding_does_not_get_peak_highlight(): ...
def test_thinking_refresh_colors_reads_spinner_gradient_vars(): ...
def test_thinking_refresh_colors_falls_back_when_spinner_gradient_vars_missing(): ...
def test_anim_surface_row_phase_offset_changes_row_wave(): ...
def test_anim_surface_blank_row_fast_path_skips_gradient_work(): ...
def test_load_config_accepts_scalar_or_list_for_short_and_long_wait_fields(): ...
def test_short_wait_choice_picked_once_on_activate(): ...
def test_long_wait_choice_picked_once_on_transition(): ...
def test_mode_validation_drops_deep_only_engines_from_small_mode_pool(): ...
def test_explicit_activate_engine_effect_bypass_pool_randomization(): ...
def test_tick_does_not_revalidate_or_rerandomize_cached_pools(): ...
```

All tests must stay targeted. Widget tests that do not need a live DOM should
use `__new__`, `SimpleNamespace`, `PropertyMock`, and direct helper calls.
Mounted tests should use the minimal app harnesses already used by
`test_thinking_widget_v2.py` and `test_agent_running_ux.py`.
