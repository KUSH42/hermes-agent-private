# CLI result boundary evidence

Stage 1 is complete. Real CLI start and completion callbacks reproduce four
search presentation gaps and an empty read body. No production change is
approved or implemented. Physical-terminal appearance and producer execution
remain unverified.

## Evidence scope

The probe exercises the committed source, rather than the assessment's dirty
copy. The callback region has no tracked change since the assessment revision.
The intervening CLI change concerns prompt-toolkit clipboard startup.

| Item | Recorded value |
| --- | --- |
| Source | `73f91c366208289b929ff7412794394e5b885689` |
| Branch | `feat/textual-migration` |
| Initial dirty paths | None |
| Size | 100 × 40 terminal cells |
| Runtime | Repository `venv/bin/python`; headless `HermesApp.run_test` |
| Configuration | Assessment configuration; layout v1; reduced motion; component defaults; no named skin |
| CLI metadata | Synthetic `MagicMock`; callbacks use a separate real `HermesCLI` instance constructed without startup |
| Replaced boundary | Local edit snapshot capture returns `None`; no agent runtime or provider is invoked |
| Result fixtures | `ReadResult.to_dict` and `SearchResult.to_dict`; synthetic content only |

The [probe](assets/2026-10-08-tool-rendering-stage-1/probe.py) calls
`HermesCLI._on_tool_start` and `_on_tool_complete` from worker threads.
`App.call_from_thread`, application facades, service completion, classification,
renderer selection, and mounting execute normally. The completion recorder
forwards to the real application method. No service result injection replaces
the CLI callback.

The [trace record](assets/2026-10-08-tool-rendering-stage-1/traces.json) contains
exact callback arguments, forwarded lines, complete summaries, actions,
classifier inputs, KIND, density, selected renderer, mounted renderer, body
widget types, and rendered screen strips. Screenshot exports accompany each
case in the same directory. Screen strips establish headless text, not physical
appearance. Body strips include the argument row inside `BodyPane`.

The truncated fixture retains one displayed hit, total count 55, and next
offset 50. The abbreviated fixture tests trailer interpretation, not the
producer's pagination correctness. The trailer spelling follows
`tools/file_tools.py:1056–1062`. The exact empty fixture is `{"total_count": 0}`.

## Observed results

Every required case reaches DONE. Reads were replayed in normal and verbose
modes, both with highlighting enabled and a real start callback.

| Case | Forwarded `result_lines` | Summary | KIND | Selected renderer | Mounted renderer | Visible body |
| --- | --- | --- | --- | --- | --- | --- |
| Read, normal | `None` | `✓ 140b` | EMPTY, 1.0 | `EmptyStateRenderer` | `FileRenderer` | One blank row; source text absent |
| Read, verbose | `None` | `✓ 140b` | EMPTY, 1.0 | `EmptyStateRenderer` | `FileRenderer` | Same blank body; no preview call |
| Truncated search | Raw JSON, blank line, hint | `✓ 55 matches · 1 files` | TEXT, 1.0 | `FallbackRenderer` | `StreamingSearchRenderer` | Raw envelope and hint; long rows clipped at captured width |
| Files-mode search | Raw JSON | `✓ 0 matches` | JSON, 0.95 | `JsonRenderer` | `JsonRenderer` | JSON fields `total_count: 1`, `files: [sample.py]` |
| Count-mode search | Raw JSON | `✓ 0 matches` | JSON, 0.95 | `JsonRenderer` | `JsonRenderer` | JSON fields `total_count: 2`, `counts: {sample.py: 2}` |
| Exact empty search | Raw JSON | `✓ 0 matches` | TEXT, 1.0 | `FallbackRenderer` | `StreamingSearchRenderer` | Raw `{"total_count": 0}` envelope |

Read actions are `open_first` and `copy_body`. The copy payload is the entire
140-byte envelope, rather than the file content. The producer fixture reports
`file_size=27`; the summary measures serialized result bytes.

Truncated search actions are `open_first`, `copy_paths` with `sample.py`, and
`edit_cmd` with `needle`. The summary has a count chip, but no truncation chip
or load-next action. Files/count modes offer only `edit_cmd`; files mode has
no file artifact or open action. Empty search offers only `edit_cmd` with
`absent`. The trace record owns the complete action payloads.

### Read preview gate

The started verbose replay confirms that `_was_streaming=True` suppresses the
static preview. Verbose mode alone does not restore a read body. FILE is absent
from the generic completion-line categories at `cli.py:12742–12745`.
Consequently, read classification receives an empty string.

A separate completion-only replay exercises the static preview branch. The
conditions are verbose mode, highlighting enabled, and no active stream ID.
The helper also requires nonempty content and a recognized file extension
(`agent/display.py:771–799`). The synthetic `.py` result generates a filename
header and both numbered content lines.

The current `HermesApp` has no `mount_tool_block` method. The static branch's
call at `cli.py:12689–12697` therefore fails before mounting. The enclosing
highlight exception path logs the failure at debug level. The completion
facade still executes, but no started view exists, so the service reports a
missing view. This secondary replay demonstrates an unavailable preview path;
it does not establish normal completion without a start as an accepted lifecycle.

### Trailer and selection boundaries

`tool_result_parse.parse` removes the search hint before dispatch at
`tool_result_parse.py:1241–1244`. `search_result_v4` then repeats hint parsing
at line 663, after the offset is gone. The summary counts the JSON matches but
cannot create its truncation chip or load-next action.

The body path receives the original hint. JSON decoding therefore fails, and
KIND resolves to TEXT. The selected fallback does not mount: completion retains
the streaming renderer for TEXT and EMPTY at
`tool_panel/_completion.py:479–481`.

Files/count summaries fall through `_parse_search_json` because the envelope
has no `matches` list (`tool_result_parse.py:565–580`). The web fallback counts
an absent `data.web` list as zero. KIND independently resolves to JSON.

The exact empty envelope fails the classifier's length/newline gate at
`content_classifier.py:121`. Its KIND is TEXT, not JSON. Empty-search behavior
must depend on recognized search semantics, rather than envelope length.

## Owners and candidate regression assertions

These assertions describe acceptance intent for future specs. No test or
production file changes in this stage.

| Confirmed gap | Owner | Candidate test and assertion |
| --- | --- | --- |
| Read content never reaches the started body | `cli.py:_on_tool_complete`; service completion consumes `result_lines` | `test_started_read_retains_content_for_inspection`: invoke both real callbacks; completed body contains both file lines in normal and verbose modes |
| Read summary/copy describes envelope bytes | `tool_result_parse.py:file_result_v4` | `test_read_summary_and_copy_describe_file_content`: summary uses the agreed file metric; copy action contains decoded content, not transport JSON |
| Truncated summary loses next offset | `tool_result_parse.py:parse`, `search_result_v4` | `test_truncated_search_keeps_pagination_available`: summary retains offset 50, a truncation indicator, and its load-next action |
| Truncated body displays envelope/trailer | CLI forwarding; classifier; search renderer integration | `test_truncated_search_remains_recognizable`: real callbacks mount search content containing the hit; raw envelope and producer hint do not remain visible |
| Files/count summaries report zero | `tool_result_parse.py:_parse_search_json`, `search_result_v4` | `test_search_modes_preserve_reported_totals`: files mode reports one file and a file action; count mode reports two matches without a false zero |
| Files/count bodies become generic JSON | `content_classifier.py`; renderer registry and search body owner | `test_search_modes_present_search_results`: real callbacks mount mode-aware search content; assert actual mounted body, not only picker output |
| Exact empty search displays raw envelope | Search semantic interpretation; completion swap/body suppression | `test_empty_search_communicates_no_results_without_transport_json`: summary communicates zero results; body contains no raw empty envelope |
| Static verbose preview calls a missing facade | `cli.py` static read branch; `HermesApp` integration | `test_verbose_read_preview_uses_available_application_api`: exercise the agreed preview path; generated content mounts through an existing API |

File summary metric and empty-body presentation remain policy choices for
stage 4. Tests must assert the selected policy, rather than assume byte count
or body suppression before review.

## Normalization conclusion

A shared interpretation before the summary/body split can preserve decoded
content, mode, totals, truncation state, and next offset. The traces support
that direction, but interpretation alone cannot resolve every observed gap.

The CLI must also forward read content into the started block. Search consumers
must recognize files/count/empty modes. An EMPTY picker result alone cannot
suppress the mounted body because the completion path retains the old renderer.
The unavailable static-preview facade is a separate integration gap.

A smaller alternative uses tool-specific CLI forwarding and parser/classifier
corrections while retaining the current interfaces. The traces support those
bounded changes too. That alternative must name one owner for decoded search
metadata, rather than duplicate trailer parsing. Stage 4 must compare the
shared model against the smaller changes after stages 2 and 3 provide evidence.
No normalization API or production fix is prescribed here.

## Verification and skipped checks

Replay all seven cases with the following command from the repository root:

```bash
PYTHONPATH=. TZ=UTC LANG=C.UTF-8 venv/bin/python docs/reports/assets/2026-10-08-tool-rendering-stage-1/probe.py
```

The final replay completes successfully and writes seven traces and seven SVG
exports. A second replay removes whitespace-only SVG lines and reproduces
the recorded KIND and mounted-renderer findings. An output-check assertion
initially expected uppercase `DONE`; the serialized state value is `done`.
The corrected check passes. An initial probe setup failed because `HermesApp.mount_tool_block`
is absent. The corrected recorder wraps the preview helper and preserves the
real missing-facade behavior, rather than adding a synthetic mount method.

The existing callback regression check passes:

```bash
scripts/run_tests.sh tests/tui/test_tool_call_lifecycle_regression.py::TestCompletionLifecycle::test_cli_completion_search_web_passes_result_lines -q
```

Result: `1 passed in 1.07s`. An initial command used the nonexistent class
`TestCLICompletionRouting`; pytest collected no test and exited 5. The command
above uses the actual class. No assertion failure occurred.

Full-suite baseline and verification runs are skipped because production code
and tests are unchanged. The whole TUI suite is prohibited by project rules.
The added/changed-test run is skipped because no test changes. The existing
single-test check supplies supporting evidence only; it does not replace the
mounted callback traces. Physical-terminal checks and producer execution are
outside stage 1. No npm check is used as Textual evidence.

Skill updates are skipped: the checked Codex skill tree has no qualifying
user-authored domain skill, and project `.codex` is a file. The TUI skill update
rule applies to implementations that touch TUI code; this stage changes report
assets only. Memory updates are skipped because this note and the plan record
all findings and the handoff. No additional external constraint or user
correction requires separate durable memory.

## Next stage

Stage 2 must use the real UI handlers to verify retry, call-ID reuse, late
output, and approval preview. Reuse the callback/thread approach in the probe
where suitable. Do not treat the completion-only preview diagnostic as approval
preview acceptance. Implementation authorization remains absent.
