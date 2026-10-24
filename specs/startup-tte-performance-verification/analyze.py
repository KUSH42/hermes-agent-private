"""Reduce retained samples without adding overlapping wall-time spans."""
import argparse
import gzip
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent


def stats(values):
    values = sorted(values)
    if not values:
        return {"count": 0, "total": 0, "median": None, "p95": None, "max": None}
    n = len(values)
    return {"count": n, "total": sum(values),
            "median": (values[(n-1)//2] + values[n//2])/2,
            "p95": values[math.ceil(.95*n)-1], "max": values[-1]}


def reduce_run(result):
    with gzip.open(HERE / "runs" / (result["run"] + ".json.gz"), "rt") as stream:
        raw = json.load(stream)
    samples = raw["samples"]
    summary = raw["summary"]
    stages = set(summary)
    callbacks = [s for s in samples if s["stage"] == "playback.callback"]
    frames = [s for s in samples if s["stage"] == "playback.success"]
    empty = [s for s in samples if s["stage"] == "boundary.exhausted" and s["value"] and not s["producer_done"]]
    pre = [s for s in samples if s["stage"] == "boundary._pre_start"]
    producers = [s for s in samples if s["stage"] == "producer.hero"]
    raw_frames = [s for s in samples if s["stage"].endswith(".raw")]
    generation = {}
    for thread in sorted({s["thread"] for s in raw_frames}):
        generation[thread] = {}
        for effect in ("vhstape", "highlight"):
            selected = [s for s in raw_frames if s["thread"] == thread and s["stage"] == f"generation.{effect}.raw"]
            if selected:
                generation[thread][effect] = {"raw_frames": len(selected), "first_at": selected[0]["start"], "last_at": selected[-1]["start"]}
    cache = [s for s in samples if s["stage"] == "cache.result"]
    for owner, sample in zip(("hero", "logo"), cache):
        sample["owner"] = owner
    required = {"preparation.entry", "preparation.prelaunch_worker", "preparation.artifacts",
                "preparation.wait.STARTUP_BANNER_READY", "preparation.wait.OUTPUT_PANEL_WIDTH_READY",
                "preparation.prelaunch_join", "preparation.wait.prefetch_ready",
                "playback.timer_install", "generation.vhstape.effect_setup",
                "generation.highlight.effect_setup", "generation.vhstape.iterator_init",
                "generation.highlight.iterator_init", "generation.intentional_sleep",
                "composition.strip_background", "composition.splice", "composition.rich_to_content",
                "composition.cached_strips._lines", "composition.cached_strips._strips",
                "composition.buffer_append.anim_frames", "composition.post_fade_frame",
                "playback.callback", "playback.set_frame", "playback.callback_interval", "playback.frame_interval", "cache.lookup"}
    missing = sorted(required - stages) if result["instrumented"] else []
    timing = {
        "callbacks": len(callbacks), "successful_submissions": len(frames), "empty_callbacks_while_producing": len(empty),
        "first_to_last_submission_s": frames[-1]["start"] - frames[0]["start"] if frames else None,
        "pre_start_at": pre[0]["value"] if pre else None,
        "producer_start_at": producers[0]["start"] if producers else None,
        "budget_consumed_before_producer_s": producers[0]["start"] - pre[0]["value"] if pre and producers else None,
        "cache": cache,
        "cache_writes": [s for s in samples if s["stage"] == "cache.write.complete"],
        "prelaunch_adoption": [s for s in samples if s["stage"] in {"boundary._prelaunch_gen", "boundary._logo_prelaunch_gen"}],
        "generation": generation,
        "raw_frame_count": len(raw_frames),
        "composed_frame_count": summary.get("composition.buffer_append.anim_frames", {}).get("count", 0),
        "post_fade_count": summary.get("composition.post_fade_frame", {}).get("count", 0),
        "missing_stages": missing,
        "stages": summary,
        "thread_stage_totals": {thread: {stage: sum(s["duration"] for s in samples if s["thread"] == thread and s["stage"] == stage and "duration" in s)
                                          for stage in sorted(stages)}
                                for thread in sorted({s["thread"] for s in samples})},
    }
    # Attribute the main producer's iterator wall time after subtracting nested
    # sleep calls. This still includes scheduler/GIL waits; it is not CPU time.
    for effect, thread in (("vhstape", "hermes-tte-producer"), ("highlight", "hermes-logo-tte")):
        generation.setdefault(thread, {})["non_sleep_iterator_s"] = sum(
            s["exclusive"] for s in samples if s["thread"] == thread
            and s["stage"] in {f"generation.{effect}.first", f"generation.{effect}.advance"})
        generation[thread]["intentional_sleep_s"] = sum(s["duration"] for s in samples if s["thread"] == thread and s["stage"] == "generation.intentional_sleep")
    return {**result, "metadata": raw["metadata"], "timing": timing}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    results = json.loads((HERE / "results.json").read_text())
    reduced = [reduce_run(r) for r in results]
    pairs = []
    for version in ("0.14.0", "0.14.2"):
        for sequence in range(1, 4):
            group = {r["run"].split("-")[-1]: r for r in reduced if r["run"].startswith(f"{version}-{sequence}-")}
            if len(group) != 3:
                continue
            control, first, second = (group[k] for k in ("control", "first", "second"))
            pairs.append({"version": version, "sequence": sequence,
                          "instrumented_minus_control_elapsed_s": float(first["completion"][1]) - float(control["completion"][1]),
                          "first_stop": first["completion"][3], "control_stop": control["completion"][3],
                          "completion_outcome_changed": first["completion"][3] != control["completion"][3],
                          "second_hero_cache_hit": second["hero_cache_hit_log"]})
    report = {"runs": reduced, "pairs": pairs, "run_count": len(reduced),
              "missing_stages": {r["run"]: r["timing"]["missing_stages"] for r in reduced if r["timing"]["missing_stages"]}}
    (HERE / "analysis.json").write_text(json.dumps(report, indent=2) + "\n")
    if args.require_complete:
        assert len(reduced) == 18, "Expected three sequences per version, including controls"
        assert len(pairs) == 6, "Missing paired sequences"
        assert not report["missing_stages"], report["missing_stages"]
        for run in reduced:
            assert run["metadata"]["tte"] == run["run"].split("-")[0]
            assert run["completion"][3] != "error", run["run"]
            if run["instrumented"]:
                assert len(run["timing"]["cache"]) == 2, run["run"]
                assert run["timing"]["post_fade_count"] == 25, run["run"]
                assert run["timing"]["successful_submissions"] == int(run["completion"][0]), run["run"]
                assert abs(run["timing"]["first_to_last_submission_s"] - float(run["completion"][1])) < .011, run["run"]
    print(json.dumps({"runs": len(reduced), "pairs": pairs, "missing_stages": report["missing_stages"]}, indent=2))
