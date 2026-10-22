"""Startup must keep local input usable and close pending tool connections."""

import asyncio
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest


def _live_process(pid):
    """Treat zombies as closed processes, as SU-AC3 requires."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().split(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False  # The kernel has already reaped the synthetic process.


def _stdio_server(directory):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"])
    Path(directory, "processes.json").write_text(json.dumps([os.getpid(), child.pid]))
    sys.stdin.readline()
    Path(directory, "initialize").touch()
    time.sleep(90)


def _exit_worker(directory):
    import cli
    import tools.mcp_tool as mcp

    control = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"])
    processes = []
    try:
        mcp._ensure_mcp_loop()
        server = mcp.MCPServerTask("synthetic-pending")
        asyncio.run_coroutine_threadsafe(server.start({
            "command": sys.executable,
            "args": [__file__, "--stdio-server", directory],
            "sampling": {"enabled": False},
        }), mcp._mcp_loop)
        deadline = time.monotonic() + 5
        while not Path(directory, "initialize").exists():
            if time.monotonic() >= deadline:
                raise AssertionError("Synthetic MCP initialize did not arrive")
            time.sleep(0.01)
        processes = json.loads(Path(directory, "processes.json").read_text())
        assert not mcp._servers
        started = time.monotonic()
        with patch.object(cli, "_cleanup_done", False), \
             patch.object(cli, "_cleanup_all_terminals"), \
             patch.object(cli, "_cleanup_all_browsers"), \
             patch("agent.auxiliary_client.shutdown_cached_clients"), \
             patch("hermes_cli.plugins.invoke_hook"), \
             patch.object(cli, "_active_agent_ref", None):
            cli._run_cleanup()
        print(json.dumps(dict(elapsed=time.monotonic() - started,
                              surviving=[pid for pid in processes if _live_process(pid)],
                              control_alive=control.poll() is None,
                              task_done=server._task.done(),
                              session_open=server.session is not None,
                              loop_stopped=mcp._mcp_loop is None)), flush=True)
    finally:
        if processes:
            try:
                os.killpg(processes[0], signal.SIGKILL)
            except ProcessLookupError:
                pass  # The real SDK has already removed the owned process group.
        control.terminate()
        control.wait(timeout=2)


def test_exit_closes_pending_stdio_connection(tmp_path):
    """Exit must reap a pending MCP process group without killing other work."""
    env = dict(os.environ, HERMES_HOME=str(tmp_path))
    result = subprocess.run([sys.executable, __file__, "--exit-worker", str(tmp_path)],
                            capture_output=True, text=True, env=env, timeout=28)
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout.splitlines()[-1])
    assert record["elapsed"] <= 23, record
    assert record["control_alive"], record
    assert not record["surviving"], record
    assert record["task_done"] and not record["session_open"] and record["loop_stopped"], record
    print("stdio-exit=" + json.dumps(record))


@pytest.mark.parametrize("transport", ["stdio", "http"])
def test_final_shutdown_closes_pending_transports_before_return(transport, monkeypatch):
    """Final cleanup must await every pending transport and refuse new admissions."""
    import tools.mcp_tool as mcp

    monkeypatch.setattr(mcp, "_servers", {})
    monkeypatch.setattr(mcp, "_starting_servers", set())
    monkeypatch.setattr(mcp, "_final_shutdown", False)
    entered = threading.Event()
    closed = threading.Event()

    async def held(self, config):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    with patch.object(mcp.MCPServerTask, "_run_" + transport, held):
        mcp._ensure_mcp_loop()
        server = mcp.MCPServerTask("synthetic-pending")
        config = {"command": "synthetic"} if transport == "stdio" else {"url": "https://example.com/mcp"}
        future = asyncio.run_coroutine_threadsafe(server.start(config), mcp._mcp_loop)
        try:
            assert entered.wait(2)
            assert server in mcp._starting_servers
            mcp.shutdown_mcp_servers(final=True)
            assert closed.is_set()
            assert not mcp._starting_servers
            with pytest.raises(RuntimeError):
                mcp._ensure_mcp_loop()
            with pytest.raises(RuntimeError):
                asyncio.run(mcp.MCPServerTask("late").start(config))
        finally:
            future.cancel()
            if mcp._mcp_loop is not None:
                mcp._stop_mcp_loop()


def test_reload_shutdown_keeps_pending_admission_and_default_behavior(monkeypatch):
    """Reload must preserve the existing shutdown path and permit later discovery."""
    import tools.mcp_tool as mcp

    monkeypatch.setattr(mcp, "_servers", {})
    monkeypatch.setattr(mcp, "_starting_servers", set())
    monkeypatch.setattr(mcp, "_final_shutdown", False)
    mcp.shutdown_mcp_servers()
    assert not mcp._final_shutdown
    mcp._ensure_mcp_loop()
    mcp._stop_mcp_loop()


def test_final_shutdown_reports_every_unfinished_server_at_existing_timeout(monkeypatch, caplog):
    """A timed-out cleanup must name both registered and pending connections."""
    import tools.mcp_tool as mcp
    registered = mcp.MCPServerTask("synthetic-registered")
    pending = mcp.MCPServerTask("synthetic-pending")
    monkeypatch.setattr(mcp, "_servers", {"synthetic-registered": registered})
    monkeypatch.setattr(mcp, "_starting_servers", {pending})
    monkeypatch.setattr(mcp, "_final_shutdown", False)
    monkeypatch.setattr(mcp, "_mcp_loop", SimpleNamespace(is_running=lambda: True))
    stopped = Mock()
    monkeypatch.setattr(mcp, "_stop_mcp_loop", stopped)
    future = SimpleNamespace(result=Mock(side_effect=TimeoutError("synthetic timeout")))

    def schedule(coroutine, *args, **kwargs):
        coroutine.close()
        return future

    monkeypatch.setattr("agent.async_utils.safe_schedule_threadsafe", schedule)
    mcp.shutdown_mcp_servers(final=True)
    future.result.assert_called_once_with(timeout=15)
    stopped.assert_called_once()
    assert any("synthetic-registered" in record.message and
               "synthetic-pending" in record.message and record.exc_info
               for record in caplog.records)


def test_final_cleanup_reports_pending_close_errors(monkeypatch, caplog):
    """A failed pending close must keep its server name and traceback."""
    import tools.mcp_tool as mcp

    monkeypatch.setattr(mcp, "_servers", {})
    monkeypatch.setattr(mcp, "_starting_servers", set())
    monkeypatch.setattr(mcp, "_final_shutdown", False)
    entered = threading.Event()

    async def broken():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            raise RuntimeError("synthetic close failure")

    mcp._ensure_mcp_loop()
    server = mcp.MCPServerTask("synthetic-close")

    async def start():
        server._task = asyncio.create_task(broken())
        with mcp._lock:
            mcp._starting_servers.add(server)

    asyncio.run_coroutine_threadsafe(start(), mcp._mcp_loop).result(2)
    assert entered.wait(2)
    mcp.shutdown_mcp_servers(final=True)
    assert any("synthetic-close" in record.message and record.exc_info
               for record in caplog.records)


def _wait(predicate):
    deadline = time.monotonic() + 3
    while not predicate():
        assert time.monotonic() < deadline, "Synthetic worker did not reach its boundary"
        time.sleep(0.005)


@pytest.fixture
def discovery(monkeypatch):
    import tools.mcp_tool as mcp
    from hermes_cli.tool_readiness import ToolReadiness

    release = threading.Event()
    calls = []
    result = SimpleNamespace(fail=False, partial=False)
    monkeypatch.setattr(mcp, "_load_mcp_config", lambda: {
        "synthetic": {"command": "synthetic"},
        "disabled": {"command": "synthetic", "enabled": "false"},
    })
    monkeypatch.setattr(mcp, "_servers", {})

    def discover():
        calls.append(threading.current_thread())
        assert release.wait(3), "Discovery fixture was not released"
        if result.fail:
            raise RuntimeError("synthetic discovery failure")
        if not result.partial:
            mcp._servers["synthetic"] = SimpleNamespace(session=object())
        return []

    monkeypatch.setattr(mcp, "discover_mcp_tools", discover)
    gate = ToolReadiness(True)
    fixture = SimpleNamespace(gate=gate, release=release, calls=calls, result=result)
    yield fixture
    gate.retire()
    release.set()
    if gate._thread is not None:
        gate._thread.join(3)
        assert not gate._thread.is_alive()


def _chat_cli(gate):
    import cli

    instance = cli.HermesCLI.__new__(cli.HermesCLI)
    instance._tool_readiness = gate
    instance._secret_capture_callback = Mock()
    instance._ensure_runtime_credentials = Mock(return_value=True)
    instance._active_agent_route_signature = "synthetic"
    instance._resolve_turn_agent_config = Mock(return_value={
        "signature": "synthetic", "model": "synthetic", "runtime": {},
    })
    instance._init_agent = Mock(return_value=False)
    instance.agent = None
    return instance


def _chat_thread(instance, *, echo=None):
    worker = threading.Thread(target=instance.chat,
                              args=("synthetic prompt", ["synthetic.png"]),
                              kwargs={"_user_echo": echo}, daemon=True)
    worker.start()
    _wait(lambda: instance._tool_readiness.snapshot()[2])
    return worker


def test_first_turn_waits_for_one_settled_tool_registry(discovery, capsys):
    """Chat and reload must share initial discovery before any schema is built."""
    gate = discovery.gate
    instance = _chat_cli(gate)
    gate.start()
    gate.start()
    instance._handle_background_command("/background synthetic")
    assert "Cannot start background task: tools are not ready" in capsys.readouterr().out
    instance._ensure_runtime_credentials.assert_not_called()
    turn = _chat_thread(instance)
    reloaded = threading.Event()
    reload_worker = threading.Thread(target=lambda: gate.reload(reloaded.set), daemon=True)
    reload_worker.start()
    assert len(discovery.calls) == 1
    instance._init_agent.assert_not_called()
    assert not reloaded.is_set()
    discovery.release.set()
    turn.join(3)
    reload_worker.join(3)
    assert not turn.is_alive() and not reload_worker.is_alive()
    instance._init_agent.assert_called_once()
    assert gate.snapshot()[0] == "ready"
    assert reloaded.is_set()
    assert discovery.calls[0].daemon


def test_pending_send_persists_and_dispatches_once_after_tools_ready(discovery):
    """Held input must keep its attachments without early echo, storage, or credentials."""
    instance = _chat_cli(discovery.gate)
    echo = Mock()
    discovery.gate.start()
    worker = _chat_thread(instance, echo=echo)
    echo.assert_not_called()
    instance._ensure_runtime_credentials.assert_not_called()
    instance._resolve_turn_agent_config.assert_not_called()
    discovery.release.set()
    worker.join(3)
    assert not worker.is_alive()
    echo.assert_called_once()
    instance._resolve_turn_agent_config.assert_called_once_with("synthetic prompt")
    instance._init_agent.assert_called_once()


def test_deferred_user_echo_finishes_archive_admission_before_agent_build(monkeypatch):
    """The deferred echo must bind its archive turn before the CLI binds stream readers."""
    import cli
    from hermes_cli.tool_readiness import ToolReadiness
    instance = _chat_cli(ToolReadiness())
    order = []
    app = SimpleNamespace(_svc_transcript=SimpleNamespace(
        wait_ui=lambda: order.append("archive admission")))
    monkeypatch.setattr(cli, "_hermes_app", app)
    instance._ensure_runtime_credentials = lambda: order.append("credentials") or True
    instance.chat("synthetic", _user_echo=lambda: order.append("echo"))
    assert order == ["echo", "archive admission", "credentials"]
    instance._init_agent.assert_called_once()


def test_partial_discovery_shows_failures_and_uses_connected_tools(discovery):
    """A failed enabled server must remain visible without blocking the turn."""
    discovery.result.partial = True
    instance = _chat_cli(discovery.gate)
    discovery.gate.start()
    worker = _chat_thread(instance)
    discovery.release.set()
    worker.join(3)
    assert discovery.gate.snapshot()[:2] == ("ready_with_failures", ("synthetic",))
    instance._init_agent.assert_called_once()


@pytest.mark.parametrize("action", ["esc", "ctrl+shift+c", "clear", "switch", "resume"])
def test_canceled_pending_send_never_dispatches_after_discovery(discovery, action, monkeypatch):
    """Each interrupt or session replacement must discard the held turn before release."""
    gate = discovery.gate
    instance = _chat_cli(gate)
    instance._handle_resume_command = Mock()
    instance.new_session = Mock(side_effect=RuntimeError("synthetic reset failure"))
    gate.start()
    echo = Mock()
    worker = _chat_thread(instance, echo=echo)
    app = SimpleNamespace(cli=instance, agent_running=True, browse_mode=False,
                          _session_active_id="active", _sessions_enabled_override=True,
                          _session_mgr=None, _notify_listener=None, _pending_exec=None,
                          undo_state=None, _sessions_poll_timer=None,
                          hooks=SimpleNamespace(fire=Mock()),
                          query=Mock(return_value=[]), query_one=Mock(),
                          _flash_hint=Mock(), exit=Mock())
    if action in ("esc", "ctrl+shift+c"):
        from hermes_cli.tui.services.keys import KeyDispatchService
        from textual.events import Key
        service = KeyDispatchService.__new__(KeyDispatchService)
        service.app = app
        service._get_interrupt_overlay = lambda: None
        app.dismiss_top_modal = lambda: False
        event = Key("escape" if action == "esc" else action, None)
        service.dispatch_key(event)
    elif action == "clear":
        from hermes_cli.tui.services.commands import CommandsService
        service = CommandsService.__new__(CommandsService)
        service.app = app
        with patch("hermes_cli.tui.services.commands.asyncio.sleep"):
            asyncio.run(service.handle_clear_tui())
    else:
        from hermes_cli.tui.services.sessions import SessionsService
        service = SessionsService.__new__(SessionsService)
        service.app = app
        if action == "switch":
            service.switch_to_session("other")
        else:
            service.resume_session.__wrapped__(service, "other")
    worker.join(3)
    assert not worker.is_alive()
    discovery.release.set()
    gate._thread.join(3)
    echo.assert_not_called()
    instance._ensure_runtime_credentials.assert_not_called()
    instance._init_agent.assert_not_called()


def test_initial_discovery_failure_retains_prompt_for_one_retry(discovery):
    """Repeated retry requests must share one daemon job and release one held turn."""
    gate = discovery.gate
    discovery.result.fail = True
    instance = _chat_cli(gate)
    gate.start()
    turn = _chat_thread(instance)
    discovery.release.set()
    _wait(lambda: gate.snapshot()[0] == "failed")
    assert turn.is_alive()
    instance._ensure_runtime_credentials.assert_not_called()
    discovery.result.fail = False
    discovery.release.clear()
    operation = Mock()
    first = threading.Thread(target=lambda: gate.reload(operation), daemon=True)
    second = threading.Thread(target=lambda: gate.reload(operation), daemon=True)
    first.start()
    _wait(lambda: len(discovery.calls) == 2)
    second.start()
    discovery.release.set()
    for worker in (first, second, turn):
        worker.join(3)
        assert not worker.is_alive()
    assert len(discovery.calls) == 2
    operation.assert_not_called()
    instance._init_agent.assert_called_once()


@pytest.mark.parametrize("kind", ["replacement", "reload"])
def test_failed_reload_never_reports_success_to_the_ui(discovery, kind):
    """A failed setup must retain the failure state without a reloaded-success hint."""
    gate = discovery.gate
    discovery.result.fail = kind == "replacement"
    gate.start()
    discovery.release.set()
    assert gate.wait_until_settled()
    operation = Mock(return_value=False)
    assert gate.reload(operation) is False
    assert gate.snapshot()[0] == "failed"
    if kind == "replacement":
        operation.assert_not_called()
        assert len(discovery.calls) == 2
    else:
        operation.assert_called_once()


@pytest.mark.parametrize("configured", [{}, {"disabled": {"enabled": False}}])
def test_disabled_or_absent_mcp_has_no_startup_wait(configured, monkeypatch):
    """No enabled server must mean immediate readiness without a discovery thread."""
    import tools.mcp_tool as mcp
    from hermes_cli.tool_readiness import ToolReadiness
    monkeypatch.setattr(mcp, "_load_mcp_config", lambda: configured)
    gate = ToolReadiness(True)
    gate.start()
    assert gate.snapshot()[0] == "ready"
    assert gate._thread is None
    assert gate.wait_for_turn()


def test_exit_retires_discovery_callbacks_within_existing_deadline(discovery, monkeypatch):
    """Retirement must end chat and reload waits without joining discovery."""
    gate = discovery.gate
    callbacks = []
    app = SimpleNamespace(call_from_thread=lambda *args: callbacks.append(args))
    gate.attach(app)
    gate.start()
    instance = _chat_cli(gate)
    turn = _chat_thread(instance)
    operation = Mock()
    reload_worker = threading.Thread(target=lambda: gate.reload(operation), daemon=True)
    reload_worker.start()
    gate.retire()
    turn.join(1)
    reload_worker.join(1)
    assert not turn.is_alive() and not reload_worker.is_alive()
    assert gate._thread.is_alive() and gate._thread.daemon
    count = len(callbacks)
    discovery.release.set()
    gate._thread.join(3)
    assert len(callbacks) == count
    for callback, *args in callbacks:
        callback(*args)
    assert not hasattr(app, "tool_readiness")
    operation.assert_not_called()
    instance._ensure_runtime_credentials.assert_not_called()


@pytest.mark.parametrize("argv", [
    ["chat", "-q", "synthetic"], ["chat", "--image", "synthetic.png"],
    ["--oneshot", "synthetic"], ["--tui"],
])
def test_noninteractive_discovery_order_remains_unchanged(argv, monkeypatch):
    """Excluded launches must retain eager discovery and hook registration order."""
    import hermes_cli.main as main
    order = []
    monkeypatch.setattr(sys, "argv", ["hermes", *argv])
    monkeypatch.delenv("HERMES_TUI", raising=False)
    monkeypatch.setattr(main, "_plugin_cli_discovery_needed", lambda: False)
    monkeypatch.setattr(main, "cmd_chat", lambda args: order.append("chat"))
    monkeypatch.setattr("hermes_cli.plugins.discover_plugins", lambda: order.append("plugins"))
    monkeypatch.setattr("tools.mcp_tool.discover_mcp_tools", lambda: order.append("mcp"))
    monkeypatch.setattr("agent.shell_hooks.register_from_config", lambda *args, **kw: order.append("hooks"))
    monkeypatch.setattr("hermes_cli.oneshot.run_oneshot", lambda *args, **kw: order.append("oneshot") or 0)
    if "--oneshot" in argv:
        with pytest.raises(SystemExit, match="0"):
            main.main()
    else:
        main.main()
    assert order == ["plugins", "mcp", "hooks", "oneshot" if "--oneshot" in argv else "chat"]


def test_management_dispatch_keeps_lazy_discovery_and_consent(monkeypatch):
    """Version inspection must not gain network discovery or hook consent."""
    import hermes_cli.main as main
    monkeypatch.setattr(sys, "argv", ["hermes", "version"])
    monkeypatch.setattr(main, "_plugin_cli_discovery_needed", lambda: False)
    monkeypatch.setattr(main, "cmd_version", Mock())
    with patch("tools.mcp_tool.discover_mcp_tools") as discovery, \
         patch("hermes_cli.plugins.discover_plugins") as plugins, \
         patch("agent.shell_hooks.register_from_config") as hooks:
        main.main()
    discovery.assert_not_called()
    plugins.assert_not_called()
    hooks.assert_not_called()


def test_initial_discovery_and_reload_are_serialized(discovery):
    """All reload entries must wait for initial registration and preserve cache refresh."""
    import cli
    gate = discovery.gate
    instance = _chat_cli(gate)
    instance._last_config_check = 0
    instance._config_mtime = 0
    instance._config_mcp_servers = {}
    gate.start()
    with patch("hermes_cli.config.get_config_path") as path:
        instance._check_config_mcp_changes()
        path.assert_not_called()
    assert instance._last_config_check == 0
    operation = Mock()
    instance._reload_mcp_now = operation
    worker = threading.Thread(target=instance._reload_mcp, daemon=True)
    worker.start()
    operation.assert_not_called()
    discovery.release.set()
    worker.join(3)
    assert not worker.is_alive()
    operation.assert_called_once()
    assert gate.snapshot()[0] == "ready"


def test_queued_actions_do_not_cancel_tool_wait(discovery):
    """Queued commands and a switch to the active session must preserve the held turn."""
    import queue
    from hermes_cli.tui.services.commands import CommandsService
    from hermes_cli.tui.services.keys import KeyDispatchService
    from hermes_cli.tui.services.sessions import SessionsService

    gate = discovery.gate
    instance = _chat_cli(gate)
    gate.start()
    turn = _chat_thread(instance)
    instance._pending_input = queue.Queue()
    instance._postamble_pending = False
    app = MagicMock()
    app.cli = instance
    app.agent_running = True
    app._undo_in_progress = False
    app.attached_images = []
    app._session_active_id = "active"
    app._sessions_enabled_override = True
    composer = app.query_one.return_value
    composer._slash_commands = ["/steer", "/undo", "/new"]
    composer._slash_subcommands = {}
    commands = CommandsService.__new__(CommandsService)
    commands.app = app
    commands._confirm_destructive = lambda name, detail, action: action()
    app._svc_commands = commands
    keys = KeyDispatchService.__new__(KeyDispatchService)
    keys.app = app
    for text, interrupt in (("send now", True), ("/steer synthetic", False),
                            ("/undo", False), ("/new", False)):
        keys.dispatch_input_submitted(SimpleNamespace(value=text, interrupt=interrupt))
        assert turn.is_alive() and gate.snapshot()[2]
    service = SessionsService.__new__(SessionsService)
    service.app = app
    service.switch_to_session("active")
    assert turn.is_alive() and gate.snapshot()[2]
    discovery.release.set()
    turn.join(3)
    assert not turn.is_alive()
    instance._init_agent.assert_called_once()
    assert list(instance._pending_input.queue) == ["send now", "/steer synthetic", "/new"]


@pytest.mark.asyncio
async def test_pending_mcp_leaves_composer_and_history_usable(discovery, tmp_path):
    """Pending tools must leave saved source, input, and resize under local control."""
    from tests.tui.test_transcript_rollout import make_app, ready
    from tests.tui.test_transcript_store import batch, make_store
    from hermes_cli.tui.widgets import StatusBar

    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("Synthetic saved history"))
    app = make_app(db, store.session_id)
    app.cli._tool_readiness = discovery.gate
    discovery.gate.start()
    try:
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await asyncio.to_thread(discovery.gate.attach, app)
            await pilot.pause()
            assert app.tool_readiness == "Connecting tools…"
            assert "Connecting tools" in app.query_one(StatusBar).render().plain
            composer = app.query_one("#input-area")
            composer.focus()
            await pilot.press("s", "y", "n", "t", "h")
            assert "synth" in composer.text
            assert app._svc_transcript.store.session_id == store.session_id
            await pilot.resize_terminal(160, 48)
            await pilot.pause()
            assert "synth" in composer.text
            discovery.release.set()
            await asyncio.to_thread(discovery.gate._thread.join, 3)
            await pilot.pause()
            assert not app.tool_readiness
    finally:
        db.close()


def test_gate_status_clears_only_its_own_error(discovery):
    """Successful setup must preserve a later error from another UI owner."""
    gate = discovery.gate
    app = SimpleNamespace(status_error="", _svc_theme=SimpleNamespace())
    app._svc_theme.set_status_error = lambda value: setattr(app, "status_error", value)
    gate._app = app
    gate._state = "failed"
    gate._apply(app)
    assert app.status_error == "Tool setup failed · /reload-mcp to retry"
    app.status_error = "Synthetic independent error"
    gate._state = "ready"
    gate._apply(app)
    assert app.status_error == "Synthetic independent error"


def test_pending_banner_bypasses_stale_mcp_status_and_omits_cache_field(discovery, tmp_path, monkeypatch):
    """Pending handshakes must never look failed or poison the next banner cache."""
    from rich.console import Console
    from hermes_cli.banner import build_welcome_banner
    from hermes_cli.tui import _banner_data_cache as cache

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.delenv("HERMES_NO_CACHE", raising=False)
    stale = {"mcp_status": [{"name": "stale", "connected": False,
                             "transport": "stdio", "tools": 0}],
             "skills_by_category": {}, "unavailable_toolsets": []}
    console = Console(record=True, width=160)
    with patch.object(cache, "load_banner_data", return_value=stale):
        build_welcome_banner(console, "synthetic", "/synthetic", tools=[],
                             tool_readiness=discovery.gate)
    text = console.export_text()
    assert "synthetic" in text and "connecting" in text
    assert "stale" not in text and "— failed" not in text
    cache.save_banner_data([], None, {"synthetic": []})
    payload = json.loads(next(cache.banner_data_cache_dir().glob("*.json")).read_text())
    assert "mcp_status" not in payload
    assert payload["skills_by_category"] == {"synthetic": []}


def test_native_post_turn_commands_preserve_archive_output_and_exit(tmp_path):
    """A closed turn must not block later command output or native process exit."""
    import importlib.util

    path = Path(__file__).resolve().parents[2] / (
        "specs/session-presentation-verification/startup/pty_probe.py")
    spec = importlib.util.spec_from_file_location("startup_pty_probe", path)
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    result = probe.run(tmp_path, 80, 24, send=True, commands=True)
    assert result["returncode"] == 0


if __name__ == "__main__":
    if sys.argv[1] == "--stdio-server":
        _stdio_server(sys.argv[2])
    elif sys.argv[1] == "--exit-worker":
        _exit_worker(sys.argv[2])
