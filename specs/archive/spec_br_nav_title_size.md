# body_renderers — BrowserNavigate Title/Size Separation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** AUD-NEWS-M2 (audit_2026-05-09_browser_news_session.md)
**Test file:** `tests/tui/test_br_nav_title_size.py`
**Estimated tests:** 7

---

## Summary

`BrowserNavigateRenderer._build_nav` (commit `22b94ee07`, BR-NAV-1/2/3) renders the page title
and the HTTP response size with no visual distinction between the two tokens.
Currently the title is appended as bold text; no size field is rendered at all.
This spec adds a muted `·`-separated size suffix to the title row so that the
page title and the byte-count read as distinct roles.

---

## Current behaviour (ground truth)

`hermes_cli/tui/body_renderers/browser_navigate.py`, `_build_nav`, lines 84–85:

```python
if title:
    result.append(f"\n  {title}", style="bold")
```

No size field is read from the JSON payload; no size is rendered.

---

## BR-NAV-TS-M1 — Muted size suffix with explicit separator

### Problem

`_build_nav` reads `data.get("content_length")` nowhere and never renders a
byte-count. When the tool payload includes a `content_length` integer (the
canonical field used by `_parse_http_response` in `tool_result_parse.py` line
698), that value is silently dropped. The title row therefore gives no signal
about response size.

### Fix

**Step 1 — Size extraction.**
After resolving `title` (line 69 of `browser_navigate.py`), extract and
humanize the content length:

```python
raw_size = data.get("content_length")
try:
    size_bytes = int(raw_size) if raw_size is not None else None
except (TypeError, ValueError):  # il-ex-1-exempt: non-numeric content_length is silently dropped
    size_bytes = None

if size_bytes is not None:
    from hermes_cli.tui.tool_result_parse import _humanize_bytes
    size_human: str | None = _humanize_bytes(size_bytes)
else:
    size_human = None
```

**Step 2 — Title+size row construction.**
Replace the existing title append (lines 84–85) with:

```python
if title or size_human:
    from rich.style import Style
    title_line = Text()
    if title:
        title_line.append(title, style="bold")
    if size_human:
        if title:
            title_line.append(" · ", style=Style(color=c.muted))
        title_line.append(size_human, style=Style(color=c.muted))
    result.append("\n  ")
    result.append_text(title_line)
```

`c` is already assigned as `c = self.colors` at the top of `_build_nav` (line
67). `Style` is imported locally inside `_build_nav`, consistent with the
existing import pattern for `Style` in `_build_action` (line 96).
`_humanize_bytes` is a module-private helper in `tool_result_parse`; import it
locally to avoid a circular import at module load time.

### Behaviour table

| `title`              | `content_length` | `size_human` | Rendered title row                               |
|----------------------|------------------|--------------|--------------------------------------------------|
| `Before you continue`| `2969`           | `2.9kb`      | **Before you continue** ` · ` `2.9kb` (muted)   |
| `""` (empty/absent)  | `2969`           | `2.9kb`      | `2.9kb` (muted only, no separator)               |
| `Page Title`         | `0`              | `0b`         | **Page Title** ` · ` `0b` (muted)               |
| `Title`              | absent (`None`)  | `None`       | **Title** (no separator, no size)                |
| `""` (empty/absent)  | absent (`None`)  | `None`       | *(title row suppressed entirely)*                |
| `Title`              | `"bad"`          | `None`       | **Title** (non-numeric `content_length` silently dropped) |

### Tests (7)

All tests instantiate `BrowserNavigateRenderer` via `_make_renderer(tool_name, json.dumps(data))`
(same helper used in `test_br_navigate_renderer.py`). Call `r.build()` and inspect the
returned `rich.text.Text` object via `.plain` (for string content) and `._spans`
(for style attributes). `SkinColors.default().muted` is the expected muted hex
(`"#888888"`) when no app is present.

1. **`test_title_and_size_rendered_with_separator`**
   - Input: `{"status_code": 200, "url": "…", "title": "Before you continue", "content_length": 2969, "success": True}`
   - Assert `" · "` appears in `result.plain`.
   - Assert `"Before you continue"` appears in `result.plain`.
   - Assert `"2.9kb"` appears in `result.plain`.

2. **`test_size_segment_uses_muted_style`**
   - Input: same as test 1.
   - Find the span(s) covering `"2.9kb"` and `" · "` in `result._spans`.
   - Assert both spans have `style == Style(color=SkinColors.default().muted)`.

3. **`test_title_segment_uses_bold_style`**
   - Input: same as test 1.
   - Find the span covering `"Before you continue"`.
   - Assert it has `style == "bold"` (unchanged from existing behaviour).

4. **`test_empty_title_renders_size_alone`**
   - Input: `{"status_code": 200, "url": "…", "content_length": 1024, "success": True}` (no `title` key).
   - Assert `"1.0kb"` appears in `result.plain`.
   - Assert `" · "` is **not** in `result.plain`.

5. **`test_unknown_size_renders_title_alone`**
   - Input: `{"status_code": 200, "url": "…", "title": "My Page", "success": True}` (no `content_length` key).
   - Assert `"My Page"` appears in `result.plain`.
   - Assert `" · "` is **not** in `result.plain`.

6. **`test_zero_size_still_shown`**
   - Input: `{"status_code": 200, "url": "…", "title": "Empty", "content_length": 0, "success": True}`.
   - Assert `"0b"` appears in `result.plain` (zero is not suppressed as falsy).
   - Assert `" · "` appears in `result.plain`.

7. **`test_non_numeric_content_length_silently_dropped`**
   - Input: `{"status_code": 200, "url": "…", "title": "Title", "content_length": "bad", "success": True}`.
   - Assert `"Title"` appears in `result.plain`.
   - Assert `" · "` is **not** in `result.plain`.
   - Assert the call does not raise.

---

## Implementation order

1. Add size extraction in `_build_nav` (Step 1 above).
2. Replace title append with title+size row construction (Step 2 above).
3. No other files need changes.

---

## Test file layout

```python
# tests/tui/test_br_nav_title_size.py

class TestBrowserNavigateTitleSize:   # 7 tests
# Total: 7 tests
```
