"""Attach capped C stacks only to the selected archive writer task."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import json
import logging
from pathlib import Path
import shutil
import subprocess
import sys
import time
from unittest.mock import patch

from writer_cpu import DRAIN_SAMPLES, sample_writer
from writer_stack_bound import FRAME_LIMIT, SYSCALL_LIMIT, stack_counts
from writer_timing import clock_anchor, clock_mapping, mapped_timestamp, normalize_trace

_log = logging.getLogger(__name__)
# Linux UAPI owns this prctl option: /usr/include/linux/prctl.h.
PR_SET_PTRACER = 0x59616D61


def validate_targeted_mode(observe_stacks, observe_cpu):
    """Require the existing CPU summary and unforced child-exit contract."""
    if observe_stacks and not observe_cpu:
        raise ValueError('Writer stacks require CPU observation')


def authorize(pid):
    """Grant one tracer process permission; zero revokes the diagnostic grant."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(ctypes.c_int(PR_SET_PTRACER), ctypes.c_ulong(pid),
                  ctypes.c_ulong(0), ctypes.c_ulong(0), ctypes.c_ulong(0)) != 0:
        raise OSError(ctypes.get_errno(), 'Diagnostic tracer permission failed')


def task_tracer(native_id):
    """A missing proc task means it has exited, rather than remaining traced."""
    try:
        status = Path(f'/proc/self/task/{native_id}/status').read_text(encoding='utf-8')
    except FileNotFoundError:
        _log.debug('Observed writer task has exited', exc_info=True)
        return None
    return int(next(line.split()[1] for line in status.splitlines() if line.startswith('TracerPid:')))


@contextmanager
def observe_writer_targeted(db, summary_path, *, attach_on_drain=False):
    """Keep attachment outside submissions and preserve exceptions and task cleanup."""
    from hermes_cli.tui.services.transcript import ArchiveWriter

    original = ArchiveWriter.__init__
    original_drain = ArchiveWriter.drain
    origin = time.monotonic_ns()
    anchors, drains = [], []
    selected, tracer, authorized = None, None, False
    raw = summary_path.with_suffix('.raw')
    raw.mkdir(exist_ok=False)
    trace_path = raw / 'writer.trace'
    result = dict(passed=False, stage='waiting-for-writer', syscall_limit=SYSCALL_LIMIT,
                  frame_limit=FRAME_LIMIT, selected=None, permission_revoked=None,
                  ignored_other_database=0, ignored_later_writer=0,
                  drain_boundaries=drains,
                  attachment_trigger='first-drain' if attach_on_drain else 'constructor')
    stderr = (raw / 'tracer.stderr').open('w', encoding='utf-8')

    def attach(writer):
        nonlocal tracer, authorized
        result['stage'] = 'attaching'
        native_id = writer.thread.native_id
        assert native_id is not None and task_tracer(native_id) == 0, 'Writer already traced or absent'
        before = sample_writer(writer.thread)
        assert before['counters'] is not None, 'Writer identity unavailable'
        result['selected'] = dict(native_id=native_id, start_ticks=before['counters']['start_ticks'])
        executable = shutil.which('strace')
        assert executable is not None, 'strace is required'
        # Wait for exact-PID authorization before exec; exec preserves this PID.
        launcher = ('import os,sys\n'
                    'if sys.stdin.buffer.read(1) != b"x": sys.exit(0)\n'
                    'os.execv(sys.argv[1],sys.argv[1:])\n')
        tracer = subprocess.Popen([sys.executable, '-c', launcher, executable,
                                   '-I', '1', '-qq', '-T', '-k', '--absolute-timestamps=unix,ns',
                                   f'--stack-trace-frame-limit={FRAME_LIMIT}',
                                   f'--syscall-limit={SYSCALL_LIMIT}', '-e', 'trace=futex',
                                   '-o', str(trace_path), '-p', str(native_id)],
                                  stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr)
        started = time.monotonic_ns()
        result['attachment_entry'] = clock_anchor(origin)
        anchors.append(result['attachment_entry'])
        authorize(tracer.pid)
        authorized = True
        tracer.stdin.write(b'x')
        tracer.stdin.close()
        deadline = time.monotonic() + 2
        while task_tracer(native_id) != tracer.pid:
            assert tracer.poll() is None, 'Tracer exited before writer attachment'
            assert time.monotonic() < deadline, 'Writer attachment timed out'
            time.sleep(.001)
        after = sample_writer(writer.thread)
        assert after['counters'] is not None and (
            before['counters']['start_ticks'] == after['counters']['start_ticks']), 'Writer task replaced'
        result.update(stage='attached', attachment_ns=time.monotonic_ns() - started,
                      tracer_pid=tracer.pid, attachment_verified=True)
        result['attachment_return'] = clock_anchor(origin)
        anchors.append(result['attachment_return'])

    def drain(writer, deadline):
        if writer is not selected:
            return original_drain(writer, deadline)
        # Condition.wait releases all reentrant levels, including the CPU observer.
        with writer.condition:
            if len(drains) >= DRAIN_SAMPLES:
                return original_drain(writer, deadline)
            sample = dict(entry=clock_anchor(origin), returned=None,
                          deadline_offset_ns=int(deadline * 1e9) - origin,
                          tracer_exit_at_entry=tracer.poll() if tracer is not None else None)
            drains.append(sample)
            anchors.append(sample['entry'])
            try:
                if attach_on_drain and result['stage'] == 'waiting-for-drain':
                    attach(writer)
                sample['returned'] = original_drain(writer, deadline)
                return sample['returned']
            except BaseException as error:
                sample['failure_type'] = type(error).__name__
                raise
            finally:
                sample['end'] = clock_anchor(origin)
                anchors.append(sample['end'])
                sample['tracer_exit_at_return'] = tracer.poll() if tracer is not None else None

    def initialize(writer, store, *args, **kwargs):
        nonlocal selected
        original(writer, store, *args, **kwargs)
        if store.db is not db:
            result['ignored_other_database'] += 1
            return
        if selected is not None:
            result['ignored_later_writer'] += 1
            return
        selected = writer
        if attach_on_drain:
            result['stage'] = 'waiting-for-drain'
        else:
            attach(writer)

    try:
        with patch.object(ArchiveWriter, '__init__', initialize), patch.object(ArchiveWriter, 'drain', drain):
            yield result
        assert selected is not None, 'Selected database created no writer'
        if attach_on_drain:
            assert result.get('attachment_verified'), 'Selected writer never reached an observed drain'
        result.update(passed=True, stage='complete')
    except BaseException as error:
        result.update(passed=False, failure_type=type(error).__name__)
        raise
    finally:
        try:
            try:
                if tracer is not None:
                    result['tracer_terminated_by_observer'] = tracer.poll() is None
                    if tracer.poll() is None:
                        tracer.terminate()
                    result['tracer_exit_code'] = tracer.wait(timeout=5)
                    if not result['tracer_terminated_by_observer']:
                        assert result['tracer_exit_code'] == 0, 'Tracer failed without observer termination'
            finally:
                if authorized:
                    authorize(0)
                    result['permission_revoked'] = True
                stderr.close()
            if selected is not None:
                if result['stage'] == 'attaching' and not result.get('attachment_verified'):
                    # The drain condition is released and patches are restored.
                    # A closing barrier must let the worker acquire its condition.
                    result['attachment_failure_shutdown'] = selected.finish(time.monotonic() + 5)
                result['final_task_tracer'] = task_tracer(selected.thread.native_id)
                assert result['final_task_tracer'] in (None, 0), 'Writer remains traced'
                with selected.condition:
                    result['final_writer'] = dict(pending=len(selected.pending),
                        committed_operation=selected.committed_operation,
                        failed=selected.failed, alive=selected.thread.is_alive())
            if trace_path.exists():
                import hashlib
                body, epochs = normalize_trace(trace_path.read_text(encoding='utf-8'))
                counts = stack_counts(body, observer_detached=result['tracer_terminated_by_observer'])
                assert len(epochs) == counts.get('calls', 0), 'Timestamp and stack record counts differ'
                mapping = clock_mapping(anchors)
                nondecreasing = all(before <= after for before, after in zip(epochs, epochs[1:]))
                if not nondecreasing:
                    mapping = dict(available=False, reason='trace-timestamps-decreased')
                result.update(stack_counts=counts,
                              clock_mapping=mapping, timestamped_calls=len(epochs),
                              first_call=mapped_timestamp(epochs[0], mapping) if epochs else None,
                              last_call=mapped_timestamp(epochs[-1], mapping) if epochs else None,
                              timestamps_nondecreasing=nondecreasing,
                              trace_sha256=hashlib.sha256(trace_path.read_bytes()).hexdigest(),
                              trace_bytes=trace_path.stat().st_size)
                assert counts.get('complete', 0) <= SYSCALL_LIMIT, 'Trace exceeds syscall cap'
        except BaseException as error:
            result.update(passed=False, cleanup_failure_type=type(error).__name__)
            raise
        finally:
            temporary = summary_path.with_suffix('.tmp')
            temporary.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
            temporary.replace(summary_path)
