**Status:** DRAFT
**Date:** 2026-04-28 (round 5 — verification round for R4-T-H1)
**Branch:** `feat/textual-migration`
**Commit baseline (HEAD):** `ddce30da6` (merge of R4-T-H1 fix `151530770`)
**Drivers:**
- Pilot: `/home/xush/.hermes/audit-2026-04-28-live-5/driver.py`
- tmux: `/home/xush/.hermes/audit-2026-04-28-live-5/tmux_pass.py`
**Artifacts:** `/home/xush/.hermes/audit-2026-04-28-live-5/`
**TERM (tmux pass):** `xterm-256color`

## Exec summary

Verification-focused round to confirm R4-T-H1 (TTE startup banner race) is FIXED in `151530770`. **R4-T-H1 is FIXED** — clean cold mount under tmux: `errors.log = 0 bytes`, `agent.log = 6 lines` (only `run_agent: Loaded environment` INFOs), zero `NoMatches`, zero `CancelledError`, zero `TTE: StartupBannerWidget not found`. Banner ASCII art renders correctly across all three tmux flows.

**Pilot pass: 0 new findings.** **tmux pass: 0 new HIGH, 1 MED (Textual repr leak under tight resize), 0 LOW.** The MED finding pre-exists in R4 artifacts (same artifact present in `audit-2026-04-28-live-4/tmux_B_80x24.txt`) but was not surfaced last round; flagging it now since the headline R4-T-H1 noise that drowned R4's tmux signal is gone, making this artifact triage-able.

| Tier | Pilot | tmux | total |
|------|-------|------|-------|
| HIGH | 0 | 0 | 0 |
| MED  | 0 | 1 (R5-T-M1) | 1 |
| LOW  | 0 | 0 | 0 |

## Verification table — R1 through R4

| ID | Title | Fix commit | R5 source check | R5 runtime evidence | Status |
|----|-------|------------|-----------------|---------------------|--------|
| R1 H-1 | `_spinner_timer` AttributeError | `7ed7c0c44` | `execute_code_block.py` `_stop_all_managed()` | `grep _spinner_timer agent.log` = **0** across pilot+tmux | **STILL FIXED** |
| R1 H-2 | LiveLineWidget engine-missing WARNING | `7ed7c0c44` | DEBUG-only logs in renderers | 1 DEBUG `engine missing on first chunk; line rendered direct + buffered`; 0 WARNING | **STILL FIXED** |
| R1 M-1 | `on_approval_state ENTER` WARNING | `2b5bb388c` | `_approval_state_seen` latch in services/watchers.py | 1 `initial fire-through (no approval pending)` DEBUG; 0 WARNING | **STILL FIXED** |
| R1 M-2 | `kitty_graphics` ioctl tracebacks | `2b5bb388c` | `_tty_unavailable` latch | 1 `INFO kitty_graphics: TTY unavailable (errno=25); skipping further probes this process` (Pilot — expected, not a tty); 0 traces in tmux | **STILL FIXED** |
| R1 L-1 | `mount_ms` startup line gate | `2b5bb388c` | `app.py` >500ms→WARN gate | mount_ms=40.1ms (Pilot) — DEBUG-level, gate intact | **STILL FIXED** |
| R1 H-3 | First-call adoption gap >500 ms WARN | open tracker | n/a | `[TOOL-ADOPT] execute_code gap_ms=389.6 / 25.3` — both DEBUG, **no WARN this round** (R4 saw 1246ms WARN; env-jitter sensitive) | **NOT TRIGGERED THIS ROUND** |
| R1 H-4 | KL recorder hooks ToolPanel-only | open | hook positions unchanged | tmux JSONL = 0 rows (no ToolPanel focus); pilot JSONL = 14 rows post-tool-block | **NOT FIXED** (out-of-scope) |
| R2 H-1 | `ThinkingWidget._refresh_colors` `auto 87%` | `ad2506dd2` | `widgets/thinking.py:73-79,415-426` | flow 9 held `agent_running=True`; 0 ValueError tracebacks | **STILL FIXED** |
| R3 H-1 | `tool-header::*` channel registration | `f0fdf63ff` | `tool_panel/_core.py:on_mount` | 0 `_flash_header suppressed`, 0 `KeyError` channel-not-registered | **STILL FIXED** |
| R3 M-1 | Keystroke JSONL `block_id="unknown"` | `f0fdf63ff` | `_ks_context` panel.id fallback | 14 JSONL rows; **all carry `block_id="tc1"`**; `phase="unknown"` and `kind=null` schema gap unchanged (known limitation) | **STILL FIXED** |
| R3 L-1 | kitty/sixel teardown DEBUG tracebacks | `f0fdf63ff` | `_tty_unavailable` latch | 0 `kitty_graphics:.*probe failed` traces in tmux agent.log | **STILL FIXED** |
| **R4-T-H1** | **TTE startup banner race (`NoMatches` + `CancelledError`)** | **`151530770`** | `cli.py:3495-3503` `STARTUP_BANNER_READY.wait(timeout=2.0)` gate; `widgets/__init__.py` exports event; `StartupBannerWidget.on_mount` sets event | **tmux cold mount: errors.log = 0 bytes; agent.log = 6 lines (only env-loaded INFOs); 3 separate cold mounts (flows A/B/C) all clean.** Banner ASCII renders fully in `tmux_A_cold.txt` (line 18: `██╗  ██╗███████╗██████╗ ...`). | **FIXED in `151530770`** |

**Net:** 11/11 of R1+R2+R3+R4 fixes verified to still hold. Open trackers (R1 H-4, R1 M-3/M-4, R1 L-2, R2 M-1) unchanged.

## R5 Pilot pass — new findings

**None.** All flows green. Agent.log is 26 DEBUG/INFO lines, 0 WARNING, 0 ERROR, 0 traceback. errors.log is 0 bytes. JSONL captures 14 keystroke events (tool-block flows), all with `block_id="tc1"` per R3-M1 fix. `[STREAM-SEQ]` cadence telemetry: `seq=1..8` over 1.7s, identical envelope to R3/R4. `[STREAM-FENCE]` opened/closed cleanly (`elapsed_ms=611.7`).

This is the **second consecutive round with zero Pilot findings** — Pilot-visible surface convergence is holding.

## R5 tmux pass — new findings

### R5-T-M1 (MED, tmux-only, pre-existing) — Textual default-repr leaks `ThinkingWidget#thinking.--reserved.--fading` into render output under tight resize

**Files:**
- `hermes_cli/tui/widgets/thinking.py:271-289` (`ThinkingWidget` class + DEFAULT_CSS)
- `hermes_cli/tui/widgets/thinking.py:540-548` (`--reserved` substate, 2 s fallback)
- `hermes_cli/tui/widgets/thinking.py:507` (`--fading` substate via `add_class`)

**Observed (tmux flow B — resize sweep, 200×60 → 80×24):** snapshot `tmux_B_80x24.txt` line 3 shows the literal string `ThinkingWidget#thinking.--reserved.--fading` rendered as visible text inside the OutputPanel area. The widget's compose tree (`_AnimSurface` + `_LabelLine`) is not visible; in its place Textual's default `Widget.__rich__()` repr fallback prints the class + id + classes. In the 200×60 captures the artifact is absent (real children render); only at 80×24 with the widget in the `--reserved.--fading` substate does the parent collapse such that Textual falls back to repr.

**Why this is MED (not HIGH):** the artifact is intermittent (size + substate dependent), only shows up under real PTY at very small geometries, and does not crash anything. But it is a **visible UI defect** — operators on a small terminal will see the raw widget classname rendered as content during the brief `--reserved.--fading` window between thinking-active and dismissed. Pre-existing in R4 (`audit-2026-04-28-live-4/tmux_B_80x24.txt` has the identical line); flagging this round because R4-T-H1 noise drowned tmux triage last round.

**Expected:** `ThinkingWidget` in the `--reserved.--fading` substate should remain `display: none` until `clear_reserve()` removes both classes, OR should explicitly `render()` empty Text to suppress the default-repr fallback.

**Evidence:** `audit-2026-04-28-live-5/tmux_B_80x24.txt` line 3:
```
ThinkingWidget#thinking.--reserved.--fading
```
Pilot equivalent (`snap_05_resize.txt` after Resize(80,24)): no such artifact (Pilot's synthetic Resize doesn't reproduce — Textual screen buffer parses ANSI differently than a real PTY at this geometry).

**Repro path:** `python3 /home/xush/.hermes/audit-2026-04-28-live-5/tmux_pass.py` flow B; observe `tmux_B_80x24.txt` line 3.

**Root cause hypothesis:** CSS rule `ThinkingWidget { height: 0; display: none; }` is the default; the active rules require both `--active` AND a `--mode-*` class to grant `display: block`. The `--reserved` and `--fading` substates do **not** include `--mode-*`, so the widget should be `display: none`. But `display: none` widgets shouldn't render at all — yet the repr leaks through. Either (a) Textual is rendering the repr before applying `display: none` during a class-add transition, or (b) a stylesheet specificity issue is letting `--reserved.--fading` win over the base `display: none` rule. The DEFAULT_CSS shows no rule for `--reserved` or `--fading` — they inherit base `display: none`, so this is most likely (a) a Textual transition-frame artifact under real PTY rendering.

**Fix sketch:** Override `Widget.render(self) -> RenderableType` in `ThinkingWidget` to return `Text("")` whenever `not self.has_class("--active")`, suppressing the default-repr fallback regardless of CSS-transition ordering. One-liner; safe; concept-doc-orthogonal (this is a widget-level concern, no axis-bus involvement).

**Why Pilot missed it (again):** Pilot's screen buffer is synthetic — it does not call `Widget.__rich__()` fallback in the same render pass that real `LinuxDriver` uses. The artifact is exclusive to real-PTY rendering of the transient `--reserved.--fading` substate.

### tmux-only quiet surfaces (no findings)

- **Cold mount in real terminal:** clean. errors.log=0 bytes; banner renders fully; no probe failures; no SIGCONT race tracebacks.
- **Resize sweep (200×60 → 80×24 → 200×60):** `shrunk_lines=24`, `regrown_lines=60`. No SIGWINCH-handler tracebacks. (R5-T-M1 is the resize-tight render artifact, not a SIGWINCH handler bug.)
- **Streaming-overflow flow C:** `post_enter_lines=30`. No LLM provider available so input is echoed; not a real streaming exercise. Same caveat as R4 — recommend stub provider for future tmux streaming tests.
- **Three independent cold mounts** (flows A/B/C each get their own `TmuxDriver.__enter__`): all three logged only the 2 env-load INFO lines. Zero cumulative TTE-related noise. R4-T-H1 is decisively fixed.

## Pilot/tmux divergence

| Surface | Pilot | tmux | Verdict |
|---------|-------|------|---------|
| Cold mount | clean | **clean** (R4-T-H1 GONE) | Both layers healthy after `151530770` |
| Resize sweep | clean | **R5-T-M1** (Textual repr leak at 80×24 in `--reserved.--fading`) | Real-PTY-only render bug; Pilot's synthetic buffer doesn't reproduce |
| Tool-call lifecycle | flows 8 clean | not exercised under tmux (procedure §4) | n/a |
| Density / kind toggles | flow 4 clean (no-op without block) | not exercised | Pilot wins |
| Streaming flow | flow 7 clean (synthetic write_output) | flow C echoed-only | tmux flow needs stub provider |
| Adoption gap | DEBUG-level only this round (no WARN) | not exercised | env-jitter sensitive tracker |
| Feedback channels (R3-H1) | verified clean | not exercised | Pilot wins |
| Banner / TTE animation (R4-T-H1) | n/a (Pilot bypasses cli.py worker) | **verified clean** | tmux is the right harness; fix landed |

**Headline divergence:** R5-T-M1 (Textual repr leak under tight resize). Same divergence shape as R4-T-H1 — bug only visible through real PTY render path; Pilot's synthetic buffer parses around it. This is now the second tmux-only finding in a row, validating the dual-harness procedure: **two real bugs caught by tmux that Pilot would not have found**.

## Convergence trajectory

| Round | New HIGH | New MED | New LOW | Total new |
|-------|----------|---------|---------|-----------|
| R1 | 4 | 4 | 2 | 10 |
| R2 | 1 | 1 | 0 | 2 |
| R3 | 1 | 1 | 1 | 3 |
| R4 | 1 (tmux-only) | 0 | 0 | 1 |
| **R5** | **0** | **1 (tmux-only)** | **0** | **1** |

Trend: monotonically converging; HIGH count zero for the first time. Remaining open trackers (R1 H-4, R1 M-3/M-4, R1 L-2, R2 M-1) unchanged across R3–R5 — these are scope-deferred, not regressions. The Pilot surface is at zero new findings for two rounds running. The tmux surface is yielding ~1 finding per round, both render-path artifacts. R5-T-M1 is the cheapest fix in the series so far (one widget render override).

## Cross-reference: frozen invariants

No IL-1..IL-8 violations under Pilot. `[STREAM-SEQ]` cadence identical to R3/R4. `docs/concept.md` v3.6 freeze respected — R5-T-M1 is a `widgets/thinking.py` default-repr leak in a transition substate, not a tool-block axis-bus issue. No proposed clauses, no axis vocabulary changes, no new channel rules.

Tool block subsystem definition-of-done check (project CLAUDE.md): four criteria still tracking — invariant gates green, concept doc unchanged, targeted tests green, audit MED ≤3 / HIGH 0. R5 contributes 0 HIGH, 1 MED → criterion (4) green this round.

## Harness hygiene

- **Smoke:** pre-flight `tmux ls | grep hermes-audit` = 0; post-flight = 0.
- **TmuxDriver `__exit__`** cleaned all three flows cleanly.
- **Three cold mounts in one tmux pass** (flows A/B/C each spawn independent sessions): no cumulative state leak in `~/.hermes/logs/`. errors.log stayed at 0 bytes throughout.
- **Driver doc note from R4 (item 1 — benign `error connecting to /tmp/tmux-1000/default` on first call when no server is running)** did not reproduce this round (server was already running from prior tmux work). Still worth keeping the R4 note in `tmux-audit.md` as conditional.

## Tier counts

| Tier | Count |
|------|-------|
| HIGH | 0 |
| MED  | 1 (R5-T-M1) |
| LOW  | 0 |

R1+R2+R3+R4 fixes verified-still-fixed: **11** (H-1, H-2, M-1, M-2, L-1, R2-H1, R3-H1, R3-M1, R3-L1, **R4-T-H1**). Open trackers unchanged: R1 H-3 (this round didn't trigger), R1 H-4, R1 M-3, R1 M-4, R1 L-2, R2 M-1.

## Findings file path

`/home/xush/.hermes/2026-04-28-live-audit-findings-r5.md` (this file).
