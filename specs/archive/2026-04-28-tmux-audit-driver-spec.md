# TUI Audit — Real-Terminal tmux Driver

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Round-2 live-audit retrospective gap — Pilot harness misses TTY-side behavior (resize, focus, kitty/sixel probes, real ANSI). Round-3 audit running concurrently surfaces the same limitation.
**Test file:** none (audit tooling, not production code). Driver lives under `tools/tui_audit/tmux_driver.py`; smoke check via `tools/tui_audit/test_tmux_smoke.py` (manual, not part of `tests/tui/`).
**Estimated tests:** 0 (smoke harness, not a test target)

---

## Summary

Add a tmux-based driver as a **complement** to the existing Pilot audit harness. Pilot stays the fast-path for unit-style live audits (~6 min, ~200K tokens). The tmux driver runs one slow "soak" pass per audit cycle through a real PTY: catches resize/focus/TTY-probe/ANSI-render bugs that Pilot's headless screen-buffer can't observe.

The two harnesses share one input source — the keystroke JSONL recorder (KL-1..KL-7, commit db31b6c29). The same flow is replayable against either driver. Divergence between the two runs is the signal: a finding the Pilot pass missed and the tmux pass caught is a TTY-only bug worth investigating.

Out of scope: replacing Pilot, adding tmux to CI, automating the visual diff. This is a manual investigative tool the audit agent invokes when Pilot's confidence ceiling has been reached.

---

## TM-1 — Driver script

### Problem

No way to drive `hermes` end-to-end through a real PTY from an audit subagent. The agent currently has only Pilot, which:

- Runs `App.run_test()` headless — no `os.isatty()`, no real resize, no terminal-response probes.
- Cannot exercise `kitty_graphics` / `_sixel_probe` / `_apc_probe` paths beyond their early-return TTY-unavailable branches.
- Provides a virtual screen buffer, not the real ANSI byte stream — render bugs that only appear when sequences interleave at PTY speed are invisible.

The round-2 R2-H1 leak (`auto 87%` → `_parse_rgb` crash) was caught only because Pilot happened to fire the animation tick. A different CSS-driven path could still hide.

### Fix

Add `tools/tui_audit/tmux_driver.py` — a thin Python wrapper around `tmux` shell-outs. It:

1. Spawns a fresh detached tmux session running `hermes` (or a configurable command) in a single window.
2. Exposes `send_keys(keys: str, *, literal: bool = False)` mapping to `tmux send-keys [-l] <session> <keys>`.
3. Exposes `capture() -> str` mapping to `tmux capture-pane -p -t <session>`. Captured size equals the session size set at spawn or last `resize()` call.
4. Exposes `resize(cols: int, rows: int)` mapping to `tmux resize-window -x <cols> -y <rows>`.
5. Exposes `wait_for(predicate: Callable[[str], bool], timeout: float = 5.0, interval: float = 0.1)` — poll `capture()` until `predicate` returns true or timeout.
6. Cleans up on `__exit__` via `tmux kill-session`.

```python
# tools/tui_audit/tmux_driver.py
"""Real-PTY driver for live audits. Complement to Pilot; not for tests/tui/."""
from __future__ import annotations
import os
import shutil
import subprocess
import time
import uuid
from typing import Callable

class TmuxDriver:
    def __init__(self, command: str, *, cols: int = 200, rows: int = 60,
                 env: dict[str, str] | None = None) -> None:
        self.session = f"hermes-audit-{uuid.uuid4().hex[:8]}"
        self.command = command
        self._env = {**os.environ, **(env or {})}
        self._spawn(cols, rows)

    def _spawn(self, cols: int, rows: int) -> None:
        if not shutil.which("tmux"):
            raise RuntimeError("tmux not found on PATH; install tmux ≥ 3.0")
        # -d detached; -x/-y initial size; -s session name; bash -lc to inherit shell init.
        subprocess.run(
            ["tmux", "new-session", "-d", "-s", self.session,
             "-x", str(cols), "-y", str(rows),
             "bash", "-lc", self.command],
            check=True, env=self._env,
        )

    def send_keys(self, keys: str, *, literal: bool = False) -> None:
        args = ["tmux", "send-keys", "-t", self.session]
        if literal:
            args.append("-l")
        args.append(keys)
        subprocess.run(args, check=True)

    def capture(self) -> str:
        out = subprocess.run(
            ["tmux", "capture-pane", "-p", "-t", self.session],
            check=True, capture_output=True, text=True,
        )
        return out.stdout

    def resize(self, cols: int, rows: int) -> None:
        subprocess.run(
            ["tmux", "resize-window", "-t", self.session,
             "-x", str(cols), "-y", str(rows)],
            check=True,
        )

    def wait_for(self, predicate: Callable[[str], bool],
                 timeout: float = 5.0, interval: float = 0.1) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate(self.capture()):
                return True
            time.sleep(interval)
        return False

    def __enter__(self) -> "TmuxDriver":
        return self

    def __exit__(self, *_) -> None:
        subprocess.run(
            ["tmux", "kill-session", "-t", self.session],
            check=False,  # already-killed sessions are fine
        )
```

**Pre-reqs**: tmux ≥ 3.0 on PATH (verify with `tmux -V`). Driver fails loudly if absent.

**Env passthrough**: `_env` lets the audit set `HERMES_KEYSTROKE_LOG=1` and `TERM=xterm-kitty` (or `xterm-256color`) to exercise the real terminal-detection path. **Do not set `HERMES_CI=1`** — that suppresses the keystroke recorder.

### Behavior table

| Pilot | tmux | What each catches |
|-------|------|-------------------|
| Headless screen buffer | Real PTY | tmux: kitty/sixel/APC probe responses, OSC color queries, real `os.isatty()` |
| Synthetic resize via `pilot.resize_terminal()` | `tmux resize-window` triggers real SIGWINCH | tmux: resize-handler races, layout reflow under real signal delivery |
| Per-step ~5 ms | Per-step ~50–200 ms | Pilot: cheap iteration; tmux: catches timing races Pilot collapses |
| Widget tree assertions (`pilot.app.query_one(...)`) | Cell-grid assertions (`"foo" in capture()`) | Pilot: structural; tmux: visual/render |
| No PTY-side ANSI parsing | Real terminal interprets ANSI | tmux: render bugs that only show when sequences interleave at byte speed |
| Keystroke JSONL records keys | Keystroke JSONL records keys | Same input artifact across both — replay parity check |

### Tests (0)

No automated tests. The driver itself is too I/O-bound and tmux-version-dependent to test reliably in CI. A manual smoke check at `tools/tui_audit/test_tmux_smoke.py` (not under `tests/`):

```python
from tools.tui_audit.tmux_driver import TmuxDriver

class TestTmuxSmoke:
    def test_basic_capture_and_cleanup(self):
        """Spawn, capture output, verify, kill. Assert no stale session after exit."""
        import subprocess
        with TmuxDriver("bash -c 'echo HELLO; sleep 60'") as d:
            result = d.wait_for(lambda s: "HELLO" in s, timeout=2.0)
            assert result, "capture() did not contain 'HELLO' within 2s"
            assert "HELLO" in d.capture()
        # session must be gone after __exit__
        ls = subprocess.run(["tmux", "ls"], capture_output=True, text=True)
        assert "hermes-audit-" not in ls.stdout, "stale session after __exit__"
```

Run manually before each audit cycle: `python3 tools/tui_audit/test_tmux_smoke.py`.

---

## TM-2 — Audit-agent procedure

### Problem

The `live-audit.md` reference assumes Pilot. An agent told "do a live audit" has no path to invoke the tmux driver, no guidance on which flows are TTY-only worth running, and no rubric for divergence triage.

### Fix

Add `tools/tui_audit/README.md` and `~/.claude/skills/tui-development/references/tmux-audit.md`. The reference file must contain the following sections (verbatim headings, content as bullet lists):

```markdown
# Real-PTY tmux Audit Reference

## When to use
- Run at most one tmux pass per audit cycle, after the Pilot pass produces its findings list.
- Never use as the only pass — Pilot is faster and has structural assertions tmux can't replicate.
- Trigger when Pilot's confidence ceiling is reached (e.g. kitty/sixel/ANSI-render findings are suspected).

## TTY-only flows worth a tmux pass
- **Cold mount**: spawn hermes in a real terminal. Catches kitty/sixel probe paths, OSC color queries, `_refresh_colors` reading real terminal-reported palette vs the `auto 87%` synthetic default.
- **Resize sequence**: 200×60 → 80×24 → 200×60. Catches reflow races and layout recalculation under real SIGWINCH delivery.
- **Focus loss/regain**: send `\e[I` (focus in) and `\e[O` (focus out). Catches focus-event handlers that only activate on real TTY focus events.
- **Long streaming output**: generate output that overflows the scrollback buffer. Catches scroll-region bugs Pilot's bounded buffer hides.

## Divergence rubric
- Finding present in tmux capture but not Pilot widget tree → TTY/render bug.
- Finding present in Pilot widget tree but not tmux capture → Pilot synthetic-state bug.
- Finding in both → real logic-layer bug.
- **Caveat**: keystroke JSONL records app-level keys only (KL-7 partial). A flow passing both drivers may still hide deep-component bugs. Do not claim "tmux validates Pilot."

## Cost ceiling
- ≤ 3 flows / ≤ 5 minutes wall-clock per audit cycle.
- If the pass grows beyond that, split into a separate spec with its own budget.

## Cleanup rules
- Every `TmuxDriver` use must be in a `with` block — stale sessions accumulate.
- Run `tmux ls` before and after each audit pass to verify clean shutdown.
- Emergency nuke if sessions leak: `tmux kill-server`.

## Usage example
~~~~python
from tools.tui_audit.tmux_driver import TmuxDriver

with TmuxDriver("hermes", env={"HERMES_KEYSTROKE_LOG": "1", "TERM": "xterm-kitty"}) as d:
    d.wait_for(lambda s: "hermes>" in s, timeout=10.0)
    d.send_keys("hello world", literal=True)
    d.send_keys("Enter")
    d.wait_for(lambda s: "response" in s.lower(), timeout=30.0)
    print(d.capture())
~~~~
```

`tools/tui_audit/README.md` must contain: (1) one-paragraph summary, (2) link to `references/tmux-audit.md`, (3) `python3 tools/tui_audit/test_tmux_smoke.py` invocation line.

---

## Implementation order

1. **TM-1 first** — driver is the load-bearing piece. Land standalone, smoke-check manually. No dependents.
2. **TM-2 second** — reference + skill docs land after the driver works. Cite real `TmuxDriver` examples.

Both can land in one commit titled `tools(tui_audit): tmux driver for real-PTY audits` since they're disjoint files (`tools/tui_audit/*` + `~/.claude/skills/tui-development/references/tmux-audit.md`).

---

## Out of scope

- Adding tmux to CI / pre-commit. The driver is investigative, not regression. CI keeps Pilot.
- Visual-diff automation (capture → image → ssim). Tempting, fragile, and the keystroke JSONL replay-parity check covers most of the value.
- pyte/pexpect alternative drivers. tmux is the simplest real-PTY option already on every dev box; a second driver would dilute the procedure without adding coverage tmux misses.
- Replacing Pilot. Pilot stays the primary harness; tmux is for the cases Pilot can't reach.

## Risk

- **tmux version drift**: `resize-window` flag syntax changed in tmux 3.0. Driver pins behavior to ≥ 3.0; document in driver docstring; smoke check catches missing binary.
- **Stale session leak**: a crashed agent leaves a `hermes-audit-*` session around. Mitigation: `__exit__` kills with `check=False`; the smoke harness logs `tmux ls` before/after; periodic `tmux kill-server` is a safe nuke.
- **Keystroke log false-positive parity**: the JSONL records app-level keys, not all in-widget events (KL-7 partial). A flow that passes both drivers may still hide a deep-component bug. Document this caveat in the reference; don't claim "tmux validates Pilot."
- **Probable cost overrun**: tmux pass at 50–200 ms/step versus Pilot's 5 ms/step means a 9-flow audit takes 30+ minutes if naively ported. Cost ceiling in TM-2 (≤ 3 flows / ≤ 5 min) keeps it bounded.

## Cross-references

- Pilot audit guide: `~/.claude/skills/tui-development/references/live-audit.md`
- Keystroke recorder: memory entry `project_keystroke_log_step6a.md`; commit `db31b6c29`
- Round-1/2 findings (Pilot-only): `~/.hermes/2026-04-28-live-audit-findings.md`, `~/.hermes/2026-04-28-live-audit-findings-r2.md`

## Frame impact

None. Tooling addition under `tools/`, not `hermes_cli/`. No `docs/concept.md` clauses touched. Frame-frozen-safe (active freeze 2026-04-27 → 2026-05-11).
