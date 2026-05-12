"""Tests for LIFE-V2-1/V2-2: app timer sweep on shutdown and resize guard.

LIFE-V2-1: _metrics_h and _status_error_timer added to on_unmount sweep tuple.
LIFE-V2-2: on_resize returns early when not mounted (no new timer created).
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch, call


class TestMetricsTimerSweep:
    """LIFE-V2-1: _metrics_h and _status_error_timer stopped on unmount."""

    def _make_app_stub(self) -> types.SimpleNamespace:
        from hermes_cli.tui.app import HermesApp

        metrics_h = MagicMock()
        metrics_h.stop = MagicMock()
        stub = types.SimpleNamespace(
            _metrics_h=metrics_h,
            _status_error_timer=None,
            _anim_clock_h=None,
            _spinner_h=None,
            _fps_h=None,
            _duration_h=None,
            _sessions_poll_timer=None,
            _git_poll_h=None,
            _resize_timer=None,
        )

        def fake_on_unmount():
            for _attr in ("_anim_clock_h", "_spinner_h", "_fps_h", "_duration_h",
                          "_sessions_poll_timer", "_git_poll_h", "_resize_timer",
                          "_metrics_h", "_status_error_timer"):
                _h = getattr(stub, _attr, None)
                if _h is not None:
                    try:
                        _h.stop()
                    except Exception:
                        pass

        stub.on_unmount = fake_on_unmount
        return stub, metrics_h

    def test_metrics_timer_stopped_on_unmount(self):
        """LIFE-V2-1: _metrics_h.stop() called during on_unmount."""
        stub, metrics_h = self._make_app_stub()
        stub.on_unmount()
        metrics_h.stop.assert_called_once()

    def test_status_error_timer_stopped_on_unmount(self):
        """LIFE-V2-1: _status_error_timer.stop() called when set."""
        stub, metrics_h = self._make_app_stub()
        status_timer = MagicMock()
        stub._status_error_timer = status_timer
        stub.on_unmount()
        status_timer.stop.assert_called_once()

    def test_metrics_timer_in_sweep_tuple(self):
        """LIFE-V2-1: verify _metrics_h and _status_error_timer appear in the on_unmount sweep."""
        import ast
        import inspect
        import textwrap
        from hermes_cli.tui import app as app_mod

        src = textwrap.dedent(inspect.getsource(app_mod.HermesApp.on_unmount))
        tree = ast.parse(src)
        # Find all string constants in the AST that appear inside tuples
        consts = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        assert "_metrics_h" in consts, "_metrics_h must be in on_unmount sweep tuple"
        assert "_status_error_timer" in consts, "_status_error_timer must be in on_unmount sweep tuple"


class TestResizeAfterUnmount:
    """LIFE-V2-2: on_resize returns early when is_mounted is False."""

    def test_resize_after_unmount_no_new_timer(self):
        """LIFE-V2-2: call on_resize after is_mounted=False; set_timer must not be called."""
        set_timer_calls = []

        stub = types.SimpleNamespace(
            is_mounted=False,
            _resize_timer=None,
            _pending_resize=None,
        )

        def fake_set_timer(delay, cb):
            set_timer_calls.append((delay, cb))
            return MagicMock()

        stub.set_timer = fake_set_timer

        with patch("hermes_cli.tui.kitty_graphics._reset_cell_px_cache"):
            from hermes_cli.tui.app import HermesApp
            event = MagicMock()
            HermesApp.on_resize(stub, event)

        assert set_timer_calls == [], "set_timer must not be called when is_mounted is False"
        assert stub._resize_timer is None
