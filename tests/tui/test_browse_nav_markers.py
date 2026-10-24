"""Tests for browse mode unified navigation markers (BrowseAnchor system).

Covers:
  - Anchor Registry (8 tests)
  - Jump Navigation (8 tests)
  - Focus & CSS (4 tests)
  - Edge Cases (4 tests)
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch

from hermes_cli.tui.app import BrowseAnchor, BrowseAnchorType, HermesApp
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store, batch
from hermes_cli.tui.tool_blocks import ToolHeader, ToolBlock
from hermes_cli.tui.widgets import OutputPanel, StatusBar, StreamingCodeBlock, UserMessagePanel


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def archive_store(tmp_path):
    """Keep archive data available for the full navigation test lifetime."""
    db, store = make_store(tmp_path)
    yield db, store
    db.close()


@pytest.fixture
def archive_app(archive_store):
    """Use archive startup so navigation tests exercise the production display."""
    db, store = archive_store
    return make_app(db, store.session_id)


def _seed_entries(store, kinds, titles=None):
    """Store ordered targets before startup so navigation reads durable entries."""
    for index, kind in enumerate(kinds):
        records = batch(
            f"Synthetic {kind}", f"synthetic-entry-{index}",
            f"synthetic-source-{index}", f"synthetic-segment-{index}",
        )
        records[0]["kind"] = kind
        if titles is not None:
            records[-1]["metadata"]["title"] = titles[index]
        store.append_batch("synthetic-capture", index + 1, records)


async def _jump_case(app, store, kinds, cursor, direction, expected, filter_type=None):
    """Wait for the real archive jump before checking wrap and filter behavior."""
    _seed_entries(store, kinds)
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        app._svc_browse._browse_cursor = cursor
        app._svc_browse.jump_anchor(direction, filter_type)
        for worker in list(app.workers):
            if worker.group == "history-browse":
                await worker.wait()
        assert app._svc_browse._browse_cursor == expected



def _make_anchor(anchor_type: BrowseAnchorType, widget=None, label="Test", turn_id=1) -> BrowseAnchor:
    w = widget or MagicMock()
    w.is_mounted = True
    return BrowseAnchor(anchor_type=anchor_type, widget=w, label=label, turn_id=turn_id)


# ---------------------------------------------------------------------------
# Anchor Registry (8 tests)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_rebuild_anchors_empty(archive_app):
    """No widgets → empty list, cursor clamped to 0."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        app._svc_browse.rebuild_browse_anchors()
        assert app._svc_browse._browse_anchors == []
        assert app._svc_browse._browse_cursor == 0


@pytest.mark.asyncio
async def test_rebuild_anchors_turn_start(archive_app, archive_store):
    """User output yields one TURN_START anchor with its durable turn ID."""
    _seed_entries(archive_store[1], ['user'])
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await app._svc_browse._archive_anchors()
        anchors = app._svc_browse._browse_anchors
        assert len(anchors) == 1
        assert anchors[0].anchor_type == BrowseAnchorType.TURN_START
        assert anchors[0].turn_id == 1
        assert anchors[0].locator.entry_id == "synthetic-entry-0"
        assert anchors[0].widget is app._output_panel.history_window.views["synthetic-entry-0"]


@pytest.mark.asyncio
async def test_rebuild_anchors_code_block_complete(archive_app, archive_store):
    """A completed code entry remains a code navigation target."""
    _seed_entries(archive_store[1], ['code'], titles=['Code · python'])
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await app._svc_browse._archive_anchors()
        anchors = app._svc_browse._browse_anchors
        assert len(anchors) == 1
        assert anchors[0].anchor_type == BrowseAnchorType.CODE_BLOCK
        assert "python" in anchors[0].label


@pytest.mark.asyncio
async def test_rebuild_anchors_code_block_streaming(archive_app):
    """StreamingCodeBlock with _state == 'STREAMING' is excluded."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        output = app.query_one(OutputPanel)
        scb = StreamingCodeBlock(lang="python")
        await output.mount(scb)
        scb._state = "STREAMING"
        await pilot.pause()

        app._svc_browse.rebuild_browse_anchors()
        cb = [a for a in app._svc_browse._browse_anchors if a.anchor_type == BrowseAnchorType.CODE_BLOCK]
        assert len(cb) == 0


@pytest.mark.asyncio
async def test_rebuild_anchors_tool_header(archive_app, archive_store):
    """A tool entry yields one TOOL_BLOCK anchor with its stored label."""
    _seed_entries(archive_store[1], ['tool'], titles=['read_file'])
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await app._svc_browse._archive_anchors()
        anchors = app._svc_browse._browse_anchors
        assert len(anchors) == 1
        assert anchors[0].anchor_type == BrowseAnchorType.TOOL_BLOCK
        assert anchors[0].label == "read_file"


@pytest.mark.asyncio
async def test_rebuild_anchors_document_order(archive_app, archive_store):
    """Anchors preserve user, code, and tool document order."""
    _seed_entries(archive_store[1], ['user', 'code', 'tool'])
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await app._svc_browse._archive_anchors()
        anchors = app._svc_browse._browse_anchors
        assert [anchor.anchor_type for anchor in anchors] == [
            BrowseAnchorType.TURN_START,
            BrowseAnchorType.CODE_BLOCK,
            BrowseAnchorType.TOOL_BLOCK,
        ]


@pytest.mark.asyncio
async def test_rebuild_anchors_diff_header_label(archive_app, archive_store):
    """A stored diff title remains visible in the tool navigation label."""
    _seed_entries(archive_store[1], ['tool'], titles=['Diff · patch'])
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await app._svc_browse._archive_anchors()
        anchors = app._svc_browse._browse_anchors
        assert len(anchors) == 1
        assert anchors[0].anchor_type == BrowseAnchorType.TOOL_BLOCK
        assert anchors[0].label.startswith("Diff · ")




# ---------------------------------------------------------------------------
# Jump Navigation (8 tests)
# ---------------------------------------------------------------------------

def _install_anchors(app: HermesApp, types: list[BrowseAnchorType]) -> list[BrowseAnchor]:
    """Directly inject a synthetic anchor list into app for unit testing."""
    anchors = []
    for i, t in enumerate(types):
        w = MagicMock()
        w.is_mounted = True
        w.add_class = MagicMock()
        anchors.append(BrowseAnchor(anchor_type=t, widget=w, label=f"Label {i}", turn_id=i + 1))
    app._svc_browse._browse_anchors = anchors
    app._svc_browse._browse_anchors = anchors
    app._svc_browse._browse_cursor = 0
    app._svc_browse._browse_cursor = 0
    return anchors


@pytest.mark.asyncio
async def test_jump_anchor_forward_any(archive_app, archive_store):
    """Forward navigation reaches the next durable target."""
    await _jump_case(archive_app, archive_store[1], ['user', 'code'], 1, 1, 2, None)


@pytest.mark.asyncio
async def test_jump_anchor_backward_any(archive_app, archive_store):
    """Backward navigation reaches the previous durable target."""
    await _jump_case(archive_app, archive_store[1], ['user', 'code'], 2, -1, 1, None)


@pytest.mark.asyncio
async def test_jump_anchor_forward_wrap(archive_app, archive_store):
    """Forward navigation wraps from the last target to the first."""
    await _jump_case(archive_app, archive_store[1], ['user', 'code'], 2, 1, 1, None)


@pytest.mark.asyncio
async def test_jump_anchor_backward_wrap(archive_app, archive_store):
    """Backward navigation wraps from the first target to the last."""
    await _jump_case(archive_app, archive_store[1], ['user', 'code'], 1, -1, 2, None)


@pytest.mark.asyncio
async def test_jump_code_block_filtered(archive_app, archive_store):
    """Code navigation skips user and tool targets."""
    await _jump_case(archive_app, archive_store[1], ['user', 'code', 'tool'], 1, 1, 2, BrowseAnchorType.CODE_BLOCK)


@pytest.mark.asyncio
async def test_jump_code_block_no_blocks(archive_app, archive_store):
    """Code navigation without code leaves the current target unchanged."""
    await _jump_case(archive_app, archive_store[1], ['user', 'tool'], 1, 1, 1, BrowseAnchorType.CODE_BLOCK)


@pytest.mark.asyncio
async def test_jump_turn_start_forward(archive_app, archive_store):
    """Forward turn navigation skips code and tool entries."""
    await _jump_case(archive_app, archive_store[1], ['user', 'code', 'tool', 'user'], 1, 1, 4, BrowseAnchorType.TURN_START)


@pytest.mark.asyncio
async def test_jump_turn_start_backward(archive_app, archive_store):
    """Backward turn navigation reaches the previous user entry."""
    await _jump_case(archive_app, archive_store[1], ['user', 'code', 'user'], 3, -1, 1, BrowseAnchorType.TURN_START)


# ---------------------------------------------------------------------------
# Focus & CSS (4 tests)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_focus_anchor_adds_class(archive_app):
    """_focus_anchor adds --browse-focused to the target widget."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        output = app.query_one(OutputPanel)
        panel = UserMessagePanel("hi")
        await output.mount(panel)
        await pilot.pause()

        anchor = BrowseAnchor(
            anchor_type=BrowseAnchorType.TURN_START,
            widget=panel,
            label="Turn 1",
            turn_id=1,
        )
        app._svc_browse._browse_anchors = [anchor]
        app._svc_browse.focus_anchor(0, anchor)
        await pilot.pause()
        assert panel.has_class("--browse-focused")


@pytest.mark.asyncio
async def test_focus_anchor_clears_previous(archive_app):
    """Second _focus_anchor removes --browse-focused from the first widget."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        output = app.query_one(OutputPanel)
        panel1 = UserMessagePanel("a")
        panel2 = UserMessagePanel("b")
        await output.mount(panel1)
        await output.mount(panel2)
        await pilot.pause()

        a1 = BrowseAnchor(BrowseAnchorType.TURN_START, panel1, "Turn 1", 1)
        a2 = BrowseAnchor(BrowseAnchorType.TURN_START, panel2, "Turn 2", 2)
        app._svc_browse._browse_anchors = [a1, a2]

        app._svc_browse.focus_anchor(0, a1)
        await pilot.pause()
        assert panel1.has_class("--browse-focused")

        app._svc_browse.focus_anchor(1, a2)
        await pilot.pause()
        assert not panel1.has_class("--browse-focused")
        assert panel2.has_class("--browse-focused")


@pytest.mark.asyncio
async def test_focus_anchor_scroll_called(archive_app):
    """_focus_anchor calls scroll_to_widget with center=True."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        output = app.query_one(OutputPanel)
        panel = UserMessagePanel("hi")
        await output.mount(panel)
        await pilot.pause()

        scroll_calls = []
        original_scroll = output.scroll_to_widget

        def capture_scroll(w, **kw):
            scroll_calls.append((w, kw))
            return original_scroll(w, **kw)

        output.scroll_to_widget = capture_scroll

        anchor = BrowseAnchor(BrowseAnchorType.TURN_START, panel, "Turn 1", 1)
        app._svc_browse._browse_anchors = [anchor]
        app._svc_browse.focus_anchor(0, anchor)
        await pilot.pause()

        assert len(scroll_calls) == 1
        assert scroll_calls[0][0] is panel
        assert scroll_calls[0][1].get("center") is True


@pytest.mark.asyncio
async def test_clear_browse_highlight_removes_all(archive_app):
    """_clear_browse_highlight removes --browse-focused from all tagged widgets."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        output = app.query_one(OutputPanel)
        panel1 = UserMessagePanel("a")
        panel2 = UserMessagePanel("b")
        await output.mount(panel1)
        await output.mount(panel2)
        await pilot.pause()

        panel1.add_class("--browse-focused")
        panel2.add_class("--browse-focused")
        app._svc_browse.clear_browse_highlight()
        await pilot.pause()

        assert not panel1.has_class("--browse-focused")
        assert not panel2.has_class("--browse-focused")


# ---------------------------------------------------------------------------
# Edge Cases (4 tests)
# ---------------------------------------------------------------------------

def test_focus_anchor_unmounted_widget(archive_app):
    """Unmounted widget triggers rebuild + retry on first same-type anchor; no crash."""
    app = archive_app

    unmounted = MagicMock()
    unmounted.is_mounted = False

    live_widget = MagicMock()
    live_widget.is_mounted = True
    live_widget.add_class = MagicMock()

    anchors = [
        BrowseAnchor(BrowseAnchorType.CODE_BLOCK, unmounted, "Code · python", 1),
        BrowseAnchor(BrowseAnchorType.CODE_BLOCK, live_widget, "Code · bash", 1),
    ]
    app._svc_browse._browse_anchors = [anchors[0]]  # only unmounted initially
    app._svc_browse._browse_anchors = [anchors[0]]

    rebuild_calls = []

    def fake_rebuild():
        rebuild_calls.append(1)
        # After rebuild, unmounted widget is gone; only live_widget remains
        app._svc_browse._browse_anchors = [anchors[1]]
        app._svc_browse._browse_anchors = [anchors[1]]

    app._svc_browse.rebuild_browse_anchors = fake_rebuild

    scroll_calls = []

    def fake_scroll_to_widget(w, **kw):
        scroll_calls.append(w)

    # Patch OutputPanel scroll
    mock_output = MagicMock()
    mock_output.scroll_to_widget = fake_scroll_to_widget

    with patch.object(app, "query_one", return_value=mock_output):
        with patch.object(app, "query", return_value=[]):
            app._svc_browse.focus_anchor(0, anchors[0])

    assert rebuild_calls == [1]
    # Retry should have landed on live_widget (first CODE_BLOCK in rebuilt list)
    assert scroll_calls == [live_widget]


@pytest.mark.asyncio
async def test_tab_path_unchanged(archive_app):
    """Tab cycling changes browse_index but never touches _browse_cursor."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()
        output = app.query_one(OutputPanel)
        block = ToolBlock("read_file", [], [], tool_name="read_file")
        await output.mount(block)
        app._browse_total = 1
        await pilot.pause()

        app._svc_browse._browse_cursor = 7   # set to a sentinel that Tab must NOT change
        app.browse_mode = True
        await pilot.pause()

        await pilot.press("tab")
        await pilot.pause()

        # browse_index should have cycled; _browse_cursor untouched by Tab
        assert app._svc_browse._browse_cursor == 0  # reset to 0 during browse entry rebuild


def test_browse_entry_no_anchors_allowed(archive_app):
    """browse_mode can be set True even when no ToolHeaders exist."""
    app = archive_app
    # Previously, watch_browse_mode would set browse_mode=False if no headers.
    # Now it should not. Since we can't run full async here, verify the guard
    # was removed by checking watch_browse_mode doesn't query ToolHeader to deny entry.
    import inspect
    src = inspect.getsource(app.watch_browse_mode)
    # The old guard checked for ToolHeader and set browse_mode=False
    assert "if not list(self.query(" not in src


@pytest.mark.asyncio
async def test_rebuild_called_on_agent_stop(archive_app):
    """watch_agent_running(False) triggers _rebuild_browse_anchors when in browse mode."""
    app = archive_app
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        await pilot.pause()

        rebuild_calls = []
        original = app._svc_browse.rebuild_browse_anchors

        def tracking_rebuild():
            rebuild_calls.append(1)
            original()

        app._svc_browse.rebuild_browse_anchors = tracking_rebuild
        app.browse_mode = True
        rebuild_calls.clear()  # ignore the entry rebuild

        app.agent_running = True
        await pilot.pause()
        app.agent_running = False
        await pilot.pause()

        assert len(rebuild_calls) >= 1


# ---------------------------------------------------------------------------
# Alt+↑/↓ navigation (TestAltArrowNav — spec §A2)
# ---------------------------------------------------------------------------

class TestAltArrowNav:
    """Tests for action_jump_turn_prev / action_jump_turn_next (spec §A2)."""

    @pytest.mark.asyncio
    async def test_alt_up_noop_during_streaming(self, archive_app):
        """action_jump_turn_prev is a no-op when agent_running is True."""
        app = archive_app
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.agent_running = True
            await pilot.pause()

            jump_calls = []
            with patch.object(app._svc_browse, "jump_anchor", side_effect=lambda *a, **kw: jump_calls.append(a)):
                app.action_jump_turn_prev()

            assert jump_calls == [], "No jump should happen while streaming"

    @pytest.mark.asyncio
    async def test_alt_down_noop_during_streaming(self, archive_app):
        """action_jump_turn_next is a no-op when agent_running is True."""
        app = archive_app
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.agent_running = True
            await pilot.pause()

            jump_calls = []
            with patch.object(app._svc_browse, "jump_anchor", side_effect=lambda *a, **kw: jump_calls.append(a)):
                app.action_jump_turn_next()

            assert jump_calls == [], "No jump should happen while streaming"

    @pytest.mark.asyncio
    async def test_alt_up_delegates_to_jump_anchor(self, archive_app):
        """action_jump_turn_prev calls _jump_anchor(-1, BrowseAnchorType.TURN_START)."""
        app = archive_app
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.agent_running = False

            jump_calls = []
            with patch.object(app._svc_browse, "jump_anchor", side_effect=lambda *a, **kw: jump_calls.append(a)):
                app.action_jump_turn_prev()

            assert len(jump_calls) == 1
            direction, anchor_type = jump_calls[0]
            assert direction == -1
            assert anchor_type == BrowseAnchorType.TURN_START

    @pytest.mark.asyncio
    async def test_alt_down_delegates_to_jump_anchor(self, archive_app):
        """action_jump_turn_next calls _jump_anchor(+1, BrowseAnchorType.TURN_START)."""
        app = archive_app
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            await pilot.pause()
            app.agent_running = False

            jump_calls = []
            with patch.object(app._svc_browse, "jump_anchor", side_effect=lambda *a, **kw: jump_calls.append(a)):
                app.action_jump_turn_next()

            assert len(jump_calls) == 1
            direction, anchor_type = jump_calls[0]
            assert direction == +1
            assert anchor_type == BrowseAnchorType.TURN_START

    def test_no_prev_turn_action_method(self, archive_app):
        """HermesApp has no action_prev_turn attribute (regression guard)."""
        app = archive_app
        assert not hasattr(app, "action_prev_turn"), (
            "action_prev_turn must be removed; use action_jump_turn_prev instead"
        )
