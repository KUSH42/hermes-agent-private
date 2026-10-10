"""Complete archive copies preserve frozen content and clipboard ownership."""
from types import SimpleNamespace
import asyncio

import pytest

from hermes_cli.tui.transcript.copy import copy_archive
from hermes_cli.tui.transcript.resources import ResidentLedger, COPY_CAPACITY_TEXT
from hermes_cli.tui.transcript.policy import POLICY
from tests.tui.test_transcript_store import make_store, batch


def environment(store):
    clipboard, hints = [], []
    service = SimpleNamespace(store=store, ledger=ResidentLedger(store.policy),
                              generation=0, closed=False)
    app = SimpleNamespace(_svc_theme=SimpleNamespace(copy_text_with_hint=clipboard.append),
                          _flash_hint=lambda text, *args: hints.append(text))
    return app, service, clipboard, hints


@pytest.mark.asyncio
async def test_archive_copy_preserves_invocation_and_html_formats(tmp_path):
    """Moving copies to archive reads must preserve their requested format."""
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("<synthetic> & output"))
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0, prefix="synthetic invocation\n")
    await copy_archive(app, service, 0, as_html=True)
    assert clipboard == ["synthetic invocation\n<synthetic> & output", "<pre>&lt;synthetic&gt; &amp; output</pre>"]
    assert not hints
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


@pytest.mark.asyncio
async def test_copy_all_includes_unmounted_archive_projections_in_order(tmp_path):
    db, store = make_store(tmp_path)
    for index in range(3):
        store.append_batch("synthetic-capture", index + 1,
                           batch(f"part-{index}", f"e{index}", f"s{index}", f"p{index}"))
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0)
    assert clipboard == ["part-0\npart-1\npart-2"] and not hints
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


@pytest.mark.asyncio
async def test_revision_change_cannot_replace_a_frozen_copy(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("old source"))
    original = store.freeze_copy_plan
    def freeze(*args, **kwargs):
        plan = original(*args, **kwargs)
        store.append_batch("synthetic-capture", 2,
                           batch("new source", segment="changed", revision=True))
        return plan
    store.freeze_copy_plan = freeze
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0)
    assert clipboard == ["old source"] and not hints
    assert service.ledger.payload_bytes == 0
    db.close()


@pytest.mark.asyncio
async def test_session_switch_keeps_clipboard_unchanged_and_releases_copy(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    app, service, clipboard, hints = environment(store)
    original = store.read_segments
    def read(*args):
        page = original(*args)
        service.generation += 1
        return page
    store.read_segments = read
    await copy_archive(app, service, 0)
    assert clipboard == [] and not hints
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


@pytest.mark.asyncio
async def test_copy_pressure_preserves_clipboard_instead_of_partial_content(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    app, service, clipboard, hints = environment(store)
    occupied = service.ledger.reserve("visible", POLICY.resident_payload_bytes - 100)
    await copy_archive(app, service, 0)
    assert clipboard == [] and hints == [COPY_CAPACITY_TEXT]
    assert service.ledger.payload_bytes == occupied.payload_bytes
    occupied.release()
    db.close()


@pytest.mark.asyncio
async def test_failed_copy_preserves_clipboard_and_exposes_retry(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    app, service, clipboard, hints = environment(store)
    def failure(*args):
        raise OSError("synthetic failure")
    store.read_segments = failure
    await copy_archive(app, service, 0)
    assert clipboard == [] and hints == ["History unavailable · Retry"]
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


def test_large_completion_retains_kind_without_full_classifier_or_renderer():
    from hermes_cli.tui.tool_panel._completion import _ToolPanelCompletionMixin
    from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind
    from hermes_cli.tui.transcript.resources import PAGED_CAPTION
    class Panel(_ToolPanelCompletionMixin):
        def _maybe_swap_renderer(self, *args):
            pytest.fail("Large completion must preserve paged presentation")
    panel = Panel()
    classification = ClassificationResult(ResultKind.JSON, 0.9)
    panel._view_state = SimpleNamespace(kind=classification)
    panel._block = SimpleNamespace(_history_paged_output=True)
    panel._update_kind_from_classifier(100000)
    assert panel._view_state.kind is classification
    assert panel.border_subtitle == PAGED_CAPTION
    panel._view_state.kind = None
    panel._update_kind_from_classifier(100000)
    assert panel._view_state.kind.kind == ResultKind.TEXT
    assert panel._view_state.kind.confidence == 0


@pytest.mark.asyncio
async def test_cancelled_copy_keeps_capacity_until_worker_releases_result(tmp_path):
    import threading
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    app, service, clipboard, hints = environment(store)
    started, finish = threading.Event(), threading.Event()
    original = store.read_segments
    def read(*args):
        started.set()
        assert finish.wait(5)
        return original(*args)
    store.read_segments = read
    task = asyncio.create_task(copy_archive(app, service, 0))
    while not started.is_set():
        await asyncio.sleep(0)
    task.cancel()
    await asyncio.sleep(0)
    assert service.ledger.payload_bytes > 0
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert clipboard == [] and not hints
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


@pytest.mark.asyncio
async def test_code_copy_excludes_fences_and_other_projection_kinds(tmp_path):
    db, store = make_store(tmp_path)
    prose = batch("outside code", "prose", "prose-source", "prose-segment")
    code = batch("value = 1", "code", "code-source", "code-segment")
    code[-1]["metadata"]["projection_kind"] = "code"
    store.append_batch("synthetic-capture", 1, prose)
    store.append_batch("synthetic-capture", 2, code)
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0, ("prose", "code"), code_only=True)
    assert clipboard == ["value = 1"] and not hints
    assert service.ledger.payload_bytes == 0
    db.close()


@pytest.mark.asyncio
async def test_tool_copy_uses_frozen_selected_source_instead_of_display_projection(tmp_path):
    db, store = make_store(tmp_path)
    records = batch("raw selected source")
    records[0]["kind"] = "tool"
    records[-1]["segments"][0]["text"] = "rendered projection"
    records.append(dict(record="projected", source_id="source", entry_id="entry",
                        end_byte=len("raw selected source".encode())))
    store.append_batch("synthetic-capture", 1, records)
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0, ("entry",))
    assert clipboard == ["raw selected source"] and not hints
    await copy_archive(app, service, 0)
    assert clipboard[-1] == "rendered projection"
    assert service.ledger.payload_bytes == 0
    db.close()


def loaded_search_environment(ledger):
    from textual.css.query import NoMatches
    hints = []
    def absent(*args):
        raise NoMatches("synthetic unmounted input")
    overlay = SimpleNamespace(
        release_history_search=lambda: None, _max_results=2, query_one=absent,
        app=SimpleNamespace(_flash_hint=lambda text, *args: hints.append(text)))
    def view(entry, kind, text, **metadata):
        return SimpleNamespace(descriptor=dict(entry_id=entry, entry_seq=1, kind=kind,
                                              metadata=metadata),
                               segments=[dict(text=text, source_ranges=[dict(source_id="source", start_byte=4)])])
    panel = SimpleNamespace(_history_window=SimpleNamespace(views={
        "prose": view("prose", "prose", "visible prose"),
        "code": view("code", "prose", "hidden code", projection_kind="code"),
        "thought": view("thought", "prose", "hidden reasoning", channel="reasoning")}))
    return overlay, panel, SimpleNamespace(ledger=ledger), hints


def test_loaded_search_excludes_code_reasoning_and_stores_source_locator():
    from hermes_cli.tui.widgets.overlays import HistorySearchOverlay
    ledger = ResidentLedger()
    overlay, panel, service, hints = loaded_search_environment(ledger)
    HistorySearchOverlay._build_loaded_index(overlay, panel, service)
    assert [entry.search_text for entry in overlay._index] == ["visible prose"]
    assert overlay._index[0].locator == ("prose", "source", 4)
    assert ledger.payload_bytes > 0 and ledger.widgets == 2
    assert hints == []
    overlay._history_search_reservation.release()


def test_loaded_search_pressure_rejects_snapshot_instead_of_partial_index():
    from hermes_cli.tui.widgets.overlays import HistorySearchOverlay
    from hermes_cli.tui.transcript.resources import CAPACITY_TEXT
    ledger = ResidentLedger()
    occupied = ledger.reserve("visible", POLICY.resident_payload_bytes)
    overlay, panel, service, hints = loaded_search_environment(ledger)
    HistorySearchOverlay._build_loaded_index(overlay, panel, service)
    assert overlay._history_capacity_failed
    assert not hasattr(overlay, "_index")
    assert hints == [CAPACITY_TEXT]
    occupied.release()


@pytest.mark.asyncio
async def test_copy_failure_retry_control_uses_new_snapshot_without_old_payload(tmp_path):
    from textual.app import App, ComposeResult
    from textual.containers import Vertical
    from hermes_cli.tui.transcript.copy import CopyRetry, clear_copy_retry
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("before err"))
    app_values, service, clipboard, hints = environment(store)
    class RetryApp(App):
        def compose(self) -> ComposeResult:
            yield Vertical(id="output")
        def on_mount(self):
            self._output_panel = self.query_one("#output", Vertical)
        def _flash_hint(self, text, *args):
            hints.append(text)
    app = RetryApp()
    app._svc_theme = app_values._svc_theme
    original = store.read_segments
    def fail(*args):
        raise OSError("synthetic retry failure")
    store.read_segments = fail
    async with app.run_test() as pilot:
        await copy_archive(app, service, 0, ("entry",))
        control = app.query_one(CopyRetry)
        assert control.entries == ("entry",)
        assert not hasattr(control, "plan") and not hasattr(control, "payload")
        assert service.ledger.widgets == 1
        assert clipboard == []
        store.read_segments = original
        store.append_batch("synthetic-capture", 2,
                           batch("after fail", segment="retry-revision", revision=True))
        await pilot.click("#history-copy-retry")
        await pilot.pause()
        assert clipboard == ["after fail"]
        assert service.ledger.widgets == service.ledger.payload_bytes == 0
        await clear_copy_retry(service)
    db.close()


@pytest.mark.asyncio
async def test_copy_html_preserves_complete_source_and_escapes_markup(tmp_path):
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch('<synthetic> & "quoted"'))
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0, prefix="header\n", as_html=True)
    assert clipboard == ['<pre>header\n&lt;synthetic&gt; &amp; &quot;quoted&quot;</pre>']
    assert not hints and service.ledger.payload_bytes == 0
    db.close()


@pytest.mark.asyncio
async def test_turn_copy_reads_all_accepted_entries_without_retaining_turn_map(tmp_path):
    db, store = make_store(tmp_path)
    for number, turn in enumerate(("synthetic-turn", "other-turn", "synthetic-turn"), 1):
        records = batch(str(number), f"entry-{number}", f"source-{number}", f"segment-{number}")
        records[0]["turn_id"] = turn
        store.append_batch("synthetic-capture", number, records)
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0, turn_id="synthetic-turn")
    assert clipboard == ["1\n3"] and not hints
    assert service.ledger.payload_bytes == 0
    db.close()


@pytest.mark.asyncio
async def test_search_close_releases_copies_without_removing_reopened_results():
    from textual.app import App, ComposeResult
    from textual.containers import VerticalScroll
    from hermes_cli.tui.widgets.overlays import HistorySearchOverlay, _TurnEntry, _SearchResult, TurnResultItem
    ledger = ResidentLedger()
    overlay = HistorySearchOverlay()
    class SearchApp(App):
        def compose(self) -> ComposeResult:
            yield overlay
    async with SearchApp().run_test() as pilot:
        entry = _TurnEntry(None, 1, "synthetic", "", "synthetic", "synthetic")
        result = _SearchResult(entry, (), 0)
        row = overlay.query_one("#history-result-list", VerticalScroll)
        old = TurnResultItem(result)
        await row.mount(old)
        reservation = ledger.reserve("snapshot", 100, widgets=1)
        overlay._history_search_reservation = reservation
        overlay._index = [entry]
        overlay._current_results = [result]
        overlay.release_history_search()
        new = TurnResultItem(result)
        await row.mount(new)
        await pilot.pause()
        assert old not in row.children and new in row.children
        assert overlay._index == [] and overlay._current_results == []
        assert reservation.released and ledger.payload_bytes == 0


@pytest.mark.asyncio
async def test_response_copy_preserves_prose_scope_across_mixed_turn_entries(tmp_path):
    db, store = make_store(tmp_path)
    cases = (
        ("assistant prose", "prose", "prose", None, "synthetic-turn", None),
        ("user text", "user", None, None, "synthetic-turn", None),
        ("tool output", "tool", "prose", None, "synthetic-turn", None),
        ("code output", "prose", "code", None, "synthetic-turn", None),
        ("reasoning", "prose", "prose", "reasoning", "synthetic-turn", None),
        ("other turn", "prose", "prose", None, "other-turn", None),
        ("tool child", "prose", "prose", None, "synthetic-turn", "entry-3"),
        ("assistant tail", "prose", "prose", None, "synthetic-turn", None),
    )
    for number, (text, kind, projection, channel, turn, parent) in enumerate(cases, 1):
        records = batch(text, f"entry-{number}", f"source-{number}", f"segment-{number}")
        records[0].update(kind=kind, turn_id=turn, parent_entry_id=parent)
        records[-1]["metadata"].update(projection_kind=projection, channel=channel)
        store.append_batch("synthetic-capture", number, records)
    app, service, clipboard, hints = environment(store)
    await copy_archive(app, service, 0, turn_id="synthetic-turn")
    assert clipboard == ["assistant prose\nassistant tail"] and not hints
    await copy_archive(app, service, 0)
    assert clipboard[-1] == "\n".join(case[0] for case in cases)
    assert service.ledger.payload_bytes == 0
    db.close()


def test_search_query_pressure_rejects_casefold_before_allocating_match_copies(monkeypatch):
    from hermes_cli.tui.widgets import overlays
    from hermes_cli.tui.transcript.resources import CAPACITY_TEXT
    ledger = ResidentLedger()
    occupied = ledger.reserve("visible", POLICY.resident_payload_bytes)
    hints = []
    owner = SimpleNamespace(enabled=True, ledger=ledger)
    overlay = SimpleNamespace(_max_results=2, _index=[], _current_results=["previous"],
        app=SimpleNamespace(_svc_transcript=owner,
                            _flash_hint=lambda text, *args: hints.append(text)))
    def matching(*args, **kwargs):
        pytest.fail("Query casefold must not run beyond resident capacity")
    monkeypatch.setattr(overlays, "_substring_search", matching)
    overlays.HistorySearchOverlay._render_results(overlay, "synthetic query")
    assert hints == [CAPACITY_TEXT] and overlay._current_results == ["previous"]
    occupied.release()


@pytest.mark.asyncio
async def test_cancelled_failed_worker_cannot_create_retry_in_a_new_session(tmp_path):
    import threading
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch())
    app, service, clipboard, hints = environment(store)
    started, finish = threading.Event(), threading.Event()
    def fail(*args):
        started.set()
        assert finish.wait(5)
        raise OSError("synthetic canceled failure")
    store.read_segments = fail
    task = asyncio.create_task(copy_archive(app, service, 0))
    while not started.is_set():
        await asyncio.sleep(0)
    task.cancel()
    service.generation += 1
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not clipboard and not hints
    assert service.ledger.payload_bytes == service.ledger.metadata == 0
    db.close()


def test_loaded_search_casefold_expansion_preserves_original_source_offsets():
    from hermes_cli.tui.widgets.overlays import _TurnEntry, _substring_search
    entry = _TurnEntry(None, 1, "", "ß target", "ß target", "synthetic",
                       locator=("entry", "source", 4))
    result = _substring_search("TARGET", [entry])[0]
    assert result.first_match_offset == 2
    assert result.match_spans == ((2, 8),)
    assert len(entry.search_text[:result.first_match_offset].encode("utf-8")) == 3


@pytest.mark.asyncio
async def test_empty_terminal_copy_preserves_archive_source_selection(tmp_path, monkeypatch):
    """Unloaded empty copies must not substitute the retained raw envelope."""
    from tests.tui.test_transcript_capture import make_capture, capture_empty_terminal, finish
    db, archive = make_capture(tmp_path)
    try:
        raw, row = await capture_empty_terminal(monkeypatch, archive)
        store = archive.store
        display = store.freeze_copy_plan(None, 100, 4096)
        source = store.freeze_copy_plan((row["entry_id"],), 100, 4096, source_copy=True)
        assert display[0]["content_bytes"] == source[0]["content_bytes"] == 0
        assert source[0]["sources"] == [{"source_id": row["metadata"]["stream_source_id"], "end_byte": 0,
                                      "source_type": "tool-stream", "display_selection": "stream-copy"}]
        app, service, clipboard, hints = environment(store)
        await copy_archive(app, service, 0)
        await copy_archive(app, service, 0, (row["entry_id"],))
        assert clipboard == ["", ""] and not hints
        page = store.read_source(row["metadata"]["result_source_id"], 0, 4096)
        assert "".join(part["text"] for part in page.records) == raw
        assert service.ledger.payload_bytes == service.ledger.metadata == 0
    finally:
        finish(db, archive)


@pytest.mark.asyncio
async def test_tool_source_copy_keeps_stream_owner_when_final_projection_differs(tmp_path):
    """A completed tool copy must preserve admitted stream text, not final JSON."""
    from tests.tui.test_transcript_capture import make_capture, entries, finish
    db, archive = make_capture(tmp_path)
    try:
        archive.tool_start("synthetic-tool", "synthetic-attempt", "terminal", {})
        archive.tool_append("synthetic-tool", "synthetic-attempt", "synthetic stream")
        archive.tool_complete("synthetic-tool", "synthetic-attempt", '{"output":"synthetic final"}',
                              {"phase": "DONE"}, display_lines=["synthetic final"])
        row = entries(archive)[0]
        app, service, clipboard, hints = environment(archive.store)
        await copy_archive(app, service, 0, (row["entry_id"],))
        await copy_archive(app, service, 0)
        assert clipboard == ["synthetic stream", "synthetic final"] and not hints
        assert service.ledger.payload_bytes == service.ledger.metadata == 0
    finally:
        finish(db, archive)
