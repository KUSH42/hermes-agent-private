"""Parallel worktree session manager — data layer, file locking, IPC stubs."""
from __future__ import annotations

import fcntl
import json
import logging
import os
import socket
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

_NOTIFY_BATCH_CAP: int = 100
_NOTIFY_CONN_TIMEOUT_S: float = 2.0  # per-connection read timeout in _NotifyListener._handle


@dataclass
class SessionRecord:
    id: str
    branch: str
    worktree_path: str
    pid: int
    socket_path: str
    agent_running: bool = False
    last_event: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "SessionRecord":
        return cls(
            id=d["id"],
            branch=d.get("branch", ""),
            worktree_path=d.get("worktree_path", ""),
            pid=d.get("pid", 0),
            socket_path=d.get("socket_path", ""),
            agent_running=d.get("agent_running", False),
            last_event=d.get("last_event", ""),
        )


class SessionIndex:
    """Read/write sessions.json with fcntl.flock exclusive locking on writes.

    SVC-M5: also serialises intra-process read-modify-write via ``_thread_lock``.
    fcntl protects across processes; this lock protects against the event loop
    and worker threads racing on add/remove/update within one process.
    """

    def __init__(self, path: Path, app: "object | None" = None) -> None:
        self._path = path
        # SVC4-16: RLock (not Lock) is required because add_session / remove_session
        # / update_active take the lock and call self.write() which re-acquires.
        # Do not "downgrade" to Lock without unrolling those callers first.
        self._thread_lock = threading.RLock()
        # PRF2-2: debounce — stash pending data and flush via timer when app is available
        self._app = app
        self._dirty: bool = False
        self._pending_data: dict | None = None
        self._pending_write_timer: "object | None" = None

    def read(self) -> dict:
        """Opportunistic read — no lock, stale reads acceptable."""
        if not self._path.exists():
            return {"active_session_id": "", "sessions": []}
        try:
            return json.loads(self._path.read_text())
        except (json.JSONDecodeError, OSError):  # il-ex-1-exempt: fallback to empty dict — JSONDecodeError/OSError on opportunistic read; corrupt or missing file, caller gets safe default
            return {"active_session_id": "", "sessions": []}

    def write(self, data: dict) -> None:
        """Locked write — serializes concurrent session processes.

        When an app is available, defers the actual disk write by 0.2s to coalesce
        rapid successive calls (PRF2-2). Falls through to synchronous write when
        app is None (headless path) or app is unmounting (SVC3-4).
        SVC4-6: _pending_write_timer assignment is inside the lock to prevent
        concurrent write() calls from scheduling two timers.
        """
        with self._thread_lock:
            app = self._app          # read under lock — H-AL-1: was captured before lock, risking stale reference after teardown
            self._pending_data = data
            self._dirty = True
            if self._pending_write_timer is not None:
                return
            if app is None or getattr(app, "_unmounting", False):
                # Headless or shutting down — flush synchronously (still inside lock for coherence)
                self._pending_data = None
                self._dirty = False
                self._write_sync(data)
                return
            # CORE-18: _track_timer requires the event-loop thread; use call_from_thread
            # when write() is called from a worker thread (@work(thread=True)).
            if threading.current_thread() is threading.main_thread():
                self._pending_write_timer = app._track_timer(  # type: ignore[union-attr]
                    0.2, self._flush_index, name="session_index.flush"
                )
            else:
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _scft(app, self._schedule_flush)

    def _schedule_flush(self) -> None:
        """CORE-18: schedule the debounce timer — must be called from the event-loop thread."""
        app = self._app
        if app is None or getattr(app, "_unmounting", False):
            return
        with self._thread_lock:
            if self._pending_write_timer is not None:
                return
            self._pending_write_timer = app._track_timer(  # type: ignore[union-attr]
                0.2, self._flush_index, name="session_index.flush"
            )

    def _flush_index(self) -> None:
        """Timer callback: flush pending data under the thread lock (SVC3-4)."""
        with self._thread_lock:
            data = self._pending_data
            self._pending_data = None
            self._dirty = False
            self._pending_write_timer = None
        if data is not None:
            app = self._app
            if app is not None and not getattr(app, "_unmounting", False):
                def _do_write(d=data):
                    try:
                        self._write_sync(d)
                    except Exception:
                        logger.exception("session_manager: _flush_index worker crashed")
                app.run_worker(_do_write, thread=True, group="session-index-flush")
            else:
                self._write_sync(data)

    def teardown(self) -> None:
        """Flush any pending write synchronously and cancel debounce timer (SVC3-4).

        C-3: timer read, null, and pending-data drain are all inside one atomic
        lock scope so a concurrent write() cannot schedule a new timer between
        teardown's read and null.
        """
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
                logger.debug("teardown: timer stop failed", exc_info=True)
        if pending:
            self._write_sync(pending)

    def _write_sync(self, data: dict) -> None:
        """Actual synchronous locked write."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "a+") as lock_f:  # allow-sync-io: flock-locked write on event loop — <0.1ms on local FS; NFS risk accepted; worker migration deferred to separate PR
            fcntl.flock(lock_f, fcntl.LOCK_EX)
            try:
                fd, tmp_path = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
                try:
                    with os.fdopen(fd, "w") as f:
                        json.dump(data, f, indent=2)
                    os.replace(tmp_path, str(self._path))
                except Exception:
                    try:
                        os.unlink(tmp_path)
                    except OSError:  # il-ex-1-exempt: best-effort cleanup of tmp file on failed write; OSError on unlink is non-fatal, original exception re-raised above
                        pass
                    raise
            finally:
                fcntl.flock(lock_f, fcntl.LOCK_UN)

    def _rmw(self, mutate_fn, *, sync: bool = False) -> None:
        """Atomic read-modify-write under both thread lock and fcntl exclusive lock.

        C-2: holds fcntl LOCK_EX across the entire read->mutate->write cycle to
        prevent cross-process last-writer-wins silent drops.

        Uses "a+" mode (create-if-absent) so the same code path handles both
        the first write (file doesn't exist) and subsequent writes (file exists).
        seek(0) rewinds before reading; seek(0)+truncate+dump+flush writes the
        new content atomically while the lock is held.

        This avoids the "r+" + FileNotFoundError fallback pattern which had a
        TOCTOU race: two processes could both hit FileNotFoundError simultaneously
        and each call _write_sync independently causing last-writer-wins data loss.

        sync=True: same inline write.  Kept in the signature for pre-execvp
        callers (C-1) that must bypass the debounce timer.
        sync=False (default): same behaviour -- the debounce timer is bypassed
        because the fcntl path already owns disk serialisation.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._thread_lock:
            with open(self._path, "a+") as f:  # allow-sync-io: flock-locked read-modify-write — fast on local FS but may stall on networked home dirs; "a+" creates file if absent, eliminating TOCTOU on first write; cross-process atomicity requires holding lock across full read+write cycle
                fcntl.flock(f, fcntl.LOCK_EX)
                try:
                    f.seek(0)
                    content = f.read()
                    if content.strip():
                        data = json.loads(content)
                    else:
                        data = {"active_session_id": "", "sessions": []}
                    mutate_fn(data)
                    f.seek(0)
                    f.truncate()
                    json.dump(data, f, indent=2)
                    f.flush()
                finally:
                    fcntl.flock(f, fcntl.LOCK_UN)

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

    def get_sessions(self) -> list[SessionRecord]:
        data = self.read()
        result = []
        for s in data.get("sessions", []):
            try:
                result.append(SessionRecord.from_dict(s))
            except (KeyError, TypeError):  # il-ex-1-exempt: KeyError/TypeError on malformed session dict — corrupt entry skipped, remaining records still returned
                continue
        return result

    def get_active_id(self) -> str:
        return self.read().get("active_session_id", "")


# POSIX sockaddr_un.sun_path: 104 bytes on macOS, 108 on Linux.
# Use 100 as a safe cross-platform ceiling with room for null terminator.
_MAX_SOCK_PATH = 100


class SessionManager:
    """High-level session lifecycle: create, kill, orphan detection, path validation."""

    def __init__(self, session_dir: Path, max_sessions: int = 8, app: "object | None" = None) -> None:
        self._session_dir = Path(session_dir)
        self._max_sessions = max_sessions
        self._index = SessionIndex(self._session_dir / "sessions.json", app=app)

    @property
    def index(self) -> SessionIndex:
        return self._index

    def validate_socket_path(self, session_id: str) -> str:
        """Return socket path or raise ValueError if it exceeds OS limit."""
        path = str(self._session_dir / session_id / "notify.sock")
        if len(path) > _MAX_SOCK_PATH:
            raise ValueError(
                f"Socket path too long ({len(path)} > {_MAX_SOCK_PATH}): {path}"
            )
        return path

    def new_id(self) -> str:
        return uuid.uuid4().hex[:12]

    def create_session_dir(self, session_id: str) -> Path:
        d = self._session_dir / session_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def kill_session(self, record: SessionRecord, *, timeout: float = 2.0) -> None:
        """Send SIGTERM; escalate to SIGKILL after timeout."""
        import signal
        try:
            os.kill(record.pid, signal.SIGTERM)
            deadline = time.monotonic() + timeout
            sleep_t = 0.01
            while time.monotonic() < deadline:
                try:
                    os.kill(record.pid, 0)
                except ProcessLookupError:  # il-ex-1-exempt: expected ProcessLookupError on kill(pid,0) probe; process already exited, poll loop breaks, idempotent teardown
                    break
                time.sleep(sleep_t)
                sleep_t = min(sleep_t * 2, 0.1)
            else:
                try:
                    os.kill(record.pid, signal.SIGKILL)
                except ProcessLookupError:  # il-ex-1-exempt: expected ProcessLookupError on SIGKILL escalation; process exited between SIGTERM and deadline, idempotent
                    pass
        except ProcessLookupError:  # il-ex-1-exempt: expected ProcessLookupError on initial SIGTERM; process already dead, kill skipped, idempotent teardown path
            pass

    def write_state(self, session_dir: Path, record: SessionRecord) -> None:
        state_path = session_dir / "state.json"
        state_path.write_text(json.dumps(record.to_dict(), indent=2))

    def save_layout_blob(self, session_id: str, layout: dict) -> None:
        """Persist layout blob for a session to <session_dir>/<session_id>/layout.json."""
        layout_path = self._session_dir / session_id / "layout.json"
        try:
            layout_path.parent.mkdir(parents=True, exist_ok=True)
            layout_path.write_text(json.dumps(layout, indent=2))
        except OSError:  # il-ex-1-exempt: OSError on layout blob write — read-only FS or session dir missing; layout not persisted, falls back to default on next start
            pass

    def load_layout_blob(self, session_id: str) -> dict:
        """Read and return layout blob for a session; returns {} if absent or corrupt."""
        layout_path = self._session_dir / session_id / "layout.json"
        if not layout_path.exists():
            return {}
        try:
            return json.loads(layout_path.read_text())
        except (json.JSONDecodeError, OSError):  # il-ex-1-exempt: JSONDecodeError/OSError on layout blob read — corrupt file; caller receives empty dict, default layout used
            return {}

    def read_state(self, session_id: str) -> Optional[SessionRecord]:
        state_path = self._session_dir / session_id / "state.json"
        if not state_path.exists():
            return None
        try:
            return SessionRecord.from_dict(json.loads(state_path.read_text()))
        except (json.JSONDecodeError, KeyError, OSError):  # il-ex-1-exempt: JSONDecodeError/KeyError/OSError on state.json parse — corrupt or incomplete write; caller receives None, session treated as orphan
            return None

    def poll_state_until_pid(self, session_id: str, timeout: float = 3.0) -> Optional[SessionRecord]:
        """Poll state.json until PID is set (> 0) or timeout."""
        deadline = time.monotonic() + timeout
        sleep_t = 0.01
        while time.monotonic() < deadline:
            rec = self.read_state(session_id)
            if rec and rec.pid > 0:
                return rec
            time.sleep(sleep_t)
            sleep_t = min(sleep_t * 2, 0.1)
        return None


class _NotifyListener:
    """Daemon thread that listens on a UNIX socket for cross-session notifications.

    THR2-12: ``on_event`` is treated as an event-loop callback and marshalled
    via ``safe_call_from_thread`` — callers do not need to wrap it themselves.
    ``app`` is required; H-AL-3: the legacy ``app=None`` branch (which called
    ``on_event`` directly from the worker thread) has been removed to prevent
    unmarshalled UI mutations.
    """

    def __init__(
        self,
        socket_path: str,
        on_event: Callable[[dict], None],
        app: object,  # THR2-12: required; enables safe_call_from_thread marshalling
    ) -> None:
        if app is None:
            raise TypeError(
                "_NotifyListener requires app; pass app= to enable thread marshalling"
            )
        self._socket_path = socket_path
        from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
        self._dispatch_batch: Callable[[list], None] = (
            lambda evs: _scft(app, lambda: [on_event(e) for e in evs])
        )
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._sock: Optional[socket.socket] = None
        self._lock = threading.Lock()
        # SVC4-11: in-flight handlers must not block process exit for long.
        # Pool workers are joined at exit and cannot be made daemon (setting
        # .daemon on a running thread raises RuntimeError, which broke the
        # pool and dropped every notification). _handle's per-connection read
        # timeout bounds the wait instead.
        self._executor = ThreadPoolExecutor(
            max_workers=4,
            thread_name_prefix="notify-",
        )
        self._app = app  # SVC3-10: stored for bind-failure UI surface in _run()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        try:
            Path(self._socket_path).unlink(missing_ok=True)
        except OSError:  # il-ex-1-exempt: safe to skip OSError on pre-bind unlink; stale socket absent, fresh bind proceeds after this block
            pass
        self._thread = threading.Thread(target=self._run, daemon=True, name="notify-listener")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            if self._sock:
                try:
                    self._sock.close()
                except OSError:  # il-ex-1-exempt: safe to skip OSError on sock.close() in stop(); descriptor already closed, teardown continues idempotent
                    pass
        # SVC5-6: join _run thread before shutting down executor so in-flight
        # _handle callbacks are not interrupted mid-execution.
        if self._thread is not None:
            self._thread.join(timeout=1.0)  # 1s budget: avoids blocking teardown; thread is daemon so OS cleans up on exit
        self._executor.shutdown(wait=True, cancel_futures=True)  # Python 3.9+

    def _run(self) -> None:
        # SVC4-3: bind first; assign _sock BEFORE listen() so stop() can close
        # the socket even if it races with listen().
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            srv.bind(self._socket_path)
        except OSError:  # il-ex-1-swallow: socket bind failed; surfaced via UI hint below
            logger.warning(
                "_NotifyListener: socket bind failed; desktop notifications disabled", exc_info=True
            )
            if self._app is not None:
                from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft
                _scft(self._app, self._app._flash_hint, "notifications disabled", 2.0)
            return
        with self._lock:
            self._sock = srv  # visible to stop() before any blocking call
        try:
            srv.listen(4)
        except OSError:  # il-ex-1-exempt: stop() may have raced and closed the socket
            return
        srv.settimeout(1.0)
        try:
            while not self._stop_event.is_set():
                try:
                    conn, _ = srv.accept()
                except socket.timeout:  # il-ex-1-exempt: expected socket.timeout on accept(); 1 s poll interval, loop continues until stop_event is set
                    continue
                except OSError:  # il-ex-1-exempt: expected OSError on accept() after stop() closes socket; accept loop exits cleanly, idempotent
                    break
                self._executor.submit(self._handle, conn)
        finally:
            with self._lock:
                self._sock = None
            try:
                Path(self._socket_path).unlink(missing_ok=True)
            except OSError:  # il-ex-1-exempt: best-effort cleanup of socket file in finally; missing file is expected after successful stop(), idempotent
                pass

    def _handle(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(_NOTIFY_CONN_TIMEOUT_S)  # a client that never closes cannot pin a worker
            buf = b""
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
            events_batch: list[dict] = []
            for line in buf.split(b"\n"):
                line = line.strip()
                if not line:
                    continue
                try:
                    events_batch.append(json.loads(line))
                except json.JSONDecodeError:  # il-ex-1-exempt: JSONDecodeError on newline-delimited event parse — malformed line skipped; remaining lines still processed
                    pass
            if len(events_batch) > _NOTIFY_BATCH_CAP:
                logger.warning(
                    "_NotifyListener: dropping %d excess events (cap=%d)",
                    len(events_batch) - _NOTIFY_BATCH_CAP, _NOTIFY_BATCH_CAP,
                )
                events_batch = events_batch[:_NOTIFY_BATCH_CAP]
            if events_batch:
                try:
                    self._dispatch_batch(events_batch)
                except Exception:
                    logger.warning(
                        "_NotifyListener._handle: on_event dispatch raised",
                        exc_info=True,
                    )
        except OSError:  # il-ex-1-exempt: expected OSError on conn.recv(); client disconnected mid-read, connection handler exits safely, remaining listeners unaffected
            pass
        finally:
            try:
                conn.close()
            except OSError:  # il-ex-1-exempt: safe to skip OSError on conn.close(); descriptor already closed, finaliser completes idempotent
                pass


def send_notification(socket_path: str, event: dict) -> bool:
    """Send a JSON notification to a notify.sock. Returns True on success."""
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(1.0)
        sock.connect(socket_path)
        sock.sendall((json.dumps(event) + "\n").encode())
        sock.close()
        return True
    except ConnectionRefusedError:  # il-ex-1-exempt: no listener running — expected; fallback to False without log noise
        return False  # no listener — expected; no log noise
    except OSError:
        logger.debug("send_notification: OSError (listener busy or error)", exc_info=True)
        return False
