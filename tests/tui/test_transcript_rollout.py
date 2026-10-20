"""Rollout requires the supported Textual application and archive-only display."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import MagicMock

import pytest

from hermes_cli.tui.app import HermesApp
from hermes_cli.tui.input.widget import HermesInput
from hermes_cli.tui.transcript.navigation import ArchiveLocator
from hermes_cli.tui.transcript.snapshot import CopySnapshot, snapshot_text
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.store import TranscriptStore
from tests.tui.test_transcript_store import make_store, batch


def make_app(db, session_id, skin="default"):
    cli = MagicMock()
    cli.config = cli._cfg = {
        "display": {"output_history": {}, "skin": skin}
    }
    cli.preflight_output_history.return_value = (db, session_id)
    cli.session_id = session_id
    cli._agent_running = False
    cli.agent = None
    return HermesApp(cli=cli)


async def ready(app):
    for _ in range(100):
        if app._svc_transcript.ready and app._output_panel.history_window is not None:
            window = app._output_panel.history_window
            if window.task is not None:
                await window.task
            return
        await asyncio.sleep(0.01)
    raise AssertionError("Archive startup did not become ready")


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(80, 24), (160, 48)])
@pytest.mark.parametrize("reduced", [False, True])
@pytest.mark.parametrize("skin", ["default", "mono"])
async def test_full_long_session_path_preserves_content_and_anchor(
    tmp_path, monkeypatch, size, reduced, skin
):
    """Mixed output, cold jumps, copy, resume, and branch must share archive ownership."""
    monkeypatch.setenv("HERMES_REDUCED_MOTION", "1" if reduced else "0")
    db, store = make_store(tmp_path)
    tool = batch("synthetic cold result", "cold-tool", "cold-source", "cold-segment")
    tool[0]["kind"] = "tool"
    tool[-1]["metadata"].update(tool_call_id="synthetic-cold-call", phase="DONE")
    store.append_batch("synthetic-capture", 1, tool)
    for index in range(64):
        store.append_batch(
            "synthetic-capture",
            index + 2,
            batch(f"history-{index}", f"e{index}", f"s{index}", f"p{index}"),
        )
    app = make_app(db, store.session_id, skin=skin)
    async with app.run_test(size=size) as pilot:
        await ready(app)
        service = app._svc_transcript
        panel = app._output_panel

        def stream():
            service.begin_turn("synthetic question")
            service.reasoning("open", "synthetic reasoning")
            service.reasoning("append", "synthetic reasoning\n")
            service.reasoning("close")
            service.write_assistant("synthetic prose\n\n```python\nprint(1)\n```\n")
            service.flush_assistant()
            service.capture_surface("bash", "synthetic bash output")

        await asyncio.to_thread(stream)
        assert await asyncio.to_thread(service.writer.drain, time.monotonic() + 5)
        composer = app.query_one(HermesInput)
        composer.focus()
        result = await app._svc_browse.scroll_to_tool("synthetic-cold-call")
        assert result.status == "revealed" and app.focused is composer
        assert panel.history_window.anchor.entry_id == "cold-tool"
        assert panel.history_window.views["cold-tool"].region.overlaps(
            panel.content_region
        ), repr((
            panel.scroll_y,
            panel.max_scroll_y,
            panel.history_window.anchor,
            panel.history_window.pending,
            panel.history_window.at_live_edge,
            panel.history_window.cursor,
            panel.history_window.views["cold-tool"].region,
        ))
        service.write_assistant("synthetic live continuation\n")
        service.flush_assistant()
        assert await asyncio.to_thread(service.writer.drain, time.monotonic() + 5)
        await pilot.resize_terminal(size[0] + 10, size[1] + 2)
        await panel.history_window.task
        assert panel.history_window.anchor.entry_id == "cold-tool"
        snapshot = CopySnapshot.freeze(service, ("cold-tool",), source_copy=True)
        assert (
            "".join([text async for text in snapshot_text(service, snapshot)])
            == "synthetic cold result"
        )
        await app._svc_browse._archive_anchors()
        assert len(app._svc_browse.browse_anchors) <= POLICY.page_entries
        assert service.ledger.payload_bytes <= POLICY.resident_payload_bytes
        assert service.ledger.widgets <= POLICY.mounted_widget_limit
        await service.return_to_live()
        assert panel.history_window.at_live_edge and panel.scroll_state.value=="pinned"
        parent_id = service.store.session_id
        db.ensure_session("synthetic-resumed", source="cli")
        resumed = TranscriptStore(db, "synthetic-resumed")
        resumed.open_capture("synthetic-resumed-capture")
        resumed.append_batch(
            "synthetic-resumed-capture",
            1,
            batch(
                "resumed output", "resumed-entry", "resumed-source", "resumed-segment"
            ),
        )
        resumed.close_capture("synthetic-resumed-capture", "complete")
        transition = await service.prepare_session_transition("resume")
        app.cli.session_id = "synthetic-resumed"
        await service.complete_session_transition(
            "synthetic-resumed", "resume", transition["token"], parent_id
        )
        generation, capture_id = service.generation, service.capture_id
        await service.complete_session_transition(
            "synthetic-resumed", "resume", transition["token"], parent_id
        )
        assert (service.generation, service.capture_id) == (generation, capture_id)
        assert service.store.session_id == "synthetic-resumed"
        assert "resumed-entry" in panel.history_window.views
        transition = await service.prepare_session_transition("branch")
        db.create_session(
            "synthetic-branch", source="cli", parent_session_id="synthetic-resumed"
        )
        app.cli.session_id = "synthetic-branch"
        await service.complete_session_transition(
            "synthetic-branch", "branch", transition["token"], "synthetic-resumed"
        )
        assert service.store.history_extent()["entries"] == 0
        assert service.generation == generation + 1
        assert "Model context inherited; output capture starts here" in "\n".join(
            str(node.render()) for node in panel.children
        )
        await service.prepare_close()
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [0, POLICY.page_entries * 4 + 1])
@pytest.mark.parametrize("size", [(80, 24), (160, 48)])
async def test_unprepared_resume_renders_history_and_admits_the_next_turn(
    tmp_path, monkeypatch, count, size,
):
    """Preparation must not leave saved output blank or the next message paused."""
    from queue import Queue
    import threading
    from types import SimpleNamespace
    from tests.tui._archive_stream import source, stream, turn_prose

    db, store = make_store(tmp_path)
    db.ensure_session("synthetic-resumed", source="cli")
    resumed = TranscriptStore(db, "synthetic-resumed")
    resumed.open_capture("synthetic-resumed-capture")
    for index in range(count):
        resumed.append_batch(
            "synthetic-resumed-capture", index + 1,
            batch(f"saved-{index}", f"saved-{index}", f"s{index}", f"p{index}"),
        )
    resumed.close_capture("synthetic-resumed-capture", "complete")
    if count:
        assert resumed.prepare(rebuild=True)["status"] not in ("ready", "unavailable")
    preparation_threads = []
    prepare = TranscriptStore.prepare

    def tracked_prepare(target, *args, **kwargs):
        if target.session_id == resumed.session_id:
            preparation_threads.append(threading.get_ident())
        return prepare(target, *args, **kwargs)

    monkeypatch.setattr(TranscriptStore, "prepare", tracked_prepare)
    app = make_app(db, store.session_id)
    try:
        async with app.run_test(size=size) as pilot:
            await ready(app)
            service = app._svc_transcript
            transition = await service.prepare_session_transition("resume")
            app.cli.session_id = resumed.session_id
            await service.complete_session_transition(
                resumed.session_id, "resume", transition["token"], store.session_id,
            )
            await pilot.pause()
            if count:
                assert len(preparation_threads) > 1
                assert threading.get_ident() not in preparation_threads
                view = app._output_panel.history_window.views[f"saved-{count - 1}"]
                assert source(view) == f"saved-{count - 1}"
                assert view.region.overlaps(app._output_panel.content_region)
            else:
                assert "Earlier output is unavailable; capture starts here" in "\n".join(
                    str(node.render()) for node in app._output_panel.children
                )
            assert service.ready and not service.input_gated and not service.failed

            app.cli._pending_input = Queue()
            app.cli._postamble_pending = False
            app._svc_keys.dispatch_input_submitted(SimpleNamespace(value="Synthetic question"))
            assert app.cli._pending_input.get_nowait() == "Synthetic question"
            assert app.cli._pending_input.empty()
            ctx = await stream(app, pilot, ["Synthetic resumed answer\n"])
            users = [view for view in ctx.window.views.values()
                     if view.descriptor["kind"] == "user"]
            assert len(users) == 1 and source(users[0]) == "Synthetic question"
            assert turn_prose(ctx) == "Synthetic resumed answer"
            assert service.store.session_id == resumed.session_id
            assert service.store.history_extent()["entries"] > count
            assert store.history_extent()["entries"] == 0
            await service.prepare_close()
    finally:
        db.close()


def test_archive_open_failure_cannot_silently_drop_history(tmp_path):
    """An unavailable archive gates input; no mode switch remains as a recovery."""
    from hermes_cli.tui.services.transcript import TranscriptService
    from types import SimpleNamespace

    cli = MagicMock()
    cli.config = {"display": {"output_history": {}}}
    cli.preflight_output_history.side_effect = OSError("synthetic unavailable storage")
    app = SimpleNamespace(cli=cli, _event_loop=None, _unmounting=False)
    service = TranscriptService(app)
    assert not service.preflight()
    assert service.input_gated and service.failed


def test_removed_mode_values_preserve_archive_and_model_history(tmp_path):
    """A stale removed mode value must not touch either independent storage owner."""
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    db.append_message(store.session_id, role="user", content="synthetic model context")
    before = db.get_messages_as_conversation(store.session_id)
    for mode in ("paged", "legacy"):
        configured = POLICY.from_config({"mode": mode})
        assert not hasattr(configured, "mode")
        assert store.history_extent()["entries"] == 1
        assert db.get_messages_as_conversation(store.session_id) == before
    db.close()


@pytest.mark.asyncio
async def test_keyboard_and_reduced_motion_keep_history_usable(tmp_path,monkeypatch):
    """J/K, detail, and End must reach cold tools without a mouse."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION','1')
    from hermes_cli.tui.transcript.detail import HistoryDetailDialog
    db,store=make_store(tmp_path)
    for index in range(70):
        records=batch(f'synthetic-{index}',f'e{index}',f's{index}',f'p{index}')
        if index in (0,69):
            records[0]['kind']='tool'
            records[-1]['metadata'].update(tool_call_id=f'call-{index}',phase='DONE')
        store.append_batch('synthetic-capture',index+1,records)
    app=make_app(db,store.session_id)
    async with app.run_test() as pilot:
        await ready(app)
        service=app._svc_transcript
        assert (await service.reveal(ArchiveLocator(store.session_id,'e0'),focus=True)).status=='revealed'
        await pilot.press('j')
        await pilot.pause()
        workers=[worker for worker in app.workers if worker.group=='history-browse']
        if workers:
            await app.workers.wait_for_complete(workers)
        assert app.focused.descriptor['entry_id']=='e69'
        await pilot.press('k')
        await pilot.pause()
        workers=[worker for worker in app.workers if worker.group=='history-browse']
        if workers:
            await app.workers.wait_for_complete(workers)
        assert app.focused.descriptor['entry_id']=='e0'
        await pilot.press('d')
        await pilot.pause()
        assert isinstance(app.screen,HistoryDetailDialog)
        await app.screen._read_task
        assert app.screen.locator.entry_id=='e0'
        await pilot.press('escape')
        await pilot.pause()
        await pilot.press('end')
        await pilot.pause()
        workers=[worker for worker in app.workers if worker.group=='history-live']
        if workers:
            await app.workers.wait_for_complete(workers)
        assert app._output_panel.history_window.at_live_edge
        assert app._output_panel.scroll_state.value=='pinned'
    db.close()


def test_defaults_have_no_mode_setting():
    """Config defaults must not tell users to set a removed mode key."""
    from hermes_cli.config import DEFAULT_CONFIG
    assert "mode" not in DEFAULT_CONFIG["display"]["output_history"]
    assert not hasattr(POLICY, "mode")


@pytest.mark.asyncio
async def test_default_windowed_mode_bounds_history_without_config(tmp_path):
    """An omitted mode must bound a long archive without asking users to opt in."""
    db, store = make_store(tmp_path)
    for index in range(96):
        store.append_batch("synthetic-capture", index + 1,
                           batch(f"history-{index}", f"e{index}", f"s{index}", f"p{index}"))
    app = make_app(db, store.session_id)
    async with app.run_test(size=(80, 24)):
        await ready(app)
        service = app._svc_transcript
        window = app._output_panel.history_window
        assert len(window.views) < 96
        assert service.ledger.widgets <= service.policy.mounted_widget_limit
        assert service.ledger.payload_bytes <= service.policy.resident_payload_bytes
    db.close()
