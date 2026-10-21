"""Bound diagnostic retention without retaining one Python object per event."""
import math
import struct


class ScalarRows:
    """Keep fixed scalar slots and a bounded string table; reject lost evidence."""

    LABEL_CAPACITY = 4096
    LABEL_CHARACTERS = 192

    def __init__(self, fields, capacity):
        self.fields = tuple((tuple(path.split('.')), kind) for path, kind in fields)
        self.capacity = capacity
        self.format = struct.Struct('<' + 'd' * len(fields))
        self.buffer = bytearray(capacity * self.format.size)
        self.count = self.dropped = self.label_overflow = 0
        self.labels, self.label_ids = [], {}

    def append(self, row):
        if self.count == self.capacity:
            self.dropped += 1
            return
        values = []
        for path, kind in self.fields:
            value = row
            for key in path:
                if not isinstance(value, dict) or key not in value:
                    value = -math.inf
                    break
                value = value[key]
            if value is None:
                value = math.nan
            elif kind == 's' and value != -math.inf:
                label = self.label_ids.get(value)
                if label is None:
                    if (len(self.labels) == self.LABEL_CAPACITY
                            or len(value) > self.LABEL_CHARACTERS):
                        self.label_overflow += 1
                        return
                    label = len(self.labels)
                    self.labels.append(value)
                    self.label_ids[value] = label
                value = label
            values.append(value)
        self.format.pack_into(self.buffer, self.count * self.format.size, *values)
        self.count += 1

    def __iter__(self):
        for index in range(self.count):
            row = {}
            values = self.format.unpack_from(self.buffer, index * self.format.size)
            for (path, kind), value in zip(self.fields, values):
                if value == -math.inf:
                    continue
                if math.isnan(value):
                    value = None
                elif kind == 's':
                    value = self.labels[int(value)]
                elif kind == 'i':
                    value = int(value)
                elif kind == 'b':
                    value = bool(value)
                parent = row
                for key in path[:-1]:
                    parent = parent.setdefault(key, {})
                parent[path[-1]] = value
            yield row

    def report(self):
        return dict(capacity=self.capacity, retained=self.count, dropped=self.dropped,
                    buffer_bytes=len(self.buffer), row_bytes=self.format.size,
                    labels=len(self.labels), label_capacity=self.LABEL_CAPACITY,
                    label_characters=self.LABEL_CHARACTERS,
                    label_overflow=self.label_overflow)

    def require_complete(self):
        assert self.dropped == self.label_overflow == 0, self.report()


def observer_buffers():
    """Own the probe schemas and capacities; no runtime policy uses these values."""
    pipeline = [(name, 's' if name in ('kind', 'label') else kind) for name, kind in (
        ('kind', 's'), ('label', 's'), ('start_ms', 'f'), ('end_ms', 'f'),
        ('cpu_ms', 'f'), ('cycle', 'i'), ('movement', 'i'), ('handle', 'i'),
        ('scheduled_ms', 'f'), ('deadline_ms', 'f'), ('interval_ms', 'f'),
        ('skip', 'b'), ('active_before', 'b'), ('active_after', 'b'),
        ('timer_id', 'i'), ('scroll_arg', 'b'))]
    timer_fields = (
        ('identity', 'i'), ('active', 'b'), ('task_done', 'b'),
        ('waiter_present', 'b'), ('waiter_done', 'b'), ('waiter_cancelled', 'b'),
        ('leaf', 's'), ('leaf_line', 'i'), ('run_line', 'i'),
        ('next_timer', 'f'), ('wait_time', 'f'), ('count', 'i'),
        ('sleep_when_ms', 'f'), ('sleep_cancelled', 'b'))
    caller_fields = (('site', 's'), ('line', 'i'), ('owner', 's'), ('owner_line', 'i'),
                     ('dispatch', 's'), ('dispatch_line', 'i'))
    for prefix in ('before', 'after', 'screen'):
        pipeline.extend((prefix + '.' + name, kind) for name, kind in (
            ('batch', 'i'), ('layout', 'b'), ('scroll', 'b'), ('repaint', 'b'),
            ('dirty', 'i'), ('callbacks', 'i')))
        pipeline.extend((prefix + '.timer.' + name, kind) for name, kind in timer_fields)
    pipeline.extend(('caller.' + name, kind) for name, kind in caller_fields)
    for prefix in ('resumed', 'suspended'):
        pipeline.extend((prefix + '.' + name, kind) for name, kind in (
            ('frame', 's'), ('line', 'i'), ('depth', 'i'), ('ticker_deadline_ms', 'f')))
    return dict(
        pipeline=ScalarRows(pipeline, 524288),
        spans=ScalarRows((('kind', 's'), ('start_ms', 'f'), ('end_ms', 'f'),
                          ('cpu_ms', 'f'), ('asynchronous', 'b'), ('handle', 'i')), 131072),
        paints=ScalarRows((('cycle', 'i'), ('movement', 'i'), ('at_ms', 'f'),
                           ('gap_ms', 'f'), ('handle', 'i'))
                          + tuple(('caller.' + name, kind) for name, kind in caller_fields)
                          + tuple(('screen.timer.' + name, kind) for name, kind in timer_fields)
                          + (('screen.batch', 'i'),), 65536))
