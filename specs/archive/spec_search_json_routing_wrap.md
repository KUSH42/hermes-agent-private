# SR — Search/JSON Routing & Wrap Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** Audit 2026-05-09 HIGH-3 (grep tool body overflows right edge, two body modalities stacked)
**Test file:** `tests/tui/test_sr_routing_wrap.py` (13 tests) + `tests/tui/test_invariants.py` (3 IL-WRAP-1 tests)
**Estimated tests:** ~16

---

## Summary

The grep tool in audit screenshots 16:23:52 / 16:24:46 produced an `output_raw` payload of shape `{"total_count": 5, "files": ["/home/xush/llm/…/utils.py", "/home/xush/llm/…/test_vision_api.py", …]}` — a JSON envelope, not plain grep output. `StreamingSearchRenderer` (mounted during streaming because `payload.category == ToolCategory.SEARCH`) was never swapped out at finalize time. The swap is driven by `_update_kind_from_classifier` in `_completion.py:196–227`, which calls `content_classifier.classify_content`. The classifier correctly returns `ResultKind.JSON` for this payload — but only when the full untruncated JSON is available. When `_renderer_output_raw` is not set (caller omits `result_lines`), `_update_kind_from_classifier` falls back to `_all_plain`, which caps each line at `_LINE_BYTE_CAP` (2000 bytes), producing invalid JSON, causing the classifier to return `ResultKind.TEXT`, and `_maybe_swap_renderer` (line 323) returning early — leaving `StreamingSearchRenderer` mounted. That renderer then calls `_parse_search_output` on the JSON string, which falls through to line-by-line parsing, treating path strings inside the JSON as file-path separators and the JSON dump as a single no-wrap line, overflowing the right edge. This spec fixes the untruncated-payload gap (H1) and adds a hard wrap-or-truncate guarantee for any preview line in `SearchRenderer`/`StreamingSearchRenderer` (H2) so a future misroute cannot cause horizontal overflow.

---

## SR-RW-H1 — Untruncated output must always reach the classifier

### Problem

`_update_kind_from_classifier` in `hermes_cli/tui/tool_panel/_completion.py:196–227` calls `classify_content(payload)` where `payload.output_raw` is assembled from `block._renderer_output_raw` (line 207) if present, else from `block._all_plain` (line 211). `_renderer_output_raw` is only set in `services/tools.py:755` when `close_streaming_tool_block` is called with a non-empty `result_lines` argument. When `result_lines` is `None` or empty, `_renderer_output_raw` is never written and the classifier receives the `_all_plain` version, which caps each line at `_LINE_BYTE_CAP` (2000 bytes). A single-line JSON blob longer than 2000 bytes becomes invalid JSON, the classifier returns `ResultKind.TEXT` (confidence 0.0), and `_maybe_swap_renderer` at line 323 returns early — leaving `StreamingSearchRenderer` mounted.

The classifier in `content_classifier.py:82–122` already handles `{...}` / `[...]` payloads correctly when given the full text: it tries `json.loads(text)` and returns `ResultKind.JSON` if it parses and does not match a known search-shape. The bug is the truncation path, not the classifier logic.

### Fix

1. In `services/tools.py`, in `close_streaming_tool_block` (line 737), when `result_lines` is `None` or empty, still write `block._renderer_output_raw` by joining whatever is in `block._all_plain` (or `block._content_lines`) **before** any line-level append. Change the guard from `if result_lines:` to always set `_renderer_output_raw` from the untruncated source:

   ```python
   # services/tools.py — close_streaming_tool_block
   if result_lines:
       block._renderer_output_raw = "\n".join(result_lines)
       for _line in result_lines:
           block.append_line(_line)
   elif not getattr(block, "_renderer_output_raw", None):
       # Fallback: stitch from whatever accumulator exists so the classifier
       # receives untruncated text (avoids _all_plain byte-cap breakage).
       for attr in ("_plain_lines", "_all_plain", "_content_lines"):
           lines = getattr(block, attr, None)
           if isinstance(lines, list):
               block._renderer_output_raw = "\n".join(lines)
               break
   ```

2. In `SearchRenderer.can_render` (`body_renderers/search.py:454–456`), add a JSON guard so a mis-classified payload can never enter the search pipeline:

   ```python
   @classmethod
   def can_render(cls, cls_result: "ClassificationResult", payload: "ToolPayload") -> bool:
       from hermes_cli.tui.tool_payload import ResultKind
       if cls_result.kind == ResultKind.JSON:
           return False
       return cls_result.kind == ResultKind.SEARCH
   ```

3. Add the same guard to `StreamingSearchRenderer.can_render` (`body_renderers/streaming.py:501–503`):

   ```python
   @classmethod
   def can_render(cls, cls_result: object, payload: object) -> bool:
       from hermes_cli.tui.tool_payload import ResultKind, ToolCategory
       if getattr(cls_result, "kind", None) == ResultKind.JSON:
           return False
       return getattr(payload, "category", None) == ToolCategory.SEARCH
   ```

### Behavior table

| `output_raw` shape | `_renderer_output_raw` set? | Classifier result | Renderer |
|---|---|---|---|
| `path:line:content\n…` (grep) | yes, full text | `SEARCH` | `SearchRenderer` |
| `{"total_count": 5, "files": […]}` (1-line JSON, < 2 KB) | yes or no | `JSON` | `JsonRenderer` |
| `{"total_count": 5, "files": […]}` (> 2 KB, previously truncated) | now always set via fix | `JSON` | `JsonRenderer` |
| `{not valid json…` | yes | `TEXT` (fallback) | `FallbackRenderer` |
| `{"matches":[{path,line,content}]}` (rg-JSON) | yes | `SEARCH` (pattern match) | `SearchRenderer` |

### Tests (5)

- `test_close_streaming_sets_renderer_output_raw_without_result_lines` — calls `close_streaming_tool_block` with `result_lines=None`; asserts `block._renderer_output_raw` is set from `_all_plain`.
- `test_classifier_receives_untruncated_payload` — block with a 3000-char single-line JSON in `_all_plain` (truncated) vs the same in `_renderer_output_raw`; asserts classifier returns `JSON` only when untruncated path is used.
- `test_search_renderer_rejects_json_kind` — `SearchRenderer.can_render` with `kind=JSON` returns `False`.
- `test_streaming_search_renderer_rejects_json_kind` — `StreamingSearchRenderer.can_render` with `kind=JSON` returns `False`.
- `test_grep_envelope_routes_to_json_renderer` — full integration: payload `{"total_count": 5, "files": […]}` with `ToolCategory.SEARCH` category routes to `JsonRenderer` after finalize.

---

## SR-RW-H2 — Search preview lines must word-wrap

### Problem

Even when the routing is correct, any future misroute or any legitimately long line in a grep result currently overflows. In `SearchRenderer.build` (`body_renderers/search.py:458–510`), lines are assembled in the loop at lines 490–508: a `Text` object is built per hit/context line and appended without any width constraint. A line longer than `viewport_width` paints off-screen and is clipped by the parent container.

The same issue exists in `StreamingSearchRenderer.render_stream_line` (`body_renderers/streaming.py:513–526`): lines are appended via `Text.from_ansi(raw)` with no width gate.

### Fix

1. In `SearchRenderer.build` (`search.py:490–508`), after building `content_t` for each hit/context line, apply a width gate. Add a `viewport_width: int | None = None` parameter to `build()` and plumb it from `build_widget()` (`search.py:589`), which already receives `density` and `clamp_rows`:

   ```python
   # search.py — in SearchRenderer.build(self, viewport_width=None)
   # after building content_t and before line_t.append_text(content_t):
   if viewport_width is not None and len(content_t.plain) > 2 * viewport_width:
       content_t = content_t.copy()
       content_t.truncate(viewport_width, overflow="ellipsis")
   ```

   `Text.truncate(n, overflow="ellipsis")` trims the text in-place to `n` characters, appending `…` as the last character if truncation occurred. The `copy()` is required because `content_t` may be a shared `Text` from `_build_web_hit_text`.

   `viewport_width` is obtained from `self.app.size.width` inside `build_widget` (no new field required on `LayoutInputs`; the renderer queries the app directly via its stored `app` reference). The `app` reference is already held on `BodyRenderer` base via `__init__`.

2. In `StreamingSearchRenderer.render_stream_line` (`streaming.py:513–526`), after building the `Text.from_ansi(raw)` object, truncate if the app width is known:

   ```python
   raw_t = Text.from_ansi(raw)
   _app_size = getattr(getattr(self, "app", None), "size", None)
   if _app_size is not None:
       _w = _app_size.width
       if len(raw_t.plain) > 2 * _w:
           raw_t = raw_t.copy()
           raw_t.truncate(_w, overflow="ellipsis")
   lines.append(raw_t)
   ```

3. No changes to `LayoutInputs` are required; viewport width is read from `app.size.width` at render time.

### Behavior table

| Line length `L` | `viewport_width` known | Action |
|---|---|---|
| `L ≤ viewport_width` | yes | render as-is |
| `viewport_width < L ≤ 2 × viewport_width` | yes | render as-is (Rich wraps within the container) |
| `L > 2 × viewport_width` | yes | truncate to `viewport_width - 1` chars + `…` (1 visual row) |
| any `L` | `None` (no app reference) | render as-is (no truncation, safe fallback) |

### Tests (5)

- `test_short_line_no_truncation` — line shorter than viewport → `content_t.plain` unchanged.
- `test_medium_line_no_truncation` — line at `1.5 × viewport_width` → not truncated (wrap handled by Rich/Textual container).
- `test_long_line_truncates_with_ellipsis` — line at `5 × viewport_width` → output ends with `…`, length is `viewport_width`.
- `test_truncation_preserves_query_highlight` — highlight span at start of line is still present when tail is truncated.
- `test_no_app_ref_falls_back_gracefully` — `build(viewport_width=None)` completes without error and returns full line.

---

## SR-RW-M1 — Prevent stacked body modalities

### Problem

Audit screenshot shows `▸ /home · text · 3 lines` (search chrome) AND `{"total_count": 5, …}` (JSON dump) AND `[Hint: Results truncated...]` (search hint) AND `2 matches` (search summary) all stacked in one body. After H1 only one renderer should fire; M1 enforces this in code.

The `_swap_renderer` path in `_completion.py:248–300` already unmounts the previous body widget before mounting the new one (concept.md line 205: "Scroll position preserved across the renderer swap"). M1 adds an assertion that a second `build_widget` call on a `BodyPane` that already has a child widget is a programming error.

### Fix

In `_swap_renderer` (`_completion.py:248`), before calling `body_pane.mount(new_widget)`, assert that the body pane has no existing non-placeholder children:

```python
# _completion.py — _swap_renderer, before body_pane.mount(new_widget)
existing = [c for c in body_pane.children if not getattr(c, "_is_placeholder", False)]
if existing:
    _log.warning(
        "_swap_renderer: body_pane already has %d child(ren) before mount; "
        "previous renderer was not cleaned up. stack:\n%s",
        len(existing),
        "".join(traceback.format_stack()),
    )
    for child in existing:
        child.remove()
```

`import traceback` must be added at the top of `_completion.py` if not already present.

### Tests (3)

- `test_single_renderer_per_body_pane` — mount renderer A then renderer B via `_swap_renderer`; asserts only B is present after both calls.
- `test_double_mount_attempt_logs_warning` — monkey-patch a body pane with a pre-existing non-placeholder child; call `_swap_renderer`; asserts `_log.warning` was called with "already has".
- `test_swap_renderer_clean_transition` — normal swap path: asserts old widget is removed before new one mounts (children count is 1 after swap).

---

## SR-RW-M2 — Invariant gate IL-WRAP-1

### Problem

There is no enforced ceiling on body content width. Any future renderer can ship a long no-wrap line. IL-WRAP-1 is a new CI gate enforcing the wrap-or-truncate guarantee introduced by H2. It applies only to `SearchRenderer` and `StreamingSearchRenderer` (the renderers changed by H2) — not to all 11 renderers — because other renderers rely on Rich's own wrapping and do not emit raw-text lines in the same way. Extending the gate to all renderers is deferred as a separate cross-cutting concern.

### Fix

Add three tests to `tests/tui/test_invariants.py` (IL gate convention — all IL-* tests live there):

> For `SearchRenderer`, given a synthesised SEARCH payload with a 5000-char single line, `build(viewport_width=80)` returns a `Text` whose longest `.plain` span is ≤ 80 chars and ends with `…`.

> For `StreamingSearchRenderer`, given the same 5000-char line piped through `render_stream_line` with `app.size.width == 80`, the returned `Text`'s `.plain` is ≤ 80 chars and ends with `…`.

### Tests (3)

- `test_il_wrap_1_search_renderer` — parametrised with line lengths [80, 160, 5000]; asserts no plain span > 80 chars for 5000-char input.
- `test_il_wrap_1_streaming_search_renderer` — same for `StreamingSearchRenderer.render_stream_line` with mocked `app.size.width = 80`.
- `test_il_wrap_1_fallback_when_no_viewport` — `build(viewport_width=None)` does not raise and returns a result (no assertion on width).

---

## Implementation order

1. **SR-RW-H1** first — fixes the misroute and untruncated-payload gap that causes today's bug. Touches `services/tools.py` and `body_renderers/search.py` and `body_renderers/streaming.py`.
2. **SR-RW-H2** next — defence in depth: even if H1 ever regresses or a legitimately long line appears, no overflow. Touches `body_renderers/search.py` and `body_renderers/streaming.py`.
3. **SR-RW-M2** after H2 — IL-WRAP-1 gate depends on H2 being implemented first (the gate validates the H2 guarantee). Touches `tests/tui/test_invariants.py`.
4. **SR-RW-M1** last — structural invariant; no prod-code dependency on H1/H2. Touches `_completion.py`.

---

## Test file layout

```python
# tests/tui/test_sr_routing_wrap.py  (13 tests)

class TestH1UntruncatedPayload: ...        # 5 tests (close_streaming, classifier, can_render guards, integration)
class TestH2SearchPreviewWrap: ...         # 5 tests (short/medium/long lines, highlight, no-app fallback)
class TestM1SingleRendererPerBodyPane: ... # 3 tests (single mount, double-mount warning, clean transition)
# Total: 13 tests

# tests/tui/test_invariants.py  (3 IL-WRAP-1 tests — IL gates always live here)

# class TestILWrap1: ...   (inline, not a class — follows test_invariants.py convention)
def test_il_wrap_1_search_renderer(): ...           # parametrised [80, 160, 5000]
def test_il_wrap_1_streaming_search_renderer(): ... # mocked app.size.width = 80
def test_il_wrap_1_fallback_when_no_viewport(): ... # build(viewport_width=None) no-raise
# Total: 3 tests
```

Tests in `test_sr_routing_wrap.py` use `types.SimpleNamespace` / targeted mocks. No full app runs unless the widget requires a mounted DOM. `TestH1UntruncatedPayload::test_grep_envelope_routes_to_json_renderer` requires a minimal mounted DOM (uses `pilot`). Tests in `test_invariants.py` follow the existing style (static analysis or simple unit checks; no full app runs).

---

## Concept doc note

This spec is a **bug-fix edit** at the resolver/routing layer. It does NOT change PHASE × KIND × DENSITY axis values, contract surfaces (`docs/concept.md`), or perception budgets. The `_swap_renderer` path is documented in `docs/concept.md` line 205 ("Scroll position preserved across the renderer swap") and is referenced here as the mechanism M1 augments — no new clause is introduced. IL-WRAP-1 is a new CI gate scoped to the two renderers changed by this spec (not a new contract surface across all renderers); it enforces the fix from H2 rather than introducing a new framework-wide rule. Allowed under v3.6 freeze.
