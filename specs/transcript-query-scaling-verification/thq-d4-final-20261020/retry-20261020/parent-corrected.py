"""Run the existing four parent terminal settings with bounded child scopes."""
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import uuid

HARNESS_ROOT = Path(__file__).resolve().parent
HERE = HARNESS_ROOT / 'corrected-parent'
ROOT = HARNESS_ROOT.parents[3]
HERE.mkdir(exist_ok=True)

if '--limited-child' in sys.argv:
    output = Path(sys.argv[2])
    group = next(line.split(':', 2)[2] for line in
                 Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
    base = Path('/sys/fs/cgroup') / group.lstrip('/')
    limits = {name: (base / name).read_text().strip()
              for name in ('cpu.max', 'memory.max', 'memory.swap.max')}
    limits['nice'] = os.getpriority(os.PRIO_PROCESS, 0)
    limits['io'] = subprocess.check_output(['ionice', '-p', str(os.getpid())], text=True).strip()
    expected = json.loads((HARNESS_ROOT / 'resources.json').read_text())
    assert limits == expected, (limits, expected)
    (output / 'resources.json').write_text(json.dumps(limits, indent=2) + '\n')
    os.execvp('bash', ['bash', '-c', sys.argv[3]])

for key in tuple(os.environ):
    if key.endswith(('_API_KEY', '_TOKEN', '_SECRET', '_PASSWORD', '_CREDENTIALS',
                     '_ACCESS_KEY', '_PRIVATE_KEY')) or key in ('FAL_KEY', 'GH_TOKEN', 'GITHUB_TOKEN', 'TMUX'):
        os.environ.pop(key)
os.environ['PYTHONPATH'] = str(ROOT)
os.environ['TERM'] = 'xterm-256color'
sys.path.insert(0, str(ROOT))

if '--case' in sys.argv:
    cols, rows, effects = map(int, sys.argv[2:5])
    output = HERE / 'terminal' / f'{cols}x{rows}-effects-{effects}'
    output.mkdir(parents=True)
    socket_dir = Path('/tmp') / ('thq-parent-' + uuid.uuid4().hex[:12])
    socket_dir.mkdir(mode=0o700)
    os.environ['TMUX_TMPDIR'] = str(socket_dir)
    namespace = runpy.run_path(str(ROOT / 'specs/tvv-verification/terminal_probe.py'))
    original = namespace['TmuxDriver']

    class LimitedDriver(original):
        def __init__(self, command, **kwargs):
            prefix = ['systemd-run', '--user', '--scope', '--quiet',
                      '-p', 'CPUQuota=200%', '-p', 'MemoryMax=6G', '-p', 'MemorySwapMax=0',
                      sys.executable, str(Path(__file__).resolve()), '--limited-child', str(output), command]
            super().__init__(shlex.join(prefix), **kwargs)

    namespace['parent'].__globals__['TmuxDriver'] = LimitedDriver
    namespace['parent'](output, cols=cols, rows=rows, effects=bool(effects))
else:
    assert json.loads((HARNESS_ROOT / 'result-corrected.json').read_text())['passed']
    commands = []
    for cols, rows in ((80, 24), (160, 48)):
        for effects in (0, 1):
            command = [sys.executable, str(Path(__file__).resolve()), '--case', str(cols), str(rows), str(effects)]
            commands.append(command)
            (HERE / 'parent-commands.json').write_text(json.dumps(commands, indent=2) + '\n')
            with (HERE / f'parent-{cols}x{rows}-{effects}.log').open('w') as log:
                result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
            print(f'{cols}x{rows} effects={effects} exit={result.returncode}', flush=True)
            if result.returncode:
                sys.exit(result.returncode)
