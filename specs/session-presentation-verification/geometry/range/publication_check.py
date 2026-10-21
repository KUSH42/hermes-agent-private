"""Check retained publication boundaries without starting the application."""

import ast
import asyncio
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
from types import MethodType, SimpleNamespace

from textual import events
from textual.geometry import Size
from textual.message_pump import MessagePump
from textual.screen import Screen


DIRECTORY = Path(__file__).resolve().parent
REPO = DIRECTORY.parents[3]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def retained(stage, archived, recorded):
    """Keep missing raw evidence from becoming a publication claim."""
    for name, expected in archived['raw_sha256'].items():
        assert digest(DIRECTORY / name) == expected, name
    raw = json.loads((DIRECTORY / f'timer-final-{stage}/probe.json').read_bytes())
    command = json.loads((DIRECTORY / f'timer-final-{stage}/command.json').read_bytes())
    assert command['source_hashes_before'] == command['source_hashes_after']
    assert raw['window_sha256'] == command['source_hashes_after']['hermes_cli/tui/transcript/window.py']
    if stage == 'candidate':
        assert raw['window_sha256'] == digest(REPO / 'hermes_cli/tui/transcript/window.py')
    assert archived['paints'] == raw['paints']
    assert archived['spans'] == raw['spans']
    handles = {row['handle'] for row in archived['pipeline']}
    assert archived['pipeline'] == [row for row in raw['pipeline'] if row['handle'] in handles]
    paint = max((row for row in archived['paints'] if row['gap_ms'] is not None),
                key=lambda row: row['gap_ms'])
    assert paint['gap_ms'] == max(recorded['frame_gap_max_ms'])
    low, high = paint['at_ms'] - paint['gap_ms'], paint['at_ms']
    rows = [row for row in archived['pipeline']
            if row['start_ms'] < high and row['end_ms'] > low]
    layouts = [row for row in rows if row['kind'] == 'layout-call'
               and row['caller'].get('owner', '').endswith(':_geometry_update')]
    assert [row['scroll_arg'] for row in layouts] == [False, True]
    assert len({row['handle'] for row in layouts}) == 1
    handle = next(row for row in rows if row['kind'] == 'handle'
                  and row['handle'] == layouts[0]['handle'])
    assert handle['resumed']['frame'] == '_stage'
    assert handle['suspended']['frame'] == '_read'
    assert handle['before']['batch'] == 0 and handle['after']['batch'] == 1
    assert paint['caller']['dispatch'] == 'textual.message_pump:on_callback'
    assert paint['screen']['batch'] == 1
    counts = Counter((row['caller']['dispatch'], row['screen']['batch'])
                     for row in archived['paints'])
    assert counts['textual.message_pump:on_callback', 1] == 400
    return dict(gap_ms=paint['gap_ms'], cycle=paint['cycle'], movement=paint['movement'],
                geometry_handle=handle['handle'], resumed=handle['resumed'],
                suspended=handle['suspended'], layouts=layouts,
                batch_before=handle['before']['batch'], batch_after=handle['after']['batch'],
                queued_paints_in_batch=400, endpoint=paint)


def source_contract():
    """Locate the existing owners instead of copying their scheduling logic."""
    paths = ['hermes_cli/tui/transcript/window.py', 'hermes_cli/tui/transcript/regions.py']
    trees = {path: ast.parse((REPO / path).read_text()) for path in paths}
    methods = {node.name: node for node in ast.walk(trees[paths[0]])
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    geometry = methods['_geometry_update']
    assert not any(isinstance(node, ast.Await) for node in ast.walk(geometry))
    region_owner = next(node for node in trees[paths[1]].body
                        if isinstance(node, ast.ClassDef) and node.name == 'ReasoningRegions')
    reconcile = next(node for node in region_owner.body
                     if isinstance(node, ast.AsyncFunctionDef) and node.name == 'reconcile')
    transaction = next(node for node in ast.walk(reconcile) if isinstance(node, ast.With)
                       and any(isinstance(item.context_expr, ast.Call)
                               and isinstance(item.context_expr.func, ast.Attribute)
                               and item.context_expr.func.attr == '_geometry_update'
                               for item in node.items))
    assert not any(isinstance(node, ast.Await) for node in ast.walk(transaction))
    retire = next(node for node in ast.walk(reconcile) if isinstance(node, ast.Await)
                  and isinstance(node.value, ast.Call)
                  and isinstance(node.value.func, ast.Attribute)
                  and node.value.func.attr == 'retire_pending')
    assert transaction.end_lineno < retire.lineno
    caller = methods['reconcile']
    reasoning = next(node for node in ast.walk(caller) if isinstance(node, ast.Await)
                     and isinstance(node.value, ast.Call)
                     and isinstance(node.value.func, ast.Attribute)
                     and node.value.func.attr == 'reconcile'
                     and isinstance(node.value.func.value, ast.Attribute)
                     and node.value.func.value.attr == 'reasoning')
    begin = min(node.lineno for node in ast.walk(caller) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute) and node.func.attr == '_begin_paint_slice'
                and node.lineno > reasoning.end_lineno)
    assert not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and node.func.attr == '_paint_checkpoint'
                   and reasoning.end_lineno < node.lineno < begin for node in ast.walk(caller))
    namespace = {'asyncio': asyncio}
    # Execute the current checkpoint methods with controlled screen state.
    selected = [methods['_paint_pending'], methods['_paint_checkpoint']]
    exec(compile(ast.Module(body=selected, type_ignores=[]), paths[0], 'exec'), namespace)
    return namespace, dict(geometry=[geometry.lineno, geometry.end_lineno],
                           reasoning_publication=[transaction.lineno, transaction.end_lineno],
                           retirement=retire.lineno,
                           reasoning_call=[reasoning.lineno, reasoning.end_lineno], next_slice=begin)


async def controlled(checkpoints, service):
    """Show why a released batch alone does not service a queued paint."""
    queued, paints = [], []
    state = {'map': 'retained'}
    screen = SimpleNamespace(outer_size=Size(80, 24), is_current=True,
                             _dirty_widgets={'animation'}, _layout_widgets={},
                             _layout_required=False, _scroll_required=False,
                             _repaint_required=False, _recompose_required=False, _callbacks=[])
    app = SimpleNamespace(_batch_count=0, is_inline=False, _dom_ready=True, _closing=False,
                          screen=screen, _background_screens=[])
    app._display = lambda _screen, update: paints.append(dict(map=update, batch=app._batch_count))
    app._update_mouse_over = lambda _screen: None
    screen.app = app
    screen.screen = screen
    screen._update_timer = SimpleNamespace(pause=lambda: None)
    screen.screen_layout_refresh_signal = SimpleNamespace(publish=lambda _screen: None)

    def reflow(_screen, _size):
        state['map'] = 'uncompensated'
        return set(), set(), set()

    def visible(_screen, _size):
        state['map'] = 'compensated'
        return set()

    screen._compositor = SimpleNamespace(update_widgets=lambda _widgets: None,
        reflow=reflow, reflow_visible=visible, layers=[],
        render_update=lambda **_kwargs: state['map'])
    screen.call_later = lambda callback: queued.append(events.Callback(callback=callback))
    for name in ('_compositor_refresh', '_on_timer_update'):
        setattr(screen, name, MethodType(getattr(Screen, name), screen))
    window = SimpleNamespace(panel=SimpleNamespace(app=app, screen=screen),
                             _publication_current=lambda: True)
    for name in ('_paint_pending', '_paint_checkpoint'):
        setattr(window, name, MethodType(service[name], window))
    guards = []
    if checkpoints:
        for name, pending in (('_layout_required', True), ('_layout_widgets', {'owner': ['child']}),
                              ('_scroll_required', True), ('_recompose_required', True)):
            previous = getattr(screen, name)
            setattr(screen, name, pending)
            window._paint_pending()
            assert not paints and getattr(screen, name) is pending
            setattr(screen, name, previous)
            guards.append(name)
        app._batch_count = 1
        assert await window._paint_checkpoint()
        assert not paints and app._batch_count == 1
        app._batch_count = 0
        guards.append('outer_batch')
        window._publication_current = lambda: False
        assert not await window._paint_checkpoint()
        assert not paints
        guards.append('invalid_before')
        current = [True]
        window._publication_current = lambda: current[0]
        asyncio.get_running_loop().call_soon(current.__setitem__, 0, False)
        assert not await window._paint_checkpoint()
        assert paints == [dict(map='retained', batch=0)]
        guards.append('invalid_after_yield')
        paints.clear()
        screen._dirty_widgets.add('animation')
        window._publication_current = lambda: True
    if checkpoints:
        assert await window._paint_checkpoint()
        assert paints == [dict(map='retained', batch=0)]
    app._batch_count = 1
    Screen._refresh_layout(screen)
    assert not any(row['map'] == 'uncompensated' for row in paints)
    Screen._refresh_layout(screen, scroll=True)
    assert len(queued) == 2
    app._batch_count = 0
    if checkpoints:
        screen._dirty_widgets.add('animation')
        assert await window._paint_checkpoint()
        assert paints[-1] == dict(map='compensated', batch=0)
    # The caller opens its next slice before the queued callbacks run.
    app._batch_count = 1
    for callback in queued:
        await MessagePump.on_callback(screen, callback)
    assert paints[-2:] == [dict(map='compensated', batch=1)] * 2
    assert all(row['map'] != 'uncompensated' for row in paints)
    return dict(paints=paints, guards=guards)


def main():
    archive = json.loads(gzip.decompress((DIRECTORY / 'timer-final-traces.json.gz').read_bytes()))
    recorded = json.loads((DIRECTORY / 'timer-final.json').read_bytes())
    services, sites = source_contract()
    result = dict(diagnostic_only=True, acceptance_renewed=False,
                  recorded_at=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                  sources={name: digest(REPO / name) for name in (
                      'hermes_cli/tui/transcript/window.py', 'hermes_cli/tui/transcript/regions.py')},
                  checker_sha256=digest(Path(__file__)),
                  textual_version=version('textual'),
                  archive_sha256=digest(DIRECTORY / 'timer-final-traces.json.gz'),
                  sites=sites,
                  installed_sources={Path(cls.__module__.replace('.', '/') + '.py').name:
                      digest(Path(__import__(cls.__module__, fromlist=['']).__file__))
                      for cls in (Screen, MessagePump)},
                  retained={stage: retained(stage, data, recorded['runs'][index])
                            for index, (stage, data) in enumerate(archive.items())},
                  controlled_current=asyncio.run(controlled(False, services)),
                  controlled_checkpoints=asyncio.run(controlled(True, services)))
    (DIRECTORY / 'publication.json').write_text(json.dumps(result, indent=2) + '\n')
    print('Retained provenance, source boundaries, and controlled publication checks pass.')


if __name__ == '__main__':
    main()
