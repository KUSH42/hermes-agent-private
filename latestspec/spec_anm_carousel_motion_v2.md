# Animation Carousel & Motion Coverage V2 (SPEC-ANM2)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** ANM-H2 (HIGH), ANM-M1..M10 (MED)
**Test file:** `tests/tui/test_animation_carousel_motion_v2.py`
**Estimated tests:** ~16
**Audit:** `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`

---

## ANM2-1 (HIGH) — Carousel honours `PHASE_CATEGORIES["complete"] = []` contract

### Problem

`hermes_cli/tui/anim_engines/registry.py:95` defines `PHASE_CATEGORIES["complete"] = []` with the documented intent *"don't switch engine during fade-out"*. But `anim_orchestrator.py:229-250, 319-332` (`pick_carousel_candidate` and `advance_carousel`) both use:

```python
if cfg.phase_aware_carousel:
    allowed = _PHASE_CATEGORIES.get(phase, [])
    if allowed:
        candidates = [...]
    else:
        candidates = []
...
if not candidates:
    candidates = self._carousel_engines  # full fallback pool
```

Result: when `phase=="complete"`, `allowed=[]` → `candidates=[]` → falls back to full pool → carousel *does* switch on complete, defeating the documented intent.

### Fix

Distinguish "phase explicitly registered as empty" from "unknown phase" by checking
`phase in _PHASE_CATEGORIES` before `.get()`:

```python
# In pick_carousel_candidate (returns str | None):
if cfg.phase_aware_carousel:
    if phase in _PHASE_CATEGORIES:
        allowed = _PHASE_CATEGORIES[phase]
        if not allowed:
            return None  # explicit empty: don't switch during complete
        candidates = [
            k for k in self._carousel_engines
            if _ENGINE_META.get(k, {}).get("category") in allowed
            and k != self._carousel_key
            and k != "sdf_morph"
        ]
    else:
        candidates = self._carousel_engines  # unknown phase: full fallback pool
else:
    candidates = [k for k in self._carousel_engines if k != self._carousel_key and k != "sdf_morph"]
# NOTE: Remove the old "if not candidates: candidates = full pool" fallback block
# (current lines 247-249) — the unknown-phase else branch above replaces it.
# Empty candidates for a known phase with no matching engines returns None at the
# existing "return random.choice(candidates) if candidates else None" guard.

# In advance_carousel (returns bool):
if cfg.phase_aware_carousel:
    if current_phase in _PHASE_CATEGORIES:
        allowed = _PHASE_CATEGORIES[current_phase]
        if not allowed:
            return False  # explicit empty: don't switch during complete
        candidates = [
            k for k in self._carousel_engines
            if _ENGINE_META.get(k, {}).get("category") in allowed
        ]
    else:
        candidates = self._carousel_engines  # unknown phase: full fallback
else:
    candidates = self._carousel_engines
```

### Tests

- `test_carousel_does_not_switch_during_complete_phase`
- `test_carousel_falls_back_on_unknown_phase`
- `test_carousel_filters_by_allowed_categories`

---

## ANM2-2 (MED) — `AssistantNameplate.on_mount` decrypt timer is motion-gated

### Problem

`hermes_cli/tui/widgets/nameplate.py:190-197`. `set_interval(1/30, self._advance)` at on_mount is gated only on `self._effects_enabled` (constructor flag, default True). No `motion.should_animate(_Ch.SHIMMER, _Ti.EXPRESSIVE)` check; `_tick_active_idle` is gated, but startup decrypt + MORPH ticks bypass that. Confirmed gap in `spec_mot_consumers.md` (IMPLEMENTED) coverage.

### Fix

`on_mount` — gate the decrypt/MORPH timer on motion budget before calling `set_interval`:

```python
def on_mount(self) -> None:
    # … existing skin-var / _derive_skin_colors block unchanged …
    if not self._effects_enabled:
        return
    if self.styles.display == "none":
        return
    from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
    _motion = getattr(getattr(self, "app", None), "motion", None)
    if _motion is not None and not _motion.should_animate_widget(self, _Ch.SHIMMER, _Ti.EXPRESSIVE):
        return
    if _motion is not None:
        _motion.register(_Ch.SHIMMER)
    self._init_decrypt()
    self._timer = self.set_interval(1 / 30, self._advance)  # il-timer-exempt: …
    # … existing watch / hooks.register calls unchanged …
```

`on_unmount` — call `motion.unregister` alongside `_stop_all_idle_timers()`:

```python
def on_unmount(self) -> None:
    self._stop_all_idle_timers()
    _motion = getattr(getattr(self, "app", None), "motion", None)
    if _motion is not None:
        from hermes_cli.tui.services.motion import Channel as _Ch
        _motion.unregister(_Ch.SHIMMER)
    # … existing hooks.unregister_owner call unchanged …
```

Runtime toggle — add a `ReducedMotionChanged` message handler so the timer stops or
restarts when the user toggles `/anim reduced` while the widget is live:

```python
from hermes_cli.tui.messages import ReducedMotionChanged

def on_reduced_motion_changed(self, message: ReducedMotionChanged) -> None:
    from hermes_cli.tui.services.motion import Channel as _Ch, Tier as _Ti
    _motion = getattr(getattr(self, "app", None), "motion", None)
    if message.enabled:
        # reduced motion just turned ON — stop running timer and free channel
        self._stop_all_idle_timers()
        if _motion is not None:
            _motion.unregister(_Ch.SHIMMER)
    else:
        # reduced motion just turned OFF — restart if timer never ran or was stopped
        if not self._effects_enabled:
            return
        if self._timer is not None:
            return  # already running
        if _motion is not None and not _motion.should_animate_widget(self, _Ch.SHIMMER, _Ti.EXPRESSIVE):
            return
        if _motion is not None:
            _motion.register(_Ch.SHIMMER)
        self._init_decrypt()
        self._timer = self.set_interval(1 / 30, self._advance)  # il-timer-exempt: …
```

### Tests

- `test_nameplate_decrypt_blocked_by_reduced_motion`
- `test_nameplate_decrypt_registers_shimmer_channel`
- `test_nameplate_decrypt_unregisters_on_unmount`

---

## ANM2-3 (MED) — `tte_runner.run_effect` floors `_frame_rate=0`

### Problem

`hermes_cli/tui/tte_runner.py:429-441`. `tc.frame_rate = max(0, _tc_fr)`. With `_frame_rate=0` (skin default or misconfig), `terminal.print(frame)` blasts stdout at full CPU. `iter_frames` is paced by `TTEWidget.MAX_FPS`; `run_effect` (the suspend-the-TUI path) has no such consumer-side pacing.

### Fix

Replace the single assignment `tc.frame_rate = max(0, _tc_fr)` (inside the existing
`if tc:` block at line 432) with a floor:

```python
if _tc_fr <= 0:
    _tc_fr = 30  # sane floor for run_effect; no consumer pacing unlike iter_frames
    _log.warning("tte_runner.run_effect: frame_rate=0; flooring to 30 fps")
tc.frame_rate = _tc_fr
```

`_tc_fr` is already computed from `params` earlier in `run_effect`; no re-read needed.

### Tests

- `test_run_effect_floors_zero_frame_rate_to_30`
- `test_run_effect_honours_explicit_frame_rate`

---

## ANM2-4 (MED) — `AnimationClock.tick` notifies `_ClockSubscription` on forced eviction

### Problem

`hermes_cli/tui/animation.py:372-388`. After 5 consecutive subscriber failures, `tick()` pops the subscriber from internal dicts but doesn't flag the caller's `_ClockSubscription`. Callers that test "is the timer still subscribed?" via the handle desync — they may double-unregister motion channels.

### Fix

Add `evicted: bool` flag (and an optional callback) on `_ClockSubscription`. On forced
eviction, set `evicted=True` and invoke the callback. `.stop()` becomes a no-op when
`evicted=True`.

`_ClockSubscription.__slots__` must be extended:

```python
__slots__ = ("_clock", "_sub_id", "evicted", "_on_evict")
```

`__init__` initialises `self.evicted = False` and `self._on_evict: Callable | None = None`
(optional — callers set it after construction). `tick()` sets `sub.evicted = True` and
calls `sub._on_evict()` (if not None) before popping the subscriber from the dicts.
`_ClockSubscription` needs a back-reference to itself in `tick()`; store it in a
`sub_id → _ClockSubscription` dict in `AnimationClock` (e.g. `_handles: dict[int,
_ClockSubscription]`) populated by `subscribe()` and cleared by `unsubscribe()`.

### Tests

- `test_clock_subscription_evicted_flag_set_after_5_failures`
- `test_clock_subscription_stop_idempotent_after_eviction`

---

## ANM2-5 (MED) — `CharacterPacer._tick` chars_due off-by-one

### Problem

`hermes_cli/tui/character_pacer.py:142-144`:
```python
elapsed_since_deadline = now - self._next_emit_at
chars_due = max(1, int(elapsed_since_deadline / interval) + 1)
```
With `elapsed == 1.5 * interval`, `chars_due == int(1.5) + 1 == 2`. Schedule keeps drifting one interval ahead per tick.

### Fix

Replace the `+ 1` expression (requires `import math` added to `character_pacer.py`):

```python
chars_due = max(1, math.floor(elapsed_since_deadline / interval) or 1)
```

Semantics: `math.floor(0 / interval) == 0` → `0 or 1 == 1` → `max(1, 1) == 1` (first tick).
`math.floor(1.5 * interval / interval) == 1` → `1 or 1 == 1` → no drift.

### Tests

- `test_character_pacer_emits_one_char_per_interval_at_boundary`
- `test_character_pacer_burst_catchup_capped`

---

## ANM2-6 (MED) — Clamp before `**(1/3)` in `_srgb_to_oklab`

`hermes_cli/tui/animation.py:239-246`. Add `max(0.0, …)` before `** (1/3)`:

```python
l = max(0.0, 0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb) ** (1/3)
m = max(0.0, ...) ** (1/3)
s = max(0.0, ...) ** (1/3)
```

Tests: `test_srgb_to_oklab_handles_fp_negative_epsilon`.

---

## ANM2-7 (MED) — Either migrate or extend `_color_utils.py` retire date

`hermes_cli/tui/_color_utils.py:1` — retire date 2026-06-01. Three files still import
from it:

| File | Line | Symbols imported |
|---|---|---|
| `hermes_cli/tui/drawbraille_renderer.py` | 15 | `_resolve_color, _hex_to_rgb, _hue_rotate` |
| `hermes_cli/tui/drawbraille_overlay.py` | 243 | (multiple) |
| `hermes_cli/tui/widgets/thinking.py` | 29 | `_hue_rotate, _lerp_hex` |

All three import sites must be migrated to `color_utils` before `_color_utils.py` is
deleted. Re-export paths: the symbols are already available from
`hermes_cli.tui.color_utils` (the shim re-exports them all with `*` plus explicit
re-exports). Replace each `from hermes_cli.tui._color_utils import …` with
`from hermes_cli.tui.color_utils import …` and then delete `_color_utils.py`.

Or bump the retire date with a documented justification (acceptable if migration is
deferred).

Tests: `test_no_imports_from_underscore_color_utils` (AST sweep).

---

## ANM2-8 (MED) — Vectorise `SDFMorphEngine._mask_to_canvas`

`hermes_cli/tui/sdf_morph.py:193-200, 312-330`. The per-pixel `for x, y in zip(xs.tolist(), ys.tolist()): canvas.set(...)` is the SDF hotspot at 15 fps × O(1500) pixels. Replace with numpy-vectorised mask → braille-byte computation, OR reuse a canvas dict (`canvas.clear()` instead of fresh allocation).

Tests: `test_sdf_morph_per_frame_allocations_below_threshold` (uses `gc.get_objects` count delta).

---

## ANM2-9 (MED) — Cap `CompositeEngine` layer count + persist list-of-rows

`hermes_cli/tui/anim_engines/_composite.py:18-21` chains `_layer_frames(result, f, ...)` which re-splits the string per blend. Either (a) cap layer count at 3 with a warning, (b) refactor `_layer_frames` to consume and emit list-of-rows. Option (b) is the larger refactor; defer to a follow-up unless profiling shows hot path.

Tests: `test_composite_engine_cap_layers_warning`, `test_composite_engine_layer_count_3_no_perf_regression`.

---

## ANM2-10 (MED) — `iter_frames` catches `(ImportError, AttributeError)` symmetrically with `get_effect_gradient_direction`

`hermes_cli/tui/tte_runner.py:136-155`. `iter_frames` (line 147) and `run_effect`
(line 389) both catch only `ImportError` when loading the TTE module/class. A
partially-installed TTE package can raise `AttributeError` on `getattr(mod, spec[1])`
when the class exists in the module list but its definition is broken.

`get_effect_gradient_direction` (line 340) already catches `(ImportError, AttributeError)`
symmetrically. Widen both `iter_frames:147` and `run_effect:389` to match:

```python
except (ImportError, AttributeError):  # il-ex-1-exempt: swallow
```

Tests: `test_iter_frames_handles_attribute_error_in_module_lookup`.

---

## Convergence

After landing this spec:
- New `MotionService.should_animate` consumer site coverage gate (ILMOT-2): AST sweep asserting every widget-level `set_interval`/`set_timer` for `_Ch.SHIMMER`/`_Ch.CURSOR`/`_Ch.PULSE` is preceded by a `should_animate` or `should_animate_widget` check.
- Carousel "complete" phase truly suppresses engine switches.
- TTE / pacer / oklab / color-utils smoke surface clean.

Stop: ≤2 MED + 0 HIGH on the animation surface.
