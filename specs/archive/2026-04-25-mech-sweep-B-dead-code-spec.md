# TUI Mechanical Sweep B — Dead Code Removal

**Status:** IMPLEMENTED 2026-04-25
**Implemented:** <commit-pending>
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit §3 (`docs/audit_tui_full_2026-04-25.md`)
**Test file:** `tests/tui/test_mech_sweep_dead_code.py`
**Estimated tests:** 5

---

## Summary

Delete three confirmed-dead symbols flagged by the architecture audit:
`measure_perf()` (duplicate of `measure()`), `_ARTIFACT_CAP` ("legacy alias"
constant), and `THRESHOLD_BAR_HIDE` ("legacy" threshold superseded by
`watch_size`). All three have zero callers in the active branch (only worktree
mirrors and a stale `module-map.md` reference remain). This spec also updates
`skills/tui-development/references/module-map.md` to drop the obsolete
references so the docs do not advertise dead API.

No behaviour change.

---

## DC-1 — Delete `perf.measure_perf()`

### Problem

`hermes_cli/tui/perf.py:749` defines:

```python
def measure_perf(
    ...
) -> ...:
    """..."""
```

Verified no callers anywhere in `hermes_cli/`, `tests/`, or `agent/` on
`feat/textual-migration` (only matches in `.claude/worktrees/*`). Duplicates
`measure()` (line 112) with extra registry recording.

### Fix

Delete the function definition (lines 749 → end-of-function). Remove from
`__all__` if present. Drop any helper-only imports it pulled in.

### Tests (2)

- `test_measure_perf_removed` — `assert not hasattr(perf_module, "measure_perf")`.
- `test_perf_imports_clean` — import `hermes_cli.tui.perf`; assert no
  `ImportError` and `perf.measure` still works (single happy-path call).

---

## DC-2 — Delete `tool_result_parse._ARTIFACT_CAP`

### Problem

`hermes_cli/tui/tool_result_parse.py:178`:

```python
_ARTIFACT_CAP = 5        # legacy alias
```

Comment marks it obsolete. Verified zero callers in `hermes_cli/`, `tests/`,
`agent/`. Dead constant.

### Fix

Delete the line.

### Tests (1)

- `test_artifact_cap_removed` — `assert not hasattr(tool_result_parse,
  "_ARTIFACT_CAP")`.

---

## DC-3 — Delete `resize_utils.THRESHOLD_BAR_HIDE`

### Problem

`hermes_cli/tui/resize_utils.py:13`:

```python
THRESHOLD_BAR_HIDE     = 12   # below: hide bottom bar widgets (legacy — watch_size uses 8/9/10)
```

Comment marks it superseded. Verified zero callers in active code paths.

### Fix

Delete the line. Verify no `from .resize_utils import THRESHOLD_BAR_HIDE`
exists in the tree.

### Tests (1)

- `test_threshold_bar_hide_removed` — `assert not hasattr(resize_utils,
  "THRESHOLD_BAR_HIDE")`.

---

## DC-4 — Update `module-map.md`

### Problem

`skills/tui-development/references/module-map.md` still references the
deleted symbols:

- line 266 (or current location): `measure()`, `measure_perf()`, …
- line 131: `THRESHOLD_BAR_HIDE=12`.

After DC-1/DC-3 land, these become stale.

### Fix

Edit `module-map.md` to drop `measure_perf()` from the perf section and
`THRESHOLD_BAR_HIDE=12` from the resize_utils section. Re-flow surrounding
prose if needed. No public-API doc impact.

### Tests (1)

- `test_module_map_no_dead_refs` — read `skills/tui-development/references/
  module-map.md`; assert neither `measure_perf` nor `THRESHOLD_BAR_HIDE`
  appear.

---

## Implementation order

1. **DC-1** first — largest single deletion; verifies clean import.
2. **DC-2 + DC-3** — trivial constant deletes.
3. **DC-4** — doc cleanup once the symbols are gone (so the test fails before
   and passes after).

All three deletions can land in one commit; the doc update can be the same
commit or a follow-up.

---

## Test file layout

```python
# tests/tui/test_mech_sweep_dead_code.py

class TestDC1MeasurePerfRemoved: ...   # 2 tests
class TestDC2ArtifactCapRemoved: ...   # 1 test
class TestDC3BarHideRemoved: ...       # 1 test
class TestDC4ModuleMapClean: ...       # 1 test
# Total: 5 tests
```

All tests are pure attribute and string-content checks; no DOM, no app.
