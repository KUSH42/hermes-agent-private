"""Replay retained PTY bytes and report startup evidence without selecting a fix."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import statistics

import pyte


def validate_trial(path):
    data = json.loads(gzip.decompress(path.read_bytes()))
    failures = []

    def check(condition, reason):
        if not condition:
            failures.append(reason)

    screen = pyte.Screen(*data["metadata"]["size"])
    stream = pyte.ByteStream(screen)
    found = {}
    raw = b""
    previous = 0
    for event in data["events"]:
        check(event["offset"] >= previous, "PTY receipt time moves backward")
        previous = event["offset"]
        raw += bytes.fromhex(event["bytes_hex"])
        check(len(raw) == event["end_byte"], "PTY byte offset differs")
        stream.feed(bytes.fromhex(event["bytes_hex"]))
        lines = screen.display
        if "takeover" not in found and any(x in raw for x in (b"\x1b[?1049h", b"\x1b[?1047h")):
            found["takeover"] = previous
        if ("paint" not in found and lines[9].startswith("╭─")
                and lines[41].startswith("⚕ Hermes") and lines[43].startswith("─" * 100)):
            found["paint"] = previous
        if "input_sent" in data["milestones"] and previous >= data["milestones"]["input_sent"]:
            if "input_ready" not in found and any("startup-ready-check" in x for x in lines[35:]):
                found["input_ready"] = previous
            if "input_ready" in found and "input_cleared" not in found and not any(
                    "startup-ready-check" in x for x in lines[35:]):
                found["input_cleared"] = previous
    required = ["takeover", "paint"]
    if data["metadata"]["kind"] == "ready":
        required += ["input_ready", "input_cleared"]
    else:
        check("TTE: playback done" in data["log"], "completion log absent")
    for name in required:
        check(name in found, name + " absent in replay")
        check(found.get(name) == data["milestones"].get(name), name + " replay differs")
    end = data.get("observation_end")
    check(end is not None, "observation end absent")
    runtime = {m["name"]: m for m in data["markers"] if m["stage"] == "runtime.module"}
    for name, version in (("textual", "8.2.8"), ("terminaltexteffects", "0.14.0")):
        check(name in runtime and runtime[name]["version"] == version
              and runtime[name]["path"], name + " loaded version/path absent or different")
    snapshots = [m for m in data["markers"] if m["stage"] == "runtime.snapshot"]
    check(len(snapshots) == 1, "one runtime snapshot required")
    for marker in data["markers"]:
        check(0 <= marker["offset"] <= marker["received"], "child clock/receipt order differs")
        if marker["stage"].startswith("runtime.") and end is not None:
            check(marker["offset"] >= end, "runtime metadata overlaps measurements")
    if end is not None:
        check(all(data["milestones"][name] <= end for name in required
                  if name in data["milestones"]), "observation window ends before milestone")
    spans = defaultdict(list)
    active = {}
    for marker in data["markers"]:
        stage = marker["stage"]
        key = (marker["thread"], stage.rsplit(".", 1)[0])
        if stage.endswith(".enter"):
            active[key] = marker["offset"]
        elif stage.endswith(".exit") and key in active:
            spans[key[1]].append(marker["offset"] - active.pop(key))
    return data, {"file": path.name, "failures": sorted(set(failures)),
                  "milestones": data["milestones"],
                  "runtime_threads": snapshots[0]["threads"] if snapshots else [],
                  "cache_lookups": [m for m in data["markers"] if m["stage"] == "cache.lookup"],
                  "cache_files": data["cache_files"],
                  "stage_wall_s": {name: sum(values) for name, values in spans.items()},
                  "stage_entries": {m["stage"]: m["offset"] for m in data["markers"]
                                    if m["stage"].endswith(".enter") and m["stage"] != "banner.frame.enter"}}


def profile_summary(path):
    data = json.loads(path.read_text())
    frames = data["shared"]["frames"]
    result = []
    for profile in data["profiles"]:
        counts = Counter()
        for stack, weight in zip(profile["samples"], profile["weights"]):
            names = {frames[i]["name"] for i in stack}
            for name in ("iter_frames", "enforce_framerate", "_produce_logo", "_work", "_splice_startup_banner_frame",
                         "_process_raw_frame", "_tick", "_wrap_and_format", "gc_event"):
                if name in names:
                    counts[name] += weight
        if counts or '"MainThread"' in profile["name"]:
            result.append({"thread": profile["name"], "sample_count": len(profile["samples"]),
                           "inclusive_sample_weight_s": dict(counts)})
    return {"file": path.name, "exporter": data["exporter"], "covered_threads": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    trials, records = [], []
    for path in sorted(args.directory.glob("*.json.gz")):
        trial, record = validate_trial(path)
        trials.append(trial)
        records.append(record)
    groups = defaultdict(lambda: defaultdict(list))
    for trial in trials:
        meta = trial["metadata"]
        label = meta["label"]
        key = ("baseline" if label.startswith("baseline-") else "profile",
               meta["mode"], meta["kind"], label.rsplit("-", 1)[-1] if label.startswith("baseline-") else "first")
        for name, value in trial["milestones"].items():
            groups[key][name].append(value)
    medians = [{"group": key, "n": len(next(iter(values.values()))),
                "seconds": {name: statistics.median(v) for name, v in values.items()}}
               for key, values in sorted(groups.items())]
    report = {"trials": records, "medians": medians,
              "profiles": [profile_summary(p) for p in sorted(args.directory.glob("*-samples.json"))],
              "failure_count": sum(len(r["failures"]) for r in records)}
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"trials": len(records), "failure_count": report["failure_count"],
                      "profiles": len(report["profiles"]), "medians": medians}, indent=2))
    raise SystemExit(bool(report["failure_count"]))
