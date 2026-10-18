# Native tools — Search, completion, and fuzzy migration

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, NT-I1, NT-I2, NT-I5, NT-I7,
NT-I9; `docs/composer-concept.md`, frame and ASSIST single write site
**Addresses:** NT-S; FILE_LIST, CONTENT_SEARCH, FUZZY_FILTER; migration steps 3,
5, 6
**Test file:** `tests/native_tools/test_search.py` (proposed)
**Estimated tests:** 10

## Summary

Move existing search and completion consumers to typed registry calls while
preserving path identity and request cancellation.

## Scope and owners

Own existing FILE_LIST, CONTENT_SEARCH, and FUZZY_FILTER migration. Depend on
registry and bench. Keep each caller's result limits, insertion text, metadata,
cache policy, and public response shape. Do not change composer MODE, KIND, or
ASSIST vocabulary.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-S — Search, completion, and fuzzy migration

### Problem

`hermes_cli/commands.py:1561` builds local rg/fd probes.
`agent/context_references.py:477` separately invokes rg.
`hermes_cli/tui/path_search.py:119` walks files and prefilters by substring.
`hermes_cli/tui/fuzzy.py:32` supplies substring ranking.
`hermes_cli/tui/input/_autocomplete.py:94` and `input/_path_completion.py:312`
consume its results.

### Fix

Migrate the authority-table search consumers through Registry.call; do not
create another native call site. Keep tools/file_operations.py as the
environment execution owner and preserve its current cwd resolution. Use
NUL-delimited path transport for binary file lists and structured content
records for content matches. Reject a malformed record as a backend failure
rather than dropping it silently. The Python fallback must implement the
approved ignore corpus; the current fixed-ignore walk is not assumed equivalent.
Preserve exact relative path spelling, caller limits, offset, no-match
responses, and file metadata. Apply consumer-specific sorting after collection;
preserve each consumer's existing public ordering unless explicitly changed
below.

Route fuzzy jobs to fzf in a worker. Identify each input object with a stable
per-request ID; round-trip IDs independently of display text so duplicates,
tabs, newlines, and ANSI-like text cannot change identity. Keep original
candidate insertion text. Remove the pre-fzf substring gate for migrated
completion queries; otherwise noncontiguous fuzzy matches never reach fzf. For
an empty query, retain existing alphabetical ordering and clear
score/match_spans. When fzf is missing, apply the concept's case-insensitive
substring degraded filter without ranking, preserve input order, clear
match_spans, and emit the one-time warning/status reason. A valid no-match exit
is an empty result, distinct from launch failure or malformed output. A present
but failing fzf must remain an explicit failure until the NT-I5 decision below
is approved.

For every completion call, capture query, root, execution context, and request
generation. Cancel obsolete work, and check generation again on the event loop
before publishing. Unmounted widgets receive no results. The existing ASSIST
resolver owns all assistance state writes. Move slash/skill fuzzy callers off
the event loop as well as path callers; changing fuzzy.py alone is insufficient.
Delete fuzzy_rank only after caller and import searches include input modules,
overlays, tests, and perf.py. Retain existing selection objects and
accessibility labels.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| No binaries available | Declared reference behavior; fuzzy uses disclosed degraded filter. |
| Query changes while a worker runs | Cancel old request; discard late results. |
| Duplicate display labels | Return the selected original candidate ID. |
| fzf fails while installed | Report backend failure; do not invent a zero-match success. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-S-AC1:** With identical host and container fixture trees, invoke public
  search_files, CLI @ completion, context-reference expansion, and
  PathSearchProvider.search. Assert approved path membership, cwd, ordering,
  limits, offsets, and exact newline/Unicode identities. Any public contract
  drift fails. Verify existing search/context/path tests plus the new migration
  tests; save result comparisons. Evidence:
  `specs/native-tools-verification/search/`.
- **NT-S-AC2:** Through real path, slash, and skill completion entry points,
  type a noncontiguous query, then replace it before the worker returns. Assert
  only the newest query publishes, selected IDs stay distinct, and ASSIST
  changes only through its owner. Verify targeted input tests and save event
  traces. Evidence: `specs/native-tools-verification/search/`.
- **NT-S-AC3:** With fzf missing, empty query, no-match exit, and
  failing-present fixtures, invoke completion and native status. Assert the
  behavior table, no stale spans, and visible degraded/failure reasons. Any
  hidden failure or incorrect highlight fails. Verify migration and fuzzy tests
  on the pinned fzf version. Evidence:
  `specs/native-tools-verification/search/`.

### Tests (10)

The proposed test file exercises public adapters and consumer entry points.

- `test_native_file_list_preserves_ignore_and_path_identity` — Completion and
  context lookup retain exact file identity.
- `test_environment_search_does_not_use_host_probe` — Agent search probes the
  active execution environment.
- `test_content_search_keeps_pagination_and_no_match_result` — Migration
  preserves the public search result contract.
- `test_missing_fzf_discloses_degraded_filter` — A missing matcher produces a
  visible degraded reason.
- `test_fzf_protocol_keeps_duplicate_candidates_distinct` — Equal display labels
  cannot select the wrong object.
- `test_stale_completion_generation_cannot_publish` — A late query cannot
  replace newer completion results.
- `test_empty_query_clears_match_spans` — Empty queries do not reuse stale
  highlights.
- `test_multiline_filename_is_not_split_into_candidates` — A filename containing
  a newline remains one path.
- `test_no_backend_call_blocks_textual_loop` — Typing stays active while native
  work runs.
- `test_fzf_failure_is_not_reported_as_no_matches` — Execution failure remains
  distinct from a valid empty result.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-S-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_search.py` plus the criterion procedure | `specs/native-tools-verification/search/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-S-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_search.py` plus the criterion procedure | `specs/native-tools-verification/search/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-S-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_search.py` plus the criterion procedure | `specs/native-tools-verification/search/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

Run the existing targeted regression checks with the same source revision:

```bash
scripts/run_tests.sh tests/tools/test_file_operations.py tests/tools/test_file_operations_edge_cases.py tests/agent/test_context_references.py tests/tui/test_path_search.py tests/tui/test_path_search_token.py tests/tui/test_path_search_unmount_cancels_walker.py tests/tui/test_fuzzy.py
```

## Rollout and recovery

Migrate one authority-table consumer at a time after parity evidence. Keep the
original path behind the migration switch until all callers pass. Disable
migrated routing on stale completion, wrong path identity, or public search
drift. Restore the prior caller path and rerun its targeted check; no user data
migration occurs.

## Open decisions

The fzf output protocol and exact Unicode match-span extraction remain approval
blockers; do not recreate a Python fuzzy matcher to guess fzf spans. Decide
whether a present failed fzf becomes unavailable under NT-I5 or whether the
concept needs an amendment. Approve ignore/glob semantics across all FILE_LIST
consumers and decide how current environment shell adapters satisfy NT-I6. These
decisions gate migration, not drafting.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 10 proposed cases in `tests/native_tools/test_search.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.