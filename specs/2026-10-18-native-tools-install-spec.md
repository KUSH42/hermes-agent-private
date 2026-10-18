# Native tools — Pinned installation and platform support

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `10be9bed33d47f9fbc0228e900ea43a94f1215ec`
**Concept owners:** `docs/native-tools-concept.md` v0.6, NT-I8, NT-I10,
NT-F6, NT-F7, NT-D5; “Vocabulary and boundaries” and “Lifecycle and interactions”
**Addresses:** NT-IN
**Test file:** `tests/native_tools/test_install.py` (proposed)
**Estimated tests:** 12 parameterized tests

## Summary

Install verified host binaries while preserving a working managed version on
failure. This proposal starts with Linux x86_64 assets verified below. Other
platforms retain their existing fallback; release availability alone does not
prove managed support. Approval does not authorize implementation.

## Scope and owners

This child owns installation and the proposed `hermes_cli/native_tools/pins.json`
manifest. The [registry spec](2026-10-18-native-tools-registry-spec.md#fix)
owns descriptors, process execution, probes, status, and resolution. The
[approved concept](../docs/native-tools-concept.md) owns NT-I8 and NT-I10;
NT-F6 and NT-F7 preserve fallback. The
[set index](2026-10-18-native-tools-index.md#execution-plan) owns task state.
No TUI, environment installer, or concept change belongs to this review.

The initial core proposal contains `rg`, `fd`, and `fzf`. These serve existing
capabilities; installation does not enable consumer migration or bypass bench
acceptance. `delta` needs a later pin proposal under styling adoption. `bat`,
clipboard system packages, and the evaluated candidate families are outside this
install set. Scripts and runtime-dependent bundles remain evaluation-only.
NT-D5 remains report-only: `tools/tirith_security.py:346` keeps its independent
latest-download path. This spec neither installs nor modifies Tirith.

## NT-IN — Pinned installation and platform support

### Problem

At the source revision, no managed installer or verified pin matrix exists.
The approved concept now makes support conditional on verified assets. The
original draft still leaves pin values, publication, and batch outcomes open.

### Fix

The following sections define one bounded install transaction per tool.

#### Manifest proposal and evidence

The tables below are the sole provisional owner of pin values during review.
Implementation transfers these values into `hermes_cli/native_tools/pins.json`
and replaces the tables with manifest references in the same change. Do not
retain a second tracked copy of pins. The manifest contains `schema_version: 1`,
`core: ["rg", "fd", "fzf"]`, and `records`. Each record has `tool`, `repository`,
`executable`, `version`, `os`, `architecture`, `url`, `sha256`, `format`, `member`,
`runtime_dependencies`, and `license_url`. These initial records have `os: linux`,
`architecture: x86_64`, `format: tar.gz`, and `runtime_dependencies: []`.
Only self-contained single-file executables are installable in this revision.

| Tool / executable | Repository | Exact version | Executable member |
| --- | --- | --- | --- |
| `rg` | `BurntSushi/ripgrep` | `14.1.1` | `ripgrep-14.1.1-x86_64-unknown-linux-musl/rg` |
| `fd` | `sharkdp/fd` | `10.5.0` | `fd-v10.5.0-x86_64-unknown-linux-musl/fd` |
| `fzf` | `junegunn/fzf` | `0.74.5` | `fzf` |

Each artifact URL below is literal; installers must not infer asset names.

| Tool | Artifact URL | SHA-256 |
| --- | --- | --- |
| `rg` | https://github.com/BurntSushi/ripgrep/releases/download/14.1.1/ripgrep-14.1.1-x86_64-unknown-linux-musl.tar.gz | `4cf9f2741e6c465ffdb7c26f38056a59e2a2544b51f7cc128ef28337eeae4d8e` |
| `fd` | https://github.com/sharkdp/fd/releases/download/v10.5.0/fd-v10.5.0-x86_64-unknown-linux-musl.tar.gz | `761c72dc8e120d85b22292063be8a796e2eeb20eb3e4f38b8fa2343ccf3514a7` |
| `fzf` | https://github.com/junegunn/fzf/releases/download/v0.74.5/fzf-0.74.5-linux_amd64.tar.gz | `d47d7f882972c7d674dbbba998ffa4116e68379616ffac7695d0671e9a722c5f` |

License sources are release-tag files: [rg LICENSE-MIT](https://github.com/BurntSushi/ripgrep/blob/14.1.1/LICENSE-MIT),
[fd LICENSE-MIT](https://github.com/sharkdp/fd/blob/v10.5.0/LICENSE-MIT), and
[fzf LICENSE](https://github.com/junegunn/fzf/blob/v0.74.5/LICENSE).
Implementation must retain the upstream license text alongside retained release
files. License retrieval is part of release preparation, never runtime execution.

Upstream evidence checked at `2026-10-18T18:24:49Z`: exact-tag GitHub release
API records list all three assets. Archive bytes hash to the values above;
`rg` matches its adjacent `.sha256` release asset, and `fd` and `fzf` match
GitHub's release-asset `digest`. Archive inspection confirms each member is a
regular executable with mode `0755`. Downloads stay in memory; nothing installs
or executes. Sources: [rg release](https://github.com/BurntSushi/ripgrep/releases/tag/14.1.1),
[fd release](https://github.com/sharkdp/fd/releases/tag/v10.5.0), and
[fzf release](https://github.com/junegunn/fzf/releases/tag/v0.74.5).
API procedure: request `/repos/{repository}/releases/tags/{tag}`, select the
literal asset, download it over HTTPS, calculate SHA-256, compare upstream
checksum, and list tar member metadata without extraction or execution.
This proves asset identity, not runtime compatibility or publisher authenticity
independent of GitHub. License URLs return MIT license text during review.
Runtime compatibility and license retention remain acceptance work.

Validate the whole manifest before network or filesystem mutation. Reject
unknown fields, missing fields, duplicate `(tool, os, architecture)` keys,
unknown core identities, nonempty runtime dependencies, executable path
separators, non-HTTPS URLs, `/latest` URLs, floating versions, and hashes other
than 64 lowercase hexadecimal characters. Versions must match three numeric
components separated by dots; URLs must contain the exact version in their
release tag. Reject unsupported archive formats and unsafe member names.

#### Platform matrix

Normalize `platform.system()` and `platform.machine()` through one installer
platform function: `Linux` becomes `linux`; `x86_64` and `amd64` become `x86_64`.
No other pair maps to a managed record in this revision. The registry imports
this function for managed lookup. Do not guess libc or use a foreign artifact.

| Host | Managed proposal | Evidence and fallback |
| --- | --- | --- |
| Linux x86_64 / amd64 | All core records above | Assets and hashes verified; runtime acceptance unverified. |
| Linux ARM64 or other architecture | Unsupported in this revision | Existing PATH/reference behavior remains; available upstream assets do not extend this matrix. |
| macOS, Windows, BSD, Android, or unknown OS | Unsupported in this revision | Existing PATH/reference behavior remains; no managed install claim. |

This matrix limits Hermes-managed installation, not Hermes platform support.
A later platform addition requires verified pin records and platform acceptance.
The installer must not invoke system package managers or write global packages.

#### Command and transaction

Register `hermes native install [tool]` through `hermes_cli/main.py`, under the
registry-owned `native` parser. Accept only manifest tool identities. No argument
processes the core list in its recorded order; an explicit identity processes
one record. Reject extra arguments and unknown identities before mutation.
Print one result per attempted tool and a final aggregate result. Continue after
per-tool failure; keep successful tools. Transactions are per tool, never batch
rollback. Exit 0 when every requested tool installs; exit 1 for any unsupported
platform or transaction failure; exit 2 for invalid arguments or manifest.
SIGINT stops the batch, cleans the active staging directory, and exits 130.
Never modify PATH entries or export environment changes.

Resolve the root with `hermes_constants.get_hermes_home()`, then append `bin`.
The executable path is `<root>/<executable>`. Private installer data lives under
`<root>/.native-tools/<tool>/`: `install.lock`, `staging/`, and `previous/`.
Treat the root as user-owned; reject symlinks in installer-owned directories,
managed executable destinations, and recovery destinations. Do not replace an
unrecognized existing destination: report `unmanaged_destination` and keep it.
A managed destination is one published by this installer, recorded in a receipt
with the extracted executable SHA-256 and the manifest artifact identity.
Receipts live at `<root>/.native-tools/<tool>/committed.json` and
`prepared.json`; recovery generations contain the executable and its receipt.

Acquire a POSIX advisory exclusive lock on `install.lock` across processes
sharing the root, before inspecting or changing this tool. Wait at most 10
seconds using a monotonic deadline; lock failure returns `lock_timeout`.
The OS releases the lock on process exit; never delete a live lock file.
Use a private mode-0700 staging directory on the destination filesystem.
Download only HTTPS, including redirects. Limit compressed bytes to 32 MiB,
total regular-member bytes to 64 MiB, entries to 1,024, and the complete download
and extraction to 60 seconds measured monotonically. Stop on timeout,
cancellation, or a limit breach; log failures with traceback and a tool identity.
Do not log captured output or credentials.

Check archive SHA-256 before reading members. Inspect every member before
writing any: reject absolute paths, `..` components, duplicate names, symbolic
and hard links, devices, FIFOs, and names outside the declared archive root
(the directory containing `member`, or archive root for a bare member).
Extract only the exact regular executable member; do not run archive hooks or
preserve setuid bits. Set the staged executable mode to `0755`.
Use the registry-owned bounded executor for `<staged executable> --version`;
reuse its probe timeout, byte limits, cancellation, and descendant cleanup.
The descriptor owns version parsing: `rg` accepts first-line `ripgrep X.Y.Z`,
`fd` accepts `fd X.Y.Z`, and `fzf` accepts `X.Y.Z` optionally followed by a space
and build text. Compare the parsed version string exactly with the record.
Nonzero exit, malformed output, or mismatch fails before publication.
The installer calls this parser directly without populating the registry cache.

Before publication, copy the current managed binary and receipt to private
recovery staging, verify their recorded binary digest, then atomically rename
that directory to `previous/<old-binary-sha256>/`. Reuse an existing recovery
generation only after its bytes and receipt verify; never replace a nonempty
directory. The committed receipt names the previous generation. Keep earlier
recovery generations; cleanup is outside this revision. A first install needs
no recovery copy. Flush the recovery executable and receipt files, rename their
directory, and flush `previous/` before destination publication. Flush the staged new
executable before publication. A flush failure stops publication.
Publish the executable with same-filesystem `os.replace`. Keep the receipt
publication and crash reconciliation rules below; multiple files do not form
an atomic filesystem transaction.

Write and flush a prepared receipt to a temporary file, atomically rename it
to `prepared.json`, then flush its parent before executable replacement. The
receipt records `old` (the committed binary digest and identity, or JSON `null`
for a first install), `new` (the new binary digest and artifact identity), and
the prior recovery generation when present. This durable preparation precedes
`os.replace` of the executable. After replacement, flush the executable parent,
then atomically write and flush `committed.json` and its parent. Finally remove
`prepared.json` and flush its parent. Report success only after these steps.
Reconciliation runs before unmanaged-destination rejection, under the tool lock.

| Prepared transaction state at restart | Reconciliation |
| --- | --- |
| Destination digest equals `new` | Finish executable-parent flush and new committed receipt publication; remove preparation. |
| Non-null `old`; destination digest equals `old` | Keep old committed receipt and bytes; remove preparation. |
| Null `old`; destination absent | Remove preparation; retry first install normally. |
| Any other destination state | Return `recovery_required`; preserve destination, receipts, and recovery files. |

An interruption before replacement preserves old bytes or first-install absence.
After replacement, complete new bytes are allowed; never expose a partial
executable. SIGKILL or power loss may leave staging; the next locked install
removes abandoned staging after reconciliation. Handled failures remove active
staging; a handled failure after replacement preserves preparation for the next
reconciliation. Test interruption at every flush, rename, and receipt boundary,
including a successful retry after a first-install interruption. Unit fault
injection proves ordering; it does not prove hardware power-loss behavior.

Registry resolution retains the concept's managed-then-PATH order and lifecycle:
probe the managed executable with the descriptor parser. A matching version is
pinned; a differing version remains usable and is marked unpinned with one
warning. A missing or failed managed probe tries PATH. Artifact hashing belongs
to installation, not every registry call. Same-version local tampering is outside
this pin-status guarantee. Running processes retain cached probes under NT-I2;
a fresh status process observes installation. Installation never resets live
sessions or writes environment-plane state.

### Behavior table

These outcomes supplement the transaction contract.

| Condition | Result |
| --- | --- |
| Valid artifact and matching version | Publish complete executable; retain prior managed binary. |
| Bad hash, unsafe archive, probe failure, timeout, or cancellation before publish | Preserve prior bytes; clean active staging; report failure. |
| Unsupported platform | Download nothing; preserve PATH/reference fallback; exit 1. |
| Existing PATH binary | Leave it unchanged; install a separate managed binary when supported. |
| One batch member fails | Continue other members; keep successes; aggregate exit 1. |
| Pending receipt after process death | Reconcile by destination digest under the tool lock. |

### Acceptance criteria

Acceptance remains unverified until implementation evidence exists. Save tested
revision, dirty-file list, platform, exact commands, hashes, and UTC check time
under `specs/native-tools-verification/install/` for every criterion.

- **NT-IN-AC1:** Through real CLI dispatch and a synthetic local artifact
  server, prove valid install, hash failure, transfer interruption, unsafe
  archives, mismatched/hanging probes, and limits. Use an injected transport
  only in tests; production requires HTTPS. Assert complete published bytes,
  unchanged old bytes on pre-publication failure, and staging cleanup.
- **NT-IN-AC2:** Exercise each platform matrix row, PATH protection, unknown
  names, invalid manifests, mixed batches, exit codes, and SIGINT. Assert rejected
  input starts no download; host installs change no environment session.
  Run real Linux x86_64 install/status and one capability call for every core
  tool. Other platforms prove unsupported behavior through fixtures only.
- **NT-IN-AC3:** Validate every manifest field and core identity; repeat the
  upstream evidence procedure and license retrieval. Reject invented assets,
  floating pins, or runtime dependencies. Assert NT-D5 remains report-only.
- **NT-IN-AC4:** Run two CLI processes against one root. Prove serialization,
  lock timeout, and automatic release after process death. Inject interruption
  before/after publication, reconcile receipts, recover the previous executable,
  and check status and a real capability call after recovery. Prove first-install
  interruption leaves either absent or complete verified bytes.

### Tests (12)

Use `tests/native_tools/test_install.py` with these parameterized test names.

- `test_valid_install_publishes_only_verified_bytes`
- `test_corrupt_download_preserves_installed_binary`
- `test_interrupted_install_never_exposes_partial_executable`
- `test_unsupported_platform_preserves_existing_fallback`
- `test_invalid_manifest_cannot_start_download`
- `test_archive_escape_cannot_write_outside_staging`
- `test_install_changes_no_environment_plane`
- `test_runtime_dependency_cannot_enter_single_binary_manifest`
- `test_probe_failure_or_resource_limit_preserves_previous_binary`
- `test_batch_keeps_successes_and_reports_each_failure`
- `test_process_lock_preserves_publication_and_recovery_state`
- `test_recovery_receipt_restores_a_usable_previous_binary`

Each test asserts the behavior named above through public installer/CLI adapters.
Include install-to-status assertions for pinned, PATH, and mismatched versions.

## Implementation order

The [central execution table](2026-10-18-native-tools-index.md#execution-plan)
owns dependencies and state. Transfer pins and implement validation first;
then stage/probe, lock/publish/reconcile, CLI integration, and acceptance.
No implementation starts under this review instruction.

## Verification evidence

Document checks and upstream checks do not prove runtime acceptance.

| Criterion | Result | Revision/environment | Procedure and evidence | Skipped checks and next action |
| --- | --- | --- | --- | --- |
| NT-IN-AC1 | unverified | No implementation revision | `scripts/run_tests.sh tests/native_tools/test_install.py`; `specs/native-tools-verification/install/` | All runtime checks; implement after authorization. |
| NT-IN-AC2 | unverified | No implementation revision | Same runner plus real Linux install/status/capability procedure; same evidence directory | All runtime checks; implement after authorization. |
| NT-IN-AC3 | partial | Review worktree on Linux; upstream check time above | In-memory archive SHA-256/member checks pass for all three artifacts | Manifest validation and license retention unverified; implement after authorization. |
| NT-IN-AC4 | unverified | No implementation revision | Same runner plus two-process crash/recovery procedure; same evidence directory | All runtime checks; implement after authorization. |

Baseline, individual tests, and full suite do not run for this spec-only task.
Before implementation, record the project-required baseline and final checks.

## Rollout and recovery

Begin with a synthetic artifact, then one core tool on Linux x86_64. Stop on a
hash, version, or publication mismatch. Under the same tool lock, recovery stages
the retained previous binary, verifies its receipt digest and descriptor-parsed
version against the retained receipt version, then atomically replaces the destination
using the prepared-receipt protocol. Recovery copies retained files; it does not
consume them. A restored version differing from the current manifest is unpinned.
Keep recovery files if validation fails. A first install has no earlier binary;
retain PATH/reference fallback. Never delete PATH installations or user files.
Check fresh status and one real capability call after recovery. This manual
recovery procedure is an installer API acceptance target, not a new CLI command.

## Open decisions

No pin or platform choice remains open in this bounded proposal. Runtime support,
license retention, crash safety, and implementation acceptance remain unverified.
Broader platforms and optional tools require separate reviewed pin additions.

## Review record

Success requires zero remaining findings and passing document checks. Runtime
acceptance remains separate. Review uses fresh findings-only subagents.

Pass 1: 5 HIGH, 3 MEDIUM, and 1 LOW against 172 lines. Fixes define the core
pins and Linux-only matrix, batch outcomes, durable layout, runtime exclusion,
version ownership, bounded execution, cross-process locking, and missing tests.
The obsolete universal-platform statement is removed. No findings are rejected.
The downloaded archives match upstream checksums; no binary executes or installs.

Pass 2: 2 HIGH, 0 MEDIUM, and 0 LOW against 315 lines. Fixes require durable
recovery and preparation before publication, and define null-old/absent-destination
reconciliation for first installs. Boundary fault injection and retry assertions
cover both fixes. No findings are rejected. License URLs return MIT text.
Document structure checks pass for four criterion/evidence pairs and 12 tests.

Pass 3: 0 HIGH, 0 MEDIUM, and 0 LOW against 339 lines. The full spec and
shared contracts have no remaining findings. The review ends after three passes;
the spec is APPROVED. Implementation is not started; runtime acceptance remains
unverified. NT-IN-AC3 has partial upstream evidence only.

Final document verification uses Linux, branch `dev`, base `b7c7c794a69`, plus
this spec and its index task edit. `git diff --check` and Python checks pass for
four criterion/evidence pairs, 12 proposed tests, three SHA-256 values, and local
links and anchors. Upstream asset checks verify all proposed artifacts; license
source URLs return MIT text. No package installs or executable probes run.
Baseline, focused tests, and full suite are skipped because only specifications
change. Skill and memory hygiene steps are skipped: the tracked spec and history
own the findings and decisions; no new reusable skill or memory fact is needed.
The catalog snapshot refresh is deferred under the spec-only edit boundary.

## Change control

Behavior changes return an approved spec to DRAFT and invalidate affected
evidence. Concepts retain shared ownership. Approval authorizes no implementation.
