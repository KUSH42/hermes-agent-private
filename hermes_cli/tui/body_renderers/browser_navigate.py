"""BrowserNavigateRenderer — phase-C display for browser navigation and action tools."""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, ClassVar

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
from hermes_cli.tui.constants import GLYPH_ERR
from hermes_cli.tui.tool_category import strip_mcp_prefix as _canonical_strip_mcp_prefix

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload

_NAV_TOOLS = frozenset({
    "browser_navigate",
    "browser_back",
})

_ACTION_TOOLS = frozenset({
    "browser_click",
    "browser_type",
    "browser_scroll",
    "browser_press",
})


def _strip_mcp_prefix(tool_name: str) -> str:
    """Return the bare tool token; strips `mcp__<server>__` if present."""
    return _canonical_strip_mcp_prefix(tool_name or "").lower()


def _status_color(status: int, c) -> str:
    """Return a skin hex for the HTTP status range using SkinColors fields."""
    if 200 <= status < 300:
        return c.success
    if 300 <= status < 400:
        return c.warning
    if 400 <= status < 600:
        return c.error
    return c.muted


class BrowserNavigateRenderer(BodyRenderer):
    kind: ClassVar  # set at module level below
    kind_icon: ClassVar[str] = "→"  # il-glyph-exempt: pre-DSR literal
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar[str] = "tail"
    _kind_axis_keyed: ClassVar[bool] = False  # tool_name-keyed; bypasses KIND comparison

    @classmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        tok = _strip_mcp_prefix(getattr(payload, "tool_name", ""))
        return tok in _NAV_TOOLS or tok in _ACTION_TOOLS

    def build(self):
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: swallow
            # malformed/non-JSON tool output: best-effort fall back to raw text
            from rich.text import Text
            return Text(raw)

        data = filter_result_dict(data)
        success = bool(data.get("success", True))
        tool_name = getattr(self.payload, "tool_name", "")
        tok = _strip_mcp_prefix(tool_name)

        if tok in _NAV_TOOLS:
            return self._build_nav(data, success)
        return self._build_action(data, success, tok)

    def _build_nav(self, data: dict, success: bool):
        from rich.text import Text
        from rich.style import Style
        c = self.colors
        url = data.get("final_url") or data.get("url") or ""
        title = data.get("title") or data.get("page_title") or ""
        raw_status = data.get("status_code") or data.get("status") or (200 if success else 0)
        try:
            status = int(raw_status)
        except (TypeError, ValueError):  # il-ex-1-exempt: swallow
            # malformed status field: fall back to a default based on success
            status = 200 if success else 0

        raw_size = data.get("content_length")
        try:
            size_bytes = int(raw_size) if raw_size is not None else None
        except (TypeError, ValueError):  # il-ex-1-exempt: non-numeric content_length is silently dropped
            size_bytes = None

        if size_bytes is not None:
            from hermes_cli.tui.tool_result_parse import _humanize_bytes
            size_human: str | None = _humanize_bytes(size_bytes)
        else:
            size_human = None

        status_hex = _status_color(status, c)

        result = Text()
        result.append(f" {status} ", style=Style(color=status_hex, bold=True))
        result.append("  ")
        result.append(url, style=Style(color=status_hex, link=url))

        if title or size_human:
            title_line = Text()
            if title:
                title_line.append(title, style="bold")
            if size_human:
                if title:
                    title_line.append(" · ", style=Style(color=c.muted))
                title_line.append(size_human, style=Style(color=c.muted))
            result.append("\n  ")
            result.append_text(title_line)

        if not success and data.get("error"):
            result.append(f"\n  {data['error']}", style=Style(color=c.error))

        return result

    def _build_action(self, data: dict, success: bool, tok: str):
        from rich.text import Text
        from rich.style import Style
        c = self.colors
        verb_map = {
            "browser_click":  "Clicked",
            "browser_type":   "Typed",
            "browser_scroll": "Scrolled",
            "browser_press":  "Pressed",
        }
        verb = verb_map.get(tok, tok)  # tok is already stripped (bare token, not MCP-prefixed)
        action = tok.replace("browser_", "")  # infinitive form for error messages (e.g. "click", "type")
        # TBV-1: prefer human-readable element label over opaque ref ID
        element = data.get("element")
        ref = data.get("ref")
        if element:
            label = element
            suffix = f" (ref={ref})" if ref else ""
        elif tok == "browser_scroll":
            # Scroll has no natural element target; show direction if available.
            # Result dict uses key "scrolled" (str direction or bool True).
            direction = data.get("scrolled")
            label = direction.lower() if isinstance(direction, str) else ""
            suffix = ""
        else:
            label = ref or data.get("key") or data.get("text", "")[:40] or "?"
            suffix = ""
        target_text = Text(label) + Text(suffix, style="dim")
        icon = "✓" if success else GLYPH_ERR  # il-glyph-exempt: pre-DSR literal
        color_hex = c.success if success else c.error
        line = Text()
        line.append(f"{icon} {verb}", style=Style(color=color_hex, bold=True))
        if label or suffix:
            line.append(" ")
            line.append_text(target_text)
        if not success:
            error_detail = data.get("error") or ""
            if error_detail:
                line.append(f"\n  Failed to {action} {label}: {error_detail}", style=Style(color=c.error))
            else:
                line.append(f"\n  Failed to {action} {label}", style=Style(color=c.error))
        return line

    def summary_line(self, *, density=None, cls_result=None) -> str:
        raw = getattr(self.payload, "output_raw", "") or ""
        tool_name = getattr(self.payload, "tool_name", "")
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: swallow
            # non-JSON output is expected when the browser tool crashes or returns plain text
            return f"({tool_name})"
        data = filter_result_dict(data)
        tok = _strip_mcp_prefix(tool_name)
        if tok in _ACTION_TOOLS:
            success = bool(data.get("success", True))
            icon = "✓" if success else GLYPH_ERR  # il-glyph-exempt: pre-DSR literal
            if tok == "browser_scroll":
                # "scrolled" may be a direction string ("down") or bool True.
                direction = data.get("scrolled")
                target = direction.lower() if isinstance(direction, str) else ""
            else:
                target = data.get("element") or data.get("ref") or data.get("text", "")[:30] or ""
            verb_map = {"browser_click": "click", "browser_type": "type",
                        "browser_scroll": "scroll", "browser_press": "press"}
            verb = verb_map.get(tok, tok)
            return f"{icon} {verb} {target}".strip()
        title = data.get("title") or data.get("page_title") or ""
        url = data.get("url") or ""
        return (title or url or "(navigate)")[:60]


def _set_kind() -> None:
    # M-3: use first-class browser KIND constant (not generic JSON)
    from hermes_cli.tui.constants import KIND_BROWSER_NAVIGATE
    BrowserNavigateRenderer.kind = KIND_BROWSER_NAVIGATE


_set_kind()
