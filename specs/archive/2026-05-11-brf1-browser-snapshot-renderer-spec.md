# Body Renderers — BRF-1 Browser Snapshot Hardening Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** A1 from `2026-05-11-screenshot-audit-report.md`
**Test file:** `tests/tui/test_br_snapshot_renderer.py` (extend)
**Estimated tests:** ~11

---

## Summary

`BrowserSnapshotRenderer` (`body_renderers/browser_snapshot.py`) is silently bypassed for real-world browser_snapshot tool calls — the rendered output in the screenshots is a raw JSON dump from the fallback path, not the structured a11y-tree render this renderer is supposed to produce. Three distinct bugs are responsible:

1. **Tool-name match miss.** `_SNAPSHOT_TOOLS = frozenset({"browser_snapshot"})` (line 19) does not include the MCP-namespaced variants that the actual tool registry emits (e.g. `mcp__playwright__browser_snapshot`).
2. **Snapshot-shape assumption in `build()`.** `_walk_tree` (line 32) assumes `data["snapshot"]` is a dict tree. In the real payload, `snapshot` is a **string** containing a pre-formatted indented a11y text tree (`"- document:\n  - link \"Enable accessibility\" [ref=e1]:\n …"`). When the renderer does match, `_walk_tree` will crash on `node.get(...)` against a string.
3. **Same shape bug in `summary_line()`.** `_count_nodes` (line 66) does `node.get("children")` — also crashes on string snapshots. This is a second code path with the same root bug.

This spec fixes all three.

---

## BRF-1.A — Match all browser_snapshot tool-name variants

### Problem

`body_renderers/browser_snapshot.py:19`:
```python
_SNAPSHOT_TOOLS = frozenset({"browser_snapshot"})
```
Real tool names from MCP servers include namespaced forms like `mcp__playwright__browser_snapshot`. The current exact-match set misses them.

### Fix

Match by suffix. Replace the `_SNAPSHOT_TOOLS` constant (line 19) and the body of `can_render` (lines 78–80). **Keep the existing parameter type annotations** (`cls_result: "ClassificationResult", payload: "ToolPayload"`) — only the body changes:

```python
_SNAPSHOT_SUFFIX_TOKENS = ("browser_snapshot",)

@classmethod
def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
    name = (getattr(payload, "tool_name", "") or "").lower()
    return any(
        name == tok or name.endswith(f"__{tok}")
        for tok in _SNAPSHOT_SUFFIX_TOKENS
    )
```

Notes:
- Token set deliberately contains only `browser_snapshot`. The audit example `mcp__playwright__browser_snapshot` ends with `__browser_snapshot` and matches via the `endswith(f"__{tok}")` clause.
- Match clause is exact-name or `__`-prefixed-suffix only. The single-underscore `endswith(f"_{tok}")` form is **deliberately excluded** because it would match unrelated names like `legacy_browser_snapshot` or `not_a_browser_snapshot`. MCP's documented namespace separator is `__` (double underscore); single-underscore variants are speculative and not worth the false-positive risk.
- Out-of-scope MCP names that do NOT contain `browser_snapshot` (e.g. a hypothetical `playwright__snapshot`) are explicitly **not** matched — adding bare `snapshot` as a token risks false positives (e.g. `take_snapshot` tools unrelated to browser a11y). Track as follow-up if such a tool appears.
- Apply the same suffix pattern symmetrically to `browser_navigate.py` and `browser_console.py` only if the implementer's grep shows the MCP-namespace pattern there. **Default: scope BRF-1 to snapshot only.** Track navigate/console drift as follow-up `BRF-2`.

### Regression guard

Existing tests in `TestBrowserSnapshotRenderer` (esp. `test_can_render_only_for_snapshot` at line 145) must continue to pass: `browser_navigate` returns False, `browser_snapshot` returns True. Verify in implementation by running `pytest tests/tui/test_br_snapshot_renderer.py` before merging.

### Tests (3)

- `test_can_render_matches_bare_name` — `tool_name="browser_snapshot"` → True.
- `test_can_render_matches_mcp_namespaced_name` — `tool_name="mcp__playwright__browser_snapshot"` → True. Also assert `"MCP__PLAYWRIGHT__BROWSER_SNAPSHOT"` (uppercase) → True (lowercase normalisation).
- `test_can_render_rejects_unrelated_tool` — `tool_name` in `{"bash", "read", "browser_click", "browser_navigate", ""}` → all False.

---

## BRF-1.B — Handle string-shaped snapshot payloads in `build()`

### Problem

`body_renderers/browser_snapshot.py:93-114`:
```python
snapshot = data.get("snapshot") or data.get("tree") or {}
...
if snapshot:
    lines: list = []
    _walk_tree(snapshot, lines, depth=0)
```
`_walk_tree` calls `node.get("role")` — `AttributeError` if `snapshot` is a string. The exception isn't caught here, but is swallowed at the body-printing level, falling back to the raw JSON fallback (which is what the screenshot shows).

The actual payload shape from playwright MCP is:
```json
{
  "success": true,
  "snapshot": "- document:\n  - link \"Enable accessibility\" [ref=e1]:\n    - /url: \"#\"\n  - iframe\n  ..."
}
```

### Required new imports

At the top of `browser_snapshot.py` (currently imports `json`, `logging`, `TYPE_CHECKING`, `ClassVar` plus rich modules — no `re`), add:

```python
import re
```

`_log` is already imported (line 14); no additional logging import needed.

### Fix

**Edit scope:** two surgical changes in `build()`.
- **Delete** current line 93 (`snapshot = data.get("snapshot") or data.get("tree") or {}`).
- **Replace** current lines 112–122 (the `if snapshot:` ... `elif not group:` block) with the block below.
- Lines 95–110 (group init, header block, success=False early return) and line 124 (`return Group(*group)`) are **unchanged**. The `success=False` early-return short-circuits before any snapshot rendering regardless of shape.

The new extraction uses `or`-based fallback to preserve current semantics where empty `snapshot` falls back to `data["tree"]`, and keeps `build()` symmetric with `summary_line()` (which also uses `or`-fallback — see BRF-1.C):

```python
snapshot = data.get("snapshot") or data.get("tree")

if isinstance(snapshot, str) and snapshot.strip():
    group.extend(_render_text_snapshot(snapshot))
elif isinstance(snapshot, dict) and snapshot:
    lines: list = []
    _walk_tree(snapshot, lines, depth=0)
    group.extend(lines[:_MAX_TREE_LINES])
    if len(lines) > _MAX_TREE_LINES:
        group.append(Text(
            f"  … {len(lines) - _MAX_TREE_LINES} more nodes",
            style="dim",
        ))
elif isinstance(snapshot, list):
    group.append(Text("(unsupported snapshot type)", style="dim"))
elif not group:
    group.append(Text("(empty snapshot)", style="dim"))
```

New module-level helper (place near `_walk_tree`):

```python
_REF_RE = re.compile(r"\[ref=[^\]]+\]")
_URL_RE = re.compile(r"/url:\s*\"[^\"]*\"")

def _render_text_snapshot(text: str) -> list[Text]:
    """Style a pre-formatted a11y text tree. Each input line maps to one Text.

    Uses overflow='fold' (not no_wrap=True like _walk_tree) because the upstream
    text already encodes its own indent-based structure that benefits from soft
    wrapping when terminal width is narrow; _walk_tree builds its own indent and
    relies on hard truncation to keep tree alignment.
    """
    # Filter blank/whitespace-only lines up-front so the count semantics match
    # summary_line (which also filters blanks). Without this, a payload with a
    # trailing newline would show "1 more lines" on the truncation tail.
    raw_lines = [ln for ln in text.splitlines() if ln.strip()]
    out: list[Text] = []
    for raw_line in raw_lines[:_MAX_TREE_LINES]:
        line = Text(raw_line, overflow="fold")
        # Dim ref and url annotations (full match span, including brackets/quotes,
        # is dimmed so the visual chunk reads as one piece of metadata).
        for m in _REF_RE.finditer(raw_line):
            line.stylize("dim", m.start(), m.end())
        for m in _URL_RE.finditer(raw_line):
            line.stylize("dim", m.start(), m.end())
        out.append(line)
    if len(raw_lines) > _MAX_TREE_LINES:
        out.append(Text(
            f"  … {len(raw_lines) - _MAX_TREE_LINES} more lines",
            style="dim",
        ))
    return out
```

### Behavior table

`success=True` and `data` is a dict. The `success=False` branch is unchanged from current code (early return with error message — does not reach the table below regardless of `snapshot` shape).

| `data["snapshot"]` (or `data["tree"]`) | Branch                       | Output                              | Truncation marker |
|----------------------------------------|------------------------------|-------------------------------------|-------------------|
| `dict` (non-empty)                     | existing `_walk_tree`        | structured tree                     | `"more nodes"` (counts tree nodes)   |
| `str` non-empty (after `.strip()`)     | new `_render_text_snapshot`  | line-by-line styled text (blank lines filtered) | `"more lines"` (counts non-blank input lines) |
| `list`                                 | unsupported placeholder      | dim `(unsupported snapshot type)`   | —                 |
| `None` / `""` / whitespace-only / `{}` | empty placeholder            | dim `(empty snapshot)` (only when no url/title header was emitted) | — |

The "more nodes" vs "more lines" wording divergence is **deliberate** — dict-tree truncation counts walked nodes; string truncation counts input lines. The labels reflect what was actually dropped.

Both `data["snapshot"]` and the `data["tree"]` fallback flow through the same shape dispatch: a string-valued `tree` renders via `_render_text_snapshot`, a dict-valued `tree` via `_walk_tree`.

### Tests (5)

- `test_render_string_snapshot_emits_one_text_per_line` — input `data={"success": True, "url": "https://x", "snapshot": "line1\nline2\nline3\nline4\nline5"}`; collect `renderables = list(result.renderables)`. Filter snapshot body lines with `body = [r for r in renderables if isinstance(r, Text) and r.plain.startswith("line")]` and assert `len(body) == 5` and `[t.plain for t in body] == ["line1", "line2", "line3", "line4", "line5"]`. (Avoid asserting on total renderable count — header/rule structure may evolve.)
- `test_render_string_snapshot_styles_refs_and_urls_dim` — input snapshot string contains `[ref=e1]` and `/url: "https://x"`; locate the rendered `Text` for that line and inspect `text._spans` (private attribute, but established by existing `test_landmark_roles_are_bold_cyan` at test file line 104). Assert there exists a span with `style == "dim"` whose `(start, end)` covers the `[ref=e1]` substring offsets, and another span with `style == "dim"` covering the `/url: "https://x"` substring offsets. (Spans cover the full match including brackets/quotes, by design.)
- `test_render_string_snapshot_truncates_at_max_lines` — snapshot string with `_MAX_TREE_LINES + 50` newline-separated lines; assert exactly `_MAX_TREE_LINES` content `Text` lines plus one dim truncation `Text` whose `.plain` contains `"50 more lines"`.
- `test_render_list_snapshot_shows_unsupported_placeholder` — `data={"success": True, "snapshot": ["a", "b"]}`; assert a renderable contains `"unsupported snapshot type"`.
- `test_extraction_falls_back_to_tree_when_snapshot_empty` — `data={"success": True, "snapshot": "", "tree": {"role": "document", "children": [{"role": "heading", "name": "h"}]}}`; assert `build()` renders the tree (a `Text` whose `.plain` contains `"heading"`) and **not** `(empty snapshot)`; assert `summary_line()` ends with `"(2 nodes)"`. Pins symmetry between `build()` and `summary_line()`.

---

## BRF-1.C — Fix `summary_line()` / `_count_nodes` for string snapshots

### Problem

`body_renderers/browser_snapshot.py:135`:
```python
node_count = _count_nodes(data.get("snapshot") or data.get("tree") or {})
```
`_count_nodes` (line 66) calls `node.get("children")` — `AttributeError` if `snapshot` is a string. Without this fix, the tool-block summary line crashes on every real MCP payload, mirroring the bug in `build()`.

### Fix

Make `_count_nodes` tolerant of non-dict input, and have `summary_line` count input lines when the snapshot is a string:

```python
def _count_nodes(node) -> int:
    if not isinstance(node, dict) or not node:
        return 0
    return 1 + sum(_count_nodes(c) for c in (node.get("children") or []))
```

The `not node` clause preserves the existing semantics (`{} → 0`). Without it, `_count_nodes({})` would return 1 and break `test_summary_empty_data` (existing test at line 219) which asserts `summary_line() == "snapshot"` for `data={}` (which resolves through `snapshot or {}` → `{}`).

Drop the `node: dict` annotation from the current signature (line 66) — the function now accepts arbitrary input.

In `summary_line`, replace the `node_count` line with shape-aware counting:

```python
snapshot = data.get("snapshot") or data.get("tree")
if isinstance(snapshot, str):
    node_count = sum(1 for _ in snapshot.splitlines() if _.strip())
else:
    node_count = _count_nodes(snapshot or {})
```

The `if node_count:` formatting branch downstream is unchanged. Label remains `title or url or "snapshot"`.

### Tests (2)

- `test_summary_with_string_snapshot_counts_lines` — `data={"title": "T", "snapshot": "a\nb\nc\n\nd"}`; assert summary contains `"T"` and `"(4 nodes)"` (blank lines excluded). The literal word "nodes" is retained for label consistency with the dict path; renaming the suffix is out of scope.
- `test_count_nodes_returns_zero_on_non_dict` — `_count_nodes("string")` → 0; `_count_nodes(["a"])` → 0; `_count_nodes(None)` → 0.

---

## BRF-1.D — Defensive: renderer build() never escapes exception silently

### Problem

If `build()` raises, the fallback path takes over (which is how this whole audit issue surfaced silently). The renderer should at minimum log the exception so future drift is visible.

### Fix

**Move** the entire current `build()` body (source lines 82–124, post-BRF-1.B/C edits) into a new method `_build_inner(self)` — same signature, same return type, all internal logic preserved verbatim (including the existing `try/except (json.JSONDecodeError, ValueError)` block at lines 84–88 which stays inside `_build_inner`). Replace the public `build(self)` with the wrapper shown below:

```python
def build(self):
    try:
        return self._build_inner()
    except Exception:
        _log.exception("BrowserSnapshotRenderer.build failed; falling back")
        raise

def _build_inner(self):
    # ... existing body (post-B/C) moved here verbatim ...
```

`_walk_tree` and `_render_text_snapshot` continue to be referenced as module-level names from within `_build_inner` (no local re-binding); this preserves the ability to monkeypatch them by module attribute in tests.

The `raise` is deliberate — we want to fall back to the generic renderer, but we also want a log line so the next audit catches drift without a screenshot. `_log` is already imported at module top (line 14); no new imports needed.

### Tests (1)

- `test_build_logs_and_reraises_on_internal_error` — supply a **dict**-shaped payload (e.g. `{"success": True, "snapshot": {"role": "document", "children": []}}`) so the path goes through `_walk_tree`. Define a helper that actually raises (a lambda returning a generator does NOT raise — the lambda is called, returns a generator object, and `_build_inner` discards the return without iterating):

```python
def _boom(*a, **kw):
    raise RuntimeError("boom")
monkeypatch.setattr("hermes_cli.tui.body_renderers.browser_snapshot._walk_tree", _boom)
```

Use `caplog.set_level(logging.ERROR, logger="hermes_cli.tui.body_renderers.browser_snapshot")`. Inside `pytest.raises(RuntimeError)`, call `r.build()`. After the block, filter `module_records = [r for r in caplog.records if r.name == "hermes_cli.tui.body_renderers.browser_snapshot"]`; assert `len(module_records) == 1` and `"BrowserSnapshotRenderer.build failed"` is in `module_records[0].getMessage()`. Filtering by `name` guards against unrelated ERROR logs from other modules polluting the assertion.

---

## Implementation order

**Read this section before editing.** Sections above are organised by bug topic, not implementation order — the steps below are the actual order.

1. **BRF-1.B** first — broadens `build()` to accept the real string shape. Without this, BRF-1.A's match-broadening exposes more payloads to the same fallback path (which still works via the swallow + raw-JSON dump) and would not improve user-visible output.
2. **BRF-1.C** — fix `summary_line` / `_count_nodes` symmetrically. Doing this immediately after B keeps both rendering paths consistent.
3. **BRF-1.A** — broaden tool-name match. After B+C, broadening match-coverage actually improves output for the new namespaced names.
4. **BRF-1.D** — defensive logging; lands last as a small follow-up so internal failures during the prior steps surface during dev.

---

## Out of scope

- Same MCP-namespace fix for `browser_navigate.py` / `browser_console.py` (track as follow-up `BRF-2` if grep shows the same pattern).
- Restructured renderer for non-snapshot browser tools.
- Changing the upstream playwright MCP server to emit dict-shaped snapshots instead of strings.
- Renaming the `"(N nodes)"` summary suffix to differentiate lines vs nodes — kept identical to avoid churn in summary-line consumers.
