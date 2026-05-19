"""Tests for AUD8-SKL: SkillRenderer envelope panel (H-SKL-1) and renderer-swap flag (H-SKL-2)."""
from __future__ import annotations

import json
import types
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _payload(tool_name="Skill", args=None, output_raw=""):
    from hermes_cli.tui.tool_category import ToolCategory
    return types.SimpleNamespace(
        tool_name=tool_name,
        args=args or {},
        output_raw=output_raw,
        category=ToolCategory.AGENT,
    )


def _cls_result():
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    return ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)


def _make_renderer(output_raw=""):
    from hermes_cli.tui.body_renderers.skill import SkillRenderer
    p = _payload(output_raw=output_raw)
    return SkillRenderer(p, _cls_result())


def _envelope_json(
    *,
    name="news",
    description="Short description",
    tags=None,
    related_skills=None,
    platforms=None,
    success=True,
    error=None,
):
    data: dict = {
        "name": name,
        "description": description,
        "tags": tags if tags is not None else ["news", "current-events"],
        "related_skills": related_skills if related_skills is not None else [],
        "platforms": platforms if platforms is not None else ["linux", "macos"],
        "version": "1.0.0",
        "cached_at": None,
        "loaded": False,
    }
    if error:
        data["error"] = error
    envelope: dict = {"success": success, "data": data, "version": "1.0.0"}
    return json.dumps(envelope)


# ---------------------------------------------------------------------------
# TestSkillEnvelopeRendering (H-SKL-1)
# ---------------------------------------------------------------------------

class TestSkillEnvelopeRendering:
    def test_renders_envelope_as_panel(self):
        """Envelope JSON returns a Group; raw \\n sequences do not appear in Text segments."""
        from rich.console import Group
        from rich.text import Text
        raw = _envelope_json(description="Line one\nLine two", tags=["news"])
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Group)
        # Collect all plain text from Text renderables in the group
        texts = [
            item.plain
            for item in result._renderables
            if isinstance(item, Text)
        ]
        for t in texts:
            assert "\\n" not in t, f"Literal \\\\n found in text: {t!r}"

    def test_description_with_markdown_uses_markdown(self):
        """Multiline or heading description → Markdown renderable in the Group."""
        from rich.console import Group
        from rich.markdown import Markdown
        raw = _envelope_json(description="## Platforms\nlinux, macos")
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Group)
        renderables = result._renderables
        assert any(isinstance(x, Markdown) for x in renderables), (
            "Expected a Markdown renderable for heading description"
        )

    def test_description_plain_uses_text(self):
        """Single-line description with no markdown markers → Text not Markdown."""
        from rich.console import Group
        from rich.text import Text
        from rich.markdown import Markdown
        raw = _envelope_json(description="A single line description")
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Group)
        renderables = result._renderables
        # There should be a Text renderable (description)
        assert any(isinstance(x, Text) for x in renderables)
        # Should NOT contain a Markdown renderable (no newline/heading)
        assert not any(isinstance(x, Markdown) for x in renderables), (
            "Single-line description should not use Markdown"
        )

    def test_drops_infra_fields(self):
        """version, cached_at, loaded, success:true never appear in rendered Text segments."""
        from rich.console import Group
        from rich.text import Text
        raw = _envelope_json(
            description="Simple description",
            tags=["tag1"],
            platforms=["linux"],
        )
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Group)
        combined = " ".join(
            item.plain
            for item in result._renderables
            if isinstance(item, Text)
        )
        for forbidden in ("cached_at", "loaded", "1.0.0"):
            assert forbidden not in combined, (
                f"Infra field {forbidden!r} should not appear in rendered output"
            )

    def test_failure_envelope_renders_error_row(self):
        """success:false, data:{error:'x'} → error row styled with c.error."""
        from rich.console import Group
        from rich.text import Text
        raw = _envelope_json(success=False, error="Something went wrong", tags=[])
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Group)
        # Find a Text segment containing the error message
        error_texts = [
            item
            for item in result._renderables
            if isinstance(item, Text) and "Something went wrong" in item.plain
        ]
        assert error_texts, "Expected an error-row Text with the error message"
        # The error text should have styling
        error_text = error_texts[0]
        # Check at least one span has a style (color for error)
        assert len(error_text._spans) > 0 or error_text.style is not None, (
            "Error row should have explicit styling"
        )

    def test_empty_tags_omits_row(self):
        """tags:[] → no '·' separator row in output."""
        from rich.console import Group
        from rich.text import Text
        raw = _envelope_json(tags=[])
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Group)
        combined = " ".join(
            item.plain
            for item in result._renderables
            if isinstance(item, Text)
        )
        assert "·" not in combined, "Empty tags list should produce no '·' separator row"

    def test_missing_data_falls_through(self):
        """{'success': true} (no 'data') → falls back to Syntax path; no AttributeError."""
        from rich.syntax import Syntax
        raw = json.dumps({"success": True})
        r = _make_renderer()
        result = r._body_renderable(raw)
        # Should be Syntax (generic JSON fallback), not a Group
        assert isinstance(result, Syntax), (
            f"Expected Syntax fallback for envelope without 'data', got {type(result).__name__}"
        )

    def test_flat_envelope_renders_as_panel(self):
        """Real Skill tool returns flat JSON (success+description+tags at top, no 'data' wrapper)."""
        from rich.console import Group
        from rich.text import Text
        flat = {
            "success": True,
            "name": "news",
            "description": "Get current news headlines.",
            "tags": ["news", "headlines"],
            "related_skills": [],
            "platforms": ["linux", "macos"],
            "path": "research/news/SKILL.md",
            "skill_dir": "/home/x/.hermes/skills/research/news",
        }
        raw = json.dumps(flat)
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Group), f"Flat envelope must render Group, got {type(result).__name__}"
        combined = " ".join(item.plain for item in result._renderables if isinstance(item, Text))
        assert "Get current news headlines." in combined
        assert "news" in combined and "headlines" in combined
        assert "skill_dir" not in combined and "/home/x/.hermes" not in combined

    def test_non_envelope_json_unchanged(self):
        """{'foo': 1} → existing Syntax(json) path; envelope renderer is not invoked."""
        from rich.syntax import Syntax
        raw = json.dumps({"foo": 1})
        r = _make_renderer()
        result = r._body_renderable(raw)
        assert isinstance(result, Syntax), (
            f"Expected Syntax for non-envelope JSON, got {type(result).__name__}"
        )


# ---------------------------------------------------------------------------
# TestRendererSwapClear (H-SKL-2)
# ---------------------------------------------------------------------------

class TestRendererSwapClear:
    def _make_streaming_block(self):
        """Return an unattached StreamingToolBlock for unit tests."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock
        block = StreamingToolBlock.__new__(StreamingToolBlock)
        # Minimal init: only the fields touched by the guard
        block._renderer_swapped = False
        block._broken = False
        block._completed = False
        block._stall_frozen = False
        block._is_unmounted = False
        block._flush_slow = False
        block._pending = []
        block._render_timer = None
        block._cached_body_log = None
        block._flush_retry = 0
        return block

    def test_renderer_swapped_flag_blocks_append_line(self):
        """_renderer_swapped=True causes append_line to return immediately; _pending stays empty."""
        block = self._make_streaming_block()
        block._renderer_swapped = True
        block.append_line("late chunk")
        assert block._pending == [], (
            "append_line should return early when _renderer_swapped is True"
        )

    def test_renderer_swapped_flag_not_set_allows_append(self):
        """_renderer_swapped=False allows normal append_line processing to _pending."""
        block = self._make_streaming_block()
        # Provide the minimal extra attributes append_line needs to reach _pending.append
        block._line_byte_cap = 100_000
        block._should_strip_cwd = False
        block._total_received = 0
        block._bytes_received = 0
        block._last_line_time = 0.0
        block._rate_samples = __import__("collections").deque(maxlen=60)
        block._all_plain = []
        block._all_rich = []
        block._visible_cap = 500
        block._follow_tail = False
        block._follow_tail_dirty = False
        block._history_capped = False
        block._truncated_line_count = 0
        block._last_http_status = None
        block._flush_slow = False
        block._line_err_count = 0
        block._line_msg_pending = 0
        block._line_msg_err_pending = 0
        block._line_msg_timer = None
        block._tool_call_id = "tc-1"

        # Patch _linkify_text to return a simple Text
        from rich.text import Text
        with patch("hermes_cli.tui.tool_blocks._streaming._linkify_text", return_value=Text("x")):
            with patch("hermes_cli.tui.tool_blocks._streaming._strip_ansi", return_value="x"):
                block.append_line("hello")

        assert len(block._pending) == 1, (
            "append_line should append to _pending when _renderer_swapped is False"
        )

    def test_renderer_swapped_flag_blocks_flush_pending(self):
        """_renderer_swapped=True causes _flush_pending to return without draining."""
        block = self._make_streaming_block()
        from rich.text import Text
        block._pending = [(Text("line1"), "line1")]
        block._renderer_swapped = True
        block._flush_pending()
        # pending should be untouched (not drained)
        assert len(block._pending) == 1, (
            "_flush_pending should return early when _renderer_swapped is True"
        )

    def test_swap_sets_flag_and_calls_clear_twice(self):
        """_swap_renderer sets _renderer_swapped and calls clear_streaming_lines twice."""
        # Build a minimal _swap_renderer caller without a mounted app.
        # We simulate the panel by constructing a mock that passes the condition checks.
        from unittest.mock import MagicMock

        # A fake renderer class with supports_streaming=False (matches SkillRenderer)
        class FakeRenderer:
            supports_streaming = False

            def __init__(self, payload, cls_result, *, app=None, **kwargs):
                pass

            def build_widget(self):
                return MagicMock()

        # Build mock block and body_pane
        mock_block = MagicMock()
        mock_block._renderer_swapped = False

        mock_body_pane = MagicMock()
        clear_calls: list = []
        def _clear():
            clear_calls.append(1)
        mock_body_pane.clear_streaming_lines = _clear
        mock_body_pane._err_body_locked = False
        mock_body_pane._renderer = MagicMock()
        mock_body_pane._block = mock_block

        # Build a fake panel that has the right attributes
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
        from hermes_cli.tui.tool_category import ToolCategory
        cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
        payload = types.SimpleNamespace(
            tool_name="Skill",
            args={},
            output_raw="{}",
            category=ToolCategory.AGENT,
        )

        # Build a minimal completion mixin instance with _swap_renderer
        from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin

        panel = object.__new__(_ToolPanelCompletionMixin)
        panel._body_pane = mock_body_pane  # type: ignore[attr-defined]
        panel._block = mock_block  # type: ignore[attr-defined]
        panel._pending_renderer_swap = None  # type: ignore[attr-defined]
        panel._result_summary_v4 = None  # type: ignore[attr-defined]

        # Stub app
        fake_app = MagicMock()
        panel.app = fake_app  # type: ignore[attr-defined]

        # Stub replace_body_widget on block so it doesn't raise
        mock_block.replace_body_widget = MagicMock()

        panel._swap_renderer(FakeRenderer, payload, cls_result)

        # Flag must be set
        assert mock_block._renderer_swapped is True, (
            "_swap_renderer must set _renderer_swapped=True on the block"
        )
        # clear_streaming_lines must be called twice (pre-mount + post-mount)
        assert len(clear_calls) == 2, (
            f"clear_streaming_lines must be called twice; called {len(clear_calls)} time(s)"
        )
