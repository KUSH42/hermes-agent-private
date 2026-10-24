"""Reject timer traces that confuse sleeping, ready, paused, and ended tasks."""
import asyncio
import json
import time

from textual.timer import Timer

from scalar_trace import observer_buffers
from timer_state import caller_snapshot, timer_snapshot
from verify_scalar_trace import verify as verify_retention


async def verify_timer():
    """Use the installed Timer._run without delivering a callback or waiting."""
    class Target:
        pass

    target = Target()
    timer = Timer(target, 3600, skip=False)
    base = time.monotonic()
    timer._task = asyncio.create_task(timer._run())
    try:
        await asyncio.sleep(0)
        sleeping = timer_snapshot(timer, base)
        assert sleeping['active'] and sleeping['waiter_present']
        assert not sleeping['waiter_done'] and not sleeping['task_done']
        assert sleeping['sleep_when_ms'] < sleeping['next_timer']
        assert sleeping['wait_time'] > 0 and sleeping['count'] == 0
        timer.pause()
        timer._task._fut_waiter.set_result(None)
        ready = timer_snapshot(timer, base)
        assert not ready['active'] and ready['waiter_done']
        await asyncio.sleep(0)
        paused = timer_snapshot(timer, base)
        assert not paused['active'] and not paused['waiter_done']
        assert paused['leaf'] == 'wait' and 'sleep_when_ms' not in paused
        assert paused['count'] == 1
    finally:
        timer._task.cancel()
        try:
            await timer._task
        except asyncio.CancelledError:
            pass  # The diagnostic owns and cancels this synthetic timer task.
    ended = timer_snapshot(timer, base)
    assert ended['task_done'] and not ended['waiter_present']
    assert len({s['identity'] for s in (sleeping, ready, paused, ended)}) == 1

    def wrapper():
        return caller_snapshot()

    caller = wrapper()
    assert caller['site'].endswith(':verify_timer') and caller['line'] > 0
    bridge = {'__name__': 'hermes_cli.tui.frame_screen'}
    exec('def _refresh_layout(wrapper):\n    return wrapper()\n', bridge)
    owner = {'__name__': 'hermes_cli.tui.transcript.window'}
    exec('def restore_anchor(bridge, wrapper):\n    return bridge(wrapper)\n', owner)
    layout_caller = owner['restore_anchor'](bridge['_refresh_layout'], wrapper)
    assert layout_caller['site'] == 'hermes_cli.tui.frame_screen:_refresh_layout'
    assert layout_caller['owner'] == 'hermes_cli.tui.transcript.window:restore_anchor'
    invoke = {'__name__': 'textual._callback'}
    exec('def _invoke(wrapper):\n    return wrapper()\n', invoke)
    pump = {'__name__': 'textual.message_pump'}
    exec('def _on_callback(invoke, wrapper):\n    return invoke(wrapper)\n', pump)
    paint_caller = pump['_on_callback'](invoke['_invoke'], wrapper)
    assert paint_caller['dispatch'] == 'textual.message_pump:_on_callback'
    buffers = observer_buffers()
    for sample, caller in zip((sleeping, ready, paused, ended),
                              (caller, layout_caller, paint_caller, layout_caller)):
        row = dict(kind='layout-call', timer_id=sample['identity'], scroll_arg=True,
                   before=dict(timer=sample), after=dict(timer=sample), caller=caller)
        buffers['pipeline'].append(row)
        assert list(buffers['pipeline'])[-1] == row
        paint = dict(cycle=0, movement=1, at_ms=1.0, gap_ms=None, handle=1,
                     caller=caller, screen=dict(timer=sample, batch=1))
        buffers['paints'].append(paint)
        assert list(buffers['paints'])[-1] == paint
    for rows in buffers.values():
        rows.require_complete()
    return dict(passed=True, states=['sleeping', 'ready', 'paused', 'ended'],
                installed_timer_run=True, caller_and_scalar_roundtrip=True,
                buffers={name: rows.report() for name, rows in buffers.items()})


if __name__ == '__main__':
    print(json.dumps(dict(retention=verify_retention(), timer=asyncio.run(verify_timer())),
                     indent=2))
