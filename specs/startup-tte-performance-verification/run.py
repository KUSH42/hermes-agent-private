"""Run three paired startup sequences for each installed TTE version."""
from datetime import datetime, timezone
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import shlex
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONFIG = """model:
  default: synthetic-model
  provider: custom
  base_url: http://127.0.0.1:9/v1
display:
  skin: hermes
  startup_text_effect:
    enabled: true
  startup_logo_text_effect:
    enabled: true
tui:
  reduced_motion: false
onboarding:
  seen:
    openclaw_residue_cleanup: true
"""


def command(args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def run(scratch, version, sequence, kind, cache, seconds, tte_path):
    label = f"{version}-{sequence}-{kind}"
    home = scratch / label
    home.mkdir()
    (home / "config.yaml").write_text(CONFIG)
    output = HERE / "runs" / (label + ".json.gz")
    output.parent.mkdir(exist_ok=True)
    env = {
        "HERMES_HOME": str(home), "XDG_CACHE_HOME": str(cache),
        "TERM": "xterm-256color", "COLORTERM": "truecolor", "HERMES_CLIPBOARD": "0",
        "HERMES_REDUCED_MOTION": "", "HERMES_TTE_NO_CACHE": "0",
        "STP_INSTRUMENT": "0" if kind == "control" else "1", "STP_OUTPUT": str(output),
        "PYTHONPATH": str(tte_path) if tte_path else "",
        "OPENAI_API_KEY": "synthetic-probe-key", "OPENAI_BASE_URL": "http://127.0.0.1:9/v1",
    }
    # Never inherit credentials or a user's provider/profile settings.
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES_", "OPENAI_", "ANTHROPIC_")) and not any(x in k for x in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CREDENTIAL"))}
    clean.update(env)
    socket = "stp-" + home.name.replace(".", "-") + "-" + str(os.getpid())
    argv = [str(ROOT / "venv/bin/python"), str(HERE / "probe.py")]
    launch = "cd " + shlex.quote(str(ROOT)) + " && exec " + shlex.join(["env", *[k + "=" + v for k, v in env.items()], *argv])
    captures = []
    began = time.monotonic()
    utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    command(["tmux", "-L", socket, "new-session", "-d", "-s", "startup", "-x", "140", "-y", "45", launch], env=clean)
    pane_pid = None
    try:
        pane_pid = int(command(["tmux", "-L", socket, "display-message", "-p", "-t", "startup", "#{pane_pid}"], capture_output=True).stdout)
        deadline = began + seconds
        while time.monotonic() < deadline:
            capture = command(["tmux", "-L", socket, "capture-pane", "-e", "-p", "-t", "startup"], capture_output=True).stdout
            # Replace repository and scratch paths before retaining terminal data.
            capture = capture.replace(str(ROOT), "<repo>").replace(str(scratch), "<scratch>")
            captures.append({"utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                             "elapsed": time.monotonic() - began, "ansi": capture})
            time.sleep(.1)
        with gzip.open(HERE / "runs" / (label + "-captures.json.gz"), "wt") as stream:
            json.dump(captures, stream)
        ready = Path(str(output) + ".ready")
        if not ready.exists():
            raise RuntimeError(f"{label}: no completed probe artifact")
        with gzip.open(output, "rt") as stream:
            measured = json.load(stream)
        if measured["metadata"]["tte"] != version:
            raise RuntimeError(f"{label}: wrong loaded TTE version")
        log = (home / "logs/agent.log").read_text()
        # Retain only startup records; exclude unrelated session metadata.
        log = "\n".join(line for line in log.splitlines() if any(tag in line for tag in ("TTE:", "PLAY-TTE:", "PRELAUNCH:", "tte_runner:")))
        log = log.replace(str(ROOT), "<repo>").replace(str(scratch), "<scratch>")
        (HERE / "runs" / (label + ".log")).write_text(log + "\n")
        done = re.findall(r"TTE: playback done frames=(\d+) elapsed=([\d.]+)s fps=(\d+) stop=(\w+)", log)
        if len(done) != 1:
            raise RuntimeError(f"{label}: expected one playback completion, got {done}")
        ready.unlink()
        result = {"run": label, "utc": utc, "instrumented": kind != "control",
                  "completion": done[0], "captures": len(captures),
                  "white_redraw_captures": [i for i, c in enumerate(captures) if re.search(r"\x1b\[(?:\d+;)*38;2;255;255;255(?:;\d+)*m█", c["ansi"])],
                  "cache_files_after": len(list(cache.rglob("*.json.gz"))),
                  "hero_cache_hit_log": "TTE: cache hit effect=" in log,
                  "cache_write_complete_before_stop": True,
                  "command": "hermes chat --provider custom --model synthetic-model",
                  "probe_sha256": hashlib.sha256((HERE / "probe.py").read_bytes()).hexdigest()}
        print(json.dumps(result), flush=True)
        return result
    finally:
        # This socket belongs only to this run; never stop another tmux server.
        try:
            command(["tmux", "-L", socket, "kill-server"], capture_output=True)
        finally:
            if pane_pid is not None:
                try:
                    os.kill(pane_pid, signal.SIGTERM)
                except ProcessLookupError:
                    # The pane process can exit when its tmux server stops.
                    pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--locked-tte", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=18)
    parser.add_argument("--sequences", type=int, default=3)
    parser.add_argument("--versions", nargs="+", default=["0.14.0", "0.14.2"])
    args = parser.parse_args()
    scratch = Path(tempfile.mkdtemp(prefix="hermes-stp-"))
    results = []
    for version in args.versions:
        for sequence in range(1, args.sequences + 1):
            paired_cache = scratch / f"{version}-{sequence}-paired-cache"
            control_cache = scratch / f"{version}-{sequence}-control-cache"
            order = ["control", "first", "second"] if sequence % 2 else ["first", "control", "second"]
            for kind in order:
                results.append(run(scratch, version, sequence, kind,
                                   control_cache if kind == "control" else paired_cache,
                                   args.seconds, args.locked_tte if version == "0.14.0" else None))
                (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    (HERE / "environment.json").write_text(json.dumps({
        "revision": command(["git", "rev-parse", "HEAD"], capture_output=True).stdout.strip(),
        "tmux": command(["tmux", "-V"], capture_output=True).stdout.strip(),
        "locked_tte_root": str(args.locked_tte),
        "local_tte_root": "<repo>/venv/lib/python3.11/site-packages",
        "config": CONFIG, "capture_period_s": .1, "capture_window_s": args.seconds,
        "cpu": command(["sh", "-c", "lscpu | rg 'Model name|CPU\\(s\\):'"], capture_output=True).stdout,
        "instrumentation": "AST import hook in probe.py; no production file edits; all calls retained in order",
    }, indent=2) + "\n")
