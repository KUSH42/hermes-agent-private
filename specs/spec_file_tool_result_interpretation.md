# Tool rendering — File-tool result interpretation spec

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-15
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `6f501612e0c`
**Concept owners:** `docs/concept.md` "KIND owns *recognition*", UX guarantee 2, "Renderer swap clear-on-no-stream (v3.9, AUD7-JSON)", "Renderer purity rules" rule 2, and "Implementation map" › "KIND"; `docs/renderers-concept.md` "Swap semantics" step 2
**Addresses:** FRI-1, FRI-2, FRI-3, FRI-4 (deferred items in `specs/2026-10-08-tool-rendering-normalization-spec.md`, "Deferred scope and policy blockers")
**Test file:** `tests/tui/test_file_result_model.py` (new)
**Estimated tests:** 18

---

## Summary

The read summary reports the size of the transport envelope, not the size of
the returned `content` field (line-number prefixes included). `search_files` results in files mode, count mode,
and empty form show a false zero or raw JSON. A truncated content search shows
the raw envelope and the producer hint. This spec adds one interpretation
owner for the `read_file` and `search_files` wire formats. For `read_file`,
only the summary size changes; N1 already forwards the file content to the
body. For `search_files`, the summary, the classifier, and `SearchRenderer`
present each recognized result as content hits, file rows, count rows, or a
no-results message. The producer output
and the archive copy source stay unchanged. Non-archive copy of a
`search_files` body follows `SearchRenderer.copy_text` (FRI-4).

## Scope and owners

In scope: three of the deferred items that
`specs/2026-10-08-tool-rendering-normalization-spec.md:116-125` lists: read
summary and copy (FRI-2), files/count/empty search results (FRI-3, FRI-4),
and truncated search body recognition (FRI-4). FRI-1 is the shared owner
they depend on. The fourth item, the static verbose preview, is excluded
below.

Excluded:

- Producer changes in `tools/file_tools.py` or `tools/file_operations.py`. The
  October 6 draft's R-TE1 producer change and its new read renderer stay
  rejected (normalization spec line 127). That line also still calls the
  October 6 draft `DRAFT`; after D4 the statement is stale. It is flagged
  for cleanup in the normalization spec, not edited here.
- The static verbose read preview without a start callback
  (`cli.py:13201-13228`, the `read_file` branch of the static preview). Its lifecycle has no decision yet.
- Pagination dispatch. N2 restores the action only.
- `web_search`, `web_extract`, and other SEARCH tools. Their shapes keep the
  current parsers.
- `read_file` error results and envelopes without a string `content` field.
  A binary result carries `content: ""` and an `error` field
  (`tools/file_operations.py:100, 113-114`), so it takes the error path. Dedup
  `status: unchanged` (`tools/file_tools.py:556-562`) and blocked results have
  no `content` field. Image results have `content: ""` and no error, but
  `read_file` cannot return them: its extension guard
  (`tools/file_tools.py:491`) blocks binary and image files first.
- A `search_files` page past the end. With `offset >= total_count`, every
  paginating producer returns an empty page, and `SearchResult.to_dict`
  (`tools/file_operations.py:188-205`, the owner) drops the empty list. The
  result is `{"total_count": N}` with N greater than 0. The model returns
  `None`, and the summary and body keep their output at `6f501612e0c`.
  Exception: the `find` fallback sets `total_count=len(files)` after
  pagination (`tools/file_operations.py:1650-1656`), so its page past the
  end is `{"total_count": 0}`. That form cannot be told apart from a true
  empty result and shows the no-results message.
- History-paged bodies (`_history_requires_paged_body`). They keep the
  paged caption.
- The model-facing `_warning` field. The body omits it, as N1 already does for
  reads.

Superseded: this spec replaces the intent of R-TE2, R-TE3, and R-TE4 in
`specs/2026-10-06-tool-envelope-rendering-spec.md`. That draft's header is
`SUPERSEDED` and links here (decision D4).

Dependencies: N1 and N2 (normalization spec, IMPLEMENTED). FRI-2, FRI-3, and
FRI-4 depend on FRI-1. No identity or archive-only work is a prerequisite.

Concept assessment: KIND keeps its vocabulary. `search_files` results resolve
to the existing `SEARCH` value; this is a resolver change, not a vocabulary
change. `SearchRenderer` declares `supports_streaming = False`
(`body_renderers/search.py:452-455`). The swap therefore clears the raw
streamed lines before it builds the widget (`docs/renderers-concept.md`,
"Swap semantics", step 2). No concept owns file-tool envelope
interpretation. The rules apply only to two tools, so no new concept is
recommended. `docs/web-renderers-concept.md` W-1 is a precedent for keeping
the original payload; it does not own file tools.

Concept drift found during drafting (report only, no edit):

- `docs/concept.md` "Renderer swap clear-on-no-stream" lists three renderers
  that require the clear. `SearchRenderer` also declares
  `supports_streaming = False`. This is a factual-correction candidate.
- The `AGENTS.md` "Concept docs" table omits `docs/web-renderers-concept.md`,
  which `hermes_cli/tui/web_result_model.py:1` cites as its owner.

Duplicate definitions (rule 15, report only): JSON search parsing for
`matches` exists three times: `tool_result_parse.py:567-582`,
`body_renderers/search.py:128-196`, and `content_classifier.py:123-135`.
They also parse web and extraction shapes. This spec does not merge them.
FRI-1 makes the new module the owner for `search_files` only.

---

## FRI-1 — One interpretation owner for read and search envelopes

### Problem

No module owns the TUI reading of the file-tool wire formats.
`cli.py:13275-13289` decodes the read `content` field inline (N1). The
truncation trailer regex lives in `tool_result_parse.py:636-647`. The three
search parsers listed above require a `matches` list. None of them
recognizes the files, count, or empty forms that
`tools/file_operations.py:179-205` (`SearchResult.to_dict`) produces.

### Fix

Add `hermes_cli/tui/file_result_model.py`. Its docstring cites
`tools/file_tools.py` and `tools/file_operations.py` as wire-format owners.
The module imports nothing from `tool_result_parse`. It has a module logger.

1. Move `_TRUNC_HINT_RE` and `_strip_truncation_hint` from
   `tool_result_parse.py:636-647` into the module as `TRUNC_HINT_RE` and
   `strip_truncation_hint(text) -> tuple[str, int | None]`. Keep the behavior
   unchanged, including the match anywhere in the text. Add
   `TRUNC_TRAILER_RE = re.compile(r"\n\n" + TRUNC_HINT_RE.pattern + r"\s*\Z")`
   for the producer trailer at the end of the text. In `tool_result_parse.py`, import
   `strip_truncation_hint as _strip_truncation_hint` so that existing callers
   at lines 669, 1148, and 1285 and `tests/tui/test_tool_body_compose.py:228-240`
   keep working.
2. Add `read_file_content(output_raw: str) -> str | None`. It returns the
   `content` value when `output_raw` decodes to a JSON object whose `content`
   value is a string. Otherwise it returns `None`. On `ValueError`, it logs at
   debug level with `exc_info=True`.
3. Replace the inline decode in `cli.py:13275-13289` with a call to
   `read_file_content`. Keep the guard conditions and the `splitlines()`
   result unchanged.
4. Add `SEARCH_FILES_TOOL = "search_files"`, a frozen dataclass
   `SearchFilesResult`, and
   `interpret_search_files_result(output_raw: str) -> SearchFilesResult | None`.

```python
@dataclass(frozen=True)
class SearchFilesResult:
    mode: str                          # "content" | "files" | "count" | "empty"
    total_count: int
    envelope_text: str                 # JSON text without the trailer or guardrail suffix
    files: tuple[str, ...] = ()        # files mode, producer order
    counts: tuple[tuple[str, int], ...] = ()  # count mode, producer order
    next_offset: int | None = None
    row_count: int = 0                 # matches, files, or count entries
```

Interpretation steps, in order:

1. Remove a tool-loop guardrail suffix with `_GUARDRAIL_SUFFIX_RE`
   (owner: `hermes_cli/tui/guardrail_signal.py:19`). The summary parser
   receives the unstripped result (`cli.py:13074`). The classifier receives
   stripped lines (`cli.py:13292`) or, with history enabled, the unstripped
   result (`services/tools.py:2023-2025`). Every caller must reach the same
   mode.
2. If `TRUNC_TRAILER_RE.search` finds the trailer in the remaining text, remove the match and
   set `next_offset` from group 1. The rest is `envelope_text`. Hint text
   inside a match line is not a trailer and stays in the JSON.
3. Decode `envelope_text` with `json.loads`. On `ValueError`, log at debug
   level with `exc_info=True` and return `None`. If the value is not a dict,
   return `None`.
4. If the dict has an `error` key, return `None`. Error results keep the
   existing error path.
5. `total_count` must be an `int` that is not a `bool` and is at least 0.
   Otherwise return `None`.
6. Type-check each of `matches`, `files`, and `counts` that exists in the
   dict. `matches` must be a list. `files` must be a list of strings.
   `counts` must be a dict whose keys are strings and whose values are `int`
   values that are not `bool`. A wrong type returns `None`. Then drop every
   `counts` entry whose value is 0: the grep fallback runs `grep -c`, which
   reports `path:0` for each scanned file (`tools/file_operations.py:1861-1871`).
   `counts` and `row_count` use the remaining entries, in producer order. An
   all-zero `counts` with `total_count=0` therefore gives `mode="empty"`. A
   result key is present when it exists with the right type and is not empty. An empty
   container of the right type is absent. The model ignores all other keys,
   including `truncated` and `_warning`.
7. Select the mode from the present keys by the table below.

### Behavior table

| Present keys | `total_count` | Result |
| --- | --- | --- |
| `matches` only | any valid | `mode="content"`, `row_count=len(matches)` |
| `files` only | any valid | `mode="files"`, `files` in order, `row_count=len(files)` |
| `counts` only | any valid | `mode="count"`, `counts` in dict order, `row_count=len(counts)` |
| none | 0 | `mode="empty"`, `row_count=0` |
| none | greater than 0 | `None` |
| two or more | any | `None` |
| `error` key, invalid JSON, non-dict, invalid `total_count`, or wrong key type | any | `None` |

A trailer at the end of any recognized envelope sets `next_offset`, with or
without a guardrail suffix after it. Neither the trailer nor the suffix
appears in `envelope_text`.

### Acceptance criteria

- `FRI-1-AC1`: Given each recognized row of the behavior table (content,
  files, count, empty) as an `output_raw` string, in four variants (plain,
  with the producer trailer from `tools/file_tools.py:1061`, with a guardrail
  suffix, and with both), `interpret_search_files_result` returns the listed
  mode, `total_count`, `row_count`, `files` and `counts` in producer order,
  and `next_offset`. Given each rejected row, it returns `None`. Hint text
  inside a match line stays in `envelope_text` and sets no `next_offset`.
  `read_file_content` returns the `content` value only for a JSON object
  with a string `content` field. Zero-valued `counts` entries never appear
  in the result. Any mismatch fails.
  Verification: `tests/tui/test_file_result_model.py`, run with
  `scripts/run_tests.sh`.
- `FRI-1-AC2`: Given the N1 inputs, `cli.HermesCLI._on_tool_complete` still
  forwards the same `result_lines` after step 3. Any change in the existing
  `TestReadForwarding` results fails. Verification: the existing tests in
  `tests/tui/test_tool_call_lifecycle_regression.py`.

### Tests (4)

- `test_search_files_model_recognizes_each_result_form` — parameterized over
  content, files, count, and empty envelopes, each in the four FRI-1-AC1
  variants, plus a grep-style count envelope with mixed zero and non-zero
  entries (only the non-zero rows remain) and an all-zero one
  (`mode="empty"`); asserts mode, `total_count`, `row_count`, the order of
  `files` and `counts`, and `next_offset` (FRI-1-AC1). Each later issue depends on
  this mode decision.
- `test_search_files_model_removes_trailer_and_keeps_next_offset` —
  parameterized over a truncated content envelope with the producer trailer,
  the same envelope with a guardrail suffix after the trailer, and an
  envelope whose match line contains the hint text. The first two give
  `next_offset=50` and `envelope_text` without `[Hint:` or `[Tool loop`. The
  third gives `next_offset=None` and keeps the line (FRI-1-AC1). The body must never show
  the trailer, and match content must never be cut.
- `test_search_files_model_rejects_unrecognized_envelopes` — parameterized
  over an `error` key, a `bool` total, a string total, a negative total, a
  positive total with no result key, two result keys, a non-list `matches`, a
  non-string file entry, a `bool` count value, a string count value, a list
  top level, and non-JSON text; each returns `None` (FRI-1-AC1). Unknown shapes must keep the existing
  display, not a false "no matches".
- `test_read_file_content_returns_only_string_content` — parameterized over a
  string, an empty string, a missing field, a non-string field, and malformed
  JSON (FRI-1-AC1). Reads without file text must not pretend to have content.

---

## FRI-2 — Read summary measures the returned content

### Problem

`tool_result_parse.py:356-366` measures `raw`, the whole JSON envelope.
Stage 1 recorded `✓ 140b` for a result whose producer reported
`file_size=27` (`docs/reports/2026-10-08-tool-rendering-stage-1.md:52-61`).
The `read_file` ToolSpec declares `primary_result="bytes"`
(`tool_category.py:547`), so the metric stays bytes.

Copy evidence, no change required: the `copy_body` action payload from
`_make_copy_body(raw)` has no consumer. `_footer.py:67` maps `copy_body` to
`action_copy_body`, and `_actions.py:284-294` copies `archive_copy` or
`copy_content()`. Without the archive, `copy_content()` returns the decoded
lines that N1 forwards. With the archive, the copy is the archive source. The
user decided on 2026-10-13 to keep the archive source as the copy payload
(`specs/2026-10-13-web-renderers-output-copy-spec.md:431-433`). Decision D2
keeps that rule for `read_file`.

### Fix

In the read branch of `file_result_v4`, if `ctx.start.name == "read_file"`,
call `read_file_content(raw)`. `raw` is the text that `file_result_v4`
receives, after `parse` removes the truncation hint (TB3-17,
`tool_result_parse.py:1281-1286`). FRI-2 does not change that strip. If the result is a string, set
`size = len(content.encode("utf-8", errors="replace"))`. Otherwise, and for
every other tool in the branch, such as `view`
(`hermes_cli/tui/tool_category.py:553`), keep the current envelope
measurement. The `errors="replace"` argument is required: JSON escapes can
decode to lone surrogates. The bytes chip uses the same size. Chip kinds,
actions, and artifacts stay unchanged.

### Behavior table

| Read result | Summary primary |
| --- | --- |
| Envelope with string `content`, empty included | `✓ <humanized UTF-8 bytes of content>`; `✓ 0b` for empty |
| Envelope without string `content`, non-JSON, or a guardrail suffix after the JSON | Current envelope byte count |
| Error result | Current error summary |

### Acceptance criteria

- `FRI-2-AC1`: Given a successful `read_file` envelope with string `content`,
  empty included, `tool_result_parse.parse` returns a primary and a bytes chip
  that equal the humanized UTF-8 size of the `content` value decoded from the
  text after the TB3-17 strip. A primary that equals the
  envelope size fails. Verification: `tests/tui/test_file_result_model.py`.
- `FRI-2-AC2`: Given the second and third rows of the behavior table, the
  summary equals the output at `6f501612e0c`. Verification: the same file.

### Tests (2)

- `test_read_summary_measures_returned_content` — parameterized over
  non-empty and empty `content` (FRI-2-AC1). The primary and the bytes chip use the size
  of `content`, and that size differs from the envelope size in each fixture.
  The summary must describe what the user reads.
- `test_read_summary_without_string_content_keeps_current_summary` —
  FRI-2-AC2. Parameterized over a `status: unchanged` envelope, non-JSON
  text, a string-content envelope followed by a guardrail suffix, and the
  producer binary result `{"content": "", "is_binary": true, "error": "..."}`
  with `is_error=True`. The first three expect the envelope byte count; the
  last expects the current error summary. The change must not invent a
  size or alter the error summary.

---

## FRI-3 — `search_files` summary for files and count modes

### Problem

`search_result_v4` (`tool_result_parse.py:650-732`) uses `_parse_search_json`,
which requires a `matches` list (lines 578-581). Files and count results fall
into the web fallback at lines 677-685 and report `✓ 0 matches` with only
`edit_cmd` (stage 1 report, lines 55-56 and 64-66). Content and empty results produce
the correct summary unless a guardrail suffix follows the JSON. With the
suffix, `json.loads` fails and the fallback counts lines
(`tool_result_parse.py:677-685`): `{"total_count": 0}` plus a suffix shows
`✓ 2 matches`.

### Fix

In `search_result_v4`, after the `is_error` branch and before the strip at
line 669, add a `search_files` branch: if `ctx.start.name ==
SEARCH_FILES_TOOL`, call `interpret_search_files_result(raw)`. If the result
mode is `files` or `count`, return the summary from the table below. If the
mode is `content` or `empty`, continue with the current code on
`model.envelope_text` in place of `raw`, and use `model.next_offset` as the
offset that the strip at line 669 returns today. If the model returns `None`,
continue with the current code on `raw`. Build file artifacts
with the same `Artifact(label=basename, path_or_url=path, kind="file")` form
as `_extract_search_artifacts`. Apply the same `_ARTIFACT_DISPLAY_CAP` rule for
`artifacts_truncated`. Keep the query, `edit_cmd`, truncation chip, and
`load +<offset>` retry action rules from lines 704-718.

### Behavior table

| Result | Primary | Count chip | Artifacts | Actions, in order |
| --- | --- | --- | --- | --- |
| Files mode, `total_count=3`, files `a.py`, `b.py`, `c.py` | `✓ 3 files` | `Chip("3 files", "count", "neutral")` | 3 files, producer order | `open_first`, `copy_paths` (`a.py\nb.py\nc.py`), `edit_cmd` |
| Count mode, `total_count=3`, counts `a.py:2`, `b.py:1` | `✓ 3 matches · 2 files` | `Chip("3 matches", "count", "neutral")` | 2 files, producer order | `open_first`, `copy_paths`, `edit_cmd` |
| Files mode with trailer `offset=50` (count producers never set `truncated`, `tools/file_operations.py:1772, 1871`) | Same as row 1 | Same, plus `truncated` status chip with warning tone | Same | Same, plus `load +50` retry with payload `50` |
| Content mode or empty | Current output for the same envelope without a guardrail suffix, except that the `truncated` chip and the `load +<offset>` action follow `model.next_offset` | Current | Current | Current |
| Model returns `None` | Current output | Current | Current | Current |

The primary, the count chip, and the `· N files` suffix use the fixed plural
`files` at every count, as content mode does today
(`tool_result_parse.py:698`): one file gives `✓ 1 files`.
`edit_cmd` appears only when the query is non-empty, as today. Both modes
show the producer `total_count` as given. The producer value can be the page
length (`find` fallback, `tools/file_operations.py:1653-1656`) or a capped
total (rg paths, lines 1680-1699 and 1757-1760); the summary does not correct
it.

### Acceptance criteria

- `FRI-3-AC1`: Given rows 1-3 of the behavior table, `tool_result_parse.parse`
  with a `search_files` start returns the listed primary, chips, artifacts, and
  action kinds and payloads. A zero count for a non-empty files or count
  result fails. Verification: `tests/tui/test_file_result_model.py`.
- `FRI-3-AC2`: Given row 4 without hint text inside a match line, with and
  without a guardrail suffix, the summary equals the output at
  `6f501612e0c` for the input without the suffix. A content envelope with
  hint text inside a match line and no trailer gets the output at
  `6f501612e0c` without the `truncated` chip and without the `load` action. Given row 5, the summary equals the output at `6f501612e0c`. Verification: the
  same file.
- `FRI-3-AC3`: The existing N2 test
  `test_search_dispatch_keeps_next_page_available` still passes.

### Tests (4)

- `test_files_mode_summary_reports_files_and_file_actions` — FRI-3-AC1, the first table
  row. A files search must offer the files it found.
- `test_count_mode_summary_reports_total_matches` — FRI-3-AC1, the second table row. A
  count search must not report zero matches.
- `test_truncated_files_mode_keeps_next_page_available` — FRI-3-AC1, the third table row. Truncation must stay visible outside content mode.
- `test_other_search_files_forms_keep_current_summary` — parameterized over
  a content envelope, an empty envelope, each with and without a guardrail
  suffix, a content envelope with the `tools/file_tools.py:1061` trailer
  (`offset=50`), with and without a guardrail suffix, a content envelope with
  hint text inside a match line, and an `error` envelope (FRI-3-AC2);
  compares each summary with the FRI-3-AC2 expected output for that input.
  The trailer cases must keep the `truncated` chip and `load +50` with
  payload `50`. The N2 test does not reach this path: its hint follows one
  newline (`tests/tui/test_tool_result_parse.py:155`), so the model returns
  `None`. The new branch must
  not change forms that already summarize correctly.

---

## FRI-4 — `search_files` body presents every recognized result form

### Problem

The probe at `6f501612e0c` (`classify_content`, then `pick_renderer` with
DONE and DEFAULT) gives these results:

| Result | KIND | Renderer |
| --- | --- | --- |
| Truncated content with trailer | TEXT 1.0 | `FallbackRenderer` |
| Files mode | JSON 0.95 | `JsonRenderer` |
| Count mode | JSON 0.95 | `JsonRenderer` |
| Exact empty `{"total_count": 0}` | TEXT 1.0 | `FallbackRenderer` |

The trailer breaks `json.loads` at `content_classifier.py:125`. The empty
envelope fails the length gate at line 123. Files and count envelopes have no
`matches` list (lines 128-135). For TEXT, `_maybe_swap_renderer`
returns before any swap (`tool_panel/_completion.py:510-511`), so the raw
envelope and trailer stay in the body.

### Fix

1. In `classify_content`, after the web-tool branch
   (`content_classifier.py:204-215`) and before the cached path: if
   `tool_name == SEARCH_FILES_TOOL`, call
   `interpret_search_files_result(output_raw)` on the complete `output_raw`.
   If the result is not `None`, return
   `ClassificationResult(ResultKind.SEARCH, 1.0, {"hit_count": model.row_count,
   "query": query, "json": True, "mode": model.mode})`. If it is `None`,
   continue with the current path.
2. In `body_renderers/search.py`, add `NO_MATCHES_TEXT = "(no matches)"`. Use
   it for the two existing literals in `summary_line` (lines 595 and 597) and
   for the empty body.
3. Add `SearchRenderer._search_files_model()`. It returns
   `interpret_search_files_result(self.payload.output_raw or "")` when
   `self.payload.tool_name == SEARCH_FILES_TOOL`, else `None`. It reads only
   the payload, as renderer purity rule 2 requires (`docs/concept.md`,
   "Renderer purity rules").
4. Change `build`, `_build_lines_list`, `copy_text`, and `summary_line` by the
   table below. With `model is None`, each method keeps its current behavior.
   In content mode, each method passes `model.envelope_text` where it passes
   `self.payload.output_raw` today, so the trailer never reaches a parser.
   This includes the COMPACT branch of `summary_line`
   (`body_renderers/search.py:581-595`). In files, count, and empty modes,
   the `summary_line` value in the table applies at every density.

### Behavior table

Row text uses `"  " + build_path_header(path, right_meta=..., colors=colors)`,
the same prefix and helper as content-mode group headers.
`_build_lines_list` entries store the row's `.plain` string, as content-mode
headers do (`search.py:543-547`). File and count rows
have no rule separators between them. Count rows use the fixed plural
`matches`, as content-mode group headers use `hits` (`search.py:545`), so
`n=1` shows `1 matches`.

| Mode | `build` | `_build_lines_list` (more than 100 rows) | `copy_text` | `summary_line` |
| --- | --- | --- | --- | --- |
| content | Current grouped hits from `envelope_text` | Current entries from `envelope_text` | Current, from `envelope_text` | Current, from `envelope_text` |
| files | One row per file, `right_meta=""` | One `"hit"` entry per file: `(row_text, "hit", path, None)` | Paths joined by `\n` | `<total_count> file(s)` |
| count | One row per file, `right_meta="<n> matches"` | One `"hit"` entry per file: `(row_text, "hit", path, None)` | `<path>:<n>` lines joined by `\n` | `<total_count> hit(s)` |
| empty | `NO_MATCHES_TEXT` in the muted color | Not reached (`row_count=0`) | `NO_MATCHES_TEXT` | `NO_MATCHES_TEXT` |

`build_widget` keeps its rule: `hit_count` from metadata above 100 selects
`VirtualSearchList`. For files and count modes, `hit_count` is `row_count`.
`VirtualSearchList` needs no change for these entries. Its footer counts
`"hit"` entries (`search.py:309`), so it keeps its wording and shows
`<row_count> hits`: the rows on this page, not the producer total. Enter
opens the selected file with `line=None` (`search.py:393-402`). The sticky
header stays hidden because there are no `"header"` entries.

The empty-mode `copy_text` is non-empty on purpose. An empty string makes
`copy_content` fall back to the raw lines (`tool_blocks/_streaming.py:1357-1360`),
which would copy `{"total_count": 0}`.

### Acceptance criteria

- `FRI-4-AC1`: Given the four probe inputs and a content envelope without a
  trailer, `classify_content` with `tool_name="search_files"` returns SEARCH,
  confidence 1.0, and the matching `mode`. `pick_renderer` with DONE and
  DEFAULT returns `SearchRenderer`. Given an envelope with an `error` key,
  the result equals the result at `6f501612e0c`. Verification:
  `tests/tui/test_file_result_model.py`.
- `FRI-4-AC2`: Given a completed `search_files` panel for each probe input,
  `_update_kind_from_classifier` swaps the body to `SearchRenderer`. The
  mounted body text contains the expected rows or message. It contains no
  `{"total_count"` text and no `[Hint:` text. The block `copy_content()`
  equals the renderer `copy_text()`. Verification: the same file, with the
  streaming path that live `search_files` calls use
  (`tool_category.py:558`, `streaming=True`), in a mounted app built as in
  `tests/tui/test_tool_panel.py` (`_make_app`):
  `app.tools.start_tool_call("tc-1", "search_files", args)`, which opens the
  streaming block and registers the view that `complete_tool_call` requires
  (`services/tools.py:1806`; without a view, `complete_tool_call` returns
  early at `services/tools.py:1977-1980`), then `app.tools.complete_tool_call("tc-1", "search_files", args, input,
  is_error=False, summary=parse(ctx), result_lines=input.splitlines(),
  duration="0.1s")`, where `ctx` is a `search_files` parse context for the
  same input. No per-line append step runs: SEARCH results arrive as one
  blob (`cli.py:13260-13264`). `complete_tool_call` calls
  `close_streaming_tool_block` (`services/tools.py:2042-2046`), which calls
  `set_result_summary_v4` (`services/tools.py:1169-1172`), which reaches the
  real `_update_kind_from_classifier` (`tool_panel/_completion.py:692`) and
  `_swap_renderer`. The streamed raw lines must not remain in the body
  (`docs/renderers-concept.md`, "Swap semantics", step 2).
- `FRI-4-AC3`: Given files, count, empty, and truncated content envelopes,
  `SearchRenderer` `build`, `_build_lines_list`, `copy_text`, and
  `summary_line` at DEFAULT and COMPACT density return the values in each
  FRI-4 behavior-table cell that defines a value. The empty-mode
  `_build_lines_list` cell is "Not reached" and has no check. For fixtures
  without literal markers in match content, output that contains
  `{"total_count"` or `[Hint:` fails. Literal markers inside match content
  stay intact, as FRI-1 requires. Verification: the same file.
- `FRI-4-AC4`: In a real `hermes` process in tmux at 120x40, with a
  synthetic provider that issues `search_files` calls for the four probe
  forms and one `read_file` call, each completed block shows rows or the
  no-results message, and the read summary shows the content size. A visible
  raw envelope or trailer fails. Verification: the harness in
  `~/.hermes/tui-e2e-harness/` with a scratch `HERMES_HOME`; record the
  terminal type, size, OS, and capture paths. If the synthetic provider
  cannot issue these calls, mark this criterion unverified with the reason.

### Tests (8)

- `test_search_files_envelopes_classify_as_search` — parameterized over the
  four probe inputs and plain content; asserts SEARCH, 1.0, `mode`, and that
  `pick_renderer` with DONE and DEFAULT returns `SearchRenderer` (FRI-4-AC1).
  Recognition before reading needs the right KIND.
- `test_unrecognized_search_files_output_keeps_existing_classification` — an
  `error` envelope and non-JSON text give the same result as before the
  change (FRI-4-AC1). Error output must not look like an empty search.
- `test_files_and_count_bodies_show_rows_not_json` — FRI-4-AC3. Each `build`
  row's plain text equals `"  " + build_path_header(path, right_meta=...,
  colors=colors).plain`, count rows contain `2 matches`, and the text
  contains no `{`. `summary_line` at DEFAULT and COMPACT equals the table
  value. The user must read files, not transport JSON.
- `test_empty_search_body_says_no_matches` — FRI-4-AC3. `build` plain text
  and `summary_line` at DEFAULT and COMPACT equal `NO_MATCHES_TEXT`, and the
  `build` text carries the muted color. An empty result must say so in
  words.
- `test_truncated_content_body_shows_hits_without_trailer` — FRI-4-AC3.
  `build` contains the hit content and no `[Hint:`. `summary_line` at DEFAULT
  gives the current hit count and at COMPACT names the top hit. A variant
  with literal `[Hint:` text inside a match keeps that text in the rendered
  hit and copy payload, as FRI-1 requires. A variant
  with 101 hits gives `_build_lines_list` entries with no `[Hint:` text. The common large-repository case must
  stay readable.
- `test_large_files_result_uses_virtual_rows` — FRI-4-AC3. Parameterized
  over files and count mode: 101 rows give a `VirtualSearchList` with 101
  `"hit"` entries whose path is set, whose line is `None`, and whose
  `row_text` slot equals the matching `build` row's plain text. Large results must keep the bounded widget and stay openable.
- `test_search_copy_text_follows_result_form` — FRI-4-AC3. Parameterized over files,
  count, empty, and truncated content (current copy text from
  `envelope_text`, without `[Hint:`); asserts the `copy_text` column. Non-archive copy must
  match what the body shows.
- `test_completed_search_files_panel_mounts_search_body` — FRI-4-AC2 for all
  four probe inputs, including the `copy_content()` check. A picker result
  alone does not prove the mounted body.

---

## Implementation order

| Task ID | Criterion or owner link | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| FRI-T1 | FRI-1-AC1, FRI-1-AC2 | User implementation request, 2026-10-15 | Add `file_result_model.py`; move the trailer helper; reuse `read_file_content` in `cli.py` | complete | `scripts/run_tests.sh tests/tui/test_file_result_model.py tests/tui/test_tool_call_lifecycle_regression.py tests/tui/test_tool_body_compose.py tests/tui/test_tool_result_parse.py`; FRI-1 tests pass, no new failures | Isolated checkout at `edb4fcbab46` plus FRI changes: 96 FRI cases pass; targeted comparison adds no failures. See [evidence](fri-verification/SUMMARY.md). Integrated into the main checkout with matching SHA-256 hashes; post-change full suite timed out at 98%; the full comparison is unverified. |
| FRI-T2 | FRI-2-AC1, FRI-2-AC2 | FRI-T1 | Read branch of `file_result_v4` | complete | `scripts/run_tests.sh tests/tui/test_file_result_model.py tests/tui/test_tool_result_parse.py`; FRI-2 tests pass | Isolated checkout at `edb4fcbab46` plus FRI changes: 96 FRI cases pass; targeted comparison adds no failures. See [evidence](fri-verification/SUMMARY.md). Integrated into the main checkout with matching SHA-256 hashes; post-change full suite timed out at 98%; the full comparison is unverified. |
| FRI-T3 | FRI-3-AC1, FRI-3-AC2, FRI-3-AC3 | FRI-T1 | `search_files` branch in `search_result_v4` | complete | Same command as FRI-T2; FRI-3 tests and the N2 test pass | Isolated checkout at `edb4fcbab46` plus FRI changes: 96 FRI cases pass; targeted comparison adds no failures. See [evidence](fri-verification/SUMMARY.md). Integrated into the main checkout with matching SHA-256 hashes; post-change full suite timed out at 98%; the full comparison is unverified. |
| FRI-T4 | FRI-4-AC1, FRI-4-AC2, FRI-4-AC3 | FRI-T1 | Classifier branch; `SearchRenderer` mode rows | complete | `scripts/run_tests.sh tests/tui/test_file_result_model.py tests/tui/test_content_classifier.py tests/tui/test_render_search_overhaul.py tests/tui/test_tool_body_renderer_regression.py tests/tui/test_renderer_registry_streaming.py tests/tui/test_invariants.py`; FRI-4 tests pass, no new failures | Isolated checkout at `edb4fcbab46` plus FRI changes: 96 FRI cases pass; targeted comparison adds no failures. See [evidence](fri-verification/SUMMARY.md). Integrated into the main checkout with matching SHA-256 hashes; post-change full suite timed out at 98%; the full comparison is unverified. |
| FRI-T5 | FRI-4-AC4 | FRI-T2, FRI-T3, FRI-T4 | No code; real-terminal check | complete | tmux procedure in FRI-4-AC4; every block shows rows or the message | The 2026-10-16 first run failed on the pre-existing raw read body. RFB-1 (`2b71d80442a`) fixed that body. The 2026-10-17 re-run at `0dab2823dc3` passes in archive and legacy modes. See [evidence](fri-verification/SUMMARY.md#re-run-after-rfb-1). |
| FRI-T6 | Verification evidence | FRI-T1–FRI-T4 | Preserve full console logs; add incremental pytest result capture | complete | A forced timeout preserves completed pass/fail node IDs; the FRI test file still passes | The timeout probe preserves both completed call outcomes, including the intentional failure; the new FRI run passes 96 cases and records 290 events. See [capture evidence](fri-verification/SUMMARY.md#incremental-result-capture). |

Run each command once before FRI-T1 as the baseline, without
`tests/tui/test_file_result_model.py`, which FRI-T1 creates. Never run the whole
`tests/tui/` directory. Run `ruff check --select=F841,F821,F811 hermes_cli/tui/`
before each commit. Before setting `IMPLEMENTED`, run
`vulture hermes_cli/tui/ --min-confidence 80` and triage hits in the new
module and changed methods (`.claude/CLAUDE.md`, "Static-analysis
discipline", item 5).

## Verification evidence

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| FRI-1-AC1 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | `TestInterpretationOwner`: modes, types, order, suffixes, and read decoding pass | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-1-AC2 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | Existing `TestReadForwarding` passes at normal and verbose density | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-2-AC1 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | `TestReadSummary`: returned UTF-8 content size and bytes chip pass | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-2-AC2 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | `TestReadSummary`: fallback and error summaries pass | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-3-AC1 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | `TestSearchFilesSummary`: file/count summaries, actions, and artifacts pass | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-3-AC2 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | `TestSearchFilesSummary`: content, empty, error, and trailer compatibility pass | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-3-AC3 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | Existing `test_search_dispatch_keeps_next_page_available` passes | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-4-AC1 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | Classifier and renderer-picker cases pass | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-4-AC2 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | All four mounted streaming-completion cases pass, including body copy | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-4-AC3 | passed | `edb4fcbab46` plus FRI changes in isolated checkout | Linux, Python 3.11.13, Textual 8.2.8 | Combined targeted command in [evidence](fri-verification/SUMMARY.md#automated-acceptance) | Static rows, virtual rows, copy, empty color, and both densities pass | Post-change full suite timed out at 98%; full comparison unverified |
| FRI-4-AC4 | passed | `0dab2823dc3` (`dev`, includes RFB-1) | Linux 6.8.0-146, Python 3.11.13, tmux-256color 120x40 | [Re-run after RFB-1](fri-verification/SUMMARY.md#re-run-after-rfb-1) | All five calls show rows, the message, or the decoded read body; read summary `43b`; no raw marker in either mode | The first run (`edb4fcbab46`) failed on the raw read body; [initial evidence](fri-verification/SUMMARY.md#real-terminal-acceptance) keeps that record. Real-provider behavior remains unverified |

## Rollout and recovery

No durable data changes. The archive keeps the original tool result, and the
producers do not change. Recovery is a revert of the implementation commits.
An archived block rendered after a revert is classified again by the
reverted code.

## Open decisions

None. The user accepted the recommendation for each decision on 2026-10-15
("D1-D4 take your recommendations"):

- D1, read size: the summary shows the size of the returned `content`
  (FRI-2). The producer's whole-file `file_size` is not used.
- D2, read copy with the archive: the archive source stays the copy payload,
  following the 2026-10-13 output-copy decision. This spec does not change
  archive copy.
- D3, search presentation: file rows, count rows, and `(no matches)` (FRI-4).
- D4, October 6 draft: its header is `SUPERSEDED` with a link to this spec.

## Review log

- Pass 1 (2026-10-15, `spec-reviewer`, fresh context): 2 HIGH, 11 MEDIUM,
  5 LOW; all 18 applied, none rejected. Main changes: the guardrail suffix
  and an end-anchored trailer in FRI-1; type checks for every list key;
  FRI-2 limited to `read_file`, with the empty-content row under AC1;
  files and count rows in `VirtualSearchList` as `"hit"` entries; a
  non-empty empty-mode `copy_text`; a named mounted-app harness for
  FRI-4-AC2; a fourth FRI-3 test for unchanged forms (18 tests).
- Pass 2 (2026-10-15, `spec-reviewer`, fresh context): 1 HIGH, 6 MEDIUM,
  8 LOW; all 15 applied, none rejected. Main changes: FRI-3 content and
  empty modes use `envelope_text` so a guardrail suffix no longer gives a
  line count; the page past the end is excluded; read exclusions match the
  producer forms; `summary_line` uses `total_count` in files mode; new
  FRI-4-AC3 for renderer outputs; the baseline omits the new test file.
- Pass 3 (2026-10-15, `spec-reviewer`, fresh context): 0 HIGH, 4 MEDIUM,
  7 LOW; all 11 applied, none rejected. Main changes: the `find` fallback's
  page past the end shows the no-results message; FRI-3 truncation follows
  the end-anchored trailer; FRI-1-AC1 covers order, hint-in-match, and
  `read_file_content`; FRI-4 criteria renumbered so the renderer criterion
  is AC3 and the tmux check is AC4; the vulture check is listed.
- Pass 4 (2026-10-15, `spec-reviewer`, fresh context): 2 HIGH, 3 MEDIUM,
  2 LOW; all 7 applied, none rejected. Main changes: zero-valued `counts`
  entries are dropped, so an all-zero grep count is `empty`; FRI-3-AC2 and
  its test agree on the hint-in-match case; FRI-2 measures `content` after
  the TB3-17 strip; FRI-4-AC2 uses the streaming open, append, and close
  path; the page-past-the-end exclusion cites `SearchResult.to_dict`.
- Pass 5 (2026-10-15, `spec-reviewer`, fresh context): 0 HIGH, 2 MEDIUM,
  5 LOW; all 7 applied, none rejected. Main changes: FRI-4-AC2 uses
  `complete_tool_call` without per-line appends; FRI-3 states the fixed
  plural `files`; the summary limits the read change to the summary size;
  the stale normalization-spec line 127 is flagged.
- Pass 6 (2026-10-15, `spec-reviewer`, fresh context): 1 HIGH, 1 MEDIUM,
  3 LOW; all 5 applied, none rejected. Main changes: the FRI-4-AC2 harness
  opens the call with `start_tool_call` so `complete_tool_call` finds a
  view; FRI-3 tests cover the content trailer path; FRI-4 tests check exact
  row text, `row_text`, and the empty-mode color. The user said "dont start
  pass 7"; the pass 6 fixes are not re-reviewed.
- Pass 7 (2026-10-15, fresh reviewer): 0 HIGH, 1 MEDIUM, 1 LOW; both
  applied, none rejected. FRI-4-AC3 limits marker rejection to fixtures
  without literal markers and preserves match content; its test includes
  a literal-hint variant. Plan A10 now points to FRI-4-AC4 for tmux.
  The user resumed the review loop with "continue plan/handover"; the
  initial 10-pass allowance remains in force. The pass 7 fixes are reviewed
  in pass 8.
- Pass 8 (2026-10-15, fresh reviewer): 0 HIGH, 0 MEDIUM, 0 LOW at
  `cba5ad77be9`. No fixes or rejections. Set Status to APPROVED; the loop
  ends after 8 of the initial 10 passes. The estimate remains 18 tests.
  Implementation is not started; all runtime criteria remain unverified.
  Static checks at that revision pass: `git diff --check`, all 33 local
  Markdown link targets in the spec, plan, and handover exist, and the spec
  lists 18 unique test names. The link check resolves each relative
  Markdown target with Python `pathlib` after removing its fragment;
  heading anchors are not checked. The final check on Linux with Python
  3.11.13 includes the catalog: all 995 link targets exist after URL decoding;
  test-name and lifecycle checks pass. Runtime tests are skipped for this
  documentation-only task; the skill's package formatter is outside scope.
  Skill and memory updates are
  skipped: no new reusable knowledge or facts absent from tracked history.

---

## Change control

If an `APPROVED` or `IMPLEMENTED` spec changes required behavior, set `Status`
back to `DRAFT`. Name the changed issue IDs and mark their evidence unverified.
Reassess `Implementation` against the revised requirements. Derive
`Acceptance` from the [criterion results](#verification-evidence). Editorial
fixes preserve approval and valid evidence. Review and explicit
implementation authorization are required before implementing the revised
behavior.

---

## Test file layout

```python
# tests/tui/test_file_result_model.py

class TestInterpretationOwner: ...      # FRI-1, 4 tests
class TestReadSummary: ...              # FRI-2, 2 tests
class TestSearchFilesSummary: ...       # FRI-3, 4 tests
class TestSearchFilesBody: ...          # FRI-4, 8 tests
# Total: 18 tests
```

Use synthetic paths and content. Build summary contexts the way
`tests/tui/test_tool_result_parse.py` does. For FRI-4-AC2, use the mounted-app harness that
FRI-4-AC2 names.
