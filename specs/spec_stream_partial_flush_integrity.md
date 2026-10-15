# CLI — Stream partial-flush integrity spec

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-15
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `15234c51c19`
**Concept owners:** `docs/streaming-concept.md`, I-1 through I-4
**Addresses:** Completion plan A1; implementation order 3
**Test file:** `tests/cli/test_stream_partial_flush_integrity.py`
**Estimated tests:** 18 named tests; parameterized cases counted separately
**Review:** Initial pass 1: 0 HIGH, 0 MEDIUM, 0 LOW; review complete.

## Summary

Preserve complete heading and table content when assistant text arrives in
fragments. Textual must receive the filtered Markdown source in order, so
its parser can recognize complete lines and render each block once.

## Scope and owners

This spec owns the CLI assistant-text producer for the supported Textual
application. The [completion plan](tool-placement-completion-plan.md#adjacent-active-workstreams)
owns A1 and the cross-spec sequence. This spec owns the concrete change,
acceptance criteria, and implementation tasks.

The [streaming concept](../docs/streaming-concept.md#invariants) owns I-1
(one prose-write path), I-2 (exactly-once paragraph delivery), I-3 (tracking
consistency), and I-4 (resize consistency). Its archive-path and preview
notes distinguish committed content from transient `LiveTail` content.
Use those contracts without adding a parser, prose-log writer, or duplicate
normalization function. No concept amendment or new shared concept is
required: this change removes formatting before the existing parser.

`cli.py` owns filtering, cumulative-stream normalization, response metrics,
and producer callbacks. `IOService.write_output` and `flush_output` own
admission through `StreamIngress`. `TranscriptService` owns source storage;
`ArchiveParser(ResponseFlowEngine)` owns parsing; the transcript window owns
preview and replay. Preserve those owners and their existing resource policy.

The classic prompt-toolkit fallback keeps its current rendering behavior.
This spec closes A1 on the supported Textual path; it does not claim that
classic rendering gains equivalent heading or table behavior. Excluded:
reasoning grammar, provider-ID limits (FU-1), archive-only deletion, page
mount performance, width floors, tool lifecycle changes, and animation work.
Order-2 code and its scoped acceptance remain the dependency baseline.

## SFP-1 — CLI formatting splits source lines before Textual parsing

### Problem

At the source revision above, `cli.py:4503-4599` removes word-boundary
prefixes from `_stream_buf`. Only the remainder reaches
`StreamingBlockBuffer.process_line`. A later setext underline therefore
promotes only the remainder. A loose table header that starts with prose
can leave the buffer before its separator arrives.

`cli.py:4521-4557` can also consume inline delimiters and add ANSI styling
before Textual receives the line. `_cprint` (`cli.py:2057-2077`) adds a
newline, while the partial-output path does not. These producer decisions
change the source presented to Textual's parser.

The downstream path already accepts fragments:
`IOService.write_output` (`services/io.py:235-245`) submits required
assistant events; `StreamIngress` (`services/stream_ingress.py:563-566`)
calls `TranscriptService.write_assistant`. That method
(`services/transcript.py:1079-1095`) stores source and feeds `ArchiveParser`.
`ArchiveParser.accept` (`transcript/parser.py:301-330`) retains incomplete
lines and parses complete lines. Its continuation policy bounds retained
grammar state and selects plain fallback when that budget is exhausted.
All `services/` and `transcript/` paths here are under `hermes_cli/tui/`.

### Fix

Add a Textual branch in `HermesCLI._emit_stream_text`, after the existing
visible-text filtering, reasoning close, metrics, and first-response
bookkeeping, and before `_stream_buf` accumulation.

1. Select the active Textual path with the existing condition:
   `_hermes_app is not None and _hermes_app._event_loop is not None`.
2. Send the remaining `text` through that application's
   `io.write_output(text)` exactly once, then return. Preserve existing
   first-response leading-newline suppression. Here, source means text
   after the existing filters; provider protocol bytes are not this source.
3. Preserve spaces, Markdown delimiters, Unicode, and existing newlines.
   Add no ANSI escapes, synthetic newline, or closing delimiter. Do not call
   `_cprint`, `_apply_spec_inline_md`, the CLI block buffer, or its code
   highlighter for these fragments.
4. Keep CLI line and speculative-format state empty on this path. Keep
   incomplete lines in the existing downstream parser. Use its resource
   policy for large input; add no second accumulated copy or new threshold.
5. Propagate admission errors from `write_output`. Preserve order-2 failure
   handling; do not retry, print through a fallback, or replay accepted text.
6. Keep the existing classic/startup path when the active-path condition is
   false. Mode changes within an active response are outside this change;
   preserve the existing startup and shutdown behavior.

### Behavior table

These inputs describe filtered source after first-response bookkeeping.
Run each rich-rendering fixture with `_RICH_RESPONSE` both true and false;
that classic-rendering flag must not change Textual source delivery.

| Input | Condition | Expected |
| --- | --- | --- |
| `Long synthetic heading with final words\n=====\n` | Split before `final words`, before the newline, or inside the underline | One heading contains every word; no separately committed prefix or underline. |
| `Long synthetic heading with final words\n-----\n` | Same splits | Same result for the second heading level. |
| `Long synthetic name | Synthetic value\n--- | ---\nalpha | beta\n` | Split before or after the first pipe | One table retains both full header cells and its body row. |
| `First synthetic paragraph.\n\nSecond synthetic paragraph continues here.\n` | Second paragraph arrives in fragments | Both paragraphs retain their source order and appear once. |
| `A **synthetic bold span** continues.\n` | Delimiters arrive in separate fragments | Source retains both delimiters; the existing parser owns formatting. |
| A fenced code block, blockquote, or ordered list | Markers and line bodies arrive separately | Source and block classification match delivery as one fragment. |
| A line larger than `_STREAM_BUF_MAX_CHARS` | Textual capture is active | CLI state stays empty; source is complete; existing parser plain fallback may replace rich structure. |
| An empty fragment | Any path | No new output or source entry. |

### Acceptance criteria

The verification procedure below defines the environment and evidence paths
for these criteria. A missing word, reordered source, duplicate committed
block, or producer-added delimiter/newline fails the applicable criterion.

- **SFP-1-AC1:** With a real CLI callback bound to active Textual IO, send
  each behavior-table fixture through `HermesCLI._stream_delta`. Compare
  captured assistant source with the filtered input. Repeat with one
  fragment, every two-part split, and one character per fragment. Source
  must match exactly in each case. Verify heading and table classification
  against the same fixture sent directly to the existing archive parser.
  Use the unit and archive checks in the proposed test file; record results
  under `specs/order-3-verification/` during implementation.
- **SFP-1-AC2:** With capture active, send the large-line fixture and a
  non-ASCII fixture through `_stream_delta`. Read source through bounded
  archive reads after writer drain. Source must match input; the CLI must
  retain no line or speculative-format state. The existing archive resource
  tests must pass without changing policy values. Plain fallback for the
  large line is valid; source loss is not.
- **SFP-1-AC3:** With an admission failure injected at the real IO boundary,
  call `_stream_delta`. The error must reach its existing handler, with no
  `_cprint` fallback or second submission. With no active Textual loop,
  run the existing classic streaming and speculative-Markdown tests. Their
  prior output contracts must remain valid. Unit tests record both paths.

### Tests (10)

The proposed file keeps routing checks small and uses real archive capture
for content assertions. Reuse capture helpers from
`tests/tui/test_transcript_capture.py`; close captures and databases in
fixture teardown. Use the real cumulative normalizer in delta mode unless
the test explicitly selects cumulative mode.

- `test_setext_heading_keeps_every_word_across_fragment_splits` — both
  underline forms retain one complete heading; detects prefix loss.
- `test_loose_table_keeps_header_before_and_after_first_pipe` — every
  two-part split retains table cells; detects early prose commitment.
- `test_paragraph_order_survives_character_at_a_time_delivery` — two
  distinct paragraphs remain ordered and appear once.
- `test_inline_delimiters_reach_textual_parser_unchanged` — preserves raw
  delimiters so formatting has one owner.
- `test_structural_lines_match_unsplit_archive_classification` — parameterize
  fenced code, blockquote, and ordered-list fixtures; preserves grammar.
- `test_textual_source_is_independent_of_classic_rich_flag` — both flag
  values preserve source without CLI styling.
- `test_large_line_keeps_source_without_cli_retention` — exceeds the
  imported CLI threshold and preserves bounded-parser fallback.
- `test_unicode_fragments_preserve_archive_source` — verifies non-ASCII
  source with bounded archive reads, including split combining characters.
- `test_required_admission_failure_cannot_replay_through_classic_output` —
  required delivery failure remains visible to the caller.
- `test_inactive_textual_loop_keeps_classic_output_path` — preserves the
  existing fallback selection without changing its Markdown contract.

## SFP-2 — Raw fragments need an ordered completion boundary

### Problem

The CLI currently owns its last incomplete line. After SFP-1, Textual owns
that line. `_flush_stream` (`cli.py:4631-4708`) must therefore signal the
existing IO flush rather than render a CLI remainder.

Immediate callers are `_stream_delta(None)` (`cli.py:4287-4297`),
`_on_tool_gen_start` (`cli.py:12561-12564`), and final conversation cleanup
(`cli.py:14913-14915`). The generation event already flushes assistant
capture before reserving a tool anchor (`stream_ingress.py:546-552`).
Preserve that boundary and the order-2 same-turn reset fix.

### Fix

After `_flush_stream` recovers a false-positive reasoning tag through
`_emit_stream_text` and closes reasoning, select the same active Textual
condition as SFP-1. Call `io.flush_output()` and return before CLI formatting
or buffer flushing. Preserve the classic branch. Add no final newline and
do not send the complete response again.

The existing ingress FIFO owns ordering. The required flush must enter
after prior assistant fragments and before reset or subsequent generation
events. Do not wait for rendering on the producer thread. Repeated flushes
must keep the existing empty-source behavior: no duplicate source or entry.
Propagate required-admission failures through existing handlers.

### Acceptance criteria

These checks use the same proposed test file and implementation evidence
directory as SFP-1.

- **SFP-2-AC1:** With active archive capture, send an unterminated heading,
  table, plain line, and fenced-code fixture through `_stream_delta`, each
  in its own case. Complete through the real CLI `_flush_stream` caller
  path, then flush again. The complete filtered source must occur once;
  pending parser content must be projected or sealed under existing parser
  rules. No new source may appear from the second flush. Verify unit and
  archive state, including the false-positive reasoning-tag recovery path.
- **SFP-2-AC2:** Send partial prose, then a real generation callback,
  `_stream_delta(None)`, tool start/completion, and a later response through
  the CLI/ingress integration harness. Assert prose before the tool anchor,
  later prose after the tool, and preserved order-2 generation ownership.
  Repeat with a cumulative stream. Close and reopen the store; source,
  block classification, and entry order must match the completed capture.
- **SFP-2-AC3:** Start the real `hermes` entry point in tmux against an
  isolated synthetic streaming provider. Stream the SFP-1 heading/table
  fixtures and the SFP-2-AC2 tool sequence, including unterminated final
  text. Capture output before the first newline, after completion, after
  resize, and after cold reload. Preview must show the admitted text before
  completion; completed content must contain every word once, with correct
  heading/table structure and tool order. Resize from 120x40 to 80x24 and
  restore 120x40. Record Linux, `TERM=xterm-256color`, captures, archive
  assertions, and results in `specs/order-3-verification/`. A headless test
  alone does not pass this criterion. A real-provider run remains a separate
  completion-plan gate.

### Tests (8)

Use CLI callbacks and the real IO/ingress service for boundary assertions.
Mock the provider and terminal tool result, not the archive parser.

- `test_final_flush_preserves_unterminated_source_once` — parameterize
  heading, table, plain line, and code; completion must retain the last line.
- `test_repeated_flush_does_not_create_another_source` — repeated cleanup
  must remain idempotent.
- `test_false_reasoning_tag_recovery_reaches_raw_source_before_flush` —
  recovered text must not bypass the selected source path.
- `test_generation_flush_keeps_prose_before_tool_anchor` — generation
  admission must not place the last prose fragment after the tool.
- `test_intermediate_reset_keeps_order_two_generation_ownership` — reset
  must retain admitted same-turn generation mounts.
- `test_cumulative_stream_and_flush_do_not_duplicate_source` — retain
  upstream normalization when Textual receives raw deltas.
- `test_cold_reload_keeps_complete_heading_table_and_tool_order` — replay
  must preserve the completed source and its structured entries.
- `test_flush_admission_failure_cannot_print_or_retry` — a failed required
  boundary must use the existing failure path.

## Implementation order

The user authorizes implementation on 2026-10-15. Approval passes; the
existing tasks below own implementation order and acceptance evidence.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| SFP-T1 | SFP-1-AC1 through AC3 | Approval and implementation request | Route active Textual fragments through raw IO; add the ten SFP-1 tests. | complete | Baseline and focused checks below; source and classification match the criteria. | Baseline: 533 passed, 16 skipped. Raw source, formatting, Unicode, large-line, failure, and classic checks pass in focused logs; final regression follows. |
| SFP-T2 | SFP-2-AC1 and AC2 | SFP-T1 | Admit ordered flushes; add the eight SFP-2 tests and update only affected IO fixtures. | complete | Focused checks preserve content, boundaries, reload, and order-2 ownership. | Focused boundary and cold-reload checks pass; final regression follows. |
| SFP-T3 | All criteria | SFP-T2 | Run regression comparison and terminal acceptance; update owner evidence. | complete | No new regression failures; SFP-2-AC3 passes in a real terminal. | Final: 567 passed, 16 opt-in benchmarks skipped; terminal acceptance passes. See [order-3 evidence](order-3-verification/SUMMARY.md). |

## Verification procedure

During implementation, record baseline failures before editing code. The
repository's default is `scripts/run_tests.sh`; its full TUI suite is
excluded by [project instructions](../AGENTS.md#testing-workflow) because
it times out. Use the following bounded regression set before and after the
change. Account for every failure and skip; do not claim a green suite from
a comparison that retains baseline failures.

```bash
scripts/run_tests.sh tests/cli/test_streaming_fixes.py tests/cli/test_speculative_md.py tests/cli/test_cli_stream_per_token.py tests/cli/test_tok_s_metrics.py tests/tui/test_streaming_buffer_safety.py tests/tui/test_stream_cumulative_prefix.py tests/tui/test_transcript_capture.py tests/tui/test_transcript_live.py tests/tui/test_transcript_resources.py tests/tui/test_transcript_replay.py tests/tui/test_response_flow_heading_wrap.py tests/tui/test_stream_ingress.py tests/tui/test_tool_generation_identity_projection.py tests/tui/test_tool_response_boundaries.py tests/tui/test_invariants.py -q --tb=short
```

Run each added or changed test between the baseline and final comparison,
using `scripts/run_tests.sh path::TestClass::test_name`. Include the proposed test
file in the final comparison. Reconcile affected fixtures explicitly:
`test_stream_buf_newline_before_cap` currently gives its TUI stub
`write_output` instead of `io.write_output`; preserve the buffering checks
on their actual classic path and assert raw delivery on the Textual path.
Do not remove valid content or resource assertions to fit the new routing.

Use the isolated synthetic-provider method in
[order-2 live evidence](order-2-verification/SUMMARY.md#live-terminal-evidence)
for SFP-2-AC3. Keep credentials and user data out of captures. Reuse existing
archive read and resource helpers; do not add a test framework.

## Verification evidence

The [order-3 evidence](order-3-verification/SUMMARY.md) records runtime checks,
exact tested file hashes, environment, commands, development failures, and
skipped checks. All six criteria pass within that scope; the full suite and
real-provider behavior remain unverified.

| Criterion | Result | Revision and worktree | Environment | Procedure | Evidence | Next action |
| --- | --- | --- | --- | --- | --- | --- |
| SFP-1-AC1 | passed | `a1581980f13` plus CLI/test diff; runtime hashes in evidence | Linux; Python 3.11.13; terminal details in evidence | Fragment/source and archive checks | [Order-3 evidence](order-3-verification/SUMMARY.md#acceptance-criteria) | Scoped acceptance passes; real-provider check remains separate. |
| SFP-1-AC2 | passed | `a1581980f13` plus CLI/test diff; runtime hashes in evidence | Linux; Python 3.11.13; terminal details in evidence | Large-line, Unicode, and resource checks | [Order-3 evidence](order-3-verification/SUMMARY.md#acceptance-criteria) | Scoped acceptance passes; real-provider check remains separate. |
| SFP-1-AC3 | passed | `a1581980f13` plus CLI/test diff; runtime hashes in evidence | Linux; Python 3.11.13; terminal details in evidence | Admission failure and classic regression checks | [Order-3 evidence](order-3-verification/SUMMARY.md#acceptance-criteria) | Scoped acceptance passes; real-provider check remains separate. |
| SFP-2-AC1 | passed | `a1581980f13` plus CLI/test diff; runtime hashes in evidence | Linux; Python 3.11.13; terminal details in evidence | Completion and repeated-flush checks | [Order-3 evidence](order-3-verification/SUMMARY.md#acceptance-criteria) | Scoped acceptance passes; real-provider check remains separate. |
| SFP-2-AC2 | passed | `a1581980f13` plus CLI/test diff; runtime hashes in evidence | Linux; Python 3.11.13; terminal details in evidence | CLI/ingress boundary and cold-reload checks | [Order-3 evidence](order-3-verification/SUMMARY.md#acceptance-criteria) | Scoped acceptance passes; real-provider check remains separate. |
| SFP-2-AC3 | passed | `a1581980f13` plus CLI/test diff; runtime hashes in evidence | Linux; Python 3.11.13; terminal details in evidence | Real-entry-point terminal procedure | [Order-3 evidence](order-3-verification/SUMMARY.md#acceptance-criteria) | Scoped acceptance passes; real-provider check remains separate. |

## Rollout and recovery

No deployment or schema migration is proposed. New captures store filtered
Markdown rather than CLI-formatted fragments. Existing captures remain
unchanged and replay through existing code; the change cannot repair prior
source loss. Keep historical archive tests in the regression comparison.

After implementation, revert the bounded code change to restore producer
behavior if a new content or boundary failure appears. Retain collected
evidence. Do not rewrite existing captures or repeat executed tools.

## Open decisions

None within the proposed Textual scope. FU-1 stays open under its existing
owner. Drafting and later approval do not authorize implementation.

## Change control

Follow the [spec template](../docs/spec-template.md#change-control).
Behavior changes to an approved spec return it to DRAFT and invalidate
affected acceptance evidence. Keep review counts and runtime acceptance
separate.

## Test file layout

The two classes correspond to the two issues above.

```python
# tests/cli/test_stream_partial_flush_integrity.py
class TestRawTextualSource: ...  # 10 named tests
class TestOrderedStreamFlush: ...  # 8 named tests
```

## Review record

The user requests the initial review-fix loop on 2026-10-15. Each pass uses
an independent reviewer without earlier conversation context. This record
owns review counts; implementation tasks and runtime evidence stay separate.
The initial allowance is ten passes across this spec and any children.

| Task ID | Owner | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| SFP-R1 | All SFP criteria; streaming I-1 through I-4 | User review request | Review source contracts; fix HIGH, MEDIUM, then LOW findings; repeat within the review allowance. | complete | A fresh reviewer reports zero issues; document links and structure pass. | Pass 1: zero issues against `6ea49ef17df` plus review metadata; final document evidence is recorded below. |

Pass 1 (2026-10-15) checks the complete behavior contract against streaming
I-1 through I-4 and the CLI, IO, ingress, archive parser, transcript, preview,
and capture-test owners. Result: 0 HIGH, 0 MEDIUM, 0 LOW. No finding needs a
fix or rejection. No split is required: two dependent changes share the
producer and 18 named tests. The initial loop stops after one pass.

Final document checks use Python 3 on Linux against `6ea49ef17df` plus the
spec and completion-plan edits. Local links and heading anchors resolve;
six unique criteria retain unverified evidence, and 18 unique test names
match the issue totals. `git diff --check` passes. The approved review snapshot has
359 lines. Later behavior edits invalidate this review and return the spec
to DRAFT. At review close, no runtime check ran; implementation and all six
acceptance criteria remained pending. The runtime evidence above supersedes
that acceptance snapshot without changing the review count.
