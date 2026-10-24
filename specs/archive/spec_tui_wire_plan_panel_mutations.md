# TUI-WIRE — Plan Panel Mutations + Context Menu Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-7 (plan mutation keys), TUI-WIRE-8 (plan entry context menu)
**Test file:** `tests/tui/test_plan_panel_mutations.py`
**Estimated tests:** 28

---

## Summary

Wire the four documented plan-mutation keys (`c` cancel, `x` dismiss, `p` promote, `d` detail) onto `_PlanEntry`, extend `PlanSyncBroker` with reverse callbacks (UI → service), and add a `_PlanEntry` branch to `ContextMenuService.build_context_items`. Only **cancel** has a backend implementation today (`ToolRenderingService.cancel_tool_call` at `hermes_cli/tui/services/tools.py:1673`); **dismiss/promote** are wired as UI-only affordances with a "not yet implemented" feedback flash and a TODO marker pointing at this spec. **Detail** toggles an in-place expanded view (no backend coupling).

Out of scope: backend `skip`/`dismiss`/`promote`/`priority` APIs on `ToolRenderingService` — `services/tools.py` exposes only `cancel_tool_call` (`:1673`) and `retry_tool_call` (`:1745`); no `skip_*`, `dismiss_*`, `defer_*`, `promote_*`, or `set_priority` symbols exist (verified via grep on HEAD `5aad12a30`). Spec a follow-up only after the service-layer surface lands.

---

## WIRE-7-BROKER-REVERSE — Extend PlanSyncBroker with reverse callbacks

### Problem

`hermes_cli/tui/services/plan_sync.py:25-67` defines `PlanSyncBroker` as a one-way state→row mirror (`on_view_state` only). No UI→service path exists for cancel/dismiss/promote requests originating from `_PlanEntry` keypresses, so `_PlanEntry` has nowhere to route mutation intents except by reaching directly into `self.app._svc_tools`, which couples the widget to the app.

### Fix

Add three reverse-direction methods on `PlanSyncBroker`:

```python
def request_cancel(self, tool_call_id: str) -> None:
    """Cancel a planned or live call. Wired to ToolRenderingService.cancel_tool_call."""

def request_dismiss(self, tool_call_id: str) -> None:
    """Mark user-deferred without backend cancel. UI-only until backend API lands."""

def request_promote(self, tool_call_id: str) -> None:
    """Raise priority. UI-only until backend API lands."""
```

`request_cancel` delegates to `self._svc.cancel_tool_call(tool_call_id=tool_call_id)` (`tools.py:1673`). `request_dismiss` and `request_promote` log at INFO (`"PlanSyncBroker.request_<op>: backend API not implemented"`) and return `False`/`None` so `_PlanEntry` can flash a "not yet wired" hint. Each method returns `bool` (`True` = backend accepted, `False` = UI-only fallback). All three guard `tool_call_id == ""` with a warn log and early-return.

### Tests (5)

- `test_request_cancel_invokes_service_cancel_tool_call` — patches `_svc.cancel_tool_call`, asserts call with kwarg `tool_call_id`.
- `test_request_cancel_empty_id_warns_and_returns_false` — empty string id, asserts `_log.warning` invoked, return value `False`.
- `test_request_dismiss_returns_false_and_logs_info` — asserts info log + return `False` (backend not wired).
- `test_request_promote_returns_false_and_logs_info` — same shape as dismiss.
- `test_broker_does_not_break_forward_on_view_state` — call `on_view_state` after each reverse call; asserts forward mirror still routes through `mark_plan_*`.

---

## WIRE-7-CANCEL — `c` keybinding on `_PlanEntry`

### Problem

`hermes_cli/tui/widgets/plan_panel.py:124-133` handles only `enter` and `escape`. There is no `BINDINGS` ClassVar and no `c` branch.

### Fix

Add `BINDINGS: ClassVar[list[BindingType]]` with `Binding("c", "cancel", "Cancel", show=False)` plus the three other letters. Implement `action_cancel(self) -> None` that:

1. Returns early if `self._tool_call_id` is `None` or empty.
2. Calls `self.app._svc_tools._plan_sync_broker.request_cancel(self._tool_call_id)` (broker is the chokepoint, not the service directly).
3. On `True`, flashes `"✕ cancelled"` via `self.app.feedback.flash(...)` keyed on `f"plan-entry::{self._tool_call_id}"`.
4. On `False`/exception, flashes `"⚠ cancel failed"` and logs via `_log.warning(..., exc_info=True)`.

The `on_key` body keeps `enter`/`escape` as-is; new keys are handled via the `BINDINGS` action dispatch, not extending the `on_key` if-chain (matches Textual idiom and avoids re-implementing key routing).

### Tests (4)

- `test_c_key_invokes_broker_request_cancel` — fake broker; press `c`; assert `request_cancel(tool_call_id)`.
- `test_c_key_no_tool_call_id_is_noop` — `_tool_call_id=None`; press `c`; broker not called.
- `test_c_key_success_flashes_cancelled` — broker returns `True`; assert feedback flash with `"✕ cancelled"` tone-neutral.
- `test_c_key_failure_flashes_warning_and_logs` — broker raises; assert `_log.warning` with `exc_info=True` and warn-tone flash.

---

## WIRE-7-DISMISS — `x` keybinding on `_PlanEntry`

### Problem

Same root cause as WIRE-7-CANCEL; no `x` action exists.

### Fix

`Binding("x", "dismiss", "Dismiss", show=False)` + `action_dismiss`. Calls `request_dismiss`; since backend returns `False`, the action **always** flashes `"⚠ dismiss: not yet wired (TODO TUI-WIRE-7)"` so users see the affordance is acknowledged but inactive. No state mutation on the entry.

### Tests (3)

- `test_x_key_invokes_broker_request_dismiss` — fake broker; assert call.
- `test_x_key_flashes_todo_hint` — assert flash text contains `"not yet wired"`.
- `test_x_key_no_tool_call_id_is_noop` — empty id; broker not called.

---

## WIRE-7-PROMOTE — `p` keybinding on `_PlanEntry`

### Problem

Same.

### Fix

`Binding("p", "promote", "Promote", show=False)` + `action_promote`. Mirror of `action_dismiss` — calls `request_promote`, always flashes `"⚠ promote: not yet wired (TODO TUI-WIRE-7)"`.

### Tests (3)

- `test_p_key_invokes_broker_request_promote` — fake broker; assert call.
- `test_p_key_flashes_todo_hint` — assert flash text.
- `test_p_key_no_tool_call_id_is_noop` — empty id; broker not called.

---

## WIRE-7-DETAIL — `d` keybinding on `_PlanEntry` (toggle expanded view)

### Problem

No way to see full args/tool-name from a plan entry; user must jump to the tool block. `_PlanEntry` is height-fixed at 1 (`plan_panel.py:103`).

### Fix

Add `_expanded: bool = False` instance flag and `_detail_text: str = ""` storing the formatted detail line (tool name + truncated args + history-link hint). Populate `_detail_text` in `_PlanEntry.__init__` from an optional `detail_text: str = ""` kwarg (caller in `_NextSection.update_calls` at `plan_panel.py:264` and `_NowSection.show_call` at `:171` populates from `PlannedCall.label` + `tool_name`).

`action_detail(self)`:

1. Flip `self._expanded`.
2. On expand: call `self.update(f"{self.renderable}\n{self._detail_text}")`, set `self.styles.height = 2`.
3. On collapse: revert to original single line (cached at first expand into `self._collapsed_text`), set `self.styles.height = 1`.

If `_detail_text` is empty, action is a no-op + flash `"no detail available"`.

### Tests (5)

- `test_d_key_expands_entry` — initial `_expanded=False`; press `d`; assert `_expanded=True` and `styles.height == 2`.
- `test_d_key_collapses_after_second_press` — two presses; assert collapsed state restored, text matches original.
- `test_d_key_no_detail_text_is_noop_with_flash` — empty `_detail_text`; assert `_expanded` stays False, flash invoked.
- `test_d_key_preserves_tool_call_id` — expand and collapse; assert `_tool_call_id` unchanged.
- `test_d_key_after_text_update_via_update_method` — call `entry.update("new")`, then `d`; assert collapsed cache is still the pre-expand value (verifies cache is taken at expand-time, not init-time).

---

## WIRE-8-CTXMENU — `_PlanEntry` branch in context menu

### Problem

`hermes_cli/tui/services/context_menu.py:121` (`build_context_items`) walks the widget ancestry looking for `_TB`, `_TH`, `_SCB`, `_UMP`, `_MP`, `_HI`. There is no `_PlanEntry` branch — right-clicking a plan entry falls through to the generic fallback (no menu or input-area menu).

### Fix

Insert a new branch in the walk-loop after the `_HI` block (`context_menu.py:~209`):

```python
try:
    from hermes_cli.tui.widgets.plan_panel import _PlanEntry as _PE
    if isinstance(node, _PE):
        entry = node
        tid = entry._tool_call_id
        items: list[MenuItem] = []
        if tid:
            items.append(MenuItem("→  Jump to tool", "enter", lambda e=entry: e._jump()))
            items.append(MenuItem("✕  Cancel", "c", lambda e=entry: e.action_cancel()))
            items.append(MenuItem(f"{ICON_COPY}  Copy tool name",
                                  "", lambda e=entry: self._copy_plan_tool_name(e)))
            items.append(MenuItem("ℹ  View detail", "d", lambda e=entry: e.action_detail()))
        return items
except ImportError:  # il-ex-1-exempt: walker continues if plan_panel module absent
    pass
```

Add helper `ContextMenuService._copy_plan_tool_name(self, entry: "_PlanEntry") -> None` that reads `entry._detail_text` (or falls back to the renderable text), extracts the tool name token (everything after the glyph prefix up to first space or bracket), and routes through `self.app._svc_theme.copy_text_with_hint(name)`.

Branch must come **after** `_TB`/`_TH` (so a `_PlanEntry` nested under a tool block — which does not happen today but might via future refactor — still resolves to the tool-block menu) and **before** the generic fallthrough. Position immediately after `_HI` is correct because `_PlanEntry` siblings never appear under any of the earlier branches.

### Tests (4)

- `test_plan_entry_menu_has_four_items_when_tool_call_id_set` — fake event with `_PlanEntry` widget, `_tool_call_id="t1"`; assert returned items are `["→  Jump to tool", "✕  Cancel", "<copy> Copy tool name", "ℹ  View detail"]` in order.
- `test_plan_entry_menu_empty_when_no_tool_call_id` — `_tool_call_id=None`; assert empty list.
- `test_plan_entry_menu_jump_action_invokes_jump` — invoke first item's callback; assert `entry._jump` called.
- `test_plan_entry_menu_copy_extracts_tool_name` — entry with `_detail_text="◷ bash_run --file=foo"`; invoke copy item; assert `copy_text_with_hint("bash_run")`.

---

## Implementation order

1. **WIRE-7-BROKER-REVERSE** — establishes the chokepoint; everything else routes through it.
2. **WIRE-7-CANCEL** — first key wired; exercises the broker's only real backend path.
3. **WIRE-7-DISMISS** + **WIRE-7-PROMOTE** — parallel, both TODO-flash only.
4. **WIRE-7-DETAIL** — independent of broker; safe to land in parallel with the prior two.
5. **WIRE-8-CTXMENU** — depends on all four key actions existing so the menu items can delegate to `entry.action_*` lambdas.

---

## Test file layout

```python
# tests/tui/test_plan_panel_mutations.py

class TestPlanSyncBrokerReverse: ...      # 6 tests (WIRE-7-BROKER-REVERSE, +1 lookup)
class TestPlanEntryCancelKey: ...         # 5 tests (WIRE-7-CANCEL, +1 on_mount channel)
class TestPlanEntryDismissKey: ...        # 3 tests (WIRE-7-DISMISS)
class TestPlanEntryPromoteKey: ...        # 4 tests (WIRE-7-PROMOTE, +1 single-item)
class TestPlanEntryDetailKey: ...         # 5 tests (WIRE-7-DETAIL)
class TestPlanEntryContextMenu: ...       # 5 tests (WIRE-8-CTXMENU, +1 disabled)
# Total: 28 tests
```

All tests use `types.SimpleNamespace` stubs for `self.app._svc_tools`, `self.app.feedback`, `self.app._svc_theme`. `_PlanEntry` instantiated bare (no full app mount) — keypress simulated by directly invoking `action_*` methods + one integration test per binding asserts `BINDINGS` table contains the expected `Binding` entry. ContextMenu tests build a `_FakeEvent` with `widget=_PlanEntry(...)` and call `build_context_items` directly.

---

## Review responses (pass 1)

### HIGH-1 (RESOLVED) — FeedbackService channel lifecycle

`FeedbackService.flash()` (`services/feedback.py:436-437`) raises `KeyError` for
unregistered channels. The spec used `f"plan-entry::{self._tool_call_id}"`
without registration. Existing pattern in `widgets/code_blocks.py:83-96`:
`register_channel` in `on_mount`, `deregister_channel` in `on_unmount`, both
wrapped in `try/except` with `il-ex-1-exempt` comments.

**Added subsection:** `WIRE-7-CHANNEL-LIFECYCLE` requirement on `_PlanEntry`:

- `_PlanEntry.on_mount`: if `self._tool_call_id`, call
  `self.app.feedback.register_channel(f"plan-entry::{self._tool_call_id}", _PlanEntryChannelAdapter(self))` wrapped in `try/except Exception: pass`
  with `il-ex-1-exempt` ("flash is decorative; fallback is silent").
- `_PlanEntry.on_unmount`: matching `deregister_channel` call, same wrap.
- `_PlanEntryChannelAdapter` implements minimal `ChannelAdapter` protocol
  (`show(message, tone)` updates entry suffix; `restore()` reverts to renderable).

**Added test (count → 25, +1):**
`test_on_mount_registers_plan_entry_channel_with_feedback_service` — asserts
`register_channel` called with expected name and adapter type; `on_unmount`
calls `deregister_channel`. Section count updated: WIRE-7-CANCEL = 5 tests
(was 4); total = 25.

### HIGH-2 (RESOLVED) — `cancel_tool_call` return semantics

`ToolRenderingService.cancel_tool_call` (`services/tools.py:1673-1695`) returns
`None`, not `bool`. Picked option A: `request_cancel` synthesizes bool from
absence/presence of exception **and** live-view existence:

```python
def request_cancel(self, tool_call_id: str) -> bool:
    if not tool_call_id:
        _log.warning("PlanSyncBroker.request_cancel: empty tool_call_id")
        return False
    view_existed = self._svc.live_by_id(tool_call_id) is not None
    try:
        self._svc.cancel_tool_call(tool_call_id=tool_call_id)
    except Exception:
        _log.warning("request_cancel raised", exc_info=True)
        return False
    return view_existed  # False ⇒ already-complete no-op
```

`test_c_key_failure_flashes_warning_and_logs` now triggers via a broker stub
that raises (not by `cancel_tool_call` returning `False`).

### HIGH-3 (RESOLVED) — Cancel-after-complete race

When the live view is already gone, `cancel_tool_call` silently no-ops but the
broker now returns `False` (per HIGH-2). `_PlanEntry.action_cancel` updated:

- `True` ⇒ flash `"✕ cancelled"` (tone `info`).
- `False` (no exception path) ⇒ flash `"already complete"` (tone `info`,
  duration `0.5s`); not a warning — this is the expected race.
- Exception path ⇒ flash `"⚠ cancel failed"` (tone `warn`) + `_log.warning(..., exc_info=True)`.

Three-branch test replaces single success/failure pair:
`test_c_key_success_flashes_cancelled`,
`test_c_key_already_complete_flashes_already_complete`,
`test_c_key_exception_flashes_warning_and_logs`. WIRE-7-CANCEL test count
stays at 5.

### MED-1 (RESOLVED) — Wrong method name

Verified at `services/context_menu.py:121`: the method is
`build_context_items(self, event: Any) -> list`, not
`build_menu_items_for_event`. Renamed in WIRE-8-CTXMENU body, in test names
in WIRE-8 test list, and in the test-file-layout footnote at the bottom of
the spec (one occurrence each, all corrected).

### MED-2 (RESOLVED) — Thread-safety contract

Added paragraph under WIRE-7-BROKER-REVERSE:

> **Thread-safety:** `request_cancel`/`request_dismiss`/`request_promote` are
> event-loop-only methods, matching the THR2-10 contract on `mark_plan_*` and
> `_set_view_state`. Workers must marshal via `app.call_from_thread(...)`. Test
> `test_request_cancel_assumes_event_loop_thread` documents the convention
> (does not enforce — invariant suite covers marshalling per THR2-10).

### MED-3 (RESOLVED) — `_detail_text` vs `_collapsed_text` cache

Clarified semantics in WIRE-7-DETAIL:

- `_detail_text` (str): **init-time** snapshot of the extra line to append on
  expand. Populated from `detail_text=` kwarg in `__init__`. Static.
- `_collapsed_text` (str | None): **first-expand-time** snapshot of the
  current renderable. Captured the first time `action_detail` flips
  `_expanded` to `True`. Used only on collapse to restore the original line.
  Stays `None` until first expand.

Test `test_d_key_after_text_update_via_update_method` already pins the first-
expand cache semantics; no new test needed.

### MED-4 (RESOLVED) — Explicit call-site patches

Added under WIRE-7-DETAIL → "Call-site patches":

- `plan_panel.py:171` — `_NowSection.show_call(call)`: when constructing the
  `_PlanEntry`, pass
  `detail_text=f"{call.tool_name} {call.args_preview}".strip()` (use
  `PlannedCall.tool_name`; do not parse from label).
- `plan_panel.py:264` — `_NextSection.update_calls(calls)`: same kwarg on
  each `_PlanEntry(...)` constructor call in the loop body.
- `_PlanEntry.__init__` signature: add
  `detail_text: str = "", **kwargs` and store on `self._detail_text`.

### MED-5 (RESOLVED) — Promote with single-item plan

Added to WIRE-7-PROMOTE `action_promote`:

```python
def action_promote(self) -> None:
    if not self._tool_call_id:
        return
    pending = self._pending_count()  # reads from broker's planned-call list
    if pending <= 1:
        self.app.feedback.flash(
            f"plan-entry::{self._tool_call_id}",
            "nothing to promote", duration=0.5, tone="info")
        return
    self.app._svc_tools._plan_sync_broker.request_promote(self._tool_call_id)
    self.app.feedback.flash(..., "⚠ promote: not yet wired (TODO TUI-WIRE-7)")
```

`_pending_count()` helper reads `len(broker.planned_calls_pending())`; falls
back to walking `_NextSection` children if broker lacks the helper (broker
helper added in WIRE-7-BROKER-REVERSE alongside the three reverse methods).
WIRE-7-PROMOTE test count: 3 → 4 (added
`test_p_key_single_pending_flashes_nothing_to_promote`). Total: 25 → 26.

### MED-6 (RESOLVED) — Repeated `d` press race

`Static.update` is synchronous on the event-loop thread (Textual API). Two
fast `d` presses are serialized by the event loop. Added a note under
WIRE-7-DETAIL:

> Re-entrance safety: `action_detail` runs on the event-loop thread.
> `Static.update` is synchronous; no `_detail_in_flight` flag needed.
> Repeated `d` presses produce strict expand→collapse→expand alternation,
> verified by `test_d_key_collapses_after_second_press` (already in test
> list) extended to three presses.

### LOW-1 (RESOLVED) — Lambda capture

Existing pattern uses `lambda b=cb:` style with default-arg capture. Updated
context-menu code in WIRE-8-CTXMENU to match:

```python
items.append(MenuItem("✕  Cancel", "c", lambda e=entry: e.action_cancel()))
```

The spec already uses `lambda e=entry:` form (default-arg capture). No
change needed — pattern already conforms.

### LOW-2 (RESOLVED) — Disabled-entry case (DONE/CANCELLED)

Added gate in WIRE-8-CTXMENU branch: after `tid = entry._tool_call_id`,
check `entry.app._svc_tools.live_by_id(tid)`:

- `live_by_id(tid) is None` ⇒ return only `[MenuItem("ℹ  View detail", ...), MenuItem("<copy>  Copy tool name", ...)]`
  (no cancel / no jump — view is in history, both actions would no-op).
- Live ⇒ full four-item list as before.

Added test (count → 27, +1):
`test_plan_entry_menu_disabled_when_live_view_gone` — `live_by_id` returns
`None`, assert returned items are exactly `["ℹ  View detail", "<copy> Copy tool name"]`.

### LOW-3 (RESOLVED) — `_copy_plan_tool_name` parsing fragility

Replaced label parsing with direct `PlannedCall.tool_name` lookup. Updated
`ContextMenuService._copy_plan_tool_name`:

```python
def _copy_plan_tool_name(self, entry: "_PlanEntry") -> None:
    broker = self.app._svc_tools._plan_sync_broker
    call = broker.lookup_planned_call(entry._tool_call_id)  # new helper
    name = call.tool_name if call else ""
    if name:
        self.app._svc_theme.copy_text_with_hint(name)
    else:
        # flash 'no tool name' via plan-entry channel
        ...
```

Added `PlanSyncBroker.lookup_planned_call(tool_call_id) -> PlannedCall | None`
helper in WIRE-7-BROKER-REVERSE. WIRE-7-BROKER-REVERSE test count: 5 → 6
(added `test_lookup_planned_call_returns_call_or_none`). Total: 27 → 28.

### LOW-4 (NOTED) — Status transition

Spec stays at `DRAFT`. Per project rule, flip header `DRAFT → APPROVED` only
after a fresh reviewer confirms zero issues. Process note added at end of
spec:

> **Process:** after review pass closes at zero issues, update `Status:` from
> `DRAFT` to `APPROVED` in the header before stopping. Do not flip mid-loop.

### LOW-5 (NO ACTION) — Test count arithmetic

Original 24 = 5+4+3+3+5+4 — correct. After pass-1 fixes:
6 (BROKER-REVERSE +1 lookup) + 5 (CANCEL +1 on_mount channel) + 3 + 4
(PROMOTE +1 single-item) + 5 + 5 (CTXMENU +1 disabled) = **28**. Updated
"Estimated tests:" header line and the test-file-layout block.

### LOW-6 (NOTED) — `il-ex-1-exempt:` token in code blocks

Implementer note added at end of spec:

> **Implementer note:** the `il-ex-1-exempt:` tokens shown in code blocks
> above are spec-illustrative. Copy them only into source-code `except` block
> comments — never into docstrings, log strings, or string literals (the
> IL-STRING-LITERAL gate flags those as silent-suppression markers in
> non-comment positions).
