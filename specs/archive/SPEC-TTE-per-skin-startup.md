# Skin/TTE — Per-Skin Startup Effects + `default`→`hermes` Rename Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** custom TTE startup animation per bundled skin; matrix duration trim; rename `default` skin to `hermes`
**Test file:** `tests/tui/test_per_skin_startup_tte.py` (new) + edits to existing skin/TTE tests
**Estimated tests:** ~30

---

## Summary

Each bundled skin gets a startup TTE effect tuned to its palette/persona instead
of all skins sharing one global `display.startup_text_effect.effect`. The skin's
DESIGN.md may declare an `x-hermes.startup_tte` block (effect + optional params,
duration, fps); the resolver prefers it over `config.yaml`. The `matrix` skin
keeps its eponymous effect but with a hard ~3 s wall clamp so the rain fades to
the logo quickly. The `default` skin is renamed to `hermes` (directory, payload
`name`, default config value, registry entry); a backward-compatibility alias
maps persisted `"default"` to `"hermes"` with a one-time INFO log.

Effect picks (rationale: match palette + persona):

| Skin            | Effect       | Why                                                 |
|-----------------|--------------|-----------------------------------------------------|
| hermes (was default) | vhstape | Retro VHS scanlines on gold; user request           |
| ares            | laseretch    | Bronze-on-charcoal war room; laser burns text       |
| mono            | print        | Greyscale typewriter — no color implied             |
| slate           | slide        | Cool steel; clean directional slide                 |
| poseidon        | waves        | Ocean blue + cyan; literal water motion             |
| sisyphus        | crumble      | Stone monochrome; stones crumble + reform           |
| charizard       | burn         | Volcanic orange/black; fire ignites text            |
| matrix          | matrix       | Keep — clamp `max_wall_s` to 3.0                    |
| catppuccin      | bubbles      | Soft pastel mauve/lavender; floating bubbles        |
| tokyo-night     | beams        | Neon navy; scanning light beams                     |
| solarized-dark  | highlight    | Warm dark + amber; spotlight scan                   |

All picks are confirmed in the existing `EFFECT_MAP`
(`hermes_cli/tui/tte_runner.py:23`, 37 keys total). The validator imports
`EFFECT_MAP` lazily inside the validator function (see TTE-1 step 3) — not
because top-level import is expensive (it isn't; `tte_runner.py` keeps
`terminaltexteffects` imports inside `run_effect`), but to keep
`skin_engine.py`'s import graph independent of the TUI package layout.

---

## Single-PR justification (vs split)

Per project CLAUDE.md split criteria, a spec must split if it touches >2
independent subsystems, exceeds ~35 tests, or has a risky phase that needs
independent rollback. This spec touches three areas (skin engine, cli resolver,
DESIGN.md authoring) but the rename in TTE-3 is the *prerequisite* for TTE-2's
authored block (it lands inside the renamed `hermes/DESIGN.md` directory).
Splitting TTE-3 into its own spec would force two back-to-back PRs that touch
the same DESIGN.md path, with the second PR rebasing on the first's rename for
trivial benefit. Test count is 30, under 35. Implementation order
(TTE-3 → TTE-1 → TTE-2) keeps each phase independently revertable inside a
single PR.

---

## TTE-1 — Per-skin `startup_tte` override

### Problem

`HermesCLI._get_startup_text_effect_config` (`cli.py:4434`) reads only
`config["display"]["startup_text_effect"]`. The active skin has no input. Every
skin shares whichever effect is set globally; there is no way to declare "matrix
skin → matrix rain, charizard → burn".

### Fix

1. **Allow the new `x-hermes` key.** Edit `_X_HERMES_ALLOWED_KEYS`
   (`hermes_cli/skin_engine.py:1090`): add `"startup_tte"` to the frozenset.

   **Imports.** `MappingProxyType` is not currently imported in
   `skin_engine.py`. Add `from types import MappingProxyType` to the
   top-level import block (around `:215-:221`, alongside the existing
   stdlib imports). The DESIGN.md section's local import cluster
   (`:1075-:1080`) is `_re_dm`/`_os_dm`/`_dataclass_dm` aliases only —
   keep `MappingProxyType` at the top level.

2. **Add field to BOTH dataclasses.** The runtime materializes `SkinPayload`
   into `SkinConfig` via `skin_config_from_payload`
   (`hermes_cli/skin_engine.py:1540`); `get_active_skin()` returns
   `SkinConfig`. The new field must therefore be present on both:

   - `SkinPayload` (`skin_engine.py:1123`, `@dataclass(frozen=True)`):
     ```python
     startup_tte: Mapping[str, Any] = field(
         default_factory=lambda: MappingProxyType({})
     )
     ```
     `field(default_factory=...)` is required (frozen dataclass; bare
     `MappingProxyType({})` would share state across instances and trips
     dataclass linters).

   - `SkinConfig` (`skin_engine.py:570`):
     ```python
     startup_tte: Dict[str, Any] = field(default_factory=dict)
     ```
     (Plain `dict`, not `MappingProxyType`, to match the rest of `SkinConfig`'s
     mutable fields. The resolver only reads it.)

   - `skin_config_from_payload` (`skin_engine.py:1540`): copy the field —
     `startup_tte=dict(payload.startup_tte)`.

   - YAML → SkinConfig path (`_build_skin_config_from_yaml`,
     `skin_engine.py:686`): legacy YAML skins do **not** support
     `startup_tte`. The function uses `_bundled_default_payload()` as a
     defaults source; once TTE-2 lands, that payload will carry the hermes
     skin's `startup_tte`. **Do not inherit it.** Simply omit
     `startup_tte` from the `SkinConfig(...)` constructor call — the
     dataclass `field(default_factory=dict)` produces `{}` automatically.
     Add an inline comment at the call site reading
     `# legacy YAML skins do not inherit startup_tte from the bundled hermes default`
     so the omission is intentional, not accidental.
     If a legacy YAML file itself contains a top-level `startup_tte:`
     key (the legacy YAML schema does not document it), the existing
     YAML loader silently ignores unknown top-level keys; preserve that
     behavior — no warning, no error. Authoring `startup_tte` is a
     DESIGN.md-only feature.

3. **Validator: lazy import of `EFFECT_MAP`.** Inside
   `validate_design_md_payload` (`skin_engine.py:1216`), the function
   already binds `x_hermes = frontmatter.get("x-hermes", {}) or {}` at
   `:1253`. After the `_X_HERMES_ALLOWED_KEYS` membership loop
   (`:1255-:1258`), reuse that local:
   ```python
   if "startup_tte" in x_hermes:
       _validate_startup_tte_block(x_hermes["startup_tte"], source=source)
   ```
   The helper imports `EFFECT_MAP` lazily — not for cost (the import is
   cheap; `tte_runner.py` keeps `terminaltexteffects` loads inside
   `run_effect`) but to keep `skin_engine.py`'s import graph independent
   of the `hermes_cli.tui` package layout:
   ```python
   def _validate_startup_tte_block(raw: Any, source: str) -> None:
       if not isinstance(raw, dict):
           raise SkinError(f"{source}.x-hermes.startup_tte: must be a mapping")
       if not raw:
           return  # empty block is no-op
       from hermes_cli.tui.tte_runner import EFFECT_MAP  # lazy
       known = frozenset(EFFECT_MAP)
       ...  # key-whitelist + effect-membership + range checks
   ```
   The helper uses an explicit allowed-keys frozenset:
   ```python
   _STARTUP_TTE_ALLOWED_KEYS = frozenset({
       "effect", "max_wall_s", "max_frames", "fps", "params",
   })
   ```
   declared near `_X_HERMES_ALLOWED_KEYS` (`skin_engine.py:1090`).
   Any key not in the set raises
   `SkinError(f"{source}.x-hermes.startup_tte: unknown key {k!r}")`.

   The helper accepts:
   - `effect: str` — must be a key of `EFFECT_MAP`. The 37 keys present in
     `tte_runner.py:23-66` are: `matrix, blackhole, decrypt, laseretch,
     binarypath, synthgrid, beams, waves, rain, overflow, sweep, print,
     slide, highlight, wipe, colorshift, crumble, burn, errorcorrect,
     expand, fireworks, middleout, orbittingvolley, pour, randomsequence,
     rings, scattered, slice, smoke, spotlights, spray, swarm,
     thunderstorm, unstable, vhstape, bouncyballs, bubbles`. The 11 picks
     in TTE-2 are all in this set.
   - `max_wall_s: float | int` (optional, range `[1.0, 600.0]`)
   - `max_frames: int` (optional, range `[100, 100_000]`)
   - `fps: int` (optional, range `[1, 240]`)
   - `params: dict[str, Any]` (optional, opaque mapping passed straight to
     the TTE runner; not deep-merged with config — see resolver semantics
     below)
   Any other key, or values out of range, raises `SkinError`. An empty block
   (`startup_tte: {}`) is treated as absent — validator returns `{}`, no
   `effect` is required. A non-empty block **must** include `effect`; missing
   `effect` with other keys present raises `SkinError("startup_tte requires
   'effect' when other keys are set")`.

4. **Field extraction** in `load_design_md_payload`
   (`skin_engine.py:1283`): runs *after* `_resolve_all_refs` (`:1299`) so
   that any future `{vars.x}` reference inside `startup_tte` would be
   honored. For now, token refs inside `startup_tte` are unsupported —
   document this as out-of-scope. Extraction:
   ```python
   raw_tte = (x_hermes or {}).get("startup_tte") or {}
   startup_tte = MappingProxyType(dict(raw_tte))
   ```
   (Validation already ran in `validate_design_md_payload`; this path is
   pure copy.)

5. **Surface accessor on `SkinConfig`.** Add a method on `SkinConfig`
   (`:570`):
   ```python
   def get_startup_tte(self) -> Mapping[str, Any]:
       return self.startup_tte
   ```
   No fallback logic in this method — the resolver decides precedence.

6. **Resolver precedence** in `cli.py:4434`
   (`_get_startup_text_effect_config`):

   1. Reduced-motion check first (unchanged). If reduced-motion forces
      `effect=None`, return `None` immediately — skin override does NOT
      defeat reduced-motion.
   2. Read `config.yaml` block as today, including `enabled` flag.
   3. If `config["enabled"] is False`, return `None`. The skin override does
      NOT force-enable a globally-disabled TTE (user opt-out always wins).
   4. Fetch the active skin's `get_startup_tte()`. If empty (`{}`), return the
      config-only result (today's behavior).
   5. If skin block is non-empty:
      - `effect` from skin replaces config `effect`.
      - `max_wall_s`, `max_frames`, `fps` from skin override config when
        present; missing skin keys fall through to config defaults.
      - `params` from skin **replaces** config `params` entirely (no
        deep-merge). Rationale: TTE-effect params are per-effect; mixing
        config params written for one effect with skin params for another
        would produce invalid runner arguments.
      - If skin's `effect` is somehow not in `EFFECT_MAP` at resolver time
        (e.g. live patching during tests, or a future refactor that drops
        a name), log WARNING once per (skin-name, effect-name) pair and
        fall through to config `effect`. Implementation: a module-level
        `_warned_unknown_skin_effects: set[tuple[str, str]] = set()` in
        `cli.py`; add a private `_reset_for_tests()` resetter so tests
        can verify the once-per-pair behavior. If the config `effect` is
        also missing/empty after fallthrough, return `None` (today's
        behavior for missing config effect).

### Behavior table

| reduced-motion | `display.startup_text_effect.enabled` | skin `startup_tte`            | result                           |
|---------------:|---------------------------------------|-------------------------------|----------------------------------|
| on             | (any)                                 | (any)                         | None — reduced-motion wins       |
| off            | false                                 | (any)                         | None — user opt-out wins         |
| off            | true                                  | absent or `{}`                | config.effect (today's behavior) |
| off            | true                                  | `{effect: "burn"}`            | "burn" (skin wins)               |
| off            | true                                  | `{effect: "burn", max_wall_s: 3}` | burn @ 3 s wall              |
| off            | true                                  | `{effect: "burn", params: {a: 1}}` | skin params replace config params |
| (load time)    | (any)                                 | invalid effect or extra key   | `SkinError` at DESIGN.md load    |
| off            | true                                  | `effect` valid at load, missing from `EFFECT_MAP` at resolve time | WARNING log (once per pair) + fall through to config.effect |
| off            | true                                  | skin effect missing at resolve time AND config `effect` empty | None — same as today's "no effect configured" behavior |

### Tests (10)

- `test_skin_payload_startup_tte_parsed` — DESIGN.md with full block parses; fields land on payload; `MappingProxyType` is read-only.
- `test_skin_config_startup_tte_copied_from_payload` — `skin_config_from_payload` copies field.
- `test_skin_payload_startup_tte_absent` — no block → `startup_tte == {}`.
- `test_skin_payload_startup_tte_empty_block_is_noop` — `startup_tte: {}` parses without error and produces empty mapping.
- `test_skin_payload_startup_tte_other_keys_without_effect_raises` — `{max_wall_s: 5}` (no `effect`) → `SkinError`.
- `test_skin_payload_startup_tte_unknown_key_raises` — extra key → `SkinError`.
- `test_skin_payload_startup_tte_unknown_effect_raises` — `effect: "bogus"` → `SkinError`.
- `test_skin_payload_startup_tte_out_of_range_raises` — `max_wall_s: 0.5` → `SkinError`.
- `test_validator_uses_live_effect_map` — patch `EFFECT_MAP` to add a fake key, parse a payload using that key, assert no `SkinError` (proves lazy import + membership uses live map, not a frozen mirror).
- `test_yaml_skin_path_no_startup_tte` — legacy YAML skin loads with default `{}`.

### Resolver tests (6)

- `test_resolver_skin_overrides_config_effect` — config says `matrix`, skin says `burn` → resolved name = `burn`.
- `test_resolver_skin_partial_override_inherits` — skin sets only `effect`, config sets `max_wall_s=10` → wall = 10.
- `test_resolver_skin_does_not_force_enable` — config `enabled=false`, skin has effect → returns `None`.
- `test_resolver_reduced_motion_wins_over_skin` — reduced-motion on, skin has effect → returns `None`.
- `test_resolver_skin_params_replace_not_merge` — config `params={a:1}`, skin `params={b:2}` → resolved params = `{b:2}`.
- `test_resolver_no_skin_override_falls_through` — empty `startup_tte` → identical result to today.

---

## TTE-2 — Author per-skin `startup_tte` blocks (11 skins)

### Problem

DESIGN.md files for the 11 bundled skins do not declare `startup_tte`.

### Fix

Add a single block to each skin's `DESIGN.md` under `x-hermes:`. Examples:

```yaml
# skins/hermes/DESIGN.md (was default/)
x-hermes:
  ...
  startup_tte:
    effect: vhstape
    max_wall_s: 5.0
```

```yaml
# skins/matrix/DESIGN.md
x-hermes:
  ...
  startup_tte:
    effect: matrix
    max_wall_s: 3.0
    max_frames: 500
```

```yaml
# skins/charizard/DESIGN.md
x-hermes:
  ...
  startup_tte:
    effect: burn
    max_wall_s: 4.5
```

The full picks (all use the project default `fps: 60` unless noted):

| Skin           | effect    | max_wall_s | params                              |
|----------------|-----------|-----------:|-------------------------------------|
| hermes         | vhstape   | 5.0        |                                     |
| ares           | laseretch | 4.5        |                                     |
| mono           | print     | 3.5        |                                     |
| slate          | slide     | 3.5        |                                     |
| poseidon       | waves     | 5.0        |                                     |
| sisyphus       | crumble   | 4.5        |                                     |
| charizard      | burn      | 4.5        |                                     |
| matrix         | matrix    | 3.0        | `max_frames: 500`                   |
| catppuccin     | bubbles   | 4.5        |                                     |
| tokyo-night    | beams     | 4.5        |                                     |
| solarized-dark | highlight | 4.5        |                                     |

No skin overrides `fps`; the project default applies. Wall times target a
single, perceptible reveal beat — long enough for the effect to read, short
enough that nobody waits. `matrix` is the snappiest because rain-into-logo
is the most familiar; `hermes`/`poseidon` get an extra half-second because
their effects (`vhstape`, `waves`) ramp in.

### Tests (4)

- `test_all_bundled_skins_declare_startup_tte` — iterate `BUNDLED_SKIN_NAMES`, load payload, assert `startup_tte["effect"]` is set and is in `EFFECT_MAP`.
- `test_matrix_skin_caps_at_3s` — load matrix, assert `startup_tte["max_wall_s"] == 3.0`.
- `test_hermes_skin_uses_vhstape` — assert `startup_tte["effect"] == "vhstape"`.
- `test_matrix_skin_uses_matrix_effect` — assert `startup_tte["effect"] == "matrix"` for the matrix skin (does not enforce uniqueness; future skins are free to reuse any effect).

---

## TTE-3 — Rename `default` skin to `hermes`

### Problem

The flagship skin is named `default` — a generic placeholder, not a brand
name. The user wants it renamed to `hermes`. Persisted user configs may have
`display.skin: "default"` and must keep working.

### Step 0 — Enumeration (run before editing anything)

Run this to verify all `"default"`-as-skin sites; the implementer must
classify each result as **flip** (refers to skin) or **leave** (refers to
persona, dashboard theme, syntax theme, container task id, profile name,
etc.):

```sh
rg -n '"default"' --type py --type md -g '*.yaml' -g '*.yml' \
  -g '!**/optional-skills/**' -g '!**/plugins/**' \
  -g '!**/tools/browser*' -g '!**/tools/file_tools.py' \
  -g '!**/tools/code_execution_tool.py' -g '!**/tools/terminal_tool.py' \
  -g '!**/tools/mcp_oauth.py' -g '!**/tools/browser_camofox*'
```
Run from repo root (`/home/xush/.hermes/hermes-agent`).

Pre-classified hits (skin-related; **flip** to `"hermes"`):

| File | Lines | Kind |
|---|---|---|
| `hermes_cli/skin_engine.py` | 643, 659, 909, 920, 959, 963 | active-skin name + bundled-default fallback paths (line 659 is inside `_bundled_default_payload()`'s `_bundled_skins_dir() / "default" / "DESIGN.md"` — must flip to `"hermes"` or the legacy-YAML defaults loader 404s after the rename) |
| `hermes_cli/skins/default/` (rename) | dir | rename via `git mv` |
| `hermes_cli/skins/default/DESIGN.md` | `name:` field | rename inside file |
| `hermes_cli/skins/default/lint-report.md` | 11 | sed `default` → `hermes` (path + display) |
| `hermes_cli/config.py` | 829 | default config skin |
| `cli.py` | 514, 2045 (2 literals: `getattr(_skin, "name", "default") if _skin else "default"`), 2050 (`if skin_name == "default":` follow-up branch) | default config skin + name fallbacks |
| `hermes_cli/tui/overlays/config.py` | 123, 124, 472, 496 | overlay snapshot + cfg-fallback defaults — flip all four (123/124 = snapshot init; 472 = `cfg.get("display", {}).get("skin", "default")`; 496 = `[self._current_skin or "default"]`). Other `"default"` literals in this file (313 model section, 623 model fallback) are NOT skin-bound — leave. |
| `tui_gateway/server.py` | 3700 | skin-bound: `(_load_cfg().get("display") or {}).get("skin", "default")` returned over the wire as the skin-config response value — flip to `"hermes"`. Other `"default"` literals in this file (785, 879, 1050, 1332, 1678, 2661, 2700, 3648, 3717) are model/personality/session-id contexts, NOT skin — leave. |
| `hermes_cli/tui/theme_manager.py` | — | **DO NOT FLIP.** `theme_manager.py:507` `return "default"` is a step-tag enum (one of `"configured"`, `"default"`, `"emergency"`) per the docstring at `:488-:489`; it is not the skin name. Flipping it would break the public return contract of `load_with_fallback`. The `bundled_default` Path argument the caller passes in is what actually points at the renamed `hermes/` dir; that is handled by the `skin_engine.py` callers. |
| `tests/test_theme_integration.py` | 25, 31, 54, 58, 81, 109, 136, 141 — flip all 8 unconditionally. Alias coverage lives in the new `tests/tui/test_per_skin_startup_tte.py::TestDefaultRename` class, not here. | active-skin assertions |
| `tests/hermes_cli/test_skin_engine.py` | 15, 18, 24, 25, 33, 39, 45, 98, 146, 166, 172, 178, 181, 184 | flip every line — these test the bundled skin loader directly |
| `tests/test_cli_skin_integration.py` | 36, 96, 127 | flip — `set_active_skin("default")` calls |
| `tests/test_rich_output.py` | 3335 | flip — `set_active_skin("default")` |
| `tests/tui/test_design_md_skin.py` | 800-804 | flip — `test_bundled_skin_names_constant` asserts the literal tuple containing `"default"`; replace with `"hermes"` |
| `tests/cli/test_cli_save_config_value.py` | 22, 48 | flip — `"display": {"skin": "default"}` fixture + assertion on the round-trip value |
| `tests/agent/test_onboarding.py` | 61, 68 | flip — onboarding writes `display.skin` |
| `tests/tui/test_config_panel_fix.py` | 36 | flip — config-panel fixture sets `skin` field |
| `tests/tui/test_config_overlay.py` | 37 | flip — `skin="default"` kwarg in fixture |
| `tests/tui/test_eh_c_overlays.py` | 175, 176 | flip — `_snap_skin_name` / `_current_skin` strings round-trip through alias normalizer; tests assert active-skin name not alias path |
| `tests/tui/test_audit4_quick_wins.py` | 201 | flip — same overlay-state field |
| `tests/tui/test_startup_banner_polish.py` | 799, 814 | flip — these patch `get_active_skin_name()` to `"default"` and expect default-skin behavior; flip both to `"hermes"`. Add a separate `test_startup_banner_polish_default_alias` (in this spec's new test file) covering the alias path explicitly. |

**Leave** (NOT skin-related — verified false positives):

- `hermes_cli/completion.py:106`, `hermes_cli/profiles.py:*`, `agent/prompt_builder.py:1064` — profile/persona names
- `tools/**` — container task ids
- `hermes_cli/auth.py:3527` — auth key source
- `hermes_cli/tui/widgets/thinking.py`, `tests/tui/test_thinking_widget*.py`, `tests/tui/test_view_state_axis_bus.py`, `tests/tui/test_keystroke_log.py` — `DensityTier.DEFAULT.value == "default"` (density axis)
- `hermes_cli/tui/preview_panel.py:131`, `tests/tui/test_input_completion_ux.py:*`, `tests/tui/test_render_code_json.py:108` — Pygments syntax theme name
- `hermes_cli/tui/theme_manager.py` other than line 507 — checked; nothing else is skin-bound
- `tests/tui/test_theme_manager.py:199` — `tm.list_skins() == ["default", "aurora"]` is a mocked return value (does not reach the bundled-skins dir); leave as-is

### Fix

1. **Directory rename:** `git mv hermes_cli/skins/default hermes_cli/skins/hermes`.

2. **DESIGN.md frontmatter:** in `hermes_cli/skins/hermes/DESIGN.md`:
   - line 3: `name: default` → `name: hermes` (the loader keys off this).
   - line 4: `description: Hermes default — gold accent on near-black` →
     `description: Hermes — gold accent on near-black`. The skin is no
     longer the configurable "default"; the description shouldn't say so.
     Surfaces this string: `/skin` listings, `skin.description` accessor.
   (Frontmatter line numbering: line 1 is the `---` opener, line 2 is
   `version: alpha`, then `name:` on 3 and `description:` on 4.)

3. **Lint report:** rewrite three skin-bound occurrences in
   `hermes_cli/skins/hermes/lint-report.md`:
   - line 2 (frontmatter): `skin: default` → `skin: hermes`
   - line 6 (heading): `# DESIGN.md lint report — default` →
     `# DESIGN.md lint report — hermes`
   - line 11 (command path): `hermes_cli/skins/default/DESIGN.md` →
     `hermes_cli/skins/hermes/DESIGN.md`
   (Or regenerate the report from the renamed dir; either works.)

4. **Registry update:** `hermes_cli/skin_engine.py:1108`
   ```python
   BUNDLED_SKIN_NAMES = (
       "hermes", "ares", "mono", "slate", "poseidon", "sisyphus",
       "charizard", "matrix", "catppuccin", "solarized-dark", "tokyo-night",
   )
   ```

5. **Default config value:** change `"skin": "default"` → `"skin": "hermes"`
   in:
   - `hermes_cli/config.py:829`
   - `cli.py:514`

6. **Hardcoded fallbacks:** rewrite all skin-bound `"default"` literals
   listed in step-0's flip table:
   - `hermes_cli/skin_engine.py:643` — `_active_skin_name = "hermes"` (this is the post-rename source of truth for `get_active_skin()` when nothing has set the active skin yet; the alias normalizer only runs on user-supplied names through entry points)
   - `hermes_cli/skin_engine.py:659` — inside `_bundled_default_payload()`: `_bundled_skins_dir() / "hermes" / "DESIGN.md"`
   - `hermes_cli/skin_engine.py:909` — fallback path → `"hermes"`
   - `hermes_cli/skin_engine.py:920` — same → `"hermes"`
   - `hermes_cli/skin_engine.py:959` — `display.get("skin", "hermes")` (flip the literal even though the alias would also resolve it; flipping avoids a cold-start INFO log on every fresh-config bootstrap)
   - `hermes_cli/skin_engine.py:963` — `set_active_skin("hermes")` (same rationale: don't trip the alias on internal fallbacks)
   - `cli.py:2045` — flip both `"default"` literals in the `getattr` fallback expression to `"hermes"`
   - `cli.py:2050` — flip `if skin_name == "default":` branch test to `"hermes"`
   - `hermes_cli/tui/overlays/config.py:123, 124, 472, 496` — overlay snapshot defaults + cfg-skin fallbacks
   - `tui_gateway/server.py:3700` — wire response fallback for skin-config queries
   - `hermes_cli/tui/theme_manager.py:507` — **DO NOT FLIP** (step-tag enum, not skin name; see step 0 leave/flip table)

7. **Compatibility alias.** Add to `skin_engine.py` (near `_active_skin_name`
   declaration at `:643`):
   ```python
   _SKIN_NAME_ALIASES: Dict[str, str] = {"default": "hermes"}
   _alias_warning_logged: bool = False


   def _normalize_skin_name(name: str) -> str:
       global _alias_warning_logged
       canonical = _SKIN_NAME_ALIASES.get(name)
       if canonical is None:
           return name
       if not _alias_warning_logged:
           logger.info(
               "skin %r is now %r; auto-mapping for compatibility. "
               "Update display.skin in your config.yaml to silence this notice.",
               name, canonical,
           )
           _alias_warning_logged = True
       return canonical
   ```
   Notes:
   - `logger` is the existing module logger (`skin_engine.py:225`). Do **not**
     introduce a `_log` alias.
   - `global _alias_warning_logged` is required; without it the assignment
     silently shadows as a local and `UnboundLocalError` fires on first call.
     The flag is process-scoped (interpreter lifetime), which is the intended
     behavior — one INFO per process, not per call.
   - For tests, expose a private resetter:
     ```python
     def _reset_alias_warning_for_tests() -> None:
         global _alias_warning_logged
         _alias_warning_logged = False
     ```

   Apply normalization at the entry of `load_skin(name)` and
   `set_active_skin(name)`:
   ```python
   def load_skin(name: str) -> SkinConfig:
       name = _normalize_skin_name(name)
       ...

   def set_active_skin(name: str) -> SkinConfig:
       """Switch the active skin. Returns the new SkinConfig."""
       global _active_skin, _active_skin_name
       name = _normalize_skin_name(name)
       _active_skin_name = name
       _active_skin = load_skin(name)
       for fn in _invalidation_callbacks:
           try:
               fn()
           except Exception:
               pass  # NOTE: existing bare swallow at skin_engine.py:941;
                     # not fixed in this spec — flagged for separate exception-discipline pass
       return _active_skin
   ```
   The `init_skin_from_config` path also runs through `set_active_skin`, so
   it inherits normalization automatically. Note the existing
   `except Exception: pass` in the invalidation-callback loop violates the
   project exception-handling rule (CLAUDE.md "Exception handling"); it is
   out-of-scope for this spec but should be addressed in a follow-up
   exception-discipline sweep.

### Behavior table

| `config.display.skin` | active skin     | log line                    |
|-----------------------|-----------------|-----------------------------|
| (unset)               | hermes          | (none)                      |
| "hermes"              | hermes          | (none)                      |
| "default"             | hermes          | INFO once — alias deprecation, message contains both `'default'` and `'hermes'` |
| "default" (2nd call)  | hermes          | (none — flag latched)       |
| "matrix"              | matrix          | (none)                      |
| "bogus"               | hermes (fallback)| existing fallback warning   |

### Tests (10)

- `test_bundled_skin_names_lists_hermes_not_default` — registry has hermes, not default.
- `test_default_config_skin_is_hermes` — `CLI_CONFIG["display"]["skin"] == "hermes"`.
- `test_load_skin_default_aliases_to_hermes` — `load_skin("default")` returns the hermes payload.
- `test_load_skin_default_logs_alias_once` — first call logs INFO once and the message contains both `"default"` and `"hermes"`; second call does not log.
- `test_set_active_skin_default_resolves_hermes` — `set_active_skin("default")` ⇒ `get_active_skin_name() == "hermes"`.
- `test_hermes_skin_directory_exists` — `(skins_dir / "hermes" / "DESIGN.md").exists()`.
- `test_hermes_payload_name_field` — payload `.name == "hermes"`.
- `test_default_directory_removed` — `not (skins_dir / "default").exists()`.
- `test_active_skin_name_default_initial_value_is_hermes` — module-level default of `_active_skin_name`.
- `test_alias_does_not_force_enable_unrelated_default_strings` — `DensityTier.DEFAULT.value`, syntax theme `"default"`, persona `"default"`, container task id `"default"` are unaffected by the alias normalizer (it lives on the skin layer only).

---

## Implementation order

1. **TTE-3 first** — directory rename + alias. Lands the new path so TTE-2 can
   author the `startup_tte` block in the renamed `hermes/DESIGN.md` directly.
   Run step 0 enumeration before any edits.
2. **TTE-1 next** — schema + resolver. No skin file declares `startup_tte` yet,
   so this lands as a pure additive backend change with full tests passing
   against the absent block.
3. **TTE-2 last** — author the 11 blocks. Each block flips one assertion in
   `test_all_bundled_skins_declare_startup_tte` from "absent OK" to
   "must be set". Land in one PR after TTE-1's resolver is in.

---

## Test file layout

```python
# tests/tui/test_per_skin_startup_tte.py

class TestStartupTteSchema: ...        # 10 tests (TTE-1 parse + lazy-import)
class TestStartupTteResolver: ...      # 6 tests (TTE-1 precedence)
class TestSkinDeclarations: ...        # 4 tests (TTE-2)
class TestDefaultRename: ...           # 10 tests (TTE-3 incl. alias)
# Total: 30 tests
```

(Plus updates to existing skin-bound tests enumerated under TTE-3 step 0.)

All tests use `_FakeInput` / `tmp_path` DESIGN.md fixtures / monkeypatched
`get_active_skin()` / `_reset_alias_warning_for_tests()` between cases. No
full app run.

---

## Doc updates (non-spec)

- `docs/project_skin_palette_spec.md` — add a paragraph noting the new
  `x-hermes.startup_tte` block and listing the keys + ranges (mirror of
  TTE-1 step 3 validator).
- `~/.claude/skills/hermes-skin/SKILL.md` — append a dated changelog entry
  describing the new key, the per-skin picks table, and the
  `default`→`hermes` rename + alias.
- DESIGN.md authoring reference inside the skin skill (if present) — list
  `startup_tte` under x-hermes-allowed keys.
- The concept doc freeze (`docs/concept.md` v3.6 through 2026-05-11) does
  **not** apply to this spec — different surface (skins/TTE, not tool
  blocks).

Memory hygiene per project CLAUDE.md: after implementation merges, write
`project_spec_tte_per_skin_startup.md` in the project memory dir and add a
one-line pointer to `MEMORY.md`.

---

## Out of scope

- Adding new TTE effects to `EFFECT_MAP`.
- Changing TTE rendering pipeline, cache, or producer thread.
- Per-skin overrides for non-startup animations (ambient, drawbraille).
- A user-facing `/skin set hermes startup-effect burn` command (skins are
  declarative; users can still override via `config.yaml`'s
  `display.startup_text_effect`, which they already could).
- Token references (`{vars.x}`) inside `startup_tte`.
- Deep-merge of `params` between config and skin (skin replaces).
- Dropping the `"default"` alias — kept indefinitely.
