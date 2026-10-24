"""Run HUP-T3 after automated tests and other live TUI probes finish."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone

import yaml


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SERVER = REPO / "specs/stream-effects-verification/live_terminal/live_terminal_server.py"
PROMPT = "HUP recovery completed synthetic turn"
_log = logging.getLogger(__name__)


def stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def tmux(*args, check=True):
    return subprocess.run(["tmux", *args], check=check, capture_output=True, text=True, timeout=10).stdout


def wait_for(predicate, timeout, message):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.02)
    raise TimeoutError(message)


def process_gone(pid):
    return not Path(f"/proc/{pid}").exists()


def read_text(path):
    return path.read_text() if path.exists() else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=["launch", "idle", "streaming", "forced", "all"], default="all")
    parser.add_argument("--count", type=int, help="Override the planned 20 ordinary or 5 forced trials.")
    parser.add_argument("--out", type=Path, default=HERE / "runs")
    args = parser.parse_args()
    if args.count is not None and args.count < 1:
        parser.error("--count must be positive")
    if "HERMES_SIGTERM_GRACE" in os.environ:
        parser.error("Unset HERMES_SIGTERM_GRACE to test the default grace window")

    sys.path.insert(0, str(REPO))
    from cli import _SIGNAL_CLEANUP_LIMIT_S, _SIGNAL_EXIT_GRACE_S, _TUI_LOG_PATH
    from hermes_state import DEFAULT_DB_PATH, SessionDB

    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    metadata = {
        "started": stamp(), "python": sys.version.split()[0], "term": "tmux-256color",
        "size": "80x24", "phase": args.phase, "count_override": args.count,
        "revision": subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, check=True,
                                   capture_output=True, text=True).stdout.strip(),
        "worktree_diff": subprocess.run(["git", "diff", "--", "cli.py"], cwd=REPO, check=True,
                                       capture_output=True, text=True).stdout,
    }
    (args.out / "environment.json").write_text(json.dumps(metadata, indent=2) + "\n")

    def launch(session, home, forced=False, resume=None):
        env = ["env", "-u", "HERMES_SIGTERM_GRACE", "TERM=tmux-256color", "COLORTERM=truecolor",
               f"HERMES_HOME={home}", f"PYTHONPATH={HERE / 'stuck_exit' if forced else REPO}",
               "HERMES_DESIGN_MD_SKINS=1"]
        command = [sys.executable, "-c", "from hermes_cli.main import main; main()"]
        if resume is not None:
            command.extend(["--resume", resume])
        tmux("new-session", "-d", "-s", session, "-x", "80", "-y", "24", "-c", str(REPO),
             "exec " + shlex.join([*env, *command]))
        return int(tmux("display-message", "-p", "-t", session, "#{pane_pid}").strip())

    def capture(session):
        return tmux("capture-pane", "-p", "-S", "-10000", "-t", session)

    def saved_turn(home):
        db_path = home / DEFAULT_DB_PATH.name
        if not db_path.exists():
            return None
        db = SessionDB(db_path)
        try:
            for session in db.list_sessions_rich(limit=20, project_compression_tips=False):
                messages = db.get_messages(session["id"])
                if not any(row["role"] == "user" and row["content"] == PROMPT for row in messages):
                    continue
                replies = [row["content"] for row in messages if row["role"] == "assistant" and row["content"]]
                if replies:
                    return {"id": session["id"], "assistant": replies[-1]}
        finally:
            db.close()
        return None

    phases = ["launch", "idle", "streaming", "forced"] if args.phase == "all" else [args.phase]
    results = []
    for phase in phases:
        count = args.count if args.count is not None else (5 if phase == "forced" else 20)
        for index in range(count):
            label = f"{phase}-{index + 1:02}"
            out = args.out / label
            out.mkdir(exist_ok=False)
            home = out / "home"
            home.mkdir()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            config = {
                "model": {"default": "fake-model", "base_url": f"http://127.0.0.1:{port}/v1",
                          "provider": "custom:fake", "context_length": 100000},
                "custom_providers": [{"name": "fake", "base_url": f"http://127.0.0.1:{port}/v1",
                                      "model": "fake-model"}],
                "toolsets": [], "mcp_servers": {},
            }
            (home / "config.yaml").write_text(yaml.safe_dump(config))
            seed = Path.home() / ".hermes/bin/tirith"
            if not seed.is_file():
                raise RuntimeError("STE-T8 tirith seed is missing; prepare it before live timing")
            (home / "bin").mkdir()
            shutil.copy2(seed, home / "bin/tirith")
            session = f"hup-{os.getpid()}-{label}"
            pid = None
            resume_pid = None
            result = {"label": label, "phase": phase, "started": stamp(), "passed": False}
            server_log = out / "server.log"
            plan = [{"segments": 1}] if phase == "forced" else [{"seconds": 60}]
            with (out / "server-stderr.log").open("w") as stderr:
                server = subprocess.Popen([sys.executable, str(SERVER), str(port), json.dumps(plan),
                                           str(server_log), str(out)], stdout=stderr, stderr=stderr)
                try:
                    # The child prints nothing on readiness; a successful local TCP connect proves the listener exists.
                    def listening():
                        with socket.socket() as client:
                            client.settimeout(0.1)
                            return client.connect_ex(("127.0.0.1", port)) == 0

                    wait_for(listening, 5, "Fake server did not listen")
                    launched = time.monotonic()
                    pid = launch(session, home, forced=phase == "forced")
                    result["pid"] = pid
                    if phase == "launch":
                        time.sleep(max(0, 3 - (time.monotonic() - launched)))
                    else:
                        wait_for(lambda: "Type a message" in capture(session), 45, "Hermes did not reach the prompt")
                        if phase in {"streaming", "forced"}:
                            # STE-T8 waits for startup focus and bindings after the first visible placeholder.
                            time.sleep(2)
                            tmux("send-keys", "-t", session, "-l", PROMPT)
                            wait_for(lambda: PROMPT in capture(session), 5, "Composer did not echo the synthetic prompt")
                            tmux("send-keys", "-t", session, "Enter")
                            if phase == "streaming":
                                wait_for(lambda: "marker " in read_text(server_log), 20, "Response did not stream")
                            else:
                                result["completed_turn"] = wait_for(lambda: saved_turn(home), 20, "Completed turn was not saved")
                                time.sleep(1)
                    result["launch_to_hangup_s"] = round(time.monotonic() - launched, 3)
                    hung_up = time.monotonic()
                    tmux("kill-session", "-t", session)
                    limit = (2 if phase == "idle" else 3.5 if phase == "streaming" else
                             _SIGNAL_EXIT_GRACE_S + _SIGNAL_CLEANUP_LIMIT_S + 1)
                    wait_for(lambda: process_gone(pid), limit, f"Hermes remained alive after {limit} s")
                    result["exit_s"] = round(time.monotonic() - hung_up, 3)
                    log_text = read_text(_TUI_LOG_PATH)
                    (out / "tui.log").write_text(log_text)
                    result["forcing_exit"] = "forcing exit" in log_text
                    assert phase == "launch" or log_text, "TUI log is missing"
                    assert phase not in {"idle", "streaming"} or not result["forcing_exit"], "Clean exit required the watchdog"
                    assert phase != "forced" or result["forcing_exit"], "Stuck-exit probe did not use the watchdog"
                    if phase == "forced" and index == 0:
                        # Reopen the saved session through Hermes itself and inspect its rendered transcript.
                        saved = result["completed_turn"]
                        resume_pid = launch(session, home, resume=saved["id"])
                        tail = " ".join(saved["assistant"][-60:].split())
                        def recovered():
                            pane = " ".join(capture(session).split())
                            return "Type a message" in pane and tail in pane
                        wait_for(recovered, 45, "Resumed transcript did not show the completed assistant turn")
                        (out / "resumed-pane.txt").write_text(capture(session))
                        assert saved_turn(home) == saved, "Completed turn changed after resume"
                        tmux("kill-session", "-t", session)
                        wait_for(lambda: process_gone(resume_pid), 9, "Resumed Hermes did not exit")
                        (out / "resumed-tui.log").write_text(read_text(_TUI_LOG_PATH))
                        result["resume_preserves_completed_turn"] = True
                    result["passed"] = True
                except BaseException:
                    _log.exception("Hangup trial failed: %s", label)
                    (out / "failed-pane.txt").write_text(
                        tmux("capture-pane", "-p", "-S", "-10000", "-t", session, check=False)
                    )
                    raise
                finally:
                    tmux("kill-session", "-t", session, check=False)
                    for owned_pid in (pid, resume_pid):
                        if owned_pid is not None and not process_gone(owned_pid):
                            os.kill(owned_pid, signal.SIGKILL)
                            result.setdefault("killed_after_failure", []).append(owned_pid)
                    server.terminate()
                    server.wait(timeout=5)
                    if not result["passed"]:
                        (out / "tui.log").write_text(read_text(_TUI_LOG_PATH))
                    result["finished"] = stamp()
                    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
                    results.append(result)
                    (args.out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
                    print(json.dumps({key: value for key, value in result.items() if key != "completed_turn"}), flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
