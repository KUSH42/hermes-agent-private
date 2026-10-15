# TUI /queue and /btw Fix Spec

**Branch:** `feat/textual-migration`
**Date:** 2026-04-21
**Updated:** 2026-04-21 (post app.py refactor — method locations revised)

### Affected files after refactor

| Method / symbol | File |
|---|---|
| `_handle_tui_command` | `hermes_cli/tui/_app_commands.py` (`_CommandsMixin`) |
| `on_hermes_input_submitted` | `hermes_cli/tui/_app_key_handler.py` (`_KeyHandlerMixin`) |
| `_KNOWN_SLASH_COMMANDS` | `app.py` (line ~27) **and** `_app_key_handler.py` (line ~14) — both must be updated |
| `_dispatch_btw_command` (new) | `hermes_cli/tui/_app_commands.py` (near `_handle_clear_tui`) |

> **Note**: All spec line numbers referencing `app.py` in the original draft (e.g. "~line 4531", "~line 4543") are obsolete — `app.py` is now 1701L. Use the file names and method names above to locate insertion points.

---

## Problem Summary

Five issues with `/queue` and `/btw` in the Textual TUI:

| # | Severity | Description |
|---|----------|-------------|
| B1 | P0 bug | `/q` while agent idle routes to CLI's quit handler (q = quit alias in COMMAND_REGISTRY) |
| B2 | P0 bug | `/q` while agent running hits the `_cmd in ("queue","btw")` guard as `"q"`, misses, and interrupts the agent instead of queuing |
| F1 | P1 UX | No immediate TUI flash when `/queue`/`/q` submitted while agent running |
| F2 | P1 UX | No immediate TUI flash when `/btw` submitted while agent running |
| P1 | P1 design | `/btw` goes to `_pending_input` when agent running → runs after current turn ends, not in parallel |

Queue-depth counter (P2) is out of scope — requires cross-thread coordination with `process_loop`.

---

## Key facts

### The `/q` alias conflict

In `COMMAND_REGISTRY` (commands.py):
- Line 77: `CommandDef("queue", ..., aliases=("q",), ...)`
- Line 165: `CommandDef("quit", ..., aliases=("exit", "q"), ...)`

`_build_command_lookup()` iterates in registry order. The `quit` entry overwrites the `queue` entry for the key `"q"`. Therefore `resolve_command("q").name == "quit"`. Any `/q` text that escapes `_handle_tui_command` and reaches the CLI via `_pending_input` will execute the quit handler. The spec fixes this at the TUI layer; the registry conflict is a pre-existing issue outside this spec's scope.

### `_ensure_runtime_credentials()` may block

`_handle_btw_command` calls `_ensure_runtime_credentials()` synchronously before spawning its daemon thread. `_ensure_runtime_credentials` calls `resolve_runtime_provider()`, which can make network calls (e.g. `requests.get(url + "/models", timeout=5)` for local-endpoint discovery, or token-refresh for Nous). Calling `_handle_btw_command` directly from the Textual event loop would block the UI. It must be dispatched via `@work(thread=True)`.

### Call-chain structure

```
on_hermes_input_submitted(event)           ← _app_key_handler.py
  └─ _handle_tui_command(text)             ← _app_commands.py; returns True to halt
  └─ _KNOWN_SLASH_COMMANDS guard           ← flashes "Unknown command" for unrecognised /cmd
  └─ agent_running branch
       ├─ _cmd in ("queue","btw") → _pending_input.put(payload)
       └─ everything else → interrupt + _pending_input.put(payload)
  └─ normal submit → _pending_input.put(payload)
```

`_pending_input` is a `queue.Queue` on the CLI object. `process_loop` drains it only **after** `chat()` returns. Anything placed there while `agent_running=True` runs after the current turn ends.

---

## Phase 1 — Fix `/q` (B1, B2)

### 1a — Intercept `/q` in `_handle_tui_command`

**File:** `hermes_cli/tui/_app_commands.py`, inside `_CommandsMixin._handle_tui_command`

`_handle_tui_command` is called before the `_KNOWN_SLASH_COMMANDS` guard and the `agent_running` branch. Intercepting `/q` here prevents it from ever reaching the CLI.

Add the following block before the final `return False` in `_handle_tui_command`:

```python
# /q is a TUI-only alias for /queue.
# Without this intercept, /q reaches the CLI where resolve_command("q") → quit.
if re.match(r"^/q(?:\s|$)", stripped, re.IGNORECASE):
    parts = stripped.split(None, 1)
    prompt = parts[1].strip() if len(parts) > 1 else ""
    if not prompt:
        self._flash_hint("⚠  /queue needs a prompt: /queue <text>", 2.5)  # type: ignore[attr-defined]
        return True
    preview = prompt[:50] + ("…" if len(prompt) > 50 else "")
    if self.agent_running:  # type: ignore[attr-defined]
        self._flash_hint(f"⏸  Queued for next turn: {preview}", 2.5)  # type: ignore[attr-defined]
        if hasattr(self.cli, "_pending_input"):  # type: ignore[attr-defined]
            self.cli._pending_input.put("/queue " + prompt)  # type: ignore[attr-defined]
        return True
    # Agent idle: enqueue as /queue <prompt> — /q in CLI = quit, must not fall through.
    if hasattr(self.cli, "_pending_input"):  # type: ignore[attr-defined]
        self.cli._pending_input.put("/queue " + prompt)  # type: ignore[attr-defined]
    return True
```

**Why return True for agent idle:** even when idle, `/q` must not fall through to `_pending_input` as-is (CLI treats `q` as quit). We enqueue it as `/queue <prompt>` directly and return True.

### 1b — Add `/q` to `_KNOWN_SLASH_COMMANDS`

**Two files must be updated** (both define this frozenset independently):

**`hermes_cli/tui/app.py`** (~line 27):
```python
_KNOWN_SLASH_COMMANDS: frozenset[str] = frozenset([
    "/loop", "/schedule", "/anim", "/yolo", "/verbose",
    "/model", "/reasoning", "/skin", "/fast", "/easteregg",
    "/help", "/queue", "/q", "/btw", "/clear",
])
```

**`hermes_cli/tui/_app_key_handler.py`** (~line 14) — same change, same frozenset:
```python
_KNOWN_SLASH_COMMANDS: frozenset[str] = frozenset([
    "/loop", "/schedule", "/anim", "/yolo", "/verbose",
    "/model", "/reasoning", "/skin", "/fast", "/easteregg",
    "/help", "/queue", "/q", "/btw", "/clear",
])
```

Since Phase 1a returns True for all `/q` inputs, the guard in `on_hermes_input_submitted` never fires for `/q`. The update is a safety net in case the intercept raises an exception and falls through.

No change to the `_cmd in ("queue", "btw")` guard in `on_hermes_input_submitted` — `/q` is caught before that point.

---

## Phase 2 — Flash feedback for `/queue` (F1)

**File:** `hermes_cli/tui/_app_key_handler.py`, inside `_KeyHandlerMixin.on_hermes_input_submitted`

The existing `agent_running` branch handles `/queue` (the canonical form, after Phase 1a has taken `/q`). Enhance it:

```python
# Inside on_hermes_input_submitted, inside `if self.agent_running and text:` block
if _cmd in ("queue", "btw"):
    if _cmd == "queue":
        parts = text.split(None, 1)
        prompt = parts[1].strip() if len(parts) > 1 else ""
        if not prompt:
            self._flash_hint("⚠  /queue needs a prompt: /queue <text>", 2.5)  # type: ignore[attr-defined]
            return
        preview = prompt[:50] + ("…" if len(prompt) > 50 else "")
        self._flash_hint(f"⏸  Queued for next turn: {preview}", 2.5)  # type: ignore[attr-defined]
        if hasattr(self.cli, "_pending_input"):  # type: ignore[attr-defined]
            self.cli._pending_input.put(payload)  # type: ignore[attr-defined]
        return
    # btw: after Phase 3b, _handle_tui_command returns True for /btw when agent_running=True,
    # so this branch is unreachable. Kept as a safe fallback.
    if hasattr(self.cli, "_pending_input"):  # type: ignore[attr-defined]
        self.cli._pending_input.put(payload)  # type: ignore[attr-defined]
    return
```

**Bare `/queue` while agent running:** flash `"⚠  /queue needs a prompt: /queue <text>"` for 2.5 s; do NOT enqueue.

**`/queue foo` while agent running:** flash `"⏸  Queued for next turn: foo"` for 2.5 s; enqueue the full text.

**`/queue` or `/queue foo` while agent idle:** `_handle_tui_command` returns False for `/queue` (no matching handler), `on_hermes_input_submitted` falls through to normal submit, CLI handles it as a command. No TUI flash — agent is idle, prompt runs immediately.

### F2 — `/btw` feedback

No code change needed. `_handle_btw_command` already calls `_cprint(f'  💬 /btw: "{preview}"')` before spawning the thread, which routes to the TUI output panel via `_cprint`'s `call_soon_threadsafe` path. A duplicate flash would be redundant.

---

## Phase 3 — `/btw` parallel execution (P1)

### 3a — Add `_dispatch_btw_command` worker

**File:** `hermes_cli/tui/_app_commands.py`, inside `_CommandsMixin`, near `_handle_clear_tui`.

This offloads `_ensure_runtime_credentials()` (which may block on network) off the event loop:

```python
@work(thread=True)
def _dispatch_btw_command(self, text: str) -> None:
    """Dispatch /btw to the CLI handler from a worker thread.

    _handle_btw_command calls _ensure_runtime_credentials() which may make
    network calls — must not run on the Textual event loop.
    """
    if hasattr(self.cli, "_handle_btw_command"):  # type: ignore[attr-defined]
        self.cli._handle_btw_command(text)  # type: ignore[attr-defined]
```

### 3b — Intercept `/btw`-while-running in `_handle_tui_command`

**File:** `hermes_cli/tui/_app_commands.py`, inside `_CommandsMixin._handle_tui_command`, before the `/q` block from Phase 1a.

```python
# /btw while agent running: dispatch immediately in parallel (not via _pending_input,
# which would defer execution until after the current turn ends).
if self.agent_running and re.match(r"^/btw(?:\s|$)", stripped, re.IGNORECASE):  # type: ignore[attr-defined]
    self._dispatch_btw_command(stripped)  # type: ignore[attr-defined]
    return True
```

**When agent idle:** the guard `self.agent_running` is False, so this block is skipped. `/btw` falls through `_handle_tui_command`, passes the `_KNOWN_SLASH_COMMANDS` check, reaches normal submit, and `_pending_input.put("/btw question")` is called — behaviour unchanged from today.

**When agent running:** `_dispatch_btw_command` spawns a `@work(thread=True)` Textual worker. Inside the worker, `_handle_btw_command` runs synchronously (including the potentially-blocking `_ensure_runtime_credentials`). The daemon thread for the btw agent is spawned from within the worker. Result: btw executes concurrently with the current agent turn.

---

## Resulting control flow after all phases

```
on_hermes_input_submitted(event)           ← _app_key_handler.py
  └─ _handle_tui_command(text)             ← _app_commands.py
       ├─ …existing TUI handlers…
       ├─ agent_running + /btw → _dispatch_btw_command(text); return True   [Phase 3b]
       ├─ /q <prompt> → flash (if running) + _pending_input.put; return True [Phase 1a]
       └─ /q (bare) → flash warning; return True                             [Phase 1a]
  └─ _KNOWN_SLASH_COMMANDS guard  (now includes "/q")                        [Phase 1b]
  └─ agent_running branch
       ├─ _cmd == "queue"
       │    ├─ bare → flash warning; return                                  [Phase 2]
       │    └─ with prompt → flash ack + _pending_input.put; return          [Phase 2]
       ├─ _cmd == "btw" → unreachable (caught in _handle_tui_command)
       └─ everything else → interrupt + _pending_input.put
  └─ normal submit (agent idle)
```

---

## Tests — `tests/tui/test_queue_btw.py`

### Phase 1 (5 tests)

```
test_q_in_known_slash_commands
  Assert "/q" in _KNOWN_SLASH_COMMANDS.
  Import from hermes_cli.tui._app_key_handler (the live copy used by on_hermes_input_submitted).

test_q_with_prompt_while_agent_running_queues_not_interrupts
  Set app.agent_running=True. Mock cli._pending_input.
  Set cli.agent = MagicMock() (so hasattr check passes and .interrupt is auto-created).
  Call app._handle_tui_command("/q write tests").
  Assert cli.agent.interrupt NOT called.
  Assert cli._pending_input.put called with "/queue write tests".

test_q_with_prompt_while_agent_idle_queues_as_queue
  Set app.agent_running=False. Mock cli._pending_input.
  Call app._handle_tui_command("/q write tests").
  Assert cli._pending_input.put called with "/queue write tests".

test_q_bare_flashes_warning_and_does_not_enqueue
  Set app.agent_running=True. Mock _flash_hint. Mock cli._pending_input.
  Call app._handle_tui_command("/q").
  Assert _flash_hint called with text containing "needs a prompt".
  Assert cli._pending_input.put NOT called.

test_q_handler_returns_true_preventing_cli_quit
  Set app.agent_running=False. Mock cli._pending_input.
  result = app._handle_tui_command("/q something").
  Assert result is True.
```

### Phase 2 (4 tests)

```
test_queue_flash_queued_message_when_agent_running
  Set agent_running=True. Mock _flash_hint and cli._pending_input.
  Submit "/queue write tests" via on_hermes_input_submitted.
  Assert _flash_hint called with text starting "⏸  Queued for next turn:".
  Assert cli._pending_input.put called.

test_queue_flash_truncates_long_prompt
  Set agent_running=True. Mock _flash_hint.
  Submit "/queue " + "x" * 80 via on_hermes_input_submitted.
  Assert flash text ends with "…". Assert the preview portion (between "next turn: " and "…")
  is exactly 50 chars (prompt[:50]).

test_queue_bare_flashes_warning_when_agent_running
  Set agent_running=True. Mock _flash_hint. Mock cli._pending_input.
  Submit "/queue" via on_hermes_input_submitted.
  Assert _flash_hint called with text containing "needs a prompt".
  Assert cli._pending_input.put NOT called.

test_queue_idle_no_tui_flash
  Set agent_running=False. Mock _flash_hint.
  Submit "/queue write tests" via on_hermes_input_submitted.
  Assert _flash_hint NOT called (agent idle → runs immediately, no queued flash).
```

### Phase 3 (4 tests)

```
test_btw_dispatches_directly_when_agent_running
  Set app.agent_running=True. Mock _dispatch_btw_command.
  Call app._handle_tui_command("/btw what is X").
  Assert _dispatch_btw_command called with "/btw what is X".

test_btw_does_not_enqueue_to_pending_input_when_agent_running
  Set app.agent_running=True. Mock _dispatch_btw_command. Mock cli._pending_input.
  Call app._handle_tui_command("/btw what is X").
  Assert cli._pending_input.put NOT called.

test_btw_idle_falls_through_handle_tui_command
  Set app.agent_running=False. Mock _dispatch_btw_command.
  result = app._handle_tui_command("/btw what is X").
  Assert result is False (btw not consumed; falls through to normal submit).
  Assert _dispatch_btw_command NOT called.

test_btw_tui_command_handler_returns_true_when_running
  Set app.agent_running=True. Mock _dispatch_btw_command.
  result = app._handle_tui_command("/btw test").
  Assert result is True.
```

---

## Non-goals / out of scope

- Fixing the `q` → `quit` alias conflict in `COMMAND_REGISTRY` — requires broader CLI impact analysis.
- Queue-depth badge or counter — separate spec needed.
- `/btw` native TUI widget (vs. ANSI Panel via `_cprint`) — deferred.
- CLI non-TUI path changes — not touched.
- Gateway `/btw` or `/queue` behaviour — not touched.

---

## Acceptance criteria

- [ ] `/q foo` while agent running: no interrupt; flash ack; `/queue foo` enqueued.
- [ ] `/q foo` while agent idle: `/queue foo` enqueued; not routed to CLI quit handler.
- [ ] `/q` (bare): flash warning; nothing enqueued.
- [ ] `/queue foo` while agent running: flash ack; enqueued.
- [ ] `/queue` (bare) while agent running: flash warning; nothing enqueued.
- [ ] `/queue foo` while agent idle: no TUI flash; normal submit path.
- [ ] `/btw question` while agent running: `_dispatch_btw_command` called immediately; btw thread starts before current turn finishes; nothing added to `_pending_input`.
- [ ] `/btw question` while agent idle: falls through to normal submit; CLI handles as command.
- [ ] All 13 tests pass.
- [ ] No regressions in `tests/tui/test_hermes_input.py` or `tests/tui/test_ux_audit_pass9.py`.
