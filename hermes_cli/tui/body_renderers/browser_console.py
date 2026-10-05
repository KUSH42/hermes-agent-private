"""BrowserConsoleRenderer — phase-C display for browser_console tool output."""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, ClassVar

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.constants import GLYPH_ERR
from hermes_cli.tui.tool_category import strip_mcp_prefix

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload

_CONSOLE_TOOLS = frozenset({"browser_console"})
_MSG_VISIBLE_CAP = 8  # M-ARG-TRUNC-1: max message rows before continuation hint

def _level_styles(c):
    """Build per-level Rich Style objects from skin colors."""
    from rich.style import Style
    return {
        "log":     Style(dim=True),
        "debug":   Style(dim=True),
        "info":    Style(color=c.info),
        "warning": Style(color=c.warning),
        "warn":    Style(color=c.warning),
        "error":   Style(color=c.error, bold=True),
        "assert":  Style(color=c.error, bold=True),
    }


from rich.style import Style as _Style

_DEFAULT_LEVEL_STYLE: _Style = _Style()


class BrowserConsoleRenderer(BodyRenderer):
    kind: ClassVar
    kind_icon: ClassVar[str] = "▣"
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar[str] = "tail"
    _kind_axis_keyed: ClassVar[bool] = False  # tool_name-keyed; bypasses KIND comparison

    @classmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        name = strip_mcp_prefix((getattr(payload, "tool_name", "") or "").lower())
        return name in _CONSOLE_TOOLS

    def build(self):
        from rich.console import Group
        from rich.text import Text
        from rich.style import Style

        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: swallow
            # malformed/non-JSON tool output: best-effort fall back to raw text
            return Text(raw)

        messages = data.get("console_messages") or []
        js_errors = data.get("js_errors") or []

        if not messages and not js_errors:
            return Text("(no console output)", style="dim")

        c = self.colors
        styles = _level_styles(c)
        err_style = Style(color=c.error)
        err_dim_style = Style(color=c.error_dim, dim=True)

        # M-ARG-TRUNC-1: cap message rows before the js_errors section
        hidden_msg_count = 0
        if len(messages) > _MSG_VISIBLE_CAP:
            hidden_msg_count = len(messages) - _MSG_VISIBLE_CAP
            messages = messages[:_MSG_VISIBLE_CAP]

        group = []

        for msg in messages:
            level = (msg.get("type") or msg.get("level") or "log").lower()
            style = styles.get(level, _DEFAULT_LEVEL_STYLE)
            text = msg.get("text") or msg.get("message") or ""
            # TBV-11: icon+word format — drop fixed-width padding
            _LEVEL_ICONS = {
                "warning": "! warn",
                "warn":    "! warn",
                "info":    "i info",
                "error":   "✗ err",  # il-glyph-exempt: pre-DSR literal
                "assert":  "✗ err",  # il-glyph-exempt: pre-DSR literal
            }
            level_label = _LEVEL_ICONS.get(level, level)
            line = Text(no_wrap=False)
            line.append(f"{level_label} ", style=style)
            line.append(text, style=style)
            group.append(line)

        if hidden_msg_count:
            group.append(Text(f"  ↓ +{hidden_msg_count} more messages", style="dim"))  # il-glyph-exempt: pre-DSR literal

        if js_errors:
            group.append(Text("──", style=err_dim_style))
            badge = Text()
            badge.append(
                f" {len(js_errors)} JS error(s) ",
                style=Style(color="white", bgcolor=c.error, bold=True),  # il-tok-1-exempt: high-contrast badge text on error-colored background; skin-independent
            )
            group.append(badge)
            for err in js_errors:
                msg = err.get("message") or err.get("text") or str(err)
                line = Text(no_wrap=False)
                line.append("  " + msg, style=err_style)
                stack = err.get("stack") or ""
                if stack:
                    for frame in stack.splitlines()[:4]:
                        line.append("\n    " + frame.strip(), style=err_dim_style)
                group.append(line)

        return Group(*group)

    def summary_line(self, *, density=None, cls_result=None) -> str:
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except Exception:
            # malformed payload: best-effort fallback for the summary line; nothing to log
            _log.debug("browser_console summary_line: malformed JSON payload", exc_info=True)
            return "(console)"
        messages = data.get("console_messages") or []
        js_errors = data.get("js_errors") or []
        err_count = data.get("total_errors", 0) or sum(
            1 for m in messages
            if (m.get("type") or m.get("level") or "").lower() in {"error", "assert"}
        ) + len(js_errors)
        warn_count = sum(
            1 for m in messages
            if (m.get("type") or m.get("level") or "").lower() in {"warning", "warn"}
        )
        total = len(messages) + len(js_errors)

        if err_count:
            return f"{GLYPH_ERR} {err_count} error(s), {warn_count} warn(s) — {total} total"
        if warn_count:
            return f"⚠ {warn_count} warn(s) — {total} messages"  # il-glyph-exempt: pre-DSR literal
        return f"✓ {total} message(s)"  # il-glyph-exempt: pre-DSR literal


def _set_kind() -> None:
    # M-3: use first-class browser KIND constant (not generic JSON)
    from hermes_cli.tui.constants import KIND_BROWSER_CONSOLE
    BrowserConsoleRenderer.kind = KIND_BROWSER_CONSOLE


_set_kind()
