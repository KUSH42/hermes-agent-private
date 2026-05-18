"""BinaryRenderer — one-line chip for non-printable binary payloads.

Concept §"Canonical block mocks — Binary": single chip line
`<N bytes> · <mime?> · <sha8>`. No hex dump.
"""
from __future__ import annotations

import hashlib
import logging
from typing import ClassVar, TYPE_CHECKING

_log = logging.getLogger(__name__)

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.tool_payload import ResultKind

if TYPE_CHECKING:
    from rich.console import ConsoleRenderable
    from hermes_cli.tui.tool_payload import ClassificationResult, ToolPayload
    from hermes_cli.tui.body_renderers._grammar import SkinColors


def _is_binary(raw: str) -> bool:
    """Return True if raw contains non-printable bytes (excluding common whitespace
    and ANSI escape sequences)."""
    from hermes_cli.tui.ansi import strip_ansi
    stripped = strip_ansi(raw)
    return any(
        ord(c) < 32 and c not in ("\t", "\n", "\r")
        for c in stripped
    )


class BinaryRenderer(BodyRenderer):
    """Renders non-printable binary payload as a single summary chip."""

    kind: ClassVar[ResultKind] = ResultKind.BINARY
    kind_icon: ClassVar[str] = "⬛"

    @classmethod
    def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
        return cls_result.kind == ResultKind.BINARY or _is_binary(payload.output_raw)

    def render(
        self,
        payload: "ToolPayload",
        cls_result: "ClassificationResult",
        colors: "SkinColors",
        *,
        max_rows: int = 40,
        **_: object,
    ) -> "ConsoleRenderable":
        from rich.text import Text
        raw = payload.output_raw
        n_bytes = len(raw.encode("utf-8", errors="replace"))
        sha8 = hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:8]
        chip = f"{n_bytes} bytes · {sha8}"
        t = Text(chip, style="dim")
        return t
