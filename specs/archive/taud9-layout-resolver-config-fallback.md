# TAUD-9 — Layout Resolver Config Fallback Spec

**Status:** APPROVED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-M1
**Test file:** `tests/tui/test_layout_resolver_config_fallback.py`
**Estimated tests:** 3

---

## Summary

`_read_hero_min_width_config` in `tool_panel/layout_resolver.py` had a bug
where the `except` path returned implicit `None`, causing
`TypeError: '<' not supported between 'int' and 'NoneType'` in
`_compute_tier` at the `inp.width < self._hero_min_width` comparison.
The fix (return `THRESHOLDS["HERO_MIN_WIDTH"]` on failure) is already
present in the production code. This spec exists to lock in regression
tests that prevent the fix from being silently reverted.

---

## TB-M1 — Return THRESHOLDS default on config-load failure

### Problem

Before the fix, `_read_hero_min_width_config` (`tool_panel/layout_resolver.py`,
current lines 514–523) could return `None` when the `except` branch was
reached without an explicit return:

```python
# BROKEN (pre-fix form — do not reintroduce):
def _read_hero_min_width_config() -> int:
    try:
        from hermes_cli.config import load_config
        cfg = load_config()
        v = cfg.get("display", {}).get("tool_hero_min_width", THRESHOLDS["HERO_MIN_WIDTH"])
        return int(v)
    except Exception:
        _log.debug("hero_min_width config read failed", exc_info=True)
        # Missing return — implicit None propagates to _compute_tier
```

`ToolBlockLayoutResolver.__init__` stores the result as `self._hero_min_width: int`
and `_compute_tier` uses it in `inp.width < self._hero_min_width`, producing
`TypeError` at runtime when `_hero_min_width` is `None`.

### Fix

The canonical form (already live at `tool_panel/layout_resolver.py:514–523`):

```python
def _read_hero_min_width_config() -> int:
    try:
        from hermes_cli.config import load_config
        cfg = load_config()
        v = cfg.get("display", {}).get("tool_hero_min_width", THRESHOLDS["HERO_MIN_WIDTH"])
        return int(v)
    except Exception:
        # Config may be unavailable in test envs; fall back to default.
        _log.debug("hero_min_width config read failed", exc_info=True)
        return THRESHOLDS["HERO_MIN_WIDTH"]
```

No production-code change is required. The tests below act as regression
guards for this exact shape.

### Behavior table

| Input condition | Expected return value |
|---|---|
| `load_config()` raises any `Exception` | `THRESHOLDS["HERO_MIN_WIDTH"]` (currently `100`) |
| `load_config()` returns config with `tool_hero_min_width = "abc"` (non-int) | `THRESHOLDS["HERO_MIN_WIDTH"]` (currently `100`) |
| `load_config()` returns config with `tool_hero_min_width = "42"` | `42` (int) |

### Tests (3)

- `test_returns_default_on_config_load_failure` — patch `load_config` to
  raise `RuntimeError`; assert `_read_hero_min_width_config()` returns
  `THRESHOLDS["HERO_MIN_WIDTH"]`.
- `test_returns_default_on_invalid_int` — patch `load_config` to return
  `{"display": {"tool_hero_min_width": "abc"}}`; assert returns
  `THRESHOLDS["HERO_MIN_WIDTH"]`.
- `test_returns_config_value_when_valid` — patch `load_config` to return
  `{"display": {"tool_hero_min_width": "42"}}`; assert returns `42`.

---

## Implementation order

1. **TB-M1** — write the three tests above; no production code change needed.

---

## Test file layout

```python
# tests/tui/test_layout_resolver_config_fallback.py

from unittest.mock import patch
from hermes_cli.tui.tool_panel.layout_resolver import (
    _read_hero_min_width_config,
    THRESHOLDS,
)


class TestHeroMinWidthConfigFallback:  # 3 tests
    def test_returns_default_on_config_load_failure(self): ...
    def test_returns_default_on_invalid_int(self): ...
    def test_returns_config_value_when_valid(self): ...

# Total: 3 tests
```

All tests use `unittest.mock.patch` targeting
`hermes_cli.config.load_config`. Because `load_config` is imported lazily
inside the function body (not at module top-level), patching the canonical
source module is the correct approach — the local name is resolved fresh on
each call, so patching the `layout_resolver` module namespace would have no
effect. No full app runs required.
