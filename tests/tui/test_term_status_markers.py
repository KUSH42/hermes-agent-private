"""TERM-MARKERS — terminal status markers reach the live stream.

Spec: /home/xush/.hermes/spec_term_status_markers.md

Sites:
A — local.py interrupted
B — local.py deadline timeout
C — terminal_tool.py env-raised timeout
D — terminal_tool.py truncation
"""
from __future__ import annotations

import json
import subprocess
import time
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# TestLocalStreamingMarkers — Site A + B (2)
# ---------------------------------------------------------------------------


def _make_local_env_with_proc(stdout_lines: list[str], hang: bool = True):
    """Create a LocalEnvironment whose _run_bash returns a fake Popen-ish
    object that yields ``stdout_lines`` and then either hangs (so the
    deadline / interrupt branch can fire) or exits cleanly.
    """
    from tools.environments.local import LocalEnvironment

    env = LocalEnvironment(timeout=2)

    class _FakeStdout:
        def __init__(self, lines):
            self._lines = list(lines)

        def __iter__(self):
            yield from self._lines

        def close(self):
            pass

    class _FakeProc:
        def __init__(self, lines):
            self.stdout = _FakeStdout(lines)
            self._waited = False
            self._killed = False

        def wait(self, timeout=None):
            if self._killed:
                return self.returncode
            if hang:
                # Simulate a still-running process so the foreground loop
                # has to fall through to interrupt/deadline handlers.
                raise subprocess.TimeoutExpired(cmd="x", timeout=timeout)
            self._waited = True
            self.returncode = 0
            return 0

        def kill(self):
            self._killed = True
            self.returncode = -9

        def poll(self):
            return self.returncode if self._killed else None

        returncode = None

    fake = _FakeProc(stdout_lines)
    env._run_bash = MagicMock(return_value=fake)  # type: ignore[attr-defined]
    env._update_cwd = MagicMock()  # type: ignore[attr-defined]
    env._kill_process = lambda p: p.kill()  # type: ignore[attr-defined]
    env._before_execute = MagicMock()  # type: ignore[attr-defined]
    return env, fake


class TestLocalStreamingMarkers:
    def test_execute_streaming_streams_interrupted_marker(self, monkeypatch):
        env, _ = _make_local_env_with_proc(["line-a\n"])
        recorder: list[str] = []

        # Force is_interrupted to return True after the first poll.
        from tools import interrupt as _interrupt
        state = {"calls": 0}

        def _fake_interrupted():
            state["calls"] += 1
            return state["calls"] >= 1
        monkeypatch.setattr(_interrupt, "is_interrupted", _fake_interrupted)

        result = env.execute_streaming(
            "true", timeout=2, on_line=recorder.append,
        )
        assert "[Command interrupted]" in recorder, recorder
        assert "[Command interrupted]" in result["output"]
        assert result["returncode"] == 130

    def test_execute_streaming_streams_deadline_timeout_marker(self, monkeypatch):
        env, _ = _make_local_env_with_proc(["line-a\n"])
        recorder: list[str] = []

        from tools import interrupt as _interrupt
        monkeypatch.setattr(_interrupt, "is_interrupted", lambda: False)

        # Force time.monotonic to jump past the deadline on the first
        # iteration.
        real_mono = time.monotonic
        offset = [10_000.0]

        def _fast_mono():
            offset[0] += 100.0
            return real_mono() + offset[0]
        monkeypatch.setattr(
            "tools.environments.local.time.monotonic", _fast_mono,
        )

        result = env.execute_streaming(
            "sleep 99", timeout=1, on_line=recorder.append,
        )
        assert any("Command timed out after 1s" in r for r in recorder), recorder
        assert "Command timed out after 1s" in result["output"]
        assert result["returncode"] == 124


# ---------------------------------------------------------------------------
# TestTerminalToolMarkers — Site C + D (2)
# ---------------------------------------------------------------------------


class _DummyEnvTimeout:
    """env.execute / execute_streaming raise an exception whose str has
    'timeout' so the terminal_tool early-return branch fires."""

    def execute_streaming(self, command, **kwargs):  # noqa: D401
        raise RuntimeError("subprocess timeout exceeded")

    def execute(self, command, **kwargs):  # noqa: D401
        raise RuntimeError("subprocess timeout exceeded")


class _DummyEnvBig:
    """env.execute_streaming returns oversized output so Site D fires."""

    def __init__(self, payload: str):
        self._payload = payload

    def execute_streaming(self, command, on_line=None, **kwargs):
        # No live lines; everything arrives in the final blob.
        return {"output": self._payload, "returncode": 0}


def _patch_env_factory(monkeypatch, env_obj, env_type="local"):
    """Make terminal_tool resolve to ``env_obj`` for env_type=local so
    the foreground streaming branch is reached."""
    import tools.terminal_tool as tt

    monkeypatch.setattr(
        tt, "_get_env_config",
        lambda: {
            "env_type": env_type,
            "timeout": 5,
            "cwd": "",
            "lifetime_seconds": 3600,
        },
    )
    monkeypatch.setattr(tt, "_create_environment", lambda *a, **kw: env_obj)
    # Stash env into the active-envs map so retrieval finds it.
    monkeypatch.setattr(tt, "_active_environments", {"default": env_obj}, raising=False)
    monkeypatch.setattr(
        tt, "get_active_env", lambda *a, **kw: env_obj, raising=False,
    )
    return tt


class TestTerminalToolMarkers:
    def test_terminal_tool_streams_env_timeout_marker(self, monkeypatch):
        # Site C: env raises "timeout" → live marker emitted before early-return.
        tt = _patch_env_factory(monkeypatch, _DummyEnvTimeout())
        recorder: list[str] = []
        token = tt._streaming_line_callback.set(recorder.append)
        try:
            blob = tt.terminal_tool("true", timeout=3, force=True)
        finally:
            tt._streaming_line_callback.reset(token)

        assert any("Command timed out after 3 seconds" in r for r in recorder), recorder
        data = json.loads(blob)
        assert data["exit_code"] == 124

    def test_terminal_tool_streams_truncation_marker_when_output_oversized(
        self, monkeypatch
    ):
        # Site D: oversized output → truncation marker streamed live.
        big = "x" * 500
        tt = _patch_env_factory(monkeypatch, _DummyEnvBig(big))
        # Patch the per-import get_max_bytes function (the import is local
        # to the function body — patch the source module).
        from tools import tool_output_limits as _lim
        monkeypatch.setattr(_lim, "get_max_bytes", lambda: 100)
        # `import cli` at collection exports terminal.* config to os.environ;
        # an explicit interceptor threshold there would override max_bytes.
        monkeypatch.delenv("TERMINAL_INTERCEPTOR_PERSIST_THRESHOLD_CHARS", raising=False)

        recorder: list[str] = []
        token = tt._streaming_line_callback.set(recorder.append)
        try:
            blob = tt.terminal_tool("yes", timeout=3, force=True)
        finally:
            tt._streaming_line_callback.reset(token)

        assert any("[OUTPUT TRUNCATED" in r for r in recorder), recorder
        # And the JSON-blob path still carries the same notice.
        data = json.loads(blob)
        assert "[OUTPUT TRUNCATED" in data["output"]


# ---------------------------------------------------------------------------
# TestNoCallbackPath — callback None doesn't break (1)
# ---------------------------------------------------------------------------


class TestNoCallbackPath:
    def test_no_marker_streamed_when_callback_is_none(self, monkeypatch):
        # Site A path, no callback registered.
        env, _ = _make_local_env_with_proc(["line-a\n"])
        from tools import interrupt as _interrupt
        monkeypatch.setattr(_interrupt, "is_interrupted", lambda: True)
        # on_line=None must not raise; blob still carries marker.
        result = env.execute_streaming("true", timeout=2, on_line=None)
        assert "[Command interrupted]" in result["output"]


# ---------------------------------------------------------------------------
# TestRegressionTerm3 — ordering (1)
# ---------------------------------------------------------------------------


class TestRegressionTerm3:
    def test_regression_term_3_status_markers_streamed_in_order(self, monkeypatch):
        # Interrupt scenario: real lines arrive before the marker.
        env, _ = _make_local_env_with_proc(["first\n", "second\n"])

        from tools import interrupt as _interrupt
        state = {"calls": 0}

        def _fake_interrupted():
            state["calls"] += 1
            # Let the reader process both lines before tripping.
            return state["calls"] >= 3
        monkeypatch.setattr(_interrupt, "is_interrupted", _fake_interrupted)

        recorder: list[str] = []
        env.execute_streaming("true", timeout=2, on_line=recorder.append)

        # Marker arrives strictly after any real line.
        assert recorder[-1] == "[Command interrupted]", recorder
        assert "[Command interrupted]" not in recorder[:-1]
