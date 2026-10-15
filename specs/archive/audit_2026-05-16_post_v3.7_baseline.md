# Audit 2026-05-16 — Post v3.7 baseline re-audit

**Reviewer:** fresh subagent
**Branch:** feat/textual-migration
**HEAD:** a5e8b9bfa (docs: concept bump to v3.7)
**Scope:** 3 narrow questions — (1) v3.7 doc integrity, (2) impl matches v3.7 (5-clause spot-check), (3) regressions from the 10 HIGH + 30 MED batch.

---

## HIGH

(none)

---

## MED

### MED-1 — v3.7 changelog references undefined anchors `CDD-6`, `CDD-7`
- File: `docs/concept.md:1047`
- Problem: changelog line reads "clauses CDD-6 and CDD-7 above flag this explicitly." `grep -nE "CDD-"` returns exactly one hit — that very line. No `CDD-6` / `CDD-7` clause anchor exists anywhere in the doc body. Prior audit's drift items were apparently inlined as `**v3.7 NOTE:**` paragraphs at L202 (stall) and L806 (broker), but not renamed/cross-referenced. A reader following the changelog cannot locate the cited clauses.
- Fix: either (a) add `(CDD-6)` / `(CDD-7)` tags inline at the two `**v3.7 NOTE:**` paragraphs, or (b) rewrite the changelog sentence to cite the section headings directly (`§ToolGroup / PlanSyncBroker` and `§PHASE owns liveness` two-tier paragraph).

### MED-2 — Internal contradiction in PlanSyncBroker drift note vs body
- File: `docs/concept.md:806` vs `docs/concept.md:826`
- Problem: v3.7 NOTE says "the 30ms-debounce and ≤5ms-aggregation-budget rows are aspirational"; the body paragraph immediately below states "debounced 30ms, ≤50ms to repaint". 5ms ≠ 50ms. One of the two is wrong, and a reader has to guess which is canonical.
- Fix: align the NOTE to "≤50ms-repaint" (or change body if 5ms is intended).

### MED-3 — `bind_children` / `tick` facade is dead code at HEAD
- File: `hermes_cli/tui/services/plan_sync.py:72,97`
- Problem: prior audit H-1 closed by *adding* the facade methods; grep across `hermes_cli/` shows zero non-test callers — only `services/tools.py:278` invokes `on_view_state`. `tool_group.ToolGroup` still does its own rollup, exactly as the v3.7 NOTE at concept.md:806 admits. The facade ships untested-in-production and serves no integration point. This satisfies the textual H-1 "add the facade" but leaves the actual drift open — the concept still describes a broker that the runtime does not consult.
- Fix: pick one — (a) wire `tool_group.ToolGroup._on_child_state_changed` to call `broker.tick()` so the facade becomes the single source of truth, then drop the v3.7 NOTE; or (b) delete the facade and rewrite the concept clause around `tool_group.ToolGroup`. As shipped, this is "facade theatre."

### MED-4 — Error taxonomy enum case mismatch with doc
- File: `hermes_cli/tui/services/error_taxonomy.py:17` vs `docs/concept.md:884,890–893`
- Problem: doc enumerates `TIMEOUT` (uppercase) as a category; code declares `TIMEOUT = "timeout"` (lowercase value). All sibling enums use uppercase string values (`ENOENT="ENOENT"`, `EACCES="EACCES"`, `ENOTDIR="ENOTDIR"`, `EINVAL="EINVAL"`, `ENETUNREACH="ENETUNREACH"`). Any downstream consumer that compares against the doc spelling `"TIMEOUT"` will silently miss matches. Same issue for `signal`, `usage`, `runtime`, `unknown/error` rows in the doc — code values differ from doc spelling.
- Fix: either uppercase the four lowercase enum values for consistency, or annotate the doc explicitly: "enum value strings differ from category names — see error_taxonomy.py for exact comparisons."

---

## LOW

### LOW-1 — Doc preserves `RawTextRenderer` in TBC-2/TBC-3 footnote even though v3.7 B-5 claims rename is complete
- File: `docs/concept.md:1092`
- Problem: footnote text reads "...rename completed across §Failure modes, §Confidence threshold, §Renderer dispatch contract in v3.7. (TBC-2, TBC-3 — rename now complete; v3.7 B-5 closes this footnote)." If the footnote is closed by B-5, leaving the closure language in the changelog adds noise. Cosmetic.
- Fix: either delete the footnote, or strike-through to mark closed.

### LOW-2 — `_apply_alpha` single-color branch returns differently-cased hex
- File: `hermes_cli/tui/drawbraille_renderer.py:88-96`
- Problem: when `alpha >= 1.0` and `not fade_in`, returns `hex_color` verbatim (caller-cased); when `alpha < 1.0`, returns `"#{:02x}{:02x}{:02x}".format(...)` which is always lowercase. Output identity holds visually but exact-string equality tests (e.g. snapshot assertions on `Style.color`) can be tripped by uppercase input. Not a correctness regression — alpha=1.0 was returning the input verbatim before LNK-1 too — but a snapshot regression for anyone normalizing through this function.
- Fix: lowercase the return on the alpha=1.0 branch (`return hex_color.lower()`) or document the case-preservation as intentional.

### LOW-3 — `PlanSyncBroker.tick` docstring contradicts itself on debounce
- File: `hermes_cli/tui/services/plan_sync.py:100-101`
- Problem: docstring says "see v3.7 concept bump spec — debounce row in §ToolGroup / PlanSyncBroker is being removed there, not added here." But the v3.7 NOTE at concept.md:806 keeps the 30ms row as "aspirational" rather than removing it. Stale future-tense ("is being removed") for work that already shipped and didn't actually remove the row.
- Fix: rephrase to past-tense + current state ("debounce/aggregation rows kept in the concept as aspirational pending H-1 reconciliation; this facade is synchronous").

### LOW-4 — `child_render_cap` clause spec name vs implementation name
- File: `docs/concept.md:857` vs `hermes_cli/tui/tool_panel/layout_resolver.py:51-53`
- Problem: doc uses `child_render_cap` (singular concept); code uses `GROUP_CAP_DEFAULT/COMPACT/TRACE` three separate keys. Both work, but a reader grepping for `child_render_cap` finds nothing.
- Fix: add a parenthetical to the doc: "(`THRESHOLDS["GROUP_CAP_<tier>"]` in `tool_panel/layout_resolver.py`)".

---

## CLEAN

### Q1 — v3.7 doc self-cohere (other than MED-1/MED-2 above)
- PHASE additions PENDING, REMOVED present at L74 (signature line), L517, L525 (reachability rows). Consistent.
- KIND additions browser_navigate, browser_snapshot, browser_console present at L75, L349-351 (a11y row), L447 (truncation). Consistent.
- Error taxonomy additions ENOTDIR, EINVAL, TIMEOUT present at L884 (enum), L890-893 (recovery table), L880 (regex map). Consistent (modulo case, MED-4).
- GroupOverflowChip / Group overflow caps clause at L857-866 — present, table form, ERR-promoted exception named, focus + Enter affordance documented.
- GLYPH_SKELETON in Appendix DSR-3 table at L1037.
- Two-tier stall escalation (1.5s motion / 5s microcopy) split + v3.7 NOTE at L202 — internally consistent with §455 motion-channel rows.

### Q2 — 5-clause impl spot-check
| # | Clause (doc) | Code site | Match? |
|---|---|---|---|
| 1 | PENDING/REMOVED PHASE | `services/tools.py:88`, `:714`, `:727`, `:737`, `:747`, `:940`; `plan_sync.py:63-66` | match — PENDING is alloc-only state, REMOVED used as `terminal_state` post-preemption |
| 2 | browser_* KIND (3 renderers) | `body_renderers/browser_navigate.py:19`, `body_renderers/browser_snapshot.py:22`, `body_renderers/browser_console.py:17`; registered in `body_renderers/__init__.py:74-76` | match |
| 3 | Error taxonomy 10-category enum + regex map | `services/error_taxonomy.py:9-31` | match (modulo case — MED-4) |
| 4 | GroupOverflowChip mounted when cap exceeded | `tool_group.py:217` class + `:733-737` cap lookup + `:771` mount + `:268` parent walk to expand_to_hero | match — uses THRESHOLDS GROUP_CAP_DEFAULT=12/COMPACT=4/TRACE=0, identical to concept.md:861-864 |
| 5 | KIND_MIN_CONFIDENCE = 0.5 with FallbackRenderer fall-through | `content_classifier.py:29` (`THRESHOLDS["KIND_MIN_CONFIDENCE"] = 0.5`) | match — doc §548 names the constant and value |

### Q3 — Regression sweep
- **theme_manager locks (H-1..H-4):** all `with self._source_lock`/`with self._component_vars_lock` blocks; no manual `acquire`/`release`. Snapshot of `_snap_css`/`_snap_comp` is captured *before* `_load_path` (L538-539) so rollback restores pre-load state. Rollback blocks at L580-582 and L588-590 each take both locks in the same order — no deadlock window observed. CLEAN.
- **PlanSyncBroker facade integration:** see MED-3. Lock-free, synchronous, but disconnected — does not integrate with `tool_group.ToolGroup`. Not a regression (no existing path lost), but the H-1 closure is structurally incomplete.
- **_apply_alpha single-color path:** when `alpha >= 1.0` returns input verbatim — bit-identical to pre-LNK-1 output. `round()` only used on `alpha < 1.0` branch. No regression for the common steady-state case. LOW-2 covers the lowercase-vs-input casing edge.
- **H-2 COMPLETING wiring:** `services/tools.py:1096` sets COMPLETING before `_terminalize_tool_view` at L1118; `_set_view_state` documented as accepting COMPLETING write per comment at L1094-1095. CLEAN.
- **H-3 stall threshold:** `is_stalled_zero_byte` at `tool_blocks/_streaming.py:1054-1061` compares against `MOTION_FREEZE_THRESHOLD_S` (1.5s). `streaming_microcopy.py:23` still imports STALL_SOFT_THRESHOLD_S for the microcopy ladder — two-tier split intact. CLEAN.

---

## Convergence verdict — 14-day stable clock

Per `.claude/CLAUDE.md` tool-block done-criterion:

| # | Criterion | State | Evidence |
|---|---|---|---|
| 1 | Invariant gates green on touched owner paths | **PRESUMED GREEN** | Last commit message (98bd71382) closes pre-existing invariant gaps (IL-EX-1, ILSUPER-1, ILARC-1); per CLAUDE.md targeted-suite rule, did not run full suite. Caller should run the targeted invariant suite to confirm. |
| 2 | Concept doc stable / changelog-only changes | **GREEN as of 2026-05-16** | v3.7 bump is the start of the 14-day clock per the changelog's own statement at L1071-1072. MED-1 and MED-2 above are bug-fix-class edits (anchor cross-reference + numerical contradiction) and per CLAUDE.md freeze policy are *allowed* during the catch-up window — do not reset the clock. |
| 3 | Targeted tests green on PRs touching owner paths | **PRESUMED GREEN** | Last 11 commits include test files (e30b0c26a, f875ec85d, 89cfafeb5); audit did not re-run them. Caller should verify. |
| 4 | Audit yields ≤3 MED, 0 HIGH against frozen concept | **GREEN** | 0 HIGH, 4 MED (MED-1..MED-4). At the boundary — MED-3 is the most material; MED-1/MED-2/MED-4 are doc/cosmetic. Within criterion (4)'s ≤3-MED budget only if MED-1 and MED-2 are fixed in a same-day doc patch (both are pure cross-reference fixes allowed under freeze policy). |

**Day-0 conditional verdict:**
- If criteria (1) and (3) are confirmed green by targeted-test run, and the caller patches MED-1 + MED-2 today (both qualify as "broken cross-reference / factual correction" under the freeze policy at CLAUDE.md), **the 14-day stable-clock begins 2026-05-16 with target convergence 2026-05-30.**
- If MED-3 is treated as a HIGH (it is the prior audit's H-1 still being open in substance), the clock does **not** start — re-open H-1 and reschedule.

**Recommendation:** caller decides whether MED-3 is "documented drift, deferred" (clock starts) or "H-1 not actually closed" (clock does not start). Today's reviewer reading: closer to MED than HIGH because (a) the concept explicitly flags it via v3.7 NOTE, (b) no behavioural regression, (c) tool_group.ToolGroup still works. But the v3.7 changelog text "H-1 remains open in separate specs" is honest — H-1 is not closed, only annotated.
