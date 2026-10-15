# Streaming Pipeline — Mount Order + Axis Race Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** H2, H5, H6, M2, M5, M6 from `docs/audit_streaming_typewriter_2026-04-25.md`
**Test file:** `tests/tui/test_mount_axis_race.py`
**Estimated tests:** 22

---

## Summary

Six issues on the **chunk → block** delivery path: races between the axis-bus terminal
transition and `append_streaming_line` (H2, M6); the OutputPanel live-output **duo**
mount-order invariant (H5 — `[ThinkingWidget, LiveLineWidget]`);
`StreamingToolBlock._flush_pending` dropping a batch on `NoMatches` (H6);
`replace_body_widget` losing children when the live query mutates mid-iteration
(M2); and the `MessagePanel` child-buffer flush running deferred when it could run
inline at parent registration (M5).

All six paths are **event-loop only**. There is no thread-race surface; the races are
asyncio re-entry races (e.g. `set_axis` watchers calling back into the service before
the caller resumes).

---

## Shared module constant (used by H2, M6, and existing call sites)

`tools.py` duplicates the terminal-state 4-tuple at three sites:

| Site | Kind | Actual line |
|---|---|---|
| `_terminalize_tool_view` | local `_terminal = (...)` variable | 661 |
| `append_tool_output` | inline tuple in `if view.state in (...)` | 1195–1196 |
| `complete_tool_call` | local `_terminal = (...)` variable | 1231 |

Hoist to a module-level constant in `services/tools.py`:

```python
_TERMINAL_STATES = (
    ToolCallState.DONE,
    ToolCallState.ERROR,
    ToolCallState.CANCELLED,
    ToolCallState.REMOVED,
)
```

Replace the two local `_terminal` variable assignments (lines 661, 1231) and
the inline tuple (lines 1195–1196) with `_TERMINAL_STATES` references. This is
a mechanical refactor; no behaviour change. The H2/M6 helper below uses the
same constant.

---

## H2 — Race: `append_tool_output` → `append_streaming_line` drops final chunk

### Problem (latent — defence in depth)

`hermes_cli/tui/services/tools.py:1184-1203`:

```python
def append_tool_output(self, tool_call_id: str, line: str) -> None:
    if not line:
        return
    view = self._tool_views_by_id.get(tool_call_id)
    if view is None:
        logger.warning("append_tool_output: unknown tool_call_id=%s", tool_call_id)
        return
    if view.state in (ToolCallState.DONE, ToolCallState.ERROR,
                      ToolCallState.CANCELLED, ToolCallState.REMOVED):
        return
    if view.state == ToolCallState.STARTED:
        self._set_view_state(view, ToolCallState.STREAMING)
    self.append_streaming_line(tool_call_id, line)
```

`_set_view_state` (line 179) internally calls `set_axis`, which fires any
registered axis watchers. `add_axis_watcher` (tools.py:84) has **zero
production callers today** — only tests register watchers. So the race cannot
fire in production right now. Risk is latent: the moment any service registers
a watcher that ends a tool early (e.g. cancel-on-error, max-output guard),
`_set_view_state(...)` at line 1202 will fire that watcher reentrantly, which
may call `_terminalize_tool_view`, popping both
`self._tool_views_by_id[tool_call_id]` and
`self.app._active_streaming_blocks[tool_call_id]`. `append_streaming_line` at
line 1203 then runs against the popped state and silently discards the chunk
via the early-return at tools.py:451-452.

The fix lands now as defence in depth and as a stable extension point for
future watcher registrations. Test simulates the future watcher via a
`_set_view_state` monkey-patch.

### Fix

Re-validate after the axis transition. Add a private helper used by H2 and M6:

```python
def _live_block_for_streaming(self, tool_call_id: str):
    """Return the live StreamingToolBlock if the view is non-terminal, else None.

    Terminal set matches append_tool_output gate exactly: DONE, ERROR,
    CANCELLED, REMOVED.
    """
    view = self._tool_views_by_id.get(tool_call_id)
    block = self.app._active_streaming_blocks.get(tool_call_id)
    if view is None or block is None:
        return None
    if view.state in _TERMINAL_STATES:
        return None
    return block
```

Patch `append_tool_output` (tools.py:1184-1203): after the `_set_view_state` call,
re-fetch via the helper; drop with a `logger.debug` if terminal:

```python
if view.state == ToolCallState.STARTED:
    self._set_view_state(view, ToolCallState.STREAMING)
if self._live_block_for_streaming(tool_call_id) is None:
    logger.debug("append_tool_output: block gone post-axis for id=%s", tool_call_id)
    return
self.append_streaming_line(tool_call_id, line)
```

(`append_streaming_line` keeps its own internal `block is None` guard; the helper
add covers the diagnostic log + early-return symmetry with M6.)

### Tests (3) — `TestH2AppendAfterTerminalize`

- `test_append_after_terminalize_drops_with_log` — call `complete_tool_call`,
  then `append_tool_output(call_id, "late")`; assert no exception, debug log
  `"block gone post-axis"` captured, no entry on the (now-popped) block.
- `test_append_during_streaming_delivers` — happy-path regression: STARTED → axis
  fires → STREAMING; assert `block.append_line` called once with the chunk.
- `test_append_with_terminalize_during_set_view_state` — patch
  `hermes_cli.tui.services.tools.ToolService._set_view_state` to call
  `service._terminalize_tool_view` as a side effect (simulating a future
  watcher-triggered teardown); assert chunk dropped, debug log captured, no
  `KeyError` / `AttributeError` on the popped view.

---

## M6 — Migrate `append_streaming_line` to the helper

### Problem

`hermes_cli/tui/services/tools.py:424-432`:

```python
def append_streaming_line(self, tool_call_id: str, line: str) -> None:
    """Append a line to the named streaming block. Event-loop only."""
    block = self.app._active_streaming_blocks.get(tool_call_id)
    if block is None:
        return
    block.append_line(line)
    panel = self._get_output_panel()
    if panel is not None and not panel._user_scrolled_up:
        self.app.call_after_refresh(panel.scroll_end, animate=False)
```

Today this only checks `block is None`. It does **not** check view state.
`_terminalize_tool_view` pops the block (line 685) before returning, so there
is no steady-state window where view=DONE and block=non-None. However, a
direct call from a non-service caller that does `_active_streaming_blocks[id]
= block` bypass without a paired view update can leave this asymmetry.
More importantly: H2's helper (`_live_block_for_streaming`) already guards
`append_tool_output`, but callers that invoke `append_streaming_line` directly
(e.g. future CLI adapters) bypass that gate. Migrating `append_streaming_line`
to use the same helper provides symmetric defence and a single diagnostic path
for all callers.

### Fix

Migrate `append_streaming_line` to use `_live_block_for_streaming`:

```python
def append_streaming_line(self, tool_call_id: str, line: str) -> None:
    """Append a line to the named streaming block. Event-loop only."""
    block = self._live_block_for_streaming(tool_call_id)
    if block is None:
        return
    block.append_line(line)
    panel = self._get_output_panel()
    if panel is not None and not panel._user_scrolled_up:
        self.app.call_after_refresh(panel.scroll_end, animate=False)
```

This is a small **behaviour change**: previously, calls with a non-None block
but a terminal view-state would write a line that vanished on teardown.
After migration the call no-ops cleanly. Document this in the commit message;
test M6.1 codifies the new behaviour.

### Tests (2) — `TestM6AppendStreamingLineGuards`

- `test_append_streaming_line_noops_when_view_terminal` — set view state to
  DONE while leaving block in `_active_streaming_blocks`; call
  `append_streaming_line(call_id, "late")`; assert `block.append_line` was
  not called and method returned None silently. Codifies new no-op behaviour.
- `test_append_streaming_line_writes_during_streaming` — view in STREAMING
  state, block present; call `append_streaming_line(call_id, "ok")`; assert
  `block.append_line("ok")` called once and scroll_end scheduled.

---

## H5 — OutputPanel live-output duo mount-order invariant not enforced

### Problem

OutputPanel composes:

```python
# hermes_cli/tui/widgets/__init__.py:345-351
def compose(self) -> ComposeResult:
    yield StartupBannerWidget(id="startup-banner")
    yield ThinkingWidget(id="thinking")
    yield LiveLineWidget(id="live-line")
```

The invariant is: the **last two children** are exactly
`[ThinkingWidget, LiveLineWidget]` in that order. `tests/tui/test_mount_order.py`
already calls this the "live-output duo".

(Historical note: an earlier `reference_output_panel_mount_order.md` memory
and the audit doc both call this a "trio" with `ToolPendingLine` at the head.
That class does not exist in the current codebase — `app.py:1221` imports it
inside an `except Exception: pass` block (app.py:1229), so the import error
is swallowed and the surrounding code becomes a no-op. Treat the duo as the
sole invariant; the trio framing in the audit doc is stale and must be
corrected as part of this spec or in a follow-up.)

`new_message` at `widgets/__init__.py:366` (mount call at line 376) already
uses `before=self.query_one(ThinkingWidget)`, which keeps the duo at the
suffix **so long as ThinkingWidget is present**. The hardening below makes
that implicit guarantee explicit and adds a regression net.

### Fix

Add a `_live_anchor` helper and use it from `new_message` and any future
dynamic OutputPanel mount paths:

```python
# hermes_cli/tui/widgets/__init__.py — on OutputPanel
def _live_anchor(self) -> Widget | None:
    """Return the first-present live-output member, or None if neither composed.

    Order: ThinkingWidget then LiveLineWidget. Returning the *first present*
    member means new mounts land before both, preserving the suffix invariant
    [ThinkingWidget, LiveLineWidget].
    """
    for cls in (ThinkingWidget, LiveLineWidget):
        try:
            return self.query_one(cls)
        except NoMatches:
            continue
    return None
```

Patch `new_message` (line 376): replace `before=self.query_one(ThinkingWidget)`
with `before=self._live_anchor()`. When the anchor is None (impossible at
runtime since both are composed), fall back to `self.mount(panel,
before=self.children[-1])` if children exist, else `self.mount(panel)` — this
preserves the suffix invariant even in the degenerate state. A plain
`self.mount(panel)` without `before=` would append AFTER LiveLineWidget and
must not be used as the fallback.

**Audit step in implementation:** grep `OutputPanel.*\.mount\(` and `output.mount(`
across `hermes_cli/tui/` and `hermes_cli/tui/widgets/`. Every dynamic
OutputPanel mount must use `_live_anchor()` unless intentionally mounting
into the suffix. List the audited sites in the commit message.

### Tests (2) — `TestH5OutputPanelDuoInvariant`

- `test_new_message_preserves_duo_order` — start with composed OutputPanel;
  call `new_message`; assert `list(output.children)[-2:]` is
  `[ThinkingWidget, LiveLineWidget]` (by class).
- `test_property_duo_invariant_after_random_ops` — property test:
  apply a random sequence (length ≤ 8, seeded `random.Random(42)`,
  30 iterations) drawn from real ops only:
  - `output.new_message(user_text=f"u-{i}")`
  - `output.flush_live()` (real method, line 413)
  - `output.evict_old_turns()` (real method, line 387)

  After each step assert the suffix invariant: last 2 children are exactly
  `[ThinkingWidget, LiveLineWidget]`.

---

## H6 — `_flush_pending` drops batch on `NoMatches`

### Problem

`hermes_cli/tui/tool_blocks/_streaming.py:482-491`:

```python
batch = self._pending
self._pending = []

log = self._cached_body_log
if log is None:
    try:
        log = self._body.query_one(CopyableRichLog)
        self._cached_body_log = log
    except NoMatches:
        return    # batch is gone — never re-queued
```

After the first `NoMatches`, `batch` is local; `self._pending` is empty; the
batch is dropped. Every subsequent chunk is appended to `_pending`, but if the
log widget never appears, every flush silently discards more.

### Fix

Re-prepend the batch to `_pending` (preserving arrival order — `_pending` is a
`list[tuple[Text, str]]`, not a deque) and bump a retry counter. Cap retries at
`_FLUSH_MAX_RETRIES = 32` (≈ 530 ms at the 60 Hz render timer; ≈ 3.2 s at the
slow-flush 10 Hz fallback — long enough for any plausible mount delay, short
enough to surface a real bug). On exhaustion, log with traceback and mark the
block broken so further `_enqueue` calls drop loudly:

```python
# at the top of the file (module constants)
_FLUSH_MAX_RETRIES = 32

# in StreamingToolBlock.__init__ near self._pending init (line ~123):
self._pending: list[tuple[Text, str]] = []
self._flush_retry: int = 0
self._broken: bool = False

# in _flush_pending (replacing the bare `return` after NoMatches):
log = self._cached_body_log
if log is None:
    try:
        log = self._body.query_one(CopyableRichLog)
        self._cached_body_log = log
    except NoMatches:
        self._flush_retry += 1
        if self._flush_retry >= _FLUSH_MAX_RETRIES:
            # inside except NoMatches: traceback preserved by logger.exception
            logger.exception(
                "body log never appeared after %d retries; marking block broken",
                self._flush_retry,
            )
            self._broken = True
            self._pending.clear()
            return
        # Body log not yet mounted — re-prepend batch and retry next tick.
        # Bounded by _FLUSH_MAX_RETRIES; loud log on exhaustion above.
        logger.debug(
            "body log not mounted; retry %d/%d", self._flush_retry, _FLUSH_MAX_RETRIES
        )
        self._pending = batch + self._pending
        return
```

Patch `append_line` (`_streaming.py:220`; the line that does
`self._pending.append(...)` is line 242) to short-circuit on `_broken` with
a debug log before any work:

```python
def append_line(self, raw: str) -> None:
    if self._broken:
        logger.debug("dropping line on broken block (call_id=%s)", self._tool_call_id)
        return
    ...  # existing body
```

Also add the `_broken` guard to the three secondary query sites that bypass
`_flush_pending` but share the same `_cached_body_log` pattern:

- `rerender_window` (line 555) — guard at entry:
  ```python
  def rerender_window(self, start: int, end: int) -> None:
      if self._broken:
          return
      ...
  ```
- `reveal_lines` (line 570) — guard at entry:
  ```python
  def reveal_lines(self, start: int, end: int) -> None:
      if self._broken:
          return
      ...
  ```
- `collapse_to` (line 580) — guard at entry:
  ```python
  def collapse_to(self, new_end: int) -> None:
      if self._broken:
          return
      ...
  ```

These guards are plain early-returns (no log): the `_flush_pending` exhaustion
path already logs with `logger.exception` and sets `_broken`; subsequent
attempts from omission-bar callbacks are expected no-ops and needn't re-log.

Module logger: `_streaming.py:14` already has `logger = logging.getLogger(__name__)`.
Use `logger`, not `_log`. (Spec snippets above already use `logger`.)

### Tests (6) — `TestH6FlushPendingRequeue`

- `test_flush_pending_requeues_batch_on_nomatches` — patch `self._body.query_one`
  to raise `NoMatches` once, then succeed; enqueue two lines; call `_flush_pending`
  twice; assert both lines visible on the log on the second call, in arrival order;
  assert `_flush_retry` is 0 after success.
- `test_flush_pending_marks_broken_after_retry_exhaustion` — `query_one` always
  raises; call `_flush_pending` `_FLUSH_MAX_RETRIES` times; assert `_broken` is
  True, `logger.exception` captured with the expected message, `_pending` is empty.
- `test_broken_block_drops_subsequent_lines_loudly` — set `_broken = True`; call
  `append_line("late")`; assert `logger.debug("dropping line on broken block ...")`
  captured, `_pending` empty (no append occurred).
- `test_rerender_window_noops_when_broken` — set `_broken = True`; call
  `rerender_window(0, 3)`; assert log's `clear` was NOT called and no exception raised.
- `test_reveal_lines_noops_when_broken` — set `_broken = True`; call
  `reveal_lines(0, 2)`; assert no `write_with_source` calls and no exception raised.
- `test_collapse_to_noops_when_broken` — set `_broken = True`; call `collapse_to(1)`;
  assert log's `clear` was NOT called and no exception raised.

---

## M2 — `replace_body_widget` mutates a live query

### Problem

`hermes_cli/tui/tool_blocks/_block.py:328-349` (`replace_body_widget`):

```python
for old_log in self._body.query(CopyableRichLog):
    old_log.remove()
for old_footer in self._body.query(BodyFooter):
    old_footer.remove()
self._body.mount(widget)
```

`self._body.query(...)` returns a `DOMQuery` that re-evaluates lazily. Removing
during iteration is a Textual footgun: order of visitation can shift, and
re-entry from a `Widget.on_unmount` callback (event-loop re-entry, not threads)
can hit a half-mutated tree. There is **no thread race** here — both
`replace_body_widget` (called from `tool_panel/_completion.py:216`) and any
`finalize` path are event-loop only. The risk is asyncio re-entry, not
preemption.

### Fix

Snapshot the queries to plain lists before iterating. Preserve all current
state book-keeping at lines 343-349. Keep the function event-loop-only —
no `threading.Lock`. Minimal patch:

```python
def replace_body_widget(self, widget: Widget, *, plain_text: str = "") -> None:
    from hermes_cli.tui.body_renderers._grammar import BodyFooter  # deferred
    prev = getattr(self, "_rendered_body_widget", None)
    if prev is not None and getattr(prev, "is_attached", False):
        prev.remove()
    for old_log in list(self._body.query(CopyableRichLog)):     # snapshot
        old_log.remove()
    for old_footer in list(self._body.query(BodyFooter)):       # snapshot
        old_footer.remove()
    self._body.mount(widget)
    self._rendered_body_widget = widget
    if plain_text:
        self._body.mount(BodyFooter())
    self._rendered_plain_text = plain_text
    line_count = len(plain_text.splitlines())
    self._header._line_count = line_count
    self._header._has_affordances = line_count > 0
```

The two `list(...)` wrappers are the entire fix. All bookkeeping at
lines 327-333 stays intact. No Lock, no `_in_replace` flag — Textual's
`Widget.remove()` is itself event-loop synchronous on the same task, and
re-entry through `on_unmount` is rare enough that the snapshot is the
correct minimum guard.

### Tests (2) — `TestM2ReplaceBodyAtomic`

- `test_replace_body_widget_preserves_bookkeeping` — call once with
  `plain_text="line1\nline2"`; assert `_rendered_body_widget is widget`,
  `_rendered_plain_text == "line1\nline2"`, `_header._line_count == 2`,
  `_header._has_affordances is True`, body has exactly the new widget +
  one BodyFooter.
- `test_replace_body_widget_idempotent_double_call` — call twice with two
  different widgets; assert second call removed first widget, body has
  the second widget only, no stacking.

---

## M5 — Child-buffer flush deferred when it could be inline at registration

### Problem

`hermes_cli/tui/widgets/message_panel.py:404-414`:

```python
if parent_tool_call_id is not None:
    parent = self._subagent_panels.get(parent_tool_call_id)
    if parent is not None:
        parent.add_child_panel(block)
        return
    # Race: child arrives before parent — buffer
    self._child_buffer.setdefault(parent_tool_call_id, []).append(block)
    if parent_tool_call_id not in self._flush_scheduled:
        self._flush_scheduled.add(parent_tool_call_id)
        self.call_after_refresh(self._flush_child_buffer, parent_tool_call_id)
    return
```

Children buffered before the parent panel is registered. Flush is deferred via
`call_after_refresh`. Two children racing with parent registration can land
out-of-order: parent registers between two `call_after_refresh` callbacks; the
later child runs through `_mount_nonprose_block` directly while the earlier
child is still queued in `_flush_child_buffer`.

### Fix

Drain inline at the registration site. Lines 580-586 in
`message_panel.py` register and mount the parent SubAgentPanel:

```python
if cat_enum == ToolCategory.AGENT:
    panel = SubAgentPanel(depth=depth)
    block._tool_panel = panel
    if tool_call_id:
        self._subagent_panels[tool_call_id] = panel
    self._mount_nonprose_block(panel, parent_tool_call_id=parent_tool_call_id)
```

Patch: register the panel, mount it, then drain any buffered children
synchronously. The drain must come AFTER `_mount_nonprose_block` because
`add_child_panel` (sub_agent_panel.py:197) calls `self._body.mount(child)` and
inspects `self._body.children` to update sibling gutter styling — both require
`self._body` to be in the DOM. Pre-mount drain would leave `self._body.children`
empty for every call, silently corrupting the gutter state for all siblings
except the last. This matches the existing `_flush_child_buffer` pattern, which
already defers to `call_after_refresh` (post-mount):

```python
if tool_call_id:
    self._subagent_panels[tool_call_id] = panel
    pending = self._child_buffer.pop(tool_call_id, [])
    self._flush_scheduled.discard(tool_call_id)   # cancel any deferred flush
else:
    pending = []
self._mount_nonprose_block(panel, parent_tool_call_id=parent_tool_call_id)
# Drain after mount — add_child_panel needs self._body in the DOM for
# correct sibling-gutter styling.
for child in pending:
    panel.add_child_panel(child)
```

`_flush_child_buffer` (line 441) stays as the safety net for the
buffer-without-registration case; the `discard` above prevents a duplicate
no-op flush.

### Tests (3) — `TestM5ChildBufferFlush`

- `test_child_buffer_flushes_in_arrival_order` — emit three child
  `_mount_nonprose_block` calls with parent_tool_call_id="A"; then create a
  SubAgentPanel registered under "A"; assert `panel.add_child_panel` was
  called three times in arrival order.
- `test_child_buffer_flush_synchronous_at_registration` — patch
  `panel.add_child_panel` with a mock; pre-seed `_child_buffer["A"]` with two
  blocks; trigger the registration path (the code at message_panel.py:583-586
  with the new drain inserted, including the `_mount_nonprose_block` call so
  the panel is in the DOM before drain); immediately after the full block
  returns and **before any additional `await pilot.pause()`**, assert
  `panel.add_child_panel.call_count == 2`. Confirms no second `call_after_refresh`
  was scheduled for the already-drained buffer.
- `test_child_buffer_flush_scheduled_cleared` — pre-seed `_flush_scheduled` with
  "A" and `_child_buffer["A"]` with one block; register parent "A"; assert
  `_child_buffer.get("A")` is None and `"A" not in _flush_scheduled`.

---

## Implementation order

1. **`_TERMINAL_STATES` hoist** — module constant in `services/tools.py`,
   replace 2 local `_terminal` variable assignments (lines 661, 1231) and 1
   inline tuple (lines 1195–1196). Mechanical, no behaviour change.
2. **H6** — isolated to `tool_blocks/_streaming.py`. Module logger already
   present at line 14 (`logger`).
3. **M5** — isolated to `widgets/message_panel.py`.
4. **H2 + M6** — uses `_TERMINAL_STATES` and introduces `_live_block_for_streaming`
   helper in `services/tools.py`. H2 patches `append_tool_output`; M6 migrates
   `append_streaming_line` to use the same helper (symmetric guard for direct
   callers that bypass `append_tool_output`).
5. **H5** — independent of (4); touches `widgets/__init__.py` only. Land in
   parallel with (4) or after.
6. **M2** — last. Touches `tool_blocks/_block.py` widget hierarchy.

---

## Test file layout

```python
# tests/tui/test_mount_axis_race.py

class TestH2AppendAfterTerminalize: ...                # 3 tests
class TestM6AppendStreamingLineGuards: ...             # 2 tests
class TestH5OutputPanelDuoInvariant: ...               # 2 tests (1 property)
class TestH6FlushPendingRequeue: ...                   # 6 tests (3 flush + 3 broken guards)
class TestM2ReplaceBodyAtomic: ...                     # 2 tests
class TestM5ChildBufferFlush: ...                      # 3 tests
class TestStreamingDispatchHappyPath: ...              # 4 regression guards
# Total: 22 tests
```

Counts: 3 + 2 + 2 + 6 + 2 + 3 + 4 = **22**.

### Regression guards (`TestStreamingDispatchHappyPath`, 4 tests)

- `test_started_to_streaming_to_done_no_lost_chunks` — full lifecycle:
  `start_streaming_tool_call` → 5× `append_tool_output` → `complete_tool_call`;
  assert all 5 lines on the block, view in DONE, block popped from
  `_active_streaming_blocks`.
- `test_replace_body_widget_after_streaming_no_loss` — stream 3 lines, complete,
  call `replace_body_widget` with a renderer; assert `_rendered_plain_text`
  contains all 3 original lines (post-completion classification path).
- `test_subagent_with_buffered_children_emits_full_tree` — register child
  panels before parent SubAgentPanel; complete the registration; assert
  MessagePanel DOM has parent → children in declared order.
- `test_outputpanel_duo_invariant_after_full_turn` — drive a full turn: user
  message → streaming tool → complete → assistant message; at every
  `await pilot.pause()` boundary, assert `list(output.children)[-2:]` is
  `[ThinkingWidget, LiveLineWidget]` by class.

Mount-order tests use `run_test` / `pilot` since DOM ordering is the assertion.
Re-entry tests use side-effect monkey-patches on `set_axis` /
`_terminalize_tool_view` rather than threads, since every patched site is
event-loop only.
