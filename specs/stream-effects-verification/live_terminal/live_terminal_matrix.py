"""STE-T8 / SEA-3 live-terminal harness: real `hermes` in tmux against a fake corpus server.

Examples (run from the repository root):
  venv/bin/python specs/stream-effects-verification/live_terminal/live_terminal_matrix.py \
      --out OUT --size 80x24 --skin hermes --motion normal --effect generator --pairs 1 --seconds 60
  ... --all   # the full 104-cell matrix, three paired runs per cell
  ... --base bd3df504454   # also run each `none` cell's control on the pre-change revision

Monotonic clocks time every interval; wall-clock stamps are UTC RFC 3339 with `Z`.
The harness never contacts a model provider and never writes to ~/.hermes outside --out.
"""
from __future__ import annotations

import argparse
import base64
import bisect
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
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SETUP_HOME = Path.home() / ".hermes/tui-e2e-harness/setup_home.sh"
# Seeded into each scratch home: without it, startup downloads tirith (tools/tirith_security.py), and a slow
# network delayed the first prompt by up to 77 s in run 2. Only terminal commands run tirith, not execute_code.
TIRITH_SEED = Path.home() / ".hermes/bin/tirith"
RESUME_SIGNAL = signal.SIGRTMIN + 1  # passed to the probe as STE_RESUME_SIGNAL
FORCE_SIGNAL = signal.SIGRTMIN + 2  # passed to the probe as STE_FORCE_SIGNAL (EAFB-3 forced `forward` load)
FRAME_PERIOD = 1 / 30  # FRAME_POLICY.hz owner: hermes_cli/tui/animation.py
SIZES = ["80x24", "160x48"]
SKINS = ["hermes", "mono"]
MOTIONS = ["normal", "reduced"]
# Effect-owned subscribers: CharacterPacer (character_pacer.py), the archive presentation controller
# (transcript/presentation.py), and the renderer blink timer (widgets/renderers.py). Raw names stay in the record.
EFFECT_OWNED = re.compile(r"CharacterPacer|Presentation|StreamEffect|_toggle_blink|LiveLine|StreamRenderer")
# Short-label owners for the pre-change comparison: the nameplate and the thinking label.
SHORT_LABEL = re.compile(r"Nameplate|Thinking")
PROBE_CHARS = "ŒŁØÞßÆÐŊĦĲ"  # never streamed by the corpus server
SCROLLBAR_GLYPHS = " ▁▂▃▄▅▆▇█▔▀"  # the corpus never ends a row with these
TOOL_LINES = 150  # live_terminal_server.py TOOL_CODE prints this many lines
CSI_OR_OSC = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][0-9A-Za-z]|\x1b[=>78]")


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
    done = subprocess.run(["tmux", *args], capture_output=True, text=True)
    if done.returncode:  # stderr names the cause, for example a session that ended when hermes crashed
        raise RuntimeError(f"tmux {' '.join(args)} failed ({done.returncode}): {done.stderr.strip()}")
    return done.stdout


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def cpu_seconds(pid: int | None) -> float | None:
    if pid is None:
        return None
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def environment(emulator: str, base: str | None) -> dict:
    def run(*cmd):
        return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO).stdout.strip()

    py = str(REPO / "venv/bin/python")
    versions = run(py, "-c", "import textual,rich,sys;print(sys.version.split()[0],textual.__version__,rich.__version__ if hasattr(rich,'__version__') else '?')").split()
    cpu = next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name")), "?")
    return {
        "recorded": stamp(), "os": platform.platform(), "term": "tmux-256color (inside tmux)",
        "emulator": emulator, "tmux": run("tmux", "-V"), "cpu": cpu, "cpu_count": os.cpu_count(),
        "python": versions[0] if versions else "?", "textual": versions[1] if len(versions) > 1 else "?",
        "rich": versions[2] if len(versions) > 2 else "?",
        "revision": run("git", "rev-parse", "--short=11", "HEAD"),
        "worktree_changes": run("git", "status", "--short").splitlines(),
        "base_revision": base,
    }


def base_tree(out: Path, revision: str) -> Path:
    """Pre-change source tree, extracted once with `git archive` (no branch or worktree)."""
    tree = out / f"base-{revision}"
    if not (tree / "hermes_cli").is_dir():
        tree.mkdir(parents=True, exist_ok=True)
        archive = subprocess.run(["git", "archive", revision], cwd=REPO, check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(tree)], input=archive, check=True)
    return tree


class Emulator:
    """xterm on a private Xvfb display. Each run attaches one xterm client to its tmux session."""

    def __init__(self, kind: str):
        self.kind, self.xvfb, self.display = kind, None, None
        if kind == "none":
            return
        for number in range(91, 120):
            if not Path(f"/tmp/.X11-unix/X{number}").exists() and not Path(f"/tmp/.X{number}-lock").exists():
                break
        self.display = f":{number}"
        self.xvfb = subprocess.Popen(["Xvfb", self.display, "-screen", "0", "3840x2160x24", "-nolisten", "tcp"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.0)
        if self.xvfb.poll() is not None:
            raise RuntimeError(f"Xvfb {self.display} exited with {self.xvfb.returncode}")

    def attach(self, session: str, width: int, height: int) -> subprocess.Popen | None:
        if self.kind == "none":
            return None
        tmux("set-option", "-t", session, "status", "off")
        client = subprocess.Popen(["xterm", "-display", self.display, "-geometry", f"{width}x{height}",
                                   "-fa", "DejaVu Sans Mono", "-fs", "9", "-e", "tmux", "attach", "-t", session],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if tmux("list-clients", "-t", session).strip():
                return client
            time.sleep(0.1)
        raise RuntimeError("xterm did not attach to the tmux session within 10 s")

    def close(self) -> None:
        if self.xvfb is not None:
            self.xvfb.terminate()


def make_home(home: Path, port: int, skin: str, effect: str, tree: Path) -> None:
    """Scratch HERMES_HOME. The skin's `stream_effect:` line wins over config, so the effect is set
    in a scratch copy of the tested tree's bundled skin (user skin dirs need HERMES_DESIGN_MD_SKINS=1).
    The code_execution toolset gives the server's synthetic execute_code call a tool to run."""
    subprocess.run(["bash", str(SETUP_HOME), str(home), str(port)], check=True)
    (home / "bin").mkdir()
    shutil.copy2(TIRITH_SEED, home / "bin" / "tirith")
    cfg = home / "config.yaml"
    text = "\n".join(l for l in cfg.read_text().splitlines() if not l.strip().startswith("skin:")) + "\n"
    text = text.replace("toolsets: []\n", "toolsets:\n- code_execution\n", 1)
    if "- code_execution" not in text:
        raise RuntimeError(f"{cfg} has no `toolsets: []` line to replace")
    cfg.write_text(text.replace("display:\n", f"display:\n  skin: {skin}\n", 1))
    target = home / "skins" / skin
    shutil.copytree(tree / "hermes_cli/skins" / skin, target)
    design = target / "DESIGN.md"
    body, count = re.subn(r"(?m)^stream_effect:.*$", f"stream_effect: {effect}", design.read_text(), count=1)
    if count != 1:
        raise RuntimeError(f"{design} has no stream_effect line to replace")
    design.write_text(body)


def visible_text(data: bytes) -> tuple[bytes, list[int]]:
    """Pane bytes without CSI/OSC/charset sequences, and each kept byte's original offset."""
    kept, offsets, position = bytearray(), [], 0
    for match in CSI_OR_OSC.finditer(data):
        kept += data[position:match.start()]
        offsets.extend(range(position, match.start()))
        position = match.end()
    kept += data[position:]
    offsets.extend(range(position, len(data)))
    return bytes(kept), offsets


def source_to_display(data: bytes, index_path: Path, log_text: str) -> dict:
    """Delay from the server's marker send to the marker's first complete appearance in the pane."""
    sent = {m.group(1): float(m.group(2)) for m in re.finditer(r"marker (§\S+) sent (\d+\.\d+)", log_text)}
    chunks = [tuple(map(float, l.split())) for l in index_path.read_text().splitlines() if l.strip()]
    text, offsets = visible_text(data)
    delays, missing = [], []
    for tag, t_sent in sent.items():
        found = text.find(tag.encode())
        if found < 0:
            missing.append(tag)
            continue
        end_offset = offsets[found + len(tag.encode()) - 1]
        t_shown = next((t for (offset, t) in reversed(chunks) if offset <= end_offset), None)
        if t_shown is not None:
            delays.append((t_shown - t_sent) * 1000)
    return {"n": len(delays), "missing": missing, "p50": percentile(delays, .5),
            "p95": percentile(delays, .95), "max": max(delays, default=None)}


def slow_frame_causes(samples: dict, frames: list[tuple[float, float]]) -> dict:
    """Attribute each frame longer than one period to the component with the most time inside it.

    Components are GC overlap, layout, widget render, and terminal write. A frame whose largest
    component covers less than half of its duration counts as `other` (callbacks, compositor work).
    """
    counts = {"gc": 0, "layout": 0, "render": 0, "write": 0, "other": 0}
    spans = {kind: sorted(tuple(s[:2]) for s in samples.get(kind, [])) for kind in counts if kind != "other"}
    starts = {kind: [s[0] for s in items] for kind, items in spans.items()}
    for start, duration in frames:
        if duration <= FRAME_PERIOD:
            continue
        end = start + duration
        share = {}
        for kind, items in spans.items():
            # Samples that start up to 1 s before the frame can still overlap it (a long GC pass).
            low, high = bisect.bisect_left(starts[kind], start - 1.0), bisect.bisect_left(starts[kind], end)
            share[kind] = sum(max(0.0, min(end, s + d) - max(start, s)) for (s, d) in items[low:high])
        kind, value = max(share.items(), key=lambda item: item[1])
        counts[kind if value >= duration / 2 else "other"] += 1
    return counts


def follow_flips(scroll: list[dict], start: float, end: float) -> list[dict]:
    """Probe `pinned` → `anchored` transition records with start <= t <= end (EAF-1-AC1)."""
    return [s for s in scroll if s.get("kind") == "state" and s.get("old") == "pinned"
            and s.get("new") == "anchored" and start <= s["t"] <= end]


def run_one(out: Path, size: str, skin: str, motion: str, effect: str, seconds: float, label: str,
            tree: Path = REPO, emulator: Emulator | None = None, esc: bool = True, force_forward: bool = False,
            turn2_seconds: float | None = None) -> dict:
    """One 60 s run. Returns the metrics dict; raw samples go beside it.

    With esc=False (the EAF-1-T1 no-Esc control), a read-only state sample replaces the 38 s abort.
    force_forward and turn2_seconds are the EAFB-3 controls (see main())."""
    if out.exists():  # a retried pair: a stale probe-state.json `seq` made state() reject the new
        # process's dumps, so the retry starts empty and the failed attempt moves out of the result glob
        failed = out.parent / "failed"
        failed.mkdir(exist_ok=True)
        out.rename(failed / f"{out.name}-{sum(1 for _ in failed.iterdir()) + 1}")
    out.mkdir(parents=True, exist_ok=True)
    width, height = map(int, size.split("x"))
    port = free_port()
    home = out / "home"
    make_home(home, port, skin, effect, tree)
    scale = seconds / 60  # script offsets below are written for a 60 s window
    # Request 1: prompt, corpus, then an execute_code call. Request 2: the post-tool corpus, ended by
    # the Esc abort. Request 3: the second prompt, a fixed 72-segment source for the copy and geometry checks.
    plan = [{"seconds": 6 * scale, "tool": TOOL_LINES}, {"seconds": turn2_seconds or seconds * 2},
            {"segments": max(9, int(72 * scale))}]
    server = subprocess.Popen([sys.executable, str(HERE / "live_terminal_server.py"), str(port), json.dumps(plan),
                               str(out / "server.log"), str(out)], stderr=subprocess.DEVNULL)
    session = f"ste-t8-{os.getpid()}-{label}"
    bytes_path, index_path = out / "pane.bytes", out / "pane.index"
    bytes_path.write_bytes(b"")
    index_path.write_text("")
    env = ["env", "TERM=tmux-256color", "COLORTERM=truecolor", f"HERMES_HOME={home}",
           # The tree root comes first also for REPO: the venv's editable install points at the main
           # checkout, so a run from a git worktree would otherwise import the main checkout's code.
           f"PYTHONPATH={tree}:{HERE / 'probe'}",
           f"STE_PROBE_OUT={out}", f"STE_RESUME_SIGNAL={int(RESUME_SIGNAL)}", f"STE_FORCE_SIGNAL={int(FORCE_SIGNAL)}",
           "HERMES_DESIGN_MD_SKINS=1"]
    if motion == "reduced":
        env.append("HERMES_REDUCED_MOTION=1")
    launch = [str(REPO / "venv/bin/python"), "-c", "import sys; from hermes_cli.main import main; sys.exit(main())"]
    result: dict = {"label": label, "size": size, "skin": skin, "motion": motion, "effect": effect,
                    "tree": "HEAD" if tree == REPO else tree.name, "started": stamp(), "assertions": {}, "notes": [],
                    "plan": plan, "probe_direct_dumps": 0}
    client = None
    pid = None
    try:
        tmux("new-session", "-d", "-s", session, "-x", str(width), "-y", str(height), "-c", str(out),
             shlex.join([*env, *launch]))
        tmux("pipe-pane", "-t", session, shlex.join([sys.executable, str(HERE / "pane_stamper.py"),
                                                     str(bytes_path), str(index_path)]))
        pid = int(tmux("display-message", "-p", "-t", session, "#{pane_pid}").strip())
        client = emulator.attach(session, width, height) if emulator else None
        tmux_pid = int(tmux("display-message", "-p", "-t", session, "#{pid}").strip())
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if "Type a message" in tmux("capture-pane", "-p", "-t", session):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("hermes did not reach the prompt within 40 s")
        time.sleep(2)

        def capture() -> str:
            return tmux("capture-pane", "-p", "-t", session)

        def state(timeout: float = 10) -> dict:
            """Cheap SIGUSR2 state dump (no samples); waits for the new sequence number."""
            path = out / "probe-state.json"
            previous = json.loads(path.read_text()).get("seq", 0) if path.exists() else 0
            os.kill(pid, signal.SIGUSR2)
            limit = time.monotonic() + timeout
            while time.monotonic() < limit:
                try:
                    current = json.loads(path.read_text())
                    if current.get("seq", 0) > previous:
                        result["probe_direct_dumps"] += not current.get("via_loop")  # EAFB-1-AC1 expects 0
                        return current
                except (OSError, ValueError):
                    pass  # the probe replaces the file atomically; a missing file means not yet written
                time.sleep(0.02)
            raise RuntimeError(f"probe state dump did not arrive within {timeout} s")

        def full_dump() -> dict:
            path = out / "probe.json"
            previous = json.loads(path.read_text()).get("seq", 0) if path.exists() else 0
            os.kill(pid, signal.SIGUSR1)
            limit = time.monotonic() + 10
            while time.monotonic() < limit:
                try:
                    current = json.loads(path.read_text())
                    if current.get("seq", 0) > previous:
                        result["probe_direct_dumps"] += not current.get("via_loop")
                        return current
                except (OSError, ValueError):
                    pass  # see state(): partial reads cannot occur, but the file may not exist yet
                time.sleep(0.05)
            raise RuntimeError("probe sample dump did not arrive within 10 s")

        latencies: list[float] = []  # displayed probes, ms
        probe_log: list[tuple[float, float | None]] = []  # (offset s from window start, ms or None if missed)
        probe_index = itertools.count()
        missed: list[float] = []  # offsets of probes never displayed; scored as 2000 ms
        clear_timeouts: list[float] = []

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
            # Textual resolves the BSpace binding at App level after the key bubbles, but inserts a
            # printable key in the focused TextArea at once. A probe sent before the BSpace applies
            # can therefore be inserted first and then deleted, so wait for the input to clear.
            limit = time.monotonic() + 2
            while char in capture():
                if time.monotonic() > limit:
                    clear_timeouts.append(round(t0 - t_start, 1))
                    break
                time.sleep(0.02)

        def rejoin() -> dict:
            # Groups of 40 wheel-down ticks every 50 ms until scroll_state is pinned; single ticks
            # (3 rows) fall behind a stream that adds hundreds of rows per second. The badge is no
            # test: it hides while the pane is still anchored. In the windowed transcript the wheel
            # can fail to rejoin at all (finding 7); after 5 s the probe runs the panel's own
            # Space resume and waits up to 15 s. The return to the live edge can block the UI
            # thread for seconds, so each dump may take up to 10 s. A pane still anchored fails
            # scroll_rejoined_live_edge, as SEA-3 requires.
            t0, groups, after = time.monotonic(), 0, {}
            while time.monotonic() - t0 < 5:
                tmux("send-keys", "-t", session, "-l", "\x1b[<65;20;10M" * 40)
                groups += 1
                time.sleep(0.05)
                if groups % 4 == 0:
                    after = state()
                    if after["scroll_state"] == "pinned":
                        break
            record = {"t0": t0, "wheel_s": round(time.monotonic() - t0, 2), "wheel_groups": groups,
                      "wheel_rejoined": after.get("scroll_state") == "pinned", "space_resume_s": None}
            if not record["wheel_rejoined"]:
                t1 = time.monotonic()
                os.kill(pid, RESUME_SIGNAL)
                while time.monotonic() - t1 < 15:
                    time.sleep(0.5)
                    after = state(timeout=10)
                    if after["scroll_state"] == "pinned":
                        break
                record["space_resume_s"] = round(time.monotonic() - t1, 2)
            return {"scroll_state": after["scroll_state"], "at_live_edge": after["history_at_live_edge"], **record}

        def scroll() -> None:
            for _ in range(6):  # single wheel-up ticks
                tmux("send-keys", "-t", session, "-l", "\x1b[<64;20;10M")
                time.sleep(0.05)
            time.sleep(0.5)
            after_up = state()["scroll_state"]
            force_t = None
            if force_forward and after_up == "anchored":  # EAFB-3: a `forward` load in progress during the rejoin
                force_t = time.monotonic()
                os.kill(pid, FORCE_SIGNAL)
            down = rejoin()
            result["scroll"] = {"after_up": after_up, "after_down": down.pop("scroll_state"), "force_t": force_t, **down}

        def hide_show() -> None:
            tmux("send-keys", "-t", session, "F1")  # opens the command overlay
            time.sleep(0.8)
            for _ in range(4):  # Esc only while the overlay is visible: a bare Esc aborts the agent
                if "Commands" not in capture():
                    return
                tmux("send-keys", "-t", session, "Escape")
                time.sleep(0.6)
            result["notes"].append("command overlay did not close after four Esc presses")

        def abort() -> None:
            before = state()
            result["esc_t"] = time.monotonic()  # CLOCK_MONOTONIC, the clock of the probe's _mono() on Linux
            tmux("send-keys", "-t", session, "Escape")
            time.sleep(1.5)
            after = state()
            result["abort"] = {k: [before.get(k), after.get(k)] for k in
                               ("agent_running", "interrupt_source", "browse_mode", "focused", "scroll_state")}
            if after.get("scroll_state") != before.get("scroll_state"):
                # Finding 5 in live-terminal.md: Esc can leave the pane anchored. Rejoin so the
                # flush turn stays visible; the lifecycle assertion records the defect.
                result["abort"]["rejoin"] = rejoin()

        def sample_no_esc() -> None:
            result["esc_t"] = time.monotonic()  # the no-Esc window starts where the Esc would be sent
            now = state()
            result["no_esc_sample"] = {k: now.get(k) for k in ("agent_running", "scroll_state", "history_at_live_edge")}

        # Window opens at the first Enter. cpu0/bytes0 mark its start.
        tmux("send-keys", "-t", session, "-l", "stream the synthetic corpus")
        time.sleep(0.3)
        bytes0 = bytes_path.stat().st_size
        cpu0, emu0 = cpu_seconds(pid), cpu_seconds(client.pid if client else None)
        x0, tmux0 = cpu_seconds(emulator.xvfb.pid if emulator and emulator.xvfb else None), cpu_seconds(tmux_pid)
        t_start = time.monotonic()
        tmux("send-keys", "-t", session, "Enter")
        script = [  # (offset seconds, action); the tool call runs from about 6 s to 10 s
            (14 * scale, scroll),
            (20 * scale, lambda: (tmux("resize-window", "-t", session, "-x", str(width + 10), "-y", str(height + 4)),
                          time.sleep(1.0),
                          tmux("resize-window", "-t", session, "-x", str(width), "-y", str(height)))),
            (26 * scale, hide_show),
            (38 * scale, abort if esc else sample_no_esc),  # abort path (Esc interrupts a running agent)
            # flush path; this Enter queues the prompt while a turn still runs, and the queued prompt
            # starts request 3 when that turn ends (EAF-1-T1 report, open item 4)
            (40 * scale, lambda: (tmux("send-keys", "-t", session, "-l", "second turn"), time.sleep(0.2),
                                  result.__setitem__("prompt_t", time.monotonic()),
                                  tmux("send-keys", "-t", session, "Enter"))),
        ]
        pending = list(script)
        next_probe = 4.0
        captures = [3.0, 8.0, 12.0, 17.0, 24.0, 30.0, 37.5, 39.0, 41.0, 44.0, 52.0, 58.0]  # audit only, never metrics
        captures = [c * scale for c in captures]
        while (elapsed := time.monotonic() - t_start) < seconds:
            if pending and elapsed >= pending[0][0]:
                pending.pop(0)[1]()
                continue
            if captures and elapsed >= captures[0]:
                (out / f"pane-{int(round(captures.pop(0) / scale))}s.txt").write_text(capture())
                continue
            if elapsed >= next_probe:
                probe_latency()
                next_probe = max(next_probe + 1.0, time.monotonic() - t_start)
                continue
            time.sleep(0.01)
        window = time.monotonic() - t_start
        cpu1, emu1 = cpu_seconds(pid), cpu_seconds(client.pid if client else None)
        x1, tmux1 = cpu_seconds(emulator.xvfb.pid if emulator and emulator.xvfb else None), cpu_seconds(tmux_pid)
        bytes1 = bytes_path.stat().st_size
        pane_text = capture()
        probe_mid = full_dump()

        # Idle observation: five seconds with no input after the window.
        time.sleep(2)
        idle_a = full_dump()
        time.sleep(5)
        idle_b = full_dump()

        # Geometry: the settled output region after the fixed request-3 source; then the /copy path.
        final = capture()
        (out / "pane-final.txt").write_text(final)
        region = idle_b.get("output_region") or [0, 0, width, height]
        # The scrollbar thumb at the row end depends on the length of the aborted turn above; drop it.
        output_rows = [row.rstrip(SCROLLBAR_GLYPHS) for row in final.splitlines()[region[1]:region[1] + region[3]]]
        copy_offset = bytes_path.stat().st_size
        tmux("send-keys", "-t", session, "-l", "/copy")
        time.sleep(0.3)
        tmux("send-keys", "-t", session, "Enter")
        copied, limit = None, time.monotonic() + 3
        while copied is None and time.monotonic() < limit:
            time.sleep(0.1)
            with open(bytes_path, "rb") as handle:
                handle.seek(copy_offset)
                hit = re.search(rb"\]52;c;([A-Za-z0-9+/=]*)(?:\x07|\x1b\\)", handle.read())
            if hit:
                copied = base64.b64decode(hit.group(1)).decode("utf-8", "replace")

        frames = [(s, d) for (s, d) in probe_mid["samples"]["frame"] if t_start <= s <= t_start + window]
        gcs = [(s, d) for (s, d) in probe_mid["samples"]["gc"] if t_start <= s <= t_start + window]
        overlap = sum(1 for (fs, fd) in frames if any(gs < fs + fd and gs + gd > fs for (gs, gd) in gcs))
        frame_ms = [d * 1000 for (_, d) in frames]

        def window_p95(kind: str, select=lambda sample: True) -> float | None:
            return percentile([sample[1] * 1000 for sample in probe_mid["samples"].get(kind, [])
                               if t_start <= sample[0] <= t_start + window and select(sample)], .95)

        pacer = [p for p in probe_mid["samples"].get("pacer", []) if t_start <= p[0] <= t_start + window]
        idle_cb = [x for x in idle_b["samples"]["callback"] if x[0] > idle_a["clock_now"]]
        effect_owned = [x[2] for x in idle_cb if EFFECT_OWNED.search(x[2])]
        log_text = (out / "server.log").read_text() if (out / "server.log").exists() else ""
        data = bytes_path.read_bytes()
        source_path = out / "request-3.txt"
        source = source_path.read_text(encoding="utf-8") if source_path.exists() else None
        # The AC1 window runs from Esc to the idle dump, which follows the end of the second turn.
        flips = follow_flips(idle_b["samples"].get("scroll", []), result["esc_t"], idle_b["clock_now"])
        result.update({
            "server_events": [line for line in log_text.splitlines()
                              if re.search(r"stream request|client disconnected|limit reached|segments complete", line)],
            # Flips before the second-prompt Enter cannot come from its interrupt (the no-Esc control).
            "follow_window": {"start": result["esc_t"], "end": idle_b["clock_now"], "prompt_t": result.get("prompt_t"),
                              "flips_before_prompt": sum(1 for f in flips if f["t"] < result.get("prompt_t", float("inf"))),
                              "flips": flips},
            "window_s": round(window, 3), "cpu_s": round(cpu1 - cpu0, 4), "terminal_bytes": bytes1 - bytes0,
            "emulator_cpu_s": round(emu1 - emu0, 4) if emu0 is not None else None,
            "xserver_cpu_s": round(x1 - x0, 4) if x0 is not None else None,
            "tmux_server_cpu_s": round(tmux1 - tmux0, 4),
            "latency_ms": {"n": len(latencies), "missed": len(missed), "missed_at_s": missed,
                           "clear_timeouts_at_s": clear_timeouts,
                           "p50": percentile(latencies + [2000.0] * len(missed), .5),
                           "p95": percentile(latencies + [2000.0] * len(missed), .95),
                           "max": max(latencies + [2000.0] * len(missed), default=None)},
            "frame_ms": {"n": len(frame_ms), "p50": percentile(frame_ms, .5), "p95": percentile(frame_ms, .95),
                         "p99": percentile(frame_ms, .99), "max": max(frame_ms, default=None)},
            "layout_ms_p95": window_p95("layout"), "refresh_ms_p95": window_p95("refresh"),
            "render_ms_p95": window_p95("render"), "render_tui_ms_p95": window_p95("render_tui"),
            "render_tui_calls": sum(1 for s in probe_mid["samples"].get("render_tui", []) if t_start <= s[0] <= t_start + window),
            "write_ms_p95": window_p95("write"), "callback_ms_p95": window_p95("callback"),
            "short_label_callback_ms_p95": window_p95("callback", lambda s: bool(SHORT_LABEL.search(s[2]))),
            "pacer": {"ticks": len(pacer), "intended_interval_ms": sorted({round(p[1] * 1000, 3) for p in pacer}),
                      "scheduling_delay_ms_p50": percentile([p[2] * 1000 for p in pacer], .5),
                      "scheduling_delay_ms_p95": percentile([p[2] * 1000 for p in pacer], .95)},
            "source_to_display_ms": source_to_display(data, index_path, log_text),
            "gc_spans": len(gcs), "frames_overlapping_gc": overlap,
            "slow_frame_causes": slow_frame_causes(probe_mid["samples"], frames), "hooks": probe_mid.get("hooks"),
            "idle": {"subscribers": idle_b["subscribers"], "callbacks_in_5s": len(idle_cb),
                     "callback_names": sorted({x[2] for x in idle_cb}),
                     "effect_owned_subscribers": [n for n in idle_b["subscribers"] if EFFECT_OWNED.search(n)],
                     "effect_owned_callbacks": len(effect_owned)},
            "effect_cfg": probe_mid.get("effect_cfg"), "agent_running_at_window_end": probe_mid.get("agent_running"),
            "agent_running_at_idle_end": idle_b.get("agent_running"),
            "rss": probe_mid["status"], "rss_after_idle": idle_b["status"],
            "pane_tail": pane_text.splitlines()[-4:], "output_rows": output_rows,
            "copy": {"source_chars": len(source) if source is not None else None,
                     "copied_chars": len(copied) if copied is not None else None,
                     "exact": copied == source if copied is not None else False},
        })
        scroll_record = result.get("scroll", {})
        result["assertions"] = {
            "tool_output_displayed": f"synthetic tool line {TOOL_LINES - 1:04d}".encode() in data,
            "tool_turn_continued": "stream request 2" in log_text,
            "scroll_anchored": scroll_record.get("after_up") == "anchored",
            "scroll_rejoined_live_edge": scroll_record.get("after_down") == "pinned",
            "abort_stopped_agent": result.get("abort", {}).get("agent_running", [None, None])[1] is False,
            "abort_kept_live_follow": result.get("abort", {}).get("scroll_state", [None, None]) == ["pinned", "pinned"]
                                      and not flips,
            "second_turn_started": "stream request 3" in log_text,
            "flush_turn_completed": "segments complete" in log_text and idle_b.get("agent_running") is False,
            "overlay_closed": not any("overlay did not close" in n for n in result["notes"]),
            # _assistant_copy_text (cli.py) returns the stored response, which drops the trailing newline.
            "copy_matches_source": copied is not None and source is not None and copied.strip() == source.strip(),
            "input_cleared_after_each_probe": not clear_timeouts,
        }
        if not esc:  # no abort happened; the control keeps the same flip check from the 38 s sample
            del result["assertions"]["abort_stopped_agent"], result["assertions"]["abort_kept_live_follow"]
            result["assertions"]["no_esc_kept_live_follow"] = not flips
        with gzip.open(out / "probe-samples.json.gz", "wt") as handle:
            json.dump({"mid": probe_mid, "idle_a": idle_a, "idle_b": idle_b, "latency_probes": probe_log}, handle)
    except Exception as exc:  # recorded, never swallowed: a failed run is a result
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["notes"].append("run failed; see error")
        raise
    finally:
        subprocess.run(["tmux", "kill-session", "-t", session], capture_output=True)
        # Hermes can survive the hangup: its Textual input thread is not a daemon thread and keeps
        # interpreter shutdown waiting (finding 6). Leaked processes filled memory until the OOM killer ran.
        if pid is not None:
            exit_deadline = time.monotonic() + 10
            while time.monotonic() < exit_deadline and Path(f"/proc/{pid}").exists():
                time.sleep(0.2)
            result["exited_on_hangup"] = not Path(f"/proc/{pid}").exists()
            if not result["exited_on_hangup"]:
                result["notes"].append("hermes survived the tmux hangup for 10 s; sent SIGKILL")
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass  # exited between the check and the kill: the goal state
        if client is not None:
            client.terminate()
        server.terminate()
        (out / "result.json").write_text(json.dumps(result, indent=2, default=str))
        bytes_path.unlink(missing_ok=True)
    return result


def _get(d, *path):
    for key in path:
        d = d.get(key) if isinstance(d, dict) else None
    return d


def _le(a, b):
    return a is not None and b is not None and a <= b


def relative(candidate: dict, reference: dict, geometry: bool = True) -> dict:
    """Paired SEA-3-AC1 targets of a candidate run against its reference run."""
    verdict = {
        "input_p95_within_20ms_of_reference": _le(_get(candidate, "latency_ms", "p95"),
                                                   (_get(reference, "latency_ms", "p95") or 0) + 20),
        "cpu_le_1_25x_reference": _le(candidate.get("cpu_s"), 1.25 * (reference.get("cpu_s") or 0)),
        "bytes_le_2x_reference": _le(candidate.get("terminal_bytes"), 2 * (reference.get("terminal_bytes") or 0)),
    }
    if geometry:
        verdict["geometry_matches_reference"] = bool(candidate.get("output_rows")) and candidate["output_rows"] == reference.get("output_rows")
    return verdict


def evaluate(effect: dict, control: dict) -> dict:
    """SEA-3-AC1 targets for one pair. Each value is True (pass) or False (fail), never missing."""
    return {
        "input_p95_le_100ms": _le(_get(effect, "latency_ms", "p95"), 100),
        "frame_p95_le_period": _le(_get(effect, "frame_ms", "p95"), FRAME_PERIOD * 1000),
        "frame_p99_le_two_periods": _le(_get(effect, "frame_ms", "p99"), FRAME_PERIOD * 2000),
        "idle_no_effect_subscription": _get(effect, "idle", "effect_owned_subscribers") == [],
        "idle_no_effect_callbacks": _get(effect, "idle", "effect_owned_callbacks") == 0,
        **{f"lifecycle_{k}": v for k, v in effect["assertions"].items()},
        **relative(effect, control),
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
    parser.add_argument("--base", help="pre-change revision for the short-label comparison of `none` cells")
    parser.add_argument("--emulator", choices=["xterm", "none"], default="xterm")
    parser.add_argument("--no-esc", action="store_true", help="EAF-1-T1 control: sample the state at 38 s, send no Esc")
    parser.add_argument("--force-forward", action="store_true",
                        help="EAFB-3: when the wheel-up anchors the pane, force a `forward` load before the rejoin")
    parser.add_argument("--turn2-seconds", type=float, help="EAFB-3: request 2 streams this many seconds")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    eafb = {"force_forward": args.force_forward, "turn2_seconds": args.turn2_seconds}
    emulator = Emulator(args.emulator)
    env_record = environment("xterm (Xvfb, DejaVu Sans Mono 9) attached to the tmux session"
                             if args.emulator == "xterm" else "none: tmux pane only", args.base)
    (args.out / "environment.json").write_text(json.dumps(env_record, indent=2))
    tree = base_tree(args.out, args.base) if args.base else None
    effects = effect_names()
    if args.all:
        cells = [(s, k, m, e) for s in SIZES for k in SKINS for m in MOTIONS for e in effects]
    else:
        cells = [(args.size, args.skin, args.motion, args.effect)]
    ledger = args.out / "ledger.jsonl"
    done = set()
    if ledger.exists():
        done = {(r["cell"], r["pair"]) for r in map(json.loads, ledger.read_text().splitlines())}
    try:
        for cell in cells:
            for pair in range(1, args.pairs + 1):
                key = ("/".join(cell), pair)
                if key in done:
                    continue
                base_dir = args.out / "runs" / "_".join(cell) / f"pair{pair}"
                # A run that raises (for example, no prompt within 40 s) costs one pair, not the matrix. The pair
                # goes to errors.jsonl, not the ledger, so it is retried once here and again on a resumed run.
                for attempt in (1, 2):
                    try:
                        control = run_one(base_dir / "control", *cell[:3], "none", args.seconds, f"c{pair}",
                                          emulator=emulator, esc=not args.no_esc, **eafb)
                        effect = run_one(base_dir / "effect", *cell, args.seconds, f"e{pair}", emulator=emulator,
                                         esc=not args.no_esc, **eafb)
                        record = {"cell": key[0], "pair": pair, "recorded": stamp(), "verdict": evaluate(effect, control),
                                  "effect": effect, "control": control}
                        if tree is not None and cell[3] == "none":
                            base = run_one(base_dir / "base", *cell[:3], "none", args.seconds, f"b{pair}", tree=tree, emulator=emulator)
                            record["base"] = base
                            # bd3df504454 fails its second turn ("Textual user echo failed") and renders
                            # "Formatting fallback" rows, so its settled rows cannot serve as a geometry reference.
                            record["verdict_base"] = relative(control, base, geometry=False)
                        break
                    except Exception:
                        error = traceback.format_exc()
                        with (args.out / "errors.jsonl").open("a") as handle:
                            handle.write(json.dumps({"cell": key[0], "pair": pair, "attempt": attempt,
                                                     "recorded": stamp(), "error": error}) + "\n")
                        print(key[0], pair, f"ERROR attempt {attempt}", error.strip().splitlines()[-1], flush=True)
                else:
                    continue
                record["pass"] = all(record["verdict"].values()) and all(record.get("verdict_base", {}).values())
                with ledger.open("a") as handle:
                    handle.write(json.dumps(record, default=str) + "\n")
                failed = [k for k, v in {**record["verdict"], **{f"base_{k}": v for k, v in record.get("verdict_base", {}).items()}}.items() if not v]
                print(key[0], pair, "PASS" if record["pass"] else "FAIL", failed, flush=True)
    finally:
        emulator.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
