"""Pair SER-1 renderer costs against a committed stream_effects.py baseline."""
from __future__ import annotations

import argparse
import gc
import inspect
import importlib.util
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path

from rich.text import Text

import hermes_cli.stream_effects as candidate

ACCENT, TEXT = "#FFD700", "#CCCCCC"
SIZES = (80, 1024, 8192)
SAMPLES, WARMUP = 30, 5


def load_base(revision):
    source = subprocess.check_output(["git", "show", f"{revision}:hermes_cli/stream_effects.py"], text=True)
    path = Path(tempfile.mkdtemp()) / "stream_effects_base.py"
    path.write_text(source)
    spec = importlib.util.spec_from_file_location("hermes_cli._stream_effects_base", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def corpus(size):
    words = "the quick brown fox jumps over a lazy dog, then returns home. "
    return (words * (size // len(words) + 1))[:size]


def tokens(text, shape, styled):
    pieces = [text] if shape == "one" else list(text)
    if not styled:
        return pieces
    styles = ("#ff0000", "#00ff00", "bold #0000ff", "link https://example.test")
    return [Text(piece, style=styles[(i // 7) % len(styles)]) for i, piece in enumerate(pieces)]


def elapsed_api(module):
    return "clock" in inspect.signature(module.make_stream_effect).parameters


def build(module, effect, text, shape, styled, settle):
    """Feed one revision; the pre-SER-3 renderer accepts plain tokens and nominal ticks."""
    if not elapsed_api(module):
        renderer = module.make_stream_effect(candidate.normalize_stream_effect_config({"stream_effect": effect}))
        for token in tokens(text, shape, False):
            renderer.register_token_tui(token)
        for _ in range(100_000 if settle else 0):
            if not renderer.tick_tui():
                break
        return renderer
    now = [100.0]
    renderer = module.make_stream_effect({"stream_effect": effect}, clock=lambda: now[0])
    for token in tokens(text, shape, styled):
        renderer.register_token_tui(token)
    if settle:
        now[0] += 3.0
        renderer.advance_tui(now[0])
    return renderer


def advance(module, renderer):
    """Advance one nominal two-second schedule at 12 Hz."""
    for step in range(1, 25):
        renderer.advance_tui(100.0 + step / 12) if elapsed_api(module) else renderer.tick_tui()


def state(module, renderer, effect):
    if not elapsed_api(module):
        records = len(getattr(renderer, "_tokens", ()) or getattr(renderer, "_chars", ()) or ())
        return {"active_records": records, "pending": None}
    pending = renderer.needs_frame_tui()
    if effect not in candidate._CONTINUOUS_EFFECTS and pending:
        raise AssertionError(f"{effect} kept pending work after settlement")
    return {"active_records": len(renderer._records), "pending": pending}


def timed(call):
    gc.disable()
    try:
        start = time.perf_counter_ns()
        call()
        return (time.perf_counter_ns() - start) / 1e6
    finally:
        gc.enable()


def summary(samples):
    ordered = sorted(samples)
    return {"median_ms": statistics.median(ordered),
            "p95_ms": ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))],
            "samples_ms": ordered}


def allocation(module, effect, text, shape, styled):
    gc.collect()
    tracemalloc.start()
    renderer = build(module, effect, text, shape, styled, True)
    renderer.render_tui(text, ACCENT, TEXT)
    gc.collect()
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"peak_bytes": peak, "retained_bytes": current, "keep": id(renderer)}


def cell(modules, effect, size, shape, styled):
    text = corpus(size)
    record = {"effect": effect, "size": size, "shape": shape, "styled": styled}
    # The pre-SER-3 renderer has no styled-input API; its styled cells are not applicable.
    modules = {name: module for name, module in modules.items() if elapsed_api(module) or not styled}
    renderers = {name: build(module, effect, text, shape, styled, True) for name, module in modules.items()}
    for name, renderer in renderers.items():
        rendered = renderer.render_tui(text, ACCENT, TEXT)
        if rendered.plain != text:
            raise AssertionError(f"{name} {effect} {size} {shape} lost text")
        record[name] = {"spans": len(rendered.spans), **state(modules[name], renderer, effect)}
    settled = {name: [] for name in modules}
    fresh = {name: [] for name in modules}
    ticks = {name: [] for name in modules}
    # Fresh large renders are diagnostic only; one sample bounds quadratic baselines.
    fresh_samples = SAMPLES if size == 80 else 1
    for index in range(WARMUP + SAMPLES):
        order = list(modules) if index % 2 else list(reversed(modules))
        for name in order:
            renderer = renderers[name]
            sample = timed(lambda: renderer.render_tui(text, ACCENT, TEXT))
            active = build(modules[name], effect, text, shape, styled, False)
            if index >= WARMUP and len(fresh[name]) < fresh_samples or size == 80 and index < WARMUP:
                first = timed(lambda: active.render_tui(text, ACCENT, TEXT))
                if index >= WARMUP:
                    fresh[name].append(first)
            schedule = timed(lambda: advance(modules[name], active))
            if index >= WARMUP:
                settled[name].append(sample)
                ticks[name].append(schedule)
    for name, module in modules.items():
        record[name].update(settled_render=summary(settled[name]), fresh_render=summary(fresh[name]),
                            advance_2s=summary(ticks[name]))
        record[name].update(allocation(module, effect, text, shape, styled))
        record[name].pop("keep")
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="a4a2f3412de")
    parser.add_argument("--out", default="specs/stream-effects-verification/rendering-samples.json")
    parser.add_argument("--effects", nargs="*", default=candidate.VALID_EFFECTS)
    args = parser.parse_args()
    modules = {"before": load_base(args.base), "after": candidate}
    cells = []
    for effect in args.effects:
        for size in SIZES:
            for shape in ("one", "chars"):
                cells.append(cell(modules, effect, size, shape, False))
        cells.append(cell(modules, effect, 8192, "chars", True))
        print(effect, "done", file=sys.stderr)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "hermes_cli/stream_effects.py"], text=True))
    Path(args.out).write_text(json.dumps({
        "measured_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "base": args.base, "head": revision, "renderer_dirty": dirty,
        "python": platform.python_version(), "host": platform.node(), "gc": "disabled while timed",
        "samples": SAMPLES, "warmup": WARMUP, "cells": cells,
    }, indent=1))


if __name__ == "__main__":
    main()
