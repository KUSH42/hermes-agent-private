# TUI Spec 38 — V6 Cleanup: RED gates, gate scope widening, orphan helper triage

**Date:** 2026-05-15
**Status:** APPROVED (rev. 6 — closes pass-6 R6.1–R6.2; six review passes converged, 0 HIGH/0 MED remaining)
**Branch base:** `feat/textual-migration` (current HEAD: `b7916eaaa`)
**Parent audit:** `/home/xush/.hermes/audit-v6-2026-05-15/` (six slice files)
**Reviewer findings (rev. 2):** R2.1 (no dead-axis registry — reframed B4), R2.2 (SKN6-4 fix corrected — readers already OK, only `set_reduced_motion` needs to write `app._reduced_motion`), R2.3 (A1 must re-add dataclass field + `_AXIS_FIELDS` + `AxisName` Literal + invert TB5-7 tests), R2.4 (C1/C2 wiring targets verified), R2.5–R2.13 (history-import count, osc52.write test usage, exempt placement, CI mechanism, canonical name, test scope, count drift, numbering)
**Severity:** HIGH on bucket A (gates RED at HEAD); MED on B/C; HIGH on the procedural-fix enforcement
**Estimated tests:** ~16

---

## Why this spec exists

V5 (specs 32–37) shipped 84 line-item fixes plus ten new invariant gates. Each spec ran its own targeted test file before merge; **none ran `tests/tui/test_invariants.py`**. Result: six gates are RED on `feat/textual-migration` HEAD today. The v6 audit also surfaced scope holes in the new gates and a handful of helpers/messages added with zero callers.

This spec is procedural cleanup — close the gates, widen them, retire the orphans, and install a CI gate so a v7 wave of "gate landed, callers not migrated" doesn't recur.

**Scope statement (revised per R7):** the spec covers gate hygiene and the minimum caller migrations needed for the widened gates to pass. Where a widening incidentally closes a user-visible bug (B7 case sensitivity), the spec takes credit for it. Where a widening *depends on* a separate logic fix (B6 → SKN6-4), the dependency is pulled into this spec. The rest of the v6 logic bugs remain out of scope for Spec 39+.

---

## Procedural fix (R8 + R14) — enforcement, not documentation

The reason all six v5 specs slipped RED gates through merge: their pre-merge protocol said "run the spec's targeted test file" and stopped there. A documentation note in CLAUDE.md or testing-patterns won't change that — every v5 spec author already knew running more tests was *possible*; the protocol let them skip it.

**Required enforcement mechanism (R2.8 — CI verified to exist):**

The repo has `.github/workflows/` with `lint.yml` and other jobs. CI exists. Per R2.8, opt-in client-side hooks are bypassable (`git push --no-verify`, fresh clones without hook installation, agents that skip hook setup) — that's the same failure mode that produced the v5 slip. **Primary mechanism is CI (Option B); pre-push hook is a convenience fallback, not the contract.**

- **Option B (primary):** add a CI step in `.github/workflows/lint.yml` (or a new dedicated workflow file `.github/workflows/tui-invariants.yml`) that runs `python -m pytest tests/tui/test_invariants.py tests/tui/test_hygiene_v.py tests/tui/test_is_mounted_sweep.py -q --no-header` on every PR and pushes to `feat/textual-migration` and `main`. Configure required-status-check on the protected branches so merge is blocked on RED. The exact file/edit is left to the implementer because workflow conventions vary across the repo — read the existing `lint.yml` first.
- **Option A (fallback):** a `.git/hooks/pre-push` script with the same command, plus `scripts/install-tui-pre-push.sh`. Ship this alongside Option B for fast local feedback, but do not rely on it as the enforcement contract.

**Additional rule:** `CLAUDE.md` adds two lines: "TUI specs must verify `tests/tui/test_invariants.py` is green before merge" and "do not bypass CI invariant checks or local pre-push hooks (no `--no-verify`, no force-merge over RED CI)".

**Additional rule (cites `feedback_hygiene_pass_silent_deletions.md`):** every hygiene/gate-widening spec must list every site the widened gate newly flags **and either migrate or `il-*-exempt`-tag all of them in the same commit**. Add this to the testing-patterns skill alongside the hook reference.

---

## Bucket A — Close the 6 RED gates (14 production sites)

### A1 [HIGH] IL7 set-axis ordering — full-delete `streaming_kind_hint` (R3.1 decision)

**Gate:** `TestIL7SetAxisOrdering::test_hint_clear_before_state_write_in_set_view_state` (body at `tests/tui/test_invariants.py:832-850`).

**Why this decision (R3.1):** rev. 1 and rev. 2 tried to "restore" the axis to satisfy IL7, but pass-3 surfaced a three-gate conflict: IL7 demands the clear call, ILDEAD-AXIS-1 (`tests/tui/test_tool_blocks_v.py:636-687`) demands ≥1 **non-None** writer per `_AXIS_FIELDS` entry, and TB5-7 tests demand the field is absent. There is no non-None writer anywhere in the tree today — verified via grep:
- `tool_blocks/_streaming.py:432` reads `getattr(view, "streaming_kind_hint", None)`
- `tool_blocks/_header.py:169,240,251,252,259,260,274,275,414,416,550,552` reads/watches `self._streaming_kind_hint`
- `body_renderers/{base,code,diff,json}.py` define a `streaming_kind_hint` classmethod that *would* classify first chunks — but nothing ever calls it through `set_axis`.

The streaming-kind icon/label feature has been silently dead since the writer was removed (commit unknown, predates TB5-7). TB5-7 finished half the job. **Spec 38 finishes the other half: full delete.** Restoring the feature is a logic task for Spec 39+ if/when the product team wants the streaming-kind icon back.

**Production edits (4 files; verified rev. 4):**

1. **`tool_blocks/_header.py`** (read L165-300 in full before editing — named lines are guidance, not guarantees):
   - L169: delete `self._streaming_kind_hint: "Any | None" = None` from `__init__`.
   - L214-237: delete the SLR-3 comment AT L214, the two class constants `_KIND_HINT_ICON = {}` and `_KIND_HINT_LABEL = {}` at L215-216, AND the entire `@classmethod _build_kind_hint_maps` at L218-237. Verified rev. 4: zero production callers post-step-2.
   - L239-242 `attach_stream_axis_watcher`: keep the method body; **only** edit the L240 docstring (per R4.4 — `_on_axis_change` handles 4 axes, the method name is historical) to: `"""Register this header as an axis watcher on view (kind, state, user_kind_override)."""`
   - L244-283 `_on_axis_change` handles `user_kind_override`, `streaming_kind_hint`, `kind`, `state`. Delete only the hint-related parts:
     - L251-255: delete the entire `if axis == "streaming_kind_hint": ...` branch.
     - L259-262: in the `kind` branch, delete the `if self._streaming_kind_hint is not None: ...` block. If the `kind` branch becomes empty, delete the whole branch.
     - L274-277: in the `state` branch, delete the `and self._streaming_kind_hint is not None: self._streaming_kind_hint = None; if self.is_attached: self.refresh()` clause. The outer `if new in (COMPLETING, DONE, ERROR, CANCELLED)` block remains only if other clauses use it. The ERROR-arrives `_refresh_remediation_hint` integration at L278-283 is unaffected.
   - L414-416: delete the `_hint_icon` resolution block conditional on `_streaming_kind_hint`. If `_hint_icon` is used downstream, rebind as `_hint_icon = None`.
   - L550-552: delete the equivalent `_hint_label` block. Same rebinding rule.
   - Final pass: `grep _streaming_kind_hint` in this file; zero hits expected.

2. **`tool_blocks/_streaming.py:427-442`** — rewrite `_best_kind_icon` (per R4.3):
   - Delete L428-438 inclusive (parent-walk + `hint` read at L432 + `if hint is not None: ToolHeader._build_kind_hint_maps(); glyph = ... return glyph` block).
   - Keep L439-442 as the entire new function body:
     ```python
     def _best_kind_icon(self) -> str:
         header_icon = getattr(self._header, "_tool_icon", "") or ""
         if header_icon:
             return header_icon
         return "▸"  # il-glyph-exempt: pre-DSR literal
     ```
   - Grep `streaming_kind_hint` in this file; zero hits expected.

3. **`body_renderers/{base,code,diff,json}.py`** — delete the `streaming_kind_hint(cls, first_chunk: str) -> "ResultKind | None":` classmethods at the four sites named in the audit. Verified zero production callers; only test coverage at `test_streaming_legibility_rhythm.py:323-361` (retired in step 6).

4. **`services/tools.py`** — consolidate the three orphan TB5-7 comments (per R4.5: this is comment consolidation, not "as-is"):
   - L97: delete the `# TB5-7: ...` comment above `_AXIS_FIELDS`.
   - L133: delete the second TB5-7 comment inside `ToolCallViewState`.
   - L274: replace with `# A1 (Spec 38): streaming_kind_hint axis fully removed across production; see Spec 38 §A1.`
   - Apply L97 + L133 deletions as one edit so line numbers don't drift.
   - No functional change.

**Test changes (13 files; per R4.2 enumeration):**

5. **`tests/tui/test_invariants.py:813-896`** — broader cleanup (per R5.2):
   - L832-850 `test_hint_clear_before_state_write_in_set_view_state`: replace body with `pytest.skip("Spec 38 A1: streaming_kind_hint axis fully removed; IL7 ordering invariant no longer applicable")`.
   - L813-829 `_il7_axis_call_lines` helper: strip `"streaming_kind_hint"` from the docstring (L813) and the dict initializer (L817). Helper now returns `{"state": [...]}` only.
   - L852-874 `test_plan_sync_axis_ordering`: simplify the body — the loop at L862-873 checks for both axes present; with the hint axis gone, the test reduces to a placeholder (`pytest.skip(...)`) or trivially passes for any function that writes only `state`. Pick the skip path — the test was specifically about hint+state ordering, which no longer applies.
   - L877-896 (synthetic-source fixture in `test_meta_inverse_ordering_caught` or similar): strip the `set_axis(view, 'streaming_kind_hint', None)` literal at L882, the `{"streaming_kind_hint": [], "state": []}` dict at L886, and any downstream assertions on `out["streaming_kind_hint"]` at L896. If the test loses its point entirely (the meta-test exists specifically to verify the helper catches reversed ordering), skip the whole test method.
   - Final check: `grep streaming_kind_hint tests/tui/test_invariants.py` returns zero hits post-edit.

6. **`tests/tui/test_streaming_legibility_rhythm.py:326-575+`** — delete **two** test classes (per R5.1):
   - `TestStreamingKindHintRenderers` (L326-371): SLR-3 classmethod tests. Step 3 deletes the classmethods.
   - `TestStreamingKindHintWiring` (L374 through end of class — verify boundary during implementation): 8+ wiring tests at L418, L439, L449-454, L477-481, L491, L500-517, L525-575 exercising `set_axis(view, "streaming_kind_hint", ...)`, header `_streaming_kind_hint`, `_KIND_HINT_ICON`, and `patch.object(JsonRenderer, "streaming_kind_hint", ...)`. All of these break post-A1; delete the class.
   - Verify: `grep -c streaming_kind_hint tests/tui/test_streaming_legibility_rhythm.py` returns 0 post-edit.

7. **`tests/tui/test_design_registry.py:254-286`** — delete the `_KIND_HINT_ICON`/`_KIND_HINT_LABEL` map-population tests (fixture L254-257 + assertions L260-286). If the entire class is dedicated to these maps, delete the class.

8. **`tests/tui/test_concept_drift_fix.py:685-709`** — delete `test_best_kind_icon_resolves_streaming_kind_hint_via_parent_walk`.

9. **`tests/tui/test_streaming_skeleton.py:155,169,176,183,190-191,224,246-247,295`** — per-line breakdown (per R5.4):
   - L295 `def test_skeleton_uses_streaming_kind_hint_icon(self):` — delete the entire method (walk from `def` to next `def` or class boundary).
   - L155-191: likely 3 dedicated tests asserting `_streaming_kind_hint` lifecycle (verify by reading method boundaries). Delete each in full.
   - L224, L246-247: assignments inside larger tests — strip the lines; verify the surrounding test still has meaningful assertions.
   - Final check: `grep -c streaming_kind_hint tests/tui/test_streaming_skeleton.py` returns 0.

10. **`tests/tui/test_focus_and_settled.py:52`** — delete `h._streaming_kind_hint = None`. Verify surrounding test still has meaningful assertions.

11. **`tests/tui/test_axis_bus_sweep.py:26,44,46,60-72`** — remove `streaming_kind_hint=None` kwarg from `_make_view` helper L26 and all call sites; delete the axis-bus-dispatch tests at L44-72.

12. **`tests/tui/test_tool_block_med_cleanup.py:127-182,443`** — two edits (per R5.3):
   - L127-182: delete the TBM-3 test class (vacuous gate against non-existent helper).
   - L443: a changelog-needle test asserts the string `"_clear_streaming_kind_hint helper"` exists in `_CONCEPT_PATH` (a concept doc). Two edits in the same commit (per R6.2): (1) delete the needle entry from the loop at `test_tool_block_med_cleanup.py:443`, AND (2) delete the corresponding `_clear_streaming_kind_hint helper;` bullet at `docs/concept.md:1046`. Spec 38 A1 supersedes the helper; the doc bullet is historical drift.

13. **`tests/tui/test_tool_blocks_v.py:311-330`** — TB5-7 tests assert `streaming_kind_hint` is NOT in `_AXIS_FIELDS` / `ToolCallViewState`. **Keep unchanged.** Update class docstring to cite "TB5-7 + Spec 38 A1: axis fully removed (production reads also deleted)".

14. **`tests/tui/test_tool_block_visual.py:267`** — delete `h._streaming_kind_hint = ResultKind.JSON` assignment. If the test specifically asserts the hint-derived glyph, retire the test.

15. **`tests/tui/test_ux_audit_e_error_edge.py:53`** — remove `_streaming_kind_hint=None` kwarg from view-state constructor.

16. **`tests/tui/test_err_cell_rule.py:171,234-239`** — delete `test_err_overrides_streaming_kind_hint` (L234-239) and the standalone `h._streaming_kind_hint = None` at L171 if standalone (else strip the line).

17. **`tests/tui/test_header_tail_spec_a.py:44`** — remove `_streaming_kind_hint=None` kwarg from view-state constructor.

After these 17 edits: IL7 skipped, ILDEAD-AXIS-1 silent (the field is not in `_AXIS_FIELDS`), TB5-7 tests still green, every test reference resolved. Three RED gates reconciled; zero new test failures expected.

**Test-count sanity:** the 13 test-file edits are deletions/skips, not new positive tests. They are NOT counted in the §Tests new-tests budget below.

**No dead-axis registry exists** (per R2.1): `_AXIS_FIELDS` itself is the closure mechanism. B4 below adds a reader-closure check on a small historical-name set.

### A2 [HIGH] IL-motion-1 — direct `reduced-motion` reads (3 sites)

**Test:** `TestILMotion1::test_il_motion_1_no_direct_reduced_motion_checks`
**Sites:** `write_file_block.py:98`, `execute_code_block.py:147`, `execute_code_block.py:224`
**Fix:** route through `should_animate_widget(self)` (the SPEC-MOT-CONSUMERS chokepoint). No new helper.

### A3 [HIGH] ILGLYPH-1 — literal arrow in `app.py:1364` (1 site)

**Test:** `TestIlGlyph1NoLiteralGlyphs::test_il_glyph_1_no_literal_glyphs`
**Site:** `app.py:1364` — `→` inside `logger.warning("OSC 52 payload truncated: %d bytes → %d ...")`.
**Fix (per R2.7):** the gate (`tests/tui/test_invariants.py:5524-5526`) reads the line containing the `Constant` node and checks `if "il-glyph-exempt" not in line`. That is the **same** line as the glyph, not the preceding line — verified rev. 2. So the exempt tag must be appended as an inline comment on the line where `→` appears (the format-string line, `app.py:1364`), e.g.:

```python
"OSC 52 payload truncated: %d bytes → %d (terminal base64 cap)",  # il-glyph-exempt: log.warning, dev-facing — not a UI literal
```

Reason text mandatory. Verify via re-run of the gate before commit.

### A4 [HIGH] ARC2-3 cross-subpackage private imports (3 sites) — revised per R2

**Test:** `TestNoCrossPackagePrivateImports::test_no_private_cross_pkg_imports`
**Sites flagged:**
- `overlays/config.py:43` → `hermes_cli.tui.input._draft_stash_mixin import _DraftStashMixin`
- `services/keys.py:38` → `hermes_cli.tui.input._history import _normalize_slash_key`
- `widgets/anim_config_panel.py:45` → `hermes_cli.tui.input._draft_stash_mixin import _DraftStashMixin`

**R2 import surface enumeration (verified via grep):**
- `_DraftStashMixin` defined in `input/_draft_stash_mixin.py:13`. Imported externally from 3 sites above. **No internal `input/` imports of it** — the file only defines it.
- `_normalize_slash_key` defined in `input/_history.py:14`. **4 call lines / 5 occurrences** in the same file (line 207 has two calls in a dict comprehension; lines 186, 386, 398 each have one). External callers: only `services/keys.py:38`.

**Decision (per R2):** **Option B — move to a neutral top-level module.** The ARC2-3 gate skips violations when `imported_subpkg is None`; a top-level module (`hermes_cli/tui/_composer_shared.py`) has no subpackage, so the gate is silent without any name change. This avoids the rename churn Option A would require and keeps the leading-underscore convention honest (these *are* internal symbols, just shared across subpackages).

**Migration steps:**
1. Create `hermes_cli/tui/_composer_shared.py`. Move the `_DraftStashMixin` class body verbatim from `input/_draft_stash_mixin.py`. Move the `_normalize_slash_key` function body verbatim from `input/_history.py:14` (keep the rest of `_history.py` intact).
2. Delete `input/_draft_stash_mixin.py` (one-symbol file, no callers after migration).
3. In `input/_history.py`: delete the `def _normalize_slash_key` body at line 14, and add `from hermes_cli.tui._composer_shared import _normalize_slash_key` at the **top of the module** (alongside other top-level imports). The 5 internal call occurrences (4 lines: 186, 207×2, 386, 398) need no change since the name is rebound via import — verify by grep after the edit. The re-import is gate-safe per ARC2-3's `imported_subpkg is None` skip clause (the importer is `input/`, the imported module is top-level `_composer_shared`).
4. Update the 3 external importers:
   - `overlays/config.py:43` → `from hermes_cli.tui._composer_shared import _DraftStashMixin`
   - `services/keys.py:38` → `from hermes_cli.tui._composer_shared import _normalize_slash_key`
   - `widgets/anim_config_panel.py:45` → `from hermes_cli.tui._composer_shared import _DraftStashMixin`

**Files touched:** 6 (`_composer_shared.py` new; `_draft_stash_mixin.py` deleted; `_history.py`, `overlays/config.py`, `services/keys.py`, `widgets/anim_config_panel.py` edited).

### A5 [HIGH] ILEX-3 — worker bodies missing top-level try (4 sites) — clarified per R4

**Test:** `TestILEX3Gate::test_ilex3_runs_against_real_codebase_and_passes`
**Sites:**
- `app.py:1102` — lambda passed to `run_worker(..., thread=True)`
- `overlays/config.py:431` — lambda passed to `run_worker(..., thread=True)`
- `response_flow.py:2179` — `_render_worker`
- `sdf_morph.py:286` — `_bake_worker`

**Gate-detection contract (R4 verification):** the `_worker_bodies()` helper at `tests/tui/test_invariants.py:3561` calls `_iter_run_worker_callees` which resolves `run_worker(...)`'s first positional argument as `ast.Lambda` (yields verbatim), `ast.Attribute`, or `ast.Name` (resolved via a module-level `fn_by_name` FunctionDef map at `:3532–3535`). **Lifting a lambda to a named local function is therefore safe** — the gate finds the lifted function via the Name/FunctionDef path. Lifting to a method (`self._method`) also resolves via Attribute. The only gate-bypass risk is passing a closure-captured local variable bound to a Lambda/FunctionDef — avoid that pattern.

**Fix:** wrap each worker body in `try: ... except Exception: _log.exception("worker body crashed: <name>")`. For the two lambda sites, lift to a named inner function defined immediately above the `run_worker(...)` call:

```python
def _provider_models_worker():
    try:
        return self._fetch_provider_models(_p, _m)
    except Exception:
        _log.exception("worker body crashed: _provider_models_worker")
        return None
self.run_worker(_provider_models_worker, name=worker_name, thread=True)
```

**Logger naming (R3):** use the module-level logger symbol that already exists in each file. Per `feedback_bare_thread_closure_testing.md`: `app.py` uses `logger`; `overlays/config.py`, `response_flow.py`, `sdf_morph.py` use `_log` (verify per file before editing). Do **not** introduce a new logger. After the fix, add a one-line comment on the wrap site: `# il-ex3: <logger-name> per existing module convention` so a future contributor can't accidentally mix the names.

### A6 [HIGH] ILCFT-1 — bare `call_from_thread` (3 sites)

**Test:** `TestILCFT1Gate::test_no_bare_call_from_thread_anywhere`
**Sites:** `response_flow.py:2190`, `:2199`, `:2204` — all inside `_render_worker`.
**Fix:** replace each with `safe_call_from_thread(self.app, ...)` per the Spec 15 helper. Same migration story as A5 — Spec 37 widened the gate, didn't migrate callers.

---

## Bucket B — Widen v5 gates per audit scope-hole findings

**Pre-flight requirement (per R5):** for B6, B8, B9, B10, the implementer must run the widened gate as a one-shot scan **before writing the migration**, count the violations, and update the spec with the actual count. If the count exceeds the enumerated set by more than 2 sites, split into a sub-spec rather than bundling. The numbers below are best estimates from the v6 audit; treat them as upper bounds, not contracts.

### B1 — **DELETED** (per R1)

Original B1 claimed ILGLYPH-1 was scoped to `tool_result_parse.py` only. Verification of `tests/tui/test_invariants.py:5471–5547` shows `TestIlGlyph1NoLiteralGlyphs._scan` already walks the entire `tui/` tree via `os.walk(root)`. The audit finding (STR6-12) was wrong about scope. A separate gate `TestILGLYPH1` at line 5788 covers a *different* invariant ({GLYPH_*} f-string placeholders in `tool_result_parse.py`); that one is appropriately scoped. **No code change. Audit note: update v6 streaming.md to retract STR6-12.**

### B2 [HIGH] ILSTREAM-2 scope — cover all commit chokepoints

**Source:** v6 STR6-10/11.
**Current behaviour:** gate inspects only methods named `_commit_to_log*` and only `.append(...)` mutations. Misses `_apply_write_to_log`, `write_inline`, and the `_rewrite_inline` path.
**Fix:** broaden method-name predicate to `{"_commit_to_log", "_commit_to_log_inline", "_commit_with_ring", "write_inline", "_apply_write_to_log", "_rewrite_inline"}` and broaden the mutation pattern to any assignment touching `_log_texts` / `_source_ops` / the ring deque. Migrate any newly-flagged sites in the same commit (verify zero before merge).

### B3 [MED] ILCYCLE-1 scope — include ResultKind cycle definitions

**Source:** v6 TB6-2.
**Fix:** widen the gate to also walk `_build_cycle_kinds` and `_next_kind_label`. Currently only inspects `RendererKind.*` literals.

### B4 [MED] ILDEAD-AXIS-1 — add reader-closure check (R3.2 reframe)

**Source:** v6 TB6-3.
**Verified rev. 3 against `tests/tui/test_tool_blocks_v.py:636-687`:** ILDEAD-AXIS-1 currently enforces only **the live-axis side** — every entry in `_AXIS_FIELDS` must have ≥1 non-None writer. It does **not** check the opposite direction (no read/write of attribute names that are NOT in `_AXIS_FIELDS`). The runtime `__setattr__` guard at `services/tools.py:144-159` handles strict-mode writes, but the *gate* doesn't.
**Fix:** **add** (not extend) a positive-direction check to ILDEAD-AXIS-1. Because static AST can't reliably know `view` is a `ToolCallViewState` instance (per R4.6), use structural matches:
1. Flag every `getattr(<expr>, "<name>", ...)` call where the literal name argument is in `_HISTORICAL_AXES`.
2. Flag every `set_axis(<expr>, "<name>", ...)` call where the second-positional literal is in `_HISTORICAL_AXES`.
3. Flag every `ast.Attribute` node where `node.attr in _HISTORICAL_AXES`, **regardless of receiver** (per R5.5 simplification). The simpler predicate catches `self._streaming_kind_hint`, `view.streaming_kind_hint`, and any other receiver consistently. The gate scans production only (`_TUI_DIR`); test references are out of scope.
4. Maintain `_HISTORICAL_AXES = {"streaming_kind_hint", "_streaming_kind_hint"}` in the gate body (per R5.6 — include the underscore-prefixed header-attribute variant so the gate catches a regression that adds `self._streaming_kind_hint` back). Future axis removals add both the public field name and any well-known instance-attribute variant in the same commit.
5. **Coordination with A1:** A1 deletes the reads at `_header.py` and `_streaming.py:432`. After A1 lands, the new B4 check returns zero violations. If a tree-wide caller of `<x>.streaming_kind_hint` slipped past A1, B4 catches it. **Phasing within the A+B commit chain:** land A first, then B — A1 step 3 (body_renderers classmethod deletion) cleans up the tree before B4 starts enforcing, keeping the closure complete and obvious for future readers.

This is a small new check, not a major widening. The original audit TB6-3 framing ("rejects reads of dead-axis fields") is preserved, but the gate now enforces it as an addition to the existing live-side check, not as an extension of it.

### B5 [MED] ILSKIN-APPLY-1 scope — walk `services/theme.py`; cover Path-based path

**Source:** v6 SKN6-1.
**Fix:** widen gate to (a) include `services/theme.py:_apply_override_dict` in its scan set, (b) reject `ThemeManager.load()` paths that return without calling `apply()`.

### B6 [HIGH] ILMOTION-SUB-1 clause (b) — with R6 prerequisite SKN6-4

**Source:** v6 SKN6-3.
**R6 dependency (PULLED INTO THIS SPEC), corrected per R2.2 / R2.9:** the v6 audit's SKN6-4 framing was wrong about the reader. Verified rev. 2:

- `services/motion.py:80-87` `set_reduced_motion(enabled)` writes `self._reduced_motion = enabled` (the service's own attr) but does NOT touch `app._reduced_motion`.
- `app._reduced_motion` is seeded once at `app.py:552` via `is_truthy_env("HERMES_REDUCED_MOTION")` and never updated.
- `tool_blocks/_streaming.py:715` already reads `getattr(getattr(self, "app", None), "_reduced_motion", False)` — the App-attribute path. **The reader is correct.** SKN6-4's "stale env-var snapshot read at :715" was a misread.

**The actual bug:** `set_reduced_motion` writes only the service's flag, leaving `app._reduced_motion` stuck at boot-time value. `_streaming.py:715` reads `app._reduced_motion` and so misses runtime toggles. Two `set_reduced_motion(True)` callers exist (`app.py:1002, 1008`) which makes the bug user-reachable.

**Fix (single edit):** in `services/motion.py:80-87`, after `self._reduced_motion = enabled` add:
```python
try:
    app = getattr(self, "app", None)
    if app is not None:
        app._reduced_motion = enabled  # SKN6-4: keep App attr in sync with service
except Exception:  # il-ex-1-exempt: app may be a teardown stub; safe to ignore
    pass
```
Canonical attribute name (per R2.9): `app._reduced_motion` — already established at `app.py:552`. Do not introduce alternatives. The try/except (per R3.10) guards against `self.app` being a property that raises during teardown or pre-mount construction.

**Verification:** grep `_reduced_motion` across the tree; confirm every reader sees `app._reduced_motion` (already true) and the only writer-of-app-attr is `set_reduced_motion` (other than the one-time init at `app.py:552`).

**Then** implement clause (b) of ILMOTION-SUB-1: callbacks ending in `_step` / `_animate` / `_advance` must subscribe via the consumer registry. Three known violators: `CompletionList._advance_shimmer`, `ImageBar._step`, `AnimatedEmojiWidget._advance_frame`. Migrate them. Each migration must wire subscribe-in-mount + unsubscribe-in-unmount; do not leak subscriptions.

### B7 [MED] ILCASE-1 scope — cover dispatch sites

**Source:** v6 CMO6-1/2.
**Scope-statement disclosure (per R7):** this widening incidentally closes a user-visible bug (`/Undo` autocomplete invisible + forwarded to LLM as chat). The spec scope explicitly permits this because the gate's *purpose* was to prevent this exact dispatch case-sensitivity — closing the scope hole closes the bug.
**Fix:** widen ILCASE-1 to walk:
- `_show_slash_completions` filter
- `handle_tui_command` dispatch table
- any `re.match`/`==` comparison against the slash-key registry (generic AST pattern; document in gate body)

Migrate the two named sites through `_normalize_slash_key` (now living at `hermes_cli/tui/_composer_shared.py` per A4).

### B8 [MED] ILSERVICE-1 — enumerate classes (per R5 pre-flight)

**Source:** v6 SVC6-1/2.
**Fix:** rewrite the gate to walk every `self._<name> = SomeService(...)` assignment in `app.py` + `services/*.py` and require either a `register_service` call or `il-service-exempt` tag. Migrate known bypasses: `_session_mgr` (sessions.py:60), `_theme_manager` (app.py:486), `_pane_manager` (app.py:613). **Pre-flight (R5):** run the widened gate once before the migration commit; if more than 5 services need migration, split. Three is the audit's count; budget for up to 5.

### B9 [MED] ILSUPER-CHAIN-1 — expand `_WIDGET_BASES` (per R5 pre-flight)

**Source:** v6 HYG6-4.
**Fix:** resolve `_WIDGET_BASES` transitively to include any class whose MRO traverses a Textual lifecycle-defining base (`Static`, `Vertical`, `Horizontal`, `Container`, `ScrollableContainer`, `RichLog` and their descendants).
**Pre-flight:** before migration, run the widened gate once. v6 audit estimated ~25 widgets newly in scope (`BashOutputBlock`, `_LabelLine`, `PlanPanel`, `OutputPanel`, `ToolPanel`, etc.). Sweep newly-flagged bare `super().on_mount()`/`on_unmount()` and either migrate to the safe pattern or `il-super-chain-1-exempt` tag with a reason. **Budget cap: if more than 30 sites need migration, split into a sub-spec** — that exceeds "cleanup" scope.

### B10 [MED] Deferred-callback `is_mounted` discovery (per R5 pre-flight)

**Source:** v6 HYG6-5.
**Fix:** extend `_collect_timer_callbacks` at `tests/tui/test_is_mounted_sweep.py:323` to detect `call_after_refresh(self.X)`, `call_later(self.X)`, `set_timer(_, self.X)` targets in addition to `set_timer`/`set_interval` schedulers. Add each discovered target to `_guarded_methods.py` REGISTRY.
**Pre-flight:** ~15 unguarded targets named in audit; cap at 20.

---

## Bucket C — Orphan helpers / messages added with zero callers

### C1 [HIGH] `_block_alive()` helper has zero production callers — wiring mandatory (R9)

**Source:** v6 TB6-1; verified rev. 2.
**Verified state:** `_block_alive(parent)` defined at `tool_panel/_helpers.py:8`; zero production callers (tests reference it). `_render_footer` exists at `tool_panel/_footer.py:601` with a recursive call at line 648 and an upstream call at line 599.
**Mandate (R2.4):** the implementer must (a) read `tool_panel/_footer.py:_render_footer` and any sibling functions reachable via grep `parent._block`, (b) identify the specific stale-read site the audit referenced as "the stale read survived verbatim", (c) wire `_block_alive(parent)` as the guard. If the stale-read site is in a different function (e.g. `_renderer.py` rather than `_footer.py`), wire there. Document the chosen site in the commit message. Deletion is NOT acceptable — the underlying stale-read bug exists per the audit.

### C2 [HIGH] `BlockSwapped` message posted with no handler — wiring mandatory (R9)

**Source:** v6 TB6-4; verified rev. 2.
**Verified state:** `BlockSwapped` is posted at `tool_panel/_completion.py:343` (inside a try/except — see line 345 debug log). Grep for `on_block_swapped` returns zero hits.
**Mandate (R2.4):** the implementer must identify the receiver — the audit says "parent updates `parent._block`". The natural handler location is the parent that posts the message (the panel hosting the swap) or its container. Locate via `bubble=True` semantics of Textual messages: walk up from the post site to find the first ancestor that holds `_block` state. Wire `def on_block_swapped(self, message: BlockSwapped) -> None:` there with the desync fix. Deletion is NOT acceptable.

### C3 [MED] `summary_line` returns "(no output)" from concrete renderers

**Source:** v6 TB6-7.
**Fix:** the spec contract is "return None to opt out; concrete renderers opt in". Audit each concrete renderer; remove the stub "(no output)" default where the summary is genuinely absent. Renderers that produce a real summary keep their string.

### C4 [MED→LOW] `osc52.write` is NOT dead code (R2.6 — corrected)

**Source:** v6 SVC6-4 framed `osc52.write` as dead because only `app._write_osc` writes OSC 52 in the production clipboard flow.
**Verified rev. 2:** `osc52.write` has multiple test-suite callers (`test_med_residual_sweep.py:41,91`, `test_io_exc_test_discipline.py:219`, `test_copy_feedback.py`) and serves as the patchable seam for mock-based clipboard tests (`test_clipboard.py:200`, `test_copy_feedback.py:83+`). **It is a test-only public API**, not dead code.
**Fix:** do NOT delete. Instead, add a one-line module docstring or comment to `osc52.py` noting `# SVC6-4: write() is a test-patchable seam; production OSC 52 emission goes through app._write_osc`. Severity downgraded from MED to LOW (documentation drift, not a code defect). Convergence test #17 (which previously asserted absence of the symbol) is dropped.

### C5 [LOW] Spec 04 passthrough aliases

**Source:** v6 SVC6 walk.
**Fix:** spot-check the Spec 04 aliases listed in `project_spec04_app_shrink.md`; delete any with zero callers.

---

## Out of scope (deferred to Spec 39+)

Spec 38 covers gate hygiene and the minimum caller migrations needed for closure. Spec 39 covers the remaining v6 logic bugs:

- **STR6-1** `_commit_with_ring` populates ring for both kinds but only checks prose
- **STR6-2** `_rewrite_inline` mutates widget while `write_inline` returns False
- **STR6-3** default AGENT shimmer path bypasses width trimming
- **CMO6-3** `AnimConfigPanel`/`AnimGalleryOverlay` dismiss stashes draft but never restores
- **SKN6-1** `ThemeManager.load()` returns success without calling `apply()` (Spec 38 B5 widens the gate but the actual call-chain fix lives in Spec 39)
- ...all remaining MED/LOW per slice audits.

Note: **SKN6-4 is NOT in this list** — it was pulled into Spec 38 B6 as a prerequisite.

---

## Tests (~16; revised per R10, R11, R2.6, R2.10)

Bucket A: gates that were RED now pass. No new test code needed; the existing `test_invariants.py` tests *are* the convergence check.

Bucket B / C explicit coverage:

1. `test_b2_ilstream_2_catches_write_inline_drift` — positive: ring `.append` outside chokepoint methods is flagged
2. `test_b2_ilstream_2_chokepoint_methods_pass` — negative: legitimate `_commit_with_ring` body is accepted
3. `test_b3_ilcycle_walks_result_kind_cycles` — positive: synth violation in `_build_cycle_kinds` is flagged
4. `test_b4_ildead_axis_rejects_reads` — positive: synth `self._<dead_axis>` read flagged
5. `test_b4_ildead_axis_live_axis_writer_passes` — negative (R10, R4.7): for a synthetic *live* axis (e.g. `state`), a non-None writer is not falsely flagged by the new historical-name reader check; `_HISTORICAL_AXES` and live-axis checks are orthogonal
6. `test_b5_ilskin_apply_rejects_load_without_apply` — positive: synth `load()`-returns-early flagged
7. `test_b6_skn6_4_app_reduced_motion_written_by_motion_service` — positive: calling `MotionService.set_reduced_motion(True)` updates `app._reduced_motion` on the bound App. **Negative scope (per R2.10):** also assert no module-load env-snapshot reads of `HERMES_REDUCED_MOTION` outside `HermesApp.__init__` (the seed at `app.py:552` is the only allowed env read).
8. `test_b6_ilmotion_sub_clause_b_implemented` — positive: `_advance` method without registry subscription flagged; the three real migrations pass
9. `test_b7_ilcase_covers_dispatch_sites` — positive: case-sensitive comparison in `_show_slash_completions`/`handle_tui_command` flagged; migrated sites pass
10. `test_b8_ilservice_enumerates_classes` — positive: class-based detection finds `_session_mgr`/`_theme_manager`/`_pane_manager` bypasses (synth); the three migrations pass
11. `test_b8_ilservice_fresh_service_without_register_caught` — negative (R10): adding a new `self._foo = FooService(...)` without `register_service` is flagged
12. `test_b9_ilsuper_chain_widget_bases_transitive` — positive: Static subclass with bare `super().on_mount()` flagged
13. `test_b9_fresh_static_subclass_missing_super_chain_caught` — negative (R10): adding a new `class X(Static)` with bare `super().on_unmount()` is flagged
14. `test_b10_deferred_callback_walker` — positive: `call_after_refresh(self.X)` target X discovered; gate enforces `is_mounted` on X
15. `test_c1_block_alive_used_in_render_footer` — production check that `_render_footer` calls `_block_alive`
16. `test_c2_block_swapped_handler_exists` — production check the message has a handler
(test #17 dropped — C4 reframed per R2.6; no symbol deletion to verify)

---

## Convergence criteria (revised per R9)

1. `python -m pytest tests/tui/test_invariants.py tests/tui/test_hygiene_v.py tests/tui/test_is_mounted_sweep.py` is fully green.
2. `python -m pytest tests/tui/test_streaming_v.py tests/tui/test_tool_blocks_v.py tests/tui/test_skin_animation_v.py tests/tui/test_composer_overlays_v.py tests/tui/test_app_services_v.py tests/tui/test_hygiene_v.py` is fully green (regression check against v5 spec tests).
3. The new bucket-B/C tests added in this spec (~16) are green.
4. **C1 and C2 are wired, not deleted** (audit confirmed underlying bugs). `_block_alive` has a real caller in `_render_footer`; `BlockSwapped` has a real handler in the parent. C3/C4/C5 may delete-to-green; C1/C2 may not.
5. The procedural-fix enforcement is in: **CI gate (Option B) is mandatory** — runs the invariant test suite on every PR/push to `feat/textual-migration` and `main`, configured as a required status check on protected branches. Pre-push hook (Option A) is an optional local-feedback convenience and does NOT by itself satisfy this criterion. `CLAUDE.md` and the testing-patterns skill cite the CI gate AND the `feedback_hygiene_pass_silent_deletions.md` rule.

Stop only at 5/5.

---

## Landing order (R12 sequence note)

1. **A1–A6 as one commit.** After this commit, `test_invariants.py` is green (six previously RED gates now pass). Verify before continuing.
2. **B4 *requires* A1** — A1 deletes the read sites at `_header.py` and `_streaming.py:432`; B4 adds a check that flags reads of attributes in its `_HISTORICAL_AXES` set. If B4 runs before A1, the check fires on every existing read site. If A1 runs but misses a read, B4 catches the miss — which is exactly the desired interaction.
3. **B2–B10** as one commit (B1 deleted per R1). B4 reads the post-A1 state: `streaming_kind_hint` remains absent from `_AXIS_FIELDS` (TB5-7 did the removal; Spec 38 A1 finishes the production-read deletion). B4's `_HISTORICAL_AXES` set contains `{"streaming_kind_hint", "_streaming_kind_hint"}` to catch any production read site A1 missed plus the underscore-prefixed variant. Each widening also lands its caller migrations.
4. **C1–C5** last, each item self-contained.
5. **Procedural fix** lands alongside step 4 or as a separate small commit. CI workflow update + `CLAUDE.md` update mandatory; pre-push hook + install script optional.

Do NOT bundle the v6 logic-bug spec (Spec 39+) into this one.
