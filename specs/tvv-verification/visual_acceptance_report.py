"""Summarize current synthetic visibility evidence; preserve historical cause gaps."""

import argparse
import gzip
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def read(path):
    if not path.exists():
        path = path.with_suffix(path.suffix + ".gz")
    return (
        gzip.open(path, "rt", encoding="utf-8").read()
        if path.suffix == ".gz"
        else path.read_text()
    )


def load(path):
    return json.loads(read(path))


def lines(path):
    return [json.loads(line) for line in read(path).splitlines()]


def intervals(values):
    result = []
    for value in values:
        if not result or value["frame"] != result[-1][-1]["frame"] + 1:
            result.append([])
        result[-1].append(value)
    return result


def describe_run(root):
    result = dict(
        manifest=load(root / "manifest.json"), execution=load(root / "execution.json")
    )
    result["source_hashes_match"] = load(root / "source-hashes-before.json") == load(
        root / "source-hashes-after.json"
    )
    if (root / "junit.xml").exists() or (root / "junit.xml.gz").exists():
        suites = ET.fromstring(read(root / "junit.xml")).findall("testsuite")
        result["tests"] = {
            key: sum(int(s.get(key, 0)) for s in suites)
            for key in ["tests", "failures", "errors", "skipped"]
        }
    return result


parser = argparse.ArgumentParser(
    description="Check synthetic painted traces against TVR/TVF contracts."
)
parser.add_argument("--integration", type=Path, required=True)
parser.add_argument("--terminal", type=Path, nargs="+", required=True)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
root = args.integration
report = dict(integration=describe_run(root), cases=[], terminal=[])
for file in sorted([
    *(root / "traces").glob("*.jsonl"),
    *(root / "traces").glob("*.jsonl.gz"),
]):
    if ".events." in file.name:
        continue
    name = file.name.removesuffix(".gz").removesuffix(".jsonl")
    frames = lines(file)
    event_file = root / "traces" / (name + ".events.jsonl")
    events = lines(event_file)
    matrix = name.split("-")[0] in ["turns", "overflow", "paging", "delays"]
    if not matrix:
        continue
    sources = load(root / "traces" / (name + ".sources.json"))
    source_checks = [
        dict(
            source=value["source"],
            accepted=value["accepted"],
            projected=value["projected"],
            retained_bytes=len(value["text"].encode("utf-8")),
            status=value["status"],
        )
        for value in sources
    ]
    case = dict(
        name=name,
        paints=len(frames),
        events=len(events),
        source_retention=source_checks,
        anchored_failures=[],
        geometry_failures=[],
        required_code_failures=[],
        pinned_lag=[],
        blank_intervals=[],
    )
    for frame in frames:
        for marker in frame.get("markers", []):
            if marker["rows"] != [marker["expected_row"]]:
                case["anchored_failures"].append(
                    dict(frame=frame["frame"], phase=frame["phase"], marker=marker)
                )
        if name.startswith("delays"):
            for value in frame.get("eligible_code", []):
                if not value["present"]:
                    case["required_code_failures"].append(
                        dict(frame=frame["frame"], source=value)
                    )
    for event in events:
        if (
            event["kind"] == "geometry-end"
            and event["follow"] == "pinned"
            and event["at_live_edge"]
            and event["scroll"] != event["maximum"]
        ):
            case["geometry_failures"].append(event["sequence"])
    lags = [
        f
        for f in frames
        if f["follow"] == "pinned" and f["at_live_edge"] and f["scroll"] != f["maximum"]
    ]
    for group in intervals(lags):
        first, last = group[0], group[-1]
        previous = [e for e in events if e["sequence"] <= first["event_sequence"]]
        phase = first["phase"]
        origin = (
            "resize delivery"
            if "resize" in phase
            else "explicit navigation"
            if phase in ["paging-live", "overflow-rejoin"]
            else "content growth"
        )
        case["pinned_lag"].append(
            dict(
                first=first["frame"],
                last=last["frame"],
                phase=phase,
                origin=origin,
                duration_seconds=(
                    frames[last["frame"] + 1]["monotonic"] - first["monotonic"]
                    if last["frame"] + 1 < len(frames)
                    else None
                ),
                recovery_frame=(
                    last["frame"] + 1 if last["frame"] + 1 < len(frames) else None
                ),
                gaps=[f["maximum"] - f["scroll"] for f in group],
                preceding_event=previous[-2]["kind"] if len(previous) > 1 else None,
                preceding_geometry=next(
                    (
                        e["sequence"]
                        for e in reversed(previous)
                        if e["kind"] == "geometry-end"
                    ),
                    None,
                ),
            )
        )
    first_code = next(
        (f["frame"] for f in frames if any("print(" in row for row in f["rows"])), None
    )
    blanks = [f for f in frames if not any("print(" in row for row in f["rows"])]
    for group in intervals(blanks):
        first, last = group[0], group[-1]
        collapse = next(
            (
                event
                for event in reversed(events)
                if event["kind"] == "collapse-begin"
                and event["sequence"] < first["event_sequence"]
            ),
            None,
        )
        visible_after_collapse = collapse is not None and any(
            frame["frame"] < first["frame"]
            and frame["event_sequence"] > collapse["sequence"]
            and any("print(" in row for row in frame["rows"])
            for frame in frames
        )
        if first_code is not None and last["frame"] < first_code:
            reason = "initial projection or reveal before first visible code"
        elif (
            first["phase"] == "paging-live"
            and collapse is not None
            and not visible_after_collapse
        ):
            reason = "intentional collapse and explicit live navigation; see collapse/expand events"
        else:
            reason = "unexplained"
        case["blank_intervals"].append(
            dict(
                first=first["frame"],
                last=last["frame"],
                phase=first["phase"],
                reason=reason,
            )
        )
    if name.startswith("paging"):
        case["resize_phases"] = {
            phase: dict(
                event_count=sum(e["phase"] == phase for e in events),
                marker_captures=[
                    e["marker"]
                    for e in events
                    if e["phase"] == phase and e["kind"] == "marker-capture"
                ],
                source_resolutions=sum(
                    e["phase"] == phase and e["kind"] == "source-resolution-end"
                    for e in events
                ),
                deliveries=[
                    e["delivered"]
                    for e in events
                    if e["phase"] == phase and e["kind"] == "resize-delivery"
                ],
            )
            for phase in ["resize-pinned", "resize-anchored"]
        }
    report["cases"].append(case)
for run in args.terminal:
    data = describe_run(run)
    directory = run / "terminal"
    data["case"] = load(directory / "result.json")
    grown = load(directory / "grown.json")
    marker = grown["marker"]
    expected = grown["expected_row"]
    checks = {}
    for screen in ["anchored-screen", "anchored-resized-screen"]:
        rows = load(directory / (screen + ".json")).splitlines()
        found = [i for i, row in enumerate(rows) if marker in row]
        checks[screen] = dict(
            marker=marker, expected=expected, observed=found, passed=found == [expected]
        )
    screen = load(directory / "rejoined-screen.json")
    checks["rejoined-screen"] = dict(
        last_source_visible=screen.count("print(107)") == 1
    )
    checks["raw_bytes"] = dict(
        artifact="terminal.bytes",
        retained=(directory / "terminal.bytes").exists()
        or (directory / "terminal.bytes.gz").exists(),
    )
    data["terminal_cell_checks"] = checks
    data["headless_comparison"] = dict(
        case="paging-"
        + str(data["case"]["initial_size"][0])
        + "-"
        + str(data["case"]["effects"]),
        same_contracts=[
            "exact anchored source row across resize",
            "pinned measured maximum",
            "exact retained source bytes",
        ],
        fixture_difference="Headless starts 120 lines; terminal grows 100 to 108 and uses real wheel input. Source identities differ by session.",
    )
    report["terminal"].append(data)
report["acceptance"] = dict(
    matrix_cases=len(report["cases"]),
    unexplained_blanks=sum(
        v["reason"] == "unexplained"
        for c in report["cases"]
        for v in c["blank_intervals"]
    ),
    anchored_failures=sum(len(c["anchored_failures"]) for c in report["cases"]),
    eligible_code_failures=sum(
        len(c["required_code_failures"]) for c in report["cases"]
    ),
    completed_pinned_geometry_failures=sum(
        len(c["geometry_failures"]) for c in report["cases"]
    ),
    pinned_lag_intervals=sum(len(c["pinned_lag"]) for c in report["cases"]),
    terminal_cases=len(report["terminal"]),
)
report["acceptance"]["source_retention_failures"] = sum(
    value["status"] != "ok"
    or value["accepted"] != value["retained_bytes"]
    or value["accepted"] != value["projected"]
    for case in report["cases"]
    for value in case["source_retention"]
)
report["acceptance"]["terminal_cell_failures"] = sum(
    not check.get("passed", check.get("last_source_visible", True))
    for terminal in report["terminal"]
    for check in terminal["terminal_cell_checks"].values()
)
report["acceptance"]["sources_unchanged"] = (
    report["integration"]["execution"]["unchanged_sources"]
    and report["integration"]["source_hashes_match"]
    and all(
        t["execution"]["unchanged_sources"] and t["source_hashes_match"]
        for t in report["terminal"]
    )
)
report["acceptance"]["matrix_complete"] = {
    case["name"] for case in report["cases"]
} == {
    f"{flow}-{width}-{effects}"
    for flow in ["turns", "overflow", "paging", "delays"]
    for width in [80, 160]
    for effects in [False, True]
}
report["acceptance"]["terminal_complete"] = {
    (case["case"]["initial_size"][0], case["case"]["effects"])
    for case in report["terminal"]
} == {(width, effects) for width in [80, 160] for effects in [False, True]}
report["acceptance"]["current_visual_passed"] = (
    report["acceptance"]["matrix_complete"]
    and report["acceptance"]["terminal_complete"]
    and report["acceptance"]["matrix_cases"] == 16
    and report["acceptance"]["terminal_cases"] == 4
    and all(
        report["acceptance"][key] == 0
        for key in [
            "unexplained_blanks",
            "anchored_failures",
            "eligible_code_failures",
            "completed_pinned_geometry_failures",
            "terminal_cell_failures",
            "source_retention_failures",
        ]
    )
    and report["acceptance"]["sources_unchanged"]
    and report["integration"]["execution"]["exit_status"] == 0
    and all(t["execution"]["exit_status"] == 0 for t in report["terminal"])
)
args.output.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report["acceptance"]))

raise SystemExit(0 if report["acceptance"]["current_visual_passed"] else 1)
