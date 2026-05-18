"""BrowserSnapshotRenderer — phase-C display for browser_snapshot accessibility-tree output."""
from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, ClassVar

from rich.console import Group
from rich.rule import Rule
from rich.style import Style
from rich.text import Text

from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.constants import GLYPH_ERR
from hermes_cli.tui.tool_category import strip_mcp_prefix

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload

_SNAPSHOT_SUFFIX_TOKENS = ("browser_snapshot",)

_LANDMARK_ROLES = frozenset({
    "heading", "button", "link", "textbox", "checkbox", "combobox",
    "listitem", "row", "columnheader",
})

_LEAF_ROLES = frozenset({"text", "StaticText", "img", "image", "LineBreak"})

_MAX_TREE_LINES = 200
_INDENT = "  "


def _walk_tree(node: dict, out: list, depth: int) -> None:
    """Recursively render an a11y tree node into Rich Text lines."""
    role = node.get("role") or node.get("type") or "?"
    name = node.get("name") or node.get("text") or ""
    href = node.get("href") or node.get("url") or ""

    indent = _INDENT * depth
    line = Text(no_wrap=True)
    line.append(indent)

    if role in _LANDMARK_ROLES:
        line.append(f"[{role}]", style="bold cyan")  # il-tok-1-exempt: a11y tree landmark role label; semantic cyan for accessibility output; skin-independent
        if name:
            line.append(f" {name}", style="bold")
    elif role in _LEAF_ROLES:
        if name:
            line.append(name, style="dim")
        else:
            return  # skip invisible leaf
    else:
        line.append(f"[{role}]", style="dim")
        if name:
            line.append(f" {name}")

    if href:
        line.append(f"  → {href}", style=Style(dim=True, link=href))  # il-glyph-exempt: pre-DSR literal

    out.append(line)

    if role not in _LEAF_ROLES:
        for child in node.get("children") or []:
            _walk_tree(child, out, depth + 1)


_REF_RE = re.compile(r"\[ref=[^\]]+\]")
_URL_RE = re.compile(r"/url:\s*\"[^\"]*\"")


def _render_text_snapshot(text: str) -> list[Text]:
    """Style a pre-formatted a11y text tree. Each input line maps to one Text.

    Uses overflow='fold' (not no_wrap=True like _walk_tree) because the upstream
    text already encodes its own indent-based structure that benefits from soft
    wrapping when terminal width is narrow; _walk_tree builds its own indent and
    relies on hard truncation to keep tree alignment.
    """
    # Filter blank/whitespace-only lines up-front so the count semantics match
    # summary_line (which also filters blanks). Without this, a payload with a
    # trailing newline would show "1 more lines" on the truncation tail.
    raw_lines = [ln for ln in text.splitlines() if ln.strip()]
    out: list[Text] = []
    for raw_line in raw_lines[:_MAX_TREE_LINES]:
        line = Text(raw_line, overflow="fold")
        # Dim ref and url annotations (full match span, including brackets/quotes,
        # is dimmed so the visual chunk reads as one piece of metadata).
        for m in _REF_RE.finditer(raw_line):
            line.stylize("dim", m.start(), m.end())
        for m in _URL_RE.finditer(raw_line):
            line.stylize("dim", m.start(), m.end())
        out.append(line)
    if len(raw_lines) > _MAX_TREE_LINES:
        from hermes_cli.tui.tool_blocks._shared import format_truncation
        out.append(Text(
            f"  … {format_truncation(_MAX_TREE_LINES, len(raw_lines), 'lines')}",
            style="dim",
        ))
    return out


def _count_nodes(node) -> int:
    if not isinstance(node, dict) or not node:
        return 0
    return 1 + sum(_count_nodes(c) for c in (node.get("children") or []))


class BrowserSnapshotRenderer(BodyRenderer):
    kind: ClassVar  # set at module level below
    kind_icon: ClassVar[str] = "≣"
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar[str] = "priority"
    _kind_axis_keyed: ClassVar[bool] = False  # tool_name-keyed; bypasses KIND comparison

    @classmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        name = strip_mcp_prefix((getattr(payload, "tool_name", "") or "").lower())
        return any(
            name == tok or name.endswith(f"__{tok}")
            for tok in _SNAPSHOT_SUFFIX_TOKENS
        )

    def build(self):
        try:
            return self._build_inner()
        except Exception:
            _log.exception("BrowserSnapshotRenderer.build failed; falling back")
            raise

    def _build_inner(self):
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: swallow
            # malformed/non-JSON tool output: best-effort fall back to raw text
            return Text(raw)

        data = filter_result_dict(data)
        success = bool(data.get("success", True))
        url = data.get("url") or ""
        title = data.get("title") or data.get("page_title") or ""

        group = []

        if url or title:
            hdr = Text()
            if url:
                hdr.append(f"🌐 {url}", style=Style(link=url))  # il-glyph-exempt: literal URL marker emoji
            if title:
                hdr.append(f"  —  {title}" if url else title, style="bold")
            group.append(hdr)
            group.append(Rule(style="dim"))

        if not success:
            err = data.get("error") or "(snapshot failed)"
            group.append(Text(f"{GLYPH_ERR} {err}", style=Style(color=self.colors.error)))
            return Group(*group)

        snapshot = data.get("snapshot") or data.get("tree")

        if isinstance(snapshot, str) and snapshot.strip():
            group.extend(_render_text_snapshot(snapshot))
        elif isinstance(snapshot, dict) and snapshot:
            lines: list = []
            _walk_tree(snapshot, lines, depth=0)
            group.extend(lines[:_MAX_TREE_LINES])
            if len(lines) > _MAX_TREE_LINES:
                from hermes_cli.tui.tool_blocks._shared import format_truncation
                group.append(Text(
                    f"  … {format_truncation(_MAX_TREE_LINES, len(lines), 'tree nodes')}",
                    style="dim",
                ))
        elif isinstance(snapshot, list):
            group.append(Text("(unsupported snapshot type)", style="dim"))
        elif not group:
            group.append(Text("(empty snapshot)", style="dim"))

        return Group(*group)

    def summary_line(self, *, density=None, cls_result=None) -> str:
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: swallow
            # summary_line is display-only; malformed payload is a safe fallback
            return "(snapshot)"
        title = data.get("title") or data.get("page_title") or ""
        url = data.get("url") or ""
        snapshot = data.get("snapshot") or data.get("tree")
        if isinstance(snapshot, str):
            node_count = sum(1 for _ in snapshot.splitlines() if _.strip())
        else:
            node_count = _count_nodes(snapshot) if snapshot else 0
        label = title or url or "snapshot"
        if node_count:
            return f"{label[:50]}  ({node_count} nodes)"
        return label[:60]


def _set_kind() -> None:
    # M-3: use first-class browser KIND constant (not generic JSON)
    from hermes_cli.tui.constants import KIND_BROWSER_SNAPSHOT
    BrowserSnapshotRenderer.kind = KIND_BROWSER_SNAPSHOT


_set_kind()
