# TUI Mechanical Sweep E — Threading & Async Hardening

**Status:** IMPLEMENTED 2026-04-25
**Implemented:** 1b75abf98
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit §7 (`docs/audit_tui_full_2026-04-25.md`)
**Test file:** `tests/tui/test_mech_sweep_threading.py`
**Estimated tests:** 9

---

## Summary

Two HIGH-risk fixes (`asyncio.ensure_future` GC race in `tools_overlay.py`,
unmarshalled `MpvPoller` thread callbacks) and two MED contract hardenings
(`_NotifyListener` callback type contract, `services/io.py` queue threading
documentation). All four are correctness — not behavioural — fixes:
the bug surfaces only under load or interleaving the audit caught.

---

## THR-1 — Replace `asyncio.ensure_future` with `asyncio.create_task` in `tools_overlay.py`

### Problem

`hermes_cli/tui/tools_overlay.py:417,521,531` schedule coroutines without
holding a reference:

```python
# 417
asyncio.ensure_future(self._rebuild())
# 521
asyncio.ensure_future(self._apply_filter())
# 531
asyncio.ensure_future(self._apply_filter())
```

Without a strong reference, the loop's task set is the only thing keeping
the task alive. If the overlay is dismissed mid-flight, the task can be GC'd
and the coroutine cancelled silently. `asyncio.ensure_future` predates
`create_task` and has weaker semantics for naming/cancellation.

### Fix

Use `asyncio.create_task` and store the handle on `self` so it's explicitly
cancelled in `on_unmount`. Note an `on_unmount` method already exists at
`tools_overlay.py:371` — extend it; do not add a second method. Cancellation
of the new tasks runs **before** any existing cleanup so an in-flight rebuild
cannot mutate widgets after teardown.

The existing call sites have a local `import asyncio` inside the function
body at **three** locations: `tools_overlay.py:416` (inside
`_update_staleness_pip`), `tools_overlay.py:520` (inside
`on_button_pressed`, `pill-errors` branch), and `tools_overlay.py:530`
(inside `on_button_pressed`, `pill-<cat>` branch). The replacement code
uses `asyncio.create_task` the same way; promote the `import asyncio` to
module-level top-of-file — needed at runtime for the three
`asyncio.create_task(...)` call sites and at type-check time for the
`asyncio.Task` annotations on the two new `__init__` fields — and delete
**all three** local imports.

In `__init__` (line 315) — **add two new attribute initializers** to the
existing body. Do NOT replace the existing `super().__init__()` call or
any of the other field initializers (notably `self._rebuild_in_flight =
False` at line 342). The shape below is illustrative; insert the two
`_rebuild_task`/`_filter_task` lines adjacent to the existing
`_rebuild_in_flight` field so they live together:

```python
def __init__(self, snapshot: list[dict]) -> None:
    super().__init__()
    # …existing body unchanged…
    self._rebuild_in_flight: bool = False  # already present, line 342
    self._rebuild_task: asyncio.Task | None = None  # NEW
    self._filter_task: asyncio.Task | None = None   # NEW
    # …rest unchanged…
```

Replace **line 417** (inside `_update_staleness_pip`, in-progress rebuild
branch — currently `asyncio.ensure_future(self._rebuild())`). Preserve
the existing `_rebuild_in_flight` skip-gate semantics (line 414 already
guards with `if not self._rebuild_in_flight:` and line 440 resets it):

```python
# Inside the existing `if not self._rebuild_in_flight:` block at line 414.
# Do NOT cancel an in-flight rebuild — the existing flag already prevents
# overlap; just store the handle so on_unmount can cancel on teardown.
self._rebuild_in_flight = True
self._rebuild_task = asyncio.create_task(
    self._rebuild(), name="tools_overlay.rebuild"
)
```

The rebuild path is **skip-if-in-flight** (read-only refresh — overlap is
wasteful, not incorrect). The filter path below is **cancel-and-replace**
(user click — latest click wins).

Replace **line 521** (in `on_button_pressed`, `pill-errors` branch — currently
`asyncio.ensure_future(self._apply_filter())`; preceded by the local
`import asyncio` at line 520 which is removed):

```python
if self._filter_task and not self._filter_task.done():
    self._filter_task.cancel()
self._filter_task = asyncio.create_task(
    self._apply_filter(), name="tools_overlay.filter"
)
```

Replace **line 531** (in `on_button_pressed`, `pill-<cat>` branch; preceded
by the local `import asyncio` at line 530 which is removed) with the
**identical** snippet above — both filter triggers share the same
`self._filter_task` slot so the second click cancels the first if still in
flight.

Extend existing **sync** `on_unmount` at line 371 (verified signature: `def
on_unmount(self) -> None:` — do NOT change to `async def`). Cancellation
**first**, then existing cleanup:

```python
def on_unmount(self) -> None:
    for task in (self._rebuild_task, self._filter_task):
        if task and not task.done():
            task.cancel()
    # …existing cleanup body, unchanged
```

Cancellation is fire-and-forget per Textual idiom — do **not** `await` the
task in `on_unmount` (which is sync); the loop will reap the cancelled task.

The bodies of `_rebuild` and `_apply_filter` already wrap their widget
queries in `try/except Exception` (the existing `query_one(...)` calls at
e.g. line 388 already swallow). `asyncio.CancelledError` propagates outside
those blocks unchanged, which is the desired behaviour — the cancelled
coroutine unwinds without further widget mutation. No additional `try/except
CancelledError` is needed in this spec; if a future change introduces one,
it must `raise` (per project rule: never silently swallow `CancelledError`).

### Tests (3)

- `test_rebuild_task_stored_on_self` — `@pytest.mark.asyncio` async test.
  Instantiate overlay with a snapshot containing one entry whose
  `dur_ms is None` (in-progress); inside the test coroutine call
  `overlay._update_staleness_pip()` directly (the method enclosing line
  417 — it's sync, so no `await`); immediately assert `overlay._rebuild_task`
  is an `asyncio.Task` and `overlay._rebuild_task.done() is False`. Then
  `overlay._rebuild_task.cancel(); await asyncio.sleep(0)` to clean up.
  The in-method `query_one("#tools-header", Static)` call (line 407)
  raises `NoMatches` on an unmounted overlay, but the existing
  `try/except Exception` at line 408 swallows it; control flow still
  reaches the `_rebuild_in_flight` branch where the new task is created.
  An async test is required because `asyncio.create_task` raises
  `RuntimeError` outside a running loop.
- `test_rebuild_task_cancelled_on_unmount` — `@pytest.mark.asyncio` async
  test. Build the overlay and trigger a rebuild via
  `overlay._update_staleness_pip()` (same setup as the previous test) so
  `overlay._rebuild_task` is populated and not done. Call
  `overlay.on_unmount()` (sync); then inside a
  `with pytest.raises(asyncio.CancelledError):` block do
  `await asyncio.wait_for(asyncio.shield(overlay._rebuild_task),
  timeout=0.5)`. After the raise, assert
  `overlay._rebuild_task.cancelled() is True`. Using `wait_for` + `shield`
  is more robust than a single `sleep(0)` (cancellation may require
  multiple loop ticks to propagate; verified against Python 3.10+
  semantics).
- `test_no_ensure_future_in_tools_overlay` — parse
  `hermes_cli/tui/tools_overlay.py` with `ast.parse` and traverse via
  `ast.walk(tree)`; assert zero `ast.Call` nodes whose `func` is either
  `ast.Attribute(value=ast.Name(id="asyncio"), attr="ensure_future")`
  **or** `ast.Name(id="ensure_future")` (covers `from asyncio import
  ensure_future` aliases). Failing assertion message must include the
  line number(s) of any surviving call.

---

## THR-2 — Marshal `MpvPoller` callbacks through `call_from_thread`

### Problem

`hermes_cli/tui/media_player.py:226,231` — `MpvPoller._run()` is a daemon
thread that polls mpv at 4 Hz and invokes user callbacks directly:

```python
def _run(self) -> None:
    while not self._stop_event.is_set():
        if not self._ctrl.is_alive():
            self._on_end()                       # ← thread-direct call
            return
        pos = self._ctrl.get_position()
        dur = self._ctrl.get_duration()
        if pos is not None and dur is not None:
            self._on_tick(pos, dur)              # ← thread-direct call
        self._stop_event.wait(1.0 / self.POLL_HZ)
```

Callers register UI-mutating callbacks (`InlineImageBar` updates). Direct
mutation from a non-event-loop thread is a Textual contract violation —
silent UI corruption / heisenbugs.

### Fix

Considered alternative (rejected): require every caller to wrap callbacks
in `app.call_from_thread` themselves. Rejected because the contract is
not enforced at the poller boundary and a future caller can quietly
violate it.

**Canonical implementation.** Make `MpvPoller` accept the app and extract
the loop body into `_poll_once` so it is unit-testable without spinning a
thread.
Do not implement an unextracted variant — `_poll_once` is required for
the test plan below.
The new `app: App` parameter requires a new top-of-file import in
`media_player.py`: `from textual.app import App` (verified absent today —
file imports `logging`/`threading`/typing only at the top, line 19 has the
`logger` binding):

```python
class MpvPoller:
    def __init__(
        self,
        ctrl: MpvController,
        app: App,                                  # ← new positional, after ctrl
        on_tick: Callable[[float, float], None],
        on_end: Callable[[], None],
    ) -> None:
        self._ctrl = ctrl
        self._app = app
        self._on_tick = on_tick
        self._on_end = on_end
        ...

    def _poll_once(self) -> bool:
        """One iteration of the poll loop. Returns False to stop."""
        try:
            if not self._ctrl.is_alive():
                self._app.call_from_thread(self._on_end)
                return False
            pos = self._ctrl.get_position()
            dur = self._ctrl.get_duration()
            if pos is not None and dur is not None:
                self._app.call_from_thread(self._on_tick, pos, dur)
        except RuntimeError:
            # App not running (shutdown race) or called from app thread —
            # poller is shutting down; exit cleanly.
            logger.debug(
                "MpvPoller._poll_once: call_from_thread failed", exc_info=True
            )
            return False
        return True

    def _run(self) -> None:
        while not self._stop_event.is_set():
            if not self._poll_once():
                return
            self._stop_event.wait(1.0 / self.POLL_HZ)
```

`RuntimeError` handling is required: `App.call_from_thread` raises if the
app isn't running (shutdown race — `stop_event.set()` and app teardown can
interleave) or if invoked from the app's own thread. Per project rules
(`.claude/CLAUDE.md` exception handling), this is logged at `debug` because
shutdown is the expected case; the swallow has an explicit comment. Use
`logger` (the existing module-level binding at `media_player.py:19`), not
`_log`.

#### Caller migration (full enumeration — verified via grep)

Production:

| File | Line | Current | New |
| --- | --- | --- | --- |
| `hermes_cli/tui/widgets/media.py` | 220 | `MpvPoller(self._ctrl, on_tick=lambda pos, dur: app.call_from_thread(self._on_tick, pos, dur), on_end=lambda: app.call_from_thread(self._on_end))` | `MpvPoller(self._ctrl, self.app, on_tick=self._on_tick, on_end=self._on_end)` |

**Critical:** the existing caller at `widgets/media.py:222–223` already
wraps callbacks in `app.call_from_thread`. Once the poller marshals
internally, those wrappers MUST be stripped — passing them through the
new poller would have the poller schedule `app.call_from_thread(...)` to
run on the loop thread, where invoking `call_from_thread` from the loop
thread itself raises `RuntimeError`. The migration is therefore TWO edits
at this site: (1) insert `self.app` as the second positional arg, and
(2) replace each lambda with the bare bound-method reference
(`self._on_tick`, `self._on_end`).

Tests (must update — same commit):

| File | Line | Current call shape | New call shape |
| --- | --- | --- | --- |
| `tests/tui/test_inline_media.py` | 140 | `MpvPoller(ctrl, on_tick=…, on_end=…)` | `MpvPoller(ctrl, app, on_tick=…, on_end=…)` where `app = MagicMock(spec=App)` |
| `tests/tui/test_inline_media.py` | 152 | `MpvPoller(ctrl, on_tick=…, on_end=lambda: ended.set())` | `MpvPoller(ctrl, app, on_tick=…, on_end=lambda: ended.set())` |
| `tests/tui/test_inline_media.py` | 160 | `MpvPoller(ctrl, on_tick=…, on_end=…)` | `MpvPoller(ctrl, app, on_tick=…, on_end=…)` |

All three pre-migration tests at `test_inline_media.py:140/152/160` are
**thread-based** (call `poller.start()` + `time.sleep(...)` and assert
side-effects on a list/Event populated by callbacks). After THR-2 the
poller routes every callback through `app.call_from_thread`, so a plain
`MagicMock` would *record* the dispatch but never invoke the callback,
breaking the existing assertions.

Migration recipe (apply uniformly to all three tests):

1. Insert `app = MagicMock(spec=App)` and pass it as the second positional
   `MpvPoller(ctrl, app, on_tick=…, on_end=…)`.
2. Set `app.call_from_thread = MagicMock(side_effect=lambda fn, *a:
   fn(*a))` — identity dispatch makes the marshalling transparent so the
   thread/sleep pattern keeps working without further changes.

`app` is the **second positional** parameter (between `ctrl` and
`on_tick`); existing callers pass `on_tick`/`on_end` as kwargs, so the
migration is a single positional insert at index 1. Do not make `app`
keyword-only — keeping it positional matches `ctrl`'s style and keeps the
diff small.

The new THR-2 unit tests below exercise `poller._poll_once()` directly —
no thread, no Event, no `time.sleep` — and use a plain `MagicMock` for
`call_from_thread` (no `side_effect`) because they assert *only* that
marshalling occurred, not the downstream callback effect.

Verify completeness with `grep -rn "MpvPoller(" hermes_cli/ tests/` after
edit — expect zero pre-migration shapes (every match should include `app`
or `MagicMock(spec=App)` in the args).

### Tests (4)

- `test_on_tick_marshalled_through_app` — `app = MagicMock(spec=App)`, `ctrl
  = MagicMock(is_alive=lambda: True, get_position=lambda: 1.0,
  get_duration=lambda: 10.0)`, bind a local `tick_mock = Mock()` and pass
  `MpvPoller(ctrl, app, on_tick=tick_mock, on_end=Mock())`. Call
  `poller._poll_once()`; assert returns `True`; assert
  `app.call_from_thread.call_args == call(tick_mock, 1.0, 10.0)`.
  (`poller._on_tick is tick_mock` because `__init__` stores the parameter
  unmodified — either reference works for the assertion.)
- `test_on_end_marshalled_through_app` — `ctrl.is_alive` returns `False`;
  call `poller._poll_once()`; assert returns `False`; assert
  `app.call_from_thread.call_args == call(poller._on_end)`.
- `test_callbacks_not_invoked_directly` — `app.call_from_thread = MagicMock()`
  (records but does NOT invoke the callable); call `poller._poll_once()`;
  assert `poller._on_tick.call_count == 0` and `app.call_from_thread.
  call_count == 1`. Confirms the poller never reaches the callback directly.
- `test_runtime_error_during_shutdown_exits_cleanly` —
  `app.call_from_thread.side_effect = RuntimeError("App not running")`; call
  `poller._poll_once()`; assert returns `False` (loop exits), no exception
  re-raised, and `caplog.records` contains a DEBUG-level entry mentioning
  `"call_from_thread"` (use `caplog.set_level(logging.DEBUG,
  logger="hermes_cli.tui.media_player")`).

---

## THR-3 — Document `_NotifyListener.on_event` worker-thread callback contract

### Problem

`hermes_cli/tui/session_manager.py:213` — `_NotifyListener` class. Its
`__init__` (line 220) already uses `Callable[[dict], None]`, and `_handle`
(line 274) runs on a worker thread (`Thread(daemon=True, target=…)` started
inside `start()`) and calls `self._on_event(json.loads(line))` directly.

The current registered callback (`_on_session_notify_event` in
`services/sessions.py:202`) does its own `app.call_from_thread`, so today
the contract holds. But the worker-thread invariant is undocumented in the
class docstring (which only mentions newline-delimited JSON). A future
caller could register a direct widget mutation and silently corrupt UI.

### Fix

Extend the existing class docstring (do NOT replace — the JSON-framing note
is still accurate). Append the threading paragraph after the existing body:

```python
class _NotifyListener:
    """Daemon thread that listens on a UNIX socket for cross-session notifications.

    Calls on_event(event_dict) on receipt. Socket is created fresh on start(),
    closed on stop(). Messages are newline-delimited JSON.

    Threading contract: ``on_event`` is invoked from a worker thread. Callers
    MUST marshal any UI mutation via ``app.call_from_thread(...)`` — do NOT
    touch widget state directly. Direct mutation is a Textual contract
    violation and will silently corrupt the UI under load.
    """

    def __init__(
        self,
        socket_path: str,
        on_event: Callable[[dict], None],  # invoked off-thread, see docstring
    ) -> None:
        ...
```

The `__init__` annotation is already `Callable[[dict], None]` (verified at
line 220) — no signature change. The fix is **docstring text + inline
annotation comment** only. Do NOT touch the existing `__init__` body
fields (`_socket_path`, `_thread`, `_stop_event`, `_sock`, `_lock`) — the
snippet above shows only the signature for context.

Awaitable-callback support (`Callable[[dict], Awaitable[None]]` overload
with `asyncio.iscoroutine` detection and `run_coroutine_threadsafe`
dispatch) is **out of scope** for this spec — defer to a follow-up if a
caller actually needs it.

### Tests (1)

- `test_notify_listener_docstring_warns_off_thread` — read
  `_NotifyListener.__doc__`; assert **all three** substrings `"worker
  thread"`, `"call_from_thread"`, and `"newline-delimited JSON"` are
  present (case-sensitive). The third substring guards against accidentally
  replacing (rather than extending) the existing docstring during the
  edit. Also use `inspect.signature(_NotifyListener.__init__)` and read
  `params["on_event"].annotation`; under `from __future__ import annotations`
  this is a string already, otherwise it's a `typing` object — normalize
  via `str(annotation)` then assert both `"Callable"` and `"dict"` appear
  as substrings (case-sensitive). This locks the type contract beyond the
  prose regardless of `__future__` import state.

---

## THR-4 — Document threading semantics of `services/io.py` output queue

### Problem

`hermes_cli/tui/services/io.py:127` (inside `IOService.write_output`, in the
non-CPython-fast-path branch) uses:

```python
app._event_loop.call_soon_threadsafe(app._output_queue.put_nowait, text)
```

This is correct **today** because `put_nowait` is sync. If the queue is ever
swapped for an async producer, this pattern breaks silently —
`call_soon_threadsafe` runs the callable in the loop but does not await it.

Note line 173 (`asyncio.run_coroutine_threadsafe(_send_flush(), …)` in
`flush_output`) is already correct (coroutine-aware) and is **not** in
scope here. Line 212 (also `run_coroutine_threadsafe`) is likewise out of
scope.

The CPython fast-path branch (`io.py:124–126`) calls `put_nowait` directly
without `call_soon_threadsafe`; that is correct because the fast-path is
gated to running on the event-loop thread already. The contract comment
applies only to the threadsafe branch at line 127.

### Fix

Add a comment immediately above the `call_soon_threadsafe` call at line 127
(the `else` branch of `_CPYTHON_FAST_PATH`):

```python
else:
    # `put_nowait` is sync; `call_soon_threadsafe` is correct for thread →
    # loop scheduling here. If `_output_queue` ever becomes an async-producer
    # (e.g. `await put(...)`), switch to
    # `asyncio.run_coroutine_threadsafe(...)` instead.
    app._event_loop.call_soon_threadsafe(
        app._output_queue.put_nowait, text
    )
```

No `# allow-sync-io:` marker is required: the RX2 `scan_sync_io` linter
targets blocking sync-IO primitives (`open`, `subprocess.run`,
`urlretrieve`, etc.), not asyncio-loop scheduling helpers like
`call_soon_threadsafe`. Verified by grepping
`hermes_cli/` — no existing `allow-sync-io` marker decorates any
`call_soon_threadsafe`/`run_coroutine_threadsafe` call. No change to
control flow.

### Tests (1)

- `test_io_boundary_threading_comment_present` — read
  `hermes_cli/tui/services/io.py` as text split into lines; locate the
  exact line containing `call_soon_threadsafe(` (expect exactly one such
  match); assert that the contiguous block of comment lines (lines whose
  stripped text starts with `#`) immediately preceding that call line
  contains both substrings `"put_nowait"` and `"run_coroutine_threadsafe"`.
  This is robust to comment-block length (3, 4, or 5 lines all pass) and
  to formatter-induced line wrapping. Failing assertion message must
  include the discovered line number of `call_soon_threadsafe(`.

---

## Implementation order

1. **THR-1** — local fix to `tools_overlay.py` only (replace 3
   `asyncio.ensure_future` calls with `asyncio.create_task`, store handles,
   promote local `import asyncio` to module-level, extend existing sync
   `on_unmount` with cancellation). No external callers change.
2. **THR-2** — touches `MpvPoller` constructor. Single-commit landing
   sequence: (a) add `from textual.app import App` import to
   `media_player.py`, (b) add `app` positional arg to `MpvPoller.__init__`
   and extract `_poll_once`, (c) update production caller at
   `widgets/media.py:220`, (d) migrate the three test sites at
   `tests/tui/test_inline_media.py:140/152/160` per the recipe above,
   (e) add the four new `_poll_once` unit tests.
3. **THR-3** + **THR-4** — documentation/typing only; safe last.

THR-2 is the only risky change because it changes a constructor signature.
Land THR-2 with a single commit that updates all callers (verified via grep
beforehand).

---

## Test file layout

```python
# tests/tui/test_mech_sweep_threading.py

class TestThr1ToolsOverlayCreateTask: ...    # 3 tests
class TestThr2MpvPollerMarshalled: ...       # 4 tests (incl. shutdown race)
class TestThr3NotifyListenerContract: ...    # 1 test (docstring + signature)
class TestThr4IoBoundaryDoc: ...             # 1 test
# Total: 9 tests
```

THR-1/THR-2 use mock `app` with `call_from_thread = MagicMock`; THR-3/THR-4
are docstring/source-text reads.
