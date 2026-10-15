# Hermes TUI — Deep Audit Report

**Date:** 2026-05-13
**Branch:** `feat/textual-migration`
**Working dir:** `/home/xush/.hermes/hermes-agent`
**Predecessor:** `/home/xush/.hermes/tui_deep_audit_2026-05-02.md` (11 days prior)
**Method:** Five parallel Opus audit agents, each scoped to a TUI surface. Each agent verified prior fixes against current code and surfaced new issues; this report aggregates and ranks.

## Surfaces audited

| # | Surface | Files | Concept doc |
|---|---|---|---|
| 1 | Tool block subsystem | `tool_blocks/`, `tool_panel/`, `body_renderers/`, `tool_*.py`, `streaming_microcopy.py` tool consumers | `docs/concept.md` (FROZEN at v3.6 through 2026-05-11) |
| 2 | Composer / input / overlays / completion | `input/`, `input_widget.py`, `completion_*.py`, `overlays/`, `context_menu.py`, `tools_overlay.py`, `tooltip.py`, `path_search.py`, `fuzzy.py` | `docs/composer-concept.md` (active) |
| 3 | Streaming pipeline + response rendering | `response_flow.py`, `streaming_microcopy.py`, `inline_prose.py`, `content_classifier.py`, `partial_json.py`, `math_renderer.py`, `stall_level.py`, `agent_phase.py`, `cwd_strip.py`, `osc52.py`, `osc8.py`, `services/io.py`, `services/sessions.py`, `services/tools.py`, `services/tool_microcopy.py` | none (memory entries SR-*/SF-*/SK-*) |
| 4 | Animation + rendering | `animation.py`, `anim_engines/`, `anim_orchestrator.py`, `braille_canvas.py`, `character_pacer.py`, `drawbraille_*.py`, `sdf_*.py`, `_banner_*_cache.py`, `_tte_cache.py`, `tte_runner.py`, `kitty_graphics.py`, `media_player.py`, `preview_panel.py`, thinking widget paths | `docs/spec_thinking_chroma_gradient.md`, `docs/project_skin_palette_spec.md` |
| 5 | App shell + services + skin / theme + lifecycle | `app.py`, `_app_*.py`, `_env.py`, `services/*`, `skin_loader.py`, `build_skin_vars.py`, `theme_manager.py`, `hermes.tcss`, `session_manager.py`, `session_widgets.py`, `pane_manager.py`, `child_panel.py`, `sub_agent_panel.py`, `workspace_tracker.py`, `managed_timer_mixin.py`, `widgets/__init__.py`, `widgets/status_bar.py`, `docs/project_skin_palette_spec.md` | DESIGN.md + skin spec |

## Headline tally

| Surface | HIGH | MED | LOW |
|---|---:|---:|---:|
| 1 Tool block | 6 | 11 | 5 |
| 2 Composer / overlays | 8 | 12 | 4 |
| 3 Streaming | 6 | 13 | 6 |
| 4 Animation | 4 | 9 | 5 |
| 5 App shell / services / skin | 6 | 12 | 6 |
| **Total** | **30** | **57** | **26** |

**Verdict against the four-criterion convergence definition (CLAUDE.md):**

1. **Invariant gates green.** ✅ All ILxx tests pass in last run; gates have known holes (see EX-H1 / ILEX-3).
2. **Concept doc unchanged.** ✅ `concept.md` v3.6 freeze still in force. `composer-concept.md` unchanged.
3. **Targeted tests green per PR.** Presumed green (per recent merges).
4. **Audit produces ≤3 MED, 0 HIGH.** ❌ **FAILING.** 30 HIGH + 57 MED outstanding. Subsystem is not converged.

---

## Critical regression — modal arbiter ghosted

Surfaced independently by surface 2; verified by grep.

```
$ grep -n "def push_modal\|def pop_modal\|def top_modal\|_modal_stack" hermes_cli/tui/**/*.py
hermes_cli/tui/services/keys.py:168:           getattr(self.app, "_modal_stack", []),
hermes_cli/tui/services/context_menu.py:477:   left a stale entry in _modal_stack.
```

No definition of `HermesApp.push_modal`, `pop_modal`, `top_modal`, `has_focus_capturing_modal`, or `_modal_stack` exists in `hermes_cli/tui/app.py`. Every overlay (`overlays/_modal_mixin.py`, `context_menu.py:223,227,307`, `tools_overlay.py`, `skill_picker.py`, `reference.py`, `config.py`, `interrupt.py`) calls them through silent `try/except AttributeError: pass # graceful degrade`. Net effect:

- `_modal_stack` is empty at all times.
- `HermesInput.can_focus` / `on_focus` (widget.py:113-133) always permit focus despite overlays.
- `services/keys.py:168` reads an empty list for arbitration.
- Escape priority, focus suppression, and overlay stacking are all silently no-ops.
- The `--modal-suppressed` predecessor handoff (per spec MOD-1) never fires.

App-shell agent's verification that "modal arbiter is shipped" was wrong — confused by presence of `_modal_mixin.py` (the *consumer*) for presence of the API (the *producer*). The mixin exists and calls the API; the API itself is missing.

Apparent cause: deletion in a recent merge (likely commit removing ~1100 lines from `app.py`) without removing callers. This is the single most impactful HIGH in this audit because it silently invalidates ~6 prior commits' worth of overlay correctness work (FG-H1..M2, MOD-H1, OV-H1/H3).

---

## Cross-cutting smells (≥2 surfaces affected)

These are root causes. Fixing each collapses multiple findings.

### CC-1 — Modal arbiter API missing on HermesApp (surfaces 2, 5)
See section above. Restoring it is a one-place fix that closes COMP-AUDIT-H1, validates SK-PICKER paths (COMP-AUDIT-H2), and re-enables MOD-1 predecessor handoff (APP-M3).

### CC-2 — Axis bus violations re-emerged in `services/tools.py` (surface 1, prior CD-1)
Three writes mutate `view.*` directly, bypassing `_set_view_state` / `set_axis`:
- `services/tools.py:787` STARTED→STREAMING (highest-frequency PHASE edge)
- `services/tools.py:942` GENERATED→STARTED adoption (PlanSyncBroker silent)
- `services/tools.py:179` `user_kind_override` (no watcher fan-out; falls back to parent.parent header walk)

Concept §"Concurrency invariants" mandates `set_axis` as the choke-point. Three independent violators from the module that owns the contract is a strong signal that the abstraction is leaky / inconvenient. Recommendation: either lower the bar (allow direct writes if no watcher is registered, with debug log) or raise the bar (a `__setattr__` guard on `ToolCallViewState` that rejects writes to AxisName fields from outside `set_axis`).

### CC-3 — Persistent-counter failure latches (surfaces 4, partly 5)
`drawbraille_overlay._engine_failure_count`, `AnimationClock._subscriber_failures`, `CharacterPacer._reveal_failure_count`, `BashService._running` (effectively) — counters that monotonically increase and disable the subsystem at a threshold, never reset on success. Hours of correct frames don't clear three flakes spread across a session; the surface goes dark with no diagnostic. Fix once, copy the pattern.

### CC-4 — `clear()` contracts that drop fields silently (surfaces 3, 4)
`CopyableRichLog.clear()` resets 3 of 5 fields it should (memory rule `feedback_copyable_rich_log_clear.md`). Two production callers (`_apply_write_to_log`, `WriteFileBlock._rehighlight_body`) re-write after clear → `_source_ops` doubles → reflow on narrow resize duplicates lines. Two banner caches and an SDF cache have analogous mtime/hash gates with similar gaps.

### CC-5 — Worker exception discipline weakened by the gate that's supposed to enforce it
ILEX-3 (tests/tui/test_invariants.py:3392-3408) accepts any `ast.Try` as first statement of a `@work` body. It does **not** inspect except handlers. `except Exception: pass # il-ex-1-exempt` passes the gate while silently eating crashes (real example: `services/sessions.py:471` `resume_session`). The inline-rationale comment is also not validated. The gate is a stop-sign painted on a wall.

### CC-6 — `is_truthy_env` adoption stalled at 3 sites
TAUD-11 unified env-truthy parsing through `_env.is_truthy_env` to fix the `"false" → True` bug. Only `_tte_cache.py`, `_banner_geo_cache.py`, `_banner_data_cache.py` adopted. 30+ remaining sites use ad-hoc `== "1"` / `in ("1","true","yes")` forms with inconsistent vocabularies. `HERMES_DUP_TRACE=true` silently fails because `response_flow.py:860` only accepts `== "1"`.

### CC-7 — App-level timer & worker bodies still concentrated on `HermesApp`
`app.py` is 2701 lines / 193 defs / 9 classes; 5 `set_interval` calls, 5 `@work` decorators live here despite the existence of dedicated services. Not a correctness bug today but a recurring source of teardown gaps (APP-H1: `_metrics_h` not stopped; APP-L3: resize timer not managed) and inconsistent service shapes (`AppService` base is a 17-line stub with no `start()`/`stop()`).

### CC-8 — DESIGN.md ↔ TCSS drift unguarded (surface 5)
TAUD-10 added `_check_drift()` for hermes.tcss ↔ COMPONENT_VAR_DEFAULTS. The matching DESIGN.md component_vars sweep is not gated (memory rule `feedback_skin_design_md_overrides_tcss.md` is policy, not enforced). Bundled skin can silently override hex. Hex normalisation missing too (SK-H1) — `#fff` vs `#ffffff` raises false drift.

---

## Findings — surface 1: Tool block subsystem

Concept doc: `docs/concept.md` v3.6 (FROZEN). Prior CD-1..CD-7 mostly closed; IL-GAP-1 still open and joined by 2 new axis-bus violations.

### HIGH

```
[HIGH] AXIS-BUS-1 — services.tools.append_tool_output bypasses _set_view_state on STARTED→STREAMING
  Where: hermes_cli/tui/services/tools.py:786-787
  Concept §: Concurrency invariants (set_axis is the choke-point); PHASE transition model
  Problem: Raw `view.state = ToolCallState.STREAMING` skips _set_view_state, so the
    SLR-3 streaming_kind_hint clear path, PlanSyncBroker.on_view_state, and all axis
    watchers never fire on this transition. STARTED→STREAMING is the highest-frequency
    PHASE edge and is the one that bypasses the bus.
  Fix: Replace line 787 with self._set_view_state(view, ToolCallState.STREAMING).
    _set_view_state is RLock re-entrant from the event-loop thread (already verified).
  Tests: extend tests/tui/test_axis_bus_sweep.py with TestAB4StartedToStreamingPublishes.
```

```
[HIGH] AXIS-BUS-2 — _adopt_generated_view writes view.state = STARTED without choke-point
  Where: hermes_cli/tui/services/tools.py:942
  Concept §: PHASE transition model (transitions are idempotent on re-entry;
    set_axis publishes)
  Problem: Adoption of a GENERATED view into STARTED uses direct attribute assignment.
    No PlanSyncBroker tick (group state stays PENDING when its first child has actually
    started), no LL-5 adoption-flash hook, no _AxisWatcher dispatch.
  Fix: After populating ids, replace line 942 with
    self._set_view_state(gen_view, ToolCallState.STARTED) at end of adoption block.
  Tests: tests/tui/test_plan_sync.py — assert ToolGroupState transitions PENDING →
    RUNNING when first child is adopted.
```

```
[HIGH] IL-GAP-1 — set_user_kind_override still bypasses set_axis (re-opened from 2026-05-02)
  Where: hermes_cli/tui/services/tools.py:171-190
  Concept §: User overrides; Coupling table
  Problem: Helper writes view.user_kind_override = value directly and refreshes one
    header via parent.parent walk — the cross-widget reach that IL-1 forbids.
    Watchers cannot subscribe; consumers must poll.
  Fix: Add "user_kind_override" to the AxisName Literal at services/tools.py:142
    and route writes through set_axis. Delete the parent-walk in services/tools.py:182-190.
  Tests: tests/tui/test_axis_bus_sweep.py — watcher invoked with axis="user_kind_override";
    tests/tui/test_invariants.py::TestIL1SiblingPrivateReads — flag the deleted walk site.
```

```
[HIGH] SWAP-FALLBACK-RAISE — _swap_renderer fallback build_widget is unwrapped
  Where: hermes_cli/tui/tool_panel/_completion.py:273-280
  Concept §: Renderer dispatch / Failure modes
  Problem: After build_widget raises and FallbackRenderer is built at line 273-280,
    the fallback's own build_widget call at line 280 is unwrapped. If it also raises,
    the exception escapes the inner block; _body_pane._renderer was already reassigned
    to the unmounted fallback at line 279. State and view diverge.
  Fix: Wrap line 280 in try/except. On secondary failure, revert _renderer to the
    pre-line-260 value, do not mount, log at warning, return.
  Tests: tests/tui/test_concept_drift_fix.py::TestSwapRendererRawTextFallback.
```

```
[HIGH] SWAP-CLS-RESULT-DROPPED — fallback path discards real cls_result
  Where: hermes_cli/tui/tool_panel/_completion.py:274-276
  Concept §: Renderer purity rule 4; error category taxonomy
  Problem: TAUD-8 preserved cls_result identity in _footer.py:312/344/360 but the
    parallel _swap_renderer fallback at line 275 still constructs a _dummy_cls with
    confidence=0.0. The real classifier verdict is destroyed; the disclosure-band
    stamp and downstream "kind: TEXT (auto)" captions are wrong. Drift from
    just-landed TAUD-8 invariant.
  Fix: Use cls_result (parameter on _swap_renderer at line 250) instead of building
    _dummy_cls. Extend ILFALLBACK-1 invariant to scan _completion.py.
  Tests: extend tests/tui/test_invariants.py::TestILFallback1 to walk _completion.py.
```

```
[HIGH] COPY-KEY-MICROCOPY-DRIFT — capital-key bindings vs lowercase hint labels
  Where: hermes_cli/tui/tool_panel/_actions.py
  Concept §: Block-level key contract
  Problem: Bindings registered as `Y`/copy_input, `C`/copy_ansi, `H`/copy_html (cap-
    sensitive), but hint pipeline microcopy may render `[y]`, `[c]`, `[h]` lowercase.
    Microcopy lies to the user about the actual chord required.
  Fix: Audit _actions.py for "[y]"/"[c]"/"[h]" string literals; replace with caps
    matching the binding. Add a test comparing Binding.key chars with hint label
    parentheticals.
  Tests: tests/tui/test_lifecycle_legibility.py::TestKeyContractMicrocopy.
```

### MED

- `WORKER-OUTER-NO-WRAP` — `tool_panel/_footer.py:351-362` `_render_in_worker` body outside try: AttributeError on torn-down panel escapes silently. **Fix:** wrap entire body in try/except + `_log.exception`, finally-reset `_slow_worker_active`.
- `DENSITY-REASON-NO-AXIS` — `tool_panel/_core.py:431` `density_reason` direct write breaks single-source for header LL-1 caption. **Fix:** include in AxisName, or write before `set_axis(density)` with explicit ordering comment.
- `SWAP-OLD-RENDERER-COPYTEXT` — `tool_panel/_completion.py:283` calls `renderer.copy_text()` on the failed renderer post-fallback. **Fix:** route via `effective_renderer = fallback if fell_back else renderer`.
- `PENDING-SWAP-CLEARS-NO-LOG` — `tool_panel/_core.py:330-336` clears `_pending_renderer_swap` before swap success. **Fix:** clear only after successful swap.
- `STREAMING-PICK-RENDERER-CATEGORY` — `body_renderers/__init__.py:206-210` swallows TypeError silently. **Fix:** `_log.debug` with category repr.
- `FOOTER-FALLBACK-WORKER-EXC` — `tool_panel/_footer.py:335-347` `_slow_kill` builds fallback on event-loop with no exception wrap. **Fix:** try/except + `Static("(render failed)")` fallback.
- `FOOTER-NO-FALLBACK-CONFIDENCE-RESET` — `tool_panel/_footer.py:312,344,360` preserves disclosure-band stamp on fallback; user sees "low-confidence" when actual cause is render failure. **Fix:** `dataclasses.replace(renderer.cls_result, confidence=0.0)` and unset `_low_confidence_disclosed`.
- `FORCE-RENDERER-IMPORT-HACK` — `tool_panel/_actions.py:886` uses `__import__` for `ResultKind` despite TYPE_CHECKING import at top. **Fix:** real import.
- `PICK-RENDERER-EMPTY-SHORT-CIRCUIT-OVERRIDE-PATH` — `body_renderers/__init__.py:225-251` KO-2 user-override stamp doesn't propagate to Fallback return path. **Fix:** centralise stamp on cls_result before any return.
- `STREAMING-NOT-CLASSIFIED-BUT-SWAPS` — `tool_blocks/_streaming.py:993-1044` block-level `t` triggers `_maybe_swap_renderer` during STREAMING; concept docstring at body_renderers:201-202 forbids mid-stream swap. **Fix:** gate `_do_cycle_kind` on view.state ∉ {STREAMING, STARTED}; persist override until COMPLETING.
- `FOOTER-SLOW-RENDERER-EVICT-RACE` — `tool_panel/_core.py:353` evicts on unmount but worker may still call `call_from_thread`. **Fix:** `is_mounted` guards in `_render_in_worker` + `_swap_in_real_widget`.

### LOW

- `SET-USER-OVERRIDE-PARENT-WALK` — `services/tools.py:182-190` cross-widget reach (closes when IL-GAP-1 lands).
- `STREAMING-EMPTY-CLS-MUTABLE` — `body_renderers/__init__.py:107-113` module-level singleton mutated via `object.__setattr__`; cross-tool stamp leak.
- `PICK-RENDERER-CATEGORY-RAISES-SWALLOWED` — `body_renderers/__init__.py:142-146` import-time can_render probe swallows silently.
- `STALL-MOTION-STATE-DRIFT` — `stall_level.py` + `tool_blocks/_streaming.py:678` two independent threshold computations from the same input.
- `FOOTER-SLOW-RENDERER-CACHE-GROWS` — `tool_panel/_core.py:353` unbounded dict.

---

## Findings — surface 2: Composer / input / overlays / completion

Concept doc: `docs/composer-concept.md`. COMP-1..13 mostly implemented (TAUD-5/6/7/13) but undermined by missing arbiter API.

### HIGH

```
[HIGH] COMP-AUDIT-H1 — Modal arbiter API deleted; all overlays silently no-op
  Where: hermes_cli/tui/app.py (entire arbiter gone); 73 callers across
    overlays/_modal_mixin.py, overlays/config.py, overlays/reference.py,
    overlays/skill_picker.py, overlays/_legacy.py, context_menu.py,
    tools_overlay.py, widgets/overlays.py, services/keys.py, services/context_menu.py
  Concept §: composer-concept modal arbiter / focus-guard
  Problem: A recent merge deleted push_modal, pop_modal, top_modal,
    has_focus_capturing_modal, and _modal_stack from HermesApp but left every
    caller. All sites wrap in try/except AttributeError: pass. _modal_stack
    is empty at all times; can_focus/on_focus always permit focus; escape
    priority cannot be arbitrated. FG-H1..M2 focus-guard, MOD-H1, OV-H1/H3
    are functionally reverted.
  Fix: Restore the arbiter on HermesApp — _modal_stack: list[Widget],
    push_modal/pop_modal with --modal-suppressed predecessor hand-off,
    top_modal, has_focus_capturing_modal (excluding WorkspaceOverlay).
  Tests: tests/tui/test_modal_arbiter.py (already authored), test_input_focus_guard.py,
    test_overlay_interaction_fixes.py.
```

```
[HIGH] COMP-AUDIT-H2 — _resolve_assist(PICKER) crashes: _open_skill_picker not on HermesApp
  Where: hermes_cli/tui/input/widget.py:382; hermes_cli/tui/services/keys.py:113
  Concept §: COMP-9 (single ASSIST write-site invariant)
  Problem: _resolve_assist calls self.app._open_skill_picker(seed_filter=...,
    trigger_source=...) and assigns the return. No such method exists on HermesApp;
    only mounts of SkillPickerOverlay use app.push_screen (widgets/startup_banner.py:61).
    AttributeError propagates; self.assist never set to PICKER. Alt+$ chord crashes.
  Fix: Add HermesApp._open_skill_picker(self, *, seed_filter, trigger_source) -> bool
    that idempotently mounts (or set_filter on an existing one per skill_picker.py:280).
  Tests: type "$" triggers ASSIST=PICKER without raising; replace existing skill-picker
    tests' MagicMock fakes with real method.
```

```
[HIGH] COMP-AUDIT-H3 — InterruptOverlay outside modal mixin; skips focus restoration
  Where: hermes_cli/tui/overlays/interrupt.py:151
  Concept §: composer-concept "interrupt overlays steal focus and return it"
  Problem: InterruptOverlay(Widget, can_focus=True) does not inherit ModalOverlayMixin.
    Steals focus via call_after_refresh(self.focus) (line 367) but never registers in
    _modal_stack, never captures _focus_caller, never restores focus on _teardown_current.
    Layer-only stacking; arbiter-blind.
  Fix: Inherit ModalOverlayMixin with _push_modal_on_mount=False (permanent widget).
    _capture_focus_caller in _activate before self.focus(); _restore_focus_to in
    _teardown_current. Symmetrise push_modal/pop_modal. Requires CC-1 arbiter.
  Tests: test_interrupt_overlay_focus_restore.py.
```

```
[HIGH] COMP-AUDIT-H4 — Path-search batch race when _current_search_cwd is None mid-batch
  Where: hermes_cli/tui/input/_path_completion.py:231,253
  Concept §: TAUD-12 path search token monotonicity
  Problem: on_path_search_provider_batch reads self._current_search_cwd. After FINAL
    batch handler sets it to None (line 246). Late batch arriving after final routes
    cwd through _working_directory(), but the fragment was resolved against the OLD cwd.
    Candidates re-rank against a different root.
  Fix: Pin cwd in the request — include cwd on PathSearchProvider.Batch, or only clear
    _current_search_cwd when _path_search_token advances.
  Tests: test_path_completion_final_batch_race.py.
```

```
[HIGH] COMP-AUDIT-H5 — _apply_assist compat shim bypasses _resolve_assist (3 production callsites)
  Where: hermes_cli/tui/input/_history.py:43-52 + _show_subcommand_completions calls
    at 327, 341, 345
  Concept §: COMP-9 (ASSIST single write-site)
  Problem: _apply_assist's fallback branch writes widget.suggestion directly,
    bypassing watch_assist → chevron/legend/placeholder sync. Subcommand completion
    paths call _apply_assist unconditionally.
  Fix: Inline _resolve_assist directly at 3 subcommand callsites; remove fallback
    branch (assert callable resolver). Extend ILASSIST-1 sweep to flag _apply_assist
    outside test fixtures.
  Tests: extend ILASSIST-1 in test_invariants.py.
```

```
[HIGH] COMP-AUDIT-H6 — Enter-to-accept on subcommand overlay never recognises exact match
  Where: hermes_cli/tui/input/widget.py:534-549
  Concept §: COMP-13 Enter-to-accept
  Problem: is_exact_slash check uses `raw in self._slash_commands` (top-level only).
    For subcommand overlay (e.g. user typed `/caveman caveman` exactly), raw is never
    in _slash_commands → Enter always accepts highlighted candidate instead of
    submitting verbatim.
  Fix: When _current_trigger.context is SLASH_SUBCOMMAND, compare raw against
    f"/{parent_command} {subcommand}" candidates; or rebuild as
    "raw == any candidate.command".
  Tests: test_input_enter_subcommand_exact_match.py.
```

```
[HIGH] COMP-AUDIT-H7 — HermesInput.on_unmount does not abort in-flight path walker
  Where: hermes_cli/tui/input/widget.py:252-255; hermes_cli/tui/path_search.py:75
  Concept §: TAUD-2 widget lifecycle teardown
  Problem: on_unmount only stops _path_debounce_timer. Does not bump
    _path_search_token. PathSearchProvider has no on_unmount. Walker keeps running
    after widget removal; post_message(Batch(...)) fires against removed widget.
  Fix: In HermesInput.on_unmount, bump _path_search_token and cancel
    self.workers.cancel_group("path-search") on PSP. Add PSP.on_unmount that cancels
    its own workers.
  Tests: test_path_search_unmount_cancels_walker.py.
```

```
[HIGH] COMP-AUDIT-H8 — _inject_bash_prefix_style fragile against Textual upgrades
  Where: hermes_cli/tui/input/widget.py:954-968, 970-975
  Concept §: development-standards (no silent except)
  Problem: theme.syntax_styles["bash-prefix"] = ... + self._highlights[0].insert()
    both assume undocumented private Textual layout. try/except only protects the
    get_css_variables call, not the assignment or insert. Textual ≥9 may rename
    syntax_styles → _syntax_styles.
  Fix: Wrap each assignment in own try/except + _log.debug + hasattr guard. Both
    are best-effort cosmetic; failure must not break input.
  Tests: test_input_bash_prefix_style_resilience.py.
```

### MED

- `COMP-AUDIT-M1` — `input/widget.py:744` `_update_autocomplete` runs before `_compute_mode()` recomputes; bash-mode toggle keystroke briefly opens SKILL picker. **Fix:** reorder.
- `COMP-AUDIT-M2` — `input/_path_completion.py:93-102` `_completion_overlay_slash_only()` reads DOM, `_completion_overlay_visible()` reads state; disagree under teardown. **Fix:** unify via `self.assist == OVERLAY`.
- `COMP-AUDIT-M3` — `input/widget.py:782-787,801-806` `slash_only` flag conflates "no preview" with "Up = history"; Up in subcommand overlay dismisses unexpectedly. **Fix:** split into `--commands-only` vs `--history-aware`.
- `COMP-AUDIT-M4` — `context_menu.py:321-323` `on_blur` + item-click chain → double `pop_modal`. **Fix:** `_dismissing` guard or `--visible` check.
- `COMP-AUDIT-M5` — `tooltip.py:76-95` mount race; widget leaked if offset assignment raises after mount. **Fix:** reorder offset before mount.
- `COMP-AUDIT-M6` — `completion_list.py:364-380` `VirtualCompletionList.watch_highlighted` writes to `app.highlighted_candidate` unguarded. **Fix:** try/except + `is_mounted` gate.
- `COMP-AUDIT-M7` — `overlays/skill_picker.py:318-338` `dismiss()` duplicates teardown vs mixin's `on_unmount` → `pop_modal` called twice. **Fix:** delegate to `on_unmount`.
- `COMP-AUDIT-M8` — `input/widget.py:386-396` `_resolve_assist` PICKER rollback doesn't defensively `_dismiss_skill_picker`.
- `COMP-AUDIT-M9` — `input/_path_completion.py:201-215` assist=OVERLAY set 170ms before first batch; Up routes to empty-list `_move_highlight`. **Fix:** defer assist transition until first batch or fallthrough to history on empty.
- `COMP-AUDIT-M10` — `input/_path_completion.py:149` `resolve(strict=False)` walks symlinks; ignore set is name-based post-resolve. Symlink escape via `./node_modules → /`. **Fix:** `.absolute()` instead of `.resolve()`.
- `COMP-AUDIT-M11` — `input/_history.py:93-126` on OSError disk write fails, in-memory `_history` keeps entry. Next save re-writes whole list. **Fix:** rollback `self._history.pop()` on disk failure.
- `COMP-AUDIT-M12` — `completion_context.py:68-79` editing parent slash command mid-text loses suffix on accept. **Fix:** preserve text after the matched fragment in accept handler.

### LOW

- `COMP-AUDIT-L1` — `input/_constants.py:17-33` Cf strip removes ZWJ U+200D; compound emoji break on paste. **Fix:** whitelist ZWJ/ZWNJ.
- `COMP-AUDIT-L2` — `input/_history.py:310-317` `_history_idx` desync after rev-search accept.
- `COMP-AUDIT-L3` — `tooltip.py:21` `layer: tooltip` not declared in any Screen `DEFAULT_CSS` `layers:` directive.
- `COMP-AUDIT-L4` — `overlays/skill_picker.py:101-106` duplicate Escape binding vs `_modal_mixin.py:48-50`; may be stale comment.

---

## Findings — surface 3: Streaming pipeline + response rendering

### HIGH

```
[HIGH] STR-CRL-CLEAR — CopyableRichLog.clear() leaves _source_ops / _rendered_max_width
  Where: hermes_cli/tui/widgets/renderers.py:366-370
  Problem: feedback_copyable_rich_log_clear.md mandates all 3 fields reset. Two callers
    rely on it:
      response_flow.py:965 _apply_write_to_log (clear + write_with_source loop)
      write_file_block.py:310 _rehighlight_body (clear + write renderable)
    Both append to _source_ops on rewrite. _do_reflow replays the doubled set on
    narrow resize → visible duplicates.
  Fix: clear() also resets self._source_ops = [] and self._rendered_max_width = 0.
    Add IL gate scanning for clear() callers in widgets/{renderers,prose}.py.
  Tests: test_response_flow_rb1.py + new test_prose_log_reflow.py.
```

```
[HIGH] STR-PARTIAL-UNBOUNDED — ResponseFlowEngine._partial grows without cap
  Where: hermes_cli/tui/response_flow.py:1155
  Problem: `self._partial += chunk` with no \n produces O(n²) re-render cost +
    unbounded memory on a single-line stream (URL-only, base64, single-line JSON).
    Citation cap at 500 exists; no analogue for partial.
  Fix: cap at 64 KiB; on overflow drop oldest bytes; log "[STREAM-BUF] partial overflow".
  Tests: feed 1 MiB chunk with no '\n'; assert cap holds and no exception.
```

```
[HIGH] STR-EXTRACTOR-RESET — PartialJSONCodeExtractor.reset() does not exist
  Where: hermes_cli/tui/write_file_block.py:163-167 + hermes_cli/tui/partial_json.py
  Problem: write_file_block.reset_partial_state() calls extractor.reset() under
    hasattr guard. The class never defines reset(). The call is always a silent
    no-op. _buf/_state/_escape_next/_unicode_buf retain old state on reuse.
  Fix: add def reset(self) -> None: self._buf=""; self._state="seek";
    self._escape_next=False; self._unicode_buf="". Drop hasattr guard.
  Tests: test_partial_json.py — feed mid-string, reset(), feed fresh JSON.
```

```
[HIGH] STR-CRL-CONTRACT — _apply_write_to_log rebuild loses ImageSpans on emoji-dedup path
  Where: hermes_cli/tui/response_flow.py:954-981
  Problem: clear() + per-line write_with_source rewrite cannot replay ImageSpans
    (which require write_inline). ISPD-1 emoji-tolerant dedup at line 937 triggers
    _apply_write_to_log for inline-emoji lines; every prior committed inline-emoji
    line then rewrites via write_with_source — images vanish on next reflow.
  Fix: route through prose_log.write_inline when stashed op was originally inline,
    OR keep two parallel op lists (texts vs inline_spans). Update comment block at
    response_flow.py:1697-1701.
  Tests: test_response_flow_emoji_dedup.py — commit + ISPD-1 trigger + narrow-reflow,
    assert ImageSpan still present.
```

```
[HIGH] STR-MICROCOPY-INTERNAL-BYPASS — _streaming.py:710 calls _body.set_microcopy directly
  Where: hermes_cli/tui/tool_blocks/_streaming.py:702-711, also 535/537/539/544
  Problem: MCL-1 promised single chokepoint via emit_tool_microcopy. On-tick render-
    microcopy hot path still calls self._body.set_microcopy directly. ILMSG-2 exempts
    _streaming.py via comment; future suppression rules added to emit_tool_microcopy
    silently skip the hot path.
  Fix: extract shared `_should_emit_microcopy(text)` predicate consulted by both
    chokepoint and internal callsites. Update MCL-1 producer-audit comment at
    services/tool_microcopy.py:6-13.
  Tests: test_microcopy_routing.py — assert new suppression participates in tick path.
```

```
[HIGH] STR-CLASSIFIER-POOL-LEAK — fut.cancel() on timeout cannot stop a running worker
  Where: hermes_cli/tui/services/tools.py:44-50
  Problem: concurrent.futures.Future.cancel() returns False on RUNNING; worker keeps
    a thread. classify_content does heavy regex + json.loads on up to 64 KiB
    synchronously. 4+ giant payloads saturate the pool; lru_cache(32) pins 2 MiB
    of payload until evicted.
  Fix: pass a threading.Event the worker polls at deadline checks (content_classifier.py:65,78,125).
    On timeout, set the event; worker returns early. Document 2 MiB cache bound.
  Tests: test_classifier_pool.py — 8 slow classifications; pool does not deadlock.
```

### MED

- `STR-EXEC-SNIFF-DEAD` — `services/tools.py:80-81,123` `_sniff_buffer` + `_SNIFF_BUFFER_CAP` declared, never used. **Fix:** delete or implement.
- `STR-EMOJI-ANCHOR-DEAD` — `response_flow.py:802` `_emitted_emoji_anchors` initialised, never read.
- `STR-LRU-CACHE-PIN` — `content_classifier.py:46` `lru_cache(maxsize=32)` × 64 KiB = 2 MiB pinned; undocumented. **Fix:** dropmaxsize=16 or document.
- `STR-MATH-WORKER-NOLOG` — `response_flow.py:1947-1965` outer body before `_app2.call_from_thread` is unwrapped; RuntimeError on torn-down app dies silently. **Fix:** wrap entire `_render_worker` body.
- `STR-FENCE-CHAR-STALE-IN-FLUSH` — `response_flow.py:1799-1814` indented-code path runs `_reset_fence_state` unconditionally; cosmetic log noise.
- `STR-SECT-INJECTED-RECURSION` — `response_flow.py:913-925` `_commit_to_log` self-recursion via guard; brittle. **Fix:** split into `_do_commit()`.
- `STR-CITE-CAP-DROP-COUNT` — `response_flow.py:1219,1840` `_dropped_citation_count` cleared in `flush()` after `_mount_sources_bar` closure; explicit snapshot needed.
- `STR-CITE-MAX-ON-CONFLICT` — `response_flow.py:60,118,1217` regex accepts 9999 citations; dict caps at 500; silently truncates.
- `STR-OSC52-MAX-CAP-MISSING` — `osc52.py:51-63` encodes full text before truncate; 100 MiB copy momentarily 200 MiB. **Fix:** pre-check length before `.encode()`.
- `STR-OSC8-PATH-RE-CWD` — `osc8.py:96-99` `os.getcwd()` per match; long search results = 1000s of calls. **Fix:** hoist to local.
- `STR-AGENT-PHASE-STRINGS` — `agent_phase.py:5-10` Phase is class with string constants; typos in callers pass silently. **Fix:** `enum.StrEnum`.
- `STR-CWD-DOTALL-OVERMATCH` — `cwd_strip.py:15-18` `re.DOTALL` over `__HERMES_CWD_*` can cross-match across separate shell calls. **Fix:** backreference `\1` so only matching pairs strip.
- `STR-MICROCOPY-RATE-DIV` — `streaming_microcopy.py:168,178,221` `/1024` labelled "kB" (decimal); IL-3 form-rule drift.

### LOW

- `STR-EMOJI-MOUNTS-PER-TURN` — `response_flow.py:794,1843` cap is per engine not per turn (comment lies; no functional bug).
- `STR-DUP-RING-NORMALIZE-COST` — `response_flow.py:932,996,1015,1042,1707` 5 call-sites of `_normalise_trailing_emoji` per commit; cache single last input→output.
- `STR-CIT-OPEN-RE-LAX` — `response_flow.py:122` minor regex ambiguity; if-cascade prevents observable bug.
- `STR-PARTIAL-JSON-BAD-U-LITERAL` — `partial_json.py:141` emits literal `\uXXXX` on bad sequence; acceptable.
- `STR-OSC8-CACHE-IS-PROCESS` — `osc8.py:36` `lru_cache(maxsize=1)` survives tmux detach/reattach.
- `STR-MATH-LATEX-EMPTY` — `math_renderer.py:131-160` empty input allocates figure.

---

## Findings — surface 4: Animation + rendering

### HIGH

```
[HIGH] FCR-1 — Engine failure counter never resets on success
  Where: hermes_cli/tui/drawbraille_overlay.py:546,1078–1090
  Problem: _engine_failure_count monotonic. Once 3 cumulative failures (any time
    across a session, possibly hours apart), _failsafe_disable latches True; overlay
    dead until process restart. Same bug on AnimationClock._subscriber_failures (5
    cumulative → unsubscribe) and CharacterPacer._reveal_failure_count.
  Fix: zero counter after every successful next_frame() / tick / reveal. Apply
    same pattern to animation.py:226 and character_pacer.py:131-136.
  Tests: TestFailureCounterReset across test_drawbraille_overlay.py,
    test_animation_clock.py, test_character_pacer.py.
```

```
[HIGH] TMP-1 — Thumbnail helpers leak temp files on failure
  Where: hermes_cli/tui/media_player.py:262–304
  Problem: _fetch_youtube_thumbnail + _extract_video_thumbnail call tempfile.mkstemp,
    return tmp_path on success. On urlretrieve / ffmpeg failure (lines 279, 302) the
    fd is closed but tmp_path silently dropped. Flaky network → /tmp accumulates.
  Fix: try/except in each helper; except branch os.unlink(tmp_path) before
    returning None. Handle ffmpeg returncode≠0 too.
  Tests: test_media_player.py::TestThumbnailCleanup.
```

```
[HIGH] EH-CFP-1 — CharacterPacer warns once then deque grows unbounded
  Where: hermes_cli/tui/character_pacer.py:84–93
  Problem: When self._app is None, _start_timer warns once and returns. feed() keeps
    appending to self._buf; the timer never starts. _warned_no_app latches the warning.
    At cps≠0 with bursty streams the deque grows for lifetime of the pacer. Real OOM
    risk in test harnesses that instantiate without an app.
  Fix: when self._app is None, pass through directly — self._on_reveal(input) and
    never buffer. Matches the cps=0 fast path.
  Tests: TestNoAppPassthrough fed 10k chars; assert buf empty.
```

```
[HIGH] CFR-1 — Carousel crossfade leaks engine_a when overwritten
  Where: hermes_cli/tui/anim_orchestrator.py:362–400
  Problem: on_phase_signal builds new CrossfadeEngine in eng_a/eng_b. If
    _carousel_crossfade not None and progress >= 0.5 (5C guard at line 384 does
    not fire), new instance overwrites old without commit; wrapped engines + trail
    state abandoned mid-flight.
  Fix: at line 393 guard — if _carousel_crossfade not None and progress >= 0.5,
    commit it first (set _current_engine_instance = self._carousel_crossfade.engine_b)
    before building the new one.
  Tests: new test_anim_orchestrator.py::TestPhaseSignalCrossfadeChain.
```

### MED

- `CRX-1` — `anim_engines/_composite.py:33-40` heat=2p−1 produces 4% pixel snap at end of every crossfade. **Fix:** clamp `weight_b = min(1.0, 0.5 + heat*0.5 + epsilon)` or advance progress before computing heat.
- `APR-1` — `drawbraille_overlay.py:1075-1091` except branch skips `params.t += params.dt`; engines keying on `params.t` jump back one tick on flakes. **Fix:** finally block.
- `SDF-1` — `anim_orchestrator.py:186` does not forward `cfg.sdf_bake_timeout_s` into `SDFMorphEngine`. Config knob silently dead.
- `AOR-1` — `anim_orchestrator.py:461-471` `apply_external_trail` `measure(budget_ms=4)` only logs; no mitigation. **Fix:** pre-compute frame split outside measure; early-return on empty.
- `TTE-1` — `widgets/tte_widget.py:39-98` `play()` calls `stop()` which sets `_done_event = None` before prior worker exits finally; race. **Fix:** await `_worker_done` or pass `done_event` as explicit arg.
- `CCH-1` — `anim_engines/_special.py:176,347` Sierpinski/MatrixRain TrailCanvas reused across carousel cycles; stale heat on re-entry. **Fix:** `on_reset` protocol hook.
- `SKR-1` — `_banner_geo_cache.py:30-52` `geo_cache_key` omits skin component_vars hash. Same-name DESIGN.md edits share cache slot.
- `BDC-1` — `_banner_data_cache.py:54-70` TTL=24h ignores mtime of skills dir + MCP configs.
- `KTY-1` — `kitty_graphics.py:334-390` `_cell_px_cache` module-global, not invalidated on terminal resize. **Fix:** wire to Resize event.
- `SDF-2` — `sdf_splash.py:34-68` calls `baker.bake` synchronously on main thread; cursor hidden + screen cleared; hang produces black terminal with no escape. **Fix:** thread + bounded join + cleanup in except.

### LOW

- `LNK-1` — `drawbraille_renderer.py:108-128` `int(r * a)` truncates; off-by-1 chroma during multi-step fade.
- `DBR-1` — `drawbraille_overlay.py:1037-1049` `waiting==True` heat-update has dead identical branch.
- `PCH-1` — `animation.py:283-295` `PulseMixin.__init_subclass__` uses string compare against `"Widget"`; aliasing breaks check.
- `BCV-1` — `braille_canvas.py:35-47` `frame()` emits for full bounding box; sparse fills waste work.
- `SLO-1` — `skin_loader.py:40-85` no DESIGN.md hex validation at loader boundary; malformed values propagate.

---

## Findings — surface 5: App shell + services + skin / theme + lifecycle

### HIGH

```
[HIGH] APP-H1 — _metrics_h timer leaked on shutdown
  Where: hermes_cli/tui/app.py:784, 964-965
  Problem: on_unmount sweeps {_anim_clock_h, _spinner_h, _fps_h, _duration_h,
    _sessions_poll_timer, _git_poll_h, _resize_timer}. The 10 Hz _metrics_h
    (set_interval(0.1, _refresh_live_response_metrics)) is never stopped.
    _status_error_timer also outside the sweep. On quit during a turn,
    _metrics_h keeps firing into torn-down app.
  Fix: add "_metrics_h", "_status_error_timer" to cleanup tuple; better — track
    every set_interval handle via a list and sweep it.
  Tests: tests/tui/test_taud2_*.py + new test_app_shutdown_metrics_timer.
```

```
[HIGH] SVC-H1 — BashService._running stuck-true on _exec_sync crash
  Where: hermes_cli/tui/services/bash_service.py:61-123
  Problem: _running set True in run(); only reset in _finalize on event loop. If
    call_from_thread raises (app teardown) or Popen raises and surrounding try
    falls through, _running never clears. Subsequent bash invocations silently
    refuse — a new BashOutputBlock mounts but never starts. No Popen.wait timeout.
  Fix: wrap _exec_sync body in try/finally that resets self._running=False on
    worker thread; _finalize becomes UI-only. Add Popen.wait(timeout=) with
    explicit terminate on timeout.
  Tests: test_bash_service_running_flag_recovery.py.
```

```
[HIGH] SVC-H2 — resume_session swallows worker crash with no log
  Where: hermes_cli/tui/services/sessions.py:471-493
  Problem: Outer worker handler is `except Exception: pass` with il-ex-1-exempt
    claim "non-critical; failure is safe to ignore". User-initiated /resume —
    silent eat means user sees no resume, no error toast, nothing. Comment
    misjudges severity.
  Fix: replace with except Exception: _log.exception("resume_session worker crashed");
    call_from_thread to flash "Resume failed" hint.
  Tests: test_sessions_resume_logs_crash.py.
```

```
[HIGH] SK-H1 — _check_drift compares hex strings without normalisation
  Where: hermes_cli/tui/build_skin_vars.py:596-602
  Problem: drift gate does py_val.strip().lower() != tcss_val.strip().lower().
    Semantically equivalent (#fff vs #ffffff, or trailing-; mismatch) raises
    false drift; upper-vs-lower CSS-named colour passes but Textual treats one
    as hex and the other as keyword. SKIN-M5 "hex normalisation" claim in memory
    is unwired.
  Fix: introduce _normalize_hex() — #abc → #aabbcc, lowercase, strip trailing
    punctuation; call from both passes.
  Tests: extend test_skin_generator_reconcile.py with mixed-case + short-hex.
```

```
[HIGH] SK-H2 — get_css_variables() unguarded in tools_overlay row builder
  Where: hermes_cli/tui/tools_overlay.py:227-229
  Problem: css_vars = app.get_css_variables() if app is not None else {} — no
    try/except. Every other call site wraps it. If theme_manager._apply_hot_reload
    races with a tools-overlay rebuild, exception propagates to ToolsScreen._rebuild
    and the overlay flat-lines.
  Fix: wrap in try/except matching the established pattern.
  Tests: test_tools_overlay_css_var_crash_guard.py.
```

```
[HIGH] EX-H1 — ILEX-3 gate does not verify logging in worker try blocks
  Where: tests/tui/test_invariants.py:3392-3408
  Problem: AST walker accepts any first-statement ast.Try regardless of except
    handlers. A worker shaped `try: ... except: pass # il-ex-1-exempt` passes the
    gate while silently eating crashes. SVC-H2 is exactly this. Gate also accepts
    single `# il-w1:` comment as full exemption with no rationale required.
  Fix: tighten — within the top-level try, require ≥1 except whose body contains
    _log.exception / logger.exception / raise. List current il-w1 exempt workers
    explicitly; each requires inline rationale string (not bare tag).
  Tests: extend TestILEX3Gate with positive case (Try+Pass) → flagged.
```

```
[HIGH] ENV-H1 — is_truthy_env adoption stalled; legacy == "1" everywhere
  Where: 30+ sites — response_flow.py:860, _completion.py:72/546, keystroke_log.py:42/44,
    constants.py:19, app.py:545/809/819, tool_group.py:114, _header.py:303, _actions.py:168, …
  Problem: TAUD-11 unified env-truthy parsing to fix "false"→True bug. Only 3
    sites adopted. Real bug: HERMES_DUP_TRACE=true silently fails at
    response_flow.py:860 because that site only accepts == "1". Inconsistent
    vocabularies across 30+ sites.
  Fix: route every truthy check through is_truthy_env. Add invariant test grep
    for os.environ.get(.*) == ["']1["'] and similar.
  Tests: test_env_truthy_unified.py.
```

### MED

- `APP-M1` — `app.py` still owns 5 `@work` bodies despite services existing. **Fix:** thin shim on app delegating to service's worker body.
- `SVC-M1` — `services/base.py` `AppService` has no start/stop/teardown contract. **Fix:** add `teardown()` method; loop in `on_unmount`.
- `SVC-M2` — `services/clipboard.py:73-76` `threading.Timer` per probe call never cancelled; 80 idle daemon threads accumulate during paste loops. **Fix:** store handle, `timer.cancel()`.
- `SK-M1` — `theme_manager.py:720-749` watcher daemon dies silently on non-OSError; hot-reload silently dead afterward. **Fix:** outer `try/except Exception` with `_log.exception + continue`; reset-on-dead-thread in `start_hot_reload`.
- `SVC-M3` — `desktop_notify.py` no dedup / rate-limit; tool-loop error bursts produce notification stacks.
- `SK-M2` — `overlays/_modal_mixin.py:121-127` `_restore_focus_to` swallow + fallback hides target-mount race; focus goes to HermesInput when user expected new pane.
- `SVC-M4` — `services/io.py:165-199` `asyncio.QueueFull` enqueue drops at 4 sites silently with il-ex-1-exempt; chunks vanish from user-visible stream with no log. **Fix:** warn on first drop per turn; surface "truncated by buffer overflow" hint.
- `SK-M3` — bundled `DESIGN.md` files not gated by `_check_drift`. **Fix:** add `_check_design_md_drift()` asserting component_vars keys exist in COMPONENT_VAR_DEFAULTS.
- `APP-M2` — `app.py:802-807` startup uses raw `threading.Thread(daemon=True)` not `@work`. **Fix:** rewrite as `@work(thread=True, group="startup")`.
- `SK-M4` — `skin_loader.py:76-114` `setdefault` ordering in semantic fan-out is dict-order dependent; two semantic keys mapping to same target with different values → silent first-wins.
- `APP-M3` — `_modal_mixin.py` + `HermesApp.push_modal/pop_modal` (per CC-1, restoring) must manage `--modal-suppressed` predecessor handoff per MOD-1.
- `SVC-M5` — `services/sessions.py:222,273,...` `_session_mgr.index` mutated from event loop + worker threads without explicit lock. Concurrent add+remove can drop entries.

### LOW

- `APP-L1` — `app.py:1099,1149` `_git_poll_in_flight` reset duplicated.
- `SVC-L1` — `services/bash_service.py:56-59` `PermissionError` on kill logs warning + continues; block stuck "running". **Fix:** force-finalize status=137.
- `SK-L1` — `build_skin_vars.py:65` `TEXTUAL_BUILTIN_VARS_FALLBACK` pinned to 8.2.3; no drift assertion. **Fix:** warn on version mismatch.
- `APP-L2` — `app.py:780-784` 5 set_interval cadences not unified through `AnimationClock`; no pause-on-blur for non-anim timers.
- `SVC-L2` — `services/sessions.py:216-278` `create_new_session` 9 nested try blocks; structured exceptions lost; user sees one generic error.
- `APP-L3` — `app.py:892` `_RESIZE_DEBOUNCE_S` timer not via `ManagedTimerMixin`; resize-on-unmount window leaks.

---

## Spec index

Specs to draft live at `/home/xush/.hermes/`. The convergence plan groups findings into 8 specs by root cause; each spec stands alone with its own success criteria and tests.

| Spec | Covers (findings) | Surfaces | Priority |
|---|---|---|---|
| `spec_mod_modal_arbiter_restore.md` | COMP-AUDIT-H1, COMP-AUDIT-H2, COMP-AUDIT-H3, COMP-AUDIT-M7, APP-M3, SK-M2 | 2, 5 | P0 (blocks all overlay correctness) |
| `spec_axis_bus_sweep_v2.md` | AXIS-BUS-1, AXIS-BUS-2, IL-GAP-1, DENSITY-REASON-NO-AXIS, plus optional `__setattr__` guard on `ToolCallViewState` | 1 | P0 (concept v3.6 contract) |
| `spec_renderer_swap_hardening.md` | SWAP-FALLBACK-RAISE, SWAP-CLS-RESULT-DROPPED, SWAP-OLD-RENDERER-COPYTEXT, PENDING-SWAP-CLEARS-NO-LOG, FOOTER-FALLBACK-WORKER-EXC, FOOTER-NO-FALLBACK-CONFIDENCE-RESET, STREAMING-NOT-CLASSIFIED-BUT-SWAPS, FOOTER-SLOW-RENDERER-EVICT-RACE, PICK-RENDERER-EMPTY-SHORT-CIRCUIT-OVERRIDE-PATH | 1 | P1 |
| `spec_crl_clear_contract.md` | STR-CRL-CLEAR, STR-CRL-CONTRACT, STR-EXTRACTOR-RESET, plus an IL gate for `clear()` callers in `widgets/{renderers,prose}.py` | 3 | P1 |
| `spec_exc_discipline_v2.md` | EX-H1 (ILEX-3 hardening), SVC-H2, SVC-H1 (try/finally), WORKER-OUTER-NO-WRAP, STR-MICROCOPY-INTERNAL-BYPASS (predicate extraction), STR-MATH-WORKER-NOLOG, SK-M1, APP-M2, SVC-M4, COMP-AUDIT-M6 | 1, 2, 3, 5 | P1 |
| `spec_failure_counter_reset.md` | FCR-1, EH-CFP-1, plus CharacterPacer pass-through, plus AnimationClock reset pattern | 4 | P1 |
| `spec_env_truthy_unify.md` | ENV-H1 — sweep 30+ sites through `is_truthy_env`; AST gate against legacy patterns | 5 | P2 |
| `spec_lifecycle_timers_v2.md` | APP-H1, APP-L3, SVC-M2 (clipboard Timer leak), COMP-AUDIT-H7 (path-walker abort), STR-PARTIAL-UNBOUNDED (memory bound), STR-CLASSIFIER-POOL-LEAK (cooperative cancel), CFR-1 (crossfade leak), TMP-1 (thumbnail temp leak), TTE-1 (replay race), KTY-1 (cell-px cache resize), SDF-2 (splash escape), CCH-1 (engine reset) | 4, 5, 2, 3 | P2 |

The remaining MED/LOW items map to maintenance PRs not requiring specs:

- **Composer polish PR:** COMP-AUDIT-M1..M5, M8..M12, L1..L4.
- **Streaming polish PR:** STR-EXEC-SNIFF-DEAD, STR-EMOJI-ANCHOR-DEAD, STR-LRU-CACHE-PIN (doc), STR-FENCE-CHAR-STALE-IN-FLUSH, STR-SECT-INJECTED-RECURSION, STR-CITE-CAP-DROP-COUNT, STR-CITE-MAX-ON-CONFLICT, STR-OSC52-MAX-CAP-MISSING, STR-OSC8-PATH-RE-CWD, STR-AGENT-PHASE-STRINGS, STR-CWD-DOTALL-OVERMATCH, STR-MICROCOPY-RATE-DIV, all STR-* LOW.
- **Animation polish PR:** CRX-1, APR-1, SDF-1, AOR-1, SKR-1, BDC-1, all anim LOWs.
- **App shell polish PR:** APP-M1, SVC-M1 (base contract), SVC-M3, SVC-M5, SK-M3, SK-M4, all APP/SVC/SK LOWs.
- **Tool block polish PR:** FORCE-RENDERER-IMPORT-HACK, STREAMING-PICK-RENDERER-CATEGORY (logging), STREAMING-EMPTY-CLS-MUTABLE, PICK-RENDERER-CATEGORY-RAISES-SWALLOWED, STALL-MOTION-STATE-DRIFT (unification helper), FOOTER-SLOW-RENDERER-CACHE-GROWS.

## Convergence path

P0 specs first (`spec_mod_modal_arbiter_restore.md`, `spec_axis_bus_sweep_v2.md`) — these unblock subsequent work.

P1 specs in parallel (4 independent surfaces).

P2 specs after P1 lands.

Re-audit after each P0/P1 spec lands, scoped to that surface. Full re-audit after all 8 specs land. Convergence definition: 0 HIGH + ≤3 MED in a fresh audit.

## Tail — verified-still-good (do not re-fix)

The following 2026-05-02 / TAUD-* fixes were spot-checked and are intact:

- `_handle_unknown_state` clears `_prev_raw` (TAUD-4).
- `_noise_grid` is `@functools.lru_cache(maxsize=200)` (TAUD-11 thread-safety).
- `is_truthy_env` unification *in cache modules* (banner data, banner geo, tte) — but adoption stopped there; see ENV-H1.
- `_LAYER_ROW_BUF` / `_LAYER_RESULT_BUF` are local to `_layer_frames` (reentrancy fix).
- `TrailCanvas._heat.clear()` on size-change (no full fix for engine reuse; see CCH-1).
- `AnimationClock.tick`, `DrawbrailleOverlay._tick`, `CharacterPacer._tick`, `SDFBaker.bake`, `TTEWidget._run_animation` are wrapped (residual issues in FCR-1, EH-CFP-1).
- Preview worker outer-Exception wrapper + `is_mounted` guards (LIFE-H3/M5) — intact.
- TAUD-1 git poll `finally` block — intact.
- TAUD-8 footer fallback `cls_result` preservation — intact in `_footer.py`; analogue missing in `_completion.py` (see SWAP-CLS-RESULT-DROPPED).
- TAUD-13 submit slash validation — intact.
- TAUD-15 EXC severity bumps — intact; gate-strength insufficient (see EX-H1).
- TAUD-17 ILMSG-2 invariant gate — intact; producer audit comment misleads (see STR-MICROCOPY-INTERNAL-BYPASS).
- TAUD-18 perf renderer caching — intact.
- ANIM-H1 dissolve heat mapping — present (minor endpoint cliff CRX-1).
- ANIM-H2 deadline inside inner loop — present.
- SKIN-H1/H2/M3/M4/M5 — most landed; SK-H1 still open.
- StallLevel singleton (no body_renderers imports) — intact.

---

*End of report. 30 HIGH, 57 MED, 26 LOW. Subsystem not converged.*
