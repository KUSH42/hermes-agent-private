"""Tests for M-CMP-1: single hint row — overlay-open placeholder gating.

Spec: /home/xush/.hermes/spec_composer_single_hint_row.md
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.input._assist import AssistKind
from textual.css.query import NoMatches


# ---------------------------------------------------------------------------
# Stub helpers
# ---------------------------------------------------------------------------

def _make_app_stub(*, interrupt_visible: bool = False, pre_mount: bool = False, app_width: int = 80):
    """Return a minimal app stub for _refresh_placeholder / _interrupt_overlay_visible testing."""
    app = MagicMock()
    if pre_mount:
        app.query_one.side_effect = NoMatches("#interrupt-overlay")
    else:
        overlay_stub = SimpleNamespace()
        overlay_stub.has_class = lambda cls: interrupt_visible and cls == "--visible"
        app.query_one.return_value = overlay_stub
    app.size = SimpleNamespace(width=app_width)
    app._flash_hint = MagicMock()
    return app


def _make_stub(
    *,
    interrupt_visible: bool = False,
    disabled: bool = False,
    assist: AssistKind = AssistKind.NONE,
    rev_mode: bool = False,
    bash_mode: bool = False,
    error_state_val: str | None = None,
    app_width: int = 80,
    pre_mount: bool = False,
):
    """Return a stub that exercises _refresh_placeholder and _interrupt_overlay_visible.

    Builds a plain object (not HermesInput) that satisfies the attribute protocol
    read by both methods, then binds the production implementations from HermesInput.
    This avoids requiring a live Textual App while testing the real logic.
    """
    from hermes_cli.tui.input.widget import HermesInput

    placeholder_log: list[str] = []

    # _bash_mode captured for the closure below
    _bash_mode = bash_mode

    class _Stub:
        """Minimal attribute stub for _refresh_placeholder / _interrupt_overlay_visible."""

        def __init__(self) -> None:
            self.app = _make_app_stub(
                interrupt_visible=interrupt_visible,
                pre_mount=pre_mount,
                app_width=app_width,
            )
            self.disabled = disabled
            self.assist = assist
            self._rev_mode = rev_mode
            self._rev_query = ""
            self._rev_match_idx = -1
            self._rev_total_matches = 0
            self.error_state = error_state_val
            self._idle_placeholder = "Type a message  ·  @file  ·  /cmd  ·  $skill  ·  !shell"

        def has_class(self, cls: str) -> bool:
            return cls == "--bash-mode" and _bash_mode

        @property
        def placeholder(self) -> str:
            return placeholder_log[-1] if placeholder_log else ""

        @placeholder.setter
        def placeholder(self, value: str) -> None:
            placeholder_log.append(value)

        # Bind real production logic
        _interrupt_overlay_visible = HermesInput._interrupt_overlay_visible
        _refresh_placeholder = HermesInput._refresh_placeholder

    stub = _Stub()
    stub._placeholder_written = placeholder_log
    return stub


# ---------------------------------------------------------------------------
# TestPlaceholderPriority
# ---------------------------------------------------------------------------

class TestPlaceholderPriority:
    def test_interrupt_overlay_visible_sets_overlay_hint(self):
        """When interrupt overlay is visible, placeholder = overlay confirmation hint."""
        stub = _make_stub(interrupt_visible=True, disabled=False)
        stub._refresh_placeholder()
        assert stub._placeholder_written[-1] == "Tab · Enter confirm · Esc dismiss"

    def test_interrupt_overlay_beats_streaming(self):
        """Interrupt overlay wins even when disabled=True (streaming in progress)."""
        stub = _make_stub(interrupt_visible=True, disabled=True)
        stub._refresh_placeholder()
        assert stub._placeholder_written[-1] == "Tab · Enter confirm · Esc dismiss"

    def test_streaming_hint_without_overlay(self):
        """disabled=True with no overlay → streaming hint."""
        stub = _make_stub(interrupt_visible=False, disabled=True)
        stub._refresh_placeholder()
        assert stub._placeholder_written[-1] == "running…  ·  Ctrl+C to interrupt"

    def test_idle_hint_default(self):
        """Neither disabled nor overlay → idle placeholder."""
        stub = _make_stub(interrupt_visible=False, disabled=False)
        stub._refresh_placeholder()
        assert stub._placeholder_written[-1] == stub._idle_placeholder


# ---------------------------------------------------------------------------
# TestOverlayDetection
# ---------------------------------------------------------------------------

class TestOverlayDetection:
    def test_assist_overlay_shows_explicit_hint(self):
        """AssistKind.OVERLAY with no interrupt overlay → command overlay hint (not stale)."""
        stub = _make_stub(assist=AssistKind.OVERLAY, interrupt_visible=False, disabled=False)
        # Pre-populate with a stale value to confirm it is explicitly overwritten
        stub._placeholder_written.append("stale placeholder")
        stub._refresh_placeholder()
        assert stub._placeholder_written[-1] == "/cmd · $skill · Enter send · Esc cancel"

    def test_overlay_close_restores_streaming_hint(self):
        """When overlay closes while streaming, streaming hint is restored on next refresh."""
        # Overlay open + streaming
        stub_open = _make_stub(interrupt_visible=True, disabled=True)
        stub_open._refresh_placeholder()
        assert stub_open._placeholder_written[-1] == "Tab · Enter confirm · Esc dismiss"

        # Overlay closed, still streaming
        stub_closed = _make_stub(interrupt_visible=False, disabled=True)
        stub_closed._refresh_placeholder()
        assert stub_closed._placeholder_written[-1] == "running…  ·  Ctrl+C to interrupt"


# ---------------------------------------------------------------------------
# TestRegression
# ---------------------------------------------------------------------------

class TestRegression:
    def test_overlay_visible_before_mount_does_not_raise(self):
        """_interrupt_overlay_visible() returns False and does not raise pre-mount."""
        stub = _make_stub(pre_mount=True, disabled=False)
        # Bound as a real method — must not raise despite NoMatches
        result = stub._interrupt_overlay_visible()
        assert result is False

    def test_screenshot_repro_single_hint(self):
        """Repro: streaming + interrupt overlay open simultaneously → single overlay hint.

        Before the fix, _refresh_placeholder fell through to the idle placeholder
        when disabled transiently became False during focus transitions while the
        interrupt overlay was open.
        """
        stub = _make_stub(interrupt_visible=True, disabled=True)
        stub._refresh_placeholder()

        last = stub._placeholder_written[-1]
        assert last == "Tab · Enter confirm · Esc dismiss"
        assert last != "running…  ·  Ctrl+C to interrupt"
        assert "Type a message" not in last
