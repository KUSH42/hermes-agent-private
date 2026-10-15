# M4 — Per-Tool Gradient Spinner Identity

**Date**: 2026-04-21  
**Status**: Spec  
**Branch base**: `feat/textual-migration`  
**Effort estimate**: 1 session  
**Depends on**: nothing new — all infrastructure exists

---

## Problem

All concurrent streaming tool blocks show identical spinners: same Braille sequence, same dim gray, same 2-second pulse rhythm. When 3–5 tools run in parallel the header row is visually homogeneous — impossible to track individual tools at a glance.

Crush solves this by seeding a deterministic spinner identity (character set + color pair) from the tool-call ID. Each tool always looks the same across retries; concurrent tools look distinct without any runtime coordination.

---

## Goals

- Each `StreamingToolBlock` gets a deterministic spinner character set and two-color gradient, seeded from its `tool_call_id`
- Color cycles smoothly at 15 Hz (same rate as icon pulse — zero extra subscribers)
- Phase-offset per block so concurrent tools cycle out of sync (they don't all flash bright simultaneously)
- Zero runtime overhead beyond one FNV hash at block-open time and one `lerp_color` call per render
- Graceful fallback: if `tool_call_id` is absent or identity cannot be computed, use current behavior (dim gray, standard frames)

## Non-Goals

- Per-category spinner logic (tool category → character set) — that's a separate concern
- Spinner character animation rate change (stays 4 Hz)
- Sixel / kitty spinner replacements
- Changing the icon pulse (that's PulseMixin, untouched)

---

## Architecture

### Key insight: reuse the existing 15 Hz render cycle

`ToolHeader` already refreshes 15×/sec during streaming via `PulseMixin._pulse_step()` → `self.refresh()`. The `_render_v4()` method reads two PulseMixin attributes:

- `_pulse_t` (sine output ∈ [0, 1]) — used by existing icon color interpolation (unchanged)
- `_pulse_tick` (raw integer counter) — used by the new spinner color interpolation

We compute the spinner gradient color **inline in `_render_v4()`** using `_pulse_tick` shifted by the per-block phase offset via `pulse_phase_offset()`. No new `AnimationClock` subscriber. No new timer. No new reactive. The render method already runs — we just do one extra `lerp_color` call per render.

Cost per active streaming block per second: **15 × 1 lerp_color** = 15 lerps/sec. Each lerp is 3 multiplies + cached hex parse. At 10 concurrent blocks (extreme): 150 lerps/sec, ~5 µs total. Negligible.

### SpinnerIdentity dataclass

```python
@dataclass(frozen=True, slots=True)
class SpinnerIdentity:
    frames: tuple[str, ...]   # character sequence to cycle through
    color_a: str               # gradient start hex  (dim end)
    color_b: str               # gradient peak hex   (bright end)
    phase_offset: float        # ∈ [0, 1) — shifts phase so concurrent blocks cycle out of sync
```

Computed once per block in `StreamingToolBlock.__init__()`. Stored on **both**:

- `StreamingToolBlock._spinner_identity` — read by `_tick_spinner()` to select the correct frame sequence
- `ToolHeader._spinner_identity` — read by `_render_v4()` to compute the gradient color

`ToolHeader` has no back-reference to its parent `StreamingToolBlock`, so the identity must be stored on the header directly. The reference is copied in `on_mount`: `self._header._spinner_identity = self._spinner_identity`.

### Hash function — FNV-1a 32-bit

No external dependency. Stable cross-process (unlike `hash()`). Fast: O(n) on string bytes.

```python
def _fnv1a_32(s: str) -> int:
    h = 2166136261  # FNV offset basis
    for c in s.encode():
        h ^= c
        h = (h * 16777619) & 0xFFFFFFFF  # FNV prime, masked to 32 bits
    return h
```

Add to `animation.py` as a module-level private function.

### Factory function

```python
def make_spinner_identity(tool_call_id: str) -> SpinnerIdentity:
    n = _fnv1a_32(tool_call_id)
    frames_idx   = n % len(_SPINNER_FRAME_SETS)           # bits 0–1
    color_idx    = (n >> 4) % len(_SPINNER_COLOR_PAIRS)   # bits 4–6
    phase_offset = ((n >> 8) & 0xFF) / 256.0              # bits 8–15 → [0, 0.996)
    if accessibility_mode():
        frames_idx = 0  # always CCW Braille in accessible environments
    color_a, color_b = _SPINNER_COLOR_PAIRS[color_idx]
    return SpinnerIdentity(_SPINNER_FRAME_SETS[frames_idx], color_a, color_b, phase_offset)
```

Bit ranges are non-overlapping: frame set (0–1), color pair (4–6), phase offset (8–15). Tool IDs that share suffix digits share bits 0–3; shifting the phase selector to bits 8–15 ensures there is no correlation between frame set and phase for short IDs.

### Frame sets

Four sequences — all standard Unicode Braille. Visually distinct stroke cadences; same cell width and visual weight so layout doesn't shift.

```python
_SPINNER_FRAME_SETS: tuple[tuple[str, ...], ...] = (
    # 0 — standard CCW sweep (current default)
    ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"),
    # 1 — CW arc: top-right quadrant sweep
    ("⠈", "⠘", "⠸", "⠼", "⠾", "⠿", "⠾", "⠼", "⠸", "⠘"),
    # 2 — heavy bounce (fills then empties)
    ("⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷", "⣿", "⣶"),
    # 3 — diagonal sweep
    ("⠁", "⠃", "⠇", "⠧", "⠷", "⠿", "⠾", "⠼", "⠸", "⠰"),
)
```

### Color pairs

Eight pairs — visually distinct in dark-terminal context, all mid-to-high saturation. Neither pair encodes semantic meaning (avoid pure green = success, pure red = error — those are reserved for icon state).

```python
_SPINNER_COLOR_PAIRS: tuple[tuple[str, str], ...] = (
    # (dim_end, bright_peak) — color_a at t=0, color_b at t=1
    ("#1565c0", "#00bcd4"),  # 0 deep-blue → cyan
    ("#00695c", "#43a047"),  # 1 teal → green
    ("#e65100", "#f9a825"),  # 2 deep-orange → amber
    ("#6a1b9a", "#e91e63"),  # 3 purple → pink
    ("#283593", "#7e57c2"),  # 4 indigo → violet
    ("#b71c1c", "#f06292"),  # 5 deep-red → light-pink
    ("#006064", "#26c6da"),  # 6 dark-cyan → aqua
    ("#f57f17", "#ffd54f"),  # 7 gold → yellow
)
```

### Phase offset

`phase_offset = ((n >> 8) & 0xFF) / 256.0` gives 256 distinct values from bits 8–15, covering [0, 0.996).

The offset is applied **inside the sine argument** via `pulse_phase_offset()` (new helper in `animation.py`), not to the already-computed sine output. Adding an offset to `_pulse_t` (which is already sine-derived ∈ [0, 1]) and taking modulo creates a hard color discontinuity whenever the sum crosses 1.0 — the block would visibly jump from peak to dim in a single frame.

```python
def pulse_phase_offset(tick: int, offset: float, period: int = 30) -> float:
    """Sine phase with fractional-cycle offset. offset ∈ [0, 1)."""
    return (math.sin(2.0 * math.pi * (tick / period + offset)) + 1.0) / 2.0
```

At 5 concurrent tools the phase spread is ~1/5 of the 2-second cycle, so no two tools are ever at the same gradient point simultaneously.

---

## Render path

### Current render path (ToolHeader._render_v4)

```python
if self._spinner_char is not None:
    tail.append(f"  {self._spinner_char}", style="dim")
```

### New render path

```python
if self._spinner_char is not None:
    if self._spinner_identity is not None:
        t = pulse_phase_offset(self._pulse_tick, self._spinner_identity.phase_offset)
        spin_color = lerp_color(
            self._spinner_identity.color_a,
            self._spinner_identity.color_b,
            t,
        )
        tail.append(f"  {self._spinner_char}", style=spin_color)
    else:
        tail.append(f"  {self._spinner_char}", style="dim")   # fallback
```

`_pulse_tick` (raw integer counter) and `_pulse_t` are both PulseMixin attributes accessible on `self`. `lerp_color` and `pulse_phase_offset` are imported from `animation` — the import line already pulls from that module, just extend it. No new import lines required in `_header.py`.

### Frame cycling change

`_tick_spinner` currently uses `_SPINNER_FRAMES` from `_shared.py`. After this change it uses `self._spinner_identity.frames` (if set) or `_SPINNER_FRAMES` as fallback:

```python
def _tick_spinner(self) -> None:
    if self._completed:
        return
    frames = (
        self._spinner_identity.frames
        if self._spinner_identity is not None
        else _SPINNER_FRAMES
    )
    self._spinner_frame = (self._spinner_frame + 1) % len(frames)
    self._header._spinner_char = frames[self._spinner_frame]
    self._header.refresh()
```

---

## File changes

| File | Change |
|------|--------|
| `hermes_cli/tui/animation.py` | Add `_fnv1a_32`, `pulse_phase_offset`, `SpinnerIdentity`, `_SPINNER_FRAME_SETS`, `_SPINNER_COLOR_PAIRS`, `make_spinner_identity` |
| `hermes_cli/tui/tool_blocks/_shared.py` | Keep `_SPINNER_FRAMES` (fallback). No removal. |
| `hermes_cli/tui/tool_blocks/_streaming.py` | Accept `tool_call_id: str \| None` param; compute identity on open; store `_spinner_identity`; update `_tick_spinner` |
| `hermes_cli/tui/tool_blocks/_header.py` | Add `_spinner_identity: SpinnerIdentity \| None = None`; extend animation import to include `pulse_phase_offset`, `SpinnerIdentity`; update `_render_v4` spinner branch |
| `hermes_cli/tui/widgets/message_panel.py` | Add `tool_call_id: str \| None = None` to `open_streaming_tool_block` signature; thread it to `StreamingToolBlock(...)` |
| `hermes_cli/tui/_app_tool_rendering.py` | Pass `tool_call_id=tool_call_id` to `msg.open_streaming_tool_block()` |

No new files. No schema changes. No CSS changes.

---

## Implementation phases

### Phase A — SpinnerIdentity in animation.py

1. Add `from dataclasses import dataclass` to `animation.py` imports — not currently present
2. Add `_fnv1a_32(s: str) -> int` — FNV-1a 32-bit, module-level private
3. Add `pulse_phase_offset(tick: int, offset: float, period: int = 30) -> float` — sine phase with fractional-cycle offset applied before the trig call (no wrap discontinuity)
4. Add `SpinnerIdentity` dataclass (frozen, slots)
5. Add `_SPINNER_FRAME_SETS` tuple (4 sets)
6. Add `_SPINNER_COLOR_PAIRS` tuple (8 pairs)
7. Add `make_spinner_identity(tool_call_id: str) -> SpinnerIdentity` — accepts a non-optional string; caller guards against `None`. When `accessibility_mode()` returns True, forces frame set index 0 (standard Braille CCW) regardless of hash; color cycling remains active. **Verify `animation.py` can import `accessibility_mode` from `hermes_cli.tui.constants` without creating a circular import** — `constants.py` is a leaf module with no imports from `animation.py`, but confirm before writing the import.
8. Export `SpinnerIdentity`, `make_spinner_identity`, and `pulse_phase_offset` from `animation.py` public names

### Phase B+C — ToolHeader + StreamingToolBlock (implement together)

**These two phases must be applied atomically.** Phase B's `on_mount` sets `self._header._spinner_identity`; if `ToolHeader` doesn't yet declare that attribute (Phase C), `_render_v4` raises `AttributeError` the first time it runs. Implement C first within the same commit.

**Phase C — ToolHeader render update (do first)**

1. Add `_spinner_identity: "SpinnerIdentity | None" = None` as a **class-level attribute** on `ToolHeader`, following the same pattern as `_spinner_char: str | None = None` (not an `__init__` assignment)
2. Extend the existing animation import line to include `SpinnerIdentity` and `pulse_phase_offset` — no circular risk, `animation.py` already imported at module level for `PulseMixin` and `lerp_color`
3. Update `_render_v4` spinner branch as shown in Render path section above
4. `lerp_color` already imported — confirmed

**Phase B — Wire StreamingToolBlock (do second)**

1. `StreamingToolBlock.__init__`: add `tool_call_id: str | None = None` kwarg; store `self._spinner_identity = make_spinner_identity(tool_call_id) if tool_call_id else None`
2. `StreamingToolBlock.on_mount`: copy identity to header — `self._header._spinner_identity = self._spinner_identity`
3. Update `_tick_spinner` to use `self._spinner_identity.frames` when set
4. On `close()` / completion: do NOT clear `_spinner_identity` — header still needs it to stop with the correct color

### Phase D — Wire call chain

`tool_call_id` is the first parameter of `open_streaming_tool_block` in `_app_tool_rendering.py` (confirmed at line 160). The call chain has one intermediate hop:

```
_app_tool_rendering.py:open_streaming_tool_block(tool_call_id, ...)
  → msg.open_streaming_tool_block(label, tool_name, panel_id, is_first_in_turn)   ← in message_panel.py
    → StreamingToolBlock(label, tool_name, ...)
```

Steps:
1. In `_app_tool_rendering.py`: add `tool_call_id=tool_call_id` to the `msg.open_streaming_tool_block(...)` call
2. In `message_panel.py`: add `tool_call_id: str | None = None` to `open_streaming_tool_block` signature; thread it to `StreamingToolBlock(..., tool_call_id=tool_call_id)`

---

## Test plan

Target file: `tests/tui/test_spinner_identity.py` (new file, pure unit tests — no app required)

### Unit tests (no app, no async)

```
test_fnv1a_32_stable          — same string → same int across calls
test_fnv1a_32_distinct        — two different IDs → different ints (at least for 8 test pairs)
test_make_spinner_identity_deterministic  — same ID → identical SpinnerIdentity twice
test_make_spinner_identity_distinct      — 50 random IDs → ≥6 distinct color_a values
test_make_spinner_identity_phase_range   — phase_offset ∈ [0, 1) for 100 IDs
test_streaming_block_none_id_no_identity — StreamingToolBlock(tool_call_id=None)._spinner_identity is None (factory not called with None; caller guards)
test_frame_sets_valid_unicode — all chars in all frame sets renderable (len == 1 each)
test_color_pairs_hex_format   — all hex strings match #[0-9a-f]{6}
test_phase_spread             — 5 IDs from same prefix → phase_offsets spread > 0.05 apart (no clumping)
test_phase_continuity         — for any phase_offset, pulse_phase_offset(t, offset) and pulse_phase_offset(t+1, offset) differ by < 0.3 (no hard discontinuity across consecutive ticks)
```

### Integration tests (async, StreamingToolBlock)

```
test_streaming_block_uses_identity_frames   — open block with known ID; _tick_spinner uses correct frame set
test_streaming_block_color_changes          — after pulse phase changes, render output color string changes
test_streaming_block_fallback_no_id         — tool_call_id=None → header renders "dim" style spinner
test_concurrent_blocks_distinct_colors      — 3 blocks with different IDs at same _pulse_tick → different spinner colors (phase offset separates them)
test_identity_survives_close                — _spinner_identity still set after block completion
```

Run with:
```bash
python -m pytest tests/tui/test_spinner_identity.py -x -q --override-ini="addopts="
```

---

## Optimization summary

| Concern | Mitigation |
|---------|-----------|
| New AnimationClock subscribers per block | None added — reuses PulseMixin 15 Hz refresh already running |
| `lerp_color` + `pulse_phase_offset` per render | `lerp_color` ~0.3 µs + `math.sin` ~0.1 µs per call × 15 Hz × N blocks; for N=10: ~60 µs/s total — negligible |
| `time.monotonic()` in hot render path | NOT called — phase derived from `_pulse_tick` (raw integer counter, pre-computed by PulseMixin) |
| FNV hash at block-open time | O(len(tool_call_id)) ≈ 30 bytes — called once, never again |
| Cross-block sync (all flash together) | Phase offset from bits 8–15 of hash distributes phases across [0, 1) — non-overlapping with frame/color selectors |
| Memory per block | `SpinnerIdentity` is frozen dataclass with slots: 4 fields ≈ 120 bytes per block |
| `lerp_color` hex parse cache thrash | Each block uses same 2 hex strings for its entire lifetime — warm cache hit after first render |

---

## Resolved questions

1. **Frame set 1 (CW arc)** — `⠾⠿⠾` repeat frames are intentional. They produce a brief pause at the apex of the arc — a bounce-back cadence visually distinct from the standard CCW sweep. No change needed; verify visually before merge.
2. **tool_call_id availability** — confirmed available as the first parameter of `open_streaming_tool_block` in `_app_tool_rendering.py` (line 160). The path through `message_panel.py` is fully threaded in Phase D above.
3. **Gantt spinner** (`tools_overlay.py`) — separate rendering path, not in scope. Leaves `_GANTT_SPINNER` unchanged.
4. **Accessibility** — when `accessibility_mode()` returns True, `make_spinner_identity` always returns frame set index 0 (standard Braille CCW). Color cycling remains active — only the character set is locked. Specified in Phase A step 6.
