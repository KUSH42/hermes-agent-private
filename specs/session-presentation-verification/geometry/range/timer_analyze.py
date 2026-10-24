"""Verify timer/caller diagnostics and retain complete largest-gap windows."""
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
import math
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from boundary_analyze import digest, intersects, interval_partition


DIRECTORY = Path(__file__).resolve().parent
REPO = DIRECTORY.parents[3]
PREFIX = sys.argv[1] if len(sys.argv) > 1 else 'timer'


def read(path):
    return json.loads(path.read_text())


def analyze(stage, expected):
    directory = DIRECTORY / (PREFIX + '-' + stage)
    raw = read(directory / 'probe.json')
    command = read(directory / 'command.json')
    timing = read(directory / 'timing/active-bash-160x48-cold-timing.json')
    resources = read(directory / 'resources.json')
    suite = ET.parse(directory / '0.xml').getroot().find('testsuite')
    counts = {key: int(suite.get(key)) for key in ('tests', 'failures', 'errors', 'skipped')}
    assert counts == dict(tests=1, failures=0, errors=0, skipped=0), counts
    assert all(run['returncode'] == 0 for run in command['runs'])
    assert command['source_hashes_before'] == command['source_hashes_after']
    assert resources == command['limits']
    assert resources == {'cpu.max': '200000 100000', 'memory.max': str(6 * 1024**3),
                         'memory.swap.max': '0', 'nice': 15, 'io': 'idle'}
    assert all(int(line.split()[1]) == 0 for line in command['memory_events'].splitlines())
    assert raw['movements'] == 200
    assert raw['probe_sha256'] == digest(DIRECTORY / 'gap_probe.py')
    assert raw['window_sha256'] == command['source_hashes_after']['hermes_cli/tui/transcript/window.py']
    source_root = REPO if stage == 'candidate' else REPO / '.handoff/spr-t4-renewal-20261021/baseline'
    assert {name: digest(source_root / name) for name in expected} == expected
    for name in expected.keys() & command['source_hashes_before'].keys():
        assert command['source_hashes_before'][name] == expected[name]
    for buffer in raw['retention'].values():
        assert buffer['dropped'] == buffer['label_overflow'] == 0
    gaps = [[p['gap_ms'] for p in raw['paints'] if p['cycle'] == cycle and p['gap_ms'] is not None]
            for cycle in (0, 1)]
    assert [max(cycle) for cycle in gaps] == timing['frame_gap_max_ms']
    assert [sorted(c)[math.ceil(len(c) * .99) - 1] for c in gaps] == timing['frame_gap_p99_ms']
    assert [sum(g > timing['frame_period_ms'] * 1.5 for g in c) for c in gaps] == timing['dropped_frames']
    events = raw['pipeline']
    handles = {e['handle']: e for e in events if e['kind'] == 'handle'}
    for paint in raw['paints']:
        handle = handles[paint['handle']]
        assert handle['start_ms'] <= paint['at_ms'] <= handle['end_ms']
        assert paint['caller']['site'] and paint['screen']['timer']['identity']
    layouts = [e for e in events if e['kind'] == 'layout-call']
    assert layouts and all(e['caller']['site'] and isinstance(e['scroll_arg'], bool) for e in layouts)
    assert any(e['caller'].get('owner', '').startswith('hermes_cli.tui.transcript.window:') for e in layouts)
    assert all(e['caller'].get('owner') != 'hermes_cli.tui.frame_screen:_refresh_layout' for e in layouts)
    timers = {p['screen']['timer']['identity'] for p in raw['paints']}
    assert len(timers) == 1, timers
    timer_id = next(iter(timers))
    ticks = [e for e in events if e['kind'] == 'timer' and e['timer_id'] == timer_id]
    assert ticks
    largest = sorted((p for p in raw['paints'] if p['gap_ms'] is not None),
                     key=lambda p: p['gap_ms'], reverse=True)[:20]
    windows, selected = [], set()
    for paint in largest:
        high, low = paint['at_ms'], paint['at_ms'] - paint['gap_ms']
        rows = [e for e in events if intersects(e, low, high)]
        selected.update(e['handle'] for e in rows)
        spans = [s for s in raw['spans'] if intersects(s, low, high)]
        windows.append(dict(paint=paint, start_ms=low, end_ms=high,
                            partition=interval_partition(
                                [e for e in rows if e['kind'] == 'handle'],
                                [s for s in spans if s['kind'].endswith(':layout')],
                                [s for s in spans if s['kind'].endswith(':gc-2')], low, high),
                            layouts=[e for e in rows if e['kind'] == 'layout-call'],
                            timer_updates=[e for e in rows if e['kind'] == '_on_timer_update'],
                            screen_ticks=[e for e in rows if e['kind'] == 'timer' and e['timer_id'] == timer_id],
                            callbacks=sorted((e for e in rows if e['kind'] == 'handle'),
                                             key=lambda e: e['end_ms'] - e['start_ms'], reverse=True)[:3]))
    # Keep whole callbacks for all intersecting events, including the endpoint.
    retained = [e for e in events if e['handle'] in selected]
    assert all(p['handle'] in selected for p in largest)
    hashes = {str(path.relative_to(DIRECTORY)): digest(path) for path in (
        directory / 'probe.json', directory / 'command.json', directory / '0.xml',
        directory / 'resources.json', directory / 'timing/active-bash-160x48-cold-timing.json')}
    summary = dict(stage=stage, counts=counts, movements=raw['movements'],
                   frame_gap_max_ms=timing['frame_gap_max_ms'],
                   frame_gap_p99_ms=timing['frame_gap_p99_ms'], p95_ms=timing['p95_ms'],
                   dropped_frames=timing['dropped_frames'], frame_period_ms=timing['frame_period_ms'],
                   resources=resources, memory_events=command['memory_events'], cpu_stat=command['cpu_stat'],
                   started_at=command['started_at'], ended_at=command['ended_at'],
                   retention=raw['retention'], event_counts=dict(Counter(e['kind'] for e in events)),
                   screen_timer_id=timer_id, runtime_sources=expected,
                   benchmark_sha256=raw['benchmark_sha256'], probe_sha256=raw['probe_sha256'],
                   source_hashes_unchanged=True, benchmark_aggregation_matches=True,
                   every_paint_has_callback_and_timer=True, raw_sha256=hashes, windows=windows)
    archived = dict(pipeline=retained, paints=raw['paints'], spans=raw['spans'],
                    total_events=len(events), retention=raw['retention'], raw_sha256=hashes)
    print(stage, json.dumps({key: summary[key] for key in ('counts', 'frame_gap_max_ms', 'event_counts')}), flush=True)
    return summary, archived


def main():
    expected = read(DIRECTORY / 'renewal.json')['baseline_snapshot']
    result = dict(diagnostic_only=True, acceptance_renewed=False,
                  recorded_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'), runs=[])
    archive = {}
    for stage, key in (('candidate', 'candidate_sources'), ('baseline', 'sources')):
        summary, archive[stage] = analyze(stage, expected[key])
        result['runs'].append(summary)
    assert len({r['benchmark_sha256'] for r in result['runs']}) == 1
    assert len({r['probe_sha256'] for r in result['runs']}) == 1
    payload = json.dumps(archive, separators=(',', ':')).encode() + b'\n'
    archive_path = DIRECTORY / (PREFIX + '-traces.json.gz')
    archive_path.write_bytes(gzip.compress(payload, mtime=0))
    assert json.loads(gzip.decompress(archive_path.read_bytes())) == archive
    result.update(archive_sha256=digest(archive_path),
                  offline=read(REPO / '.handoff/spr-timer-20261021/offline.json'),
                  diagnostic_sources={name: digest(DIRECTORY / name) for name in (
                      'gap_probe.py', 'scalar_trace.py', 'timer_state.py',
                      'verify_timer_state.py', 'verify_scalar_trace.py',
                      'boundary_analyze.py', 'timer_analyze.py')})
    text = json.dumps(result, indent=2) + '\n'
    assert str(Path.home()) not in text and str(Path.home()).encode() not in payload
    (DIRECTORY / (PREFIX + '.json')).write_text(text)
    print('Result, source, aggregate, timer, archive, and overflow checks pass.', flush=True)


if __name__ == '__main__':
    main()
