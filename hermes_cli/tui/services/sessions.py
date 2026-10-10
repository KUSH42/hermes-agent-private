"""Parallel sessions orchestration service extracted from _app_sessions.py."""
from __future__ import annotations

import functools
import logging
import time as _time   # M-AS-6: wall-clock measurement around sync _rmw
from typing import TYPE_CHECKING, Any

from textual.css.query import NoMatches

from .base import AppService
from ._thread_utils import safe_call_from_thread

if TYPE_CHECKING:
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.services.lifecycle_hooks import AgentLifecycleHooks

# VOC-1: match app.py level constants (WARN=20, ERROR=30)
_FLASH_ERROR: int = 30

_log = logging.getLogger(__name__)


def _thread_worker(fn):
    """Run a service method in a thread worker via ``app.run_worker``.

    Textual's ``@work`` asserts ``self`` is a DOMNode; SessionsService is a
    plain object, so every call raised AssertionError (Enter in the session
    overlay did nothing).
    """
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        return self.app.run_worker(
            functools.partial(fn, self, *args, **kwargs),
            thread=True, name=fn.__name__, group=fn.__name__,
        )
    return wrapper


class SessionsService(AppService):
    """Parallel sessions orchestration."""

    def __init__(self, app: "HermesApp") -> None:
        super().__init__(app)
        # All session state lives on app for backward compat; service holds no extra state.
        self._last_index_mtime_ns: int = 0
        self._sessions_enabled_cached: bool | None = None  # L-SV-6: cached at init_sessions

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @property
    def _sessions_enabled(self) -> bool:
        """True when sessions.enabled is set in CLI config."""
        if self.app._sessions_enabled_override is not None:
            return self.app._sessions_enabled_override
        if self._sessions_enabled_cached is None:
            try:
                from hermes_cli.config import CLI_CONFIG
                self._sessions_enabled_cached = bool(CLI_CONFIG.get("sessions", {}).get("enabled", False))
            except Exception:  # il-ex-1-exempt: missing config is non-critical; default False
                self._sessions_enabled_cached = False
        return self._sessions_enabled_cached

    @_sessions_enabled.setter
    def _sessions_enabled(self, value: bool) -> None:
        self.app._sessions_enabled_override = value

    def handle_session_resume(self, session_id: str, session_title: str, turn_count: int) -> None:
        """Clear OutputPanel and show resumed-session banner. Event-loop only."""
        from ..app import _SessionResumedBanner
        from ..widgets.output_panel import OutputPanel
        app = self.app
        if app._svc_transcript.enabled:
            if not app._output_panel.query(_SessionResumedBanner):
                app._output_panel.mount(_SessionResumedBanner(session_title or session_id[-8:],turn_count),
                                         before=app._output_panel._live_anchor())
            app.session_label = session_title or session_id[-8:]
            app.hooks.fire('on_session_resume',session_id=session_id,turn_count=turn_count)
            return
        try:
            panel = app.query_one(OutputPanel)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            return
        # Keep the permanent suffix (scroll badge, #live-line, #thinking): printed
        # output (recap, status lines) and later turns need them.
        from hermes_cli.tui.widgets import LiveLineWidget, OutputPanelScrollBadge, ThinkingWidget
        keep = (OutputPanelScrollBadge, LiveLineWidget, ThinkingWidget)
        for child in list(panel.children):
            if not isinstance(child, keep):
                child.remove()
        banner = _SessionResumedBanner(session_title or session_id[-8:], turn_count)
        panel.mount(banner, before=panel._live_anchor())
        app.session_label = session_title or session_id[-8:]
        app._auto_title_done = False
        # D3: reset browse anchor state so old indices do not point to removed widgets
        app._svc_browse.reset_for_session_resume()
        app._browse_total = 0
        try:
            from hermes_cli.tui.input.widget import HermesInput
            app.query_one(HermesInput).focus()
        except (NoMatches, ImportError):  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        # RX4: let services reset per-session state on resume
        app.hooks.fire("on_session_resume", session_id=session_id, turn_count=turn_count)

    def show_session_recap(self, text):
        """Mount generated recap as session chrome outside captured entries."""
        app = self.app
        from textual.widgets import Static
        for previous in app._output_panel.query('#session-recap'):
            previous.remove()
        app._output_panel.mount(Static(text,id='session-recap'),before=app._output_panel._live_anchor())

    def init_sessions(self) -> None:
        """Initialize parallel session infrastructure (event-loop only)."""
        from hermes_cli.tui.session_manager import SessionManager, _NotifyListener
        from hermes_cli.tui.session_widgets import SessionBar
        cfg = getattr(self.app, "_sessions_cfg", {})
        if not cfg:
            cli_cfg = getattr(getattr(self.app, "cli", None), "_cfg", None) or {}  # L-AL-6: use _cfg, consistent with rest of codebase
            cfg = cli_cfg.get("sessions", {}) if isinstance(cli_cfg, dict) else {}
        if not cfg.get("enabled", False):
            return
        self._sessions_enabled = True
        import os as _os
        session_dir = _os.path.expanduser(cfg.get("session_dir", "/tmp/hermes-sessions"))
        from pathlib import Path as _Path
        self.app._session_mgr = SessionManager(
            _Path(session_dir),
            max_sessions=int(cfg.get("max_sessions", 8)),
            app=self.app,
        )
        self.app._session_records_cache = self.app._session_mgr.index.get_sessions()
        self.app._session_active_id = self.app._session_mgr.index.get_active_id()
        self.app.session_count = len(self.app._session_records_cache)  # S1-D
        self._update_session_label()
        self.app._svc_watchers.sync_compact_visibility()
        try:
            bar = self.app.query_one(SessionBar)
            bar.add_class("--sessions-enabled")
            bar.update_sessions(
                self.app._session_records_cache,
                self.app._session_active_id,
                self.app._session_mgr._max_sessions,
            )
        except NoMatches:  # il-ex-1-exempt: SessionBar not yet mounted during startup; bar update deferred via call_after_refresh instead
            # M-AS-11: bar not mounted yet — schedule refresh after next compose cycle
            self.app.call_after_refresh(self._update_session_bar_safe)
        if self.app._own_session_id:
            # SVC3-18: validate socket path before attempting to bind
            try:
                self.app._session_mgr.validate_socket_path(self.app._own_session_id)
            except ValueError as e:  # il-ex-1-swallow: bad path; logged + user notified, listener skipped
                _log.warning(
                    "init_sessions: socket path validation failed: %s; skipping listener", e
                )
                self.app._flash_hint("notifications disabled (path too long)", 3.0)
            else:
                try:
                    sock_path = str(
                        _Path(session_dir) / self.app._own_session_id / "notify.sock"
                    )
                    # THR2-12: pass app= so _NotifyListener marshals via safe_call_from_thread
                    self.app._notify_listener = _NotifyListener(
                        sock_path, self.handle_session_event, app=self.app
                    )
                    self.app._notify_listener.start()
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                    pass
        self.app._sessions_poll_timer = self.app.set_interval(2.0, self.poll_session_index)  # il-timer-exempt: handle stored in _sessions_poll_timer  # il-timer-2-exempt: set_interval for recurring poll — managed by caller via _sessions_poll_timer
        self.app._app_timers.append(self.app._sessions_poll_timer)  # ensure swept by _app_timers

    def teardown(self) -> None:
        """Stop notify listener on app exit. Called by AppService teardown loop."""
        # L-AL-4 (AUD4): stop poll timer first so poll callbacks don't fire
        # against a torn-down listener/session manager.
        poll_timer = getattr(self.app, "_sessions_poll_timer", None)
        if poll_timer is not None:
            try:
                poll_timer.stop()
            except Exception:  # il-ex-1-exempt: best-effort teardown; timer may already be stopped
                _log.debug(
                    "SessionsService.teardown: poll timer stop failed", exc_info=True
                )
            self.app._sessions_poll_timer = None
        # SVC5-4: flush pending debounced SessionIndex writes before shutdown
        try:
            if self.app._session_mgr is not None:
                idx = getattr(self.app._session_mgr, "index", None)
                if idx is not None and hasattr(idx, "teardown"):
                    idx.teardown()
        except Exception:  # il-ex-1-exempt: best-effort teardown
            _log.debug("SessionsService.teardown: index.teardown failed", exc_info=True)
        if self.app._notify_listener is not None:
            try:
                self.app._notify_listener.stop()
            except Exception:  # il-ex-1-exempt: best-effort teardown, intentional_fire_and_forget
                pass
            self.app._notify_listener = None

    def get_session_records(self) -> list:
        """Return cached session records. Event-loop safe."""
        return list(self.app._session_records_cache)

    def get_active_session_id(self) -> str:
        """Return active session ID. Event-loop safe."""
        return self.app._session_active_id

    def refresh_session_bar(self) -> None:
        """Rebuild SessionBar from current cache. Event-loop only."""
        from hermes_cli.tui.session_widgets import SessionBar
        if not self._sessions_enabled:
            return
        self._update_session_label()
        try:
            bar = self.app.query_one(SessionBar)
            max_s = self.app._session_mgr._max_sessions if self.app._session_mgr else 8
            bar.update_sessions(
                self.app._session_records_cache,
                self.app._session_active_id,
                max_s,
            )
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def _update_session_label(self) -> None:
        """Show "[active/total]" in the StatusBar when more than one session exists.

        BD-2 hides SessionBar, so this label is the only on-screen session
        indicator. Event-loop only.
        """
        records = self.app._session_records_cache
        session_count = len(records)
        if session_count > 1:
            active_idx = next(
                (i + 1 for i, r in enumerate(records) if getattr(r, "id", None) == self.app._session_active_id),
                1,
            )
            self.app.session_label = f"[{active_idx}/{session_count}]"
        else:
            self.app.session_label = ""

    def _update_session_bar_safe(self) -> None:
        """M-AS-11: deferred session bar update — swallows NoMatches if bar still absent."""
        from hermes_cli.tui.session_widgets import SessionBar
        if not self._sessions_enabled or not self.app._session_mgr:
            return
        try:
            bar = self.app.query_one(SessionBar)
            bar.add_class("--sessions-enabled")
            bar.update_sessions(
                self.app._session_records_cache,
                self.app._session_active_id,
                self.app._session_mgr._max_sessions,
            )
        except NoMatches:  # il-ex-1-exempt: bar still absent after compose; next poll tick will update
            pass

    def poll_session_index(self) -> None:
        """Event-loop: re-read sessions.json only when mtime changes."""
        if not self.app._session_mgr:
            return
        try:
            idx_path = self.app._session_mgr.index._path
            st = idx_path.stat()
        except (AttributeError, FileNotFoundError, OSError):  # il-ex-1-exempt: index path unavailable — stat guard is an optimization, not a contract
            return
        if st.st_mtime_ns == self._last_index_mtime_ns:
            return
        self._last_index_mtime_ns = st.st_mtime_ns
        try:
            records = self.app._session_mgr.index.get_sessions()
            active_id = self.app._session_mgr.index.get_active_id()
            if records != self.app._session_records_cache or active_id != self.app._session_active_id:
                self.app._session_records_cache = records
                self.app._session_active_id = active_id
                self.app.session_count = len(records)  # S1-D
                self.refresh_session_bar()
                self.app._svc_watchers.sync_compact_visibility()
        except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
            pass

    def refresh_session_records_from_index(self) -> None:
        """Re-read sessions.json and update bar. Event-loop only."""
        self.poll_session_index()

    def open_new_session_overlay(self) -> None:
        """Show NewSession interrupt overlay. Event-loop only."""
        from hermes_cli.tui.overlays import InterruptOverlay
        from hermes_cli.tui.overlays._adapters import make_new_session_payload
        if not self._sessions_enabled:
            return
        self.app._svc_context.dismiss_all_info_overlays()
        try:
            ov = self.app.query_one(InterruptOverlay)
            ov.present(make_new_session_payload(), replace=True)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    def flash_sessions_max(self) -> None:
        """Flash HintBar with max sessions message. Event-loop only."""
        self.app.feedback.flash("hint-bar", "Max sessions reached", duration=2.0)

    def new_worktree_session(self) -> None:
        """Ctrl+W N — open new session overlay."""
        if not self._sessions_enabled:
            return
        if len(self.app._session_records_cache) >= (
            self.app._session_mgr._max_sessions if self.app._session_mgr else 8
        ):
            self.flash_sessions_max()
            return
        self.open_new_session_overlay()

    def switch_to_session_by_index(self, n: int) -> None:
        """Switch to session by 0-based index in session bar. Event-loop only."""
        if not self._sessions_enabled or not self.app._session_records_cache:
            return
        if 0 <= n < len(self.app._session_records_cache):
            rec = self.app._session_records_cache[n]
            target_id = getattr(rec, "id", None)
            if target_id and target_id != self.app._session_active_id:
                self.switch_to_session(target_id)

    def switch_to_session(self, session_id: str) -> None:
        """Switch to a background session via os.execvp. Event-loop only."""
        import sys as _sys
        if session_id == self.app._session_active_id or not self._sessions_enabled:
            return
        try:
            if self.app._session_mgr:
                idx = self.app._session_mgr.index
                def _set_active(data: dict) -> None:
                    data["active_session_id"] = session_id
                # M-AS-6: surface event-loop stalls from the sync flock'd RMW
                # (typically <1ms locally but can stall seconds on NFS).
                _t0 = _time.monotonic()
                idx._rmw(_set_active, sync=True)   # sync=True -> skip debounce, write inline
                _dt_ms = (_time.monotonic() - _t0) * 1000
                if _dt_ms > 10:
                    _log.warning(
                        "switch_to_session: _rmw took %.1fms (event loop blocked)",
                        _dt_ms,
                    )
        except (RuntimeError, AttributeError, OSError) as exc:
            import traceback as _tb_mod
            _log.error("switch_to_session: failed to update active_session_id", exc_info=True)
            self.app._flash_hint(
                "Session switch failed — index write error. See log.",
                3.0,
                level=_FLASH_ERROR,
                traceback=_tb_mod.format_exc(),  # WIRE-12: surface traceback in ErrorDetailModal
            )
            return  # do NOT proceed to exit() or on_session_switch
        if self.app._notify_listener:
            try:
                self.app._notify_listener.stop()
            except (RuntimeError, AttributeError, OSError):  # il-ex-1-exempt: best-effort pre-execvp listener teardown; failure logged so daemon thread death is traceable
                _log.debug("switch_to_session: notify_listener.stop failed", exc_info=True)
        if self.app._sessions_poll_timer:
            try:
                self.app._sessions_poll_timer.stop()
            except (RuntimeError, AttributeError, OSError):  # il-ex-1-exempt: best-effort pre-execvp timer teardown; failure logged
                _log.debug("switch_to_session: sessions_poll_timer.stop failed", exc_info=True)

        import os as _os
        _argv0 = _os.path.abspath(_sys.argv[0])
        _log.debug("switch_to_session: exec will use argv0=%r", _argv0)
        # RX4: fire session_switch hooks so callers can release blocking queues
        # before execvp replaces the process.
        self.app.hooks.fire("on_session_switch", target_id=session_id)
        # Store exec callback on app; on_unmount fires it after Textual cleans up.
                # M-AL-3 (AUD4): drain pending index writes synchronously before execvp.
        # _flush_index's worker thread is terminated by execvp; an in-flight
        # write leaves sessions.json corrupt. teardown() is idempotent and
        # already calls _write_sync inline on the calling thread.
        try:
            if self.app._session_mgr is not None:
                idx2 = getattr(self.app._session_mgr, "index", None)
                if idx2 is not None and hasattr(idx2, "teardown"):
                    idx2.teardown()
        except (OSError, RuntimeError):
            _log.warning(
                "switch_to_session: index drain failed; proceeding with execvp",
                exc_info=True,
            )
        self.app._pending_exec = lambda: _os.execvp(
            _argv0, [_argv0, "--worktree-session-id", session_id]
        )
        self.app.exit()

    def _on_session_notify_event(self, event: dict) -> None:
        """Called from _NotifyListener daemon thread — must use call_from_thread."""
        safe_call_from_thread(self.app, self.handle_session_event, event)

    def handle_session_event(self, event: dict) -> None:
        """Event-loop: route IPC notification to _SessionNotification widget."""
        from hermes_cli.tui.session_widgets import _SessionNotification
        try:
            notif = self.app.query_one(_SessionNotification)
            notif.push(event)
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass
        self.refresh_session_records_from_index()

    @_thread_worker
    def create_new_session(self, branch: str, base: str, overlay: object) -> None:
        """Worker: git worktree add + spawn headless process + register in index."""
        try:
            import subprocess as _sp
            import sys as _sys
            if not self.app._session_mgr:
                safe_call_from_thread(
                    self.app, getattr(overlay, "_set_error", lambda m: None), "Sessions not initialized."
                )
                return
            new_id = self.app._session_mgr.new_id()
            try:
                self.app._session_mgr.validate_socket_path(new_id)
            except ValueError as exc:  # il-ex-1-exempt: optional parse; fallback behaviour is correct
                safe_call_from_thread(
                    self.app, getattr(overlay, "_set_error", lambda m: None), str(exc)
                )
                return
            worktree_path = self.app._session_mgr.create_session_dir(new_id)
            base_ref = "HEAD" if base == "current" else "main"
            try:
                _sp.run(
                    ["git", "worktree", "add", str(worktree_path), "-b", branch, base_ref],
                    capture_output=True, text=True, check=True,
                )
            except _sp.CalledProcessError as exc:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                err = (exc.stderr or "").strip() or "git worktree add failed"
                safe_call_from_thread(
                    self.app, getattr(overlay, "_set_error", lambda m: None), err
                )
                return
            try:
                proc = _sp.Popen(
                    [_sys.argv[0], "--headless", "--worktree-session-id", new_id],
                    cwd=str(worktree_path),
                    start_new_session=True,
                )
            except OSError as exc:  # il-ex-1-exempt: file may not exist; safe to skip
                safe_call_from_thread(
                    self.app, getattr(overlay, "_set_error", lambda m: None), f"Spawn failed: {exc}"
                )
                return
            # M-AS-1: terminate proc if anything after Popen raises before the
            # existing `rec is None` cleanup path. The inner block already
            # handles the rec-None case; this wrapper covers poll/index/callback
            # raises that would otherwise leak a headless subprocess.
            try:
                rec = self.app._session_mgr.poll_state_until_pid(new_id, timeout=3.0)
                if rec is None:
                    # SVC4-12: kill the orphan headless spawn before cleaning up worktree
                    try:
                        proc.terminate()
                        try:
                            proc.wait(timeout=2.0)
                        except _sp.TimeoutExpired:  # il-ex-1-swallow: escalate to SIGKILL
                            proc.kill()
                    except OSError:  # il-ex-1-exempt: process may have died on its own; kill is best-effort
                        pass
                    safe_call_from_thread(
                        self.app, getattr(overlay, "_set_error", lambda m: None), "Session failed to start."
                    )
                    try:
                        _sp.run(
                            ["git", "worktree", "remove", "--force", str(worktree_path)],
                            capture_output=True, timeout=5,
                        )
                    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                        pass
                    return
                safe_call_from_thread(
                    self.app, self._index_add_session_on_loop, rec
                )
                safe_call_from_thread(self.app, self.on_session_created, new_id, overlay)
            except Exception as orig:
                # M-AS-1: terminate proc on unhandled exception (poll raises,
                # _index_add_session_on_loop raises, on_session_created raises)
                # before re-raising to the outer worker handler.
                try:
                    proc.terminate()
                except OSError:  # il-ex-1-exempt: best-effort terminate; proc may already be dead
                    pass
                except Exception:  # il-ex-1-exempt: M-SV-6 — log non-OSError terminate failure but do not mask the original worker error
                    _log.warning("create_new_session: proc.terminate raised non-OSError", exc_info=True)
                raise orig
        except Exception:
            _log.exception("create_new_session worker crashed")

    def on_session_created(self, new_id: str, overlay: object) -> None:
        """Event-loop: dismiss overlay and refresh session bar after create."""
        dismiss = getattr(overlay, "action_dismiss", None)
        if dismiss:
            dismiss()
        self.refresh_session_records_from_index()

    def _index_add_session_on_loop(self, rec: object) -> None:
        """Event-loop: add session to index so reactive watcher dispatch is on the loop."""
        try:
            if self.app._session_mgr:
                self.app._session_mgr.index.add_session(rec)
        except Exception:
            _log.warning("session state may have diverged: index.add_session failed", exc_info=True)

    def _index_remove_session_on_loop(self, session_id: str) -> None:
        """Event-loop: remove session from index so reactive watcher dispatch is on the loop."""
        try:
            if self.app._session_mgr:
                self.app._session_mgr.index.remove_session(session_id)
        except Exception:
            _log.warning("session state may have diverged: index.remove_session failed", exc_info=True)

    @_thread_worker
    def kill_session_prompt(self, session_id: str) -> None:
        """Worker: find record and kill the session process."""
        try:
            records = self.app._session_mgr.index.get_sessions() if self.app._session_mgr else []
            rec = next((r for r in records if getattr(r, "id", None) == session_id), None)
            if rec is None:
                safe_call_from_thread(
                    self.app, self.app._flash_hint, "Session not found.", 2.0
                )
                return
            try:
                if self.app._session_mgr:
                    self.app._session_mgr.kill_session(rec)
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass
            safe_call_from_thread(self.app, self._index_remove_session_on_loop, session_id)
            safe_call_from_thread(self.app, self.refresh_session_records_from_index)
        except Exception:
            _log.exception("kill_session_prompt worker crashed")

    @_thread_worker
    def open_merge_overlay(self, session_id: str) -> None:
        """Worker: fetch diff stat then show MergeConfirmOverlay."""
        try:
            import subprocess as _sp
            records = self.app._session_mgr.index.get_sessions() if self.app._session_mgr else []
            rec = next((r for r in records if getattr(r, "id", None) == session_id), None)
            if rec is None:
                return
            branch = getattr(rec, "branch", "")
            try:
                result = _sp.run(
                    ["git", "diff", "HEAD..." + branch, "--stat"],
                    capture_output=True, text=True, timeout=10,
                )
                diff_stat = result.stdout.strip() or "(no diff)"
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                diff_stat = "(error fetching diff)"
            safe_call_from_thread(self.app, self.show_merge_overlay, session_id, diff_stat)
        except Exception:
            _log.exception("open_merge_overlay worker crashed")

    def show_merge_overlay(self, session_id: str, diff_stat: str) -> None:
        """Event-loop: open MergeConfirm interrupt overlay for the given session."""
        from hermes_cli.tui.overlays import InterruptOverlay
        from hermes_cli.tui.overlays._adapters import make_merge_confirm_payload
        try:
            overlay = self.app.query_one(InterruptOverlay)
            overlay.present(
                make_merge_confirm_payload(session_id, diff_stat), replace=True
            )
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    @_thread_worker
    def run_merge(
        self,
        session_id: str,
        strategy: str,
        close_on_success: bool,
        overlay: object,
    ) -> None:
        """Worker: run git merge/squash/rebase for the session branch."""
        try:
            import subprocess as _sp
            records = self.app._session_mgr.index.get_sessions() if self.app._session_mgr else []
            rec = next((r for r in records if getattr(r, "id", None) == session_id), None)
            if rec is None:
                safe_call_from_thread(
                    self.app, getattr(overlay, "_set_error", lambda m: None), "Session not found."
                )
                return
            branch = getattr(rec, "branch", "")
            if strategy == "squash":
                cmd = ["git", "merge", "--squash", branch]
            elif strategy == "rebase":
                cmd = ["git", "rebase", branch]
            else:
                cmd = ["git", "merge", branch]
            try:
                result = _sp.run(cmd, capture_output=True, text=True, timeout=60)
                if result.returncode != 0:
                    err = (result.stderr or result.stdout or "merge failed").strip()
                    safe_call_from_thread(
                        self.app, getattr(overlay, "_set_error", lambda m: None), err
                    )
                    return
            except Exception as exc:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                safe_call_from_thread(
                    self.app, getattr(overlay, "_set_error", lambda m: None), str(exc)
                )
                return
            if close_on_success:
                try:
                    if self.app._session_mgr:
                        self.app._session_mgr.kill_session(rec)
                        _sp.run(
                            ["git", "worktree", "remove", "--force", getattr(rec, "worktree_path", "")],
                            capture_output=True, timeout=10,
                        )
                        self.app._session_mgr.index.remove_session(session_id)
                except Exception:
                    _log.warning("session state may have diverged: run_merge cleanup failed", exc_info=True)
            safe_call_from_thread(self.app, self.refresh_session_records_from_index)
            safe_call_from_thread(self.app, getattr(overlay, "action_dismiss", lambda: None))
        except Exception:
            _log.exception("run_merge worker crashed")

    @_thread_worker
    def reopen_orphan_session(self, session_id: str) -> None:
        """Worker: spawn new headless process in an orphan worktree."""
        try:
            import subprocess as _sp
            import sys as _sys
            records = self.app._session_mgr.index.get_sessions() if self.app._session_mgr else []
            rec = next((r for r in records if getattr(r, "id", None) == session_id), None)
            if rec is None:
                return
            worktree_path = getattr(rec, "worktree_path", "")
            try:
                proc = _sp.Popen(
                    [_sys.argv[0], "--headless", "--worktree-session-id", session_id],
                    cwd=worktree_path,
                    start_new_session=True,
                )
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
                return
            new_rec = self.app._session_mgr.poll_state_until_pid(session_id, timeout=3.0) if self.app._session_mgr else None
            if new_rec is None:
                # SVC4-12: kill the orphan headless spawn on failure
                try:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except _sp.TimeoutExpired:  # il-ex-1-swallow: escalate to SIGKILL
                        proc.kill()
                except OSError:  # il-ex-1-exempt: process may have died on its own; kill is best-effort
                    pass
            if new_rec:
                try:
                    self.app._session_mgr.index.add_session(new_rec)
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                    pass
            safe_call_from_thread(self.app, self.refresh_session_records_from_index)
        except Exception:
            _log.exception("reopen_orphan_session worker crashed")

    @_thread_worker
    def delete_orphan_session(self, session_id: str) -> None:
        """Worker: remove worktree dir and session index entry."""
        try:
            import subprocess as _sp
            records = self.app._session_mgr.index.get_sessions() if self.app._session_mgr else []
            rec = next((r for r in records if getattr(r, "id", None) == session_id), None)
            worktree_path = getattr(rec, "worktree_path", "") if rec else ""
            if worktree_path:
                try:
                    _sp.run(
                        ["git", "worktree", "remove", "--force", worktree_path],
                        capture_output=True, timeout=10,
                    )
                except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                    pass
            try:
                if self.app._session_mgr:
                    self.app._session_mgr.index.remove_session(session_id)
            except Exception:
                _log.warning("session state may have diverged: index.remove_session failed", exc_info=True)
            safe_call_from_thread(self.app, self.refresh_session_records_from_index)
        except Exception:
            _log.exception("delete_orphan_session worker crashed")

    @_thread_worker
    def resume_session(self, session_id: str) -> None:
        """Resume a session by ID (runs in worker thread)."""
        # il-w1: cli bind precedes try; outer crash logged + toasted — see below
        cli = self.app.cli
        try:
            if hasattr(cli, "_handle_resume_command"):
                # _handle_resume_command notifies the TUI itself (clear panel,
                # banner, recap). A second handle_session_resume here would wipe
                # the recap and also fire when the resume failed.
                cli._handle_resume_command(f"/resume {session_id}")
        except Exception:
            _log.exception("resume_session worker crashed")
            safe_call_from_thread(
                self.app, self.app.action_show_toast, "Resume failed — see logs", "error"
            )

    def open_sessions(self) -> None:
        """Open the session browser overlay."""
        from hermes_cli.tui.overlays import SessionOverlay
        self.app._svc_context.dismiss_all_info_overlays()
        try:
            self.app.query_one(SessionOverlay).open_sessions()
        except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
            pass

    # --- lifecycle hooks ---

    def wire_hooks(self, hooks: "AgentLifecycleHooks") -> None:
        """A-6: register this service's lifecycle hooks with the shared hooks registry."""
        hooks.register("on_session_switch", self.lc_session_switch_cleanup, owner=self.app, priority=100, name="session_switch_cleanup")
        hooks.register("on_session_resume", self.lc_session_resume_reset, owner=self.app, priority=100, name="session_resume_reset")

    def lc_session_switch_cleanup(self, target_id: str = "", **_: object) -> None:
        """Release blocking queues before execvp so agent threads don't hang."""
        # SVC3-7: clear complexity memo on session switch to avoid cross-worktree contamination
        from hermes_cli.tui.workspace_tracker import clear_complexity_memo
        clear_complexity_memo()
        app = self.app
        for attr, sentinel in (
            ("approval_state", None),
            ("clarify_state", None),
            ("sudo_state", ""),
            ("secret_state", ""),
            ("undo_state", None),
        ):
            state = getattr(app, attr, None)
            if state is not None:
                q = getattr(state, "response_queue", None)
                if q is not None:
                    try:
                        q.put_nowait(sentinel)
                    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                        pass
        if getattr(app, "agent_running", False):
            try:
                if hasattr(app.cli, "agent") and app.cli.agent:
                    import threading as _threading
                    done = _threading.Event()
                    def _do_interrupt() -> None:
                        try:
                            app.cli.agent.interrupt()
                        except Exception:  # il-ex-1-exempt: non-critical; agent.interrupt() may fail during shutdown — safe to skip
                            _log.debug("lc_session_switch_cleanup: agent.interrupt() failed", exc_info=True)
                        finally:
                            done.set()
                    _t = _threading.Thread(target=_do_interrupt, daemon=True)
                    _t.start()
                    if not done.wait(timeout=0.5):
                        _log.warning("lc_session_switch_cleanup: agent.interrupt() timed out; proceeding")
            except Exception:  # il-ex-1-exempt: non-critical; agent.interrupt() may fail during shutdown — safe to skip
                _log.debug("lc_session_switch_cleanup: agent.interrupt() failed", exc_info=True)

    def lc_session_resume_reset(self, session_id: str = "", turn_count: int = 0, **_: object) -> None:
        """Reset per-session ephemeral state on session load."""
        app = self.app
        _timer = getattr(app, "_status_error_timer", None)
        if _timer is not None:
            try:
                _timer.stop()
            except AttributeError:  # il-ex-1-exempt: timer.stop() absent on some timer types; best-effort
                _log.debug("lc_session_resume_reset: timer.stop() failed", exc_info=True)
            app._status_error_timer = None
        try:
            app.status_error = ""
        except AttributeError:  # il-ex-1-exempt: status_error reactive absent during teardown; best-effort
            _log.debug("lc_session_resume_reset: status_error reset failed", exc_info=True)
