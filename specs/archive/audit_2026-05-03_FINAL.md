# Hermes TUI Deep Audit — 2026-05-03

**Scope:** full Textual TUI (`hermes_cli/tui/**`), audited against every applicable concept doc.
**Method:** 6 parallel surface audits, each anchored to its specific concept/spec doc. Findings written per-surface; this document is the synthesis.
**Repo state:** branch `feat/textual-migration`, clean.
**Concept doc freeze:** `docs/concept.md` is FROZEN at v3.6 through 2026-05-11 — no findings here propose new clauses.

---

## Concept docs cited (per project rule: cite the file, not a frame letter)

| Surface | Concept / spec doc(s) |
|---|---|
| Tool block subsystem | `docs/concept.md` (FROZEN v3.6) |
| Composer / input | `docs/composer-concept.md` |
| Output pane / streaming | `docs/project_output_pane_spec.md`, `reference_output_panel_mount_order.md`, `project_spec_e_buffer_caps_perf.md` |
| Overlays / modal / focus-nav | `2026-04-28-focus-nav-concept.md`, `spec_mod_modal_arbiter.md`, `feedback_textual_mixin_bindings_invisible.md` |
| Animation / skin / TTE / thinking | `docs/spec_thinking_chroma_gradient.md`, `docs/project_skin_palette_spec.md`, `SPEC-TTE-per-skin-startup.md`, `spec_anm_animation_safety.md`, `spec_wrk_worker_exception_discipline.md` |
| Services / lifecycle | `spec_svc_service_lifecycle_hardening.md`, `spec_wrk_worker_exception_discipline.md`, `.claude/CLAUDE.md` exception rules |

---

## Headline counts

| Surface | HIGH | MED | LOW | File |
|---|---:|---:|---:|---|
| Tool blocks | 4 | 7 | 6 | `audit_2026-05-03_tool_blocks.md` |
| Composer | 4 | 5 | 4 | `audit_2026-05-03_composer.md` |
| Output / streaming | 4 | 7 | 6 | `audit_2026-05-03_output_streaming.md` |
| Overlays / focus | 4 | 7 | 4 | `audit_2026-05-03_overlays_focus.md` |
| Anim / skin / TTE | 4 | 7 | 5 | `audit_2026-05-03_anim_skin_tte.md` |
| Services / lifecycle | 7 | 14 | 6 | `audit_2026-05-03_services_lifecycle.md` |
| **Total** | **27** | **47** | **31** | **105** |

---

## Convergence definition-of-done — verdict

Per `.claude/CLAUDE.md`, the tool block subsystem is "done" when **all four** criteria hold for 14 consecutive days. Verdict today:

| # | Criterion | State |
|---|---|---|
| 1 | Invariant gates green (IL-1..IL-8) | **PASS** (per tool-block audit; not re-run today) |
| 2 | `docs/concept.md` unchanged except typos / changelog | **PASS** |
| 3 | Targeted tests green on owner paths | **NOT MEASURED** (audit-only, no test run) |
| 4 | Audit ≤3 MED, 0 HIGH against frozen concept | **FAIL** (4 HIGH / 7 MED on tool-block surface alone) |

**Convergence: FAIL.** Criterion 4 fails on the tool-block surface today. The day-counter resets when HIGHs are closed and a clean audit re-runs.

The convergence plan (`/home/xush/.hermes/tool_block_convergence_plan.md`) should remain open. The HIGHs blocking it are TB-H1..TB-H4 below.

---

## HIGH findings — all 27, grouped by surface

### Tool blocks (4 HIGH) — `audit_2026-05-03_tool_blocks.md`

- **TB-H1** `tool_group.py:243-276` — `ToolGroupState` introduces a `PARTIAL` value not in concept and uses `ERROR` instead of `ERR`. `_recompute_group_state` returns `PARTIAL` when both DONE and ERR children exist, **directly violating the concept's ERR-sticky aggregation rule** (concept lines 829-831 — the 99/100-success-with-one-error scenario the rule was written to prevent). Concept-frozen surface; this is a vocabulary-and-behavior drift.
- **TB-H2** `services/tools.py:280, 1042` — view-state lookup contract calls for `live_by_id` + `history_by_id` (append-only). Only `_tool_views_by_id` exists and is `pop()`'d on terminal entry, so preempted/retried views are unreachable for a11y replay or scrollback `c` copy.
- **TB-H3** `tool_panel/layout_resolver.py:160-340` — `LayoutInputs` carries no `pressure` field; `_compute_tier` does not implement the 0.6/0.85/1.0 viewport-pressure bands or the bounded two-pass fixed-point procedure. **The "siblings demote under pressure" contract is silently absent.**
- **TB-H4** missing `THRESHOLDS` dict at the path concept names — natural landing site for the constants TB-H3, MED-1, MED-2 all depend on.

### Composer (4 HIGH) — `audit_2026-05-03_composer.md`

- **CD-H1** `SLASH_SUBCOMMAND` dispatch never wired into `_AutocompleteMixin._update_autocomplete`; `_show_subcommand_completions` is dead code outside tests. composer-concept §KIND advertises a subcommand picker the live dispatcher cannot reach.
- **CD-H2** `HermesApp._hide_completion_overlay_if_present` (called from `services/watchers.py:384,416`) **bypasses the SPEC-ASS single-write-site contract (CC-12)**: directly toggles `--visible` CSS, leaving `inp.assist == OVERLAY` desynced from DOM.
- **CD-H3** `_set_input_locked()` flips `self.disabled` but never recomputes `_mode`, so chevron/legend stay stuck on the prior mode when the agent locks the composer (drift §2 was marked CLOSED but the recompute was never added).
- **CD-H4** `_resolve_assist(PICKER)` writes `assist=PICKER` even when `_open_skill_picker` is silently blocked by an active modal — UI lies about picker being open.

### Output / streaming (4 HIGH) — `audit_2026-05-03_output_streaming.md`

- **OS-H1** `HermesApp._mount_inline_media` (`app.py:1417-1426`) queries a `ToolPendingLine` that no longer exists in `OutputPanel.compose()`. Every call falls into the `NoMatches` branch and appends `InlineMediaWidget` after `LiveLineWidget`/`ThinkingWidget`, **breaking the suffix invariant**. Outer `except Exception: pass` masks all other errors.
- **OS-H2** Spec drift: both `docs/project_output_pane_spec.md` and `reference_output_panel_mount_order.md` describe a `ToolPendingLine` member of the suffix trio that was deleted upstream, and list the wrong order. **This stale spec is seeding cargo-cult code like OS-H1.**
- **OS-H3** `OutputPanel.on_mount` wraps the width-publish in `except Exception: pass`. If anything inside raises, `OUTPUT_PANEL_WIDTH_READY` never fires; the startup-banner daemon thread hangs the full 2 s `STARTUP_BANNER_READY.wait` timeout — **re-opening the R4-T-H1 banner race**.
- **OS-H4** `_user_scrolled_up = False` legacy setter clobbers `JUMPED` state directly to `PINNED`, dismissing browse-jump badges silently. (Same defect surface as overlays M-2.)

### Overlays / focus (4 HIGH) — `audit_2026-05-03_overlays_focus.md`

- **OV-H1** `AnimConfigPanel` (`widgets/anim_config_panel.py:153`) — full keyboard-trapping modal (`escape priority=True`, `can_focus=True`, `layer: overlay`) that does **not** inherit `ModalOverlayMixin`, never calls `push_modal`/`pop_modal`, never sets `--modal`. IL-M1 misses it because IL-M1 keys on `--modal` writes.
- **OV-H2** `AnimGalleryOverlay` (same file, line 731) — identical bypass.
- **OV-H3** `KeymapOverlay` (`widgets/overlays.py:258`) — F1 keymap reference; same bypass shape. Notable because `HistorySearchOverlay` in the same file *was* migrated.
- **OV-H4** `ToolPanelHelpOverlay` (`overlays/_legacy.py:310`) bypasses arbiter and forces focus to `HermesInput` instead of restoring the prior tool block (R-1/R-2 violation).

> Mechanical IL-M1 widening: detect the triple `escape priority=True + can_focus + layer:overlay` to catch OV-H1..H3 in a single lint pass.

### Anim / skin / TTE (4 HIGH) — `audit_2026-05-03_anim_skin_tte.md`

- **ANSK-H1** `docs/spec_thinking_chroma_gradient.md` (TW-CHROMA-1..6) is **entirely unimplemented**: no `thinking-chroma-a/b/hue-shift-speed` vars in `theme_manager.COMPONENT_VAR_DEFAULTS`, `_AnimSurface.tick_anim` lacks `chroma_a/chroma_b` kwargs, `render_line` does no per-row gradient or hue rotation, `_lerp_hex` not exported to `_color_utils.py`, no skin DESIGN.md declares the new vars. Spec is DRAFT — implement or mark DEFERRED.
- **ANSK-H2** `TTEWidget._run_animation` (`widgets/tte_widget.py:64-94`) reads `self._done_event` in `finally` instead of capturing locally; combined with `play()`'s `self.stop()` mutation and Textual's async exclusive-cancel, two workers can briefly coexist and a caller awaiting `done_event` may be stranded.
- **ANSK-H3** `ThinkingWidget._load_config` (`widgets/thinking.py:479-480`) `except Exception: pass` with only "use defaults" comment — IL-W1-style violation; config drift becomes undiagnosable. Other `pass` swallows in the same file have stale/incorrect comments.
- **ANSK-H4** `tte_runner._apply_effect_params` annotated `-> None` but caller relies on bool return; also `print()` from worker corrupts TUI.

### Services / lifecycle (7 HIGH) — `audit_2026-05-03_services_lifecycle.md`

All 7 are `except Exception: pass` regressions clustered in `app.py`:

- **SVCAUD-H1** `app.py:1425` — tool-pending mount path
- **SVCAUD-H2** `app.py:1502` — image-replay mount loop
- **SVCAUD-H3** `app.py:1515` — `watch_yolo_mode` chevron CSS swap
- **SVCAUD-H4..H7** — additional `except Exception: pass` sites in reactive watchers (`watch_yolo_mode`, `watch_focused`, `watch_agent_running`) and mount-fallback paths.

Owner files outside `app.py` are well-hardened: `services/io.py`, `bash_service.py`, `sessions.py`, `lifecycle_hooks.py`, `theme.py`, `headless_session.py`, `osc52.py`, `clipboard_cache.py`, `workspace_tracker.py` all log via `_log`/`logger`. SVC-1..14 / WRK-1..9 verified in place. **No SVC-spec site regressed; the regression surface is `app.py` itself.**

---

## Cross-cutting themes

These themes recur across surfaces — fixing them once closes multiple findings.

### 1. `app.py` is a regression sink for exception discipline (7 HIGH)

Every services-audit HIGH lives in `app.py`. The hardening discipline applied to `services/*` did not propagate to the watchers and mount-fallback paths in the app shell. Action: sweep `app.py` watchers and `_mount_*` helpers; replace each `except Exception: pass` with `_log.exception(...)` or an explicit narrow type + comment per CLAUDE.md rules.

### 2. The `--modal` mechanism is the right idea, but IL-M1 lint is too narrow (3 HIGH)

OV-H1..H3 all show the same shape: a full-modal widget with `escape priority=True` + `can_focus` + `layer: overlay` that bypasses `ModalOverlayMixin`. IL-M1 only checks for `--modal` writes, so silent bypasses are invisible. **Recommendation:** widen IL-M1 to detect the triple-shape lexically. Single lint change closes 3 HIGH and prevents recurrence.

### 3. Concept-doc / reference-doc drift is seeding cargo-cult code (2 HIGH)

OS-H1 exists because OS-H2 (the spec) tells you to query `ToolPendingLine`. ANSK-H1 exists because the chroma-gradient spec was written but the implementation never landed. **Specs and code are diverging.** Action: enforce that DRAFT specs either ship within N days or get demoted to DEFERRED, and that reference docs get a "verified against code" date stamp on each touch. (This is a **process** finding, not a CLAUDE.md change request.)

### 4. ScrollState tri-state collapse appears in two places (1 HIGH + 1 MED)

OS-H4 and overlays M-2 are the same bug (`_user_scrolled_up = False` setter coerces JUMPED → PINNED). Fix once in `OutputPanel`.

### 5. Single-write-site contract bypassed twice (1 HIGH + concept frozen)

CD-H2 (composer ASSIST single-write-site bypass) shows the same pattern as TB-H1 (tool-group state set outside the documented choke-point). Both are "we wrote a contract, then bypassed it from a different surface" — `services/watchers.py` for ASSIST, `tool_group.py` for tool-group state. Action: add a runtime assertion in dev mode (env-gated) at the bypassed write paths to scream during tests.

---

## Recommended fix order

Closing the convergence DoD is the highest-leverage bundle.

**P0 — Convergence-blocking (must close to re-start the 14-day clock):**
1. TB-H1 ToolGroupState `PARTIAL`/`ERROR` drift → restore ERR-sticky aggregation.
2. TB-H2 view-state append-only contract → split `_tool_views_by_id` into `live_by_id` + `history_by_id`.
3. TB-H3 layout pressure bands → implement 0.6/0.85/1.0 + bounded fixed-point.
4. TB-H4 `THRESHOLDS` dict landing site.

**P1 — High user-visible blast radius:**
5. OS-H3 `on_mount` swallow → restores 2 s of startup banner reliability.
6. OS-H1 + OS-H2 — fix `_mount_inline_media` and update `project_output_pane_spec.md` together.
7. OV-H1..H3 — single PR migrating AnimConfigPanel / AnimGalleryOverlay / KeymapOverlay to `ModalOverlayMixin` + widen IL-M1.

**P2 — Discipline regressions:**
8. SVCAUD-H1..H7 `app.py` swallow sweep (single PR, ~7 file edits).
9. CD-H2 ASSIST single-write-site restoration in `services/watchers.py`.
10. CD-H3 `_set_input_locked` mode recompute.

**P3 — Spec disposition:**
11. ANSK-H1 — implement chroma gradient or mark spec DEFERRED. Don't leave a DRAFT sitting in `docs/`.
12. CD-H1 — wire `SLASH_SUBCOMMAND` dispatch or remove `_show_subcommand_completions` and update composer-concept.

---

## What looks healthy

- **Worker exception discipline** (WRK-1..9) is holding outside `app.py`. `services/` is clean.
- **Modal arbiter** mechanism itself is sound; only bypasses (not the contract) are the issue.
- **Concept doc** has not drifted from changelog/typo-only edits during the freeze.
- **Streaming pipeline** (response_flow, character_pacer, content_classifier) is well-hardened — no HIGH there beyond the OutputPanel boundary.
- **Skin / DESIGN.md migration** is largely clean; only the chroma-gradient extension is missing.
- **Browse minimap** (recently shipped MMP-VIEWPORT/RENDER/LIFECYCLE) — no regressions surfaced.
- **Composer audit-G** child specs 1-6 hold; no regression vs the 2026-04-28 round.

---

## Per-surface reports (read for full detail)

- `/home/xush/.hermes/audit_2026-05-03_tool_blocks.md`
- `/home/xush/.hermes/audit_2026-05-03_composer.md`
- `/home/xush/.hermes/audit_2026-05-03_output_streaming.md`
- `/home/xush/.hermes/audit_2026-05-03_overlays_focus.md`
- `/home/xush/.hermes/audit_2026-05-03_anim_skin_tte.md`
- `/home/xush/.hermes/audit_2026-05-03_services_lifecycle.md`

Each per-surface report contains MED and LOW findings not listed in this synthesis, plus full file:line citations and exact-fix descriptions per finding.
