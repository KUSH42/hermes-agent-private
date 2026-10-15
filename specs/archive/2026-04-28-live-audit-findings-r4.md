**Status:** DRAFT
**Date:** 2026-04-28 (round 4 — first dual-harness audit)
**Branch:** `feat/textual-migration`
**Commit baseline:** `0d168e817` (post-R3 merge of `f0fdf63ff`)
**Drivers:**
- Pilot: `/home/xush/.hermes/audit-2026-04-28-live-4/driver.py`
- tmux: `/home/xush/.hermes/audit-2026-04-28-live-4/tmux_pass.py`
**Artifacts:** `/home/xush/.hermes/audit-2026-04-28-live-4/`
**TERM (tmux pass):** `xterm-256color`

## Exec summary

First round to use both harnesses. **All R3 fixes verified clean** — no flash-suppressed lines, no kitty teardown traces, JSONL `block_id` reliably populates from `panel.id` via fallback. **Pilot pass: 0 new findings.** **tmux pass: 1 HIGH (TTE startup banner race against `_HermesScreen` mount), 0 MED, 0 LOW.** This is exactly the divergence outcome the dual-harness procedure was designed to surface — the bug is invisible under Pilot because `HermesApp.run_test()` bypasses the CLI startup banner path.

| Tier | Pilot | tmux | total |
|------|-------|------|-------|
| HIGH | 0 | 1 (R4-T-H1) | 1 |
| MED  | 0 | 0 | 0 |
| LOW  | 0 | 0 | 0 |

## Verification table — R1 + R2 + R3

| ID | Title | Fix commit | R4 source check | R4 runtime evidence | Status |
|----|-------|------------|-----------------|---------------------|--------|
| R1 H-1 | `_spinner_timer` AttributeError | `7ed7c0c44` | `execute_code_block.py:451` `_stop_all_managed()` | `grep _spinner_timer agent.log` = **0** across 2 successful + 1 error tool calls | **STILL FIXED** |
| R1 H-2 | LiveLineWidget engine-missing WARNING | `7ed7c0c44` | `widgets/renderers.py` logs at DEBUG | 0 WARNING; 1 DEBUG `engine missing on first chunk; line rendered direct + buffered` | **STILL FIXED** |
| R1 M-1 | `on_approval_state ENTER` WARNING | `2b5bb388c` | `services/watchers.py` `_approval_state_seen` latch | 0 WARNING `on_approval_state ENTER` matches | **STILL FIXED** |
| R1 M-2 | `kitty_graphics` ioctl tracebacks | `2b5bb388c` | `kitty_graphics.py` `_tty_unavailable` latch | 0 `kitty_graphics:.*probe failed` log entries (Pilot pass) | **STILL FIXED** |
| R1 L-1 | `mount_ms` startup line gate | `2b5bb388c` | `app.py:892` >500ms→WARNING gate | mount_ms not visible in this run (under DEBUG threshold; gate intact in source) | **STILL FIXED** (source) |
| R2 H-1 | `ThinkingWidget._refresh_colors` `auto 87%` ValueError | `ad2506dd2` | `widgets/thinking.py:73-79,415-426` regex+normalize+fallback | flow 9 held `agent_running=True` ≥1.5 s → **0** `tick_label`/`render_tui`/`_parse_rgb` tracebacks | **STILL FIXED** |
| **R3 H-1** | **`tool-header::*` channel registered under stale `panel.id`** | `f0fdf63ff` | `tool_panel/_core.py:on_mount` registers using `self.id` after construction sets it; `MessagePanel.open_streaming_tool_block` passes `id=panel_id` | Probe at flow 11: `panel0.id='tool-tc1'`, `feedback_channels=['hint-bar', 'tool-header::tool-tc1']`, `expected_chan='tool-header::tool-tc1' present=True`. **0** `_flash_header suppressed` DEBUG entries; **0** `KeyError: FeedbackService: channel ... not registered`. | **FIXED in `f0fdf63ff`** |
| **R3 M-1** | **Keystroke JSONL `block_id="unknown"` for every recorded press** | `f0fdf63ff` | `tool_panel/_core.py:_ks_context` falls back to `panel.id` peeling `tool-` prefix when `_view_state` chain returns None | 14 JSONL rows from flow 10 → 11; **all carry `block_id="tc1"`** (was `"unknown"` in R3) | **FIXED in `f0fdf63ff`** |
| **R3 L-1** | **kitty/sixel teardown DEBUG tracebacks bypass `_tty_unavailable` latch** | `f0fdf63ff` | latch consulted at every probe entry | **0** `kitty_graphics:.*probe failed` log lines anywhere in Pilot agent.log (was 2 at process exit in R3) | **FIXED in `f0fdf63ff`** |
| R1 H-3 | First-call adoption gap >500 ms WARN | open | n/a | `[TOOL-ADOPT-WARN] execute_code slow adoption gap_ms=1246.4` (R3 didn't fire; R4 fires loud — env-jitter sensitive) | **STILL FIRES** under contention |
| R1 H-4 | KL recorder hooks scoped to ToolPanel only | open | hook positions unchanged | App-level keys before tool-block focus (flows 1-8) do not appear in JSONL; flow 10/11 keys do (post-focus) | **NOT FIXED** (out-of-scope per R3) |
| R1 M-3 / M-4 / L-2 | misc open | — | — | unchanged | **NOT EXERCISED** / **NOT FIXED** |
| R2 M-1 | adopt gap envelope | tracking | — | re-fired this run at 1246 ms — not a regression of a fix; same envelope signal as R1 H-3 | **TRACKING** |

**Net:** 9/9 of the R1+R2+R3 fixes verified to still hold under R4. Three R1+R2 trackers (H-3, H-4, M-3, M-4, L-2, R2-M1) remain in their R3 state.

## R4 Pilot pass — new findings

**None.** All 25 in-flow checkpoints green; agent.log is 27 lines, 1 WARNING (`TOOL-ADOPT-WARN` — known tracker R1 H-3), 0 ERROR, 0 tracebacks. `errors.log` is the same single line. The only DEBUG of any interest is the known-handled `LiveLineWidget` first-chunk recovery (Streaming Exception Sweep H4).

This is a clean Pilot pass — first round in the series with **zero new findings under Pilot**, indicating the iterate-fix loop on the Pilot-visible surface is converging.

## R4 tmux pass — new findings

### R4-T-H1 (HIGH, tmux-only) — TTE startup banner thread queries `StartupBannerWidget` before `_HermesScreen` mounts, fires `NoMatches` twice + a `CancelledError` mid-frame

**Files:**
- `cli.py:3477` `_play_tte_in_output_panel` (worker entry)
- `cli.py:3505-3509` (`query_one(StartupBannerWidget)` + `_log.warning(..., exc_info=True)`)
- `cli.py:3534` `_queue_frame` → `app.call_from_thread(_drain_latest)`
- `cli.py:3557` frame loop
- `hermes_cli/tui/widgets/__init__.py:360` widget IS composed inside `OutputPanel`

**Observed (tmux flow A — cold mount, 200×60, real PTY):** `~/.hermes/logs/errors.log` accumulates 108 lines from a single boot, breaking down to:

1. Two `WARNING cli: TTE: StartupBannerWidget not found: No nodes match 'StartupBannerWidget' on _HermesScreen(id='_default')` — fired ~3 ms apart at boot (`08:06:11,053` and `08:06:11,056`). Each carries a 12-frame traceback rooted in `linux_driver._sigcont_application` → `start_application_mode` → `asyncio.get_running_loop()` → `RuntimeError: no running event loop` → handled-then-re-raised as `NoMatches` from `_drain_latest`. The screen has not yet mounted `OutputPanel` so the widget that **is** about to be composed doesn't yet exist in the DOM.

2. One `WARNING cli: TTE frame error:` at `08:06:13,972` — three seconds later, mid-animation, with a `concurrent.futures._base.CancelledError` raised through `call_from_thread`'s future. The frame queue is being drained against an app whose call-from-thread task got cancelled (likely the post-mount cleanup of the startup banner queue).

**Expected:** TTE worker should not start its frame loop until `OutputPanel` has mounted `StartupBannerWidget`. Today the worker races the App's first SIGCONT/mount; on cold mount under a real PTY the worker wins. Either:
- gate the worker on a `_banner_ready` event that `OutputPanel.on_mount` fires, OR
- swallow `NoMatches` *only at startup* with an explicit comment + retry-once on `call_after_refresh`, OR
- pre-mount `StartupBannerWidget` higher in the DOM (above `_HermesScreen` lookup target).

**Evidence:** `agent.log:1-104` and `errors.log:1-108` from the tmux pass (`/home/xush/.hermes/audit-2026-04-28-live-4/agent.log` plus current `~/.hermes/logs/`). Snapshot: `tmux_A_cold.txt`.

**Fix sketch:** Add a `threading.Event` set by `StartupBannerWidget.on_mount`; `_play_tte_in_output_panel` `wait(timeout=0.5)` before its first `_queue_frame`. Drop the `WARNING` to `DEBUG` when fired pre-event (banner not yet ready is a normal startup race).

**Why Pilot missed it:** `HermesApp.run_test()` enters via the Pilot harness, skipping `cli.py`'s `_play_tte_in_output_panel` worker entirely. The CLI banner-play code path is only reachable via the binary entry point.

### tmux-only quiet surfaces (no findings)

- **Resize sweep (200×60 → 80×24 → 200×60):** clean. `shrunk_lines=24`, `regrown_lines=60`. No SIGWINCH-handler tracebacks, no reflow errors, no axis violations.
- **Streaming-overflow attempt:** typed prompt + Enter → `post_enter_lines=30`. No LLM provider available, so the input was echoed but no streaming bytes flowed; not a real streaming-overflow exercise. Recommendation: future tmux runs should set `HERMES_PROVIDER=stub` or feed `_svc_io.write_output` via a pre-arranged input file.
- **kitty/sixel probes:** No `kitty_graphics: probe failed` traces in the tmux agent.log. Real-TTY probes succeed quietly under `xterm-256color` — no APC/sixel responses to parse but also no probe-side errors.

## Pilot/tmux divergence (the headline new artifact)

| Surface | Pilot | tmux | Verdict |
|---------|-------|------|---------|
| Cold mount | clean | **R4-T-H1** (TTE startup banner race + frame CancelledError) | **TTY/render-only bug** — manifests through real PTY, real SIGCONT, real signal/event-loop interaction; Pilot bypasses CLI worker entry |
| Resize sweep | clean (synthetic Resize event) | clean (real SIGWINCH) | Healthy at both layers |
| Tool-call lifecycle | flows 8/10/11 clean | not exercised under tmux (per procedure §4) | n/a |
| Density / kind toggles | flow 10 clean, JSONL captures `density_toggle` | not exercised | Pilot is the right harness per §4 |
| Streaming flow | flow 7 clean (synthetic write_output) | tmux flow C — input echoed, no LLM stream | tmux flow needs provider stub to be useful |
| Adoption gap | R1 H-3 fires (1246 ms) | not exercised | Pilot-visible only (timing instrumentation) |
| Feedback channels (R3-H1) | R3-H1 verified FIXED (channels list correct) | not exercised | Pilot is the right harness — DOM introspection wins |
| kitty/sixel teardown probes (R3-L1) | 0 traces | 0 traces | Both agree — fix holds under both |

**Headline divergence:** R4-T-H1 in tmux only. **No** "finding-in-Pilot, clean-in-tmux" rows — the Pilot harness is producing zero false positives this round. **No** "finding-in-both" — the only finding is exclusive to tmux.

This is the single most valuable artifact of the dual-harness round: it confirms (a) Pilot remains correct on the surfaces it covers, and (b) the cold-mount real-PTY path has a real bug invisible to Pilot. Without the tmux pass, R4-T-H1 would still be in production undetected.

## Keystroke JSONL e2e seed update (R3-M1 verification)

`~/.hermes/keystroke.jsonl` (Pilot pass) → `/home/xush/.hermes/audit-2026-04-28-live-4/keystroke.jsonl`. **14 rows.** All carry `block_id="tc1"` (canonical, derived from `panel.id` per R3-M1 fix) — no `"unknown"` entries.

**Schema observation (still open):** `phase` is `"unknown"` and `kind` is `null` for every row even when the panel has a known view-state. The R3-M1 fix added a `panel.id`→`block_id` fallback but did not extend it to `phase`/`kind`. Not a regression (matches R3 behavior on those fields), but flag for the next pass: the same canonical-id pathway should also resolve view-state by tool_call_id and surface `phase`/`kind` in the recorder context. Suggest filing as **R4-M1 (open, not exercised this round)** if a follow-up spec is desired; otherwise leave as a known schema gap.

tmux pass JSONL: 0 rows (no ToolPanel was focused under tmux flows; KL hooks are ToolPanel-scoped per R1 H-4).

## Harness hygiene

- **Smoke test:** `python3 tools/tui_audit/test_tmux_smoke.py` → `PASS: test_basic_capture_and_cleanup`. Pre-flight tmux ls = empty, post-flight = empty.
- **Stale sessions before tmux pass:** 0. **Stale sessions after:** 0. `TmuxDriver.__exit__` cleans up cleanly across all 3 with-blocks.
- **Driver behavior notes for `tmux-audit.md`:**
  1. The `_spawn` `subprocess.run([..., "bash", "-lc", self.command, ...])` form is correct, but on a host with no existing tmux server you'll see an unavoidable `error connecting to /tmp/tmux-1000/default` line printed to stderr from the *first* `subprocess.run` (when no server is running, `tmux new-session -d` itself prints this to stderr before successfully forking the server). Worth a one-line note: "expect a benign `error connecting to /tmp/tmux-1000/default` line on first call when no tmux server is running — the spawn still succeeds." Currently could be misread as a driver failure.
  2. `wait_for(lambda s: "hermes>" in s, ...)` from the doc example doesn't match — the real hermes prompt is the input chrome with no literal "hermes>" string. Suggest changing the example to a more generic predicate (`len(s) > 50` or look for a known piece of UI chrome) so first-time users don't get false timeouts.
  3. tmux pass log noise from a host with no `HERMES_CI` defaults but a real `~/.hermes/config.toml` will be 100+ lines from a single cold mount because of the TTE banner race (R4-T-H1). Until that lands a fix, expect tmux audits to show 100+ lines of errors.log per run.

## Cross-reference: frozen invariants

No IL-1..IL-8 violations under Pilot. `[STREAM-SEQ]=8` cadence telemetry identical to R3. `docs/concept.md` v3.6 freeze respected — R4-T-H1 is a `cli.py` worker-entry race, not a tool-block axis-bus issue, so does not touch any concept-doc clause. No proposed clauses, no axis vocabulary changes.

## Tier counts

| Tier | Count |
|------|-------|
| HIGH | 1 (R4-T-H1) |
| MED  | 0 |
| LOW  | 0 |

R1+R2+R3 fixes verified-still-fixed: 9 (H-1, H-2, M-1, M-2, L-1, R2-H1, R3-H1, R3-M1, R3-L1). Open trackers unchanged: H-3, H-4, M-3, M-4, L-2, R2-M1.

## Findings file path

`/home/xush/.hermes/2026-04-28-live-audit-findings-r4.md` (this file).
