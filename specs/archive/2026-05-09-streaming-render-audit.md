# Streaming Render Audit — 2026-05-09

**Scope:** Three TUI screenshots captured during a live `kimi-k2.6` reasoning stream (`hermes-agent`, branch `feat/textual-migration`, 22.4K/262.1K ctx, ~34 tok/s).
**Evidence:**
- `Screenshot from 2026-05-09 20-00-37.png` — tool block (`▶ python 5.0s`) mid-stream
- `Screenshot from 2026-05-09 20-01-06.png` — assistant prose with H2 heading + bullet duplication
- `Screenshot from 2026-05-09 20-01-20.png` — assistant prose with H2 heading wrap and bullet duplication

This audit is read-only — no code or specs are modified by it. Spec drafts are linked at the bottom.

---

## A. H2-with-rule split when heading text wraps

### Evidence

Screenshot `20-01-06.png`:

```
🔥 Hacker News (where ppl who think theyre smart hang
─────────────────────────────────────────────────────
out)
─────────────────────────────────────────────────────
```

Screenshot `20-01-20.png`:

```
🌐 BBC "World" Headlines (delusion check:
─────────────────────────────────────────
FAILED)
```

Both H2 headings are *single logical markdown lines* but render as **two visual lines with a horizontal rule in between**. In the second case the rule appears *inside* the heading parenthetical, between `:` and `FAILED)`.

### Likely cause

`hermes_cli/tui/response_flow.py` documents (line 1789–1797) that `process_line` is overridden to flush the `StreamingBlockBuffer` after every line — **eliminating one-tick setext/table lookahead** to avoid streaming lag. That is correct for setext headings.

However, the rendered output shows H2 + rule rendered as a Rich `Text` object that, once written to the log, is re-wrapped by Textual to viewport width *per visual cell row*, and the rule is rendered as a separate logical write (`_emit_rule`, line 1669) directly after the heading text write. When the heading text exceeds available width:

1. Heading prose write produces a single logical line that wraps to two visual rows.
2. `_emit_rule` writes a full-width rule on the next logical line.
3. Result *looks* like the rule is between the two heading rows because Textual `RichLog` rendering interleaves wrapped rows; in the second screenshot it is even more pronounced because the rule was emitted **after the first visual row** of the heading wrap. (See further investigation note in §A.4.)

Either way, the *behaviour from the user's POV* is broken: a single heading visually appears to be split by a rule.

### Severity

**HIGH.** Headings are the primary scaffolding for skim-readability; splitting them with a rule destroys document structure and confuses anchor scanning.

### Investigation needed before spec lock

- Confirm whether the markdown source in this stream uses ATX `## …` or setext `Heading\n===`. The reasoning panel disables setext; the **assistant** panel (`response_flow.py` base class, lines 944, 1147–1148) keeps the lookahead. Need to log the raw stream chunk to verify.
- Reproduce with `hermes_cli.tui` in dev with a known input that has long ATX H2 spanning the viewport width.

---

## B. Content duplicated during streaming

### Evidence

Screenshot `20-01-06.png`, last sentence of paragraph:

```
… imagine
escaping the panopticon and they STILL make u click 47 fire hydrants
just to log into ur bank 🐸 no cap this is villain behavior
behavior
some paper dropped saying …
```

Trailing `behavior` repeats verbatim on its own line.

Screenshot `20-01-20.png`, bullet list:

```
• Keir Starmer / Labour got COOKED in local elections 🍳
• Keir Starmer / Labour got COOKED in local elections
• Labour MPs malding and putting him "on notice"
…
```

The **first bullet is duplicated**, with the duplicate **missing the trailing emoji**. This is consistent with a streaming chunk having been committed twice — once with partial content (no emoji yet), once with the final content (emoji included) — but on the screen as two separate rendered lines instead of one updated line.

### Likely cause

Two candidates worth bisecting:

1. **`StreamingCodeBlock.append_line` / prose live-line flush race** — the live line widget is replaced/promoted to log, but if a subsequent chunk on the same logical line lands *after* promotion, it could be appended as a new line instead of replacing the live line.
2. **Emoji image mount path** (`response_flow.py` lines 1316–1365) dispatches `call_from_thread(_do_mount)` for inline emoji images. If the emoji write completes after the line has already been flushed to the log, the deferred write may land on a second copy of the line. Note that the `🍳` (egg/skillet) emoji on the *first* bullet is present, but it appears **only on the duplicate line, not the original** — the inverse of what you'd expect — strongly implicating the emoji image mount as the trigger that re-wrote the line.

The `behavior\nbehavior` case suggests the same mechanism for non-emoji lines, possibly when a final-newline-only chunk is received after the line has been committed.

### Severity

**HIGH.** Garbles the assistant's actual output. Worse: the second copy of the bullet is missing data the first had (or vice versa), so a reader cannot tell which is canonical.

### Investigation needed

- Add a debug log that records every `write_with_source` call with the source string and a stable line ID, then reproduce.
- Audit emoji-image mount paths: do they ever cause a re-emit of the line they belong to? See `_mount_emoji_image` and surrounding logic in `response_flow.py:1316`.

---

## C. Code lines clipped at right edge in tool block code preview

### Evidence

Screenshot `20-00-37.png`:

```
        top_ids = json.loads(fetch("https://hacker-news.firebaseio.com/v0
        hn_stories = []
        for sid in top_ids[:8]:
            item = json.loads(fetch(f"https://hacker-news.firebaseio.com/
            if item:
                hn_stories.append((item.get("title","?"), item.get("url",
```

URL strings end abruptly at the right viewport edge. There is **no continuation marker** (`…`, `›`, scrollbar, or pagination dot active state) — the user has no signal that text was truncated.

Screenshot `20-01-06.png` shows the same code block in the prior tool's collapsed/preview state with **four pagination dots** (`• • • •`) at the bottom — *first dot solid, others outline* — implying the preview is paginated, but the dots are not labelled and most users won't recognise them as paging affordance.

### Severity

**MEDIUM.** Truncation without affordance is the classic "did the renderer eat my data?" anti-pattern, but the data is still recoverable by scrolling/expanding the tool block, so it's correctness-preserving.

### Investigation needed

- Confirm whether streaming code lines in `widgets/code_blocks.py:StreamingCodeBlock.append_line` apply soft-wrap or hard-clip. The line numbers cited in the Explore summary (`code_blocks.py:202-212`) suggest `Text.from_ansi(wrapped_line)` is used — find what `wrapped_line` actually is and whether wrap is happening at all.

---

## D. Lower-priority issues

### D1. Pagination dots are unlabelled

Screenshot `20-01-06.png`. The four-dot pager has no aria-equivalent in the bar legend (`F1 · ^F · /`). Recommend either a one-time tooltip on first appearance or a tiny `1/4` text affordance. **LOW.**

### D2. Heading rule width occasionally short of viewport width

Screenshot `20-01-20.png` — the rule under "BBC World Headlines" looks short of full content width. `_make_rule` (`response_flow.py:240-258`) caps width at the log widget's content region — verify this matches the actual usable width including any padding. **LOW.**

---

## Summary table

| ID  | Title                                       | Severity | Owner surface                                                   |
| --- | ------------------------------------------- | -------- | --------------------------------------------------------------- |
| A   | H2-with-rule split when heading wraps       | HIGH     | `response_flow.py` `_emit_rule` + `_write_prose`                |
| B   | Content duplication during streaming        | HIGH     | `response_flow.py` emoji mount path; live-line flush            |
| C   | Code lines clipped at right edge            | MEDIUM   | `widgets/code_blocks.py` `StreamingCodeBlock.append_line`       |
| D1  | Pagination dots unlabelled                  | LOW      | `tool_panel/_footer.py` `_update_preview`                       |
| D2  | Heading rule width occasionally short       | LOW      | `response_flow.py` `_make_rule`                                 |

## Spec drafts emitted

- `2026-05-09-stream-heading-rule-split-spec.md` — Issue A
- `2026-05-09-stream-content-duplication-spec.md` — Issue B
- `2026-05-09-stream-code-rightedge-clip-spec.md` — Issue C

D1 and D2 are not specced yet — recommend bundling with the next ix-polish pass once A/B/C have landed and we know whether they shift surrounding code.
