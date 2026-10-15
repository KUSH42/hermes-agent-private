# DESIGN.md Skin Rework — DM-K Deprecation Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** DM-K
**Parent spec:** `2026-04-24-design-md-skin-rework-spec.md`
**Test file(s):** `tests/tui/test_design_md_skin.py`, `tests/tui/test_theme_manager.py`
**Estimated tests:** 9

---

## Summary

This child spec defines the reversible warning window and the later removal gate
for legacy YAML skins. It does not authorize immediate YAML removal; it defines
the conditions that must be true before removal is implemented.

---

## DM-K1 — Warning window

### Problem

User skins currently live at `<HERMES_HOME>/skins/<name>.yaml`
(`hermes_cli/skin_engine.py:1195`), and `list_skins()` scans only `*.yaml`
(`hermes_cli/skin_engine.py:1176`). Removing the YAML loader in the same release
as DESIGN.md introduction would break existing user skins.

### Fix

After Phase 4 of the parent spec, YAML-only user skin loads emit a
`DeprecationWarning` that names the replacement path:

```text
<HERMES_HOME>/skins/<name>.yaml is deprecated; move it to
<HERMES_HOME>/skins/<name>/DESIGN.md.
```

Bundled YAML parity tests may load YAML without warnings until all bundled
DESIGN.md files exist.

### Behavior table

| Skin source | Files present | Warning |
|---|---|---|
| User | `<name>.yaml` only | `DeprecationWarning`. |
| User | `<name>/DESIGN.md` only | None. |
| User | Both | None; DESIGN.md wins. |
| Bundled parity test | YAML fixture | None until removal phase. |

### Tests (3)

- `test_user_yaml_only_emits_deprecation_warning` asserts warning text includes
  both old and new paths.
- `test_user_design_md_only_no_warning` asserts no warning.
- `test_user_both_formats_design_md_wins_no_warning` asserts DESIGN.md wins and
  no warning is emitted.

---

## DM-K2 — Removal gate

### Problem

The parent spec keeps YAML readable through Phase 5. A removal PR needs an
objective gate so it does not delete the YAML path before users have seen
warnings.

### Fix

Add a module-level constant `_YAML_DEPRECATED_SINCE: str = "X.Y.Z"` in
`hermes_cli/skin_engine.py` set in the Phase 4 PR to the version that ships the
warnings (e.g. `"0.42.0"`). Add a sibling helper:

```python
def _yaml_removal_unblocked(current_version: str) -> tuple[bool, list[str]]:
    """Return (allowed, blocking_reasons). Each reason is a human string."""
```

Removal is allowed iff **every** check passes:

| Gate item | Source of truth | Check |
|---|---|---|
| Warning release shipped | `pyproject.toml` `[project] version` vs `_YAML_DEPRECATED_SINCE` | `Version(current) > Version(_YAML_DEPRECATED_SINCE)` (strict; same version is the warning release itself, not the post-warning release). |
| Bundled DESIGN.md complete | Filesystem under `skins/` | `all((repo / "skins" / name / "DESIGN.md").exists() for name in BUNDLED_SKIN_NAMES)`. |
| Default discovery flipped | `skin_engine` constant `_DESIGN_MD_DISCOVERY_DEFAULT` (set in Phase 4) | `is True`. |
| Authoring docs migrated | grep tokens in skill files | `_AUTHORING_DOCS_PRIMARY_DESIGN_MD` constant set in Phase 3 PR. |
| Migration notes present | File existence | `(repo / "docs" / "migration-yaml-to-design-md.md").exists()`. |

The helper is used both by the runtime removal guard and by the DM-K2 tests; no
ad-hoc release detection (no env var sniffing, no git tags, no PyPI lookups).

### Behavior table

| Gate item missing | Removal allowed |
|---|---|
| Warning release not shipped | No |
| Bundled DESIGN.md missing | No |
| Authoring docs still primary-YAML | No |
| All gate items present | Yes |

### Tests (3)

- `test_deprecation_gate_blocks_when_version_equals_deprecated_since` asserts
  `_yaml_removal_unblocked(_YAML_DEPRECATED_SINCE)` returns `(False, reasons)`
  where `reasons` names the strict-version-greater rule.
- `test_deprecation_gate_blocks_when_any_gate_item_missing` parametrises over
  the five gate items and asserts each individual missing item produces
  `(False, reasons)` naming that item.
- `test_deprecation_gate_passes_with_all_markers` asserts a fixture state with
  all five items satisfied returns `(True, [])`.

---

## DM-K3 — Removal scope

### Problem

YAML is used in runtime loaders, tests, docs, and bundled files. Partial removal
could leave dead scanner paths or stale docs.

### Fix

The removal PR must delete or convert these surfaces together:

- user-skin YAML discovery in `skin_engine.list_skins()`,
- legacy YAML path in `load_skin_payload()` except explicit compatibility tests,
- bundled `skins/<name>.yaml` files after parity is no longer needed,
- YAML-primary instructions in the skin skill and skin reference,
- YAML-only drift tests that duplicate DESIGN.md scanner coverage.

It must not delete PyYAML if other project features still import it.

### Tests (3)

- `test_legacy_yaml_loader_removed_after_gate` asserts YAML path raises the
  approved removal error after gate markers are set.
- `test_after_removal_no_bundled_flat_yaml` asserts no `skins/*.yaml`
  files remain when removal mode is active.
- `test_pyyaml_dependency_not_removed_by_skin_spec` asserts dependency removal
  is out of scope.

---

## Implementation order

1. DM-K1 ships first in Phase 4.
2. DM-K2 lands with release-marker plumbing after the warning release.
3. DM-K3 lands last and is independently revertible by restoring the legacy
   loader and YAML files.

---

## Test plan

Run only:

```bash
source venv/bin/activate
python -m pytest tests/tui/test_design_md_skin.py tests/tui/test_theme_manager.py -q
```

---

## Open questions

_(none — see DM-K2 fix and decisions below)_

## Decisions

- **Release marker:** module constant `_YAML_DEPRECATED_SINCE` in
  `hermes_cli/skin_engine.py` compared against the `pyproject.toml` `version`
  using `packaging.version.Version`. Strict-greater-than: the warning release
  itself does not unblock removal. Reason: deterministic, file-local, testable
  without filesystem mocks of unrelated systems (no `git describe`, no PyPI).

---

## Internal review log

Review pass 1: 0 HIGH, 0 MEDIUM, 0 LOW. Score: 10/10.

Review pass 2 (post-implementation pre-flight): MED — release-marker mechanism
was undefined, blocking gate test authoring. Fixed by pinning
`_YAML_DEPRECATED_SINCE` constant + `pyproject.toml` version comparison; added
helper `_yaml_removal_unblocked()` and split the gate tests into three
explicit cases (equal-version blocks, individual missing item blocks, all
satisfied passes). LOW — test name `test_no_bundled_flat_yaml_remains_after_removal`
renamed to `test_after_removal_no_bundled_flat_yaml` for clearer ordering.
Updated test count 8 → 9. 0 HIGH, 0 MEDIUM, 0 LOW after fixes. Score: 10/10.
