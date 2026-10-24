## TUI-WIRE-3 — Wire `/skills` slash entry to SkillPickerOverlay

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-3 (silent slash-forward of registered `/skills` command + subcommands)
**Test file:** `tests/tui/test_tui_wire_skills_slash_entry.py`
**Estimated tests:** 20

---

## Summary

`/skills` is registered in `hermes_cli/commands.py:239` with four subcommands (`search`, `browse`, `inspect`, `install`) but `CommandsService.handle_tui_command` (`hermes_cli/tui/services/commands.py:64`) has no branch for it — so the line silently forwards to the agent at the catch-all return on `commands.py:252`. The only way users currently reach `SkillPickerOverlay` is the Alt+$ chord in `services/keys.py:126`. This spec wires `/skills` and its four subcommands to the existing `_open_skill_picker` mount path on `app.py:805`, extending `SkillPickerOverlay.__init__` with a `focus_name` kwarg and accepting `"slash"` as a `trigger_source`. Install delegates to the existing `agent.skill_commands` lookup + a worker call into `tools.skills_hub` (the same path the CLI `hermes skills install` command already uses).

Out of scope: changing the chord trigger; redesigning the overlay; building a true catalogue browser (the existing overlay already lists installed skills — `inspect <name>` focuses a row, `install <name>` is a worker-flash side effect that does **not** re-purpose the overlay into an installer UI).

---

## WIRE-SKL-1 — `/skills` (and `/skills browse`) opens SkillPickerOverlay

### Problem

`CommandsService.handle_tui_command` at `hermes_cli/tui/services/commands.py:64` dispatches `/undo`, `/retry`, `/density`, `/anim`, `/workspace`, `/sessions`, `/tools`, `/layout`, `/help`, `/usage`, `/commands`, `/dismiss`, `/clear`, etc., but never matches `stripped == "/skills"` or `stripped.startswith("/skills ")`. The function falls through to the agent-forward catch-all at line 252, so the registered command silently posts as a user message.

```python
# hermes_cli/tui/services/commands.py — line 118-120 (current dispatch chain)
if stripped == "/tools":
    self.open_tools_overlay()
    return True
# ...no /skills branch...
if stripped.startswith("/layout"):
```

Meanwhile, `SkillPickerOverlay.__init__` (`hermes_cli/tui/overlays/skill_picker.py:112-119`) accepts only `seed_filter: str` and `trigger_source: Literal["prefix", "banner"]`. The existing chord call in `services/keys.py:126` already passes `trigger_source="chord"` (drift vs the Literal annotation). MED-3: widen the Literal to include `"chord"` (already in use) **and** `"slash"` (new) in the same edit, so this spec closes the existing drift rather than compounding it.

### Fix

**Step 1 — extend overlay kwargs.** In `hermes_cli/tui/overlays/skill_picker.py:112-119`, widen the trigger Literal and add `focus_name`:

```python
def __init__(
    self,
    seed_filter: str = "",
    trigger_source: Literal["prefix", "banner", "chord", "slash"] = "prefix",
    focus_name: str | None = None,
) -> None:
    super().__init__()
    self._filter: str = seed_filter
    self._trigger: str = trigger_source
    self._focus_name: str | None = focus_name
    self._candidates: list = []
    self._draft_before_dispatch: str | None = None
```

Add a `_focus_named_row()` helper (no body fields beyond `_focus_name`; called from `on_mount` after `_rebuild_list()`):

```python
def _focus_named_row(self) -> None:
    """If a focus_name was passed (slash `/skills inspect <name>`), highlight
    that row. Flash a hint if the name is unknown but DO NOT close — leaves
    the overlay open with the seed filter applied so the user can pick from
    fuzzy matches.
    """
    if not self._focus_name:
        return
    try:
        option_list = self.query_one("#picker-list", OptionList)
    except NoMatches:  # il-ex-1-exempt: list not yet mounted; no-op
        return
    for idx in range(option_list.option_count):
        opt = option_list.get_option_at_index(idx)
        if opt.id == self._focus_name:
            option_list.highlighted = idx
            self._refresh_detail()
            return
    # MED-5: overlay may be unmounted by the time the unknown-name flash fires
    app = getattr(self, "app", None)
    if app is not None:
        app._flash_hint(f"Skill not found: {self._focus_name}", 2.5, level=_WARN)
```

Call site inside `on_mount` (insert after the existing `self._refresh_detail()` line, before the `query_one("#picker-filter", Input).focus()` block):

```python
self._refresh_detail()
self._focus_named_row()  # WIRE-SKL-3: highlight inspect target if any
```

**Step 2 — extend `_open_skill_picker`.** In `hermes_cli/tui/app.py:805`, broaden the kwarg signature to forward `focus_name` and pass it through reuse-path too:

```python
def _open_skill_picker(
    self,
    *,
    seed_filter: str = "",
    trigger_source: str = "",
    focus_name: str | None = None,
) -> bool:
    ...
    if len(results):
        picker = results.first()
        try:
            picker._capture_focus_caller()
        except Exception:
            logger.debug("_open_skill_picker: _capture_focus_caller failed on reuse", exc_info=True)
        picker.set_filter(seed_filter)
        picker._focus_name = focus_name
        picker._focus_named_row()
        return True
    self.mount(SkillPickerOverlay(
        seed_filter=seed_filter,
        trigger_source=trigger_source or "slash",
        focus_name=focus_name,
    ))
    return True
```

**Step 3 — dispatch in `handle_tui_command`.** MED-1 (pass 2 clarification): `_normalize_slash_key` lowercases **only the slash-prefixed head token** — i.e. the first whitespace-delimited token that starts with `/`. Everything after that token (subcommand, query args, names) is left at its original case. So `/SKILLS BROWSE Auth` becomes `/skills BROWSE Auth`; `BROWSE` and `Auth` are untouched. To make the subcommand case-insensitive while preserving user-supplied argument case, this spec splits on whitespace and lowercases **only `parts[1]`** (the subcommand). `parts[2]` (the rest — search queries, skill names) stays case-preserved. Insert a new block in `hermes_cli/tui/services/commands.py` immediately after the `/tools` branch (after line 120, before the `/layout` block):

```python
if stripped == "/skills" or stripped.startswith("/skills "):
    # MED-1: lower-case the subcommand token so `/skills BROWSE`, `/skills SEARCH foo` etc. route correctly.
    parts = stripped.split(None, 2)
    sub = parts[1].lower() if len(parts) >= 2 else ""
    # MED-1 (pass 2): `rest` retains the user's original case so "search Auth"
    # filters by "Auth", not "auth"; only the subcommand token is lowercased.
    rest = parts[2] if len(parts) >= 3 else ""
    if sub == "" or sub == "browse":
        app._open_skill_picker(seed_filter="", trigger_source="slash")
        return True
    if sub == "search":
        # WIRE-SKL-2 handles this branch below; fall through.
        ...
    # ... (WIRE-SKL-2/3/4 branches use `sub` and `rest` instead of re-parsing `stripped`)
```

The WIRE-SKL-2/3/4 fixes below assume this single parse: each branch matches on `sub` and consumes `rest` directly (no further `stripped[len(...):]` slicing).

### Behavior table

| Input                  | State before              | Expected                                                              |
|------------------------|---------------------------|-----------------------------------------------------------------------|
| `/skills`              | no overlay mounted        | `SkillPickerOverlay` mounts, empty filter, `trigger_source="slash"`   |
| `/skills browse`       | no overlay mounted        | Same as `/skills`                                                     |
| `/skills`              | overlay already mounted   | reuse path: `set_filter("")` called, returns True, no remount         |
| `/skills`              | blocking modal at top     | `_open_skill_picker` returns False (LOW-5 pass 2: verified at `app.py:838,844` — focus-capturing modal at top or below the picker triggers the `return False` branch); `handle_tui_command` still returns True (command handled — no agent-forward) |
| `/Skills` (mixed case) | no overlay                | `_normalize_slash_key` lowercases head → `/skills` → same as base     |

### Tests (5)

- `test_slash_skills_opens_picker` — call `service.handle_tui_command("/skills")`; assert `_open_skill_picker` invoked once with `seed_filter=""` and `trigger_source="slash"`; assert return True
- `test_slash_skills_browse_opens_picker` — same as above but with `/skills browse`; same assertions
- `test_slash_skills_case_insensitive` — `/SKILLS` and `/Skills browse` both route through `_normalize_slash_key` and reach `_open_skill_picker`
- `test_slash_skills_no_agent_forward` — call returns True; assert the CLI agent-send pipeline (`app.cli`) receives zero submissions
- `test_slash_skills_blocked_by_modal_returns_true` (LOW-5 pass 2) — stub `app._open_skill_picker` to return False (simulating `app.py:838,844` blocking-modal path); assert `handle_tui_command("/skills")` still returns True (command handled, no agent-forward) and no flash is emitted

---

## WIRE-SKL-2 — `/skills search <query>` pre-fills filter

### Problem

The registered subcommand `search` (commands.py:242) is documented as "Search the catalogue for installable skills". The existing overlay already filters its candidate list by substring (`_filtered_candidates` at `skill_picker.py:186-193`), so search reduces to opening the picker with `seed_filter=query`. No branch exists today.

### Fix

Inside the `/skills` branch added in WIRE-SKL-1 (consuming the already-parsed `sub`/`rest`):

```python
if sub == "search":
    query = rest.strip()
    if not query:
        app._flash_hint("Usage: /skills search <query>", 2.0, level=_WARN)
        return True
    app._open_skill_picker(seed_filter=query, trigger_source="slash")
    return True
```

### Behavior table

| Input                    | Expected                                                                       |
|--------------------------|--------------------------------------------------------------------------------|
| `/skills search foo`     | `_open_skill_picker(seed_filter="foo", trigger_source="slash")`                |
| `/skills search foo bar` | `_open_skill_picker(seed_filter="foo bar", ...)` — args joined verbatim        |
| `/skills search` (empty) | flash hint "Usage: /skills search <query>" at WARN level; no overlay opened    |
| `/skills search   `      | empty after `strip()` → same as empty: flash hint, no mount                    |

### Tests (3)

- `test_slash_skills_search_pre_fills_filter` — `/skills search foo` triggers `_open_skill_picker(seed_filter="foo", trigger_source="slash")`
- `test_slash_skills_search_multi_word` — `/skills search auth flow` passes `"auth flow"` to seed_filter
- `test_slash_skills_search_empty_flashes_usage` — `/skills search` flashes "Usage: /skills search <query>" at WARN, returns True, `_open_skill_picker` NOT called

---

## WIRE-SKL-3 — `/skills inspect <name>` opens overlay focused on row

### Problem

Subcommand `inspect` (commands.py:244): "Show full SKILL.md metadata for a skill". The overlay's right-pane (`_refresh_detail` at `skill_picker.py:234`) already renders full metadata for the highlighted row. The slash variant needs to (a) open the overlay, (b) highlight the named candidate, (c) flash if not found.

### Fix

Inside the `/skills` branch added in WIRE-SKL-1, immediately after the `search` arm:

```python
if sub == "inspect":
    name = rest.strip()
    # MED-6: strip optional leading $ then re-check for empty (`$ ` → empty).
    if name.startswith("$"):
        name = name[1:].strip()
    if not name:
        app._flash_hint("Usage: /skills inspect <name>", 2.0, level=_WARN)
        return True
    app._open_skill_picker(seed_filter=name, trigger_source="slash", focus_name=name)
    return True
```

The `focus_name` kwarg (added in WIRE-SKL-1 step 1) triggers `_focus_named_row()` after the list rebuild. If the name is unknown, the overlay stays open with the seed filter applied so the user sees fuzzy matches; an inline flash names the miss.

### Behavior table

| Input                              | Picker state                | Expected                                                |
|------------------------------------|-----------------------------|---------------------------------------------------------|
| `/skills inspect foo` (exists)     | candidate `foo` loaded      | overlay opens; row `foo` highlighted; detail pane shows |
| `/skills inspect $foo`             | candidate `foo` loaded      | leading `$` stripped; same as above                     |
| `/skills inspect nope` (no match)  | no candidate with id `nope` | overlay opens with seed filter `nope`; flash "Skill not found: nope" |
| `/skills inspect` (empty)          | n/a                         | flash usage; no overlay                                 |

### Tests (4)

- `test_slash_skills_inspect_highlights_row` — overlay mounted with one candidate id=`foo`; `_focus_named_row` sets `option_list.highlighted` to the index of `foo`
- `test_slash_skills_inspect_strips_dollar_prefix` — `/skills inspect $foo` passes `focus_name="foo"` not `"$foo"`
- `test_slash_skills_inspect_unknown_flashes` — `_focus_named_row` with name not in option list calls `app._flash_hint` with `"Skill not found: nope"`; overlay stays mounted
- `test_slash_skills_inspect_empty_flashes_usage` — `/skills inspect` flashes "Usage: /skills inspect <name>" at WARN, returns True, no mount

---

## WIRE-SKL-4 — `/skills install <name>` triggers install + flash result

### Problem

Subcommand `install` (commands.py:245): "Install a skill from the catalogue". The CLI dispatcher `hermes_cli/skills_hub.py:432` (`do_install`) orchestrates fetch → quarantine → scan → install and is the same path `hermes skills install` already uses (LOW-1: the previous `tools/skills_hub.py:1341` cite pointed at HTML-scrape code, not install parsing — corrected). There is no TUI entry point today. Install is a long-running operation (network + filesystem) so it must run in a worker, not the event loop.

**HIGH-1 — failure detection.** `do_install` does NOT raise on routine failures (unfetchable identifier, blocked by scanner, already-installed without `--force`, URL with no resolvable name). It calls `c.print(...)` and `return None` on all those paths. The worker must therefore scan the captured console output for failure markers, not rely on exceptions alone. Markers observed in `hermes_cli/skills_hub.py:432-650` (verified pass 2 by direct read of that range):

- `"[bold red]Error:[/]"` — `Could not fetch '...'` (line 475)
- `"[bold red]Installation blocked:[/]"` — quarantine ValueError (line 562), scan policy reject (line 578), install_from_quarantine ValueError (line 629)
- `"[bold red]Cannot install from URL:[/]"` — URL with no resolvable name + `skip_confirm=True` (line 509)
- `"[bold red]Invalid --name:[/]"` — bad `name_override` (line 499; we don't pass one — defensive only)
- `"[yellow]Warning:[/] '<name>' is already installed at <path>"` paired with `"Use --force to reinstall."` (lines 550–552) — emits **no green sentinel and no red marker**; `do_install` returns None on the next line. MED-2 (pass 2): this path is otherwise indistinguishable from a network failure that prints nothing useful, so the worker must scan for `"already installed"` explicitly and surface it as a **success-with-warning** flash (`level=_WARN`, copy `"Skill {name} is already installed (use --force to reinstall)"`). Rationale: the user asked for an install and the on-disk end state matches their request; treating it as a hard failure would be misleading.
- `"[bold green]Installed:[/]"` — success sentinel (line 636)

Success is signalled by the presence of `[bold green]Installed:` in the captured buffer. Absence of the sentinel is then disambiguated in this fixed order:
1. `"already installed"` substring present → success-with-warning flash (MED-2).
2. Any `[bold red]<kind>:` marker present → failure flash with first matching line as detail.
3. Worker raised an exception (`crashed_exc is not None`) → failure flash with `str(exc)`.
4. Otherwise → failure flash with `"unknown error"`.

### Fix

**MED-4 — module-level imports.** Add at the top of `hermes_cli/tui/services/commands.py` alongside existing imports:

```python
import io
import re
from rich.console import Console as _RichConsole
from hermes_cli.tui.services._thread_utils import safe_call_from_thread
```

Inside the `/skills` branch added in WIRE-SKL-1, immediately after the `inspect` arm:

```python
if sub == "install":
    name = rest.strip()
    # MED-6: strip optional leading $ then re-check for empty.
    if name.startswith("$"):
        name = name[1:].strip()
    if not name:
        app._flash_hint("Usage: /skills install <name>", 2.0, level=_WARN)
        return True
    app._flash_hint(f"Installing skill: {name}…", 2.0)
    # HIGH-2: worker body is sync (no await); scheduled via run_worker with thread=True
    # and a callable (not a coroutine).
    # MED-4 (pass 2): `exclusive=True` on the `skills_install` group so
    # rapid repeated `/skills install foo` invocations don't race. Textual's
    # `run_worker(group=..., exclusive=True)` cancels any in-flight worker
    # in the same group before scheduling. Rationale: `do_install` writes to
    # the shared `HubLockFile` registry and the on-disk skills tree; concurrent
    # invocations could interleave quarantine cleanup with install_from_quarantine.
    # `HubLockFile` (skills_hub.py:547) is a *registry state* class, NOT a
    # process-wide install mutex — it cannot serialise two concurrent
    # `do_install` calls in the same process. The `exclusive=True` flag is the
    # only serialisation guarantee.
    app.run_worker(
        lambda: self._install_skill_worker(name),
        thread=True,
        group="skills_install",
        exclusive=True,
    )
    return True
# Unknown subcommand falls through to flash; no agent-forward.
app._flash_hint(f"Unknown /skills subcommand: {sub}", 2.0, level=_WARN)
return True
```

Add the worker as a new sync method on `CommandsService` (place after `handle_clear_tui`). Module-level imports above keep the body lean per MED-4. HIGH-2: sync `def` (not `async`); body has no `await`. HIGH-3: every event-loop-bound call uses `safe_call_from_thread(app, callable, ...)` per IL-CFT-1 (`tests/tui/test_invariants.py::TestILCFT1Gate`). HIGH-4: `_flash_hint` `level` is keyword-only — pass as `level=_WARN`. HIGH-1: success is detected by the `[bold green]Installed:` sentinel in the captured Rich buffer; absence of the sentinel ⇒ failure.

```python
# Module-level (next to other regex constants in commands.py):
_INSTALL_SUCCESS_MARKER = "[bold green]Installed:"
# MED-2 (pass 2): substring sentinel for the yellow "already installed" path.
# Matches the exact wording emitted at skills_hub.py:550.
_INSTALL_ALREADY_MARKER = "already installed"
# Capture the first red-marker line for failure detail.
_INSTALL_FAILURE_LINE_RE = re.compile(
    r"\[bold red\](?P<kind>Error|Installation blocked|Cannot install from URL|Invalid --name):"
)

def _install_skill_worker(self, name: str) -> None:
    """WIRE-SKL-4: install a skill via hermes_cli.skills_hub.do_install.

    Runs in a worker thread (network + filesystem). Captures Rich output
    into an in-memory buffer; success is signalled by a `[bold green]Installed:`
    sentinel in the buffer (do_install returns None on both success and routine
    failure — HIGH-1). Marshals a flash back onto the event loop via
    safe_call_from_thread (IL-CFT-1) and triggers a skill rescan on success.
    """
    app = self.app
    buf = io.StringIO()
    capture = _RichConsole(file=buf, record=True, force_terminal=False)
    crashed_exc: Exception | None = None
    try:
        from hermes_cli.skills_hub import do_install
        do_install(name, console=capture, skip_confirm=True)
    except ImportError:
        # il-ex-1-exempt: optional package surface; flash and exit
        safe_call_from_thread(
            app, app._flash_hint, "Install failed: skills hub unavailable",
            3.0, level=_WARN,
        )
        return
    except Exception as exc:
        _log.exception("WIRE-SKL-4: install worker crashed for %r", name)
        crashed_exc = exc

    output = buf.getvalue()
    success = (_INSTALL_SUCCESS_MARKER in output) and (crashed_exc is None)
    if success:
        safe_call_from_thread(
            app, app._flash_hint, f"Installed {name}", 3.0,
        )
        # Refresh the skill list so the picker picks up the new install.
        try:
            from agent.skill_commands import scan_skill_commands
            scan_skill_commands()
        except Exception:
            _log.warning("WIRE-SKL-4: post-install rescan failed", exc_info=True)
        return

    # MED-2 (pass 2): already-installed-without-force path. do_install emits a
    # yellow Warning with no green sentinel and no red marker, then returns.
    # Treat as success-with-warning, not a hard failure.
    if _INSTALL_ALREADY_MARKER in output and crashed_exc is None:
        safe_call_from_thread(
            app, app._flash_hint,
            f"Skill {name} is already installed (use --force to reinstall)",
            3.0, level=_WARN,
        )
        return

    # Failure path: prefer first red-marker line, then first non-empty,
    # then exception text.
    detail = ""
    for line in output.splitlines():
        if _INSTALL_FAILURE_LINE_RE.search(line):
            # Strip Rich markup for the flash.
            detail = re.sub(r"\[/?[^\]]*\]", "", line).strip()
            break
    if not detail:
        detail = next((ln.strip() for ln in output.splitlines() if ln.strip()), "")
    if not detail and crashed_exc is not None:
        detail = str(crashed_exc)
    if not detail:
        detail = "unknown error"
    safe_call_from_thread(
        app, app._flash_hint, f"Install failed: {detail}", 3.0, level=_WARN,
    )
```

**Open Question A — RESOLVED (2026-05-20):** Delegate to `hermes_cli.skills_hub.do_install(identifier, console=..., skip_confirm=True)` at `hermes_cli/skills_hub.py:432`. That function already wraps fetch + quarantine + scan + install via `tools.skills_hub`/`tools.skills_guard`, prints status to its `console=` arg, and (HIGH-1) returns `None` on routine failures — the worker therefore scans the captured buffer for `[bold green]Installed:` / `[bold red]…:` markers rather than relying on exception flow. No new wrapper in `tools/skills_hub.py` is required. Rationale: Rule 2 (simplicity) + Rule 3 (no production-code surface change outside the TUI layer).

**MED-2 — `cli_only=True` registry note.** The registered `/skills` command in `hermes_cli/commands.py:239` carries `cli_only=True` despite this spec adding TUI handling. The flag governs *help/discovery* surfacing in command palettes, not whether `handle_tui_command` may dispatch the line; the TUI path will work regardless. Out of scope for this spec — flag for a follow-up to flip to `cli_only=False` once the TUI surface is verified in user hands.

### Behavior table

| Input                       | Network result        | Expected                                                       |
|-----------------------------|-----------------------|----------------------------------------------------------------|
| `/skills install foo`       | success               | flash "Installing skill: foo…" then success message at default |
| `/skills install foo`       | failure (not found)   | flash failure message at WARN                                  |
| `/skills install foo`       | already installed     | MED-2 (pass 2): flash `"Skill foo is already installed (use --force to reinstall)"` at WARN. No green sentinel, no red marker — `"already installed"` substring is the only signal. Treated as success-with-warning (on-disk end state matches user request). |
| `/skills install foo`       | worker raises         | flash "Install failed: <exc>" at WARN; log via `_log.exception` |
| `/skills install $foo`      | n/a                   | leading `$` stripped before lookup (LOW-6 pass 2: covered by `test_slash_skills_install_strips_dollar_prefix`) |
| `/skills install` (empty)   | n/a                   | flash usage; no worker scheduled                               |
| `/skills install ` + `$`    | n/a                   | LOW-6 pass 2: `$` stripped, then `.strip()` re-checks empty → usage flash |
| two rapid `/skills install foo` calls | n/a       | MED-4 (pass 2): second invocation cancels first via `exclusive=True` on group `skills_install`; only the second worker reaches the `do_install` call |

### Tests (8)

MED-5 (pass 2): all install-worker tests use this explicit fake `do_install` body (parametrised on the line printed). The kwarg contract is: positional `identifier`, keyword-only `console=...`, keyword `skip_confirm=True`. The fake writes the parametrised line into the buffer via `console.print` and returns `None`:

```python
def _make_fake_do_install(line_to_print: str, raises: Exception | None = None):
    def fake(identifier, *, console=None, skip_confirm=False, **_kw):
        if raises is not None:
            raise raises
        assert console is not None, "worker must pass a console=..."
        assert skip_confirm is True, "TUI install must be non-interactive"
        console.print(line_to_print)  # writes into the StringIO via Rich
        return None
    return fake
```

Tests then monkeypatch `hermes_cli.skills_hub.do_install` with `_make_fake_do_install(...)` and invoke `service._install_skill_worker("foo")` directly (synchronous; bypasses `run_worker` scheduling). `safe_call_from_thread` is monkeypatched to a synchronous recorder so flash calls are observable.

- `test_slash_skills_install_schedules_worker` — `/skills install foo` calls `app.run_worker` once with `group="skills_install"`, `thread=True`, `exclusive=True` (MED-4); flash "Installing skill: foo…" emitted
- `test_slash_skills_install_empty_flashes_usage` — `/skills install` flashes usage at WARN, returns True, no worker
- `test_slash_skills_install_strips_dollar_prefix` (LOW-6 pass 2) — `/skills install $foo` invokes the worker with `name="foo"` (not `"$foo"`); `/skills install $` flashes usage and does NOT schedule the worker (`$` strips to empty after re-`.strip()`)
- `test_slash_skills_install_failure_flashes_warn` — fake prints `"[bold red]Error:[/] Could not fetch 'foo'"`. Assert recorder captures one call: `(app._flash_hint, <str containing "Install failed: Error: Could not fetch 'foo'">, 3.0)` with kwargs `{"level": _WARN}`.
- `test_slash_skills_install_success_flashes_default` — fake prints `"[bold green]Installed:[/] foo"`. Assert success flash `f"Installed foo"` (3.0, no `level=` kwarg) and that `scan_skill_commands` was called.
- `test_slash_skills_install_already_installed_flashes_warn` (MED-2 pass 2) — fake prints `"[yellow]Warning:[/] 'foo' is already installed at /tmp/foo"` (no green sentinel, no red marker). Assert recorder captures `(app._flash_hint, "Skill foo is already installed (use --force to reinstall)", 3.0)` with kwargs `{"level": _WARN}`. Assert `scan_skill_commands` NOT called (no install occurred).
- `test_slash_skills_install_case_insensitive` — `/skills INSTALL foo` reaches the install branch (MED-1); `rest="foo"` (lowercase only happens on `parts[1]`).
- `test_slash_skills_install_exclusive_worker_group` (MED-4 pass 2) — call `service.handle_tui_command("/skills install foo")` twice in a row; assert both `app.run_worker` calls used `group="skills_install"` and `exclusive=True`. Stub `run_worker` to a recorder (not a real worker manager); the assertion is on call args, not on cancellation behaviour (which is Textual's contract, not ours to re-verify).

---

## Implementation order

1. **WIRE-SKL-1 first** — extends overlay signature (`focus_name`, widened `trigger_source` Literal) and adds the base `/skills` + `/skills browse` branch. WIRE-SKL-3 depends on `focus_name`.
2. **WIRE-SKL-2** — adds `/skills search` branch. Independent of 3 and 4.
3. **WIRE-SKL-3** — adds `/skills inspect` branch. Depends on WIRE-SKL-1 step 1 (`focus_name` kwarg + `_focus_named_row`).
4. **WIRE-SKL-4 last** — install worker. Open Question A resolved: import `do_install` from `hermes_cli.skills_hub`. Independent of 2 and 3.

Place a single `/skills` branch in `handle_tui_command` right after the `/tools` branch (~line 121). Inside that branch, parse `stripped` once into `sub` and `rest` (MED-1: lowercased subcommand token), then dispatch in this order: `browse` / empty (open picker), `search` (seed filter), `inspect` (focus row), `install` (worker), unknown (warn flash). LOW-5: there is exactly one parse and one ordered chain — no separate "worked example" elsewhere in the spec disagrees.

---

## Test file layout

```python
# tests/tui/test_tui_wire_skills_slash_entry.py

class TestWireSkl1Base:           # 5 tests — /skills, /skills browse, case, no-forward, blocked-modal
    ...
class TestWireSkl2Search:         # 3 tests — query, multi-word, empty
    ...
class TestWireSkl3Inspect:        # 4 tests — highlight, $-strip, unknown-flash, empty
    ...
class TestWireSkl4Install:        # 8 tests — schedule, empty, $-strip, failure, success, already-installed, case, exclusive-group
    ...
# Total: 20 tests
```

All tests stub `app` as `types.SimpleNamespace` with `_open_skill_picker`, `_flash_hint`, `run_worker`, `ctx`, and a `cli` namespace as needed. LOW-3: `parse_slash_command` itself has no app dependency, but the dispatch wrapper reads `app.ctx` / `app.cli`; the stub must populate both. No full app runs — the dispatch path in `handle_tui_command` is pure dispatch with no DOM dependency. The `_focus_named_row` test mounts only the overlay in a minimal Textual `App` harness (or stubs `OptionList` directly via SimpleNamespace with `option_count`, `get_option_at_index`, `highlighted` attrs). Install-worker tests monkeypatch `hermes_cli.tui.services._thread_utils.safe_call_from_thread` to a synchronous recorder so HIGH-3's marshalling is observable in-test. LOW-2: `_WARN` must be imported at module top in `commands.py` (already is — verify in patch); worker references it via lexical scope, not parameter. LOW-4: `_log` already exists at module top — no new logger required.

---

## Review responses (pass 1)

| Issue   | Resolution |
|---------|------------|
| HIGH-1  | Worker scans captured Rich buffer for `[bold green]Installed:` (success) and `[bold red]<kind>:` markers (failure); `do_install`'s `return None` no longer misread as success. Test rewritten to monkeypatch `do_install` (not a non-existent `install_skill_by_name`). |
| HIGH-2  | Worker is now sync `def _install_skill_worker`; scheduled via `app.run_worker(lambda: ...)` with `thread=True`. No `await` in body. |
| HIGH-3  | All event-loop-bound flashes go through `safe_call_from_thread(app, app._flash_hint, ...)` per `tests/tui/test_invariants.py::TestILCFT1Gate`. No bare `app.call_from_thread` survives. |
| HIGH-4  | `_flash_hint` `level` is keyword-only (`app.py:2580-2588`); spec now passes `level=_WARN` keyword form at every call site. |
| MED-1   | Single parse with `parts = stripped.split(None, 2)`; `sub = parts[1].lower()` makes `/skills BROWSE`, `/SKILLS INSTALL foo` etc. route correctly. |
| MED-2   | Documented: `cli_only=True` governs palette discovery, not dispatch; flagged for follow-up to flip post-verification. |
| MED-3   | `trigger_source` Literal widened to `Literal["prefix", "banner", "chord", "slash"]` (closes existing `services/keys.py:126` drift + adds `"slash"` in one edit). |
| MED-4   | `import io`, `import re`, `from rich.console import Console as _RichConsole`, and the `safe_call_from_thread` import moved to module top. |
| MED-5   | `_focus_named_row` guards `getattr(self, "app", None)` before flashing; no-op if overlay unmounted. |
| MED-6   | `inspect` and `install` strip leading `$`, then re-`.strip()`, then re-check empty (`$ ` → empty → usage flash). |
| LOW-1   | Narrative cite corrected from `tools/skills_hub.py:1341` (HTML-scrape) to `hermes_cli/skills_hub.py:432` (`do_install` CLI dispatcher). |
| LOW-2   | Documented: `_WARN` already at module top in `commands.py`; worker uses lexical scope. |
| LOW-3   | Test-stub coverage note added: stub `app.ctx` and `app.cli` namespaces in addition to flash/picker/worker attrs. |
| LOW-4   | Acknowledged: `_log` already at module top — no change needed. |
| LOW-5   | Single parse + single ordered chain (browse/empty → search → inspect → install → unknown). No competing "worked example"; hedge removed. |
| LOW-6   | Test count: 14 → 16 (+`test_slash_skills_install_success_flashes_default`, +`test_slash_skills_install_case_insensitive`). Header + layout updated. |

---

## Review responses (pass 2)

| Issue   | Resolution |
|---------|------------|
| MED-1   | Narrative clarified in WIRE-SKL-1 Step 3: `_normalize_slash_key` lowercases **only the slash-prefixed head token** (the `/skills` itself). The dispatch additionally lowercases `parts[1]` (the subcommand). `parts[2]` (search queries, skill names) is left case-preserved — so `/skills search Auth` filters by `"Auth"`, not `"auth"`. Added a comment beside the `rest = parts[2] if ...` line documenting this. |
| MED-2   | Verified `hermes_cli/skills_hub.py:432-650` by direct read. Confirmed `do_install` "already installed without --force" path emits `[yellow]Warning:[/] '<name>' is already installed at <path>` + `Use --force to reinstall.` and returns None — no green sentinel, no red marker. The `[bold red]` failure regex does NOT catch this path. Spec now adds an explicit `_INSTALL_ALREADY_MARKER = "already installed"` substring check in the worker, runs **before** the red-marker scan, and surfaces a WARN-level flash `"Skill {name} is already installed (use --force to reinstall)"`. Treated as success-with-warning (no `scan_skill_commands` call — nothing changed on disk). Failure-detection clause rewritten with a numbered disambiguation order. |
| MED-3   | Added behaviour-table row in WIRE-SKL-4 for the "already installed" case. Explicitly chose success-with-warning over failure-with-message (rationale: on-disk end state matches user request). |
| MED-4   | Chose `exclusive=True` on `@run_worker(group="skills_install", ...)`. Confirmed by reading `hermes_cli/skills_hub.py:445-548` that `HubLockFile` is a *registry-state* class (it tracks installed names via `lock.get_installed`, `lock.list_installed`); it is NOT a process-wide install mutex around `do_install`. Two concurrent `do_install` calls in the same process could interleave quarantine cleanup with `install_from_quarantine`. `exclusive=True` is the only serialisation guarantee available — added comment in spec citing both the rationale and the `HubLockFile` non-guarantee. New test `test_slash_skills_install_exclusive_worker_group` pins the kwarg. |
| MED-5   | Added explicit `_make_fake_do_install(line_to_print, raises=None)` factory in the Tests (8) preamble. The fake asserts `console is not None` and `skip_confirm is True`, then writes the parametrised line into the captured `StringIO` via `console.print` and returns `None`. The `console=` kwarg contract is now unambiguous in-test. |
| LOW-5   | Verified `_open_skill_picker` at `app.py:805-860` (lines 838 and 844 are the two `return False` paths — focus-capturing modal below the picker or at the top of the stack). Added behaviour-table cell citing both line numbers and added explicit test `test_slash_skills_blocked_by_modal_returns_true` to pin the contract that `handle_tui_command` still returns True (no agent-forward) when `_open_skill_picker` returns False. |
| LOW-6   | Verified the `inspect`/`install` `$`-strip + re-`strip` + re-empty-check is still in the spec body (WIRE-SKL-3 fix block and WIRE-SKL-4 fix block). Added explicit test `test_slash_skills_install_strips_dollar_prefix` covering both `$foo` (strips to `"foo"`) and `$` alone (strips to empty → usage flash, no worker). |
