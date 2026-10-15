# ThinkingWidget — Animation Improvements Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** ThinkingWidget animation quality (A–D); E confirmed already correct
**Test file:** `tests/tui/test_thinking_widget_anim.py`
**Estimated tests:** 22

---

## Summary

Four improvements to ThinkingWidget's animation pipeline:

- **TW-A** — Engine swaps to a more expressive engine when `LONG_WAIT` begins, so the visual escalates alongside the label text.
- **TW-B** — `_AnimSurface` adopts the skin's accent color instead of flat `dim` grey, making the braille canvas theme-aware.
- **TW-C** — `_LabelLine` effect auto-progresses STARTED→WORKING→LONG_WAIT using `flash`→`breathe`→`shimmer`, giving each wait phase a distinct feel. Requires a small `tick_tui()` addition to `ShimmerEffect`.
- **TW-D** — Timer frequency drops to 4 Hz when no braille surface is active (LINE mode), reducing CPU waste since the `breathe` effect uses its own monotonic clock and doesn't need 12 Hz ticks.

**Note on E (smooth deactivate):** already correct. `_stop_all_managed()` in `deactivate()` halts the timer immediately; `_frame_lines` on `_AnimSurface` freezes at the last frame; CSS `transition: opacity 150ms` handles the visual fade. No change needed.

**Opacity in Textual 8.x:** confirmed working — `opacity` and `transition: opacity` are already used for `--fading` and other states in `hermes.tcss`. No constraint here.

---

## TW-A — Engine swap on LONG_WAIT

### Problem

Engine is picked once in `activate()` (around line 477, in the `_resolve_engine()` call) and never changes. When the substate transitions to `LONG_WAIT` at ~8s (around `thinking.py:653`), only the label text escalates ("Still thinking…", "Thinking deeply…"). The braille animation surface stays on the same engine indefinitely, weakening the escalation signal.

```python
# thinking.py:639 — transition to LONG_WAIT
if self._substate == "WORKING" and elapsed >= self._cfg_long_wait_after_s:
    self._substate = "LONG_WAIT"
    self._substate_start = time.monotonic()
    # ← no engine swap here
```

### Fix

**Step 1** — Add `swap_engine(key)` to `_AnimSurface` that re-initializes `_engine` in place, resets `_elapsed` to 0, and clears `_frame_lines`. No child-remount needed.

```python
# _AnimSurface
def swap_engine(self, engine_key: str) -> None:
    self._engine_key = engine_key
    self._elapsed = 0.0
    self._frame_lines = []
    self._init_engine()
```

No `is_attached` guard here — `_init_engine()` already wraps its `self.app` access in a try/except, so calling `swap_engine()` on an unmounted widget fails gracefully via `_init_engine`'s own guard. Using `is_attached` is incorrect: the `_anim_surface` widget is assigned before async mount completes, so `is_attached` can be `False` for several ticks after `_anim_surface is not None` — the spec's Step 3 guard would allow the swap call but `is_attached` would block it silently.

Unit tests that call `swap_engine()` directly must patch `_init_engine` to a no-op with `unittest.mock.patch.object(surface, "_init_engine")` to avoid hitting the real `self.app` access. The test `test_swap_engine_resets_elapsed` should do this.

If `_init_engine()` encounters an unknown key, it silently uses `_ENGINES["dna"]` as the fallback engine class but **never** modifies `self._engine_key`. After `swap_engine("unknown_key")`, `_engine_key` still equals `"unknown_key"` — and `_engine` is the dna instance. The `lw_engine != surface._engine_key` guard in Step 3 still works correctly: the same unknown key won't trigger a re-swap. No special handling needed in `swap_engine`; this is the existing `_init_engine` contract.

**Step 2** — Add config key `long_wait_engine`. Declare a class-level default in the class body (alongside other `_cfg_*` class attributes), then set it in `_load_config()`:

```python
# ThinkingWidget class body — insert after line 309 (_cfg_allow_intense) to keep config-value fields grouped
_cfg_long_wait_engine: str = "wave_function"
```

```python
# in _load_config()
self._cfg_long_wait_engine = str(thinking.get("long_wait_engine", "wave_function"))
```

The class-level default ensures `_cfg_long_wait_engine` always exists even if `_load_config()` raises and is caught before setting it — preventing `AttributeError` in `_tick()`.

**Step 3** — In `_tick()`, on the WORKING→LONG_WAIT transition, call `swap_engine` if a surface exists and the resolved engine differs from the current.

```python
if self._substate == "WORKING" and elapsed >= self._cfg_long_wait_after_s:
    self._substate = "LONG_WAIT"
    self._substate_start = time.monotonic()
    if self._anim_surface is not None:
        lw_engine = self._resolve_engine(self._cfg_long_wait_engine, self._current_mode or ThinkingMode.DEFAULT)
        if lw_engine != self._anim_surface._engine_key:
            self._anim_surface.swap_engine(lw_engine)
```

**Why `"wave_function"` and not `"neural_pulse"`:** `neural_pulse` is intentionally absent from `_WHITELIST_SMALL` — it lives in `_WHITELIST_DEEP_AMBIENT` and is excluded from COMPACT/DEFAULT modes (1–2 braille rows). Using it as the default would require promoting it into `_WHITELIST_SMALL`, changing established whitelist semantics. `wave_function` is already in `_WHITELIST_SMALL` and resolves safely for all surface-bearing modes. Users who want `neural_pulse` on DEEP mode can set `long_wait_engine: "neural_pulse"` in config — `_resolve_engine` will accept it because `neural_pulse` is in `_WHITELIST_DEEP_AMBIENT`. If the same config is used in COMPACT or DEFAULT mode, `_resolve_engine` will silently fall back to a whitelisted engine (with a debug log) because `neural_pulse` is not in `_WHITELIST_SMALL`. This is correct behavior and requires no defensive code. **No edit to `_WHITELIST_SMALL` is required.**

### Behavior table

| Substate at tick | anim_surface present | long_wait_engine == current | Result |
|---|---|---|---|
| LONG_WAIT entry | yes | no | swap_engine called, elapsed resets |
| LONG_WAIT entry | yes | yes | no-op (same engine) |
| LONG_WAIT entry | no (LINE mode) | — | no-op |
| LONG_WAIT, subsequent ticks | yes | — | normal tick_anim, no re-swap |
| LONG_WAIT entry (engine invalid/unknown) | yes | no | swap_engine called; `_init_engine()` uses dna fallback; `_engine_key` stays as-passed |
| LONG_WAIT entry (`_init_engine()` throws) | yes | no | `_engine = None`; surface goes blank on next tick (tick_anim returns early); no crash |

### Tests (5)

- `test_engine_swap_on_long_wait` — after advancing past `long_wait_after_s`, `_anim_surface._engine_key` equals `long_wait_engine` value
- `test_engine_swap_noop_if_same` — if `long_wait_engine == cfg_engine`, `swap_engine` not called; use `unittest.mock.patch.object(surface, "swap_engine")` and assert `mock_swap.assert_not_called()`
- `test_engine_swap_skipped_no_surface` — LINE mode (no `_anim_surface`), transition does not raise
- `test_swap_engine_resets_elapsed` — `_elapsed` is 0.0 after `swap_engine()`
- `test_long_wait_engine_config_load` — config `long_wait_engine: "aurora_ribbon"` is read into `_cfg_long_wait_engine`

---

## TW-B — Accent-colored braille surface

### Problem

`_AnimSurface.render_line()` renders all braille frames as `style="dim"` (`thinking.py:205`), producing flat grey output regardless of the active skin's accent color. The `ThinkingWidget` already fetches `accent_hex` in `_refresh_colors()` and passes it to `_LabelLine`, but `_AnimSurface` never receives it.

```python
# thinking.py:205 — current
text = Text(raw, style="dim", no_wrap=True, overflow="ellipsis")
```

### Fix

**Step 1** — In `_AnimSurface.__init__` alongside the five existing fields (`_engine_key` line 142, `_engine` line 143, `_frame_lines` line 144, `_elapsed` line 145, `_last_w` line 146), add:

```python
self._accent_hex: str = "#888888"
```

This ensures `render_line()` never raises `AttributeError` — it is called by Textual's layout pass before the first timer tick fires `tick_anim()`.

**Step 2** — Extend `tick_anim(dt)` signature to `tick_anim(dt, accent_hex)` and store it:

```python
def tick_anim(self, dt: float, accent_hex: str = "#888888") -> None:
    self._accent_hex = accent_hex
    ...
    self.refresh()
```

**Step 3** — Change `render_line()` to use `f"dim {self._accent_hex}"` as the style:

```python
text = Text(raw, style=f"dim {self._accent_hex}", no_wrap=True, overflow="ellipsis")
```

`dim` + explicit color = rendered at ~50% brightness of the accent hue. Visually themed; still subdued so the label line stays the focal point.

**Step 4** — Update the one `tick_anim` call site in `ThinkingWidget._tick()`:

```python
# thinking.py:662
if self._anim_surface is not None:
    self._anim_surface.tick_anim(dt, self._accent_hex or "#888888")
```

The `or "#888888"` guard is defensive — `_accent_hex` is initialized to `_DEFAULT_ACCENT_HEX = "#888888"` and only updated via `_refresh_colors()`, so an empty string cannot occur under normal operation. The guard costs nothing and prevents `"dim "` (malformed Rich style) if any future code path bypasses `_refresh_colors()` and sets `_accent_hex = ""` directly.

### Behavior table

| accent_hex | dim modifier | Visual result |
|---|---|---|
| `"#5588ff"` (blue) | dim | dimmed blue braille |
| `"#888888"` (default) | dim | same as current dim grey |
| arg omitted | dim | falls back to `"dim #888888"` via default param |
| `""` passed explicitly | dim | call site uses `or "#888888"` guard → falls back to `"dim #888888"`; malformed `"dim "` never produced |

### Tests (4)

- `test_anim_surface_stores_accent_hex` — after `tick_anim(0.1, "#ff5500")`, `_anim_surface._accent_hex == "#ff5500"`
- `test_render_line_uses_accent_in_style` — set `surface._frame_lines = ["⣿"]` and `surface._accent_hex = "#ff5500"`; call `render_line(0)`; do NOT access `strip._segments` (private Textual API, unstable); instead render to string: `rendered = strip.render(console)` (pass a real or mocked `Console`) and assert `"#ff5500" in rendered.lower()`; alternatively assert `surface._accent_hex == "#ff5500"` + `test_tick_anim_default_accent` covers the style assignment path, making this test lighter
- `test_tick_anim_default_accent` — calling `tick_anim(0.1)` (no accent arg) does not raise; style is `"dim #888888"`
- `test_accent_propagates_from_thinking_widget` — `ThinkingWidget._accent_hex = "#abcdef"` → `_tick()` → `_anim_surface._accent_hex == "#abcdef"`

---

## TW-C — Substate-aware label effect progression

### Problem

Effect progresses once: `flash` (STARTED, 0–0.5s) → configured effect, default `breathe` (WORKING onward). There is no visual change at the LONG_WAIT boundary — the label text escalates but the render effect stays static.

`breathe` and `shimmer` both work purely off `buf` in `render_tui()` (no `register_token_tui()` needed), making them safe for static ThinkingWidget labels. However `ShimmerEffect.tick_tui()` inherits the base no-op, so `_pos` never advances — the shimmer stays frozen at `_pos = -8.0`.

### Fix

**Within TW-C, commit in this order: Step 1 → Step 2 → Step 3.** Steps 1 and 2 have no code-level dependency between them (Step 1 touches `stream_effects.py`, Step 2 touches `thinking.py`). However, Step 2 (whitelist) must be committed before Step 3 (transition block) for correctness: `_resolve_effect` silently falls back to `breathe` if `shimmer` is not yet whitelisted, so committing Step 3 before Step 2 ships broken behavior (though no error is raised).

**Step 1** — Add module-level constant and `tick_tui()` override to `ShimmerEffect` in `stream_effects.py`:

```python
# stream_effects.py — module level (above ShimmerEffect class, consistent with module style)
_SHIMMER_ADVANCE_PER_TICK: float = 1.2   # chars per tick; at 12 Hz completes a ~2s cycle (30 ticks × 1/12s)
```

```python
# stream_effects.py — ShimmerEffect method
def tick_tui(self) -> bool:
    # called directly by _LabelLine.tick_label(); needs_clock stays False intentionally
    # DO NOT change label_len to len(buf) — tick_tui() has no buffer access;
    # this intentionally diverges from _register_terminal()'s dynamic full_len pattern.
    label_len = 20  # soft ceiling for wrap reset; ThinkingWidget labels are ~12–20 chars
    self._pos += _SHIMMER_ADVANCE_PER_TICK   # module-level name — accessible as bare name
    if self._pos > label_len + self._window:
        self._pos = -float(self._window)
    return True   # consistent with base class contract; tick_label() ignores return value today
```

`_SHIMMER_ADVANCE_PER_TICK` **must be at module level**, not inside the class body. Python name resolution in method bodies follows LEGB (Local → Enclosing → Global → Built-in) — class scope is not in the chain, so a class attribute is not reachable as a bare name inside a method. Module-level placement is consistent with other constants in `stream_effects.py`.

The `return True` is kept for forward compatibility with the base class contract, but `_LabelLine.tick_label()` currently ignores the return value and calls `update()` unconditionally.

**Known trade-off — shimmer dark gap:** `render_tui()` iterates `enumerate(buf)` and computes brightness via `abs(i - _pos) < _window`. The shimmer goes dark once `_pos` moves past the last character plus `_window`. With `label_len = 20` (the soft ceiling), `tick_tui` wraps at `_pos > 28`, so the dark zone is always `_window = 8` units of the 36-unit cycle regardless of actual label length (as long as label ≤ 20 chars): dark = `8 / 36 ≈ 22%`, visible = `78%`. At 12 Hz: ~0.6 s dark / 2.5 s cycle. At 4 Hz (LINE mode, per TW-D): ~1.7 s dark / 7.5 s cycle. Both are minor — the shimmer is an ambient cue, not a progress indicator. If needed, future work can store `len(buf)` on each `render_tui()` call and use it as the wrap ceiling. The test `test_shimmer_tick_tui_wraps` must verify the wrap, and `test_shimmer_tick_tui_advances_pos` should note the expected cycle period.

**`needs_clock` stays `False`:** `ShimmerEffect.needs_clock = False`. This is correct for the ThinkingWidget use case — `_LabelLine.tick_label()` calls `tick_tui()` directly, not via `AnimationClock`. Updating `needs_clock` would cause `LiveLineWidget`'s clock to start ticking ShimmerEffect in unrelated contexts, which is undesirable. Leave `needs_clock = False`.

**Step 2** — Add `"shimmer"` to `_WHITELIST_EFFECT` in `thinking.py`:

```python
_WHITELIST_EFFECT: frozenset[str] = frozenset({
    "breathe", "glow_settle", "cosmic", "nier", "flash", "shimmer",  # ← add shimmer
})
```

**Step 3** — In `ThinkingWidget._tick()`, on WORKING→LONG_WAIT, swap the label effect to `shimmer` (unless `long_wait_effect` config key overrides):

Add config key `long_wait_effect`. Declare a class-level default (alongside other `_cfg_*` class attributes), then set it in `_load_config()`:

```python
# ThinkingWidget class body — insert immediately below _cfg_long_wait_engine (the field added in TW-A Step 2)
_cfg_long_wait_effect: str = "shimmer"
```

```python
# in _load_config()
self._cfg_long_wait_effect = str(thinking.get("long_wait_effect", "shimmer"))
```

The class-level default ensures `_cfg_long_wait_effect` always exists even if `_load_config()` raises before setting it — preventing `AttributeError` in `_tick()`.

If a user sets `long_wait_effect: ""` in config, `str(...)` stores `""`. Then `_resolve_effect("")` evaluates `explicit or self._cfg_effect` → falls back to the configured `breathe` effect. This is correct silent-fallback behavior consistent with how `_resolve_effect(None)` works; no guard needed.

Extend the LONG_WAIT transition block (already extended by TW-A). **The final merged block for both TW-A and TW-C is:**

```python
if self._substate == "WORKING" and elapsed >= self._cfg_long_wait_after_s:
    self._substate = "LONG_WAIT"
    self._substate_start = time.monotonic()
    # TW-A — engine swap
    if self._anim_surface is not None:
        lw_engine = self._resolve_engine(self._cfg_long_wait_engine, self._current_mode or ThinkingMode.DEFAULT)
        if lw_engine != self._anim_surface._engine_key:  # load-bearing: prevents re-swap if substate logic ever changes
            self._anim_surface.swap_engine(lw_engine)
    # TW-C — effect swap
    if self._label_line is not None:
        lw_effect = self._resolve_effect(self._cfg_long_wait_effect)
        try:
            from hermes_cli.stream_effects import make_stream_effect
            self._label_line._effect = make_stream_effect(
                {"stream_effect": lw_effect},
                lock=self._label_line._lock,
            )
        except Exception:
            logger.warning("ThinkingWidget: long_wait effect swap failed", exc_info=True)
```

Implement TW-A Step 3 and TW-C Step 3 in a single commit editing this block once to avoid merge conflicts.

**Full substate → effect map:**

| Substate | Duration | Effect | Feeling |
|---|---|---|---|
| STARTED | 0–0.5s | `flash` | attention-grab |
| WORKING | 0.5s–long_wait_after_s | `breathe` (configured) | calm, alive |
| LONG_WAIT | long_wait_after_s+ | `shimmer` (configured) | scanning, working hard |

### Tests (6)

- `test_shimmer_tick_tui_advances_pos` — `ShimmerEffect.tick_tui()` increments `_pos` by `_SHIMMER_ADVANCE_PER_TICK`
- `test_shimmer_tick_tui_wraps` — call `tick_tui()` 31 times; assert `_pos == pytest.approx(-8.0)` (after 30 ticks `_pos = 28.0`, which is NOT `> 28`, so no wrap; tick 31 pushes `_pos = 29.2 > 28`, triggering the reset to `-8.0` inside the same call; `_pos` can never be observed `> 28` externally)
- `test_shimmer_in_effect_whitelist` — `"shimmer" in _WHITELIST_EFFECT`
- `test_long_wait_effect_swap` — after LONG_WAIT transition, `_label_line._effect` is a `ShimmerEffect` instance *(requires Step 2 — `"shimmer" in _WHITELIST_EFFECT` — applied first; otherwise `_resolve_effect` falls back and the assertion fails)*
- `test_long_wait_effect_config_override` — config `long_wait_effect: "breathe"` keeps `BreatheEffect` on LONG_WAIT
- `test_long_wait_effect_swap_no_label_line` — if `_label_line is None` at transition, no exception

---

## TW-D — FPS scaling by surface presence

### Problem

Timer runs at `cfg_tick_hz` (default 12 Hz) regardless of mode. In LINE mode (`_anim_surface is None`) there is no braille canvas — only a label. `BreatheEffect.render_tui()` samples `time.monotonic()` directly, so it doesn't need frequent ticks; 4 Hz is visually indistinguishable from 12 Hz for a sinusoidal label pulse, yet saves ~66% of the idle timer firings.

```python
# thinking.py:510-511 — current: flat hz regardless of mode
hz = max(1.0, self._cfg_tick_hz)
self._timer = self._register_timer(self.set_interval(1.0 / hz, self._tick))
```

### Fix

Replace the existing `hz = max(1.0, self._cfg_tick_hz)` line (currently line 513 in `activate()`) with:

```python
# thinking.py — replace line 513 in activate()
hz = max(1.0, self._cfg_tick_hz) if anim_rows > 0 else 4.0
interval = 1.0 / hz
self._actual_tick_interval = interval  # store for future dt use; single source of truth
self._timer = self._register_timer(self.set_interval(interval, self._tick))  # line 514 shifted
```

Store `_actual_tick_interval` as an instance field (declare class-level default `_actual_tick_interval: float = 1.0 / 12.0` alongside the other class attributes). This means `_tick()` can use `self._actual_tick_interval` instead of re-deriving `dt` from `_cfg_tick_hz` — eliminating the mismatch described below. However, for this spec the `dt` mismatch is currently harmless; `_tick()` itself does not need to change in this spec.

Note: `_tick()` currently computes `dt = 1.0 / max(1.0, self._cfg_tick_hz)` (from config Hz, not actual timer interval). In LINE mode the timer fires at 4 Hz but `dt` is ~0.083s (12 Hz). This is harmless because `tick_anim(dt)` is never called when `_anim_surface is None`. The stored `_actual_tick_interval` field is available if a future change needs the true interval.

**TW-D / TW-C interaction — shimmer at 4 Hz:** TW-C adds a `shimmer` effect swap when LONG_WAIT begins. In LINE mode (`anim_rows = 0`), TW-D drops the timer to 4 Hz, but `_LabelLine.tick_label()` is still called every tick. At 4 Hz, the shimmer completes its cycle in 30 ticks / 4 Hz = 7.5 s, with ~1.7 s dark and ~5.8 s visible (78% duty cycle — see TW-C trade-off note for calculation). The slower cycle is accepted: the shimmer is an ambient LONG_WAIT cue, not a progress indicator. No code change to TW-D is needed; the interaction is documented here for implementer awareness.

### Behavior table

| Mode | anim_rows | Timer Hz |
|---|---|---|
| LINE | 0 | 4.0 |
| COMPACT | 1 | cfg_tick_hz (≥1) |
| DEFAULT | 2 | cfg_tick_hz |
| DEEP | 4 | cfg_tick_hz |
| `HERMES_DETERMINISTIC` env flag | — | `activate()` returns before timer start; this is not a `ThinkingMode` value |

### Tests (4)

- `test_line_mode_uses_4hz` — activate with LINE mode; `set_interval` called with interval ≈ 0.25s
- `test_default_mode_uses_cfg_hz` — activate with DEFAULT mode; `set_interval` called with interval ≈ 1/12s
- `test_compact_mode_uses_cfg_hz` — activate with COMPACT mode (`activate(mode=ThinkingMode.COMPACT)`, mock `set_interval`); assert interval ≈ 1/12s (since `_MODE_DIMS[COMPACT][1] = 1 > 0`)
- `test_hz_floor_respected` — `cfg_tick_hz = 0.5` with surface present; timer interval = 1.0s (floor 1.0)

---

## Implementation order

1. **TW-D** first — self-contained, no interdependencies; 1 line change in `activate()`
2. **TW-B** next — adds `accent_hex` param to `tick_anim()` and updates the call site in `_tick()`; fully independent of TW-A (TW-A never calls `tick_anim`)
3. **TW-A + TW-C together** — implement TW-A (swap_engine, config key, `_AnimSurface`) and TW-C (tick_tui, whitelist, effect swap, stream_effects.py changes) in a **single commit** using the merged LONG_WAIT block — both touch the same `if self._substate == "WORKING"...` clause in `_tick()` and editing them separately would require a conflicting second edit to the same block. Within TW-C, follow the intra-step order: Step 1 (tick_tui) → Step 2 (whitelist) → Step 3 (transition block); whitelist must precede the transition block or `_resolve_effect` falls back silently.

---

## Test file layout

```python
# tests/tui/test_thinking_widget_anim.py

class TestTWA_EngineSwap:        # 5 tests — TW-A
class TestTWB_AccentColor:       # 4 tests — TW-B
class TestTWC_EffectProgression: # 6 tests — TW-C (includes ShimmerEffect tick)
class TestTWD_FpsScaling:        # 4 tests — TW-D (mock set_interval, check interval arg)
# Total in this file: 19 tests

# Additional tests appended to the BOTTOM of existing test_thinking_widget_v2.py
# (add only after all TW-A/B/C/D changes are implemented to avoid partial-implementation failures;
#  group under a comment: "# --- TW-A/B/C/D additions ---" to separate from pre-existing tests):
# - test_tick_anim_signature_compat  (TW-B backward compat — call tick_anim(0.1) with no accent arg;
#                                      assert surface._accent_hex == "#888888" and no exception raised)
# - test_long_wait_transition_combined (TW-A + TW-C fire in same tick)
# - test_config_long_wait_keys_loaded (both long_wait_engine and long_wait_effect)
# Total incl. extras: 22 tests
```

All tests use `types.SimpleNamespace` / `unittest.mock.patch` / direct widget instantiation.
`_AnimSurface` and `_LabelLine` tests avoid full app mount — call methods directly after
setting `_engine` / `_effect` manually.
