# Tool Result Envelope Rendering — read_file / search_files Acceptance Spec

**Status:** SUPERSEDED 2026-10-15 by [`spec_file_tool_result_interpretation.md`](spec_file_tool_result_interpretation.md). The 2026-10-08 assessment did not adopt this draft; R-TE1's producer change and R-TE3's read renderer are rejected.
**Date:** 2026-10-06
**Branch base:** `feat/textual-migration`
**Addresses:** R-TE1, R-TE2, R-TE3, R-TE4 (this spec)
**Test file:** `tests/tui/test_tool_envelope_rendering.py` (new)
**Estimated tests:** 23
**Depends on:** `2026-04-24-render-search-overhaul-spec.md` (R-TE4 extends `SearchRenderer`
and `VirtualSearchList` from R-Sr1/R-Sr3), `2026-04-24-render-visual-grammar-spec.md`
(uses `build_path_header`, `build_rule`, `SkinColors`, `glyph`).

---

## Summary

Audit of the six file/shell tools (grep, terminal, bash, read_file, write_file,
search_files) against their renderers and existing acceptance criteria:

| Tool | Category | Phase-C renderer (verified 2026-10-06, venv python) | Acceptance criteria |
|---|---|---|---|
| `terminal` | SHELL | `ShellOutputRenderer` (Rule 1, TEXT/low-conf) | Covered — `2026-04-24-render-shell-selection-streaming-spec.md` (IMPLEMENTED, 35 tests in `tests/tui/test_render_shell_selection_streaming.py`), `2026-04-22-bash-passthrough-spec.md` |
| `bash` | SHELL | same as `terminal` | Covered — same spec/tests |
| `write_file` | FILE | `WriteFileBlock` + `FileRenderer` (`render_stream_line` / R-X1 `finalize`) | Covered — `tests/tui/test_write_file_block.py`, `tests/tui/test_file_renderer_single_path.py` (8 tests), R-X1 in the render-shell spec |
| `grep` | SEARCH | no tool named `grep` is registered in this repo (`tools/file_tools.py:1220-1223`); the ToolSpec seed at `hermes_cli/tui/tool_category.py:559` routes any tool named `grep` through the SEARCH path | Covered via the search path below |
| `search_files` (content, not truncated) | SEARCH | `SearchRenderer` | Covered — `2026-04-24-render-search-overhaul-spec.md` (IMPLEMENTED, 30 tests in `tests/tui/test_render_search_overhaul.py`) |
| `search_files` (content, **truncated**) | SEARCH | **`FallbackRenderer` — raw minified JSON blob** | **GAP — R-TE1, R-TE2** |
| `read_file` | FILE | **`JsonRenderer` — JSON envelope, content as one escaped string** | **GAP — R-TE3** |
| `search_files` (files / count mode) | SEARCH | **`JsonRenderer` — raw JSON** | **GAP — R-TE4** |
| `search_files` (no matches) | SEARCH | **`JsonRenderer` — `{"total_count": 0}`** | **GAP — R-TE4** |

All GAP rows were verified deterministically on 2026-10-06 by running
`classify_content` + `pick_renderer(phase=ToolCallState.DONE, density=DensityTier.DEFAULT)`
on the exact result strings the tools produce. This spec closes the four gaps.
It is TUI-subsystem only plus one tool-layer fix (R-TE1, `tools/file_tools.py`).
No gateway changes.

---

## R-TE1 — Truncated search hint lives inside the JSON envelope

### Problem

`search_tool` (`tools/file_tools.py:1061`) appends a plain-text hint
**after** the JSON when results are truncated:

```python
result_json = json.dumps(result_dict, ensure_ascii=False)
# Hint when results were truncated — explicit next offset is clearer
# than relying on the model to infer it from total_count vs match count.
if result_dict.get("truncated"):
    next_offset = offset + limit
    result_json += f"\n\n[Hint: Results truncated. Use offset={next_offset} ...]"
return result_json
```

The appended text makes `json.loads(text)` raise in the classifier
(`hermes_cli/tui/content_classifier.py:122`, exception path at line 157), so the
JSON branch is skipped entirely and classification falls through to
`ResultKind.TEXT, 1.0`. `pick_renderer` Rule 4 then selects
`FallbackRenderer`, which renders the minified JSON blob verbatim.

Verified 2026-10-06:

```
search truncated+hint:  kind=text conf=1.0 -> FallbackRenderer
search truncated no-hint: kind=search conf=0.9 -> SearchRenderer
```

Truncation fires whenever a search exceeds `limit` (default 50) — the common
case for large repositories — so the default search display is a JSON blob.

### Fix

Move the hint into the JSON envelope as a `"hint"` key (same string content,
same offset computation). Remove the string append. The model-facing contract
is unchanged: the hint text is still present in the result, now inside the
`hint` field.

```python
result_dict = result.to_dict()
if count >= 3:
    result_dict["_warning"] = (...)          # unchanged
if result_dict.get("truncated"):
    next_offset = offset + limit
    result_dict["hint"] = (
        f"Results truncated. Use offset={next_offset} to see more, "
        "or narrow with a more specific pattern or file_glob."
    )
return json.dumps(result_dict, ensure_ascii=False)
```

### Tests (3)

- `test_truncated_search_result_is_pure_json` — create 55 temp files under
  `tmp_path`, each containing the needle `needle`; call
  `search_tool(pattern="needle", path=str(tmp_path), limit=50, task_id="t")`.
  Assert `json.loads(result)` succeeds; `data["truncated"] is True`;
  `"hint" in data`; `data["hint"]` contains `offset=50`; and the raw string
  after the final `}` is empty (no appended text).
- `test_hint_text_format_unchanged` — on the same fixture, assert the hint
  matches `r"Results truncated\. Use offset=50 to see more, or narrow with a more specific pattern or file_glob\."`.
- `test_non_truncated_result_has_no_hint_key` — single-match search on a small
  fixture: `json.loads(result)` succeeds and `"hint" not in data`.

---

## R-TE2 — Classifier tolerates a trailing `[Hint: ...]` block after JSON

### Problem

Any producer that appends text after a JSON payload (the pre-R-TE1 search
behavior, or a future tool) silently falls out of the classifier's JSON branch
and lands in `FallbackRenderer`. R-TE1 removes the only known producer, but
the classifier should not depend on every producer staying clean.

### Fix

In the JSON branch of `_classify` (`content_classifier.py:118-158`): when
`json.loads(text)` raises `JSONDecodeError`, retry **once** after stripping a
trailing hint block:

```python
_HINT_TRAILER_RE = re.compile(r"\n+\[Hint:.*?\]\s*\Z", re.DOTALL)
...
try:
    parsed = json.loads(text)
except json.JSONDecodeError:
    stripped = _HINT_TRAILER_RE.sub("", text)
    if stripped != text:
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None
    else:
        parsed = None
if parsed is None:
    pass  # existing fall-through to TABLE/LOG/CODE/TEXT
else:
    ... existing dict-subshape checks (matches / data / results / files / counts / empty) ...
```

Constraints:

- Exactly one retry, no loop. The regex only strips a block that is
  `\n\n[Hint: ...]` anchored at end-of-string — a `[Hint:` occurrence inside a
  JSON string value never matches the anchor.
- The retry path must run the **same** dict-subshape checks as the direct path
  (including the R-TE4 `files`/`counts`/empty shapes) — no duplicated logic;
  restructure so `parsed` flows into one check block.
- Confidence values are unchanged from the direct path (SEARCH 0.9, JSON 0.95).

### Tests (3)

- `test_json_with_trailing_hint_classifies_search` —
  `classify_content(payload)` with
  `output_raw = json.dumps({"total_count": 200, "matches": [{"path": "a.py", "line": 1, "content": "x"}]}) + "\n\n[Hint: Results truncated. Use offset=50 to see more.]"`
  and `args={"pattern": "x"}` → `kind == ResultKind.SEARCH`,
  `confidence == 0.9`, `metadata["source"]` absent (matches shape),
  `metadata["hit_count"] == 1`.
- `test_json_with_trailing_hint_classifies_json` —
  `output_raw = '{"a": 1}' + "\n\n[Hint: something]"` →
  `kind == ResultKind.JSON`, `confidence == 0.95`.
- `test_hint_trailer_no_false_positive` — two payloads: (a) valid JSON with a
  string value containing `"[Hint: not-a-trailer]"` mid-document → classifies
  exactly as before the fix (JSON 0.95, no trailer stripping occurred);
  (b) plain non-JSON text ending in `[Hint: x]` → `kind == ResultKind.TEXT`
  (the retry parses nothing and the fall-through is unchanged).

---

## R-TE3 — `ReadFileRenderer` unwraps the read_file envelope

### Problem

`read_file_tool` returns `json.dumps(result_dict)` where
`result_dict["content"]` is the `"N|line"` text of the file
(`tools/file_tools.py:678` — the normal success return; `ReadResult.to_dict`
shape at `tools/file_operations.py`). The classifier parses this as a plain
dict JSON (no `matches`/`data`/`results` subshape) →
`ResultKind.JSON, 0.95` (`content_classifier.py:156`) → `pick_renderer`
selects `JsonRenderer`.

`JsonRenderer.build()` (`hermes_cli/tui/body_renderers/json.py:98-117`)
pretty-prints the **whole envelope**, so the file content renders as one giant
escaped JSON string. Verified 2026-10-06:

```
{
  "content": "     1|def hello():\n     2|    return \"world\"\n ...",
  "total_lines": 4,
  "truncated": false
}
```

Two concrete defects:

1. The content is not syntax-highlighted, not line-numbered as a gutter, and
   the `N|` prefix is visible *inside* the string literal.
2. Any file whose pretty-printed envelope exceeds
   `tui.json.collapse_threshold` (default 200, `json.py:16`) collapses to a
   `{ N keys · Mm chars collapsed · [expand] }` summary — reading a 300-line
   file shows a summary line, not the file.

`read_file` is non-streaming (`tool_category.py:547`, `streaming=False`), so
the streaming-tier `FileRenderer` never fires for it; the Phase-C path is the
only path.

### Fix

1. New module `hermes_cli/tui/body_renderers/file_read.py` with
   `class ReadFileRenderer(BodyRenderer)`:

   ```python
   kind: ClassVar          # set at module level (same _set_kind() pattern as json.py:176-181)
   supports_streaming: ClassVar[bool] = False
   truncation_bias: ClassVar = "head"
   kind_icon: ClassVar[str] = "📄"
   ```

2. `can_render(cls_result, payload)` — checks in this order (cheap first;
   `can_render` runs in registry walks where `payload` may be a synthetic
   probe with only `category`):

   1. `cls_result.kind is not ResultKind.JSON` → `False`
   2. `getattr(payload, "tool_name", None) != "read_file"` → `False`
   3. `len(payload.output_raw or "") > 256_000` → `False` (size guard; the
      classifier already truncated at `_CLASSIFY_MAX_BYTES` for its own parse,
      but `output_raw` is the full result up to the 100k tool cap)
   4. `json.loads` must yield a dict with a **string** `"content"` key →
      `True`; any parse failure or missing/`null` content → `False`
      (`JsonRenderer` takes over, preserving current behavior for malformed
      envelopes).

3. Registry: import in `hermes_cli/tui/body_renderers/__init__.py` and insert
   `ReadFileRenderer` into `_PHASE_C_RENDERERS` **immediately before**
   `JsonRenderer` (more specific wins the Rule 3 walk; the KO-2 override walk
   needs no change — `ReadFileRenderer` is kind-axis-keyed like
   `JsonRenderer` and is not in the skip-list). Add to `__all__`.

4. `build()` (and `build_widget()` delegating to the same body builder so
   Phase-C ToolBlock and the widget path stay identical):

   - Parse the envelope: `data = json.loads(self.payload.output_raw)`.
   - Split `data["content"]` into lines; strip the gutter per line with
     `re.match(r"^\s*(\d+)\|(.*)$", line)`; capture the **first** and
     **last** gutter numbers as `start_line` / `end_line`. Lines that do not
     match (should not occur) are kept verbatim without renumbering.
     Fallback when `content` is empty or has no gutter: `start_line =
     int(self.payload.args.get("offset", 1) or 1)`, `end_line = start_line - 1`.
   - Language: `from hermes_cli.tui.body_renderers.code import
     _detect_lang_from_path`; `lang = _detect_lang_from_path(path) or "text"`
     where `path = str(self.payload.args.get("path", ""))`; empty/unknown →
     `"text"`. (Reuse, do not re-implement, the extension table in `code.py`.)
   - Body: `rich.syntax.Syntax(code, lang, line_numbers=True,
     start_line=start_line, theme=self.colors.syntax_theme,
     background_color="default", word_wrap=True)`.
   - Header (via `build_path_header` from `_grammar.py`):
     `path` with `right_meta = f"{start_line}–{end_line} of {total_lines}
     lines"` when `data.get("total_lines")` is a positive int; `right_meta =
     f"lines {start_line}–{end_line}"` when unknown; header omitted entirely
     when `path` is empty and `content` is empty.
   - Footer — one dim line per present field, in order, via
     `Text(..., style=self.colors.muted)`:
     - `data.get("truncated") is True` → `f"truncated · read more with
       offset={end_line + 1}"`
     - `data.get("_warning")` (str) → the warning text, first line only
     - `data.get("_hint")` (str) → the hint text, first line only
   - `data["content"] == ""` → body is a single dim line `empty file`
     (header still shown when `path` present).

5. `summary_line(self, *, density=None, cls_result=None)` — mirrors
   `JsonRenderer.summary_line` (`json.py:129-131`): return
   `f"{basename} · {start_line}–{end_line} of {total_lines}"` with any unknown
   segment dropped; basename of `args["path"]`, or `read_file` when absent.

Out of scope (kept as `JsonRenderer`): error envelopes
(`{"error": ...}` from guards, dedup stubs, `BLOCKED` re-read results) —
`content` key is absent, so `can_render` returns `False` and behavior is
unchanged.

### Tests (8)

Pure unit; construct `ReadFileRenderer(payload, cls_result, app=None)` —
`colors` is a lazy property returning `SkinColors.default()` for `app=None`
(do not patch, per the search-overhaul spec fixture note). Render via
`Console(width=100, record=True).export_text()`.

- `test_can_render_read_file_envelope` — `output_raw =
  json.dumps({"content": "1|a", "total_lines": 1})`, `tool_name="read_file"`,
  `cls_result` kind JSON → `can_render` is `True`.
- `test_can_render_rejects_non_read_file` — same envelope, `tool_name="cat"`
  → `False`; and `tool_name="read_file"` with envelope
  `{"content": null, "total_lines": 0}` → `False`.
- `test_can_render_rejects_unparseable` — `tool_name="read_file"`,
  `output_raw = "not json"` → `False` (JsonRenderer/Fallback path preserved).
- `test_build_strips_gutter_and_renumbers` — content
  `"     1|def f():\n     2|    return 1"` → exported plain text contains
  `def f():` and `return 1`, and does **not** contain `1|` or `2|` (gutter
  stripped; line numbers come from `Syntax(line_numbers=True)`).
- `test_build_detects_lang_from_path` — three fixtures with
  `args={"path": "x.py"}`, `{"path": "d/x.md"}`, `{}`: the body is a `Syntax`
  whose `.lexer.name` is `"python"`, `"markdown"`, and anything for the no-path
  case (assert `lang` fallback by checking the builder's chosen `lang`
  attribute is `"text"` — expose the chosen lang as
  `self._last_lexer` on the renderer for testability).
- `test_build_header_shows_range_and_total` — envelope
  `{"content": "100|x\n101|y", "total_lines": 1234}`,
  `args={"path": "a/b.py", "offset": 100}` → first line of the exported body
  matches `r"▸ a/b\.py · 100–101 of 1234 lines"`.
- `test_pick_renderer_routes_read_file` — end-to-end regression pin: build a
  `ToolPayload(tool_name="read_file", category=ToolCategory.FILE,
  args={"path": "x.py"}, output_raw=<300-line envelope>)`;
  `cls = classify_content(payload)`; `pick_renderer(cls, payload,
  phase=ToolCallState.DONE, density=DensityTier.DEFAULT) is
  ReadFileRenderer` (and `cls.kind is ResultKind.JSON`). This is the exact
  repro that currently returns `JsonRenderer`.
- `test_truncated_and_warning_footers` — envelope with `truncated=True`,
  `_warning="w1\nw2"` → footer region (exported plain text) contains
  `read more with offset=` and `w1`, does **not** contain `w2`.

---

## R-TE4 — files / count / empty search modes render via SearchRenderer

### Problem

`SearchResult.to_dict` (`tools/file_operations.py:188-206`) produces three
envelope shapes the classifier does not recognize as search:

| Mode | Envelope | Classifier result (verified 2026-10-06) | Renderer |
|---|---|---|---|
| files (`target="files"`) | `{"total_count": N, "files": [...]}` | `JSON 0.95` | `JsonRenderer` — raw JSON |
| count (`output_mode="count"`) | `{"total_count": N, "counts": {path: n}}` | `JSON 0.95` | `JsonRenderer` — raw JSON |
| no matches | `{"total_count": 0}` | `JSON 0.95` | `JsonRenderer` — `{"total_count": 0}` |

The classifier's JSON branch only special-cases `matches`/`data`/`results`
subshapes (`content_classifier.py:124-155`); everything else returns plain
JSON.

### Fix

1. **Classifier** — in the same dict-subshape check block that R-TE2
   consolidates, after the existing `matches` check:

   ```python
   # files mode: {"total_count": N, "files": [str, ...]}
   files = parsed.get("files")
   if isinstance(files, list) and all(isinstance(f, str) for f in files):
       return ClassificationResult(ResultKind.SEARCH, 0.9,
           {"hit_count": len(files), "query": arg_query, "json": True, "source": "files"})
   # count mode: {"total_count": N, "counts": {path: int}}
   counts = parsed.get("counts")
   if isinstance(counts, dict) and counts and all(isinstance(v, int) for v in counts.values()):
       return ClassificationResult(ResultKind.SEARCH, 0.9,
           {"hit_count": sum(counts.values()), "query": arg_query, "json": True, "source": "counts"})
   # empty result: {"total_count": 0} with no result lists
   if parsed.get("total_count") == 0 and "error" not in parsed:
       return ClassificationResult(ResultKind.SEARCH, 0.9,
           {"hit_count": 0, "query": arg_query, "json": True, "source": "empty"})
   ```

   Order matters: `matches` (existing) → `files` → `counts` → empty. An
   `error` envelope (`{"total_count": 0, "error": "bad path"}`) must **not**
   match the empty rule — it keeps rendering as JSON (today's behavior).

2. **SearchRenderer** — `_build_lines_list()` (`search.py`) reads
   `source = self.cls_result.metadata.get("source")` and dispatches before the
   existing group-parse:

   - `source == "files"`: one group. Header row:
     `(build_path_header(query, right_meta=f"{n} files", colors=self.colors),
     "header", None, None)` (with the two leading spaces the renderer already
     prepends in `build()`, per R-Sr2). One row per file:
     `(f"  {path}", "hit", path, None)`. `build()` renders these with
     `Text.from_ansi` as today; `build_widget()` feeds them to
     `VirtualSearchList` unchanged (the tuple shape is already
     `lines × 4`). Enter-to-open: the existing `action_open_selection`
     (`search.py:387-396`) passes `line=line_num` through verbatim, and
     `safe_edit_cmd` appends `+{line}` only when `line is not None`
     (`hermes_cli/tui/io_boundary.py:452`) — so a `line_num=None` row opens
     the file with no line anchor. **No code change required** for Enter.
   - `source == "counts"`: one group. Header:
     `build_path_header(query, right_meta=f"{n_files} files · {total} matches")`.
     One row per `(path, n)`, sorted by `n` descending, then `path` ascending:
     content span is the path, followed by a dim
     `f" · {n} matches"` span; tuple `("hit", path, None)` metadata (Enter
     opens the file, no line anchor).
   - `source == "empty"`: no groups. `_build_lines_list()` returns
     `[(f"  {glyph('·')} no matches for {query}", "blank", None, None)]`
     rendered in `self.colors.muted`. Footer reports `0 hits` (existing
     zero-state handling in R-Sr4 already covers empty line lists; this gives
     the empty state one visible line instead of a blank widget).
   - `source` absent (rg-text and matches-JSON shapes): existing behavior,
     unchanged.

3. **Hint display** — after R-TE1, a truncated content-search envelope
   carries a `hint` field. `SearchRenderer.build()` and the
   `VirtualSearchList` footer do not parse the envelope today; add: when the
   parsed envelope (matches-JSON shape) has `truncated is True`, append one
   dim line to the body: the `hint` string if present, else
   `f"showing {hit_count} of {total_count}"`. In `VirtualSearchList`, render
   it as an extra `"blank"`-kind row at the **end** of `_build_lines_list()`
   output (non-interactive; cursor clamping already ignores rows past the
   last hit via the existing clamp logic — verify, do not change).

### Tests (9)

Classifier tests use `classify_content` on a synthetic
`ToolPayload(tool_name="search_files", category=ToolCategory.SEARCH,
args={"pattern": "foo"}, output_raw=...)`. Renderer tests use the
`SearchRenderer(mock_payload, mock_cls_result, app=None)` fixture (per the
search-overhaul spec).

- `test_classify_files_mode_search` — `{"total_count": 3, "files": ["a.py", "b.py"]}`
  → `SEARCH`, `conf == 0.9`, `metadata["source"] == "files"`,
  `metadata["hit_count"] == 2`.
- `test_classify_counts_mode_search` — `{"total_count": 9, "counts": {"a.py": 5, "b.py": 4}}`
  → `SEARCH`, `source == "counts"`, `hit_count == 9`.
- `test_classify_empty_search` — `{"total_count": 0}` → `SEARCH`,
  `source == "empty"`, `hit_count == 0`.
- `test_classify_search_error_stays_json` — `{"total_count": 0, "error": "bad path"}`
  → `kind == ResultKind.JSON`, `conf == 0.95` (unchanged behavior).
- `test_files_mode_header_and_rows` — `build()` with a 2-file envelope and
  `metadata={"query": "*.py", "source": "files", "hit_count": 2}`: first line
  matches `r"▸ \*\.py · 2 files"`; each subsequent line equals `f"  {path}"`
  and no line matches `r"^\s*\d+ │"` (no line-number gutter).
- `test_counts_mode_rows_sorted_with_count` — counts `{"a.py": 5, "b.py": 9,
  "c.py": 1}` → row order `b.py`, `a.py`, `c.py`; each row contains the dim
  `· N matches` suffix with the correct N (assert via the Text spans of the
  `build()` output, not plain text).
- `test_empty_mode_no_matches_line` — `build()` with `source="empty"`,
  `query="foo"` → plain text contains `no matches for foo` and no `▸` group
  header.
- `test_files_mode_enter_opens_file` — `@pytest.mark.asyncio`. Mount
  `VirtualSearchList` with lines `[("  x.py", "hit", "x.py", None)]`;
  patch `hermes_cli.tui.body_renderers.search.safe_edit_cmd`; call
  `action_open_selection()`; assert called with `path == "x.py"` and that
  `line` was **not** passed (or passed as `None`).
- `test_truncated_hint_row` — matches-JSON envelope with 2 matches and
  `truncated=True`, `hint="Results truncated. Use offset=50 to see more."` →
  `_build_lines_list()` ends with one row whose text equals the hint string
  and whose kind is `"blank"`; a non-truncated envelope ends with no hint row.

---

## Implementation order

1. **R-TE1** first — tool-layer change; makes every later repro deterministic
   (truncated searches classify correctly once the hint moves inside the
   JSON). Runs against the tool's existing test suite plus the 3 new tests.
2. **R-TE2** — classifier hardening; independent of R-TE1 (tests use the
   legacy appended-hint shape on purpose) but must land in the same change
   window so the consolidated subshape block is written once.
3. **R-TE4** — classifier subshapes + `SearchRenderer` sources; depends on
   R-TE2's consolidated check block for the `files`/`counts`/empty branches
   to sit beside the R-TE2 retry path.
4. **R-TE3** last — new renderer + registry edit; independent of 2/4 but
   touches `__init__.py` REGISTRY, so land it after the classifier changes
   to keep the diff reviewable.

## Verification

- New file: `tests/tui/test_tool_envelope_rendering.py` (23 tests).
- Run: `pytest tests/tui/test_tool_envelope_rendering.py
  tests/tui/test_render_search_overhaul.py tests/tui/test_content_classifier.py
  tests/tui/test_tool_body_renderer_regression.py tests/test_file_tools.py -x -q`
  (regression set: search renderer, classifier, swap-regression, and the
  file_tools owner suite for R-TE1).
- Manual repro (post-merge): in the TUI, run `search_files` on a directory
  with >50 matching files (truncated path), a `target="files"` glob, an
  `output_mode="count"` query, and a `read_file` on a >200-line `.py` file —
  each must render via `SearchRenderer`/`ReadFileRenderer`, not as raw JSON.
