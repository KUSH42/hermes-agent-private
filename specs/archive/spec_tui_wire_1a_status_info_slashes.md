# TUI Wiring — TUI-WIRE-1A: Status/Info Slash Commands (8 commands, 11 dispatch tokens)

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** WIRE-1A-WHOAMI, WIRE-1A-AGENTS, WIRE-1A-INSIGHTS, WIRE-1A-HISTORY, WIRE-1A-SAVE, WIRE-1A-HANDOFF, WIRE-1A-BRANCH, WIRE-1A-TITLE
**Test file:** `tests/tui/test_wire_1a_status_info_slashes.py`
**Estimated tests:** 28

> 8 canonical commands; 11 dispatch tokens once aliases are counted
> (`/profile` alias `/whoami`, `/tasks` alias `/agents`, `/fork` alias
> `/branch`). `/status` is out of scope (see Out of Scope).

---

## Summary

Wire eight status/info-style slash commands that are registered in
`hermes_cli/commands.py` (`COMMAND_REGISTRY`) but currently fall through
`hermes_cli/tui/services/commands.py::handle_tui_command` and emit only the
generic "Unknown command" warning at line 250. Each gets a minimal dispatch
arm — flash for read-only summaries, existing overlay for `/history`, and a
real backend write for `/title`. Commands for which no backend service exists
in the current tree (`/save`, `/branch`/`/fork`, `/handoff`) flash a
"not yet implemented in TUI — use CLI" hint so the user gets feedback instead
of a misleading "Unknown command" warning. Scope is one subsystem
(slash dispatcher) with read-only reuse of `hermes_cli.profiles`,
`hermes_cli.commands`, `agent.insights.InsightsEngine`, `SessionDB`, and the
existing `HistorySearchOverlay`. No new modules, no new services, no new
overlays.

Split rationale: 8 commands × ~3 tests = 24 + 3 shared dispatcher tests = 27
tests, all in one file, single dispatcher edit site. Under the 35-test / 2-
subsystem split bar. Holds as one spec.

---

## Shared facts (cited for every issue)

- Registry: `hermes_cli/commands.py:89` (`COMMAND_REGISTRY` list begins;
  `CommandDef` class is defined at `:61`).
- Dispatcher: `hermes_cli/tui/services/commands.py:64`
  `CommandsService.handle_tui_command(text: str) -> bool`. Returns `True`
  when handled in TUI; `False` to forward to agent/CLI pipeline.
- Generic fallthrough (the bug surface): lines 242-250 — any registered
  command with no dispatch arm hits `Unknown command — try /help…` flash.
- Flash helper: `app._flash_hint(text, duration, *, level=0)` —
  `hermes_cli/tui/app.py:2570-2588`. `level=_WARN` (20) prefixes "⚠ ";
  default INFO has no prefix.
- Profile reads: `hermes_cli.profiles.get_active_profile_name()`
  (`hermes_cli/profiles.py:1054`) and `display_hermes_home()` defined at
  `hermes_constants.py:218` (imported at `hermes_cli/main.py:5515` and
  elsewhere).
- Insights backend: `agent.insights.InsightsEngine(db).generate(days=N)` +
  `engine.format_terminal(report)` — used by CLI at
  `hermes_cli/main.py:12493` (`cmd_insights`). `InsightsEngine.generate`
  returns a dict with top-level keys `overview`, `models`, `platforms`,
  `tools`, `skills`, `activity`, `top_sessions`, `days`, `source_filter`,
  `empty`. **All headline counts live under `report["overview"]`**, not at
  the top level — `total_sessions`, `total_messages`, `total_tool_calls`,
  `total_tokens`, `estimated_cost` (not `total_cost`), `total_hours`.
  There is no `total_turns` key; `total_messages` is the closest analogue
  (turn ≈ user+assistant pair, message is finer-grained). See
  `agent/insights.py:411-475` (`_compute_overview`) — the actual return
  shape sets key `"estimated_cost"` at `:468`.
- SessionDB access: `app.cli._session_db`. The owning attribute is
  initialised on `HermesApp` at `hermes_cli/tui/app.py:573` (`self._session_db:
  object = None`). The underlying SessionDB writer sites live on the
  `HermesCLI` class at repo-root `./cli.py:3203,3206,4986` (NOT under
  `hermes_cli/cli.py`) — `app.cli` is the `HermesCLI` instance and exposes
  `_session_db` through those assignments. Other modules read it via
  `getattr(getattr(app, "cli", None), "_session_db", None)` (see
  `hermes_cli/tui/services/commands.py:816` and
  `hermes_cli/tui/overlays/_legacy.py:387`). Provides
  `set_session_title(session_id, title)` at `hermes_state.py:1015` and
  `get_session_title(session_id)` at `hermes_state.py:1044`.
  `SessionDB.close()` is defined at `hermes_state.py:448` (PRAGMA
  wal_checkpoint then close — safe to call).
- Active session id: `app._svc_sessions.get_active_session_id()`
  (`hermes_cli/tui/services/sessions.py:144`).
- Reactive title binding: `session_label: reactive[str]` at
  `hermes_cli/tui/app.py:437`, written at `hermes_cli/tui/app.py:2350`.
  Drives the statusbar label.
- History overlay: `HistorySearchOverlay` at
  `widgets/overlays.py:496-665`. Bound to Ctrl+F via
  `hermes_cli/tui/app.py:303 Binding("ctrl+f", "open_history_search", …)`.
  Opening action `hermes_cli/tui/app.py:2187 action_open_history_search`
  is a **toggle**: if `HistorySearchOverlay.has_class("--visible")` then
  it calls `hs.action_dismiss()`, else `hs.open_search()`. It also
  short-circuits when `CompletionOverlay` is currently visible. It does
  **not** call `dismiss_all_info_overlays` (that helper lives on
  `app.ctx` / `app._svc_context`, not on `app`).

The eight commands below have NO branch in `handle_tui_command`
(lines 64-252). Confirmed by reading the dispatcher: only `/undo`, `/retry`,
`/rollback`, `/density*`, `/anim*`, `/workspace`, `/sessions`, `/tools`,
`/layout*`, `/help`, `/usage`, `/commands`, `/model`, `/verbose`, `/yolo`,
`/reasoning`, `/skin`, `/syntax`, `/dismiss`, `/clear`, `/schedule`, `/new`,
`/title` (partial — flash-only, see WIRE-1A-TITLE), and `/stop` are matched.

All edits land in `hermes_cli/tui/services/commands.py`. Insertion point for
new arms: between the existing `/tools` arm (line 120) and the `/layout`
prefix check (line 122), or directly above the generic registered-but-
unhandled fallthrough at line 242 — pick the position that keeps related
arms grouped (see Implementation order).

---

## WIRE-1A-WHOAMI — `/whoami` and `/profile` flash active profile summary

### Problem

- Registry entries: `commands.py:134` (`/whoami` — "Show your slash command
  access (admin / user)") and `commands.py:135` (`/profile` — "Show active
  profile name and home directory").
- No dispatch arm in `handle_tui_command` (lines 64-252). Both fall through
  to the generic "Unknown command" warning at line 250 because they are not
  in any of the `stripped == "/whoami"` / `stripped == "/profile"` branches
  (none exist).
- `cmd_profile` in `hermes_cli/main.py:9498` is a CLI-side handler that calls
  `print()` — unusable from inside a Textual app (would corrupt the screen).

### Fix

Add two arms that flash a short multi-line summary. Both read from the same
backend; alias `/whoami` to `/profile` behavior because the registry
descriptions overlap ("Show your slash command access" + "Show active
profile name and home directory") and the user-visible difference is
zero in TUI context.

```python
if stripped in ("/whoami", "/profile"):
    from hermes_cli.profiles import get_active_profile_name
    from hermes_constants import display_hermes_home
    profile = get_active_profile_name() or "default"
    home = display_hermes_home()
    model = str(
        getattr(app, "active_model", None)
        or getattr(app, "status_model", "")
        or "—"
    )
    app._flash_hint(
        f"Profile: {profile}  •  Home: {home}  •  Model: {model}",
        4.0,
    )
    return True
```

Failure mode: if `get_active_profile_name()` raises (corrupt
`active_profile` file), log `_log.warning(..., exc_info=True)` and flash
`"⚠ Profile info unavailable — see log"` at `level=_WARN`. The `except`
swallows because the slash command is non-critical UX.

```python
try:
    from hermes_cli.profiles import get_active_profile_name
    profile = get_active_profile_name() or "default"
except Exception as exc:
    # Narrow type is impossible here — get_active_profile_name reads
    # the active_profile pointer file and can raise OSError, ValueError,
    # or a profiles-module ConfigError. We log with full traceback and
    # surface a WARN flash because the slash command is non-critical UX.
    _log.warning(
        "/whoami: get_active_profile_name failed: %s", exc, exc_info=True
    )
    app._flash_hint(
        "Profile info unavailable — see log", 3.0, level=_WARN,
    )
    return True
```

### Tests (3)

- `test_whoami_flashes_profile_summary` — `/whoami` calls `_flash_hint`
  with a string containing the profile name, home path, and model. Returns
  `True`.
- `test_profile_alias_uses_same_arm` — `/profile` produces the identical
  flash text given the same backend state. Returns `True`.
- `test_whoami_profile_load_failure_warns` — when
  `get_active_profile_name` raises, flash receives `level=_WARN` and the
  warning is logged via `_log.warning(..., exc_info=True)`. Returns `True`
  (handled, not forwarded).

---

## WIRE-1A-AGENTS — `/agents` (alias `/tasks`) flash active agents + background tasks

### Problem

- Registry entry: `commands.py:122-123` (`/agents` with `aliases=("tasks",)`,
  "Show active agents and running tasks").
- No backend service exists in `hermes_cli/` or `agent/` that exposes a
  uniform "active agents + running tasks" count. Confirmed via grep:
  `subagent_depth`, `subagent_registry`, `_queued_prompts` are
  **non-existent symbols in the tree** (grep returned nothing). The only
  related reference is `gateway.py:3819 active_agents = state.get(
  "active_agents")` (gateway IPC state, not reachable from TUI without a
  gateway round-trip) and `tips.py:344` (a tip string).
- `BashService` does **not** expose a dict-of-processes either. It runs
  one-at-a-time and tracks a single boolean:
  `hermes_cli/tui/services/bash_service.py:35` `self._running: bool = False`
  (with `@property is_running` at `hermes_cli/tui/services/bash_service.py:40`).
  A previous draft of this spec read `len(getattr(app._svc_bash,
  "_running", {}) or {})` — that **TypeErrors on `bool`**. Do not do that.
- No dispatch arm in `handle_tui_command`.

### Fix

Scope `/agents` to the **single** reachable signal in HEAD —
`BashService.is_running` (0/1 — only one bash command runs at a time) —
and flash a placeholder for the rest until a real subagent/queue
registry lands. This mirrors `/save` and `/handoff` (Section
WIRE-1A-SAVE, WIRE-1A-HANDOFF) which also flash "not yet implemented"
when no backend exists.

```python
if stripped in ("/agents", "/tasks"):
    svc_bash = getattr(app, "_svc_bash", None)
    bash_running = 1 if bool(getattr(svc_bash, "is_running", False)) else 0
    app._flash_hint(
        f"Bash: {bash_running} active  •  Sub-agents / queue: not tracked "
        f"in TUI yet (see logs for agent activity).",
        4.0,
    )
    return True
```

Behavior table:

| State                          | Flash text                                                                |
|--------------------------------|----------------------------------------------------------------------------|
| no bash running                | `"Bash: 0 active  •  Sub-agents / queue: not tracked in TUI yet …"`        |
| bash command in flight         | `"Bash: 1 active  •  Sub-agents / queue: not tracked in TUI yet …"`        |
| `_svc_bash` attr missing       | `"Bash: 0 active  •  Sub-agents / queue: not tracked in TUI yet …"`        |

Sub-agent / queue counts are intentionally **omitted** rather than shown
as `0` because there is no source of truth for them in HEAD — printing
`Sub-agents: 0` would lie to the user. A follow-up spec must wire
`SubagentRegistry` and `PromptQueue` (neither exists today) before
`/agents` can report numbers honestly.

### Tests (3)

- `test_agents_flashes_bash_state_and_placeholder` — `/agents` flashes a
  string containing `"Bash: 0 active"` and the literal `"not tracked"`;
  returns `True`.
- `test_tasks_alias_same_arm` — `/tasks` produces the identical flash.
- `test_agents_with_bash_running_shows_one` — when
  `app._svc_bash.is_running` is `True`, flash text contains `"Bash: 1
  active"`.

---

## WIRE-1A-INSIGHTS — `/insights [days]` runs InsightsEngine, flashes summary

### Problem

- Registry entry: `commands.py:333-334` (`/insights`, `args_hint="[days]"`).
- No dispatch arm in `handle_tui_command`.
- CLI handler `cmd_insights` at `hermes_cli/main.py:12493` prints the full
  terminal report via `engine.format_terminal(report)` — TUI cannot use
  `print()`; we need the structured `report` dict to compose a one-line
  flash, and we must run the DB read off the UI thread.

### Fix

Parse optional `days` arg; default 7. Run `InsightsEngine.generate` in a
worker thread (DB I/O), then marshal a one-line summary onto the UI thread
via `app.call_from_thread`.

```python
if stripped == "/insights" or stripped.startswith("/insights "):
    parts = stripped.split()
    try:
        days = int(parts[1]) if len(parts) > 1 else 7
    except ValueError:
        app._flash_hint("Usage: /insights [days]", 2.0, level=_WARN)
        return True

    def _worker() -> None:
        try:
            # MED-3: reuse app.cli._session_db when available so that
            # /insights and /title share one connection; only construct
            # a fresh SessionDB() if the shared one is None (early-boot
            # or test harness). When we construct, we own close(); when
            # we reuse, the owner (cli) closes on shutdown.
            owns_db = False
            db = getattr(getattr(app, "cli", None), "_session_db", None)
            if db is None:
                from hermes_state import SessionDB
                db = SessionDB()
                owns_db = True
            from agent.insights import InsightsEngine
            try:
                report = InsightsEngine(db).generate(days=days)
            finally:
                if owns_db:
                    db.close()  # exists at hermes_state.py:448
        except Exception:
            _log.warning("/insights: generate failed", exc_info=True)
            app.call_from_thread(
                app._flash_hint,
                "Insights unavailable — see log", 3.0, level=_WARN,
            )
            return
        # InsightsEngine.generate() puts headline counts under
        # report["overview"] — never at top level. See agent/insights.py:411-475.
        overview = report.get("overview") or {}
        sessions = int(overview.get("total_sessions") or 0)
        messages = int(overview.get("total_messages") or 0)
        tokens = int(overview.get("total_tokens") or 0)
        tool_calls = int(overview.get("total_tool_calls") or 0)
        empty = bool(report.get("empty"))
        if empty or sessions == 0:
            text = f"Last {days}d: no sessions recorded"
        else:
            text = (
                f"Last {days}d: {sessions} sessions • {messages} messages "
                f"• {tool_calls} tool calls • {tokens:,} tokens"
            )
        app.call_from_thread(app._flash_hint, text, 5.0)

    app.run_worker(_worker, thread=True, group="insights")
    return True
```

Use `safe_call_from_thread` if the project pattern requires it (per skill:
"`@work(thread=True)` bodies must wrap their top-level logic in a try/except
that logs") — the `try/except Exception: _log.warning(... exc_info=True)`
above satisfies that gate.

### Tests (5)

- `test_insights_no_arg_uses_default_days` — `/insights` schedules a
  worker; the worker is called with `days=7`.
- `test_insights_with_days_arg_parses_int` — `/insights 30` → `days=30`.
- `test_insights_bad_days_warns` — `/insights abc` → `_WARN` flash with
  "Usage:" text; no worker scheduled.
- `test_insights_engine_failure_warns` — worker exception triggers
  `_WARN` flash via `call_from_thread`; logged with `exc_info=True`.
- `test_insights_reads_keys_under_overview` — fake report
  `{"empty": False, "overview": {"total_sessions": 3, "total_messages": 42,
  "total_tokens": 12345, "total_tool_calls": 7}}` → flash text contains
  `"3 sessions"`, `"42 messages"`, `"7 tool calls"`, `"12,345 tokens"`.
  Pins HIGH-4: a top-level `report["total_turns"]` read would render
  zeros and fail this test.

---

## WIRE-1A-HISTORY — `/history` opens HistorySearchOverlay

### Problem

- `/history` **is already** in `COMMAND_REGISTRY` at `commands.py:97`:
  `CommandDef("history", "Show conversation history", "Session",
  cli_only=True)`. A previous draft of this spec said it was absent and
  proposed adding a new entry — that would create a duplicate. Do not
  add a new entry.
- `cli_only=True` means the autocomplete & help-table treat the command
  as CLI-only, but `handle_tui_command` runs *before* CLI dispatch, so a
  TUI arm can still claim it. The result of `cli_only=True` without a
  TUI arm today: `/history` falls through to the generic "Unknown
  command — try /help" warning (lines 242-250), which is wrong (it *is*
  in the registry; the resolver finds it).
- Currently the history overlay is reachable only via Ctrl+F
  (`hermes_cli/tui/app.py:303 Binding("ctrl+f", "open_history_search", …)`).
  Users on hosts where Ctrl+F is captured by the terminal multiplexer
  cannot reach it.

### Fix

Two-part change (one **edit**, not an insert):

**Part A — flip the existing registry entry** at `commands.py:97`. Move
it from "Session"/`cli_only=True` to "Info"/`tui_only=True` with a
keybind hint:

```python
# BEFORE (commands.py:97-98)
CommandDef("history", "Show conversation history", "Session",
           cli_only=True),

# AFTER
CommandDef("history", "Search conversation history (fuzzy)", "Info",
           tui_only=True, keybind_hint="Ctrl+F"),
```

Rationale: in HEAD, the only "history" UI is the TUI's
`HistorySearchOverlay`. There is no CLI `cmd_history` handler — grep
`def cmd_history` returns nothing. The `cli_only=True` flag is wrong
and has been since the entry was added.

**Part B — add dispatch arm** in `handle_tui_command` near the existing
`/help` arm at line 132:

```python
if stripped == "/history":
    app.action_open_history_search()
    return True
```

`app.action_open_history_search` (`hermes_cli/tui/app.py:2187-2202`) is a
**toggle**: it short-circuits if `CompletionOverlay` is visible, otherwise
calls `hs.action_dismiss()` when `HistorySearchOverlay` already has class
`--visible`, else `hs.open_search()`. It does **not** call
`dismiss_all_info_overlays`. Reuse it as-is — no new logic — but tests
must pin toggle semantics (see WIRE-1A-HISTORY tests for the explicit
pre-dismiss step).

### Tests (3)

- `test_history_slash_opens_overlay` — `/history` calls
  `action_open_history_search`; returns `True`.
- `test_history_in_registry_flipped_to_info` — `resolve_command(
  "history")` returns a `CommandDef` with `category == "Info"`,
  `tui_only is True`, `cli_only is False`, `keybind_hint == "Ctrl+F"`.
  Pins the category flip so it doesn't silently revert.
- `test_history_overlay_visible_after_dispatch` — integration: setup
  asserts the overlay is **not** currently `--visible` (the action is a
  toggle, so a pre-visible overlay would dismiss). Then dispatch
  `/history`; after dispatch, `HistorySearchOverlay` has **both** the
  `--modal` and `--visible` classes set (set together at
  `overlays.py:609`: `self.add_class("--modal", "--visible")`). Asserts
  both, not just `--visible` — they are added in one call and decoupling
  them would be a regression. A second `/history` dispatch from the
  newly-visible state pins the toggle: overlay loses `--visible`. Uses
  mounted-DOM harness already present in `tests/tui/test_overlays.py`.

---

## WIRE-1A-SAVE — `/save` flashes "use CLI" hint (no in-TUI save backend)

### Problem

- `/save` **is already** in `COMMAND_REGISTRY` at `commands.py:99`:
  `CommandDef("save", "Save the current conversation", "Session",
  cli_only=True)`. A previous draft of this spec said it was absent and
  proposed adding a new entry — that would create a duplicate. Do not
  add a new entry.
- No backend `save_session`/`checkpoint_session` function reachable from
  the TUI — confirmed by grep. SessionDB writes happen continuously as
  turns complete; there is no discrete "save checkpoint" call to wire.
- Today `/save` falls through to "Unknown command" because no TUI
  dispatch arm exists.

### Fix

**Part A — flip the existing registry entry** at `commands.py:99`. The
description is misleading ("Save the current conversation" implies a
discrete save action that doesn't exist). Update text only — keep
`cli_only=True` since there's no in-TUI save (we flash a pointer
instead, but the command's "real" home is still CLI for any future CLI
save handler):

```python
# BEFORE (commands.py:99-100)
CommandDef("save", "Save the current conversation", "Session",
           cli_only=True),

# AFTER
CommandDef("save", "Sessions auto-save every turn (alias /rollback)",
           "Session", cli_only=True),
```

**Part B — dispatch arm** (claims the slash in TUI despite `cli_only`;
`handle_tui_command` runs before any CLI router for slashes typed at
the TUI prompt, so this is correct):

```python
if stripped == "/save":
    app._flash_hint(
        "Sessions auto-save every turn. Use /rollback for filesystem checkpoints "
        "or /snapshot to snapshot config/state.",
        4.0,
    )
    return True
```

Returns `True` (handled here, no agent forward) — the message is the
output.

### Tests (3)

- `test_save_in_registry_description_updated` — `resolve_command("save")`
  returns a `CommandDef` with `category == "Session"`,
  `cli_only is True`, description containing the substring
  `"auto-save"`. Pins the description flip (and prevents accidentally
  adding a *second* `/save` entry — `[c.name for c in
  COMMAND_REGISTRY].count("save") == 1`).
- `test_save_flashes_pointer_to_rollback` — `/save` flash text mentions
  `/rollback` and `/snapshot`; returns `True`.
- `test_save_does_not_forward` — dispatcher return value is `True`, so
  `False` is never returned (no agent forward).

---

## WIRE-1A-HANDOFF — `/handoff` warns: gateway-only

### Problem

- Registry entry: `commands.py:107-108` (`/handoff <platform>`,
  `cli_only=True`).
- `cli_only=True` means the command is intended for CLI-mode dispatch
  before the TUI is up. There is no in-TUI handoff path.
- No dispatch arm; falls through to the generic "Unknown command" warning,
  which is misleading (the command does exist, just not here).

### Fix

Dispatch arm that flashes a precise message — no backend call:

```python
if stripped == "/handoff" or stripped.startswith("/handoff "):
    app._flash_hint(
        "Handoff is CLI-only — exit TUI and run `hermes /handoff <platform>`.",
        4.0,
        level=_WARN,
    )
    return True
```

Returns `True` so the agent does not receive a malformed slash.

### Tests (2)

- `test_handoff_warns_cli_only` — `/handoff telegram` → `_WARN` flash with
  "CLI-only" text; returns `True`.
- `test_handoff_bare_also_warns` — `/handoff` (no platform arg) → same
  warning.

---

## WIRE-1A-BRANCH — `/branch` (alias `/fork`) flashes "use sessions overlay"

### Problem

- Registry entry: `commands.py:105-106` (`/branch` with `aliases=("fork",)`,
  args_hint `[name]`).
- No backend `branch_session` / `fork_session` function exists in
  `hermes_cli/` — confirmed by grep. The existing "new worktree session"
  flow lives behind `_svc_sessions.open_new_session_overlay`
  (`services/sessions.py:208`) and is reachable via the sessions
  overlay (`/sessions` or Ctrl+J).
- No dispatch arm in `handle_tui_command`.

### Fix

Dispatch arm that opens the new-session overlay (its semantics are
"branch from current state into a new worktree session") rather than a
no-op flash, since the backend does exist — just not under the name
"branch":

```python
if stripped in ("/branch", "/fork") or stripped.startswith(("/branch ", "/fork ")):
    parts = stripped.split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""
    app._svc_sessions.open_new_session_overlay()
    if arg:
        # MED-4: surface that the arg was dropped; the overlay does not
        # accept a prefilled branch name in WIRE-1A scope.
        app._flash_hint(
            f"Branch name '{arg}' ignored — type it in the overlay",
            3.0, level=_WARN,
        )
    else:
        app._flash_hint(
            "Opening new-session overlay — pick branch + base", 2.0,
        )
    return True
```

Behavior table:

| Input         | Action                                                                 |
|---------------|------------------------------------------------------------------------|
| `/branch`     | open new-session overlay + INFO flash                                  |
| `/fork`       | identical (alias)                                                      |
| `/branch foo` | open overlay + **WARN flash** "Branch name 'foo' ignored — type it in the overlay" (arg drop surfaced; pre-fill out of scope) |
| `/fork bar`   | open overlay + WARN flash (same as `/branch bar`)                      |

Out of scope: prefilling the branch name from the arg. That requires
adding a parameter to `open_new_session_overlay`, which touches the
sessions subsystem — defer to a follow-up.

### Tests (3)

- `test_branch_opens_new_session_overlay` — `/branch` calls
  `app._svc_sessions.open_new_session_overlay`; flash mentions
  "new-session"; returns `True`.
- `test_fork_alias_same_arm` — `/fork` produces the same call.
- `test_branch_with_arg_still_opens_overlay_and_warns` — `/branch
  myfeature` opens the overlay AND emits a WARN flash whose text
  contains `"Branch name 'myfeature' ignored"`. Pins MED-4: silent
  arg-drop is a regression.

---

## WIRE-1A-TITLE — `/title <name>` writes to SessionDB and updates statusbar

### Problem

- Registry entry: `commands.py:103-104` (`/title [name]`).
- Existing dispatch arm at `hermes_cli/tui/services/commands.py:231-236`
  only flashes — does not write the title to `SessionDB` and does not
  update `app.session_label` (the reactive that drives the statusbar at
  `hermes_cli/tui/app.py:437`, written at `hermes_cli/tui/app.py:2350`).
- Result: user runs `/title foo`, sees a confirmation flash, but the
  title is not persisted; re-resuming the session shows the old name.

### Fix

Replace the existing partial arm (lines 231-236) with a full one. Writes
go through the worker thread because `SessionDB` is sqlite — UI thread
must not block on I/O.

```python
if cmd_parts and cmd_parts[0] == "/title":
    if len(cmd_parts) <= 1:
        app._flash_hint("Usage: /title <name>", 2.0, level=_WARN)
        return True
    new_title = " ".join(cmd_parts[1:]).strip()
    if not new_title:
        app._flash_hint("Usage: /title <name>", 2.0, level=_WARN)
        return True

    session_id = app._svc_sessions.get_active_session_id()
    if not session_id:
        app._flash_hint("No active session to title", 2.0, level=_WARN)
        return True

    def _worker() -> None:
        db = getattr(getattr(app, "cli", None), "_session_db", None)
        if db is None:
            # LOW-1: _svc_bash/_session_db may not be present during very
            # early startup. Flash a recoverable hint instead of raising
            # — raising from a @work(thread=True) body would be silently
            # swallowed by the event loop per project rules.
            app.call_from_thread(
                app._flash_hint,
                "Session DB not ready — try again in a moment",
                2.5, level=_WARN, key="title",
            )
            return
        try:
            ok = bool(db.set_session_title(session_id, new_title))
        except Exception:
            _log.warning("/title: set_session_title failed", exc_info=True)
            app.call_from_thread(
                app._flash_hint,
                "Title save failed — see log", 3.0, level=_WARN, key="title",
            )
            return
        if ok:
            app.call_from_thread(_apply_title_to_statusbar, new_title)
            app.call_from_thread(
                app._flash_hint, f"Title: {new_title}", 2.0, key="title",
            )
        else:
            app.call_from_thread(
                app._flash_hint,
                "Title save failed — db rejected", 3.0, level=_WARN, key="title",
            )

    def _apply_title_to_statusbar(t: str) -> None:
        # reactive write → triggers statusbar refresh via existing watcher
        app.session_label = t

    app.run_worker(_worker, thread=True, group="title")
    return True   # was False — this is the breaking change vs. line 236
```

The return-value flip from `False` to `True` is intentional: the previous
arm returned `False` so the agent saw `/title …` — but the agent has no
`/title` handler either (`main.py` grep: no `cmd_title`), so the message
was lost. Returning `True` claims the command in TUI cleanly.

### Tests (4)

- `test_title_no_arg_warns` — `/title` → `_WARN` flash "Usage:"; returns
  `True`.
- `test_title_writes_to_db` — `/title foo` schedules worker; worker calls
  `db.set_session_title(active_id, "foo")`.
- `test_title_updates_session_label_reactive` — after successful DB write,
  `app.session_label == "foo"` (via `call_from_thread`).
- `test_title_db_failure_warns` — `set_session_title` returns `False` →
  `_WARN` flash; `session_label` unchanged.

---

## Out of scope (explicit)

- **`/status`** (`commands.py:132`, `CommandDef("status", "Show session
  info", "Session")`) — also has no dispatch arm and falls through to
  "Unknown command", but is **deferred** from WIRE-1A because "session
  info" is a richer surface than the other status/info commands (it
  should show: model, profile, session id, turn count, token budget,
  active workspace, dirty git state, active agents). That fits a
  dedicated overlay-or-panel spec, not a one-line flash. The user
  experience of `/status` flashing two lines would be worse than the
  current "Unknown command" warning. Tracked separately.
- **`/branch <name>` prefill** — `open_new_session_overlay()` does not
  currently accept a branch-name kwarg. Adding one touches the
  sessions service surface; deferred.
- **Subagent / queue counts in `/agents`** — no `SubagentRegistry` or
  `PromptQueue` exists in HEAD. `/agents` flash deliberately omits these
  rather than lie with zeros. A follow-up spec must add the registries
  before `/agents` can report numbers.

## Reviewer notes (non-normative)

- `HistorySearchOverlay._push_modal_on_mount = False` is set at
  `widgets/overlays.py:503`. This means the overlay is a permanent
  widget mounted at app boot and only push/pops the modal stack from
  `open_search()` / `dismiss_overlay()`. Tests that assert visibility
  must call `open_search()` (or dispatch `/history` which calls
  `action_open_history_search` → `open_search`), not just `mount`.
- `app._flash_hint` supports `priority` and `key` kwargs (see
  `hermes_cli/tui/app.py:2570`). `/title` uses `key="title"` to dedupe
  rapid retries (LOW-3); other arms do not need dedup.
- `dismiss_all_info_overlays` is on `app._svc_context` (a.k.a. `app.ctx`),
  not directly on `app`. No spec arm here calls it; if a future arm needs
  to dismiss overlays first, the correct invocation is
  `app._svc_context.dismiss_all_info_overlays()`.

## Cross-cutting tests (2)

- `test_unknown_slash_still_warns` — `/notacommand` continues to hit the
  generic "Unknown command" flash at line 250 (regression pin that the
  new arms don't accidentally swallow unrelated slashes).
- `test_all_dispatch_tokens_return_true` — parameterised across all 11
  dispatch tokens for the 8 in-scope commands: `/whoami`, `/profile`,
  `/agents`, `/tasks`, `/insights`, `/history`, `/save`, `/handoff`,
  `/branch`, `/fork`, `/title foo`. Each must return `True` from
  `handle_tui_command`. (11 parametrised cases = 1 test entry.)

---

## Implementation order

1. **WIRE-1A-HISTORY** — adds a registry entry and reuses an existing
   action. Lowest blast radius; validates the registry-edit + dispatch
   pattern.
2. **WIRE-1A-WHOAMI** — read-only flash, no backend writes. Validates
   the profile-import + flash pattern.
3. **WIRE-1A-AGENTS** — read-only three-attr probe. Same pattern as
   WHOAMI.
4. **WIRE-1A-HANDOFF**, **WIRE-1A-SAVE** — pure flash arms, no backend.
   Trivial after WHOAMI/AGENTS.
5. **WIRE-1A-BRANCH** — calls existing `open_new_session_overlay`.
   Depends on sessions service already being wired (it is).
6. **WIRE-1A-INSIGHTS** — first command with a worker thread + DB read.
   Validates the worker + `call_from_thread` flash pattern needed by
   TITLE.
7. **WIRE-1A-TITLE** — worker + DB write + reactive update. Replaces an
   existing arm (return-value flip). Lands last so the regression
   surface is small and the worker pattern is already proven.

---

## Test file layout

```python
# tests/tui/test_wire_1a_status_info_slashes.py

class TestWireWhoami: ...        # 3 tests
class TestWireAgents: ...        # 3 tests
class TestWireInsights: ...      # 5 tests
class TestWireHistory: ...       # 3 tests
class TestWireSave: ...          # 3 tests
class TestWireHandoff: ...       # 2 tests
class TestWireBranch: ...        # 3 tests
class TestWireTitle: ...         # 4 tests
class TestWireCrossCutting: ...  # 2 tests
# Total: 28 tests
```

Harness: `_FakeInput` / `types.SimpleNamespace` for `app`, `app.cli`,
`app._svc_sessions`, `app._svc_bash`. `HistorySearchOverlay` integration
test uses the mounted-DOM harness already present in
`tests/tui/test_overlays.py`. Worker-thread tests stub
`app.run_worker` to call the worker callable synchronously and
`app.call_from_thread` to invoke its target inline (standard pattern in
`tests/tui/test_tdb_ei_fixes.py`).

---

## Review responses (pass 1)

> **NOTE (added in pass 3): Pass 1 table contained false-claim rows; pass 2
> review caught them; pass 3 has actually landed fixes.** Specifically, the
> MED-1 row below claimed citation fixes (`hermes_constants.py:145`,
> `profiles.py:947`, `app.py:2197/2360/2580`, `main.py:11715/8908`) that
> never propagated into the spec body — those numbers were wrong in the
> body even after pass 1. Pass 3 actually edits the body. See **Review
> responses (pass 2)** below for the real, applied citations.

| Issue | Resolution |
|---|---|
| HIGH-1 (`/history` & `/save` already in registry) | Rewrote both sections: flip existing `commands.py:97` and `:99` entries (category + description + flags) instead of adding new ones. Added `count("save") == 1` and `category == "Info"` pinning tests. |
| HIGH-2 (`_running` is `bool` not dict) | Replaced `len(getattr(... _running, {}))` with `int(bool(svc_bash.is_running))` reading the `@property` at `bash_service.py:40`. Updated behaviour table. |
| HIGH-3 (`subagent_depth`, `_queued_prompts` non-existent) | Removed both probes from `/agents`; flash now reports only Bash count and an honest "not tracked in TUI yet" placeholder. Listed under Out of Scope as follow-up requiring `SubagentRegistry` + `PromptQueue`. |
| HIGH-4 (insights keys under `overview`, not top-level) | Rewrote worker to read `report["overview"]` keys (`total_sessions`, `total_messages`, `total_tool_calls`, `total_tokens`); added `empty` branch; added `test_insights_reads_keys_under_overview` pinning test. |
| MED-1 (citation drift) | **CLAIM NOT APPLIED IN PASS 1 BODY.** Table asserted re-cites to `hermes_state.py:1015/1044`, `hermes_constants.py:145`, `profiles.py:947`, `app.py:2197/2360/2580`, `main.py:11715/8908` but the body still carried the old numbers. Pass 2 review re-flagged this as HIGH-1..3 + MED-1..3 + LOW-1. Pass 3 actually rewrote the body — see new section below. |
| MED-2 (verify `SessionDB.close`) | Confirmed at `hermes_state.py:448`; cited in Shared facts and at the insights worker `finally` block. |
| MED-3 (db reuse vs fresh) | Insights worker now reuses `app.cli._session_db` when present (matches `/title`); only constructs `SessionDB()` + closes it when shared is `None`. Documented inline. |
| MED-4 (`/branch <arg>` silent drop) | Added WARN flash `"Branch name '{arg}' ignored — type it in the overlay"` + behaviour-table row + test `test_branch_with_arg_still_opens_overlay_and_warns`. |
| MED-5 (missing `/status`) | Documented as Out of Scope with reasoning (richer than a one-line flash; deserves dedicated overlay spec). |
| MED-6 (bare `except` in `/whoami`) | Switched to `except Exception as exc:` with `_log.warning(..., exc_info=True)` and inline comment explaining why narrow type is impossible. |
| LOW-1 (`_session_db` not ready) | `/title` worker now flashes "Session DB not ready — try again in a moment" (WARN, `key="title"`) instead of `raise RuntimeError` (which would be silently swallowed in `@work(thread=True)`). |
| LOW-2 (`_push_modal_on_mount = False`) | Documented in Reviewer notes pointing at `widgets/overlays.py:503`. |
| LOW-3 (`_flash_hint` `key=`) | `/title` arm now passes `key="title"` on all four flash paths to dedupe rapid retries. |
| LOW-4 ("8 commands" misleading) | Title and Summary updated to "8 commands, 11 dispatch tokens"; cross-cutting test renamed accordingly. |
| LOW-5 (`--modal` + `--visible` both added) | History integration test now asserts **both** classes per `widgets/overlays.py:609` `add_class("--modal", "--visible")`. |

---

## Review responses (pass 2)

Pass 2 was a citation-accuracy audit against HEAD `5aad12a30`. Every cite
in the body has now been re-verified against the source file at the line
number stated.

| Issue | Resolution (applied in pass 3 to body) |
|---|---|
| HIGH-1 (bare `main.py` paths) | All `main.py:NNN` → `hermes_cli/main.py:NNN`. `cmd_profile` → `hermes_cli/main.py:9498` (was `:8908`); `cmd_insights` → `hermes_cli/main.py:12493` (was `:11715-11724`); `display_hermes_home` import sample → `hermes_cli/main.py:5515` (was `:8923`). |
| HIGH-2 (`get_active_profile_name`) | `profiles.py:947` → `hermes_cli/profiles.py:1054`. Verified `def get_active_profile_name` at `:1054`. |
| HIGH-3 (`display_hermes_home`) | `hermes_constants.py:145` → `hermes_constants.py:218`. Verified `def display_hermes_home` at `:218`. |
| HIGH-4 (`bash_service.py` ambiguity) | `bash_service.py:35/40` → `hermes_cli/tui/services/bash_service.py:35/40` everywhere. |
| MED-1 (`_flash_hint` line range) | `app.py:2580-2598` → `hermes_cli/tui/app.py:2570-2588`. Verified `def _flash_hint(` at `:2570`. Reviewer-notes pointer updated from `:2580` → `:2570`. |
| MED-2 (`session_label` write) | `app.py:2360` → `hermes_cli/tui/app.py:2350`. Verified `self.session_label = session_title or session_id[-8:]` at `:2350`. |
| MED-3 (`action_open_history_search`) | `app.py:2197` → `hermes_cli/tui/app.py:2187`. Verified `def action_open_history_search` at `:2187`. |
| MED-4 ADDRESSED | `_session_db` writers cited at root `./cli.py:3203,3206,4986` (HermesCLI class, NOT `hermes_cli/cli.py`). Pass-2 claim that the lines "do not exist in this tree" was factually wrong — repo-root `./cli.py` was not searched. Confirmed via `grep -n "_session_db" cli.py`: line 3203 (`self._session_db = None`), 3206 (`self._session_db = SessionDB()` in `__init__`), 4986 (`self._session_db = SessionDB()` in lazy-init guard). `HermesApp.cli` is the `HermesCLI` instance, so `app.cli._session_db` resolves to those writes. The spec body bullet now cites both the TUI-side default at `hermes_cli/tui/app.py:573` and the HermesCLI writer sites. |
| MED-5 (`action_open_history_search` is a TOGGLE) | Rewrote narrative under WIRE-1A-HISTORY: it short-circuits when `CompletionOverlay` is visible, then toggles `HistorySearchOverlay` between `action_dismiss()` and `open_search()`. Removed the false "dismisses other info overlays" claim. Updated `test_history_overlay_visible_after_dispatch` to pre-assert non-visible state and pin the toggle by dispatching `/history` twice. |
| MED-6 (insights `total_cost`) | Doc narrative in Shared facts now says `estimated_cost` (not `total_cost`), citing `agent/insights.py:468`. Spec code does not read this key, but the prose is now accurate. |
| LOW-1 (`COMMAND_REGISTRY` line) | `commands.py:64` → `hermes_cli/commands.py:89` for the registry list. Noted `CommandDef` class is at `:61` for clarity. |
| LOW-2 (`dismiss_all_info_overlays` ownership) | Reviewer note added: helper lives on `app._svc_context` (a.k.a. `app.ctx`), not on `app`. No spec arm uses it; existing narrative under WIRE-1A-HISTORY corrected. |
| LOW-3 (`handle_tui_command` range) | Verified `handle_tui_command` body extends past line 64 (function def at `:64`); fallthrough at `:242-250` confirmed; range `commands.py:64-252` left as stated. |

Verification method: every cited file:line in the body was opened via
`grep -n` against HEAD `5aad12a30` and the symbol confirmed. Sites verified
this pass: `hermes_cli/commands.py` (`:61`, `:89`, `:97`, `:99`, `:103`,
`:105`, `:107`, `:122`, `:132`, `:134`, `:135`, `:333`),
`hermes_cli/tui/services/commands.py` (`:64`, `:118`, `:122`, `:231-236`,
`:242-250`, `:816`), `hermes_cli/tui/app.py` (`:303`, `:437`, `:573`,
`:2187-2202`, `:2350`, `:2570-2588`), `hermes_cli/profiles.py:1054`,
`hermes_constants.py:218`, `hermes_cli/main.py` (`:5515`, `:9498`,
`:12493`), `hermes_cli/tui/services/bash_service.py:35/40`,
`hermes_cli/tui/services/sessions.py:144`, `agent/insights.py:468`.

## Review responses (pass 3)

| Issue | Resolution |
|---|---|
| MED-1 (`/insights` registry line) | `commands.py:315-316` → `commands.py:333-334`. Updated the "Problem" bullet under WIRE-1A-INSIGHTS to cite the correct registry-entry line range. |
| MED-2 (factually-wrong "does not exist in this tree" claim) | The pass-2 MED-4 response row incorrectly stated that `cli.py:3203/3206/4986` "do not exist in this tree" — pass-2 had only searched under `hermes_cli/` and missed the repo-root `./cli.py` (a separate file containing the `HermesCLI` class). Re-verified with `grep -n "_session_db" cli.py` from working dir root: line 3203 = `self._session_db = None`, line 3206 = `self._session_db = SessionDB()` (in `HermesCLI.__init__`), line 4986 = `self._session_db = SessionDB()` (lazy-init guard). Updated the MED-4 response row to ADDRESSED and added the HermesCLI writer-site citation to the SessionDB-access bullet in Shared facts. |
| LOW-1 (`commands.py:122-123` for `/agents`) | Reviewer already verified — no change. |
| LOW-2 (other citations) | Reviewer already verified — no change. |

Verification method (this pass): repo-root `./cli.py` opened at lines
3200-3210 and 4980-4990; both confirmed as real `self._session_db = ...`
assignments inside the `HermesCLI` class. `hermes_cli/tui/services/commands.py`
re-scanned for the `/insights` registry entry — note `/insights` is owned
by `hermes_cli/commands.py` (the CLI-side registry), not the TUI-side
`commands.py`; the corrected line range refers to the CLI registry file.
