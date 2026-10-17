"""Automatic media previews must survive rendering and removal races."""

from unittest.mock import MagicMock, patch

import pytest
from textual.app import App, ComposeResult

from hermes_cli.tui.media_player import InlineMediaCfg
from hermes_cli.tui.widgets.inline_media import InlineImage, InlineThumbnail
from hermes_cli.tui.widgets.media import InlineMediaWidget, SeekBar


class MediaApp(App):
    def compose(self) -> ComposeResult:
        yield InlineMediaWidget(url="https://youtu.be/synthetic01", kind="youtube")


@pytest.mark.asyncio
async def test_youtube_preview_keeps_controls_when_thumbnail_arrives(tmp_path):
    """An agent link must mount its optional thumbnail without losing controls."""
    thumb = tmp_path / "preview.png"
    thumb.write_bytes(b"")
    with patch.object(InlineMediaWidget, "_prepare"), patch(
        "hermes_cli.tui.media_player._inline_media_config",
        return_value=InlineMediaCfg(enabled=True),
    ):
        async with MediaApp().run_test() as pilot:
            widget = pilot.app.query_one(InlineMediaWidget)
            widget._on_ready(MagicMock(), str(thumb))
            await pilot.pause()
            assert widget.state == "idle"
            assert widget.query_one(SeekBar)
            assert widget.query_one(InlineThumbnail)._path == str(thumb)


@pytest.mark.asyncio
async def test_media_mount_after_children_retire_does_not_crash_shutdown():
    """A queued mount callback must tolerate children removed during teardown."""
    with patch.object(InlineMediaWidget, "_prepare") as prepare:
        async with MediaApp().run_test() as pilot:
            widget = pilot.app.query_one(InlineMediaWidget)
            await widget.remove_children()
            prepare.reset_mock()
            widget.on_mount()
            prepare.assert_not_called()


@pytest.mark.asyncio
async def test_image_fallbacks_render_in_monochrome_without_crashing():
    """Missing and pending images must remain paintable without color support."""
    class ImageApp(App):
        def compose(self) -> ComposeResult:
            yield InlineImage()
            yield InlineThumbnail("/synthetic/missing.png", 0)

    with patch.object(InlineThumbnail, "_load_strips"):
        async with ImageApp().run_test() as pilot:
            await pilot.pause()
            for widget in pilot.app.query(InlineImage):
                for render in (
                    widget._render_placeholder_line,
                    widget._render_halfblock_line,
                    widget._render_tgp_line,
                ):
                    assert all(segment.style is not None for segment in render(0))
                    assert all(segment.style is not None for segment in render(99))
