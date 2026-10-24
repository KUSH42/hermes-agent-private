# Textual TUI Deep Audit — 2026-05-18 (post-AUD)

**Branch:** `feat/textual-migration` @ `cde1ab201`
**Method:** 8 parallel Opus subagents, one per subsystem, with explicit
exclusion of issues already closed by AUD waves 1-5 (specs A-L,
2026-05-18) and TDB waves 0-3 (specs A-J, 2026-05-17).
**Scope:** every file under `hermes_cli/tui/`.
**Auditor sources:** `/tmp/audit_app_lifecycle.md`,
`/tmp/audit_streaming_tools.md`, `/tmp/audit_body_renderers.md`,
`/tmp/audit_input_composer.md`, `/tmp/audit_overlays.md`,
`/tmp/audit_animation.md`, `/tmp/audit_theme_skin.md`,
`/tmp/audit_services_misc.md`.

---

## Roll-up

| Surface             | H  | M  | L  | Total | Spec      |
|---------------------|----|----|----|-------|-----------|
| App / lifecycle     |  3 | 12 |  8 |  23   | AUD2-AL   |
| Streaming + tools   |  3 | 15 |  4 |  22   | AUD2-ST   |
| Body renderers      |  3 | 10 |  7 |  20   | AUD2-BR   |
| Input / composer    |  5 |  8 |  5 |  18   | AUD2-IN   |
| Overlays            |  4 |  6 |  4 |  14   | AUD2-OV   |
| Animation           |  1 |  8 |  5 |  14   | AUD2-AN   |
| Theme / skin / OSC  |  0 |  6 |  7 |  13   | AUD2-TH   |
| Services + misc     |  0 |  7 |  9 |  16   | AUD2-SV   |
| **TOTAL**           | **19** | **72** | **49** | **140** | **8 specs** |

Today (2026-05-18) is the first day the `docs/concept.md` freeze window
permits new clauses; **none of the findings below propose new concept
clauses**. All issues are bugs against existing clauses, drift, or hygiene.

---

## Critical issues (HIGH, by surface)

### App / lifecycle

| ID | File:line | Summary |
|----|-----------|---------|
| H-AL-1 | `session_manager.py:86-106` | TOCTOU on `_unmounting` between read and timer arm in `SessionIndex.write` |
| H-AL-2 | `app.py:1430` | `on_workspace_updated` uses `'ov' in locals()` after a swallowed `NoMatches`; perf-alarm detail can lie |
| H-AL-3 | `session_manager.py:358-367,446-471` | `_NotifyListener` legacy `app=None` branch bypasses `call_from_thread`; cross-thread mutation risk |

### Streaming + tools

| ID | File:line | Summary |
|----|-----------|---------|
| H-ST-1 | `services/tools.py:391-408` | `_set_view_state` calls `set_block_state` (widget mutation) after lock release with no event-loop marshalling |
| H-ST-2 | `services/tools.py:1164-1177` | `append_tool_output` F-1 PHASE gate silently bypassed when `view is None` |
| H-ST-3 | `services/io.py:271-274` | `_handle_turn_abort` `put_nowait` on `asyncio.Queue` without `call_soon_threadsafe` |

### Body renderers

| ID | File:line | Summary |
|----|-----------|---------|
| H-BR-1 | `body_renderers/empty.py:41-46` | `started_at = ... or 0.0` collapses missing-value to 0.0; renders epoch-seconds elapsed |
| H-BR-2 | `body_renderers/json.py:21` | JSON collapse-threshold reads non-existent `app.config`; swallowed; threshold config is dead |
| H-BR-3 | `body_renderers/browser_console.py:33` | `_DEFAULT_LEVEL_STYLE = "default"` (str) used in `dict[str, Style]` map |

### Input / composer

| ID | File:line | Summary |
|----|-----------|---------|
| H-IN-1 | `input/_token_guard.py` (whole file) | Dead module after DA-F C4 (`_paste_in_flight` replaced it); still self-documenting as in-use |
| H-IN-2 | `input/widget.py:946-955` | Sanitize-cursor restore does not clamp against new (post-sanitization) line length |
| H-IN-3 | `input/_history.py:135,168-173,192-199` | History rollback restores list but not `_history_idx` on disk/scheduling failure |
| H-IN-4 | `input/widget.py:683-696` | `_first_input_seen.set()` fires for printables while `disabled=True` |
| H-IN-5 | `input/_history.py:546-561` | `update_suggestion` short-circuits on OVERLAY before checking `_rev_mode` |

### Overlays

| ID | File:line | Summary |
|----|-----------|---------|
| H-OV-1 | `overlays/interrupt.py:275,292,435` | InterruptOverlay double-push on `present(replace=)` / `present(preempt=)` paths |
| H-OV-2 | `overlays/interrupt.py:362` | `dismiss_overlay` pops modal without `_modal_registered` check on no-payload branch |
| H-OV-3 | `context_menu.py:252-292` | `show()` double-push race on rapid right-clicks; token-loser never pops |
| H-OV-4 | `context_menu.py:332-338` | Focus restore guarded by `app.focused is self` but `remove_class('--visible')` already dropped focus |

### Animation

| ID | File:line | Summary |
|----|-----------|---------|
| H-AN-1 | `anim_orchestrator.py:275-301,343-352` | `advance_carousel` never commits `engine_b` into `_current_engine_instance`; visible one-tick snap-back after crossfade |

### Theme / Services

No HIGH-severity issues. All findings are MED/LOW (lifecycle, hygiene,
type-contract drift).

---

## Medium-severity highlights

A flat list — full descriptions in the per-surface audit files.

**App / lifecycle (12):** dead `do_kill_session` duplicate; `_modal_stack`
pop leaves `--modal-suppressed` on popped overlay; `_flush_resize` not
gated on `_unmounting`; `_emoji_reload_worker` does no unmount check;
hand-curated `wire_hooks` loop drift; `auto_mini_mode` not persisted;
broad `Exception` in pane_manager (twice); `pop_modal` on
`status_error` swallow; agent-interrupt swallow on session switch;
unbounded `load_lines` read.

**Streaming + tools (15):** ISPD-1 still triplicated across three
commit wrappers (concept I-1 drift); `_pending_gen_arg_deltas`,
`_turn_tool_calls`, `_subagent_panels`, `_nested_child_panels_by_tool_call_id`
all leak across turns; `feedback.flash()` re-prunes registry on every
call; `microcopy_line` has no `ToolCategory.VISION` branch; preemption
fires two flashes back-to-back on the same channel; recursion-guard
warning lacks caller context; orphan `mark_plan_*` no-ops silently;
settled-suppression blocks ERROR/CRITICAL escalation; `complete()`
discards caller-built `duration`; `_classify_with_cancel` cancel-event
never re-checked; rewrite_append `write_fn` return value ignored;
shimmer computed then discarded on narrow terminal; `_CPYTHON_FAST_PATH`
asserts `put_nowait` is thread-safe with no runtime guard; `_flush_pending`
ordering relies on TextualTimer single-thread (undocumented).

**Body renderers (10):** `browser_console` hardcodes "white"; landmark
"bold cyan"; missing `il-glyph-exempt` on 🌐; `browser_navigate`
"Failed to click" for type/scroll/press; dead `colors is None` branch
in `shell`; `_LINK_COLOR_FALLBACK` hex always used in `search`; JSON
`{{}}` literal artefact; LogRenderer double-scan; missing `exc_info` in
`pick_renderer`; `diff.py` reaches `app._svc_theme` unguarded.

**Input / composer (8):** out-of-order batch with None cwd in path
search; symlinked-file leak to PreviewPanel; broad-except focus probes
in `keys.py`; ghost paints while disabled; double-dispatch of `app.on_key`;
duplicate `_path_overlay_pending` reset; `pop_drop_undo_state` ungate;
worker-thread mutation of `_history` rollback.

**Overlays (6):** MinSizeBackdrop dismiss is no-op + no `_modal_registered`
parity; deferred focus call after potential teardown; SkillPicker leaks
draft stash on `action_submit` raise; ContextMenu `on_blur` races
`on_click`; Tooltip mount retains reference on raise.

**Animation (8):** `_auto_hide_handle.stop()` bypasses managed-timer
contract (3 sites); SDF morph `_render_frame` no None-guard;
`CrossfadeEngine speed=0` permanent crossfade; SDF permanent-failure
re-instantiates fallback every frame; `"dna"` literal hardcoded in 5
fallback sites; `_make_trail_canvas` per-frame allocation; `flush()`
leaves `_reveal_failure_count`; CompositeEngine layer-cap warning fires
per frame.

**Theme / skin (6):** `apply_named_skin` walks consumers twice; OSC52
tmux wrap not double-escaping; kitty probe passes `str` to
`write_osc(bytes)`; `load_dict(None)` leaks watcher thread;
`_resolve_color` over-broad except; DESIGN.md `selection → boost`
fan-out drift.

**Services + misc (7):** mpv UNIX socket leak; `MotionService` thread-
safety via `assert` (stripped under `-O`); content_classifier swallows
`MemoryError`; emoji worker writes `_frames`/`_delays` cross-thread;
`SubAgentPanel.child_count` never decrements; SpinnerService
`_helix_frame_cache` unbounded; BashService passes `exit_code=None` on
`proc.wait` timeout.

---

## Low-severity issues (49)

Pooled across `AUD2-AL` / `AUD2-BR` / `AUD2-SV` follow-up sections.
Categories: stale comments, dead exempt rationales, missing
`il-glyph-exempt` tokens, narrow except cleanups, regex word-boundary
fixes, dead imports/constants/branches, key-collision documentation,
narrow type annotations, and one regex correctness call-out
(`error_taxonomy.py:30-31`).

Full list is in the per-surface audit files; spec drafts (below) carry
each ID with file:line and fix.

---

## Convergence implications

- Tool-block convergence clock (started 2026-05-16 from `a5e8b9bfa`)
  remains open. This audit produced **3 MED + 0 HIGH against the frozen
  concept** in the streaming/tool subsystem (M-ST-1 ISPD drift, M-ST-5
  VISION category drift, M-ST-8 orphan plan transitions). All three are
  drift from existing clauses, not new-clause requests. Criterion (4) at
  ≤3 MED / 0 HIGH remains green for the concept-owned surfaces.
- No invariant-gate regressions detected during audit. Criterion (1)
  unaffected.
- Concept doc edits limited to documentation drift (L-ST-4, L-ST-5,
  L-AN-3) — bug-fix edits to existing clauses, permitted under freeze.

---

## Spec set

8 drafts at `/home/xush/.hermes/`:

| Spec | File | Issues | Tests (est) |
|------|------|--------|-------------|
| AUD2-AL | `2026-05-18-aud2-a-app-lifecycle-spec.md` | 23 | 30 |
| AUD2-ST | `2026-05-18-aud2-b-streaming-tools-spec.md` | 22 | 32 |
| AUD2-BR | `2026-05-18-aud2-c-body-renderers-spec.md` | 20 | 24 |
| AUD2-IN | `2026-05-18-aud2-d-input-composer-spec.md` | 18 | 26 |
| AUD2-OV | `2026-05-18-aud2-e-overlays-spec.md` | 14 | 20 |
| AUD2-AN | `2026-05-18-aud2-f-animation-spec.md` | 14 | 18 |
| AUD2-TH | `2026-05-18-aud2-g-theme-skin-spec.md` | 13 | 14 |
| AUD2-SV | `2026-05-18-aud2-h-services-misc-spec.md` | 16 | 20 |

All start `Status: DRAFT`. Status moves to `APPROVED` only after the
spec-review loop completes per `/home/xush/.claude/CLAUDE.md` spec
review loop rules.

---

## Recommended wave plan

- **Wave 1 (parallel, ~3 specs):** AUD2-AL, AUD2-ST, AUD2-IN —
  highest-density HIGH severity, touch independent files.
- **Wave 2 (parallel, ~3 specs):** AUD2-BR, AUD2-OV, AUD2-AN — also
  independent.
- **Wave 3 (parallel, ~2 specs):** AUD2-TH, AUD2-SV — all MED/LOW,
  smaller surface.

Total estimated test count across the set: ~184 new tests; well under
the per-wave cap defined for prior AUD waves.
