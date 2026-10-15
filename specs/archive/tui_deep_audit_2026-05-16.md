# TUI Deep Audit — 2026-05-16

**Branch:** `feat/textual-migration` @ `6180eb5f9`
**Scope:** `hermes_cli/tui/` (~70k LOC across 6 surface audits)
**Method:** 6 parallel Opus subagent audits, read-only, against concept docs in `docs/`
**Concept doc freeze status:** lifted as of 2026-05-12 (was active 2026-04-27 → 2026-05-11). New v3.7 clauses still need explicit user approval per project rule.

---

## Executive summary

The TUI is in good overall shape. The concept-doc frame (PHASE × KIND × DENSITY for tool blocks, MODE × KIND × ASSIST for composer) is largely honoured in code. The largest issues are at the **seams** — concurrency holes, multi-block coupling, dead branches, and stale documentation versus shipped code.

**Tally (across all surfaces):**

| Severity | Count |
|---|---|
| HIGH | 14 |
| MEDIUM | 36 |
| LOW | 30 |
| Concept-doc drift items | 22 |
| Spec drift items | 6 |

**Top systemic risks (cross-surface):**

1. **Concept-doc drift on `docs/concept.md` v3.6** — Spec 38 A1 removed `streaming_kind_hint` but the doc still names it; preemption fires `REMOVED` not `CANCEL`; classifier 50ms budget unenforced in production; `_user_collapse_override` lives on the widget not view-state; SkinColors palette has 6 of 10 concept roles. Freeze just lifted — these are now editable.
2. **Skin/theme thread safety** — `_component_vars` is mutated under a lock by the watcher thread but read without the lock on the event loop in two hot paths (`css_variables` property, `validate_skin_payload` overrides splat). Race is real on hot-reload.
3. **Stale state copies in `app.py`** — `_browse_anchors` / `_browse_cursor` are re-initialised on `HermesApp` despite `BrowseService` owning them (violates `feedback_browse_service_anchor_owner.md`).
4. **Three contradictory tests on `child_panel.py` shim** — one asserts it must not exist, one asserts it has consumers, a third actively imports from it. Cannot be reconciled silently.
5. **Dead branches** — `_resolve_user_emoji` has 28 lines of unreachable code post-early-return; `tools_overlay.py:630` has dead `on_key(escape)`.

**Concept-doc freeze postscript:** today (2026-05-16) the freeze on `docs/concept.md` is lifted. Per CLAUDE.md, a v3.7 bump or new clauses still need explicit user approval before writing begins.

---

## HIGH findings (14)

### Tool block subsystem (`docs/concept.md` v3.6)

- **H-TB-1** — `PlanSyncBroker` is a single-method shim; the broker contract (bind_children, ToolGroupState aggregation, 30ms debounce, ERR-sticky, group-cap) lives inside `ToolGroup` widget. Named owner ≠ real owner. `services/plan_sync.py:15-45` vs `tool_group.py:160-189, 708-731`.
- **H-TB-2** — Classifier 50ms budget unenforced in production. `_classify_with_timeout` exists (`services/tools.py:47-63`) but is only called from tests; live path `tool_panel/_completion.py:226` runs `classify_content(payload)` synchronously on the event loop.
- **H-TB-3** — Concept §SLR-3 still references `streaming_kind_hint` (lines 347-348, 491-497, 1052) but Spec 38 A1 removed it. Three IL-7 tests in `test_invariants.py:832-849` are skipped because the axis no longer exists.
- **H-TB-4** — Preemption fires `REMOVED` not `CANCEL` + no race-loser flash. `services/tools.py:933-943`. `ToolCallState.REMOVED` is not in concept PHASE vocab.
- **H-TB-5** — `_STATE_CHANGE_TONES` exemption (`{"focus", "err-enter"}`) is unreachable. `flash_error` uses `tone="error"`, no producer of `"focus"` exists. Settled blocks therefore have ERR flashes suppressed by FS-3 — opposite of contract. `services/feedback.py:82, 413-428` + `tool_blocks/_header.py:645-657`.
- **H-TB-6** — `_user_collapse_override` lives on widget (`tool_panel/_core.py:239`), not on `ToolCallViewState`. Concept §"User overrides" line 902-904 mandates view-state. Override dies on remount.
- **H-TB-7** — `SkinColors` palette has 6 of 10 concept roles (`accent_dim, surface, surface_alt, border` missing). No load-time rejection gate. Concept lines 298-310 say closed 10-role palette.

### Widgets / output panel

- **H-W-1** — Contradictory tests on `hermes_cli/tui/child_panel.py` shim: `test_arc2_hygiene.py:172-175` asserts it must not exist; `test_dead_code_sweep.py:280-286` asserts live consumers; `test_enter_binary_toggle.py:175,190,201,222` imports from it. Production has zero importers.
- **H-W-2** — `InlineMediaWidget._active_media_count` leak on unmount during playback. `widgets/media.py:226-280` — increment in `_start_playback`, decrement only in `_on_end`. Unmount during playback strands the counter; eventually trips `max_concurrent` permanently.
- **H-W-3** — PlanPanel wired into wrong pane vs spec. `pane_manager.py:42` doc says right pane; `app.py:1055` mounts into left. `start_collapsed_right` therefore collapses the context stub, not the plan panel.

### App / services / lifecycle

- **H-A-1** — `_browse_anchors`/`_browse_cursor` dead-written on `HermesApp` at `app.py:515-516, 2384-2385`. Owned by `BrowseService`. Violates `feedback_browse_service_anchor_owner.md`.
- **H-A-2** — `_resolve_user_emoji` (`app.py:1688-1716`) has 28 lines unreachable after early-return at line 1688.

### Overlays / animations

- **H-O-1** — `ContextMenu` has no Esc binding. Class docstring claims `on_key(escape)` dismisses; no `on_key` method, no escape Binding. `ModalOverlayMixin` BINDINGS invisible to subclasses (`feedback_textual_mixin_bindings_invisible`). `context_menu.py:109, 135-139`.

### Skin / theme / CSS

- **H-S-1** — Thread-unsafe iteration of `_component_vars` in `validate_skin_payload` overrides path (`theme_manager.py:582-583`). Watcher thread mutates under lock; reader splats without lock. Race on hot-reload.
- **H-S-2** — Same race in `css_variables` property (`theme_manager.py:926`) — called per-frame at ~15 FPS by drawbraille animation via `_resolve_color`.
- **H-S-3** — Five dead widget selectors in `hermes.tcss:1158-1168` (`InputSection`, `SectionDivider`, `AgentThought`, `ToolSequence`, `AgentFinalResponse`). Zero production references.

---

## MEDIUM findings (36 — grouped)

### Tool block subsystem

- M-TB-1 `THRESHOLDS["GROUP_CAP_*"]` defined but unused in production (`tool_panel/layout_resolver.py:48-50`).
- M-TB-2 `HERMES_TUI_TRACE_BUDGETS` env flag documented in concept line 479; absent from code.
- M-TB-3 Three concept-cited test files do not exist: `tests/perf/test_axis_budgets.py`, `tests/tui/test_cube_reachability.py`, `tests/tui/test_resolver_matrix_coverage.py`.
- M-TB-4 `ResultKind` lacks `BINARY` and `SHELL` from concept KIND vocabulary; `BinaryRenderer` not implemented; `shell` carried by `ToolCategory` (axis confusion).
- M-TB-5 `ToolCallState.PENDING` + `REMOVED` not in concept PHASE vocab.
- M-TB-6 `COMPLETING` PHASE state defined but never written. Subscribers never see it.
- M-TB-7 `_classify_with_timeout` is dead production code.
- M-TB-8 `_next_kind_label` cycle disagrees with `_build_cycle_kinds` (`tool_panel/_actions.py:22-32` vs `643-653`).
- M-TB-9 `RendererKind` excludes `SEARCH` and `EMPTY`; streaming-time vs terminal-time cycle skew.
- M-TB-10 SLR-1 ERR phase rhythm class never set (no `tool-panel--phase-err` CSS hook).
- M-TB-11 `FeedbackService.lc_dismiss_turn_warning_banner` accesses `self.app` without explicit injection.
- M-TB-12 Header reads non-axis view-state fields (`error_category`, `is_error`) without watcher (`tool_blocks/_header.py:233-244, 481-489, 610-614`).

### Composer

- M-C-1 `_apply_assist_for_tests` is on production ghost-update path despite "for tests" name (`input/_history.py:61-70`).
- M-C-2 `_dym_hint_pending: tuple[str, float]` variable-annotation no-op evaluated every unknown-slash keystroke (`input/_autocomplete.py:138, 203`).
- M-C-3 BASH suppression of SLASH still described as "coincidental" in composer-concept §8 even though code explicitly guards (`input/_autocomplete.py:46-65`).
- M-C-4 `on_path_search_provider_batch` resolves request before token-key check; stale `_current_search_cwd=None` falls back to wrong base.
- M-C-5 `_handling_file_drop` window narrow; future watcher calling `load_text` from a reactive would bypass.
- M-C-6 Paste handler does not consult `_paste_guard`; race with middle-click + terminal paste.
- M-C-7 `update_suggestion` does not check `assist is OVERLAY/PICKER` before writing GHOST; future caller would silently tear down picker.

### Overlays / animations

- M-O-1 Thinking chroma gradient drifted from spec TW-CHROMA-1 (per-character sine sweep, no `dim` prefix). Spec still labelled IMPLEMENTED.
- M-O-2 `DrawbrailleRenderer._render_multi_color` adds trailing newline (1-line offset vs single-color path).
- M-O-3 `widgets/_stream_effect.py` swallows YAML/I/O failures with misleading `il-ex-1-exempt` comments; `open()` without context manager.
- M-O-4 `ReferenceModal` docstring says Esc inherited from mixin — contradicts mixin-bindings invisibility rule. Future subclass that trusts the comment loses Esc.
- M-O-5 `init_carousel` excludes nonexistent category `"System"` (`anim_orchestrator.py:364`).

### Widgets

- M-W-1 `CopyableRichLog._line_links` annotation `list[str]` but `None` appended.
- M-W-2 `PaneManager._apply_layout` `il-ex-1-exempt: swallow` comments on logging blocks (vocabulary mismatch — should be `route: warn-and-return`).
- M-W-3 `MpvController.start()` logs launch failure at debug only.
- M-W-4 `MpvController._ipc_send` silent total swallow with no log.
- M-W-5 `PlanPanel._on_planned_calls_changed` `il-ex-1-exempt` comments stale vs code paths.
- M-W-6 Spec `docs/project_output_pane_spec.md:14` says trailing pair; reality is trailing trio (`OutputPanelScrollBadge, LiveLineWidget, ThinkingWidget`).
- M-W-7 `InlineImage.on_unmount` does not reset `_image_id` in finally; double-unmount re-emits delete sequence to dead stdout.

### App / services

- M-A-1 Overlapping `shutdown()`/`teardown()` on `FeedbackService` — `shutdown_services` loop never calls `teardown`. Dead code.
- M-A-2 `except (NoMatches, Exception)` dead clause at `services/keys.py:105, 678`.
- M-A-3 Workspace tracker still on `HermesApp` (~270 lines at `app.py:1276-1542`). Clean extraction candidate to `services/workspace.py`.
- M-A-4 `_register_lifecycle_hooks` centralises 30+ registrations in app.py (brittle).
- M-A-5 Lifecycle teardown order silently swallows late hook fires post-shutdown.

### Skin / theme / CSS

- M-S-1 `$nameplate-decrypt-color`, `$accent-interactive` declared mid-file at `hermes.tcss:1100-1101` instead of top-of-file block.
- M-S-2 Duplicate `VarSpec` dataclass in `theme_manager.py:107` and `build_skin_vars.py:43` — breaks `isinstance` across modules.
- M-S-3 `_swap_source` invariant bypassed in `load()` rollback paths (`theme_manager.py:609-611, 619-621`).
- M-S-4 Dead TCSS `$var` declarations: `$body-indent`, `$pane-title-fg`, `$pane-divider`.
- M-S-5 Dead class selector `WriteFileBlock .--wfb-writing-hint` (`hermes.tcss:255-260`).
- M-S-6 `border-left` uses component vars at multiple sites; `docs/reference_tcss_variable_gotcha.md:68-72` says this is forbidden. Either retire the rule or fix the sites.

---

## LOW findings (30 — abbreviated)

See per-surface audit results (preserved in subagent transcripts). Highlights:

- Compat shims still imported (`_app_utils.py`, `_app_constants.py`, `_env.py`).
- `_ansi.py`, `_browse_types.py`, `child_panel.py` shims with no production importers.
- `_RAW_ANIMATION_LABELS` effectively dead post-filter.
- `tools_overlay.py:630` dead `on_key(escape)` branch.
- Inline `import os as _os_mod` repeated 6+ times in `app.py`.
- `register_skin_consumer` strong-ref leak in tests.
- `RuntimeError` swallow in `IOService.write_output` with inline (vs preceding-line) exempt marker.
- TCSS `$var` declarations for `css.get()`-only consumers — `_PYTHON_ONLY_COMPONENT_VARS` policy not applied.
- `load_skin(name)` skips `validate_skin_payload` — corrupt bundled skin silently installs.
- `_apply_overrides()` non-atomic update of `_css_vars` + `_component_vars`.
- Inline color hex literals in `tool_blocks/_block.py`, `_shared.py`, `_streaming.py` (potential IL-TOK-1 exemption gaps).
- `EmptyStateRenderer.build_widget` accepts but ignores `clamp_rows`.
- `_classify_with_cancel` cancel poll is one-shot — no real cancellation.
- `MpvPoller` may tick after widget unmount (no `is_mounted` guard).

---

## Concept-doc drift (22 items)

`docs/concept.md` v3.6 — freeze lifted as of 2026-05-12. Items to reconcile (see H-TB-* and M-TB-* above for cite lines):

| Clause | Drift | Disposition |
|---|---|---|
| §SLR-3 streaming KIND hint | removed in Spec 38 A1 | Bug-fix edit (strike + changelog) |
| §PHASE vocabulary | code has PENDING + REMOVED | Bug-fix edit or rename REMOVED→CANCELLED |
| §Preemption → CANCEL | code fires REMOVED, no race-loser flash | Code fix |
| §Failure modes classifier timeout | unenforced | Code fix |
| §Visual channel palette 10 roles | 6 of 10 present | Code fix + doc reconcile |
| §User overrides view-state | `_user_collapse_override` on widget | Code fix |
| §FS-3 settled ERR exemption | tone names mismatch | Code fix |
| §How budgets are measured | env flag + bench file absent | Doc demotion or implement |
| §Cube reachability tests | test file absent | Create or strike |
| §Sampling resolver matrix | test file absent | Create or strike |
| §ToolGroup / PlanSyncBroker | aggregation lives on widget | Refactor or doc reconcile |
| §Group overflow cap | thresholds unused | Code fix |
| §KIND `binary`, `shell` | absent in ResultKind | Doc edit or implement |
| §COMPLETING phase | never written | Code fix |
| §Multi-block rhythm ERR gap | no phase CSS class | Code fix |
| §Header 7-chip Miller cap | width-only gating | Add chip-count gate |

`docs/composer-concept.md` v1.2:
- §8 BASH suppression marked "coincidental"; code already explicit.
- §6 `--rev-search` host class drift §6 description.
- Line 147/194 OVERLAY source describes `--visible` CSS read; code reads `assist == OVERLAY`.
- Line 105 NORMAL · SLASH · OVERLAY legend mock not byte-exact with `LEGEND_ENTRIES`.
- Cross-surface coupling table doesn't document `_open_skill_picker` return-value rollback path.

`docs/spec_thinking_chroma_gradient.md` TW-CHROMA-1:
- Per-row vertical interp specified; per-character sine sweep with row phase implemented; `dim` prefix dropped.

`docs/project_output_pane_spec.md:14`:
- Trailing pair `[LiveLineWidget, ThinkingWidget]` documented; reality is trailing trio with `OutputPanelScrollBadge`.

`docs/reference_output_panel_mount_order.md:14`:
- Says all dynamic mounts use ThinkingWidget anchor; `_live_anchor()` actually has a fallback chain.

`docs/project_skin_palette_spec.md`:
- Still labelled `DRAFT 2026-04-24` despite SYN-1/2/3 implemented.

`docs/reference_hermes_skin_skill.md:15-21`:
- 5-step CSS-var checklist missing `_PYTHON_ONLY_COMPONENT_VARS` + bundled DESIGN.md regen.

`docs/reference_tcss_variable_gotcha.md:68-72`:
- `border-left` + component var rule contradicted by current code (see M-S-6).

---

## Test coverage gaps (consolidated)

New test files / extensions needed:

- `tests/perf/test_axis_budgets.py` — classifier ≤50ms, resolver ≤1ms, group aggregation ≤5ms/100 children, first-chunk ≤120ms, flash ≤16ms.
- `tests/tui/test_cube_reachability.py` — illegal cells refuse, transitions land in legal cells.
- `tests/tui/test_resolver_matrix_coverage.py` — boundary, signal, illegal-refuse, random sampling.
- `tests/tui/test_classifier_timeout_production.py` — H-TB-2.
- `tests/tui/test_settled_err_exemption.py` — H-TB-5.
- `tests/tui/test_preemption_cancel_flash.py` — H-TB-4.
- `tests/tui/test_view_state_collapse_override.py` — H-TB-6.
- `tests/tui/test_skin_palette_completeness.py` — H-TB-7.
- `tests/tui/test_plan_sync_broker_aggregation.py` — H-TB-1.
- `tests/tui/test_browse_service_anchor_invariant.py` — H-A-1.
- `tests/tui/test_resolve_user_emoji_dead_branch.py` — H-A-2.
- `tests/tui/test_context_menu_escape.py` — H-O-1.
- `tests/tui/test_theme_manager_hot_reload_race.py` — H-S-1, H-S-2.
- `tests/tui/test_tcss_dead_selectors.py` — H-S-3, M-S-4, M-S-5 (scanner-style invariant).
- `tests/tui/test_inline_media_unmount_count.py` — H-W-2.
- Composer: `_dym_hint_pending` annotation absence; stale-batch base-cwd; paste guard race; `update_suggestion` PICKER guard; `_refresh_placeholder` pre-mount; legend ↔ mock parity.

---

## Recommended spec set

The remediation plan is split into 6 specs by surface (one per audit). Specs live in `/home/xush/.hermes/` with the naming convention `2026-05-16-tui-audit-*-spec.md`:

1. **2026-05-16-tui-audit-tool-block-reconciliation-spec.md** — H-TB-1..H-TB-7 + M-TB-1..M-TB-12 (split into two specs if test count > 35).
2. **2026-05-16-tui-audit-skin-thread-safety-spec.md** — H-S-1..H-S-3 + M-S-1..M-S-6.
3. **2026-05-16-tui-audit-widget-leaks-spec.md** — H-W-1..H-W-3 + M-W-1..M-W-7.
4. **2026-05-16-tui-audit-overlay-bindings-spec.md** — H-O-1 + M-O-1..M-O-5.
5. **2026-05-16-tui-audit-app-services-cleanup-spec.md** — H-A-1..H-A-2 + M-A-1..M-A-5.
6. **2026-05-16-tui-audit-composer-polish-spec.md** — M-C-1..M-C-7.

Concept-doc edits to `docs/concept.md` are a separate, non-code task (the freeze just lifted; bug-fix edits are explicitly allowed, but v3.7 new-clause additions need user approval).

---

*Audit conducted by 6 parallel Opus subagents, read-only. All findings cite file:line. No code was edited.*
