# TUI Deep Audit v3 — survivors after Specs 01-19

**Date:** 2026-05-14
**Status:** DRAFT (audit only — fix specs to follow)
**Branch:** `feat/textual-migration`
**Parent audits:**
- `/home/xush/.hermes/2026-05-13-tui-deep-audit.md`
- `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md`

**Method:** six parallel Opus subagents, one per surface slice. Each was briefed against the prior audits and asked to find *survivors, regressions, and newly-introduced issues* — not items already covered by the 19 specs landed today. Per-slice raw findings in `/home/xush/.hermes/audit-v3-2026-05-14/`.

---

## Totals

| Severity | Count |
|---|---|
| HIGH | 27 |
| MED | 49 |
| LOW | 32 |
| **Total** | **108** |

| Slice | File | HIGH | MED | LOW | Total |
|---|---|---|---|---|---|
| Streaming pipeline | `streaming.md` | 3 | 8 | 6 | 17 |
| Tool blocks / panel | `tool_blocks.md` | 7 | 9 | 4 | 20 |
| Skin / animation | `skin_animation.md` | 3 | 7 | 3 | 13 |
| Composer / overlays | `composer_overlays.md` | 4 | 10 | 6 | 20 |
| App / services / threading | `app_services.md` | 4 | 8 | 6 | 18 |
| Hygiene / widgets / invariants | `hygiene_widgets.md` | 6 | 7 | 7 | 20 |

---

## Cross-slice themes

Five patterns recur across multiple slices and deserve coordinated fixes:

1. **Dual-chokepoint drift, again.** Spec 16's ILRING-1 added ring-update at `_commit_to_log`, but the old guards in `_guard_cumulative_prefix` were not removed → double-append (STR3-1). The companion `_commit_to_log_inline` was not updated symmetrically for `_last_prose_idx` (STR3-2). Exactly the failure mode Spec 16 was meant to prevent. **Lesson:** the dual-chokepoint pattern needs an *invariant test*, not just a comment.

2. **Invariant gates with logic holes.** Three gates landed in Specs 14 & 19 don't actually enforce what they claim: ILANSI-1 hard-codes a stale file path (HYG3-1), ARC2-3 cross-pkg gate returns None for top-level imports (HYG3-2), ILCFT-1 only scans 4 hard-coded files (HYG3-3, HYG3-6, HYG3-13). Survivors of the very issues the gates were meant to catch are sitting in the tree.

3. **Cache-clear coverage gaps after skin swap.** Spec 18 added `_rgb_cached.cache_clear()` + sine-table clear on interactive swap, but missed `DrawbrailleRenderer._resolved_color*` strings (SKN3-1) and `_resolved_multi_color_rgbs` (SKN3-8). User-visible stale colours after `/skin <name>`.

4. **Timer & worker registry is write-only.** Spec 15 added `app._app_timers` sweep on unmount, but **zero call sites append to it** (SVC3-3). Timers in `ThinkingWidget._do_hide` / `_clear_reserve_fallback` bypass `ManagedTimerMixin._register_timer` (HYG3-7). `SessionIndex._pending_write_timer` (PRF2-2) isn't cancelled on teardown (SVC3-4). The architectural primitive exists; the discipline doesn't.

5. **Density / KIND override is silently non-functional.** TB3-1 + TB3-2 + TB3-3 combine: `_is_unmounted` never resets after first transition, `_do_cycle_kind` references attributes that live on the panel not the block, and the streaming-block BINDINGS dispatch to a non-existent action. User pressing `t`/`T` during streaming does nothing visible *and* causes a permanent freeze on next density toggle.

---

## Index of findings

Numbered per-slice (severity in brackets). See the slice file for the full body (`Problem`, `Why it bites`, `Fix sketch`, `Test sketch`).

### Streaming pipeline (`streaming.md`)
- STR3-1 [HIGH] `_dup_body_ring` double-append on every prose commit
- STR3-2 [HIGH] `_commit_to_log` clobbers `_last_prose_idx` for non-prose commits
- STR3-3 [HIGH] `InlineImageCache.decrement_refcount` drops entry on first call
- STR3-4 [MED] FIFO eviction wrongly described as "oldest"
- STR3-5 [MED] `_microcopy_text` ignores `elapsed_s` for 7 categories
- STR3-6 [MED] `_handle_unknown_state` blank-line gate vs try/finally write-back
- STR3-7 [MED] `_apply_inline_math` runs `_get_math_renderer()` per match
- STR3-8 [MED] `SkinColors._hex_re` rejects valid 3- and 8-digit hex
- STR3-9 [MED] StreamingSearchRenderer truncation threshold inconsistent
- STR3-10 [MED] `select_body_renderable` JSON-scalar short-circuit surprise
- STR3-11 [MED] `_render_web_search_results` string-concat style fragility
- STR3-12 [LOW] `_walk._iwalk` silently swallows OSError for entire dirs
- STR3-13 [LOW] `_alt_strips` returns aliased Strip objects
- STR3-14 [LOW] `_strip_stray_role_glyph_prefix` allows offset-mismatch
- STR3-15 [LOW] `_apply_cont_indent` measures `len(indent)` for cell width
- STR3-16 [LOW] `MathRenderer._SUP_SINGLE` consumes leading caret
- STR3-17 [LOW] `_LITERAL_ANSI_RE` misses `\e` form

### Tool blocks / panel (`tool_blocks.md`)
- TB3-1 [HIGH] `_is_unmounted` never reset → permanent stream stop after density toggle
- TB3-2 [HIGH] `_do_cycle_kind` references undefined block attrs
- TB3-3 [HIGH] StreamingToolBlock `t`/`T` BINDINGS → non-existent action
- TB3-4 [HIGH] `MCP_result_v4` emits `copy_json` filtered out, no handler
- TB3-5 [HIGH] Resolver `resolve()` drops `density_reason` transitions
- TB3-6 [HIGH] `BodyPane.mount_static` breaks `self._block` invariant
- TB3-7 [HIGH] `ChildPanel.compose` skips header lift → density swap destroys header
- TB3-8 [MED] `BodyPane.compose` yields `self._block` only when not None
- TB3-9 [MED] `DiffAffordance` mounted in every FooterPane but `set_diff` never called
- TB3-10 [MED] Duplicate `skill` ToolSpec in `_SEED_SPECS`
- TB3-11 [MED] `VISION` category has no v4 parser entry
- TB3-12 [MED] `_group_header_stats.terminal_stats` dead code
- TB3-13 [MED] `_do_cycle_kind` parent-walk uses `view.kind` (may be ClassificationResult)
- TB3-14 [MED] `BodyPane.mount_static` does not clear `_renderer`
- TB3-15 [MED] Browser-only ResultKind paths missing
- TB3-16 [MED] `_keystroke_log._append` writes without creating parent dir
- TB3-17 [LOW] `_strip_truncation_hint` only matches `web` marker
- TB3-18 [LOW] `tools_overlay.on_mount` super() may not be awaited
- TB3-19 [LOW] `_render_timer` reassignment leaks ownership tracking
- TB3-20 [LOW] `tool_group._STREAMING_ERR_RE` anchored at line-start

### Skin / animation (`skin_animation.md`)
- SKN3-1 [HIGH] Interactive skin swap doesn't refresh `DrawbrailleRenderer` resolved colours
- SKN3-2 [HIGH] `sdf_splash` ignores `baker.failed` after wait
- SKN3-3 [HIGH] `_load_path` resets `_source_mtime_ns` to 0 → spurious reload
- SKN3-4 [MED] `sdf_splash` hard-codes `SDFBaker(font_size=96)` ignoring config
- SKN3-5 [MED] `_color_utils._resolve_color` 4-char `#RGB` path dead, masks failure
- SKN3-6 [MED] `set_ambient_engine` instantiates without `on_mount` lifecycle
- SKN3-7 [MED] `ENGINE_META` has `sdf_morph` but `ENGINES` does not
- SKN3-8 [MED] `_resolved_multi_color_rgbs` not cleared when multi_color empties
- SKN3-9 [MED] `_get_sine_table_cached.cache_clear()` doesn't reset `_warned_sine_periods`
- SKN3-10 [MED] `theme_manager._source_mtime` float field write-only / dead
- SKN3-11 [LOW] `_warn_if_not_hex` no public docstring update
- SKN3-12 [LOW] `SDFBaker._cache` unbounded
- SKN3-13 [LOW] `_apply_overrides` `_log.debug` missing source attribution

### Composer / overlays (`composer_overlays.md`)
- CMO3-1 [HIGH] `_open_skill_picker` blocked by `MinSizeBackdrop` (non-focus-capturing)
- CMO3-2 [HIGH] Stale path-batch arrival resets user's highlighted selection
- CMO3-3 [HIGH] `_handle_paste_result` middle-click race with disabled composer
- CMO3-4 [HIGH] `ContextMenu.on_blur` → `dismiss()` re-entry race
- CMO3-5 [MED] `_handle_paste_result` insert_text bypasses ghost/autocomplete state machine
- CMO3-6 [MED] `action_undo` swallows TextArea undo silently when no `_last_drop_undo_state`
- CMO3-7 [MED] `dismiss_top_modal` exception fallback double-pops
- CMO3-8 [MED] `InterruptOverlay.dismiss_overlay` calls `pop_modal` unconditionally
- CMO3-9 [MED] `CompletionOverlay._AutoDismissBubble` swallows `ev.stop()` exception
- CMO3-10 [MED] `_show_path_completions` doesn't cancel stale OVERLAY promotion
- CMO3-11 [MED] `_save_to_history` writes file before reset `_history_idx`
- CMO3-12 [MED] `action_jump_turn_prev_from_composer` doesn't gate on modal-active
- CMO3-13 [MED] `CompletionOverlay` not on modal stack — auto-close timer still fires
- CMO3-14 [MED] `_inject_reasoning_command` wipes draft stash on submit
- CMO3-15 [LOW] `_apply_assist` fallback writes `widget.suggestion` directly
- CMO3-16 [LOW] `SkillPickerOverlay.dismiss()` duplicates `dismiss_overlay()`
- CMO3-17 [LOW] `_HistoryMixin._show_subcommand_completions` bypasses ILASSIST-1
- CMO3-18 [LOW] `ConfigOverlay.show_overlay` swallows `_focus_active_tab` failures
- CMO3-19 [LOW] `ContextMenu._show_token` not bumped on dismiss
- CMO3-20 [LOW] `InterruptOverlay.on_key` single-char accelerator collision

### App / services / threading (`app_services.md`)
- SVC3-1 [HIGH] `_log` undefined — 4 NameError sites in app.py
- SVC3-2 [HIGH] 30+ direct `app.call_from_thread` sites bypass `safe_call_from_thread`
- SVC3-3 [HIGH] `app._app_timers` registry is write-only — no producers
- SVC3-4 [HIGH] `SessionIndex._pending_write_timer` not cancelled — racy debounce
- SVC3-5 [MED] `cancel_group` waits on no cancellation
- SVC3-6 [MED] `BashService._watchdog_running` untracked one-shot timer
- SVC3-7 [MED] `analyze_complexity` memo never invalidated on file delete
- SVC3-8 [MED] `os.write(sys.stdout.fileno(), ...)` in OSC modules races Textual writer
- SVC3-9 [MED] `OSC8` has no tmux passthrough
- SVC3-10 [MED] `_NotifyListener._sock` write/read race
- SVC3-11 [MED] `_init_workspace_tracker` outer except leaves `None` permanently
- SVC3-12 [MED] `IOService.flush_output` retry uses `asyncio.sleep(0)`
- SVC3-13 [LOW] `EnvironmentLatencyProbe.tick` log levels invert
- SVC3-14 [LOW] `_analyze_complexity_memo` FIFO not LRU
- SVC3-15 [LOW] `desktop_notify._last_fired` trim every notify
- SVC3-16 [LOW] `headless_session.OutputJSONLWriter` blocking I/O on agent loop
- SVC3-17 [LOW] `_active_media_count` mutated without lock
- SVC3-18 [LOW] `init_sessions` no validate_socket_path error

### Hygiene / widgets / invariants (`hygiene_widgets.md`)
- HYG3-1 [HIGH] ILANSI-1 invariant gate points at stale `_ansi.py` (ARC2-16 regression)
- HYG3-2 [HIGH] ARC2-3 cross-pkg private-import gate has logic hole
- HYG3-3 [HIGH] ILCFT-1 hard-codes 4 owner paths; widget files uncovered
- HYG3-4 [HIGH] `widgets/__init__.py` still a god-package; ARC2-8 test never created
- HYG3-5 [HIGH] `widgets/__init__.py` has no `__all__`; ARC2-17 is a no-op
- HYG3-6 [HIGH] `TTEWidget._run_animation` bare `call_from_thread`
- HYG3-7 [MED] `ThinkingWidget._do_hide` / `_clear_reserve_fallback` bypass ManagedTimerMixin
- HYG3-8 [MED] `SubAgentPanel.set_result_summary` class-attr alias defeats override
- HYG3-9 [MED] `SubAgentHeader` bare `except` lacks `il-ex-1-exempt` tags (ILEX-3 drift)
- HYG3-10 [MED] `widgets/code_blocks.py` mermaid fallback calls callback on unmounted widget
- HYG3-11 [MED] `TooltipMixin` class-attribute mutable defaults shared across instances
- HYG3-12 [MED] `_browse_types.py` keeps underscore prefix (ARC2-16 survivor)
- HYG3-13 [MED] `inline_media._load_strips` worker not `safe_call_from_thread`
- HYG3-14 [LOW] `assert_mixin_order` silently skips when only one expected mixin in MRO
- HYG3-15 [LOW] `EmojiRegistry.load()` cache-key write/read asymmetry
- HYG3-16 [LOW] `widgets/__init__.py` overlay aliases re-export reverse
- HYG3-17 [LOW] `widgets/_grapheme.py` ZWJ loop double-increments
- HYG3-18 [LOW] `_BROWSE_TYPE_GLYPH["code_block"]` is 2 cells, not 1
- HYG3-19 [LOW] WID2-12 verify-and-document never documented
- HYG3-20 [LOW] `test_arc2_hygiene.test_v2_layout_no_bare_except` false positives

---

## Recommended remediation strategy

Group the 108 findings into 6 fix specs, one per slice. Each slice is largely independent; the cross-slice themes are handled by *all* specs sharing the same architectural primitive (e.g. ILCFT-1 widening lives in the hygiene spec, but every other spec must use the widened gate's allowlist correctly).

Suggested specs (DRAFT, sibling files):

| Spec | Title | Findings | Estimated tests |
|---|---|---|---|
| 20 | Streaming gaps III | STR3-1..17 | ~22 |
| 21 | Tool blocks III — KIND override correctness + dead-affordance sweep | TB3-1..20 | ~28 |
| 22 | Skin / animation correctness III | SKN3-1..13 | ~18 |
| 23 | Composer / overlays III — paste + modal stack races | CMO3-1..20 | ~26 |
| 24 | App / services / threading III — timer registry + thread discipline | SVC3-1..18 | ~24 |
| 25 | Architecture hygiene III — invariant gate widening + widget split | HYG3-1..20 | ~26 |

**Ordering:** Spec 25 (invariant gate widening) lands FIRST — it surfaces survivors in the other slices that the current gates miss. Specs 20-24 land in any order after that.

**HIGH-first rule:** within each spec, all HIGH findings are addressed before MED before LOW; spec is not marked APPROVED until 0 HIGH and 0 MED remain after fresh-reviewer pass.

---

## Coverage gaps acknowledged

The following surfaces received only spot-checks; a future audit pass should drill into them:
- ANSI/OSC8/OSC52 terminal compat matrix across kitty / iTerm / tmux / wezterm
- Agent-side IPC contract (`session_widgets.py` ↔ orchestrator)
- TUI startup performance on cold-cache (banner + TTE + skin + session list)
- Test suite isolation (xdist, fixture leaks, time-based test flake)
- i18n / RTL / very-wide-glyph edge cases beyond the audited unicode points

---

*End of audit. Per-slice detail in `/home/xush/.hermes/audit-v3-2026-05-14/`.*
