"""Cleanup failures must retain evidence and must not stop independent cleanup."""
from contextlib import ExitStack
import logging
from types import SimpleNamespace
from unittest.mock import Mock, patch
import subprocess
import threading

import pytest


@pytest.mark.parametrize("failed_stage", ["terminal", "browser", "mcp", "auxiliary", "hook", "memory"])
@pytest.mark.parametrize("error_type", [RuntimeError, KeyboardInterrupt])
def test_exit_cleanup_logs_failure_and_continues_independent_stages(failed_stage, error_type, monkeypatch, caplog):
    """A failed resource release or second interrupt must not strand later resources."""
    import cli

    stages = ["terminal", "browser", "mcp", "auxiliary", "hook", "memory"]
    calls = []
    error = error_type("synthetic cleanup failure")

    def callback(stage):
        def run(*args, **kwargs):
            calls.append(stage)
            if stage == failed_stage:
                raise error
        return run

    monkeypatch.setattr(cli, "_cleanup_done", False)
    monkeypatch.setattr(cli, "_active_agent_ref", SimpleNamespace(
        session_id="synthetic-session", _session_messages=[],
        shutdown_memory_provider=callback("memory"),
    ))
    with ExitStack() as stack:
        for target, stage in [
            ("cli._cleanup_all_terminals", "terminal"),
            ("cli._cleanup_all_browsers", "browser"),
            ("tools.mcp_tool.shutdown_mcp_servers", "mcp"),
            ("agent.auxiliary_client.shutdown_cached_clients", "auxiliary"),
            ("hermes_cli.plugins.invoke_hook", "hook"),
        ]:
            stack.enter_context(patch(target, callback(stage)))
        cli._run_cleanup()
        assert calls == stages
        assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)
        cli._run_cleanup()
        assert calls == stages


@pytest.mark.parametrize("failed_stage", ["remove", "branch"])
def test_failed_worktree_cleanup_preserves_state_and_reports_traceback(failed_stage, monkeypatch, tmp_path, caplog, capsys):
    """Failed git cleanup must preserve retry state and must not claim success."""
    import cli

    info = {"path": str(tmp_path), "branch": "synthetic-branch", "repo_root": str(tmp_path)}
    monkeypatch.setattr(cli, "_active_worktree", info)
    monkeypatch.setattr(cli, "_worktree_has_unpushed_commits", lambda *args, **kwargs: False)
    error = subprocess.CalledProcessError(1, ["git", "synthetic-cleanup"])
    run = Mock(side_effect=[error] if failed_stage == "remove" else [None, error])
    monkeypatch.setattr(subprocess, "run", run)

    cli._cleanup_worktree(info)

    assert cli._active_worktree is info
    assert run.call_count == (1 if failed_stage == "remove" else 2)
    assert all(call.kwargs["check"] for call in run.call_args_list)
    assert "Worktree cleaned up" not in capsys.readouterr().out
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)


def test_voice_cleanup_logs_both_failures_and_finishes_state_reset(monkeypatch, caplog):
    """Recorder failure must not prevent playback cleanup or completion signaling."""
    import cli

    recorder = Mock()
    recorder.shutdown.side_effect = RuntimeError("synthetic recorder failure")
    playback_error = RuntimeError("synthetic playback failure")
    voice = cli.HermesCLI.__new__(cli.HermesCLI)
    voice._voice_lock = threading.Lock()
    voice._voice_recording = False
    voice._voice_recorder = recorder
    voice._voice_mode = voice._voice_tts = voice._voice_continuous = True
    voice._voice_tts_done = threading.Event()
    monkeypatch.setattr(cli, "_cprint", lambda *args: None)

    class ImmediateThread:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(cli.threading, "Thread", ImmediateThread)
    with patch("tools.voice_mode.stop_playback", side_effect=playback_error) as stop:
        voice._disable_voice_mode()
    recorder.shutdown.assert_called_once_with()
    stop.assert_called_once_with()
    assert voice._voice_recorder is None
    assert voice._voice_tts_done.is_set()
    assert voice._voice_mode is False
    assert {record.exc_info[1] for record in caplog.records if record.exc_info} >= {
        recorder.shutdown.side_effect, playback_error,
    }


def test_tui_log_truncation_failure_uses_stderr_without_recursive_logging(monkeypatch, tmp_path, capsys):
    """A broken log cap must report a traceback without re-entering its own emit hook."""
    import cli

    target = tmp_path / "synthetic-tui.log"

    class BrokenStatPath:
        parent = target.parent

        def __fspath__(self):
            return str(target)

        def stat(self):
            raise OSError("synthetic log stat failure")

    monkeypatch.setattr(cli, "_TUI_LOG_PATH", BrokenStatPath())
    monkeypatch.setattr(cli, "_tui_log_installed", False)
    root = logging.getLogger()
    before = list(root.handlers)
    level = root.level
    try:
        cli._install_tui_file_log()
        handler = next(handler for handler in root.handlers if handler not in before)
        record = cli.logger.makeRecord("cli", logging.WARNING, __file__, 0,
                                       "synthetic original message", (), None)
        handler.emit(record)
        stderr = capsys.readouterr().err
        assert "TUI log truncation failed" in stderr
        assert "Traceback" in stderr
        assert "synthetic log stat failure" in stderr
        assert "synthetic original message" in target.read_text()
    finally:
        for handler in list(root.handlers):
            if handler not in before:
                root.removeHandler(handler)
                handler.close()
        root.setLevel(level)


def test_cleanup_handlers_cannot_drop_errors_without_tracebacks():
    """New exit cleanup catches must retain evidence for failures after screen restoration."""
    import ast
    import inspect
    import cli
    import tools.browser_tool as browser
    import tools.terminal_tool as terminal
    import tools.mcp_tool as mcp
    import agent.auxiliary_client as auxiliary

    scopes = []
    cleanup_tokens = ("cleanup", "shutdown", "force_close", "reap_orphaned",
                      "stop_mcp_loop", "stop_cdp_supervisor", "kill_orphaned",
                      "prune_stale_worktrees", "prune_orphaned_branches",
                      "auto_maintenance", "_signal_handler", "_disable_voice_mode")
    for module in (cli, browser, terminal, mcp, auxiliary):
        tree = ast.parse(inspect.getsource(module))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any(token in node.name for token in cleanup_tokens):
                    scopes.append((module.__name__, node))
                if module is cli and node.name == "run":
                    for child in node.body:
                        if isinstance(child, ast.Try) and child.finalbody:
                            scopes.extend((module.__name__, body) for body in child.finalbody)
    failures = []
    for module_name, scope in scopes:
        for handler in ast.walk(scope):
            if not isinstance(handler, ast.ExceptHandler):
                continue
            nodes = [node for child in handler.body for node in ast.walk(child)]
            if any(isinstance(node, ast.Raise) for node in nodes):
                continue
            logs_trace = any(
                isinstance(node, ast.Call) and (
                    isinstance(node.func, ast.Attribute) and node.func.attr == "exception"
                    or any(keyword.arg == "exc_info" and isinstance(keyword.value, ast.Constant)
                           and keyword.value.value is True for keyword in node.keywords)
                ) for node in nodes
            )
            stderr_record = (any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                 and node.func.attr == "makeRecord" for node in nodes)
                             and any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                     and node.func.attr == "exc_info" for node in nodes)
                             and any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                     and node.func.attr == "handle" for node in nodes))
            # traceback.print_exc() keeps the evidence where logging itself
            # is unsafe (the signal handler, #13710).
            prints_trace = any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                               and node.func.attr == "print_exc" for node in nodes)
            if not (logs_trace or stderr_record or prints_trace):
                failures.append((module_name, handler.lineno))
    assert not failures, f"Cleanup loses error tracebacks at {sorted(set(failures))}"


@pytest.mark.parametrize("failed_query", [0, 1, 2])
def test_orphan_pruning_query_failure_preserves_branches(failed_query, monkeypatch, caplog):
    """Incomplete branch ownership data must stop deletion and retain a traceback."""
    import cli

    error = subprocess.CalledProcessError(1, ["git", "synthetic-query"])
    success = SimpleNamespace(returncode=0, stdout="pr-synthetic\n")
    responses = [success] * failed_query + [error]
    run = Mock(side_effect=responses)
    monkeypatch.setattr(subprocess, "run", run)
    cli._prune_orphaned_branches("/synthetic-repository")
    assert run.call_count == failed_query + 1
    assert all(call.kwargs["check"] for call in run.call_args_list)
    assert not any("-D" in call.args[0] for call in run.call_args_list)
    assert any(record.exc_info and record.exc_info[1] is error for record in caplog.records)
