"""EAFB run classifier: one line per run under OUT, then the batch counts.

Usage (from the repository root): venv/bin/python specs/stream-effects-verification/live_terminal/eafb_classify.py OUT

This file owns the run-counting rules of specs/2026-10-18-eaf1-verification-batch-b-spec.md
("Run classification" and the EAFB-3 decision table). Times print in seconds relative to `esc_t`;
probe, harness and server log times all use CLOCK_MONOTONIC.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
from pathlib import Path

CRASH = "LRUCache size="
COUNTED_LIMIT = 20  # the decision table uses the first 20 counted runs of a batch


def run_key(path: Path) -> tuple[str, int, int]:
    """Pair order, `control` before `effect`."""
    return path.parts[-4], int(path.parts[-3].removeprefix("pair")), 0 if path.parts[-2] == "control" else 1


def crashed(run_dir: Path) -> bool:
    return any(CRASH in pane.read_text(errors="replace") for pane in run_dir.glob("pane-*.txt"))


def events(result: dict) -> list[tuple[float, str]]:
    out = []
    for line in result.get("server_events", []):
        stamp, _, text = line.partition(" ")
        out.append((float(stamp), text))
    return out


def after_request(evts: list[tuple[float, str]], number: int) -> list[tuple[float, str]]:
    starts = [i for i, (_, text) in enumerate(evts) if text.startswith(f"stream request {number} ")]
    return evts[starts[0] + 1:] if starts else []


def pair_loads(scroll: list[dict]) -> list[tuple[dict, dict | None]]:
    """Each `load_page_done` pairs with the earliest open `load_page` (eaf1_load_page.py rule)."""
    pairs, open_ = [], []
    for record in scroll:
        if record["kind"] == "load_page":
            open_.append([record, None])
            pairs.append(open_[-1])
        elif record["kind"] == "load_page_done":
            if not open_:
                pairs.append([None, record])  # a done with no open load: EAFB-2-AC1 failure
                continue
            open_.pop(0)[1] = record
    return [tuple(p) for p in pairs]


def short_stack(stack: list[str] | None, frames: int = 3) -> str:
    found = []
    for entry in stack or []:
        hit = re.search(r'File "([^"]+)", line (\d+), in (\S+)', entry)
        if hit:
            found.append(f"{Path(hit.group(1)).name}:{hit.group(2)} {hit.group(3)}")
    return " < ".join(reversed(found[-frames:])) or "no stack"


def classify(run_dir: Path, result: dict) -> dict:
    esc_run = "no_esc_sample" not in result
    row = {"run": "/".join(run_dir.parts[-3:]), "esc_run": esc_run, "crash": crashed(run_dir),
           "direct_dumps": result.get("probe_direct_dumps")}
    if "error" in result:
        row["error"] = result["error"]
        return row
    fw, sc = result["follow_window"], result.get("scroll", {})
    esc_t = fw["start"]
    samples = json.loads(gzip.open(run_dir / "probe-samples.json.gz").read())
    scroll = samples["idle_b"]["samples"]["scroll"]
    rejoin_end = sc["t0"] + sc["wheel_s"] + (sc.get("space_resume_s") or 0)
    loads = pair_loads(scroll)
    row["unpaired_done"] = sum(1 for start, _ in loads if start is None)
    with_pre = [(s, d) for s, d in loads if s is not None and s["direction"] == "forward"
                and s["t"] < rejoin_end and (d is None or d["t"] >= rejoin_end)]
    row["precondition"] = bool(with_pre)
    forced = next(((s, d) for s, d in loads if s is not None and s.get("forced")), None)
    force_records = [r for r in scroll if r["kind"] == "force"]
    row["force_t"] = sc.get("force_t")
    row["force"] = ("none" if not force_records else f"skipped: {force_records[0]['skipped']}"
                    if "skipped" in force_records[0] else "ok")
    row["forced_load"] = forced is not None
    row["forced_precondition"] = forced is not None and any(forced[0] is s for s, _ in with_pre)
    row["replay_queued"] = False
    if forced is not None:
        end = forced[1]["t"] if forced[1] is not None else fw["end"]
        queued = [r for r in scroll if r["kind"] == "queue" and forced[0]["t"] < r["t"] < end]
        row["replay_queued"] = bool(queued) and queued[-1]["direction"] == "forward"

    evts = events(result)
    after2 = after_request(evts, 2)
    disconnect = next((t for t, text in after2 if text.startswith("client disconnected")), None)
    row["disconnect"] = None if disconnect is None else round(disconnect - esc_t, 2)

    def load_times(start: dict, done: dict | None) -> dict:
        times = {"enter": round(start["t"] - esc_t, 2),
                 "done": "open at idle_b" if done is None else round(done["t"] - esc_t, 2)}
        if done is not None and disconnect is not None:
            times["done_within_1s_of_disconnect"] = 0 <= done["t"] - disconnect <= 1
        return times

    row["precondition_loads"] = [load_times(s, d) for s, d in with_pre]
    row["forced_load_times"] = load_times(*forced) if forced is not None else None

    first = (lambda key: result["abort"][key][0]) if esc_run else (lambda key: result["no_esc_sample"][key])
    row["valid_38s"] = first("agent_running") is True and first("scroll_state") == "pinned"
    if esc_run:
        ends = [t for t, text in after2 if text.startswith(("segments complete", "limit reached"))]
        row["esc_ended_request2"] = disconnect is not None and (not ends or disconnect < ends[0])
    row["second_turn"] = bool(result["assertions"].get("second_turn_started"))
    turn_end = next((t for t, text in after_request(evts, 3)
                     if text.startswith("segments complete") and t < fw["end"]), None)
    row["second_turn_ended"] = turn_end is not None
    # EAF-1-AC1 (specs/2026-10-17-esc-abort-live-follow-spec.md) owns `second_turn_end` and
    # `ac1_flip`: the AC1 window runs from `esc_t` to the first "Second turn ended" line, and its
    # flips are the `follow_window.flips` records at or before that end, compared without rounding.
    row["second_turn_end"] = None if turn_end is None else round(turn_end - esc_t, 2)
    row["ac1_flip"] = turn_end is not None and any(flip["t"] <= turn_end for flip in fw["flips"])
    row["flush_turn_completed"] = result["assertions"].get("flush_turn_completed")
    row["flips"] = []
    for flip in fw["flips"]:
        restore = next((r for r in scroll if r["kind"] == "state" and r["t"] > flip["t"]
                        and r.get("old") == "anchored" and r.get("new") == "pinned"), None)
        row["flips"].append({"t": round(flip["t"] - esc_t, 2),
                             "restoring_writer": short_stack(restore["stack"]) if restore else "none before idle_b"})
    row["counted"] = (row["force"] == "ok" and row["forced_precondition"] and row["replay_queued"]
                      and row["valid_38s"] and row["second_turn"] and row["second_turn_ended"]
                      and not row["crash"] and (not esc_run or row["esc_ended_request2"]))
    return row


def main() -> int:
    root = Path(sys.argv[1])
    rows = []
    for path in sorted(root.glob("runs/*/pair*/*/result.json"), key=run_key):
        row = classify(path.parent, json.loads(path.read_text()))
        rows.append(row)
        if "error" in row:
            print(f"{row['run']}: error: {row['error']} crash={row['crash']}")
        else:
            print(json.dumps(row))
    failed = sorted(p for p in root.glob("runs/*/pair*/failed/*") if p.is_dir())
    for path in failed:
        print(f"failed attempt {'/'.join(path.parts[-4:])}: crash={crashed(path)}")
    ok = [r for r in rows if "error" not in r]
    second = sum(1 for r in ok if r["second_turn"] and r["second_turn_ended"])
    counted = [r for r in ok if r["counted"]][:COUNTED_LIMIT]
    summary = {
        "runs": len(rows), "errors": len(rows) - len(ok),
        "crashes": sum(1 for r in rows if r["crash"]), "failed_attempt_crashes": sum(1 for p in failed if crashed(p)),
        "direct_dumps_total": sum(r["direct_dumps"] or 0 for r in rows),
        "runs_with_direct_dumps": sum(1 for r in rows if r["direct_dumps"]),
        "unpaired_done": sum(r.get("unpaired_done", 0) for r in ok),
        "natural_precondition": sum(1 for r in ok if r["precondition"]),
        "second_turn_started_and_ended": f"{second}/{len(ok)}",
        "second_turn_rate": round(second / len(ok), 3) if ok else None,  # EAFB-3-AC2 requires >= 0.9
        "counted": len([r for r in ok if r["counted"]]),
        "counted_used": len(counted),
        "counted_used_that_flip": sum(1 for r in counted if r["flips"]),
        "counted_used_ac1_flip": sum(1 for r in counted if r["ac1_flip"]),  # EAF-1-AC1 requires 0
    }
    print("SUMMARY", json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
