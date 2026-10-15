# TUI Slash Command Overhaul Spec

**Date:** 2026-04-20  
**Branch target:** `feat/slash-command-tui-overhaul`  
**Spec status:** Draft 3 (post-review rounds 1–2)

---

## 1. Executive Summary

The slash command system was bolted onto the Textual TUI as a "quickfix" during
the initial migration. The core routing (`_handle_tui_command`) is a long if-else
chain. Several TUI-only commands are entirely absent from `COMMAND_REGISTRY`.
The completion overlay shows nothing after a command name is accepted (no
subcommand completion). An escape-key bug prevents `SessionOverlay` from closing.
The `CommandsOverlay` uses a gateway-filtered data source that hides CLI-only
commands from TUI users. `CommandDef` has no `tui_only` field so TUI-specific
commands bleed into gateway surfaces.

This spec addresses all known gaps in three phases, targeting ~50 new tests.

---

## 2. Issues Found

### P0 — Blocking / Silent Failure

**SC-01: `/compact` and `/sessions` absent from COMMAND_REGISTRY**

`_handle_tui_command` intercepts `/compact` (toggles density) and `/sessions`
(opens `SessionOverlay`) but neither command appears in `COMMAND_REGISTRY`.
Consequences:
- Neither command appears in the completion overlay when the user types `/`.
- Neither command appears in `/help` or `/commands`.
- `/compact` and `/sessions` are invisible — users must already know about them.

Affected modules: `hermes_cli/commands.py`, `hermes_cli/tui/app.py`.

**SC-02: `SessionOverlay` missing from escape-key handler**

`_dismiss_all_info_overlays()` in `app.py` (line ~3541) includes `SessionOverlay`
in its loop:

```python
for cls in (HelpOverlay, UsageOverlay, CommandsOverlay, ModelOverlay,
             WorkspaceOverlay, SessionOverlay):
```

But the escape handler in `on_key` (line ~3997) does NOT include `SessionOverlay`:

```python
for _cls in (HelpOverlay, UsageOverlay, CommandsOverlay, ModelOverlay,
             WorkspaceOverlay):
```

Result: pressing Escape when `SessionOverlay` is visible does nothing. The user
has no keyboard path to close the session browser without pressing `q` (which
only works if `SessionOverlay` has focus, but it may not).

Affected modules: `hermes_cli/tui/app.py`.

**SC-03: No subcommand completion after a command is accepted**

When the user selects `/reasoning` from the completion overlay, the overlay
inserts `/reasoning ` (with trailing space). `_SLASH_FULL_RE = re.compile(r"^/([\w-]*)$")`
does not match because of the trailing space. `detect_context` also does not
trigger `SLASH_COMMAND` because the value contains a space after the command.
No completion provider is triggered for the argument position.

Commands with meaningful subcommands that get zero completion:
- `/reasoning [none|low|minimal|medium|high|xhigh|show|hide|on|off]`
- `/effects [beams|binarypath|...]`
- `/skills [search|browse|inspect|install]`
- `/cron [list|add|create|edit|pause|resume|run|remove]`
- `/voice [on|off|tts|status]`
- `/model [name]` (open-ended, but args_hint exists)
- `/rollback [N]` (numeric arg)

Affected modules: `hermes_cli/tui/input_widget.py`, `hermes_cli/tui/completion_context.py`.

### P1 — Significant UX Gaps

**SC-04: No `tui_only` field on `CommandDef`**

Commands that are meaningful only inside the Textual TUI (e.g. `/compact`,
`/sessions`, `/anim`, `/workspace`, `/tools` as overlay) cannot be marked
`tui_only=True`. Without this field:
- Gateway surfaces cannot filter them out.
- `COMMANDS_BY_CATEGORY` (used by gateway help) cannot exclude them.
- There is no way to add them to the registry without polluting gateway menus.

Currently `/anim` and `/workspace` are in the registry as `cli_only=True`,
which is semantically wrong (they are TUI-only, not CLI-only). The `cli_only`
field means "not available in gateways," but these commands are not available
in the plain prompt-toolkit CLI either.

Affected modules: `hermes_cli/commands.py`.

**SC-05: `CommandsOverlay` uses gateway-filtered data**

`CommandsOverlay._refresh_content()` calls `gateway_help_lines()` which only
returns commands where `_is_gateway_available()` is true. This hides all
`cli_only=True` commands (like `/skin`, `/config`, `/statusbar`, `/history`)
from TUI users who are the primary audience for `/commands`. TUI users see a
truncated command list.

Affected modules: `hermes_cli/tui/overlays.py`, `hermes_cli/commands.py`.

**SC-06: `q` binding with `priority=True` may dismiss overlay while user types**

`HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, `ModelOverlay`, and
`WorkspaceOverlay` all declare `Binding("q", "dismiss", priority=True)`.
When these overlays are visible and `HermesInput` is focused (e.g. after
dismiss restores focus but before the CSS transition completes), pressing
`q` may fire the overlay binding instead of inserting the character.

`HelpOverlay` is the most affected because it contains a `#help-search Input`
widget — a `q` keystroke in the filter box should not dismiss the overlay.
With `priority=True`, the binding fires regardless of where focus is inside
the overlay subtree.

Affected modules: `hermes_cli/tui/overlays.py`.

**SC-07: `SlashDescPanel` description display is sparse**

`SlashDescPanel._on_candidate` renders `c.description or "(no description)"`.
`SlashCandidate.description` is populated from `_slash_descriptions` which
carries only the `cmd_desc` string from `CommandDef.description`. The
`args_hint` field, which describes the usage syntax, is never shown.

When a user highlights `/rollback` in the overlay, the description panel shows
`"Remove the last user/assistant exchange"` (actually that's `/undo`; `/rollback`
shows `"List or restore filesystem checkpoints"`), but the expected usage
`/rollback [number]` is absent. Users must submit the command to see an error
hinting at usage.

Affected modules: `hermes_cli/tui/completion_overlay.py`, `hermes_cli/tui/app.py`
(`_populate_slash_commands`).

**SC-08: `HelpOverlay` does not refresh when plugins register commands post-mount**

`HelpOverlay.on_mount` builds `_commands_cache` from `COMMANDS_BY_CATEGORY`
once. If plugin commands are registered after mount (via `register_plugin_command`
→ `rebuild_lookups`), the overlay cache is stale. The `refresh_slash_commands`
method on `HermesApp` updates `HermesInput` but does not notify `HelpOverlay`.

Affected modules: `hermes_cli/tui/overlays.py`, `hermes_cli/tui/app.py`.

### P2 — Polish / Completeness

**SC-09: No keyboard shortcut hint in completion overlay**

Several commands have keyboard shortcuts displayed in `HintBar` or described
in `KeymapOverlay` but the completion overlay description panel shows no
shortcut hint. Examples:
- `/workspace` → `w` key
- `/help` → no dedicated key but prominently visible
- `/sessions` → `Ctrl+Shift+H`

Affected modules: `hermes_cli/tui/completion_overlay.py` (`SlashDescPanel`),
`hermes_cli/commands.py` (`CommandDef`).

**SC-10: Slash completion scoring ignores whether command is TUI-only**

When a user is in TUI mode, gateway-only commands like `/approve`, `/deny`,
`/status` should score lower (or be hidden). Currently all non-`gateway_only`
commands appear with equal weight. In TUI mode, pure gateway commands that
sneak in via aliases are harmless but confusing.

Affected modules: `hermes_cli/tui/input_widget.py` (`_show_slash_completions`).

**SC-11: `/tools` TUI vs CLI disambiguation is undocumented and fragile**

In `_handle_tui_command`, the check `if stripped == "/tools"` only fires when
there are NO arguments. `/tools list` falls through to CLI which handles the
list subcommand correctly. This split-personality behavior is not documented in
either the COMMAND_REGISTRY entry or the `_handle_tui_command` docstring.
If the condition order ever changes, the overlay might intercept `/tools list`.

Affected modules: `hermes_cli/tui/app.py`.

**SC-12: `_handle_tui_command` returns `False` for `/new`, `/title`, `/stop` (correct) but has no flash for unknown TUI commands**

When a user submits an unrecognized slash command (e.g. `/foobar`), the
function returns `False` and the text is forwarded to the CLI. The CLI will
echo an error via `_cprint`. However, this produces no immediate feedback in
the TUI — the user sees nothing until the CLI echoes. For clearly invalid
commands, an early flash hint would improve latency.

Affected modules: `hermes_cli/tui/app.py`.

**SC-13: No category grouping in slash completion overlay**

`VirtualCompletionList` renders all slash candidates as plain rows with no
category separators. `CommandDef.category` is available but unused in the
overlay. Grouping by category (`Session`, `Configuration`, `Tools & Skills`,
`Info`, `Exit`) would match the visual language of `HelpOverlay` and make
the overlay easier to scan.

Deferred: category rendering requires changes to `VirtualCompletionList`'s
`render_line()` fast path (currently O(viewport) with no concept of separators).
Adding separator rows means the item count no longer equals the row count,
breaking `virtual_size` calculation. This is a larger refactor — tracked
separately.

Affected modules: `hermes_cli/tui/completion_list.py`,
`hermes_cli/tui/path_search.py` (`SlashCandidate`).

**SC-14: `CompletionOverlay` does not clear `--slash-only` immediately on context switch**

If a user types `/help`, sees the slash overlay, then presses Backspace three
times (erasing `help`), then types `@foo`, `_update_autocomplete` calls
`_show_path_completions` which calls `_set_overlay_mode(slash_only=False)`.
However if the path search is still debouncing (120 ms), the overlay stays in
`--slash-only` mode briefly, hiding `PreviewPanel` while showing no slash
results. This is a brief cosmetic flicker but is observable at normal typing
speed.

Fix: In `_show_path_completions`, call `_set_overlay_mode(slash_only=False)`
immediately before starting the debounce timer. This is already what the
current code does (line 852: `self._set_overlay_mode(slash_only=False)` before
the timer setup) — the flicker is actually not present in current code.
SC-14 is a non-issue. Remove from active issues list; test 46 is respecified
as a regression guard.

Affected modules: none (confirmed non-issue after re-reading code).

---

## 3. Data Model Changes

### 3.1 `CommandDef` — add `tui_only` field

```python
@dataclass(frozen=True)
class CommandDef:
    name: str
    description: str
    category: str
    aliases: tuple[str, ...] = ()
    args_hint: str = ""
    subcommands: tuple[str, ...] = ()
    cli_only: bool = False
    gateway_only: bool = False
    gateway_config_gate: str | None = None
    tui_only: bool = False          # NEW: only meaningful in Textual TUI
    keybind_hint: str = ""          # NEW: shortcut shown in SlashDescPanel, e.g. "w"
```

Rules:
- `tui_only=True` implies `cli_only=True` for gateway filtering purposes.
- `tui_only` and `gateway_only` are mutually exclusive. This is enforced by a
  data-integrity test (test 12) rather than by `__post_init__` validation, to
  avoid making `CommandDef` construction raise at import time (which breaks test
  isolation). The invariant is: `not (cmd.tui_only and cmd.gateway_only)` for
  every entry in `COMMAND_REGISTRY`.
- `tui_only=True` commands appear in TUI slash completion and `/help` but are
  excluded from `gateway_help_lines()`, Telegram menus, and Discord slash commands.

### 3.2 `SlashCandidate` — add `args_hint`, `category`, and `keybind_hint` fields

```python
@dataclass(frozen=True, slots=True)
class SlashCandidate(Candidate):
    command: str = ""
    description: str = ""
    args_hint: str = ""         # NEW: usage syntax e.g. "[number]"
    category: str = ""          # NEW: from CommandDef.category
    keybind_hint: str = ""      # NEW: shortcut hint e.g. "w"
```

**Python/slots gotcha:** `SlashCandidate` uses `slots=True` in its dataclass
definition. Adding new fields with default values to a frozen+slots dataclass
requires Python 3.10+ (which is met: the project targets Python 3.11+). Each
new field must have a default value or `dataclasses.field(default="")` to avoid
breaking the frozen inheritance from `Candidate`. No keyword-only guard is needed
since all fields have defaults.

### 3.3 `_populate_slash_commands` — enrich candidates

`HermesApp._populate_slash_commands` must feed `args_hint`, `category`, and
`keybind_hint` into the description dict. The simplest approach: build a
`_slash_args_hints: dict[str, str]` and `_slash_keybind_hints: dict[str, str]`
alongside `_slash_descriptions`, and pass them through `set_slash_commands` or
a new `set_slash_command_meta(meta: dict[str, CommandDef])` call.

### 3.4 Subcommand completion context — new `CompletionContext` value

```python
class CompletionContext(Enum):
    NONE = 0
    SLASH_COMMAND = 1
    PATH_REF = 2
    NATURAL = 3
    PLAIN_PATH_REF = 4
    ABSOLUTE_PATH_REF = 5
    SLASH_SUBCOMMAND = 6          # NEW: "/cmd fragment" — arg completion
```

`detect_context` gains a new branch: when `head` matches
`r"^/([\w-]+)\s+([\w-]*)$"`, return
`CompletionTrigger(SLASH_SUBCOMMAND, group(2), start_of_group2)` with the
parent command encoded in a new `parent_command: str` field on `CompletionTrigger`.

```python
@dataclass(frozen=True, slots=True)
class CompletionTrigger:
    context: CompletionContext
    fragment: str
    start: int
    parent_command: str = ""     # NEW: populated only for SLASH_SUBCOMMAND
```

**slots + default gotcha:** `CompletionTrigger` also uses `slots=True`. Adding
`parent_command: str = ""` is valid (Python 3.10+ frozen slots dataclass with
default). All existing call sites construct `CompletionTrigger` with positional
args for the first three fields; `parent_command` defaults to `""`. No existing
call site needs updating because they rely on the default. Verify by grepping
all `CompletionTrigger(` constructor calls after the change to confirm no
four-positional-arg calls exist that would break.

The `_SLASH_SUBCMD_RE` regex must be checked before `_SLASH_RE` in `detect_context`
because `^/(\w+)\s+\w*$` is a strict superset of `^/[\w-]*$` when a space is
present. Inserting it before the `_SLASH_RE.match(head)` check is mandatory.

---

## 4. Implementation Phases

### Phase 1 — Registry & Escape Fix (P0s)

**Deliverables:**

1. Add `tui_only: bool = False` field to `CommandDef`.
2. Add `keybind_hint: str = ""` field to `CommandDef`.
3. Register the missing TUI-only commands:
   - `CommandDef("compact", "Toggle compact density layout", "Configuration", tui_only=True)`
   - `CommandDef("sessions", "Browse and resume recent sessions", "Session", tui_only=True, keybind_hint="Ctrl+Shift+H")`
4. Update existing entries that are TUI-only (wrongly marked `cli_only`):
   - `/anim` → add `tui_only=True` (keep `cli_only=True` for backward compat, or replace)
   - `/workspace` → already correct as `cli_only=True`; add `tui_only=True` annotation
5. Update `rebuild_lookups()` and `gateway_help_lines()` to exclude `tui_only=True`
   commands.
6. Update `COMMANDS_BY_CATEGORY` build loop to exclude `tui_only=True` from
   gateway surfaces but include them for TUI surfaces.
7. Fix escape handler in `HermesApp.on_key` to include `SessionOverlay`:
   ```python
   for _cls in (HelpOverlay, UsageOverlay, CommandsOverlay, ModelOverlay,
                WorkspaceOverlay, SessionOverlay):
   ```

**Tests (target: 12):**

| # | Test name | What it verifies |
|---|-----------|-----------------|
| 1 | `test_compact_in_registry` | `/compact` present in `COMMAND_REGISTRY` |
| 2 | `test_sessions_in_registry` | `/sessions` present in `COMMAND_REGISTRY` |
| 3 | `test_tui_only_excluded_from_gateway_help` | `gateway_help_lines()` excludes `tui_only` commands |
| 4 | `test_tui_only_in_commands_by_category` | `COMMANDS_BY_CATEGORY` includes `tui_only` entries (for TUI consumers) |
| 5 | `test_tui_only_excluded_from_telegram_menu` | `telegram_bot_commands()` excludes `tui_only` entries |
| 6 | `test_session_overlay_escape_closes` | `SessionOverlay` visible → Escape → not visible |
| 7 | `test_session_overlay_escape_restores_focus` | After close, `HermesInput` has focus |
| 8 | `test_compact_command_triggers_density_toggle` | `/compact` submit calls `action_toggle_density()` |
| 9 | `test_sessions_command_opens_overlay` | `/sessions` submit calls `action_open_sessions()` |
| 10 | `test_compact_appears_in_slash_completions` | `_show_slash_completions("")` includes `/compact` |
| 11 | `test_sessions_appears_in_slash_completions` | `_show_slash_completions("")` includes `/sessions` |
| 12 | `test_tui_only_and_gateway_only_mutual_exclusion` | Verify every entry in `COMMAND_REGISTRY` has `not (cmd.tui_only and cmd.gateway_only)` — both True on one entry is undefined behavior; test guards against this invariant at the data level, not via runtime `__post_init__` validation |

### Phase 2 — Subcommand Completion (P0 SC-03)

**Deliverables:**

1. Add `parent_command: str = ""` field to `CompletionTrigger`.
2. Add `SLASH_SUBCOMMAND = 6` to `CompletionContext`.
3. Update `detect_context` to detect `^/([\w-]+)\s+([\w-]*)$` and return
   `SLASH_SUBCOMMAND` with `parent_command` set to the matched command (without slash).
4. Add `_slash_subcommands: dict[str, list[str]]` to `HermesInput.__init__`.
5. Add `set_slash_subcommands(subs: dict[str, list[str]])` method to `HermesInput`.
6. Update `HermesApp._populate_slash_commands` to also call
   `inp.set_slash_subcommands(SUBCOMMANDS)`.
7. Add `_show_subcommand_completions(parent_cmd: str, fragment: str)` to `HermesInput`:
   - Lookup subcommands from `_slash_subcommands[f"/{parent_cmd}"]`.
   - Build `SlashCandidate` items where `command = f"/{parent_cmd} {sub}"` and
     `display = sub`.
   - Insert accepted subcommand by replacing the argument portion only (preserve
     the `/{parent_cmd} ` prefix in the input value).
8. Update `_update_autocomplete` to handle `SLASH_SUBCOMMAND` trigger.
9. Update `_accept_highlighted_candidate` to handle subcommand insertion:
   - For `SLASH_SUBCOMMAND` candidates: replace from `trigger.start` to cursor
     with the subcommand fragment, do NOT replace the full value.
10. Update `_set_overlay_mode` to accept `slash_only` for subcommand mode too
    (description panel should show the subcommand description when available;
    otherwise show the parent command description).

**Tests (target: 16):**

| # | Test name | What it verifies |
|---|-----------|-----------------|
| 13 | `test_detect_slash_subcommand_context` | `"/reasoning m"` → `SLASH_SUBCOMMAND, fragment="m", parent="reasoning"` |
| 14 | `test_detect_slash_subcommand_empty_fragment` | `"/reasoning "` → `SLASH_SUBCOMMAND, fragment="", parent="reasoning"` |
| 15 | `test_detect_slash_subcommand_no_trigger_mid_word` | `"/rea"` → `SLASH_COMMAND` not `SLASH_SUBCOMMAND` |
| 16 | `test_detect_slash_subcommand_with_path_prefix` | `"foo /reasoning m"` → `NATURAL` (not SLASH_SUBCOMMAND; slash not at pos 0) |
| 17 | `test_populate_slash_subcommands_called_on_mount` | `HermesApp.on_mount` calls `inp.set_slash_subcommands` |
| 18 | `test_set_slash_subcommands_stored` | `inp.set_slash_subcommands({"/reasoning": ["low","high"]})` → stored |
| 19 | `test_show_subcommand_completions_reasoning` | `_show_subcommand_completions("reasoning", "")` → 9 items |
| 20 | `test_show_subcommand_completions_fragment_filter` | `_show_subcommand_completions("reasoning", "hi")` → `["high", "xhigh"]` |
| 21 | `test_subcommand_no_completions_for_unknown_parent` | `_show_subcommand_completions("foobar", "")` → overlay hidden |
| 22 | `test_subcommand_accept_inserts_into_correct_position` | Accept `"low"` when value is `"/reasoning "` → `"/reasoning low "` |
| 23 | `test_subcommand_accept_replaces_existing_fragment` | Accept `"high"` when value is `"/reasoning lo"` → `"/reasoning high "` |
| 24 | `test_subcommand_overlay_visible_after_space` | Type `/reasoning ` → `CompletionOverlay.--visible` present |
| 25 | `test_subcommand_overlay_hidden_after_second_space` | Type `/reasoning low ` → overlay hidden (not a valid third arg) |
| 26 | `test_slash_subcommand_desc_panel_shows_parent_desc` | Subcommand candidate highlighted → `SlashDescPanel` shows parent command description |
| 27 | `test_subcommand_escape_hides_overlay` | Escape with subcommand overlay visible → overlay hidden |
| 28 | `test_subcommand_tab_accepts_highlighted` | Tab on subcommand overlay → calls `_accept_highlighted_candidate`, value updated correctly, overlay dismissed — distinct from test 23 which tests value splice logic in isolation; this test uses Pilot to press Tab via the full key path |

### Phase 3 — Description, Display, and Overlay Polish (P1/P2)

**Deliverables:**

1. **Fix SC-05** (`CommandsOverlay` uses gateway-filtered data):
   - Add `tui_help_lines() -> list[str]` to `commands.py` that includes all
     non-`gateway_only` commands (including `cli_only=True` and `tui_only=True`).
   - Update `CommandsOverlay._refresh_content()` to call `tui_help_lines()`.

2. **Fix SC-06** (`q` binding with `priority=True`):
   Three distinct sub-cases:
   - `HelpOverlay`: has a child `#help-search Input`. Change `Binding("q", "dismiss", priority=False)`. With `priority=False`, the focused `Input` captures `q` first and inserts it. When the overlay itself (not the Input) has focus, `q` still fires the binding. Escape path in `on_key` Priority -2 covers all cases.
   - `UsageOverlay`, `CommandsOverlay`, `ModelOverlay`: no text input children. Change to `priority=False`. These overlays do not capture focus (HermesInput retains focus). With `priority=False`, `HermesInput._on_key` would insert `q` instead of dismissing. Therefore these three overlays should remove the `q` binding entirely — they are dismissed exclusively via the Escape path in `on_key` Priority -2.
   - `WorkspaceOverlay`: same as above — no text input, does not capture focus. Remove `q` from `BINDINGS` entirely. Dismiss path: Escape via `on_key` Priority -2, or press `w` which calls `action_toggle_workspace`.
   - `SessionOverlay`: keep the `q` binding but change to `priority=False`. `SessionOverlay` captures focus via its row navigation (it has `BINDINGS` for `up`/`down`/`enter`/`n`). With `priority=False`, `q` fires when the overlay is focused. If `HermesInput` has focus somehow, `q` inserts normally.

3. **Fix SC-07** (`SlashDescPanel` shows args_hint):
   - Add `args_hint: str = ""` to `SlashCandidate`.
   - Update `HermesApp._populate_slash_commands` to build and pass
     `_slash_args_hints` dict to a new `inp.set_slash_args_hints(hints)` method
     on `HermesInput`.
   - Update `_show_slash_completions` to populate `args_hint` field on each
     `SlashCandidate`.
   - Update `SlashDescPanel._on_candidate` to render:
     ```
     /command [args_hint]
     
     Description text.  [keybind_hint]
     ```

4. **Fix SC-08** (`HelpOverlay` stale after plugin registration):
   - Add `_refresh_commands_cache()` method to `HelpOverlay`.
   - Call it from `HermesApp.refresh_slash_commands()` after updating input
     widget.

5. **Fix SC-09** (keyboard shortcut hint in overlay):
   - Feed `keybind_hint` from `CommandDef` through `_populate_slash_commands`
     into `SlashCandidate.keybind_hint`.
   - `SlashDescPanel._on_candidate` renders `[dim]  {keybind_hint}[/dim]` on
     the same line as the title when `keybind_hint` is non-empty.

6. **Fix SC-10** (gateway-only commands in TUI completion):
   - Update `_show_slash_completions` to filter out commands whose registry entry
     has `gateway_only=True`. These commands (`/approve`, `/deny`, `/status`,
     `/update`, `/sethome`, etc.) are meaningless in TUI mode.
   - Implementation: `HermesApp._populate_slash_commands` already iterates
     `COMMAND_REGISTRY`. Skip any `cmd.gateway_only=True` command when building
     the `names` list passed to `inp.set_slash_commands(names)`.
   - This is a one-line change in `_populate_slash_commands` (add
     `if not cmd.gateway_only:` guard to the name-appending loop). The same
     guard is already used in the `COMMANDS` dict build in `commands.py`.

7. **Fix SC-11** (`/tools` disambiguation comment):
   - Add a comment in `_handle_tui_command` at the `/tools` branch explaining
     that no-arg `/tools` opens `ToolsScreen` while `/tools <subcmd>` falls
     through to CLI. No behavioral change needed; this is a correctness note.

8. **Fix SC-12** (unknown command flash hint):
   - At the end of `_handle_tui_command`, before `return False`, check if the
     text matches `^/[\w-]+$` (bare `/{word}` with no spaces). If so, flash
     `"⚠  Unknown command — try /help for all commands"` with `duration=2.0`.
   - **Double-flash guard:** `_show_slash_completions` already flashes
     "Unknown command: /fragment" or "Did you mean: /xyz?" when the completion
     overlay has no results. The `_handle_tui_command` flash fires on Enter
     submission — at that point the completion overlay has been dismissed and
     the hint bar is clear. There is no double-flash because the overlay flash
     fires while typing (before Enter) and the submit flash fires after Enter.
     They are temporally disjoint.
   - Commands intentionally forwarded to CLI with no args check: `/new`, `/title`
     (no args), `/stop` are checked before the final `return False` guard and
     return False early — the bare-word guard below them never fires for these.
     Any bare `/{word}` that reaches the end failed ALL checks including the
     known-CLI-handled list.

**Tests (target: 22):**

| # | Test name | What it verifies |
|---|-----------|-----------------|
| 29 | `test_tui_help_lines_includes_cli_only_commands` | `tui_help_lines()` returns `/config`, `/history`, `/skin` etc. |
| 30 | `test_commands_overlay_shows_cli_only_commands` | `/commands` overlay lists `/config` |
| 31 | `test_commands_overlay_excludes_gateway_only` | `/commands` overlay does not list `/approve` |
| 32 | `test_q_binding_not_priority_on_help_overlay` | Pressing `q` in `#help-search` Input adds character, doesn't dismiss |
| 33 | `test_q_binding_not_priority_on_usage_overlay` | Same for `UsageOverlay` (HermesInput focused) |
| 34 | `test_slash_desc_panel_shows_args_hint` | Highlight `/rollback` → desc panel shows `[number]` |
| 35 | `test_slash_desc_panel_shows_keybind_hint` | Highlight `/sessions` → desc panel shows `Ctrl+Shift+H` |
| 36 | `test_slash_desc_panel_no_keybind_shows_nothing` | Highlight `/usage` → no stray keybind line |
| 37 | `test_help_overlay_refreshes_after_plugin_register` | Register plugin command → call `refresh_slash_commands` → overlay shows new command |
| 38 | `test_commands_overlay_refreshes_on_open` | `/commands` re-opens → shows fresh data (not stale mount cache) |
| 39 | `test_unknown_slash_command_flash_hint` | `/foobar` submit → `HintBar.hint` contains "Unknown command" |
| 40 | `test_known_cli_command_no_flash_hint` | `/new` submit → no "Unknown command" flash |
| 41 | `test_gateway_only_commands_excluded_from_slash_completion` | `_show_slash_completions("")` does NOT include `/approve`, `/deny`, `/status` (gateway-only commands filtered) |
| 42 | `test_populate_slash_commands_includes_args_hint` | `_populate_slash_commands` sets args_hint on slash candidates |
| 43 | `test_populate_slash_commands_includes_keybind_hint` | `_populate_slash_commands` sets keybind_hint on `/sessions` candidate |
| 44 | `test_tools_no_args_opens_overlay` | `/tools` (bare) opens `ToolsScreen` |
| 45 | `test_tools_with_args_falls_through` | `_handle_tui_command("/tools list")` returns False |
| 46 | `test_slash_mode_clears_on_path_context` | Regression guard for SC-14: type `/help` then replace with `@foo` — overlay is NOT in `--slash-only` mode when path search activates (confirms `_show_path_completions` clears slash-only before debounce timer, verifying existing correct behavior) |
| 47 | `test_slash_only_cleared_on_natural_context` | Type `/help` then delete all → type `foo` → overlay hidden, not stuck in slash-only |
| 48 | `test_compact_tui_only_not_in_gateway_help_lines` | `gateway_help_lines()` does not contain `/compact` |
| 49 | `test_workspace_overlay_q_binding_removed` | `WorkspaceOverlay.BINDINGS` does not contain a `q` binding after fix |
| 50 | `test_usage_overlay_q_binding_removed` | `UsageOverlay.BINDINGS` does not contain a `q` binding after fix |

---

## 5. UX Flows

### 5.1 Happy Path — Command With No Args

```
User types: /h
  → detect_context: SLASH_COMMAND, fragment="h"
  → _show_slash_completions("h")
  → VirtualCompletionList shows /help, /history
  → SlashDescPanel shows: "/help\n\nShow available commands."

User presses Tab (or highlights /help and presses Tab):
  → _accept_highlighted_candidate() → inserts "/help " → overlay hidden

User presses Enter:
  → action_submit() → post_message(Submitted("/help"))
  → on_hermes_input_submitted: _handle_tui_command("/help") → True
  → HelpOverlay shown with focus on #help-search
```

### 5.2 Happy Path — Command With Subcommand

```
User types: /re
  → SLASH_COMMAND, fragment="re"
  → overlay shows /reasoning, /retry, /reload-mcp, /resume

User presses Tab → inserts "/reasoning "
  → detect_context on "/reasoning ": SLASH_SUBCOMMAND, fragment="", parent="reasoning"
  → _show_subcommand_completions("reasoning", "")
  → overlay shows: none, low, minimal, medium, high, xhigh, show, hide, on, off
  → SlashDescPanel shows parent command description

User types "hi":
  → detect_context: SLASH_SUBCOMMAND, fragment="hi", parent="reasoning"
  → overlay shows: high, xhigh

User presses Tab → inserts "/reasoning high" + " " → overlay hidden

User presses Enter:
  → _handle_tui_command("/reasoning high") → False (not a TUI command)
  → CLI handles /reasoning high
```

### 5.3 Error Path — Unknown Command

```
User types: /foobar
  → SLASH_COMMAND, fragment="foobar"
  → _show_slash_completions: no matches, fuzzy rank finds nothing
  → HintBar flashes "Unknown command: /foobar" for 1.5s  ← while typing
  → overlay hidden

User presses Enter (ignoring the hint, submitting anyway):
  → action_submit() clears the hint bar (_last_slash_hint_fragment reset)
  → on_hermes_input_submitted → _handle_tui_command("/foobar")
  → all checks fail → bare-word guard fires:
    → _flash_hint("⚠  Unknown command — try /help for all commands", 2.0)  ← on submit
  → returns False → CLI receives "/foobar" → CLI echoes its own error via _cprint

Note: no double-flash occurs. The typing-time flash (1.5s) has already expired
by the time the user presses Enter (or the hint bar was cleared by load_text("")
in action_submit). The submit-time flash is the second, distinct feedback event.
```

### 5.4 Session Browser Open/Close

```
User types: /sessions → Enter
  → _handle_tui_command("/sessions") → True → action_open_sessions()
  → SessionOverlay.open_sessions() → add_class("--visible")
  → _load_sessions() worker starts

User presses Escape:
  → on_key priority -2 loop:
    → SessionOverlay in the list now → has_class("--visible") → True
    → action_dismiss() → remove_class("--visible") → focus HermesInput
```

### 5.5 Help Overlay With Filter

```
User types: /help → Enter
  → HelpOverlay.show_overlay() → focus #help-search
  → Full command list rendered by category

User types "sk" in the filter:
  → on_input_changed → _populate filtered to /skills, /skin, /workspace (matches "sk")

User presses q in filter:
  → q adds "q" to filter input (priority=False now; input captures first)
  → No dismiss

User presses Escape:
  → HelpOverlay BINDINGS fires → action_dismiss
  → overlay hidden, HermesInput focused
```

---

## 6. Textual-Specific Implementation Notes

### 6.1 `detect_context` changes (Phase 2)

Add the new `SLASH_SUBCOMMAND` regex **before** the existing `_SLASH_RE` check
so that `^/cmd\s+fragment` takes priority:

```python
_SLASH_SUBCMD_RE = re.compile(r"^/([\w-]+)\s+([\w-]*)$")

def detect_context(value: str, cursor: int) -> CompletionTrigger:
    head = value[:cursor]

    # SLASH_SUBCOMMAND must be checked before SLASH_COMMAND
    m = _SLASH_SUBCMD_RE.match(head)
    if m:
        parent_cmd = m.group(1)
        fragment = m.group(2)
        start = m.start(2)
        return CompletionTrigger(
            CompletionContext.SLASH_SUBCOMMAND, fragment, start,
            parent_command=parent_cmd,
        )

    m = _SLASH_RE.match(head)
    ...
```

`_SLASH_SUBCMD_RE` only triggers when the value is `^/word<space>[word]*$`. It
must not trigger for multiline input. **Important Python regex note:** in Python
without `re.MULTILINE`, `$` matches before a trailing `\n` as well as at
end-of-string (Python `re` docs: "Matches the end of the string or just before
the newline at the end of the string"). This means `^/([\w-]+)\s+([\w-]*)$`
WOULD match `"/reasoning low\n"` — which is a multiline input. Guard:
`_update_autocomplete` already checks `"\n" not in self.value` before calling
`detect_context` for slash paths. The new `SLASH_SUBCOMMAND` branch in
`detect_context` is only reached from `_update_autocomplete` after that guard,
so multiline input never reaches it. If `detect_context` is called directly from
tests with multiline input, the test must not expect `SLASH_SUBCOMMAND` to fire.

### 6.2 `CompletionTrigger` frozen dataclass — add `parent_command`

`CompletionTrigger` uses `slots=True` and is frozen. Adding a field with a
default works because Python dataclass slot + `default=""` is valid for frozen
dataclasses. All existing construction sites pass positional args for the first
three fields; the new fourth field defaults to `""` and breaks no existing code.

### 6.3 Subcommand accept — do not call `load_text()`

`_accept_highlighted_candidate` for `SLASH_SUBCOMMAND` must NOT replace the
entire input value (which would lose the parent command). Use `TextArea.insert()`
or splice `self.value` manually then `self.load_text(new_value)` — but note
that `load_text` resets undo history. Preferred approach:

```python
before = self.value[:trigger.start]   # e.g. "/reasoning "
after = self.value[self.cursor_position:]
new_value = f"{before}{subcommand} {after}".rstrip()
new_cursor = len(before) + len(subcommand) + 1
self.load_text(new_value)
self.cursor_position = new_cursor
```

The undo-history reset is acceptable for completion insertions (same as path
accept behavior).

### 6.4 `q` binding per-overlay analysis

The `q` dismiss binding requires different treatment per overlay type.

**`HelpOverlay`** — has a child `Input(id="help-search")`. Change
`Binding("q", "dismiss", priority=True)` → `priority=False`. Textual binding
dispatch order: focused widget's `_on_key` fires before any `priority=False`
ancestor binding. When the `#help-search` Input has focus, it captures `q` and
inserts the character. When the overlay itself is focused (no inner widget has
focus), `q` correctly fires the dismiss binding. This is the desired behavior.

**`UsageOverlay`, `CommandsOverlay`, `ModelOverlay`** — no child Input widgets.
These overlays are passive (they do not capture focus; `HermesInput` retains
focus while they are visible). Key events reaching the app: `HermesInput._on_key`
fires first and inserts `q`. The overlay's `q` binding never fires regardless
of priority setting. **Correct fix:** remove `Binding("q", "dismiss", ...)` from
these three overlays entirely. They are dismissed solely via the Escape path in
`on_key` Priority -2.

**`WorkspaceOverlay`** — no child Input widgets; does not capture focus. Same
analysis as above. The footer text currently reads `"w / esc to close"`. Remove
`Binding("q", "dismiss", priority=True)` entirely. The `w` key toggles workspace
via `HermesApp.on_key` and is not affected.

**`SessionOverlay`** — has keyboard navigation bindings (`up`/`down`/`enter`/`n`)
with `priority=True`, meaning it does capture focus for navigation. Change
`Binding("q", "dismiss", priority=True)` → `priority=False`. Since the overlay
has focus when active, `priority=False` is sufficient: `HermesInput` will not
receive `q` when `SessionOverlay` is focused. This also aligns `q` with less-
aggressive priority than its navigation keys.

### 6.5 `tui_only` field in `rebuild_lookups`

`rebuild_lookups()` must treat `tui_only=True` as implying `cli_only=True` for
gateway filtering:

```python
def _is_gateway_available(cmd: CommandDef, ...) -> bool:
    if cmd.tui_only:          # NEW guard
        return False
    if not cmd.cli_only:
        return True
    ...
```

`COMMANDS` and `COMMANDS_BY_CATEGORY` dicts need `tui_only` commands included
(for TUI consumers) — they are already not gateway-filtered by this helper.
Only `gateway_help_lines()`, `telegram_bot_commands()`, and Discord equivalents
call `_is_gateway_available`, so the change is localized.

### 6.6 Thread safety for `_refresh_commands_cache` on `HelpOverlay`

`HermesApp.refresh_slash_commands` is called from the event loop (it queries
`HermesInput` via `query_one`). Adding a call to
`self.query_one(HelpOverlay)._refresh_commands_cache()` is safe as long as
`_refresh_commands_cache` only touches DOM (which it does — calls
`_populate(entries)`). No threading concern.

### 6.7 Test file placement

| Phase | Test file |
|-------|-----------|
| 1 | `tests/hermes_cli/test_commands.py` (extend) + `tests/tui/test_slash_command_overlays.py` (extend) |
| 2 | `tests/tui/test_slash_subcommand_completion.py` (new file, 16 tests) |
| 3 | `tests/tui/test_slash_command_overlays.py` (extend) + `tests/hermes_cli/test_commands.py` (extend) |

---

## 7. Files That Move Together

- `hermes_cli/commands.py` + `tests/hermes_cli/test_commands.py`
- `hermes_cli/tui/completion_context.py` + `tests/tui/test_completion_context.py`
- `hermes_cli/tui/input_widget.py` + `tests/tui/test_hermes_input.py` + `tests/tui/test_input_completion_ux.py`
- `hermes_cli/tui/path_search.py` (SlashCandidate schema) + `hermes_cli/tui/input_widget.py`
- `hermes_cli/tui/app.py` + `tests/tui/test_slash_command_overlays.py`
- `hermes_cli/tui/overlays.py` + `tests/tui/test_slash_command_overlays.py`
- `hermes_cli/tui/completion_overlay.py` (SlashDescPanel) + `hermes_cli/tui/input_widget.py`

---

## 8. Summary

| Metric | Value |
|--------|-------|
| Issues found | 14 (2 P0, 4 P1, 6 P2 active + 2 P2 deferred/non-issue) |
| Phases | 3 |
| Tests targeted | 50 (12 + 16 + 22) |
| New files | `tests/tui/test_slash_subcommand_completion.py` |
| Extended files | `tests/hermes_cli/test_commands.py`, `tests/tui/test_slash_command_overlays.py`, `tests/tui/test_completion_context.py` |
| New production modules | None (all changes to existing files) |
