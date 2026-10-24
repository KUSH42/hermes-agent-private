"""Copy timer and caller scalars without retaining tasks or frame chains."""
import asyncio
import sys


def timer_snapshot(timer, base):
    """Distinguish a pending sleep from a ready task at the sample boundary."""
    task = timer._task
    waiter = getattr(task, '_fut_waiter', None)
    result = dict(identity=id(timer), active=timer._active.is_set(),
                  task_done=task.done() if task is not None else None,
                  waiter_present=waiter is not None,
                  waiter_done=waiter.done() if waiter is not None else None,
                  waiter_cancelled=waiter.cancelled() if waiter is not None else None)
    coroutine = task.get_coro() if task is not None else None
    while coroutine is not None:
        frame = getattr(coroutine, 'cr_frame', None)
        if frame is not None:
            result['leaf'] = frame.f_code.co_name
            result['leaf_line'] = frame.f_lineno
            if frame.f_locals.get('self') is timer and frame.f_code.co_name == '_run':
                result['run_line'] = frame.f_lineno
                for name in ('next_timer', 'wait_time', 'count'):
                    value = frame.f_locals.get(name)
                    if value is not None:
                        result[name] = ((value - base) * 1000 if name == 'next_timer'
                                        else value)
            handle = frame.f_locals.get('h')
            if isinstance(handle, asyncio.TimerHandle):
                result['sleep_when_ms'] = (handle._when - base) * 1000
                result['sleep_cancelled'] = handle.cancelled()
        coroutine = getattr(coroutine, 'cr_await', None)
    return result


def caller_snapshot():
    """Copy the observer wrapper's caller and nearest Hermes owner."""
    frame = sys._getframe(2)
    result = dict(site=frame.f_globals.get('__name__', '') + ':' + frame.f_code.co_name,
                  line=frame.f_lineno)
    try:
        for _ in range(24):
            if frame is None:
                break
            module = frame.f_globals.get('__name__', '')
            name = module + ':' + frame.f_code.co_name
            if 'dispatch' not in result and module in ('textual.message_pump', 'textual.screen'):
                result.update(dispatch=name, dispatch_line=frame.f_lineno)
            # This measured-cost wrapper forwards the layout to Screen.
            if (module.startswith('hermes_cli.')
                    and name != 'hermes_cli.tui.frame_screen:_refresh_layout'):
                result.update(owner=name,
                              owner_line=frame.f_lineno)
                break
            frame = frame.f_back
    finally:
        del frame
    return result
