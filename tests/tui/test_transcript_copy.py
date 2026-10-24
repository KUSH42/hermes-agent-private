"""Complete archive copies preserve frozen content and clipboard ownership."""
from types import SimpleNamespace
import asyncio

import pytest

from hermes_cli.tui.transcript.copy import copy_archive
from hermes_cli.tui.transcript.resources import ResidentLedger, COPY_CAPACITY_TEXT, HISTORY_UNAVAILABLE_TEXT
from hermes_cli.tui.transcript.policy import POLICY
from tests.tui.test_transcript_store import make_store, batch


def environment(store):
    clipboard, hints = [], []
    service = SimpleNamespace(store=store, ledger=ResidentLedger(store.policy),
                              generation=0, closed=False,policy=store.policy)
    app = SimpleNamespace(_svc_theme=SimpleNamespace(copy_text_with_hint=clipboard.append),
                          _flash_hint=lambda text, *args: hints.append(text))
    return app, service, clipboard, hints


@pytest.mark.asyncio
async def test_export_streams_complete_unicode_source(tmp_path):
    """Streaming export must preserve UTF-8 and reject changed destinations."""
    from hermes_cli.tui.transcript.snapshot import CopySnapshot
    from hermes_cli.tui.transcript.export import ExportTarget,export_snapshot,DestinationChanged
    db,store = make_store(tmp_path)
    for index in range(80):
        store.append_batch('synthetic-capture',index+1,batch('synthetic λ世界',f'e{index}',f's{index}',f'p{index}'))
    app,service,clipboard,hints = environment(store)
    snapshot = CopySnapshot.freeze(service)
    target = ExportTarget.validate('output.txt',tmp_path)
    await export_snapshot(service,snapshot,target)
    assert target.path.read_text()== '\n'.join(['synthetic λ世界']*80)
    assert not list(tmp_path.glob('.hermes-output-*'))
    assert not clipboard and service.ledger.payload_bytes==0
    observed = ExportTarget.validate('output.txt',tmp_path)
    target.path.write_text('synthetic external change')
    with pytest.raises(DestinationChanged):
        await export_snapshot(service,snapshot,observed)
    assert target.path.read_text()=='synthetic external change'
    assert not list(tmp_path.glob('.hermes-output-*'))
    link = tmp_path/'synthetic-link'
    link.symlink_to(target.path)
    for value in ('',str(tmp_path),str(link),str(tmp_path/'missing'/'out')):
        with pytest.raises((ValueError,OSError)):
            ExportTarget.validate(value,tmp_path)
    db.close()


@pytest.mark.asyncio
async def test_raw_and_rendered_copy_use_frozen_sources_after_corrections(tmp_path):
    """Later source appends and display corrections belong to the next action."""
    from hermes_cli.tui.transcript.snapshot import CopySnapshot,snapshot_text
    db,store = make_store(tmp_path)
    store.append_batch('synthetic-capture',1,batch('raw'))
    app,service,clipboard,hints = environment(store)
    snapshot = CopySnapshot.freeze(service,('entry',),source_copy=True,raw=True)
    store.append_batch('synthetic-capture',2,[dict(record='chunk',source_id='source',chunk_seq=1,start_byte=3,text=' later')])
    store.append_batch('synthetic-capture',3,batch('rendered',segment='corrected',revision=True))
    assert ''.join([text async for text in snapshot_text(service,snapshot)])=='raw'
    display = CopySnapshot.freeze(service)
    assert ''.join([text async for text in snapshot_text(service,display)])=='rendered'
    assert service.ledger.payload_bytes==0
    db.close()


@pytest.mark.asyncio
async def test_copy_and_export_cancellation_preserve_existing_data(tmp_path):
    """A session change must preserve the clipboard and an existing destination."""
    from hermes_cli.tui.transcript.snapshot import CopySnapshot
    from hermes_cli.tui.transcript.export import ExportTarget,export_snapshot
    db,store = make_store(tmp_path)
    store.append_batch('synthetic-capture',1,batch())
    app,service,clipboard,hints = environment(store)
    path = tmp_path/'output.txt'
    path.write_text('synthetic existing output')
    target = ExportTarget.validate(str(path),tmp_path)
    snapshot = CopySnapshot.freeze(service)
    original = store.db.transcript_read_segments
    def read(*args,**kwargs):
        page = original(*args,**kwargs)
        service.generation+=1
        return page
    store.db.transcript_read_segments = read
    with pytest.raises(asyncio.CancelledError):
        await export_snapshot(service,snapshot,target)
    assert path.read_text()=='synthetic existing output'
    assert not list(tmp_path.glob('.hermes-output-*'))
    assert not clipboard and service.ledger.payload_bytes==0
    db.close()


@pytest.mark.asyncio
async def test_large_copy_offers_export_without_partial_clipboard(tmp_path):
    """Insufficient clipboard capacity must expose the complete export action."""
    db,store = make_store(tmp_path)
    store.append_batch('synthetic-capture',1,batch('synthetic'*1000))
    app,service,clipboard,hints = environment(store)
    offered=[]
    app._svc_context = SimpleNamespace(offer_history_export=offered.append)
    occupied=service.ledger.reserve('visible',store.policy.resident_payload_bytes-store.policy.read_page_bytes*2-100)
    await copy_archive(app,service,0)
    assert not clipboard and len(offered)==1
    assert hints==[COPY_CAPACITY_TEXT]
    occupied.release()
    db.close()


@pytest.mark.asyncio
async def test_selection_crosses_cold_pages_without_control_marks(tmp_path):
    """Logical UTF-8 endpoints must work independently of mounted widgets."""
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from hermes_cli.tui.transcript.snapshot import CopySnapshot,snapshot_text
    db,store=make_store(tmp_path)
    for index in range(40):
        store.append_batch('synthetic-capture',index+1,batch('λsynthetic',f'e{index}',f's{index}',f'p{index}'))
    app,service,clipboard,hints=environment(store)
    start=ArchiveLocator(store.session_id,'e0','s0',2,revision=1)
    end=ArchiveLocator(store.session_id,'e39','s39',2,revision=1)
    snapshot=CopySnapshot.freeze(service,start=start,end=end)
    result=''.join([text async for text in snapshot_text(service,snapshot)])
    assert result=='synthetic\n'+'\n'.join(['λsynthetic']*38)+'\nλ'
    assert service.ledger.payload_bytes==service.ledger.metadata==0
    db.close()


@pytest.mark.asyncio
async def test_detail_overlay_releases_cold_content_and_pins(tmp_path):
    """A cold result stays page-bounded and releases its overlay ownership."""
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from hermes_cli.tui.transcript.detail import HistoryDetailDialog
    from textual.widgets import Static
    from tests.tui.test_transcript_navigation import environment as navigation_environment
    from tests.tui.test_transcript_window import WindowApp
    db,store=make_store(tmp_path)
    text='x'*60000
    store.append_batch('synthetic-capture',1,batch(text))
    store.append_batch('synthetic-capture',2,[dict(record='stage_revision',entry_id='entry',revision=2,
        sealed=True,metadata={},ranges=[dict(source_id='source',start_byte=0,end_byte=60000)])])
    for index in range(20):
        store.append_batch('synthetic-capture',index+3,[dict(record='stage_segment',entry_id='entry',revision=2,
            segments=[dict(segment_id=f'large-{index}',segment_seq=index,text=f'part-{index} '+text[:59980],logical_rows=1,
                           source_ranges=[dict(source_id='source',start_byte=0,end_byte=60000)])])])
    store.append_batch('synthetic-capture',23,[dict(record='publish_revision',entry_id='entry',revision=2,segments=[])])
    for index in range(64):
        store.append_batch('synthetic-capture',index+24,batch('later',f'e{index}',f's{index}',f'p{index}'))
    app=WindowApp()
    async with app.run_test() as pilot:
        service,window=await navigation_environment(app,store)
        assert 'entry' not in window.views
        before=(service.ledger.payload_bytes,service.ledger.widgets,service.ledger.metadata)
        detail=HistoryDetailDialog(service,ArchiveLocator(store.session_id,'entry'))
        await app.push_screen(detail)
        await pilot.pause()
        await detail._read_task
        assert detail.next_cursor is not None
        body=detail.query_one('#history-detail-body',Static)
        assert len(str(body.render()).encode())<=service.policy.read_page_bytes
        assert 'entry' not in window.views
        await detail.dismiss()
        assert detail.locator is None and detail._body is None
        assert (service.ledger.payload_bytes,service.ledger.widgets,service.ledger.metadata)==before
        window.close()
    db.close()


@pytest.mark.asyncio
async def test_export_dialog_validates_before_reads_and_confirms_observed_file(tmp_path):
    """A destination needs validation and explicit replacement consent before source reads."""
    from hermes_cli.tui.transcript.snapshot import CopySnapshot
    from hermes_cli.tui.transcript.export import HistoryExportDialog
    from textual.widgets import Input,Static
    from tests.tui.test_transcript_navigation import environment as navigation_environment
    from tests.tui.test_transcript_window import WindowApp
    db,store=make_store(tmp_path)
    store.append_batch('synthetic-capture',1,batch('synthetic complete output'))
    destination=tmp_path/'output.txt'
    destination.write_text('synthetic old file')
    app=WindowApp()
    async with app.run_test() as pilot:
        service,window=await navigation_environment(app,store)
        reads=[]
        original=store.read_segments
        def read(*args,**kwargs):
            reads.append(args)
            return original(*args,**kwargs)
        store.read_segments=read
        before=(service.ledger.payload_bytes,service.ledger.widgets,service.ledger.metadata)
        dialog=HistoryExportDialog(service,CopySnapshot.freeze(service),tmp_path)
        await app.push_screen(dialog)
        await pilot.pause(0.55)
        await pilot.click('#history-export-start')
        assert 'Enter a destination path' in str(dialog.query_one('#history-export-error',Static).render())
        assert not reads
        dialog.query_one(Input).value='output.txt'
        await pilot.pause(0.55)
        await pilot.click('#history-export-start')
        assert 'output.txt' in str(dialog.query_one('#history-export-error',Static).render())
        assert not reads and dialog.query_one(Input).disabled
        await pilot.click('#history-export-cancel')
        assert app.screen is dialog and not dialog.query_one(Input).disabled
        await pilot.pause(0.55)
        await pilot.click('#history-export-start')
        await pilot.pause(0.55)
        await pilot.click('#history-export-start')
        await dialog._export_task
        await pilot.pause()
        assert destination.read_text()=='synthetic complete output'
        assert reads and not list(tmp_path.glob('.hermes-output-*'))
        assert (service.ledger.payload_bytes,service.ledger.widgets,service.ledger.metadata)==before
        window.close()
    db.close()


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
    original = store.db.transcript_copy_page
    changed = False
    def freeze(*args, **kwargs):
        nonlocal changed
        plan = original(*args, **kwargs)
        if not changed:
            changed = True
            store.append_batch("synthetic-capture", 2,
                               batch("new source", segment="changed", revision=True))
        return plan
    store.db.transcript_copy_page = freeze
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
    assert clipboard == [] and hints == [HISTORY_UNAVAILABLE_TEXT]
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


def test_dialog_capacity_rejection_preserves_the_current_screen(tmp_path):
    """Optional detail and export controls must not fail the app when capacity is full."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from hermes_cli.tui.services.context_menu import ContextMenuService
    from hermes_cli.tui.transcript.navigation import ArchiveLocator
    from hermes_cli.tui.transcript.snapshot import CopySnapshot
    db, store = make_store(tmp_path)
    store.append_batch("synthetic-capture", 1, batch("synthetic output"))
    app, service, _clipboard, _hints = environment(store)
    service.show_capacity = Mock()
    app.cli = SimpleNamespace(cwd=str(tmp_path))
    app.push_screen = Mock()
    app._svc_transcript = service
    owner = ContextMenuService(app)
    snapshot = CopySnapshot.freeze(service)
    charge = service.ledger.reserve("synthetic-full", service.ledger.available_bytes)
    try:
        owner.open_history_detail(ArchiveLocator(store.session_id, "entry"))
        owner.offer_history_export(snapshot)
        assert service.show_capacity.call_count == 2
        app.push_screen.assert_not_called()
    finally:
        charge.release()
        db.close()


def test_history_recovery_text_has_one_owner_to_prevent_wording_drift():
    """The intentional literal comparison protects the established UI wording."""
    import ast
    from pathlib import Path
    from hermes_cli.tui.transcript import resources
    assert HISTORY_UNAVAILABLE_TEXT == 'History unavailable · Retry'
    root = Path(resources.__file__).parents[1]
    definitions = [path.relative_to(root).as_posix() for path in root.rglob('*.py')
                   for node in ast.walk(ast.parse(path.read_text()))
                   if isinstance(node, ast.Constant) and node.value == HISTORY_UNAVAILABLE_TEXT]
    assert definitions == ['transcript/resources.py']
