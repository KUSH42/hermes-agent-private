"""SECT-1/2: section-rule regex + trailing-blank-after-rule spacing.

Spec: /home/xush/.hermes/2026-05-10-section-rule-wrap-and-spacing-spec.md

13 tests:
    * TestSectionRuleRegex (4) — _SECTION_RULE_RE classification
    * TestSectionRuleSpacing (9) — blank-line insertion after section rules
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.response_flow import (
    ResponseFlowEngine,
    _SECTION_RULE_RE,
)
from tests.tui.test_response_flow_no_duplication import _make_engine_with_stubs


# ---------------------------------------------------------------------------
# TestSectionRuleRegex — 4 tests
# ---------------------------------------------------------------------------

class TestSectionRuleRegex:

    def test_regex_matches_em_dash_rule(self) -> None:
        assert _SECTION_RULE_RE.match("── TOP STORIES ──")
        assert _SECTION_RULE_RE.match("── lone ──")

    def test_regex_matches_other_variants(self) -> None:
        assert _SECTION_RULE_RE.match("=== HEADER ===")
        assert _SECTION_RULE_RE.match("━━ X ━━")
        assert _SECTION_RULE_RE.match("══ MIXED ══")

    def test_regex_rejects_pure_rules_and_lists(self) -> None:
        assert not _SECTION_RULE_RE.match("── ──")
        assert not _SECTION_RULE_RE.match("────────")
        assert not _SECTION_RULE_RE.match("1. foo")
        assert not _SECTION_RULE_RE.match("- bar")
        assert not _SECTION_RULE_RE.match("── unmatched leading without trailing")

    def test_regex_rejects_ascii_dashes(self) -> None:
        # ASCII `--` is intentionally excluded (collides with markdown setext H2 + `--flag`).
        assert not _SECTION_RULE_RE.match("-- some text --")


# ---------------------------------------------------------------------------
# TestSectionRuleSpacing — 9 tests
# ---------------------------------------------------------------------------

def _make_emoji_engine():
    """Engine with registry recognising 'fire' / 'star', image support patched on."""
    eng, prose_log, scheduler = _make_engine_with_stubs()
    registry = MagicMock()

    def _get(name):
        if name in ("fire", "star"):
            entry = MagicMock()
            entry.path = f"/fake/{name}.png"
            entry.cell_width = 2
            entry.cell_height = 1
            return entry
        return None

    registry.get.side_effect = _get
    eng._emoji_registry = registry
    eng._emoji_images_enabled = True
    eng._has_image_support = lambda: True
    prose_log.write_inline = MagicMock()
    return eng, prose_log, scheduler


def _plain_log(eng) -> list[str]:
    return list(eng._log_plains)


class TestSectionRuleSpacing:

    def test_section_rule_inserts_blank_before_next_prose_line(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        eng._write_prose(Text("── TOP STORIES ──"), "── TOP STORIES ──")
        assert eng._section_rule_pending_blank is True
        eng._write_prose(Text("1. foo"), "1. foo")
        assert _plain_log(eng) == ["── TOP STORIES ──", "", "1. foo"]
        assert eng._section_rule_pending_blank is False
        assert eng._injecting_section_blank is False

    def test_section_rule_inserts_blank_before_emoji_line(self) -> None:
        eng, _, _ = _make_emoji_engine()
        with patch("hermes_cli.tui.inline_prose.ImageSpan", MagicMock()), \
             patch("hermes_cli.tui.inline_prose.TextSpan", MagicMock()):
            eng._write_prose(Text("── BREAKING ──"), "── BREAKING ──")
            assert eng._section_rule_pending_blank is True
            handled = eng._write_prose_inline_emojis(
                Text("hot :fire: news"), "hot :fire: news"
            )
            assert handled is True
        plains = _plain_log(eng)
        assert plains[0] == "── BREAKING ──"
        assert plains[1] == ""
        assert plains[2] == "hot :fire: news"
        assert eng._section_rule_pending_blank is False

    def test_section_rule_inserts_blank_before_numbered_buffer_flush(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        eng._write_prose(Text("── CODE ──"), "── CODE ──")
        assert eng._section_rule_pending_blank is True
        # Single buffered numbered-code line → fallback prose path calls _commit_to_log.
        eng._code_fence_buffer = ["1 | def foo():"]
        eng._flush_code_fence_buffer()
        plains = _plain_log(eng)
        assert plains == ["── CODE ──", "", "1 | def foo():"]

    def test_section_rule_does_not_double_blank_when_source_already_blank(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        eng._write_prose(Text("── A ──"), "── A ──")
        assert eng._section_rule_pending_blank is True
        # Source-supplied blank consumes flag without injection.
        eng._commit_to_log(Text(""), "")
        assert eng._section_rule_pending_blank is False
        eng._write_prose(Text("1. foo"), "1. foo")
        plains = _plain_log(eng)
        # Exactly one blank, between rule and prose.
        assert plains == ["── A ──", "", "1. foo"]
        # The surviving blank is the source-supplied one (committed before pending was consumed,
        # so no injection fired in front of the prose line).
        assert plains.count("") == 1

    def test_consecutive_section_rules_get_blanks_between(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        eng._write_prose(Text("── A ──"), "── A ──")
        eng._write_prose(Text("── B ──"), "── B ──")
        plains = _plain_log(eng)
        assert plains == ["── A ──", "", "── B ──"]
        assert eng._section_rule_pending_blank is True
        assert eng._injecting_section_blank is False

    def test_section_rule_at_turn_start_no_leading_blank(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        # Defence-in-depth: pretend flag was set somehow with no prior commits.
        eng._section_rule_pending_blank = True
        eng._logical_index = 0
        eng._commit_to_log(Text("hello"), "hello")
        plains = _plain_log(eng)
        assert plains == ["hello"]
        # Flag is left alone (guard blocked injection because _logical_index == 0).
        # The arming check at end does not re-fire (plain "hello" is not a rule).

    def test_section_rule_blank_survives_late_rewrite(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        eng._write_prose(Text("── A ──"), "── A ──")
        eng._write_prose(Text("body line"), "body line")
        assert _plain_log(eng) == ["── A ──", "", "body line"]
        prose_idx = len(eng._log_texts) - 1
        eng._apply_write_to_log(prose_idx, Text("body line updated"))
        plains = _plain_log(eng)
        assert plains == ["── A ──", "", "body line updated"]

    def test_section_rule_pending_flag_reset_on_log_state_reset(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        eng._section_rule_pending_blank = True
        eng._injecting_section_blank = True
        eng._reset_log_state()
        assert eng._section_rule_pending_blank is False
        assert eng._injecting_section_blank is False

    def test_section_rule_blank_bypasses_scp2_tracking(self) -> None:
        eng, _, _ = _make_engine_with_stubs()
        # Commit a rule directly so the flag arms without engaging SCP-2 state.
        eng._commit_to_log(Text("── A ──"), "── A ──")
        assert eng._section_rule_pending_blank is True
        # Prime SCP-2 tracking state to a configuration where _guard_cumulative_prefix
        # would drop an incoming blank "" as a backward-prefix slide. The injection
        # site goes through _commit_to_log directly, so SCP-2 is bypassed entirely.
        eng._guard_tracking = True
        eng._guard_last_plain = "some longer baseline"
        # Commit body via _commit_to_log; consume block injects a blank ahead of it.
        eng._commit_to_log(Text("body"), "body")
        plains = _plain_log(eng)
        assert plains == ["── A ──", "", "body"]
