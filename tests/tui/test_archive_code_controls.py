"""Archive code controls must preserve source, ownership, and saved choices."""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import pytest_asyncio
from textual.widgets import Button

from hermes_cli.tui.constants import ICON_COPY, GLYPH_COLLAPSE, GLYPH_EXPAND
from hermes_cli.tui.transcript.replay import HistoricalEntry, HistoricalSegment, projected_widget_count
from tests.tui.test_transcript_panel_integration import produce, settle
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import batch, make_store


def context(app, pilot):
    return SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                           window=app._output_panel.history_window)


async def code(ctx, text="first = 1\nsecond = 2\n"):
    await produce(ctx, ctx.app.echo_user_message, "Synthetic code question")
    ctx.app.agent_running = True
    await produce(ctx, ctx.app.write_output, "```python\n" + text + "```\n")
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)
    return next(view for view in ctx.window.views.values()
                if view.descriptor["metadata"].get("projection_kind") == "code")


def toggle(view):
    return view.query_one(".history-code-toggle", Button)


async def press(ctx, view):
    entry_id = view.descriptor["entry_id"]
    button = toggle(view)
    button.focus()
    button.press()
    await settle(ctx)
    return ctx.window.views[entry_id]


@pytest_asyncio.fixture
async def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_REDUCED_MOTION", "1")
    monkeypatch.setenv("HERMES_TYPEWRITER", "0")
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        value = context(app, pilot)
        value.db = db
        yield value
    db.close()


@pytest.mark.asyncio
async def test_archive_code_controls_restore_hidden_source_without_duplicates(ctx):
    view = await code(ctx)
    assert str(toggle(view).label) == GLYPH_COLLAPSE
    view = await press(ctx, view)
    assert view.collapsed
    assert str(toggle(view).label) == GLYPH_EXPAND
    assert view.query_one(".history-code-controls").display
    assert not view.query(HistoricalSegment)
    view = await press(ctx, view)
    assert not view.collapsed
    assert "".join(s["text"] for s in view.segments) == "first = 1\nsecond = 2\n"
    assert len(view.query(".history-code-controls")) == 1


@pytest.mark.asyncio
async def test_collapsed_code_copy_includes_unloaded_source_without_display_marks(ctx, monkeypatch):
    text = "".join(f"value_{i} = {i}\n" for i in range(100))
    view = await press(ctx, await code(ctx, text))
    copied = Mock()
    monkeypatch.setattr(ctx.app._svc_theme, "copy_text_with_hint", copied)
    view.query_one(".history-copy", Button).press()
    await ctx.pilot.pause()
    await asyncio.gather(*(worker.wait() for worker in ctx.app.workers if worker.group == "history-copy"))
    copied.assert_called_once_with(text)
    assert view.collapsed


@pytest.mark.asyncio
async def test_archive_code_copy_failure_never_reports_success(ctx, monkeypatch):
    view = await code(ctx)
    copied = Mock(side_effect=OSError("Synthetic clipboard failure"))
    feedback = Mock()
    monkeypatch.setattr(ctx.app._svc_theme, "copy_text_with_hint", copied)
    monkeypatch.setattr(ctx.app, "_flash_hint", feedback)
    view.query_one(".history-copy", Button).press()
    await ctx.pilot.pause()
    await asyncio.gather(*(worker.wait() for worker in ctx.app.workers if worker.group == "history-copy"))
    assert copied.call_count == 1
    assert feedback.call_count == 1
    assert "unavailable" in feedback.call_args.args[0].lower()


@pytest.mark.asyncio
async def test_code_collapse_survives_unload_and_session_resume(ctx):
    view = await press(ctx, await code(ctx))
    entry = view.descriptor["entry_id"]
    ctx.app.screen.set_focus(None)
    assert await ctx.window._drop(entry, cache=False)
    await ctx.window.reconcile()
    assert ctx.window.views[entry].collapsed
    ctx.app.agent_running = False
    await settle(ctx)
    # Independent viewing captures must keep the saved choice and permit another choice.
    for collapsed in (True, False):
        app = make_app(ctx.db, ctx.service.store.session_id)
        async with app.run_test(size=(80, 24)) as pilot:
            await ready(app)
            resumed = context(app, pilot)
            view = resumed.window.views[entry]
            assert view.collapsed == collapsed
            if collapsed:
                view = await press(resumed, view)
                assert not view.collapsed


@pytest.mark.asyncio
async def test_rapid_code_toggles_preserve_the_last_user_choice(ctx, monkeypatch):
    view = await code(ctx)
    entry = view.descriptor["entry_id"]
    # Reopen through a second capture so writes must read committed descriptors.
    app = make_app(ctx.db, ctx.service.store.session_id)
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        resumed = context(app, pilot)
        view = resumed.window.views[entry]
        initial_revision = view.descriptor["current_revision"]
        started, release = threading.Event(), threading.Event()
        original = resumed.service.store.append_batch
        def delayed(*args):
            started.set()
            assert release.wait(5)
            return original(*args)
        monkeypatch.setattr(resumed.service.store, "append_batch", delayed)
        button = toggle(view)
        button.press()
        for _ in range(100):
            if started.is_set():
                break
            await asyncio.sleep(.01)
        try:
            assert started.is_set()
            view = resumed.window.views[entry]
            assert view.collapsed
            # Button.Pressed bypasses Button's visual active delay for a second activation.
            await view.on_button_pressed(Button.Pressed(toggle(view)))
            assert not view.collapsed
        finally:
            release.set()
        await settle(resumed)
        saved = resumed.service.store.lookup_entry(resumed.service.store.session_id, entry)
        assert saved["current_revision"] == initial_revision + 2
        assert saved["metadata"]["user_collapse_override"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["admission", "writer"])
async def test_code_override_write_failure_restores_saved_choice_without_source_loss(ctx, monkeypatch, caplog, failure):
    view = await code(ctx)
    entry = view.descriptor["entry_id"]
    original = ctx.service.store.lookup_entry(ctx.service.store.session_id, entry)
    owner = ctx.service if failure == "admission" else ctx.service.store
    method = "_submit" if failure == "admission" else "append_batch"
    original_method = getattr(owner, method)
    def fail(*args, **kwargs):
        records = args[0] if failure == "admission" else args[2]
        if any("user_collapse_override" in record.get("metadata", {}) for record in records):
            raise OSError("Synthetic override failure")
        return original_method(*args, **kwargs)
    monkeypatch.setattr(owner, method, fail)
    toggle(view).focus()
    with caplog.at_level(logging.ERROR):
        toggle(view).press()
        for _ in range(200):
            if ctx.service.failed and not ctx.service._ui_pending:
                break
            await asyncio.sleep(.01)
        await ctx.pilot.pause(.2)
    assert ctx.service.failed
    view = ctx.window.views[entry]
    assert not view.collapsed
    assert str(toggle(view).label) == GLYPH_COLLAPSE
    assert ctx.window.local_collapse.get(entry, False) is False
    assert ctx.app.focused is toggle(view)
    assert ctx.app.query("StorageFailure")
    saved = ctx.service.store.lookup_entry(ctx.service.store.session_id, entry)
    assert saved["current_revision"] == original["current_revision"]
    assert any(record.exc_info for record in caplog.records)
    assert "".join(s["text"] for s in view.segments) == "first = 1\nsecond = 2\n"
    monkeypatch.setattr(owner, method, original_method)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["", "first = 1\n", "first = 1\nsecond = 2\n"])
async def test_single_line_code_has_copy_without_collapse(ctx, text):
    """A trailing newline must not create a second logical code line."""
    view = await code(ctx, text)
    assert bool(view.query(".history-code-toggle")) == (len(text.splitlines()) > 1)
    assert len(view.query(".history-copy")) == 1


@pytest.mark.asyncio
async def test_unsealed_code_keeps_copy_without_premature_collapse(ctx):
    await produce(ctx, ctx.app.echo_user_message, "Synthetic question")
    ctx.app.agent_running = True
    await produce(ctx, ctx.app.write_output, "```python\nfirst = 1\nsecond = 2\n")
    await settle(ctx)
    view = next(v for v in ctx.window.views.values() if v.descriptor["metadata"].get("projection_kind") == "code")
    assert not view.query(".history-code-toggle")
    assert view.query(".history-copy")


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(80, 24), (160, 48)])
@pytest.mark.parametrize("skin", ["default", "mono"])
@pytest.mark.parametrize("accessible", [False, True])
async def test_compact_code_controls_keep_keyboard_focus_and_accessible_names(tmp_path, monkeypatch, size, skin, accessible):
    monkeypatch.setenv("HERMES_REDUCED_MOTION", "1")
    monkeypatch.setenv("HERMES_ACCESSIBLE", "1" if accessible else "0")
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id, skin=skin)
    async with app.run_test(size=size) as pilot:
        await ready(app)
        ctx = context(app, pilot)
        view = await code(ctx)
        copy = view.query_one(".history-copy", Button)
        button = toggle(view)
        assert str(copy.label) == ("[Copy]" if accessible else ICON_COPY)
        assert str(button.label) == ("[Collapse]" if accessible else GLYPH_COLLAPSE)
        assert copy.tooltip == "Copy code" and button.tooltip == "Collapse"
        row = view.query_one(".history-code-controls")
        assert row.size.height == copy.size.height == button.size.height == 1
        assert copy.region.y == button.region.y
        entry_id = view.descriptor["entry_id"]
        button.focus()
        await pilot.press("enter")
        await settle(ctx)
        view = ctx.window.views[entry_id]
        assert ctx.app.focused is toggle(view)
        assert str(toggle(view).label) == ("[Expand]" if accessible else GLYPH_EXPAND)
    db.close()


def seeded_code(text="first\nsecond\n", **updates):
    records = batch(text)
    records[0]["kind"] = "code"
    records[-1]["metadata"]["projection_kind"] = "code"
    records[-1]["segments"][0]["logical_rows"] = len(text.splitlines())
    records[-1].update(updates)
    return records


@pytest.mark.asyncio
@pytest.mark.parametrize("collapsed,unavailable,later", [(False, None, False), (True, None, False), (False, "Unavailable", False), (False, None, True)])
async def test_code_controls_reserve_every_mounted_widget_within_archive_limits(ctx, collapsed, unavailable, later):
    view = await code(ctx)
    descriptor = view.descriptor
    segments = tuple(dict(s, segment_seq=s["segment_seq"] + int(later)) for s in view.segments)
    candidate = HistoricalEntry(descriptor, segments, controller=ctx.window,
                                collapsed=collapsed, unavailable=unavailable)
    await ctx.app._output_panel.mount(candidate)
    try:
        assert projected_widget_count(descriptor, segments, collapsed=collapsed, unavailable=unavailable,
                                      controller=ctx.window) == 1 + len(list(candidate.walk_children()))
    finally:
        await candidate.remove()


@pytest.mark.asyncio
@pytest.mark.parametrize("unsupported", [False, True])
async def test_unavailable_code_keeps_diagnostics_without_collapse(ctx, unsupported):
    view = await code(ctx)
    descriptor = dict(view.descriptor, format_version=999 if unsupported else 1)
    candidate = HistoricalEntry(descriptor, (), controller=ctx.window,
                                unavailable=None if unsupported else "Unavailable")
    await ctx.app._output_panel.mount(candidate)
    assert not candidate.query(".history-code-toggle")
    assert candidate.query(".history-copy")
    await candidate.remove()


@pytest.mark.asyncio
async def test_sealed_interrupted_code_retains_reversible_collapse(ctx):
    view = await code(ctx)
    assert view.descriptor["sealed"]
    # An earlier interrupted capture uses the same eligibility rule.
    view.descriptor["capture_state"] = "interrupted"
    assert (await press(ctx, view)).collapsed


def test_resumed_code_override_cannot_change_content_or_cross_session_boundaries(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, seeded_code())
    before = store.lookup_entry(store.session_id, "entry")
    store.open_capture("viewing-capture")
    allowed = dict(record="revision", entry_id="entry", revision=2, inherit=True,
                   sealed=True, segments=[], metadata=dict(before["metadata"], user_collapse_override=True))
    for change in ({"metadata": dict(allowed["metadata"], title="Changed")},
                   {"sealed": False}, {"ranges": []}, {"segments": seeded_code()[-1]["segments"]},
                   {"record": "stage_revision"}, {"truncate_segments": 0}):
        with pytest.raises(sqlite3.IntegrityError):
            store.append_batch("viewing-capture", 1, [dict(allowed, **change)])
    store.append_batch("viewing-capture", 1, [allowed])
    after = store.lookup_entry(store.session_id, "entry")
    assert after["capture_id"] == before["capture_id"]
    assert after["metadata"]["user_collapse_override"] is True
    assert store.read_segments("entry", 2, None, 4096).records[0]["text"] == "first\nsecond\n"
    db.ensure_session("foreign-session", source="cli")
    foreign = store.for_session("foreign-session")
    foreign.open_capture("foreign-capture")
    with pytest.raises(sqlite3.IntegrityError):
        foreign.append_batch("foreign-capture", 1, [allowed])
    records = batch(entry="prose", source="prose-source", segment="prose-segment")
    store.append_batch("viewing-capture", 2, records)
    store.open_capture("third-capture")
    with pytest.raises(sqlite3.IntegrityError):
        store.append_batch("third-capture", 1, [dict(allowed, entry_id="prose")])
    db.close()


@pytest.mark.asyncio
async def test_inherited_code_keeps_copy_without_mutating_ancestor_history(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_REDUCED_MOTION", "1")
    db, store = make_store(tmp_path)
    receipt = store.append_batch("synthetic-capture", 1, seeded_code())
    db.transcript_compression_split(store.session_id, "synthetic-child", receipt["commit_seq"], source="cli")
    child = store.for_session("synthetic-child")
    before = child.lookup_entry(child.session_id, "entry")
    app = make_app(db, child.session_id)
    async with app.run_test(size=(80, 24)) as pilot:
        await ready(app)
        view = app._output_panel.history_window.views["entry"]
        assert not view.query(".history-code-toggle")
        copied, writes = Mock(), Mock()
        monkeypatch.setattr(app._svc_theme, "copy_text_with_hint", copied)
        monkeypatch.setattr(app._svc_transcript, "update_overrides", writes)
        view.query_one(".history-copy", Button).press()
        await pilot.pause()
        await asyncio.gather(*(worker.wait() for worker in app.workers if worker.group == "history-copy"))
        copied.assert_called_once_with("first\nsecond\n")
        writes.assert_not_called()
    assert child.lookup_entry(child.session_id, "entry") == before
    db.close()


def test_empty_sealing_segments_do_not_make_resumed_single_line_code_collapsible(tmp_path):
    """Archives written before ACC must exclude empty sealing segments from eligibility."""
    db, store = make_store(tmp_path)
    records = seeded_code("first\n")
    records[-1]["segments"].append(dict(segment_id="empty-seal", segment_seq=1, text="",
        logical_rows=1, continuation={}, annotations=[]))
    store.append_batch("synthetic-capture", 1, records)
    current = store.lookup_entry(store.session_id, "entry")
    historical = store.lookup_entry(store.session_id, "entry", revision=1)
    assert current["logical_rows"] == historical["logical_rows"] == 1
    assert current["segment_count"] == historical["segment_count"] == 2
    db.close()


@pytest.mark.asyncio
async def test_regression_copy_flash_1_completed_code_copy_flashes_entry(ctx, monkeypatch):
    """A user who copies code must see confirmation on the entry, as with the live code block."""
    view = await code(ctx)
    monkeypatch.setattr(ctx.app._svc_theme, "copy_text_with_hint", Mock())
    view.query_one(".history-copy", Button).press()
    await ctx.pilot.pause()
    await asyncio.gather(*(worker.wait() for worker in ctx.app.workers if worker.group == "history-copy"))
    assert view.has_class("--copy-flash")


@pytest.mark.asyncio
async def test_regression_copy_flash_1_failed_copy_does_not_flash(ctx, monkeypatch):
    """A failed copy must not show the success flash; it would hide the failure."""
    view = await code(ctx)
    monkeypatch.setattr(ctx.app._svc_theme, "copy_text_with_hint", Mock(side_effect=OSError("Synthetic")))
    monkeypatch.setattr(ctx.app, "_flash_hint", Mock())
    view.query_one(".history-copy", Button).press()
    await ctx.pilot.pause()
    await asyncio.gather(*(worker.wait() for worker in ctx.app.workers if worker.group == "history-copy"))
    assert not view.has_class("--copy-flash")
