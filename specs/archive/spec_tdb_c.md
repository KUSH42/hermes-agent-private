# Spec TDB-C: Session Persistence Correctness
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-CA-5, H-CA-6, H-CA-7

---

## Problem

Three related defects in `SessionIndex` and `switch_to_session` that cause silent data loss:

1. **H-CA-7** — The most user-visible: `switch_to_session` calls `index.update_active(session_id)` which queues a 0.2 s debounced write, then immediately calls `app.exit()` which triggers `os.execvp`. The process is replaced before the debounce timer fires. **The active session ID is never written to disk.** On next launch, the session list shows the wrong active session.

2. **H-CA-5** — `SessionIndex` read-modify-write is not cross-process atomic. `add_session`/`remove_session`/`update_active` each call `self.read()` (unlocked) then `self.write()` (locked via `fcntl` exclusive). Two worktree processes can interleave their reads before either write, and each will overwrite the other's changes (last-writer-wins silently drops edits).

3. **H-CA-6** — `teardown()` reads and nulls `_pending_write_timer` outside the lock. A concurrent `write()` (from a worker thread) can create a new timer between teardown's read and null. Two timers briefly co-exist; the second fires after teardown.

---

## Success Criteria

- After `switch_to_session`, the new `active_session_id` is persisted in `sessions.json` before `execvp` replaces the process.
- Two worktree processes running concurrent `add_session`/`remove_session` do not silently lose each other's edits.
- `teardown()` atomically stops and nulls the pending write timer under the lock.
- Targeted tests green; no regression in `test_tool_call_state_machine.py` or `test_invariants.py`.

---

## Issues Catalogue

### C-1 (HIGH) — active_session_id never persisted on switch
**File:** `hermes_cli/tui/services/sessions.py:217`  
**Problem:** `index.update_active(session_id)` queues a 0.2 s debounced write. The call sequence is:
```
update_active()  →  debounce timer scheduled (0.2s)
app.exit()       →  on_unmount  →  execvp  [process replaced]
                        ↑ debounce timer never fires
```
`_unmounting` is only set in `on_unmount`, which runs too late to prevent execvp.  
**Fix:** Replace the `index.update_active(session_id)` call in `switch_to_session` with a direct
call to `_rmw` (added by C-2) that also flushes synchronously:
```python
# services/sessions.py  switch_to_session  (lines 216-219, replaces update_active call)
try:
    if self.app._session_mgr:
        idx = self.app._session_mgr.index
        def _set_active(data: dict) -> None:
            data["active_session_id"] = session_id
        idx._rmw(_set_active, sync=True)   # sync=True → skip debounce, write inline
except (RuntimeError, AttributeError, OSError):
    _log.debug("switch_to_session: index update_active failed", exc_info=True)
```
This requires C-2 to be implemented first (adds `_rmw` with `sync` support). See Implementation
Order. The full `_rmw` signature is defined in C-2.

**Test:** `test_switch_to_session_persists_active_id` — call `switch_to_session` (mock
`os.execvp`), read `sessions.json` after, assert `active_session_id` equals the target ID.

### C-2 (HIGH) — Cross-process RMW race in SessionIndex
**File:** `hermes_cli/tui/session_manager.py:166` (`add_session`), `175` (`remove_session`), `181` (`update_active`)  
**Problem:** `add_session`, `remove_session`, `update_active` each do:
```python
with self._thread_lock:
    data = self.read()   # no fcntl lock held yet
    ...mutate data...
    self.write(data)     # exclusive fcntl + write
```
`read()` is unlocked at the OS level. Two separate worktree processes can both call `read()`,
get the same stale snapshot, mutate it independently, and both call `write()`. The second write
silently overwrites the first — one session edit is lost.  
**Fix:** Add `_rmw` to `SessionIndex` with the full signature below (note: C-1 also uses the
`sync` flag, but the method is introduced here in C-2). The `sync` parameter must be present from
the start so C-1 can call `_rmw(_set_active, sync=True)` without a second edit.

Full `_rmw` signature (place in `SessionIndex`, before `add_session`):
```python
def _rmw(self, mutate_fn: Callable[[dict], None], *, sync: bool = False) -> None:
    """Atomic read-modify-write under both thread lock and fcntl exclusive lock.

    sync=True: write via _write_sync immediately (skip debounce). Use only on
    pre-execvp paths where the process will be replaced before the timer fires.
    """
    with self._thread_lock:
        try:
            with open(self._path, "r+") as f:
                fcntl.flock(f, fcntl.LOCK_EX)
                try:
                    data = json.load(f)
                    mutate_fn(data)
                    if sync:
                        f.seek(0)
                        f.truncate()
                        json.dump(data, f, indent=2)
                    else:
                        self.write(data)
                finally:
                    fcntl.flock(f, fcntl.LOCK_UN)
        except FileNotFoundError:
            # File does not exist yet — fall back to create-new path (same as write())
            data = {"active_session_id": "", "sessions": []}
            mutate_fn(data)
            if sync:
                self._write_sync(data)
            else:
                self.write(data)
```
Note: `FileNotFoundError` is caught around the `open` call so the fcntl path is bypassed
cleanly for the very first write. The `path_exists` pre-check is intentionally avoided to
eliminate a TOCTOU window.

Update `add_session`, `remove_session`, and `update_active` to delegate to `_rmw`:
```python
def add_session(self, record: SessionRecord) -> None:
    def _mut(data: dict) -> None:
        sessions = data.get("sessions", [])
        sessions = [s for s in sessions if s.get("id") != record.id]
        sessions.append(record.to_dict())
        data["sessions"] = sessions
    self._rmw(_mut)

def remove_session(self, session_id: str) -> None:
    def _mut(data: dict) -> None:
        data["sessions"] = [s for s in data.get("sessions", []) if s.get("id") != session_id]
    self._rmw(_mut)

def update_active(self, session_id: str) -> None:
    def _mut(data: dict) -> None:
        data["active_session_id"] = session_id
    self._rmw(_mut)
```
The `with self._thread_lock:` wrappers that previously wrapped these methods are removed; `_rmw`
owns the lock internally.

**Deletion instructions:** Remove the explicit `with self._thread_lock:` block from each of
`add_session`, `remove_session`, and `update_active` — the three standalone lock acquisitions at
lines 167, 176, and 182 are no longer needed (lock is inside `_rmw`).

**Cross-process test note:** The RMW race is between _processes_, not threads. To reproduce it
in a test, two independent `SessionIndex` instances (each with their own `_thread_lock`) must
operate on the same file path concurrently. Use `multiprocessing` or spawn two in-process
`SessionIndex` instances (bypassing the shared lock) to exercise the fcntl window.

**Test:** `test_session_index_concurrent_rmw` — create two `SessionIndex` instances pointing to
the same `sessions.json` file; spawn two threads (one per instance) each calling `add_session`
50 times with unique IDs; assert final session count equals 100 (no silent drops). Two separate
instances share no `_thread_lock`, so this exercises the true cross-process race via fcntl.

### C-3 (HIGH) — teardown() timer read/null outside lock
**File:** `hermes_cli/tui/session_manager.py:130-144`  
**Problem:** `teardown()` (lines 130–144) reads and nulls `_pending_write_timer` before
acquiring `_thread_lock`:
```python
def teardown(self):
    timer = self._pending_write_timer  # read outside lock  ← line 132
    self._pending_write_timer = None   # null outside lock  ← line 133
    if timer is not None:
        ...
    with self._thread_lock:            # lock acquired too late
        data = self._pending_data
        ...
```
A concurrent call to `write()` (from a worker thread) can schedule a new timer between lines 132
and 133. Both timers survive teardown; the second fires after the process is nominally shut down.

**Fix:** Move the timer read, null, and pending-data drain into one atomic lock scope. Handle
`_pending_data is None` (its declared type is `dict | None`):
```python
def teardown(self) -> None:
    with self._thread_lock:
        timer = self._pending_write_timer
        self._pending_write_timer = None
        pending = self._pending_data.copy() if self._pending_data is not None else {}
        self._pending_data = None
        self._dirty = False
    if timer is not None:
        try:
            timer.stop()
        except Exception:
            logger.debug("teardown: timer stop failed", exc_info=True)  # module logger, not _log
    if pending:
        self._write_sync(pending)
```
**Test:** `test_session_index_teardown_race` — call `write()` and `teardown()` concurrently from
two threads 100 times on the same `SessionIndex`; assert that after all rounds the file on disk
is valid JSON and no unhandled exception is raised (validates the lock covers the full timer
lifecycle).

---

## Implementation Order

1. **C-2** — add `_rmw` to `SessionIndex`; update `add_session`, `remove_session`, `update_active` to use it. C-1's canonical fix calls `_rmw(sync=True)`, so C-2 must land first.
2. **C-3** — move timer read/null/flush into the lock. No dependencies.
3. **C-1** — replace `update_active` call in `switch_to_session` with `_rmw(_set_active, sync=True)`. Depends on C-2.

---

## Tests Required

| Test | File | Key assertion |
|---|---|---|
| `test_switch_to_session_persists_active_id` | `tests/tui/test_session_service.py` | `active_session_id` in json after mock execvp |
| `test_session_index_concurrent_rmw` | `tests/tui/test_session_manager.py` | 100 concurrent adds → 100 entries, no loss |
| `test_session_index_teardown_race` | `tests/tui/test_session_manager.py` | concurrent write+teardown → file is valid JSON, no unhandled exception |
