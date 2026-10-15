# Audit 1 — Phase Legibility & Liveness Architecture Spec

**Status:** IMPLEMENTED

**Sources:** Hermes TUI Audit 1 (`2026-04-24-tui-audit-1-agent-state.md`) issues A1, A2, A4, A5, A9
**Branch target:** `feat/textual-migration`
**Files touched:** `app.py`, `hermes_cli/tui/agent_phase.py` (new), `widgets/nameplate.py`, `widgets/thinking.py`, `widgets/status_bar.py`, `widgets/plan_panel.py`, `services/watchers.py`, `services/io_service.py`, `services/tool_rendering.py`
**Test file:** `tests/tui/test_audit1_phase_legibility.py`
**Total tests:** 32

---

## Issue inventory

| ID | Severity | Theme | Problem |
|----|----------|-------|---------|
| A1 | P0 | PHASE-LEGIBILITY     | No phase model — user cannot distinguish reasoning / streaming / tool-exec |
| A2 | P0 | REDUNDANT-LIVENESS   | Three pulse animations all signal "alive" simultaneously |
| A4 | P1 | REAL-ESTATE-WASTE    | ThinkingWidget DEEP mode (5 rows) shows for all REASONING, not just long waits |
| A5 | P1 | REDUNDANT-LIVENESS   | PlanPanel chip duplicates StatusBar running/done counts |
| A9 | P1 | PHASE-LEGIBILITY     | ThinkingWidget STARTED substate has no user-visible signal |

**Dependency graph:**
```
A1 (status_phase reactive) ← A2 (nameplate watches phase)
A4 (DEEP only LONG_WAIT) — independent ThinkingWidget change
A5 (chip semantics) — independent PlanPanel change
A9 (STARTED label) — independent ThinkingWidget change
```

Implement A1 first; A2 depends on it. A4, A5, A9 are independent.

---

## A1 — Add `status_phase` reactive enum

### Background

The only app-level phase signals are `agent_running: bool` and `status_streaming: bool`. There is no way to distinguish:
- Model reasoning between tool calls (wait)
- Token streaming to output (read)
- Tool executing (could interrupt if hung)
- Waiting for tool result (wait)

A user watching the screen during a 30-second reasoning pause vs a 30-second `Bash` execution sees identical UI. The interrupt decision critically depends on this distinction.

### Design

#### New module: `hermes_cli/tui/agent_phase.py`

```python
class Phase:
    IDLE      = "idle"
    REASONING = "reasoning"   # model generating (not yet streaming prose)
    STREAMING = "streaming"   # prose tokens flowing to output
    TOOL_EXEC = "tool_exec"   # tool call dispatched, waiting for result
    ERROR     = "error"       # status_error is set
```

Plain string constants (not `Enum`) to avoid import cycles and reactive serialization friction. Import as `from hermes_cli.tui.agent_phase import Phase`.

#### New reactive in `app.py`

```python
from hermes_cli.tui.agent_phase import Phase

class HermesApp(App):
    status_phase: reactive[str] = reactive(Phase.IDLE)
```

#### Transition rules

| Event | New phase | Driven by |
|---|---|---|
| `agent_running` False→True | `REASONING` | `watch_agent_running(True)` |
| `agent_running` True→False | `IDLE` | `watch_agent_running(False)` |
| First prose token in turn | `STREAMING` | `IOService.consume_output` fires `on_streaming_start` hook |
| Last prose token in turn | `REASONING` | `IOService.consume_output` fires `on_streaming_end` hook (if still running) |
| Tool block mounted | `TOOL_EXEC` | `ToolRenderingService.mount_tool_block` |
| Tool block closed (result received) | `REASONING` | `ToolRenderingService` close path (if still running) |
| `status_error` `""` → non-empty | `ERROR` | `WatchersService.on_status_error` |
| `status_error` non-empty → `""` | previous phase (or `IDLE`) | `WatchersService.on_status_error` |

**Rule for streaming→reasoning revert:** In `on_streaming_end` hook callback, set `status_phase = Phase.REASONING` only if `agent_running` is still True. If agent stopped between streaming_start and streaming_end events (rare race), set to `IDLE`.

**Rule for tool_exec→reasoning revert:** In `ToolRenderingService` close path, set `status_phase = Phase.REASONING` only if `agent_running`. Same race guard.

**Rule for multiple concurrent tools:** If a second tool mounts while phase is already `TOOL_EXEC`, phase stays `TOOL_EXEC`. Phase reverts to `REASONING` only when the last open tool block closes.

Track open tool count: `_open_tool_count: int = 0` on `ToolRenderingService`. Increment on mount, decrement on close. Revert to `REASONING` only when `_open_tool_count == 0 and agent_running`.

**Rule for error phase:** `ERROR` is orthogonal — it can overlay any running phase. On `on_status_error(value)`: if `value`, set `status_phase = Phase.ERROR`. On `on_status_error("")`: restore to `_phase_before_error` (stored on error set). `_phase_before_error: str = Phase.IDLE` on `WatchersService`.

#### `watch_status_phase` on `HermesApp`

Add to `app.py` (inline watcher, not a service):
```python
def watch_status_phase(self, phase: str) -> None:
    # No rendering here — widgets subscribe independently via cross-widget watch()
    pass  # placeholder; may add CSS class if needed later
```

CSS class on app root (optional, for TCSS gating):
```python
def watch_status_phase(self, old: str, new: str) -> None:
    if old:
        self.remove_class(f"--phase-{old}")
    self.add_class(f"--phase-{new}")
```

This lets TCSS rules use `HermesApp.--phase-tool-exec ToolPanel { ... }` selectors without Python-side watchers in every widget.

### Tests (A1)

- `test_a1_phase_idle_on_init` — fresh app, assert `status_phase == Phase.IDLE`.
- `test_a1_phase_reasoning_on_turn_start` — set `agent_running=True`, assert `status_phase == Phase.REASONING`.
- `test_a1_phase_idle_on_turn_end` — set `agent_running=False`, assert `status_phase == Phase.IDLE`.
- `test_a1_phase_streaming_on_streaming_start` — fire `on_streaming_start` hook while running, assert `Phase.STREAMING`.
- `test_a1_phase_reasoning_on_streaming_end` — fire `on_streaming_end` while still running, assert `Phase.REASONING`.
- `test_a1_phase_tool_exec_on_tool_mount` — call `mount_tool_block` mock, assert `Phase.TOOL_EXEC`.
- `test_a1_phase_reasoning_after_last_tool_closes` — open tool, close it (running), assert `Phase.REASONING`.
- `test_a1_phase_tool_exec_stays_with_two_open_tools` — open two tools, close one, assert still `Phase.TOOL_EXEC`.
- `test_a1_phase_error_on_status_error` — set `status_error="fail"`, assert `Phase.ERROR`.
- `test_a1_phase_restores_after_error_clear` — set error while in STREAMING, clear error, assert `Phase.STREAMING`.

---

## A2 — Gate nameplate pulse on `status_phase`

### Background

Three simultaneous pulse animations all signal "alive":
1. `AssistantNameplate._render_active_pulse` — sine wave on name, continuous during any active phase.
2. `StatusBar PulseMixin._pulse_t` — lerp on `●` glyph + shimmer on "running".
3. `ThinkingWidget._AnimSurface` braille + `_LabelLine` stream effect.

All animate at independent rates during reasoning. None are visible during streaming (ThinkingWidget deactivates; nameplate should too). During tool exec, the user's eye should be on the ToolPanel output, not the nameplate.

### Design

`AssistantNameplate` adds a cross-widget watcher on `app.status_phase`:

```python
def on_mount(self) -> None:
    # ... existing setup ...
    self.watch(self.app, "status_phase", self._on_phase_change)

def _on_phase_change(self, phase: str) -> None:
    if phase == Phase.REASONING:
        self._activate_pulse()          # existing active pulse
    elif phase in (Phase.STREAMING, Phase.TOOL_EXEC):
        self._pause_pulse()             # new: pause without deactivating
    elif phase == Phase.IDLE:
        self._activate_idle_phase()     # existing idle phase
    elif phase == Phase.ERROR:
        pass  # A3 spec handles error state via lifecycle hook
```

**New `_pause_pulse()` method:**
```python
def _pause_pulse(self) -> None:
    """Stop the animation timer but keep --active CSS class.
    
    Used during STREAMING and TOOL_EXEC phases where the nameplate should
    signal "turn in progress" visually (via --active color) without competing
    with output or tool-block animations.
    """
    self._pulse_stop()
    # --active stays; only the timer is cancelled
    # Next on_phase_change will start or transition as appropriate
```

**StatusBar:** No change. StatusBar `●` shimmer continues for all `agent_running=True` states — it is the primary liveness indicator (low-prominence, bottom bar). The goal is to silence the nameplate (top-area, higher visual weight), not StatusBar.

**Phase transition effect:** On any phase change, nameplate renders a single 200ms "morph" — rapid brightness up then normal — to visually acknowledge the transition. This replaces the continuous pulse with transition-only motion.

```python
def _activate_pulse(self) -> None:
    # ... existing timer start for active pulse ...
    # Add: brief morph on activate
    self._phase = 0.0  # reset phase to start of sine cycle
```

No new CSS needed (uses existing `--active` class and `_render_active_pulse`).

### Tests (A2)

- `test_a2_nameplate_pauses_on_streaming` — set `status_phase=Phase.STREAMING`, assert `_pulse_timer` is None / not running.
- `test_a2_nameplate_active_stays_on_streaming` — same, assert `--active` CSS class still present.
- `test_a2_nameplate_pauses_on_tool_exec` — set `status_phase=Phase.TOOL_EXEC`, assert timer paused.
- `test_a2_nameplate_resumes_on_reasoning` — set `Phase.STREAMING` then `Phase.REASONING`, assert pulse timer running.
- `test_a2_nameplate_idle_on_idle_phase` — set `Phase.IDLE`, assert `_activate_idle_phase` called.

---

## A4 — DEEP mode gated on a separate long-wait threshold (2 min)

### Background

`ThinkingWidget._resolve_mode()` returns `DEEP` (5 rows: 4 anim + 1 label) for any terminal ≥100 cols when config allows it. DEEP mode is the only place the braille anim engines (matrix_rain, sierpinski, wireframe_cube, etc.) actually show — it is an intentional "ambient display" feature for extended waits. The problem is the threshold: currently DEEP activates at `_cfg_long_wait_after_s` (default 8s), which is too eager — a brief inter-tool reasoning pause briefly expands to 5 rows and immediately collapses when the next chunk arrives.

DEEP earns its space after ~2 minutes: the user has clearly stepped away or is doing something else, and the ambient animation is welcome rather than intrusive.

### Design

Add a separate config key `tui.thinking.deep_after_s` (default `120`, i.e. 2 minutes) distinct from `_cfg_long_wait_after_s` (8s). Gate `_resolve_mode()` on elapsed time rather than substate:

```python
# In _load_config() / on_mount:
self._cfg_deep_after_s: float = float(
    _cfg.get("tui", {}).get("thinking", {}).get("deep_after_s", 120.0)
)

def _resolve_mode(self) -> ThinkingMode:
    if self.app.has_class("reduced-motion"):
        return ThinkingMode.LINE
    if getattr(self.app, "compact", False):
        return ThinkingMode.COMPACT
    w = self.app.size.width
    if 0 < w < 70:
        return ThinkingMode.LINE
    if 0 < w < 100:
        return ThinkingMode.COMPACT
    # DEEP only after extended wait — the anim engines are the payoff for waiting
    elapsed = time.monotonic() - getattr(self, "_substate_start", time.monotonic())
    if elapsed < self._cfg_deep_after_s:
        return ThinkingMode.COMPACT
    return ThinkingMode.DEEP
```

`_substate_start` is already set when LONG_WAIT is entered — use it directly. LONG_WAIT itself still triggers the label escalation at 8s as before; DEEP is just a later visual promotion within the same wait.

**Mode transition:** When elapsed crosses `_cfg_deep_after_s`, the next `_resolve_mode()` call returns DEEP. The existing `_on_substate_change` / `_tick` logic handles the COMPACT→DEEP transition. No new tick needed — mode is re-resolved on each tick anyway.

**Collapse on streaming:** `deactivate()` fires and the widget hides immediately — DEEP mode collapses naturally regardless of how long it was shown.

**Config override:** Users who want DEEP earlier can set `tui.thinking.deep_after_s: 30`. Users who never want it can set a very large value or use `density: compact`.

### Tests (A4)

- `test_a4_deep_requires_deep_threshold` — set `_substate_start` to `now - 60`, `_cfg_deep_after_s=120`, width=120; assert `_resolve_mode() == ThinkingMode.COMPACT`.
- `test_a4_deep_after_threshold` — set `_substate_start` to `now - 130`, `_cfg_deep_after_s=120`, width=120; assert `_resolve_mode() == ThinkingMode.DEEP`.
- `test_a4_deep_still_gated_by_width` — elapsed > threshold but width=80; assert `_resolve_mode() != ThinkingMode.DEEP`.
- `test_a4_deep_config_override` — set `_cfg_deep_after_s=30`, elapsed=35; assert DEEP returned.
- `test_a4_compact_below_threshold` — elapsed=10, any threshold >10; assert COMPACT returned (not DEEP).

---

## A5 — PlanPanel chip: show next-tool-name, drop running/done counts

### Background

Collapsed PlanPanel chip shows:
```
Plan ▸ {pending}⏵ {running}▶ {done}✓ {errors}✗ ${cost}
```

- `running▶` and `done✓` duplicate StatusBar `●` (running) and are low-value counts.
- `pending⏵` count without the *name* of what's next is weak — it says "3 more things" but not "next: WebSearch".
- The unique-to-PlanPanel signal is queue *order* and tool identity. That belongs in the chip.

### Design

Update `_rebuild_header` / `update_header` to produce:

```
Plan ▸  next: {next-tool-name}  {pending-remaining}⏵  {errors}✗  ${cost}
```

When no pending entries: `Plan ▸  all done`.
When no entries at all (before plan arrives): `Plan ▸  —`.

**`next-tool-name` resolution:**
```python
# In _rebuild_header / update_header:
next_name = ""
for entry in calls:
    if entry.state == PlanState.PENDING:
        next_name = entry.tool_name  # first PENDING entry
        break
```

**`pending-remaining`** = count of `PlanState.PENDING` entries (does NOT include RUNNING — user sees RUNNING in StatusBar).

**Drop:** `running▶` count segment, `done✓` count segment.

**Keep:** `errors✗` count (unique signal — error count not shown in StatusBar), `${cost}` (no overlap).

**Chip segments (new order):**
1. `Plan ▸` — always
2. `next: {tool_name}` or `all done` — primary signal
3. `{pending}⏵` — remaining count, only if > 0
4. `{errors}✗` — only if > 0
5. `${cost}` — only if > 0

**`update_header` new signature:**
```python
def update_header(
    self,
    collapsed: bool,
    running: bool,       # kept for "Plan ▸ running" label in non-collapsed header
    pending: int,
    done: int,           # kept for non-collapsed expanded header
    errors: int = 0,
    cost_usd: float = 0.0,
    next_tool_name: str = "",   # NEW
) -> None:
```

Non-collapsed header (expanded PlanPanel) retains the existing full breakdown — the chip semantics change only affects the collapsed `update_header` code path.

### Tests (A5)

- `test_a5_chip_shows_next_tool_name` — pass `next_tool_name="WebSearch"`, collapsed=True; assert `"WebSearch"` in rendered chip.
- `test_a5_chip_no_running_count` — pass `running=1`; assert `"▶"` NOT in collapsed chip.
- `test_a5_chip_no_done_count` — pass `done=5`; assert `"✓"` NOT in collapsed chip.
- `test_a5_chip_errors_shown` — pass `errors=2`; assert `"✗"` in collapsed chip.
- `test_a5_chip_all_done_when_no_pending` — pass `next_tool_name=""`, `pending=0`; assert `"all done"` in chip.
- `test_a5_chip_empty_before_plan` — no calls; assert `"—"` or similar placeholder in chip.

---

## A9 — ThinkingWidget STARTED substate shows "Connecting…"

### Background

ThinkingWidget STARTED substate lasts 0.5s before transitioning to WORKING. STARTED triggers the D-2 effect swap (flash → breathe) which is the visual signal that the model connection is established. But the label reads the same as WORKING ("Thinking…") — so the only observable change to the user is a calm animation swap they likely won't notice.

The STARTED substate exists to bridge the gap between `activate()` call and the model's first token. Making the label distinct converts this into a legible signal: "I'm connecting, watch for Thinking… when I'm ready."

### Design

Change the label rendered during `--started` substate from the same string as `--working` to `"Connecting…"`:

```python
# In _get_label_text() or the label rendering path:
def _get_label_text(self) -> str:
    if self._substate == "--started":
        return "Connecting…"
    if self._substate == "--working":
        return "Thinking…"
    if self._substate == "--long-wait":
        n = int(time.monotonic() - self._substate_start)
        prefix = _escalate_label(n)  # existing escalation logic
        return f"{prefix}… ({n}s)"
    return ""
```

No substate removal. STARTED stays 0.5s; its role is now "connecting" visual (flash effect + "Connecting…" label) before settling to WORKING ("Thinking…" + breathe). The D-2 effect swap now pairs semantically with the label change.

**Deterministic guard:** Under `HERMES_DETERMINISTIC=1`, `activate()` skips the timer and goes directly to WORKING — "Connecting…" is never shown. This is correct: deterministic mode skips time-dependent transitions.

### Tests (A9)

- `test_a9_started_label_is_connecting` — set `_substate="--started"`, assert `_get_label_text() == "Connecting…"`.
- `test_a9_working_label_is_thinking` — set `_substate="--working"`, assert `"Thinking…"` in `_get_label_text()`.
- `test_a9_long_wait_label_has_elapsed` — set `_substate="--long-wait"`, mock monotonic to return start+10; assert `"(10s)"` in label.
- `test_a9_deterministic_skips_started` — set `HERMES_DETERMINISTIC=1`, call `activate()`, assert `_substate != "--started"` immediately.

---

## Commit plan

Two commits:
1. `feat(tui): add status_phase reactive — A1` — agent_phase.py + app.py reactive + transition wiring in services
2. `fix(tui): phase legibility polish — A2/A4/A5/A9` — nameplate watcher + DEEP gate + chip semantics + STARTED label

**`EXPECTED_SNAPSHOT` update required (RX4 Phase D enforcement):** A1 adds no new `h.register()` calls. A2 adds no new hooks (uses `self.watch()`). A3 (in error-prominence spec) adds two new registrations to `AssistantNameplate.on_mount` — that spec's `EXPECTED_SNAPSHOT` update applies there.

**`test_plan_panel_p1.py` `TestErrorCountInChip` must be updated** for A5 chip semantics changes (running/done count assertions will fail).
