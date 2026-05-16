"""TH-2: Turn-scoped hallucination warning banner."""
from __future__ import annotations

from textual.reactive import reactive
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

    # TBV-7: reactive count so the banner updates when count changes
    count: reactive[int] = reactive(1)

    def __init__(
        self,
        *,
        count: int = 1,
        has_jump_binding: bool = False,
        title: "str | None" = None,
        body: "str | None" = None,
    ) -> None:
        self._has_jump_binding = has_jump_binding
        self._title_override = title
        self._body_override = body
        super().__init__("")
        self.count = count

    def _render_msg(self) -> str:
        if self._title_override is not None or self._body_override is not None:
            # Explicit title/body override (e.g. guardrail banners)
            return f"⚠ {self._title_override} — {self._body_override}"  # il-glyph-exempt: warning banner literal; intentional
        # VOC-6: grammar-correct form with count and optional jump binding hint
        tool_word = "tool" if self.count == 1 else "tools"
        msg = f"⚠ {self.count} {tool_word} produced no output · output may be invented"  # il-glyph-exempt: warning banner literal; intentional
        if self._has_jump_binding:
            msg += " · press w to focus"
        return msg

    def watch_count(self, _new: int) -> None:
        self.update(self._render_msg())

    # il-super-chain-1-exempt: Static base has no lifecycle ops; initial render done here
    def on_mount(self) -> None:
        self.update(self._render_msg())
