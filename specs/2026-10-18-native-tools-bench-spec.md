# Native tools — Parity, timing, and adoption evidence

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, NT-I9, NT-I8, bench baseline
and adoption evidence
**Addresses:** NT-B; NT-I9; stale evidence; all candidate evidence records
**Test file:** `tests/native_tools/test_bench.py` (proposed)
**Estimated tests:** 7

## Summary

Rank only equivalent backend results, and give every candidate a reproducible
adoption record.

## Scope and owners

Own `hermes native bench`, result normalization, report schema, and report
eligibility. Depend on registry descriptors. Candidate family specs supply
corpora and decisions; they reuse this evidence schema.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-B — Parity, timing, and adoption evidence

### Problem

`docs/native-tools-concept.md:299` records a Python walk with 48,291 files and
native lists with 7,308 files. The recorded timing is not parity evidence. The
scratch script is not tracked. No reproducible report currently proves candidate
adoption.

### Fix

Add `hermes native bench <capability>` with an explicit execution context and
fixed tracked fixture corpus. The bench calls `Registry.call` with an exact
backend override, bypassing auto ranking and recording that override. Compare
complete results before timing; truncated, failed, missing-reference, or unequal
results receive no speed rank. For comparable passing jobs, use one warm-up and
five measured calls, a monotonic clock, and median elapsed milliseconds. Record
process start and output parsing inside each elapsed call. No absolute speed
threshold is inferred from past notes.

The bench owns one normalizer per result form. Preserve filename bytes and
Unicode spelling; do not case-fold paths. FILE_LIST comparison uses relative
path identity independent of discovery order; consumer ordering stays in the
search spec. CONTENT_SEARCH compares exact path/line/text tuples for the corpus.
Style comparison requires equal plain text, line mapping, and consumer
assertions; different syntax colors do not imply text inequality. Fuzzy
evaluation compares the approved fzf matching contract, not the retired
substring algorithm. Candidate jobs without equivalent outputs receive feature
matrices and observations, never a parity speed rank.

Propose reports under `$HERMES_HOME/native-tools/reports/` with schema_version
1. Each report records UTC RFC 3339 time with Z, source revision, worktree
changes, plane/session, OS/architecture, capability, fixture revision, semantic
options, backend identity, path, version, pin state, parity outcome, elapsed
samples, median, feature gaps, errors, and check command. Write atomically.
Exclude document contents, clipboard data, credentials, and personal paths from
retained reports. Use synthetic fixtures and repository-relative evidence paths.

Only this module decides report eligibility. A report is eligible when its
schema, context, capability, fixture revision, semantic options, backend
path/version, and pin state match the current call. A missing or stale report
returns no ranking; registry selection then follows the concept's reference
fallback order. Bench refresh invalidates affected probe/demotion state before
measurement; successful eligible reports replace ranking. Status reads reports
without running a benchmark.

For candidates, record upstream identity and executable separately, maintenance
check time, consumer, plane, feature matrix, fallback, pin/runtime proposal,
verification commands, and one disposition: proposed-adopt, rejected, blocked,
or unverified. Proposed-adopt is evidence, not runtime authorization. A rejected
candidate names the failed criterion; a blocked candidate names the missing
decision or dependency.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Parity fails or reference is absent | No speed rank; show failed or unverified parity. |
| Matching eligible report exists | Registry may use its fastest passing backend for auto. |
| Version, context, or corpus changes | Report is stale; reference selection resumes. |
| Candidates provide different features | Record feature comparison without ranking equivalent speed. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-B-AC1:** With a corpus containing ignored files, multiline filenames, and
  Unicode paths, run `hermes native bench file_list`. Assert incorrect and
  truncated backends receive no rank. Any failed-parity winner fails. Verify
  bench tests and save the generated report. Evidence:
  `specs/native-tools-verification/bench/`.
- **NT-B-AC2:** Change one report identity field at a time, then invoke status
  and a real consumer. Assert stale reports never drive auto selection and no
  hidden bench starts. Verify bench tests with a fake executor; retain selection
  traces. Evidence: `specs/native-tools-verification/bench/`.
- **NT-B-AC3:** For each candidate family, produce records through the family
  evaluation procedure. Assert every concept candidate has identity, consumer or
  explicit missing-consumer blocker, fallback, pin disposition, checks, and one
  disposition. Verify report schema and save the family matrix. Evidence:
  `specs/native-tools-verification/bench/`.

### Tests (7)

The proposed test file exercises public adapters and consumer entry points.

- `test_parity_failure_receives_no_speed_rank` — A faster but incorrect backend
  cannot win auto selection.
- `test_stale_environment_report_cannot_select_backend` — A report from another
  context cannot select a local backend.
- `test_missing_reference_marks_parity_unverified` — Absent reference output
  cannot count as a parity pass.
- `test_incomparable_candidate_receives_no_speed_rank` — Different product
  features do not produce a false speed ranking.
- `test_report_contains_versions_and_utc_timestamp` — Timing evidence identifies
  the exact binaries and time.
- `test_interrupted_report_preserves_last_valid_report` — A partial write cannot
  change backend eligibility.
- `test_status_read_does_not_spawn_a_benchmark` — Ordinary operation does not
  launch hidden timing work.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-B-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_bench.py` plus the criterion procedure | `specs/native-tools-verification/bench/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-B-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_bench.py` plus the criterion procedure | `specs/native-tools-verification/bench/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-B-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_bench.py` plus the criterion procedure | `specs/native-tools-verification/bench/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Reports are durable but disposable. Ignore incompatible schema versions and
recover with reference selection. Keep the previous complete report after an
interrupted write. Do not migrate or overwrite user documents.

## Open decisions

Approve fixture scope and reference semantics for file ignores and content
search. Choose the tracked evidence corpus location before implementation.
Approval of candidate evidence does not add capabilities.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 7 proposed cases in `tests/native_tools/test_bench.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.