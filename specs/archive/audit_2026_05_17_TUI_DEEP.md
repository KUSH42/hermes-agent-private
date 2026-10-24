# Hermes Textual TUI — Deep Audit Report

**Date:** 2026-05-17
**Status:** **ALL 7 SPECS IMPLEMENTED 2026-05-17** — see §7 below
**Branch:** `feat/textual-migration`
**Scope:** entire TUI surface — `hermes_cli/tui/` (196 Python files, ~2500-line `app.py`, 1261-line `hermes.tcss`)
**Method:** 6 parallel Opus subagents, one per surface, each reading their files end-to-end against the concept docs + CLAUDE.md rules. No code modified during audit.

## 0. Outcome (post-implementation, 2026-05-17)

- All 7 fix specs IMPLEMENTED. Test results: `tests/tui/test_invariants.py` **219 passed, 0 failed, 0 skipped** (post-fix). New spec test suites **97 passed**.
- Convergence clock running from 2026-05-17. Don't re-open audits before 2026-05-30 unless invariant gate goes RED.
- Cache wiped after Spec F skin-token changes (per `feedback_delete_startup_cache.md`).
- One latent issue surfaced during verification: `overlays/_legacy.py:646` triple-quoted string contains the `il-glyph-exempt` comment as string content (DeprecationWarning + leaks comment text into rendered help). Non-trivial fix — added to MED triage list for Spec H follow-up wave.

## 1. Severity rollup

| Surface | Part file | Issues | HIGH | MED | LOW |
|---|---|---:|---:|---:|---:|
| Core app + lifecycle | `audit_2026_05_17_part_core.md` | 46 | 9 | 24 | 13 |
| Tool block subsystem | `audit_2026_05_17_part_tool_blocks.md` | 30 | 2 | 13 | 15 |
| Composer + input | `audit_2026_05_17_part_composer.md` | 31 | 5 | 14 | 12 |
| Output panel + widgets | `audit_2026_05_17_part_output_rendering.md` | 32 | 5 | 12 | 15 |
| Skin + CSS + theme | `audit_2026_05_17_part_skin_theme.md` | 23 | 4 | 8 | 11 |
| Animation + overlays | `audit_2026_05_17_part_anim_overlays.md` | 19 | 8 | 7 | 4 |
| **Total** | | **181** | **33** | **78** | **70** |

## 2. Cross-cutting themes

Five patterns recur across surfaces and should be treated as systemic, not local:

### 2A. Silent except blocks (CLAUDE.md exception rule)
The rule is unambiguous: every `except` re-raises, logs with `exc_info=True`, or carries an explicit one-line comment. Audit found violations across **every surface**:
- Core: CORE-1, CORE-3, CORE-7, CORE-8, CORE-13, CORE-15 (+ 6 more MED)
- Tool blocks: TB-22 (lost traceback after catch), TB-15, TB-19
- Composer: CMP-2, CMP-29, CMP-23
- Output: OUT-23 (lying comment), OUT-24, OUT-25, OUT-26 (+ ~8 boilerplate copy-pasted comments in `message_panel.py`/`renderers.py`)
- Animation/overlays: OVL-7, OVL-9, ANIM-13

**Owner of fix:** Cross-cutting hygiene spec, plus widen `tests/tui/test_invariants.py` IL-8 gate to cover all six owner paths (currently only some).

### 2B. Invariant gate (`test_invariants.py`) is RED on five gates
**TB-1** is the biggest blocker. Per CLAUDE.md done-criterion (1), the tool-block convergence 14-day clock cannot run while the gate is red. Five failing gates:
- ILEX-3 in `app.py`
- ILSuperChain-1 in `widgets/plan_panel.py`
- ILRING-1 in `response_flow.py`
- ILSTREAM-1, ILSTREAM-2 in `response_flow.py`

Plus **TB-30**: three IL-7 tests permanently `pytest.skip` after Spec 38 A1 — violates done-criterion (3).

### 2C. Concept-doc / implementation drift
- **TB-2 (HIGH):** `error_category` axis declared and read by ER header, but no code ever writes it — every ERR header renders literal `"unknown"`.
- **TB-8:** Browser KIND constants are bare strings, violating `ResultKind` enum contract.
- **TB-9:** Concept §"binary KIND" is vapourware — clause exists, code does not.
- **CMP-1 (HIGH):** Rev-search query is write-once on entry — never refines as user types, contradicting composer-concept §rev-search.
- **CMP-30 (MED):** `_update_autocomplete` doesn't early-return in REV_SEARCH/LOCKED as the doc claims.
- **OUT-1 (HIGH):** `OutputPanel.compose` omits `OutputPanelScrollBadge` — diverges from `reference_output_panel_mount_order.md`.

### 2D. Mount-order / lifecycle hazards
- **CORE-21:** `on_mount` focuses `#input-area` synchronously instead of via `call_after_refresh` — racy.
- **CORE-14 / CORE-23:** Service teardown order — `feedback` shuts down before other services that call `feedback.flash` during teardown.
- **OVL-1 (HIGH):** Interrupt overlay focus-capture happens AFTER visibility mutations — captured caller can be the just-focused overlay child Input.
- **OVL-3 (HIGH):** `BrowseMinimap` registers skin callback + scroll watch in `on_mount` but has no `on_unmount` cleanup.
- **CMP-8 / CMP-9 / CMP-10:** `_path_overlay_pending` not cleared on LOCKED entry — overlay can open mid-stream.
- **OUT-2:** Banner mount fallback path fragile.

### 2E. Timer / worker / resource leaks
- **CORE-32:** `_revert_timers` in CommandsService append-only — leaks for the lifetime of the app.
- **CORE-18:** `SessionIndex.write` schedules a timer requiring main thread, called from `@work(thread=True)` workers — latent `RuntimeError`.
- **ANIM-1 (HIGH):** `DrawbrailleOverlay` does NOT use `ManagedTimerMixin` — multiple timer handles (`_anim_handle`, `_auto_hide_handle`, SDF worker) with no chokepoint.
- **CMP-28:** `set_timer` not cancelled on attachment-bar unmount.
- **TB-LOW:** executor leaks in tool services.

## 3. Priority-ordered HIGH list (must-fix for ship-readiness)

The 33 HIGH issues, ordered by blast radius. Items marked  blocker block the tool-block convergence clock.

###  Convergence blockers (must land first)
1. **TB-1** — Fix the five RED `test_invariants.py` gates (ILEX-3, ILSuperChain-1, ILRING-1, ILSTREAM-1/2).
2. **TB-30** — Unskip the three IL-7 tests (or migrate sites and remove skip tags).
3. **TB-2** — Wire `classify_error` result into `ToolCallViewState.error_category` so ER cell header stops rendering literal `"unknown"`.

### User-visible defects (composer + rendering)
4. **CMP-1** — Rev-search query never updates as user types.
5. **CMP-2** — Rev-search no-match exit silently leaves draft.
6. **CMP-6** — GHOST→GHOST transition short-circuits legend wiring.
7. **CMP-7** — `_show_path_completions` clears list on every keystroke before debounce — overlay flicker, lost highlight.
8. **CMP-16** — Path-search per-directory cancellation has unbounded latency on wide dirs.
9. **OUT-1** — Scroll badge missing from `OutputPanel.compose` (divergence from mount-order spec).
10. **OUT-5** — `InlineProseLog._do_reflow` doesn't reset `_render_mode_cache` before super call — stale cell_px after resize.
11. **OUT-11** — `InlineProseLog.write` double-increments `_logical_count` / `_visual_row_offsets` for deferred writes.

### Lifecycle + teardown
12. **CORE-1** — `_pending_exec` swallow in `on_unmount` masks session-switch failure → dead app.
13. **CORE-3** — `echo_user_message` only catches `NoMatches`; non-NoMatches lost silently.
14. **CORE-14 / CORE-23** — Service teardown ordering: feedback shut down too early.
15. **CORE-18** — `SessionIndex.write` cross-thread RuntimeError.
16. **CORE-21** — `on_mount` synchronous focus race.
17. **OVL-1** — Interrupt overlay focus capture order bug.
18. **OVL-2** — Tools overlay self-dismiss disabled BINDINGS due to mixin invisibility (memory: non-DOMNode mixin BINDINGS invisible).
19. **OVL-3** — `BrowseMinimap` missing `on_unmount` cleanup.
20. **OVL-4** — Reference overlay focus restoration uses stale widget ref.

### Animation correctness
21. **ANIM-1** — `DrawbrailleOverlay` not using `ManagedTimerMixin` — timer leak surface.
22. **ANIM-2** — `BrowseMinimap.render_line` still reads stale `app._browse_anchors`/`app._browse_cursor` (BrowseService is owner per MMP-M4).
23. **ANIM-5** — `CharacterPacer` 3-strike stop leaves `_buf` populated; next `feed()` re-arms timer with dead state.
24. **ANIM-6** — `SDFBaker.get(ch)` unguarded dict lookup raises KeyError into overlay tick path on text-change race.

### Output rendering
25. **OUT-23** — `MessagePanel.show_response_rule` lying comment over metric-refresh swallow.
26. **OUT-24** — `LiveLineWidget._commit_lines except NoMatches: pass` with no log loses observability.

### Skin + theme
27. **SKN-1** — `$sub-agent-reasoning-text-color`, `$sub-agent-response-text-color` referenced in TCSS (lines 1164, 1169) but never declared — `UnresolvedVariableError` waiting to happen.
28. **SKN-2** — `@skin-optional` annotations in TCSS contradict `COMPONENT_VAR_DEFAULTS` — 10+ vars optional in TCSS, required in Python; `validate_skin_payload` warns every load.
29. **SKN-3** — `$primary-darken-3` shadows Textual auto-derived built-in, breaking skins that override `$primary`.
30. **SKN-7** — `docs/skins/example-skin.yaml` uses `drawille-canvas-color` (typo for `drawbraille-canvas-color`).
31. **SKN-8** — `running-indicator-hi-color` documented in `skin_engine.py` + example skin but never registered.

### Remaining
32. **CORE-7, CORE-8, CORE-13, CORE-15** — additional silent-except violations in core (grouped under cross-cutting fix).
33. **OVL-5, OVL-6** — overlay-related HIGH items (see part file).

## 4. Notable strengths (cross-cutting)
- Axis-bus chokepoint discipline in tool blocks is solid; IL-6 renderer-purity gates green.
- Tool-block HERO ineligibility ceiling, two-tier stall extraction, ERR-sticky latching all hold.
- Composer single-write-site ASSIST discipline + token-bump invalidation work correctly.
- `_visual_row_offsets` incremental discipline is mostly correctly applied (one deferred-write break: OUT-11).
- ANSI bg-strip FG-corruption fix from earlier session is intact (memory recall verified at `cli.py:228-234`).
- Concept docs are unusually rigorous — the redundant-signal table approach catches contract drift in review.
- Service-extraction pattern (BrowseService, FeedbackService, WatchersService) is cleanly applied where used.

## 5. Recommended workstreams (spec layout)

Issues group naturally into 7 specs sized to split criteria (≤2 subsystems, ≤35 tests each). All drafted as **DRAFT** in `/home/xush/.hermes/`:

| # | Spec | Status | Commit |
|---|---|---|---|
| A | invariant-restore (TB-1, TB-30, TB-2) | IMPLEMENTED | `0ff77db28` |
| B | composer-defects (CMP-1, 2, 6, 7, 8–11, 16) | IMPLEMENTED | `73594d5c3` |
| C | output-mount (OUT-1, 5, 8, 11, 23, 24) | IMPLEMENTED | `73594d5c3` |
| D | core-lifecycle (CORE-1, 3, 14, 18, 21, 23, 32) | IMPLEMENTED | `73594d5c3` |
| E | overlay-anim (OVL-1–4, ANIM-1, 2, 5, 6) | IMPLEMENTED | `73594d5c3` |
| F | skin-theme (SKN-1, 2, 3, 7, 8 + dead TCSS) | IMPLEMENTED | `73594d5c3` |
| G | exception-hygiene + IL-8 widening | IMPLEMENTED | `00a7315f4` |

Implementation order: **A → (B, C, D, E, F in parallel) → G**. A unblocks convergence; G is the closing hygiene pass that catches any new silent-except introduced during B–F.

## 7. MED follow-up candidates (Spec H — not yet drafted)

From the ~78 MED issues, these are the load-bearing ones worth a future wave:
- **TB-8** — Browser KIND constants are bare strings, violating `ResultKind` enum contract.
- **TB-10** — `_STREAMING_RENDERER_BY_CATEGORY` cache mis-caches `StreamingSearchRenderer` for JSON-kind search payloads.
- **TB-17** — `bind_children` depth=1 enforcement bypassed by groups not registered through broker.
- **TB-18** — `GroupOverflowChip(err_count=0)` always renders zero errors.
- **TB-22** — `_flush_pending` calls `logger.exception` after inner exception caught; traceback lost.
- **OUT-13** — `_ORPHANED_CSI_RE` eats markdown `[2K…]` content.
- **OUT-15** — ThinkingWidget re-activate races with `--reserved` rule.
- **OUT-16** — chroma sweep speed ignores `_chroma_hue_speed`.
- **CMP-30** — `_update_autocomplete` doesn't early-return in REV_SEARCH/LOCKED per concept doc.
- **CMP-14** — `/cmd/foo` falls to ABSOLUTE_PATH_REF.
- **`overlays/_legacy.py:646`** — surfaced during post-implementation verification; `_HEADER_CHIPS` triple-quoted string contains its `il-glyph-exempt` comment as string content (DeprecationWarning + visible help text leak). Fix requires either splitting the string assignment or relaxing the gate's same-line marker rule.

Defer until after 2026-05-30 (post-convergence window).

## 8. Files
- This master report: `/home/xush/.hermes/audit_2026_05_17_TUI_DEEP.md`
- Six part-audits: `/home/xush/.hermes/audit_2026_05_17_part_*.md`
- Seven fix specs: `/home/xush/.hermes/2026-05-17-tui-deep-fix-{A..G}-*-spec.md`
