# Hermes Textual TUI — Deep Audit (2026-05-17)

Branch: `feat/textual-migration` @ commit `a6ab14498`
Scope: `hermes_cli/tui/` (~71k LOC, 196 .py files) plus `tui_gateway/`
Method: 6 parallel Opus-4.7 read-only subagents across distinct subsystems; findings
deduplicated and grouped here by theme/severity.

This report is **read-only**: no edits. Companion specs (DA-A through DA-J) follow as
separate DRAFT files in `/home/xush/.hermes/spec_da_*.md`.

---

## Severity legend

- **CRITICAL** — crash, data loss, or contract violation reachable from normal use
- **HIGH** — silent regression, race window, or invariant break that survives review
- **MEDIUM** — correctness/performance smell that will bite during incident response
- **LOW** — drift, hygiene, dead code

---

## CRITICAL (8)

1. **C1 — `action_show_usage` calls undefined `_dismiss_all_info_overlays`**
   `hermes_cli/tui/app.py:2085`. F2 keystroke raises `AttributeError`. The method
   was moved to `ContextMenuService.dismiss_all_info_overlays()` during Wave-2 Spec C
   (memory `feedback_wave2_gotchas.md`); the bare-self call was missed in the rename.

2. **C2 — `action_show_usage` / `action_show_keymap` bypass `show_overlay()` API**
   `app.py:2071, 2093`. Direct `add_class("--visible")` skips `push_modal`,
   `_focus_caller` capture, and modal-stack arbitration. Escape will not restore focus;
   modal stack sees a non-modal-looking modal.

3. **C3 — `FeedbackService.flash()` called single-arg in render-failure path**
   `app.py:1529`. Inside an `except` block intended to surface render errors, the
   one-argument call raises `KeyError` (channel missing), masking the original
   exception with a different one.

4. **C4 — Worker-thread mutation of Textual reactives in `IOService.write_output`**
   `hermes_cli/tui/services/io.py:174-192`. Direct assignment to
   `app.status_output_dropped`/`app.status_output_pressure` reactives from a
   non-loop thread plus increment of `_io_dropped_chunks_this_turn`. Watcher
   reentrancy / render deadlock surface.

5. **C5 — `SessionsService` mutates `SessionIndex` from worker threads**
   `services/sessions.py:321,349`. `index.add_session`/`remove_session` called inside
   `@work(thread=True)` bodies with no marshalling and no lock. Concurrent
   create + kill races corrupt the index.

6. **C6 — `tool_result_parse._ERROR_DISPLAY` keyed on wrong taxonomy**
   `tool_result_parse.py:1136-1144`. `_ERROR_DISPLAY` keys are the legacy lowercase
   shorthand (`timeout/exit/signal/auth/network/parse`) while v3.7 closed the
   taxonomy on `ENOENT/EACCES/ENOTDIR/EINVAL/ENETUNREACH/TIMEOUT/signal/usage/runtime/error`
   (`services/error_taxonomy.py`). `ToolComplete.error_kind` is never bridged through
   `classify_error`, so `ENOTDIR`, `EINVAL`, `ENETUNREACH`, `USAGE`, `RUNTIME` never
   reach the icon resolver — they silently fall back to `"network"` at
   `tool_result_parse.py:1155/1169`. Concept v3.7 B-4 closure is **structurally broken**.

7. **C7 — `tool_group._recompute_group_state` ignores `PENDING`/`GENERATED`/`REMOVED`**
   `tool_group.py:160-189`. Concept §834 requires lingering PENDING children to keep
   the group at `RUNNING`; current code returns `PENDING`. `REMOVED` falls through the
   `else` because it is absent from the local terminal set on line 180.

8. **C8 — `tool-tier-exec-accent` / `tool-tier-query-accent` are unreachable skin keys**
   `body_renderers/_grammar.py:87,206`. `SkinColors.from_app` iterates
   `TIER_KEYS = {file, exec, query, agent}` but `COMPONENT_VAR_DEFAULTS` only declares
   `file` and `agent`. Skins cannot set `exec`/`query`; they collapse to `accent`
   regardless. No gate flags the gap because the names appear in zero declaration
   sources.

---

## HIGH (cross-section synthesis)

### H-Thread / lifecycle

- **H1** `response_flow.py:2001` — bare `app.call_from_thread(_do_mount)` not
  routed through `safe_call_from_thread`. Will raise `RuntimeError` into the
  worker on shutdown (only such site).
- **H2** `services/bash_service.py:157` — `self._running = False` set from worker
  finally; read by event loop in `is_running`/`run()` reentry guard.
- **H3** `services/watchers.py:159` — `_git_poll_in_flight = False` in worker;
  classic toggle-flag race against `_trigger_git_poll` at L116.
- **H4** `services/theme.py:40,86` — module-level `_skin_consumers` list mutated
  without lock; iterated from any thread that constructs/teardowns animation widgets.
- **H5** `app.py:2334-2344` — `on_click`/`on_*` forwarders delegate to services
  without mount checks; click during `shutdown_services` resolves stale service refs.

### H-Overlay correctness

- **H6** `overlays/interrupt.py:262-294, 423` — `present(replace=True)` re-pushes
  the same overlay after `_teardown_current` already popped it; `_activate` then
  pushes again. Duplicate stack entries; one Esc leaves a stale entry that
  `services/context_menu.py:451` has to scrub.
- **H7** `overlays/_legacy.py:35-47` — `ImportError` fallback installs no-op
  `_cfg_save_config`/`_cfg_set_nested`; silently discards every config write.
  `hermes_cli.config` is always present in this package.
- **H8** `overlays/interrupt.py:152, 210` — Mixin BINDINGS lost via
  `_merge_bindings`; subclass redeclares without `dismiss_modal`. Escape only
  reaches `action_dismiss`; `action_dismiss_modal` override at L321 is unreachable.
- **H9** `overlays/interrupt.py:331-352` — `dismiss_overlay()` "no payload" branch
  pops modal + removes `--modal` class without restoring focus.
- **H10** `overlays/_legacy.py:177, 680` — `SessionOverlay.on_unmount` /
  `ToolPanelHelpOverlay.on_unmount` are `pass`; if these "permanent" widgets are
  unmounted (test teardown, screen swap), `push_modal` registration leaks.

### H-Composer / input

- **H11** `input/widget.py:802` — async `_on_key` skips `super()._on_key` on early
  returns. Future TextArea-base updates that add Enter/Tab semantics will be
  silently nullified.
- **H12** `input/widget.py:892` — bash detection regex runs on `self.text`, not
  `value[:cursor]`. Multi-line drafts with `!` in any leading line flip BASH.
- **H13** `input/_autocomplete.py:48-65` — SLASH branch re-implements regex on
  `self.value`; `detect_context` uses `value[:cursor]`. Two sources of truth for
  the same predicate; KIND can disagree with itself.
- **H14** `input/_history.py:114-160` — `_save_to_history` rewrites entire
  history file synchronously on every submit. Multi-line entries at 5000-entry
  cap can stall the event loop on Enter.
- **H15** `input/_path_completion.py:142-152` — `_working_directory()` re-resolves
  on every keystroke; no per-search caching of cwd.

### H-Widgets

- **H16** `widgets/prose.py:269-275` — `_visual_row_offsets` deferred-write path
  captures `idx` at function entry; replay can land in stale slot if other
  writes advanced `_logical_count` in between → prefix-sum desync.
- **H17** `widgets/message_panel.py:289-320` — `MessagePanel.__init__` instantiates
  child Textual widgets (`TitledRule`, `CopyableBlock`) **before** `super().__init__`;
  violates DOMNode init contract.
- **H18** `widgets/message_panel.py:293` — class-level `_msg_counter += 1`
  unsynchronised; concurrent panel construction (subagent flush + main turn)
  can produce duplicate widget IDs.
- **H19** `widgets/thinking.py:428-473` — large mutable instance state declared
  as **class attributes** with no `__init__`. Tested parallelism / hot-reload
  exhibits cross-instance state bleed.
- **H20** `widgets/nameplate.py:130-135` — duplicate `__init__` assignments;
  signals botched merge.
- **H21** `widgets/plan_panel.py:563, 678` — local `_collapsed` reactive mirrors
  `app.plan_panel_collapsed`; manual sync; watcher failure leaves stale local copy.
- **H22** `widgets/bash_output_block.py:43-46, 71` — `max-height: 30` container
  with `overflow-y: hidden` inner log → output >30 rows is **silently clipped**
  with no scrollbar.
- **H23** `widgets/thinking.py:1005-1006, 1039-1040` — `assert
  threading.current_thread() is main_thread()` wrapped in `except Exception:` →
  `AssertionError` is swallowed at DEBUG, defeating the guard.

### H-Tool blocks

- **H24** `tool_blocks/_streaming.py:727-728` — `StallLevelChanged` fires only on
  `NONE→SOFT` edge. Two-tier stall escalation (concept §455: 5/30/90s) is invisible
  to consumers.
- **H25** `tool_blocks/_streaming.py:971-1005` — `set_block_state` drops `REMOVED`
  and `PENDING`. REMOVED is a terminal state in `services/tools.py:88,95` but does
  not arm the settled timer.
- **H26** `tool_panel/layout_resolver.py:473-497` — `CANCELLED` phase falls into
  "Unknown/future" else; mapped to `DEFAULT` density silently.
- **H27** `tool_blocks/_header.py:91-102` — `_REMEDIATION_BY_CATEGORY` keyed on
  uppercase `ErrorCategory.value` while caller passes lowercase shorthand from
  `ToolComplete.error_kind`. Same C6 disconnect, second surface.

### H-Skin / theming

- **H28** `body_renderers/_grammar.py:189-190, 221-222` — `icon-dim` and
  `separator-dim` are consumed via `css_vars.get(...)` but **declared nowhere**
  (no COMPONENT_VAR_DEFAULTS, no TCSS, no DESIGN.md, no skin YAML). Bake-in
  defaults are used regardless of skin.
- **H29** `streaming_microcopy.py:13-20` — Top-level imports from
  `body_renderers` and `tool_blocks` retrace the documented circular path
  (`feedback_streaming_microcopy_circular_import.md`). Currently saved only by
  lazy imports in `tool_blocks/_streaming.py:694,930`. No gate enforces the lazy
  discipline.

---

## MEDIUM (excerpt — full list in spec mapping)

- **M1** `app.py:533` `_emitted_guardrail_keys` set grows unbounded.
- **M2** `app.py:524, 415-422` `_browse_badge_widgets` list retains refs to
  potentially-unmounted widgets between browse sessions.
- **M3** `services/feedback.py:309-310` `_channels` / `_active` dicts have no
  auto-deregister on widget unmount.
- **M4** `services/clipboard.py:56-69` fresh `ThreadPoolExecutor` per `read_text()`.
- **M5** `app.py:2392-2403` `get_css_variables()` allocates fresh dict every call
  (Textual calls this frequently during CSS resolution).
- **M6** `overlays/interrupt.py:419-441` double-pop risk in `_render_current`
  failure teardown.
- **M7** `overlays/interrupt.py:556-575` `_tick_countdown` racing user Enter on
  same payload — no `_resolving` guard, double `on_resolve` possible.
- **M8** `tools_overlay.py:259, 410` `ToolsScreen` lost `ModalOverlayMixin`
  (CMPDRIFT-8) but docstring still references `super().on_unmount` → `pop_modal`.
- **M9** `drawbraille_overlay.py:580-588` `on_unmount` wipes global SDF cache;
  unsafe if multiple Drawbraille widgets ever coexist.
- **M10** `input/_autocomplete.py:115-156` DYM debounce flaps on rapid mistyping
  because dedup key is fragment string.
- **M11** `input/widget.py:236-258` middle-click paste shells `xclip`/`wl-paste`
  on UI thread; no in-flight guard.
- **M12** `services/commands.py:62-244` slash-command arg parsing has no shell-style
  quoting; `/` alone silently no-ops; `try_auto_title` truncates with `[:48]`
  (codepoint split).
- **M13** `widgets/output_panel.py:71, 113-115` `scroll_state` setter writes
  trigger `watch_scroll_state` which can re-enter the setter; unguarded recursion.
- **M14** `tool_result_parse.py:1196-1209` `parse()` defaults to `generic_result_v4`
  on unknown category and only logs at DEBUG.
- **M15** `tool_blocks/_streaming.py:1186-1200` `_auto_renderer_kind` folds
  TABLE/JSON/LOG/SEARCH to PLAIN; HERO eligibility (`_HERO_KINDS = {DIFF, JSON, TABLE}`)
  cannot fire from this path.
- **M16** `tool_group.py:611-613` silent 20-child recompute cutoff; group with 21+
  children retains stale aggregates indefinitely (concept budget is 100).
- **M17** `tool_group.py:486` `BINDINGS` references `action_peek_focused` which
  doesn't exist. Shift+Enter silently no-ops.
- **M18** `theme_manager.py:351` `drawbraille-fg` in COMPONENT_VAR_DEFAULTS but no
  TCSS `$var:` declaration; any future TCSS reference falls back to `#00d7ff`.
- **M19** `anim_engines/__init__.py:101-130` vs `registry.py:54` — `sdf_morph` in
  `_RAW_ENGINE_META`/`ANIMATION_LABELS` but excluded from `ENGINES`. Two-source-of-
  truth (`ENGINES` membership + `_NON_CAROUSEL_ENGINES`) silently mismatch.
- **M20** `widgets/thinking.py:180-181, 268, 471-472, 1066` — five parallel
  hardcoded `#7b68ee`/`#00bcd4`/`#888888` defaults; SK-8 hex gate **excludes**
  `widgets/thinking.py`.
- **M21** `services/feedback.py:478, 492, 497` — comment-only exemptions without
  `il-ex-1-exempt:` token; ILEX gate will flag if/when it sweeps `services/feedback.py`.
- **M22** `services/sessions.py:117, 226, 229, 218, 223` — six bare-swallow blocks
  with debug-only "intentional_fire_and_forget" tags; one failure can leave a
  daemon thread alive across `os.execvp`.
- **M23** `services/browse.py:99` — `_mount_minimap` flips `app._browse_minimap = False`
  on any `AttributeError`/`RuntimeError`; unrelated AttributeError inside
  `OutputPanel.mount` flips the flag while minimap is actually mounted.
- **M24** `body_renderers/streaming.py:362-363` — `_log.debug` reports stale source
  line ("body_renderers.streaming:359"); investigators land off-by-three.

---

## LOW (excerpt)

- **L1** `overlays/_legacy.py:35-47, 646` — ConfigOverlay imports from
  `_legacy.py`; coupling means deleting legacy code breaks ConfigOverlay.
- **L2** `overlays/reference.py:118-122` vs `_legacy.SessionOverlay.dismiss_overlay:213`
  — `pop_modal` ordering vs `remove_class` differs across "permanent" overlays.
- **L3** `widgets/overlays.py:519-528` HistorySearchOverlay `ctrl+c` dismiss
  collides with global interrupt convention; silently swallows Ctrl+C while
  overlay focused.
- **L4** `widgets/_events.py:13-19` three module-level `threading.Event` sentinels
  inherit state between successive `HermesApp` constructions in tests.
- **L5** `input/_history.py:23-32` `_show_ghost_legend` consumes one-shot gate
  before legend bar is queried; query failure permanently disables legend.
- **L6** `tool_blocks/_streaming.py:1075` vs `tool_panel/_actions.py:30-38` —
  RendererKind cycle and ResultKind cycle list different orderings; SEARCH is in
  one cycle and not the other.
- **L7** `body_renderers/_grammar.py:213-231` `SkinColors.default()` and dataclass
  field defaults duplicate the palette three times.
- **L8** `sdf_splash.py:32` hardcoded splash colour `#00ff66`; runs pre-skin so
  cannot reach `theme_manager`, but should mirror `drawbraille-canvas-color`.
- **L9** `app.py:466-468` `delattr(AssistantNameplate, "app")` mutates class at
  runtime; surprising under parallel app construction.
- **L10** `widgets/fps_counter.py:54, 63` bare hex defaults `#d8d8d8`/`#888888`
  with no exempt tag; file not in 7-file gate.
- **L11** `build_skin_vars.py:475-489` `write_tcss` first invocation appends
  duplicate `$var:` block at EOF that may shadow hand-curated declarations.

---

## Cross-cutting patterns (systemic)

1. **Worker-thread state mutation bypass.** Multiple worker bodies write fields
   read on the event loop without `safe_call_from_thread`: `BashService._running`,
   `WatchersService._git_poll_in_flight`, `IOService.write_output` (reactives + counter),
   `SessionsService.index.{add,remove}_session`, `response_flow._do_mount`. The
   canonical marshalling helper exists but is applied inconsistently — boolean
   flags are usually exempted "because GIL". **Largest hidden-race surface in the
   codebase.**

2. **Two parallel error vocabularies.** `ToolComplete.error_kind` carries the
   legacy lowercase shorthand; `ErrorCategory` (concept v3.7) is uppercase. Icon
   resolver (C6), remediation table (H27), and recovery hints each pick one
   half; the upper half (`ENOTDIR`, `EINVAL`, `ENETUNREACH`, `USAGE`, `RUNTIME`)
   never reaches the renderer.

3. **State-transition tables in three modules each cover a different subset of
   `ToolCallState`.** Resolver elides `CANCELLED`, group-state elides
   `PENDING/REMOVED/GENERATED`, block `set_block_state` elides `PENDING/REMOVED`.
   v3.7 added `PENDING+REMOVED` but coverage is uneven across owners.

4. **`except Exception:` with `_log.debug`-only swallow has metastasised.**
   Hundreds of `il-ex-1-exempt: …` tags many of which mask real programmer
   errors (assertion swallowing in `thinking.py`, feedback channel call failures,
   browse minimap flag flips on unrelated errors). The gate enforces the tag
   format, not the **correctness of the justification**. Reviewers can no longer
   tell signal from boilerplate.

5. **DOM `query_one` in hot paths without caching.** Watchers and tick callbacks
   call `app.query_one(...)` per event; only `_cached_input_area` /
   `_cached_spinner_overlay` are memoised. Each query walks the DOM; under 100+
   children this matters at 7–30Hz tick cadences.

6. **Three parallel sources of truth for the palette.**
   `COMPONENT_VAR_DEFAULTS` (theme_manager), `hermes.tcss` declarations, and
   `SkinColors.default()` / class field defaults in `_grammar.py`. Only
   TCSS↔Python drift has an enforced gate (`_check_drift` in `build_skin_vars.py`);
   SkinColors copy drifts silently.

7. **Lookup-without-declaration.** `icon-dim`, `separator-dim`,
   `tool-tier-exec-accent`, `tool-tier-query-accent` are consumed via
   `css_vars.get(key, fallback)` but absent from every declaration source. No
   gate flags "Python reads a key that exists in zero declaration sources." Per
   `reference_single_level_css_var.md` this is the dangerous case.

8. **SK-8 hex gate scope is narrower than the actual hex surface.** Gate covers
   7 files (`overlays/interrupt.py`, `widgets/plan_panel.py`, `overlays/_legacy.py`,
   `streaming_microcopy.py`, `widgets/renderers.py`, `completion_list.py`,
   `widgets/nameplate.py`). `widgets/thinking.py`, `sdf_splash.py`,
   `body_renderers/_grammar.py` palette body, `anim_engines/*` are excluded —
   most of the audited hex literals live in untracked files.

9. **Lazy-import circular protection is policy, not gated.** Only the
   `stall_level` extraction and the lazy imports inside `tool_blocks/_streaming.py`
   prevent the documented `streaming_microcopy → body_renderers → tool_blocks →
   _streaming → streaming_microcopy` cycle. No test asserts the discipline.

10. **Pattern drift across "permanent" overlays.** Each overlay independently
    re-implements show/dismiss/push/pop with subtle ordering differences (focus
    restore before vs after `pop_modal`; `remove_class` before vs after; `on_unmount`
    as `pass` vs missing). No shared helper.

11. **Two-source-of-truth predicates.** Slash detection in `_autocomplete.py` vs
    `completion_context.detect_context`; bash detection on `self.text` vs
    `value[:cursor]`; RendererKind cycle vs ResultKind cycle. Each creates a class
    of "the system disagrees with itself" edge cases.

12. **Class-attribute defaults for mutable instance state.** `ThinkingWidget`,
    `PlanPanel._active_hide_timer`, multiple animation engines declare instance
    state at class scope with no `__init__`. Each adds shared-state hazards
    under tests / hot-reload (memory: `feedback_widget_property_leakage.md`).

13. **Membership-gated metadata.** Animation engine registry uses three independent
    membership tests (`ENGINES`, `_NON_CAROUSEL_ENGINES`, `PHASE_CATEGORIES`); a new
    engine added to one but not all three is silently unreachable. Same shape as
    feedback memory `feedback_module_split_mutable_globals.md`.

14. **Unbounded growth structures.** `_emitted_guardrail_keys` (set),
    `_browse_badge_widgets` (list), `_channels`/`_active` (FeedbackService dicts),
    `_skin_consumers` (module-level list). Long sessions exhibit slow growth.

---

## Spec mapping

The findings above are addressed in 10 DRAFT specs in `/home/xush/.hermes/`:

| Spec | Title | Issues addressed |
|------|-------|-------------------|
| DA-A | Thread-safety convergence — worker→loop marshalling | C4, C5, H1, H2, H3, H4 |
| DA-B | Error taxonomy unification — v3.7 closure | C6, H27, M14 |
| DA-C | Tool block state coverage — PENDING/REMOVED/CANCELLED/GENERATED | C7, H24, H25, H26, M15, M16 |
| DA-D | Skin token discipline — declaration-source gate | C8, H28, H29, M18, M20, L7, L8, L10 |
| DA-E | Overlay lifecycle hygiene — modal stack invariants | C1, C2, H6, H7, H8, H9, H10, M6, M7, M8, M9, L1, L2, L3 |
| DA-F | Composer/input correctness — single-source predicates | H11, H12, H13, H14, H15, M10, M11, M12 |
| DA-G | Widget initialization hygiene | H16, H17, H18, H19, H20, H21, H22, H23, M13, L4 |
| DA-H | Exception justification quality gate | C3, M21, M22, M23, M24, M5 |
| DA-I | Unbounded-growth audit + cache discipline | M1, M2, M3, M4, M5 |
| DA-J | Dead code / registry-drift sweep | M17, M19, L5, L6, L9, L11, plus cross-cut #11/#13 |

All specs carry status `DRAFT`; per CLAUDE.md they must be reviewed (zero-issue
fresh-reviewer pass) before promoting to `APPROVED` and implementation.
