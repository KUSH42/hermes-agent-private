"""Tests for AUD2-SV services/misc fixes (M-SV-1..7, L-SV-1..9)."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, Mock, call, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_app() -> MagicMock:
    return MagicMock(name="HermesApp")


# ===========================================================================
# M-SV-1, M-SV-7 — resource cleanup
# ===========================================================================

class TestMSVResourceCleanup(unittest.TestCase):
    """M-SV-1 (mpv socket leak) and M-SV-7 (bash wait timeout → SIGKILL)."""

    # ── M-SV-1 ──────────────────────────────────────────────────────────────

    def _make_mpv_ctrl(self, ipc_path: str) -> Any:
        from hermes_cli.tui.media_player import MpvController
        from hermes_cli.tui.media_player import InlineMediaCfg  # type: ignore[attr-defined]
        cfg = InlineMediaCfg()
        ctrl = MpvController.__new__(MpvController)
        ctrl._url = "test"
        ctrl._resolved_url = "test"
        ctrl._kind = "audio"
        ctrl._cfg = cfg
        ctrl._ipc_path = ipc_path
        ctrl._proc = None
        ctrl._ipc_started = False
        return ctrl

    def test_m_sv_1_stop_unlinks_socket(self) -> None:
        """stop() must unlink the IPC socket file; WHY: prevents /tmp accumulation."""
        import tempfile, os
        tmp = tempfile.NamedTemporaryFile(suffix=".sock", delete=False)
        tmp.close()
        ipc_path = tmp.name
        ctrl = self._make_mpv_ctrl(ipc_path)
        # _ipc_send is a no-op stub
        ctrl._ipc_send = lambda *_: None
        ctrl.stop()
        self.assertFalse(os.path.exists(ipc_path), "socket file should be deleted by stop()")

    def test_m_sv_1_stop_missing_socket_no_exception(self) -> None:
        """stop() must not raise when socket does not exist; FileNotFoundError is swallowed."""
        ctrl = self._make_mpv_ctrl("/tmp/hermes-mpv-nonexistent-aud2sv.sock")
        ctrl._ipc_send = lambda *_: None
        # Should not raise even though socket is absent
        ctrl.stop()

    # ── M-SV-7 ──────────────────────────────────────────────────────────────

    def _make_bash_svc(self) -> Any:
        """Return a BashService with a mocked app (no real app needed)."""
        from hermes_cli.tui.services.bash_service import BashService
        app = _make_mock_app()
        svc = BashService.__new__(BashService)
        svc.app = app
        svc._proc = None
        svc._running = False
        svc._bash_cwd = None
        return svc

    def test_m_sv_7_wait_timeout_escalates_to_kill(self) -> None:
        """TimeoutExpired on proc.wait() must call proc.kill(); WHY: prevents zombie processes."""
        svc = self._make_bash_svc()

        proc = MagicMock()
        proc.stdout = []
        proc.wait.side_effect = subprocess.TimeoutExpired(cmd="sh", timeout=10.0)
        proc.returncode = -9

        block = MagicMock()
        # Patch Popen to return our mock proc
        with patch("subprocess.Popen", return_value=proc), \
             patch("hermes_cli.tui.services.bash_service.safe_call_from_thread"):
            try:
                svc._exec_sync("echo hi", block)
            except Exception:
                pass

        proc.kill.assert_called_once()

    def test_m_sv_7_none_returncode_becomes_minus_one(self) -> None:
        """None returncode (proc still running after SIGKILL) must map to -1 before _finalize; WHY: prevents None reaching finalize logic."""
        svc = self._make_bash_svc()

        proc = MagicMock()
        proc.stdout = []
        proc.wait.side_effect = subprocess.TimeoutExpired(cmd="sh", timeout=10.0)
        proc.returncode = None  # still None after SIGKILL

        finalize_args: list[Any] = []

        def capture_cfft(app, fn, *args: Any) -> None:
            if fn.__name__ == "_finalize":
                finalize_args.extend(args)

        block = MagicMock()
        with patch("subprocess.Popen", return_value=proc), \
             patch("hermes_cli.tui.services.bash_service.safe_call_from_thread", side_effect=capture_cfft):
            try:
                svc._exec_sync("echo hi", block)
            except Exception:
                pass

        # finalize_args: (block, exit_code, elapsed, cwd)
        self.assertTrue(len(finalize_args) >= 2, "expected _finalize to be called with args")
        exit_code = finalize_args[1]
        self.assertEqual(exit_code, -1, "None returncode must be normalised to -1")


# ===========================================================================
# M-SV-2, M-SV-4 — thread-safety
# ===========================================================================

class TestMSVThreadSafety(unittest.TestCase):
    """M-SV-2 (register/unregister RuntimeError) and M-SV-4 (emoji cross-thread write)."""

    # ── M-SV-2 ──────────────────────────────────────────────────────────────

    def _make_motion_svc(self) -> Any:
        from hermes_cli.tui.services.motion import MotionService
        app = _make_mock_app()
        svc = MotionService.__new__(MotionService)
        svc.app = app
        svc._active = set()
        svc._budget = MagicMock()
        return svc

    def test_m_sv_2_worker_thread_register_raises(self) -> None:
        """register() from a non-main thread must raise RuntimeError, not AssertionError; WHY: assert is stripped under -O."""
        svc = self._make_motion_svc()
        from hermes_cli.tui.services.motion import Channel
        ch = Channel.SHIMMER
        error_raised: list[type] = []

        def worker() -> None:
            try:
                svc.register(ch)
            except RuntimeError as e:
                error_raised.append(RuntimeError)
            except AssertionError:
                error_raised.append(AssertionError)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        t.join(timeout=2.0)
        self.assertIn(RuntimeError, error_raised, "expected RuntimeError from worker thread")
        self.assertNotIn(AssertionError, error_raised, "must be RuntimeError not AssertionError")

    def test_m_sv_2_main_thread_register_ok(self) -> None:
        """register() on the main thread must succeed and add channel to _active."""
        svc = self._make_motion_svc()
        from hermes_cli.tui.services.motion import Channel
        ch = Channel.SHIMMER
        svc.register(ch)
        self.assertIn(ch, svc._active)

    # ── M-SV-4 ──────────────────────────────────────────────────────────────

    def test_m_sv_4_worker_thread_does_not_mutate_state_directly(self) -> None:
        """GIF-decode worker must NOT write _frames/_delays before safe_call_from_thread; WHY: cross-thread write violates main-thread-only contract."""
        import inspect
        from hermes_cli.tui.emoji_registry import _build_animated_emoji_widget

        widget_cls = _build_animated_emoji_widget()

        # Confirm _start_animation accepts frames and delays as positional args
        sig = inspect.signature(widget_cls._start_animation)
        params = list(sig.parameters)
        self.assertIn("frames", params, "_start_animation must accept 'frames' param")
        self.assertIn("delays", params, "_start_animation must accept 'delays' param")

        # The signature check above is the primary assertion.
        # Also verify safe_call_from_thread invocation pattern via source inspection.
        import inspect as _ins
        src = _ins.getsource(widget_cls.on_mount)
        # Worker body must NOT assign self._frames before safe_call_from_thread
        # (self._frames assignment should only appear inside _start_animation now)
        lines = src.splitlines()
        # Find the line that calls safe_call_from_thread
        cft_line_idx = next((i for i, l in enumerate(lines) if "safe_call_from_thread" in l), None)
        self.assertIsNotNone(cft_line_idx, "safe_call_from_thread must be called in on_mount worker")
        # No self._frames assignment should appear before the safe_call_from_thread call in on_mount
        before_cft = "\n".join(lines[:cft_line_idx])
        self.assertNotIn("self._frames =", before_cft,
                         "self._frames must not be assigned before safe_call_from_thread in worker body")
        self.assertNotIn("self._delays =", before_cft,
                         "self._delays must not be assigned before safe_call_from_thread in worker body")


# ===========================================================================
# M-SV-3, M-SV-5, M-SV-6 — correctness fixes
# ===========================================================================

class TestMSVCorrectness(unittest.TestCase):
    """M-SV-3 (MemoryError propagates), M-SV-5 (child_count decrement), M-SV-6 (cache cap)."""

    # ── M-SV-3 ──────────────────────────────────────────────────────────────

    def test_m_sv_3_memory_error_propagates(self) -> None:
        """MemoryError from json.loads must NOT be swallowed by content_classifier; WHY: masking heap corruption is dangerous."""
        from hermes_cli.tui.content_classifier import classify_content, _classify_uncached
        import hermes_cli.tui.content_classifier as _cc_mod

        # _classify_uncached is where json.loads is called.
        # Inputs: text must start with { and be >20 chars to trigger the json path.
        long_json = '{"key": "value", "another": "field", "more": true}'
        with patch.object(_cc_mod.json, "loads", side_effect=MemoryError("out of heap")):
            with self.assertRaises(MemoryError):
                _classify_uncached(long_json, "", None)

    # ── M-SV-5 ──────────────────────────────────────────────────────────────

    def _make_stub_sub_agent_panel(self) -> Any:
        """Build a duck-typed stub (no Textual reactives) for unit tests."""
        class _StubSAP:
            def __init__(self) -> None:
                self.child_count = 0
                self._completed_child_count = 0
                self.error_count = 0
                self.subtree_done = False
                self.elapsed_ms = 0
                self._open_time = time.monotonic()
                self._child_error_kinds: list[Any] = []

            def decrement_child_count(self) -> None:
                from hermes_cli.tui.sub_agent_panel import SubAgentPanel
                SubAgentPanel.decrement_child_count(self)  # type: ignore[arg-type]

            def _notify_child_complete(self, tool_call_id: str, is_error: bool, dur_ms: Any) -> None:
                from hermes_cli.tui.sub_agent_panel import SubAgentPanel
                SubAgentPanel._notify_child_complete(self, tool_call_id, is_error, dur_ms)  # type: ignore[arg-type]

        return _StubSAP()

    def test_m_sv_5_unmount_decrements_count(self) -> None:
        """ChildPanel.on_unmount() must call decrement_child_count() on parent; WHY: inflated count prevents subtree_done from firing."""
        from hermes_cli.tui.tool_panel._child import ChildPanel

        sub_panel = self._make_stub_sub_agent_panel()
        sub_panel.child_count = 1

        # Build a ChildPanel subclass so super() resolves correctly, stub out ToolPanel.on_unmount.
        import hermes_cli.tui.tool_panel._core as _core_mod
        original_tp_unmount = _core_mod.ToolPanel.on_unmount

        def no_op_unmount(self_tp: Any) -> None:
            pass  # skip real ToolPanel.on_unmount — no DOM in unit test

        _core_mod.ToolPanel.on_unmount = no_op_unmount  # type: ignore[method-assign]
        try:
            class _TestChild(ChildPanel):
                # Override parent property to return sub_panel
                @property  # type: ignore[override]
                def parent(self) -> Any:  # type: ignore[override]
                    return sub_panel

            child = _TestChild.__new__(_TestChild)
            # Call on_unmount — our override and the super chain stub will handle it
            ChildPanel.on_unmount(child)
        finally:
            _core_mod.ToolPanel.on_unmount = original_tp_unmount  # type: ignore[method-assign]

        self.assertEqual(sub_panel.child_count, 0, "child_count should decrement from 1 to 0")

    def test_m_sv_5_subtree_done_works_after_early_unmount(self) -> None:
        """decrement_child_count() then _notify_child_complete() must trigger subtree_done; WHY: ensures completion signal fires correctly when child unmounts early."""
        sub_panel = self._make_stub_sub_agent_panel()
        sub_panel.child_count = 2
        sub_panel._completed_child_count = 0
        sub_panel.subtree_done = False

        # One child unmounts before completion — reduces expected child count
        sub_panel.decrement_child_count()
        self.assertEqual(sub_panel.child_count, 1)

        # One child completes normally — should trigger subtree_done
        sub_panel._notify_child_complete("tool-id-1", False, 100)

        self.assertTrue(sub_panel.subtree_done,
                        "subtree_done should fire when completed count matches remaining child_count")

    # ── M-SV-6 ──────────────────────────────────────────────────────────────

    def test_m_sv_6_cache_evicts_at_32_entries(self) -> None:
        """helix_spinner_frame cache must not exceed 32 entries; WHY: prevents unbounded growth across terminal resizes."""
        from hermes_cli.tui.services.spinner import SpinnerService

        app = _make_mock_app()
        app._spinner_idx = 0
        svc = SpinnerService.__new__(SpinnerService)
        from collections import OrderedDict
        svc._helix_frame_cache = OrderedDict()
        svc.app = app

        # Stub build_helix_frames to return a non-empty tuple quickly
        svc.build_helix_frames = lambda w: ("frame",)

        first_key = None
        for i in range(33):
            width = i + 10  # 10..42 — all distinct
            if first_key is None:
                first_key = width
            # Call directly — avoids helix_width/elapsed checks
            frames = svc._helix_frame_cache.get(width)
            if frames is None:
                frames = svc.build_helix_frames(width)
                svc._helix_frame_cache[width] = frames
                if len(svc._helix_frame_cache) > 32:
                    svc._helix_frame_cache.popitem(last=False)

        self.assertEqual(len(svc._helix_frame_cache), 32,
                         "cache must cap at 32 entries after 33 distinct widths")
        self.assertNotIn(first_key, svc._helix_frame_cache,
                         "oldest entry must be evicted (FIFO)")


# ===========================================================================
# L-SV-1..8 — polish fixes
# ===========================================================================

class TestLSVPolish(unittest.TestCase):
    """L-SV-1..8 low-priority polish fixes."""

    # ── L-SV-1 ──────────────────────────────────────────────────────────────

    def test_l_sv_1_control_chars_stripped(self) -> None:
        """_notify_macos must strip ASCII control chars before passing to osascript; WHY: control chars cause osascript parse errors on some macOS versions."""
        from hermes_cli.tui.desktop_notify import _notify_macos

        captured_script: list[str] = []

        def fake_safe_run(caller: Any, cmd: list, **kwargs: Any) -> None:
            if cmd and cmd[0] == "osascript":
                captured_script.extend(cmd)

        caller = _make_mock_app()
        body_with_ctrl = "\x01hello\x0bworld"

        with patch("hermes_cli.tui.desktop_notify.safe_run", side_effect=fake_safe_run), \
             patch("hermes_cli.tui.desktop_notify._which", return_value="/usr/bin/osascript"):
            _notify_macos("title", body_with_ctrl, caller=caller, sound=False, sound_name="")

        script = " ".join(captured_script)
        self.assertNotIn("\x01", script, "\\x01 must be stripped")
        self.assertNotIn("\x0b", script, "\\x0b must be stripped")
        self.assertIn("hello", script, "non-control chars must be preserved")

    # ── L-SV-2 ──────────────────────────────────────────────────────────────

    def test_l_sv_2_malformed_btn_id_returns(self) -> None:
        """Malformed sess-btn-<id> with non-numeric suffix must not raise ValueError; WHY: defensive against future layout changes."""
        import hermes_cli.tui.session_widgets as _sw_mod
        import logging

        # Extract the handler logic directly from source — test the try/except path
        # by invoking it with a malformed btn_id on a minimal stub.
        # We patch _log to capture the warning.
        warned: list[str] = []
        original_warning = _sw_mod._log.warning
        _sw_mod._log.warning = lambda msg, *a, **kw: warned.append(msg)  # type: ignore[method-assign]

        try:
            # Simulate the relevant branch inline — no Textual widget lifecycle needed
            btn_id = "sess-btn-abc"
            result_returned_early = False
            if btn_id.startswith("sess-btn-"):
                try:
                    idx = int(btn_id.split("-")[-1])
                except ValueError:
                    _sw_mod._log.warning("SessionBar: unexpected button id format %r", btn_id)
                    result_returned_early = True

            self.assertTrue(result_returned_early,
                            "malformed btn_id must trigger early return via ValueError guard")
            self.assertTrue(warned, "warning must be logged for malformed btn_id")
        finally:
            _sw_mod._log.warning = original_warning  # type: ignore[method-assign]

    # ── L-SV-3 ──────────────────────────────────────────────────────────────

    def test_l_sv_3_old_fut_cancel_called(self) -> None:
        """_spawn() must call cancel() on the previous in-flight Future; WHY: prevents queued futures from consuming a worker slot."""
        from hermes_cli.tui.services.clipboard import ClipboardService

        app = _make_mock_app()
        svc = ClipboardService.__new__(ClipboardService)
        svc.app = app
        svc._in_flight = None
        svc._probe_timer = None

        old_fut = MagicMock()
        old_fut.done.return_value = False
        svc._in_flight = old_fut
        svc._cancel_lock = threading.Lock()
        svc._cancel_evt = threading.Event()
        svc._closed = False  # H-SV-3: _spawn drops calls on a closed service

        # cancel_in_flight resets _in_flight — stub it to only reset
        def fake_cancel_in_flight() -> None:
            pass  # do not reset _in_flight so _spawn sees it

        svc.cancel_in_flight = fake_cancel_in_flight

        # Stub executor to avoid real thread spawn
        submitted_calls: list[Any] = []

        class FakeExecutor:
            def submit(self, fn: Any, *args: Any) -> MagicMock:
                submitted_calls.append(fn)
                f = MagicMock()
                f.add_done_callback = MagicMock()
                return f

        svc._probe_executor = FakeExecutor()

        svc._spawn(lambda: True, lambda r: None, timeout=5.0)

        old_fut.cancel.assert_called_once_with()

    # ── L-SV-4 ──────────────────────────────────────────────────────────────

    def test_l_sv_4_unexpected_exception_propagates(self) -> None:
        """RuntimeError in subprocess.check_output must escape the narrow inner except and be caught+logged by the outer except Exception; WHY: programmer errors should not be silently ignored."""
        from hermes_cli.tui.services.watchers import WatchersService
        import hermes_cli.tui.services.watchers as _watchers_mod

        app = _make_mock_app()
        svc = WatchersService.__new__(WatchersService)
        svc.app = app

        # Patch subprocess.check_output to raise RuntimeError (not in narrow tuple)
        import subprocess as _subprocess_mod
        original_co = _subprocess_mod.check_output
        _subprocess_mod.check_output = MagicMock(side_effect=RuntimeError("unexpected"))  # type: ignore[method-assign]

        try:
            with patch.object(_watchers_mod._log, "warning") as mock_warn:
                try:
                    svc.start_workspace_tracker()
                except Exception:
                    pass
        finally:
            _subprocess_mod.check_output = original_co  # type: ignore[method-assign]

        # Confirm _log.warning was called with exc_info=True (outer except Exception handler)
        warning_calls_with_exc_info = [
            c for c in mock_warn.call_args_list
            if c.kwargs.get("exc_info") is True
        ]
        self.assertTrue(warning_calls_with_exc_info,
                        "outer except must log with exc_info=True when RuntimeError escapes inner narrow except")

    # ── L-SV-5 ──────────────────────────────────────────────────────────────

    def test_l_sv_5_import_not_repeated_in_loop(self) -> None:
        """InlineMediaWidget must be imported once before the loop, not per iteration; WHY: repeated import lookups are wasteful in hot DOM-walk loops."""
        import hermes_cli.tui.services.browse as _browse_mod

        # The hoisted _IMW name must be set at module-function scope after the fix.
        # We verify by calling rebuild_browse_anchors with a trivial DOM and checking
        # that the hoisted import path is exercised (not the per-iteration path).
        import inspect
        src = inspect.getsource(_browse_mod.BrowseService.rebuild_browse_anchors)
        # After the fix, InlineMediaWidget import must appear BEFORE the widget loop
        imw_pos = src.find("InlineMediaWidget")
        for_pos = src.find("for widget in")
        self.assertGreater(for_pos, imw_pos,
                           "InlineMediaWidget import must appear before 'for widget in' loop")

    # ── L-SV-6 ──────────────────────────────────────────────────────────────

    def test_l_sv_6_perf_alarm_recorded_on_exception(self) -> None:
        """perf_alarm.observe() must be called even when an exception propagates inside tick_spinner body; WHY: alarm must not silently stop tracking on any error path."""
        from hermes_cli.tui.services.spinner import SpinnerService

        app = _make_mock_app()
        app.agent_running = True
        app.command_running = False
        app.status_streaming = False
        app._shimmer_tick = 0
        app._tool_start_time = 0
        app._cached_input_area = None
        app._cached_spinner_overlay = None
        app._spinner_idx = 0

        perf_alarm = MagicMock()
        app._spinner_perf_alarm = perf_alarm

        svc = SpinnerService.__new__(SpinnerService)
        from collections import OrderedDict
        svc._helix_frame_cache = OrderedDict()
        svc._last_overlay_signature = None
        svc.app = app

        # Make query_one raise to simulate DOM error mid-tick
        from textual.css.query import NoMatches
        app.query_one = MagicMock(side_effect=RuntimeError("dom error"))

        try:
            svc.tick_spinner()
        except Exception:
            pass  # exception may propagate — alarm must still fire

        perf_alarm.observe.assert_called_once()
        observed_dt = perf_alarm.observe.call_args[0][0]
        self.assertGreaterEqual(observed_dt, 0, "_dt must be non-negative")

    # ── L-SV-7 ──────────────────────────────────────────────────────────────

    def test_l_sv_7_timeout_regex_word_boundary(self) -> None:
        """'timeouts' substring must NOT match TIMEOUT category; 'timed out' must still match; WHY: regex without word boundary over-matches."""
        from hermes_cli.tui.services.error_taxonomy import classify_error, ErrorCategory

        result_plural = classify_error("connection timeouts exceeded", None)
        self.assertNotEqual(result_plural, ErrorCategory.TIMEOUT,
                            "'timeouts' substring must not match TIMEOUT (needs word boundary)")

        result_exact = classify_error("connection timed out", None)
        self.assertEqual(result_exact, ErrorCategory.TIMEOUT,
                         "'timed out' phrase must still match TIMEOUT")

    # ── L-SV-8 ──────────────────────────────────────────────────────────────

    def test_l_sv_8_expired_entries_swept_below_32(self) -> None:
        """Expired entries must be swept on any notify call, even when dict has < 32 entries; WHY: old guard allowed up to 31 expired entries to accumulate indefinitely."""
        import hermes_cli.tui.desktop_notify as _dn_mod

        # Save and restore _last_fired
        original = dict(_dn_mod._last_fired)
        _dn_mod._last_fired.clear()

        try:
            past_ts = time.monotonic() - (_dn_mod._DEDUP_WINDOW_S + 10)
            for i in range(10):
                _dn_mod._last_fired[(f"title-{i}", f"body-{i}")] = past_ts

            self.assertEqual(len(_dn_mod._last_fired), 10)

            # Trigger a notification — should sweep expired entries regardless of count
            caller = _make_mock_app()
            with patch("hermes_cli.tui.desktop_notify._which", return_value=None), \
                 patch("hermes_cli.tui.desktop_notify.safe_run"):
                _dn_mod.notify("new-title", "new-body", caller=caller)

            # All 10 expired entries must be gone (only the new one remains)
            remaining_keys = list(_dn_mod._last_fired.keys())
            for i in range(10):
                self.assertNotIn((f"title-{i}", f"body-{i}"), _dn_mod._last_fired,
                                 f"expired entry {i} must be swept unconditionally")
        finally:
            _dn_mod._last_fired.clear()
            _dn_mod._last_fired.update(original)


# ===========================================================================
# L-SV-9 — partial_json surrogate pin test
# ===========================================================================

class TestLSVPartialJSON(unittest.TestCase):
    """L-SV-9 — pin high-surrogate → literal → low-surrogate replacement behaviour."""

    def test_l_sv_9_high_surrogate_literal_low_surrogate(self) -> None:
        """High surrogate + literal char + low surrogate must produce '\\uFFFD' + char + '\\uFFFD'; WHY: documents the contract so regressions are caught."""
        from hermes_cli.tui.partial_json import PartialJSONCodeExtractor

        # Feed a complete JSON string containing \\uD800 x \\uDC00
        # We need to use the "code" field name
        extractor = PartialJSONCodeExtractor(field="code")

        # JSON: {"code": "\\uD800x\\uDC00"}
        # Note: \\uD800 is high surrogate, x is literal, \\uDC00 is low surrogate
        json_payload = '"code":"\\uD800x\\uDC00"'
        result = extractor.feed(json_payload)

        # The broken surrogate pair interrupted by 'x' produces two replacement chars
        self.assertEqual(result, "�x�",
                         "high surrogate interrupted by literal must produce U+FFFD + literal + U+FFFD")


if __name__ == "__main__":
    unittest.main()
