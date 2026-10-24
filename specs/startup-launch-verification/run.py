"""Record isolated public-dispatch startup trials in a 140 by 45 PTY.

Run with pyte==0.8.2 in the harness environment; the child uses Hermes' venv.
"""
import argparse
from datetime import datetime, timezone
import errno
import fcntl
import gzip
import json
import os
from pathlib import Path
import pty
import selectors
import shutil
import signal
import struct
import subprocess
import tempfile
import termios
import time

import pyte


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def run(label, mode, kind, cache, tte, output, capture_inputs=False, candidate=False):
    # Reuse the existing synthetic profile contract without copying its defaults.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "stp_runner", ROOT / "specs/startup-tte-performance-verification/run.py")
    stp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stp)
    home = Path(tempfile.mkdtemp(prefix="startup-profile-"))
    (home / "config.yaml").write_text(stp.CONFIG)
    clean = {k: v for k, v in os.environ.items()
             if not k.startswith(("HERMES_", "OPENAI_", "ANTHROPIC_", "PYTHON"))
             and not any(x in k for x in ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CREDENTIAL"))}
    clean.update(HERMES_HOME=str(home), XDG_CACHE_HOME=str(cache), TERM="xterm-256color",
                 COLORTERM="truecolor", HERMES_CLIPBOARD="0", HERMES_REDUCED_MOTION="",
                 HERMES_TTE_NO_CACHE="0", OPENAI_API_KEY="synthetic-probe-key",
                 OPENAI_BASE_URL="http://127.0.0.1:9/v1")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 45, 140, 0, 0))
    read_fd, write_fd = os.pipe()
    os.set_blocking(read_fd, False)
    os.set_blocking(master, False)
    clean.update(STARTUP_MARKER_FD=str(write_fd), STARTUP_OBSERVATION=mode,
                 PYTHONPATH=os.pathsep.join([str(HERE), str(tte), str(ROOT)]))
    capture_path = output.resolve() / (label + "-frames.json.gz")
    if capture_inputs:
        clean["STARTUP_CAPTURE_PATH"] = str(capture_path)
    if candidate:
        clean["STARTUP_CANDIDATE"] = "1"
    argv = [str(Path.home() / ".local/bin/hermes"), "chat", "--provider", "custom", "--model", "synthetic-model"]
    sample_path = output / (label + "-samples.json")
    if mode == "sampled":
        sampler = subprocess.check_output(
            ["uv", "tool", "run", "--from", "py-spy==0.4.1", "which", "py-spy"],
            text=True).strip()
        argv = [sampler, "record",
                "--format", "speedscope", "--idle", "--threads", "--rate", "100",
                "--output", str(sample_path), "--", *argv]
    began = time.monotonic()
    metadata = {"utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "label": label, "mode": mode, "kind": kind, "size": [140, 45],
                "cache_lineage": cache.name,
                "cache_before": [str(x.relative_to(cache)) for x in cache.rglob("*") if x.is_file()],
                "clock_handshake": "Child monotonic markers and parent receipt use the same host clock.",
                "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()}
    process = subprocess.Popen(argv, cwd=ROOT, env=clean, stdin=slave, stdout=slave,
                               stderr=slave, pass_fds=(write_fd,), start_new_session=True)
    os.close(slave)
    os.close(write_fd)
    selector = selectors.DefaultSelector()
    selector.register(master, selectors.EVENT_READ, "pty")
    selector.register(read_fd, selectors.EVENT_READ, "marker")
    screen = pyte.Screen(140, 45)
    stream = pyte.ByteStream(screen)
    events, markers, pending = [], [], b""
    milestones = {}
    raw = b""
    sent = False
    cleared = False
    complete_at = None
    observation_end = None
    metadata_requested = None
    log = ""
    snapshots = []
    try:
        while time.monotonic() - began < 30:
            for key, _ in selector.select(.025):
                try:
                    data = os.read(key.fd, 262144)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        # Linux PTYs report EIO when the slave closes.
                        selector.unregister(key.fd)
                        continue
                    raise
                if not data:
                    selector.unregister(key.fd)
                    continue
                received = time.monotonic() - began
                if key.data == "marker":
                    pending += data
                    while b"\n" in pending:
                        row, pending = pending.split(b"\n", 1)
                        marker = json.loads(row)
                        marker["offset"] = marker.pop("time") - began
                        marker["received"] = received
                        markers.append(marker)
                else:
                    raw += data
                    events.append({"offset": received, "end_byte": len(raw), "bytes_hex": data.hex()})
                    stream.feed(data)
                    lines = screen.display
                    if not snapshots or received - snapshots[-1]["offset"] >= .1:
                        snapshots.append({"offset": received, "screen": lines})
                    if "takeover" not in milestones and any(x in raw for x in (b"\x1b[?1049h", b"\x1b[?1047h")):
                        milestones["takeover"] = received
                    # Fixed Hermes fixture: output banner top and both composer rules.
                    if ("paint" not in milestones and lines[9].startswith("╭─")
                            and lines[41].startswith("⚕ Hermes")
                            and lines[43].startswith("─" * 100)):
                        milestones["paint"] = received
                    if observation_end is None and kind == "ready" and "paint" in milestones and not sent:
                        os.write(master, b"startup-ready-check")
                        sent = True
                        milestones["input_sent"] = time.monotonic() - began
                    if sent and "input_ready" not in milestones and any("startup-ready-check" in x for x in lines[35:]):
                        milestones["input_ready"] = received
                        os.write(master, b"\x15")
                    if "input_ready" in milestones and not cleared and not any("startup-ready-check" in x for x in lines[35:]):
                        milestones["input_cleared"] = received
                        cleared = True
            log_path = home / "logs/agent.log"
            if log_path.exists():
                log = log_path.read_text()
            observed = kind == "ready" and cleared
            if kind == "completion" and "TTE: playback done" in log:
                if complete_at is None:
                    complete_at = time.monotonic()
                # Allow the existing cache writers to finish; evidence checks actual files.
                if time.monotonic() - complete_at >= 2:
                    observed = True
            if observed and observation_end is None:
                observation_end = time.monotonic() - began
                child = next(m for m in markers if m["stage"] == "python.entry")
                os.kill(child["pid"], signal.SIGUSR1)
                metadata_requested = time.monotonic()
            final_stage = ("composition.captured" if capture_inputs else
                           "composition.candidate" if candidate else "runtime.snapshot")
            if observation_end is not None and any(m["stage"] == final_stage for m in markers):
                break
            if metadata_requested is not None and time.monotonic() - metadata_requested > 3:
                break
            if process.poll() is not None:
                break
    finally:
        # Signal only this recorder's child process group, including a sampler child.
        try:
            os.killpg(process.pid, signal.SIGINT)
        except ProcessLookupError:
            # The recorded process group already exited.
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            # Stop only this trial when normal interrupt teardown exceeds its limit.
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        # Preserve exit-time version markers after the child flushes atexit hooks.
        while True:
            try:
                data = os.read(read_fd, 262144)
            except BlockingIOError:
                # The nonblocking pipe has no additional exit-time markers.
                break
            if not data:
                break
            pending += data
        for row in pending.splitlines():
            marker = json.loads(row)
            marker["offset"] = marker.pop("time") - began
            marker["received"] = time.monotonic() - began
            markers.append(marker)
        selector.close()
        os.close(master)
        os.close(read_fd)
    replacements = [(str(ROOT), "<repo>"), (str(home), "<profile>"),
                    (str(cache), "<cache>"), (str(Path.home()), "<home>")]

    def redact(value):
        for source, target in replacements:
            value = value.replace(source, target)
        return value

    retained_log = "\n".join(x for x in log.splitlines() if any(
        tag in x for tag in ("TTE:", "PLAY-TTE:", "PRELAUNCH:", "tte_runner:")))
    # Mask paths before hex encoding; preserve byte offsets across chunk boundaries.
    safe_raw = raw
    for source, _ in replacements:
        value = source.encode()
        safe_raw = safe_raw.replace(value, b"_" * len(value))
    offset = 0
    for event in events:
        event["bytes_hex"] = safe_raw[offset:event["end_byte"]].hex()
        offset = event["end_byte"]
    metadata["pty_redaction"] = "Known machine paths use equal-length underscores."
    result = {"metadata": metadata, "milestones": milestones, "markers": markers,
              "observation_end": observation_end,
              "log": retained_log, "events": events, "screens": snapshots,
              "cache_files": [str(x.relative_to(cache)) for x in cache.rglob("*") if x.is_file()],
              "exit_code": process.returncode}
    with gzip.open(output / (label + ".json.gz"), "wt") as handle:
        handle.write(redact(json.dumps(result)))
    if sample_path.exists():
        sample_path.write_text(redact(sample_path.read_text()))
    if capture_inputs and capture_path.exists():
        with gzip.open(capture_path, "rt") as handle:
            captured = handle.read()
        with gzip.open(capture_path, "wt") as handle:
            handle.write(redact(captured))
    print(redact(json.dumps({"label": label, "milestones": milestones,
                      "completion": "TTE: playback done" in log, "markers": len(markers),
                      "runtime": [m for m in markers if m["stage"] in {"python.entry", "runtime.module"}],
                      "samples": sample_path.exists()})), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tte", type=Path, required=True)
    parser.add_argument("--mode", choices=["control", "hooked", "sampled"], default="control")
    parser.add_argument("--kind", choices=["ready", "completion"], default="completion")
    parser.add_argument("--label")
    parser.add_argument("--capture-inputs", action="store_true")
    parser.add_argument("--candidate", action="store_true")
    parser.add_argument("--batch", choices=["baseline", "profiles"])
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "runs")
    args = parser.parse_args()
    if (args.capture_inputs or args.candidate) and (args.mode != "hooked" or args.batch):
        parser.error("Scratch composition checks require one labeled hooked trial.")
    if args.capture_inputs and args.candidate:
        parser.error("Capture reference inputs separately from candidate checks.")
    args.output.mkdir(exist_ok=True, parents=True)
    if args.batch:
        for sequence in range(1, 4):
            modes = ["control", "hooked" if args.batch == "baseline" else "sampled"]
            if sequence % 2 == 0:
                modes.reverse()
            for mode in modes:
                cache = Path(tempfile.mkdtemp(prefix="startup-paired-"))
                if args.batch == "profiles":
                    run(f"profile-{sequence}-{mode}", mode, "completion", cache,
                        args.tte, args.output)
                    continue
                for state in ("first", "second"):
                    run(f"baseline-{sequence}-{mode}-completion-{state}", mode,
                        "completion", cache, args.tte, args.output)
                for state in ("first", "second"):
                    ready_cache = Path(tempfile.mkdtemp(prefix="startup-ready-"))
                    if state == "second":
                        shutil.copytree(cache, ready_cache, dirs_exist_ok=True)
                    run(f"baseline-{sequence}-{mode}-ready-{state}", mode, "ready",
                        ready_cache, args.tte, args.output)
    elif args.label:
        run(args.label, args.mode, args.kind,
            args.cache or Path(tempfile.mkdtemp(prefix="startup-cache-")), args.tte, args.output,
            args.capture_inputs, args.candidate)
    else:
        parser.error("Supply --label for one trial or --batch for the required sequences.")
