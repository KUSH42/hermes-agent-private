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
    DEFAULT_CONTENT = "⚠ tools returning no output - content below may be invented"

    def __init__(self) -> None:
        super().__init__(self.DEFAULT_CONTENT)
