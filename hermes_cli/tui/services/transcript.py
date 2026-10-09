"""Ordered durable output capture, admission, and passive history lifecycle."""
from __future__ import annotations

import asyncio
from collections import deque
from concurrent.futures import Future
import logging
import hashlib
import json
import traceback
import weakref
import threading
import time
import uuid
from typing import Any, Callable

from .base import AppService
from ..transcript.policy import DEFAULT_MODE, POLICY, canonical_json, encoded_size, text_slices, projection_slices
from ..transcript.store import TranscriptStore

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
        self.operation = 0
        self.failed = False
        self.accepting = True
        self.stopping = False
        self.committed_operation = 0
        self.thread = threading.Thread(target=self._run, name="history-writer", daemon=True)
        self.thread.start()

    def submit(self, records: list[dict], *, internal: bool = False) -> Future:
        serialized = canonical_json(records)
        size = len(serialized.encode("utf-8"))
        records = json.loads(serialized)
        if size > self.policy.writer_batch_bytes:
            raise ValueError("Archive operation exceeds batch bound")
        with self.condition:
            while self.failed or self.pending_bytes + size > self.policy.writer_queue_bytes:
                if self.stopping or (not self.accepting and not internal):
                    raise CaptureStopped("Capture admission stopped")
                self.condition.wait(0.05)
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
                    self.condition.notify_all()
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
        self.mode = config.get("display", {}).get("output_history", {}).get("mode", DEFAULT_MODE)
        # Windowed mode is introduced by Spec B.
        self.enabled = self.mode == "paged"
        self.ready = not self.enabled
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
        self._entry_turn = {}
        self._entry_widgets = weakref.WeakValueDictionary()
        self._sources: dict[str, dict] = {}
        self._entries: dict[str, dict] = {}
        self._assistant_source: str | None = None
        self._reasoning_source: str | None = None
        self._tool_entries: dict[tuple[str, str | None], str] = {}
        self._tool_prior: dict[str, str] = {}
        self._child_reasoning = {}
        self._capture_gap = False
        self._ui_tail: asyncio.Task | None = None
        self._ui_admission = threading.local()
        self._ui_pending = 0
        self._notification_pending = False
        self._display_cursor = 0
        self._display_source: str | None = None
        self._display_done = False

    @property
    def input_gated(self) -> bool:
        return self.enabled and (not self.ready or self.failed or self._ui_pending > 0 or self.closed)

    def preflight(self) -> bool:
        """Run the CLI's session metadata owner on a worker, without a model call."""
        if not self.enabled:
            return True
        try:
            cli = self.app.cli
            db, session_id = cli.preflight_output_history()
            self.store = TranscriptStore(db, session_id)
            self.store.open_capture(self.capture_id)
            self.writer = ArchiveWriter(self.store, self.capture_id,
                                        self._writer_failed, self._writer_committed)
            self.ready = True
            self.failed = False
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
        def deliver():
            if not self.closed and generation == self.generation and not getattr(self.app, "_unmounting", False):
                fn(*args)
        try:
            loop.call_soon_threadsafe(deliver)
        except RuntimeError:
            # The loop is closed during shutdown; durable writes need no UI callback.
            _log.debug("Archive UI loop closed capture=%s", self.capture_id, exc_info=True)

    def _writer_failed(self) -> None:
        self.failed = True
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

    def _writer_committed(self) -> None:
        if self.writer is not None and not self.writer.pending:
            self.failed = False
            self._post(self._clear_failure)
        with self._notify_lock:
            if self._notification_pending:
                return
            self._notification_pending = True
        self._post(self._notify_display)

    def _notify_display(self) -> None:
        self._notification_pending = False
        self.refresh_bindings()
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

    def _clear_failure(self) -> None:
        from ..transcript.replay import StorageFailure
        for widget in self.app._output_panel.query(StorageFailure):
            widget.remove()

    async def retry(self) -> None:
        if self.writer is None:
            await asyncio.to_thread(self.preflight)
        else:
            self.writer.retry()
            deadline = time.monotonic() + POLICY.shutdown_drain_ms / 1000
            if await asyncio.to_thread(self.writer.drain, deadline):
                self.failed = False
                self._clear_failure()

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
        if not self.enabled or self.closed:
            return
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
            entry_id = str(uuid.uuid4())
            self._submit([dict(record="entry", entry_id=entry_id, kind=kind,
                               turn_id=self.turn_id, parent_entry_id=parent)])
            self._entries[entry_id] = dict(revision=0, segments=0, segment_hashes={}, ranges=[],
                                           metadata=metadata or {}, committed=None)
            if encoded_size(self._entries[entry_id]["metadata"]) > min(self.store.policy.descriptor_metadata_bytes, self.store.policy.read_page_bytes - 2048):
                full_metadata = self._entries[entry_id]["metadata"]
                self._entries[entry_id]["metadata"] = {}
                metadata_source = self.reserve_source(entry_id, "metadata", "nondisplay")
                self.append_source(metadata_source, canonical_json(full_metadata))
                self._entries[entry_id]["metadata"] = {"metadata_source_id": metadata_source,
                                                        "formatting_fallback": "plain-text"}
            self._entry_turn[entry_id] = self.turn_id
            self._post(self.bind_turn_entry, entry_id)
            return entry_id

    def reserve_source(self, entry_id: str, source_type: str,
                       selection: str = "display") -> str:
        with self._lock:
            source_id = str(uuid.uuid4())
            self._submit([dict(record="source", source_id=source_id, source_type=source_type,
                               display_selection=selection, recovery_entry_id=entry_id)])
            self._sources[source_id] = dict(entry_id=entry_id, offset=0, chunk_seq=0, selection=selection, projected=0, projection_future=None)
            return source_id

    def append_source(self, source_id: str, text: str, *, internal=False) -> tuple[int, int]:
        with self._lock:
            source = self._sources[source_id]
            start = source["offset"]
            for part in text_slices(text, min(self.store.policy.source_chunk_bytes, self.store.policy.writer_batch_bytes // 8)):
                self._submit([dict(record="chunk", source_id=source_id, text=part,
                                   start_byte=source["offset"], chunk_seq=source["chunk_seq"])],
                             internal=internal)
                source["offset"] += len(part.encode("utf-8"))
                source["chunk_seq"] += 1
            return start, source["offset"]

    def project(self, entry_id: str, text: str, *, source_id=None, start=0, end=None,
                replace=False, annotations=None, continuation=None, sealed=False, internal=False, advance_cursor=True):
        internal = internal or self._draining
        with self._lock:
            entry = self._entries[entry_id]
            metadata = entry["metadata"]
            annotations = annotations or []
            continuation = continuation or {}
            policy = self.store.policy
            if encoded_size(annotations) + encoded_size(continuation) > min(policy.descriptor_metadata_bytes, policy.read_page_bytes - 2048):
                annotations, continuation = [], {"formatting_fallback": "plain-text"}
            if source_id is not None:
                end = self._sources[source_id]["offset"] if end is None else end
                ranges = [dict(source_id=source_id, start_byte=start, end_byte=end)]
            else:
                ranges = entry["ranges"]
            position = 0 if replace else entry["segments"]
            revision = entry["revision"] + 1
            self._submit([dict(record="stage_revision", entry_id=entry_id, revision=revision,
                               sealed=sealed, inherit=True, metadata=metadata, ranges=ranges)], internal=internal)
            # JSON escaping can expand each source character to six bytes.
            text_limit = min(policy.source_chunk_bytes, (policy.read_page_bytes - 2048) // 6,
                             (policy.writer_batch_bytes - policy.descriptor_metadata_bytes - 2048) // 6)
            character_offset = 0
            hashes = dict(entry["segment_hashes"])
            for part in projection_slices(text, max(4, text_limit), policy.segment_rows):
                clipped = [dict(annotation, start=max(0, annotation["start"] - character_offset),
                                end=min(len(part), annotation["end"] - character_offset))
                           for annotation in annotations
                           if annotation["start"] < character_offset + len(part) and annotation["end"] > character_offset]
                segment = dict(segment_id=str(uuid.uuid4()), segment_seq=position, text=part,
                               annotations=clipped, continuation=continuation, source_ranges=ranges,
                               logical_rows=part.count("\n") + (not part.endswith("\n")))
                semantic = {key: value for key, value in segment.items()
                            if key not in ("segment_id", "source_ranges")}
                semantic["source_ids"] = [value["source_id"] for value in ranges]
                fingerprint = hashlib.sha256(canonical_json(semantic).encode()).hexdigest()
                if not replace or hashes.get(position) != fingerprint:
                    self._submit([dict(record="stage_segment", entry_id=entry_id, revision=revision,
                                       segments=[segment])], internal=internal)
                    hashes[position] = fingerprint
                position += 1
                character_offset += len(part)
            records = [dict(record="publish_revision", entry_id=entry_id, revision=revision,
                            truncate_segments=position, segments=[])]
            if advance_cursor and source_id is not None and end is not None:
                records.append(dict(record="projected", source_id=source_id, entry_id=entry_id, end_byte=end))
            last = self._submit(records, internal=internal)
            entry["revision"] = revision
            entry["segments"] = position
            entry["segment_hashes"] = {key: value for key, value in hashes.items() if key < position}
            entry["ranges"] = ranges
            entry["committed"] = last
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
        return entry_id

    def begin_turn(self, text: str, attachments: list[dict] | None = None, widget=None) -> str:
        self.flush_assistant()
        self.wait_display()
        with self._lock:
            self.turn_id = str(uuid.uuid4())
            self.capture_started = True
            self._assistant_source = None
            self._tool_prior.clear()
            entry = self.capture_surface("user", text, {"attachments": attachments or []})
            if widget is not None:
                self._post(self.bind_widget, widget, entry)
            return entry

    def write_assistant(self, text: str) -> None:
        """Called before IO's display queue; startup chrome bypasses capture."""
        if not self.enabled or not self.ready:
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

    def reasoning(self, action: str, text: str = "", parent_id=None) -> None:
        from ..transcript.parser import ArchiveParser
        source = self._child_reasoning.get(parent_id) if parent_id is not None else self._reasoning_source
        if action == "open" or source is None:
            entry = self.reserve_entry("reasoning", parent=self._tool_prior.get(parent_id),
                                       metadata={"title": text if action == "open" else "Reasoning", "channel": "reasoning",
                                                 "display_state": "recorded", "close_status": "open"})
            source = self.reserve_source(entry, "reasoning")
            self._parsers[source] = ArchiveParser(self, source)
            if parent_id is None:
                self._reasoning_source = source
            else:
                self._child_reasoning[parent_id] = source
        if action == "append":
            self.append_source(source, text)
            self._parsers[source].accept(text)
        elif action == "close":
            self._entries[self._parsers[source].initial_entry]["metadata"]["close_status"] = "complete"
            self._parsers.pop(source).finish()
            if parent_id is None:
                self._reasoning_source = None
            else:
                self._child_reasoning.pop(parent_id, None)

    def nested_start(self, subagent_id, parent_id):
        if parent_id in self._tool_prior:
            self._tool_prior[subagent_id] = self._tool_prior[parent_id]

    def nested_response(self, subagent_id, text):
        self.capture_surface("response", text, parent=self._tool_prior.get(subagent_id))

    def tool_start(self, call_id, attempt, name, args, parent_id=None, widget=None):
        with self._lock:
            parent = self._tool_prior.get(parent_id)
            metadata = {"tool_name": name, "attempt": attempt,
                        "retry_of_entry_id": self._tool_prior.get(call_id), "phase": "STARTED"}
            entry = self.reserve_entry("tool", parent=parent, metadata=metadata)
            args_source = self.reserve_source(entry, "arguments", "nondisplay")
            self.append_source(args_source, canonical_json(args))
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
            self.project(entry, "\n".join(display_lines), source_id=source, replace=True, sealed=True)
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

    def echo_user(self, text, widget, attachments=None):
        if self.enabled:
            self.defer(self.begin_turn, text, [{"reference": str(path)} for path in attachments or ()], widget)

    def capture_media(self, kind, reference):
        if self.enabled and self.ready:
            self.defer(self.capture_surface, "media", "", {"media_kind": kind, "reference": reference})

    def permit_input(self):
        if self.input_gated:
            self.app._flash_hint("History storage pending; input paused")
            return False
        return True

    async def prepare_close(self):
        self.stop_admission()
        if self.enabled:
            if getattr(self.app.cli, "agent", None) is not None:
                self.app.cli.agent.interrupt()
            self.app._svc_bash.kill()
            await self.finish_close()

    def activate_reader(self):
        from ..transcript.replay import ManualHistoryReader
        panel = self.app._output_panel
        if not panel.query(ManualHistoryReader):
            panel.mount(ManualHistoryReader(self), before=panel.children[0] if panel.children else None)

    def track_message(self, widget):
        self._turn_widgets[self.turn_id] = widget
        for entry_id, turn_id in self._entry_turn.items():
            if turn_id == self.turn_id and self._entries[entry_id]["metadata"].get("projection_kind"):
                self._post(self.bind_turn_entry, entry_id)

    def bind_turn_entry(self, entry_id):
        turn_id = self._entry_turn.get(entry_id)
        widget = self._turn_widgets.get(turn_id)
        if turn_id is None and self._entries[entry_id]["metadata"].get("projection_kind"):
            widget = self.app._output_panel.current_message
        receipt = self._entries[entry_id]["committed"]
        if widget is not None and receipt is not None and receipt.done() and self._entries[entry_id]["metadata"].get("projection_kind"):
            entries = getattr(widget, "_history_entries", {})
            entries[entry_id] = self._entries[entry_id]["revision"]
            widget._history_entries = entries

    def bind_widget(self, widget, entry_id):
        self._entry_widgets[entry_id] = widget
        widget._history_entries = {entry_id: self._entries[entry_id]["revision"]}

    def refresh_bindings(self):
        for entry_id, widget in self._entry_widgets.items():
            receipt = self._entries[entry_id]["committed"]
            if receipt is not None and receipt.done():
                widget._history_entries[entry_id] = self._entries[entry_id]["revision"]
        for entry_id in list(self._entries):
            self.bind_turn_entry(entry_id)

    def unloadable(self, widget) -> bool:
        entries = getattr(widget, "_history_entries", {})
        if self._ui_pending or not entries:
            return False
        for source in list(self._sources.values()):
            if source["entry_id"] in entries and source["selection"] == "display":
                receipt = source["projection_future"]
                if source["projected"] < source["offset"] or receipt is None or not receipt.done():
                    return False
        return all(self._entries.get(entry, {}).get("committed") is not None
                   and self._entries[entry]["committed"].done() for entry in entries)

    def wait_ui(self):
        if self._ui_pending and not getattr(self._ui_admission, "active", False) and threading.current_thread() is not threading.main_thread():
            async def wait():
                if self._ui_tail is not None:
                    await self._ui_tail
            asyncio.run_coroutine_threadsafe(wait(), self.app._event_loop).result()

    def flush_assistant(self):
        if not self.enabled or self._assistant_source is None:
            return
        with self._lock:
            source = self._assistant_source
            self._parsers.pop(source).finish()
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
                page = await asyncio.to_thread(self.store.read_source, source_id,
                                               self._display_cursor, self.store.policy.read_page_bytes)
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
        if self.enabled:
            hooks.register("on_turn_end_any", self._turn_ended, owner=self, priority=100)

    def _turn_ended(self, **context):
        self.defer(self.close_turn)

    def close_turn(self):
        self.flush_assistant()
        self.wait_display()
        if self._reasoning_source is not None:
            self.reasoning("close")
        self.turn_id = None

    def stop_admission(self):
        if self.writer is not None:
            self.writer.stop_admission()

    async def finish_close(self):
        if not self.enabled or self.writer is None:
            return
        deadline = time.monotonic() + self.store.policy.shutdown_drain_ms / 1000
        self.generation += 1
        try:
            if self._ui_tail is not None:
                await asyncio.wait_for(asyncio.shield(self._ui_tail), max(0, deadline - time.monotonic()))
            self._draining = True
            def project_tails():
                try:
                    for parser in self._parsers.values():
                        parser.finish()
                    self._parsers.clear()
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
        except TimeoutError:
            _log.warning("Archive shutdown deadline expired capture=%s", self.capture_id, exc_info=True)
            await asyncio.to_thread(self.writer.finish, deadline, state="interrupted")
        finally:
            self.closed = True

    def teardown(self):
        self.generation += 1
        self.closed = True
        self.stop_admission()


def producer_call_from_thread(app, callback, *args, **kwargs):
    """Use Textual's thread boundary, then wait for archive admission on the producer."""
    from textual.app import App
    # il-cft-exempt: propagate Textual boundary errors to the caller; only producer threads wait for archive admission
    result = App.call_from_thread(app, callback, *args, **kwargs)
    app._svc_transcript.wait_ui()
    return result
