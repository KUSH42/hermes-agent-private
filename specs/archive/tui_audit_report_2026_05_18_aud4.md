# Textual TUI — Deep Audit Report (AUD4)

**Date:** 2026-05-18
**HEAD audited:** `fc7975c38`
**Branch:** `feat/textual-migration` (worktree `impl-rsg-inline-ghost`)
**Auditors:** 8 parallel Opus subagents, partitioned by subsystem
**Predecessors:** AUD2 (140 issues, all IMPLEMENTED) and AUD3 (148 issues, all IMPLEMENTED). This pass deliberately does **not** re-raise issues closed by AUD2/AUD3.

---

## Executive summary

**Total findings:** 181 issues across 8 surfaces — **24 HIGH / 76 MEDIUM / 81 LOW**.

| Surface | HIGH | MED | LOW | Partial report | Spec |
|---|---:|---:|---:|---|---|
| App lifecycle | 3 | 6 | 5 | `audit_2026_05_18_v2/partial_app_lifecycle.md` | AUD4-AL |
| Streaming pipeline | 3 | 10 | 8 | `partial_streaming.md` | AUD4-ST |
| Tool blocks | 3 | 10 | 10 | `partial_tool_blocks.md` | AUD4-TB |
| Input / composer | 4 | 15 | 28 | `partial_input_composer.md` | AUD4-IC |
| Overlays / modals | 3 | 12 | 10 | `partial_overlays.md` | AUD4-OW |
| Skin / theme / TCSS | 2 | 5 | 4 | `partial_skin.md` | AUD4-SK |
| Animation / graphics | 3 | 8 | 8 | `partial_animation.md` | AUD4-AN |
| Services | 3 | 10 | 8 | `partial_services.md` | AUD4-SV |
| **Total** | **24** | **76** | **81** | — | — |

**Convergence status (tool block subsystem):** breached. Concept criterion (4) requires ≤3 MED / 0 HIGH; AUD4-TB found 3H/10M. Re-open the convergence plan.

---

## Cross-cutting themes

Patterns visible across multiple surfaces — each likely needs a horizontal sweep, not piecemeal fixes:

1. **Cache-invalidation completeness** — *(H-SK2-1, H-TB2-3, H-CMP-1, H-AN-3, L-SV-3)*. Multiple caches (`_css_variables_cache`, `_renderer_output_raw`, `_paste_in_flight`, `SDFBaker._bake_lock`, `osc8._get_cwd_cached`) have at least one writer that bypasses the invalidation hook. Remedy: centralise cache+invalidate in one method; AST-gate write sites.

2. **`call_from_thread` / `call_soon_threadsafe` misuse** — *(H-AL-1, H-SV-2, H-AN-1)*. `IOService.write_output` QueueFull `except` is dead code: `call_soon_threadsafe(put_nowait, ...)` schedules the put inside the loop, so the exception never returns to the worker. Same anti-pattern in BashService.kill and AnimationClock subscribe.

3. **`super()` chain and unmount discipline** — *(H-OV2-1/2/3, M-AN-6, M-SV-*)*. Modal stack and minimap state leak when widgets unmount through code paths that skip the registered hook (`_modal_registered` never set, `_browse_minimap` flag never cleared). Every mount path must go through the same helper.

4. **Concept-doc contract enforcement** — *(H-TB2-2, H-ST-1)*. `_format_hint` (14-char microcopy contract) defined but never called; the I-1 single-chokepoint AST gate covers 3 files when `output_panel.flush_live` is a separate writer. Contracts without gates decay.

5. **Worker generation tracking** — *(H-CMP-3, M-SV-*, M-OV2-*)*. History save, try_auto_title, ToolsScreen jump-to-panel race newer state because workers carry no generation token or skip the check before commit.

6. **Bounded queues / backpressure** — *(H-AL-3, H-CMP-2, M-AN-*)*. `_SessionNotification._queue`, `update_suggestion` (O(history) per keystroke), inline media TGP id pool all grow unbounded under sustained load.

---

## HIGH-severity standouts (top 10)

Most likely to cause visible breakage today:

1. **H-AL-1** `IOService.write_output` QueueFull handler is unreachable dead code — per-chunk drop accounting silently broken. `services/io.py:206-217`.
2. **H-TB2-1** `ToolCallState.PENDING` referenced after enum removal — `AttributeError` on every GENERATED/REMOVED/ERROR resolve. `tool_blocks/layout_resolver.py:527`.
3. **H-TB2-2** `_format_hint` defined but never called; `_collect_hints` bypasses it. Concept §Microcopy contract has zero enforcement.
4. **H-TB2-3** `_renderer_output_raw` read but never assigned — classifier always sees truncated body, demoting specialised KINDs to TEXT. `tool_blocks/_completion.py:210`.
5. **H-ST-1** `output_panel.flush_live` writes directly to prose log, bypassing the I-1 chokepoint (AST gate doesn't cover it).
6. **H-ST-2** `_apply_write_to_log` full-rewrite path destroys inline `ImageSpan` rows outside the tail window (STR2-2 violation).
7. **H-OV2-1** `MinSizeBackdrop` never pops from `_modal_stack` — `_modal_registered` never set. Stale stack entry forever. `app.py:1195`.
8. **H-OV2-2** `BrowseMinimap` permanently lost after session-resume — `remove_children()` deletes widget but `_browse_minimap=True` blocks remount. `app.py:2301`.
9. **H-CMP-1** `_on_paste` releases `_paste_in_flight` synchronously, defeating the AUD3 paste-lock; second middle-click fires parallel subprocess. `input_widget.py:891`.
10. **H-SK2-1** `_css_variables_cache` invalidated only in one path; hot-reload and `tm.load_skin` fallback leave it stale. `services/theme.py:217`, `overlays/config.py:776,894`.

Full HIGH list of 24 is in the per-surface partials.

---

## Per-surface partial reports

Full audit findings (Location / Problem / Fix / Test for every issue) live in:

- `audit_2026_05_18_v2/partial_app_lifecycle.md` (14 issues, 3H/6M/5L)
- `audit_2026_05_18_v2/partial_streaming.md` (21 issues, 3H/10M/8L)
- `audit_2026_05_18_v2/partial_tool_blocks.md` (23 issues, 3H/10M/10L)
- `audit_2026_05_18_v2/partial_input_composer.md` (47 issues, 4H/15M/28L)
- `audit_2026_05_18_v2/partial_overlays.md` (25 issues, 3H/12M/10L)
- `audit_2026_05_18_v2/partial_skin.md` (11 issues, 2H/5M/4L)
- `audit_2026_05_18_v2/partial_animation.md` (19 issues, 3H/8M/8L)
- `audit_2026_05_18_v2/partial_services.md` (21 issues, 3H/10M/8L)

---

## Recommended remediation plan

**Wave 1 (HIGH-only, parallelisable):** 8 specs AUD4-AL/ST/TB/IC/OW/SK/AN/SV, one per surface, each scoped to its HIGH issues. Use the worktree workflow (one worktree per spec); target 5–10 days.

**Wave 2 (MED sweep):** roll remaining MEDs into the same 8 specs OR split if any wave-1 spec exceeds ~35 tests (per `CLAUDE.md` split criteria).

**Wave 3 (LOW cleanup):** combine 81 LOWs into 1–2 housekeeping specs (AUD4-K rename/dead-code + AUD4-L doc/comment), mirroring AUD3 K/L pattern.

**Cross-cutting invariant gates** (would have caught the biggest patterns):
- **G1 — Cache-invalidation completeness:** every `_*_cache` write reachable from every invalidation site, AST-verified.
- **G2 — Modal-mount discipline:** every `push_modal` paired with `_modal_registered = True` on the same widget.
- **G3 — Threadsafe-put discipline:** `call_soon_threadsafe(put_nowait, ...)` is banned; `run_coroutine_threadsafe` is the only way to surface QueueFull to the worker.

---

## Methodology

- Each auditor read its full file scope and verified findings against HEAD `fc7975c38`. Memory entries were treated as historical context, not ground truth.
- Auditors were instructed to drop issues that AUD2/AUD3 closed; ~6 false positives caught at the partial-review stage are not in this report.
- The streaming auditor noted the worktree appeared empty in its view and audited against main HEAD; findings still apply since the worktree is downstream of `fc7975c38`.
- Severity: **HIGH** = user-visible breakage or silent data corruption today; **MED** = latent, hurts under load / unusual paths; **LOW** = dead code, doc drift, naming.
