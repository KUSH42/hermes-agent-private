# TUI Deep Audit v5 — survivors after Specs 26-31 + convergence patches

**Date:** 2026-05-15
**Status:** DRAFT (audit only — fix specs 32-37 to follow)
**Branch:** `feat/textual-migration` (HEAD `28028b57b`)
**Parent audits:**
- `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (v1)
- `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (v2)
- `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (v3)
- `/home/xush/.hermes/2026-05-14-tui-deep-audit-v4.md` (v4)

**Method:** six parallel Opus subagents, one per surface slice. Each briefed against the v4 slice for its area, the corresponding Spec 26-31 design, and the post-merge convergence patches (`f8a92cb02`, `bb3418af2`, `cd5df9b7d`, `28028b57b`). Each was told to find **survivors, regressions, and newly-introduced issues**, not duplicates of fixed v4 findings.

Per-slice raw findings: `/home/xush/.hermes/audit-v5-2026-05-15/`.

---

## Totals

| Severity | Count |
|---|---|
| HIGH | 26 |
| MED | 47 |
| LOW | 24 |
| **Total** | **97** |

| Slice | File | HIGH | MED | LOW | Total |
|---|---|---|---|---|---|
| Streaming pipeline | `streaming.md` | 3 | 7 | 4 | 14 |
| Tool blocks / panel | `tool_blocks.md` | 6 | 8 | 4 | 18 |
| Skin / animation | `skin_animation.md` | 3 | 7 | 6 | 16 |
| Composer / overlays | `composer_overlays.md` | 4 | 8 | 4 | 16 |
| App / services / threading | `app_services.md` | 5 | 7 | 4 | 16 |
| Hygiene / widgets / invariants | `hygiene_widgets.md` | 5 | 8 | 4 | 17 |

The count is unchanged from v4 (97). The flavour is not. v4 was dominated by *registry-without-discipline* and *gate scope holes*. v5 is dominated by **fixes that landed at one site but not its parallel sites**, plus a small set of **dead/dual-source state** that was created when Spec 26/27 split state for new reasons. Mature codebase pattern: each round of fixes opens a new class of issue smaller than the one it closed.

---

## Cross-slice themes

Six patterns recur. Themes 1-3 are direct repeats of v4 themes; themes 4-6 are new.

### 1. Chokepoint contract still half-fixed (v4 theme #1 redux)

Spec 26 added `_record_committed_prose` to populate `_dup_body_ring` from every commit site (closing STR4-2). It did not add the corresponding **ring-check** at the chokepoint — dedup still lives in `_guard_cumulative_prefix`, which is only on the prose path. Footnote/math/HR/code-fence commits feed the ring; nobody reads them back.

- **STR5-2** [HIGH] commit chokepoint populates ring but never checks it.
- **STR5-3** [HIGH] `InlineProseLog.write_inline` early-returns on duplicate plain, but caller still bumps `_log_texts`/`_log_plains` and `_logical_index` — widget vs engine state desynchronizes.
- **STR5-6** [MED] `_apply_write_to_log` STR2-7 tail-window rewrite erases earlier on-screen content when user has scrolled up.

**The same shape** appears in services (SVC5-2/3 — `set_status_error` schedules untracked auto-clear that races the lifecycle-hooks timer that was supposed to be the canonical one) and in skin (SKN5-2 — emergency-fallback `_apply_overrides` does not call `refresh_skin_consumers`, third of three entry points still bare).

**Lesson, third time of asking:** dual-direction contracts (populate-AND-check, push-AND-pop, schedule-AND-deregister) need a single chokepoint that owns both halves, asserted by an invariant gate. Spec 32 lands ILSTREAM-2 for the streaming case; Specs 33 and 36 carry the same shape across tool-block and service teardown.

### 2. Invariant gate scope holes (v4 theme #3 redux)

Spec 25/31 widened ILTIMER-1, ILCFT-1, ILGUARD-1 — and the widening is still partial. The recurring failure mode is "gate inspects decorated workers but not the un-decorated worker API."

- **HYG5-2** [HIGH] ILCFT-1 only scans `@work(thread=True)` bodies — misses `run_worker(thread=True)` (`overlays/config.py:498,501`).
- **HYG5-3** [HIGH] ILEX-3 symmetric blind spot — same worker bodies, no try-wrap enforcement.
- **HYG5-4** [HIGH] ILGUARD-1 auto-discovery misses `call_after_refresh(self.method)` callbacks (~10 live deferred callbacks across renderers, code_blocks, message_panel that lack `is_mounted` guards).
- **HYG5-6** [MED] IL-motion-1 misses `getattr(self.app, "has_class", ...)("reduced-motion")` and `css_vars.get("reduced-motion", ...)` — fallback shapes the v4-era widening didn't anticipate.
- **HYG5-7** [MED] ILANSI-1 misses raw-string ANSI regex (`body_renderers/fallback.py:23`).

**Lesson:** gates need to scan **all worker APIs**, not just the `@work` decorator. Spec 37 unifies them under a single `_worker_bodies()` AST helper.

### 3. Class-attribute-as-instance-default (CMO4-4 redux)

The "class-level attribute that should be per-instance" pattern keeps reappearing. v4 fixed it for `_focus_caller` on ModalOverlayMixin. Three more this round:

- **CMO5-12** [MED] `_PathCompletionMixin._path_overlay_pending` / `_overlay_commands_only` / `_current_search_cwd` are class-level; never initialised per-instance in `HermesInput.__init__`.
- **CMO5-14** [LOW] `ContextMenu._show_token` has both a class-level default and a per-instance init — works today; if token bumps ever shifted to `cls._show_token += 1`, leaks across instances.
- **TB5-14** [MED] `_pulse_paused` on header instances never cleared in `_pulse_stop` — sticky positive across blocks if header is reused.

**Lesson:** Spec 35 lands `__init_subclass__` audit that asserts all overlay/mixin classes have per-instance state initialisation for mutable fields. (Mirrors `HYG5-5`'s `ManagedTimerMixin` MRO check ask.)

### 4. Hardcoded enumeration vs canonical naming convention (NEW)

The Spec 30 service-teardown loop was supposed to be the canonical exit path, but it was implemented as a hardcoded list of `_svc_*` attribute names. Services attached under other names (`app.feedback`, `app._session_mgr.index`) escape it.

- **SVC5-3** [HIGH] `app.feedback` (FeedbackService) never torn down — `shutdown()` defined but unreachable.
- **SVC5-4** [HIGH] `SessionIndex.teardown()` never called — pending debounced writes dropped on Ctrl+C-during-session-switch.
- **SVC5-1** [HIGH] `ContextMenuService.paste_into_input` calls `app._clipboard_svc.read_text(...)` — both the attribute *and* the method don't exist. Symptom of the same: contract drift from naming convention.
- **SVC5-10** [MED] `services/app_hooks.py` is a 135-line orphan duplicate of `lifecycle_hooks.py` — drifted from the live copy already.

**Lesson:** the teardown loop must enumerate services from a registered set, not a hand-curated attribute list. Spec 36 introduces `service_registry` with `register_service(...)` chokepoint and an invariant gate (ILSERVICE-1) asserting every `services/*Service` class is reachable from the registry.

### 5. Fixed at one site, not at parallel sites (v4 theme #4 redux)

The "symmetry break" pattern keeps producing new instances.

- **TB5-1** [HIGH] Kind-cycle ordering disagrees in three places — mid-stream cycle, post-stream cycle, hint label.
- **CMO5-3/CMO5-6** [HIGH/MED] `_is_known_slash_command` case-sensitive submit gate vs case-insensitive autocomplete vs case-insensitive picker — three different policies for the same input.
- **CMO5-9** [MED] CMO4-1 `_draft_stash` restore wired into SkillPickerOverlay's selection path but missed in its Tab path.
- **HYG5-1** [HIGH] commit `28028b57b` guarded `super().on_unmount()` on `tools_overlay.py:420` but the same file's `on_mount` was missed.
- **HYG5-10** [MED] `nameplate.py` / `plan_panel.py` `on_unmount` swallow super-chain — silent timer leaks if a mixin is added later.

**Lesson:** for any "fix this pattern in N places" change, the PR must include a grep-asserting invariant gate. Spec 33 generalises the case-policy fix; Spec 35 generalises the super-chain audit.

### 6. Dead axes / dead args / placeholder enum members (NEW)

Spec 27 introduced `streaming_kind_hint` as a view axis but no producer ever sets it to non-None — only "clear" writes exist (TB5-7). Spec 21's `source_widget` kwarg on `set_user_kind_override` is documented "ignored" but every caller still passes it (TB5-9). `_LiveEngineMeta` (SKN4-11) was added to make engine enumeration dynamic but never overrode `__len__`, so `len(ENGINE_META) == 0` and `bool(ENGINE_META) == False` — latent bug for any plugin-registry caller (SKN5-3).

- **TB5-7**, **TB5-9**, **SKN5-3**, **TB5-18** (RendererKind ↔ ResultKind map has no completeness gate).

**Lesson:** every new view-axis field, kwarg, or enum-mapping table needs a gate that fails if it isn't actively used. Specs 33 and 34 each include a "dead-axis sweep" item.

---

## Spec-30/31 verification spot-check

For grounding — these v4 findings landed correctly and have not regressed:

- **STR4-2 ring population** — verified at six commit sites in `output_panel`. (But see STR5-2 for the dual-direction half that was not added.)
- **TB4-4/TB4-12 MCP suffix-match** — clean. All `body_renderers/browser_*.py:can_render` use canonical `strip_mcp_prefix`. No new survivors in this category.
- **CMO4-1 draft stash** — wired in `_resolve_assist` and ConfigOverlay selection paths. (But see CMO5-9 for Tab path miss.)
- **SKN4-1..14** — 13 of 14 verified intact. SKN4-2 partial (see SKN5-2).
- **SVC4-2 BashService watchdog deregister** — verified in `_track_timer` natural-fire path.
- **HYG4-1..17** — all v4 fixes verified in place; the survivor list is `HYG5-1..17`, not `HYG4-*` re-introductions.
- **Convergence gate (4-criterion `_completed=True`, timers nulled)** — intact; `_abandoned` flag covers timeout. No findings against the gate itself.

The post-merge restoration commit `f8a92cb02` correctly restored STR4-1/2/3, CMO4-5, SKN4-13 silent deletions from Spec 31 HYG4 + MOD-R3. `bb3418af2` reconciled the STR4 contract tests. `28028b57b` partially fixed the super-chain bug — partial because it missed `on_mount` (HYG5-1).

---

## Index of findings

Severity in brackets. Full body in slice files.

### Streaming pipeline (`streaming.md`)
- STR5-1 [HIGH] `tool_result_parse.py` — 8× literal `"{GLYPH_ERR}"` missing `f` prefix (user-visible: error summaries render the six-char literal)
- STR5-2 [HIGH] `_commit_to_log` populates dup ring but never *checks* it — STR4-2 half-fix
- STR5-3 [HIGH] `InlineProseLog.write_inline` silently drops dup; caller bumps counters → engine/widget desync
- STR5-4 [MED] `_microcopy_text` AGENT and skill branches bypass `_trim_segments_for_width` (narrow-terminal overflow)
- STR5-5 [MED] Single caller of `microcopy_line` never passes terminal width — default 120 invariant
- STR5-6 [MED] `_apply_write_to_log` tail-window rewrite erases earlier on-screen content when scrolled up
- STR5-7 [MED] `_handle_unknown_state` resets `_prev_raw` mid-line; `process_line`'s `try/finally` re-assigns from the same raw
- STR5-8 [MED] `_stall_frozen` + render-timer stop on DEAD prevents microcopy recovery if stream resumes
- STR5-9 [MED] `_EMOJI_RE` token matches `:42:` / `:3:` timestamps in shell output
- STR5-10 [MED] `_render_footnote_section` calls `_sync_prose_log()` inside loop; commits also sync → redundant + race
- STR5-11 [LOW] STR4-11 entry-warning at `process_line` was not landed; only in-handler warning exists
- STR5-12 [LOW] `_microcopy_text` `_SEP` fetched via `_glyph` on every call
- STR5-13 [LOW] `_apply_write_to_log` rotation-skip doesn't validate ring `maxlen` contract
- STR5-14 [LOW] `_emit_rule` combined heading+rule key appended directly — ring exempt tag rationale is wrong

### Tool blocks / panel (`tool_blocks.md`)
- TB5-1 [HIGH] Kind-cycle ordering disagrees in three places
- TB5-2 [HIGH] `FooterPane._render_footer` gates action chips on stale `_block._completed`
- TB5-3 [HIGH] `BodyPane.mount_static` posts `BlockRemoved` with stream-block id, not panel id
- TB5-4 [HIGH] `_apply_layout` writes density axis but never re-runs `_lookup_view_state` after view-state attaches (TBM-5 replay drop)
- TB5-5 [HIGH] `complete()` calls `_dismiss_skeleton` BEFORE `_stop_all_managed` — re-entrant timer iteration risk
- TB5-6 [HIGH] `_update_kind_from_classifier` runs on panel whose `_block` was nulled by `mount_static`
- TB5-7 [MED] `streaming_kind_hint` axis is dead — only "clear" writes
- TB5-8 [MED] `_dismiss_skeleton` deregister gated on not-None — one-shot fire leaks registry entry
- TB5-9 [MED] `set_user_kind_override` `source_widget` kwarg documented "ignored" but every caller passes it
- TB5-10 [MED] `ChildPanel._collapsed_strip` allocated but never yielded
- TB5-11 [MED] `_swap_renderer` no-ToolBlock fallback path corrupts `parent._block` sync
- TB5-12 [MED] `_kind_revert` skips body re-render when `view.kind is None`
- TB5-13 [MED] `mount_static` runs `complete(is_error=True)` on the doomed block — fires flash from a block being replaced
- TB5-14 [MED] `_pulse_paused` never cleared in `_pulse_stop` — sticky False positive on header reuse
- TB5-15 [LOW] `_render_compact_body` "(no output)" sentinel collision with legitimate empty
- TB5-16 [LOW] AGENT secondary-args duplicates `header_label_v4` primary
- TB5-17 [LOW] `_AGENT_MAX_CELLS=40` doesn't scale with wide terminals
- TB5-18 [LOW] `_RENDERER_KIND_TO_RESULT_KIND` lacks completeness gate

### Skin / animation (`skin_animation.md`)
- SKN5-1 [HIGH] DrawbrailleOverlay / PulseMixin don't subscribe to `ReducedMotionChanged` — `/anim motion on` mid-session leaves drawbraille animating
- SKN5-2 [HIGH] `_apply_overrides` emergency-fallback path bypasses skin-consumer registry (third entry-point)
- SKN5-3 [HIGH] `_LiveEngineMeta.__len__` not overridden — `len(ENGINE_META) == 0`, `bool(ENGINE_META) == False`
- SKN5-4 [MED] `services/theme.py:_apply_override_dict` swallows downstream errors silently
- SKN5-5 [MED] TTE disk cache key omits skin name — collisions across skins with same hexes
- SKN5-6 [MED] `theme_manager._component_vars` 5 write paths bypass `_component_vars_lock` — SKN2-11 symbolic
- SKN5-7 [MED] `/anim motion` reads `app.has_class("reduced-motion")` not `motion._reduced_motion` — two sources of truth
- SKN5-8 [MED] `pulse_phase_offset` not in skin-consumer registry
- SKN5-9 [MED] `_apply_override_dict` validation runs AFTER mutation — partial state on invalid dict
- SKN5-10 [MED] `SDFMorphEngine.__init__` allocates SDFBaker even when carousel-skipped
- SKN5-11 [LOW] `_LiveEngineMeta.get(...)` returns live inner dict — caller mutation poisons registry
- SKN5-12 [LOW] TTE cache key mixes consumer-only `_post_fade_frames` with frame params
- SKN5-13 [LOW] `theme_manager.load()` partial state on validator failure mid-overrides merge
- SKN5-14 [LOW] `_refresh_branding` spinner-style swap doesn't reset `app._spinner_idx`
- SKN5-15 [LOW] `validate_skin_payload` does not hex-validate the `vars:` block
- SKN5-16 [LOW] `_apply_hot_reload_payload` and `check_for_changes` log identical line — duplicate when both paths race

### Composer / overlays (`composer_overlays.md`)
- CMO5-1 [HIGH] AnimConfigPanel / AnimGalleryOverlay push modal AFTER grabbing focus + no `_capture_focus_caller` — Esc-to-restore broken
- CMO5-2 [HIGH] AnimConfigPanel / AnimGalleryOverlay never stash live draft
- CMO5-3 [HIGH] `_is_known_slash_command` lowercases input but compares case-sensitively against registry
- CMO5-4 [HIGH] `SkillPickerOverlay._dispatch_selected` dismisses overlay BEFORE `action_submit` — assist-state churn within one frame
- CMO5-5 [MED] CC-12 ASSIST-clear fires before bash-passthrough early return (`!shell` tears down assist for no benefit)
- CMO5-6 [MED] `_show_subcommand_completions` case-insensitive filter vs case-sensitive registry — autocomplete shows what submit rejects
- CMO5-7 [MED] `HermesInput.on_unmount` does not chain `super().on_unmount()`
- CMO5-8 [MED] `_open_skill_picker` reuse path: `set_filter` without re-capturing focus_caller
- CMO5-9 [MED] SkillPicker Tab path writes `inp.value =` without `_history_loading` guard — wipes draft stash
- CMO5-10 [MED] `InterruptOverlay._activate` render exception leaves overlay visible-but-pushed with empty body
- CMO5-11 [MED] `_resolve_assist` GHOST→GHOST writes empty suggestion without updating watch_assist
- CMO5-12 [MED] `_PathCompletionMixin` class-attr-as-instance-default for 3 fields
- CMO5-13 [LOW] `_pre_lock_disabled` initial value never updated unless `_set_input_locked(True)` runs first
- CMO5-14 [LOW] `ContextMenu._show_token` class-level default overlaps per-instance init
- CMO5-15 [LOW] `MinSizeBackdrop.dismiss_overlay` no-op but inherits `action_dismiss_modal` chain
- CMO5-16 [LOW] `_set_overlay_mode(slash_only=True)` race with pending path batch

### App / services (`app_services.md`)
- SVC5-1 [HIGH] `ContextMenuService.paste_into_input` calls non-existent `app._clipboard_svc.read_text(...)`
- SVC5-2 [HIGH] `ThemeService.set_status_error` schedules untracked auto-clear — collides with lifecycle-hooks `_status_error_timer`
- SVC5-3 [HIGH] `app.feedback` (FeedbackService) never torn down — `shutdown()` unreachable
- SVC5-4 [HIGH] `SessionIndex.teardown()` unreachable — debounced writes drop on Ctrl+C-during-session-switch
- SVC5-5 [HIGH] `osc52.write` bypasses `_osc_writer.write_osc` — direct `os.write` races Textual's WriterThread
- SVC5-6 [MED] `_NotifyListener.stop()` shuts down executor before `_run` finishes
- SVC5-7 [MED] `IOService.consume_output` has no `_unmounting`/`is_mounted` guard
- SVC5-8 [MED] `theme_manager._watch_loop` bare `call_from_thread` has no `_unmounting` guard
- SVC5-9 [MED] `commands.try_auto_title` worker uses bare `app.call_from_thread`
- SVC5-10 [MED] `services/app_hooks.py` 135-line orphan duplicate of `lifecycle_hooks.py`
- SVC5-11 [MED] `IOService.play_tte`/`stop_tte` bare `app.call_from_thread`
- SVC5-12 [MED] `cancel_all` blocks event loop ≥300ms via `time.sleep(0.3)` even with zero PIDs
- SVC5-13 [LOW] `TimerHandle.one_shot` `assert` for thread-discipline stripped under `-O`
- SVC5-14 [LOW] `BashService.kill` SIGKILL escalation doesn't reset `_running`
- SVC5-15 [LOW] `_TimerCancelToken.stop` double-swallow
- SVC5-16 [LOW] `_NotifyListener._handle` no executor slot release under loop-blocked bursts (cap 4)

### Hygiene / widgets (`hygiene_widgets.md`)
- HYG5-1 [HIGH] `tools_overlay.py:420` bare `super().on_mount()` — 28028b57b fix missed `on_mount` complement
- HYG5-2 [HIGH] ILCFT-1 misses `run_worker(thread=True)` bodies
- HYG5-3 [HIGH] ILEX-3 misses `run_worker(thread=True)` bodies — symmetric to HYG5-2
- HYG5-4 [HIGH] ILGUARD-1 auto-discovery misses `call_after_refresh(self.method)` callbacks
- HYG5-5 [HIGH] ManagedTimerMixin lacks `__init_subclass__` MRO check; assert_mixin_order covers only 2 callsites
- HYG5-6 [MED] IL-motion-1 misses `has_class("reduced-motion")` and css_vars get-shape
- HYG5-7 [MED] ILANSI-1 misses raw-string ANSI regex (`body_renderers/fallback.py:23`)
- HYG5-8 [MED] HYG4-16 retire-date gate misses stub files without YYYY-MM-DD
- HYG5-9 [MED] `_LAZY_MAP` includes `plan_panel_stub` key not in `__all__`
- HYG5-10 [MED] `nameplate.py` / `plan_panel.py` `on_unmount` swallow super-chain
- HYG5-11 [MED] ILMSG-2 chokepoint regex `\._body\.set_microcopy\(` misses aliased calls
- HYG5-12 [MED] `widgets/output_panel.py:269` double-stop on registered timer
- HYG5-13 [MED] ILGUARD-1 auto-discovery misses lambdas with bound captures
- HYG5-14 [LOW] ARC2-3 only flags `ImportFrom` — bare `import pkg.mod` + attribute access invisible
- HYG5-15 [LOW] `widgets/_grapheme.py:61` ZWJ join successor set approximate
- HYG5-16 [LOW] `_enclosing_func` AST walker returns first-walk, not innermost
- HYG5-17 [LOW] `widgets/__init__.py:74` eagerly imports `measure` from `perf`

---

## Suggested spec packaging

Six fix specs, numbered 32-37, one per slice. Each must ship its own **convergence-criterion invariant gate** that auto-discovers the next instance of its theme.

| # | Spec | Scope | Anchor finding | Convergence gate |
|---|---|---|---|---|
| 32 | `2026-05-15-tui-spec-32-streaming-v.md` | STR5-1..14 — chokepoint dual-direction contract (populate + check) + f-string literal gate + write_inline/engine resync | STR5-1..3 | ILSTREAM-2 (commit chokepoint owns both halves); ILGLYPH-1 (`tool_result_parse` literals are f-string nodes) |
| 33 | `2026-05-15-tui-spec-33-tool-blocks-v.md` | TB5-1..18 — single canonical kind-cycle sequence; `_block` post-mount_static guards; dead-axis sweep | TB5-1..6 | ILCYCLE-1 (kind cycle defined once); ILDEAD-AXIS-1 (every view-axis field has ≥1 non-None writer) |
| 34 | `2026-05-15-tui-spec-34-skin-animation-v.md` | SKN5-1..16 — third consumer-registry entry-point; ReducedMotionChanged subscription propagation; `_LiveEngineMeta` completion; lock-policy enforcement | SKN5-1..3 | ILSKIN-APPLY-1 (every `_apply_*` path walks consumers); ILMOTION-SUB-1 (every motion-aware widget subscribes to ReducedMotionChanged) |
| 35 | `2026-05-15-tui-spec-35-composer-overlays-v.md` | CMO5-1..16 — single case-policy for slash-command identity; super-chain audit; class-attr-as-default cleanup across overlays | CMO5-1..4 | ILCASE-1 (case policy single helper); ILSUPER-CHAIN-1 (every `on_mount`/`on_unmount` chains super); ILMIXIN-INIT-1 (`__init_subclass__` instance-state audit) |
| 36 | `2026-05-15-tui-spec-36-app-services-v.md` | SVC5-1..16 — service registry + canonical teardown enumeration; clipboard contract repair; osc52 driver routing | SVC5-1..5 | ILSERVICE-1 (every Service-class reachable from registry; teardown enumerates registry) |
| 37 | `2026-05-15-tui-spec-37-hygiene-v.md` | HYG5-1..17 — gate widening to `run_worker(thread=True)`, `call_after_refresh`, raw-string regex; lazy-import drift cleanup | HYG5-1..5 | Unified `_worker_bodies()` AST helper covering both `@work(thread=True)` and `run_worker(thread=True)`; ILGUARD-1 widened to include `call_after_refresh` |

The gate column is the *test of done*. v4 specs each declared "fix all listed items"; v5 round must each ship an invariant test that asserts the *next* instance of the same pattern will fail loudly. Otherwise v6 will surface the same shapes again.

---

## Convergence note

Five rounds of audit-and-fix on this codebase, each landing ~90 findings, each on a same-day spec batch. The pattern has stabilised around six architectural seams (chokepoints, registries, gates, view-axes, super-chains, case-policies). The marginal *value* of the next audit pass depends entirely on whether Specs 32-37 ship the gates (not just the fixes). If they do, v6 should show a step-function drop in HIGH count. If they don't, the same six themes will produce a sixth set of 90 findings.

Recommended sequence:
1. Land Spec 32 (streaming) first — STR5-1 is user-visible (`{GLYPH_ERR}` literal in error summaries) and the cheapest of the HIGHs.
2. Land Spec 36 (services) second — SVC5-1 is a crash path on context-menu paste fallback.
3. Spec 37 (hygiene gates) provides the auto-discovery surface for everything else and should land before 33-35 so they can rely on the widened gates.
4. Specs 33, 34, 35 in any order — they touch independent surfaces.
