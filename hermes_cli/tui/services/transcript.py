"""Ordered durable output capture, admission, and passive history lifecycle."""
from __future__ import annotations

import asyncio
from collections import deque
from contextlib import nullcontext
from concurrent.futures import Future
import logging
import hashlib
import json
from itertools import chain
import traceback
import weakref
import threading
import time
import uuid
from typing import Any, Callable

from .base import AppService
from ..transcript.policy import POLICY, SOURCE_BYTE_MAP, PREVIEW_CONSUMED_RANGES, merge_preview_ranges, TranscriptPolicy, canonical_json, canonical_json_slices, encoded_size, encoded_size_up_to, projection_record, operation_size, text_slices, projection_slices
from ..transcript.store import TranscriptStore
from ..transcript.resources import HISTORY_UNAVAILABLE_TEXT, ResidentLedger, CapacityError, CAPACITY_TEXT, utf8_size

class _ArchiveTraceFilter(logging.Filter):
    def filter(self, record):
        if record.exc_info:
            kind, error, stack = record.exc_info
            frames = traceback.StackSummary.from_list([
                traceback.FrameSummary(frame.filename, frame.lineno, frame.name, line="")
                for frame in traceback.extract_tb(stack)])
            record.exc_text = "Traceback (most recent call last):\n" + "".join(frames.format()) + f"{kind.__name__}: {error}"
        return True


_log = logging.getLogger(__name__)
_log.addFilter(_ArchiveTraceFilter())
_DISPLAY_WAKE = object()

FAILURE_TEXT = "History storage failed; output paused"


class CaptureStopped(RuntimeError):
    """External admission stopped before the producer submitted content."""


class ArchiveWriter:
    """Keep admitted records until their durable receipt acknowledges them."""

    def __init__(self, store: TranscriptStore, capture_id: str,
                 on_failure: Callable[[], None] | None = None,
                 on_commit: Callable[[], None] | None = None) -> None:
        self.store = store
        self.capture_id = capture_id
        self.policy = store.policy
        self.on_failure = on_failure
        self.on_commit = on_commit
        self.condition = threading.Condition()
        self.pending: deque[tuple[int, list[dict], int, Future]] = deque()
        self.pending_bytes = 0
        self._submit_waiters = 0
        self.operation = 0
        self.failed = False
        self.gap = False
        self.accepting = True
        self.stopping = False
        self.committed_operation = 0
        self.thread = threading.Thread(target=self._run, name="history-writer", daemon=True)
        self.thread.start()

    def submit(self, records: list[dict], *, internal: bool = False) -> Future:
        serialized = canonical_json(records)
        records = json.loads(serialized)
        with self.condition:
            size = operation_size(self.store.session_id, self.capture_id, self.operation + 1, records)
            if size > self.policy.writer_batch_bytes:
                raise ValueError("Archive operation exceeds batch bound")
            while self.failed or self.pending_bytes + size > self.policy.writer_queue_bytes:
                if self.stopping or (not self.accepting and not internal):
                    raise CaptureStopped("Capture admission stopped")
                self._submit_waiters += 1
                try:
                    self.condition.wait(0.05)
                finally:
                    self._submit_waiters -= 1
            if self.stopping or (not self.accepting and not internal):
                raise CaptureStopped("Capture admission stopped")
            self.operation += 1
            receipt = Future()
            self.pending.append((self.operation, records, size, receipt))
            self.pending_bytes += size
            self.condition.notify_all()
            return receipt

    def retry(self) -> None:
        with self.condition:
            self.failed = False
            self.condition.notify_all()

    def stop_admission(self) -> None:
        with self.condition:
            self.accepting = False
            self.condition.notify_all()

    def drain(self, deadline: float) -> bool:
        with self.condition:
            while self.pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.failed:
                    return False
                self.condition.wait(min(remaining, 0.05))
            return True

    def finish(self, deadline: float, *, state: str = "complete") -> bool:
        self.stop_admission()
        complete = self.drain(deadline)
        if complete and time.monotonic() < deadline:
            barrier = self.submit([], internal=True)
            try:
                barrier.result(timeout=max(0, deadline - time.monotonic()))
                complete = time.monotonic() <= deadline
            except TimeoutError:
                _log.warning("Archive closing barrier deadline expired capture=%s", self.capture_id, exc_info=True)
                complete = False
        else:
            complete = False
        # Closing follows the acknowledged barrier on the same worker.
        with self.condition:
            self.close_state = state if complete else "interrupted"
            self.stopping = True
            self.condition.notify_all()
        self.thread.join(max(0, deadline - time.monotonic()))
        return complete and not self.thread.is_alive()

    def _run(self) -> None:
        try:
            while True:
                with self.condition:
                    while (not self.pending or self.failed) and not self.stopping:
                        self.condition.wait()
                    if self.stopping and (self.failed or not self.pending):
                        break
                    operation, records, size, future = self.pending[0]
                try:
                    receipt = self.store.append_batch(self.capture_id, operation, records)
                except Exception:
                    # Log identities only. SQLite exceptions can contain user content.
                    _log.exception("Archive write failed capture=%s operation=%d bytes=%d",
                               self.capture_id, operation, size, exc_info=_redacted_traceback())
                    with self.condition:
                        self.failed = True
                        self.condition.notify_all()
                    if self.on_failure is not None:
                        self.on_failure()
                    continue
                with self.condition:
                    self.pending.popleft()
                    self.pending_bytes -= size
                    self.committed_operation = operation
                    if not self.pending or self._submit_waiters:
                        self.condition.notify_all()
                if self.gap:
                    self.store.close_capture(self.capture_id, 'gap')
                future.set_result(receipt)
                if self.on_commit is not None:
                    self.on_commit()
            self.store.close_capture(self.capture_id, getattr(self, "close_state", "interrupted"))
        except Exception:
            _log.exception("Archive worker stopped capture=%s", self.capture_id,
                       exc_info=_redacted_traceback())
            with self.condition:
                self.failed = True
                self.condition.notify_all()
            if self.on_failure is not None:
                self.on_failure()


def _redacted_traceback():
    """Retain stack frames while replacing exception text that can contain content."""
    import sys
    kind, _error, traceback = sys.exc_info()
    return (RuntimeError, RuntimeError(kind.__name__ if kind else "Archive error"), traceback)


class TranscriptService(AppService):
    """Capture output independently of lossy live display buffers."""

    def __init__(self, app) -> None:
        super().__init__(app)
        cli = getattr(app, "cli", None)
        config = getattr(cli, "config", {})
        if not isinstance(config, dict):
            config = {}
        self.policy = TranscriptPolicy.from_config(config.get("display", {}).get("output_history", {}), logger=_log)
        self.ledger = ResidentLedger(self.policy)
        self._workspace = self.ledger.reserve("projection-workspace")
        self._workspace_lock = threading.RLock()
        self._active_source_slots = 0
        self._capture_cache = self.ledger.reserve("capture-metadata")
        self.capacity_blocked = False
        self._capacity_event = None
        self._prepared_shells = {}
        self.ready = False
        self.failed = False
        self.closed = False
        self.generation = 0
        self.store: TranscriptStore | None = None
        self.writer: ArchiveWriter | None = None
        self.capture_id = str(uuid.uuid4())
        self.turn_id: str | None = None
        self.capture_started = False
        self._lock = threading.RLock()
        self._notify_lock = threading.Lock()
        self._draining = False
        self._parsers = {}
        self._display_sources = deque()
        self._display_condition = threading.Condition()
        self._display_sealed = {}
        self._turn_widgets = weakref.WeakValueDictionary()
        self._header_entry = (None, None)
        self._entry_turn = {}
        self._entry_widgets = weakref.WeakValueDictionary()
        self._sources: dict[str, dict] = {}
        self._entries: dict[str, dict] = {}
        self._assistant_source: str | None = None
        self._last_entry_id: str | None = None
        self.order_gap = 0
        self._reasoning_source: str | None = None
        self._tool_entries: dict[tuple[str, str | None], str] = {}
        self._tool_prior: dict[str, str] = {}
        self._child_reasoning = {}
        self._capture_gap = False
        self._ui_tail: asyncio.Task | None = None
        self._ui_admission = threading.local()
        self._ui_pending = 0
        self._prepared_source_slots = 0
        self._capacity_release_task = None
        self._notification_pending = False
        self._tail_sources: dict[str, tuple] = {}
        self._tail_pending: tuple | None = None
        self._display_cursor = 0
        self._display_source: str | None = None
        self._display_done = False
        self._transition = None
        self._completed_transition = None
        self._reveal_request = 0
        self.selection_endpoints = None
        self._selection_charge = None
        self._history_operations = set()

    def begin_history_operation(self):
        task = asyncio.current_task()
        operations = self._history_operations
        operations.add(task)
        return operations,task

    @staticmethod
    def end_history_operation(operation):
        operations,task = operation
        operations.discard(task)

    def set_history_selection(self,start,end):
        """Retain logical endpoints independently of unloaded selection widgets."""
        if self._selection_charge is not None:
            self._selection_charge.release()
            self._selection_charge = None
        self.selection_endpoints = None
        if start is not None and end is not None:
            self._selection_charge = self.ledger.reserve('history-selection',
                encoded_size((vars(start),vars(end))),metadata=2)
            self.selection_endpoints = (start,end)

    def capture_history_selection(self):
        """Freeze the screen selection before selected archive widgets detach."""
        from ..transcript.replay import HistoricalSegment
        selected = [(widget,selection) for widget,selection in self.app.screen.selections.items()
                    if isinstance(widget,HistoricalSegment)]
        if not selected:
            return self.selection_endpoints
        first,last = selected[0],selected[-1]
        start = first[0].selection_locator(first[1].start)
        end = last[0].selection_locator(last[1].end,end=True)
        if start is not None and end is not None:
            self.set_history_selection(start,end)
        return self.selection_endpoints

    @property
    def session_generation(self):
        return self.generation

    @property
    def input_gated(self) -> bool:
        return (not self.ready or self.failed or self.capacity_blocked
                or self._ui_pending > 0 or self.closed or self._transition is not None)

    async def prepare_session_transition(self, kind):
        """Drain admitted work without waiting for the producer turn to end."""
        if self._transition is not None:
            raise CaptureStopped("Session transition already pending")
        token = str(uuid.uuid4())
        self._transition = dict(token=token,kind=kind,parent_id=self.store.session_id)
        ingress = getattr(self.app, '_stream_ingress', None)
        if ingress is not None:
            self._transition['ingress_cutoff'] = ingress.gate(token)
        try:
            if ingress is not None and not await asyncio.to_thread(ingress.drain,
                    time.monotonic() + self.policy.shutdown_drain_ms / 1000):
                raise CaptureStopped('Accepted stream prefix cannot drain')
            if self._ui_tail is not None:
                await self._ui_tail
            self.writer.stop_admission()
            def barrier():
                self._draining = True
                try:
                    for parser in tuple(self._parsers.values()):
                        parser.finish()
                    for source_id in tuple(self._sources):
                        self.close_source(source_id)
                    receipt = self.writer.submit([], internal=True)
                    while True:
                        try:
                            return receipt.result(timeout=self.policy.shutdown_drain_ms / 1000)['commit_seq']
                        except TimeoutError:  # il-ex-1-exempt: expected receipt polling; healthy commits keep the parent gated
                            if self.writer.failed or self.writer.stopping:
                                raise CaptureStopped('Session archive barrier cannot commit')
                            # A healthy session commit can outlast the shutdown drain interval.
                            # Keep the parent gated until its accepted output is durable.
                finally:
                    self._draining = False
            self._transition['cutoff'] = await asyncio.to_thread(barrier)
            return dict(self._transition)
        except Exception:
            _log.exception("Archive session preflight failed capture=%s", self.capture_id)
            self.failed = True
            self._show_failure()
            raise

    def abort_session_transition(self):
        """Release a failed CLI transition while retaining the original writer."""
        if self._transition is None:
            return
        if self.writer is not None and not self.writer.stopping:
            with self.writer.condition:
                self.writer.accepting = True
                self.writer.condition.notify_all()
        ingress = getattr(self.app, '_stream_ingress', None)
        if ingress is not None:
            ingress.reopen(self._transition['token'])
        self._transition = None

    async def complete_session_transition(self, session_id, kind=None, token=None, parent_id=None):
        """Bind the committed session before the producer can admit new output."""
        from ..transcript.session import SessionTransitionSuccess
        if isinstance(session_id,SessionTransitionSuccess):
            success = session_id
            session_id,kind,token,parent_id = success.resolved_session_id,success.transition_kind,success.operation_token,success.parent_id
        if token == self._completed_transition:
            return
        if self._transition is None or self._transition['token'] != token:
            return  # A delayed success belongs to a retired transition, not the current session.
        if self.store.session_id == session_id:
            self.abort_session_transition()
            return
        old_writer = self.writer
        deadline = time.monotonic() + self.policy.shutdown_drain_ms / 1000
        if not await asyncio.to_thread(old_writer.finish, deadline, state='gap' if self._capture_gap else 'complete'):
            self.failed = True
            self._show_failure()
            raise CaptureStopped("Old capture cannot close safely")
        clock = getattr(self.app, "_anim_clock", None)
        if clock is not None:
            clock.invalidate_session()
        self.generation += 1
        generation = self.generation
        self._reveal_request += 1
        pending = [task for task in self._history_operations if task is not asyncio.current_task() and not task.done()]
        for task in pending:
            task.cancel()
        for result in await asyncio.gather(*pending,return_exceptions=True):
            if isinstance(result,Exception):
                _log.error('Retired history operation failed',exc_info=(type(result),result,result.__traceback__))
        from ..transcript.detail import HistoryDetailDialog
        from ..transcript.export import HistoryExportDialog
        from ..transcript.confirmation import IncompleteHistoryDialog
        for screen in reversed(tuple(getattr(self.app,'screen_stack',()))):
            if isinstance(screen,(HistoryDetailDialog,HistoryExportDialog,IncompleteHistoryDialog)):
                await screen.dismiss(False)
        from ..transcript.copy import clear_copy_retry
        await clear_copy_retry(self)
        panel = self.app._output_panel
        controller = panel.history_window
        if controller is not None:
            controller.close()
            if controller.task is not None:
                try:
                    await controller.task
                except asyncio.CancelledError:
                    # Closing a controller cancels its reader and releases reservations.
                    _log.debug("Old archive reader canceled", exc_info=True)
        self.app._svc_browse.reset_for_session_resume()
        self.set_history_selection(None,None)
        from ..widgets import LiveLineWidget, OutputPanelScrollBadge, ThinkingWidget
        for child in tuple(panel.children):
            if not isinstance(child, (LiveLineWidget,OutputPanelScrollBadge,ThinkingWidget)):
                tools = getattr(self.app,'_svc_tools',None)  # il-gal-exempt: Headless history hosts omit runtime tool controls.
                if tools is not None:
                    tools.release_history_views((child,*tuple(child.walk_children())))
                await child.remove()
        self._workspace.release()
        self._capture_cache.release()
        self.__init__(self.app)
        self.generation = generation
        self._completed_transition = token
        self._transition = dict(token=token,kind=kind,parent_id=parent_id)
        panel.history_window = panel._history_window = None
        self.store = TranscriptStore(old_writer.store.db,session_id,self.policy)
        try:
            await asyncio.to_thread(self.store.open_capture,self.capture_id)
            self.writer = ArchiveWriter(self.store,self.capture_id,self._writer_failed,self._writer_committed)
            self.ready = True
            panel.scroll_state = type(panel.scroll_state)('pinned')
            self.activate_reader()
            await panel.history_window.task
            had_archive = bool((await asyncio.to_thread(self.store.history_extent))['entries'])
            from textual.widgets import Static
            boundary = ('Model context inherited; output capture starts here' if kind == 'branch'
                        else 'Earlier output is unavailable; capture starts here' if kind == 'resume' and not had_archive else '')
            if boundary:
                await panel.mount(Static(boundary,markup=False),before=panel._live_anchor())
            self.app._svc_browse.reset_for_session_resume()
            self._transition = None
            ingress = getattr(self.app, '_stream_ingress', None)
            if ingress is not None:
                ingress.rebind(token)
        except Exception:
            _log.exception("Committed child archive binding failed capture=%s",self.capture_id)
            self.failed = True
            self._show_failure()
            raise

    async def reveal(self, locator, focus=False):
        """Reveal one immutable logical target; only the newest request can scroll."""
        from ..transcript.navigation import RevealResult, RevealRetry
        from ..transcript.copy import _worker
        from ..transcript.resources import CapacityError
        if self.store is None:
            return RevealResult('unavailable','read_failure')
        self._reveal_request += 1
        request, generation, store = self._reveal_request,self.generation,self.store
        panel = self.app._output_panel
        controller = panel.history_window
        if not panel.is_attached or controller is None:
            return RevealResult('cancelled')
        screen, session = panel.screen, store.session_id
        valid = lambda: (request == self._reveal_request and generation == self.generation and not self.closed
                         and self.store is store and store.session_id == session and panel.is_attached
                         and panel.history_window is controller and panel.screen is screen and screen.is_current)
        position, state = panel.scroll_y,panel.scroll_state
        charge = None
        operation = self.begin_history_operation()
        try:
            charge = self.ledger.reserve('history-reveal',self.policy.descriptor_metadata_bytes,metadata=1)
            if not await panel.history_window.prepare_archive(valid):
                return RevealResult('unavailable','read_failure')
            descriptor = await _worker(store.lookup_entry,store.session_id,locator.entry_id,
                source_session_id=locator.source_session_id,revision=locator.revision)
            if not valid():
                return RevealResult('stale_session' if generation != self.generation else 'cancelled')
            if descriptor is None:
                self.app._flash_hint('History target unavailable',2)
                return RevealResult('missing')
            frozen = locator.with_revision(descriptor['current_revision'])
            if frozen.source_id is not None:
                source_store = store.for_session(frozen.source_session_id)
                segment = await _worker(source_store.locate_segment,frozen.entry_id,frozen.revision,
                                        frozen.source_id,frozen.source_byte_offset)
                if not valid():
                    return RevealResult('stale_session' if generation != self.generation else 'cancelled')
                if segment is None:
                    self.app._flash_hint('History target unavailable',2)
                    return RevealResult('missing')
            loaded = await controller.seek(frozen.entry_id,frozen.revision,frozen.source_id,frozen.source_byte_offset,
                source_session_id=frozen.source_session_id,segment_key=frozen.segment_key,request_valid=valid)
            if not valid():
                return RevealResult('stale_session' if generation != self.generation else 'cancelled')
            if not loaded:
                reason = 'read_failure' if controller._failed else 'capacity'
                # seek restores its retained source row without overriding later user intent.
                if reason == 'capacity':
                    self.show_capacity()
                else:
                    self.app._flash_hint(HISTORY_UNAVAILABLE_TEXT,2)
                    await RevealRetry.install(self,frozen,focus)
                return RevealResult('unavailable',reason)
            if focus:
                from ..transcript.replay import ReasoningRegion
                view = controller.views[controller.entry_key(descriptor)]
                if not view.display and isinstance(view.parent, ReasoningRegion):
                    view.parent.query_one('.history-reasoning-copy').focus()
                else:
                    view.focus()
            return RevealResult('revealed')
        except CapacityError:
            _log.debug("Reveal capacity unavailable",exc_info=True)
            if valid():
                self.show_capacity()
            return RevealResult('unavailable','capacity')
        except asyncio.CancelledError:
            _log.debug('Archive reveal canceled',exc_info=True)
            return RevealResult('stale_session' if generation != self.generation else 'cancelled')
        except Exception:
            _log.exception("Archive reveal failed")
            if valid():
                panel.scroll_state = state
                panel.scroll_to(y=position,animate=False,immediate=True)
                self.app._flash_hint(HISTORY_UNAVAILABLE_TEXT,2)
                await RevealRetry.install(self,locator,focus)
            return RevealResult('unavailable','read_failure')
        finally:
            self.end_history_operation(operation)
            if charge is not None:
                charge.release()

    async def return_to_live(self):
        """Load the archived tail directly while preserving keyboard focus."""
        self._reveal_request += 1
        panel = self.app._output_panel
        controller = panel.history_window
        controller.selected_descriptor = None
        panel.scroll_state = type(panel.scroll_state)('pinned')
        await controller.return_to_live_edge()

    def preflight(self) -> bool:
        """Run the CLI's session metadata owner on a worker, without a model call."""
        try:
            ingress = getattr(self.app, '_stream_ingress', None)
            if ingress is not None:
                ingress.clear_preflight_failure()
            cli = self.app.cli
            db, session_id = cli.preflight_output_history()
            try:
                self.policy.validate_identities(session_id, self.capture_id,
                    entry_id=str(uuid.uuid4()), source_id=str(uuid.uuid4()))
            except ValueError:
                _log.warning("Invalid output history policy keys: storage limits; using defaults", exc_info=True)
                self.policy = POLICY
                self.policy.validate_identities(session_id, self.capture_id,
                    entry_id=str(uuid.uuid4()), source_id=str(uuid.uuid4()))
                self.ledger.policy = self.policy
            self.store = TranscriptStore(db, session_id, self.policy)
            self.store.open_capture(self.capture_id)
            self.writer = ArchiveWriter(self.store, self.capture_id,
                                        self._writer_failed, self._writer_committed)
            self.ready = True
            self.failed = False
            with self._lock:
                self.capture_started = True
            self._post(self.activate_reader)
            return True
        except Exception:
            _log.exception("Archive startup preflight failed capture=%s", self.capture_id,
                       exc_info=_redacted_traceback())
            self._writer_failed()
            return False

    def _post(self, fn: Callable, *args) -> None:
        loop = getattr(self.app, "_event_loop", None)
        if loop is None or self.closed or getattr(self.app, "_unmounting", False):
            return
        generation = self.generation
        session_id = self.store.session_id if self.store is not None else None
        def deliver():
            current_session = self.store.session_id if self.store is not None else None
            if not self.closed and generation == self.generation and session_id == current_session and not getattr(self.app, "_unmounting", False):
                with getattr(self.app, '_context', nullcontext)():  # il-gal-exempt: inherited Textual App context; absent on test hosts
                    fn(*args)
        try:
            loop.call_soon_threadsafe(deliver)
        except RuntimeError:
            # The loop is closed during shutdown; durable writes need no UI callback.
            _log.debug("Archive UI loop closed capture=%s", self.capture_id, exc_info=True)

    def _writer_failed(self) -> None:
        self.failed = True
        ingress = getattr(self.app, '_stream_ingress', None)
        if ingress is not None:
            ingress.fail('storage')
        self._post(self._show_failure)
        cli = getattr(self.app, "cli", None)
        agent = getattr(cli, "agent", None)
        if agent is not None:
            agent.interrupt()

    def _show_failure(self) -> None:
        from ..transcript.replay import StorageFailure
        panel = self.app._output_panel
        if not panel.query(StorageFailure):
            panel.mount(StorageFailure(), before=panel._live_anchor())
        controller = panel.history_window
        if controller is not None and controller.local_collapse:
            generation, session, store = self.generation, self.store.session_id, self.store
            async def restore():
                if self._ui_tail is not None:
                    await self._ui_tail
                for entry_id in tuple(controller.local_collapse):
                    reasoning_key = entry_id if isinstance(entry_id, tuple) else None
                    root_id = reasoning_key[1] if reasoning_key else entry_id
                    descriptor = await asyncio.to_thread(store.lookup_entry, session, root_id,
                        source_session_id=reasoning_key[0] if reasoning_key else session)
                    if (generation != self.generation or session != self.store.session_id
                            or controller is not panel.history_window or controller.closed):
                        return
                    if reasoning_key is not None:
                        if descriptor is not None and reasoning_key not in controller.reasoning.local_choices:
                            controller.reasoning.rollback(reasoning_key,
                                bool(descriptor['metadata'].get('user_collapse_override')))
                        continue
                    view = controller.views.get(entry_id)
                    if descriptor is None or view is None or descriptor["metadata"].get("projection_kind", descriptor["kind"]) != "code":
                        continue
                    saved = bool(descriptor["metadata"].get("user_collapse_override"))
                    view.set_code_collapsed(saved)
                    controller.local_collapse.pop(entry_id, None)
                    controller.toggle_entry = entry_id
                    for button in view.query(".history-code-toggle"):
                        button.focus(scroll_visible=False)
                controller.schedule()
            self.app.run_worker(restore, group="history-override-rollback", exclusive=True)

    def _writer_committed(self) -> None:
        ingress = getattr(self.app, "_stream_ingress", None)
        if (self.writer is not None and not self.writer.pending and not self.writer.failed
                and not (ingress is not None and ingress.failure)):
            self.failed = False
            self._post(self._clear_failure)
        with self._notify_lock:
            if self._notification_pending:
                return
            self._notification_pending = True
        self._post(self._notify_display)

    def _notify_display(self) -> None:
        clock = getattr(self.app, '_anim_clock', None)
        if clock is None:
            self._apply_display_notification()
            return
        generation = self.generation
        session_id = self.store.session_id if self.store is not None else None
        def apply():
            current = self.store.session_id if self.store is not None else None
            if generation == self.generation and session_id == current and not self.closed:
                self._apply_display_notification()
            return False
        clock.wake_projection(self, apply)

    def _apply_display_notification(self) -> None:
        self._notification_pending = False
        self.refresh_bindings()
        controller = getattr(self.app._output_panel, "history_window", None)
        if controller is not None:
            controller.schedule()
        # One wakeup represents all unconsumed committed source cursors.
        event = getattr(self, "display_event", None)
        if event is not None:
            event.set()
        else:
            try:
                self.app._output_queue.put_nowait(_DISPLAY_WAKE)
            except asyncio.QueueFull:  # il-ex-1-exempt: existing wake remains queued; SQLite retains all source bytes for the consumer
                # An existing notification wakes the consumer; source stays in SQLite.
                _log.debug("Archive display wake coalesced")

    def _publish_tail(self, source_id, channel, *, closed=False) -> None:
        """Offer the unprojected source text of a top-level stream to the window preview."""
        parser = self._parsers.get(source_id)
        source = self._sources.get(source_id)
        if parser is None or source is None:
            return
        text = "" if closed or parser._plain_fallback is not None else parser._pending_source
        # A session change drops a posted delivery. The marker lets the next session post again.
        marker = (self.generation, self.store.session_id if self.store is not None else None)
        # A blank source line ends right before this text. The archive shows it as a blank row.
        gap = parser.unprojected_follows_blank()
        with self._notify_lock:
            self._tail_sources[source_id] = (channel, parser.projected_offset, text,
                                             source["projection_future"], not closed, gap, source["order_gap"])
            if self._tail_pending == marker:
                return
            self._tail_pending = marker
        self._post(self._apply_tail)

    def _apply_tail(self) -> None:
        with self._notify_lock:
            self._tail_pending = None
            snapshot = dict(self._tail_sources)
            for source_id, value in snapshot.items():
                if not value[4]:
                    self._tail_sources.pop(source_id, None)
        controller = getattr(self.app._output_panel, "history_window", None)
        if controller is not None:
            controller.set_live_tail(snapshot)

    def _clear_failure(self) -> None:
        from ..transcript.replay import StorageFailure
        for widget in self.app._output_panel.query(StorageFailure):
            widget.remove()

    async def retry(self) -> None:
        if self.writer is None:
            if await asyncio.to_thread(self.preflight):
                self._transition = None
        else:
            self.writer.retry()
            deadline = time.monotonic() + POLICY.shutdown_drain_ms / 1000
            if await asyncio.to_thread(self.writer.drain, deadline):
                self.failed = False
                self._clear_failure()
                self.abort_session_transition()

    def stop(self) -> None:
        if self.writer is not None:
            self.writer.stop_admission()
        self._capture_gap = True
        self.closed = True
        self.generation += 1
        cli = getattr(self.app, "cli", None)
        if getattr(cli, "agent", None) is not None:
            cli.agent.interrupt()
        self.app._svc_bash.kill()

    def defer(self, fn: Callable, *args) -> None:
        """Async UI producers await byte capacity while the event loop stays responsive."""
        if self.closed:
            return
        ingress = getattr(self.app, '_stream_ingress', None)
        if ingress is not None and ingress.applying and fn.__name__ != 'update_overrides':
            return  # The admission worker already captured this visual event.
        previous = self._ui_tail
        self._ui_pending += 1
        async def admit():
            try:
                if previous is not None:
                    await previous
                def run():
                    self._ui_admission.active = True
                    try:
                        return fn(*args)
                    finally:
                        self._ui_admission.active = False
                await asyncio.to_thread(run)
            except CaptureStopped:
                self._capture_gap = True
                # Stop explicitly interrupts admission. Existing committed content remains readable.
                _log.debug("Archive admission stopped capture=%s", self.capture_id, exc_info=True)
            except Exception:
                _log.exception("Archive UI admission failed capture=%s", self.capture_id,
                           exc_info=_redacted_traceback())
                self._writer_failed()
            finally:
                self._ui_pending -= 1
        self._ui_tail = asyncio.create_task(admit())

    def _submit(self, records, *, internal=False):
        internal = internal or self._draining
        if self.writer is None:
            raise CaptureStopped("Archive preflight has not succeeded")
        return self.writer.submit(records, internal=internal)

    def reserve_entry(self, kind: str, *, parent=None, metadata=None) -> str:
        with self._lock:
            self._prune_capture_cache()
            self._capture_cache.resize((len(self._entries) + 1) * self.policy.descriptor_metadata_bytes,
                                       metadata=len(self._entries) + 1)
            entry_id = str(uuid.uuid4())
            self.policy.validate_identities(self.store.session_id, self.capture_id,
                                           entry_id=entry_id, source_id=entry_id)
            self._submit([dict(record="entry", entry_id=entry_id, kind=kind,
                               turn_id=self.turn_id, parent_entry_id=parent)])
            self._entries[entry_id] = dict(kind=kind, parent_entry_id=parent, revision=0, segments=0, segment_hashes={}, ranges=[], sealed=False,
                                           metadata=metadata or {}, committed=None)
            self._bound_metadata(entry_id, parent=parent)
            self._entry_turn[entry_id] = self.turn_id
            if parent is None:
                self._last_entry_id = entry_id
            if self.turn_id is not None and kind != "user" and self._header_entry[0] != self.turn_id:
                self._header_entry = (self.turn_id, entry_id)
            self._post(self.bind_turn_entry, entry_id)
            return entry_id

    def _bound_metadata(self, entry_id, parent=None):
        """Archive large metadata and retain bounded display evidence and source identities."""
        entry = self._entries[entry_id]
        budget = self.store.descriptor_metadata_budget(entry_id, self.capture_id,
            turn_id=self._entry_turn.get(entry_id, self.turn_id), parent=entry["parent_entry_id"],
            kind=entry["kind"], revision=max(1, entry["revision"] + 1))
        metadata = entry["metadata"]
        if encoded_size_up_to(metadata, budget) <= budget:
            return
        source = self.reserve_source(entry_id, "metadata", "nondisplay")
        self.append_json_source(source, metadata)
        self.close_source(source)
        bounded = dict(metadata_source_id=source, formatting_fallback="plain-text")
        for key in ("mount_order_after", "mount_order_sequence"):
            if key in metadata:
                bounded[key] = metadata[key]
        if encoded_size_up_to(bounded, budget) > budget:
            raise CapacityError(CAPACITY_TEXT)
        # These display fields and references remain usable without reading full metadata.
        for key in ("tool_name", "phase", "kind", "outcome", "exit_code", "duration_ms", "title",
                    "channel", "projection_kind", "user_kind_override", "user_collapse_override",
                    "paged_output", "arguments_source_id", "stream_source_id", "result_source_id",
                    "final_display_source_id", "stderr_source_id", "retry_of_entry_id", "response_header"):
            if key in metadata:
                candidate = {**bounded, key: metadata[key]}
                if encoded_size_up_to(candidate, budget) <= budget:
                    bounded = candidate
        entry["metadata"] = bounded

    def _prune_capture_cache(self):
        """Keep active correction owners and one bounded page of capture metadata."""
        protected = set(self._tool_entries.values())
        for parser in self._parsers.values():
            protected.update((parser.initial_entry, *parser.keys))
            block = getattr(parser, "_active_block", None)
            if block is not None:
                protected.add(getattr(block, "entry_id", None))
            protected.add(getattr(parser, "_plain_fallback", None))
        protected.update(value["entry_id"] for value in self._sources.values() if not value.get("closed", False))
        for entry_id in tuple(self._entries):
            if len(self._entries) < self.policy.page_entries:
                break
            entry = self._entries[entry_id]
            receipt = entry["committed"]
            if entry_id not in protected and entry["sealed"] and receipt is not None and receipt.done():
                self._entries.pop(entry_id)
                self._entry_turn.pop(entry_id, None)
        for source_id, source in tuple(self._sources.items()):
            receipt = source["projection_future"]
            if (source["entry_id"] not in self._entries and source.get("closed", False)
                    and receipt is not None and receipt.done() and source_id not in self._display_sources):
                self._sources.pop(source_id)
        self._tool_prior = {call_id: entry_id for call_id, entry_id in self._tool_prior.items()
                            if entry_id in self._entries}

    def reserve_source(self, entry_id: str, source_type: str,
                       selection: str = "display") -> str:
        with self._lock:
            if self._prepared_source_slots:
                self._prepared_source_slots -= 1
            else:
                while True:
                    try:
                        with self._workspace_lock:
                            self._workspace.resize(self.policy.projection_workspace_bytes(self._active_source_slots + 1))
                            self._active_source_slots += 1
                        break
                    except CapacityError:
                        _log.debug("Source waits for resident capacity without interrupting its producer", exc_info=True)
                        if self.closed or not self.writer.accepting:
                            raise CaptureStopped("Capture admission stopped")
                        self.capacity_blocked = True
                        self._post(self._release_capacity)
                        with self._display_condition:
                            self._display_condition.wait(0.05)
                if self.capacity_blocked:
                    self.capacity_blocked = False
                    self._post(self.clear_capacity)
            source_id = str(uuid.uuid4())
            try:
                self.policy.validate_identities(self.store.session_id, self.capture_id,
                                               entry_id=entry_id, source_id=source_id)
                self._submit([dict(record="source", source_id=source_id, source_type=source_type,
                                   display_selection=selection, recovery_entry_id=entry_id)])
            except BaseException:
                # An unadmitted source owns no continuation slot.
                with self._workspace_lock:
                    self._active_source_slots -= 1
                    self._workspace.resize(self.policy.projection_workspace_bytes(self._active_source_slots))
                raise
            self._sources[source_id] = dict(entry_id=entry_id, source_type=source_type, closed=False,
                                           offset=0, chunk_seq=0, selection=selection, projected=0, projection_future=None,
                                           order_gap=self.order_gap)
            return source_id

    def close_source(self, source_id):
        """Keep workspace until the admitted prefix has a committed cursor."""
        source = self._sources[source_id]
        if source.get("closed", False):
            return
        source["closed"] = True
        receipt = self._submit([dict(record="projected", source_id=source_id,
                                    entry_id=source["entry_id"], end_byte=source["offset"])],
                               internal=self._draining)
        source["projected"] = source["offset"]
        source["projection_future"] = receipt
        def release(_receipt):
            with self._workspace_lock:
                self._active_source_slots -= 1
                self._workspace.resize(self.policy.projection_workspace_bytes(self._active_source_slots))
        receipt.add_done_callback(release)

    def append_source(self, source_id: str, text: str, *, internal=False) -> tuple[int, int]:
        with self._lock:
            source = self._sources[source_id]
            start = source["offset"]
            chunk = dict(record="chunk", source_id=source_id, text="",
                         start_byte=source["offset"], chunk_seq=source["chunk_seq"])
            limit = min(self.store.policy.source_chunk_bytes,
                        (self.store.policy.writer_batch_bytes - operation_size(
                            self.store.session_id, self.capture_id, self.writer.operation + 1, [chunk])) // 6)
            for part in text_slices(text, limit):
                self.policy.validate_identities(self.store.session_id, self.capture_id,
                    entry_id=source["entry_id"], source_id=source_id, position=source["offset"])
                self._submit([dict(record="chunk", source_id=source_id, text=part,
                                   start_byte=source["offset"], chunk_seq=source["chunk_seq"])],
                             internal=internal)
                source["offset"] += len(part.encode("utf-8"))
                source["chunk_seq"] += 1
            return start, source["offset"]

    def append_json_source(self, source_id, value):
        """Use the reserved source workspace for canonical argument records."""
        limit = self.policy.source_chunk_bytes
        parts, size = [], 0
        for part in canonical_json_slices(value, limit):
            for bounded in text_slices(part, limit):
                length = utf8_size(bounded)
                if parts and size + length > limit:
                    self.append_source(source_id, "".join(parts))
                    parts, size = [], 0
                parts.append(bounded)
                size += length
        if parts:
            self.append_source(source_id, "".join(parts))

    def project(self, entry_id: str, text: str, *, source_id=None, start=0, end=None,
                replace=False, annotations=None, continuation=None, sealed=False, internal=False, advance_cursor=True,
                preview_consumed_ranges=()):
        internal = internal or self._draining
        with self._lock:
            entry = self._entries[entry_id]
            self._bound_metadata(entry_id)
            metadata = entry["metadata"]
            annotations = annotations or []
            continuation = continuation or {}
            policy = self.store.policy
            previous_consumed = entry.get(PREVIEW_CONSUMED_RANGES, [])
            all_consumed = merge_preview_ranges([*previous_consumed, *preview_consumed_ranges])
            if encoded_size_up_to({"metadata": metadata, PREVIEW_CONSUMED_RANGES: all_consumed},
                                  policy.descriptor_metadata_bytes) > policy.descriptor_metadata_bytes:
                raise CapacityError(CAPACITY_TEXT)
            remaining_consumed = all_consumed if replace else merge_preview_ranges(preview_consumed_ranges)
            metadata_limit = min(policy.descriptor_metadata_bytes, max(0, policy.read_page_bytes - 2048))
            if encoded_size_up_to(annotations, metadata_limit) + encoded_size_up_to(continuation, metadata_limit) > metadata_limit:
                annotations, continuation = [], {"formatting_fallback": "plain-text"}
            if source_id is not None:
                end = self._sources[source_id]["offset"] if end is None else end
                ranges = [dict(source_id=source_id, start_byte=start, end_byte=end)]
            else:
                ranges = entry["ranges"]
            position = 0 if replace else entry["segments"]
            revision = entry["revision"] + 1
            self.policy.validate_identities(self.store.session_id, self.capture_id,
                entry_id=entry_id, source_id=source_id or entry_id, revision=revision, position=position)
            stage = dict(record="stage_revision", entry_id=entry_id, revision=revision,
                         sealed=sealed, inherit=True, metadata=metadata, ranges=ranges)
            # JSON escaping can expand each source character to six bytes.
            text_limit = min(policy.source_chunk_bytes, (policy.read_page_bytes - 2048) // 6,
                             (policy.writer_batch_bytes - policy.descriptor_metadata_bytes - 2048) // 6)
            character_offset = 0
            byte_offset = 0
            exact_range = source_id is not None and end - start == utf8_size(text)
            hashes = dict(entry["segment_hashes"])
            total_bytes = utf8_size(text)
            # Inspect two bounded slices; projection_slices owns text and row limits.
            parts = iter(projection_slices(text, max(4, text_limit), policy.segment_rows) if text else ("",) if remaining_consumed else ())
            first, second = next(parts, None), next(parts, None)
            staged = [stage] if second is None else None
            if staged is None:
                self._submit([stage], internal=internal)
            parts = chain((first,) if first is not None else (),
                          (second,) if second is not None else (), parts)
            for part in parts:
                clipped = [dict(annotation, start=max(0, annotation["start"] - character_offset),
                                end=min(len(part), annotation["end"] - character_offset))
                           for annotation in annotations
                           if annotation["start"] < character_offset + len(part) and annotation["end"] > character_offset]
                part_ranges = ranges
                part_continuation = continuation
                mapping = continuation.get(SOURCE_BYTE_MAP)
                if mapping:
                    part_end = byte_offset + utf8_size(part)
                    clipped_map = []
                    for left, right, raw_start in mapping:
                        overlap_start, overlap_end = max(left, byte_offset), min(right, part_end)
                        if overlap_start < overlap_end:
                            clipped_map.append([overlap_start - byte_offset, overlap_end - byte_offset,
                                                raw_start + overlap_start - left])
                    part_continuation = {**continuation, SOURCE_BYTE_MAP: clipped_map}
                    if clipped_map:
                        part_ranges = [dict(source_id=source_id, start_byte=clipped_map[0][2],
                            end_byte=clipped_map[-1][2] + clipped_map[-1][1] - clipped_map[-1][0])]
                if exact_range:
                    part_start = start + byte_offset
                    part_ranges = [dict(source_id=source_id, start_byte=part_start,
                                        end_byte=part_start + len(part.encode("utf-8")))]
                consumed, leftover = [], []
                # Split consumption at visible segment ends. The final segment owns trailing syntax.
                boundary = (part_ranges[-1]["end_byte"] if part_ranges else start)
                last_part = byte_offset + utf8_size(part) == total_bytes
                for value in remaining_consumed:
                    stop = value["end_byte"] if last_part else min(value["end_byte"], boundary)
                    if stop > value["start_byte"]:
                        consumed.append({**value, "end_byte": stop})
                    if stop < value["end_byte"]:
                        leftover.append({**value, "start_byte": max(value["start_byte"], stop)})
                remaining_consumed = leftover
                if consumed:
                    part_continuation = {**part_continuation, PREVIEW_CONSUMED_RANGES: consumed}
                segment = dict(segment_id=str(uuid.uuid4()), segment_seq=position, text=part,
                               annotations=clipped, continuation=part_continuation, source_ranges=part_ranges,
                               logical_rows=part.count("\n") + bool(part and not part.endswith("\n")))
                envelope = projection_record(self.store.session_id, entry_id, revision, segment)
                if encoded_size_up_to({key: value for key, value in envelope.items() if key != "text"}, policy.descriptor_metadata_bytes) > policy.descriptor_metadata_bytes:
                    required = {"formatting_fallback": "plain-text"}
                    if consumed:
                        required[PREVIEW_CONSUMED_RANGES] = consumed
                    segment.update(annotations=[], continuation=required)
                    envelope = projection_record(self.store.session_id, entry_id, revision, segment)
                    if encoded_size_up_to({key: value for key, value in envelope.items() if key != "text"}, policy.descriptor_metadata_bytes) > policy.descriptor_metadata_bytes:
                        raise CapacityError(CAPACITY_TEXT)
                semantic = {key: value for key, value in segment.items()
                            if key not in ("segment_id", "source_ranges")}
                semantic["source_ids"] = [value["source_id"] for value in ranges]
                fingerprint = hashlib.sha256(canonical_json(semantic).encode()).hexdigest()
                if not replace or hashes.get(position) != fingerprint:
                    record = dict(record="stage_segment", entry_id=entry_id, revision=revision,
                                  segments=[segment])
                    if staged is None:
                        self._submit([record], internal=internal)
                    else:
                        staged.append(record)
                    hashes[position] = fingerprint
                hashes = {key: value for key, value in hashes.items() if key >= position - 1}
                position += 1
                character_offset += len(part)
                byte_offset += len(part.encode("utf-8"))
            records = [dict(record="publish_revision", entry_id=entry_id, revision=revision,
                            truncate_segments=position, segments=[])]
            if advance_cursor and source_id is not None and end is not None:
                records.append(dict(record="projected", source_id=source_id, entry_id=entry_id, end_byte=end))
            if staged is None:
                last = self._submit(records, internal=internal)
            else:
                # Keep the envelope check and admission on the same operation number.
                with self.writer.condition:
                    if operation_size(self.store.session_id, self.capture_id,
                                      self.writer.operation + 1, staged + records) <= policy.writer_batch_bytes:
                        last = self._submit(staged + records, internal=internal)
                    else:
                        for record in staged:
                            self._submit([record], internal=internal)
                        last = self._submit(records, internal=internal)
            entry["revision"] = revision
            entry["sealed"] = sealed
            entry["segments"] = position
            entry["segment_hashes"] = {key: value for key, value in hashes.items()
                                       if max(0, position - 2) <= key < position}
            entry["ranges"] = ranges
            entry["committed"] = last
            entry[PREVIEW_CONSUMED_RANGES] = all_consumed
            if advance_cursor and source_id is not None and end is not None:
                self._sources[source_id]["projected"] = end
                self._sources[source_id]["projection_future"] = last
            self._post(self.bind_turn_entry, entry_id)
            return last

    def capture_surface(self, kind: str, text: str, metadata=None, parent=None) -> str:
        entry_id = self.reserve_entry(kind, parent=parent, metadata=metadata)
        source_id = self.reserve_source(entry_id, kind)
        start, end = self.append_source(source_id, text)
        self.project(entry_id, text, source_id=source_id, start=start, end=end, sealed=True)
        self.close_source(source_id)
        return entry_id

    def begin_turn(self, text: str, attachments: list[dict] | None = None, widget=None) -> str | None:
        ingress = getattr(self.app, '_stream_ingress', None)
        token = str(uuid.uuid4()) if ingress is not None else None
        if ingress is not None:
            ingress.gate(token)
            deadline = time.monotonic() + self.policy.shutdown_drain_ms / 1000
            if not ingress.drain(deadline):
                ingress.fail('storage')
                raise CaptureStopped('Prior stream prefix cannot drain')
            if ingress.failure is not None:
                ingress.recover_turn()
        try:
            self.flush_assistant()
            self.wait_display()
            with self._lock:
                self.turn_id = str(uuid.uuid4())
                self.order_gap = 0
                self.capture_started = True
                self._assistant_source = None
                self._tool_prior.clear()
                if ingress is not None:
                    ingress.bind_turn()
                entry = self.capture_surface("user", text, {"attachments": attachments or []})
                if widget is not None:
                    self._post(self.bind_widget, widget, entry)
                return entry
        finally:
            if ingress is not None:
                ingress.reopen(token)

    def write_assistant(self, text: str) -> None:
        """Called before IO's display queue; startup chrome bypasses capture."""
        if not self.ready:
            return
        self.wait_ui()
        if not self.capture_started:
            return
        with self._lock:
            if self._assistant_source is None:
                entry_id = self.reserve_entry("prose" if self.turn_id is not None else "status")
                self._assistant_source = self.reserve_source(entry_id, "assistant")
                from ..transcript.parser import ArchiveParser
                self._parsers[self._assistant_source] = ArchiveParser(
                    self, self._assistant_source, max(1, getattr(self.app, "_startup_output_panel_width", 102) - 2))
                self._display_sources.append(self._assistant_source)
            self.append_source(self._assistant_source, text)
            self._parsers[self._assistant_source].accept(text)
            self._publish_tail(self._assistant_source, "assistant")

    def reasoning(self, action: str, text: str = "", parent_id=None) -> None:
        from ..transcript.parser import ArchiveParser
        source = self._child_reasoning.get(parent_id) if parent_id is not None else self._reasoning_source
        if action == "open" or source is None:
            entry = self.reserve_entry("reasoning", parent=self._tool_prior.get(parent_id),
                                       metadata={"title": text if action == "open" else "Reasoning", "channel": "reasoning",
                                                 "display_state": "recorded", "close_status": "open"})
            source = self.reserve_source(entry, "reasoning")
            self._parsers[source] = ArchiveParser(self, source, reasoning=True)
            if parent_id is None:
                self._reasoning_source = source
            else:
                self._child_reasoning[parent_id] = source
        if action == "append":
            self.append_source(source, text)
            self._parsers[source].accept(text)
            if parent_id is None:
                self._publish_tail(source, "reasoning")
        elif action == "close":
            self._entries[self._parsers[source].initial_entry]["metadata"]["close_status"] = "complete"
            try:
                # The registered parser protects its entries from cache pruning during the flush.
                self._parsers[source].finish()
                if parent_id is None:
                    self._publish_tail(source, "reasoning", closed=True)
            finally:
                self._parsers.pop(source, None)
            self.close_source(source)
            if parent_id is None:
                self._reasoning_source = None
            else:
                self._child_reasoning.pop(parent_id, None)

    def nested_start(self, subagent_id, parent_id):
        if parent_id in self._tool_prior:
            self._tool_prior[subagent_id] = self._tool_prior[parent_id]
            parent = self._tool_prior[parent_id]
            if self._entries.get(parent,{}).get('parent_entry_id') is None:
                self.capture_surface('status','',{'title':'Subagent','browse_anchor_kind':'subagent'},parent=parent)

    def nested_response(self, subagent_id, text):
        self.capture_surface("response", text, parent=self._tool_prior.get(subagent_id))

    def tool_start(self, call_id, attempt, name, args, parent_id=None, widget=None, *, retry_of_entry_id=None,
                   mount_order_after=..., mount_order_sequence=None):
        with self._lock:
            parent = self._tool_prior.get(parent_id)
            metadata = {"tool_name": name, "tool_call_id": call_id, "attempt": attempt,
                        "retry_of_entry_id": retry_of_entry_id or self._tool_prior.get(call_id), "phase": "STARTED"}
            if parent_id is None and mount_order_after is not ...:
                metadata.update(mount_order_after=mount_order_after, mount_order_sequence=mount_order_sequence)
            view = getattr(widget, "_view_state", None) if widget is not None else None
            if view is not None and getattr(view, "retry_of", None) is not None:
                metadata["retry_of_entry_id"] = view.retry_of.archive_entry_id
            entry = self.reserve_entry("tool", parent=parent, metadata=metadata)
            metadata = self._entries[entry]["metadata"]
            args_source = self.reserve_source(entry, "arguments", "nondisplay")
            self.append_json_source(args_source, args)
            self.close_source(args_source)
            metadata["arguments_source_id"] = args_source
            stream = self.reserve_source(entry, "tool-stream")
            metadata["stream_source_id"] = stream
            self._tool_entries[(call_id, attempt)] = entry
            self._tool_prior[call_id] = entry
            self.project(entry, "")
            if widget is not None:
                self._post(self.bind_widget, widget, entry)

    def tool_append(self, call_id, attempt, text):
        entry = self._tool_entries[(call_id, attempt)]
        source = self._entries[entry]["metadata"]["stream_source_id"]
        start, end = self.append_source(source, text)
        self.project(entry, text if text.endswith("\n") else text + "\n", source_id=source, start=start, end=end)

    def tool_complete(self, call_id, attempt, text, metadata, display_lines=None, use_stream=False, stderr=""):
        entry = self._tool_entries[(call_id, attempt)]
        current = self._entries[entry]["metadata"]
        current.update(metadata)
        self._submit([dict(record="selection", source_id=current["stream_source_id"], display_selection="stream-copy")])
        self._sources[current["stream_source_id"]]["selection"] = "stream-copy"
        source = self.reserve_source(entry, "tool-result")
        current["result_source_id"] = source
        self.append_source(source, text)
        if stderr:
            evidence = self.reserve_source(entry, "stderr", "nondisplay")
            self.append_source(evidence, stderr)
            current["stderr_source_id"] = evidence
        if display_lines is not None:
            # Display lines are borrowed. Project slices without joining the full body.
            first = True
            for line in display_lines:
                if not first:
                    self.project(entry, "\n", source_id=source, advance_cursor=False)
                self.project(entry, line, source_id=source, replace=first, advance_cursor=False)
                first = False
            self.project(entry, "", source_id=source, replace=first, sealed=True)
        elif use_stream and self._sources[current["stream_source_id"]]["offset"]:
            stream = current["stream_source_id"]
            self._submit([dict(record="selection", source_id=source, display_selection="nondisplay"),
                          dict(record="selection", source_id=stream, display_selection="display")])
            self._sources[source]["selection"] = "nondisplay"
            self._sources[stream]["selection"] = "display"
            current["final_display_source_id"] = stream
            self.project(entry, "", source_id=stream, sealed=True)
        else:
            current["final_display_source_id"] = source
            self.project(entry, text, source_id=source, replace=True, sealed=True)
        self.close_source(current["stream_source_id"])
        self.close_source(source)
        if stderr:
            self.close_source(evidence)
        self._tool_entries.pop((call_id, attempt), None)

    def tool_terminal(self, call_id, attempt, phase):
        entry = self._tool_entries.get((call_id, attempt))
        if entry is None:
            return
        current = self._entries[entry]
        if current["metadata"].get("result_source_id") is not None:
            return
        current["metadata"]["phase"] = phase
        source = current["metadata"]["stream_source_id"]
        self.project(entry, "", source_id=source, sealed=True)
        self.close_source(source)
        self._tool_entries.pop((call_id, attempt), None)

    def echo_user(self, text, widget, attachments=None):
        self.defer(self.begin_turn, text, [{"reference": str(path)} for path in attachments or ()], widget)

    def capture_media(self, kind, reference):
        if self.ready:
            self.defer(self.capture_surface, "media", "", {"media_kind": kind, "reference": reference})

    def permit_input(self, text=None):
        if self.input_gated:
            self.app._flash_hint(CAPACITY_TEXT if self.capacity_blocked else "History storage pending; input paused")
            return False
        if isinstance(text, str) and not text.lstrip().startswith("/"):
            from ..transcript.live import reserve_shell
            kinds = ("bash",) if text.lstrip().startswith("!") else ("user", "message")
            try:
                if not self._prepared_source_slots:
                    with self._workspace_lock:
                        self._workspace.resize(self.policy.projection_workspace_bytes(self._active_source_slots + 1))
                        self._active_source_slots += 1
                        self._prepared_source_slots = 1
                for kind in kinds:
                    if kind not in self._prepared_shells:
                        self._prepared_shells[kind] = reserve_shell(self, kind)
            except CapacityError:
                _log.debug("History fallback preserves the current view", exc_info=True)
                for lease in self._prepared_shells.values():
                    lease.release()
                self._prepared_shells.clear()
                if self._prepared_source_slots:
                    with self._workspace_lock:
                        self._active_source_slots -= self._prepared_source_slots
                        self._prepared_source_slots = 0
                        self._workspace.resize(self.policy.projection_workspace_bytes(self._active_source_slots))
                self.show_capacity()
                return False
        return True

    def construct_shell(self, kind, factory, *args, **kwargs):
        from ..transcript.live import reserve_shell
        try:
            lease = self._prepared_shells.pop(kind, None)
            if lease is None:
                lease = reserve_shell(self, kind, images=kwargs.get("images", 0))
            elif kind == "user" and kwargs.get("images", 0):
                lease.reservation.resize(lease.reservation.payload_bytes,
                                          widgets=lease.reservation.widgets + 1)
            return lease.construct(factory, *args, **kwargs)
        except CapacityError:
            self.show_capacity()
            raise

    def _release_capacity(self):
        """Coalesce pressure work while the source worker waits off the UI."""
        self.show_capacity()
        if self._capacity_release_task is not None and not self._capacity_release_task.done():
            return
        async def release():
            controller = getattr(self.app._output_panel, "history_window", None)
            if controller is not None:
                while self.ledger.available_bytes < self.policy.projection_workspace_bytes(self._active_source_slots + 1) - self._workspace.payload_bytes:
                    if not await controller.release_optional_capacity():
                        break
                    await asyncio.sleep(0)
        self._capacity_release_task = asyncio.create_task(release())

    def show_capacity(self):
        from ..transcript.capacity import CapacityStatus
        self.capacity_blocked = True
        panel = self.app._output_panel
        controls = panel.query(CapacityStatus)
        if controls:
            controls.first().display = True
        else:
            panel.mount(CapacityStatus(), before=panel._live_anchor())

    def clear_capacity(self):
        from ..transcript.capacity import CapacityStatus
        self.capacity_blocked = False
        for control in self.app._output_panel.query(CapacityStatus):
            control.display = False
        event = self._capacity_event
        if event is not None:
            event.set()

    async def prepare_close(self):
        if getattr(self.app.cli, "agent", None) is not None:
            self.app.cli.agent.interrupt()
        self.app._svc_bash.kill()
        await self.finish_close()

    def activate_reader(self):
        panel = self.app._output_panel
        panel.attach_history_window(self)
        if hasattr(self.app,'run_worker'):
            self.app.run_worker(self._show_archive_boundaries(),group='history-boundaries',exclusive=True)

    async def _show_archive_boundaries(self):
        from ..transcript.copy import _worker
        from ..transcript.navigation import HistoryBoundary
        from ..transcript.resources import CapacityError
        generation,store = self.generation,self.store
        charge = None
        operation = self.begin_history_operation()
        try:
            charge = self.ledger.reserve('lineage-read',self.policy.read_page_bytes,metadata=self.policy.page_entries)
            cursor = None
            text = None
            while True:
                page = await _worker(store.db.transcript_lineage_page,store.session_id,cursor,self.policy.page_entries)
                if generation!=self.generation or self.closed:
                    return
                if any(row['cycle'] or row['missing'] for row in page['records']):
                    text = 'History unavailable · compression ancestor unavailable'
                    break
                if text is None and any(row['interrupted'] for row in page['records']):
                    text = 'History interrupted · showing committed output'
                if not page['has_more']:
                    break
                cursor = page['cursor']
            if text is not None:
                panel = self.app._output_panel
                if not panel.query('#history-lineage-boundary'):
                    charge.resize(len(text.encode('utf-8')),widgets=1,metadata=1)
                    await panel.mount(HistoryBoundary(text,charge,id='history-lineage-boundary'),before=panel._live_anchor())
                    charge = None
        except asyncio.CancelledError:
            raise
        except CapacityError:
            _log.debug('Lineage marker capacity unavailable',exc_info=True)
            self.show_capacity()
        except Exception:
            _log.exception('Archive lineage unavailable')
            if generation==self.generation:
                self.app._flash_hint(HISTORY_UNAVAILABLE_TEXT,2)
        finally:
            self.end_history_operation(operation)
            if charge is not None:
                charge.release()

    def track_message(self, widget):
        turn = self.turn_id
        widget._history_turn_id = turn
        self._turn_widgets[turn] = widget
        controller = getattr(self.app._output_panel, "history_window", None)
        if turn is not None and controller is not None:
            self._post(controller.mount_turn, turn, widget)
        # Boundary capture reserves entries on another worker while shells bind.
        with self._lock:
            for entry_id, turn_id in self._entry_turn.items():
                if turn_id == turn and (turn is not None or self._entries[entry_id]["metadata"].get("projection_kind")):
                    self._post(self.bind_turn_entry, entry_id)

    def bind_turn_entry(self, entry_id):
        if entry_id not in self._entries:
            return
        turn_id = self._entry_turn.get(entry_id)
        if turn_id is None and self._entries[entry_id]["kind"] == "status":
            return
        widget = self._turn_widgets.get(turn_id)
        if turn_id is None and self._entries[entry_id]["metadata"].get("projection_kind"):
            widget = self.app._output_panel.current_message
        receipt = self._entries[entry_id]["committed"]
        if widget is not None and receipt is not None and receipt.done() and (turn_id is not None or self._entries[entry_id]["metadata"].get("projection_kind")):
            entries = getattr(widget, "_history_entries", {})
            entries[entry_id] = self._entries[entry_id]["revision"]
            widget._history_entries = entries
            widget._history_shell_only = True

    def bind_widget(self, widget, entry_id):
        self._entry_widgets[entry_id] = widget
        if entry_id not in self._entries:
            return
        widget._history_entries = {entry_id: self._entries[entry_id]["revision"]}
        widget._history_shell_only = True
        controller = getattr(self.app._output_panel, "history_window", None)
        if controller is not None and (hasattr(widget, "_body_pane") or type(widget).__name__ in ("UserMessagePanel", "BashOutputBlock")):
            controller.mount_body(entry_id, widget)
        view = getattr(widget, "_view_state", None) or getattr(widget, "_tool_call_view_state", None)
        if view is not None:
            view.archive_entry_id = entry_id
            view.arguments_source_id = self._entries[entry_id]["metadata"].get("arguments_source_id")

    def refresh_bindings(self):
        for entry_id, widget in self._entry_widgets.items():
            if entry_id not in self._entries:
                continue
            receipt = self._entries[entry_id]["committed"]
            if receipt is not None and receipt.done():
                widget._history_entries[entry_id] = self._entries[entry_id]["revision"]
        for entry_id in list(self._entries):
            self.bind_turn_entry(entry_id)

    def update_overrides(self, entry_id, kind, collapsed, presentation=None):
        """Publish display preferences without materializing archived body text."""
        with self._lock:
            descriptor = (self.store.lookup_entry(self.store.session_id, entry_id,
                source_session_id=self.store.session_id)
                or self.store.lookup_entry(self.store.session_id, entry_id))
            reasoning = (descriptor is not None and descriptor['kind'] == 'reasoning'
                         and descriptor['metadata'].get('channel') == 'reasoning')
            if reasoning:
                if (descriptor.get('source_session_id') != self.store.session_id
                        or type(collapsed) is not bool or kind is not None or presentation):
                    raise ValueError('Reasoning permits only an owned boolean collapse override')
                if descriptor['capture_id'] == self.capture_id:
                    return self.update_metadata(entry_id, {'user_collapse_override': collapsed})
                if not descriptor['sealed']:
                    return  # Earlier unsealed reasoning keeps a charged view-local choice only.
        if not getattr(self._ui_admission, "active", False):
            if reasoning:
                raise RuntimeError('Earlier reasoning overrides require deferred admission')
            return self.update_metadata(entry_id, dict(presentation or {}, user_kind_override=kind,
                                                      user_collapse_override=collapsed))
        if self.failed or self.writer.failed:
            raise CaptureStopped("Archive override admission stopped after storage failure")
        with self._lock:
            descriptor = self.store.lookup_entry(self.store.session_id, entry_id,
                                                 source_session_id=self.store.session_id)
            if (descriptor is None or descriptor.get("source_session_id") != self.store.session_id
                    or not (reasoning or descriptor["metadata"].get("projection_kind", descriptor["kind"]) == "code")):
                return self.update_metadata(entry_id, dict(presentation or {}, user_kind_override=kind,
                                                          user_collapse_override=collapsed))
            if not descriptor["sealed"]:
                return
            metadata = dict(descriptor["metadata"], user_collapse_override=collapsed)
            receipt = self._submit([dict(record="revision", entry_id=entry_id,
                revision=descriptor["current_revision"] + 1, sealed=True, inherit=True,
                metadata=metadata, segments=[])])
            # Deferred admission runs off the UI thread. Its existing tail orders choices.
            with self.writer.condition:
                while not receipt.done():
                    if self.writer.failed or self.writer.stopping:
                        raise RuntimeError("Archive override receipt failed")
                    self.writer.condition.wait(.05)
            receipt.result()
            entry = self._entries.get(entry_id)
            if entry is not None:
                entry.update(metadata=metadata, revision=descriptor["current_revision"] + 1,
                             committed=receipt)
            self._post(self.app._output_panel.history_window.schedule)
            return metadata

    def update_metadata(self, entry_id, updates):
        """Publish bounded display metadata for an entry of the current capture."""
        with self._lock:
            entry = self._entries.get(entry_id)
            descriptor = (self.store.lookup_entry(self.store.session_id, entry_id,
                source_session_id=self.store.session_id) if entry is None else None)
            if entry is None and (descriptor is None or descriptor["capture_id"] != self.capture_id):
                return  # Passive views from an earlier capture do not own live controls.
            metadata = dict(entry["metadata"] if entry is not None else descriptor["metadata"])
            if all(metadata.get(key) == value for key, value in updates.items()):
                return
            metadata.update(updates)
            revision = (entry["revision"] if entry is not None else descriptor["current_revision"]) + 1
            budget = self.store.descriptor_metadata_budget(entry_id, self.capture_id,
                turn_id=self._entry_turn.get(entry_id, descriptor.get("turn_id") if descriptor else self.turn_id),
                parent=entry["parent_entry_id"] if entry is not None else descriptor.get("parent_entry_id"),
                kind=entry["kind"] if entry is not None else descriptor["kind"], revision=revision)
            if "response_header" in metadata:
                header = dict(metadata["response_header"])
                metadata["response_header"] = header
                title = header["title"]
                header["title"] = ""
                if encoded_size_up_to(metadata, budget) > budget:
                    try:
                        raise ValueError("Response header exceeds metadata budget with an empty title")
                    except ValueError:
                        _log.exception("Response header storage failed")
                    return
                low, high = 0, len(title)
                while low < high:
                    middle = (low + high + 1) // 2
                    header["title"] = title[:middle]
                    if encoded_size_up_to(metadata, budget) <= budget:
                        low = middle
                    else:
                        high = middle - 1
                header["title"] = title[:low]
            sealed = entry["sealed"] if entry is not None else descriptor["sealed"]
            receipt = self._submit([dict(record="revision", entry_id=entry_id, revision=revision,
                                         sealed=sealed, inherit=True, metadata=metadata, segments=[])])
            if entry is not None:
                entry.update(metadata=metadata, revision=revision, committed=receipt)
            return metadata

    def update_turn_header(self, turn_id, header, generation):
        """Store final header evidence and assign its bounded title on the UI thread."""
        with self._lock:
            if generation != self.generation or turn_id != self._header_entry[0] or self._turn_widgets.get(turn_id) is None:
                return
            metadata = self.update_metadata(self._header_entry[1], {"response_header": header})
            if metadata is None:
                return
            title = metadata["response_header"]["title"]
            def assign():
                shell = self._turn_widgets.get(turn_id)
                if generation == self.generation and turn_id == self._header_entry[0] and shell is not None:
                    shell._response_rule.title_text = title
            self._post(assign)

    def unloadable(self, widget) -> bool:
        if self.failed or not self.ready or self.closed:
            return False
        turn = getattr(widget, "_history_turn_id", None)
        if turn is not None and turn == self.turn_id:
            return False
        entries = getattr(widget, "_history_entries", {})
        if self._ui_pending or not entries or self.pinned(widget):
            return False
        for source in list(self._sources.values()):
            if source["entry_id"] in entries and source["selection"] == "display":
                receipt = source["projection_future"]
                if source["projected"] < source["offset"] or receipt is None or not receipt.done():
                    return False
        return all((entry not in self._entries or (self._entries[entry].get("sealed", False)
                   and self._entries[entry].get("committed") is not None
                   and self._entries[entry]["committed"].done())) for entry in entries)

    def pinned(self, widget) -> bool:
        """Live controls, selection, focus, and modal targets retain their shell."""
        nodes = (widget, *widget.walk_children())
        focused = getattr(self.app, "focused", None)
        targets = [getattr(self.app, "_highlighted_candidate", None)]  # il-gal-exempt: Optional browse highlighting belongs to the app host.
        for modal in getattr(self.app, "_modal_stack", ()):
            targets.extend((getattr(modal, "_target", None), getattr(modal, "target", None)))
        tools = getattr(self.app, "_svc_tools", None)  # il-gal-exempt: The app installs services through its dynamic service registry.
        retry = getattr(tools, "_pending_retry", {}).values()
        for node in nodes:
            if node is focused or any(node is target for target in targets):
                return True
            if type(node).__name__ == "BashOutputBlock" and node.has_class("--running"):
                return True
            view = getattr(node, "_view_state", None) or getattr(node, "_tool_call_view_state", None)
            if view is not None and (getattr(view, "awaiting_user_input", False)
                    or any(view is pending for pending in retry)
                    or getattr(getattr(view, "state", None), "name", "") in
                    ("GENERATED", "PENDING", "STARTED", "STREAMING", "COMPLETING")):
                return True
            if getattr(node, "selection", None) is not None:
                return True
        return False

    async def detach_view(self, entry_id) -> bool:
        """Release an acknowledged terminal subtree through its existing hooks."""
        widget = self._entry_widgets.get(entry_id)
        if widget is None:
            panel = getattr(self.app, "_output_panel", None)
            if panel is not None:
                widget = next((node for node in panel.children
                               if entry_id in getattr(node, "_history_entries", {})), None)
        if widget is None or not self.unloadable(widget):
            return False
        nodes = (widget, *widget.walk_children())
        for node in nodes:
            node._styles_cache.clear()
            engine = getattr(node, "_response_engine", None)
            if engine is not None:
                engine.teardown()
            stop = getattr(node, "_stop_all_managed", None)
            if stop is not None:
                stop()
            self.app.workers.cancel_node(node)
        # Existing unmount hooks release axis/feedback subscriptions and image placements.
        await widget.remove()
        from ..transcript.live import release_live_shell
        for node in nodes:
            release_live_shell(node)
        tools = getattr(self.app, "_svc_tools", None)  # il-gal-exempt: The app installs services through its dynamic service registry.
        if tools is not None:
            tools.release_history_views(nodes)
        for key, reference in list(self._entry_widgets.items()):
            if any(reference is node for node in nodes):
                self._entry_widgets.pop(key, None)
        for key, reference in list(self._turn_widgets.items()):
            if any(reference is node for node in nodes):
                self._turn_widgets.pop(key, None)
        for name in ("_highlighted_candidate", "_browse_anchor", "_context_menu_target"):
            if any(getattr(self.app, name, None) is node for node in nodes):
                setattr(self.app, name, None)
        return True

    def wait_ui(self):
        if self._ui_pending and not getattr(self._ui_admission, "active", False) and threading.current_thread() is not threading.main_thread():
            async def wait():
                if self._ui_tail is not None:
                    await self._ui_tail
            asyncio.run_coroutine_threadsafe(wait(), self.app._event_loop).result()

    def flush_assistant(self):
        if self._assistant_source is None:
            return
        with self._lock:
            source = self._assistant_source
            try:
                # The registered parser protects its entries from cache pruning during the flush.
                self._parsers[source].finish()
                self._publish_tail(source, "assistant", closed=True)
            finally:
                self._parsers.pop(source, None)
            self._display_sealed[source] = self._sources[source]["offset"]
            self._assistant_source = None
            self._writer_committed()

    async def next_display(self) -> str | None:
        """Read committed source on a worker. A wakeup never contains source text."""
        self.display_event = getattr(self, "display_event", asyncio.Event())
        while not self.closed:
            self.display_event.clear()
            source_id = self._display_sources[0] if self._display_sources else None
            if source_id != self._display_source:
                self._display_source, self._display_cursor = source_id, 0
            if source_id is not None:
                controller = getattr(getattr(self.app, "_output_panel", None), "history_window", None)
                if controller is not None:
                    # The window paints projections. A durable cursor replaces raw re-reading.
                    source = self._sources[source_id]
                    receipt = source["projection_future"]
                    if receipt is not None and receipt.done() and receipt.exception() is None:
                        if source["projected"] > self._display_cursor:
                            self._display_cursor = source["projected"]
                            return ""
                else:
                    generation, session_id = self.generation, self.store.session_id
                    page = await asyncio.to_thread(self.store.read_source, source_id,
                                                   self._display_cursor, self.store.policy.read_page_bytes)
                    if generation != self.generation or session_id != self.store.session_id:
                        continue
                    if page.records:
                        self._display_cursor = page.cursor
                        return "".join(row["text"] for row in page.records)
                if self._display_sealed.get(source_id) == self._display_cursor:
                    with self._display_condition:
                        self._display_sources.popleft()
                        self._display_condition.notify_all()
                    self._display_sealed.pop(source_id, None)
                    self._display_source = None
                    return None
            await self.display_event.wait()
        return None

    def wait_display(self):
        if getattr(self.app, "_event_loop", None) is None:
            return
        with self._display_condition:
            while self._display_sources and not self.closed and not getattr(self.app, "_unmounting", False):
                if self.writer is not None and not self.writer.accepting:
                    return
                self._display_condition.wait(0.05)

    def wire_hooks(self, hooks):
        hooks.register("on_turn_end_any", self._turn_ended, owner=self, priority=100)

    def _turn_ended(self, **context):
        ingress = getattr(self.app, '_stream_ingress', None)
        if ingress is not None:
            ingress.submit_required(ingress.event('turn-end'))
        else:
            self.defer(self.close_turn)

    def close_turn(self):
        self.flush_assistant()
        if not getattr(self._ui_admission, "active", False):
            self.wait_display()
        if self._reasoning_source is not None:
            self.reasoning("close")
        self.turn_id = None

    def stop_admission(self):
        if self.writer is not None:
            self.writer.stop_admission()

    async def finish_close(self):
        policy = self.store.policy if self.store is not None else self.policy
        deadline = time.monotonic() + policy.shutdown_drain_ms / 1000
        ingress = getattr(self.app, '_stream_ingress', None)
        if ingress is not None:
            await asyncio.to_thread(ingress.close, deadline)
        self.stop_admission()
        if self.writer is None or self.closed:
            return
        self.generation += 1
        from ..transcript.copy import clear_copy_retry
        await clear_copy_retry(self)
        for overlay in self.app.query("HistorySearchOverlay") if hasattr(self.app, "query") else ():
            overlay.release_history_search()
        try:
            if self._ui_tail is not None:
                await asyncio.wait_for(asyncio.shield(self._ui_tail), max(0, deadline - time.monotonic()))
            self._draining = True
            def project_tails():
                try:
                    for parser in self._parsers.values():
                        parser.finish()
                    for source_id in tuple(self._sources):
                        self.close_source(source_id)
                    self._parsers.clear()
                except CapacityError:
                    raise
                except CaptureStopped:
                    # The deadline already stops internal admission; the raw prefix remains recoverable.
                    _log.debug("Archive projection drain stopped capture=%s", self.capture_id, exc_info=True)
                except Exception:
                    _log.exception("Archive projection drain failed capture=%s", self.capture_id,
                                   exc_info=_redacted_traceback())
                    self._writer_failed()
                    raise
            await asyncio.wait_for(asyncio.to_thread(project_tails), max(0, deadline - time.monotonic()))
            complete = await asyncio.to_thread(self.writer.finish, deadline, state="gap" if self._capture_gap else "complete")
            if not complete:
                _log.warning("Archive shutdown interrupted capture=%s", self.capture_id)
        except CapacityError:  # il-ex-1-exempt: redacted traceback retains frames without source content
            _log.warning("Archive shutdown projection capacity reached capture=%s", self.capture_id,
                         exc_info=_redacted_traceback())
            await asyncio.to_thread(self.writer.finish, deadline, state="interrupted")
        except TimeoutError:
            _log.warning("Archive shutdown deadline expired capture=%s", self.capture_id, exc_info=True)
            await asyncio.to_thread(self.writer.finish, deadline, state="interrupted")
        finally:
            self.closed = True
            for lease in self._prepared_shells.values():
                lease.release()
            self._prepared_shells.clear()
            controller = getattr(getattr(self.app, "_output_panel", None), "history_window", None)
            if controller is not None:
                controller.close()
                if controller._retirement_task is not None:
                    await controller._retirement_task
            if not self.writer.thread.is_alive():
                if ingress is not None:
                    ingress.retire_failed()
                self._workspace.release()
                self._capture_cache.release()

    def teardown(self):
        self.generation += 1
        self.closed = True
        self.stop_admission()


def producer_call_from_thread(app, callback, *args, **kwargs):
    """Submit stream events without waiting; preserve intentional control boundaries."""
    from textual.app import App
    from .stream_ingress import STREAM_CALLBACKS
    ingress = getattr(app, '_stream_ingress', None)
    if ingress is not None and getattr(callback, '__name__', '') in STREAM_CALLBACKS:
        return ingress.deliver(callback, *args, **kwargs)
    # il-cft-exempt: control paths retain intentional Textual and archive waits
    result = App.call_from_thread(app, callback, *args, **kwargs)
    app._svc_transcript.wait_ui()
    return result
