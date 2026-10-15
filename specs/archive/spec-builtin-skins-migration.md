---
title: Builtin Skins Migration — _BUILTIN_SKINS → DESIGN.md Files
status: IMPLEMENTED
author: claude-sonnet-4-6
date: 2026-05-03
---

# Builtin Skins Migration

**Status:** IMPLEMENTED

## Problem

The 7 builtin skins (`default`, `ares`, `mono`, `slate`, `poseidon`, `sisyphus`, `charizard`) are hard-coded Python dicts in `hermes_cli/skin_engine.py` (`_BUILTIN_SKINS`, line 641). They only define `colors`, `spinner`, `branding`, and a few misc keys.

When loaded, `_builtin_skin_to_css()` (in `hermes_cli/tui/theme_manager.py:381`) derives ~29 `component_vars` from those color keys. The remaining ~53 vars (all `tool-tier-*-accent`, `browse-*`, `cite-chip-*`, `reasoning-accent`, etc.) fall back to `COMPONENT_VAR_DEFAULTS` (`hermes_cli/tui/theme_manager.py:229`), which are the gold/hermes defaults — visually wrong on `ares`, `mono`, `slate`, etc.

The 4 file-based skins (`catppuccin`, `matrix`, `solarized-dark`, `tokyo-night`) already use `skins/<name>/DESIGN.md` and override the visually-load-bearing component-vars. This spec migrates the 7 builtins to the same format and relocates all 11 skins inside the `hermes_cli` package so they ship with `pip install`.

## Goals

1. All 11 skins authored as DESIGN.md files; no Python-dict skin data remains in `skin_engine.py`.
2. All `tool-tier-*-accent`, `reasoning-accent`, and other tier-driven component-vars are explicitly overridden per skin (the historically broken set listed in §"Per-skin overrides").
3. Bundled skins ship with the package (importable at runtime without `HERMES_HOME`).
4. User skins in `HERMES_HOME/skins/` still override bundled skins by name (user wins).
5. Emergency fallback path is unchanged: any component-var omitted from a DESIGN.md falls back to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`. This contract is preserved end-to-end for the 11 bundled skins.

**Coverage scope clarification (resolves prior ambiguity):** new bundled DESIGN.md files are NOT required to define every key in `COMPONENT_VAR_DEFAULTS`. They MUST override the keys listed in §"Per-skin overrides" below (the keys that today render wrong because builtins fall back to gold-tinted defaults). All other keys legitimately fall through to `COMPONENT_VAR_DEFAULTS`. This matches how the existing 4 file-based skins are authored.

## Non-goals

- Changing the DESIGN.md format / `SkinPayload` schema.
- Migrating legacy `.yaml` user skins.
- Touching the `colors`/`semantic` mapping inside the existing 4 `skins/*/DESIGN.md` files (only their location changes).

---

## Architecture

### Skin resolution order (new step 3 added; existing steps unchanged)

```
1. HERMES_HOME/skins/<name>/DESIGN.md     ← user override (wins; gated by _design_md_discovery_enabled)
2. HERMES_HOME/skins/<name>.yaml          ← legacy user override (deprecation warn post-Phase-4)
3. hermes_cli/skins/<name>/DESIGN.md      ← bundled (NEW — replaces _BUILTIN_SKINS lookup)
4. Bundled `default/DESIGN.md`            ← last-resort fallback
```

Step 3 is the only new disk lookup. Step 4 replaces the previous `_BUILTIN_SKINS["default"]` last-resort branch.

**Parse-failure semantics (binding):**
- DESIGN.md parse failure at step 1 (user override) → re-raise `SkinError`. User authored a broken file; surface the error rather than silently swallowing into a different skin (matches today's behaviour for user DESIGN.md, per `_resolve_user_skin_path` doc-comment "Malformed DESIGN.md raises and does NOT silently fall through to YAML").
- YAML parse failure at step 2 → fall through to step 3 (today's behaviour for `_load_skin_from_yaml` returning `None`).
- DESIGN.md parse failure at step 3 (bundled) → re-raise `SkinError`. A broken bundled file is a packaging bug, not a user-recoverable state.
- DESIGN.md parse failure at step 4 (bundled `default/DESIGN.md`) → re-raise `SkinError`. Defensive only; the file ships in the wheel and is covered by the test in §Tests.

Callers must surface any raised `SkinError`. There is no in-memory dict fallback once `_BUILTIN_SKINS` is removed. The component-var-level safety net (`COMPONENT_VAR_DEFAULTS` in `theme_manager.py`) is unchanged and continues to backfill any missing var on every successful skin load.

### New bundled skins dir

`hermes_cli/skins/` — lives inside the Python package, so it ships with `pip install`.

Move the 4 existing skins from project-root `skins/` → `hermes_cli/skins/`:

```
hermes_cli/skins/
  catppuccin/DESIGN.md        (move from skins/catppuccin/DESIGN.md)
  matrix/DESIGN.md            (move from skins/matrix/DESIGN.md)
  solarized-dark/DESIGN.md    (move from skins/solarized-dark/DESIGN.md)
  tokyo-night/DESIGN.md       (move from skins/tokyo-night/DESIGN.md)
  default/DESIGN.md           (NEW — was _BUILTIN_SKINS["default"])
  ares/DESIGN.md              (NEW — was _BUILTIN_SKINS["ares"])
  mono/DESIGN.md              (NEW — was _BUILTIN_SKINS["mono"])
  slate/DESIGN.md             (NEW — was _BUILTIN_SKINS["slate"])
  poseidon/DESIGN.md          (NEW — was _BUILTIN_SKINS["poseidon"])
  sisyphus/DESIGN.md          (NEW — was _BUILTIN_SKINS["sisyphus"])
  charizard/DESIGN.md         (NEW — was _BUILTIN_SKINS["charizard"])
```

### Project-root `skins/` directory — disposition

Project-root `skins/<name>/` directories contain `DESIGN.md` AND `lint-report.md` (verified for catppuccin, matrix, solarized-dark, tokyo-night). The full move-set is:

- `skins/<name>/DESIGN.md` → `hermes_cli/skins/<name>/DESIGN.md` (move)
- `skins/<name>/lint-report.md` → `hermes_cli/skins/<name>/lint-report.md` (move alongside DESIGN.md; documented in `docs/migration-yaml-to-design-md.md` as `skins/<name>/lint-report.md` — that doc is updated to the new path; see §"Doc references to update" below)
- `skins/<name>/tokens.dtcg.json` — verified absent in all 4 skin dirs today; clause is forward-compat only in case `design_md_dtcg_export_path` is later activated. No move action needed at implementation time.
- `skins/<name>.yaml` (4 legacy files) → **deleted**. Redundant with the bundled DESIGN.md files; not user-installed (HERMES_HOME is the user path); keeping them risks source-of-truth confusion.

After the move + deletes, project-root `skins/` is empty and is **removed**. `HERMES_HOME/skins/` user-override path is unchanged.

### Doc / docstring references to update

The following references to the old `skins/` location must be updated; everything else may legitimately remain as historical/example text:

- `docs/migration-yaml-to-design-md.md` lines 10, 57, 59 — change `skins/<name>/DESIGN.md` to `hermes_cli/skins/<name>/DESIGN.md`.
- The four moved DESIGN.md files contain self-referential historical notes (e.g., `skins/solarized-dark/DESIGN.md:165` says "canonical DESIGN.md form of `skins/solarized-dark.yaml`"). Update the parent-path portion to `hermes_cli/skins/...`. The `.yaml` reference is left as historical (the file is being deleted, but the note documents provenance).

The following are docstrings / example text that may stay as-is (they describe historical paths or HERMES_HOME-relative user paths and do not affect runtime):
- `hermes_cli/tui/theme_manager.py:171` (`"skins/matrix.yaml"` in a docstring example).
- `tests/tui/test_theme_manager.py:380` (docstring reference).
- `tests/hermes_cli/test_backup.py:180` (`"skins/cyber.yaml"` — HERMES_HOME-relative user-skin path; unrelated to project-root `skins/`).
- `skills/tui-development/references/patterns.md` and `skills/claude-is-retard/references/patterns.md` lines 321–322 (skill-pattern examples; not load-bearing).

Multi-line `banner_logo` / `banner_hero` values in new DESIGN.md files use YAML literal block scalars (`|`).

---

## Code changes

### `pyproject.toml`

Append `"skins/**/*"` to the existing `hermes_cli` package-data list (do not overwrite the list — additional globs may be present on this branch). At time of writing the list is `["web_dist/**/*"]`; verify before editing and append rather than replace:
```toml
[tool.setuptools.package-data]
hermes_cli = ["web_dist/**/*", "skins/**/*"]
```

`skins/**/*` is relative to the `hermes_cli` package, so it picks up `hermes_cli/skins/<name>/DESIGN.md` (and the moved `lint-report.md`/`tokens.dtcg.json` siblings) even though `hermes_cli/skins/` has no `__init__.py`.

### `hermes_cli/skin_engine.py` — additions

**New helper `_bundled_skins_dir() → Path`:**
```python
def _bundled_skins_dir() -> Path:
    """Path to the skins/ dir bundled inside the hermes_cli package."""
    return Path(__file__).parent / "skins"
```

(`_skins_dir()` — the existing helper used for HERMES_HOME-relative user skins — is reused unchanged.)

**Rename `_resolve_user_skin_path()` → `_resolve_skin_path()`** and extend resolution to check the bundled dir as step 3:

```python
def _resolve_skin_path(name: str) -> Optional[Path]:
    """Resolve a skin name to a DESIGN.md or .yaml file.

    Order:
    1. <HERMES_HOME>/skins/<name>/DESIGN.md (gated by _design_md_discovery_enabled)
    2. <HERMES_HOME>/skins/<name>.yaml
    3. <hermes_cli/skins>/<name>/DESIGN.md  (bundled — NOT gated; bundled skins
       are unconditional since they replace the in-memory _BUILTIN_SKINS dict)
    Returns None only when the name is not known anywhere.
    """
    skins_path = _skins_dir()
    if _design_md_discovery_enabled():
        dm = skins_path / name / "DESIGN.md"
        if dm.is_file():
            return dm
    yaml_path = skins_path / f"{name}.yaml"
    if yaml_path.is_file():
        return yaml_path
    bundled_dm = _bundled_skins_dir() / name / "DESIGN.md"
    if bundled_dm.is_file():
        return bundled_dm
    return None
```

**Backwards-compat alias — out-of-tree consumers only:**
```python
_resolve_user_skin_path = _resolve_skin_path  # back-compat alias; see policy below
```
Policy (binding):
- **All in-tree callers (production + tests) ARE updated to `_resolve_skin_path` in this PR.** The alias does not let in-tree code keep the old name.
- The alias exists solely so out-of-tree plugins / in-flight branches that imported the private symbol do not crash on upgrade.
- The alias is exported as a module-level binding (no `__all__` exclusion needed; module has no `__all__`).
- Remove the alias in a follow-up cleanup PR after a deprecation cycle (out of scope here).

**Update `BUNDLED_SKIN_NAMES`** (line 1498) to include all 11 skins:
```python
BUNDLED_SKIN_NAMES: Tuple[str, ...] = (
    "default", "ares", "mono", "slate", "poseidon", "sisyphus", "charizard",
    "matrix", "catppuccin", "solarized-dark", "tokyo-night",
)
```
Existing tests in `tests/tui/test_design_md_skin.py` parametrize over this tuple (lines 305/310/315/321) — coverage automatically expands from 4 → 11 skins per test.

**Update `_design_md_migration_ready()`** (line 1893) — replace the repo-relative bundled-skins check with a `_bundled_skins_dir()` check. The `repo / "skins" / ...` form assumed a development checkout; once skins ship as package-data, the file is always co-located with the loaded module:
```python
# BEFORE:  missing = [n for n in BUNDLED_SKIN_NAMES if not (repo / "skins" / n / "DESIGN.md").exists()]
# AFTER:   bundled = _bundled_skins_dir()
#          missing = [n for n in BUNDLED_SKIN_NAMES if not (bundled / n / "DESIGN.md").is_file()]
```
The `repo` argument to `_design_md_migration_ready()` is preserved for signature compatibility but is no longer used for this specific check (it may still be used for the `docs/migration-yaml-to-design-md.md` existence check at line 1907 — leave that alone).

**Update `list_skins()`:**

Replace the `_BUILTIN_SKINS` iteration (line 1241) with a sorted scan of `_bundled_skins_dir()`. Result list must preserve the user-wins de-dup and a stable, predictable ordering:

```python
# Order: bundled skins first (sorted by name), then user-only skins (sorted by name).
# Within bundled: a user-installed override of a bundled name keeps the bundled position
# but is reported with source="user" (same de-dup behaviour as today, but ordering is
# now alphabetical instead of dict-insertion).
```

This is an **intentional UX change**: the current `/skin` picker order (default first, then alphabetical bundled, then user) becomes fully alphabetical with bundled-first grouping. Confirmed acceptable; ordering is not a stable public contract.

**Update `load_skin()`:**

Replace the `_BUILTIN_SKINS` lookup with `_resolve_skin_path(name)` and fall back to bundled `default/DESIGN.md`:

```python
def load_skin(name: str) -> SkinConfig:
    path = _resolve_skin_path(name)
    if path is None:
        logger.warning("Skin '%s' not found, falling back to bundled default", name)
        path = _bundled_skins_dir() / "default" / "DESIGN.md"
    if path.name == "DESIGN.md":
        payload = load_design_md_payload(path)
        return skin_config_from_payload(payload)
    # Legacy YAML path
    _emit_yaml_deprecation_warning(path, name, source_kind="user")
    data = _load_skin_from_yaml(path)
    if not data:
        # YAML parse failure → fall through to bundled default
        path = _bundled_skins_dir() / "default" / "DESIGN.md"
        return skin_config_from_payload(load_design_md_payload(path))
    # Legacy YAML still uses the SkinPayload-via-build path; see _build_skin_config_from_yaml
    return _build_skin_config_from_yaml(data)
```

Note: the old `_build_skin_config()` is renamed to `_build_skin_config_from_yaml()` to make its sole remaining purpose explicit (legacy YAML user skins). Direct test callers (`tests/test_theme_integration.py`, see §Tests) are updated to the new name.

### `hermes_cli/skin_engine.py` — removals

Remove only after migration code is in place AND targeted tests pass:
- `_BUILTIN_SKINS` dict (~450 lines, line 641).
- The `_BUILTIN_SKINS["default"]` reference inside `_build_skin_config_from_yaml` (formerly `_build_skin_config`, line 1129) is replaced by an `lru_cache(maxsize=1)`-wrapped helper that loads bundled `default/DESIGN.md` once at first call:
```python
@functools.lru_cache(maxsize=1)
def _bundled_default_payload() -> SkinPayload:
    return load_design_md_payload(_bundled_skins_dir() / "default" / "DESIGN.md")
```
The renamed function then derives its "default" base values from `_bundled_default_payload()` instead of `_BUILTIN_SKINS["default"]`. Single source of truth, no per-call disk I/O.

Note: `_build_skin_config_from_yaml` is **kept** (renamed from `_build_skin_config`) so legacy YAML user skins continue to load. Removing it would break Goal 4's user-override path for legacy YAML.

**`ui_ext` regression check (verified):** none of the 7 `_BUILTIN_SKINS` entries set the `"ui_ext"` key (verified by grep; the only match in the file is the YAML parser around line 1166). Therefore `skin_config_from_payload`'s hardcoded `ui_ext={}` (line 1947) introduces no regression for any of the 7 newly-bundled DESIGN.md files. No spec change needed in `skin_config_from_payload`.

### `hermes_cli/tui/theme_manager.py` — updates

The two changes here are tightly coupled — both must land in the same commit:

1. **Update import** (line 628): replace `_resolve_user_skin_path` with `_resolve_skin_path` (or keep the old name via the backwards-compat alias above; the spec recommends updating to the new name for clarity).
2. **Update call site** (line 634): call `_resolve_skin_path(name)` so bundled skins are now found by this code path.
3. **Delete the else-branch** (lines 645–651) that calls `_builtin_skin_to_css(skin)`. After steps 1+2, every skin name resolves to a `path` and goes through the `payload = load_skin_payload(user_path)` branch (which already uses `payload.css_vars` + `payload.component_vars`).
4. **Delete `_builtin_skin_to_css()` function** (line 381, ~90 lines). Its only call site is the else-branch removed in step 3.

After these changes, `ThemeManager.load_skin()` has a single resolution path: `_resolve_skin_path` → `load_skin_payload` → assign `css_vars`/`component_vars`. The `COMPONENT_VAR_DEFAULTS` backfill via `_defaults_as_strs()` (line 638) is preserved and continues to fill in any var the DESIGN.md omits.

---

## New DESIGN.md files — required content

### Required top-level fields (front matter)

Each new DESIGN.md must define at minimum:
- `name:` — the skin's canonical name (matches dir name)
- `description:` — one-line user-facing description (see table below)
- `colors:` — palette (carries semantic + raw colors; existing schema)
- `x-hermes:` — Hermes-specific block; must include `component-vars:` with the per-skin overrides from §"Per-skin overrides" below
- Carry-over fields from the corresponding `_BUILTIN_SKINS[<name>]` entry: `spinner`, `branding`, `syntax_scheme`, `syntax`, `diff`, `markdown`, `tool_prefix`, `tool_icons`, `banner_logo`, `banner_hero`. The implementer copies these verbatim from the dict and translates dict-shape into the DESIGN.md `x-hermes` namespace as already done by the existing 4 file-based skins.

### Per-skin descriptions

| Skin | description |
|---|---|
| default | Hermes default — gold accent on near-black |
| ares | War-room bronze on charcoal |
| mono | Pure greyscale — no chromatic accent |
| slate | Cool blue-grey with steel highlights |
| poseidon | Deep ocean blue with cyan highlights |
| sisyphus | Stone-grey monochrome with a single warm tier accent |
| charizard | Volcanic orange on black |

### Per-skin overrides — the must-define list

These are the keys today's builtins get wrong by falling back to `COMPONENT_VAR_DEFAULTS`. Each new DESIGN.md MUST set explicit values for every key in this list:

- All `tool-tier-*-accent` keys (read, write, exec, search, browse, thinking, tooling, query, file, shell, mcp, agent — full list per `COMPONENT_VAR_DEFAULTS`)
- `reasoning-accent`
- All `browse-*` keys
- All `cite-chip-*` keys

Tier-accent values per skin:

| Skin | read/search/browse/thinking/tooling/query/file | write/exec/shell | mcp / agent |
|---|---|---|---|
| default | `#FFBF00` (gold) | `#4caf50` | `#9b59b6` / `#FFBF00` |
| ares | `#C7A96B` (bronze) | `#4caf50` | `#9b59b6` / `#C7A96B` |
| mono | `#aaaaaa` | `#cccccc` | `#888888` / `#e6edf3` |
| slate | `#7eb8f6` | `#63D0A6` | `#9b59b6` / `#8EA8FF` |
| poseidon | `#5DB8F5` | `#4caf50` | `#9b59b6` / `#A9DFFF` |
| sisyphus | `#D3D3D3` | `#919191` | `#B7B7B7` / `#F5F5F5` |
| charizard | `#F29C38` | `#4caf50` | `#9b59b6` / `#FFD39A` |

`reasoning-accent`, `browse-*`, and `cite-chip-*` values: derive per skin from the skin's primary accent (use the read-tier accent above as the source colour, and a 60%-luminance-darker variant for `*-dim` siblings). The implementer chooses exact hexes; reviewer enforces only that the values are visually consistent with the skin (not gold) by inspecting the skin under a manual `/skin <name>` smoke test.

### Tone variants — per-skin, NOT shared

`error-dim`, `success-dim`, `warning-dim`, `text-muted-dim` are **derived from each skin's own palette** (40%-luminance step from the corresponding non-dim color). They are NOT shared across skins.

Exception: `error-auth` (`#eab308`), `error-network` (`#f97316`), `error-timeout` (`#f59e0b`) ARE shared across all skins because they encode error-category semantics independently of skin palette. Implementer copies these three values verbatim into every new DESIGN.md (they are not currently overridable per skin).

For `mono`: derive `error-dim` etc. from greyscale steps (e.g., `error-dim: "#444444"`), not from chromatic colors. The shared `error-auth`/`error-network`/`error-timeout` triple is the single intentional chromatic exception in `mono`.

---

## Files changed

| File | Change |
|---|---|
| `pyproject.toml` | Add `skins/**/*` to `hermes_cli` package-data |
| `hermes_cli/skins/` | New dir, 11 DESIGN.md files (4 moved + 7 new) |
| `skins/catppuccin/`, `skins/matrix/`, `skins/solarized-dark/`, `skins/tokyo-night/` | Moved into `hermes_cli/skins/` |
| `skins/*.yaml` (4 files) | Deleted (legacy duplicates of the moved DESIGN.md files) |
| `skins/` (project root) | Deleted (empty after above) |
| `hermes_cli/skin_engine.py` | Add `_bundled_skins_dir()`; rename + extend `_resolve_user_skin_path` → `_resolve_skin_path`; add back-compat alias; expand `BUNDLED_SKIN_NAMES`; rewrite `list_skins()` and `load_skin()`; rename `_build_skin_config` → `_build_skin_config_from_yaml`; remove `_BUILTIN_SKINS`; update `_design_md_migration_ready()` path |
| `hermes_cli/tui/theme_manager.py` | Update import + call site (`_resolve_user_skin_path` → `_resolve_skin_path`); delete else-branch; delete `_builtin_skin_to_css()` |

---

## Tests

Targeted test files (must run green):

1. **`tests/tui/test_design_md_skin.py`** — `BUNDLED_SKIN_NAMES` grows 4 → 11.
   - The 4 parametrized tests at lines 305/310/315/321 (and the additional ones at 684/689/695, plus the loop at 735) automatically expand to 11 cases each. No code changes there beyond verifying assertions still hold.
   - **Line 791** has `assert set(BUNDLED_SKIN_NAMES) == {"matrix", "catppuccin", "solarized-dark", "tokyo-night"}` — update to the full 11-name set: `{"default", "ares", "mono", "slate", "poseidon", "sisyphus", "charizard", "matrix", "catppuccin", "solarized-dark", "tokyo-night"}`.
   - Line 385 (`from hermes_cli.skin_engine import _resolve_user_skin_path`) — update to `_resolve_skin_path`.
2. **`tests/tui/test_theme_manager.py`** — line 219 patches `"hermes_cli.skin_engine._resolve_user_skin_path"`. Update to `_resolve_skin_path`.
3. **`tests/test_theme_integration.py`** — five call sites (lines 334, 340, 346, 352, 372):
   - Lines 334/340/346/352: update `_build_skin_config` → `_build_skin_config_from_yaml`.
   - Line 372: replace `for name, data in _BUILTIN_SKINS.items()` with iteration over `BUNDLED_SKIN_NAMES`, loading each via `load_skin(name)` and asserting on the resulting `SkinConfig`. Intent (each builtin parses with a valid `syntax_scheme`) preserved; source-of-truth changes from dict to file.
4. **`tests/hermes_cli/test_skin_engine.py`** — lines 109 and 118 import `_BUILTIN_SKINS, _build_skin_config`; lines 112–113 and 119–120 iterate `_BUILTIN_SKINS.items()` calling `_build_skin_config(data)`. Rewrite both tests to iterate `BUNDLED_SKIN_NAMES` and call `load_skin(name)` instead. The original assertions about the resulting `SkinConfig` shape carry over unchanged.
5. **`tests/agent/test_display_emoji.py`** — lines 81/89 import `_build_skin_config` and call it with literal data dicts (lines 82, 90). Update both imports + calls to `_build_skin_config_from_yaml` (function preserved under the new name; literal-dict calling convention unchanged).
5b. **`tests/tui/test_startup_tte_pipeline.py`** — line 136 imports `_BUILTIN_SKINS`; line 139 iterates `_BUILTIN_SKINS.values()`. Replace with `from hermes_cli.skin_engine import BUNDLED_SKIN_NAMES, load_skin` and iterate `[load_skin(name) for name in BUNDLED_SKIN_NAMES]`. The test's intent (cross-skin TTE-pipeline compatibility) is preserved; the iterand changes from raw dict-data to materialized `SkinConfig` objects, which is what the rest of the test expects anyway.
6. **`tests/tui/test_eh_c_overlays.py`** — config overlay skin picker. Add 1 assertion: skin picker lists all 11 names. No structural changes.
7. **`tests/tui/test_bar_snr_p0.py`** — add 1 parametrized case using a non-default bundled skin (e.g., `slate`) to confirm switching works for a newly-bundled skin.
8. **NEW: `tests/tui/test_skin_coverage.py`** — parametrized over all 11 names in `BUNDLED_SKIN_NAMES`. Assertions (precise, no "visually consistent" language):
   - `load_skin(name)` returns a `SkinConfig` without raising.
   - For every key in §"Per-skin overrides" must-define list, the resolved `component_vars` value matches `^#[0-9a-fA-F]{6}$`.
   - For every name except `"default"`, the `tool-tier-read-accent` value is NOT `"#FFBF00"` (gold-leakage guard; the same assertion may be expanded to `tool-tier-search-accent`/`reasoning-accent` if desired).
   - `SkinConfig.description` equals the value in the §"Per-skin descriptions" table.
   - The bundled `default/DESIGN.md` file exists and parses (single explicit assertion at module load — guards the last-resort fallback).

No full TUI suite run. Targeted files only. Per project rules, never run `python -m pytest tests/tui/` — run only the listed files.

## Estimated scope

- ~450 lines deleted from `skin_engine.py` (`_BUILTIN_SKINS`)
- ~90 lines deleted from `theme_manager.py` (`_builtin_skin_to_css`)
- 11 DESIGN.md files in `hermes_cli/skins/` (4 moved, 7 new — ~120 lines each = ~840 lines new)
- ~30 lines changed in `skin_engine.py` (helper, rename, alias, expanded constant, rewritten `load_skin`/`list_skins`, updated migration-ready check)
- ~6 lines changed in `theme_manager.py` (import + call site + delete else-branch + delete helper)
- 1 line in `pyproject.toml`
- ~50 test assertion changes (split across 5 existing files + 1 new file)

Split criterion: single PR. The skin-engine code, theme_manager code, file moves, and test updates are mutually dependent (any one in isolation breaks the others). Splitting introduces a known-broken intermediate state.
