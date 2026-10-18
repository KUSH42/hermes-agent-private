# Native tools — Pinned installation and platform support

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, NT-I8, NT-I10, NT-F6, NT-F7,
NT-D5
**Addresses:** NT-IN; NT-I8, NT-I10; NT-F6, NT-F7; NT-D5 disposition
**Test file:** `tests/native_tools/test_install.py` (proposed)
**Estimated tests:** 7

## Summary

Install verified host binaries without replacing a working version after a
failed download. Record unsupported platforms explicitly.

## Scope and owners

Own the manifest and `hermes native install`, depending on the registry API.
Candidate packages enter the manifest only after their family evaluation passes.
Tirith stays outside the manifest under NT-D5; report the existing gap without
changing it.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-IN — Pinned installation and platform support

### Problem

`docs/native-tools-concept.md:94` assumes release assets cover every Hermes
platform, while NT-F7 allows missing assets. `tools/tirith_security.py:346` is
the concept-cited independent latest-download owner. No candidate install or
asset matrix is verified by the candidate review.

### Fix

Propose `hermes_cli/native_tools/pins.json` as the one tracked manifest owner.
Each record names tool identity, upstream repository, executable, exact version,
OS, architecture, artifact URL, SHA-256, artifact format, executable member,
runtime dependencies, and license source. Schema validation rejects duplicate
tool/platform identities, floating versions, latest URLs, and missing hashes.
Pin each direct dependency exactly. Do not create a second copy of version
values in source or specs.

Implement `hermes native install [tool]` for the host plane only. With no tool,
install the manifest's approved core set. Download to a same-filesystem staging
directory under the managed bin directory. Verify SHA-256 before extraction.
Reject absolute archive members, parent traversal, and links that escape
staging. Check the staged executable version against the record, then atomically
replace the managed executable. A failed download, hash check, version probe, or
interrupted extraction removes staging and preserves the previous binary.
Serialize installs of the same tool. Keep the previous managed binary until the
new version verifies. A PATH binary is never overwritten. Status distinguishes a
pinned managed binary from an unpinned PATH binary.

Build a platform matrix from actual release assets; absence is an unsupported
managed install, not an inferred asset URL. Missing host assets preserve PATH or
reference fallback. Script-based candidates must name and pin their runtime, or
remain evaluation-only. Do not silently invoke a system package manager or add a
global package. Keep NT-D5 visible in the evaluation report with the existing
owner and an explicit report-only disposition.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Valid pinned artifact | Verify, probe staged version, atomically publish. |
| Corrupt or interrupted artifact | Keep prior binary; remove staging; return nonzero. |
| No manifest asset for this platform | Report unsupported managed install; preserve fallback. |
| Existing PATH binary | Keep file unchanged; report unpinned status. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-IN-AC1:** With a synthetic local artifact server, invoke `hermes native
  install` through CLI dispatch for valid, corrupt, and interrupted transfers.
  Assert exact hashes and unchanged previous bytes on failure. Any partial
  replacement fails. Verify installer tests; save artifact hashes and CLI
  output. Evidence: `specs/native-tools-verification/install/`.
- **NT-IN-AC2:** With supported and unsupported platform fixtures, run install
  and status. Assert only recorded assets install, PATH remains unchanged, and
  host installation changes no environment session. Verify installer tests on
  Linux and record other platforms as unverified until checked. Evidence:
  `specs/native-tools-verification/install/`.
- **NT-IN-AC3:** Against the proposed manifest, run its schema check and the
  platform evidence procedure. Assert one record per identity, no latest
  entries, and an explicit NT-D5 report-only row. Any invented asset or unpinned
  runtime fails. Save upstream asset evidence with UTC check time. Evidence:
  `specs/native-tools-verification/install/`.

### Tests (7)

The proposed test file exercises public adapters and consumer entry points.

- `test_corrupt_download_preserves_installed_binary` — A checksum mismatch
  cannot replace a working binary.
- `test_interrupted_install_preserves_previous_version` — An interrupted install
  leaves a usable previous version.
- `test_unsupported_platform_uses_unpinned_path_binary` — A platform without
  assets receives an honest fallback.
- `test_manifest_rejects_latest_and_duplicate_identity` — One tracked record
  owns each exact artifact identity.
- `test_archive_escape_cannot_write_outside_staging` — An archive cannot write
  outside its staging directory.
- `test_install_changes_no_environment_plane` — Host installation does not claim
  to provision Docker or SSH.
- `test_dependency_runtime_is_explicit` — A script tool cannot appear installed
  with a missing runtime.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-IN-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_install.py` plus the criterion procedure | `specs/native-tools-verification/install/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-IN-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_install.py` plus the criterion procedure | `specs/native-tools-verification/install/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-IN-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_install.py` plus the criterion procedure | `specs/native-tools-verification/install/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Installation writes durable executables. Start with one synthetic artifact and
one approved core tool. Stop rollout on hash, version, or platform mismatch.
Recover by atomically restoring the retained prior managed binary. Never delete
PATH installations or user files. Check status and one real capability call
after recovery.

## Open decisions

Exact release assets, versions, hashes, supported platform matrix, and runtime
pins remain unknown. Approval requires a verified core manifest proposal. Amend
the concept's universal-platform claim only with separate authorization.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 7 proposed cases in `tests/native_tools/test_install.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.