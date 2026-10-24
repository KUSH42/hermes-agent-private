"""Sample writer CPU and runqueue time without instrumenting archive operations."""
from __future__ import annotations

from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import time
from unittest.mock import patch

_log = logging.getLogger(__name__)
CLOCK_TICKS_PER_SECOND = os.sysconf('SC_CLK_TCK')
DRAIN_SAMPLES = 2


def validate_cpu_mode(observe_writer, observe_costs, observe_cpu):
    """Keep CPU observation independent of stack and per-operation observers."""
    if observe_cpu and (observe_writer or observe_costs):
        raise ValueError('CPU observation requires both other observers disabled')


def sample_writer(thread):
    """Read Linux task counters; stopped threads can lose their proc entry."""
    started = time.monotonic_ns()
    counters, unavailable = None, None
    scheduler, scheduler_unavailable = None, None
    if thread.native_id is None:
        unavailable = 'thread-not-started'
        scheduler_unavailable = unavailable
    else:
        try:
            raw = Path(f'/proc/self/task/{thread.native_id}/stat').read_text(encoding='utf-8')
        except OSError as error:
            # Missing task entries are expected after writer exit; retain no path.
            _log.debug('Writer CPU counters unavailable', exc_info=True)
            unavailable = f'proc-errno-{error.errno}'
        else:
            # Linux proc_pid_stat(5): comm can contain spaces and parentheses.
            fields = raw.rpartition(')')[2].split()
            counters = dict(user_ticks=int(fields[11]), system_ticks=int(fields[12]),
                            start_ticks=int(fields[19]))
        try:
            raw = Path(f'/proc/self/task/{thread.native_id}/schedstat').read_text(encoding='utf-8')
        except OSError as error:
            # Task exit or unavailable kernel counters must not invent zero waits.
            _log.debug('Writer scheduler counters unavailable', exc_info=True)
            scheduler_unavailable = f'proc-errno-{error.errno}'
        else:
            # Linux scheduler/sched-stats: runtime ns, runqueue wait ns, timeslices.
            values = raw.split()
            if len(values) != 3 or any(not value.isascii() or not value.isdecimal() for value in values):
                scheduler_unavailable = 'invalid-schedstat'
            else:
                scheduler = dict(zip(('runtime_ns', 'runqueue_wait_ns', 'timeslices'), map(int, values)))
    return dict(started_ns=started, ended_ns=time.monotonic_ns(), counters=counters,
                unavailable=unavailable, scheduler=scheduler,
                scheduler_unavailable=scheduler_unavailable)


def cpu_delta(entry, returned):
    """Require the same task lifetime before comparing quantized counters."""
    before, after = entry['counters'], returned['counters']
    if before is None or after is None:
        return dict(cpu_ns=None, unavailable='boundary-counter-unavailable')
    if before['start_ticks'] != after['start_ticks']:
        return dict(cpu_ns=None, unavailable='thread-replaced')
    ticks = (after['user_ticks'] + after['system_ticks']
             - before['user_ticks'] - before['system_ticks'])
    assert ticks >= 0, 'Writer CPU counters decreased'
    return dict(cpu_ns=ticks * 1_000_000_000 // CLOCK_TICKS_PER_SECOND,
                unavailable=None)


def scheduler_delta(entry, returned):
    """Keep completed runqueue waits separate from blocking and CPU tick totals."""
    empty = dict(runtime_ns=None, runqueue_wait_ns=None, timeslices=None)
    if entry['counters'] is None or returned['counters'] is None:
        return dict(**empty, unavailable='boundary-counter-unavailable')
    if entry['counters']['start_ticks'] != returned['counters']['start_ticks']:
        return dict(**empty, unavailable='thread-replaced')
    before, after = entry['scheduler'], returned['scheduler']
    if before is None or after is None:
        return dict(**empty, unavailable='scheduler-counter-unavailable')
    delta = {name: after[name] - before[name] for name in empty}
    if any(value < 0 for value in delta.values()):
        return dict(**empty, unavailable='scheduler-counter-decreased')
    return dict(**delta, unavailable=None)


@contextmanager
def observe_writer_cpu(db, summary_path):
    """Retain two drain samples; write after restoration and writer shutdown."""
    from hermes_cli.tui.services.transcript import ArchiveWriter

    original = ArchiveWriter.drain
    samples, returned_drains, reserved = [], 0, 0

    def drain(writer, deadline):
        nonlocal returned_drains, reserved
        if writer.store.db is not db:
            return original(writer, deadline)
        # The existing reentrant condition releases every level in wait().
        with writer.condition:
            if reserved >= DRAIN_SAMPLES:
                result = original(writer, deadline)
                returned_drains += 1
                return result
            reserved += 1
            entry = sample_writer(writer.thread)
            committed = writer.committed_operation
            pending = len(writer.pending)
            started = time.monotonic_ns()
            result = original(writer, deadline)
            returned = time.monotonic_ns()
            end = sample_writer(writer.thread)
            returned_drains += 1
            span = end['ended_ns'] - entry['started_ns']
            # Durable evidence stores intervals; monotonic origins stay in process.
            for sample in (entry, end):
                sample['started_offset_ns'] = sample.pop('started_ns') - started
                sample['ended_offset_ns'] = sample.pop('ended_ns') - started
            samples.append(dict(returned=result, elapsed_ns=returned - started,
                                sample_span_ns=span,
                                sampling_excess_ns=span - (returned - started),
                                budget_at_entry_ms=(deadline - started / 1e9) * 1000,
                                remaining_at_return_ms=(deadline - returned / 1e9) * 1000,
                                entry=entry, end=end, **cpu_delta(entry, end),
                                scheduler_delta=scheduler_delta(entry, end),
                                committed_at_entry=committed,
                                committed_at_return=writer.committed_operation,
                                pending_at_entry=pending, pending_at_return=len(writer.pending),
                                failed=writer.failed))
        return result

    try:
        with patch.object(ArchiveWriter, 'drain', drain):
            yield
    finally:
        # No file I/O delays a drain; original exceptions still propagate.
        value = dict(clock_ticks_per_second=CLOCK_TICKS_PER_SECOND,
                     returned_drains=returned_drains, drains=samples)
        temporary = summary_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
        temporary.replace(summary_path)
