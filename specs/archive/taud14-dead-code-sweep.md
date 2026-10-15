# TAUD-14 — Dead Code Sweep Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-M2, TB-M5, TB-G3, CORE-11, CORE-12, CORE-15, WID-10, WID-12, SKIN-4
**Test file:** `tests/tui/test_dead_code_sweep.py`
**Estimated tests:** 9

---

## Summary

Eight independent dead-code sites (TB-M2, TB-M5, CORE-11, CORE-12, CORE-15, WID-10, WID-12, SKIN-4) and one invariant gate (TB-G3) that locks TB-M2 permanently. Each site is small, low-risk, and worth one PR. Two invariant gates lock the patterns out permanently.

---

## TB-M2 — Delete no-op `accepts()` overrides

### Problem

Three body renderers override `accepts()` with only a `return super().accepts(phase, density)` call, adding no behavior. These overrides are dead code that misleads readers into thinking each renderer has custom accept logic.

- `body_renderers/search.py:448-451`
- `body_renderers/diff.py:357-360`
- `body_renderers/table.py:86-89`

### Fix

Delete all three override methods entirely. The inherited `BodyRenderer.accepts()` is the correct behavior.

### Tests (1)

- `test_no_dead_accepts_overrides` — for each of SearchRenderer, DiffRenderer, TableRenderer, assert `Cls.accepts is BodyRenderer.accepts` (inherits, not overridden).

---

## TB-G3 — Invariant gate (closes TB-M2 permanently)

### Problem

No gate prevents future contributors from re-introducing no-op `accepts()` overrides in body renderers. TB-M2 will regress without a CI-enforced lock.

### Fix

Add the following AST-walk test to `test_dead_code_sweep.py` (this function IS the test — the name is `test_iltbg_3_no_dead_accepts_overrides`). The helper `_is_only_super_call(fn)` returns `True` when the function body is exactly one `return super().accepts(...)` statement with no other logic.

```python
def test_iltbg_3_no_dead_accepts_overrides():
    """accepts() overrides in body_renderers/*.py must add behavior beyond super()."""
    for path in BODY_RENDERER_PATHS:
        tree = ast.parse(Path(path).read_text())
        for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            for fn in cls.body:
                if isinstance(fn, ast.FunctionDef) and fn.name == "accepts":
                    if _is_only_super_call(fn):
                        raise AssertionError(
                            f"{path}:{fn.lineno} {cls.name}.accepts is a no-op override (TB-G3)"
                        )
```

### Tests (1)

- `test_iltbg_3_no_dead_accepts_overrides` — the AST-walk function above; passes on cleaned source when no no-op overrides exist.

---

## TB-M5 — Delete `ResultKind.BINARY`

### Problem

`tool_payload.py:13-22` declares `ResultKind.BINARY = "binary"` but no renderer, parser, or registry key references this value. The `binary` kind was superseded by `text` + fallback routing. The dead enum value causes confusion about supported kinds.

### Fix

1. Run `git grep -n '"binary"' hermes_cli/` and `git grep -n 'BINARY' hermes_cli/`. If the only hits are the definition site in `tool_payload.py`, proceed.
2. Remove `BINARY = "binary"` from the `ResultKind` enum in `tool_payload.py:13-22`.
3. If any reference is found outside the definition site, add a `# NOTE: still referenced by <file>:<line> — do not delete` comment to the enum member instead of deleting, and mark TB-M5 as deferred.

### Tests (1)

- `test_resultkind_binary_removed` — `assert "BINARY" not in ResultKind.__members__`.

---

## CORE-11 — Remove duplicate `_flush_block_buf()` call

### Problem

`response_flow.py:1826-1828` contains two consecutive `self._flush_block_buf()` calls with no intervening logic. The second call is always a no-op because the first already flushes the buffer. This is dead code that doubles flush overhead and misleads readers.

### Fix

Delete one of the two consecutive `self._flush_block_buf()` calls at lines 1826-1828. Keep the call that has the explanatory comment (if both are uncommented, keep the first and delete the second).

### Tests (1)

- `test_flush_calls_block_buf_once` — patch `ResponseFlow._flush_block_buf`; call the enclosing method at `response_flow.py:1826` (the method containing the duplicate calls — check the surrounding context to confirm the method name, likely `_on_stream_end` or `_finalize_block`); assert `mock.call_count == 1`.

---

## CORE-12 — Delete `_kb` alias

### Problem

`streaming_microcopy.py:42-44` declares `_kb = _human_size` as a legacy alias. No code outside the definition site uses `_kb`; the canonical name `_human_size` is used everywhere. The alias is dead code that creates a second name for the same function.

### Fix

1. Run `git grep -n '_kb' hermes_cli/` and confirm zero matches outside `streaming_microcopy.py` itself.
2. Delete lines 42-44 (`_kb = _human_size`).
3. If any external reference is found, do not delete; add a `# NOTE: still referenced by <file>:<line>` comment instead.

### Tests (1)

- `test_kb_alias_removed` — `assert not hasattr(streaming_microcopy, "_kb")`.

---

## CORE-15 — Remove `_GW_META_RE` if dead

### Problem

`guardrail_signal.py:23-25` defines `_GW_META_RE` (a compiled regex). If no code outside the definition site uses it, it is dead code that adds maintenance surface for a regex that is never evaluated.

### Fix

1. Run `git grep -n '_GW_META_RE' hermes_cli/`. Count matches.
2. If only one match (the definition site): delete lines 23-25.
3. If two or more matches: add a comment on the definition line `# consumed by <file>:<line>` and do not delete.

The test must verify the deletion path, not leave both branches open (see Tests).

### Tests (1)

- `test_gw_meta_re_removed` — `assert not hasattr(guardrail_signal, "_GW_META_RE")`. This test is only valid after step 2 above confirms the regex is dead and the implementer has deleted it. If the grep in step 3 finds consumers, CORE-15 is deferred and this test is skipped with `pytest.skip("_GW_META_RE has live consumers — deletion deferred")`.

---

## WID-10 — Remove `child_panel.py` shim

### Problem

`child_panel.py` is a 4-line re-export shim for `tool_panel/_child.py`. If no production code imports from `hermes_cli.tui.child_panel`, the shim is dead weight that creates a second import path for the same class.

### Fix

1. Run `git grep -rn 'from hermes_cli.tui.child_panel import' hermes_cli/`. Count matches (excluding the shim file itself).
2. If zero production matches: delete `child_panel.py` and update any test-only imports to use `tool_panel._child` directly.
3. If any production match is found: add a `# deprecated: target removal YYYY-MM-DD` comment to the shim and do not delete.

### Tests (1)

- `test_child_panel_shim_removed` — `assert not (Path(__file__).parents[2] / "hermes_cli/tui/child_panel.py").exists()`. This test is valid only after step 2 confirms zero production matches. If step 3 applies, the test is skipped with `pytest.skip("child_panel.py has live production importers — deletion deferred")`.

---

## WID-12 — Remove stub widgets

### Problem

Three widget files contain only stub or placeholder code:
- `widgets/_grapheme.py` (15-23 lines)
- `widgets/split_target_stub.py`
- `widgets/context_panel_stub.py`

If no open spec in `/home/xush/.hermes/` targets these stubs, they are dead code with no roadmap.

### Fix

1. Search `/home/xush/.hermes/*.md` for references to `_grapheme`, `split_target_stub`, and `context_panel_stub`.
2. For each stub with no open spec reference: delete the file.
3. For each stub referenced by an open spec: add `# spec: /home/xush/.hermes/<filename>.md` as the first line of the file and do not delete.

### Tests (1)

- `test_stub_widgets_removed` — for each of the three stub paths (resolved as `Path(__file__).parents[2] / stub_path`), assert the path does not exist. Each assertion is guarded: if step 3 applied to that stub (spec reference found), skip that specific assertion with `pytest.skip(f"{stub_path} retained — active spec found")`.

---

## SKIN-4 — TCSS dead-decl sweep

### Problem

`hermes.tcss` declares 60+ `$var` entries that are never referenced by any TCSS rule and are not consumed by Python via `app.get_css_variables()`. These dead declarations bloat the file and confuse theme authors trying to understand which tokens are active.

### Fix

Run a matrix audit: for each `$var` declared in `hermes.tcss`, count references in TCSS rules AND in `app.get_css_variables()` consumers. Delete decls with zero references.

Suspect list (from audit — verify each before deleting; names use prefix-wildcard notation where `foo-*` means all vars with that prefix):

- `accent-interactive`, `brand-glyph-color`
- `cite-chip-*` (all vars with this prefix)
- `chevron-completion`, `chevron-locked`, `chevron-rev-search`
- `completion-empty-bg`
- `diff-*-bg` (all diff background vars)
- `error-dim`, `error-auth`, `error-critical`, `error-network`, `error-timeout`
- `footnote-ref-color`, `fuzzy-match-color`
- `info`, `overlay-selection-bg`
- `pane-*` (all pane vars)
- `primary-darken-3`
- `rule-*-color` (all rule color vars)
- `running-indicator-*` (all running-indicator vars)
- `spinner-shimmer-*` (all spinner-shimmer vars)
- `status-context-color`, `status-running-color`, `status-warn-color`
- `success-dim`, `text-muted-dim`
- `thinking-*` (all thinking vars)
- `tool-glyph-mcp` — cross-reference MNAV-1 spec before deleting; if MNAV-1 is not yet merged, skip this entry
- `tool-header-gutter-color`, `tool-header-max-gap`
- `tool-tier-*-accent` (most; verify each — some may be active)
- `user-echo-bullet-color`, `warning-dim`
- `browse-*` except `browse-turn`

For vars consumed by Python via `get_css_variables()` but not by TCSS rules: **keep the declaration** (a parse-time literal is required per `reference_tcss_variable_gotcha.md`) and add to the `PYTHON_CONSUMED_VARS` allowlist used by the invariant gate below.

### Invariant gate

```python
def test_no_orphan_tcss_declarations():
    """Every $var declared in hermes.tcss must be referenced in TCSS OR in PYTHON_CONSUMED_VARS allowlist."""
    decls = _extract_decls(TCSS_PATH)
    refs = _extract_refs(TCSS_PATH) | _extract_python_consumers()
    orphans = decls - refs - PYTHON_CONSUMED_VARS_ALLOWLIST
    assert not orphans, f"Orphan TCSS declarations: {orphans}"
```

### Tests (1)

- `test_no_orphan_tcss_declarations` — assert gate passes on cleaned source (zero orphans).

---

## Implementation order

1. CORE-11, CORE-12, TB-M2 — mechanical deletions with no verification step; do these first.
2. CORE-15, WID-10, WID-12 — require a grep/search verification step before deleting; do these second.
3. TB-M5 — enum value removal; requires grep verification; do after step 2 to batch the grep work.
4. SKIN-4 — largest change (matrix audit + 60+ deletions); one PR.
5. TB-G3 and `test_no_orphan_tcss_declarations` invariant gates — add last, after all deletions are in, so gates start from a clean baseline.

---

## Test file layout

```python
# tests/tui/test_dead_code_sweep.py

class TestTBM2NoDeadAccepts:  # 1 test
    def test_no_dead_accepts_overrides(self): ...

class TestTBG3InvariantGate:  # 1 test
    def test_iltbg_3_no_dead_accepts_overrides(self): ...

class TestTBM5BinaryRemoved:  # 1 test
    def test_resultkind_binary_removed(self): ...

class TestCORE11FlushOnce:  # 1 test
    def test_flush_calls_block_buf_once(self): ...

class TestCORE12KbAlias:  # 1 test
    def test_kb_alias_removed(self): ...

class TestCORE15GwMetaRe:  # 1 test
    def test_gw_meta_re_removed(self): ...

class TestWID10ChildPanel:  # 1 test
    def test_child_panel_shim_removed(self): ...

class TestWID12StubWidgets:  # 1 test
    def test_stub_widgets_removed(self): ...

class TestSKIN4OrphanTcss:  # 1 test
    def test_no_orphan_tcss_declarations(self): ...

# Total: 9 tests
```

All tests use direct module introspection (`hasattr`, `__members__`, `Path.exists`) or AST walks. No full app runs required.
