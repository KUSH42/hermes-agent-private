"""Startup output must survive archive capture, first-turn admission, and retry."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
from types import SimpleNamespace

import pytest
from textual.widgets import Button

from hermes_cli.tui.services.stream_ingress import StreamDeliveryError
from hermes_cli.tui.transcript.snapshot import CopySnapshot, snapshot_text
from tests.tui.test_transcript_rollout import make_app, ready
from tests.tui.test_transcript_store import make_store
from tests.tui.test_transcript_panel_integration import produce, settle


def context(app, pilot):
    return SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                           window=app._output_panel.history_window)


def screen_text(app):
    return '\n'.join(strip.text for strip in app.screen._compositor.render_strips())


async def startup(ctx):
    await produce(ctx, ctx.app.write_output, 'Synthetic startup line\n')
    await produce(ctx, ctx.app.flush_output)
    await settle(ctx)


async def archive_text(service, entry_id):
    snapshot = CopySnapshot.freeze(service, (entry_id,), source_copy=True)
    return ''.join([part async for part in snapshot_text(service, snapshot)])


def entries(service):
    return service.store.page_entries(service.store.session_id, None, 'forward',
                                     32, service.policy.read_page_bytes).records


@pytest.mark.asyncio
async def test_ptc_1_startup_line_before_first_turn_is_archived_and_visible(tmp_path, monkeypatch):
    """Early console output must reach durable storage and the screen."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(app)
        assert app._svc_transcript.capture_started
        await startup(context(app, pilot))
        rows = entries(app._svc_transcript)
        assert [row['kind'] for row in rows] == ['status']
        assert 'Synthetic startup line' in await archive_text(app._svc_transcript, rows[0]['entry_id'])
        assert 'Synthetic startup line' in screen_text(app)
    db.close()


@pytest.mark.asyncio
async def test_ptc_1_first_user_turn_follows_startup_status_entry(tmp_path, monkeypatch):
    """One producer thread must retain admission order across the first user turn."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(app)
        ctx = context(app, pilot)
        app._output_panel.new_message('', show_header=False)
        await settle(ctx)
        with ThreadPoolExecutor(max_workers=1) as pool:
            async def write(text):
                def emit():
                    app.write_output(text)
                    app.flush_output()
                await asyncio.get_running_loop().run_in_executor(pool, emit)
            await write('Synthetic startup line\n')
            await settle(ctx)
            await produce(ctx, app.echo_user_message, 'Synthetic question')
            app.agent_running = True
            await settle(ctx)
            await write('Synthetic answer\n')
            await settle(ctx)
        rows = entries(ctx.service)
        assert [row['kind'] for row in rows] == ['status', 'user', 'prose']
        app.agent_running = False
        await settle(ctx)
        text = screen_text(app)
        assert text.index('Synthetic startup line') < text.index('Synthetic question') < text.index('Synthetic answer')
    db.close()


@pytest.mark.asyncio
async def test_ptc_1_startup_lines_survive_cold_reload(tmp_path, monkeypatch):
    """Archived startup output must remain visible after reopening the session."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(app)
        await startup(context(app, pilot))
        await produce(context(app, pilot), app.echo_user_message, 'Synthetic question')
        await produce(context(app, pilot), app.write_output, 'Synthetic answer\n')
        await produce(context(app, pilot), app.flush_output)
        await settle(context(app, pilot))
    app = make_app(db, store.session_id)
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(app)
        await pilot.pause()
        assert 'Synthetic startup line' in screen_text(app)
    db.close()


async def failed_start(app, pilot):
    for _ in range(100):
        if app._output_panel.query('#history-retry'):
            return
        await asyncio.sleep(.01)
    raise AssertionError('Storage failure must expose Retry')


@pytest.mark.asyncio
async def test_ptc_1_retry_after_failed_preflight_starts_capture(tmp_path, monkeypatch):
    """Retry must clear the failure latch so later startup output can be admitted."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    app.cli.preflight_output_history.side_effect = [OSError('Synthetic storage failure'), (db, store.session_id)]
    async with app.run_test(size=(120, 40)) as pilot:
        await failed_start(app, pilot)
        app.query_one('#history-retry', Button).press()
        await pilot.pause()
        await ready(app)
        assert app._svc_transcript.capture_started
        assert app._stream_ingress.failure is None
        assert app._stream_ingress.accepting
        await startup(context(app, pilot))
        assert entries(app._svc_transcript)[0]['kind'] == 'status'
        assert 'Synthetic startup line' in screen_text(app)
    db.close()


@pytest.mark.asyncio
async def test_ptc_1_busy_ingress_latch_fails_preflight_and_second_retry_starts_capture(tmp_path, monkeypatch, caplog):
    """A busy failure latch must keep Retry available without starting partial capture."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    app.cli.preflight_output_history.side_effect = [OSError('Synthetic storage failure'), (db, store.session_id)]
    async with app.run_test(size=(120, 40)) as pilot:
        await failed_start(app, pilot)
        ingress = app._stream_ingress
        original = getattr(ingress, 'clear_preflight_failure', lambda: None)
        calls = 0
        def clear():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise StreamDeliveryError('Synthetic busy latch')
            original()
        monkeypatch.setattr(ingress, 'clear_preflight_failure', clear, raising=False)
        caplog.clear()
        with caplog.at_level(logging.ERROR):
            app.query_one('#history-retry', Button).press()
            await pilot.pause()
        assert not app._svc_transcript.capture_started
        assert app._svc_transcript.writer is None
        assert sum('Archive startup preflight failed' in record.message for record in caplog.records) == 1
        app.query_one('#history-retry', Button).press()
        await pilot.pause()
        await ready(app)
        assert app._svc_transcript.capture_started
        await startup(context(app, pilot))
        assert entries(app._svc_transcript)[0]['kind'] == 'status'
        assert 'Synthetic startup line' in screen_text(app)
    db.close()


@pytest.mark.asyncio
async def test_ptc_2_output_before_capture_logs_warning_and_is_not_queued(tmp_path, caplog):
    """Output lost before capture must leave an exact byte-count warning."""
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    app.cli.preflight_output_history.side_effect = OSError('Synthetic storage failure')
    async with app.run_test(size=(120, 40)) as pilot:
        await failed_start(app, pilot)
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            await produce(context(app, pilot), app.write_output, 'x\n')
            await pilot.pause()
        assert [record.message for record in caplog.records if 'Output dropped before archive capture started' in record.message] == [
            'Output dropped before archive capture started: 2 bytes']
        assert app._output_queue.qsize() == 0
    db.close()


@pytest.mark.asyncio
async def test_startup_paragraphs_stay_status_so_first_response_follows_user(tmp_path, monkeypatch):
    """Parser-created startup entries must not move the first response above its user."""
    monkeypatch.setenv('HERMES_REDUCED_MOTION', '1')
    db, store = make_store(tmp_path)
    app = make_app(db, store.session_id)
    async with app.run_test(size=(120, 40)) as pilot:
        await ready(app)
        ctx = context(app, pilot)
        await produce(ctx, app.write_output, 'Synthetic prelude\n\nSynthetic startup line\n\n')
        await produce(ctx, app.flush_output)
        await settle(ctx)
        assert [row['kind'] for row in entries(ctx.service)] == ['status', 'status']
        await produce(ctx, app.echo_user_message, 'Synthetic question')
        app.agent_running = True
        await settle(ctx)
        await produce(ctx, app.write_output, 'Synthetic answer\n')
        await produce(ctx, app.flush_output)
        await settle(ctx)
        text = screen_text(app)
        assert text.index('Synthetic startup line') < text.index('Synthetic question') < text.index('Synthetic answer')
    db.close()
