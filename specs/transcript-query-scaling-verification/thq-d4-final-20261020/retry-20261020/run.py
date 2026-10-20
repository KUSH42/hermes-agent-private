"""Run the single THQ-D4 harness retry and retain its unfiltered log gate."""
import ast
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[4]
EVIDENCE = Path(__file__).resolve().parent
HARNESS = Path.home() / '.hermes/tui-e2e-harness/e2e2.py'


def save(name, data):
    (EVIDENCE / name).write_text(json.dumps(data, indent=2) + '\n')


def processes():
    output = subprocess.check_output(['ps', '-eo', 'pid=,args='], text=True)
    return [line.strip() for line in output.splitlines()
            if re.search(r'\S*/(?:venv|\.venv)/bin/hermes(?:\s|$)|\bpython\S*\s+-m\s+hermes_cli\.main\b', line)]


def resources():
    group = next(line.split(':', 2)[2] for line in
                 Path('/proc/self/cgroup').read_text().splitlines()
                 if line.startswith('0::'))
    base = Path('/sys/fs/cgroup') / group.lstrip('/')
    result = {name: (base / name).read_text().strip()
              for name in ('cpu.max', 'memory.max', 'memory.swap.max')}
    result['nice'] = os.getpriority(os.PRIO_PROCESS, 0)
    result['io'] = subprocess.check_output(['ionice', '-p', str(os.getpid())], text=True).strip()
    save('resources.json', result)
    assert result['cpu.max'] == '200000 100000', result
    assert result['memory.max'] == str(6 * 1024**3), result
    assert result['memory.swap.max'] == '0', result
    assert result['nice'] == 15 and result['io'].startswith('idle'), result


resources()
assert not processes(), 'Another Hermes process is running'
suffixes = ('_API_KEY', '_TOKEN', '_SECRET', '_PASSWORD', '_CREDENTIALS',
            '_ACCESS_KEY', '_PRIVATE_KEY')
for key in tuple(os.environ):
    if key.endswith(suffixes) or key in ('FAL_KEY', 'GH_TOKEN', 'GITHUB_TOKEN', 'TMUX'):
        os.environ.pop(key)
out = ROOT / '.handoff' / ('thq-d4-retry-' + uuid.uuid4().hex[:12])
assert not out.exists()
socket_dir = Path('/tmp') / (out.name + '-tmux')
socket_dir.mkdir(mode=0o700)
os.environ.update(TMUX_TMPDIR=str(socket_dir), DELAY='0.05', PARAS='50')
with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
command = [sys.executable, str(HARNESS), str(out), str(port)]
save('command.json', dict(command=command, out=str(out), out_previously_nonexistent=True,
     tmux_tmpdir=str(socket_dir), delay='0.05', paragraphs=50,
     started_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')))
samples = []
with (EVIDENCE / 'harness.log').open('w') as log:
    child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
    while child.poll() is None:
        samples.append(dict(elapsed_seconds=time.monotonic(), processes=processes()))
        time.sleep(1)
code = child.returncode
save('process-samples.json', samples)
log_path = Path.home() / '.hermes/logs/tui.log'
before = (out / 'tui-before-teardown.log').read_bytes()
trace = (out / 'trace.log').read_bytes()
for name, payload in (('tui-before-teardown.log.gz', before), ('trace.log.gz', trace)):
    (EVIDENCE / name).write_bytes(gzip.compress(payload, mtime=0))
deadline = time.monotonic() + 20
while processes() and time.monotonic() < deadline:
    time.sleep(.2)
remaining = processes()
(EVIDENCE / 'tui-after-teardown.log.gz').write_bytes(gzip.compress(log_path.read_bytes(), mtime=0))
module = ast.parse((ROOT / 'cli.py').read_text())
cap = None
for node in module.body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '_TUI_LOG_MAX_BYTES' for t in node.targets):
        cap = eval(compile(ast.Expression(node.value), '<log-cap>', 'eval'), {'__builtins__': {}})
        break
assert cap is not None
freeze = re.findall(rb'Froze \d+ startup objects', before)
result = dict(exit_code=code, log_bytes=len(before), log_cap_bytes=cap,
              startup_freezes=len(freeze), error_records=len(re.findall(rb'\bERROR\b', before)),
              tracebacks=before.count(b'Traceback'), pass_end_lines=trace.count(b'PASS-END'),
              maximum_hermes_processes=max((len(s['processes']) for s in samples), default=0),
              remaining_processes=remaining, out=str(out))
result['passed'] = (code == 0 and len(before) < cap and len(freeze) == 1
                    and result['error_records'] == result['tracebacks'] == 0
                    and result['pass_end_lines'] > 0
                    and result['maximum_hermes_processes'] == 1 and not remaining)
save('result.json', result)
print(json.dumps(result, indent=2), flush=True)
sys.exit(0 if result['passed'] else 1)
