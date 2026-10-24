"""Preserve banner height while avoiding layout work for fixed-size frames."""
from unittest.mock import patch

import pytest
from rich.text import Text
from textual.app import App, ComposeResult
from textual.content import Content

from hermes_cli.tui.widgets.startup_banner import StartupBannerWidget


class BannerHost(App):
    def get_css_variables(self) -> dict[str, str]:
        return {**super().get_css_variables(), "app-bg": "#1e1e1e"}

    def compose(self) -> ComposeResult:
        yield StartupBannerWidget()


@pytest.mark.asyncio
async def test_equal_size_frames_repaint_but_final_text_relayouts_for_scroll():
    """Fixed-size animation avoids layout; the taller final banner stays visible."""
    app = BannerHost()
    async with app.run_test() as pilot:
        widget = app.query_one(StartupBannerWidget)
        widget.set_frame(Content("one\ntwo"))
        await pilot.pause()
        # The hidden widget has no width until its first visible layout.
        widget.set_frame(Content("one\ntwo"))
        await pilot.pause()
        with patch.object(widget, "update", wraps=widget.update) as update:
            widget.set_frame(Content("new\nrow"))
            assert update.call_args.kwargs["layout"] is False
            await pilot.pause()
            assert widget.content_size.height == 2
            widget.set_frame(Text("\n".join(["final"] * 10)))
            assert update.call_args.kwargs["layout"] is True
            await pilot.pause()
            assert widget.content_size.height == 10


@pytest.mark.asyncio
async def test_visual_height_resize_and_static_preload_invalidate_layout():
    """Changed frame geometry and preloaded content must refresh auto height."""
    app = BannerHost()
    async with app.run_test() as pilot:
        widget = app.query_one(StartupBannerWidget)
        widget.set_frame(Content("first"))
        await pilot.pause()
        with patch.object(widget, "update", wraps=widget.update) as update:
            widget.set_frame(Content("two\nrows"))
            assert update.call_args.kwargs["layout"] is True
            await pilot.pause()
            assert widget.content_size.height == 2
            await pilot.resize_terminal(100, 30)
            widget.set_frame(Content("two\nrows"))
            assert update.call_args.kwargs["layout"] is True
            await pilot.pause()
            widget.write_static_content(Text("preloaded"))
            widget.set_frame(Content("two\nrows"))
            assert update.call_args.kwargs["layout"] is True
            await pilot.pause()
            assert widget.content_size.height == 2
