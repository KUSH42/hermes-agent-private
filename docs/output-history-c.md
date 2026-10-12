# Output history C: navigation, snapshots, and sessions

Textual uses `windowed` output history by default. `TranscriptPolicy` owns the
mode and resource limits. `DEFAULT_CONFIG` derives its values from that owner.
To roll back, set `display.output_history.mode` to `legacy` and restart.
`paged` keeps explicit paging. Mode changes preserve archive and model data.

## Contract owners

`SessionDB` owns bounded archive queries, commit cutoffs, and lineage transactions.
`TranscriptStore` exposes those queries to the UI. Compression descendants read
ancestor revisions through recorded cutoffs. Branches start independent captures.
Missing or cyclic ancestors produce an unavailable boundary instead of empty history.

`ArchiveLocator` carries source session, entry, source offset, segment, and revision.
`TranscriptService.reveal` resolves cold targets without loading the full archive.
The latest request wins. Failed reads preserve the current viewport and focus.
Browse filters and minimap counts use bounded database results. Plan links await
reveal while preserving composer focus. Historical `j`/`k` and detail actions use
archive identities. End returns to the live tail.

`CopySnapshot` freezes the action-time cutoff, selected revisions, endpoints, and
generation. `snapshot_plan` pages descriptors lazily. `snapshot_text` reads bounded
source or projection pages. Selection uses source-byte endpoints across unloading.
Copy reserves assembly capacity before allocation. Capacity refusal offers export.

The native export dialog validates destinations before archive reads. Existing
files need explicit confirmation. Export writes a unique sibling temporary file,
flushes and syncs the file, then checks destination identity before replacement.
Cancellation or failure removes only the owned temporary file. External writers
can race between the final identity check and replacement; no cross-process lock
is claimed. Detail reads one projection page and releases its charges on close.

`prepare_session_transition` stops external admission and commits a projection
barrier. Session-owner workers wait while the UI drains accepted archive work.
Compression does not wait for its own active turn. `SessionTransitionSuccess`
contains the resolved ID and operation token. Duplicate delivery cannot reopen
capture or increment generation. Child binding precedes further producer output.
An atomic compression transaction creates the child and cutoff link and ends the
parent. A post-commit binding failure keeps the committed child gated for recovery.
Resume loads the latest bounded page and adds one banner. Generated recap stays
in session chrome. Interrupted captures show committed output and a marker.

## Acceptance evidence

The supported `HermesApp` path covers mixed output, cold plan jumps, copy,
resize during active output, resume, branch, keyboard navigation, and rollback.
The path runs at 80×24 and 160×48, with default and mono skins, and normal and
reduced motion. No Ink launcher supplies acceptance evidence.

The final B resource matrix passes 32 cases and records 6,400 movement samples.
Maximum cycle p95 is 301.04 ms warm and 677.84 ms cold. Policy targets are
350 ms warm and 1,300 ms cold. Maximum ledger payload is 2,045,904 bytes;
maximum mounted widgets is 161; maximum metadata count is 82. Maximum retained
allocation growth between cycles is 842,672 bytes. Peak process RSS is
216,440,832 bytes. RSS is evidence, not a separate policy limit.

[Recorded matrix results](output-history-c-results.json) include raw samples,
allocation sites, machine details, and policy-owner fingerprints. Measurements
include committed-prefix recovery and cutoff row geometry. Minimap filter
ownership changes outside the measured paths pass an independent single test.
Allocation traces replace the local home-directory prefix with `~/`.

The final targeted pass reports 666 passed, 34 failed, and 32 skipped. Of those
failures, 24 match the recorded baselines. All 10 new failures pass after fixes
in individual test runs. Two additional full-path cases and the legacy resume
case pass after moving session chrome to `SessionsService`. Additional single
checks pass for dialog capacity refusal, cutoff row geometry, and minimap type
ownership. A third targeted
suite run does not occur under the project test rule.

[Functional verification record](output-history-c-verification.json) names every
baseline failure, corrected failure, and excluded check. Existing silent catches
remain in `cli.py` and `hermes_state.py`; this change preserves unrelated catches.
New exception paths log tracebacks, re-raise, or state explicit exemptions.
The session chrome owner moved from `HermesApp` to `SessionsService` to keep the
existing application size gate. The whole TUI directory is excluded by project
instructions. Benchmark cases are opt-in in the ordinary functional pass and run
separately with `HERMES_HISTORY_BENCHMARK=1`.

## Local specification

The owning approved specification lives at
`/home/xush/.hermes/2026-10-09-output-history-C-navigation-sessions-spec.md`.
The Textual pipeline handover lives at
`/home/xush/.hermes/2026-10-10-textual-pipeline-handover.md`.
Those files are outside this repository. This reference and evidence travel with
the commit. Stream isolation A remains a separate DRAFT specification.
