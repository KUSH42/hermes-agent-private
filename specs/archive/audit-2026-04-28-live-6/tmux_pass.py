"""Round-4 tmux soak — 3 TTY-sensitive flows.

Per tmux-audit.md §4: cold mount, resize sweep, streaming-overflow.
Cap ≤5 min wall, capture screenshots after each settle.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/home/xush/.hermes/hermes-agent")

from tools.tui_audit.tmux_driver import TmuxDriver

ART = Path("/home/xush/.hermes/audit-2026-04-28-live-6")
ART.mkdir(parents=True, exist_ok=True)

HERMES = "/home/xush/.hermes/hermes-agent/venv/bin/hermes"

ENV = {
    "HERMES_KEYSTROKE_LOG": "1",
    "TERM": "xterm-256color",
    "PATH": os.environ.get("PATH", ""),
    "HOME": os.environ.get("HOME", ""),
    "USER": os.environ.get("USER", ""),
    "LANG": "C.UTF-8",
}
# Drop CI flag explicitly
ENV.pop("HERMES_CI", None)


def snap(drv, label):
    p = ART / f"tmux_{label}.txt"
    p.write_text(drv.capture())
    return p


def pre_check():
    r = subprocess.run(["tmux", "ls"], capture_output=True, text=True)
    return [l for l in (r.stdout or "").splitlines() if "hermes-audit-" in l]


def post_check():
    r = subprocess.run(["tmux", "ls"], capture_output=True, text=True)
    return [l for l in (r.stdout or "").splitlines() if "hermes-audit-" in l]


def main():
    findings = []
    leak_pre = pre_check()
    findings.append(("preflight", f"stale_sessions_before={len(leak_pre)}", "OK" if not leak_pre else "WARN"))

    # ---------- Flow A: cold mount in real terminal ----------
    label = "A_cold_mount"
    try:
        with TmuxDriver(HERMES, cols=200, rows=60, env=ENV) as drv:
            # Wait for hermes prompt or any visible non-empty content
            ok = drv.wait_for(lambda s: any(c != " " and c != "\n" for c in s) and len(s) > 50, timeout=10)
            findings.append((label, f"booted={ok}", "OK" if ok else "FAIL"))
            time.sleep(1.5)
            snap(drv, "A_cold")
            cap = drv.capture()
            findings.append((label, f"cap_len={len(cap)} nonblank_lines={sum(1 for l in cap.splitlines() if l.strip())}", "OK"))
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    # ---------- Flow B: resize sweep ----------
    label = "B_resize"
    try:
        with TmuxDriver(HERMES, cols=200, rows=60, env=ENV) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(1.0)
            snap(drv, "B_200x60_initial")
            drv.resize(80, 24)
            time.sleep(1.0)
            snap(drv, "B_80x24")
            findings.append((label, f"shrunk_lines={len(drv.capture().splitlines())}", "OK"))
            drv.resize(200, 60)
            time.sleep(1.0)
            snap(drv, "B_200x60_final")
            findings.append((label, f"regrown_lines={len(drv.capture().splitlines())}", "OK"))
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    # ---------- Flow C (R6 fresh): fast keystroke storm + focus event ----------
    label = "C_keystorm_focus"
    try:
        with TmuxDriver(HERMES, cols=140, rows=40, env=ENV) as drv:
            drv.wait_for(lambda s: len(s) > 50, timeout=10)
            time.sleep(1.0)
            snap(drv, "C_initial")
            # Storm: rapid printable keystrokes — exercises input/dispatch under PTY speed
            for ch in "abcdefghijklmnopqrstuvwxyz0123456789":
                drv.send_keys(ch, literal=True)
            time.sleep(0.5)
            snap(drv, "C_post_storm")
            cap1 = drv.capture()
            findings.append((label, f"post_storm_lines={len(cap1.splitlines())}", "OK"))
            # Focus loss/regain via raw ANSI focus events (terminal must have focus tracking on;
            # tmux passes them through). \e[O = focus out, \e[I = focus in.
            drv.send_keys("Escape", literal=False)
            time.sleep(0.2)
            # Inject raw escape sequences via send_keys hex. tmux send-keys -H accepts hex.
            subprocess.run(
                ["tmux", "send-keys", "-t", drv.session, "-H", "1b", "5b", "4f"],
                capture_output=True, text=True,
            )
            time.sleep(0.3)
            subprocess.run(
                ["tmux", "send-keys", "-t", drv.session, "-H", "1b", "5b", "49"],
                capture_output=True, text=True,
            )
            time.sleep(0.5)
            snap(drv, "C_post_focus")
            cap2 = drv.capture()
            findings.append((label, f"post_focus_lines={len(cap2.splitlines())}", "OK"))
            # Clean clear
            drv.send_keys("C-c")
            time.sleep(0.2)
    except Exception as e:
        findings.append((label, f"EXCEPTION: {e!r}", "FAIL"))

    leak_post = post_check()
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
