# Skin / Theme — Thread-Safety + Dead-Selector Cleanup Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI deep audit 2026-05-16 — H-S-1, H-S-2, H-S-3 + M-S-1..M-S-6
**Test file:** `tests/tui/test_skin_thread_safety.py` + `tests/tui/test_tcss_dead_selectors.py`
**Estimated tests:** 13

---

## Summary

Close two hot-reload races in `ThemeManager` (`css_variables` property + `validate_skin_payload` overrides splat), unify the duplicate `VarSpec` dataclass, retire dead `$var` declarations and dead widget/class selectors in `hermes.tcss`, and resolve the `border-left` component-var rule contradiction.

---

## S-1 — Thread-unsafe iteration of `_component_vars` in `css_variables` property

### Problem

`hermes_cli/tui/theme_manager.py:926`:

```python
merged = {**self._css_vars, **self._component_vars}
```

`_component_vars` is rebound under `_component_vars_lock` by the watcher thread (`_apply_hot_reload_payload` at lines 903-904). The property iterates without taking the lock. Hot path: `HermesApp.get_css_variables()` (Textual `refresh_css()`) and `_resolve_color` (~15 FPS during drawbraille animation).

### Fix

```python
@property
def css_variables(self) -> dict[str, str]:
    with self._component_vars_lock:
        css = dict(self._css_vars)
        comp = dict(self._component_vars)
    merged = {**css, **comp}
    # ... rest unchanged
```

Snapshot both dicts under the same lock; merge outside. This ensures the reader cannot see a `_css_vars` version from one write cycle and a `_component_vars` version from another (a risk once S-9 puts both writes under `_component_vars_lock`). Same pattern as `_snap_comp` at L566-567.

### Tests (2)

- `test_css_variables_concurrent_hot_reload` — spawn thread that mutates `_component_vars` via `_apply_hot_reload_payload` in a tight loop while the main thread calls `css_variables`; assert no `RuntimeError` over 1000 iterations.
- `test_css_variables_returns_consistent_snapshot` — assert each call returns dict whose `_component_vars` slice corresponds to a single rebind point (no torn read).

---

## S-2 — Thread-unsafe overrides splat in `validate_skin_payload`

### Problem

`hermes_cli/tui/theme_manager.py:582-583`:

```python
{**self._component_vars, **(overrides.get("component_vars") or {})}
```

Same race as S-1, on the `apply_skin` path triggered by `display.skin_overrides`.

### Fix

```python
with self._component_vars_lock:
    base = dict(self._component_vars)
merged = {**base, **(overrides.get("component_vars") or {})}
```

### Tests (1)

- `test_validate_skin_payload_overrides_concurrent_reload` — concurrent watcher mutation while `apply_skin` runs; no `RuntimeError`.

---

## S-3 — Five dead widget selectors in hermes.tcss

### Problem

`hermes_cli/tui/hermes.tcss:1158-1168` defines rules for `InputSection`, `SectionDivider`, `AgentThought`, `ToolSequence`, `AgentFinalResponse`. Zero production widgets define any of these classes (verified via grep).

### Fix

Delete lines 1158-1168.

### Tests (1)

- `test_tcss_widget_selectors_have_python_class` — parse top-level type selectors from `hermes.tcss`, assert each has a matching `class XYZ(...)` in `hermes_cli/`.

---

## S-4 — Buried `$var` declarations break top-of-file invariant (M-S-1)

### Problem

`hermes_cli/tui/hermes.tcss:1100-1101` declares `$nameplate-decrypt-color` and `$accent-interactive` ~1000 lines below the top-of-file block. Both are Python-only consumers (via `css.get(...)`), but the contract at L21-22 forbids buried `$var` declarations.

### Fix

Two options:

**(A)** Delete the two declarations (Python consumers read from `_component_vars` directly via `css.get`, not from parsed TCSS).
**(B)** Hoist both to the top-of-file `$var` block.

Recommend (A) — matches how other Python-only vars (`nameplate-idle-color` etc.) are handled. Also add both to `_PYTHON_ONLY_COMPONENT_VARS` in `build_skin_vars.py:566-581`.

### Tests (1)

- `test_tcss_no_buried_var_declarations` — parse `hermes.tcss`, assert every `$var:` declaration appears before the first selector block.

---

## S-5 — Duplicate `VarSpec` dataclass (M-S-2)

### Problem

`theme_manager.py:107` and `build_skin_vars.py:43` define structurally-identical `@dataclass(frozen=True)` `VarSpec`. `isinstance` checks cross-module fail silently. The `__debug__` assertion at `theme_manager.py:932-936` only knows its own class.

### Fix

`build_skin_vars.py:22` already imports `_NON_HEX_COMPONENT_VARS` from `theme_manager`. Add `VarSpec` to that import. Delete the `build_skin_vars.py:43` definition.

### Tests (1)

- `test_varspec_single_definition` — `import VarSpec` from both modules; assert `theme_manager.VarSpec is build_skin_vars.VarSpec`.

---

## S-6 — `_swap_source` invariant bypassed in rollback (M-S-3)

### Problem

`theme_manager.py:609-611, 619-621` write `_source_path`, `_source_mtime_ns`, `_source_digest` directly in rollback branches of `load()`. The watcher thread can observe a partial triple. Contract at L535-545 requires the swap to be atomic.

### Fix

1. Add `_source_lock = threading.Lock()` to `ThemeManager.__init__` (no such lock currently exists — `_component_vars_lock` only guards `_component_vars`/`_css_vars`).

2. Extend `_swap_source` to accept the full triple and write under the new lock:

```python
def _swap_source(self, path: Path | None, mtime_ns: int | None = None, digest: bytes | None = None) -> None:
    with self._source_lock:
        self._source_path = path
        self._source_mtime_ns = mtime_ns if mtime_ns is not None else 0
        self._source_digest = digest if digest is not None else b""
```

3. Replace the two rollback blocks (L609-611 and L619-621) with calls to `_swap_source(_snap_source, _snap_mtime, _snap_digest)`.

4. Update the existing call sites that use the single-arg form of `_swap_source` (L714, L749, L751) to pass the full triple or use `_swap_source(None)` with the default mtime/digest reset behaviour.

### Tests (1)

- `test_load_rollback_atomic_source_swap` — patch watcher to assert `_source_path`/`_source_mtime_ns`/`_source_digest` are consistent at all times during a failing `load()` call.

---

## S-7 — Dead TCSS vars + dead class selector (M-S-4, M-S-5)

### Problem

- `$body-indent` (L25), `$pane-title-fg` (L36), `$pane-divider` (L38) declared with zero consumers.
- `WriteFileBlock .--wfb-writing-hint` (L255-260) — class never added by Python code.

### Fix

Delete all four blocks. Audit `COMPONENT_VAR_DEFAULTS` for the two pane vars and remove if present.

### Tests (2)

- `test_tcss_var_declarations_have_consumers` — grep each `$var:` against the codebase (both `.py` and `.tcss`); assert at least one consumer.
- `test_tcss_class_selectors_added_by_python` — for each `.--xxx` selector, assert at least one `add_class("xxx")` / `remove_class("xxx")` site exists.

---

## S-8 — `border-left` component-var rule contradiction (M-S-6)

### Problem

`docs/reference_tcss_variable_gotcha.md:68-72` says component vars must not be used on `border-left`. `hermes.tcss` uses them at L293, L626-645, L906-908, L1181.

### Fix

Run a smoke test under Textual 8.x: mount a `ToolPanel.category-mcp.tool-panel--accent` widget under `app.run_test()` and assert no parse error and the border renders. Two outcomes:

**(A)** Rule is stale → bug-fix-edit `docs/reference_tcss_variable_gotcha.md`: replace the warning with a dated retirement note.
**(B)** Rule still holds → replace each component-var border-left with a Textual built-in design token; document the alternative in the gotcha doc.

Smoke test result determines path. Default: (A) unless rendering fails.

### Tests (2)

- `test_border_left_component_var_renders` — run-test mount, assert no warning logs from Textual CSS parser.
- `test_gotcha_doc_matches_reality` — read the gotcha doc and `hermes.tcss`; assert they agree (no warning text alongside contradicting usage).

---

## S-9 — `_apply_overrides` non-atomic update (L5)

### Problem

`theme_manager.py:950-953` updates `_css_vars` outside the lock then `_component_vars` inside. Concurrent reader can see new `_css_vars` with old `_component_vars`.

### Fix

```python
with self._component_vars_lock:
    self._css_vars.update(overrides.get("vars") or {})
    self._component_vars.update(overrides.get("component_vars") or {})
```

### Tests (1)

- `test_apply_overrides_atomic` — concurrent reader of `css_variables` during overrides apply; assert no torn state (both updates visible together or neither).

---

## S-10 — `load_skin(name)` skips validation (L4)

### Problem

`theme_manager.py:727-754` does not call `validate_skin_payload` on the bundled skin path used by `/skin <name>` overlay previews.

### Fix

Insert `validate_skin_payload({"component_vars": payload.component_vars, ...}, source=str(skin_path))` before the mutation at L744-748.

### Tests (1)

- `test_load_skin_validates_bundled_payload` — patch a bundled skin to contain a `$-ref` component var; assert load raises `SkinValidationError`.

---

## Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/theme_manager.py` | S-1: snapshot both `_css_vars` + `_component_vars` under lock in `css_variables` property |
| `hermes_cli/tui/theme_manager.py` | S-2: snapshot `_component_vars` under lock in `validate_skin_payload` overrides splat |
| `hermes_cli/tui/hermes.tcss` | S-3: delete dead widget selectors (lines 1158-1168) |
| `hermes_cli/tui/hermes.tcss` | S-4: delete buried `$nameplate-decrypt-color` + `$accent-interactive` declarations |
| `hermes_cli/tui/build_skin_vars.py` | S-4: add both vars to `_PYTHON_ONLY_COMPONENT_VARS`; delete duplicate `VarSpec` definition |
| `hermes_cli/tui/theme_manager.py` | S-5: export `VarSpec` for import by `build_skin_vars` |
| `hermes_cli/tui/theme_manager.py` | S-6: add `_source_lock`; extend `_swap_source` to accept full triple; replace rollback writes |
| `hermes_cli/tui/hermes.tcss` | S-7: delete dead `$body-indent`, `$pane-title-fg`, `$pane-divider` vars + `.--wfb-writing-hint` rule |
| `hermes_cli/tui/theme_manager.py` | S-8: retire or update `border-left` warning in gotcha doc after smoke test |
| `docs/reference_tcss_variable_gotcha.md` | S-8: update `border-left` rule per smoke-test result |
| `hermes_cli/tui/theme_manager.py` | S-9: move `_css_vars.update` inside `_component_vars_lock` in `_apply_overrides` |
| `hermes_cli/tui/theme_manager.py` | S-10: call `validate_skin_payload` in `load_skin(name)` before mutation |
| `tests/tui/test_skin_thread_safety.py` | new test file (7 tests) |
| `tests/tui/test_tcss_dead_selectors.py` | new test file (6 tests) |

---

## Implementation order

1. **S-5** (`VarSpec` dedup) — pure import change; nothing else to test.
2. **S-1, S-2, S-6, S-9** — thread-safety fixes; do as a single commit with stress tests.
3. **S-3, S-4, S-7** — TCSS dead-code removal; run targeted tests after each.
4. **S-10** — bundled-skin validation gap.
5. **S-8** — `border-left` rule resolution; depends on smoke-test outcome.

---

## Test file layout

```python
# tests/tui/test_skin_thread_safety.py
class TestS1_CssVariablesRace: ...    # 2
class TestS2_ValidateOverridesRace: ... # 1
class TestS6_SwapSourceAtomic: ...    # 1
class TestS9_ApplyOverridesAtomic: ... # 1
class TestS10_LoadSkinValidates: ...  # 1
class TestS5_VarSpecDedup: ...        # 1

# tests/tui/test_tcss_dead_selectors.py
class TestS3_DeadWidgetSelectors: ... # 1
class TestS4_NoBuriedVars: ...        # 1
class TestS7_VarsAndClassesHaveConsumers: ... # 2
class TestS8_BorderLeftRule: ...      # 2
# Total: 13 tests across two files
```
