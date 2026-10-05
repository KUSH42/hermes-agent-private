"""SkillRenderer — body for Skill tool invocations and MCP skill variants."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.tool_category import is_skill_tool as _is_skill_tool
from hermes_cli.tui.tool_category import strip_mcp_prefix as _strip_mcp

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ClassificationResult, ToolPayload


class SkillRenderer(BodyRenderer):
    # M-TB2-3: SkillRenderer is keyed on tool_name (is_skill_tool), not KIND axis.
    # Its `kind` attribute is a bare string sentinel, not a ResultKind member.
    kind: ClassVar[str] = "skill"  # type: ignore[assignment]  # ResultKind has no SKILL member
    _kind_axis_keyed: ClassVar[bool] = False  # tool_name-keyed renderer; KIND comparison must use _kind_axis_keyed
    kind_icon: ClassVar[str] = "✦"  # il-glyph-exempt: pre-DSR literal
    supports_streaming: ClassVar[bool] = False  # AUD7-JSON H-JSON-1: no render_stream_line override; streaming tier falls back via NotImplementedError
    truncation_bias: ClassVar[str] = "tail"

    @classmethod
    def accepts(cls, phase, density) -> bool:  # noqa: ARG003
        return True  # serves all phases: STARTED, STREAMING, COMPLETING, DONE

    @classmethod
    def can_render(cls, cls_result, payload) -> bool:
        # il-mcp-1-exempt: MCP name canonicalization is inside is_skill_tool (calls strip_mcp_prefix)
        return _is_skill_tool(getattr(payload, "tool_name", None) or "")

    def build(self):
        from rich.console import Group
        from rich.text import Text
        from rich.style import Style

        c = self.colors
        skill_name = self._skill_name()
        args_blurb = self._args_blurb()
        raw = getattr(self.payload, "output_raw", "") or ""

        header_lines: list = []
        title = Text()
        title.append(self.kind_icon + " ", style=Style(color=c.accent, bold=True))
        title.append(skill_name, style=Style(color=c.accent, bold=True))
        header_lines.append(title)
        if args_blurb:
            args_text = Text()
            args_text.append("  ")  # 2-space indent under glyph
            args_text.append(args_blurb, style=Style(color=c.muted))
            header_lines.append(args_text)

        body_renderable = self._body_renderable(raw)
        return Group(*header_lines, Text(""), body_renderable)

    def _skill_name(self) -> str:
        # Skill name from tool args: `skill` kwarg is canonical for built-in Skill;
        # for mcp__<server>__<tok> fall back to the stripped token.
        args = getattr(self.payload, "args", None) or {}
        name = (
            args.get("skill")
            or args.get("name")
            or _strip_mcp(getattr(self.payload, "tool_name", "") or "")
            or "skill"
        )
        return str(name)

    def _args_blurb(self) -> str:
        args = getattr(self.payload, "args", None) or {}
        blurb = args.get("args") or args.get("input") or args.get("query") or ""
        if not blurb:
            return ""
        s = str(blurb).strip().replace("\n", " ")
        return s[:120] + ("…" if len(s) > 120 else "")

    def _body_renderable(self, raw: str):
        import json as _json
        from rich.text import Text
        if not raw.strip():
            from hermes_cli.tui.body_renderers._grammar import GLYPH_NO_DATA
            return Text(GLYPH_NO_DATA, style="dim")
        if self._looks_like_markdown(raw):
            try:
                from rich.markdown import Markdown
                return Markdown(raw, code_theme="ansi_dark")
            except Exception:  # il-ex-1-exempt: Markdown render failure falls back to text; safe to skip
                _log.debug("SkillRenderer: Markdown render failed; falling back to text", exc_info=True)
        # JSON path: pretty-print so long values break into multiple lines.
        # Each indented line is a separate write() in RichLog (no_wrap=True),
        # so indented JSON renders correctly without horizontal overflow.
        stripped = raw.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                parsed = _json.loads(stripped)
            except (ValueError, _json.JSONDecodeError):  # il-ex-1-exempt: malformed JSON falls back to text; safe to skip
                _log.debug("SkillRenderer: JSON parse failed; falling back to raw text", exc_info=True)
                parsed = None
            if isinstance(parsed, dict) and "success" in parsed and (
                "data" in parsed or "description" in parsed or "tags" in parsed
            ):
                try:
                    return self._render_skill_envelope(parsed)
                except Exception:  # il-ex-1-exempt: envelope render failure falls back to Syntax; safe to skip
                    _log.debug("SkillRenderer: envelope render failed; falling back to Syntax", exc_info=True)
            if parsed is not None:
                pretty = _json.dumps(parsed, indent=2, ensure_ascii=False)
                from rich.syntax import Syntax
                return Syntax(pretty, "json", theme="ansi_dark", word_wrap=True)
        return Text(raw)

    def _render_skill_envelope(self, parsed: dict):
        """Render the Skill JSON envelope as a structured Rich Group."""
        from rich.console import Group
        from rich.text import Text
        from rich.markdown import Markdown
        from rich.style import Style

        c = self.colors
        # AUD8-SKL flat-envelope fix: real skill tool returns flat JSON (success + name/description/tags at top);
        # legacy nested form keeps "data" wrapper. Prefer flat, fall back to data.
        data = parsed if "description" in parsed or "tags" in parsed else (parsed.get("data") or {})
        parts: list = []

        # 1. Description block
        description = data.get("description") or ""
        if description:
            if "\n" in description or "## " in description or "# " in description:
                parts.append(Markdown(description, code_theme="ansi_dark"))
            else:
                parts.append(Text(description))

        # 2. Tags row
        tags = data.get("tags") or []
        if tags:
            tags_text = Text()
            tags_text.append("· " + " · ".join(str(t) for t in tags), style=Style(color=c.muted))
            parts.append(tags_text)

        # 3. Related skills row
        related = data.get("related_skills") or []
        if related:
            related_text = Text()
            related_text.append(
                "related: " + ", ".join(str(r) for r in related),
                style=Style(color=c.muted),
            )
            parts.append(related_text)

        # 4. Platforms row
        platforms = data.get("platforms") or []
        if platforms and platforms != ["all"]:
            platforms_text = Text()
            platforms_text.append(
                "platforms: " + ", ".join(str(p) for p in platforms),
                style=Style(color=c.muted),
            )
            parts.append(platforms_text)

        # 5. Failure row
        if parsed.get("success") is False:
            error_msg = data.get("error") or data.get("message") or "unknown error"
            error_text = Text()
            error_text.append(str(error_msg), style=Style(color=c.error))
            parts.append(error_text)

        if not parts:
            return Text("")
        return Group(*parts)

    @staticmethod
    def _looks_like_markdown(s: str) -> bool:
        # Cheap heuristic — Skill outputs are predominantly SKILL.md style.
        head = s.lstrip()[:200]
        return (
            head.startswith("#")
            or head.startswith("- ")
            or head.startswith("* ")
            or "```" in head
        )

    def summary_line(self, *, density=None, cls_result=None) -> str:
        name = self._skill_name()
        raw = getattr(self.payload, "output_raw", "") or ""
        if not raw:
            return name
        return f"{name} · {len(raw)}B"

