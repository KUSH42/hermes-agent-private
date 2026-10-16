"""Measure SEN mounted title composition against the committed pre-cache render."""
from __future__ import annotations

import argparse
import ast
import asyncio
import json
import platform
import runpy
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from hermes_cli.tui.widgets import AssistantNameplate
from hermes_cli.tui.widgets.renderers import TitledRule
import hermes_cli.tui.widgets.nameplate as owner


async def measure(base):
    tests = runpy.run_path("tests/tui/test_nameplate.py")
    source = subprocess.check_output(
        ["git", "show", f"{base}:hermes_cli/tui/widgets/nameplate.py"], text=True,
    )
    tree = ast.parse(source)
    render = next(fn for cls in tree.body if isinstance(cls, ast.ClassDef) and cls.name == "AssistantNameplate"
                  for fn in cls.body if isinstance(fn, ast.FunctionDef) and fn.name == "render")
    namespace = dict(vars(owner))
    exec(compile(ast.Module(body=[render], type_ignores=[]), "pre-cache-render", "exec"), namespace)
    reference = namespace["render"]
    records = []
    for count in (1, 3, 10):
        async with tests["_sen_host"](count).run_test(size=(160, 48)) as pilot:
            np = pilot.app.query_one(AssistantNameplate)
            rules = list(pilot.app.query(TitledRule))
            for rule in rules:
                rule._nameplate = np
            await pilot.pause()
            candidate = np.render
            builder = np._build_prepared_frame
            for state in tests["_SEN_STATES"]:
                pairs = []
                for revision in range(-1, 30):
                    pair = {}
                    for mode in (("before", "after") if revision % 2 else ("after", "before")):
                        tests["_sen_sample"](np, state, max(0, revision))
                        builds = 0

                        def baseline_render():
                            nonlocal builds
                            builds += 1
                            return reference(np)

                        def counted_build():
                            nonlocal builds
                            builds += 1
                            return builder()

                        np.render = baseline_render if mode == "before" else candidate
                        np._build_prepared_frame = counted_build
                        started = time.perf_counter_ns()
                        outputs = [rule.render() for rule in rules]
                        elapsed = (time.perf_counter_ns() - started) / 1_000_000
                        pair[mode] = {"ms": elapsed, "builds": builds}
                        pair[mode + "_signature"] = [tests["_sen_signature"](out) for out in outputs]
                    assert pair.pop("before_signature") == pair.pop("after_signature")
                    if revision >= 0:
                        pairs.append(pair)
                before = sorted(pair["before"]["ms"] for pair in pairs)[28]
                after = sorted(pair["after"]["ms"] for pair in pairs)[28]
                record = {"state": state, "consumers": count, "pairs": pairs,
                          "p95_before_ms": before, "p95_after_ms": after,
                          "p95_pass": after <= before + (.5 if count == 1 else 0),
                          "construction_reduction": 1 - 1 / count,
                          "construction_pass": all(pair["after"]["builds"] == 1 and pair["before"]["builds"] == count for pair in pairs)}
                records.append(record)
            np.render = candidate
            np._build_prepared_frame = builder
    return {"timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "base": base, "python": platform.python_version(), "os": platform.system(),
            "samples_per_pair": 30, "warmups": 1, "p95_rank": 29,
            "rows": records, "passed": all(row["p95_pass"] and row["construction_pass"] for row in records)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(measure(args.base))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"passed": result["passed"], "rows": [
        {key: row[key] for key in ("state", "consumers", "p95_before_ms", "p95_after_ms", "p95_pass")}
        for row in result["rows"]]}, indent=2))
