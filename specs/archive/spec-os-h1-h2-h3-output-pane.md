# OutputPanel — P1 Bundle (OS-H1 / OS-H2 / OS-H3) Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** OS-H1, OS-H2, OS-H3 (audit `audit_2026-05-03_output_streaming.md`)
**Test file:** `tests/tui/test_output_panel_p1_bundle.py`
**Estimated tests:** 15 (within the 35-test split threshold; no split required)

---

## Summary

Three findings on a single root cause: `docs/project_output_pane_spec.md` and
`docs/reference_output_panel_mount_order.md` describe a `ToolPendingLine`
member of the OutputPanel "suffix trio" that no longer exists in
`OutputPanel.compose()` (the actual suffix is a 2-element pair
`[LiveLineWidget, ThinkingWidget]`). The stale spec seeded cargo-cult code in
`HermesApp._mount_inline_media`, which queries `ToolPendingLine`, always falls
into a `NoMatches` branch, and mounts InlineMediaWidget at the end of
OutputPanel — violating the suffix invariant. A separate-but-related swallow
in `OutputPanel.on_mount` can drop the `OUTPUT_PANEL_WIDTH_READY` signal and
re-open the R4-T-H1 banner race. This spec fixes the call site (OS-H1),
synchronises the spec docs to reality (OS-H2), and hardens the banner-width
publish so the `STARTUP_BANNER_READY` 2 s timeout cannot be hit silently
(OS-H3). All three changes touch the same OutputPanel surface and are bundled
to keep the doc/code edit atomic.

---

## OS-H3 — `OutputPanel.on_mount` silently drops banner-width signal

### Problem

`hermes_cli/tui/widgets/output_panel.py` lines ~201–212:

```python
def on_mount(self) -> None:
    try:
        w = self.size.width
        if w > 0:
            self.app._startup_output_panel_width = max(1, w - 1)
            OUTPUT_PANEL_WIDTH_READY.set()
    except Exception:
        # best-effort UI update; widget may not be mounted
        pass
```

If anything inside the try raises (setattr on a frozen-attr proxy, future
watchers, attribute lookup against a partially-mounted `self.app`), the event
is never set. The startup-banner daemon thread blocks on `OUTPUT_PANEL_WIDTH_READY`
and only wakes after the 2 s `STARTUP_BANNER_READY.wait` timeout — re-opening
the R4-T-H1 banner-race blank-screen window. Violates `.claude/CLAUDE.md`
§"Exception handling" rule 1 (silently swallows; comment "best-effort" is
wrong because the event must be set).

### Fix

Narrow the swallow, log on failure, and publish the event in `finally`
guarded by an actual-success check (so a partial assignment doesn't fire a
stale event):

```python
def on_mount(self) -> None:
    published = False
    try:
        w = self.size.width
        if w > 0:
            self.app._startup_output_panel_width = max(1, w - 1)
            published = True
    except Exception:
        _log.exception("OutputPanel.on_mount: failed to publish startup width")
    finally:
        if published or getattr(self.app, "_startup_output_panel_width", 0) > 0:
            OUTPUT_PANEL_WIDTH_READY.set()
        # else: on_resize will retry once Textual completes initial layout
    # --- unchanged from current implementation (W-11) ---
    badge = OutputPanelScrollBadge()
    anchor = self._live_anchor()
    if anchor is not None:
        self.mount(badge, before=anchor)
    else:
        self.mount(badge)
```

`on_resize` carries the **same `except Exception: pass`** violation (lines 501-508 in the
current file). The hardening claim is false unless `on_resize` is patched too. Apply the
same pattern there — log and continue, no event-fire on failure:

```python
# on_resize (existing scroll-anchor logic omitted for brevity — do not touch it)
if not OUTPUT_PANEL_WIDTH_READY.is_set():
    try:
        w = self.size.width
        if w > 0:
            self.app._startup_output_panel_width = max(1, w - 1)
            OUTPUT_PANEL_WIDTH_READY.set()
    except Exception:
        _log.exception("OutputPanel.on_resize: failed to publish startup width")
```

(`_log` is already defined at module scope — `output_panel.py:4,18`.)

### Behavior table

| Scenario | width | exception inside try | event fires in on_mount? | log emitted? |
|---|---|---|---|---|
| Normal startup | >0 | no | yes | no |
| Pre-layout (width=0) | 0 | no | no (on_resize retries) | no |
| Setattr/watcher raises | n/a | yes | no (on_resize retries) | yes (`_log.exception`) |
| Width already set by test fixture (synthetic: on_resize cannot fire before on_mount in production) | any | no | yes (getattr fallback fires set()) | no |

### Tests (5)

- `test_on_mount_publishes_width_when_positive` — width=80 → event set, `_startup_output_panel_width == 79`.
- `test_on_mount_skips_when_width_zero` — width=0 → event not set, no exception logged.
- `test_on_mount_logs_and_continues_when_setattr_raises` — patch `app` so setattr raises; event not set; `_log.exception` called once with "failed to publish startup width" in message.
- `test_on_mount_idempotent_when_width_already_published` — synthetic precondition: pre-set `_startup_output_panel_width = 50` on the app namespace (exercises the `getattr` fallback; `on_resize` cannot fire before `on_mount` in production); call `on_mount()` with `size.width = 0`; assert event is set and no exception logged.
- `test_on_resize_logs_when_setattr_raises` — patch `app` so setattr raises; simulate `on_resize` with `w > 0`; assert `_log.exception` called once with "OutputPanel.on_resize: failed to publish startup width" in message; event not set; method returns normally (no crash).

---

## OS-H1 — `_mount_inline_media` mounts after live-anchor when ToolPendingLine missing

### Problem

`hermes_cli/tui/app.py` lines ~1417–1426:

```python
try:
    from hermes_cli.tui.tool_blocks import ToolPendingLine
    output = self.query_one(OutputPanel)
    widget = InlineMediaWidget(url=url, kind=kind)
    try:
        tool_pending = output.query_one(ToolPendingLine)
        output.mount(widget, before=tool_pending)
    except NoMatches:
        output.mount(widget)
except Exception:
    pass
```

`OutputPanel.compose()` only yields `StartupBannerWidget`, `LiveLineWidget`,
`ThinkingWidget` — `ToolPendingLine` was deleted upstream. Every call takes
the `NoMatches` branch and `output.mount(widget)` appends *after*
`LiveLineWidget`/`ThinkingWidget`, violating the suffix invariant the spec
was written to protect. After the next turn the widget is stranded below new
content.

The outer `except Exception: pass` additionally hides every other failure
(InlineMediaWidget construction, OutputPanel query) against `.claude/CLAUDE.md`
§"Exception handling".

### Fix

Use the canonical `OutputPanel._live_anchor()` helper (already used by
`new_message`, `echo_user_message`, `open_streaming_tool_block`,
`mount_tool_block`). Drop the `ToolPendingLine` import. Narrow the outer
swallow to log on real failures.

```python
def _mount_inline_media_widget(self, kind: str, url: str) -> None:
    """Mount InlineMediaWidget in output panel. Event-loop only."""
    from hermes_cli.tui.media_player import _inline_media_config
    from hermes_cli.tui.widgets import InlineMediaWidget
    cfg = _inline_media_config()
    if not cfg.enabled:
        return
    try:
        output = self.query_one(OutputPanel)
        widget = InlineMediaWidget(url=url, kind=kind)
        anchor = output._live_anchor()
        if anchor is not None:
            output.mount(widget, before=anchor)
        else:
            output.mount(widget)
    except NoMatches:
        logger.debug("_mount_inline_media_widget: OutputPanel not mounted", exc_info=True)
    except Exception:
        logger.exception("_mount_inline_media_widget: failed to mount InlineMediaWidget")
```

Also **remove** the now-unused import line `from hermes_cli.tui.tool_blocks import ToolPendingLine`
from this function's scope. Grep confirms no other references to `ToolPendingLine` in `app.py`;
no module-scope import exists, so no further cleanup is needed.

### Behavior table

| OutputPanel state | `_live_anchor()` returns | Mount target | Suffix preserved? |
|---|---|---|---|
| Mounted, both live-trio present | LiveLineWidget | `before=LiveLineWidget` | yes |
| Mounted, only ThinkingWidget present | ThinkingWidget | `before=ThinkingWidget` | yes |
| Mounted, neither present (degenerate) | None | append (no anchor) | n/a (best effort) |
| Not mounted | n/a | NoMatches → debug log | n/a |
| Mount raises | n/a | exception logged | n/a |

### Tests (5)

- `test_mount_inline_media_uses_live_anchor` — both LiveLineWidget and ThinkingWidget present; widget mounts before LiveLineWidget; `output.children[-2:]` is `[LiveLineWidget, ThinkingWidget]` (suffix preserved).
- `test_mount_inline_media_falls_back_to_thinking` — LiveLineWidget removed; widget mounts before ThinkingWidget; ThinkingWidget remains last child.
- `test_mount_inline_media_appends_when_no_anchor` — both removed; widget appends (no exception).
- `test_mount_inline_media_logs_when_panel_missing` — OutputPanel not in DOM → `logger.debug` called with `_mount_inline_media_widget: OutputPanel not mounted` in message; no exception.
- `test_mount_inline_media_logs_on_unexpected_failure` — patch `output.mount` to raise `RuntimeError`; `logger.exception` called once; control returns normally.

---

## OS-H2 — Mount-order spec drift: ToolPendingLine no longer in compose

### Problem

`docs/project_output_pane_spec.md` line 14:

> Mount order invariant: always `before=output.tool_pending`; trio
> `[ToolPendingLine, ThinkingWidget, LiveLineWidget]` must be last

`docs/reference_output_panel_mount_order.md` lines 7–13:

```
[...dynamic content...]
ToolPendingLine   (display:none by default)
ThinkingWidget    (display:none by default)
LiveLineWidget    (always present)
```

The compose() reality (verified `widgets/output_panel.py:254-260`) is:

```python
yield StartupBannerWidget(id="startup-banner")
yield LiveLineWidget(id="live-line")
yield ThinkingWidget(id="thinking")
```

Two errors in the docs:
1. `ToolPendingLine` member of the trio does not exist (deleted upstream).
2. The remaining pair's order is `[LiveLineWidget, ThinkingWidget]`, not the
   reverse documented in the reference.

The canonical anchor helper is `OutputPanel._live_anchor()` — the docs still
say `output.tool_pending`, which has no attribute on the current class. This
stale text is what seeded the OS-H1 cargo-cult code.

### Fix

Edit both files. **Doc-only changes; no production code in this section.**

**`docs/reference_output_panel_mount_order.md`** — replace the compose-order
block and table:

```
**OutputPanel compose order (fixed, always at bottom):**
```
[...dynamic content...]
LiveLineWidget    (always present, id="live-line")
ThinkingWidget    (display:none by default, id="thinking")
```

**All dynamic content mounts use `OutputPanel._live_anchor()` as anchor:**

`_live_anchor()` returns the first-present member of
`[LiveLineWidget, ThinkingWidget]` so new mounts land before both,
preserving the suffix invariant.

| Widget | Call | Mount target |
|---|---|---|
| MessagePanel | `output.new_message()` | `output.mount(mp, before=output._live_anchor())` |
| UserEchoPanel | `app.echo_user_message()` | `output.mount(uep, before=output._live_anchor())` |
| ToolBlock | `app.mount_tool_block()` | `output.mount(tb, before=output._live_anchor())` |
| StreamingToolBlock | `app.open_streaming_tool_block()` | `output.mount(stb, before=output._live_anchor())` |
| InlineMediaWidget | `app._mount_inline_media_widget()` | `output.mount(w, before=output._live_anchor())` |
```

**Why this works across turns:** When turn N+1 starts, new content is inserted
`before=_live_anchor()`. Turn N's ToolBlocks/STBs (already mounted before the anchor)
stay correctly ordered *between* turn N's MessagePanel and turn N+1's UserEchoPanel.
No orphaning.

Update the "Bugs this prevents" bullets to remove the `tool_pending`
references and to add:

> - `query_one(ToolPendingLine)` → `NoMatches`; falls back to `mount(widget)`
>   which appends *after* the live-trio, breaking the suffix invariant.
>   (Closed 2026-05-03 — see OS-H1.)

Append a one-line changelog entry at the bottom:

> **2026-05-03** — closed mount-order doc drift: `ToolPendingLine` removed
> from the trio (deleted upstream); canonical anchor is
> `OutputPanel._live_anchor()` (suffix `[LiveLineWidget, ThinkingWidget]`).

**`docs/project_output_pane_spec.md`** — these two edits land in the OS-H3 commit (commit 3), not
the OS-H2 commit, so the Status line is accurate at the point it is written (all three code
changes are already merged when this line appears).

Insert after the closing `---` of the YAML frontmatter block (before the existing
"Spec written 2026-04-12…" line, i.e. at line 7):

```
**Status:** IMPLEMENTED  (kept in sync with 2026-05-03 audit; see OS-H1/H2/H3)
```

Replace bullet on line 14 with:

> - Mount order invariant: always `before=output._live_anchor()`; suffix pair
>   `[LiveLineWidget, ThinkingWidget]` must be last (no `ToolPendingLine` —
>   deleted upstream; the helper returns the first-present member).

### Tests (3)

- `test_compose_suffix_is_live_then_thinking` — instantiate OutputPanel, run compose; assert last two children are `LiveLineWidget` then `ThinkingWidget` in that order. Pins reality so future drift fails fast.
- `test_live_anchor_prefers_live_line` — both present → `_live_anchor()` returns the LiveLineWidget instance.
- `test_live_anchor_falls_back_to_thinking` — remove LiveLineWidget; `_live_anchor()` returns ThinkingWidget. (Re-using existing patterns from `tests/tui/test_mount_order.py`.)

> Note: doc-text changes themselves are not unit-tested. The three tests above
> pin the *contract* the docs now describe, so doc/code drift in either
> direction surfaces as a test failure.

---

## OS-M4 (folded into OS-H1)

The MED-severity finding "OS-M4: outer swallow loses every error" is closed
by the OS-H1 fix block above (narrowed `except Exception: logger.exception(...)`).
No additional code change. Tests covered by `test_mount_inline_media_logs_on_unexpected_failure`.

---

## Implementation order

1. **OS-H2 first** (doc fix, no runtime risk). Edit `docs/reference_output_panel_mount_order.md`
   only in this commit. Updating the reference doc to match reality removes the contract
   ambiguity that informs the OS-H1 fix.
2. **OS-H1 second**. Now that the reference doc says `_live_anchor()`, the call-site
   change is a direct application of the contract. Drop the unused
   `ToolPendingLine` import in the same commit.
3. **OS-H3 third**. Independent surface (banner width signal). Apply the `published`/`finally`
   pattern to `on_mount` (lines 201-212) and the logging-only narrow to `on_resize` (lines
   501-508) in the same commit — both methods are part of the same signal-hardening change.
   Also include the `docs/project_output_pane_spec.md` Status + bullet edits in this commit,
   so the `**Status:** IMPLEMENTED` line is accurate at the moment it lands (all three code
   changes exist in the branch by this point).

All three land in a single PR (atomic spec/code update). Three commits in the
above order keep the diff readable.

---

## Risk / rollback

- **OS-H1**: low. `_live_anchor()` is the helper used by every other dynamic
  mount path; the new code path is identical to what `new_message` already
  does. Rollback: revert one commit; the prior buggy behaviour returns
  (widget mounted at end), but no crash.
- **OS-H2**: zero runtime risk (docs only). Rollback: revert one commit.
- **OS-H3**: low. The new code path is a strict superset of the old one
  (event still fires when width was successfully published; previously
  silent failures now log). The `getattr fallback` in the `finally` block
  guards against firing the event when no width was ever published. Rollback:
  revert one commit; banner-race regression returns to pre-spec behaviour.

If any test in the bundle fails after merge, the offending commit can be
reverted individually — all three commits are independent.

---

## Test file layout

```python
# tests/tui/test_output_panel_p1_bundle.py

class TestOSH3OnMountWidthPublish:        # 4 tests (OS-H3 — on_mount)
    test_on_mount_publishes_width_when_positive
    test_on_mount_skips_when_width_zero
    test_on_mount_logs_and_continues_when_setattr_raises
    test_on_mount_idempotent_when_width_already_published

class TestOSH1MountInlineMedia:            # 5 tests (OS-H1 + OS-M4)
    test_mount_inline_media_uses_live_anchor
    test_mount_inline_media_falls_back_to_thinking
    test_mount_inline_media_appends_when_no_anchor
    test_mount_inline_media_logs_when_panel_missing
    test_mount_inline_media_logs_on_unexpected_failure

class TestOSH2ContractPin:                 # 3 tests (OS-H2 contract)
    test_compose_suffix_is_live_then_thinking
    test_live_anchor_prefers_live_line
    test_live_anchor_falls_back_to_thinking

class TestOSH3OnResizeWidthPublish:        # 1 test (OS-H3 on_resize companion)
    test_on_resize_logs_when_setattr_raises

class TestRegression:                      # 2 tests (cross-cutting)
    # test_inline_media_does_not_break_suffix_invariant_after_turn:
    #   mount two turns of content + InlineMediaWidget in turn 1;
    #   assert output.children[-2:] == [LiveLineWidget, ThinkingWidget] after both turns.
    test_inline_media_does_not_break_suffix_invariant_after_turn
    # test_banner_width_event_fires_within_100ms_under_normal_mount:
    #   App.run_test() with default size; assert OUTPUT_PANEL_WIDTH_READY.is_set()
    #   within 100 ms of mount completes (uses asyncio.wait_for or threading.Event.wait(0.1)).
    test_banner_width_event_fires_within_100ms_under_normal_mount

# Total: 15 tests
```

All tests use `App.run_test()` / Pilot for DOM-bearing assertions and
`types.SimpleNamespace` + monkeypatch for the on_mount setattr-raises case.
No full app runs; targeted file only per `.claude/CLAUDE.md` testing rules.
