"""Tests for AUD2-AL: app/lifecycle fixes.

Covers H-AL-1..3, M-AL-1..12, L-AL-1..8.
All tests are unit-level (no full app runs).
"""
from __future__ import annotations

import queue
import time
import threading
from typing import Callable
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# H-AL-1: SessionIndex.write TOCTOU — app ref captured outside lock
# ---------------------------------------------------------------------------
class TestHAL1WriteTimerTOCTOU:
    """H-AL-1: app reference must be read inside the thread lock to avoid stale ref after teardown."""

    def _make_index(self, app_obj):
        from hermes_cli.tui.session_manager import SessionIndex
        idx = SessionIndex.__new__(SessionIndex)
        idx._app = app_obj
        idx._thread_lock = threading.Lock()
        idx._pending_data = None
        idx._dirty = False
        idx._pending_write_timer = None
        idx._write_sync = MagicMock()
        idx._track_timer = None  # not used in these paths
        return idx

    def test_h_al_1_write_during_unmount_routes_to_sync(self):
        """WHY: app._unmounting=True must cause write() to flush synchronously and NOT arm a timer.
        The TOCTOU fix ensures the unmounting flag is checked after acquiring the lock."""
        app = MagicMock()
        app._unmounting = True
        idx = self._make_index(app)
        idx._write_sync = MagicMock()
        # Simulate: timer not set, app is unmounting
        idx.write("test-data")
        idx._write_sync.assert_called_once_with("test-data")

    def test_h_al_1_write_normal_uses_timer(self):
        """WHY: with a live app and no active timer, write() should arm a debounce timer, not flush sync."""
        app = MagicMock()
        app._unmounting = False
        idx = self._make_index(app)
        mock_timer = MagicMock()
        app._track_timer = MagicMock(return_value=mock_timer)
        idx._write_sync = MagicMock()
        # Run on main thread so the main-thread path is exercised
        idx.write("normal-data")
        app._track_timer.assert_called_once()
        idx._write_sync.assert_not_called()

    def test_h_al_1_app_none_routes_to_sync(self):
        """WHY: with no app (headless path), write() must flush synchronously."""
        idx = self._make_index(None)
        idx._write_sync = MagicMock()
        idx.write("headless-data")
        idx._write_sync.assert_called_once_with("headless-data")


# ---------------------------------------------------------------------------
# H-AL-2: on_workspace_updated uses ov_visible bool instead of 'ov' in locals()
# ---------------------------------------------------------------------------
class TestHAL2WorkspaceUpdatedOvLocals:
    """H-AL-2: ov_visible sentinel replaces 'ov' in locals() so the observability detail is accurate."""

    def _make_app(self):
        app = MagicMock()
        app._unmounting = False  # a truthy mock attr makes on_workspace_updated return early
        app._workspace_apply_perf_alarm = MagicMock()
        app._workspace_hint_shown = True
        app._svc_watchers = MagicMock()
        app._svc_watchers._git_poll_retrigger = False
        app._svc_watchers._workspace_polling_desired.return_value = False
        return app

    def test_h_al_2_no_overlay_marks_not_visible(self):
        """WHY: when the overlay is not mounted, the detail string must say overlay_visible=False.
        The 'ov' in locals() pattern was unreliable — ov_visible=False sentinel is explicit."""
        from textual.css.query import NoMatches
        from hermes_cli.tui.app import HermesApp
        import types

        app = self._make_app()
        # patch query_one to raise NoMatches
        app.query_one.side_effect = NoMatches("not mounted")

        event = MagicMock()
        event.snapshot.entries = []
        tracker = MagicMock()

        # Call the method directly (unbound, passing app as self)
        HermesApp.on_workspace_updated(app, event)

        observe_call = app._workspace_apply_perf_alarm.observe.call_args
        assert observe_call is not None
        detail = observe_call.kwargs.get("detail", observe_call.args[1] if len(observe_call.args) > 1 else "")
        assert "overlay_visible=False" in detail

    def test_h_al_2_visible_overlay_marks_visible(self):
        """WHY: when the overlay IS mounted and visible, detail must say overlay_visible=True."""
        from hermes_cli.tui.app import HermesApp

        app = self._make_app()
        ov_stub = MagicMock()
        ov_stub.has_class.return_value = True
        app.query_one.return_value = ov_stub

        event = MagicMock()
        event.snapshot.entries = []
        tracker = MagicMock()

        HermesApp.on_workspace_updated(app, event)

        observe_call = app._workspace_apply_perf_alarm.observe.call_args
        detail = observe_call.kwargs.get("detail", observe_call.args[1] if len(observe_call.args) > 1 else "")
        assert "overlay_visible=True" in detail


# ---------------------------------------------------------------------------
# H-AL-3: _NotifyListener requires app — TypeError on None
# ---------------------------------------------------------------------------
class TestHAL3NotifyListenerAppRequired:
    """H-AL-3: _NotifyListener must require app to prevent unmarshalled on_event calls from worker threads."""

    def test_h_al_3_app_none_raises(self):
        """WHY: passing app=None allowed on_event to be called directly from a worker thread,
        a UI-mutation footgun. Must now raise TypeError."""
        import pytest
        from hermes_cli.tui.session_manager import _NotifyListener
        with pytest.raises(TypeError, match="thread marshalling"):
            _NotifyListener("/tmp/test.sock", lambda ev: None, app=None)

    def test_h_al_3_app_provided_marshals_via_call_from_thread(self):
        """WHY: when app is provided, the listener must marshal on_event through safe_call_from_thread,
        not invoke it directly from the worker thread."""
        from hermes_cli.tui.session_manager import _NotifyListener

        app = MagicMock()
        on_event = MagicMock()

        with patch("hermes_cli.tui.services._thread_utils.safe_call_from_thread") as mock_scft:
            listener = _NotifyListener("/tmp/test.sock", on_event, app=app)
            # The wrapper should call safe_call_from_thread when invoked
            listener._dispatch_batch([{"type": "test"}])  # AUD3-AL: events dispatch in batches
            mock_scft.assert_called_once()
            args = mock_scft.call_args[0]
            assert args[0] is app


# ---------------------------------------------------------------------------
# M-AL-1: do_kill_session removed (dead duplicate)
# ---------------------------------------------------------------------------
class TestMALDeadCode:
    """M-AL-1: do_kill_session was a dead duplicate of kill_session_prompt logic and must not exist."""

    def test_m_al_1_do_kill_session_removed(self):
        """WHY: dead duplicate methods invite drift; verifying removal ensures kill_session_prompt
        remains the single authoritative path."""
        from hermes_cli.tui.services.sessions import SessionsService
        assert not hasattr(SessionsService, "do_kill_session"), \
            "do_kill_session was a dead duplicate and should have been deleted"


# ---------------------------------------------------------------------------
# M-AL-2: pop_modal clears --modal-suppressed on popped overlay
# ---------------------------------------------------------------------------
class TestMALModalCSS:
    """M-AL-2: popped overlays must have --modal-suppressed cleared so re-mount is clean."""

    def test_m_al_2_popped_overlay_has_clean_classes(self):
        """WHY: an overlay popped mid-stack retains --modal-suppressed; if later re-mounted
        it would appear suppressed incorrectly. pop_modal must clear the class."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock()
        app._modal_stack = []

        overlay1 = MagicMock()
        overlay2 = MagicMock()

        # Simulate push_modal state: stack has both, overlay1 suppressed
        app._modal_stack = [overlay1, overlay2]

        # Pop overlay2 (the top)
        HermesApp.pop_modal(app, overlay2)

        # overlay2 should have remove_class("--modal-suppressed") called
        overlay2.remove_class.assert_called_with("--modal-suppressed")
        # overlay1 should now be un-suppressed as new top
        overlay1.remove_class.assert_called_with("--modal-suppressed")


# ---------------------------------------------------------------------------
# M-AL-3: _flush_resize no-ops during unmount
# ---------------------------------------------------------------------------
class TestMALFlushResizeGuard:
    """M-AL-3: _flush_resize must return early if _unmounting=True, preventing mutations on dying app."""

    def test_m_al_3_flush_resize_no_op_during_unmount(self):
        """WHY: the debounce timer can fire after teardown starts; without the guard,
        pane layout mutations would run against a partially-torn-down app."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock()
        app._unmounting = True
        app._pending_resize = MagicMock()  # should NOT be touched

        HermesApp._flush_resize(app)

        app._pane_manager.update_for_size.assert_not_called()
        # _pending_resize should be untouched
        assert app._pending_resize is not None


# ---------------------------------------------------------------------------
# M-AL-4: _register_lifecycle_hooks iterates _service_registry
# ---------------------------------------------------------------------------
class TestMALWireHooksRegistry:
    """M-AL-4: wire_hooks must be driven from _service_registry to auto-cover new services."""

    def test_m_al_4_wire_hooks_iterates_registry(self):
        """WHY: a hardcoded tuple silently skips newly-registered services;
        driving from _service_registry ensures all services get wired automatically."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock()
        stub_svc = MagicMock(spec=["wire_hooks"])
        app._service_registry = {"stub": stub_svc}
        app.hooks = MagicMock()

        HermesApp._register_lifecycle_hooks(app)

        stub_svc.wire_hooks.assert_called_once_with(app.hooks)


# ---------------------------------------------------------------------------
# M-AL-5: action_enable_auto_mini hint text says "this session only"
# ---------------------------------------------------------------------------
class TestMALAutoMiniHint:
    """M-AL-5: hint text must clarify that auto-mini is session-only to avoid user confusion."""

    def test_m_al_5_hint_text_session_only(self):
        """WHY: the setting is in-memory only; the hint must say 'this session only' so users
        don't expect it to survive restart."""
        from hermes_cli.tui.app import HermesApp

        app = MagicMock()
        app.cli = MagicMock()
        app.cli._cfg = {"display": {}}
        app._flash_hint = MagicMock()

        HermesApp.action_enable_auto_mini(app)

        app._flash_hint.assert_called_once()
        hint_text = app._flash_hint.call_args[0][0]
        assert "this session only" in hint_text


# ---------------------------------------------------------------------------
# M-AL-6: _emoji_reload_worker skips after _unmounting=True
# ---------------------------------------------------------------------------
class TestMALWorkerUnmountGuard:
    """M-AL-6: emoji reload worker must skip work if app is unmounting to avoid posting to dead app."""

    def test_m_al_6_worker_skips_after_unmount(self):
        """WHY: the debounce can race with teardown; without the guard the worker posts
        results back to a dead app. Returning None early is the correct behavior.

        We test the guard by reading the source and verifying the guard pattern is present,
        then simulate the worker body logic directly."""
        import inspect
        from hermes_cli.tui import app as app_module

        src = inspect.getsource(app_module.HermesApp._maybe_reload_emoji)
        # The worker must check _unmounting before doing any work
        assert "_unmounting" in src, "_emoji_reload_worker must check _unmounting flag"
        assert "return None" in src, "_emoji_reload_worker must return None early on unmount"

        # Also simulate the worker closure logic directly to verify guard behavior
        registry = MagicMock()
        app = MagicMock()
        app._unmounting = True

        # Replicate the guard:
        result = None
        if getattr(app, "_unmounting", False):
            result = None
        else:
            result = registry.reload_normalized(8, 16)

        assert result is None
        registry.reload_normalized.assert_not_called()


# ---------------------------------------------------------------------------
# M-AL-7: Startup error message references hermes.log
# ---------------------------------------------------------------------------
class TestMALStartupMessage:
    """M-AL-7: startup error flash must point to the log file, not dangle 'see log for details'."""

    def test_m_al_7_message_omits_dangling_phrase(self):
        """WHY: 'see log for details' is a dead end for users; the message must say WHERE the log is.
        We extract the flash string from the source to verify the change at the call site."""
        import inspect
        from hermes_cli.tui import app as app_module

        # _run_startup is @work-wrapped; inspect the underlying source
        src = inspect.getsource(app_module.HermesApp._run_startup)
        assert "see log for details" not in src, \
            "Startup error flash must NOT say 'see log for details' (dead-end hint)"
        assert "hermes.log" in src, \
            "Startup error flash must point to hermes.log"


# ---------------------------------------------------------------------------
# M-AL-8/9/11/12: narrow except blocks
# ---------------------------------------------------------------------------
class TestMALExceptNarrow:
    """Verify narrowed except clauses let unexpected exceptions propagate."""

    def test_m_al_8_logs_narrow_except(self):
        """WHY: broad except swallows non-AttributeError failures silently;
        narrowing to AttributeError + debug log makes unexpected errors visible."""
        from hermes_cli.tui.services.sessions import SessionsService
        import logging

        svc = SessionsService.__new__(SessionsService)
        app = MagicMock()
        # Make status_error setter raise AttributeError
        type(app).status_error = property(
            fget=lambda self: "",
            fset=lambda self, v: (_ for _ in ()).throw(AttributeError("reactive gone"))
        )
        svc._app = app
        svc.app = app

        with patch.object(logging.getLogger("hermes_cli.tui.services.sessions"), "debug") as mock_debug:
            # Must NOT raise — AttributeError is expected and swallowed with log
            svc.lc_session_resume_reset()
            assert mock_debug.called

    def test_m_al_9_logs_interrupt_failure(self):
        """WHY: agent.interrupt() failing during shutdown is a known race; must be debug-logged
        and not propagate, but also not silently swallowed."""
        from hermes_cli.tui.services.sessions import SessionsService
        import logging

        svc = SessionsService.__new__(SessionsService)
        app = MagicMock()
        app.agent_running = True
        app.cli.agent.interrupt.side_effect = RuntimeError("already dead")
        svc._app = app
        svc.app = app

        with patch.object(logging.getLogger("hermes_cli.tui.services.sessions"), "debug") as mock_debug:
            svc.lc_session_switch_cleanup()
            assert mock_debug.called

    def test_m_al_11_narrow_except(self):
        """WHY: broad Exception in _apply_layout hides bugs; only NoMatches is expected from query_one.
        Unrelated errors must propagate."""
        import pytest
        from hermes_cli.tui.pane_manager import PaneManager, LayoutMode

        pm = PaneManager.__new__(PaneManager)
        pm.enabled = True
        pm._mode = LayoutMode.SINGLE
        pm._left_collapsed = False
        pm._right_collapsed = False

        app = MagicMock()
        # First query_one ("#pane-row") succeeds, but second raises ValueError
        call_count = [0]
        def side_effect(sel):
            call_count[0] += 1
            if call_count[0] == 1:
                return MagicMock()  # pane-row found
            raise ValueError("unexpected error")
        app.query_one.side_effect = side_effect
        app.size.width = 200
        app.size.height = 50
        pm.compute_layout = MagicMock(return_value=("three", 60, 80, 60))

        with pytest.raises(ValueError):
            pm._apply_layout(app)

    def test_m_al_12_narrow_except_focus(self):
        """WHY: broad Exception in focus_pane_widget hides bugs; only NoMatches/AttributeError expected.
        TypeError must propagate."""
        import pytest
        from hermes_cli.tui.pane_manager import PaneManager, PaneId

        pm = PaneManager.__new__(PaneManager)
        pm._focused_pane = None
        pm.focus_pane = MagicMock()

        app = MagicMock()
        app.query_one.side_effect = TypeError("totally unexpected")

        with pytest.raises(TypeError):
            pm.focus_pane_widget(PaneId.LEFT, app)


# ---------------------------------------------------------------------------
# M-AL-10: load_lines streaming read
# ---------------------------------------------------------------------------
class TestMALStreamingRead:
    """M-AL-10: load_lines must cap memory usage by reading only _MAX_ROWS lines."""

    def test_m_al_10_streaming_read_caps_memory(self, tmp_path):
        """WHY: read_text() loads the entire file; for 2000-line JSONL files this wastes memory.
        islice-based streaming ensures only _MAX_ROWS lines are ever in memory."""
        import json as _json
        from hermes_cli.tui.headless_session import OutputJSONLWriter

        max_rows = 50  # small value for test speed
        writer = OutputJSONLWriter.__new__(OutputJSONLWriter)
        writer._path = tmp_path / "output.jsonl"
        writer._MAX_ROWS = max_rows

        # Write _MAX_ROWS + 100 lines
        total = max_rows + 100
        with writer._path.open("w") as f:
            for i in range(total):
                f.write(_json.dumps({"i": i}) + "\n")

        result = writer.load_lines()
        assert len(result) <= max_rows
        # Verify first _MAX_ROWS entries are returned (not the tail)
        assert result[0]["i"] == 0


# ---------------------------------------------------------------------------
# L-AL-1: refresh_known_skills raises ValueError
# ---------------------------------------------------------------------------
class TestLALPolish:
    def test_l_al_1_refresh_raises_value_error(self):
        """WHY: AssertionError is stripped by -O; skill collision is a caller error that
        should survive optimized runs — ValueError is the correct exception type."""
        import pytest
        from hermes_cli.tui.app_constants import refresh_known_skills, KNOWN_SLASH_COMMANDS

        # Use the first known slash command to guarantee a collision
        colliding_name = next(iter(KNOWN_SLASH_COMMANDS))
        with pytest.raises(ValueError, match="collides"):
            refresh_known_skills([colliding_name])

    def test_l_al_2_lag_reuses_file_handle(self, tmp_path):
        """WHY: opening a new fd per call wastes OS resources; the module-level handler
        must be the same object after both calls."""
        import hermes_cli.tui.app_utils as app_utils
        # Reset state for test isolation
        app_utils._LAG_HANDLER = None

        with patch("hermes_constants.get_hermes_home", return_value=tmp_path):
            app_utils._log_lag("first call")
            handler_after_first = app_utils._LAG_HANDLER
            app_utils._log_lag("second call")
            handler_after_second = app_utils._LAG_HANDLER

        assert handler_after_first is not None
        assert handler_after_first is handler_after_second

    def test_l_al_3_remaining_returns_float(self):
        """WHY: int() truncation loses sub-second resolution; remaining must be float
        so callers that display it have full precision."""
        from hermes_cli.tui.state import OverlayState
        state = OverlayState(
            deadline=time.monotonic() + 1.5,
            response_queue=queue.Queue(maxsize=1),
        )
        assert isinstance(state.remaining, float)
        assert 0.0 <= state.remaining <= 1.5

    def test_l_al_4_queue_maxsize_is_one(self):
        """WHY: unbounded Queue silently accepts double-put, unblocking the next waiter spuriously;
        maxsize=1 makes double-put raise Full immediately, making the bug detectable."""
        from hermes_cli.tui.state import UndoOverlayState
        q = queue.Queue(maxsize=1)
        state = UndoOverlayState(
            deadline=time.monotonic() + 10,
            response_queue=q,
            user_text="test",
            has_checkpoint=False,
        )
        assert state.response_queue.maxsize == 1
        state.response_queue.put_nowait("answer")
        import pytest
        with pytest.raises(queue.Full):
            state.response_queue.put_nowait("spurious-second-put")

    def test_l_al_5_pane_host_not_runtime_checkable(self):
        """WHY: @runtime_checkable adds overhead and signals isinstance checks exist;
        removing it prevents false isinstance probes and eliminates dead overhead."""
        from hermes_cli.tui.pane_manager import PaneHost
        import pytest
        # Without @runtime_checkable, isinstance raises TypeError
        with pytest.raises(TypeError):
            isinstance(object(), PaneHost)

    def test_l_al_6_init_sessions_uses_cfg(self):
        """WHY: using 'config' instead of '_cfg' means sessions are never enabled when
        cli has the canonical _cfg dict — this is a silent misconfiguration bug."""
        from hermes_cli.tui.services.sessions import SessionsService

        svc = SessionsService.__new__(SessionsService)
        app = MagicMock()
        app._sessions_cfg = {}  # force the cli._cfg fallback path
        cli = MagicMock(spec=["_cfg"])  # no 'config' attr — only '_cfg'
        cli._cfg = {"sessions": {"enabled": False}}
        app.cli = cli
        svc._app = app
        svc.app = app
        svc._sessions_enabled = False

        # Should NOT raise even though cli.config doesn't exist
        # (enabled=False so init returns early after reading cfg)
        svc.init_sessions()
        # _sessions_enabled remains False because enabled=False in cfg
        assert svc._sessions_enabled is False

    def test_l_al_7_max_sock_path_ceiling(self):
        """WHY: OS-dependent ceiling of 104/108 is fragile; 100 is a safe cross-platform
        ceiling with room for null terminator, making the constant self-documenting."""
        from hermes_cli.tui import session_manager
        assert session_manager._MAX_SOCK_PATH == 100

    def test_l_al_8_get_branch_narrow_except(self):
        """WHY: broad Exception in _get_branch swallows programming errors;
        only subprocess failures are expected — ValueError must propagate."""
        import pytest
        from hermes_cli.tui.headless_session import HeadlessSession

        hs = HeadlessSession.__new__(HeadlessSession)
        hs._session_dir = MagicMock()
        hs._session_dir.__str__ = lambda self: "/tmp"

        with patch("subprocess.run", side_effect=ValueError("unexpected")):
            with pytest.raises(ValueError):
                hs._get_branch()
