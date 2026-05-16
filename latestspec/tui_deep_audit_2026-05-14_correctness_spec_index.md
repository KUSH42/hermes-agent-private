# TUI Deep Audit 2026-05-14 (correctness) — Spec Index

**Report:** `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`
**Companion (same day, UX-only):** `tui_design_audit_2026-05-14.md` + its index `tui_design_audit_2026-05-14_spec_index.md`
**Branch base:** `feat/textual-migration`
**Date:** 2026-05-14

This index covers the **6 NEW specs** drafted from the deep correctness/lifecycle/state-machine audit. They are complementary to the 8 design-audit specs already in this directory (DSR, VOC, TOK, CMP, TBV, STR-UX, SKN, MOT).

---

## Spec set (correctness wave)

| # | Spec | Status | Addresses | Tests | Risk |
|---|---|---|---|---|---|
| 1 | `spec_str2_dispatch_correctness.md` | DRAFT | STR-H1..H4, STR-M1, M2, M3, M6, M9, M10 | ~22 | Medium — touches the streaming chokepoint and `pick_renderer` |
| 2 | `spec_lif3_thread_marshalling.md` | DRAFT | LIF-H1..H4, LIF-M1..M6 | ~18 | Medium — teardown ordering + thread asserts |
| 3 | `spec_cmp_doc_code_drift.md` | DRAFT | CMP-H1, H3, H4, CMP-M1, M2, M3, M4, M5, M9, M10, M11, M12 | ~16 | Low — mostly doc + helper rewires |
| 4 | `spec_mod_anim_panels.md` | DRAFT | CMP-H2, CMP-M6 | ~8 | Low — applies existing `ModalOverlayMixin` pattern |
| 5 | `spec_anm_carousel_motion_v2.md` | DRAFT | ANM-H2, ANM-M1..M10 | ~16 | Medium — pacer math + cache invalidation |
| 6 | `spec_skn_registry_v2.md` | DRAFT | SKN-H1..H5, SKN-M1..M10 | ~20 | Medium-High — touches 11 shipped skins + WCAG bump |

**Total estimated new tests:** ~100
**Findings addressed:** 18 HIGH + 46 MED + (selected) LOW from `/home/xush/.hermes/tui_deep_audit_2026-05-14.md`.

(`STR-H1` and `ANM-H1` are the same bug found by two agents — counted once under `spec_str2_dispatch_correctness.md::STR2-1`.)

---

## Recommended execution order

**Phase 1 — STOP THE BLEEDING** (real user-visible bugs):

- **SPEC-STR2** (microcopy FILE crash, frozen-dataclass mutation, partial-leak on detach, intro-arming bug)
- **SPEC-SKN2** (drift gate to 0, WCAG AA, duplicate dict keys)

These two close every HIGH that has a concrete user-visible reproduction today. Land them first, in parallel — they touch disjoint files.

**Phase 2 — STRUCTURAL CONSISTENCY**:

- **SPEC-LIF3** (teardown bypass, thread marshalling unification)
- **SPEC-CMPDRIFT** (Alt+$ decision, ILASSIST-1 widening, banner skill-picker API)
- **SPEC-MODANIM** (modal arbiter for anim panels)

Each depends on Phase 1 being merged for clean baseline.

**Phase 3 — ANIMATION REFINEMENT**:

- **SPEC-ANM2** (carousel "complete" contract, pacer math, motion-gating gap on nameplate decrypt)

Independent of Phase 2 but lower priority — closes the carousel semantics inversion and ten MED fixes.

---

## Coverage matrix

```
Surface           HIGH  MED  LOW  Primary spec
─────────────────────────────────────────────────
Streaming           4   10   10   SPEC-STR2
Lifecycle/Thread    4    6    5   SPEC-LIF3
Composer            4   12   10   SPEC-CMPDRIFT (3 HIGH) + SPEC-MODANIM (1 HIGH)
Animation           1   10   12   SPEC-ANM2 (carousel HIGH only; STR-H1 dup)
Skin/Theme/a11y     5   10   10   SPEC-SKN2
─────────────────────────────────────────────────
Total              18*  48   47
* STR-H1/ANM-H1 are the same bug; counted as 1.
```

---

## Convergence target

After all 6 specs land:

1. **Invariant gates green**: existing IL-* set + new `ILTHRMAIN-1` (LIF3), `ILMOT-2` (ANM2 motion-gate coverage), `_check_drift() == 0` (SKN2).
2. **Concept doc clean**: `composer-concept.md` v1.3 (Alt+$ decision committed, LEGENDS→LEGEND_ENTRIES, deferred-OVERLAY documented); `concept.md` v3.6 unchanged.
3. **Targeted tests green per PR.**
4. **Re-audit produces ≤3 MED, 0 HIGH** across correctness, lifecycle, state-machine surfaces.

**Stop criterion:** fresh-agent re-audit (5 surfaces, parallel) reports ≤3 MED + 0 HIGH each. Until then, loop on remaining findings.

---

## Notes on overlap with existing DRAFTs

| Existing DRAFT | This wave touches it? | How |
|---|---|---|
| `spec_dsr_design_system_registry.md` | YES — complementary | SKN2-2/SKN2-3 promote the 14 orphan vars + 8 unknown skin vars into the registry shape DSR is building. |
| `spec_tok_token_taxonomy.md` | YES — complementary | SKN2-6 deletes/consolidates the 7 deprecated `tool-tier-*` aliases TOK is normalising. |
| `spec_skn_skin_completeness.md` | YES — overlap | SKN2-7 / SKN2-8 add missing `shimmer-dim` and `tool-unknown-accent` per-skin; SKN-12/13 from the design audit already cover related slots. **Coordinate** to avoid double-edit of the 11 DESIGN.md files. |
| `spec_css_skin_var_diagnostics.md` | YES — complementary | SKN2-Drift-Gate enforces the diagnostics CSS spec aims to produce. |
| `spec_voc_microcopy_voice.md` | NO direct overlap, but CMPDRIFT-1 rewrites the "Alt+$" microcopy. Coordinate wording with VOC. |
| `spec_cmp_composer_polish.md` | NO overlap with CMPDRIFT (different findings) |
| `spec_str_stream_ux.md` | NO overlap with STR2 (different findings) |
| `spec_tbv_tool_block_visual.md` | NO overlap |
| `spec_mot_motion_arbiter.md` | YES — ANM2-2 is a *missed consumer* (nameplate decrypt) for the IMPLEMENTED `spec_mot_consumers.md` |
| `spec_svc_service_lifecycle_hardening.md` | YES — LIF3-1, LIF3-6 are extensions of the same surface |
| `spec_wrk_worker_exception_discipline.md` | YES — LIF3-2 hosts the io_boundary fix |
| `spec_anm_animation_safety.md` | NO direct overlap; ANM2-3 (TTE 0-fps floor) is adjacent |
