# Spec G — Cross-cutting Exception Hygiene + IL-8 Gate Widening

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** silent-except violations identified across Specs A–F + new sites discovered during their implementation (CORE-7, CORE-8, CORE-13, CORE-15, TB-15, TB-19, OUT-7, OUT-9, OVL-7, OVL-9, ANIM-13, plus cross-cutting boilerplate in `message_panel.py` / `renderers.py`)
**Test file:** `tests/tui/test_invariants.py` (extended IL-8 gate) + per-module spot tests
**Estimated tests:** ~10
**Owner paths touched:** all six tool-block owner paths + composer + overlays + animation

---

## Summary

The audit found that silent `except` blocks are the single most common rule violation across every surface (CLAUDE.md exception rule). Specs A–F address ~10 of the most load-bearing instances inline; this spec is the closing sweep that:

1. Migrates every remaining silent-except site to the three valid forms (re-raise / log+exc_info / explicit exempt comment).
2. Widens the IL-8 gate in `tests/tui/test_invariants.py` to cover all six owner paths (currently partial), plus the composer + overlay + animation paths newly touched in Specs B–E.
3. Removes the boilerplate copy-pasted "# X failed" comments in `widgets/message_panel.py` / `widgets/renderers.py` that lie about what they're swallowing.

This MUST land **after** Specs A–F (any silent-except introduced during those implementations would otherwise slip through), and represents the closing hygiene gate for the audit cycle.

---

## G-1 — Sweep silent excepts across remaining sites

### Problem
Specs A–F address ~10 silent-except sites by name. The audit identified an additional ~25 sites (CORE-7, 8, 13, 15; TB-15, 19; OUT-7, 9; OVL-7, 9; ANIM-13; plus ~12 boilerplate-comment cases in message_panel/renderers). All need one of:
- Re-raise (preferred when the swallow is unjustified).
- `_log.exception(...)` with appropriate severity.
- `il-ex-1-exempt: <vocab keyword>` comment from `_IL8_JUSTIFICATION_RE` on the preceding line (per `feedback_il8_reason_vocabulary.md`, `feedback_il_a1_preceding_line.md`).

### Fix
For each site:
1. Read the actual failure mode.
2. Classify: is the swallow correct (best-effort teardown / detached widget) or hiding a real bug?
3. Apply the appropriate fix.
4. If exempt: comment on **preceding line** (NOT inline same line — gate ignores inline).

Capture the per-site classification in a worksheet (in PR description, not committed).

**Scope of G-1 sweep:** includes the named audit IDs (CORE-7, 8, 13, 15; TB-15, 19; OUT-7, 9; OVL-7, 9; ANIM-13; ~12 boilerplate sites in message_panel/renderers) PLUS every silent-except found in the files that G-2 will add to the gate (all services, input/, overlays/, anim_engines/, widgets/, top-level overlay-adjacent files). The sweep and gate widening must be co-committed — no partial gating.

### Tests
None per site (the gate covers them). The sweep is mechanical; success = IL-8 gate green after widening.

---

## G-2 — Widen IL-8 gate to all six owner paths + composer + overlays + animation

### Problem
Current IL-8 gate (in `tests/tui/test_invariants.py`) covers only the six concept owner paths via `_walk_owner_paths()`. Sites in `composer`, `overlays/`, `anim_engines/`, `widgets/`, etc. are not gated, so regressions slip in.

### Fix
Extend `_OWNER_DIRS` and `_OWNER_FILES` in `tests/tui/test_invariants.py` to add:
- `_TUI_ROOT / "input"` (composer input — already has `_COMPOSER_INPUT_ROOT` but not in IL-8 scope).
- `_TUI_ROOT / "input_widget.py"`.
- `_TUI_ROOT / "_composer_shared.py"`.
- `_TUI_ROOT / "overlays"` (dir — contains interrupt.py, config.py, etc.).
- `_TUI_ROOT / "tools_overlay.py"`, `_TUI_ROOT / "completion_overlay.py"`, `_TUI_ROOT / "context_menu.py"`, `_TUI_ROOT / "tooltip.py"` (top-level overlay-adjacent files — do NOT confuse with `services/context_menu.py` which is a separate file; add BOTH if both have violations, or only `tui/context_menu.py` if only that one is in scope).
- `_TUI_ROOT / "anim_engines"`, `_TUI_ROOT / "animation.py"`, `_TUI_ROOT / "anim_orchestrator.py"`, `_TUI_ROOT / "drawbraille_overlay.py"` (at TUI root, not inside `overlays/`), `_TUI_ROOT / "character_pacer.py"`, `_TUI_ROOT / "sdf_morph.py"`, `_TUI_ROOT / "tte_runner.py"`.
- `_TUI_ROOT / "widgets" / "output_panel.py"`, `_TUI_ROOT / "widgets" / "message_panel.py"`, `_TUI_ROOT / "widgets" / "renderers.py"`, `_TUI_ROOT / "widgets" / "plan_panel.py"`.
- All remaining `services/*.py` not already in `_OWNER_FILES` (i.e., add `_TUI_ROOT / "services"` as a dir, replacing the three individual file entries).

**Pre-sweep requirement (links to G-1):** G-1 must sweep every file added here, not only the named audit IDs (CORE-7/8/13/15, TB-15/19, OUT-7/9, OVL-7/9, ANIM-13). Before widening the gate, run the IL-8 scan manually over all newly-added paths and fix or tag every hit. Only then widen `_OWNER_DIRS`/`_OWNER_FILES`.

Per `feedback_hygiene_pass_silent_deletions.md` and the CLAUDE.md rule: every site the widened gate newly flags MUST be migrated or `il-ex-1-exempt`-tagged in the same commit as the gate widening. No silent deletion.

### Tests (5)
Each test is a structural check: it imports the path constants from `test_invariants.py` and asserts the relevant paths are present in `_OWNER_DIRS` or can be reached by `_walk_owner_paths()`.

- `test_il8_gate_covers_all_six_concept_owner_paths` — asserts `_OWNER_DIRS` contains `tool_blocks`, `tool_panel`, `body_renderers` and `_OWNER_FILES` (or `_OWNER_DIRS`) covers all services.
- `test_il8_gate_covers_composer_paths` — asserts `_OWNER_DIRS` includes `input` dir and `_OWNER_FILES` includes `input_widget.py`, `_composer_shared.py`.
- `test_il8_gate_covers_overlay_paths` — asserts `_OWNER_DIRS` includes `overlays` dir and `_OWNER_FILES` includes `tools_overlay.py`, `completion_overlay.py`, `context_menu.py`, `tooltip.py`.
- `test_il8_gate_covers_animation_paths` — asserts `_OWNER_DIRS` includes `anim_engines` and `_OWNER_FILES` includes `animation.py`, `anim_orchestrator.py`, `drawbraille_overlay.py`, `character_pacer.py`, `sdf_morph.py`, `tte_runner.py`.
- `test_il8_gate_covers_widget_paths` — asserts `_OWNER_FILES` includes `widgets/output_panel.py`, `widgets/message_panel.py`, `widgets/renderers.py`, `widgets/plan_panel.py`.

---

## G-3 — Boilerplate comment cleanup in message_panel / renderers

### Problem
~12 sites in `widgets/message_panel.py` and `widgets/renderers.py` have copy-pasted comments matching the pattern `# <word> failed` (e.g. `# render failed`, `# parse failed`) over bare `except Exception: pass` where the word often has no relationship to the actual failure mode. Reader is actively misled.

### Fix
For each:
- If the comment is incorrect: rewrite to truthful description of what the swallow protects against.
- If the swallow is wrong: replace with `_log.exception(...)`.
- Prefer the second path unless there's a real best-effort justification.

### Tests (3)
The "boilerplate failure comment" pattern detected by the tests is the regex `r'#\s+\w+\s+failed\b'` applied to the `except` line or handler body lines. A handler with this pattern AND a bare `pass` body (no re-raise, no log call) is a violation UNLESS the preceding line carries `il-ex-1-exempt`.

- `test_message_panel_no_boilerplate_failure_comments` — AST scan of `widgets/message_panel.py`; fail if any handler body is bare-pass with a `r'#\s+\w+\s+failed\b'` comment and no `il-ex-1-exempt` on preceding line.
- `test_renderers_no_boilerplate_failure_comments` — same scan on `widgets/renderers.py`.
- `test_no_lying_comments_in_widgets` — broader scan over all `widgets/*.py`; same pattern.

---

## G-4 — Modules without `_log` get a logger

### Problem
CLAUDE.md rule: every module that can raise must have `import logging; _log = logging.getLogger(__name__)`. No module-level logger = no right to swallow exceptions. Several touched modules lack one.

### Fix
Add `import logging; _log = logging.getLogger(__name__)` at top of any module that the IL-8 gate flags for a swallow that intends to log but lacks a logger. Convention: name MUST be `_log`.

**Note on `app.py`:** `app.py` already declares `_log = logger` at line 180 (after `logger = logging.getLogger(__name__)`). No action needed for `app.py`; both `logger` and `_log` are valid there per the existing alias.

### Tests (2)
- `test_all_touched_modules_have_logger`
- `test_logger_name_convention` (allow `app.py` exemption explicitly).

---

## Files Changed

**Modified (test infrastructure):**
- `tests/tui/test_invariants.py` — extended `_OWNER_DIRS`/`_OWNER_FILES`, 10 new tests.

**Modified (source — silent-except fixes, ~25-40 files):**
- `hermes_cli/tui/widgets/message_panel.py`
- `hermes_cli/tui/widgets/renderers.py`
- Per-site: any file flagged by the IL-8 pre-sweep over the newly-added paths (see G-2 pre-sweep requirement). Exact list determined during G-1 sweep; each touched file appears in `git diff --stat`.

---

## Implementation order

1. G-1 — sweep first (so gate widening doesn't bury the existing failures).
2. G-4 — add loggers to modules that the sweep needed.
3. G-2 — widen the gate.
4. G-3 — cleanup boilerplate comments (gate-supported).

Run `pytest tests/tui/test_invariants.py` after each step; commit per step.

---

## Test file layout

```python
# tests/tui/test_invariants.py (modified — _OWNER_DIRS/_OWNER_FILES extended, 10 new tests added)
# Plus inline AST-scan tests for boilerplate comments + logger presence.
# Total: ~10 new tests; main test file is the existing invariants file.
```

---

## Success criteria

- `pytest tests/tui/test_invariants.py` green (continues green from Spec A's TB-1 fix).
- IL-8 gate path list covers all surfaces enumerated in G-2.
- No new silent-except across audit-touched surfaces.
- Per CLAUDE.md done-criterion: this spec closing leaves the tool-block convergence 14-day clock free to run.
