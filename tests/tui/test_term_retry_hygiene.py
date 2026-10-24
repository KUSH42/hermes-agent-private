"""TERM-RETRY — terminal retry deduplication + hygiene.

Spec: /home/xush/.hermes/spec_term_retry_hygiene.md

- TERM-4: retry re-streams lines into the TUI body (suppress on retries,
  notify with one-line marker).
- TERM-5: bare except in transform_terminal_output hook → logger.warning
  with exc_info=True.
"""
from __future__ import annotations

import json
import logging
from unittest.mock import MagicMock, patch

import pytest


class _TransientThenSucceed:
    """env.execute_streaming raises a transient error N times then succeeds.

    Records the on_line callback passed per call so the test can assert
    that the callback is None on retries.
    """

    def __init__(self, transient_count: int = 1, lines_first: list[str] | None = None):
        self.transient_count = transient_count
        self.lines_first = lines_first or []
        self.calls: list[dict] = []

    def execute_streaming(self, command, on_line=None, **kwargs):
        self.calls.append({"on_line": on_line, "command": command})
        if len(self.calls) <= self.transient_count:
            # Stream a partial line on the first attempt to make the
            # duplication scenario realistic.
            if len(self.calls) == 1 and on_line is not None:
                for line in self.lines_first:
                    on_line(line)
            raise ConnectionError("transient network blip")
        # Success path: return full output.
        return {"output": "final\n", "returncode": 0}

    def execute(self, command, **kwargs):
        return self.execute_streaming(command, **kwargs)


def _patch_env_factory(monkeypatch, env_obj, env_type="local"):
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
    monkeypatch.setattr(tt, "_active_environments", {"default": env_obj}, raising=False)
    monkeypatch.setattr(tt, "get_active_env", lambda *a, **kw: env_obj, raising=False)
    # Skip backoff sleeps so the retry path is fast.
    monkeypatch.setattr(tt.time, "sleep", lambda *_a, **_kw: None, raising=False)
    return tt


# ---------------------------------------------------------------------------
# TestRetryStreamSuppression — 2 tests
# ---------------------------------------------------------------------------


class TestRetryStreamSuppression:
    def test_retry_passes_none_on_line_after_first_attempt(self, monkeypatch):
        env = _TransientThenSucceed(transient_count=2, lines_first=["partial-a"])
        tt = _patch_env_factory(monkeypatch, env)
        recorder: list[str] = []
        token = tt._streaming_line_callback.set(recorder.append)
        try:
            tt.terminal_tool("true", timeout=3, force=True)
        finally:
            tt._streaming_line_callback.reset(token)

        assert len(env.calls) == 3, [c["command"] for c in env.calls]
        # First call received a real (wrapped) callback; retries received None.
        assert env.calls[0]["on_line"] is not None
        assert env.calls[1]["on_line"] is None
        assert env.calls[2]["on_line"] is None

    def test_retry_streams_suppression_notice_on_second_attempt(self, monkeypatch):
        env = _TransientThenSucceed(transient_count=1, lines_first=["partial-a"])
        tt = _patch_env_factory(monkeypatch, env)
        recorder: list[str] = []
        token = tt._streaming_line_callback.set(recorder.append)
        try:
            tt.terminal_tool("true", timeout=3, force=True)
        finally:
            tt._streaming_line_callback.reset(token)

        assert "partial-a" in recorder
        assert any(
            "[retry 1: streaming suppressed" in r for r in recorder
        ), recorder
        # Notice ordering: comes after the first attempt's lines.
        first_idx = recorder.index("partial-a")
        notice_idx = next(
            i for i, r in enumerate(recorder)
            if "[retry 1: streaming suppressed" in r
        )
        assert notice_idx > first_idx


# ---------------------------------------------------------------------------
# TestHookFailureLogging — 1 test
# ---------------------------------------------------------------------------


class _SimpleEnv:
    def execute_streaming(self, command, on_line=None, **kwargs):
        return {"output": "ok\n", "returncode": 0}

    def execute(self, command, **kwargs):
        return self.execute_streaming(command, **kwargs)


class TestHookFailureLogging:
    def test_transform_hook_failure_logs_warning_and_keeps_untransformed_output(
        self, monkeypatch, caplog
    ):
        env = _SimpleEnv()
        tt = _patch_env_factory(monkeypatch, env)

        # Patch invoke_hook to raise; the import inside terminal_tool is
        # `from hermes_cli.plugins import invoke_hook` — patch the source.
        import hermes_cli.plugins as _plugins

        def _raise(*a, **kw):
            raise RuntimeError("plugin boom")
        monkeypatch.setattr(_plugins, "invoke_hook", _raise, raising=False)

        with caplog.at_level(logging.WARNING, logger="tools.terminal_tool"):
            blob = tt.terminal_tool("true", timeout=3, force=True)

        # Untransformed output survived into the result blob.
        data = json.loads(blob)
        assert "ok" in data["output"]
        # logger.warning fired with the right message.
        assert any(
            "transform_terminal_output hook raised" in rec.message
            for rec in caplog.records
        ), [r.message for r in caplog.records]
        # And exc_info=True is honored: caplog records carry an exc_info tuple.
        warning_recs = [
            r for r in caplog.records
            if "transform_terminal_output hook raised" in r.message
        ]
        assert any(r.exc_info is not None for r in warning_recs)


# ---------------------------------------------------------------------------
# TestRegressionTerm4_5 — combined path (1)
# ---------------------------------------------------------------------------


class TestRegressionTerm4_5:
    def test_regression_term_4_5_combined_path(self, monkeypatch, caplog):
        env = _TransientThenSucceed(transient_count=1, lines_first=["partial-a"])
        tt = _patch_env_factory(monkeypatch, env)

        # Make the hook raise too.
        import hermes_cli.plugins as _plugins
        monkeypatch.setattr(
            _plugins, "invoke_hook",
            lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("plugin boom")),
            raising=False,
        )

        recorder: list[str] = []
        token = tt._streaming_line_callback.set(recorder.append)
        try:
            with caplog.at_level(logging.WARNING, logger="tools.terminal_tool"):
                tt.terminal_tool("true", timeout=3, force=True)
        finally:
            tt._streaming_line_callback.reset(token)

        # Body: first attempt line + suppression notice; no dup of partial-a.
        assert recorder.count("partial-a") == 1
        assert any("[retry 1: streaming suppressed" in r for r in recorder)

        # Hook warning fired (filter by substring — the retry path also calls
        # logger.warning so call_count alone is too loose).
        assert any(
            "transform_terminal_output hook raised" in rec.message
            for rec in caplog.records
        )
