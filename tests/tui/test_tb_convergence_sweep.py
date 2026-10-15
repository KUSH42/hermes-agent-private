"""Tests for TB-MED-5, TB-MED-1, TB-MED-2 convergence sweep.

spec: /home/xush/.hermes/spec-tb-convergence-sweep.md
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from rich.text import Text


# ---------------------------------------------------------------------------
# TestTBMed5SwallowComments
# ---------------------------------------------------------------------------


class TestTBMed5SwallowComments:
    """AST scan: every bare except-Exception-pass in tool_group.py has a comment."""

    # Functions with pre-existing commented bare swallows that are correct by design.
    # watch_collapsed is NOT in this whitelist — it has two handlers; both must pass.
    _WHITELIST = frozenset(
        {
            "_get_header_label",
            "_find_diff_target",
            "_is_diff_panel",
            "_grouping_enabled",
        }
    )

# ---------------------------------------------------------------------------
# TestTBMed1Promotions
# ---------------------------------------------------------------------------


class TestTBMed1Promotions:
    """Unit tests for trim_tail_for_tier chip promotions (concept lines 411-415)."""

    @pytest.fixture(autouse=True)
    def _imports(self) -> None:
        from hermes_cli.tui.tool_panel.layout_resolver import (
            DensityTier,
            trim_tail_for_tier,
        )

        self.trim = trim_tail_for_tier
        self.DT = DensityTier

    def _seg(self, name: str, text: str) -> tuple[str, Text]:
        return (name, Text(text))

    def test_promote_duration_at_compact(self) -> None:
        # Plain ASCII segments; each space = 1 cell
        segs = [
            self._seg("chip",     " b"),    # width 2
            self._seg("linecount", " 12L"),  # width 4
            self._seg("duration",  " 5.2s"), # width 5
            self._seg("hero",     " read"), # width 5
            self._seg("chevron",  " v"),    # width 2
        ]
        # total=18, budget=7
        # Unpromoted (COMPACT baseline order: chip,linecount,flash,kind,diff,duration,hero,chevron):
        # from this 5-element list effective order: chip,linecount,duration,hero,chevron
        # drop chip(2)->16>7, linecount(4)->12>7, duration(5)->7<=7 -> result=[hero,chevron]=7
        result_no = self.trim(segs, 7, self.DT.COMPACT, duration_s=1.0)
        assert not any(n == "duration" for n, _ in result_no), (
            f"duration should be absent unpromoted: {[n for n,_ in result_no]}"
        )

        # Promoted (duration_s=10.0 > threshold=5):
        # duration moves before chevron -> order: chip,linecount,hero,duration,chevron
        # drop chip(2)->16>7, linecount(4)->12>7, hero(5)->7<=7 -> result=[duration,chevron]=7
        result_yes = self.trim(segs, 7, self.DT.COMPACT, duration_s=10.0)
        assert any(n == "duration" for n, _ in result_yes), (
            f"duration should survive promoted: {[n for n,_ in result_yes]}"
        )

    def test_promote_linecount_at_default(self) -> None:
        segs = [
            self._seg("chip",      " b"),    # width 2
            self._seg("linecount", " 12L"),  # width 4
            self._seg("duration",  " 3.0s"), # width 5
            self._seg("hero",      " read"), # width 5
        ]
        # total=16, budget=9
        # Unpromoted: DEFAULT order chip,linecount,duration,kind,flash,chevron,diff,hero,trace_pending,exit
        # from 4-elem: chip,linecount,duration,hero
        # chip(2)->14>9, linecount(4)->10>9, duration(5)->5<=9 -> result=[hero(5)]=5 <=9
        # Actually: after dropping chip(2): 14>9. Drop linecount(4): 10>9. Drop duration(5): 5<=9.
        # result=[hero] only
        result_no = self.trim(segs, 9, self.DT.DEFAULT, row_count=50)
        assert len(result_no) == 1, f"Expected 1 chip unpromoted, got {[n for n,_ in result_no]}"
        assert result_no[0][0] == "hero"

        # Promoted (row_count=300 > threshold=200):
        # linecount moves one slot -> order: chip,duration,linecount,hero
        # chip(2)->14>9, duration(5)->9<=9 -> result=[linecount(4),hero(5)]=9
        result_yes = self.trim(segs, 9, self.DT.DEFAULT, row_count=300)
        names_yes = [n for n, _ in result_yes]
        assert "linecount" in names_yes, f"linecount should survive promoted: {names_yes}"
        assert "hero" in names_yes, f"hero should survive promoted: {names_yes}"

    def test_promote_linecount_at_compact(self) -> None:
        segs = [
            self._seg("chip",      " b"),    # width 2
            self._seg("linecount", " 12L"),  # width 4
            self._seg("flash",     " d"),    # width 2
            self._seg("hero",      " read"), # width 5
        ]
        # total=13, budget=9
        # Unpromoted COMPACT: chip,linecount,flash,...
        # chip(2)->11>9, linecount(4)->7<=9 -> result=[flash(2),hero(5)]=7; linecount absent
        result_no = self.trim(segs, 9, self.DT.COMPACT, row_count=50)
        assert not any(n == "linecount" for n, _ in result_no), (
            f"linecount should be absent unpromoted: {[n for n,_ in result_no]}"
        )

        # Promoted (row_count=300): linecount moves after flash in compact order
        # order becomes: chip,flash,linecount,hero (linecount was at idx 1, inserts at idx 2)
        # chip(2)->11>9, flash(2)->9<=9 -> result=[linecount(4),hero(5)]=9; linecount present
        result_yes = self.trim(segs, 9, self.DT.COMPACT, row_count=300)
        assert any(n == "linecount" for n, _ in result_yes), (
            f"linecount should survive promoted: {[n for n,_ in result_yes]}"
        )

    def test_promote_caps_at_trace(self) -> None:
        segs = [
            self._seg("duration",  " 5.2s"),
            self._seg("linecount", " 200L"),
            self._seg("hero",      " read"),
        ]
        result = self.trim(segs, 1, self.DT.TRACE, duration_s=999.0, row_count=999)
        assert result == segs, "TRACE should return all segments unchanged"

    def test_promote_no_op_when_chip_absent(self) -> None:
        segs = [
            self._seg("hero", " read"),
            self._seg("exit", " 0"),
        ]
        # duration_s=10.0 but 'duration' chip not in segs — no exception
        result = self.trim(segs, 999, self.DT.COMPACT, duration_s=10.0, row_count=0)
        assert len(result) == 2

        # HERO with budget that fits all — no drop despite promotion flags
        full_segs = [
            self._seg("chip",      " b"),
            self._seg("linecount", " 12L"),
            self._seg("duration",  " 5.2s"),
            self._seg("hero",      " read"),
        ]
        hero_result = self.trim(full_segs, 999, self.DT.HERO,
                                duration_s=10.0, row_count=300)
        assert len(hero_result) == 4, "HERO+budget=999 should keep all segments"


# ---------------------------------------------------------------------------
# TestTBMed2GroupCap
# ---------------------------------------------------------------------------


class _FakeTP:
    """Minimal ToolPanel-like stub for cap tests.

    Uses __init_subclass__ trick: passing isinstance check via a registered ABC,
    or simply using 'in' test on type. Actually we register via ToolPanel's ABC.

    Since cap logic does isinstance(c, ToolPanel), we register _FakeTP with
    ToolPanel's virtual subclass mechanism if available, else subclass directly
    with a no-op __init__ that skips Textual Widget init.
    """

    # Override display as a plain bool — bypasses Textual's Widget.display
    # property which requires self.styles (only set during Widget.__init__).
    _display_val: bool

    def __init__(self, state_name: str) -> None:
        from hermes_cli.tui.services.tools import ToolCallState
        object.__setattr__(self, "_display_val", True)
        object.__setattr__(self, "_view_state",
                           SimpleNamespace(state=ToolCallState[state_name]))

    @property
    def display(self) -> bool:
        return object.__getattribute__(self, "_display_val")

    @display.setter
    def display(self, val: bool) -> None:
        object.__setattr__(self, "_display_val", bool(val))


def _register_fake_tp() -> type:
    """Return _FakeTP registered as virtual subclass of ToolPanel."""
    from hermes_cli.tui.tool_panel import ToolPanel
    # Python ABC virtual subclass: if ToolPanel is an ABC, register.
    # Otherwise, dynamically create a real subclass.
    try:
        from abc import ABCMeta
        if isinstance(type(ToolPanel), ABCMeta):
            ToolPanel.register(_FakeTP)
            return _FakeTP
    except Exception:
        pass
    # Fallback: create a proper subclass that overrides display
    class _RealFakeTP(_FakeTP, ToolPanel):
        def __init__(self, state_name: str) -> None:
            _FakeTP.__init__(self, state_name)

        @property
        def display(self) -> bool:
            return object.__getattribute__(self, "_display_val")

        @display.setter
        def display(self, val: bool) -> None:
            object.__setattr__(self, "_display_val", bool(val))

    return _RealFakeTP


_FakeTPClass: "type | None" = None


def _make_tool_panel_stub(state_name: str) -> Any:
    """Return a minimal object that passes isinstance(c, ToolPanel) for cap logic."""
    global _FakeTPClass
    if _FakeTPClass is None:
        _FakeTPClass = _register_fake_tp()
    return _FakeTPClass(state_name)


def _make_group(tier_name: str = "DEFAULT") -> Any:
    """Create a ToolGroup with a fake _body and the given tier."""
    from hermes_cli.tui.tool_group import ToolGroup
    from hermes_cli.tui.tool_panel.layout_resolver import DensityTier

    tier = DensityTier[tier_name]
    group = ToolGroup.__new__(ToolGroup)
    # Minimal init
    group._group_id = "test"
    group._summary_rule = 1
    group._user_collapsed = False
    group._header = None
    group._last_resize_w = 0
    group._streaming_err_count = 0
    group._terminal_err_count = 0
    group._running_diff_add = 0
    group._running_diff_del = 0
    group._last_header_kwargs = {}
    group._group_state = __import__(
        "hermes_cli.tui.tool_group", fromlist=["ToolGroupState"]
    ).ToolGroupState.DONE
    group._user_hero = False
    from hermes_cli.tui.tool_panel.layout_resolver import ToolBlockLayoutResolver
    group._resolver = ToolBlockLayoutResolver()
    group._overflow_chip = None
    # Set Textual reactive internal storage so self.tier works without app context.
    # DOMNode.id is a property reading self._id; set _id so hasattr(obj, "id") is True.
    # _reactive_tier is Textual's per-instance store for the `tier` reactive.
    # _parent=None prevents the parent-walk from raising AttributeError->RuntimeError
    # when accessing has_focus (which looks up the parent chain for the App).
    # _is_mounted=False prevents is_mounted checks from raising.
    group.__dict__["_id"] = "test-group"
    group.__dict__["_reactive_tier"] = tier
    group.__dict__["_parent"] = None
    group.__dict__["_is_mounted"] = False
    # fake _body — mount is a no-op so GroupOverflowChip can be "mounted"
    body = SimpleNamespace(is_mounted=True, children=[], mount=lambda chip: None)
    group._body = body
    return group


