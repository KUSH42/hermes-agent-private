# KB — User-Configurable Keybindings Spec

**Status:** DRAFT
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Users on non-QWERTY/QWERTZ layouts (AZERTY, Dvorak, Colemak) and personal-preference rebinds
**Test file:** `tests/tui/test_kb_user_config.py`
**Estimated tests:** ~22
**Depends on:** `KB-LAYOUT-PARITY` merged (the default-binding refactor; this spec edits the same surface)

---

## Summary

Allow users to override default keybindings from `~/.config/hermes/config.yaml`
(or whichever config path the project already uses). Built on Textual 8.x's
official `Keymap` API (`App.set_keymap`), which is the supported, run-time-safe
way to remap bindings without monkey-patching `BINDINGS`.

Scope: per-action key remapping, multiple keys per action, removal of a
default, validation against the IL-KB-1 layout-safe whitelist (warning, not
error — power users on QWERTY-only setups are allowed to opt back into
brackets). Out of scope: per-widget rebinding (only top-level `HermesApp`
actions), modal-modifier sequences, dynamic mode-switching.

---

## Background — Textual's Keymap API

Textual exposes `App.set_keymap(keymap: Keymap)` where `Keymap` is a mapping
from binding ID (`namespace.action_name`) to a comma-separated key string.
This replaces the keys for matching `Binding` objects whose `id` matches; it
does NOT add new bindings. To support pure additions we register the binding
with a stub key in `BINDINGS` and override via keymap, OR we pre-register all
*possible* override slots — both approaches are evaluated in M1 below.

Each `Binding` in `app.py` and other widgets must have an explicit `id="..."`
assigned for keymap to target it. Currently most bindings do not.

---

## [KB-UC-H1] — Assign stable IDs to all rebindable bindings

### Problem

Most `Binding(...)` calls omit the `id` parameter, e.g.:

```python
Binding("ctrl+f", "open_history_search", "History search", show=False, priority=True),
```

Without an `id`, `set_keymap` cannot target it. Textual auto-derives an ID
from the action name, but auto-IDs are unstable across refactors.

### Fix

Add explicit `id="kb.<dotted_action>"` to every binding the user is allowed
to rebind. Pattern:

```python
Binding("ctrl+f", "open_history_search", "History search",
        id="kb.app.open_history_search", show=False, priority=True),
Binding("alt+comma", "collapse_left_pane",  "Collapse left",
        id="kb.app.collapse_left_pane",  show=False),
# legacy alias keeps the same id so it is also rebindable as a unit
Binding("ctrl+left_square_bracket", "collapse_left_pane",
        id="kb.app.collapse_left_pane.legacy_us", show=False),
```

The `legacy_us` suffix on the compat alias keeps it independently
addressable: a German user can blank `kb.app.collapse_left_pane.legacy_us` to
free up `Ctrl+[` for re-use, while leaving the primary `Alt+,` intact.

Decision: rebindable-by-default = every action surfaced in the KeymapOverlay
plus all pane / focus / overlay-toggle actions. Tool-panel internal bindings
(`r`, `c`, `j`, `k`, ...) are **not** rebindable in v1 — too many of them and
they live inside child widgets, not `App.BINDINGS`.

### Behavior table

| Binding location              | Has `id`? | Rebindable in v1? |
|-------------------------------|-----------|-------------------|
| `HermesApp.BINDINGS`          | yes       | yes               |
| `KeymapOverlay.BINDINGS`      | yes       | yes (escape, q, F1) |
| `OutputPanel.BINDINGS`        | yes       | yes               |
| Tool-panel child bindings     | no        | no (deferred)     |
| Composer/input bindings       | yes       | yes               |

### Tests (4)

- `test_every_app_binding_has_kb_id` — iterate `HermesApp.BINDINGS`, assert
  every entry has a non-empty `id` starting with `"kb."`.
- `test_kb_ids_are_unique_per_action_or_legacy` — group by `id`, assert each
  group's action is identical (no two unrelated actions share an id).
- `test_legacy_aliases_have_legacy_us_suffix` — every binding using a forbidden
  AltGr-only key has an id ending in `.legacy_us`.
- `test_rebindable_actions_match_keymap_overlay` — every action displayed in
  `_KM_SECTIONS_WIDE` is reachable via at least one binding with a `kb.` id.

---

## [KB-UC-H2] — Load `keybindings:` block from config YAML

### Problem

No mechanism today to read user overrides.

### Fix

Add a `keybindings` top-level block to the existing config schema:

```yaml
keybindings:
  # action_id: "key" or [list of keys] or null to clear
  kb.app.collapse_left_pane: "ctrl+left"
  kb.app.collapse_right_pane: "ctrl+right"
  kb.app.toggle_center_split: ["alt+m", "ctrl+5"]
  kb.app.collapse_left_pane.legacy_us: null      # clear Ctrl+[
  kb.app.open_history_search: "ctrl+r"
```

Loader: `hermes_cli/tui/services/keys.py` (existing module — extend it). Add
`load_user_keymap(config: Mapping) -> dict[str, str | None]` returning the
mapping in the form `set_keymap` consumes (comma-joined keys; `None` ⇒ unbind).

Apply during `HermesApp.on_mount` after default `BINDINGS` register but before
the first frame: `self.set_keymap({...})`. Log each override at INFO with
`(id, default_keys, user_keys)`.

### Behavior table

| Config value             | Effect                                          |
|--------------------------|-------------------------------------------------|
| `"ctrl+r"`               | replace default keys with `ctrl+r`              |
| `["a", "b"]`             | replace with two keys, both fire the action     |
| `null` / `~`             | unbind (action becomes unreachable from keyboard)|
| `""`                     | unbind (alias for null)                         |
| key omitted from config  | default unchanged                               |
| unknown action id        | WARNING log, ignored                            |
| key contains forbidden char | WARNING log (IL-KB-1), still applied         |

### Tests (6)

- `test_load_user_keymap_passthrough` — string value passed through.
- `test_load_user_keymap_list_joined` — list joined with comma per Textual API.
- `test_load_user_keymap_null_means_unbind` — `None` → empty string in result.
- `test_load_user_keymap_unknown_id_warns` — unknown id logs WARNING, not in result.
- `test_load_user_keymap_forbidden_char_warns_but_applies` — `ctrl+[` warns
  but still appears in returned mapping.
- `test_load_user_keymap_empty_block_returns_empty_mapping` — `keybindings: {}`
  returns `{}` without raising.

---

## [KB-UC-H3] — Apply keymap on app mount; reload on `/reload-keys`

### Problem

`set_keymap` is a no-op if called before `BINDINGS` are registered (Textual
`MessagePump.action_create_default_bindings`). It must be called after mount.

### Fix

In `HermesApp.on_mount` (after pane wiring, before composer focus):

```python
try:
    user_map = load_user_keymap(self._config)
    if user_map:
        self.set_keymap(user_map)
        logger.info("kb: applied %d user keymap overrides", len(user_map))
except Exception:
    logger.exception("kb: keymap load failed; defaults retained")
```

Add a `/reload-keys` slash command that re-reads the config file and re-applies.
Useful when the user is iterating on bindings without restarting the TUI.

### Tests (4)

- `test_set_keymap_called_with_loaded_overrides_on_mount` — mock `set_keymap`,
  boot app with a config containing `keybindings:`, assert called once with
  the expected mapping.
- `test_set_keymap_not_called_when_block_absent` — assert `set_keymap` not
  called when `keybindings:` missing.
- `test_keymap_load_failure_logged_and_swallowed` — inject a faulty loader,
  assert `_log.exception` called and app still boots.
- `test_reload_keys_command_reapplies` — invoke `/reload-keys`, assert
  `set_keymap` called a second time with newly-read mapping.

---

## [KB-UC-M1] — IL-KB-1 gate accepts user-overrides as opt-in

### Problem

The default-binding gate from KB-LAYOUT-PARITY would fail if a user opts into
`ctrl+[` via config. The gate must distinguish:

1. **Default** bindings (must be layout-safe — gate enforces).
2. **User-overridden** bindings (user opted in — gate warns once at load,
   does not block).

### Fix

Split the invariant. Keep `IL-KB-1` for default `BINDINGS` only — it never
inspects the runtime keymap. Add a separate **runtime** logger in
`load_user_keymap` that emits `WARNING kb: user override uses non-layout-safe
key %s for %s` per offending entry, exactly once per app boot.

### Tests (3)

- `test_il_kb1_only_inspects_class_bindings_not_runtime_keymap` — gate runs
  green even when `set_keymap` would inject forbidden keys.
- `test_user_override_with_forbidden_key_warns_once` — load + apply config
  with `ctrl+[`, assert one WARNING.
- `test_user_override_with_safe_key_does_not_warn` — config with `alt+m`,
  assert no WARNING.

---

## [KB-UC-M2] — KeymapOverlay reflects active runtime keys

### Problem

KeymapOverlay rendering reads `_KM_SECTIONS_WIDE` literals — these show
*defaults*, not user overrides. A user who rebinds `Ctrl+F` to `Ctrl+R` still
sees "Ctrl+F" in the overlay.

### Fix

Replace the literal key strings with placeholders keyed by binding `id`:

```python
("Open history search",  KEY("kb.app.open_history_search")),
```

`KEY(id)` is a small renderer helper that resolves at render time:

1. Look up `app._bindings._keymap.get(id)` — if present, use that.
2. Else find the matching default `Binding(id=id)` in the live BINDINGS list.
3. Format with `format_chip` from `chip_format.py` for visual consistency.

### Tests (3)

- `test_keymap_overlay_shows_default_when_no_override` — render overlay with
  no overrides, assert "Ctrl+F" appears for history search.
- `test_keymap_overlay_shows_override_after_set_keymap` — call `set_keymap`,
  re-render, assert "Ctrl+R" appears, "Ctrl+F" does not.
- `test_keymap_overlay_shows_unbound_marker_when_user_clears` — set `null`
  for an action, render, assert e.g. `(unbound)` placeholder.

---

## [KB-UC-L1] — `hermes keys export` CLI subcommand

### Problem (low priority)

Discovering available `kb.*` ids requires reading source.

### Fix

Add `hermes keys export` (writes a YAML stub of all rebindable ids with their
current defaults) and `hermes keys check <path>` (validates a config without
booting the TUI).

### Tests (2)

- `test_keys_export_writes_yaml_with_all_kb_ids` — invoke export, parse
  output, assert every `kb.` id from BINDINGS is present.
- `test_keys_check_reports_unknown_ids_as_errors` — feed a config with
  `kb.bogus.action`, assert exit code != 0.

---

## Implementation order

1. **KB-UC-H1** — assign IDs (mechanical refactor; no behavior change yet).
2. **KB-UC-H2** — config loader (pure function; testable in isolation).
3. **KB-UC-H3** — wire into `on_mount`; first user-visible behavior change.
4. **KB-UC-M1** — gate + warning split.
5. **KB-UC-M2** — overlay live-binding rendering.
6. **KB-UC-L1** — CLI helpers (optional; can land separately).

H1 should ship as its own commit because the diff is large and mechanical;
review is easier when split from logic changes.

---

## Test file layout

```python
# tests/tui/test_kb_user_config.py

class TestKbUcH1BindingIds: ...   # 4 tests (KB-UC-H1)
class TestKbUcH2ConfigLoader: ...   # 6 tests (KB-UC-H2)
class TestKbUcH3MountWiring: ...   # 4 tests (KB-UC-H3)
class TestKbUcM1IlGateAndWarnings: ...   # 3 tests (KB-UC-M1)
class TestKbUcM2OverlayLiveKeys: ...   # 3 tests (KB-UC-M2)
class TestKbUcL1CliExportCheck: ...   # 2 tests (KB-UC-L1, optional)
# Total: 22 tests (20 if L1 dropped)
```

`H3` and `M2` need a mounted `HermesApp` (use existing `test_app.py` fixtures
or `Pilot`). All other tests are pure-Python on classes, mappings, and the
loader function.

---

## Open questions for review

1. Config path — does this project already have a single canonical config
   path, or is it merged from multiple files? The spec assumes the existing
   `_config` mapping accessible on `HermesApp`; verify before implementation.
2. Should tool-panel internal bindings (`r`, `c`, `j/k`, ...) be rebindable
   in v1, or genuinely deferred? Deferring keeps the diff manageable but
   leaves AZERTY users with hard-coded letters that may collide with system
   shortcuts.
3. Sequence (chord) bindings like the existing `ctrl+w+n` — Textual's keymap
   supports these, but the config YAML grammar needs an explicit form
   (probably `"ctrl+w,n"` per Textual). Settle the syntax during H2.
4. Should `/reload-keys` print a diff of what changed? Helpful for debugging,
   but adds UI surface.
