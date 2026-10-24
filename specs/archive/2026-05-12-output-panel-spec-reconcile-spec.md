# OutputPanel spec reconcile + ToolPendingLine cleanup spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** LIFE-M4
**Test file:** `tests/tui/test_output_panel_mount_invariant.py`
**Estimated tests:** 5

---

## Summary

`docs/project_output_pane_spec.md:14` and `docs/reference_output_panel_mount_order.md:10–22` declare the OutputPanel suffix trio as `[ToolPendingLine, ThinkingWidget, LiveLineWidget]` and claim all dynamic mounts use `before=output.tool_pending` as anchor. The actual compose at `output_panel.py:283-289` yields `[StartupBannerWidget, LiveLineWidget, ThinkingWidget]` — wrong order AND `ToolPendingLine` is never constructed anywhere in the codebase. `app.py:1269–1278` imports and queries `ToolPendingLine` inside `_mount_inline_media_widget`; the import never resolves and the inner `query_one` always falls through to `output.mount(widget)` with no anchor. Reconcile by updating both stale docs to match real behaviour, replacing the dead anchor with `ThinkingWidget` (consistent with all other dynamic mounts in app.py), and adding an invariant gate.

This is a doc-reconcile + dead-code cleanup, not a behaviour change.

---

## LIFE-M4 — Doc/code drift + dead query path

### Problem

1. `docs/project_output_pane_spec.md:14` claims:
   ```
   Mount order invariant: always `before=output.tool_pending`; trio [ToolPendingLine, ThinkingWidget, LiveLineWidget] must be last
   ```

2. `docs/reference_output_panel_mount_order.md:10–22` describes the same stale contract, listing `ToolPendingLine` as the anchor for all dynamic mounts (MessagePanel, UserEchoPanel, ToolBlock, StreamingToolBlock).

3. `hermes_cli/tui/widgets/output_panel.py:283-289` `compose()` yields:
   ```python
   yield StartupBannerWidget(id="startup-banner")
   yield LiveLineWidget(id="live-line")
   yield ThinkingWidget(id="thinking")
   ```
   `OutputPanelScrollBadge` is mounted at line 232-237 `on_mount()` using `before=self._live_anchor()` — so `ScrollBadge` sits before `LiveLineWidget`. `ToolPendingLine` is absent entirely. The actual fixed-suffix trailing pair is `[LiveLineWidget, ThinkingWidget]`.

4. `hermes_cli/tui/app.py:1261–1278` in `_mount_inline_media_widget`:
   ```python
   try:
       from hermes_cli.tui.tool_blocks import ToolPendingLine
       output = self.query_one(OutputPanel)
       widget = InlineMediaWidget(url=url, kind=kind)
       try:
           tool_pending = output.query_one(ToolPendingLine)
           output.mount(widget, before=tool_pending)
       except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
           output.mount(widget)
   except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
       pass
   ```
   `ToolPendingLine` has no class definition anywhere in `hermes_cli/`. The outer import (`from hermes_cli.tui.tool_blocks import ToolPendingLine`) will raise `ImportError` at runtime, which the outer `except Exception: pass` swallows silently. The `InlineMediaWidget` is therefore never mounted. This is a silent regression.

5. All other dynamic-mount sites in app.py correctly use `before=panel.query_one(ThinkingWidget)` as the anchor (e.g., `echo_user_message` at `app.py:1286`, which mounts at `app.py:1301`).

### Fix

**Four-part fix (two doc updates + code fix + invariant gate):**

**Part 1: Update `docs/project_output_pane_spec.md`**

Edit line 14. Replace:
```
- Mount order invariant: always `before=output.tool_pending`; trio [ToolPendingLine, ThinkingWidget, LiveLineWidget] must be last
```
With:
```
- Mount order invariant: always `before=output.query_one(ThinkingWidget)`; fixed trailing pair `[LiveLineWidget, ThinkingWidget]` must be the last two children of OutputPanel. `StartupBannerWidget` is the first fixed child (composed before dynamic content). `ToolPendingLine` does not exist — the pending-tool affordance is rendered as part of the `StreamingToolBlock` lifecycle, not as a separate widget.
```

**Part 2: Update `docs/reference_output_panel_mount_order.md`**

Replace the compose order block at lines 7–13:
```
**OutputPanel compose order (fixed, always at bottom):**
```
ToolPendingLine   (display:none by default)
ThinkingWidget    (display:none by default)
LiveLineWidget    (always present)
```
```
With:
```
**OutputPanel compose order (fixed children, always present):**
```
StartupBannerWidget   (always present; display toggled by skin/startup state)
[...dynamic content mounts here, before ThinkingWidget...]
OutputPanelScrollBadge  (mounted in on_mount() via before=live_anchor())
LiveLineWidget        (always present)
ThinkingWidget        (display:none by default; activated during streaming)
```
```

Replace the anchor table at lines 15–22:
```
**All dynamic content mounts use `before=output.tool_pending` as anchor:**

| Widget | Call | Mount target |
|---|---|---|
| MessagePanel | `output.new_message()` | `output.mount(mp, before=output.tool_pending)` |
| UserEchoPanel | `app.echo_user_message()` | `output.mount(uep, before=output.tool_pending)` |
| ToolBlock | `app.mount_tool_block()` | `output.mount(tb, before=output.tool_pending)` |
| StreamingToolBlock | `app.open_streaming_tool_block()` | `output.mount(stb, before=output.tool_pending)` |
```
With:
```
**All dynamic content mounts use `before=output.query_one(ThinkingWidget)` as anchor:**

| Widget | Call | Mount target |
|---|---|---|
| MessagePanel | `output.new_message()` | `output.mount(mp, before=output.query_one(ThinkingWidget))` |
| UserEchoPanel | `app.echo_user_message()` | `output.mount(uep, before=output.query_one(ThinkingWidget))` |
| InlineMediaWidget | `app._mount_inline_media_widget()` | `output.mount(widget, before=output.query_one(ThinkingWidget))` |
```
(Remove ToolBlock and StreamingToolBlock rows — verify their actual anchor calls in their mount helpers before updating; those paths are out of scope for this spec.)

**Part 3: Fix `hermes_cli/tui/app.py:1261–1278`**

Replace the entire `_mount_inline_media_widget` body from line 1268 onward with:
```python
try:
    from hermes_cli.tui.widgets.thinking import ThinkingWidget as _TW
    output = self.query_one(OutputPanel)
    widget = InlineMediaWidget(url=url, kind=kind)
    output.mount(widget, before=output.query_one(_TW))
except NoMatches:  # il-ex-1-exempt: best-effort DOM query; ThinkingWidget may not be mounted yet
    pass
except Exception:  # il-ex-1-exempt: non-critical media mount; failure is safe to ignore
    _log.warning("_mount_inline_media_widget failed", exc_info=True)
```

Note: the existing outer `except Exception: pass` at line 1277 is `il-ex-1-exempt`-tagged. The replacement must preserve ILEX-1 compliance by logging on the non-silent path (rule: "See log for details" contract). The `NoMatches` path is a genuine best-effort DOM query; it swallows correctly. The generic `Exception` path now logs a warning.

**Part 4: Add invariant gate ILOP-1**

Add an ILOP-1 assertion to `tests/tui/test_output_panel_mount_invariant.py` (new file). The gate asserts that `OutputPanel.compose()` yields `ThinkingWidget` as its last child and `LiveLineWidget` as its second-to-last child, by inspecting the types of the composed iterator without full app mount.

### Behavior table

| Dynamic mount site | Anchor before fix | Anchor after fix |
|---|---|---|
| `_mount_inline_media_widget` (app.py:1268–1278) | `ToolPendingLine` (import fails silently; widget never mounted) | `ThinkingWidget` (consistent with all other mount sites) |
| `echo_user_message` (app.py:1301) | already `ThinkingWidget` | unchanged |
| `new_message()` in OutputPanel | already `ThinkingWidget` | unchanged |

| OutputPanel state | `children[-1]` type | `children[-2]` type |
|---|---|---|
| After compose (idle) | `ThinkingWidget` | `LiveLineWidget` |
| After compose (streaming) | `ThinkingWidget` | `LiveLineWidget` |

### Tests (5)

- `test_output_panel_last_two_children_order` — instantiate `OutputPanel`, collect types from `compose()` iterator; assert the last type is `ThinkingWidget` and second-to-last is `LiveLineWidget`.
- `test_output_panel_startup_banner_is_first_composed_child` — same compose iterator; assert first type is `StartupBannerWidget`.
- `test_no_tool_pending_line_import_in_app` — read `hermes_cli/tui/app.py` as text; assert `"ToolPendingLine"` does not appear in the file contents (covers both the import and the query_one references).
- `test_output_panel_spec_doc_has_no_tool_pending_line` — read `docs/project_output_pane_spec.md` as text; assert `"ToolPendingLine"` does not appear.
- `test_ilop_1_compose_order_invariant` — re-run the compose iterator in a tight parametrize; assert `list(compose_types)[-2:] == [LiveLineWidget, ThinkingWidget]` with both `OutputPanel()` directly and `OutputPanel(id="test")`. This is the ILOP-1 regression gate.

---

## Implementation order

1. **Part 1 + Part 2** — update both docs first (low-risk; sets the canonical target and confirms human understanding before touching code).
2. **Part 3** — fix `app.py:1268–1278`; the dead import path is silently eating `InlineMediaWidget` mounts. Run `python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"` as import check after.
3. **Part 4** — add ILOP-1 invariant test; run `pytest tests/tui/test_output_panel_mount_invariant.py` to verify all 5 pass.

---

## Test file layout

```python
# tests/tui/test_output_panel_mount_invariant.py

class TestOutputPanelComposeOrder:    # 3 tests
    # test_output_panel_last_two_children_order
    # test_output_panel_startup_banner_is_first_composed_child
    # test_ilop_1_compose_order_invariant

class TestDeadToolPendingLineRemoved:  # 1 test
    # test_no_tool_pending_line_import_in_app

class TestSpecDocAlignment:            # 1 test
    # test_output_panel_spec_doc_has_no_tool_pending_line

# Total: 5 tests
```

Tests do not require full app mount — use `compose()` introspection on a bare `OutputPanel` instance or read source files as text. No `run_test` / `pilot` required.
