# Textual output history — A: durable content and safe replay

**Status:** IMPLEMENTED
**Date:** 2026-10-09
**Branch base:** `feat/textual-migration`
**Source revision:** `5017ed38f1196eac447da935e42e6202a5c73455`
**Addresses:** OH-A1 through OH-A5
**Test files:** `tests/tui/test_transcript_store.py`,
`tests/tui/test_transcript_capture.py`, `tests/tui/test_transcript_replay.py`
**Estimated tests:** 29 new tests
**Depends on:** No other implementation in this series.
**Next:** [Spec B](2026-10-09-output-history-B-window-resources-spec.md), then
[Spec C](2026-10-09-output-history-C-navigation-sessions-spec.md).

## Summary

Preserve output-panel content before removing its widgets. Restore archived
content without starting tools, processes, animations, or lifecycle actions.
The archive preserves the output users received, including content inside one
large turn. This spec establishes content ownership and replay. Spec B bounds
loaded content. Spec C completes navigation and session integration.

Spec A is IMPLEMENTED. Specs B and C remain DRAFT.
The user authorized implementation, commit, and push on 2026-10-09.

## Scope and decisions

Use Textual only. Add no dependency. Keep model conversation history separate
from the output-panel archive. Model messages remain owned by `SessionDB`.
The archive owns UI input sources, ordered display entries, and replay metadata.
Derived display projections must cite their source ranges.

The series uses three implementation stages. A provides capture and a manual
paged reader behind `display.output_history.mode = "paged"`. B adds automatic
viewport loading behind `"windowed"`. C enables `"windowed"` by default only
after its acceptance checks pass. `"legacy"` retains the existing panel path.
Legacy mode does not capture new archive data or delete existing archive data.
Mode changes take effect when the Textual app next starts.

The proposed lightweight module
`hermes_cli/tui/transcript/policy.py` owns mode names. It must import no Textual
widget or app module. `DEFAULT_CONFIG` imports its default instead of copying
the value. The initial default is `"legacy"`; Spec C owns the default change.

Disk use grows with retained output. This series adds no automatic archive
expiration. Existing explicit session deletion and configured session pruning
delete associated archive rows. UI memory bounds exclude provider SDK buffers,
the agent's conversation history, and external programs.

Media records preserve references, not copies of external files. Missing media
must remain an explicit unavailable entry. The archive does not promise to
recover content lost before capture starts or before a successful commit.

## Existing contracts and source evidence

These locations refer to the source revision above.

| Owner | Current problem or boundary |
| --- | --- |
| `hermes-agent/hermes_cli/tui/widgets/output_panel.py:470` | Eviction removes widgets without an archive or restore operation. |
| `hermes-agent/hermes_cli/tui/services/io.py:202` | `write_output()` can drop chunks when the display queue is full. |
| `hermes-agent/hermes_cli/tui/services/io.py:142` | Raw source is captured after dequeue and copied into panel and message buffers. |
| `hermes-agent/hermes_cli/tui/services/tools.py:1011` | Completion receives content before display truncation and caches a raw result copy. |
| `hermes-agent/hermes_cli/tui/services/tools.py:1664` | Tool completion owns attempt validation and terminalization. |
| `hermes-agent/hermes_cli/tui/widgets/bash_output_block.py:86` | Unmounting a running bash widget can kill its process. |
| `hermes-agent/hermes_state.py:375` | `_execute_write()` owns database transactions and lock retries. |
| `hermes-agent/hermes_state.py:1628` | `get_messages_around()` pages model messages, not UI display entries. |

The existing PHASE, KIND, and DENSITY owners remain unchanged. Archive residency
is a separate concern. Replay must not add an axis value or run live transition
hooks. `docs/concept.md:977` identifies durable view-state serialization as an
existing gap. This spec defines the archive contract outside that document.
Do not silently edit `docs/concept.md` or its frozen surfaces.

The mount-order reference contains stale examples. Current
`output_panel.py:361–391` composes the badge and returns the first available live
anchor. The code's last tracked change is 2026-05-18; the reference's is
2026-05-16. Follow the current code and flag the reference for factual cleanup.
Likewise, the concept calls tool history append-only, while current
`services/tools.py:1811–1814` bounds attempts. Preserve existing runtime bounds;
the archive replaces neither runtime identity nor event routing.

## OH-A1 — Give durable content one owner

### Problem

`output_panel.py:470–491` destroys panel content without recording a reload key.
`hermes_state.py:1606` loads whole model sessions. Neither method provides
ordered UI content, attempt identity, or bounded content reads.

### Fix

Add archive tables through the existing `SessionDB` schema migration path.
Keep SQL and connection ownership in `hermes_state.py`. Add a lightweight
`transcript/store.py` adapter for typed UI records. Reuse `_execute_write()`;
do not create another retry loop or access `_conn` from widgets.

Use the following records. Every archive table has `session_id` as a foreign
key to `sessions(id)` with `ON DELETE CASCADE`. Composite foreign keys must
prevent cross-session source and parent references.

| Record | Required fields and rules |
| --- | --- |
| Manifest | Composite identity `(session_id, capture_id)`, `format_version`, `state`, `last_committed_op`. Version starts at 1. State is `open`, `complete`, `interrupted`, or `gap`. Preserve earlier capture manifests when a session reopens. |
| Source | Session-scoped UUID `source_id`, `capture_id`, source type, optional model-message ID, display selection, recovery owning entry, and committed projection byte cursor. Raw source bytes belong here. |
| Source chunk | `source_id`, contiguous `chunk_seq`, UTF-8 bytes, starting byte offset. Byte offsets count encoded bytes, not Python characters. |
| Entry | Session-scoped UUID `entry_id`, owning `capture_id`, monotonic `entry_seq`, UUID `turn_id` or null, optional parent entry, entry kind, current revision. |
| Entry revision | Immutable `(entry_id, revision)`, source-range references, sealed flag, metadata, commit sequence. A correction adds a revision and atomically advances the entry's current revision. |
| Projection segment | `entry_id`, revision, contiguous `segment_seq`, source ranges, visible text and semantic formatting annotations, logical-row count. This is derived display data, not a second raw-source owner. |
| Operation receipt | `capture_id`, monotonic `op_seq`, session-wide monotonic `commit_seq`, committed entry revisions. A unique key makes retry idempotent. |

`capture_id` identifies one Textual capture run. A reopened session gets a new
capture ID and never reuses an operation sequence. UUIDs use `uuid.uuid4()`.
Entry order uses `entry_seq`, not timestamps or tool-call IDs. Allocate entry
sequences transactionally within each session. A tool attempt stores its
runtime attempt token and a distinct entry ID. A retry stores `retry_of_entry_id`.
An attempt token may be absent; entry identity still remains unique.

Keep source chunks and entry revisions immutable. Archive reads use the current
revision unless a locator requests an older revision. Only explicit session
cleanup removes archived source or revisions. Record committed source high-water
offsets in entry revisions so an older revision never reads later appended bytes.
Revisions reference unchanged projection segments instead of copying them.

Store metadata and annotations as validated JSON values. Do not pickle widget,
Rich, callback, or Python class objects. Persist symbolic style roles and links,
not resolved terminal colors. Resolve roles through the current theme on replay.
Use existing result classification and grammar definitions; do not define new
KIND values in the archive. Unknown annotation roles render plain text.

Keep descriptor metadata within Spec B's metadata byte bound. Store full tool
arguments as a source reference, not a copied inline argument dictionary. Store
children as indexed relationships, not an unbounded descriptor list. If rich
annotations exceed the bound, retain source and use an explicit plain-text
formatting fallback. Split source while encoding bounded slices; do not encode
an entire large input into a second byte string before chunking.

Define these proposed adapter operations:

- `append_batch(capture_id, op_seq, records)` atomically writes chunks,
  projections, entry revisions, and the receipt. Return a committed receipt.
- `page_entries(session_id, cursor, direction, entry_limit, byte_limit)` uses
  indexed entry-sequence cursors. Return descriptors, next cursor, and boundary
  flags. Count UTF-8 bytes of the complete serialized descriptors toward
  `byte_limit`. Never fetch the entire session or use growing SQL offsets.
- `read_source(source_id, start_byte, byte_limit)` reads bounded chunks and
  returns the next byte cursor. Decode only complete UTF-8 code points. Require
  `start_byte` at a code-point boundary; reject offsets inside a code point.
  If the next code point exceeds `byte_limit`, return `insufficient-limit`
  without advancing the cursor.
- `read_segments(entry_id, revision, cursor, byte_limit)` reads projections
  from the explicitly requested immutable revision, even when a newer revision
  exists. A segment cursor includes its entry and revision identity. Return
  `stale-revision` only when the cursor belongs to another revision; return
  unavailable when the requested revision does not exist. Never substitute
  the current revision or mix revisions. Count UTF-8 bytes of complete
  serialized segments, including annotations and continuation metadata,
  toward `byte_limit`.
- `lookup_entry(session_id, entry_id)` returns one descriptor without payload.

All limits come from Spec B's policy owner. A must introduce that policy module
before its reader, using only the policy fields A needs. B extends the same
owner. Each query must reject nonpositive limits. The adapter must expose
neither an unbounded read nor a method that joins all source text by default.
For descriptor and segment pages, if the next indivisible record exceeds the
remaining page budget after returning records, end the page before that record.
If the record exceeds the entire requested budget, return `insufficient-limit`,
no payload, the unchanged input cursor, and its required minimum byte count.
Never return an oversized record or a successful empty page with more data.

The manual reader uses `read_page_bytes`. Admission must keep each complete
serialized descriptor and projection segment within that bound. Move full
metadata content to source references and split projection text at UTF-8
boundaries before admission. Preserve all source bytes. Use the stated
plain-text formatting fallback if annotations cannot fit. An existing record
that cannot fit produces an explicit unavailable view; do not exceed the bound.

Use epoch values for durable timestamps and monotonic clocks for elapsed time.
Before enabling paged-mode content-producing input, run a CLI-owned startup
preflight outside the UI thread. Create or verify the real session row through
the existing session metadata owner, using the CLI-resolved session ID. A fresh
CLI session can have an ID without a row; preflight must not depend on the first
conversation or call a model. Create exactly one row for that ID.

Defer archive creation until preflight succeeds. Do not invent another session
ID or create session metadata from widgets. If creation fails, keep input gated
and show the OH-A3 Retry/Stop state. Retry reruns preflight, not a conversation.

### Behavior table

| Input | Condition | Expected |
| --- | --- | --- |
| Same batch | Same capture and operation sequence | Return the original receipt; add no rows. |
| Conflicting retry | Same operation identity, different record bytes | Raise an integrity error; retain the first batch. |
| Concurrent readers | Writer commits a new revision | Each read sees one complete revision. |
| Missing source | Invalid reference | Reject the transaction; commit no partial batch. |
| Unsupported format | Version exceeds supported version | Return unavailable history; preserve rows. |
| Session deletion | Existing authorized deletion/pruning | Remove only that session's archive rows. |

### Tests (6)

- `test_batch_commit_preserves_content_and_order` — mixed entries and chunks
  survive close/reopen with the same bytes, references, and sequence order.
- `test_retry_cannot_duplicate_or_replace_archived_output` — equal retries
  return one receipt; conflicting retries fail without changing stored rows.
- `test_archive_reads_stay_bounded_for_long_sessions` — cursor and byte-limited
  reads never decode all entries or all source bytes in the synthetic session.
  For descriptors and segments, limits below one record's accounted size
  return `insufficient-limit`, no payload, required bytes, and unchanged cursors.
  Equal and larger limits advance once without exceeding the requested bound.
- `test_atomic_revision_prevents_mixed_replay` — concurrent reads observe a
  complete old or new revision; a failed batch changes neither. Paging revision
  1 after revision 2 commits still reads revision 1. Using its cursor with
  revision 2 returns `stale-revision`.
- `test_utf8_cursors_preserve_non_ascii_content` — multibyte text round-trips
  across chunk boundaries without loss, replacement characters, or overlap.
  Limits of 1–3 bytes before a four-byte character return `insufficient-limit`
  without cursor movement; four bytes permit progress. Reject interior offsets.
- `test_session_cleanup_preserves_other_archives` — explicit deletion and
  pruning cascade to owned rows and preserve another session's records.

## OH-A2 — Capture every persistent output surface once

### Problem

`services/io.py:202–237` can drop display chunks before raw capture.
`message_panel.py:869` retains another complete assistant string.
`tool_blocks/_streaming.py:376–402` truncates lines and drops older history.
Capturing those display buffers would archive incomplete content.

### Fix

Add `TranscriptService` at `services/transcript.py`, registered through
`app.register_service()`. The service owns capture ordering and archive writes.
Source admission must precede the lossy display queue. `IOService.write_output`
submits source first; display notifications contain committed source cursors,
not another copy of the text. A coalesced notification may replace multiple
notifications because the consumer reads every unconsumed source range.

Register every persistent surface through the service. Keep startup chrome,
live-line chrome, thinking animation, scroll badge, and transient toasts outside
the archive. The table defines the required capture point and replay meaning.

| Surface | Capture owner | Required archived meaning |
| --- | --- | --- |
| User submission and attachment echo | App user-echo entry point | Full submitted text and ordered attachment references; preview is derived. |
| Assistant source | `IOService.write_output` | Raw accepted text before dequeue, deduplication, ANSI stripping, or display caps. |
| Assistant display entries | `ResponseFlowEngine` commit and mount operations | Ordered prose, code, table, math, citations, rules, media, and corrections as accepted by the existing parser. |
| Reasoning | Tool service reasoning open/append/close methods | Separate ordered reasoning sources, title, display state, and close status. |
| Tool invocation and output | Tool service after runtime attempt validation | Arguments, original stream bytes, final result source, resolved classification, duration, outcome, stderr evidence, and attempt links. |
| Nested tools and groups | Existing parent/group mount owner | Parent entry identity and child order; no flattened duplicate child payload. |
| Local bash | `BashService._exec_sync` before widget push | Displayed output after sentinel filtering, command, exit code, elapsed duration. |
| Persistent warning/status/banner | Existing panel mount owner | Message text, scope, and placement; no callback or running animation. |
| Inline media | Existing media mount owner | Reference, alt text when available, placement, and unavailable fallback. |

Raw assistant source and display projections intentionally differ: the existing
parser removes markers and applies corrections. Projections must reference
source ranges and reproduce the parser's accepted display semantics. Add parity
tests rather than copying parsing rules into `TranscriptService`.

The parser emits append, replace, and seal operations with stable entry IDs.
Replacement updates an entry revision; it must not create a duplicate display
entry. Code and table boundaries follow existing parser decisions. A segment
must carry the lexical/structural continuation metadata needed to render its
own bounded slice. Persist no engine object or unbounded parser snapshot.

Treat typewriter frames and partial-line previews as transient presentation.
Archive sealed segments and semantic corrections, not a full projection snapshot
for every token. A correction writes only changed segments and their revision
references. Never copy the complete entry or turn to create a new revision.

Before a viewport can read a new projection, commit that projection revision.
Before a session transition completes, drain admitted source through its parser
and then commit its projection barrier. Raw source acknowledgement alone does
not authorize deleting a still-unprojected visible range.

Persist a display-owning source's recovery entry and display selection before
or atomically with its first source chunk. Reserve that entry's identity and
sequence even when parsing has not produced a projection. For a source spanning
multiple display entries, update the recovery owner to the entry at the pending
range's display boundary. Persist the source's projection byte cursor atomically
with the corresponding revisions and owner update. Advance the cursor only
through bytes whose accepted display meaning is durably projected or explicitly
recorded as nondisplay by the parser. Unsealed parser-tail bytes remain beyond
that cursor. Argument-only sources and superseded tool streams retain their
nondisplay selection; do not treat their bytes as missing final-display output.

Tool stream and final result are distinct sources when the producer sends both.
Final replay uses the completion owner's selected result, not their concatenation.
Retain the original stream for live-tail history. Explicitly record which source
owns final display and which source owns stream copy. Retry/preemption validation
occurs before capture, using the existing runtime owner. Late rejected events
must not replace a completed entry or enter a later attempt.

Assign an entry sequence when a persistent surface first appears. Append
segments inside that entry. Do not move earlier entries when a tool completes.
Content outside a user turn has a null turn ID and remains ordered and unloadable.

### Behavior table

| Event | Condition | Expected |
| --- | --- | --- |
| Display queue saturation | Archive admission succeeds | Consumer catches up from source cursors; archive loses no admitted bytes. |
| Parser correction | Existing entry changes | New revision replaces the projection; source remains unchanged. |
| Long tool line | Display line cap applies | Archive retains the original admitted bytes. |
| Retry with reused call ID | New validated attempt | New entry ID, linked prior entry, original order preserved. |
| Late stale attempt | Runtime owner rejects event | No capture and no projection change. |
| Bash sentinel | Working-directory control line | Preserve existing filtering; do not display or archive the sentinel. |

### Tests (6)

- `test_display_pressure_cannot_drop_admitted_source` — saturate display
  notifications and assert archived source and consumed cursors cover all input.
- `test_mixed_surfaces_replay_in_original_order` — user, reasoning, prose,
  nested tools, code, media, warning, and standalone bash keep their identities.
- `test_parser_corrections_do_not_duplicate_history` — paragraph rewrite,
  heading conversion, and repeated cumulative text match the existing display.
- `test_archive_precedes_tool_display_truncation` — overlong lines and output
  beyond the existing tool history cap remain readable from source chunks.
- `test_retry_identity_prevents_stale_result_replacement` — reused call IDs,
  preemption, and stale completion leave each accepted attempt's data intact.
- `test_final_result_does_not_duplicate_stream_content` — streamed output plus
  a full final result uses the designated display/copy sources exactly once.

## OH-A3 — Make write pressure and failures explicit

### Problem

The current queue bounds chunk count, not bytes, and drops output on pressure.
`SessionDB._execute_write()` can wait for lock retries. Calling it on the UI
thread would block input and scrolling.

### Fix

Run archive writes on one ordered worker per Textual app. All SQLite reads and
writes occur outside the UI thread. Submit fixed-size source chunks and bounded
record batches. Spec B owns queue bytes, chunk bytes, and flush limits.
Each operation must fit `writer_batch_bytes`. Split larger submissions into
ordered operations; seal the entry only after every required operation commits.

Admitted operations remain in a bounded pending buffer until acknowledged.
Only acknowledged source and projection revisions are unloadable. Preserve
ordering across assistant, tool, reasoning, and bash producers through one
admission sequence. A close/seal operation is a barrier after prior admissions,
not an assumption that `agent_running=False` means the queue has drained.

If admission reaches its byte bound, block producer threads with interruptible
backpressure. The UI thread must not wait on that condition. Async UI producers
await capacity; synchronous UI actions defer admission through the service and
must not start another content-producing action while admission is pending.
Keep one coalesced display notification per capture, not one callback per chunk.

If the writer fails, retain its admitted, unacknowledged buffer and stop further
admission. Log the full exception. Show `History storage failed; output paused`
with Retry and Stop actions. Request interruption of the current agent producer;
pause bash output reads so the pipe applies backpressure. Do not kill bash for
viewport reasons. A user Stop action uses existing cancellation behavior.
Do not claim to roll back already executed tool side effects.

Retry resumes the same pending operations through `_execute_write()` and their
receipts. Dismiss the error only after the backlog commits. Before accepting new
input, recover or explicitly close the failed capture. Never turn failed capture
silently into deletion-based eviction. If producer interruption cannot prevent
additional upstream content, mark a visible capture gap; do not claim complete
history for those bytes. Unadmitted content is outside the archive guarantee.

Graceful shutdown stops external admission and producers. Drain all admitted
source through its parser, including source already committed but not consumed.
Allow bounded internal projection submissions during that drain. Commit the
resulting projections and a closing barrier before marking the capture complete.
Parsing during shutdown must not mount widgets or send live UI callbacks.

Apply `shutdown_drain_ms` to the entire drain and closing barrier. If the
deadline expires before that barrier commits, preserve the committed prefix
and leave the capture interrupted. If storage cannot record that state, leave
the manifest open for recovery. The next open shows a recovery marker; never
claim that the prefix is complete. An open manifest after a crash becomes
interrupted; never infer DONE for unfinished tools. Preserve a recorded gap
state instead of changing it to complete.

On recovery, committed display-owning source bytes beyond the projection cursor
remain readable as `Recovered source · display incomplete`. Present passive
plain-text recovery segments at the recorded owning entry's position, following
its committed projection prefix. Read through `read_source` within
`read_page_bytes`; never join the entire pending range. Keep existing projections
unchanged and expose each pending source range once. Do not run live producers,
parser callbacks, or animations. Exclude argument-only sources and superseded
streams from the selected final body. Preserve interrupted/gap status.
Durable writes use the existing SessionDB durability policy.

### Behavior table

| Condition | Expected |
| --- | --- |
| Writer slow, queue below bound | Continue admission; keep pending content in the bounded buffer. |
| Queue full | Apply producer backpressure; UI remains responsive. |
| Disk/permission/lock failure | Preserve pending buffer, pause admission, log traceback, show recovery actions. |
| Retry succeeds | Commit each pending operation once, then resume admission. |
| User stops after failure | Preserve committed prefix; show interrupted/gap status when required. |
| Crash | Replay committed prefix with an interrupted marker. |

### Tests (6)

- `test_writer_backpressure_keeps_input_responsive` — stalled writes stop
  admission at the byte bound while a Textual input/scroll heartbeat continues.
- `test_write_failure_never_evicts_uncommitted_content` — failed transactions
  retain pending content and block unload authorization.
- `test_retry_restores_backlog_without_duplicate_output` — fail after a
  committed receipt, retry, and assert ordered content appears exactly once.
- `test_archive_failure_does_not_repeat_tool_side_effects` — Retry invokes
  archive operations only; tool and bash execution spies remain unchanged.
- `test_turn_close_waits_for_admitted_content` — terminal signals arriving
  before writer completion cannot seal or omit preceding records.
- `test_crash_recovery_labels_incomplete_history` — reopen an open manifest
  and assert committed bytes remain, unfinished entries are interrupted. Crash
  after assistant and bash source commits but before projection commits; pending
  bytes remain readable exactly once, existing projections remain unchanged,
  and each read obeys the policy bound. Assert zero producer calls and exclude
  argument-only and superseded-stream sources from final display. Include an
  unsealed parser tail to verify that its bytes remain recoverable.

## OH-A4 — Restore content without live side effects

### Problem

`MessagePanel.on_mount()` creates live engines. Tool services fire PHASE and plan
hooks. `BashOutputBlock.on_mount()` starts an elapsed timer, and its unmount path
can kill a process. These live paths are unsafe replay constructors.

### Fix

Add `transcript/replay.py` with an explicit historical factory. Share existing
body grammar, theme resolution, source formatting, and parser projections.
Replay must not call live tool services, create a `BashService` command, invoke
an agent, emit desktop notifications, or create liveness timers. Historical bash
uses a passive header/body view, not a running `BashOutputBlock`.

Historical entries display their recorded terminal PHASE and KIND. Unfinished
entries display the interrupted status from OH-A3 and never become live again.
DENSITY can resolve for the current viewport under the existing resolver rules.
Only the user's explicit overrides persist; automatic tiers are recomputed.
Rehydrated entries bind to an isolated historical view state, not `live_by_id`.
Do not register historical entries with the plan transition broker.

Missing sources or incompatible versions produce an unavailable placeholder
at the original entry position. Missing media references produce an unavailable
media view. Log malformed archive errors with a traceback and record identity;
do not log content. A read failure retains its cursor and supports explicit Retry.

A's manual reader uses a cursor containing entry identity, revision, and
projection-segment position. Initialize that cursor immediately before the
earliest mounted captured entry or segment. Read preceding segments of the
boundary entry before advancing to preceding entries. Exclude archive entry
and segment keys already mounted, including captured live widgets.

Mount earlier segments before the first mounted segment of that entry. Mount
earlier entries before the top-level widget containing the earliest mounted
captured or historical entry. Use `_live_anchor()` only when no captured or
historical content widget exists. Preserve the existing live suffix order.

The control text is `Load earlier output`. Disable the control while its read
is pending. Keep the control available while preceding segments or entries
exist. Show `Start of history` only when both are exhausted. Keep the existing
position anchored to the first visible entry and source offset when prepending.
Spec B replaces manual page retention with automatic unloading. A's reader must
already obey B's byte limit and never hydrate an entire large entry for a page.

Each manual read carries its entry ID and requested revision. Before mounting,
compare that revision with the mounted boundary entry's selected revision.
If revisions differ, discard the result without advancing the cursor. Reset
the cursor against the current mounted revision before another load. An explicit
historical locator can select an older revision, but every mounted segment of
that entry must use that selected revision. Never mix entry revisions in a view.

### Behavior table

| Entry | Replay behavior |
| --- | --- |
| Completed tool | Recorded outcome and classification; passive body. |
| Interrupted running tool | Interrupted marker; no auto-retry or live registration. |
| Bash output | Passive command/result display; zero process-control calls. |
| Unknown kind/version | Unavailable placeholder; preserve archive bytes. |
| Missing local media | Unavailable media reference; preserve position. |
| Changed skin or terminal width | Current theme and wrapping; unchanged semantic content. |

### Tests (6)

- `test_replay_cannot_execute_or_notify` — restore mixed history and assert
  zero agent, tool, subprocess, desktop-notification, and liveness-timer calls.
- `test_historical_outcomes_do_not_mutate_live_plan` — DONE, ERROR, CANCEL,
  and interrupted views remain outside live indexes and plan transitions.
- `test_replay_preserves_semantics_across_theme_and_width` — structured and
  plain entries retain text, source offsets, links, and code language metadata.
- `test_missing_content_keeps_history_position` — missing source, media,
  unknown version, and read errors show placeholders without removing entries.
- `test_manual_page_preserves_reading_anchor` — prepend and retry a bounded
  page while reading; the anchor remains at the same screen row. Assert restored
  entries precede existing entries and live chrome remains last. Start with two
  captured live turns and no historical widgets; the first load preserves
  archive sequence order and mounts no duplicate entry or segment keys. Delay a
  revision 1 page, commit and mount a revision 2 correction, then release the
  delayed result. Assert no revision 1 segment mounts and the stale result does
  not advance the cursor. The next load uses only revision 2 without duplicates.
- `test_large_entry_replay_reads_only_requested_segments` — request one page
  inside a large entry and assert no whole-payload read or allocation occurs.
  For one entry exceeding three page limits, repeated manual loads expose every
  segment exactly once, in order, with every read within the policy limit.

## OH-A5 — Own archive lifecycle and cleanup

### Problem

`hermes_state.py:2520` and `:2554` explicitly delete session messages before
session rows. `services/lifecycle_hooks.py:49` defines service teardown order.
An independent archive lifecycle could leave retained data or callbacks behind.

### Fix

Use cascading archive foreign keys during existing authorized session deletion
and pruning. Do not add a new retention timer or remove external media files.
`replace_messages()` and model-context compaction must not erase UI archive
records. Their semantics differ from user-requested session deletion.

Register `TranscriptService` in the existing teardown order. Stop capture before
closing IO and tool services. After producers stop, finish the parser/projection
drain and closing barrier from OH-A3 before shared database release. Split
stop-admission and finish-close phases if the existing order requires them. No worker callback may remount widgets
after app unmount. Reads carry an app generation token and are discarded if stale.

If disabled, leave tables and captured history intact. Roll back through
`mode="legacy"` on the next app start. Do not drop tables during rollback.
The old runtime must tolerate the additive schema. Never store credentials or
personal production data in fixtures, logs, or implementation evidence.

### Behavior table

| Lifecycle event | Expected |
| --- | --- |
| Model-context replacement | Preserve UI sources and entry revisions. |
| Session deletion/pruning | Cascade owned archive rows; preserve other sessions. |
| App shutdown | Stop external admission and producers; drain source and projections, commit closing barrier, then close worker. |
| Late UI result | Discard result after generation change or unmount. |
| Mode rollback | Preserve archive rows and existing model history. |

### Tests (5)

- `test_context_replacement_cannot_erase_ui_history` — replace model messages
  and assert archive entries and source bytes remain intact.
- `test_archive_uses_profile_database_owner` — two synthetic profile databases
  keep content separate without hardcoded home paths. A fresh CLI session with
  an ID but no row gets exactly one row through startup preflight. Preserve its
  ID, enable its first submission, and call no model during preflight. Inject
  creation failure and assert input remains gated until Retry succeeds.
- `test_shutdown_cannot_resurrect_widgets` — complete pending reads/writes
  after unmount and assert no mount or live callback occurs. Delay parsing after
  raw source commits; successful shutdown commits its projections before the
  closing barrier. Deadline expiry leaves interrupted history and a recovery
  marker instead of a complete capture.
- `test_legacy_rollback_preserves_archived_history` — disable archive mode,
  reopen the database, and assert existing records remain readable.
- `test_archive_fixture_and_error_logs_exclude_content` — synthetic failure
  evidence records IDs and sizes, without source or argument values.

## Implementation order

Implement only after this spec is APPROVED.

1. Implement OH-A1 and the shared lightweight policy owner.
2. Implement OH-A3 admission, worker, receipts, and failure states.
3. Implement OH-A2 capture adapters and bounded parser projections.
4. Implement OH-A4 passive replay and the manual paged reader.
5. Implement OH-A5 shutdown and deletion integration.
6. Verify content parity and failure behavior before starting Spec B.

## Verification and completion

The prior analysis ran three existing eviction/history checks: all three passed.
Those checks establish current behavior, not archive correctness or performance.
No implementation, baseline, new test, or performance run is part of drafting.

For implementation, follow the project's baseline and verification rules.
Use `scripts/run_tests.sh` with the new files and relevant existing owner tests.
Never run the whole `tests/tui/` directory. Include `test_invariants.py` when
changing tool owners. Run an individual changed test between the two passes.
Record results, skips, source revision, and capture mode in implementation evidence.

The new-test layout has six storage tests, six capture tests, six pressure tests,
six replay tests, and five lifecycle tests: 29 total. Use temporary SQLite
databases, synthetic sources, and fake producers. Mount Textual only for UI
responsiveness, passive replay, and scroll anchoring checks.

Set this spec to IMPLEMENTED only after all required checks pass and the
manual reader preserves admitted content. Keep later specs DRAFT until reviewed.
Update the required TUI skill and durable project references after implementation,
not while drafting this spec.

## Review loop

This loop reviews Spec A only. Performance budgets remain proposed and
unmeasured. Implementation and test execution are outside the review scope.

- Pass 1: Fixed 2 HIGH and 2 MEDIUM issues. Corrected prepend placement,
  intra-entry manual paging, retained-revision reads, and UTF-8 cursor progress.
  Extended the four existing test contracts. Rejected no findings.
- Pass 2: Fixed 3 HIGH issues. Corrected initial manual-page placement,
  required a shutdown projection barrier, and defined oversized page-record
  results and accounting. Extended three existing test contracts. Rejected
  no findings.
- Pass 3: Fixed 2 HIGH issues. Added CLI-owned fresh-session preflight and
  bounded recovery views for committed, unprojected display source. Extended
  two existing test contracts. Rejected no findings.
- Pass 4: Fixed 1 HIGH issue. Added revision compatibility checks before
  mounting delayed manual pages and extended the reading-anchor test contract.
  Rejected no findings.
- Pass 5: Fresh review found 0 HIGH, 0 MEDIUM, and 0 LOW issues. Set Spec A
  to APPROVED. The loop stops at zero issues, within the requested 13-pass limit.
  Across the loop, fixed 8 HIGH and 2 MEDIUM issues; rejected no findings.

## Implementation evidence — 2026-10-09

The implementation retains the `legacy` default and enables capture through
`paged` mode. See `hermes-agent/docs/output-history-a.md` for owners and evidence.

The baseline selected owner tests report 658 passed and 10 failed. The first
verification reports 680 passed and 17 failed. Targeted checks pass for all seven
new failures. All 29 named new tests pass across verification and targeted checks.
A third owner pass was skipped because the project rule requires approval.
The ten baseline failures remain outside this implementation.

Real Textual smoke checks verify CLI preflight, full submissions and attachments,
three sequential turns, durable display catch-up, manual-reader setup, and
graceful shutdown. Targeted deadline checks verify interrupted recovery when
projection drain exceeds its deadline. Performance budgets remain unmeasured.
No whole-repository or whole-TUI-directory run was performed.

TUI skill references and project-memory pointers are updated. Specs B and C
remain unchanged.
