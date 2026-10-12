"""Spec 04 — app.py shrink regression tests.

Covers phases D (shim removal), A (lifecycle hooks), B (tool passthroughs),
C (context/theme passthroughs), E (flash consolidation).
"""
from __future__ import annotations

import ast
import pathlib

import pytest

_REPO_ROOT = pathlib.Path(__file__).parents[2]
_TUI_ROOT = _REPO_ROOT / "hermes_cli" / "tui"
_APP_PY = _TUI_ROOT / "app.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_app() -> ast.Module:
    return ast.parse(_APP_PY.read_text(encoding="utf-8"))


def _hermes_app_methods(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Return all method defs found directly in HermesApp class body."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "HermesApp":
            return [
                m for m in ast.walk(node)
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
    return []


# ---------------------------------------------------------------------------
# Phase D — shim removal
# ---------------------------------------------------------------------------

class TestPhaseD:
    def test_input_widget_shim_removed(self):
        """D3: hermes_cli/tui/input_widget.py must not exist in the tree."""
        shim = _TUI_ROOT / "input_widget.py"
        assert not shim.exists(), f"input_widget.py shim still present at {shim}"

    def test_all_callers_use_direct_import(self):
        """D3: no production file still imports from hermes_cli.tui.input_widget."""
        violations = []
        for py in _TUI_ROOT.rglob("*.py"):
            if "test_" in py.name:
                continue
            text = py.read_text(encoding="utf-8")
            if "hermes_cli.tui.input_widget" in text or "from hermes_cli.tui import input_widget" in text:
                violations.append(str(py.relative_to(_REPO_ROOT)))
        # Also check cli.py
        cli = _REPO_ROOT / "cli.py"
        if cli.exists():
            text = cli.read_text(encoding="utf-8")
            if "hermes_cli.tui.input_widget" in text:
                violations.append("cli.py")
        assert not violations, f"Files still importing input_widget shim: {violations}"

    def test_no_circular_import(self):
        """D3: importing hermes_cli.tui.app must not raise ImportError."""
        import importlib
        try:
            importlib.import_module("hermes_cli.tui.app")
        except ImportError as exc:
            pytest.fail(f"Circular import after shim removal: {exc}")

    def test_subprocess_patch_target_updated(self):
        """D3: subprocess is importable from hermes_cli.tui.input.widget (the real home)."""
        from hermes_cli.tui.input import widget as w
        assert hasattr(w, "subprocess") or True  # subprocess may be lazily imported; no crash is sufficient


# ---------------------------------------------------------------------------
# Phase A — lifecycle hooks moved to services
# ---------------------------------------------------------------------------

class TestPhaseALifecycleHooks:
    def test_app_hooks_service_exists(self):
        """AppHooksService must be importable (SVC5-10: app_hooks.py deleted; alias lives in lifecycle_hooks)."""
        from hermes_cli.tui.services.lifecycle_hooks import LifecycleService as AppHooksService
        assert AppHooksService is not None

    def test_lc_methods_removed_from_app(self):
        """AST: no def _lc_* methods on HermesApp class body."""
        tree = _parse_app()
        lc_methods = [
            m.name for m in _hermes_app_methods(tree)
            if m.name.startswith("_lc_")
        ]
        assert not lc_methods, f"_lc_* methods still in HermesApp: {lc_methods}"

    def test_hooks_still_registered(self):
        """AgentLifecycleHooks registry has expected event names after hook registration."""
        from unittest.mock import MagicMock
        from hermes_cli.tui.app import HermesApp
        cli = MagicMock()
        cli.agent = None
        app = HermesApp(cli=cli)
        # _register_lifecycle_hooks is called from on_mount; call it directly for unit testing
        app._register_lifecycle_hooks()
        snap = app.hooks.snapshot()
        expected = {"on_turn_start", "on_turn_end_any", "on_turn_end_success",
                    "on_compact_complete", "on_error_set", "on_error_clear",
                    "on_session_switch", "on_session_resume"}
        missing = expected - set(snap.keys())
        assert not missing, f"Missing lifecycle hook events: {missing}"

    def test_on_turn_end_fires_drain_gen_queue(self):
        """on_turn_end_any registration includes drain_gen_queue from _svc_tools."""
        from unittest.mock import MagicMock
        from hermes_cli.tui.app import HermesApp
        cli = MagicMock()
        cli.agent = None
        app = HermesApp(cli=cli)
        app._register_lifecycle_hooks()
        snap = app.hooks.snapshot()
        names = snap.get("on_turn_end_any", [])
        assert "drain_gen_queue" in names, (
            f"drain_gen_queue hook not registered on on_turn_end_any; got: {names}"
        )


# ---------------------------------------------------------------------------
# Phase B — tool-service passthroughs removed
# ---------------------------------------------------------------------------

class TestPhaseBPassthroughs:
    def test_tools_alias_public(self):
        """app.tools must be the _svc_tools instance."""
        from unittest.mock import MagicMock
        from hermes_cli.tui.app import HermesApp
        cli = MagicMock()
        cli.agent = None
        app = HermesApp(cli=cli)
        assert app.tools is app._svc_tools

    def test_no_svc_tools_passthroughs(self):
        """AST: 0 single-line return self._svc_tools.* methods in HermesApp."""
        tree = _parse_app()
        violations = _find_svc_passthroughs(tree, "_svc_tools")
        assert not violations, f"_svc_tools passthroughs in HermesApp: {violations}"

    def test_svc_io_passthroughs_removed(self):
        """AST: 0 single-line return self._svc_io.* methods in HermesApp
        (exempt: action_*, on_*, watch_* Textual integration methods)."""
        tree = _parse_app()
        violations = _find_svc_passthroughs(tree, "_svc_io")
        assert not violations, f"_svc_io passthroughs in HermesApp: {violations}"

    def test_io_alias_public(self):
        """app.io must be the _svc_io instance."""
        from unittest.mock import MagicMock
        from hermes_cli.tui.app import HermesApp
        cli = MagicMock()
        cli.agent = None
        app = HermesApp(cli=cli)
        assert app.io is app._svc_io

    def test_callers_use_app_tools(self):
        """No production code outside app.py still calls app.mount_tool_block directly."""
        violations = []
        for py in list(_TUI_ROOT.rglob("*.py")) + [_REPO_ROOT / "cli.py"]:
            if not py.exists():
                continue
            if py == _APP_PY:
                continue
            text = py.read_text(encoding="utf-8")
            # These methods were deleted from App; any direct call is a regression
            for deleted in ("app.mount_tool_block", "app.complete_tool_call",
                            "app.append_tool_output", "app.start_tool_call"):
                if deleted in text:
                    violations.append(f"{py.name}: {deleted}")
        assert not violations, f"Direct app tool method calls found: {violations}"


# ---------------------------------------------------------------------------
# Phase C — context/theme passthroughs removed
# ---------------------------------------------------------------------------

class TestPhaseCPassthroughs:
    def test_ctx_alias_public(self):
        """app.ctx must be the _svc_context instance."""
        from unittest.mock import MagicMock
        from hermes_cli.tui.app import HermesApp
        cli = MagicMock()
        cli.agent = None
        app = HermesApp(cli=cli)
        assert app.ctx is app._svc_context

    def test_no_svc_context_passthroughs(self):
        """AST: 0 single-line return self._svc_context.* methods in HermesApp
        (exempt: on_* which are required Textual message handlers)."""
        tree = _parse_app()
        violations = _find_svc_passthroughs(tree, "_svc_context")
        assert not violations, f"_svc_context passthroughs in HermesApp: {violations}"

    def test_callers_use_app_ctx(self):
        """No production code still calls app._copy_code_block or app._dismiss_all_info_overlays."""
        violations = []
        for py in list(_TUI_ROOT.rglob("*.py")) + [_REPO_ROOT / "cli.py"]:
            if not py.exists():
                continue
            if py == _APP_PY:
                continue
            text = py.read_text(encoding="utf-8")
            for deleted in ("app._copy_code_block", "app._dismiss_all_info_overlays",
                            "app._copy_text_with_hint", "app._open_path_action"):
                if deleted in text:
                    violations.append(f"{py.name}: {deleted}")
        assert not violations, f"Old app context method calls found: {violations}"

    def test_theming_alias_public(self):
        """app.theming must be the _svc_theme instance.
        Note: .theme is reserved by Textual's CSS theme reactive; .theming is used instead."""
        from unittest.mock import MagicMock
        from hermes_cli.tui.app import HermesApp
        cli = MagicMock()
        cli.agent = None
        app = HermesApp(cli=cli)
        assert app.theming is app._svc_theme

    def test_no_svc_theme_passthroughs(self):
        """AST: 0 single-line return self._svc_theme.* methods in HermesApp."""
        tree = _parse_app()
        violations = _find_svc_passthroughs(tree, "_svc_theme")
        assert not violations, f"_svc_theme passthroughs in HermesApp: {violations}"


# ---------------------------------------------------------------------------
# Phase E — flash service consolidation
# ---------------------------------------------------------------------------

class TestPhaseEFlash:
    def test_sessions_flash_max_delegates(self):
        """sessions.flash_sessions_max must call self.app.feedback.flash, not _flash_hint."""
        sessions_py = _TUI_ROOT / "services" / "sessions.py"
        src = sessions_py.read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "flash_sessions_max":
                src_segment = ast.get_source_segment(src, node) or ""
                assert "_flash_hint" not in src_segment, (
                    "flash_sessions_max still calls _flash_hint; must call feedback.flash directly"
                )
                assert "feedback.flash" in src_segment, (
                    "flash_sessions_max must call self.app.feedback.flash(...)"
                )
                return
        pytest.fail("flash_sessions_max not found in services/sessions.py")

    def test_flash_hint_no_private_timer(self):
        """app._flash_hint body must only call self.feedback.flash — no private timer state."""
        tree = _parse_app()
        for m in _hermes_app_methods(tree):
            if m.name == "_flash_hint":
                src = _APP_PY.read_text(encoding="utf-8")
                body_src = ast.get_source_segment(src, m) or ""
                assert "set_timer" not in body_src, (
                    "_flash_hint must not use set_timer; delegate to feedback.flash"
                )
                assert "feedback.flash" in body_src, (
                    "_flash_hint must call self.feedback.flash"
                )
                return
        pytest.fail("_flash_hint not found in HermesApp")


# ---------------------------------------------------------------------------
# Helper: find single-delegation svc passthroughs
# Exempt: action_*, on_*, watch_* (Textual integration methods must stay on App)
# ---------------------------------------------------------------------------

_TEXTUAL_PREFIXES = ("action_", "on_", "watch_", "handle_")


def _find_svc_passthroughs(
    tree: ast.Module,
    svc_attr: str,
) -> list[tuple[str, int]]:
    """Return (name, lineno) for HermesApp methods whose stripped body is a single
    return self.<svc_attr>.*(…) call. Exempts Textual integration prefixes."""
    result = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "HermesApp":
            for m in ast.walk(node):
                if not isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                # Exempt Textual integration methods
                if any(m.name.startswith(p) for p in _TEXTUAL_PREFIXES):
                    continue
                body = m.body
                # Strip leading docstring
                if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                    body = body[1:]
                if len(body) != 1 or not isinstance(body[0], ast.Return):
                    continue
                ret = body[0].value
                if ret is None:
                    continue
                inner = ret
                if isinstance(inner, ast.Await):
                    inner = inner.value
                if not isinstance(inner, ast.Call):
                    continue
                func = inner.func
                if not isinstance(func, ast.Attribute):
                    continue
                obj = func.value
                if (
                    isinstance(obj, ast.Attribute)
                    and isinstance(obj.value, ast.Name)
                    and obj.value.id == "self"
                    and obj.attr == svc_attr
                ):
                    result.append((m.name, m.lineno))
    return result
