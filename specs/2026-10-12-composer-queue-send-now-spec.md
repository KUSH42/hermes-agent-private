# Composer — Queue by default, Ctrl+Enter send-now Spec

**Status:** IMPLEMENTED
**Implementation:** complete (merged 2026-10-13, `5de43496152`, `a5e7bb3d843`)
**Status history:** approved by the user 2026-10-13; reset to `DRAFT` by the user on 2026-10-17 for a review loop
**Source revision:** `5de43496152` (implementation) and `a5e7bb3d843` (concept v1.8), 2026-10-13. All file:line citations in this spec are from those revisions and are historical. Find code by symbol.
**Concept owners:** `docs/composer-concept.md`: "Keys by state", drift §19, MODE
**Acceptance:** partial
**Review:** 16 passes before 2026-10-13 (history); a new loop under the AGENTS.md "Specs" pass limits started 2026-10-17
**Date:** 2026-10-12
**Branch base:** `feat/textual-migration`
**Addresses:** user direction 2026-10-12 on the intended behavior while an agent runs (Enter queues; one shortcut sends now and interrupts)
**Depends on:** `specs/2026-10-12-composer-locked-interrupt-text-spec.md` (part 1; implemented 2026-10-12; bumped `docs/composer-concept.md` to v1.7 and added drift §19)
**Related (not reviewed):** `specs/archive/tui-queue-btw-fix-spec.md` (dated 2026-04-21, listed in `docs/spec-catalog.md` with no matching status header; touches `/queue` and `/btw`). This spec takes precedence for the `agent_running` branch of `dispatch_input_submitted`; `.handoff/HANDOVER.md` (Done 2026-10-12 section) records the older spec as superseded for that branch and unedited.
**Test file:** `tests/tui/test_composer_queue_send_now.py`
**Estimated tests:** 6 functions (actual; 8 collected, two are parametrized over both keys)

---

## Summary

The user (2026-10-12) stated the intended behavior while an agent runs:

- Enter queues the message.
- One chosen shortcut sends the message at once and interrupts the current agent turn.

Pre-change code (historical; the implemented behavior is in QSN-1 and QSN-2): in `dispatch_input_submitted` (`services/keys.py:709-723`) Enter while an agent runs already interrupts the agent (`_interrupt_source = "resubmit"`) and then queues the message. Only `/queue` and `/btw` queue without an interrupt.

This spec has two parts:

1. **QSN-1** — Enter queues without interrupt while an agent runs (except `/steer`).
2. **QSN-2** — new key **Ctrl+Enter** (fallback **Ctrl+S**) sends now: it interrupts a running agent and queues the message. When no agent runs, it submits like Enter (with the exceptions in QSN-2 step 3).

Key choice: the user chose **Ctrl+Enter** (2026-10-12) and approved **Ctrl+S** as a fallback in the same turn. Before this change neither key was bound in `hermes_cli/tui/` (grep found no `ctrl+enter` or `ctrl+s` binding). The classic prompt_toolkit CLI uses Ctrl+Enter as a newline alias (`pt_input_extras.install_ctrl_enter_alias`, `hermes_cli/pt_input_extras.py:54`); this spec does not change the classic CLI. Textual 8.2.8 enables the kitty keyboard protocol flags (`venv/lib/python3.11/site-packages/textual/drivers/linux_driver.py:285-292`). Ctrl+Enter is reported as `ctrl+enter` only where the terminal supports the protocol (inferred; `textual/_xterm_parser.py:372-406` builds the key name at runtime from modifier tokens, so the literal `ctrl+enter` is not in the package; the Pilot test is the check). In other terminals Ctrl+Enter arrives as plain Enter (it queues) or as `ctrl+j` (it opens the session list, `app.py:282`). The hint therefore names both keys. Ctrl+S is a plain control character. On Linux it reaches Textual because the driver clears `IXON` and `IXOFF` (`linux_driver.py:343-351`, "Don't capture Ctrl-S and Ctrl-Q"); other drivers were not checked. Live delivery in the user's terminal is unverified.

Rejected: Alt+Enter (legacy terminals send `ESC CR`, which Textual 8.2.8 appears to reduce to plain `enter` (read from `_xterm_parser.py`; not confirmed by a test); it needs the same kitty support as Ctrl+Enter, so it adds no coverage), Ctrl+J (already `open_sessions`, `app.py:282`), Ctrl+C (kept for copy, bash kill, and clear).

Concept doc in play: `docs/composer-concept.md` (v1.7 after part 1). This spec bumped it to v1.8 (done 2026-10-13). `docs/concept.md` (tool call system) is not touched.

## Scope and owners

- Affected surfaces: Enter and send-now submit while an agent runs. Owners: `services/keys.py` (`dispatch_input_submitted`) and `input/widget.py` (`Submitted`, `_submit`, bindings).
- Excluded: Ctrl+C, the LOCKED text (part 1), user docs, the queue-depth indicator (see Out of scope).
- Dependencies: part 1 (`specs/2026-10-12-composer-locked-interrupt-text-spec.md`).
- Superseded clause: the `agent_running` branch of `specs/archive/tui-queue-btw-fix-spec.md`.
- Shared definitions: "Keys by state", drift §19 and the Lock contract in `docs/composer-concept.md`. This spec amended that concept to v1.8 with user approval (see Status history). It needs no further concept amendment.

---

## QSN-1 — Enter queues while an agent runs

### Problem (pre-change)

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

### Fix (historical; applied 2026-10-13)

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
6. Handle `/steer` and other commands as follows (all accepted):
   - **`/steer`.** `handle_tui_command` does not consume it: it flashes `Steering queued — will inject after next tool call` and returns `False` (`services/commands.py:512-518`), so it reaches this branch. It keeps the old behavior: interrupt, then queue (the non-queue path of QSN-2 step 5). A bare `/steer` shows its usage flash, interrupts, and queues the literal `/steer`.
   - **Steer injection.** Whether it works in the TUI is out of scope. `cli.py` says `/steer` must bypass `_pending_input` while a turn runs (docstring of `_should_handle_steer_command_inline`, `cli.py:9645`). Record this in `HANDOVER.md`.
   - **Other commands.** Every other non-bash message typed while an agent runs queues on Enter. Before, only `/queue` and `/btw` queued. Other forward-to-agent commands (`/personality`, `/busy`, topic) now queue too. A slash command or `$skill` that must interrupt mid-run needs Ctrl+Enter or Ctrl+S.
   - **Send-now scope.** Send-now applies only to text that reaches the `agent_running` branch. A command that `handle_tui_command` consumes (for example `/help`) or an invalid slash command returns earlier and neither interrupts nor queues. With a send-now key, the literal text (for example `/queue x`) is queued after the interrupt, like any message.
7. Update the docstring of `dispatch_input_submitted` (`keys.py:610-614`): it must say that Enter queues while an agent runs and that a send-now submit interrupts first. Also update the comment at `app.py:1792` (`submit to interrupt + send new message`): it must say that Enter queues and Ctrl+Enter or Ctrl+S sends now.
8. Unverified and accepted: the queue branch skips `ThinkingWidget.activate()` and `cli._reset_turn_state()` (`keys.py:728-740`, idle path only). Whether `process_loop` or `chat()` does the equivalent for a dequeued message was not traced. The old `/queue` path had the same gap. Record it in `HANDOVER.md`.

Queue order: send-now interrupts the agent and then puts the payload at the tail of the FIFO `_pending_input`. Messages already queued run first, so send-now is "now" only for the interrupt, not for ordering. This is accepted; moving the payload to the head (or using the `_interrupt_queue` path, `cli.py:15104-15122`) is out of scope. Decided by the user 2026-10-13: keep this FIFO order.

Decided by the user 2026-10-13: Enter on `/steer <text>` keeps interrupting, then queues (QSN-1 step 6).

`cli._pending_input` is consumed by `process_loop` (`cli.py:17249-17254`), which is blocked inside `chat()` for the duration of a turn (see the docstring of `_should_handle_steer_command_inline`, `cli.py:9645`). `/queue` already relied on the same behavior.

---

## QSN-2 — Ctrl+Enter (or Ctrl+S) sends now

### Fix (historical; applied 2026-10-13)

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
| Agent running, composer unlocked | Enter | Message queued; agent not interrupted; the queue hint (QSN-1 step 2) for non-slash text (slash commands keep their own acknowledgment) |
| Agent running, composer unlocked | Enter on `/steer <text>` or bare `/steer` | Agent interrupted (`_interrupt_source = "resubmit"`), message queued: the old path, kept on purpose (QSN-1 step 6); the one exception to "Enter queues" |
| Agent running, composer unlocked | Ctrl+Enter or Ctrl+S | Agent interrupted (`_interrupt_source = "resubmit"`), message queued; only for text that reaches the `agent_running` branch (a TUI-consumed command such as `/help` does neither) |
| Agent running | Esc | Interrupts the agent without sending (unchanged; `keys.py:335-337`) |
| Agent running | Ctrl+Shift+C | Interrupts; second press within 2.0 s exits (unchanged) |
| Agent running | Ctrl+C | No effect, unless text is selected, a bash command runs, or the interrupt overlay is visible (unchanged) |
| No agent running | Enter | Normal submit |
| No agent running | Ctrl+Enter or Ctrl+S | Like Enter, except: no file-drop detection and no acceptance of a highlighted completion |
| Composer not focused (for example after a click on the output pane) | Ctrl+Enter or Ctrl+S | No effect (the bindings live on `HermesInput`); accepted |
| Composer LOCKED (undo prompt or browse mode) | Ctrl+Enter or Ctrl+S | Ignored by the `disabled` guard in `_submit` (called by `action_submit_now`); whether locking drops focus (so the binding never fires) is not traced |
| Interrupt, approval, or clarify overlay visible | Enter, Ctrl+Enter, Ctrl+S | The overlay holds focus (`HermesInput.on_focus` blurs the input while a focus-capturing modal is visible, `widget.py:119-131`), so the send-now keys have no effect; the overlay hint `Tab · Enter confirm · Esc dismiss` wins (unchanged). Not traced live |

---

## Acceptance criteria

Outcome (`.handoff/HANDOVER.md`, 2026-10-13): both keys pass through `pilot.press`, so the direct-call fallback was not used. Rule kept for reruns: if a send-now key works only by direct `action_submit_now()` call in Pilot, that key still counts as passing; its binding is then marked unverified (test docstring, report, `HANDOVER.md`).

- **QSN-AC1** — Precondition: `agent_running=True`, a stub agent, composer unlocked, text `hello`. Action: submit with `interrupt=False`. Result: `cli._pending_input` holds `hello`; `agent.interrupt` is not called; `_flash_hint` is called with the queue hint (QSN-1 step 2) and `2.0`. Fail otherwise. Verification: `test_enter_while_agent_running_queues_without_interrupt`.
- **QSN-AC2** — Same precondition as QSN-AC1. Action: submit with `interrupt=True`. Result: `agent.interrupt` called once; `_interrupt_source == "resubmit"`; `_pending_input` holds `hello`. Verification: `test_submit_now_while_agent_running_interrupts_and_queues`.
- **QSN-AC3** — Precondition: no agent running. Action: submit with `interrupt=True`. Result: `agent.interrupt` is not called, the payload is queued in `_pending_input`, the `Queued` hint is not flashed, and `_reset_turn_state` is called once. Verification: `test_submit_now_when_idle_does_not_interrupt`.
- **QSN-AC4** — Precondition: `HermesInput` mounted, text typed, `agent_running=True`. Action: press `ctrl+enter`, then repeat with `ctrl+s`. Result: in each case the message reaches `_pending_input` and `agent.interrupt` is called. Verification: `test_send_now_keys_reach_submit_now` (Pilot).
- **QSN-AC5** — Precondition: composer locked (`_set_input_locked(True)`), text present, `agent_running=True`. Action: call `action_submit_now()` directly (the `disabled` guard in `_submit` is the unit under test). Result: `cli._pending_input` stays empty and `agent.interrupt` is not called. Verification: `test_send_now_keys_ignored_when_locked` (direct-call part).
- **QSN-AC9** — Precondition: same as QSN-AC5. Action: press `ctrl+enter`, then `ctrl+s`, through `pilot.press`. Result: same as QSN-AC5. A disabled widget may never receive the key, so a pass does not prove the guard (AC5 proves it). Whether locking drops focus is not traced. Verification: `test_send_now_keys_ignored_when_locked` (key part); acceptance unverified.
- **QSN-AC6** — Precondition: same as QSN-AC1, text `/steer x`. Action: submit with `interrupt=False`. Result: `agent.interrupt` called once; `_pending_input` holds `/steer x`. Verification: `test_slash_enter_while_agent_running_steer_interrupts_queue_does_not`.
- **QSN-AC7** — Precondition: same as QSN-AC6, text `/queue x` (two events, two stubs, one test function with the `/steer x` row). Action: submit with `interrupt=False`. Result: `agent.interrupt` not called; `_pending_input` holds `/queue x`; `_flash_hint` not called with the `Queued —` text. Verification: `test_slash_enter_while_agent_running_steer_interrupts_queue_does_not` (second assertion). It pins only the suppression of the new hint; the `handle_tui_command` acknowledgments are out of its coverage.
- **QSN-AC8** — Precondition: a real terminal (record terminal type, size and OS) with a running agent and text typed in `HermesInput`. Action: press Ctrl+Enter, then repeat with Ctrl+S. Result: for each key the agent is interrupted and the message is queued. Fail if either key does nothing, inserts text, or is swallowed by terminal flow control. Also check that Enter queues without interrupt. Verification: manual live check (unverified).

---

## Tests (6 functions, 8 collected; procedure steps are historical, applied 2026-10-13)

QSN-AC1 to QSN-AC7 and QSN-AC9 map to six test functions: the `/steer x` and `/queue x` criteria share one test. QSN-AC8 is a manual check.

New file `tests/tui/test_composer_queue_send_now.py`. Each test name states why the behavior matters.

- `test_enter_while_agent_running_queues_without_interrupt` — users must not lose the running turn by pressing Enter. Call `KeyDispatchService.dispatch_input_submitted` with a stub app from the shared factory. The event is `SimpleNamespace(value="hello", interrupt=False)`; the test asserts `_flash_hint` was called with the queue hint (QSN-1 step 2) and `2.0`.

  All four dispatch tests share one factory `_make_dispatch_app`. It imports and wraps `_make_keys_svc` (`from tests.tui.test_composer_assist_write_site import _make_keys_svc`, defined at `tests/tui/test_composer_assist_write_site.py:29`; the copy in `test_bash_passthrough.py:107` is not used; the helper's stale `NoMatches` docstring is out of scope and stays unchanged). Do not copy the helper body. The helper sets `agent_running`, `_svc_bash`, and `handle_tui_command` (returns `False`). Its docstring says `query_one` raises `NoMatches`; that is stale: `query_one` is a plain `MagicMock` method and returns a `MagicMock`. An unset `MagicMock` attribute is truthy, so the factory must set explicitly every attribute the dispatch reads:
  - `permit_input` returns `True`; `attached_images` is `[]`; `agent_running` is set per test.
  - `cli.agent` is a `MagicMock`; `cli._pending_input` is a `queue.Queue`; `cli._postamble_pending = False`; `_flash_hint` is a `MagicMock`.
  - The object that `query_one` returns sets `_slash_commands` to a list with the slash-prefixed entries `"/steer"` and `"/queue"` and sets `_slash_subcommands = {}`. Reason: `_is_known_slash_command` (`keys.py:26`, called at `:666`) looks up the first word with its slash (see `tests/tui/test_slash_completion_regression.py:290`); a bare `MagicMock` input judges every slash command unknown, and the dispatch returns before the agent branch.
- `test_submit_now_while_agent_running_interrupts_and_queues` — same stub with `interrupt=True`; asserts the interrupt, `_interrupt_source`, and the queued payload.
- `test_slash_enter_while_agent_running_steer_interrupts_queue_does_not` — pins the old `/steer` behavior (interrupt, then queue), kept on purpose; whether steer injection works in the TUI is not verified (QSN-1 step 6). Build a fresh stub from the factory for each event (never reuse `agent.interrupt` or `_pending_input` across the two). First event `SimpleNamespace(value="/steer x", interrupt=False)`: assert `agent.interrupt` is called once and the payload is queued. Second event `value="/queue x"` on its own stub: assert no interrupt and that `_flash_hint` is not called with the `Queued —` text.
- `test_submit_now_when_idle_does_not_interrupt` — `agent_running=False`, `interrupt=True`; send-now must behave like Enter (except drop detection and completion accept) when nothing runs. Assertions: `_pending_input` holds the payload, `_flash_hint` is not called with the `Queued` text, `agent.interrupt` is not called, and `cli._reset_turn_state` is called once. Extra stub attribute: `cli._reset_turn_state` a `MagicMock`.
- `test_send_now_keys_reach_submit_now` — Pilot (parametrized over `ctrl+enter` and `ctrl+s`; the real test also sets `app._svc_transcript.permit_input = lambda text=None: True`, because the archive preflight gates input in the test environment, and calls `cli.agent.interrupt.reset_mock()` after startup, which calls interrupt) with `HermesApp` and the `_app_with_agent` pattern of `tests/tui/test_interrupt.py:20-27`, plus `cli._pending_input = queue.Queue()` (a `MagicMock` queue cannot be checked for emptiness). Set the text with `inp.load_text(...)` on the focused `HermesInput`, set `agent_running`, focus the `HermesInput` (`app.set_focus`), press each key with `pilot.press`, then `await pilot.pause()` before any assertion (`simulate_key` only posts a message); the binding must reach the action in a real app. `App._press_keys` builds `events.Key(key, char)` for any key string, so `pilot.press("ctrl+enter")` is expected to work. Both keys pass through `pilot.press` (see the Outcome under Acceptance criteria). The fallback rule stays there for reruns. Do not use `skip` or `xfail`; the test must not weaken the assertion.
- `test_send_now_keys_ignored_when_locked` — Pilot (parametrized over both keys); `cli._pending_input = queue.Queue()`, `_set_input_locked(True)`, text present, `agent_running=True`; press each key using the same form chosen for `test_send_now_keys_reach_submit_now` (including `await pilot.pause()` after the key). Observable: `cli._pending_input` stays empty and `cli.agent.interrupt` is not called. The Pilot half may pass because a disabled widget never receives the key (focus loss is not traced); only the direct `action_submit_now()` call proves the `disabled` guard, so the test must make that call. A locked composer must not send.

Already pinned elsewhere, so add no copy: plain Ctrl+C does not interrupt a running agent (`tests/tui/test_interrupt.py:56`); Esc interrupts a running agent (`tests/tui/test_interrupt.py:43`).

Update existing tests, do not add copies. Procedure:

1. Before coding, run `grep -rln "dispatch_input_submitted\|_pending_input\|Submitted(\|on_hermes_input_submitted" tests/tui` and run those files for a baseline.
2. After the change, run the same files. Pass criterion: every file is green, apart from failures already in the baseline. No test is known to assert that Enter interrupts a running agent (grep finds none). `tests/tui/services/test_lifecycle_hooks_phase_c.py:140-170` checks the source string `_interrupt_source = "resubmit"` inside `dispatch_input_submitted` and stays valid.
3. `tests/tui/test_turn_lifecycle.py::test_thinking_widget_activates_on_submit` (lines 70-96) sets `app.agent_running = True` (line 78) and then posts `Submitted`. `watch_agent_running(True)` (`app.py:1687-1713`) already activates `ThinkingWidget`, and `activate()` is idempotent, so the test is expected to pass unchanged. Change it only if the post-change run fails. If it fails, delete line 78 so the post takes the idle submit path (`keys.py:728-740`), reword the `assert thinking.display` message and the docstring to "after an idle submit", and report the change. Do not weaken the assertion.
4. A `MagicMock` app stub with no explicit `agent_running` is truthy and takes the queue path silently, so its test may still pass. Run `grep -rln "dispatch_input_submitted" tests/tui | xargs grep -L "agent_running"` (it lists `test_services_wiring.py`, `test_composer_overlays_v.py`, `test_plan_panel_usage_link.py` at the time of review). For each file whose test expects the idle path, set `agent_running=False` explicitly (one line) and report the file.
5. Triage these candidates (they run Enter with `agent_running=True` and look compatible with the queue path): `tests/tui/test_text_effects.py:122-133`, `tests/tui/test_composer_assist_write_site.py:127-132`, `tests/tui/test_hermes_input.py`. Change only an expectation that asserts the old Enter-interrupts behavior (for example `agent.interrupt` called after plain Enter, or `_pending_input` checked after an interrupt): change it to the queue expectation (no interrupt; payload queued) and report each change.

---

## Concept doc and handover edits (historical; applied 2026-10-13)

The user approved these edits by approving this spec on 2026-10-13 (see Status history). `docs/composer-concept.md` v1.8 owns the resulting text: see its v1.8 changelog entry, "Keys by state", the Lock contract and drift §19 (which combines the part 1 and part 2 amendments). This spec does not copy that text. `.handoff/HANDOVER.md` records the follow-ups: the `busy_input_mode` cross-surface difference, the unverified dequeue lifecycle (QSN-1 step 8), the `/steer` injection gap (QSN-1 step 6), the misleading `Backgrounding prompt…` acknowledgment, the user-doc follow-ups under Out of scope, and the docs difference on Ctrl+Enter.

---

## Out of scope

- Changing Ctrl+C behavior.
- The LOCKED text (part 1).
- User docs that say Enter interrupts the agent (`website/docs/user-guide/cli.md:242,249-277`, `website/docs/getting-started/quickstart.md:220`, `website/docs/user-guide/tui.md`) and the `/busy` command (`hermes_cli/commands.py:232`), which does not affect the TUI (it only flashes an acknowledgment, `services/commands.py:559-564`). Record both in `HANDOVER.md` as a follow-up; this spec does not edit them.
- Status bar and keymap help sites (drift §19, owned by the concept doc).
- A queue-depth indicator or a way to view or cancel queued messages.

## Implementation order (historical; tasks QSN-T1 to QSN-T5 complete 2026-10-13)

| Task | Criterion | Dependencies | Change | State | Verification | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| QSN-T1 | QSN-AC1..AC3 | none | Verify part 1 is applied; record baselines | complete | baseline recorded | `5de43496152` |
| QSN-T2 | QSN-AC1, AC2, AC6, AC7 | QSN-T1 | QSN-1 and QSN-2 code (`Submitted.interrupt`, `_submit`, bindings, dispatch branch, docstring) | complete | targeted run green | `5de43496152` |
| QSN-T3 | QSN-AC1..AC7 | QSN-T2 | Update existing tests (none needed) | complete | `git show --stat` shows no test file changed | `5de43496152` |
| QSN-T4 | QSN-AC1..AC7 | QSN-T2 | New tests in `test_composer_queue_send_now.py` | complete | 8 collected cases pass | `5de43496152` |
| QSN-T5 | QSN-AC1..AC7 | QSN-T4 | Concept and handover edits | complete | concept is v1.8 | `a5e7bb3d843` |
| QSN-T6 | QSN-AC8 | QSN-T2 | Live-terminal check of both keys | pending | manual | none yet |

Before commit run `ruff check --select=F841,F821,F811 hermes_cli/tui/` (project rule; the count must not grow).

Targeted test run: `test_composer_queue_send_now.py`, `test_kb_layout_parity.py`, `test_keymap_overlay.py`, `test_turn_lifecycle.py`, `test_interrupt.py`, `test_bash_passthrough.py`, `test_lifecycle_hooks_phase_c.py`, `test_invariants.py`, plus the files the `grep` finds. Do not run `tests/tui/`.

## Change control

If this spec changes behavior after approval, set `Status` to `DRAFT` and mark the evidence unverified.

## Rollout and recovery

No deployment step, durable data, or schema changes. The queue depth is in memory only: queued messages are lost when the process exits (unchanged). To recover, revert commits `5de43496152` and `a5e7bb3d843`; Enter then interrupts a running agent again. Stop condition: if Ctrl+Enter or Ctrl+S does not reach the composer in the user's terminal, Enter still queues and Esc still interrupts (QSN-AC8, unverified).

## Open decisions

None.

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| QSN-AC1..AC3, AC6, AC7 (Enter queues, send-now interrupts, idle send-now, `/steer`, `/queue`) | passed | `5de43496152` | Local virtual environment, Textual 8.2.8 | `scripts/run_tests.sh tests/tui/test_composer_queue_send_now.py` | 8 collected cases pass | none |
| QSN-AC4 (both keys reach `action_submit_now`) | passed | `5de43496152` | same | same | both keys pass through `pilot.press` | none |
| QSN-AC5 (guard in `_submit`, direct call) | passed | `5de43496152` | same | same | direct-call part passes | none |
| QSN-AC9 (locked composer, key delivery) | unverified | `5de43496152` | same | same | the Pilot part may pass because a disabled widget never receives the key | Trace whether locking drops focus |
| QSN-AC8 (live-terminal delivery: kitty protocol, Ctrl+S flow control) | unverified | none | none | none run | none | Live-terminal run (task QSN-T6); open follow-up |

"Update existing tests" outcome: `git show --stat 5de43496152` shows no existing test file changed, so no stub or `test_turn_lifecycle.py` edit was needed. Run logs are not retained. Open items: the test docstring in `tests/tui/test_composer_queue_send_now.py` cites a stale spec path (next action: fix it in the next change to that file, not in this spec-only loop); the catalog rows now list `DRAFT` (reconciled 2026-10-17).

## Review closure — 2026-10-17

Pass 11 closes the composer pair under the trend rule after both LOW fixes. This document has no findings; existing merged implementation remains complete, with terminal acceptance partial.
The [continuation record](2026-10-17-spec-review-continuation-plan.md) owns review evidence.
