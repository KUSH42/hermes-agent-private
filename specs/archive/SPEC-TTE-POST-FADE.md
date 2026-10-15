# TTE Startup — Post-TTE Gradient Fade-In

**Status:** IMPLEMENTED
**Priority:** P1
**Depends on:** SPEC-TTE-SETTLE-DIRECTION (implemented)
**Goal:** After the TTE startup animation ends, the gradient settle frame fades in over ~420 ms at whatever FPS the TTE animation uses, instead of appearing in a single cut.

---

## Problem

The current settle-frame mechanism (SPEC-TTE-SETTLE-DIRECTION) eliminates the hard *color* snap by matching the settle frame's gradient direction to TTE's `final_gradient_direction`. However, the transition from TTE's final animated frame to the static gradient settle is still a **single-frame cut**: TTE noise → instant static gradient.

For effects like `vhstape` whose closing frames are chaotic (glitch/noise), the cut lands abruptly. The user experiences: rapid VHS noise → hard stop → static gold hero. A smooth fade-in over N frames makes the landing feel intentional.

---

## Goals

1. After the last TTE frame, insert `_POST_FADE_FRAMES` (= 10) frames that ramp the gradient settle from dimmed → full brightness.
2. Final frame of the fade ramp equals the existing full-brightness settle frame — no behavior regression for effects that already look clean.
3. Both the cache-miss producer path and the cache-hit background-thread path produce identical ramp sequences.
4. Skin background color is used as the ramp start point so the fade is contextually correct (avoids pure-black for non-dark themes).
5. `_hero_ansi_with_stops_at(plain_hero, stops, direction, t, bg)` is a standalone method that can be unit-tested without mocking the animation loop.

---

## Non-Goals

- Cross-fade / pixel-blend between actual TTE frame output and gradient (requires ANSI mixing, complex and out of scope).
- Configurable per-skin `post_fade_frames` knob (can add later; constant is sufficient).
- Any change to the logo TTE settle frame (separate widget, separate code path).

---

## Design

### Derived frame count

```python
# Add immediately after the DISPLAY_FPS assignment (~line 5253).
# max(2, ...) guarantees at least a start frame + full-brightness frame on any FPS.
_POST_FADE_FRAMES = max(2, round(DISPLAY_FPS * 0.42))
# Examples: 24 fps → 10, 30 fps → 13, 60 fps → 25
```

`DISPLAY_FPS` is already resolved at this point as `min(_tc.MAX_FPS, max(1, cfg.fps))`, so no new imports are needed. Place `_POST_FADE_FRAMES` immediately after the `DISPLAY_FPS` line so it is in scope before both ramp loops.

### New method: `_hero_ansi_with_stops_at`

```python
def _hero_ansi_with_stops_at(
    self,
    plain_hero: str,
    stops: list[str],
    direction: str,
    t: float,
    bg: str = "#1e1e1e",
) -> str:
    """Return gradient hero ANSI at brightness t ∈ [0, 1].

    t=0 → every stop color is bg (invisible on dark bg).
    t=1 → full gradient stops (identical to _hero_ansi_with_stops).
    Intermediate t linearly lerps each stop from bg toward its target.

    Note: the fade ramp loop calls this with t = (i+1)/N, so t never
    reaches 0 in practice — the first frame is at 1/N brightness, not
    fully dark. This is intentional: a t=0 frame (pitch black) would
    appear as a glitch flash before the fade begins.
    """
    from hermes_cli.tui.animation import lerp_color
    dimmed = [lerp_color(bg, s, t) for s in stops]
    return self._hero_ansi_with_stops(plain_hero, dimmed, direction)
```

`lerp_color` is already imported inside `_hero_ansi_with_stops`; the new method delegates to it so the gradient logic stays in one place. Edge cases (`len(stops) < 2`) are handled by the delegated `_hero_ansi_with_stops` call, not by this method directly.

### Fade ramp in producer finally block (cache-miss path)

Replace the single settle-frame append in the `finally:` block of the `_produce` thread:

```python
# OLD
try:
    _settle = _process_raw_frame(
        self._hero_ansi_with_stops(plain_hero, _settle_stops, _settle_direction)
    )
    anim_frames.append(_settle)
except Exception:
    logger.debug("TTE: gradient settle frame failed", exc_info=True)

# NEW
try:
    for _fi in range(_POST_FADE_FRAMES):
        _t = (_fi + 1) / _POST_FADE_FRAMES
        _fade = _process_raw_frame(
            self._hero_ansi_with_stops_at(plain_hero, _settle_stops, _settle_direction, _t, _settle_bg)
        )
        anim_frames.append(_fade)
except Exception:
    logger.debug("TTE: gradient fade frames failed", exc_info=True)
```

The last iteration (`_fi = _POST_FADE_FRAMES - 1`, `_t = 1.0`) produces the full-brightness gradient — identical to the old single settle frame.

**Exception semantics:** The single try/except spans the full loop body (one exception handler for all iterations, not one per iteration). If iteration K raises: iterations 1..K-1 frames are already in `anim_frames` and are kept; iterations K+1..N are skipped. If iteration 1 raises: zero frames appended. Partial completion is acceptable — the playback loop exhausts whatever frames were successfully appended and stops.

### Fade ramp in `_process_remaining_cache_frames` (cache-hit path)

Replace the single settle-frame append inside `_process_remaining_cache_frames`:

```python
# OLD
try:
    anim_frames.append(_process_raw_frame(
        self._hero_ansi_with_stops(plain_hero, _settle_stops, _settle_direction),
        _get_logo_frame_at(_cap),
    ))
except Exception:
    logger.debug("TTE cache: gradient settle frame failed", exc_info=True)

# NEW
try:
    for _fi in range(_POST_FADE_FRAMES):
        _t = (_fi + 1) / _POST_FADE_FRAMES
        anim_frames.append(_process_raw_frame(
            self._hero_ansi_with_stops_at(
                plain_hero, _settle_stops, _settle_direction, _t, _settle_bg
            ),
            _get_logo_frame_at(_cap),  # _cap is the boundary between cached TTE frames and the settle region; logo compositing is already complete at this point, so all fade frames reuse the same frozen logo frame
        ))
except Exception:
    logger.debug("TTE cache: gradient fade frames failed", exc_info=True)
```

### `_settle_bg` — skin background color

Immediately after the `_settle_direction` block, resolve the skin background:

```python
try:
    _settle_bg: str = (
        get_active_skin().get_color("background", "#1e1e1e") or "#1e1e1e"
    )
except Exception:
    _settle_bg = "#1e1e1e"
```

`get_active_skin` is imported inside a try/except block in `_play_tte_in_output_panel` (not at the function top); the nearest equivalent is the `get_effect_gradient_direction` try/except that resolves `_settle_direction`. The new `_settle_bg` resolution follows the same pattern — `get_active_skin()` is called inside its own try/except, so no additional import site is needed. The hermes skin defines `background: '#1E1E1E'`; skins that do not define `background` will fall back to `"#1e1e1e"` via both the `get_color` default and the `or "#1e1e1e"` guard.

**Invariant:** `_settle_bg` is always bound after this block — the `except` branch always assigns it. The ramp loop code relies on this; do not move `_settle_bg` resolution past the ramp insertion point.

**Scope and closure:** `_settle_bg` is resolved in the outer scope of `_play_tte_in_output_panel` at line ~5337 — before both the cache-miss producer and the `_process_remaining_cache_frames` nested function are defined. Both ramp loops therefore have `_settle_bg` in lexical scope. The cache-hit path runs `_process_remaining_cache_frames` in a daemon thread; `_settle_bg` is captured in the closure at definition time and safely readable from that thread without modification.

---

## Design Decisions

| Decision | Chosen | Alternative | Reason |
|---|---|---|---|
| Fade direction | dim → bright | bright → dim | Emergence feel; matches typical post-animation settle |
| Start point | skin `background` color | pure `#000000` | Avoids halo on non-dark themes; uses real bg |
| Frame count | `round(DISPLAY_FPS * 0.42)` | fixed constant or configurable YAML | Scales with actual playback FPS; ~420 ms at any rate |
| t spacing | linear `(i+1)/N` | ease-in-out | Linear is smooth enough; easing adds complexity |
| Last fade frame | full brightness (t=1.0) | separate settle frame | Reuses same code path; no duplication |
| Logo frame composite | pass through `_get_logo_frame_at(_cap)` | none | Keeps logo TTE composite logic intact on cache-hit path |

---

## Files Changed

| File | Change |
|---|---|
| `cli.py` | Add `_hero_ansi_with_stops_at` method; add `_POST_FADE_FRAMES` constant; add `_settle_bg` resolution; replace both settle-frame appends with ramp loops |
| `tests/tui/test_tte_settle_direction.py` | Add new test class `TestPostFadeRamp` (10 tests) |

---

## Implementation Plan

1. **`_hero_ansi_with_stops_at`** — add method to `HermesCLI` immediately below `_hero_ansi_with_stops` (`cli.py` ~line 5134). No callers yet; pure addition. Unblocks steps 2–4.
2. **`_settle_bg` resolution** — add three-line try/except block immediately after the existing `_settle_direction` block (`cli.py` ~line 5336). No downstream effect yet.
3. **`_POST_FADE_FRAMES` derived value** — add `_POST_FADE_FRAMES = max(2, round(DISPLAY_FPS * 0.42))` immediately after the `DISPLAY_FPS` line (`cli.py` ~line 5253).
4. **Cache-miss producer ramp** — replace single settle-frame append in `_produce` finally block with 10-frame ramp loop.
5. **Cache-hit ramp** — replace single settle-frame append in `_process_remaining_cache_frames` with 10-frame ramp loop.

---

## State Changes

No `OrchestratorState` fields affected. All changes are local to `_play_tte_in_output_panel` and its helper methods.

---

## Capabilities Required

None beyond what TTE startup already requires.

---

## Cost Impact

`round(DISPLAY_FPS * 0.42)` extra frames per startup (~10 at 24 fps, ~25 at 60 fps). Each frame is ~1 ms CPU. Total overhead: ~10–25 ms per startup. Negligible.

---

## Error Conditions

| Failure | Handling |
|---|---|
| `lerp_color` raises (malformed stop hex) | Outer try/except in ramp loop catches, logs DEBUG, no frames appended — falls through to static hero |
| `get_active_skin()` raises during `_settle_bg` | try/except falls back to `"#1e1e1e"` |
| `DISPLAY_FPS * 0.42` rounds to 0 | `max(2, ...)` guard ensures at least 2 frames always |

---

## Determinism Impact

None. Fade frames are deterministic given the same `_settle_stops`, `_settle_direction`, `_settle_bg`, and `plain_hero`.

---

## Backward Compatibility

If the ramp loop raises entirely (on its first iteration), the catch block logs at DEBUG and no fade frames are appended. If the loop partially completes before raising, all successfully appended frames are kept and playback resumes from there. In the total-failure case, `_tick` sees `producer_done` set with zero post-TTE frames and stops the timer on the last TTE frame — the same result as a complete ramp exception in SPEC-TTE-SETTLE-DIRECTION. This is an acceptable regression: both the settle frame and the fade ramp are additive features, so losing them under exception is acceptable, not a hard bug.

No config key added; no migration needed.

---

## Test Plan

All tests in `tests/tui/test_tte_settle_direction.py` (existing file), new class `TestPostFadeRamp`.

| Step | Tests | Focus |
|---|---|---|
| `_hero_ansi_with_stops_at` unit | 4 | `t=0` → all bg color; `t=1.0` → identical to `_hero_ansi_with_stops`; `t=0.5` → mid-lerp; `len(stops)<2` → delegates through to `_hero_ansi_colored` (handled inside `_hero_ansi_with_stops`, not by `_hero_ansi_with_stops_at` itself) |
| Cache-miss ramp count | 2 | Mock `_produce` finally path with `DISPLAY_FPS=24`; assert `anim_frames` grows by exactly `round(24 * 0.42) = 10`; assert last frame equals full-brightness result |
| Cache-hit ramp count | 2 | Same as above for `_process_remaining_cache_frames` code path |
| `_settle_bg` fallback | 1 | `get_active_skin()` raises → `_settle_bg == "#1e1e1e"` |
| Ramp exception guard | 1 | `_hero_ansi_with_stops_at` raises → no frames appended, no crash |

**Total: 10 tests**

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| 10 extra frames delays first input response | Low | Low | Ramp runs inside playback loop; first-input event still fires immediately — `_first_input_seen.wait` is post-playback |
| Dark ramp looks like flicker on light themes | Low | Med | `_settle_bg` reads actual skin background; light themes use light bg → ramp is subtle |
| Cache-hit logo composite wrong during ramp | Low | Low | Ramp passes `_get_logo_frame_at(_cap)` — same as old settle; logo is done by then |

---

## Interaction with Other Specs

- **Depends on:** SPEC-TTE-SETTLE-DIRECTION — `_hero_ansi_with_stops` and `_settle_direction` are prereqs.
- **No outbound dependencies.**
