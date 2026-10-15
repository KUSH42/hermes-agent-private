# Partial audit — Skin / Theme / TCSS surface

**HEAD:** `fc7975c38` (feat/textual-migration, clean tree)
**Scope:** `hermes_cli/tui/hermes.tcss`, `skin_loader.py`, `build_skin_vars.py`, `theme_manager.py`, `services/theme.py`, `color_utils.py`, `emoji_registry.py`, `docs/skins/`, `_skin_consumers` registry, App `_css_variables_cache`.
**Constraint:** AUD3-SK closed H-SK-1..4 / M-SK-1..11 / L-SK-1..9 — not re-raised here.

---

## HIGH

### H-SK2-1 — Skin hot-reload leaves `HermesApp._css_variables_cache` stale

**Location:** `hermes_cli/tui/theme_manager.py:930-955` (`_apply_hot_reload_payload`),
`hermes_cli/tui/app.py:2503-2522` (`HermesApp.get_css_variables`),
`hermes_cli/tui/services/theme.py:208-218` (`_refresh_runtime_skin_consumers`).

**Problem.** `HermesApp.get_css_variables()` memoises its merged dict in
`self._css_variables_cache` (`app.py:2509-2521`). The cache is invalidated **only**
in `ThemeService._refresh_runtime_skin_consumers()` (`services/theme.py:217`
`_app._css_variables_cache = None`).

The hot-reload watcher path runs entirely inside `ThemeManager`:
`_watch_loop → safe_call_from_thread(_apply_hot_reload_payload)` →
`_apply_hot_reload_payload` writes new `_css_vars` / `_component_vars`, calls
`self.apply()` → `App.refresh_css()` + `refresh_skin_consumers()`. **None of
those paths touch `_css_variables_cache`.** After a hot-reload, every caller of
`app.get_css_variables()` (every `SkinColors.from_app`, every `tier_accents`
lookup, every component re-render) reads the pre-reload merged dict until the
next explicit `apply_skin` / `apply_named_skin`. `_app.refresh_css()` is a
Textual API that does not know about our cache.

Same defect on `ThemeManager.load_skin()` (theme_manager.py:732-769): the
public method invalidates nothing. It is currently only called from
`ThemeService.apply_named_skin()` which clears cache afterwards, but the
fallback path in `overlays/config.py:776` and `:894` calls `tm.load_skin(name)`
directly when `apply_named_skin` is missing — cache stays stale there too.

**Fix.** Invalidate the cache at the single chokepoint inside ThemeManager.
Either (a) clear `self._app._css_variables_cache = None` at the start of
`apply()` (covers hot-reload, load_dict, load_skin, load_with_fallback), or
(b) add a `ThemeManager._invalidate_app_cache()` helper called from
`_apply_hot_reload_payload`, `load_skin`, and `_apply_overrides` before
`apply()`. Option (a) is simpler and survives future entry points.

**Test.** `tests/tui/test_skin_cache_invalidation.py`:
- `test_hot_reload_invalidates_css_cache` — populate cache via
  `get_css_variables()`; simulate `_apply_hot_reload_payload(path, {"primary":
  "#abcdef"}, {})`; assert `app._css_variables_cache is None` (or new value
  observable on next `get_css_variables()`).
- `test_load_skin_direct_invalidates_cache` — call `tm.load_skin("hermes")`
  directly (not through ThemeService); assert cache cleared.

---

### H-SK2-2 — `tm.refresh_css()` called on ThemeManager (no such method); silent no-op via `hasattr` guard

**Location:** `hermes_cli/tui/overlays/config.py:727-728` (`_revert_skin_preview_if_any`),
`hermes_cli/tui/overlays/config.py:740-741` (`_preview_syntax_theme`).

**Problem.** Both blocks call `tm.refresh_css()` after mutating `tm._css_vars`
/ `tm._component_vars`. **`ThemeManager` has no `refresh_css` method** — only
`apply()` (which calls `self._app.refresh_css()`). Both call sites guard with
`hasattr(tm, "refresh_css")` so the call is silently skipped, leaving the
overlay code in a state where `_css_vars` is mutated but no CSS refresh fires.

Visible symptom: opening the config overlay, previewing a skin, hitting Esc
to revert — CSS state is restored in dicts but the user keeps seeing the
preview palette until the next unrelated refresh trigger. Syntax-theme preview
has the same problem — typing in the syntax picker mutates `_css_vars` but no
refresh fires.

**Fix.** Replace `tm.refresh_css()` with `tm.apply()` at both sites (apply()
walks consumers and triggers the app `refresh_css`). Then drop the
`hasattr(tm, "refresh_css")` guards.

**Test.** `tests/tui/test_config_overlay_skin_preview.py`:
- `test_revert_skin_preview_calls_apply` — patch `tm.apply`; trigger
  `_revert_skin_preview_if_any`; assert `apply.called`.
- `test_preview_syntax_theme_calls_apply` — same shape for syntax preview.

---

## MEDIUM

### M-SK2-1 — `spinner-shimmer-dim → shimmer-dim` alias only handles `vars:` block, not `component_vars:`

**Location:** `hermes_cli/tui/theme_manager.py:206-209` (`validate_skin_payload`).

**Problem.** TOK-11 deprecated `spinner-shimmer-dim` in favour of
`shimmer-dim`. The validator aliases the old key inside
`payload["vars"]` only:

```python
_vars = payload.get("vars", {})
if isinstance(_vars, dict) and "spinner-shimmer-dim" in _vars and "shimmer-dim" not in _vars:
    _vars["shimmer-dim"] = _vars["spinner-shimmer-dim"]
```

Skin authors conventionally place tokens under `component_vars:` (the
documented surface — see `example-skin.yaml:243-273`). A user who writes
`component_vars: {spinner-shimmer-dim: "#aaa"}` lands the override under
`spinner-shimmer-dim` only; `shimmer-dim` resolves to its
COMPONENT_VAR_DEFAULTS value (`#555555`). Spinner shimmer renders the default
gray, the user-supplied override is silently ignored at the consumer
(`services/spinner.py:105` reads `shimmer-dim` first, falls back to
`spinner-shimmer-dim`, which works — but `attachment-chip-shimmer-dim` and
other consumers won't).

**Fix.** Run the same alias on `payload.get("component_vars", {})` before the
type-check loop at line 217.

**Test.** `tests/tui/test_shimmer_dim_alias.py`:
- `test_component_vars_spinner_shimmer_dim_aliased_to_shimmer_dim` — pass
  `{component_vars: {spinner-shimmer-dim: "#abcdef"}}`; assert resulting
  payload has `shimmer-dim: "#abcdef"`.

---

### M-SK2-2 — `vars:` block accepts `$-ref` values; silently resolves to fallback at render time

**Location:** `hermes_cli/tui/theme_manager.py:246-259` (`validate_skin_payload`
`_DOLLAR_REF_RE` skip), `hermes_cli/tui/color_utils.py:114-149`
(`_resolve_color`), `hermes_cli/tui/body_renderers/_grammar.py:182-195`
(`SkinColors._get`).

**Problem.** The `vars:` block validator skips `$-ref` values entirely
(`_DOLLAR_REF_RE.match(vv): continue`). A skin author writing
`vars: {info: "$primary"}` produces `_css_vars["info"] = "$primary"`. At
render time:

- `SkinColors._get("info", fallback)` (`_grammar.py:185-195`) gets
  `"$primary"`, fails `_hex_re.match`, returns `fallback` — neon cyan default.
- `_resolve_color` (`color_utils.py:122-142`) gets the raw `$primary`; the
  string `"$primary"` doesn't start with `#`, so falls into the debug-log
  branch and ultimately `_rich_to_hex("$primary")` which can't parse it →
  `_DRAWBRAILLE_FALLBACK = "#00d7ff"`.

This is the same single-level resolution pitfall already documented in
`feedback_single_level_css_var.md` for DESIGN.md `component_vars`. The same
hazard exists in the `vars:` block because the validator was widened to
accept `$-refs` without a downstream resolver pass.

**Fix.** Choose one:

(a) Reject `$-ref` values in the `vars:` block too (one-line: drop the
`_DOLLAR_REF_RE` skip and let `_HEX_SHAPE_RE` plus `_validate_hex` do their
job — `$primary` fails both, so it'd raise `SkinValidationError`); OR
(b) Resolve `$-refs` in `_css_vars` at apply-time (recursive lookup with a
depth cap so `a: $b; b: $a` doesn't loop) before the merged dict is exposed
to consumers.

Recommend (a) — `vars:` is meant for **literal** Textual built-in overrides;
chaining belongs in `component_vars` defaults.

**Test.** `tests/tui/test_skin_vars_dollar_ref.py`:
- `test_dollar_ref_in_vars_rejected` — pass
  `{vars: {info: "$primary"}}`; expect `SkinValidationError`.
- `test_skinColors_get_fallback_when_dollar_ref_stored` — until fix (a)
  lands, regression test that `$primary` silently falls back, so the next
  change knows the contract.

---

### M-SK2-3 — Skin-preview revert / snapshot bypasses `_component_vars_lock`; races hot-reload watcher

**Location:** `hermes_cli/tui/overlays/config.py:606-613` (`_take_skin_snapshot`),
`hermes_cli/tui/overlays/config.py:721-726` (`_revert_skin_preview_if_any`),
`hermes_cli/tui/theme_manager.py:515` (`_component_vars_lock`).

**Problem.** `ThemeManager._component_vars_lock` (theme_manager.py:514-515)
guards `_css_vars` + `_component_vars` against torn reads from
the hot-reload watcher thread (`_apply_hot_reload_payload` takes the lock at
L948).

The config-overlay snapshot path reads both dicts without taking the lock:

```python
self._snap_css_vars = dict(getattr(tm, "_css_vars", {}))           # L612
self._snap_component_vars = dict(getattr(tm, "_component_vars", {}))  # L613
```

and the revert path mutates them without the lock:

```python
tm._css_vars.clear(); tm._css_vars.update(...)             # L722-723
tm._component_vars.clear(); tm._component_vars.update(...)  # L725-726
```

If the watcher's `_apply_hot_reload_payload` runs in parallel, the snapshot
or revert can observe / produce a half-written dict — exactly the torn-state
window the S-1 / S-9 invariants in `ThemeManager` were added to prevent.

**Fix.** Add `with tm._component_vars_lock:` wrappers around both blocks.
Optionally expose a helper `tm.snapshot_state()` / `tm.restore_state(snap)`
so the overlay doesn't reach into private dicts.

**Test.** `tests/tui/test_skin_preview_lock.py`:
- `test_snapshot_acquires_component_vars_lock` — patch
  `tm._component_vars_lock.__enter__` to count entries; call
  `_take_skin_snapshot`; assert lock was entered.
- `test_revert_acquires_component_vars_lock` — same shape for revert path.

---

### M-SK2-4 — `_apply_overrides` mutates `_css_vars` / `_component_vars` without invalidating App css cache

**Location:** `hermes_cli/tui/theme_manager.py:995-1006` (`_apply_overrides`),
`hermes_cli/tui/services/theme.py:415-428` (`_apply_override_dict` callers).

**Problem.** `_apply_overrides` is invoked from
`ThemeService._apply_override_dict` and from `load()` /
`load_with_fallback()` emergency paths. `_apply_override_dict` then calls
`tm.apply()` and `self._refresh_runtime_skin_consumers()` (which clears the
App cache) — that path is OK.

The emergency-fallback path inside `load_with_fallback` (theme_manager.py:668-688)
calls `self._apply_overrides(overrides)` then `refresh_skin_consumers()`
**without going through `apply()`** (the comment SKN5-2 notes consumers are
walked, but says nothing about the App cache). `_css_variables_cache` is
never cleared on this path.

`load()`'s mid-load call to `self._apply_overrides(overrides)` (L587) is
followed by `if not self.apply()` (L597) — `apply()` doesn't clear the App
cache either (it only calls `self._app.refresh_css()` and
`refresh_skin_consumers()`).

**Fix.** Centralise the cache clear inside `ThemeManager.apply()` (covers
load, hot-reload, override paths). If the emergency-fallback path can avoid
calling `apply()` (because the app is mid-construction), it must explicitly
clear `self._app._css_variables_cache` after `_apply_overrides`.

**Test.** `tests/tui/test_skin_emergency_fallback_cache.py`:
- `test_emergency_fallback_invalidates_cache` — prime `_css_variables_cache`,
  call `tm.load_with_fallback(configured=Path("/does/not/exist"))`, expect
  cache cleared once `emergency` returns.

(Same chokepoint covered by H-SK2-1 if the fix lands inside `apply()`.)

---

### M-SK2-5 — `populate_skills` / `populate_slash_commands` live in `ThemeService`; unrelated to skin

**Location:** `hermes_cli/tui/services/theme.py:454-527`.

**Problem.** `ThemeService` is the documented owner of skin application,
hint flash, and clipboard copy (see file docstring L1, methods comment
L150-163). It also hosts `populate_slash_commands` (L454) and
`populate_skills` (L500-527). These two methods touch HermesInput slash /
skill autocomplete state, not theme/skin state. Their presence here makes
`ThemeService` a magnet for unrelated input-population logic — exactly the
kind of drift that produced the post-AUD-DA-E surface.

Not a bug per se — a hygiene concern that costs the audit reviewer focus
on the actual skin surface.

**Fix.** Move `populate_slash_commands` + `populate_skills` to a dedicated
`InputPopulationService` (or onto `CommandsService` if that already exists
— `commands.py` is referenced elsewhere). Keep `refresh_slash_commands` for
back-compat but make it forward to the new service.

**Test.** Refactor regression coverage: `tests/tui/test_services_module.py`
already asserts service exports; tighten it to assert
`ThemeService` exposes only theme/clipboard methods.

---

## LOW

### L-SK2-1 — `$running-indicator-dim-color` marked `/* DEPRECATED: remove in next release */` since pre-merge; still used by 3 production paths

**Location:** `hermes_cli/tui/hermes.tcss:125-126`,
`hermes_cli/tui/overlays/interrupt.py:625`,
`hermes_cli/tui/widgets/message_panel.py:787`,
`hermes_cli/tui/widgets/status_bar.py:1056`.

**Problem.** TCSS line 125 says "DEPRECATED: remove in next release" but
three consumers still read the key (with `shimmer-dim` as the preferred
fallback in status_bar.py:1056 only — interrupt.py and message_panel.py
read it unconditionally). No migration date is recorded.

**Fix.** Either (a) drop the comment and accept the token as canonical, or
(b) migrate the two remaining consumers to `shimmer-dim` with the legacy
key as fallback (mirror `status_bar.py:1056`), then delete the TCSS decl in
a follow-up release.

**Test.** Once migrated:
`tests/tui/test_running_indicator_dim_token.py::test_no_running_indicator_dim_consumers`
— grep TUI tree for `running-indicator-dim-color`; assert ≤1 match (TCSS
decl line) until the decl itself is removed.

---

### L-SK2-2 — `_resolve_color` swallows 3-digit shorthand rejection without telling the user how to find it

**Location:** `hermes_cli/tui/color_utils.py:130-136`.

**Problem.** When `get_css_variables()` returns a 4-char `#rgb` value, the
code logs at WARNING via `_log.warning(...)` (good) but the message says
"expand to 6-digit (#aabbcc) at the DESIGN.md source" — without naming
which key was affected. The variable name (`var_name`) is in scope two
lines up but isn't in the log message. Users debugging "why is my overlay
cyan?" can't tell which token went bad.

**Fix.** Include `var_name` in the warning string:
`"_resolve_color: var %r returned 3-digit shorthand %r — rejected by SKN3-5;
expand to 6-digit at the DESIGN.md source", var_name, raw`.

**Test.** `tests/tui/test_resolve_color_shorthand_log.py` — call
`_resolve_color("$bogus", mock_app)` where mock returns `#abc`; capture
`caplog`; assert the var name "bogus" appears in the WARNING message.

---

### L-SK2-3 — `_HEX_SHAPE_RE` in `vars:` validator accepts leading-`#`-optional 3..8 hex; only `_validate_hex` enforces final shape

**Location:** `hermes_cli/tui/theme_manager.py:246-259` (`validate_skin_payload`).

**Problem.** `_HEX_SHAPE_RE = re.compile(r"^#?[0-9a-fA-F]{3,8}$")` matches
`"abc"`, `"DEAD"`, `"deadbe"`, `"deadbeef"` — all without `#`. The validator
only forwards values that match this shape to `_validate_hex`, which rejects
anything not matching `^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$`. Net effect: a
user writing `vars: {info: "abc"}` (no `#`) raises a confusing error
("expected #RRGGBB or #RRGGBBAA hex color, got 'abc'") instead of being
told the leading `#` is missing.

**Fix.** Tighten `_HEX_SHAPE_RE` to require the `#`:
`r"^#[0-9a-fA-F]{3,8}$"`. Other strings short-circuit-pass as
non-hex (intentional — keeps Pygments theme names alone). Update the
`_validate_hex` error message to call out the `#` if it's missing.

**Test.** `tests/tui/test_vars_block_hex_shape.py`:
- `test_vars_missing_leading_hash_rejected` — pass `{vars: {info: "abc"}}`;
  expect SkinValidationError mentioning `#` requirement.

---

### L-SK2-4 — `register_skin_consumer` uses `inspect.ismethod` to decide WeakMethod; misses C-extension bound methods

**Location:** `hermes_cli/tui/services/theme.py:80-93`.

**Problem.** The docstring comment (L82-83) correctly observes that builtin
methods (e.g. `set.clear`, `lru_cache.cache_clear`) aren't weakly
referenceable. But the guard `inspect.ismethod(cb)` will also return False
for a Python class bound method that subclasses from a C type (rare but
seen with some Rich subclasses) — those would be stored strongly and pin
the widget. Strong refs to widget-bound callables defeat the WeakMethod
discipline added in SKN4-6.

**Fix.** Switch the guard to a try/except around `weakref.WeakMethod(cb)`
itself: if it raises `TypeError`, fall back to strong reference. That
matches what the WeakMethod constructor will actually accept rather than
guessing via `inspect`.

**Test.** `tests/tui/test_skin_consumer_weakref_fallback.py`:
- `test_widget_bound_method_stored_weakly` — register a bound method on a
  dummy widget; assert `_skin_consumers[-1]` is a `weakref.WeakMethod`.
- `test_builtin_clear_stored_strongly` — register `set().clear`; assert
  stored strongly.

---

## Summary

- 2 HIGH: cache-staleness on hot-reload / direct `load_skin` path; broken
  `tm.refresh_css()` silent no-op in overlays/config.py.
- 5 MEDIUM: `spinner-shimmer-dim` alias scope, `$-ref` in `vars:` silent
  fallback, `_component_vars_lock` bypass in preview, App cache not cleared
  on emergency-fallback, slash/skill populators in ThemeService.
- 4 LOW: deprecated running-indicator-dim-color, var-name missing from
  shorthand warning, `_HEX_SHAPE_RE` accepts missing `#`,
  `inspect.ismethod` guard too narrow.

H-SK2-1 and M-SK2-4 collapse to one fix if cache clear is centralised in
`ThemeManager.apply()` plus the emergency-fallback path. Recommend that
chokepoint as the single change.
