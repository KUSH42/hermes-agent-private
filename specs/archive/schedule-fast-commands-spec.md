# Spec: Handle `/schedule` and `/fast` Slash Commands Properly

**Branch:** `feat/textual-migration`
**Status:** Draft

---

## 1. Investigation Findings

### 1.1 `KNOWN_SLASH_COMMANDS` role

`KNOWN_SLASH_COMMANDS` in `hermes_cli/tui/_app_constants.py` is a gating set used in
`on_hermes_input_submitted` (`_app_key_handler.py:488`):

```python
if cmd not in _KNOWN_SLASH_COMMANDS:
    self._flash_hint(f"Unknown command: {cmd}  (F1 for help)", 3.0)
    return          # ← message is dropped, never forwarded to agent
```

If a command IS in `KNOWN_SLASH_COMMANDS` and `_handle_tui_command` returns `False`
(did not handle it), the message is placed on `cli._pending_input` and forwarded to the
agent as-is.

### 1.2 `_handle_tui_command` dispatch (fall-through path)

At the bottom of `_handle_tui_command` (lines 170–180):

```python
if re.match(r"^/[\w-]+", stripped):
    cmd_name = stripped.lstrip("/").split()[0]
    try:
        from hermes_cli.commands import resolve_command as _resolve_command
        in_registry = _resolve_command(cmd_name) is not None
    except Exception:
        in_registry = False
    if not in_registry:
        self._flash_hint("⚠  Unknown command — try /help for all commands", 2.0)

return False   # ← falls through to agent
```

Neither `/fast` nor `/schedule` is in `COMMAND_REGISTRY` (confirmed by searching
`hermes_cli/commands.py` — only "cron" represents scheduling). Both therefore trigger
the "⚠ Unknown command" flash hint AND then fall through (`return False`), which puts
them on `_pending_input` and forwards them to the agent.

### 1.3 `/fast` — no real semantics anywhere

- Zero matches for `fast_mode`, `/fast`, or any CLI flag in `hermes_cli/main.py`,
  `hermes_cli/cli.py`, or agent code.
- The word "fast" appears only in comments (e.g. model suffix `:fast` on OpenRouter,
  animation internals, comment strings).
- No config key, agent attribute, or CLI argument named `fast_mode` exists.
- There is no status-bar widget that reflects a "fast mode" toggle.
- **Conclusion:** `/fast` has no semantics in this codebase. It was added to
  `KNOWN_SLASH_COMMANDS` prophylactically (likely for a planned feature) but never
  implemented. Forwarding it to the agent would cause the agent to receive a literal
  `/fast` string and attempt to interpret it as prose — a confusing no-op at best,
  an error loop at worst.

### 1.4 `/schedule` — cron system exists; no TUI surface

- A full cron scheduling system exists: `hermes_cli/cron.py`, `tools/cronjob_tools.py`,
  `cron/scheduler.py` (internal), gateway-side dispatch.
- The CLI exposes it as `hermes cron [list|create|edit|…]` and as `/cron` in gateway
  chat contexts.
- `CommandDef("cron", …, cli_only=True)` is in `COMMAND_REGISTRY` — but the slash
  command is `/cron`, not `/schedule`.
- No `ScheduleOverlay` or related overlay class exists anywhere in
  `hermes_cli/tui/overlays.py` or `hermes_cli/tui/`.
- `/schedule` is not handled at the agent level; the agent receives it as raw text.
- **Conclusion:** `/schedule` was intended as a TUI surface into the cron system but
  was never implemented. Forwarding it to the agent causes identical confusing
  fall-through as `/fast`.

### 1.5 Current broken behavior (both commands)

1. User types `/schedule` or `/fast`.
2. `_handle_tui_command` is called, returns `False` after flashing
   "⚠ Unknown command — try /help for all commands".
3. Despite the warning, the message is forwarded to the agent.
4. The agent sees a literal `/schedule` or `/fast` string and responds
   with confused prose (it does not know what to do with it).

This is doubly broken: the UI says "unknown" yet the message still sends.

---

## 2. Decision: `/fast`

**Option (c) — remove from `KNOWN_SLASH_COMMANDS`.**

Evidence: zero semantic implementation anywhere. The command cannot be wired to
anything real without designing a new feature (fast/cheap model toggle). A model
toggle already exists via `/model`. Adding a flash-and-forward would reach the agent
with a meaningless string.

**Action:** Remove `/fast` from `KNOWN_SLASH_COMMANDS`. It will then hit the "Unknown
command" gate in `on_hermes_input_submitted` and be dropped before reaching the agent.
The user sees the standard "Unknown command — F1 for help" hint without a spurious
agent response.

Future work: if a "use cheap model for this turn" feature is desired, it should be
specced and implemented properly (likely a `/model fast` alias or a `--fast` flag in
the model picker).

---

## 3. Decision: `/schedule`

**Option (b) — forward to agent with a flash hint confirming intent, then `return False`.**

Rationale:

- A real cron system exists. The agent (Claude) understands scheduling prompts and
  has access to `cronjob_tools` at runtime.
- Users typing `/schedule` likely want to create or inspect a scheduled task, which
  the agent can do conversationally via tool calls.
- Building a full `ScheduleOverlay` (list/create/edit) is a separate feature with
  significant scope; this spec handles the command registration gap, not a UI feature.
- Forwarding is safe here because `/schedule` with no arguments or with natural-
  language arguments (e.g. `/schedule check logs every day`) is meaningful prose the
  agent can act on.
- Risk of agent confusion: low — the agent is Claude and handles scheduling requests
  via `cronjob_tools`. Only risk is an empty bare `/schedule` with no arguments.
  That is handled by flashing a usage hint and not forwarding when the command is bare.

**Behaviour spec:**

```
/schedule                   → flash "ℹ  Tell the agent what to schedule, e.g. /schedule check logs every hour"
                              do NOT forward to agent (bare command is meaningless)
/schedule <any text>        → flash "📅  Scheduling request sent to agent…"
                              return False (forward to agent)
```

---

## 4. Implementation

### 4.1 `hermes_cli/tui/_app_constants.py`

Remove `/fast` from `KNOWN_SLASH_COMMANDS`:

```python
KNOWN_SLASH_COMMANDS: frozenset[str] = frozenset([
    "/loop", "/schedule", "/anim", "/yolo", "/verbose",
    "/model", "/reasoning", "/skin",
    "/help", "/queue", "/btw", "/clear", "/density",
])
```

### 4.2 `hermes_cli/tui/_app_commands.py` — add `/schedule` handler

In `_handle_tui_command`, add a branch **before** the "Unknown command" fall-through
block (after the `/clear` block, alongside `/new`, `/title`, `/stop`):

```python
if cmd_parts and cmd_parts[0] == "/schedule":
    if len(cmd_parts) < 2:
        self._flash_hint(
            "ℹ  Tell the agent what to schedule, e.g. /schedule check logs every hour",
            3.0,
        )
        return True          # consumed; do NOT forward empty command
    self._flash_hint("📅  Scheduling request sent to agent…", 2.0)
    return False             # forward full "/schedule <text>" to agent
```

### 4.3 `hermes_cli/commands.py` — register `/schedule` in COMMAND_REGISTRY

Add a `CommandDef` so `resolve_command("schedule")` returns non-`None`, suppressing
the "Unknown command" flash that currently fires before forwarding:

```python
CommandDef("schedule", "Schedule a recurring task (handled by agent + cron tools)",
           "Tools & Skills",
           args_hint="<description>"),
```

Place this after the `"cron"` entry in the "Tools & Skills" group.

**Why registration is required:** Without it, the existing fall-through block at the
bottom of `_handle_tui_command` fires `_flash_hint("⚠  Unknown command…")` for
`/schedule <text>` before `return False` — producing a misleading warning when we
actually intend to forward the command.

**`cli_only` flag:** Do NOT set `cli_only=True`. Unlike `/cron` (which shells out to a
CLI subcommand), `/schedule` forwards to the agent via `_pending_input`, which works in
both CLI and gateway contexts. A gateway user typing `/schedule do X` gets the same
agent-handled result. Setting `cli_only` would incorrectly exclude it from gateway
autocomplete and help.

### 4.4 No status-bar change needed

`/fast` removal does not touch the status bar (there is no "fast mode" indicator).
`/schedule` forwarding does not add persistent UI state.

---

## 5. Test Cases

File: `tests/tui/test_schedule_fast_commands.py`

### 5.1 `/fast` removed from KNOWN_SLASH_COMMANDS

```
T01 — "/fast" not in KNOWN_SLASH_COMMANDS
      Assert: "/fast" not in _app_constants.KNOWN_SLASH_COMMANDS
```

### 5.2 `/fast` blocked by the KNOWN_SLASH_COMMANDS gate

```
T02 — on_hermes_input_submitted drops /fast
      Arrange: spy on cli._pending_input.put; call on_hermes_input_submitted(value="/fast")
      Assert: _flash_hint called with "Unknown command" fragment
      Assert: cli._pending_input.put NOT called (message dropped)
```

### 5.3 `/schedule` bare command — flash + block

```
T03 — bare "/schedule" flashes usage hint, not forwarded
      Arrange: call _handle_tui_command("/schedule")
      Assert: returns True (consumed)
      Assert: _flash_hint called with "Tell the agent what to schedule" substring
```

### 5.4 `/schedule <text>` — flash + forward

```
T04 — "/schedule check logs every hour" flashes confirmation and forwards
      Arrange: call _handle_tui_command("/schedule check logs every hour")
      Assert: returns False (not consumed; will be forwarded)
      Assert: _flash_hint called with "📅" substring
```

### 5.5 `/schedule` in KNOWN_SLASH_COMMANDS (positive gate check)

```
T05 — "/schedule" still in KNOWN_SLASH_COMMANDS (not removed)
      Assert: "/schedule" in _app_constants.KNOWN_SLASH_COMMANDS
```

### 5.6 `resolve_command("schedule")` returns a CommandDef

```
T06 — schedule is resolvable from COMMAND_REGISTRY
      from hermes_cli.commands import resolve_command
      Assert: resolve_command("schedule") is not None
```

### 5.7 No "Unknown command" flash for `/schedule <text>`

```
T07 — _handle_tui_command("/schedule do X") does NOT call _flash_hint with "Unknown command"
      Arrange: monkeypatch _flash_hint to capture all calls
      Assert: no call contains "Unknown command" substring
      Assert: exactly one call contains "📅" substring
      Assert: return value is False
```

### 5.8 Bare `/schedule` is entirely blocked — not forwarded to agent

```
T08 — on_hermes_input_submitted does not put bare /schedule on _pending_input
      Arrange: wire up full submission path mock; submit "/schedule"
      Assert: cli._pending_input.put NOT called
```

### 5.9 Multi-word schedule text preserved

```
T09 — "/schedule   run nightly  backup  " (extra whitespace) still forwards
      Call _handle_tui_command with the above string
      Assert: return value is False (forwards)
      Assert: _flash_hint called once with "📅" substring
```

### 5.10 `/fast` is not in COMMAND_REGISTRY

```
T10 — resolve_command("fast") returns None
      from hermes_cli.commands import resolve_command
      Assert: resolve_command("fast") is None
```

### 5.11 `/schedule` CommandDef is not cli_only

```
T11 — schedule CommandDef has cli_only=False (default)
      from hermes_cli.commands import resolve_command
      cmd = resolve_command("schedule")
      Assert: cmd is not None
      Assert: cmd.cli_only is False
```

### 5.12 `/schedule` CommandDef has correct args_hint

```
T12 — schedule CommandDef has non-empty args_hint
      cmd = resolve_command("schedule")
      Assert: cmd.args_hint != ""
```

---

## 6. Out of Scope

- Full `ScheduleOverlay` (list/create/edit cron jobs from TUI) — deferred; file as a
  follow-up spec when the cron system needs a TUI surface.
- A `/fast` alias for cheap-model selection — deferred; would require config and
  status-bar work.
- Changes to the gateway `/schedule` handling (no gateway dispatch exists; out of
  scope).
