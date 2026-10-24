# Thinking widget — Label liveness signals Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `bbb25f9289c` (code claims rechecked on `186331488fd`)
**Concept owners:** `docs/motion-concept.md` (DRAFT v0.5): CHROME owner row
and design voice ("is the harness alive, what phase is it in");
`docs/concept.md` (v3.12): "PHASE transition model" (read-only use)
**Addresses:** `ThinkingWidget.on_token_delta` has no caller; "Connecting…"
holds for 5 s while reasoning streams; five pre-existing targeted test
failures (report on fix `4f905ed8fc3`, 2026-10-16)
**Test file:** `tests/tui/test_thinking_label_liveness.py` (new)
**Estimated tests:** 6 new (9 parameterized cases), 2 changed tests, 3 changed helpers

---

## Summary

The thinking label shows "Connecting…" until the first token arrives or 5 s
pass. The only token signal, `ThinkingWidget.on_token_delta`, has no caller,
so the label always waits 5 s, even when reasoning or a tool call starts
after 1 s. The LONG_WAIT stall marker ("◌ stalled?") reads the same unset
value and never appears. This spec feeds agent activity (reasoning and tool
calls) from `ToolRenderingService` to the widget, keeps a running tool from
reading as a stall, and repairs the five stale test stubs that keep the
targeted thinking tests red.

## Scope and owners

In scope: `hermes_cli/tui/widgets/thinking.py`,
`hermes_cli/tui/services/tools.py` (one timestamp and one read-only
property), and the named tests.

`services/tools.py` is a tool-block owner path. This spec adds no PHASE
transition, axis value, or view-state field. `tool_running` reads view
states that `ToolRenderingService` already owns as the single transition
owner (`docs/concept.md` "PHASE transition model"). Per `.claude/CLAUDE.md`,
`tests/tui/test_invariants.py`, `test_tool_call_state_machine.py`, and
`test_tool_call_lifecycle_regression.py` must stay green.

Motion is unchanged: the label effect, its gate (`Channel.SHIMMER`,
`Tier.EXPRESSIVE`), and its clock subscription stay as
`thinking.py:1167-1193` defines them. This spec changes only which label
text appears and when.

Exclusions: the deactivate rule at `services/io.py:142-150` (first content
chunk) does not change. The stall threshold `STALL_THRESHOLD_S = 30.0`
(`stall_level.py:11`) does not change. With no activity in a turn, the
marker stays hidden, as today (`test_ss_phrasing.py` depends on it).

---

## TLL-1 — End "Connecting…" on the first agent activity

### Problem

`_can_advance_from_started` (property, `thinking.py:1031-1038`) is True when
`_last_token_time` is set or 5 s have passed. Only `on_token_delta`
(line 1040) sets `_last_token_time`, and no production code calls it
(`grep -rn on_token_delta hermes_cli/` finds only the definition). The
widget stays visible across reasoning and tool calls
(`widgets/message_panel.py:195-201`). With the e2e fake server
(`~/.hermes/tui-e2e-harness/fake_server.py`), reasoning starts at 3 s, but
the label reads "Connecting…" until 5 s.

`activate()` does not reset `_last_token_time`; only `__init__` sets it
(line 535). Once a signal exists, a value from the previous turn would skip
STARTED on the next turn.

### Fix

In `ToolRenderingService.__init__` (`tools.py:499`), add
`self.last_agent_activity_at: float | None = None`, and add:

```python
def _note_agent_activity(self) -> None:
    """Record model or tool activity; ThinkingWidget reads it on its state tick."""
    self.last_agent_activity_at = _time.monotonic()
```

Call `self._note_agent_activity()` as the first statement of
`open_reasoning` (line 622) and `append_reasoning` (line 637), before their
transcript-history early returns. In `start_tool_call`, record activity
after the late-duplicate-start guard, before preemption (line 1833). In
`complete_tool_call`, record activity after all three admission guards,
before the approval-pending block (line 1984). Duplicate starts, archived
completions, stale-attempt completions, and completions with no live view
leave the timestamp unchanged. This preserves terminal-event no-ops under
`docs/concept.md` "PHASE transition model", routing rule 4.

In `ThinkingWidget`:

1. In `activate()`, set `self._last_token_time = None` immediately before
   `self._activate_time = time.monotonic()` (line 925).
2. Add `_sync_agent_activity()` and call it in `_tick_state` directly after
   the `if self._substate is None: return` guard (line 1079):

```python
def _sync_agent_activity(self) -> None:
    """Copy this turn's latest agent activity into the stall and STARTED state."""
    svc = getattr(self.app, "_svc_tools", None)  # il-gal-exempt: _svc_tools assigned in app.py HermesApp.__init__, not within hermes_cli/tui/
    at = getattr(svc, "last_agent_activity_at", None)
    if isinstance(at, float) and self._activate_time is not None and at >= self._activate_time:
        self._last_token_time = max(at, self._last_token_time or at)
```

3. Delete `on_token_delta` (lines 1040-1042). Change the comment at
   line 534 to `# SS-2: stall tracking — updated by _sync_agent_activity()`.

The `isinstance` check keeps `MagicMock` apps in existing tests inert.
`_tick_state` runs every `1 / max(1, tick_hz)` s (lines 937-945), so STARTED
ends at most one tick interval after the first activity: 250 ms in the
slowest default mode (4 Hz LINE mode).

### Behavior table

| Event after `activate()` at t=0 | Label at t=1 s | Label at t=5.5 s |
| --- | --- | --- |
| None | "Connecting…" | `_base_label` (5 s deadline, unchanged) |
| `append_reasoning` at 0.6 s | `_base_label` | `_base_label` |
| `start_tool_call` at 0.6 s | `_base_label` | `_base_label` |
| Activity at t=-2 s (previous turn) only | "Connecting…" | `_base_label` |

### Acceptance criteria

- **TLL-1-AC1.** Precondition: a `ToolRenderingService` built with the
  stub pattern of `tests/tui/test_tool_call_lifecycle_regression.py`, with
  transcript history enabled so the reasoning methods take their early
  return; an admitted tool start followed by its matching completion.
  Action: call `open_reasoning`, `append_reasoning`, `start_tool_call`, and
  `complete_tool_call` in turn. Before the n-th call, set the patched
  `tools._time.monotonic.return_value = float(n)` and keep it constant
  throughout that call; existing internal clock reads use the same value.
  Result: after the n-th call, `last_agent_activity_at == float(n)`.
  Fail: any other value. Verification:
  `test_tll_service_records_activity_on_reasoning_and_tools`.
- **TLL-1-AC2.** Precondition: a `ThinkingWidget` built as in
  `_run_activate` (`test_thinking_widget_anim.py:273-300`), with one `app`
  patch kept active across both `activate()` and `_tick_state()`. The patch
  returns a single `MagicMock` app (it supplies `add_class` and `size.width`)
  whose `_svc_tools` is a `SimpleNamespace` with `last_agent_activity_at` and
  `tool_running=False`. Action: set
  `last_agent_activity_at` to `_activate_time + 0.1`, then call
  `_tick_state()`. Result: `_substate == "WORKING"` and
  `_get_label_text()` is not "Connecting…". Fail: substate stays STARTED.
  Verification: `test_regression_tll_1_reasoning_ends_connecting_label`.
- **TLL-1-AC3.** Precondition: as TLL-1-AC2 with `last_agent_activity_at`
  equal to `_activate_time - 2.0`. Action: `_tick_state()` at under 5 s.
  Result: `_substate == "STARTED"`. Also send each rejected tool event
  listed in the Fix through the service, then tick the widget. The service
  timestamp stays unchanged and STARTED remains. Verification:
  `test_tll_previous_turn_activity_does_not_skip_started` and
  `test_tll_rejected_tool_events_do_not_end_connecting`.
- **TLL-1-AC4.** Precondition: the real `hermes` entry in tmux from
  `~/.hermes/tui-e2e-harness/` with `fake_server.py` (3 s delay, then
  reasoning), default `display.thinking.tick_hz`. Action: submit one prompt; sample `tmux capture-pane -p`
  every 50 ms. Result: "Connecting…" disappears no later than 0.5 s after
  the first reasoning text appears, and before 5 s. Fail: it holds until
  5 s. Verification: real PTY; record terminal type, size, and OS in
  `specs/thinking-label-verification/liveness.md`.

### Tests (4)

- `test_tll_service_records_activity_on_reasoning_and_tools` — without the
  timestamp, the widget cannot see that the model answered.
- `test_regression_tll_1_reasoning_ends_connecting_label` — "Connecting…"
  during visible reasoning tells the user that no connection exists.
- `test_tll_previous_turn_activity_does_not_skip_started` — a stale
  timestamp must not hide the connecting phase of the next turn.

- `test_tll_rejected_tool_events_do_not_end_connecting` — parameterize
  duplicate starts, archived completions, stale-attempt completions, and
  completions without a live view; rejected events must not present an
  earlier turn as current activity.

Changed test: `test_working_hard_stall_suffix_clears_on_token_arrival`
(`test_screenshot_audit.py:119`) replaces `w.on_token_delta()` with
`w._last_token_time = time.monotonic()`, because the method is deleted.

---

## TLL-2 — Keep a running tool from reading as a stall

### Problem

After TLL-1, `_last_token_time` advances only on activity events. A tool
call that runs longer than 30 s emits none, so the LONG_WAIT label
(`thinking.py:1061-1067`) would show "◌ stalled?" while the tool works.

### Fix

In `tools.py`, after `_TERMINAL_STATES` (line 116), add:

```python
_RUNNING_STATES = frozenset({ToolCallState.STARTED, ToolCallState.STREAMING, ToolCallState.COMPLETING})
```

No such set exists today (`grep -n "RUNNING_STATES\|_ACTIVE_STATES" hermes_cli/tui/services/tools.py`
finds none). Add to `ToolRenderingService`:

```python
@property
def tool_running(self) -> bool:
    """True while a live tool call has started and has not reached a terminal state."""
    return any(view.state in _RUNNING_STATES for view in self._tool_views_by_id.values())
```

`_tool_views_by_id` holds only non-terminal views (`live_by_id`,
line 2176-2178; terminal views leave it at line 2169), so the scan stays
small. Append to `_sync_agent_activity`:

```python
    if self._substate != "STARTED" and getattr(svc, "tool_running", False) is True:
        self._last_token_time = time.monotonic()
```

The STARTED check keeps `tool_running` to the stall marker only. A tool view
left live by an earlier turn (`lc_clear_turn_state`, `tools.py:2432-2460`,
prunes only GENERATED views) therefore cannot end "Connecting…"; ending
STARTED stays with this turn's activity timestamp (TLL-1).

### Behavior table (LONG_WAIT, `show_elapsed` True)

| Last activity | Tool running | Marker |
| --- | --- | --- |
| None this turn | No | hidden (unchanged) |
| 10 s ago | No | hidden |
| 35 s ago | No | "◌ stalled?" |
| 35 s ago | Yes | hidden |
| None this turn, substate STARTED | Yes (view from an earlier turn) | not applicable: label stays "Connecting…" until this turn's activity or 5 s |

### Acceptance criteria

- **TLL-2-AC1.** Precondition: the TLL-1-AC2 fixture in LONG_WAIT, with the
  patched monotonic clock fixed at `now`. Set `_activate_time = now - 40.0`,
  `last_agent_activity_at = now - 35.0`, and
  `_last_token_time = now - 35.0` before the first tick. This is stale
  activity from the current turn. Action: `_tick_state()` with
  `tool_running=True`, then with `tool_running=False` after
  `_last_token_time` is reset to the stale value. Result: the first label
  has no "◌"; the second label has "◌". Fail: either result differs.
  Verification: `test_tll_running_tool_hides_stall_marker`.
- **TLL-2-AC2.** Precondition: a service stub with `_tool_views_by_id`
  holding views in GENERATED, STARTED, STREAMING, and COMPLETING. Action:
  read `tool_running` with each single view. Result: False for GENERATED
  and for an empty map; True for the other three. Verification:
  `test_tll_tool_running_counts_started_streaming_completing`.

### Tests (2)

- `test_tll_running_tool_hides_stall_marker` — "stalled?" during a working
  tool is a false alarm.
- `test_tll_tool_running_counts_started_streaming_completing` — GENERATED
  means the model is still writing arguments, which reasoning activity
  already covers.

---

## TLL-3 — Restore the targeted thinking test baseline

### Problem

On `bbb25f9289c` (worktree had unrelated uncommitted startup edits), the
targeted run of 10 thinking and stream-effect files gave
`5 failed, 353 passed`:

- `test_thinking_widget_anim.py::TestTWD_FpsScaling` (4 tests):
  `AttributeError: 'ThinkingWidget' object has no attribute '_timer'` at
  `thinking.py:809`. `_make_widget` (line 39) builds the widget with
  `__new__`, so no attribute that `__init__` sets exists.
- `test_thinking_color_validation.py::test_refresh_colors_uses_default_when_app_returns_auto`:
  `TypeError: expected string or bytes-like object, got 'MagicMock'` at
  `thinking.py:101`. The stub omits `app-bg`, so `_refresh_colors` falls
  back to `self.app.styles.background.hex` (lines 748-751), a `MagicMock`.
  The fallback (`db2d691f6f4`, 2026-05-02) is newer than the test
  (`ad2506dd22c`, 2026-04-28), so the stub is stale, not the code.

### Fix

- In `test_thinking_widget_anim.py` `_make_widget`, set every attribute
  that `activate()` reads and `__init__` sets: `w._timer = None`,
  `w._anim_timer = None`, `w._label_timer = None`,
  `w._cfg_progressive_reveal = False`, `w._effects_lock = None`, and
  `w._app_bg_hex = "#1e1e1e"` (`thinking.py:488`, `:502`, `:522`). Then run
  the four tests alone; if one still fails, add the attribute its first
  error names and record it in the evidence table. `_run_activate` keeps the
  captured `set_interval` argument: with a `MagicMock` app, `frame_interval`
  falls back to `widget.set_interval` (`animation.py:809-815`). The four
  assertions stay.
- In `test_thinking_color_validation.py` `_make_widget`, set
  `mock_app.styles.background.hex = "#1e1e1e"`, so the fallback reads a
  string as in a real app.

### Acceptance criteria

- **TLL-3-AC1.** Action: the bounded command below. Result: the five tests
  above pass; no other test changes result. Fail: any of the five fails.
  Verification: bounded run output in the evidence table.

### Tests (0 new)

The five existing tests are the check. Their names already state the
behavior; this issue changes only their stubs.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TLL-T0 | Baseline | None | None. | complete | Bounded command on the unchanged tree. Record all failures; TLL-3 expects at least the five named. | `thinking-label-verification/baseline.log`: 13 failed, 526 passed; new test file omitted because it did not exist. |
| TLL-T1 | TLL-3-AC1 | TLL-T0 | Two test stubs. | complete | The five tests pass alone. | `thinking-label-verification/stubs.log`: 5 passed. |
| TLL-T2 | TLL-1-AC1 to AC3 | TLL-T1 | Service timestamp, widget sync, `activate` reset, method removal, changed test. | complete | Four TLL-1 tests pass alone. | `thinking-label-verification/focused-verified.log`: 10 total focused cases passed. |
| TLL-T3 | TLL-2-AC1, AC2 | TLL-T2 | `_RUNNING_STATES`, `tool_running`, sync addition. | complete | Two TLL-2 tests pass alone; bounded run shows no new failure. | Focused cases pass; final run has one corrected fixture failure, then its single-test check passes. Eight baseline failures remain. |
| TLL-T4 | TLL-1-AC4 | TLL-T3 | None (verification). | complete | Real PTY timing meets the threshold. | `thinking-label-verification/liveness.md`: connecting ends in the first reasoning sample at 4.106 s. |

Bounded test command (baseline and final):

```bash
scripts/run_tests.sh tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_thinking_widget_activate.py tests/tui/test_thinking_color_validation.py tests/tui/test_thinking_progressive_reveal.py tests/tui/test_stream_ux.py tests/tui/test_screenshot_audit.py tests/tui/test_ss_phrasing.py tests/tui/test_tool_call_state_machine.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_thinking_label_liveness.py tests/tui/test_invariants.py -q
```

Before `test_thinking_label_liveness.py` exists, omit it from the baseline
and record the omission. Also run `ruff check --select=F841,F821,F811 hermes_cli/tui/`;
the count must not exceed the baseline.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| TLL-1-AC1 | passed | `c48b8da41a5` plus TLL edits | Linux, Python 3.11.13 | `test_tll_service_records_activity_on_reasoning_and_tools` | `thinking-label-verification/focused-verified.log`: all focused cases pass. | No automated check skipped. |
| TLL-1-AC2 | passed | Same TLL tree | Linux, Python 3.11.13 | `test_regression_tll_1_reasoning_ends_connecting_label` | `thinking-label-verification/focused-verified.log`: all focused cases pass. | No automated check skipped. |
| TLL-1-AC3 | passed | Same TLL tree | Linux, Python 3.11.13 | `test_tll_previous_turn_activity_does_not_skip_started` | `thinking-label-verification/focused-verified.log`: all focused cases pass. | No automated check skipped. |
| TLL-1-AC4 | passed | `c48b8da41a5` plus approved TLL, KO, and HUP changes | Linux 6.8.0-146, Python 3.11.13, tmux-256color 160x40 | `live_probe.py`, real `venv/bin/hermes`, 50 ms pane samples | `thinking-label-verification/liveness.md`: reasoning and connecting removal at 4.106 s. | Two fixture attempts retained; no production retry changes. |
| TLL-2-AC1 | passed | Same TLL tree | Linux, Python 3.11.13 | `test_tll_running_tool_hides_stall_marker` | `thinking-label-verification/focused-verified.log`: both TLL-2 cases pass. | No automated check skipped. |
| TLL-2-AC2 | passed | Same TLL tree | Linux, Python 3.11.13 | `test_tll_tool_running_counts_started_streaming_completing` | `thinking-label-verification/focused-verified.log`: both TLL-2 cases pass. | No automated check skipped. |
| TLL-3-AC1 | passed with regression limits | `c48b8da41a5` plus TLL edits | Linux, Python 3.11.13 | Five focused stub tests and bounded final command | `stubs.log`: 5 pass; `final.log`: 539 pass, 9 fail; `standalone-verified.log`: corrected new fixture failure passes alone. | Eight unrelated baseline failures remain. No third bounded run. |

## Rollout and recovery

No durable data changes. Revert TLL-1 and TLL-2 together; TLL-3 is
independent. A revert restores the fixed 5-s STARTED phase.

## Open decisions

None open. Decided items:

1. **Activity events.** This spec counts reasoning open and delta, and tool
   start and completion. Subagent reasoning is not counted directly; it runs
   inside a tool call, which TLL-2 covers. Decided 2026-10-17 (user
   instruction to fix all findings): accept.
2. **Stall with no activity.** A turn with no activity keeps the marker
   hidden, as today. Showing it 30 s after `activate()` would change
   `test_ss_phrasing.py` expectations and is out of scope. Decided
   2026-10-17 (same instruction): keep.

---

## Change control

If an `APPROVED` or `IMPLEMENTED` version of this spec changes required
behavior, set `Status` back to `DRAFT`, name the changed issue IDs, and mark
their evidence unverified. Editorial fixes keep approval.

---

## Test file layout

```python
# tests/tui/test_thinking_label_liveness.py

class TestTll1Activity: ...   # 4 tests
class TestTll2ToolRunning: ...  # 2 tests
# Total: 6 tests
```

Use `ThinkingWidget.__new__` with the `_run_activate` patches and a
`types.SimpleNamespace` service. No mounted app is needed; TLL-1-AC4 is the
real-entry check.

## Review record

Pass 1 fixed ten findings in the preceding session. Pass 2 reports
1 HIGH, 1 MEDIUM, and 0 LOW findings; both are applied. Tool activity is
recorded only after event admission, so rejected events remain no-ops.
The timestamp test fixes the clock value per method call instead of
exhausting a four-value sequence on existing internal clock reads. No
finding is rejected. Pass 3 reports 0 HIGH, 1 MEDIUM, and 0 LOW findings.
The MEDIUM is applied on 2026-10-17: TLL-2-AC1 can pass without the running-tool
refresh. Its activation fixture leaves `_last_token_time=None`, and the
35-second-old service timestamp fails the current-turn filter, so the
first label hides the stall without exercising the new branch. Backdate
`_activate_time` and seed stale current-turn activity before the first
tick; removing the running-tool refresh must then fail the test.

TLL-2-AC1 now backdates activation and seeds both timestamps before the
first tick. Removing the running-tool refresh must show the stall marker
and fail the first assertion. Next: run fresh pass 4. Initial passes used:
3 of 10. No finding is rejected. Runtime acceptance remains unverified.
The reviewed spec has 389 lines before this handover record.

Pass 4 reports 0 HIGH, 0 MEDIUM, and 0 LOW findings. The reviewer checks
the stale current-turn seed, source logic, fixtures, and concept contracts.
No finding is rejected. Review closes at 4 of 10 initial passes; Status is
APPROVED. Implementation has not started; acceptance remains unverified.

Implementation checkpoint: `c48b8da41a5` baseline records `13 failed, 526 passed`
in `thinking-label-verification/baseline.log`; the new test file is omitted.
Ruff records 36 existing errors in `thinking-label-verification/ruff-baseline.log`.
The first ruff invocation used an absent `.venv/bin/ruff`; the PATH command ran.
No full TUI suite or real PTY run is performed at this checkpoint.

TLL-T1 passes: `stubs.log` records five passing tests. TLL-T2 focused checks
pass: `focused-verified.log` records 10 passing cases, including four rejected
event variants and the changed screenshot test. Initial focused failures
(`focused.log`) exposed test fixtures: a mock transcript policy and an
unmounted label. The fixtures now use `TranscriptPolicy` and remove the
label after activation. `focused-fixed.log` records no tests because the
screenshot class name was wrong; the corrected node runs in the passing log.

TLL-T3 automated result: `final.log` records `9 failed, 539 passed`, with
no skipped tests. Eight failures match `baseline.log`: three `test_stream_ux`
cases (banner removal and both resize cases), and five screenshot cases
(auto height, both completion legend cases, session copy, model switching).
TLL fixes all five named baseline failures. The ninth final failure is
`test_thinking_widget_v2.py::test_long_wait_choice_picked_once_on_transition`:
its `__new__` fixture lacks an app, which activity sync now reads. The fixture
now supplies one app across both ticks. Its single-test run exits zero in
`standalone-verified.log`; the bounded suite is not rerun after this fixture
change. `standalone-fixed.log` retains the failed run after the first edit
script stopped at a non-unique-match assertion without changing the file.

The fixture correction adds `tests/tui/test_thinking_widget_v2.py` to the
changed test scope. Its existing engine-choice assertions remain unchanged.
`mutation-running-tool.log` records the expected failing first assertion when
the running-tool refresh is removed. The refresh is restored before the final
run. Ruff remains at 36 existing errors (`ruff-final.log`); the new test file
passes `ruff check --select=F841,F821,F811`. `git diff --check` passes.

TLL-3-AC1 has passing focused evidence in `stubs.log` (five passes), with the
bounded regression limits above. TLL-1-AC4 remains unverified pending the
sequential real PTY phase. Full TUI-suite execution is excluded by project
instructions. No deployment or durable data migration occurs.

The final standalone fixture correction passes its single test
(`standalone-verified.log`: `1 passed`); no third bounded suite is run.
New code contains no error-handling blocks. Existing pass-only exception
handlers in `services/tools.py` remain unchanged and retain their local
explanations. `thinking.py` has no pass-only exception handler.

TLL-T4 passes on 2026-10-17T06:24:44Z. The real terminal first shows
"Connecting…" at 0.551 s after submission. First reasoning text and removal
of "Connecting…" appear in the same 50 ms sample at 4.106 s. This meets
TLL-1-AC4. See `thinking-label-verification/liveness.md` for environment,
command, raw sample locations, both failed fixture attempts, and default drift.
All TLL criteria have passing evidence; the eight unrelated baseline failures
remain explicit. `Status` stays `APPROVED` until the implementation commit.
