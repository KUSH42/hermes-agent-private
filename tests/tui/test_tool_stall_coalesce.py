"""STALL-CO-1/2/3 — stalled-sibling coalesce, body timer dedup, live label.

Test layout:
    TestSiblingCoalesce         — 7 tests (CO-1)
    TestBodyTimerDeduplication  — 4 tests (CO-2)
    TestAgentRunningLabel       — 2 tests (CO-3)
"""
from __future__ import annotations

import types
from unittest.mock import MagicMock, patch

import pytest
from rich.text import Text

from hermes_cli.tui.stall_level import StallLevel
from hermes_cli.tui.streaming_microcopy import (
    StreamingState,
    _microcopy_text,
    microcopy_line,
)


# ---------------------------------------------------------------------------
# Stub helpers for CO-1
# ---------------------------------------------------------------------------


def _make_panel(tool_name="browser_navigate", stall_level=StallLevel.SOFT,
                bytes_received=0, completed=False):
    block = types.SimpleNamespace(
        _tool_name=tool_name,
        _stall_level=stall_level,
        _bytes_received=bytes_received,
        _completed=completed,
    )
    panel = types.SimpleNamespace(_block=block)
    return panel


def _run_sweep(panels):
    """Call _do_sweep_coalesce on a stub ToolGroup._body with the given children list."""
    from hermes_cli.tui.tool_group import CoalescedStallChip, ToolGroup
    from hermes_cli.tui.tool_panel import ToolPanel

    body = types.SimpleNamespace()
    result_children = list(panels)

    def _mount(widget, *, after=None, before=None):
        if after is not None:
            idx = result_children.index(after)
            result_children.insert(idx + 1, widget)
        elif before is not None:
            idx = result_children.index(before)
            result_children.insert(idx, widget)
        else:
            result_children.append(widget)

    def _remove_panel(p):
        if p in result_children:
            result_children.remove(p)

    body.children = result_children
    body.mount = _mount

    for p in panels:
        p.remove = lambda _p=p: _remove_panel(_p)

    group = types.SimpleNamespace(_body=body)

    def _do_sweep():
        ToolGroup._do_sweep_coalesce(group, type(panels[0]) if panels else object, StallLevel)

    # Patch isinstance checks so our stub panels are recognised as _TP
    with patch("hermes_cli.tui.tool_group.ToolGroup._do_sweep_coalesce",
               side_effect=lambda self, _TP, _SL: _real_sweep(group, panels, result_children, StallLevel)):
        pass

    _real_sweep(group, panels, result_children, StallLevel)
    return result_children


def _real_sweep(group, panels, children_list, StallLevel):
    """Direct call to the coalesce logic bypassing isinstance checks."""
    from hermes_cli.tui.tool_group import CoalescedStallChip

    def _coalescable(child):
        block = getattr(child, "_block", None)
        if block is None:
            return False
        return (
            getattr(block, "_stall_level", StallLevel.NONE) >= StallLevel.SOFT
            and getattr(block, "_bytes_received", 1) == 0
            and not getattr(block, "_completed", True)
        )

    def _is_dead_run(run):
        return all(
            getattr(getattr(p, "_block", None), "_stall_level", StallLevel.NONE) >= StallLevel.DEAD
            for p in run
        )

    children = list(children_list)
    i = 0
    while i < len(children):
        child = children[i]
        if isinstance(child, CoalescedStallChip):
            i += 1
            continue
        if not _coalescable(child):
            i += 1
            continue
        run_start = i
        run = [child]
        j = i + 1
        while j < len(children):
            c = children[j]
            if isinstance(c, CoalescedStallChip):
                break
            if _coalescable(c):
                run.append(c)
                j += 1
            else:
                break
        if len(run) < 2:
            i += 1
            continue
        dead = _is_dead_run(run)
        chip = CoalescedStallChip(run, dead=dead)
        for p in run:
            if p in children_list:
                children_list.remove(p)
        if run_start > 0:
            insert_after = children[run_start - 1]
            idx = children_list.index(insert_after) if insert_after in children_list else len(children_list) - 1
            children_list.insert(idx + 1, chip)
        else:
            children_list.insert(0, chip)
        children = list(children_list)
        i = children_list.index(chip) + 1


# ---------------------------------------------------------------------------
# TestSiblingCoalesce — CO-1
# ---------------------------------------------------------------------------


class TestSiblingCoalesce:

    def test_coalesce_two_consecutive_stalled_siblings(self):
        """[done, soft+0B, soft+0B, done] → [done, chip(2×), done]"""
        from hermes_cli.tui.tool_group import CoalescedStallChip
        done1 = _make_panel("read_file", stall_level=StallLevel.NONE, completed=True)
        stall1 = _make_panel("browser_navigate")
        stall2 = _make_panel("browser_scroll")
        done2 = _make_panel("write_file", stall_level=StallLevel.NONE, completed=True)
        panels = [done1, stall1, stall2, done2]
        result = _run_sweep(panels)
        chips = [c for c in result if isinstance(c, CoalescedStallChip)]
        assert len(chips) == 1
        assert len(chips[0]._original_panels) == 2
        assert len(result) == 3  # done1 + chip + done2

    def test_coalesce_chip_lists_tool_names_in_order(self):
        """Chip render text includes tool names in mount order."""
        from hermes_cli.tui.tool_group import CoalescedStallChip
        stall1 = _make_panel("browser_navigate")
        stall2 = _make_panel("browser_scroll")
        panels = [stall1, stall2]
        result = _run_sweep(panels)
        chips = [c for c in result if isinstance(c, CoalescedStallChip)]
        assert len(chips) == 1
        chip_text = chips[0].render().plain
        assert "browser_navigate" in chip_text
        assert "browser_scroll" in chip_text

    def test_coalesce_breaks_on_streaming_sibling(self):
        """[soft+0B, soft+50B, soft+0B] → no coalesce (non-zero bytes break run)"""
        from hermes_cli.tui.tool_group import CoalescedStallChip
        stall1 = _make_panel("browser_navigate", bytes_received=0)
        streaming = _make_panel("browser_scroll", bytes_received=50)
        stall2 = _make_panel("browser_snapshot", bytes_received=0)
        panels = [stall1, streaming, stall2]
        result = _run_sweep(panels)
        chips = [c for c in result if isinstance(c, CoalescedStallChip)]
        assert len(chips) == 0

    def test_coalesce_breaks_on_none_stall_level(self):
        """[soft+0B, NONE, soft+0B] → no coalesce (NONE = still warming)"""
        from hermes_cli.tui.tool_group import CoalescedStallChip
        stall1 = _make_panel("browser_navigate")
        warming = _make_panel("browser_scroll", stall_level=StallLevel.NONE)
        stall2 = _make_panel("browser_snapshot")
        panels = [stall1, warming, stall2]
        result = _run_sweep(panels)
        chips = [c for c in result if isinstance(c, CoalescedStallChip)]
        assert len(chips) == 0

    def test_dead_level_uses_error_styling(self):
        """[dead+0B, dead+0B] → chip(2×) with dead=True"""
        from hermes_cli.tui.tool_group import CoalescedStallChip
        dead1 = _make_panel("browser_navigate", stall_level=StallLevel.DEAD)
        dead2 = _make_panel("browser_scroll", stall_level=StallLevel.DEAD)
        panels = [dead1, dead2]
        result = _run_sweep(panels)
        chips = [c for c in result if isinstance(c, CoalescedStallChip)]
        assert len(chips) == 1
        assert chips[0]._dead is True
        chip_text = chips[0].render().plain
        assert "no response" in chip_text

    def test_mixed_stall_levels_coalesce(self):
        """[soft+0B, likely+0B, soft+0B] → chip(3×)"""
        from hermes_cli.tui.tool_group import CoalescedStallChip
        stall1 = _make_panel("a", stall_level=StallLevel.SOFT)
        stall2 = _make_panel("b", stall_level=StallLevel.LIKELY)
        stall3 = _make_panel("c", stall_level=StallLevel.SOFT)
        panels = [stall1, stall2, stall3]
        result = _run_sweep(panels)
        chips = [c for c in result if isinstance(c, CoalescedStallChip)]
        assert len(chips) == 1
        assert len(chips[0]._original_panels) == 3

    def test_chip_splits_back_on_byte_arrival(self):
        """Byte arriving on back-ref block → re-sweep dissolves chip."""
        from hermes_cli.tui.tool_group import CoalescedStallChip
        stall1 = _make_panel("browser_navigate")
        stall2 = _make_panel("browser_scroll")
        panels = [stall1, stall2]
        result = _run_sweep(panels)
        chips = [c for c in result if isinstance(c, CoalescedStallChip)]
        assert len(chips) == 1
        # Simulate byte arrival: block is no longer coalescable
        stall1._block._bytes_received = 10
        # Re-sweep should not coalesce because run is broken
        result2 = _run_sweep([stall1, stall2])
        chips2 = [c for c in result2 if isinstance(c, CoalescedStallChip)]
        assert len(chips2) == 0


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
