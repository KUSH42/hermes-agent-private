# Rich Output Test Prompts — PR1 through PR4

Paste each prompt into the agent. The generated response exercises the rendering
features introduced by the named PR. Visual inspection of the terminal output is
the expected verification step.

---

## PR1 — Basic inline + block markdown

**What it covers:** `apply_inline_markdown()` and `apply_block_line()` — bold,
italic, inline code, ATX headings (# / ## / ###), blockquotes, unordered lists,
horizontal rules, and fenced code blocks.

**Prompt:**

```
Give me a brief technical overview of Python decorators. Format your response
with:
- An H1 title
- Bold and italic emphasis mixed in prose
- At least one inline code snippet
- A blockquote containing a one-liner tip
- A short unordered list of use-cases
- A horizontal rule before a closing sentence
- A fenced Python code block showing a simple decorator example
```

---

## PR3 — Block-level enhancements

**What it covers:** Setext headings (underlined with `===` or `---`), multi-line
blockquotes, nested ordered + unordered lists, and reference-link definitions
`[ref]: url`.

**Prompt:**

```
Write a short README-style document about a fictional CLI tool called "vortex".
Requirements:
- Use a setext H1 (the title underlined with ===)
- Use a setext H2 (a section heading underlined with ---)
- Include a blockquote that spans at least three lines (each line prefixed with >)
- Include a nested list: an outer ordered list whose second item has an indented
  unordered sub-list of at least two bullets
- Define at least two reference-style links at the bottom of the document using
  the [label]: url syntax, and reference them in the body text

---

## PR2 — Complete inline coverage

**What it covers:** Markdown links `[text](url)`, images `![alt](src)`, HTML
inline tags (`<strong>`, `<em>`, `<u>`, `<mark>`, `<code>`, `<del>`,
`<strike>`), and bare URLs (https://, http://, www., file://, ftp://).

**Prompt:**

```
Write a short "resources" section for a web-dev cheat sheet. Include:
- At least three Markdown links, each pointing to a different URL scheme
  (one https://, one http://, one ftp:// or file://)
- One bare https:// URL that is NOT wrapped in Markdown link syntax
- One bare www. URL (no scheme prefix)
- Include a blockquote that spans at least three lines (each line prefixed with >)
- Include a nested list: an outer ordered list whose second item has an indented
  unordered sub-list of at least two bullets
- Define at least two reference-style links at the bottom of the document using
  the [label]: url syntax, and reference them in the body text
```

---

## PR3 — Block-level enhancements

**What it covers:** Setext headings (underlined with `===` or `---`), multi-line
blockquotes, nested ordered + unordered lists, and reference-link definitions
`[ref]: url`.

**Prompt:**

```
Write a short README-style document about a fictional CLI tool called "vortex".
Requirements:
- Use a setext H1 (the title underlined with ===)
- Use a setext H2 (a section heading underlined with ---)
- Include a blockquote that spans at least three lines (each line prefixed with >)
- Include a nested list: an outer ordered list whose second item has an indented
  unordered sub-list of at least two bullets
- Define at least two reference-style links at the bottom of the document using
  the [label]: url syntax, and reference them in the body text
```

---

## PR4 — Stateful / multi-line block rendering

**What it covers:** `StreamingBlockBuffer` and `render_stateful_blocks()` —
Markdown tables, setext headings discovered mid-stream, blockquote continuation
across streamed lines, and wide-character / emoji content in table cells.

**Prompt:**

```
Produce a comparison table of five programming languages across these columns:
Language | Typing | Paradigm | Killer Feature | Emoji

Rules:
- Use a proper Markdown table with a header row and separator row (---|---|...)
- At least two cells in the "Emoji" column must contain emoji characters
- At least one "Killer Feature" cell must be long enough to force column width
  differences (20+ characters)
- Last column right aligned, second to last column center aligned
- After the table, add a setext H2 (underlined with ---) followed by a
  blockquote that continues for at least four lines, each starting with >
- End with a two-sentence plain-prose paragraph so the buffer flush is tested
```
