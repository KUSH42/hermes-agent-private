# AUD7-MD — Assistant prose markdown typography Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-MD-1 (bullets flat), M-MD-2 (headings flat), L-MD-3 (emoji-prefixed list separation)
**Test file:** `tests/tui/test_markdown_typography.py` (existing file; add new test classes)
**Estimated tests:** ~14

---

## Summary

Screenshot at 2026-05-18 20:17:20 shows assistant prose output where
markdown bullets render as flat paragraphs (no `•` glyph, no indent),
heading lines like "THE BREAKFAST BULLETIN" render flat without any
heading style, and emoji-prefixed list items render with no visible
separation between sections.

Per AUD7 investigation, two code paths render assistant prose and they
diverge:

1. **Streaming partial buffer** — `LiveLineWidget.render()` in
   `hermes_cli/tui/widgets/renderers.py:586-603` renders the in-progress
   buffer via `Text.from_ansi(buf)` with **no markdown processing**. Lines
   like `- item` show literal dash-space.
2. **Committed line** — `_dispatch_prose()` in
   `hermes_cli/tui/response_flow.py:1861-1918` runs
   `apply_block_line()` → `apply_inline_markdown()` → `Text.from_ansi()`
   and emits the proper `•` bullet glyph with styling. The commit boundary
   fires in `LiveLineWidget._commit_lines()` at
   `hermes_cli/tui/widgets/renderers.py:605-661`, which splits `_buf` on
   `\n` and calls `engine.process_line()` for each complete line.

**Caveat:** the screenshot shows what appears to be COMPLETED output, not
mid-stream. Either (a) the streaming-only flattening theory is incomplete
and committed-path rendering also flattens for some shapes, or (b) the
commit boundary never fires for these lines because the streaming pipeline
keeps appending to `_buf` without seeing a paragraph break trigger. The
investigation will confirm this in **Pre-fix discovery** below; the spec
covers both possibilities.

---

## Pre-fix discovery (required before writing code)

Before implementing, the assignee MUST:

1. Reproduce the screenshot output locally (or from a captured session).
2. Inspect `app.log` for `_dispatch_prose` calls during the affected
   response — count how many lines went through `apply_block_line` vs how
   many ended life in `LiveLineWidget._buf` only.
3. Capture the actual `engine.process_line` / `_commit_lines` call
   sequence in `hermes_cli/tui/widgets/renderers.py:605-661` (`_commit_lines`)
   and `hermes_cli/tui/response_flow.py:1920-1956` (`process_line`) for the response.

Record findings in the spec as **Discovery section** before
implementation. The fix scope below is conditional on which path is broken.

---

## H-MD-1 — Markdown bullets flat (no `•`, no indent)

### Problem

Screenshot shows lines:

```
8 dems are now suing over the AP wire mix-up
Long Island rail strike
Idaho air show crash
…
```

These appear to have been `- 8 dems …`, `- Long Island …` in the model's
output. The dash is gone (so SOME processing ran) but no bullet glyph or
indent appears.

### Fix — Path A (if discovery confirms streaming-only flattening)

In `hermes_cli/tui/widgets/renderers.py:586-603`, replace
`Text.from_ansi(self._buf)` with a path that runs the same
`apply_block_line` + `apply_inline_markdown` pipeline used by
`_dispatch_prose`. Share the renderer via the existing
`agent/rich_output.py` helpers (do not duplicate logic).

```python
# renderers.py:586-603 (approximate)
def render(self):
    if not self._buf:
        return Text()
    from agent.rich_output import apply_block_line, apply_inline_markdown
    block_styled = apply_block_line(self._buf)   # str → str; returns input unchanged if no pattern
    styled = apply_inline_markdown(block_styled)  # str → str; apply inline spans
    return Text.from_ansi(styled)
```

Note: both `apply_block_line` and `apply_inline_markdown` (in `agent/rich_output.py`)
take and return `str`, never `Text`. The final `Text.from_ansi(styled)` converts
to the Rich `Text` expected by `render()`. No None check needed — block layer
returns the input string unchanged when no pattern matches.

### Fix — Path B (if discovery shows commit boundary not firing)

Locate why `_commit_lines()` in `hermes_cli/tui/widgets/renderers.py:605-661`
is not splitting on `\n` for the bullet lines. Likely the chunk stream is
emitting the bullets without trailing newlines (model output buffered).
Either:

- Force-commit on inactivity (e.g. 80 ms with no new chunk → commit
  pending lines), OR
- Pre-process incoming chunks to split on any newline run including the
  trailing one inside `IOService.consume_output`.

Do NOT add a force-flush hack without a clean criterion — match the existing
chunk-yield-counter / `_TURN_ABORT_SENTINEL` discipline in
`hermes_cli/tui/services/io.py`.

### Tests (8)

- `test_live_line_widget_render_applies_block_styling` — buffer
  `"- hello"` → render output contains `•` glyph
- `test_live_line_widget_render_applies_inline_markdown` — buffer
  `"some **bold** text"` → bold style present in render
- `test_live_line_widget_render_partial_dash_falls_through` — buffer
  `"- ite"` (no trailing space yet) → render does not crash, returns Text
- `test_live_line_widget_render_empty_buf_returns_empty_text` — invariant
- `test_dispatch_prose_bullet_emits_glyph` — regression for committed path
  (re-pin existing test_markdown_typography behaviour)
- `test_bullet_indent_visible` — bullet line rendered with leading indent
- `test_streaming_bullet_matches_committed_bullet_output` — feed
  `"- hello\n"` chunk-by-chunk; assert streaming partial output and
  final committed output both contain `•`
- `test_regression_h_md_1_bullets_not_flat` — replay a fixture chunk
  stream from a captured session; assert `"- "` does not appear in final
  rendered output, `"•"` does

---

## M-MD-2 — Headings flat (no heading style)

### Problem

Screenshot shows `THE BREAKFAST BULLETIN` surrounded by ASCII stars,
rendered as a flat caps line with no heading colour, weight, or rule.

If the model emitted `# THE BREAKFAST BULLETIN`, the `#` should be
consumed and the line should render in a heading style. If the model
emitted only the caps text with stars, that is not markdown and renders
as prose — which is correct.

### Pre-fix discovery (required)

Inspect the captured session log to determine whether the model output
contained `#`/`##`/`###` markers for that line. Two outcomes:

- **Markers present**: heading parser is broken — fix in
  `apply_block_line` (`agent/rich_output.py`).
- **No markers**: NOT a bug. Document and drop M-MD-2 from this spec.

### Fix (conditional on discovery)

Only if markers present: add or fix the heading branch in
`apply_block_line`. Confirm it runs in both committed-path
(`response_flow._dispatch_prose`) and streaming-path (after H-MD-1 fix
wires them together). Heading style should use existing skin tokens —
do NOT introduce new tokens (concept doc freeze interaction; specifically
the project_skin_palette_spec governs new tokens).

### Tests (4)

- `test_heading_h1_emits_heading_style` — `"# Hello"` → block styled with heading colour
- `test_heading_h2_emits_smaller_heading_style` — `"## Hello"` → different style row
- `test_caps_without_hash_renders_plain` — `"BREAKFAST BULLETIN"` (no `#`) → plain prose, NOT a heading
- `test_regression_m_md_2_heading_marker_consumed` — `"# THE BREAKFAST BULLETIN\n"` → `#` not in render, heading style present

---

## L-MD-3 — Emoji-prefixed list items have no separation

### Problem

Lines like:

```
🟢 SUPREME COURT KICKS NATIVE VOTING RIGHTS CASE BACK DOWN
🔴 IDAHO AIR SHOW CRASH — incident caused lockdown, details still developing
🔴 LONG ISLAND RAIL STRIKE — trains! in! THIS! economy!
```

flow without visible separation. The model emits them as plain prose lines
prefixed by an emoji; the renderer treats them as ordinary prose paragraphs.

### Fix

This is by design unless the model emitted markdown bullets. Confirm via
the discovery step. If the model output was `- 🟢 SUPREME COURT …` (bullet
syntax with emoji prefix inside), then H-MD-1's fix automatically covers
L-MD-3 — no separate change needed. If not, **drop L-MD-3** from the spec.

Do NOT add a special-case "emoji-starts-line is a list item" rule. That
diverges from the model's actual markdown intent and would break legitimate
prose that happens to start with emoji.

### Tests (2)

- `test_emoji_bullet_with_dash_renders_as_bullet` — `"- 🟢 ITEM\n"` → bullet glyph + emoji preserved
- `test_emoji_without_dash_renders_as_plain_prose` — `"🟢 ITEM\n"` → no bullet glyph, plain prose

---

## Implementation order

1. **Pre-fix discovery** — capture session log, classify each issue (H-MD-1,
   M-MD-2, L-MD-3) as real-bug vs not-a-bug. Drop sub-issues that turn out
   not to be bugs.
2. **H-MD-1 first** — biggest user-visible impact. Fix Path A or Path B
   per discovery.
3. **M-MD-2 second** — only if markers present.
4. **L-MD-3 third** — likely auto-fixed by H-MD-1; verify and drop or
   add a 2-test pin.
5. Add tests + integration replay.

## Test file layout

```python
# tests/tui/test_markdown_typography.py  (add new classes to existing file)

class TestHmd1Bullets: ...   # 8 tests
class TestMmd2Headings: ...   # 4 tests (drop if discovery negative)
class TestLmd3EmojiPrefix: ...# 2 tests
# Total: ~14 new tests
```

## Out of scope

- No changes to `streaming-concept.md`. The streaming pipeline contract
  (chunk → line → paragraph → commit; I-1..I-4, FM-1..FM-6) is unchanged
  by this spec. The fix wires the existing committed-path markdown
  helpers into the streaming render path, which is implementation
  conformance, not a frame change.
- No new skin tokens. Heading style must reuse existing tokens.
- No changes to `docs/concept.md` (tool blocks).
