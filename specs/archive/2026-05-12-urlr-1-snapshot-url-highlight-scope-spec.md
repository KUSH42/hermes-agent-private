# Tool body — URLR-1 snapshot `/url:` highlight scope

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** H4 in `/home/xush/.hermes/2026-05-12-tool-body-ux-audit.md`
**Test file:** `tests/tui/test_br_snapshot_renderer.py`
**Estimated tests:** 6

---

## Summary

H4 flagged that Rich's `ReprHighlighter` could overlay link styling on `/url:` tokens in
`_render_text_snapshot()`. Investigation shows the bug does **not** exist in the current
rendering path (see Root Cause Reanalysis below). The action is: add regression tests that
guard the existing correct behaviour. No production code change is required.

---

## URLR-1 — Regression tests for snapshot `/url:` span styling

### Root Cause Reanalysis

H4 hypothesised that when `_render_text_snapshot` returns `list[Text]` containing `/url:`
spans styled `dim`, Rich's default `ReprHighlighter` would overlay bold/orange/underline
link styles on those tokens at render time.

Two layers of the current stack prevent this:

1. **`CopyableRichLog` is constructed with `highlight=False`.**
   `BodyRenderer.build_widget()` (`body_renderers/base.py:165-182`) creates:
   ```python
   rl = CopyableRichLog(highlight=False, markup=True)
   ```
   Textual's `RichLog._make_renderable()` checks `self.highlight` only when `content` is
   a `str`. For non-string renderables (including `Text`, `Group`) `_make_renderable`
   returns the content unchanged — and the highlighter is never called.

2. **Rich's rendering chain does not re-highlight existing `Text` objects.**
   When `app.console.render(Group)` is called during widget paint, it calls each
   renderable's `__rich_console__` hook. `Text.__rich_console__` simply iterates
   `_spans` and yields `Segment` objects. No highlighter is applied at render time;
   the highlighter only runs on strings at `console.print()` / `console.log()` call sites.

Because `build_widget()` calls `rl.write(self.build())` — and `build()` returns a `Group`,
not a string — neither layer runs the highlighter on snapshot content. The H4 concern is
not active.

### What this spec does

Adds 6 regression tests in a new class `TestUrlHighlightScope` to document and guard the
existing correct behaviour. They will catch any future regression where:

- The `/url:` span style changes away from `"dim"`
- A caller inadvertently starts highlighting `Text` renderables before passing them to the log
- The regex scope widens and begins matching non-`/url:` tokens

### Behaviour table

| Input snapshot fragment | Expected `/url:"…"` style | Expected `/url:"…"` spans |
|---|---|---|
| `   - /url: "https://x.test/"` | `dim` | exactly one span covering the full match |
| `   - /url: "#"` (anchor) | `dim` | exactly one span |
| `   - /url: "/path"` (relative) | `dim` | exactly one span |
| Line with two `/url:` matches | `dim` on both spans | two spans, no overlap |
| `[ref=e2]` token (no `/url:`) | `dim` on ref span | ref span present, no spurious spans |
| `/foo: bar` (unrelated) | no span over `/foo:` | zero dim spans on this fragment |

### Problem source

`browser_snapshot.py:71-98` (`_render_text_snapshot`):

```python
for m in _REF_RE.finditer(raw_line):
    line.stylize("dim", m.start(), m.end())
for m in _URL_RE.finditer(raw_line):
    line.stylize("dim", m.start(), m.end())
```

Both regex paths use `"dim"`. No code change needed — the tests assert this state and will
fail if either regex path accidentally drops, changes style, or widens its scope.

**Note on `"dim cite"`**: This is **not** a valid Rich `Style.parse()` token — it would raise
`StyleSyntaxError`. The semantic annotation is expressed via a code comment, not the style
string. See inline comment in `_render_text_snapshot` (no change required; comment already
present via the existing `# Dim ref and url annotations` block).

### Tests (6)

`tests/tui/test_br_snapshot_renderer.py`, new class `TestUrlHighlightScope`:

- `test_url_span_is_dim` — snapshot line `   - /url: "x"`: the span covering
  the `_URL_RE` match has style `"dim"`. Assert via `Text.get_style_at_offset`
  at both the start and middle of the match.
- `test_url_span_has_no_link_style` — for the same line, walk all spans and
  assert none contain `"link"`, `"underline"`, or `"bold"` as substrings of the
  style string.
- `test_multiple_url_matches_styled_identically` — line with two `/url:` tokens
  (`/url: "a" text /url: "b"`); both match spans carry `"dim"` and neither
  carries link/underline.
- `test_unrelated_slash_token_not_styled` — input `   - /foo: bar`; the
  produced `Text` has no span whose start/end overlaps `/foo:` (proves the
  regex remained scoped to `/url:`).
- `test_ref_span_stays_dim` — input `- link "x" [ref=e1]:` → `[ref=e1]` span
  carries `"dim"`. Guards the `_REF_RE` path against accidental regression.
- `test_mixed_url_and_text_line` — `   - link "home" [ref=e2]: /url: "/x"`:
  `[ref=e2]` span is `"dim"`, `/url: "/x"` span is `"dim"`, the label text
  `"home"` has no dim span.

All 6 tests call `_render_text_snapshot(raw_input)` directly and inspect the
returned `list[Text]`; no mounted DOM or widget required. Import:
```python
from hermes_cli.tui.body_renderers.browser_snapshot import _render_text_snapshot
```

**Existing test unaffected**: `TestBuildStringSnapshotBRF1B.test_render_string_snapshot_styles_refs_and_urls_dim`
already asserts `str(s.style) == "dim"` for `/url:` spans. The new class is complementary,
not a replacement.

---

## Implementation order

1. Add `TestUrlHighlightScope` (6 tests) to `tests/tui/test_br_snapshot_renderer.py`.
2. Run `pytest tests/tui/test_br_snapshot_renderer.py::TestUrlHighlightScope` — all 6
   should pass green with zero code changes.

---

## Test file layout

```python
# tests/tui/test_br_snapshot_renderer.py

class TestUrlHighlightScope: ...   # 6 tests  (new)
# Total added: 6 tests
```
