# TUI Wiring — Settings / Plugins-Toolsets / Effects Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-13, TUI-WIRE-14, TUI-WIRE-15
**Test file:** `tests/tui/test_wire_settings_plugins_effects.py`
**Estimated tests:** 32 (4+3+1+5+2+4+1+6+3+2 = 31 listed; one new `test_settings_tab_focus_map_no_keyerror` brings total back to 32)

---

## Summary

WIRE-13/14/15 add three TUI overlays plus their slash routes for command surfaces
that are currently `cli_only=True` and therefore mute under the Textual TUI:
`/config`, `/gquota`, `/plugins`, `/toolsets`, `/effects`, `/easteregg`.
`/codex-runtime` is **not re-registered here** — WIRE-1C-CODEX already owns
its TUI dispatch (`spec_tui_wire_1c_agentic_slashes.md:228`); this spec only
links it from the new SettingsOverlay as a button so it stays discoverable.

Pattern: every overlay is read-only by default with one action button per
mutable surface; dispatch adds new `cmd_parts[0] == "/foo"` branches to the
existing branch table in `hermes_cli/tui/services/commands.py` (currently
lines 216–239: `cmd_parts = stripped.split()` at :216, `/schedule` at :217,
`/new` at :227, `/title` at :231, `/stop` at :238). New branches MUST land
**after :239 (`/stop` block end) and BEFORE :242** (the `re.match(r"^/[\w-]+",
stripped):` registry-fallback block). No new modal layers, no new keybindings
beyond `escape`/`tab`.

**Decision — extend `ConfigOverlay`, do not fork.** ConfigOverlay
(`hermes_cli/tui/overlays/config.py:50`) already owns 6 tabs
(model/skin/syntax/reasoning/verbose/yolo) and a tab-bar binding scheme
(`_TABS` driving `Binding(t[1], f"goto_tab('{t[0]}')")` at line 112).
Adding a 7th `settings` tab keeps `ModalOverlayMixin` push/pop semantics,
draft-stash glue (`_DraftStashMixin`), and the `_aliases.py` registration
machinery uniform. A separate `SettingsOverlay` would duplicate ~70 lines of
chrome (CSS, BINDINGS, `_push_modal_on_mount=False`, `register_config_aliases`)
for one new screen.

---

## WIRE-13-SETTINGS-TAB — Add `settings` tab to ConfigOverlay

### Problem

`hermes_cli/commands.py:142–143` registers `/config` with `cli_only=True`. In the
TUI it currently flashes nothing (no TUI handler in
`hermes_cli/tui/services/commands.py`). `ConfigOverlay` covers picker-style
config but not the raw/runtime surfaces: codex-runtime mode, gateway-quota
inspection, current effective YAML path/snippet.

### Fix

Append `("settings", "7", "Settings")` to `_TABS` in
`hermes_cli/tui/overlays/config.py:50`. The body widget shows three
read-only rows + two action buttons:

| Row | Source |
|-----|--------|
| `Config path:` | `hermes_cli.config.get_config_path()` |
| `Codex runtime:` | `read_raw_config().get("codex_runtime", {}).get("mode", "auto")` |
| `Gemini quota:` | Literal string `"unavailable (not wired yet)"` (see WIRE-13-GQUOTA-SLASH — descoped; no helper) |

Buttons:
- `Edit codex-runtime` → dismisses overlay, dispatches `/codex-runtime`
  (handled by WIRE-1C-CODEX).
- `Refresh` → re-reads config (`read_raw_config()`). No quota helper to re-run.

Body lives at `hermes_cli/tui/overlays/_settings_tab.py` (new file, plain
`Widget` per spec §2.1 of overlay-consolidation contract — tab bodies are
not subclasses of overlay chrome).

### Tests (4)

- `test_settings_tab_added_to_tabs_roster` — `_TABS[-1] == ("settings","7","Settings")`.
- `test_settings_tab_hotkey_binding_registered` — `Binding("7", "goto_tab('settings')", priority=True)` present in `ConfigOverlay.BINDINGS`.
- `test_settings_tab_focus_map_no_keyerror` — set `active_tab="settings"`, call `_focus_active_tab()`; verify it returns cleanly without `KeyError` (settings tab has no OptionList → `focus_map.get("settings")` returns `None` → early `return`). LOW-2: ensures `_focus_active_tab` keeps working after the tab roster grows.
- `test_settings_body_shows_config_path` — body Static contains `str(get_config_path())`.
- `test_settings_refresh_button_re_reads_config` — patch `read_raw_config`; click `#settings-refresh`; verify second call.

---

## WIRE-13-CONFIG-SLASH — `/config` opens ConfigOverlay on settings tab

### Problem

`/config` has no TUI dispatch site. The slash dispatcher at
`hermes_cli/tui/services/commands.py:242` (`re.match(r"^/[\w-]+", stripped):`)
parses `cmd_name` and only routes registered names; `/config` is `cli_only`
so it currently falls through to whatever the unknown-slash fallback emits.

### Fix

Insert a branch in the slash dispatcher between `:239` (after `/stop`
flash-hint block) and `:242` (the `re.match(r"^/[\w-]+", stripped):`
registry-fallback block), mirroring the existing `cmd_parts[0] == "/foo"`
shape used by `/schedule`, `/new`, `/title`, `/stop`:

```python
if cmd_parts and cmd_parts[0] == "/config":
    overlay = app.query_one(ConfigOverlay)
    overlay.active_tab = "settings"
    overlay.show_overlay()
    return True
```

Return value is `True` (handled; do NOT forward to agent) to match the
`/stop` / `/title` precedent at :239 / :236.

### Tests (3)

- `test_slash_config_opens_overlay_on_settings_tab` — fake overlay, assert `active_tab=="settings"` + `show_overlay` called.
- `test_slash_config_in_registry_lookup` — `_resolve_command("config")` returns the existing `CommandDef` (sanity; no registry edit).
- `test_slash_config_does_not_fall_through_to_unknown` — assert dispatch returns before unknown-slash handler.

---

## WIRE-13-GQUOTA-SLASH — `/gquota` flashes summary

### Problem

`hermes_cli/commands.py:149–150` registers `/gquota` with `cli_only=True`. No TUI
handler. The CLI side reads quota via Google Code Assist auth state; the TUI
should surface the same number without forking the data source.

**Data-source audit (HEAD `5aad12a30`):** `grep -rn "gemini_quota\|gca_state\|code_assist_quota\|GcaQuota"` over `hermes_cli/` returns **zero hits**. No quota helper currently exists in the TUI tree to wrap.

### Fix

**DESCOPED to follow-up spec.** Per pass-1 review (MED-1): the data source
does not exist in the codebase today, and inventing a CLI counter is outside
the scope of "wire existing surfaces". WIRE-13-GQUOTA-SLASH is deferred to a
separate spec (`spec_tui_wire_13b_gquota.md`) that will land alongside (or
after) a real CLI quota counter.

Minimal placeholder in this spec: dispatcher branch flashes WARN, no helper,
no test for helper:

```python
if cmd_parts and cmd_parts[0] == "/gquota":
    app._flash_hint("Gemini quota: unavailable (not wired yet)", 2.5, level=_WARN)
    return True
```

This keeps `/gquota` from hitting the unknown-slash fallback while the real
data source is being built.

### Tests (1)

- `test_slash_gquota_warns_unavailable` — assert flash text contains `"unavailable"` and `level=_WARN`.

(Original 2 tests dropped; helper-bearing tests move to the follow-up spec.)

---

## WIRE-14-PLUGINS-OVERLAY — Read-only plugins overlay

### Problem

`hermes_cli/commands.py:321–322` registers `/plugins` `cli_only=True`. The
data source exists: `hermes_cli.plugins.PluginManager.list_plugins()` at
`hermes_cli/plugins.py:1336` (class `PluginManager` defined at `plugins.py:770`)
returns dicts with `name/version/kind/enabled/tools/hooks/commands/error`.
No TUI surface today.

### Fix

New `PluginsOverlay(_DraftStashMixin, ModalOverlayMixin, Widget)` at
`hermes_cli/tui/overlays/plugins.py`. Compose:
- Header: `"Plugins ({count} loaded)"`.
- `OptionList` rows: `f"{enabled_glyph} {name:24} v{version:10} {kind:8} tools={len(tools)}"`.
  (`tools` is a list per `list_plugins()` contract — display length, not the list repr. MED-4.)
  Glyph: `●` enabled, `○` disabled, `✗` error (with `error` non-empty).
- Footer: `Esc=close · Enter=toggle (NOT YET)`.

Enable/disable action is **out of scope** for this spec. The footer shows
`(NOT YET)` because `PluginManager` has no public `enable_plugin()` /
`disable_plugin()` method (verified — only `_get_disabled_plugins` /
`_get_enabled_plugins` at `plugins.py:180,196` are private gates read at
discovery time — verified at HEAD `5aad12a30`). Mark `OUT-OF-SCOPE`: write
toggle in a follow-up once a public mutator lands.

### Tests (5)

- `test_plugins_overlay_compose_no_plugins` — empty list → "No plugins" Static.
- `test_plugins_overlay_compose_with_plugins` — patch `list_plugins` → row count matches.
- `test_plugins_overlay_enabled_glyph_dot` — `enabled=True, error=None` → `●`.
- `test_plugins_overlay_disabled_glyph_ring` — `enabled=False` → `○`.
- `test_plugins_overlay_error_glyph_x` — `error="boom"` → `✗`.

---

## WIRE-14-PLUGINS-SLASH — `/plugins` opens PluginsOverlay

### Fix

Insert between `:239` and `:242` in `hermes_cli/tui/services/commands.py`,
alongside `/config` and `/toolsets` branches:

```python
if cmd_parts and cmd_parts[0] == "/plugins":
    app.query_one(PluginsOverlay).show_overlay()
    return True
```

PluginsOverlay must be mounted in `app.py` compose list alongside ConfigOverlay
(audit: `grep -n "ConfigOverlay()" hermes_cli/tui/app.py` during implementation
to find the mount block).

### Tests (2)

- `test_slash_plugins_opens_overlay` — assert `show_overlay` called.
- `test_plugins_overlay_mounted_in_app_compose` — search `app.py` compose for class name.

---

## WIRE-14-TOOLSETS-OVERLAY — Read-only toolsets overlay

### Problem

`hermes_cli/commands.py:237–238` registers `/toolsets` `cli_only=True`. Data
source (verified at HEAD `5aad12a30`):
- `toolsets.py:734` `get_toolset_names()` (module is at repo root `./toolsets.py`, not under `hermes_cli/agent/`)
- `toolsets.py:801` `get_toolset_info(name)`
- `hermes_cli/tools_config.py:54` `CONFIGURABLE_TOOLSETS`
- `hermes_cli/tools_config.py:97` `_DEFAULT_OFF_TOOLSETS`
- `hermes_cli/tools_config.py:147` `_get_effective_configurable_toolsets()`

### Fix

New `ToolsetsOverlay` at `hermes_cli/tui/overlays/toolsets.py`. Compose:
- Header: `"Toolsets ({count})"`.
- OptionList rows: `f"{enabled_glyph} {name:20} {tool_count:>3} tools  {label}"`.
  Enabled glyph derived from `tools_config.CONFIGURABLE_TOOLSETS` (line 54)
  membership + `_DEFAULT_OFF_TOOLSETS` (line 97). Plugin-sourced rows tagged `[plugin]`.
- Footer: `Esc=close` (no in-overlay toggle — that lives in `hermes tools` CLI).

### Tests (4)

- `test_toolsets_overlay_compose` — patch `get_toolset_names` → row count.
- `test_toolsets_overlay_default_off_glyph` — `"discord"` in `_DEFAULT_OFF_TOOLSETS` → `○`.
- `test_toolsets_overlay_plugin_tag` — patch `_get_effective_configurable_toolsets` to return plugin entry → row ends with `[plugin]`.
- `test_toolsets_overlay_tool_count` — patch `get_toolset_info` → row shows tool count.

---

## WIRE-14-TOOLSETS-SLASH — `/toolsets` opens ToolsetsOverlay

### Fix

Insert between `:239` and `:242` in `hermes_cli/tui/services/commands.py`:

```python
if cmd_parts and cmd_parts[0] == "/toolsets":
    app.query_one(ToolsetsOverlay).show_overlay()
    return True
```

### Tests (1)

- `test_slash_toolsets_opens_overlay` — assert `show_overlay` called.

---

## WIRE-15-EFFECTS-OVERLAY — Effects picker with preview

### Problem

WIRE-1C-EFFECTS only flashes "Listing effects…" or a name (or a Usage WARN
for the no-arg case — see HIGH-4 coordination below). The real catalogue
sits in `hermes_cli/tui/tte_runner.py:41` `EFFECT_MAP` (entries are
`{name: (module_path, ClassName)}` — verified at HEAD `5aad12a30`). No
overlay surface today.

### Fix

New `EffectsOverlay` at `hermes_cli/tui/overlays/effects.py`. Compose:
- Header: `"Effects ({count})"`.
- OptionList rows: `f"{name:18}  {spec[1]}"` (where `spec = EFFECT_MAP[name]`
  and `spec[1]` is the `ClassName` — `spec[0]` is the module path). Sorted by name. MED-2.
- Footer: `Esc=close · Enter=preview (3s in OutputPanel)`.

Preview action: on Enter / row activation, dismiss overlay, call
`run_effect(name, "Hermes")` (existing API at `tte_runner.py:369`,
verified at HEAD `5aad12a30`).

**MED-3 correction:** `app.skin` does **not** exist on `HermesApp` (verified
via `grep -rn "self\.skin\s*=\|app\.skin\b"` — zero hits in production code).
The `skin=` kwarg on `run_effect` is `None`-defaulted and the existing CLI
caller in `hermes_cli/tui/app_utils.py:76` already omits it. This spec
follows that precedent: no `skin=` is passed; gradient stops fall back to the
`#FFD700/#FFBF00/#CD7F32` defaults baked into `tte_runner` at lines 186–188
and 424–426. A future WIRE spec can thread skin palette into TTE once a
`skin.get_color(key, default)` surface exists.

Preview text is fixed at `"Hermes"`; spec does not surface user-text input —
that's the slash-command path (`/effects <name> <text>`).

### Tests (6)

- `test_effects_overlay_lists_all_from_effect_map` — row count == `len(EFFECT_MAP)`.
- `test_effects_overlay_rows_sorted_alphabetical` — first row name `<=` last.
- `test_effects_overlay_row_format` — row text matches `f"{name:18}  {ClassName}"`.
- `test_effects_overlay_enter_calls_run_effect` — patch `run_effect`; activate row; assert called with that name + `"Hermes"`.
- `test_effects_overlay_enter_dismisses_overlay` — `_visible` False after activation.
- `test_effects_overlay_run_effect_missing_dependency_flashes_warn` — `run_effect` returns `False`; assert WARN flash.

---

## WIRE-15-EFFECTS-SLASH — `/effects` opens EffectsOverlay when no arg

### Problem

WIRE-1C-EFFECTS (per `spec_tui_wire_1c_agentic_slashes.md:293–300`) handles
three subcases:
- `len(cmd_parts) > 1 and cmd_parts[1].lower() == "list"` → flash `"Listing effects…"`
- `len(cmd_parts) > 1` (any other arg) → flash `f"Effect: {cmd_parts[1]}"`
- `else` (no-arg) → flash `"Usage: /effects <name> [text] | list"` at `level=_WARN`

There's no entry that opens the overlay.

### HIGH-4 — Merge order with WIRE-1C-EFFECTS

WIRE-15-EFFECTS-SLASH **supersedes the no-arg `else` branch** of WIRE-1C-EFFECTS.
The merge plan is **option (b): WIRE-15 lands AFTER WIRE-1C is merged, and
the WIRE-15 implementation commit replaces the `else` arm in-place** so a
no-arg `/effects` opens the overlay instead of flashing the Usage WARN.

Concretely, the post-WIRE-15 dispatcher branch reads:

```python
if cmd_parts and cmd_parts[0] in ("/effects", "/easteregg"):
    if len(cmd_parts) > 1 and cmd_parts[1].lower() == "list":
        app._flash_hint("Listing effects…", 1.5)  # WIRE-1C-EFFECTS: unchanged
    elif len(cmd_parts) > 1:
        # WIRE-1C-EFFECTS unchanged; future WIRE will call run_effect() here
        app._flash_hint(f"Effect: {cmd_parts[1]}", 2.0)
    else:
        # WIRE-15 replaces the prior Usage-WARN flash
        app.query_one(EffectsOverlay).show_overlay()
    return True
```

If WIRE-1C-EFFECTS is **not** merged when WIRE-15 lands, the WIRE-15
implementation must include the full three-branch block above (not just the
no-arg overlay branch) so the surface is complete.

### Tests (3)

- `test_slash_effects_no_arg_opens_overlay` — assert `show_overlay` called; assert WIRE-1C Usage-WARN flash NOT fired.
- `test_slash_effects_with_arg_falls_through_to_effect_flash` — does not open overlay; assert flash text contains `cmd_parts[1]` (WIRE-1C `Effect: <name>` branch).
- `test_slash_effects_list_falls_through_to_flash` — does not open overlay; existing WIRE-1C `list` flash fires.

---

## WIRE-15-EASTEREGG-SLASH — `/easteregg` shares dispatch with `/effects`

### Decision — share, do not fork

`hermes_cli/commands.py:204–205` already aliases `easteregg → effects`
(line 204 is the CommandDef header; line 205 is `cli_only=True, aliases=("easteregg",)`). The
`/easteregg` slash hits the same `/effects` `CommandDef`. WIRE-15-EFFECTS-SLASH
above branches on `cmd_parts[0] in ("/effects", "/easteregg")`. No second
overlay, no second registry entry. Confirms the alias from WIRE-1C.

### Tests (2)

- `test_slash_easteregg_alias_opens_effects_overlay` — same as `/effects` no-arg path.
- `test_easteregg_resolves_to_effects_commanddef` — `resolve_command("easteregg").name == "effects"`.

---

## Out-of-scope (explicit)

- Plugin enable/disable mutations — `PluginManager` has no public mutator;
  blocked on upstream API.
- `/codex-runtime` TUI dispatch — owned by WIRE-1C-CODEX.
- User-typed preview text in EffectsOverlay — slash path covers it.
- `_gquota` data source — if helper returns `"unavailable"`, flash WARN and
  ship; full quota wiring is a separate spec.

---

## Implementation order

1. **WIRE-13-SETTINGS-TAB** — pure addition to ConfigOverlay; no dispatch dependency.
2. **WIRE-13-CONFIG-SLASH** — depends on (1) for `active_tab="settings"`.
3. **WIRE-13-GQUOTA-SLASH** — independent; produces helper reused by (1).
4. **WIRE-14-PLUGINS-OVERLAY + SLASH** — independent of 13.
5. **WIRE-14-TOOLSETS-OVERLAY + SLASH** — independent of 13/14-plugins.
6. **WIRE-15-EFFECTS-OVERLAY + SLASH + EASTEREGG** — coordinates with
   WIRE-1C-EFFECTS dispatcher; land after WIRE-1C is merged or
   stage the no-arg branch behind a `_resolve_command` guard.

---

## Test file layout

```python
# tests/tui/test_wire_settings_plugins_effects.py

class TestSettingsTab: ...            # 5 tests (4 + focus_map_no_keyerror)
class TestConfigSlash: ...            # 3 tests
class TestGquotaSlash: ...            # 1 test  (descoped: 2 → 1; helper-bearing tests move to follow-up spec)
class TestPluginsOverlay: ...         # 5 tests
class TestPluginsSlash: ...           # 2 tests
class TestToolsetsOverlay: ...        # 4 tests
class TestToolsetsSlash: ...          # 1 test
class TestEffectsOverlay: ...         # 6 tests
class TestEffectsSlash: ...           # 3 tests
class TestEasteregg: ...              # 2 tests (LOW-3: typo fix — was TestEasteregggSlash)
# Total: 32 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted patches on
`list_plugins`, `get_toolset_names`, `EFFECT_MAP`, `run_effect`,
`read_raw_config`. No full app runs.

---

## Split note

32 tests ≤ 35 threshold — single spec. If implementation finds WIRE-15
expanding (user-text preview input, per-effect param overrides), split into
`spec_tui_wire_13_14_settings_plugins.md` (24 tests) and
`spec_tui_wire_15_effects.md` (8 tests + new params subset).

---

## Review responses (pass 1)

All citations re-verified against worktree HEAD `5aad12a30` at
`/home/xush/.hermes/hermes-agent/.claude/worktrees/sync-main-and-wiring-specs`.

**HIGH-1 (commands.py line drift):** Re-cited every commands.py reference.
Authoritative worktree lines:
- `/config` → `:142–143` (header + `cli_only=True`)
- `/codex-runtime` → `:146` (header), block runs `:146–148`
- `/gquota` → `:149–150`
- `/effects` → `:204–205` (header + `cli_only=True, aliases=("easteregg",)`), subcommands run to `:223`
- `/toolsets` → `:237–238`
- `/reload-mcp` → `:314–315` (alias `("reload_mcp",)` on :315)
- `/plugins` → `:321–322` (was `:303` in pass-0 draft)

**HIGH-2 (helper-module line drift):** Re-cited. Modules live at:
- `toolsets.py:734` `get_toolset_names()`, `:801` `get_toolset_info()` (module is at repo root, NOT under `hermes_cli/agent/`).
- `hermes_cli/tools_config.py:54` `CONFIGURABLE_TOOLSETS`, `:97` `_DEFAULT_OFF_TOOLSETS`, `:147` `_get_effective_configurable_toolsets()`.
- `hermes_cli/plugins.py:770` `class PluginManager`, `:1336` `list_plugins()` (was `:1293` in pass-0 — drift after main-merge `5aad12a30`).

**HIGH-3 (dispatcher site):** Branch table at `hermes_cli/tui/services/commands.py:216–239`:
`cmd_parts = stripped.split()` at `:216`, `/schedule` at `:217`, `/new` at `:227`, `/title` at `:231`, `/stop` at `:238–240`, then `re.match(r"^/[\w-]+", stripped):` registry-fallback at `:242`. Spec updated: new branches land **between :239 (end of `/stop` block) and :242**. All four new branches (`/config`, `/gquota`, `/plugins`, `/toolsets`) return `True` to match `/stop` precedent (handled; not forwarded).

**HIGH-4 (WIRE-1C-EFFECTS coordination):** Chose option (b). WIRE-15 lands AFTER WIRE-1C and **replaces the no-arg `else` arm** of WIRE-1C-EFFECTS (which currently flashes the Usage WARN). Spec now spells out the full post-merge three-branch block in WIRE-15-EFFECTS-SLASH. Fallback noted: if WIRE-1C is not yet merged when WIRE-15 implements, WIRE-15 ships the full three-branch block itself.

**MED-1 (`_gquota_summary` data source):** Verified absent in HEAD (zero hits for `gemini_quota|gca_state|code_assist_quota|GcaQuota` in `hermes_cli/`). DESCOPED WIRE-13-GQUOTA-SLASH: dispatcher flashes `"Gemini quota: unavailable (not wired yet)"` at `level=_WARN`, no helper, no `_gquota.py` module. Helper-bearing work moves to follow-up `spec_tui_wire_13b_gquota.md`. Settings-tab row also shows the literal string.

**MED-2 (`EffectsOverlay` row format):** Fixed. Spec now reads `f"{name:18}  {spec[1]}"` with explicit note that `spec = EFFECT_MAP[name]` is `(module_path, ClassName)` and `spec[1]` is the ClassName.

**MED-3 (`app.skin` API):** Verified absent. `grep -rn "self\.skin\s*=\|app\.skin\b" hermes_cli/tui/` returns zero production hits. The `skin=` kwarg on `run_effect` is `None`-defaulted; existing CLI caller at `hermes_cli/tui/app_utils.py:76` already omits it. WIRE-15 follows that precedent — no `skin=` passed; gradient stops use the `#FFD700/#FFBF00/#CD7F32` defaults already baked into `tte_runner` at lines 186–188 and 424–426. Skin-palette threading deferred to a future WIRE spec once `skin.get_color(key, default)` exists.

**MED-4 (PluginsOverlay tools format):** Fixed. Row now reads `tools={len(tools)}` (not list repr).

**LOW-1 (32 tests OK):** Acknowledged. Test count preserved at 32 by adding the new `test_settings_tab_focus_map_no_keyerror` (LOW-2 coverage) and dropping one GQUOTA test (descope).

**LOW-2 (`_focus_active_tab` focus_map):** `focus_map` at `hermes_cli/tui/overlays/config.py:306–313` already uses `.get(self.active_tab)` with `if not sel: return` — settings tab has no OptionList and will short-circuit cleanly. No `focus_map` edit required, but added `test_settings_tab_focus_map_no_keyerror` to pin the behaviour so a future maintainer doesn't switch `.get` to `[]`.

**LOW-3 (`TestEasteregggSlash` typo):** Fixed → `TestEasteregg` in the test-file layout block.

**LOW-4 (`tte_runner.py:41, 369`):** Verified. `EFFECT_MAP` is at `:41`, `run_effect` def at `:369`.
