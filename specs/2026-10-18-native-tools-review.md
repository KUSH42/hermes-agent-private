# Native tools — Implementation review and repair index

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `f85f557acbeddcd7eeff5ac3883a4c3093159c19`
**Concept owner:** [Native tools concept v0.6](../docs/native-tools-concept.md)

## Result and scope

One implementation review finds three HIGH and five MEDIUM issues. The existing
105 native-tools checks pass without skips. Nine synthetic observations expose
gaps outside those checks. Repair acceptance remains unverified; no runtime
code or tests change during this review.

The review covers `hermes_cli/native_tools/`, its two test files, configuration,
CLI registration, and package integration. It compares implementation with the
[registry spec](2026-10-18-native-tools-registry-spec.md),
[installation spec](2026-10-18-native-tools-install-spec.md), and concept clauses
NT-I2, NT-I6, NT-I7, NT-I8, NT-I10, NT-F1, NT-F3, and NT-F6.
The review does not treat planned consumer migrations as implemented features.
Gateway, unrelated TUI changes, upstream porting, and new platforms stay outside
scope. No concept amendment is proposed: the existing concept owns these
boundaries; the repair children clarify their concrete enforcement.

## Findings and owners

The children own repair requirements, tests, execution tasks, and acceptance.
This index owns the review record and cross-child order only. The split keeps
process lifecycle independent from archive and durable recovery changes.

| ID | Severity | Confirmed problem | Repair owner |
| --- | --- | --- | --- |
| NTR-1 | HIGH | Managed lookup runs outside a bounded executor; callers wait beyond the probe deadline. | [Registry repairs](2026-10-18-native-tools-registry-repair-spec.md#ntr-1--bound-managed-lookup) |
| NTR-2 | HIGH | A descendant starts a new session, survives cleanup, and receives `cleaned_up=True`. | [Registry repairs](2026-10-18-native-tools-registry-repair-spec.md#ntr-2--prove-descendant-cleanup) |
| NTI-3 | HIGH | Blocking DNS resolution exceeds the download deadline despite urllib socket timeouts. | [Installer repairs](2026-10-18-native-tools-installer-repair-spec.md#nti-3--bound-the-complete-download) |
| NTR-3 | MEDIUM | A managed timeout or lookup exception suppresses an available PATH candidate. | [Registry repairs](2026-10-18-native-tools-registry-repair-spec.md#ntr-3--preserve-path-fallback) |
| NTR-4 | MEDIUM | Replaying one cached failed probe increments the failure count on each call; the counter contract needs clarification. | [Registry repairs](2026-10-18-native-tools-registry-repair-spec.md#ntr-4--separate-probe-and-invocation-failures) |
| NTR-5 | MEDIUM | An in-flight call recreates session state after `release_session`. | [Registry repairs](2026-10-18-native-tools-registry-repair-spec.md#ntr-5--prevent-state-after-session-release) |
| NTI-1 | MEDIUM | PAX extension headers bypass the archive entry count. | [Installer repairs](2026-10-18-native-tools-installer-repair-spec.md#nti-1--count-physical-archive-entries) |
| NTI-2 | MEDIUM | Upgrade and recovery use the current bundled license instead of the retained binary's license. | [Installer repairs](2026-10-18-native-tools-installer-repair-spec.md#nti-2--retain-the-license-with-its-binary) |

NTR-4 is a demonstrated behavior and a contract ambiguity, rather than a claim
that the current wording has only one reading. The registry spec says
"Count invocation failures" but also says failures increment "once per
attempt". The approval record below resolves the interpretation; runtime
repair remains pending.

## Decision approval

On 2026-10-18, the user replies "approved" to the recommended counter meaning
and full descendant-cleanup guarantee. Counters measure failed capability
invocations; consuming a cached probe failure does not add another failure.
Retain the three-failure threshold and session isolation. Preserve the existing
cleanup guarantee and reject execution where containment cannot be established.
The registry repair child owns the concrete changes and acceptance criteria.

The approval resolves those behavior choices. Selecting and proving the
containment mechanism remains engineering work; Linux cgroup v2 is a candidate,
not a verified implementation. No new user decision is required to investigate
that mechanism within the existing guarantee. The repair drafts stay DRAFT
pending their review. Implementation and runtime acceptance remain unverified;
the user has not instructed implementation.

On 2026-10-19, the user chooses "Native off, Python on" for hosts without proven
containment: skip native descriptors as `unsupported_executor` and keep Python
reference adapters. The choice approves the matching NT-F7 concept edit; the
registry repair child carries it.

## Review evidence

Checks run on Linux x86_64 with Python 3.11.13. HEAD changes from
`50b3c930da3` to the revision above during concurrent transcript work. The
native module and tests remain unchanged. Source digests below identify the
reviewed implementation; unrelated working changes are not acceptance evidence.

| Source | SHA-256 |
| --- | --- |
| `hermes_cli/native_tools/registry.py` | `4d70e241d5a49c09b1feaff95344e141b90077f535e32a6418db6ae2d10875eb` |
| `hermes_cli/native_tools/execution.py` | `f35ded7da715fc54bf07299124ac73ca8c1837f5082e843aa7e4115e85a06351` |
| `hermes_cli/native_tools/install.py` | `46b20b082fb0f5032324b6eb840d7bbdd6da67a2378c785e0bf1cfc466d4e84d` |
| `hermes_cli/native_tools/pins.py` | `60f4ace0d4f6b7d2ca133b1576047795caa9be21272221e3b4f042e92e627099` |

The canonical check is
`scripts/run_tests.sh tests/native_tools/test_registry.py tests/native_tools/test_install.py`.
It reports `105 passed in 11.73s`, without skips. No test changes, focused
repair-test run, default-suite baseline, or final default-suite run occurs:
this task changes specifications only. The full TUI suite is prohibited by
project rules. Repository-wide health remains unverified.

The following inline Python procedures use `venv/bin/python`, synthetic
executors, temporary directories, and the public interfaces where available.
Private `_extract` and registry state inspection isolate missing enforcement;
the children require public-entry acceptance after implementation.

| Observation | Reproduction procedure | Observed output |
| --- | --- | --- |
| NTR-1 | Patch registry `PROBE_SECONDS` to 0.1; inject managed lookup that sleeps 0.25 seconds, then returns `None`; call an exact synthetic native descriptor. | `probe_deadline: limit=0.1 elapsed= 0.25` |
| NTR-2 | Run a Python parent through `HostExecutor.run`; parent starts a 30-second child with `start_new_session=True` and all standard streams detached, prints its PID, then exits. Probe that PID after executor return. | `escaped_descendant_alive=True cleaned_up= True` |
| NTR-3a | Managed executor raises `ExecutionError('timeout')` immediately; PATH resolver would return a working binary. Call the synthetic descriptor. | `managed_timeout: exhausted PATH_lookups= 0` |
| NTR-3b | Managed lookup raises a synthetic `ValueError`; PATH resolver would return a working binary. Call the synthetic descriptor. | `lookup_error: exhausted PATH_lookups= 0` |
| NTR-4 | Make three calls against the same cached managed timeout, then inspect status. No capability invocation starts. | `cached_probe_failure_count: 3` |
| NTR-5 | Block a Python adapter on an event; call `release_session`, then unblock and join the call. Inspect `_last`. | `released_session_state_recreated: True` |
| NTI-1 | Build two regular PAX-format members, each with a `comment` extension header; patch `ARCHIVE_ENTRIES` to 2 and call `_extract` with a matching artifact digest. | `archive_entries: cap=2 physical_headers=4 accepted= True` |
| NTI-2 | Use the existing installer fixture and a temporary license bundle. Install with an old license, change bundle text and artifact bytes, upgrade, then recover the old generation. | `retained_license= synthetic new license`; `restored_license= synthetic new license` |
| NTI-3 | Disable proxy environment values in a scoped fixture; patch `socket.getaddrinfo` to sleep 0.25 seconds and raise `gaierror`; call production `download` with a 0.05-second deadline. No network connection occurs. | `download_deadline: limit=0.05 elapsed= 0.25 DNS_entered= True` |

The NTR-2 reproduction kills the escaped child in `finally`. Temporary
installer fixtures are removed. No host binary, PATH entry, live profile, or
shared-system setting changes. These observations establish defects, not repaired
acceptance, hardware durability, or real environment-adapter support.

## Implementation order

Drafting and this single implementation review are complete. This request starts
no spec review loop and authorizes no implementation. Review both children and
resolve their open decisions first. Implement NTR-2 before NTR-1 and NTR-3;
installer probes depend on the corrected executor. Bound production transfer
under NTI-3 after that containment decision. NTR-4 and NTR-5 can follow
independently. NTI-1 and NTI-2 have separate changes and checks. Renew the two
original specs' affected acceptance evidence after the child criteria pass.
Historical passing evidence does not cover the cases identified here.

## Verification and hygiene

Document verification checks local links and anchors, criterion/evidence pairs,
issue ownership, and whitespace. Task dependencies receive a manual check.
Runtime repair acceptance
stays unverified in both children. The catalog remains outside the spec-only
edit boundary; the native-tools set index links this review.

Skill and memory hygiene are skipped: the tracked source, specs, and review
record own these findings. No lasting fact outside source and history needs a
memory entry. No TUI implementation changes require a skill update. Existing
catch blocks remain unchanged; this review writes no error-handling code.
