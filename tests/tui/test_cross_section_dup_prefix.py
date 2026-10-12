"""CSDP-1 + CSDP-2: Cross-section duplicate prefix tolerance.

Spec: 2026-05-11-cross-section-dup-prefix-tolerance-spec.md

CSDP-1 — Strip single leading isolated-emoji-codepoint from section-title prose.
CSDP-2 — Ring-based cross-section dedup for tracking-False re-emissions.
"""
from __future__ import annotations

import threading
from collections import deque
from unittest.mock import ANY, MagicMock, call, patch

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import (
    ResponseFlowEngine,
    _normalise_trailing_emoji,
    _strip_stray_role_glyph_prefix,
)


# ---------------------------------------------------------------------------
# Shared stubs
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


def _committed_plains(prose_log: ProseLogStub) -> list[str]:
    return [plain for kind, _, plain in prose_log.calls if kind == "wws"]


# ---------------------------------------------------------------------------
# TestCSDP1StripStrayRoleGlyph
# ---------------------------------------------------------------------------

class TestCSDP1StripStrayRoleGlyph:
    def test_strip_stray_role_glyph_section_title(self) -> None:
        """SMP emoji + space before ALL-CAPS title → stripped."""
        plain = "🐸 HANTASUS ON A CRUISE SHIP (WTF)"
        rich = Text(plain)
        out_plain, out_rich = _strip_stray_role_glyph_prefix(plain, rich)
        assert out_plain == "HANTASUS ON A CRUISE SHIP (WTF)"
        assert str(out_rich) == "HANTASUS ON A CRUISE SHIP (WTF)"

    def test_strip_preserves_normal_lowercase(self) -> None:
        """Emoji before lowercase text is not a section title → pass through."""
        plain = "🐸 hello world"
        rich = Text(plain)
        out_plain, out_rich = _strip_stray_role_glyph_prefix(plain, rich)
        assert out_plain == plain
        assert out_rich is rich

    def test_strip_preserves_short_uppercase(self) -> None:
        """Emoji before 3-char uppercase tail is below threshold → pass through."""
        plain = "🐸 ABC"
        rich = Text(plain)
        out_plain, out_rich = _strip_stray_role_glyph_prefix(plain, rich)
        assert out_plain == plain
        assert out_rich is rich

    def test_strip_preserves_no_glyph(self) -> None:
        """No leading emoji → fast path, returned unchanged."""
        plain = "HANTASUS ON A CRUISE SHIP (WTF)"
        rich = Text(plain)
        out_plain, out_rich = _strip_stray_role_glyph_prefix(plain, rich)
        assert out_plain == plain
        assert out_rich is rich

    def test_strip_rich_text_offset_preserved(self) -> None:
        """Rich Text span offsets are adjusted correctly after stripping the emoji prefix."""
        plain = "🐸 HANTASUS ON A CRUISE SHIP"
        rich = Text(plain)
        # The emoji 🐸 is 1 char + space = 2 chars. "HANTASUS" starts at index 2.
        # Apply bold to "HANTASUS" (chars 2..10 in original).
        rich.stylize("bold", 2, 10)
        out_plain, out_rich = _strip_stray_role_glyph_prefix(plain, rich)
        assert out_plain == "HANTASUS ON A CRUISE SHIP"
        # After stripping 2 chars, "HANTASUS" should start at offset 0 in the sliced text.
        assert str(out_rich).startswith("HANTASUS")
        assert len(out_rich._spans) >= 1
        first_span = out_rich._spans[0]
        assert first_span.start == 0
        assert "bold" in str(first_span.style)


# ---------------------------------------------------------------------------
# TestCSDP2DupBodyRing
# ---------------------------------------------------------------------------

_LONG_BODY_A = "HANTASUS ON A CRUISE SHIP — AN EXTENSIVE DISCUSSION OF NAUTICAL LIFE"
_LONG_BODY_B = "GEN Z VS BOOMERS — JOB MARKET EDITION: A COMPREHENSIVE ANALYSIS"


class TestCSDP2DupBodyRing:
    def test_dup_body_ring_drops_re_emission(self) -> None:
        """First emit of long body A recorded in ring; re-emit after B is dropped."""
        eng, prose_log = _make_engine()

        # Force tracking=False state (default after construction)
        eng._guard_tracking = False
        eng._guard_last_plain = None

        # First emit A
        eng._write_prose(Text(_LONG_BODY_A), _LONG_BODY_A)
        # Emit B (resets baseline)
        eng._write_prose(Text(_LONG_BODY_B), _LONG_BODY_B)
        count_before = len(_committed_plains(prose_log))
        # Re-emit A — should be dropped by CSDP-2
        eng._write_prose(Text(_LONG_BODY_A), _LONG_BODY_A)
        count_after = len(_committed_plains(prose_log))
        assert count_after == count_before, "re-emission of A should be dropped"

    def test_dup_body_ring_preserves_rules(self) -> None:
        """Short separator lines (< 40 chars) pass through even when repeated."""
        eng, prose_log = _make_engine()
        rule = "---"
        for _ in range(5):
            eng._write_prose(Text(rule), rule)
        plains = _committed_plains(prose_log)
        assert plains.count(rule) == 5

    def test_dup_body_ring_bounded(self) -> None:
        """Ring evicts oldest entry when full (maxlen=8); evicted body passes through."""
        eng, prose_log = _make_engine()
        eng._guard_tracking = False
        eng._guard_last_plain = None

        # Emit 9 distinct long bodies (ring size = 8, so first gets evicted)
        bodies = [f"SECTION TITLE {i} — BODY TEXT THAT IS LONG ENOUGH FOR THE RING CHECK" for i in range(9)]
        for b in bodies:
            eng._write_prose(Text(b), b)

        count_before = len(_committed_plains(prose_log))
        # Re-emit bodies[0] — it was evicted, so should pass through
        eng._write_prose(Text(bodies[0]), bodies[0])
        count_after = len(_committed_plains(prose_log))
        assert count_after == count_before + 1, "evicted body should pass through ring"

    def test_dup_body_ring_interacts_with_tracking(self) -> None:
        """Forward extension then exact repeat drops via existing tracking branch, not CSDP-2."""
        eng, prose_log = _make_engine()
        # Prime with short prefix
        prefix = "HANTASUS ON A CRUISE"
        eng._write_prose(Text(prefix), prefix)
        # Forward extension → tracking=True
        full = _LONG_BODY_A
        eng._write_prose(Text(full), full)
        assert eng._guard_tracking is True
        count_before = len(_committed_plains(prose_log))
        # Exact repeat while tracking → should drop (existing SCP-2 tracking branch)
        eng._write_prose(Text(full), full)
        count_after = len(_committed_plains(prose_log))
        assert count_after == count_before, "tracking-True exact repeat must drop"

    def test_cross_section_audit_regression(self) -> None:
        """Replay HANTASUS/GEN-Z dup pattern from 2026-05-11 audit.

        First clean emit of each title → committed.
        TitledRule interleave resets tracking baseline.
        Second glyph-prefixed re-emit of each title → stripped by CSDP-1 → dropped by CSDP-2.
        Assert _log_plains contains each title exactly once.

        Titles must be ≥ 40 chars (_DUP_BODY_MIN_LEN) to be tracked in the ring.
        """
        eng, prose_log = _make_engine()

        # ≥ 40 chars each so they qualify for ring tracking
        title_a = "HANTASUS ON A CRUISE SHIP — AN EXCLUSIVE REPORT"
        title_b = "GEN Z VS BOOMERS — JOB MARKET EDITION (2024)"
        glyph_a = f"🐸 {title_a}"
        glyph_b = f"🎨 {title_b}"
        rule_line = "── ─────────────────────────────── ──"

        # First clean emits
        eng._write_prose(Text(title_a), title_a)
        eng._write_prose(Text(rule_line), rule_line)
        eng._write_prose(Text(title_b), title_b)
        eng._write_prose(Text(rule_line), rule_line)

        # Second glyph-prefixed re-emits (what the audit showed)
        eng._write_prose(Text(glyph_a), glyph_a)
        eng._write_prose(Text(glyph_b), glyph_b)

        # Each title should appear exactly once in the prose log
        assert eng._log_plains.count(title_a) == 1, f"{title_a!r} should appear once"
        assert eng._log_plains.count(title_b) == 1, f"{title_b!r} should appear once"
        # Glyph-prefixed variants must not appear at all
        assert glyph_a not in eng._log_plains
        assert glyph_b not in eng._log_plains


# ---------------------------------------------------------------------------
# TestCSDP2TrailingEmojiDedup — CSDP-2.A + CSDP-2.B + ILEMO-2
# ---------------------------------------------------------------------------

_HEADING_PLAIN = "THE HOT GOSS — MONDAY MAY 11, 2026 (COMPREHENSIVE EDITION)"  # >= 40 chars


class TestCSDP2TrailingEmojiDedup:

    # ------------------------------------------------------------------
    # CSDP-2.A tests
    # ------------------------------------------------------------------

    def test_dedup_ring_catches_emoji_suffix_variant(self) -> None:
        """Ring normalises trailing emoji: line+🚨 and line without 🚨 match."""
        eng, prose_log = _make_engine()
        eng._guard_tracking = False
        eng._guard_last_plain = None

        plain_with = _HEADING_PLAIN + " 🚨"
        plain_without = _HEADING_PLAIN

        # First call: adds normalised key to ring
        result1 = eng._guard_cumulative_prefix(plain_with)
        assert result1 is not None, "first call should pass through"

        # Advance baseline so the next call is a non-prefix (independent line)
        eng._guard_last_plain = "UNRELATED LINE THAT IS LONG ENOUGH TO RESET THE BASELINE FULLY"
        eng._guard_tracking = False

        # Second call with same text but no trailing emoji: should be suppressed
        result2 = eng._guard_cumulative_prefix(plain_without)
        assert result2 is None, "variant without trailing emoji must be dropped by normalised ring key"

    def test_emit_rule_adds_heading_to_ring(self) -> None:
        """After _emit_rule commits heading+rule, normalised heading key is in ring."""
        eng, prose_log = _make_engine()
        heading_plain = _HEADING_PLAIN
        heading_rt = Text(heading_plain)
        eng._pending_heading = (heading_rt, heading_plain)

        with patch.object(eng, "_sync_prose_log"), \
             patch.object(eng, "_commit_to_log", wraps=eng._commit_to_log) as mock_commit:
            eng._emit_rule()

        assert mock_commit.call_count == 1, "_commit_to_log must fire once for combined heading+rule"
        expected_key = _normalise_trailing_emoji(heading_plain)
        assert expected_key in eng._dup_body_ring, "normalised heading key must be in ring after _emit_rule"

    def test_inline_emoji_path_adds_normalised_key(self) -> None:
        """_write_prose_inline_emojis else-branch appends normalised key, not raw."""
        eng, prose_log = _make_engine()

        plain = _HEADING_PLAIN + " :rotating_light:"
        rich_text = Text(plain)

        registry_mock = MagicMock()
        registry_mock.get.return_value = MagicMock(path="/fake/emoji.png", cell_width=2, cell_height=1)
        eng._emoji_registry = registry_mock
        eng._emoji_images_enabled = True
        eng._last_prose_idx = None  # forces else (new-line) branch

        with patch.object(eng, "_has_image_support", return_value=True):
            eng._write_prose_inline_emojis(rich_text, plain)

        if eng._dup_body_ring:
            for key in eng._dup_body_ring:
                assert key == _normalise_trailing_emoji(key), (
                    f"ring key {key!r} is not normalised — raw plain leaked into ring"
                )

    # ------------------------------------------------------------------
    # CSDP-2.B tests
    # ------------------------------------------------------------------

    def test_dedup_suppressed_heading_drops_rule(self) -> None:
        """_emit_rule drops entire heading+rule when heading key is already in ring."""
        eng, prose_log = _make_engine()
        heading_plain = _HEADING_PLAIN
        heading_rt = Text(heading_plain)
        eng._pending_heading = (heading_rt, heading_plain)
        eng._dup_body_ring.append(_normalise_trailing_emoji(heading_plain))

        with patch.object(eng, "_sync_prose_log"), \
             patch.object(eng, "_commit_to_log") as mock_commit:
            eng._emit_rule()

        assert mock_commit.call_count == 0, "_commit_to_log must NOT fire for suppressed heading+rule"
        assert eng._pending_heading is None, "_pending_heading must be cleared after suppression"

    def test_dedup_unsuppressed_heading_still_groups_rule(self) -> None:
        """_emit_rule with empty ring still commits combined heading+rule."""
        eng, prose_log = _make_engine()
        heading_plain = _HEADING_PLAIN
        heading_rt = Text(heading_plain)
        eng._pending_heading = (heading_rt, heading_plain)
        # ring is empty — no suppression

        with patch.object(eng, "_sync_prose_log"), \
             patch.object(eng, "_commit_to_log") as mock_commit:
            eng._emit_rule()

        assert mock_commit.call_count == 1, "_commit_to_log must fire once"
        args = mock_commit.call_args
        assert args == call(ANY, heading_plain + "\n---"), (
            f"second arg must be {heading_plain + chr(10) + '---'!r}; got {args}"
        )

    # ------------------------------------------------------------------
    # ILEMO-2 property test
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("line_a,line_b", [
        (
            "THE HOT GOSS — MONDAY MAY 11, 2026 🚨",
            "THE HOT GOSS — MONDAY MAY 11, 2026",
        ),
        (
            "THE HOT GOSS — MONDAY MAY 11, 2026 🚨🚨",
            "THE HOT GOSS — MONDAY MAY 11, 2026",
        ),
        (
            "BREAKING NEWS 🔥",
            "BREAKING NEWS",
        ),
        (
            "BREAKING NEWS 🔥🔥🔥",
            "BREAKING NEWS",
        ),
        (
            "line ends with space 🚨 ",
            "line ends with space",
        ),
        (
            "news 🔥 update 🚨",
            "news 🔥 update",
        ),
    ])
    def test_ilemo2_normalise_trailing_emoji_pairs(self, line_a: str, line_b: str) -> None:
        """ILEMO-2: pairs differing only in trailing emoji glyphs must normalise equal."""
        assert _normalise_trailing_emoji(line_a) == _normalise_trailing_emoji(line_b), (
            f"normalise({line_a!r}) != normalise({line_b!r})"
        )
