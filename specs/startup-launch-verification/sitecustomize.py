"""Opt-in child hooks, loaded only by the external startup recorder."""
import functools
import gc
import importlib.abc
import importlib.machinery
import inspect
import json
import os
import signal
import sys
import threading
import time


_fd = int(os.environ["STARTUP_MARKER_FD"])
_mode = os.environ["STARTUP_OBSERVATION"]
_captured = []
_templates = []
_candidate_instances = {}
_candidate_checks = 0


def mark(stage, **values):
    os.write(_fd, (json.dumps({"stage": stage, "time": time.monotonic(),
                              "thread": threading.current_thread().name,
                              **values}) + "\n").encode())


mark("python.entry", pid=os.getpid(), interpreter=sys.executable)


def runtime_metadata(*_):
    # The parent requests metadata only after the measurement window closes.
    import importlib.metadata
    for name in ("textual", "terminaltexteffects"):
        module = sys.modules.get(name)
        mark("runtime.module", name=name, version=importlib.metadata.version(name),
             path=getattr(module, "__file__", None))
    mark("runtime.snapshot", threads=[t.name for t in threading.enumerate()])
    if os.environ.get("STARTUP_CANDIDATE"):
        mark("composition.candidate", checked=_candidate_checks,
             fallback_frames=sum(p.fallback_count for p in _candidate_instances.values()))
    capture_path = os.environ.get("STARTUP_CAPTURE_PATH")
    if capture_path:
        import gzip
        with gzip.open(capture_path, "wt") as handle:
            json.dump({"templates": _templates, "frames": _captured}, handle)
        mark("composition.captured", frames=len(_captured))


signal.signal(signal.SIGUSR1, runtime_metadata)


def gc_event(phase, info):
    mark("gc." + phase, generation=info["generation"])


if _mode == "sampled":
    gc.callbacks.append(gc_event)


def wrap(owner, name, stage):
    original = getattr(owner, name)

    @functools.wraps(original)
    def sync(*args, **kwargs):
        mark(stage + ".enter")
        try:
            return original(*args, **kwargs)
        finally:
            mark(stage + ".exit")

    @functools.wraps(original)
    async def asynchronous(*args, **kwargs):
        mark(stage + ".enter")
        try:
            return await original(*args, **kwargs)
        finally:
            mark(stage + ".exit")

    @functools.wraps(original)
    def generator(*args, **kwargs):
        mark(stage + ".enter")
        try:
            yield from original(*args, **kwargs)
        finally:
            mark(stage + ".exit")

    setattr(owner, name, asynchronous if inspect.iscoroutinefunction(original)
            else generator if inspect.isgeneratorfunction(original) else sync)


def instrument(module):
    name = module.__name__
    if name == "hermes_cli.main":
        wrap(module, "main", "dispatcher")
    elif name == "cli":
        for method, stage in (("__init__", "cli.construct"), ("run", "cli.run"),
                              ("show_banner_with_startup_effect", "banner")):
            wrap(module.HermesCLI, method, stage)
        if os.environ.get("STARTUP_CAPTURE_PATH"):
            original_splice = module.HermesCLI._splice_startup_banner_frame
            template_ids = {}

            @functools.wraps(original_splice)
            def capture(self, template, frame_text, logo_frame_text=None):
                key = id(template)
                if key not in template_ids:
                    template_ids[key] = len(_templates)
                    saved = {k: v for k, v in template.items() if k != "lines"}
                    saved["lines"] = [{"plain": line.plain, "style": str(line.style),
                                       "spans": [[s.start, s.end, str(s.style)] for s in line.spans]}
                                      for line in template["lines"]]
                    _templates.append(saved)
                _captured.append([template_ids[key], frame_text, logo_frame_text])
                return original_splice(self, template, frame_text, logo_frame_text)

            module.HermesCLI._splice_startup_banner_frame = capture
        if os.environ.get("STARTUP_CANDIDATE"):
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "startup-composition-verification"))
            from candidate import PreparedStartupBanner, reference
            from probe import normalized
            from textual.style import Style

            def candidate_splice(self, template, frame_text, logo_frame_text=None):
                global _candidate_checks
                app = module._hermes_app
                width = int(getattr(app, "_startup_output_panel_width", 0) or 0)
                if not width:
                    import shutil
                    width = shutil.get_terminal_size(fallback=(80, 24)).columns
                key = id(template), width
                if key not in _candidate_instances:
                    _candidate_instances[key] = PreparedStartupBanner(template, width, Style())
                frame = _candidate_instances[key].compose(frame_text, logo_frame_text)
                expected = reference(template, frame_text, logo_frame_text, width, Style())
                assert frame.plain == expected.plain
                assert [s.cell_length for s in frame.strips] == [s.cell_length for s in expected.strips]
                assert normalized(frame) == normalized(expected)
                _candidate_checks += 1
                return frame

            module.HermesCLI._splice_startup_banner_frame = candidate_splice
    elif name == "hermes_cli.tui.app":
        for method, stage in (("__init__", "app.construct"), ("run", "app.run"),
                              ("compose", "app.compose"), ("on_mount", "app.mount")):
            wrap(module.HermesApp, method, stage)
    elif name == "hermes_cli.tui.widgets.startup_banner":
        wrap(module.StartupBannerWidget, "set_frame", "banner.frame")
    elif name == "hermes_cli.tui._tte_cache":
        wrap(module, "save_tte_frames", "cache.write")
        original = module.load_tte_frames

        @functools.wraps(original)
        def load(*args, **kwargs):
            frames = original(*args, **kwargs)
            mark("cache.lookup", owner="logo" if args[0].startswith("logo-") else "hero",
                 hit=frames is not None)
            return frames

        module.load_tte_frames = load


class Loader:
    def __init__(self, original):
        self.original = original

    def create_module(self, spec):
        return self.original.create_module(spec)

    def exec_module(self, module):
        mark(module.__name__ + ".import.enter")
        self.original.exec_module(module)
        instrument(module)
        mark(module.__name__ + ".import.exit")


class Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in {"hermes_cli.main", "cli", "hermes_cli.tui.app",
                        "hermes_cli.tui.widgets.startup_banner", "hermes_cli.tui._tte_cache"}:
            spec = importlib.machinery.PathFinder.find_spec(fullname, path)
            if spec is not None:
                spec.loader = Loader(spec.loader)
            return spec
        return None


if _mode == "hooked":
    sys.meta_path.insert(0, Finder())
