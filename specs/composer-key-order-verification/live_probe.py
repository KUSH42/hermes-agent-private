"""KO-1-AC2: check forty burst corrections during a scrolled-up stream."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[2]
HARNESS = REPO / "specs/stream-effects-verification/live_terminal"
sys.path.insert(0, str(HARNESS))
from live_terminal_matrix import free_port, make_home, stamp, tmux


def run(out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    port = free_port()
    make_home(out / "home", port, "hermes", "none", REPO)
    server = subprocess.Popen([
        sys.executable, str(HARNESS / "live_terminal_server.py"), str(port),
        json.dumps([{"seconds": 150}]), str(out / "server.log"), str(out),
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    session = f"ko1-{os.getpid()}"
    pid = None
    result = {"recorded": stamp(), "term": "tmux-256color", "size": "80x24", "attempts": []}
    try:
        command = [
            "env", "TERM=tmux-256color", "COLORTERM=truecolor",
            f"HERMES_HOME={out / 'home'}", "HERMES_DESIGN_MD_SKINS=1",
            f"PYTHONPATH={HARNESS / 'probe'}", f"STE_PROBE_OUT={out}",
            str(REPO / "venv/bin/python"), "-c",
            "from hermes_cli.main import main; main()",
        ]
        tmux("new-session", "-d", "-s", session, "-x", "80", "-y", "24", "-c", str(REPO), shlex.join(command))
        pid = int(tmux("display-message", "-p", "-t", session, "#{pane_pid}"))

        def capture() -> str:
            return tmux("capture-pane", "-p", "-t", session)

        def state() -> dict:
            path = out / "probe-state.json"
            previous = json.loads(path.read_text()).get("seq", 0) if path.exists() else 0
            os.kill(pid, signal.SIGUSR2)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if path.exists():
                    data = json.loads(path.read_text())
                    if data.get("seq", 0) > previous:
                        return data
                time.sleep(0.05)
            raise TimeoutError("No fresh probe state")

        deadline = time.monotonic() + 45
        while "Type a message" not in capture():
            if time.monotonic() >= deadline:
                raise TimeoutError("Composer prompt did not appear")
            time.sleep(0.2)
        time.sleep(2)
        tmux("send-keys", "-t", session, "-l", "stream the synthetic corpus")
        tmux("send-keys", "-t", session, "Enter")
        time.sleep(8)
        tmux("send-keys", "-t", session, "-l", "\x1b[<64;20;10M" * 20)
        time.sleep(1)
        result["before"] = state()
        if result["before"]["scroll_state"] != "anchored" or not result["before"]["agent_running"]:
            raise AssertionError("The live stream must be scrolled up before the corrections")
        for attempt in range(40):
            tmux("send-keys", "-t", session, "C-u")
            time.sleep(0.15)
            tmux("send-keys", "-t", session, "-l", "Ł")
            time.sleep(0.2)
            tmux("send-keys", "-t", session, "BSpace", "Ø")
            sent_at = time.monotonic()
            deadline = sent_at + 3.0
            while True:
                snapshot = state()
                pane = capture()
                if snapshot["focused_text"] == "Ø" and "Ø" in pane and "Ł" not in pane:
                    break
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            (out / f"pane-{attempt + 1:02d}.txt").write_text(pane)
            result["attempts"].append({
                "attempt": attempt + 1, "pane_has_expected": "Ø" in pane and "Ł" not in pane,
                "focused_text": snapshot["focused_text"],
                "scroll_state": snapshot["scroll_state"], "agent_running": snapshot["agent_running"],
                "observed_after_s": time.monotonic() - sent_at,
            })
        result["after"] = state()
        result["passed"] = all(
            item["pane_has_expected"] and item["focused_text"] == "Ø"
            and item["agent_running"] and item["scroll_state"] == "anchored"
            for item in result["attempts"]
        )
        return result
    finally:
        subprocess.run(["tmux", "kill-session", "-t", session], capture_output=True)
        if pid is not None:
            deadline = time.monotonic() + 10
            while Path(f"/proc/{pid}").exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            if Path(f"/proc/{pid}").exists():
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass  # The recorded child exited between the check and signal.
                result["forced_cleanup"] = True
        server.terminate()
        server.wait(timeout=10)
        (out / "result.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.out.resolve())
    print(json.dumps({"passed": result["passed"], "attempts": len(result["attempts"])}))
    sys.exit(0 if result["passed"] else 1)
