# AUD8-SKL — Skill body panel + final-phase clear

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** AUD8 H-SKL-1 (raw JSON envelope), H-SKL-2 (skill JSON tail bleed)
**Test file:** `tests/tui/test_skill_renderer_panel.py` (new file)
**Estimated tests:** 12

---

## Summary

SkillRenderer currently pretty-prints the Skill tool's JSON envelope via
`rich.syntax.Syntax` whenever the output doesn't look like markdown. The
envelope is `{"success": true, "data": {...}, "version": "1.0.0", ...}` —
users see escaped `\n` literals in `data.description` and noise fields
(`cached_at`, `loaded`, `success`). Render the envelope as a titled panel
instead, decoding multiline string fields and dropping infra noise.

Separately, the renderer-swap path (`BodyPane._swap_renderer` →
`clear_streaming_lines`, AUD7 H-JSON-2) leaks final streaming-tier lines
when the JSON envelope's closing tokens arrive AFTER the swap-trigger
condition fires. The post-swap re-render must clear *all* streaming
output, not only lines committed before the swap.

This spec changes SkillRenderer only and adds one ordering guard to
`BodyPane`. No concept axis change (KIND axis already includes
`skill`-keyed renderers via `_kind_axis_keyed=False`).

---

## H-SKL-1 — SkillRenderer dumps raw JSON envelope

### Problem

`hermes_cli/tui/body_renderers/skill.py:_body_renderable` falls through to
the `Syntax(pretty, "json", ...)` path whenever `raw` starts with `{` or
`[`. The Skill tool always returns

```json
{
  "success": true,
  "data": {
    "name": "news",
    "description": "Get current news headlines — browse aggregators, …\n## Platforms\n…",
    "tags": ["news", "current-events", "browser"],
    "related_skills": [],
    "platforms": ["linux", "macos"],
    "version": "1.0.0",
    "cached_at": null,
    "loaded": false
  },
  "version": "1.0.0"
}
```

Screenshot (21-51-20) shows the whole envelope on screen, with
`description` rendered as a single line with literal `\n` escape
sequences (because JSON escapes them and Syntax does not re-decode).

### Fix

Add a new envelope-detection branch in `_body_renderable` before the
generic JSON fallback. When the envelope shape matches
(`isinstance(parsed, dict) and "data" in parsed and "success" in parsed`),
build a Rich `Group` with:

1. **Header row** — `data.name` already shown by `build()`; do not repeat.
2. **Description block** — `data.description` rendered as
   `Markdown(data.description, code_theme="ansi_dark")` if the string
   contains a newline or markdown heading marker (`# `, `## `), else as
   plain `Text`.
3. **Tags row** — if `data.tags` is non-empty, `· tag1 · tag2 · tag3`
   in `c.muted`.
4. **Related skills row** — if `data.related_skills` is non-empty,
   `related: a, b, c` in `c.muted`.
5. **Platforms row** — if `data.platforms` and `data.platforms != ["all"]`,
   `platforms: linux, macos` in `c.muted`.
6. **Failure row** — if `parsed.get("success") is False`, an error row
   colored `c.error` with `data.error` or `data.message` if present.

Fields **never** rendered (drop silently): `version`, `cached_at`,
`loaded`, top-level `success` when True.

If `data` is missing or malformed, fall through to the existing
pretty-printed JSON path (unchanged) — never raise.

```python
def _body_renderable(self, raw: str):
    # … existing empty / markdown short-circuits unchanged …
    stripped = raw.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = _json.loads(stripped)
        except _json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict) and "data" in parsed and "success" in parsed:
            return self._render_skill_envelope(parsed)
        if parsed is not None:
            # unchanged generic Syntax JSON fallback
            …
```

### Tests (8)

- `test_renders_envelope_as_panel` — envelope JSON in → Group with name, description, tags rows; raw `\n` does not appear in any rendered Text.
- `test_description_with_markdown_uses_markdown` — `## Platforms\n…` description → output contains a `rich.markdown.Markdown` renderable in the Group.
- `test_description_plain_uses_text` — single-line description → Text not Markdown.
- `test_drops_infra_fields` — `version`, `cached_at`, `loaded`, top-level `success: true` never present in any rendered Text segment.
- `test_failure_envelope_renders_error_row` — `success: false, data: {error: "x"}` → row styled with `c.error`, contains `"x"`.
- `test_empty_tags_omits_row` — `tags: []` → no `·` separator row.
- `test_missing_data_falls_through` — `{"success": true}` (no `data`) → falls back to generic JSON Syntax path; no AttributeError.
- `test_non_envelope_json_unchanged` — `{"foo": 1}` → existing `Syntax(json)` path; envelope renderer is not invoked.

---

## H-SKL-2 — Streaming JSON tail bleeds past renderer swap

### Problem

Screenshot 21-51-43 shows orange JSON tokens (`"current-events",
"browser"]}}`) at the top of the frame, above the `nav` tool block.
Those tokens belong to the prior Skill body's streaming-tier output.
AUD7 H-JSON-2 added `BodyPane.clear_streaming_lines()` and called it
from `_swap_renderer` before mounting the Phase-C renderer — but the
clear runs *before* the final chunk(s) of the streaming source land.
Chunks that arrive on the same event-loop tick as the swap (or in the
microtask immediately after) get written to the now-orphaned streaming
log region.

Root cause: `_swap_renderer` clears, then yields control; the late
chunk handler still holds a reference to the *old* RichLog target and
calls `write()` on it, leaving lines visually adjacent to the new
Phase-C output.

### Fix

`_swap_renderer` lives in `tool_panel/_completion.py:274` (not on
`StreamingToolBlock` itself). It accesses the block via `self._block`
and `body_pane` via `self.body_pane` (or equivalent accessor).
Streaming write sites live in `StreamingToolBlock` in
`tool_blocks/_streaming.py`:
- `append_line()` (line ~347) — pushes `(rich, plain)` tuples to `self._pending`
- `_flush_pending()` (line ~844) — drains `self._pending` to the RichLog

Fix:

1. Init `_renderer_swapped: bool = False` on `StreamingToolBlock`
   (`__init__` or compose).
2. In `tool_panel/_completion.py::_swap_renderer`, after confirming
   `self._block` is a `StreamingToolBlock` (use
   `isinstance(self._block, StreamingToolBlock)` or
   `hasattr(self._block, "_renderer_swapped")`), set
   `self._block._renderer_swapped = True` **before** the existing
   `body_pane.clear_streaming_lines()` call at line 293-294.
3. In `StreamingToolBlock.append_line()` and `_flush_pending()`,
   early-return when `self._renderer_swapped` is True.
4. Wire a single post-mount sweep: after Phase-C renderer mounts and
   builds, call `body_pane.clear_streaming_lines()` **again**
   (idempotent — clear is safe on an empty buffer).

The double-clear closes the race; the flag closes the late-write
window. Both are needed because Textual's mount is async (`await`
boundary between flag set and mount complete) and chunk delivery uses
`call_from_thread`.

Note: `build()` in `skill.py` wraps `_body_renderable()`'s return value
as `Group(*header_lines, Text(""), body_renderable)`. When
`_body_renderable` returns a `Group(*parts)`, Rich supports nested
Groups — no double-wrapping issue.

### Tests (4)

- `test_renderer_swapped_flag_blocks_writes` — set `_renderer_swapped=True`, call `apply_stream_line("late")`, RichLog write is not invoked.
- `test_swap_clears_twice` — `_swap_renderer` invokes `clear_streaming_lines` once pre-mount and once post-build; both calls are recorded.
- `test_late_chunk_after_swap_does_not_bleed` — simulate chunk arrival 1 tick after `_swap_renderer`; final body has no streaming-tier lines above the Phase-C body.
- `test_regression_h_skl_2_skill_to_nav_no_bleed` — end-to-end: Skill JSON envelope completes, nav tool starts; nav's BodyPane has zero leading lines containing `"current-events"` or `"browser"]}}`.

---

## Implementation order

1. **H-SKL-1** first — pure SkillRenderer change, no cross-cutting; unblocks the visual fix users will notice.
2. **H-SKL-2** second — touches `BodyPane._swap_renderer` and every streaming write site; needs invariant gate scan to ensure no other callers regress.

---

## Test file layout

```python
# tests/tui/test_skill_renderer_panel.py

class TestSkillEnvelopeRendering: ...   # 8 tests (H-SKL-1)
class TestRendererSwapClear: ...        # 4 tests (H-SKL-2)
# Total: 12 tests
```

Use `types.SimpleNamespace` for `payload`, `colors`, and `tool_name`
stubs. No mounted DOM required for H-SKL-1. H-SKL-2 needs a
`StreamingToolBlock` with its panel wired up — follow the setup in
`test_tool_blocks.py` (`_make_block` helper) and
`test_br_snapshot_renderer.py` for swap-path pilot patterns.
