# TAUD-8 — Tool Footer Fallback Preserves cls_result + Logs Action Errors

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-H1, TB-H2, TB-G2
**Test files:** `tests/tui/test_tool_footer_fallback.py` (+9), `tests/tui/test_invariants.py` (+1 gate)
**Estimated tests:** 10

---

## Summary

Two HIGH bugs in `tool_panel/_footer.py`:
1. Action handler exceptions are re-raised after a user-visible "Action failed" flash but the underlying traceback is never logged. "See log for details" contract is violated.
2. When a renderer build fails, the substituted `FallbackRenderer` is constructed with a fresh `ClassificationResult(TEXT, 0.0)` — dropping the original classification's `_user_forced` and `_low_confidence_disclosed` flags. KO-2 (user-forced kind disclosure) and M6 (low-confidence caption) silently disappear.

This spec also adds invariant gate TB-G2 to permanently prevent re-introduction of the cls_result-loss bug.

---

## TB-H1 — Log action handler exception before re-raise

### Problem

`tool_panel/_footer.py:682`. Current code (actual):

```python
try:
    handler()
except Exception:
    if getattr(panel, "is_mounted", False):
        panel._flash_header("Action failed", tone="error")
    raise
```

No log call between flash and re-raise. If an upstream handler catches the re-raise, the traceback is gone forever.

### Fix

```python
try:
    handler()
except Exception:
    _log.exception("tool panel action %r failed", method_name)
    if getattr(panel, "is_mounted", False):
        panel._flash_header("Action failed (see log)", tone="error")
    raise
```

Add `_log.exception` before the flash, unconditionally (logging doesn't require `is_mounted`).
Preserve the existing `is_mounted` guard around the flash.
Change flash text to include "(see log)" to satisfy the "See log for details" contract.
`method_name` is in scope at this site (assigned at line 670).

### Tests (2)

- `test_action_exception_logged_before_flash` — patch a panel action to raise; assert `_log.exception` called with marker; assert flash text contains "(see log)".
- `test_action_exception_still_reraises` — assert exception still propagates to caller (no behavior change beyond logging).

---

## TB-H2 — Preserve cls_result on fallback substitution

### Problem

Three sites in `tool_panel/_footer.py` substitute `FallbackRenderer(_dummy_cls)` on renderer failure:
- `:312` (build_widget failure)
- `:351` (slow_kill path)
- `:368` (`_render_in_worker` failure)

`_dummy_cls = ClassificationResult(kind=ResultKind.TEXT, confidence=0.0)`. Drops `_user_forced` and `_low_confidence_disclosed`. The KO-2 disclosure caption (user explicitly chose this kind) and M6 low-confidence caption silently vanish.

### Fix

Sites 1 (`:312`) and 3 (`:368`) use the local variable `renderer = self._renderer`:

```python
# `:312` build_widget failure (renderer is local):
widget = FallbackRenderer(renderer.payload, renderer.cls_result).build_widget(density=tier, clamp_rows=clamp)

# `:368` _render_in_worker failure (renderer is local):
widget = FallbackRenderer(renderer.payload, renderer.cls_result).build_widget(density=tier, clamp_rows=clamp)
```

Site 2 (`:351`) is in `_slow_kill` which has no local `renderer` variable — use `self._renderer` directly:

```python
# `:351` _slow_kill path:
fallback = FallbackRenderer(self._renderer.payload, self._renderer.cls_result).build_widget(
    density=self._last_tier, clamp_rows=_clamp_for_tier(self._last_tier)
)
```

In all three cases drop the `_dummy_cls` local and its `ClassificationResult`/`ResultKind` import.
`renderer.cls_result` is guaranteed non-None at all three sites — the renderer instance exists and has already been classified before any of these except blocks fire.

### Tests (4)

- `test_fallback_preserves_user_forced_flag` — build a renderer with `cls_result._user_forced=True`, force `build_widget` to raise; assert resulting `FallbackRenderer.cls_result._user_forced` is True.
- `test_fallback_preserves_low_confidence_flag` — same for `_low_confidence_disclosed`.
- `test_slow_kill_path_preserves_cls_result` — exercise `:351` path; assert preservation.
- `test_render_in_worker_path_preserves_cls_result` — exercise `:368` path; assert preservation.

---

## TB-G2 — Invariant gate prevents regression

Add to `tests/tui/test_invariants.py`:

```python
def _tb_g2_func_name(node: ast.expr) -> str:
    """Return the bare name of a Call's func, or '' if it can't be resolved."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _tb_g2_refs_cls_result(node: ast.expr) -> bool:
    """True if an AST expression references an attribute/name called cls_result."""
    if isinstance(node, ast.Attribute) and node.attr == "cls_result":
        return True
    if isinstance(node, ast.Name) and node.id == "cls_result":
        return True
    return False


def test_ilfallback_1_cls_result_preserved():
    """Every FallbackRenderer(...) call in _footer.py must pass cls_result.

    Covers all three fallback sites: two inside except blocks (:312, :368)
    and one in _slow_kill (:351) which is not an except handler.
    """
    src = Path("hermes_cli/tui/tool_panel/_footer.py").read_text()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _tb_g2_func_name(node.func) == "FallbackRenderer":
            args_and_kw = list(node.args) + [kw.value for kw in node.keywords]
            assert any(_tb_g2_refs_cls_result(a) for a in args_and_kw), (
                f"FallbackRenderer at line {node.lineno} "
                "must receive cls_result (TB-G2 / TB-H2)"
            )
```

### Tests (3)

- `test_ilfallback_1_passes_on_current_source` — assert gate passes against the fixed source.
- `test_ilfallback_1_catches_dummy_cls_regression` — write a temp file with `FallbackRenderer(_dummy_cls)` inside an except, point gate at it, assert gate fails.
- `test_ilfallback_1_allows_cls_result_kwarg` — gate accepts both positional and `cls_result=` kwarg forms.

---

## Implementation order

1. TB-H1 (one-site change).
2. TB-H2 (three-site change).
3. TB-G2 (gate; should pass on day-1 against the fixed source).
