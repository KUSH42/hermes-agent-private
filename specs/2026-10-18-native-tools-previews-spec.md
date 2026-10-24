# Native tools — Directory and image preview evaluation

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, candidates lsd, eza, Chafa;
NT-I3, NT-I4, NT-I6; `docs/renderers-concept.md`, instance contract and
lifecycle
**Addresses:** NT-P; lsd, eza, Chafa; preview protocols and bounded output
**Test file:** `tests/native_tools/test_previews.py` (proposed)
**Estimated tests:** 5

## Summary

Evaluate directory listings and image previews without treating styled terminal
output as structured file data.

## Scope and owners

Own evaluation for lsd/eza and Chafa. Depend on registry resource limits, bench
records, and styling where colors are tested. Do not add a renderer or
file-browser surface during evaluation. Any adopted renderer must retain the
existing author contract.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-P — Directory and image preview evaluation

### Problem

`docs/native-tools-concept.md:167` and `:187` distinguish styled listings from
FILE_LIST. `docs/native-tools-concept.md:190` names Chafa without a selected
terminal protocol or bounded-output result. No consumer or image-renderer
compatibility is verified.

### Fix

Compare lsd and eza on one synthetic directory tree with hidden files, links,
broken links, permission errors, Unicode, spaces, newlines, and leading dashes.
Record icon-free and color-free modes and filename disambiguation. Display
listings only to humans. Resolve paths through FILE_LIST and original path
objects, never by parsing styled columns. Record skin support, output width,
symlink behavior, startup cost, fallback, and exact dependency proposals.

Compare Chafa character output and any proposed graphics protocol separately on
the same fixed image corpus. Record decoded size, output bytes, dimensions,
terminal protocol, unsupported terminals, and resource failures. Textual may
consume sanitized Rich-compatible character output; raw graphics protocols
require the interactive handoff owner or a separately approved renderer
integration. Do not declare Text.from_ansi a graphics-protocol decoder. Use
descriptor byte/deadline limits. On oversize, malformed output, or unsupported
terminal, preserve the reference preview or explicit current unavailable result.
Never change source images.

Record each candidate under the bench schema with a proposed consumer or an
explicit missing-consumer blocker. No default backend, new capability, or
renderer registration follows from evaluation alone.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Directory preview requested | Human display only; typed paths remain in FILE_LIST. |
| Unsupported graphics protocol in Textual | Keep reference preview; record unsupported feature. |
| Output too large or child fails | Terminate and use the existing preview outcome. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-P-AC1:** Evaluate lsd and eza through the proposed preview adapter on the
  synthetic directory corpus. Assert exact original path identity outside
  display text and an explicit result for every unusual name. Verify preview
  adapter tests and save color-free and skin-mapped captures. Evidence:
  `specs/native-tools-verification/previews/`.
- **NT-P-AC2:** Evaluate Chafa on fixed small, large, transparent, and malformed
  images. Assert output/deadline bounds, no source writes, and no raw terminal
  graphics under Textual. Verify adapter tests and real PTY captures for each
  claimed terminal protocol; record OS/type/size. Evidence:
  `specs/native-tools-verification/previews/`.
- **NT-P-AC3:** Produce one record each for lsd, eza, and Chafa. Assert explicit
  consumer, protocol, fallback, pins, feature gaps, and disposition. Verify
  bench schema; absent terminal or consumer evidence blocks adoption. Evidence:
  `specs/native-tools-verification/previews/`.

### Tests (5)

The proposed test file exercises public adapters and consumer entry points.

- `test_styled_directory_preview_never_defines_file_list` — Presentation output
  cannot become machine path identity.
- `test_directory_preview_preserves_unusual_filenames` — Names remain
  distinguishable with icons and color disabled.
- `test_image_preview_rejects_unbounded_output` — A large image cannot flood the
  parent terminal.
- `test_chafa_control_output_cannot_reach_textual_raw` — Terminal graphics
  cannot bypass Textual screen ownership.
- `test_preview_failure_preserves_reference_display` — Missing native previews
  do not remove existing file access.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-P-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_previews.py` plus the criterion procedure | `specs/native-tools-verification/previews/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-P-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_previews.py` plus the criterion procedure | `specs/native-tools-verification/previews/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-P-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_previews.py` plus the criterion procedure | `specs/native-tools-verification/previews/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Evaluation writes only synthetic evidence. Future adoption keeps reference
previews available. Stop on misidentified paths or screen corruption; disable
native previews and remove derived cache files to recover.

## Open decisions

Before adding a native execution consumer, obtain approval to add that owner to
the native-tools concept authority table. Execute through the registry; this
evaluation does not authorize a new native subprocess call site.

Choose a real preview consumer, image protocol, and width/height policy before
adoption. Recommend extending the native-tools concept with separate
human-preview result types only after those decisions; the capability table
currently defines neither listing display nor image preview.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 5 proposed cases in `tests/native_tools/test_previews.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.