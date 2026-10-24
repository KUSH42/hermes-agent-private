# HintBar — Channel Discipline Spec (HB-1)

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** HB1-H1..HB1-H4, HB1-M1..HB1-M3
**Test file:** `tests/tui/test_hint_channel_discipline.py`
**Estimated tests:** ~23

---

## Summary

The HintBar surface has three independent write paths today:

1. `FeedbackService.flash("hint-bar", ...)` — the canonical, priority-aware path
   used by `_flash_hint`, watchers, history, completion, theme.
2. Direct `HintBar.hint = "..."` writes from `pane_manager.py` (focus side
   pane → "Esc → input" hint, plus a free-running `app.set_timer` to clear it).
3. `FlashMessage` post_message from `tool_panel/_core.py` for density-change
   flashes — handled by `HintBar.on_flash_message`, which maintains its own
   `_flash_text`/`_flash_timer` parallel to the FeedbackService state machine.

Combined with `cancel("hint-bar")` calls that don't filter by `key`, this means
any caller can clobber any other caller's hint regardless of priority — most
visibly, focusing a side pane silently overwrites a persistent
`status_error` flash (priority 10, `duration=9999`), and `_exit_rev_mode()`
cancels a compaction-warn or shell-mode flash that has nothing to do with
reverse-search.

This spec eliminates the bypasses, requires `key=` on every long-lived hint
flash, and makes `FeedbackService` the single point of contention for the
HintBar channel.

No changes to `docs/concept.md` (frozen — tool-block subsystem only). No changes
to `docs/composer-concept.md` (composer surface unaffected; only the
tool-panel-internal `FlashMessage` adapter is rerouted).

---

## HB1-H1 — `pane_manager` direct writes bypass FeedbackService

### Problem

`hermes_cli/tui/pane_manager.py:343-350` (focus side pane) sets the hint
directly and arms a 3-second timer to clear it:

```python
if pane_id != PaneId.CENTER:
    try:
        from hermes_cli.tui.widgets import HintBar
        app.query_one(HintBar).hint = "Esc → input"
        app.set_timer(3.0, lambda: _clear_hint_if_side_pane(app, pane_id))
    except Exception:
        _log.debug("PaneManager.focus_active_pane: hint update failed", exc_info=True)
```

The clear-timer callback at line 401-409 also writes `bar.hint = ""` directly.
Both paths skip `FeedbackService` entirely:

- Bypass priority — overwrites any active flash, including `status_error`
  flashes pinned at priority 10 (`watchers.py:515-520`).
- Bypass `_active` bookkeeping — `FeedbackService.peek("hint-bar")` will
  not see the hint, so `StatusBar` (status_bar.py:760-776) thinks no flash
  is active and may render an idle tip clobbered by the side-pane hint.
- The clear-timer cannot be cancelled — if the user blurs the side pane and
  re-focuses it within 3 seconds, the still-armed prior timer fires later
  and may erase a then-current unrelated hint.

### Fix

Route both writes through `feedback.flash`/`feedback.cancel` with a stable
`key="pane-focus"` and an explicit priority. `_clear_hint_if_side_pane` becomes
the `cancel` counterpart and disappears as a free-running timer.

```python
# pane_manager.py
_PANE_FOCUS_KEY = "pane-focus"

def focus_active_pane(self, app: "HermesApp") -> None:
    ...
    if pane_id != PaneId.CENTER:
        try:
            app.feedback.flash(
                "hint-bar",
                "Esc → input",
                duration=3.0,
                priority=feedback.LOW,   # LOW = 0; cosmetic affordance
                key=_PANE_FOCUS_KEY,
            )
        except Exception:
            _log.debug("focus_active_pane: hint flash failed", exc_info=True)
```

The `_clear_hint_if_side_pane` helper and its `app.set_timer(3.0, ...)` call
are deleted. `FeedbackService` expires the flash after 3 seconds and restores
prior state via the channel adapter. No early-cancel path is needed: if the
user blurs the side pane before 3 s, the flash will still expire naturally and
no visible artefact remains (the "Esc → input" hint expires silently). If
early cancellation on blur is desired in the future, the call site is
`pane_manager.focus_pane()` (which already sets `_focused_pane`) — a
`cancel("hint-bar", key=_PANE_FOCUS_KEY)` call can be inserted there when the
new pane is `CENTER`. That is **not** in scope for this spec.

### Behavior table

| Scenario | Active flash before pane focus | Result |
|----------|-------------------------------|--------|
| focus side pane, no flash active | none | "Esc → input" shown for 3s then expires |
| focus side pane, status_error active (p=10) | "⚠ ..." | status_error wins; pane-focus flash blocked (FlashHandle.displayed=False); status_error stays visible |
| focus side pane, compaction warn (p=5) | warn | compaction warn wins (pane-focus p=LOW=0 < 5); "Esc → input" suppressed |
| 3s elapse naturally | side-pane flash active | natural expiry via FeedbackService scheduler — restores prior state |
| second focus_active_pane call within 3s | pane-focus flash still active | key match preempts prior flash; fresh 3s window starts |

### Tests (4)

- `test_pane_focus_routes_through_feedback` — patch `app.feedback.flash` mock; `focus_active_pane(LEFT)` calls flash with `channel="hint-bar"`, `key="pane-focus"`, `duration=3.0`, `priority=feedback.LOW` (=0). No direct `HintBar.hint` write. No `app.set_timer` call.
- `test_pane_focus_blocked_by_status_error` — pre-flash status_error at priority 10; `focus_active_pane(LEFT)` returns `FlashHandle(displayed=False)`; `FeedbackService.peek("hint-bar").message` still contains "⚠".
- `test_pane_focus_no_free_running_timer` — `app.set_timer` not called anywhere in `focus_active_pane` (assert mock not called after patching `app.set_timer`).
- `test_clear_hint_if_side_pane_helper_removed` — `_clear_hint_if_side_pane` is not defined in `pane_manager` module (assert `not hasattr(pane_manager, "_clear_hint_if_side_pane")`).

---

## HB1-H2 — `FlashMessage` parallel flash system

### Problem

`hermes_cli/tui/tool_panel/_core.py:475-477` posts a `FlashMessage` for
density-change flashes:

```python
flash_text = density_flash_text(...)
if flash_text and self.is_attached:
    from hermes_cli.tui.widgets.status_bar import FlashMessage
    self.post_message(FlashMessage(flash_text, duration=1.2))
```

`HintBar.on_flash_message` (status_bar.py:327-338) writes `self.hint =
event.text` and arms its own `set_timer` independent of FeedbackService:

```python
def on_flash_message(self, event: FlashMessage) -> None:
    self._flash_text = event.text
    self.hint = event.text
    if self._flash_timer is not None:
        self._flash_timer.stop()
    self._flash_timer = self.set_timer(event.duration, self._clear_flash)
```

Three concrete bugs follow:

1. Density flash overwrites status_error and any active feedback flash; on
   expiry it sets `self.hint = ""` instead of restoring prior state, so the
   error is silently dropped.
2. `StatusBar.peek("hint-bar")` returns no active flash even though HintBar is
   showing one — the S1-E "suppress idle tips while flashing" rule misfires.
3. `density_flash_text` returns Rich markup (`"[dim]COMPACT[/dim]"`); HintBar
   render path strips markup (HB-2 Issue M1).

### Fix

Delete the `FlashMessage` class, `HintBar.on_flash_message`, `_flash_text`,
`_flash_timer`, and `_clear_flash`. `tool_panel/_core.py` calls
`feedback.flash` directly with `priority=LOW` (= 0), `tone="info"`,
`duration=1.2`, `key="density-change"`.

Priority rationale: density-change toasts are cosmetic affordances that should
yield to any diagnostic flash (compaction warn p=5, status_error p=10, etc.).
`feedback.LOW` (= 0) is the correct priority — same reasoning as the
pane-focus hint in HB1-H1.

```python
# tool_panel/_core.py — replacement
if flash_text and self.is_attached:
    try:
        self.app.feedback.flash(
            "hint-bar",
            flash_text,
            duration=1.2,
            priority=feedback.LOW,   # LOW = 0; yield to all diagnostic flashes
            key=feedback.HINT_KEY_DENSITY_CHANGE,
        )
    except Exception:
        _log.debug("density flash failed", exc_info=True)
```

Side effects:

- `widgets/__init__.py` removes `FlashMessage` from re-exports. No deprecation
  shim — `FlashMessage` is an internal class with no documented public
  API; all call sites are in-repo and will be updated atomically. The
  `test_flash_message_class_removed` test asserts the import raises
  `ImportError` immediately (no grace period).
- `HintBar.__init__` deletes `_flash_text`, `_flash_timer` attributes.
- `HintBar.on_unmount` no longer needs `_flash_timer` cleanup.

### Tests (6)

- `test_flash_message_class_removed` — `from hermes_cli.tui.widgets.status_bar import FlashMessage` raises ImportError.
- `test_density_flash_routes_through_feedback` — mock `feedback.flash`; trigger density change in `_core.py`; assert call args: `channel="hint-bar"`, `key=feedback.HINT_KEY_DENSITY_CHANGE` (="density-change"), `duration=1.2`, `priority=feedback.LOW` (=0).
- `test_density_flash_blocked_by_higher_priority` — pre-flash status_error p=10; density change emits flash at p=LOW (=0) → returns `displayed=False` (10 > 0); `FeedbackService.peek("hint-bar").message` contains "⚠".
- `test_density_flash_yields_to_compaction_warn` — pre-flash compaction warn p=5; density-change p=LOW (=0) is strictly lower → `FlashHandle(displayed=False)` returned; `FeedbackService.peek("hint-bar").message` still contains "85% full".
- `test_hintbar_no_local_flash_state` — `HintBar` instance has no `_flash_text`, `_flash_timer`, `_clear_flash` attributes.
- `test_hintbar_unmount_no_flash_cleanup` — `HintBar.on_unmount()` does not reference `_flash_timer`.

---

## HB1-H3 — Indiscriminate `cancel("hint-bar")`

### Problem

Three call sites cancel the hint-bar channel without specifying a `key`:

| Site | Intent | Risk |
|------|--------|------|
| `input/_history.py:248` (`_exit_rev_mode`) | clear rev-search hint | also cancels active compaction-warn / status_error / shell-mode flashes |
| `input/widget.py:896` (`_sync_bash_mode_ui`) | clear shell-mode hint | also cancels rev-search hint, compaction warn, density-change flash |
| `services/watchers.py:522` (`on_status_error` clear) | clear error flash | OK — error is the ranking authority, but still better with key |

`FeedbackService.cancel(channel, key=None)` cancels regardless of which
subsystem owns the flash; no priority check is applied at cancel time.

### Fix

Adopt a project-wide convention: every long-lived hint-bar flash uses a
unique `key=`, and every `cancel` matches by key. The `key=None` branch in
`FeedbackService.cancel` is preserved (for cancel-all-on-shutdown), but a
`pyflakes`-style lint test forbids `cancel("hint-bar")` without `key=` in
production code.

Concrete key catalogue (project memory; also added as a constants block in
`services/feedback.py` for discoverability):

```python
# services/feedback.py
HINT_KEY_REV_SEARCH      = "rev-search"
HINT_KEY_BASH_MODE       = "bash-mode"
HINT_KEY_STATUS_ERROR    = "status-error"
HINT_KEY_COMPACTION_WARN = "compaction-warn"
HINT_KEY_COMPACTION_CRIT = "compaction-crit"
HINT_KEY_PANE_FOCUS      = "pane-focus"
HINT_KEY_DENSITY_CHANGE  = "density-change"  # tool_panel density-change toasts
HINT_KEY_DENSITY_TOGGLE  = "density-toggle"  # app.py compact-toggle toasts (HB1-H4)
HINT_KEY_HISTORY_WRITE_ERR = "history-write-err"
HINT_KEY_TOOL_DISCOVERY  = "tool-discovery"
HINT_KEY_SCROLL_CATCHUP  = "scroll-catchup"
```

Updated callers:

```python
# input/_history.py rev-search start (was: line 137)
self.app.feedback.flash(
    "hint-bar",
    "Ctrl+G abort · Esc accept · ↑↓ cycle",
    duration=9999,
    priority=feedback.NORMAL,
    key=feedback.HINT_KEY_REV_SEARCH,
)

# input/_history.py:248 — exit rev-mode
self.app.feedback.cancel("hint-bar", key=feedback.HINT_KEY_REV_SEARCH)

# input/widget.py:893 — bash mode flash is routed through app._flash_hint (HB1-H4)
# which now accepts key=; update the call site:
self.app._flash_hint("shell mode  ·  Ctrl+C to exit", 1.5,
                     key=feedback.HINT_KEY_BASH_MODE)
# input/widget.py:896 — cancel updated to use key:
self.app.feedback.cancel("hint-bar", key=feedback.HINT_KEY_BASH_MODE)

# watchers.py status_error
self.app.feedback.flash(
    "hint-bar", f"⚠ {value}",
    duration=9999, priority=10,
    key=feedback.HINT_KEY_STATUS_ERROR,
)
self.app.feedback.cancel("hint-bar", key=feedback.HINT_KEY_STATUS_ERROR)

# watchers.py compaction warn / crit — already use unique messages but no keys
self.app.feedback.flash(
    "hint-bar", "Context 85% full — /compact available",
    duration=8.0, priority=5,
    key=feedback.HINT_KEY_COMPACTION_WARN,
)
self.app.feedback.flash(
    "hint-bar", "Context 95% full — /compact or clear conversation",
    duration=8.0, priority=8,
    key=feedback.HINT_KEY_COMPACTION_CRIT,
)
```

### Lint gate (IL-HB-1)

A test in `tests/tui/test_hint_channel_discipline.py::TestCancelByKey` (or
appended to `test_invariants.py`) parses every `.py` under `hermes_cli/tui/`
with `ast` and asserts: for every `ast.Call` node where `func` is an
`ast.Attribute` with `attr == "cancel"` and the first positional argument is
the string constant `"hint-bar"`, a keyword argument named `key` must be
present. Pattern:

```python
# ast match condition
isinstance(node, ast.Call)
and isinstance(node.func, ast.Attribute)
and node.func.attr == "cancel"
and node.args
and isinstance(node.args[0], ast.Constant)
and node.args[0].value == "hint-bar"
and not any(kw.arg == "key" for kw in node.keywords)
# → violation
```

Allow-list (excluded from the scan): calls where `func` is an `ast.Attribute`
with `attr == "cancel_all"` (different method); also exclude any file whose
path contains `test_` (test stubs are allowed to call `cancel` without key
for setup purposes).

### Tests (7)

- `test_rev_search_cancel_uses_key` — flash with key `rev-search`; trigger compaction-warn flash p=5; exit rev-mode → assert compaction-warn still active (`peek` returns it).
- `test_bash_mode_cancel_uses_key` — same pattern, key=`bash-mode`, unrelated key flash survives.
- `test_status_error_cancel_uses_key` — same pattern, key=`status-error`.
- `test_compaction_warn_uses_key` — flash carries `key=compaction-warn`; same warn fires twice, second call preempts via key match (existing FB-3 contract).
- `test_compaction_crit_uses_key` — same as above for crit flash.
- `test_il_hb_1_lint_gate` — AST scan finds zero `cancel("hint-bar")` calls without `key=` in `hermes_cli/tui/`.
- `test_feedback_module_exports_key_constants` — all `HINT_KEY_*` constants importable from `hermes_cli.tui.services.feedback`.

---

## HB1-H4 — `_flash_hint` does not specify priority/key/tone

### Problem

`app.py:2884`:

```python
def _flash_hint(self, text: str, duration: float = 1.5) -> None:
    self.feedback.flash("hint-bar", text, duration=duration)
```

Default priority is `NORMAL` (= 10 per `services/feedback.py`), default key is `None`, default tone is `info`.
Callers that produce distinct flashes with conflicting keys (and thus should not clobber each other):

- `app.py:2281` — scroll catchup ("End → latest")
- `app.py:2308, 2312` — density toggle ("Compact ON …", "Compact auto")
- `input/widget.py:894` — bash mode

Other `_flash_hint` sites (12 total in `app.py`; exact count by grep):
`w workspace changes`, `Model: {new_model}`, `Navigation paused...`,
`Hooks snapshot logged`, `⚠ Agent started, undo cancelled`, `Auto-mini ON...` —
these are one-shot toasts where mutual preemption within 1.5s is acceptable
and no key is needed.

All callers preempt each other indiscriminately today because `key` defaults to
`None`. Two `_flash_hint` calls at NORMAL priority within `duration` seconds
always preempt via equal-priority path (`cancel_flash_internal`).

### Fix

Make `_flash_hint` take an optional `key` and `priority`, and update each
call site to pass a stable key. Default priority stays `NORMAL` (= 10 in
`services/feedback.py`). Tone stays `info` — explicit tones reserved for
state-change flashes (`success`, `warn`, `err`).

```python
def _flash_hint(
    self,
    text: str,
    duration: float = 1.5,
    *,
    key: str | None = None,
    priority: int = feedback.NORMAL,  # NORMAL = 10
) -> "FlashHandle":
    return self.feedback.flash(
        "hint-bar", text, duration=duration, priority=priority, key=key,
    )
```

Updated call sites use named keys for flashes that must not clobber each
other. Three call sites that are distinct enough to warrant stable keys:

- `app.py:2281` scroll catchup: `key=feedback.HINT_KEY_SCROLL_CATCHUP`, priority NORMAL (10)
- `app.py:2308/2312` density toggle: `key=feedback.HINT_KEY_DENSITY_TOGGLE`, priority NORMAL (10)  ← new constant added in HB1-H3
- `input/widget.py:894` bash mode: `key=feedback.HINT_KEY_BASH_MODE`, priority NORMAL (10)

All remaining `_flash_hint` call sites (workspace, model change, navigation
paused, hooks snapshot, agent undo, auto-mini) pass `key=None` — they are
one-shot informational toasts and intentional mutual preemption is acceptable.
No change required at those sites beyond gaining the `FlashHandle` return
value.

### Tests (3)

- `test_flash_hint_signature_accepts_key` — `_flash_hint("x", key="k")` passes key through to feedback.flash.
- `test_flash_hint_returns_handle` — return value is a FlashHandle (so callers can inspect `displayed`).
- `test_density_toggle_uses_key` — toggle compact twice in 100 ms → second call preempts only the first density-toggle flash (key match), not an unrelated active flash.

---

## HB1-M1 — `peek("hint-bar")` semantics during direct writes

### Problem

After HB1-H1/H2 land, all writes go through FeedbackService and `peek` is
authoritative. The mock-detection special case in `status_bar.py:763-776`
(`_feedback_explicit = "feedback" in app.__dict__`) was a workaround for
unit tests that bypassed feedback. It can be simplified: `peek` is the single
source of truth, no `_mockish` adjustment needed.

### Fix

Replace the StatusBar S1-E branch with a straight `peek` call:

```python
_flash_state = None
_feedback = getattr(app, "feedback", None)
if _feedback is not None and hasattr(_feedback, "peek"):
    try:
        _flash_state = _feedback.peek("hint-bar")
    except Exception:
        _log.debug("peek failed", exc_info=True)
        _flash_state = None
_hintbar_flashing = _flash_state is not None
```

`_mockish` checks remain elsewhere; this site is the only one that needed the
flash-detection workaround.

### Tests (2)

- `test_statusbar_s1e_uses_peek_directly` — set up real feedback service with active flash; assert `_hintbar_flashing` reflects peek truthiness.
- `test_statusbar_s1e_no_mockish_branch` — AST check: `StatusBar.render` method body (in `status_bar.py`) contains no reference to the name `_mockish` after the fix. Implementation: parse `status_bar.py` with `ast`, walk `render` method's body nodes, assert no `Name(id="_mockish")` or `Attribute(attr="_mockish")` nodes found.

---

## HB1-M2 — HintBar `_flash_text` / `_flash_timer` removed

Covered structurally by HB1-H2 fix; tests in HB1-H2 already assert removal.
Listed here so the cross-reference is explicit:

- `_flash_text` attribute removed.
- `_flash_timer` attribute removed.
- `_clear_flash` method removed.
- `on_flash_message` handler removed.

### Test (1) — in `TestStructuralRemoval`

- `test_hintbar_and_panemanager_structural_removal` — combined smoke check:
  `HintBar` instance has no `_flash_text` attribute (M2); `pane_manager`
  module has no `_clear_hint_if_side_pane` attribute (M3). Verifies both
  removals are permanent after the H1/H2 commits land.

---

## HB1-M3 — `pane_manager._clear_hint_if_side_pane` deletion

Covered by HB1-H1 fix (see `test_clear_hint_if_side_pane_helper_removed` in
HB1-H1 tests) and the combined structural smoke check in HB1-M2 above.

---

## Implementation order

1. **HB1-H4** first — extends `_flash_hint` signature; pure additive.
2. **HB1-H3** — adds `HINT_KEY_*` constants and migrates all callers; no behavior change yet because keys were already absent.
3. **HB1-H2** — deletes FlashMessage path; new tool_panel route through feedback.
4. **HB1-H1** — pane_manager migration depends on `HINT_KEY_PANE_FOCUS` from H3.
5. **HB1-M1** — StatusBar simplification last (depends on H1/H2 routing being correct so peek is authoritative).
6. **HB1-M2/M3** — folded into H2/H1 commits.
7. Lint gate `IL-HB-1` lands with H3 and gates further regressions.

---

## Test file layout

```python
# tests/tui/test_hint_channel_discipline.py

class TestPaneFocusRouting:    # 4  (HB1-H1)
class TestFlashMessageRemoval: # 6  (HB1-H2)
class TestCancelByKey:         # 7  (HB1-H3 + IL-HB-1)
class TestFlashHintSignature:  # 3  (HB1-H4)
class TestStatusBarPeek:       # 2  (HB1-M1)
class TestStructuralRemoval:   # 1  (HB1-M2/M3 cross-check)
# Total: 23
```

All tests run against stub `_FakeApp` with a real `FeedbackService` instance
backed by a `_TestScheduler` (existing test util) for deterministic timing.
No full-app pilot run required.

---

## Risk / rollback

- Each issue is a self-contained commit. Revertible independently.
- No DOM/CSS contract change. No public API broken (FlashMessage is
  internal-only; all in-repo call sites updated atomically; no deprecation
  shim needed).
- `FeedbackService` itself is unmodified — no change to flash priority,
  preemption, or timer semantics; only callers and the HintBar widget shrink.
