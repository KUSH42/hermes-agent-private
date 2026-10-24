"""Check exact output, then benchmark fresh compositors with retained frames."""
import argparse
import copy
import gzip
import json
from pathlib import Path
import statistics
import time
import tracemalloc

from rich.text import Span, Text
from textual.style import Style

from candidate import PreparedStartupBanner, reference

HERE = Path(__file__).resolve().parent


def decode(saved):
    template = dict(saved)
    template["lines"] = [Text(row["plain"], style=row["style"], spans=[Span(*s) for s in row["spans"]])
                         for row in saved["lines"]]
    return template


def normalized(frame):
    return [[(char, str(segment.style or "")) for segment in strip for char in segment.text]
            for strip in frame.strips]


def assert_parity(template, frames, width, label):
    prepared = PreparedStartupBanner(template, width, Style())
    for index, (hero, logo) in enumerate(frames):
        expected = reference(template, hero, logo, width, Style())
        actual = prepared.compose(hero, logo)
        assert actual.plain == expected.plain, (label, index, "plain")
        assert [s.cell_length for s in actual.strips] == [s.cell_length for s in expected.strips], (label, index, "widths")
        assert normalized(actual) == normalized(expected), (label, index, "glyphs/styles/links")
        assert actual.get_height(None, width) == expected.get_height(None, width), (label, index, "height")
    return {"fixture": label, "width": width, "frames": len(frames),
            "fallback_frames": prepared.fallback_count}


def fixtures():
    base = {"lines": [Text("start", style="bold #abcdef"),
                      Text("..XXXX..........", style="on #123456"),
                      Text("..XXXX.........."), Text("....YYYY........"), Text("tail  "), Text("")],
            "hero_row": 1, "hero_col": 2, "hero_width": 4, "hero_height": 2,
            "logo_row": 3, "logo_col": 4, "logo_width": 4, "logo_height": 1}
    yield "short-terminal", base, 20
    for label, row, col in (("wide-prefix", "中..XXXX.......", 3),
                             ("combining-prefix", "e\u0301..XXXX.......", 4),
                             ("unsafe-combining-boundary", "e\u0301XXXX.........", 1),
                             ("tabs", "\t.XXXX.........", 2)):
        template = copy.deepcopy(base)
        template["lines"][1] = Text(row)
        template["lines"][2] = Text(row)
        template["hero_col"] = col
        yield label, template, 20
    disabled = copy.deepcopy(base)
    disabled["logo_row"] = None
    yield "logo-disabled", disabled, 20
    overlap = copy.deepcopy(base)
    overlap["logo_row"] = 1
    yield "overlap", overlap, 20
    yield "folded", base, 8


def trial(template, inputs, width, candidate, allocations=False):
    if allocations:
        tracemalloc.start()
    began_wall = time.monotonic()
    began_cpu = time.process_time()
    if candidate:
        prepared = PreparedStartupBanner(template, width, Style())
        retained = [prepared.compose(hero, logo) for hero, logo in inputs]
    else:
        retained = [reference(template, hero, logo, width, Style()) for hero, logo in inputs]
    cpu = time.process_time() - began_cpu
    wall = time.monotonic() - began_wall
    peak = tracemalloc.get_traced_memory()[1] if allocations else None
    if allocations:
        tracemalloc.stop()
    assert len(retained) == len(inputs)
    return {"candidate": candidate, "wall_s": wall, "cpu_s": cpu, "peak_bytes": peak}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", action="store_true")
    args = parser.parse_args()
    data = json.loads(gzip.decompress((HERE / "captured-inputs-frames.json.gz").read_bytes()))
    assert len(data["templates"]) == 1, "Inspect multiple template captures before benchmarking"
    template = decode(data["templates"][0])
    inputs = [(hero, logo) for _, hero, logo in data["frames"]]
    checks = [assert_parity(template, inputs, width, "captured") for width in (80, 139, 180)]
    edge_inputs = [("", None), ("a", "logo"), ("界X\ne\u0301", ""),
                   ("\x1b[1;38;2;10;20;30mA   \x1b[0m", "\x1b[4mL\x1b[0m"),
                   ("\x1b]8;;https://example.invalid/\x1b\\X\x1b]8;;\x1b\\", "logo")]
    checks += [assert_parity(t, edge_inputs, width, label) for label, t, width in fixtures()]
    report = {"parity": checks, "timing": [], "allocation": [], "selection": "unverified"}
    print(json.dumps({"parity": checks}), flush=True)
    if args.benchmark:
        for candidate in (False, True):
            trial(template, inputs, 139, candidate)
        for sequence in range(5):
            for candidate in ((False, True) if sequence % 2 == 0 else (True, False)):
                result = trial(template, inputs, 139, candidate)
                report["timing"].append(result)
                print(json.dumps(result), flush=True)
        for candidate in (False, True):
            result = trial(template, inputs, 139, candidate, allocations=True)
            report["allocation"].append(result)
            print(json.dumps(result), flush=True)
        medians = {str(candidate): {name: statistics.median(r[name] for r in report["timing"]
                                                         if r["candidate"] == candidate)
                                    for name in ("wall_s", "cpu_s")}
                   for candidate in (False, True)}
        report["medians"] = medians
        report["cost_gate"] = (medians["True"]["wall_s"] <= .7 * medians["False"]["wall_s"]
                               and medians["True"]["cpu_s"] <= medians["False"]["cpu_s"]
                               and report["allocation"][1]["peak_bytes"] <= report["allocation"][0]["peak_bytes"])
        # Public-entry substitution and runtime acceptance remain separate gates.
        print(json.dumps({"cost_gate": report["cost_gate"], "medians": medians}), flush=True)
    (HERE / "probe.json").write_text(json.dumps(report, indent=2) + "\n")
