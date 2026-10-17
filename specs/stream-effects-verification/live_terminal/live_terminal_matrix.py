"""STE-T8 / SEA-3 live-terminal harness: real `hermes` in tmux against a fake corpus server.

Examples (run from the repository root):
  venv/bin/python specs/stream-effects-verification/live_terminal/live_terminal_matrix.py \
      --out OUT --size 80x24 --skin hermes --motion normal --effect generator --pairs 1 --seconds 60
  ... --all   # the full 104-cell matrix, three paired runs per cell

Monotonic clocks time every interval; wall-clock stamps are UTC RFC 3339 with `Z`.
The harness never contacts a model provider and never touches ~/.hermes.
"""
from __future__ import annotations

import argparse
import gzip
import itertools
import json
import os
import platform
import re
import shutil
import shlex
import signal
import socket
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SETUP_HOME = Path.home() / ".hermes/tui-e2e-harness/setup_home.sh"
FRAME_PERIOD = 1 / 30  # FRAME_POLICY.hz owner: hermes_cli/tui/animation.py
SIZES = ["80x24", "160x48"]
SKINS = ["hermes", "mono"]
MOTIONS = ["normal", "reduced"]
# Effect-owned subscribers: CharacterPacer (character_pacer.py), the archive presentation controller
# (transcript/presentation.py), and the renderer blink timer (widgets/renderers.py). Raw names stay in the record.
EFFECT_OWNED = re.compile(r"CharacterPacer|Presentation|StreamEffect|_toggle_blink|LiveLine|StreamRenderer")
PROBE_CHARS = "ŒŁØÞßÆÐŊĦĲ"  # never streamed by the corpus server


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def effect_names() -> list[str]:
    code = "import sys;sys.path.insert(0,%r);from hermes_cli.stream_effects import VALID_EFFECTS as V;print(*V)" % str(REPO)
    return subprocess.run([str(REPO / "venv/bin/python"), "-c", code], capture_output=True, text=True, check=True).stdout.split()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def tmux(*args: str) -> str:
    return subprocess.run(["tmux", *args], check=True, capture_output=True, text=True).stdout


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def cpu_seconds(pid: int) -> float:
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def environment() -> dict:
    def run(*cmd):
        return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO).stdout.strip()

    py = str(REPO / "venv/bin/python")
    versions = run(py, "-c", "import textual,rich,sys;print(sys.version.split()[0],textual.__version__,rich.__version__ if hasattr(rich,'__version__') else '?')").split()
    cpu = next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name")), "?")
    return {
        "recorded": stamp(), "os": platform.platform(), "term": "tmux-256color (inside tmux)",
        "emulator": "none: tmux pane only; the outer terminal is not rendered",
        "tmux": run("tmux", "-V"), "cpu": cpu, "cpu_count": os.cpu_count(),
        "python": versions[0] if versions else "?", "textual": versions[1] if len(versions) > 1 else "?",
        "rich": versions[2] if len(versions) > 2 else "?",
        "revision": run("git", "rev-parse", "--short=11", "HEAD"),
        "worktree_changes": run("git", "status", "--short").splitlines(),
    }


def make_home(home: Path, port: int, skin: str, effect: str) -> None:
    """Scratch HERMES_HOME. The skin's `stream_effect:` line wins over config, so the effect is set
    in a scratch copy of the bundled skin (user skin dirs need HERMES_DESIGN_MD_SKINS=1)."""
    subprocess.run(["bash", str(SETUP_HOME), str(home), str(port)], check=True)
    cfg = home / "config.yaml"
    text = "\n".join(l for l in cfg.read_text().splitlines() if not l.strip().startswith("skin:")) + "\n"
    cfg.write_text(text.replace("display:\n", f"display:\n  skin: {skin}\n", 1))
    target = home / "skins" / skin
    shutil.copytree(REPO / "hermes_cli/skins" / skin, target)
    design = target / "DESIGN.md"
    body, count = re.subn(r"(?m)^stream_effect:.*$", f"stream_effect: {effect}", design.read_text(), count=1)
    if count != 1:
        raise RuntimeError(f"{design} has no stream_effect line to replace")
    design.write_text(body)


def run_one(out: Path, size: str, skin: str, motion: str, effect: str, seconds: float, label: str) -> dict:
    """One 60 s run. Returns the metrics dict; raw samples go beside it."""
    out.mkdir(parents=True, exist_ok=True)
    width, height = map(int, size.split("x"))
    port = free_port()
    home = out / "home"
    make_home(home, port, skin, effect)
    scale = seconds / 60  # script offsets below are written for a 60 s window
    server = subprocess.Popen([sys.executable, str(HERE / "live_terminal_server.py"), str(port),
                               f"{seconds * 2},{14 * scale}", str(out / "server.log")], stderr=subprocess.DEVNULL)
    session = f"ste-t8-{os.getpid()}-{label}"
    bytes_path = out / "pane.bytes"
    bytes_path.write_bytes(b"")
    env = ["env", "TERM=tmux-256color", "COLORTERM=truecolor", f"HERMES_HOME={home}",
           f"PYTHONPATH={HERE / 'probe'}", f"STE_PROBE_OUT={out}", "HERMES_DESIGN_MD_SKINS=1"]
    if motion == "reduced":
        env.append("HERMES_REDUCED_MOTION=1")
    result: dict = {"label": label, "size": size, "skin": skin, "motion": motion, "effect": effect,
                    "started": stamp(), "assertions": {}, "notes": []}
    try:
        tmux("new-session", "-d", "-s", session, "-x", str(width), "-y", str(height), "-c", str(out),
             shlex.join([*env, str(REPO / "venv/bin/hermes")]))
        tmux("pipe-pane", "-t", session, f"cat >> {shlex.quote(str(bytes_path))}")
        pid = int(tmux("display-message", "-p", "-t", session, "#{pane_pid}").strip())
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if "Type a message" in tmux("capture-pane", "-p", "-t", session):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("hermes did not reach the prompt within 40 s")
        time.sleep(2)

        latencies: list[float] = []  # displayed probes, ms
        probe_log: list[tuple[float, float | None]] = []  # (offset s from window start, ms or None if missed)
        probe_index = itertools.count()
        missed: list[float] = []  # offsets of probes never displayed; scored as 2000 ms

        def probe_latency() -> None:
            char = PROBE_CHARS[next(probe_index) % len(PROBE_CHARS)]
            offset = bytes_path.stat().st_size
            t0 = time.monotonic()
            tmux("send-keys", "-t", session, "-l", char)
            encoded = char.encode()
            while time.monotonic() - t0 < 2:
                with open(bytes_path, "rb") as handle:
                    handle.seek(offset)
                    if encoded in handle.read():
                        latencies.append((time.monotonic() - t0) * 1000)
                        probe_log.append((t0 - t_start, latencies[-1]))
                        break
                time.sleep(0.001)
            else:
                probe_log.append((t0 - t_start, None))
                missed.append(round(t0 - t_start, 1))
            tmux("send-keys", "-t", session, "BSpace")

        def wheel(direction: str, count: int) -> None:
            # Up: single ticks. Down: one burst, because a 3-line tick cannot catch a stream that
            # adds hundreds of lines per second; the burst lets the pane rejoin the live edge.
            sequence = f"\x1b[<{64 if direction == 'up' else 65};20;10M"
            if direction == "down":
                tmux("send-keys", "-t", session, "-l", sequence * count)
                time.sleep(1.0)
                return
            for _ in range(count):
                tmux("send-keys", "-t", session, "-l", sequence)
                time.sleep(0.05)

        def hide_show() -> None:
            tmux("send-keys", "-t", session, "F1")  # opens the command overlay
            time.sleep(0.8)
            for _ in range(4):  # Esc only while the overlay is visible: a bare Esc aborts the agent
                if "Commands" not in tmux("capture-pane", "-p", "-t", session):
                    return
                tmux("send-keys", "-t", session, "Escape")
                time.sleep(0.6)
            result["notes"].append("command overlay did not close after four Esc presses")

        def abort() -> None:
            os.kill(pid, signal.SIGUSR1)
            time.sleep(0.3)
            before = json.loads((out / "probe.json").read_text())
            tmux("send-keys", "-t", session, "Escape")
            time.sleep(1.5)
            os.kill(pid, signal.SIGUSR1)
            time.sleep(0.3)
            after = json.loads((out / "probe.json").read_text())
            result["abort"] = {k: [before.get(k), after.get(k)] for k in
                               ("agent_running", "interrupt_source", "browse_mode", "focused")}

        # Window opens at the first Enter. cpu0/bytes0 mark its start.
        tmux("send-keys", "-t", session, "-l", "stream the synthetic corpus")
        time.sleep(0.3)
        bytes0 = bytes_path.stat().st_size
        cpu0 = cpu_seconds(pid)
        t_start = time.monotonic()
        tmux("send-keys", "-t", session, "Enter")
        script = [  # (offset seconds, action)
            (8 * scale, lambda: (wheel("up", 6), time.sleep(0.5), wheel("down", 400))),
            (16 * scale, lambda: (tmux("resize-window", "-t", session, "-x", str(width + 10), "-y", str(height + 4)),
                          time.sleep(1.0),
                          tmux("resize-window", "-t", session, "-x", str(width), "-y", str(height)))),
            (24 * scale, hide_show),
            (38 * scale, abort),  # abort path (Esc interrupts a running agent)
            (40 * scale, lambda: (tmux("send-keys", "-t", session, "-l", "second turn"),  # flush path
                                  time.sleep(0.2), tmux("send-keys", "-t", session, "Enter"))),
        ]
        pending = list(script)
        next_probe = 4.0
        captures = [3.0 * scale, 12.0 * scale, 20.0 * scale, 30.0 * scale, 37.5 * scale, 39.0 * scale, 41.0 * scale, 44.0 * scale, 52.0 * scale, 58.0 * scale]  # pane text for audit; never used for metrics
        while (elapsed := time.monotonic() - t_start) < seconds:
            if pending and elapsed >= pending[0][0]:
                pending.pop(0)[1]()
                continue
            if captures and elapsed >= captures[0]:
                (out / f"pane-{int(round(captures.pop(0) / scale))}s.txt").write_text(tmux("capture-pane", "-p", "-t", session))
                continue
            if elapsed >= next_probe:
                probe_latency()
                next_probe += 1.0
                continue
            time.sleep(0.01)
        window = time.monotonic() - t_start
        cpu1 = cpu_seconds(pid)
        bytes1 = bytes_path.stat().st_size
        pane_text = tmux("capture-pane", "-p", "-t", session)
        os.kill(pid, signal.SIGUSR1)
        time.sleep(0.5)
        probe_mid = json.loads((out / "probe.json").read_text())

        # Idle observation: five seconds with no input after the window.
        time.sleep(2)
        os.kill(pid, signal.SIGUSR1)
        time.sleep(0.5)
        idle_a = json.loads((out / "probe.json").read_text())
        time.sleep(5)
        os.kill(pid, signal.SIGUSR1)
        time.sleep(0.5)
        idle_b = json.loads((out / "probe.json").read_text())

        def spans(probe, kind):  # monotonic intervals that start inside the window
            lo = t_start_probe
            return [d for (s, d) in probe["samples"][kind] if s >= lo]

        # `t_start` and the probe share time.monotonic() in different processes on one host,
        # so the CLOCK_MONOTONIC origin is common.
        t_start_probe = t_start
        frames = [(s, d) for (s, d) in probe_mid["samples"]["frame"] if t_start <= s <= t_start + window]
        gcs = [(s, d) for (s, d) in probe_mid["samples"]["gc"] if t_start <= s <= t_start + window]
        overlap = sum(1 for (fs, fd) in frames if any(gs < fs + fd and gs + gd > fs for (gs, gd) in gcs))
        frame_ms = [d * 1000 for (_, d) in frames]
        idle_cb = [x for x in idle_b["samples"]["callback"] if x[0] > idle_a["clock_now"]]
        effect_owned = [x[2] for x in idle_cb if EFFECT_OWNED.search(x[2])]
        result.update({
            "window_s": round(window, 3), "cpu_s": round(cpu1 - cpu0, 4), "terminal_bytes": bytes1 - bytes0,
            "latency_ms": {"n": len(latencies), "missed": len(missed), "missed_at_s": missed,
                           "p50": percentile(latencies + [2000.0] * len(missed), .5),
                           "p95": percentile(latencies + [2000.0] * len(missed), .95),
                           "max": max(latencies + [2000.0] * len(missed), default=None)},
            "frame_ms": {"n": len(frame_ms), "p50": percentile(frame_ms, .5), "p95": percentile(frame_ms, .95),
                         "p99": percentile(frame_ms, .99), "max": max(frame_ms, default=None)},
            "layout_ms_p95": percentile([d * 1000 for (s, d) in probe_mid["samples"]["layout"] if t_start <= s <= t_start + window], .95),
            "refresh_ms_p95": percentile([d * 1000 for (s, d) in probe_mid["samples"]["refresh"] if t_start <= s <= t_start + window], .95),
            "write_ms_p95": percentile([d * 1000 for (s, d) in probe_mid["samples"]["write"] if t_start <= s <= t_start + window], .95),
            "callback_ms_p95": percentile([d * 1000 for (s, d, _name) in probe_mid["samples"]["callback"] if t_start <= s <= t_start + window], .95),
            "gc_spans": len(gcs), "frames_overlapping_gc": overlap,
            "idle": {"subscribers": idle_b["subscribers"], "callbacks_in_5s": len(idle_cb),
                     "callback_names": sorted({x[2] for x in idle_cb}),
                     "effect_owned_subscribers": [n for n in idle_b["subscribers"] if EFFECT_OWNED.search(n)],
                     "effect_owned_callbacks": len(effect_owned)},
            "effect_cfg": probe_mid.get("effect_cfg"), "agent_running_at_window_end": probe_mid.get("agent_running"),
            "agent_running_at_idle_end": idle_b.get("agent_running"),
            "rss": probe_mid["status"], "rss_after_idle": idle_b["status"],
            "pane_tail": pane_text.splitlines()[-4:],
        })
        log_text = (out / "server.log").read_text() if (out / "server.log").exists() else ""
        result["assertions"] = {
            "abort_stopped_agent": result.get("abort", {}).get("agent_running", [None, None])[1] is False,
            "second_turn_started": "stream request 2" in log_text,
            "flush_turn_completed": "limit reached" in log_text and idle_b.get("agent_running") is False,
            "overlay_closed": not any("overlay did not close" in n for n in result["notes"]),
        }
        with gzip.open(out / "probe-samples.json.gz", "wt") as handle:
            json.dump({"mid": probe_mid, "idle_a": idle_a, "idle_b": idle_b, "latency_probes": probe_log}, handle)
    except Exception as exc:  # recorded, never swallowed: a failed run is a result
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["notes"].append("run failed; see error")
        raise
    finally:
        subprocess.run(["tmux", "kill-session", "-t", session], capture_output=True)
        server.terminate()
        (out / "result.json").write_text(json.dumps(result, indent=2, default=str))
        bytes_path.unlink(missing_ok=True)
    return result


def evaluate(effect: dict, control: dict) -> dict:
    """SEA-3-AC1 targets for one pair. Each value is True (pass) or False (fail), never missing."""
    def get(d, *path):
        for key in path:
            d = d.get(key) if isinstance(d, dict) else None
        return d

    def le(a, b):
        return a is not None and b is not None and a <= b

    return {
        "input_p95_le_100ms": le(get(effect, "latency_ms", "p95"), 100),
        "input_p95_within_20ms_of_control": le(get(effect, "latency_ms", "p95") or 1e9, (get(control, "latency_ms", "p95") or 0) + 20),
        "frame_p95_le_period": le(get(effect, "frame_ms", "p95"), FRAME_PERIOD * 1000),
        "frame_p99_le_two_periods": le(get(effect, "frame_ms", "p99"), FRAME_PERIOD * 2000),
        "idle_no_effect_subscription": get(effect, "idle", "effect_owned_subscribers") == [],
        "idle_no_effect_callbacks": get(effect, "idle", "effect_owned_callbacks") == 0,
        **{f"lifecycle_{k}": v for k, v in effect["assertions"].items()},
        "cpu_le_1_25x_control": le(effect.get("cpu_s"), 1.25 * (control.get("cpu_s") or 0)),
        "bytes_le_2x_control": le(effect.get("terminal_bytes"), 2 * (control.get("terminal_bytes") or 0)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--size", choices=SIZES)
    parser.add_argument("--skin", choices=SKINS)
    parser.add_argument("--motion", choices=MOTIONS)
    parser.add_argument("--effect")
    parser.add_argument("--pairs", type=int, default=3)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--all", action="store_true", help="every size x skin x motion x effect cell")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "environment.json").write_text(json.dumps(environment(), indent=2))
    effects = effect_names()
    if args.all:
        cells = [(s, k, m, e) for s in SIZES for k in SKINS for m in MOTIONS for e in effects]
    else:
        cells = [(args.size, args.skin, args.motion, args.effect)]
    ledger = args.out / "ledger.jsonl"
    done = set()
    if ledger.exists():
        done = {(r["cell"], r["pair"]) for r in map(json.loads, ledger.read_text().splitlines())}
    for cell in cells:
        for pair in range(1, args.pairs + 1):
            key = ("/".join(cell), pair)
            if key in done:
                continue
            base = args.out / "runs" / "_".join(cell) / f"pair{pair}"
            control = run_one(base / "control", *cell[:3], "none", args.seconds, f"c{pair}")
            effect = run_one(base / "effect", *cell, args.seconds, f"e{pair}")
            verdict = evaluate(effect, control)
            with ledger.open("a") as handle:
                handle.write(json.dumps({"cell": key[0], "pair": pair, "recorded": stamp(),
                                         "verdict": verdict, "pass": all(verdict.values()),
                                         "effect": effect, "control": control}, default=str) + "\n")
            print(key[0], pair, "PASS" if all(verdict.values()) else "FAIL",
                  [k for k, v in verdict.items() if not v], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
