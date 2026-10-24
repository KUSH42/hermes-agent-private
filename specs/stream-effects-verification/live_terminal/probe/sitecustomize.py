"""Test-only STE-T8 timing probe. Loaded through PYTHONPATH; patches Textual in memory only.

Writes raw samples to $STE_PROBE_OUT/probe.json when the process receives SIGUSR1.
SIGUSR2 writes only the state fields to probe-state.json; it is cheap enough to use inside
the timed window. Each dump carries an increasing `seq`. All intervals use time.monotonic().
"""
import gc
import json
import os
import signal
import sys
import threading
import time

_out = os.environ.get("STE_PROBE_OUT")
_mono = time.monotonic
# render: StylesCache.render_widget (the shared Widget.render_lines path); render_tui: stream effect
# renderer calls, labelled by class; pacer: (tick time, intended interval s, scheduling delay s, chars).
# scroll: OutputPanel follow-state trace for findings 5 and 7 (see _wrap_output_panel).
_samples = {"frame": [], "layout": [], "refresh": [], "write": [], "callback": [], "gc": [],
            "render": [], "render_tui": [], "pacer": [], "scroll": []}
_hooks = []
_bytes = [0]
_seq = [0]
_force_until = [None]  # EAFB-3 one-shot flag: the _mono() deadline for marking a `forward` load forced


def _wrap(cls, name, kind, label=None):
    original = getattr(cls, name)

    def wrapper(*args, **kwargs):
        start = _mono()
        try:
            return original(*args, **kwargs)
        finally:
            sample = (start, _mono() - start)
            if label is not None:  # callback samples carry the subscriber name
                sample += (label(args),)
            _samples[kind].append(sample)

    wrapper.__wrapped__ = original
    setattr(cls, name, wrapper)


def _gc_callback(phase, info):
    if phase == "start":
        _gc_callback.start = _mono()
    elif getattr(_gc_callback, "start", None) is not None:
        _samples["gc"].append((_gc_callback.start, _mono() - _gc_callback.start))
        _gc_callback.start = None


def _find_app():
    # The scan walks every live object, so it runs once; later dumps reuse the result.
    if getattr(_find_app, "app", None) is None:
        _find_app.app = next((obj for obj in gc.get_objects() if type(obj).__name__ == "HermesApp"
                              and getattr(obj, "_event_loop", None) is not None), None)
    return _find_app.app


def _dump(signum, _frame=None):
    """Signal handler: schedule the dump on the app loop (EAFB-1).

    A handler runs between two bytecodes of the Textual loop on the main thread. Reading
    `panel.region` there can start a full arrange inside an arrange in progress, which broke
    Textual's `_box_model_cache` (KeyError from LRUCache.set). Before the loop exists no panel exists."""
    loop = getattr(_find_app(), "_loop", None)
    if loop is None or loop.is_closed():
        _write_dump(signum)
    else:
        loop.call_soon_threadsafe(_write_dump, signum, True)


def _write_dump(signum, via_loop=False):
    _seq[0] += 1
    app = _find_app()
    clock = getattr(app, "_anim_clock", None)
    names = sorted(str(v) for v in getattr(clock, "_sub_names", {}).values())
    status = {}
    try:
        with open("/proc/self/status") as handle:
            for line in handle:
                key, _, value = line.partition(":")
                if key in ("VmRSS", "VmHWM"):
                    status[key] = value.strip()
    except OSError:
        status["error"] = "no /proc/self/status"
    try:
        from hermes_cli.tui.widgets._stream_effect import _stream_effect_cfg
        effect_cfg = dict(_stream_effect_cfg())
    except Exception as exc:  # recorded in the evidence; a missing config read is itself a finding
        effect_cfg = {"error": f"{type(exc).__name__}: {exc}"}
    panel = getattr(app, "_output_panel", None)
    window = getattr(panel, "history_window", None)
    payload = {
        "effect_cfg": effect_cfg,
        "scroll_state": str(getattr(panel, "scroll_state", None)),
        "history_at_live_edge": getattr(window, "at_live_edge", None),
        "output_region": list(panel.region) if panel is not None else None,
        "agent_running": getattr(app, "agent_running", None),
        "status_streaming": getattr(app, "status_streaming", None),
        "interrupt_source": getattr(app, "_interrupt_source", None),
        "browse_mode": getattr(app, "browse_mode", None),
        "focused": type(getattr(app, "focused", None)).__name__,
        "focused_text": getattr(getattr(app, "focused", None), "text", None),
        "seq": _seq[0],
        "via_loop": via_loop,
        "hooks": list(_hooks),
        "write_bytes": _bytes[0],
        "subscribers": names,
        "frame_count": getattr(clock, "_frame", None),
        "status": status,
        "gc_counts": gc.get_count(),
        "clock_now": _mono(),
    }
    if signum == signal.SIGUSR1:
        payload["samples"] = _samples
    path = os.path.join(_out, "probe.json" if signum == signal.SIGUSR1 else "probe-state.json")
    with open(path + ".tmp", "w") as handle:
        json.dump(payload, handle)
    os.replace(path + ".tmp", path)


def _wrap_pacer(cls):
    original = cls._tick

    def tick(self, *args, **kwargs):
        now, due = self._clock(), getattr(self, "_next_emit_at", None)
        before, cps = len(self._buf), self._cps
        try:
            return original(self, *args, **kwargs)
        finally:
            emitted = before - len(self._buf)
            if emitted > 0 and cps > 0 and due is not None:
                _samples["pacer"].append((now, 1.0 / cps, now - due, emitted))

    cls._tick = tick


def _panel_view(panel):
    window = panel.history_window
    return {"scroll_y": panel.scroll_y, "max_scroll_y": panel.max_scroll_y,
            "state": str(panel.scroll_state), "token": panel._user_scroll_token is not None,
            "layout_active": panel._layout_scroll_active,
            "window_live_edge": getattr(window, "at_live_edge", None),
            "window_authored": getattr(window, "authored_scroll", None)}


def _wrap_output_panel(cls):
    """Trace each follow-state transition with its writer's stack, and each user scroll decision."""
    import traceback
    watch_state, watch_y, by_user, resume = (cls.watch_scroll_state, cls.watch_scroll_y,
                                             cls._scroll_by_user, cls._resume_follow_at_bottom)

    def watch_scroll_state(self, old, new):
        if old != new:
            _samples["scroll"].append({"t": _mono(), "kind": "state", "old": str(old), "new": str(new),
                                       "view": _panel_view(self), "stack": traceback.format_stack(limit=14)[:-1]})
        return watch_state(self, old, new)

    def watch_scroll_y(self, old_y, new_y):
        user = self._user_scroll_token is not None
        if user or str(self.scroll_state) != "pinned":
            before = _panel_view(self)
            watch_y(self, old_y, new_y)
            _samples["scroll"].append({"t": _mono(), "kind": "y", "old": old_y, "new": new_y, "user": user,
                                       "before": before, "after_state": str(self.scroll_state)})
            return None
        return watch_y(self, old_y, new_y)

    def _scroll_by_user(self, y, *, animate=True):
        _samples["scroll"].append({"t": _mono(), "kind": "user", "y": y, "animate": animate,
                                   "view": _panel_view(self)})
        return by_user(self, y, animate=animate)

    def _resume_follow_at_bottom(self):
        before = _panel_view(self)
        resume(self)
        _samples["scroll"].append({"t": _mono(), "kind": "resume", "before": before,
                                   "after": _panel_view(self)})

    cls.watch_scroll_state, cls.watch_scroll_y = watch_scroll_state, watch_scroll_y
    cls._scroll_by_user, cls._resume_follow_at_bottom = _scroll_by_user, _resume_follow_at_bottom


def _wrap_history_window(cls):
    """Record each queued history scroll and each page load: `load_page` writes ANCHORED (EAF-1-T1).

    The `load_page` stack names its caller, so all call sites are covered, not only `_queue_scroll`."""
    import asyncio
    import traceback
    queue, load = cls._queue_scroll, cls.load_page

    def _queue_scroll(self, direction):
        _samples["scroll"].append({"t": _mono(), "kind": "queue", "direction": str(direction),
                                   "follows_reader": self._follows_reader(), "view": _panel_view(self.panel),
                                   "stack": traceback.format_stack(limit=10)[:-1]})
        return queue(self, direction)

    async def load_page(self, direction):
        record = {"t": _mono(), "kind": "load_page", "direction": str(direction),
                  "follows_reader": self._follows_reader(), "view": _panel_view(self.panel),
                  "stack": traceback.format_stack(limit=14)[:-1]}
        if direction == "forward" and _force_until[0] is not None and record["t"] <= _force_until[0]:
            # EAFB-3: queue the second `forward` while this load waits; _scroll_navigation replays it
            _force_until[0] = None
            record["forced"] = True
            asyncio.get_running_loop().call_soon(self._queue_scroll, "forward")
        _samples["scroll"].append(record)
        try:
            return await load(self, direction)
        finally:  # the exit time shows how long a queued direction waits behind this call
            _samples["scroll"].append({"t": _mono(), "kind": "load_page_done", "direction": str(direction),
                                       "view": _panel_view(self.panel)})

    cls._queue_scroll, cls.load_page = _queue_scroll, load_page


def _install_late():
    """Modules that hermes imports on first use. Each hook is recorded in `hooks` once installed."""
    pending = {"textual._styles_cache", "hermes_cli.stream_effects", "hermes_cli.tui.character_pacer",
               "hermes_cli.tui.widgets.output_panel", "hermes_cli.tui.transcript.window"}
    window = "hermes_cli.tui.transcript.window"  # imported when durable history starts, at any time
    deadline = _mono() + 120
    while pending and (_mono() < deadline or window in pending):
        time.sleep(0.2)
        for name in sorted(pending):
            module = sys.modules.get(name)
            if module is None:
                continue
            try:
                if name == "textual._styles_cache":
                    _wrap(module.StylesCache, "render_widget", "render")
                elif name == "hermes_cli.stream_effects":
                    for value in list(vars(module).values()):
                        if isinstance(value, type) and "render_tui" in vars(value):
                            _wrap(value, "render_tui", "render_tui", label=lambda args: type(args[0]).__name__)
                elif name == "hermes_cli.tui.widgets.output_panel":
                    _wrap_output_panel(module.OutputPanel)
                elif name == window:
                    controller = getattr(module, "TranscriptWindowController", None)
                    if controller is None:  # sys.modules holds the module before its class statement runs
                        continue
                    _wrap_history_window(controller)
                else:
                    _wrap_pacer(module.CharacterPacer)
                _hooks.append(name)
            except Exception as exc:
                # A failed hook is evidence, not a crash: it would end this thread and every later hook.
                _hooks.append(f"{name} failed: {type(exc).__name__}: {exc}")
            pending.discard(name)


def _install():
    while True:
        time.sleep(0.2)
        app_mod = sys.modules.get("textual.app")
        screen_mod = sys.modules.get("textual.screen")
        anim_mod = sys.modules.get("hermes_cli.tui.animation")
        if not (app_mod and screen_mod and anim_mod):
            continue
        break
    _wrap(screen_mod.Screen, "_on_timer_update", "frame")
    _wrap(screen_mod.Screen, "_refresh_layout", "layout")
    _wrap(screen_mod.Screen, "_compositor_refresh", "refresh")

    original_display = app_mod.App._display

    def display(self, screen, renderable):
        start = _mono()
        try:
            return original_display(self, screen, renderable)
        finally:
            _samples["write"].append((start, _mono() - start))
            text = getattr(renderable, "__len__", None)
            if text is not None:
                try:
                    _bytes[0] += len(renderable)
                except TypeError:
                    # A renderable whose __len__ does not return an int stays uncounted. write_bytes is
                    # informational only: no matrix or summarizer criterion reads it.
                    pass

    app_mod.App._display = display
    _wrap(anim_mod.AnimationClock, "_invoke", "callback",
          label=lambda args: str(args[0]._sub_names.get(args[1], "?")))
    gc.callbacks.append(_gc_callback)
    _hooks.append("frame")
    _install_late()


RESUME_SIGNAL = int(os.environ.get("STE_RESUME_SIGNAL", "0"))  # owner: live_terminal_matrix.py RESUME_SIGNAL
FORCE_SIGNAL = int(os.environ.get("STE_FORCE_SIGNAL", "0"))  # owner: live_terminal_matrix.py FORCE_SIGNAL


def _resume_follow(_signum, _frame=None):
    """Run OutputPanel's own Space resume on the event loop when the pane is not pinned.

    The wheel cannot always rejoin a fast stream in the windowed transcript (finding 7).
    action_pause_scroll toggles, so it runs only for a pane that is not pinned."""
    app = _find_app()
    panel = getattr(app, "_output_panel", None)
    loop = getattr(app, "_loop", None)
    if panel is None or loop is None:
        return  # no mounted panel yet: the harness sees an unchanged scroll_state and records it

    def resume():
        if str(getattr(panel, "scroll_state", "")) != "pinned":
            panel.action_pause_scroll()

    loop.call_soon_threadsafe(resume)


def _force_forward(_signum, _frame=None):
    """EAFB-3: queue a `forward` history load, then a second one while it waits (see load_page).

    This copies the flip run sequence: a queue from _refill_near_edge, then one from scroll_changed."""
    app = _find_app()
    loop = getattr(app, "_loop", None)
    if loop is None:
        _samples["scroll"].append({"t": _mono(), "kind": "force", "skipped": "no loop"})
        return

    def force():
        panel = getattr(app, "_output_panel", None)
        window = getattr(panel, "history_window", None)
        if window is None:
            _samples["scroll"].append({"t": _mono(), "kind": "force", "skipped": "no window"})
            return
        task = window._navigation_task
        now = _mono()
        _samples["scroll"].append({"t": now, "kind": "force", "view": _panel_view(panel),
                                   "started_task": task is None or task.done()})
        _force_until[0] = now + 1.0  # a later `forward` load from another caller is not marked forced
        window._queue_scroll("forward")

    loop.call_soon_threadsafe(force)


if _out:
    os.makedirs(_out, exist_ok=True)
    signal.signal(signal.SIGUSR1, _dump)
    signal.signal(signal.SIGUSR2, _dump)
    if RESUME_SIGNAL:
        signal.signal(RESUME_SIGNAL, _resume_follow)
    if FORCE_SIGNAL:
        signal.signal(FORCE_SIGNAL, _force_forward)
    threading.Thread(target=_install, daemon=True).start()
