"""Unloading releases UI ownership without changing producer control."""
from __future__ import annotations

import gc
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock
import weakref

import pytest
from textual.app import App
from textual.containers import VerticalScroll
from textual.widgets import Static

from hermes_cli.tui.services.tools import ToolRenderingService, ToolCallViewState, ToolCallState
from hermes_cli.tui.transcript.resources import CapacityError
from hermes_cli.tui.widgets.bash_output_block import BashOutputBlock
from tests.tui.test_transcript_capture import make_capture, drain, finish


class DetachApp(App):
    def get_css_variables(self):
        from hermes_cli.tui.theme_manager import _defaults_as_strs
        return {**super().get_css_variables(), **_defaults_as_strs()}
    def __init__(self, service, widget):
        super().__init__()
        self.service = service
        self.widget = widget
        self.cli = service.app.cli
        self._svc_bash = Mock()
        self._svc_transcript = service
        self._svc_tools = SimpleNamespace(_pending_retry={}, _tool_views_history_by_id={})
        self._svc_tools.release_history_views = lambda nodes: ToolRenderingService.release_history_views(self._svc_tools, nodes)
        self._modal_stack = []
        service.app = self

    def compose(self):
        with VerticalScroll(id="output"):
            yield self.widget

    @property
    def _output_panel(self):
        return self.query_one("#output")


def terminal_view(widget, entry):
    return ToolCallViewState("synthetic-call", None, "synthetic-tool", "synthetic", {},
                             ToolCallState.DONE, widget, widget, None, "shell", 0, 0,
                             archive_entry_id=entry)


@pytest.mark.asyncio
async def test_unload_releases_historical_widget_references(tmp_path):
    """A service cache must not keep an acknowledged removed subtree alive."""
    db, service = make_capture(tmp_path)
    entry = service.capture_surface("tool", "synthetic output")
    drain(service)
    widget = Static("synthetic output")
    reference = weakref.ref(widget)
    app = DetachApp(service, widget)
    view = terminal_view(widget, entry)
    app._svc_tools._tool_views_history_by_id["synthetic-call"] = [view]
    async with app.run_test() as pilot:
        service.bind_widget(widget, entry)
        assert await service.detach_view(entry)
        app.widget = None
        del widget
        await pilot.pause()
        assert view.block is None and view.panel is None
        # Textual keeps the preceding frame until its compositor closes.
    service.app = None
    del app, pilot
    gc.collect()
    assert reference() is None
    finish(db, service)


@pytest.mark.asyncio
async def test_unload_stops_widget_work_without_canceling_tools(tmp_path):
    """History teardown must stop widget work without signaling the agent."""
    db, service = make_capture(tmp_path)
    entry = service.capture_surface("tool", "synthetic output")
    drain(service)
    widget = Static("synthetic output")
    widget._stop_all_managed = Mock()
    widget._response_engine = SimpleNamespace(teardown=Mock())
    app = DetachApp(service, widget)
    async with app.run_test():
        service.bind_widget(widget, entry)
        assert await service.detach_view(entry)
        widget._stop_all_managed.assert_called_once()
        widget._response_engine.teardown.assert_called_once()
        app.cli.agent.interrupt.assert_not_called()
        app._svc_bash.kill.assert_not_called()
    finish(db, service)


@pytest.mark.asyncio
async def test_active_bash_body_unload_cannot_kill_process(tmp_path):
    """A running bash shell must survive removal of its archived body page."""
    db, service = make_capture(tmp_path)
    entry = service.capture_surface("bash", "synthetic output")
    drain(service)
    shell = BashOutputBlock("synthetic command")
    app = DetachApp(service, shell)
    async with app.run_test() as pilot:
        await pilot.pause()
        service.bind_widget(shell, entry)
        body = Static("synthetic archived page")
        await shell.mount(body)
        assert not await service.detach_view(entry)
        await body.remove()
        assert shell.is_mounted
        app._svc_bash.kill.assert_not_called()
        shell.remove_class("--running")
    finish(db, service)


@pytest.mark.asyncio
async def test_pins_preserve_focus_approval_and_retry(tmp_path):
    """Focus and pending actions must retain the original control target."""
    db, service = make_capture(tmp_path)
    entry = service.capture_surface("tool", "synthetic output")
    drain(service)
    widget = Static("synthetic output")
    view = terminal_view(widget, entry)
    view.awaiting_user_input = True
    widget._view_state = view
    app = DetachApp(service, widget)
    async with app.run_test() as pilot:
        service.bind_widget(widget, entry)
        assert not await service.detach_view(entry)
        view.awaiting_user_input = False
        app._svc_tools._pending_retry["synthetic-attempt"] = view
        assert not await service.detach_view(entry)
        app._svc_tools._pending_retry.clear()
        widget.can_focus = True
        widget.focus()
        await pilot.pause()
        assert not await service.detach_view(entry)
        assert app.focused is widget
    finish(db, service)


def test_retry_chain_does_not_retain_detached_payloads():
    """A retry must keep a durable predecessor instead of a widget payload chain."""
    node = object()
    prior = terminal_view(node, "synthetic-first")
    current = terminal_view(None, "synthetic-next")
    current.retry_of = prior
    prior.payload = "synthetic payload" * 1000
    prior.args = {"synthetic": "value"}
    service = SimpleNamespace(_tool_views_history_by_id={"synthetic-call": [prior, current]})
    ToolRenderingService.release_history_views(service, (node,))
    assert prior.block is prior.panel is None
    assert prior.payload == "" and prior.args == {}
    assert current.retry_of is None and current.retry_of_entry_id == "synthetic-first"


def test_capacity_failure_preserves_admitted_content(tmp_path):
    """A refused new entry must leave the accepted archive and workspace intact."""
    db, service = make_capture(tmp_path)
    entry = service.capture_surface("prose", "synthetic accepted output")
    drain(service)
    reservation = service.ledger.reserve("synthetic-pin", service.ledger.available_bytes)
    with pytest.raises(CapacityError):
        service.reserve_entry("prose")
    assert service.store.lookup_entry(service.store.session_id, entry) is not None
    reservation.release()
    assert not service._workspace.released
    finish(db, service)


def test_source_capacity_wait_keeps_the_running_producer_alive(tmp_path):
    """Body pressure must gate a new source without interrupting an active tool."""
    db, service = make_capture(tmp_path)
    entry = service.reserve_entry("tool")
    held = service.ledger.reserve("synthetic-visible", service.ledger.available_bytes)
    admitted = []
    worker = threading.Thread(target=lambda: admitted.append(service.reserve_source(entry, "tool-stream")))
    worker.start()
    deadline = time.monotonic() + 2
    while not service.capacity_blocked and time.monotonic() < deadline:
        time.sleep(0.01)
    assert service.capacity_blocked and not admitted
    service.app.cli.agent.interrupt.assert_not_called()
    held.release()
    worker.join(2)
    assert not worker.is_alive() and len(admitted) == 1
    service.close_source(admitted[0])
    drain(service)
    assert service._active_source_slots == 0 and service._workspace.payload_bytes == 0
    finish(db, service)


@pytest.mark.asyncio
async def test_window_display_wakeup_does_not_materialize_source_twice(tmp_path):
    """Windowed painting must not retain another decoded display-page copy."""
    db, service = make_capture(tmp_path)
    service.app._output_panel = SimpleNamespace(history_window=object())
    service.begin_turn("synthetic question")
    service.write_assistant("synthetic answer\n")
    service.flush_assistant()
    drain(service)
    service.store.read_source = Mock(side_effect=AssertionError("Redundant source read"))
    assert await service.next_display() == ""
    assert await service.next_display() is None
    service.store.read_source.assert_not_called()
    finish(db, service)


@pytest.mark.asyncio
async def test_shutdown_capacity_preserves_raw_tail_and_stops_writer(tmp_path):
    """Projection pressure must keep raw recovery data and close the writer."""
    db, service = make_capture(tmp_path)
    held = None
    try:
        service.begin_turn("synthetic question")
        text = "synthetic accepted prefix\n\nsynthetic unprojected tail"
        service.write_assistant(text)
        source = service._assistant_source
        assert service._parsers[source].initial_used
        entry = service._sources[source]["entry_id"]
        drain(service)
        held = service.ledger.reserve("synthetic-pressure",
                                      service.ledger.available_bytes)
        await service.finish_close()
        assert service.closed
        assert not service.writer.thread.is_alive()
        assert not service.failed
        assert service._workspace.released and service._capture_cache.released
        row = service.store.lookup_entry(service.store.session_id, entry)
        assert row["capture_state"] == "interrupted"
        assert service.store.recovery_ranges(entry)
        page = service.store.read_source(source, 0, service.policy.read_page_bytes)
        assert "".join(record["text"] for record in page.records) == text
    finally:
        if held is not None:
            held.release()
        if service.writer.thread.is_alive():
            finish(db, service)
        else:
            db.close()
