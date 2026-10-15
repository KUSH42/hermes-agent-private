# Composer — Queue by default, Ctrl+Enter send-now Spec

**Status:** APPROVED
**Implementation:** IMPLEMENTED 2026-10-13 (`5de43496152`, `a5e7bb3d843`)
**Acceptance:** partial: 8 tests pass; live-terminal delivery unverified
**Review:** 16 passes, not converged; approved by the user 2026-10-13 (Status field)
**Date:** 2026-10-12
**Branch base:** `feat/textual-migration`
**Addresses:** user direction 2026-10-12 on the intended behavior while an agent runs (Enter queues; one shortcut sends now and interrupts)
**Depends on:** `~/.hermes/2026-10-12-composer-locked-interrupt-text-spec.md` (part 1; implemented 2026-10-12; bumped `docs/composer-concept.md` to v1.7 and added drift §19)
**Related (not reviewed):** `~/.hermes/tui-queue-btw-fix-spec.md` (dated 2026-04-21, listed in `docs/spec-catalog.md` as MISSING HEADER; touches `/queue` and `/btw`). This spec takes precedence for the `agent_running` branch of `dispatch_input_submitted`; before approval the user must triage the older spec: decide to supersede or delete it, and record the result in `HANDOVER.md` (open item, owner: user).
**Test file:** `tests/tui/test_composer_queue_send_now.py`
**Estimated tests:** 6 functions (8 collected: two are parametrized over both keys)

---

## Summary

The user (2026-10-12) stated the intended behavior while an agent runs:

- Enter queues the message.
- One chosen shortcut sends the message at once and interrupts the current agent turn.

Current code differs. In `dispatch_input_submitted` (`services/keys.py:709-723`) Enter while an agent runs already interrupts the agent (`_interrupt_source = "resubmit"`) and then queues the message. Only `/queue` and `/btw` queue without an interrupt.

This spec has two parts:

1. **QSN-1** — Enter queues without interrupt while an agent runs (except `/steer`).
2. **QSN-2** — new key **Ctrl+Enter** (fallback **Ctrl+S**) sends now: it interrupts a running agent and queues the message. When no agent runs, it submits like Enter (with the exceptions in QSN-2 step 3).

Key choice: the user chose **Ctrl+Enter** (2026-10-12) and approved **Ctrl+S** as a fallback in the same turn. Neither key is bound in `hermes_cli/tui/` today (grep finds no `ctrl+enter` or `ctrl+s` binding). The classic prompt_toolkit CLI uses Ctrl+Enter as a newline alias (`pt_input_extras.install_ctrl_enter_alias`, `hermes_cli/pt_input_extras.py:54`); this spec does not change the classic CLI. Textual 8.2.8 enables the kitty keyboard protocol flags (`venv/lib/python3.11/site-packages/textual/drivers/linux_driver.py:285-292`). Ctrl+Enter is reported as `ctrl+enter` only where the terminal supports the protocol (inferred; `textual/_xterm_parser.py:372-406` builds the key name at runtime from modifier tokens, so the literal `ctrl+enter` is not in the package; the Pilot test is the check). In other terminals Ctrl+Enter arrives as plain Enter (it queues) or as `ctrl+j` (it opens the session list, `app.py:282`). The hint therefore names both keys. Ctrl+S is a plain control character. On Linux it reaches Textual because the driver clears `IXON` and `IXOFF` (`linux_driver.py:343-351`, "Don't capture Ctrl-S and Ctrl-Q"); other drivers were not checked. Live delivery in the user's terminal is unverified.

Rejected: Alt+Enter (legacy terminals send `ESC CR`, which Textual 8.2.8 appears to reduce to plain `enter` (read from `_xterm_parser.py`; not confirmed by a test); it needs the same kitty support as Ctrl+Enter, so it adds no coverage), Ctrl+J (already `open_sessions`, `app.py:282`), Ctrl+C (kept for copy, bash kill, and clear).

Concept doc in play: `docs/composer-concept.md` (v1.7 after part 1). This spec bumps it to v1.8. `docs/concept.md` (tool call system) is not touched.

---

## QSN-1 — Enter queues while an agent runs

### Problem

`hermes_cli/tui/services/keys.py:709-723`:

```python
if self.app.agent_running and text:
    _cmd = text.lstrip("/").split()[0].lower() if text.startswith("/") else ""
    if _cmd in ("queue", "btw"):
        if hasattr(self.app.cli, "_pending_input"):
            self.app.cli._pending_input.put(payload)
        return
    try:
        self.app.query_one(ThinkingWidget).activate()
    ...
    if hasattr(self.app.cli, "agent") and self.app.cli.agent:
        self.app._interrupt_source = "resubmit"
        self.app.cli.agent.interrupt()
    if hasattr(self.app.cli, "_pending_input"):
        self.app.cli._pending_input.put(payload)
    return
```

Plain Enter interrupts the running agent. The intended default is to queue.

### Fix

1. Add a field `interrupt: bool = False` to `HermesInput.Submitted` (`input/widget.py:136-141`; the only source constructor call is `widget.py:1043`). The signature is `Submitted(value: str, interrupt: bool = False)`: `tests/tui/test_turn_lifecycle.py` builds `HermesInput.Submitted(value="hi")`.
2. In `dispatch_input_submitted`, replace the branch above:
   - If `agent_running` and `text` and `getattr(event, "interrupt", False) is not True` and `_cmd != "steer"` (see the two notes below): put `payload` on `cli._pending_input` (when the attribute exists), and return. If the attribute exists and `text` does not start with `/`, first call `self.app._flash_hint("Queued — Ctrl+Enter or Ctrl+S to send now", 2.0)`. Do not activate `ThinkingWidget`. Do not call `agent.interrupt()`.
   - Note on `_cmd`: it is the existing expression `text.lstrip("/").split()[0].lower() if text.startswith("/") else ""` (`keys.py:710`). The same variable feeds both branch conditions, so `/STEER x` counts as steer. There is no alias lookup.
   - Note on `is not True`: existing tests build `SimpleNamespace(value=...)` or `MagicMock` events; `is not True` keeps a truthy `MagicMock` attribute on the queue path.
   - Text that does not start with `/` takes the hint path, including `$skill` text.
   - Slash commands keep the acknowledgment that `handle_tui_command` already flashed (`Queued for next turn` for `/queue` and `/q`, `Backgrounding prompt…` for `/background`, `/bg`, `/btw`; `commands.py:519-534` and the WIRE-1C-BG block); the queue path does not overwrite it, which is why the new hint is limited to non-slash text. A bare `/queue` flashes its usage text, then queues the literal `/queue`; the old code did the same. `/q`, `/background`, and `/bg` previously interrupted (the old tuple was `("queue", "btw")`); now they queue. The `Backgrounding prompt…` acknowledgment is then misleading (already true for `/btw` before this change; new for `/background` and `/bg`): `process_loop` is blocked in `chat()` for the whole turn (`cli.py:17249`), so nothing runs until the turn ends. This is accepted; record it in `HANDOVER.md`.
   - The `/queue` and `/btw` special case is now the same path. Delete it. Do not keep two copies of the queue logic.
3. Do not change the `!cmd` branch (`keys.py:632-645`): a bash command while an agent runs is still rejected with `Agent running — finish or interrupt first`.
4. Do not change slash-command, skill, or `handle_tui_command` handling above the branch.
   Programmatic callers of `action_submit()` (`overlays/skill_picker.py:409`, `overlays/config.py:958` and `:1050`, `services/commands.py:2092`) post `Submitted` through `_submit(False)`. They follow Enter: while an agent runs they queue (before, they interrupted then queued). The queue hint also shows for them when their text does not start with `/`. This is accepted; record it in `HANDOVER.md`.
5. Setting `display.busy_input_mode` (`cli.py:2995-3004`, `interrupt` default, `queue`, `steer`; `hermes_cli/tips.py:112`) applies to the classic CLI only. The TUI never read it (no match in `hermes_cli/tui`), and this spec does not make it read the setting. The TUI default becomes queue. Record this cross-surface difference in `HANDOVER.md`.
6. `/steer` keeps the old path. `handle_tui_command` does not consume it: it flashes `Steering queued — will inject after next tool call` and returns `False` (`services/commands.py:512-518`), so it reaches this branch. Today it interrupts the agent and then queues; that behavior stays unchanged for `/steer`, including a bare `/steer` with no argument (the usage flash shows, then the agent is interrupted and the literal `/steer` is queued; accepted) (the queue-path condition above excludes it, so it takes the send-now path). Whether steer injection works at all in the TUI is out of scope; `cli.py` says `/steer` must bypass `_pending_input` while a turn runs (docstring of `_should_handle_steer_command_inline`, `cli.py:9645`). Record this in `HANDOVER.md`. Every other non-bash message typed while an agent runs queues on Enter (before, only `/queue` and `/btw` queued; all others interrupted). Other forward-to-agent commands (`/personality`, `/busy`, topic) now queue too. A slash command or `$skill` that reaches this branch and must interrupt mid-run needs Ctrl+Enter or Ctrl+S. Send-now applies only to text that reaches the `agent_running` branch: a command that `handle_tui_command` consumes (for example `/help`) or an invalid slash command returns earlier and neither interrupts nor queues. Sent with Ctrl+Enter or Ctrl+S, the literal text (for example `/queue x`) is queued after the interrupt, like any message. This is accepted.
7. Update the docstring of `dispatch_input_submitted` (`keys.py:610-614`): it must say that Enter queues while an agent runs and that a send-now submit interrupts first. Also update the comment at `app.py:1792` (`submit to interrupt + send new message`): it must say that Enter queues and Ctrl+Enter or Ctrl+S sends now.
8. Unverified and accepted: the queue branch skips `ThinkingWidget.activate()` and `cli._reset_turn_state()` (`keys.py:728-740`, idle path only). Whether `process_loop` or `chat()` does the equivalent for a dequeued message was not traced. The old `/queue` path had the same gap. Record it in `HANDOVER.md`.

Queue order: send-now interrupts the agent and then puts the payload at the tail of the FIFO `_pending_input`. Messages already queued run first, so send-now is "now" only for the interrupt, not for ordering. This is accepted; moving the payload to the head (or using the `_interrupt_queue` path, `cli.py:15104-15122`) is out of scope. Decided by the user 2026-10-13: keep this FIFO order.

Decided by the user 2026-10-13: Enter on `/steer <text>` keeps interrupting, then queues (QSN-1 step 6).

`cli._pending_input` is consumed by `process_loop` (`cli.py:17249-17254`), which is blocked inside `chat()` for the duration of a turn (see the docstring of `_should_handle_steer_command_inline`, `cli.py:9645`). `/queue` already relied on the same behavior.

---

## QSN-2 — Ctrl+Enter (or Ctrl+S) sends now

### Fix

1. In `HermesInput.BINDINGS` (`input/widget.py:106-115`) add two bindings to the same action: `Binding("ctrl+enter", "submit_now", "", show=False, priority=True)` and `Binding("ctrl+s", "submit_now", "", show=False, priority=True)`.
2. Add `action_submit_now`. It runs the same steps as `action_submit` (`widget.py:1034-1055`) but posts `Submitted(text, interrupt=True)`. Share the body through one private method `_submit(interrupt: bool)`; `action_submit` calls `_submit(False)`. Do not copy the body.
3. Send-now submits the text as typed. With a completion overlay open on a partial slash command (for example `/mod`), the partial text is submitted, `_is_known_slash_command` rejects it, and the input is cleared with an error flash, as for Enter on unknown text; this is accepted. It does not accept a highlighted completion (Enter does that). A dropped file path is not detected on this path (the drop check lives in `_on_key` for plain Enter, `widget.py:741-756`): the raw path text is sent. This is accepted; drop a file, then press Enter. `HermesInput._on_key` handles only `key == "enter"` (`widget.py:738`); `ctrl+enter` is a different key string and reaches the binding. Both bindings use `priority=True`, so Textual runs them before `_on_key` and before `TextArea` key handling; the control character of `ctrl+s` is not inserted into the text. Whether the app-level key dispatch runs before bindings was not traced (no app binding for `ctrl+s` or `ctrl+enter` exists); `test_send_now_keys_reach_submit_now` is the proof.
4. If the composer is disabled or the text is empty, send-now does nothing (same guard as `action_submit`).
5. In `dispatch_input_submitted`, when `agent_running` and `text` and (`getattr(event, "interrupt", False) is True` or `_cmd == "steer"`): activate `ThinkingWidget` (best effort, `NoMatches` swallowed with the existing comment), set `self.app._interrupt_source = "resubmit"`, call `cli.agent.interrupt()` when `cli.agent` is set, then put `payload` on `cli._pending_input`. This is the non-queue path of the old branch, moved unchanged. `/queue` and `/btw` sent with a send-now key now interrupt (the old code never interrupted for them); no existing test pins the old behavior.
6. When no agent runs, `interrupt` has no effect; the message follows the normal path.
7. When the text starts with `!`, the bash branch runs first and still rejects while an agent runs. Send-now does not bypass it.

### Behavior table

| State | Key | Result |
|---|---|---|
| Agent running, composer unlocked | Enter | Message queued; agent not interrupted; hint `Queued — Ctrl+Enter or Ctrl+S to send now` for non-slash text (slash commands keep their own acknowledgment) |
| Agent running, composer unlocked | Enter on `/steer <text>` or bare `/steer` | Agent interrupted (`_interrupt_source = "resubmit"`), message queued: the old path, kept on purpose (QSN-1 step 6); the one exception to "Enter queues" |
| Agent running, composer unlocked | Ctrl+Enter or Ctrl+S | Agent interrupted (`_interrupt_source = "resubmit"`), message queued; only for text that reaches the `agent_running` branch (a TUI-consumed command such as `/help` does neither) |
| Agent running | Esc | Interrupts the agent without sending (unchanged; `keys.py:335-337`) |
| Agent running | Ctrl+Shift+C | Interrupts; second press within 2.0 s exits (unchanged) |
| Agent running | Ctrl+C | No effect, unless text is selected, a bash command runs, or the interrupt overlay is visible (unchanged) |
| No agent running | Enter | Normal submit |
| No agent running | Ctrl+Enter or Ctrl+S | Like Enter, except: no file-drop detection and no acceptance of a highlighted completion |
| Composer not focused (for example after a click on the output pane) | Ctrl+Enter or Ctrl+S | No effect (the bindings live on `HermesInput`); accepted |
| Composer LOCKED (undo prompt or browse mode) | Ctrl+Enter or Ctrl+S | Ignored by the `disabled` guard in `action_submit_now`; whether locking drops focus (so the binding never fires) is not traced |
| Interrupt, approval, or clarify overlay visible | Enter, Ctrl+Enter, Ctrl+S | The overlay holds focus (`HermesInput.on_focus` blurs the input while a focus-capturing modal is visible, `widget.py:119-131`), so the send-now keys have no effect; the overlay hint `Tab · Enter confirm · Esc dismiss` wins (unchanged). Not traced live |

---

## Acceptance criteria

If a send-now key works only by direct `action_submit_now()` call in Pilot, that key still counts as passing; its binding is then marked unverified (test docstring, report, `HANDOVER.md`).

- Precondition: `agent_running=True`, a stub agent, composer unlocked, text `hello`. Action: submit with `interrupt=False`. Result: `cli._pending_input` holds `hello`; `agent.interrupt` is not called; `_flash_hint` is called with `"Queued — Ctrl+Enter or Ctrl+S to send now"` and `2.0`. Fail otherwise. Verification: `test_enter_while_agent_running_queues_without_interrupt`.
- Same precondition. Action: submit with `interrupt=True`. Result: `agent.interrupt` called once; `_interrupt_source == "resubmit"`; `_pending_input` holds `hello`. Verification: `test_submit_now_while_agent_running_interrupts_and_queues`.
- Precondition: no agent running. Action: submit with `interrupt=True`. Result: `agent.interrupt` is not called; the normal path runs. Verification: `test_submit_now_when_idle_does_not_interrupt`.
- Precondition: `HermesInput` mounted, text typed, `agent_running=True`. Action: press `ctrl+enter`, then repeat with `ctrl+s`. Result: in each case the message reaches `_pending_input` and `agent.interrupt` is called. Verification: `test_send_now_keys_reach_submit_now` (Pilot).
- Precondition: composer locked (`_set_input_locked(True)`), text present. Action: call `action_submit_now()` directly (this proves the `disabled` guard); also press `ctrl+enter` and `ctrl+s` (these may pass only because a disabled widget never gets the key). Result: `cli._pending_input` stays empty and `agent.interrupt` is not called. Verification: `test_send_now_keys_ignored_when_locked`.
- Precondition: same as the first criterion, text `/steer x`. Action: submit with `interrupt=False`. Result: `agent.interrupt` called once; `_pending_input` holds `/steer x`. Verification: `test_slash_enter_while_agent_running_steer_interrupts_queue_does_not`.
- Precondition: same, text `/queue x` (two events, two stubs, one test function with the `/steer x` row). Action: submit with `interrupt=False`. Result: `agent.interrupt` not called; `_pending_input` holds `/queue x`; `_flash_hint` not called with the `Queued —` text. Verification: `test_slash_enter_while_agent_running_steer_interrupts_queue_does_not` (second assertion). It pins only the suppression of the new hint; the `handle_tui_command` acknowledgments are out of its coverage.
- Not verified (not a testable criterion): live-terminal acceptance (Ctrl+Enter and Ctrl+S delivery in the user's terminal, kitty-protocol support, queue consumption order) is unverified.

---

## Tests

Seven acceptance criteria map to six test functions: the `/steer x` and `/queue x` criteria share one test.

New file `tests/tui/test_composer_queue_send_now.py`. Each test name states why the behavior matters.

- `test_enter_while_agent_running_queues_without_interrupt` — users must not lose the running turn by pressing Enter. Call `KeyDispatchService.dispatch_input_submitted` with a stub app from the shared factory. The event is `SimpleNamespace(value="hello", interrupt=False)`; the test asserts `_flash_hint` was called with `"Queued — Ctrl+Enter or Ctrl+S to send now"` and `2.0`.

  All four dispatch tests share one factory `_make_dispatch_app`. It imports and wraps `_make_keys_svc` (`from tests.tui.test_composer_assist_write_site import _make_keys_svc`, defined at `tests/tui/test_composer_assist_write_site.py:29`; the copy in `test_bash_passthrough.py:107` is not used; the helper's stale `NoMatches` docstring is out of scope and stays unchanged). Do not copy the helper body. The helper sets `agent_running`, `_svc_bash`, and `handle_tui_command` (returns `False`). Its docstring says `query_one` raises `NoMatches`; that is stale: `query_one` is a plain `MagicMock` method and returns a `MagicMock`. An unset `MagicMock` attribute is truthy, so the factory must set explicitly every attribute the dispatch reads:
  - `permit_input` returns `True`; `attached_images` is `[]`; `agent_running` is set per test.
  - `cli.agent` is a `MagicMock`; `cli._pending_input` is a `queue.Queue`; `cli._postamble_pending = False`; `_flash_hint` is a `MagicMock`.
  - The object that `query_one` returns sets `_slash_commands` to a list with the slash-prefixed entries `"/steer"` and `"/queue"` and sets `_slash_subcommands = {}`. Reason: `_is_known_slash_command` (`keys.py:26`, called at `:666`) looks up the first word with its slash (see `tests/tui/test_slash_completion_regression.py:290`); a bare `MagicMock` input judges every slash command unknown, and the dispatch returns before the agent branch.
- `test_submit_now_while_agent_running_interrupts_and_queues` — same stub with `interrupt=True`; asserts the interrupt, `_interrupt_source`, and the queued payload.
- `test_slash_enter_while_agent_running_steer_interrupts_queue_does_not` — pins the old `/steer` behavior (interrupt, then queue), kept on purpose; whether steer injection works in the TUI is not verified (QSN-1 step 6). Build a fresh stub from the factory for each event (never reuse `agent.interrupt` or `_pending_input` across the two). First event `SimpleNamespace(value="/steer x", interrupt=False)`: assert `agent.interrupt` is called once and the payload is queued. Second event `value="/queue x"` on its own stub: assert no interrupt and that `_flash_hint` is not called with the `Queued —` text.
- `test_submit_now_when_idle_does_not_interrupt` — `agent_running=False`, `interrupt=True`; send-now must behave like Enter (except drop detection and completion accept) when nothing runs. Assertions: `_pending_input` holds the payload, `_flash_hint` is not called with the `Queued` text, `agent.interrupt` is not called, and `cli._reset_turn_state` is called once. Extra stub attribute: `cli._reset_turn_state` a `MagicMock`.
- `test_send_now_keys_reach_submit_now` — Pilot (parametrized over `ctrl+enter` and `ctrl+s`) with `HermesApp` and the `_app_with_agent` pattern of `tests/tui/test_interrupt.py:20-27`, plus `cli._pending_input = queue.Queue()` (a `MagicMock` queue cannot be checked for emptiness). Set the text with `inp.load_text(...)` on the focused `HermesInput`, set `agent_running`, focus the `HermesInput` (`app.set_focus`), press each key with `pilot.press`, then `await pilot.pause()` before any assertion (`simulate_key` only posts a message); the binding must reach the action in a real app. `App._press_keys` builds `events.Key(key, char)` for any key string, so `pilot.press("ctrl+enter")` is expected to work. Before writing the test, run it once to confirm that. If it does not work for a key, write the test for that key with `pilot.app.simulate_key(key)`. If that also does not work, call `action_submit_now()` directly for that key, assert the same result, and also assert that `HermesInput.BINDINGS` maps the key to `submit_now`, so a typo in the binding still fails. Fix the form at write time; do not add a runtime `try/except` fallback. A key tested by a direct call has an unverified binding: say so in the test docstring and list it in the report and in `HANDOVER.md`. If a binding fails in Pilot, it stays on `HermesInput` and is recorded as unverified; do not move it to the app in this spec. Do not use `skip` or `xfail`. The test must not weaken the assertion.
- `test_send_now_keys_ignored_when_locked` — Pilot (parametrized over both keys); `cli._pending_input = queue.Queue()`, `_set_input_locked(True)`, text present, `agent_running=True`; press each key using the same form chosen for `test_send_now_keys_reach_submit_now` (including `await pilot.pause()` after the key). Observable: `cli._pending_input` stays empty and `cli.agent.interrupt` is not called. The Pilot half may pass because a disabled widget never receives the key (focus loss is not traced); only the direct `action_submit_now()` call proves the `disabled` guard, so the test must make that call. A locked composer must not send.

Already pinned elsewhere, so add no copy: plain Ctrl+C does not interrupt a running agent (`tests/tui/test_interrupt.py:56`); Esc interrupts a running agent (`tests/tui/test_interrupt.py:43`).

Update existing tests, do not add copies. Procedure:

1. Before coding, run `grep -rln "dispatch_input_submitted\|_pending_input\|Submitted(\|on_hermes_input_submitted" tests/tui` and run those files for a baseline.
2. After the change, run the same files. Pass criterion: every file is green, apart from failures already in the baseline. No test is known to assert that Enter interrupts a running agent (grep finds none). `tests/tui/services/test_lifecycle_hooks_phase_c.py:140-170` checks the source string `_interrupt_source = "resubmit"` inside `dispatch_input_submitted` and stays valid.
3. `tests/tui/test_turn_lifecycle.py::test_thinking_widget_activates_on_submit` (lines 70-96) sets `app.agent_running = True` (line 78) and then posts `Submitted`. `watch_agent_running(True)` (`app.py:1687-1713`) already activates `ThinkingWidget`, and `activate()` is idempotent, so the test is expected to pass unchanged. Change it only if the post-change run fails. If it fails, delete line 78 so the post takes the idle submit path (`keys.py:728-740`), reword the `assert thinking.display` message and the docstring to "after an idle submit", and report the change. Do not weaken the assertion.
4. A `MagicMock` app stub with no explicit `agent_running` is truthy and takes the queue path silently, so its test may still pass. Run `grep -rln "dispatch_input_submitted" tests/tui | xargs grep -L "agent_running"` (it lists `test_services_wiring.py`, `test_composer_overlays_v.py`, `test_plan_panel_usage_link.py` at the time of review). For each file whose test expects the idle path, set `agent_running=False` explicitly (one line) and report the file.
5. Triage these candidates (they run Enter with `agent_running=True` and look compatible with the queue path): `tests/tui/test_text_effects.py:122-133`, `tests/tui/test_composer_assist_write_site.py:127-132`, `tests/tui/test_hermes_input.py`. Change only an expectation that asserts the old Enter-interrupts behavior (for example `agent.interrupt` called after plain Enter, or `_pending_input` checked after an interrupt): change it to the queue expectation (no interrupt; payload queued) and report each change.

---

## Concept doc and handover edits

Edit `docs/composer-concept.md` (v1.7 → v1.8; part 1 must already be applied). New clauses in the concept doc need explicit user approval before writing (`HANDOVER.md` stop rule); the user setting this spec's Status to APPROVED covers these edits, and nothing else does. Until then, do not edit the concept doc.

- Header fields: `**Version:** 1.8`; set `Last updated` to the edit date.
- "Keys by state" table (columns Typing, Overlay open, Ghost showing, Rev-search, Locked): in the Enter row (line 118), append to the Typing cell: `While an agent runs, the message is queued (except /steer, which interrupts then queues).` Add a `Ctrl+Enter / Ctrl+S` row directly after the Enter row: Typing `Send now: interrupts a running agent and queues the message`; Overlay open `Same as Typing (the highlighted item is not accepted)`; Ghost showing `Same as Typing`; Rev-search `Accept the match, then send now`; Locked `Ignored`. Preamble (the sentence at line 114 beginning `In the Locked column`): add that the send-now Locked cell is guaranteed by the `disabled` guard in `action_submit_now` (focus loss is not traced).
- Lock contract (the `Lock contract` bullet, line 375 after part 1): append `While an agent runs the composer stays editable: Enter queues (except `/steer`), Ctrl+Enter or Ctrl+S sends now.`
- Line 143: rewrite to: `While an agent runs, Enter queues the message (except `/steer`, which interrupts then queues) and Ctrl+Enter (or Ctrl+S) sends it now and interrupts the agent. Esc (with no overlay open) or Ctrl+Shift+C interrupts without sending. A second Ctrl+Shift+C within 2 seconds exits the app.`
- Drift §19: add that the keymap help tables omit the send-now keys (`hermes_cli/tui/widgets/overlays.py:315-320`, `:372-378`). Grep finds no running-state placeholder text in `hermes_cli/tui`; do not add a claim about one.
- Changelog: add the v1.8 entry above the v1.7 entry, with the fields the `## Changelog` rule (line 449) requires: axis changes (none); drift items added or closed (§19 amended); code references touched (`services/keys.py`, `input/widget.py`); inter-concept boundary changes (none).

Edit `/home/xush/.hermes/HANDOVER.md` and follow its maintenance rule (`HANDOVER.md` lines 8-16), including rule 3 and rule 4 (archive detail if the workstream closes). This spec owns the list of targets: the composer concept row (line 29: version `v1.6` and the status text `2 open items below (legend mocks fixed)`), step 1 text `Part 2 is DRAFT` (line 58), and any memory or `MEMORY.md` line about this spec. Leave unrelated `DRAFT` or version hits (for example the C2 row, line 27) unchanged. Update the "Updated" date and the unpushed-commit list. In the workstream table, change the composer concept row version to `v1.8` (the row is stale: it says `v1.6`, but part 1 already made the doc v1.7). In step 1 of the recommended next steps, replace the "Part 2 is DRAFT ... Do not implement until the user approves" text and the "Next: part 2" pointer with the implemented status, and replace the sentence on review passes and decisions (`15 review passes ... not converged ...; the user decided 2026-10-13 ...`) with the implemented status. Change the `Review:` header line of this spec to point at the Status field. In the `## Composer concept user view` section, record: the cross-surface `busy_input_mode` difference, the unverified dequeue lifecycle (QSN-1 step 8), the `/steer` injection gap (QSN-1 step 6), any send-now key whose binding was unverified in Pilot (QSN-2 test list), the misleading `Backgrounding prompt…` acknowledgment, the follow-ups under Out of scope, and the docs difference that the TUI uses Ctrl+Enter to send now while the classic CLI and `website/docs/user-guide/cli.md` (near line 236) describe it as a newline key.

---

## Out of scope

- Changing Ctrl+C behavior.
- The LOCKED text (part 1).
- User docs that say Enter interrupts the agent (`website/docs/user-guide/cli.md:242,249-277`, `website/docs/getting-started/quickstart.md:220`, `website/docs/user-guide/tui.md`) and the `/busy` command (`hermes_cli/commands.py:232`), which does not affect the TUI (it only flashes an acknowledgment, `services/commands.py:559-564`). Record both in `HANDOVER.md` as a follow-up; this spec does not edit them.
- Status bar and keymap help sites (drift §19, owned by the concept doc).
- A queue-depth indicator or a way to view or cancel queued messages.

## Implementation order

1. Verify that part 1 is applied (`docs/composer-concept.md` is v1.7; the part 1 spec is IMPLEMENTED).
2. Record baselines: run the targeted tests below (skip `test_composer_queue_send_now.py`, which does not exist yet) and the files found by the `grep` above.
3. QSN-1 and QSN-2 code (`Submitted.interrupt`, `_submit`, bindings, dispatch branch, docstring).
4. Update the existing tests in the "Update existing tests" procedure (under Tests).
5. New tests in `test_composer_queue_send_now.py`.
6. Doc and handover edits.

Before commit run `ruff check --select=F841,F821,F811 hermes_cli/tui/` (project rule; the count must not grow).

Targeted test run: `test_composer_queue_send_now.py`, `test_kb_layout_parity.py`, `test_keymap_overlay.py`, `test_turn_lifecycle.py`, `test_interrupt.py`, `test_bash_passthrough.py`, `test_lifecycle_hooks_phase_c.py`, `test_invariants.py`, plus the files the `grep` finds. Do not run `tests/tui/`.

## Change control

If this spec changes behavior after approval, set `Status` to `DRAFT` and mark the evidence unverified.
