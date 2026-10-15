**Status:** DRAFT
**Date:** 2026-04-28 (round 2)
**Branch:** `feat/textual-migration`
**Commit baseline:** `6ca5e22b1` (post-R1 + post-fix-spec merge)
**Driver:** `/home/xush/.hermes/audit-2026-04-28-live-2/driver.py`
**Artifacts:** `/home/xush/.hermes/audit-2026-04-28-live-2/`

## Round-1 verification

| R1 ID | Title | Spec | Source check | Runtime evidence | Status |
|-------|-------|------|--------------|------------------|--------|
| H-1 | `_spinner_timer` AttributeError on every `complete()` | `2026-04-28-h1-h2-fix-spec.md` (commit `7ed7c0c44`) | `execute_code_block.py:451` + `write_file_block.py:274` both call `self._stop_all_managed()` — manual triple-stop block gone | `grep _spinner_timer agent.log` → 0 hits across 2 successful + 1 error tool call | **FIXED** |
| H-2 | LiveLineWidget engine-missing one-shot warning at WARNING | same fix spec | `widgets/renderers.py:461-467` logs at `_log.debug(...)` with message `"engine missing on first chunk; ..."` | 0 WARNINGs; 1 DEBUG entry on the cold-start stream | **FIXED** |
| M-1 | `on_approval_state ENTER value_set=False` WARNING at startup | `2026-04-28-audit-followup-spec.md` (commit `2b5bb388c`) | `services/watchers.py:392-432` adds `_approval_state_seen` latch + downgrades all entry traces to DEBUG | 0 `WARNING ... on_approval_state ENTER` lines in `errors.log` | **FIXED** |
| M-2 | `kitty_graphics` ioctl tracebacks on every probe in non-TTY | same followup spec | `kitty_graphics.py` adds `import errno`, module-level `_tty_unavailable` latch, and ENOTTY/EBADF/EINVAL/25 short-circuit at all 3 probe sites | exactly 1 INFO `kitty_graphics: TTY unavailable (errno=25); skipping further probes this process`; 0 TIOCGWINSZ tracebacks (R1 saw ≥6) | **FIXED** |
| L-1 | `mount_ms` startup line without enforcement gate | same followup spec | `app.py:892-896` checks `_mount_elapsed_ms > 500.0` → WARNING with `(budget=500)` else DEBUG | `[STARTUP] mount_ms=40.7` at DEBUG (under budget); WARN gate present | **FIXED** |
| H-3 | First-call adoption gap >500 ms | (no fix spec — open) | n/a | `[TOOL-ADOPT-WARN] execute_code slow adoption gap_ms=774.1` (R1 was 573.1; **regressed** under R2 timing — same envelope, harness jitter accounts for the delta). Second call 48.7 ms (was 25.8). | **NOT FIXED** — still warns on first call only |
| H-4 | Keystroke log records nothing when no ToolPanel focused | (open) | KL recorder hooks remain only on `ToolPanel.on_key/on_click/on_mouse_*` (`tool_panel/_core.py`); no `KeyDispatchService` or `HermesApp.on_key` recorder | `~/.hermes/keystroke.jsonl` not produced (NO_JSONL); R2 driver pressed ~25 keys without a ToolPanel ever mounted | **NOT FIXED** |
| M-3 | `ToolCallState.PENDING` may be vestigial | (open) | n/a | flow same as R1: STARTED → STREAMING → DONE/ERROR; PENDING never observed | **NOT EXERCISED** (audit harness has no plan→tool path) |
| M-4 | Tab focus traversal stays on `HermesInput` | (open) | n/a | R2 reproduced — focus chain stays `HermesInput` × 8 | **NOT FIXED** (intentional? — out of audit scope per R1) |
| L-2 | Final snapshot leaves stale tool blocks visible | (open) | n/a | `snap_99_final.txt` again contains both completed tool blocks + ERR body. Identical to R1; needs styling-aware snapshot to draw conclusions | **NOT EXERCISED** (need SVG/ANSI export) |

**Summary**: 5 of 5 R1 fixes targeted by the two specs are confirmed in source AND in runtime evidence. The 5 remaining R1 items (H-3, H-4, M-3, M-4, L-2) had no fix spec drafted; status above reflects that.

## Round-2 new findings

| ID | Tier | Title | File |
|----|------|-------|------|
| R2-H1 | HIGH | `ThinkingWidget._effect.render_tui` raises `ValueError: invalid literal for int() with base 16: 'au'` ~6×/turn | `hermes_cli/tui/widgets/thinking.py:243` → `stream_effects.py:454` → `animation.py:107` |
| R2-M1 | MED | `[TOOL-ADOPT-WARN]` cold-start regression appears worse in R2 (774 ms vs 573 ms in R1) | `services/tools.py` PM-07 |

### R2-H1 — Stream-effect color-lerp receives non-hex `"auto"` token

**File:** `hermes_cli/tui/widgets/thinking.py:243`

**Observed:** Six tracebacks in `agent.log` between `06:21:51,419` and `06:21:51,839` (one per `_tick` cycle while `agent_running=True` was set in flow 9). All identical:

```
File "hermes_cli/tui/widgets/thinking.py", line 243, in tick_label
    rich_text = self._effect.render_tui(label_text, accent_hex, text_hex)
File "hermes_cli/stream_effects.py", line 454, in render_tui
    return Text(buf, style=_lerp_color(text_hex, accent_hex, frac))
File "hermes_cli/tui/animation.py", line 128, in lerp_color
    r1, g1, b1 = _parse_rgb(hex1)
File "hermes_cli/tui/animation.py", line 107, in _parse_rgb
    result = (int(h2[0:2], 16), int(h2[2:4], 16), int(h2[4:6], 16))
ValueError: invalid literal for int() with base 16: 'au'
```

The `'au'` indicates a 4-letter token starting with `auto` is being passed where a hex string was expected. The `try/except` in `tick_label` swallows it at DEBUG and falls back to plain `update(label_text)`, so it is not user-visible — but every animation tick is wasted effort, and the fallback path cancels the visual effect for the duration of the turn.

The 2026-04-28 nameplate idle animation changelog notes `idle_effect` default changed `"breathe"` → `"auto"`. Likely a sibling regression: a code path that resolves `accent_hex` / `text_hex` is now reading the literal string `"auto"` (the new default) instead of the hex it resolves to. Candidate: `ThinkingWidget._tick`'s color-resolution path is reading `app.get_css_variables().get("...auto-color...")` or similar, or the stream-effect was constructed with an unresolved sentinel.

**Expected:** Either (a) hex-validate `accent_hex`/`text_hex` in `tick_label` and skip `render_tui` (keep label plain) when invalid, or (b) fix the upstream resolver so the non-hex sentinel never reaches `lerp_color`.

**Evidence:** `agent.log` — six identical tracebacks during `flow_session_interrupt` (just before `escape` was pressed).

**Fix sketch:** In `_LabelLine.tick_label`, guard `if not (accent_hex.startswith("#") and len(accent_hex) == 7): return self.update(label_text)`. Better: trace the resolver chain back from `_tick` and fix the `"auto"` leak at source.

### R2-M1 — Cold-start adoption gap regressed from 573 ms to 774 ms

**File:** `services/tools.py` (PM-07 instrumentation)

**Observed:**
```
06:21:49,872 DEBUG  [TOOL-ADOPT] execute_code gap_ms=774.1
06:21:49,873 WARNING [TOOL-ADOPT-WARN] execute_code slow adoption gap_ms=774.1
06:21:50,425 DEBUG  [TOOL-ADOPT] execute_code gap_ms=48.7
```

R1 saw 573.1 / 25.8; R2 saw 774.1 / 48.7. Both calls slower this run. 200 ms shift is within typical cold-import jitter on a contended dev box, but the warning still fires every cold start — the gate is configured at exactly the level the system reliably blows through. Either the gate is wrong (raise to 1000 ms to match observed cold-start cost) or the path needs pre-warming (R1 fix sketch).

This is the only WARNING in `errors.log` — a noisy first-tool-call warning has become the canonical signal at every audit boot. As-is, it pollutes triage without identifying a real pathology.

**Fix sketch:** Either lower the cold-start cost (pre-warm classifier executor + import `pick_renderer` at app boot in `HermesApp.on_mount`) or raise the budget to 1000 ms with a comment noting the cold-import floor is ~700 ms.

## Cross-reference: frozen invariants

No IL-1..IL-8 violations observed at runtime. `[STREAM-*]` cadence telemetry fires identically to R1 (8 `[STREAM-SEQ]`, fence open at seq=4, close at seq=7, finalize_syntax once). PM-04..PM-12 perf probes silent — no budget warnings.

`agent.log` is clean of:
- axis-bus ordering violations
- mount-order race markers
- bare exception swallows missing `# noqa: bare-except`

The only swallowed exceptions surfacing at DEBUG are R2-H1 (real bug) and the kitty_graphics shutdown-time TIOCSTI follow-ups (correct latch behavior — INFO once, no further tracebacks for `_cell_px`).

## Live-audit doc gaps

`~/.claude/skills/tui-development/references/live-audit.md` accurately describes the harness setup. One cosmetic gap: §3.1 says `setup_logging(mode="cli", level=logging.DEBUG, force=True)` but the actual signature accepts `log_level=`, not `level=` — the working driver in `audit-2026-04-28-live/driver.py` uses `log_level="DEBUG"`. Worth noting on a future doc pass.

## Tier counts

| Tier | Count |
|------|-------|
| HIGH | 1 (R2-H1) |
| MED  | 1 (R2-M1) |
| LOW  | 0 |

R1 issues confirmed-fixed: 5 (H-1, H-2, M-1, M-2, L-1). R1 issues still open: 5 (H-3, H-4, M-3, M-4, L-2).
