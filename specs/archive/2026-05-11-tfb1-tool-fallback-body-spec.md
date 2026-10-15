# Tool Body — TFB-1 Fallback Wrapping & Pretty-Print Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-11
**Branch base:** `feat/textual-migration`
**Addresses:** A1 (partial), A2, A7, A8 from `2026-05-11-screenshot-audit-report.md`
**Test file:** `tests/tui/test_tool_body_renderer_regression.py` (extend) + new `tests/tui/test_tool_body_fallback.py`
**Estimated tests:** 14

---

## Summary

When no body renderer matches a tool payload, the streaming body printer routes through `FallbackRenderer` (`hermes_cli/tui/body_renderers/fallback.py`), which builds a single `Text` and writes it to a `CopyableRichLog`. The `CopyableRichLog` is instantiated with default `wrap=False`, so RichLog's renderer overrides any `Text(overflow=...)` setting to `no_wrap=True` (see `textual/widgets/_rich_log.py` `RichLog.render_line`: when `not self.wrap` and the renderable is a `Text`, render options are forced to `overflow="ignore", no_wrap=True`). The result is single-line output that overflows the viewport (audit A1, A8). The tool-loop warning text appended by `agent/tool_guardrails.py::append_toolguard_guidance` is part of the same `output_raw` payload and rides the same fallback path (audit A7 — it is NOT a separate chip widget).

This spec hardens the fallback path to: (a) enable soft-wrap on the fallback's `CopyableRichLog` so long lines fold to the viewport, (b) detect JSON payloads and pretty-print them (defense-in-depth for classifier misses), and (c) add an invariant that fallback content never emits a line wider than viewport.

Args↔output dedup (audit A2) is **deferred** to TFB-2 — args and output are rendered by different layers and need a cross-layer fix that is out of scope here.

---

## TFB-1.A — Fallback wrap enablement

### Problem

`body_renderers/fallback.py::build()` (lines 29-39) currently builds:

```python
raw = self.payload.output_raw or ""
result = Text()
for line in raw.splitlines():
    result.append_text(Text.from_ansi(line))
    result.append("\n")
return result
```

`build_widget()` (lines 41-58) then writes this `Text` to `CopyableRichLog(highlight=False, markup=True)`. RichLog's default `wrap` is `False`, so per `_rich_log.py` it forces `overflow="ignore", no_wrap=True` on every `Text` renderable. Long single-line payloads (e.g. `'{"success":true,"scrolled":"down"}'` as one 400-char line) extend past the right edge without folding.

The audit's A7 ("Tool loop warning overflows right edge") is the same path: `append_toolguard_guidance` (`agent/tool_guardrails.py:393-403`) appends `\n\n[Tool loop warning: <code>; count=N; <message>]` as a single very long line to the existing tool result. That suffix becomes part of `output_raw` and reaches the fallback the same way; there is no separate chip widget to fix.

### Fix

Two changes in `body_renderers/fallback.py::build_widget`:

1. Instantiate the log with wrap enabled, except when the payload is ANSI-coloured (preserve current TTE escape-boundary behaviour):

   ```python
   raw = self.payload.output_raw or ""
   wrap_enabled = not _contains_ansi(raw)
   rl = CopyableRichLog(highlight=False, markup=True, wrap=wrap_enabled)
   ```

2. Empty payload renders a dim placeholder rather than a blank widget. The existing header logic (`build_rule(...) if self._should_show_footer() else None`) is unchanged across all return paths in `build_widget`:

   ```python
   header = (
       build_rule("unclassified · plain text", colors=self.colors)
       if self._should_show_footer() else None
   )
   if not raw.strip():
       rl.write(Text("(no output)", style=self.colors.muted))
       return BodyFrame(header=header, body=rl, footer=None, density=density)
   ```

`_contains_ansi` does **not** exist in the codebase. Define it module-locally in `fallback.py`:

```python
_ANSI_SEQ_RE = re.compile(r"\x1b\[")
def _contains_ansi(s: str) -> bool:
    return bool(_ANSI_SEQ_RE.search(s))
```

(The pattern matches the existing `headless_session.py:32` strip pattern's anchor. Do not import from `headless_session` — it is not a shared utility module.)

`build()` itself is unchanged — `Text.from_ansi(line)` per line is correct and already handles ANSI tokens. The wrap behaviour is governed entirely by the `CopyableRichLog(wrap=…)` constructor flag.

### Behaviour table

| Input `output_raw`                          | ANSI? | `wrap=` on log | Rendered as                                  |
|---------------------------------------------|-------|----------------|----------------------------------------------|
| 400-char plain single line                  | no    | True           | Text folded to viewport on word/char break   |
| `'\x1b[31merror\x1b[0m'`                    | yes   | False          | ANSI styled, no wrap (escape-safe)           |
| `''` or whitespace only                     | n/a   | True           | dim `(no output)` placeholder                |
| Tool-loop suffix `\n\n[Tool loop warning…]` | no    | True           | Suffix folds at viewport on word break       |

### Tests (4)

- `test_fallback_plain_text_wraps_to_viewport` — synthesise a payload with a 400-char single-line string; build the widget; assert `CopyableRichLog` was constructed with `wrap=True` and the `Text` written contains the full content. (Wrap behaviour itself is validated end-to-end via the invariant test in TFB-1.E; this test pins the constructor contract.)
- `test_fallback_ansi_payload_keeps_no_wrap` — payload containing `\x1b[31m...\x1b[0m`; assert the `CopyableRichLog` was constructed with `wrap=False` so escape boundaries are not split.
- `test_fallback_empty_payload_renders_dim_placeholder` — empty `output_raw` writes a `Text` whose plain is `"(no output)"` with a muted style; non-empty payload does not.
- `test_fallback_tool_loop_suffix_wraps` — payload `"\n\n[Tool loop warning: idempotent_no_progress_warning; count=2; …200 chars…]"`; assert `wrap=True` and the suffix is present in the written `Text.plain` (closes A7).

---

## TFB-1.B — JSON detection + pretty-print

### Problem

`JsonRenderer` (`body_renderers/json.py`) handles JSON when classification sets `ResultKind.JSON`. The audit case (`browser_snapshot` returning `'{"success":true,"scrolled":"down"}'`) reaches `FallbackRenderer` because the MCP-namespaced tool name evades classification — that root-cause fix is the separate `BRF-1` spec. Until BRF-1 lands (and as defence-in-depth thereafter), the fallback should still produce a readable view of JSON payloads instead of a single folded line.

### Fix

Insert JSON detection between the empty-payload guard and the default text path in `build_widget()`. When `output_raw` parses to a dict or list, replace `build()`'s plain-text `Text` with a `Syntax`-rendered pretty-print so the output looks consistent with `JsonRenderer`. Implement as an **instance method** of `FallbackRenderer` so it can read `self.colors`:

```python
# instance method on FallbackRenderer
def _maybe_json_pretty(self, raw: str) -> "Syntax | None":
    """Returns a rendered Syntax if raw parses to a JSON dict/list; else None.
    Mirrors JsonRenderer.build()'s renderable choice to keep visual parity."""
    from rich.syntax import Syntax
    import json
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(obj, (dict, list)):
        return None
    pretty = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
    lines = pretty.splitlines()
    MAX = 200  # hardcoded; no config hook in fallback — JsonRenderer is the configurable path
    if len(lines) > MAX:
        pretty = "\n".join(lines[:MAX]) + f"\n  … {len(lines) - MAX} more lines"
    return Syntax(
        pretty, "json",
        theme=self.colors.syntax_theme,
        background_color="default",
        word_wrap=True,
    )
```

In `build_widget`, after the empty check and before `rl.write(self.build())` (header reused from the path established in TFB-1.A):

```python
if not _contains_ansi(raw):
    pretty = self._maybe_json_pretty(raw)
    if pretty is not None:
        rl.write(pretty)
        return BodyFrame(header=header, body=rl, footer=None, density=density)
rl.write(self.build())
```

`Syntax` is not a `Text`, so RichLog's `wrap=False` override path does NOT apply (the override gate is `isinstance(renderable, Text)`). `Syntax(word_wrap=True)` wraps internally regardless of the log's `wrap` flag. This sidesteps the H2 conflict cleanly and keeps visual parity with `JsonRenderer`. The truncation suffix is folded into the same `Syntax` body so the reflow buffer stores a single op (no `Group` returned from `build()` — see H3 below).

### Divergence note

This duplicates JSON pretty-printing in two places (`JsonRenderer` and the fallback). The chosen pattern minimises divergence by:
- using the same `Syntax(json, word_wrap=True, theme=self.colors.syntax_theme, background_color="default")` renderable as `JsonRenderer.build()`;
- using the same `json.dumps(obj, indent=2, ensure_ascii=False)` invocation;
- hardcoding the 200-line cap (no config hook in fallback) — `JsonRenderer` remains the configurable path via `tui.json.collapse_threshold`.

The fallback's JSON branch is explicitly **defence-in-depth**, not a replacement for fixing classifier misses. When BRF-1 lands, JSON payloads will route to `JsonRenderer` and this branch becomes dead code for the audit case (but still fires for any future classifier gap).

### Behavior table

| Input `output_raw`                          | Detected as          | Rendered as                                |
|---------------------------------------------|----------------------|--------------------------------------------|
| `'{"success": true, "scrolled": "down"}'`   | JSON dict            | `Syntax` indented pretty                   |
| `'[{"id": 1}, {"id": 2}]'`                  | JSON list            | `Syntax` indented pretty                   |
| `'"plain string"'`                          | JSON scalar          | falls through to plain `Text` (no prettify)|
| `'not json at all'`                         | not JSON             | falls through to plain `Text`              |
| `'\x1b[31merror\x1b[0m'`                    | ANSI                 | plain `Text.from_ansi`, log `wrap=False`   |
| `''`                                        | empty                | dim `(no output)` (from TFB-1.A)           |

### Tests (4)

- `test_fallback_json_dict_pretty_printed` — input `'{"success":true,"scrolled":"down"}'`; assert the renderable written to the log is a `Syntax` whose `code` attribute contains `'"success": true,\n  "scrolled": "down"'`.
- `test_fallback_json_list_pretty_printed` — input `'[{"a":1},{"a":2}]'`; assert the `Syntax.code` contains each dict on its own indented block.
- `test_fallback_json_scalar_not_prettified` — input `'"plain"'`; call `renderer._select_body_renderable()` directly (do NOT go through `build_widget` / RichLog). Assert the returned renderable is a `Text` (not a `Syntax`) and its `.plain` equals `'"plain"\n'`. All TFB-1.B tests use this `_select_body_renderable()` direct-call pattern to introspect renderable type without mounting the log widget.
- `test_fallback_json_truncated_at_max_lines` — synthesise a JSON list with 300 entries; assert the `Syntax.code` ends with a line matching `r"  … \d+ more lines"` and contains no more than 201 newlines (200 lines + suffix).

---

## TFB-1.C — Args-vs-output dedup (deferred)

### Problem

Audit A2: `scroll` body shows `direction: down` (args panel) and `{"scrolled": "down"}` (output panel) — identical info in two formats.

### Fix

**Out of scope for TFB-1.** Args and output are rendered by different layers (args panel vs body renderer). A cross-layer dedup needs its own design pass. Action:

- Add a `# TODO(TFB-2): dedup short scalar args↔output overlap` comment at the top of `body_renderers/fallback.py` so the deferred work is discoverable.

### Tests (0)

No tests for deferred work.

---

## TFB-1.D — Tool-loop warning (handled by TFB-1.A)

### Problem

Audit A7: the `[Tool loop warning: idempotent_no_progress_warning; …]` line overflows.

### Resolution

This is **not a separate renderer**. The warning text is appended to the tool result content by `agent/tool_guardrails.py::append_toolguard_guidance` (lines 393-403) as a suffix on `output_raw`. It rides the same fallback path that TFB-1.A is already fixing. Once `CopyableRichLog(wrap=True)` is in effect for non-ANSI payloads, the suffix folds at the viewport.

`test_fallback_tool_loop_suffix_wraps` in TFB-1.A is the closure test for A7. No additional tests in this section.

### Tests (0)

Covered under TFB-1.A.

---

## TFB-1.E — Invariant: fallback never emits a line wider than viewport

### Problem

No invariant gate currently asserts that fallback body content respects viewport width. This regression slipped through because every renderer-specific gate passes its own visual tests but the fallback's RichLog wrap defaults were untested.

### Fix

Add `ILTBF-1` (Invariant Layout Tool-Body-Fallback 1) to `tests/tui/test_invariants.py`:

> For any non-ANSI tool payload that hits `FallbackRenderer`, the rendered body output's maximum visible line cell-width must be ≤ the body viewport width.

**Measurement approach** (concrete, no pilot fixture needed):

```python
from io import StringIO
from rich.console import Console
import re as _re

_ANSI_STRIP = _re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")

def _render_to_lines(renderable, width: int) -> list[str]:
    buf = StringIO()
    console = Console(file=buf, width=width, color_system=None, force_terminal=False,
                      legacy_windows=False)
    console.print(renderable)
    plain = _ANSI_STRIP.sub("", buf.getvalue())
    return plain.splitlines()
```

The test does NOT mount widgets through Textual. It calls `_render_to_lines(renderable, 80)` where `renderable` is whichever `Text`/`Syntax` the fallback's `build_widget` would have written to the log. To obtain that renderable without mounting, factor the renderable-selection out of `build_widget` into an **instance method** `FallbackRenderer._select_body_renderable(self) -> "ConsoleRenderable"`. The method encapsulates: empty-check → ANSI passthrough → `_maybe_json_pretty` → fallback to `self.build()`. The test constructs a real `FallbackRenderer(payload=…, cls_result=…, app=None)` (mirroring the existing test pattern in `test_tool_body_renderer_regression.py`; the `colors` property returns `SkinColors.default()` automatically when `app=None`, so no `colors=` kwarg is passed) and calls `renderer._select_body_renderable()` directly. `build_widget` is rewritten to call `self._select_body_renderable()` and write the result to the log; the `wrap=` flag on `CopyableRichLog` is still selected from `_contains_ansi(raw)` at the top of `build_widget`.

Cell-width check: `from rich.cells import cell_len; assert max(cell_len(ln) for ln in lines) <= width` for non-ANSI inputs.

**Exemption marker.** ANSI payloads keep `no_wrap=True` by contract. The test marks them by checking `_contains_ansi(payload.output_raw)`; when True, the body-width assertion is skipped and a separate assertion confirms the renderable is a `Text` (not `Syntax`) and that no JSON pretty-print branch fired. No `# il-xxx-exempt` comment marker is used — the exemption is computed from the payload, not annotated on a code line.

### Tests (2)

Parametrised over a small payload corpus:

- `test_iltbf1_fallback_respects_viewport_width` — corpus: (a) 400-char plain ASCII line, (b) `'{"a":1,"b":2,"c":3}'` (dict, prettified), (c) `'[{"x":1},{"x":2},{"x":3}]'` (list, prettified), (d) `'not json with a really really really… (400 chars)'` (long plain). For each, render via `_render_to_lines(_select_body_renderable(payload), 80)` and assert `max(cell_len(line) for line in lines) <= 80`.
- `test_iltbf1_ansi_payload_exempt` — corpus: `'\x1b[31m'` + 400 chars + `'\x1b[0m'`. Assert `_contains_ansi(raw)` is True; assert `_select_body_renderable` returns a `Text` (not `Syntax`); skip the width assertion (record the skip in the test's body so it's visible in test output).

---

## Implementation order

1. **TFB-1.A** first — wrap enablement is the foundation; the constructor change unblocks A1/A7/A8.
2. **TFB-1.B** — JSON detection layered on top; uses the same `_contains_ansi` helper.
3. **TFB-1.E** — invariant gate added last so the above fixes have to pass it before merge; requires the `_select_body_renderable` refactor as a prerequisite (do this refactor as part of TFB-1.A).
4. **TFB-1.C** stays deferred; only the TODO comment lands here.

TFB-1.D has no implementation step — it closes via TFB-1.A's `test_fallback_tool_loop_suffix_wraps`.

---

## Test count

- TFB-1.A: 4
- TFB-1.B: 4
- TFB-1.C: 0
- TFB-1.D: 0 (covered in TFB-1.A)
- TFB-1.E: 2

**Total: 10 new tests** (revised from the original 12 estimate — TFB-1.D collapsed into TFB-1.A, one TFB-1.A test added for the tool-loop suffix).

Split between files:
- `tests/tui/test_tool_body_fallback.py` (new): all TFB-1.A and TFB-1.B tests (8).
- `tests/tui/test_invariants.py` (extend): TFB-1.E ILTBF-1 parametrised + ANSI exempt (2).

---

## Out of scope

- Args↔output dedup (TFB-1.C, deferred to TFB-2).
- Fixing the classifier so MCP-namespaced JSON tool results route to `JsonRenderer` instead of fallback — that's `BRF-1`, a separate spec. TFB-1.B is defence-in-depth, not a substitute.
- Adding a horizontal scroll affordance instead of wrapping — explicit design choice: wrap is correct for terminal UIs.
- Touching `agent/tool_guardrails.py::append_toolguard_guidance` to pre-wrap the warning text — out of scope; the fallback wrap closes A7 without it.

---

## References to verified codebase facts

- `body_renderers/fallback.py:29-39` — current `build()` per-line `Text.from_ansi` loop (no `no_wrap=True`).
- `body_renderers/fallback.py:47` — current `CopyableRichLog(highlight=False, markup=True)` (no `wrap=…`).
- `widgets/renderers.py:120-134` — `CopyableRichLog.__init__` (passes `**kwargs` to `RichLog`).
- `widgets/renderers.py:238-240` (per reviewer) — `_source_ops` reflow buffer stores only `(Text, str)`; `Group` would be dropped. The spec avoids returning `Group` from `build()` for this reason.
- `body_renderers/json.py:138-143` — `JsonRenderer.build()` returns `Syntax(pretty, "json", theme=self.colors.syntax_theme, background_color="default", word_wrap=True)`. TFB-1.B mirrors this exactly.
- `body_renderers/browser_snapshot.py:28` — `_MAX_TREE_LINES = 200` (precedent for hardcoded 200 cap; TFB-1.B uses the same number).
- `agent/tool_guardrails.py:393-403` — `append_toolguard_guidance` appends `[Tool loop warning: …]` to `output_raw`; this is the source of A7's text.
- `tool_payload.py:13-22` — `ResultKind.TEXT` is the fallback kind; `JsonRenderer.can_render` keys on `ResultKind.JSON`.
- `hermes_cli/tui/util/ansi.py` — **does not exist**; no `_contains_ansi` helper anywhere. Spec defines it locally in `fallback.py`.
