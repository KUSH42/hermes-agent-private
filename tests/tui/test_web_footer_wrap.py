"""Footer geometry must keep every artifact action reachable."""
from unittest.mock import patch

import pytest
from rich.cells import cell_len
from textual.app import App, ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Button, Static

from hermes_cli.tui.tool_panel import FooterPane
from hermes_cli.tui.tool_result_parse import Artifact, ResultSummaryV4, _ARTIFACT_DISPLAY_CAP


def web_fixture(mixed=False):
    """Synthetic fixtures shared by mounted and terminal acceptance."""
    artifacts = tuple(Artifact(
        f"https://example.test/{i}/" + "long-path/" * (12 if i == 0 else 3),
        f"https://example.test/target/{i}" if not mixed or i % 2 == 0 else f"/tmp/synthetic-{i}.txt",
        "url" if not mixed or i % 2 == 0 else "file",
    ) for i in range(10))
    return ResultSummaryV4(None, None, (), "", (), artifacts, False, artifacts_truncated=True)


class FooterApp(App):
    CSS = "VerticalScroll { height: 1fr; } #host { height: auto; }"

    def __init__(self, width=60, summary=None):
        super().__init__()
        self.pane_width = width
        self.summary = summary or web_fixture()

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="scroll"):
            with Vertical(id="host") as host:
                host.styles.width = self.pane_width
                yield FooterPane()
            yield Static("following transcript", id="following")

    def on_mount(self):
        footer = self.query_one(FooterPane)
        footer.update_summary_v4(self.summary)
        footer._refresh_visibility()


def buttons(app):
    return list(app.query_one(FooterPane)._artifact_row.query(Button))


def assert_geometry(app):
    row = app.query_one(FooterPane)._artifact_row
    for button in buttons(app):
        assert button.region.width > 0 and button.region.height > 0
        assert button.region.x >= row.content_region.x
        assert button.region.right <= row.content_region.right


@pytest.mark.asyncio
async def test_regression_wr_f1_footer_buttons_overflow_viewport():
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        assert_geometry(pilot.app)
    from unittest.mock import MagicMock
    from hermes_cli.tui.app import HermesApp
    from hermes_cli.tui.tool_panel import ToolPanel
    app = HermesApp(cli=MagicMock())
    async with app.run_test(size=(100, 35)) as pilot:
        app.agent_running = True
        for _ in range(5):
            await pilot.pause()
        app._svc_tools.open_gen_block('web_search')
        for _ in range(5):
            await pilot.pause()
        panel = app.query_one(ToolPanel)
        panel.set_result_summary(web_fixture())
        for _ in range(5):
            await pilot.pause()
        assert panel._footer_pane.display
        assert_geometry(app)

@pytest.mark.asyncio
async def test_footer_packs_artifacts_in_order_to_keep_actions_reachable():
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        assert_geometry(pilot.app)
        chips = buttons(pilot.app)
        assert [b._artifact_path for b in chips[:-1]] == [a.path_or_url for a in web_fixture().artifacts[:_ARTIFACT_DISPLAY_CAP]]
        assert len({b.region.y for b in chips}) > 1


@pytest.mark.asyncio
async def test_long_url_wraps_without_losing_the_action_label():
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        button = buttons(pilot.app)[0]
        assert button.region.height > 1
        assert button.label.plain.replace('\n', '') == button._source_label
        assert all(cell_len(line) <= button.region.width - 2 * button.styles.line_pad for line in button.label.plain.split('\n'))


@pytest.mark.asyncio
async def test_unicode_artifact_width_uses_cells_to_avoid_clipping():
    from dataclasses import replace
    summary = replace(web_fixture(), artifacts=(Artifact('界e\u0301👩\u200d💻' * 35, 'https://example.test/unicode', 'url'),), artifacts_truncated=False)
    async with FooterApp(summary=summary).run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        assert_geometry(pilot.app)
        button = buttons(pilot.app)[0]
        assert button.label.plain.replace('\n', '') == button._source_label
        for line in button.label.plain.split('\n'):
            assert cell_len(line) <= button.region.width - 2 * button.styles.line_pad
            assert not line.startswith('\u0301')
            assert not line.endswith('\u200d')


@pytest.mark.asyncio
async def test_footer_resize_preserves_focus_for_keyboard_navigation():
    async with FooterApp(width=100).run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        button = buttons(pilot.app)[0]
        target = button._artifact_path
        button.focus()
        for width in (60, 100):
            pilot.app.query_one('#host').styles.width = width
            await pilot.pause()
            assert pilot.app.focused is button
            assert button._artifact_path == target
            assert_geometry(pilot.app)


@pytest.mark.asyncio
async def test_wrapped_artifact_hover_retains_readable_content_rows():
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        button = buttons(pilot.app)[0]
        label = button.label.plain
        before = button.styles.background
        await pilot.hover(button)
        await pilot.pause()
        assert button.label.plain == label
        assert button.styles.border.top[0] == ''
        assert button.styles.background != before
        strips = button.render_lines(button.region.reset_offset)
        assert len(strips) == button.region.height
        assert all(strip.text.strip() for strip in strips)


@pytest.mark.asyncio
async def test_wrapped_url_activation_keeps_the_original_target():
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        button = buttons(pilot.app)[0]
        with patch('hermes_cli.tui.tool_panel._footer.safe_open_url') as opener:
            button.focus()
            await pilot.press('enter')
            await pilot.pause()
            assert opener.call_count == 1
            assert opener.call_args.args[1] == button._artifact_path
            await pilot.pause(0.4)
            await pilot.click(button)
            assert opener.call_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('width', [60, 100])
async def test_artifact_expansion_wraps_all_retained_sources(width):
    async with FooterApp(width=width).run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        assert len(buttons(pilot.app)) == _ARTIFACT_DISPLAY_CAP + 1
        await pilot.click('.--artifact-overflow')
        await pilot.pause()
        assert len(buttons(pilot.app)) == len(web_fixture().artifacts) + 1
        assert_geometry(pilot.app)
        collapse = pilot.app.query_one('.--artifact-collapse', Button)
        collapse.focus()
        await pilot.press('enter')
        await pilot.pause()
        assert len(buttons(pilot.app)) == _ARTIFACT_DISPLAY_CAP + 1
        assert_geometry(pilot.app)


@pytest.mark.asyncio
async def test_mixed_artifacts_keep_existing_open_and_copy_actions():
    from hermes_cli.tui.tool_result_parse import Action
    from dataclasses import replace
    from pathlib import Path
    summary = replace(web_fixture(mixed=True), actions=(Action('copy paths', 'p', 'copy_paths', None),))
    async with FooterApp(summary=summary).run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        footer = pilot.app.query_one(FooterPane)
        button = buttons(pilot.app)[1]
        button.focus()
        for width in (100, 60):
            pilot.app.query_one('#host').styles.width = width
            await pilot.pause()
            assert pilot.app.focused is button
            assert_geometry(pilot.app)
        with patch('hermes_cli.tui.tool_panel._footer.safe_open_url') as opener:
            for button in buttons(pilot.app)[:2]:
                button.focus()
                await pilot.press('enter')
                await pilot.pause()
                expected = button._artifact_path if button._artifact_kind == 'url' else Path(button._artifact_path).as_uri()
                assert opener.call_args.args[1] == expected
                assert button._tooltip_text == button._artifact_path
        with patch.object(type(footer.parent), 'action_copy_paths', create=True) as copy:
            footer.query_one('.--action-chip', Button).press()
            await pilot.pause()
            copy.assert_called_once()
        assert_geometry(pilot.app)


@pytest.mark.asyncio
async def test_hidden_footer_and_suppressed_artifacts_keep_density_policy():
    from dataclasses import replace
    from hermes_cli.tui.tool_panel.density import DensityTier
    async with FooterApp(width=100).run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        footer = pilot.app.query_one(FooterPane)
        pilot.app.query_one('#host').styles.width = 50
        await pilot.pause()
        assert footer.has_class('compact') and footer.has_class('has-artifacts')
        assert not footer._artifact_row.display
        assert all(not b.visible or not b.region for b in buttons(pilot.app))
        footer.set_density(DensityTier.COMPACT)
        assert not footer.display
        footer.update_summary_v4(replace(web_fixture(), artifacts=(), artifacts_truncated=False))
        await pilot.pause()
        assert not footer.has_class('has-artifacts')
        assert not buttons(pilot.app)
        from types import SimpleNamespace
        artifact = Artifact('synthetic.txt', '/tmp/synthetic.txt', 'file')
        footer.parent._block = SimpleNamespace(_header=SimpleNamespace(_full_path=artifact.path_or_url))
        footer.update_summary_v4(replace(web_fixture(), artifacts=(artifact,), artifacts_truncated=False))
        await pilot.pause()
        assert not footer.has_class('has-artifacts')
        assert not buttons(pilot.app)


@pytest.mark.asyncio
async def test_rebuild_while_compact_reflows_when_row_is_shown_again():
    from dataclasses import replace
    async with FooterApp(width=100).run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        footer = pilot.app.query_one(FooterPane)
        footer.add_class('compact')
        await pilot.pause()
        footer.update_summary_v4(replace(web_fixture(), artifacts=web_fixture().artifacts[1:]))
        await pilot.pause()
        assert footer._artifact_row._layout_dirty
        footer.remove_class('compact')
        await pilot.pause()
        assert not footer._artifact_row._layout_dirty
        assert_geometry(pilot.app)
        assert buttons(pilot.app)[0]._artifact_path.endswith('/1')


@pytest.mark.asyncio
async def test_reflow_skip_and_dirty_rules_keep_last_layout():
    from unittest.mock import MagicMock
    from textual import events
    from hermes_cli.tui.tool_panel._footer import ArtifactWrapRow
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        row = pilot.app.query_one(ArtifactWrapRow)
        button = buttons(pilot.app)[0]
        label = button.label
        row.on_resize(events.Resize(row.size, row.size))
        await pilot.pause()
        assert button.label is label
        old_height = row.styles.height
        row.styles.display = 'none'
        row._layout_dirty = True
        row.reflow()
        assert row._layout_dirty and row.styles.height == old_height
        row.styles.display = 'block'
        row.styles.width = 0
        await pilot.pause()
        row.reflow()
        assert row._layout_dirty and row.styles.height == old_height
        row.styles.width = '1fr'
        await pilot.pause()
        assert not row._layout_dirty
        footer = pilot.app.query_one(FooterPane)
        footer._artifact_row = MagicMock()
        footer._rebuild_artifact_buttons(web_fixture())
        footer._artifact_row.reflow.assert_not_called()


@pytest.mark.asyncio
async def test_reflow_tracks_scrollbar_width_to_keep_actions_reachable():
    async with FooterApp(width=100).run_test(size=(100, 35)) as pilot:
        await pilot.pause()
        host = pilot.app.query_one('#host')
        host.styles.width = '1fr'
        await pilot.pause()
        row = pilot.app.query_one(FooterPane)._artifact_row
        original_width = row.content_size.width
        following = pilot.app.query_one('#following')
        following.styles.height = 100
        await pilot.pause()
        assert row.content_size.width < original_width
        assert row._layout_width == row.content_size.width
        assert_geometry(pilot.app)
        following.styles.height = 1
        await pilot.pause()
        await pilot.pause()
        assert row.content_size.width == original_width
        assert row._layout_width == original_width
        with patch.object(row, 'reflow', wraps=row.reflow) as reflow:
            await pilot.pause()
            assert not reflow.called


@pytest.mark.asyncio
async def test_overflow_and_collapse_buttons_take_chip_style():
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        for selector in ('.--artifact-overflow', '.--artifact-collapse'):
            button = pilot.app.query_one(selector, Button)
            assert button.styles.border.top[0] == ''
            assert button.styles.min_width.value == 0
            assert button.styles.text_align == 'left'
            assert button.styles.color == buttons(pilot.app)[0].styles.color
            if selector.endswith('overflow'):
                await pilot.click(button)
                await pilot.pause()


@pytest.mark.asyncio
async def test_artifact_row_has_no_padding_for_offset_origin():
    async with FooterApp().run_test(size=(120, 35)) as pilot:
        await pilot.pause()
        row = pilot.app.query_one(FooterPane)._artifact_row
        assert tuple(row.styles.padding) == (0, 0, 0, 0)
        assert buttons(pilot.app)[0].region.offset == row.content_region.offset


@pytest.mark.asyncio
async def test_footer_reflow_keeps_following_transcript_content_reachable():
    async with FooterApp(width=100).run_test(size=(120, 12)) as pilot:
        await pilot.pause()
        following = pilot.app.query_one('#following')
        before = following.virtual_region.y
        pilot.app.query_one('#host').styles.width = 60
        await pilot.pause()
        await pilot.pause()
        assert following.virtual_region.y > before
        following.scroll_visible(animate=False)
        await pilot.pause()
        assert pilot.app.screen.region.overlaps(following.region)
        assert pilot.app.query_one('#scroll').scroll_x == 0
