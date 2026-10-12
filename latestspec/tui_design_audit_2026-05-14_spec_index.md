# TUI Design & UX Audit 2026-05-14 — Spec Index

**Report:** `/home/xush/.hermes/tui_design_audit_2026-05-14.md`
**Branch base:** `feat/textual-migration`
**Date:** 2026-05-14

## Spec set

| # | Spec | Status | Addresses | Tests | Risk |
|---|---|---|---|---|---|
| 1 | `spec_dsr_design_system_registry.md` | DRAFT | DS-1, DS-2, DS-3, DS-10, TB-1, TB-2 | ~18 | Medium — touches 86+ literals |
| 2 | `spec_voc_microcopy_voice.md` | DRAFT | DS-7, DS-8, DS-9, DS-11, CMP-6, TB-9, TB-11 | ~16 | Low — additive helpers |
| 3 | `spec_tok_token_taxonomy.md` | DRAFT | DS-4, DS-5, DS-12, SKN-2, 5, 6, 7, 8, 10, 11 | ~20 | Medium — 11 skins backfilled |
| 4 | `spec_cmp_composer_polish.md` | DRAFT | CMP-1..17 | ~22 | Low |
| 5 | `spec_tbv_tool_block_visual.md` | DRAFT | TB-3..16 | ~20 | Low |
| 6 | `spec_str_stream_ux.md` | DRAFT | STR-1..18 | ~24 | Medium — event-gate rewires |
| 7 | `spec_skn_skin_completeness.md` | DRAFT | SKN-1, 3, 4, 9, 12, 13, 14, 15, 16 | ~14 | Medium — skin tree collapse |
| 8 | `spec_mot_motion_arbiter.md` | DRAFT | DS-6, STR-14, SKN-14, SKN-9 | ~14 | Medium — service migration |

**Total estimated tests:** ~148
**Findings addressed:** 24 HIGH + 35 MED + 20 LOW = 79

## Recommended execution order

Phase 1 — **guides anchor everything else** (land first, in parallel if possible):

- SPEC-DSR (registry + glyph gate)
- SPEC-VOC (voice + format helpers)
- SPEC-TOK (token taxonomy + skin parity lint)

Phase 2 — **surface polish** (consume the guides):

- SPEC-CMP (composer)
- SPEC-TBV (tool blocks)
- SPEC-STR (streaming)
- SPEC-SKN (skin completeness, structural)

Phase 3 — **system layer**:

- SPEC-MOT (motion arbiter — depends on Phase 2 settling animation usage)

## Coverage matrix

```
Pass         HIGH  MED  LOW  Spec(s)
─────────────────────────────────────
A (CMP)        5    6    6   CMP, VOC (CMP-6)
B (TB)         6    7    3   DSR (TB-1,2), TBV (TB-3..16), VOC (TB-9 wording)
C (STR)        5    8    5   STR (all)
D (SKN)        4    8    4   TOK (palette), SKN (structural)
E (DS)         4    6    2   DSR (DS-1,2,3,10), TOK (DS-4,5,12), VOC (DS-7,8,9,11), MOT (DS-6)
─────────────────────────────────────
Total         24   35   20
```

## Convergence target

After all 8 specs land:

1. Invariant gates green (existing IL-* + new IL-glyph-1 + IL-motion-1).
2. Concept docs unchanged for `concept.md` v3.6 (bug-fix class); `composer-concept.md` drift §9/10/12 closed.
3. Targeted tests green per PR.
4. Re-audit produces ≤3 MED, 0 HIGH against design surface.

Stop criterion: re-audit (fresh agents) reports ≤3 MED, 0 HIGH. Until then loop on remaining findings.
