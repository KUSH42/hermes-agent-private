"""Tests for prose output polish: M-ARG-TRUNC-1, L-SCROLL-1."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest


# ---------------------------------------------------------------------------
# M-ARG-TRUNC-1: BrowserConsoleRenderer caps messages and shows continuation hint
# ---------------------------------------------------------------------------

def _make_console_payload(n_messages: int, n_errors: int = 0):
    """Build a mock ToolPayload with JSON console output."""
    messages = [{"type": "log", "text": f"msg {i}"} for i in range(n_messages)]
    js_errors = [{"message": f"err {i}"} for i in range(n_errors)]
    data = {"console_messages": messages, "js_errors": js_errors}
    payload = MagicMock()
    payload.output_raw = json.dumps(data)
    payload.tool_name = "browser_console"
    return payload


def _build_renderer(payload):
    from hermes_cli.tui.body_renderers.browser_console import BrowserConsoleRenderer
    from hermes_cli.tui.tool_payload import ClassificationResult
    cls_result = MagicMock(spec=ClassificationResult)
    return BrowserConsoleRenderer(payload, cls_result, app=None)


def _collect_plain_texts(group):
    """Extract .plain from all Rich Text renderables in a Group."""
    texts = []
    for item in group._renderables:
        plain = getattr(item, "plain", None)
        if plain is not None:
            texts.append(plain)
    return texts


class TestBrowserConsoleMessageCap:
    def test_regression_m_arg_trunc_1_continuation_hint_shown(self):
        """20 messages → capped at 8, hint shows +12 more."""
        from hermes_cli.tui.body_renderers.browser_console import _MSG_VISIBLE_CAP
        payload = _make_console_payload(n_messages=20)
        renderer = _build_renderer(payload)
        result = renderer.build()

        texts = _collect_plain_texts(result)
        hint_texts = [t for t in texts if "more messages" in t]
        assert hint_texts, f"Expected a 'more messages' hint; got texts: {texts}"
        assert "+12 more messages" in hint_texts[0], f"Unexpected hint: {hint_texts[0]}"

        # Message lines appear before the hint
        hint_idx = texts.index(hint_texts[0])
        msg_lines = [t for t in texts[:hint_idx] if t.strip() and "more messages" not in t]
        assert len(msg_lines) == _MSG_VISIBLE_CAP, (
            f"Expected exactly {_MSG_VISIBLE_CAP} message lines before hint, got {len(msg_lines)}"
        )

    def test_regression_m_arg_trunc_1_short_expression_no_hint(self):
        """4 messages (≤ cap) → no continuation hint."""
        payload = _make_console_payload(n_messages=4)
        renderer = _build_renderer(payload)
        result = renderer.build()

        texts = _collect_plain_texts(result)
        hint_texts = [t for t in texts if "more messages" in t]
        assert not hint_texts, f"Should not show hint for 4 messages; got: {hint_texts}"


# ---------------------------------------------------------------------------
# L-SCROLL-1: OutputPanelScrollBadge has text-align: right in TCSS
# ---------------------------------------------------------------------------

class TestScrollBadgeAlignment:
    def test_regression_l_scroll_1_badge_text_right_aligned(self):
        """hermes.tcss must declare text-align: right for OutputPanelScrollBadge."""
        tcss_path = (
            Path(__file__).parent.parent.parent
            / "hermes_cli" / "tui" / "hermes.tcss"
        )
        content = tcss_path.read_text()

        # Find the OutputPanelScrollBadge block
        start = content.find("OutputPanelScrollBadge {")
        assert start != -1, "OutputPanelScrollBadge rule not found in hermes.tcss"
        end = content.find("}", start)
        rule_block = content[start:end + 1]

        assert "text-align: right" in rule_block, (
            f"OutputPanelScrollBadge rule missing 'text-align: right':\n{rule_block}"
        )
