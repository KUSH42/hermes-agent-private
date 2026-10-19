"""Run the approved AOD selection serially with desktop resource limits."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
PRIOR = OUT.parent / 'renewal-20261019'

def utc():
    return datetime.now(timezone.utc).isoformat().replace('Z', 'Z')

def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')

files = json.loads((PRIOR / 'final-command.json').read_text())['files']
assert len(files) == 82 and len(set(files)) == 82
consumers = {'tests/tui/test_aud_c_core_services.py',
             'tests/tui/test_aud_h_services_resource.py'}
properties = ['CPUQuota=200%', 'MemoryHigh=4G', 'MemoryMax=6G',
              'MemorySwapMax=0', 'Nice=15', 'IOSchedulingClass=idle',
              'TasksMax=256', 'RuntimeMaxSec=600', 'OOMPolicy=stop']
write_json(OUT / 'manifest.json', dict(started_at=utc(), files=files,
    properties=properties, source='unchanged from handover; hashes not renewed',
    revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
    approval='2026-10-19: user says "ok go" after resource-limit proposal'))
results = []
for index, file in enumerate(files, 1):
    stem = f'{index:02d}-{Path(file).stem}'
    journal = OUT / stem
    journal.mkdir()
    unit = f'aod-serial-20261019-{os.getpid()}-{index}'
    workers = '1' if file in consumers else '0'
    command = ['systemd-run', '--user', '--wait', '--pipe', '--quiet',
               '--unit=' + unit, '--working-directory=' + str(ROOT)]
    for prop in properties:
        command += ['--property=' + prop]
    command += ['/usr/bin/env', 'HERMES_TEST_WORKERS=' + workers,
        'AOD_JOURNAL_DIR=' + str(journal),
        'PYTHONPATH=' + str(PRIOR) + os.pathsep + os.environ.get('PYTHONPATH', ''),
        'OMP_NUM_THREADS=1', 'OPENBLAS_NUM_THREADS=1', 'MKL_NUM_THREADS=1',
        '/usr/bin/bash', 'scripts/run_tests.sh', file, '-p', 'aod_watchdog',
        '--max-worker-restart=5', '-q', '-rs', '--tb=short',
        '--junitxml=' + str(OUT / (stem + '.xml'))]
    record = dict(file=file, unit=unit, workers=int(workers), started_at=utc(),
                  command=[arg.replace(str(Path.home()), '~') for arg in command])
    write_json(OUT / 'current.json', record)
    print(f'{index}/82 START {file}', flush=True)
    start = time.monotonic()
    with (OUT / (stem + '.log')).open('w') as log:
        process = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    record.update(returncode=process.returncode, elapsed_seconds=round(time.monotonic()-start, 3), finished_at=utc())
    metrics = subprocess.run(['systemctl', '--user', 'show', unit,
        '-p', 'Result', '-p', 'MemoryPeak', '-p', 'CPUUsageNSec',
        '-p', 'MemorySwapPeak', '-p', 'ExecMainStatus'], capture_output=True, text=True)
    record['metrics'] = metrics.stdout.strip()
    results.append(record)
    write_json(OUT / 'results.json', results)
    print(f'{index}/82 END exit={process.returncode} seconds={record["elapsed_seconds"]}', flush=True)
    if process.returncode not in (0, 1):
        print('STOP: infrastructure or resource limit failure; remaining files are unverified.', flush=True)
        break
write_json(OUT / 'finished.json', dict(finished_at=utc(), completed_files=len(results), total_files=len(files)))
