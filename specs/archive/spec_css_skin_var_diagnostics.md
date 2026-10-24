# Skin/CSS-Var Diagnostic Logging + Lint Gate (SPEC-CSS)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** SKIN-H1, SVC-H1 (populate_slash_commands swallow), SVC-H2 (play_effects_blocking), STAT-M2, OVERLAY-CTOR-WATCH-SWALLOW, THEME-REFRESH-EXCEPT-TUPLE, SKIN-L1
**Test file:** `tests/tui/test_skin_var_diagnostics.py` + extension to `tests/tui/test_invariants.py`
**Estimated tests:** 14

---

## Summary

`get_css_variables()` is the documented-fragile DESIGN.md SkinPayload contract surface, called from at least 4 lifecycle-critical sites (AssistantNameplate, StatusBar, DrawbrailleOverlay, ThemeService). Three of those sites currently `except Exception: pass` with no log. Skin hot-swap can fail silently and leave widgets stuck on stale colors — exactly the failure class IL-1..IL-8 was designed to prevent for tools, but the skin contract has no equivalent gate. This spec adds `_log.warning(..., exc_info=True)` at every swallow site and an `IL-S1` invariant test that lints `get_css_variables()` callsites for the log pattern.

---

## CSS-1 — AssistantNameplate × 4 sites swallow `get_css_variables()` failures

### Problem

`hermes_cli/tui/widgets/__init__.py:1029-1030, 1037-1040, 1067-1069, 1075-1077` — four bare-fallback sites across two methods (`_resolve_tier_colors` at lines 1029-1030 and 1037-1040; `set_tier` at lines 1067-1069 and 1075-1077):

```python
try:
    vars_ = self.app.get_css_variables()
    self._tier_color = vars_.get(...)
except Exception:
    pass  # falls through to default hex; no log
```

A skin hot-swap that breaks `get_css_variables()` (component var key collision, theme corruption) silently keeps stale colors. The user sees "the new skin didn't apply" with nothing to grep.

### Fix

At each of the four `except Exception: pass` sites, replace with:

- Lines 1029-1030 (`_resolve_tier_colors`, first var block):
  ```python
  except Exception:
      _log.warning("AssistantNameplate._resolve_tier_colors: skin var resolve failed (block 1)", exc_info=True)
      # Fall through to _DEFAULT_TIER_HEX
  ```
- Lines 1037-1040 (`_resolve_tier_colors`, second var block):
  ```python
  except Exception:
      _log.warning("AssistantNameplate._resolve_tier_colors: skin var resolve failed (block 2)", exc_info=True)
      # Fall through to _DEFAULT_TIER_HEX
  ```
- Lines 1067-1069 (`set_tier`, first var block):
  ```python
  except Exception:
      _log.warning("AssistantNameplate.set_tier: skin var resolve failed (block 1)", exc_info=True)
      # Fall through to _DEFAULT_TIER_HEX
  ```
- Lines 1075-1077 (`set_tier`, second var block):
  ```python
  except Exception:
      _log.warning("AssistantNameplate.set_tier: skin var resolve failed (block 2)", exc_info=True)
      # Fall through to _DEFAULT_TIER_HEX
  ```

If `import logging; _log = logging.getLogger(__name__)` is not already present at the top of `hermes_cli/tui/widgets/__init__.py`, add it.

### Tests (3)

- `test_nameplate_logs_warning_on_get_css_variables_exception` — patch `app.get_css_variables` to raise `RuntimeError`; call `_resolve_tier_colors()`; assert `_log.warning` was called at least once with `exc_info` truthy.
- `test_nameplate_falls_back_to_default_hex_after_log` — after the patched exception, assert `self._tier_color` equals `_DEFAULT_TIER_HEX`.
- `test_nameplate_set_tier_logs_on_failure` — patch `app.get_css_variables` to raise; call `set_tier("primary")`; assert `_log.warning` was called at least once with `exc_info` truthy.

---

## CSS-2 — `populate_slash_commands` swallows all errors silently (SVC-H1)

### Problem

`hermes_cli/tui/services/theme.py:259-260`. Outer `except Exception: pass` with no log. If `COMMAND_REGISTRY` iteration or `HermesInput.set_slash_*` raises, slash-command autocomplete is empty for the whole session.

### Fix

```python
except Exception:
    _log.warning("populate_slash_commands failed; slash autocomplete may be empty", exc_info=True)
```

If `import logging; _log = logging.getLogger(__name__)` is not already present at the top of `hermes_cli/tui/services/theme.py`, add it.

### Tests (1)

- `test_populate_slash_commands_logs_on_failure` — patch `COMMAND_REGISTRY.__iter__` to raise `RuntimeError`; call `populate_slash_commands()`; assert `_log.warning` was called with `exc_info` truthy.

---

## CSS-3 — `play_effects_blocking` returns False without log (SVC-H2)

### Problem

`hermes_cli/tui/services/io.py:240-243`:

```python
try:
    return future.result(timeout=...)
except Exception:
    return False  # silent
```

User-blocking call with no diagnostic.

### Fix

```python
except concurrent.futures.TimeoutError:
    _log.warning("play_effects_blocking: timed out waiting for effects future")
    return False
except Exception:
    _log.warning("play_effects_blocking: future failed", exc_info=True)
    return False
```

If `import concurrent.futures` is not already present in `hermes_cli/tui/services/io.py`, add it. If `import logging; _log = logging.getLogger(__name__)` is not already present, add it too.

### Tests (2)

- `test_play_effects_blocking_logs_timeout` — supply a `Future` that raises `concurrent.futures.TimeoutError` on `.result()`; call `play_effects_blocking(future)`; assert `_log.warning` was called with a message containing `"timed out"` and no `exc_info`.
- `test_play_effects_blocking_logs_other_exception` — supply a `Future` that raises `ValueError` on `.result()`; call `play_effects_blocking(future)`; assert `_log.warning` was called with `exc_info` truthy.

---

## CSS-4 — `StatusBar._get_key_color` swallows `get_css_variables` (STAT-M2)

### Problem

`hermes_cli/tui/widgets/status_bar.py:283-288`. The class at this location is `StatusBar` (file is `status_bar.py`); the method is `_get_key_color`:

```python
try:
    vars_ = self.app.get_css_variables()
    return vars_.get(key, fallback)
except Exception:
    return fallback  # no log
```

### Fix

```python
except Exception:
    _log.debug("StatusBar._get_key_color: css var lookup failed for %r", key, exc_info=True)
    return fallback
```

DEBUG (not WARNING) because `_get_key_color` is called on every render — emitting WARNING on every render failure would flood the log.

If `import logging; _log = logging.getLogger(__name__)` is not already present at the top of `hermes_cli/tui/widgets/status_bar.py`, add it.

### Tests (1)

- `test_statusbar_get_key_color_logs_at_debug_on_failure` — patch `app.get_css_variables` to raise `RuntimeError`; call `_get_key_color("some-key", "#fallback")`; assert return value is `"#fallback"` and `_log.debug` was called with `exc_info` truthy.

---

## CSS-5 — DrawbrailleOverlay `watch_color/_b/_multi` × 3 sites silently swallow (OVERLAY-CTOR-WATCH-SWALLOW)

### Problem

`hermes_cli/tui/drawbraille_overlay.py:612-631`. Three reactive watchers (`watch_color`, `watch_color_b`, `watch_color_multi`) each have `try: ... except Exception: pass` with comment-only justification ("renderer not ready"). A real `_resolve_color` failure on bad input → stale color forever, no log.

Additionally, `_has_nameplate` at `drawbraille_overlay.py:899-902` has a single bare `except Exception: pass` that conflates expected `NoMatches` (overlay not mounted) with unexpected failures.

### Fix

**Watchers (lines 612-631) — replace each `except Exception: pass` with:**
```python
except Exception:
    _log.debug("watch_color: resolve failed for %r", value, exc_info=True)
```
Use the correct watcher name in the log message for each: `watch_color`, `watch_color_b`, `watch_color_multi`. DEBUG severity — these fire on every reactive change, so WARNING would spam.

**`_has_nameplate` (lines 899-902) — replace the single `except Exception: pass` with:**
```python
except NoMatches:
    return False  # overlay not mounted yet — expected during startup
except Exception:
    _log.debug("_has_nameplate: unexpected DOM error", exc_info=True)
    return False
```

No other sites at these line numbers exist in this section; the above two groups cover all fixes for CSS-5.

If `import logging; _log = logging.getLogger(__name__)` is not already present at the top of `hermes_cli/tui/drawbraille_overlay.py`, add it.

### Tests (2)

- `test_watch_color_logs_on_resolve_failure` — patch `_resolve_color` to raise `ValueError` on one watcher; trigger the reactive attribute change; assert `_log.debug` was called with `exc_info` truthy.
- `test_has_nameplate_narrow_swallow_for_nomatches` — verify that a `NoMatches` exception returns `False` without calling `_log.debug`; verify that any other `Exception` returns `False` and calls `_log.debug` with `exc_info` truthy.

---

## CSS-6 — `services/theme.py` `except (NoMatches, Exception): pass` (THEME-REFRESH-EXCEPT-TUPLE)

### Problem

`hermes_cli/tui/services/theme.py:204-205`:

```python
except (NoMatches, Exception):
    pass
```

`Exception` makes `NoMatches` redundant AND swallows everything. Project rule: every `except` must log, re-raise, or have an explicit justifying comment.

### Fix

Split into two handlers:

```python
except NoMatches:
    pass  # overlay not mounted yet — expected during early startup
except Exception:
    _log.warning("services.theme: refresh failed unexpectedly", exc_info=True)
```

`_log.warning(..., exc_info=True)` is used here (consistent with the other unexpected-exception sites in this spec) rather than `_log.exception`, because a theme-refresh failure is recoverable — the theme will be re-attempted on the next event — and does not warrant ERROR severity.

If `import logging; _log = logging.getLogger(__name__)` is not already present at the top of `hermes_cli/tui/services/theme.py`, add it (it may already be present from the CSS-2 fix above, since both fixes are in the same file).

### Tests (1)

- `test_theme_refresh_logs_on_unexpected_exception` — the handler at `theme.py:204-205` is inside the method that performs the theme refresh (the containing method name must be confirmed from the source; the test patches it accordingly). Patch the inner code to raise `ValueError`; call the containing method; assert `_log.warning` was called with `exc_info` truthy. In a second assertion, verify that raising `NoMatches` instead does NOT call `_log.warning`.

  **Note for implementer:** before writing this test, check `theme.py` around line 204 to confirm the enclosing method name (likely `refresh_theme` or similar) and pass that name in the patch target.

---

## CSS-7 — `_builtin_skin_to_css` silently drops keys when `_hex` returns None (SKIN-L1)

### Problem

`hermes_cli/tui/theme_manager.py:391-470`. The `_cv` helper skips falsy values without logging. A skin lacking `ui_accent` (and all other color keys) silently produces a CSS dict of defaults with no indication that built-in color derivation found nothing usable.

### Fix

After the `_cv` calls that populate the returned `dict`, count how many values in the returned dict are non-`None` (i.e. were successfully derived). If the count is zero — meaning every `_cv(...)` call returned `None` — log:

```python
result = {k: v for k, v in _cv_pairs if v is not None}
if not result:
    _log.debug(
        "_builtin_skin_to_css: skin %r produced no usable color keys; CSS vars will use defaults",
        skin.name,
    )
return result
```

The exact local variable names must match the actual code in `theme_manager.py:391-470`. The requirement is: check the return value (or the dict being built) and emit one `_log.debug` call if it contains zero entries. The implementer should adapt the check to fit the actual code structure without guessing invented variable names.

For the skin identifier in the log message, use `getattr(skin, "name", repr(skin))` so the log call does not itself raise if `SkinPayload` lacks a `.name` attribute.

If `import logging; _log = logging.getLogger(__name__)` is not already present at the top of `hermes_cli/tui/theme_manager.py`, add it.

### Tests (1)

- `test_builtin_skin_logs_when_all_keys_missing` — construct a minimal `SkinPayload` with no color fields set (all `None`/empty); call `_builtin_skin_to_css(skin)`; assert `_log.debug` was called with a message containing `"no usable color keys"`.

---

## IL-S1 — Invariant gate: `get_css_variables()` calls must log on exception

### Problem

The contract surface has no enforcement gate; future code can re-introduce bare swallows.

### Fix

Add `tests/tui/test_invariants.py::TestSkinDiagnostics::test_il_s1_get_css_variables_calls_log_on_failure`.

**Scope:** Walk all `*.py` files under `hermes_cli/tui/` recursively, excluding files under `tests/`.

**Algorithm:**
1. Parse each file with `ast.parse`. Collect every `ast.Call` node where the called function is an `ast.Attribute` with `attr == "get_css_variables"`.
2. For each such call, walk the AST upward (using a parent-map built via `ast.walk` before the search) to find the innermost enclosing `ast.Try` node. If no enclosing `ast.Try` exists (the call is unguarded), record it as a **violation** with reason `"get_css_variables() called outside try/except"`.
3. For each `handler` in that `Try.handlers`: a handler **passes** if it contains at least one `ast.Call` to `_log.warning`, `_log.exception`, `_log.error`, or `_log.debug` with `exc_info=True` in its keyword args, OR to `_log.exception` (which captures the traceback implicitly regardless of `exc_info`).
4. A handler that contains only `ast.Pass` (no log call) **fails** unless the source text of that handler's body (read via `ast.get_source_segment` or `tokenize`) contains a comment matching `# il-s1:` followed by a non-empty reason string on the same line as the `pass`.
5. The test fails (with an assertion error listing each violating file, line, and handler) if any `get_css_variables` call has a bare-swallow handler that lacks the exemption comment.

**Note on comment detection:** Python's `ast` module does not preserve comment nodes. The `# il-s1:` exemption must be detected by reading the raw source lines for the handler range and scanning for the comment pattern — not via AST traversal alone.

### Tests (3)

- `test_il_s1_passes_on_compliant_call` — write a synthetic source string containing a `get_css_variables()` call inside a `try/except Exception` that calls `_log.warning(..., exc_info=True)`; run the gate's checker function; assert no violations returned.
- `test_il_s1_rejects_bare_swallow` — write a synthetic source string with a bare `except Exception: pass` around a `get_css_variables()` call (no comment); assert the checker returns exactly one violation.
- `test_il_s1_honors_exemption_comment` — write a synthetic source string with `except Exception: pass  # il-s1: expected during shutdown`; assert the checker returns zero violations.

---

## Implementation order

1. **CSS-1** first — Nameplate is the highest-visibility surface and the first thing users see.
2. **CSS-2 + CSS-3** — short app-level patches.
3. **CSS-4 + CSS-5 + CSS-6 + CSS-7** — pattern-aligned cleanup; small and safe.
4. **IL-S1** last — gate lands once all known violators are clean.

---

## Test file layout

```python
# tests/tui/test_skin_var_diagnostics.py

class TestNameplateSkinDiagnostics: ...   # 3
class TestSlashCommandLogging: ...         # 1
class TestPlayEffectsLogging: ...          # 2
class TestStatusBarKeyColor: ...           # 1
class TestDrawbrailleWatchers: ...         # 2
class TestThemeRefreshSplit: ...           # 1
class TestBuiltinSkinFallback: ...         # 1
# Total: 11

# tests/tui/test_invariants.py (extension)
class TestSkinDiagnostics: ...             # 3
# Total: 3

# Grand total: 14
```

Tests use `caplog` (pytest builtin) for log assertions; widget tests mount only the affected widget via `Pilot`.
