# Textual output history — B: viewport loading and resource bounds

**Status:** IMPLEMENTED
**Date:** 2026-10-09
**Branch base:** `feat/textual-migration`
**Source revision:** `5017ed38f1196eac447da935e42e6202a5c73455`
**Addresses:** OH-B1 through OH-B5
**Test files:** `tests/tui/test_transcript_window.py`,
`tests/tui/test_transcript_resources.py`, `tests/tui/test_transcript_anchor.py`
**Estimated tests:** 29 new tests
**Depends on:** [Spec A](2026-10-09-output-history-A-store-replay-spec.md)
must be IMPLEMENTED before enabling automatic unload.
**Next:** [Spec C](2026-10-09-output-history-C-navigation-sessions-spec.md).

## Summary

Keep the visible output and nearby content loaded. Unload archived content
outside that window and restore content when users scroll back. Preserve the
reading position, active tool control, copy sources, and output order. Bound
large entries inside one turn so a turn-count limit cannot hide memory growth.

This is residency work around PHASE, KIND, and DENSITY. It does not add axis
values or replace the existing density resolver. DENSITY controls presentation;
residency controls which archived content has widgets and decoded payloads.

## Scope and policy owner

Extend `hermes_cli/tui/transcript/policy.py`, introduced by Spec A.
`TranscriptPolicy` owns these proposed defaults and validates configuration.
`DEFAULT_CONFIG` derives its `display.output_history` defaults from that owner.
Other code and tests must import the policy. Do not copy numeric defaults.

These values are proposed engineering budgets, not measured capacity claims.
Implementation evidence must verify them before the final default change.

| Policy field | Default | Meaning |
| --- | --- | --- |
| `mode` | Initial default from A; final change owned by C | `legacy`, `paged`, or `windowed`. |
| `page_entries` | 32 | Maximum descriptors per archive page. |
| `source_chunk_bytes` | 65,536 | Maximum encoded source bytes per chunk; preserve UTF-8 boundaries. |
| `segment_rows` | 128 | Maximum logical rows per projection segment. Long rows also split at the source-chunk boundary. |
| `read_page_bytes` | 262,144 | Maximum decoded source/projection bytes per worker read. |
| `writer_queue_bytes` | 4,194,304 | Maximum admitted, unacknowledged serialized record bytes. |
| `writer_flush_ms` | 50 | Maximum batching wait before a pending write starts. |
| `writer_batch_bytes` | 262,144 | Maximum serialized record bytes in one write batch. |
| `overscan_viewports` | 2 | Extra viewport heights above and below visible content. |
| `unload_viewports` | 4 | Distance beyond which an unneeded segment becomes unloadable. |
| `mounted_widget_limit` | 1,024 | Maximum history-managed descendant widgets, including pinned shells and historical controls. Permanent app chrome is excluded. |
| `resident_payload_bytes` | 16,777,216 | Maximum decoded source, projection, parser-tail, renderer, and history-cache content bytes retained by the UI. |
| `specialized_payload_bytes` | 262,144 | Maximum payload bytes materialized for an existing full-payload specialized renderer. |
| `metadata_cache_entries` | 512 | Maximum cached archive descriptors and height-index pages. |
| `descriptor_metadata_bytes` | 16,384 | Maximum serialized metadata bytes per descriptor or continuation record. Full arguments and content use source references. |
| `reconcile_slice_ms` | 8 | Cooperative UI mount/unmount work budget per event-loop slice. |
| `shutdown_drain_ms` | 2,000 | Maximum graceful drain wait before interrupted-capture recovery applies. |

Byte accounting measures retained UTF-8 text and serialized semantic records,
not Python object overhead. Widget accounting and the memory acceptance check
cover that overhead separately. Input arguments already owned by the agent or
SDK are excluded while a service call borrows them. UI caches, retained worker
results, and UI-owned copies are included. Release borrowed arguments after
chunk admission; do not use that exclusion for long-lived references.

Numeric policy fields must be positive integers; booleans are invalid integers.
Validate `mode` against Spec A's canonical mode names separately.
`source_chunk_bytes` must hold at least one four-byte UTF-8 code point.
`unload_viewports` must exceed `overscan_viewports`. Require
`source_chunk_bytes <= read_page_bytes <= resident_payload_bytes` and
`writer_batch_bytes <= writer_queue_bytes`. The one-source projection workspace
formula below must fit `resident_payload_bytes`. Each descriptor or continuation
record must fit both `descriptor_metadata_bytes` and `read_page_bytes`.

Use Spec A's storage serializer to calculate minimum complete record and
operation-envelope sizes. Do not duplicate the wire format in the policy.
During startup preflight, validate those minima with the actual session/capture
identities: source records must hold a four-byte code point; projection records
must hold that point and a source reference; descriptors must hold required
identity and metadata. Each minimum operation must fit `writer_batch_bytes`,
and each readable record must fit its applicable read/metadata limit.
Before every admission, include the actual serialized envelope in accounting.
Split source and projection records below their configured maxima when required
to fit a complete operation. Never split a UTF-8 code point. If a changed
identity/counter makes the minimum record impossible, gate admission and report
an invalid policy before accepting that record.

Invalid configuration falls back to the complete default policy and emits one
warning naming invalid keys without content. Revalidate the fallback during
preflight; if even the fallback cannot encode a mandatory record, keep input
gated and use Spec A's Retry/Stop failure path. Do not bump `_config_version`
for these additive keys. Read through the CLI's existing configuration path.

## OH-B1 — Replace destructive turn eviction with a bounded window

### Problem

`output_panel.py:470–491` counts only `MessagePanel` and `UserMessagePanel`.
`app.py:1738` invokes eviction only at idle. A large turn and standalone output
can exceed practical widget and payload bounds.

### Fix

Add `transcript/window.py` with `TranscriptWindowController`. `OutputPanel`
owns one controller in archive modes. The controller manages a paged ordered
entry index, mounted entry/segment keys, in-flight requests, and height-index
pages. It must not retain a descriptor or height object for every session entry.

Use the archive sequence as the transcript order. In `windowed` mode, select
the viewport plus overscan as the target window. Coalesce scroll, resize, append,
revision, focus, and density changes into one pending reconciliation. Schedule
another bounded slice when work remains. Never perform archive IO on the UI
thread or reconcile synchronously for each token.

Read descriptors first, then required source/projection segments. Mount only
segments in the target window. Unload sealed, acknowledged segments outside the
unload distance. Under resource pressure, unload the farthest eligible segment
first, even inside that distance. Tie-break by lower archive sequence. Keep
the required visible segments; shrink overscan before rejecting visible content.

The controller also enforces bounds in `paged` mode. Manual earlier/later page
controls move the loaded window and leave recoverable placeholders. They must
not append pages indefinitely. `legacy` mode preserves existing eviction.
Remove obsolete `_MAX_TURNS` and `_EVICTION_THRESHOLD` only from the archive-mode
path; keep the legacy behavior behind its explicit branch until rollout completes.

Page loads carry `(session_generation, request_id, entry_id, revision)`.
Only the latest compatible result enters the mounted window. Deduplicate reads
for the same range. Cancel obsolete requests and release their results. The
writer backlog remains independently bounded by Spec A's admission policy.

The controller owns one resident-capacity ledger shared by readers, parser
buffers, renderers, caches, and copy actions. Before a read starts, reserve its
maximum retained result bytes, including serialized metadata and decoded text.
Use a smaller read limit or wait asynchronously if remaining capacity cannot
hold a full page. Transfer the reservation to its new owner without a second
charge. Keep canceled read reservations until the worker acknowledges result
release; cancellation alone does not free capacity. Queued read requests retain
only bounded locators, not decoded payloads. Deduplication and reservations
bound concurrent work; never enqueue one request per session entry.

`TranscriptPolicy.projection_workspace_bytes(active_sources)` owns the required
reservation: `read_page_bytes + writer_batch_bytes +
active_sources * descriptor_metadata_bytes` while sources are active or draining;
otherwise zero. Reserve one app-wide input/read buffer and one output-operation
buffer, plus one bounded continuation record per source. Parse one source slice
at a time through this workspace. Bound each retained continuation record by
`descriptor_metadata_bytes`; use OH-B2's formatting fallback when state cannot
fit. Transfer complete operations to A's writer queue without retaining a copy.
Keep admitted serialized operations charged to the writer queue until acknowledgement.

Before admitting a producer or opening another source, reserve the increased
workspace and its mandatory shell capacity. Gate that producer/source if the
reservation cannot fit. Readers, copies, search, caches, and renderers must not
borrow the reserved workspace, even while its buffers are empty. Charge the
reservation once in the resident ledger; workspace contents do not add a second
charge. Preserve the reservation through display-capacity pressure and shutdown.
Release each continuation slot only after that source closes and its admitted
prefix has a committed projection cursor. Release shared buffers only after all
sources meet that condition. A storage failure retains the reservation until
Retry commits the drain or Stop closes the worker and releases its buffers.

Before mounting a replacement subtree, reserve its widget count and any extra
payload copies. Release eligible old bodies first when both subtrees cannot
coexist. Preserve the anchor through spacers during that exchange. If mandatory
content cannot fit, retain the current view and show the capacity state from
OH-B4 instead of mounting beyond a bound.

### Behavior table

| State | Expected |
| --- | --- |
| Pinned at live edge | Load the live window; archive older content and unload eligible segments. |
| User reads older output | Keep the reading window; new output updates the archive and pending badge. |
| Rapid direction reversal | Cancel obsolete reads; mount no duplicate entry/segment keys. |
| One large turn | Unload its sealed segments before the turn ends. |
| No user turn | Apply the same policy to bash, warnings, and persistent status. |
| Resource pressure | Shrink overscan, then evict eligible distant segments. |

### Tests (6)

- `test_long_session_keeps_only_the_loaded_window` — thousands of entries
  leave bounded mounted keys and remain recoverable in archive order.
- `test_active_turn_cannot_bypass_segment_unloading` — stream many sealed
  segments inside one turn and verify older segments unload before completion.
- `test_standalone_output_obeys_history_bounds` — bash and persistent status
  entries without turn IDs follow the same window and accounting rules.
- `test_scroll_reversal_cannot_mount_stale_pages` — reversed scroll and delayed
  read results produce one current window without duplicate keys.
- `test_paged_mode_cannot_accumulate_every_loaded_page` — repeated manual
  earlier/later loads release distant pages and retain recoverable cursors.
- `test_pressure_shrinks_overscan_before_visible_content` — exhaust a budget
  and assert visible content survives while optional segments unload first.
  Delay concurrent read completions with less than two pages of free capacity;
  assert reservations prevent over-admission and remain charged until canceled
  workers acknowledge release.

## OH-B2 — Segment large bodies without losing source

### Problem

`widgets/renderers.py:119–133` keeps rendered, plain, and replay data.
`message_panel.py:869–876` keeps full assistant raw text. Tool completion caches
`_renderer_output_raw` at `services/tools.py:1035`. One entry can dominate memory
even after turn eviction works.

### Fix

Use Spec A's source chunks and projection segments as body storage. Add a
range-backed historical body view for prose, code, tables, reasoning, tool
output, and bash. A live entry has a lightweight shell and an append cursor;
sealed body segments can unload independently of that shell.

Bound incomplete rows, code-fence accumulation, table accumulation, citation
buffers, and engine replay buffers with source-backed cursors. An open fence or
newline-free source must not require retaining all prior input. Keep bounded
lexical context and partial display text; archive the remaining source.
Logical source offsets remain stable when the visual row splits or wraps.

Existing specialized renderers can materialize payloads only within
`specialized_payload_bytes` and the remaining resident budget. Larger payloads
use a paged text/code body with the recorded KIND, outcome, title, source links,
and an explicit `Large output · paged text` caption. No full-payload classifier
or renderer may run on every historical remount. Reuse the completion owner's
recorded classification. Preserve existing ERR evidence and recovery hints.

The same materialization bound applies to initial UI completion. If a result
exceeds the bound, do not join its full stream or pass the full payload to the
UI classifier. Keep an already resolved KIND; otherwise use existing
`ResultKind.TEXT` with confidence zero and the paged-output caption. Record that
decision once. The agent's original result is unchanged. Small payloads retain
the existing classifier path; no partial JSON parse may claim full classification.

For oversized tables and structured output, the paged view preserves source
and exposes bounded text rows. It does not claim full table sorting or a complete
tree expansion. A user can export the complete source through Spec C. The
fallback is deliberate and visible; no silent truncated JSON or table is allowed.

Split long source rows at complete UTF-8 boundaries. Show continuation marks
as display-only annotations; copy must exclude those marks. Maintain the source
offset map through tabs, ANSI styles, links, wide characters, and wrapped rows.
Carry ANSI/lexer continuation state in bounded metadata; do not read the whole
prefix to render one distant segment. If continuation cannot be represented,
show a plain-text slice with an explicit formatting fallback and intact source.

Replace UI full-source buffers with archive references in archive modes.
B moves every existing complete-entry or complete-code copy action to budgeted
async reads through Spec A's adapter. This includes `raw_response_text()` and
`all_prose_text()` callers, `ContextMenuService.copy_all_output()`, tool context
menus, and tool/code controls that currently call `block.copy_content()`.
Freeze each copy request's session generation, entry revisions, source selection,
and source/projection endpoints before reserving or reading payload. Appends and
corrections after that point do not enter the copy. Build a bounded immutable
read plan on the archive worker; count its retained metadata in the resident
ledger and metadata cache bound. For copy-all, freeze the last included entry
and each included revision before reading payload. If the complete plan cannot
fit, leave the clipboard unchanged and show the existing copy-capacity message.
Reads use only that plan and immutable revisions, never current-revision lookups
between payload pages. Cancel on session change; recheck generation immediately
before clipboard handoff. Release plans and reservations on every terminal path.
Tool copy reads A's recorded stream/final-result source selection. Code copy
reads the complete accepted code-body projection range, excluding display-only
continuation marks and surrounding fence delimiters. Neither action reads only
resident body segments. Copy-all reads the complete session's accepted display
projections in archive order, including unloaded entries; it never copies only
the mounted logs. Reserve the complete selected
content before reading, include assembled text and intermediate copies in the
resident ledger, and release UI copies after clipboard handoff. On failure or
cancellation, leave the clipboard unchanged and release reservations. Log read
failures with traceback and expose Retry. Do not call synchronous full getters.
If complete content cannot fit, leave the clipboard unchanged and show
`Complete copy exceeds output capacity`. Enable an export action only after
Spec C supplies export. C extends these reads with selection, overlays, and
complete export; B does not depend on C's implementation to reach IMPLEMENTED.
No regular append, resize, density change, or page read may call full getters.

Before C, current-session history search uses a frozen snapshot of loaded user
text and assistant prose segments only. Label the scope `Search loaded output`.
Do not invoke full-source getters or claim complete-session coverage. Reserve
snapshot text, combined search strings, case-folded matching copies, snippets,
and result widgets before constructing them. If the snapshot cannot fit, show
`Output capacity reached` without building a partial index. Release search
copies, results, and reservations on close or session change. Preserve existing
cross-session search semantics; include any UI-owned results in the same ledger.
A match stores its entry/source locator. If its body becomes hidden or unloaded,
jump through B's range loader and anchor rules instead of using stale widgets.
Do not implement a new archive-wide search engine in B.

### Behavior table

| Content | Expected |
| --- | --- |
| Small structured payload | Existing specialized rendering within the budget. |
| Oversized structured payload | Recorded KIND plus explicit paged-text presentation. |
| Huge open code fence | Bounded live tail; sealed source ranges remain loadable. |
| Newline-free output | Bounded source slices and offset mapping; no source truncation. |
| Hidden reasoning or collapsed body | Unload payload; preserve descriptor and user override. |
| Oversized error | Keep bounded stderr evidence visible; retain complete source for paging/export. |

### Tests (6)

- `test_large_body_cannot_materialize_whole_payload` — navigate into a large
  entry and spy on source reads and retained buffers to enforce page limits.
  Exercise existing full-copy actions before C: small content copies through
  bounded async reads; oversized content leaves the clipboard unchanged,
  shows the capacity message, and exposes no unavailable export action.
  Verify copy-all includes unloaded projections in archive order. Exercise
  tool and code controls after internal segments unload: copy complete content
  when capacity permits; otherwise preserve the clipboard and show the capacity
  message. Include cancellation and read failure before clipboard handoff.
  Append and replace revisions during a read; assert copy uses its frozen
  selection and endpoints. Switch sessions before handoff; assert the clipboard
  remains unchanged and the plan/reservations release.
- `test_open_fence_keeps_source_without_unbounded_parser_state` — stream a
  long unfinished fence and assert bounded buffers and complete archived bytes.
- `test_long_unicode_row_preserves_copy_offsets` — page a newline-free row
  containing wide characters, tabs, links, and ANSI styles without lost source.
- `test_specialized_renderer_budget_has_visible_fallback` — cross the payload
  bound and assert paged presentation retains KIND and identifies its fallback.
- `test_collapsed_body_releases_payload_without_losing_override` — collapse,
  unload, and reopen reasoning/tool content with the same user choice.
- `test_large_error_retains_evidence_and_complete_source` — ERR views retain
  required stderr/recovery rows while unloaded source remains exportable.

## OH-B3 — Preserve anchors and scroll extent during loading

### Problem

`output_panel.py:689–695` restores a fraction of virtual height after resize.
That fraction points to different content when unloaded ranges change height.
`watch_scroll_y()` can also treat a temporary reduced height as the live edge.

### Fix

Add `transcript/anchor.py` with a logical reading anchor:
`(entry_id, source_position_or_segment_key, visual_subrow, viewport_row)`.
A source position is `(source_id, source_byte_offset)`, using Spec A's UTF-8 byte
offsets. For source-free entries, use the segment key. Never infer source identity
from an offset or from the current stream/final-result selection. Spec C's
navigation must preserve this source identity when delegating to B's loader.
Resolve a source offset after
wrapping changes. Record the first visible readable position before a window,
revision, density, or geometry transaction; restore it after layout settles.

Use nonfocusable top/bottom range spacers and, when required, intra-entry
spacers for unloaded body ranges. Each spacer owns an archive sequence/source
range, an aggregate height, and loading/error state. Do not create one widget
per unloaded entry. Keep permanent chrome and the live suffix in existing order.

Keep measured heights for bounded index pages. Key height measurements by entry
revision, width, theme/layout generation, user override, and resolved density.
Store page aggregates in the archive as regenerable geometry hints. Unknown
heights use a positive logical-row estimate from projections, adjusted for
available width. Refine loaded page estimates without moving the reading anchor.
Do not load the full session to obtain exact scrollbar geometry. Estimated
scrollbar positions are permitted; content identity and reading stability are not.

When the user drags into an estimated range, seek its index page, load the
target entry, and replace the estimate after layout. Keep the loading placeholder
at the requested location until the target appears. A spacer read failure
retains the range and shows `History unavailable · Retry`; it must not collapse
the range to zero height or report start of history.

Guard controller-authored scroll changes. Preserve PINNED, ANCHORED, or JUMPED
through reconciliation. Only user arrival at the real archived live edge can
reattach following. In PINNED state, append/layout transactions anchor the real
tail. In ANCHORED state, appended content increments the existing pending badge
without scrolling. JUMPED uses the same stable content anchor.

If a revision removes the anchor's range but keeps that source in display,
choose its nearest surviving byte offset within the same source. If a revision
replaces or hides the anchored source, place the same entry's visible header at
the recorded viewport row, clamped to available scroll extent. Do not transfer
the offset to another source. If an entry is explicitly deleted, choose its next surviving
entry, or previous when no next entry exists. Announce the deletion once.
For a source-free anchor, preserve its segment key when that key survives and
has a visible row in the selected revision. If a correction replaces/removes
the key, or collapse/density hides its row, place the same entry's visible header
at the recorded viewport row, clamped to available scroll extent.
If collapse or density hides the anchored source range, place the same entry's
visible header at the recorded viewport row, clamped to available scroll extent.
Preserve the user's collapse override; anchor restoration must not reopen a body.
Normal unloading never deletes an entry or changes its logical identity.

### Behavior table

| Change | Anchor result |
| --- | --- |
| Prepend/remove loaded pages | Same source position and screen row. |
| Resize or theme change | Same source position; wrap/subrow recalculated. |
| Stream while reading history | Same history position; pending badge increases. |
| Return to actual live edge | PINNED resumes once; no spacer-induced transition. |
| Read fails | Range and anchor remain; Retry stays available. |
| Source revision | Nearest surviving position in the same source; header when that source leaves display. |

### Tests (6)

- `test_page_replacement_preserves_reading_position` — repeated prepend,
  unload, and restore keep the logical anchor at the same screen row.
- `test_resize_rewrap_preserves_source_anchor` — narrow/widen a wrapped entry
  and assert source identity instead of fractional-height identity.
  Hide the anchored range through collapse and density changes; assert the
  same entry's header becomes the anchor without reopening the body. Replace
  a stream source with a final-result source containing the same byte offset;
  assert header fallback instead of anchoring unrelated final-result content.
  For source-free entries, assert a surviving visible key keeps its anchor;
  removed/replaced keys and collapse/density-hidden rows fall back to the same
  entry's header at the clamped viewport row.
- `test_history_reading_survives_live_append` — append while ANCHORED and
  assert unchanged source position, state, and correct pending badge.
- `test_spacer_changes_cannot_attach_live_following` — alter estimated heights
  and assert PINNED resumes only at the actual live edge.
- `test_estimated_seek_loads_target_without_whole_session_read` — drag into a
  cold range and assert bounded index reads and stable target placement.
- `test_read_failure_preserves_range_for_retry` — fail then retry a spacer
  read and assert retained geometry, cursor, and content position.

## OH-B4 — Release widget references while preserving live control

### Problem

`services/tools.py:1811` archives views with strong `block` and `panel` references.
`tool_panel/_core.py:383–408` unregisters watchers but does not clear service
references. `BashOutputBlock.on_unmount()` can kill a running process.

### Fix

Add one `TranscriptService.detach_view(entry_id)` operation. It executes only
after source/projection acknowledgement and an eligibility check. Before DOM
removal, tear down render engines, stop widget-owned timers/workers, unregister
axis and feedback subscribers, release inline terminal-image placements, and
remove browse/context-menu widget references. Then remove the widget and clear
its historical service references. Reuse existing teardown methods; add no
parallel lifecycle registry.

After unload, a historical `ToolCallViewState` has `block=None` and `panel=None`.
Replace large args, result, and retry payload references in historical caches
with archive entry/source references. Keep runtime `live_by_id` semantics intact.
History queries can create bounded passive records from the archive. The existing
256-ID and ten-attempt caches remain caches, not deletion of archive content.
Retry chains must use durable entry links once their predecessor is detached.

Pin lightweight shells for nonterminal tools, pending approval/retry, active
bash processes, focused widgets, active selection endpoints, and open modal
targets. Pin the live insertion boundary. Pinning a shell does not pin its full
body; old sealed segments can still unload. A focused archived body keeps only
its viewport and necessary context. A selection spanning cold content uses
logical source endpoints, not pinned intermediate widgets.

Never unload a running `BashOutputBlock` shell. Body unloading must not call
its `on_unmount` or `BashService.kill()`. Historical bash replay remains passive.
Viewport changes must never cancel tool work, approve input, mutate a plan, or
clear an approval. User cancellation retains the existing explicit path.

Reserve capacity before creating mandatory shells or retaining UI content.
If the next action or projection cannot fit a hard bound, unload optional bodies
first. If that cannot free capacity, gate new content-producing actions before
starting their producer or creating their shell. Show `Output capacity reached`
and offer Stop for active producers. Preserve existing focus and approval targets.
Permanent chrome and one fixed capacity-status control are outside history
accounting. Reservations, retained objects, and replacement subtrees must remain
within bounds at every step, not only after reconciliation.

For already active producers, pause UI projection consumption at the last
accepted display cursor before the next segment exceeds capacity. Continue
source capture and bounded archive projection generation without retaining
unmounted display copies. If archive admission also fills, apply Spec A's
interruptible producer backpressure. Do not cancel work or kill bash for capacity
alone. Already admitted sources remain archived. Keep one coalesced pending
notification per capture. When pins or bodies release enough capacity, resume
from the cursor without duplicate display ranges. If a requested visible range
cannot fit, retain the current anchor and show the capacity control; do not
replace mandatory content or silently exceed the bound.

### Behavior table

| Candidate | Unload permission |
| --- | --- |
| Sealed acknowledged offscreen segment | Yes, after teardown and reference release. |
| Unacknowledged segment | No; Spec A owns write-pressure recovery. |
| Running tool/bash shell | No; sealed body segments can unload. |
| Focus/modal/approval target | Keep its shell and required visible content. |
| Detached historical attempt | Keep archive links; release widgets and payload copies. |
| Pin pressure exceeds capacity | Stop new admissions; expose capacity state. |

### Tests (6)

- `test_unload_releases_historical_widget_references` — use weak references
  and explicit garbage collection to verify detached subtrees become collectible.
- `test_unload_stops_widget_work_without_canceling_tools` — timer/worker and
  subscriber spies show teardown, with zero tool cancellation or plan changes.
- `test_active_bash_body_unload_cannot_kill_process` — unload body segments
  while retaining the running shell and assert zero process-control calls.
- `test_pins_preserve_focus_approval_and_retry` — reconcile pressured windows
  and assert target identity and pending interaction state remain intact.
- `test_retry_chain_does_not_retain_detached_payloads` — many attempts keep
  durable predecessor links without widget or large payload chains.
- `test_capacity_failure_preserves_admitted_content` — exhaust mandatory pins
  and assert blocked new admissions, visible status, and intact archived sources.
  Fill the unreserved resident capacity while the writer queue still has space.
  Cross the display bound with an already active producer and no new action;
  assert reserved workspace permits bounded projection generation, paused
  display consumption, bounded capture/backpressure, preserved pins,
  and exactly-once catch-up after capacity is released.

## OH-B5 — Verify memory and responsiveness with reproducible workloads

### Problem

Existing eviction tests prove counts, not retained bytes or scroll responsiveness.
The preceding analysis did not measure memory or latency. Numeric defaults must
not become unsupported claims about long-session behavior.

### Fix

Add deterministic policy/accounting tests and an opt-in performance scenario.
Put benchmark helpers in the new test files, not production diagnostics.
Use generated synthetic data and temporary databases. Do not add a framework.
Use monotonic timings and the existing `perf.measure` owner for production spans.

`tests/tui/test_transcript_resources.py` owns one deterministic fixture builder.
Use no random content or external services. Generate these four workloads:

| Workload | Construction |
| --- | --- |
| Mixed session | 10,000 turns. Each turn has a 256-byte ASCII user source, a 4,096-byte ASCII assistant source, and a 2,048-byte ASCII tool result. Every tenth turn adds 1,024 bytes of reasoning. Tool attempts cycle DONE, ERR, CANCEL by turn index modulo three. ERR uses 256 bytes of the result as stderr evidence. |
| Large tool | One tool attempt with a 32 MiB ASCII final result and recorded TEXT KIND. |
| Large assistant | One 32 MiB UTF-8 source: an opening fence consisting of three U+0060 characters, ASCII `text`, and one LF character (U+000A), followed by repeated units of `界`, one TAB character (U+0009), and `🙂`. Each sequence encodes to eight UTF-8 bytes. Add ASCII padding to reach the exact size. No closing fence or additional newline. |
| Active bash | A controlled synthetic producer emits 100 ASCII lines of 4,096 bytes each, including the newline, while the mixed session is browsed. Use the fixture-owned emission schedule below, not wall-clock emission timing. |

Repeat ASCII labels and truncate to the stated encoded size. The fixture builder
owns those sizes and generation rules; other tests import the builder. Release
producer-owned input after admission before retained-memory measurement. Record
fixture identity and parameters with results.

Run each workload in `paged` and `windowed` modes at 80×24 and 160×48. For each
combination, perform two cycles of 100 window movements, alternating earlier
and later between two disjoint archive ranges. For single-entry workloads, use
disjoint segment ranges inside that entry. Warm both target ranges before the
warm run. The fixture builder defines the earlier target as turn 100's user
entry at source byte zero, and the later target as turn 9,900's user entry at
source byte zero, for mixed-session and active-bash workloads. For large-tool
and large-assistant workloads, use source byte zero and the last complete UTF-8
boundary at or before byte 16,777,216 within the one entry. Resolve these source
locators to projection segments without full-prefix reads. Use these same targets
at both terminal sizes and in warm and cold cases. Start at the earlier target;
movement 1 goes to the later target, then alternate. Record resolved entry IDs,
source offsets, and initial anchors with results.
For the cold run, release target descriptors, bodies, and height-cache
pages before each movement; OS/database caches need not be cold. Drive paged
controls in `paged` mode and user scroll events in `windowed` mode.

For active bash, create a fresh nonterminal producer for each warm/cold case.
Number movements from 1 through 200 across both cycles. After each even-numbered
movement has reached its timing endpoint, release the producer barrier and emit
one line. Await source admission and the resulting settled UI transaction before
the next movement. Keep the producer nonterminal through movement 200; emit
line 100 after that endpoint, then complete. The fixture builder owns this
schedule. Include emitted content in settled resource checks without adding
producer waits to movement latency.

Take 100 samples per metric, workload, mode, and terminal size in each cycle.
Start warm timing when the movement event enters the controller; end after the
first painted frame at the resolved target anchor. Start cold timing at that
same event; end after the first painted frame containing readable target content.
A loading placeholder does not end cold timing. Record all samples and compute
p95 using the nearest-rank method separately for each combination and cycle.
Assert resource accounting after each settled transaction, including decoded
worker results and caches. Record queue bytes separately from resident bytes.

The loaded historical widget count and payload accounting must never exceed
their policy bounds. Resident Python allocations, measured with `tracemalloc`,
must plateau: after both cycles and garbage collection, retained UI allocations
must grow by no more than 5% of the resident payload budget plus 1 MiB from the
end of the first cycle. Report process RSS separately; allocator behavior makes
RSS unsuitable as the sole pass/fail check. Exclude known upstream-owned data
only by documented ownership, not by subtracting unexplained growth.

At both terminal sizes, UI reconciliation must yield within
`reconcile_slice_ms` between bounded operations. Do not count archive IO time as UI work. On the recorded
local benchmark environment, warm scroll-to-frame latency must have p95 at most
350 ms; cold page-to-readable-content latency must have p95 at most 1,300 ms.
The local targets are owned by `WARM_NAVIGATION_P95_MS` and
`COLD_NAVIGATION_P95_MS` in `transcript/policy.py`. The user approved calibration
from the full measured matrix on 2026-10-09. The first complete matrix measures
maximum p95 values of 262.4 ms warm and 1,011.8 ms cold. The new targets add
25 percent headroom and round upward to 50 ms. These targets are pre-alpha regression guards, not UX goals. When the
transcript reaches a stable state, replace them with UX-derived targets (for
example, 1,000 ms cold, the response-time limit for uninterrupted flow of
thought); the user decided this on 2026-10-19. The original 50/250 ms proposals
miss 26 of 32 cases. All 32 memory plateau checks pass. Final-code verification
remains required.
Record hardware, Python/Textual versions, mode, revision, and all measurements.
Keep these timing checks opt-in so shared-runner speed does not create flakes.
A missed local target blocks the final default change and requires a recorded
cause or a reviewed budget change; no silent threshold increase is allowed.

### Behavior table

| Check | Success criterion |
| --- | --- |
| Settled resource accounting | Widget, payload, queue, and metadata bounds hold. |
| Repeated browse cycles | Retained UI allocations meet the defined plateau bound. |
| Warm history scrolling | Local p95 scroll-to-frame target holds. |
| Cold history read | Local p95 page-to-readable-content target holds. |
| Skipped or failed performance check | Automatic default rollout remains blocked. |

Parameterize the opt-in workload test by workload, mode, terminal size, and
warm/cold preparation. Mark each case `slow` and set its timeout to 600 seconds.
Run the two cycles within each case; do not give the entire matrix one timeout.
Keep deterministic policy tests within the project's normal test timeout. Record
the benchmark command and all skipped checks instead of retrying whole suites.

### Tests (5)

- `test_policy_validation_prevents_unbounded_configuration` — invalid integers,
  booleans, invalid mode names, one-byte chunks, and limits too small for
  serialized envelopes resolve to the complete default policy. Assert a
  four-byte code point makes progress under each accepted policy.
- `test_resource_accounting_includes_caches_and_worker_results` — populate
  each owner and assert eviction responds to the combined retained byte count.
  Include loaded-window search snapshots and matching copies; assert the scope
  label, capacity rejection, and release on close/session change.
- `test_long_history_metadata_remains_paged` — load 10,000 turns and assert
  descriptor/height-index residency stays within the metadata cache bound.
- `test_repeated_history_reads_reach_memory_plateau` — run both browse cycles
  and verify the retained-allocation criterion and collectible old subtrees.
- `test_history_workloads_meet_local_latency_targets` — opt-in benchmark
  records all workload results and asserts the defined timing targets.

## Implementation order

Implement only after this spec is APPROVED and Spec A is IMPLEMENTED.

1. Implement OH-B2 source-backed segments and bounded live parser state.
2. Implement OH-B4 detach eligibility, pins, and reference release.
3. Implement OH-B3 logical anchors, spacers, and paged geometry hints.
4. Implement OH-B1 reconciliation in paged mode, then windowed mode.
5. Implement OH-B5 accounting and performance acceptance.
6. Keep automatic loading opt-in until Spec C is IMPLEMENTED.

## Verification and rollback

No implementation or new tests run during drafting. For implementation, use
the project baseline/verification workflow and targeted owner test mapping.
Include existing output-panel, browse, resize, mount-order, streaming, and
`test_invariants.py` checks for affected owners. Run new test files through
`scripts/run_tests.sh`; never run the entire `tests/tui/` directory.

The test layout has six window tests, six large-body tests, six anchor tests,
six lifecycle tests, and five resource/performance tests: 29 total. Report the
opt-in benchmark as skipped unless it runs; default rollout requires its pass.

Rollback sets mode to `paged` or `legacy` on the next app start. Preserve archive
records and revisions. Do not remove storage or rewrite model conversation
history. Mark this spec IMPLEMENTED only after content, anchor, resource, and
local performance checks pass. Update TUI skill/reference files after verified
implementation, and flag concept drift without silently editing the concept.
