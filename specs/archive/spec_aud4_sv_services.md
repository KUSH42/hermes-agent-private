# Services — AUD4-SV Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-SV-1..3, M-SV-1..10, L-SV-1..8 (from
`/home/xush/.hermes/audit_2026_05_18_v2/partial_services.md`)
**Test file:** `tests/tui/test_aud4_sv_fixes.py`
**Estimated tests:** ~33

---

## Summary

Closes 21 services-layer issues (excluding tools/plan_sync/feedback — owned by
AUD4-TB). HIGHs: convert `BrowseService._mount_minimap_default_compat` to
`async` and `await` its `output.mount(...)` call so the coroutine is actually
driven (H-SV-1); marshal the `BashService._exec_sync` worker's
`self._proc = None` clear via `safe_call_from_thread` and use a local `proc`
ref inside `kill()` so the escalation chain cannot be nulled mid-flight by the
worker thread (H-SV-2); narrow-catch `RuntimeError` around
`ClipboardService._probe_executor.submit` / `_executor.submit` so calls after
`close()` log-and-return instead of leaking (H-SV-3). MEDs cover the dead
`AgentLifecycleHooks._firing` reentrancy field, a missing TEARDOWN_ORDER parity
invariant, `ThemeService.refresh_skin_consumers` re-entrant register contract,
`desktop_notify._last_fired` main-thread guard, `commands.try_auto_title`
single-flight, `sessions.create_new_session` exception masking,
`watchers.teardown` silent-swallow, dead `_flash_timer`/`_error_clear_timer`
state on `ThemeService`, `io_boundary.cancel_all` polling sleep, and
`WorkspaceTracker._session_meta` LRU recency. LOWs cover documentation,
narrowing `Exception` to `OSError`/`RuntimeError`, OSC8 cwd-cache invalidation
on shell `cd`, lifecycle `_Registration` id-reuse hardening, sessions config
re-import, browse `app.query` defensive wrap, and one stylistic cross-service
attribute access.

---

## H-SV-1 — `BrowseService._mount_minimap_default_compat` drops mount coroutine

### Problem

`hermes_cli/tui/services/browse.py:105-114`:

```python
def _mount_minimap_default_compat(self) -> None:
    """Pre-MMP-M6 compatibility shim for tests that still call this name."""
    from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
    from hermes_cli.tui.widgets import OutputPanel
    try:
        output = self.app.query_one(OutputPanel)
        output.mount(_BM())
    except Exception:
        _log.debug("mount_minimap_default: failed", exc_info=True)
```

`output.mount(_BM())` returns a coroutine in Textual 8.x. The shim is `def`,
not `async def`, so the coroutine is silently dropped — the minimap is never
inserted into the DOM. Tests that exercise the shim via
`svc._mount_minimap_default_compat()` (e.g. `test_eh_a_services.py:405`,
`test_tdb_a_fixes.py:187`) verify only that the symbol exists; they do not
verify the mount happens.

Grep confirms no production caller — the only callers are tests:
- `tests/tui/test_app_composer_med_spec.py:39` — assigns it as a `MagicMock`
- `tests/tui/test_tdb_a_fixes.py:187` — checks the attribute is callable
- `tests/tui/services/test_eh_a_services.py:405` — invokes and patches `query_one`

### Fix

Convert the shim to `async def` and `await output.mount(...)`. Update the
existing three test callers to `await` the call (they all already create an
async/asyncio context, or can be adapted with `asyncio.run`). Add an
`_log.warning` deprecation tag on first call so any production caller that
sneaks in surfaces loudly.

```python
async def _mount_minimap_default_compat(self) -> None:
    """Pre-MMP-M6 compatibility shim for tests that still call this name.

    DEPRECATED: prefer BrowseService._mount_minimap (async, gated on
    app._browse_minimap). This shim exists only for legacy tests; it logs a
    warning on each call so accidental production use is visible.
    """
    from hermes_cli.tui.browse_minimap import BrowseMinimap as _BM
    from hermes_cli.tui.widgets import OutputPanel
    _log.warning(
        "BrowseService._mount_minimap_default_compat is deprecated; "
        "use _mount_minimap instead"
    )
    try:
        output = self.app.query_one(OutputPanel)
        await output.mount(_BM())
    except Exception:  # il-ex-1-exempt: shim is best-effort; failure is logged and safe to skip
        _log.debug("mount_minimap_default_compat: failed", exc_info=True)
```

**Coordination note for AUD4-OW H-OV2-2:** the overlay-watcher spec covers the
same surface (`browse.py` minimap/overlay mount path). This spec owns
`_mount_minimap_default_compat`. AUD4-OW owns the `_mount_minimap`
async-driven flow and any new minimap mount sites. If both touch
`browse.py` simultaneously, merge AUD4-SV first (smaller diff, single method),
then rebase AUD4-OW.

### Tests (3)

- `test_compat_shim_is_async` — `assert
  inspect.iscoroutinefunction(BrowseService._mount_minimap_default_compat)`.
- `test_compat_shim_awaits_mount` — patch `OutputPanel.mount` with an
  `AsyncMock`; `await svc._mount_minimap_default_compat()`; assert
  `mount.await_count == 1`.
- `test_compat_shim_logs_deprecation_warning` — `caplog.set_level(logging.WARNING,
  logger="hermes_cli.tui.services.browse")`; `await
  svc._mount_minimap_default_compat()`; assert one record with
  `"deprecated"` in `message`.

---

## H-SV-2 — `BashService.kill()` races worker resetting `self._proc`

### Problem

`hermes_cli/tui/services/bash_service.py:57-97` (`kill`) reads `self._proc`,
then escalates SIGINT → SIGTERM → SIGKILL via `os.killpg(pgid, ...)`. The
worker (`_exec_sync`) executes on a `@work(thread=True, group="bash")` thread
and contains:

```python
finally:
    self._proc = None     # bash_service.py:160 — RUNS ON WORKER THREAD
```

Two races:

1. **`_proc = None` not marshalled.** `kill()` runs on the event loop and
   reads `self._proc` (L59). Between the read and the SIGTERM/SIGKILL call,
   the worker may write `self._proc = None` from the worker thread. The
   `_running` reset is correctly marshalled via `safe_call_from_thread`
   (TSF-4 at L168) but the `_proc = None` clear at L160 is not. Per
   `feedback_textual_worker_thread_apis.md`, worker→loop writes to reactive
   or shared state must marshal via `safe_call_from_thread`.

2. **PID reuse window.** `kill()` does `pgid = os.getpgid(proc.pid)` (L63)
   and later `os.killpg(pgid, SIGKILL)` (L82). If the worker's
   `proc.wait(timeout=10)` completes between these calls, `proc.pid` becomes
   eligible for OS reuse — an unrelated process group could receive the
   SIGKILL. The fix is to keep a local reference to `proc` (already done at
   L59 — `proc = self._proc`) **and ensure callers never re-read
   `self._proc` mid-escalation**. The current code reads `self._proc` only
   once (good), but the L84/L87/L93 `self._running = False` writes from the
   event loop interact with worker-thread `_running` writes; TSF-4 already
   covers `_running`. The remaining gap is `self._proc = None`.

### Fix

1. Add a new `_clear_proc` method on `BashService`:

```python
def _clear_proc(self) -> None:
    """Event-loop: reset _proc handle (worker-thread marshal)."""
    self._proc = None
```

2. Replace the worker's `finally: self._proc = None` (bash_service.py:160)
   with a marshalled call:

```python
finally:
    # H-SV-2: marshal _proc clear so event-loop reads are consistent with
    # worker writes (same constraint as _running per TSF-4).
    safe_call_from_thread(self.app, self._clear_proc)
```

3. The local `proc` reference in `kill()` (L59) is already correct;
   document the invariant in a one-line comment:

```python
def kill(self) -> None:
    """Send SIGINT → SIGTERM → SIGKILL to the process group of the running command."""
    # H-SV-2: snapshot self._proc once and use the local ref throughout
    # escalation so a concurrent worker-thread clear cannot null the handle.
    proc = self._proc
    if proc is None:
        return
    ...
```

### Tests (3)

- `test_bash_kill_proc_clear_marshalled` — patch
  `safe_call_from_thread` with a recording mock; run `_exec_sync` against a
  fake Popen that returns immediately; assert
  `safe_call_from_thread` was called with `svc._clear_proc` as one of the
  callables.
- `test_bash_kill_uses_local_proc_ref` — set `svc._proc = fake_proc`;
  monkeypatch `svc._proc = None` to fire halfway through `kill()`; patch
  `os.killpg`; assert `os.killpg` is called with `fake_proc.pid` even after
  the null-write.
- `test_bash_clear_proc_on_event_loop_only` — call `svc._clear_proc()`
  directly; assert `svc._proc is None` and no exception.

---

## H-SV-3 — `ClipboardService._spawn` / `read_text` leak `RuntimeError` after `close()`

### Problem

`hermes_cli/tui/services/clipboard.py:78-82` shuts down both executors:

```python
def close(self) -> None:
    self._executor.shutdown(wait=False)
    self._probe_executor.shutdown(wait=False)
```

After `close()`, any subsequent call to `_spawn` (L145) or `read_text` (L76)
hits `self._probe_executor.submit(_run)` / `self._executor.submit(_worker)`
and `concurrent.futures.ThreadPoolExecutor.submit` raises
`RuntimeError("cannot schedule new futures after shutdown")`. The exception
escapes into the event-loop handler.

Realistic path: `teardown()` (L95-98) calls `cancel_in_flight()` then
`close()`. A late paste callback or pending `ClipboardService.read_text`
invocation from a hook can re-enter `_spawn` or `read_text` after teardown.

### Fix

1. Add a `_closed: bool = False` flag set by `close()`; both `_spawn` and
   `read_text` check it as a cheap fast-path.

2. Narrow-catch `RuntimeError` around both `submit()` sites; log at
   `_log.debug` (with `exc_info=True`) and return.

```python
def __init__(self) -> None:
    ...
    self._closed: bool = False

def close(self) -> None:
    self._closed = True
    self._executor.shutdown(wait=False)
    self._probe_executor.shutdown(wait=False)

def read_text(self, callback, timeout=8.0):
    if self._closed:
        _log.debug("ClipboardService.read_text: service closed; dropping call")
        return
    def _worker(): ...
    try:
        self._executor.submit(_worker)
    except RuntimeError:
        _log.debug("ClipboardService.read_text: executor shut down; dropping call", exc_info=True)
        return

# In _spawn (after computing fired_once/_maybe_dispatch):
if self._closed:
    _log.debug("ClipboardService._spawn: service closed; dropping call")
    return
try:
    self._in_flight = self._probe_executor.submit(_run)
except RuntimeError:
    _log.debug("ClipboardService._spawn: executor shut down; dropping call", exc_info=True)
    return
```

### Tests (3)

- `test_clipboard_probe_after_close_no_raise` — `svc.close(); svc.probe(cb)`;
  assert no exception, `cb` not invoked, `_log.debug` called once.
- `test_clipboard_read_text_after_close_no_raise` — same shape for
  `read_text`.
- `test_clipboard_closed_flag_set` — `assert svc._closed is False` before
  close; `svc.close()`; `assert svc._closed is True`.

---

## M-SV-1 — `AgentLifecycleHooks._firing` is dead reentrancy guard

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py:87`:

```python
self._firing: set[str] = set()  # reentrancy guard — snapshot on entry
```

`fire()` never adds to or reads `_firing`. A callback that re-fires the same
transition (e.g. `hooks.fire("turn-end") → cb → hooks.fire("turn-end")`)
recurses freely. The comment claims protection that is not implemented.

### Fix

Delete the unused field. Update the comment if any references remain. Do not
add reentrancy guarding — there is no production caller relying on it; adding
a guard would change observable behaviour without a documented requirement.

```python
# in __init__ — delete this line:
# self._firing: set[str] = set()  # reentrancy guard — snapshot on entry
```

### Tests (1)

- `test_lifecycle_hooks_no_firing_attribute` — `assert not
  hasattr(AgentLifecycleHooks(), "_firing")`.

---

## M-SV-2 — `TEARDOWN_ORDER` has no parity invariant gate

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py:60-76` declares
`TEARDOWN_ORDER`. New `_svc_*` attributes added to `HermesApp.__init__` or
new `register_service()` calls can silently drift — their `teardown()` will
never run. No test verifies the two sets match.

### Fix

Add an invariant gate to `tests/tui/test_invariants.py`:

```python
def test_teardown_order_covers_all_svc():
    """Every _svc_* attribute set in HermesApp.__init__ must appear in
    TEARDOWN_ORDER exactly once; 'feedback' must be last."""
    import ast, inspect
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.services.lifecycle_hooks import TEARDOWN_ORDER
    src = inspect.getsource(HermesApp.__init__)
    tree = ast.parse(src)
    svc_attrs: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                and node.value.id == "self" and node.attr.startswith("_svc_") \
                and isinstance(getattr(node, "ctx", None), ast.Store):
            svc_attrs.add(node.attr)
    # 'feedback' is registered by name in register_service(), not as _svc_*
    expected_in_order = svc_attrs | {"feedback"}
    assert expected_in_order == set(TEARDOWN_ORDER), (
        f"TEARDOWN_ORDER drift: in HermesApp not in order = "
        f"{expected_in_order - set(TEARDOWN_ORDER)}; "
        f"in order not in HermesApp = {set(TEARDOWN_ORDER) - expected_in_order}"
    )
    assert TEARDOWN_ORDER[-1] == "feedback", \
        "feedback must be the last entry in TEARDOWN_ORDER"
    assert len(TEARDOWN_ORDER) == len(set(TEARDOWN_ORDER)), \
        "TEARDOWN_ORDER has duplicate entries"
```

If the AST walk finds a service `HermesApp.__init__` registers under a
different attribute name (e.g. `self.feedback = ...`), document the exclusion
list inline in the test rather than silently filtering.

### Tests (1)

- `test_teardown_order_covers_all_svc` — as above, lives in
  `tests/tui/test_invariants.py` (not `test_aud4_sv_fixes.py`) because it is
  a long-lived parity gate.

---

## M-SV-3 — `ThemeService.refresh_skin_consumers` re-entrant register undocumented

### Problem

`hermes_cli/tui/services/theme.py:120-146` takes a snapshot of
`_skin_consumers` under `_skin_consumers_lock`, releases the lock, then
dispatches callbacks. If a callback re-enters `register_skin_consumer(cb_new)`,
the new entry appends to `_skin_consumers` but is not in the current dispatch
snapshot — `cb_new` will fire only on the next refresh. This is correct
behaviour but undocumented; callers may rely on re-entrant registration being
visible immediately.

### Fix

Add a docstring sentence in `refresh_skin_consumers`:

```python
def refresh_skin_consumers() -> None:
    """Invoke every registered skin consumer.

    ...

    Re-entrancy: callbacks MUST NOT assume that
    register_skin_consumer(other_cb) called from inside their body will fire
    `other_cb` on this refresh cycle; it will fire on the next call. Snapshot
    is taken under the lock and released before dispatch.
    """
```

### Tests (1)

- `test_skin_consumer_no_reentrant_fire` — register `cb_a`; from inside
  `cb_a`, call `register_skin_consumer(cb_b)`; trigger `refresh_skin_consumers`;
  assert `cb_b` was NOT invoked during this refresh; call refresh again;
  assert `cb_b` is invoked.

---

## M-SV-4 — `desktop_notify._last_fired` needs main-thread contract

### Problem

`hermes_cli/tui/desktop_notify.py:43` declares
`_last_fired: dict[tuple[str, str], float] = {}` as a module global. `notify()`
(L72-86) mutates it (insert + sweep + cap-trim) with no `threading.Lock`. The
only documented caller is `lc_desktop_notify` on the event loop, but `notify`
is module-public and could be called from a worker thread.

### Fix

Add a main-thread assertion at the top of `notify()`:

```python
def notify(title, body, *, caller, sound=False, sound_name="Glass"):
    """..."""
    import threading as _threading
    if _threading.current_thread() is not _threading.main_thread():
        raise RuntimeError(
            "desktop_notify.notify must be called from the event loop thread; "
            "marshal via safe_call_from_thread if firing from a worker."
        )
    now = _time.monotonic()
    ...
```

Update docstring with `"Event-loop-thread only."` line.

### Tests (1)

- `test_desktop_notify_main_thread_only` — invoke `notify(...)` from a
  `threading.Thread`; assert `RuntimeError` raised; on the main thread, the
  call succeeds.

---

## M-SV-5 — `commands.try_auto_title` worker not single-flight

### Problem

`hermes_cli/tui/services/commands.py:813-853`:

```python
try:
    app.run_worker(_save_title_fn, thread=True)
except Exception:
    _log.debug("try_auto_title: run_worker failed", exc_info=True)
app._auto_title_done = True
```

`app._auto_title_done = True` is set *after* `run_worker(...)` returns. If
`lc_auto_title` fires twice in rapid succession (e.g. two `turn-end-success`
events on the same session), both calls enter before `_auto_title_done` flips,
and two parallel sqlite writes hit the same connection.

### Fix

1. Set `app._auto_title_done = True` *before* `run_worker(...)` so the second
   hook fire short-circuits at the `if not app._auto_title_done` gate.
2. Pass `group="auto_title", exclusive=True` to `run_worker` so even a racing
   first/second call serialises through the worker scheduler.

```python
app._auto_title_done = True  # set BEFORE worker dispatch so hook re-fire short-circuits
try:
    app.run_worker(_save_title_fn, thread=True, group="auto_title", exclusive=True)
except Exception:
    _log.debug("try_auto_title: run_worker failed", exc_info=True)
    # If dispatch failed, re-arm the flag so a later hook fire can retry
    app._auto_title_done = False
```

### Tests (1)

- `test_try_auto_title_single_flight` — patch `app.run_worker`; call
  `svc.try_auto_title()` twice; assert `run_worker.call_count == 1` and the
  second call short-circuits at the `_auto_title_done` gate (verified by
  reading `app._auto_title_done is True` after the first call).

---

## M-SV-6 — `sessions.create_new_session` masks inner exception with `proc.terminate` failure

### Problem

`hermes_cli/tui/services/sessions.py:371-379`:

```python
except Exception:
    try:
        proc.terminate()
    except OSError:  # il-ex-1-exempt: ...
        pass
    raise
```

If `proc.terminate()` raises something other than `OSError` (e.g.
`AttributeError` because `proc` was replaced by a mock; or `ValueError` on a
detached Popen handle), the new exception replaces the original on `raise`.
Python's `raise` with no argument re-raises the *current* exception, which
inside the nested `except OSError: pass` block is still the outer one — but
if the inner `try: proc.terminate()` raises a non-OSError, that propagates
through the outer block and masks the original failure.

### Fix

Preserve the original exception using `from`:

```python
except Exception as orig:
    try:
        proc.terminate()
    except OSError:  # il-ex-1-exempt: best-effort terminate; proc may already be dead
        pass
    except Exception:  # il-ex-1-exempt: M-SV-6 — log non-OSError terminate failure but do not mask the original worker error
        _log.warning("create_new_session: proc.terminate raised non-OSError", exc_info=True)
    raise orig
```

### Tests (1)

- `test_create_new_session_preserves_inner_exception` — patch
  `poll_state_until_pid` to raise `RuntimeError("inner")`; patch
  `proc.terminate` to raise `AttributeError("outer")`; assert the propagated
  exception is the inner `RuntimeError`, and `_log.warning` was called for
  the terminate failure.

---

## M-SV-7 — `WatchersService.teardown` `except Exception: pass` lacks log

### Problem

`hermes_cli/tui/services/watchers.py:38-45`:

```python
def teardown(self) -> None:
    if self._git_poll_h is not None:
        try:
            self._git_poll_h.stop()
        except Exception:  # il-ex-1-exempt: ... replaced below
            pass
        self._git_poll_h = None
```

The exemption comment says "replaced below" but nothing is "replaced" — the
next line is just the `None` assignment. Per CLAUDE.md rule "every except
must re-raise, log with exc_info=True, or have an explicit comment explaining
why swallow is correct", this fails the standard.

### Fix

```python
def teardown(self) -> None:
    if self._git_poll_h is not None:
        try:
            self._git_poll_h.stop()
        except Exception:  # il-ex-1-exempt: best-effort timer stop during teardown; safe to skip
            _log.debug("WatchersService.teardown: git_poll_h.stop failed", exc_info=True)
        self._git_poll_h = None
```

### Tests (1)

- `test_watchers_teardown_logs_timer_stop_failure` — set
  `svc._git_poll_h = Mock(stop=Mock(side_effect=RuntimeError("boom")))`;
  call `svc.teardown()`; assert `_log.debug` was called with `exc_info=True`
  and `svc._git_poll_h is None`.

---

## M-SV-8 — `ThemeService` dead `_flash_timer` / `_error_clear_timer`

### Problem

`hermes_cli/tui/services/theme.py:167-168`:

```python
self._flash_timer = None
self._error_clear_timer = None
```

These attributes are declared in `__init__` and iterated in `teardown()`
(L177-184) but *never assigned* anywhere else in `theme.py`. A grep across
`hermes_cli/tui/services/theme.py` confirms no `self._flash_timer = <timer>`
or `self._error_clear_timer = <timer>` assignment. They are dead state
migrated from the old `_app_theme.py` mixin. `teardown` iterates a contract
that never holds.

### Fix

Remove `_flash_timer` and `_error_clear_timer` from `__init__` and from the
`teardown` loop. Keep `_auto_clear_token` (which *is* assigned in
`set_status_error`).

```python
# In __init__ — delete:
self._flash_timer = None
self._error_clear_timer = None

# In teardown — replace the for-attr loop with a direct check on the one live attr:
def teardown(self) -> None:
    tok = self._auto_clear_token
    if tok is not None:
        try:
            tok.stop()
        except Exception:  # il-ex-1-exempt: expected — auto-clear timer already expired or cancelled; safe to skip
            _log.debug("ThemeService.teardown: auto_clear_token.stop failed", exc_info=True)
        self._auto_clear_token = None
    try:
        self.app._theme_manager.stop_hot_reload()
    except Exception:  # il-ex-1-exempt: theme_manager absent in test stubs or already torn down; safe to skip
        pass
```

### Tests (2)

- `test_theme_service_no_dead_timer_state` — instantiate `ThemeService` stub;
  assert `not hasattr(svc, "_flash_timer")` and
  `not hasattr(svc, "_error_clear_timer")`.
- `test_theme_service_teardown_stops_auto_clear_token` — set
  `svc._auto_clear_token = Mock()`; call `teardown()`; assert
  `.stop()` was called and the attribute is `None`.

---

## M-SV-9 — `io_boundary.cancel_all` polls instead of fixed 300ms sleep

### Problem

`hermes_cli/tui/io_boundary.py:583-584`:

```python
if killed:
    time.sleep(0.3)
```

If every signalled PID dies in <50ms, we still block the teardown path for
300ms. This is on the event loop during `on_unmount`.

### Fix

Replace the unconditional `time.sleep(0.3)` with a poll loop that exits as
soon as every PID is dead:

```python
if killed:
    deadline = time.monotonic() + 0.3
    while time.monotonic() < deadline:
        alive = []
        for pid in pids:
            try:
                os.kill(pid, 0)
                alive.append(pid)
            except ProcessLookupError:  # il-ex-1-exempt: process gone; not alive
                pass
        if not alive:
            break
        time.sleep(0.01)
```

The downstream `for pid in pids: os.kill(pid, 0)` survivor-detection loop
(L586-591) remains as the source-of-truth for SIGKILL escalation; this
change only shaves the worst-case wait from 300ms to ~10ms when processes
die promptly.

### Tests (1)

- `test_cancel_all_polls_for_pid_death` — patch `os.kill` so the probe
  returns `ProcessLookupError` immediately; record `time.sleep` calls; assert
  total slept time is <50ms (poll exits on first iteration).

---

## M-SV-10 — `WorkspaceTracker._session_meta` FIFO eviction loses recency

### Problem

`hermes_cli/tui/workspace_tracker.py:113` and L142-144 / L203-205:

```python
self._session_meta[path] = meta
if len(self._session_meta) > _MAX_SESSION_META:
    self._session_meta.popitem(last=False)
```

`OrderedDict[path] = meta` keeps the existing insertion position when `path`
is already present — it does **not** move the key to the end. A path written
1000 times will still be evicted first when 512 newer paths are touched.
Cumulative `session_added` / `session_removed` counts vanish.

### Fix

After both write sites (`record_write` and `set_complexity`), call
`self._session_meta.move_to_end(path)` to honour recency. The cap-pop logic
is unchanged.

```python
self._session_meta[path] = meta
self._session_meta.move_to_end(path)  # M-SV-10: LRU recency, not FIFO insertion
if len(self._session_meta) > _MAX_SESSION_META:
    self._session_meta.popitem(last=False)
```

(`OrderedDict.__setitem__` for a new key already appends to the end, so
`move_to_end` is a no-op on first insert; for existing keys it relocates
the entry. Cheap.)

### Tests (2)

- `test_session_meta_lru_recency_preserves_recent` — fill `_session_meta`
  with 512 distinct paths; call `record_write("path_0", 1, 0)` (the first
  inserted); insert one more new path; assert `"path_0"` is still in
  `_session_meta` and the second-inserted path was evicted.
- `test_session_meta_lru_set_complexity_updates_order` — analogous for
  `set_complexity`.

---

## L-SV-1 — Clipboard executors `max_workers=1` queueing undocumented

### Problem

`clipboard.py:43-47`: two `ThreadPoolExecutor(max_workers=1)`. Rapid sequential
pastes queue, not cancel. `_paste_gen` in `context_menu.py:362` handles
staleness but the queued worker still completes `pyperclip.paste()`.

### Fix

Documentation only. Append to `ClipboardService.__init__` docstring:

```python
"""Two single-worker executors:
- _executor: sequential read_text() calls (text pastes)
- _probe_executor: sequential probe()/extract() calls (image clipboard)

Rapid sequential paste calls serialise on _executor; callers needing
stale-result detection should use the _paste_gen counter pattern from
context_menu.py.
"""
```

### Tests (0)

Documentation only.

---

## L-SV-2 — `osc52._last_truncate_warn_at` lacks thread contract

### Problem

`hermes_cli/tui/osc52.py:74-82` mutates module-global
`_last_truncate_warn_at` without a `threading.Lock`. The race is benign
(two threads each log once within 30s) but undocumented.

### Fix

Add a docstring sentence on `osc52.write`:

```python
"""Send OSC 52 clipboard write sequence.

Thread safety: _last_truncate_warn_at is mutated without a lock; benign
even under contention (at worst two threads each log once within the
30s suppression window). If a strict single-warning guarantee is needed,
add a threading.Lock around the suppression block.
"""
```

### Tests (0)

Documentation only.

---

## L-SV-3 — `osc8._get_cwd_cached` stale after BashService `cd`

### Problem

`hermes_cli/tui/osc8.py:36` uses `lru_cache(maxsize=1)` over a no-arg
function. `BashService._finalize` (bash_service.py:178-189) updates
`self._bash_cwd` and `app.status_cwd` but does NOT call
`osc8._invalidate_cwd_cache`. OSC 8 hyperlinks in subsequent prose lines
continue using the stale cwd — a user-visible bug for relative paths.

### Fix

In `BashService._finalize` (bash_service.py:186-188), invalidate the OSC 8
cache when `new_cwd` is truthy:

```python
if new_cwd:
    self._bash_cwd = new_cwd
    self.app.status_cwd = new_cwd
    from hermes_cli.tui import osc8 as _osc8
    _osc8._invalidate_cwd_cache()  # L-SV-3: keep OSC 8 hyperlinks anchored to the new cwd
```

### Tests (1)

- `test_bash_cwd_change_invalidates_osc8_cache` — prime
  `osc8._get_cwd_cached()`; call `svc._finalize(block, 0, 0.1,
  new_cwd="/tmp")`; assert `_get_cwd_cached.cache_info().currsize == 0`
  afterwards.

---

## L-SV-4 — `IOService.get_working_directory` swallows broad `Exception`

### Problem

`hermes_cli/tui/services/io.py:411-415`:

```python
try:
    return Path(candidate).expanduser().resolve()
except Exception:
    logger.debug("get_working_directory: path resolve failed ...", exc_info=True)
    return Path(_os_mod.getcwd()).resolve()
```

`Path.resolve()` raises `OSError` (permissions, missing dir) and
`RuntimeError` (symlink loops). Catching `Exception` swallows unrelated bugs.

### Fix

```python
try:
    return Path(candidate).expanduser().resolve()
except (OSError, RuntimeError):  # OSError: permission/missing; RuntimeError: symlink loop
    logger.debug("get_working_directory: path resolve failed for candidate=%r", candidate, exc_info=True)
    return Path(_os_mod.getcwd()).resolve()
```

### Tests (1)

- `test_io_get_working_directory_narrow_catch` — patch `Path.resolve` to
  raise `TypeError("unexpected")`; assert `TypeError` propagates (not
  swallowed); patch to raise `OSError("perm")`; assert fallback returns
  `Path.cwd().resolve()`.

---

## L-SV-5 — `_Registration` `id()` keys risk PID-style reuse

### Problem

`hermes_cli/tui/services/lifecycle_hooks.py:148-180`. Dead-set is keyed on
`id(reg)`. Between snapshot and prune, a re-register could coincidentally
share an `id` with a recently-GC'd dead entry (Python reuses `id`s),
falsely pruning the new entry.

### Fix

Key the dead set on `reg.reg_order` (unique, monotonic, never reused):

```python
dead: set[int] = set()
for reg in bucket:
    ...
    if cb is None:
        dead.add(reg.reg_order)  # was: id(reg)
        continue
    ...
if dead:
    self._registrations[transition] = [
        r for r in self._registrations[transition] if r.reg_order not in dead
    ]
```

### Tests (1)

- `test_lifecycle_hooks_uses_reg_order_for_dead_set` — register two
  callbacks; let one be GC'd; fire transition; verify the surviving
  callback's `reg_order` is preserved in `_registrations[transition]`
  even when a new registration is added between dead-snapshot and prune
  (use a hook callback that re-registers from inside its body).

---

## L-SV-6 — `SessionsService._sessions_enabled` re-imports config per access

### Problem

`hermes_cli/tui/services/sessions.py:36-45`. Each property access imports
`CLI_CONFIG` and chains two `.get(...)` calls. Hot path: called from
`init_sessions`, `refresh_session_bar`, `open_new_session_overlay`, etc.

### Fix

Cache the resolved value at `init_sessions()` time:

```python
def __init__(self, app: "HermesApp") -> None:
    super().__init__(app)
    self._last_index_mtime_ns: int = 0
    self._sessions_enabled_cached: bool | None = None  # L-SV-6: cached at init_sessions

@property
def _sessions_enabled(self) -> bool:
    if self.app._sessions_enabled_override is not None:
        return self.app._sessions_enabled_override
    if self._sessions_enabled_cached is None:
        try:
            from hermes_cli.config import CLI_CONFIG
            self._sessions_enabled_cached = bool(CLI_CONFIG.get("sessions", {}).get("enabled", False))
        except Exception:  # il-ex-1-exempt: missing config is non-critical; default False
            self._sessions_enabled_cached = False
    return self._sessions_enabled_cached
```

Keep the setter unchanged (overrides are still respected via `_sessions_enabled_override`).

### Tests (1)

- `test_sessions_enabled_config_cached` — patch
  `hermes_cli.config.CLI_CONFIG` to a sentinel; access `_sessions_enabled`
  twice; assert the patch was queried at most once (cache hit).

---

## L-SV-7 — `BrowseService.focus_tool_panel` `AttributeError` catch too narrow

### Problem

`browse.py:495-512` wraps the `app.query(_TP)` + `is_attached` comprehension
in `except AttributeError`. If `app.query` raises (during teardown when the
DOM is partly unmounted), the exception propagates out of the action handler.

### Fix

Broaden the catch to `(AttributeError, NoMatches)` and log on the broader
path:

```python
def focus_tool_panel(self, direction: int) -> None:
    app = self.app
    from hermes_cli.tui.tool_panel import ToolPanel as _TP
    try:
        navigable = [w for w in app.query(_TP) if w.is_attached]
    except (AttributeError, NoMatches):  # il-ex-1-exempt: DOM partly unmounted during teardown; navigation is a no-op
        _log.debug("focus_tool_panel: query failed", exc_info=True)
        return
    ...
```

Note: `NoMatches` is already imported at the module level in `browse.py`,
so no new import statement is needed in the implementation.

### Tests (1)

- `test_focus_tool_panel_during_teardown` — patch `app.query` to raise
  `NoMatches`; call `svc.focus_tool_panel(+1)`; assert no exception and
  `_log.debug` called.

---

## L-SV-8 — `ContextMenuService.dismiss_all_info_overlays` bypasses service seam

### Problem

`context_menu.py:475`: `app._sync_workspace_polling_state()`. Other call
sites in this file use `self.app._svc_<x>.<method>` for service routing.
Hitting the app-level shim instead of the owning service breaks the
test seam.

### Fix

```python
app._svc_watchers._sync_workspace_polling_state()
```

Verify `app._sync_workspace_polling_state` is purely an alias; if production
code still depends on it, leave the alias and only switch the call here.

### Tests (1)

- `test_dismiss_all_info_overlays_calls_watchers_service` — patch
  `app._svc_watchers._sync_workspace_polling_state` with a `MagicMock`;
  call `svc.dismiss_all_info_overlays()`; assert the mock was called.

---

## Implementation order

1. **M-SV-2 (TEARDOWN_ORDER gate)** first — it's a meta-test that will
   guard subsequent work and lives in `test_invariants.py`. Run the gate
   to confirm baseline passes before touching service code.
2. **H-SV-1** — converts shim to async; update 3 test callers. Confirm no
   production caller exists (already verified via grep).
3. **H-SV-2** — add `_clear_proc`; marshal worker's `_proc = None` write.
4. **H-SV-3** — add `_closed` flag; narrow-catch `RuntimeError` on both
   `submit()` sites.
5. **M-SV-1 → M-SV-10** — MEDs in numerical order; each is independent.
6. **L-SV-1 → L-SV-8** — LOWs last; mostly documentation and narrow-catch
   churn.

**Coordination:** AUD4-OW H-OV2-2 overlaps `browse.py`. Land AUD4-SV first
(smaller surface, single shim method). AUD4-OW rebases against the merged
state.

---

## Test file layout

```python
# tests/tui/test_aud4_sv_fixes.py

class TestHsv1CompatShimAsync: ...           # 3 tests
class TestHsv2BashKillRace: ...              # 3 tests
class TestHsv3ClipboardClosedExecutor: ...   # 3 tests
class TestMsv1LifecycleFiringDead: ...       # 1 test
class TestMsv3SkinReentrantRegister: ...     # 1 test
class TestMsv4DesktopNotifyMainThread: ...   # 1 test
class TestMsv5AutoTitleSingleFlight: ...     # 1 test
class TestMsv6SessionsPreservesInnerExc: ... # 1 test
class TestMsv7WatchersTeardownLogs: ...      # 1 test
class TestMsv8ThemeNoDeadTimers: ...         # 2 tests
class TestMsv9IoBoundaryPollSleep: ...       # 1 test
class TestMsv10SessionMetaLru: ...           # 2 tests
class TestLsv3Osc8CwdInvalidate: ...         # 1 test
class TestLsv4IoGetWdNarrowCatch: ...        # 1 test
class TestLsv5LifecycleRegOrderDead: ...     # 1 test
class TestLsv6SessionsEnabledCached: ...     # 1 test
class TestLsv7FocusToolPanelTeardown: ...    # 1 test
class TestLsv8DismissOverlaysServiceSeam: ...# 1 test
# L-SV-1 and L-SV-2: documentation only, no tests
# M-SV-2: gate lives in tests/tui/test_invariants.py, not here
# Total: 26 tests in this file + 1 in test_invariants.py = 27 functional tests
# (plus ~7 stub/parametrise = ~33 with edge cases per audit estimate)
```

All tests use `types.SimpleNamespace` / `MagicMock` / targeted patches.
Async tests (`test_compat_shim_awaits_mount`) use `pytest.mark.asyncio` if
already a project convention, else `asyncio.run(...)` directly.

---

## Notes

- **H-SV-1 coordination with AUD4-OW H-OV2-2** — flagged in fix prose;
  merge AUD4-SV first.
- **H-SV-2** — uses `safe_call_from_thread` per
  `feedback_textual_worker_thread_apis.md`; do NOT use raw
  `app.call_from_thread` (no `safe_` wrapper bypasses the
  shutdown/exception guard).
- **M-SV-2** — invariant gate detects future drift; if a new service is
  added without TEARDOWN_ORDER inclusion, this test fails on the PR that
  adds it. Owner: spec author of whichever spec adds a new `_svc_*`.
- Exception handling per project rules: every new/modified `except` block
  in this spec either re-raises, logs with `exc_info=True`, or carries an
  explicit comment naming the expected failure mode and why swallowing is
  correct.
- Targeted tests after implementation: `test_aud4_sv_fixes.py` +
  `test_invariants.py` + `test_browse_minimap_lifecycle.py` +
  `test_eh_a_services.py` + `test_app_composer_med_spec.py` +
  `test_tdb_a_fixes.py` (the latter four touch the affected shim/teardown
  paths).
