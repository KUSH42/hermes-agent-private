"""Measure startup in memory; keep repository production modules unchanged."""
from __future__ import annotations

import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
import importlib.abc
import importlib.machinery
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
ROWS = []
LOCAL = threading.local()
START = time.monotonic()


def mark(stage, **values):
    if stage == "boundary._pre_start":
        values["value"] -= START
    ROWS.append({"stage": stage, "start": time.monotonic() - START,
                 "thread": threading.current_thread().name, **values})


@contextmanager
def span(stage):
    stack = getattr(LOCAL, "stack", None)
    if stack is None:
        stack = LOCAL.stack = []
    item = [time.monotonic(), 0.0, stage]
    stack.append(item)
    try:
        yield
    finally:
        duration = time.monotonic() - item[0]
        stack.pop()
        if stack:
            stack[-1][1] += duration
        ROWS.append({"stage": stage, "start": item[0] - START,
                     "duration": duration, "exclusive": duration - item[1],
                     "thread": threading.current_thread().name,
                     "parent": stack[-1][2] if stack else None})


def call(stage, function, *args, **kwargs):
    with span(stage):
        result = function(*args, **kwargs)
    if stage == "cache.lookup":
        # Lookup order in cli.py is hero, then logo, including cache-hit runs.
        mark("cache.result", hit=result is not None,
             frames=len(result) if result is not None else 0)
    if stage == "cache.write":
        from hermes_cli.tui._tte_cache import tte_cache_dir
        mark("cache.write.complete", frames=len(args[1]),
             exists=(tte_cache_dir() / (args[0] + ".json.gz")).exists())
    if stage == "playback.set_frame":
        mark("playback.success")
    return result


def frames(effect, name):
    with span(f"generation.{name}.iterator_init"):
        iterator = iter(effect)
    index = 0
    while True:
        try:
            with span(f"generation.{name}.{'first' if index == 0 else 'advance'}"):
                frame = next(iterator)
        except StopIteration:
            # Exhaustion is the measured iterator's normal completion condition.
            mark(f"generation.{name}.exhausted", frames=index)
            return
        mark(f"generation.{name}.raw", index=index)
        index += 1
        yield frame


CALLS = {
    "_strip_ansi_bg": "composition.strip_background",
    "_splice_startup_banner_frame": "composition.splice",
    "from_ansi": "composition.ansi_parse",
    "from_rich_text": "composition.rich_to_content",
    "_hero_ansi_with_stops_at": "composition.post_fade_construct",
    "load_tte_frames": "cache.lookup", "_load_logo": "cache.lookup",
    "save_tte_frames": "cache.write", "_save_logo": "cache.write",
    "set_frame": "playback.set_frame",
    "set_interval": "playback.timer_install",
    "join": "preparation.prelaunch_join",
}
FUNCTIONS = {
    "show_banner_with_startup_effect": "preparation.entry",
    "_play_startup_text_effect": "preparation.resolve_assets",
    "_play_tte_in_output_panel": "preparation.play_path",
    "_start_prelaunch_banner_worker": "preparation.prelaunch_start",
    "_ensure_startup_banner_artefacts": "preparation.artifacts",
    "_prelaunch_pre_produce_tte_frames": "preparation.prelaunch_generation",
    "_produce": "producer.hero", "_produce_logo": "producer.logo",
    "_process_remaining_cache_frames": "producer.cached_composition",
    "_tick": "playback.callback",
    "_work": "preparation.prelaunch_worker",
}
STARTUP = set(FUNCTIONS) | {"_process_raw_frame", "_install_timer"}


def helper(name):
    return ast.Attribute(ast.Name("_stp_probe", ast.Load()), name, ast.Load())


class Instrument(ast.NodeTransformer):
    def __init__(self, module):
        self.module = module
        self.scope = []

    def visit_FunctionDef(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()
        enabled = (self.module == "cli" and node.name in FUNCTIONS
                   and (node.name not in {"_work", "_tick", "_produce", "_produce_logo", "_process_remaining_cache_frames"}
                        or any(s in STARTUP for s in self.scope)))
        if enabled and (node.name != "_work" or node.lineno < 7100):
            first = 1 if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str) else 0
            node.body[first:] = [ast.With([ast.withitem(ast.Call(helper("span"), [ast.Constant(FUNCTIONS[node.name])], []))], node.body[first:])]
        if self.module.endswith("tte_runner") and node.name == "iter_frames":
            split = next(i for i, child in enumerate(node.body) if isinstance(child, ast.For))
            node.body.insert(1, ast.Expr(ast.Call(helper("mark"), [ast.Constant("generation.config")], [ast.keyword("effect", ast.Name("effect_name", ast.Load())), ast.keyword("params", ast.Name("params", ast.Load()))])))
            split += 1
            node.body[1:split] = [ast.With([ast.withitem(ast.Call(helper("span"), [ast.BinOp(ast.BinOp(ast.Constant("generation."), ast.Add(), ast.Name("effect_name", ast.Load())), ast.Add(), ast.Constant(".effect_setup"))], []))], node.body[1:split])]
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def active(self):
        return self.module == "cli" and any(s in STARTUP for s in self.scope)

    def visit_Call(self, node):
        self.generic_visit(node)
        name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ""
        stage = CALLS.get(name) if self.active() else None
        if self.active() and name == "wait" and isinstance(node.func, ast.Attribute):
            owner = ast.unparse(node.func.value)
            if owner in {"STARTUP_BANNER_READY", "OUTPUT_PANEL_WIDTH_READY", "prefetch_ready", "_logo_done"}:
                stage = "preparation.wait." + owner
        if self.active() and name == "append" and isinstance(node.func, ast.Attribute):
            owner = ast.unparse(node.func.value)
            if owner in {"anim_frames", "_logo_raw_frames"}:
                stage = "composition.buffer_append." + owner
        if self.module.endswith("terminal") and name == "sleep":
            stage = "generation.intentional_sleep"
        if self.module.endswith("tte_runner") and self.scope == ["iter_frames"] and name == "cls":
            stage = "generation.effect_construct"
        if stage:
            return ast.copy_location(ast.Call(helper("call"), [ast.Constant(stage), node.func, *node.args], node.keywords), node)
        return node

    def visit_For(self, node):
        self.generic_visit(node)
        if self.module.endswith("tte_runner") and self.scope == ["iter_frames"] and isinstance(node.iter, ast.Name) and node.iter.id == "effect":
            node.iter = ast.Call(helper("frames"), [node.iter, ast.Name("effect_name", ast.Load())], [])
        if self.active() and isinstance(node.target, ast.Name) and node.target.id == "_fi":
            node.body = [ast.With([ast.withitem(ast.Call(helper("span"), [ast.Constant("composition.post_fade_frame")], []))], node.body)]
        return node

    def visit_AnnAssign(self, node):
        self.generic_visit(node)
        if self.active() and isinstance(node.target, ast.Name) and node.target.id in {"_prelaunch_gen", "_logo_prelaunch_gen"}:
            event = ast.Expr(ast.Call(helper("mark"), [ast.Constant("boundary." + node.target.id)], [ast.keyword("adopted", ast.Constant(False))]))
            return [node, event]
        return node

    def visit_Assign(self, node):
        self.generic_visit(node)
        if not self.active():
            return node
        names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        extra = []
        for name in names:
            if name in {"_pre_start", "_prelaunch_gen", "_logo_prelaunch_gen", "exhausted"}:
                keywords = [ast.keyword("value", ast.Name(name, ast.Load()))]
                if name.endswith("gen"):
                    keywords = [ast.keyword("adopted", ast.Compare(ast.Name(name, ast.Load()), [ast.IsNot()], [ast.Constant(None)]))]
                if name == "exhausted":
                    keywords += [ast.keyword("producer_done", ast.Call(ast.Attribute(ast.Name("producer_done", ast.Load()), "is_set", ast.Load()), [], []))]
                extra.append(ast.Expr(ast.Call(helper("mark"), [ast.Constant("boundary." + name)], keywords)))
        if any(n in {"_lines", "_strips"} for n in names):
            return ast.copy_location(ast.With([ast.withitem(ast.Call(helper("span"), [ast.Constant("composition.cached_strips." + names[0])], []))], [node]), node)
        return [node, *extra]


class Loader(importlib.machinery.SourceFileLoader):
    def get_code(self, fullname):
        source = self.get_data(self.path).decode("utf-8")
        tree = Instrument(fullname).visit(ast.parse(source, self.path))
        ast.fix_missing_locations(tree)
        return compile(tree, self.path, "exec")

    def exec_module(self, module):
        module.__dict__["_stp_probe"] = sys.modules[__name__]
        super().exec_module(module)


class Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname not in {"cli", "hermes_cli.tui.tte_runner", "terminaltexteffects.engine.terminal"}:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec and spec.origin:
            spec.loader = Loader(fullname, spec.origin)
        return spec


def dump():
    """Write after playback and cache writers complete; do no per-frame IO."""
    import terminaltexteffects
    import textual
    module_path = Path(terminaltexteffects.__file__).resolve()
    metadata = {
        "utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "python": platform.python_version(), "os": platform.system() + " " + platform.release(),
        "cpu": platform.processor() or platform.machine(),
        "textual": textual.__version__,
        "tte": importlib.metadata.version("terminaltexteffects"),
        "tte_module_version": getattr(terminaltexteffects, "__version__", "absent"),
        "tte_module": str(module_path.relative_to(ROOT)) if module_path.is_relative_to(ROOT) else "isolated-tte/" + str(module_path.relative_to(module_path.parents[1])),
        "instrumented": os.environ["STP_INSTRUMENT"] == "1",
        "term": os.environ.get("TERM"), "dimensions": [140, 45],
    }
    for source, target in (("playback.callback", "playback.callback_interval"),
                           ("playback.success", "playback.frame_interval")):
        previous = None
        for row in sorted((r for r in ROWS if r["stage"] == source), key=lambda r: r["start"]):
            if previous is not None:
                ROWS.append({"stage": target, "start": row["start"],
                             "duration": row["start"] - previous, "thread": row["thread"]})
            previous = row["start"]
    summaries = {}
    for stage in sorted({r["stage"] for r in ROWS}):
        samples = sorted(r["duration"] for r in ROWS if r["stage"] == stage and "duration" in r)
        if samples:
            n = len(samples)
            summaries[stage] = {"count": n, "total": sum(samples),
                                "median": (samples[(n-1)//2] + samples[n//2]) / 2,
                                "p95": samples[math.ceil(.95*n)-1], "max": samples[-1],
                                "exclusive_total": sum(r["exclusive"] for r in ROWS if r["stage"] == stage and "exclusive" in r)}
    output = Path(os.environ["STP_OUTPUT"])
    with gzip.open(output, "wt", encoding="utf-8") as stream:
        json.dump({"metadata": metadata, "summary": summaries, "samples": ROWS}, stream)
    Path(str(output) + ".ready").touch()


def collector():
    # Observe completion; never alter the startup event, timer, or producer.
    log = Path(os.environ["HERMES_HOME"]) / "logs/agent.log"
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        entry_complete = (os.environ["STP_INSTRUMENT"] == "0"
                          or any(r["stage"] == "preparation.entry" for r in ROWS))
        if log.exists() and "TTE: playback done" in log.read_text() and entry_complete:
            for thread in threading.enumerate():
                if thread.name in {"hermes-tte-producer", "hermes-logo-tte", "hermes-banner-prelaunch"}:
                    thread.join(timeout=5)
            for thread in threading.enumerate():
                if thread.name in {"hermes-tte-cache-writer", "hermes-logo-tte-cache"}:
                    thread.join(timeout=5)
            dump()
            return
        time.sleep(.25)
    mark("probe.timeout")
    dump()


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    if os.environ["STP_INSTRUMENT"] == "1":
        sys.meta_path.insert(0, Finder())
    threading.Thread(target=collector, name="stp-collector", daemon=True).start()
    # Use the same public CLI dispatcher as `hermes chat`.
    sys.argv = ["hermes", "chat", "--provider", "custom", "--model", "synthetic-model"]
    from hermes_cli.main import main
    main()
