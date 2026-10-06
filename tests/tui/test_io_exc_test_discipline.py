"""tests/tui/test_io_exc_test_discipline.py

Spec 19 — IO / exception / test-suite discipline.
Covers: EXC2-1..10, PRF2-1..6, TST-1..4.

Pure-unit tests. No DOM / Textual app required.
"""
from __future__ import annotations

import ast
import concurrent.futures
import logging
import os
import pathlib
import re
import signal
import subprocess
import threading
import types
import unittest
from unittest.mock import MagicMock, patch, call

import pytest

# ---------------------------------------------------------------------------
# EXC2-1 — sub_agent_panel._accessibility_mode uses is_truthy_env
# ---------------------------------------------------------------------------

class TestEXC21AccessibilityMode:
    """EXC2-1: bool(os.environ.get(...)) replaced by is_truthy_env in sub_agent_panel."""

    def test_accessibility_mode_env_false_means_no_accessibility(self):
        """HERMES_NO_UNICODE=false and HERMES_ACCESSIBLE=false → mode is False."""
        from hermes_cli.tui import sub_agent_panel
        with patch.object(sub_agent_panel, "is_truthy_env", return_value=False):
            assert sub_agent_panel._accessibility_mode() is False

    def test_accessibility_mode_hermes_no_unicode_true(self):
        """HERMES_NO_UNICODE=true → mode is True."""
        from hermes_cli.tui import sub_agent_panel

        def _side(var: str) -> bool:
            return var == "HERMES_NO_UNICODE"

        with patch.object(sub_agent_panel, "is_truthy_env", side_effect=_side):
            assert sub_agent_panel._accessibility_mode() is True

    def test_accessibility_mode_hermes_accessible_true(self):
        """HERMES_ACCESSIBLE=true → mode is True."""
        from hermes_cli.tui import sub_agent_panel

        def _side(var: str) -> bool:
            return var == "HERMES_ACCESSIBLE"

        with patch.object(sub_agent_panel, "is_truthy_env", side_effect=_side):
            assert sub_agent_panel._accessibility_mode() is True


# ---------------------------------------------------------------------------
# EXC2-2 — BashService kill escalation
# ---------------------------------------------------------------------------

class TestEXC22BashServiceKill:
    """EXC2-2: kill() escalates SIGINT → SIGTERM → SIGKILL."""

    def _make_service(self):
        from hermes_cli.tui.services.bash_service import BashService
        svc = object.__new__(BashService)
        svc._running = True
        svc._proc = None
        return svc

    def test_kill_sigint_then_sigterm(self):
        """SIGINT fired; wait times out; SIGTERM fired; SIGTERM wait succeeds."""
        svc = self._make_service()
        proc = MagicMock()
        proc.pid = 12345
        svc._proc = proc

        wait_calls = 0

        def _wait(timeout=None):
            nonlocal wait_calls
            wait_calls += 1
            if wait_calls == 1:
                raise subprocess.TimeoutExpired("cmd", timeout)
            # second call (after SIGTERM) succeeds

        proc.wait.side_effect = _wait

        with patch("hermes_cli.tui.services.bash_service.os.getpgid", return_value=42), \
             patch("hermes_cli.tui.services.bash_service.os.killpg") as mock_killpg:
            svc.kill()

        # Two kill calls: SIGINT then SIGTERM
        assert mock_killpg.call_count == 2
        calls_args = [c.args[1] for c in mock_killpg.call_args_list]
        assert calls_args[0] == signal.SIGINT
        assert calls_args[1] == signal.SIGTERM

    def test_kill_escalates_to_sigkill(self):
        """Both wait() calls timeout → SIGKILL is sent (three killpg calls total)."""
        svc = self._make_service()
        proc = MagicMock()
        proc.pid = 12345
        svc._proc = proc
        proc.wait.side_effect = subprocess.TimeoutExpired("cmd", 1.0)

        with patch("hermes_cli.tui.services.bash_service.os.getpgid", return_value=42), \
             patch("hermes_cli.tui.services.bash_service.os.killpg") as mock_killpg:
            svc.kill()

        assert mock_killpg.call_count == 3
        sigs = [c.args[1] for c in mock_killpg.call_args_list]
        assert sigs == [signal.SIGINT, signal.SIGTERM, signal.SIGKILL]

    def test_kill_running_flag_clears_on_permission_error(self):
        """PermissionError during kill → _running set to False and warning logged."""
        svc = self._make_service()
        proc = MagicMock()
        proc.pid = 12345
        svc._proc = proc
        svc._running = True

        with patch("hermes_cli.tui.services.bash_service.os.getpgid", return_value=42), \
             patch("hermes_cli.tui.services.bash_service.os.killpg",
                   side_effect=PermissionError("denied")), \
             patch("hermes_cli.tui.services.bash_service._log") as mock_log:
            svc.kill()

        assert svc._running is False
        mock_log.warning.assert_called_once()
        _, kwargs = mock_log.warning.call_args
        assert kwargs.get("exc_info") is True


# ---------------------------------------------------------------------------
# EXC2-3 — play_effects_blocking timeout
# ---------------------------------------------------------------------------

class TestEXC23PlayEffectsBlockingTimeout:
    """EXC2-3: play_effects_blocking must pass timeout to future.result()."""

    def test_play_effects_blocking_timeout(self):
        """Unresolved future times out; method returns False; future.cancel() called."""
        from hermes_cli.tui.services.io import IOService
        svc = object.__new__(IOService)
        app = MagicMock()
        app._event_loop = object()  # non-None sentinel
        app._suspend_busy = False
        svc.app = app

        future = concurrent.futures.Future()
        # Do NOT set a result — future.result(timeout=0.01) will raise TimeoutError

        with patch("hermes_cli.tui.services.io.asyncio.run_coroutine_threadsafe",
                   return_value=future):
            result = svc.play_effects_blocking("fade", "hello", timeout=0.01)

        assert result is False
        assert future.cancelled()  # future.cancel() was called


# ---------------------------------------------------------------------------
# EXC2-4 — _NotifyListener bind failure logs warning
# ---------------------------------------------------------------------------

class TestEXC24NotifyListenerBindFailure:
    """EXC2-4: OSError on socket bind logs a warning instead of silently passing."""

    def test_notify_listener_bind_failure_logs_warning(self):
        """_NotifyListener._run() logs a warning when socket.bind raises OSError."""
        from hermes_cli.tui.session_manager import _NotifyListener

        listener = object.__new__(_NotifyListener)
        listener._socket_path = "/tmp/test_bind_fail.sock"
        listener._stop_event = threading.Event()
        listener._stop_event.set()  # prevent actual loop
        listener._lock = threading.Lock()
        listener._sock = None
        listener._executor = MagicMock()
        listener._on_event = MagicMock()

        mock_srv = MagicMock()
        mock_srv.bind.side_effect = OSError("address in use")

        with patch("hermes_cli.tui.session_manager.socket.socket", return_value=mock_srv), \
             patch("hermes_cli.tui.session_manager.logger") as mock_logger, \
             patch("hermes_cli.tui.session_manager.Path"):
            listener._run()

        # Warning should be logged for the bind failure
        assert mock_logger.warning.called, (
            "Expected logger.warning to be called on bind failure"
        )
        call_kwargs = mock_logger.warning.call_args[1]
        assert call_kwargs.get("exc_info") is True


# ---------------------------------------------------------------------------
# EXC2-5 — osc52 truncation log shows original pre-slice size
# ---------------------------------------------------------------------------

class TestEXC25Osc52TruncationLog:
    """EXC2-5: truncation warning reports original byte count, not post-slice count."""

    def test_osc52_truncation_log_shows_original_size(self):
        """Log 'before' value must be > _MAX_RAW_BYTES (not equal to it)."""
        from hermes_cli.tui import osc52

        # Reset throttle state
        osc52._last_truncate_warn_at = 0.0

        # Build a string that encodes to > _MAX_RAW_BYTES bytes
        big_text = "A" * (osc52._MAX_RAW_BYTES + 100)

        with patch.object(osc52._log, "warning") as mock_warn, \
             patch("hermes_cli.tui.osc52.os.write"):
            osc52.write(big_text)

        assert mock_warn.called, "Warning should be logged for truncated payload"
        args = mock_warn.call_args[0]
        # args: (fmt, before_bytes, _MAX_RAW_BYTES)
        before_bytes = args[1]
        assert before_bytes > osc52._MAX_RAW_BYTES, (
            f"Before-bytes should exceed _MAX_RAW_BYTES but got {before_bytes}"
        )


# ---------------------------------------------------------------------------
# EXC2-6 — _has_inline_rationale is used in _ast_walk_workers (covered in TestILEX3TagSplit)
# ---------------------------------------------------------------------------

class TestEXC26HasInlineRationale:
    """EXC2-6: _has_inline_rationale is wired into _ast_walk_workers (unit check)."""

    def test_ilw1_rationale_enforced_short_fails(self):
        """# il-w1: x (1 char) is not enough rationale."""
        from tests.tui.test_invariants import _has_inline_rationale
        assert not _has_inline_rationale("# il-w1: x")

    def test_ilw1_rationale_enforced_sufficient_passes(self):
        """# il-w1: ok reason (≥8 chars) passes."""
        from tests.tui.test_invariants import _has_inline_rationale
        assert _has_inline_rationale("# il-w1: ok reason here")


# ---------------------------------------------------------------------------
# EXC2-7 — _tty_unavailable cleared on reset
# ---------------------------------------------------------------------------

class TestEXC27TtyUnavailableReset:
    """EXC2-7: _tty_unavailable flag is cleared in _reset_cell_px_cache()."""

    def test_tty_unavailable_cleared_on_reset(self):
        """Set _tty_unavailable=True; call _reset_cell_px_cache(); assert it's False."""
        import hermes_cli.tui.kitty_graphics as kg
        original = kg._tty_unavailable
        try:
            kg._tty_unavailable = True
            kg._reset_cell_px_cache()
            assert kg._tty_unavailable is False
        finally:
            kg._tty_unavailable = original


# ---------------------------------------------------------------------------
# EXC2-8 — desktop_notify cleanup on every insert
# ---------------------------------------------------------------------------

class TestEXC28DesktopNotifyCleanup:
    """EXC2-8: stale entries removed on every notify() call, not just on overflow."""

    def test_desktop_notify_last_fired_cleanup_each_insert(self):
        """Insert 3 stale entries; call notify() once more; stale entries are gone."""
        from hermes_cli.tui import desktop_notify

        now_base = 1_000_000.0
        stale_time = now_base - desktop_notify._DEDUP_WINDOW_S - 1.0

        # Inject stale entries
        desktop_notify._last_fired.clear()
        desktop_notify._last_fired[("old1", "b1")] = stale_time
        desktop_notify._last_fired[("old2", "b2")] = stale_time
        desktop_notify._last_fired[("old3", "b3")] = stale_time

        caller = MagicMock()
        with patch("hermes_cli.tui.desktop_notify._time.monotonic", return_value=now_base), \
             patch("hermes_cli.tui.desktop_notify._notify_linux"), \
             patch("hermes_cli.tui.desktop_notify._notify_macos"), \
             patch("sys.platform", "linux"):
            desktop_notify.notify("New", "body", caller=caller)

        # All three stale entries should be gone (without needing to exceed _MAX_TRACKED)
        assert ("old1", "b1") not in desktop_notify._last_fired
        assert ("old2", "b2") not in desktop_notify._last_fired
        assert ("old3", "b3") not in desktop_notify._last_fired
        # New entry should be present
        assert ("New", "body") in desktop_notify._last_fired


# ---------------------------------------------------------------------------
# EXC2-9 — io_boundary.py route tags
# ---------------------------------------------------------------------------

class TestEXC29IoBoundaryRouteTags:
    """EXC2-9: io_boundary.py except blocks use il-ex-1-route tags."""

    def test_exc2_9_io_boundary_route_tags(self):
        """AST-parse io_boundary.py; assert both exception handlers use il-ex-1-route."""
        root = pathlib.Path(__file__).parents[2]
        src = (root / "hermes_cli" / "tui" / "io_boundary.py").read_text()
        lines = src.splitlines()

        route_lines = [
            i + 1 for i, line in enumerate(lines)
            if "il-ex-1-route" in line and (
                "on_timeout" in line or "on_error" in line
            )
        ]
        assert len(route_lines) >= 2, (
            f"Expected ≥2 il-ex-1-route tags in io_boundary.py for on_timeout and on_error; "
            f"found at lines: {route_lines}"
        )

        # Also assert no legacy il-ex-1-exempt for the two handler lines
        exempt_on_callback = [
            i + 1 for i, line in enumerate(lines)
            if "il-ex-1-exempt" in line and (
                "on_timeout" in line or "on_error" in line
            )
        ]
        assert exempt_on_callback == [], (
            f"Legacy il-ex-1-exempt on callback-routing handlers: lines {exempt_on_callback}"
        )


# ---------------------------------------------------------------------------
# EXC2-10 — BashService _watchdog_running
# ---------------------------------------------------------------------------

class TestEXC210BashServiceWatchdog:
    """EXC2-10: _watchdog_running clears _running when proc is None after 1.5s."""

    def test_bash_service_watchdog_clears_stuck_running(self):
        """_running=True, _proc=None → watchdog clears _running and logs warning."""
        from hermes_cli.tui.services.bash_service import BashService
        svc = object.__new__(BashService)
        svc._running = True
        svc._proc = None

        with patch("hermes_cli.tui.services.bash_service._log") as mock_log:
            svc._watchdog_running()

        assert svc._running is False
        mock_log.warning.assert_called_once()

    def test_bash_service_watchdog_noop_when_proc_set(self):
        """_watchdog_running is a no-op when _proc is not None."""
        from hermes_cli.tui.services.bash_service import BashService
        svc = object.__new__(BashService)
        svc._running = True
        svc._proc = MagicMock()  # proc is set → normal case

        with patch("hermes_cli.tui.services.bash_service._log") as mock_log:
            svc._watchdog_running()

        assert svc._running is True
        mock_log.warning.assert_not_called()


# ---------------------------------------------------------------------------
# PRF2-1 — KittyRenderer._alloc_id skips active IDs
# ---------------------------------------------------------------------------

class TestPRF21KittyAllocId:
    """PRF2-1: _alloc_id skips IDs already in _active_ids."""

    def test_kitty_alloc_id_skips_active(self):
        """IDs 1 and 2 in _active_ids; _next_id=1 → returned ID is 3."""
        from hermes_cli.tui.kitty_graphics import KittyRenderer
        r = KittyRenderer.__new__(KittyRenderer)
        r._next_id = 1
        r._id_lock = __import__("threading").Lock()
        r._active_ids = {1, 2}
        iid = r._alloc_id()
        assert iid == 3


# ---------------------------------------------------------------------------
# PRF2-2 — SessionIndex debounce defers write
# ---------------------------------------------------------------------------

class TestPRF22SessionIndexDebounce:
    """PRF2-2: SessionIndex.write() defers to set_timer when app is provided."""

    def test_session_index_debounce_defers_write(self, tmp_path):
        """write() twice with an app mock: json.dump not called yet; set_timer called once."""
        from hermes_cli.tui.session_manager import SessionIndex

        app = MagicMock()
        app._unmounting = False  # SVC3-4: a truthy mock attr would force the sync shutdown path

        idx = SessionIndex(tmp_path / "sessions.json", app=app)

        with patch("hermes_cli.tui.session_manager.json.dump") as mock_dump:
            idx.write({"sessions": [], "active_session_id": ""})
            idx.write({"sessions": [], "active_session_id": "x"})

        # json.dump not called yet (deferred)
        mock_dump.assert_not_called()
        # TM-1: one tracked timer (second write skips because timer is pending)
        assert app._track_timer.call_count == 1


# ---------------------------------------------------------------------------
# PRF2-3 — _cached_classify hits on same hash
# ---------------------------------------------------------------------------

class TestPRF23CachedClassify:
    """PRF2-3: _cached_classify uses hash-based cache; second call is a cache hit."""

    def test_cached_classify_hits_on_same_hash(self):
        """Same input → underlying classifier called only once."""
        from hermes_cli.tui.content_classifier import _cached_classify, _classify_cache

        _classify_cache.clear()
        call_count = [0]

        original = __import__("hermes_cli.tui.content_classifier", fromlist=["_classify_uncached"])
        orig_fn = original._classify_uncached

        def _counting(output_raw, tool_name, arg_query):
            call_count[0] += 1
            return orig_fn(output_raw, tool_name, arg_query)

        with patch("hermes_cli.tui.content_classifier._classify_uncached", side_effect=_counting):
            large_text = "x" * 1000
            _cached_classify(large_text, "bash", None)
            _cached_classify(large_text, "bash", None)  # second call → cache hit

        assert call_count[0] == 1, f"Classifier called {call_count[0]} times; expected 1 (cache hit)"


# ---------------------------------------------------------------------------
# PRF2-4 — _get_sine_table warns once for large period
# ---------------------------------------------------------------------------

class TestPRF24SineTableWarn:
    """PRF2-4: _get_sine_table logs a warning for unusually large periods, but only once."""

    def test_get_sine_table_warns_large_period_once(self):
        """Period > _SINE_TABLE_WARN_THRESHOLD → warning logged exactly once (not twice)."""
        import hermes_cli.tui.animation as anim
        anim._warned_sine_periods.discard(500)  # reset state
        anim._get_sine_table_cached.cache_clear()  # shim is uncached; clear the cached core

        with patch.object(anim._log, "warning") as mock_warn:
            anim._get_sine_table(500)
            anim._get_sine_table(500)  # second call — lru_cache hits, but also _warned_sine_periods guards

        # Warning for period=500 should appear exactly once
        warning_calls = [c for c in mock_warn.call_args_list if "500" in str(c)]
        assert len(warning_calls) == 1, (
            f"Expected exactly 1 warning for period 500; got {len(warning_calls)}"
        )


# ---------------------------------------------------------------------------
# PRF2-5 — AnimationClock pop on empty dict does not raise
# ---------------------------------------------------------------------------

class TestPRF25AnimClockPopEmpty:
    """PRF2-5: tick() on AnimationClock with empty _subscriber_failures does not crash."""

    def test_animation_clock_subscriber_failure_pop_empty(self):
        """tick() with no subscribers and no failures is a no-op (no exception)."""
        from hermes_cli.tui.animation import AnimationClock
        clock = AnimationClock()
        assert clock._subscriber_failures == {}
        clock.tick()  # must not raise
        assert clock._subscriber_failures == {}


# ---------------------------------------------------------------------------
# PRF2-6 — lerp_color_rgb produces same result as lerp_color
# ---------------------------------------------------------------------------

class TestPRF26LerpColorRgbSameResult:
    """PRF2-6: lerp_color_rgb produces identical output to lerp_color at same t."""

    def test_lerp_color_rgb_same_result_as_lerp_color(self):
        """lerp_color('#ff0000', '#0000ff', 0.5) == lerp_color_rgb((255,0,0), (0,0,255), 0.5)."""
        from hermes_cli.tui.animation import lerp_color, lerp_color_rgb
        hex_result = lerp_color("#ff0000", "#0000ff", 0.5)
        rgb_result = lerp_color_rgb((255, 0, 0), (0, 0, 255), 0.5)
        assert hex_result == rgb_result, (
            f"lerp_color={hex_result!r} != lerp_color_rgb={rgb_result!r}"
        )


# ---------------------------------------------------------------------------
# TST-1 — mock_factory produces constrained mocks
# ---------------------------------------------------------------------------

class TestTST1MockFactory:
    """TST-1: mock_factory exports constrained MagicMock factories."""

    def test_mock_factory_constrained(self):
        """mock_app() raises AttributeError for a non-existent attribute."""
        from tests.tui._mock_factory import mock_app
        m = mock_app()
        with pytest.raises(AttributeError):
            _ = m.nonexistent_xyz_attribute_does_not_exist_in_hermesapp

    def test_mock_factory_panel_constrained(self):
        """mock_panel() raises AttributeError for a non-existent attribute."""
        from tests.tui._mock_factory import mock_panel
        m = mock_panel()
        with pytest.raises(AttributeError):
            _ = m.nonexistent_xyz_attribute_does_not_exist_in_outputpanel

    def test_mock_factory_input_constrained(self):
        """mock_input() raises AttributeError for a non-existent attribute."""
        from tests.tui._mock_factory import mock_input
        m = mock_input()
        with pytest.raises(AttributeError):
            _ = m.nonexistent_xyz_attribute_does_not_exist_in_hermesinput


# ---------------------------------------------------------------------------
# TST-2 — No deferred skips
# ---------------------------------------------------------------------------

class TestTST2NoDeferredSkips:
    """TST-2: No pytest.skip calls whose reason contains 'defer' or 'deferred'."""

    def test_tst2_no_deferred_skips(self):
        """AST-parse tests/tui/; assert zero pytest.skip calls with 'defer' in reason."""
        tests_root = pathlib.Path(__file__).parent
        offenders = []
        for path in sorted(tests_root.rglob("*.py")):
            try:
                src = path.read_text(encoding="utf-8")
                tree = ast.parse(src)
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if not (isinstance(func, ast.Attribute) and func.attr == "skip"
                        and isinstance(func.value, ast.Name) and func.value.id == "pytest"):
                    continue
                # Check reason arg
                reason_str = ""
                if node.args:
                    a = node.args[0]
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        reason_str = a.value
                for kw in node.keywords:
                    if kw.arg == "reason" and isinstance(kw.value, ast.Constant):
                        reason_str = kw.value.value or ""
                if "defer" in reason_str.lower():
                    rel = path.relative_to(tests_root.parent.parent)
                    offenders.append(f"{rel}:{node.lineno}: {reason_str[:80]}")
        assert offenders == [], (
            "pytest.skip with 'deferred' reason found — replace with pytest.xfail(strict=True):\n  "
            + "\n  ".join(offenders)
        )


# ---------------------------------------------------------------------------
# TST-3 — PIL importorskip absent
# ---------------------------------------------------------------------------

class TestTST3PilImportskipAbsent:
    """TST-3: No pytest.importorskip('PIL') after PIL became a hard dependency."""

    def test_tst3_pil_importskip_absent(self):
        """AST-parse all tests/tui/ files; assert zero pytest.importorskip for PIL/Pillow."""
        tests_root = pathlib.Path(__file__).parent
        offenders = []
        for path in sorted(tests_root.rglob("*.py")):
            try:
                src = path.read_text(encoding="utf-8")
                tree = ast.parse(src)
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if not (isinstance(func, ast.Attribute) and func.attr == "importorskip"
                        and isinstance(func.value, ast.Name) and func.value.id == "pytest"):
                    continue
                # Check first arg is "PIL" or "Pillow"
                if not node.args:
                    continue
                a = node.args[0]
                if not (isinstance(a, ast.Constant) and a.value in ("PIL", "Pillow")):
                    continue
                rel = path.relative_to(tests_root.parent.parent)
                offenders.append(f"{rel}:{node.lineno}")
        assert offenders == [], (
            "pytest.importorskip('PIL') found — Pillow is a hard dep; use direct import:\n  "
            + "\n  ".join(offenders)
        )


# ---------------------------------------------------------------------------
# TST-4 — No live-consumer skips in test_dead_code_sweep.py
# ---------------------------------------------------------------------------

class TestTST4NoLiveConsumerSkips:
    """TST-4: test_dead_code_sweep.py must not use pytest.skip with 'live consumer' in reason."""

    def test_tst4_no_live_consumer_skips(self):
        """AST-parse test_dead_code_sweep.py; assert zero skip('...live consumer...')."""
        dead_code_path = pathlib.Path(__file__).parent / "test_dead_code_sweep.py"
        if not dead_code_path.exists():
            pytest.skip("test_dead_code_sweep.py not found")
        src = dead_code_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        offenders = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Attribute) and func.attr == "skip"
                    and isinstance(func.value, ast.Name) and func.value.id == "pytest"):
                continue
            reason_str = ""
            if node.args:
                a = node.args[0]
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    reason_str = a.value
            if "live consumer" in reason_str.lower():
                offenders.append(f"line {node.lineno}: {reason_str[:80]}")
        assert offenders == [], (
            "pytest.skip with 'live consumer' found in test_dead_code_sweep.py:\n  "
            + "\n  ".join(offenders)
        )
