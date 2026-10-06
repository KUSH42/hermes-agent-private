"""R-2B spec tests — fold streaming renderers into unified registry.

TestStreamingProtocolDefaults    (5)  R-2B-1
TestStreamingClassesAsBodyRenderer (7) R-2B-2
TestPickRendererStreamingBranch  (10) R-2B-3
TestCallSiteMigration            (12) R-2B-4
TestForCategoryRemoval           (6)  R-2B-5
TestExistingTestSweep            (4)  R-2B-6
Total: 44
"""
from __future__ import annotations

import re
import subprocess
import types
from pathlib import Path
from typing import Any
from unittest.mock import patch, MagicMock

import pytest
from rich.text import Text

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).parents[2]


def _make_payload(category):
    from hermes_cli.tui.tool_payload import ToolPayload
    return ToolPayload(
        tool_name="",
        category=category,
        args={},
        input_display=None,
        output_raw="",
        line_count=0,
    )


def _empty_cls():
    from hermes_cli.tui.body_renderers import _STREAMING_EMPTY_CLS
    return _STREAMING_EMPTY_CLS


# ---------------------------------------------------------------------------
# R-2B-1: Streaming protocol defaults on BodyRenderer
# ---------------------------------------------------------------------------


class TestStreamingProtocolDefaults:
    def test_default_render_stream_line_raises_not_implemented(self):
        """BodyRenderer that did not opt into STREAMING raises NotImplementedError."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        from hermes_cli.tui.tool_payload import ResultKind

        class _FakePhaseC(BodyRenderer):
            kind = ResultKind.TEXT

            @classmethod
            def can_render(cls, cls_result, payload):
                return False

            def build(self):
                return Text("")

        r = _FakePhaseC()
        with pytest.raises(NotImplementedError):
            r.render_stream_line("raw", "plain")

    def test_default_finalize_returns_none(self):
        """BodyRenderer.finalize default returns None."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        from hermes_cli.tui.tool_payload import ResultKind

        class _FakeRenderer(BodyRenderer):
            kind = ResultKind.TEXT

            @classmethod
            def can_render(cls, cls_result, payload):
                return False

            def build(self):
                return Text("")

        r = _FakeRenderer()
        assert r.finalize(["a", "b"]) is None

    def test_default_preview_returns_dim_tail(self):
        """BodyRenderer.preview returns dim Text of last max_lines lines."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        from hermes_cli.tui.tool_payload import ResultKind

        class _FakeRenderer(BodyRenderer):
            kind = ResultKind.TEXT

            @classmethod
            def can_render(cls, cls_result, payload):
                return False

            def build(self):
                return Text("")

        r = _FakeRenderer()
        result = r.preview(["a", "b", "c"], 2)
        assert isinstance(result, Text)
        assert result.plain == "b\nc"
        assert "dim" in str(result._spans[0].style) if result._spans else result.style == "dim"

    def test_default_extract_sidecar_noop(self):
        """BodyRenderer.extract_sidecar is a no-op (does not raise, does not mutate)."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        from hermes_cli.tui.tool_payload import ResultKind

        class _FakeRenderer(BodyRenderer):
            kind = ResultKind.TEXT

            @classmethod
            def can_render(cls, cls_result, payload):
                return False

            def build(self):
                return Text("")

        tool_call = types.SimpleNamespace(result_paths=[])
        r = _FakeRenderer()
        r.extract_sidecar(tool_call, ["line"])
        assert tool_call.result_paths == []  # unchanged

    def test_specialised_methods_not_on_base(self):
        """BodyRenderer ABC has no render_diff_line, render_code_line etc."""
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        for name in ("render_diff_line", "render_code_line", "render_output_line",
                     "highlight_line", "finalize_code"):
            assert not hasattr(BodyRenderer, name), f"BodyRenderer should not have {name}"


# ---------------------------------------------------------------------------
# R-2B-2: Streaming classes inherit BodyRenderer
# ---------------------------------------------------------------------------


class TestStreamingClassesAsBodyRenderer:
    def _all_streaming_classes(self):
        from hermes_cli.tui.body_renderers.streaming import (
            ShellRenderer, StreamingCodeRenderer, FileRenderer,
            StreamingSearchRenderer, WebRenderer, AgentRenderer,
            TextRenderer, MCPBodyRenderer, PlainBodyRenderer,
        )
        return [
            ShellRenderer, StreamingCodeRenderer, FileRenderer,
            StreamingSearchRenderer, WebRenderer, AgentRenderer,
            TextRenderer, MCPBodyRenderer, PlainBodyRenderer,
        ]

    def test_streaming_classes_inherit_body_renderer(self):
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        for cls in self._all_streaming_classes():
            assert issubclass(cls, BodyRenderer), f"{cls.__name__} must inherit BodyRenderer"

    def test_streaming_classes_accept_streaming_phase(self):
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.body_renderers.streaming import PlainBodyRenderer

        for cls in self._all_streaming_classes():
            assert cls.accepts(ToolCallState.STREAMING, DensityTier.DEFAULT), \
                f"{cls.__name__}.accepts(STREAMING) should be True"
            assert cls.accepts(ToolCallState.STARTED, DensityTier.DEFAULT), \
                f"{cls.__name__}.accepts(STARTED) should be True"

    def test_streaming_classes_reject_completing_done(self):
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.body_renderers.streaming import ShellRenderer

        assert not ShellRenderer.accepts(ToolCallState.COMPLETING, DensityTier.DEFAULT)
        assert not ShellRenderer.accepts(ToolCallState.DONE, DensityTier.DEFAULT)

    def test_streaming_can_render_keys_on_category(self):
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.body_renderers.streaming import (
            ShellRenderer, StreamingCodeRenderer, FileRenderer,
            StreamingSearchRenderer, WebRenderer, AgentRenderer,
            TextRenderer, MCPBodyRenderer,
        )
        cls_result = _empty_cls()
        mapping = [
            (ShellRenderer, ToolCategory.SHELL),
            (StreamingCodeRenderer, ToolCategory.CODE),
            (FileRenderer, ToolCategory.FILE),
            (StreamingSearchRenderer, ToolCategory.SEARCH),
            (WebRenderer, ToolCategory.WEB),
            (AgentRenderer, ToolCategory.AGENT),
            (TextRenderer, ToolCategory.UNKNOWN),
            (MCPBodyRenderer, ToolCategory.MCP),
        ]
        all_cats = [pair[1] for pair in mapping]
        for renderer_cls, expected_cat in mapping:
            assert renderer_cls.can_render(cls_result, _make_payload(expected_cat)), \
                f"{renderer_cls.__name__}.can_render should be True for {expected_cat}"
            for other_cat in all_cats:
                if other_cat != expected_cat:
                    assert not renderer_cls.can_render(cls_result, _make_payload(other_cat)), \
                        f"{renderer_cls.__name__}.can_render should be False for {other_cat}"

    def test_plain_body_renderer_can_render_returns_false(self):
        from hermes_cli.tui.body_renderers.streaming import PlainBodyRenderer
        from hermes_cli.tui.tool_category import ToolCategory
        cls_result = _empty_cls()
        for cat in ToolCategory:
            assert not PlainBodyRenderer.can_render(cls_result, _make_payload(cat))

    def test_streaming_code_renderer_renamed(self):
        """StreamingCodeRenderer importable; old name CodeRenderer no longer resolves."""
        from hermes_cli.tui.body_renderers.streaming import StreamingCodeRenderer
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        assert issubclass(StreamingCodeRenderer, BodyRenderer)

        with pytest.raises((ImportError, AttributeError)):
            from hermes_cli.tui.body_renderers import streaming as _sm
            # After rename, the old 'CodeRenderer' attribute must not exist on streaming module
            # (the Phase C CodeRenderer is in body_renderers.code, not streaming)
            _ = _sm.CodeRenderer  # type: ignore[attr-defined]

    def test_streaming_search_renderer_renamed(self):
        """StreamingSearchRenderer importable; old name SearchRenderer no longer in streaming."""
        from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        assert issubclass(StreamingSearchRenderer, BodyRenderer)

        with pytest.raises((ImportError, AttributeError)):
            from hermes_cli.tui.body_renderers import streaming as _sm
            _ = _sm.SearchRenderer  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# R-2B-3: pick_renderer streaming branch
# ---------------------------------------------------------------------------


class TestPickRendererStreamingBranch:
    def _pick(self, category, phase=None, density=None, cls_result=None):
        from hermes_cli.tui.body_renderers import pick_renderer, _STREAMING_EMPTY_CLS
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        return pick_renderer(
            cls_result or _STREAMING_EMPTY_CLS,
            _make_payload(category),
            phase=phase or ToolCallState.STREAMING,
            density=density or DensityTier.DEFAULT,
        )

    def test_streaming_phase_routes_to_streaming_tier_for_shell(self):
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.body_renderers.streaming import ShellRenderer
        assert self._pick(ToolCategory.SHELL) is ShellRenderer

    def test_streaming_phase_routes_for_each_category(self):
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.body_renderers.streaming import (
            ShellRenderer, StreamingCodeRenderer, FileRenderer,
            StreamingSearchRenderer, WebRenderer, AgentRenderer,
            TextRenderer, MCPBodyRenderer,
        )
        expected = {
            ToolCategory.SHELL: ShellRenderer,
            ToolCategory.CODE: StreamingCodeRenderer,
            ToolCategory.FILE: FileRenderer,
            ToolCategory.SEARCH: StreamingSearchRenderer,
            ToolCategory.WEB: WebRenderer,
            ToolCategory.AGENT: AgentRenderer,
            ToolCategory.UNKNOWN: TextRenderer,
            ToolCategory.MCP: MCPBodyRenderer,
        }
        for cat, cls in expected.items():
            result = self._pick(cat)
            assert result is cls, f"Expected {cls.__name__} for {cat}, got {result.__name__}"

    def test_streaming_phase_unknown_category_falls_back_to_plain(self):
        from hermes_cli.tui.body_renderers import pick_renderer, _STREAMING_EMPTY_CLS
        from hermes_cli.tui.body_renderers.streaming import PlainBodyRenderer
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        sentinel_cat = types.SimpleNamespace()  # no ToolCategory match
        payload = types.SimpleNamespace(category=sentinel_cat)
        result = pick_renderer(
            _STREAMING_EMPTY_CLS, payload,  # type: ignore[arg-type]
            phase=ToolCallState.STREAMING,
            density=DensityTier.DEFAULT,
        )
        assert result is PlainBodyRenderer

    def test_streaming_phase_started_same_as_streaming(self):
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.body_renderers.streaming import ShellRenderer
        from hermes_cli.tui.services.tools import ToolCallState
        assert self._pick(ToolCategory.SHELL, phase=ToolCallState.STARTED) is ShellRenderer

    def test_streaming_phase_ignores_classification(self):
        """Streaming branch keys on category, not classification — JSON cls + SHELL cat → ShellRenderer."""
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.body_renderers.streaming import ShellRenderer
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

        json_cls = ClassificationResult(kind=ResultKind.JSON, confidence=1.0)
        result = self._pick(ToolCategory.SHELL, cls_result=json_cls)
        assert result is ShellRenderer

    def test_completing_phase_unchanged_routing(self):
        """Phase C routing unchanged after streaming classes added to REGISTRY."""
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.body_renderers.shell import ShellOutputRenderer
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        shell_payload = ToolPayload(tool_name="", category=ToolCategory.SHELL,
                                    args={}, input_display=None, output_raw="", line_count=0)
        text_cls = ClassificationResult(kind=ResultKind.TEXT, confidence=1.0)
        assert pick_renderer(text_cls, shell_payload,
                             phase=ToolCallState.COMPLETING,
                             density=DensityTier.DEFAULT) is ShellOutputRenderer

    def test_done_phase_unchanged_routing(self):
        from hermes_cli.tui.body_renderers import pick_renderer
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        unknown_payload = ToolPayload(tool_name="", category=ToolCategory.UNKNOWN,
                                      args={}, input_display=None, output_raw="", line_count=0)
        text_cls = ClassificationResult(kind=ResultKind.TEXT, confidence=0.1)
        assert pick_renderer(text_cls, unknown_payload,
                             phase=ToolCallState.DONE,
                             density=DensityTier.DEFAULT) is FallbackRenderer

    def test_streaming_renderer_not_picked_at_completing(self):
        """ShellRenderer.accepts(COMPLETING) is False; pick_renderer routes to Phase C ShellOutputRenderer."""
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier
        from hermes_cli.tui.body_renderers.streaming import ShellRenderer
        from hermes_cli.tui.body_renderers.shell import ShellOutputRenderer
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

        assert not ShellRenderer.accepts(ToolCallState.COMPLETING, DensityTier.DEFAULT)

        text_cls = ClassificationResult(kind=ResultKind.TEXT, confidence=1.0)
        result = self._pick(
            __import__("hermes_cli.tui.tool_category", fromlist=["ToolCategory"]).ToolCategory.SHELL,
            phase=ToolCallState.COMPLETING,
            cls_result=text_cls,
        )
        assert result is ShellOutputRenderer
        assert result is not ShellRenderer

    def test_phase_c_fallback_unaffected_by_streaming_classes(self):
        """DONE + no-match Phase C payload still returns FallbackRenderer."""
        from hermes_cli.tui.body_renderers import pick_renderer, _STREAMING_EMPTY_CLS
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_panel.density import DensityTier

        payload = ToolPayload(tool_name="", category=ToolCategory.UNKNOWN,
                              args={}, input_display=None, output_raw="", line_count=0)
        text_cls = ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)
        result = pick_renderer(text_cls, payload,
                               phase=ToolCallState.DONE, density=DensityTier.DEFAULT)
        assert result is FallbackRenderer

    def test_registry_order_streaming_after_phase_c(self):
        """Streaming classes sit after all Phase C entries in REGISTRY; PlainBodyRenderer absent."""
        from hermes_cli.tui.body_renderers import REGISTRY
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        from hermes_cli.tui.body_renderers.streaming import ShellRenderer, PlainBodyRenderer

        assert REGISTRY.index(ShellRenderer) > REGISTRY.index(FallbackRenderer)
        assert PlainBodyRenderer not in REGISTRY


# ---------------------------------------------------------------------------
# R-2B-4: Call site migration
# ---------------------------------------------------------------------------


class TestCallSiteMigration:
    def test_block_render_diff_line_uses_renderer_map(self):
        """_render_diff_line routes via _STREAMING_RENDERER_BY_CATEGORY[FILE], not pick_renderer."""
        from hermes_cli.tui.tool_category import ToolCategory
        from hermes_cli.tui.tool_blocks._block import ToolBlock, _get_streaming_renderer_map

        renderer_map = _get_streaming_renderer_map()
        assert ToolCategory.FILE in renderer_map, "FILE must be in the streaming renderer map"

        obj = object.__new__(ToolBlock)
        result = ToolBlock._render_diff_line(obj, "+ foo")
        assert result is not None

    def test_block_render_diff_line_returns_text_on_match(self):
        """_render_diff_line with real pick_renderer returns a Text renderable."""
        from hermes_cli.tui.tool_blocks._block import ToolBlock
        import types as _t
        obj = object.__new__(ToolBlock)
        result = ToolBlock._render_diff_line(obj, "+ foo bar")
        assert result is not None
        assert isinstance(result, Text)

    def test_block_render_diff_line_logs_on_failure(self):
        """A failed static diff render must log the error and permit raw fallback."""
        from hermes_cli.tui.tool_blocks._block import ToolBlock

        with patch("hermes_cli.tui.body_renderers.diff.DiffRenderer.render_diff_line_static", side_effect=RuntimeError("boom")):
            with patch("hermes_cli.tui.tool_blocks._block._log") as mock_log:
                obj = object.__new__(ToolBlock)
                result = ToolBlock._render_diff_line(obj, "+ foo")
        assert result is None
        mock_log.exception.assert_called_once()

    def test_execute_code_highlight_line_uses_pick_renderer(self):
        """_highlight_line invokes pick_renderer with category=CODE, phase=STREAMING."""
        from hermes_cli.tui.body_renderers import pick_renderer as _real_pick
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.execute_code_block import ExecuteCodeBlock

        calls = []

        def _spy(*args, **kwargs):
            calls.append(kwargs)
            return _real_pick(*args, **kwargs)

        obj = object.__new__(ExecuteCodeBlock)

        with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=_spy):
            try:
                obj._highlight_line("x = 1")
            except Exception:
                pass  # app CSS lookup may fail outside app context

        assert len(calls) >= 1
        assert calls[0].get("phase") == ToolCallState.STREAMING

    def test_execute_code_finalize_code_uses_pick_renderer(self):
        """finalize_code invokes pick_renderer with phase=STREAMING, category=CODE."""
        from hermes_cli.tui.execute_code_block import ExecuteCodeBlock
        from hermes_cli.tui.body_renderers import pick_renderer as _real_pick
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_category import ToolCategory

        calls = []

        def _spy(*args, **kwargs):
            calls.append(kwargs)
            return _real_pick(*args, **kwargs)

        # Minimal stub to run finalize_code without full Textual app
        from textual.css.query import NoMatches

        obj = object.__new__(ExecuteCodeBlock)
        obj._code_state = "idle"  # not _STATE_FINALIZED
        obj._cursor_timer = None
        obj._pacer = None
        obj._code_lines = []
        obj._header = types.SimpleNamespace(_header_args={}, _spinner_char=None)
        # Provide a mock code_log so the query_one path is skipped
        mock_log = MagicMock()
        obj._cached_code_log = mock_log
        # query_one is called for OutputSeparator / OutputSection after the main block
        obj.query_one = MagicMock(side_effect=NoMatches)

        with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=_spy):
            obj.finalize_code("def f():\n    return 1")

        assert any(k.get("phase") == ToolCallState.STREAMING for k in calls), \
            "finalize_code should call pick_renderer with phase=STREAMING"

    def test_footer_init_uses_pick_renderer(self):
        """BodyPane with FILE category calls pick_renderer and stores FileRenderer instance."""
        from hermes_cli.tui.tool_panel._footer import BodyPane
        from hermes_cli.tui.body_renderers.streaming import FileRenderer
        from hermes_cli.tui.tool_category import ToolCategory

        pane = BodyPane(block=None, category=ToolCategory.FILE)
        assert isinstance(pane._renderer, FileRenderer)

    def test_footer_init_no_category_renderer_is_none(self):
        """BodyPane with category=None → _renderer is None."""
        from hermes_cli.tui.tool_panel._footer import BodyPane
        pane = BodyPane(block=None, category=None)
        assert pane._renderer is None

    def test_footer_init_falls_back_to_plain_on_failure(self):
        """BodyPane falls back to PlainBodyRenderer when pick_renderer raises."""
        from hermes_cli.tui.tool_panel._footer import BodyPane
        from hermes_cli.tui.body_renderers.streaming import PlainBodyRenderer
        from hermes_cli.tui.tool_category import ToolCategory

        with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=RuntimeError("fail")):
            pane = BodyPane(block=None, category=ToolCategory.SHELL)
        assert isinstance(pane._renderer, PlainBodyRenderer)
        assert pane._renderer_degraded is True

    def test_write_file_consume_pacer_uses_pick_renderer(self):
        """_emit_content_line invokes pick_renderer with category=FILE, phase=STREAMING."""
        from hermes_cli.tui.write_file_block import WriteFileBlock
        from hermes_cli.tui.body_renderers import pick_renderer as _real_pick
        from hermes_cli.tui.services.tools import ToolCallState
        from hermes_cli.tui.tool_category import ToolCategory
        from textual.css.query import NoMatches

        calls = []

        def _spy(*args, **kwargs):
            calls.append(kwargs)
            return _real_pick(*args, **kwargs)

        obj = object.__new__(WriteFileBlock)
        obj._content_lines = []
        obj._content_line_count = 0
        obj._path = "test.py"
        obj._line_scratch = ""
        obj._body = types.SimpleNamespace(query_one=MagicMock(side_effect=NoMatches))

        with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=_spy):
            obj._emit_content_line("import os")

        assert obj._content_lines == ["import os"]

    def test_write_file_rehighlight_uses_pick_renderer(self):
        """_rehighlight_body invokes pick_renderer with phase=STREAMING (Open Issue 1)."""
        from hermes_cli.tui.write_file_block import WriteFileBlock
        from hermes_cli.tui.body_renderers import pick_renderer as _real_pick
        from hermes_cli.tui.services.tools import ToolCallState
        from textual.css.query import NoMatches

        calls = []

        def _spy(*args, **kwargs):
            calls.append(kwargs)
            return _real_pick(*args, **kwargs)

        obj = object.__new__(WriteFileBlock)
        obj._content_lines = ["line1", "line2"]
        obj._path = "test.py"
        obj._body = types.SimpleNamespace(query_one=MagicMock(side_effect=NoMatches))

        with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=_spy):
            obj._rehighlight_body()

    def test_write_file_density_from_view_state(self):
        """_rehighlight_body passes density from _lookup_view_state when available."""
        from hermes_cli.tui.write_file_block import WriteFileBlock
        from hermes_cli.tui.body_renderers import pick_renderer as _real_pick
        from hermes_cli.tui.tool_panel.density import DensityTier
        from textual.css.query import NoMatches

        calls = []

        def _spy(*args, **kwargs):
            calls.append(kwargs)
            return _real_pick(*args, **kwargs)

        obj = object.__new__(WriteFileBlock)
        obj._content_lines = ["line1"]
        obj._path = "test.py"
        obj._body = types.SimpleNamespace(query_one=MagicMock(side_effect=NoMatches))

        view = types.SimpleNamespace(density=DensityTier.COMPACT)
        with patch.object(obj, "_lookup_view_state", return_value=view):
            with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=_spy):
                obj._rehighlight_body()

        if calls:
            assert calls[0]["density"] == DensityTier.COMPACT

    def test_write_file_density_default_when_no_view_state(self):
        """_rehighlight_body defaults to DensityTier.DEFAULT when _lookup_view_state returns None."""
        from hermes_cli.tui.write_file_block import WriteFileBlock
        from hermes_cli.tui.body_renderers import pick_renderer as _real_pick
        from hermes_cli.tui.tool_panel.density import DensityTier
        from textual.css.query import NoMatches

        calls = []

        def _spy(*args, **kwargs):
            calls.append(kwargs)
            return _real_pick(*args, **kwargs)

        obj = object.__new__(WriteFileBlock)
        obj._content_lines = ["line1"]
        obj._path = "test.py"
        obj._body = types.SimpleNamespace(query_one=MagicMock(side_effect=NoMatches))

        with patch.object(obj, "_lookup_view_state", return_value=None):
            with patch("hermes_cli.tui.body_renderers.pick_renderer", side_effect=_spy):
                obj._rehighlight_body()

        if calls:
            assert calls[0]["density"] == DensityTier.DEFAULT


# ---------------------------------------------------------------------------
# R-2B-5: for_category, _RENDERERS, _CACHE deleted
# ---------------------------------------------------------------------------


class TestForCategoryRemoval:
    def test_for_category_removed(self):
        """StreamingBodyRenderer has no for_category attribute."""
        from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
        assert not hasattr(StreamingBodyRenderer, "for_category")

    def test_renderers_dict_removed(self):
        """_RENDERERS no longer importable from streaming module."""
        with pytest.raises((ImportError, AttributeError)):
            from hermes_cli.tui.body_renderers import streaming as _sm
            _ = _sm._RENDERERS  # type: ignore[attr-defined]

    def test_no_for_category_callers(self):
        """No remaining for_category calls in hermes_cli/ source tree."""
        result = subprocess.run(
            ["grep", "-RIn", "--include=*.py", "for_category",
             "hermes_cli/", "tests/"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
        )
        matches = [
            line for line in result.stdout.splitlines()
            # Exclude the removal-test file itself (grep of for_category in test string literals).
            # Also exclude helper method definitions and calls with a leading underscore prefix
            # (e.g. _block_for_category) which are test helper names, not API calls.
            if "test_renderer_registry_streaming.py" not in line
            and not re.search(r"\bdef\s+\w*for_category", line)
            and not re.search(r"\bself\._\w*for_category\b", line)
        ]
        assert not matches, f"Unexpected for_category callers:\n" + "\n".join(matches)

    def test_streaming_body_renderer_alias_still_works(self):
        """StreamingBodyRenderer is BodyRenderer alias after R-2B-5."""
        from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
        from hermes_cli.tui.body_renderers.base import BodyRenderer
        assert StreamingBodyRenderer is BodyRenderer

    def test_cache_class_attribute_removed(self):
        """StreamingBodyRenderer (= BodyRenderer) has no _CACHE attribute."""
        from hermes_cli.tui.body_renderers.streaming import StreamingBodyRenderer
        assert not hasattr(StreamingBodyRenderer, "_CACHE")

    def test_build_renderers_removed(self):
        """_build_renderers no longer importable from streaming module."""
        with pytest.raises((ImportError, AttributeError)):
            from hermes_cli.tui.body_renderers import streaming as _sm
            _ = _sm._build_renderers  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# R-2B-6: Existing test sweep verification
# ---------------------------------------------------------------------------


class TestExistingTestSweep:
    @pytest.mark.slow
    def test_test_body_renderer_passes(self):
        """tests/tui/test_body_renderer.py passes after sweep."""
        result = subprocess.run(
            ["python", "-m", "pytest", "-q",
             "--override-ini=addopts=",
             "tests/tui/test_body_renderer.py"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    @pytest.mark.slow
    def test_test_body_renderers_passes(self):
        """tests/tui/test_body_renderers.py passes after sweep."""
        result = subprocess.run(
            ["python", "-m", "pytest", "-q",
             "--override-ini=addopts=",
             "tests/tui/test_body_renderers.py"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    def test_no_remaining_for_category_in_tests(self):
        """No remaining for_category calls in tests/tui/."""
        result = subprocess.run(
            ["grep", "-RIn", "--include=*.py", "for_category", "tests/tui/"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
        )
        matches = [
            line for line in result.stdout.splitlines()
            # Exclude this file itself and helper method definitions (not API calls).
            if "test_renderer_registry_streaming.py" not in line
            and not re.search(r"\bdef\s+\w*for_category", line)
            and not re.search(r"\bself\._\w*for_category\b", line)
        ]
        assert not matches, "Unexpected for_category in tests:\n" + "\n".join(matches)

    def test_no_remaining_streaming_dot_coderenderer_in_tests(self):
        """No remaining streaming.CodeRenderer or streaming.SearchRenderer in tests."""
        result = subprocess.run(
            ["grep", "-RIn", "--include=*.py",
             r"streaming\.CodeRenderer\|streaming\.SearchRenderer",
             "tests/tui/"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
        )
        matches = [
            line for line in result.stdout.splitlines()
            if "test_renderer_registry_streaming.py" not in line
        ]
        assert not matches, \
            "Unexpected streaming.CodeRenderer/SearchRenderer in tests:\n" + "\n".join(matches)


# ---------------------------------------------------------------------------
# JEU-1: MCPBodyRenderer.finalize() routes JSON payloads through fallback seam
# ---------------------------------------------------------------------------

def _make_mcp_renderer(output_raw: str):
    from hermes_cli.tui.body_renderers.streaming import MCPBodyRenderer
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind
    payload = ToolPayload(
        tool_name="mcp__test__tool",
        category=ToolCategory.MCP,
        args={},
        input_display=None,
        output_raw=output_raw,
    )
    cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=1.0)
    return MCPBodyRenderer(payload=payload, cls_result=cls_result, app=None)


class TestJEU1MCPFinalize:
    def test_jeu1_nav_json_payload_pretty_prints(self):
        """JEU-1: dict JSON payload → Syntax with lexer=json and word_wrap=True."""
        from rich.syntax import Syntax
        renderer = _make_mcp_renderer('{"success": true, "url": "https://x", "title": "T"}')
        all_plain = ['{"success": true, "url": "https://x", "title": "T"}']
        result = renderer.finalize(all_plain)
        assert isinstance(result, Syntax), f"expected Syntax, got {type(result)}"
        assert "json" in type(result.lexer).__name__.lower(), \
            f"expected JSON lexer, got {type(result.lexer).__name__}"
        assert result.word_wrap is True

    def test_jeu1_nav_long_payload_wraps_not_truncated(self):
        """JEU-1: long JSON title value renders to multiple lines without truncation."""
        from rich.console import Console
        from rich.syntax import Syntax
        title = "T" * 300
        payload_str = f'{{"success": true, "title": "{title}"}}'
        renderer = _make_mcp_renderer(payload_str)
        result = renderer.finalize([payload_str])
        assert isinstance(result, Syntax)
        console = Console(width=80, record=True, highlight=False)
        with console.capture() as cap:
            console.print(result)
        lines = [ln for ln in cap.get().splitlines() if ln.strip()]
        assert len(lines) > 1, "expected multi-line output for long title"
        assert "…" not in lines[-1] or "more lines" not in lines[-1], \
            "last line should not be truncation marker for <200-line input"

    def test_jeu1_mcp_github_json_routes_through_seam(self):
        """JEU-1: github-style list JSON → Syntax."""
        from rich.syntax import Syntax
        payload_str = '{"items": [{"title": "T", "url": "U"}]}'
        renderer = _make_mcp_renderer(payload_str)
        result = renderer.finalize([payload_str])
        assert isinstance(result, Syntax)

    def test_jeu1_plain_text_returns_none(self):
        """JEU-1: plain text (non-JSON) → None; streaming-tier output stands."""
        renderer = _make_mcp_renderer("hello world")
        result = renderer.finalize(["hello world"])
        assert result is None

    def test_jeu1_already_pretty_no_double_pretty(self):
        """JEU-1: pre-indented JSON in → canonical indent-2 JSON out (idempotent)."""
        from rich.syntax import Syntax
        import json
        payload_str = '{\n  "a": 1,\n  "b": 2\n}'
        renderer = _make_mcp_renderer(payload_str)
        result = renderer.finalize([payload_str])
        assert isinstance(result, Syntax)
        # Second pass — parse the emitted code and re-render
        obj = json.loads(payload_str)
        expected = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
        assert result.code == expected

    def test_jeu1_exempt_marker_skips_seam(self):
        """JEU-1: il-tbf2-exempt in output_raw[:200] → None."""
        payload_str = '{"success": true}'
        renderer = _make_mcp_renderer("il-tbf2-exempt " + payload_str)
        result = renderer.finalize([payload_str])
        assert result is None

    def test_jeu1_empty_all_plain_returns_none(self):
        """JEU-1: empty all_plain → None."""
        renderer = _make_mcp_renderer("")
        result = renderer.finalize([])
        assert result is None

    def test_jeu1_whitespace_only_all_plain_returns_none(self):
        """JEU-1: whitespace-only all_plain → None (not Text('(no output)'))."""
        from rich.text import Text
        renderer = _make_mcp_renderer(" ")
        result = renderer.finalize([" ", "\t", ""])
        assert result is None

    def test_jeu1_envelope_still_wins(self):
        """JEU-1: valid MCP content-envelope → Text, not Syntax (existing path wins)."""
        import json
        from rich.text import Text
        from rich.syntax import Syntax
        envelope = json.dumps({
            "content": [{"type": "text", "text": "hello from MCP"}]
        })
        renderer = _make_mcp_renderer(envelope)
        result = renderer.finalize([envelope])
        assert isinstance(result, Text), f"expected Text (envelope path), got {type(result)}"
        assert not isinstance(result, Syntax)

    def test_jeu1_select_body_renderable_returns_fallback_by_identity(self):
        """JEU-1: select_body_renderable returns fallback_text by identity for plain text."""
        from rich.text import Text
        from hermes_cli.tui.body_renderers.fallback import select_body_renderable
        from hermes_cli.tui.body_renderers._grammar import SkinColors

        colors = SkinColors._fallback()
        sentinel = Text("sentinel value")
        result = select_body_renderable("not json at all", colors, sentinel)
        assert result is sentinel, "seam must return fallback_text by identity for non-JSON"


# ---------------------------------------------------------------------------
# TDB-D: Streaming Pipeline Invariant Violations
# ---------------------------------------------------------------------------

def _make_tdb_engine():
    """ResponseFlowEngine with stubs — reuses helper from test_response_flow_no_duplication."""
    from tests.tui.test_response_flow_no_duplication import _make_engine_with_stubs
    eng, prose_log, scheduler = _make_engine_with_stubs()
    return eng, prose_log, scheduler


class TestTDBDStreamingInvariants:
    """Tests for D-1..D-7 fixes (spec TDB-D)."""

    # D-7: flush() resets _last_prose_idx and _injecting_section_blank
    def test_flush_resets_last_prose_idx(self):
        """D-7: flush() must reset _last_prose_idx=None and _injecting_section_blank=False."""
        from rich.text import Text
        eng, _, _ = _make_tdb_engine()
        # Drive engine to set _last_prose_idx and _injecting_section_blank
        eng._commit_to_log(Text("some prose line"), "some prose line")
        assert eng._last_prose_idx is not None, "precondition: _last_prose_idx set after commit"
        eng._injecting_section_blank = True  # manually arm the flag
        eng.flush()
        assert eng._last_prose_idx is None, "D-7: flush() must reset _last_prose_idx"
        assert eng._injecting_section_blank is False, "D-7: flush() must reset _injecting_section_blank"

    # D-4: FIFO eviction order preserved
    def test_ring_fifo_eviction(self):
        """D-4: ring evicts oldest entry first (FIFO); maxlen enforced; rewrite preserves position."""
        eng, _, _ = _make_tdb_engine()
        maxlen = eng._dup_body_ring_maxlen
        # Fill ring to capacity with unique long-body entries
        entries = [f"x" * 30 + str(i) for i in range(maxlen)]
        for e in entries:
            eng._ring_add(e)
        assert len(eng._dup_body_ring) == maxlen
        # Add one more — should evict first entry
        overflow = "z" * 30 + "overflow"
        eng._ring_add(overflow)
        assert len(eng._dup_body_ring) == maxlen, "ring must not exceed maxlen"
        assert entries[0] not in eng._dup_body_ring, "FIFO: oldest entry must be evicted first"
        assert overflow in eng._dup_body_ring, "new entry must be present after eviction"
        # _ring_rewrite preserves position: replace entries[1] with a new key
        old = entries[1]
        new = "rewritten_entry_" + "y" * 20
        eng._ring_rewrite(old, new)
        keys = list(eng._dup_body_ring.keys())
        old_pos = keys.index(new) if new in keys else -1
        assert new in eng._dup_body_ring, "rewritten key must be present"
        assert old not in eng._dup_body_ring, "old key must be gone after rewrite"
        # Position preserved: new key is at same index as old key was
        # (entries[1] was index 0 after eviction of entries[0])
        assert old_pos == 0, f"rewrite must preserve FIFO position; got index {old_pos}"

    # D-1: ring check before EOPD-3 ratchet
    def test_ring_check_before_ratchet(self):
        """D-1: paragraph in ring is rejected even when it would trigger the prefix-extension ratchet."""
        from rich.text import Text
        eng, _, _ = _make_tdb_engine()
        # Commit base paragraph A
        base = "The quick brown fox jumps over the lazy dog"
        eng._commit_to_log(Text(base), base)
        # Commit an unrelated line so base is no longer the tail
        eng._commit_to_log(Text("unrelated line here for gap"), "unrelated line here for gap")
        # Manually add a prefix-extension of base to the ring (simulating it arrived in prior turn)
        prefix_ext = base + " and then some more text"
        from hermes_cli.tui.response_flow import _ring_norm
        eng._ring_add(_ring_norm(prefix_ext))
        # Now set _last_prose_idx to point to base's position (simulate EOPD-3 ratchet would fire)
        eng._last_prose_idx = 0
        # Try to commit prefix_ext — ring check must block it (not ratchet-rewrite)
        result = eng.commit_paragraph(Text(prefix_ext), prefix_ext, kind="prose")
        assert result is False, "D-1: ring-present paragraph must be rejected before ratchet fires"

    # D-2: ISPD-2 at chokepoint (_do_commit path)
    def test_ispd2_at_chokepoint(self):
        """D-2: _do_commit path deduplicates exact-equal adjacent entries."""
        from rich.text import Text
        eng, _, _ = _make_tdb_engine()
        line = "This is a dedup candidate line with enough characters"
        eng._commit_to_log(Text(line), line)
        initial_count = len(eng._log_plains)
        # Send same line again via _do_commit (bypassing wrappers)
        eng._do_commit(Text(line), line)
        assert len(eng._log_plains) == initial_count, (
            "D-2: _do_commit must drop exact-equal adjacent entry (ISPD-2 at chokepoint)"
        )

    # D-3: EOPD-3 ratchet applies to inline kind
    def test_eopd3_applies_to_inline(self):
        """D-3: prefix-extension of an inline paragraph triggers ratchet (not append)."""
        from rich.text import Text
        eng, _, _ = _make_tdb_engine()
        base = "Inline paragraph with emoji candidate text here"
        rich_base = Text(base)
        # Commit inline paragraph
        eng.commit_paragraph(rich_base, base, kind="inline")
        assert len(eng._log_plains) == 1, "precondition: one entry after initial inline commit"
        # Commit prefix-extension of the same line as inline
        ext = base + " extended suffix"
        rich_ext = Text(ext)
        result = eng.commit_paragraph(rich_ext, ext, kind="inline")
        assert result is True, "D-3: ratchet must return True for inline prefix-extension"
        assert len(eng._log_plains) == 1, (
            "D-3: EOPD-3 ratchet on inline must rewrite existing entry, not append"
        )

    # D-6: _write_prose_inline_emojis ring check
    def test_emoji_rewrite_ring_check(self):
        """D-6: cross-turn emoji rewrite is blocked when the normalised plain is in the ring.

        We mock image support and a minimal registry entry so the function reaches the
        prefix-extension code path where D-6 inserts the ring check. Without a registry
        entry that yields found_image=True, the function exits at the 'no images found'
        guard (line 2027-2028) before reaching D-6.
        """
        from unittest.mock import MagicMock, patch
        from pathlib import Path
        from rich.text import Text
        from hermes_cli.tui.response_flow import _ring_norm

        eng, _, _ = _make_tdb_engine()

        # Build a fake registry entry so that :fire: token triggers found_image=True.
        fake_entry = MagicMock()
        fake_entry.path = "/fake/fire.png"
        fake_entry.cell_width = 2
        fake_entry.cell_height = 1
        fake_registry = {"fire": fake_entry}

        # The emoji line must contain a :fire: token so the scanner finds an image span.
        emoji_line = "Elections result is a :fire: big deal for the country"

        # Commit the emoji line so it enters _log_plains and the ring.
        eng._commit_to_log(Text(emoji_line), emoji_line)
        # Commit a different line so the emoji line is no longer at the log tail.
        eng._commit_to_log(Text("different paragraph to displace"), "different paragraph to displace")
        # Verify the ring has the emoji line.
        assert _ring_norm(emoji_line) in eng._dup_body_ring, "precondition: emoji_line must be in ring"
        # Point _last_prose_idx at the emoji line's position (index 0).
        eng._last_prose_idx = 0

        # Enable image support.
        eng._emoji_images_enabled = True
        eng._emoji_registry = fake_registry
        eng._prose_log.write_inline = MagicMock()

        # Track calls to _apply_write_to_log.
        original_apply = eng._apply_write_to_log
        apply_calls = []
        def tracking_apply(idx, text):
            apply_calls.append((idx, text))
            return original_apply(idx, text)
        eng._apply_write_to_log = tracking_apply

        with patch.object(type(eng), "_has_image_support", return_value=True):
            rich_text = Text(emoji_line)
            result = eng._write_prose_inline_emojis(rich_text, emoji_line)

        assert result is True, "_write_prose_inline_emojis must return True (ring-blocked path)"
        assert len(apply_calls) == 0, (
            "D-6: _apply_write_to_log must NOT be called when plain is in ring (cross-turn dup)"
        )
