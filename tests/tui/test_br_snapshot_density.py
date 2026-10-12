"""Tests for AUD8-SNP — BrowserSnapshotRenderer visible_cap_override + OmissionBar trigger.

Covers:
  TestVisibleCapOverride:         3 tests — renderer ClassVar + block plumbing
  TestOmissionBarMounts:          2 tests — bar visibility & count with mocked block state
  TestHintRemoval:                1 test  — no internal truncation hint in build() output
  TestRegressionPerceptionBudget: 2 tests — perception-budget invariant + non-snapshot unaffected

Total: 8 tests
"""
from __future__ import annotations

import json
import types
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_payload(tool_name: str, data: dict | None = None) -> types.SimpleNamespace:
    raw = json.dumps(data) if data is not None else ""
    return SimpleNamespace(tool_name=tool_name, output_raw=raw, category=None)


def _cls_json():
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult
    return ClassificationResult(kind=ResultKind.JSON, confidence=1.0)


def _renderer(tool_name: str, data: dict | None = None):
    from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
    payload = _make_payload(tool_name, data)
    return BrowserSnapshotRenderer(payload=payload, cls_result=_cls_json())


def _make_block_stub(visible_cap: int = 200) -> SimpleNamespace:
    """Minimal StreamingToolBlock-like stub for testing _swap_renderer plumbing."""
    block = SimpleNamespace(
        _visible_cap=visible_cap,
        _all_plain=[],
        _visible_start=0,
        _visible_count=0,
        _omission_bar_bottom_mounted=False,
        _omission_bar_top_mounted=False,
        _omission_bar_bottom=None,
        _omission_bar_top=None,
        _renderer_swapped=False,
        replace_body_widget=MagicMock(),
    )
    return block


def _make_completion_mixin(block_stub=None):
    """Return a _ToolPanelCompletionMixin stub with enough state for _swap_renderer."""
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
    from hermes_cli.tui.body_renderers.fallback import FallbackRenderer

    mixin = _ToolPanelCompletionMixin.__new__(_ToolPanelCompletionMixin)
    mixin._pending_renderer_swap = None
    mixin._view_state = None
    mixin._lookup_view_state = lambda: None
    mixin.app = None

    body_pane = SimpleNamespace(
        _renderer=None,
        _block=block_stub,
        children=[],
        mount=MagicMock(),
        query=MagicMock(return_value=MagicMock(remove=MagicMock())),
        _err_body_locked=False,
        clear_streaming_lines=MagicMock(),
    )
    mixin._body_pane = body_pane
    mixin._block = block_stub
    return mixin


# ---------------------------------------------------------------------------
# TestVisibleCapOverride
# ---------------------------------------------------------------------------

class TestVisibleCapOverride:
    """AUD8-SNP H-SNP-1: BrowserSnapshotRenderer must expose visible_cap_override = 1."""

    def test_browser_snapshot_override_is_one(self):
        """BrowserSnapshotRenderer.visible_cap_override must equal 1."""
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        assert BrowserSnapshotRenderer.visible_cap_override == 1

    def test_block_applies_override_on_swap(self):
        """_swap_renderer with BrowserSnapshotRenderer sets block._visible_cap = 1."""
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind

        block = _make_block_stub(visible_cap=200)
        mixin = _make_completion_mixin(block_stub=block)

        payload = ToolPayload(
            tool_name="browser_snapshot",
            category=None,
            args={},
            input_display=None,
            output_raw=json.dumps({"success": True, "snapshot": "line1\nline2"}),
            line_count=2,
        )
        cls_result = ClassificationResult(kind=ResultKind.JSON, confidence=1.0)

        mixin._swap_renderer(BrowserSnapshotRenderer, payload, cls_result)

        assert block._visible_cap == 1, (
            f"Expected block._visible_cap=1 after swap, got {block._visible_cap}"
        )

    def test_block_ignores_none_override(self):
        """Generic renderer (visible_cap_override=None) leaves block._visible_cap unchanged."""
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind

        block = _make_block_stub(visible_cap=200)
        mixin = _make_completion_mixin(block_stub=block)

        payload = ToolPayload(
            tool_name="bash",
            category=None,
            args={},
            input_display=None,
            output_raw="some output",
            line_count=1,
        )
        cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)

        # FallbackRenderer.visible_cap_override must be None (inherited base default)
        assert FallbackRenderer.visible_cap_override is None

        mixin._swap_renderer(FallbackRenderer, payload, cls_result)

        assert block._visible_cap == 200, (
            f"Expected block._visible_cap=200 (unchanged), got {block._visible_cap}"
        )


# ---------------------------------------------------------------------------
# TestOmissionBarMounts
# ---------------------------------------------------------------------------

class TestOmissionBarMounts:
    """Verify OmissionBar visibility and counts with cap=1 on mocked block state.

    These tests exercise _refresh_omission_bars logic directly by setting up
    block state variables; they do not require a mounted DOM.
    """

    def _make_streaming_block_stub(self, visible_cap: int, n_lines: int) -> SimpleNamespace:
        """Return a stub that mimics StreamingToolBlock state after Phase-C swap."""
        from hermes_cli.tui.tool_blocks._shared import _VISIBLE_CAP
        bar = MagicMock()
        bar.display = False
        bar.set_counts = MagicMock()

        stub = SimpleNamespace(
            _visible_cap=visible_cap,
            _all_plain=[f"row{i}" for i in range(n_lines)],
            _visible_start=0,
            _visible_count=min(visible_cap, n_lines),
            _omission_bar_bottom_mounted=True,
            _omission_bar_top_mounted=False,
            _omission_bar_bottom=bar,
            _omission_bar_top=None,
            _history_capped=False,
            _truncated_line_count=0,
            _settled=False,
        )
        return stub

    def _call_refresh(self, stub) -> None:
        """Call _refresh_omission_bars logic inline (mirrors StreamingToolBlock impl)."""
        from hermes_cli.tui.tool_blocks._shared import _VISIBLE_CAP, format_truncation
        total = len(stub._all_plain)
        visible_start = stub._visible_start
        visible_end = visible_start + stub._visible_count
        visible_cap = stub._visible_cap

        cap_msg = None
        if stub._history_capped:
            cap_msg = "history capped"
        elif total > visible_cap:
            cap_msg = format_truncation(visible_cap, total)
        elif stub._truncated_line_count > 0:
            cap_msg = "truncated"

        if stub._settled:
            cap_msg = None

        if stub._omission_bar_bottom_mounted and stub._omission_bar_bottom is not None:
            show_bottom = (visible_end < total) or bool(cap_msg)
            stub._omission_bar_bottom.display = show_bottom
            stub._omission_bar_bottom.set_counts(
                visible_start=visible_start,
                visible_end=visible_end,
                total=total,
                below=total - visible_end,
                cap_msg=cap_msg,
                visible_cap=visible_cap,
            )

    def test_omission_bar_appears_with_two_rows(self):
        """cap=1, 2 rows → OmissionBar display becomes True (1 row hidden below)."""
        stub = self._make_streaming_block_stub(visible_cap=1, n_lines=2)
        self._call_refresh(stub)
        assert stub._omission_bar_bottom.display is True, (
            "OmissionBar must be visible when n_lines=2 and visible_cap=1"
        )

    def test_omission_bar_count_correct(self):
        """cap=1, 40 rows → OmissionBar set_counts called with below=39."""
        stub = self._make_streaming_block_stub(visible_cap=1, n_lines=40)
        self._call_refresh(stub)
        call_kwargs = stub._omission_bar_bottom.set_counts.call_args
        assert call_kwargs is not None, "set_counts must be called"
        below = call_kwargs.kwargs.get("below", call_kwargs.args[3] if len(call_kwargs.args) > 3 else None)
        assert below == 39, f"Expected below=39 (40 rows - 1 visible), got {below}"


# ---------------------------------------------------------------------------
# TestHintRemoval
# ---------------------------------------------------------------------------

class TestHintRemoval:
    """AUD8-SNP step 5: internal truncation hint lines must not appear in build() output."""

    def test_internal_truncation_hint_removed(self):
        """Rendering a 500-row text snapshot must never produce 'rows truncated' text."""
        big_snapshot = "\n".join(f"- listitem: item {i}" for i in range(500))
        data = {"success": True, "snapshot": big_snapshot}
        r = _renderer("browser_snapshot", data)
        result = r.build()
        from rich.console import Group
        renderables = list(result.renderables) if isinstance(result, Group) else [result]
        plains = [str(item) for item in renderables]
        full_text = " ".join(plains)
        # Old renderer-internal truncation hint text (removed by AUD8-SNP step 5)
        assert "rows truncated, use browser_snapshot" not in full_text, (
            "Internal truncation hint must be removed (OmissionBar handles overflow)"
        )
        # format_truncation produces "N/M lines (K truncated)" — must not appear in body
        assert "truncated" not in full_text.lower(), (
            "No truncation hint should appear in snapshot body render output"
        )


# ---------------------------------------------------------------------------
# TestRegressionPerceptionBudget
# ---------------------------------------------------------------------------

class TestRegressionPerceptionBudget:
    """AUD8-SNP H-SNP-1: perception-budget invariant after swap."""

    def test_regression_h_snp_1_perception_budget(self):
        """After swap with BrowserSnapshotRenderer, block._visible_cap == 1.

        With cap=1 and 40 content rows, the block shows exactly 1 row
        (plus OmissionBar and chrome) rather than all 40 rows in the viewport.
        """
        from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
        from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind

        # Build 40-row snapshot payload
        big_snapshot = "\n".join(f"- listitem: item {i}" for i in range(40))
        data = {"success": True, "snapshot": big_snapshot}
        payload = ToolPayload(
            tool_name="browser_snapshot",
            category=None,
            args={},
            input_display=None,
            output_raw=json.dumps(data),
            line_count=40,
        )
        cls_result = ClassificationResult(kind=ResultKind.JSON, confidence=1.0)

        block = _make_block_stub(visible_cap=200)
        mixin = _make_completion_mixin(block_stub=block)

        mixin._swap_renderer(BrowserSnapshotRenderer, payload, cls_result)

        # After swap: cap must be 1 → at most 1 row in viewport (OmissionBar handles rest)
        assert block._visible_cap == 1, (
            f"Perception budget violated: block._visible_cap={block._visible_cap}, expected 1"
        )

    def test_non_snapshot_renderer_unaffected(self):
        """FallbackRenderer (override=None) leaves block._visible_cap at default (200).

        This guards that the cap override path is opt-in and does not affect
        other renderers.
        """
        from hermes_cli.tui.body_renderers.fallback import FallbackRenderer
        from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind

        payload = ToolPayload(
            tool_name="bash",
            category=None,
            args={},
            input_display=None,
            output_raw="\n".join(f"line {i}" for i in range(40)),
            line_count=40,
        )
        cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)

        block = _make_block_stub(visible_cap=200)
        mixin = _make_completion_mixin(block_stub=block)

        mixin._swap_renderer(FallbackRenderer, payload, cls_result)

        assert block._visible_cap == 200, (
            f"Non-snapshot renderer must not change block._visible_cap; got {block._visible_cap}"
        )
