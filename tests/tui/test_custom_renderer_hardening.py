"""Tests for AUD7 custom renderer hardening (H-RND-1/2, M-RND-1/2/3, L-RND-1/2)."""
from __future__ import annotations

import json
import types
from unittest.mock import MagicMock, patch

import pytest

from rich.text import Text


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _nav_payload(tool_name: str, data: dict) -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, output_raw=json.dumps(data))


def _snap_payload(data: dict | None, tool_name: str = "browser_snapshot") -> types.SimpleNamespace:
    raw = json.dumps(data) if data is not None else ""
    return types.SimpleNamespace(tool_name=tool_name, output_raw=raw, category=None)


def _skill_payload(args: dict, output_raw: str = "") -> types.SimpleNamespace:
    return types.SimpleNamespace(
        tool_name="mcp__skill__my_skill",
        args=args,
        output_raw=output_raw,
        category=None,
    )


def _cls_result(kind=None, confidence=0.9):
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    if kind is None:
        kind = ResultKind.TEXT
    return ClassificationResult(kind=kind, confidence=confidence)


def _big_json(extra_kb: int = 5) -> dict:
    """Return a dict whose JSON representation exceeds 2000 chars."""
    return {"success": True, "big_field": "x" * (extra_kb * 1024)}


# ---------------------------------------------------------------------------
# TestHRND1RendererOutputRaw
# ---------------------------------------------------------------------------

class TestHRND1RendererOutputRaw:
    """H-RND-1: _renderer_output_raw caches untruncated result_lines."""

    def _make_block(self):
        """SimpleNamespace mimicking a StreamingToolBlock for unit tests."""
        block = types.SimpleNamespace(
            _bytes_received=0,
            complete=MagicMock(),
            append_line=MagicMock(),
        )
        # No _content_lines → simulates StreamingToolBlock (not WriteFileBlock)
        return block

    def _make_svc(self, block, tool_call_id="tc-1"):
        """Build a minimal ToolsService-like object for _renderer_output_raw logic."""
        app = MagicMock()
        app._active_streaming_blocks = {tool_call_id: block}
        app._streaming_tool_count = 1
        app._dismiss_turn_warning_banner = MagicMock()
        app._active_tool_name = ""
        app._svc_commands = MagicMock()
        svc = MagicMock()
        svc.app = app
        svc._turn_tool_calls = {}
        svc._open_tool_count = 1
        svc._tool_views_by_id = {}
        from hermes_cli.tui.services.tools import ToolRenderingService
        # PDD-3: close methods call the release helper; bind the real one.
        svc._release_active_block = ToolRenderingService._release_active_block.__get__(svc)
        return svc, app

    def test_renderer_output_raw_set_from_result_lines(self):
        from hermes_cli.tui.services.tools import ToolRenderingService
        block = self._make_block()
        svc, app = self._make_svc(block)
        ToolRenderingService.close_streaming_tool_block(
            svc,
            tool_call_id="tc-1",
            duration="10ms",
            is_error=False,
            result_lines=["line1", "line2"],
        )
        assert getattr(block, "_renderer_output_raw", None) == "line1\nline2"

    def test_renderer_output_raw_prefers_content_lines(self):
        from hermes_cli.tui.services.tools import ToolRenderingService
        block = self._make_block()
        block._content_lines = ["content_a", "content_b"]
        svc, app = self._make_svc(block)
        ToolRenderingService.close_streaming_tool_block(
            svc,
            tool_call_id="tc-1",
            duration="10ms",
            is_error=False,
            result_lines=["ignored"],
        )
        assert block._renderer_output_raw == "content_a\ncontent_b"

    def test_renderer_output_raw_none_when_no_lines(self):
        from hermes_cli.tui.services.tools import ToolRenderingService
        block = self._make_block()
        svc, app = self._make_svc(block)
        ToolRenderingService.close_streaming_tool_block(
            svc,
            tool_call_id="tc-1",
            duration="10ms",
            is_error=False,
            result_lines=None,
        )
        assert not getattr(block, "_renderer_output_raw", None)

    def test_snapshot_renderer_uses_untruncated_raw(self):
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        from rich.console import Group
        big = _big_json(extra_kb=5)
        big["snapshot"] = "- heading: Welcome\n- link: About Us"
        raw = json.dumps(big)
        assert len(raw) > 2000, "test pre-condition: raw must exceed LINE_BYTE_CAP"
        payload = _snap_payload(None)
        payload.output_raw = raw
        r = BrowserSnapshotRenderer(payload=payload, cls_result=_cls_result())
        result = r.build()
        assert isinstance(result, Group), "untruncated JSON parses → Group, not Text"

    def test_navigate_renderer_uses_untruncated_raw(self):
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        big = _big_json(extra_kb=5)
        big.update({"url": "https://example.com", "status_code": 200, "title": "Example"})
        raw = json.dumps(big)
        assert len(raw) > 2000
        payload = _nav_payload("browser_navigate", {})
        payload.output_raw = raw
        r = BrowserNavigateRenderer(payload=payload)
        result = r.build()
        text = str(result)
        assert "example.com" in text or "200" in text, "structured nav output, not raw JSON blob"
        assert raw[:50] not in text, "should not show raw truncated JSON"

    def test_skill_renderer_uses_untruncated_raw(self):
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        from rich.syntax import Syntax
        big_output = {"result": "x" * 5000}
        raw = json.dumps(big_output)
        assert len(raw) > 2000
        payload = _skill_payload(args={"input": "test"}, output_raw=raw)
        r = SkillRenderer(payload=payload, cls_result=_cls_result())
        result = r.build()
        # SkillRenderer with JSON body should produce Syntax, not raw Text blob
        assert not (isinstance(result, Text) and raw[:50] in str(result)), \
            "should not show truncated raw JSON blob"

    def test_close_streaming_with_diff_sets_renderer_output_raw(self):
        from hermes_cli.tui.services.tools import ToolRenderingService
        block = self._make_block()
        svc, app = self._make_svc(block, tool_call_id="tc-2")
        app._active_streaming_blocks = {"tc-2": block}
        block.inject_diff = MagicMock()
        ToolRenderingService.close_streaming_tool_block_with_diff(
            svc,
            tool_call_id="tc-2",
            duration="20ms",
            is_error=False,
            diff_lines=["diff_a", "diff_b"],
            header_stats=None,
        )
        assert getattr(block, "_renderer_output_raw", None) == "diff_a\ndiff_b"


# ---------------------------------------------------------------------------
# TestHRND2ConsoleDispatch
# ---------------------------------------------------------------------------

class TestHRND2ConsoleDispatch:
    """H-RND-2: BrowserConsoleRenderer._kind_axis_keyed=False → pre-rule walk picks it."""

    def test_console_renderer_kind_axis_keyed_false(self):
        from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
        assert BrowserConsoleRenderer._kind_axis_keyed is False

    def test_console_renderer_picked_for_browser_console_tool(self):
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        payload = ToolPayload(
            tool_name="browser_console",
            category=ToolCategory.WEB,
            args={},
            input_display=None,
            output_raw='{"console_messages": []}',
            line_count=1,
        )
        cls = ClassificationResult(kind=ResultKind.TEXT, confidence=0.3)
        result = pick_renderer(cls, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT)
        assert result is BrowserConsoleRenderer

    def test_console_renderer_not_picked_for_other_tools(self):
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        payload = ToolPayload(
            tool_name="browser_snapshot",
            category=ToolCategory.WEB,
            args={},
            input_display=None,
            output_raw='{"snapshot": "- heading: Test"}',
            line_count=1,
        )
        cls = ClassificationResult(kind=ResultKind.JSON, confidence=0.9)
        result = pick_renderer(cls, payload, phase=ToolCallState.DONE, density=DensityTier.DEFAULT)
        assert result is not BrowserConsoleRenderer


# ---------------------------------------------------------------------------
# TestMRND1DoubleSpace
# ---------------------------------------------------------------------------

class TestMRND1DoubleSpace:
    """M-RND-1: Single space between verb and target label."""

    def _build_action(self, tool_name: str, data: dict) -> str:
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        payload = _nav_payload(tool_name, data)
        r = BrowserNavigateRenderer(payload=payload)
        result = r.build()
        return str(result)

    def test_scroll_action_single_space(self):
        text = self._build_action("browser_scroll", {"scrolled": "down", "success": True})
        assert "Scrolled  down" not in text, "double space must not appear"
        assert "Scrolled down" in text

    def test_click_action_single_space(self):
        text = self._build_action("browser_click", {"element": "Submit", "success": True})
        assert "Clicked  Submit" not in text, "double space must not appear"
        assert "Clicked Submit" in text


# ---------------------------------------------------------------------------
# TestMRND2SnapshotFilter
# ---------------------------------------------------------------------------

class TestMRND2SnapshotFilter:
    """M-RND-2: BrowserSnapshotRenderer applies filter_result_dict."""

    def test_snapshot_renderer_filters_stealth_warning(self):
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        data = {
            "success": True,
            "url": "https://example.com",
            "snapshot": "- heading: Welcome",
            "stealth_warning": "bot-detection risk",
        }
        r = BrowserSnapshotRenderer(payload=_snap_payload(data), cls_result=_cls_result())
        import io
        from rich.console import Console
        buf = io.StringIO()
        console = Console(file=buf, no_color=True, width=120)
        console.print(r.build())
        output = buf.getvalue()
        assert "stealth_warning" not in output
        assert "bot-detection" not in output

    def test_snapshot_renderer_consistent_with_navigate_renderer(self):
        from hermes_cli.tui.body_renderers import browser_snapshot, browser_navigate
        from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
        import inspect
        snap_src = inspect.getsource(browser_snapshot)
        nav_src = inspect.getsource(browser_navigate)
        assert "filter_result_dict" in snap_src, "browser_snapshot must import/use filter_result_dict"
        assert "filter_result_dict" in nav_src, "browser_navigate must import/use filter_result_dict"


# ---------------------------------------------------------------------------
# TestMRND3Hyperlinks
# ---------------------------------------------------------------------------

class TestMRND3Hyperlinks:
    """M-RND-3: style.link set on URL spans (OSC 8 terminal hyperlinks)."""

    def _spans_with_link(self, rich_text: Text) -> list:
        return [
            span for span in rich_text._spans
            if getattr(span.style, "link", None)
        ]

    def test_nav_renderer_url_has_hyperlink(self):
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        url = "https://example.com/page"
        data = {"status_code": 200, "url": url, "title": "Test", "success": True}
        r = BrowserNavigateRenderer(payload=_nav_payload("browser_navigate", data))
        result = r.build()
        assert isinstance(result, Text)
        links = [
            span for span in result._spans
            if getattr(span.style, "link", None) == url
        ]
        assert links, f"no span with link={url!r} in nav result"

    def test_snapshot_renderer_url_has_hyperlink(self):
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        from rich.console import Group
        url = "https://snapshot.example.com"
        data = {"success": True, "url": url, "snapshot": "- heading: Test"}
        r = BrowserSnapshotRenderer(payload=_snap_payload(data), cls_result=_cls_result())
        result = r.build()
        assert isinstance(result, Group)
        hdr = result.renderables[0]
        assert isinstance(hdr, Text)
        links = [
            span for span in hdr._spans
            if getattr(span.style, "link", None) == url
        ]
        assert links, f"no span with link={url!r} in snapshot header"

    def test_snapshot_tree_href_has_hyperlink(self):
        from hermes_cli.tui.body_renderers.browser_snapshot import _walk_tree
        href = "https://link.example.com"
        node = {"role": "link", "name": "Click me", "href": href}
        out: list = []
        _walk_tree(node, out, depth=0)
        assert out, "walk_tree produced no lines"
        link_line = next(
            (line for line in out if f"→ {href}" in str(line)),
            None,
        )
        assert link_line is not None, "no line contains the href arrow"
        link_spans = [
            span for span in link_line._spans
            if getattr(span.style, "link", None) == href
        ]
        assert link_spans, f"no span with link={href!r} in tree output"


# ---------------------------------------------------------------------------
# TestLRND1ArgsBlurb
# ---------------------------------------------------------------------------

class TestLRND1ArgsBlurb:
    """L-RND-1: SkillRenderer._args_blurb picks up 'query' key."""

    def _blurb(self, args: dict) -> str:
        from hermes_cli.tui.body_renderers.skill import SkillRenderer
        r = SkillRenderer(payload=_skill_payload(args=args), cls_result=_cls_result())
        return r._args_blurb()

    def test_skill_args_blurb_query_key(self):
        blurb = self._blurb({"query": "latest news"})
        assert blurb == "latest news"

    def test_skill_args_blurb_priority(self):
        # "args" wins over "query"
        blurb = self._blurb({"args": "primary_value", "query": "secondary"})
        assert blurb == "primary_value"


# ---------------------------------------------------------------------------
# TestLRND2BuildActionParam
# ---------------------------------------------------------------------------

class TestLRND2BuildActionParam:
    """L-RND-2: _build_action param renamed tool_name→tok; verb/error messages use tok."""

    def _action_text(self, tool_name: str, data: dict) -> str:
        from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
        r = BrowserNavigateRenderer(payload=_nav_payload(tool_name, data))
        return str(r.build())

    def test_build_action_verb_click(self):
        text = self._action_text("browser_click", {"element": "Submit", "success": True})
        assert "Clicked" in text

    def test_build_action_verb_scroll(self):
        text = self._action_text("browser_scroll", {"scrolled": "up", "success": True})
        assert "Scrolled" in text

    def test_build_action_error_message_uses_stripped_name(self):
        text = self._action_text("browser_scroll", {"scrolled": "down", "success": False, "error": "blocked"})
        assert "Failed to scroll" in text
        assert "Failed to browser_scroll" not in text
