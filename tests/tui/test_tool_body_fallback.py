"""Tests for TFB-1 fallback renderer wrap enablement and JSON pretty-print.

TFB-1.A: 4 tests — wrap enablement, ANSI passthrough, empty placeholder, tool-loop suffix.
TFB-1.B: 4 tests — JSON dict/list pretty-print, JSON scalar passthrough, truncation.
"""
from __future__ import annotations

import json
import pytest
from unittest.mock import MagicMock, patch

from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
from hermes_cli.tui.tool_category import ToolCategory


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _payload(output_raw: str = "") -> ToolPayload:
    return ToolPayload(
        tool_name="mcp__browser__snapshot",
        category=ToolCategory.MCP,
        args={},
        input_display=None,
        output_raw=output_raw,
        line_count=0,
    )


def _cls(confidence: float = 0.9) -> ClassificationResult:
    return ClassificationResult(ResultKind.TEXT, confidence)


def _make_renderer(output_raw: str):
    from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
    return FallbackRenderer(
        payload=_payload(output_raw),
        cls_result=_cls(),
        app=None,
    )


# ---------------------------------------------------------------------------
# TFB-1.A — wrap enablement
# ---------------------------------------------------------------------------

class TestTFB1AWrapEnablement:
    def test_fallback_plain_text_wraps_to_viewport(self):
        """400-char plain line should produce CopyableRichLog(wrap=True) and write full content."""
        from hermes_cli.tui.widgets import CopyableRichLog

        raw = "x" * 400
        renderer = _make_renderer(raw)

        written = []
        with patch.object(CopyableRichLog, "write", side_effect=lambda r: written.append(r)):
            widget = renderer.build_widget()

        log = widget._body
        assert isinstance(log, CopyableRichLog)
        assert log.wrap is True, \
            "CopyableRichLog should be constructed with wrap=True for plain payloads"
        assert len(written) == 1
        from rich.text import Text
        assert isinstance(written[0], Text)
        assert raw in written[0].plain

    def test_fallback_ansi_payload_keeps_no_wrap(self):
        """ANSI payload should produce CopyableRichLog(wrap=False)."""
        from hermes_cli.tui.widgets import CopyableRichLog

        raw = "\x1b[31merror message\x1b[0m"
        renderer = _make_renderer(raw)

        with patch.object(CopyableRichLog, "write"):
            widget = renderer.build_widget()

        log = widget._body
        assert isinstance(log, CopyableRichLog)
        assert log.wrap is False, \
            "CopyableRichLog should be constructed with wrap=False for ANSI payloads"

    def test_fallback_empty_payload_renders_dim_placeholder(self):
        """Empty output_raw writes Text('(no output)') with muted style."""
        from rich.text import Text

        renderer = _make_renderer("")
        renderable = renderer._select_body_renderable()

        assert isinstance(renderable, Text)
        assert renderable.plain == "(no output)"

        non_empty_renderer = _make_renderer("hello")
        non_empty_renderable = non_empty_renderer._select_body_renderable()
        assert non_empty_renderable.plain != "(no output)"

    def test_fallback_tool_loop_suffix_wraps(self):
        """Tool-loop warning suffix in output_raw reaches wrap=True path (closes A7)."""
        from hermes_cli.tui.widgets import CopyableRichLog

        suffix = "\n\n[Tool loop warning: idempotent_no_progress_warning; count=2; " + "x" * 200 + "]"
        renderer = _make_renderer(suffix)

        written = []
        with patch.object(CopyableRichLog, "write", side_effect=lambda r: written.append(r)):
            widget = renderer.build_widget()

        log = widget._body
        assert log.wrap is True
        assert len(written) == 1
        from rich.text import Text
        assert isinstance(written[0], Text)
        assert "Tool loop warning" in written[0].plain


# ---------------------------------------------------------------------------
# TFB-1.B — JSON detection + pretty-print
# ---------------------------------------------------------------------------

class TestTFB1BJSONPrettyPrint:
    def test_fallback_json_dict_pretty_printed(self):
        """JSON dict payload returns Syntax with prettified code."""
        from rich.syntax import Syntax

        renderer = _make_renderer('{"success":true,"scrolled":"down"}')
        result = renderer._select_body_renderable()

        assert isinstance(result, Syntax)
        assert '"success": true' in result.code
        assert '"scrolled": "down"' in result.code

    def test_fallback_json_list_pretty_printed(self):
        """JSON list payload returns Syntax with each dict on its own indented block."""
        from rich.syntax import Syntax

        renderer = _make_renderer('[{"a":1},{"a":2}]')
        result = renderer._select_body_renderable()

        assert isinstance(result, Syntax)
        assert '"a": 1' in result.code
        assert '"a": 2' in result.code

    def test_fallback_json_scalar_not_prettified(self):
        """JSON scalar (string) does not trigger JSON pretty-print path."""
        from rich.text import Text

        renderer = _make_renderer('"plain"')
        result = renderer._select_body_renderable()

        assert isinstance(result, Text), \
            "JSON scalar should fall through to plain Text, not Syntax"
        assert '"plain"' in result.plain

    def test_fallback_json_truncated_at_max_lines(self):
        """JSON list with 300 entries is truncated to 200 lines plus a suffix."""
        from rich.syntax import Syntax

        data = [{"i": i} for i in range(300)]
        raw = json.dumps(data)
        renderer = _make_renderer(raw)
        result = renderer._select_body_renderable()

        assert isinstance(result, Syntax)
        lines = result.code.splitlines()
        # 200 lines + 1 truncation suffix line
        assert len(lines) <= 201
        assert "more lines" in lines[-1]
        import re
        assert re.search(r"… \d+ more lines", lines[-1])
