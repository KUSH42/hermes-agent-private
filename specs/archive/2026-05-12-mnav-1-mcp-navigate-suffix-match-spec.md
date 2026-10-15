# body_renderers — MNAV-1 BrowserNavigateRenderer MCP suffix-match Spec

**Status:** IMPLEMENTED (2026-05-12)
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** H1 from `/home/xush/.hermes/2026-05-12-tool-body-ux-audit.md`
**Test file:** `tests/tui/test_br_navigate_renderer.py` (+ invariant gate in `tests/tui/test_invariants.py`)
**Estimated tests:** 7 (6 in test_br_navigate_renderer.py + 1 invariant)

---

## Summary

`BrowserNavigateRenderer.can_render()` currently uses exact-string match against
`_NAV_TOOLS | _ACTION_TOOLS`. MCP-wrapped tool names like
`mcp__playwright__browser_navigate` therefore fall through to `JsonRenderer`,
which dumps the raw JSON body as a single line with visible `\n` / `\"` escape
sequences — the H1 finding in the 2026-05-12 tool-body UX audit.
`BrowserSnapshotRenderer` already does suffix matching (BRF-1, 2026-05-12);
this spec ports the same pattern to navigate/action tools and adds an
invariant gate (ILBR-2) so future browser renderers cannot regress.

---

## MNAV-1 — Match MCP-wrapped browser_navigate / action tool names

### Problem

`hermes_cli/tui/body_renderers/browser_navigate.py` L44–46:

```python
@classmethod
def can_render(cls, cls_result, payload) -> bool:
    return getattr(payload, "tool_name", "") in (_NAV_TOOLS | _ACTION_TOOLS)
```

For `payload.tool_name == "mcp__playwright__browser_navigate"` this returns
`False`. Registry order (`__init__.py` L77–81) places `JsonRenderer` after the
browser renderers, so the MCP-wrapped payload is rendered as raw JSON.

`BrowserSnapshotRenderer` (L113–119 of `browser_snapshot.py`) already solves
this:

```python
_SNAPSHOT_SUFFIX_TOKENS = ("browser_snapshot",)

@classmethod
def can_render(cls, cls_result, payload) -> bool:
    name = (getattr(payload, "tool_name", "") or "").lower()
    return any(
        name == tok or name.endswith(f"__{tok}")
        for tok in _SNAPSHOT_SUFFIX_TOKENS
    )
```

### Fix

Convert `_NAV_TOOLS` and `_ACTION_TOOLS` from `frozenset` to `tuple` of suffix
tokens (the set semantics are unused — membership is the only operation) and
rewrite `can_render()` to mirror snapshot's pattern. Keep the two groups
distinct because `build()` and `summary_line()` already dispatch on group
membership via `in _NAV_TOOLS` / `in _ACTION_TOOLS`; preserve those checks as
suffix tests via a small helper, or keep the existing `tool_name in _NAV_TOOLS`
membership semantics by introducing a normaliser.

Preferred minimal change: keep `_NAV_TOOLS` and `_ACTION_TOOLS` as `frozenset`
of bare tokens, add a module-level `_strip_mcp_prefix()` helper, and call it at
every site that consults `tool_name` for group dispatch.

Before:

```python
_NAV_TOOLS = frozenset({"browser_navigate", "browser_back"})
_ACTION_TOOLS = frozenset({"browser_click", "browser_type",
                          "browser_scroll", "browser_press"})

@classmethod
def can_render(cls, cls_result, payload) -> bool:
    return getattr(payload, "tool_name", "") in (_NAV_TOOLS | _ACTION_TOOLS)
```

After:

```python
_NAV_TOOLS = frozenset({"browser_navigate", "browser_back"})
_ACTION_TOOLS = frozenset({"browser_click", "browser_type",
                          "browser_scroll", "browser_press"})

def _strip_mcp_prefix(tool_name: str) -> str:
    """Return the bare tool token; strips `mcp__<server>__` if present."""
    name = (tool_name or "").lower()
    if "__" in name:
        return name.rsplit("__", 1)[-1]
    return name

@classmethod
def can_render(cls, cls_result, payload) -> bool:
    tok = _strip_mcp_prefix(getattr(payload, "tool_name", ""))
    return tok in _NAV_TOOLS or tok in _ACTION_TOOLS
```

Update `build()`, `_build_action()`, and `summary_line()` to normalise via
`_strip_mcp_prefix(self.payload.tool_name)` before the existing
`in _NAV_TOOLS` / `in _ACTION_TOOLS` / `verb_map.get(tool_name, ...)` lookups.
The verb-map keys stay bare (`"browser_click"` etc.); the normaliser feeds
them.

### Behavior table

| `payload.tool_name`                              | `can_render()` | Reason |
|--------------------------------------------------|----------------|--------|
| `"browser_navigate"`                             | `True`         | native nav match |
| `"browser_click"`                                | `True`         | native action match |
| `"mcp__playwright__browser_navigate"`            | `True`         | suffix match after `__` |
| `"mcp__playwright__browser_click"`               | `True`         | suffix match after `__` |
| `"mcp__chromium__browser_back"`                  | `True`         | suffix match after `__` |
| `"browser_snapshot"`                             | `False`        | not in nav/action sets (snapshot renderer owns it) |
| `"mcp__playwright__browser_snapshot"`            | `False`        | same — different renderer |
| `""`                                             | `False`        | empty payload |
| `"some__unrelated__tool"`                        | `False`        | `__` present but suffix not in sets |
| `"BROWSER_NAVIGATE"`                             | `True`         | lowercased before lookup |

### Tests (6 in test_br_navigate_renderer.py)

Add a new test class `TestMNAV1McpSuffixMatch`:

- `test_native_navigate_matches` — `can_render` returns `True` for
  `"browser_navigate"` payload.
- `test_mcp_wrapped_navigate_matches` — `can_render` returns `True` for
  `"mcp__playwright__browser_navigate"` and the rendered body contains the URL
  / title / status (i.e. went through `_build_nav`, not raw JSON).
- `test_mcp_wrapped_action_matches` — `can_render` returns `True` for
  `"mcp__playwright__browser_click"` and the rendered body shows the action
  verb ("Clicked"), proving `_build_action` dispatch survived the prefix.
- `test_unrelated_tool_does_not_match` — `can_render` returns `False` for
  `"bash"`, `"Read"`, `"some__unrelated__tool"`, and `""`.
- `test_snapshot_suffix_not_claimed` — `can_render` returns `False` for
  `"mcp__playwright__browser_snapshot"` (boundary with BRF-1 renderer).
- `test_registry_priority_over_json` — using the live `RENDERER_REGISTRY`,
  resolve a payload with `tool_name="mcp__playwright__browser_navigate"` and
  assert the selected renderer is `BrowserNavigateRenderer`, not
  `JsonRenderer`.

Payload construction follows the existing `_payload()` helper in
`test_br_navigate_renderer.py`. `can_render()` calls additionally require a
`ClassificationResult`; add a `_cls_json()` helper following the snapshot
test pattern (`ClassificationResult(kind=ResultKind.JSON, confidence=1.0)`
from `test_br_snapshot_renderer.py:28`). No mounted DOM required.

---

## ILBR-2 — MCP-prefix coverage gate for browser renderers

### Problem

ILBR-1 only checks `render_header=True` for browser specs. There is no
invariant ensuring that browser body-renderer `can_render()` predicates accept
MCP-wrapped tool names — that is exactly how H1 slipped in for
`BrowserNavigateRenderer`.

### Fix

Add `TestILBR2` to `tests/tui/test_invariants.py`. The gate is scoped to
**only the two renderers that have suffix-match implemented: `BrowserNavigateRenderer`
and `BrowserSnapshotRenderer`**. `BrowserConsoleRenderer` uses bare exact-match
(`_CONSOLE_TOOLS = frozenset({"browser_console"})` at `browser_console.py:15`,
`can_render` at line 42) and is not fixed by this spec; it is excluded from
ILBR-2 to avoid a permanently red gate. A follow-on spec (MCONSOLE-1) must
add suffix-match to console and expand ILBR-2's scope.

The gate uses a hard-coded parametrize list of `(renderer_class, bare_token)`
pairs rather than introspecting module-level constants (constant names are
inconsistent across renderers: navigate has `_NAV_TOOLS` + `_ACTION_TOOLS`,
snapshot has `_SNAPSHOT_SUFFIX_TOKENS`). Hard-coding is explicit and fails
loudly when a new renderer is added without a companion ILBR-2 entry.

```python
import pytest
import types
from hermes_cli.tui.body_renderers.browser_navigate import BrowserNavigateRenderer
from hermes_cli.tui.body_renderers.browser_snapshot import BrowserSnapshotRenderer
from hermes_cli.tui.tool_payload import ResultKind, ClassificationResult

_ILBR2_CASES = [
    (BrowserNavigateRenderer, "browser_navigate"),
    (BrowserNavigateRenderer, "browser_back"),
    (BrowserNavigateRenderer, "browser_click"),
    (BrowserNavigateRenderer, "browser_type"),
    (BrowserNavigateRenderer, "browser_scroll"),
    (BrowserNavigateRenderer, "browser_press"),
    (BrowserSnapshotRenderer, "browser_snapshot"),
]

class TestILBR2:
    """ILBR-2: BrowserNavigateRenderer and BrowserSnapshotRenderer must accept
    MCP-wrapped tool names (`mcp__<server>__<tok>`) for every bare tok they
    claim natively. BrowserConsoleRenderer excluded pending MCONSOLE-1.
    Prevents H1-class regressions where MCP payloads fall through to
    JsonRenderer."""

    @pytest.mark.parametrize("renderer_cls,tok", _ILBR2_CASES)
    def test_ilbr_2_browser_renderers_accept_mcp_prefix(self, renderer_cls, tok):
        cls_result = ClassificationResult(kind=ResultKind.JSON, confidence=1.0)
        mcp_payload = types.SimpleNamespace(
            tool_name=f"mcp__playwright__{tok}", output_raw="{}"
        )
        assert renderer_cls.can_render(cls_result, mcp_payload), (
            f"ILBR-2: {renderer_cls.__name__} must match mcp__playwright__{tok}"
        )
```

### Tests (1 in test_invariants.py)

- `test_ilbr_2_browser_renderers_accept_mcp_prefix` — parametrised over the
  7 `(renderer_class, bare_token)` pairs above; for each, asserts
  `Renderer.can_render(ClassificationResult(...), mcp_payload)` is `True`.

---

## Implementation order

1. **MNAV-1** then **ILBR-2** — single landing. Fix `browser_navigate.py`,
   then add the invariant that pins the contract. Both ship in one PR so the
   gate is green from the start.

---

## Test file layout

```python
# tests/tui/test_br_navigate_renderer.py — append
class TestMNAV1McpSuffixMatch: ...   # 6 tests

# tests/tui/test_invariants.py — append after TestILBR1
class TestILBR2: ...                 # 1 parametrised test
# Total new: 7
```

Navigate tests use `types.SimpleNamespace` payloads + a `_cls_json()` helper
(see snapshot pattern). The registry-priority test uses the live
`RENDERER_REGISTRY`. ILBR-2 uses the hard-coded pairs from `_ILBR2_CASES`.
No mounted DOM.
