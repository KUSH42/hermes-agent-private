# Native tools — Registry, execution, and settings

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md`, vocabulary, lifecycle,
NT-I1, NT-I2, NT-I6, NT-I7
**Addresses:** NT-R; NT-I1, NT-I2, NT-I6, NT-I7; NT-F1, NT-F2, NT-F3
**Test file:** `tests/native_tools/test_registry.py` (proposed)
**Estimated tests:** 8

## Summary

Give native tool calls one selection, execution, and status boundary. Keep host
and environment results separate.

## Scope and owners

Own the proposed `hermes_cli/native_tools/` API, backend descriptors, settings
validation, and `hermes native status`. Use `hermes_cli/main.py` for command
dispatch and `hermes_cli/config.py:507` for `DEFAULT_CONFIG`. Consumer specs
reference this API. Do not transfer an existing owner until the concept and this
spec are approved.

The [set index](2026-10-18-native-tools-index.md) owns cross-spec execution and
coverage. The native-tools concept remains DRAFT. This spec proposes concrete
changes; existing owners keep authority until the required approvals and
explicit implementation instruction. Source locations describe the cited
revision; unrelated dirty TUI files are not acceptance evidence.

## NT-R — Registry, execution, and settings

### Problem

`tools/file_operations.py:616` caches command availability locally.
`tools/file_operations.py:584` accepts a shell command string in `_exec`;
`docs/native-tools-concept.md:252` proposes one registry without a concrete
execution adapter. A host cache cannot represent two remote environments.

### Fix

Propose `Registry.call(capability, request, context)` and
`Registry.status(context)` as the only consumer interfaces. The context
identifies host or environment, execution-session identity, working directory,
and request generation. Each descriptor owns its executable, capability support,
argv builder, parser, fallback order, and resource limits. The registry owns
exception logging, selection, and failure counters; consumers own cancellation
and publication.

Key the probe cache by plane, execution-session identity, and executable. Cache
success and missing results. Concurrent calls share the same probe. Process
restart or explicit bench refresh clears the corresponding cache. Configuration
changes select a backend for the next call; running calls retain their selected
descriptor. Use the concept's resolution and selection order. Invalid backend
names retain the last valid setting and report an error. A configured but
unavailable backend falls through the descriptor order and appears as
unavailable in status. Count failed invocations cumulatively per process and
descriptor; successful calls do not reset the counter. At the third failure,
demote that descriptor until process restart or explicit bench refresh. Do not
retry the failed backend within the same call. Exhaustion returns a typed
failure, never an empty success.

Propose descriptor limits of 1 second and 64 KiB for probes, and 2 seconds and 8
MiB for noninteractive jobs. These are proposed defaults, not measurements. A
descriptor override requires a linked consumer criterion. Use monotonic
deadlines, separate bounded stdout and stderr, argv without a shell, and
explicit child termination. The deadline includes pipe draining and child
reaping. Interactive jobs use the interactive spec's lifecycle instead. Do not
call any probe or child process on the Textual event loop.

Status lists capability, plane/session, requested backend, actual backend, path,
version, pin state, availability, demotion count, and degraded reason. Status
never installs a tool. The lowercase capability keys under `native_tools` accept
`auto` or a registered backend name. The registry imports the bench eligibility
check; it does not implement another report validator.

The environment adapter must execute argv through the existing environment
owner. Do not stringify argv into `_exec` and claim compliance with NT-I6. Until
an adapter supports argv, keep that environment on its existing consumer path
and mark migration blocked.

### Behavior table

The following cases define this scope's proposed outcomes.

| Input or condition | Expected result |
| --- | --- |
| Two concurrent calls, one environment | One probe; each call receives its own result. |
| Same executable, different environment sessions | Separate probe results and failure counters. |
| Backend times out or exceeds either output cap | Terminate and reap child; log traceback; try next backend once. |
| No available backend | Return declared fallback or typed failure; status names the reason. |

### Acceptance criteria

Each criterion remains unverified until implementation evidence exists.

- **NT-R-AC1:** With fake host and container executors, call `Registry.call`
  concurrently for the same executable. Assert one probe per context and no
  cross-context result. Any host-to-container cache reuse fails. Verify with the
  registry test file and save the trace under the evidence directory. Evidence:
  `specs/native-tools-verification/registry/`.
- **NT-R-AC2:** With a hanging child, an oversized-output child, and an empty
  PATH, call `Registry.call`. Assert child cleanup, bounded buffers, exact
  fallback order, and visible failures. Any live child or empty-success
  substitution fails. Verify on Linux with the registry test file and process
  traces. Evidence: `specs/native-tools-verification/registry/`.
- **NT-R-AC3:** With one valid and one invalid native_tools setting, invoke
  `hermes native status` through the real CLI parser. Assert the active call
  keeps its backend, the next valid call changes backend, and invalid input
  changes no selection. Verify CLI fixtures and save output. Evidence:
  `specs/native-tools-verification/registry/`.

### Tests (8)

The proposed test file exercises public adapters and consumer entry points.

- `test_plane_identity_prevents_host_probe_leak` — A missing container binary
  cannot inherit host availability.
- `test_concurrent_requests_share_one_probe` — Concurrent callers execute one
  probe for one cache key.
- `test_timeout_and_output_overflow_kill_child` — A failed backend releases
  resources and selects a fallback.
- `test_three_failures_demote_backend` — Three failed invocations demote the
  backend until an explicit reset.
- `test_invalid_setting_preserves_last_valid_selection` — Invalid configuration
  cannot change an active call.
- `test_explicit_backend_skips_bench_ranking` — An explicit backend wins while
  available; failures remain visible.
- `test_status_runs_without_optional_binaries` — Status reports missing tools
  without downloading them.
- `test_empty_path_preserves_reference_behavior` — Missing binaries preserve the
  capability reference or its declared exception.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns task state and dependencies. This child does not maintain another task
list.

## Verification evidence

No implementation or runtime check runs during drafting. The following commands
are planned checks, not recorded passing results.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NT-R-AC1 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_registry.py` plus the criterion procedure | `specs/native-tools-verification/registry/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-R-AC2 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_registry.py` plus the criterion procedure | `specs/native-tools-verification/registry/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |
| NT-R-AC3 | unverified | Not run; source anchor `10be9bed33d4` only | Not recorded | `scripts/run_tests.sh tests/native_tools/test_registry.py` plus the criterion procedure | `specs/native-tools-verification/registry/`; no runtime evidence | All acceptance checks; resolve open decisions, review, then request implementation. |

Before implementation, identify the relevant existing tests and record the
required baseline. Run changed tests individually between discovery and
verification. Use `scripts/run_tests.sh`; do not run the entire TUI directory.
For renderer changes, include `tests/tui/test_invariants.py` and the targeted
renderer tests required by AGENTS.md. A PTY criterion needs a real terminal; a
headless Textual test does not prove terminal restoration or escape ordering.

## Rollout and recovery

Ship registry routing behind an explicit migration switch until consumer
acceptance passes. Keep existing consumer entry points during migration. Disable
registry routing to recover; preserve diagnostic evidence. No durable user data
migration belongs to this spec.

## Open decisions

Approve the environment argv adapter before environment migration. Clarify that
NT-I2 applies per execution-session identity. NT-I5 does not define whether a
present but failing fzf counts as unavailable; the search spec records the
required decision. Approve proposed resource limits before implementation.

All candidate versions, release assets, runtime dependencies, and platform
claims require fresh upstream evidence before adoption. This draft performs no
package installation, downloads, benchmarks, or runtime adoption.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. The concept owns shared contracts; this child owns only its change and
acceptance criteria. Approval does not authorize implementation.

## Test file layout

Keep the 8 proposed cases in `tests/native_tools/test_registry.py`. Consumer
integration assertions belong in the relevant existing targeted test files. Do
not add a new test framework. Final test count can change after a reviewed
decision; update this estimate and retain the acceptance IDs.