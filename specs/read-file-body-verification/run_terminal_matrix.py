"""Capture the synthetic read matrix without model or network requests."""
import itertools
import json
from pathlib import Path
import platform
import shlex
import subprocess
import time

root = Path(__file__).resolve().parents[2]
output = Path(__file__).resolve().parent
session = "rfb-acceptance"
for (width, height), (archive, verbose, expanded) in itertools.product(
    [(80, 24), (160, 48)], itertools.product([False, True], repeat=3)
):
    name = f"{width}x{height}-archive-{int(archive)}-verbose-{int(verbose)}-expanded-{int(expanded)}"
    result = output / (name + ".json")
    result.unlink(missing_ok=True)
    result.with_suffix(".log").unlink(missing_ok=True)
    flags = (["--archive"] if archive else []) + (["--verbose"] if verbose else []) + (["--expanded"] if expanded else [])
    command = shlex.join([str(root / "venv/bin/python"), str(output / "terminal_probe.py"), *flags, "--result", str(result)])
    subprocess.run(["tmux", "new-session", "-d", "-s", session, "-x", str(width), "-y", str(height),
                    f"cd {shlex.quote(str(root))} && TERM=xterm-256color HERMES_REDUCED_MOTION=1 {command}"], check=True)
    try:
        deadline = time.monotonic() + 15
        while not result.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        plain = subprocess.check_output(["tmux", "capture-pane", "-p", "-t", session], text=True)
        assert result.exists(), (name, plain)
        ansi = subprocess.check_output(["tmux", "capture-pane", "-e", "-p", "-t", session], text=True)
        (output / (name + ".ansi")).write_text(ansi)
        for line in ['150|    "response": {', '151|      "status": 200,', '152|      "headers": [']:
            assert plain.count(line) == 1, (name, plain)
        assert '"content"' not in plain and '\\n' not in plain, (name, plain)
        print(name, "PASS", flush=True)
    finally:
        subprocess.run(["tmux", "kill-session", "-t", session], check=True)

(output / "environment.json").write_text(json.dumps(dict(
    os=platform.system(), kernel=platform.release(), terminal="xterm-256color",
    tmux=subprocess.check_output(["tmux", "-V"], text=True).strip(),
    base_revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
    skin="built-in defaults; no skin source loaded", reduced_motion=True,
    dispatch="HermesApp; producer call_from_thread; real CLI completion callback",
    cases=16, result="passed",
), indent=2) + "\n")
