# TUI Spec 06 — `is_mounted` guard sweep

**Date:** 2026-05-13
**Status:** IMPLEMENTED (2026-05-13)
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (THR-5, THR-6, THR-13, WID-4, WID-8, WID-9, WID-14)
**Severity:** MED

---

## 1. Problem

EXC-V2 + TAUD-2 covered worker-side exception envelopes and main `on_mount` teardown, but
post-`call_from_thread` callback bodies, reactive watchers, and `watch()`-registered
callbacks still have missing `is_mounted` early-outs. Each missing guard is a potential
`AttributeError` / `NoActiveAppError` / `NoMatches` on unmount-during-callback.

| ID     | Where                                            | Guard missing in                                                         |
|--------|--------------------------------------------------|--------------------------------------------------------------------------|
| THR-5  | `widgets/inline_media.py:440-442`                | `InlineThumbnail._apply_strips` (called from `call_from_thread`)         |
| THR-6  | `widgets/prose.py:431`                           | Inside `_prerender_halfblock` worker, before `call_from_thread(refresh)` |
| THR-13 | `tool_blocks/_streaming.py:925,931-937`          | `_remove_adopted_timer` stopped manually in `on_unmount` but timer callback `_remove_adopted` has no `is_mounted` guard |
| WID-4  | `sub_agent_panel.py:160-174`                     | `watch_child_count`, `watch_error_count`, `watch_elapsed_ms`, `watch_subtree_done` all call `self._header.update(...)` but `_header` is assigned in `compose()` — watchers can fire before compose completes |
| WID-8  | `completion_overlay.py:64-82`                    | `SlashDescPanel._on_candidate` registered via `self.watch()` — can fire after unmount |
| WID-9  | `preview_panel.py:216-228`                       | `on_preview_panel_preview_ready` and `on_preview_panel_plain_ready` message handlers call `self.clear()` / `self.write()` / `_render_syntax()` with no `is_mounted` guard |
| WID-14 | `widgets/plan_panel.py:676-690`                  | `_on_collapse_changed` registered via `self.watch()` — calls `add_class`/`remove_class`/`query_one` with no `is_mounted` guard |

**Clarification on WID-9:** `PreviewPanel.watch_candidate` (line 108) does not itself need a
guard — it only passes control to `_load_preview` which is a `@work(thread=True, exclusive=True)`
worker that uses `post_message` internally and already has cancellation checks. The actual
crash risk is in the two message handlers that mutate the DOM after receiving the worker's
message — they can be dispatched to an already-unmounted widget.

**Clarification on THR-13:** `_remove_adopted_timer` is already manually stopped in
`on_unmount` (line 439). The problem is that `_remove_adopted` (the timer *callback*,
line 931) has no `is_mounted` guard — if the timer fires in the narrow window between
the manual stop check and actual unmount completion, `_remove_adopted` calls `remove_class`
on an unmounted widget. The fix is to add `is_mounted` guard inside `_remove_adopted`, NOT
to route through `ManagedTimerMixin` (which would conflict with `complete()` calling
`_stop_all_managed()`, cancelling the timer before it fires — see existing comment at line 948).

## 2. Fix — per site

### THR-5: `widgets/inline_media.py` — `InlineThumbnail._apply_strips`

`_apply_strips` is called via `self.app.call_from_thread(self._apply_strips, strips)` from
a `@work(thread=True)` body. The call-site already has an `is_mounted` check before
dispatching (line 274), but there is no guard inside `_apply_strips` itself for the
window between dispatch and execution.

**Fix:** Add guard as the first statement of `_apply_strips`:

```python
# hermes_cli/tui/widgets/inline_media.py  (around line 440)
def _apply_strips(self, strips: list[Strip]) -> None:
    if not self.is_mounted:
        return  # guard: widget may unmount between call_from_thread dispatch and execution
    self._strips = strips
    self.refresh()
```

### THR-6: `widgets/prose.py` — `_prerender_halfblock` worker

`_prerender_halfblock` is a `@work(thread=True)` method. At line 431 it calls
`self.app.call_from_thread(self.refresh)`. Accessing `self.app` from a thread when the
widget is unmounted raises `NoActiveAppError`. The correct guard here is an `is_mounted`
check *before* the `call_from_thread` call.

**Note on thread safety:** `is_mounted` is a main-thread property, but checking it in a
worker thread is acceptable as a best-effort guard — if it races, the callback (`self.refresh`)
is harmless when called on an unmounted widget (Textual silently drops refresh calls for
unmounted widgets). The primary win is avoiding the `self.app` access when the app is torn down.

**Fix:** Guard the `call_from_thread` call:

```python
# hermes_cli/tui/widgets/prose.py  (around line 431, inside _prerender_halfblock)
            if not self.is_mounted:
                return  # guard: app may have torn down between PIL work and callback dispatch
            self.app.call_from_thread(self.refresh)
```

### THR-13: `tool_blocks/_streaming.py` — `_remove_adopted` timer callback

`_remove_adopted` (line 931) calls `remove_class("adopted")`. It is guarded by
`if self.is_attached` but NOT by `is_mounted`. `is_attached` is a weaker check —
it can be True for a widget that has been removed from the DOM but whose `on_unmount`
has not yet completed. `remove_class` on such a widget can raise.

**Do NOT route through `ManagedTimerMixin`.** `complete()` (called on terminal states)
invokes `_stop_all_managed()`, which would cancel the adoption timer before it fires.
The existing manual stop in `on_unmount` at line 439 is the correct cancellation path.

**Fix:** Replace the `is_attached` guard with `is_mounted`:

```python
# hermes_cli/tui/tool_blocks/_streaming.py  (around line 931)
def _remove_adopted(self) -> None:
    if not self.is_mounted:  # guard: timer may fire in unmount window
        self._remove_adopted_timer = None
        return
    try:
        self.remove_class("adopted")
    except Exception:
        logger.warning("failed to remove adopted class", exc_info=True)
    self._remove_adopted_timer = None
```

The existing `on_unmount` manual stop (line 439) remains — it is still the primary
cancellation path and is correct. This guard is defense-in-depth for the narrow race window.

### WID-4: `sub_agent_panel.py` — four reactive watchers

`_header` is assigned in `compose()`, not `__init__`. Textual can fire reactive watchers
before `compose()` finishes (during the reactive initialization phase triggered by
`on_mount`-time reactive propagation). All four watchers call `self._header.update(...)`,
which raises `AttributeError` if `_header` does not yet exist.

**Fix:** Add `is_mounted` as the first guard in each of the four methods:

```python
# hermes_cli/tui/sub_agent_panel.py  (lines 160-174)
def watch_child_count(self, v: int) -> None:
    if not self.is_mounted:
        return  # _header assigned in compose(); may not exist yet
    self._header.update(v, self.error_count, self.elapsed_ms, self.subtree_done,
                        error_kinds=self._child_error_kinds)

def watch_error_count(self, v: int) -> None:
    if not self.is_mounted:
        return
    self._header.update(self.child_count, v, self.elapsed_ms, self.subtree_done,
                        error_kinds=self._child_error_kinds)

def watch_elapsed_ms(self, v: int) -> None:
    if not self.is_mounted:
        return
    self._header.update(self.child_count, self.error_count, v, self.subtree_done,
                        error_kinds=self._child_error_kinds)

def watch_subtree_done(self, v: bool) -> None:
    if not self.is_mounted:
        return
    self._header.update(self.child_count, self.error_count, self.elapsed_ms, v,
                        error_kinds=self._child_error_kinds)
```

### WID-8: `completion_overlay.py` — `SlashDescPanel._on_candidate`

`_on_candidate` is registered with `self.watch(self.app, "highlighted_candidate", ...)` in
`on_mount`. Textual's `watch()` registration does not auto-unsubscribe on unmount in
Textual 8.x — the callback can fire after `on_unmount` completes. `self.clear()` and
`self.write()` called on an unmounted `RichLog` raise.

**Fix:** Add guard as the first statement:

```python
# hermes_cli/tui/completion_overlay.py  (around line 64)
def _on_candidate(self, c: object) -> None:
    if not self.is_mounted:
        return  # watch() callbacks survive on_unmount; guard DOM mutations
    if not isinstance(c, SlashCandidate):
        self.clear()
        return
    ...
```

### WID-9: `preview_panel.py` — message handler guards

`_load_preview` uses `post_message` to deliver `PreviewReady` / `PlainReady` events. If
the widget is unmounted before the message is dispatched, the handlers (`on_preview_panel_preview_ready`
at line 216, `on_preview_panel_plain_ready` at line 221) are invoked on an unmounted widget.
Both call `self.clear()` / `self.write()` / `_render_syntax()` which mutate the DOM.

**Fix:** Add guard as the first statement of each handler:

```python
# hermes_cli/tui/preview_panel.py  (around line 216)
def on_preview_panel_preview_ready(self, event: "PreviewPanel.PreviewReady") -> None:
    if not self.is_mounted:
        return  # message may arrive after unmount
    if not self._candidate_matches(event.abs_path):
        return
    self._render_syntax(event.abs_path, event.head)

def on_preview_panel_plain_ready(self, event: "PreviewPanel.PlainReady") -> None:
    if not self.is_mounted:
        return  # message may arrive after unmount
    if not self._candidate_matches(event.abs_path):
        return
    self.clear()
    ...
```

### WID-14: `widgets/plan_panel.py` — `_on_collapse_changed`

`_on_collapse_changed` is registered via `self.watch()` in `on_mount` (line 591). It calls
`self.add_class`, `self.remove_class`, `self._rebuild_header()`, and `self.query_one()` —
all of which can crash on an unmounted widget.

**Fix:** Add guard as the first statement:

```python
# hermes_cli/tui/widgets/plan_panel.py  (around line 676)
def _on_collapse_changed(self, collapsed: bool) -> None:
    if not self.is_mounted:
        return  # watch() callbacks survive on_unmount; guard DOM mutations
    self._collapsed = collapsed
    ...
```

## 3. Scope

**Files changed:**

| File                                          | Change                                    | LOC delta |
|-----------------------------------------------|-------------------------------------------|-----------|
| `hermes_cli/tui/widgets/inline_media.py`      | THR-5: guard in `_apply_strips`           | +3        |
| `hermes_cli/tui/widgets/prose.py`             | THR-6: guard before `call_from_thread`    | +2        |
| `hermes_cli/tui/tool_blocks/_streaming.py`    | THR-13: replace `is_attached` with `is_mounted` in `_remove_adopted` | +4 / -2 |
| `hermes_cli/tui/sub_agent_panel.py`           | WID-4: guard in 4 watchers               | +8        |
| `hermes_cli/tui/completion_overlay.py`        | WID-8: guard in `_on_candidate`          | +2        |
| `hermes_cli/tui/preview_panel.py`             | WID-9: guard in 2 message handlers       | +4        |
| `hermes_cli/tui/widgets/plan_panel.py`        | WID-14: guard in `_on_collapse_changed`  | +2        |
| `tests/tui/_guarded_methods.py`               | New registry file for ILGUARD-1          | +~25      |
| `tests/tui/test_is_mounted_sweep.py`          | New test file                             | +~150     |

Total production delta: ~25 LOC across 7 files. No new abstractions introduced.

**Out of scope:** `watch_collapsed` in `sub_agent_panel.py` (already guarded at line 177).
`PreviewPanel.watch_candidate` itself (line 108) — the watcher does not mutate the DOM
directly; the risk is in the downstream message handlers (WID-9 above).

## 4. Implementation order

No ordering dependencies — each fix is independent. Apply in the order listed in §3
for reviewability (production files first, then test infrastructure).

## 5. Tests

**Test file:** `tests/tui/test_is_mounted_sweep.py`

**Shared test pattern:** Each test uses `run_test` + `pilot`. To simulate an unmounted
widget receiving a late callback, tests directly call the guarded method on a widget
instance whose `_mounted` attribute is patched to `False` (via `monkeypatch` or
`unittest.mock.patch.object`) — this avoids the need to race real timers. Assertions
check that the method returns without raising and that no DOM-mutating calls occur
(verified by mocking `self.refresh`, `self.clear`, `self.write`, `self.add_class`,
`self.remove_class` etc.).

**Unmounting a widget in a pilot:** Use `await widget.remove()` (standard Textual API)
rather than any private `_unmount_widget` method.

**Named tests with assertions:**

- **F1 — `InlineThumbnail._apply_strips` guard**
  - `test_apply_strips_no_op_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Call `widget._apply_strips([Strip.blank(10)])`.
  - Assert `widget._strips` is unchanged (empty) and `widget.refresh` is not called.

- **F2 — `Prose._prerender_halfblock` guard**
  - `test_prerender_halfblock_skips_call_from_thread_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Mock `widget.app.call_from_thread`.
  - Call the unwrapped worker body directly via `widget._prerender_halfblock.__wrapped__(widget, mode, wid, [])`.
    (Empty spans list means no PIL work is done; the guard is reached immediately.)
  - Assert `widget.app.call_from_thread` is not called.

- **F3 — `_remove_adopted` guard (THR-13)**
  - `test_remove_adopted_no_op_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Mock `widget.remove_class`.
  - Call `widget._remove_adopted()`.
  - Assert `widget.remove_class` is not called and `widget._remove_adopted_timer` is `None`.

- **F4a — `watch_child_count` guard**
  - `test_watch_child_count_no_op_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Mock `widget._header.update`.
  - Call `widget.watch_child_count(5)`. Assert `_header.update` not called.

- **F4b — `watch_error_count` guard**
  - `test_watch_error_count_no_op_when_not_mounted`
  - Same pattern. Assert `_header.update` not called.

- **F4c — `watch_elapsed_ms` guard**
  - `test_watch_elapsed_ms_no_op_when_not_mounted`
  - Same pattern. Assert `_header.update` not called.

- **F4d — `watch_subtree_done` guard**
  - `test_watch_subtree_done_no_op_when_not_mounted`
  - Same pattern. Assert `_header.update` not called.

- **F5 — `SlashDescPanel._on_candidate` guard**
  - `test_on_candidate_no_op_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Mock `widget.clear` and `widget.write`.
  - Call `widget._on_candidate(MagicMock(spec=SlashCandidate))`.
  - Assert neither `clear` nor `write` is called.

- **F6a — `on_preview_panel_preview_ready` guard**
  - `test_preview_ready_handler_no_op_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Mock `widget._render_syntax`.
  - Deliver a `PreviewPanel.PreviewReady` event via `widget.on_preview_panel_preview_ready(event)`.
  - Assert `_render_syntax` is not called.

- **F6b — `on_preview_panel_plain_ready` guard**
  - `test_plain_ready_handler_no_op_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Mock `widget.clear` and `widget.write`.
  - Deliver a `PreviewPanel.PlainReady` event.
  - Assert neither `clear` nor `write` is called.

- **F7 — `PlanPanel._on_collapse_changed` guard**
  - `test_on_collapse_changed_no_op_when_not_mounted`
  - Patch `widget.is_mounted` to `False`. Mock `widget.add_class`, `widget.remove_class`, `widget._rebuild_header`.
  - Call `widget._on_collapse_changed(True)`.
  - Assert none of the mocked methods are called.

**Total: 10 named tests** (F4 split into 4a–4d; F6 split into 6a–6b).

## 6. Invariant gate

`TestILGUARD1` in `tests/tui/test_is_mounted_sweep.py` — AST sweep that, for each entry in
`_guarded_methods.py`, asserts the function body's first statement is an `if not self.is_mounted: return`
check (or, for the two-statement case in F6 handlers, that it is within the first two statements).

**Registry format** (`tests/tui/_guarded_methods.py`):

```python
# Each entry: (module_import_path, class_name, method_name)
# The AST sweep imports the source file, parses the class, and checks the method body.
GUARDED_METHODS: list[tuple[str, str, str]] = [
    ("hermes_cli.tui.widgets.inline_media", "InlineThumbnail", "_apply_strips"),
    ("hermes_cli.tui.tool_blocks._streaming", "StreamingToolBlock", "_remove_adopted"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_child_count"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_error_count"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_elapsed_ms"),
    ("hermes_cli.tui.sub_agent_panel", "SubAgentPanel", "watch_subtree_done"),
    ("hermes_cli.tui.completion_overlay", "SlashDescPanel", "_on_candidate"),
    ("hermes_cli.tui.preview_panel", "PreviewPanel", "on_preview_panel_preview_ready"),
    ("hermes_cli.tui.preview_panel", "PreviewPanel", "on_preview_panel_plain_ready"),
    ("hermes_cli.tui.widgets.plan_panel", "PlanPanel", "_on_collapse_changed"),
]
```

Adding a new entry to `GUARDED_METHODS` requires the matching guard to be present in the
production code — the gate will fail otherwise.

**AST check logic:** For each entry, parse the source file with `ast.parse` + `textwrap.dedent`
(required — see `feedback_inspect_getsource_ast_parse.md`), locate the class and method,
and verify the `is_mounted` guard. The exact position rule:

- For all methods except `SlashDescPanel._on_candidate`: the **first statement** of the
  function body must be an `ast.If` that tests `not self.is_mounted` with a body of a
  single `ast.Return`.
- For `SlashDescPanel._on_candidate`: the guard is the **first statement** — before the
  `isinstance` check — so the same first-statement rule applies.

No "within first two statements" flexibility is intended. All 9 registered methods must
have the guard as the absolute first statement.

**Note:** `_prerender_halfblock` (THR-6) is NOT in the registry because the guard is inside
a nested `try/except` block in a worker body — the AST sweep pattern does not apply cleanly.
Its coverage is provided by test F2 alone.

## 7. Risks

Low. Pattern is uniform and well-established (`feedback_textual_widget_test_stubs.md`).

Two non-obvious risks documented:

1. **THR-13 double-stop:** The existing `on_unmount` manual stop of `_remove_adopted_timer`
   remains correct and is not changed. The new `is_mounted` guard in `_remove_adopted` is
   defense-in-depth only. No double-stop introduced.

2. **THR-6 thread-safety:** `is_mounted` is checked from a worker thread. This is a benign
   read race — even if the check races, the worst outcome is `call_from_thread(self.refresh)`
   being called on an unmounted widget, which is a no-op in Textual 8.x.

## 8. Acceptance

- 10 new tests pass (`tests/tui/test_is_mounted_sweep.py`).
- ILGUARD-1 gate passes (with 9 methods in `GUARDED_METHODS` registry; `_prerender_halfblock` excluded as noted).
- Import check: `python3 -c "from hermes_cli.tui.widgets.inline_media import InlineThumbnail; print('OK')"` passes for each changed module.
- No regressions in targeted test files for the changed modules:
  - `tests/tui/test_inline_media.py` — covers `inline_media.py`
  - `tests/tui/test_worker_exception_hardening.py` — covers `_streaming.py` worker paths
  - `tests/tui/test_widget_lifecycle_teardown.py` — covers `sub_agent_panel.py` / `plan_panel.py` lifecycle
  - `tests/tui/test_tool_call_state_machine.py` — covers `_streaming.py` state transitions (THR-13 path)
