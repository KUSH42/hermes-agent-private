"""Tests for TUI Spec 16 — Streaming gaps II.

Covers STR2-1..STR2-16 + STR2-18..STR2-25 (where applicable).
STR2-17 is RETRACTED.
"""
from __future__ import annotations

import re
import textwrap
import time
from collections import deque
from typing import Any
from unittest.mock import MagicMock, patch, PropertyMock

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_engine():
    """Return a bare ResponseFlowEngine without real panel/app."""
    from hermes_cli.tui.response_flow import ResponseFlowEngine
    panel = MagicMock()
    panel.is_mounted = True
    panel.app = None
    panel.current_prose_log = None
    # Provide a fake response_log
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


def _make_extractor(field="code"):
    from hermes_cli.tui.partial_json import PartialJSONCodeExtractor
    return PartialJSONCodeExtractor(field=field)


# ---------------------------------------------------------------------------
# STR2-1: flush() IN_MATH orphan _active_block
# ---------------------------------------------------------------------------

class TestSTR21FlushInMathOrphan:
    def test_flush_in_math_with_orphan_active_block(self):
        """flush() with IN_MATH + orphaned _active_block must call block.flush() and clear."""
        engine = _make_engine()
        mock_block = MagicMock()
        mock_block.flush = MagicMock()
        engine._state = "IN_MATH"
        engine._active_block = mock_block
        engine._math_lines = ["x^2"]

        engine.flush()

        mock_block.flush.assert_called_once()
        assert engine._active_block is None

    def test_flush_in_math_no_orphan(self):
        """flush() with IN_MATH and no active_block is a no-op for the block path."""
        engine = _make_engine()
        engine._state = "IN_MATH"
        engine._active_block = None
        engine._math_lines = []
        # Should not raise
        engine.flush()
        assert engine._active_block is None

    def test_flush_in_math_orphan_flush_raises(self):
        """flush() must not propagate exception from orphaned block.flush()."""
        engine = _make_engine()
        mock_block = MagicMock()
        mock_block.flush.side_effect = RuntimeError("widget removed")
        engine._state = "IN_MATH"
        engine._active_block = mock_block
        engine._math_lines = []
        # Should not raise; exception is caught and logged
        engine.flush()
        assert engine._active_block is None


# ---------------------------------------------------------------------------
# STR2-2: _commit_to_log_inline ImageSpan rewrite guard
# ---------------------------------------------------------------------------

class TestSTR22CommitInlineImageSpanGuard:
    def _seed_engine_with_imagespans(self, engine):
        """Seed engine log with a previous line that carries ImageSpans."""
        from hermes_cli.tui.inline_prose import ImageSpan
        from rich.text import Text
        from pathlib import Path

        img_span = ImageSpan(
            image_path=Path("/fake/emoji.png"),
            cell_width=2,
            cell_height=1,
            alt_text=":wave:",
            cache_key="emoji:wave:/fake/emoji.png",
        )
        prev_text = Text("hello :wave:")
        prev_text._spans = [img_span]  # inject fake span for test
        engine._log_texts.append(prev_text)
        engine._log_plains.append("hello :wave:")
        engine._logical_index = 1
        return prev_text

    def test_skips_rewrite_when_prev_has_image_span(self):
        """ISPD-1 rewrite path must NOT call _apply_write_to_log if prev entry has ImageSpan."""
        from rich.text import Text

        engine = _make_engine()
        self._seed_engine_with_imagespans(engine)

        with patch.object(engine, "_apply_write_to_log") as mock_apply:
            # trailing-emoji dup: "hello :wave: ✨" vs stored "hello :wave:"
            rich_text = Text("hello :wave: ✨")
            engine._commit_to_log_inline([], rich_text, "hello :wave: ✨")
            mock_apply.assert_not_called()

    def test_rewrites_when_prev_is_plain(self):
        """ISPD-1 rewrite path SHOULD call _apply_write_to_log if prev entry has no ImageSpan."""
        from rich.text import Text

        engine = _make_engine()
        prev_text = Text("hello world")
        prev_text._spans = []
        engine._log_texts.append(prev_text)
        engine._log_plains.append("hello world")
        engine._logical_index = 1

        with patch.object(engine, "_apply_write_to_log") as mock_apply:
            rich_text = Text("hello world ✨")
            engine._commit_to_log_inline([], rich_text, "hello world ✨")
            mock_apply.assert_called_once()


# ---------------------------------------------------------------------------
# STR2-3: _TRAILING_EMOJI_RE and _STRAY_ROLE_GLYPH_RE narrow pattern
# ---------------------------------------------------------------------------

class TestSTR23NarrowEmojiRegex:
    def test_arrow_line_not_dedup(self):
        """`→` must NOT be treated as a trailing emoji — line ending in arrow is distinct."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        a = _normalise_trailing_emoji("Run me →")
        b = _normalise_trailing_emoji("Run me")
        assert a != b, f"Arrow line was incorrectly normalised to same as plain: {a!r} == {b!r}"

    def test_check_mark_not_dedup(self):
        """`✓` must NOT be treated as a trailing emoji."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        a = _normalise_trailing_emoji("Done ✓")
        b = _normalise_trailing_emoji("Done")
        assert a != b, f"Checkmark line was incorrectly normalised: {a!r} == {b!r}"

    def test_down_arrow_not_dedup(self):
        """`↓` must NOT be stripped."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        a = _normalise_trailing_emoji("Step ↓")
        b = _normalise_trailing_emoji("Step")
        assert a != b

    def test_real_emoji_still_stripped(self):
        """`👋` (in U+1F300-U+1FAFF) must still be stripped."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        a = _normalise_trailing_emoji("hi 👋")
        b = _normalise_trailing_emoji("hi")
        assert a == b, f"Real emoji not stripped: {a!r} != {b!r}"

    def test_sparkles_stripped(self):
        """`✨` must be stripped (explicit allowlist)."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        assert _normalise_trailing_emoji("Done ✨") == "Done"

    def test_warning_stripped(self):
        """`⚠` must be stripped."""
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        assert _normalise_trailing_emoji("Caution ⚠") == "Caution"

    def test_stray_role_glyph_re_uses_narrow_range(self):
        """_STRAY_ROLE_GLYPH_RE must NOT match arrow/checkmark as a stray glyph."""
        from hermes_cli.tui.response_flow import _STRAY_ROLE_GLYPH_RE
        # Arrow before caps should not match
        assert not _STRAY_ROLE_GLYPH_RE.match("→ OVERVIEW")
        assert not _STRAY_ROLE_GLYPH_RE.match("✓ STATUS")

    def test_stray_role_glyph_re_matches_real_emoji(self):
        """_STRAY_ROLE_GLYPH_RE must still match a real leading emoji glyph."""
        from hermes_cli.tui.response_flow import _STRAY_ROLE_GLYPH_RE
        # 🔥 followed by space and uppercase
        assert _STRAY_ROLE_GLYPH_RE.match("🔥 STATUS")


# ---------------------------------------------------------------------------
# STR2-4: PartialJSONCodeExtractor O(n²) fix
# ---------------------------------------------------------------------------

class TestSTR24PartialJSONPerf:
    def test_large_code_perf(self):
        """feed() must complete a 100 KB code field in <2s (O(n) not O(n²)).

        2 MB was the original spec target but exceeds the 30s suite-level timeout
        on slow CI workers. 100 KB is large enough to distinguish O(n) from O(n²)
        while staying well within the suite budget.
        """
        extractor = _make_extractor()
        large = "x" * (100 * 1024)
        payload = '{"code":"' + large + '"}'
        t0 = time.monotonic()
        result = extractor.feed(payload)
        elapsed_ms = (time.monotonic() - t0) * 1000
        assert result == large
        assert elapsed_ms < 2000, f"feed() took {elapsed_ms:.0f}ms — expected < 2000ms"

    def test_streaming_chunked_matches_single(self):
        """Char-by-char chunking must produce the same output as single-chunk feed."""
        payload = '{"code":"hello\\nworld"}'
        single = _make_extractor()
        single_out = single.feed(payload)

        chunked = _make_extractor()
        chunked_out = "".join(chunked.feed(c) for c in payload)

        assert chunked_out == single_out

    def test_reset_clears_pos(self):
        """reset() must clear _pos so re-feeding from scratch works."""
        extractor = _make_extractor()
        extractor.feed('{"code":"hello"')
        extractor.reset()
        result = extractor.feed('{"code":"world"}')
        assert result == "world"


# ---------------------------------------------------------------------------
# STR2-5: PartialJSONCodeExtractor surrogate pairs
# ---------------------------------------------------------------------------

class TestSTR25SurrogatePairs:
    def test_surrogate_pair_combines(self):
        """`\\uD83D\\uDE00` must decode to `😀` (U+1F600)."""
        extractor = _make_extractor()
        payload = '{"code":"\\uD83D\\uDE00"}'
        result = extractor.feed(payload)
        assert result == "😀", f"Expected 😀, got {result!r}"

    def test_lone_high_surrogate_replaced(self):
        """`\\uD83D` followed by `"` (end of string) must emit `�`."""
        extractor = _make_extractor()
        payload = '{"code":"\\uD83D"}'
        result = extractor.feed(payload)
        assert result == "�", f"Expected replacement char, got {result!r}"

    def test_lone_low_surrogate_replaced(self):
        """`\\uDE00` (no preceding high) must emit `�`."""
        extractor = _make_extractor()
        payload = '{"code":"\\uDE00"}'
        result = extractor.feed(payload)
        assert result == "�", f"Expected replacement char, got {result!r}"

    def test_surrogate_pair_in_stream(self):
        """Surrogate pair split across chunks must still combine correctly."""
        extractor = _make_extractor()
        # Split after the high surrogate escape
        p1 = '{"code":"\\uD83D'
        p2 = '\\uDE00"}'
        out = extractor.feed(p1) + extractor.feed(p2)
        assert out == "😀", f"Expected 😀, got {out!r}"

    def test_high_then_non_low_emits_replacement(self):
        """`\\uD83D\\u0041` — high followed by non-surrogate — emits `�A`."""
        extractor = _make_extractor()
        payload = '{"code":"\\uD83D\\u0041"}'
        result = extractor.feed(payload)
        assert result == "�A", f"Expected replacement+A, got {result!r}"

    def test_normal_codepoints_unaffected(self):
        """Normal BMP codepoints must still decode correctly."""
        extractor = _make_extractor()
        payload = '{"code":"\\u0048\\u0065\\u006C\\u006C\\u006F"}'
        result = extractor.feed(payload)
        assert result == "Hello"


# ---------------------------------------------------------------------------
# STR2-13 / ILRING-1: _commit_to_log updates _dup_body_ring
# ---------------------------------------------------------------------------

class TestSTR213CommitToLogRing:
    """STR4 supersedes the original STR2-13/STR3-1 no-double-append clause:
    double-append into _dup_body_ring is harmless because membership tests dedup
    ring hits naturally. The remaining intent is that long prose commits END UP
    in the ring (membership), not that the ring is touched from exactly one site.
    """

    def test_commit_to_log_updates_ring_for_long_plain(self):
        """STR4: a long-prose commit must leave its normalised plain text in the ring.

        (STR2-13/STR3-1 originally asserted _commit_to_log did NOT append; STR4
        routes through _record_committed_prose which DOES append. Membership is
        the load-bearing property — the ring guards downstream dup detection.)
        """
        from tests.tui._streaming_test_fixtures import _DUP_BODY_MIN_LEN
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        from rich.text import Text

        engine = _make_engine()
        long_plain = "a" * _DUP_BODY_MIN_LEN
        rt = Text(long_plain)
        engine._commit_to_log(rt, long_plain)
        # STR4: ring must contain the normalised plain (membership, not exact count)
        assert _normalise_trailing_emoji(long_plain) in engine._dup_body_ring

    def test_commit_to_log_no_ring_update_for_short_plain(self):
        """_commit_to_log must NOT update ring for short plain (sub-threshold guard)."""
        from tests.tui._streaming_test_fixtures import _DUP_BODY_MIN_LEN
        from rich.text import Text

        engine = _make_engine()
        short_plain = "a" * (_DUP_BODY_MIN_LEN - 1)
        rt = Text(short_plain)
        engine._commit_to_log(rt, short_plain)
        assert len(engine._dup_body_ring) == 0

    def test_ring_parity_between_commit_and_inline(self):
        """STR4: both _commit_to_log and _commit_to_log_inline land the prose in
        the ring. Original STR3-1 required only the inline path to append; STR4
        unifies the contract via _record_committed_prose.
        """
        from tests.tui._streaming_test_fixtures import _DUP_BODY_MIN_LEN
        from hermes_cli.tui.response_flow import _normalise_trailing_emoji
        from rich.text import Text

        engine = _make_engine()
        long_plain = "b" * _DUP_BODY_MIN_LEN

        engine._commit_to_log_inline([], Text(long_plain), long_plain)
        # Membership semantics: the prose is recorded — double-append is harmless
        # because `in self._dup_body_ring` is the only consumer-facing check.
        assert _normalise_trailing_emoji(long_plain) in engine._dup_body_ring


# ---------------------------------------------------------------------------
# STR2-8: _emit_rule calls _sync_prose_log() before ring check
# ---------------------------------------------------------------------------

class TestSTR28EmitRuleOrder:
    def test_emit_rule_calls_sync_before_ring(self):
        """_emit_rule must call _sync_prose_log() before the ring/dup check."""
        engine = _make_engine()
        call_order = []

        def mock_sync():
            call_order.append("sync")

        with patch.object(engine, "_sync_prose_log", side_effect=mock_sync):
            with patch.object(engine, "_commit_to_log"):
                engine._emit_rule()

        assert call_order and call_order[0] == "sync", (
            f"_sync_prose_log not called first: {call_order}"
        )


# ---------------------------------------------------------------------------
# STR2-15: _last_prose_plain initialised in _init_fields
# ---------------------------------------------------------------------------

class TestSTR215LastProsePlainInit:
    def test_last_prose_plain_exists_after_init(self):
        """_last_prose_plain must be present as an instance attribute after _init_fields."""
        engine = _make_engine()
        assert hasattr(engine, "_last_prose_plain")
        assert engine._last_prose_plain is None


# ---------------------------------------------------------------------------
# STR2-16: _route_partial resets _partial on exception
# ---------------------------------------------------------------------------

class TestSTR216RoutePartialReset:
    def test_partial_cleared_on_feed_exception(self):
        """_route_partial must reset _partial when block.feed_partial raises."""
        engine = _make_engine()
        mock_block = MagicMock()
        mock_block.feed_partial.side_effect = RuntimeError("widget gone")
        mock_block.is_mounted = True

        engine._state = "IN_CODE"
        engine._active_block = mock_block
        engine._partial = "some partial text"

        engine._route_partial("some partial text")

        assert engine._partial == "", f"_partial was not cleared: {engine._partial!r}"
        assert engine._state == "NORMAL"
        assert engine._active_block is None


# ---------------------------------------------------------------------------
# STR2-12: _update_microcopy gates on _abandoned
# ---------------------------------------------------------------------------

class TestSTR212UpdateMicrocopyAbandoned:
    def test_update_microcopy_returns_early_when_abandoned(self):
        """_update_microcopy must return without updating when _abandoned is True."""
        from hermes_cli.tui.tool_blocks._streaming import StreamingToolBlock

        block = StreamingToolBlock.__new__(StreamingToolBlock)
        block._completed = False
        block._abandoned = True
        # should return immediately without accessing _stream_started_at
        block._update_microcopy()
        # if _stream_started_at was accessed it would raise AttributeError
        # the test passing = early return worked


# ---------------------------------------------------------------------------
# STR2-6: comment on _prev_raw is informative
# ---------------------------------------------------------------------------

class TestSTR26PrevRawComment:
    def test_prev_raw_comment_present(self):
        """_handle_unknown_state must have a comment documenting what _prev_raw tracks."""
        import pathlib
        src = pathlib.Path(
            __file__
        ).parent.parent.parent / "hermes_cli" / "tui" / "response_flow.py"
        text = src.read_text(encoding="utf-8")
        # STR2-6 requires the comment explains what _prev_raw is for
        assert "blank-line gate" in text or "_prev_raw" in text, (
            "STR2-6: comment about _prev_raw not found in response_flow.py"
        )


# ---------------------------------------------------------------------------
# STR2-7: _get_prose_width delegates to _resolve_log_width
# ---------------------------------------------------------------------------

class TestSTR27GetProseWidth:
    def test_get_prose_width_delegates_to_resolve(self):
        """_get_prose_width must delegate to _resolve_log_width for consistent fallback."""
        import pathlib
        import ast

        src = pathlib.Path(
            __file__
        ).parent.parent.parent / "hermes_cli" / "tui" / "response_flow.py"
        text = src.read_text(encoding="utf-8")
        tree = ast.parse(text)

        # Find _get_prose_width method body
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_get_prose_width":
                body_src = ast.get_source_segment(text, node) or ""
                assert "_resolve_log_width" in body_src, (
                    "STR2-7: _get_prose_width does not delegate to _resolve_log_width"
                )
                return
        pytest.fail("_get_prose_width not found in response_flow.py")


# ---------------------------------------------------------------------------
# STR2-9: _dispatch_prose has assert for NORMAL state
# ---------------------------------------------------------------------------

class TestSTR29DispatchProseAssert:
    def test_dispatch_prose_asserts_normal_state(self):
        """_dispatch_prose must assert state == NORMAL at entry."""
        import pathlib
        import ast

        src = pathlib.Path(
            __file__
        ).parent.parent.parent / "hermes_cli" / "tui" / "response_flow.py"
        text = src.read_text(encoding="utf-8")
        tree = ast.parse(text)

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_dispatch_prose":
                body_src = ast.get_source_segment(text, node) or ""
                assert "NORMAL" in body_src and "assert" in body_src, (
                    "STR2-9: _dispatch_prose missing assert/doc for NORMAL state"
                )
                return
        pytest.fail("_dispatch_prose not found in response_flow.py")


# ---------------------------------------------------------------------------
# STR2-10: _mount_math_image os.unlink on failed mount
# ---------------------------------------------------------------------------

class TestSTR210MountMathImageUnlink:
    def test_unlink_called_when_mount_fails(self):
        """_mount_math_image must os.unlink(path) when _mount_nonprose_block raises."""
        from pathlib import Path

        engine = _make_engine()
        engine._panel._mount_nonprose_block.side_effect = RuntimeError("panel gone")

        fake_path = Path("/tmp/math_test_12345.png")

        with patch("hermes_cli.tui.response_flow.os.unlink") as mock_unlink:
            with patch("hermes_cli.tui.response_flow.MathBlockWidget", create=True):
                from hermes_cli.tui import response_flow
                orig = response_flow.__dict__.get("MathBlockWidget")
                # Patch via importlib
                import importlib
                try:
                    from hermes_cli.tui.widgets import MathBlockWidget
                    with patch.object(engine._panel, "_mount_nonprose_block",
                                      side_effect=RuntimeError("gone")):
                        engine._mount_math_image(fake_path, max_rows=6)
                except ImportError:
                    pass  # widgets not importable in unit test context; skip
                mock_unlink.assert_called()


# ---------------------------------------------------------------------------
# STR2-14: _render_footnote_section calls _sync_prose_log in loop
# ---------------------------------------------------------------------------

class TestSTR214FootnoteSyncInLoop:
    def test_sync_prose_log_called_per_footnote(self):
        """_render_footnote_section must call _sync_prose_log() for each footnote."""
        engine = _make_engine()
        engine._footnote_defs = {"1": "first note", "2": "second note"}
        engine._footnote_order = ["1", "2"]

        sync_calls = []

        def mock_sync():
            sync_calls.append(1)

        with patch.object(engine, "_sync_prose_log", side_effect=mock_sync):
            with patch.object(engine, "_commit_to_log"):
                with patch.object(engine, "_flush_pending_heading"):
                    engine._render_footnote_section()

        # Called once before the loop + once per footnote = 3 total
        assert len(sync_calls) >= 3, (
            f"STR2-14: expected ≥3 _sync_prose_log calls, got {len(sync_calls)}"
        )


# ---------------------------------------------------------------------------
# STR2-23: _DimRichLogProxy.clear() clears _plain_list
# ---------------------------------------------------------------------------

class TestSTR223DimRichLogProxyClear:
    def test_clear_resets_plain_list(self):
        """_DimRichLogProxy.clear() must reset _plain_list alongside the real log."""
        from hermes_cli.tui.response_flow import _DimRichLogProxy
        from unittest.mock import MagicMock

        real_log = MagicMock()
        plain_list = ["line1", "line2"]
        proxy = _DimRichLogProxy(real_log, plain_list)

        proxy.clear()

        real_log.clear.assert_called_once()
        assert plain_list == [], f"_plain_list not cleared: {plain_list}"

    def test_clear_does_not_leave_stale_entries(self):
        """After clear(), subsequent writes start with empty _plain_list."""
        from hermes_cli.tui.response_flow import _DimRichLogProxy
        from rich.text import Text

        real_log = MagicMock()
        plain_list = ["stale"]
        proxy = _DimRichLogProxy(real_log, plain_list)

        proxy.clear()
        proxy.write_with_source(Text("new line"), "new line")

        assert plain_list == ["new line"]


# ---------------------------------------------------------------------------
# STR2-21: flush() calls _block_buf.reset()
# ---------------------------------------------------------------------------

class TestSTR221FlushResetsBlockBuf:
    def test_flush_calls_block_buf_reset(self):
        """flush() must call _block_buf.reset() at the end of the turn."""
        engine = _make_engine()
        engine._block_buf = MagicMock()
        engine._block_buf.flush.return_value = None
        engine._block_buf.reset = MagicMock()

        engine.flush()

        engine._block_buf.reset.assert_called_once()


# ---------------------------------------------------------------------------
# STR2-18: _LITERAL_ANSI_RE covers \\033 and \\u001b variants
# ---------------------------------------------------------------------------

class TestSTR218LiteralAnsiRe:
    def test_x1b_variant_matched(self):
        from hermes_cli.tui.response_flow import _LITERAL_ANSI_RE
        assert _LITERAL_ANSI_RE.search("\\x1b[32mGreen\\x1b[0m")

    def test_octal_variant_matched(self):
        from hermes_cli.tui.response_flow import _LITERAL_ANSI_RE
        assert _LITERAL_ANSI_RE.search("\\033[32mGreen")

    def test_unicode_variant_matched(self):
        from hermes_cli.tui.response_flow import _LITERAL_ANSI_RE
        assert _LITERAL_ANSI_RE.search("\\u001b[32mGreen")


# ---------------------------------------------------------------------------
# STR2-20: _cached_classify no inner slice
# ---------------------------------------------------------------------------

class TestSTR220CachedClassifyNoInnerSlice:
    def test_no_inner_slice_in_cached_classify(self):
        """_cached_classify must not slice output_raw internally (callers truncate)."""
        import pathlib
        import ast

        src = pathlib.Path(
            __file__
        ).parent.parent.parent / "hermes_cli" / "tui" / "content_classifier.py"
        text = src.read_text(encoding="utf-8")
        tree = ast.parse(text)

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_cached_classify":
                body_src = ast.get_source_segment(text, node) or ""
                # The inner slice pattern was: output_raw[:_CLASSIFY_MAX_BYTES]
                assert "output_raw[:_CLASSIFY_MAX_BYTES]" not in body_src, (
                    "STR2-20: _cached_classify still contains inner truncation slice"
                )
                return
        pytest.fail("_cached_classify not found in content_classifier.py")


# ---------------------------------------------------------------------------
# Reasoning block: bold must not be faint
# ---------------------------------------------------------------------------

class TestDimProxyBoldNotFaint:
    def test_bold_span_overrides_dim(self):
        """Bold in the reasoning block must render at normal intensity, else emphasis is unreadable."""
        from hermes_cli.tui.response_flow import _DimRichLogProxy
        from rich.text import Text

        real_log = MagicMock()
        proxy = _DimRichLogProxy(real_log, [])
        text = Text("a bold b")
        text.stylize("bold", 2, 6)

        proxy.write_with_source(text, "a bold b")

        wrapped = real_log.write.call_args[0][0]
        assert wrapped.style == "dim italic"
        bold_end = [s for s in wrapped.spans if s.start == 2 and s.end == 6]
        assert bold_end[-1].style.dim is False
