# TUI — session_manager.py Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** H-2, H-3, M-8, M-9, M-14, L-20 (from tui-audit-2026-04-24.md)
**Test file:** `tests/tui/test_session_manager_hardening.py`
**Estimated tests:** 16

---

## Summary

Four targeted fixes to `hermes_cli/tui/session_manager.py`:

1. **SM-1** — `_NotifyListener`: add `threading.Lock` around `self._sock`
   to eliminate the data race between `stop()` and `_run()`; log
   `_on_event` dispatch failures in `_handle`.
2. **SM-2** — Delete the dead `_verify_cmdline` / `get_orphans` / `is_alive`
   cluster — all three have zero external callers and the developer already
   commented them as unreachable dead code.
3. **SM-3** — `SessionIndex.write()`: replace truncate-in-place with
   `tempfile.mkstemp` + `os.replace` so a crash during a write cannot leave
   `sessions.json` truncated.
4. **SM-4** — `_NotifyListener._handle`: narrow the broad
   `except (json.JSONDecodeError, Exception): pass` to log dispatcher errors.

H-2 (`fcntl.flock` on the event loop) is explicitly deferred by the existing
`allow-sync-io` comment; worker-thread migration stays out of scope.

M-14 (TOCTOU in `load_layout_blob`) is already handled by the existing
`except (json.JSONDecodeError, OSError): return {}` guard — no fix needed.

M-8 (`time.sleep` in `kill_session` / `poll_state_until_pid`) — both are
called only from `@work(thread=True)` methods in `services/sessions.py`
(lines 282 and 299); no event-loop concern, no fix needed.

---

## SM-1 — `_NotifyListener`: Lock on `_sock` + log dispatch errors

### Problem

`hermes_cli/tui/session_manager.py:258-282`

`stop()` reads and closes `self._sock` from the calling thread. `_run()`
assigns `self._sock = srv` from the daemon thread. No lock protects these
concurrent accesses. While Python's GIL prevents a torn read, the absence
of a lock means:

- A `stop()` call between thread start and the `self._sock = srv` assignment
  sees `None`, skips the close, and relies on `_stop_event` alone — the
  server socket is not closed until the next 1-second `accept` timeout.
- A second `start()` call (before the daemon thread exits its finally block)
  can call `unlink(missing_ok=True)` on the socket path while the previous
  `_run()` is still using it.

Additionally, `_handle` line 303 uses `except (json.JSONDecodeError, Exception): pass`
which discards any error thrown by `_on_event`, making silent failures
invisible.

```python
# current stop() — no lock
def stop(self) -> None:
    self._stop_event.set()
    if self._sock:          # ← unsynchronised read
        try:
            self._sock.close()
        except OSError:
            pass

# current _run() — no lock
self._sock = srv            # ← unsynchronised write

# current _handle — swallows dispatcher errors
    except (json.JSONDecodeError, Exception):
        pass
```

### Fix

Add `self._lock = threading.Lock()` in `__init__`. Wrap `_sock` reads/writes
in `_run()`, `stop()`, and the finally cleanup block. Narrow the
`_handle` dispatch catch to log errors.

```python
import logging
logger = logging.getLogger(__name__)

class _NotifyListener:
    def __init__(self, socket_path: str, on_event: Callable[[dict], None]) -> None:
        self._socket_path = socket_path
        self._on_event = on_event
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._lock = threading.Lock()           # ← NEW

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:                        # ← NEW
            if self._sock:
                try:
                    self._sock.close()
                except OSError:
                    pass

    def _run(self) -> None:
        try:
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(self._socket_path)
            srv.listen(4)
            srv.settimeout(1.0)
            with self._lock:                    # ← NEW
                self._sock = srv
            while not self._stop_event.is_set():
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._handle, args=(conn,), daemon=True).start()
        except OSError:
            pass
        finally:
            with self._lock:                    # ← NEW
                self._sock = None
            try:
                Path(self._socket_path).unlink(missing_ok=True)
            except OSError:
                pass

    def _handle(self, conn: socket.socket) -> None:
        try:
            buf = b""
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
            for line in buf.split(b"\n"):
                line = line.strip()
                if not line:
                    continue
                try:
                    self._on_event(json.loads(line))
                except json.JSONDecodeError:
                    pass                        # malformed line; skip silently
                except Exception:
                    logger.warning(             # ← NEW: was bare pass
                        "_NotifyListener._handle: on_event dispatch raised",
                        exc_info=True,
                    )
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
```

### Tests (7)

- `test_lock_created_on_init` — assert `hasattr(_NotifyListener(...), "_lock")`
  and it is a `threading.Lock` instance
- `test_stop_acquires_lock_before_closing_sock` — subclass `_NotifyListener`
  to record lock acquisition order; call `stop()` with a mock `_sock`; verify
  lock was held when `_sock.close()` was called
- `test_run_sets_sock_under_lock` — subclass `_NotifyListener`, override
  `_lock.__enter__` to record whether `_sock` is `None` at lock-entry time;
  start the listener and wait for the thread to bind; assert `_sock` was `None`
  at lock-entry and non-`None` after lock-exit (verifies assignment is inside
  the lock, not before it)
- `test_stop_before_sock_set_does_not_crash` — call `stop()` immediately after
  `start()` (before `_run` sets `_sock`); assert no exception
- `test_sock_is_none_after_run_exits` — start, then stop; join thread; assert
  `listener._sock is None`
- `test_handle_logs_on_event_dispatch_error` — inject `on_event` that raises
  `RuntimeError`; send a valid JSON line via socket; assert `logger.warning`
  called with `exc_info=True`
- `test_handle_silently_skips_json_decode_error` — send malformed JSON;
  assert no log call and no propagation

---

## SM-2 — Delete dead `_verify_cmdline`, `get_orphans`, `is_alive`

### Problem

`hermes_cli/tui/session_manager.py:135-164`

Three methods with zero external callers:

- `is_alive(record)` (line 135): calls `_verify_cmdline` then immediately
  fails the PID reuse guard — the developer comment reads:
  `"allow-sync-io: dead code — get_orphans() has no external callers;
  _verify_cmdline is unreachable; revisit if get_orphans() is wired up"`
- `_verify_cmdline(pid, session_id)` (line 145): reads `/proc/<pid>/cmdline`
  or spawns `ps` — only called from `is_alive`
- `get_orphans()` (line 162): only caller of `is_alive`; production grep
  confirms zero external callers

All three are flagged in the code itself as unreachable. Keeping them
creates confusion about `SessionManager`'s public API surface.

```python
def is_alive(self, record: SessionRecord) -> bool:       # ← delete
    ...
def _verify_cmdline(self, pid: int, session_id: str) -> bool:  # ← delete
    ...
def get_orphans(self) -> list[SessionRecord]:             # ← delete
    ...
```

### Fix

Delete all three method bodies from `SessionManager`.

### Existing tests to delete

Five tests in `tests/tui/test_session_manager.py` directly exercise the deleted
methods and must be removed alongside the production code (deleting them leaves the
existing suite green):

- `test_session_manager_is_alive_pid_zero` (line 247)
- `test_session_manager_is_alive_dead_pid` (line 257)
- `test_session_manager_verify_cmdline_correct_flag` (line 268)
- `test_session_manager_verify_cmdline_old_flag_rejected` (line 279)
- `test_session_manager_get_orphans` (line 294)

Also remove the corresponding header-comment lines (lines 19–22) from the test
file's module-level docstring/list.

### New tests (3)

- `test_is_alive_absent` — `assert not hasattr(SessionManager, "is_alive")`
- `test_verify_cmdline_absent` — `assert not hasattr(SessionManager, "_verify_cmdline")`
- `test_get_orphans_absent` — `assert not hasattr(SessionManager, "get_orphans")`

---

## SM-3 — `SessionIndex.write()`: atomic temp-file + rename

### Problem

`hermes_cli/tui/session_manager.py:59-69`

```python
def write(self, data: dict) -> None:
    self._path.parent.mkdir(parents=True, exist_ok=True)
    with open(self._path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            f.truncate()           # ← file is empty here
            json.dump(data, f, indent=2)   # ← crash leaves empty sessions.json
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
```

`f.truncate()` empties the file before the new JSON is written. A power loss
or process kill between truncate and `json.dump` completing leaves
`sessions.json` with zero bytes. The next `read()` call catches
`json.JSONDecodeError` and returns an empty index — all session records lost.

The flock must be preserved for concurrent-writer serialization.

### Fix

Add `import tempfile` to the module-level imports (currently absent from
`session_manager.py`). Use `tempfile.mkstemp` in the same directory (ensures
same filesystem for `os.replace` atomicity), write the new JSON there, then
atomically rename over the target path — all while holding the lock on the
original file:

```python
import os
import tempfile

def write(self, data: dict) -> None:
    self._path.parent.mkdir(parents=True, exist_ok=True)
    with open(self._path, "a+") as lock_f:
        fcntl.flock(lock_f, fcntl.LOCK_EX)
        try:
            fd, tmp_path = tempfile.mkstemp(
                dir=self._path.parent, suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(data, f, indent=2)
                os.replace(tmp_path, str(self._path))
            except Exception:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
        finally:
            fcntl.flock(lock_f, fcntl.LOCK_UN)
```

`os.replace` is atomic on POSIX when source and destination are on the same
filesystem. A crash after `os.replace` returns leaves the old file intact
(it was renamed away, not modified). A crash during `json.dump` to the temp
file leaves the original file unchanged — the `os.unlink(tmp_path)` cleanup
removes the partial temp file.

### Behavior table

| Scenario | Before | After |
|----------|--------|-------|
| Normal write | Succeeds | Succeeds |
| Crash during json.dump | sessions.json empty | sessions.json unchanged |
| Crash during os.replace | N/A — no rename step in current code | sessions.json unchanged |
| Concurrent writers | Serialized by flock | Serialized by flock (unchanged) |
| `json.dumps` raises TypeError | sessions.json empty | sessions.json unchanged, tmp cleaned up |

### Tests (6)

- `test_write_produces_valid_json` — write a dict; read back with `json.loads`;
  assert equal
- `test_write_is_atomic_on_serialization_error` — write a known value first;
  then mock `json.dump` to raise `TypeError`; assert `sessions.json` still
  contains the original value after the failed write
- `test_write_cleans_up_tmp_on_exception` — patch `os.replace` to raise;
  assert tmp file does not exist after call
- `test_write_replaces_existing_content` — write value A then value B; read back
  B; assert A is gone
- `test_write_creates_parent_dirs` — point `_path` at a nonexistent deep dir;
  call `write`; assert file exists
- `test_write_concurrent_serialization` — spawn 4 threads each calling `write`
  10 times with a distinct sentinel value (e.g. `{"writer": i}`); assert final
  file is valid JSON AND its content equals exactly one of the 4 sentinel dicts
  (not a corrupted merge)

---

## SM-4 (folded into SM-1)

`_handle` dispatch logging fix is included in SM-1 above (lines 301-306 replacement).

---

## Implementation order

1. **SM-2** first — pure deletion, zero risk, establishes clean baseline
2. **SM-3** — `write()` replacement; self-contained, no callers to update
3. **SM-1** — `_NotifyListener` lock + handle logging; requires thread tests

---

## Test file layout

```python
# tests/tui/test_session_manager_hardening.py

class TestNotifyListenerLock:         # 7 tests  (SM-1)
class TestDeadCodeDeleted:            # 3 tests  (SM-2)
class TestSessionIndexAtomicWrite:    # 6 tests  (SM-3)

# Total: 16 tests
```

Additionally, SM-2 requires **deleting** 5 existing tests from
`tests/tui/test_session_manager.py` (see SM-2 section above). Those deletions
are not counted in the 16 new tests.

Tests use `tempfile.TemporaryDirectory` for all file operations. Thread
tests use `threading.Barrier` for precise synchronization. No Textual app
required — pure unit tests against the data-layer classes.
