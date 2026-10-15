# body_renderers — JEU-1 JSON escape unwrap for MCP Phase-C

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** H2 + H6 from `/home/xush/.hermes/2026-05-12-tool-body-ux-audit.md`
**Test files:** `tests/tui/test_renderer_registry_streaming.py`, `tests/tui/test_invariants.py`
**Estimated tests:** 12

---

## Summary

MCP-wrapped tools (`mcp__playwright__browser_navigate`, `mcp__github__search_issues`, etc.) commonly return a *stringified* JSON envelope. When their Phase-B streaming renderer is `MCPBodyRenderer`, the body is collected line-by-line during streaming and `finalize()` (the Phase-C completion step) returns `None` whenever the payload is plain JSON rather than the MCP `{"content":[{"type":"text", ...}]}` envelope. The streamed `Text.from_ansi` block stays visible with literal `\n` and `\"` escape sequences and no wrap. TFB-1's `_maybe_json_pretty()` + `_select_body_renderable()` seam in `FallbackRenderer` solves exactly this — but it is unreachable from the MCP streaming path. JEU-1 routes `MCPBodyRenderer.finalize()` through that seam so JSON payloads pretty-print (and wrap) regardless of streaming tier, and adds invariant ILTBF-2 to prevent regression.

**Note on renderer phase:** `MCPBodyRenderer` is a Phase-B (streaming) renderer (`accepted_phases = _STREAMING_PHASES`). Its `finalize()` hook is the Phase-C completion step called after streaming ends. This spec modifies `finalize()` only; the Phase-B streaming path is unchanged.

**Note on MNAV-1:** `BrowserNavigateRenderer.can_render` already strips the `mcp__playwright__` prefix via `_strip_mcp_prefix` (merged as MNAV-1). No prerequisite remains.

---

## JEU-1 — Route MCPBodyRenderer.finalize() through the fallback JSON-pretty seam

### Problem

`hermes_cli/tui/body_renderers/streaming.py` `MCPBodyRenderer.finalize()` (lines 721–735) attempts only one shape — the MCP text-envelope:

```python
def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
    import json
    joined = "\n".join(all_plain)
    try:
        obj = json.loads(joined)
        items = obj.get("content", []) if isinstance(obj, dict) else []
        texts = [
            i["text"] for i in items
            if isinstance(i, dict) and i.get("type") == "text" and "text" in i
        ]
        if texts:
            return Text("\n\n".join(texts))
    except (json.JSONDecodeError, TypeError, KeyError):
        pass
    return None
```

When the payload parses as JSON but is not a `content`-envelope (e.g. `{"success": true, "url": ..., "title": ...}` from `browser_navigate`, or `mcp__github__search_issues`), `finalize` returns `None` and the streaming-tier `Text.from_ansi` block survives — with literal `\n` and `\"` visible and `no_wrap=True`. The same payload, rendered via `FallbackRenderer._select_body_renderable()`, would yield a wrapped `Syntax("json", word_wrap=True)`.

The seam (`fallback.py:76–90`) is reachable only from `FallbackRenderer.build_widget`. `MCPBodyRenderer.finalize()` never calls it.

**Note on `all_plain` and ANSI:** `_all_plain` is assembled from ANSI-stripped lines (`plain = _strip_ansi(raw)` in `_streaming.py:299`). By the time `finalize()` is called, `joined` contains no ANSI escape sequences. No ANSI guard is needed inside `finalize()`.

### Fix

Recommendation (a): refactor `MCPBodyRenderer.finalize()` to call a shared seam that mirrors `FallbackRenderer._select_body_renderable`'s decision order. Recommendation (b) — pre-pass in registry — is rejected: it would require recomputing payload state outside the renderer and breaks the "one renderer owns one payload" invariant.

**Step 1.** Extract `_maybe_json_pretty` and the decision body of `_select_body_renderable` to module-level helpers in `body_renderers/fallback.py`:

```python
# body_renderers/fallback.py

def _maybe_json_pretty(raw: str, colors: "SkinColors") -> "Syntax | None":
    """Module-level. Extracted from FallbackRenderer._maybe_json_pretty.

    Changes from the instance method:
    - `self.colors.syntax_theme` → `colors.syntax_theme`
    - `filter_result_dict` call preserved (suppresses internal/stealth keys)
    No other changes to the body.
    """
    from rich.syntax import Syntax
    from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
    import json
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(obj, (dict, list)):
        return None
    obj = filter_result_dict(obj)
    pretty = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
    lines = pretty.splitlines()
    MAX = 200
    if len(lines) > MAX:
        pretty = "\n".join(lines[:MAX]) + f"\n  … {len(lines) - MAX} more lines"
    return Syntax(
        pretty, "json",
        theme=colors.syntax_theme,
        background_color="default",
        word_wrap=True,
    )


def select_body_renderable(
    raw: str,
    colors: "SkinColors",
    fallback_text: "Text",
) -> "ConsoleRenderable":
    """Module-level seam shared by FallbackRenderer and MCPBodyRenderer.

    Sentinel contract: returns `fallback_text` by identity (not a copy) when the
    payload is plain text (not JSON). Callers that use `selected is fallback_text`
    to detect plain-text payloads must NOT pass empty or whitespace-only `raw` —
    the empty-check branch returns a NEW `Text("(no output)")` object, which is not
    `fallback_text` by identity, breaking the sentinel. Pre-guard empty input before
    calling this function (MCPBodyRenderer.finalize does this via `if not joined.strip()`).

    Order: empty-check → JSON pretty-print (Syntax) → fallback_text (by identity).

    The _contains_ansi guard from the original FallbackRenderer._select_body_renderable
    is intentionally omitted: ANSI control characters (\x1b) are not valid JSON and
    cause json.loads to raise, so _maybe_json_pretty returns None and the seam falls
    through to fallback_text regardless. test_iltbf1_ansi_payload_exempt is unaffected.
    """
    from rich.text import Text
    if not raw.strip():
        return Text("(no output)", style=colors.muted)
    pretty = _maybe_json_pretty(raw, colors)
    if pretty is not None:
        return pretty
    return fallback_text
```

`FallbackRenderer._select_body_renderable` becomes a thin wrapper. The `_contains_ansi` branch that existed in the original is intentionally omitted from the seam (see note above); the `_contains_ansi` guard in `build_widget` (which sets `wrap_enabled`) is unrelated and is preserved unchanged.

```python
def _select_body_renderable(self):
    raw = self.payload.output_raw or ""
    return select_body_renderable(raw, self.colors, self.build())
```

Existing behaviour for `FallbackRenderer` is unchanged — `test_iltbf1_ansi_payload_exempt` passes because ANSI bytes fail `json.loads`, not because the guard is present.

**Step 2.** Update `MCPBodyRenderer.finalize()` (`streaming.py:721`):

```python
def finalize(self, all_plain: list[str], **kwargs: object) -> "ConsoleRenderable | None":
    import json
    from rich.text import Text
    from hermes_cli.tui.body_renderers.fallback import select_body_renderable

    # Preserve existing None-for-empty behaviour; also avoids Text("(no output)")
    # placeholder from the seam's empty-check branch.
    if not all_plain:
        return None

    joined = "\n".join(all_plain)
    # Guard whitespace-only all_plain (e.g. ["", " "]) — seam's empty-check would
    # return Text("(no output)") which is not fallback_text by identity, so finalize
    # would return it instead of None. Preserve existing None-for-whitespace behavior.
    if not joined.strip():
        return None

    # il-tbf2-exempt check fires first — also suppresses envelope extraction.
    raw_head = (self.payload.output_raw or "")[:200]
    if "il-tbf2-exempt" in raw_head:
        return None

    # Existing envelope-extract path (unchanged).
    try:
        obj = json.loads(joined)
        items = obj.get("content", []) if isinstance(obj, dict) else []
        texts = [
            i["text"] for i in items
            if isinstance(i, dict) and i.get("type") == "text" and "text" in i
        ]
        if texts:
            return Text("\n\n".join(texts))
    except (json.JSONDecodeError, TypeError, KeyError):  # il-ex-1-exempt: noqa: bare-except
        pass

    # JEU-1: route remaining JSON-shaped payloads through the fallback seam.
    # all_plain is ANSI-stripped (_streaming.py:299); no ANSI guard needed.
    # Use Text(joined) as fallback_text sentinel — seam returns it by identity for plain text.
    fallback_text = Text(joined)
    selected = select_body_renderable(joined, self.colors, fallback_text)
    if selected is fallback_text:
        return None  # plain text — let streaming-tier output stand
    return selected
```

`self.colors` is available on every `BodyRenderer` subclass via the lazy property in `base.py:53–58`. No `_palette_default()` or fallback needed.

### Edge cases

1. **Empty `all_plain` or whitespace-only `all_plain`.** Early-return `None` before the seam; preserves existing behaviour. The whitespace-only guard (`if not joined.strip()`) is needed because the seam's empty-check branch would otherwise return a new `Text("(no output)")` object — which is not `fallback_text` by identity — causing `finalize` to return a synthetic placeholder instead of `None`.
2. **Plain text (not JSON).** `select_body_renderable` returns `fallback_text` by identity; `finalize` returns `None`; streamed Text-from-ANSI lines remain. No regression.
3. **Multi-line JSON already pretty.** `json.loads` succeeds, `json.dumps(..., indent=2)` re-emits the canonical form. No double-pretty.
4. **MCP envelope payload.** Existing path wins before the seam is consulted. Note: `il-tbf2-exempt` fires before envelope extraction — an MCP envelope with the exempt token in `output_raw[:200]` returns `None`. This is intentional: explicit opt-out overrides all rendering.
5. **`il-tbf2-exempt` marker** in `self.payload.output_raw` (first 200 chars): `finalize` returns `None` immediately. Lets specific renderers opt out without removing the gate.

### Behavior table

The empty guard and exempt check fire first (before envelope extraction). Rows are in code precedence order (top wins).

| Payload shape | `all_plain` empty? | `il-tbf2-exempt`? | Envelope match? | `finalize` returns | Wrap |
|---|---|---|---|---|---|
| Any payload | yes or whitespace-only | — | — | `None` | streamed |
| Any payload | no | yes | — | `None` | streamed |
| MCP content envelope | no | no | yes | `Text(...)` (existing) | n/a |
| `{"success": true, "url": "..."}` | no | no | no | `Syntax("json", word_wrap=True)` | yes |
| `{"error": "...", "trace": "..."}` | no | no | no | `Syntax("json", word_wrap=True)` | yes |
| Plain text | no | no | no | `None` | streamed |
| Already-pretty JSON | no | no | no | `Syntax("json", word_wrap=True)` (canonical) | yes |

### Tests (11)

**Test factory.** Tests that construct `MCPBodyRenderer` directly need a new helper (no existing `_make_mcp_renderer` in `test_invariants.py`). Add alongside `_make_fallback_renderer` at line 2998:

```python
def _make_mcp_renderer(output_raw: str):
    from hermes_cli.tui.body_renderers.streaming import MCPBodyRenderer
    from hermes_cli.tui.tool_category import ToolCategory
    from hermes_cli.tui.tool_payload import ToolPayload, ClassificationResult, ResultKind
    payload = ToolPayload(
        tool_name="mcp__test__tool",
        category=ToolCategory.MCP,
        args={},
        input_display=None,
        output_raw=output_raw,
    )
    cls_result = ClassificationResult(kind=ResultKind.TEXT, confidence=1.0)
    return MCPBodyRenderer(payload=payload, cls_result=cls_result, app=None)
```

All 12 tests use `MCPBodyRenderer` directly (via `_make_mcp_renderer`), except test 11 which calls `select_body_renderable` directly. No full app mount; no pilot.

**In `tests/tui/test_renderer_registry_streaming.py`** (new class `TestJEU1MCPFinalize`, 10 tests):
- `test_jeu1_nav_json_payload_pretty_prints` — `MCPBodyRenderer.finalize` with `{"success":true,"url":"https://x","title":"T"}` → `Syntax` with lexer `"json"` and `word_wrap is True`. Direct unit test; not a routing test.
- `test_jeu1_nav_long_payload_wraps_not_truncated` — payload with 300-char `title`; rendered at width=80 yields >1 line and final line is not "…"-truncated.
- `test_jeu1_mcp_github_json_routes_through_seam` — `{"items":[{"title":"T","url":"U"}]}` → `Syntax`.
- `test_jeu1_plain_text_returns_none` — `"hello world"` → `None`.
- `test_jeu1_already_pretty_no_double_pretty` — pre-indented JSON in → canonical indent-2 JSON out; idempotent under a second pass.
- `test_jeu1_exempt_marker_skips_seam` — `output_raw` begins `"il-tbf2-exempt"` → `None`.
- `test_jeu1_empty_all_plain_returns_none` — `all_plain=[]` → `None`.
- `test_jeu1_whitespace_only_all_plain_returns_none` — `all_plain=[" ", "\t", ""]` → `None` (not `Text("(no output)")` from the seam's empty-check branch).
- `test_jeu1_envelope_still_wins` — valid MCP `content`-envelope → `Text`, not `Syntax`.
- `test_jeu1_select_body_renderable_returns_fallback_by_identity` — calls `select_body_renderable(non_json_raw, colors, sentinel)` directly; asserts `result is sentinel` (covers the identity-sentinel contract at the seam level).

**In `tests/tui/test_invariants.py`** (new class `TestILTBF2MCPJsonRouting`, 2 parametrised tests):
- `test_iltbf2_mcp_phase_c_routes_json_through_seam` — parametrised over `[mcp__github__search_issues, mcp__github__create_issue, mcp__playwright__browser_screenshot]` × `[json_dict, json_list]`; asserts `MCPBodyRenderer.finalize(...)` returns `Syntax` (not `None`, not `Text`) for non-envelope JSON. Tool names confirmed as MCP-category (no dedicated renderer): `browser_screenshot` has no entry in `_SEED_SPECS` and falls to `ToolCategory.MCP` via `_derive_mcp_spec`.
- `test_iltbf2_exempt_marker_honoured` — same, `output_raw` prefixed `"il-tbf2-exempt"` → `None`.

---

## ILTBF-2 — Invariant gate

**Statement.** Any call to `MCPBodyRenderer.finalize()` where `all_plain` is non-empty and non-whitespace-only, `all_plain` joins to a valid JSON `dict` / `list` that does **not** match the MCP content-envelope pattern (`{"content": [{"type": "text", ...}]}`), and `payload.output_raw` does not contain `"il-tbf2-exempt"` in the first 200 chars, MUST return a `Syntax` renderable with `word_wrap=True`.

**Owner paths.** `hermes_cli/tui/body_renderers/streaming.py` (`MCPBodyRenderer`), `body_renderers/fallback.py` (seam).

**Exemption tokens.** (a) `"il-tbf2-exempt"` in `self.payload.output_raw[:200]`; (b) MCP content-envelope pattern match (handled by the existing envelope-extract path, which returns `Text`, not `Syntax`).

**Gate.** New test class `TestILTBF2MCPJsonRouting` in `tests/tui/test_invariants.py`, parametrised. Pattern mirrors `TestILTBF1FallbackViewportWidth` at line 3022.

---

## API surface note

`select_body_renderable` is exported without a leading underscore because it crosses the `fallback.py` → `streaming.py` module boundary. It is an internal cross-module API, not part of any public package surface. `_maybe_json_pretty` keeps the leading underscore — called only from `select_body_renderable`. Neither appears in `__all__`.

---

## Implementation order

1. **JEU-1 only.** No external prerequisites. (MNAV-1 is already merged; the nav-shaped tests construct `MCPBodyRenderer` directly and do not depend on registry routing.)

---

## Test file layout

```python
# tests/tui/test_renderer_registry_streaming.py
class TestJEU1MCPFinalize: ...       # 10 tests

# tests/tui/test_invariants.py
class TestILTBF2MCPJsonRouting: ...  # 2 parametrised tests
# Total: 12 tests
```
