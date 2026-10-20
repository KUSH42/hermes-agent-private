"""Run serial rendering checks after verifying effective process resource limits."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
SOURCES = (
    'hermes_state.py', 'hermes_cli/tui/hermes.tcss',
    'hermes_cli/tui/services/transcript.py',
    *(f'hermes_cli/tui/transcript/{name}.py' for name in ('anchor', 'regions', 'replay', 'copy', 'snapshot', 'store', 'window')),
    'tests/tui/test_session_rendering.py', 'tests/tui/test_transcript_panel_integration.py',
)


def limits():
    group = next(line.split(':', 2)[2] for line in Path('/proc/self/cgroup').read_text(encoding='utf-8').splitlines() if line.startswith('0::'))
    boundary = Path('/sys/fs/cgroup') / group.lstrip('/')
    values = {name: (boundary / name).read_text(encoding='utf-8').strip() for name in ('cpu.max', 'memory.max', 'memory.swap.max')}
    values.update(nice=os.getpriority(os.PRIO_PROCESS, 0), io=subprocess.check_output(['ionice', '-p', str(os.getpid())], text=True).strip())
    assert values == dict(zip(('cpu.max', 'memory.max', 'memory.swap.max', 'nice', 'io'),
        ('200000 100000', str(6 * 1024**3), '0', 15, 'idle'))), values
    return values, boundary


def hashes(paths=SOURCES):
    return {name: hashlib.sha256((REPO / name).read_bytes()).hexdigest() for name in sorted(set(paths))}


def timestamp():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def main():
    out = ROOT / sys.argv[1]
    out.mkdir(exist_ok=False)
    resources, boundary = limits()
    files = sys.argv[2:]
    env = dict(os.environ, HERMES_TEST_WORKERS='1')
    env.pop('HERMES_TEST_TIMEOUT_SECONDS', None)
    record = dict(revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
        started_at=timestamp(), resources=resources, source_hashes=hashes(), runs=[])
    for index, file in enumerate(files):
        command = ['scripts/run_tests.sh', '-n', '0', '-q', '--tb=short', '-rA',
                   '-p', 'no:cacheprovider', '--junitxml=' + str(out / f'{index}.xml'), file]
        with (out / f'{index}.log').open('w') as log:
            result = subprocess.run(command, cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
        record['runs'].append(dict(command=command, returncode=result.returncode))
        (out / 'command.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
        print(f'{file}: exit {result.returncode}', flush=True)
    record.update(ended_at=timestamp(), source_hashes_after=hashes(), memory_events=(boundary / 'memory.events').read_text(encoding='utf-8'))
    (out / 'command.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    return int(any(run['returncode'] for run in record['runs']))


if __name__ == '__main__':
    sys.exit(main())
