# Custom Renderer Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-RND-1, H-RND-2, M-RND-1, M-RND-2, M-RND-3, L-RND-1, L-RND-2
**Test file:** `tests/tui/test_custom_renderer_hardening.py`
**Estimated tests:** 22

---

## Summary

The four custom body renderers (SkillRenderer, BrowserNavigateRenderer,
BrowserSnapshotRenderer, BrowserConsoleRenderer) all parse `output_raw` as
JSON. `output_raw` is sourced from `_all_plain`, whose lines are byte-capped
at 2000 chars. Browser tools return single-blob JSON that routinely exceeds
this cap; the truncated string causes `json.loads` to fail and every renderer
falls back to `Text(raw)` — showing raw truncated JSON in the body instead of
structured output. H-RND-1 fixes the data path. H-RND-2 fixes a silent
dispatch miss for `BrowserConsoleRenderer`. Three MED/LOW issues address
cosmetic and consistency gaps.

---

## H-RND-1 — `_renderer_output_raw` never set for `StreamingToolBlock`; JSON renderers receive truncated payload

### Problem

`close_streaming_tool_block` (`services/tools.py:995-999`) caches the
untruncated payload:

```python
try:
    _content_lines = getattr(block, "_content_lines", None)
    if isinstance(_content_lines, list):
        block._renderer_output_raw = "\n".join(_content_lines)
except Exception: ...
```

`_content_lines` only exists on `WriteFileBlock`, not `StreamingToolBlock`.
For every regular tool call `_renderer_output_raw` is never set.

`_completion.py:240` then falls through to the truncated `_all_plain`:

```python
_untrunc = getattr(block, "_renderer_output_raw", None)
if _untrunc:
    output_raw = _untrunc     # ← never reached for StreamingToolBlock
else:
    for attr in ("_all_plain", "_content_lines", "_plain_lines"):
        lines = getattr(block, attr, None)
        if isinstance(lines, list):
            output_raw = "\n".join(lines)  # ← always lands here
            break
```

`_streaming.py:365-367` caps each line at `_LINE_BYTE_CAP` (2000 chars):

```python
if len(raw) > line_byte_cap:
    raw = raw[:line_byte_cap] + f"… (+{over} chars)"
```

`browser_snapshot` results contain an entire a11y tree in a single JSON key
and are routinely 5-15 kB. `browser_navigate` results with `stealth_warning`
fields often exceed 2 kB. `skill` results embedding large SKILL.md outputs
also exceed the cap. All three renderers call `json.loads(output_raw)` and
swallow `JSONDecodeError` → `Text(raw)`, showing the truncated blob.

The fix: when `_content_lines` is absent, fall back to `result_lines` — the
untruncated lines supplied to `close_streaming_tool_block` before they pass
through the byte-cap filter in `append_line`.

### Fix

**`services/tools.py` — `close_streaming_tool_block` (line ~995):**

```python
try:
    _content_lines = getattr(block, "_content_lines", None)
    if isinstance(_content_lines, list):
        block._renderer_output_raw = "\n".join(_content_lines)
    elif result_lines:                                          # ← add
        block._renderer_output_raw = "\n".join(result_lines)  # ← add
except Exception:  # il-ex-1-exempt: best-effort cache; classifier falls back to _all_plain; safe to skip
    logger.debug("close_streaming_tool_block: _renderer_output_raw cache failed", exc_info=True)
```

Apply the same `elif result_lines:` branch in `close_streaming_tool_block_with_diff`
(line ~1062), replacing the identical `_content_lines`-only block there.

### Behavior table

| `_content_lines` present | `result_lines` present | `_renderer_output_raw` |
|---|---|---|
| Yes (WriteFileBlock) | any | `"\n".join(_content_lines)` (unchanged) |
| No (StreamingToolBlock) | Yes | `"\n".join(result_lines)` ← new |
| No | No | not set; falls back to `_all_plain` (unchanged) |

### Tests (7)

- `test_renderer_output_raw_set_from_result_lines` — `close_streaming_tool_block` with `result_lines=["line1","line2"]` and no `_content_lines` sets `block._renderer_output_raw == "line1\nline2"`
- `test_renderer_output_raw_prefers_content_lines` — when `_content_lines` exists, `result_lines` is ignored
- `test_renderer_output_raw_none_when_no_lines` — neither `_content_lines` nor `result_lines` → attribute absent / falsy
- `test_snapshot_renderer_uses_untruncated_raw` — build a `BrowserSnapshotRenderer` with a >2000-char JSON body; verify `build()` returns a `Group` (not `Text`) containing a11y tree lines
- `test_navigate_renderer_uses_untruncated_raw` — BrowserNavigateRenderer with a >2000-char JSON body; `build()` returns `Text` with status code and URL, not raw JSON
- `test_skill_renderer_uses_untruncated_raw` — SkillRenderer with a >2000-char JSON body; `build()` returns `Syntax`, not `Text`
- `test_close_streaming_with_diff_sets_renderer_output_raw` — `close_streaming_tool_block_with_diff` variant has the same fix applied

---

## H-RND-2 — `BrowserConsoleRenderer` missing `_kind_axis_keyed = False`; dispatch falls to kind-axis path

### Problem

`BrowserConsoleRenderer.can_render` keys on `tool_name` (checks if name is in
`_CONSOLE_TOOLS`), exactly like the other three browser renderers. However
`_kind_axis_keyed` is not declared — it inherits `True` from `BodyRenderer`.

The pre-rule walk in `pick_renderer` (`__init__.py:313-318`) only iterates
renderers where `not getattr(r, "_kind_axis_keyed", True)`:

```python
for r in REGISTRY:
    if not getattr(r, "_kind_axis_keyed", True):  # ← BrowserConsoleRenderer skipped
        ...
        if r.can_render(cls_result, payload):
            return r
```

`BrowserConsoleRenderer` is skipped. The classifier likely returns TEXT or
JSON kind for console output; Rule 3 never matches it because the JSON kind
routes to `JsonRenderer` first. Console blocks render as generic JSON or
fallback text.

### Fix

**`body_renderers/browser_console.py:38`** — add class var after `kind_icon`:

```python
class BrowserConsoleRenderer(BodyRenderer):
    kind: ClassVar
    kind_icon: ClassVar[str] = "▣"
    supports_streaming: ClassVar[bool] = False
    truncation_bias: ClassVar[str] = "tail"
    _kind_axis_keyed: ClassVar[bool] = False  # ← add: tool_name-keyed; bypasses KIND comparison
```

### Tests (3)

- `test_console_renderer_picked_for_browser_console_tool` — `pick_renderer` with `tool_name="browser_console"` and any `cls_result` (TEXT kind, low confidence) returns `BrowserConsoleRenderer`
- `test_console_renderer_not_picked_for_other_tools` — `tool_name="browser_snapshot"` does NOT return `BrowserConsoleRenderer`
- `test_console_renderer_kind_axis_keyed_false` — `BrowserConsoleRenderer._kind_axis_keyed is False`

---

## M-RND-1 — Double space separator in action blocks (`✓ Scrolled  down`)

### Problem

`_build_action` (`browser_navigate.py:158`) appends two spaces before the
target label:

```python
if label or suffix:
    line.append("  ")    # two spaces — visible as "✓ Scrolled  down"
    line.append_text(target_text)
```

Screenshot confirms the cosmetic defect.

### Fix

**`body_renderers/browser_navigate.py:158`:**

```python
if label or suffix:
    line.append(" ")    # single space
    line.append_text(target_text)
```

### Tests (2)

- `test_scroll_action_single_space` — `_build_action` with `browser_scroll` and `scrolled="down"` returns a `Text` whose plain string is `"✓ Scrolled down"` (one space)
- `test_click_action_single_space` — `_build_action` with `browser_click` and `element="Submit"` returns `"✓ Clicked Submit"` (one space)

---

## M-RND-2 — `BrowserSnapshotRenderer` does not call `filter_result_dict`

### Problem

`BrowserNavigateRenderer` filters suppressed metadata keys (currently
`stealth_warning`) via `filter_result_dict` before reading any field.
`BrowserSnapshotRenderer._build_inner` does not import or call
`filter_result_dict`, so any key added to `SUPPRESSED_RESULT_KEYS` will
silently pass through to snapshot rendering (e.g., if `stealth_warning` or a
future telemetry field is present, it could affect `success` / `url` / `title`
lookups if keys collide).

### Fix

**`body_renderers/browser_snapshot.py`** — add import and call:

```python
# add to imports at top of file
from hermes_cli.tui.body_renderers._result_filter import filter_result_dict

# in _build_inner, after json.loads:
def _build_inner(self):
    raw = getattr(self.payload, "output_raw", "") or ""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: swallow
        return Text(raw)

    data = filter_result_dict(data)   # ← add: strip suppressed metadata keys
    success = bool(data.get("success", True))
    ...
```

### Tests (2)

- `test_snapshot_renderer_filters_stealth_warning` — build payload containing `"stealth_warning": "foo"` alongside `"snapshot": "- link..."`, verify `build()` succeeds and the rendered output does not contain `"stealth_warning"`
- `test_snapshot_renderer_consistent_with_navigate_renderer` — both renderers use `filter_result_dict` (import assertion)

---

## M-RND-3 — `style="link"` creates styled text, not OSC 8 terminal hyperlinks

### Problem

`browser_navigate.py:107` and `browser_snapshot.py:149, 60` pass
`style="link"` or `style="dim link"` to `Text.append`. Rich's string-style
parser treats `"link"` as a theme-defined style name (typically underline),
not as an OSC 8 hyperlink directive. The URL is never embedded in the escape
sequence; terminals that support `\e]8;;url\e\\` hyperlinks display plain
underlined text instead.

```python
# browser_navigate.py:107  — NOT a hyperlink
result.append(url, style="link")

# browser_snapshot.py:149  — NOT a hyperlink
hdr.append(f"🌐 {url}", style="link")

# browser_snapshot.py:60   — NOT a hyperlink
line.append(f"  → {href}", style="dim link")
```

### Fix

**`browser_navigate.py:107`** — add `link=url` to the `Style`:

```python
from rich.style import Style
result.append(url, style=Style(color=status_hex, link=url))
```

**`browser_snapshot.py:149`** — replace `style="link"` with hyperlink style:

```python
hdr.append(f"🌐 {url}", style=Style(link=url))
```

**`browser_snapshot.py:60`** inside `_walk_tree`:

```python
line.append(f"  → {href}", style=Style(dim=True, link=href))
```

Add `from rich.style import Style` to `browser_snapshot.py` if not already
imported at module level (it is imported inside `_level_styles` in
`browser_console.py`; `browser_snapshot.py` currently imports via Rich's
`Group`/`Rule`/`Text` — add `Style` to that import block).

### Tests (3)

- `test_nav_renderer_url_has_hyperlink` — `_build_nav` output `Text` has a span whose `style.link == url`
- `test_snapshot_renderer_url_has_hyperlink` — `_build_inner` header text has `style.link == url`
- `test_snapshot_tree_href_has_hyperlink` — `_walk_tree` output line containing an `href` has `style.link == href`

---

## L-RND-1 — `SkillRenderer._args_blurb` misses `"query"` key

### Problem

```python
# skill.py:73
blurb = args.get("args") or args.get("input") or ""
```

Many skills accept `query` as their primary input argument (search-type
skills, lookup skills). The blurb line below the title is blank for
`{query: "..."}` calls.

### Fix

**`body_renderers/skill.py:73`:**

```python
blurb = args.get("args") or args.get("input") or args.get("query") or ""
```

### Tests (2)

- `test_skill_args_blurb_query_key` — payload with `args={"query": "latest news"}` → `_args_blurb()` returns `"latest news"`
- `test_skill_args_blurb_priority` — payload with both `"args"` and `"query"` → `"args"` value wins

---

## L-RND-2 — `_build_action` parameter named `tool_name` receives pre-stripped `tok`

### Problem

`browser_navigate.py:125` defines `_build_action(self, data, success, tool_name)`.
`build()` calls it with the pre-stripped `tok` (line 75: `self._build_action(data, success, tok)`).
The parameter name `tool_name` implies an MCP-prefixed name, confusing readers
and making maintenance error-prone. No functional bug — verb_map lookup works
because the value is already stripped — but the naming is misleading.

### Fix

**`body_renderers/browser_navigate.py:125`** — rename parameter throughout the method:

```python
def _build_action(self, data: dict, success: bool, tok: str):
    ...
    verb = verb_map.get(tok, tok)
    action = tok.replace("browser_", "")
    ...
    elif tok == "browser_scroll":
    ...
    label = ref or data.get("key") or data.get("text", "")[:40] or "?"
```

Update the three `tool_name` references inside the method body to `tok`. No
callers need updating (the argument position is unchanged).

### Tests (3)

- `test_build_action_verb_click` — `_build_action({...}, True, "browser_click")` verb text is "Clicked"
- `test_build_action_verb_scroll` — `_build_action({...}, True, "browser_scroll")` verb text is "Scrolled"
- `test_build_action_error_message_uses_stripped_name` — error message on failure says "Failed to scroll" not "Failed to browser_scroll"

---

## Implementation order

1. **H-RND-1** — fixes root cause of raw-JSON display for all three JSON-parsing renderers; unblocks screenshot regression
2. **H-RND-2** — fixes `BrowserConsoleRenderer` dispatch; independent of H-RND-1
3. **M-RND-1** — cosmetic; one-line change; no dependencies
4. **M-RND-2** — import + one-line call; no dependencies
5. **M-RND-3** — three sites; no dependencies
6. **L-RND-1** — one-line change; no dependencies
7. **L-RND-2** — rename only; no behavior change

H-RND-1 and H-RND-2 can be committed together; M/L issues can follow in one pass.

---

## Test file layout

```python
# tests/tui/test_custom_renderer_hardening.py

class TestHRND1RendererOutputRaw:   # 7 tests
    # _renderer_output_raw set from result_lines
    # renderers receive untruncated payload

class TestHRND2ConsoleDispatch:     # 3 tests
    # _kind_axis_keyed=False; pick_renderer routes correctly

class TestMRND1DoubleSpace:         # 2 tests
    # single-space separator in action blocks

class TestMRND2SnapshotFilter:      # 2 tests
    # filter_result_dict applied; stealth_warning stripped

class TestMRND3Hyperlinks:          # 3 tests
    # style.link set on URL spans

class TestLRND1ArgsBlurb:           # 2 tests
    # "query" key picked up by _args_blurb

class TestLRND2BuildActionParam:    # 3 tests
    # verb lookup and error messages with renamed parameter

# Total: 22 tests
```

All tests use `types.SimpleNamespace` / direct renderer instantiation. No
full app runs needed — renderers are pure `build()` → renderable functions.
