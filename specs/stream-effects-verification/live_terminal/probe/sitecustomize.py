"""Test-only STE-T8 timing probe. Loaded through PYTHONPATH; patches Textual in memory only.

Writes raw samples to $STE_PROBE_OUT/probe.json when the process receives SIGUSR1.
All intervals use time.monotonic().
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
_samples = {"frame": [], "layout": [], "refresh": [], "write": [], "callback": [], "gc": []}
_bytes = [0]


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
    for obj in gc.get_objects():
        if type(obj).__name__ == "HermesApp" and getattr(obj, "_event_loop", None) is not None:
            return obj
    return None


def _dump(*_):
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
    payload = {
        "effect_cfg": effect_cfg,
        "agent_running": getattr(app, "agent_running", None),
        "interrupt_source": getattr(app, "_interrupt_source", None),
        "browse_mode": getattr(app, "browse_mode", None),
        "focused": type(getattr(app, "focused", None)).__name__,
        "samples": _samples,
        "write_bytes": _bytes[0],
        "subscribers": names,
        "frame_count": getattr(clock, "_frame", None),
        "status": status,
        "gc_counts": gc.get_count(),
        "clock_now": _mono(),
    }
    path = os.path.join(_out, "probe.json")
    with open(path + ".tmp", "w") as handle:
        json.dump(payload, handle)
    os.replace(path + ".tmp", path)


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
                    pass

    app_mod.App._display = display
    _wrap(anim_mod.AnimationClock, "_invoke", "callback",
          label=lambda args: str(args[0]._sub_names.get(args[1], "?")))
    gc.callbacks.append(_gc_callback)


if _out:
    os.makedirs(_out, exist_ok=True)
    signal.signal(signal.SIGUSR1, _dump)
    threading.Thread(target=_install, daemon=True).start()
