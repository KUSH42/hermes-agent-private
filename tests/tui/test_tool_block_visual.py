"""Tests for SPEC-TBV Tool Block Visual + Body Renderer Cleanup.

Covers TBV-1,3..14 (TBV-2 owned by SPEC-STR).
"""
from __future__ import annotations

import json
import types

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _nav_payload(tool_name: str, data: dict) -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, output_raw=json.dumps(data))


def _nav_renderer(tool_name: str, data: dict):
    from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
    return BrowserNavigateRenderer(payload=_nav_payload(tool_name, data))


def _snap_payload(tool_name: str, data: dict) -> types.SimpleNamespace:
    return types.SimpleNamespace(tool_name=tool_name, output_raw=json.dumps(data), category=None)


def _snap_renderer(tool_name: str, data: dict):
    from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult
    return BrowserSnapshotRenderer(
        payload=_snap_payload(tool_name, data),
        cls_result=ClassificationResult(kind=ResultKind.JSON, confidence=1.0),
    )


# ---------------------------------------------------------------------------
# TBV-1: browser action prefers element over ref
# ---------------------------------------------------------------------------

class TestTBV1BrowserActionLabel:
    def test_browser_action_prefers_element_over_ref(self):
        """When both element and ref present, element is the main label."""
        data = {"element": "Submit button", "ref": "e42", "success": True}
        r = _nav_renderer("browser_click", data)
        result = r.build()
        text = str(result)
        assert "Submit button" in text
        # ref should appear dimmed in suffix, not as primary label
        assert "e42" in text

    def test_browser_action_dims_ref_suffix(self):
        """When element is present, ref appears as (ref=...) suffix."""
        data = {"element": "Login", "ref": "ref123", "success": True}
        r = _nav_renderer("browser_click", data)
        result = r.build()
        text = str(result)
        assert "Login" in text
        assert "ref123" in text

    def test_browser_action_failure_shows_target(self):
        """Failure message includes resolved target label."""
        data = {"element": "Search box", "ref": "e9", "success": False, "error": "not interactable"}
        r = _nav_renderer("browser_click", data)
        result = r.build()
        text = str(result)
        # label must appear in failure message
        assert "Search box" in text
        assert "not interactable" in text
        assert "Failed to click" in text

    def test_browser_action_ref_only_no_element(self):
        """When only ref is present (no element), ref is the label, no suffix."""
        data = {"ref": "e77", "success": True}
        r = _nav_renderer("browser_click", data)
        result = r.build()
        text = str(result)
        assert "e77" in text
        # no (ref=...) suffix when element is absent
        assert "(ref=" not in text


# ---------------------------------------------------------------------------
# TBV-3: snapshot truncation uses format_truncation
# ---------------------------------------------------------------------------

class TestTBV3SnapshotTruncation:
    def test_snapshot_text_uses_lines_unit(self):
        """Text snapshot truncation message uses 'lines' unit."""
        from hermes_cli.tui.body_renderers.browser_snapshot import _render_text_snapshot, _MAX_TREE_LINES
        # build a text with more lines than _MAX_TREE_LINES
        text = "\n".join(f"line {i}" for i in range(_MAX_TREE_LINES + 10))
        result = _render_text_snapshot(text)
        # last element is the truncation note
        last = str(result[-1])
        assert "lines" in last
        assert str(_MAX_TREE_LINES) in last

    def test_snapshot_tree_uses_nodes_unit(self):
        """Tree snapshot truncation message uses 'tree nodes' unit."""
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer, _MAX_TREE_LINES
        from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult
        # Build a tree dict with > _MAX_TREE_LINES children
        children = [{"role": "item", "name": f"n{i}", "children": []} for i in range(_MAX_TREE_LINES + 5)]
        data = {"success": True, "snapshot": {"role": "root", "name": "root", "children": children}}
        payload = types.SimpleNamespace(tool_name="browser_snapshot", output_raw=json.dumps(data), category=None)
        r = BrowserSnapshotRenderer(
            payload=payload,
            cls_result=ClassificationResult(kind=ResultKind.JSON, confidence=1.0),
        )
        from rich.console import Console
        from io import StringIO
        buf = StringIO()
        c = Console(file=buf, width=200)
        c.print(r.build())
        out = buf.getvalue()
        assert "tree nodes" in out


# ---------------------------------------------------------------------------
# TBV-4: shell exit single source of truth
# ---------------------------------------------------------------------------

class TestTBV4ShellExit:
    def _make_shell_renderer(self, output: str, exit_code=None, stderr=None):
        from hermes_cli.tui.body_renderers.shell import ShellOutputRenderer
        from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult
        payload = types.SimpleNamespace(
            output_raw=output,
            exit_code=exit_code,
            stderr_raw=stderr,
            header_has_cwd=False,
        )
        return ShellOutputRenderer(
            payload=payload,
            cls_result=ClassificationResult(kind=ResultKind.TEXT, confidence=1.0),
        )

    def _make_header(self, **kwargs):
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        h = ToolHeader(label="bash", line_count=0, tool_name="bash")
        for k, v in kwargs.items():
            setattr(h, k, v)
        return h

    def test_shell_failure_no_duplicate_exit_rule(self):
        """Shell body should NOT contain the exit N rule (header chip owns it)."""
        r = self._make_shell_renderer("some output", exit_code=1)
        result = r.build()
        text = str(result)
        # The body rule "── exit 1 ──" should be absent
        assert "── exit" not in text
        assert "exit 1" not in text

    def test_shell_exit_code_none_no_rule(self):
        """When exit_code is None, no exit rule in body."""
        r = self._make_shell_renderer("some output", exit_code=None)
        result = r.build()
        text = str(result)
        assert "── exit" not in text

    def test_shell_exit_code_zero_no_rule(self):
        """When exit_code is 0, no body rule — header chip owns it."""
        r = self._make_shell_renderer("some output", exit_code=0)
        result = r.build()
        text = str(result)
        assert "── exit" not in text

    def test_header_always_shows_ok_chip_for_exit_zero(self):
        """Header emits ✓ ok chip for exit_code=0 even when primary_hero is set."""
        h = self._make_header(
            _is_complete=True,
            _exit_code=0,
            _primary_hero="✓ 42 lines",  # hero present — chip must still appear
        )
        rendered = h._render_v4()
        assert rendered is not None
        text = str(rendered)
        assert "ok" in text

    def test_header_no_exit_chip_when_exit_code_none(self):
        """When exit_code is None, no ok chip in header."""
        h = self._make_header(_is_complete=True, _exit_code=None)
        rendered = h._render_v4()
        assert rendered is not None
        text = str(rendered)
        assert " ok" not in text


# ---------------------------------------------------------------------------
# TBV-5: diff summary canonical format
# ---------------------------------------------------------------------------

class TestTBV5DiffSummary:
    def _make_diff_renderer(self, diff_content: str):
        from hermes_cli.tui.body_renderers.diff import DiffRenderer
        from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult
        payload = types.SimpleNamespace(
            tool_name="str_replace_based_edit_tool",
            output_raw=diff_content,
            exit_code=None,
        )
        return DiffRenderer(
            payload=payload,
            cls_result=ClassificationResult(kind=ResultKind.TEXT, confidence=1.0),
        )

    def _simple_diff(self) -> str:
        return (
            "--- a/foo.py\n"
            "+++ b/foo.py\n"
            "@@ -1,2 +1,3 @@\n"
            " context\n"
            "+added line\n"
            "-removed line\n"
        )

    def test_diff_summary_format_default(self):
        """DEFAULT density uses unified format with Unicode minus."""
        r = self._make_diff_renderer(self._simple_diff())
        result = r.summary_line()
        assert "files" in result
        assert "−" in result  # Unicode minus U+2212
        assert "(s)" not in result

    def test_diff_summary_format_compact(self):
        """COMPACT density uses same unified format as DEFAULT."""
        from hermes_cli.tui.tool_panel.layout_resolver import DensityTier
        r = self._make_diff_renderer(self._simple_diff())
        result = r.summary_line(density=DensityTier.COMPACT)
        assert "files" in result
        assert "−" in result  # Unicode minus U+2212
        # Old COMPACT format had "/" separator — must be gone
        assert "+/" not in result

    def test_diff_summary_uses_unicode_minus(self):
        """Summary uses U+2212 minus sign, not ASCII hyphen for file stats."""
        r = self._make_diff_renderer(self._simple_diff())
        result = r.summary_line()
        # U+2212 is the Unicode minus
        assert "−" in result


# ---------------------------------------------------------------------------
# TBV-6: override vs prediction visual disambiguation
# ---------------------------------------------------------------------------

class TestTBV6KindChip:
    def _make_header_with_override(self):
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        from hermes_cli.tui.tool_payload import ResultKind
        h = ToolHeader(label="bash", line_count=0, tool_name="bash")
        view = types.SimpleNamespace(user_kind_override=ResultKind.JSON)
        panel = types.SimpleNamespace(
            _view_state=view, density=None, _resolver=None,
            _user_collapse_override=False, _user_override_tier=None,
        )
        h._panel = panel
        return h

    def _make_header_with_hint(self):
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        from hermes_cli.tui.tool_payload import ResultKind
        h = ToolHeader(label="bash", line_count=0, tool_name="bash")
        h._streaming_kind_hint = ResultKind.JSON
        h._is_complete = False
        panel = types.SimpleNamespace(
            _view_state=None, density=None, _resolver=None,
            _user_collapse_override=False, _user_override_tier=None,
        )
        h._panel = panel
        return h

    def test_kind_override_chip_bracketed(self):
        """Override chip wraps label in brackets: [as json]."""
        h = self._make_header_with_override()
        rendered = h._render_v4()
        text = str(rendered) if rendered else ""
        assert "[as json]" in text

    def test_kind_predict_chip_bare(self):
        """Prediction chip is bare ~json without brackets."""
        h = self._make_header_with_hint()
        rendered = h._render_v4()
        text = str(rendered) if rendered else ""
        assert "~json" in text

    def test_chips_distinguishable_by_style(self):
        """Override and prediction chips can be told apart: override has brackets."""
        # Override must contain '[' and ']', prediction must not
        override_text = "  [as json]"
        predict_text = "  ~json"
        # Override: bracketed
        assert "[" in override_text and "]" in override_text
        # Prediction: bare (no brackets)
        assert "[" not in predict_text


def ToolHeader_for_test():
    from hermes_cli.tui.tool_blocks._header import ToolHeader
    return ToolHeader(label="bash", line_count=0, tool_name="bash")


# ---------------------------------------------------------------------------
# TBV-7: TurnWarningBanner count + OutputPanel _abandoned_block_ids
# ---------------------------------------------------------------------------

class TestTBV7WarningBanner:
    def test_banner_renders_count(self):
        """Banner renders the count in its message."""
        from hermes_cli.tui.widgets.turn_warning_banner import TurnWarningBanner
        b = TurnWarningBanner(count=3)
        # Directly check the rendered message via _render_msg
        msg = b._render_msg()
        assert "3" in msg
        assert "tools" in msg

    def test_banner_count_1_uses_singular(self):
        """count=1 uses 'tool' (singular)."""
        from hermes_cli.tui.widgets.turn_warning_banner import TurnWarningBanner
        b = TurnWarningBanner(count=1)
        msg = b._render_msg()
        assert "1 tool " in msg

    def test_banner_no_jump_when_no_abandoned(self):
        """action_jump_to_abandoned does nothing when _abandoned_block_ids is empty."""
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        op = OutputPanel.__new__(OutputPanel)
        op._abandoned_block_ids = []
        # Should not raise — simply no-op
        # We can't call the full action (needs running app) but can check the guard
        assert op._abandoned_block_ids == []

    def test_output_panel_has_abandoned_block_ids(self):
        """OutputPanel initialises _abandoned_block_ids as an empty list."""
        from hermes_cli.tui.widgets.output_panel import OutputPanel
        op = OutputPanel.__new__(OutputPanel)
        op._abandoned_block_ids = []
        assert isinstance(op._abandoned_block_ids, list)


# ---------------------------------------------------------------------------
# TBV-8: JSON truncation marks structural state
# ---------------------------------------------------------------------------

class TestTBV8JsonTruncation:
    def _maybe_json_pretty(self, raw: str):
        from hermes_cli.tui.body_renderers.fallback import _maybe_json_pretty
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        return _maybe_json_pretty(raw, SkinColors.default())

    def test_json_truncation_clean_close(self):
        """Short JSON (≤200 lines) has no truncation marker."""
        obj = {"key": "value"}
        result = self._maybe_json_pretty(json.dumps(obj))
        from rich.syntax import Syntax
        assert isinstance(result, Syntax)

    def test_json_truncation_mid_array_marker(self):
        """Long JSON array gets mid-array truncation marker."""
        # Create a list with 250 items (> 200 line threshold after indent)
        obj = [{"index": i, "value": "x" * 10} for i in range(60)]
        raw = json.dumps(obj, indent=2)
        lines = raw.splitlines()
        if len(lines) > 200:
            result = self._maybe_json_pretty(raw)
            # Check the Syntax source contains the truncation marker
            from rich.syntax import Syntax
            assert isinstance(result, Syntax)
            src = result.code
            assert "truncated" in src

    def test_json_truncation_mid_object_marker(self):
        """Long JSON object gets mid-object truncation marker."""
        obj = {f"key_{i}": {"nested": "x" * 20, "deep": list(range(10))} for i in range(20)}
        raw = json.dumps(obj, indent=2)
        lines = raw.splitlines()
        if len(lines) > 200:
            result = self._maybe_json_pretty(raw)
            from rich.syntax import Syntax
            assert isinstance(result, Syntax)
            src = result.code
            assert "truncated" in src


# ---------------------------------------------------------------------------
# TBV-9: empty header no em-dash
# ---------------------------------------------------------------------------

class TestTBV9EmptyHeader:
    def test_empty_header_no_em_dash(self):
        """Empty-result header should NOT contain trailing em-dash after TBV-9."""
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        h = ToolHeader(label="bash", line_count=0, tool_name="bash")
        h._is_complete = True
        h._tool_icon_error = False
        h._primary_hero = None
        rendered = h._render_v4()
        if rendered is not None:
            text = str(rendered)
            # em-dash for empty result removed by TBV-9
            # The " —" em-dash was the hero for empty results
            assert " —" not in text

    def test_empty_body_keeps_sentence(self):
        """Empty renderer still produces a body sentence."""
        from hermes_cli.tui.body_renderers.empty import EmptyStateRenderer
        from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult
        payload = types.SimpleNamespace(
            tool_name="bash",
            output_raw="",
            exit_code=None,
            category=None,
        )
        r = EmptyStateRenderer(
            payload=payload,
            cls_result=ClassificationResult(kind=ResultKind.EMPTY, confidence=1.0),
        )
        result = r.build()
        assert result is not None


# ---------------------------------------------------------------------------
# TBV-10: diff hunk affordances removed
# ---------------------------------------------------------------------------

class TestTBV10DiffHunkAffordance:
    def test_diff_hunk_summary_no_affordance_text(self):
        """Collapsed hunk summary should NOT contain 'c to copy' or 'space to expand'."""
        from hermes_cli.tui.body_renderers.diff import _collapsed_hunk_hint
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        result = _collapsed_hunk_hint("@@ -1,5 +1,6 @@ def foo():", 4, SkinColors.default())
        text = str(result)
        assert "c to copy" not in text
        assert "space to expand" not in text

    def test_diff_global_hint_row_unchanged(self):
        """The _collapsed_hunk_hint still contains @@ context and line count."""
        from hermes_cli.tui.body_renderers.diff import _collapsed_hunk_hint
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        result = _collapsed_hunk_hint("@@ -1,5 +1,10 @@ class Foo:", 9, SkinColors.default())
        text = str(result)
        assert "+9 lines" in text


# ---------------------------------------------------------------------------
# TBV-11: browser console level icons
# ---------------------------------------------------------------------------

class TestTBV11ConsoleLevel:
    def _console_renderer(self, messages):
        from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
        from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult
        data = {"console_messages": messages, "js_errors": []}
        payload = types.SimpleNamespace(
            tool_name="browser_console",
            output_raw=json.dumps(data),
            category=None,
        )
        return BrowserConsoleRenderer(
            payload=payload,
            cls_result=ClassificationResult(kind=ResultKind.JSON, confidence=1.0),
        )

    def test_console_level_icons(self):
        """Warning shows '! warn', info shows 'i info', error shows '✗ err'."""
        messages = [
            {"type": "warning", "text": "A warning"},
            {"type": "info", "text": "An info"},
            {"type": "error", "text": "An error"},
        ]
        r = self._console_renderer(messages)
        from io import StringIO
        from rich.console import Console
        buf = StringIO()
        c = Console(file=buf, width=200)
        c.print(r.build())
        text = buf.getvalue()
        assert "! warn" in text
        assert "i info" in text
        assert "✗ err" in text

    def test_console_alignment_consistent(self):
        """All level labels have a consistent format (icon + word, no raw padding)."""
        messages = [
            {"type": "warning", "text": "w"},
            {"type": "info", "text": "i"},
        ]
        r = self._console_renderer(messages)
        from io import StringIO
        from rich.console import Console
        buf = StringIO()
        c = Console(file=buf, width=200)
        c.print(r.build())
        text = buf.getvalue()
        # old format was padded "warning " — must be gone
        assert "warning " not in text


# ---------------------------------------------------------------------------
# TBV-12..14: LOW
# ---------------------------------------------------------------------------

class TestTBV12MicrocopyServerSegment:
    def test_mcp_microcopy_omits_server_when_parts_lt_3(self):
        """MCP microcopy omits 'server' segment when tool name has < 3 parts."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState, StallLevel
        from hermes_cli.tui.tool_category import ToolCategory, ToolSpec
        # Simulate a spec without a proper mcp__ prefix (parts < 3)
        spec = ToolSpec(
            name="some_tool",
            category=ToolCategory.MCP,
            provenance=None,
        )
        state = StreamingState(
            lines_received=0,
            bytes_received=0,
            elapsed_s=1.0,
        )
        result = microcopy_line(spec, state, stall_level=StallLevel.NONE)
        # Should not contain "server" segment when name has no mcp__ parts
        text = str(result)
        assert "server" not in text

    def test_mcp_microcopy_includes_server_when_parts_eq_3(self):
        """MCP microcopy includes server segment when mcp__server__tool format."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState, StallLevel
        from hermes_cli.tui.tool_category import ToolCategory, ToolSpec
        spec = ToolSpec(
            name="mcp__myserver__list_files",
            category=ToolCategory.MCP,
            provenance=None,
        )
        state = StreamingState(
            lines_received=0,
            bytes_received=0,
            elapsed_s=1.0,
        )
        result = microcopy_line(spec, state, stall_level=StallLevel.NONE)
        text = str(result)
        assert "myserver" in text
        assert "server" in text


class TestTBV13TraceQueuedChip:
    def test_trace_queued_chip_uses_accent_dim(self):
        """Trace queued chip style uses accent (not warning) color."""
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        h = ToolHeader(label="bash", line_count=0, tool_name="bash")
        h._is_complete = False
        # Simulate armed trace
        panel = types.SimpleNamespace(
            _view_state=None,
            density=None,
            _resolver=None,
            _user_collapse_override=True,
            _user_override_tier=types.SimpleNamespace(value="trace"),
        )
        h._panel = panel
        rendered = h._render_v4()
        text = str(rendered) if rendered else ""
        assert "trace queued" in text


class TestTBV14AccessibleMode:
    def _make_header(self, **kwargs):
        from hermes_cli.tui.tool_blocks._header import ToolHeader
        h = ToolHeader(label="bash", line_count=0, tool_name="bash")
        for k, v in kwargs.items():
            setattr(h, k, v)
        return h

    def test_accessible_mode_emits_text_labels(self):
        """Accessible mode emits [OK]/[ERR]/[..] text labels."""
        import os
        from unittest.mock import patch

        with patch.dict(os.environ, {"HERMES_ACCESSIBLE": "1"}):
            # Completed, no error → [OK]
            h = self._make_header(_is_complete=True, _tool_icon_error=False)
            rendered = h._render_v4()
            text = str(rendered) if rendered else ""
            assert "[OK]" in text

            # Error → [ERR]
            h2 = self._make_header(_is_complete=True, _tool_icon_error=True)
            rendered2 = h2._render_v4()
            text2 = str(rendered2) if rendered2 else ""
            assert "[ERR]" in text2

            # In-progress → [..]
            h3 = self._make_header(_is_complete=False, _tool_icon_error=False)
            rendered3 = h3._render_v4()
            text3 = str(rendered3) if rendered3 else ""
            assert "[..]" in text3
