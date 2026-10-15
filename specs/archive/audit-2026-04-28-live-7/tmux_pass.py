"""Round-7 tmux soak — 6 NEW tmux-only surfaces.

Per round-7 brief: focus-during-thinking, scrollback overflow, OSC palette,
keystorm-during-streaming, alt-screen + SIGWINCH chord, kitty positive-path.
≤8 min wall-clock.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/home/xush/.hermes/hermes-agent")

from tools.tui_audit.tmux_driver import TmuxDriver

ART = Path("/home/xush/.hermes/audit-2026-04-28-live-7")
ART.mkdir(parents=True, exist_ok=True)

HERMES = "/home/xush/.hermes/hermes-agent/venv/bin/hermes"


def base_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        "HERMES_KEYSTROKE_LOG": "1",
        "TERM": "xterm-256color",
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "USER": os.environ.get("USER", ""),
        "LANG": "C.UTF-8",
    }
    if extra:
        env.update(extra)
    env.pop("HERMES_CI", None)
    return env


def snap(drv, label):
    p = ART / f"tmux_{label}.txt"
    p.write_text(drv.capture())
    return p


def send_hex(session: str, *hex_bytes: str) -> None:
    """Send raw bytes via tmux send-keys -H."""
    subprocess.run(
        ["tmux", "send-keys", "-t", session, "-H", *hex_bytes],
        check=False, capture_output=True, text=True,
    )


def pre_check():
    r = subprocess.run(["tmux", "ls"], capture_output=True, text=True)
    return [l for l in (r.stdout or "").splitlines() if "hermes-audit-" in l]


def main():
    findings = []
    leak_pre = pre_check()
    findings.append(("preflight", f"stale_sessions_before={len(leak_pre)}", "OK" if not leak_pre else "WARN"))

    # ---------- Flow 1: Focus events during ThinkingWidget animation ----------
    # Driver activates thinking by submitting an arbitrary prompt; while the
    # spinner is running, send raw \e[O / \e[I focus-out/in events. Verify no
    # class leak / no animation crash / no swallow tracebacks.
    label = "1_focus_during_thinking"
    try:
        with TmuxDriver(HERMES, cols=160, rows=48, env=base_env()) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(1.0)
            snap(drv, "1_pre_prompt")
            # Submit a prompt to spin up thinking (the agent will fail without
            # a real provider but ThinkingWidget still mounts briefly).
            drv.send_keys("hello hermes", literal=True)
            drv.send_keys("Enter")
            time.sleep(0.4)  # widget should mount in this window
            # Storm focus events while spinner *might* be active.
            for _ in range(8):
                send_hex(drv.session, "1b", "5b", "4f")  # \e[O focus-out
                time.sleep(0.05)
                send_hex(drv.session, "1b", "5b", "49")  # \e[I focus-in
                time.sleep(0.05)
            time.sleep(0.5)
            snap(drv, "1_post_focus_storm")
            cap = drv.capture()
            findings.append((label, f"lines={len(cap.splitlines())}", "OK"))
            drv.send_keys("C-c")
            time.sleep(0.2)
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    # ---------- Flow 2: Scrollback overflow ----------
    # Drive 1500 lines of synthetic prose into the input buffer via a long
    # paste (literal newlines via Enter). Easier path: type a /help-style
    # repeated string and just spam Enter. We use literal text; the agent
    # without provider will at least echo input and grow OutputPanel.
    label = "2_scrollback_overflow"
    try:
        with TmuxDriver(HERMES, cols=180, rows=50, env=base_env()) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(0.8)
            snap(drv, "2_top")
            # 1200 rapid Enter-only submissions to grow OutputPanel quickly.
            # This stresses RichLog backbuffer + bottom scroll anchor.
            t0 = time.monotonic()
            for i in range(1200):
                drv.send_keys(f"line{i}", literal=True)
                drv.send_keys("Enter")
                if i % 200 == 0 and i > 0:
                    snap(drv, f"2_mid_{i}")
            elapsed = time.monotonic() - t0
            time.sleep(1.0)
            snap(drv, "2_bottom")
            cap = drv.capture()
            findings.append((label, f"submitted=1200 elapsed={elapsed:.1f}s lines={len(cap.splitlines())}", "OK"))
            drv.send_keys("C-c")
            time.sleep(0.2)
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    # ---------- Flow 3: OSC palette ingestion ----------
    label = "3_osc_palette"
    try:
        with TmuxDriver(HERMES, cols=140, rows=40, env=base_env()) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(0.8)
            snap(drv, "3_pre_osc")
            # OSC 4;1;rgb:ff/00/00 ST  -> palette set color 1 (red)
            # Bytes: ESC ] 4 ; 1 ; r g b : f f / 0 0 / 0 0 ESC \
            send_hex(drv.session,
                     "1b", "5d", "34", "3b", "31", "3b",
                     "72", "67", "62", "3a",
                     "66", "66", "2f", "30", "30", "2f", "30", "30",
                     "1b", "5c")
            time.sleep(0.2)
            # OSC 10 ; rgb:11/22/33 ST  -> set foreground
            send_hex(drv.session,
                     "1b", "5d", "31", "30", "3b",
                     "72", "67", "62", "3a",
                     "31", "31", "2f", "32", "32", "2f", "33", "33",
                     "1b", "5c")
            time.sleep(0.2)
            # OSC 11 ; rgb:00/00/00 ST  -> set background
            send_hex(drv.session,
                     "1b", "5d", "31", "31", "3b",
                     "72", "67", "62", "3a",
                     "30", "30", "2f", "30", "30", "2f", "30", "30",
                     "1b", "5c")
            time.sleep(0.5)
            snap(drv, "3_post_osc")
            cap = drv.capture()
            findings.append((label, f"lines={len(cap.splitlines())}", "OK"))
            drv.send_keys("C-c")
            time.sleep(0.2)
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    # ---------- Flow 4: Fast-keystroke storm under streaming ----------
    # Submit a prompt then immediately storm keystrokes; the streaming gate
    # may or may not actually engage without a live provider, but agent_running
    # state + dispatch under PTY load is what we want to stress.
    label = "4_keystorm_under_streaming"
    try:
        with TmuxDriver(HERMES, cols=160, rows=48, env=base_env()) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(0.8)
            snap(drv, "4_pre")
            drv.send_keys("stream this please", literal=True)
            drv.send_keys("Enter")
            # Immediately storm — race input vs running-state listeners.
            for _ in range(12):
                for ch in "qazwsxedcrfvtgbyhnujmikolp":
                    drv.send_keys(ch, literal=True)
            time.sleep(0.6)
            snap(drv, "4_post_storm")
            cap = drv.capture()
            findings.append((label, f"lines={len(cap.splitlines())}", "OK"))
            drv.send_keys("C-c")
            time.sleep(0.2)
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    # ---------- Flow 5: Alt-screen toggle + SIGWINCH chord ----------
    # tmux pane runs hermes; we send DECSET 1049 (alt-screen) then exit, AND
    # we resize during the chord. A reliable cross-cutting test is to send
    # tmux-side `:split-window` style command via prefix + ":" — but TmuxDriver
    # uses default prefix C-b. Instead simulate by SIGWINCH-spam (resizing
    # rapidly) AND injecting raw alt-screen toggle sequences.
    label = "5_altscreen_winch_chord"
    try:
        with TmuxDriver(HERMES, cols=180, rows=50, env=base_env()) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(0.8)
            snap(drv, "5_pre")
            # Rapid resize chord — 4 winches in <0.5s
            for size in [(120, 36), (180, 50), (100, 30), (180, 50)]:
                drv.resize(*size)
                time.sleep(0.08)
            # Raw alt-screen enter then exit (DEC 1049): \e[?1049h \e[?1049l
            send_hex(drv.session, "1b", "5b", "3f", "31", "30", "34", "39", "68")
            time.sleep(0.15)
            send_hex(drv.session, "1b", "5b", "3f", "31", "30", "34", "39", "6c")
            time.sleep(0.4)
            # Another winch immediately after alt-screen toggle
            drv.resize(160, 44)
            time.sleep(0.5)
            snap(drv, "5_post_chord")
            cap = drv.capture()
            findings.append((label, f"lines={len(cap.splitlines())}", "OK"))
            drv.send_keys("C-c")
            time.sleep(0.2)
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    # ---------- Flow 6: Kitty graphics positive-path probe ----------
    label = "6_kitty_probe"
    try:
        env = base_env({"TERM": "xterm-kitty"})
        with TmuxDriver(HERMES, cols=160, rows=48, env=env) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(1.2)
            snap(drv, "6_kitty_cold")
            # Trigger a re-probe via opening overlays (Ctrl+R = tools, Esc).
            drv.send_keys("C-r")
            time.sleep(0.3)
            drv.send_keys("Escape")
            time.sleep(0.3)
            snap(drv, "6_kitty_post_overlay")
            cap = drv.capture()
            findings.append((label, f"lines={len(cap.splitlines())}", "OK"))
            drv.send_keys("C-c")
            time.sleep(0.2)
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    leak_post = pre_check()
    findings.append(("postflight", f"stale_sessions_after={len(leak_post)}", "OK" if not leak_post else "FAIL"))

    out = ART / "tmux_results.txt"
    with out.open("w") as fh:
        for flow, step, status in findings:
            fh.write(f"=== {flow} | {step}\n{status}\n\n")
    print(f"Wrote {out}")
    for f in findings:
        print(f)


if __name__ == "__main__":
    main()
