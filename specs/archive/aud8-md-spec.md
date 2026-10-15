# AUD8-MD — Markdown streaming: dedup, paragraph spacing, link guard

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** AUD8 M-MD-1 (duplicate bold-prefixed lines), M-MD-2 (excess blank rows between sections), M-MD-3 (partial inline link rendering)
**Test file:** `tests/tui/test_md_streaming_aud8.py`
**Estimated tests:** 14

---

## Summary

Three markdown streaming defects observed in screenshot 21-52-54 and
21-53-10:

- **M-MD-1** — Bold-prefixed lines (`**SCOTUS** punts …`) duplicate
  when emitted across chunk boundaries; EOPD's startswith+tail-idx
  ratchet (`af9e01b1c`) does not match because the first emission
  carries `**SCOTUS**` and the re-emission carries the
  inline-markdown-applied form `SCOTUS` (bold styled), so head tokens
  differ.

- **M-MD-2** — Block-line markdown (AUD7 H-MD-1,
  `apply_block_line`) inserts a stylistic blank around headings.
  Combined with the source's own blank line, the body shows 2–3
  stacked empty rows between sections.

- **M-MD-3** — Inline link regex matches `[text](http…` mid-stream
  before the closing `)` lands, then re-matches when the closing `)`
  arrives, leaving a chip rendered with an empty anchor (`https://apnews.com ▸`
  with no link text) at end of line.

All three are within the streaming pipeline (`response_flow.py`,
`widgets/renderers.py`, `agent/rich_output.py`); none require a new
concept axis. Strictly bug-fix scope.

---

## M-MD-1 — Bold-prefixed duplicate lines

### Problem

Screenshot 21-52-54, last 6 visible body lines:

```
**SCOTUS** punts Native American voting rights case back to lower court…
**SCOTUS** punts Native American voting rights case back to lower court…
**DOJ** approves $1.78 BILLION fund to compensate Trump allies in exchange for dropping an IRS lawsuit…
**DOJ** approves $1.78 BILLION fund to compensate Trump allies in exchange for dropping an IRS lawsuit…
```

The EOPD ratchet (commit `af9e01b1c`, `commit_paragraph`'s `_is_dedup_candidate`)
keys the dedup ring on the **post-styling** Text content. The first
emission writes the raw chunk `"**SCOTUS** punts …"` to the ring; the
second emission, dispatched through a different code path (e.g. the
streaming-tier line-completion handler vs. the paragraph-commit path),
applies `apply_inline_markdown` first and stores `"SCOTUS punts …"`
(without `**`) in the ring. Ring lookup misses; line writes twice.

### Fix

Extend `_ring_norm()` in `hermes_cli/tui/_dedup_utils.py` (the
single-source dedup key function; all `commit_paragraph` call sites
use it via the import on `response_flow.py:245`) to strip inline
markdown syntactic markers before the existing emoji-trim logic:

```python
_INLINE_MD_STRIP_RE = re.compile(r"\*{1,3}|_{1,3}|`+|~~")

def _ring_norm(plain: str) -> str:
    # Strip inline-markdown markers first so bold/italic variants
    # match their unstyled counterparts in the dedup ring.
    plain = _INLINE_MD_STRIP_RE.sub("", plain)
    # … existing emoji / whitespace normalization unchanged …
```

Because `_ring_norm` is the single normalizer for all ring operations
(write + lookup), updating it here automatically covers every call
site in `response_flow.py` with no further changes needed.

### Tests (5)

- `test_normalize_strips_bold` — `"**SCOTUS** wins"` → `"SCOTUS wins"`.
- `test_normalize_strips_italic_code_strike` — `"_a_ \`b\` ~~c~~"` → `"a b c"`.
- `test_normalize_collapses_whitespace` — `"a   b\tc"` → `"a b c"`.
- `test_bold_prefix_dedup_hits_ring` — emit `"**SCOTUS** x"` twice through two different paths (raw chunk vs styled); second emission is suppressed.
- `test_regression_m_md_1_no_duplicate_in_pilot` — pilot harness replays the screenshot sequence; output contains the SCOTUS/DOJ lines exactly once each.

---

## M-MD-2 — Excess blank rows between sections

### Problem

`agent/rich_output.py::apply_block_line` injects styling for headings
and rules. When the source markdown emits its own paragraph spacing
(one blank line), the streaming pipeline produces two consecutive
blank rows because `apply_block_line` returns its own implicit
trailing newline AND the source's blank line is committed verbatim.

Screenshot 21-53-10 between `**Long Island Nail Road strike**` and
`**Matrix**` (footer) shows three blank rows.

### Fix

In `widgets/renderers.py::LiveLineWidget._commit_lines`, when
committing a line:

1. If the committed line is empty (`buf.strip() == ""`) AND the
   previous committed line was also empty, skip the write. Track
   `_last_committed_blank: bool = False` on the widget.
2. Reset `_last_committed_blank` to False whenever a non-empty line is
   written.

This collapses runs of ≥2 blank lines to a single blank line at the
write-site, idempotent with any upstream change.

```python
def _commit_lines(self) -> None:
    if "\n" not in self._buf:
        return
    lines = self._buf.split("\n")
    for committed in lines[:-1]:
        is_blank = not committed.strip()
        if is_blank and self._last_committed_blank:
            continue
        self._last_committed_blank = is_blank
        # … existing engine.process_line / pre-engine buffer path …
```

Init `self._last_committed_blank: bool = False` as an **instance
attribute** in `LiveLineWidget.on_mount()` (at line ~541 —
`LiveLineWidget` has no `__init__`). Do NOT declare it as a
class-level attribute or Reactive.

### Tests (5)

- `test_two_consecutive_blanks_collapse` — write `"a\n\n\nb"` → engine receives `["a", "", "b"]`.
- `test_single_blank_preserved` — write `"a\n\nb"` → engine receives `["a", "", "b"]`.
- `test_blank_run_reset_after_nonblank` — write `"a\n\n\nb\n\n\nc"` → engine receives `["a", "", "b", "", "c"]`.
- `test_initial_blanks_collapsed` — write `"\n\n\na"` → engine receives `["", "a"]` (one leading blank, not three).
- `test_regression_m_md_2_section_spacing` — pilot harness replays a 4-section markdown; visible row gap between sections is exactly 1 blank row.

---

## M-MD-3 — Partial inline link rendering during streaming

### Problem

Screenshot 21-53-10 last visible body line:

```
Long Island Nail Road strike: … the most cooked beste̊ (https://apnews.com ▸
```

The inline-markdown link regex matches `[text](url` greedily before
the closing `)` arrives, rendering a `▸` chip with anchor text =
empty. When the closing `)` lands one chunk later, no re-render
happens because the line was already committed.

### Fix

`_MD_LINK_RE` in `agent/rich_output.py:891` already requires a
closing `)` (`([^)]+)\)`), so bracket-link partial matching is not
the root cause. The actual path:

`agent/rich_output.py:895` defines `_MD_BARE_URL_RE` which matches
raw `https?://…` tokens with a `(?<!\()` lookbehind to avoid
URLs inside `(url)` wrappers. When the live source text contains
a bare URL (no surrounding brackets or parens), the regex fires on
`LiveLineWidget.render()` calls where the buffer does not yet end with
`\n`, rendering a `▸` chip mid-stream. A later chunk that continues
the same line does not trigger a re-render of the already-committed
chip, leaving a partial chip visible.

Fix: in `agent/rich_output.py::apply_inline_markdown` (line 1005),
add a `partial_line: bool = False` parameter. When `partial_line=True`,
skip only the `_MD_BARE_URL_RE` substitution at line ~1133 — `_MD_LINK_RE`
already requires `](...`)` so it is safe to apply on partial lines.

`apply_inline_markdown` makes two recursive calls to itself (lines 1041
and 1069) for nested span processing. Thread `partial_line` through
both:
```python
# line 1041
inner = apply_inline_markdown(m.group(1), reset_suffix=style, ref_map=ref_map, partial_line=partial_line)
# line 1069
inner = apply_inline_markdown(inner, reset_suffix=ansi + reset_suffix, ref_map=ref_map, partial_line=partial_line)
```
All existing call sites outside `renderers.py` omit the parameter and
receive the default `partial_line=False` — no other call sites need
changing.

In `widgets/renderers.py::LiveLineWidget.render()` (line ~595), pass
`partial_line=True`. In `_commit_lines()`, call with the default
`partial_line=False` (complete lines only).

### Tests (4)

- `test_complete_link_renders` — `"see [docs](https://x.com) for more"` → output contains a link to `https://x.com` with anchor `docs`.
- `test_partial_link_does_not_render` — `"see [docs](https://x.com"` (no closing paren) → output contains literal `[docs](https://x.com` as plain text; no chip.
- `test_partial_link_renders_after_completion` — apply once with `"see [docs](https://x.com"`, then with `"see [docs](https://x.com) for more"`; second result contains the link.
- `test_regression_m_md_3_no_empty_anchor` — pilot harness streams `"... (https://apnews.com)"` one char at a time; final rendered body contains zero chips with empty anchor text.

---

## Implementation order

1. **M-MD-3** first — `partial_line` param in `apply_inline_markdown` + caller update in `render()`; pure boundary fix, no cross-cutting.
2. **M-MD-1** second — extend `_ring_norm()` in `_dedup_utils.py`; depends on nothing.
3. **M-MD-2** third — `LiveLineWidget._commit_lines` + `on_mount` init; on the hot streaming write-path; land last so any regression is easy to bisect.

---

## Test file layout

```python
# tests/tui/test_md_streaming_aud8.py

class TestDedupNormalize: ...       # 3 tests (M-MD-1)
class TestBoldPrefixDedup: ...      # 2 tests (M-MD-1)
class TestBlankLineCollapse: ...    # 5 tests (M-MD-2)
class TestPartialLinkGuard: ...     # 4 tests (M-MD-3)
# Total: 14 tests
```

Pilot regression tests reuse the harness in
`tests/tui/test_markdown_typography.py` (per CLAUDE.md: markdown
typography test is the matching targeted file for
`agent/rich_output.py` changes — touch it for the regression case).
