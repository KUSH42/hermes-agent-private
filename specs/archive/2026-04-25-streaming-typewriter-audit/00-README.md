# Streaming + Typewriter Audit Specs (2026-04-25)

Source audit: `hermes-agent/docs/audit_streaming_typewriter_2026-04-25.md`

## Specs in this set

| ID | Title | Issues | Tests |
|---|---|---|---|
| A | Exception sweep | H1, H3, H4, M3, M11 | ~10 |
| B | Mount-order + axis race | H2, H5, H6, M2, M5, M6 | ~20 |
| C | Timer/pacer lifecycle unification | H8, H9, H10, M7, M8, L4, L9, L10 | ~25 |
| D | Reduced-motion gate | H7, L8 | ~6 |
| E | Buffer caps + perf | M1, M4, M9, M10 | ~12 |
| F | Polish | L1, L2, L3, L5, L6, L7, L11 | ~8 |

**Total:** ~80 tests across 6 specs. Each individually under the 35-test split threshold.

## Suggested merge order

A → D → E → F (independent, low coupling) before B → C (touch shared paths).

A is the safest to land first — pure correctness, no behavior change for any non-error path.

C is the riskiest — base-class refactor across 5 widgets. Land it last; gate behind targeted tests for each widget separately before the unified mixin lands.

## Status lifecycle

Per project rules:
- `DRAFT` while being written / under review
- `APPROVED` after reviewer confirms 0 issues
- `IMPLEMENTED` after code + tests merged

All six specs in this set start at DRAFT.

## Verification note

File:line references come from the source audit. Implementers should grep before applying — the audit was conducted on `feat/textual-migration` HEAD and lines may shift under intervening commits. The fix patterns are the contract; the line numbers are anchors.
