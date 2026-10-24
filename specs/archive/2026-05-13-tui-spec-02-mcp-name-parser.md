# TUI Spec 02 — Unify MCP tool-name parsing

**Date:** 2026-05-13
**Status:** IMPLEMENTED (2026-05-13)
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (ARC-2, STR-17)
**Severity:** HIGH

---

## 1. Problem

Three independent parsers process the `mcp__<server>__<tool>` shape:

| Site                                          | Function                | Method                              | Casing       |
|-----------------------------------------------|-------------------------|-------------------------------------|--------------|
| `tool_category.py:177`                        | `_MCP_NAME_RE` + `_parse_mcp_name`| full regex with server/tool groups | Case-sensitive |
| `tool_result_parse.py:875`                    | `_mcp_server_name`      | `name.split("__")[1]` slicing       | Case-sensitive |
| `body_renderers/browser_navigate.py:29`       | `_strip_mcp_prefix`     | `rsplit("__", 1)` + `.lower()` on ENTIRE name | Lowercased (always) |

The `browser_navigate.py` implementation also incorrectly lowercases plain (non-MCP) tool names
and strips any `__` separator, not only the `mcp__<server>__` prefix — so `bash__v2` would become
`v2` instead of `bash__v2`.

Inconsistent recovery is exactly what MNAV-1 and TAUD-11 had to retrofit. New consumers will pick
whichever they grep for first, and the inconsistency compounds.

A separate STR-17 finding: `MCPBodyRenderer.finalize` (streaming.py:732–735) reads
`"il-tbf2-exempt"` from `self.payload.output_raw[:200]`. Substring-match in payload content is
fragile — user-controlled MCP prose containing the literal string can silently disable JSON
unwrapping. The fix moves the opt-out flag to `ToolSpec` (the static registry entry), which is
not user-controlled.

## 2. Fix

### 2a. New public helpers in `tool_category.py`

Add three public functions immediately after `_parse_mcp_name` (line 182). No new regex is
introduced. Call chain: `parse_mcp_name` delegates to `_parse_mcp_name`; `strip_mcp_prefix` and
`is_mcp_name` each call `parse_mcp_name`. `_parse_mcp_name` is kept for internal use (also called
at line 450 by `_derive_mcp_spec`; do not remove or rename).

```python
def parse_mcp_name(name: str) -> tuple[str, str] | None:
    """Return (server, tool) for a canonical mcp__<server>__<tool> name, else None.

    Casing is preserved — no .lower() applied.  The server token matches
    [A-Za-z0-9_.-]+ and the tool token is everything after the second `__`.
    """
    return _parse_mcp_name(name)

def strip_mcp_prefix(name: str) -> str:
    """Return the <tool> part of mcp__<server>__<tool>, else return name unchanged.

    Only strips when the full MCP pattern matches.
    Casing is preserved.  Does NOT strip partial or non-MCP `__` separators.
    """
    parsed = parse_mcp_name(name)
    return parsed[1] if parsed else name

def is_mcp_name(name: str) -> bool:
    """Return True iff name matches the canonical mcp__<server>__<tool> shape."""
    return parse_mcp_name(name) is not None
```

Add all three to `__all__` in `tool_category.py` (the list starting at line 548).

### 2b. Replace callers at the three legacy sites

**`tool_result_parse.py:875` — `_mcp_server_name`**

`tool_result_parse.py` already imports `from hermes_cli.tui.tool_category import ToolCategory as _TC`
at the module top level (line 18). Extend that same import to include `parse_mcp_name`:

```python
from hermes_cli.tui.tool_category import ToolCategory as _TC, parse_mcp_name as _parse_mcp_name
```

No circular-import risk: `tool_category.py` does not import `tool_result_parse.py`.

Then replace the `name.split("__")` slicing body of `_mcp_server_name` (lines 880–883) with:

```python
parsed = _parse_mcp_name(name)
if parsed:
    return parsed[0]
return "?"
```

The provenance-check branch (lines 876–878, `prov.startswith("mcp:")`) is unaffected.

**`body_renderers/browser_navigate.py:29` — `_strip_mcp_prefix`**

Add a module-level import at the top of `browser_navigate.py`:

```python
from hermes_cli.tui.tool_category import strip_mcp_prefix as _canonical_strip_mcp_prefix
```

Then replace the entire `_strip_mcp_prefix` function body (lines 30–33) with:

```python
def _strip_mcp_prefix(tool_name: str) -> str:
    """Return the bare tool token; strips `mcp__<server>__` if present."""
    return _canonical_strip_mcp_prefix(tool_name or "").lower()
```

Rationale for keeping `.lower()` here: all three call sites in this file compare the result
against `_NAV_TOOLS` and `_ACTION_TOOLS`, which are lowercase sets (`"browser_navigate"`,
`"browser_click"`, etc.). The lowercasing is a presentation concern of this file, not a concern
of the shared parser. Keeping `.lower()` local preserves `can_render` / `build` behaviour.

Pre-landing check: confirm `_NAV_TOOLS` (line 16) and `_ACTION_TOOLS` (line 21) contain only
lowercase strings.

### 2c. Fix STR-17 — move opt-out flag from payload prose to `ToolSpec`

**`tool_category.py` — `ToolSpec` dataclass (starting at line 96)**

Add a new field after `terminal_inline: bool = False` (line 121):

```python
# Rendering opt-outs
disable_finalize_json: bool = False
# When True, MCPBodyRenderer.finalize() returns None immediately, preserving the
# raw streamed output.  Set on static ToolSpec registry entries only; never
# derived from payload content.
```

Placing it after all existing fields avoids dataclass field-ordering errors. Do NOT add it to
`__post_init__` validation — it requires no validation.

**`body_renderers/streaming.py:721` — `MCPBodyRenderer.finalize`**

Replace the payload-prose substring check (lines 732–735) with a ToolSpec field lookup:

```python
# STR-17: read opt-out from static ToolSpec, not from payload content.
from hermes_cli.tui.tool_category import spec_for
_spec = spec_for(self.payload.tool_name) if self.payload else None
if _spec is not None and _spec.disable_finalize_json:
    return None
```

`spec_for` is already exported from `tool_category.py` (see `__all__`). The call is inside
`finalize()`, which only runs after streaming completes — the import cost is acceptable.

No existing static `ToolSpec` entries currently set `disable_finalize_json`. The field exists for
future use by implementers who need to register an MCP tool that should preserve raw streaming
output. No existing spec entries need updating.

## 3. Scope

### In scope
- `tool_category.py` — add 3 public functions; add `disable_finalize_json` field to `ToolSpec`;
  add new functions to `__all__`.
- `tool_result_parse.py:875` (`_mcp_server_name`) — replace `split("__")` slicing.
- `body_renderers/browser_navigate.py:29` (`_strip_mcp_prefix`) — replace body.
- `body_renderers/streaming.py:732–735` (`MCPBodyRenderer.finalize`) — replace payload-prose
  substring check with `spec_for` lookup.
- `tests/tui/test_mcp_name_parser.py` — new test file (pure-unit, no Textual pilot needed).
- `tests/tui/test_invariants.py` — add `TestILMCP1` gate class.

### Out of scope
- The private `_parse_mcp_name` at `tool_category.py:180` — keep as-is (also used at line 450
  by `_derive_mcp_spec`; do not remove).
- `tool_payload.py` — no changes (the `spec` is looked up at finalize-time, not stored).
- `tool_category.py:450` (`_derive_mcp_spec`) — already calls `_parse_mcp_name`; no change.
- Any renderer other than `MCPBodyRenderer`.

## 4. Implementation Order

1. Add `parse_mcp_name`, `strip_mcp_prefix`, `is_mcp_name` to `tool_category.py` (2a).
2. Add `disable_finalize_json` to `ToolSpec` (2c — first half).
3. Update `__all__` in `tool_category.py` for the three new functions.
4. Update `tool_result_parse.py:875` (2b — first site).
5. Update `body_renderers/browser_navigate.py:29` (2b — second site).
6. Update `body_renderers/streaming.py:721` (2c — second half). Must be after step 2.
7. Write tests (section 5).
8. Add invariant gate (section 6).

Steps 1–3 must precede steps 4–6 (callers depend on the helpers existing).

## 5. Tests (`tests/tui/test_mcp_name_parser.py`)

This file is pure-unit (no Textual `run_test` / pilot required). Import directly from
`hermes_cli.tui.tool_category` and `hermes_cli.tui.body_renderers.streaming`.

- **B1** — `parse_mcp_name("mcp__github__create_issue")` returns `("github", "create_issue")`.
- **B2** — `parse_mcp_name("mcp__server-with-dashes__tool_name")` returns
  `("server-with-dashes", "tool_name")`.
- **B3** — `parse_mcp_name("not_mcp")` returns `None`.
- **B4** — `parse_mcp_name("mcp__only")` returns `None` (only one `__` separator, no tool part).
- **B5** — `strip_mcp_prefix("mcp__github__create_issue")` returns `"create_issue"`.
- **B6** — `strip_mcp_prefix("plain_tool")` returns `"plain_tool"` (unchanged).
- **B7** — `strip_mcp_prefix("bash__v2")` returns `"bash__v2"` (not a valid MCP name; unchanged,
  no stripping of partial `__` separators).
- **B8** — `parse_mcp_name` preserves source casing: `parse_mcp_name("mcp__GitHub__CreateIssue")`
  returns `("GitHub", "CreateIssue")`.
- **B9** — `is_mcp_name("mcp__github__create_issue")` returns `True`.
- **B10** — `is_mcp_name("bash")` returns `False`.
- **B11** — `MCPBodyRenderer.finalize` with `spec.disable_finalize_json=True` returns `None`
  regardless of payload content. Setup: construct a `ToolSpec` with `disable_finalize_json=True`;
  patch `hermes_cli.tui.tool_category.spec_for` (the source module, because `finalize` uses a
  local import that resolves through the source) to return it; call
  `renderer.finalize(["some json content"])` and assert `result is None`.
- **B12** — STR-17 regression guard. Setup: patch `hermes_cli.tui.tool_category.spec_for`
  to return a `ToolSpec` with `disable_finalize_json=False` (default). Call
  `renderer.finalize(["il-tbf2-exempt somedata"])`. Assert execution reaches
  `select_body_renderable`: because `"il-tbf2-exempt somedata"` is not valid JSON, the JSON-parse
  path raises `JSONDecodeError` and falls through; mock `select_body_renderable` in
  `hermes_cli.tui.body_renderers.fallback` and assert it was called once. This proves the old
  substring-check code path is gone.
- **B13** — `MCPBodyRenderer.finalize` with `spec_for` returning `None` (unknown tool name):
  patch `hermes_cli.tui.tool_category.spec_for` to return `None`; call
  `renderer.finalize(["not json"])` and assert it does not raise, returning either `None` or a
  renderable (the JSON-parse fallback path).

Note: B12 is the STR-17 regression guard. B11 and B12 together verify the full opt-out contract.

## 6. Invariant Gate (`tests/tui/test_invariants.py::TestILMCP1`)

AST sweep covering three rules:

1. **No duplicate MCP regex outside `tool_category.py`**: No `re.compile` call whose string
   argument contains `mcp__` outside `hermes_cli/tui/tool_category.py`.

2. **No raw `split("__")` for server extraction**: Across all Python files under
   `hermes_cli/tui/` (excluding `tool_category.py` itself), no AST node of the form
   `<expr>.split("__")` where the result is subsequently subscripted (`[0]`, `[1]`, etc.) or
   iterated to extract server/tool components. (Targets the `name.split("__")[1]` pattern; does
   not flag `split("__")` calls whose result is only tested with `len()` or `if … else`.)

3. **No payload-prose `il-tbf2-exempt` substring check**: No `"il-tbf2-exempt" in` expression
   anywhere under `hermes_cli/tui/body_renderers/`. (The flag is now on `ToolSpec`.)

## 7. Risks and Notes

- **browser_navigate lowercasing**: the `.lower()` is kept in `_strip_mcp_prefix`'s replacement
  body (not in the shared helper), so `_NAV_TOOLS` / `_ACTION_TOOLS` membership checks continue
  to work. Confirm `_NAV_TOOLS` and `_ACTION_TOOLS` are lowercase before landing.
- **MNAV-1 / browser-navigate existing tests**: should pass unchanged because the
  observable `_strip_mcp_prefix` behaviour (return lowercase bare token) is preserved.
- **`spec_for` with unknown tool name**: `spec_for` returns `None` for unregistered names. The
  `finalize` replacement must guard `if _spec is not None and _spec.disable_finalize_json`.
- **Low casing risk**: `_parse_mcp_name` (private) already works correctly; the public wrappers
  delegate to it. No regex change means no character-set regression.

## 8. Acceptance

- 13 new tests pass (B1–B13).
- `TestILMCP1` invariant gate passes (3 rules).
- Existing MNAV-1 / browser-navigate tests pass unchanged.
- Import check: `from hermes_cli.tui.tool_category import parse_mcp_name, strip_mcp_prefix, is_mcp_name` succeeds.
