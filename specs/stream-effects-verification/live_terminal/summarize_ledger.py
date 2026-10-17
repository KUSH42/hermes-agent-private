"""Summarize an STE-T8 ledger.jsonl as Markdown for live-terminal.md.

Usage: summarize_ledger.py LEDGER [EXPECTED_PAIRS]
Every recorded pair is counted; failed pairs are never dropped or averaged away. For each
absolute target, the summary also states how many paired controls miss the same target.
"""
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_terminal_matrix import FRAME_PERIOD  # noqa: E402  (one owner for the frame period)

ABSOLUTE = {
    "input_p95_le_100ms": lambda r: (r["latency_ms"]["p95"] or 1e9) <= 100,
    "frame_p95_le_period": lambda r: (r["frame_ms"]["p95"] or 1e9) <= FRAME_PERIOD * 1000,
    "frame_p99_le_two_periods": lambda r: (r["frame_ms"]["p99"] or 1e9) <= FRAME_PERIOD * 2000,
}


def median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def fmt(value, digits=0):
    return "n/a" if value is None else f"{value:.{digits}f}"


def main() -> int:
    records = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
    expected = int(sys.argv[2]) if len(sys.argv) > 2 else None
    print(f"Pairs recorded: {len(records)}" + (f" of {expected}" if expected else "")
          + f"; pairs passing every criterion: {sum(r['pass'] for r in records)}.\n")

    criteria = Counter()
    passes = Counter()
    control_misses = Counter()
    for record in records:
        for key, value in record["verdict"].items():
            criteria[key] += 1
            passes[key] += bool(value)
        for key, check in ABSOLUTE.items():
            control_misses[key] += not check(record["control"])
    print("| Criterion | Pairs passing | Paired controls missing the same absolute target |")
    print("|---|---|---|")
    for key in criteria:
        miss = str(control_misses[key]) if key in ABSOLUTE else "—"
        print(f"| `{key}` | {passes[key]} / {criteria[key]} | {miss} |")

    print("\n| Cell | Pairs pass | Failed criteria (pairs) | Input P95 ms effect / control | "
          "Frame P95 ms | Frame P99 ms | CPU ratio | Bytes ratio | Slow-frame causes (effect) |")
    print("|---|---|---|---|---|---|---|---|---|")
    cells = defaultdict(list)
    for record in records:
        cells[record["cell"]].append(record)
    for cell, group in cells.items():
        failed = Counter(k for r in group for k, v in r["verdict"].items() if not v)
        causes = Counter()
        for r in group:
            causes.update(r["effect"].get("slow_frame_causes") or {})

        def pair_median(side, *path):
            def get(r):
                value = r[side]
                for key in path:
                    value = value.get(key) if isinstance(value, dict) else None
                return value
            return median([get(r) for r in group])

        cpu = median([r["effect"]["cpu_s"] / r["control"]["cpu_s"] for r in group if r["control"].get("cpu_s")])
        size = median([r["effect"]["terminal_bytes"] / r["control"]["terminal_bytes"]
                       for r in group if r["control"].get("terminal_bytes")])
        print(f"| {cell} | {sum(r['pass'] for r in group)} / {len(group)} | "
              f"{', '.join(f'{k} ({n})' for k, n in failed.items()) or 'none'} | "
              f"{fmt(pair_median('effect', 'latency_ms', 'p95'))} / {fmt(pair_median('control', 'latency_ms', 'p95'))} | "
              f"{fmt(pair_median('effect', 'frame_ms', 'p95'), 1)} / {fmt(pair_median('control', 'frame_ms', 'p95'), 1)} | "
              f"{fmt(pair_median('effect', 'frame_ms', 'p99'), 1)} / {fmt(pair_median('control', 'frame_ms', 'p99'), 1)} | "
              f"{fmt(cpu, 2)} | {fmt(size, 2)} | "
              f"{', '.join(f'{k} {n}' for k, n in causes.most_common() if n) or 'none'} |")

    based = [r for r in records if "verdict_base" in r]
    if based:
        print("\n| `none` cell, HEAD control vs pre-change base | Pairs pass | Failed criteria | "
              "Short-label callback P95 ms HEAD / base | CPU s HEAD / base |")
        print("|---|---|---|---|---|")
        for cell in dict.fromkeys(r["cell"] for r in based):
            group = [r for r in based if r["cell"] == cell]
            failed = Counter(k for r in group for k, v in r["verdict_base"].items() if not v)
            print(f"| {cell} | {sum(all(r['verdict_base'].values()) for r in group)} / {len(group)} | "
                  f"{', '.join(f'{k} ({n})' for k, n in failed.items()) or 'none'} | "
                  f"{fmt(median([r['control'].get('short_label_callback_ms_p95') for r in group]), 3)} / "
                  f"{fmt(median([r['base'].get('short_label_callback_ms_p95') for r in group]), 3)} | "
                  f"{fmt(median([r['control']['cpu_s'] for r in group]), 1)} / "
                  f"{fmt(median([r['base']['cpu_s'] for r in group]), 1)} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
