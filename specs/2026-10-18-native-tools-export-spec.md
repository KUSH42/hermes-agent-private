# Native tools — Document conversion evaluation

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, Asciidoctor and Pandoc
candidates and adoption evidence
**Addresses:** NT-E; Asciidoctor, Pandoc; format, runtime, fidelity, and output
safety
**Test file:** `tests/native_tools/test_export.py` (proposed)
**Estimated tests:** 5

## Summary

Evaluate document exports with explicit format pairs, dependency requirements,
and output-preservation checks.

## Scope and owners

Own Asciidoctor/Pandoc conversion evaluation. Depend on install evidence and
bench records. Do not replace Markdown viewing, alter repository build commands,
or add PDF dependencies without a selected consumer.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-E — Document conversion evaluation

### Problem

`docs/native-tools-concept.md:172` classifies Asciidoctor as an AsciiDoc
converter; `docs/native-tools-concept.md:189` lists Pandoc without chosen export
formats. No export consumer, PDF engine, runtime pins, or fidelity checks are
recorded.

### Fix

Evaluate AsciiDoc-to-HTML with Asciidoctor and Markdown-to-HTML with Pandoc as
distinct baseline jobs. These baseline pairs are evaluation proposals, not a
product export promise. Compare only shared document features. Use fixtures for
headings, lists, tables, code blocks, Unicode, links, images, and missing
includes. Record unsupported features and all emitted artifacts. Do not claim
identical HTML between different source languages. PDF, DOCX, custom filters,
external themes, remote includes, and user extensions stay outside the baseline
matrix; record each requested extension as blocked until its consumer and
dependencies are named.

Evaluate in a temporary workspace with synthetic local inputs and explicit argv.
Keep input bytes unchanged. Write output to staging and publish to a test
destination only after exit success and expected output validation. Failure,
timeout, malformed output, or a missing dependency preserves the existing
destination. Do not overwrite a real document during evaluation. A future user
export requires an explicit destination and overwrite policy. Record exact
converter, runtime, package, and artifact identities through the install spec;
do not infer Ruby or PDF engine availability. The fallback for an unavailable
converter is a visible unavailable export, while source viewing stays unchanged.
Record adoption evidence using the bench schema. A real consumer and
concept-owned conversion result are approval gates.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Supported baseline pair succeeds | Validate staged output; retain source bytes. |
| Dependency absent, timeout, or bad output | Preserve previous destination; report unavailable/failed export. |
| Unspecified format or PDF requested | Record blocked scope; do not install extra engines. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-E-AC1:** Run both proposed baseline conversions through an evaluation
  adapter on the fixed corpus. Assert listed semantic elements in output,
  byte-identical source files, and explicit unsupported features. Verify export
  tests and save source/output comparisons and exact commands. Evidence:
  `specs/native-tools-verification/export/`.
- **NT-E-AC2:** With an existing synthetic destination, inject missing runtime,
  child failure, timeout, and malformed output. Invoke export evaluation and
  assert destination bytes remain unchanged. Verify adapter tests and retain
  destination hashes. Evidence: `specs/native-tools-verification/export/`.
- **NT-E-AC3:** Produce Asciidoctor and Pandoc records with distinct format
  pairs, required runtimes, pins, output validation, fallback, and dispositions.
  Verify bench schema. No consumer or missing dependency evidence leaves
  adoption blocked. Evidence: `specs/native-tools-verification/export/`.

### Tests (5)

The proposed test file exercises public adapters and consumer entry points.

- `test_converter_formats_are_explicit` — A converter cannot claim an untested
  input/output pair.
- `test_failed_export_preserves_existing_destination` — Conversion failure
  cannot destroy a prior document.
- `test_export_never_modifies_input` — An export operation preserves source
  bytes.
- `test_converter_runtime_is_part_of_identity` — A missing runtime cannot appear
  as successful installation.
- `test_conversion_feature_gaps_prevent_false_parity` — Different document
  semantics remain visible in comparison.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-E-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_export.py` plus the criterion procedure | `specs/native-tools-verification/export/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-E-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_export.py` plus the criterion procedure | `specs/native-tools-verification/export/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-E-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_export.py` plus the criterion procedure | `specs/native-tools-verification/export/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Evaluation uses disposable outputs. A later exporter stages outputs before
publication and stops on fidelity or preservation failures. Disable the export
action to recover; keep original documents and the last successful destination.

## Open decisions

Before adding a native execution consumer, obtain approval to add that owner to
the native-tools concept authority table. Execute through the registry; this
evaluation does not authorize a new native subprocess call site.

Select the actual export user action, supported formats, overwrite policy, and
dependency strategy before adoption. Recommend a conversion capability/result in
the native-tools concept only after the consumer exists. No new shared
vocabulary is adopted by this draft.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 5 proposed cases in `tests/native_tools/test_export.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.