# TUI — Destructive slash command confirm Spec

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-11
**Branch base:** `feat/textual-migration`
**Addresses:** upstream commit `054f568578` (slash confirm modal), ledger section "Non-UI and `cli.py` re-check 2026-10-11"
**Test file:** `tests/tui/test_slash_confirm.py`
**Estimated tests:** 15

---

## Summary

The Textual app runs `/clear` and `/new` (alias `/reset`) at once and discards the conversation without a prompt. Upstream added a three-choice confirm (Approve Once, Always Approve, Cancel) gated by `approvals.destructive_slash_confirm`. This spec adds that confirm to the Textual app as a new `InterruptKind.SLASH_CONFIRM` on the existing `InterruptOverlay`. `/undo` already has its own confirm (`InterruptKind.UNDO`) and is out of scope. No new overlay class is added.

Concept doc: `docs/concept.md` does not cover this surface (it covers tool blocks). Modal rules come from the modal arbiter (`il-m1`) and the `InterruptOverlay` variants in `hermes_cli/tui/overlays/interrupt.py`.

Facts found while drafting (verified 2026-10-11):

- `cli.py:12062` `_confirm_destructive_slash` has zero callers. Classic CLI `/clear` (`cli.py:10215`) and `/new` (`cli.py:10335`) also run without a confirm. This spec does not change classic CLI.
- Since commit `79ff9d315f3` (2026-10-11), `/new <name>` sets the new session's title: `HermesCLI.process_command` splits off the name and calls `new_session(title=...)`. A rejected title (invalid, empty after cleanup, or in use) prints the reason through `_cprint` and the session stays untitled. The Textual branch at `services/commands.py:~366` already matches `cmd_parts[0] == "/new"`, so `/new <name>` reaches it. `stripped` is alias-resolved (`services/commands.py:~96`), so `/reset <name>` arrives as `/new <name>`.
- `approvals.destructive_slash_confirm` is read only in `cli.py:12087` and written in `cli.py:12120`. It has no default in `DEFAULT_CONFIG` (`hermes_cli/config.py:1623` `approvals` block has `mode`, `timeout`, `cron_mode`).

## Note for the next agent

No concept doc covers modals and interrupts. `docs/composer-concept.md` is the nearest doc, but it does not own `InterruptOverlay`. Before you review or implement this spec, tell the user this gap exists. Recommend drafting a short "Modals and interrupts" concept doc: the `InterruptKind` variants, the `il-m1` modal arbiter rules, and the `InterruptPayload` contract. Add the doc to the "Concept docs" table in `AGENTS.md`. Draft it only after the user approves. Do not write it unasked. Per `.claude/CLAUDE.md`, the user must approve any new concept clause before writing starts.

## Decisions (D1, D2, D4, D5 confirmed by the user 2026-10-11; D3 changed by the user)

| # | Question | Default in this spec |
|---|----------|----------------------|
| D1 | Which commands | `/clear` and `/new` (including alias `/reset`). Not `/undo`, `/retry`, `/rollback`. |
| D2 | Keep "Always Approve" | Yes. It writes `approvals.destructive_slash_confirm: false`. |
| D3 | Timeout | User chose 2026-10-11: auto-cancel after 30 s. Same result as `cancel` (hint "/clear cancelled" or "/new cancelled"). Esc cancels at once. The timer must use the monotonic clock (one process, not restart-safe by design). Mechanism: reuse the overlay countdown (SC-1 fix 5). |
| D4 | Empty conversation | No prompt when no `MessagePanel` exists. The command runs at once. |
| D5 | Agent running | The prompt still shows. The existing behavior after confirm is unchanged. |

---

## SC-1 — Add `SLASH_CONFIRM` kind and payload

### Problem

`InterruptKind` (`overlays/interrupt.py:61`) has no kind for a plain three-choice confirm. `APPROVAL` is tied to `ChoiceOverlayState` and a countdown. `MERGE_CONFIRM` is tied to a session ID and diff stat.

### Fix

1. In `overlays/interrupt.py`, add `SLASH_CONFIRM = "slash-confirm"` to `InterruptKind`.
2. In the renderer map (`overlays/interrupt.py:~759`), map `InterruptKind.SLASH_CONFIRM` to a new method `_render_slash_confirm`. It renders like `_render_approval` without the diff area. The countdown strip shows (D3). Title is `payload.title`, subtitle is `payload.subtitle`, choices come from `payload.choices`.
3. In the selection map (`overlays/interrupt.py:~1222`), add `InterruptKind.SLASH_CONFIRM: "slash-confirm-choices"`.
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

5. Add `InterruptKind.SLASH_CONFIRM` to `_COUNTDOWN_ALLOWED` (`overlays/interrupt.py`). Define `SLASH_CONFIRM_TIMEOUT_S: float = 30.0` once in `overlays/_adapters.py`; tests import it. On expiry `_tick_countdown` calls `dismiss_current("")`, which resolves `on_resolve("")`. SC-2 maps `""` to cancel, so a timeout cancels the command. `present()` sets `payload.deadline` from the monotonic clock, so no new timer exists. Update the module docstring (`overlays/interrupt.py:21`): SLASH_CONFIRM now uses a countdown.
6. The double-Enter guard at `overlays/interrupt.py:1239` applies only to `is_destructive` choices. Leave all three choices with `is_destructive=False`.

### Behavior table

| Input | Condition | `on_resolve` value |
|-------|-----------|--------------------|
| Enter on Approve Once | any | `"once"` |
| Enter on Always Approve | any | `"always"` |
| Enter on Cancel | any | `"cancel"` |
| Esc | overlay current | `"__cancel__"` (the existing `dismiss_current` value) |

### Acceptance criteria

- Precondition: a mounted `HermesApp` and a `MessagePanel` exist. Action: `ov.present(make_slash_confirm_payload("clear", "d", cb))`. Result: `ov.current_kind == InterruptKind.SLASH_CONFIRM` and the selected choice is `cancel`. Fail if the kind or selection differs. Verification: Pilot test `test_slash_confirm_payload_defaults_to_cancel`.
- Precondition: the overlay shows the payload. Action: press `enter`. Result: `cb` is called once with `"cancel"` and the overlay is dismissed. Fail if `cb` is not called once. Verification: Pilot test.

### Tests (4)

- `test_slash_confirm_auto_cancels_after_timeout` — with `deadline` forced into the past, one `_tick_countdown` resolves `""` and dismisses the overlay, so an unattended prompt never destroys the conversation.
- `test_slash_confirm_payload_defaults_to_cancel` — default selection is `cancel`, so a stray Enter cannot destroy the conversation.
- `test_slash_confirm_enter_on_cancel_resolves_cancel` — Enter resolves `"cancel"` and dismisses the overlay.
- `test_slash_confirm_escape_resolves_cancel_value` — Esc resolves `"__cancel__"` and the focus returns to `HermesInput`.

---

## SC-2 — Gate `/clear` and `/new` in `handle_tui_command`

### Problem

`services/commands.py:345` starts `handle_clear_tui` at once. `services/commands.py:367` flashes "New session started" and returns `False`, so `dispatch_input_submitted` forwards the text to `app.cli._pending_input` (`services/keys.py:~722`).

### Fix

In `services/commands.py` add one method and call it from the two branches:

```python
def _confirm_destructive(self, command: str, detail: str, proceed: Callable[[], None]) -> bool:
    """Return True when the command was handled here (prompt shown or skipped by D4/gate).

    Calls ``proceed`` immediately when the gate is off or no MessagePanel exists.
    """
```

Rules:

1. Read the gate with `hermes_cli.config.load_config()`: `cfg.get("approvals", {}).get("destructive_slash_confirm", True)`. If the value is false, call `proceed()` and return `True`.
2. If `app.query(MessagePanel)` is empty (D4), call `proceed()` and return `True`.
3. Otherwise get `InterruptOverlay` with `app.query_one`. On `NoMatches`, log with `_log.warning(..., exc_info=True)`, call `proceed()`, and return `True`. (A missing overlay must not block the command.)
4. Present `make_slash_confirm_payload(command, detail, on_resolve)` with `replace=False`.
5. `on_resolve(value)`:
   - `"once"`: call `proceed()`.
   - `"always"`: call `save_config_value("approvals.destructive_slash_confirm", False)`. If it returns false, call `app._flash_hint("Could not save the opt-out; proceeding once", 3.0, level=_WARN)`. Then call `proceed()`.
   - `"cancel"` or `"__cancel__"` or `""`: call `app._flash_hint(f"/{command} cancelled", 2.0)`. Do not call `proceed()`.
6. `/clear` branch: replace the body of the `if stripped == "/clear":` block so the existing guard-and-worker code becomes the `proceed` callable. Detail text: `"Clears the screen and starts a new session. The conversation is lost."`
7. `/new` branch (also reached by `/reset`, because `parse_slash_command` resolves aliases to the canonical name): `proceed` is `lambda: (app._flash_hint("✨  New session started", 2.0), app.cli._pending_input.put(text))`. The branch returns `True`. Detail text: `"Starts a new session. The current conversation is lost."` The forwarded text goes to `HermesCLI.process_command`, not back to `handle_tui_command`, so it cannot loop.
   - Title argument: the branch covers `/new` and `/new <name>`. `proceed` queues the full original `text`, so the name reaches `process_command` unchanged and the CLI applies the title (`79ff9d315f3`). Do not parse, trim, or validate the name in this branch; the CLI owns title rules.
   - The detail text does not include the name. This avoids Rich markup in user text inside the overlay.
   - If the user chooses `cancel`, nothing is queued, so no title is set.
   - The `✨  New session started` flash fires before the CLI validates the title. If the CLI rejects the name, it prints the reason through `_cprint`; this spec does not change that. The flash text stays as is.
   - D4 applies to `/new <name>` too: with no `MessagePanel`, `proceed` runs at once with the full text.
8. If `app.cli` has no `_pending_input`, `proceed` for `/new` logs `_log.warning` and flashes `"/new unavailable"`.

### Behavior table

| Command | Gate | Panels | Overlay | Result |
|---------|------|--------|---------|--------|
| `/clear` | on | ≥1 | present | prompt; `once` → clear runs |
| `/clear` | on | 0 | present | clear runs at once, no prompt |
| `/clear` | off | ≥1 | present | clear runs at once |
| `/clear` | on | ≥1 | missing | warning logged; clear runs |
| `/new` | on | ≥1 | present | prompt; `once` → hint + text queued |
| `/reset` | on | ≥1 | present | same as `/new` |
| `/new` | on | ≥1 | present | `cancel` → hint "/new cancelled"; nothing queued |
| `/new Refactor auth` | on | ≥1 | present | prompt; `once` → hint + full text `/new Refactor auth` queued |
| `/new Refactor auth` | on | ≥1 | present | `cancel` → nothing queued; title not set |
| `/new Refactor auth` | on | 0 | present | text queued at once, no prompt |
| any | on | ≥1 | present | `always` → config written, then proceed |

### Acceptance criteria

- Precondition: `HermesApp` with one `MessagePanel`; config gate default. Action: `handle_tui_command("/clear")`. Result: returns `True`; `InterruptOverlay.current_kind == SLASH_CONFIRM`; `handle_clear_tui` not yet started. Fail if the clear worker starts before the choice. Verification: Pilot test.
- Precondition: same. Action: choose `once`. Result: the clear worker starts exactly once. Fail if it starts 0 or 2 times. Verification: Pilot test with a patched `handle_clear_tui`.
- Precondition: `/new` prompt shown. Action: choose `cancel`. Result: `app.cli._pending_input` stays empty. Fail if any item is queued. Verification: Pilot test with a fake `cli` object.

### Tests (11)

- `test_clear_prompts_before_running` — `/clear` shows the confirm and starts no worker, so the conversation is safe until the user chooses.
- `test_clear_once_runs_worker_once` — `once` starts the clear worker once.
- `test_clear_cancel_keeps_conversation` — `cancel` starts no worker and flashes "/clear cancelled".
- `test_clear_gate_off_skips_prompt` — with the gate false, `/clear` runs at once (the "Always Approve" promise).
- `test_clear_empty_conversation_skips_prompt` — with no `MessagePanel`, no prompt shows (D4).
- `test_new_once_queues_text_for_cli` — `once` puts `/new` into `cli._pending_input` exactly once.
- `test_reset_alias_prompts_like_new` — `/reset` shows the same confirm as `/new`.
- `test_always_persists_opt_out` — `always` calls `save_config_value("approvals.destructive_slash_confirm", False)` and then proceeds.
- `test_new_with_name_queues_full_text` — `once` on `/new Refactor auth` queues exactly `/new Refactor auth`, so the CLI can set the title and the user's name is not lost.
- `test_new_with_name_cancel_queues_nothing` — `cancel` on `/new Refactor auth` queues nothing, so no title is set on a session that was never started.
- `test_regression_missing_overlay_does_not_block_clear` — with no `InterruptOverlay` in the DOM, `/clear` still runs and a warning is logged.

---

## Implementation order

1. SC-1 first — SC-2 depends on the kind, payload, and renderer.
2. SC-2 second — adds the gate and the two call sites.

## Out of scope

- Classic CLI (`cli.py`). `_confirm_destructive_slash` is dead code there. Report it; do not change it.
- `/undo`, `/retry`, `/rollback`.
- A `DEFAULT_CONFIG` entry for `approvals.destructive_slash_confirm`. The code default is `True` when the key is absent. Adding the key to `hermes_cli/config.py` would be a separate change; if added, `config.py` becomes the single owner of the default and `commands.py` must read it from there.

## Verification

Targeted tests only (never `tests/tui/` whole): `tests/tui/test_slash_confirm.py`, `tests/tui/test_invariants.py`, plus the existing interrupt-overlay test files for the renderer and selection maps. Run `ruff check --select=F841,F821,F811 hermes_cli/tui/` before commit. Pilot cannot prove real terminal focus behavior; mark focus-restore criteria unverified unless checked in a real terminal.

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the changed issue IDs, and mark their evidence unverified. Editorial fixes do not reset approval.

## Test file layout

```python
# tests/tui/test_slash_confirm.py

class TestSlashConfirmOverlay: ...   # 4 tests (SC-1)
class TestDestructiveSlashGate: ...  # 11 tests (SC-2)
# Total: 15 tests
```
