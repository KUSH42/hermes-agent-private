# Browser Snapshot Accessibility-Tree Renderer — Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** browser_snapshot phase-C accessibility-tree display
**Test file:** `tests/tui/test_br_snapshot_renderer.py`
**Estimated tests:** 18

---

## Summary

`browser_snapshot` returns a JSON envelope containing a nested accessibility tree (role /
name / children hierarchy) representing the live page state. Currently it lands in
`TextRenderer` as `UNKNOWN` category and renders as a raw JSON blob, making it near-
unreadable.

This spec introduces `BrowserSnapshotRenderer` — a phase-C renderer that:
1. Wires `browser_snapshot` and `browser_get_images` into `ToolCategory.WEB`.
2. Parses the accessibility tree and renders a depth-indented, role-badged tree, with
   landmark roles (heading / button / link) visually highlighted.
3. Provides a COMPACT `summary_line` showing page title + node count.

---

## BR-SNAP-1 — Category registration for snapshot tools

### Problem

`browser_snapshot` and `browser_get_images` have no `url` argument and no explicit
`ToolSpec`. Both fall through to `ToolCategory.UNKNOWN` and use `TextRenderer`.

### Fix

In `hermes_cli/tui/tool_category.py`, call `register_tool()` at module level (alongside
the existing explicit registrations):

```python
register_tool(ToolSpec(name="browser_snapshot",   category=ToolCategory.WEB))
register_tool(ToolSpec(name="browser_get_images", category=ToolCategory.WEB))
```

`ToolSpec.name` is a required first field; no `input_key` parameter exists on `ToolSpec`.
`primary_arg` can be added later if URL extraction is needed; omit for now.

### Tests (2)

- `test_snapshot_categorises_as_web` — `spec_for("browser_snapshot")` → `ToolCategory.WEB`
- `test_get_images_categorises_as_web` — `spec_for("browser_get_images")` → `ToolCategory.WEB`

---

## BR-SNAP-2 — BrowserSnapshotRenderer class

### Problem

Raw JSON accessibility tree is unreadable. Key page info (title, URL, interactive
elements) is buried inside deeply nested `children` arrays.

### Fix

Add `hermes_cli/tui/body_renderers/browser_snapshot.py`:

```python
import json

from rich.console import Group
from rich.rule import Rule
from rich.text import Text

from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.tool_payload import ResultKind
from hermes_cli.tui.services.tools import ToolCallState

_SNAPSHOT_TOOLS = frozenset({"browser_snapshot"})

# Roles that get visual emphasis
_LANDMARK_ROLES = frozenset({
    "heading", "button", "link", "textbox", "checkbox", "combobox",
    "listitem", "row", "columnheader",
})

# Roles whose children are skipped (text nodes, decorative wrappers)
_LEAF_ROLES = frozenset({"text", "StaticText", "img", "image", "LineBreak"})


class BrowserSnapshotRenderer(BodyRenderer):
    kind = ResultKind.JSON
    supports_streaming = False
    # accepted_phases defaults to frozenset() which accepts() treats as {COMPLETING, DONE}
    footer_entries = (("y", "copy"),)
    truncation_bias = "priority"
    kind_icon = "📸"

    @classmethod
    def can_render(cls, cls_result, payload) -> bool:
        return (
            cls_result.kind == ResultKind.JSON
            and getattr(payload, "tool_name", "") in _SNAPSHOT_TOOLS
        )

    def build(self) -> "RenderableType":
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return Text(raw)

        success = bool(data.get("success", True))
        url     = data.get("url") or ""
        title   = data.get("title") or data.get("page_title") or ""
        snapshot = data.get("snapshot") or data.get("tree") or {}

        group = []

        # Header: URL + title
        if url or title:
            hdr = Text()
            if url:
                hdr.append(f"🌐 {url}", style="link")
            if title:
                hdr.append(f"  —  {title}" if url else title, style="bold")
            group.append(hdr)
            group.append(Rule(style="dim"))

        if not success:
            err = data.get("error") or "(snapshot failed)"
            group.append(Text(f"✗ {err}", style="red"))
            return Group(*group)

        # Accessibility tree
        if snapshot:
            lines = []
            _walk_tree(snapshot, lines, depth=0)
            group.extend(lines[:_MAX_TREE_LINES])
            if len(lines) > _MAX_TREE_LINES:
                group.append(Text(
                    f"  … {len(lines) - _MAX_TREE_LINES} more nodes",
                    style="dim"
                ))
        elif not group:
            group.append(Text("(empty snapshot)", style="dim"))

        return Group(*group)

    def summary_line(self, *, density=None, cls_result=None) -> str:
        raw = getattr(self.payload, "output_raw", "") or ""
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            # summary_line is display-only; malformed payload is a safe fallback
            return "(snapshot)"
        title = data.get("title") or data.get("page_title") or ""
        url   = data.get("url") or ""
        node_count = _count_nodes(data.get("snapshot") or data.get("tree") or {})
        label = title or url or "snapshot"
        if node_count:
            return f"{label[:50]}  ({node_count} nodes)"
        return label[:60]
```

Tree-walk helpers (module-level in same file):

```python
_MAX_TREE_LINES = 200
_INDENT = "  "


def _walk_tree(node: dict, out: list, depth: int) -> None:
    """Recursively render an a11y tree node into Rich Text lines."""
    role = node.get("role") or node.get("type") or "?"
    name = node.get("name") or node.get("text") or ""
    href = node.get("href") or node.get("url") or ""

    indent = _INDENT * depth
    line = Text(no_wrap=True)
    line.append(indent)

    if role in _LANDMARK_ROLES:
        line.append(f"[{role}]", style="bold cyan")
        if name:
            line.append(f" {name}", style="bold")
    elif role in _LEAF_ROLES:
        if name:
            line.append(name, style="dim")
        else:
            return  # skip invisible leaf
    else:
        line.append(f"[{role}]", style="dim")
        if name:
            line.append(f" {name}")

    if href:
        line.append(f"  → {href}", style="dim link")

    out.append(line)

    if role not in _LEAF_ROLES:
        for child in node.get("children") or []:
            _walk_tree(child, out, depth + 1)


def _count_nodes(node: dict) -> int:
    if not node:
        return 0
    return 1 + sum(_count_nodes(c) for c in (node.get("children") or []))
```

### Behavior table

| Condition                         | Display                                          |
|-----------------------------------|--------------------------------------------------|
| success=True, tree present        | header + rule + tree with role badges            |
| success=False                     | header (if url/title) + `✗ <error>`              |
| success=True, no tree             | header + `(empty snapshot)`                      |
| tree > _MAX_TREE_LINES            | first 200 lines + `… N more nodes` dim           |
| landmark role (heading/link)      | `[heading]` cyan bold + name bold                |
| leaf role (text/StaticText)       | name dim, skipped entirely if no name            |
| link with href                    | `  → url` dim appended                           |
| malformed JSON                    | raw text passthrough                             |

### Tests (10)

- `test_success_renders_header_and_tree` — URL + title in header, tree lines follow
- `test_failure_shows_error` — success=False → `✗ <error>` rendered
- `test_empty_snapshot_shows_placeholder` — no tree key → `(empty snapshot)`
- `test_landmark_roles_are_bold_cyan` — heading/button/link styled with bold cyan
- `test_leaf_text_node_dim` — StaticText styled dim, no children descended
- `test_leaf_without_name_skipped` — unnamed text leaf not appended to out
- `test_href_appended_to_link` — link node with href → `→ url` at end of line
- `test_tree_truncated_at_max` — >200 nodes → 200 lines + ellipsis line
- `test_can_render_only_for_snapshot` — can_render False for other tools
- `test_malformed_json_passthrough` — non-JSON → raw Text, no exception

---

## BR-SNAP-3 — COMPACT summary_line

### Problem

`summary_line()` documented in BR-SNAP-2. Additional contract: node count must
be zero-safe, and URL must be elided to 50 chars max.

### Fix

Already covered in `BrowserSnapshotRenderer.summary_line()` above.
This issue tracks dedicated tests.

### Tests (6)

- `test_summary_with_title_and_nodes` — `"Example Domain  (7 nodes)"`
- `test_summary_no_title_uses_url` — URL elided to 50 chars
- `test_summary_url_elided` — URL longer than 50 chars is truncated
- `test_summary_no_snapshot_key` — node count 0, no crash
- `test_summary_empty_data` — returns `"(snapshot)"` gracefully
- `test_summary_malformed_json` — returns `"(snapshot)"` gracefully

---

## Files Changed

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_category.py` | Add two `register_tool()` calls (BR-SNAP-1) |
| `hermes_cli/tui/body_renderers/browser_snapshot.py` | **New** — `BrowserSnapshotRenderer`, `_walk_tree`, `_count_nodes`, module constants |
| `hermes_cli/tui/body_renderers/__init__.py` | Import `BrowserSnapshotRenderer`; insert into `REGISTRY` **before `JsonRenderer`** so its `can_render()` takes priority over the generic JSON renderer |
| `tests/tui/test_br_snapshot_renderer.py` | **New** — 18 tests across 3 classes |

---

## Implementation Plan

1. Add `register_tool()` calls in `hermes_cli/tui/tool_category.py` (BR-SNAP-1).
2. Create `hermes_cli/tui/body_renderers/browser_snapshot.py` with module constants
   (`_SNAPSHOT_TOOLS`, `_LANDMARK_ROLES`, `_LEAF_ROLES`, `_MAX_TREE_LINES`, `_INDENT`),
   helper functions (`_walk_tree`, `_count_nodes`), and `BrowserSnapshotRenderer` class
   (BR-SNAP-2 + BR-SNAP-3).
3. In `hermes_cli/tui/body_renderers/__init__.py`: import `BrowserSnapshotRenderer` and
   insert it into `REGISTRY` immediately before `JsonRenderer`. This is required because
   `JsonRenderer.can_render()` accepts any `ResultKind.JSON` payload without checking
   `tool_name`; position determines priority.
4. Write `tests/tui/test_br_snapshot_renderer.py` (all 18 tests).

---

## Test file layout

```python
# tests/tui/test_br_snapshot_renderer.py

class TestCategoryRegistration:         # 2 tests  (BR-SNAP-1)
class TestBrowserSnapshotRenderer:      # 10 tests (BR-SNAP-2)
class TestSummaryLine:                  # 6 tests  (BR-SNAP-3)
# Total: 18 tests
```

All tests construct `BrowserSnapshotRenderer` directly with `types.SimpleNamespace`
payloads. No mounted DOM required. Tree fixtures are plain Python dicts.
