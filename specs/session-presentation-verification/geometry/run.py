"""Record serial geometry checks within verified desktop resource limits."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys

from importlib.metadata import version

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
SOURCES = (
    'agent/transcript_index.py', 'hermes_state.py',
    *(f'hermes_cli/tui/transcript/{name}.py' for name in
      ('geometry', 'policy', 'store', 'window', 'resources', 'replay', 'regions')),
    'tests/tui/test_transcript_geometry.py',
    'specs/session-presentation-verification/geometry/run.py',
    'scripts/run_tests.sh',
)


def hashes():
    paths = set(SOURCES) | {target.split('::')[0] for target in sys.argv[2:]}
    return {name: hashlib.sha256((REPO / name).read_bytes()).hexdigest()
            for name in sorted(paths) if (REPO / name).is_file()}


def timestamp():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def main():
    group = next(line.split(':', 2)[2] for line in
                 Path('/proc/self/cgroup').read_text(encoding='utf-8').splitlines()
                 if line.startswith('0::'))
    boundary = Path('/sys/fs/cgroup') / group.lstrip('/')
    limits = {name: (boundary / name).read_text(encoding='utf-8').strip() for name in
              ('cpu.max', 'memory.max', 'memory.swap.max')}
    limits.update(nice=os.getpriority(os.PRIO_PROCESS, 0),
                  io=subprocess.check_output(['ionice', '-p', str(os.getpid())],
                                             text=True).strip())
    assert limits == {'cpu.max': '100000 100000',
                      'memory.max': str(2 * 1024**3), 'memory.swap.max': '0',
                      'nice': 15, 'io': 'idle'}, limits
    out = ROOT / sys.argv[1]
    out.mkdir(exist_ok=False)
    env = dict(os.environ, HERMES_TEST_WORKERS='1', TVV_TRACE_DIR=str(out / 'frames'),
               SPR_RANGE_WORK_DIR=str(out / 'work'))
    env.pop('HERMES_TEST_TIMEOUT_SECONDS', None)
    record = dict(started_at=timestamp(), limits=limits, source_hashes=hashes(),
                  environment=dict(python=sys.version, platform=platform.platform(),
                                   sqlite=sqlite3.sqlite_version, textual=version('textual'),
                                   terminal=os.environ.get('TERM')),
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'],
                                                   text=True).strip(),
                  dirty=subprocess.check_output(['git', 'status', '--porcelain',
                                                 '--untracked-files=no'], text=True),
                  runs=[])
    for index, target in enumerate(sys.argv[2:]):
        command = ['scripts/run_tests.sh', '-n', '0', '-q', '--tb=short', '-rA',
                   '-p', 'no:cacheprovider', '--junitxml=' + str(out / f'{index}.xml'),
                   target]
        with (out / f'{index}.log').open('w', encoding='utf-8') as log:
            result = subprocess.run(command, cwd=REPO, env=env, stdout=log,
                                    stderr=subprocess.STDOUT)
        record['runs'].append(dict(command=command, returncode=result.returncode))
        (out / 'command.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        print(f'{target}: exit {result.returncode}', flush=True)
    record.update(ended_at=timestamp(), source_hashes_after=hashes(),
                  memory_events=(boundary / 'memory.events').read_text(encoding='utf-8'))
    (out / 'command.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    return int(any(run['returncode'] for run in record['runs']))


if __name__ == '__main__':
    sys.exit(main())
