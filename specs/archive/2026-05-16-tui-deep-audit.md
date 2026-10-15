# TUI Deep Audit — feat/textual-migration

**Date:** 2026-05-16
**Branch:** feat/textual-migration (HEAD bda0beedc)
**Method:** 7 parallel opus subagents covering 7 surfaces; report-only, no code changes.
**Scope:** 70,826 LoC across `hermes_cli/tui/`.

---

## Headline tally

| Surface | HIGH | MED | LOW | Notes |
|---|---|---|---|---|
| Composer / input | 0 | 10 | 8 | Concept doc §15 drift confirmed |
| Output pane / streaming | 2 | 2 | 1 | ANSI bg-FG + RichLog clear regressions clean |
| Animation / overlays | 0 | 2 | 4 | Chroma spec complete; modal-stack clean 8/8 |
| Services / threading | 0 | 3 | 5 | Browse ownership clean; only 1 worker missing outermost log |
| Skin / theme / CSS | 2 | 6 | 8 | + 1 dead validator gate |
| App.py + widgets + keys | 4 | 12 | 7 | OSC writer SVC3-8 contract widely bypassed |
| Tool-block (drift only) | 0 | 0 | 2 | v3.7 vocab fully implemented |
| **TOTAL** | **8** | **35** | **35** | |

---

## Cross-cutting themes

These show up in multiple surfaces and deserve single specs rather than per-site spec proliferation.

### T1 — OSC writer SVC3-8 contract bypassed (HIGH)
Surfaces: app+widgets H4, M7
- `_osc_writer.write_osc` is the canonical serialized path. Bypassed by:
  - `osc52.py:93` (raw `os.write`)
  - `kitty_graphics.py:190, 240`
  - `widgets/inline_media.py:373` (InlineImage `_emit_raw`)
  - `app.py:1392-1402` (`_write_osc` — takes `_osc_lock` but writes via `os.write`, bypassing WriterThread)
- Risk: interleaved escape sequences during concurrent image transmits + clipboard copies → terminal state corruption.

### T2 — Skin token bypass (HIGH)
Surfaces: skin H1, H2, M1–M6
- High-visibility skin-blind sites: `overlays/interrupt.py` countdown bar, `widgets/plan_panel.py` Now/Next colors.
- Mid-tier: streaming_microcopy fallbacks, renderers `#2d4a6e`, nameplate copy-paste hex chain.
- Doc gate `validate_skin_payload(warn_missing=True)` is dead (relies on `optional_in_skin=True` which is never set because COMPONENT_VAR_DEFAULTS stores bare strings).

### T3 — Exception discipline drift (MED)
Surfaces: composer M-discipline, services M2, M3, app+widgets M11, M12
- Pattern: `except Exception: pass` with `il-ex-1-exempt: swallow` tag, no `_log.debug(..., exc_info=True)`, and frequently a stale/copy-pasted reason comment.
- CLAUDE.md Rule 12 requires re-raise, log with exc_info, OR explicit comment that matches the actual swallow reason. The "explicit comment" loophole is being abused with copy-paste.

### T4 — Lifecycle/timer hand-rolling (MED)
Surfaces: animation M1, L1, L2, app+widgets H2, M3–M5, L3
- `TTEWidget` lacks `on_unmount` → worker leak
- `AssistantNameplate(Widget)` not `(ManagedTimerMixin, Widget)` — hand-rolled timer teardown
- `InterruptOverlay`/`ConfigOverlay` no on_unmount stopping timers (theoretical)
- `widgets/inline_media.py` reactive-init-before-super-init antipattern in 2 sites
- `turn_warning_banner` double-renders every mount

### T5 — App.py god-object (HIGH)
Surfaces: app+widgets H1, M1, M2
- 2654 lines, 132 methods, ~45 reactives
- `_app_*` mixin split flagged in comments at app.py:2343-2362 never completed
- Workspace tracker (1283-1317) admits in APP-M1 it should live in services/watchers.py
- Cross-cutting state (`_browse_*`, `_session_*`, `_workspace_*`, `_guardrail_banners`) lives on app despite owning services

---

## Per-surface details

### Composer / input (`hermes_cli/tui/input/` + adjacent)
Concept: `docs/composer-concept.md` v1.4. Single-write-site rule for `assist`/`suggestion` holds.

**MED bugs**
- M1 `action_history_prev` poisons next autocomplete dispatch on early return — `widget.py:898-915`
- M2 Concept §15 drift — `_draft_stash` not cleared at `action_rev_search` entry — `_history.py:215-245`
- M3 `_save_to_history` rollback skips mkdir-failure path — `_history.py:114-159`
- M4 `_path_overlay_pending` leaks across PICKER→NONE rollback — `widget.py:462-478`
- M5 `_completion_overlay_visible()` reactive-only vs `_path_overlay_pending` DOM-visible window — `_path_completion.py:117-119`

**MED smells**
- S1 Six-fold duplication of `status_ghost_suggestion` propagation try/except — `widget.py:413-461`
- S2 `_apply_assist` indirection via getattr leaks test scaffolding — `_history.py:61-73`
- S3 Narrow-width placeholder advertises missing `?` binding — `widget.py:340-343`
- S4 Two `_cancel_dym_timer` methods (one dead/shadowed) — `widget.py:273-277`, `_autocomplete.py:210-218`
- S5 `_handling_file_drop` invariant comment unenforced — `widget.py:186-189`

**LOW**: 8 polish items (exempt-comment vocab, double-strip quotes, dead theme read, etc.)

### Output pane / streaming
**HIGH-1** `CopyableBlock` (response prose log) never marked `set_streaming(True)/(False)` — reflow can race streamer. `message_panel.py:301-305`, `renderers.py:379-388/508-510`
**HIGH-2** `LiveLineWidget.flush()` drops `_buf` partial; only committed via `OutputPanel.flush_live()`. `renderers.py:754-777`
**MED-1** STR2-10 race regression in `scroll_end_if_pinned` — `output_panel.py:317-323` (does not snapshot scroll_state)
**MED-2** `_pending_during_reflow` overflow drops oldest one-at-a-time with log spam; oldest-drop in replay context = visible gaps. `prose.py:95-105`
**LOW** `_STALL_SUFFIX` strings + `_stall_markup` violate microcopy-voice ban on coloured prefixes. `streaming_microcopy.py:99-103, 113`

No regressions: ANSI bg-FG fix intact; RichLog clear() resets all 4 caches; StallLevel leaf module; dual-chokepoint OK.

### Animation / overlays
**MED-1** `TTEWidget` worker leak — no `on_unmount`, no worker cancel; iter_frames runs to exhaustion. `widgets/tte_widget.py:29-119`
**MED-2** `_AnimSurface._Shim` only forwards `.app`; engines reading `_current_phase`/`gradient` AttributeError, swallowed silently → fallback to dna. Whitelist currently safe but contract unenforced. `widgets/thinking.py:222-242`

**LOW**: AssistantNameplate not on ManagedTimerMixin; InterruptOverlay/ConfigOverlay no on_unmount timer stop; TTE cache no auto-invalidate on renderer code change; `_make_engine` swallows sdf_morph on_mount errors.

Chroma gradient spec — fully implemented. All 8 permanent overlays correctly use `_push_modal_on_mount=False`. Engine registry 28/28 aligned.

### Services / threading
**MED-1** `BashService._exec_sync` missing outermost try/except log — `bash_service.py:95-157`
**MED-2** `lc_clear_streaming_blocks` + sibling lifecycle hooks bare-pass with `il-ex-1-exempt: non-critical`; no `exc_info=True`. `lifecycle_hooks.py:228-237, 242-253, 255-264, 283, 298`
**MED-3** `keys.py:165, 410` silent swallows (line 410 = overlay position persist — user setting silently lost)

**LOW**: init order coupling app.py:644-666; headless_session.py uses `logger` not `_log`; `PlanSyncBroker.tick` raises KeyError on unbound parent; error_taxonomy missing OOM/ENOSPC/RO-FS; `_SessionsTab.refresh_sessions` mount-after-remove race (SessionBar already uses call_after_refresh defer).

Threading discipline solid (every @work body except M1 has outermost log). Browse ownership clean. No bare `except Exception: pass` found.

### Skin / theme / CSS
**HIGH-1** `overlays/interrupt.py:594-623` `_build_countdown_strip` entirely hardcoded hex (countdown bar, no skin path).
**HIGH-2** `widgets/plan_panel.py:158, 258` PlanPanel `#ffb454`/`#888888` not surfaced as skin tokens.

**MED**: `_legacy.py:538` bypasses resolved muted color (same method); `streaming_microcopy.py:66-67` runtime fallback; `renderers.py:898` bad fallback `#2d4a6e` (should be `#FFD700`); `completion_list.py:137` literal `Style(bgcolor=)`; `input_legend_bar.py:49-60` `slash-cmd-color` not in COMPONENT_VAR_DEFAULTS; `nameplate.py:122-168` multi hardcoded fallback chain.

**LOW**: 8 polish items including doc drift (`$reasoning-accent` cited but never declared).

**Dead gate**: `validate_skin_payload(warn_missing=True)` suppression relies on `optional_in_skin=True` which COMPONENT_VAR_DEFAULTS never sets.

Drift gate GREEN: COMPONENT_VAR_DEFAULTS ↔ hermes.tcss ↔ DESIGN.md in sync. App.theme reactive correctly aliased via `app.theming`.

### App.py + widgets + keybindings
**HIGH-1** app.py:1283-1317 `_init_workspace_tracker` worker lives on app, not services/watchers (APP-M1 admits).
**HIGH-2** turn_warning_banner.py:50-51 double-render every mount (on_mount + watch_count both `update()`).
**HIGH-3** plan_panel.py:494-515 `_show_chip` double-writes `#plan-chip-title` when pending>0.
**HIGH-4** OSC writer SVC3-8 contract bypassed (see T1).

**MED**: 12 items spanning init coupling, image bar O(N²), reactive-init-before-super, lifecycle, copy-paste exempt comments, plan panel watcher independence, type mismatch in `show_call` query.

**LOW**: 7 polish items.

### Tool-block (drift only, convergence window)
**DRIFT-LOW-1** `TIMEOUT` chip renders lowercase; concept table says uppercase. `error_taxonomy.py:17`, `_header.py:629`
**DRIFT-LOW-2** `ENETUNREACH` no `_REMEDIATION_BY_CATEGORY` entry; concept says `[r]etry`. `_header.py:92-101`

v3.7 vocab (PENDING/REMOVED, browser_* KINDs, GLYPH_SKELETON, HERO rule 4, two-tier stall) all implemented.

---

## What this audit did NOT cover
- Full pytest run (forbidden per project CLAUDE.md — 16+ min timeout).
- Tool-block subsystem fresh issues (convergence window blocks re-audit until 2026-05-30).
- Performance profiling (no perf bench run).
- Visual/UX regression testing (would require live terminal session).
- Concept-doc clauses for `agent/rich_output.py` (file does not exist; was speculative in audit brief).

## Suggested spec breakdown
See companion file `/home/xush/.hermes/2026-05-16-tui-audit-spec-set.md`.
