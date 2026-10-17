# TUI — Destructive slash command confirm Spec

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-11
**Branch base:** `dev`
**Source revision:** `75e526cfb78`; line numbers in this spec are for this revision. The worktree held uncommitted edits (one in `services/commands.py` near line 810); none touch a cited range (checked 2026-10-17)
**Concept owners:** none for modals and interrupts (see "Note for the next agent"); `docs/composer-concept.md` "Keys by state" for Esc and focus return
**Addresses:** upstream commit `054f568578` (slash confirm modal), ledger section "Non-UI and `cli.py` re-check 2026-10-11"
**Test file:** `tests/tui/test_slash_confirm.py`
**Estimated tests:** 31

---

## Summary

The Textual app runs `/clear` and `/new` (alias `/reset`) at once and discards the conversation without a prompt. Upstream added a three-choice confirm (Approve Once, Always Approve, Cancel) gated by `approvals.destructive_slash_confirm`. This spec adds that confirm to the Textual app as a new `InterruptKind.SLASH_CONFIRM` on the existing `InterruptOverlay`. `/undo` already has its own confirm (`InterruptKind.UNDO`) and is out of scope. No new overlay class is added.

Concept doc: `docs/concept.md` does not cover this surface (it covers tool blocks). Modal rules come from the `InterruptOverlay` variants in `hermes_cli/tui/overlays/interrupt.py`. The `il-m1` tag in `tests/tui/test_invariants.py` only exempts raw `--modal` class edits; it is not a rule set.

Facts found while drafting (verified 2026-10-11):

- `cli.py:12266` `_confirm_destructive_slash` has zero callers. Classic CLI `/clear` (`cli.py:10418`) and `/new` (`cli.py:10538`) also run without a confirm. This spec does not change classic CLI. The gateway (`gateway/run.py:13225` read, `:13240` write) is a second consumer of the same key and keeps its own `tools.slash_confirm` flow; this spec does not change it.
- Since commit `79ff9d315f3` (2026-10-11), `/new <name>` sets the new session's title: `HermesCLI.process_command` splits off the name and calls `new_session(title=...)`. A rejected title (invalid, empty after cleanup, or in use) prints the reason through `_cprint` and the session stays untitled. The Textual branch at `services/commands.py:367` matches `cmd_parts[0] == "/new"`, so `/new <name>` reaches it. `stripped` is not alias-resolved: `parse_slash_command` (`services/_slash_parse.py`) only splits arguments and `_normalize_slash_key` only lowercases. `/reset` is an alias of `new` in `COMMAND_REGISTRY` (`hermes_cli/commands.py:92`); SC-2 resolves it with `resolve_command` (`hermes_cli/commands.py:373`).
- `approvals.destructive_slash_confirm` has its default `True` in `DEFAULT_CONFIG` (`hermes_cli/config.py:1652`); `config.py` owns that default. It is read at `cli.py:12291` and `gateway/run.py:13225`, and written at `cli.py:12324` and `gateway/run.py:13240`. The comment at `config.py:1650` names `HERMES_TUI_NO_CONFIRM=1`; that variable exists only in `ui-tui` (unsupported) and is not read by the Textual app. This spec adds no env var. The stale comment is reported, not changed.

## Scope and owners

This spec owns the Textual confirm for `/clear` and `/new`. Owners cited, not copied: the default and key `approvals.destructive_slash_confirm` (`hermes_cli/config.py:1652`), the config reader and writer (`cli.py:516`, `cli.py:2904`), alias resolution (`hermes_cli/commands.py:373`), and the overlay contract (`overlays/interrupt.py`). The classic CLI and the gateway are out of scope.

## Note for the next agent

No concept doc covers modals and interrupts. `docs/composer-concept.md` is the nearest doc, but it does not own `InterruptOverlay`. Before you implement this spec, tell the user this gap exists. Recommend drafting a short "Modals and interrupts" concept doc: the `InterruptKind` variants, modal arbitration, and the `InterruptPayload` contract. This is open decision OD-1 (owner: user). Add the doc to the "Concept docs" table in `AGENTS.md`. Draft it only after the user approves. Do not write it unasked. Per `.claude/CLAUDE.md`, the user must approve any new concept clause before writing starts.

## Decisions (D1, D2, D4 confirmed by the user 2026-10-11; D3 changed by the user; D5 resolved in this continuation, see OD-2)

| # | Question | Default in this spec |
|---|----------|----------------------|
| D1 | Which commands | `/clear` and `/new` (including alias `/reset`). Not `/undo`, `/retry`, `/rollback`. |
| D2 | Keep "Always Approve" | Yes. It writes `approvals.destructive_slash_confirm: false`. |
| D3 | Timeout | User chose 2026-10-11: auto-cancel after 30 s. Same result as `cancel` (hint "/clear cancelled" or "/new cancelled"). Esc cancels at once. The timer uses the monotonic clock set at `overlays/interrupt.py:445-451`. Mechanism: reuse the overlay countdown (SC-1 fix 5). |
| D4 | Empty conversation | No prompt when no `MessagePanel` exists. The command runs at once. |
| D5 | Agent running | The prompt still shows. After `once`, `/new` queues the text without interrupting the agent, the same as plain Enter today (`keys.py:682-687`, the queue-without-interrupt branch). The Ctrl+Enter send-now interrupt flag does not reach `handle_tui_command`, so a send-now `/new` loses its interrupt. OD-2 accepts this behavior for this scope. |

---

## SC-1 — Add `SLASH_CONFIRM` kind and payload

### Problem

`InterruptKind` (`overlays/interrupt.py:61`) has no kind for a plain three-choice confirm. `APPROVAL` is tied to `ChoiceOverlayState` and a countdown. `MERGE_CONFIRM` is tied to a session ID and diff stat.

### Fix

1. In `overlays/interrupt.py`, add `SLASH_CONFIRM = "slash-confirm"` to `InterruptKind`.
2. In the renderer map (`overlays/interrupt.py:757`, renderer map in `_render_current`), map `InterruptKind.SLASH_CONFIRM` to a new method `_render_slash_confirm`. It mounts a question Static with ID `#slash-confirm-question` and a choices Static with ID `#slash-confirm-choices`, in the structure of `_render_approval` without the diff area, with the `danger` urgency class. The existing `#interrupt-countdown` strip shows (D3). Title is `payload.title`. The detail text (`payload.subtitle`) mounts as a body Static `#slash-confirm-detail`, because the border subtitle shows "+N queued" when other prompts wait. Choices come from `payload.choices`.
3. In the selection map (`overlays/interrupt.py:1228`), add `InterruptKind.SLASH_CONFIRM: "slash-confirm-choices"`.
4. In `overlays/_adapters.py`, add and export:

```python
def make_slash_confirm_payload(command: str, detail: str, on_resolve) -> InterruptPayload:
    return InterruptPayload(
        kind=InterruptKind.SLASH_CONFIRM,
        title=f"/{command} destroys conversation state",
        subtitle=detail,
        countdown_s=SLASH_CONFIRM_TIMEOUT_S,  # D3: auto-cancel; one owner for the value
        urgency="danger",
        choices=[
            InterruptChoice(id="once", label="Approve Once", is_primary=True),
            InterruptChoice(id="always", label="Always Approve"),
            InterruptChoice(id="cancel", label="Cancel"),
        ],
        selected=2,  # Cancel is the default so a stray Enter is safe
        on_resolve=on_resolve,
    )
```

5. Add `InterruptKind.SLASH_CONFIRM` to `_COUNTDOWN_ALLOWED` (`overlays/interrupt.py`). Define `SLASH_CONFIRM_TIMEOUT_S: float = 30.0` once in `overlays/_adapters.py`; tests import it. On expiry `_tick_countdown` calls `dismiss_current("")`, which resolves `on_resolve("")`. SC-2 maps `""` to cancel, so a timeout cancels the command. `_activate_body` sets `payload.deadline` from the monotonic clock (`overlays/interrupt.py:445-451`), so no new timer exists. Update the module docstring (`overlays/interrupt.py:21`) as required by SC-1-AC6 and the comment at `overlays/interrupt.py:556` ("CLARIFY only"): SLASH_CONFIRM now uses a countdown.
6. In `services/keys.py` (`hermes_cli/tui/services/keys.py:537-538`), add `InterruptKind.SLASH_CONFIRM` to the tuple `(InterruptKind.CLARIFY, InterruptKind.APPROVAL)`. Only that branch calls `io.select_choice(-1/1)` and `io.confirm_choice()` for Up, Down and Enter; without it those keys do nothing on the new kind. The approval-only diff and Tab code in that branch stays guarded by `payload.kind == InterruptKind.APPROVAL`. Letter accelerators (`interrupt.py` F-2) stay out of scope: SLASH_CONFIRM has no accelerators.
7. The double-Enter guard at `overlays/interrupt.py:1247` applies only when `chosen.id in {"always", "session"}` and `payload.kind == InterruptKind.APPROVAL`. It does not apply to SLASH_CONFIRM, so `always` here needs no second Enter. The 0.25 s `_enter_blocked_until` window (`:1239`) is set only on a same-kind `replace=True` swap and does not apply here; the Cancel default (`selected=2`) protects against a stray Enter. Leave all three choices with `is_destructive=False`.

### Behavior table

| Input | Condition | `on_resolve` value |
|-------|-----------|--------------------|
| Enter on Approve Once | any | `"once"` |
| Enter on Always Approve | any | `"always"` |
| Enter on Cancel | any | `"cancel"` |
| Esc | overlay current | `"__cancel__"` (the existing `dismiss_current` value) |
| none (deadline passes) | `_tick_countdown` | `""` |
| Ctrl+Shift+Esc | `action_drain_queue` (`interrupt.py:1150-1159`) | `"__cancel__"` for the current prompt, `""` for queued ones; both cancel |
| Up or Down | overlay current | highlight moves; `_refresh_choice_static("slash-confirm-choices")` redraws |

### Acceptance criteria

- **SC-1-AC1** — Precondition: a mounted `HermesApp`. Action: `ov.present(make_slash_confirm_payload("clear", "d", cb))`. Result: `ov.current_kind == InterruptKind.SLASH_CONFIRM` and the selected choice is `cancel`. Fail if the kind or selection differs. Verification: Pilot test `test_slash_confirm_payload_defaults_to_cancel`.
- **SC-1-AC2** — Precondition: the overlay shows the payload. Action: press `enter`. Result: `cb` is called once with `"cancel"` and the overlay is dismissed. Fail if `cb` is not called once. Verification: `test_slash_confirm_enter_on_cancel_resolves_cancel`.
- **SC-1-AC3** — Precondition: the overlay shows the payload. Action: press `escape`. Result: `cb` is called once with `"__cancel__"` and focus returns to `HermesInput`. Verification: Pilot test `test_slash_confirm_escape_resolves_cancel_value`; the focus part is unverified until checked in a real terminal. Use the patterns in `tests/tui/test_interrupt_overlay_focus_restore.py`.

- **SC-1-AC4** — Precondition: the overlay shows a SLASH_CONFIRM payload. Action: render, press `up`, then `down`, from the default `selected=2` (a first `down` is a no-op because `select_choice` clamps, `interrupt.py:1216`). Result: the mounted `#slash-confirm-question`, `#slash-confirm-choices` and `#slash-confirm-detail` exist, the `--urgency-danger` class (checked right after `present`, before any tick) is set, the countdown strip shows, and the redrawn `#slash-confirm-choices` text shows the highlight after each key (the `_refresh_choice_static` entry at `interrupt.py:1228`). Verification: Pilot test `test_slash_confirm_renders_and_selection_follows_keys`.
- **SC-1-AC5** — Precondition: the overlay shows the payload. Action: force the deadline into the past and tick. Result: `cb` receives `""`. Verification: `test_slash_confirm_auto_cancels_after_timeout`.
- **SC-1-AC6** — Precondition: the repository at the implemented revision. Action: `grep -n "SLASH_CONFIRM" hermes_cli/tui/overlays/interrupt.py` on the module docstring and the comment near `_COUNTDOWN_ALLOWED`. Result: the module docstring names SLASH_CONFIRM as a user-initiated kind that uses a countdown (D3), and no text says countdowns suit only prompts the agent is blocked on. Fail otherwise. Verification: manual grep, evidence in the verification table.

### Tests (5)

- `test_slash_confirm_renders_and_selection_follows_keys` — the three IDs, danger class and countdown mount, and arrow keys move the highlight, so a missing selection-map entry fails.
- `test_slash_confirm_auto_cancels_after_timeout` — with `deadline` forced into the past, one `_tick_countdown` resolves `""` and dismisses the overlay, so an unattended prompt never destroys the conversation.
- `test_slash_confirm_payload_defaults_to_cancel` — default selection is `cancel`, so a stray Enter cannot destroy the conversation.
- `test_slash_confirm_enter_on_cancel_resolves_cancel` — Enter resolves `"cancel"` and dismisses the overlay.
- `test_slash_confirm_escape_resolves_cancel_value` — Esc resolves `"__cancel__"` and dismisses the overlay. The focus-return part is not asserted in Pilot (unverified, see the Esc criterion).

---

## SC-2 — Gate `/clear` and `/new` in `handle_tui_command`

### Problem

`services/commands.py:345` starts `handle_clear_tui` at once. `services/commands.py:367` flashes "New session started" and returns `False`. `dispatch_input_submitted` then validates the slash command, moves attached images into the payload, and puts the payload on `app.cli._pending_input` (`dispatch_input_submitted`, `services/keys.py:578`, put at `:716`).

### Fix

`command` is the lowercased typed token without the slash (`stripped.split()[0].lstrip("/")`), so `/Reset` yields `reset` and the title and flash read `/reset`. In `services/commands.py` add one method (import `Callable` from `typing`) and call it from the two branches:

```python
def _confirm_destructive(self, command: str, detail: str, proceed: Callable[[], None]) -> None:
    """Show the confirm, or call ``proceed`` at once when the gate is off, D4 applies (no MessagePanel), or the overlay is missing.

    The caller returns ``True`` after this call in every case.
    """
```

Rules:

1. Read the gate with `load_cli_config()` and write it with `save_config_value`, both imported lazily inside the method from `cli` (`cli.py:516`, `cli.py:2904`). Tests patch `cli.load_cli_config` and `cli.save_config_value`. (`hermes_cli/tui/startup_compositor.py:11` imports from `cli` at module level, so circularity is not proven; the lazy import fixes one patch target.) Both use the same file order (`~/.hermes/config.yaml` if it exists, else `cli-config.yaml`), so a saved opt-out is read back, except when `HERMES_IGNORE_USER_CONFIG=1` makes `load_cli_config` skip the user file (`save_config_value` ignores that variable, so the prompt returns; accepted, and the same as the classic CLI); `hermes_cli.config.load_config()` does not read `cli-config.yaml` and must not be used. The gate value is coerced with `bool()` as `cli.py:12291` does. If `cfg` or `approvals` is not a dict, or `load_cli_config` raises, treat the gate as on (confirm required) and log `_log.warning(..., exc_info=True)`. `cli.py:12286-12294` follows the same fail-closed rule but logs nothing; this spec adds the log. The read is: `cfg.get("approvals", {}).get("destructive_slash_confirm", DEFAULT_CONFIG["approvals"]["destructive_slash_confirm"])`, importing `DEFAULT_CONFIG` from `hermes_cli.config` so that `config.py` stays the single owner of the default. If the value is false, call `proceed()` and stop.
2. If `app.query(MessagePanel)` is empty (D4), call `proceed()` and stop.
3. Otherwise get `InterruptOverlay` with `app.query_one`. On `NoMatches`, log with `_log.warning(..., exc_info=True)`, call `proceed()`, and stop. (A missing overlay must not block the command.)
4. Check in this order. (a) If a SLASH_CONFIRM prompt is open or queued (derived from overlay state: `ov.current_kind == InterruptKind.SLASH_CONFIRM` or `ov._queue` holds a SLASH_CONFIRM payload; no stored flag), flash `"A confirmation is already open"` at 2.0 s, stop, and queue nothing. (b) Otherwise, if `len(ov._queue)` equals `_MAX_QUEUE_DEPTH`, flash "Too many pending prompts" at 2.0 s, stop, and queue nothing. (c) Otherwise present `make_slash_confirm_payload(command, detail, on_resolve)` with `replace=False`. A prompt queued behind another interrupt (such as an agent approval) starts its 30 s countdown only when it becomes current. Step (b) exists because `present` drops the oldest queued payload when the queue is full (`interrupt.py:332-336`) and resolves it as cancelled, which could cancel an agent approval. A full queue implies a current payload.
5. `on_resolve(value)`:
   - `"once"`: call `proceed()`.
   - `"always"`: call `save_config_value("approvals.destructive_slash_confirm", False)` (the `cli` function from rule 1). If it returns false, call `app._flash_hint("Could not save the opt-out; proceeding once", 3.0, level=_WARN)`. Then call `proceed()`.
   - `"cancel"` or `"__cancel__"` or `""`: call `app._flash_hint(f"/{command} cancelled", 2.0)`. Do not call `proceed()`.
6. `/clear` branch: replace the body of the `if stripped == "/clear":` block so the existing guard-and-worker code becomes the `proceed` callable. Detail text: `"Clears the screen and starts a new session. The conversation is lost."`
7. `/new` branch: match when `resolve_command(cmd_parts[0])` returns the command named `new`, so `/reset` and `/reset <name>` take this branch. `proceed` is a named inner function that flashes `"✨  New session started"` (2.0 s) and puts `text` on `app.cli._pending_input`. The branch returns `True`. Order inside `proceed`: check `_pending_input` first (rule 8); flash "✨  New session started" only after the put succeeds. The old path (`dispatch_input_submitted` after the `handle_tui_command` call at `keys.py:627`) also validated the slash command (always valid for `/new` and `/reset`) and moved attached images into the payload; `proceed` queues `text` only, and attached images stay attached for the next message. This difference is intended. Detail text: `"Starts a new session. The current conversation is lost."` The forwarded text goes to `HermesCLI.process_command`, not back to `handle_tui_command`, so it cannot loop.
   - Title argument: the branch covers `/new` and `/new <name>`. `proceed` queues the full original `text`, so the name reaches `process_command` unchanged and the CLI applies the title (`79ff9d315f3`). Do not parse, trim, or validate the name in this branch; the CLI owns title rules.
   - The detail text does not include the name. This avoids Rich markup in user text inside the overlay.
   - If the user chooses `cancel`, nothing is queued, so no title is set.
   - The `✨  New session started` flash fires before the CLI validates the title. If the CLI rejects the name, it prints the reason through `_cprint`; this spec does not change that. The flash text stays as is.
   - D4 applies to `/new <name>` too: with no `MessagePanel`, `proceed` runs at once with the full text.
8. If `app.cli` has no `_pending_input` (checked with `hasattr`, as `keys.py:695` and `:715` do), `proceed` for `/new` logs `_log.warning` and flashes `"/new unavailable"`.

### Existing tests that change

`tests/tui/test_slash_command_overlays.py` asserts `handle_tui_command("/new")` returns `False` in `test_new_flashes_and_forwards` (assert at line 400) and `test_known_cli_command_no_flash_hint` (assert at line 725). After this change the branch returns `True`. Task SC-2 updates both assertions to `True`. Neither test patches `cli.load_cli_config` or asserts `_pending_input` today, so SC-2 adds both to each test: the patch returns an empty dict, so the real user config is never read, and the assertion expects one `_pending_input.put("/new")` call. The fixture `_make_app` builds `cli = MagicMock()`, so `hasattr(cli, "_pending_input")` is true and rule 8 does not fire. It has no `MessagePanel`, so D4 applies and `proceed` runs at once: the tests assert the return value `True`, the "New session started" flash, and one `_pending_input.put("/new")` call. Add this file to the targeted runs.

Other existing tests also call `/clear` through `handle_tui_command` without a gate patch: `tests/tui/test_slash_command_dispatch.py` (`test_tui_handled_clear_dispatches`) and `tests/tui/test_slash_command_overlays.py` (lines 415 and 434). Task SC-2 patches `cli.load_cli_config` (empty dict) in those tests too, so they do not read the developer's real config.

- `tests/tui/test_slash_command_dispatch.py::test_registry_aliases_no_unknown_flash` loops over `/reset` and asserts the result is `False`. SC-2 rule 7 makes `/reset` (an alias of `/new`) return `True`, so SC-2 removes `/reset` from the `False` loop, asserts `True` for it in the same test or a new one, and patches `cli.load_cli_config` to return an empty dict, as for the two tests above.

### Callers of `handle_tui_command`

`dispatch_input_submitted` is the main caller. `SessionOverlay.action_new_session` (`overlays/_legacy.py:373`) also calls `handle_tui_command("/new")` and ignores the return value. After this change that button shows the confirm, and `once` queues `/new`. Before, it only flashed. This side effect is accepted and unverified (OD-2).

### Behavior table

| Command | Gate | Panels | Overlay | Result |
|---------|------|--------|---------|--------|
| `/clear` | on | ≥1 | present | prompt; `once` → clear runs |
| `/clear` | on | 0 | present | clear runs at once, no prompt |
| `/clear` | off | ≥1 | present | clear runs at once |
| `/clear` | on | ≥1 | missing | warning logged; clear runs |
| `/new` | on | ≥1 | present | prompt; `once` → hint + text queued |
| `/reset` | on | ≥1 | present | same as `/new` (resolved through `resolve_command`) |
| `/reset` | on | ≥1 | present | `cancel` → hint "/reset cancelled"; nothing queued |
| `/clear` | on | ≥1 | present, `_clear_animation_in_progress` true | `once` → no worker starts (existing guard); no extra flash |
| `/clear` | on | ≥1 | present, overlay queue full | flash "Too many pending prompts"; nothing queued or cancelled |
| any | on | ≥1 | present | Esc (`"__cancel__"`) → cancel path |
| `/clear` | on | ≥1 | present, prompt open | second `/clear` or `/new` flashes "A confirmation is already open"; nothing queued |
| `/new` | on | ≥1 | present | `cancel` → hint "/new cancelled"; nothing queued |
| `/new Refactor auth` | on | ≥1 | present | prompt; `once` → hint + full text `/new Refactor auth` queued |
| `/new Refactor auth` | on | ≥1 | present | `cancel` → nothing queued; title not set |
| `/new Refactor auth` | on | 0 | present | text queued at once, no prompt (`test_new_with_name_empty_conversation_queues_full_text`) |
| `/new` | off | ≥1 | present | text queued at once, no prompt (`test_new_gate_off_skips_prompt`) |
| any | on | ≥1 | present | `always` → config written, then proceed |
| `/new` | on | 0 | present | text queued at once, no prompt |
| `/new` | on | ≥1 | agent running | prompt; `once` → text queued, agent not interrupted |
| `/new` | on | ≥1 | present, `_pending_input` missing | `proceed` logs a warning and flashes "/new unavailable" |
| any | on | ≥1 | present | `always`, save returns false → warning flash, then proceed |
| any | on | ≥1 | present | timeout (`""`) → cancel path |

### Acceptance criteria

Each row is one criterion. The Tests column names the tests that prove it.

| ID | Precondition | Action (real entry point `handle_tui_command`) | Result | Fail if | Tests |
|----|--------------|------|--------|---------|-------|
| SC-2-AC1 | `/clear`, gate on, one `MessagePanel` | `handle_tui_command("/clear")` | returns `True`; kind is SLASH_CONFIRM; no clear worker started | a worker starts before the choice | `test_clear_prompts_before_running` |
| SC-2-AC2 | same prompt shown | choose `once` | the clear worker starts exactly once | 0 or 2 starts | `test_clear_once_runs_worker_once` |
| SC-2-AC3 | same prompt shown | choose `cancel` | no worker; flash "/clear cancelled" | a worker starts or no flash | `test_clear_cancel_keeps_conversation` |
| SC-2-AC4 | gate false | `/clear` or `/new` | runs at once, no prompt | a prompt shows | `test_clear_gate_off_skips_prompt`, `test_new_gate_off_skips_prompt` |
| SC-2-AC5 | no `MessagePanel` | `/clear`, `/new`, `/new Refactor auth` | runs at once with the full text queued for `/new`, no prompt | a prompt shows or the name is lost | `test_clear_empty_conversation_skips_prompt`, `test_new_empty_conversation_queues_without_prompt`, `test_new_with_name_empty_conversation_queues_full_text` |
| SC-2-AC6 | `/new` prompt shown, fake `cli` with a `_pending_input` queue | choose `once` (also for `/new Refactor auth`) | exactly the original text is queued once; flash "New session started" | wrong or no text queued | `test_new_once_queues_text_for_cli`, `test_new_with_name_queues_full_text` |
| SC-2-AC7 | `/new` or `/reset` prompt shown | choose `cancel` | nothing queued; flash "/{command} cancelled" | anything queued or wrong flash | `test_new_cancel_flashes_and_queues_nothing`, `test_new_with_name_cancel_queues_nothing`, `test_reset_cancel_queues_nothing` |
| SC-2-AC8 | `/reset` typed | `handle_tui_command("/reset")` | same prompt as `/new`, resolved through `resolve_command`; `once` queues `/reset` | no prompt or a string-equality match | `test_reset_alias_prompts_like_new` |
| SC-2-AC9 | prompt shown | choose `always`; then a failing `save_config_value` | opt-out saved then the command proceeds; on save failure a warning flash then it proceeds | no save call, no proceed, or no warning | `test_always_persists_opt_out`, `test_always_save_failure_warns_then_proceeds` |
| SC-2-AC10 | prompt shown | resolve with `""` (timeout) or `"__cancel__"` (Esc) | cancel path: flash, no worker, nothing queued | the command runs | `test_timeout_resolution_cancels_command`, `test_escape_resolution_cancels_command` |
| SC-2-AC11 | agent running; or `cli` without `_pending_input` | `/new`, choose `once` | queued without interrupt; or warning log and only the "/new unavailable" flash | interrupt called, or both flashes | `test_new_while_agent_running_queues_without_interrupt`, `test_new_without_pending_input_flashes_unavailable` |
| SC-2-AC12 | a prompt open, or the overlay queue full, or `_clear_animation_in_progress` true | second `/clear` or `/new`; `once` with the guard set | no second prompt; "Too many pending prompts" with a full queue and no queued interrupt cancelled; no second worker | a second prompt, a cancelled approval, or a second worker | `test_second_destructive_command_ignored_while_prompt_open`, `test_second_new_ignored_while_prompt_open`, `test_prompt_not_shown_when_overlay_queue_full`, `test_clear_once_with_reentry_guard_starts_no_second_worker` |
| SC-2-AC13 | no `InterruptOverlay` in the DOM | `/clear` | a warning is logged and the clear runs | the command is blocked | `test_regression_missing_overlay_does_not_block_clear` |
| SC-2-AC14 | `approvals` not a dict, or `load_cli_config` raises | `/clear` | prompt shows; warning logged | the command runs unprompted | `test_gate_read_failure_treated_as_on` |

### Tests (26)

- `test_clear_prompts_before_running` — `/clear` shows the confirm and starts no worker, so the conversation is safe until the user chooses.
- `test_clear_once_runs_worker_once` — `once` starts the clear worker once.
- `test_clear_cancel_keeps_conversation` — `cancel` starts no worker and flashes "/clear cancelled".
- `test_clear_gate_off_skips_prompt` — with the gate false, `/clear` runs at once (the "Always Approve" promise).
- `test_clear_empty_conversation_skips_prompt` — with no `MessagePanel`, no prompt shows (D4).
- `test_new_once_queues_text_for_cli` — `once` puts `/new` into `cli._pending_input` exactly once.
- `test_reset_alias_prompts_like_new` — `/reset` shows the same confirm as `/new` and, after `once`, queues the text `/reset`; the alias is resolved through `resolve_command`, not by string equality.
- `test_always_persists_opt_out` — `always` calls `save_config_value("approvals.destructive_slash_confirm", False)` and then proceeds.
- `test_new_with_name_queues_full_text` — `once` on `/new Refactor auth` queues exactly `/new Refactor auth`, so the CLI can set the title and the user's name is not lost.
- `test_new_with_name_cancel_queues_nothing` — `cancel` on `/new Refactor auth` queues nothing, so no title is set on a session that was never started.
- `test_second_destructive_command_ignored_while_prompt_open` — a second `/clear` while a prompt is open starts no second prompt, so one `once` cannot clear twice.
- `test_new_empty_conversation_queues_without_prompt` — with no `MessagePanel`, `/new` queues at once (D4).
- `test_new_while_agent_running_queues_without_interrupt` — `once` queues the text and does not call `agent.interrupt` (D5).
- `test_new_without_pending_input_flashes_unavailable` — rule 8: a `cli` without `_pending_input` yields a warning log and only the "/new unavailable" flash, not "New session started".
- `test_always_save_failure_warns_then_proceeds` — a false `save_config_value` result flashes the warning and still proceeds.
- `test_timeout_resolution_cancels_command` — resolving `""` through SC-2 flashes "/clear cancelled" and starts no worker.
- `test_reset_cancel_queues_nothing` — `cancel` on `/reset` flashes "/reset cancelled" and queues nothing.
- `test_escape_resolution_cancels_command` — resolving `"__cancel__"` through SC-2 flashes "/clear cancelled" and starts no worker.
- `test_prompt_not_shown_when_overlay_queue_full` — with the overlay queue at `_MAX_QUEUE_DEPTH`, `/clear` flashes "Too many pending prompts" and cancels no queued interrupt.
- `test_clear_once_with_reentry_guard_starts_no_second_worker` — with `_clear_animation_in_progress` true, `once` starts no worker.
- `test_new_cancel_flashes_and_queues_nothing` — `cancel` on `/new` flashes "/new cancelled" and queues nothing (table row `/new` cancel).
- `test_second_new_ignored_while_prompt_open` — a second `/new` while a prompt is open flashes "A confirmation is already open" and queues nothing.
- `test_new_with_name_empty_conversation_queues_full_text` — with no `MessagePanel`, `/new Refactor auth` queues the full text at once (D4 plus title).
- `test_new_gate_off_skips_prompt` — with the gate false, `/new` queues at once; rule 1 covers both commands.
- `test_gate_read_failure_treated_as_on` — a non-dict `approvals` or a raising `load_cli_config` shows the prompt and logs a warning.
- `test_regression_missing_overlay_does_not_block_clear` — with no `InterruptOverlay` in the DOM, `/clear` still runs and a warning is logged.

---

## Implementation order

| Task ID | Criterion | Depends on | Bounded change | State | Verification | Evidence or blocker |
|---------|-----------|------------|----------------|-------|--------------|---------------------|
| SC-1-T1 | SC-1-AC1..AC6 | none | Add the kind, payload, renderer, key routing, and countdown | complete | `test_slash_confirm.py::TestSlashConfirmOverlay`, expected 5 pass | [Passing scoped checks](slash-confirm-verification/SUMMARY.md) |
| SC-2-T1 | SC-2-AC1..AC14 | SC-1-T1 | Add `_confirm_destructive` and the two call sites; update the existing tests that call `/clear` or `/new` | complete | `test_slash_confirm.py::TestDestructiveSlashGate`, expected 26 pass; plus `tests/tui/test_slash_command_overlays.py` and `tests/tui/test_slash_command_dispatch.py` | [Passing scoped checks](slash-confirm-verification/SUMMARY.md) |

## Open decisions

- OD-1 (owner: user): draft a "Modals and interrupts" concept doc. Does not block this spec.
- OD-2 resolved under the user's instruction to fix all findings with approvals
  granted: retain D5 and SC-2-AC11. A confirmed send-now `/new` queues without
  interrupting; the session overlay's New button uses the same confirmation.
  Cancellation queues nothing. This explicit exception applies only to the
  confirmation path; the composer spec owns other send-now submissions.

## Rollout and recovery

"Always Approve" writes `approvals.destructive_slash_confirm: false` to user config. To undo it, set the key to `true` in `~/.hermes/config.yaml`. To roll back the code, revert the implementation commit; no schema or stored data changes.

## Out of scope

- Classic CLI (`cli.py`). `_confirm_destructive_slash` is dead code there. Report it; do not change it.
- `/undo`, `/retry`, `/rollback`.
- A new env var opt-out for the Textual app, and the stale `HERMES_TUI_NO_CONFIRM` comment in `hermes_cli/config.py:1650` (report only).

## Verification

Targeted tests only (never `tests/tui/` whole): `tests/tui/test_slash_confirm.py`, `tests/tui/test_invariants.py`, plus `tests/tui/test_slash_command_overlays.py`, `tests/tui/test_interrupt.py`, `tests/tui/test_interrupt_overlay.py`, and `tests/tui/test_interrupt_overlay_focus_restore.py` for the renderer and selection maps, run with `scripts/run_tests.sh`. Run `ruff check --select=F841,F821,F811 hermes_cli/tui/` before commit. Pilot cannot prove real terminal focus behavior; mark focus-restore criteria unverified unless checked in a real terminal.

## Verification evidence

| Criterion | Result | Tested revision | Environment | Command or procedure | Evidence | Skipped checks and next action |
|---|---|---|---|---|---|---|
| SC-1-AC1 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-1-AC2 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-1-AC3 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-1-AC4 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-1-AC5 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-1-AC6 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC1 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC2 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC3 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC4 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC5 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC6 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC7 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC8 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC9 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC10 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC11 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC12 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC13 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |
| SC-2-AC14 | passed | `7b0b2fd1bd5` plus implementation diff | Python 3.11.13, Linux | See evidence mapping | [Verification](slash-confirm-verification/SUMMARY.md) | No acceptance checks skipped; baseline regressions remain |

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the changed issue IDs, and mark their evidence unverified. Editorial fixes do not reset approval.

## Test file layout

```python
# tests/tui/test_slash_confirm.py

class TestSlashConfirmOverlay: ...   # 5 tests (SC-1)
class TestDestructiveSlashGate: ...  # 26 tests (SC-2)
# Total: 31 tests
```

## Review closure — 2026-10-17

Pass 12 reports zero findings. Implementation is not started; acceptance is unverified.
The [continuation record](2026-10-17-spec-review-continuation-plan.md) owns review evidence.

## Implementation result — 2026-10-17

Both execution tasks are complete. All acceptance criteria pass scoped tests
and the required real-terminal focus check. The verification record owns test
counts, baseline failures, the corrected import invariant, and remaining limits.
[Verification evidence](slash-confirm-verification/SUMMARY.md).
