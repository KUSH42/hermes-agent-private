"""TH-2: Turn-scoped hallucination warning banner."""
from __future__ import annotations

from textual.widgets import Static


class TurnWarningBanner(Static):
    DEFAULT_CSS = """
    TurnWarningBanner {
        height: 1;
        color: $warning;
        background: $warning 10%;
        padding: 0 1;
    }
    """

    def __init__(
        self,
        *,
        count: int = 1,
        has_jump_binding: bool = False,
        title: "str | None" = None,
        body: "str | None" = None,
    ) -> None:
        if title is not None or body is not None:
            # Explicit title/body override (e.g. guardrail banners)
            super().__init__(f"⚠ {title} — {body}")
        else:
            # VOC-6: grammar-correct form with count and optional jump binding hint
            tool_word = "tool" if count == 1 else "tools"
            msg = f"⚠ {count} {tool_word} produced no output · output may be invented"
            if has_jump_binding:
                msg += " · press w to focus"
            super().__init__(msg)
