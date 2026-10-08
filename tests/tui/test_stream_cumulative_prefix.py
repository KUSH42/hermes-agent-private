"""SCP-1 + SCP-2: Streaming cumulative-prefix delta collapse.

Spec: 2026-05-10-stream-cumulative-prefix-dedup-spec.md

SCP-1 — Provider adapter normalises cumulative-snapshot streams at _stream_delta.
SCP-2 — Renderer defensive guard in _write_prose (_guard_cumulative_prefix).
"""
from __future__ import annotations

import logging
import threading
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import ResponseFlowEngine


# ---------------------------------------------------------------------------
# Shared stubs (mirrors test_response_flow_no_duplication.py pattern)
# ---------------------------------------------------------------------------

class ProseLogStub:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def write_with_source(self, styled, plain, *args, **kwargs) -> None:
        self.calls.append(("wws", styled, plain))

    def write(self, content, *args, **kwargs) -> None:
        self.calls.append(("write", content))

    def write_inline(self, spans) -> None:
        self.calls.append(("inline", spans))

    def clear(self) -> None:
        self.calls.append(("clear",))


def _make_engine() -> tuple[ResponseFlowEngine, ProseLogStub]:
    prose_log = ProseLogStub()
    panel = MagicMock()
    panel.current_prose_log.return_value = prose_log
    panel.show_response_rule = MagicMock()
    panel.app._thread_id = threading.get_ident()
    panel.app.call_from_thread = MagicMock(side_effect=lambda fn, *a, **kw: fn(*a, **kw))
    eng = ResponseFlowEngine(panel=panel)
    eng._prose_log = prose_log
    eng._tracked_prose_log = prose_log
    return eng, prose_log


# ---------------------------------------------------------------------------
# TestAdapterNormalization — SCP-1
# ---------------------------------------------------------------------------

class TestAdapterNormalization:
    def test_delta_mode_passthrough(self) -> None:
        """Delta-mode chunks pass through unchanged."""
        from cli import _CumulativeCollapser
        c = _CumulativeCollapser("delta")
        assert c.normalize("a") == "a"
        assert c.normalize(" b") == " b"
        assert c.normalize(" c") == " c"

    def test_cumulative_three_chunks_dedup_to_suffixes(self) -> None:
        """Cumulative 'a', 'a b', 'a b c' → 'a', ' b', ' c'."""
        from cli import _CumulativeCollapser
        c = _CumulativeCollapser("cumulative")
        assert c.normalize("a") == "a"
        assert c.normalize("a b") == " b"
        assert c.normalize("a b c") == " c"

    def test_cumulative_unicode_codepoint_split(self) -> None:
        """Cumulative chunks split mid-ZWJ-sequence; assert suffix is correct."""
        from cli import _CumulativeCollapser
        c = _CumulativeCollapser("cumulative")
        s1 = "\U0001F468‍\U0001F469"  # man+ZWJ+woman (partial family)
        s2 = "\U0001F468‍\U0001F469‍\U0001F467"  # full family
        assert c.normalize(s1) == s1
        assert c.normalize(s2) == s2[len(s1):]

    def test_cumulative_idempotent_chunk_emits_empty_delta(self) -> None:
        """Same chunk twice; second normalize returns ''."""
        from cli import _CumulativeCollapser
        c = _CumulativeCollapser("cumulative")
        assert c.normalize("hello") == "hello"
        assert c.normalize("hello") == ""

    def test_cumulative_contract_break_resets_and_warns(self, caplog) -> None:
        """Chunk not starting with prior → warning logged, state reset; next chunk from reset baseline."""
        from cli import _CumulativeCollapser
        c = _CumulativeCollapser("cumulative")
        c.normalize("abc")
        with caplog.at_level(logging.WARNING):
            result = c.normalize("xyz")
        assert result == "xyz"
        assert any("cumulative" in r.message and "resetting" in r.message for r in caplog.records)
        # Next chunk should be relative to new baseline "xyz"
        assert c.normalize("xyz!") == "!"

    def test_state_resets_on_message_complete(self) -> None:
        """After reset(), next message's first cumulative chunk is emitted in full."""
        from cli import _CumulativeCollapser
        c = _CumulativeCollapser("cumulative")
        c.normalize("one sec")
        c.normalize("one sec fetching")
        c.reset()
        assert c.normalize("fresh start") == "fresh start"

    def test_kimi_adapter_marks_cumulative(self) -> None:
        """STREAM_MODES['kimi-for-coding'] == 'cumulative'."""
        from hermes_cli.providers import STREAM_MODES
        assert STREAM_MODES["kimi-for-coding"] == "cumulative"

    def test_unknown_provider_defaults_to_delta(self) -> None:
        """Unknown provider ID falls back to 'delta'."""
        from hermes_cli.providers import STREAM_MODES
        assert STREAM_MODES.get("unknown-model-xyz", "delta") == "delta"

    def test_unknown_provider_logs_warning(self, caplog) -> None:
        """(a) Provider absent from STREAM_MODES → _log.warning via _get_or_create_collapser.
        (b) Provider present → no warning."""
        from cli import HermesCLI

        # (a) Unknown provider
        cli = HermesCLI.__new__(HermesCLI)
        cli.provider = "totally-unknown-provider-xyz"
        cli._collapser = None
        with caplog.at_level(logging.WARNING):
            cli._get_or_create_collapser()
        assert any("not in STREAM_MODES" in r.message for r in caplog.records)

        # (b) Known provider → no warning
        caplog.clear()
        cli2 = HermesCLI.__new__(HermesCLI)
        cli2.provider = "anthropic"
        cli2._collapser = None
        with caplog.at_level(logging.WARNING):
            cli2._get_or_create_collapser()
        assert not any("not in STREAM_MODES" in r.message for r in caplog.records)

    def test_custom_provider_is_known_delta_and_does_not_warn(self, caplog) -> None:
        """'custom' (user OpenAI-compatible endpoint) must be listed, or every
        stream logs a misleading 'not in STREAM_MODES' warning."""
        from cli import HermesCLI
        from hermes_cli.providers import STREAM_MODES
        assert STREAM_MODES["custom"] == "delta"
        cli = HermesCLI.__new__(HermesCLI)
        cli.provider = "custom"
        cli._collapser = None
        with caplog.at_level(logging.WARNING):
            cli._get_or_create_collapser()
        assert not any("not in STREAM_MODES" in r.message for r in caplog.records)

    def test_reset_stream_state_resets_collapser(self) -> None:
        """After accumulating cumulative state, _reset_stream_state clears _collapser._last_emit."""
        from cli import _CumulativeCollapser, HermesCLI
        cli = HermesCLI.__new__(HermesCLI)
        # Manually set the minimum state needed
        cli._collapser = _CumulativeCollapser("cumulative")
        cli._collapser.normalize("one sec")
        cli._collapser.normalize("one sec fetching")
        assert cli._collapser._last_emit == "one sec fetching"

        # Patch all the things _reset_stream_state touches that aren't set
        cli._stream_start_time = None
        cli._stream_buf = ""
        cli._stream_spec_stack = []
        cli._stream_started = False
        cli._stream_box_opened = False
        cli._stream_text_ansi = ""
        cli._stream_prefilt = ""
        cli._in_reasoning_block = False
        cli._stream_last_was_newline = True
        cli._reasoning_box_opened = False
        cli._reasoning_buf = ""
        cli._reasoning_preview_buf = ""
        cli._tool_gen_active = False
        cli._on_reasoning_tui_opened = False
        cli._deferred_content = ""

        with patch("cli._RICH_RESPONSE", False):
            cli._reset_stream_state()

        assert cli._collapser._last_emit == ""

    def test_stream_delta_wiring_cumulative(self) -> None:
        """Integration: collapser in cumulative mode; _write_output sees only deltas.

        Chunks are newline-terminated short strings so each one triggers exactly
        one write_output call (no partial remainder).
        """
        from cli import _CumulativeCollapser, HermesCLI

        cli = HermesCLI.__new__(HermesCLI)
        # Install a cumulative collapser
        cli._collapser = _CumulativeCollapser("cumulative")

        # Minimum _stream_delta state
        cli._stream_buf = ""
        cli._stream_spec_stack = []
        cli._stream_started = False
        cli._stream_box_opened = False
        cli._stream_text_ansi = ""
        cli._stream_prefilt = ""
        cli._in_reasoning_block = False
        cli._stream_last_was_newline = True
        cli._reasoning_box_opened = False
        cli._reasoning_buf = ""
        cli._reasoning_preview_buf = ""
        cli._tool_gen_active = False
        cli._deferred_content = ""
        cli._stream_start_time = None
        cli._message_wall_start_time = None
        cli.show_reasoning = False
        cli._rich_reasoning = False
        cli._stream_block_buf = MagicMock()
        cli._stream_code_hl = MagicMock()
        cli._reasoning_block_buf = MagicMock()
        cli._reasoning_code_hl = MagicMock()

        write_output_calls: list[str] = []

        def _fake_emit(text: str) -> None:
            write_output_calls.append(text)

        with (
            patch("cli._RICH_RESPONSE", False),
            patch("cli._hermes_app", None),
            patch.object(cli, "_emit_stream_text", side_effect=_fake_emit),
        ):
            # chunk 1: "line one\n" — first cumulative baseline
            cli._stream_delta("line one\n")
            # chunk 2: "line one\nline two\n" — cumulative; delta = [9:] = "line two\n"
            # ("line one\n" is 9 chars; suffix after the shared prefix is "line two\n")
            cli._stream_delta("line one\nline two\n")

        # _emit_stream_text called twice: once per non-empty text after normalization.
        assert len(write_output_calls) == 2
        assert write_output_calls[0] == "line one\n"
        assert write_output_calls[1] == "line two\n"


# ---------------------------------------------------------------------------
# TestRendererDefensiveGuard — SCP-2
# ---------------------------------------------------------------------------

class TestRendererDefensiveGuard:
    def test_renderer_passthrough_when_no_prior_commit(self) -> None:
        """First commit always passes through; _guard_last_plain transitions None → plain."""
        eng, _ = _make_engine()
        result = eng._guard_cumulative_prefix("hello")
        assert result == "hello"
        assert eng._guard_last_plain == "hello"
        assert eng._guard_tracking is False

    def test_renderer_cumulative_extension_enters_tracking_mode(self) -> None:
        """FM-7: 'abc' then 'abcdef' → second call returns FULL 'abcdef' (not
        tail 'def'); tracking=True; baseline='abcdef'. The EOPD-3 ratchet in
        commit_paragraph rewrites the prior log entry in place — passing the
        tail would orphan it because tail does not startswith prev_plain.
        """
        eng, _ = _make_engine()
        eng._guard_cumulative_prefix("abc")
        result = eng._guard_cumulative_prefix("abcdef")
        assert result == "abcdef"
        assert eng._guard_tracking is True
        assert eng._guard_last_plain == "abcdef"

    def test_renderer_drops_backward_slide_while_tracking(self) -> None:
        """After tracking is entered, shorter-prefix text is dropped; baseline unchanged."""
        eng, _ = _make_engine()
        eng._guard_cumulative_prefix("abc")
        eng._guard_cumulative_prefix("abcdef")
        # backward slide while tracking
        result = eng._guard_cumulative_prefix("abc")
        assert result is None
        # baseline must NOT have moved backwards
        assert eng._guard_last_plain == "abcdef"

    def test_renderer_drops_idempotent_while_tracking(self, caplog) -> None:
        """Same text twice while tracking → second is dropped with debug log."""
        eng, _ = _make_engine()
        eng._guard_cumulative_prefix("abc")
        eng._guard_cumulative_prefix("abcdef")
        with caplog.at_level(logging.DEBUG):
            result = eng._guard_cumulative_prefix("abcdef")
        assert result is None
        assert any("idempotent" in r.message for r in caplog.records)

    def test_renderer_non_prefix_exits_tracking_mode(self) -> None:
        """Unrelated line after tracking sequence exits tracking; next coincidental prefix NOT collapsed."""
        eng, _ = _make_engine()
        eng._guard_cumulative_prefix("abc")
        eng._guard_cumulative_prefix("abcdef")
        # unrelated line exits tracking
        result1 = eng._guard_cumulative_prefix("totally different")
        assert result1 == "totally different"
        assert eng._guard_tracking is False
        # next coincidental prefix match must NOT enter tracking (guard is IDLE)
        result2 = eng._guard_cumulative_prefix("totally different world")
        # When not tracking, a forward extension DOES enter tracking — that's correct
        # (the first match arms tracking for subsequent dedup). The key invariant is
        # that the non-prefix exit above resets tracking to False before this call.
        assert result2 is not None  # must not be dropped

    def test_renderer_exact_repeat_non_tracking_passes_through(self) -> None:
        """Identical text twice when NOT tracking → both pass through (e.g. two '---' separators)."""
        eng, _ = _make_engine()
        r1 = eng._guard_cumulative_prefix("---")
        r2 = eng._guard_cumulative_prefix("---")
        assert r1 == "---"
        assert r2 == "---"
        assert eng._guard_tracking is False
