"""Arg-restate suppression map: keys whose values the body renderer already shows.

Used by both the on-screen args-row (_shared._build_args_row_text) and the
clipboard copy path (_completion._format_arg_summary) to avoid duplicating
information that the body or header already presents to the user.
"""
from __future__ import annotations

# M-ARG-1: arg keys whose values the body renderer already restates.
# The header arg-preview line is suppressed for these keys to avoid duplicate
# signal directly under the tool name.
_BODY_RESTATES_ARG: dict[str, frozenset] = {
    "browser_scroll":   frozenset({"direction"}),   # body: "✓ Scrolled down"
    "browser_click":    frozenset({"ref"}),           # body: chip shows element text
    "browser_type":     frozenset({"ref", "text"}),   # body: shows typed text
    "browser_press":    frozenset({"key"}),            # body: shows key pressed
    "browser_navigate": frozenset({"url"}),            # header chip shows url
    "browser_snapshot": frozenset({"full"}),           # body: snapshot tree
    "skill":            frozenset({"skill", "name"}),  # body: skill description
}


def _arg_summary_skip_keys(tool_name: str) -> frozenset:
    from hermes_cli.tui.tool_category import strip_mcp_prefix
    return _BODY_RESTATES_ARG.get(strip_mcp_prefix(tool_name or "").lower(), frozenset())
