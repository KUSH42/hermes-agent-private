# TUI — Code-Block PHASE Glyph Spec (DEFERRED)

**Status:** BLOCKED-BY-FREEZE
**Spec ID:** 2026-05-09-CODEPHASE
**Owner:** xush
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration` (at time of un-block)
**Addresses:** F7 from screenshot audit `/home/xush/.hermes/2026-05-09-screenshot-audit.md`
**Blocked by:** `docs/concept.md` v3.6 freeze (lifts 2026-05-12)

---

## Why this is deferred

The original 2026-05-09 typography spec proposed a `streaming` vs `done` vs `error` PHASE glyph for the code-block header. This requires:

- A new row in the redundant-signal table in `docs/concept.md` (signal: "code header phase"; channels: visual border + glyph + a11y).
- New skin tokens (`phase.streaming`, `phase.done`, `phase.error`) — adding a role to `SkinColors`.
- A motion-channel decision (static vs rotating glyph during STREAMING) — a perception-budget question.

`.claude/CLAUDE.md` enforces that during the v3.6 freeze (active through 2026-05-11), new redundant-signal rows, new role-catalogue entries, and new perception budgets are review-blocks, not nits. This spec must therefore wait.

---

## Re-open criteria

After 2026-05-12, reopening this spec requires:

1. **Explicit user approval** to bump `docs/concept.md` to v3.7 (per `.claude/CLAUDE.md` post-freeze rule).
2. A concept-doc edit defining:
   - The new redundant-signal row.
   - The motion-channel decision (with reduced-motion fallback).
   - The skin role additions and contrast gate behaviour for them.
3. A complete spec body (problems, fixes with file:line, behaviour table per PHASE × motion-intensity, named tests). The current placeholder below is **not** sufficient to implement — it's notes for the post-freeze writer.

Do not implement from this stub.

---

## Notes for post-freeze authoring

The following observations from the 2026-05-09 review of the original draft should inform the rewrite:

- The original draft incorrectly cited `hermes_cli/tui/body_renderers/code.py` as the source of the `▶ │ ● python  4.9s` header. The actual builder is `hermes_cli/tui/body_renderers/_grammar.py::build_path_header` (`_grammar.py:251`). It currently emits `▸ path · meta` (no `●` glyph today). The post-freeze spec must verify the real header content first and write the diff against actual code.
- Streaming time suffix wording (`…Ns` vs `streaming · Ns`) was ambiguous in the original — the rewrite must pick exactly one canonical form and assert it precisely in tests.
- "Animated rotating glyph if engine supports" was undefined; the rewrite must either drop the rotation clause or specify the engine hook (`anim_engines/...`), cadence in ms, the reduced-motion static fallback, and a test asserting the reduced-motion path.
- Whatever PHASE-glyph contract is chosen must reuse the existing PHASE values from `docs/concept.md` (`STREAMING`, `DONE`, `ERR`) and not introduce parallel naming.

---

## Status transitions

- `BLOCKED-BY-FREEZE` → `DRAFT` after 2026-05-12 once the user authorises a concept v3.7 bump.
- `DRAFT` → `APPROVED` via the standard review-fix loop.
- `APPROVED` → `IMPLEMENTED` after merge.
