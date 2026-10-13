"""StreamingBodyRenderer — per-category streaming and finalize rendering strategy.

Architecture: tui-tool-panel-v2-spec.md §5.

Phase 2 delivers the renderer hierarchy and integrates it with the four
existing body-render paths. The streaming state machines in
ExecuteCodeBlock, WriteFileBlock, and StreamingToolBlock are untouched;
they delegate per-line formatting here.

Nine concrete renderers (§5.3):
    ShellRenderer          — ANSI passthrough, no finalize
    StreamingCodeRenderer  — per-line Pygments + rich.Syntax finalize; extends with
                             render_code_line / render_output_line / finalize_code
                             for the two-section ExecuteCodeBlock layout (§5.3.1)
    FileRenderer           — write-file per-line Syntax, full-body rehighlight,
                             diff-line path formatting
    StreamingSearchRenderer — plain stream; structured finalize + extract_sidecar
    WebRenderer            — ANSI passthrough; JSON/text finalize
    AgentRenderer          — ANSI passthrough; no finalize
    TextRenderer           — ANSI passthrough fallback; no finalize
    MCPBodyRenderer        — ANSI passthrough; MCP JSON content extraction
    PlainBodyRenderer      — catch-all fallback; can_render always False

R-2B-2: all nine inherit from BodyRenderer (ABC tier). R-2B-5 deleted
the legacy selection machinery; StreamingBodyRenderer is now aliased to
BodyRenderer for backward compatibility.
"""

from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from rich.text import Text

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.perf import measure
from hermes_cli.tui.services.tools import ToolCallState
from hermes_cli.tui.body_renderers._regex import DIFF_ARROW_RE as _DIFF_ARROW_RE, DIFF_HEADER_RE as _DIFF_HEADER_RE  # L-TB-10
from hermes_cli.tui.tool_payload import ResultKind

if TYPE_CHECKING:
    from rich.console import ConsoleRenderable
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.body_renderers import SkinColors
    from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult
    from hermes_cli.tui.tool_panel.layout_resolver import LayoutDecision
    from hermes_cli.tui.services.tools import ToolCallViewState

_log = logging.getLogger(__name__)


# Phases accepted by all streaming-tier renderers.
_STREAMING_PHASES: frozenset[ToolCallState] = frozenset({
    ToolCallState.STARTED,
    ToolCallState.STREAMING,
})


# ---------------------------------------------------------------------------
# StreamingBodyRenderer — BodyRenderer alias for backward compatibility.
# R-2B-5: legacy selection machinery deleted; alias lets out-of-tree importers
# of StreamingBodyRenderer survive until they migrate to BodyRenderer directly.
# ---------------------------------------------------------------------------

StreamingBodyRenderer = BodyRenderer


# ---------------------------------------------------------------------------
# H-GUT-2: canonical diff-line helper — routes gutter through diff_gutter()
# so that meta={"copyable": False} is always set (spec_gut_c_diff_gutter_unification.md)
# ---------------------------------------------------------------------------

def _render_streaming_diff_line(plain: str, colors: "SkinColors") -> "Text":
    """Return a styled Rich Text for a single diff content line.

    Routes the gutter character through _grammar.diff_gutter() so that the
    ``meta={"copyable": False}`` contract is satisfied and
    CopyableRichLog._filter_non_copyable correctly strips the sign on copy.
    Only handles +/-/context lines; hunk headers and file headers are
    handled upstream and must NOT be passed here.
    """
    from rich.style import Style
    from hermes_cli.tui.body_renderers._grammar import diff_gutter

    if plain.startswith("+"):
        content = plain[1:]
        t = diff_gutter("+", colors=colors)
        t.append(content, style=Style(bgcolor=colors.diff_add_bg))
        t.style = Style(bgcolor=colors.diff_add_bg)
        return t
    if plain.startswith("-"):
        content = plain[1:]
        t = diff_gutter("-", colors=colors)
        t.append(content, style=Style(bgcolor=colors.diff_del_bg))
        t.style = Style(bgcolor=colors.diff_del_bg)
        return t
    # Context line (leading space or bare)
    content = plain[1:] if plain.startswith(" ") else plain
    t = diff_gutter(" ", colors=colors)
    t.append(content, style=Style(color=colors.muted))
    return t


# ---------------------------------------------------------------------------
# ShellRenderer — terminal / bash (ANSI passthrough)
# ---------------------------------------------------------------------------


class ShellRenderer(BodyRenderer):
    """Shell stdout: Text.from_ansi; JSON/YAML finalize on completion."""

    kind = ResultKind.TEXT
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    truncation_bias = "tail"
    kind_icon = "$"

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_category import ToolCategory
        return getattr(payload, "category", None) == ToolCategory.SHELL

    def build(self) -> "ConsoleRenderable":
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        return Text.from_ansi(raw)

    def finalize(self, all_plain: list[str], **kw: object) -> "ConsoleRenderable | None":
        """C3: re-render as syntax-highlighted block when output is JSON or YAML.

        R-X1: skip swap when content contains ANSI escapes or config disables swap.
        Emits a leading rule notice when swap occurs.
        """
        import json as _json
        from rich.syntax import Syntax
        from hermes_cli.tui.body_renderers import SkinColors, build_rule

        text = "\n".join(all_plain).strip()

        # R-X1: skip swap if content already has ANSI escape sequences
        if "\x1b[" in text:
            return None

        app = kw.get("app")

        # R-X1: config gate — swap_on_complete=false → keep as-streamed
        if app is not None:
            try:
                swap = app.config.get("tui", {}).get("render", {}).get("swap_on_complete", True)
                if not swap:
                    return None
            except Exception:  # il-ex-1-exempt: config unavailable — proceed with swap (default=True behaviour); intentional_fire_and_forget
                pass

        colors = SkinColors.from_app(app)
        theme = colors.syntax_theme

        lang: str | None = None
        if text.startswith(("{", "[")):
            try:
                _json.loads(text)
                lang = "json"
            except Exception:  # il-ex-1-exempt: not valid JSON — lang stays None, no swap; intentional_fire_and_forget
                pass
        if lang is None and text.startswith("---"):
            lang = "yaml"

        if lang is None:
            return None

        from rich.text import Text as _Text
        notice = _Text()
        notice.append_text(build_rule(f"↻ rendered as {lang}", colors=colors))
        notice.append("\n")
        try:
            syntax = Syntax(text, lang, line_numbers=False, theme=theme, background_color="default")
        except Exception:  # il-ex-1-exempt: rich.Syntax init failed — fall back to plain text
            _log.debug("body_renderers.streaming:142: swallowed", exc_info=True)
            syntax = _Text(text)

        from rich.console import Group
        return Group(notice, syntax)

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        tail = all_plain[-max_lines:] if all_plain else []
        return Text("\n".join(tail), style="dim")


# ---------------------------------------------------------------------------
# StreamingCodeRenderer — execute_code
# ---------------------------------------------------------------------------


class StreamingCodeRenderer(BodyRenderer):
    """execute_code: per-line Pygments during streaming, rich.Syntax on finalize.  # il-glyph-exempt: pre-DSR literal

    Extends the base interface with three specialised methods (§5.3.1):
        render_code_line   — python line → Pygments ANSI → Text (GEN_STREAMING)
        render_output_line — stdout line → Text.from_ansi (EXEC_STREAMING)
        finalize_code      — full-body rich.Syntax for CodeSection at TOOL_START
    """

    kind = ResultKind.CODE
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    # FH-4: streaming live tail is the recognition signal; bias differs from Phase-C
    # CodeRenderer ("head"). Latent today (_apply_clamp not reached during streaming)
    # but defensive against future clamp paths.
    truncation_bias = "tail"
    kind_icon = "<>"

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_category import ToolCategory
        return getattr(payload, "category", None) == ToolCategory.CODE

    def build(self) -> "ConsoleRenderable":
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        """Generic StreamingBodyRenderer contract: delegate stdout to render_output_line."""
        return self.render_output_line(raw, plain)

    def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
        return None  # stdout is ANSI; no canonical replacement

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        tail = all_plain[-max_lines:] if all_plain else []
        return Text("\n".join(tail), style="dim")

    # ------------------------------------------------------------------
    # Specialised execute_code methods
    # ------------------------------------------------------------------

    def render_code_line(
        self, raw: str, plain: str, theme: str = "ansi_dark"
    ) -> "ConsoleRenderable":
        """Python source line → per-line Pygments highlighted Text."""  # il-glyph-exempt: pre-DSR literal
        return Text.from_ansi(self._highlight_python(plain, theme))

    def render_output_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        """Stdout line → ANSI passthrough Text."""  # il-glyph-exempt: pre-DSR literal
        return Text.from_ansi(raw)

    def finalize_code(
        self,
        code: str,
        theme: str = "ansi_dark",
        bg: str | None = None,
    ) -> "ConsoleRenderable | None":
        """Full-body rich.Syntax for CodeSection at TOOL_START.

        Returns None when code is empty or single-line (no separate body to
        render — line 0 lives in the header).
        """
        lines = code.splitlines() if code else []
        if len(lines) <= 1:
            return None
        body_code = "\n".join(lines[1:])
        with measure("renderer.finalize_code", budget_ms=20.0):
            try:
                from rich.syntax import Syntax
                return Syntax(
                    body_code,
                    lexer="python",
                    theme=theme,
                    line_numbers=False,
                    background_color=bg if bg and bg != "default" else None,
                )
            except Exception:  # il-ex-1-exempt: rich.Syntax init failed — return plain text fallback
                _log.debug("body_renderers.streaming:235: swallowed", exc_info=True)
                return Text(body_code)

    def highlight_line(self, line: str, theme: str = "ansi_dark") -> str:
        """Return Pygments-highlighted ANSI string for a Python line."""
        return self._highlight_python(line, theme)

    def _highlight_python(self, line: str, theme: str) -> str:
        with measure("renderer.highlight_line", budget_ms=2.0, silent=True):
            try:
                from pygments import highlight as _hl
                from pygments.lexers import PythonLexer
                from pygments.formatters import TerminalTrueColorFormatter
                return _hl(line, PythonLexer(), TerminalTrueColorFormatter(style=theme)).rstrip("\n")
            except Exception:  # il-ex-1-exempt: noqa: bare-except
                _log.debug("body_renderers.streaming:249: swallowed", exc_info=True)
                return line


# ---------------------------------------------------------------------------
# FileRenderer — read_file / write_file / patch / diff
# ---------------------------------------------------------------------------

import re as _re

_LANG_MAP: dict[str, str] = {
    "py": "python", "js": "javascript", "ts": "typescript",
    "tsx": "tsx", "jsx": "jsx", "rs": "rust", "go": "go",
    "java": "java", "c": "c", "cpp": "cpp", "cs": "csharp",
    "rb": "ruby", "sh": "bash", "bash": "bash", "zsh": "bash",
    "yml": "yaml", "yaml": "yaml", "json": "json", "toml": "toml",
    "md": "markdown", "html": "html", "css": "css", "sql": "sql",
    "xml": "xml", "txt": "text",
}


def _lang_for_path(path: str) -> str:
    suffix = Path(path).suffix.lstrip(".").lower()
    return _LANG_MAP.get(suffix, "text")


class FileRenderer(BodyRenderer):
    """read_file / write_file / patch / diff rendering.  # il-glyph-exempt: pre-DSR literal

    render_stream_line — per-line Syntax (write_file streaming path)
    finalize           — full-body Syntax (write_file completion re-highlight)
    render_diff_line   — styled Text for diff ---/+++ and "old → new" headers
    preview            — last N lines, dim
    """

    kind = ResultKind.DIFF
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    truncation_bias = "tail"
    kind_icon = "📄"
    # APV-OP-3: FileRenderer has proposed content (view.args) to preview.
    previewable = True

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_category import ToolCategory
        return getattr(payload, "category", None) == ToolCategory.FILE

    def build(self) -> "ConsoleRenderable":
        # APV-E-3: when Write tool approval is pending, render a placeholder
        # so proposed file content is not displayed as if it had been written.
        view = getattr(self, "_view_state", None)
        if view is not None and getattr(view, "awaiting_user_input", False):
            return Text("⏸ Awaiting approval — respond in the overlay above", style="dim")
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(
        self, raw: str, plain: str, lang: str = "text"
    ) -> "ConsoleRenderable":
        """Per-line Syntax highlight for write_file streaming."""
        try:
            from rich.syntax import Syntax
            return Syntax(
                plain,
                lang,
                theme="ansi_dark",
                background_color="default",
                line_numbers=False,
            )
        except Exception:
            _log.debug("syntax render failed for lang=%s line=%r", lang, plain[:80],
                       exc_info=True)
            return Text(plain, style="dim")

    def finalize(
        self,
        all_plain: list[str],
        lang: str = "text",
        **kwargs: object,
    ) -> "ConsoleRenderable | None":
        """Full-body Syntax re-render for write_file at completion.

        R-X1: skip swap when ANSI escapes present or config disables swap.
        Emits a leading rule notice when swap occurs.
        """
        if not all_plain:
            return None

        text = "\n".join(all_plain)

        # R-X1: skip swap if content already has ANSI escape sequences
        if "\x1b[" in text:
            return None

        app = kwargs.get("app")

        # R-X1: config gate
        if app is not None:
            try:
                swap = app.config.get("tui", {}).get("render", {}).get("swap_on_complete", True)
                if not swap:
                    return None
            except Exception:  # il-ex-1-exempt: config unavailable — proceed with swap (default=True behaviour); intentional_fire_and_forget
                pass

        from hermes_cli.tui.body_renderers import SkinColors, build_rule
        colors = SkinColors.from_app(app)
        theme = colors.syntax_theme

        notice = Text()
        notice.append_text(build_rule(f"↻ rendered as {lang}", colors=colors))
        notice.append("\n")

        try:
            from rich.syntax import Syntax
            syntax = Syntax(text, lang, theme=theme, background_color="default", line_numbers=False)
        except Exception:  # il-ex-1-exempt: rich.Syntax init failed — fall back to plain text
            _log.debug("rich.Syntax init failed — falling back to plain text", exc_info=True)
            syntax = Text(text)

        from rich.console import Group
        return Group(notice, syntax)

    @classmethod
    def render_diff_line_static(cls, plain: str) -> "ConsoleRenderable | None":
        """M-TB2-10: Stateless diff-line render for Phase-C ToolBlock.
        
        Delegates to the instance method without instantiation.
        """
        from hermes_cli.tui.body_renderers import SkinColors
        colors = SkinColors._fallback()
        
        stripped = plain.strip()

        # ---/+++ format: regex already strips a/ / b/ prefix
        from rich.text import Text
        m = _DIFF_HEADER_RE.match(stripped)
        if m:
            prefix, path_str = m.group(1), m.group(2).strip()
            path_parts = path_str.rsplit("/", 1)
            if len(path_parts) == 2 and path_parts[0]:
                dir_part, fname = path_parts[0] + "/", path_parts[1]
            else:
                dir_part, fname = "", path_str
            t = Text(prefix, style="dim")
            if dir_part:
                t.append(dir_part, style="dim underline")
            t.append(fname, style="bold underline")
            return t

        # "old_path → new_path" rendered file header
        m2 = _DIFF_ARROW_RE.match(stripped)
        if m2:
            new_path = m2.group(2).strip()
            if new_path.startswith("b/"):
                new_path = new_path[2:]
            parts = new_path.rsplit("/", 1)
            if len(parts) == 2 and parts[0]:
                dir_part, fname = parts[0] + "/", parts[1]
            else:
                dir_part, fname = "", new_path
            from rich.text import Text
            prefix_str = m2.group(1) + " → " + (dir_part if dir_part else "")  # il-glyph-exempt: pre-DSR literal
            t = Text(prefix_str, style="dim")
            t.append(fname, style="bold underline")
            return t

        # Hunk header: @@ ... @@ — dim passthrough
        if plain.startswith("@@"):
            from rich.text import Text
            return Text(plain, style="dim")

        # diff content lines — route through canonical helper (H-GUT-2)
        return _render_streaming_diff_line(plain, colors)

    def render_diff_line(self, plain: str, **kwargs: object) -> "ConsoleRenderable | None":
        """Return styled Rich Text for diff lines with skin-colored gutter.  # il-glyph-exempt: pre-DSR literal

        R-X3: extend beyond header-only styling to full +/-/context gutter with
        skin-derived colors and background tints. No word-diff during streaming.

        Handles two formats:
        - Raw: '--- a/src/foo.py' / '+++ b/src/foo.py'
        - Rendered: 'a/src/foo.py → b/src/foo.py'
        - Diff lines: '+added', '-removed', ' context'
        - Hunk headers: '@@ ... @@'
        """
        from hermes_cli.tui.body_renderers import SkinColors
        app = kwargs.get("app")
        colors = SkinColors.from_app(app) if app else SkinColors._fallback()

        stripped = plain.strip()

        # ---/+++ format: regex already strips a/ / b/ prefix
        m = _DIFF_HEADER_RE.match(stripped)
        if m:
            prefix, path_str = m.group(1), m.group(2).strip()
            path_parts = path_str.rsplit("/", 1)
            if len(path_parts) == 2 and path_parts[0]:
                dir_part, fname = path_parts[0] + "/", path_parts[1]
            else:
                dir_part, fname = "", path_str
            t = Text(prefix, style="dim")
            if dir_part:
                t.append(dir_part, style="dim underline")
            t.append(fname, style="bold underline")
            return t

        # "old_path → new_path" rendered file header
        m2 = _DIFF_ARROW_RE.match(stripped)
        if m2:
            new_path = m2.group(2).strip()
            if new_path.startswith("b/"):
                new_path = new_path[2:]
            parts = new_path.rsplit("/", 1)
            if len(parts) == 2 and parts[0]:
                dir_part, fname = parts[0] + "/", parts[1]
            else:
                dir_part, fname = "", new_path
            prefix_str = m2.group(1) + " → " + (dir_part if dir_part else "")  # il-glyph-exempt: pre-DSR literal
            t = Text(prefix_str, style="dim")
            t.append(fname, style="bold underline")
            return t

        # Hunk header: @@ ... @@ — dim passthrough
        if plain.startswith("@@"):
            return Text(plain, style="dim")

        # R-X3: diff content lines — route through canonical helper (H-GUT-2)
        return _render_streaming_diff_line(plain, colors)

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        tail = all_plain[-max_lines:] if all_plain else []
        return Text("\n".join(tail), style="dim")


# ---------------------------------------------------------------------------
# StreamingSearchRenderer — web_search / grep / glob
# ---------------------------------------------------------------------------


def _finalize_web(renderer, all_plain, kwargs):
    """Interpret only input explicitly identified as complete by its caller."""
    from hermes_cli.tui.web_result_model import interpret_web_result, literal_web_text
    from hermes_cli.tui.body_renderers.web_search import WebSearchRenderer
    from hermes_cli.tui.body_renderers.web_extract import WebExtractRenderer

    raw = kwargs.get("completed_output_raw")
    if raw is None and kwargs.get("input_complete"):
        raw = renderer.payload.output_raw if renderer.payload and renderer.payload.output_raw else "\n".join(all_plain)
    if raw is None:
        return Text(literal_web_text("\n".join(all_plain)))
    name = renderer.payload.tool_name
    if interpret_web_result(name, raw) is None:
        return Text(literal_web_text(raw))
    import dataclasses
    payload = dataclasses.replace(renderer.payload, output_raw=raw)
    cls = WebSearchRenderer if name == "web_search" else WebExtractRenderer
    return cls(payload, renderer.cls_result, app=renderer._app,
               decision=renderer._decision, view_state=renderer._view_state).build()


# STR4-7: Linux-only path contract. Windows drive-letter paths
# (`C:\proj\foo.py:42:content`) fail the `\d+` anchor and are silently
# skipped; cross-platform support deferred until an MCP relay reports it.
_RG_LINE_RE = _re.compile(r"^([^:]+):(\d+):")


class StreamingSearchRenderer(BodyRenderer):
    """Search results: plain stream with path headers, structured finalize, sidecar path extraction.

    R-X2: emits grammar path headers when the file path changes between lines,
    matching the layout of the post-hoc SearchRenderer (minus hit-count and virtual-scroll).
    """

    kind = ResultKind.SEARCH
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    truncation_bias = "priority"
    kind_icon = "🔍"

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_payload import ResultKind
        from hermes_cli.tui.tool_category import ToolCategory
        if getattr(cls_result, "kind", None) == ResultKind.JSON:
            return False
        return getattr(payload, "category", None) == ToolCategory.SEARCH

    def __init__(
        self,
        payload: "ToolPayload | None" = None,
        cls_result: "ClassificationResult | None" = None,
        *,
        app=None,
        decision: "LayoutDecision | None" = None,
        view_state: "ToolCallViewState | None" = None,
    ) -> None:
        super().__init__(payload, cls_result, app=app, decision=decision, view_state=view_state)
        self._last_emitted_path: str | None = None

    def build(self) -> "ConsoleRenderable":
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            return Text(literal_web_text(self.payload.output_raw or ""))
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            return Text(literal_web_text(raw))
        from hermes_cli.tui.body_renderers import build_path_header
        lines: list = []

        # R-X2: detect path from rg-style "file:line:content" format
        m = _RG_LINE_RE.match(plain)
        if m:
            path = m.group(1)
            if path != self._last_emitted_path:
                header = build_path_header(path, right_meta="", colors=None)
                lines.append(header)
                self._last_emitted_path = path

        raw_t = Text.from_ansi(raw)
        _app_size = getattr(getattr(self, "_app", None), "size", None)
        if _app_size is not None:
            _w = _app_size.width
            # STR3-9: cell-aware threshold. Truncate only when the line would scroll past
            # two visual rows of wrap; below that the renderer's wrap handles it.
            from rich.cells import cell_len  # noqa: PLC0415
            if cell_len(raw_t.plain) > 2 * _w:
                raw_t = raw_t.copy()
                raw_t.truncate(_w, overflow="ellipsis")
        lines.append(raw_t)
        if len(lines) == 1:
            return lines[0]
        from rich.console import Group
        return Group(*lines)

    def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
        self._last_emitted_path = None
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            return _finalize_web(self, all_plain, kwargs)
        if not all_plain:
            return None
        result = Text()
        for line in all_plain:
            result.append(line + "\n")
        return result

    def extract_sidecar(self, tool_call: object, all_plain: list[str]) -> None:
        """Populate tool_call.result_paths for grep/glob results."""
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            return
        try:
            paths: list[str] = []
            for line in all_plain:
                # grep format: "file:line:content"
                if ":" in line:
                    candidate = line.split(":")[0].strip()
                    # STR4-7: skip single-letter candidates (Windows drive-letter prefix
                    # mis-parse); the Linux contract requires multi-char paths.
                    if candidate and "/" in candidate and len(candidate) > 1:
                        paths.append(candidate)
                # glob: each line is a path
                elif line.strip().startswith("/") or line.strip().startswith("./"):
                    paths.append(line.strip())
            if paths and hasattr(tool_call, "result_paths"):
                tool_call.result_paths[:] = list(dict.fromkeys(paths))
        except Exception:
            # STR4-16: log shape mismatch (e.g. result_paths is a tuple) so the
            # silent Enter-to-open failure mode is diagnosable.
            _log.debug("extract_sidecar: path extraction failed", exc_info=True)
            # il-ex-1-route: best-effort sidecar; failure is non-fatal

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            return Text(literal_web_text("\n".join(all_plain[:max_lines])))
        preview_lines = all_plain[:max_lines] if all_plain else []
        return Text("\n".join(preview_lines), style="dim")


# ---------------------------------------------------------------------------
# WebRenderer — web_extract / fetch / http
# ---------------------------------------------------------------------------


class WebRenderer(BodyRenderer):
    """Web content: ANSI passthrough; JSON finalize when content looks like JSON."""

    kind = ResultKind.TEXT
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    truncation_bias = "tail"
    kind_icon = "🌐"

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_category import ToolCategory
        return getattr(payload, "category", None) == ToolCategory.WEB

    def build(self) -> "ConsoleRenderable":
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            return Text(literal_web_text(self.payload.output_raw or ""))
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            return Text(literal_web_text(raw))
        return Text.from_ansi(raw)

    def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            return _finalize_web(self, all_plain, kwargs)
        if not all_plain:
            return None
        joined = "\n".join(all_plain).strip()
        # Attempt JSON pretty-print
        if joined.startswith("{") or joined.startswith("["):
            try:
                import json
                parsed = json.loads(joined)
                pretty = json.dumps(parsed, indent=2)
                from rich.syntax import Syntax
                return Syntax(pretty, "json", theme="ansi_dark", background_color="default")
            except Exception:  # il-ex-1-exempt: noqa: bare-except; intentional_fire_and_forget
                pass
        return None  # leave as-streamed

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        if self.payload and self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            return Text(literal_web_text("\n".join(all_plain[:max_lines])))
        preview_lines = [l for l in all_plain if l.strip()][:max_lines]
        return Text("\n".join(preview_lines), style="dim")


# ---------------------------------------------------------------------------
# AgentRenderer — think / plan / delegate
# ---------------------------------------------------------------------------


class AgentRenderer(BodyRenderer):
    """Agent reasoning output: ANSI passthrough, no finalize."""

    kind = ResultKind.TEXT
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    truncation_bias = "tail"
    kind_icon = "🤖"

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_category import ToolCategory
        return getattr(payload, "category", None) == ToolCategory.AGENT

    def build(self) -> "ConsoleRenderable":
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        return Text.from_ansi(raw)

    # finalize: None (inherited default from BodyRenderer)

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        if not all_plain:
            return Text("")
        first = all_plain[0]
        return Text(first, style="italic dim")


# ---------------------------------------------------------------------------
# TextRenderer — UNKNOWN / fallback
# ---------------------------------------------------------------------------


class TextRenderer(BodyRenderer):
    """Generic fallback: ANSI passthrough, no finalize, no diff intercept."""

    kind = ResultKind.TEXT
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    truncation_bias = "tail"
    kind_icon = "¶"

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_category import ToolCategory
        return getattr(payload, "category", None) == ToolCategory.UNKNOWN

    def build(self) -> "ConsoleRenderable":
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        return Text.from_ansi(raw)

    # finalize: None (inherited default from BodyRenderer)

    def preview(self, all_plain: list[str], max_lines: int) -> "ConsoleRenderable":
        tail = all_plain[-max_lines:] if all_plain else []
        return Text("\n".join(tail), style="dim")


class MCPBodyRenderer(BodyRenderer):
    """MCP tool body — ANSI passthrough while streaming; finalize extracts text content."""

    kind = ResultKind.TEXT
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES
    truncation_bias = "tail"
    kind_icon = "⬜"

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        from hermes_cli.tui.tool_category import ToolCategory
        return getattr(payload, "category", None) == ToolCategory.MCP

    def build(self) -> "ConsoleRenderable":
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        return Text.from_ansi(raw)

    def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
        import json
        from hermes_cli.tui.body_renderers.fallback import select_body_renderable

        if not all_plain:
            return None

        joined = "\n".join(all_plain)
        if not joined.strip():
            return None

        # ILTBF-2 opt-out: payloads tagged with `il-tbf2-exempt ` skip the seam
        # so callers can suppress JSON pretty-printing per-output.
        _raw = (getattr(self.payload, "output_raw", None) or "") if self.payload else ""
        if "il-tbf2-exempt" in _raw:
            return None

        # STR-17: read opt-out from static ToolSpec, not from payload content.
        from hermes_cli.tui.tool_category import spec_for
        _spec = spec_for(self.payload.tool_name) if self.payload else None
        if _spec is not None and _spec.disable_finalize_json:
            return None

        # Existing envelope-extract path (unchanged).
        try:
            obj = json.loads(joined)
            # STR4-4: accept both `{"content": [...]}` (dict envelope) and bare list-form
            # `[{"type":"text","text":"..."}]` (documented MCP variant).
            if isinstance(obj, list):
                items = obj
            elif isinstance(obj, dict):
                items = obj.get("content", [])
            else:
                items = []
            texts = [
                i["text"] for i in items
                if isinstance(i, dict) and i.get("type") == "text" and "text" in i
            ]
            if texts:
                return Text("\n\n".join(texts))
        except (json.JSONDecodeError, TypeError, KeyError):  # il-ex-1-exempt: noqa: bare-except
            pass

        # JEU-1: route remaining JSON-shaped payloads through the fallback seam.
        # all_plain is ANSI-stripped (_streaming.py:299); no ANSI guard needed.
        fallback_text = Text(joined)
        selected = select_body_renderable(joined, self.colors, fallback_text)
        if selected is fallback_text:
            return None  # plain text — let streaming-tier output stand
        return selected


class PlainBodyRenderer(BodyRenderer):
    """Streaming-tier catch-all fallback — passes lines through unstyled.

    can_render always returns False; reachable only via the force-return
    in pick_renderer's streaming branch after the REGISTRY walk exhausts.
    """

    kind = ResultKind.TEXT
    supports_streaming = True
    accepted_phases = _STREAMING_PHASES

    @classmethod
    def can_render(cls, cls_result: object, payload: object) -> bool:
        return False

    def build(self) -> "ConsoleRenderable":
        text = (self.payload.output_raw or "").strip() if self.payload else ""
        return Text(text, style="dim")

    def render_stream_line(self, raw: str, plain: str) -> "ConsoleRenderable":
        return Text.from_ansi(raw)
