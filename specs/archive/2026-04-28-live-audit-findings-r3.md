**Status:** DRAFT
**Date:** 2026-04-28 (round 3)
**Branch:** `feat/textual-migration`
**Commit baseline:** `45cc1cb39` (post-R2-H1 merge of `ad2506dd2`)
**Driver:** `/home/xush/.hermes/audit-2026-04-28-live-3/driver.py`
**Artifacts:** `/home/xush/.hermes/audit-2026-04-28-live-3/`

## Exec summary

10 flows, ~6 minutes wall-clock, ~80 log lines, 19 in-flow checkpoints, 12 keystroke JSONL rows. All 10 flows green at the harness level (no exceptions in `flow_results.txt`); all R1+R2 fixes verified in source AND in runtime evidence. Three new findings — **1 HIGH** (real silent swallow of every `_flash_header` action across both tool blocks) plus **1 MED** and **1 LOW**.

| Tier | Count |
|------|-------|
| HIGH | 1 (R3-H1) |
| MED  | 1 (R3-M1) |
| LOW  | 1 (R3-L1) |

The HIGH was found exactly the way live audits are supposed to find them: 6 DEBUG-level tracebacks in `agent.log` for swallowed `KeyError`s emitted from a `_flash_header` "best-effort" `except Exception: pass`. The bug is that the FeedbackService channel name is registered against `panel.id == None` at on_mount, but every flash call resolves the channel via the *current* `panel.id`, which is reassigned to `tool-tc1` by adoption (and even without adoption, every generated panel collides on the literal `None` key). Net effect: no `_flash_header(...)` call has ever produced a visible flash for an action button on a tool block in this branch, and the failure is completely invisible to operators.

## Round-1 + Round-2 verification table

| ID | Title | Spec / commit | Source check | Runtime evidence (R3) | Status |
|----|-------|---------------|--------------|------------------------|--------|
| R1 H-1 | `_spinner_timer` AttributeError on every `complete()` | `7ed7c0c44` | `execute_code_block.py:451` + `write_file_block.py:274` use `_stop_all_managed()` | `grep _spinner_timer agent.log` = 0 hits across 2 successful + 1 error tool call | **FIXED in `7ed7c0c44`** |
| R1 H-2 | LiveLineWidget engine-missing one-shot warning at WARNING | `7ed7c0c44` | `widgets/renderers.py:461-467` logs at DEBUG | 0 WARNINGs; 1 DEBUG `engine missing on first chunk; line rendered direct + buffered` on cold-start stream | **FIXED in `7ed7c0c44`** |
| R1 M-1 | `on_approval_state ENTER value_set=False` WARNING at startup | `2b5bb388c` | `services/watchers.py` — `_approval_state_seen` latch + DEBUG | 0 `WARNING ... on_approval_state ENTER`; 1 DEBUG `on_approval_state: initial fire-through (no approval pending)` | **FIXED in `2b5bb388c`** |
| R1 M-2 | `kitty_graphics` ioctl tracebacks on every probe in non-TTY | `2b5bb388c` | `kitty_graphics.py` — `_tty_unavailable` latch + ENOTTY/EBADF/EINVAL/25 short-circuit | 1 INFO `kitty_graphics: TTY unavailable (errno=25); skipping further probes this process`; 0 boot-time `TIOCGWINSZ` tracebacks; 2 shutdown DEBUG tracebacks (probe at exit before latch consulted) — handled noise | **FIXED in `2b5bb388c`** |
| R1 L-1 | `mount_ms` startup line without enforcement gate | `2b5bb388c` | `app.py:892-896` — WARNING when `>500.0`, else DEBUG | `[STARTUP] mount_ms=40.4` at DEBUG (under budget, gate applied) | **FIXED in `2b5bb388c`** |
| R2 H-1 | `ThinkingWidget._effect.render_tui` raises `ValueError` 6×/turn from `auto 87%` text-color | `ad2506dd2` | `widgets/thinking.py:73-79,415-426` — `_HEX_COLOR_RE` regex + `_normalize_hex` + `_DEFAULT_*` fallback + `_log.warning(..., exc_info=True)` | Held `agent_running=True` for 1.5s in flow 9 (≥10 ticks fired) — **0** `_parse_rgb`/`tick_label`/`render_tui` tracebacks in `agent.log` | **FIXED in `ad2506dd2`** |
| R1 H-3 | First-call adoption gap >500 ms `[TOOL-ADOPT-WARN]` | open | n/a | R3 cold-start `gap_ms=468.6` (R1: 573.1, R2: 774.1). **Now under 500 ms gate — no WARN fired.** Either real perf improvement (post-PM-04..PM-12 merge), env jitter, or the gate is right at the floor. Worth re-verifying on a contended run. | **NOT REPRODUCED in R3** (warn gate never tripped) |
| R1 H-4 | Keystroke log records nothing when no ToolPanel focused | open | KL recorder hooks remain only on `ToolPanel.on_key/on_click/on_mouse_*` | `~/.hermes/keystroke.jsonl` produced 12 rows in R3 because flow 10 explicitly mounted + focused a ToolPanel. Every row carries `block_id="unknown"` and `phase="unknown"` — the context resolver still finds no view-state for the synthetic-driver-mounted panel (see R3-M1). | **NOT FIXED** (recorder hook position unchanged) |
| R1 M-3 | `ToolCallState.PENDING` may be vestigial | open | n/a | Synthetic flow still goes STARTED → STREAMING → DONE/ERROR; PENDING never observed | **NOT EXERCISED** (no plan→tool path) |
| R1 M-4 | Tab focus traversal stays on `HermesInput` | open (intentional?) | n/a | R3 reproduced — focus chain `HermesInput × 8` | **NOT FIXED** (out of audit scope per R1) |
| R1 L-2 | Final snapshot leaves stale tool blocks visible | open | n/a | `snap_99_final.txt` still contains both completed tool blocks — needs styling-aware export to draw conclusions | **NOT EXERCISED** |
| R2 M-1 | Cold-start adoption gap regression to 774 ms | open | n/a | R3: 468.6 ms (under R2's 774 by 300 ms; under the 500 ms WARN gate). Either an improvement (likely from PM-04..PM-12) or environmental jitter. Still the slowest first-call path; no warn fired. | **NO LONGER REPRODUCING** (envelope shifted under gate) |

**Summary:** all six fixes targeted by R1+R2 fix specs are confirmed FIXED in source AND runtime. Five R1 items remain open (H-3 H-4 M-3 M-4 L-2). H-3 didn't fire its WARN this run; H-4's recorder hook is unchanged but the gap is now also visible at the keystroke-context layer (see R3-M1). Five R2 items: H-1 FIXED, M-1 envelope-shifted under gate.

## R3 new findings

### R3-H1 (HIGH) — `tool-header::*` FeedbackService channel is registered under stale panel id; every `_flash_header` silently fails

**Files:**
- `hermes_cli/tui/tool_panel/_core.py:295-298` (registration site)
- `hermes_cli/tui/tool_panel/_actions.py:402-413` (broken flash + silent swallow)
- `hermes_cli/tui/tool_panel/_completion.py:439-447` (same broken flash + silent swallow)
- `hermes_cli/tui/widgets/message_panel.py:630` (root cause: `panel_id` arg dropped on the floor)
- `hermes_cli/tui/services/tools.py:1297` (id-rename happens AFTER channel registration)

**Observed:** Six DEBUG tracebacks in `agent.log` from flow 10 (tool-panel keystroke exercises), one per action that calls `_flash_header(...)`:

```
2026-04-28 06:40:09,856 DEBUG hermes_cli.tui.tool_panel._actions:
   _flash_header suppressed: msg='(Enter) toggle'
Traceback (most recent call last):
  File ".../tool_panel/_actions.py", line 405, in _flash_header
    self.app.feedback.flash(...)
  File ".../services/feedback.py", line 273, in flash
    raise KeyError(f"FeedbackService: channel {channel!r} not registered")
KeyError: "FeedbackService: channel 'tool-header::tool-tc1' not registered"
```

The `except Exception: pass` at `_actions.py:412` and `_completion.py:446` swallows these at DEBUG. From a user perspective, every header-flash microcopy ("(Enter) toggle", "trace", "no block focused", "tail-follow N/A", "paths: nothing to copy", and the success-path "done" flash from `_completion.py`) is **rendered invisible** — silently swallowed, not re-routed.

**Root cause chain:**

1. `MessagePanel.open_streaming_tool_block(..., panel_id="tool-tc1", ...)` constructs the panel with `_ToolPanel(block, tool_name=tool_name)` at line 630 — the `panel_id` parameter is **never assigned to `panel.id`**. Only used as `_adj_anchors` key at line 642.
2. `ToolPanel.on_mount` runs at `_core.py:295-298`:
   ```python
   self.app.feedback.register_channel(
       f"tool-header::{self.id}",  # self.id is None at this point
       ToolHeaderAdapter(header),
   )
   ```
   → channel registered as `"tool-header::None"`. Confirmed empirically:
   ```
   channels: ['hint-bar', 'tool-header::None']
   ```
3. Later, `ToolCallService.start_tool_call` (`tools.py:1297`) does `view.panel.id = "tool-tc1"`. The DOM id moves; **the channel name does not**. There is no `watch_id` handler to re-register.
4. `_flash_header` resolves `f"tool-header::{self.id}"` → `"tool-header::tool-tc1"` → `KeyError` → swallowed.
5. **Even without adoption** (synthetic generated panels, tests, any path that doesn't hit the rename at line 1297), every panel has `panel.id == None` so all panels collide on the literal channel key `"tool-header::None"`. The second `register_channel` call clobbers the first; the first panel's `ToolHeaderAdapter` is leaked.

**Expected:** Channel registration uses a stable id (the `tool_call_id` or the eventual DOM id), OR the registration is delayed until after `panel.id` is assigned, OR the registration moves to a `watch_id` handler so the channel name follows the panel.

**Evidence:** all 6 KeyError tracebacks at `agent.log:23-67`. Empirical channel state at runtime (driver probe):
```
panel.id=None _plan_tcid=None  channels=['hint-bar', 'tool-header::None']
```

**Fix sketch:** In `MessagePanel.open_streaming_tool_block` line 630, pass `id=panel_id` to `_ToolPanel(...)` so the DOM id is set at construction; then `on_mount` registers under the correct key. Backstop: in `_core.py:on_mount`, defer the `register_channel` call to `call_after_refresh` (so adoption can complete) — or hook `watch_id(self, old, new)` to deregister the old channel + register the new one. Also: remove the `except Exception: pass` at `_actions.py:412` and `_completion.py:446` — the swallow is hiding the bug; either the lookup must succeed or the call site must short-circuit when the channel isn't registered.

**Fix-spec hint:** narrow scope (3 file edits + 1 watcher) + targeted test (`test_feedback.py` — assert channel survives id rename + flash succeeds after `start_tool_call`). Single spec, ~10 tests.

### R3-M1 (MED) — Keystroke recorder context resolver returns `block_id="unknown"` for every recorded keypress in this round

**File:** `hermes_cli/tui/tool_panel/_core.py:461-474` (`_ks_context`); `tool_panel/_keystroke_log.py:91-100` (consumer).

**Observed:** All 12 rows in `~/.hermes/keystroke.jsonl` from flow 10 carry:
```json
{"block_id": "unknown", "phase": "unknown", "kind": null, ...}
```
even though the panel was focused, two tool calls had completed (so `tool_call_id` exists), and density toggles fired correctly (recorded `"density":"trace"` after `shift+d`).

**Root cause:** `_ks_context` reads `self._view_state` first (None — never assigned), then `self._lookup_view_state()` which keys off `self._plan_tool_call_id`. That field is set at panel construction (`message_panel.py:631`) when `tool_call_id` is known on the open path, **but only the first time**. In the synthetic driver flow (and in any path that takes `start_tool_call` adoption), the value falls through and `_lookup_view_state` returns None.

This is a sibling of R3-H1: the panel keeps two non-trivial pieces of identity (its DOM id and its `_plan_tool_call_id`), both populated late, both used by separate subsystems, neither has a watcher. R3-H1 burned the FeedbackService; this one burns the keystroke recorder's context.

**Expected:** Either set `_plan_tool_call_id` at the same call site that assigns `panel.id` (i.e. the adoption path), OR derive `block_id` directly from `panel.id` in `_ks_context` (DOM id is the canonical identifier post-adoption), OR fall back to the first child block's `_tool_call_id`. The current resolver chain assumes a write that never happens for synthetic / streaming-only paths.

**Evidence:** `keystroke.jsonl` at `~/.hermes/keystroke.jsonl` — all 12 rows carry `"block_id": "unknown"`. Driver probe shows `_plan_tcid=None` post-completion.

**Fix sketch:** In `_ks_context`, after the existing chain, add a fallback:
```python
if block_id == "unknown":
    panel_id = self.id or ""
    if panel_id.startswith("tool-"):
        block_id = panel_id[len("tool-"):]  # peel "tool-" prefix → tool_call_id
```
This makes the recorder context follow the canonical DOM id once adoption sets it. Couple with R3-H1's fix (set `panel.id` at construction) — both bugs collapse into one.

**Fix-spec hint:** combine with R3-H1 spec; same root cause (panel.id timing), same fix surface.

### R3-L1 (LOW) — `kitty_graphics` shutdown-time DEBUG tracebacks still emitted after the TTY-unavailable latch trips

**File:** `hermes_cli/tui/kitty_graphics.py:176, 225` (probe sites).

**Observed:** Two DEBUG tracebacks at `agent.log:69-80` during pilot teardown:
```
2026-04-28 06:40:15,337 DEBUG hermes_cli.tui.kitty_graphics: kitty_graphics: kitty probe failed
Traceback ... termios.error: (25, 'Inappropriate ioctl for device')
2026-04-28 06:40:15,337 DEBUG hermes_cli.tui.kitty_graphics: kitty_graphics: sixel probe failed
Traceback ... termios.error: (25, 'Inappropriate ioctl for device')
```

These fire AFTER the boot-time INFO `TTY unavailable (errno=25); skipping further probes this process`. The R1 M-2 fix added a `_tty_unavailable` module latch that short-circuits pre-`tcgetattr` — but these two probe sites (`_apc_probe` line 176, `_sixel_probe` line 225) are reached at process exit on an unrelated code path (likely `_cell_px` → `image_size` cleanup), bypassing the latch.

This is genuinely DEBUG-level (not a regression of M-2 — the latch works; these two sites don't consult it). But the tracebacks are noise in `agent.log` that obscures real bugs during triage. Each is also a 5-line traceback for a known-handled condition.

**Expected:** Latch consulted at every probe entry. Add the same `if _tty_unavailable: return None` guard at the top of `_apc_probe` and `_sixel_probe`, before the `termios.tcgetattr` call.

**Evidence:** `agent.log:69-80` — two tracebacks, both at process teardown.

**Fix sketch:** Two-line addition at top of `_apc_probe` and `_sixel_probe`:
```python
if _tty_unavailable:
    return None  # latched at boot — no further attempts
```

**Fix-spec hint:** trivial; 2 LOC + 2 tests. Could fold into a tidy-up batch with similar audit follow-ups.

## Cross-reference: frozen invariants

No IL-1..IL-8 violations observed at runtime. `[STREAM-*]` cadence telemetry fires identically to R1/R2 (8 `[STREAM-SEQ]`, fence open at seq=4, close at seq=7, finalize_syntax once). PM-04..PM-12 perf probes silent — no budget warnings. No axis-bus ordering violations, no mount-order race markers.

`docs/concept.md` v3.6 frozen — no proposed clauses, no axis vocabulary changes. R3 findings sit cleanly inside existing surfaces (FeedbackService channel contract; keystroke recorder context resolver; module-level kitty latch). All within bug-fix scope of the freeze.

## Live-audit doc gaps

§3.4 of `live-audit.md` skeleton suggests `await pilot.pause(0.05)` between actions. R3's flow 9 needed a longer hold (`pilot.pause(delay=0.1)` × 15) to make the `ThinkingWidget` tick timer fire enough times to surface the now-fixed R2-H1 — worth noting that "1 pause" is insufficient for animation-tick coverage. Suggest a one-line addition: "for animation-tick coverage, pause ≥1.0 s while the relevant reactive state is held."

## Tier counts

| Tier | Count |
|------|-------|
| HIGH | 1 (R3-H1: feedback channel id stale → silent flash failures) |
| MED  | 1 (R3-M1: keystroke recorder context resolver returns "unknown") |
| LOW  | 1 (R3-L1: kitty_graphics latch bypassed at 2 probe sites) |

R1+R2 issues confirmed-fixed: 6 (R1 H-1, R1 H-2, R1 M-1, R1 M-2, R1 L-1, R2 H-1). R1+R2 issues still open: H-3 (no longer firing), H-4 (recorder hook unchanged), M-3, M-4, L-2, R2-M1 (envelope under gate).

## e2e seed update

`~/.hermes/keystroke.jsonl` now produced (12 rows). Schema confirmation:
- `event_type`, `ts`, `block_id`, `phase`, `kind`, `density`, `focused`, `key|action|widget|extra`.
- **block_id and phase are unreliable** (R3-M1) — replay tooling must not rely on them as join keys until R3-M1 is fixed.

Replay flow that now works end-to-end: focus ToolPanel → press density toggle → assert `density` row arrives + new density value. `~/.hermes/2026-04-28-e2e-seed-plan.md` from R1 still applies; one schema addition suggested: add `panel_dom_id` field so replay can disambiguate which panel a row belongs to even when `block_id` is unknown.
