# TUI Deep Audit v4 — survivors after Specs 20-25

**Date:** 2026-05-14
**Status:** DRAFT (audit only — fix specs to follow)
**Branch:** `feat/textual-migration` (HEAD `cee8d28f8`)
**Parent audits:**
- `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (v1)
- `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (v2)
- `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (v3)

**Method:** six parallel Opus subagents, one per surface slice. Each was briefed against the v3 audit slice for its area plus the Spec 20-25 implementation commit, and instructed to look for *survivors, regressions, and newly-introduced issues* — not duplicates of the v3 findings already fixed.

Per-slice raw findings: `/home/xush/.hermes/audit-v4-2026-05-14/`.

---

## Totals

| Severity | Count |
|---|---|
| HIGH | 28 |
| MED | 46 |
| LOW | 23 |
| **Total** | **97** |

| Slice | File | HIGH | MED | LOW | Total |
|---|---|---|---|---|---|
| Streaming pipeline | `streaming.md` | 4 | 8 | 4 | 16 |
| Tool blocks / panel | `tool_blocks.md` | 7 | 8 | 3 | 18 |
| Skin / animation | `skin_animation.md` | 3 | 7 | 4 | 14 |
| Composer / overlays | `composer_overlays.md` | 4 | 8 | 4 | 16 |
| App / services / threading | `app_services.md` | 4 | 8 | 4 | 16 |
| Hygiene / widgets / invariants | `hygiene_widgets.md` | 6 | 7 | 4 | 17 |

---

## Cross-slice themes

Five patterns recur. The first three are *direct repeats* of v3's themes — the architectural primitives landed, but the discipline that has to use them did not propagate. Specs 26-31 should treat propagation as part of "done," not a follow-up.

### 1. Chokepoint imbalance redux (Spec 20 regressions)
STR4-1, STR4-2, STR4-3 form a triplet. Spec 20 (STR3-1, STR3-2) tried to clean up the `_commit_to_log` / `_commit_to_log_inline` dual-chokepoint by removing the duplicate `_dup_body_ring` append and re-arming `_last_prose_idx`. The fix was applied to two write sites — but the engine has **at least six commit sites** (footnotes, math, HR, code-fence-fallback, injected blanks, prose). The two patched paths now disagree with the other four:
- `_last_prose_idx` is armed on blank/separator commits → emoji-suffix `startswith` decoration fires on non-prose lines.
- `_dup_body_ring` is no longer populated by the unpatched sites → CSDP-2 cross-section dedup window goes empty for long outputs.
- `_apply_write_to_log` (emoji-suffix path) rewrites `_log_plains[prev_idx]` but never refreshes the ring — guaranteed false-positive drops of later legitimate re-emissions.

**Lesson, repeated from v3:** dual-chokepoint patterns need an *invariant test that asserts agreement across all commit paths*, not a comment.

### 2. Registry-without-discipline (Specs 22, 24)
Three new registries landed; none of them is consistently used:
- **`_track_timer` (Spec 24).** 8+ producers wire timers in (BashService watchdog, others) but **zero call sites deregister** on natural fire. Service teardown loop is still a hardcoded list (SVC4-10) that omits `_svc_feedback`, `_svc_clipboard`, `_svc_plan`. `AppScheduler.after` and `commands._revert_timers` bypass `_track_timer` entirely (SVC4-1).
- **Skin-consumer registry (Spec 22).** Wired into the on-disk hot-reload of `apply_skin`, but missed by `check_for_changes` mtime-poll path (SKN4-1) and `_apply_override_dict` config-slider preview path (SKN4-2). Two of three apply paths leave drawbraille resolved-hex, sine cache, and `_warned_sine_periods` stale.
- **ManagedTimerMixin.** `TooltipMixin`, `AssistantNameplate`, `ImageBar`, `OutputPanel` widgets each bypass the mixin with bare `set_timer`/`set_interval`. ILTIMER-1 gate would catch them, except (theme 3).

### 3. Invariant gates with scope holes, again
Spec 25 widened ILANSI-1, ARC2-3, ILCFT-1 (v3 theme #2). The widening is still partial:
- **ILTIMER-1** only scans `services/*.py`. Every widget, overlay, and tool-block bare-timer site slips through — HYG4-2 lists 20+ live callsites.
- **ILCFT-1** `in_try` check accepts *any* enclosing try block. Does not enforce `safe_call_from_thread` as canonical (HYG4-3); three live callsites in `widgets/media.py:186`, `widgets/prose.py:433`, `widgets/code_blocks.py:370`.
- **ILGUARD-1** is a hand-curated 10-method registry (HYG4-4) — new mounted-aware methods added since the registry was authored are not enforced.
- **ARC2-3** cross-pkg gate (Spec 25 widening) misses cross-subpkg re-exports via `widgets/__init__.py` (HYG4-11).
- **`__all__`-only gate** is bypassed by the PEP-562 `__getattr__` lazy shim (`_LAZY_MAP`) that HYG3-4 introduced — `from hermes_cli.tui.widgets import _CopyBtn` resolves fine despite not being in `__all__` (HYG4-1, HYG4-6).

### 4. Symmetry breaks — fix applied to one site, not parallel sites
- **CMO4-1**: ConfigOverlay got the `_stash_draft_before_inject` / restore pair (CMO3-14); SkillPickerOverlay did not. Same draft-loss bug on skill insert.
- **CMO4-3**: inline skill completion uses case-sensitive `startswith`; SkillPickerOverlay uses case-insensitive substring — same `$Fragment` shows two different result sets.
- **TB4-4**: MNAV-1 added MCP suffix-match to BrowserNavigate/Snapshot renderers; BrowserConsoleRenderer still uses exact-match.
- **TB4-12**: `_browser_result_v4` dispatches on raw `tool_name`, defeating the suffix-match renderer pickers downstream.
- **SKN4-4**: SKN3-6 added `on_mount` to the ambient TTE instantiation site; the carousel engine instantiations were missed.

### 5. View-axis still has multiple writers
The "axis bus" cleanup (AXIS-V2, project_axis_bus_sweep_v2) was supposed to leave each axis field with a single writer protected by `__setattr__`. Survivors:
- **TB4-5**: block-level `_kind_override` and `view.user_kind_override` are *both* written by `_do_cycle_kind` / `_do_kind_revert`. They drift after axis-driven clears.
- **TB4-7**: `view.kind` is stamped both from `_maybe_swap_renderer` (renderer path) and from the streaming-tier classifier — last-writer-wins race during transitions.

---

## Index of findings

Severity in brackets. Full body in slice files.

### Streaming pipeline (`streaming.md`)
- STR4-1 [HIGH] STR3-2 over-corrects: `_last_prose_idx` armed on blank/separator commits
- STR4-2 [HIGH] `_dup_body_ring` no longer populated on footnote/math/HR commits
- STR4-3 [HIGH] `_apply_write_to_log` leaves stale `_dup_body_ring` entries after emoji-suffix rewrite
- STR4-4 [HIGH] `MCPBodyRenderer.finalize` AttributeError leak on non-dict
- STR4-5 [MED] `_INLINE_MATH_RE` callback returns `m.group(0)` losing escape context
- STR4-6 [MED] `body_renderers/code.py:_FENCE_RE` O(n²) negative lookahead on body
- STR4-7 [MED] `_RG_LINE_RE` / `extract_sidecar` mis-parse colon-bearing / Windows paths
- STR4-8 [MED] `FallbackRenderer._select_body_renderable` ANSI guard runs on encoded payload
- STR4-9 [MED] `_render_web_search_results` truncation uses `len(desc)` for cell math
- STR4-10 [MED] `PartialJSONCodeExtractor._seek_needle` invalidated on `_buf` trim
- STR4-11 [MED] `_handle_unknown_state` doesn't reset `_fence_opened_at` / fence config
- STR4-12 [MED] `_code_fence_buffer` runaway 500-line accumulation before fallback
- STR4-13 [LOW] `_make_rule` `app.size.width - 6` double-discount on pre-layout
- STR4-14 [LOW] `streaming_microcopy` doubles separator glyph in pad-space mode
- STR4-15 [LOW] `_apply_inline_math` `$$x$$` re-substitution can re-introduce `$` markers
- STR4-16 [LOW] `extract_sidecar` swallows `result_paths[:]` on None

### Tool blocks / panel (`tool_blocks.md`)
- TB4-1 [HIGH] `j` binding shadowing — copy_json kills scroll-down on non-MCP tools
- TB4-2 [HIGH] `_unlock_err_body` is dead code — err-body lock never releases
- TB4-3 [HIGH] `StreamingToolBlock._do_kind_revert` skips body re-render
- TB4-4 [HIGH] `BrowserConsoleRenderer.can_render` exact-match — MCP-wrapped browser tools miss
- TB4-5 [HIGH] Block-level `_kind_override` drifts from `view.user_kind_override`
- TB4-6 [HIGH] `complete()` `_stop_all_managed` before `_flush_pending` — flush expects live timer
- TB4-7 [HIGH] `view.kind` written from swap path AND classifier — axis race
- TB4-8 [MED] `BodyPane.mount_static` orphans block in SubAgentPanel children registry
- TB4-9 [MED] `_do_cycle_kind` `output_raw=copy_content()` returns stale plain mid-stream
- TB4-10 [MED] `ToolBlock.replace_body_widget` leaks `_duration_timer`
- TB4-11 [MED] `ChildPanel.compose` lifts header but skips `_collapsed_strip`
- TB4-12 [MED] `_browser_result_v4` dispatches on raw tool_name — defeats suffix-match
- TB4-13 [MED] `_render_compact_body` doesn't restore `_block` detach state on tier exit
- TB4-14 [MED] `FooterPane._refresh_visibility` reads `parent._block` nulled by TB3-6
- TB4-15 [MED] `_dismiss_skeleton` orphans `_skeleton_pulse_timer` from managed list
- TB4-16 [LOW] `RendererKind` cycle order inconsistent
- TB4-17 [LOW] `BrowserSnapshotRenderer._count_nodes` called on possibly-None snapshot
- TB4-18 [LOW] `tool_blocks/__init__.py` omits `StallLevelChanged` export

### Skin / animation (`skin_animation.md`)
- SKN4-1 [HIGH] Hot-reload `check_for_changes` bypasses skin-consumer registry
- SKN4-2 [HIGH] `_apply_override_dict` calls `tm.apply()` without walking consumers
- SKN4-3 [HIGH] `sdf_splash` leaves cursor hidden when engine constructor raises
- SKN4-4 [MED] Carousel engine instantiations skip `on_mount` consumer-registration
- SKN4-5 [MED] `tte_runner.run_effect` hardcodes `tc.frame_rate = 0`, ignoring params
- SKN4-6 [MED] `unregister_skin_consumer` bound-method dedup fragile across re-mount
- SKN4-7 [MED] Banner-geo cache key misses palette-only hot-reload invalidation
- SKN4-8 [MED] `_clear_rgb_cached`/`_clear_sine_table_cached` patched via patch.object — registry won't call patched fn
- SKN4-9 [MED] `SDFBaker._cache` FIFO eviction not thread-safe
- SKN4-10 [MED] `_register_animation_skin_consumers` dedup OK but on hot path
- SKN4-11 [LOW] `_filter_engine_meta` at module-import — late `ENGINES` adds invisible
- SKN4-12 [LOW] `theme_manager._source_mtime` re-derived from file (SKN3-3 partial)
- SKN4-13 [LOW] `CharacterPacer._warned_no_app` instance-bound; can't reset per-thread
- SKN4-14 [LOW] `_resolve_color` rich.color path caches nothing — per-frame parser cost

### Composer / overlays (`composer_overlays.md`)
- CMO4-1 [HIGH] SkillPickerOverlay loses live draft — CMO3-14 not applied symmetrically
- CMO4-2 [HIGH] `_resolve_assist` PICKER rollback re-enters `_resolve_assist` synchronously
- CMO4-3 [HIGH] Skill inline filter case-sensitive vs picker case-insensitive
- CMO4-4 [HIGH] `_focus_caller` is class attribute shared across all modal mixin users
- CMO4-5 [MED] `_open_skill_picker` idempotent-reuse skips top-of-stack guard
- CMO4-6 [MED] `ContextMenu.show` double `--modal` after dismiss-race
- CMO4-7 [MED] `_resolve_assist` PICKER→NONE rollback skips NONE teardown
- CMO4-8 [MED] `_save_to_history` `_history_idx` reset before disk write
- CMO4-9 [MED] `_is_known_slash_command` rejects multi-word for parents with no subcommands
- CMO4-10 [MED] `_AutoDismissBubble` posted even when focus-capturing modal now on stack
- CMO4-11 [MED] `InterruptOverlay._activate` modal-push after render — exception leaves visible-but-unstacked
- CMO4-12 [MED] `watch_items` highlight-preservation collides on missing `insert_text`
- CMO4-13 [LOW] `ContextMenu.on_blur` dismiss-vs-action-path token-bump race
- CMO4-14 [LOW] `action_accept_autocomplete` `self.value =` fires text-changed, nukes draft_stash
- CMO4-15 [LOW] `TooltipMixin._ensure_tooltip_state` doesn't chain `super().__init__`
- CMO4-16 [LOW] composer-concept.md doesn't document CMO3-10 OVERLAY transition

### App / services (`app_services.md`)
- SVC4-1 [HIGH] `AppScheduler.after` / `_revert_timers` bypass `_track_timer`
- SVC4-2 [HIGH] `BashService` watchdog timer never deregistered — `_app_timers` grows unbounded
- SVC4-3 [HIGH] `_NotifyListener._sock.close` doesn't interrupt blocked `accept()` — 1s shutdown stall
- SVC4-4 [HIGH] `IOService._send_flush` head-drop loses prose chunk against turn-end
- SVC4-5 [MED] `safe_run` `_live_child_pids` leaks on cancellation race
- SVC4-6 [MED] `SessionIndex.write` `already_scheduled` check unprotected by lock
- SVC4-7 [MED] `cancel_all` calls `cancel_group(app, "io_boundary")` with wrong arg
- SVC4-8 [MED] `BashService._watchdog_running` untracked-for-deregister; fires per command
- SVC4-9 [MED] `ClipboardService._spawn` `threading.Timer` untracked
- SVC4-10 [MED] Service teardown omits `_svc_feedback`, `_svc_clipboard`, `_svc_plan`
- SVC4-11 [MED] `_NotifyListener._handle` worker pool `shutdown(wait=False)` — threads outlive app
- SVC4-12 [MED] `services/sessions.py` Popen without PID tracking — orphans survive `cancel_all`
- SVC4-13 [LOW] `_inc_active_media`/`_dec_active_media` use `assert` for thread contract
- SVC4-14 [LOW] `_track_timer` `name` kwarg silently ignored
- SVC4-15 [LOW] `OutputJSONLWriter._flush_buf`/`_rotate` race under rotate_lock
- SVC4-16 [LOW] `_NotifyListener._lock` Lock vs RLock for nested `_sock` access

### Hygiene / widgets (`hygiene_widgets.md`)
- HYG4-1 [HIGH] ARC2-17/HYG3-5 `__all__` gate bypassed by `__getattr__` lazy shim
- HYG4-2 [HIGH] ILTIMER-1 scoped to `services/*.py` only — 20+ widget/overlay/block sites slip through
- HYG4-3 [HIGH] ILCFT-1 `in_try` accepts any try — doesn't enforce `safe_call_from_thread`
- HYG4-4 [HIGH] ILGUARD-1 hand-curated 10-method registry; doesn't auto-grow
- HYG4-5 [HIGH] `_force_width_ready_fallback` writes to `self.app` post-mount with no guard / cancel
- HYG4-6 [HIGH] `_LAZY_MAP` re-exports private names — undermines ARC2-3 boundary
- HYG4-7 [MED] `TooltipMixin.set_timer` bare; docstring encourages no ManagedTimerMixin
- HYG4-8 [MED] `AssistantNameplate` manages two timers manually, no ManagedTimerMixin
- HYG4-9 [MED] `widgets/media.py:186`, `widgets/prose.py:433` bare `call_from_thread`
- HYG4-10 [MED] `_grapheme.py:59` ZWJ joiner allows joining to Mn/Me combining marks
- HYG4-11 [MED] ARC2-3 misses cross-subpkg re-exports via top-level `widgets/__init__.py`
- HYG4-12 [MED] `ImageBar._shimmer_step` has no `on_unmount` cancel
- HYG4-13 [MED] `SubAgentPanel.set_result_summary` HYG3-8 docstring stale
- HYG4-14 [LOW] ILTIMER-1 `_enclosing_fn_name` walk-order, not innermost containment
- HYG4-15 [LOW] ILCFT-1 `_check_file` doesn't skip `_thread_utils.py` itself
- HYG4-16 [LOW] `_browse_types.py` retire shim still imported by `browse_minimap.py`
- HYG4-17 [LOW] `widgets/__init__.py` eagerly imports `clear_hint_cache` — defeats HYG3-4 lazy intent

---

## Suggested spec packaging

Recommend six fix specs (numbered 26-31), one per slice, with cross-cutting items grouped where natural:

| # | Spec | Scope | Anchor finding |
|---|---|---|---|
| 26 | `2026-05-14-tui-spec-26-streaming-iv.md` | STR4-1..16 — chokepoint imbalance fix + ring/idx invariant tests, ANSI/regex fixes | STR4-1..3 cluster |
| 27 | `2026-05-14-tui-spec-27-tool-blocks-iv.md` | TB4-1..18 — kind/binding/lock dead code, browser MCP suffix sweep, view-axis writer reduction | TB4-1..7 cluster |
| 28 | `2026-05-14-tui-spec-28-skin-animation-iv.md` | SKN4-1..14 — three-path consumer-walk, SDF cursor safety, frame-rate honoring | SKN4-1..3 |
| 29 | `2026-05-14-tui-spec-29-composer-overlays-iv.md` | CMO4-1..16 — draft-stash symmetry, modal-mixin per-instance state, picker filter parity | CMO4-1..4 |
| 30 | `2026-05-14-tui-spec-30-app-services-iv.md` | SVC4-1..16 — `_track_timer` deregister discipline + service teardown loop completeness | SVC4-1..4 |
| 31 | `2026-05-14-tui-spec-31-hygiene-iv.md` | HYG4-1..17 — gate scope widening (ILTIMER, ILCFT, ILGUARD, __all__), `__getattr__` shim hardening | HYG4-1..6 |

Each spec should include the cross-slice theme it touches as a **convergence criterion**: not "every listed item fixed" but "the dual-chokepoint invariant test passes" / "the registry's natural-fire deregister is enforced" / "the gate scope-list is auto-discovered." Otherwise v5 will surface the same regressions.

---

## Convergence note

This is the fourth round of audits in a row to land 90+ findings against a codebase that received specs the same day. The pattern is converging on a small set of architectural seams (chokepoints, registries, gates, view-axis) where every spec lands its declared fixes but the *invariant guard* is either absent or under-scoped. The recommendation embedded above — each new spec must ship its own gate that auto-discovers the next instance of the pattern — is the only path to v5 having a materially shorter list.
