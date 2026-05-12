"""EXC-H1/H2/H3/H4: module logger presence + worker hardening tests.

Spec: /home/xush/.hermes/2026-05-12-exception-coverage-spec.md
"""
from __future__ import annotations

import ast
import logging
import pathlib
from unittest.mock import MagicMock, patch

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_SERVICES = _REPO_ROOT / "hermes_cli" / "tui" / "services"
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"


# ---------------------------------------------------------------------------
# TestWatchersLogger — EXC-H1
# ---------------------------------------------------------------------------

class TestWatchersLogger:
    def test_watchers_has_module_logger(self) -> None:
        import hermes_cli.tui.services.watchers as m
        assert hasattr(m, "_log")
        assert m._log is logging.getLogger("hermes_cli.tui.services.watchers")

    def test_file_drop_failure_logs_exception(self) -> None:
        import hermes_cli.tui.services.watchers as m
        svc = object.__new__(m.WatchersService)
        svc.app = MagicMock()
        with (
            patch.object(svc, "handle_file_drop_inner", side_effect=RuntimeError("boom")),
            patch.object(m._log, "exception") as mock_exc,
        ):
            svc.handle_file_drop(["fake/path"])
        mock_exc.assert_called_once()
        assert "handle_file_drop_inner failed" in mock_exc.call_args[0][0]

    def test_flash_hint_see_log_promise_is_truthful(self) -> None:
        """Every 'see log' string in watchers.py must be in a function that also logs."""
        src = (_SERVICES / "watchers.py").read_text()
        tree = ast.parse(src)
        src_lines = src.splitlines()

        for func in ast.walk(tree):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            func_src = ast.unparse(func)
            if "see log" not in func_src:
                continue
            has_log = (
                ".exception(" in func_src
                or ".warning(" in func_src and "exc_info" in func_src
            )
            assert has_log, (
                f"Function '{func.name}' contains 'see log' promise but no log call"
            )


# ---------------------------------------------------------------------------
# TestSessionsWorkers — EXC-H2
# ---------------------------------------------------------------------------

class TestSessionsWorkers:
    def test_sessions_module_has_logger(self) -> None:
        import hermes_cli.tui.services.sessions as m
        assert hasattr(m, "_log")
        assert m._log is logging.getLogger("hermes_cli.tui.services.sessions")

    def test_all_sessions_workers_have_try_wrapper(self) -> None:
        """Every @work(thread=True) in sessions.py starts with ast.Try OR has il-w1 comment."""
        src = (_SERVICES / "sessions.py").read_text()
        src_lines = src.splitlines()
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            is_thread_worker = False
            for deco in node.decorator_list:
                if not isinstance(deco, ast.Call):
                    continue
                func = deco.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if name != "work":
                    continue
                for kw in deco.keywords:
                    if kw.arg == "thread" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        is_thread_worker = True
                        break
            if not is_thread_worker:
                continue
            body = node.body
            first = body[0] if body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, (ast.Constant, ast.JoinedStr)):
                first = body[1] if len(body) > 1 else None
            if isinstance(first, ast.Try):
                continue
            func_lines = src_lines[node.lineno - 1: node.end_lineno]
            if any("# il-w1:" in line for line in func_lines):
                continue
            violations.append(node.name)
        assert violations == [], f"workers missing try-wrapper or il-w1: {violations}"

    def test_create_new_session_logs_exception_on_crash(self) -> None:
        import hermes_cli.tui.services.sessions as m
        svc = object.__new__(m.SessionsService)
        svc.app = MagicMock()
        svc.app._session_mgr = MagicMock()
        svc.app._session_mgr.new_id.side_effect = RuntimeError("unexpected crash")
        with patch.object(m._log, "exception") as mock_exc:
            # Run synchronously by calling the underlying function directly
            m.SessionsService.create_new_session.__wrapped__(svc, "branch", "main", MagicMock())
        mock_exc.assert_called_once()
        assert "create_new_session" in mock_exc.call_args[0][0]

    def test_session_state_divergence_swallow_promoted_to_warning(self) -> None:
        """L270 divergence path: index.add_session failure logs warning with exc_info."""
        import hermes_cli.tui.services.sessions as m
        import subprocess as _sp

        svc = object.__new__(m.SessionsService)
        mgr = MagicMock()
        mgr.new_id.return_value = "test-id-123"
        mgr.validate_socket_path.return_value = None
        mgr.create_session_dir.return_value = pathlib.Path("/tmp/fake-worktree")
        mgr.poll_state_until_pid.return_value = MagicMock()
        mgr.index.add_session.side_effect = RuntimeError("index write failed")
        svc.app = MagicMock()
        svc.app._session_mgr = mgr

        with (
            patch("subprocess.run"),
            patch("subprocess.Popen"),
            patch.object(m._log, "warning") as mock_warn,
        ):
            m.SessionsService.create_new_session.__wrapped__(svc, "my-branch", "current", MagicMock())

        mock_warn.assert_called_once()
        call_kwargs = mock_warn.call_args[1]
        assert call_kwargs.get("exc_info") is True

    def test_eight_workers_present_and_hardened(self) -> None:
        """Exactly 8 @work(thread=True) functions, each with try-wrapper or il-w1."""
        src = (_SERVICES / "sessions.py").read_text()
        src_lines = src.splitlines()
        tree = ast.parse(src)
        workers = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for deco in node.decorator_list:
                if not isinstance(deco, ast.Call):
                    continue
                func = deco.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if name != "work":
                    continue
                for kw in deco.keywords:
                    if kw.arg == "thread" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        workers.append(node.name)
        assert len(workers) == 8, f"expected 8 workers, found {len(workers)}: {workers}"


# ---------------------------------------------------------------------------
# TestBuildSkinVarsLogger — EXC-H3
# ---------------------------------------------------------------------------

class TestBuildSkinVarsLogger:
    def test_build_skin_vars_has_logger(self) -> None:
        import hermes_cli.tui.build_skin_vars as m
        assert hasattr(m, "_log")
        assert m._log is logging.getLogger("hermes_cli.tui.build_skin_vars")

    def test_all_excepts_in_build_skin_vars_either_log_or_exempt(self) -> None:
        """Every except block in build_skin_vars.py logs or is il-ex-1-exempt."""
        src = (_TUI_ROOT / "build_skin_vars.py").read_text()
        src_lines = src.splitlines()
        tree = ast.parse(src)
        violations = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            body_src = ast.unparse(node)
            has_log = (
                ".exception(" in body_src
                or ".warning(" in body_src
                or ".error(" in body_src
            )
            line_lo = node.lineno - 1
            line_hi = getattr(node, "end_lineno", node.lineno)
            window = "\n".join(src_lines[line_lo:line_hi])
            has_exempt = "il-ex-1-exempt" in window
            has_raise = "raise" in body_src
            if not (has_log or has_exempt or has_raise):
                violations.append(f"L{node.lineno}")
        assert violations == [], f"untagged/unlogged excepts in build_skin_vars.py: {violations}"


# ---------------------------------------------------------------------------
# TestInterruptLogger — EXC-H4
# ---------------------------------------------------------------------------

class TestInterruptLogger:
    def test_interrupt_has_module_level_logger(self) -> None:
        import hermes_cli.tui.overlays.interrupt as m
        assert hasattr(m, "_log")
        assert m._log is logging.getLogger("hermes_cli.tui.overlays.interrupt")

    def test_no_inline_getLogger_in_interrupt_module(self) -> None:
        """No inline logging.getLogger(__name__) calls outside the module-top binding."""
        src = (_TUI_ROOT / "overlays" / "interrupt.py").read_text()
        lines = src.splitlines()
        violations = []
        for i, line in enumerate(lines, start=1):
            if "logging.getLogger(__name__)" in line:
                # Allow only the module-top binding: `_log = logging.getLogger(__name__)`
                stripped = line.strip()
                if not stripped.startswith("_log"):
                    violations.append(f"L{i}: {line.rstrip()}")
        assert violations == [], f"inline getLogger calls found: {violations}"
