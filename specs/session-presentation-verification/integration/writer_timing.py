"""Map diagnostic epoch timestamps to bracketed monotonic offsets."""
from __future__ import annotations

import re
import time


def clock_anchor(origin):
    """Bracket the epoch read so clock-read uncertainty remains explicit."""
    lower = time.monotonic_ns() - origin
    epoch = time.time_ns()
    upper = time.monotonic_ns() - origin
    return dict(lower_offset_ns=lower, epoch_ns=epoch, upper_offset_ns=upper)


def clock_mapping(anchors):
    """Reject disjoint epoch offsets instead of attributing a wall-clock step."""
    if not anchors:
        return dict(available=False, reason='no-clock-anchors')
    assert all(anchor['lower_offset_ns'] <= anchor['upper_offset_ns'] for anchor in anchors)
    lower = max(anchor['epoch_ns'] - anchor['upper_offset_ns'] for anchor in anchors)
    upper = min(anchor['epoch_ns'] - anchor['lower_offset_ns'] for anchor in anchors)
    if lower > upper:
        return dict(available=False, reason='wall-clock-offset-changed')
    return dict(available=True, epoch_minus_offset_lower_ns=lower,
                epoch_minus_offset_upper_ns=upper)


def mapped_timestamp(epoch, mapping):
    """Keep a timestamp interval rather than inventing a precise clock match."""
    if not mapping['available']:
        return None
    return dict(lower_offset_ns=epoch - mapping['epoch_minus_offset_upper_ns'],
                upper_offset_ns=epoch - mapping['epoch_minus_offset_lower_ns'])


def normalize_trace(body):
    """Decode strace --absolute-timestamps=unix,ns before shared stack parsing."""
    normalized, epochs = [], []
    for line in body.splitlines(keepends=True):
        if line.startswith(' >'):
            normalized.append(line)
            continue
        match = re.fullmatch(r'([0-9]+)\.([0-9]{9}) (.*?)(\n?)', line)
        assert match is not None, 'Missing or malformed nanosecond trace timestamp'
        seconds, fraction, payload, ending = match.groups()
        assert payload.startswith(('futex(', '<... futex resumed>', '--- ', '+++ ')), 'Unknown timed trace record'
        normalized.append(payload + ending)
        if payload.startswith(('futex(', '<... futex resumed>')):
            epochs.append(int(seconds) * 1_000_000_000 + int(fraction))
    return ''.join(normalized), epochs


def timing_controls():
    """Clock changes and malformed timestamps must not become precise attribution."""
    from writer_stack_bound import stack_counts

    call = 'futex(0x123, FUTEX_WAIT_PRIVATE, 0, NULL) = 0 <0.001000>\n'
    frame = ' > /synthetic/python(take_gil+0x12) [0x123]\n'
    timed = '1700000000.000000123 ' + call + frame
    plain, epochs = normalize_trace(timed)
    assert plain == call + frame and epochs == [1700000000000000123]
    assert stack_counts(plain)['take_gil_calls'] == 1
    for prefix in ('', '1700000000 ', '1700000000.000123 ', '-1.000000123 ',
                   '1700000000.0000001234 ', '1700000000.00000012 ', '1700000000.000000123 private '):
        try:
            normalize_trace(prefix + call)
        except AssertionError:
            continue  # Malformed synthetic timestamps must fail closed.
        raise AssertionError('Malformed timestamp accepted')
    plain, epochs = normalize_trace('1700000000.000000123 futex(0x123, FUTEX_WAIT_PRIVATE, 0, NULL')
    assert stack_counts(plain, observer_detached=True)['unterminated_detach'] == 1
    assert len(epochs) == 1
    notices, epochs = normalize_trace('1700000000.000000123 +++ exited with 0 +++\n')
    assert stack_counts(notices) == {} and epochs == []
    anchors = [dict(lower_offset_ns=10, epoch_ns=1012, upper_offset_ns=14),
               dict(lower_offset_ns=20, epoch_ns=1022, upper_offset_ns=24)]
    mapping = clock_mapping(anchors)
    assert mapping == dict(available=True, epoch_minus_offset_lower_ns=998,
                           epoch_minus_offset_upper_ns=1002)
    assert mapped_timestamp(1030, mapping) == dict(lower_offset_ns=28, upper_offset_ns=32)
    assert clock_mapping([]) == dict(available=False, reason='no-clock-anchors')
    changed = clock_mapping([*anchors, dict(lower_offset_ns=30, epoch_ns=2032, upper_offset_ns=34)])
    assert changed == dict(available=False, reason='wall-clock-offset-changed')
    assert mapped_timestamp(1030, changed) is None
    return 15
