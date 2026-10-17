"""Bounded reader handoff with worker-owned capture and event-loop projection."""
from __future__ import annotations

import asyncio
import copy
from contextlib import nullcontext
from collections import deque
from dataclasses import dataclass, fields, is_dataclass, replace
import logging
import threading
import time
import weakref
from enum import Enum
from typing import Any
from types import SimpleNamespace

from ..transcript.policy import encoded_size_up_to
from ..transcript.resources import CapacityError, CAPACITY_TEXT, utf8_size
from .transcript import CaptureStopped, _redacted_traceback, _ArchiveTraceFilter

_log = logging.getLogger(__name__)
_log.addFilter(_ArchiveTraceFilter())

# Compatibility exports cite the shared frame policy.
from ..animation import FRAME_POLICY
DRAIN_EVENTS = FRAME_POLICY.projection_events
DRAIN_SECONDS = FRAME_POLICY.projection_seconds
STREAM_CALLBACKS = frozenset((
    'open_reasoning', 'append_reasoning', 'close_reasoning',
    'open_tool_generation', 'append_generation_args_delta',
    'start_tool_call', 'append_tool_output', 'complete_tool_call',
    'cancel_tool_call', 'handle_subagent_event',
    'mark_response_stream_started', 'mark_response_stream_delta',
    'pause_response_stream', '_safe_widget_call', 'set_plan_batch',
    'show_guardrail_banner', '_trigger_git_poll',
))

# ORD-2: these events seal assistant prose before reserving their own entry.
MOUNTING_KINDS = frozenset(('open_tool_generation', 'start_tool_call', 'open_reasoning'))


def _is_order_boundary(event):
    return event.kind in MOUNTING_KINDS and not event.payload[1].get('parent_id')


def _original_preview_key(event):
    """GPR-3: preview key of the pre-repair generation a start adopts, or None."""
    if event.kind != 'start_tool_call' or event.generation_index is None:
        return None
    generated_name = event.payload[1].get('generated_name')
    if generated_name is None:
        return None
    return replace(event, attempt=None, tool_name=generated_name).preview_key


def _generation_cancel(kind, payload):
    """SLI-3: a cancellation of an unstarted generation slot, with no runtime ID or attempt."""
    if kind != 'cancel_tool_call':
        return False
    args, kwargs = payload
    return (kwargs.get('gen_index') is not None and (not args or args[0] is None)
            and kwargs.get('tool_call_id') is None)


class StreamDeliveryError(CaptureStopped):
    """Required reader content failed admission; the response must stop."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Acceptance:
    accepted: bool
    sequence: int | None = None
    reason: str | None = None
    transition_token: str | None = None

    def require(self):
        if not self.accepted and self.reason != 'preview-omitted':
            raise StreamDeliveryError(self.reason or 'Stream admission stopped')
        return self


@dataclass(frozen=True)
class LiveOutput:
    text: str | None
    release: Any


@dataclass(frozen=True)
class StreamEvent:
    session_id: str | None
    session_generation: int
    capture_generation: str
    turn_id: str | None
    attempt: str | None
    sequence: int
    kind: str
    source_id: Any
    payload: tuple
    callback: Any = None
    generation_index: int | None = None
    tool_name: str | None = None
    created_at: float = 0.0

    @property
    def preview_key(self):
        return (self.session_id, self.session_generation, self.capture_generation,
                self.turn_id, self.attempt, self.generation_index, self.tool_name)


@dataclass
class _Pending:
    event: StreamEvent
    charge: Any
    workspace: Any
    source_slots: int
    size: int
    # Deltas are appended under the insertion lock and joined outside that lock.
    deltas: list[str] | None = None
    projection_payload: tuple | None = None
    order_after: str | None = None
    order_sequence: int | None = None
    order_gap: int = 0
    selected_generation: Any = None
    discarded_generation: Any = None


class StreamIngress:
    """One bounded admission worker per app; submission never waits for consumers."""

    def __init__(self, app):
        self.app = app
        self.condition = threading.Condition(threading.RLock())
        self.pending = deque()
        self.projection = deque()
        self.sequence = 0
        self.completed = 0
        self.inflight = 0
        self.lineage = {}
        self.reader_bindings = weakref.WeakKeyDictionary()
        self.reader_charges = weakref.WeakKeyDictionary()
        self.turn_binding = None
        self.gap_recorded = False
        self.gap_receipt = None
        self.failed_items = []
        self.retained = 0
        self.payload_bytes = 0
        self.queued_sources = 0
        self.failure = None
        self.transition_token = None
        self.accepting = True
        self.stopping = False
        self.wake_pending = False
        self.applying = False
        self._projection_barrier = None
        self._projection_barrier_token = None
        self._projection_barrier_identity = None
        self.mount_order_after = None
        self.mount_order_sequence = None
        self.mount_order_gap = None
        self.generation_mounts = {}
        self.attempts = {}
        self.started_at = {}
        self.omitted = set()
        self.previews_disabled = False
        self.sealed = set()
        self.preview_slots = {}
        self.planned_sources = set()
        self.live_output = {}
        self.thread = threading.Thread(target=self._run, name='stream-admission', daemon=True)
        self.thread.start()

    @property
    def transcript(self):
        return self.app._svc_transcript

    def _identity(self):
        history = self.transcript
        return (history.store.session_id if history.store is not None else getattr(self.app.cli, 'session_id', None),
                history.generation, history.capture_id, history.turn_id)

    def bind_turn(self):
        with self.condition:
            identity = self._identity()
            if self.turn_binding != identity:
                self._clear_generation_mounts()
            self.turn_binding = identity
        self.bind_reader(force=True)

    def bind_reader(self, *, force=False):
        thread = threading.current_thread()
        identity = self.turn_binding or self._identity()
        size = self._size(identity, self.transcript.policy.descriptor_metadata_bytes)
        try:
            with self.condition:
                if thread in self.reader_bindings and not force:
                    return
                old_charge = self.reader_charges.get(thread)
                if old_charge is None or old_charge.ledger is not self.transcript.ledger:
                    if len(self.reader_bindings) >= self.transcript.policy.metadata_cache_entries and thread not in self.reader_bindings:
                        raise CapacityError(CAPACITY_TEXT)
                    if old_charge is not None:
                        old_charge.release()
                    charge = self.transcript.ledger.reserve('stream-reader-identity', size, metadata=1)
                    self.reader_charges[thread] = charge
                    weakref.finalize(thread, charge.release)
                self.reader_bindings[thread] = identity
        except CapacityError:
            self.fail('capacity')
            raise StreamDeliveryError('capacity')

    def event(self, kind, args=(), kwargs=None, callback=None):
        """Detach producer values before the insertion lock, using policy sizing."""
        if kind == '_safe_widget_call':
            # The reader only uses this helper for OutputPanel.flush_live.
            if args[-1] != 'flush_live':
                raise StreamDeliveryError('Unsupported stream widget action')
            return self.event('flush')
        generation_index = args[0] if kind in ('open_tool_generation', 'append_generation_args_delta') else None
        if kind == 'start_tool_call' and len(args) > 3:
            generation_index = args[3]
        tool_name = args[1] if generation_index is not None else None
        if kind == 'append_generation_args_delta':
            # The accumulator owns complete arguments. Only delta and count cross here.
            args = (*args[:3], utf8_size(args[3]) if isinstance(args[3], str) else args[3])
        kwargs = dict(kwargs or {})
        if kind == 'start_tool_call':
            kwargs.update(self.lineage.get(kwargs.get('attempt'), {}))
        payload = (args, kwargs)
        call_id = args[0] if args and kind in ('start_tool_call', 'append_tool_output', 'complete_tool_call', 'cancel_tool_call') else generation_index
        if _generation_cancel(kind, payload):
            # The preview key matches the blocked slot's argument deltas.
            generation_index, tool_name, call_id = kwargs['gen_index'], kwargs.get('generated_name'), None
        with self.condition:
            identity = self.reader_bindings.get(threading.current_thread())
        identity = identity or self._identity()
        return StreamEvent(*identity,
            (kwargs or {}).get('attempt'), 0, kind, call_id, payload, callback,
            generation_index, tool_name, time.monotonic())

    def deliver(self, callback, *args, **kwargs):
        return self.submit_required(self.event(callback.__name__, args, kwargs, callback))

    def submit_required(self, event):
        result = self.submit(event)
        if not result.accepted and result.reason not in ('preview-omitted', 'stale'):
            agent = getattr(getattr(self.app, 'cli', None), 'agent', None)
            if agent is not None:
                agent.interrupt()
        return result.require()

    def register_retry(self, attempt, entry_id, parent_id):
        # The UI detaches lineage before launching the runtime retry worker.
        self.lineage[attempt] = dict(retry_of_entry_id=entry_id, parent_id=parent_id)

    def submit(self, event, *, pipe=False):
        history = self.transcript
        limit = min(history.policy.writer_queue_bytes, history.policy.resident_payload_bytes)
        size = limit + 1
        charge = None
        try:
            size = self._size(event.payload, limit)
            if size > limit:
                return self._insert(event, size, None, pipe=pipe)
            charge = history.ledger.reserve('stream-detach', size)
            detached = replace(event, payload=copy.deepcopy(event.payload))
            return self._insert(detached, size, charge, pipe=pipe)
        except CapacityError:  # il-ex-1-exempt: optional capacity loss is omitted while required loss fails the stream
            # Nonwaiting reservation failure follows the required or optional policy.
            return self._insert(event, size, None, pipe=pipe)
        except Exception:
            _log.error('Stream detachment failed', exc_info=_redacted_traceback())
            self.fail('storage')
            raise StreamDeliveryError('storage') from None
        finally:
            if charge is not None and charge.owner != 'stream-handoff-queued':
                charge.release()

    def submit_pipe(self, event):
        """Local pipe producers retain interruptible backpressure outside the reader."""
        while True:
            result = self.submit(event, pipe=True)
            if result.reason != 'pipe-pressure':
                return result.require()
            with self.condition:
                if not self.accepting or self.transition_token is not None:
                    raise StreamDeliveryError('Pipe admission stopped')
                self.condition.wait(0.05)

    def _insert(self, event, size, charge, *, pipe=False):
        history = self.transcript
        policy = history.policy
        optional = event.kind == 'append_generation_args_delta'
        limit = min(policy.writer_queue_bytes, policy.resident_payload_bytes)
        # Reserve source creation headroom before accepting payloads. Each tool start
        # needs argument and stream sources; completion can also introduce stderr.
        source_slots = {'start_tool_call': 2, 'complete_tool_call': 3,
                        'assistant': 1, 'open_reasoning': 1,
                        'append_reasoning': 1, 'handle_subagent_event': 3}.get(event.kind, 0) if history.enabled and history.ready and history.capture_started else 0
        source_key = (event.session_generation, event.capture_generation, event.turn_id,
                      'assistant' if event.kind == 'assistant' else
                      'reasoning' if event.kind in ('open_reasoning', 'append_reasoning') else
                      (event.kind, event.source_id, event.attempt, event.sequence))
        rejected = None
        with self.condition:
            if self.transition_token is not None:
                return Acceptance(False, reason='transition-gated', transition_token=self.transition_token)
            if not self._current(event):
                return Acceptance(False, reason='stale')
            if not self.accepting:
                return Acceptance(False, reason='stream-stopped')
            if event.kind == 'flush' or _is_order_boundary(event):
                self.planned_sources.discard((*source_key[:3], 'assistant'))
            if event.kind == 'close_reasoning':
                self.planned_sources.discard((*source_key[:3], 'reasoning'))
            if event.kind in ('assistant', 'open_reasoning', 'append_reasoning') and source_key in self.planned_sources:
                source_slots = 0
            self.sequence += 1
            event = replace(event, sequence=self.sequence)
            if event.kind == 'start_tool_call' and event.generation_index is not None:
                self.sealed.add(replace(event, attempt=None).preview_key)
                original = _original_preview_key(event)
                if original is not None:
                    self.sealed.add(original)
            if _generation_cancel(event.kind, event.payload):
                # SLI-3: deltas admitted after the cancellation are omitted until it projects.
                self.sealed.add(event.preview_key)
            if optional and event.preview_key in self.sealed:
                return Acceptance(False, event.sequence, 'preview-omitted')
            if optional and (self.previews_disabled or event.preview_key in self.omitted):
                return Acceptance(False, event.sequence, 'preview-omitted')
            if optional:
                candidates = (self.pending[-1] if self.pending else None,
                              self.projection[-1] if self.projection else None)
                tail = next((item for item in candidates if item is not None
                             and item.event.kind == event.kind and item.event.preview_key == event.preview_key), None)
                # Do not combine across a different identity or lifecycle boundary.
                if tail is not None and tail.event.sequence == event.sequence - 1:
                    try:
                        extra = size
                        if tail.size + extra > policy.specialized_payload_bytes or self.payload_bytes + extra > limit:
                            raise CapacityError(CAPACITY_TEXT)
                        if charge is None:
                            raise CapacityError(CAPACITY_TEXT)
                        with history.ledger.lock:
                            charge.release()
                            tail.charge.resize(tail.size + extra)
                        tail.size += extra
                        self.payload_bytes += extra
                        tail.deltas.append(event.payload[0][2])
                        tail.event = replace(tail.event, sequence=event.sequence,
                                             payload=(tail.event.payload[0][:3] + (event.payload[0][3],), {}))
                        return Acceptance(True, event.sequence)
                    except CapacityError:  # il-ex-1-exempt: optional preview loss reconstructs from complete arguments
                        # Missing previews are reconstructed from final arguments at start.
                        self._omit(event.preview_key)
                        return Acceptance(False, event.sequence, 'preview-omitted')
                if event.preview_key in self.preview_slots:
                    self._omit(event.preview_key)
                    return Acceptance(False, event.sequence, 'preview-omitted')
            workspace = None
            try:
                if charge is None:
                    raise CapacityError(CAPACITY_TEXT)
                if self.retained >= policy.stream_ingress_events or self.payload_bytes + size > limit:
                    raise CapacityError(CAPACITY_TEXT)
                if optional and size > policy.specialized_payload_bytes:
                    raise CapacityError(CAPACITY_TEXT)
                with history._workspace_lock:
                    workspace = history.ledger.reserve('ingress-source-workspace',
                        policy.projection_workspace_bytes(source_slots) + (policy.descriptor_metadata_bytes if source_slots else 0))
                    charge.transfer('stream-handoff-queued')
                    self.queued_sources += source_slots
                item = _Pending(event, charge, workspace, source_slots, size,
                                [event.payload[0][2]] if optional else None)
                if source_slots and event.kind in ('assistant', 'open_reasoning', 'append_reasoning'):
                    self.planned_sources.add(source_key)
                self.pending.append(item)
                if optional:
                    self.preview_slots[event.preview_key] = item
                self.payload_bytes += size
                self.retained += 1
                self.condition.notify_all()
                return Acceptance(True, event.sequence)
            except CapacityError:  # il-ex-1-exempt: optional preview loss is omitted while required loss latches interruption
                # Required loss is explicit; omitted previews rebuild at final start.
                if workspace is not None:
                    workspace.release()
                if charge is not None:
                    charge.release()
                if pipe and size <= limit:
                    return Acceptance(False, event.sequence, 'pipe-pressure')
                if optional:
                    self._omit(event.preview_key)
                    return Acceptance(False, event.sequence, 'preview-omitted')
                rejected = self._latch_locked(event.sequence, 'capacity')
        if rejected:
            self._report_failure()
        return Acceptance(False, event.sequence, 'capacity')

    @staticmethod
    def _size(value, limit):
        """Count the owner's JSON size without copying rejected producer containers."""
        size = 0

        def count(item):
            nonlocal size
            if size > limit:
                return
            if isinstance(item, Enum):
                item = item.value
            if is_dataclass(item):
                pairs = ((field.name, getattr(item, field.name)) for field in fields(item))
            elif isinstance(item, dict):
                pairs = item.items()
            else:
                pairs = None
            if pairs is not None:
                size += 2
                for index, (key, part) in enumerate(pairs):
                    if not isinstance(key, str):
                        # The canonical owner rejects unsupported semantic keys.
                        encoded_size_up_to({key: None}, max(4, limit))
                    size += 1 + bool(index)
                    count(key)
                    count(part)
                    if size > limit:
                        break
            elif isinstance(item, (list, tuple)):
                size += 2
                for index, part in enumerate(item):
                    size += bool(index)
                    count(part)
                    if size > limit:
                        break
            else:
                size += encoded_size_up_to(item, max(0, limit - size))

        count(value)
        return min(size, limit + 1) * 4

    def _omit(self, key):
        if len(self.omitted) < self.transcript.policy.stream_ingress_events:
            self.omitted.add(key)
        else:
            self.previews_disabled = True

    def _latch_locked(self, sequence, reason):
        self.accepting = False
        if self.failure is not None:
            return False
        self.failure = (sequence, reason)
        self.condition.notify_all()
        return True

    def fail(self, reason='storage'):
        with self.condition:
            first = self._latch_locked(self.sequence + 1, reason)
        if first:
            self._report_failure()

    def _report_failure(self):
        history = self.transcript
        history._capture_gap = True
        agent = getattr(getattr(self.app, 'cli', None), 'agent', None)
        if agent is not None:
            agent.interrupt()
        history._post(history.show_capacity if self.failure[1] == 'capacity' else history._show_failure)
        try:
            raise StreamDeliveryError(self.failure[1])
        except StreamDeliveryError:  # il-ex-1-exempt: log the redacted traceback without exposing payloads
            _log.error('Stream handoff interrupted generation=%d rejected_sequence=%d reason=%s',
                       history.generation, *self.failure, exc_info=_redacted_traceback())

    def _current(self, event, *, closed_turn=False):
        history = self.transcript
        session_id = history.store.session_id if history.store is not None else getattr(self.app.cli, 'session_id', None)
        return (event.session_id == session_id and event.session_generation == history.generation
                and event.capture_generation == history.capture_id
                and (event.turn_id == history.turn_id or (closed_turn and history.turn_id is None)))

    def _valid_attempt(self, event):
        if event.kind not in ('start_tool_call', 'append_tool_output', 'complete_tool_call', 'cancel_tool_call'):
            return True
        if _generation_cancel(event.kind, event.payload):
            return True  # SLI-3: an unstarted generation has no execution attempt.
        key =(event.session_generation, event.capture_generation, event.turn_id, event.source_id)
        if event.kind == 'start_tool_call':
            previous = self.attempts.get(key)
            if event.attempt is not None and previous is not None and previous[0] == event.attempt:
                return False
            self.attempts[key] = (event.attempt, True)
            self.started_at[key] = event.created_at
            self.lineage.pop(event.attempt, None)
            return True
        current = self.attempts.get(key)
        if current is None or current != (event.attempt, True):
            return False
        if event.kind in ('complete_tool_call', 'cancel_tool_call'):
            self.attempts.pop(key, None)
        return True

    def _clear_generation_mounts(self):
        for _anchor, _sequence, charge in self.generation_mounts.values():
            charge.release()
        self.generation_mounts.clear()

    def _remove_generation_mount(self, key):
        record = self.generation_mounts.pop(key, None)
        if record is not None:
            record[2].release()
        return record

    def _select_generation_mount(self, event, item):
        """Use the same GENERATED selection rule as the rendering service."""
        from .tools import select_generation_candidate, ToolCallState
        by_index, queues = {}, {}
        for key, (_anchor, sequence, _charge) in self.generation_mounts.items():
            if key[:4] != event.preview_key[:4]:
                continue
            index, name = key[-2:]
            by_index[index] = SimpleNamespace(tool_name=name, state=ToolCallState.GENERATED,
                                              generation_sequence=sequence, preview_key=key)
            queues.setdefault(name, []).append(index)
        selected, discard = select_generation_candidate(
            by_index, queues, event.payload[0][1], event.generation_index,
            event.payload[1].get('generated_name'), event.payload[1].get('is_retry', False),
            exact_only=event.payload[1].get('exact_only', False))
        for decision, field in ((selected, 'selected_generation'), (discard, 'discarded_generation')):
            if decision is not None:
                record = by_index[decision[0]]
                setattr(item, field, (record.preview_key, decision[1]))
                mount = self._remove_generation_mount(record.preview_key)
                if field == 'selected_generation':
                    item.order_sequence = mount[1]
                    return mount[0]
        return item.order_after

    def _capture(self, event, item=None):
        history = self.transcript
        args, kw = event.payload
        kind = event.kind
        anchor = None
        if _is_order_boundary(event):
            history.flush_assistant()
            history.order_gap += 1
            anchor = history._last_entry_id
            if kind == 'open_tool_generation':
                if kw.get('new_response'):
                    self._clear_generation_mounts()
                for key in tuple(self.generation_mounts):
                    if key[:4] == event.preview_key[:4] and key[-2] == event.generation_index:
                        self._remove_generation_mount(key)
                size = self._size((event.preview_key, anchor, event.sequence), history.policy.descriptor_metadata_bytes)
                if size > history.policy.descriptor_metadata_bytes:
                    raise CapacityError(CAPACITY_TEXT)
                charge = history.ledger.reserve('generation-mount', size, metadata=1)
                self.generation_mounts[event.preview_key] = (anchor, event.sequence, charge)
                return anchor
        if kind == 'assistant':
            history.write_assistant(args[0])
        elif kind == 'flush':
            history.flush_assistant()
        elif kind == 'turn-end':
            history.close_turn()
            self._clear_generation_mounts()
            self.attempts.clear()
            self.started_at.clear()
            self.omitted.clear()
            self.planned_sources.clear()
        elif kind in ('open_reasoning', 'append_reasoning', 'close_reasoning'):
            history.reasoning({'open_reasoning': 'open', 'append_reasoning': 'append', 'close_reasoning': 'close'}[kind], args[0] if args else '')
        elif kind == 'start_tool_call':
            boundary = {}
            if not kw.get('parent_id'):
                if item is not None:
                    item.order_after = anchor
                    anchor = self._select_generation_mount(event, item)
                boundary = dict(mount_order_after=anchor,
                                mount_order_sequence=item.order_sequence if item is not None else event.sequence)
            history.tool_start(args[0], event.attempt, args[1], args[2], kw.get('parent_id'),
                               retry_of_entry_id=kw.get('retry_of_entry_id'), **boundary)
        elif kind == 'append_tool_output':
            history.tool_append(args[0], event.attempt, args[1])
        elif kind == 'complete_tool_call':
            summary = kw.get('summary')
            diff = kw.get('diff_lines')
            lines = diff if diff is not None else kw.get('result_lines')
            from .tools import tool_completion_metadata
            key = (event.session_generation, event.capture_generation, event.turn_id, event.source_id)
            duration_ms = max(0, int((event.created_at - self.started_at.pop(key, event.created_at)) * 1000))
            history.tool_complete(args[0], event.attempt, args[3],
                tool_completion_metadata(kw['is_error'], duration_ms, summary,
                    paged_output=utf8_size(args[3]) > history.policy.specialized_payload_bytes),
                lines, diff is None and lines is None, getattr(summary, 'stderr_tail', '') or '')
        elif kind == 'cancel_tool_call':
            if _generation_cancel(kind, event.payload):
                # SLI-3: cancellation consumes only this unstarted original-name slot.
                self._remove_generation_mount(event.preview_key)
            else:
                history.tool_terminal(args[0], event.attempt, 'CANCELLED')
        elif kind == 'handle_subagent_event':
            self._capture_child(args)
        return anchor

    def _capture_child(self, args):
        history = self.transcript
        kind, name, preview, arguments, data = args
        child = data.get('subagent_id')
        call_id = data.get('tool_call_id')
        if kind == 'subagent.start':
            history.nested_start(child, data.get('parent_tool_call_id'))
        elif kind == 'subagent.tool' and call_id:
            history.tool_start(call_id, data.get('attempt'), name or 'tool', arguments or {}, child)
        elif kind == 'subagent.tool_complete' and (call_id, data.get('attempt')) in history._tool_entries:
            from .tools import _build_subagent_v4_summary, tool_completion_metadata
            summary = _build_subagent_v4_summary(data, duration_key='duration', is_error_from_status=False)
            history.tool_complete(call_id, data.get('attempt'), data.get('output') or '',
                                  tool_completion_metadata(summary.is_error, 0, summary))
        elif kind in ('subagent.reasoning_open', 'subagent.reasoning_delta', 'subagent.reasoning_close'):
            action = {'subagent.reasoning_open': 'open', 'subagent.reasoning_delta': 'append', 'subagent.reasoning_close': 'close'}[kind]
            history.reasoning(action, preview or ('Reasoning' if action == 'open' else ''), child)
        elif kind == 'subagent.complete' and data.get('status') == 'completed' and data.get('summary'):
            history.nested_response(child, data['summary'])

    def _run(self):
        while True:
            with self.condition:
                while not self.pending and not self.stopping:
                    if self.failure is not None and not self.gap_recorded:
                        break
                    self.condition.wait()
                if not self.pending and self.stopping:
                    return
                item = self.pending.popleft() if self.pending else None
                self.inflight += 1
            if item is None:
                self._record_gap()
                with self.condition:
                    self.inflight -= 1
                    self.condition.notify_all()
                    if not self.gap_recorded:
                        self.condition.wait(0.05)
                continue
            event = item.event
            try:
                if not self._current(event) or not self._valid_attempt(event):
                    self._release(item)
                    continue
                history = self.transcript
                with self.condition, history._workspace_lock, history.ledger.lock:
                    # Atomically move source headroom to the capture owner's workspace.
                    item.workspace.release()
                    self.queued_sources -= item.source_slots
                    if item.source_slots:
                        history._workspace.resize(history.policy.projection_workspace_bytes(
                            history._active_source_slots + item.source_slots))
                        history._active_source_slots += item.source_slots
                        history._prepared_source_slots += item.source_slots
                if history.enabled and history.ready and history.capture_started:
                    history._ui_admission.active = True
                    try:
                        item.order_sequence = event.sequence
                        item.order_after = self._capture(event, item)
                        item.order_gap = history.order_gap
                    finally:
                        history._ui_admission.active = False
                        with history._workspace_lock:
                            unused = min(item.source_slots, history._prepared_source_slots)
                            history._prepared_source_slots -= unused
                            history._active_source_slots -= unused
                            history._workspace.resize(history.policy.projection_workspace_bytes(history._active_source_slots))
                    if event.kind == 'start_tool_call':
                        event = replace(event, payload=(event.payload[0], {
                            **event.payload[1], 'archive_entry_id': history._tool_entries[(event.source_id, event.attempt)]}))
                    if event.kind in ('assistant', 'flush', 'turn-end'):
                        self._release(item)
                        continue
                    # Capture, not the widget, owns the complete source. Archive display
                    # uses bounded arguments and committed projections rather than output.
                    args, kw = event.payload
                    if event.kind == 'append_tool_output':
                        args = (args[0], '')
                    elif event.kind == 'append_reasoning':
                        args = ('',)
                    elif event.kind == 'complete_tool_call':
                        from ..transcript.live import bounded_summary
                        entry_id = history._tool_prior[event.source_id]
                        metadata = history._entries[entry_id]['metadata']
                        # The queue carries a source cursor. A bounded semantic cache
                        # preserves the existing classifier and empty/None display gates.
                        body = args[3] if utf8_size(args[3]) <= history.policy.specialized_payload_bytes else ''
                        projection_kw = {**kw, 'summary': bounded_summary(kw.get('summary'), history.policy)}
                        for field in ('diff_lines', 'result_lines'):
                            lines = projection_kw.get(field)
                            if lines is not None and self._size(lines, history.policy.specialized_payload_bytes) > history.policy.specialized_payload_bytes:
                                projection_kw[field] = []
                        item.projection_payload = ((args[0], args[1], {}, body), projection_kw)
                        args = (args[0], args[1], {}, '')
                        kw = {**projection_kw, 'source_projection': metadata.get('final_display_source_id') or metadata['result_source_id'],
                              'archive_entry_id': entry_id, 'diff_lines': None, 'result_lines': []}
                    elif event.kind == 'start_tool_call' and self._size(args[2], history.policy.specialized_payload_bytes) > history.policy.specialized_payload_bytes:
                        args = (args[0], args[1], {}, *args[3:])
                    event = replace(event, payload=(args, kw))
                    retained_size = self._size(event.payload, history.policy.writer_queue_bytes)
                    if item.projection_payload is not None:
                        # Both descriptors borrow the same bounded summary objects.
                        retained_size = max(retained_size, self._size(item.projection_payload,
                            history.policy.specialized_payload_bytes * 4))
                    retained_size += self._size((item.order_after, item.order_sequence, item.order_gap,
                        item.selected_generation, item.discarded_generation), history.policy.descriptor_metadata_bytes)
                    with self.condition:
                        self.payload_bytes += retained_size - item.size
                        item.charge.resize(retained_size)
                        item.size = retained_size
                item.event = event
                with self.condition:
                    self.projection.append(item)
                self._schedule()
            except Exception as error:  # il-ex-1-exempt: log redacted traceback and stop required admission
                _log.error('Stream admission failed sequence=%d generation=%d', event.sequence,
                           event.session_generation, exc_info=_redacted_traceback())
                self.fail('capacity' if isinstance(error, CapacityError) else 'storage')
                with self.condition:
                    self.failed_items.append(item)
            finally:
                with self.condition:
                    self.inflight -= 1
                    self.completed = max(self.completed, event.sequence)
                    self.condition.notify_all()
                if self.failure is not None and not self.pending and not self.gap_recorded:
                    self._record_gap()

    def _record_gap(self):
        history = self.transcript
        if not history.enabled:
            self.gap_recorded = True  # Live-only failure is recorded by the visible latch.
            self.retire_failed()
            return
        if history.writer is None or history.writer.failed or history.writer.stopping:
            return
        try:
            if self.gap_receipt is None:
                history.capture_surface('warning', '', {
                    'stream_gap': self.failure[1], 'rejected_delivery_sequence': self.failure[0]})
                history.writer.gap = True
                self.gap_receipt = history._submit([])
            self.gap_receipt.result(timeout=history.policy.shutdown_drain_ms / 1000)
            self.gap_recorded = True
            self.retire_failed()
        except Exception:  # il-ex-1-exempt: log redacted traceback; retain incomplete capture for recovery
            # Recovery keeps the gap latch even if recording the gap cannot be admitted.
            _log.error('Stream gap record deferred', exc_info=_redacted_traceback())

    def retire_failed(self):
        """Release failed handoffs only after incomplete capture is recorded."""
        with self.condition:
            failed = tuple(self.failed_items)
            self.failed_items.clear()
        for item in failed:
            self._release(item)

    def clear_preflight_failure(self):
        """Clear a failed startup latch before an archive writer exists."""
        with self.condition:
            if self.failure is None:
                return
            deadline = time.monotonic() + self.transcript.policy.shutdown_drain_ms / 1000
            while self.pending or self.inflight:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise StreamDeliveryError('Prior stream prefix is still pending')
                self.condition.wait(remaining)
            self.failure = None
            self.gap_recorded = False
            self.gap_receipt = None
            self.accepting = not self.stopping
            self.transcript._capture_gap = False

    def recover_turn(self):
        with self.condition:
            if self.pending or self.inflight:
                raise StreamDeliveryError('Prior stream prefix is still pending')
            if self.failure is not None and (not self.gap_recorded or self.failed_items):
                raise StreamDeliveryError('Prior incomplete capture is not recorded')
            self.failure = None
            self.gap_recorded = False
            self.gap_receipt = None
            self.accepting = not self.stopping

    def _release(self, item):
        with self.condition:
            if not item.workspace.released:
                item.workspace.release()
                self.queued_sources -= item.source_slots
            if not item.charge.released:
                item.charge.release()
                self.payload_bytes -= item.size
                self.retained -= 1
                if item.event.kind == 'append_generation_args_delta':
                    self.preview_slots.pop(item.event.preview_key, None)
            self.condition.notify_all()

    def _hold_generation_removal(self, future):
        """Hold FIFO projection until the retired panel releases its resources."""
        token, identity = object(), self._identity()
        with self.condition:
            if self.stopping:
                future.cancel()
            else:
                self._projection_barrier = future
                self._projection_barrier_token = token
                self._projection_barrier_identity = identity

        def removed(done):
            try:
                done.result()
            except (Exception, asyncio.CancelledError):  # il-ex-1-exempt: active capture logs failure; retired callbacks have no effects
                with self.condition:
                    current = (self._projection_barrier_token is token
                               and self._projection_barrier_identity == identity
                               and self._identity() == identity)
                if current:
                    _log.error('Generation removal failed', exc_info=_redacted_traceback())
                    self.fail('projection')
                return  # Retired callbacks cannot change a replacement capture.
            with self.condition:
                if (self._projection_barrier_token is not token
                        or self._projection_barrier_identity != identity
                        or self._identity() != identity):
                    return
                self._projection_barrier = None
                self._projection_barrier_token = None
                self._projection_barrier_identity = None
            self._schedule()

        future.add_done_callback(removed)

    def _retire_projection_barrier_locked(self):
        """Retire the capture token before its projection queue is discarded."""
        future = self._projection_barrier
        self._projection_barrier_token = None
        self._projection_barrier_identity = None
        if future is None:
            return

        def cancel():
            with self.condition:
                if self._projection_barrier is future:
                    self._projection_barrier = None
            if not future.done():
                future.cancel()

        loop = future.get_loop()
        try:
            try:
                on_loop = asyncio.get_running_loop() is loop
            except RuntimeError:  # il-ex-1-exempt: expected when shutdown runs outside the app loop; schedule cancellation without waiting
                on_loop = False  # Off-loop shutdown marshals cancellation without waiting.
            if on_loop:
                cancel()
            else:
                loop.call_soon_threadsafe(cancel)
        except RuntimeError:
            # A retired token still bars callbacks after the app loop closes.
            _log.debug('Generation removal loop closed', exc_info=True)

    def _schedule(self):
        with self.condition:
            if (self.wake_pending or self.stopping or not self.projection
                    or self._projection_barrier is not None):
                return
            self.wake_pending = True
        loop = getattr(self.app, '_event_loop', None)
        if loop is None:
            return
        try:
            loop.call_soon_threadsafe(self.drain_ui)
        except RuntimeError:
            # Teardown retires callbacks. Durable content remains with transcript capture.
            _log.debug('Stream UI loop closed', exc_info=True)
            self.fail('closed')

    def drain_ui(self):
        with self.condition:
            if self._projection_barrier is not None:
                self.wake_pending = False
                return
        # Textual timers and mounts resolve active_app from the callback context.
        # call_soon_threadsafe otherwise inherits the admission worker's context.
        context = getattr(self.app, '_context', nullcontext)  # il-gal-exempt: inherited Textual App context; absent on test hosts
        with context():
            clock = getattr(self.app, '_anim_clock', None)
            if clock is None:
                self._drain_ui()
            else:
                with self.condition:
                    self.wake_pending = False
                clock.wake_projection(self, self._project_one)

    def _project_one(self):
        with self.condition:
            if self.stopping or self._projection_barrier is not None or not self.projection:
                return False
            candidate = self.projection[0]
            if candidate.event.kind in ('assistant', 'flush') and self.app._output_queue.full():
                return False  # Consumer release provides the independent wake.
            item = self.projection.popleft()
        event = item.event
        try:
            if self._current(event, closed_turn=True) and not getattr(self.app, '_unmounting', False):
                self.applying = True
                if event.kind == 'append_generation_args_delta':
                    if not self.previews_disabled and event.preview_key not in self.omitted:
                        args, kw = event.payload
                        event.callback(*args[:2], ''.join(item.deltas), args[3], **kw)
                elif event.kind in ('assistant', 'flush'):
                    self.live_output[event.sequence] = item
                    self.app.io.apply_stream_output(event.payload[0][0] if event.kind == 'assistant' else None,
                                                    lambda item=item: self.consumed(item))
                elif event.callback is not None:
                    args, kw = item.projection_payload or event.payload
                    # Ingress-only lineage is detached from the UI owner.
                    kw = {key: value for key, value in kw.items() if key not in ('parent_id', 'retry_of_entry_id', 'archive_entry_id', 'source_projection')}
                    if event.kind == 'open_tool_generation':
                        # GPR-3: the view stores its unique generation-event sequence.
                        kw = {**kw, 'generation_sequence': event.sequence}
                    if (event.kind == 'start_tool_call' and not event.payload[1].get('parent_id')
                            and self.transcript.enabled):
                        if item.discarded_generation is not None:
                            self.app._svc_tools._discard_selected_generation(item.discarded_generation)
                        kw = {**kw, 'selected_generation': item.selected_generation}
                    self.mount_order_after = item.order_after
                    self.mount_order_sequence = item.order_sequence
                    self.mount_order_gap = item.order_gap
                    result = event.callback(*args, **kw)
                    if _generation_cancel(event.kind, event.payload) and isinstance(result, asyncio.Future):
                        self._hold_generation_removal(result)
                    if _is_order_boundary(event):
                        window = getattr(getattr(self.app, '_output_panel', None), 'history_window', None)
                        if window is not None:
                            window._paint_tail()
                    if _generation_cancel(event.kind, event.payload):
                        # A later response can reuse the cancelled slot's name and index.
                        self.omitted.discard(event.preview_key)
                        self.sealed.discard(event.preview_key)
                    if event.kind == 'start_tool_call':
                        self.omitted.discard(event.preview_key)
                        self.sealed.discard(replace(event, attempt=None).preview_key)
                        original = _original_preview_key(event)
                        if original is not None:
                            # A later response can reuse the original name and slot.
                            self.omitted.discard(original)
                            self.sealed.discard(original)
                    if event.kind == 'start_tool_call' and self.transcript.enabled:
                        entry = event.payload[1].get('archive_entry_id')
                        view = self.app._svc_tools._tool_views_by_id.get(event.source_id)
                        if entry is not None and view is not None:
                            self.transcript.bind_widget(view.panel or view.block, entry)
        except Exception:  # il-ex-1-exempt: log redacted traceback and latch projection failure
            _log.error('Stream projection failed sequence=%d', event.sequence, exc_info=_redacted_traceback())
            self.fail('projection')
        finally:
            self.applying = False
            self.mount_order_after = self.mount_order_sequence = self.mount_order_gap = None
            if event.sequence not in self.live_output:
                self._release(item)
        from ..perf import record_frame_metric
        record_frame_metric('ingress_depth', len(self.projection))
        record_frame_metric('ingress_age_ms', max(0, time.monotonic() - event.created_at) * 1000)
        with self.condition:
            return bool(self.projection) and self._projection_barrier is None

    def _drain_ui(self):
        """Standalone hosts retain A's bounded delivery without a competing timer."""
        started, count = time.monotonic(), 0
        while count < DRAIN_EVENTS and time.monotonic() - started < DRAIN_SECONDS:
            count += 1
            if not self._project_one():
                break
        with self.condition:
            self.wake_pending = False
        self._schedule()

    def consumed(self, item):
        self.live_output.pop(item.event.sequence, None)
        self._release(item)
        self._schedule()

    def gate(self, token):
        with self.condition:
            self.transition_token = token
            return self.sequence

    def drain(self, deadline):
        """Control workers drain admitted content without waiting for UI projection."""
        with self.condition:
            while self.pending or self.inflight:
                if (self.failure and self.failure[1] == 'storage') or time.monotonic() >= deadline:
                    return False
                self.condition.wait(min(0.05, max(0, deadline - time.monotonic())))
            return True

    def wait_projection(self, deadline):
        """Legacy control workers await live consumption while the event loop runs."""
        with self.condition:
            while self.retained:
                if self.failure is not None or time.monotonic() >= deadline:
                    return False
                self.condition.wait(min(0.05, max(0, deadline - time.monotonic())))
            return True

    def reopen(self, token):
        with self.condition:
            if self.transition_token == token and self.failure is None:
                self.transition_token = None

    def rebind(self, token):
        clock = getattr(self.app, "_anim_clock", None)
        if clock is not None:
            clock.cancel_projection(self)
        with self.condition:
            if self.transition_token != token:
                return
            self._retire_projection_barrier_locked()
            stale = tuple(self.projection)
            self.projection.clear()
            self.attempts.clear()
            self.omitted.clear()
            self.previews_disabled = False
            self.sealed.clear()
            self.preview_slots.clear()
            self.planned_sources.clear()
            self.lineage.clear()
            self._clear_generation_mounts()
            self.gap_recorded = False
            self.failure = None
            self.accepting = True
            self.transition_token = None
        for item in stale:
            self._release(item)

    def close(self, deadline):
        """Call off the event loop; stop admission and retain the accepted prefix."""
        with self.condition:
            self.accepting = False
        complete = self.drain(deadline)
        if not complete:
            self.fail('shutdown')
        with self.condition:
            self.stopping = True
            self._retire_projection_barrier_locked()
            stale = (*self.projection, *self.live_output.values())
            self.projection.clear()
            self.live_output.clear()
            self.condition.notify_all()
        for item in stale:
            self._release(item)
        self.thread.join(max(0, deadline - time.monotonic()))
        if not self.thread.is_alive():
            self._clear_generation_mounts()
        for charge in tuple(self.reader_charges.values()):
            charge.release()
        self.reader_charges.clear()
        return complete and not self.thread.is_alive()
