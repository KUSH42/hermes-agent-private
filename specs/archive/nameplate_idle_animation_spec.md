# Nameplate — Sporadic Idle Beat Animation Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** NA-1 .. NA-3
**Test file:** `tests/tui/test_nameplate.py`
**Estimated tests:** 20

---

## Summary

The nameplate's idle animation currently runs a `BreatheEffect` continuously at 30 fps
(0.75 s period), creating a constant low-level pulse. The user finds this overly active.
This spec replaces the always-on loop with a **sporadic beat model**: the nameplate sits
fully static for a random 30–60 s cooldown, then fires exactly one animation cycle from a
catalogue of three beat types (pulse, shimmer, encrypt→decrypt), then returns to static.
"Auto" mode picks a beat type at random each cycle, giving organic variety without
constant motion.

The change is confined to `AssistantNameplate` in
`hermes_cli/tui/widgets/__init__.py`. No changes to `stream_effects.py`; the existing
`BreatheEffect` / `ShimmerEffect` objects are not used in IDLE state after this spec.

---

## NA-1 — Sporadic beat cadence (timer architecture)

### Problem

`_enter_idle_timer()` (line 1108) sets a 30 fps interval that runs forever in IDLE state,
calling `self._idle_fx.tick_tui()` every frame. Even for a gentle breathe this means
40 repaints/second with nothing changing perceptibly between frames. Between beats the
timer should be stopped entirely.

### Fix

Replace the always-on interval with a **two-phase timer contract** for IDLE state:

**Between-beats phase** — no interval timer is running. A one-shot timer fires after a
random cooldown (default 30–60 s). When it fires, `_start_idle_beat()` is called, which
sets up a 30 fps interval and starts the chosen beat.

**Beat phase** — 30 fps interval running. `_tick_idle_beat()` advances beat-internal
state and returns `True` when the beat is complete. On completion: stop interval, schedule
the next one-shot cooldown.

**New instance vars** (all set in `__init__`):

```python
self._idle_beat_min_s: float = 30.0           # from ctor param
self._idle_beat_max_s: float = 60.0           # from ctor param
self._idle_beat_timer = None                   # one-shot; None between starts
self._idle_beat_tick: int = 0                  # frame counter within current beat
self._idle_beat_type: _NPIdleBeat = _NPIdleBeat.NONE   # which beat is running
self._beat_decrypt_frame: list[_NPChar] = []  # populated by _init_beat(DECRYPT)
```

**Invariant:** `_render_idle_beat(DECRYPT, tick)` is only ever called while
`_idle_beat_type == DECRYPT`, which is only true after `_start_idle_beat()` has called
`_init_beat(DECRYPT)` and before `_tick_idle()` clears it. `_beat_decrypt_frame` is
always non-empty when the DECRYPT render branch executes.

**New enum** (add alongside `_NPState`):

```python
class _NPIdleBeat(enum.Enum):
    NONE    = "none"
    PULSE   = "pulse"
    SHIMMER = "shimmer"
    DECRYPT = "decrypt"
```

**`_enter_idle_timer()` replacement:**

```python
def _enter_idle_timer(self) -> None:
    """Enter static wait; schedule first beat one-shot."""
    self._stop_timer()              # stop any 30fps interval
    self._idle_beat_type = _NPIdleBeat.NONE
    if not self._effects_enabled:
        return
    if self._idle_effect_name == "none":
        return
    self._schedule_next_beat()

def _schedule_next_beat(self) -> None:
    delay = _random.uniform(self._idle_beat_min_s, self._idle_beat_max_s)
    if self._idle_beat_timer is not None:
        self._idle_beat_timer.stop()
    self._idle_beat_timer = self.set_timer(delay, self._start_idle_beat)

def _start_idle_beat(self) -> None:
    self._idle_beat_timer = None
    self._idle_beat_tick = 0
    self._idle_beat_type = self._pick_beat_type()
    self._init_beat(self._idle_beat_type)
    self._set_timer_rate(30)       # start 30fps interval

def _stop_all_idle_timers(self) -> None:
    """Call before leaving IDLE or on unmount."""
    self._stop_timer()
    if self._idle_beat_timer is not None:
        self._idle_beat_timer.stop()
        self._idle_beat_timer = None
    self._idle_beat_type = _NPIdleBeat.NONE
```

**`on_unmount` update:** call `_stop_all_idle_timers()` instead of `_stop_timer()`.

**`_tick_idle()` replacement:**

```python
def _tick_idle(self) -> None:
    if self._idle_beat_type == _NPIdleBeat.NONE:
        return   # static; nothing to advance
    self._idle_beat_tick += 1
    done = self._tick_idle_beat(self._idle_beat_type, self._idle_beat_tick)
    if done:
        self._idle_beat_type = _NPIdleBeat.NONE
        self._stop_timer()
        self._schedule_next_beat()
```

**`render()` in IDLE:** replace existing `_idle_fx.render_tui(...)` branch with:

```python
if self._state == _NPState.IDLE:
    if self._idle_beat_type != _NPIdleBeat.NONE:
        return self._render_idle_beat(self._idle_beat_type, self._idle_beat_tick)
    return Text(self._target_name, style=Style.parse(self._idle_color_hex))
```

### Behavior table

| Phase | Timer state | `refresh()` called? |
|-------|-------------|---------------------|
| Between beats | None running | No (static) |
| Beat in progress | 30 fps interval | Yes |
| `effects_enabled=False` | None | No |
| `idle_effect="none"` | None | No |

### Tests (4)

- `test_idle_no_timer_between_beats` — after entering IDLE, `_timer` is None and
  `_idle_beat_timer` is set; assert no `set_interval` was called
- `test_idle_beat_starts_on_one_shot_fire` — manually call `_start_idle_beat()`; assert
  `_idle_beat_type != NONE` and `_timer` is not None
- `test_idle_beat_done_reschedules` — run `_tick_idle()` until beat finishes; assert
  `_timer` stops and `_idle_beat_timer` is set again
- `test_idle_effects_none_no_timer` — `idle_effect="none"`, enter IDLE; assert both
  timers are None

---

## NA-2 — Beat catalogue (pulse, shimmer, decrypt→restore)

### Problem

No beat types exist in the new model; they must be implemented. Three types are specified
by the user: a single-cycle pulse (dim→bright→dim), a shimmer sweep (L→R bright window),
and an encrypt→decrypt reveal (scramble chars then restore from left).

All beats share a **total duration of 30 ticks (≈1 s at 30 fps)** to keep them snappy.

---

### NA-2a — Pulse beat

One full sine cycle: each character brightness oscillates from `_idle_color_hex` (dim
start) through `_accent_hex` (peak at mid-cycle) back to `_idle_color_hex`.

Phase formula: `φ = 2π × (tick / _BEAT_PULSE_TICKS)`  
Per-char brightness: `w = (sin(φ − i×offset) + 1) / 2` where `offset = π / n`

Beat completes when `tick >= _BEAT_PULSE_TICKS = 30`.

**Render** (`_render_idle_beat` for PULSE):

```python
def _render_beat_pulse(self, tick: int) -> Text:
    t = Text()
    n = max(3, len(self._target_name))
    phase = 2 * math.pi * tick / self._BEAT_PULSE_TICKS
    offset = math.pi / n
    for i, ch in enumerate(self._target_name):
        w = (math.sin(phase - i * offset) + 1.0) / 2.0
        color = _lerp_hex(self._idle_color_hex, self._accent_hex, w)
        t.append(ch, style=Style.parse(color))
    return t
```

Tick handler returns `tick >= _BEAT_PULSE_TICKS`.

---

### NA-2b — Shimmer beat

A bright "window" (visible radius 1.5 chars, full width ≈ 3 chars) sweeps from position -2 to position n+2 over
`_BEAT_SHIMMER_TICKS = 30` ticks. Position of window centre:
`pos = (n + 4) * tick / _BEAT_SHIMMER_TICKS - 2`

Brightness of each char:
```python
dist = abs(i - pos)
w = max(0.0, 1.0 - dist / 1.5)   # falls off linearly within 1.5-char radius
color = _lerp_hex(self._idle_color_hex, self._accent_hex, w)
```

Beat completes when `tick >= _BEAT_SHIMMER_TICKS`.

**Render** (`_render_beat_shimmer`):

```python
def _render_beat_shimmer(self, tick: int) -> Text:
    t = Text()
    n = max(3, len(self._target_name))
    pos = (n + 4) * tick / self._BEAT_SHIMMER_TICKS - 2
    for i, ch in enumerate(self._target_name):
        dist = abs(i - pos)
        w = max(0.0, 1.0 - dist / 1.5)
        color = _lerp_hex(self._idle_color_hex, self._accent_hex, w)
        t.append(ch, style=Style.parse(color))
    return t
```

---

### NA-2c — Encrypt→decrypt beat

Two sub-phases within 30 ticks:

**Scramble phase (ticks 0–9):** all chars replaced with `_random.choice(_NP_POOL)`,
rendered in `_NP_DECRYPT_COLOR`. No per-char locking.

**Resolve phase (ticks 10–29):** chars lock from left to right; at tick `t` (where
`t_rel = t - 10`), char `i` locks when `i <= (n-1) × t_rel / 19`.
Locked chars rendered in `_idle_color_hex`; unlocked still show pool chars in decrypt
color.

**Beat state** (stored on `self` during beat only):

```python
self._beat_decrypt_frame: list[_NPChar]   # copy of frame; reset in _init_beat
```

`_init_beat(DECRYPT)` sets `_beat_decrypt_frame` to a fresh list of `_NPChar` objects
cloned from `_target_name` but with all chars set to `_random.choice(_NP_POOL)`.

Beat completes when all chars are locked. At tick 29 (`t_rel = 19`), the condition
`i <= (n-1) × 19/19 = n-1` is true for every index, so all chars lock and the beat
ends. `_BEAT_DECRYPT_TICKS` is **not** used as a tick-count gate in
`_tick_beat_decrypt` (unlike PULSE/SHIMMER); it is defined only for documentation
symmetry and may be used in tests to bound loop iteration.

---

### `_init_beat`, `_tick_idle_beat`, `_render_idle_beat` dispatch:

All three beat-tick constants and `_BEAT_CATALOGUE` are **class constants** on
`AssistantNameplate` (following the existing `_MORPH_TICKS` pattern). Reference them
with `self.` inside methods.

```python
# inside AssistantNameplate class body, alongside other class constants
_BEAT_PULSE_TICKS    = 30
_BEAT_SHIMMER_TICKS  = 30
_BEAT_DECRYPT_TICKS  = 30   # defined for symmetry; not used as completion gate — see NA-2c
_BEAT_CATALOGUE      = [_NPIdleBeat.PULSE, _NPIdleBeat.SHIMMER, _NPIdleBeat.DECRYPT]

def _init_beat(self, beat: _NPIdleBeat) -> None:
    # PULSE and SHIMMER are stateless — all render state derives from tick alone.
    # Only DECRYPT needs per-beat mutable frame state.
    if beat == _NPIdleBeat.DECRYPT:
        # lock_at is unused for the idle-beat decrypt path; locking is computed
        # dynamically in _tick_beat_decrypt from the char index formula.
        self._beat_decrypt_frame = [
            _NPChar(target=ch, current=_random.choice(_NP_POOL),
                    locked=False, lock_at=0, style=_NP_DECRYPT_COLOR)
            for ch in self._target_name
        ]

def _tick_idle_beat(self, beat: _NPIdleBeat, tick: int) -> bool:
    """Return True when the beat is complete."""
    if beat == _NPIdleBeat.PULSE:
        return tick >= self._BEAT_PULSE_TICKS
    if beat == _NPIdleBeat.SHIMMER:
        return tick >= self._BEAT_SHIMMER_TICKS
    if beat == _NPIdleBeat.DECRYPT:
        return self._tick_beat_decrypt(tick)
    return True

def _tick_beat_decrypt(self, tick: int) -> bool:
    n = len(self._target_name)
    if tick < 10:
        for ch in self._beat_decrypt_frame:
            ch.current = _random.choice(_NP_POOL)
        return False
    t_rel = tick - 10
    all_locked = True
    for i, ch in enumerate(self._beat_decrypt_frame):
        if ch.locked:
            continue
        if i <= (n - 1) * t_rel / 19:
            ch.current = ch.target
            ch.style = Style.parse(self._idle_color_hex)
            ch.locked = True
        else:
            ch.current = _random.choice(_NP_POOL)
            all_locked = False
    return all_locked

def _render_idle_beat(self, beat: _NPIdleBeat, tick: int) -> Text:
    if beat == _NPIdleBeat.PULSE:
        return self._render_beat_pulse(tick)
    if beat == _NPIdleBeat.SHIMMER:
        return self._render_beat_shimmer(tick)
    if beat == _NPIdleBeat.DECRYPT:
        t = Text()
        for ch in self._beat_decrypt_frame:
            t.append(ch.current, style=ch.style)
        return t
    return Text(self._target_name, style=Style.parse(self._idle_color_hex))
```

### Tests (10)

- `test_beat_pulse_returns_text` — `_render_beat_pulse(0)` and `_render_beat_pulse(15)`
  return Text with `n` spans; mid-cycle span is brighter than tick-0
- `test_beat_pulse_completes_at_30` — `_tick_idle_beat(PULSE, 30)` returns True;
  `_tick_idle_beat(PULSE, 29)` returns False
- `test_beat_pulse_first_char_offset` — at tick 0, phase=0, `sin(0 - 0)=0`, so
  first-char weight is 0.5 and color equals `_lerp_hex(idle_color, accent, 0.5)`;
  assert span[0].style contains that color
- `test_beat_shimmer_window_moves` — use a 6-char name; at tick 6 (window centre ≈ 0)
  char 0 has positive brightness (`w > 0`) and char 5 has zero brightness; at tick 21
  (window centre ≈ 5) char 5 has positive brightness and char 0 has zero brightness
  (verify via `max(0.0, 1.0 - abs(i - pos) / 1.5)` directly)
- `test_beat_shimmer_completes_at_30` — same done-at-30 gate
- `test_beat_decrypt_scramble_phase` — at tick 5 `_beat_decrypt_frame` chars are all
  from `_NP_POOL`, none equal to `_target_name` chars (with high probability — seed
  `_random` to a fixed seed in test)
- `test_beat_decrypt_resolve_phase` — at tick 10 char 0 is locked; at tick 29 all
  chars locked and equal target
- `test_beat_decrypt_completes_when_all_locked` — `_tick_idle_beat(DECRYPT, 30)`
  returns True after full resolve
- `test_render_idle_beat_dispatch` — for PULSE, patch `_render_beat_pulse` and assert
  it is called; for SHIMMER, patch `_render_beat_shimmer` and assert it is called; for
  DECRYPT, set up a non-empty `_beat_decrypt_frame` and assert the returned Text spans
  match (decrypt renders inline — no `_render_beat_decrypt` method exists)
- `test_init_beat_decrypt_sets_frame` — `_init_beat(DECRYPT)` creates
  `_beat_decrypt_frame` with correct length and all chars from pool

---

## NA-3 — Auto-variety mode + config params

### Problem

`idle_effect` was "breathe" by default, driving a single always-on effect. After NA-1/2
the per-beat type must be selectable; a new default `"auto"` randomly picks from the
catalogue each beat for organic variety. `"breathe"` is kept as an alias for `"pulse"` for
backward compatibility. `idle_beat_min_s` / `idle_beat_max_s` are exposed as constructor
params.

### Fix

**Constructor signature change:**

```python
def __init__(
    self,
    name: str = "Hermes",
    effects_enabled: bool = True,
    idle_effect: str = "auto",          # was "breathe"; "breathe" aliased to "pulse"
    idle_beat_min_s: float = 30.0,      # NEW
    idle_beat_max_s: float = 60.0,      # NEW
    morph_speed: float = 1.0,
    glitch_enabled: bool = True,
    **kwargs: Any,
) -> None:
    ...
    # alias legacy value
    if idle_effect == "breathe":
        idle_effect = "pulse"
    self._idle_effect_name = idle_effect
    self._idle_beat_min_s = idle_beat_min_s
    self._idle_beat_max_s = max(idle_beat_max_s, idle_beat_min_s + 1.0)
```

**`_pick_beat_type()`:**

```python
def _pick_beat_type(self) -> _NPIdleBeat:
    name = self._idle_effect_name
    if name == "auto":
        return _random.choice(self._BEAT_CATALOGUE)
    mapping = {
        "pulse":   _NPIdleBeat.PULSE,
        "shimmer": _NPIdleBeat.SHIMMER,
        "decrypt": _NPIdleBeat.DECRYPT,
    }
    result = mapping.get(name)
    if result is None:
        _LOG.warning("unknown idle_effect %r; falling back to pulse", name)
        result = _NPIdleBeat.PULSE
    return result
```

**`on_mount` cleanup:** remove the `make_stream_effect()` / `VALID_EFFECTS` import block.
The `_idle_fx` field and `_cfg_idle_effect` alias can be removed (or left as `None`/dead
for one release to ease test migration).

### Behavior table

| `idle_effect` | Beat played |
|---------------|-------------|
| `"auto"` (default) | random from `[PULSE, SHIMMER, DECRYPT]` |
| `"pulse"` | PULSE only |
| `"shimmer"` | SHIMMER only |
| `"decrypt"` | DECRYPT only |
| `"breathe"` | PULSE (alias) |
| `"none"` | no beats ever |
| unknown string | PULSE (fallback; emit `_LOG.warning`) |

### Tests (6)

- `test_pick_beat_auto_returns_catalogue_member` — `_idle_effect_name="auto"`;
  call `_pick_beat_type()` 100 times; assert all results in `_BEAT_CATALOGUE`
- `test_pick_beat_named_type` — `"shimmer"` → SHIMMER; `"decrypt"` → DECRYPT;
  `"pulse"` → PULSE
- `test_breathe_alias` — `idle_effect="breathe"` in `__init__`; assert
  `_idle_effect_name == "pulse"`
- `test_beat_cooldown_range` — call `_schedule_next_beat()` 50 times (patch
  `set_timer` to capture delay args); assert all delays in `[min_s, max_s]`
- `test_idle_effect_none_never_schedules` — `idle_effect="none"`; call
  `_enter_idle_timer()`; assert `_idle_beat_timer` is None
- `test_pick_beat_unknown_emits_warning` — `_idle_effect_name="bogus"`; patch
  `_LOG.warning`; call `_pick_beat_type()`; assert warning called once with
  `"bogus"` in args and return value is `_NPIdleBeat.PULSE`

---

## Implementation order

1. **NA-1** first — establishes the timer architecture that NA-2/NA-3 build on
2. **NA-2** — add beat types; wire into `_tick_idle_beat` / `_render_idle_beat`
3. **NA-3** — add `_pick_beat_type`, update constructor, remove `_idle_fx` path

NA-2 sub-items (a, b, c) can be written in any order once NA-1's dispatch skeleton exists.

---

## Test file layout

```python
# tests/tui/test_nameplate.py  (add to existing file)

class TestNA1BeatCadence:     # 4 tests — timer architecture
class TestNA2PulseBeat:       # 3 tests — pulse render + completion + first-char offset
class TestNA2ShimmerBeat:     # 2 tests — shimmer render + completion
class TestNA2DecryptBeat:     # 5 tests — scramble/resolve/completion/init-frame/dispatch
class TestNA3AutoVariety:     # 6 tests — pick_beat_type, alias, cooldown range, none, unknown warning

# Total new: 20 tests
```

All tests instantiate `AssistantNameplate` directly without a mounted app (or use
`types.SimpleNamespace` for `self.app` where needed). No full `HermesApp.run_test()`.
