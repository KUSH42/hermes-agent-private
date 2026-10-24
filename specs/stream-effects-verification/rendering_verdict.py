"""Apply the SER-1-AC2 timing targets to one rendering_probe.py result file."""
import json
import sys

FINITE = {"glow_settle", "decrypt", "glitch_morph", "cascade", "nier", "zalgo", "cosmic", "generator"}


def verdicts(data):
    for cell in data["cells"]:
        label = f'{cell["effect"]} {cell["size"]} {cell["shape"]}{" styled" if cell["styled"] else ""}'
        before, after = cell.get("before"), cell.get("after")
        if cell["size"] == 8192 and cell["shape"] == "chars" and not cell["styled"] and cell["effect"] in FINITE:
            if not before:
                yield label, "settled", "FAIL: missing baseline"
                continue
            b, a = before["settled_render"], after["settled_render"]
            ok = a["median_ms"] <= 0.25 * b["median_ms"] and a["p95_ms"] <= 0.5 * b["p95_ms"]
            yield label, "settled", ("pass" if ok else "FAIL") + \
                f' median {a["median_ms"]:.4f}/{b["median_ms"]:.4f} p95 {a["p95_ms"]:.4f}/{b["p95_ms"]:.4f} ms'
        if cell["size"] == 80 and not cell["styled"]:
            if not before:
                yield label, "fresh", "FAIL: missing baseline"
                continue
            b, a = before["fresh_render"]["p95_ms"], after["fresh_render"]["p95_ms"]
            yield label, "fresh", ("pass" if a <= b + 0.5 else "FAIL") + f" p95 {a:.4f} <= {b:.4f} + 0.5 ms"


if __name__ == "__main__":
    rows = list(verdicts(json.load(open(sys.argv[1]))))
    for row in rows:
        print(" | ".join(row))
    failed = [row for row in rows if not row[2].startswith("pass")]
    print(f"{len(rows) - len(failed)} pass, {len(failed)} fail")
