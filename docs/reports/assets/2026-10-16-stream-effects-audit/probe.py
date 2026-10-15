"""Measure isolated text effects and reproduce audit observations.

Run from the repository root with venv/bin/python and PYTHONPATH=.
These probes do not measure terminal paint or provider latency.
"""

import gc
import importlib.metadata
import json
import platform
import random
import statistics
import threading
import time
from datetime import datetime, timezone
from unittest.mock import MagicMock, PropertyMock, patch

from rich.cells import cell_len

from hermes_cli.stream_effects import VALID_EFFECTS, make_stream_effect
from hermes_cli.tui.animation import AnimationClock
from hermes_cli.tui.character_pacer import CharacterPacer
from hermes_cli.tui.widgets.renderers import LiveLineWidget


def run():
    random.seed(0)
    rows = []
    for length in (80, 1024, 8192):
        buf = ("sample text " * (length // 12 + 1))[:length]
        for name in VALID_EFFECTS:
            for state in ("fresh", "settled"):
                effect = make_stream_effect({"stream_effect": name})
                effect.register_token_tui(buf)
                if state == "settled":
                    for _ in range(length * 2 + 16):
                        if not effect.tick_tui():
                            # Generator can have future work after a false tick.
                            if name != "generator":
                                break
                effect.render_tui(buf, "#ffd700", "#cccccc")
                samples = []
                for _ in range(30):
                    start = time.perf_counter_ns()
                    rendered = effect.render_tui(buf, "#ffd700", "#cccccc")
                    samples.append((time.perf_counter_ns() - start) / 1e6)
                rows.append(dict(effect=name, length=length, state=state,
                                 median_ms=statistics.median(samples),
                                 p95_ms=sorted(samples)[28], spans=len(rendered.spans)))

    observations = {}
    for name in ("decrypt", "glitch_morph", "nier", "zalgo", "cosmic"):
        effect = make_stream_effect({"stream_effect": name})
        effect.register_token_tui("AAAA AAAA ")
        for _ in range(1 if name == "cosmic" else 3):
            effect.tick_tui()
        first = effect.render_tui("AAAA AAAA ", "#ffd700", "#cccccc").plain
        second = effect.render_tui("AAAA AAAA ", "#ffd700", "#cccccc").plain
        observations[name + "_render_changes_without_tick"] = first != second

    effect = make_stream_effect({"stream_effect": "nier"})
    effect.register_token_tui("AAAA")
    observations["nier_source_cells"] = 4
    observations["nier_initial_cells"] = cell_len(effect.render_tui("AAAA", "#ffd700", "#cccccc").plain)
    observations["breathe_tick_requests_paint"] = make_stream_effect({"stream_effect": "breathe"}).tick_tui()

    fragmented = []
    for count in (80, 1024, 8192):
        effect = make_stream_effect({"stream_effect": "glow_settle"})
        for _ in range(count):
            effect.register_token_tui("x")
        for _ in range(6):
            effect.tick_tui()
        samples = []
        for _ in range(30):
            start = time.perf_counter_ns()
            rendered = effect.render_tui("x" * count, "#ffd700", "#cccccc")
            samples.append((time.perf_counter_ns() - start) / 1e6)
        fragmented.append(dict(tokens=count, median_ms=statistics.median(samples),
                               p95_ms=sorted(samples)[28], spans=len(rendered.spans)))
    observations["glow_settle_settled_one_character_tokens"] = fragmented

    fake_app = MagicMock()
    message = fake_app.query_one.return_value.current_message
    message.current_prose_log.return_value._deferred_renders = []
    with patch.object(LiveLineWidget, "app", new_callable=PropertyMock, return_value=fake_app):
        widget = LiveLineWidget()
        widget._se_lock = threading.Lock()
        widget._se_effect = make_stream_effect({"stream_effect": "glitch_morph"})
        widget.append("first\nsecond")
        for _ in range(10):
            widget._se_effect.tick_tui()
        observations["multiline_live_buffer"] = widget._buf
        observations["multiline_effect_output"] = widget._se_effect.render_tui(widget._buf, "#ffd700", "#cccccc").plain

    for name in ("cascade", "generator"):
        effect = make_stream_effect({"stream_effect": name})
        for _ in range(100):
            effect.tick_tui()
        effect.register_token_tui("A")
        effect.tick_tui()
        observations[name + "_late_arrival"] = effect.render_tui("A", "#ffd700", "#cccccc").plain

    effect = make_stream_effect({"stream_effect": "generator", "stream_effect_gen_min_steps": 1,
                                 "stream_effect_gen_max_steps": 1})
    effect.register_token_tui("A    B")
    effect.tick_tui()
    observations["generator_false_tick_with_future_work"] = not effect.tick_tui() and effect._chars[-1][1] > 0

    class FakeTime:
        value = 0.0

        def __call__(self):
            return self.value

    clock_time = FakeTime()
    frame_clock = AnimationClock(clock=clock_time)
    fake_app = MagicMock()
    fake_app._anim_clock = frame_clock
    revealed = []
    pacer = CharacterPacer(60, revealed.append, app=fake_app, clock=clock_time)
    pacer.feed("x" * 240)
    for index in range(1, 61):
        clock_time.value = index / 30
        frame_clock.frame()
    observations["pacer_cps60_chars_after_two_seconds_at_30hz"] = len("".join(revealed))
    observations["pacer_cps60_target_chars_after_two_seconds"] = 120
    pacer.stop()
    frame_clock.dispose()
    return dict(timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                python=platform.python_version(), textual=importlib.metadata.version("textual"),
                rich=importlib.metadata.version("rich"), gc_enabled=gc.isenabled(),
                samples_per_case=30, results=rows, observations=observations)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
