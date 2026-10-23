"""Observe fallback so formatted output cannot silently become plain text."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO), str(REPO / 'specs/session-presentation-verification/rendering')]

from run import limits, timestamp


def archive(store):
    """Freeze all selected descriptors and segments without changing projections."""
    from hermes_cli.tui.transcript.policy import POLICY
    from hermes_cli.tui.transcript.store import Page

    rows, cursor = [], None
    while True:
        page = store.page_entries(store.session_id, cursor, 'forward', 100,
                                  POLICY.read_page_bytes)
        assert page.status == Page().status, page.status
        for descriptor in page.records:
            segments, segment_cursor = [], None
            while True:
                body = store.read_segments(descriptor['entry_id'], descriptor['current_revision'],
                                           segment_cursor, POLICY.read_page_bytes)
                assert body.status == Page().status, body.status
                segments.extend(body.records)
                if not body.has_more:
                    break
                segment_cursor = body.cursor
            # Closing the first app changes capture_state from open to complete.
            # Capture lifecycle is outside immutable projection comparison.
            rows.append(({key: value for key, value in descriptor.items()
                          if key != 'capture_state'}, segments))
        if not page.has_more:
            return rows
        cursor = page.cursor


async def presentation(app, pilot, frozen):
    """Check mounted styling and notices, rather than treating saved text as paint."""
    from textual.widgets import Static
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from hermes_cli.tui.transcript.replay import HistoricalSegment

    visits = []
    for descriptor, body in frozen:
        formatted = any(segment.get('annotations') for segment in body)
        code = any(segment.get('continuation', {}).get('language') == 'python' for segment in body)
        fallback = any(segment.get('continuation', {}).get('formatting_fallback') for segment in body)
        if not (formatted or code or fallback):
            continue
        result = await app._svc_transcript.reveal(
            ArchiveLocator(descriptor['source_session_id'], descriptor['entry_id']))
        assert result.status == 'revealed', result.status
        await pilot.pause(.1)
        widgets = [widget for widget in app.query(HistoricalSegment)
                   if widget._history_segment['entry_id'] == descriptor['entry_id']]
        assert widgets, 'Requested archive body is not mounted'
        segments = [widget._history_segment for widget in widgets]
        assert not formatted or any(segment.get('annotations') for segment in segments)
        assert not code or any(segment.get('continuation', {}).get('language') == 'python'
                               for segment in segments)
        notices = [widget for widget in app.query(Static)
                   if 'Formatting fallback' in str(widget.content)]
        assert not fallback or notices, 'Explicit fallback notice is missing'
        if not any(s.get('continuation', {}).get('formatting_fallback') for _, b in frozen for s in b):
            assert not notices, 'Ordinary output shows a fallback notice'
        # Render the revealed body's first rows through the production painter.
        strips = [widget.render_line(0) for widget in widgets]
        assert any(strip.text.strip() for strip in strips), 'Archive paint is empty'
        if formatted:
            assert any(segment.style and segment.style.bold
                       for strip in strips for segment in strip), 'Bold annotation is not painted'
        if code:
            colors = {segment.style.color for strip in strips for segment in strip
                      if segment.text.strip() and segment.style and segment.style.color}
            assert len(colors) > 1, 'Python paint has no distinct syntax colors'
        visits.append(dict(reasoning=descriptor['metadata'].get('channel') == 'reasoning',
                           formatted=formatted, python=code, fallback=fallback,
                           mounted_segments=len(widgets), notices=len(notices)))
    assert any(visit['formatted'] for visit in visits)
    assert any(visit['python'] for visit in visits)
    return visits


async def observe(directory, size, oversized):
    from hermes_cli.tui.transcript.parser import ArchiveParser
    from hermes_cli.tui.transcript.policy import POLICY
    from hermes_cli.tui.transcript.snapshot import snapshot_text
    from tests.tui.test_session_rendering import source_snapshot
    from tests.tui.test_transcript_panel_integration import produce, settle
    from tests.tui.test_transcript_rollout import make_app, ready
    from tests.tui.test_transcript_store import make_store

    db, store = make_store(directory)
    events = []
    original = ArchiveParser._enter_plain_fallback

    def entered(parser):
        events.append(dict(reasoning=parser.reasoning,
                           retained_bytes=parser._continuation_size(),
                           bound_bytes=parser.policy.descriptor_metadata_bytes // 2,
                           pending_bytes=len(parser._pending_source.encode('utf-8')),
                           active_code=parser._active_block is not None))
        return original(parser)

    opening = '**Synthetic opening**\n'
    code = '```python\nvalue = 1\nprint(value)\n```\n'
    chunks = [opening, code]
    if oversized:
        chunks.append('x' * (POLICY.descriptor_metadata_bytes + 512) + '\n')
    chunks.append('**Synthetic recovery**\n')
    expected = ''.join(chunks)
    try:
        with patch.object(ArchiveParser, '_enter_plain_fallback', entered):
            app = make_app(db, store.session_id)
            async with app.run_test(size=size) as pilot:
                await ready(app)
                ctx = SimpleNamespace(app=app, pilot=pilot, service=app._svc_transcript,
                                      window=app._output_panel.history_window)
                await produce(ctx, app.echo_user_message, 'Synthetic fallback observation')
                app.agent_running = True
                await settle(ctx)
                await produce(ctx, app.open_reasoning)
                await settle(ctx)
                source = ctx.service._reasoning_source
                root = ctx.service._parsers[source].initial_entry
                for chunk in chunks:
                    await produce(ctx, app.append_reasoning, chunk)
                await produce(ctx, app.close_reasoning)
                assistant_chunks = (opening, code, '**Synthetic assistant ending**\n')
                for chunk in assistant_chunks:
                    await produce(ctx, app.write_output, chunk)
                await settle(ctx)
                assistant_source = ctx.service._assistant_source
                await produce(ctx, app.flush_output)
                await settle(ctx)
                app.finalize_response_metrics(1.0, 1.0)
                await settle(ctx)
                await ctx.service.return_to_live()
                await pilot.pause(.2)
                frozen = archive(ctx.service.store)
                assistant_bytes = ''.join(assistant_chunks)
                assert ''.join(row['text'] for row in ctx.service.store.read_source(
                    assistant_source, 0, POLICY.read_page_bytes).records) == assistant_bytes
                segments = [segment for _, body in frozen for segment in body]
                marked = [segment for segment in segments
                          if segment.get('continuation', {}).get('formatting_fallback')]
                assert bool(events) == bool(marked) == oversized
                assert all(event['retained_bytes'] >= event['bound_bytes'] for event in events)
                assert all(event['reasoning'] and not event['active_code'] for event in events)
                recovery = [segment for segment in segments
                            if 'Synthetic recovery' in segment['text']]
                assert recovery and all(segment.get('annotations') for segment in recovery)
                assert not any(segment.get('continuation', {}).get('formatting_fallback')
                               for segment in recovery)
                snapshot = source_snapshot(ctx.service, root)
                copied = ''.join([text async for text in snapshot_text(ctx.service, snapshot)])
                assert copied == expected, 'Live reasoning copy differs from producer bytes'
                live = await presentation(app, pilot, frozen)

            resumed = make_app(db, store.session_id)
            async with resumed.run_test(size=size) as pilot:
                await ready(resumed)
                await pilot.pause(.2)
                assert archive(resumed._svc_transcript.store) == frozen
                assert ''.join(row['text'] for row in resumed._svc_transcript.store.read_source(
                    assistant_source, 0, POLICY.read_page_bytes).records) == assistant_bytes
                assert len(resumed._output_panel.history_window.reasoning.regions) == 1
                snapshot = source_snapshot(resumed._svc_transcript, root)
                copied = ''.join([text async for text in snapshot_text(resumed._svc_transcript, snapshot)])
                assert copied == expected, 'Resumed copy differs from producer bytes'
                replay = await presentation(resumed, pilot, frozen)
                assert archive(resumed._svc_transcript.store) == frozen
        return dict(size=list(size), oversized=oversized, passed=True, events=events,
                    fallback_segments=len(marked), source_bytes=len(expected.encode('utf-8')),
                    complete_copy=True, assistant_source=True, immutable_resume=True, prose_recovery=True,
                    live=live, resumed=replay)
    finally:
        db.close()


async def run_cases(directory, record, output):
    for size in ((80, 24), (160, 48)):
        for oversized in (False, True):
            case = directory / f'{size[0]}x{size[1]}-{int(oversized)}'
            case.mkdir()
            record['cases'].append(await observe(case, size, oversized))
            output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
            print(f'{case.name}: passed', flush=True)


def main():
    output = Path(sys.argv[1]).resolve()
    resources, boundary = limits()
    sources = [str(Path(__file__).resolve().relative_to(REPO)),
               'specs/session-presentation-verification/rendering/run.py',
               'tests/tui/test_session_rendering.py', 'tests/tui/test_transcript_rollout.py',
               'tests/tui/test_transcript_store.py', 'tests/tui/test_transcript_panel_integration.py',
               'hermes_cli/tui/services/transcript.py', 'hermes_state.py',
               *(f'hermes_cli/tui/transcript/{name}.py' for name in
                 ('parser', 'policy', 'replay', 'regions', 'window', 'store', 'snapshot'))]

    def hashes():
        return {name: hashlib.sha256((REPO / name).read_bytes()).hexdigest() for name in sources}

    record = dict(started_at=timestamp(), limits=resources, cases=[], source_hashes=hashes(),
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip())
    try:
        with tempfile.TemporaryDirectory(prefix='hermes-fallback-') as temporary:
            with patch.dict(os.environ, HERMES_HOME=temporary, HERMES_REDUCED_MOTION='1'):
                asyncio.run(run_cases(Path(temporary), record, output))
        record['source_hashes_after'] = hashes()
        assert record['source_hashes_after'] == record['source_hashes']
        record['passed'] = True
    finally:
        record.update(ended_at=timestamp(), memory_events=(boundary / 'memory.events').read_text())
        output.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
