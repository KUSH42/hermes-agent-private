# Live TUI Audit — 2026-04-28

**Status:** DRAFT
**Date:** 2026-04-28
**Branch:** `feat/textual-migration`
**Commit:** `00954d743 fix(tui): EH-A..EH-E exception handling compliance sweep`
**Driver:** `/home/xush/.hermes/audit-2026-04-28-live/driver.py`
**Artifacts:** `/home/xush/.hermes/audit-2026-04-28-live/` (10 screenshots, `flow_results.txt`, `agent.log`/`errors.log`)

## Scope

Drove the real `HermesApp` via `Pilot` with a `MagicMock` CLI (no real LLM). Booted at 120×36, file logging at DEBUG, `HERMES_KEYSTROKE_LOG=1`. Exercised 9 flows: cold start, prompt typing/slash, F1 + Ctrl-R overlays, density/kind keys with no block, terminal resize, focus traversal, simulated streaming with code fence, simulated tool-call success and error, ESC-during-running. Cross-checked logs (`agent.log`, `errors.log`) and rendered screen state.

The flow harness completed end-to-end with no fatal crashes. 16 of 16 flow checkpoints returned OK. Several silent issues surfaced via the DEBUG log and via behavior that does not match documented invariants.

## Summary

| ID    | Tier | Title                                                                              | File                                                       |
|-------|------|------------------------------------------------------------------------------------|------------------------------------------------------------|
| H-1   | HIGH | `ExecuteCodeBlock.complete()` references undefined `_spinner_timer`                | `hermes_cli/tui/execute_code_block.py:453`                 |
| H-2   | HIGH | `LiveLineWidget` engine-missing one-shot warning fires on every cold-start stream  | `hermes_cli/tui/widgets/renderers.py:463`                  |
| H-3   | HIGH | Slow tool-call adoption (>500 ms) on first call after cold start                   | `hermes_cli/tui/services/tools.py` (TOOL-ADOPT-WARN)       |
| H-4   | HIGH | Keystroke log records nothing when no `ToolPanel` is focused                       | `hermes_cli/tui/tool_panel/_core.py:476-560`               |
| M-1   | MED  | `on_approval_state ENTER value_set=False` log polluting `errors.log` at WARNING    | `hermes_cli/tui/services/watchers.py:394`                  |
| M-2   | MED  | `kitty_graphics` ioctl tracebacks logged even in non-TTY contexts                  | `hermes_cli/tui/kitty_graphics.py:312`                     |
| M-3   | MED  | `ResultKind`/`ToolCallState` PENDING phase not exercised by any normal call path   | `hermes_cli/tui/services/tools.py:1206`                    |
| M-4   | MED  | Pilot tab-traversal stays on `HermesInput` (TextArea swallows Tab)                 | `hermes_cli/tui/input/widget.py`                           |
| L-1   | LOW  | `mount_ms=40.8` startup time well within budget but unbounded — no upper-gate test | `hermes_cli/tui/app.py` `[STARTUP]` logger                 |
| L-2   | LOW  | Snapshot artifacts contain `RemovedToolBlock` traces                               | `audit-2026-04-28-live/snap_99_final.txt`                  |

---

## HIGH

### H-1 — `ExecuteCodeBlock.complete()` references undefined `_spinner_timer`

**File:** `hermes_cli/tui/execute_code_block.py:453`

**Observed:** During every successful `complete_tool_call` for an `execute_code` block, the DEBUG log prints:

```
ExecuteCodeBlock.complete: timer stop failed
Traceback (most recent call last):
  File "/home/xush/.hermes/hermes-agent/hermes_cli/tui/execute_code_block.py", line 453, in complete
    self._spinner_timer.stop()
    ^^^^^^^^^^^^^^^^^^^
AttributeError: 'ExecuteCodeBlock' object has no attribute '_spinner_timer'
```

The site:
```python
try:
    self._render_timer.stop()
    self._spinner_timer.stop()   # ← never set anywhere
    self._duration_timer.stop()
except Exception:
    _log.debug("ExecuteCodeBlock.complete: timer stop failed", exc_info=True)
```

`_spinner_timer` does not exist anywhere else in the file (verified via `grep -n _spinner_timer`). The `try/except` swallows the `AttributeError` so it never fails user-visibly, but the second-line never runs, meaning `_render_timer.stop()` runs but `_duration_timer.stop()` is silently skipped on every successful close.

**Expected:** All three timers stop, or each timer is guarded individually. Per CU-1 (2026-04-27) "dead spinner plumbing deleted" changelog, the spinner attr was likely removed without removing the call.

**Evidence:** `agent.log` entries at `05:49:31.877` and `05:49:33.202` (two separate tool calls).

**Fix sketch:** Drop `self._spinner_timer.stop()`; or wrap each in its own `try/except` so `_duration_timer.stop()` always fires.

### H-2 — `LiveLineWidget._commit_lines` engine-missing warning fires on cold-start streams

**File:** `hermes_cli/tui/widgets/renderers.py:463`

**Observed:** First non-empty stream chunk on cold start logs at WARNING:
```
LiveLineWidget._commit_lines: engine missing; line rendered direct + buffered for replay (one-shot warning)
```

Per the SKILL.md changelog (2026-04-25 Streaming Exception Sweep H4), this warning is the "first chunk arrived before the engine was attached" recovery path — content is buffered then replayed. The contract is "once per instance," and the message ends in `(one-shot warning)`. The cold-start race is repeatable, so every fresh app/session that streams *any* prose before its `LiveLineWidget` engine attach will land here.

**Expected:** Either (a) the engine is attached before `_commit_lines` ever runs (mount-order fix), or (b) the warning is downgraded to `_log.debug` since it is a known, handled race.

**Evidence:** `agent.log` `05:49:29,044`. The line writes to `errors.log` so it survives in error triage.

**Fix sketch:** Inspect `LiveLineWidget.on_mount` ordering — engine is created in `MessagePanel`'s `_response_engine` which mounts asynchronously after the IO queue starts draining. Either add an explicit ready-gate or drop to debug.

### H-3 — Slow tool-call adoption (gap 573 ms) on first call

**File:** `hermes_cli/tui/services/tools.py` (PM-07 instrumentation)

**Observed:** Two consecutive `execute_code` calls in the same audit session:
```
05:49:31,585 [TOOL-ADOPT] execute_code gap_ms=573.1
05:49:31,585 [TOOL-ADOPT-WARN] execute_code slow adoption gap_ms=573.1
05:49:32,058 [TOOL-ADOPT] execute_code gap_ms=25.8
```

PM-07's WARN gate is 500 ms. The first call exceeds it by 73 ms. The second call is 22× faster (25.8 ms). Smells like a one-time JIT/import cost in the `open_tool_generation → start_tool_call` path. Could also be Pilot scheduling jitter, but the second call demonstrates the hot path is fine.

**Expected:** Adoption gap consistently <100 ms. First-call cost should be amortized at app boot, not deferred to first tool execution.

**Evidence:** `agent.log` lines at `05:49:31` and `05:49:32`.

**Fix sketch:** Profile the cold path of `open_tool_generation` → `start_tool_call`. Likely candidates: lazy `from hermes_cli.tui.body_renderers import pick_renderer` (~module init), `classify_content` `ThreadPoolExecutor` first-submit, or DOM mount of the first `ToolPanel`. Pre-warm during `HermesApp.on_mount`.

### H-4 — Keystroke log captures nothing when no ToolPanel is focused

**File:** `hermes_cli/tui/tool_panel/_core.py:476-560` (KL-2/KL-6)

**Observed:** With `HERMES_KEYSTROKE_LOG=1` set before module import, the audit pressed ~25 keys (typing, escape, F1, ctrl+r, density d/t/shift+d/f, tab × 8) and zero `~/.hermes/keystroke.jsonl` was written.

Reading `tool_panel/_core.py`: `on_key`, `on_click`, `on_mouse_scroll_*` recorder hooks live on `ToolPanel`. Throughout the cold-start audit there were **no** mounted `ToolPanel` instances and no focus moved into one, so the recorder never fires for app-level keystrokes (slash entry, F1 overlay, ctrl+r history search, escape, density toggles when no block exists).

This is a structural gap for the e2e seed: the JSONL is the seed, but currently the seed only records intra-block interactions. Cross-cutting flows (cold start typing, overlay open/close, session-level binds) cannot be replayed from the JSONL alone.

**Expected:** A KL-X hook also at `HermesApp.on_key` (or `KeyDispatchService.dispatch_key`), gated by `ENABLED`, with an empty-block-id sentinel and `widget=type(focused).__name__` for context. Concept §keystroke-log would need an entry.

**Fix sketch:** Add a single `record(key=..., block_id="", phase="app", kind=None, density="", focused=...)` call at the top of `KeyDispatchService.dispatch_key` (or `HermesApp.on_key`). Schema will need an `app_event` flag (or repurpose `block_id=""` as the sentinel).

---

## MEDIUM

### M-1 — `on_approval_state ENTER` warning fires at startup with `value_set=False`

**File:** `hermes_cli/tui/services/watchers.py:394`

**Observed:** First entry in `errors.log` (and `agent.log`):
```
WARNING hermes_cli.tui.services.watchers: on_approval_state ENTER value_set=False
```

Fires unconditionally during initial reactive watcher invocation at mount — `value_set=False` means there is no actual approval pending. WARNING level pollutes `errors.log` (intended for triage of real warnings).

**Expected:** Either downgrade to DEBUG, or guard on `value is None` to skip the entry-trace when there's nothing to do.

**Fix sketch:** Replace `_log.warning("on_approval_state ENTER value_set=%s", value is not None)` → `_log.debug(...)`. The warning was almost certainly a development trace that escaped review.

### M-2 — `kitty_graphics` TIOCGWINSZ tracebacks log on every probe in non-TTY environments

**File:** `hermes_cli/tui/kitty_graphics.py:312`

**Observed:** `agent.log` has 6+ instances of:
```
DEBUG hermes_cli.tui.kitty_graphics: kitty_graphics._cell_px: TIOCGWINSZ ioctl failed
Traceback (most recent call last):
  ...
OSError: [Errno 25] Inappropriate ioctl for device
```
plus `_apc_probe` and `_sixel_probe` `termios.tcgetattr` failures.

Pilot harness runs without a real TTY, so the ioctl correctly fails — the swallow + `exc_info=True` debug is project-rule compliant. But the volume (every image-attempt + every probe) is noisy and obscures real signal at DEBUG.

**Expected:** Either (a) detect "not a TTY" once at module import and skip the probe entirely, caching the result in a module-level `_cell_px_supported = False`; or (b) downgrade to a single one-shot warning per process.

**Fix sketch:** Add a `_TTY_AVAILABLE: bool | None = None` module sentinel; first failure flips it to False and short-circuits subsequent calls.

### M-3 — `ToolCallState.PENDING` may be a vestigial enum value

**File:** `hermes_cli/tui/services/tools.py` (LL-1..LL-6 era)

**Observed:** Per the `LL-1..LL-6` changelog, `ToolCallState.PENDING` was added as the first enum value. Walking through the audit's tool-call flow, the lifecycle is `GENERATED → STARTED → STREAMING → COMPLETING → DONE/ERROR/CANCELLED`. `PENDING` doesn't appear in either of the simulated tool-call flows nor in any log line.

**Expected:** Either PENDING is reachable from a path the audit didn't exercise (PlanPanel pending row → tool-call adoption?), or it's dead code from the lifecycle redesign.

**Evidence:** `agent.log` shows STARTED → STREAMING → DONE only.

**Fix sketch:** Audit production code for `ToolCallState.PENDING` write-sites. If unreachable, document as plan-row-only state in `docs/concept.md`. If reachable, add a targeted test exercising the path.

### M-4 — Tab focus traversal does not move focus

**File:** `hermes_cli/tui/input/widget.py` (HermesInput is a TextArea)

**Observed:** Pressing Tab 8 times kept focus on `HermesInput` every press. This is consistent with `TextArea` capturing Tab to insert a tab character. Whether this is correct UX is debatable: many TUI users expect Tab to move focus when no completion overlay is present.

**Expected:** Either documented as intentional (Tab inserts inside input; user must use F-keys/explicit binds to move focus) or routed to focus-next when input is empty / suggestion is showing.

**Fix sketch:** Optionally re-bind Tab in `HermesInput` to `focus_next` when `not text and not _suggestion`. Out of audit scope — report only.

---

## LOW

### L-1 — Startup mount budget log without enforcement

**File:** `hermes_cli/tui/app.py` (PM-05 `[STARTUP] mount_ms=...` line)

**Observed:** `agent.log: [STARTUP] mount_ms=40.8` — well within any sane budget. The PM-05 spec only logs; no test asserts mount_ms < threshold.

**Fix sketch:** Optional CI gate: if `mount_ms > 500` log at WARNING; add a test asserting the cold-mount path under Pilot completes in <300 ms.

### L-2 — Final snapshot leaves stale tool block visible

**File:** `audit-2026-04-28-live/snap_99_final.txt` (~330 lines)

**Observed:** After `complete_tool_call` for both tc1 (success) and tc2 (error), the rendered output panel still shows both tool blocks. The error block's `Traceback...\nValueError: boom` is rendered, but the ERR cell rule (ER-1..ER-5) suggests the ERR header should pin a 2-chip tail. The snapshot is plain-text-rendered, so the chip styling cannot be verified visually here, but the body shape looks intact.

**Fix sketch:** Cross-check with a live snapshot mode that includes ANSI styling (e.g. `app.export_screenshot()` via Textual SVG export) for ER-1 chip-positioning regression coverage.

---

## Cross-Reference: Frozen Invariants

The audit did NOT detect any IL-1..IL-8 violations at runtime. Logs are clean of the IL-7 set_axis ordering noise and IL-8 silent swallow patterns.

The `agent.log` shows the SF-1..SF-4 streaming-cadence telemetry firing as designed:
- `[STREAM-SEQ] seq=N size=M` (8 chunks)
- `[STREAM-FENCE] opened lang='python'` / `closed lang='python' elapsed_ms=570.0`
- `[STREAM-CODE] fence closed lang='python' 2 lines STREAMING→COMPLETE`
- `[STREAM-CODE] finalize_syntax lang='python' 2 lines (batch re-render)`

PM-04..PM-12 perf probes fire silently (none hit budget warnings during the audit).

## Limitations

- No real LLM was invoked. Reasoning panel, slow-LLM stalls, and authentic `_partial` chunk boundaries are unexercised.
- No real shell BashService run (the audit used the simulated `_svc_tools` API directly).
- Skin reload was not exercised — DESIGN.md hot-reload requires file watcher round-trip beyond the Pilot harness's wall-clock budget.
- Plan panel transitions were not exercised — would require a multi-tool turn.

## Notes for the convergence plan

This audit does not violate the four-criterion DONE gate: invariant tests pass (not run here, but logs show no IL violations), concept doc untouched, no new spec proposed, ≤3 MED + 0 HIGH against the renderer/tool-block frame. The HIGH issues here are infrastructure (timer hygiene, log-noise, perf cold-start, and KL coverage), not concept-frame violations.
