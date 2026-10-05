"""Preview worker EH + call_from_thread re-mount guard tests.

Spec: /home/xush/.hermes/2026-05-12-preview-worker-eh-spec.md
Covers: LIFE-H3, LIFE-M5
"""
from __future__ import annotations

import ast
import types
from unittest.mock import MagicMock, patch

import pytest


# ── LIFE-H3 — _load_preview exception coverage ───────────────────────────────

class TestLoadPreviewExceptionCoverage:
    """Call _load_preview via a synchronous shim that bypasses the @work decorator."""

    def _run_sync(self, abs_path: str, patch_target=None, patch_raises=None, patch_open_raises=None):
        """
        Invoke the _load_preview body synchronously by calling the underlying
        function with a fake self (stub) and patching as requested.

        Returns (stub, log_mock) so callers can assert on post_message / _log calls.
        """
        from hermes_cli.tui import preview_panel as _mod
        from hermes_cli.tui.preview_panel import PreviewPanel

        # Stub needs PlainReady / PreviewReady so `self.PlainReady(...)` works
        stub = types.SimpleNamespace()
        stub.PlainReady = PreviewPanel.PlainReady
        stub.PreviewReady = PreviewPanel.PreviewReady
        # Simulate a non-cancelled worker
        fake_worker = types.SimpleNamespace(is_cancelled=False)

        posted_messages = []
        stub.post_message = MagicMock(side_effect=posted_messages.append)

        with patch.object(_mod, "_log") as mock_log, \
             patch("hermes_cli.tui.preview_panel.get_current_worker", return_value=fake_worker):

            if patch_target == "Path" and patch_raises:
                with patch("hermes_cli.tui.preview_panel.Path", side_effect=patch_raises):
                    # Call the underlying function directly (unwrap @work)
                    _mod.PreviewPanel._load_preview.__wrapped__(stub, abs_path)
            elif patch_target == "sorted" and patch_raises:
                with patch("builtins.sorted", side_effect=patch_raises):
                    _mod.PreviewPanel._load_preview.__wrapped__(stub, abs_path)
            elif patch_open_raises:
                fake_path_inst = MagicMock()
                fake_path_inst.is_dir.return_value = False
                fake_path_inst.stat.return_value = types.SimpleNamespace(st_size=10)
                fake_path_inst.open.side_effect = patch_open_raises
                fake_path_cls = MagicMock(return_value=fake_path_inst)

                with patch("hermes_cli.tui.preview_panel.Path", fake_path_cls):
                    _mod.PreviewPanel._load_preview.__wrapped__(stub, abs_path)
            else:
                _mod.PreviewPanel._load_preview.__wrapped__(stub, abs_path)

        return stub, mock_log, posted_messages

    def test_load_preview_value_error_logged(self):
        """ValueError (e.g. NUL in path) hits outer handler: logs exception + PlainReady with 'preview crashed'."""
        stub, mock_log, messages = self._run_sync(
            "bad\x00path",
            patch_target="Path",
            patch_raises=ValueError("embedded null byte"),
        )
        assert mock_log.exception.called, "expected _log.exception to be called"
        assert len(messages) == 1
        msg = messages[0]
        from hermes_cli.tui.preview_panel import PreviewPanel
        assert isinstance(msg, PreviewPanel.PlainReady)
        assert "preview crashed" in msg.text

    def test_load_preview_type_error_logged(self):
        """TypeError (e.g. sort comparator failure) hits outer handler: logs exception + PlainReady with 'preview crashed'."""
        import os
        # Use a real path that is a directory so sorted() is actually called
        stub, mock_log, messages = self._run_sync(
            "/tmp",
            patch_target="sorted",
            patch_raises=TypeError("not comparable"),
        )
        assert mock_log.exception.called, "expected _log.exception to be called"
        assert len(messages) == 1
        from hermes_cli.tui.preview_panel import PreviewPanel
        assert isinstance(messages[0], PreviewPanel.PlainReady)
        assert "preview crashed" in messages[0].text

    def test_load_preview_oserror_uses_existing_error_path(self):
        """OSError from file open goes through inner handler: specific message, _log.exception NOT called."""
        stub, mock_log, messages = self._run_sync(
            "/tmp/nonexistent_file_for_test_12345.txt",
            patch_open_raises=OSError("disk full"),
        )
        assert not mock_log.exception.called, "_log.exception must NOT be called for OSError"
        assert len(messages) == 1
        from hermes_cli.tui.preview_panel import PreviewPanel
        assert isinstance(messages[0], PreviewPanel.PlainReady)
        assert "cannot read: disk full" in messages[0].text

    def test_load_preview_crash_surfaces_user_message(self):
        """Any unexpected exception produces exactly '(preview crashed — see log)'."""
        stub, mock_log, messages = self._run_sync(
            "/tmp/whatever",
            patch_target="Path",
            patch_raises=RuntimeError("boom"),
        )
        assert mock_log.exception.called
        assert len(messages) == 1
        from hermes_cli.tui.preview_panel import PreviewPanel
        msg = messages[0]
        assert isinstance(msg, PreviewPanel.PlainReady)
        assert msg.text == "(preview crashed — see log)"


# ── LIFE-M5 — call_from_thread re-mount guards ───────────────────────────────

class TestCallFromThreadRemountGuards:

    def _make_stub(self, *, is_mounted: bool) -> types.SimpleNamespace:
        stub = types.SimpleNamespace()
        stub.is_mounted = is_mounted
        stub.query_one = MagicMock()
        stub._sessions = []
        # _render_rows calls self._render_rows internally after mutating _sessions
        # when is_mounted is False we should never reach that point
        return stub

    def test_render_rows_returns_when_unmounted(self):
        """_render_rows must return before any query_one call when is_mounted is False."""
        from hermes_cli.tui.overlays._legacy import SessionOverlay
        stub = self._make_stub(is_mounted=False)
        SessionOverlay._render_rows(stub, [])
        stub.query_one.assert_not_called()

    def test_populate_model_list_returns_when_unmounted(self):
        """_populate_model_list must return before any query_one call when is_mounted is False."""
        from hermes_cli.tui.overlays.config import ConfigOverlay
        stub = self._make_stub(is_mounted=False)
        stub._model_cache = {}
        stub.workers = []
        stub.run_worker = MagicMock()
        stub._browsed_provider = None
        ConfigOverlay._populate_model_list(stub, "openai", "gpt-4o")
        stub.query_one.assert_not_called()

    def test_after_delete_failure_returns_when_unmounted(self):
        """_after_delete_failure must return before any query_one call when is_mounted is False."""
        from hermes_cli.tui.overlays._legacy import SessionOverlay
        stub = self._make_stub(is_mounted=False)
        SessionOverlay._after_delete_failure(stub, {}, 0)
        stub.query_one.assert_not_called()

    def test_remount_guard_pattern_applied_to_all_call_from_thread_callbacks(self):
        """AST gate: first statement of each callback must be 'if not self.is_mounted: return'."""
        import inspect
        import textwrap
        from hermes_cli.tui.overlays import _legacy, config
        from hermes_cli.tui.overlays._legacy import SessionOverlay
        from hermes_cli.tui.overlays.config import ConfigOverlay

        targets = [
            (SessionOverlay._render_rows, "_render_rows"),
            (SessionOverlay._after_delete_failure, "_after_delete_failure"),
            (ConfigOverlay._populate_model_list, "_populate_model_list"),
        ]

        for method, name in targets:
            src = textwrap.dedent(inspect.getsource(method))
            tree = ast.parse(src)
            # Find the function body (may be wrapped by decorators)
            func_def = None
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == name:
                    func_def = node
                    break
            assert func_def is not None, f"could not find FunctionDef for {name}"

            # Skip docstring (Expr(Constant)) if present
            body = func_def.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                body = body[1:]

            first_stmt = body[0]
            assert isinstance(first_stmt, ast.If), (
                f"{name}: first statement must be an If node, got {type(first_stmt).__name__}"
            )
            # Test: UnaryOp(Not, Attribute(self, "is_mounted"))
            test = first_stmt.test
            assert isinstance(test, ast.UnaryOp), (
                f"{name}: if condition must be UnaryOp, got {type(test).__name__}"
            )
            assert isinstance(test.op, ast.Not), (
                f"{name}: UnaryOp operator must be Not"
            )
            assert isinstance(test.operand, ast.Attribute), (
                f"{name}: operand must be Attribute"
            )
            assert test.operand.attr == "is_mounted", (
                f"{name}: attribute must be 'is_mounted', got {test.operand.attr!r}"
            )
            # Body: single Return
            assert len(first_stmt.body) == 1, (
                f"{name}: if body must have exactly 1 statement"
            )
            assert isinstance(first_stmt.body[0], ast.Return), (
                f"{name}: if body must be a Return"
            )
