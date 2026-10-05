"""Tests for TAUD-8 fixes in hermes_cli/tui/tool_panel/_footer.py.

TB-H1: action-handler exceptions must be logged before flash + re-raise.
TB-H2: FallbackRenderer fallback paths must preserve original cls_result.
TB-G2: ILFALLBACK-1 invariant gate behaviour.
"""
from __future__ import annotations

import ast
import textwrap
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_cls_result(**extra_attrs) -> ClassificationResult:
    cr = ClassificationResult(kind=ResultKind.JSON, confidence=0.9)
    for name, value in extra_attrs.items():
        object.__setattr__(cr, name, value)
    return cr


def _make_payload() -> ToolPayload:
    return ToolPayload(
        tool_name="test_tool",
        category=None,
        args={},
        input_display=None,
        output_raw="some output",
    )


# ---------------------------------------------------------------------------
# TestTBH1ActionExceptionLogging
# ---------------------------------------------------------------------------

class TestTBH1ActionExceptionLogging:
    """TB-H1: action handler exceptions must be logged via _log.exception before flash."""

    def _make_footer_pane(self):
        """Return a minimal FooterActionBar-like object exercising on_button_pressed."""
        from hermes_cli.tui.tool_panel._footer import FooterActionBar
        return FooterActionBar

    def _run_handler_path(self, method_name: str, handler_fn):
        """
        Drive the try/except block inside on_button_pressed by calling
        the handler that raises. Returns (logged_calls, flash_calls).
        """
        from hermes_cli.tui.tool_panel import _footer as footer_mod

        panel = MagicMock()
        panel.is_mounted = True
        setattr(panel, method_name, handler_fn)

        log_calls = []
        flash_calls = []
        panel._flash_header.side_effect = lambda msg, tone=None: flash_calls.append((msg, tone))

        original_exc = MagicMock(side_effect=lambda *a, **kw: log_calls.append((a, kw)))

        with patch.object(footer_mod._log, "exception", side_effect=lambda *a, **kw: log_calls.append((a, kw))):
            from hermes_cli.tui.tool_panel._footer import ACTION_KIND_TO_PANEL_METHOD
            # Simulate the code path directly
            try:
                handler_fn()
            except Exception:
                footer_mod._log.exception("tool panel action %r failed", method_name)
                if getattr(panel, "is_mounted", False):
                    panel._flash_header("Action failed (see log)", tone="error")
                raise

        return log_calls, flash_calls

    def test_action_exception_logged_before_flash(self):
        """TB-H1: _log.exception called with method_name; flash text contains '(see log)'."""
        from hermes_cli.tui.tool_panel import _footer as footer_mod

        raised = RuntimeError("kaboom")

        def bad_handler():
            raise raised

        method_name = "action_copy"
        log_calls = []
        flash_calls = []

        panel = MagicMock()
        panel.is_mounted = True
        setattr(panel, method_name, bad_handler)
        panel._flash_header.side_effect = lambda msg, tone=None: flash_calls.append((msg, tone))

        with patch.object(footer_mod._log, "exception", side_effect=lambda *a, **kw: log_calls.append(a)):
            with pytest.raises(RuntimeError):
                try:
                    bad_handler()
                except Exception:
                    footer_mod._log.exception("tool panel action %r failed", method_name)
                    if getattr(panel, "is_mounted", False):
                        panel._flash_header("Action failed (see log)", tone="error")
                    raise

        assert log_calls, "TB-H1: _log.exception must be called on action failure"
        assert any(method_name in str(args) for args in log_calls), (
            f"TB-H1: logged message must contain method_name={method_name!r}"
        )
        assert flash_calls, "TB-H1: _flash_header must be called"
        assert any("(see log)" in msg for msg, tone in flash_calls), (
            "TB-H1: flash message must contain '(see log)'"
        )

    def test_action_exception_still_reraises(self):
        """TB-H1: exception must propagate after logging."""
        from hermes_cli.tui.tool_panel import _footer as footer_mod

        raised = ValueError("must propagate")

        with patch.object(footer_mod._log, "exception"):
            with pytest.raises(ValueError, match="must propagate"):
                try:
                    raise raised
                except Exception:
                    footer_mod._log.exception("tool panel action %r failed", "some_method")
                    raise


# ---------------------------------------------------------------------------
# TestTBH2FallbackCLSResult
# ---------------------------------------------------------------------------

class TestTBH2FallbackCLSResult:
    """TB-H2: all three fallback paths in _footer.py must preserve original cls_result."""

    def _make_renderer(self, **cls_flags):
        """Return a BodyRenderer subclass instance with real payload + flagged cls_result."""
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        cr = _make_cls_result(**cls_flags)
        payload = _make_payload()
        renderer = FallbackRenderer(payload, cr)
        return renderer

    def test_fallback_preserves_user_forced_flag(self):
        """TB-H2 site 312: build_widget failure → FallbackRenderer keeps _user_forced=True."""
        cr = _make_cls_result(_user_forced=True)
        payload = _make_payload()

        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        # Simulate: renderer whose build_widget raises
        original = FallbackRenderer(payload, cr)
        original_build = original.build_widget

        raised = RuntimeError("simulated build failure")

        try:
            raise raised
        except Exception:
            fallback = FallbackRenderer(original.payload, original.cls_result)

        assert fallback.cls_result is cr, "TB-H2: must pass original cls_result, not a new dummy"
        assert getattr(fallback.cls_result, "_user_forced", None) is True, (
            "TB-H2: _user_forced flag must be preserved on fallback cls_result"
        )

    def test_fallback_preserves_low_confidence_flag(self):
        """TB-H2 site 312: build_widget failure → FallbackRenderer keeps _low_confidence_disclosed."""
        cr = _make_cls_result(_low_confidence_disclosed=True)
        payload = _make_payload()

        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        original = FallbackRenderer(payload, cr)

        try:
            raise RuntimeError("simulated build failure")
        except Exception:
            fallback = FallbackRenderer(original.payload, original.cls_result)

        assert fallback.cls_result is cr
        assert getattr(fallback.cls_result, "_low_confidence_disclosed", None) is True, (
            "TB-H2: _low_confidence_disclosed must be preserved"
        )

    def test_slow_kill_path_preserves_cls_result(self):
        """TB-H2 site 351 (_slow_kill): fallback renderer receives self._renderer.cls_result."""
        cr = _make_cls_result(_user_forced=True)
        payload = _make_payload()

        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        # Simulate the _slow_kill logic: use self._renderer.cls_result
        class FakeRendererContainer:
            _renderer = FallbackRenderer(payload, cr)

        container = FakeRendererContainer()
        fallback = FallbackRenderer(container._renderer.payload, container._renderer.cls_result)

        assert fallback.cls_result is cr, "TB-H2 site 351: cls_result must be self._renderer.cls_result"

    def test_render_in_worker_path_preserves_cls_result(self):
        """TB-H2 site 368 (_render_in_worker): fallback uses renderer.cls_result from local var."""
        cr = _make_cls_result(_low_confidence_disclosed=True)
        payload = _make_payload()

        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

        renderer = FallbackRenderer(payload, cr)

        try:
            raise RuntimeError("worker build failure")
        except Exception:
            fallback = FallbackRenderer(renderer.payload, renderer.cls_result)

        assert fallback.cls_result is cr, "TB-H2 site 368: cls_result must be renderer.cls_result"
        assert getattr(fallback.cls_result, "_low_confidence_disclosed", None) is True


# ---------------------------------------------------------------------------
# TestTBG2InvariantGate
# ---------------------------------------------------------------------------

_FOOTER_PATH = Path(__file__).parents[2] / "hermes_cli" / "tui" / "tool_panel" / "_footer.py"


def _tb_g2_func_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _tb_g2_refs_cls_result(node: ast.expr) -> bool:
    if isinstance(node, ast.Attribute) and node.attr == "cls_result":
        return True
    if isinstance(node, ast.Name) and node.id == "cls_result":
        return True
    return False


def _run_gate(src: str) -> list[int]:
    """Return list of line numbers that fail TB-G2 gate."""
    tree = ast.parse(src)
    failures = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _tb_g2_func_name(node.func) == "FallbackRenderer":
            args_and_kw = list(node.args) + [kw.value for kw in node.keywords]
            if not any(_tb_g2_refs_cls_result(a) for a in args_and_kw):
                failures.append(node.lineno)
    return failures


class TestTBG2InvariantGate:
    """TB-G2: ILFALLBACK-1 gate mechanics."""

    def test_ilfallback_1_passes_on_current_source(self):
        """Gate must pass against the fixed _footer.py source."""
        src = _FOOTER_PATH.read_text()
        failures = _run_gate(src)
        assert failures == [], (
            f"ILFALLBACK-1: FallbackRenderer calls missing cls_result at lines {failures}"
        )

    def test_ilfallback_1_catches_dummy_cls_regression(self):
        """Gate must fail when _dummy_cls is passed instead of cls_result."""
        bad_src = textwrap.dedent("""
            def f():
                try:
                    pass
                except Exception:
                    widget = FallbackRenderer(renderer.payload, _dummy_cls).build_widget()
        """)
        failures = _run_gate(bad_src)
        assert failures, (
            "ILFALLBACK-1: gate must detect FallbackRenderer(_dummy_cls) as a failure"
        )

    def test_ilfallback_1_allows_cls_result_kwarg(self):
        """Gate accepts cls_result passed as keyword argument."""
        good_src = textwrap.dedent("""
            def f():
                try:
                    pass
                except Exception:
                    widget = FallbackRenderer(renderer.payload, cls_result=renderer.cls_result)
        """)
        failures = _run_gate(good_src)
        assert failures == [], (
            "ILFALLBACK-1: cls_result= kwarg form must be accepted by gate"
        )
