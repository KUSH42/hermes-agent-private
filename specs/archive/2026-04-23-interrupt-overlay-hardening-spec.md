# InterruptOverlay Hardening Spec — 2026-04-23

**Status:** IMPLEMENTED

**Status: Approved**

Addresses all P0 and P1 findings from the interrupt/approval UX audit.  
Audit source: `/home/xush/.hermes/2026-04-23-interrupt-approval-audit.md`

---

## 1. Problem summary

Four independent bugs converge to make the APPROVAL flow unreliable:

1. **Stale deadline (C-1)** — a preempted payload keeps its original epoch; when it resumes the countdown is already expired and auto-denies on the next tick. Data-loss class.
2. **Dismiss path split (F-1 / F-3)** — Escape (`None`) vs Ctrl+C (`"deny"`) vs timeout (`"deny"`) vs `action_dismiss` (`None`) produce different agent-side values. The blocks in `keys.py` lines 136–262 bypass the overlay and are the root cause.
3. **UNDO keybinding contract (F-2)** — overlay advertises `[y]`/`[n]` but only Arrow+Enter is wired.
4. **Silent approval swap (G-1)** — `replace=True` swaps the diff in place with no flash; a queued Enter approves the wrong content.

P1 issues (A-1, A-2, B-1, C-2, C-3, D-1, D-2) are all in the same two files (`interrupt.py`, `_adapters.py`) and can be addressed together.

---

## 2. Files changed

| File | Change |
|---|---|
| `hermes_cli/tui/overlays/interrupt.py` | C-1, F-2, G-1, A-1, A-2, B-1, C-2, C-3, D-2, E-1 |
| `hermes_cli/tui/overlays/_adapters.py` | C-1 (countdown_s rebase in _adopt_state_deadline), F-2 (collision check in _choices_from_state), D-1 (SECRET urgency) |
| `hermes_cli/tui/services/keys.py` | F-1 / F-3 (delete bypass blocks), Ctrl+Shift+Esc binding |
| `hermes_cli/tui/services/watchers.py` | D-2 (_post_interrupt_focus helper) |
| `tests/tui/test_interrupt_hardening.py` | new — ~46 tests |

No schema changes to `state.py`. No changes to agent-side wire formats.

---

## 3. Phase A — Dismiss path unification (F-1, F-3)

**Root cause:** `keys.py` lines 136–143 and 249–262 write directly to `state.response_queue` and clear the reactive, bypassing `InterruptOverlay.dismiss_current()`. This means Escape from keys.py produces `None` but `action_dismiss` (via overlay BINDINGS) produces `"__cancel__"` → adapter maps that to `cancel_value=None`. For Ctrl+C the direct path puts `"deny"`, but only for approval/clarify — sudo/secret get `""`. The four paths disagree.

**Fix:**

### 3.1 Delete bypass blocks from `keys.py`

Delete the following from `dispatch_key`:

```python
# DELETE: lines ~136-143
for state_attr in ("approval_state", "clarify_state"):
    state = getattr(self.app, state_attr)
    if state is not None:
        state.response_queue.put("deny")
        setattr(self.app, state_attr, None)
        event.prevent_default()
        return
for state_attr in ("sudo_state", "secret_state"):
    ...

# DELETE: lines ~249-262
for state_attr in ("approval_state", "clarify_state"):
    state = getattr(self.app, state_attr)
    if state is not None:
        state.response_queue.put(None)
        setattr(self.app, state_attr, None)
        event.prevent_default()
        return
for state_attr in ("sudo_state", "secret_state"):
    ...
```

Replace with a single call through the overlay:

```python
# In the ctrl+c block, after bash/selection checks (before the
# existing "if not self.app.agent_running" block):
ov = self._get_interrupt_overlay()
if ov is not None and ov.has_class("--visible"):
    ov.dismiss_current("__cancel__")
    event.prevent_default()
    return

# In the escape block, REPLACING the bypass loops at lines ~249-262
# (the two `for state_attr in (...)` blocks).  Exact position: after
# `if self.app.browse_mode: ...` and before the agent-interrupt block.
# InterruptOverlay.BINDINGS escape(priority=True) handles Escape when the
# overlay has focus; this block catches Escape when the overlay is visible
# but unfocused (e.g. after Tab moves to the diff panel).
ov = self._get_interrupt_overlay()
if ov is not None and ov.has_class("--visible"):
    ov.dismiss_current("__cancel__")
    event.prevent_default()
    return
```

### 3.2 Canonical resolution values in `_adapters.py`

Confirm the adapter table is correct (it already is, since all dismiss paths now use `"__cancel__"`):

| dismiss value | APPROVAL | CLARIFY | SUDO/SECRET | UNDO |
|---|---|---|---|---|
| `"__cancel__"` (Escape / Ctrl+C) | `None` | `None` | `""` | `None` |
| `""` (timeout) | `"deny"` | `None` | `None` | `"cancel"` |
| choice id (Enter) | choice string | choice string | secret value | `"y"` or `"n"` |

`make_undo_payload` DOES have `on_resolve` (`timeout_value="cancel"`, `cancel_value=None` default). The `(no on_resolve)` label was incorrect.

No code changes needed in `_adapters.py` for F-1 since `cancel_value` is already set correctly; the bug was purely in the bypass paths.

### 3.3 `_get_interrupt_overlay` on WatchersService

This helper already exists in `watchers.py`. Add it to `KeyDispatchService` too so `dispatch_key` can use it:

```python
# In KeyDispatchService
def _get_interrupt_overlay(self):
    from hermes_cli.tui.overlays import InterruptOverlay
    try:
        return self.app.query_one(InterruptOverlay)
    except Exception:
        return None
```

---

## 4. Phase B — Stale deadline fix (C-1)

**Root cause:** `_activate` guard `if payload.countdown_s > 0 and payload.deadline <= 0` means a preempted payload (whose deadline is in the past) is never re-deadlined. `_tick_countdown` fires `dismiss_current("")` → timeout → auto-deny before the user can read the content.

**Fix:**

### 4.1 On preempt: rebase countdown_s to remaining

In `InterruptPayload`, add `_remaining_on_preempt` as an `init=False` field (sentinel = not preempted). Using `field(init=False)` keeps it out of `__init__` and `__repr__`, signalling it's internal transport state rather than a constructor argument:

```python
from dataclasses import dataclass, field

@dataclass
class InterruptPayload:
    ...
    # C-1: snapshot of remaining seconds when preempted; -1 = fresh (not preempted)
    _remaining_on_preempt: int = field(default=-1, init=False, repr=False)
```

In `InterruptOverlay.present()` preempt branch, before calling `_teardown_current`:

```python
prior = self._current_payload
# C-1: snapshot remaining so resume can rebase instead of using stale epoch
prior._remaining_on_preempt = max(0, prior.remaining)
prior.deadline = 0  # force re-deadline on activate
```

### 4.2 In `_activate`: use `_remaining_on_preempt` if set

```python
def _activate(self, payload: "InterruptPayload") -> None:
    self._current_payload = payload
    if payload.countdown_s is not None and payload.countdown_s > 0:
        if payload.deadline <= 0:
            # Fresh payload or preempted payload with countdown_s rebased.
            if payload._remaining_on_preempt >= 0:
                # C-1: use preempted remaining, not full countdown_s
                effective = max(1, payload._remaining_on_preempt)
            else:
                effective = float(payload.countdown_s)
            payload.deadline = _time.monotonic() + effective
            payload._remaining_on_preempt = -1  # reset sentinel
    ...
```

### 4.3 Also rebase `countdown_s` in the adapter for display accuracy

In `_adopt_state_deadline`, after copying the epoch, also set `countdown_s = state.remaining` so the bar ratio reflects remaining, not original full duration:

```python
def _adopt_state_deadline(p: InterruptPayload, state: Any) -> InterruptPayload:
    try:
        p.deadline = float(state.deadline)
        # Rebase countdown_s to remaining so bar ratio is correct for partially-elapsed prompts.
        remaining = getattr(state, "remaining", None)
        if remaining is not None and remaining > 0:
            p.countdown_s = float(remaining)
    except Exception:
        pass
    return p
```

---

## 5. Phase C — Keyboard accelerators (F-2)

**Root cause:** `_render_undo` shows `[y]`/`[n]` but `on_key` only handles `alt+p`. Arrow+Enter is handled by `select_choice`/`confirm_choice` in `keys.py`. Single-char accelerators are not wired.

**Fix in `InterruptOverlay.on_key`:**

```python
def on_key(self, event: Any) -> None:
    payload = self._current_payload
    if payload is None:
        return

    # Alt+P peek for masked input (existing)
    if payload.kind in (InterruptKind.SUDO, InterruptKind.SECRET):
        if event.key == "alt+p":
            ...  # existing code
            return

    # F-2: single-char accelerators for choice-driven kinds
    if payload.kind in (
        InterruptKind.UNDO, InterruptKind.CLARIFY, InterruptKind.APPROVAL
    ) and len(event.key) == 1 and event.key.isalpha():
        for choice in payload.choices:
            # Match on full id OR first char of id
            if event.key == choice.id or event.key == choice.id[:1]:
                self.dismiss_current(choice.id)
                event.prevent_default()
                return
```

**Collision policy:** Choice ids are controlled by the adapter. Add a debug assertion in `_choices_from_state` (in `_adapters.py`) immediately after building the list:

```python
def _choices_from_state(state: "ChoiceOverlayState") -> list[InterruptChoice]:
    choices = [InterruptChoice(id=c, label=c) for c in state.choices]
    # F-2: first-char collision check so accelerators are unambiguous
    if __debug__ and choices:
        firsts = [c.id[:1] for c in choices if c.id]
        assert len(firsts) == len(set(firsts)), \
            f"Choice id first-char collision: {[c.id for c in choices]}"
    return choices
```

Current approval choices `["once", "session", "always", "deny"]` → `o, s, a, d` — no collision. ✓  
Undo choices `["y", "n"]` → `y, n` — no collision. ✓

Update `_render_undo` hint to show both forms:

```python
body.mount(
    Static(
        "     [bold]\\[y][/bold] Undo and retry    [bold]\\[n][/bold] Cancel"
        "\n     [dim]Press y/n or use Arrow + Enter[/dim]",
        id="undo-choices",
    )
)
```

---

## 6. Phase D — Replace flash + Enter guard (G-1)

**Root cause:** `replace=True` same-kind swap calls `_teardown_current(resolve=False)` then `_activate` with no visual signal. A queued Enter from the prior approval confirms the new one.

**Fix:**

### 6.1 `_enter_blocked_until` guard

Add to `__init__`:

```python
self._enter_blocked_until: float = 0.0
```

In `confirm_choice`:

```python
def confirm_choice(self) -> None:
    # G-1: ignore inflight Enter that was queued before a replace
    if _time.monotonic() < self._enter_blocked_until:
        return
    ...
```

### 6.2 Flash on replace + reset selection + block Enter

In `present()`, same-kind replace branch, after `_teardown_current` and before `call_after_refresh(_activate)`:

```python
# G-1: signal content change and eat inflight Enter
payload.selected = 0  # safest default
self._enter_blocked_until = _time.monotonic() + 0.25  # 250 ms block
# Flash the border to signal new content
self._flash_replace_border()
```

New method:

```python
def _flash_replace_border(self) -> None:
    """Briefly add --flash-replace class so the border pulses on same-kind swap."""
    self.add_class("--flash-replace")
    try:
        self.set_timer(0.3, lambda: self.remove_class("--flash-replace"))
    except Exception:
        self.remove_class("--flash-replace")
```

CSS to add to `DEFAULT_CSS` — must appear AFTER the three `--urgency-*` rules so it wins the cascade when both an urgency class and `--flash-replace` are present simultaneously:

```css
/* urgency rules first (already present): */
InterruptOverlay.--urgency-info   { border: tall $primary 20%; }
InterruptOverlay.--urgency-warn   { border: tall $warning 40%; }
InterruptOverlay.--urgency-danger { border: tall $error 60%; }
/* flash-replace AFTER urgency — same specificity, last-declared wins: */
InterruptOverlay.--flash-replace  { border: tall $warning 80%; }
```

---

## 7. Phase E — Queue safety + depth indicator (C-2, C-3)

### 7.1 Queue cap (C-3)

```python
_MAX_QUEUE_DEPTH = 8

def present(self, payload, *, replace=False, preempt=False) -> None:
    ...
    # Queue append path:
    if len(self._queue) >= _MAX_QUEUE_DEPTH:
        # Drop the oldest queued item (not the active one)
        dropped = self._queue.pop(0)
        try:
            import logging
            logging.getLogger(__name__).warning(
                "InterruptOverlay queue cap hit; dropped %s", dropped.kind
            )
        except Exception:
            pass
    self._queue.append(payload)
```

Add `Ctrl+Shift+Esc` binding to drain queue:

```python
BINDINGS = [
    Binding("escape", "dismiss", "Cancel", priority=True, show=False),
    Binding("ctrl+shift+escape", "drain_queue", "Dismiss all", priority=True, show=False),
]
```

**Terminal caveat:** `ctrl+shift+escape` is rarely transmitted by terminal emulators (most send bare `\x1b` for Escape regardless of modifiers). This is a best-effort binding that works in Kitty/WezTerm with full modifier support. In other terminals it silently does nothing — that is acceptable since the primary escape path (`Escape` alone, `action_dismiss`) still works. Do NOT use `ctrl+[` as an alternative — it sends the same byte as `Escape` itself.

def action_drain_queue(self) -> None:
    """Resolve all queued payloads with their timeout_value and hide the overlay."""
    while self._queue:
        queued = self._queue.pop(0)
        if queued.on_resolve is not None:
            try:
                queued.on_resolve("")  # "" = timeout_value (safest: deny for approval)
            except Exception:
                pass
    self.dismiss_current("__cancel__")  # resolve the active one too
```

### 7.2 Queue depth in border_subtitle (C-2)

In `_activate`, after setting `border_title`:

```python
depth = len(self._queue)
if depth > 0:
    self.border_subtitle = f"+{depth} queued"
else:
    self.border_subtitle = payload.subtitle or ""
```

On `dismiss_current` (before advancing queue), update subtitle for the next item:

```python
# In _teardown_current: nothing needed — _activate will set border_subtitle.
```

The `action_drain_queue` path calls `dismiss_current("__cancel__")` at the end, which calls `_teardown_current` → hides overlay. No additional badge update needed; the border_subtitle is set only while the overlay is visible.

---

## 8. Phase F — Button visual sync (A-1)

Extract helpers in `InterruptOverlay`:

```python
def _refresh_base_row(self) -> None:
    """Update NEW_SESSION base buttons to reflect self._ns_base."""
    for btn_id, value in (("ns-base-current", "current"), ("ns-base-main", "main")):
        try:
            btn = self.query_one(f"#{btn_id}", Button)
            is_sel = (self._ns_base == value)
            label = ("● " if is_sel else "○ ") + ("current branch" if value == "current" else "main")
            btn.label = label
            if is_sel:
                btn.add_class("--selected-base")
            else:
                btn.remove_class("--selected-base")
        except Exception:
            pass

def _refresh_strategy_row(self) -> None:
    """Update MERGE_CONFIRM strategy buttons to reflect self._merge_strategy."""
    strategy_map = {
        "mg-merge":  "merge",
        "mg-squash": "squash",
        "mg-rebase": "rebase",
    }
    label_map = {"merge": "Merge commit", "squash": "Squash", "rebase": "Rebase"}
    for btn_id, value in strategy_map.items():
        try:
            btn = self.query_one(f"#{btn_id}", Button)
            is_sel = (self._merge_strategy == value)
            btn.label = ("● " if is_sel else "○ ") + label_map[value]
            if is_sel:
                btn.add_class("--selected-strategy")
            else:
                btn.remove_class("--selected-strategy")
        except Exception:
            pass
```

Call after each assignment in `on_button_pressed`:

```python
elif btn_id == "ns-base-current":
    self._ns_base = "current"
    self._refresh_base_row()
elif btn_id == "ns-base-main":
    self._ns_base = "main"
    self._refresh_base_row()
...
elif btn_id in ("mg-merge", "mg-squash", "mg-rebase"):
    self._merge_strategy = btn_id[len("mg-"):]
    self._refresh_strategy_row()
```

---

## 9. Phase G — Approval diff focus + urgency escalation (B-1, D-1, A-2, E-1)

### 9.1 Approval diff focus ring (B-1)

**Pre-condition fix:** The existing DEFAULT_CSS contains `InterruptOverlay #approval-diff-panel { ... }` but the actual widget is mounted with `id="approval-diff"` (no `-panel` suffix), making that rule dead. In the same edit, rename that existing rule to `#approval-diff` so the max-height / overflow styling actually applies.

Add to `DEFAULT_CSS` (after the renamed `#approval-diff` block):

```css
InterruptOverlay #approval-diff:focus {
    border: tall $accent 80%;
}
InterruptOverlay #approval-diff-hint {
    height: 1;
    color: $text-muted;
    display: none;
}
/* --diff-hint-visible controlled from Python — Textual 8.x has no + sibling combinator */
InterruptOverlay.--diff-hint-visible #approval-diff-hint {
    display: block;
}
```

**No CSS sibling selector.** Textual 8.x does not support the `+` or `~` adjacent/general-sibling combinators. Attempting them silently fails or raises `StylesheetParseError`. Use Python to toggle `--diff-hint-visible` on the overlay instead.

In `_render_approval`, after mounting `diff_log`:

```python
body.mount(Static("  [Tab] scroll diff · [Enter] confirm selection", id="approval-diff-hint"))
```

In `_populate_approval_diff`, after writing lines:

```python
total_lines = len((payload.diff_text or "").splitlines())
if total_lines > 16:
    diff_log.add_class("--scrollable")
    # Show hint via overlay class (no CSS sibling combinator in Textual 8.x)
    self.add_class("--diff-hint-visible")
```

Remove `--diff-hint-visible` in `_teardown_current` (add alongside `remove_class("--visible")`):

```python
self.remove_class("--visible", "--diff-hint-visible")
```

### 9.2 SECRET urgency = warn (D-1)

In `_adapters.py`, `make_secret_payload`:

```python
urgency="warn",  # was "info" — secret prompts are as sensitive as sudo
```

### 9.3 Destructive confirm guard (A-2)

For `"always"` and `"session"` choices, require a second Enter within 1.5 s.

Add to `__init__`:

```python
self._confirm_destructive_id: str | None = None
self._confirm_destructive_timer: Any = None
```

In `confirm_choice`:

```python
def confirm_choice(self) -> None:
    if _time.monotonic() < self._enter_blocked_until:
        return
    payload = self._current_payload
    if payload is None or not payload.choices:
        self.dismiss_current("")
        return
    chosen = payload.choices[payload.selected]
    # A-2: double-Enter guard for destructive choices
    if chosen.id in {"always", "session"} and payload.kind == InterruptKind.APPROVAL:
        if self._confirm_destructive_id != chosen.id:
            self._confirm_destructive_id = chosen.id
            if self._confirm_destructive_timer is not None:
                try:
                    self._confirm_destructive_timer.stop()
                except Exception:
                    pass
            self._confirm_destructive_timer = self.set_timer(
                1.5, self._clear_destructive_confirm
            )
            # Show confirmation prompt in countdown strip
            try:
                self.query_one("#interrupt-countdown", Static).update(
                    f"[bold yellow]⚠ Press Enter again to confirm '{chosen.id}'[/bold yellow]"
                )
            except Exception:
                pass
            return
    self._clear_destructive_confirm()
    self.dismiss_current(chosen.id)

def _clear_destructive_confirm(self) -> None:
    self._confirm_destructive_id = None
    if self._confirm_destructive_timer is not None:
        try:
            self._confirm_destructive_timer.stop()
        except Exception:
            pass
    self._confirm_destructive_timer = None
    # Restore countdown strip (will re-render on next tick)
    if self._current_payload is not None:
        self._refresh_countdown_display()
```

Also in `_teardown_current`, clear both confirm state AND the Enter block. Place these lines AFTER `self._current_payload = None` so that `_clear_destructive_confirm`'s inner guard (`if self._current_payload is not None`) skips the stale countdown refresh during teardown:

```python
# (existing) self._current_payload = None
self._clear_destructive_confirm()      # sees _current_payload=None → skips refresh
self._enter_blocked_until = 0.0        # D: prevent block bleeding to next payload
```

### 9.4 Urgency escalation on expiry (E-1)

In `_tick_countdown`, before checking `payload.expired`:

```python
remaining = payload.remaining
if remaining <= 3 and not self.has_class("--urgency-danger"):
    # Escalate border but preserve floor (warn approval stays at least warn)
    self.add_class("--urgency-danger")
```

Restore in `_activate` (already removes all urgency classes and re-adds from payload.urgency).

---

## 10. Phase H — Focus return (D-2)

Add helper to `WatchersService`:

```python
def _post_interrupt_focus(self) -> None:
    """Restore focus after any interrupt dismissal.

    Priority: input-area (if not agent-running) → app root.
    Called unconditionally from every on_*_state(None) branch.
    """
    try:
        if not self.app.agent_running and not getattr(self.app, "command_running", False):
            self.app.call_after_refresh(self.app.query_one("#input-area").focus)
        else:
            # Agent still running: return focus to screen (App.focus() doesn't exist
            # in Textual 8.x; screen.focus() is the correct call).
            self.app.call_after_refresh(self.app.screen.focus)
    except Exception:
        pass
```

For `on_clarify_state`, `on_approval_state`, `on_sudo_state`, `on_secret_state` — replace the ad-hoc conditional focus blocks with a single `_post_interrupt_focus()` call in the None branch.

For `on_undo_state` — **supplement, do not replace**. The existing code also re-enables the input widget (`inp.disabled = False`). That logic must be preserved; add `_post_interrupt_focus()` alongside it:

```python
# on_undo_state(None) branch — keep inp.disabled = False, add focus restore:
else:
    ov.hide_if_kind(InterruptKind.UNDO)
    try:
        inp = self.app.query_one("#input-area")
        if not self.app.agent_running and not self.app.command_running:
            inp.disabled = False
    except NoMatches:
        pass
    self._post_interrupt_focus()
```

(Previously only `on_clarify_state` and `on_approval_state` had conditional focus; sudo/secret/undo had none at all.)

---

## 11. Tests (`tests/tui/test_interrupt_hardening.py`)

All tests are pure-unit via `_IO` and `_Fake` helper classes. No `run_test`.

```
# Phase A — dismiss path
T-A01: keys ctrl+c with visible overlay calls ov.dismiss_current("__cancel__") not state.response_queue.put
T-A02: keys escape with visible overlay calls ov.dismiss_current("__cancel__")
T-A03: _on_resolve("__cancel__") on approval puts cancel_value=None on queue
T-A04: _on_resolve("") on approval puts timeout_value="deny" on queue
T-A05: _on_resolve("once") on approval puts "once" on queue
T-A06: keys escape with no visible overlay does NOT call dismiss_current

# Phase B — stale deadline
T-B01: preempt stamps prior.deadline=0 and prior._remaining_on_preempt=remaining
T-B02: _activate with _remaining_on_preempt>=0 uses that value not countdown_s
T-B03: _activate with _remaining_on_preempt=-1 uses countdown_s
T-B04: resumed preempted payload gets fresh deadline (not stale past epoch)
T-B05: _adopt_state_deadline also rebases countdown_s to remaining

# Phase C — keyboard accelerators
T-C01: pressing "y" on UNDO calls dismiss_current("y")
T-C02: pressing "n" on UNDO calls dismiss_current("n")
T-C03: pressing "o" on APPROVAL (choices: once/session/always/deny) calls dismiss_current("once")
T-C04: pressing "d" on APPROVAL calls dismiss_current("deny")
T-C05: pressing "z" on APPROVAL (no matching choice) does nothing
T-C06: accelerator does NOT fire for SUDO/SECRET kinds

# Phase D — replace guard
T-D01: same-kind replace sets payload.selected=0
T-D02: same-kind replace sets _enter_blocked_until to ~now+0.25
T-D03: confirm_choice within block window returns without resolving
T-D04: confirm_choice after block window resolves normally
T-D05: _flash_replace_border adds then removes --flash-replace class
T-D06: _teardown_current resets _enter_blocked_until to 0.0

# Phase E — queue safety
T-E01: queue cap at _MAX_QUEUE_DEPTH drops oldest appended entry
T-E02: active payload is never dropped by cap
T-E03: action_drain_queue resolves all queued payloads with ""
T-E04: action_drain_queue also resolves active payload with "__cancel__"
T-E05: queue depth > 0 sets border_subtitle "+N queued"
T-E06: queue depth = 0 sets border_subtitle to payload.subtitle

# Phase F — button visual sync
T-F01: clicking ns-base-main updates button labels (● main, ○ current branch)
T-F02: clicking mg-squash strategy updates button labels
T-F03: _refresh_base_row toggles --selected-base class

# Phase G — approval focus, urgency, destructive guard
T-G01: _populate_approval_diff adds --scrollable to diff_log when lines > 16
T-G02: make_secret_payload urgency == "warn"
T-G03: confirm_choice "always" with no prior confirm sets _confirm_destructive_id and returns
T-G04: confirm_choice "always" with matching _confirm_destructive_id resolves
T-G05: confirm_choice "once" resolves immediately (no double-Enter guard)
T-G06: _teardown_current clears _confirm_destructive_id
T-G07: _tick_countdown with remaining<=3 adds --urgency-danger class
T-G08: _activate clears --urgency-danger and re-adds correct urgency class

# Phase H — focus return
T-H01: on_clarify_state(None) calls _post_interrupt_focus
T-H02: on_sudo_state(None) calls _post_interrupt_focus (was missing)
T-H03: on_secret_state(None) calls _post_interrupt_focus (was missing)
T-H04: on_undo_state(None) calls _post_interrupt_focus (was missing)
T-H05: _post_interrupt_focus focuses #input-area when not agent_running
T-H06: _post_interrupt_focus focuses screen (app.screen.focus) when agent_running
```

Total: **46 tests** (A×6 + B×5 + C×6 + D×6 + E×6 + F×3 + G×8 + H×6).

---

## 12. Invariants

- `_teardown_current(resolve=False)` never calls `on_resolve`. Only `dismiss_current` calls `_teardown_current(resolve=True)`.
- `dismiss_current` is the only caller of `_teardown_current(resolve=True)` in the module.
- No code in `keys.py` touches `state.response_queue` directly for overlay-managed states.
- On any dismiss (Escape, Ctrl+C, timeout, Enter), the resolution value is determined exclusively by the adapter's `on_resolve` closure.
- `_remaining_on_preempt` sentinel `-1` = fresh payload; `>= 0` = preempted, use this value.
- `_confirm_destructive_id` is always cleared by `_teardown_current` so destructive state never bleeds across interrupts.
- `--diff-hint-visible` is always removed by `_teardown_current` (via `remove_class("--visible", "--diff-hint-visible")`); it is never left set between payloads.

---

## 13. What NOT to change

- `hide_if_kind()` — called by watchers on state → None; does NOT invoke `on_resolve` (caller already resolved). Leave as-is.
- `call_after_refresh(self._activate, nxt)` on queue advance — load-bearing against DuplicateIds. Leave as-is.
- `_adopt_state_deadline` mechanism — correct design; C-1 fix layers on top of it.
- Layer ordering in `hermes.tcss` (`layers: base overlay interrupt tooltip`) — correct. Leave as-is.
- `DrawbrailleOverlay.on_blur` interrupt-visibility guard — correct. Leave as-is.

---

## 14. Answers to open questions (from audit §5)

1. **`None` vs `"deny"` for agent**: after F-1 unification, Escape always → `None`, timeout → `"deny"`. The difference is preserved; agent should treat `None` as "user bailed, retry possible" and `"deny"` as "explicit rejection". Document in `_adapters.py` docstring.
2. **"always" scope**: the A-2 double-Enter guard is appropriate regardless of persistence scope.
3. **Preempted deadline semantics**: spec picks **user-authoritative** (rebase to remaining, restart the clock). Rationale: the user cannot be held to a deadline that elapsed while they were responding to a different prompt.
4. **NEW_SESSION + MERGE_CONFIRM over APPROVAL**: current behavior (queue append) is correct — session-flow prompts are user-initiated and can wait.
5. **Ctrl+C asymmetry**: after unification, all dismiss-via-cancel paths produce `"__cancel__"` → adapter-defined `cancel_value`. APPROVAL gets `None`; SUDO/SECRET get `""` (per adapter). Document this explicitly in `_adapters.py`. The asymmetry is intentional and now consistently applied.

---

## 15. G-3 docstring (from audit note)

Add to `InterruptOverlay` module docstring paragraph 4:

```
NEW_SESSION and MERGE_CONFIRM use ``countdown_s=None`` intentionally. These
are user-initiated flows (invoked by the user pressing a session button), not
agent-driven interrupts, so there is no agent-side timeout. Timed countdowns
are only appropriate for prompts the agent is blocked on.
```
