"""Tests for spec_md_block_resize — width threading through apply_block_line.

H-MDR-1: apply_block_line accepts keyword-only `width` and uses it for HR sizing.
M-MDR-2: LiveLineWidget.render() passes widget content width.
L-MDR-3: AST gate banning shutil.get_terminal_size in the markdown layer.
"""
from __future__ import annotations

import ast
import inspect
import os
import re
import shutil
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

from agent.rich_output import apply_block_line


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub("", s)


# ---------------------------------------------------------------------------
# H-MDR-1 — apply_block_line width kwarg
# ---------------------------------------------------------------------------


class TestHMDR1ApplyBlockLineWidth:
    def test_hr_uses_explicit_width_when_passed(self) -> None:
        out = apply_block_line("---", width=40)
        assert _strip_ansi(out).count("─") == 40

    def test_hr_falls_back_to_terminal_size_when_width_omitted(self) -> None:
        with patch("agent.rich_output.shutil.get_terminal_size",
                   return_value=os.terminal_size((73, 24))):
            out = apply_block_line("---")
        assert _strip_ansi(out).count("─") == 73

    def test_hr_zero_width_routes_to_shutil_fallback(self) -> None:
        # width=0 fails the `width > 0` guard → shutil path.
        with patch("agent.rich_output.shutil.get_terminal_size",
                   return_value=os.terminal_size((77, 24))):
            out = apply_block_line("---", width=0)
        assert _strip_ansi(out).count("─") == 77

    def test_hr_width_one_yields_single_dash(self) -> None:
        out = apply_block_line("---", width=1)
        assert _strip_ansi(out).count("─") == 1

    def test_apply_block_line_width_is_keyword_only(self) -> None:
        sig = inspect.signature(apply_block_line)
        assert sig.parameters["width"].kind is inspect.Parameter.KEYWORD_ONLY


# ---------------------------------------------------------------------------
# M-MDR-2 — LiveLineWidget.render() threads widget width
# ---------------------------------------------------------------------------


def _make_live_widget(buf: str):
    from hermes_cli.tui.widgets.renderers import LiveLineWidget
    w = LiveLineWidget()
    w._buf = buf
    w._animating = False
    w._tw_cursor = False
    w._tw_enabled = False
    w._blink_timer = None
    w._blink_visible = True
    return w


class TestMMDR2LiveLineRenderWidth:
    def test_live_line_render_passes_region_width(self) -> None:
        from hermes_cli.tui.widgets.renderers import LiveLineWidget
        w = _make_live_widget("---")
        region = MagicMock()
        region.width = 64
        size = MagicMock()
        size.width = 200
        with patch.object(type(w), "scrollable_content_region",
                          new_callable=PropertyMock, return_value=region), \
             patch.object(type(w), "size",
                          new_callable=PropertyMock, return_value=size):
            rendered = w.render()
        # Text.plain contains the dashes (ANSI stripped by Rich's Text.from_ansi).
        assert rendered.plain.count("─") == 64

    def test_live_line_render_falls_back_to_size_width_when_region_zero(self) -> None:
        w = _make_live_widget("---")
        region = MagicMock()
        region.width = 0
        size = MagicMock()
        size.width = 50
        with patch.object(type(w), "scrollable_content_region",
                          new_callable=PropertyMock, return_value=region), \
             patch.object(type(w), "size",
                          new_callable=PropertyMock, return_value=size):
            rendered = w.render()
        assert rendered.plain.count("─") == 50


# ---------------------------------------------------------------------------
# L-MDR-3 — AST gate
# ---------------------------------------------------------------------------


class _ShutilGetTerminalSizeVisitor(ast.NodeVisitor):
    """Visit AST nodes, tracking enclosing function names via a stack."""

    def __init__(self) -> None:
        self._fn_stack: list[str] = []
        self.hits: list[tuple[int, str]] = []  # (lineno, enclosing_fn or "")

    def _enter_fn(self, node: ast.AST) -> None:
        self._fn_stack.append(node.name)  # type: ignore[attr-defined]
        self.generic_visit(node)
        self._fn_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._enter_fn(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._enter_fn(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if (isinstance(node.value, ast.Name)
                and node.value.id == "shutil"
                and node.attr == "get_terminal_size"):
            enclosing = self._fn_stack[-1] if self._fn_stack else ""
            self.hits.append((node.lineno, enclosing))
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "shutil":
            for alias in node.names:
                if alias.name == "get_terminal_size":
                    enclosing = self._fn_stack[-1] if self._fn_stack else ""
                    self.hits.append((node.lineno, enclosing))
        self.generic_visit(node)


def _scan(path: Path) -> list[tuple[int, str]]:
    v = _ShutilGetTerminalSizeVisitor()
    v.visit(ast.parse(path.read_text(encoding="utf-8")))
    return v.hits


REPO_ROOT = Path(__file__).resolve().parents[2]


def _rich_output_path() -> Path:
    return REPO_ROOT / "agent" / "rich_output.py"


def _response_flow_path() -> Path:
    return REPO_ROOT / "hermes_cli" / "tui" / "response_flow.py"


class TestLMDR3ASTGate:
    def test_gate_passes_on_clean_tree(self) -> None:
        # Arm A: agent/rich_output.py — exactly 1 hit inside apply_block_line.
        ro_hits = _scan(_rich_output_path())
        in_apply = [h for h in ro_hits if h[1] == "apply_block_line"]
        assert len(in_apply) == 1, (
            f"expected exactly 1 shutil.get_terminal_size inside apply_block_line; "
            f"got {len(in_apply)} at lines {[h[0] for h in in_apply]}"
        )
        # Arm B: hermes_cli/tui/response_flow.py — 0 hits anywhere.
        rf_hits = _scan(_response_flow_path())
        assert rf_hits == [], (
            f"shutil.get_terminal_size must not appear in response_flow.py; "
            f"found at lines {[h[0] for h in rf_hits]}"
        )

    def test_gate_fails_on_new_call_in_response_flow(self) -> None:
        synthetic = ast.parse(
            "import shutil\n"
            "def f():\n"
            "    return shutil.get_terminal_size((80, 24)).columns\n"
        )
        v = _ShutilGetTerminalSizeVisitor()
        v.visit(synthetic)
        # Simulate Arm B (whole-file ban): any hit fails.
        assert v.hits, "synthetic call should be detected"
        assert v.hits[0][1] == "f"  # enclosing fn captured

    def test_gate_allowlists_fallback_in_apply_block_line(self) -> None:
        synthetic = ast.parse(
            "import shutil\n"
            "def apply_block_line():\n"
            "    cols = shutil.get_terminal_size((80, 24)).columns\n"
            "    return cols\n"
        )
        v = _ShutilGetTerminalSizeVisitor()
        v.visit(synthetic)
        # Arm A allows exactly 1 hit inside apply_block_line.
        in_apply = [h for h in v.hits if h[1] == "apply_block_line"]
        assert len(in_apply) == 1


class TestCommittedRuleFitsWriter:
    @pytest.mark.asyncio
    async def test_rule_uses_writer_width_to_prevent_wrapped_separator_tails(self):
        """A stale region width must not wrap a rule into a second row."""
        from textual.app import App, ComposeResult
        from hermes_cli.tui.widgets.renderers import CopyableRichLog
        from hermes_cli.tui.response_flow import _make_rule

        class RuleApp(App):
            CSS = "CopyableRichLog { padding: 0 2; margin: 0 3; }"

            def compose(self) -> ComposeResult:
                yield CopyableRichLog(wrap=True)

        app = RuleApp()
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.pause()
            log = app.query_one(CopyableRichLog)
            # Reproduce layout reflow: the writer has a narrower width than
            # the region currently reported to the rule builder.
            log._render_width = log.scrollable_content_region.width - 3
            rule = _make_rule(log)
            assert rule.cell_len == log._render_width
            log.write(rule)
            await pilot.pause()
            assert len(log.lines) == 1

    def test_reasoning_proxy_uses_writer_width_to_keep_rules_inside_panel(self):
        from types import SimpleNamespace
        from hermes_cli.tui.response_flow import _DimRichLogProxy, _resolve_log_width

        log = SimpleNamespace(_render_width=57)
        proxy = _DimRichLogProxy(log, [])
        assert _resolve_log_width(proxy) == 57

    def test_cli_styled_rules_are_resized_instead_of_wrapping_terminal_width(self):
        """Complete CLI replies carry ANSI rules sized for the whole terminal."""
        from rich.text import Text
        from tests.tui.test_committed_hr_resize import _make_engine

        engine, log, _ = _make_engine(width=57)
        engine.process_line("\x1b[2m" + "─" * 100 + "\x1b[0m")
        engine.flush()
        rules = [text for text, _ in log.writes if isinstance(text, Text)]
        assert len(rules) == 1
        assert rules[0].plain == "─" * 57
        assert engine._hr_logical_indices == {0}
