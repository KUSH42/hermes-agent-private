"""StartupBannerWidget — lightweight inline startup banner host inside OutputPanel."""
from __future__ import annotations

from typing import Any

from rich.text import Text
from textual.binding import Binding
from textual.widgets import Static
from textual.visual import Visual, VisualType

from ._events import STARTUP_BANNER_READY, STARTUP_TTE_SKIP  # noqa: F401 — re-exported by __init__


class StartupBannerWidget(Static):
    """Lightweight inline startup banner host inside OutputPanel.

    Used for startup TTE frames so animation doesn't go through
    ``CopyableRichLog.clear()+write()`` on every frame.
    """

    # TTE frames use fully-explicit ANSI colors; link scanning on every render
    # clones every Segment in every Strip (O(lines × spans)) at 60fps, driving
    # Python Gen-2 GC at ~1Hz.  There are no interactive links in animation frames.
    auto_links = False

    DEFAULT_CSS = """
    StartupBannerWidget {
        height: auto;
        width: 100%;
        overflow-x: hidden;
        margin: 1 0 0 0;
        text-wrap: nowrap;
        background: $app-bg;
        display: none;
    }
    """

    BINDINGS = [
        Binding("escape", "skip_tte", "Skip", show=False),
        Binding("s", "skip_tte", "Skip", show=False),
        Binding("question_mark", "open_skill_picker", "Skill index", show=False),
    ]

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(Text(""), **kwargs)
        self._frame_count: int = 0
        self._frame_geometry: tuple[int, int] | None = None

    # il-super-chain-1-exempt: Static base has no lifecycle ops; event set done here
    def on_mount(self) -> None:
        STARTUP_BANNER_READY.set()

    # il-super-chain-1-exempt: Static base has no lifecycle ops; event clear done here
    def on_unmount(self) -> None:
        # Clear so a hot-reload or second App instance waits correctly.
        STARTUP_BANNER_READY.clear()
        STARTUP_TTE_SKIP.clear()

    def action_skip_tte(self) -> None:
        STARTUP_TTE_SKIP.set()
        self.refresh()

    def action_open_skill_picker(self) -> None:
        self.app._open_skill_picker(trigger_source="banner")

    def set_frame(self, rich_text: VisualType) -> None:
        # Equal-size visuals need only repaint. Size changes and Rich text must
        # relayout so the taller final banner retains its scroll range.
        width = self.content_size.width
        geometry = (
            (width, rich_text.get_height(self.styles, width))
            if width > 0 and isinstance(rich_text, Visual)
            else None
        )
        layout = geometry is None or geometry != self._frame_geometry
        self._frame_geometry = geometry
        self._frame_count += 1
        if not self.display:
            self.display = True
        self.update(rich_text, layout=layout)

    def write_static_content(self, rich_text: Text) -> None:
        """Write the post-TTE static banner content without making the widget visible.

        Called by skin _refresh_branding during startup so the final static frame
        is pre-loaded before TTE starts.  The widget stays display:none until the
        first TTE frame arrives via set_frame(), preventing a flash of static art
        before the animation begins.  After TTE, when the widget is already visible,
        callers should use set_frame() directly instead.
        """
        self._frame_geometry = None
        self.update(rich_text, layout=True)
