# Tool Call — Feedback Contract Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** Audit H5, M2, M9 (uniform flash on user actions; race losers; preemption)
**Test file:** `tests/tui/test_feedback_contract.py`
**Estimated tests:** ~22

---

## Summary

`FeedbackService` exists and is well-designed, but adoption is uneven. Copy
actions in `_actions.py` flash on the success path but silently return when
content is empty — giving the user no signal that the action was attempted and
found nothing. Cancel races silently lose. Flash preemption discards
lower-priority messages with no trace. This spec defines a uniform contract:
**every user-initiated action that mutates state or copies data MUST flash**
(success or failure); race losers MUST log; preemption MUST be visible in
debug telemetry.

Out of scope: redesigning FeedbackService. Just enforcing the contract at
call sites that violate it.

---

## FC-1 — Copy empty-guard paths return silently

### Problem

`hermes_cli/tui/tool_panel/_actions.py`. All 8 copy actions already call
`_flash_header()` on the success path, but every one silently `return`s when
content is absent:

| Action | Line | Silent-return condition |
|--------|------|------------------------|
| `action_copy_body` | L180 | `not text` (L182-183) |
| `action_copy_err` | L240 | `not payload` (L250-251) |
| `action_copy_paths` | L255 | `not paths` (L257-258) |
| `action_copy_urls` | L377 | `not urls` (L381-382) |
| `action_copy_full_path` | L387 | `not path` (L391-392) |
| `action_copy_ansi` | L307 | falls through to `action_copy_body()` which may silently return |
| `action_copy_invocation` | L272 | assembles text unconditionally — no gap |
| `action_copy_html` | L337 | `not all_rich` returns without flash (L353-354) |

Compare `tools_overlay.py:713` (`action_cycle_sort`) which always flashes
`"sort: {label}"`. Same service, inconsistent contract.

### Fix

In each of the six actions with silent-return guards, replace the bare
`return` (or `return` after a no-op) with a warning flash before returning.
Use the `label` that the action would pass to `_flash_header` on success:

| Action | Guard location | Flash text |
|--------|---------------|------------|
| `action_copy_body` | L182-183 | `"body: nothing to copy"` |
| `action_copy_err` | L250-251 | `"stderr: nothing to copy"` |
| `action_copy_paths` | L257-258 | `"paths: nothing to copy"` |
| `action_copy_urls` | L381-382 | `"URLs: nothing to copy"` |
| `action_copy_full_path` | L391-392 | `"path: nothing to copy"` |
| `action_copy_html` | L353-354 (`not all_rich`) | `"HTML: nothing to copy"` |

Example (same pattern for all six):
```python
if not text:
    self._flash_header("body: nothing to copy", tone="warning")
    return
```

`action_copy_ansi` (L307) is handled transitively: when `all_rich` is None it
falls through to `action_copy_body()` (L324), which after this fix will flash
the warning instead of silently returning. No direct change to `action_copy_ansi`.

`_flash_header` (defined at `_actions.py:167`) already calls
`self.app.feedback.flash(f"tool-header::{self.id}", ...)` — no direct calls
to the service are needed.

### Tests (8)

- `test_copy_body_flashes_on_success` — asserts `_flash_header` called with `"copied text"` prefix
- `test_copy_body_flashes_nothing_when_empty` — asserts warning flash when `copy_content()` returns `""`
- `test_copy_err_flashes_on_success` — asserts `_flash_header("copied stderr")`
- `test_copy_err_flashes_nothing_when_no_payload` — asserts warning flash when `rs.stderr_tail` is empty and actions list empty
- `test_copy_paths_flashes_nothing_when_empty` — asserts warning flash when `_result_paths_for_action()` returns `[]`
- `test_copy_urls_flashes_nothing_when_empty` — asserts warning flash when artifact list has no URL kinds
- `test_copy_full_path_flashes_nothing_when_no_path` — asserts warning flash when `_full_path` is falsy
- `test_copy_html_flashes_nothing_when_no_rich` — asserts warning flash when `all_rich` is None/empty and block has no `CopyableRichLog`

---

## FC-2 — Cancellation race silently lost

### Problem

`hermes_cli/tui/services/tools.py:604`. `_terminalize_tool_view`
short-circuits at L637-640 if view is already in a terminal state:

```python
_terminal = (ToolCallState.DONE, ToolCallState.ERROR,
             ToolCallState.CANCELLED, ToolCallState.REMOVED)
if view is not None and prev_state in _terminal:
    return view
```

Idempotent and correct. But if `complete_tool_call()` and `cancel_tool_call()`
race, the loser returns with no log, no flash. User Esc-cancel during
completion gets eaten silently.

### Fix

In `_terminalize_tool_view`, when short-circuiting on already-terminal (before
the existing `return view` at L640):

```python
if prev_state != terminal_state:
    _log.debug("terminalize race: view already %s, ignoring %s", prev_state, terminal_state)
    if terminal_state == ToolCallState.CANCELLED and prev_state in (
        ToolCallState.DONE, ToolCallState.ERROR
    ):
        panel = self._panel_for_block(view.block) if view is not None and view.block is not None else None
        if panel is not None and getattr(panel, "is_mounted", False):
            panel._flash_header(f"cancel ignored: tool already {prev_state.value}", tone="warning")
return view
```

The `prev_state != terminal_state` guard prevents the debug log on idempotent re-calls (e.g., DONE→DONE during cleanup sweeps).

`_panel_for_block` (L730) is already used in Step 10 of the same method to
reach the enclosing `ToolPanel` / `ChildPanel` / `SubAgentPanel`, which carry
`_flash_header`.

Other race directions (DONE losing to CANCELLED, REMOVED colliding with
anything, etc.) get the debug log but no flash since the user didn't actively
request.

### Behavior table

| Existing state | Requested terminal | Log | User flash |
|----------------|--------------------|-----|------------|
| DONE | CANCELLED | debug | yes (tone="warning") |
| ERROR | CANCELLED | debug | yes (tone="warning") |
| CANCELLED | DONE | debug | no |
| CANCELLED | ERROR | debug | no |
| DONE | ERROR | debug | no |
| REMOVED | any | debug | no |
| any | same state | no | no (idempotent re-call) |

### Tests (6)

- `test_cancel_after_done_logs_debug` — asserts `_log.debug` called with "terminalize race"
- `test_cancel_after_done_flashes_user` — asserts `_flash_header` called with "cancel ignored: done"
- `test_cancel_after_error_flashes_user` — asserts `_flash_header` called with "cancel ignored: error"
- `test_done_after_cancelled_logs_no_flash` — asserts log call but no `_flash_header`
- `test_removed_state_logs_no_flash` — asserts log but no flash when existing=REMOVED
- `test_idempotent_recall_no_log` — asserts no log and no flash when requested == existing state

---

## FC-3 — Flash preemption silent

### Problem

`hermes_cli/tui/services/feedback.py:266–279`. Lower-priority flash blocked
when higher-priority is active on the same channel. No log, no telemetry.
User presses key, expects feedback, sees nothing because a CRITICAL message
is camped on the channel.

### Fix

**3a. Telemetry.** When a flash is preempted (lower-priority path, line 278),
emit:

```python
_log.debug(
    "flash preempted: incoming=%r (p=%s) blocked by current=%r (p=%s)",
    message, priority,
    existing.message, existing.priority,
)
```

(`message` and `priority` are the `flash()` method's own parameters; `existing`
is `self._active[channel]`.)

No user-visible change at NORMAL/LOW preemption (current behavior correct;
a CRITICAL message *should* hold the channel).

**3b. `would_flash` helper.** Add `FeedbackService.would_flash(channel: str, priority: int) -> bool` — returns `True` if a `flash()` call with that channel and priority would be applied (not blocked). Raises `KeyError` if the channel is not registered (same contract as `flash()`). Copy actions (FC-1) may call it before computing expensive flash text:

```python
if not self.app.feedback.would_flash(f"tool-header::{self.id}", NORMAL):
    # Channel busy with higher priority; ring the terminal bell if configured.
    if self.app._hermes_cfg.get("display", {}).get("feedback", {}).get("bell_on_preempt", False):
        self.app.bell()
```

`display.feedback.bell_on_preempt` must be declared in the `display` defaults
dict in `hermes_cli/config.py` (currently around line 414) as:
`"feedback": {"bell_on_preempt": False}`.

Default: `False` (no bell). User opts in via `config.yaml`.

### Tests (4)

- `test_preempted_flash_logs_debug` — asserts `_log.debug` called when lower-priority flash is blocked
- `test_would_flash_returns_true_when_channel_free` — asserts `True` when no active flash on channel
- `test_would_flash_returns_false_when_busy_higher_priority` — asserts `False` when CRITICAL occupies channel and priority=NORMAL is queried
- `test_bell_on_preempt_disabled_by_default` — asserts `app.bell()` NOT called when config key absent

---

## FC-4 — Action-row and retry actions have partial flash gaps

### Problem

After the fixes above, two narrow gaps remain:

- `action_retry` (`_actions.py:262`) — flashes "no error" (L265) and "retry
  failed" (L270) but has no confirmation flash on the success path (after
  `self.app._svc_commands.initiate_retry()` returns at L268).
- `action_open_url` (`_actions.py:190`) — flashes "opening…" and the error
  path. However, when no URL is found (`not url`, L203-204), the action
  silently returns with no user signal.
- `action_cycle_kind` (`_actions.py:746`) already flashes at L785
  (`"render as: {label}"`). No gap — included here only as a regression
  anchor.

### Fix

In `action_retry`, add after `initiate_retry()`:
```python
self._flash_header("retrying…")
```

In `action_open_url`, replace the silent `return` at L203-204 with:
```python
if not url:
    self._flash_header("no URL in result", tone="warning")
    return
```

Add a meta-test (AST walker) that asserts every `action_*` method in
`_ToolPanelActionsMixin` either contains a call to one of the accepted feedback
names (`_flash_header`, `_flash_hint`, `notify`, `flash_success`), or is in
the explicit exclusion set:

```python
_ACCEPTED_FEEDBACK_CALLS = {"_flash_header", "_flash_hint", "notify", "flash_success"}

_NO_FLASH_ACTIONS = {
    # Navigation — no state mutation, no confirmation needed
    "action_scroll_body_down", "action_scroll_body_up",
    "action_scroll_body_page_down", "action_scroll_body_page_up",
    "action_scroll_body_top", "action_scroll_body_bottom",
    # Overlay toggle — feedback is the overlay appearing/disappearing
    "action_show_help",
    # DOM mutation only, no copy / state change requiring user confirmation
    "action_dismiss_error_banner",
    "action_show_context_menu",
    # OmissionBar controls — expand/collapse are self-evident, no confirmation
    "action_omission_expand",
    "action_omission_collapse",
}
```

Note: `action_copy_output` (L651) and `action_copy_input` (L661) use
`self.app.notify()` as their feedback mechanism; `action_rerun` (L671) uses
`header.flash_success()`. Both are accepted by the meta-test via
`_ACCEPTED_FEEDBACK_CALLS`.

### Tests (4)

- `test_retry_success_flashes_confirmation` — after `initiate_retry()` mock returns normally, asserts `_flash_header("retrying…")`
- `test_open_url_no_url_found_flashes_warning` — when `_result_summary_v4` has no `open_url` action and no URL artifact, asserts warning flash "no URL in result"
- `test_cycle_kind_flash_regression` — asserts `action_cycle_kind` calls `_flash_header` with `"render as: "` prefix (regression guard)
- `test_meta_state_mutating_actions_flash` — AST walker asserts every non-excluded `action_*` method contains a flash call

---

## Implementation order

1. **FC-3** first — telemetry log + `would_flash()` helper. Neither FC-1 nor FC-4 strictly depends on it, but having the helper available prevents re-work.
2. **FC-1** — empty-guard warning flashes in 6 copy actions. Independent of FC-3 for the core fix; the optional bell-on-preempt path in FC-3b is additive.
3. **FC-4** — `action_retry` success flash + `action_open_url` no-URL flash + meta-test.
4. **FC-2** — fully independent (log + panel flash in `services/tools.py`).

---

## Test file layout

```python
# tests/tui/test_feedback_contract.py

class TestFC1CopyActions: ...       # 8 tests
class TestFC2CancellationRace: ...  # 6 tests
class TestFC3Preemption: ...        # 4 tests
class TestFC4OtherActions: ...      # 4 tests
# Total: 22 tests
```
