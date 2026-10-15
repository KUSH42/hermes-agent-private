# Skin / Theme / TCSS — AUD4-SK Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-SK2-1..2, M-SK2-1..3, M-SK2-5, L-SK2-1..3 (M-SK2-4 collapses into H-SK2-1; L-SK2-4 dropped — stale; see HEAD note below)
**Test file:** `tests/tui/test_aud4_sk_fixes.py`
**Estimated tests:** ~16
**Repo HEAD:** `fc7975c38`

---

## Summary

Close the remaining skin / theme / TCSS issues surfaced by AUD4 against
`docs/project_skin_palette_spec.md`. Two HIGHs centralise `_css_variables_cache`
invalidation at the single `ThemeManager.apply()` chokepoint (H-SK2-1, also
collapses M-SK2-4) and replace the broken `tm.refresh_css()` call (which never
existed on `ThemeManager`) with `tm.apply()` in the config-overlay preview /
revert paths (H-SK2-2). MEDs widen the `spinner-shimmer-dim → shimmer-dim`
alias to `component_vars` (M-SK2-1), reject `$-ref` values in the `vars:` block
(M-SK2-2 — same single-level-resolution pitfall as
`reference_single_level_css_var.md`), wrap config-overlay skin snapshot/revert
in `_component_vars_lock` (M-SK2-3), and relocate `populate_slash_commands` /
`populate_skills` out of `ThemeService` (M-SK2-5 hygiene). LOWs migrate two
remaining consumers off the deprecated `running-indicator-dim-color` (L-SK2-1),
include the var name in the 3-digit-shorthand warning (L-SK2-2), and tighten
`_HEX_SHAPE_RE` to require leading `#` (L-SK2-3).

L-SK2-4 (`hermes.tcss` `rev-search-accent` TODO) was dropped on HEAD
verification — the TODO comment is not present at any line of `hermes.tcss` at
`fc7975c38` (`grep -n "rev-search-accent" hermes_cli/tui/hermes.tcss` returns
nothing); already-fixed-on-arrival.

Two new invariant gates are added to `tests/tui/test_invariants.py`:

- **G1 cache invalidation reachability** (AST gate): every write site of
  `HermesApp._css_variables_cache = …` other than the bare-`None` invalidation
  itself must be reachable from `ThemeManager.apply()` (i.e. the only writer
  on the population side is `get_css_variables()`; the only invalidator should
  be `apply()` plus the existing `ThemeService._refresh_runtime_skin_consumers`).
- **G2 `ThemeManager` method-exists**: any external caller-site that names a
  method on a `ThemeManager` instance (examples: `tm.apply`, `tm.load_skin`, `tm.load_dict`, `tm.load`, `tm.start_hot_reload`, `tm.stop_hot_reload` — note `tm.refresh_css` is removed by H-SK2-2) must resolve to an actual
  attribute of `ThemeManager`. AST-grep the codebase for `tm.<name>(` and
  `_theme_manager.<name>(`; assert each `<name>` is in
  `dir(ThemeManager)`. This catches the H-SK2-2 class of silent-skip bugs.

---

## H-SK2-1 — Skin hot-reload leaves `HermesApp._css_variables_cache` stale (collapses M-SK2-4)

### Problem

`HermesApp.get_css_variables()` (`hermes_cli/tui/app.py:2503-2522`) memoises
the merged dict in `self._css_variables_cache` (`app.py:2509-2521`). The cache
is invalidated **only** in
`ThemeService._refresh_runtime_skin_consumers()` (`services/theme.py:215-218`):

```python
# services/theme.py:215-218
_app = self.app
if _app is not None:
    _app._css_variables_cache = None
self.app.call_after_refresh(self._do_refresh_runtime_skin_consumers)
```

Every other path that mutates `ThemeManager._css_vars` / `_component_vars`
skips this invalidator:

1. **Hot-reload watcher path:**
   `_watch_loop → safe_call_from_thread(_apply_hot_reload_payload)` →
   `_apply_hot_reload_payload` (`theme_manager.py:930-955`) writes both dicts
   and calls `self.apply()`. `apply()` calls `self._app.refresh_css()` and
   `refresh_skin_consumers()` — **neither touches the cache** (`refresh_css()`
   is a Textual method that does not know about our cache; `refresh_skin_consumers`
   walks consumer callbacks but does not reach into `app._css_variables_cache`).
2. **Direct `tm.load_skin(name)` path:** `overlays/config.py:776` and `:894`
   call `tm.load_skin(name)` directly when `apply_named_skin` is not present
   on `app`. `load_skin` writes both dicts (lines 761-762) and
   calls `self.apply()` — same gap.
3. **Emergency-fallback path:** `load_with_fallback` (`theme_manager.py:668-688`)
   calls `_apply_overrides` then `refresh_skin_consumers()` directly, **without
   `apply()`**. Cache stays stale (this is M-SK2-4 — collapses here).
4. **`load_dict` path:** `load_dict` (`theme_manager.py:693-719`) writes both
   dicts but does not call `apply()` afterwards (it only updates state). It
   relies on the outer caller (`ThemeService.apply_skin`) to call
   `_refresh_runtime_skin_consumers`. If anything else calls `load_dict`
   directly, cache stays stale.

After any of (1)–(4), every caller of `app.get_css_variables()` (every
`SkinColors.from_app`, every `tier_accents` lookup, every component re-render)
reads the pre-reload merged dict until the next explicit `apply_skin` /
`apply_named_skin`.

### Fix

Centralise invalidation in `ThemeManager`. Add a single helper and call it from
every state-mutating path:

```python
# theme_manager.py — inside ThemeManager class, near apply()

def _invalidate_app_css_cache(self) -> None:
    """Clear HermesApp._css_variables_cache so the next get_css_variables()
    returns a freshly merged dict.  Called from every path that mutates
    self._css_vars / self._component_vars.
    """
    app = self._app
    if app is None:
        return
    try:
        # Setting to None is the documented invalidation sentinel
        # (see app.py:2509 — `is not None` re-population guard).
        app._css_variables_cache = None
    except AttributeError:  # il-ex-1-exempt: app stub during early-construction has no slot yet — safe to skip; next get_css_variables call will populate
        pass
```

Then call it at the **start** of `apply()` (covers normal load, hot-reload,
`load_skin` direct, `load_dict`, and any future entry point that goes through
`apply()`):

```python
def apply(self) -> bool:
    # G1: clear App-level merged-dict cache BEFORE refresh_css so any
    # synchronous lookup during the CSS rebuild sees a fresh merge.
    self._invalidate_app_css_cache()
    try:
        self._app.refresh_css()
    except Exception:
        _log.error("[THEME] refresh_css failed; skin loaded but CSS not applied", exc_info=True)
        return False
    # ... existing refresh_skin_consumers() walk unchanged ...
```

For the **emergency-fallback path** in `load_with_fallback`
(`theme_manager.py:668-688`), which deliberately does not call `apply()`
(`self._app` may be mid-construction), add an explicit invalidation after
`_apply_overrides`:

```python
# theme_manager.py:672 — inside emergency block, after self._apply_overrides(overrides)
try:
    self._apply_overrides(overrides)
    # G1: emergency path bypasses apply(); invalidate cache explicitly so
    # the (rare) caller that hits the app after emergency fallback sees the
    # overrides merged in.
    self._invalidate_app_css_cache()
except Exception:
    _log.debug(...)
```

For `load_dict` (`theme_manager.py:693-719`), which writes state but does not
call `apply()` (callers chain through `ThemeService.apply_skin →
_refresh_runtime_skin_consumers`), also call `_invalidate_app_css_cache` after
the dict writes so any consumer that calls `app.get_css_variables()` between
`load_dict` and the next `apply()` sees the new state:

```python
# theme_manager.py:716-720
with self._component_vars_lock:
    self._css_vars = {str(k): str(v) for k, v in d.items()}
    self._component_vars = updated
self._invalidate_app_css_cache()  # G1
self.stop_hot_reload()
self._swap_source(None)
```

Keep the existing `ThemeService._refresh_runtime_skin_consumers` invalidation
(`services/theme.py:217`) — it covers the
`apply_skin`/`apply_named_skin` paths where `apply()` may run after a deferred
`call_after_refresh` (early invalidation is needed for synchronous callers
between `apply_skin` return and the deferred refresh).

### Behavior table

| Path | Before fix | After fix |
|------|------------|-----------|
| `apply_skin(dict)` → `load_dict` | invalidated via ThemeService | invalidated twice (early + apply); idempotent |
| `apply_named_skin` → `load_skin` → `apply` | invalidated via ThemeService | same + apply() invalidates again; idempotent |
| Hot-reload watcher → `_apply_hot_reload_payload` → `apply` | **stale** | invalidated in `apply()` |
| `overlays/config.py:776/894` → `tm.load_skin` direct | **stale** | invalidated in `apply()` (inside `load_skin`) |
| `load_with_fallback` emergency branch | **stale** | invalidated explicitly after `_apply_overrides` |
| `load_dict` direct (no ThemeService wrapper) | **stale** | invalidated after dict writes |
| Test stubs where `app._css_variables_cache` slot is absent | AttributeError | swallowed silently (helper guards) |

### Tests (4)

- `test_hot_reload_invalidates_app_css_cache` — populate cache via
  `app.get_css_variables()`; invoke
  `tm._apply_hot_reload_payload(path, {"primary": "#abcdef"}, {})` with
  `tm._source_path = path`; assert `app._css_variables_cache is None`.
- `test_load_skin_direct_invalidates_cache` — call `tm.load_skin("hermes")`
  directly (bypassing `ThemeService`); assert `app._css_variables_cache is
  None` after the call (because `apply()` is reached).
- `test_emergency_fallback_invalidates_cache` — prime the cache; call
  `tm.load_with_fallback(configured=Path("/does/not/exist"))` with no
  bundled default; assert cache cleared after `emergency` returns.
- `test_load_dict_invalidates_cache` — prime cache; call
  `tm.load_dict({"primary": "#abcdef"})`; assert
  `app._css_variables_cache is None`.

---

## H-SK2-2 — `tm.refresh_css()` called on ThemeManager (no such method); silent no-op via `hasattr` guard

### Problem

Two sites in `overlays/config.py` call `tm.refresh_css()` after mutating
`tm._css_vars` / `tm._component_vars`:

```python
# overlays/config.py:727-728 (_revert_skin_preview_if_any)
if hasattr(tm, "refresh_css"):
    tm.refresh_css()

# overlays/config.py:740-741 (_preview_syntax_theme)
if hasattr(tm, "refresh_css"):
    tm.refresh_css()
```

**`ThemeManager` has no `refresh_css` method** (verified at HEAD `fc7975c38`:
`grep -n "def refresh_css\|def apply" hermes_cli/tui/theme_manager.py` shows
only `def apply` at line 771 and `self._app.refresh_css()` at 783). The
`hasattr` guards silently skip the call. Visible symptoms:

- Opening config overlay → previewing a skin → hitting Esc to revert: dicts
  are restored but no CSS refresh fires; user keeps seeing the preview palette
  until the next unrelated refresh trigger.
- Typing in the syntax picker mutates `_css_vars` but no refresh fires.

### Fix

Replace `tm.refresh_css()` with `tm.apply()` at both sites (`apply()` walks
consumers and triggers the app `refresh_css`). Drop the
`hasattr(tm, "refresh_css")` guards (they were masking a bug). Keep an
`apply` existence check as a belt-and-braces guard for test stubs that pass
a partial mock, but log at WARNING when it is missing — silent skip is exactly
what got us here:

```python
# overlays/config.py:715-730 (_revert_skin_preview_if_any)
def _revert_skin_preview_if_any(self) -> None:
    tm = getattr(self.app, "_theme_manager", None)
    if tm is None or not self._snap_css_vars:
        return
    try:
        if hasattr(tm, "_css_vars"):
            tm._css_vars.clear()
            tm._css_vars.update(self._snap_css_vars)
        if hasattr(tm, "_component_vars"):
            tm._component_vars.clear()
            tm._component_vars.update(self._snap_component_vars)
        if hasattr(tm, "apply"):
            tm.apply()
        else:
            _log.warning("_revert_skin_preview_if_any: tm has no apply(); CSS not refreshed")
    except Exception:
        _log.warning("_revert_skin_preview_if_any: CSS restore failed", exc_info=True)
```

```python
# overlays/config.py:732-744 (_preview_syntax_theme)
def _preview_syntax_theme(self, theme: str) -> None:
    try:
        tm = getattr(self.app, "_theme_manager", None)
    except Exception:  # il-ex-1-exempt: getattr on app stub may raise AttributeError; fallback to tm=None preserves render path
        tm = None
    if tm is not None and hasattr(tm, "_css_vars"):
        try:
            tm._css_vars["preview-syntax-theme"] = theme  # il-skin-1-exempt: direct internal write to config-overlay managed css_vars; not a consumer lookup
            if hasattr(tm, "apply"):
                tm.apply()
            else:
                _log.warning("_preview_syntax_theme: tm has no apply(); syntax preview will not refresh")
        except Exception:
            _log.debug("syntax preview tm.apply(%r) failed", theme, exc_info=True)
    self._render_syntax_fixture(theme)
```

### G2 invariant gate

In `tests/tui/test_invariants.py`, add `test_theme_manager_method_exists`:
AST-scan production `hermes_cli/tui/` for any attribute access of the form
`tm.<name>(` or `self._theme_manager.<name>(` or
`self.app._theme_manager.<name>(`; collect the unique `<name>` set; assert
each is in `dir(ThemeManager)` (excluding dunders). This catches the H-SK2-2
class permanently — adding a new `tm.foo()` call where `foo` does not exist
fails the gate.

### Tests (3)

- `test_revert_skin_preview_calls_apply` — patch `tm.apply` on a stub;
  trigger `_revert_skin_preview_if_any` with a non-empty snapshot; assert
  `tm.apply.called` is True.
- `test_preview_syntax_theme_calls_apply` — same shape for syntax preview.
- `test_g2_theme_manager_method_exists_gate` — invariant gate: assert every
  `tm.<name>(` call in production resolves to a real `ThemeManager` attribute;
  inject a fake site that calls `tm.bogus_method_xyz()` into a tmp file via
  AST round-trip; assert the gate flags it.

---

## M-SK2-1 — `spinner-shimmer-dim → shimmer-dim` alias only handles `vars:` block, not `component_vars:`

### Problem

TOK-11 deprecated `spinner-shimmer-dim` in favour of `shimmer-dim`. The
validator in `theme_manager.py:206-209` aliases only inside `payload["vars"]`:

```python
# theme_manager.py:206-209
_vars = payload.get("vars", {})
if isinstance(_vars, dict) and "spinner-shimmer-dim" in _vars and "shimmer-dim" not in _vars:
    _vars["shimmer-dim"] = _vars["spinner-shimmer-dim"]
```

Skin authors conventionally place tokens under `component_vars:` (the
documented surface — `docs/example-skin.yaml:243-273`). A user who writes
`component_vars: {spinner-shimmer-dim: "#aaa"}` lands the override under
`spinner-shimmer-dim` only; `shimmer-dim` resolves to its default `#555555`.
Spinner shimmer (`services/spinner.py:105`) falls back to
`spinner-shimmer-dim` so spinner itself renders the override; but
`attachment-chip-shimmer-dim` and other shimmer consumers that resolve
`shimmer-dim` directly silently ignore the user override.

### Fix

Run the same alias on `payload.get("component_vars", {})` before the
type-check loop at line 217:

```python
# theme_manager.py:206-216 (replace existing alias block)
_vars = payload.get("vars", {})
if isinstance(_vars, dict) and "spinner-shimmer-dim" in _vars and "shimmer-dim" not in _vars:
    _vars["shimmer-dim"] = _vars["spinner-shimmer-dim"]

cv_raw = payload.get("component_vars", {})
if isinstance(cv_raw, dict) and "spinner-shimmer-dim" in cv_raw and "shimmer-dim" not in cv_raw:
    cv_raw["shimmer-dim"] = cv_raw["spinner-shimmer-dim"]
```

The alias is intentionally one-way (`spinner-shimmer-dim → shimmer-dim`):
if both keys are present, the explicit `shimmer-dim` wins.

### Tests (1)

- `test_component_vars_spinner_shimmer_dim_aliased_to_shimmer_dim` — call
  `validate_skin_payload({component_vars: {spinner-shimmer-dim: "#abcdef"}})`;
  assert the mutated payload now has `component_vars["shimmer-dim"] == "#abcdef"`.

---

## M-SK2-2 — `vars:` block accepts `$-ref` values; silently resolves to fallback at render time

### Problem

`validate_skin_payload` skips `$-ref` values in the `vars:` block entirely
(`theme_manager.py:246-253`):

```python
_HEX_SHAPE_RE = re.compile(r"^#?[0-9a-fA-F]{3,8}$")
_DOLLAR_REF_RE = re.compile(r"^\$")
for vk, vv in vars_block.items():
    if not isinstance(vv, str):
        continue
    if _DOLLAR_REF_RE.match(vv):
        continue   # ← silent acceptance
    if _HEX_SHAPE_RE.match(vv):
        try:
            _validate_hex(...)
```

A skin author writing `vars: {info: "$primary"}` produces
`_css_vars["info"] = "$primary"`. At render time:

- `SkinColors._get("info", fallback)` (`body_renderers/_grammar.py:185-195`)
  gets `"$primary"`, fails `_hex_re.match`, returns `fallback` — neon cyan
  default.
- `color_utils._resolve_color` (`color_utils.py:114-149`) gets the raw
  `$primary`; the resolver only handles `value.startswith("$")` at the
  top level (call site) — once `$primary` is **stored as the value** of an
  already-resolved CSS var, it is treated as a literal string and falls
  back to `#00d7ff` per `reference_single_level_css_var.md`.

Same single-level resolution pitfall documented in
`reference_single_level_css_var.md` for `component_vars`. The `vars:` block
opened a parallel hole.

### Fix

Reject `$-ref` values in the `vars:` block. Drop the `_DOLLAR_REF_RE` skip
and let `_HEX_SHAPE_RE` plus `_validate_hex` reject `$primary` (it fails
both):

```python
# theme_manager.py:246-259 (replace)
_HEX_SHAPE_RE = re.compile(r"^#[0-9a-fA-F]{3,8}$")  # L-SK2-3: require leading #
for vk, vv in vars_block.items():
    if not isinstance(vv, str):
        continue
    if vv.startswith("$"):
        raise SkinValidationError(
            f"{source}.vars.{vk}: $-ref values are not supported in the vars: block "
            f"(got {vv!r}); the merged-dict resolver is single-level and would "
            f"silently fall back to a default. Use a literal hex value, or define "
            f"the cross-reference in component_vars where the resolver runs."
        )
    if _HEX_SHAPE_RE.match(vv):
        _validate_hex(f"{source}.vars.{vk}", vv)
```

Note: M-SK2-2 fixes the `$-ref` rejection; L-SK2-3 tightens the same regex
to require leading `#`. Apply both as one edit.

### Tests (2)

- `test_dollar_ref_in_vars_rejected` — call
  `validate_skin_payload({vars: {info: "$primary"}})`; expect
  `SkinValidationError` whose message mentions `$-ref` and the key `info`.
- `test_hex_value_in_vars_still_accepted` — call
  `validate_skin_payload({vars: {info: "#abcdef"}})`; no error raised.

---

## M-SK2-3 — Skin-preview revert / snapshot bypasses `_component_vars_lock`; races hot-reload watcher

### Problem

`ThemeManager._component_vars_lock` (`theme_manager.py:514-515`) guards
`_css_vars` + `_component_vars` against torn reads from the hot-reload
watcher thread. The config-overlay snapshot path reads both dicts without
taking the lock:

```python
# overlays/config.py:610-613 (_take_skin_snapshot)
tm = getattr(self.app, "_theme_manager", None)
if tm is not None:
    self._snap_css_vars = dict(getattr(tm, "_css_vars", {}))
    self._snap_component_vars = dict(getattr(tm, "_component_vars", {}))
```

And the revert path mutates them without the lock:

```python
# overlays/config.py:721-726 (_revert_skin_preview_if_any)
if hasattr(tm, "_css_vars"):
    tm._css_vars.clear()
    tm._css_vars.update(self._snap_css_vars)
if hasattr(tm, "_component_vars"):
    tm._component_vars.clear()
    tm._component_vars.update(self._snap_component_vars)
```

If `_apply_hot_reload_payload` runs in parallel (it acquires
`_component_vars_lock` at L948), the snapshot or revert can observe / produce
a half-written dict — the exact S-1 / S-9 torn-state window
`_component_vars_lock` exists to prevent.

### Fix

Wrap both blocks in `with tm._component_vars_lock:`. Guard the lock
acquisition with `hasattr(tm, "_component_vars_lock")` for stub-compat:

```python
# overlays/config.py:606-613 (_take_skin_snapshot)
def _take_skin_snapshot(self) -> None:
    cfg = _cfg_read_raw_config()
    self._snap_skin_name = cfg.get("display", {}).get("skin", "hermes")
    self._current_skin = self._snap_skin_name
    tm = getattr(self.app, "_theme_manager", None)
    if tm is not None:
        lock = getattr(tm, "_component_vars_lock", None)
        if lock is not None:
            with lock:
                self._snap_css_vars = dict(getattr(tm, "_css_vars", {}))
                self._snap_component_vars = dict(getattr(tm, "_component_vars", {}))
        else:
            self._snap_css_vars = dict(getattr(tm, "_css_vars", {}))
            self._snap_component_vars = dict(getattr(tm, "_component_vars", {}))
    self._current_syntax = (...)  # unchanged

# overlays/config.py:715-730 (_revert_skin_preview_if_any)
def _revert_skin_preview_if_any(self) -> None:
    tm = getattr(self.app, "_theme_manager", None)
    if tm is None or not self._snap_css_vars:
        return
    try:
        lock = getattr(tm, "_component_vars_lock", None)
        if lock is not None:
            with lock:
                if hasattr(tm, "_css_vars"):
                    tm._css_vars.clear()
                    tm._css_vars.update(self._snap_css_vars)
                if hasattr(tm, "_component_vars"):
                    tm._component_vars.clear()
                    tm._component_vars.update(self._snap_component_vars)
        else:
            # stub path — unchanged behaviour
            ...
        if hasattr(tm, "apply"):
            tm.apply()
        else:
            _log.warning("_revert_skin_preview_if_any: tm has no apply(); CSS not refreshed")
    except Exception:
        _log.warning("_revert_skin_preview_if_any: CSS restore failed", exc_info=True)
```

(Same edit closes H-SK2-2 and M-SK2-3 in one pass — apply together.)

### Tests (2)

- `test_snapshot_acquires_component_vars_lock` — patch
  `tm._component_vars_lock.__enter__` to bump a counter; call
  `_take_skin_snapshot` on an overlay stub; assert counter == 1.
- `test_revert_acquires_component_vars_lock` — same shape for the revert path;
  assert counter == 1 for the revert (independent of any later `tm.apply()`
  internal lock acquisitions).

---

## M-SK2-5 — `populate_skills` / `populate_slash_commands` live in `ThemeService`; unrelated to skin

### Problem

`ThemeService` (`services/theme.py:149-163`) is the documented owner of skin
application, hint flash, and clipboard copy. It also hosts
`populate_slash_commands` (L454) and `populate_skills` (L500-527). These two
methods mutate `HermesInput` slash / skill autocomplete state — they have
nothing to do with theme or skin. Their presence makes `ThemeService` a magnet
for unrelated input-population logic.

Not a runtime bug, but a hygiene concern that costs the audit reviewer focus
on the actual skin surface — and a pattern-trap that would tempt future
contributors to drop more input-side wiring here.

### Fix

Create a new minimal service `InputPopulationService` in
`hermes_cli/tui/services/input_population.py`:

```python
# hermes_cli/tui/services/input_population.py
from __future__ import annotations
import logging
from textual.css.query import NoMatches
from hermes_cli.tui.services._base import AppService

logger = logging.getLogger(__name__)
_log = logger

class InputPopulationService(AppService):
    """Populate HermesInput slash-command and skill autocomplete state.

    Migrated from ThemeService (AUD4-SK M-SK2-5) — these methods touch input
    autocomplete state, not theme/skin state.
    """

    def populate_slash_commands(self, extra: "list[str] | None" = None) -> None:
        # ... body moved verbatim from services/theme.py:454-496 ...

    def populate_skills(self) -> None:
        # ... body moved verbatim from services/theme.py:500-527 ...
```

Register the service in `app.py` alongside `ThemeService` initialisation
(slot `_svc_input_population`). Update every caller — find with:

```bash
grep -rn "populate_slash_commands\|populate_skills" hermes_cli/tui
```

Migrate each call site from `app._svc_theme.populate_*` to
`app._svc_input_population.populate_*` (or via a `ServicesContext` accessor
if that pattern is already in use).

For back-compat with code that calls
`self._refresh_runtime_skin_consumers → populate_slash_commands` via
`ThemeService` indirectly (`theme.py:432`), keep a one-line forwarder in
`ThemeService.populate_slash_commands` that delegates to the new service and
logs a single-shot DEPRECATED warning on first call. Mark for removal after
2026-07-01.

```python
# services/theme.py — module level
_POPULATE_SLASH_COMMANDS_DEPRECATED_WARNED = False

# services/theme.py (replace existing populate_slash_commands body)
def populate_slash_commands(self, extra: "list[str] | None" = None) -> None:
    global _POPULATE_SLASH_COMMANDS_DEPRECATED_WARNED
    # M-SK2-5: forwarded to InputPopulationService; this shim retires 2026-07-01.
    if not _POPULATE_SLASH_COMMANDS_DEPRECATED_WARNED:
        _log.warning(
            "ThemeService.populate_slash_commands is deprecated and will be removed "
            "after 2026-07-01; migrate to InputPopulationService.populate_slash_commands"
        )
        _POPULATE_SLASH_COMMANDS_DEPRECATED_WARNED = True
    svc = getattr(self.app, "_svc_input_population", None)
    if svc is not None:
        svc.populate_slash_commands(extra)
    else:
        _log.warning("ThemeService.populate_slash_commands: input service not registered; slash autocomplete may be empty")
```

Remove `populate_skills` from `ThemeService` entirely (the docstring at L159
already does not list it; no shim needed).

Tighten `tests/tui/test_services_module.py` to assert `ThemeService` exposes
only theme/clipboard methods and `InputPopulationService` owns the new
surface.

### Tests (2)

- `test_input_population_service_exists` — `from hermes_cli.tui.services
  import InputPopulationService` succeeds; instance has both
  `populate_slash_commands` and `populate_skills` methods.
- `test_theme_service_no_populate_skills` — `hasattr(ThemeService,
  "populate_skills")` is `False` (full removal, no shim); `populate_slash_commands`
  exists as a forwarder and delegates to `app._svc_input_population` when
  registered.

---

## L-SK2-1 — `running-indicator-dim-color` marked DEPRECATED but still consumed by 2 unfallback'd sites

### Problem

`hermes.tcss:125` says `/* DEPRECATED: remove in next release */` followed by
`$running-indicator-dim-color: #6e6e6e;` (L126). Three production consumers
remain at HEAD `fc7975c38`:

```
hermes_cli/tui/overlays/interrupt.py:625      colors.get("running-indicator-dim-color", "#6e6e6e")
hermes_cli/tui/widgets/message_panel.py:787   v.get("running-indicator-dim-color", "#6e6e6e")
hermes_cli/tui/widgets/status_bar.py:1056     _vars.get("shimmer-dim", _vars.get("running-indicator-dim-color", "#555555"))
```

Only `status_bar.py` reads `shimmer-dim` first with `running-indicator-dim-color`
as fallback. `interrupt.py` and `message_panel.py` read the deprecated token
unconditionally, so user-supplied `shimmer-dim` overrides do not affect those
two consumers.

### Fix

Mirror the `status_bar.py:1056` pattern at the two remaining sites — read
`shimmer-dim` first, fall back to `running-indicator-dim-color`, fall back to
literal `#6e6e6e`:

```python
# overlays/interrupt.py:625 (replace)
_dim = colors.get("shimmer-dim",
                  colors.get("running-indicator-dim-color", "#6e6e6e"))  # il-hex-1-exempt: CSS var fallback default

# widgets/message_panel.py:787 (replace)
self._bullet_dim = v.get("shimmer-dim",
                          v.get("running-indicator-dim-color", "#6e6e6e"))  # il-hex-1-exempt: instance init default
```

Do **not** delete `$running-indicator-dim-color` from `hermes.tcss` in this
spec — leave the decl + DEPRECATED comment for back-compat with external
skin YAML files that may still set the old key. A follow-up release can
delete the decl once we audit user skins on disk.

### Tests (1)

- `test_running_indicator_dim_consumers_prefer_shimmer_dim` — grep
  `hermes_cli/tui/overlays/interrupt.py` and
  `hermes_cli/tui/widgets/message_panel.py` for the substring
  `running-indicator-dim-color`; assert each matched line **also** contains
  `shimmer-dim` (i.e. `shimmer-dim` is read first). Catches regression where
  a future edit drops the `shimmer-dim` prefix.

---

## L-SK2-2 — `_resolve_color` swallows 3-digit shorthand rejection without naming the var

### Problem

`color_utils.py:130-136`:

```python
if len(raw) == 4 and raw.startswith("#"):
    _log.warning(
        "_resolve_color: 3-digit hex shorthand %r is rejected by SKN3-5 "
        "validation; expand to 6-digit (#aabbcc) at the DESIGN.md source",
        raw,
    )
    resolved_hex = _DRAWBRAILLE_FALLBACK
```

`var_name` is in scope two lines up but not in the message. Users debugging
"why is my overlay cyan?" cannot tell which token went bad.

### Fix

Include `var_name` in the warning:

```python
if len(raw) == 4 and raw.startswith("#"):
    _log.warning(
        "_resolve_color: var %r returned 3-digit shorthand %r — rejected by "
        "SKN3-5 validation; expand to 6-digit at the DESIGN.md source",
        var_name, raw,
    )
    resolved_hex = _DRAWBRAILLE_FALLBACK
```

### Tests (1)

- `test_resolve_color_shorthand_log_includes_var_name` — call
  `_resolve_color("$bogus", mock_app)` where `mock_app.get_css_variables()`
  returns `{"bogus": "#abc"}`; capture `caplog`; assert the WARNING message
  contains both `"bogus"` and `"#abc"`.

---

## L-SK2-3 — `_HEX_SHAPE_RE` in `vars:` validator accepts leading-`#`-optional 3..8 hex

### Problem

`theme_manager.py:246`:

```python
_HEX_SHAPE_RE = re.compile(r"^#?[0-9a-fA-F]{3,8}$")
```

Matches `"abc"`, `"DEAD"`, `"deadbe"`, `"deadbeef"` — all without `#`. The
validator only forwards values that match this shape to `_validate_hex`,
which rejects anything not matching `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$`.
Net effect: a user writing `vars: {info: "abc"}` (no `#`) hits a confusing
error ("expected #RRGGBB or #RRGGBBAA hex color, got 'abc'") instead of
being told the leading `#` is missing.

### Fix

Tighten `_HEX_SHAPE_RE` to require the `#`:

```python
_HEX_SHAPE_RE = re.compile(r"^#[0-9a-fA-F]{3,8}$")
```

Other strings short-circuit-pass as non-hex (intentional — keeps Pygments
theme names alone). Update the `_validate_hex` error message in
`hermes_cli/tui/skin_loader.py` (or wherever it lives) to call out the `#`
explicitly when the prefix is missing — find with
`grep -rn "def _validate_hex"`.

Apply together with M-SK2-2 (same line).

### Tests (1)

- `test_vars_missing_leading_hash_rejected` — call
  `validate_skin_payload({vars: {info: "abc"}})`; expect SkinValidationError
  whose message names the `#` requirement.

---

## L-SK2-4 — DROPPED

Audit cited `hermes.tcss:425-426` `TODO(post-A-freeze): replace with
rev-search-accent`. Verified at HEAD `fc7975c38`:
`grep -n "rev-search-accent" hermes_cli/tui/hermes.tcss` returns no matches.
Already-fixed-on-arrival; no action.

---

## Implementation order

1. **H-SK2-1 + M-SK2-4** — single chokepoint fix in `ThemeManager.apply()`
   + `load_dict` + emergency-fallback explicit invalidation. Add G1 invariant
   gate. No dependencies.
2. **H-SK2-2 + M-SK2-3** — single overlap in `overlays/config.py`
   `_revert_skin_preview_if_any` + `_preview_syntax_theme`. Replace
   `tm.refresh_css()` with `tm.apply()`, drop `hasattr(tm, "refresh_css")`
   guards, add `_component_vars_lock` wrappers. Add G2 invariant gate.
3. **M-SK2-1** — alias widening in `validate_skin_payload`. No callers
   touched.
4. **M-SK2-2 + L-SK2-3** — single regex tightening (`_HEX_SHAPE_RE`) plus
   `$-ref` rejection. Apply together to minimise validator churn.
5. **L-SK2-1** — two-line consumer change in `overlays/interrupt.py` and
   `widgets/message_panel.py`.
6. **L-SK2-2** — one-line warning-format change in `color_utils.py`.
7. **M-SK2-5** — last, because it moves a large block (`populate_*`) out of
   `ThemeService` to a new service. Most likely to surface in unrelated test
   fixtures; do after the rest are green to isolate any blast radius.

---

## Test file layout

```python
# tests/tui/test_aud4_sk_fixes.py

class TestHSk2_1_CssCacheInvalidation:   # 4 tests
class TestHSk2_2_RefreshCssReplaced:     # 3 tests
class TestMSk2_1_ComponentVarsAlias:     # 1 test
class TestMSk2_2_DollarRefRejected:      # 2 tests
class TestMSk2_3_PreviewLock:            # 2 tests
class TestMSk2_5_InputPopulationService: # 2 tests
class TestLSk2_1_RunningIndicatorMigration: # 1 test
class TestLSk2_2_ResolveColorVarName:    # 1 test
# Total: 16 tests
```

All tests use `types.SimpleNamespace` / targeted mocks. No full app runs
unless the widget requires a mounted DOM.

Invariant gates added to `tests/tui/test_invariants.py`:

- `test_g1_css_cache_invalidation_chokepoint` — AST scan: every write site
  of `_css_variables_cache = None` is reachable from `ThemeManager.apply()`
  or `ThemeManager._invalidate_app_css_cache` or
  `ThemeService._refresh_runtime_skin_consumers`. No orphan writers, no
  scattered invalidations.
- `test_g2_theme_manager_methods_exist` — AST scan: every `tm.<name>(` and
  `self._theme_manager.<name>(` call site in production resolves to a real
  `ThemeManager` attribute (excluding dunders, excluding the `_css_vars` /
  `_component_vars` field accesses already exempted via the `hasattr` guard
  pattern in `overlays/config.py`).
