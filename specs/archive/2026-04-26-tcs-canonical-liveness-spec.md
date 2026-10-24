# Tool Calls — Canonical Liveness Per Phase Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** TCS audit 2026-04-26 issues A-1 (four concurrent liveness signals) and A-2 (stall vs spinner contradiction)
**Test file:** `tests/tui/test_tool_canonical_liveness.py`
**Estimated tests:** 16

---

## Summary

A streaming tool call has four concurrent "is this thing alive?" signals. None of them is canonical:

1. **Header icon `PulseMixin`** — animated color lerp on the tool-icon glyph.
2. **Header tail `_spinner_char`** — extra braille-frame character segment in the chip rail.
3. **`ToolCallHeader` phase chip** — `…starting` for ~0.8s, `…finalizing` after a 250ms guard during COMPLETING.
4. **Body microcopy line** — `▸ 12 lines · 3.4 kB · 200 kB/s` updated per line.

Plus a fifth: the focused panel's gutter highlight `┃`. The user must integrate all of these to know what state the call is in. There is no single canonical surface for any phase.

This spec assigns each phase a single canonical signal, deletes the redundant ones, and resolves A-2 (stall indicator runs alongside the spinner — the spinner should freeze when stalled).

| Phase                     | Canonical signal                                           | Removed redundancies                              |
|---------------------------|------------------------------------------------------------|---------------------------------------------------|
| GENERATED                 | dim icon, no animation                                     | (nothing was animated yet)                         |
| STARTED                   | `…starting` chip + dim icon                                | header tail spinner char (was redundant w/ chip)   |
| STREAMING                 | pulse on icon + body microcopy                             | header tail spinner char (redundant w/ pulse)      |
| COMPLETING                | `…finalizing` chip                                         | pulse continues briefly — stops at chip mount       |
| DONE / ERROR / CANCELLED  | settled icon (color encodes outcome)                       | pulse off, microcopy cleared, chips off            |
| stalled (any)             | static icon + `⚠ stalled?` in microcopy                    | pulse freezes (was running)                        |

---

## CL-1 — Delete header tail spinner-char segment

### Problem

`tool_blocks/_header.py:270–282`:

```python
if self._spinner_char is not None:
    if self._spinner_identity is not None:
        _phase = pulse_phase_offset(self._pulse_tick, self._spinner_identity.phase_offset)
        spin_color = lerp_color(...)
        tail_segments.append(("spinner", Text(f"  {self._spinner_char}", style=spin_color)))
    else:
        tail_segments.append(("spinner", Text(f"  {self._spinner_char}", style="dim")))
```
The branch extends through line 282; lines 270–282 inclusive must be removed.

The spinner segment runs an *additional* animated character in the chip rail while the icon is *already* pulsing. Two animated elements per streaming block. The spinner segment's per-tool color (from `_spinner_identity`) duplicates the icon pulse color.

### Fix

Delete the spinner segment entirely; rely on icon pulse for the streaming animation:

```python
# _header.py — REMOVE lines 270–282 (the entire spinner branch).
#
# The else block (lines 283–302) covers: _primary_hero rendering, stats,
# line count, affordances, duration, flash_msg, exit code, remediation.
# That entire block becomes unconditional — lift all its content up one
# indent level, remove the enclosing `else:`. No logic changes to the
# content itself.
```

Also update `_streaming.py` to skip setting `_spinner_char`:

```python
# _streaming.py — DELETE on_mount line 184:
#   self._header._spinner_char = frames[0]
# DELETE _tick_spinner registration (line 189) and the method definition.
# DELETE complete()'s line 321:
#   self._header._spinner_char = None
```

`_spinner_char` and `_spinner_identity` attributes on `ToolHeader` remain (cheap deletion; tests reference them); set `_spinner_char` always-None going forward. Two `_spinner_char` checks in `on_click` must be updated (CL-3 owns this):

- **Line 527** — `if self._spinner_char is not None:` → `if self._streaming_phase:`
- **Line 539** — `and self._spinner_char is None` → `and not self._streaming_phase:`

### Tests (4)

- `test_no_spinner_segment_during_streaming` — start streaming block; `_render_v4()` segment names exclude `"spinner"`.
- `test_no_spinner_timer_registered` — construct a `StreamingToolBlock`; assert `_spinner_timer is None` after `on_mount` completes (i.e., `set_interval` is never called with `_tick_spinner`).
- `test_pulse_starts_on_streaming` — `_pulse_start()` called by `on_mount`.
- `test_pulse_stops_on_complete` — `_pulse_stop()` called by `complete()`.

---

## CL-2 — Phase chip exclusivity: STARTED chip shown only when not yet STREAMING

### Problem

`tool_blocks/_header.py:839–845` (ToolCallHeader.set_state):

```python
if new_state == ToolCallState.STARTED:
    if self.is_attached:
        self._phase_chip_timer = self.set_timer(0.8, self._clear_phase_chip)
elif new_state == ToolCallState.COMPLETING:
    if self.is_attached:
        self._completing_chip_timer = self.set_timer(0.251, self._render_phase_chip)
```

`…starting` shows for 0.8s after STARTED. If output begins streaming within 0.8s, the chip lingers while the icon pulse + microcopy are *also* signaling "alive." Three concurrent signals for the first <1s.

### Fix

Make the chip self-clear on STREAMING entry rather than waiting for 0.8s:

```python
# _header.py — replacement for set_state lines 819–847

def set_state(self, new_state: "Any") -> None:
    from hermes_cli.tui.services.tools import ToolCallState

    prev = self._view.state
    # Exit logic
    if prev == ToolCallState.STARTED:
        if self._phase_chip_timer is not None:
            self._phase_chip_timer.stop()
            self._phase_chip_timer = None
    elif prev == ToolCallState.COMPLETING:
        if self._completing_chip_timer is not None:
            self._completing_chip_timer.stop()
            self._completing_chip_timer = None
        if self.is_attached:
            self._finalizing_chip.display = False

    self._view.state = new_state

    # Entry logic
    if new_state == ToolCallState.STARTED:
        if self.is_attached:
            # Still self-expire after 0.8s as a backstop, but STREAMING entry
            # also clears the chip immediately (see prev==STARTED branch).
            self._phase_chip_timer = self.set_timer(0.8, self._clear_phase_chip)
    elif new_state == ToolCallState.STREAMING:
        # NEW branch — does not exist today. STREAMING owns the liveness
        # surface (pulse + microcopy). Clear any lingering …starting chip.
        if self.is_attached:
            self._phase_chip.display = False
    elif new_state == ToolCallState.COMPLETING:
        if self.is_attached:
            self._completing_chip_timer = self.set_timer(0.251, self._render_phase_chip)

    self._render_phase_chip()
```

### Behavior table

| Transition                      | Action                                            |
|---------------------------------|---------------------------------------------------|
| GENERATED → STARTED             | show `…starting` chip; arm 0.8s backstop timer    |
| STARTED → STREAMING             | hide `…starting` chip immediately (pulse takes over)|
| STARTED → COMPLETING (no output)| hide `…starting`; arm 250ms `…finalizing` timer    |
| STREAMING → COMPLETING          | arm 250ms `…finalizing` timer; pulse continues     |
| COMPLETING → DONE/ERROR         | clear `…finalizing`; pulse stops; icon settles     |

### Tests (4)

- `test_starting_chip_clears_on_streaming_entry` — STARTED → STREAMING; chip hidden.
- `test_starting_chip_self_expires_after_0_8s` — STARTED only; 0.8s timer fires; chip hidden.
- `test_finalizing_chip_armed_on_completing` — set_state(COMPLETING) → 251ms timer set.
- `test_finalizing_chip_cleared_on_done` — COMPLETING → DONE; chip hidden.

---

## CL-3 — `_streaming_phase` is the canonical liveness flag for header

### Problem

`tool_blocks/_header.py` checks `self._spinner_char is not None` in multiple places (`on_click:527`, `_render_v4:240`) as a stand-in for "is this streaming?" After CL-1 deletes the spinner char, these checks still need to know the phase. Today the header reads phase indirectly through several flags (`_spinner_char`, `_is_complete`, `_tool_icon_error`).

### Fix

Add a single `_streaming_phase: bool` flag on ToolHeader, set/cleared by StreamingToolBlock when pulse starts/stops:

```python
# _header.py — ToolHeader.__init__, after self._spinner_char (line 100)
self._streaming_phase: bool = False
self._pulse_paused: bool = False   # also add here (used by CL-4)

# Replace `if self._spinner_char is not None:` checks:
#   _render_v4:206  (inside accessible-mode block)  →  if self._streaming_phase:
#   _render_v4:240  (icon-pulse branch)             →  if self._streaming_phase:
#   on_click:527                                    →  if self._streaming_phase:
#   on_click:539  (`and self._spinner_char is None`) →  and not self._streaming_phase:
# Line 270 is deleted entirely by CL-1; no substitution needed.

# _streaming.py — on_mount, after _pulse_start():
self._header._streaming_phase = True

# _streaming.py — complete(), after _pulse_stop():
self._header._streaming_phase = False
```

### Tests (3)

- `test_streaming_phase_true_on_mount`
- `test_streaming_phase_false_after_complete`
- `test_on_click_uses_streaming_phase_not_spinner_char`

---

## CL-4 — Pulse freezes when stalled

### Problem

`hermes_cli/tui/streaming_microcopy.py:82` appends `⚠ stalled?` to microcopy when output stalled 5s+. Meanwhile the icon pulse continues, contradicting the indicator.

The `stalled` flag is computed inside `_update_microcopy` at **lines 474–478** (method starts at line 445):

```python
stalled = (
    not self._completed
    and self._last_line_time > 0.0
    and (time.monotonic() - self._last_line_time) > 5.0
)
```

### Fix

When stalled is detected in `_update_microcopy`, set `_header._pulse_paused = True`. Resume on next line:

```python
# _streaming.py — _update_microcopy, immediately after the stalled computation

# Note: _update_microcopy is throttled (fires ~10 Hz). Pause/resume lags up
# to one tick (~100ms) behind actual stall state, which is acceptable.

if stalled and not self._header._pulse_paused:
    self._header._pulse_paused = True
elif not stalled and self._header._pulse_paused:
    self._header._pulse_paused = False
# ... existing microcopy rendering continues unchanged
```

Also add `_pulse_paused: bool = False` as an explicit attribute on `ToolHeader.__init__` (alongside `_streaming_phase` from CL-3) so the direct attribute access above is safe.

`_pulse_paused` does **not** exist in `PulseMixin` today. Adding the guard in `animation.py` is **required** as part of this spec, not optional:

```python
# animation.py — PulseMixin._pulse_step (prepend guard at top of method)
def _pulse_step(self) -> None:
    if getattr(self, "_pulse_paused", False):
        return
    # existing step logic unchanged
```

### Tests (3)

- `test_pulse_paused_on_stall`
- `test_pulse_resumed_on_new_line_after_stall`
- `test_pulse_tick_skipped_when_paused`

---

## CL-5 — Microcopy cleared on terminal state (housekeeping)

### Problem

`_clear_microcopy_on_complete` exists (`_streaming.py:362`) and is called by `complete()`. CANCELLED state is handled by `ToolCallHeader.set_state()`, not `StreamingToolBlock`, so it does not touch microcopy. The only terminal-state code path in `StreamingToolBlock` is `complete()` — confirm it always clears microcopy and that no CL change accidentally bypasses it.

### Fix

`complete()` is the only terminal-state entry point in `StreamingToolBlock` (no `cancel()` method exists; CANCELLED is handled by `ToolCallHeader.set_state()` at a different layer). `complete()` already calls `_clear_microcopy_on_complete()` at line 334. No production code change needed.

The single test verifies the existing path is not accidentally broken by the other CL changes.

### Tests (1)

- `test_microcopy_cleared_on_complete` — call `complete()`; assert `_microcopy_active is False`.

---

## CL-6 — Spinner identity → SkinColors integration (M-3 partial)

### Problem

`_spinner_identity` (color_a, color_b, phase_offset) is generated per tool_call_id with no documentation, no skin override, and no semantic mapping. After CL-1 deletes the spinner segment, `_spinner_identity` is only consumed by the icon pulse (lerp_color between color_a and color_b for the icon glyph).

### Fix

Replace per-call random-ish identity with a skin-driven mapping by tool category. Pull the pulse colors from `SkinColors.tier_accents` keyed by category:

```python
# animation.py or wherever make_spinner_identity lives —
# replacement for SpinnerIdentity construction

def make_spinner_identity(tool_call_id: str, category: "ToolCategory | None" = None) -> SpinnerIdentity:
    """Per-category pulse identity. Skin-driven via tier_accents.

    Falls back to default running-icon color when category not provided
    (back-compat for code paths that haven't migrated).
    """
    from hermes_cli.tui.body_renderers._grammar import SkinColors
    from hermes_cli.tui.tool_category import display_tier_for   # already exists
    skin = SkinColors.default()
    if category is None:
        return SpinnerIdentity(
            color_a=skin.icon_dim,
            color_b=skin.accent,
            phase_offset=0.0,
            frames=_SPINNER_FRAMES,
        )
    accent = skin.tier_accents.get(display_tier_for(category), skin.accent)
    return SpinnerIdentity(
        color_a=skin.icon_dim,
        color_b=accent,
        phase_offset=0.0,   # synchronized: all active calls pulse in unison (was per-call varied)
        frames=_SPINNER_FRAMES,
    )
```

The frames list stays for the icon-glyph cycling (used inside the icon style logic). Phase offset becomes 0.0 — every active tool call pulses in unison instead of each at a randomised offset. Visual outcome: a single quiet pulse on each running icon, color encoding category.

**Call site migration** — `_streaming.py:130` is the only caller. `StreamingToolBlock` does not have a `_category` attribute today; derive it at the call site from `on_mount()`'s existing `spec_for()` result:

```python
# _streaming.py — on_mount, replace line 130
# Before:
self._header._spinner_identity = make_spinner_identity(tool_call_id)
# After (_spec is the local variable from the spec_for() call at on_mount line ~215):
self._header._spinner_identity = make_spinner_identity(
    tool_call_id, category=getattr(_spec, "category", None)
)
```

No new attribute on `StreamingToolBlock` is needed — `_spec` is a local variable already in scope at on_mount line ~215.

### Tests (1)

- `test_spinner_identity_uses_skin_tier_accent_for_category`

---

## Implementation order

1. **CL-3** first — add `_streaming_phase` flag and replace all `_spinner_char` checks. Doesn't change visible behavior; unblocks CL-1. Do not land CL-1 without this — deleting the spinner segment while `_spinner_char` checks are still present creates an untestable interim state.
2. **CL-1** — delete spinner segment (lines 270–282) + spinner timer. Visible change. Requires CL-3 complete.
3. **CL-2** — phase chip exclusivity. Independent, can land in parallel with CL-1.
4. **CL-4** — pulse-stall coordination. Depends on CL-1 (pulse is the only animation now).
5. **CL-5** — terminal-state microcopy cleanup. Audit pass.
6. **CL-6** — spinner identity simplification. Last; pure deletion of randomness.

---

## Test file layout

```python
# tests/tui/test_tool_canonical_liveness.py

class TestNoTailSpinner:                  # CL-1, 4 tests
class TestPhaseChipExclusivity:           # CL-2, 4 tests
class TestStreamingPhaseFlag:             # CL-3, 3 tests
class TestPulseStallCoordination:         # CL-4, 3 tests
class TestMicrocopyTerminalCleanup:       # CL-5, 1 test
class TestSpinnerIdentitySkinDriven:      # CL-6, 1 test
# Total: 16 tests
```

Tests for CL-1 / CL-3 are pure widget construction + render assertions. CL-2 / CL-4 require timer-driven tests — use `pilot.pause(0.9)` to advance past the 0.8s starting-chip backstop. Memory feedback_plan_panel_test_pending_state notes that long pauses are acceptable for non-blocking animations; the existing 0.251s and 0.8s timers in this code path are tested by the lifecycle-legibility (LL-1..LL-6) suite, so this spec inherits those patterns.

---

## Cross-cutting note

After this spec lands, the user surface for liveness is:

| Phase                  | Visible signal                              | Pulse | Chip | Microcopy |
|------------------------|---------------------------------------------|-------|------|-----------|
| GENERATED              | dim icon                                    | off   | off  | off       |
| STARTED                | dim icon + `…starting`                      | off   | on   | off       |
| STREAMING              | pulse + microcopy                            | on    | off  | on        |
| STREAMING (stalled)    | static icon + `… ⚠ stalled?` in microcopy   | paused| off  | on        |
| COMPLETING             | pulse + `…finalizing` (after 250ms)         | on    | on   | off       |
| DONE                   | settled icon (success color)                 | off   | off  | off       |
| ERROR                  | settled icon (error color)                   | off   | off  | off       |
| CANCELLED              | settled icon + `cancelled` chip              | off   | on   | off       |

Each phase has at most two simultaneous signals; STREAMING (pulse + microcopy) is the only multi-source case and they answer different questions ("is anything happening" vs "what specifically"). No phase has more than one chip.
