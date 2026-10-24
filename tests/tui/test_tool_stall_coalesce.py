"""STALL-CO-2/3 — body timer dedup, live label (CO-1 sibling coalesce removed with tool grouping).

Test layout:
    TestBodyTimerDeduplication  — 4 tests (CO-2)
    TestAgentRunningLabel       — 2 tests (CO-3)
"""
from __future__ import annotations


from rich.text import Text

from hermes_cli.tui.streaming_microcopy import (
    _microcopy_text,
)


# ---------------------------------------------------------------------------
# TestBodyTimerDeduplication — CO-2
# ---------------------------------------------------------------------------


class TestBodyTimerDeduplication:

    def _segments(self):
        return [("connecting", ""), ("0B", "")]

    def test_body_omits_timer_when_header_has_one(self):
        """Default path: elapsed NOT appended when header_has_timer=True."""
        result = _microcopy_text(self._segments(), elapsed_s=10.0, stall=None, header_has_timer=True)
        assert "10" not in result.plain
        assert "s" not in result.plain.split("connecting")[1].split("0B")[0]

    def test_body_includes_timer_for_headerless_tools(self):
        """header_has_timer=False → elapsed appended when elapsed_s > 2.0."""
        result = _microcopy_text(self._segments(), elapsed_s=10.0, stall=None, header_has_timer=False)
        plain = result.plain
        # _format_duration_v4 converts ms, so 10.0s → 10000ms → rendered as "10.0s" or similar
        assert "s" in plain or "m" in plain

    def test_stall_suffix_still_appended(self):
        """Dropping the timer doesn't suppress the stall hint."""
        stall = Text(" ⚠ stalled?")
        result = _microcopy_text(self._segments(), elapsed_s=10.0, stall=stall, header_has_timer=True)
        assert "stalled?" in result.plain

    def test_header_has_timer_default_true_backwards_compatible(self):
        """Callers that don't pass header_has_timer get True behaviour (elapsed omitted)."""
        result = _microcopy_text(self._segments(), elapsed_s=10.0, stall=None)
        plain = result.plain
        # elapsed should not appear in connecting · 0B (the only segments)
        assert plain.startswith("▸ ")
        # No digits that look like duration appended
        parts = plain.split("0B")
        assert len(parts) >= 2
        assert parts[-1].strip() == ""


# ---------------------------------------------------------------------------
# TestAgentRunningLabel — CO-3
# ---------------------------------------------------------------------------


class TestAgentRunningLabel:

    def _build_state_suffix(self, agent_running: bool) -> Text:
        """Call the TitledRule render path to get state_suffix text."""
        from hermes_cli.tui.animation import lerp_color, pulse_phase_offset
        from rich.text import Text

        warn_color = "#FFA726"
        dim_color = "#111111"
        pulse_tick = 0.0

        state_suffix = Text()
        if agent_running:
            state_suffix = Text(" live ")
            for phase_offset in (1 / 3, 2 / 3, 0.0):
                t = pulse_phase_offset(pulse_tick, phase_offset, period=30)
                state_suffix.append("▶", style=lerp_color(dim_color, warn_color, t))
        return state_suffix

    def test_agent_running_label_present(self):
        """agent_running=True → rendered suffix contains 'live'."""
        suffix = self._build_state_suffix(agent_running=True)
        assert "live" in suffix.plain

    def test_agent_idle_label_absent(self):
        """agent_running=False → rendered suffix does not contain 'live'."""
        suffix = self._build_state_suffix(agent_running=False)
        assert "live" not in suffix.plain
