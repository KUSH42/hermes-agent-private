# Tests — Web output panel test harness spec

**Status:** DRAFT
**Implementation:** not started <!-- not started | partial | complete -->
**Acceptance:** unverified <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-15
**Branch base:** `feat/textual-migration`
**Addresses:** WH-1, WH-2; completion plan row FU-3 (split from the WG spec on 2026-10-15)
**Test files:** `tests/tui/test_web_integration.py`
**Estimated tests:** 2
**Used by:** `2026-10-13-web-markdown-acceptance-gap-spec.md` (WG-1, width floors)
**Recommended profile:** M. Plan row FU-3 in `specs/tool-placement-completion-plan.md` assigns it; the plan's "Recommended implementation order and model guidance" section defines the profile's model and reasoning effort. The profile approves nothing.

Review log: split from the WG spec on 2026-10-15 after WG pass 3; WG pass-3
findings 1 (stylesheet loading), 6 (scene construction), and 11 (harness
order) are applied here. Pass 1 (2026-10-15, with WG-1 pass 4) found 3 HIGH,
5 MEDIUM, and 1 LOW in this file; all applied; none rejected. Pass 2
(2026-10-15, with WG-1 pass 5) found 0 HIGH, 2 MEDIUM, 4 LOW in this file;
all applied; none rejected. Pass 3 (2026-10-15, with WG-1 pass 6) found
0 HIGH, 1 MEDIUM, 1 LOW in this file; all applied; none rejected. By the
user's 2026-10-15 instruction, no further review pass starts.

---

## Summary

Width floors apply only through `OutputPanel._resolve_pass`, and floor
presentation depends on `hermes.tcss`. The current web test harness has
neither. This spec adds a harness that hosts web panels inside a real
`OutputPanel` with the production stylesheet, and a native capture scene for
the WG-1 terminal evidence. It changes test infrastructure and two capture
scripts (`scripts/capture_web_markdown.py` and
`scripts/capture_web_renderers.py`); it changes no production code.

---

## WH-1 — The web harness has no OutputPanel and no production stylesheet

### Problem

`WebApp` (`tests/tui/test_web_integration.py:61-98`) sets only inline `CSS`
(line 62), mounts one `ToolPanel` in a bare `VerticalScroll` (lines 92-94),
and sets `_svc_tools._get_output_panel = lambda: None` (line 84). No
`_resolve_pass` runs, so no floor can apply, and `hermes.tcss` rules
(including `scrollbar-gutter: stable` at `hermes.tcss:217`) are absent.
`CaptureApp` (`scripts/capture_web_renderers.py:35-36`) loads `hermes.tcss`
through `CSS_PATH`, but it subclasses `WebApp` and keeps the bare container.

### Fix

1. Restructure `WebApp.__init__` (lines 64-90): create `_svc_tools`
   (line 81) and the `_active_streaming_blocks` dict (line 77) before any
   panel construction; then build panels. Add keyword
   `build_default_panel: bool = True`.
2. Add module-level `make_web_panel(app, call_id, tool_name, state) ->
   tuple[StreamingToolBlock, ToolPanel, ToolCallViewState]`. It builds the
   block and the `ToolPanel` with `id=call_id`, calls `set_tool_args({})`,
   builds the `ToolCallViewState` as lines 71-73 do, sets
   `block._tool_panel` and `block._tool_call_id`, registers the view in
   `app._svc_tools._tool_views_by_id[call_id]` and the block in
   `app._active_streaming_blocks[call_id]`, and binds the view to the panel
   through the production path `app._svc_tools._associate_tool_panel(view,
   panel)` (`services/tools.py:1395`), so the panel's axis watcher is
   attached. It returns `(block, panel, view)`.
3. When `build_default_panel` is True, `WebApp` calls
   `make_web_panel(self, "synthetic-call", name, ToolCallState.STREAMING)`,
   keeps `self.block`, `self.panel`, and `self.view`, and sets
   `self.panel._user_override_tier = DensityTier.HERO` as today. Line 82's
   dictionary replacement is removed; registration happens in
   `make_web_panel`. Existing `WebApp` behavior is otherwise unchanged.
4. Add `WebOutputApp(WebApp)` in the same module:
   - `CSS_PATH` = the repository's `hermes_cli/tui/hermes.tcss`, resolved from
     the test file's location; keep `WebApp.CSS` as inline CSS.
   - `compose` yields one `OutputPanel`. On mount, each panel is mounted
     into it before its live anchor (`OutputPanel._live_anchor()`,
     `widgets/output_panel.py:516`), as
     `docs/reference_output_panel_mount_order.md` requires.
   - After compose, `_svc_tools._get_output_panel` returns that
     `OutputPanel`.
   - Scroll actions and assertions target the `OutputPanel`
     (a `ScrollableContainer`, `widgets/output_panel.py:49`).
5. Stop rule: if `OutputPanel` cannot mount outside `HermesApp`, stop and
   return this spec to review with the error. Do not substitute a private
   resolve call.

### Acceptance criteria

- Precondition: `WebOutputApp("web_extract")` under Pilot at 100x35.
  Action: complete the call through `WebApp.complete` (real
  `complete_tool_call`), then resize to 32x20 and pause. Result: the panel's
  parent chain contains the `OutputPanel`; the panel's resolver received a
  `LayoutInputs.width` equal to the measured block width after the resize;
  a `hermes.tcss` rule is in effect (the `OutputPanel` has
  `scrollbar-gutter: stable`). Failure: no resolver call with the measured
  width, or the default stylesheet only. Verification: Pilot test.

### Tests (1)

- `test_web_output_app_resolves_panels_through_output_panel` — the acceptance
  fixture. Why: floor tests are meaningless if no resolve pass runs.

---

## WH-2 — No native capture scene covers floors

### Problem

WG-1's native evidence needs a web panel, a non-web panel, a nested child
panel, and a call that finishes while the terminal is narrow, under the
production skin. `MarkdownCaptureApp` (`scripts/capture_web_markdown.py:16`)
shows one web panel only.

### Fix

Add `FloorCaptureApp(SkinCaptureMixin, WebOutputApp)` in
`scripts/capture_web_markdown.py`, selected by a new `--floor-scene` flag in
`main` (argument parser at line 29). Signature:
`FloorCaptureApp(skin: Path, focus_log: Path | None = None)`; `main` passes
`ROOT / 'hermes_cli/skins/hermes/DESIGN.md'` as `skin`. It passes
`"web_extract"` as `name` to `WebApp.__init__`
(`tests/tui/test_web_integration.py:64`). The `synthetic-call` panel that
`WebApp.__init__` builds is never mounted: `FloorCaptureApp.on_mount`
(Fix step 3) replaces `WebOutputApp`'s mount and mounts only the four scene
panels. It stores the scene
panels in `self.scene_panels: dict[str, ToolPanel]` (key = call id).

1. **Skin and bindings.** Move the skin-variable loading of `CaptureApp`
   (`__init__` skin loading and `get_css_variables`,
   `scripts/capture_web_renderers.py:41-55`) into one mixin
   `SkinCaptureMixin` in that module. `CaptureApp` and `FloorCaptureApp` both
   use it. The scene uses the skin that `main` already passes
   (`hermes_cli/skins/hermes/DESIGN.md`). Bindings, all with
   `priority=True` because the focused `ToolPanel` binds `f` and `e` itself
   (`_core.py:193`, `:206`): `q` quit, `e` scroll the `OutputPanel` to the
   end, `f` finish the streaming call. `FloorCaptureApp` passes
   `build_default_panel=False`, so only the scene panels exist.
2. **Panels, in mount order, each built with `make_web_panel`:**
   1. `scene-web-extract`, `web_extract`, completed through
      `complete_tool_call` with `raw_result("web_extract", STRUCTURE)` from
      `tests/tui/test_web_markdown.py:55`.
   2. `scene-terminal`, `terminal`, completed through `complete_tool_call`
      with the `raw_result` argument set to the 30 lines `line 1` ..
      `line 30` joined by `\n`, and `result_lines=None`.
   3. `scene-delegate`, tool name `delegate_task` (classified UNKNOWN,
      `specs/spec_tool_generation_pairing.md:34`; its floor text shows the
      `unknown` category). It
      stays STREAMING (registered in `_active_streaming_blocks`) for the whole
      scene. Its child is created through the production path:
      `_svc_tools.handle_subagent_event("subagent.start", None, None, None,
      {"tool_call_id": "scene-delegate", "subagent_id": "scene-sub",
      "depth": 1})`; then, after one refresh (`call_after_refresh`) so that
      the `SubAgentPanel` is mounted (`services/tools.py:721-727`),
      `handle_subagent_event("subagent.tool", "read_file", None, {},
      {"subagent_id": "scene-sub", "tool_call_id": "scene-child"})`. That
      path mounts a `SubAgentPanel` in the parent's `BodyPane` and a
      `ChildPanel` inside it (`services/tools.py:743-798`).
   4. `scene-web-search`, `web_search`, left STREAMING with 5 lines appended
      through `_svc_tools.append_tool_output`. The `f` binding completes it
      through `complete_tool_call` with `raw_result("web_search", STRUCTURE)`
      from `tests/tui/test_web_markdown.py:55`.

   Every completion passes `summary=parse(context(name, raw))` and
   `is_error=False`, as `WebApp.complete` does (`test_web_integration.py:96-98`).
3. **Order and focus.** In `on_mount`, for each panel in the order above:
   build it with `make_web_panel(self, call_id, tool_name,
   ToolCallState.STREAMING)`, `await` its mount into the `OutputPanel`
   before the live anchor, and then (panels 1 and 2) complete it, or (panel
   3) send `subagent.start`, wait one refresh, and send `subagent.tool`, or
   (panel 4) append its 5 lines. For panel 3, `on_mount` waits for the
   refresh before it sends `subagent.tool`: it creates an `asyncio.Event`,
   calls `self.call_after_refresh(event.set)`, and awaits `event.wait()`;
   after `subagent.tool` it checks that the `ChildPanel` `scene-child` is
   mounted and raises `RuntimeError` otherwise. After all four, focus
   `scene-web-extract`'s panel and set `self.scene_ready = True`. Tab follows
   Textual's default focus chain.
4. **Focus log.** `FloorCaptureApp(..., focus_log: Path | None = None)`;
   `main` passes the new `--focus-log PATH` option. When set, the app's
   `on_resize` handler (every `App` resize event after `scene_ready` is True;
   earlier events are not logged) schedules `call_after_refresh` of a writer
   that appends one line:
   a UTC RFC 3339 timestamp with `Z` suffix, the terminal size, the `id` of
   `app.focused`, and the `size.width` of each scene panel by `id`.

### Acceptance criteria

- Precondition: `FloorCaptureApp` under Pilot at 100x35. Action: mount,
  pause, press `f`, pause. Result: four top-level `ToolPanel`s in the order
  above; exactly one `ChildPanel`, inside the `scene-delegate` panel's
  `BodyPane`; `scene-web-search` is DONE after `f`; the focused widget is
  `scene-web-extract`'s panel before `f`; with `focus_log` set, after one
  resize to 36x20, every log line names `scene-web-extract` and lists four
  panel widths. The test imports `FloorCaptureApp` inside the test function
  (a module-level import would be circular: the script imports
  `scripts.capture_web_renderers`, which imports this test module). Failure: any other count,
  order, state, focus, or log line. Verification: Pilot test.

### Tests (1)

- `test_floor_capture_scene_builds_expected_panels` — the acceptance fixture.
  Why: native floor evidence is comparable only if every run builds the same
  scene.

---

## Implementation order

1. WH-1 first, including its mount check. If the stop rule fires, stop here.
2. WH-2.
3. WG-1 implementation starts only after both pass.

---

## Verification procedure

1. Baseline before change: `tests/tui/test_web_integration.py` and
   `tests/tui/test_web_markdown.py` through `scripts/run_tests.sh`.
2. Run both new tests with the single-test syntax.
3. Run the step-1 files again; no new failure is allowed. `WebApp`'s
   existing tests must pass unchanged.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. A change here that alters the scene returns WG-1 criterion 4
evidence to unverified.

---

## Test file layout

```python
# tests/tui/test_web_integration.py (module-level async tests, as the file uses)
@pytest.mark.asyncio
async def test_web_output_app_resolves_panels_through_output_panel(): ...   # WH-1
@pytest.mark.asyncio
async def test_floor_capture_scene_builds_expected_panels(): ...            # WH-2
# Total: 2 tests
```
