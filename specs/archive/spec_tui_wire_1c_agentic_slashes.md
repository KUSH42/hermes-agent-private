# TUI — WIRE-1C Agentic / Runtime Configuration Slashes Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** WIRE-1C-VOICE, WIRE-1C-GOAL, WIRE-1C-SUBGOAL, WIRE-1C-TOPIC, WIRE-1C-STEER, WIRE-1C-BG, WIRE-1C-PERSONALITY, ~~WIRE-1C-EFFECTS, WIRE-1C-EASTEREGG~~ (deferred to WIRE-15 — see B.4), WIRE-1C-CODEX, WIRE-1C-STATUSBAR, WIRE-1C-BUSY, WIRE-1C-INDICATOR, WIRE-1C-FOOTER
**Test file:** `tests/tui/test_wire_1c_agentic_slashes.py`
**Estimated tests:** 31
**Base commit verified:** `5aad12a30`

---

## Summary

Third of three splits of TUI-WIRE-1. Wires the **agentic / runtime-config** slash commands into the TUI composer pipeline. Every candidate is registered in
`hermes_cli/commands.py` (see line citations below) and is absent from
`hermes_cli/tui/services/commands.py::CommandsService.handle_tui_command`
(verified by reading lines 64–252 of `commands.py` — only `/undo`, `/retry`,
`/rollback`, `/density`, `/anim`, `/workspace`, `/sessions`, `/tools`,
`/layout`, `/help`, `/usage`, `/commands`, `/model`, `/verbose`, `/yolo`,
`/reasoning`, `/skin`, `/syntax`, `/dismiss`, `/clear`, `/schedule`, `/new`,
`/title`, `/stop` are handled).

The candidates partition cleanly into **two subsystems**, kept in one spec:

- **Subsystem A — TUI reactive toggle** (one command: `/voice`). Already has a
  reactive on `HermesApp` and a watcher, so the wiring is a flash + forward.
- **Subsystem B — agent text-injection / CLI-pipeline commands** (the
  remaining 13 commands). These have **no TUI state**: they are session/agent
  semantics owned by `cli.py` and the agent runtime. The TUI's job is
  *acknowledgement only* — flash a hint that the command was accepted, then
  return `False` so the existing CLI pipeline executes the real work. This
  matches the pattern already used for `/schedule`, `/new`, `/title`, `/stop`
  in `handle_tui_command` (commands.py:217–240).

No new overlays. No new reactives. No new services. The TUI surface is
intentionally thin because these commands are not TUI concerns — they are
agent / session / CLI-config concerns.

Out of scope: building an effects picker overlay, building a personality
picker overlay, building a codex-runtime config tab. If those are wanted,
they belong in their own spec.

---

## Registry citations (verify against HEAD `5aad12a30`)

All citations confirmed by reading `hermes_cli/commands.py` lines 100–334.

| Command | commands.py line | Aliases | Notes |
|---------|-----------------:|---------|-------|
| `/voice` | 228 | — | `subcommands=("on","off","tts","status")` |
| `/goal` | 128 | — | `args_hint="[text \| pause \| resume \| clear \| status]"` |
| `/subgoal` | 130 | — | `args_hint="[text \| remove N \| clear]"` |
| `/topic` | 133 | — | no args_hint |
| `/steer` | 126 | — | `args_hint="<prompt>"` |
| `/background` | 120 | `bg`, `btw` | `args_hint="<prompt>"` |
| `/queue` | 124 | `q` | `args_hint="<prompt>"` |
| `/personality` | 152 | — | `args_hint="[name]"` |
| `/effects` | 204 | `easteregg` | `cli_only=True`; 15 effect subcommands + `list` |
| `/codex-runtime` | 146 | — | `args_hint="[auto\|codex_app_server]"` |
| `/statusbar` | 154 | `sb` | `cli_only=True` |
| `/busy` | 230 | — | `cli_only=True`, `subcommands=("queue","steer","interrupt","status")` |
| `/indicator` | 225 | — | `cli_only=True`, `subcommands=("kaomoji","emoji","unicode","ascii")` |
| `/footer` | 159 | — | `subcommands=("on","off","status")` |

Absence confirmed in `hermes_cli/tui/services/commands.py:64–252`
(`handle_tui_command`): none of the 14 keywords appears as a dispatch branch.
`/easteregg` is an alias of `/effects` per commands.py:204 — handled in the
same branch.

---

## Subsystem A — TUI reactive (1 command)

### WIRE-1C-VOICE — /voice toggle hint + forward

**Problem.** `/voice` is registered (commands.py:228) and `HermesApp.voice_mode`
is a real reactive (app.py:341) with a watcher at `app.py:2634`
(`watch_voice_mode`) that calls `self._svc_watchers.on_voice_mode(value)` at
`app.py:2637` (delegating to `watchers.py:391`). But `handle_tui_command`
does not intercept it, so the user gets no acknowledgement until the CLI
pipeline prints whatever it prints. The other reactive-driven commands in
`handle_tui_command` (e.g. `/density`, `/workspace`) consistently flash a hint.

**Fix.** In `handle_tui_command`, insert the branch **between the existing
`/stop` branch (commands.py service file line 237–239) and the
`re.match(r"^/[\w-]+", stripped)` registry-unknown fallback (commands.py
service file line 241)**. The new branch reads `cmd_parts` already
reassigned at line 216:

```python
if cmd_parts and cmd_parts[0] == "/voice":
    sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
    if sub == "on":
        app._flash_hint("Voice mode ON", 1.5)
    elif sub == "off":
        app._flash_hint("Voice mode OFF", 1.5)
    elif sub == "status":
        app._flash_hint(f"Voice: {'on' if app.voice_mode else 'off'}", 2.0)
    elif sub == "tts":
        app._flash_hint("Toggling TTS…", 1.5)
    elif sub == "":
        app._flash_hint(f"Voice → {'off' if app.voice_mode else 'on'}", 1.5)
    return False  # let CLI pipeline flip voice_mode / apply tts
```

Do **not** flip `voice_mode` here. The CLI pipeline is the single writer;
flipping here would race the watcher. Returning `False` forwards to the
existing agent/CLI dispatch.

### Tests (5)

- `test_voice_no_arg_flashes_toggle_hint` — `/voice` flashes "Voice → on" when reactive is False
- `test_voice_on_flashes_on` — `/voice on` flashes "Voice mode ON"
- `test_voice_off_flashes_off` — `/voice off` flashes "Voice mode OFF"
- `test_voice_status_reads_reactive` — `/voice status` flashes current reactive value
- `test_voice_returns_false_to_forward` — handler returns False so CLI runs
- `test_voice_handler_does_not_mutate_reactive` (LOW-VOICE-RACE-1) — after handler runs with any sub, `app.voice_mode` is unchanged from its prior value. Pins single-writer invariant: CLI pipeline is the only writer.

---

## Subsystem B — Agent / CLI-pipeline ack flashes (13 commands)

All 13 commands share the same shape: TUI flashes an acknowledgement, returns
`False`, and the CLI pipeline does the real work. They are grouped by category
only so the test classes stay small; the dispatch code is one branch per
command in the same `handle_tui_command` block, inserted **between the
existing `/stop` branch (commands service file line 237–239) and the
`re.match(r"^/[\w-]+", stripped)` registry-unknown fallback (commands service
file line 241)** — the same insertion site as `/voice`.

### B.1 — Goal / topic / steering (4 commands)

#### WIRE-1C-GOAL — /goal

```python
if cmd_parts and cmd_parts[0] == "/goal":
    sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
    rest = " ".join(cmd_parts[1:]).strip()
    if sub in ("pause", "resume", "clear", "status"):
        app._flash_hint(f"Goal: {sub}", 2.0)
    elif rest:
        app._flash_hint(f"Goal set: {rest[:40]}", 2.5)
    else:
        app._flash_hint("Usage: /goal <text | pause | resume | clear | status>", 2.0, level=_WARN)
    return False
```

#### WIRE-1C-SUBGOAL — /subgoal

```python
if cmd_parts and cmd_parts[0] == "/subgoal":
    sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
    if sub == "clear":
        app._flash_hint("Subgoals cleared", 2.0)
    elif sub == "remove" and len(cmd_parts) >= 3:
        app._flash_hint(f"Removing subgoal {cmd_parts[2]}", 2.0)
    elif len(cmd_parts) > 1:
        app._flash_hint(f"Subgoal added: {' '.join(cmd_parts[1:])[:40]}", 2.5)
    else:
        app._flash_hint("Usage: /subgoal <text | remove N | clear>", 2.0, level=_WARN)
    return False
```

#### WIRE-1C-TOPIC — /topic

```python
if cmd_parts and cmd_parts[0] == "/topic":
    if len(cmd_parts) > 1:
        app._flash_hint(f"Topic: {' '.join(cmd_parts[1:])[:40]}", 2.5)
    else:
        app._flash_hint("Showing topic…", 1.5)
    return False
```

#### WIRE-1C-STEER — /steer

```python
if cmd_parts and cmd_parts[0] == "/steer":
    if len(cmd_parts) > 1:
        app._flash_hint("Steering queued — will inject after next tool call", 2.5)
    else:
        app._flash_hint("Usage: /steer <prompt>", 2.0, level=_WARN)
    return False
```

### B.2 — Background task family (4 commands: `/background`, `/bg`, `/btw`, `/queue`)

`/bg` and `/btw` are aliases of `/background` (commands.py:121). `/queue` is
registered separately (commands.py:124, alias `q`). All four are TUI-side
identical: ack and forward.

#### WIRE-1C-BG — /background, /bg, /btw, /queue

```python
if cmd_parts and cmd_parts[0] in ("/background", "/bg", "/btw"):
    if len(cmd_parts) > 1:
        app._flash_hint("Backgrounding prompt…", 2.0)
    else:
        app._flash_hint("Usage: /background <prompt>", 2.0, level=_WARN)
    return False

if cmd_parts and cmd_parts[0] in ("/queue", "/q"):
    if len(cmd_parts) > 1:
        app._flash_hint("Queued for next turn", 2.0)
    else:
        app._flash_hint("Usage: /queue <prompt>", 2.0, level=_WARN)
    return False
```

No background-task service exists in `hermes_cli/tui/` (grep negative). The
agent owns background prompts.

### B.3 — Runtime / personality / config (5 commands)

#### WIRE-1C-PERSONALITY — /personality

```python
if cmd_parts and cmd_parts[0] == "/personality":
    if len(cmd_parts) > 1:
        app._flash_hint(f"Personality: {cmd_parts[1]}", 2.0)
    else:
        app._flash_hint("Usage: /personality <name>", 2.0, level=_WARN)
    return False
```

#### WIRE-1C-CODEX — /codex-runtime

```python
if cmd_parts and cmd_parts[0] == "/codex-runtime":
    if len(cmd_parts) > 1:
        app._flash_hint(f"Codex runtime: {cmd_parts[1]}", 2.0)
    else:
        app._flash_hint("Codex runtime: status", 1.5)
    return False
```

#### WIRE-1C-STATUSBAR — /statusbar, /sb

```python
if cmd_parts and cmd_parts[0] in ("/statusbar", "/sb"):
    app._flash_hint("Status bar toggled", 1.5)
    return False
```

#### WIRE-1C-BUSY — /busy

```python
if cmd_parts and cmd_parts[0] == "/busy":
    sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
    if sub in ("queue", "steer", "interrupt", "status"):
        app._flash_hint(f"Busy-mode: {sub}", 2.0)
    else:
        app._flash_hint("Usage: /busy [queue|steer|interrupt|status]", 2.0, level=_WARN)
    return False
```

#### WIRE-1C-INDICATOR — /indicator

```python
if cmd_parts and cmd_parts[0] == "/indicator":
    sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
    if sub in ("kaomoji", "emoji", "unicode", "ascii"):
        app._flash_hint(f"Indicator: {sub}", 2.0)
    else:
        app._flash_hint("Usage: /indicator [kaomoji|emoji|unicode|ascii]", 2.0, level=_WARN)
    return False
```

#### WIRE-1C-FOOTER — /footer

```python
if cmd_parts and cmd_parts[0] == "/footer":
    sub = cmd_parts[1].lower() if len(cmd_parts) > 1 else ""
    if sub in ("on", "off", "status"):
        app._flash_hint(f"Footer: {sub}", 2.0)
    else:
        app._flash_hint("Usage: /footer [on|off|status]", 2.0, level=_WARN)
    return False
```

### B.4 — Effects (1 command + 1 alias) — OWNERSHIP DEFERRED to WIRE-15

#### WIRE-1C-EFFECTS — /effects, /easteregg

**2026-05-20 amendment — ownership deferral to WIRE-15.** This spec was authored against a base where `EffectsOverlay` did not exist. WIRE-15 (`spec_tui_wire_settings_plugins_effects.md`) landed an `EffectsOverlay` and full `/effects` + `/easteregg` dispatch *before* WIRE-1C merged. WIRE-1C accepted the existing WIRE-15 wiring rather than overwriting it. The behavioural diff is:

| Aspect | WIRE-1C spec (this doc, historical) | WIRE-15 (shipped, current) |
|---|---|---|
| no-arg | flash "Usage: …" + return **False** | open `EffectsOverlay` + return **True** |
| `list` | flash "Listing effects…" + return False | flash "Listing effects…" + return **True** |
| named | flash "Effect: <name>" + return False | flash "Effect: <name>" + return **True** |

The list/named flash *text* matches; the return value and no-arg semantics differ. Returning `True` is correct given WIRE-15's overlay exists — there's no CLI forward target worth preserving. List/named branches return True for consistency with the overlay branch (no half-handled dispatch).

The 3 effects tests below are **superseded** by `test_effects_*` in WIRE-15's test file. Acceptance criterion count for this spec is therefore 28 (31 − 3 effects tests).

```python
# Historical fix (NOT implemented):
if cmd_parts and cmd_parts[0] in ("/effects", "/easteregg"):
    if len(cmd_parts) > 1 and cmd_parts[1].lower() == "list":
        app._flash_hint("Listing effects…", 1.5)
    elif len(cmd_parts) > 1:
        app._flash_hint(f"Effect: {cmd_parts[1]}", 2.0)
    else:
        app._flash_hint("Usage: /effects <name> [text] | list", 2.0, level=_WARN)
    return False
```

### Tests (23)

Goal / topic / steering (8):
- `test_goal_text_flashes_set` / `test_goal_pause_flashes_pause` / `test_goal_no_arg_flashes_usage`
- `test_subgoal_text_flashes_added` / `test_subgoal_remove_flashes_index` / `test_subgoal_clear_flashes_cleared`
- `test_topic_text_flashes_topic` / `test_steer_with_arg_flashes_queued`

Background (4):
- `test_background_with_arg_flashes_backgrounding`
- `test_bg_alias_dispatches_via_alias_branch` (MED-NORM-1) — `/bg foo` dispatches via the `"/bg"` literal in the alias tuple, NOT via any normalization step that resolves `bg → background`. Asserts the dispatch branch is entered with `cmd_parts[0] == "/bg"` unchanged. Fails if normalization ever starts resolving aliases (would mask the canonical-vs-alias separation).
- `test_btw_alias_dispatches_same`
- `test_queue_with_arg_flashes_queued`

Runtime config (8):
- `test_personality_name_flashes_name` / `test_personality_no_arg_warns`
- `test_codex_runtime_arg_flashes_value` / `test_codex_runtime_no_arg_flashes_status` (LOW-EMPTY-ARG-1: verified against `hermes_cli/codex_runtime_switch.py:40–59` — `parse_args("")` returns `(None, [])` and `apply(..., new_value=None)` reports current state; no-arg path is "status")
- `test_statusbar_flashes_toggled` / `test_sb_alias_dispatches_same`
- `test_busy_valid_sub_flashes_mode` / `test_busy_invalid_warns`
- `test_indicator_valid_sub_flashes_style`
- `test_footer_on_flashes_on`

Effects (3):
- `test_effects_named_flashes_effect` / `test_effects_list_flashes_listing`
- `test_easteregg_alias_dispatches_same`

All 23 tests assert `_flash_hint` was called with the expected first arg and
that the handler returned `False` (forward to CLI).

---

## Implementation order

1. **WIRE-1C-VOICE first** — only command with a real reactive; smoke-tests
   the dispatch insertion point at commands.py:242.
2. **B.1 goal / topic / steering** — pure flash branches, no aliases.
3. **B.2 background family** — exercises alias coalescing (`/background`/`/bg`/`/btw`, `/queue`/`/q`).
4. **B.3 runtime config** — covers two more alias pairs (`/statusbar`/`/sb`).
5. **B.4 effects** — last because alias `/easteregg` is the only multi-keyword
   one outside Session-tier commands; isolating it last keeps fallout small if
   the dispatch order is wrong.

All branches inserted in `handle_tui_command` between the existing `/stop`
branch (commands service file line 237–239) and the `re.match(r"^/[\w-]+",
stripped)` registry-unknown fallback (line 241). Keep them in the same order
as the implementation order above to make code review trivial against this
spec.

---

## Test file layout

```python
# tests/tui/test_wire_1c_agentic_slashes.py

class TestWireVoice: ...        #  6 tests (5 + LOW-VOICE-RACE-1)
class TestWireGoalSubgoal: ...  #  6 tests
class TestWireTopicSteer: ...   #  2 tests
class TestWireBackground: ...   #  4 tests (includes MED-NORM-1)
class TestWirePersonality: ...  #  2 tests
class TestWireCodexRuntime: ... #  2 tests (arg + no-arg status path)
class TestWireStatusbar: ...    #  2 tests
class TestWireBusyIndicator: ...#  3 tests
class TestWireFooter: ...       #  1 test
class TestWireEffects: ...      #  3 tests
# Total: 31 tests
```

All tests use a `SimpleNamespace` HermesApp stub with `_flash_hint =
MagicMock()`, `voice_mode = False`, and `ctx.dismiss_all_info_overlays =
MagicMock()`. Direct invocation of `CommandsService.handle_tui_command` —
no full app run. Pattern matches `tests/tui/test_tui_commands.py` (already
present, used for the existing branches).

---

## Review responses (pass 1)

All issues re-verified against HEAD `5aad12a30` by re-reading source files.

### HIGH-LINES-1 — registry line numbers re-verified

Read `hermes_cli/commands.py` lines 100–235 directly. Confirmed actual lines:

| Command | Pass-1 cited | Actual | Updated |
|---------|-------------:|-------:|:-------:|
| `/voice` | 227 | **228** | yes |
| `/personality` | 151 | **152** | yes |
| `/effects` | 203 | **204** | yes |
| `/statusbar` | 153 | **154** | yes |
| `/indicator` | 224 | **225** | yes |
| `/busy` | 229 | **230** | yes |
| `/footer` | 158 | **159** | yes |
| `/goal` | 128 | 128 | unchanged |
| `/subgoal` | 130 | 130 | unchanged |
| `/topic` | 133 | 133 | unchanged |
| `/steer` | 126 | 126 | unchanged |
| `/background` | 120 | 120 | unchanged |
| `/queue` | 124 | 124 | unchanged |
| `/codex-runtime` | 146 | 146 | unchanged |

Off-by-one was systematic: pass-1 author miscounted the comment block at
commands.py:144–147 (multi-line CommandDef) by one row. Spot-check of the 7
previously-believed-correct citations confirms they were correct.

### HIGH-LINES-2 — watcher citation corrected

`app.py:2644–2647` was wrong. Actual: `watch_voice_mode` is defined at
`app.py:2634` and the delegation `self._svc_watchers.on_voice_mode(value)`
is at `app.py:2637`. Spec body updated under WIRE-1C-VOICE Problem.

### HIGH-LINES-3 — insertion point made concrete

Pass-1 said "between current line 241 and the registry-unknown fallback at
line 241". Reading `hermes_cli/tui/services/commands.py:200–260` shows:

- `cmd_parts = stripped.split()` reassigned at **line 216**.
- `/schedule` branch at 216, `/new` at 226, `/title` at 230, `/stop` at 237–239 (branch-line convention).
- `re.match(r"^/[\w-]+", stripped)` registry-unknown fallback at **line 241**.
- "Unknown command" `_flash_hint` at **line 250** (inside the regex block).

Concrete insertion site: **between the `/stop` branch (lines 237–239) and
the `re.match` regex at line 241**. Spec body updated in three places
(WIRE-1C-VOICE Fix, Subsystem B intro, Implementation order trailer).

### MED-COUNT-1 — test count reconciled

Pass-1 header said 28, layout block said 29. Re-counted the layout:
6+6+2+4+2+2+2+3+1+3 = 31 after adding MED-NORM-1 and LOW-VOICE-RACE-1.
Header and layout both now read **31**.

### MED-NORM-1 — normalization invariant test added

Added `test_bg_alias_dispatches_via_alias_branch` to the Background test
group. Pins the contract that `_normalize_slash_key` (if it exists as a
helper) is lowercase-only — never resolves `bg → background` — so canonical
and alias dispatch remain visibly distinct branches in `handle_tui_command`.

### MED-STEER-1 — /steer interception confirmed exclusive

`grep -rn "/steer" hermes_cli/` returns only two non-test hits, both in
`hermes_cli/tips.py` (lines 112 and 339) — tip strings, not interception
sites. **No other TUI surface intercepts `/steer`.** This spec's branch in
`handle_tui_command` will be the sole TUI handler for `/steer`.

### LOW-VOICE-RACE-1 — handler-no-mutation test added

Added `test_voice_handler_does_not_mutate_reactive` to the Voice test
group. Pins single-writer invariant: TUI handler is read-only on
`app.voice_mode`; only the CLI pipeline writes.

### LOW-EMPTY-ARG-1 — codex-runtime no-arg path verified

Read `hermes_cli/codex_runtime_switch.py:40–120`. Confirmed:

- `parse_args("")` → `(None, [])` (line 48–49).
- `apply(config, new_value=None, ...)` returns a `CodexRuntimeStatus` reflecting
  the **current** runtime — no mutation (line 117 + dataclass docstring lines
  28–29 explicitly say "show current state only").

The TUI flash `"Codex runtime: status"` for the no-arg path is correct.
Added the `test_codex_runtime_no_arg_flashes_status` test name to the test
list for explicit coverage.

### LOW-SPLIT-1 — no action (confirmed correct).
