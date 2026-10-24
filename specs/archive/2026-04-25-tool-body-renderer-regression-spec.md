# Tool Body Renderer - Regression Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** April 25, 2026 tool-call visualization audit: renderer swap
removes the tool chrome, search/web JSON is rendered as raw JSON, shell
selection behavior conflicts with tests, and footer actions can detach from
the visible body.
**Test file:** `tests/tui/test_tool_body_renderer_regression.py`
**Estimated tests:** 19
**Depends on:** `2026-04-25-tool-call-lifecycle-regression-spec.md` for
reliable completion callbacks and panel argument wiring.

---

## Summary

Fix the post-completion renderer contract so specialized renderers replace only
the tool body content, not the whole `ToolBlock` or `StreamingToolBlock`. Then
teach classification and renderer selection to route known search and web JSON
payloads to semantic renderers instead of pretty-printing raw JSON. This keeps
the header, footer, collapse behavior, copy actions, and body renderer in one
coherent panel.

---

## TBR-HIGH-01 - Swap renderer body content, not the tool block

### Problem

`ToolPanel._swap_renderer()` currently mounts the new renderer widget directly
inside `BodyPane`, then removes `self._block`.

Current code in `tool_panel/_completion.py:203-211`:

```python
renderer = new_renderer_cls(payload, cls_result, app=self.app)
new_widget = renderer.build_widget()
old_block = self._block
self._body_pane.mount(new_widget)
if old_block is not None and old_block.is_attached:
    old_block.remove()
self._block = new_widget
self._body_pane._block = new_widget
```

`self._block` is the `ToolBlock` or `StreamingToolBlock`. It owns the
`ToolHeader`, body container, microcopy, timers, omission controls, media
mounting, and copy surface. Replacing it with a renderer widget removes the
tool chrome and leaves `ToolPanel` methods pointing at an object with the wrong
contract.

Existing tests at `tests/tui/test_renderer_swap.py:133` currently expect the
old block to be removed. That test encodes the broken contract and must be
replaced.

### Fix

Add a body-content replacement API to `ToolBlock` and `StreamingToolBlock`.

Required method on `ToolBlock`:

```python
def replace_body_widget(self, widget: Widget, *, plain_text: str = "") -> None:
    ...
```

Contract:

- The method clears only the contents of `self._body`.
- It mounts `widget` inside `self._body`.
- It stores `plain_text` in a new field such as `_rendered_plain_text`.
- `copy_content()` returns `_rendered_plain_text` when it is non-empty;
  otherwise it keeps the existing `_plain_lines` behavior.
- The method does not remove `self._header`, `self._body`, `self._tail`, or
  the surrounding `ToolPanel`.
- The method refreshes `self._header._line_count` using
  `len(plain_text.splitlines())` and sets `self._header._has_affordances` to
  `True` when that count is greater than zero.

`StreamingToolBlock` uses the inherited method but must stop all live timers
before a post-completion body replacement happens. `complete()` already stops
timers before `set_result_summary_v4()` runs, so this is a regression guard,
not a second cleanup path.

Update `_swap_renderer()`:

```python
renderer = new_renderer_cls(payload, cls_result, app=self.app)
try:
    new_widget = renderer.build_widget()
except Exception:
    _log.exception("renderer.build_widget() failed; keeping original body")
    return
plain_text = renderer.copy_text() if hasattr(renderer, "copy_text") else payload.output_raw
old_block = self._block
if old_block is not None and hasattr(old_block, "replace_body_widget"):
    try:
        old_block.replace_body_widget(new_widget, plain_text=plain_text)
    except Exception:
        _log.exception("replace_body_widget() failed; keeping original body")
        return
    self._block = old_block
    self._body_pane._block = old_block
else:
    # fallback: no ToolBlock wrapper present, mount directly and update refs
    self._body_pane.mount(new_widget)
    self._block = new_widget
    self._body_pane._block = new_widget
```

`_log` must be defined at module top level in `tool_panel/_completion.py`:
`import logging; _log = logging.getLogger(__name__)`.

If the renderer needs a footer, mount `BodyFooter` inside the block body after
the renderer widget, not as a sibling to `ToolBlock`.

Do not change `ToolPanel._footer_pane`; it still owns tool actions, artifacts,
stderr, and remediation. `BodyFooter` remains renderer-local help such as copy
and editor hints.

### Behavior table

| Before completion | Renderer kind | Expected after swap |
|-------------------|---------------|---------------------|
| `StreamingToolBlock` with header | JSON | Same `StreamingToolBlock` remains mounted; only body content changes. |
| `ToolBlock` with static diff | DIFF | Same `ToolBlock` remains mounted; header and footer stay attached. |
| Renderer build fails | Any | Old body remains; debug log records failure. |
| User presses copy body | Replaced body | Copies renderer plain text, not stale raw lines. |
| User toggles collapse | Replaced body | Header, body, and footer collapse together. |

### Tests (6)

- `test_swap_renderer_keeps_tool_block_mounted` - the original `ToolBlock` or
  `StreamingToolBlock` remains attached after a JSON swap.
- `test_swap_renderer_replaces_only_body_contents` - the new renderer widget is
  mounted under the block body, not as a `BodyPane` sibling.
- `test_swap_renderer_preserves_tool_header` - the header still exists and
  renders the original tool label after swap.
- `test_swap_renderer_preserves_tool_panel_footer` - action/footer pane remains
  controlled by `ToolPanel`.
- `test_copy_content_uses_renderer_plain_text_after_swap` - copy body returns
  renderer plain text.
- `test_renderer_swap_failure_keeps_original_body` - old body remains on
  renderer failure.

---

## TBR-HIGH-02 - Classify known search and web JSON semantically

### Problem

The classifier treats any valid JSON object as `ResultKind.JSON` unless it has
a top-level `matches` list. Web search payloads in the screenshots use
`{"success": true, "data": {"web": [...]}}`, so they render as pretty JSON
instead of a search result list.

Current code in `content_classifier.py:55-69`:

```python
parsed = json.loads(text)
if isinstance(parsed, dict):
    matches = parsed.get("matches")
    if isinstance(matches, list) and matches and isinstance(matches[0], dict) \
            and ("path" in matches[0] or "file" in matches[0]):
        return ClassificationResult(
            ResultKind.SEARCH, 0.9,
            {"hit_count": len(matches), "query": arg_query, "json": True},
        )
return ClassificationResult(ResultKind.JSON, 0.95)
```

The legacy streaming search renderer already knows how to render
`data.web`, but the post-completion renderer path does not select it.

### Fix

Extend `classify_content()` JSON detection before the generic JSON fallback.

`arg_query` in metadata comes from `classify_content()`'s existing `query`
parameter. For web/news/extract payloads that do not carry a traditional query
argument, callers pass the tool's `query` argument when available; otherwise
`arg_query` defaults to `""`. Implementations must not derive a query value
from the JSON payload itself.

Rules:

- If parsed JSON has `data.web` as a list of dictionaries, return
  `ResultKind.SEARCH` with metadata:
  `{"hit_count": len(web), "query": arg_query, "json": True, "source": "web"}`.
- If parsed JSON has `data.news` as a list of dictionaries, return
  `ResultKind.SEARCH` with `source: "news"`.
- If parsed JSON has top-level `results` as a list where entries contain
  `url`, `title`, or `content`, return `ResultKind.SEARCH` with
  `source: "extract"`.
- Preserve the existing top-level `matches` behavior for rg-style search.
- If a recognized search payload also has an error field or `success is False`,
  classification still returns `SEARCH`; error styling is owned by
  `ResultSummaryV4`.
- Unrecognized JSON remains `ResultKind.JSON`.

### Behavior table

| Payload shape | Expected kind | Metadata |
|---------------|---------------|----------|
| `{"data": {"web": [...]}}` | `SEARCH` | `hit_count`, `query`, `json=True`, `source="web"` |
| `{"data": {"news": [...]}}` | `SEARCH` | `source="news"` |
| `{"results": [{"url": "..."}]}` | `SEARCH` | `source="extract"` |
| `{"matches": [{"path": "..."}]}` | `SEARCH` | Existing metadata preserved. |
| `{"key": "value"}` | `JSON` | No search metadata. |

### Tests (5)

- `test_classify_web_search_json_as_search` - `data.web` payload returns
  `ResultKind.SEARCH`.
- `test_classify_news_json_as_search` - `data.news` payload returns
  `ResultKind.SEARCH`.
- `test_classify_extract_results_json_as_search` - `results` payload returns
  `ResultKind.SEARCH`.
- `test_classify_search_json_keeps_error_payload_search_kind` - `success=False`
  with `data.web` stays `SEARCH`.
- `test_classify_unrecognized_json_stays_json` - unrelated JSON still routes to
  `JsonRenderer`.

---

## TBR-MED-01 - Teach post-completion `SearchRenderer` web/extract JSON shapes

### Problem

The post-completion `SearchRenderer` parses top-level `matches` JSON and
plain grep output. It does not parse the web/search JSON shapes that
`TBR-HIGH-02` will now classify as `SEARCH`.

Relevant code in `body_renderers/search.py`:

```python
def _parse_search_json(text: str):
    ...
    matches = data.get("matches")
    if not isinstance(matches, list):
        return None
```

If the classifier returns `SEARCH` but the renderer parser cannot read the
payload, the body can become empty or misleading.

### Fix

Extend `_parse_search_json()` to normalize these payload shapes into the
existing group model:

```python
list[tuple[str, list[tuple[int, str, bool]]]]
# (group_name, [(line_num, content, is_match)])
```

The third element `is_match` is `True` for a direct hit line and `False` for a
context line. For all web, news, and extract hits there is no context-line
concept: use `True` for every entry.

Normalization:

- `data.web` and `data.news`: one group named from `source` metadata if
  available, otherwise `"web results"` or `"news results"`.
- Each item becomes one hit.
- Use item index starting at 1 as `line_num`.
- Hit content format:
  - Include title when present.
  - Include URL when present.
  - Include description or snippet when present, truncated to 180 characters.
- `results` extraction payload: one group named `"extracted results"`; each
  result includes title or URL and first content line.
- Do not throw on malformed entries; skip non-dict items.
- If no entries remain after filtering, return an empty group with no hits only
  when the payload explicitly contains an empty recognized list. Otherwise
  return `None` so fallback text behavior can handle it.

Add `copy_text()` to `SearchRenderer` using the base renderer hook established
in `TBR-HIGH-01`. The method returns the normalized result list as a plain
multi-line string (one line per hit). Do not leave an alternative `hasattr`
path — `SearchRenderer` must implement `copy_text()` directly.

### Behavior table

| Payload | Expected render |
|---------|-----------------|
| Web result with title, URL, description | Header plus one hit containing all three fields. |
| Web result with URL only | Header plus URL hit; no crash. |
| Extract result with long content | Header plus first/truncated content line. |
| Empty `data.web` | Visible "0 hits" or empty-state body, not raw JSON. |
| Malformed list items | Invalid entries skipped. |

### Tests (4)

- `test_search_renderer_renders_web_json_titles_and_urls` - semantic output
  includes title and URL.
- `test_search_renderer_renders_extract_results_json` - extract payload renders
  as result rows.
- `test_search_renderer_empty_web_json_renders_zero_hit_state` - empty payload
  does not show raw JSON.
- `test_search_renderer_copy_text_uses_normalized_results` - copy body returns
  normalized text.

---

## TBR-MED-02 - Make shell renderer selection tests match the intended rule

### Problem

`pick_renderer()` currently permits high-confidence non-text shell output to use
specialized renderers. The docstring says:

```python
SHELL category: TEXT kind or confidence < 0.8 -> ShellOutputRenderer.
High-confidence non-TEXT shell output falls through to specialized REGISTRY.
```

But `tests/tui/test_renderer_swap.py::test_pick_renderer_shell_always_shell`
still expects every shell kind to return `ShellOutputRenderer`. The focused
audit run failed on this mismatch:

```text
Expected ShellOutputRenderer for kind=ResultKind.JSON
```

The test conflicts with the implemented selection policy and with the earlier
renderer spec that intentionally dropped the unconditional shell override.

### Fix

Keep the current production selection rule:

- Shell `TEXT` always returns `ShellOutputRenderer`.
- Shell non-text with confidence below `0.8` returns `ShellOutputRenderer`.
- Shell non-text with confidence `>= 0.8` may route to specialized renderers.

Delete `test_pick_renderer_shell_always_shell` from
`tests/tui/test_renderer_swap.py` — it encodes the wrong contract. Add the
three rule-specific replacements to the new test file
`tests/tui/test_tool_body_renderer_regression.py::TestShellSelectionPolicy`:

```python
def test_pick_renderer_shell_text_stays_shell(): ...
def test_pick_renderer_shell_low_confidence_non_text_stays_shell(): ...
def test_pick_renderer_shell_high_confidence_json_uses_json_renderer(): ...
```

If product direction changes and shell output must always remain shell-styled,
then production code and the renderer spec must be changed together. Do not
leave tests and docstring in disagreement.

### Tests (3)

- `test_pick_renderer_shell_text_stays_shell` - shell text returns
  `ShellOutputRenderer`.
- `test_pick_renderer_shell_low_confidence_json_stays_shell` - shell JSON with
  confidence `0.79` returns `ShellOutputRenderer`.
- `test_pick_renderer_shell_high_confidence_json_uses_json_renderer` - shell
  JSON with confidence `0.95` returns `JsonRenderer`.

---

## TBR-LOW-01 - Keep renderer-local `BodyFooter` inside the body block

### Problem

`_swap_renderer()` mounts `BodyFooter` directly under `BodyPane` after the new
renderer widget:

```python
for old_footer in self._body_pane.query(BodyFooter):
    old_footer.remove()
self._body_pane.mount(BodyFooter())
```

Once renderer replacement is constrained to the `ToolBlock` body, mounting
`BodyFooter` as a `BodyPane` child would still place renderer-local help
outside the block body. This contributes to footer/actions appearing visually
detached from the content.

### Fix

`ToolBlock` currently does not import `BodyFooter`. Add a deferred import
inside `replace_body_widget()` to avoid circular imports (since `BodyFooter`
lives in a renderers subpackage that may already import from `tool_blocks`):

```python
def replace_body_widget(self, widget, *, plain_text=""):
    from hermes_cli.tui.body_renderers.grammar import BodyFooter  # deferred
    ...
```

Move `BodyFooter` management into `ToolBlock.replace_body_widget()`:

- Remove old `BodyFooter` instances from `self._body`.
- Mount the renderer widget inside `self._body`.
- For non-empty renderer kinds, mount `BodyFooter()` inside `self._body` after
  the renderer widget.
- Keep `BodyFooter` hidden by existing `--streaming` and `density-compact`
  CSS rules.

`ToolPanel._footer_pane` remains outside the block body by design. This issue
only covers renderer-local `BodyFooter`.

### Tests (1)

- `test_body_footer_mounts_inside_tool_body_after_renderer_swap` - after a JSON
  swap, `BodyFooter.parent` is the block body container, not `BodyPane`.

---

## Implementation order

1. TBR-HIGH-01 first - renderer replacement must preserve the tool chrome
   before specialized renderers are used more often.
2. TBR-LOW-01 second - it is part of the same replacement contract.
3. TBR-HIGH-02 third - classifier can then route known search/web payloads to
   semantic renderers.
4. TBR-MED-01 fourth - renderer parser support must land with or immediately
   after the classifier change.
5. TBR-MED-02 fifth - update the stale shell selection tests after the
   production renderer contract is explicit.

---

## Test file layout

```python
# tests/tui/test_tool_body_renderer_regression.py

class TestRendererBodySwapContract: ... # 6 tests
class TestSearchWebClassification: ...  # 5 tests
class TestSearchRendererJsonShapes: ... # 4 tests
class TestShellSelectionPolicy: ...     # 3 tests
class TestRendererLocalFooter: ...      # 1 test
# Total: 19 tests
```

Use pure classifier and renderer tests where possible. Use mounted Textual app
tests only for verifying the `ToolPanel`, `ToolBlock`, `BodyPane`, and
`BodyFooter` parent-child contract.
