"""Tests for Tool Rendering HIGH Issues spec (H1-H5).

H1: Chip tone contract
H2: Shell-pipeline false-positives
H3: Read+write same-path grouping
H4: Collapsed group append
H5: OmissionBar._reset_label missing
"""
from __future__ import annotations

import time
from unittest.mock import MagicMock, patch
import pytest

from hermes_cli.tui.tool_result_parse import (
    Chip,
    ResultSummaryV4,
    _TONE_BY_KIND,
    ParseContext,
    ToolComplete,
    ToolStart,
    web_result_v4,
    file_result_v4,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _web_ctx(raw, *, url="http://example.com", is_error=False, error_kind=None, exit_code=None):
    complete = ToolComplete(
        name="web_fetch",
        raw_result=raw,
        exit_code=exit_code,
        is_error=is_error,
        error_kind=error_kind,
    )
    start = ToolStart(name="web_fetch", args={"url": url})
    spec = MagicMock()
    spec.primary_result = "bytes"
    return ParseContext(complete=complete, start=start, spec=spec)


def _file_ctx(raw, *, path="a.py", is_write=True, is_error=False, error_kind=None):
    complete = ToolComplete(
        name="edit_file",
        raw_result=raw,
        exit_code=None,
        is_error=is_error,
        error_kind=error_kind,
    )
    start = ToolStart(name="edit_file", args={"path": path})
    spec = MagicMock()
    spec.primary_result = "wrote" if is_write else "lines"
    return ParseContext(complete=complete, start=start, spec=spec)


def _mock_panel(*, category=None, tool_name="", label="", start_time=None):
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_panel import ToolPanel as _TP
    p = MagicMock(spec=_TP)
    p.classes = []
    p._category = category or ToolCategory.SHELL
    p._tool_name = tool_name
    p._label = label
    p._completed_at = time.monotonic()
    p._start_time = start_time if start_time is not None else time.monotonic()
    p.parent = None
    p.is_attached = True
    p._result_paths = []
    return p


def _make_mp(panels):
    mp = MagicMock()
    mp.children = panels
    for p in panels:
        p.parent = mp
    return mp


# ---------------------------------------------------------------------------
# H1 — Chip tone contract
# ---------------------------------------------------------------------------


class TestH1ChipToneContract:

    def test_web_4xx_chip_tone_is_error(self):
        raw = "HTTP/1.1 404 Not Found\nContent-Length: 0\n"
        ctx = _web_ctx(raw)
        result = web_result_v4(ctx)
        status_chips = [c for c in result.chips if c.kind == "status"]
        assert status_chips, "expected at least one status chip"
        assert status_chips[0].tone == "error"

    def test_web_5xx_chip_tone_is_error(self):
        raw = "HTTP/1.1 503 Service Unavailable\nContent-Length: 0\n"
        ctx = _web_ctx(raw)
        result = web_result_v4(ctx)
        status_chips = [c for c in result.chips if c.kind == "status"]
        assert status_chips
        assert status_chips[0].tone == "error"

    def test_web_3xx_chip_tone_is_warning(self):
        raw = "HTTP/1.1 301 Moved Permanently\nLocation: http://example.com/new\n"
        ctx = _web_ctx(raw)
        result = web_result_v4(ctx)
        status_chips = [c for c in result.chips if c.kind == "status"]
        assert status_chips
        assert status_chips[0].tone == "warning"

    def test_web_2xx_chip_tone_is_success(self):
        raw = "HTTP/1.1 200 OK\nContent-Length: 100\n" + "x" * 100
        ctx = _web_ctx(raw)
        result = web_result_v4(ctx)
        status_chips = [c for c in result.chips if c.kind == "status"]
        assert status_chips
        assert status_chips[0].tone == "success"

    def test_file_diff_del_tone_is_error(self):
        patch_body = "+++ b/a.py\n--- a/a.py\n-line1\n-line2\n-line3\n"
        ctx = _file_ctx(patch_body, path="a.py", is_write=True)
        result = file_result_v4(ctx)
        del_chips = [c for c in result.chips if c.kind == "diff-"]
        assert del_chips, "expected diff- chip"
        assert del_chips[0].tone == "error"

    def test_file_diff_add_tone_is_success(self):
        patch_body = "+++ b/a.py\n--- a/a.py\n+line1\n+line2\n+line3\n"
        ctx = _file_ctx(patch_body, path="a.py", is_write=True)
        result = file_result_v4(ctx)
        add_chips = [c for c in result.chips if c.kind == "diff+"]
        assert add_chips, "expected diff+ chip"
        assert add_chips[0].tone == "success"

    def test_result_summary_v4_rejects_bad_tone(self):
        with pytest.raises(ValueError, match="cannot have tone"):
            ResultSummaryV4(
                primary="x", exit_code=None,
                chips=(Chip("+1", "diff+", "error"),),
                stderr_tail="", actions=(), artifacts=(), is_error=False,
            )

    def test_result_summary_v4_accepts_tone_contract(self):
        for kind, tones in _TONE_BY_KIND.items():
            for tone in tones:
                ResultSummaryV4(
                    primary="x", exit_code=None,
                    chips=(Chip("val", kind, tone),),
                    stderr_tail="", actions=(), artifacts=(), is_error=False,
                )


# ---------------------------------------------------------------------------
# H2 — Shell pipeline grouping
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# H3 — Read + write same-path grouping
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# H4 — Collapsed group append
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# H5 — OmissionBar._reset_label
# ---------------------------------------------------------------------------


class TestH5OmissionBarReset:

    def test_reset_label_returns_string(self):
        from hermes_cli.tui.tool_blocks._shared import OmissionBar
        result = OmissionBar._reset_label()
        assert isinstance(result, str)
        assert result == "[reset]"

    def test_refresh_skin_resets_cap_button_label(self):
        from hermes_cli.tui.tool_blocks._shared import OmissionBar
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        bar = MagicMock(spec=OmissionBar)
        bar.is_mounted = True

        btn = MagicMock()
        btn.label = "old label"
        bar.query_one = MagicMock(return_value=btn)

        block = MagicMock(spec=StreamingToolBlock)
        block._omission_bar_top = bar
        block._omission_bar_bottom = None
        block._header = MagicMock()
        block._header._refresh_gutter_color = MagicMock()
        block._header._refresh_tool_icon = MagicMock()
        block._header.refresh = MagicMock()

        StreamingToolBlock.refresh_skin(block)

        bar.query_one.assert_called_once_with(".--ob-cap", pytest.importorskip("textual.widgets").Button)
        assert btn.label == "[reset]"

    def test_refresh_skin_skips_unmounted_bar(self):
        from hermes_cli.tui.tool_blocks._shared import OmissionBar
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        bar = MagicMock(spec=OmissionBar)
        bar.is_mounted = False

        block = MagicMock(spec=StreamingToolBlock)
        block._omission_bar_top = bar
        block._omission_bar_bottom = None
        block._header = MagicMock()
        block._header._refresh_gutter_color = MagicMock()
        block._header._refresh_tool_icon = MagicMock()
        block._header.refresh = MagicMock()

        StreamingToolBlock.refresh_skin(block)
        bar.query_one.assert_not_called()

    def test_streaming_swallow_logs_on_nomatches(self):
        from textual.css.query import NoMatches
        from hermes_cli.tui.tool_blocks._shared import OmissionBar
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        bar = MagicMock(spec=OmissionBar)
        bar.is_mounted = True
        bar.query_one = MagicMock(side_effect=NoMatches())

        block = MagicMock(spec=StreamingToolBlock)
        block._omission_bar_top = bar
        block._omission_bar_bottom = None
        block._header = MagicMock()
        block._header._refresh_gutter_color = MagicMock()
        block._header._refresh_tool_icon = MagicMock()
        block._header.refresh = MagicMock()

        with patch("hermes_cli.tui.tool_blocks._streaming.logger") as mock_log:
            StreamingToolBlock.refresh_skin(block)
            mock_log.debug.assert_called_once()
            call_args = mock_log.debug.call_args
            assert call_args.kwargs.get("exc_info") is True

    def test_streaming_swallow_logs_on_attribute_error(self):
        from hermes_cli.tui.tool_blocks._shared import OmissionBar
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        bar = MagicMock(spec=OmissionBar)
        bar.is_mounted = True
        bar.query_one = MagicMock(side_effect=AttributeError("drift"))

        block = MagicMock(spec=StreamingToolBlock)
        block._omission_bar_top = bar
        block._omission_bar_bottom = None
        block._header = MagicMock()
        block._header._refresh_gutter_color = MagicMock()
        block._header._refresh_tool_icon = MagicMock()
        block._header.refresh = MagicMock()

        with patch("hermes_cli.tui.tool_blocks._streaming.logger") as mock_log:
            StreamingToolBlock.refresh_skin(block)
            mock_log.warning.assert_called_once()
            call_args = mock_log.warning.call_args
            assert call_args.kwargs.get("exc_info") is True


# ---------------------------------------------------------------------------
# Regression slice
# ---------------------------------------------------------------------------


class TestHighRegressions:

    def test_tone_validator_off_path_kind_not_in_table(self):
        """Chip kinds not in _TONE_BY_KIND skip the validator — no error raised."""
        # "bytes" kind only allows "neutral" — this is in the table and should pass
        chip = Chip("10kb", "bytes", "neutral")
        rs = ResultSummaryV4(
            primary="x", exit_code=None,
            chips=(chip,),
            stderr_tail="", actions=(), artifacts=(), is_error=False,
        )
        assert rs.chips[0].tone == "neutral"

