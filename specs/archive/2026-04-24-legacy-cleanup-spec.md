# TUI — Legacy Code Cleanup Spec

**Status:** PARTIALLY IMPLEMENTED - BLOCKERS PRESENT
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** L-1, L-2, L-3, L-4, L-5, R-2, R-3, R-4, R-5, R-6 (from tui-audit-2026-04-24.md)
**Test file:** `tests/tui/test_legacy_cleanup.py`
**Estimated tests:** 3 (LC-1 only; 5 more deferred until NR items are resolved)

---

## Summary

The tui-audit flagged 6 "legacy/redundant" items. After verifying callers,
only **one** is safely removable today: the `_TOOL_CATEGORY` static dict in
`tool_category.py`. All others are still actively used or require prerequisite
feature work. This spec:

- Deletes `_TOOL_CATEGORY` (the one safe deletion).
- Documents the block on each remaining item so they can be tracked precisely.

---

## LC-1 — Delete `_TOOL_CATEGORY` dict from `tool_category.py`

### Problem

`hermes_cli/tui/tool_category.py:489-519`

```python
# ---------------------------------------------------------------------------
# Deprecated static dict — kept for legacy imports (v4 §8.3)
# ---------------------------------------------------------------------------

# DEPRECATED: use classify_tool() or spec_for() instead of direct dict access.
_TOOL_CATEGORY: dict[str, ToolCategory] = {
    "read_file":  ToolCategory.FILE,
    "write_file": ToolCategory.FILE,
    ...  # 22 entries
}
```

`_TOOL_CATEGORY` is a static mapping predating the `TOOL_REGISTRY` /
`classify_tool()` API. Production grep confirms zero external callers:
`classify_tool()` and `spec_for()` are used everywhere instead. The dict
is not in `__all__`. The module docstring on line 4 still lists it as a
"public symbol"; that line must be updated.

### Fix

1. Delete lines 489-519 (the section-header comment block, the `# DEPRECATED` comment, the `_TOOL_CATEGORY = {...}` dict, and the two trailing blank lines before `# Public API`).
2. Update the module docstring on line 4:

```python
# Before:
"""...public symbols (ToolCategory, CategoryDefaults, classify_tool, _TOOL_CATEGORY)
are preserved with unchanged semantics.
"""

# After:
"""...public symbols (ToolCategory, CategoryDefaults, classify_tool)
are preserved with unchanged semantics.
"""
```

No `__all__` change needed — `_TOOL_CATEGORY` was never listed there.

### Tests (3)

- `test_tool_category_dict_absent` — `assert not hasattr(hermes_cli.tui.tool_category, "_TOOL_CATEGORY")`
- `test_classify_tool_still_works` — `classify_tool("bash") == ToolCategory.SHELL`
- `test_spec_for_still_works` — `spec_for("read_file")` returns a `ToolSpec` with `.category == ToolCategory.FILE`

---

## Not removable now — Tracked items with blockers

### NR-1: Stub widgets (`ContextPanelStub`, `SplitTargetStub`)

> **Note:** `PlanPanelStub` was already deleted — the v2-pane-wiring spec
> (`2026-04-24-tui-v2-pane-wiring-spec.md`) is **IMPLEMENTED** (commit `c57f03c8`).
> `app.py` now mounts real `PlanPanel`; `plan_panel_stub.py` no longer exists.

**Files remaining:**
- `hermes_cli/tui/widgets/context_panel_stub.py`
- `hermes_cli/tui/widgets/split_target_stub.py`

**Why kept:** Both are actively mounted in `app.py`:
- `context_panel_stub.py` → `app.py:811-817` mounts `ContextPanelStub()` as
  right-pane content in layout=v2
- `split_target_stub.py` → `app.py:608-614` mounts `SplitTargetStub(id="split-target-stub")`
  unconditionally in compose

`ContextPanelStub` is verified in `tests/tui/test_pane_layout_compose.py:184`.

**Blocker for each:**
- `ContextPanelStub` → remove when R9 (context panel) is implemented
- `SplitTargetStub` → remove when layout=v2 split-target feature is implemented
  (no spec exists yet)

---

### NR-2: `input_widget.py` backward-compat shim

**File:** `hermes_cli/tui/input_widget.py`

**Why kept:** The shim re-exports `HermesInput`, `_sanitize_input_text`,
`_HISTORY_FILE`, and `subprocess`. The `subprocess` re-export specifically
exists so tests can patch `hermes_cli.tui.input_widget.subprocess` — 75
test files depend on this import path. 10 production files also import
`HermesInput` via the shim.

**What migration requires:**
- Update 10 production call sites to `from hermes_cli.tui.input.widget import HermesInput`
  (or `from hermes_cli.tui.input import HermesInput` if re-exported from `input/__init__.py`)
- Update all 75 test files that import `from hermes_cli.tui.input_widget import ...`
- Any tests that patch `hermes_cli.tui.input_widget.subprocess` must be
  updated to patch `hermes_cli.tui.input._constants.subprocess` or wherever
  `subprocess` is actually used

**Recommendation:** Low urgency. The shim works correctly and costs nothing.
Migrate only if there is a concrete reason (e.g., naming conflict or a test
that fails because of the shim). Track as backlog.

---

### NR-3: `overlays/_legacy.py`

**File:** `hermes_cli/tui/overlays/_legacy.py` (400+ lines)

**Why kept:** Despite the filename, this module contains actively used
production widgets:

- `SessionOverlay` — mounted in `app.py`; opened by `services/sessions.py:472`
- `ToolPanelHelpOverlay` — mounted in `app.py:660`; opened by
  `tool_panel/_actions.py:392` and `services/keys.py:208`
- `_SessionResumedBanner` — used within `SessionOverlay`
- `FIXTURE_CODE` + `_FIXTURE_BY_LANG` — imported by `overlays/config.py:497`
  for syntax demo in the config overlay
- Config helpers (`_cfg_read_raw_config` etc.) — imported by
  `overlays/config.py` and `overlays/__init__.py`

The "legacy" label refers to its origin as a holding area after R3 migration,
not to its current state. Renaming or moving this module is possible but
would require updating 3 import sites.

**Recommendation:** Rename to `_overlays_session.py` or similar in a
dedicated refactor PR when other overlay work is in progress. Not worth a
standalone PR.

---

### NR-4: `overlays/_aliases.py`

**File:** `hermes_cli/tui/overlays/_aliases.py` (165 lines)

**Why kept:** This module implements the R3 alias/proxy infrastructure — a
`_AliasMeta` metaclass and `register_config_aliases` / `register_interrupt_aliases`
functions that make `query_one(ConfigOverlay)` work regardless of whether the
caller uses the canonical or an alias name. It is imported by:
- `overlays/__init__.py:54`
- `overlays/config.py:27`
- `overlays/interrupt.py:998`
- `widgets/__init__.py:159`
- `session_widgets.py:256`
- `widgets/overlays.py:41`

**Recommendation:** Not removable without rewriting how the overlay query
system works. Keep indefinitely.

---

## Implementation order

1. **LC-1** only — 3 tests, zero risk, can be done in minutes.
2. NR-1/NR-2/NR-3: revisit after prerequisite specs are implemented.

---

## Test file layout

```python
# tests/tui/test_legacy_cleanup.py

class TestToolCategoryDictRemoved:  # 3 tests
    def test_tool_category_dict_absent(self): ...
    def test_classify_tool_still_works(self): ...
    def test_spec_for_still_works(self): ...

# Additional tests when NR items are resolved:
# class TestContextPanelStubRemoved:  # 2 tests (add after R9 context-panel spec)
# class TestSplitTargetStubRemoved:   # 2 tests (add after split-target spec)
# class TestInputWidgetShimRemoved:   # 3 tests (add after shim migration)
# Note: TestPlanPanelStubRemoved is superseded — stub already deleted (commit c57f03c8)

# Total for LC-1 now: 3 tests
```

The NR items are listed below as placeholder classes so the test file
structure is clear for future implementers.
