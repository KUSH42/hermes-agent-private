"""Approval callback failure handling (spec 2026-10-11 callback spec).

A write approval that cannot show its prompt must deny at once, exactly once, and
leave no overlay or awaiting flag behind. Otherwise the agent thread waits up to 60 s
for an answer nobody can give.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
import types
from unittest.mock import MagicMock

import pytest


def _make_cli(cli_module):
    class _FakeCLI:
        def __init__(self):
            self._approval_lock = threading.Lock()
            self._write_session_allowlist: set = set()

    inst = _FakeCLI()
    inst._write_approval_callback = types.MethodType(
        cli_module.HermesCLI._write_approval_callback, inst
    )
    return inst


async def _app(monkeypatch):
    import cli as cli_module
    from hermes_cli.tui.app import HermesApp

    monkeypatch.delenv("HERMES_YOLO_MODE", raising=False)
    monkeypatch.setitem(cli_module.CLI_CONFIG, "write_allowlist", [])
    host = MagicMock()
    host.agent = MagicMock()
    host.agent.has_checkpoint = MagicMock(return_value=False)
    app = HermesApp(cli=host)
    monkeypatch.setattr(cli_module, "_hermes_app", app)
    return cli_module, app


@pytest.mark.asyncio
async def test_regression_l_a1_failed_publication_denies_once_and_cleans_up(
    tmp_path, monkeypatch, caplog
):
    """Sites (a) and (c): a failed publish or awaiting-mark must deny once, log a
    traceback, and clear approval_state and the awaiting flag, so no waiter is left."""
    cli_module, app = await _app(monkeypatch)
    cli = _make_cli(cli_module)
    target = tmp_path / "a.txt"
    target.write_text("old\n")

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()

        # Site (c): mark_tool_awaiting_approval(True) raises.
        marks: list[bool] = []

        def _mark(tool_id, flag):
            marks.append(flag)
            if flag:
                raise RuntimeError("mark boom")

        monkeypatch.setattr(app, "mark_tool_awaiting_approval", _mark)
        caplog.set_level(logging.WARNING, logger="hermes_cli.write_approval")
        started = time.monotonic()
        result = await asyncio.to_thread(cli._write_approval_callback, str(target), "new\n")
        await pilot.pause()
        assert result == "deny"
        assert time.monotonic() - started < 10
        assert app.approval_state is None
        assert marks and marks[-1] is False
        assert any(r.exc_info and r.levelno >= logging.WARNING for r in caplog.records)

        # A late dismiss after the deny enqueues nothing the callback reads.
        from hermes_cli.tui.overlays import InterruptOverlay
        app.query_one(InterruptOverlay).dismiss_current("once")
        await pilot.pause()
        assert app.approval_state is None

        # Site (a): publication raises after the state was assigned.
        caplog.clear()
        marks.clear()
        monkeypatch.setattr(
            app, "mark_tool_awaiting_approval", lambda tool_id, flag: marks.append(flag)
        )
        real = app._svc_watchers.on_approval_state

        def _boom(value):
            if value is not None:
                raise RuntimeError("publish boom")
            real(value)

        monkeypatch.setattr(app._svc_watchers, "on_approval_state", _boom)
        result = await asyncio.to_thread(cli._write_approval_callback, str(target), "new\n")
        await pilot.pause()
        assert result == "deny"
        assert app.approval_state is None
        assert marks and marks[-1] is False
        assert any(r.exc_info and r.levelno >= logging.WARNING for r in caplog.records)


@pytest.mark.asyncio
async def test_absent_overlay_denies_with_error_log_and_cleanup(tmp_path, monkeypatch, caplog):
    """Site (b): with no interrupt overlay mounted, the watcher denies at once instead
    of leaving the agent thread waiting for the 60 s deadline."""
    cli_module, app = await _app(monkeypatch)
    cli = _make_cli(cli_module)
    target = tmp_path / "b.txt"
    target.write_text("old\n")

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        from hermes_cli.tui.overlays import InterruptOverlay
        await app.query_one(InterruptOverlay).remove()
        await pilot.pause()
        marks: list[bool] = []
        monkeypatch.setattr(
            app, "mark_tool_awaiting_approval", lambda tool_id, flag: marks.append(flag)
        )
        caplog.set_level(logging.ERROR)
        started = time.monotonic()
        result = await asyncio.to_thread(cli._write_approval_callback, str(target), "new\n")
        await pilot.pause()
        assert result == "deny"
        assert time.monotonic() - started < 10
        assert app.approval_state is None
        assert marks and marks[-1] is False
        errors = [r for r in caplog.records if r.levelno == logging.ERROR
                  and "overlay absent" in r.getMessage()]
        assert errors and not errors[0].exc_info
