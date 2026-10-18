# Native tools — Structured data tool evaluation

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, jq and mikefarah/yq
candidates and adoption evidence
**Addresses:** NT-J; jq, yq; parser ownership and YAML/JSON semantics
**Test file:** `tests/native_tools/test_structured.py` (proposed)
**Estimated tests:** 5

## Summary

Evaluate jq and the named yq implementation without changing configuration
parsing or serialization ownership.

## Scope and owners

Own jq and mikefarah/yq evaluation only. Depend on registry identity, install
evidence, and bench records. Keep Python JSON and PyYAML as current product
parser owners. Do not migrate configuration reading or writing.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-J — Structured data tool evaluation

### Problem

`hermes_cli/config.py:507` owns DEFAULT_CONFIG and `:4742` loads configuration.
`docs/native-tools-concept.md:191` and `:192` leave structured inspection
without a selected consumer. The yq command name does not identify a unique
package.

### Fix

Identify jq and mikefarah/yq by upstream plus executable. Reject another yq
implementation as an identity mismatch. Compare read-only field extraction from
synthetic JSON and YAML, not full parser replacement. Use fixtures with nulls,
booleans, Unicode, large integers, fractional numbers, duplicate keys, multiple
YAML documents, anchors/aliases, explicit tags, dates, comments, invalid input,
and empty files. For each fixture, record value/type behavior, diagnostics, exit
status, and unsupported or lossy semantics. Do not count loss of comments, tags,
ordering, or numeric precision as parity without a consumer-owned rule.

Run explicit expressions through argv and stdin without shell interpolation.
Treat invalid expressions and parse failures as typed failures, not empty
successful output. Keep output within registry limits and avoid retained real
configuration data. No evaluation command writes a user config, inserts
defaults, resolves secrets, or changes the current Python parse path. If a
native tool is absent, retain existing Python inspection behavior. A new job
without a Python equivalent remains unavailable.

Record exact dependency proposals, consumer or missing-consumer blocker,
semantic gaps, fallback, and disposition in bench records. Only a later approved
consumer spec may adopt a transform or export path; parser migration needs its
own explicit authorization.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Equivalent read-only extraction | Record value/type parity and timing after parity. |
| Numeric/YAML semantics differ | Record feature gap; do not rank as equivalent. |
| Invalid input/expression or missing tool | Report typed failure or keep existing Python inspection. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-J-AC1:** Through the evaluation adapter, run the JSON/YAML corpus with
  Python and the named candidate. Assert exact value/type comparisons or
  explicit fixture-level gaps. Any silently discarded numeric/tag/alias
  difference fails. Verify structured tests and save synthetic comparisons.
  Evidence: `specs/native-tools-verification/structured/`.
- **NT-J-AC2:** Invoke invalid expressions, invalid input, empty input, and
  oversized output. Assert correct failure/no-match distinction, bounded output,
  and unchanged config bytes. Verify adapter tests with a read-only synthetic
  config fixture. Evidence: `specs/native-tools-verification/structured/`.
- **NT-J-AC3:** Produce jq and mikefarah/yq records through the bench schema.
  Assert exact upstream identities, consumers or blockers, pins, semantic gaps,
  fallback, and dispositions. Missing consumer evidence blocks adoption; no
  parser replacement is authorized. Evidence:
  `specs/native-tools-verification/structured/`.

### Tests (5)

The proposed test file exercises public adapters and consumer entry points.

- `test_yq_identity_names_the_implementation` — A different yq package cannot
  satisfy the proposed pin.
- `test_structured_evaluation_keeps_python_config_owner` — Evaluation cannot
  rewrite config or replace its parser.
- `test_json_numeric_and_duplicate_key_cases_are_explicit` — Differing parser
  semantics cannot pass by omission.
- `test_yaml_tags_aliases_and_roundtrip_gaps_are_reported` — YAML differences
  remain visible before adoption.
- `test_invalid_expression_returns_error_without_partial_success` — A failed
  transform cannot appear as a valid empty value.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-J-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_structured.py` plus the criterion procedure | `specs/native-tools-verification/structured/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-J-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_structured.py` plus the criterion procedure | `specs/native-tools-verification/structured/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-J-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_structured.py` plus the criterion procedure | `specs/native-tools-verification/structured/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Evaluation writes synthetic evidence only. Keep native structured transforms
disabled until separately adopted. Recover by retaining existing Python
inspection; no configuration migration or rollback of user data is needed.

## Open decisions

Before adding a native execution consumer, obtain approval to add that owner to
the native-tools concept authority table. Execute through the registry; this
evaluation does not authorize a new native subprocess call site.

Choose the read-only inspection consumer and its numeric/YAML semantics before
adoption. A transformation capability needs a separately approved concept result
and consumer; these tools do not enter existing capabilities by implication.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 5 proposed cases in `tests/native_tools/test_structured.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.