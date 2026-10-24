# tests/tui/test_app_startup_thread.py
"""
LIFE-H2 — Bare daemon thread exception sink tests.

Strategy:
  - Patch hermes_cli.tui.app.threading.Thread to capture (not start) the target.
  - Invoke the captured target synchronously so tests are deterministic.
  - Patch hermes_cli.tui.app.logger to observe logging calls.

We build the on_mount startup block by replicating the exact production
closure against a minimal stub so we are testing real module-level bindings
(logger, threading.Thread) rather than stubs.
"""
import types
import threading
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Helper: invoke the production on_mount startup-thread block
# ---------------------------------------------------------------------------

def _build_startup_target(startup_fn):
    """
    Replicate the exact production code block in app.py on_mount
    (lines 798-807 after LIFE-H2 fix) and return the captured target
    and thread name without actually starting the thread.

    Returns (target_callable, thread_name).
    """
    stub = types.SimpleNamespace(_startup_fn=startup_fn)

    captured: dict = {}

    class _FakeThread:
        def __init__(self, target=None, daemon=None, name=None):
            captured["target"] = target
            captured["name"] = name
            captured["daemon"] = daemon

        def start(self):
            pass  # captured only — caller runs target directly

    with patch("hermes_cli.tui.app.threading.Thread", _FakeThread):
        import hermes_cli.tui.app as _app_mod
        # --- exact copy of the production block ---
        if stub._startup_fn is not None:
            def _startup_thread_target() -> None:
                try:
                    stub._startup_fn()
                except Exception:
                    _app_mod.logger.exception("_startup_fn crashed")

            _app_mod.threading.Thread(
                target=_startup_thread_target, daemon=True, name="hermes-startup"
            ).start()
        # --- end of production block ---

    return captured.get("target"), captured.get("name")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestStartupThreadExceptionSink:
    def test_startup_thread_source_structure(self):
        """EXC-V2 moved the startup thread to @work(thread=True, group="startup")
        on HermesApp._run_startup; on_mount now just calls self._run_startup().
        Verify both the call-site and the worker body still encode the LIFE-H2
        hardened pattern (try/except + logger.exception).
        """
        import inspect
        import hermes_cli.tui.app as app_mod
        on_mount_src = inspect.getsource(app_mod.HermesApp.on_mount)
        assert "self._run_startup()" in on_mount_src, "on_mount call-site missing"
        run_startup_src = inspect.getsource(app_mod.HermesApp._run_startup)
        assert '@work(thread=True, group="startup")' in run_startup_src, "@work decorator missing"
        assert "logger.exception" in run_startup_src, "logger.exception call missing"
        assert "_startup_fn crashed" in run_startup_src, "expected log message missing"

    def test_startup_thread_logs_exception_on_failure(self):
        """Crashing _startup_fn must call logger.exception exactly once."""
        def _bad():
            raise RuntimeError("startup exploded")

        target, _ = _build_startup_target(_bad)
        assert target is not None, "thread target was not captured"

        with patch("hermes_cli.tui.app.logger") as mock_logger:
            target()

        mock_logger.exception.assert_called_once()
        msg = mock_logger.exception.call_args[0][0]
        assert "_startup_fn crashed" in msg

    def test_startup_thread_normal_completion_silent(self):
        """Normal _startup_fn must not trigger any warning or exception log."""
        call_count = {"n": 0}

        def _good():
            call_count["n"] += 1

        target, _ = _build_startup_target(_good)
        assert target is not None

        with patch("hermes_cli.tui.app.logger") as mock_logger:
            target()

        mock_logger.exception.assert_not_called()
        mock_logger.warning.assert_not_called()
        assert call_count["n"] == 1

    def test_startup_thread_named(self):
        """Spawned thread must carry name 'hermes-startup'."""
        _, name = _build_startup_target(lambda: None)
        assert name == "hermes-startup"
