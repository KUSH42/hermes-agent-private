"""Backend cleanup must report failures and continue releasing other resources."""
import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest


@pytest.mark.parametrize("failed_index", [0, 1])
def test_cached_client_close_failure_does_not_hide_or_block_later_clients(failed_index, monkeypatch, caplog):
    """One failed client close must leave evidence while the remaining clients close."""
    import agent.auxiliary_client as auxiliary

    error = RuntimeError("synthetic client close failure")
    clients = [SimpleNamespace(close=Mock(), _client=None) for _ in range(2)]
    clients[failed_index].close.side_effect = error
    cache = {f"synthetic-{index}": (client, None, None) for index, client in enumerate(clients)}
    monkeypatch.setattr(auxiliary, "_client_cache", cache)
    auxiliary.shutdown_cached_clients()
    assert cache == {}
    assert all(client.close.call_count == 1 for client in clients)
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


def test_async_transport_close_failure_is_visible(monkeypatch, caplog):
    """A failed transport state update must remain diagnosable after loop shutdown."""
    import agent.auxiliary_client as auxiliary

    error = RuntimeError("synthetic transport state failure")

    class BrokenTransport:
        is_closed = False

        @property
        def _state(self):
            return None

        @_state.setter
        def _state(self, value):
            raise error

    auxiliary._force_close_async_httpx(SimpleNamespace(_client=BrokenTransport()))
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


@pytest.mark.parametrize("error_type", [PermissionError, FileNotFoundError])
def test_browser_directory_cleanup_reports_failures_without_aborting_other_sessions(error_type, monkeypatch, caplog):
    """A failed removal or already-removed directory must retain its traceback."""
    import tools.browser_tool as browser

    caplog.set_level(logging.DEBUG)
    error = error_type("synthetic browser directory failure")
    remove = Mock(side_effect=error)
    monkeypatch.setattr(browser.shutil, "rmtree", remove)
    browser._remove_browser_directory("/synthetic-browser-directory")
    remove.assert_called_once_with("/synthetic-browser-directory")
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


def test_browser_supervisor_shutdown_failure_keeps_traceback(monkeypatch, caplog):
    """Supervisor shutdown errors must survive cleanup instead of disappearing."""
    import tools.browser_tool as browser
    import tools.browser_supervisor as supervisors

    error = RuntimeError("synthetic supervisor failure")
    stop_all = Mock(side_effect=error)
    monkeypatch.setattr(browser, "_active_sessions", {})
    monkeypatch.setattr(supervisors, "SUPERVISOR_REGISTRY", SimpleNamespace(stop_all=stop_all))
    browser.cleanup_all_browsers()
    stop_all.assert_called_once_with()
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


def test_terminal_orphan_deletion_failure_does_not_claim_removal(monkeypatch, tmp_path, caplog):
    """A failed filesystem cleanup must not log a successful orphan removal."""
    import tools.terminal_tool as terminal

    orphan = tmp_path / "hermes-synthetic"
    orphan.mkdir()
    error = PermissionError("synthetic orphan cleanup failure")
    remove = Mock(side_effect=error)
    monkeypatch.setattr(terminal, "_active_environments", {})
    monkeypatch.setattr(terminal, "_get_scratch_dir", lambda: tmp_path)
    monkeypatch.setattr(terminal.shutil, "rmtree", remove)
    terminal.cleanup_all_environments()
    remove.assert_called_once_with(str(orphan))
    assert not any("Removed orphaned" in record.message for record in caplog.records)
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


def test_mcp_shutdown_retains_traceback_from_gathered_server_failure(monkeypatch, caplog):
    """Gathered shutdown exceptions must preserve the server failure traceback."""
    import tools.mcp_tool as mcp
    import agent.async_utils as scheduling

    error = RuntimeError("synthetic MCP server shutdown failure")
    server = SimpleNamespace(name="synthetic-server", shutdown=AsyncMock(side_effect=error))
    monkeypatch.setattr(mcp, "_servers", {server.name: server})
    monkeypatch.setattr(mcp, "_mcp_loop", SimpleNamespace(is_running=lambda: True))
    stop = Mock()
    monkeypatch.setattr(mcp, "_stop_mcp_loop", stop)

    def schedule(coroutine, loop, **kwargs):
        asyncio.run(coroutine)
        return SimpleNamespace(result=lambda **kwargs: None)

    monkeypatch.setattr(scheduling, "safe_schedule_threadsafe", schedule)
    mcp.shutdown_mcp_servers()
    stop.assert_called_once_with()
    assert mcp._servers == {}
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


def test_mcp_loop_close_failure_does_not_skip_orphan_cleanup(monkeypatch, caplog):
    """Loop closure failures must retain evidence and still run the orphan cleanup."""
    import tools.mcp_tool as mcp

    error = RuntimeError("synthetic loop close failure")
    loop = Mock()
    loop.close.side_effect = error
    monkeypatch.setattr(mcp, "_mcp_loop", loop)
    monkeypatch.setattr(mcp, "_mcp_thread", Mock())
    reap = Mock()
    monkeypatch.setattr(mcp, "_kill_orphaned_mcp_children", reap)
    mcp._stop_mcp_loop()
    reap.assert_called_once_with(include_active=True)
    assert mcp._mcp_loop is None
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)
