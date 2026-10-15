# Spec TDB-G: Skin / Theme Correctness
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-SK-1..H-SK-7, M-SK-1..M-SK-6

---

## Problem

Seven HIGH defects in the skin/theme system:

1. **H-SK-1** — `refresh_skin_consumers` swallows per-callback `Exception` without consumer identity in log. A broken consumer is wedged permanently with no diagnosis.

2. **H-SK-2** — `theme_manager.py:load()` groups `OSError` with `SkinError`/`SkinValidationError`. A genuine I/O error (permission denied, ENOSPC) is silently treated as a recoverable skin-load failure.

3. **H-SK-3** — `apply()` swallows `refresh_css()` failure. Consumer walk then runs against the OLD CSS state; skin loads but doesn't paint. No signal to caller.

4. **H-SK-4** — `is_runtime_css_var` filters `tool-glyph-*` but no producer in the codebase writes those keys. Either dead filter or missing producer.

5. **H-SK-5 + H-SK-6** — `check_for_changes` calls `refresh_skin_consumers()` TWICE (once via `apply()`, once explicitly). Double-walk on every hot-reload. The explicit call may also run off-loop (via watcher thread), making consumer callbacks unsafe.

6. **H-SK-7** — `load()` control flow has nested `except SkinValidationError: raise` blocks chaining to the outer handler. Rollback path accidentally coupled; hard to reason about.

---

## Success Criteria

- Broken skin consumer callbacks are identified by consumer identity in log; walk continues past failures.
- `OSError` in `load()` is handled separately from `SkinError`/`SkinValidationError` with distinct logging.
- `apply()` signals `refresh_css()` failure to caller (does not silently continue with stale CSS).
- `is_runtime_css_var` `tool-glyph-*` filter is either backed by a real producer or removed.
- `check_for_changes` calls `refresh_skin_consumers()` exactly once (via `apply()`).
- `check_for_changes` asserts/documents that it must run on the event loop.
- `load()` control flow has a single rollback path: redundant inner `except SkinValidationError: raise` chains are removed.
- `load_skin()` in `skin_loader.py` is deleted.
- `test_invariants.py` green; no regression in skin token discipline gates.

---

## Issues Catalogue

### G-1 (HIGH) — refresh_skin_consumers swallows without consumer identity
**File:** `hermes_cli/tui/services/theme.py:99-100`  
**Problem:** `except Exception: logger.warning("skin consumer callback failed", exc_info=True)` — `exc_info=True` is present but the callback identity (`cb` repr) is NOT included in the log message. A broken consumer is indistinguishable from any other.  

Note: the logger in this module is `logger` (not `_log`). Use `logger` in the fix.

**Fix:**
```python
        try:
            cb()
        except Exception:
            logger.warning("skin consumer %r failed; skipping", cb, exc_info=True)
```
Change only the message format string — no other logic changes.  
**Test:** `test_skin_consumer_failure_logged_with_identity` — register a failing consumer; trigger `refresh_skin_consumers()`; assert `logger.warning` was called with the consumer callable repr in the message string.

### G-2 (HIGH) — OSError grouped with SkinError
**File:** `hermes_cli/tui/theme_manager.py:597-598`  
**Problem:** `except (SkinError, SkinValidationError, OSError) as exc: log.warning(...)`. An ENOSPC or EPERM during skin load is treated identically to "this skin file has wrong tokens".  

Note: the bare `log` callable used at line 598 is a module-level logger alias (not `_log`). The replacement uses `_log` which is also defined at module level. Either is acceptable — use `_log` to match the surrounding code style.

**Fix:** Split the single except clause into two sequential handlers. The rollback block (lines 600-604) is **identical** in both paths — copy it verbatim to each branch:
```python
except (SkinError, SkinValidationError) as exc:
    _log.warning("[THEME] SKIN_LOAD_FAILED: %s: %s", p, exc)
    print(f"SKIN_LOAD_FAILED: {p}: {exc}", file=sys.stderr)
    # SKN5-13: rollback to pre-load state (H-2: both locks)
    with self._component_vars_lock:
        self._css_vars = _snap_css
        self._component_vars = _snap_comp
    self._swap_source(_snap_source, _snap_mtime, _snap_digest)
except OSError as exc:
    _log.warning("[THEME] SKIN_LOAD_IO_ERROR: %s: %s", p, exc, exc_info=True)
    print(f"SKIN_LOAD_FAILED: {p}: {exc}", file=sys.stderr)
    # SKN5-13: rollback to pre-load state (H-2: both locks)
    with self._component_vars_lock:
        self._css_vars = _snap_css
        self._component_vars = _snap_comp
    self._swap_source(_snap_source, _snap_mtime, _snap_digest)
```
The `except Exception` handler at lines 605-612 is unchanged (covers unexpected errors).  
**Test:** `test_skin_load_oserror_separate_log` — patch `ThemeManager._load_path` to raise `PermissionError`; call `tm.load(path)`; assert `_log.warning` called with message containing `"SKIN_LOAD_IO_ERROR"`, NOT `"SKIN_LOAD_FAILED"`.

### G-3 (HIGH) — apply() swallows refresh_css failure
**File:** `hermes_cli/tui/theme_manager.py:766-774`  
**Problem:**
```python
try:
    self._app.refresh_css()
except Exception as exc:
    _log.warning("[THEME] refresh_css failed", exc_info=True)
# continues unconditionally to refresh_skin_consumers — runs against OLD CSS
```
**Fix:**
```python
def apply(self) -> bool:
    """Push the loaded skin to the app via ``refresh_css()``.
    Returns True if CSS was refreshed successfully, False otherwise.
    On failure, skin consumers are NOT walked (they would see stale CSS state).
    """
    try:
        self._app.refresh_css()
    except Exception:
        _log.error("[THEME] refresh_css failed; skin loaded but CSS not applied", exc_info=True)
        return False
    try:
        from hermes_cli.tui.services.theme import refresh_skin_consumers
        refresh_skin_consumers()
    except Exception:
        _log.warning("[THEME] refresh_skin_consumers in apply() failed", exc_info=True)
    return True
```

**Caller audit** — all callers of `apply()` must be updated to handle the new `bool` return:

| Caller | File:Line | Required change |
|---|---|---|
| `apply_skin()` | `theme_manager.py:54` | Log warning if `apply()` returns False |
| `load()` success path | `theme_manager.py:595` | Log warning if `apply()` returns False |
| `load_skin()` | `theme_manager.py:755` | Log warning; still return True (skin did load) |
| `check_for_changes()` | `theme_manager.py:864` | Log warning; return True (load succeeded even if CSS refresh failed) |
| `_apply_hot_reload_payload()` | `theme_manager.py:930` | Log warning if `apply()` returns False |
| `_do_refresh_runtime_skin_consumers()` | `services/theme.py:172` | Log warning if `apply()` returns False |
| `_apply_override_dict()` | `services/theme.py:354` | Log warning; still return True from that branch |

None of the callers should propagate a `False` return as a hard failure — they should log a warning and continue, since the skin state was successfully loaded even if CSS painting was delayed.

**Test:** `test_apply_returns_false_on_refresh_css_failure` — mock `self._app.refresh_css` to raise `RuntimeError`; call `tm.apply()`; assert False returned and `refresh_skin_consumers` NOT called.

### G-4 (HIGH) — is_runtime_css_var dead filter
**File:** `hermes_cli/tui/theme_manager.py:130-136`  
**Problem:** `is_runtime_css_var` strips any key starting with `"tool-glyph-"` but no code path in the codebase writes `tool-glyph-*` keys to the CSS variables dict.

Confirmed zero producers via grep:
```
$ grep -rn "tool-glyph-" hermes_cli/tui/
hermes_cli/tui/theme_manager.py:133:    SKN2-14: single source of truth for the tool-glyph- exclusion predicate,
hermes_cli/tui/theme_manager.py:136:    return name.startswith("tool-glyph-")
```
Only the predicate itself appears — no site writes `tool-glyph-*` CSS variables.

**Fix:** Delete the `tool-glyph-*` predicate. Replace the function body with `return False` (no keys are currently runtime-only):
```python
def is_runtime_css_var(name: str) -> bool:
    """Return True if name is a runtime-only CSS variable (excluded from CSS tokenizer).

    SKN2-14: currently no runtime-only keys exist; returns False for all inputs.
    Reserved for future use if animation keys need excluding from the tokenizer.
    """
    return False
```
**Test:** `test_is_runtime_css_var_returns_false` — call `is_runtime_css_var("tool-glyph-foo")` and `is_runtime_css_var("any-key")`; assert both return False. Run `test_skin_token_discipline.py` to confirm no gate references the old predicate behaviour.

### G-5 (HIGH) — Double refresh_skin_consumers in check_for_changes
**File:** `hermes_cli/tui/theme_manager.py:864-867`  
**Problem:**
```python
self.apply()              # line 864 — calls refresh_skin_consumers internally
from hermes_cli.tui.services.theme import refresh_skin_consumers
refresh_skin_consumers()  # line 865-866 — called again explicitly
```
`apply()` already calls `refresh_skin_consumers()` internally (SKN5-2). The explicit call on line 866 doubles the consumer walk on every hot-reload via the event-loop polling path.

**Thread safety verification:** `check_for_changes()` (line 843) is documented as "event-loop safe" and is only called from the event loop (e.g. via `set_interval`). The background `_watch_loop()` does NOT call `check_for_changes` — it uses `_is_changed()` + `call_from_thread` to dispatch `_apply_hot_reload_payload` onto the app thread. Therefore, adding a main-thread assertion to `refresh_skin_consumers` will not break any existing call path.

**Fix:**
1. Delete lines 865-866 (the explicit `from ... import refresh_skin_consumers` + `refresh_skin_consumers()` call) from `check_for_changes()`.
2. Add a main-thread assertion at the top of `refresh_skin_consumers()` in `services/theme.py`:
```python
def refresh_skin_consumers() -> None:
    import threading
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError(
            "refresh_skin_consumers must run on the Textual event loop thread"
        )
    ...  # existing body unchanged
```
3. Update `check_for_changes` docstring to explicitly state: "Must be called on the event loop thread."

**Test:** `test_refresh_skin_consumers_called_once_on_check` — set `tm._source_path` to a real Path; patch `tm._source_path.stat()` to return a stat result with `st_mtime_ns` differing from `tm._source_mtime_ns`; patch `tm._load_path` to be a no-op; patch `hermes_cli.tui.services.theme.refresh_skin_consumers`; call `tm.check_for_changes()`; assert the patched `refresh_skin_consumers` was called exactly once (via `apply()`).

### G-6 (HIGH) — load() nested raise chains
**File:** `hermes_cli/tui/theme_manager.py:565-594`  
**Problem:** The inner try block at lines 568-594 contains a nested `try/except SkinValidationError: raise` at lines 573-584, which re-raises into the outer handler. This creates two exception-propagation paths to the same handler — hard to reason about and prone to double-rollback if lines 585-594 also raise.

**Actual structure (simplified):**
```python
try:                                         # outer (line 565)
    self._load_path(p)                       # line 566
    try:                                     # overrides try (line 568)
        overrides = read_skin_overrides()
        try:                                 # inner (line 573)
            validate_skin_payload(...)
        except SkinValidationError:
            raise                            # re-raises to outer handler
        self._apply_overrides(overrides)
    except SkinValidationError:
        raise                                # re-raises to outer handler
    except Exception:
        _log.debug(...)                      # swallows non-validation errors
    self.apply()
    return True
except (SkinError, SkinValidationError, OSError) as exc:   # line 597 — rollback
    ...
```

**Fix:** Remove the two inner `except SkinValidationError: raise` blocks. `SkinValidationError` propagates to the outer handler naturally without them:
```python
try:                                         # outer (line 565)
    self._load_path(p)
    try:                                     # overrides try — keep, but remove inner re-raises
        overrides = read_skin_overrides()
        with self._component_vars_lock:
            _base_comp = dict(self._component_vars)
        validate_skin_payload(              # if this raises SkinValidationError, propagates to outer
            {"component_vars": {**_base_comp,
                                **(overrides.get("component_vars") or {})},
             "vars": overrides.get("vars", {})},
            source="skin_overrides",
            warn_missing=False,
        )
        self._apply_overrides(overrides)
    except SkinValidationError:
        raise                              # KEEP this one — needed to escape the outer except Exception swallow below
    except Exception:
        _log.debug("[THEME] skin_overrides apply failed — overrides discarded ...", exc_info=True)
    self.apply()
    return True
except (SkinError, SkinValidationError, OSError) as exc:   # rollback (updated by G-2)
    ...
```

The innermost `try/except SkinValidationError: raise` block (lines 573-584) is deleted. The outer overrides `except SkinValidationError: raise` (line 586-587) must be **retained** because the `except Exception` handler at lines 588-594 would otherwise swallow a `SkinValidationError` raised by `validate_skin_payload`.

After G-2 is applied, the outer catch becomes two separate handlers (`SkinError/SkinValidationError` and `OSError`) as specified there.

**Test:** `test_skin_load_validation_rollback` — mock `validate_skin_payload` to raise `SkinValidationError`; call `tm.load(path)`; assert rollback state restored (css_vars/component_vars reverted to snapshot) and rollback called exactly once (no double-rollback).

### G-7 (MED) — load_skin() dead function drifted
**File:** `hermes_cli/tui/skin_loader.py:138-177`  
**Problem:** `load_skin()` in `skin_loader.py` returns only `css_vars`; `load_skin_full()` returns both. `load_skin()` has already drifted from `load_skin_full` (missing collision-warning logic). Nothing calls `skin_loader.load_skin()` in the main codebase.

**Caller confirmation:** The pattern `load_skin[^_]` matches several sites, but they are all `ThemeManager.load_skin(name)` — a completely separate method that bridges the CLI skin registry. The `skin_loader.load_skin` function is only defined and documented; never imported or called outside of `skin_loader.py` itself.

To confirm zero callers of `skin_loader.load_skin` specifically:
```
$ grep -rn "from hermes_cli.tui.skin_loader import load_skin\b\|skin_loader\.load_skin" hermes_cli/
(no output)
$ grep -rn "^from hermes_cli.tui import skin_loader" hermes_cli/
(confirm no wildcard imports that could pull it in)
```

**Fix:** Delete `load_skin()` (lines 138-177 in `skin_loader.py`). Do not add a delegation wrapper — callers that need only `css_vars` should use `load_skin_full(path)[0]`.

**Test:** No new test needed. Run `grep -rn "skin_loader\.load_skin\b\|from.*skin_loader import load_skin\b" hermes_cli/` to confirm zero callers after deletion. Run `test_invariants.py` to confirm no gate references the deleted symbol.

### G-8 (MED) — shimmer-dim/spinner-shimmer-dim deprecation not enforced
**File:** `hermes_cli/tui/theme_manager.py:188` (`validate_skin_payload`), `hermes_cli/tui/services/spinner.py:93-94`  
**Problem:** `spinner-shimmer-dim` is deprecated (TOK-11) but old skins that set only `spinner-shimmer-dim` don't automatically get `shimmer-dim`. The inline fallbacks in `spinner.py` duplicate defaults rather than relying on the aliasing.

**Payload structure note:** `validate_skin_payload` receives a structured dict with keys `"component_vars"` and `"vars"` — NOT a flat CSS-var dict. The alias must target `payload["vars"]` (the raw CSS-variable section where `shimmer-dim` and `spinner-shimmer-dim` live).

**Mutation safety:** `validate_skin_payload` receives a plain `dict` assembled at each call site (not a cached or frozen object). Mutating `payload["vars"]` in-place is safe.

**Fix:**
1. In `validate_skin_payload` at `hermes_cli/tui/theme_manager.py:188`, add an alias block before the main validation loop:
```python
# TOK-11: alias deprecated spinner-shimmer-dim → shimmer-dim for old skins
_vars = payload.get("vars", {})
if isinstance(_vars, dict) and "spinner-shimmer-dim" in _vars and "shimmer-dim" not in _vars:
    _vars["shimmer-dim"] = _vars["spinner-shimmer-dim"]
```
2. In `services/spinner.py:93-94`, simplify the fallback — `shimmer-dim` is now guaranteed to be populated via the alias when `spinner-shimmer-dim` was set, so the inner `.get("spinner-shimmer-dim", "#555555")` fallback is redundant. Keep the `"#555555"` literal fallback for skins with neither token:
```python
_shimmer_dim = _cvars.get("shimmer-dim") or _cvars.get("spinner-shimmer-dim", "#555555")  # il-hex-1-exempt: CSS var fallback default
```
This preserves backward compatibility for skins loaded without going through `validate_skin_payload` (e.g. emergency fallback path).

**Test:** `test_spinner_shimmer_alias` — call `validate_skin_payload({"vars": {"spinner-shimmer-dim": "#111111"}, "component_vars": {}})` ; assert `payload["vars"]["shimmer-dim"] == "#111111"` after the call. Also call with neither key present; assert `"shimmer-dim"` is not injected (no spurious injection).

---

## Implementation Order

1. G-5 (delete duplicate refresh call — immediate hot-reload fix, one-line delete)
2. G-4 (remove dead tool-glyph filter after grep confirms zero producers)
3. G-7 (delete dead load_skin function)
4. G-1 (consumer identity in log)
5. G-3 (apply() return value on refresh_css failure)
6. G-2 (split OSError from SkinError)
7. G-6 (flatten load() control flow)
8. G-8 (shimmer-dim alias)

---

## Tests Required

| Test | File | Key assertion |
|---|---|---|
| `test_skin_consumer_failure_logged_with_identity` | `tests/tui/test_skin_token_discipline.py` | `logger.warning` called with consumer callable repr in message |
| `test_skin_load_oserror_separate_log` | `tests/tui/test_skin_token_discipline.py` | `_log.warning` called with `"SKIN_LOAD_IO_ERROR"` on `PermissionError`; NOT `"SKIN_LOAD_FAILED"` |
| `test_apply_returns_false_on_refresh_css_failure` | `tests/tui/test_skin_token_discipline.py` | `apply()` returns False; `refresh_skin_consumers` NOT called |
| `test_refresh_skin_consumers_called_once_on_check` | `tests/tui/test_skin_token_discipline.py` | patched `refresh_skin_consumers` called exactly once after `check_for_changes()` triggers reload |
| `test_skin_load_validation_rollback` | `tests/tui/test_skin_token_discipline.py` | rollback state restored exactly once; no double-rollback |
| `test_is_runtime_css_var_returns_false` | `tests/tui/test_skin_token_discipline.py` | `is_runtime_css_var("tool-glyph-foo")` and `is_runtime_css_var("any-key")` both return False |
| `test_spinner_shimmer_alias` | `tests/tui/test_skin_token_discipline.py` | `shimmer-dim` present after `validate_skin_payload` when only `spinner-shimmer-dim` supplied; absent when neither supplied |
