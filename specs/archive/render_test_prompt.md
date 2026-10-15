# Render Test Prompt

Use this prompt to ask Hermes to emit a response that exercises every markdown
construct the `rich_output` renderer handles.  Paste it verbatim as your
message.

---

```
Produce a rich markdown showcase that exercises every rendering feature listed
below.  Output nothing but the showcase — no preamble, no explanation.

1. ATX headings H1–H4.

2. Setext headings: one H1 (underlined with ====) and one H2 (underlined
   with ----).

3. Horizontal rule.

4. Bold, italic, bold+italic, strikethrough, and inline code, all in the
   same paragraph.  Include a bare https:// URL and a bare www. URL in the
   same paragraph.

5. A fenced code block (language: python) with at least 6 lines so line
   numbers are visible.

6. A blockquote that spans three lines using lazy continuation (only the
   first line carries the > marker).

7. Two tables — one using strict GFM style (leading and trailing pipes on
   every row) and one using loose GFM style (no leading or trailing pipes).
   The strict table must have at least one right-aligned and one
   centre-aligned column.  The loose table must have at least three columns.

8. A nested unordered list (two levels deep) using - markers.

9. An inline image and an inline hyperlink.

10. Use each of these HTML inline tags at least once:
    <u>, <mark>, <kbd>, <s>.

Cover as many features as possible on a single screen of output.  Do not add
any prose outside the showcase itself.
```
