"""Run serial diagnostic controls inside the verified integration resource limits."""
from __future__ import annotations

import ast
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'specs/session-presentation-verification/rendering'),
                str(Path(__file__).resolve().parent)]

from run import limits, timestamp
import writer_costs
import writer_observer


def forwarding_check():
    """Verify parent forwarding and both CLI branches without starting a PTY."""
    path = ROOT / 'specs/session-presentation-verification/geometry/range/pty_probe.py'
    spec = importlib.util.spec_from_file_location('writer_costs_pty_control', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Forwarded(Exception):
        pass

    def execve(_program, arguments, _environment):
        assert arguments[-1] == '--observe-writer-costs'
        assert '--observe-writer' not in arguments
        raise Forwarded()

    with tempfile.TemporaryDirectory() as directory, patch.object(module, 'limits'), (
            patch.object(module.pty, 'fork', return_value=(0, 0))), (
            patch.object(module.fcntl, 'ioctl')), patch.object(module.os, 'execve', execve):
        try:
            module.parent(Path(directory) / 'forwarding', '160x48-1', observe_costs=True)
        except Forwarded:
            pass  # Expected control: the intercepted exec proves flag forwarding.
        else:
            raise AssertionError('Parent did not forward the diagnostic flag')

    entry = ast.Module(body=[ast.parse(path.read_text(encoding='utf-8')).body[-1]], type_ignores=[])
    for arguments, target in ((['--child', 'synthetic-output', '1', '--observe-writer-costs'], 'child'),
                              (['synthetic-output', '160x48-1', '--observe-writer-costs'], 'parent')):
        with patch.object(sys, 'argv', [str(path), *arguments]), patch.object(module, target) as called:
            namespace = dict(vars(module), __name__='__main__')
            exec(compile(entry, str(path), 'exec'), namespace)
            assert called.call_count == 1
            assert called.call_args.args[-2:] == (False, True)
    return dict(passed=True, checks=['parent-exec-forwarding', 'child-cli', 'parent-cli'])


def main():
    path = Path(sys.argv[1])
    resources, boundary = limits()
    sources = [
        'hermes_state.py', 'hermes_cli/tui/services/transcript.py',
        'hermes_cli/tui/transcript/store.py', 'tests/tui/test_transcript_store.py',
        'specs/session-presentation-verification/geometry/range/pty_probe.py',
        *(f'specs/session-presentation-verification/integration/{name}.py'
          for name in ('writer_costs', 'writer_costs_verify', 'writer_observer')),
    ]

    def hashes():
        return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}

    record = dict(started_at=timestamp(), resources=resources, source_hashes=hashes(),
                  revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip())
    for name, check in (('existing_controls', writer_observer.self_check),
                        ('phase_controls', writer_costs.self_check)):
        output = io.StringIO()
        with redirect_stdout(output):
            check()
        record[name] = json.loads(output.getvalue())
    record.update(forwarding=forwarding_check(), control_cost=writer_costs.cost_check(),
                  ended_at=timestamp(), source_hashes_after=hashes(),
                  memory_events=(boundary / 'memory.events').read_text(encoding='utf-8'))
    assert record['source_hashes'] == record['source_hashes_after']
    path.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(passed=True, existing_controls=len(record['existing_controls']['cases']),
                         phase_controls=len(record['phase_controls']['checks']),
                         forwarding=record['forwarding'], control_cost=record['control_cost'])))


if __name__ == '__main__':
    main()
