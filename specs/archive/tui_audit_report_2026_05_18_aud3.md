# TUI Audit Report — AUD3 (2026-05-18)

**Branch:** `feat/textual-migration`
**HEAD at audit:** `01e6b7360`
**Method:** 6 parallel deep-audit subagents (Opus), one per surface; each read the
governing concept doc(s) before inspecting code; filtered out issues closed by
the AUD/AUD2/AUD2-ST/AUD2-SV waves landed earlier on this branch.
**Surfaces audited:** streaming + rendering · tool-blocks · app/lifecycle ·
composer/input · overlays/widgets/animation · services/skin/theme.

## Totals

| Surface         | HIGH | MED | LOW | Total | Per-surface report                  |
|-----------------|-----:|----:|----:|------:|-------------------------------------|
| Streaming       |    4 |  13 |   8 |    25 | `aud3_streaming.md`                 |
| Tool blocks     |    6 |  12 |  10 |    28 | `aud3_tool_blocks.md`               |
| App/lifecycle   |    3 |  12 |  11 |    26 | `aud3_app_lifecycle.md`             |
| Composer/input  |    3 |  12 |  10 |    25 | `aud3_composer.md`                  |
| Overlays/widgets|    4 |   9 |   7 |    20 | `aud3_overlays_widgets.md`          |
| Services/skin   |    4 |  11 |   9 |    24 | `aud3_services_skin.md`             |
| **TOTAL**       | **24** | **69** | **55** | **148** |                                 |

Per-surface reports carry the full issue catalog with file:line, fix sketch, and
test assertion for each finding. This master document only summarises top
findings and links them to fix specs.

---

## HIGH-severity highlights

These need fixing first. Spec dispatch in the next section.

### Streaming (`aud3_streaming.md`)

- **H-ST-1** — `_apply_write_to_log` tail-window rewrite calls `_prose_log.clear()`
  (global widget reset) then only re-emits the 32-line tail; earlier prose
  disappears from the rendered log while `_log_texts` still holds it.
  Violates streaming-concept I-3.
- **H-ST-2** — `_strip_trailing_emoji_shortcodes` + emoji regex tables duplicated
  verbatim in `response_flow.py` and `_dedup_utils.py` with a "keep in sync"
  comment. Exactly the drift M-SR-6 consolidation was meant to eliminate.
- **H-ST-3** — `commit_paragraph` advances `_logical_index` and appends to
  `_log_texts`/`_log_plains` whenever `write_fn` returns anything not `False`;
  `None` from a future variant silently breaks I-3.
- **H-ST-4** — `play_effects_async` busy-check race; two concurrent callers both
  pass `if self.app._suspend_busy: return False` before either sets the flag.

### Tool blocks (`aud3_tool_blocks.md`)

- **H-TB-1** — `action_retry` re-submits the whole user turn instead of a per-tool
  retry; concept §"Block-level key contract" line 629 is unimplemented.
- **H-TB-2** — `retry_count` increment uses a useless `set_axis` "validation"
  that early-returns on `old == value`; validates nothing and increments even
  on dead views.
- **H-TB-3** — `_tool_views_history_by_id` grows unbounded across turns;
  `lc_clear_turn_state` does not prune it, nor `_tool_views_by_gen_index` /
  `_pending_gen_by_name`.
- **H-TB-4** — Hint pipeline emits `"D density-cycle"` / `"Enter follow"` — no
  bracket-key form and exceeds the 14-char cap; violates concept §"Microcopy
  contract" rules 1 & 3.
- **H-TB-5** — `is_skill_tool("skill")` returns False (case-sensitive match on
  `"Skill"`); `_compose_skill_label` drops the suffix for the canonical
  lowercase registry entry.
- **H-TB-6** — `ToolCallState.PENDING` is declared and handled in 4 places but
  never emitted by the service.

### App/lifecycle (`aud3_app_lifecycle.md`)

- **H-AL-1** — `action_show_toast` does not exist; `resume_session` worker
  crash path raises `AttributeError` inside `call_from_thread`, silent in
  production logs.
- **H-AL-2** — `_guardrail_banners` and `_emitted_guardrail_keys` never pruned;
  per-session memory leak keyed by `(code, tool_call_id)`.
- **H-AL-3** — `OutputJSONLWriter._row_count` not re-synced after rotation;
  subsequent writes ratchet rotation every line (rotation storm).

### Composer/input (`aud3_composer.md`)

- **H-IC-1** — `_paste_source` never reset after `_on_paste`; blocks all
  subsequent middle-click pastes.
- **H-IC-2** — `_save_to_history` rollback can corrupt history when a stale
  cancelled worker reaches its `safe_call_from_thread` rollback.
- **H-IC-3** — `cursor_pos` getter uses graphemes; setter / `_location_to_flat`
  / `_history_load` use codepoints. Round-trip breaks on emoji and combining
  marks.

### Overlays/widgets (`aud3_overlays_widgets.md`)

- **H-OW-1** — `KittyRenderer._active_ids` set mutated outside the lock in
  `render`/`delete_sequence`; concurrent renders can collide IDs.
- **H-OW-2** — `InlineImage._prepare_tgp_async` reads `self.size.width` and
  `self.max_rows` from a worker thread (same pattern DA-A closed elsewhere).
- **H-OW-3** — `tte_runner.iter_frames` honors `frame_rate=0` and skips TTE's
  identical-tick dedup → 100k+ no-op frames.
- **H-OW-4** — `_GalleryPreview(Widget)` calls `self.update(frame)` but
  `Widget` has no `update()` method; silently swallowed every 0.5s.

### Services/skin (`aud3_services_skin.md`)

- **H-SK-1** — `WatchersService.start_workspace_tracker` worker calls
  `app._flash_hint` directly without `safe_call_from_thread`; only the outer
  try wraps the success path.
- **H-SK-2** — `ThemeService` has no `teardown()`; worker-thread
  `refresh_skin_consumers` deferred via `call_after_refresh` can fire after
  shutdown.
- **H-SK-3** — `WorkspaceTracker._session_meta` grows unbounded.
- **H-SK-4** — `hermes.tcss` declares both `$shimmer-dim` and
  `$spinner-shimmer-dim` at `#555555`; duplicate declaration leaves consumers
  reading whichever resolves first.

---

## Cross-cutting themes

1. **Worker-thread → DOM/reactive without `safe_call_from_thread`.** Surfaces
   again in `WatchersService.start_workspace_tracker` (H-SK-1),
   `InlineImage._prepare_tgp_async` (H-OW-2), `TTEWidget._run_animation`
   finally-block (M-OW-2), `MotionService.set_reduced_motion` (M-SK-3),
   `inline_prose._render` mutating module-global `_sixel_warned` (M-ST-2).
   DA-A closed the most-trafficked sites in May; the long tail is still
   accumulating.
2. **Per-turn / per-session caches with no prune in `lc_clear_turn_state`.**
   H-TB-3, H-AL-2, H-SK-3, M-TB-8. The lifecycle hook contract needs a
   single owner per cache (or an explicit "exempt" comment).
3. **Concept-doc drift after the v3.6 freeze.** H-TB-4 (microcopy contract),
   H-TB-5 (skill registry casing), H-TB-6 (PENDING never emitted), L-ST-4
   (`commit_paragraph` vs `_commit_with_ring` alias still preferred at 6 call
   sites). Worth one PR's worth of consolidation when freeze lifts.
4. **Silent exception swallows that leak through IL-EX gates.** The audits
   found 10+ new ones in service-init paths, modal teardown paths, and
   driver-write paths. Most need either a justification comment or a real
   `_log.exception` call.
5. **Codepoint/grapheme split in composer paths.** H-IC-3 + M-IC-5 + L-IC-7 are
   the same bug expressed at three different call sites. A single audit pass on
   "raw `str` slicing in composer" would catch them all.

---

## Specs

Six fix specs accompany this report. Each addresses the HIGH and most MED
items for one surface; LOW items are folded in where cheap, deferred otherwise.

| Spec       | Surface         | Addresses                       | Path                              |
|------------|-----------------|---------------------------------|-----------------------------------|
| AUD3-ST    | Streaming       | H-ST-1..4, M-ST-1..13, L-ST-1..8| `spec_aud3_st_streaming.md`        |
| AUD3-TB    | Tool blocks     | H-TB-1..6, M-TB-1..12, L-TB-1..10| `spec_aud3_tb_tool_blocks.md`     |
| AUD3-AL    | App/lifecycle   | H-AL-1..3, M-AL-1..12, L-AL-1..11| `spec_aud3_al_app_lifecycle.md`   |
| AUD3-IC    | Composer/input  | H-IC-1..3, M-IC-1..12, L-IC-1..10| `spec_aud3_ic_composer.md`        |
| AUD3-OW    | Overlays/widgets| H-OW-1..4, M-OW-1..9, L-OW-1..7  | `spec_aud3_ow_overlays.md`        |
| AUD3-SK    | Services/skin   | H-SK-1..4, M-SK-1..11, L-SK-1..9 | `spec_aud3_sk_services_skin.md`   |

Specs are sized so that each can be reviewed-then-implemented in a single
worktree. Concept-doc clauses are FROZEN through 2026-05-11 (lifted today,
2026-05-18) — none of the specs propose new clauses or a v3.7 bump.

---

## Notes for reviewers

- Every finding is filed with file:line and a concrete fix sketch in its
  per-surface report; read those before the specs.
- Subagents were told to **skip** issues already closed in AUD/AUD2/AUD2-ST/
  AUD2-SV waves and verified findings against current HEAD. A small false-
  positive rate (≤5%) is still expected. First spec-review pass should
  re-verify each issue against HEAD and drop stale ones.
- The four-criterion convergence gate (CLAUDE.md "definition of done") is
  unchanged; AUD3 implementation will reset its 14-day clock.
