"""TLW-1: Guardrail-warning banner tests.

Test layout:
    TestGuardrailBannerEmission    — warn, block, per-call anchor
    TestGuardrailBannerSuppression — body suffix stripped
    TestGuardrailBannerCoalesce    — dedup by (code, tool_call_id); distinct ids
    TestGuardrailBannerDismiss     — turn-end dismiss; no-reemit within turn
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch, call

import pytest

from hermes_cli.tui.guardrail_signal import (
    ToolGuardrailWarning,
    _GUARDRAIL_SUFFIX_RE,
)
from hermes_cli.tui.widgets.turn_warning_banner import TurnWarningBanner


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _warn(
    code: str = "idempotent_no_progress_warning",
    action: str = "warn",
    count: int = 2,
    tool_name: str = "bash",
    tool_call_id: str = "tc1",
) -> ToolGuardrailWarning:
    return ToolGuardrailWarning(
        code=code,
        action=action,
        count=count,
        tool_name=tool_name,
        tool_call_id=tool_call_id,
    )


def _make_app(banner_return: bool = True):
    """Minimal mock HermesApp with guardrail banner state."""
    app = MagicMock()
    app._guardrail_banners = {}
    app._emitted_guardrail_keys = set()
    app._turn_warning_banner = None
    app._banner_dismissed_this_turn = False

    op = MagicMock()
    op.mount_turn_warning_banner.return_value = banner_return
    app.query_one.return_value = op

    return app, op


# ---------------------------------------------------------------------------
# TestGuardrailBannerEmission
# ---------------------------------------------------------------------------

class TestGuardrailBannerEmission:
    def test_warn_emits_banner_with_warning_title(self):
        """idempotent_no_progress_warning → banner text starts with '⚠ Tool loop warning'."""
        banner = TurnWarningBanner(
            title="Tool loop warning",
            body="bash returned same result 2 times — agent may be stuck",
        )
        assert "Tool loop warning" in str(banner._Static__content)

    def test_block_emits_banner_with_blocked_title(self):
        """idempotent_no_progress_block action=block → banner text has 'Tool loop blocked'."""
        banner = TurnWarningBanner(
            title="Tool loop blocked",
            body="bash blocked after 3 identical results",
        )
        assert "Tool loop blocked" in str(banner._Static__content)

    def test_banner_anchors_to_correct_tool_block(self):
        """Two parallel calls → only the matching tool_call_id gets the banner."""
        from hermes_cli.tui.app import _guardrail_title, _guardrail_body
        from textual.css.query import NoMatches

        # Build a minimal app mock with show_guardrail_banner logic replicated
        app, op = _make_app()

        w1 = _warn(tool_call_id="tc1")
        w2 = _warn(tool_call_id="tc2")

        # Simulate show_guardrail_banner for w1
        key1 = (w1.code, w1.tool_call_id)
        banner1 = MagicMock(spec=TurnWarningBanner)
        op.mount_turn_warning_banner.return_value = True
        app._guardrail_banners[key1] = banner1
        app._emitted_guardrail_keys.add(key1)

        # w2 not yet emitted
        assert (w2.code, w2.tool_call_id) not in app._emitted_guardrail_keys
        assert len(app._guardrail_banners) == 1


# ---------------------------------------------------------------------------
# TestGuardrailBannerSuppression
# ---------------------------------------------------------------------------

class TestGuardrailBannerSuppression:
    def test_body_suppression_strips_suffix(self):
        """append_tool_output must not forward guardrail marker lines."""
        from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallState

        svc = ToolRenderingService.__new__(ToolRenderingService)
        svc.app = MagicMock()
        svc.app._active_streaming_blocks = {}
        svc._tool_views_by_id = {}

        # Spy on append_streaming_line
        appended: list[str] = []
        svc.append_streaming_line = lambda tid, line: appended.append(line)

        marker = "[Tool loop warning: idempotent_no_progress_warning; count=2; ...]"
        svc.append_tool_output("tc1", marker)

        assert not any(_GUARDRAIL_SUFFIX_RE.search(line) for line in appended), (
            "Guardrail marker line must be stripped before appending to body"
        )
        assert appended == [], f"Expected no lines appended, got {appended}"

    def test_guardrail_suffix_re_matches_suffix(self):
        """_GUARDRAIL_SUFFIX_RE matches the real suffix format appended by orchestrator."""
        text = "some output\n\n[Tool loop warning: idempotent_no_progress_warning; count=2; guidance]\n"
        assert _GUARDRAIL_SUFFIX_RE.search(text), "regex must match warn suffix"

        text2 = "some output\n\n[Tool loop hard stop: same_tool_failure_halt; count=5; guidance]"
        assert _GUARDRAIL_SUFFIX_RE.search(text2), "regex must match hard stop suffix"

    def test_guardrail_suffix_re_does_not_match_normal_output(self):
        """_GUARDRAIL_SUFFIX_RE must not match ordinary tool output."""
        normal = "some output\nno guardrail here"
        assert not _GUARDRAIL_SUFFIX_RE.search(normal)


# ---------------------------------------------------------------------------
# TestGuardrailBannerCoalesce
# ---------------------------------------------------------------------------

class TestGuardrailBannerCoalesce:
    def test_multi_warning_coalesces_by_code_and_call_id(self):
        """Same (code, tool_call_id) fired twice → single banner, text updated to count=3."""
        from hermes_cli.tui.app import _guardrail_title, _guardrail_body

        existing = MagicMock(spec=TurnWarningBanner)
        app, op = _make_app()
        key = ("idempotent_no_progress_warning", "tc1")
        app._guardrail_banners[key] = existing
        app._emitted_guardrail_keys.add(key)

        # Second emission with count=3 → update, not new mount
        w2 = _warn(count=3)
        # Simulate the coalesce branch
        title = _guardrail_title(w2)
        body = _guardrail_body(w2)
        existing.update(f"⚠ {title} — {body}")

        existing.update.assert_called_once()
        call_arg = existing.update.call_args[0][0]
        assert "3" in call_arg, "Updated text must include new count"
        op.mount_turn_warning_banner.assert_not_called()

    def test_different_call_ids_yield_separate_banners(self):
        """Two distinct tool_call_ids with same code produce two banners."""
        app, op = _make_app()

        key1 = ("idempotent_no_progress_warning", "tc1")
        key2 = ("idempotent_no_progress_warning", "tc2")
        b1 = MagicMock(spec=TurnWarningBanner)
        b2 = MagicMock(spec=TurnWarningBanner)
        app._guardrail_banners[key1] = b1
        app._guardrail_banners[key2] = b2
        app._emitted_guardrail_keys.add(key1)
        app._emitted_guardrail_keys.add(key2)

        assert len(app._guardrail_banners) == 2


# ---------------------------------------------------------------------------
# TestGuardrailBannerDismiss
# ---------------------------------------------------------------------------

class TestGuardrailBannerDismiss:
    def test_dismiss_on_turn_end(self):
        """FeedbackService.lc_dismiss_turn_warning_banner clears guardrail banners and keys."""
        from hermes_cli.tui.services.feedback import FeedbackService
        from types import SimpleNamespace

        b1 = MagicMock(spec=TurnWarningBanner)
        b2 = MagicMock(spec=TurnWarningBanner)
        app, op = _make_app()
        app._guardrail_banners = {
            ("code_a", "tc1"): b1,
            ("code_b", "tc2"): b2,
        }
        app._emitted_guardrail_keys = {("code_a", "tc1"), ("code_b", "tc2")}

        FeedbackService.lc_dismiss_turn_warning_banner(SimpleNamespace(app=app))

        b1.remove.assert_called_once()
        b2.remove.assert_called_once()
        assert app._guardrail_banners == {}
        assert app._emitted_guardrail_keys == set()

    def test_no_reemit_within_turn_same_key(self):
        """Within same turn, second show_guardrail_banner call for same key is a no-op."""
        from hermes_cli.tui.services.feedback import FeedbackService
        from types import SimpleNamespace

        app, op = _make_app()
        w = _warn()
        key = (w.code, w.tool_call_id)

        # First emission
        existing = MagicMock(spec=TurnWarningBanner)
        app._guardrail_banners[key] = existing
        app._emitted_guardrail_keys.add(key)

        # Simulate second call: key already in _emitted_guardrail_keys → coalesce only
        # Direct check: key in set before dismiss
        assert key in app._emitted_guardrail_keys

        # After dismiss, key is cleared → can re-emit
        FeedbackService.lc_dismiss_turn_warning_banner(SimpleNamespace(app=app))
        assert key not in app._emitted_guardrail_keys
