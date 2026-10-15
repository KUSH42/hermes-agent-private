# Markdown Syntax Demos

## Setext Headings

### Example Setext H1
=============

This is a Setext H1 - needs 36+ chars of `=` or `---` UNDER the text.

### Example Setext H2
--------------

This is a Setext H2 - same rule applies.

### Comparison: ATX vs Setext
#### ATX Heading
====
ATX uses `#` syntax.

#### Setext Heading
-------
Setext uses underline syntax.

---

## Multi-line Blockquote

> Single line quote

> Multi-line quote
> Can continue here
>
> Third line
> *nested bullet point*

> Final line
>   > deeply nested

---

## Tables

### Simple Table
| Name | Type |
|------|------|
| Bob  | Cool |
| Sue  | Nice |

### Aligned Table
| Left Aligned | Center | Right  |
|:-------------|:------:|-------:|
| 123          | 456   | 789   |
| abc          | def   | ghi   |

### Blockquote in Table (edge case)
| Name | Quote           |
|------|-----------------|
| Bob  | > Single line   |
| Sue  | > Multi-line    |
