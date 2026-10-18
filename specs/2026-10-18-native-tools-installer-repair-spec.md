# Native tools — Transfer, archive, and retained-license repairs

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `f85f557acbeddcd7eeff5ac3883a4c3093159c19`
**Concept owners:** `docs/native-tools-concept.md` NT-I8, NT-I10, NT-F6;
installer responsibilities and lifecycle
**Addresses:** NTI-1 through NTI-3
**Test file:** `tests/native_tools/test_install.py`
**Estimated tests:** 14 cases

## Summary and scope

Bound the complete transfer, enforce archive entry limits, and retain each
binary's license. The [installation spec](2026-10-18-native-tools-install-spec.md)
owns the transaction, manifest, and recovery contracts. The
[review index](2026-10-18-native-tools-review.md) owns observations and cross-child
order. This child adds no platforms, tools, network license retrieval, or CLI
commands. No concept amendment is required. Executor repairs stay in the
[registry child](2026-10-18-native-tools-registry-repair-spec.md).

## NTI-1 — Count physical archive entries

### Problem

`install.py:203-212` counts only members yielded by `tarfile`. The parser
consumes PAX and GNU extension headers internally, so those physical entries
do not enter `seen`. Two regular members with PAX headers pass an entry cap
of two despite four headers. The installation spec limits all entries to 1,024;
its resource test sets the cap to zero and misses this case.

### Fix

Count physical tar entry headers before the parser consumes extensions.
The single count includes regular files, directories, PAX per-file/global
headers, and GNU long-name/long-link headers. Do not count payload blocks,
padding, or end-of-archive zero blocks as entries. Reject an entry above the
existing `ARCHIVE_ENTRIES` owner before buffering its extension payload.
Keep the existing compressed-byte, expanded-byte, member-byte, timeout, digest,
and path checks; do not introduce a second archive limit constant.

Preserve the exact pinned artifacts and valid PAX/GNU metadata support.
Inspect all effective member paths and types before writing executable bytes.
Extension metadata must not bypass existing escape, duplicate-name, or link
rejection. Use the current stable `unsafe_archive` result for entry overflow.

### Behavior table

The entry total is independent of archive payload size.

| Archive | Required result |
| --- | --- |
| Exactly the cap, including extensions | Accept if every other check passes |
| One header above the cap | Reject before staged executable write |
| Short extension payloads repeated above the cap | Reject even below the expanded-byte cap |
| Extension changes a path outside the declared root | Reject under existing archive path rules |

### Acceptance criteria and tests

**NTI-1-AC1:** Through `Installer.install` and real CLI dispatch with injected
transport, provide a matching-digest archive with PAX/GNU extension headers.
Parameterize the cap boundary, extension type, and an effective unsafe path.
At overflow, expect failure, unchanged current binary/receipts, and empty active
staging. Exactly-at-cap valid archives must install. Verify with the canonical
runner on Linux and repeat against all three unchanged pinned artifacts before
renewing NT-IN-AC1 and NT-IN-AC3. Record physical counts and observable state.

The proposed tests protect the declared bound and metadata handling:

- `test_extension_headers_cannot_bypass_archive_entry_limit`, parameterized
  over PAX per-file/global and GNU long-name/long-link headers.
- `test_exact_physical_entry_limit_preserves_valid_archive_support`.
- `test_extension_path_override_cannot_escape_declared_archive_root`.

## NTI-2 — Retain the license with its binary

### Problem

`install.py:396-401` overwrites the current license before retaining the old
generation. `_previous` at lines 344-345 copies the current bundled license,
rather than the license accompanying the current installed binary. Recovery at
lines 388-400 again uses the current bundle, ignoring the retained license.
An upgrade can therefore attach a later license to old bytes. The existing
recovery test changes binary bytes but never changes the license fixture.

### Fix

Treat executable, artifact identity, and license as one generation for retention
and recovery. Stage the new bundled license without overwriting the committed
generation's license. Copy the verified current license into recovery staging
before publishing any new generation. Recovery copies the retained generation's
license, never the running package's bundle. No runtime network lookup is added.

Extend each binary identity with `license_sha256`, the lowercase SHA-256
license digest. Prepared `old` and `new` identities and committed `binary`
carry this field.
The installation spec owns that schema extension and its prepared/committed
publication rules; amend it upon approval rather than defining a competing
receipt schema here. Hash and flush staged license bytes before preparation.
Preparation must name old/new executable and license identities. Reconcile the
executable/license pair under the existing tool lock: finish the new pair when
the executable matches `new`, retain/restore the old pair when it matches `old`,
and preserve all files with `recovery_required` on an unknown identity. Keep
verified staged license bytes at
`<control>/license-prepared/<license_sha256>`, outside abandoned staging cleanup,
until reconciliation no longer needs them. Reject links and digest mismatches
at that path; flush the file and its directory before preparation. If old
and new executable digests are equal, prefer the prepared new identity, as the
current reconciliation order does. A missing required license requires recovery.
Publish success only when the executable, license, and receipt agree and flush.

Do not infer an old license from the current bundle. Existing receipts have no
license digest. If no transaction is prepared, validate their existing current
and retained `LICENSE` files as regular, single-link, nonempty files, record
their digests under the tool lock, and preserve their bytes. This migration
records existing associations; it cannot prove earlier license correctness.
If a legacy preparation exists or a license is missing/unsafe, return
`recovery_required` without changing files. Resolve the legacy preparation with
the previous installer version before migration. Do not auto-download a repair.

### Behavior table

These outcomes preserve attribution without claiming atomic multi-file replace.

| Condition | Required outcome |
| --- | --- |
| Upgrade changes license text | Old generation retains old text; new generation receives new text |
| Recover old generation | Restore retained binary and retained license; keep recovery sources |
| Crash between executable and license replacement | Reconcile the pair using prepared identities before further installation |
| Retained license missing, unsafe, or digest mismatch | `recovery_required`; preserve executable, receipts, and recovery sources |
| Legacy complete receipt and regular nonempty license | Record digest under lock; preserve existing association and bytes |
| Legacy pending preparation | `recovery_required`; no automatic schema conversion |

### Acceptance criteria and tests

**NTI-2-AC1:** Through `Installer.install` and `Installer.recover`, install a
synthetic generation with license A, then upgrade to distinct bytes with license
B. Expect retained A, committed B, then restored A on recovery. Change the
running bundle to C before recovery to prove independence. Retained files must
remain intact. Verify digests and bytes with the canonical runner on Linux.

**NTI-2-AC2:** Inject failure before and after each added license write, flush,
replace, preparation, and reconciliation boundary through public install/recover
calls. On retry, expect a complete old or new binary/license/receipt generation;
unknown or altered retained bytes must preserve files and return
`recovery_required`. Include complete legacy receipts, missing legacy licenses,
and legacy pending preparation. Verify through the canonical runner and record
boundary identities. Hardware power-loss behavior remains unverified.

The proposed tests prove license identity and restart behavior:

- `test_upgrade_retains_the_old_binary_license`.
- `test_recovery_restores_retained_license_instead_of_current_bundle`.
- `test_license_publication_interruptions_reconcile_one_complete_generation`.
- `test_missing_or_changed_retained_license_preserves_recovery_sources`.
- `test_legacy_receipt_migration_preserves_existing_license_association`.

## NTI-3 — Bound the complete download

### Problem

`install.py:68-95` checks the deadline around blocking urllib operations.
Socket timeouts do not bound `socket.getaddrinfo`. The production path returns
in 0.25 seconds when DNS blocks for that time, despite a 0.05-second deadline.
Current transport-interruption tests inject a different HTTP downloader;
they do not exercise this production deadline failure. The installation spec
requires the complete transfer and extraction to finish within its deadline.

### Fix

Run production network transfer in an owned, cancellable isolation boundary
that the caller can stop within the original transfer deadline. Include DNS,
proxy resolution, connection, TLS, redirects, response reads, and helper cleanup.
Share the containment design resolved under NTR-2; do not create an unrelated
process runner or leave a timed-out thread running. The parent owns staging
cleanup after the transfer helper has stopped. If containment is unavailable,
fail before network access or publication with `unsupported_executor`.

Retain HTTPS-only redirect checks, compressed-byte limits, complete-response
checks, and stable output-free errors. Propagate cancellation to the helper;
return `cancelled` without publication. Deadline expiration returns `timeout`.
Keep one transfer/extraction deadline and existing installer-owned constants.
A transport helper must not write after the caller reports failure or removes
staging. No live network service or DNS configuration change belongs to tests.

### Acceptance criteria and tests

**NTI-3-AC1:** Through `Installer.install`, exercise the production downloader
with synthetic blocking DNS, connection, and response-read fixtures. Shorten
the transfer budget; block each operation for at least one second beyond that
budget unless cancellation stops it. Expect `timeout` within the budget plus a 0.2-second
scheduling allowance. Assert no helper or staging writer survives return,
no destination changes, and active staging is removed. Repeat with token
cancellation and SIGINT, preserving CLI exit 130. Verify on Linux through the
canonical runner, not an injected replacement for `download`.

The proposed cases cover operations that socket timeouts do not fully bound:

- `test_blocked_dns_cannot_outlive_installer_transfer_deadline`.
- `test_blocked_connection_cannot_outlive_installer_transfer_deadline`.
- `test_cancelled_response_read_stops_helper_before_staging_cleanup`.

## Implementation order

The following tasks own this child's execution. NTR-2 acceptance is required
before renewing installer probe acceptance; archive and receipt edits can be
reviewed independently. Approval does not authorize implementation.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| NTI-T4 | NTI-3-AC1 | NTR-T1 in registry child | Bound production transfer and cancellation. | blocked | Canonical runner, proposed NTI-3 identities; deadline holds and no writer survives. | Resolve containment, review, and authorize implementation. |
| NTI-T1 | NTI-1-AC1 | None | Count physical headers and retain safe metadata handling. | pending | Canonical runner, proposed NTI-1 identities; exact cap passes and overflow preserves current bytes. | Review and authorize implementation. |
| NTI-T2 | NTI-2-AC1 | None | Stage, retain, and restore generation-owned licenses. | pending | Canonical runner, proposed NTI-2 identity tests; A/B/A license sequence. | Approve receipt extension and legacy migration. |
| NTI-T3 | NTI-2-AC2 | NTI-T2 | Extend durable preparation, reconciliation, and fault coverage. | pending | Canonical runner, proposed interruption and legacy cases; only complete generations succeed. | Review and authorize implementation. |

## Verification evidence

The review reproductions establish current defects only. No repaired source or
proposed test exists yet, so all repair criteria remain unverified.
Save future per-criterion logs, state digests, and interruption evidence under
`specs/native-tools-verification/repairs/install/`, with the tested revision,
source hashes, environment, exact command, and skipped checks.

| Criterion | Result | Revision/environment | Procedure | Evidence and next action |
| --- | --- | --- | --- | --- |
| NTI-3-AC1 | unverified | No repaired revision | Production downloader blocking-operation fixtures, Linux | Resolve containment; record elapsed time, helper liveness, and preserved state. |
| NTI-1-AC1 | unverified | No repaired revision | NTI-1 tests, CLI fixtures, unchanged pinned artifacts on Linux | Implement after approval; record physical counts and preserved state. |
| NTI-2-AC1 | unverified | No repaired revision | NTI-2 generation tests on Linux | Record binary/license digests and retained files. |
| NTI-2-AC2 | unverified | No repaired revision | Boundary fault and legacy fixtures on Linux | Record each boundary and restart result. Hardware durability unverified. |

Use `scripts/run_tests.sh tests/native_tools/test_install.py tests/native_tools/test_registry.py`
for final targeted verification. Run each changed test alone between the
required baseline and final checks. Renew affected NT-IN-AC1 through NT-IN-AC4
evidence after executor integration. Follow project rules for the broader
regression gate. No runtime suite is required for editing this draft alone.

## Rollout and recovery

The receipt extension changes durable installer state. Before rollout, save the
installer control directory and record its current schema. Test a synthetic
root, then an isolated real Linux root; stop on lost licenses, mismatched
digests, unknown preparation, or failed reconciliation. Preserve recovery
generations and PATH binaries. Do not use the old installer on converted state;
restore the saved control state and matching binary/license pair before a
version rollback. A legacy missing license needs explicit repair evidence;
this draft does not authorize deleting user files or guessing license text.

## Open decisions and change control

None for archive counting. The receipt extension and conservative legacy
migration are proposed behavior and need review before approval. Missing legacy
license provenance remains an explicit recovery failure, not an inferred match.
The owning installation spec must incorporate the approved receipt contract
before implementation; do not change the concept silently. Required behavior
changes after approval return this child to DRAFT and invalidate affected
evidence. This draft starts no review loop or implementation.
