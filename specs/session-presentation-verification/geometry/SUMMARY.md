# Persisted geometry hint verification

SPR-T3 passes TG-AC1 in synthetic checks. The final owner selection has
288 passed, two unchanged baseline failures, and zero skips. SPR-T4,
startup, series integration, earlier paint gates, geometry PTY checks,
providers, clean-checkout verification, historical fallback causes, the
SPR-T3 spacer state, and recovery procedures remain unverified.

## Scope and owners

The [hints child](../../2026-10-20-transcript-geometry-hints-spec.md) owns
TG-AC1. The [series index](../../2026-10-20-session-presentation-index.md)
owns execution. The implementation follows `docs/output-history-b.md`,
Owners and behavior, for resident reservations and pending-worker charges.
It follows `docs/output-history-c.md`, Contract owners, for source-session
identity and selected revision ownership. No concept changes occur.

The start revision is `7f5064a7277` on `dev`. The rendering repair
`4028ae26a76`, timer repair `6320077bba5`, and report refresh `7f5064a7277`
are committed before this task. The new cache is additive. Source, revisions,
receipts, copy endpoints, and existing spacer estimates keep their owners.

## Procedure and resource bounds

`run.py` calls `scripts/run_tests.sh` for each target serially, with xdist
disabled. Before pytest, it verifies CPUQuota=100%, MemoryMax=2G,
MemorySwapMax=0, Nice=15, and idle I/O. The default 30-second timeout stays
unchanged. The runner records commands, revision, changed tracked paths,
source hashes, and memory events. The renewed runner also records Python,
Textual, SQLite, Linux, and terminal metadata.

All databases and content are synthetic. Raw logs, XML, and command records
remain local. The [sanitized record](verified.json) owns exact results and
source hashes. No provider request or remote deployment runs.

Verification uses Python 3.11.13, Textual 8.2.8, SQLite 3.49.1, Linux
6.8.0-147-generic, and `TERM=xterm-256color`. A separate mounted profile
probe uses `WindowApp` and a real `TranscriptStore` at 80×24. It records
content width 80, accessibility false, skin `hermes`, and geometry format
version 1. The stored row matches that profile's digest, with one measured
row and one logical row. The sanitized record retains the complete profile
and probe limits.

## Baseline and focused checks

The unchanged runtime passes 265 tests and fails two across six serial
files, with zero skips. A separate configuration import check passes.
Both failing checks also fail in individual baseline runs:

- `test_stream_growth_below_reader_keeps_source_row_each_paint[reasoning]`
  fails `assert located_reads`. Reconciliation logs Textual `WidgetError`
  at the trailing-spacer move. Causation remains unverified.
- `test_reasoning_region_commit_preserves_children_controls_and_live_tool`
  fails `assert child_ids`. The assertion expects reasoning children below
  an entry view; the new rendering tree puts passive runs under regions.
  This is a source-reading explanation; this task makes no repair.

The new single hint-query check initially fails collection because
`transcript/geometry.py` does not exist. After implementation, that isolated
check passes. The first 22-case selection passes 18 cases and fails four
fixture checks. The inherited-revision fixture uses another capture's entry.
Three reopen checks omit the existing revision-0 selection backfill in
`SessionDB._init_schema`. The corrected fixture reopens before taking the
source snapshot; the inherited revision uses its original capture. These
are fixture corrections, with no source-storage repair.

All four corrected cases pass individually. The measurement skip case also
passes individually. Further isolated checks pass for source-identity skips,
queue bounds and multi-batch deletes, and fresh configuration imports.
The final selection renews earlier focused evidence after those changes.
Earlier geometry-test hashes are stale after the fixture, source-identity,
and queue checks change; the renewed selection owns final hashes.

## Acceptance and exclusions

The first final selection stops at a new failure: the long-session owner
test expects a zero ledger immediately after `close()`. It finds 3,552 bytes
held by the new pending hint writer. The approved pending-worker contract
requires that charge until the transaction returns. The corrected test
awaits the existing writer before checking zero. That isolated test and the
held-writer charge check both pass. No production code changes for this
correction. The interrupted panel file and the remaining files have no
completed result in this selection. This selection is incomplete.

The user authorizes a third owner selection on 2026-10-20 under AGENTS.md
WR-009. The renewed selection completes in `final-renewed/`: **288 passed,
two unchanged baseline failures, zero errors, and zero skips** across eight
serial targets. All 22 geometry cases pass. The final runtime and test
hashes match before and after the run; every recorded memory-event counter
is zero. The baseline failure identities match exactly. The three owner
files named by the geometry index remain unchanged. TG-AC1 passes; the
whole series remains partial.

SPR-T3 measures and stores hints. It does not use hints for spacers.
The range child's production caller for hint reads does not exist yet;
TG-AC1 drives that query and the recording step directly, as specified.
There is no acceptance check for the SPR-T3 spacer state or either recovery
statement. The four-setting PTY matrix belongs to the range child and stays
unrun here. No new navigation or paint-latency acceptance follows.
The default full suite and the whole TUI directory are not run because the
project requires targeted TUI owner files. Opt-in resource benchmarks are
not selected. These exclusions do not count as pytest skips.

## Recovery and hygiene

Revert the SPR-T3 commit to remove cache use. The additive cache table stays
unused; no source migration rollback or automatic `VACUUM` is required.
This recovery procedure is untested.

The new error paths log tracebacks or explain a disposable-row miss.
Existing cancellation catches in `window.py` remain outside scope. No
dependency or concept changes occur. The canonical TUI skill records the
new APIs and reusable fixture details. Project, feedback, user, and reference
memory writes are skipped: code, specs, evidence, and skill history contain
the task's new facts. The user grants no new lasting preference.

Ruff, whitespace checks, all 12 added relative file/anchor links, and
`agents-links check` pass. The skill update uses the canonical repo files.
The work stays on `dev`; only the task's explicit files enter its commit.
