"""Validate the two diagnostic traces and retain their largest-gap windows."""
from bisect import bisect_left
from verify_scalar_trace import verify
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[4]
out = root / 'specs/session-presentation-verification/geometry/range'
snapshot = root / '.handoff/spr-t4-renewal-20261021/baseline'


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def union(rows, low, high):
    covered, end = 0.0, low
    for a, b in sorted((max(low, r['start_ms']), min(high, r['end_ms']))
                       for r in rows if r['start_ms'] < high and r['end_ms'] > low):
        covered += max(0.0, b - max(end, a))
        end = max(end, b)
    return covered


def clean(value):
    if isinstance(value, str):
        value = value.replace(str(snapshot), '<baseline>').replace(str(root), '<repo>')
        value = value.replace(str(Path.home()), '<home>')
        return re.sub(r'/tmp/pytest-of-[^/]+/', '<pytest-temp>/', value)
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {clean(k): clean(v) for k, v in value.items()}
    return value


summary = dict(diagnostic_only=True,
               recorded_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
               prior_comparison=read(out / 'pipeline.json')['prior_comparison'],
               runs=[], runtime_repair_supported=False,
               limitation='Fixed scalar retention bounds the observer graph; instrumentation costs remain and cannot renew acceptance.',
               offline=verify())
archive = {}
expected_sources = read(out / 'renewal.json')['baseline_snapshot']
for stage, source_root, expected_key in (
        ('candidate', root, 'candidate_sources'), ('baseline', snapshot, 'sources')):
    directory = out / ('scalar-' + stage)
    raw = read(directory / 'probe.json')
    command = read(directory / 'command.json')
    timing = read(directory / 'timing/active-bash-160x48-cold-timing.json')
    resources = read(directory / 'resources.json')
    suite = ET.parse(directory / '0.xml').getroot().find('testsuite')
    counts = {k: int(suite.get(k)) for k in ('tests', 'failures', 'errors', 'skipped')}
    assert counts == dict(tests=1, failures=0, errors=0, skipped=0), counts
    assert command['source_hashes_before'] == command['source_hashes_after']
    assert all(r['returncode'] == 0 for r in command['runs'])
    assert all(int(line.split()[1]) == 0 for line in command['memory_events'].splitlines())
    assert raw['movements'] == 200
    assert raw['probe_sha256'] == digest(out / 'gap_probe.py')
    assert raw['window_sha256'] == command['source_hashes_after']['hermes_cli/tui/transcript/window.py']
    sources = {name: digest(source_root / name) for name in expected_sources[expected_key]}
    assert sources == expected_sources[expected_key]
    assert resources == command['limits']
    gaps = [[r['gap_ms'] for r in raw['paints'] if r['cycle'] == cycle and r['gap_ms'] is not None]
            for cycle in (0, 1)]
    assert [max(c) for c in gaps] == timing['frame_gap_max_ms']
    assert [sorted(c)[math.ceil(len(c) * .99) - 1] for c in gaps] == timing['frame_gap_p99_ms']
    assert [sum(g > timing['frame_period_ms'] * 1.5 for g in c) for c in gaps] == timing['dropped_frames']
    for buffer in raw['retention'].values():
        assert buffer['dropped'] == buffer['label_overflow'] == 0
        assert buffer['retained'] <= buffer['capacity']
    events = raw['pipeline']
    handles = {r['handle']: r for r in events if r['kind'] == 'handle'}
    assert all(p['handle'] in handles and handles[p['handle']]['start_ms'] <= p['at_ms']
               <= handles[p['handle']]['end_ms'] for p in raw['paints'])
    batches, opening = [], None
    for row in events:
        if row['kind'] == '_begin_batch' and row['before']['batch'] == 0:
            assert opening is None
            opening = row['start_ms']
        elif row['kind'] == '_end_batch' and row['after']['batch'] == 0 and opening is not None:
            batches.append(dict(start_ms=opening, end_ms=row['end_ms']))
            opening = None
    assert opening is None
    largest = []
    for paint in sorted((p for p in raw['paints'] if p['gap_ms'] is not None),
                        key=lambda p: p['gap_ms'], reverse=True)[:20]:
        high, low = paint['at_ms'], paint['at_ms'] - paint['gap_ms']
        overlap = [h for h in handles.values() if h['start_ms'] < high and h['end_ms'] > low]
        coverage = union(overlap, low, high)
        detail = dict(**paint, handle_union_ms=coverage,
                      outside_handles_ms=paint['gap_ms'] - coverage,
                      gc2_union_ms=union([s for s in raw['spans'] if s['kind'].endswith(':gc-2')], low, high),
                      layout_union_ms=union([s for s in raw['spans'] if s['kind'].endswith(':layout')], low, high),
                      batch_union_ms=union(batches, low, high),
                      longest_handles=sorted(overlap, key=lambda h: h['end_ms'] - h['start_ms'], reverse=True)[:4],
                      timer_events=[r for r in events if r['kind'] in ('timer', '_on_timer_update')
                                    and r['start_ms'] < high and r['end_ms'] > low])
        largest.append(detail)
    ranges = sorted((r['at_ms'] - r['gap_ms'], r['at_ms']) for r in largest)
    ends = [r[1] for r in ranges]
    selected = []
    for row in events:
        index = bisect_left(ends, row['start_ms'])
        if index < len(ranges) and ranges[index][0] <= row['end_ms']:
            selected.append(row)
    selected_handles = {r['handle']: r for r in selected if r['kind'] == 'handle'}
    assert all(p['handle'] in selected_handles for p in largest)
    # Full raw traces stay local. The archive keeps all work spans and paints,
    # plus callback/deadline/batch events intersecting the twenty largest gaps.
    archive[stage] = dict(probe={**raw, 'pipeline': selected}, command=command, timing=timing,
                          resources=resources, pipeline_events_total=len(events),
                          retention='Pipeline events intersecting the twenty largest paint intervals only.',
                          raw_sha256={str(p.relative_to(out)): digest(p) for p in (
                              directory / 'probe.json', directory / 'command.json',
                              directory / '0.xml', directory / 'resources.json',
                              directory / 'timing/active-bash-160x48-cold-timing.json')})
    run = dict(stage=stage, counts=counts, p95_ms=timing['p95_ms'],
               frame_gap_max_ms=timing['frame_gap_max_ms'],
               frame_gap_p99_ms=timing['frame_gap_p99_ms'], dropped_frames=timing['dropped_frames'],
               resources=resources, memory_events=command['memory_events'], cpu_stat=command['cpu_stat'],
               source_hashes=command['source_hashes_after'], runtime_source_hashes=sources,
               source_hashes_unchanged=True, benchmark_aggregation_matches=True,
               every_paint_has_handle=True, selected_window_coverage=True,
               probe_sha256=raw['probe_sha256'],
               benchmark_sha256=raw['benchmark_sha256'], movements=raw['movements'],
               retention=raw['retention'],
               event_counts=dict(Counter(r['kind'] for r in events)),
               batch_count=len(batches), batch_max_ms=max(r['end_ms'] - r['start_ms'] for r in batches),
               batches_over_frame_period=sum(r['end_ms'] - r['start_ms'] > timing['frame_period_ms'] for r in batches),
               largest_twenty_with_gc2=sum(r['gc2_union_ms'] > 0 for r in largest),
               largest=largest, command=command['runs'],
               started_at=command['started_at'], ended_at=command['ended_at'])
    summary['runs'].append(run)
    print(stage, json.dumps({k: run[k] for k in ('p95_ms', 'frame_gap_max_ms', 'event_counts',
          'batch_max_ms', 'batches_over_frame_period', 'largest_twenty_with_gc2')}), flush=True)
assert summary['runs'][0]['benchmark_sha256'] == summary['runs'][1]['benchmark_sha256']
assert summary['runs'][0]['probe_sha256'] == summary['runs'][1]['probe_sha256']
payload = json.dumps(clean(archive), separators=(',', ':')).encode() + b'\n'
with (out / 'scalar-traces.json.gz').open('wb') as file:
    file.write(gzip.compress(payload, mtime=0))
assert json.loads(gzip.decompress((out / 'scalar-traces.json.gz').read_bytes())) == clean(archive)
summary.update(
    archive_sha256=digest(out / 'scalar-traces.json.gz'),
    diagnostic_sources={name: digest(out / name) for name in (
        'gap_probe.py', 'scalar_trace.py', 'verify_scalar_trace.py', 'scalar_analyze.py')},
    preflight=clean(read(root / '.handoff/spr-scalar-20261021/preflight.json')),
    launch_environment=dict(PYTEST_PLUGINS='gap_probe', SPR_GAP_PIPELINE='1',
                            PYTHONPATH='<probe-directory>:<selected-source-root>',
                            SPR_GAP_PROBE_OUT='<fresh-output>/probe.json'),
    launcher_failure='Initial service used a relative runner path from the home directory; '
                     'Python exited 2 before pytest. The corrected launch sets WorkingDirectory '
                     'and an absolute runner path.',
    evidence_boundary='Full raw traces remain local; the archive retains all work spans and '
                      'paints plus pipeline events intersecting the twenty largest gaps.')
(out / 'scalar.json').write_text(json.dumps(clean(summary), indent=2) + '\n')
print('All result, source, aggregate, coverage, archive, and input checks pass.', flush=True)
