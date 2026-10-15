# Liveness Signal — Single Source of Truth Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** F3 (screenshot audit 2026-05-09)
**Test file:** `tests/tui/test_liveness_signal_single_source.py`
**Estimated tests:** 6
**Concept doc:** `docs/concept.md` redundant-signal table (FROZEN v3.6), row: `| STREAMING liveness | accent border | — | pulse | "running" announce |` (~line 342). This spec prevents a duplicate timer in `#spinner-overlay` during STREAMING PHASE, enforcing the single-source intent of that row. No new concept-doc rows or clauses added.

---

## Summary

Screenshot S1 (2026-05-09 21:50:20) shows two competing liveness indicators during a single streaming response:

- Spinner overlay (`#spinner-overlay`): `⠙ tracing · 4.5s`
- Statusline (`StatusBar`): `● streaming · 8.3s`

Two different verbs, two independent elapsed timers, two surfaces active simultaneously. Reader has to reconcile which is authoritative. This spec picks one owner and silences the other during streaming.

---

## LIVE-1 — Pick the owner

### Problem

`SpinnerService.tick_spinner()` (`hermes_cli/tui/services/spinner.py:42`) writes the `#spinner-overlay` Static widget (`hermes_cli/tui/app.py:845`) whenever `app.agent_running or app.command_running` is true. It does **not** check `app.status_streaming`. During LLM token streaming, both conditions are true simultaneously: `StatusBar` renders `● streaming · Ns` (via `status_streaming_elapsed_s`) and `tick_spinner()` concurrently writes a tool-label + elapsed timer to `#spinner-overlay`.

```python
# hermes_cli/tui/services/spinner.py:42-56 — no streaming guard
def tick_spinner(self) -> None:
    app = self.app
    if not (app.agent_running or app.command_running):
        self._clear_spinner_overlay()
        return
    # proceeds unconditionally — fires even when status_streaming=True
    app._shimmer_tick += 1
    hint_suffix = self.build_hint_text()
    elapsed = 0.0
    if app._tool_start_time > 0:
        elapsed = max(0.0, _time.monotonic() - app._tool_start_time)
        hint_suffix = f"{hint_suffix} · {elapsed:.1f}s" if hint_suffix else f"{elapsed:.1f}s"
    ...  # writes overlay with tool label + timer
```

```python
# hermes_cli/tui/widgets/status_bar.py:988-996 — streaming label always rendered
if label == "streaming":
    state_t.append(" ● ", style=f"bold {_run_theme}")
    _streaming_elapsed = getattr(app, "status_streaming_elapsed_s", 0.0)
    _streaming_label = (
        f"streaming · {format_elapsed_short(_streaming_elapsed)}"
        if _streaming_elapsed >= 8.0
        else "streaming"
    )
```

### Fix

**Owner:** `StatusBar` (`status_bar.py`). Reason: statusline is the persistent global-state surface; `#spinner-overlay` is scoped to tool-execution feedback inside the input row.

Add an early-return streaming guard to `SpinnerService.tick_spinner()` so the overlay is cleared and suppressed whenever `app.status_streaming` is `True`.

```python
# hermes_cli/tui/services/spinner.py — add after the agent_running check
def tick_spinner(self) -> None:
    app = self.app
    if not (app.agent_running or app.command_running):
        self._clear_spinner_overlay()
        return
    # LIVE-1: statusline owns liveness during token streaming
    if getattr(app, "status_streaming", False):
        self._clear_spinner_overlay()
        return
    ...  # rest of method unchanged
```

### Behavior table

| State | Statusline (`StatusBar`) | Spinner overlay (`#spinner-overlay`) |
|---|---|---|
| Idle | `cwd · model · bar · ctx` | empty (hidden) |
| Streaming | `… ● streaming · Ns` (timer when elapsed ≥ 8 s) | empty (hidden) — NEW |
| Tool exec, no streaming | `… ● tools` | `⠙ tool_name · Ns` |
| Error | `⚠ error_message` | empty (hidden) |

### Tests (5)

- `test_statusline_shows_streaming_during_stream` — set `app.status_streaming=True`; assert `● streaming` substring in `StatusBar.render()` output.
- `test_spinner_overlay_cleared_during_stream` — set `app.status_streaming=True`, `app.agent_running=True`, `app.spinner_label="langfuse_tracing"`; call `SpinnerService.tick_spinner()`; assert `_clear_spinner_overlay` called and overlay display is `False`.
- `test_spinner_overlay_active_during_tool_exec` — set `app.status_streaming=False`, `app.agent_running=True`, `app.spinner_label="bash"`; call `tick_spinner()`; assert overlay content contains `"bash"` (LIVE-1 did not break the non-streaming path).
- `test_no_dual_timer_render` — mock `app` with `status_streaming=True`, `agent_running=True`, `spinner_label="bash"`, `_tool_start_time > 0`; call `tick_spinner()`; assert overlay is cleared; separately verify `StatusBar.render()` (mocked app, no DOM) contains `"streaming"` once; assert the `r"\d+\.\d+s"` pattern appears at most once across both outputs combined.
- `test_idle_state_no_streaming_verb` — `app.status_streaming=False`, `agent_running=False`; assert `StatusBar.render()` output contains neither `"streaming"` nor `"tracing"`; assert overlay display is `False`.

---

## LIVE-2 — Belt-and-braces: clear stale spinner label on streaming start

### Problem

`spinner_label` is cleared by `_lc_clear_spinner_label` on `on_turn_end_any`, not on streaming start (`hermes_cli/tui/services/io.py:89`). Within a single turn the sequence is often tool_exec → streaming. At streaming start, `spinner_label` may still hold the last tool name and `_tool_start_time > 0` still holds the tool start time. If the LIVE-1 guard in `tick_spinner()` is ever simplified (e.g., a reviewer removes the streaming check thinking "tool exec ends before streaming, so this can't happen"), the stale label immediately re-leaks through `#spinner-overlay` because `spinner_label` is still non-empty at that point. LIVE-2 makes the system correct independently of the guard.

```python
# hermes_cli/tui/services/io.py:85-90 — streaming start, no label clear
if _first_chunk_in_turn:
    _first_chunk_in_turn = False
    from hermes_cli.tui.agent_phase import Phase as _Phase
    app.status_phase = _Phase.STREAMING    # sets streaming phase
    app.hooks.fire("on_streaming_start")   # spinner_label still set here
```

### Fix

In `IOService.consume_output()` at `hermes_cli/tui/services/io.py:89`, immediately after setting `status_phase = _Phase.STREAMING`, clear `spinner_label`:

```python
app.status_phase = _Phase.STREAMING
app.spinner_label = ""           # LIVE-2: drop stale tool label at stream start
app.hooks.fire("on_streaming_start")
```

Clearing `spinner_label` also resets `_tool_start_time` to 0.0 via `watch_spinner_label()` (`app.py:2236-2238`), ensuring the elapsed clock is reset.

### Tests (1)

- `test_spinner_label_cleared_on_streaming_start` — mock `IOService` with `app.spinner_label="bash"`, `app._tool_start_time > 0`; simulate first-chunk path in `consume_output()` (call the streaming-start branch directly with `_first_chunk_in_turn=True`); assert `app.spinner_label == ""` and `app._tool_start_time == 0.0` after the call. Verifies LIVE-2 independently of the overlay guard.

---

## Implementation order

1. LIVE-1 — streaming guard in `tick_spinner()`.
2. LIVE-2 — `spinner_label` clear in `consume_output()`, same PR.

---

## Test file layout

```python
# tests/tui/test_liveness_signal_single_source.py

class TestLivenessSingleSource: ...   # 5 tests
class TestSpinnerLabelClear: ...      # 1 test
# Total: 6 tests
```

All tests use `types.SimpleNamespace` / `MagicMock(spec=...)` mocks. No full app runs.
