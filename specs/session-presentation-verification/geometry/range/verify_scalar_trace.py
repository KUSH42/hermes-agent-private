"""Reject a diagnostic buffer that loses evidence or grows a retained graph."""
import gc

from scalar_trace import ScalarRows, observer_buffers


def verify():
    rows = ScalarRows((('kind', 's'), ('before.batch', 'i'), ('flag', 'b'),
                       ('stamp', 'f'), ('optional', 'i')), 20000)
    expected = dict(kind='synthetic-callback', before=dict(batch=2), flag=True,
                    stamp=1.23456789012345, optional=None)
    rows.append(expected)
    assert list(rows) == [expected]
    assert not gc.is_tracked(rows.buffer)
    gc.collect()
    before = len(gc.get_objects())
    for index in range(19999):
        rows.append({**expected, 'stamp': float(index)})
    gc.collect()
    growth = len(gc.get_objects()) - before
    assert growth < 20, growth
    assert rows.count == rows.capacity and len(rows.labels) == 1
    rows.require_complete()
    rows.append(expected)
    assert rows.dropped == 1
    try:
        rows.require_complete()
    except AssertionError:
        pass  # This check requires overflow to reject completeness.
    else:
        raise AssertionError('Row overflow was accepted')
    labels = ScalarRows((('label', 's'),), ScalarRows.LABEL_CAPACITY + 1)
    for index in range(ScalarRows.LABEL_CAPACITY):
        labels.append(dict(label=f'synthetic-{index}'))
    labels.append(dict(label='synthetic-excess'))
    labels.append(dict(label='x' * (ScalarRows.LABEL_CHARACTERS + 1)))
    assert labels.label_overflow == 2
    try:
        labels.require_complete()
    except AssertionError:
        pass  # Lost labels must reject completeness, like lost rows.
    else:
        raise AssertionError('Label overflow was accepted')
    buffers = observer_buffers()
    assert all(not gc.is_tracked(buffer.buffer) for buffer in buffers.values())
    return dict(passed=True, tracked_object_growth=growth,
                buffers={name: buffer.report() for name, buffer in buffers.items()})


if __name__ == '__main__':
    import json
    print(json.dumps(verify(), indent=2))
