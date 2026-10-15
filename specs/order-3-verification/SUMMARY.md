# Order-3 partial-flush implementation evidence

The supported Textual producer preserves filtered Markdown source and submits
ordered completion flushes. All six SFP criteria pass within the scope below.
The final bounded regression has 567 passes, zero failures, and 16 skips.
The full suite, opt-in performance benchmarks, and real-provider behavior
remain unverified. Classic heading and table behavior is unchanged.

## Revision and environment

The tested base is `a1581980f137a54f8ac07af3f462677af6db7e86` with the CLI
and test changes in this implementation commit. The
[runtime hashes](runtime-hashes.json) identify the exact four runtime and test
files. Later documentation and skill edits do not change those files.
Linux `6.8.0-146-generic-x86_64`, Python `3.11.13`, and the repository's `venv`
run the checks. The test wrapper sets UTC, `C.UTF-8`, a fixed Python hash seed,
and removes credential variables. Terminal checks use `TERM=xterm-256color`.

The user authorizes implementation, an extension beyond the 25-file read
limit, and the third bounded regression run on 2026-10-15. No subagent,
concept change, dependency change, migration, or push runs.

## Acceptance criteria

The spec owns requirements; this table maps each criterion to evidence.

| Criterion | Result | Evidence and observed result |
| --- | --- | --- |
| SFP-1-AC1 | passed | `TestRawTextualSource` and [final regression](final-verified.log): exact source and existing parser projections match unsplit delivery. Grammar fixtures exercise every two-part split, one fragment, and individual characters, with rich rendering both enabled and disabled. Heading assertions check bold spans; table assertions check complete cells and the separator row. |
| SFP-1-AC2 | passed | Large-line and Unicode tests, functional resource regressions, and bounded archive reads. The large line exceeds the imported CLI cap; archive persistence uses 127-character chunks. Exhaustive two-part and character delivery also pass at real IO with a recording admission boundary, avoiding repeated archive copies. CLI line and speculative state remain empty. |
| SFP-1-AC3 | passed | Admission-failure tests use real IO and ingress rejection; each required submission fails once without fallback output. Classic streaming, speculative formatting, and buffer-cap regressions pass. |
| SFP-2-AC1 | passed | Unterminated heading, table, prose, and code cases pass through `_stream_delta(None)`. Repeated flushes create no source or entry. False-positive reasoning-tag recovery preserves the existing filter's retained text. |
| SFP-2-AC2 | passed | Generation and start callbacks run through real IO/ingress. Same-turn reset retains generation mounts. Tool start consumes the identified slot; the archive preserves prose before and after the tool. Delta and cumulative cases survive database close and reopen. |
| SFP-2-AC3 | passed | [Terminal result](live-result.json), terminal frames, and mounted-view observations below: raw preview before a newline, complete headings and table, tool order, resize, and process restart all pass. |

There are 18 named new tests and 34 parameterized cases. The old classic
buffer tests keep their actual formatter path. The old TUI table test now
checks the classic formatter's three complete rows; the new tests own raw
Textual source and parser assertions.

## Commands and regression comparison

The baseline uses the exact 15-file command in the spec's verification
procedure. The final comparison adds
`tests/cli/test_stream_partial_flush_integrity.py` and `-rs`; other arguments
remain `-q --tb=short`.

```bash
scripts/run_tests.sh tests/cli/test_streaming_fixes.py tests/cli/test_speculative_md.py tests/cli/test_cli_stream_per_token.py tests/cli/test_tok_s_metrics.py tests/tui/test_streaming_buffer_safety.py tests/tui/test_stream_cumulative_prefix.py tests/tui/test_transcript_capture.py tests/tui/test_transcript_live.py tests/tui/test_transcript_resources.py tests/tui/test_transcript_replay.py tests/tui/test_response_flow_heading_wrap.py tests/tui/test_stream_ingress.py tests/tui/test_tool_generation_identity_projection.py tests/tui/test_tool_response_boundaries.py tests/tui/test_invariants.py tests/cli/test_stream_partial_flush_integrity.py -q -rs --tb=short
PYTHONPATH="$PWD" venv/bin/python specs/order-3-verification/live_check.py
```

The retained logs distinguish development failures from the final result.
They replace the absolute repository prefix with `<repo>` and trim trailing
whitespace for portable, whitespace-clean evidence. Terminal frames omit
trailing empty rows.

| Check | Result | Evidence |
| --- | --- | --- |
| Before code changes | 533 passed, 16 skipped | [Baseline](baseline.log) |
| Added tests and changed newline test | 28 passed, seven fixture failures | [Focused checks](focused.log) |
| Boundary and resource fixture corrections | Five passed, two reload-state assertion failures | [Boundary checks](focused-boundaries.log) |
| Reload-state assertion correction | Two passed | [Reload checks](focused-reload.log) |
| Classic cap tests | Two passed | [Classic checks](focused-classic.log) |
| First final comparison | 566 passed, one stale TUI formatter assertion failed, 16 skipped | [First comparison](final.log) |
| Formatter correction and exhaustive large-line partitions | Two passed | [Focused final correction](focused-final-fix.log) |
| User-authorized final comparison | 567 passed, zero failures, 16 skipped | [Final comparison](final-verified.log) |

Initial test assertions assumed dedicated heading/table archive kinds.
Archive headings use bold annotations on prose; tables use formatted prose
rows. The corrected tests compare those existing semantic projections.
The capture fixture now binds its real ingress turn before generation and
uses bounded segment pagination. Reopening a completed writer changes capture
state from open to complete; source, projection, identity, and order stay equal.
The final code and tests need no additional regression run.

All 16 skips belong to
`test_history_workloads_meet_local_latency_targets`: four workloads,
two terminal sizes, and warm/cold preparation. Those opt-in latency and
retained-allocation benchmarks require `HERMES_HISTORY_BENCHMARK=1`.
Page-mount performance is outside SFP scope. Functional archive resource
tests run. The full TUI suite is excluded by repository instructions because
it times out. No build or npm formatter runs for this Python/Textual change.

## Terminal acceptance

The [terminal harness](live_check.py) starts the real `venv/bin/hermes`
entry point in tmux with a temporary `HERMES_HOME`, a local synthetic
Anthropic Messages server, and synthetic credentials. The
[observer](live_probe/sitecustomize.py) reads the existing application;
it changes no routing or rendering. `display.tool_progress` is `off`, so
classic tool-status text does not join assistant source. Each fixture uses
a distinct heading to preserve the existing same-paragraph deduplication rule.
Only a synthetic `printf` command executes. The harness removes its tmux
session and temporary profile after completion.

The terminal evidence records each stage directly.

| Stage | Terminal frame | Mounted-view observation | Result |
| --- | --- | --- | --- |
| Before first newline | [Preview](preview.term) | [Preview state](preview.json) | Admitted heading prefix is visible in `LiveTail`; no completed assistant entry exists yet. |
| Completed at 120x40 | [Completed](completed.term) | [Completed state](completed.json) | Both complete headings, table cells, inline span, pre-tool prose, tool, and unterminated final prose appear in order. |
| Resized to 80x24 | [Narrow](narrow.term) | [Narrow state](narrow.json) | Mounted archive content appears once; source and projections remain equal. |
| Restored to 120x40 | [Restored](restored.term) | [Restored state](restored.json) | Content remains complete and ordered. |
| New process, same session | [Cold reload](cold-reload.term) | [Reload state](cold-reload.json) | Stored source, structure, order, and mounted entry content match completion. No provider request runs during resume. |

[Archive assertions](archive.json) preserve the exact two assistant sources,
heading spans, table rows, and tool position. An offline check of all four
completed mounted-view observations confirms that each fixture appears once.
The separate startup conversation-summary panel repeats prior-turn snippets
on resume; it is outside the archive views and remains unchanged.

The first harness attempt misses construction of the app; polling the
existing CLI app reference fixes observation. The next attempt exposes
pre-existing classic tool-status source and same-paragraph deduplication;
the explicit fixture settings above isolate the approved source contract.
The successful terminal [log](live.log) and [result](live-result.json) own
the final evidence. These harness changes add no production behavior.

## Recovery and maintenance

Final Python standard-library checks pass: 49 local links and anchors, six
passed evidence rows, 18 planned/test name matches, 953 catalog paths, tested
runtime hashes, synchronized memory mirrors, and recorded test/terminal
results. `git diff --check` passes. No runtime file changes after the final
comparison; later documentation edits do not make its runtime evidence stale.

No schema or persisted-data rewrite runs. Existing captures replay unchanged;
this change cannot restore source already lost in older captures. If a new
content or boundary failure appears, revert the two bounded CLI branches and
their tests. Keep archive evidence; do not repeat executed tools.

The static scan records 112 existing empty exception handlers without a local
comment in `cli.py`; see [locations](existing-silent-catches.json). They remain
unchanged. This implementation adds no error handler or swallowed error.

The spec, completion plan, handover, catalog, TUI skill, and existing stream
memory record the scoped result. No new memory or feedback entry is needed:
source, evidence, and existing owners retain the findings. Archival is skipped
because the placement completion plan remains open. A real-provider run and
FU-1 remain separate completion-plan gates.
