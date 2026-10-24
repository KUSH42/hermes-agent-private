# Tool Panel — AFF-1 Per-Block Affordance Gating Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** A6 from `2026-05-11-screenshot-audit-report.md`
**Test files:**
- `tests/tui/test_tool_result_parse.py` (extend — AFF-1.A)
- `tests/tui/test_tool_panel_affordances.py` (extend — AFF-1.B, AFF-1.C)
**Estimated tests:** ~7

---

## Summary

Audit A6 shows `o open url   c copy body` rendered as the per-block affordance row beneath a `browser_scroll` block whose body contains no URL. The "open url" action is meaningless for that body, and rendering it suggests it would do something.

Root cause: `web_result_v4` in `tool_result_parse.py` adds `open_url` to the `actions` tuple unconditionally, regardless of whether `raw_result` contains a URL. The fix is to gate that action on the body actually containing a URL-like token at parse time.

Secondary issue: the footer row (action row + hint row) appears between the scroll block and the next user message with no visual anchor. `FooterPane` is already inside `ToolPanel` per the compose tree — the issue is a missing left-margin indent on the action row.

---

## AFF-1.A — Body-content gating for `open_url` action

### Problem

`hermes_cli/tui/tool_result_parse.py`, function `web_result_v4`, adds `_make_action("open url", "o", "open_url")` in two branches (lines ~811 and ~837). This is unconditional: even a `browser_scroll` result whose body is `{"success":true,"scrolled":"down"}` gets an `open_url` action.

`browser_scroll`, `browser_click`, `browser_type`, `browser_press`, `browser_back`, `browser_snapshot`, `browser_console`, and `browser_get_images` are all `ToolCategory.WEB` and all route through `web_result_v4`. Only `browser_navigate` (which carries a `url` arg and typically returns a document body) and direct URL fetches reliably produce URL-containing bodies.

### Fix

`tool_result_parse.py` already has `_URL_RE = re.compile(r'^https?://', re.IGNORECASE)` at module level (used in `_extract_search_artifacts` to match URLs at line start). Do not rename or modify that constant.

Add a new, distinct constant and helper immediately after the existing `_URL_RE`:

```python
# Separate from _URL_RE (anchored) — this searches anywhere in the body.
_BODY_URL_RE: re.Pattern[str] = re.compile(r'https?://', re.IGNORECASE)

def _has_url_in_body(raw: str) -> bool:
    return bool(_BODY_URL_RE.search(raw))
```

Then in `web_result_v4`, replace the two unconditional `open_url` action insertions:

**Before (both sites):**
```python
actions=(
    _make_action("open url", "o", "open_url"),
    _make_copy_body(raw),
),
```

**After (both sites):**
```python
actions=(
    *([_make_action("open url", "o", "open_url")] if _has_url_in_body(raw) else []),
    _make_copy_body(raw),
),
```

Apply to **both** branches in `web_result_v4`: the `code is None` branch (~line 811) and the success branch (~line 837).

No new dataclasses, no changes to `_footer.py`, no changes to `_build_collapsed_actions_map`, no changes to `_URL_RE`.

### Behavior table

| Tool / body contents                                  | `open_url` shown? |
|-------------------------------------------------------|-------------------|
| `browser_scroll` — `{"success":true,"scrolled":"down"}` | No              |
| `browser_navigate` — body contains `https://example.com` | Yes            |
| `browser_snapshot` — tree with `/url: "#"` tokens only | No (no `http(s)://` match) |
| Direct URL fetch — body contains `https://...`        | Yes               |
| `browser_console` — log lines, no URL                 | No                |

The snapshot-tree case is intentional. `/url: "#"` is decorative; the regex requires `https?://`.

### Tests (3)

Call `web_result_v4(ctx)` directly with a minimal `ParseContext`. Follow the `_make_search_ctx()` pattern in `test_tool_result_parse.py`:

```python
from hermes_cli.tui.tool_result_parse import web_result_v4, ParseContext, ToolStart, ToolComplete
from hermes_cli.tui.tool_category import spec_for

def _make_web_ctx(raw, name="browser_scroll"):
    return ParseContext(
        complete=ToolComplete(name=name, raw_result=raw),
        start=ToolStart(name=name, args={}),
        spec=spec_for(name),
    )
```

- `test_web_result_open_url_hidden_when_no_url_in_body` — `_make_web_ctx('{"success":true}')`; call `web_result_v4(ctx)`; assert `"open_url"` not in `{a.kind for a in summary.actions}`.
- `test_web_result_open_url_shown_when_url_present` — `_make_web_ctx('loaded https://example.com')`; assert `"open_url"` in `{a.kind for a in summary.actions}`.
- `test_web_result_copy_body_always_present` — `_make_web_ctx('')`; assert `"copy_body"` in `{a.kind for a in summary.actions}` (copy_body has no predicate).

---

## AFF-1.B — Action row visually anchored to its block

### Problem

The audit screenshot shows the action row appearing between the scroll block and the next user message with no clear visual link to the block. Whitespace ambiguity: a reader must count indent levels.

The compose tree in `_core.py` is:

```
ToolPanel
├── BodyPane
├── FooterPane   ← action row lives here (child, not sibling)
└── _hint_row
```

`FooterPane` is already a child of `ToolPanel`. No DOM move is needed. The issue is purely a missing left-indent: `FooterPane > .action-row` in `_footer.py` DEFAULT_CSS has only `height: 1; layout: horizontal; display: none` — no `padding-left`. The child chips have `padding: 0 1` but no outer left margin, so the action row starts at column 0 rather than indented to match the body text.

### Fix

In `_footer.py` `FooterPane` DEFAULT_CSS, add `padding-left` to the `.action-row` rule to match the body block indent. The canonical body indent is `ToolPanel padding-left: 1` + `BodyPane padding-left: 1` = 2 cells (see `hermes.tcss` lines 887-892):

```tcss
FooterPane > .action-row {
    height: 1;
    layout: horizontal;
    display: none;
    padding-left: 2;   /* indent to match body text column */
}
```

If the body indent in `hermes.tcss` differs from 2, match that value instead.

This is a **layout-only** change. No Python changes.

### Tests (1)

- `test_affordance_action_row_has_left_indent` — assert `"padding-left: 2"` in `FooterPane.DEFAULT_CSS`. String search on the class-level TCSS string; no app mount needed. The value 2 is hardcoded here because `hermes.tcss` defines body indent as exactly 2 (ToolPanel 1 + BodyPane 1); if that ever changes, both the CSS and this test should be updated together.

---

## AFF-1.C — Hint row is focus-gated; no fix required

### Finding

The `Enter toggle  c copy  * all  F1` row seen in the audit is `_hint_row` inside `ToolPanel`, rendered by `_build_hint_text()` in `_actions.py`. It is already focus-gated via `watch_has_focus` (`_actions.py:424`): the row populates on focus and clears to `""` on blur.

The audit screenshot captured the scroll block in a focused state, which is correct behavior. This is **not** a global bindings widget being duplicated.

### Confirmation test (1)

- `test_hint_row_clears_on_blur` — set `has_focus=True` on a `ToolPanel` (with a mock `ResultSummaryV4`), assert `_hint_row` has non-empty content; set `has_focus=False`, assert `_hint_row` content is `""`.

No code changes. Test documents the invariant so it is not accidentally broken.

---

## AFF-1.D — `_build_collapsed_actions_map` is not in scope

For completeness: `_build_collapsed_actions_map` / `_get_collapsed_actions` in `_footer.py` produces the one-line collapsed strip (not the main action row). The WEB category entry `[("o", "open"), ("c", "copy"), ("?", "keys")]` does not need gating changes — "open" in the collapsed strip refers to `open_first` (path open), not `open_url`. This is out of scope for AFF-1.

---

## Implementation order

1. **AFF-1.A** — `tool_result_parse.py`: add `_BODY_URL_RE` + `_has_url_in_body`, gate both `open_url` sites. Tests in `test_tool_result_parse.py`.
2. **AFF-1.B** — `_footer.py` DEFAULT_CSS: add left indent. Test in `test_tool_panel_affordances.py`.
3. **AFF-1.C** — add confirmation test only. No code change.

---

## Out of scope

- Adding new affordances (e.g. `r retry`, `s share`).
- Reworking the `Affordance` data model or introducing a `build_row` abstraction.
- Keyboard binding overhaul.
- Changes to `_build_collapsed_actions_map` (collapsed strip).
