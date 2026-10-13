"""FallbackRenderer — plain text fallback for unclassified output.

tracked: TFB-2 — dedup short scalar args↔output overlap
"""
from __future__ import annotations

from hermes_cli.tui.web_result_model import WEB_TOOL_NAMES

import logging
import re
from typing import TYPE_CHECKING, ClassVar

_log = logging.getLogger(__name__)

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.tool_blocks._shared import format_truncation as _format_truncation

if TYPE_CHECKING:
    from rich.console import ConsoleRenderable
    from rich.syntax import Syntax
    from rich.text import Text
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload
    from hermes_cli.tui.body_renderers._grammar import SkinColors

_ANSI_SEQ_RE = re.compile(r"\x1b\[")


def _contains_ansi(s: str) -> bool:
    return bool(_ANSI_SEQ_RE.search(s))


def _maybe_json_pretty(raw: str, colors: "SkinColors") -> "Syntax | Text | None":
    from rich.syntax import Syntax
    from rich.text import Text
    import json
    from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: non-JSON input is expected; None signals "not parseable"
        return None
    # STR3-10: a top-level JSON-encoded string is a common MCP escape-hatch — unwrap
    # rather than displaying literal `\n` to the user.
    if isinstance(obj, str):
        # STR4-8: JSON-decoded string may contain real ANSI bytes (`\x1b[31m...`
        # in the encoded form). Use Text.from_ansi so escapes render as
        # style spans, not literal glyphs.
        return Text.from_ansi(obj)
    if not isinstance(obj, (dict, list)):
        return None
    obj = filter_result_dict(obj)
    pretty = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
    lines = pretty.splitlines()
    MAX = 200
    if len(lines) > MAX:
        # TBV-8: detect bracket depth at cut point and annotate structural state
        kept_lines = lines[:MAX]
        depth = 0
        stack: list[str] = []
        for line in kept_lines:
            for ch in line:
                if ch in ("{", "["):
                    stack.append(ch)
                    depth += 1
                elif ch in ("}", "]"):
                    if stack:
                        stack.pop()
                    depth = max(0, depth - 1)
        trunc_note = _format_truncation(MAX, len(lines), "lines")
        if stack:
            open_ch = stack[-1]
            bracket_type = "object" if open_ch == "{" else "array"
            comment = f"  # ... truncated mid-{bracket_type} ({trunc_note})"
        else:
            # VOC-2: canonical truncation chip, no ⚠ glyph
            comment = f"  # ... {trunc_note}"
        pretty = "\n".join(kept_lines) + f"\n{comment}"
    return Syntax(
        pretty, "json",
        theme=colors.syntax_theme,
        background_color="default",
        word_wrap=True,
    )


def select_body_renderable(
    raw: str,
    colors: "SkinColors",
    fallback_text: "Text",
) -> "ConsoleRenderable":
    """Shared seam used by FallbackRenderer and MCPBodyRenderer.  # il-glyph-exempt: pre-DSR literal

    Returns fallback_text *by identity* when the payload is plain text (not JSON).
    Callers use `result is fallback_text` to detect the plain-text case.
    Pre-guard empty/whitespace `raw` before calling — the empty-check branch returns a
    new Text("(no output)") which is not fallback_text by identity.

    Order: empty-check → JSON pretty-print (Syntax) → fallback_text (by identity).

    The _contains_ansi guard from FallbackRenderer._select_body_renderable is omitted:
    ANSI bytes fail json.loads, so _maybe_json_pretty returns None and falls through.
    """
    from rich.text import Text
    if not raw.strip():
        return Text("(no output)", style=colors.muted)
    pretty = _maybe_json_pretty(raw, colors)
    if pretty is not None:
        return pretty
    return fallback_text


class FallbackRenderer(BodyRenderer):
    kind: ClassVar  # set at module level below
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar = "tail"
    kind_icon: ClassVar[str] = "⬜"

    @classmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        return True  # terminator — always matches

    def _should_show_footer(self) -> bool:
        from hermes_cli.tui.tool_payload import ResultKind
        return (
            self.cls_result.confidence < 0.5
            or self.cls_result.kind == ResultKind.TEXT
        )

    def build(self):
        """Build CopyableRichLog-compatible output from raw text."""
        from rich.text import Text

        raw = self.payload.output_raw or ""
        if self.payload.tool_name in WEB_TOOL_NAMES:
            from hermes_cli.tui.web_result_model import literal_web_text
            return Text(literal_web_text(raw))
        result = Text()
        for line in raw.splitlines():
            result.append_text(Text.from_ansi(line))
            result.append("\n")

        return result

    def _maybe_json_pretty(self, raw: str):
        return _maybe_json_pretty(raw, self.colors)

    def _select_body_renderable(self):
        """Factor out renderable selection so it can be tested without mounting widgets.  # il-glyph-exempt: pre-DSR literal

        Order: empty-check → ANSI passthrough → JSON pretty-print → plain text.
        The ANSI guard preserves build() (Text.from_ansi) for ANSI payloads.
        """
        raw = self.payload.output_raw or ""
        if self.payload.tool_name in WEB_TOOL_NAMES:
            return self.build()
        if not raw.strip():
            from rich.text import Text
            return Text("(no output)", style=self.colors.muted)
        if not _contains_ansi(raw):
            return select_body_renderable(raw, self.colors, self.build())
        return self.build()

    def build_widget(self, density=None, clamp_rows=None):
        """Wrap the plain-text body in a BodyFrame with the unclassified rule
        on the header (concept §161 normalisation — rule moves out of body)."""
        from hermes_cli.tui.body_renderers._grammar import build_rule
        from hermes_cli.tui.body_renderers._frame import BodyFrame
        from hermes_cli.tui.widgets import CopyableRichLog

        raw = self.payload.output_raw or ""
        wrap_enabled = not _contains_ansi(raw)
        rl = CopyableRichLog(highlight=False, markup=True, wrap=wrap_enabled)
        _decision_suffix = ""
        if (self._decision is not None
                and self._decision.reason not in {"initial", "swap-pre-resolve", "bypass-default"}):
            _decision_suffix = f" [decision: {self._decision.reason}]"
        header = (
            build_rule(f"unclassified · plain text{_decision_suffix}", colors=self.colors)
            if self._should_show_footer() else None
        )
        renderable = self._select_body_renderable()
        rl.write(renderable)
        return BodyFrame(
            header=header,
            body=rl,
            footer=None,
            density=density,
        )


def _set_kind() -> None:
    from hermes_cli.tui.tool_payload import ResultKind
    FallbackRenderer.kind = ResultKind.TEXT


_set_kind()
