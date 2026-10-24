# /anim — API Correctness, Defensive Guards & Coverage Gaps (ANIM-API)

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** M-1, L-4, L-5 from 2026-05-01 /anim audit + 13 test-coverage gaps
**Test file:** `tests/tui/test_anim_api_guards.py` (new); extends `tests/tui/test_anim_engines_new.py`
**Estimated tests:** 19

---

## Summary

Three production fixes: `/anim ambient` bypasses `AnimOrchestrator.set_ambient_engine`
and directly mutates private state, leaving `_current_engine_key` and `_carousel_key`
stale; `Torus3DEngine` precomputes angle LUTs with magic literals that silently
drift if `N_U`/`N_V` are changed; `AnimConfigPanel._cycle` calls `list.index()`
without a `ValueError` guard, crashing the key handler on unknown field values.
Additionally, 13 engine/lifecycle/command scenarios have no test coverage despite
having substantive logic paths.

---

## ANIM-API-1 — Route `/anim ambient` through `AnimOrchestrator.set_ambient_engine`

### Problem

`services/commands.py:514–519`:

```python
self.persist_anim_config({"ambient_engine": matched_a, "ambient_enabled": True})
try:
    ov = app.query_one(_DO)
    if ov._visibility_state == "ambient":
        ov._current_engine_instance = _ENGINES[matched_a]()   # ← direct mutation
except NoMatches:
    # Overlay not mounted; config already persisted — silent skip is correct
    pass
```

`AnimOrchestrator.set_ambient_engine` (line 400) is the intended API for exactly
this operation:

```python
def set_ambient_engine(self, key: str) -> None:
    self._current_engine_instance = _ENGINES[key]()
    self._current_engine_key = key
    self._carousel_key = key
```

The direct assignment sets `_current_engine_instance` but leaves
`_current_engine_key` and `_carousel_key` stale. Consequence: the next call to
`AnimOrchestrator.get_engine` sees `_current_engine_key != key` (line 94) and
instantiates a *second* engine for the same key, discarding any accumulated
state (e.g. rotation angles in `DoubleHelixEngine`). The carousel also picks up
the wrong key for phase-signal routing.

### Fix

Replace the direct mutation with the orchestrator API:

```python
self.persist_anim_config({"ambient_engine": matched_a, "ambient_enabled": True})
try:
    ov = app.query_one(_DO)
    if ov._visibility_state == "ambient":
        ov._orchestrator.set_ambient_engine(matched_a)
except NoMatches:
    # Overlay not mounted; config already persisted — silent skip is correct
    pass
except Exception:
    _log.debug(
        "handle_anim_command (ambient): overlay update failed", exc_info=True
    )
```

Note: the original code already has a matching `except Exception` branch at the
try-block level. The fix preserves that structure unchanged; the only modification
is replacing the direct `_current_engine_instance` assignment with the orchestrator
call.

### Behavior table

| State | Before | After |
|---|---|---|
| Ambient overlay visible, key changed | `_current_engine_key` stale | all three fields updated |
| Overlay not mounted | persists config only | same (unchanged) |
| `set_ambient_engine` raises | uncaught | debug-logged |

### Tests (3)

- `test_anim_ambient_command_uses_orchestrator` — mock `ov._visibility_state =
  "ambient"`; calls `handle_anim_command(["ambient", "plasma"])`; asserts
  `ov._orchestrator.set_ambient_engine` was called with `"plasma"` (the exact
  key that the fuzzy-match loop resolves `"plasma"` to in `_ENGINES`).
- `test_anim_ambient_command_overlay_not_mounted` — `app.query_one` raises
  `NoMatches`; call succeeds; asserts `persist_anim_config` was still called.
- `test_anim_ambient_command_does_not_mutate_instance_directly` — asserts
  `ov._current_engine_instance` is **not** assigned directly (i.e. mock
  `set_ambient_engine` is called, not `ov.__dict__` mutated).

---

## ANIM-API-2 — Guard `Torus3DEngine` LUT length against `N_U`/`N_V` drift

### Problem

`anim_engines.py:1873–1881`:

```python
class Torus3DEngine(_BaseEngine):
    N_U: int = 20    # latitude rings
    N_V: int = 36    # points per ring

    # Use literals (not N_U/N_V names) due to Python class scope rule.
    _THETA_LUT: list = [u * (2.0 * math.pi / 20) for u in range(20)]  # N_U=20
    _PHI_LUT:   list = [v * (2.0 * math.pi / 36) for v in range(36)]  # N_V=36
```

`N_U` and `N_V` are class attributes that document intent. If a future edit
changes `N_U = 24` but forgets to update `_THETA_LUT`, the mismatch is silent:
`range(20)` still generates 20 entries but `next_frame` iterates `range(self.N_U)`
which is now 24, causing an `IndexError` or skipped ring points.

### Fix

Add an assertion in `__init__` that fires at construction time (once per engine
instantiation):

```python
def __init__(self) -> None:
    assert len(self._THETA_LUT) == self.N_U, (
        f"Torus3DEngine._THETA_LUT length {len(self._THETA_LUT)} != N_U={self.N_U}; "
        "update the LUT list comprehension to match"
    )
    assert len(self._PHI_LUT) == self.N_V, (
        f"Torus3DEngine._PHI_LUT length {len(self._PHI_LUT)} != N_V={self.N_V}; "
        "update the LUT list comprehension to match"
    )
    self._rot_dir: float = 1.0
    self._reverse_frames: int = 0
```

`AssertionError` at instantiation is appropriate: this is a programmer error
detectable at construction, not a runtime condition.

### Tests (2)

- `test_torus3d_lut_lengths_match_class_attrs` — instantiates `Torus3DEngine()`;
  asserts `len(e._THETA_LUT) == e.N_U` and `len(e._PHI_LUT) == e.N_V`.
- `test_torus3d_lut_mismatch_raises_assertion` — subclasses `Torus3DEngine`
  with `N_U = 99` (mismatch); asserts `__init__` raises `AssertionError` with
  a message containing `"N_U"`.

---

## ANIM-API-3 — Guard `_cycle` against `ValueError` when field value not in choices

### Problem

`anim_config_panel.py:451`:

```python
idx = (f.choices.index(str(f.value)) + direction) % len(f.choices)
```

`list.index()` raises `ValueError` if `str(f.value)` is not present in
`f.choices`. This can happen when:
- A config file contains an engine key that has since been removed from `_ENGINES`.
- A skin profile sets a field value outside the allowed set.
- A unit test sets a field value programmatically without going through the choices list.

The `ValueError` propagates up through `action_cycle_left` / `action_cycle_right`
and surfaces as an unhandled exception in the key handler, crashing the config panel.

### Fix

```python
try:
    cur = f.choices.index(str(f.value))
except ValueError:
    cur = 0
idx = (cur + direction) % len(f.choices)
```

### Tests (2)

- `test_cycle_value_not_in_choices_defaults_to_first` — create an
  `AnimConfigPanel` stub; set `panel._fields = [_PanelField(name="test",
  label="Test", kind="cycle", choices=["a", "b", "c"], value="unknown")]`
  and `panel._focus_idx = 0`; call `panel._cycle(1)`; asserts
  `panel._fields[0].value == "b"` (wraps from index 0 + 1). Note:
  `_cycle(self, direction)` accesses the field via `_fields[_focus_idx]` —
  direction is the only argument.
- `test_cycle_value_in_choices_works_normally` — same setup with `value="b"`,
  call `panel._cycle(1)`; asserts `panel._fields[0].value == "c"`.

---

## ANIM-API-4 — Engine coverage: `DoubleHelixEngine`, `DoubleHelixLitEngine`, `TripleHelixEngine`

### Problem

`test_anim_engines_new.py` has dedicated test classes for `WireframeCubeEngine`,
`SierpinskiEngine`, `PlasmaEngine`, and `Torus3DEngine`. The three new helix
engines (`DoubleHelixEngine`, `DoubleHelixLitEngine`, `TripleHelixEngine`) are
only covered by the zero-dimension smoke loop in `test_all_engines_tolerate_zero_dimensions`.
The depth-cue rendering path, the rung interpolation, and the always-dense
(`DoubleHelixLitEngine`) code path are untested.

### Fix

Extend `tests/tui/test_anim_engines_new.py` with three new test classes.

### Tests (6)

**`TestDoubleHelixEngine`** (2 tests)

- `test_next_frame_returns_nonempty` — `DoubleHelixEngine().next_frame(AnimParams(width=40, height=24))`
  returns a non-empty string.
- `test_depth_cues_false_path` — `AnimParams(width=40, height=24, depth_cues=False)`;
  `next_frame` completes without exception (exercises the `canvas.set(sx, sy)`
  branch instead of `_depth_to_density`).

**`TestDoubleHelixLitEngine`** (2 tests)

- `test_next_frame_always_dense_path` — `DoubleHelixLitEngine().next_frame(AnimParams(width=40, height=24))`
  returns non-empty; asserts frame length > 0.
- `test_tiny_canvas_no_exception` — `AnimParams(width=4, height=4)` must not raise.

**`TestTripleHelixEngine`** (2 tests)

- `test_next_frame_returns_nonempty` — `TripleHelixEngine().next_frame(AnimParams(width=40, height=24))`
  returns a non-empty string.
- `test_rung_count_matches_n_turns` — inspect that `next_frame` doesn't raise
  with high-density params (`width=80, height=48`).

---

## ANIM-API-5 — `on_signal` path coverage for `LissajousWeaveEngine`, `MandalaBloomEngine`, `RopeBraidEngine`

### Problem

`on_signal` mutates internal state that directly affects rendering, but no test
verifies the mutations:

- `LissajousWeaveEngine.on_signal("tool")` — sets `_phase_jump` to a random
  value in `[0, π)`.
- `MandalaBloomEngine.on_signal("complete")` — sets `_bloom_fast = True`,
  causing `speed = 0.5` for subsequent frames.
- `RopeBraidEngine.on_signal("complete")` — sets `_unwind = True`, causing
  `twist` to decrement each frame.

### Tests (3)

- `test_lissajous_on_signal_tool_sets_phase_jump` — `e.on_signal("tool")`; asserts
  `e._phase_jump != 0.0` and `0 <= e._phase_jump < math.pi`.
- `test_mandala_on_signal_complete_sets_bloom_fast` — `e.on_signal("complete")`;
  asserts `e._bloom_fast is True`; calls `next_frame` once; asserts frame is
  non-empty (bloom path executes without exception).
- `test_rope_on_signal_complete_sets_unwind` — `e.on_signal("complete")`; asserts
  `e._unwind is True`; calls `next_frame` three times; asserts `e._unwind` is
  eventually `False` (unwind auto-clears at `twist <= 0.1`).

---

## ANIM-API-6 — Command path coverage: `/anim sdf` revert timer

### Problem

The `/anim sdf` revert timer — the timer scheduled to revert the SDF overlay
after preview — has no test verifying it fires with the right callback.

Note: the `/anim ambient` while-ambient branch is already covered by
`TestAnimAPI1AmbientCommand.test_anim_ambient_command_uses_orchestrator`
(ANIM-API-1).

### Tests (1)

- `test_anim_sdf_revert_timer_callback` — calls `/anim sdf text`; captures
  `app.set_timer` callback arg; calls it; asserts overlay's `animation` is
  restored to `_overlay_config().animation` (the value returned by the config
  helper at revert time, not a snapshot taken before the SDF switch).

---

## ANIM-API-7 — Lifecycle coverage: dismiss mid-animation, `watch_fps` while hidden

### Problem

Two `DrawbrailleOverlay` lifecycle scenarios have no test:

1. **Dismiss mid-animation** (`on_unmount` while `_anim_handle` is non-None) —
   verifies the handle is stopped and not left dangling.
2. **`watch_fps` while hidden** — verifies `_anim_handle` stays `None` after
   `watch_fps` fires on a non-mounted widget. `_start_anim` has no visibility
   guard; the handle stays `None` because the `set_interval` call raises when the
   widget is not mounted, and `_start_anim` catches that exception.

### Tests (2)

These tests should be added to `tests/tui/test_anim_overlay.py` (the existing
overlay test file) rather than the new `test_anim_api_guards.py` to keep overlay
lifecycle tests co-located.

- `test_unmount_while_animating_stops_handle` — mock `_anim_handle` with a stub
  `Timer`; calls `ov.on_unmount()`; asserts `_anim_handle.stop()` was called and
  `_anim_handle` is `None`.
- `test_watch_fps_while_hidden_no_new_handle` — create an unmounted
  `DrawbrailleOverlay` stub; set `_anim_handle = None` and
  `_visibility_state = "hidden"`; call `ov.watch_fps(40)`; asserts
  `_anim_handle` is still `None` (the `set_interval` exception path inside
  `_start_anim` prevents timer creation on an unmounted widget).

These two tests go in `test_anim_overlay.py` under a new `TestPhaseD` class.

---

## Implementation order

1. ANIM-API-3 first — purely defensive, zero-risk, unblocks test writing.
2. ANIM-API-2 — `__init__` addition; verify existing `Torus3DEngine` tests still pass.
3. ANIM-API-1 — routes command through orchestrator; requires ANIM-API-1 test to
   mock `ov._orchestrator`.
4. ANIM-API-4, ANIM-API-5, ANIM-API-6, ANIM-API-7 — test-only additions; any order.

---

## Test file layout

```python
# tests/tui/test_anim_api_guards.py

class TestAnimAPI1AmbientCommand:    # 3 tests  (M-1)
class TestAnimAPI2TorusLUT:          # 2 tests  (L-4)
class TestAnimAPI3CycleGuard:        # 2 tests  (L-5)
class TestAnimAPI6CommandPaths:      # 1 test   (coverage gap)
# Subtotal: 8 tests

# tests/tui/test_anim_engines_new.py (extend existing)

class TestDoubleHelixEngine:         # 2 tests  (coverage gap)
class TestDoubleHelixLitEngine:      # 2 tests  (coverage gap)
class TestTripleHelixEngine:         # 2 tests  (coverage gap)
class TestOnSignalPaths:             # 3 tests  (coverage gap)
# Subtotal: 9 tests  (added to existing file)

# tests/tui/test_anim_overlay.py (extend existing, new TestPhaseD)

class TestPhaseD:                    # 2 tests  (lifecycle gaps, ANIM-API-7)
# Subtotal: 2 tests

# Grand total new tests: 19
# (8 in test_anim_api_guards.py + 9 in test_anim_engines_new.py + 2 in test_anim_overlay.py)
```

All tests use targeted mocks. No full Textual pilot required. Engine tests
instantiate engines directly with `AnimParams` stubs.
