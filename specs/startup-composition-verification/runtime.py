"""Repeat the unchanged startup terminal gate with the public launcher and no hooks."""
import gzip
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import tempfile
import time
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
spec = importlib.util.spec_from_file_location("startup_profile_owner", ROOT / "specs/startup-tte-performance-verification/run.py")
profile_owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profile_owner)


def command(args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def trial(scratch, version, sequence, state, cache):
    label = f"runtime-{version}-{sequence}-{state}"
    home = scratch / label
    home.mkdir()
    (home / "config.yaml").write_text(profile_owner.CONFIG)
    clean = {k: v for k, v in os.environ.items()
             if not k.startswith(("HERMES_", "OPENAI_", "ANTHROPIC_", "PYTHON", "STARTUP_", "STP_"))
             and not any(x in k for x in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CREDENTIAL"))}
    fixture = dict(HERMES_HOME=str(home), XDG_CACHE_HOME=str(cache), TERM="xterm-256color",
                   COLORTERM="truecolor", HERMES_CLIPBOARD="0", HERMES_REDUCED_MOTION="",
                   HERMES_TTE_NO_CACHE="0", OPENAI_API_KEY="synthetic-probe-key",
                   OPENAI_BASE_URL="http://127.0.0.1:9/v1",
                   PYTHONPATH="/tmp/hermes-stt-tte-0140" if version == "0.14.0" else "")
    clean.update(fixture)
    metadata_code = """import importlib.metadata,json,textual,terminaltexteffects
print(json.dumps({name:{'version':importlib.metadata.version(name),'path':module.__file__}
for name,module in [('textual',textual),('terminaltexteffects',terminaltexteffects)]}))"""
    # Resolve the exact launch environment separately; the timed child has no hooks.
    environment = json.loads(command([str(ROOT / "venv/bin/python"), "-c", metadata_code],
                                     env=clean, capture_output=True).stdout)
    assert environment["terminaltexteffects"]["version"] == version
    socket = f"startup-acceptance-{os.getpid()}"
    launch = "cd " + shlex.quote(str(ROOT)) + " && exec " + shlex.join([
        "env", *[k + "=" + v for k, v in fixture.items()],
        str(Path.home() / ".local/bin/hermes"), "chat", "--provider", "custom", "--model", "synthetic-model"])
    captures = []
    pid = None
    began = time.monotonic()
    utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    try:
        command(["tmux", "-L", socket, "new-session", "-d", "-s", "startup", "-x", "140", "-y", "45", launch], env=clean)
        pid = int(command(["tmux", "-L", socket, "display-message", "-p", "-t", "startup", "#{pane_pid}"], capture_output=True).stdout)
        while time.monotonic() - began < 14:
            capture = command(["tmux", "-L", socket, "capture-pane", "-e", "-p", "-t", "startup"], capture_output=True).stdout
            captures.append({"offset": time.monotonic() - began, "ansi": capture})
            time.sleep(.1)
        log = (home / "logs/agent.log").read_text()
        log = "\n".join(line for line in log.splitlines() if any(
            tag in line for tag in ("TTE:", "PLAY-TTE:", "PRELAUNCH:", "tte_runner:")))
        done = re.findall(r"TTE: playback done frames=(\d+) elapsed=([\d.]+)s fps=(\d+) stop=(\w+)", log)
        white = [i for i, c in enumerate(captures) if re.search(
            r"\x1b\[(?:\d+;)*38;2;255;255;255(?:;\d+)*m█", c["ansi"])]
        files = [str(p.relative_to(cache)) for p in cache.rglob("*") if p.is_file()]
        result = dict(label=label, utc=utc, environment=environment, metadata_scope="Separate interpreter with the same launch environment; no child import hook.",
                      completion=done, white_redraw_captures=white, cache_files=files,
                      hero_cache_hit="TTE: cache hit effect=" in log,
                      logo_cache_hit="Logo TTE: cache hit key=" in log,
                      captures=len(captures), log=log)
        result["passed"] = (len(done) == 1 and 5.5 <= float(done[0][1]) <= 6.5
                            and done[0][3] == ("exhausted" if state == "first" else "cache")
                            and not re.search(r"TTE: effect=.*stopped by", log) and bool(white)
                            and (state == "first" or result["hero_cache_hit"]))
        def redact(text):
            for source, target in ((str(ROOT), "<repo>"), (str(scratch), "<scratch>"), (str(Path.home()), "<home>")):
                text = text.replace(source, target)
            return text
        with gzip.open(HERE / (label + "-captures.json.gz"), "wt") as handle:
            handle.write(redact(json.dumps(captures)))
        result = json.loads(redact(json.dumps(result)))
        print(json.dumps({k: result[k] for k in ("label", "completion", "hero_cache_hit", "logo_cache_hit", "passed")}), flush=True)
        return result
    finally:
        if pid is not None:
            try:
                command(["tmux", "-L", socket, "kill-server"], capture_output=True)
            finally:
                try:
                    os.kill(pid, signal.SIGTERM)
                except ProcessLookupError:
                    # The recorded pane process already exited with its own server.
                    pass


if __name__ == "__main__":
    scratch = Path(tempfile.mkdtemp(prefix="startup-acceptance-"))
    results = []
    for version in ("0.14.0", "0.14.2"):
        for sequence in range(1, 4):
            cache = scratch / f"{version}-{sequence}-cache"
            for state in ("first", "second"):
                results.append(trial(scratch, version, sequence, state, cache))
                (HERE / "runtime.json").write_text(json.dumps(results, indent=2) + "\n")
