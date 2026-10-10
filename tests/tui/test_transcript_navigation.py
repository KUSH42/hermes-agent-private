"""Cold navigation must keep exact targets, filters, focus, and request order."""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

import pytest
from textual.widgets import Button

from hermes_cli.tui.services.transcript import TranscriptService
from hermes_cli.tui.services.browse import BrowseService
from hermes_cli.tui.browse_types import BrowseAnchorType
from hermes_cli.tui.transcript.navigation import ArchiveLocator
from hermes_cli.tui.transcript.window import TranscriptWindowController
from tests.tui.test_transcript_window import WindowApp, WindowPanel
from tests.tui.test_transcript_store import make_store, batch


async def environment(app, store):
    app.cli = SimpleNamespace(config={"display": {"output_history": {"mode": "paged"}}})
    app._output_panel = app.query_one(WindowPanel)
    app._flash_hint = lambda *args: None
    service = TranscriptService(app)
    service.store = store
    service.ready = True
    app._svc_transcript = service
    window = TranscriptWindowController(app._output_panel, service)
    app._output_panel.history_window = window
    await window.start()
    await window.task
    return service, window


@pytest.mark.asyncio
async def test_browse_reaches_unloaded_exact_anchor(tmp_path):
    """Unloaded same-type targets must never redirect to a visible sibling."""
    db, store = make_store(tmp_path)
    for index in range(80):
        store.append_batch(
            "synthetic-capture",
            index + 1,
            batch(f"item-{index}", f"e{index}", f"s{index}", f"p{index}"),
        )
    app = WindowApp()
    async with app.run_test() as pilot:
        service, window = await environment(app, store)
        assert "e0" not in window.views
        result = await service.reveal(ArchiveLocator(store.session_id, "e0"))
        assert result.status == "revealed"
        assert window.anchor.entry_id == "e0"
        assert window.views["e0"].segments[0]["text"] == "item-0"
        result = await service.reveal(ArchiveLocator(store.session_id, "missing"))
        assert result.status == "missing" and window.anchor.entry_id == "e0"
        window.close()
    db.close()


def test_browse_filters_and_wrapping_include_cold_history(tmp_path):
    """Index navigation covers first/last anchors without retaining every entry."""
    db, store = make_store(tmp_path)
    for index, kind in enumerate(("user", "tool", "user", "tool")):
        records = batch("synthetic", f"e{index}", f"s{index}", f"p{index}")
        records[0]["kind"] = kind
        store.append_batch("synthetic-capture", index + 1, records)
    first = db.transcript_view_anchor(store.session_id, None, "forward", ("tool",))
    last = db.transcript_view_anchor(store.session_id, None, "backward", ("tool",))
    assert (first["entry_id"], last["entry_id"]) == ("e1", "e3")
    assert (
        db.transcript_view_anchor(
            store.session_id, last["entry_seq"], "forward", ("tool",)
        )
        is None
    )
    assert (
        db.transcript_view_anchor(
            store.session_id, first["entry_seq"], "backward", ("tool",)
        )
        is None
    )
    db.close()


@pytest.mark.asyncio
async def test_plan_jump_restores_tool_without_stealing_focus(tmp_path):
    """Plan navigation reveals a cold tool while preserving the plan focus."""
    db, store = make_store(tmp_path)
    records = batch("tool-result")
    records[0]["kind"] = "tool"
    records[-1]["metadata"].update(tool_call_id="synthetic-call", phase="DONE")
    store.append_batch("synthetic-capture", 1, records)
    for index in range(64):
        store.append_batch(
            "synthetic-capture",
            index + 2,
            batch("later", f"e{index}", f"s{index}", f"p{index}"),
        )
    app = WindowApp()
    async with app.run_test() as pilot:
        service, window = await environment(app, store)
        plan = Button("Synthetic plan")
        await app._output_panel.mount(plan)
        plan.focus()
        browse = BrowseService(app)
        result = await browse.scroll_to_tool("synthetic-call")
        assert result.status == "revealed" and app.focused is plan
        assert window.anchor.entry_id == "entry"
        window.close()
    db.close()


@pytest.mark.asyncio
async def test_superseded_reveal_cannot_move_viewport(tmp_path):
    """A delayed obsolete read must not replace the newest logical target."""
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("one", "e1", "s1", "p1"))
    store.append_batch("synthetic-capture", 2, batch("two", "e2", "s2", "p2"))
    app = WindowApp()
    async with app.run_test() as pilot:
        service, window = await environment(app, store)
        original = store.lookup_entry
        started, finish = threading.Event(), threading.Event()

        def lookup(sid, eid, **kwargs):
            if eid == "e1":
                started.set()
                finish.wait(3)
            return original(sid, eid, **kwargs)

        store.lookup_entry = lookup
        old = asyncio.create_task(
            service.reveal(ArchiveLocator(store.session_id, "e1"))
        )
        await asyncio.to_thread(started.wait, 2)
        newest = await service.reveal(ArchiveLocator(store.session_id, "e2"))
        finish.set()
        obsolete = await old
        assert newest.status == "revealed" and obsolete.status == "cancelled"
        assert window.anchor.entry_id == "e2"
        window.close()
    db.close()


def test_attempt_locator_prevents_retry_target_confusion(tmp_path):
    """Call IDs select accepted attempts; an explicit locator preserves a sibling."""
    db, store = make_store(tmp_path)
    for index, phase in enumerate(("ERR", "DONE", "GENERATED")):
        records = batch("synthetic", f"e{index}", f"s{index}", f"p{index}")
        records[0]["kind"] = "tool"
        records[-1]["metadata"].update(
            tool_call_id="synthetic-call", attempt=f"a{index}", phase=phase
        )
        store.append_batch("synthetic-capture", index + 1, records)
    latest = db.transcript_view_anchor(
        store.session_id, None, "backward", None, "synthetic-call"
    )
    assert latest["entry_id"] == "e1"
    locator = ArchiveLocator(
        store.session_id, "e0", source_id="s0", source_byte_offset=0, revision=1
    )
    assert (
        store.lookup_entry(
            store.session_id, locator.entry_id, revision=locator.revision
        )["metadata"]["attempt"]
        == "a0"
    )
    assert store.locate_segment("e0", 1, "s1", 0) is None
    db.close()


@pytest.mark.asyncio
async def test_navigation_index_cannot_retain_entire_session(tmp_path):
    """Browse metadata stays page-bounded while the archive reaches both ends."""
    db, store = make_store(tmp_path)
    for index in range(100):
        records = batch("synthetic", f"e{index}", f"s{index}", f"p{index}")
        records[0]["kind"] = "user"
        store.append_batch("synthetic-capture", index + 1, records)
    app = WindowApp()
    async with app.run_test() as pilot:
        service, window = await environment(app, store)
        browse = BrowseService(app)
        await browse._archive_anchors()
        assert len(browse.browse_anchors) <= service.policy.page_entries
        assert service.ledger.metadata <= service.policy.metadata_cache_entries
        assert (
            db.transcript_view_anchor(store.session_id, None, "forward", ("user",))[
                "entry_id"
            ]
            == "e0"
        )
        assert (
            db.transcript_view_anchor(store.session_id, None, "backward", ("user",))[
                "entry_id"
            ]
            == "e99"
        )
        browse.reset_for_session_resume()
        window.close()
    db.close()
