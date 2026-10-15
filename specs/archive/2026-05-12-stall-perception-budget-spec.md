# Stall pulse-cadence perception budget spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-M5
**Test file:** `tests/tui/test_stall_perception_budget.py`
**Estimated tests:** 7

---

## Summary

Concept §455 (perception budget table) specifies "Stall detection (no chunk) → freeze pulse: 1.5s". Today the first cadence-changing threshold is `STALL_SOFT_THRESHOLD_S = 5.0` (`hermes_cli/tui/stall_level.py:10`). The existing `_update_microcopy` gate at `hermes_cli/tui/tool_blocks/_streaming.py:676` only sets `_header._pulse_paused = True` when `stall_level != StallLevel.NONE` — i.e. not before 5s. Users see no motion-channel signal of "running slowly" until 5s elapse, which is outside the §455 budget by 3.5s. Add a separate `MotionState` sub-tier at 1.5s that pauses the pulse cadence without surfacing microcopy, matching concept §199 ("stall is motion-only, not a PHASE node").

---

## TB-M5 — 1.5s motion freeze threshold

### Problem

`hermes_cli/tui/stall_level.py:10-13`:
```python
STALL_SOFT_THRESHOLD_S: float = 5.0
STALL_THRESHOLD_S: float = 30.0
STALL_DEAD_THRESHOLD_S: float = 90.0

class StallLevel(IntEnum):
    NONE   = 0  # < 5 s since last line
    SOFT   = 1  # 5 – 30 s    — "stalled?"
    LIKELY = 2  # 30 – 90 s   — "likely failed — ^C to cancel"
    DEAD   = 3  # > 90 s      — "no response (90s+)"
```

`_stall_level_for(elapsed_s)` (the factory function at `stall_level.py:22`) returns `StallLevel.NONE` for ages < 5s. The pulse-freeze gate in `hermes_cli/tui/tool_blocks/_streaming.py:676-682` reads:

```python
if stall_level != StallLevel.NONE and not self._header._pulse_paused:
    self._header._pulse_paused = True
    ...
elif stall_level == StallLevel.NONE and self._header._pulse_paused:
    self._header._pulse_paused = False
    ...
```

Because `stall_level` is `NONE` until 5s, `_pulse_paused` stays `False` for the entire 0–5s window. Concept §455 requires the freeze at 1.5s; concept §199 confirms this is motion-only with no microcopy and no PHASE change.

### Fix

1. Add a `MOTION_FREEZE_THRESHOLD_S` constant and a `MotionState` enum to `hermes_cli/tui/stall_level.py` (after the existing threshold constants):

   ```python
   MOTION_FREEZE_THRESHOLD_S: float = 1.5  # §455: motion channel only, no microcopy

   class MotionState(IntEnum):
       ACTIVE = 0   # age < 1.5 s
       FROZEN = 1   # age >= 1.5 s and no chunks; pulse paused, no microcopy

   def compute_motion_state(elapsed_since_chunk_s: float) -> MotionState:
       """Return FROZEN if no chunk has arrived for >= 1.5s, else ACTIVE."""
       if elapsed_since_chunk_s >= MOTION_FREEZE_THRESHOLD_S:
           return MotionState.FROZEN
       return MotionState.ACTIVE
   ```

2. In `hermes_cli/tui/tool_blocks/_streaming.py`, add `MotionState` and `compute_motion_state` to the import from `stall_level` (line 29):

   ```python
   from hermes_cli.tui.stall_level import (
       StallLevel, STALL_SOFT_THRESHOLD_S, _stall_level_for,
       MotionState, compute_motion_state,
   )
   ```

3. In `_update_microcopy` (line 620), after computing `elapsed_since_line` (line 651), compute `MotionState` and replace the pulse-freeze gate at lines 676–682 with one that fires on `MotionState.FROZEN` rather than `stall_level != NONE`:

   ```python
   # TB-M5: §455 motion-freeze at 1.5s (earlier than SOFT microcopy at 5s)
   motion_state = compute_motion_state(elapsed_since_line)

   # 4. CL-4 / TB-M5: freeze pulse on MotionState.FROZEN (≥1.5s); resume on new chunk.
   # SC-2: also set ◌ glyph under reduced-motion.
   if motion_state == MotionState.FROZEN and not self._header._pulse_paused:
       self._header._pulse_paused = True
       if reduced_motion:
           self._header._stall_glyph_active = True
   elif motion_state == MotionState.ACTIVE and self._header._pulse_paused:
       self._header._pulse_paused = False
       self._header._stall_glyph_active = False
   ```

   The `_pulse_paused` flag is already read by `PulseMixin._pulse_step` (`animation.py:332`) — setting it `True` causes the next step callback to return early, freezing the pulse without changing the subscription divisor. No changes to `PulseMixin` or `AnimationClock` are required.

4. `StallLevel` and `_stall_level_for` are untouched. They continue to gate microcopy at 5s/30s/90s.

### Behavior table

| Age since last chunk | StallLevel | MotionState | `_pulse_paused` | Microcopy shown |
|---|---|---|---|---|
| 0–1.5s | NONE | ACTIVE | False | none |
| 1.5–5s | NONE | FROZEN | True | none |
| 5–30s | SOFT | FROZEN | True | "stalled?" |
| 30–90s | LIKELY | FROZEN | True | "likely failed — ^C to cancel" |
| ≥90s | DEAD | FROZEN | True | "no response (90s+)" |

On new chunk arrival: `_last_line_time` is updated → `elapsed_since_line` resets to ~0 → `compute_motion_state` returns `ACTIVE` → `_pulse_paused` set `False` on the next `_update_microcopy` tick (≤250ms per §455 stall-detector budget).

### Tests (7)

- `test_motion_state_active_below_1_5s` — `compute_motion_state(0.5)` returns `MotionState.ACTIVE`.
- `test_motion_state_frozen_at_1_5s` — `compute_motion_state(1.5)` returns `MotionState.FROZEN`.
- `test_motion_state_frozen_above_1_5s` — `compute_motion_state(10.0)` returns `MotionState.FROZEN`.
- `test_stall_level_unaffected_by_motion_state` — `_stall_level_for(1.5)` returns `StallLevel.NONE`; `_stall_level_for(5.0)` still returns `StallLevel.SOFT`; thresholds unchanged.
- `test_pulse_paused_after_1_5s` — construct a `StreamingToolBlock` stub with `_last_line_time` set 1.6s in the past; call `_update_microcopy()` with `_stream_started_at` set (≥0.5s ago); assert `self._header._pulse_paused is True`.
- `test_no_microcopy_between_1_5s_and_5s` — same stub setup with `elapsed_since_line=2.0s`; mock `_body.set_microcopy` as a `MagicMock`; patch `streaming_microcopy.microcopy_line` to return `""`; call `_update_microcopy()`; assert `_body.set_microcopy.call_count == 0`.
- `test_chunk_resumes_pulse` — stub with `_last_line_time` ≤0.1s ago (simulating recent chunk); pre-set `_header._pulse_paused = True` (simulate already-frozen state); call `_update_microcopy()`; assert `_header._pulse_paused is False`.

---

## Implementation order

1. `MotionState` enum + `MOTION_FREEZE_THRESHOLD_S` constant + `compute_motion_state` function in `hermes_cli/tui/stall_level.py` — no dependencies, pure logic.
2. Import `MotionState` and `compute_motion_state` in `hermes_cli/tui/tool_blocks/_streaming.py` line 29.
3. Replace the pulse-freeze gate in `_update_microcopy` (lines 676–682) to use `compute_motion_state` — depends on step 1+2.
4. Tests in `tests/tui/test_stall_perception_budget.py` — depends on step 1+3.

---

## Test file layout

```python
# tests/tui/test_stall_perception_budget.py

class TestMotionStateBoundaries: ...    # 4 tests
class TestPulseCadenceOnFreeze: ...     # 2 tests
class TestMicrocopyUnaffected: ...      # 1 test
# Total: 7 tests
```

All tests use `types.SimpleNamespace` stubs or targeted mocks. No full app runs
required — `compute_motion_state` is pure; the `_update_microcopy` tests patch
`time.monotonic` and replace `_header` / `_body` with `SimpleNamespace` stubs.
