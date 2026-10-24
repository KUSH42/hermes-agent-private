# Preview worker + call_from_thread re-mount guard spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** LIFE-H3, LIFE-M5
**Test file:** `tests/tui/test_preview_worker_and_remount_guard.py`
**Estimated tests:** 8

---

## Summary

`PreviewPanel._load_preview` is `@work(thread=True)` but catches only `OSError`. `ValueError` (NUL-containing path), `TypeError` (comparator failure during sort), or any other exception silently kills the worker — symptom: missing preview, no log. Separately, three `call_from_thread` callbacks in `overlays/_legacy.py` (lines 243, 449) and `overlays/config.py` (line 481) don't re-check `is_mounted` on the event-loop side; if the overlay is dismissed between work-start and marshal-arrival, callbacks call `query_one(...)` on a detached widget and the error is swallowed silently.

---

## LIFE-H3 — _load_preview worker narrow catch

### Problem

`hermes_cli/tui/preview_panel.py:158-207` (`_load_preview`, decorator at line 158, outer
`except OSError` at lines 205-207):

```python
@work(thread=True, exclusive=True, group="preview")
def _load_preview(self, abs_path: str) -> None:
    worker = get_current_worker()
    if worker.is_cancelled:
        return
    try:
        # ... Path(abs_path), stat, iterdir, open, decode ...
    except OSError as e:             # line 205 — current
        if not worker.is_cancelled:
            self.post_message(self.PlainReady(abs_path, f"(cannot read: {e})"))
```

`Path(abs_path)` with a NUL byte raises `ValueError`. `sorted(path.iterdir(), key=...)` at
line 169 raises `TypeError` if the comparator receives a non-comparable entry. Both bypass
the `OSError` catch — the worker dies silently with no log and no preview update.

Note: the module already has `_log = logging.getLogger(__name__)` at line 33; no new logger
import is needed.

### Fix

Wrap the entire existing try/except in an outer bare-`Exception` handler
(`preview_panel.py`, function body starting at line 159):

```python
@work(thread=True, exclusive=True, group="preview")
def _load_preview(self, abs_path: str) -> None:
    worker = get_current_worker()
    if worker.is_cancelled:
        return
    try:
        try:
            # ... existing body unchanged (Path(), stat, iterdir, open, decode,
            #     post_message calls) ...
        except OSError as e:
            if not worker.is_cancelled:
                self.post_message(self.PlainReady(abs_path, f"(cannot read: {e})"))
    except Exception:
        _log.exception("_load_preview crashed for path=%r", abs_path)
        if not worker.is_cancelled:
            self.post_message(self.PlainReady(abs_path, "(preview crashed — see log)"))
```

The inner `OSError` path is unchanged — it still routes to `PlainReady` with the specific
error text. The outer `Exception` handler matches the TAUD-1 worker-hardening pattern
(log + best-effort user notification).

### Behavior table

| Exception raised        | Handler       | `_log` call           | `PlainReady` text              |
|-------------------------|---------------|-----------------------|--------------------------------|
| `OSError`               | inner         | none (existing)       | `"(cannot read: {e})"`        |
| `ValueError` (NUL path) | outer         | `exception(...)`      | `"(preview crashed — see log)"` |
| `TypeError` (sort)      | outer         | `exception(...)`      | `"(preview crashed — see log)"` |
| Any other `Exception`   | outer         | `exception(...)`      | `"(preview crashed — see log)"` |
| Worker cancelled        | n/a (returns) | none                  | none                           |

### Tests (4)

- `test_load_preview_value_error_logged` — patch `hermes_cli.tui.preview_panel.Path` to raise `ValueError`; call `_load_preview("bad\x00path")` via a synchronous wrapper that captures `post_message` and `_log.exception`; assert `_log.exception` was called once and `post_message` was called with a `PlainReady` whose `.text` contains `"preview crashed"`.
- `test_load_preview_type_error_logged` — patch `builtins.sorted` to raise `TypeError` (preview_panel uses the builtin directly; `builtins.sorted` is the correct patch target); assert `_log.exception` called once and `post_message` called with a `PlainReady` whose `.text` contains `"preview crashed"`.
- `test_load_preview_oserror_uses_existing_error_path` — regression: patch `Path.open` to raise `OSError("disk full")`; assert `post_message` called with `PlainReady` whose `.text` == `"(cannot read: disk full)"`; assert `_log.exception` NOT called.
- `test_load_preview_crash_surfaces_user_message` — patch `Path` to raise `RuntimeError("boom")`; assert `post_message` called with `PlainReady(abs_path, "(preview crashed — see log)")` (exact text match).

---

## LIFE-M5 — call_from_thread callbacks miss is_mounted re-check

### Problem

There are exactly three `call_from_thread` sites across `overlays/`:

1. `hermes_cli/tui/overlays/_legacy.py:243` — `_load_sessions` worker dispatches `_render_rows`:
   ```python
   self.app.call_from_thread(self._render_rows, sessions)
   ```
2. `hermes_cli/tui/overlays/_legacy.py:449` — `_run_delete_worker` dispatches `_after_delete_failure`:
   ```python
   self.app.call_from_thread(self._after_delete_failure, session, original_idx)
   ```
3. `hermes_cli/tui/overlays/config.py:481` — `_fetch_provider_models` worker dispatches `_populate_model_list`:
   ```python
   self.app.call_from_thread(self._populate_model_list, provider, current_model)
   ```

If the overlay is dismissed between worker enqueue and event-loop dispatch, the callback
runs on a detached widget. `_render_rows` calls `query_one("#sess-scroll")` (line 258) —
a `NoMatches` guard exists there (lines 258-260) that happens to bail early, but this is
coincidental; other queries in the same method body are unguarded. `_after_delete_failure`
calls `query_one("#sess-footer")` (line 456) and `query_one("#sess-confirm")` (line 460).
`_populate_model_list` calls `query_one("#co-model-current")` (line 431) and
`query_one("#co-model-list")` (line 435).

The guard pattern `if not self.is_mounted: return` is already established in
`config.py:260` (`watch_active_tab`) and `_legacy.py:215, 746`. The three callback
methods above are missing it.

No other `call_from_thread` sites exist in `overlays/` as of this spec date.

### Fix

Add `if not self.is_mounted: return` as the first statement of each of the three
callbacks (before any existing logic):

**`_legacy.py` — `_render_rows` (line 254):**
```python
def _render_rows(self, sessions: list[dict], *, preserve_idx: int | None = None) -> None:
    if not self.is_mounted:
        return
    # ... existing body unchanged ...
```

**`_legacy.py` — `_after_delete_failure` (line 451):**
```python
def _after_delete_failure(self, session: dict, idx: int) -> None:
    if not self.is_mounted:
        return
    # ... existing body unchanged ...
```

**`config.py` — `_populate_model_list` (line 406):**
```python
def _populate_model_list(
    self,
    provider: str,
    current_model: str,
    configured_models: list[str] | None = None,
) -> None:
    if not self.is_mounted:
        return
    # ... existing body unchanged ...
```

### Tests (4)

- `test_render_rows_returns_when_unmounted` — build a `types.SimpleNamespace` stub with `is_mounted=False`, `query_one=Mock()`; call `_render_rows.__func__(stub, [])`; assert `stub.query_one` never called.
- `test_populate_model_list_returns_when_unmounted` — same pattern: stub with `is_mounted=False`; call `_populate_model_list.__func__(stub, "openai", "gpt-4o")`; assert `stub.query_one` never called.
- `test_after_delete_failure_returns_when_unmounted` — same pattern: stub with `is_mounted=False`; call `_after_delete_failure.__func__(stub, {}, 0)`; assert `stub.query_one` never called.
- `test_remount_guard_pattern_applied_to_all_call_from_thread_callbacks` — AST sweep: parse `overlays/_legacy.py` and `overlays/config.py`; for each of the three methods (`_render_rows`, `_after_delete_failure`, `_populate_model_list`) assert the first statement in the body is an `If` node whose test is `UnaryOp(Not, Attribute(self, "is_mounted"))` and whose body is a single `Return` node.

---

## Implementation order

1. LIFE-H3 — outer `Exception` wrapper in `preview_panel.py` (matches TAUD-1 pattern, isolated, no callers to update).
2. LIFE-M5 — `is_mounted` guard added to three callback methods in `overlays/` (mechanical one-liner each, no logic change).
3. Write `test_remount_guard_pattern_applied_to_all_call_from_thread_callbacks` last — AST gate starts green only after step 2 is complete.

---

## Test file layout

```python
# tests/tui/test_preview_worker_and_remount_guard.py

class TestLoadPreviewExceptionCoverage: ...   # 4 tests
#   test_load_preview_value_error_logged
#   test_load_preview_type_error_logged
#   test_load_preview_oserror_uses_existing_error_path
#   test_load_preview_crash_surfaces_user_message

class TestCallFromThreadRemountGuards: ...    # 4 tests
#   test_render_rows_returns_when_unmounted
#   test_populate_model_list_returns_when_unmounted
#   test_after_delete_failure_returns_when_unmounted
#   test_remount_guard_pattern_applied_to_all_call_from_thread_callbacks

# Total: 8 tests
```

All tests use `types.SimpleNamespace` stubs or direct mock patching. No full app run
required — all affected code paths can be exercised via unbound method calls.
