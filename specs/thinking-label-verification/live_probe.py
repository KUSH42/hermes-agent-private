"""Measure the real Hermes thinking label against the delayed fake server."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
PYTHON = REPO / "venv/bin/python"
FAKE = Path.home() / ".hermes/tui-e2e-harness/fake_server.py"


def tmux(*args: str) -> str:
    return subprocess.run(["tmux", *args], check=True, capture_output=True, text=True).stdout


def run() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    home = Path(tempfile.mkdtemp(prefix="hermes-tll-live-"))
    (home / "config.yaml").write_text(f"""model:
  default: fake-model
  base_url: http://127.0.0.1:{port}/v1
  provider: custom:fake
  context_length: 100000
custom_providers:
- name: fake
  base_url: http://127.0.0.1:{port}/v1
  model: fake-model
toolsets: []
display:
  show_reasoning: true
  thinking:
    tick_hz: 12
""")
    (home / "bin").mkdir()
    shutil.copy2(Path.home() / ".hermes/bin/tirith", home / "bin/tirith")
    session = f"tll-live-{os.getpid()}"
    result = {"started_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
              "os": platform.platform(), "terminal": "tmux-256color", "size": "160x40",
              "python": platform.python_version(), "sample_period_s": 0.05, "fake_delay_s": 3,
              "assertions": {}}
    server_log = (OUT / "live-server.log").open("w")
    server = subprocess.Popen([str(PYTHON), str(FAKE), str(port), "0.15"], stdout=server_log, stderr=server_log)
    launched = False
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                # The local test server has not bound its port yet.
                time.sleep(0.05)
        else:
            raise RuntimeError("Fake server failed to bind")
        command = shlex.join(["env", "TERM=tmux-256color", "COLORTERM=truecolor", f"HERMES_HOME={home}",
                              str(REPO / "venv/bin/hermes")])
        tmux("new-session", "-d", "-s", session, "-x", "160", "-y", "40", "-c", str(REPO), command)
        launched = True
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            pane = tmux("capture-pane", "-p", "-t", session)
            if "Type a message" in pane:
                break
            time.sleep(0.2)
        else:
            (OUT / "live-startup-failure.term").write_text(pane)
            raise RuntimeError("Hermes did not reach the prompt")
        time.sleep(2)
        prompt = "Explain the synthetic test case."
        tmux("send-keys", "-t", session, "-l", prompt)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if prompt in tmux("capture-pane", "-p", "-t", session):
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("Hermes did not echo the test prompt")
        tmux("send-keys", "-t", session, "Enter")
        start = time.monotonic()
        connecting_first = reasoning_first = connecting_gone = None
        with (OUT / "live-samples.jsonl").open("w") as samples:
            while time.monotonic() - start < 9:
                sampled_at = time.monotonic() - start
                pane = tmux("capture-pane", "-p", "-t", session)
                connecting = "Connecting" in pane
                reasoning = "The " in pane
                samples.write(json.dumps({"elapsed_s": sampled_at, "connecting": connecting,
                                          "reasoning": reasoning, "pane": pane}) + "\n")
                samples.flush()
                if connecting and connecting_first is None:
                    connecting_first = sampled_at
                if reasoning and reasoning_first is None:
                    reasoning_first = sampled_at
                if connecting_first is not None and not connecting and connecting_gone is None:
                    connecting_gone = sampled_at
                if reasoning_first is not None and connecting_gone is not None:
                    break
                time.sleep(max(0, start + sampled_at + 0.05 - time.monotonic()))
        result.update({"connecting_first_s": connecting_first, "reasoning_first_s": reasoning_first,
                       "connecting_gone_s": connecting_gone})
        result["assertions"] = {
            "connecting_observed": connecting_first is not None,
            "reasoning_observed": reasoning_first is not None,
            "disappears_before_5_s": connecting_gone is not None and connecting_gone < 5,
            "disappears_within_0_5_s_of_reasoning": reasoning_first is not None and connecting_gone is not None
            and connecting_gone <= reasoning_first + 0.5,
        }
    finally:
        if launched:
            tmux("kill-session", "-t", session)
        server.terminate()
        server.wait(timeout=5)
        server_log.close()
        (OUT / "live-result.json").write_text(json.dumps(result, indent=2) + "\n")
        shutil.rmtree(home)
    print(json.dumps(result))
    if not all(result["assertions"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    run()
