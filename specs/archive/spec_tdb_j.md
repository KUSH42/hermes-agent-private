# Spec TDB-J: IL-8 Justification Specificity Pass

**Status:** IMPLEMENTED
**Refs:** `tests/tui/test_invariants.py::test_il8_justification_specificity`,
`feedback_il8_reason_vocabulary.md`, prior wave TDB-A..I (now all IMPLEMENTED)

---

## Problem

A rewrite-from-HEAD audit of the original TDB-J catalogue (J-CA-1..J-AN-5)
found that **every pure exception-discipline issue listed has already been
fixed or has a valid `il-ex-1-exempt:` comment in HEAD** (`feat/textual-migration`
@ 89aec081d). The HIGH-severity sweep in specs TDB-A..I and the IL-8 widening
in Specs G/DA-H closed all remaining `except Exception: pass`-without-log holes.

The remaining IL-8 problem on owner paths is **specificity**, not silent
swallows: ~529 existing exemptions still use one of three terse templates that
pass `_IL8_JUSTIFICATION_RE` (so the IL-8 gate is green) but fail
`_IL8_SPECIFICITY_VOCAB_RE`'s ≥6-word explanation rule (so they are
grandfathered in `_IL8_SPECIFICITY_BASELINE`). Each template is a tell that
the original author didn't articulate *why* the swallow is safe:

| Template | Count | Tell |
|---|---|---|
| `il-ex-1-exempt: swallow` | ~350 | no rationale at all |
| `il-ex-1-exempt: non-critical; failure is safe to ignore` | ~95 | boilerplate; doesn't name the failure |
| `il-ex-1-exempt: noqa: bare-except` | ~25 | linter-silencer, not a justification |

This spec **narrows the per-file specificity baseline** by rewriting the
worst templated comments to name the specific failure mode and the
recovery path, in line with the patterns already used by the
`intentional_fire_and_forget` / `pre-mount` / `idempotent` comments
elsewhere in the codebase.

**Out of scope:**
- All behavioral / perf items from the original draft (debounce, per-child
  counters, lazy prune, monkey-patch removal, cache-key fixes, state-signal
  hookups). Those belong in dedicated specs and are not exception-discipline.
- Any actual missing `_log` call (none found on owner paths).
- New IL-8 gate widening — gate already covers all six concept owner paths.

---

## Success Criteria

1. `test_il8_justification_specificity` baseline counts for the J1..J10 files
   drop to **0** (every templated `swallow` / `non-critical; failure is safe
   to ignore` / `noqa: bare-except` comment in those files is rewritten),
   with the gate still green.
2. No new bare `except Exception: pass` is introduced; the
   `test_il8_justification` invariant gate remains green.
3. Every rewritten comment uses a vocab token from
   `_IL8_SPECIFICITY_VOCAB_RE` plus ≥6 words naming (a) the specific
   failure mode and (b) the user-visible recovery / fallback behaviour.
4. Targeted test suites green for each touched module (per project
   `CLAUDE.md` mapping).
5. **Truth-guard:** each rewritten comment must reference the concrete
   exception type the `except` clause catches (e.g. `NoMatches`, `OSError`,
   `RuntimeError`) and the actual recovery path observable in the
   surrounding code. Fabricated, vague, or copy-pasted justifications that
   merely pad word-count to clear the vocab regex are rejected on review.
   If no truthful justification exists, **delete the swallow** and let the
   exception propagate.

---

## Issues Catalogue

The audit produced **zero surviving pure-IL-8 violations** at file:line
granularity. Instead this spec targets every templated `il-ex-1-exempt`
comment in the J1..J10 files. Per file, rewrite **every** occurrence of
the three flagged templates (`swallow`, `non-critical; failure is safe to
ignore`, `noqa: bare-except`); use the discovery command in §Implementation
to enumerate sites at implementation time rather than relying on a frozen
line list (lists go stale between merges).

### J1 — `services/commands.py`

**Pattern:** `il-ex-1-exempt: swallow` (~32 sites).
**Fix:** Replace with a comment naming the specific dispatch failure
(e.g. `il-ex-1-exempt: command handler raised; flash already emitted,
command surfaces error to user via toast`).

### J2 — `app.py`

**Pattern:** `il-ex-1-exempt: non-critical; failure is safe to ignore`
(~32 sites). Each block is one of: (a) DOM probe inside permanent
overlay teardown, (b) safety-net teardown loop, (c) layout-restore
best-effort.
**Fix:** Name which of the three patterns applies and what the recovery
is (e.g. `il-ex-1-exempt: pane layout blob deserialised wrong shape —
fall back to default split layout, no user-visible regression`).

### J3 — `widgets/plan_panel.py`

**Pattern:** `il-ex-1-exempt: swallow` (~24 sites). Each is a DOM probe
on `plan_pane` / `step_widget`.
**Fix:** `il-ex-1-exempt: plan pane not yet mounted during streaming
pre-show — fallback safe to skip; next plan_update event re-renders`.

### J4 — `overlays/config.py`

**Pattern:** `il-ex-1-exempt: swallow` (~28 sites). Each is a widget-attr
probe on `config_overlay_input` / `config_overlay_select`.
**Fix:** `il-ex-1-exempt: config widget detached during F2 dismiss race
— value persistence handled by on_unmount fallback`.

### J5 — `services/keys.py`

**Pattern:** `il-ex-1-exempt: swallow` (~19 sites). Each is a
key-dispatch best-effort.
**Fix:** `il-ex-1-exempt: key handler raised during early-mount; key
input dropped this tick, next keystroke retries dispatch`.

### J6 — `widgets/overlays.py`

**Pattern:** `il-ex-1-exempt: swallow` (~19 sites). Each is a keymap /
help overlay DOM probe.
**Fix:** `il-ex-1-exempt: overlay container detached mid-paint — render
skipped, next refresh re-mounts`.

### J7 — `session_manager.py`

**Pattern:** `il-ex-1-exempt: swallow` (~16 sites). All are
`OSError`/`ProcessLookupError` swallows.
**Fix:** Name the syscall: `il-ex-1-exempt: socket close after
notify-listener teardown — descriptor already closed by stop(),
idempotent path`.

### J8 — `services/browse.py`

**Pattern:** `il-ex-1-exempt: swallow` (~17 sites). Each is a browse-mode
anchor / minimap probe.
**Fix:** `il-ex-1-exempt: browse anchor list unavailable pre-stream —
minimap falls back to message-pane scrollbar, no anchor pips this frame`.

### J9 — `overlays/_legacy.py` + `overlays/interrupt.py`

**Patterns:** `_legacy.py` `swallow` (~17 sites); `interrupt.py`
`non-critical; failure is safe to ignore` (~30 sites). Each is a
permanent-overlay DOM probe inside teardown / dismiss race.
**Fix:** `il-ex-1-exempt: permanent overlay query during dismiss —
overlay still in DOM but detached from focus chain, safe to skip`.

### J10 — `widgets/code_blocks.py` + `widgets/anim_config_panel.py` + `services/context_menu.py`

**Patterns:** `code_blocks.py` `swallow` (~13); `anim_config_panel.py`
`non-critical; failure is safe to ignore` (~13); `context_menu.py`
`swallow` (~13).
**Fix:** Group by widget. For each, name the specific widget-attr probe
and its fallback (e.g. `il-ex-1-exempt: code-block lang detection failed
on partial JSON — render as plain text, classifier retries on completion`).

---

## Implementation

Apply rewrites in a single worktree pass (`EnterWorktree feat/tdb-j-il8-specificity`).
One squash commit at exit. Each rewrite must:

1. Touch only comment text (no behaviour change).
2. Be enumerated via the discovery command:
   ```bash
   grep -nE "il-ex-1-exempt: (swallow|non-critical; failure is safe to ignore|noqa: bare-except)" \
     hermes_cli/tui/services/commands.py \
     hermes_cli/tui/app.py \
     hermes_cli/tui/widgets/plan_panel.py \
     hermes_cli/tui/overlays/config.py \
     hermes_cli/tui/services/keys.py \
     hermes_cli/tui/widgets/overlays.py \
     hermes_cli/tui/session_manager.py \
     hermes_cli/tui/services/browse.py \
     hermes_cli/tui/overlays/_legacy.py \
     hermes_cli/tui/overlays/interrupt.py \
     hermes_cli/tui/widgets/code_blocks.py \
     hermes_cli/tui/widgets/anim_config_panel.py \
     hermes_cli/tui/services/context_menu.py
   ```
3. Pass the file's targeted test suite (per project CLAUDE.md mapping)
   after the rewrite pass completes.

**Approximate baseline delta after full pass:** −280 to −350 entries
across the J1..J10 files; target value for each is **0**. Final baseline
numbers are computed post-implementation — do not pre-write them.

---

## Tests Required

**Existing gates that must stay green:**
- `tests/tui/test_invariants.py::test_il8_justification` (no new bare
  `except Exception: pass`).
- `tests/tui/test_invariants.py::test_il8_justification_specificity`
  (no per-file count exceeds the updated baseline).

**No new test files.** This is a comment-only sweep; existing behavioural
tests cover all touched modules.

### Baseline Rebuild

The IL-8 specificity baseline lives at
`tests/tui/test_invariants.py:7610` in the `_IL8_SPECIFICITY_BASELINE`
dict. There is **no regen script** — the baseline is hand-maintained.

After the rewrite pass:

1. Recompute actual per-file violation counts by invoking the same
   logic as `_il8_specificity_violations` in `test_invariants.py`:
   ```bash
   python3 -c "
   import sys
   sys.path.insert(0, 'tests/tui')
   from test_invariants import _il8_specificity_violations
   for f in [
       'hermes_cli/tui/services/commands.py',
       'hermes_cli/tui/app.py',
       'hermes_cli/tui/widgets/plan_panel.py',
       'hermes_cli/tui/overlays/config.py',
       'hermes_cli/tui/services/keys.py',
       'hermes_cli/tui/widgets/overlays.py',
       'hermes_cli/tui/session_manager.py',
       'hermes_cli/tui/services/browse.py',
       'hermes_cli/tui/overlays/_legacy.py',
       'hermes_cli/tui/overlays/interrupt.py',
       'hermes_cli/tui/widgets/code_blocks.py',
       'hermes_cli/tui/widgets/anim_config_panel.py',
       'hermes_cli/tui/services/context_menu.py',
   ]:
       print(f, len(_il8_specificity_violations(f)))
   "
   ```
   (If `_il8_specificity_violations` is not exposed at module scope,
   inline the same regex / AST logic — it walks the file and counts
   `il-ex-1-exempt:` comments whose justification fails
   `_IL8_SPECIFICITY_VOCAB_RE`.)
2. Edit each matching entry in `_IL8_SPECIFICITY_BASELINE` to the new
   number. **Never increase** an entry; only decrease.
3. If a file's new count drops to 0, remove its entry entirely.
4. Run `pytest tests/tui/test_invariants.py::test_il8_justification_specificity`
   to confirm green before committing.

---

## Notes

- This spec replaces the original 50-issue draft. All 50 prior items
  were verified against HEAD; **0 survived** as pure exception-discipline.
  Behavioral items (debounce, per-child counters, lazy prune, cache-key
  fixes, monkey-patch removal, etc.) are spun out as separate specs.
- The four-criterion convergence gate for `docs/concept.md` is unaffected;
  this is hygiene, not concept change.
- If a rewritten comment cannot truthfully name a failure mode and a
  recovery, **delete the swallow** and let the exception propagate — do
  not invent justifications.
