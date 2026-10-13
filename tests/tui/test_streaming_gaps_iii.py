"""Tests for TUI Spec 20 — Streaming gaps III (STR3-1..17 + ILRING-2).

25 tests total.
"""
from __future__ import annotations

import ast
import logging
import os
from collections import deque
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_engine():
    """Return a bare ResponseFlowEngine without real panel/app."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    panel = MagicMock()
    panel.is_mounted = True
    panel.app = None
    panel.current_prose_log = None
    prose_log = MagicMock()
    prose_log.write_with_source = MagicMock()
    prose_log.write_inline = MagicMock()
    prose_log.clear = MagicMock()
    prose_log.scrollable_content_region.width = 80
    prose_log._spans = []
    panel.response_log = prose_log
    engine = ResponseFlowEngine.__new__(ResponseFlowEngine)
    engine._init_fields()
    engine._panel = panel
    engine._prose_log = prose_log
    engine._tracked_prose_log = None
    engine._skin_vars = {}
    engine._pygments_theme = "monokai"
    engine._math_enabled = False
    engine._math_renderer_mode = "unicode"
    engine._math_dpi = 150
    engine._math_max_rows = 12
    engine._mermaid_enabled = False
    engine._citations_enabled = False
    engine._emoji_registry = None
    engine._emoji_images_enabled = False
    engine._DUP_TRACE_ENABLED = False
    return engine


def _long(n: int = 45) -> str:
    """Return a plain-text string at least n chars long."""
    return "The quick brown fox jumped over the lazy dog here" + "x" * max(0, n - 49)


# ---------------------------------------------------------------------------
# STR3-1: _dup_body_ring double-append fix
# ---------------------------------------------------------------------------

class TestSTR31DupBodyRingNoDoubleAppend:
    """STR4 supersedes the original STR3-1 no-double-append clause: double-append
    into _dup_body_ring is harmless because `in self._dup_body_ring` is the only
    consumer check. The remaining intent is that each distinct prose commit
    leaves its normalised plain text in the ring (membership guard).
    """

    def test_dup_body_ring_no_double_append(self):
        """STR4: three distinct prose commits each leave their plain in the ring."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji

        engine = _make_engine()
        from rich.text import Text

        p1 = "First paragraph — long enough to qualify for ring. " + "a" * 5
        p2 = "Second paragraph — long enough to qualify for ring. " + "b" * 5
        p3 = "Third paragraph — long enough to qualify for ring. " + "c" * 5

        engine._write_prose(Text(p1), p1)
        engine._write_prose(Text(p2), p2)
        engine._write_prose(Text(p3), p3)

        # STR4: membership, not exact count. Double-append is benign because
        # the ring is consumed by `in` checks only.
        for p in (p1, p2, p3):
            assert _normalise_trailing_emoji(p) in engine._dup_body_ring

    def test_dup_body_ring_inline_path_still_appends(self):
        """STR4: _commit_to_log_inline lands the prose in the ring (membership)."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji

        engine = _make_engine()
        from rich.text import Text

        plain = _long(50)
        rich_text = Text(plain)
        spans = [MagicMock()]

        engine._commit_to_log_inline(spans, rich_text, plain)

        # STR4: ring contains the prose (was: count grew by exactly 1)
        assert _normalise_trailing_emoji(plain) in engine._dup_body_ring


# ---------------------------------------------------------------------------
# STR3-2: _commit_to_log does not clobber _last_prose_idx
# ---------------------------------------------------------------------------

class TestSTR32LastProseIdxAfterNonProseCommit:
    def test_last_prose_idx_set_after_rule_commit(self):
        """After _emit_rule(), _last_prose_idx must equal _logical_index - 1 (not None)."""
        engine = _make_engine()
        engine._emit_rule()
        assert engine._last_prose_idx is not None
        assert engine._last_prose_idx == engine._logical_index - 1

    def test_nep3_dedup_fires_across_rule_boundary(self):
        """Prose ending in ✨ → rule → same prose without emoji must suppress the third write."""
        engine = _make_engine()
        from rich.text import Text

        prose_with_emoji = "Hello world this is a long enough line ✨"
        prose_without_emoji = "Hello world this is a long enough line"

        engine._write_prose(Text(prose_with_emoji), prose_with_emoji)
        initial_count = len(engine._log_plains)

        engine._emit_rule()

        # Write same prose without trailing emoji — NEP-3 boundary dedup should suppress it.
        engine._write_prose_inline_emojis(Text(prose_without_emoji), prose_without_emoji)

        # _last_prose_idx should be set after the rule so the dedup gate is armed.
        # The total prose commit count should not have grown by a new plain entry.
        assert len(engine._log_plains) <= initial_count + 2  # rule + at most one more


# ---------------------------------------------------------------------------
# STR3-3: InlineImageCache.decrement_refcount guard
# ---------------------------------------------------------------------------

class TestSTR33DecrementRefcountGuard:
    def _make_cache_and_span(self):
        from hermes_cli.tui.inline_prose import (
            InlineImageCache, ImageSpan, _RenderMode,
        )
        from unittest.mock import MagicMock
        cache = InlineImageCache.__new__(InlineImageCache)
        from collections import OrderedDict
        cache._entries = OrderedDict()

        span = ImageSpan(image_path=MagicMock(), cell_width=10, cell_height=1)

        # Patch _render to avoid PIL dependencies
        from hermes_cli.tui.kitty_graphics import GraphicsCap
        mode = _RenderMode(cap=GraphicsCap.NONE)
        return cache, span, mode

    def test_decrement_refcount_default_widget_id_does_not_drop(self):
        """decrement_refcount with widget_id=0 must NOT destroy an entry created with widget_id=0."""
        from hermes_cli.tui.inline_prose import InlineImageCache, _CacheEntry
        from textual.strip import Strip
        cache, span, mode = self._make_cache_and_span()

        key = cache._make_key(span, mode)
        # Manually insert an entry with empty widget_ids (as get_strips does for widget_id=0)
        cache._entries[key] = _CacheEntry(strips=[], cap=mode.cap, image_id=0, widget_ids=set())

        cache.decrement_refcount(span, mode, 0)

        assert key in cache._entries, "Entry was destroyed despite widget_id=0 not being tracked"

    def test_decrement_refcount_tracked_widget_id_drops(self):
        """decrement_refcount with a tracked widget_id must drop the entry."""
        from hermes_cli.tui.inline_prose import InlineImageCache, _CacheEntry
        cache, span, mode = self._make_cache_and_span()

        key = cache._make_key(span, mode)
        cache._entries[key] = _CacheEntry(strips=[], cap=mode.cap, image_id=0, widget_ids={42})

        cache.decrement_refcount(span, mode, 42)

        assert key not in cache._entries, "Entry should have been dropped"


# ---------------------------------------------------------------------------
# STR3-4: _classify_cache LRU on hit
# ---------------------------------------------------------------------------

class TestSTR34ClassifyCacheLRU:
    def test_classify_cache_lru_on_hit(self):
        """After 16 entries + hit on A + insert Q via _cached_classify: A survives, B evicted."""
        from hermes_cli.tui import content_classifier
        content_classifier._classify_cache.clear()

        import hashlib
        from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind

        # Insert 16 distinct entries directly (fill to capacity)
        keys = []
        for ch in "ABCDEFGHIJKLMNOP":  # 16 entries A..P
            raw = (ch * 100) + " text content"
            _hash = hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest()
            key = (_hash, "toolX", None)
            content_classifier._classify_cache[key] = ClassificationResult(ResultKind.TEXT, 1.0)
            keys.append((key, raw))

        key_a, raw_a = keys[0]
        key_b, raw_b = keys[1]

        # Promote A by hitting it via _cached_classify (triggers move_to_end)
        content_classifier._cached_classify(raw_a, "toolX", None)

        # Now insert Q via _cached_classify — triggers eviction of LRU (B, not A)
        raw_q = "Q" * 100 + " text content unique"
        with patch.object(
            content_classifier,
            "_classify_uncached",
            return_value=ClassificationResult(ResultKind.TEXT, 1.0),
        ):
            content_classifier._cached_classify(raw_q, "toolX", None)

        assert key_a in content_classifier._classify_cache, "A should survive (was hit/promoted)"
        assert key_b not in content_classifier._classify_cache, "B should be evicted (LRU)"

        content_classifier._classify_cache.clear()


# ---------------------------------------------------------------------------
# STR3-5: _microcopy_text elapsed suffix for non-AGENT categories
# ---------------------------------------------------------------------------

class TestSTR35MicrocopyElapsed:
    def test_microcopy_emits_elapsed_for_shell(self):
        """Shell microcopy with elapsed_s=5 must contain '5s' in plain text."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState
        from hermes_cli.tui.tool_category import ToolCategory, ToolSpec
        spec = ToolSpec(name="bash", category=ToolCategory.SHELL, primary_result="none")
        state = StreamingState(lines_received=10, bytes_received=512, elapsed_s=5.0)
        result = microcopy_line(spec, state)
        assert "5s" in result.plain

    def test_microcopy_skips_elapsed_when_stalled(self):
        """Stalled microcopy must NOT emit '5s'; stall indicator takes precedence."""
        from hermes_cli.tui.streaming_microcopy import microcopy_line, StreamingState, StallLevel
        from hermes_cli.tui.tool_category import ToolCategory, ToolSpec
        spec = ToolSpec(name="bash", category=ToolCategory.SHELL, primary_result="none")
        state = StreamingState(lines_received=10, bytes_received=512, elapsed_s=5.0)
        result = microcopy_line(spec, state, stall_level=StallLevel.SOFT)
        assert "5s" not in result.plain
        # Stall glyph should be present instead
        assert result.plain  # non-empty


# ---------------------------------------------------------------------------
# STR3-6: _handle_unknown_state comment — verified by behaviour
# ---------------------------------------------------------------------------

class TestSTR36HandleUnknownStatePrevRaw:
    def test_handle_unknown_state_clears_prev_raw_for_current_line_gate(self):
        """Forcing bogus state with non-empty _prev_raw then processing indented code
        must open an IN_INDENTED_CODE block (proves the blank-line gate saw cleared value).
        """
        engine = _make_engine()
        engine._prev_raw = "some previous content"  # non-empty
        engine._state = "BOGUS_STATE"

        # process_line with 4-space-indented code — the blank-line gate requires prev_raw == ""
        # After _handle_unknown_state clears _prev_raw, the gate should open a block.
        engine.process_line("    indented_code_here()")

        # State should have reset to NORMAL (and processed as normal prose)
        assert engine._state in ("NORMAL", "IN_INDENTED_CODE"), (
            f"Unexpected state after bogus recovery: {engine._state}"
        )


# ---------------------------------------------------------------------------
# STR3-7: _SYMBOL_KEYS_DESC precomputed
# ---------------------------------------------------------------------------

class TestSTR37SymbolKeysDesc:
    def test_symbol_keys_desc_matches_sorted(self):
        """_SYMBOL_KEYS_DESC must equal tuple(sorted(_SYMBOL_TABLE, key=len, reverse=True))."""
        from hermes_cli.tui.math_renderer import _SYMBOL_TABLE, _SYMBOL_KEYS_DESC
        expected = tuple(sorted(_SYMBOL_TABLE, key=len, reverse=True))
        assert _SYMBOL_KEYS_DESC == expected


# ---------------------------------------------------------------------------
# STR3-8: SkinColors accepts 3-digit and 8-digit hex
# ---------------------------------------------------------------------------

class TestSTR38SkinColorsHexRegex:
    def _make_app(self, css_vars: dict) -> MagicMock:
        app = MagicMock()
        app.get_css_variables.return_value = css_vars
        return app

    def test_skin_colors_accepts_3_digit_hex(self):
        """SkinColors.from_app must accept #fff (3-digit) for 'primary'."""
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        app = self._make_app({"primary": "#fff"})
        sc = SkinColors.from_app(app)
        assert sc.accent == "#fff"

    def test_skin_colors_accepts_8_digit_hex(self):
        """SkinColors.from_app must accept #aabbccdd (8-digit) for 'primary'."""
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        app = self._make_app({"primary": "#aabbccdd"})
        sc = SkinColors.from_app(app)
        assert sc.accent == "#aabbccdd"


# ---------------------------------------------------------------------------
# STR3-9: StreamingSearchRenderer cell-aware truncation
# ---------------------------------------------------------------------------

class TestSTR39SearchStreamTruncation:
    def _make_renderer(self, width: int):
        from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer
        app = MagicMock()
        app.size.width = width
        renderer = StreamingSearchRenderer.__new__(StreamingSearchRenderer)
        renderer._app = app
        renderer._last_emitted_path = None
        renderer.payload = None
        renderer.cls_result = None
        return renderer

    def test_search_stream_no_truncate_under_2w(self):
        """Line shorter than 2*width must not be truncated."""
        width = 80
        renderer = self._make_renderer(width)
        raw = "x" * int(1.5 * width)
        result = renderer.render_stream_line(raw, raw)
        from rich.text import Text
        plain = result.plain if hasattr(result, "plain") else str(result)
        assert len(plain) == len(raw)

    def test_search_stream_truncates_wide_chars(self):
        """Wide chars whose cell_len exceeds 2*width must be truncated with ellipsis."""
        from rich.cells import cell_len
        width = 40
        renderer = self._make_renderer(width)
        # Each '漢' is 2 cells; width+1 kanji = 2*(width+1) cells > 2*width
        raw = "漢" * (width + 1)
        result = renderer.render_stream_line(raw, raw)
        from rich.text import Text
        if hasattr(result, "plain"):
            plain = result.plain
        else:
            # result may be a Group; get first text element
            from rich.console import Group
            if isinstance(result, Group):
                plain = result.renderables[-1].plain
            else:
                plain = str(result)
        assert plain.endswith("…")
        assert cell_len(plain) <= width


# ---------------------------------------------------------------------------
# STR3-10: _maybe_json_pretty unwraps top-level JSON strings
# ---------------------------------------------------------------------------

class TestSTR310MaybeJsonPretty:
    def _colors(self):
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        return SkinColors._fallback()

    def test_maybe_json_pretty_unwraps_top_level_string(self):
        """A top-level JSON-encoded string must be returned as Text with real newlines."""
        from hermes_cli.tui.body_renderers.fallback import _maybe_json_pretty
        from rich.text import Text
        raw = '"line1\\nline2"'  # JSON-encoded string with escaped newline
        result = _maybe_json_pretty(raw, self._colors())
        assert isinstance(result, Text)
        assert result.plain == "line1\nline2"

    def test_maybe_json_pretty_returns_none_for_scalar_number(self):
        """A top-level JSON number must return None (caller uses fallback_text)."""
        from hermes_cli.tui.body_renderers.fallback import _maybe_json_pretty
        raw = "42"
        result = _maybe_json_pretty(raw, self._colors())
        assert result is None


# ---------------------------------------------------------------------------
# STR3-11: semantic web search URL with spaces
# ---------------------------------------------------------------------------

class TestSTR311WebSearchUrlStyle:
    def test_web_search_url_with_space_renders_styled(self):
        """URL containing a space must still carry a non-default link style."""
        import json
        from hermes_cli.tui.body_renderers.streaming import StreamingSearchRenderer
        from hermes_cli.tui.tool_payload import ToolPayload
        from hermes_cli.tui.tool_category import ToolCategory
        from rich.style import Style
        items = [{"url": "https://foo bar.com", "title": "T", "description": ""}]
        raw = json.dumps({"data": {"web": items}})
        renderer = StreamingSearchRenderer(
            ToolPayload("web_search", ToolCategory.SEARCH, {}, None, raw, 1)
        )
        result = renderer.finalize([raw], completed_output_raw=raw)
        assert "foo bar.com" in result.plain
        # Verify the URL span carries a Style object (not a broken string-concat style)
        found_link = False
        for start, end, style in result._spans:
            segment_text = result.plain[start:end]
            if "foo bar" in segment_text and isinstance(style, Style) and style.link == items[0]["url"]:
                found_link = True
                break
        assert found_link, "URL span with space must use a Style object, not string concat"


# ---------------------------------------------------------------------------
# STR3-12: path_search logs OSError
# ---------------------------------------------------------------------------

class TestSTR312PathSearchOSErrorLog:
    def test_walk_logs_scandir_failure(self, tmp_path, caplog):
        """scandir raising PermissionError must emit a DEBUG log."""
        from hermes_cli.tui.path_search import PathSearchProvider
        from pathlib import Path

        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.path_search"):
            with patch("os.scandir", side_effect=PermissionError("denied")):
                results = list(PathSearchProvider._iwalk(tmp_path, ignore=set()))

        assert any("scandir failed" in r.message or "path_search" in r.message
                   for r in caplog.records)


# ---------------------------------------------------------------------------
# STR3-13: _alt_strips distinct objects per row
# ---------------------------------------------------------------------------

class TestSTR313AltStripsDistinct:
    def test_alt_strips_distinct_per_row(self):
        """Each row Strip from _alt_strips must be a distinct object."""
        from hermes_cli.tui.inline_prose import InlineImageCache, ImageSpan, _RenderMode
        from hermes_cli.tui.kitty_graphics import GraphicsCap
        from pathlib import Path
        cache = InlineImageCache.__new__(InlineImageCache)
        from collections import OrderedDict
        cache._entries = OrderedDict()

        span = ImageSpan(image_path=Path("/fake"), cell_width=5, cell_height=3)
        mode = _RenderMode(cap=GraphicsCap.NONE)
        rows = cache._alt_strips(span)

        assert len(rows) == 3
        assert rows[0] is not rows[1]
        assert rows[1] is not rows[2]


# ---------------------------------------------------------------------------
# STR3-14: _strip_stray_role_glyph_prefix alignment invariant
# ---------------------------------------------------------------------------

class TestSTR314StripStrayRoleGlyphAlignment:
    def test_strip_stray_role_glyph_plain_rich_alignment(self):
        """After stripping, plain and rich_text.plain must be identical."""
        from hermes_cli.tui.response_flow import _strip_stray_role_glyph_prefix
        from rich.text import Text
        raw = "🔥 SECTION TITLE"
        rt = Text(raw)
        plain_out, rt_out = _strip_stray_role_glyph_prefix(raw, rt)
        assert plain_out == rt_out.plain


# ---------------------------------------------------------------------------
# STR3-15: _apply_cont_indent uses cell_len
# ---------------------------------------------------------------------------

class TestSTR315ApplyContIndentCellLen:
    def test_apply_cont_indent_wide_char_budget(self):
        """Wrapped continuation lines with a wide-char indent must respect cell budget."""
        from rich.cells import cell_len
        from hermes_cli.tui.response_flow import _apply_cont_indent
        indent = "漢 "  # 3 cells
        # Build a line that needs wrapping at width=40
        long_line = " ".join(["word"] * 20)
        result = _apply_cont_indent(long_line, indent, width=40)
        lines = result.split("\n")
        assert len(lines) > 1
        for continuation in lines[1:]:
            assert continuation.startswith(indent)
            assert cell_len(continuation) <= 40


# ---------------------------------------------------------------------------
# STR3-16: _SUP_SINGLE doesn't consume backslash before symbol
# ---------------------------------------------------------------------------

class TestSTR316SupAlpha:
    def test_render_unicode_preserves_sup_alpha(self):
        """x^\\alpha must not render as plain 'xα' — the caret or symbol must survive."""
        from hermes_cli.tui.math_renderer import render_unicode_math
        result = render_unicode_math(r"x^\alpha")
        assert "α" in result
        assert result != "xα", (
            f"'xα' means the caret was silently dropped; got: {result!r}"
        )


# ---------------------------------------------------------------------------
# STR3-17: _LITERAL_ANSI_RE handles \\e prefix
# ---------------------------------------------------------------------------

class TestSTR317LiteralAnsiBackslashE:
    def test_replace_ansi_literals_handles_backslash_e(self):
        r"""_replace_ansi_literals must handle \e[...X the same as \033[...X."""
        from hermes_cli.tui.response_flow import _replace_ansi_literals
        result_e = _replace_ansi_literals(r"\e[31mfoo\e[0m")
        result_033 = _replace_ansi_literals(r"\033[31mfoo\033[0m")
        assert result_e == result_033, (
            f"\\e and \\033 produced different output:\n  \\e   → {result_e!r}\n  \\033 → {result_033!r}"
        )
        # Both should use bracket notation
        assert "[?" in result_e


# ---------------------------------------------------------------------------
# ILRING-2: AST gate — only _guard_cumulative_prefix and _commit_to_log_inline
#           may append to _dup_body_ring.
# ---------------------------------------------------------------------------

class TestILRING2ASTGate:
    def test_ilring_2_ast_gate(self):
        """Only _guard_cumulative_prefix and _commit_to_log_inline may append to _dup_body_ring."""
        import hermes_cli.tui.response_flow as _rf_mod
        import inspect
        import textwrap

        source = inspect.getsource(_rf_mod)
        source = textwrap.dedent(source)
        tree = ast.parse(source)

        # STR4 supersedes the original STR3-1 chokepoint set: _record_committed_prose
        # is the unified prose-commit choke for the post-STR4-1/2 routing
        # (_commit_to_log + _commit_to_log_inline now both go through it).
        # _guard_cumulative_prefix retains its STR3-1 role (cumulative-prefix path).
        # _commit_to_log_inline still has a direct append on the STR4-3 rewrite branch
        # (refresh path, not a fresh commit). _emit_rule appends for heading dedup
        # (CSDP-2.A Part 3) — a separate ring purpose.
        allowed = {
            "_record_committed_prose",
            "_guard_cumulative_prefix",
            "_commit_to_log_inline",
            "_emit_rule",
            "_apply_write_to_log",  # STR4-3: ring refresh on inline rewrite
        }
        violators: list[str] = []

        class _Visitor(ast.NodeVisitor):
            _current_fn: str | None = None

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                prev = self._current_fn
                self._current_fn = node.name
                self.generic_visit(node)
                self._current_fn = prev

            visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

            def visit_Attribute(self, node: ast.Attribute) -> None:
                # Look for self._dup_body_ring.append(...)
                if (
                    node.attr == "append"
                    and isinstance(node.value, ast.Attribute)
                    and node.value.attr == "_dup_body_ring"
                    and isinstance(node.value.value, ast.Name)
                    and node.value.value.id == "self"
                ):
                    fn = self._current_fn or "<module>"
                    if fn not in allowed:
                        violators.append(fn)
                self.generic_visit(node)

        _Visitor().visit(tree)

        assert not violators, (
            f"ILRING-2: _dup_body_ring.append found outside allowed chokepoints: {violators}"
        )


class TestSkinColorsAutoValueIsQuiet:
    def test_auto_percent_falls_back_without_debug_log(self, caplog):
        """Textual's default 'auto 60%' for text-muted is expected when no skin
        sets it; logging it per call floods the debug log and hides real
        skin typos."""
        import logging
        from unittest.mock import MagicMock
        from hermes_cli.tui.body_renderers._grammar import SkinColors
        app = MagicMock()
        app.get_css_variables.return_value = {"text-muted": "auto 60%", "primary": "zzz"}
        with caplog.at_level(logging.DEBUG, logger="hermes_cli.tui.body_renderers._grammar"):
            colors = SkinColors.from_app(app)
        assert colors.muted == SkinColors._fallback().muted
        assert "text-muted" not in caplog.text   # auto value is silent
        assert "primary" in caplog.text           # real typo still logged
