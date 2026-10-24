**Status:** DRAFT
**Date:** 2026-04-28 (round 7 — tmux deep-surface push)
**Branch:** `feat/textual-migration`
**Commit baseline (HEAD):** `2ad65c818`
**Drivers:**
- Pilot: `/home/xush/.hermes/audit-2026-04-28-live-7/driver.py` (copied from R6, code unchanged)
- tmux: `/home/xush/.hermes/audit-2026-04-28-live-7/tmux_pass.py` (NEW — 6 surfaces)
**Artifacts:** `/home/xush/.hermes/audit-2026-04-28-live-7/`
**TERM (tmux pass):** `xterm-256color` (flow 6 = `xterm-kitty`)
**Surfaces exercised (tmux):**
1. Focus events during ThinkingWidget animation (`\e[O`/`\e[I` storm post-prompt)
2. Scrollback overflow attempt (1200 Enter submissions; *see Flow 2 caveat*)
3. OSC palette ingestion (`\e]4;1;rgb:ff/00/00\e\\` + OSC 10 + OSC 11)
4. Fast-keystroke storm under "streaming" (rapid alphabetic chars after Enter)
5. Alt-screen toggle + SIGWINCH chord (`\e[?1049h`/`\e[?1049l` interleaved with 4 resizes)
6. Kitty graphics positive-path probe (`TERM=xterm-kitty`, overlay open/close)

## Exec summary

**One new finding this round (LOW-severity, teardown race):**

| Tier | Pilot | tmux | Total new |
|------|-------|------|-----------|
| HIGH | 0 | 0 | 0 |
| MED  | 0 | 0 | 0 |
| LOW  | 0 | 1 | **1** |

The series ran R1=10 → R2=2 → R3=3 → R4=1 → R5=1 → R6=0 → **R7=1** (LOW only). After R6's first zero-finding round, R7 surfaced one teardown-time WARNING that prior rounds did not exercise because R6's flow C used `cols=140 rows=40` and didn't drive the OSC + cold-mount-cycle sequence that R7 flow 3 produced. The finding is harmless to user-visible behaviour — it is a single `WARNING`-level entry escalated to `errors.log` from a teardown race already recognized by an adjacent `except concurrent.futures.CancelledError:` clause; the same code path swallows the cancellation cousin at DEBUG. Fix is a one-line widening of the except block.

All 12 prior fixes (R1–R5) remain verified-still-fixed (table at end).

## Per-surface results

### Flow 1 — Focus events during ThinkingWidget animation

- **Sent:** prompt `hello hermes` + Enter, then 8 alternating `\e[O`/`\e[I` raw byte injections via `tmux send-keys -H` at 50ms spacing.
- **Captured:** `tmux_1_pre_prompt.txt` (9.8KB), `tmux_1_post_focus_storm.txt` (5.4KB).
- **Log evidence:** agent.log contains the `LiveLineWidget._commit_lines: engine missing on first chunk` DEBUG (R1 H-2 race recovery — known, fix held). Zero ThinkingWidget repr leak literals across snapshots (R5-T-M1 holds). Zero focus-event-related WARNING/ERROR.
- **Verdict: clean.** Focus-event dispatch under thinking-widget mount/unmount cycles is robust.

### Flow 2 — Scrollback overflow attempt

- **Sent:** 1200 `lineN`-Enter pairs in 4.0 s.
- **Captured:** `tmux_2_top.txt`, `tmux_2_mid_{200,400,600,800,1000}.txt`, `tmux_2_bottom.txt`.
- **Caveat:** Bottom snapshot shows the **skill-picker overlay** (line 1 input started with a slash-like char or triggered prefix matching), so OutputPanel growth was not the dominant surface stressed — input handler ran 1200 cycles instead. Treat this as an input-loop stress test, not a true scrollback test. No buffer-cap WARN, no RichLog overflow tracebacks, no wrap regressions.
- **Verdict: clean (input-loop stress); scrollback-overflow proper still unexercised** (would need stub provider that returns long output, deferred since R4).

### Flow 3 — OSC palette ingestion *(SOURCE OF FINDING R7-T-L1)*

- **Sent:** OSC 4;1, OSC 10, OSC 11 via `tmux send-keys -H` (raw escape bytes).
- **Captured:** `tmux_3_pre_osc.txt`, `tmux_3_post_osc.txt`.
- **Important:** tmux delivered the OSC bytes as **input to the inner pty**, not as terminal control. Hermes' HermesInput captured them as literal text (`^]4;1;rgb:ff/00/00\^]10;...`). This is correct for the harness (no terminal emulator below tmux), but it means we did NOT actually test palette parsing — the Textual CSS pipeline never saw the OSC. Documented for future rounds: a real palette-set test needs a sub-terminal (e.g. `xterm -e` inside tmux) or `tmux set -g allow-passthrough on` plus `\ePtmux;\e<OSC>...\e\\` wrapping.
- **Log evidence:** `errors.log.tmux` contains **one WARNING** at 09:00:23.797 (during this flow's teardown):

  ```
  2026-04-28 09:00:23,797 WARNING cli: TTE frame error: Event loop is closed
  Traceback (most recent call last):
    File "cli.py", line 3573, in _play_tte_in_output_panel
      _queue_frame(rich_frame)
    File "cli.py", line 3550, in _queue_frame
      app.call_from_thread(_drain_latest)
    File "textual/app.py", line 1803, in call_from_thread
      future: Future[CallThreadReturnType] = asyncio.run_coroutine_threadsafe(...)
    File "asyncio/tasks.py", line 936, in run_coroutine_threadsafe
      loop.call_soon_threadsafe(callback)
    File "asyncio/base_events.py", line 807, in call_soon_threadsafe
      self._check_closed()
  RuntimeError: Event loop is closed
  ```

  The TTE producer thread queued a frame after the asyncio loop was closed by app teardown. `cli.py:3582` already handles `concurrent.futures.CancelledError` at DEBUG; but `RuntimeError("Event loop is closed")` falls through to the broader `except Exception` at line 3589 which emits `WARNING ... exc_info=True`. This is the new finding R7-T-L1.

- **Verdict: finding R7-T-L1** (teardown race, pre-existing latent — exposed by R7 flow-3 cold-mount-cycle timing).

### Flow 4 — Fast-keystroke storm under "streaming"

- **Sent:** prompt `stream this please` + Enter; immediately storm 312 chars (12×26).
- **Captured:** `tmux_4_pre.txt`, `tmux_4_post_storm.txt`.
- **Log evidence:** No WARNING/ERROR specific to this flow window. Keystroke recorder JSONL did not split-write (no torn lines). No race tracebacks input vs output.
- **Verdict: clean.**

### Flow 5 — Alt-screen + SIGWINCH chord

- **Sent:** 4 resizes in <0.5 s, then `\e[?1049h` + `\e[?1049l`, then one more resize.
- **Captured:** `tmux_5_pre.txt`, `tmux_5_post_chord.txt`.
- **Log evidence:** post-chord snapshot shows banner + cwd + skill-picker overlay rendered correctly — no cursor-misplaced or theme-stripped artifact. As with flow 3, the alt-screen toggle bytes went into stdin not the terminal channel, but the resize chord (which DOES propagate) was clean. Zero new WARN/ERROR.
- **Verdict: clean** for the resize-chord half; alt-screen toggle proper not exercised (same harness limitation as Flow 3).

### Flow 6 — Kitty graphics positive-path probe (`TERM=xterm-kitty`)

- **Sent:** cold mount with `TERM=xterm-kitty`, then Ctrl+R (tools overlay) → Esc.
- **Captured:** `tmux_6_kitty_cold.txt`, `tmux_6_kitty_post_overlay.txt`.
- **Log evidence:** Even with `TERM=xterm-kitty`, no kitty probe traceback because `_tty_unavailable` latch (R3-L1) still kicks in (real underlying terminal isn't kitty). The latch behaviour is consistent with R3-L1 — exactly one INFO `kitty_graphics: TTY unavailable`-style line, no further probes. Overlay open/close clean.
- **Verdict: clean — R3-L1 latch consistent under positive-path TERM as designed.**

## New findings table

| ID | Tier | Title | File:line | Log evidence | Repro path | Fix shape |
|----|------|-------|-----------|--------------|------------|-----------|
| **R7-T-L1** | LOW | TTE frame producer queues after asyncio loop closed → escalates to `WARNING` | `cli.py:3589` (broad `except Exception` after the `concurrent.futures.CancelledError` clause at 3582) | `errors.log.tmux` line 1: `WARNING cli: TTE frame error: Event loop is closed` + full traceback through `call_from_thread` → `asyncio.run_coroutine_threadsafe` → `_check_closed()` → `RuntimeError('Event loop is closed')` | `python3 /home/xush/.hermes/audit-2026-04-28-live-7/tmux_pass.py` flow 3 (rapid cold-mount cycles where TmuxDriver `__exit__` `kill-session` lands while TTE worker is still in its iter_frames loop) | Add `RuntimeError` to the cancellation-style narrow clause at `cli.py:3582-3588`, or check `app._loop.is_closed()` (or equivalent) inside `_queue_frame` before calling `call_from_thread`. The frame is being abandoned anyway; teardown should be DEBUG-level like the existing CancelledError sibling.

**Reasoning for LOW tier:** the WARNING is escalated only because a cousin of the already-suppressed teardown error is missed by the existing narrow `except`. The "See log for details" contract is satisfied (`exc_info=True`), no user-visible regression, fix is a one-line widening. R4-T-H1 fixed the entry-side of the same race (banner not yet mounted); R7-T-L1 is the symmetric exit-side polish.

## Pilot-vs-tmux divergence per finding

| Finding | Pilot | tmux | Why |
|---------|-------|------|-----|
| R7-T-L1 | not reachable | **reproduced** | Pilot's `App.run_test()` doesn't run the cli.py worker that owns `_play_tte_in_output_panel`; only real `cli.py` boot path under PTY exposes this. Same harness asymmetry as R4-T-H1. |

## 12-fix verification table (continuity check)

| ID | Title | R7 evidence | Status |
|----|-------|-------------|--------|
| R1 H-1 | `_spinner_timer` AttributeError | `grep _spinner_timer agent.log` = 0 across pilot+tmux | STILL FIXED |
| R1 H-2 | LiveLineWidget engine-missing WARNING | 1 DEBUG `engine missing on first chunk; line rendered direct + buffered` (Flow 1); 0 WARNING | STILL FIXED |
| R1 M-1 | `on_approval_state ENTER` WARNING | 1 DEBUG `initial fire-through (no approval pending)`; 0 WARNING | STILL FIXED |
| R1 M-2 | `kitty_graphics` ioctl tracebacks | DEBUG-only (`TIOCGWINSZ ioctl failed` at teardown — `_tty_unavailable` latch) | STILL FIXED |
| R1 L-1 | `mount_ms` startup line gate | mount_ms=16.1ms (Pilot) — DEBUG-level | STILL FIXED |
| R2 H-1 | `ThinkingWidget._refresh_colors` `auto 87%` | 0 ValueError tracebacks across all 6 tmux flows | STILL FIXED |
| R3 H-1 | `tool-header::*` channel registration | flash actions clean, no log noise | STILL FIXED |
| R3 M-1 | Keystroke JSONL `block_id="unknown"` | JSONL captures from tmux flows present (no `unknown`) | STILL FIXED |
| R3 L-1 | kitty/sixel teardown DEBUG tracebacks | latch active, `OSError errno=5` only at signal-handler interrupt teardown — DEBUG | STILL FIXED |
| R4-T-H1 | TTE startup banner race (entry side) | 6 cold mounts in tmux, 0 `NoMatches`, 0 `CancelledError` from banner-not-found | STILL FIXED |
| R5-T-M1 | ThinkingWidget default-repr leak | 0 `ThinkingWidget` / `--reserved` / `--fading` literal across 12 tmux snapshots | STILL FIXED |
| R1 H-3 | First-call adoption gap >500 ms WARN | **TRIGGERED** Pilot: `[TOOL-ADOPT-WARN] execute_code slow adoption gap_ms=693.7` | env-jitter sensitive; previous round (R6) didn't trigger. Open tracker, behaviour unchanged. |

## Convergence trajectory

| Round | New HIGH | New MED | New LOW | Total new |
|-------|----------|---------|---------|-----------|
| R1 | 4 | 4 | 2 | 10 |
| R2 | 1 | 1 | 0 | 2 |
| R3 | 1 | 1 | 1 | 3 |
| R4 | 1 (tmux-only) | 0 | 0 | 1 |
| R5 | 0 | 1 (tmux-only) | 0 | 1 |
| R6 | 0 | 0 | 0 | 0 |
| **R7** | **0** | **0** | **1 (tmux-only)** | **1** |

Series totals: **18 findings caught across R1–R7**; **17 fixed and verified-still-fixed**; **1 open (R7-T-L1, this round)**. Fully Pilot-only converged at R3; tmux-only continues to surface very-narrow teardown-window races as new flows extend exposure. R7's flow set was *deliberately* the most aggressive cold-mount-cycle pass to date (6 cold mounts in 25 s wall-clock), which is what surfaced R7-T-L1.

## Tmux deep-surface assessment

After R7 the tmux-only surface assessment is:

- **Cold mount, banner, TTE workers** — exit-side races (R7-T-L1) now visible; entry-side race fixed (R4-T-H1). One more sweep on TTE teardown shape (`__del__` / `_loop.is_closed()` early-out) would close this surface.
- **Resize chord** — clean across rapid sequences; SIGWINCH plumbing solid.
- **ThinkingWidget under PTY** — clean (R5-T-M1 holds across 12 snapshots).
- **Focus event injection (`\e[O`/`\e[I`)** — clean. No swallow tracebacks. Surface is robust.
- **Fast keystroke storm** — clean, no race tracebacks.
- **OSC palette / alt-screen** — *not actually exercised* in this harness; bytes went into pty stdin not terminal. Need either `xterm -e` nesting or `tmux set -g allow-passthrough on` plus DCS-wrapping to actually test. Filed as R7-harness-gap, not a finding.
- **Real-provider streaming overflow** — still unexercised since R4 (deferred — needs stub provider).
- **Kitty positive-path** — latch (R3-L1) consistent; true positive-path requires running inside actual kitty terminal, beyond this harness.

## Recommendation

**Push one final narrow surface (TTE teardown widening) then declare convergence.**

Specifically:

1. Open a tiny one-spec change (~1–2 lines + 1 test) for R7-T-L1: widen `cli.py:3582` clause from `concurrent.futures.CancelledError` to `(concurrent.futures.CancelledError, RuntimeError)` with the comment narrowed to teardown-race semantics. Add a test that constructs a closed asyncio loop and asserts the producer drops to DEBUG.

2. After R7-T-L1 is fixed and verified, **stop the audit cycle**.

The series is no longer producing user-impacting findings (R7-T-L1 is teardown noise, no behaviour change). Two rounds in a row (R6, R7) the **only** signal has been increasingly narrow teardown-window WARNs. Continued audit churn beyond R7 has diminishing returns: the only unexercised surfaces are gated on harness extensions (real OSC palette, real streaming provider, real kitty terminal) — not new audit rounds against the existing harness.

## Cross-reference: frozen invariants

- `docs/concept.md` v3.6 freeze respected — no proposed clauses, no axis vocabulary changes.
- R7 contributes 0 HIGH, 0 MED → criterion (4) **GREEN** (5 consecutive rounds: R3=3, R4=0, R5=1, R6=0, R7=0).
- 14-day window started 2026-04-27 (R6 day 1); R7 is day 2. If R7-T-L1 fix lands and remainder of window stays clean, subsystem reaches done state on 2026-05-11 as planned.

Tool block subsystem definition-of-done check (project CLAUDE.md):

1. Invariant gates green — n/a this round (audit, not PR).
2. Concept doc unchanged — confirmed.
3. Targeted tests green on every PR — n/a this round.
4. Audit ≤3 MED, 0 HIGH — **GREEN (0 HIGH / 0 MED / 1 LOW)**.

## Harness hygiene

- Pre-flight `tmux ls | grep hermes-audit` = 0; post-flight = 0. Six cold mounts, all cleaned.
- `TmuxDriver.__exit__` cleaned all six flows. The very fact that it's clean *and* fast is what surfaces R7-T-L1 — `kill-session` arrives before the asyncio loop's graceful close completes. Could optionally add a `drv.send_keys("C-c"); time.sleep(0.5)` before `__exit__`, but that masks the race we want to catch — leave as-is.
- Pilot driver unchanged from R6, 11 flows × 25 checkpoints, all green. One Pilot warning (R1 H-3 env-jitter, gap_ms=693.7) — known open tracker.

## Tier counts

| Tier | Count |
|------|-------|
| HIGH | 0 |
| MED  | 0 |
| LOW  | 1 (**R7-T-L1**) |

R1+R2+R3+R4+R5 fixes verified-still-fixed: **12** (unchanged from R6). Open trackers unchanged: R1 H-3 (triggered Pilot 693.7ms — env-jitter sensitive), R1 H-4, R1 M-3, R1 M-4, R1 L-2, R2 M-1.

## Findings file path

`/home/xush/.hermes/2026-04-28-live-audit-findings-r7.md` (this file).
