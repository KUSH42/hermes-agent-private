# Invariants — Lint Gates Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-27
**Branch base:** `feat/textual-migration`
**Addresses:** convergence-plan Step 2; retires finding classes H1, M1, M12, M14, M20, L6 + future drift in same classes
**Test file:** `tests/tui/test_invariants.py`
**Estimated tests:** 25

---

## Summary

Codify the documented invariants in `docs/concept.md` v3.6 as mechanical lint gates. Today, contract clauses like "no widget reads sibling privates" or "every elision earns a glyph" live only as prose; reviewers re-discover violations in every audit. This spec adds eight test classes that run on every PR touching the six owner paths (`tool_blocks/`, `tool_panel/`, `body_renderers/`, `services/tools.py`, `services/plan_sync.py`, `services/feedback.py`). Each gate retires one or more classes of audit finding permanently.

The gates are mechanical: AST walks, regex sweeps over module source, and resolver-state assertions. None require a mounted DOM or full app run. All tests live in a single file (`tests/tui/test_invariants.py`) and run in <2 seconds total.

This spec follows `docs/concept.md` § "How to use this document" — the redundant-signal table, microcopy contract, and channel rules are the source of truth; this spec encodes them as enforcement.

---

## IL-1 — Sibling-private cross-reads forbidden

### Problem

Concept §coupling table forbids widgets reading sibling privates. Today's audit found `tool_blocks/_header.py:366-368` reading `_panel._block._visible_count` and `_panel._block._all_plain` directly. Same class of violation has appeared in past PRs and re-appears whenever a refactor takes the easy path.

```python
# hermes_cli/tui/tool_blocks/_header.py:366
visible = self._panel._block._visible_count  # bypasses axis bus
```

### Fix

AST gate that walks every module under the six owner paths and rejects attribute chains matching `_panel._block.*` or `_block._header.*` (and the symmetric pair) outside the module that *composes* the inner widget. The gate also flags `hasattr(expr, ...)` and `getattr(expr, ...)` calls where `expr` is itself a forbidden chain — e.g. `hasattr(self._panel._block, "_visible_count")` is equivalent to reading the sibling private and must fail too.

**Ownership rule:** the owner of a widget's privates is the module whose class **composes** it — i.e. instantiates it as a child or holds the canonical `self._x = X(...)` reference. This is *not* the same as the module that lexically defines the class. `ToolBlock` (in `_block.py`) and `StreamingToolBlock` (in `_streaming.py`) both compose `ToolHeader`, so both may read `self._header._*`. `ToolHeader` (defined in `_header.py`) does **not** own `ToolBlock` privates and may not read `self._panel._block._*`.

Allowlist (explicit per-module table — AST inference of composition is not feasible because `super().__init__` delegation and parameter-receipt assignment hide the composition site):

| Allowed module | Allowed inner-widget privates |
|----------------|-------------------------------|
| `tool_blocks/_block.py` | `self._header._*` |
| `tool_blocks/_streaming.py` | `self._header._*` (inherits composition from `ToolBlock`) |
| `tool_panel/_core.py` | `self._block._*` (block stored from constructor parameter) |
| `tool_panel/_actions.py` | `self._block._*` (mixin of ToolPanel — composition scope inherited) |
| `tool_panel/_child.py` | `self._block._*` (subclass of ToolPanel — composition scope inherited) |

Add new rows here when a future widget legitimately composes another. Every other read of a sibling-private chain in the owner paths is a hard fail.

Additional exemption: `tests/` (test code wires fakes by reaching in).

Anywhere else: hard fail with `module:line` in the assertion message.

### Behavior table

| Site | Pattern | Allowed? |
|------|---------|----------|
| `_block.py` | `self._header._foo` | yes — composes ToolHeader |
| `_streaming.py` | `self._header._foo` | yes — composes ToolHeader |
| `_header.py` | `self._panel._block._x` | no — header does not compose block |
| Other module reading `block._header._y` | no | no |
| `tests/tui/*` | any | yes |

### Tests (4)

- `test_no_sibling_private_reads_in_owner_paths` — AST walk: zero violations across all six owner paths.
- `test_owner_module_self_reads_allowed` — meta-test: a synthetic AST sample inside `_block.py` reading `self._header._foo` is *not* flagged.
- `test_known_violation_caught` — meta-test: a synthetic AST sample matching the H1 site *is* flagged.
- `test_test_files_exempt` — meta-test: same pattern in `tests/tui/test_x.py` is not flagged.

---

## IL-2 — Raw hex outside SkinColors palette

### Problem

`body_renderers/_grammar.py:378` falls back to literal `"#E06C75"` when `colors.error` is unset. Concept §visual channel: every colour resolves through `SkinColors`. Raw hex anywhere else means a skin can't recolour that surface.

### Fix

Regex sweep: pattern `#[0-9A-Fa-f]{6}` across the six owner paths. Allowlist:

- `body_renderers/_grammar.py::SkinColors.default()` body (the canonical default palette).
- Dataclass field defaults inside the `@dataclass` `SkinColors` class body in `_grammar.py` (e.g. `error_dim: str = "#8B2020"`). These mirror CSS-var defaults and are part of the canonical palette.
- `body_renderers/_grammar.py::SkinColors._DEFAULT_*` module-level constants if any.
- Module-level fallback constants matching the name pattern `r"^_[A-Z][A-Z0-9_]*_FALLBACK$"` in any owner-path module (e.g. `_GUTTER_FALLBACK`, `_DIFF_ADD_FALLBACK`, `_DIFF_DEL_FALLBACK`, `_RUNNING_FALLBACK`, `_DIFF_ADD_FG_FALLBACK`, `_DIFF_DEL_FG_FALLBACK`). These are the established pattern for "value used when the skin variable is missing"; the canonical contract is enforced at skin-load time, not here.
- Lines containing a comment marker `# noqa: hex` (escape hatch). Two existing sites must adopt this marker as part of this spec's implementation: `body_renderers/_grammar.py:378` (`build_parse_failure` fallback), `body_renderers/shell.py:42` and `:53` (ShellRenderer fallbacks), `tool_blocks/_block.py:201,204` (bg dict `.get()` defaults — no existing `_DIFF_ADD_BG_FALLBACK`/`_DIFF_DEL_BG_FALLBACK` module constants today; either create them and use as `.get()` defaults, or annotate with `# noqa: hex`), `tool_panel/_footer.py:470,473` and `tool_panel/_actions.py:561,563` (CSS-lookup fallback hex). For each: either lift the literal to an `_*_FALLBACK` module constant, or annotate with `# noqa: hex` and a one-line justification.
- Hex appearing inside a Python comment on the source line (split each line at the first `#` and only sweep the code portion). This covers documentation hex examples like `accent: str  # hex, e.g. "#0178D4"` at `_grammar.py:111`.
- Test files.

**Prerequisite cleanup:** the seven sites listed above must be either constant-extracted or `# noqa: hex`-annotated as part of landing this gate. The gate must be green on first run after the cleanup.

Any other hit fails with file:line.

### Tests (3)

- `test_no_raw_hex_in_owner_paths` — sweep returns zero hits outside allowlist.
- `test_skin_default_palette_exempt` — meta: hits inside `SkinColors.default()` are not flagged.
- `test_noqa_hex_escape_hatch_works` — meta: a line with `# noqa: hex` is not flagged.

---

## IL-3 — Microcopy form for hint labels

### Problem

Concept §hint pipeline microcopy contract: bracket-key form `[c]opy`, lowercase letter inside brackets, no space after bracket, ≤14 chars total, hyphenated multi-word, verb-first lowercase. Audit found `[reset]` (capital R inside brackets after rename), `[C]opy` historical, and `more-rows` style hyphenation in non-action chips.

### Fix

Hints are stored in `_collect_hints` as `list[tuple[str, str]]` — `(key, label)`. The bracket form is assembled at render time by `_render_hints`; it never exists as a stored string. Gate the tuple components, not a synthesized form.

**3a — Hint tuple linter.** For every `(key, label)` entry returned by `_collect_hints`:
- Key matches `re.fullmatch(r"[a-zA-Z]|Esc|↵|Enter|F[0-9]+|[Ss]hift\+[A-Za-z]|\*", key)`. Real keys observed in `_actions.py`: `"E"`, `"T"`, `"D"`, `"shift+d"` — pattern accepts both case mixings.
- Label matches `re.fullmatch(r"[a-z][a-z0-9\-]*|as [a-z][a-z0-9\-]*", label)`. Single lowercase word OR the literal prefix `as ` followed by one lowercase word. The `as <kind>` form is the only sanctioned multi-word label, emitted by the kind-cycle hint at `_actions.py:843`. Any other multi-word form fails.
- `len(label) <= 14` (label only; brackets are render-time decoration).

**Test fixture.** `_collect_hints` is an instance method of `_ToolPanelActionsMixin`. It calls `self._is_error()`, `self._visible_footer_action_kinds()`, `self._get_omission_bar()`, and `self._lookup_view_state()` along the main path, and may call `self._result_paths_for_action()` (only reachable when `_result_summary_v4 is not None`) and `self._next_kind_label(...)` (only when set). Tests must invoke it on a `MagicMock(spec=_ToolPanelActionsMixin)` with the necessary attributes set and the called methods stubbed to safe defaults:

```python
obj = MagicMock(spec=_ToolPanelActionsMixin)
obj._view_state = None
obj._lookup_view_state = MagicMock(return_value=None)  # _lookup_view_state lives on _core.py:ToolPanel, not on the mixin spec — assign explicitly
obj._result_summary_v4 = None
obj._block = None
obj.collapsed = False
obj._is_error.return_value = False
obj._visible_footer_action_kinds.return_value = set()
obj._get_omission_bar.return_value = None
obj._result_paths_for_action.return_value = []
obj._next_kind_label = None  # mirrors `if _next_kind_label is not None:` guard at _actions.py:843
```

`SimpleNamespace` is insufficient — it does not auto-create method attributes, so `obj._is_error()` raises `AttributeError`. The test file's IL-3 section must define this fixture once and reuse across the four IL-3 tests.

Hard fail on first mismatch with key/label printed.

**3b — Inline string sweep.** Source-level regex over the six owner paths for any string literal matching `\[[A-Z]\][a-z]` (single uppercase letter inside brackets followed by lowercase) — the historical `[C]opy` / `[R]etry` shape. Forbidden in source. Multi-character bracket keys like `[Esc]`, `[F1]`, `[Shift+D]` do not match this pattern and are therefore unaffected. Status chips (`[DONE]`, `[ERR]`) are not hint labels and do not appear in `_collect_hints` output; they are also unaffected.

### Tests (4)

- `test_all_hint_keys_match_form` — every key in `_collect_hints` matches the key regex.
- `test_all_hint_labels_match_form` — every label matches the label regex and length ≤14.
- `test_no_capital_letter_in_brackets` — source sweep of owner paths, pattern `\[[A-Z]\][a-z]` returns zero hits.
- `test_no_label_leading_space_or_empty` — every label is non-empty and `not label.startswith(" ")`.

---

## IL-4 — Per-tier chip count caps

### Problem

Concept §perception budgets H1: HERO ≤7, DEFAULT ≤5, COMPACT ≤3, TRACE ≤2. Drop-order should fire on chip-count overflow even at low width pressure. Today this is documented but unenforced — a future refactor could ship a 9-chip HERO.

### Fix

`trim_tail_for_tier` trims by `tail_budget` (cell width), not by chip count. The per-tier *count* caps in concept §perception budgets (HERO ≤7, DEFAULT ≤5, COMPACT ≤3, TRACE ≤2) are design budgets enforced by careful caller-side segment construction in `_header.py`, not by a single helper. TRACE in particular short-circuits inside `trim_tail_for_tier` and returns the input list unmodified.

The gate therefore tests a derived invariant: **given a `tail_budget` tight enough that only N segments fit, the helper returns the N highest-priority segments and drops the rest.** This locks the drop-order behaviour against regression and indirectly enforces the count caps via the budgets actually produced by the resolver per tier.

Drive `trim_tail_for_tier(tail_segments=<12 named chips with known widths and priorities>, tail_budget=<computed>, tier=<T>)` for HERO, DEFAULT, COMPACT. Pick `tail_budget` per tier by summing the cell widths of the N highest-priority chips for that tier (HERO N=7, DEFAULT N=5, COMPACT N=3). Assert `len(result) == N` and the returned segments are the highest-priority N. No production code changes; no widget mount.

TRACE is excluded — `trim_tail_for_tier` does not enforce a TRACE cap; the cap is enforced upstream by the caller restricting the candidate list before calling. Testing TRACE here would test a behaviour the helper does not implement. Cover TRACE separately in a `_header.py`-level test if needed.

### Tests (3)

- `test_hero_drop_order_under_tight_budget` — at HERO with budget = sum of top-7 widths, exactly the top-7 by priority survive.
- `test_default_drop_order_under_tight_budget` — DEFAULT, top-5 survive.
- `test_compact_drop_order_under_tight_budget` — COMPACT, top-3 survive.

---

## IL-5 — Status chip casing (consolidate existing)

### Problem

Concept §microcopy rule 5: status chips uppercase short forms (`DONE`, `ERR`, `CANCEL`, `STREAMING`). Existing tests in `test_microcopy_and_confidence.py::TestStatusChipCasing` cover three constants. Spec adds `DONE`, `ERR`, `STREAMING` and consolidates so future status additions land in one place.

### Fix

All module-level names matching `_CHIP_*` in `tool_blocks/_header.py` are in scope (currently `_CHIP_STARTING`, `_CHIP_FINALIZING`, `_CHIP_DONE`, `_CHIP_ERR`, `_CHIP_CANCELLED`, `_CHIP_STREAMING`). Test against the constants discovered by introspection, not the inline strings, so future status additions are caught automatically when added to the `_CHIP_*` set.

**Migration:** delete `TestStatusChipCasing` from `tests/tui/test_microcopy_and_confidence.py` as part of this implementation. IL-5 in `test_invariants.py` becomes the authoritative test for all `_CHIP_*` constants; duplicating coverage in two files invites drift.

### Tests (2)

- `test_all_status_chips_uppercase` — every module-level name matching `_CHIP_*` in `_header.py` has a value matching `re.fullmatch(r"…?[A-Z0-9+]+", value)` (all-uppercase with optional leading ellipsis).
- `test_no_sentence_case_status_in_owner_paths` — sweep: forbidden literals `"Done"`, `"Error"`, `"Cancelled"`, `"Streaming"` (sentence case) inside `_header.py` and `_streaming.py`.

---

## IL-6 — Renderer purity (no view-state or app reads in render)

### Problem

Concept §renderer purity rules 2: a renderer does not read `view_state` directly, does not query the app, does not touch sibling widgets. All inputs arrive as kwargs. Today nothing enforces it; a future renderer could read `self._app.tool_view.phase` and break re-invocation contract.

### Fix

AST walk over every `BodyRenderer` subclass in `body_renderers/`. Inside any method named `render`, `build`, or `build_widget`, reject attribute access matching:

- `view_state.*`
- `self.app.*` (the live Textual widget property — implies widget-lifecycle coupling).
- `self._panel.*`
- `self._block.*`

Allow:
- `self.colors`, `self._payload`, `self._kwargs`, kwarg parameters.
- `self._app.*` — the renderer's stored app reference from construction is the established pattern for reading config/thresholds at render time (e.g. `JsonRenderer.build()` reads `_get_collapse_threshold(self._app)`). Exempt from this gate. Note: `self._app` (private, stored at init) is allowed; `self.app` (Textual widget property) is not.

### Tests (3)

- `test_renderers_no_view_state_reads` — AST sweep across `body_renderers/*.py`, every `render` / `build` / `build_widget` method on a `BodyRenderer` subclass is clean. Non-`BodyRenderer` widgets defined in the same directory (e.g. `BodyFooter(Static)`, `_HunkHeader`) are out of scope — concept.md renderer-purity rule applies to renderers only.
- `test_renderers_no_app_reads` — same scope, same AST sweep, for `self.app.*` chains.
- `test_renderer_purity_meta` — synthetic violation in a fixture file flagged correctly.

---

## IL-7 — `set_axis` ordering: hint clear before state write

### Problem

Concept §"Note on streaming KIND hint" (SLR-3) and the `_set_view_state` implementation contract: when a single transition both clears `streaming_kind_hint` and writes a new `state`, the hint clear must be applied **first** so that any subscriber observing the `state` axis sees a consistent snapshot (`hint=None` paired with `state=new`). State-first ordering would briefly expose `state=new` paired with stale `hint`. The current code in `services/tools.py:228–229` is correctly hint-first; this gate locks that ordering against regressions.

### Fix

Code-pattern sweep on `services/tools.py` and `services/plan_sync.py`: locate every function that writes both a `state` transition and a `streaming_kind_hint` clear via `set_axis` / `_set_view_state`. Assert the hint clear's line number appears **before** the state write within the function body.

This is a structural test, not a runtime test — runtime would require fixture infrastructure beyond the spec budget.

### Tests (3)

- `test_hint_clear_before_state_write_in_set_view_state` — in `services/tools.py::_set_view_state`, the `streaming_kind_hint` clear line < the `state` write line.
- `test_plan_sync_axis_ordering` — sweep `services/plan_sync.py` for any function that issues both writes; assert hint-clear-first ordering. If no such function exists today, the test is a structural placeholder that asserts the absence (so a future regression introducing a state-first write fails the gate).
- `test_meta_inverse_ordering_caught` — synthetic source fed to the helper with state-write-first is flagged.

---

## IL-8 — Tighten empty-except ban

### Problem

Project rule (`.claude/CLAUDE.md`) requires every `except` to re-raise, log with `exc_info`, or carry an explicit comment. Existing audit caught 58 violations and fixed them (Mech Sweep A). Without enforcement, regressions creep back.

### Fix

AST walk over the six owner paths, correlated with raw source for comment detection (Python AST strips comments — implementation must read the file lines and correlate with `node.lineno`). For every `ExceptHandler`, require one of:

- The body re-raises (`raise` or `raise ... from`).
- The body calls `_log.exception` / `_log.error(..., exc_info=...)` / `_log.warning(..., exc_info=...)`.
- An explicit justification comment is present, matching `# .*\b(expected|safe|noqa: bare-except)\b`. Acceptable locations:
  - The line immediately preceding the `except` keyword.
  - A trailing inline comment on any statement inside the handler body (e.g. `pass  # already gone — safe`). The dominant existing pattern in `services/tools.py` is the inline form on a `pass` statement.
- The handler catches a **narrow application-defined exception type** (not `Exception` or `BaseException` or bare `except:`) on the module-level allowlist `{NoMatches, ChannelUnmountedError}` — bare `pass` with no comment is accepted because the type itself documents the swallow. This mirrors the project CLAUDE.md carve-out for narrow-type swallows. Broad-exception handlers always require one of the first three conditions.

**Prerequisite cleanup.** The gate must be green on first run. An AST scan of the six owner paths returns approximately **78 bare `except Exception: pass` handlers** with no justification comment matching the gate's regex. Enumerated illustrative sites (not exhaustive):
- `tool_blocks/_block.py:202` — `except Exception: pass` in `_diff_bg_colors`.
- `services/feedback.py` lines 93, 242, 326, 408, 434, 461, 466, 493, 499, 538, 568, 592.

The implementer must (1) land the IL-8 gate as a *failing* test, (2) run it to produce the canonical offender list, (3) sweep each site adding `# safe` / `# expected` justification, narrow-type rewrite, or `_log.debug(..., exc_info=True)` per the project exception-handling rule, then (4) re-run and confirm zero offenders before merging. The gate itself is the canonical cleanup checklist; do not pre-enumerate all 78.

Hard fail with `module:line` listing every offender. Comment detection is correlated with `ExceptHandler.lineno` and the line numbers of the handler body's statements — the regex is only applied to lines within the handler's source span (and the line immediately preceding the `except` keyword), never file-wide. Comments elsewhere in the file that happen to mention "expected" or "safe" are not considered.

Module-level requirement: any module containing an `except` clause must `import logging` and define `_log = logging.getLogger(__name__)`.

### Tests (3)

- `test_no_silent_swallows_in_owner_paths` — AST sweep: every except handler satisfies one of the three conditions.
- `test_modules_with_except_have_logger` — every module with at least one except has `_log` defined.
- `test_meta_silent_swallow_caught` — synthetic source with `except Exception: pass` is flagged; same with comment-justification is not.

---

## Implementation order

1. **IL-1, IL-6, IL-8** first — these are pure AST walks; share a single AST helper. Land them together because the fixture infrastructure is shared.
2. **IL-2, IL-3, IL-5** next — regex sweeps over module source; share a `_src(path)` helper already present in `test_microcopy_and_confidence.py`.
3. **IL-4** third — calls `trim_tail_for_tier` directly with synthetic segments + computed budgets; no production code change.
4. **IL-7** last — pattern sweep on `services/tools.py`; depends on the structural test helpers from IL-1/IL-6.

CI wiring is the final step: add `tests/tui/test_invariants.py` to the targeted-test list in `.claude/CLAUDE.md` for every owner path.

---

## Test file layout

```python
# tests/tui/test_invariants.py
"""Mechanical lint gates encoding docs/concept.md v3.6 invariants."""

# Shared helpers
def _src(path): ...
def _walk_owner_paths(): ...
def _ast_walk(path): ...

class TestIL1SiblingPrivateReads: ...      # 4 tests
class TestIL2RawHex: ...                   # 3 tests
class TestIL3MicrocopyForm: ...            # 4 tests
class TestIL4ChipCountCaps: ...            # 3 tests
class TestIL5StatusChipCasing: ...         # 2 tests
class TestIL6RendererPurity: ...           # 3 tests
class TestIL7SetAxisOrdering: ...          # 3 tests
class TestIL8ExceptHandling: ...           # 3 tests
# Total: 25 tests
```

All tests use file-system reads + Python AST module + regex. No `App.run_test()`, no widget mounts, no fixtures from `conftest.py` beyond standard pytest. Target run-time: <2 seconds total.

---

## Out of scope

- **`set_axis` runtime ordering tests** beyond pattern sweep. Runtime ordering belongs to the axis-bus sweep spec (Step 3A) which has the fixture infrastructure to drive real transitions.
- **Lint enforcement on `tests/`.** Test code is exempt from all gates; it intentionally violates encapsulation.
- **Skin contract gates beyond raw hex.** Skin role-completeness is already enforced at skin-load time per the SC spec; not duplicated here.
- **Concurrency/lock-coverage gates.** That is structurally hard to enforce by AST and belongs to the lifecycle hygiene spec (Step 3B) which adds runtime concurrency tests.

---

## Acceptance

This spec is IMPLEMENTED when:

1. `tests/tui/test_invariants.py` exists with all 25 tests passing.
2. `tests/tui/test_invariants.py` is appended to the targeted test lists in `.claude/CLAUDE.md` under each of the six owner paths (the project already maintains per-path targeted-test mappings under "## Testing"; this spec extends each entry to include the invariants file). Reviewers running targeted suites for any owner-path change therefore exercise the gate automatically.
3. The audit findings H1, M1, M12, M14, M20, L6 are closed (the lint gate is the regression test).
4. Spec header updated to `Status: IMPLEMENTED` with merge commit reference.
5. Memory entry added under "Invariant Lint Gates" with file pointer + commit.
