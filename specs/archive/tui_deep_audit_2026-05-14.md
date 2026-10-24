# Hermes TUI — Deep Audit (2026-05-14)

**Branch:** `feat/textual-migration`
**Working dir:** `/home/xush/.hermes/hermes-agent`
**Method:** Five parallel Opus subagents, each scoped to a TUI surface; reports aggregated and de-duplicated below.
**Companion report (same day, design/UX-only):** `tui_design_audit_2026-05-14.md` (already on disk). This audit covers **correctness, lifecycle, thread discipline, state machines, performance, and a11y** — categories the design audit did not deep-read.

## Convergence verdict (against `.claude/CLAUDE.md` four-criterion gate)

1. **Invariant gates green.** ⚠ PARTIAL. ILEX/ILMIXIN/ILTIMER/ILGUARD pass; **build_skin_vars `_check_drift()` reports 113 entries today** (SKN-H1..H4 collapse most of this).
2. **Concept doc unchanged.** ⚠ DRIFT. `composer-concept.md` v1.2 §10 claims `Alt+$` removed; code still dispatches it (CMP-H1). `concept.md` v3.6 — no new drift detected.
3. **Targeted tests green per PR.** Out of scope for this audit (full suite blocked by token policy).
4. **Audit produces ≤3 MED, 0 HIGH.** ❌ **FAILING.** This pass produces **18 HIGH + 46 MED + 42 LOW** across five surfaces.

**Net:** TUI is **not converged**. Top blockers: SKN-H1 (silent dict-key clobber), STR-H1 (microcopy FILE branch crashes mid-stream — confirmed by two independent audits), LIF-H1 (LifecycleService teardown is dead code), CMP-H1 (doc-vs-code drift in the *closed* direction), CMP-H2 (anim panels evade modal arbiter), SKN-H5 (every shipped skin fails WCAG AA on muted text).

---

## Cross-cutting smells (root-cause patterns)

Five patterns where >1 finding traces to the same defect class. Fix these and ~35% of the punch list collapses.

1. **Multiple parallel timer / thread-marshalling / teardown systems.**
   - Three timer-tracking mechanisms coexist (`ManagedTimerMixin`, `_app_timers + TimerHandle`, ad-hoc widget attributes).
   - Two `call_from_thread` marshalling patterns (`safe_call_from_thread` from THR2 vs `io_boundary._safe_callback` which still re-raises, vs `_footer._do_swap_from_thread` hand-rolled).
   - Service teardown is opt-in via a hardcoded tuple in `on_unmount`; `_svc_lifecycle` is missing.
   - Affects: LIF-H1, LIF-H2, LIF-H3, LIF-M1, LIF-M3, LIF-M6, LIF-L4, LIF-L5.

2. **Mutation as a side-channel on frozen / shared dataclasses.**
   - `pick_renderer` stamps `_low_confidence_disclosed` on caller-owned `cls_result` (STR-H2).
   - `ToolPayload._set_kind` walks a fixed-depth `parent.parent` and references panel state by attribute (STR-M1).
   - Root cause: `ClassificationResult` is being used as both an input and a return-channel for renderer hints. A dedicated `RendererHint` dataclass alongside `cls_result` would close STR-H2 and adjacent variants.

3. **Side-effects in dispatch arms before early-return guards.**
   - `_dispatch_normal_state` arms `_pending_code_intro = True` before fence/math/indented-code branches consume the line and return (STR-H4).
   - `feed()` and `process_line()` early-return on `_detached` without clearing `self._partial` (STR-H3).
   - Pattern previously fixed once for `_prev_raw` in `_handle_unknown_state`; it recurs.

4. **Skin token registry has three sources of truth that drift.**
   - `COMPONENT_VAR_DEFAULTS` (Python), `hermes.tcss` literals, and skin DESIGN.md `component-vars`.
   - 14 orphan TCSS vars without Python defaults (SKN-H2), 8 unknown vars in every shipped skin (SKN-H3), 3 Python↔TCSS hex literal mismatches (SKN-H4), duplicate keys in `COMPONENT_VAR_DEFAULTS` (SKN-H1).
   - Existing `_check_drift()` is the right gate, but doesn't union `_NON_HEX_COMPONENT_VARS` and doesn't fail CI today.

5. **Modal arbiter is opt-in via `ModalOverlayMixin` inheritance.**
   - `AnimConfigPanel`, `AnimGalleryOverlay`, `StartupBannerWidget.action_open_skill_picker` all bypass (CMP-H2, CMP-H4).
   - `ModalOverlayMixin.BINDINGS` is invisible because the mixin is not a DOMNode — every overlay redeclares Esc; the mixin docstring is misleading.
   - `ToolsScreen` mixes `Screen` lifecycle with `ModalOverlayMixin` push/pop, creating two coordination surfaces.

6. **Animation budget / motion-gating coverage gap.**
   - `AssistantNameplate.on_mount` decrypt timer is **not** motion-gated (ANM-M2).
   - `tte_runner.run_effect` honours `_frame_rate=0` (full-CPU splash) (ANM-M4).
   - Reduced-motion has two sources of truth: `app.has_class("reduced-motion")` and `MotionService._reduced_motion` (SKN-M8).

---

## HIGH (18)

### Streaming / Parser / Tool-Block (STR)

| ID | File | Problem |
|---|---|---|
| **STR-H1** | `streaming_microcopy.py:220-232` | FILE-branch `return _microcopy_text(segs_w,...)` is mis-indented outside the `primary_result in ("lines","bytes")` block → `UnboundLocalError` on every microcopy tick for write_file/patch tools; lines 230-232 are unreachable dead code. **Confirmed by two independent audit agents.** |
| **STR-H2** | `body_renderers/__init__.py:294-297` | `pick_renderer` Rule 3 stamps `_low_confidence_disclosed=True` directly on caller-owned `cls_result` (typically `view.kind`, a shared singleton) without `dataclasses.replace`. The override branch at line 249 correctly copies first; Rule 3 does not. Disclosure banner persists across density cycles and turns. |
| **STR-H3** | `response_flow.py:1219-1230, 1631` | `feed()` and `process_line()` early-return on `_detached` without clearing `self._partial`. Stale fence fragments leak across re-attach / test re-use. STR2-16 already cleared on the exception path; detach path was missed. |
| **STR-H4** | `response_flow.py:1390-1391` | `_dispatch_normal_state` sets `_pending_code_intro = True` before math/fence/indented-code short-circuits consume the line. The flag survives, falsely promoting the next prose line into a synthesised single-line code block via `_emit_complete_code_block`. Repro: `"output:\n```\nhello\n```"`. |

### Threading / Lifecycle / Services (LIF)

| ID | File | Problem |
|---|---|---|
| **LIF-H1** | `app.py:1138, 1143-1147` | Service teardown loop iterates 12 services but **omits `_svc_lifecycle`**. Direct `self.hooks.shutdown()` call at 1138 bypasses `LifecycleService.teardown` — any future cleanup added there becomes silently dead code. Violates SPEC-LIFE-V2's "single teardown entry point" contract. |
| **LIF-H2** | `io_boundary.py:230-244` | `_safe_callback` re-raises `RuntimeError` — the same class `safe_call_from_thread` was written to silence (THR2-12). Every clean shutdown of an in-flight io worker emits a phantom `_log.exception` trace. Worker outer try/except catches it, so behaviour-correct, log-noisy, contract-violating. |
| **LIF-H3** | `tool_panel/_footer.py:432-451` | `_do_swap_from_thread` comment claims it uses `safe_call_from_thread` (THR2-5); it does not — it hand-rolls a `RuntimeError + Exception` pair around `app.call_from_thread`. Doc/code drift since THR2 landed. |
| **LIF-H4** | `app.py:1311` + `_timer_handle.py:50,82` + `app.py:1165-1170` | `_app_timers` is mutated from `_track_timer`, `TimerHandle.{one_shot,interval,stop}` with no `threading.main_thread()` assert — asymmetric with `_inc_active_media` at app.py:1291 which does assert. Latent today (no off-loop caller), but `_track_timer` is publicly named and unguarded. |

### Composer / Input / Overlays (CMP)

| ID | File | Problem |
|---|---|---|
| **CMP-H1** | `services/keys.py:105-121, 654` + `docs/composer-concept.md:314` | `composer-concept.md` v1.2 §10 declares `Alt+$` REMOVED 2026-05-02. Code still dispatches `Alt+$ → _open_skill_picker(trigger_source="chord")`, and the "unknown skill" hint at L654 still says `(Alt+$ for picker)`. `SkillPickerOverlay`'s `trigger_source` parameter comment claims "always 'prefix'" — also false. Decision needed: revert doc or remove chord. |
| **CMP-H2** | `widgets/anim_config_panel.py:150, 655` | `AnimConfigPanel` and `AnimGalleryOverlay` are `can_focus=True` with full keyboard nav and a focus-trap `on_blur`, but do NOT inherit `ModalOverlayMixin` and do NOT call `push_modal`. `has_focus_capturing_modal()` returns False while shown → Alt+Up turn-jump and other composer guards misfire through them. |
| **CMP-H3** | `input/widget.py:382` | `_resolve_assist_to_none` is a second write site for `self.assist`. ILASSIST-1's `AssistWriteVisitor` only forbids writes outside `_resolve_assist`, allowing any other helper name to slip through. Documented invariant (CC-12: "single write site") is no longer enforced. |
| **CMP-H4** | `widgets/startup_banner.py:59-61` | `action_open_skill_picker` calls `self.app.push_screen(SkillPickerOverlay())` directly instead of `app._open_skill_picker(trigger_source="banner")`. Bypasses MOD-R2 idempotent reuse, modal arbiter integration, and the focus-restore contract. |

### Animation / Rendering (ANM)

| ID | File | Problem |
|---|---|---|
| **ANM-H1** (= STR-H1) | `streaming_microcopy.py:220-232` | Same FILE-branch `UnboundLocalError` confirmed by the animation agent. Filed under STR-H1; counted once. |
| **ANM-H2** | `anim_engines/registry.py:95` + `anim_orchestrator.py:229-250, 319-332` | `PHASE_CATEGORIES["complete"] = []` is documented "don't switch engine during fade-out". Both `pick_carousel_candidate` and `advance_carousel` use `allowed = _PHASE_CATEGORIES.get(phase, [])` then fall back to `self._carousel_engines` (the full pool) when `allowed` is empty — defeating the intent. Must distinguish "explicit empty" from "unknown phase". |

### Skin / Theme / CSS / a11y (SKN)

| ID | File | Problem |
|---|---|---|
| **SKN-H1** | `theme_manager.py:290+353, 283+350` | `COMPONENT_VAR_DEFAULTS` has duplicate dict keys: `running-indicator-dim-color` declared at L290 (`#6e6e6e`) and L353 (`#555555`); Python keeps L353. The intended StatusBar pulse-trough colour never reaches Textual. Same pattern on `spinner-shimmer-dim` L283 vs L350. |
| **SKN-H2** | `hermes.tcss` | 14 `$var` declarations in TCSS have NO entry in `COMPONENT_VAR_DEFAULTS`: `fps-hud-fg(-dim)`, `reasoning-accent`, `tooltip-{bg,fg,border}`, `yolo-fg`, 7× `tool-tier-*-accent` deprecation aliases. Skins that try to override these via `component-vars:` are silently ignored at runtime — TCSS literal is the only source of truth. |
| **SKN-H3** | `hermes_cli/skins/*/DESIGN.md` (11 skins) | Every shipped skin ships **8 unknown component-vars** (`attachment-chip-*` ×5, `plan-now-fg`, `plan-pending-fg`, `reasoning-accent`). Some work only because of widget-scoped `DEFAULT_CSS` (`status_bar.py:1216`, `plan_panel.py` per TOK-10); the runtime CSS merge never sees them. Skin overrides have no effect today. Users won't notice their config is dead. |
| **SKN-H4** | `theme_manager.py` ↔ `hermes.tcss` | 3 Python↔TCSS hex literal mismatches: `status-running-color` (Python `#FFBF00` vs TCSS `$accent`), `running-indicator-dim-color` (Python `#555555` vs TCSS `$shimmer-dim`), `spinner-shimmer-dim` (same). First-paint TCSS value diverges from the runtime component-var injection. |
| **SKN-H5** | All 11 shipped skins | Muted-text contrast ratios: ares 2.24, catppuccin 2.46, charizard 2.24, hermes 2.24, **matrix 1.88** (below AA-Large 3:1), mono 2.24, poseidon 2.24, sisyphus 2.86, slate 2.24, solarized-dark 2.79, tokyo-night 2.76. **None reach WCAG AA 4.5:1.** `muted` drives `text-muted`, citation chips, footnotes, secondary args. Solarized-dark fg/bg at 4.75 only just clears AA. |

---

## MED (46)

Compact list; see per-surface reports under `/tmp/audit_{streaming,lifecycle,composer,animation,skin}.md` for full details.

**Streaming (10):** STR-M1 fixed-depth `parent.parent` walk in `_do_cycle_kind`/`_do_kind_revert`. STR-M2 `_dup_body_ring` asymmetric between primary and inline commit paths → cross-section dedup false negatives. STR-M3 `_apply_write_to_log` O(N·K) full-rewrite on every late update. STR-M4 microcopy separator collision between data and elapsed-suffix. STR-M5 `PartialJSONCodeExtractor` keep-trim too aggressive for short field names. STR-M6 `_handle_unknown_state` doesn't `try/finally` around `flush()` → `_active_block` leak. STR-M7 (false positive — dropped). STR-M8 per-pair word-diff loses cross-line alignment. STR-M9 anchored-pending count race under rapid scroll-back. STR-M10 `_strip_stray_role_glyph_prefix` codepoint-vs-plain divergence on ANSI input.

**Lifecycle (6):** LIF-M1 `_track_timer` doesn't use `TimerHandle.one_shot` self-deregister (slow growth of `_app_timers`). LIF-M2 `MotionService.register/unregister` lack main-thread asserts. LIF-M3 `BashService` not in service teardown loop, only via direct `kill()`. LIF-M4 reactive watchers in app.py don't guard `_unmounting`. LIF-M5 `TextualClipboardService` defined but never instantiated. LIF-M6 `_app_timers` cleanup uses `pop()` not `clear()` — `TimerHandle.stop()` then double-removes.

**Composer (12):** CMP-M1 doc cites `InputLegendBar.LEGENDS`, actual attr is `LEGEND_ENTRIES`. CMP-M2 `show_legend` strips bash/rev-search/completion/ghost/locked classes but NOT picker. CMP-M3 `move_cursor((0, len(text)))` wrong row for multi-line history entries. CMP-M4 `TooltipMixin.on_unmount` AttributeError before any mouse activity. CMP-M5 `ToolsScreen` mixes Screen + ModalOverlayMixin. CMP-M6 `AttachmentChip` Esc binding swallows global Esc. CMP-M7 SkillPickerOverlay has no narrow-width breakpoint. CMP-M8 `_history_idx` reset not rolled back on disk-write failure. CMP-M9 `_dym_timer` leaks across unmount. CMP-M10 composer-concept doc doesn't describe deferred OVERLAY promotion (CMO3-10). CMP-M11 no AST sweep for renamed action names. CMP-M12 `ContextMenu.on_key` Esc handler bypasses mixin action.

**Animation (10):** ANM-M1 `AnimationClock.tick` 5-failure eviction doesn't notify the `_ClockSubscription` holder. ANM-M2 `AssistantNameplate.on_mount` decrypt timer not motion-gated. ANM-M3 LUT consumers skip the `_get_sine_table` clamp. ANM-M4 `tte_runner.run_effect` honours `_frame_rate=0` → CPU saturation. ANM-M5 `CharacterPacer._tick` over-emits by one each tick at the boundary. ANM-M6 `iter_frames` swallows non-ImportError (`AttributeError`) symmetrically to `run_effect` only on some paths. ANM-M7 `SDFMorphEngine._render_frame` allocates fresh BrailleCanvas per frame with Python-loop pixel set. ANM-M8 `_layer_frames` re-splits string per blend (CompositeEngine 3+ layers). ANM-M9 oklab lerp signed `**(1/3)` on possibly-negative values (~1e-17 FP slop). ANM-M10 `_color_utils.py` retire date 2026-06-01, 17 days out, still has importer in `drawbraille_renderer.py:15`.

**Skin (10):** SKN-M1 `tool-tier-{browse,read,search,shell,thinking,tooling,write}` deprecated aliases — ares still ships them. SKN-M2 TOK-11 canonical `shimmer-dim` NOT in any bundled skin. SKN-M3 `tool-unknown-accent` missing from every skin. SKN-M4 `_resolve_color` reads fresh `css_vars` but `_rich_to_hex` is lru_cached → stale hex across hot-reload for non-animation callers. SKN-M5 `_load_path` reads file twice (race with editor save). SKN-M6 `_apply_overrides` mutates `_component_vars` after `_swap_source` reset — watcher race window. SKN-M7 `_validate_hex` accepts `#RRGGBBAA` but drawbraille silently truncates alpha. SKN-M8 reduced-motion has two sources of truth (`app.has_class` vs `MotionService._reduced_motion`). SKN-M9 `tool-glyph-*` exclusion filter duplicated in `theme_manager.py:814` and `app.py:2481`. SKN-M10 `_GLYPH_HEX_RE` accepts 3-char hex, propagating "#abc" to Pygments as a theme name.

---

## LOW (42)

Documented in the per-surface reports under `/tmp/audit_*.md`. Highlights only:

- Hardcoded DOM ids (`"#output-panel"` in `StreamingToolBlock._flush_pending` → headless mounts lose the scrolled-up chip).
- Two safety-net try/except blocks in on_unmount swallow without `_log.debug`.
- `path_search._walk` exception path posts no final `Batch` (consumers wait forever).
- `kitty_graphics` image teardown only for InlineMedia, not for MediaPlayer.
- `lerp_color` (linear RGB) used in `_thinking_shimmer` instead of `lerp_color_oklab`.
- Skin docstring (`theme_manager.py:25-38`) shows obsolete `vars:` + flat YAML; canonical path is now DESIGN.md.
- `SPINNER_FRAMES` not enum-keyed → typoed `spinner_style` falls back to "dots" silently.

---

## Already-covered (verify not regressed during impl of existing DRAFT specs)

Existing `latestspec/` DRAFTs cover adjacent but **not these specific** gaps. Per the per-surface reports:

- `spec_str_stream_ux.md` (STR-1..18): thinking gates, scrolled badge, indented-code intro label, shimmer aliasing. STR-H4 (intro arming before short-circuit) is a NEW gap on the same surface.
- `spec_tbv_tool_block_visual.md` (TBV-1..16): no overlap with HIGH/MED here.
- `spec_mot_motion_arbiter.md` (MOT-1 IMPLEMENTED): ANM-M2 (nameplate decrypt) is a NEW consumer missed by `spec_mot_consumers.md` IMPLEMENTED.
- `spec_dsr_design_system_registry.md` + `spec_tok_token_taxonomy.md` + `spec_skn_skin_completeness.md` + `spec_css_skin_var_diagnostics.md`: cover adjacent registry/lint work; SKN-H1/H4/H5 and the SKN-H3 "widget-scoped fallback masks dead override" pattern are concrete regressions worth feeding into the active spec(s); SKN-H2 is the largest single-source-of-truth violation by count.
- `spec_svc_service_lifecycle_hardening.md` + `spec_wrk_worker_exception_discipline.md`: LIF-H1..H4 are NEW gaps beyond scope.
- `spec_cmp_composer_polish.md` (CMP-1..17): no overlap with CMP-H1..H4 here.

---

## Recommended spec set

See `tui_deep_audit_2026-05-14_spec_index.md` (this directory) for the full set of 6 DRAFT specs (`spec_str2_dispatch_correctness`, `spec_lif3_thread_marshalling`, `spec_cmp_doc_code_drift`, `spec_mod_anim_panels`, `spec_anm_carousel_motion`, `spec_skn_registry_v2`) and execution order. Total estimated tests: **~98 new**.

After landing all 6 specs and verifying the existing 8 DRAFT specs in this directory's index, re-audit should produce ≤3 MED, 0 HIGH against the correctness/lifecycle surface.

**Stop criterion:** fresh-agent re-audit reports ≤3 MED + 0 HIGH per surface. Until then, loop on the remaining findings.
