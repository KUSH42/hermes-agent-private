# Tool Block Subsystem — Convergence Plan

**Created:** 2026-04-27
**Owner:** active
**Goal:** stop the audit→fix→re-audit treadmill; reach a measurable "done" state for the tool block subsystem on `feat/textual-migration`.

---

## Why this plan exists

Audits keep producing HIGH findings not because code is degrading, but because:
1. `docs/concept.md` evolves faster than code can catch up (v3.0 → v3.6 in three days).
2. Documented invariants have no lint/test enforcement, so they regress between audits.
3. Cross-cutting scaffolding (axis-bus discipline, services lifecycle) has no named owner.
4. "Done" is unmeasurable — fresh reviewers always find something against a 1087-line doc.
5. No external user signal, so audit priorities are self-referential.

This plan addresses each by sequence and assigns each step a checkable artifact.

---

## Step 1 — Freeze concept doc (today)

- [x] Edit `docs/concept.md` header to `Status: FROZEN through 2026-05-11`
- [x] Add `## Freeze policy` section: bug-fix-only edits, no new clauses, resume v3.7 after 14 days
- [x] Commit with message `docs(concept): freeze v3.6 through 2026-05-11 for code catch-up cycle` (a7ec8e51d)

**Artifact:** updated `docs/concept.md` header + freeze policy section.

---

## Step 2 — Codify mechanical invariants (Week 1, ~3 days)

Single spec: `/home/xush/.hermes/invariant_lint_gates.md`.

- [x] Draft spec listing every gate, mechanism, and what class of finding it retires (`/home/xush/.hermes/invariant_lint_gates.md`)
- [x] Implement gates under `tests/tui/test_invariants.py` (single file, 25 tests, <1s)
- [ ] Wire into CI for changes to `tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`, `services/plan_sync.py`, `services/feedback.py`
- [x] Update spec status to APPROVED before implementation
- [x] Update spec status to IMPLEMENTED + memory project entry on merge

**Gates required:**

- [x] IL-1 sibling-private read ban (with composer allowlist + hasattr/getattr coverage)
- [x] IL-2 raw hex ban outside `SkinColors.default()` (with `_*_FALLBACK` + `# noqa: hex` allowlist)
- [x] IL-3 microcopy form linter on hint label tuples
- [x] IL-4 chip-count cap test (HERO ≤7, DEFAULT ≤5, COMPACT ≤3, TRACE ≤2) via `LayoutDecision.visible_chip_count`
- [x] IL-5 status chip casing test (`_CHIP_*` constants in `_header.py`)
- [x] IL-6 renderer purity AST gate
- [x] IL-7 `set_axis` ordering test (hint cleared after state write)
- [x] IL-8 tightened empty-except ban + module logger requirement

**Retires:** H1, M1, M12, M14, M20, L6 + future drift in same classes.

---

## Step 3 — Scaffolding-sweep specs (Weeks 2–3)

**Order matters:** A before B. A's lint gate (from Step 2) is B's regression test.

### Spec A — Axis bus sweep

- [x] Draft `/home/xush/.hermes/axis_bus_sweep.md`
- [x] Coverage scoped: H2 (KIND override → hint clear), M14 (`is_error` post-state-write deletion), AB-3 watcher-axis coverage sweep test
- [x] H1 + M20 already retired during IL-1/IL-7 implementation; not in this spec
- [x] Acceptance: AB-1 + AB-2 + AB-3 tests green; IL gates remain 25/25 (34/34 in 0.59s)
- [x] Status DRAFT → APPROVED → IMPLEMENTED with memory entry (merge 13a8d8d51)

### Spec B — Tools lifecycle hygiene

- [x] Draft `/home/xush/.hermes/tools_lifecycle_hygiene.md`
- [x] Coverage: H6/H7/H8/H9/M17/M19/M21/L13 (all closed)
- [x] Concurrency tests landed (H8 writer/reader pair)
- [x] Status DRAFT → APPROVED → IMPLEMENTED 2026-04-28 (commit fd294f52c); memory project entry + MEMORY.md indexed + skill changelog updated

---

## Step 4 — Quick-wins batch (parallel to Step 3, ~half day)

**Split into three sub-batches** (project rule: >2 subsystems / >35 tests forces split). Skip items already handled by Step 2 lint gates.

**Sub-batch QW-A — Visual & Glyph polish — IMPLEMENTED** 2026-04-27 (commit 517071e0d). 19 tests in `tests/tui/test_quick_wins_a_visual.py`. Closed audit findings: M7, M10, M22, L1, L14; partial H4 + L5; L7 dropped pre-merge; M8/L9 deferred (premise unreachable).

**Sub-batch QW-B — Footer/header behavior — IMPLEMENTED** 2026-04-27 (commit c9d64f58a, merge 38b3103fb). 19 tests in `tests/tui/test_quick_wins_b_footer_header.py`. Closed audit findings: H3, M4, M5, M6, M9, M11, L2, L4. (M2 + L3 dropped post-review.)

**Sub-batch QW-C — Services/contract polish — IMPLEMENTED** 2026-04-27 (commit 4d6565e38). 23 tests in `tests/tui/test_quick_wins_c_services.py`. Closed audit findings: H5, M3, M15, M16, M18, L8, L10, L11, L12.

All three QW sub-batches landed; memory entries + MEMORY.md index + tui-development skill changelog updated for each.

**Reviewer-loop lesson:** all three drafts had HIGH code-reality mismatches (~5 per spec). Root cause: drafts cited audit findings without re-grepping current source. QW-C reviewer-then-implement loop closed cleanly in one cycle with substantive revisions; QW-A + QW-B mid-implementation per user. Future spec drafts on this surface must re-verify every file:line ref against HEAD before drafting; the audit doc is a snapshot, not authoritative.

- [~] M2 — DROPPED (post-review code-reality mismatch)
- [x] M5 — footer pane visibility gated by streaming state (QW-B / FH-3)
- [~] M8 — DEFERRED (premise unreachable)
- [x] M9 — `decision_or_default()` honors `has_footer_content` at COMPACT (QW-B / FH-5)
- [x] M10 — BodyFrame `_TIER_CLASS` includes `default` (QW-A / VP-4)
- [x] M11 — diff/table/search `accepts(COMPACT)` returns True with `summary_line()` (QW-B / FH-6)
- [x] M15 — `dur_ms` set before state transition fires broker (QW-C)
- [x] M16 — classifier wrapped in 50ms soft-timeout → `kind=unknown` (QW-C)
- [x] M18 — `ToolGroupState.PARTIAL` only when all children terminal (QW-C)
- [x] M22 — `user_forced_caption()` distinguishes user override vs low-confidence band (QW-A / VP-5)
- [x] L1 — chevron slot glyph stable across affordance toggle (QW-A / VP-6)
- [x] L2 — header label width arithmetic uses fresh tail (QW-B / FH-7)
- [~] L3 — DROPPED (post-review code-reality mismatch)
- [x] L4 — bottom OmissionBar hides post-settled even with `cap_msg` (QW-B / FH-8)
- [x] L5 — renderers call `truncation_footer()` instead of inventing strings (QW-A / VP-7, partial)
- [~] H4 — PARTIAL (QW-A / VP-1: WRAP_CONTINUATION constant); full sweep deferred
- [x] H5 — `DiffStatUpdate` post-message removed from `BodyRenderer.build()` path (QW-C)
- [x] H3 — recovery hint dedup across primary + contextual (QW-B / FH-1)
- [x] M3 — stall freeze falls back to static `◌` glyph under reduced motion (QW-C)
- [x] M4 — skeleton dismissed on first paint, not first chunk (QW-B / FH-2)
- [x] M6 — streaming code renderer truncation-bias matches Phase-C swap target (QW-B / FH-4)
- [x] M7 — web-search description truncation emits `…+N` chip (QW-A / VP-2)
- [~] L7 — DROPPED pre-merge (already resolved)
- [x] L8 — resolver ER trim path documented (QW-C)
- [~] L9 — DEFERRED (premise unreachable)
- [x] L10 — settled-state suppression inside preemption lock (QW-C)
- [x] L11 — feedback equal-priority replacement honors `key=` (QW-C)
- [x] L12 — error taxonomy adds `ENOTDIR`, `EINVAL` (QW-C)
- [x] L14 — `summary_line()` receives density + cls_result context (QW-A / VP-10)

---

## Step 5 — Define "done" quantitatively

- [x] Pin definition to `.claude/CLAUDE.md` under "Tool block subsystem":

> **Tool block subsystem is done when:**
> 1. All invariant gates green for 14 days continuous
> 2. Concept doc unchanged 14 days continuous
> 3. Targeted tests pass on every PR touching the six owner paths
> 4. Audit run produces ≤3 MED, 0 HIGH against frozen concept
>
> When all four hold, stop auditing. Re-open only when (3) fails or concept is intentionally bumped to v3.7.

- [x] Add a memory entry pointing to this definition so future sessions inherit it

---

## Step 6 — User signal capture (Week 2, parallel)

Pick one. 6a is lower friction; 6b is higher signal.

### 6a — Keystroke log (preferred default)

- [ ] Add debug-mode keypress recorder on tool block surface
- [ ] Output: JSONL with `(timestamp, key, block_id, phase, kind, density)`
- [ ] Self-use harness for one week of normal sessions
- [ ] Analyze: which keys actually pressed, which never, `t`-cycle frequency (high = classifier confidence wrong)

### 6b — External session

- [ ] One developer not on the project, 30-min screen recording
- [ ] Note hesitations, re-reads, squinted chips
- [ ] One session > ten audit rounds for priority signal

---

## Execution timeline

| When | What |
|------|------|
| Today | Step 1 (10 min) |
| Week 1 | Step 2 + Step 4 in parallel |
| Week 2 | Step 3A + Step 6 in parallel |
| Week 3 | Step 3B |
| Week 4 | Verify Step 5 criteria; ship if green, fix the failing criterion only if not |

---

## Anti-goals (things this plan does NOT do)

- Re-audit before Step 2 ships. New audits against the frozen doc only after lint gates exist.
- Bump concept to v3.7 inside the freeze window. Defer all new clauses.
- Add cellular specs that don't ladder up to a Step 3 sweep or a Step 4 quick-win.
- Polish the cube further while scaffolding (Steps 3A/3B) is in flight.

---

## Convergence signal

This plan is the right approach iff Step 5's four criteria can hold simultaneously for 14 days. If they cannot — if invariant gates keep flapping or concept-doc edits cannot be deferred — the plan needs revision, not more audits.
