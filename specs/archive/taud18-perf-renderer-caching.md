# TAUD-18 — Performance: Renderer Caching + Import Hoisting Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** TB-M6, ANIM-9
**Test file:** `tests/tui/test_perf_renderer_caching.py`
**Estimated tests:** 3

---

## Summary

Two minor perf nits:
1. `tool_blocks/_block.py:_render_diff_line` round-trips through `pick_renderer` on every diff line. A 1000-line diff allocates 1000 `ToolPayload` objects and runs 1000 dispatch lookups.
2. `animation.py:240` imports `_log_lag` from inside the hot tick path on every slow frame.

Neither is on the critical path of a current bug, but both are trivial to fix and reduce GC pressure.

---

## TB-M6 — Use pre-built renderer map in `_render_diff_line`

### Context

`_render_diff_line` (line 220 of `tool_blocks/_block.py`) is the sole call site of `pick_renderer` inside that file. It is called once per line in the diff render loop at line 308. The existing code builds a `ToolPayload` object and calls `pick_renderer` on every call.

`body_renderers/__init__.py` already builds `_STREAMING_RENDERER_BY_CATEGORY` at import time — a `dict[ToolCategory, type[BodyRenderer]]` constructed once from the streaming-tier renderer list. Importing and using this dict reduces each call to an O(1) dict lookup and eliminates both the `ToolPayload` allocation and the `pick_renderer` dispatch.

**Alternative considered and rejected:** Adding a new module-level sentinel `_FILE_RENDERER_CLS` + getter function. This was rejected because `_STREAMING_RENDERER_BY_CATEGORY` already encodes the same information and is maintained in one place. A parallel sentinel would silently diverge if the renderer registry changes.

### Fix

**Step 1 — Add lazy module-level import of `_STREAMING_RENDERER_BY_CATEGORY` in `_block.py`.**

In `_block.py`, after the existing module-level constants (after `_DIFF_DEL_BG_FALLBACK` etc.), add:

```python
def _get_streaming_renderer_map() -> "dict":
    """Return the pre-built category→renderer map from body_renderers.

    Imported lazily to avoid a circular-import at module load (body_renderers
    imports ToolCallState from services/tools; _block imports from services/tools
    too, but the chain is acyclic when deferred to first call).
    """
    from hermes_cli.tui.body_renderers import _STREAMING_RENDERER_BY_CATEGORY
    return _STREAMING_RENDERER_BY_CATEGORY
```

The function caches nothing itself — `_STREAMING_RENDERER_BY_CATEGORY` is a module-level dict that is created once at `body_renderers` import time. The function is only a lazy-import shim; calling it repeatedly has negligible cost (Python's import system returns the cached module on every call after the first).

**Step 2 — Replace the body of `_render_diff_line` in `_block.py`.**

Delete the entire existing body of `_render_diff_line` (the five lazy imports, the `ToolPayload` allocation, the `pick_renderer` call, and the `isinstance`/`issubclass` guard) and replace with:

```python
def _render_diff_line(self, plain: str) -> "ConsoleRenderable | None":
    try:
        from hermes_cli.tui.tool_category import ToolCategory
        renderer_map = _get_streaming_renderer_map()
        renderer_cls = renderer_map.get(ToolCategory.FILE)
        if renderer_cls is None:
            return None
        renderer = renderer_cls(None, None)
        return renderer.render_diff_line(plain)
    except Exception:
        _log.exception("diff-line render failed")
        return None
```

Notes:
- `ToolPayload` is no longer constructed. `BodyRenderer.__init__` accepts `payload=None` (the parameter is `ToolPayload | None`, defaulting to `None`); `render_diff_line` in `FileRenderer` reads nothing from `self.payload`, so passing `None` is safe.
- `cls_result` (the second constructor argument) is also `None`; `FileRenderer.render_diff_line` does not use it.
- No `app` kwarg is passed to `render_diff_line`. The method calls `SkinColors.from_app(app)` where `app = kwargs.get("app")`, so `app=None` → `SkinColors.default()`. This is identical to the previous behaviour: the old `_render_diff_line` also passed no `app` to the renderer.
- The return type is widened from `"Text | None"` to `"ConsoleRenderable | None"` to match `FileRenderer.render_diff_line`'s declared return type (`ConsoleRenderable | None`). The existing call site at line 308 passes the result to `rl.write(content: Any)`, so no caller change is needed.
- The `from hermes_cli.tui.tool_category import ToolCategory` inside the try block is a one-time cost cached by Python's import system after the first call.

**Add `ConsoleRenderable` to the `TYPE_CHECKING` guard in `_block.py`:**

```python
if TYPE_CHECKING:
    from hermes_cli.tui.body_renderers.base import BodyRenderer
    from rich.console import ConsoleRenderable
```

(The existing `TYPE_CHECKING` import guard is on line 23 of `_block.py`. Add inside the existing `if TYPE_CHECKING:` block.)

**Imports to remove from the old `_render_diff_line` body** (these were lazy; they are now gone):

- `from hermes_cli.tui.body_renderers import pick_renderer` — removed entirely
- `from hermes_cli.tui.body_renderers import _STREAMING_EMPTY_CLS` — removed entirely
- `from hermes_cli.tui.body_renderers import FileRenderer` — removed entirely
- `from hermes_cli.tui.tool_payload import ToolPayload` — removed entirely
- `from hermes_cli.tui.tool_category import ToolCategory` — moved to new body (inside `try`)
- `from hermes_cli.tui.services.tools import ToolCallState` — removed entirely
- `from hermes_cli.tui.tool_panel.density import DensityTier` — removed entirely

### Thread safety

`_STREAMING_RENDERER_BY_CATEGORY` is built once at `body_renderers` import time and is read-only thereafter. `_render_diff_line` is called from the Textual event-loop thread (the diff render loop at line 308 is triggered from `_render_body`, which is called from `on_mount`). No lock is required.

### `FileRenderer.render_diff_line` payload usage

`FileRenderer.render_diff_line` (in `body_renderers/streaming.py`, line 365) accesses only `kwargs.get("app")` and the `plain` argument. It does not read `self.payload` or `self.cls_result`. Passing `None` for both constructor arguments is safe. Verification: grep `self.payload` and `self.cls_result` in `render_diff_line` returns zero results.

### Tests (2)

Both tests call `_render_diff_line` as an unbound method (i.e. call `ToolBlock._render_diff_line(block, plain)`) on a minimally constructed `ToolBlock`. Construct the block with:
```python
block = ToolBlock.__new__(ToolBlock)
```
and do not call `__init__` — `_render_diff_line` reads no instance state other than logging via `_log`.

- `test_render_diff_line_no_payload_allocation` — with `mock.patch("hermes_cli.tui.tool_payload.ToolPayload")` active, call `block._render_diff_line("--- a/foo.py\n")`; assert `mock_ToolPayload.call_count == 0` (no `ToolPayload` was instantiated).

- `test_render_diff_line_does_not_call_pick_renderer` — with `mock.patch("hermes_cli.tui.body_renderers.pick_renderer")` active, call `block._render_diff_line("--- a/foo.py\n")`; assert `mock_pick_renderer.call_count == 0`. Also assert the return value is not `None` — `FileRenderer.render_diff_line` handles `---` headers and should return a styled `Text`.

---

## ANIM-9 — Hoist `_log_lag` import

### Context

At `animation.py:240`, inside `AnimationClock.tick`, the slow-frame branch executes `from hermes_cli.tui.app import _log_lag` on every slow frame. Python caches module imports in `sys.modules`, so the import itself is cheap, but the attribute lookup on the `app` module still happens every slow frame. More importantly, the current import source (`hermes_cli.tui.app`) is the wrong module: `_log_lag` is defined in `hermes_cli.tui._app_utils`; `app.py` merely re-exports it. Importing from `app` inside `animation.py` creates a circular dependency risk (`animation.py` ← `app.py` ← `animation.py` via `AnimationClock`). Hoisting the import to module-top using the correct source module (`_app_utils`) eliminates both the repeated attribute lookup and the circular-import risk.

### Circular import analysis

`_app_utils.py` only imports `os` at module level (all other imports inside `_app_utils` are lazy, inside function bodies). `animation.py` importing from `_app_utils` at module top does not create a cycle: `_app_utils` does not import `animation`. The existing `animation.py ← app.py ← animation.py` cycle risk is eliminated by using `_app_utils` as the import source.

### Fix

**Step 1 — Add module-level import at the top of `animation.py`, after the existing stdlib imports:**

```python
try:
    from hermes_cli.tui._app_utils import _log_lag
except ImportError:  # guard against very-early import before package is fully loaded
    _log_lag = None  # type: ignore[assignment]
```

**Step 2 — Replace the hot-path import+call block in `AnimationClock.tick` (lines 239–248 of `animation.py`).**

Delete the entire `try` block:

```python
# DELETE (lines 239–248):
try:
    from hermes_cli.tui.app import _log_lag
    if slowest_ms > 8:
        slowest_name = self._sub_names.get(slowest_id, "?")
        detail = f" (slowest sub#{slowest_id} {slowest_name}: {slowest_ms:.1f}ms)"
    else:
        detail = ""
    _log_lag(f"anim_clock.tick took {_dt:.1f}ms ({n_subs} subs){detail}")
except Exception:
    _log.debug("AnimationClock.tick: _log_lag import/call failed", exc_info=True)
```

Replace with a None-guard (no try/except needed since import errors are handled at module load):

```python
if _log_lag is not None:
    if slowest_ms > 8:
        slowest_name = self._sub_names.get(slowest_id, "?")
        detail = f" (slowest sub#{slowest_id} {slowest_name}: {slowest_ms:.1f}ms)"
    else:
        detail = ""
    _log_lag(f"anim_clock.tick took {_dt:.1f}ms ({n_subs} subs){detail}")
```

**Imports to remove:** The per-call `from hermes_cli.tui.app import _log_lag` inside `tick` is deleted. No other import becomes obsolete.

### Tests (1)

- `test_log_lag_imported_at_module_load` — after `import hermes_cli.tui.animation as anim`, assert that the name `_log_lag` is bound at module level: `assert hasattr(anim, '_log_lag')` is `True`. Assert the value is either `None` (ImportError path) or callable: `assert anim._log_lag is None or callable(anim._log_lag)`. Do not assert which path was taken — the test environment may or may not have the full package available.

---

## Implementation order

1. TB-M6 (Steps 1–2 in order: `_get_streaming_renderer_map` helper, new `_render_diff_line` body + `TYPE_CHECKING` guard update).
2. ANIM-9 (Steps 1–2 in order: module-level import, tick block replacement).

No dependency between TB-M6 and ANIM-9; they touch different files (`tool_blocks/_block.py` and `animation.py` respectively).
