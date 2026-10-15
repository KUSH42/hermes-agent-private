"""Raw CLI delivery preserves Markdown source and ordered archive boundaries."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock
import threading
import time

import pytest

import cli as cli_module
from agent.tool_call_identity import ToolCallIdentity
from hermes_cli.tui.services.io import IOService
from hermes_cli.tui.services.stream_ingress import StreamDeliveryError, StreamIngress
from hermes_cli.tui.transcript.policy import POLICY
from hermes_cli.tui.transcript.store import TranscriptStore
from hermes_state import SessionDB
from tests.cli.test_streaming_fixes import _make_stream_delta_cli
from tests.tui.test_transcript_capture import make_capture, entries, finish, drain

HEADING = "Long synthetic heading with final words\n=====\n"
TABLE = "Long synthetic name | Synthetic value\n--- | ---\nalpha | beta\n"
PARAGRAPHS = "First synthetic paragraph.\n\nSecond synthetic paragraph continues here.\n"
INLINE = "A **synthetic bold span** continues.\n"
STRUCTURES = ["```python\nprint('synthetic')\n```\n", "> Synthetic quotation\n", "1. Synthetic list item\n"]


def fragments(text):
    yield [text]
    for cut in range(1, len(text)):
        yield [text[:cut], text[cut:]]
    yield list(text)


def source_text(store, source):
    parts, cursor = [], 0
    while True:
        page = store.read_source(source, cursor, POLICY.read_page_bytes)
        parts.extend(row['text'] for row in page.records)
        if not page.has_more:
            return ''.join(parts)
        assert page.cursor != cursor
        cursor = page.cursor


def snapshot(history):
    rows = [row for row in entries(history) if row['kind'] != 'user']
    result = []
    for row in rows:
        parts, cursor = [], None
        while True:
            page = history.store.read_segments(row['entry_id'], row['current_revision'], cursor,
                                              POLICY.read_page_bytes)
            parts.extend(page.records)
            if not page.has_more:
                break
            assert page.cursor != cursor
            cursor = page.cursor
        result.append((row['metadata'].get('projection_kind', row['kind']),
                       [part['text'] for part in parts],
                       [part['annotations'] for part in parts]))
    return result


@pytest.fixture
def stream(tmp_path, monkeypatch):
    created = 0

    @contextmanager
    def capture(mode='delta', rich=True):
        nonlocal created
        directory = tmp_path / str(created)
        directory.mkdir()
        created += 1
        db, history = make_capture(directory)
        history.begin_turn('Synthetic question')
        app = history.app
        app._svc_transcript = history
        app._event_loop = SimpleNamespace(call_soon_threadsafe=lambda fn: None)
        app._svc_tools = SimpleNamespace(_pending_retry={})
        ingress = app._stream_ingress = StreamIngress(app)
        ingress.bind_turn()
        app.io = IOService(app)
        app.call_from_thread = lambda fn, *args, **kwargs: fn(*args, **kwargs)

        def open_tool_generation(*args, **kwargs):
            return ingress.submit_required(ingress.event('open_tool_generation', args, kwargs))

        def start_tool_call(*args, **kwargs):
            return ingress.submit_required(ingress.event('start_tool_call', args, kwargs))

        app.open_tool_generation = open_tool_generation
        app.start_tool_call = start_tool_call
        inst = _make_stream_delta_cli(show_reasoning=False)
        inst._collapser = cli_module._CumulativeCollapser(mode)
        inst._message_stream_active_s = 0
        inst._gen_state_lock = threading.Lock()
        inst._pending_gen_index = {}
        inst._pending_gen_identity = {}
        inst._gen_response_id = inst._last_closed_response_id = None
        inst._gen_boundary_pending = False
        inst._pending_edit_snapshots = {}
        inst._stream_start_times = {}
        inst._active_stream_tool_ids = set()
        printed = Mock()
        with monkeypatch.context() as patch:
            patch.setattr(cli_module, '_hermes_app', app)
            patch.setattr(cli_module, '_RICH_RESPONSE', rich)
            patch.setattr(cli_module, '_cprint', printed)
            try:
                yield SimpleNamespace(cli=inst, app=app, history=history, ingress=ingress,
                                      printed=printed, db=db, directory=directory)
            finally:
                assert ingress.close(time.monotonic() + 5)
                finish(db, history)

    return capture


def settle(ctx):
    assert ctx.ingress.drain(time.monotonic() + 5)
    assert ctx.ingress.failure is None
    drain(ctx.history)


def sources(ctx):
    settle(ctx)
    return [source_text(ctx.history.store, source) for source, info in ctx.history._sources.items()
            if info['source_type'] == 'assistant']


def check_case(stream, text, parts, rich=True):
    with stream(rich=rich) as reference:
        reference.history.write_assistant(text)
        reference.history.flush_assistant()
        expected = snapshot(reference.history)
    with stream(rich=rich) as ctx:
        for part in parts:
            ctx.cli._stream_delta(part)
        ctx.cli._flush_stream()
        assert sources(ctx) == [text]
        assert snapshot(ctx.history) == expected
        assert ctx.cli._stream_buf == '' and ctx.cli._stream_spec_stack == []
        ctx.cli._stream_block_buf.process_line.assert_not_called()
        ctx.cli._stream_code_hl.process_line.assert_not_called()
        ctx.printed.assert_not_called()
        return expected


class TestRawTextualSource:
    @pytest.mark.parametrize('underline', ['=====', '-----'])
    @pytest.mark.parametrize('rich', [True, False])
    def test_setext_heading_keeps_every_word_across_fragment_splits(self, stream, underline, rich):
        text = HEADING.replace('=====', underline)
        for parts in fragments(text):
            result = check_case(stream, text, parts, rich)
            assert len(result) == 1 and result[0][0] == 'prose'
            assert any(span['role'] == 'bold' for spans in result[0][2] for span in spans)
            assert 'Long synthetic heading with final words' in ''.join(result[0][1])

    @pytest.mark.parametrize('rich', [True, False])
    def test_loose_table_keeps_header_before_and_after_first_pipe(self, stream, rich):
        for parts in fragments(TABLE):
            result = check_case(stream, TABLE, parts, rich)
            assert len(result) == 3
            assert '─' in ''.join(result[1][1])
            assert 'Long synthetic name' in ''.join(result[0][1])
            assert 'alpha' in ''.join(result[2][1]) and 'beta' in ''.join(result[2][1])

    @pytest.mark.parametrize('rich', [True, False])
    def test_paragraph_order_survives_character_at_a_time_delivery(self, stream, rich):
        for parts in fragments(PARAGRAPHS):
            check_case(stream, PARAGRAPHS, parts, rich)

    @pytest.mark.parametrize('rich', [True, False])
    def test_inline_delimiters_reach_textual_parser_unchanged(self, stream, rich):
        for parts in fragments(INLINE):
            check_case(stream, INLINE, parts, rich)

    @pytest.mark.parametrize('text', STRUCTURES)
    @pytest.mark.parametrize('rich', [True, False])
    def test_structural_lines_match_unsplit_archive_classification(self, stream, text, rich):
        for parts in fragments(text):
            check_case(stream, text, parts, rich)

    @pytest.mark.parametrize('rich', [True, False])
    def test_textual_source_is_independent_of_classic_rich_flag(self, stream, rich):
        text = HEADING + '\n' + TABLE + '\n' + INLINE
        check_case(stream, text, list(text), rich)
        with stream(rich=rich) as ctx:
            ctx.cli._stream_delta('')
            ctx.cli._flush_stream()
            assert sources(ctx) == []
            ctx.cli._stream_delta('\n\nVisible synthetic text\n')
            ctx.cli._flush_stream()
            assert sources(ctx) == ['Visible synthetic text\n']

    def test_large_line_keeps_source_without_cli_retention(self, stream):
        text = 'x' * (cli_module._STREAM_BUF_MAX_CHARS + 1)
        with stream() as ctx:
            for start in range(0, len(text), 127):
                ctx.cli._stream_delta(text[start:start + 127])
                settle(ctx)
                assert ctx.cli._stream_buf == '' and ctx.cli._stream_spec_stack == []
            ctx.cli._flush_stream()
            assert sources(ctx) == [text]
            assert all(kind == 'prose' for kind, *_ in snapshot(ctx.history))
        # Check every large-line split at the real IO boundary without storing
        # a separate archive copy for each partition. The capture above checks
        # bounded persistence and parser fallback for this same source.
        with stream() as ctx:
            captured = []

            def collect(event):
                if event.kind == 'assistant':
                    captured.append(event.payload[0][0])

            ctx.ingress.submit_required = collect
            for cut in range(1, len(text)):
                ctx.cli._stream_delta(text[:cut])
                ctx.cli._stream_delta(text[cut:])
                assert ''.join(captured) == text
                captured.clear()
            for character in text:
                ctx.cli._stream_delta(character)
            assert ''.join(captured) == text
            assert ctx.cli._stream_buf == '' and ctx.cli._stream_spec_stack == []

    def test_unicode_fragments_preserve_archive_source(self, stream):
        text = 'Synthetic café e\u0301 👩\u200d💻 漢字\n'
        for parts in fragments(text):
            check_case(stream, text, parts)

    def test_required_admission_failure_cannot_replay_through_classic_output(self, stream, monkeypatch):
        with stream() as ctx:
            ctx.ingress.accepting = False
            submit = Mock(wraps=ctx.ingress.submit_required)
            monkeypatch.setattr(ctx.ingress, 'submit_required', submit)
            with pytest.raises(StreamDeliveryError):
                ctx.cli._stream_delta('Synthetic rejected content')
            submit.assert_called_once()
            ctx.printed.assert_not_called()
            assert sources(ctx) == []

    def test_inactive_textual_loop_keeps_classic_output_path(self, stream):
        with stream(rich=False) as ctx:
            ctx.app._event_loop = None
            ctx.cli._stream_box_opened = True
            ctx.cli._stream_delta('Synthetic classic line\n')
            ctx.printed.assert_called_once_with('Synthetic classic line')
            assert sources(ctx) == []


def boundary_sequence(ctx):
    inst = ctx.cli
    before, after = HEADING + '\n' + TABLE + '\nSynthetic partial prose', 'Synthetic later prose'
    if inst._collapser._mode == 'cumulative':
        for end in range(1, len(before) + 1):
            inst._stream_delta(before[:end])
    else:
        for character in before:
            inst._stream_delta(character)
    identity = ToolCallIdentity('synthetic-response', 'synthetic-call')
    inst._on_tool_gen_start(1, 'synthetic_tool', identity=identity)
    settle(ctx)
    mounts = dict(ctx.ingress.generation_mounts)
    inst._stream_delta(None)
    assert ctx.ingress.generation_mounts == mounts
    inst._on_tool_start('synthetic-call', 'synthetic_tool', {}, identity=identity)
    ctx.ingress.submit_required(ctx.ingress.event('complete_tool_call',
        ('synthetic-call', 'synthetic_tool', {}, 'Synthetic tool result'), {'is_error': False}))
    inst._stream_delta(after)
    inst._flush_stream()
    assert sources(ctx) == [before, after]
    rows = [row for row in entries(ctx.history) if row['kind'] != 'user']
    tool_index = next(i for i, row in enumerate(rows) if row['kind'] == 'tool')
    assert 0 < tool_index < len(rows) - 1
    assert rows[tool_index]['metadata']['mount_order_after'] == rows[tool_index - 1]['entry_id']
    assert inst._pending_gen_index == inst._pending_gen_identity == {}
    return rows


class TestOrderedStreamFlush:
    @pytest.mark.parametrize('text', [HEADING.rstrip('\n'), TABLE.rstrip('\n'),
                                     'Synthetic plain line', '```python\nprint(1)'])
    def test_final_flush_preserves_unterminated_source_once(self, stream, text):
        with stream() as ctx:
            for character in text:
                ctx.cli._stream_delta(character)
            ctx.cli._stream_delta(None)
            before = snapshot(ctx.history)
            assert sources(ctx) == [text]
            assert ctx.history._assistant_source is None
            ctx.cli._flush_stream()
            assert snapshot(ctx.history) == before
            assert sources(ctx) == [text]

    def test_repeated_flush_does_not_create_another_source(self, stream):
        with stream() as ctx:
            ctx.cli._stream_delta('Synthetic final text')
            ctx.cli._flush_stream()
            before = snapshot(ctx.history)
            for _ in range(3):
                ctx.cli._flush_stream()
            assert sources(ctx) == ['Synthetic final text']
            assert snapshot(ctx.history) == before

    def test_false_reasoning_tag_recovery_reaches_raw_source_before_flush(self, stream):
        with stream() as ctx:
            ctx.cli._stream_delta('<think>Recovered text')
            ctx.cli._stream_delta(None)
            assert sources(ctx) == ['Recovered text']
            ctx.printed.assert_not_called()

    def test_generation_flush_keeps_prose_before_tool_anchor(self, stream):
        with stream() as ctx:
            boundary_sequence(ctx)

    def test_intermediate_reset_keeps_order_two_generation_ownership(self, stream):
        with stream() as ctx:
            boundary_sequence(ctx)

    def test_cumulative_stream_and_flush_do_not_duplicate_source(self, stream):
        with stream(mode='cumulative') as ctx:
            boundary_sequence(ctx)

    @pytest.mark.parametrize('mode', ['delta', 'cumulative'])
    def test_cold_reload_keeps_complete_heading_table_and_tool_order(self, stream, mode):
        with stream(mode=mode) as ctx:
            rows = boundary_sequence(ctx)
            expected = snapshot(ctx.history)
            source_ids = [source for source, info in ctx.history._sources.items()
                          if info['source_type'] == 'assistant']
            expected_source = sources(ctx)
            db_path = ctx.directory / 'state.db'
            session = ctx.history.store.session_id
        db = SessionDB(db_path)
        try:
            store = TranscriptStore(db, session)
            reloaded = [row for row in store.page_entries(session, None, 'forward', 1000,
                        POLICY.read_page_bytes).records if row['kind'] != 'user']
            assert all(row['capture_state'] == 'complete' for row in reloaded)
            assert [{k: v for k, v in row.items() if k != 'capture_state'} for row in reloaded] == [
                {k: v for k, v in row.items() if k != 'capture_state'} for row in rows]
            assert [source_text(store, source) for source in source_ids] == expected_source
            actual = []
            for row in reloaded:
                segments = store.read_segments(row['entry_id'], row['current_revision'], None,
                                               POLICY.read_page_bytes)
                actual.append((row['metadata'].get('projection_kind', row['kind']),
                               [part['text'] for part in segments.records],
                               [part['annotations'] for part in segments.records]))
            assert actual == expected
        finally:
            db.close()

    def test_flush_admission_failure_cannot_print_or_retry(self, stream, monkeypatch):
        with stream() as ctx:
            ctx.ingress.accepting = False
            submit = Mock(wraps=ctx.ingress.submit_required)
            monkeypatch.setattr(ctx.ingress, 'submit_required', submit)
            with pytest.raises(StreamDeliveryError):
                ctx.cli._flush_stream()
            submit.assert_called_once()
            ctx.printed.assert_not_called()
