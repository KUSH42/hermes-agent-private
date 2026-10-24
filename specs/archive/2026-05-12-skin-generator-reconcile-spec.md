# Skin generator + drift gate reconcile spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** SKIN-H1, SKIN-H2, SKIN-M3, SKIN-M4, SKIN-M5
**Test file:** `tests/tui/test_skin_generator_reconcile.py`
**Estimated tests:** 13

---

## Summary

The RX3 single-source skin generator (`build_skin_vars.py --check`) is currently a no-op because the GENERATED sentinels were never installed in `hermes.tcss` / `skin_engine.py`. The lighter TAUD-10 `_check_drift()` does Python→TCSS hex equality but not the inverse direction and misses several token classes. This spec picks ONE side and ships it cleanly. Recommendation: retire `_cli_check` and keep `_check_drift()` as the canonical gate, but expand `_check_drift()` to cover the gaps. Also: tokenise a hardcoded `#666666` border, normalise `#1E1E1E` vs `#1e1e1e` casing across callsites, and fix the mtime-collision hot-reload race.

---

## SKIN-H1 — `build_skin_vars --check` is half-installed

### Problem

`hermes_cli/tui/build_skin_vars.py:585-611`: `_cli_check` requires `/* ====== GENERATED: component-vars BEGIN … */` sentinels in `hermes.tcss` (lines 25-126 contain ad-hoc `$name: #hex;` declarations without them). Running `python -m hermes_cli.tui.build_skin_vars --check` returns exit 1 with "DRIFT: hermes.tcss has no GENERATED block". CI never invokes it; no test gates it. Two competing single-source pipelines (RX3 + TAUD-10) coexist half-installed.

`_check_drift()` lives in `build_skin_vars.py:549-577` (not in `theme_manager.py`) and already gates Python→TCSS hex equality without requiring GENERATED sentinels.

### Fix

**Pick `_check_drift()` (build_skin_vars.py:549) as the canonical gate. Retire the RX3 generator.**

1. Delete `_cli_check` (line 585) and the `--check` argparse branch in `main()` (lines 616, 634-635) in `build_skin_vars.py`. Keep all other helper functions used by non-CLI call sites.
2. Update `build_skin_vars.py` module docstring: remove the `--check` usage line; replace with: "RX3 CLI drift gate retired 2026-05-12; use `_check_drift()` in `build_skin_vars` as the single drift gate."
3. Move any unique-to-RX3 validation logic (key ordering) into `_check_drift()` if still useful.

### Tests (3)

- `test_cli_check_command_removed` — invoke `main(["--check"])`; assert it raises `SystemExit` with nonzero code (argparse unknown-arg path). Do NOT test for a deprecation message — the branch is deleted, not deprecated.
- `test_no_generator_sentinel_in_hermes_tcss` — `hermes.tcss` does not contain `GENERATED: component-vars BEGIN`.
- `test_check_drift_is_canonical_gate` — `_check_drift()` returns `[]` on the live codebase (no drift on master).

---

## SKIN-H2 — `SubAgentBody` hardcoded #666666 border

### Problem

`hermes.tcss:1166`:
```tcss
SubAgentBody {
    border-left: vkey #666666 60%;
    ...
}
```

Light-bg skin → dim grey vkey invisible. `_check_drift()` doesn't scan RHS hex literals.

### Fix

1. Add new token `sub-agent-border` to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` with default `"#666666"`. Do **not** reuse `pane-border` (that token is `#333333` — different value, different semantic).
2. Add `$sub-agent-border: #666666;` to `hermes.tcss` variable declarations block (near `$chevron-locked`).
3. Replace literal at `hermes.tcss:1166`: `border-left: vkey $sub-agent-border 60%;`.
4. Extend `_check_drift()` in `build_skin_vars.py` with a `_scan_hardcoded_border_hex()` helper called at the end of `_check_drift()`. The helper reads `hermes.tcss`, extracts every `border` property value (lines matching `border[^:]*:`), and flags any `#[0-9a-fA-F]{3,6}` literal found in those lines. Returns drift strings in the same format as the main loop.

### Tests (2)

- `test_sub_agent_body_border_uses_token` — sweep `hermes.tcss`; assert no hardcoded hex on SubAgentBody border-left.
- `test_check_drift_flags_hex_in_border_declarations` — write a fixture `.tcss` file containing `border: solid #abcdef;`; call `_scan_hardcoded_border_hex(fixture_path)` directly; assert result contains a drift string mentioning `#abcdef`. (Test the helper directly — `_check_drift()` reads `TCSS_PATH` and takes no path arg.)

---

## SKIN-M3 — `#1E1E1E` case inconsistency

### Problem

6 uppercase `#1E1E1E` literals exist across the codebase. `_check_drift` passes (lowercases both sides) but maintainers grepping for `#1e1e1e` miss uppercase matches.

Uppercase sites (need change):
- `theme_manager.py:258` — `COMPONENT_VAR_DEFAULTS["app-bg"]`
- `theme_manager.py:298` — `COMPONENT_VAR_DEFAULTS["rule-bg-color"]`
- `hermes.tcss:78` — `$app-bg: #1E1E1E;`
- `hermes.tcss:121` — `$rule-bg-color: #1E1E1E;`
- `completion_list.py:250` — fallback in `v.get("app-bg", "#1E1E1E")`
- `completion_list.py:253` — bare assignment `app_bg = "#1E1E1E"`

Already-lowercase sites (no change needed): `preview_panel.py:129,135`, `overlays/config.py:653,656`, `code_blocks.py:445`, `widgets/thinking.py:88` (`_DEFAULT_APP_BG_HEX`).

### Fix

1. Pick lowercase (CSS convention). Replace the 6 uppercase sites listed above with `#1e1e1e`.
2. No new helper needed — `_DEFAULT_APP_BG_HEX = "#1e1e1e"` already exists in `widgets/thinking.py:88` and is already used by that module. Do **not** create a duplicate in `_color_utils.py`.

### Tests (2)

- `test_app_bg_defaults_are_lowercase` — assert `COMPONENT_VAR_DEFAULTS["app-bg"]` and `COMPONENT_VAR_DEFAULTS["rule-bg-color"]` are lowercase.
- `test_no_uppercase_1e1e1e_literals` — `grep -rn "#1E1E1E"` across the tui dir returns zero matches.

---

## SKIN-M4 — Inverse drift not gated

### Problem

`_check_drift()` only walks Python `COMPONENT_VAR_DEFAULTS` → TCSS. The inverse (a `$var: …` decl in `hermes.tcss` with no Python default or builtin) is unchecked. `hermes.tcss` contains at least one orphan: `$rev-search-accent` is referenced only in a comment at L405; never declared, never produced.

### Fix

Extend the existing `_check_drift()` function in `build_skin_vars.py` with an inverse pass at the end. The existing function already calls `scan_tcss_declarations()` (line 564); reuse that result:

```python
# --- inverse pass (SKIN-M4) ---
# tcss_decls already computed above (line 564); reuse it
tcss_var_names = set(tcss_decls.keys())
python_keys = set(_defaults.keys())
builtins = TEXTUAL_BUILTIN_VARS
_INVERSE_ALLOWLIST: frozenset[str] = frozenset({"body-indent"})  # layout int, no Python default by design
orphans = tcss_var_names - python_keys - builtins - _INVERSE_ALLOWLIST
for name in sorted(orphans):
    drifts.append(f"DRIFT: ${name} declared in hermes.tcss but has no Python default in COMPONENT_VAR_DEFAULTS")
```

Note: `$rev-search-accent` at `hermes.tcss:405` is **only in a comment** (`/* TODO: replace with $rev-search-accent ... */`) and is not a `$var:` declaration — `scan_tcss_declarations()` won't see it, so it's not an orphan under this gate.

### Tests (3)

- `test_inverse_drift_check_passes_on_master` — `_check_drift()` returns `[]` (no orphan decls on master).
- `test_inverse_drift_flags_orphan_decl` — monkeypatch `scan_tcss_declarations` to return `{"nonexistent": "#000"}` and `COMPONENT_VAR_DEFAULTS` to `{}`; assert drift list contains `"nonexistent"`.
- `test_body_indent_in_allowlist` — monkeypatch `scan_tcss_declarations` to return `{"body-indent": "2"}`, empty `COMPONENT_VAR_DEFAULTS`; assert `_check_drift()` returns `[]`.

---

## SKIN-M5 — Hot-reload mtime collision

### Problem

`theme_manager.py:686` (`check_for_changes`), `theme_manager.py:714` (`_watch_loop`), `theme_manager.py:742` (`_apply_hot_reload_payload`):
```python
if mtime <= self._source_mtime: return False
```

All three use `st_mtime` (float, second-precision on some FS). Editors writing within the same FS tick produce identical mtimes; second edit silently dropped.

### Fix

1. Add two new fields to `ThemeManager.__init__` (after `_source_mtime` at line 473):
   ```python
   self._source_mtime_ns: int = 0
   self._source_digest: bytes = b""
   ```

2. Add `_is_changed()` helper method:
   ```python
   def _is_changed(self, path: Path) -> bool:
       stat = path.stat()
       if stat.st_mtime_ns > self._source_mtime_ns:
           self._source_mtime_ns = stat.st_mtime_ns
           return True
       if stat.st_mtime_ns == self._source_mtime_ns:
           digest = hashlib.sha256(path.read_bytes()).digest()
           if digest != self._source_digest:
               self._source_digest = digest
               return True
       return False
   ```
   Add `import hashlib` at the top of `theme_manager.py`.

3. Replace the mtime comparisons in all three sites:
   - `check_for_changes()` (line 683): replace `mtime = self._source_path.stat().st_mtime` + `if mtime <= self._source_mtime: return False` with `if not self._is_changed(self._source_path): return False`.
   - `_watch_loop()` (line 710): replace the `mtime =` + `baseline =` + `if mtime <= baseline: continue` block with `if not self._is_changed(path): continue`. Remove the `_pending_reload_mtime` tracking (it's subsumed by `_is_changed`).
   - `_apply_hot_reload_payload()` (line 742): replace `if self._source_path != path or mtime <= self._source_mtime:` with `if self._source_path != path:` (mtime guard is now handled upstream in `_watch_loop`).

4. Remove `self._pending_reload_mtime` field and its usages (lines 477, 630, 668, 713, 721, 741) since `_is_changed` subsumes it.

Trade-off: sha256 cost per poll when mtimes collide. Acceptable for skin reload (1Hz max).

### Tests (3)

All three tests mock `path.stat()` to avoid real filesystem timing races.

- `test_mtime_collision_detected_via_hash` — call `_is_changed()` twice with the same `st_mtime_ns` but different `read_bytes()` return; assert second call returns `True`.
- `test_normal_mtime_advance_short_circuits_hash` — call `_is_changed()` with strictly larger `st_mtime_ns`; assert returns `True` and `path.read_bytes()` is **not** called (hash path not exercised).
- `test_no_change_no_reload` — call `_is_changed()` twice with same `st_mtime_ns` and same `read_bytes()`; assert second call returns `False`.

---

## Implementation order

1. SKIN-H1 — retire RX3 generator (largest deletion; settle baseline).
2. SKIN-H2 — tokenise SubAgentBody border + extend drift gate.
3. SKIN-M4 — inverse drift pass.
4. SKIN-M3 — case normalisation (mechanical).
5. SKIN-M5 — mtime+hash hot-reload (last, lowest user impact).

---

## Test file layout

```python
# tests/tui/test_skin_generator_reconcile.py

class TestRX3GeneratorRetired: ...              # 3 tests
class TestSubAgentBodyTokenised: ...            # 2 tests
class TestAppBgCaseConsistency: ...             # 2 tests
class TestInverseDriftGate: ...                 # 3 tests
class TestHotReloadMtimeCollision: ...          # 3 tests
# Total: 13 tests
```
