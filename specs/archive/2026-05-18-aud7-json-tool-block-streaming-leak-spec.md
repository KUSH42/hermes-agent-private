# AUD7-JSON — Tool-block streaming raw-JSON leak Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-JSON-1 (skill), H-JSON-2 (browser_navigate), H-JSON-3 (browser_snapshot)
**Test file:** `tests/tui/test_aud7_json_streaming_leak.py`
**Estimated tests:** ~22
**Concept doc bump:** Proposes `docs/concept.md` v3.8 → v3.9 — new clause **"PHASE-C renderer swap must clear STREAMING-tier accumulation when target renderer has `supports_streaming=False`"** (raw-result-text suppression contract). Requires explicit user approval per CLAUDE.md (received 2026-05-18). New clause must be merged in the same commit as the fix and version bumped from v3.8 → v3.9.

---

## Summary

Two Phase-C body renderers (`BrowserNavigateRenderer`, `BrowserSnapshotRenderer`)
declare `supports_streaming: ClassVar[bool] = False`. A third renderer (`SkillRenderer`)
incorrectly declares `supports_streaming = True` without implementing `render_stream_line`,
causing the streaming tier to call the inherited base implementation which raises
`NotImplementedError`; the streaming loop catches this and falls back to `PlainBodyRenderer`.
In all three cases, `PlainBodyRenderer` writes every incoming line — including the full
result JSON envelope `{"success": true, ...}` — verbatim into the
`StreamingToolBlock`'s `RichLog`. When the tool completes and Phase-C fires,
`_maybe_swap_renderer` (see AUD6-RND commits `653f5f741` / `61f6a4876`) builds
a NEW widget via `renderer.build_widget(...)` but never clears the already-
accumulated raw lines in the old widget. The user sees raw JSON either above
the clean render (nav) or instead of it (snap), and the SkillRenderer's
Syntax-rendered JSON appears alongside the raw streaming dump (skill).

The fix is in the swap path: when the chosen Phase-C renderer has
`supports_streaming=False`, the swap must (a) detach the accumulated streaming
output and (b) mount the renderer's freshly built widget in its place. This is
not a renderer-implementation bug; the existing renderer `build()` methods are
correct. The bug is structural in the swap contract.

The same root cause likely affects any future renderer registered with
`supports_streaming=False` plus a non-text Phase-C output, so the fix is
behaviour-keyed on `supports_streaming`, not hard-coded per kind.

---

## H-JSON-1 — `SkillRenderer` raw JSON appears under Syntax-rendered body

### Problem

Screenshot at 2026-05-18 20:18:03 shows `skill` block with:

```
▸ ⊽ skill ✓ 1 line · 1.0s
  name: news
  {"success": true, "name": "news", "description": "Get current news headlines — browse aggregators, avoid paywalls and consent walls.", "tags": ["news", "headlines", "current-events", "b…
```

The second body line is the raw streamed result JSON, not the
`SkillRenderer.build()` output. `SkillRenderer` correctly builds either a
`Markdown` (description string) or `Syntax` (when JSON detected after
AUD5-TR M-TR-1) via `_body_renderable(raw)` in
`hermes_cli/tui/body_renderers/skill.py:79-103`.

`SkillRenderer` declares `supports_streaming: ClassVar[bool] = True` at
`skill.py:23` but does not override `render_stream_line`. The inherited base
implementation raises `NotImplementedError`; the streaming loop catches this
at runtime and falls back to `PlainBodyRenderer`. The result lines are then
written raw into the body's `RichLog` before Phase-C builds the proper
`Syntax` widget.

### Fix

Two-part fix:

1. **In `hermes_cli/tui/body_renderers/skill.py`**, change
   `supports_streaming: ClassVar[bool] = True` (line 23) to
   `supports_streaming: ClassVar[bool] = False`. The renderer cannot meaningfully
   stream — it parses JSON or treats the body as markdown; both require a
   complete buffer. Declaring `True` without overriding `render_stream_line`
   is a contract violation that masks the streaming-tier fallback.

2. Apply the shared swap-clear fix described in **H-JSON-2** below.

### Tests (6)

- `test_skill_renderer_does_not_advertise_streaming` — `SkillRenderer.supports_streaming is False`
- `test_skill_renderer_phase_c_clears_streaming_lines` — given a fake `StreamingToolBlock` populated with raw `{"success": ...}` lines via the streaming tier, after `_maybe_swap_renderer` fires for a `skill` tool the resulting widget contains only the Syntax/Markdown render and no `{"success":` substring
- `test_skill_renderer_build_emits_syntax_for_valid_json` — `_body_renderable('{"name":"news"}')` returns a `Syntax` instance with `lexer="json"` (regression for AUD5-TR M-TR-1)
- `test_skill_renderer_build_emits_markdown_for_prose` — `_body_renderable("# Heading\nbody text")` returns a `Markdown` instance
- `test_skill_renderer_build_falls_through_to_text_for_garbage` — `_body_renderable("not json {")` returns a `Text` instance
- `test_skill_block_post_swap_widget_has_no_curly_brace_lines` — full Phase-C integration with a real tool-block widget and a JSON result; assert `"{\"success\":" not in rendered_text`

---

## H-JSON-2 — `BrowserNavigateRenderer` raw JSON appears above clean body

### Problem

Screenshot shows nav block:

```
▸ ▢ nav → https://apnews.com/ · 3.5s
  {"success": true, "url": "https://apnews.com/", "title": "Associated Press News: …", "stealth_warning": "Running WITHOUT residential p…
       apnews.com
```

The first body line is raw streamed JSON; the `◯ apnews.com` chip below is
the correct `BrowserNavigateRenderer._build_nav()` output. The renderer is
firing (we see its output) but the swap leaves the old streaming lines in
place.

`hermes_cli/tui/body_renderers/browser_navigate.py:50` declares
`supports_streaming: ClassVar[bool] = False`. During streaming the body fills
via `PlainBodyRenderer.render_stream_line()`. At Phase-C,
`_maybe_swap_renderer` (in `hermes_cli/tui/tool_panel/_completion.py`,
search for `_swap_renderer`) builds the new widget but the parent
`StreamingToolBlock` retains the old `RichLog` lines.

### Fix

In the renderer swap path (`hermes_cli/tui/tool_panel/_completion.py`,
`_swap_renderer` and its caller `_maybe_swap_renderer`), when the chosen
Phase-C renderer has `supports_streaming is False` and the streaming tier
previously used `PlainBodyRenderer` (i.e. the renderer is changing kind), the
swap must clear the streaming-accumulated body before mounting the
Phase-C widget. Specifically:

```python
# pseudocode for the fix site in _completion.py
def _maybe_swap_renderer(block, completed):
    renderer = pick_renderer(block.kind, block.payload, phase=Phase.COMPLETE)
    if renderer is block.current_renderer:
        return
    if not renderer.supports_streaming:
        # NEW: clear streaming-tier accumulation before mounting fresh widget
        block.body_pane.clear_streaming_lines()
    widget = renderer.build_widget(block.payload)
    block.body_pane.mount(widget)
    block.current_renderer = renderer
```

Add `clear_streaming_lines()` to `BodyPane` (in `hermes_cli/tui/tool_panel/_footer.py`,
near line 188 where `PlainBodyRenderer` is initially mounted). The method
must remove all child widgets whose `_streaming_origin` flag is set, OR if
that flag does not yet exist, remove all current children before the new
mount. Prefer the flag approach to avoid clobbering header/footer widgets.

Audit other Phase-C renderers with `supports_streaming=False` for the same
issue (search `body_renderers/` for `supports_streaming: ClassVar[bool] = False`)
and ensure they all benefit from the same swap-clear path.

### Behavior table

| streaming-tier renderer | Phase-C renderer.supports_streaming | swap behaviour |
|-------------------------|-------------------------------------|----------------|
| `PlainBodyRenderer`     | True (same kind)                    | append in place (current behaviour) |
| `PlainBodyRenderer`     | False                               | clear streaming lines, mount new widget |
| `PlainBodyRenderer`     | False, build_widget raises          | clear streaming lines, mount error chip (do NOT silently keep raw JSON) |
| Same-kind streaming renderer | True                          | append in place (current behaviour) |

### Tests (10)

- `test_browser_navigate_supports_streaming_is_false` — pin
- `test_body_pane_clear_streaming_lines_removes_streaming_children` — unit
- `test_body_pane_clear_streaming_lines_preserves_non_streaming_children` — unit (header/footer)
- `test_maybe_swap_renderer_clears_when_target_does_not_stream` — given fake block with `PlainBodyRenderer` children + nav JSON, after swap → no raw JSON
- `test_maybe_swap_renderer_no_clear_when_target_streams` — append path preserved
- `test_maybe_swap_renderer_clears_on_build_widget_exception` — build_widget raises → still clears + mounts an error placeholder; raw JSON never visible
- `test_browser_navigate_full_phase_c_renders_chip_only` — integration; `◯ apnews.com` chip present, `{"success":` absent
- `test_browser_navigate_stealth_warning_does_not_leak` — `"stealth_warning"` key not in final rendered text
- `test_browser_navigate_long_title_truncated_in_header_not_body` — regression for AUD5-TR M-TR-2 `_kind_axis_keyed`
- `test_maybe_swap_renderer_no_op_when_renderer_unchanged` — same renderer returned by pick_renderer → no clear, no remount

---

## H-JSON-3 — `BrowserSnapshotRenderer` full raw JSON, no clean render

### Problem

Screenshot shows snap block:

```
▸ 📷 snap ✓ browser_snapshot · 0.8s
  {"success": true, "snapshot": "  - link \"Enable accessibility\" [ref=e1]:\n   - /url: \"#\"\n  - link \"home page\" [ref=e2]:\n   - /url: /\n  - button \"Menu\" [ref=e3]:\n   - text …
```

No tree, no formatted snapshot — just the raw JSON envelope.
`hermes_cli/tui/body_renderers/browser_snapshot.py:115` has
`_kind_axis_keyed: ClassVar[bool] = False` (added in AUD6-RND), and `build()`
at lines 125-180 correctly parses `data["snapshot"]` and emits a tree/text
render. AUD6-RND H-RND-1/2 hoisted `pick_renderer` above the TEXT/EMPTY
short-circuit at `_completion.py:419-423`, so the pre-rule tool-name-keyed
walk at `body_renderers/__init__.py:313-318` should fire.

The probable cause is the same swap-doesn't-clear bug as H-JSON-2, but
additionally `_kind_axis_keyed=False` combined with the streaming tier's
Category-based lookup at `body_renderers/__init__.py:248` means
`BrowserSnapshotRenderer` is never even consulted during streaming, so
`PlainBodyRenderer` writes the full envelope. **Verify** by adding a debug
log to `_maybe_swap_renderer` — if `BrowserSnapshotRenderer.build_widget` is
raising silently the clean render disappears; if the swap never fires the
raw JSON persists. The fix in H-JSON-2 handles both cases (clear + mount or
clear + error chip).

### Fix

The shared swap-clear fix in H-JSON-2 covers this case. Additionally:

1. **Verify `BrowserSnapshotRenderer.build` exception handling**: `_build_inner()`
   already wraps `json.loads` in `try/except (json.JSONDecodeError, ValueError)`
   and returns `Text(raw)` as a graceful fallback — do NOT change this to re-raise.
   The outer `build()` wrapper logs via `_log.exception(...)` and re-raises for
   unexpected exceptions. Confirm both guards are still in place after the fix.
   The behavior-table row 3 (build_widget raises) covers non-JSONDecodeError failures
   that propagate through the outer wrapper.
2. Confirm the `_kind_axis_keyed=False` + pre-rule walk wiring is intact
   after the fix (regression test that `pick_renderer("browser_snapshot",
   payload, Phase.COMPLETE)` returns `BrowserSnapshotRenderer`).

### Tests (6)

- `test_browser_snapshot_pick_renderer_returns_snapshot_renderer` — at Phase.COMPLETE
- `test_browser_snapshot_build_widget_falls_back_to_text_on_bad_json` — JSONDecodeError → `Text(raw)` returned, no exception propagated; outer wrapper's `_log.exception` not called for this case
- `test_browser_snapshot_phase_c_clears_streaming_raw_json` — integration; final widget has formatted snapshot tree, no `"{\"success\":"` substring
- `test_browser_snapshot_phase_c_on_build_exception_mounts_error_chip` — JSON malformed → user sees `[render failed: …]` chip, not raw JSON
- `test_browser_snapshot_pre_rule_walk_still_fires_after_fix` — `_kind_axis_keyed=False` + pre-rule path intact
- `test_browser_snapshot_stealth_warning_key_not_in_render` — defensive

---

## Implementation order

1. **H-JSON-2 first** — adds `BodyPane.clear_streaming_lines()` and the
   `_maybe_swap_renderer` clear-on-non-streaming-target path. This is the
   shared infrastructure both other issues depend on.
2. **H-JSON-1 next** — flips `SkillRenderer.supports_streaming` to False so
   it benefits from the H-JSON-2 swap-clear path.
3. **H-JSON-3 last** — adds the build-exception logging + verifies the swap
   path handles the BrowserSnapshot case with no further changes.
4. **Concept doc bump** — in the same commit as H-JSON-2, edit
   `docs/concept.md` to add the new clause under the PHASE-C renderer-swap
   sub-section (currently v3.8; search for "_maybe_swap_renderer" or
   "PHASE-C" to locate the insertion point). Bump version line `v3.8` → `v3.9`.
   Cite AUD7-JSON spec ID. Error chip in behavior-table row 3 = output of
   `FallbackRenderer` (already used in the swap path for other build failures).

## Concept doc clause (proposed wording for v3.8)

> **Renderer swap clear-on-no-stream.** When `_maybe_swap_renderer` selects a
> Phase-C renderer with `supports_streaming=False` and the streaming tier
> previously mounted a different renderer (typically `PlainBodyRenderer`),
> the swap MUST clear streaming-tier-mounted body children before mounting
> the Phase-C widget. Streaming-tier children are identified by the
> `_streaming_origin` flag set on mount. This prevents raw result JSON from
> persisting alongside or above the clean Phase-C render. If
> `build_widget` raises, the swap still clears streaming-tier children and
> mounts an error chip; raw JSON must never reach the user.

---

## Test file layout

```python
# tests/tui/test_aud7_json_streaming_leak.py

class TestHJson1Skill: ...          # 6 tests
class TestHJson2BrowserNavigate: ... # 10 tests
class TestHJson3BrowserSnapshot: ... # 6 tests
# Total: 22 tests
```

Plus 1 new invariant gate in `tests/tui/test_invariants.py`:

- `test_renderer_swap_clears_streaming_when_target_non_streaming` — AST/grep
  gate over `hermes_cli/tui/tool_panel/_completion.py` confirming the
  `clear_streaming_lines()` call is present in `_maybe_swap_renderer` on
  the `not supports_streaming` branch. Prevents silent revert.
