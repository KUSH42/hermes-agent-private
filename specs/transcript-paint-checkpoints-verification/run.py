"""Run one scoped selection after checking effective resource boundaries."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
mode = sys.argv[1]
out = ROOT / mode
out.mkdir(exist_ok=False)
group = next(line.split(':', 2)[2] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
boundary = Path('/sys/fs/cgroup') / group.lstrip('/')
limits = {name: (boundary / name).read_text().strip() for name in ('cpu.max', 'memory.max', 'memory.swap.max')}
limits.update(nice=os.getpriority(os.PRIO_PROCESS, 0), io=subprocess.check_output(['ionice', '-p', str(os.getpid())], text=True).strip())
assert limits == dict(zip(('cpu.max', 'memory.max', 'memory.swap.max', 'nice', 'io'), ('200000 100000', str(6 * 1024**3), '0', 15, 'idle'))), limits
(out / 'resources.json').write_text(json.dumps(limits, indent=2) + '\n')
env = os.environ.copy()
env.update(HERMES_TEST_WORKERS='1', TPC_TRACE_DIR=str(out / 'trace'))
env.pop('HERMES_TEST_TIMEOUT_SECONDS', None)
files = sys.argv[2:] or ['tests/tui/test_transcript_window.py', 'tests/tui/test_transcript_frame_continuity.py', 'tests/tui/test_transcript_resources.py', 'tests/tui/test_invariants.py']
benchmark = any('test_history_workloads_meet_local_latency_targets' in file for file in files)
if benchmark:
    env.update(HERMES_HISTORY_BENCHMARK='1', HERMES_TEST_TIMEOUT_SECONDS='600',
               HERMES_HISTORY_BENCHMARK_RESULTS=str(out / 'timing'))
else:
    env.setdefault('TVV_TRACE_DIR', str(out / 'frames'))
record = dict(revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(), limits=limits,
              started_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'), runs=[])
record['test_environment'] = {name: env[name] for name in (
    'HERMES_TEST_WORKERS', 'HERMES_TEST_TIMEOUT_SECONDS', 'HERMES_HISTORY_BENCHMARK',
    'TVV_TRACE_DIR') if name in env}
sources = sorted({file.split('::')[0] for file in files} | {
    'hermes_cli/tui/transcript/window.py', 'hermes_cli/tui/services/transcript.py',
    'hermes_cli/tui/frame_screen.py', 'tests/tui/test_transcript_window.py'})
record['source_hashes_before'] = {file: hashlib.sha256((REPO / file).read_bytes()).hexdigest() for file in sources}
for index, file in enumerate(files):
    command = ['scripts/run_tests.sh', '-n', '0', '--tb=short', '-q', '-rA', '-p', 'no:cacheprovider', '--junitxml=' + str(out / f'{index}.xml')]
    if benchmark:
        command += ['--timeout=600']
    else:
        command += ['-k', 'not test_history_workloads_meet_local_latency_targets']
    command.append(file)
    with (out / f'{index}.log').open('w') as log:
        result = subprocess.run(command, cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
    record['runs'].append(dict(command=command, returncode=result.returncode))
    (out / 'command.json').write_text(json.dumps(record, indent=2) + '\n')
    print(f'{file}: exit {result.returncode}', flush=True)
    if result.returncode:
        break
record.update(ended_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
              memory_events=(boundary / 'memory.events').read_text(), cpu_stat=(boundary / 'cpu.stat').read_text())
record['hashes'] = {file: hashlib.sha256((REPO / file.split('::')[0]).read_bytes()).hexdigest() for file in files}
record['source_hashes_after'] = {file: hashlib.sha256((REPO / file).read_bytes()).hexdigest() for file in sources}
(out / 'command.json').write_text(json.dumps(record, indent=2) + '\n')
sys.exit(record['runs'][-1]['returncode'])
