"""Relate saved paint boundaries without running or changing the application."""

from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path


DIRECTORY = Path(__file__).resolve().parent


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def intersects(row, low, high):
    return row["start_ms"] < high and row["end_ms"] > low


def interval_partition(handles, layouts, collections, low, high):
    """Count nested work once so its durations cannot exceed the paint gap."""
    groups = {"gc2_ms": collections, "layout_without_gc2_ms": layouts,
              "callback_without_layout_or_gc2_ms": handles}
    points = {low, high}
    for rows in groups.values():
        for row in rows:
            if intersects(row, low, high):
                points.update((max(low, row["start_ms"]), min(high, row["end_ms"])))
    totals = dict.fromkeys((*groups, "outside_callbacks_ms"), 0.0)
    ordered = sorted(points)
    for start, end in zip(ordered, ordered[1:]):
        key = next((name for name, rows in groups.items()
                    if any(row["start_ms"] <= start and row["end_ms"] >= end
                           for row in rows)), "outside_callbacks_ms")
        totals[key] += end - start
    assert math.isclose(sum(totals.values()), high - low, abs_tol=1e-8)
    return totals


def analyze(stage, archived, recorded):
    path = DIRECTORY / f"scalar-{stage}/probe.json"
    assert digest(path) == archived["raw_sha256"][str(path.relative_to(DIRECTORY))]
    raw = json.loads(path.read_bytes())
    probe = archived["probe"]
    for key in ("paints", "spans", "retention", "probe_sha256", "benchmark_sha256",
                "window_sha256", "movements"):
        assert raw[key] == probe[key], key
    assert archived["command"]["source_hashes_before"] == archived["command"]["source_hashes_after"]
    assert all(buffer["dropped"] == buffer["label_overflow"] == 0
               for buffer in raw["retention"].values())
    paint = max((row for row in raw["paints"] if row["gap_ms"] is not None),
                key=lambda row: row["gap_ms"])
    assert paint["gap_ms"] == recorded["largest"][0]["gap_ms"]
    low, high = paint["at_ms"] - paint["gap_ms"], paint["at_ms"]
    previous = max((row for row in raw["paints"]
                    if row["cycle"] == paint["cycle"] and row["at_ms"] < high),
                   key=lambda row: row["at_ms"])
    assert math.isclose(previous["at_ms"], low, abs_tol=1e-8)
    events = sorted(raw["pipeline"], key=lambda row: row["start_ms"])
    selected = [row for row in events if intersects(row, low, high)]
    retained = sorted((row for row in probe["pipeline"] if intersects(row, low, high)),
                      key=lambda row: row["start_ms"])
    assert selected == retained
    handles = [row for row in selected if row["kind"] == "handle"]
    for first, second in zip(handles, handles[1:]):
        assert first["end_ms"] <= second["start_ms"]
    spans = [row for row in raw["spans"] if intersects(row, low, high)]
    layouts = [row for row in spans if row["kind"].endswith(":layout")]
    collections = [row for row in spans if row["kind"].endswith(":gc-2")]
    partition = interval_partition(handles, layouts, collections, low, high)
    expected = recorded["largest"][0]
    assert math.isclose(partition["outside_callbacks_ms"], expected["outside_handles_ms"], abs_tol=1e-8)
    assert math.isclose(partition["gc2_ms"], expected["gc2_union_ms"], abs_tol=1e-8)
    no_collections = interval_partition(handles, layouts, [], low, high)
    assert math.isclose(no_collections["layout_without_gc2_ms"], expected["layout_union_ms"], abs_tol=1e-8)

    batches, opened = [], None
    for row in events:
        if row["kind"] == "_begin_batch" and row["before"]["batch"] == 0:
            assert opened is None
            opened = row
        elif row["kind"] == "_end_batch" and row["after"]["batch"] == 0:
            assert opened is not None
            batches.append(dict(start_ms=opened["start_ms"], end_ms=row["end_ms"],
                                begin_handle=opened["handle"], end_handle=row["handle"]))
            opened = None
    assert opened is None
    updates = [row for row in events if row["kind"] == "_on_timer_update"]
    previous_update = max((row for row in updates if row["start_ms"] <= low),
                          key=lambda row: row["start_ms"])
    next_update = min((row for row in updates if row["start_ms"] > low),
                      key=lambda row: row["start_ms"])
    previous_tick, = [row for row in events if row["kind"] == "timer"
                     and row["handle"] == previous_update["handle"]
                     and row["start_ms"] <= previous_update["start_ms"]
                     and row["end_ms"] >= previous_update["end_ms"]]
    # This extrapolates the prior tick, not an observed pending deadline.
    nominal = previous_tick["deadline_ms"] + previous_tick["interval_ms"]
    longest = max(handles, key=lambda row: min(high, row["end_ms"]) - max(low, row["start_ms"]))
    result = dict(stage=stage, cycle=paint["cycle"], movement=paint["movement"],
                  low_ms=low, high_ms=high, gap_ms=paint["gap_ms"],
                  partition=partition, callback_count=len(handles),
                  longest_overlapping_callback=longest,
                  before_longest_ms=max(0, longest["start_ms"] - low),
                  longest_clipped_ms=min(high, longest["end_ms"]) - max(low, longest["start_ms"]),
                  after_longest_ms=max(0, high - longest["end_ms"]),
                  layouts=layouts, batches=[row for row in batches if intersects(row, low, high)],
                  previous_update=previous_update, previous_containing_tick=previous_tick,
                  next_update=next_update, nominal_next_deadline_ms=nominal,
                  nominal_deadline_observed=False,
                  nominal_deadline_inside_longest=longest["start_ms"] <= nominal <= longest["end_ms"],
                  update_starts_inside_gap=[row for row in selected if row["kind"] == "_on_timer_update"
                                           and row["start_ms"] > low],
                  endpoint_callback=next(row for row in handles if row["handle"] == paint["handle"]),
                  timer_transitions=[row for row in selected if row["kind"] in ("timer-pause", "timer-resume")],
                  timer_wakes=[row for row in handles if row["scheduled_ms"] is not None],
                  raw_sha256=digest(path), selected_events_match_raw=True,
                  source_hashes_unchanged=True)
    assert math.isclose(result["before_longest_ms"] + result["longest_clipped_ms"]
                        + result["after_longest_ms"], paint["gap_ms"], abs_tol=1e-8)
    return result


def main():
    record_path = DIRECTORY / "scalar.json"
    archive_path = DIRECTORY / "scalar-traces.json.gz"
    record = json.loads(record_path.read_text())
    assert digest(archive_path) == record["archive_sha256"]
    archive = json.loads(gzip.decompress(archive_path.read_bytes()))
    results = [analyze(run["stage"], archive[run["stage"]], run) for run in record["runs"]]
    candidate, baseline = results
    assert not candidate["update_starts_inside_gap"]
    assert candidate["nominal_deadline_inside_longest"]
    shared_layouts = [row for row in candidate["layouts"]
                      if row["handle"] == candidate["longest_overlapping_callback"]["handle"]]
    assert len(shared_layouts) == 2
    assert candidate["partition"]["gc2_ms"] == 0
    assert baseline["update_starts_inside_gap"]
    assert baseline["partition"]["gc2_ms"] > 0
    output = dict(diagnostic_only=True, runtime_repair_supported=False,
                  recorded_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                  source_revision="06b6e7e4382", acceptance_owner="renewal.json",
                  archive_sha256=digest(archive_path), record_sha256=digest(record_path),
                  analyzer_sha256=digest(Path(__file__)), runs=results,
                  limits=["Timer identity and queued timer state are absent.",
                          "The nominal deadline is arithmetic, not an observed wake.",
                          "Coroutine leaves do not identify the layout call sites or paint caller.",
                          "Instrumented gaps cannot explain the historical acceptance excess."])
    (DIRECTORY / "boundary.json").write_text(json.dumps(output, indent=2) + "\n")
    for run in results:
        print(run["stage"], json.dumps({key: run[key] for key in
              ("gap_ms", "partition", "callback_count", "nominal_deadline_inside_longest")}))
    print("Archive, raw-window equality, nesting, and interval accounting pass.")


if __name__ == "__main__":
    main()
