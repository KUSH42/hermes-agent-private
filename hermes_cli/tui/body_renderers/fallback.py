"""FallbackRenderer — plain text fallback for unclassified output.

# TODO(TFB-2): dedup short scalar args↔output overlap
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, ClassVar

from hermes_cli.tui.body_renderers.base import BodyRenderer

if TYPE_CHECKING:
    from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult, ToolPayload

_ANSI_SEQ_RE = re.compile(r"\x1b\[")


def _contains_ansi(s: str) -> bool:
    return bool(_ANSI_SEQ_RE.search(s))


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
        result = Text()
        for line in raw.splitlines():
            result.append_text(Text.from_ansi(line))
            result.append("\n")

        return result

    def _maybe_json_pretty(self, raw: str):
        """Returns a Syntax renderable if raw parses to a JSON dict/list; else None.

        Mirrors JsonRenderer.build()'s renderable choice to keep visual parity.
        """
        from rich.syntax import Syntax
        import json
        from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
        try:
            obj = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return None
        if not isinstance(obj, (dict, list)):
            return None
        obj = filter_result_dict(obj)
        pretty = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
        lines = pretty.splitlines()
        MAX = 200  # hardcoded; no config hook in fallback — JsonRenderer is the configurable path
        if len(lines) > MAX:
            pretty = "\n".join(lines[:MAX]) + f"\n  … {len(lines) - MAX} more lines"
        return Syntax(
            pretty, "json",
            theme=self.colors.syntax_theme,
            background_color="default",
            word_wrap=True,
        )

    def _select_body_renderable(self):
        """Factor out renderable selection so it can be tested without mounting widgets.

        Order: empty-check → ANSI passthrough → JSON pretty-print → plain text.
        """
        from rich.text import Text

        raw = self.payload.output_raw or ""
        if not raw.strip():
            return Text("(no output)", style=self.colors.muted)
        if not _contains_ansi(raw):
            pretty = self._maybe_json_pretty(raw)
            if pretty is not None:
                return pretty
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
        header = (
            build_rule("unclassified · plain text", colors=self.colors)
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
