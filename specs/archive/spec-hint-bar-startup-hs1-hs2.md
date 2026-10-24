# HintBar — Startup Interrupt/Dismiss Leak Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** Interrupt/dismiss hints visible at fresh startup before any agent runs
**Test file:** `tests/tui/test_hint_bar_startup.py`
**Estimated tests:** 11

---

## Summary

At fresh startup the hint bar shows `^C interrupt · Esc dismiss` even though no agent
or command is running.  The idle phase should show keyboard-shortcut hints
(`F1 help · ^F search · / cmd · @ path · S session`).  The interrupt/dismiss
hints are only meaningful when `agent_running or command_running` is True.

Two hardening points:

- **HS-1** (render guard): `render()` must not return shimmer text when the stale
  `_shimmer_base` is set but no agent/command is active.
- **HS-2** (creation guards): `set_phase("stream"/"file")` and `_on_streaming_change()`
  must not start the shimmer unless an agent or command is currently active.

Root cause hypothesis: a timing race during startup — the spinner intervals
(7 Hz from `app.on_mount` line 810) fire before `set_hint_phase("idle")` (line 844),
or the startup background thread (`_startup_fn`) briefly causes a state
transition that sets `_phase = "stream"` and starts the shimmer before the
explicit idle initialisation can stop it.  The two guards below make the
system correct regardless of the exact trigger.

---

## HS-1 — render() shows shimmer when agent is idle

### Problem

`HintBar.render()` in `hermes_cli/tui/widgets/status_bar.py` lines 429–437:

```python
if self._shimmer_base is not None and self._shimmer_timer is not None:
    return shimmer_text(
        self._shimmer_base,
        self._shimmer_tick,
        dim="#6e6e6e",
        peak="#909090",
        period=32,
        skip_ranges=self._shimmer_skip,
    )
```

No guard on agent/command state.  If `_shimmer_base` is stale (set during a
prior transient stream-phase entry that never cleaned up), the interrupt/dismiss
text renders even at idle.

### Fix

Add an agent/command guard before the shimmer branch.  If neither is running,
treat the shimmer as stale: stop it and fall through to phase-based hints.

```python
# hermes_cli/tui/widgets/status_bar.py  render()
if self._shimmer_base is not None and self._shimmer_timer is not None:
    _running = (
        getattr(self.app, "agent_running", False)
        or getattr(self.app, "command_running", False)
    )
    if _running:
        return shimmer_text(
            self._shimmer_base,
            self._shimmer_tick,
            dim="#6e6e6e",
            peak="#909090",
            period=32,
            skip_ranges=self._shimmer_skip,
        )
    # Stale shimmer — agent/command not running; stop and fall through.
    self._shimmer_stop()
```

The `self._shimmer_stop()` call clears `_shimmer_base`, `_shimmer_timer`,
`_shimmer_skip`, and `_shimmer_tick` so subsequent renders skip this branch immediately.

### Behavior table

| `agent_running` | `command_running` | `_shimmer_base` set | Result |
|---|---|---|---|
| False | False | Yes (stale) | Shimmer stopped; phase hints rendered |
| True  | False | Yes          | Shimmer rendered (correct) |
| False | True  | Yes          | Shimmer rendered (correct) |
| False | False | No           | Phase hints rendered (unchanged) |

### Tests (5)

- `test_shimmer_stale_no_agent_shows_idle_hints` — shimmer base set, both flags False → `render()` returns markup containing "F1", not "interrupt"
- `test_shimmer_stale_clears_after_render` — shimmer base set, both flags False → after one `render()` call, `_shimmer_base` is None
- `test_shimmer_active_agent_running_shows_shimmer` — shimmer base set, `agent_running=True` → `render()` returns shimmer Text (type is `Text`, not plain markup)
- `test_shimmer_active_command_running_shows_shimmer` — shimmer base set, `command_running=True` → `render()` returns shimmer Text (type is `Text`)
- `test_streaming_pinned_always_shown` — `status_streaming=True`, no shimmer base → `render()` returns Text containing "interrupt" (streaming pin is independent of agent/command guard)

---

## HS-2 — set_phase() and _on_streaming_change() start shimmer without confirming agent/command active

### Problem

Two locations call `_shimmer_start()` without checking agent/command state:

**Location A** — `HintBar.set_phase()` in `status_bar.py` lines 356–360:

```python
if phase in ("stream", "file") and not streaming:
    if getattr(self.app, "_animations_enabled", True):
        self._shimmer_start()
else:
    self.refresh()
```

No guard on `agent_running`/`command_running`.  If `set_phase("stream")` is
called during any transient startup path — before the explicit `set_hint_phase("idle")`
at app.on_mount line 844 has a chance to stop it — the shimmer starts and
persists until the next `set_phase()` call with a different phase.

**Location B** — `HintBar._on_streaming_change()` in `status_bar.py` lines 344–346:

```python
elif not streaming and self._phase in ("stream", "file"):
    if getattr(self.app, "_animations_enabled", True):
        self._shimmer_start()
```

No guard on `agent_running`/`command_running`.  If `status_streaming` transitions
False→True→False during startup while `_phase` is "stream", this path starts the
shimmer independently of `set_phase()`.  HS-2 must cover both locations.

### Fix

**Location A** — add agent/command guard in `set_phase()`:

```python
# hermes_cli/tui/widgets/status_bar.py  set_phase()
if phase in ("stream", "file") and not streaming:
    _running = (
        getattr(self.app, "agent_running", False)
        or getattr(self.app, "command_running", False)
    )
    if _running and getattr(self.app, "_animations_enabled", True):
        self._shimmer_start()
    else:
        self.refresh()  # guard failed or animations off — repaint without shimmer
else:
    self.refresh()  # wrong phase or streaming active — unchanged behaviour
```

The two `refresh()` calls serve different branches (guard-fail vs wrong-phase/streaming)
and are both necessary.

**Location B** — add the same guard in `_on_streaming_change()`:

```python
# hermes_cli/tui/widgets/status_bar.py  _on_streaming_change()
elif not streaming and self._phase in ("stream", "file"):
    _running = (
        getattr(self.app, "agent_running", False)
        or getattr(self.app, "command_running", False)
    )
    if _running and getattr(self.app, "_animations_enabled", True):
        self._shimmer_start()
    else:
        self.refresh()  # NEW: guard-fail path; original code had no else here
```

The `else: self.refresh()` is a NEW branch — the original code has no else after `_shimmer_start()`.
It is required so that when the guard fails, the widget still repaints to show idle hints (without a
`refresh()`, no repaint fires because no timer or reactive tick is scheduled).

Note: when `watch_agent_running(True)` fires and calls `set_hint_phase("stream")`,
`app.agent_running` is already `True` (Textual reactive watcher fires with the new
value already committed), so the guard passes correctly at the right time.

### Behavior table — set_phase()

| `agent_running` | `command_running` | `phase` | `streaming` | Result |
|---|---|---|---|---|
| False | False | "stream" | False | Guard fails → `else: refresh()`; no shimmer |
| True  | False | "stream" | False | Guard passes → shimmer starts |
| False | True  | "stream" | False | Guard passes → shimmer starts |
| True  | False | "stream" | True  | Outer `not streaming` is False → `else: refresh()` (unchanged) |
| False | False | "stream" | True  | Outer `not streaming` is False → `else: refresh()` (unchanged) |
| False | False | "idle"   | False | Outer phase condition is False → `else: refresh()` (unchanged) |

### Behavior table — _on_streaming_change()

| `agent_running` | `command_running` | `_phase` | `streaming` arg | Result |
|---|---|---|---|---|
| False | False | "stream" | False | Guard fails → `else: refresh()`; no shimmer |
| True  | False | "stream" | False | Guard passes → shimmer starts |
| False | True  | "stream" | False | Guard passes → shimmer starts |
| True  | False | "stream" | True  | Outer `if streaming` branch fires → shimmer stopped (unchanged) |
| False | False | "stream" | True  | Outer `if streaming` branch fires → shimmer stopped (unchanged) |
| False | False | "idle"   | False | `_phase not in ("stream","file")` → neither branch fires; no-op |

### Tests (6)

`set_phase()` tests (4):

- `test_set_phase_stream_no_agent_no_shimmer` — both flags False → `set_phase("stream")` → `_shimmer_timer` is None
- `test_set_phase_stream_agent_running_shimmer_starts` — `agent_running=True` → `set_phase("stream")` → `_shimmer_timer` is not None
- `test_set_phase_stream_command_running_shimmer_starts` — `command_running=True` → `set_phase("stream")` → `_shimmer_timer` is not None
- `test_set_phase_stream_while_streaming_no_shimmer` — `agent_running=True, streaming=True` → `set_phase("stream")` → `_shimmer_timer` is None (streaming suppresses shimmer start; existing behaviour preserved)

`_on_streaming_change()` tests (2):

- `test_streaming_change_no_agent_no_shimmer` — `_phase="stream"`, both flags False, `streaming=False` → call `_on_streaming_change(False)` → `_shimmer_timer` is None
- `test_streaming_change_agent_running_shimmer_starts` — `_phase="stream"`, `agent_running=True`, `streaming=False` → call `_on_streaming_change(False)` → `_shimmer_timer` is not None

---

## Implementation order

1. **HS-2 Location A** (`set_phase`) — prevents shimmer from starting via phase transition
2. **HS-2 Location B** (`_on_streaming_change`) — closes the second creation path; both
   HS-2 locations (A and B) must be patched together since either alone leaves a gap
3. **HS-1** (`render`) — last-resort cleanup; stops any shimmer that escaped HS-2 at render
   time (e.g. shimmers started before startup completes, or via paths not yet guarded)

Both HS-1 and HS-2 are defensive; HS-1 alone fixes the visible symptom but HS-2
prevents bad state from accumulating.

---

## Test file layout

```python
# tests/tui/test_hint_bar_startup.py

class TestHS1RenderGuard:          # 5 tests
    # Uses HintBar directly with a SimpleNamespace app stub.
    # Calls render() after setting up _shimmer_base, _shimmer_timer, and
    # app.agent_running / app.command_running.

class TestHS2SetPhaseGuard:        # 4 tests
    # Uses HintBar with stub app; calls set_phase("stream") directly.
    # Checks _shimmer_timer is None when agent/command inactive.

class TestHS2StreamingChangeGuard: # 2 tests
    # Uses HintBar with stub app; calls _on_streaming_change(False) directly
    # with _phase pre-set to "stream".
    # Checks _shimmer_timer is None when agent/command inactive.

# Total: 11 tests
```

All tests use `types.SimpleNamespace` app stubs — no full Textual app run needed.
`HintBar` is instantiated standalone with `_phase`, `_shimmer_base`, `_shimmer_timer`
set directly on the instance.

**App stub injection** — `HintBar.app` is a Textual Widget property backed by the DOM
tree; it cannot be set via attribute assignment.  Override it at the class level for
the duration of the test, then restore the original descriptor:

```python
stub_app = types.SimpleNamespace(
    agent_running=False,
    command_running=False,
    _animations_enabled=True,
    status_streaming=False,
    has_class=lambda *a: False,  # _shimmer_start checks reduced-motion via this
)
bar = HintBar()
_orig_app = HintBar.app  # save original Textual property descriptor
bar.__class__.app = property(lambda s: stub_app)
try:
    # set up instance state and run assertions
    ...
finally:
    bar.__class__.app = _orig_app  # restore so other tests are unaffected
```

This matches the pattern used in `tests/tui/test_composer_status_polish.py` line 68.
Use a pytest fixture to share the setup/teardown across the three test classes.

**Timer mock** — tests that put the widget into the shimmer state (i.e. `_shimmer_base`
and `_shimmer_timer` both non-None) need `_shimmer_timer` to have a `.stop()` method
because `_shimmer_stop()` calls it unconditionally.  Use a `unittest.mock.Mock()`:

```python
bar._shimmer_base = Text("^C interrupt · Esc dismiss")
bar._shimmer_timer = Mock()  # provides .stop() automatically
```

`_shimmer_stop()` calls `bar._shimmer_timer.stop()` (line 386) then sets it to None,
so the Mock does not need any special configuration.

**Watcher direct-call safety** — `_on_streaming_change()` is registered as a Textual
reactive watcher via `self.watch(...)`, but its method signature
(`def _on_streaming_change(self, streaming: bool = False) -> None`) is a plain method
with no dependency on Textual's reactive machinery.  It is safe to call directly in
unit tests.
