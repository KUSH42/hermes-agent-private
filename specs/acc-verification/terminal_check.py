"""Check archive controls, painted geometry, focus, and copy through tmux."""
from datetime import datetime, timezone
import itertools
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import tempfile
import time

from tools.tui_audit.tmux_driver import TmuxDriver

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent


def wait_for(callback, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = callback()
        if result:
            return result
        time.sleep(.05)
    raise AssertionError('ACC terminal check timed out')


def main():
    results = []
    for size, skin, accessible in itertools.product([(80, 24), (160, 48)], ['default', 'mono'], [False, True]):
        label = f'{size[0]}x{size[1]}-{skin}-accessible-{int(accessible)}'
        with tempfile.TemporaryDirectory(prefix='acc-terminal-') as scratch:
            control = Path(scratch)
            command = shlex.join(['env', 'TERM=xterm-256color', 'HERMES_REDUCED_MOTION=1',
                'HERMES_TYPEWRITER=0', f'HERMES_HOME={scratch}', f'ACC_CONTROL={scratch}',
                f'ACC_SKIN={skin}', f'HERMES_ACCESSIBLE={int(accessible)}', f'PYTHONPATH={ROOT}',
                str(ROOT / 'venv/bin/python'), str(OUT / 'terminal_app.py')])
            with TmuxDriver(command, cols=size[0], rows=size[1]) as driver:
                wait_for(lambda: (control / 'ready.json').exists())
                def capture(stage):
                    target = control / f'{stage}.json'
                    (control / f'{stage}.request').touch()
                    wait_for(target.exists)
                    state = json.loads(target.read_text())
                    pane = driver.capture()
                    (OUT / f'{label}-{stage}.term').write_text(pane)
                    assert not state['failed']
                    assert state['copy']['region'][1] == state['toggle']['region'][1]
                    assert state['copy']['region'][3] == state['toggle']['region'][3] == 1
                    assert state['copy']['label'] in pane and state['toggle']['label'] in pane
                    return state, pane
                initial, pane = capture('expanded')
                assert not initial['collapsed'] and initial['toggle']['focused']
                assert 'first = 1' in pane and 'second = 2' in pane
                driver.send_keys('Enter')
                time.sleep(.4)
                collapsed, pane = capture('collapsed')
                assert collapsed['collapsed'] and collapsed['toggle']['focused']
                assert 'first = 1' not in pane and 'second = 2' not in pane
                def click(button):
                    x, y, width, _height = button['region']
                    sequence = f'\x1b[<0;{x + max(1, width // 2) + 1};{y + 1}M\x1b[<0;{x + max(1, width // 2) + 1};{y + 1}m'
                    driver.send_keys(sequence, literal=True)
                    time.sleep(.4)
                click(collapsed['copy'])
                copied, _pane = capture('copied')
                assert copied['copied'] == ['first = 1\nsecond = 2\n']
                assert copied['collapsed'] and copied['copy']['focused']
                click(copied['toggle'])
                expanded, pane = capture('restored')
                assert not expanded['collapsed'] and expanded['toggle']['focused']
                assert pane.count('first = 1') == pane.count('second = 2') == 1
                driver.send_keys('C-q')
                results.append(dict(case=label, passed=True, final=expanded))
    from importlib.metadata import version
    result = dict(created_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        source='working tree ACC diff', python=platform.python_version(), textual=version('textual'),
        os=platform.platform(), terminal='xterm-256color', cases=results)
    (OUT / 'terminal-results.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
