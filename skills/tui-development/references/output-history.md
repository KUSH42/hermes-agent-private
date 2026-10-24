# Durable output history

The 2026-10-20 session-rendering implementation passes synthetic acceptance:
562 owner tests and all four terminal settings, with zero skips.
Its [handover](../../../specs/2026-10-20-session-rendering-implementation-handover.md)
records source hashes, working-tree boundaries, and unverified scopes.
Reasoning copy resolves
selected revision references and a frozen source extent; the recovery cursor
cannot establish root ownership. Region retirement removes charges by identity.
Resource wrappers must set nice with `renice -n 15 -p $$`; `nice -n 15` adds
to the caller's value and fails the runner's limit check.

Equal reasoning entry IDs in inherited and owned sessions need distinct
resident keys. `TranscriptWindowController.entry_key` owns those keys;
`LogicalAnchor.source_session_id` preserves the selected session through a
seek or reading-position restore. `TranscriptStore.navigation_page` replaces
only the selected source session's descriptor. Override admission and failure
rollback use a source-qualified lookup. Code-first root toggles use the
region's root choice and retain focus on its surviving header control.
Focused reveal addresses the same resident key. A collapsed target focuses
its region copy control. Body spacers carry resident keys, while storage
cursors retain raw entry IDs and the selected source descriptor. Preserve a
loaded range across unchanged reconciliation before consulting an older
reading anchor.

The output-history series separates the UI archive from model conversation
history. Spec A owns capture and passive paging. Specs B and C own viewport
bounds and session rollout. The archive display is the only mode; `display.output_history.mode` was removed
(`transcript/policy.py`, 6fba54c3290).

## Reasoning frame probes

`TranscriptStore.for_session` creates a new facade. Patch the class method
when observing reasoning-body reads, and filter by database, source session,
entry, and revision. An owned `LogicalAnchor` omits `source_session_id`; use
the viewing store's session for that case. Keep the hook active through
`settle` so the final projection and reconciliation finish before assertions.

SR-1 in the session-rendering regions spec owns the shared reasoning panel.
Select the panel through `window.reasoning.regions`. Its `HistoricalEntry`
bodies are siblings, including the root body. The region owns the shared
controls and focus pin. Compare fixed live siblings after excluding both
`HistoricalEntry` and `ReasoningRegion`, since passive replacements change
identity. Keep child, charge, per-paint row, and live-tool placement assertions.

## Explicit fallback observation

Observe `ArchiveParser._enter_plain_fallback` before it resets grammar state;
delegate to the original method. Record `_continuation_size()` and the bound
from `parser.policy`, without copying the policy value into the diagnostic.
Check stored segment continuation markers and displayed notices separately.
An oversized positive control must prove that the observer detects fallback.
Ordinary formatted input must preserve bold paint and Python syntax colors.

Await stream ingress and projection barriers before reading `_reasoning_source`
or `_assistant_source`. Forwarded app calls can return before capture runs.
`Page.status` uses the `Page` default on success; store preparation uses
`ready`. Use `has_more` to decide whether archive paging continues.

Use `TranscriptService.reveal(ArchiveLocator(...))` before inspecting each
body. A virtualized archive does not keep every earlier code body mounted.
Compare immutable descriptors, revisions, metadata, segments, and source
across resume. Exclude the descriptor's `capture_state`: shutdown changes
the capture from open to complete without changing stored projections.
See the [fallback diagnostic](../../../specs/session-presentation-verification/integration/fallback_probe.py).

## Storage and capture

`SessionDB` owns every archive query and transaction. `TranscriptStore` is the
UI adapter; widgets must not access the database connection. `append_batch`
uses capture-local operation sequences and idempotent receipts. Conflicting
retries raise an integrity error. Session deletion cascades; model-context
replacement preserves archive rows.

`TranscriptPolicy` owns the limits; `HistoryPolicy` remains an alias.
`read_source` counts encoded bytes,
requires a UTF-8 boundary, and returns `insufficient-limit` without advancing
when the next code point cannot fit. Descriptor and segment pages count complete
serialized records. Segment cursors include entry and revision identity.

`TranscriptService` uses one ordered writer. Its admission worker can wait on
byte capacity. Network readers submit through `StreamIngress` without waiting
for that worker or the UI. Control producers retain explicit admission barriers.
Startup preflight uses the CLI session metadata owner without a model call.

Large revisions use `stage_revision`, `stage_segment`, and `publish_revision`.
Only publication advances the selected revision. Stage operations preserve
immutable source and segment bytes; unchanged segments reuse their references.
Explicit historical reads cannot select unpublished revisions.

`TranscriptService.project` groups a one-slice projection's existing stage,
segment, and publication records into one writer operation when its complete
envelope fits `writer_batch_bytes`. Look ahead through the bounded
`projection_slices` iterator; do not copy its text or row rules. Check the
envelope and submit under the writer condition. Keep separate operations for
multiple slices and oversized combined envelopes. The final receipt still
owns the revision and projected cursor. The existing workspace bounds the
lookahead and candidate records; no full-body buffer or new cache is needed.

Tests must cover a single receipt with exact source bytes, multiple bounded
stages, metadata that prevents grouping, and blocked producer notifications.
Native comparisons must retain both the setup deadline and complete-source
checks. Reduced transaction count does not explain historical setup failures.

`ArchiveParser` shares `ResponseFlowEngine` decisions with passive destinations.
It captures accepted append and correction operations. Code destinations never
mount widgets or start timers. Source bytes precede the display queue.
Argument, stream, final-result, and stderr sources have separate identities.
Runtime attempt validation precedes archive capture.

## Replay and lifecycle

`HistoricalEntry` constructs passive header/body widgets. Historical bash must
never use `BashOutputBlock`. Prior-capture tools stay outside live indexes and plan
transitions. A requested same-capture failed attempt can restore its existing
runtime retry owner with archived arguments; arbitrary historical replay stays passive. Persist semantic roles, links, and continuation metadata instead
of resolved colors or widget objects.

`ManualHistoryReader` reads preceding boundary segments before earlier entries.
Captured live widgets expose `_history_entries`; historical slices also expose
`_history_keys`. Compare the selected boundary revision after each asynchronous
read. Preserve the anchor when prepending before the earliest content container.
The live suffix remains last.

Open captures become interrupted on the next open. `RecoveryReader` exposes
committed unprojected display bytes with an incomplete-display label. Sources
selected for arguments or superseded stream copy do not become final recovery
bodies. Shutdown stops admission and producers, drains passive parser tails,
and commits the closing barrier on the archive worker.

## Test patterns

Use temporary `SessionDB` instances and synthetic content. Use Textual pilots
for input responsiveness, passive replay, and scrolling. Stall the writer until
the byte bound blocks admission; a small chunk count does not prove pressure.
Delay a revision-one page, publish a correction, update the mounted revision,
then release the page. Assert that the obsolete page does not mount or advance.

Log tests must also check traceback source lines. Replacing only the exception
message can still expose content from a source-code literal. The archive logging
filter keeps frame paths, line numbers, function names, and exception classes.
It omits messages and source-code lines.

## Admission and projection barriers

Freeze each admitted operation before writing or hashing receipts. Producers can
mutate their metadata after admission. Retrying a mutable operation can produce
a conflicting receipt even when the producer sends no new output.

CLI user echo must pass `submitted_text` and ordered `attachments`. The visible
preview can contain fewer characters than the accepted submission. Tool sources
preserve callback bytes; their display projections add the line boundaries that
the live line renderer applies.

Do not unload a captured widget until source projection cursors cover admitted
display bytes and publication receipts acknowledge the projections. Raw source
receipts alone are insufficient. Turn completion waits for durable display
cursors before clearing turn identity. Shutdown acknowledges an explicit empty
operation as its closing barrier. A deadline leaves an interrupted capture and
bounded recovery content.

## Resident resources

`ResidentLedger` owns decoded payload, widget, and metadata reservations.
Reserve before a worker read or widget factory. Transfer read reservations to
mounted bodies. A canceled thread keeps its reservation until the thread
acknowledges completion. The projection workspace stays reserved while sources
are active or draining, including intervals when its buffers are empty.

`TranscriptWindowController` owns active views and a bounded mounted cache.
Cached views keep their reservations. Source identity and UTF-8 offsets define
anchors; screen rows are derived from current wrapping. Explicit navigation
checks the selected archive revision before using a cached view.

Textual's `StylesCache.get_inner_outer` cache retains cache instances after
widget removal. Their rendered strips can retain large bodies. Clear each
departing descendant's `_styles_cache` before removal. The retained-allocation
benchmark exposed growth that widget weak-reference tests did not detect.

Large blank spacers and body segments must override `render_line`. A `Static`
can allocate rendered rows for its complete height. `HistoricalSegment` paints
one requested row and holds a bounded, charged row cache. Apply `rich_style` to
strips; Textual's terminal filters require segment styles.

Full renderer bodies need separate payload and descendant reservations. JSON
indentation can exceed the raw payload size. Measure JSON expansion with the
same encoder options before allocating the complete pretty string. Generation
previews keep a bounded prefix; complete arguments remain in an archive source.

Archive copy requests freeze revisions, endpoints, selection, and session
generation. Search covers loaded user text and assistant prose until Spec C.
Both operations reserve complete intermediate copies and release reservations
on cancellation, failure, and session change.

## Performance checks

Callback probes around `asyncio.Handle._run` execute outside the callback's
Textual context. Save the app when attaching the screen observer, then read
batch depth from that saved app. Record each timer's pause/resume state and
the sleep handle's `_when` alongside `Timer._tick(next_timer=...)`. A paused
timer can retain an old deadline; its tick lateness alone does not measure
event-loop blocking. Retaining dictionaries for every callback builds an
observer heap that changes collection costs. Use bounded scalar storage
before treating callback and collection traces as causal runtime evidence.

The range diagnostic's `scalar_trace.py` owns fixed row schemas and capacities.
It stores numeric slots in untracked bytearrays and bounds label count and
length. Decode rows only after measurement and observer teardown. Record every
buffer's capacity, retained rows, byte size, and overflow counters. Overflow
rejects completeness even when the scenario passes. `verify_scalar_trace.py`
checks exact nested values, nulls, booleans, bounded object retention, and
overflow rejection without mounting Textual. Record coroutine leaf, line, and
depth instead of frame chains; this drops full-stack attribution. Fixed
retention does not remove execution overhead or establish acceptance timing.

The opt-in workload matrix uses real page-control and scroll events, two cycles
of 100 movements, and painted-frame completion. Fixtures include 10,000 turns,
32 MiB tool and assistant bodies, and active bash output. Keep fixture creation
outside allocation tracing. Record all retained allocation sites after each
cycle; do not subtract unexplained growth.

Set `HERMES_HISTORY_BENCHMARK=1` and `HERMES_TEST_TIMEOUT_SECONDS=600` for these
checks. The shared test fixture installs a separate timeout, so a pytest timeout
marker alone does not extend the deadline. Use `-n 0` for local latency evidence.
Keep machine, Python, Textual, revision, and dirty-tree state with the samples.

## Source maps and pressure

`SOURCE_BYTE_MAP` in `transcript/policy.py` names bounded projection-to-source
runs. Each run stores projection start, projection end, and raw source start
as UTF-8 byte offsets. `source_offset_at` owns projection-to-source lookup.
Markup removal can preserve exact offsets. If a transform cannot preserve an
exact map within the metadata limit, the parser emits an explicit raw-text
fallback. Unequal legacy spans without maps anchor to the same entry header.

Metadata-only revisions must inherit `ui_ranges` as well as segments. Otherwise
collapse and expand can remove the source identity used by anchors and copy.
Cached views must validate the latest revision before restoration. A collapsed
revision releases cached body reservations without reading the archived body.

Source admission waits on producer threads when mandatory projection workspace
cannot fit. One coalesced UI task releases optional distant views. The wait must
preserve the running tool. Explicit Stop remains the process control owner.
Committed window projections wake display without decoding the source again.

## Startup imports

The configuration loader imports transcript policy before the application.
Keep the `HermesApp` package export lazy. Keep service exports lazy because
`io_boundary` imports `_thread_utils`, while tool services import boundary
helpers. Eager package imports create cycles in both startup orders. Follow
`widgets.__getattr__`: resolve public names and cache the resolved object.
Verify startup in a fresh subprocess; TUI test collection can mask import
cycles by loading the application first.

A source cursor can point at removed grammar, such as an opening code fence.
An exact source-range cache check then misses a valid warmed page. Use the
canonical segment locator for the nearest surviving source position before
rereading. Keep the same source and revision. Anchor restoration can borrow
`HistoricalSegment._rows` through `resolve_anchor(row_index=...)`; the pure
fallback computes one row index per segment.

## Completion classification

`agent/tool_result_classification.py` owns failure classification for newly
accepted completions. The CLI forwards the boolean; the rendering service
records phase and outcome without reclassification. Terminal summaries retain
the root exit code. Replay uses the recorded selected revision and remains
passive, including older results with false error outcomes.

For capture regression tests, drive `HermesCLI._on_tool_complete_body` into
the real rendering and transcript services. Mock visual close methods, not
archive metadata. Await `TranscriptService._ui_tail` before draining the writer.
To test restart, reopen `SessionDB` and create a new `TranscriptService`; the
`make_capture` helper seeds a fixed capture ID and must not run twice on one DB.

## Navigation, snapshots, and session transitions

`ArchiveLocator` includes source session, entry, source offset, and selected
revision. `TranscriptService.reveal()` rejects stale sessions and superseded
requests. Plan callers await cold archive targets without moving composer focus.
Browse anchors hold weak widget references; bounded SQL queries own traversal
and minimap aggregates. Detail reads one projection page and releases charges.

`CopySnapshot` freezes cutoff, revisions, selections, and source endpoints.
`snapshot_plan` pages descriptors lazily; `snapshot_text` streams bounded reads.
Use `aclosing` around both generators. Cancellation waits for worker completion
before releasing reservations. Export validates a path before reads, confirms
existing files, streams to a sibling temporary file, and checks destination
identity before replacement. The native dialog owns Retry and Cancel.

Session owners call `prepare_session_transition` before mutation and deliver a
`SessionTransitionSuccess` after commit. Compression preflight waits on admitted
archive work, not the active turn. `SessionDB.transcript_compression_split` owns
atomic child creation, cutoff link, and parent ending. Compression ancestry is
lazy and cutoff-bound; branches start independent output capture. Missing or
cyclic ancestors produce a boundary marker. Resume preserves committed prefixes
and interrupted markers. Generated recap stays outside archived entries.

Verification and current rollout evidence: [Output history C](../../../docs/output-history-c.md).

`transcript_view_extent` sums selected revisions’ stored logical rows. Entry count
remains separate; a cutoff ancestor’s later row edits cannot change spacer geometry.

`BrowseService.ARCHIVE_KINDS` owns browse type grouping. Pass its kinds to
`SessionDB.transcript_minimap`; the database must not keep a second type filter.

## Reader isolation and event-loop context

`StreamIngress` separates network readers, archive admission, and visual delivery.
`STREAM_CALLBACKS` owns reader callback routing. Other control callbacks preserve
intentional waits. `AIAgent._bind_stream_delivery` pins provider-thread ownership
before a request. Reader leases use weak thread keys and resident metadata charges.
A reader cannot acquire the replacement capture identity through a late callback.

Reserve detached payload and source workspace before acceptance. The admission
worker transfers source slots under workspace and ledger locks. Optional previews
use one slot per identity and adjacent delta joins. Omission reconstructs from final
arguments; the UI must not keep a second pre-mount accumulator. `submit_pipe`
retains local terminal backpressure.

`loop.call_soon_threadsafe` inherits the worker context. Enter `App._context()`
before Textual mounts or timers; scheduling on the loop alone is insufficient.
Fake hosts can use `nullcontext`. A closed turn still permits already accepted
visual completion. Admission rejects new content with that retired turn identity.

Worker capture preserves completion outcomes and parser-selection gates.
`tool_completion_metadata` owns execution metadata; visual delivery only adds KIND
and user overrides. Large bodies use archived sources. Bounded semantic inputs
preserve the existing classifier without retaining the full result in UI queues.

Session preflight drains accepted ingress before writer/publication barriers.
Legacy mode also waits for live consumption. Child reopens after binding; failed
binding stays gated. Copy snapshots keep action-time cutoffs. Shutdown shares
one deadline between ingress and archive workers.

Use held loops, blocked writers, temporary stores, and a real Textual pilot.
Set `_stream_ingress = None` explicitly on legacy `MagicMock` hosts; otherwise
attribute lookup creates a fake ingress. Test fixtures must attach
`app._svc_transcript` before constructing ingress. Keep all resource measurements
opt-in; stream isolation tests prove reader independence, not latency acceptance.

Sizing walks producer containers without copying them and stops at the limit.
Reject a payload above the handoff limit before detachment, even when the shared
ledger could hold the copy. Scalar sizes use the canonical JSON owner.

## Transcript panel integration

`TranscriptWindowController.host_for` owns mount placement. `turn_hosts` holds
weak live shell references; `cold_turns` holds charged passive shells.
`body_hosts` holds shells, because `ToolPanel._body_pane` does not exist at
binding time. `resolve_body` reads the attached body during reconciliation.
A body that has never composed waits for refresh. A detached composed body
falls back to its turn shell. Renderer suppression applies only to the
selected attached live body.

Prepare in-page reasoning roots before their child entries in both paging
directions. Use `entry_seq` for insertion inside shells and regions. A child
whose parent is outside the page shows `REASONING_CONTINUED` in its turn shell.
Collapse writes `user_collapse_override`; prior captures use page-bounded
`local_collapse`. Rebuild from the effective value and release child charges.
Recursive `_drop` tolerates entries removed earlier in an eviction snapshot.

`HistoricalTurn` owns its shell and header reservations. Empty-shell cleanup
runs in reconciliation's `finally`; synchronous `close` also releases charges.
A late live shell does not take views from an existing cold owner.
`projected_widget_count` owns all view counts, including unavailable markers.
Successful empty body reads must replace unavailable views.

`response_header` belongs to the first non-user entry of a turn.
`finalize_response_metrics` captures title, UTC creation time, and metrics on
the UI thread. `update_turn_header` stores bounded Unicode title text and
posts a generation-checked UI assignment. Stored titles bypass constructor
normalization, including empty titles and leading punctuation.

Drive integration tests through `producer_call_from_thread` and real
`HermesApp` producers. Await ingress admission, projection, UI admission, and
writer receipts before inspecting the tree. Same-session transitions abort;
test resume by switching away and back. Detach a non-user, non-tool entry to
remove a message shell; a user entry identifies its own live user panel.
Blank parser rows keep `None` keys so correction indexes remain aligned.

See [integration verification](../../../docs/transcript-panel-integration.md).

Reconciliation must repair keyed sibling order even when body revisions do not
change. `_entry_order` is the one key lookup for insertion and repair.
`_order_children` runs after header updates; it moves only inverted keyed
siblings. Live shells without a page identity wait for the next descriptor
refresh. Do not change the live producer's legacy mount path to repair an
archive ordering race.

## Paragraph spacing and recovery labels

`TranscriptWindowController._order_children` owns mounted prose adjacency.
The `HistoricalEntry.history-paragraph-gap` selector owns its one-row margin.
Compare turn, parent, and channel identities. Require nonempty, available,
expanded prose on both sides. Hidden siblings preserve adjacency. Displayed
controls, code, tools, media, and continued reasoning labels break adjacency.
The final nonempty root reasoning segment can precede its first nested prose
entry. Recalculate spacing after a cached seek, before restoring the anchor.
The cached seek skips reconciliation and otherwise retains its old margin.

`HISTORY_UNAVAILABLE_TEXT` in `transcript/resources.py` owns archive recovery
wording. Storage pause retains the separate `services/transcript.py::FAILURE_TEXT`.

Real tool HTML-copy tests use the current attempt token and drain ingress,
projection, UI, and writer work. Capture `app._svc_theme.copy_text_with_hint`.
Await the `history-copy` worker group and require one callback. Legacy mode
uses `app.theming.copy_text_with_hint` and live Rich content. Waiting for every
application worker includes long-lived workers and times out. Re-query archive
widgets after reveal because disposed views clear their descriptors and segments.

## Reader-following window (2026-10-13)

The window keeps the rows around the reader, not the newest page, when the
panel is not pinned. `_reader_page` owns the page choice. `_ranged` holds the
entries that the top and bottom ranges describe; a shell-bound user body
(`_shell_bound`) can stay mounted outside them. A forward page that
`load_page` clamps to the end (`_end_cursor`) applies the row budget newest
first, so "Load later output" always reaches the newest entry.

Test rules that follow from this:

- Do not assert `len(window.views) <= policy.page_entries`. Use
  `window._page_limit()`. The row budget, not the entry count, bounds a page.
- A fixture that needs an unloaded range must produce more rows than five
  viewports. `long_reasoning` uses `panel.size.height * 8` paragraphs in one
  producer call.
- A live `UserMessagePanel` unloads at four viewports. Keep fewer rows above
  the viewport when a test needs the live shell.
- After a user scroll, wait one refresh before reading `region`. A pending
  follow scroll makes the rows stale.
- Assert the on-screen row of a probe segment, not `scroll_y`. A pass that
  moves the window changes `scroll_y` and keeps the rows in place.
- `tests/tui/test_output_panel.py::test_queue_sentinel_flushes_live_line`
  fails alone at `2a9529195b5` and passes in some batch orders.

End-to-end checks: `~/.hermes/tui-e2e-harness/` runs the real `hermes` entry
point in tmux against a fake streaming server with a scratch `HERMES_HOME`.
A tree dump taken during a pass shows a transient layout; read `trace.log`.

## Raw assistant producer

When Textual has an active event loop, `HermesCLI._emit_stream_text` sends
filtered Markdown through `IOService.write_output` and returns before CLI
formatting. `_flush_stream` sends `IOService.flush_output` after reasoning
recovery. The existing ingress FIFO preserves source and tool boundaries.
The classic branch still owns CLI line buffering and speculative styling.

Archive headings use bold annotations on prose; tables use formatted prose
rows. Tests must compare semantic projections rather than inventing heading
or table entry kinds. Bind the ingress turn before checking that an
intermediate reset preserves generation mounts. Use bounded segment and
source reads for large-line assertions. See the
[order-3 evidence](../../../specs/order-3-verification/SUMMARY.md).


## Pinned geometry publication

`TranscriptWindowController._geometry_update` measures changed layout caches
inside its existing `App.batch_update()` scope for pinned and anchored panes.
The pinned path calls `OutputPanel._follow_pinned` with the generation captured
at scope entry. The shared follow owner checks attachment, startup hold, pinned
state, user-scroll activity, generation, and the true live edge. Reconciliation
validity and controller ownership remain the geometry owner's checks. Anchored
source compensation retains its existing owner.

A delay case can settle correctly alone while a matrix retains a pinned gap.
Use `test_pinned_geometry_growth_keeps_first_paint_at_live_edge` for a bounded,
deterministic geometry assertion. Keep per-paint code visibility and exact
source-byte checks in the four delay cases. Intent and invalid-request tests
must verify that automatic follow leaves the reader's position unchanged.


## Explicit live navigation and local geometry

`TranscriptService.return_to_live` sets pinned state and delegates navigation
ordering to `TranscriptWindowController.return_to_live_edge`. `_live_request`
prevents reader-page selection, same-revision reuse, and old-anchor retention
from keeping a historical segment page. The controller clears the flag after
reconciliation. Anchored fixture panels need no pinned generation attribute.

`HistoricalEntry.set_code_collapsed` measures the entry and its changed children
inside the controller geometry batch when attached. Child display changes must
invalidate ancestor caches before pinned follow measures the maximum.
`OutputPanel.on_resize` uses the same batch for density layout resolution.
Keep the rapid expansion regression free of extra settlement before resize.


## Resize tracing and terminal receipts

`tests/tui/test_transcript_frame_continuity.py::FrameRecorder` wraps the existing
resize, layout, anchor, navigation, source-map, compensation, and paint owners.
The recorder adds no timer or awaited runtime operation. One event sequence
links every paint to its preceding causal operations. Hooks restore their
original methods during recorder cleanup.

Use `expect_resize(size)` before delivering resize and await `resize_painted`.
The receipt requires the target app size and matching pane resize delivery.
An ordinary `painted` event can come from effects before resize is delivered.
Keep the every-paint marker assertions active while awaiting the receipt.

The first screen reflow can precede `OutputPanel.on_resize`; its clipped rows
and transient follow gap are not a completed archive geometry batch. Preserve
that interval and its event sequence. Eligible-row checks for TVF delay cases
use the measured live maximum. Anchored checks retain an exact source marker
and its row across size changes.

The terminal probe acknowledges anchored resize, pinned resize, and original
size restoration separately. Require the final source marker in tmux's actual
screen before capturing it. A fixed parent sleep captured an old clipped
screen at 80 columns while the child later reported correct geometry.
`specs/tvv-verification/visual_acceptance_report.py` checks raw or gzip evidence
and exits nonzero when current visual criteria fail. Historical cause and
provenance gaps remain separate from a passing current matrix.

## Query scaling

`agent/transcript_index.py::TranscriptIndex` supplies SessionDB's derived-order
queries and preparation transactions. `TranscriptStore.navigation_page` reads
page descriptors, mount boundaries, and extent with one receipt/generation token.
A stale token discards all candidates before mounting. A missing index returns
`preparing`; invalid ancestry returns `unavailable`. Fixed-cutoff copy queries
keep the historical query path.

`TranscriptWindowController.prepare_archive` runs persisted batches through the
existing cancellation-safe `_worker`. Each batch releases the database lock.
A cancelled read retains its resident reservation until its thread returns.
Preparation state must not appear as an empty successful page.

`TranscriptService.complete_session_transition` waits for the new reader's
initial task before reading archive extent off the UI thread. Reading extent
before reader activation can raise `ArchivePreparing` outside the binding
error handler and leave input gated. A new archive's appends maintain its
index; call `prepare(rebuild=True)` on a seeded archive to exercise bounded
resume preparation. Intermediate batch statuses name phases such as
`entries`; only `ready` and `unavailable` are terminal preparation statuses.

Revision geometry triggers account for inherited mappings, replacements, and
truncation without another full-revision geometry scan. A rebuild freezes a
local receipt and entry boundary; the first later journal event supplies the
previous selected revision. Cleanup retains events needed by the active epoch.
The THQ spec owns acceptance and rollout; these API notes do not claim either.

Successful explicit seeks record `_history_navigation_id` on the requested
body. `_pop_cached_view` ranks the bounded cache by that value: unrequested
overscan leaves first, then the oldest requested body. Both cache-capacity
eviction paths use this owner. Capacity-pressure release retains its separate
distance-based policy. No requested-target registry grows with navigation.
FIFO eviction let routine refills remove warm targets and force full seek
reconstruction. Preserve geometry measurement and source-anchor compensation;
cache priority addresses that miss without weakening the frame contract.

THQ-D14: `TranscriptWindowController.restore_anchor(follow=...)` owns the
pass-end pinned follow. Keep the service generation separate from that
follow generation; the reconciliation validity closure reads the former.
Finish yielding disposal and cold-header work before the final range,
order, focus, and restore block. An explicit layout updates `virtual_size`
and can request layout again. In the pinned restore, serve descendant
requests and call the panel's `_check_refresh()` before following;
`_serve_pending_layouts(panel)` walks descendants and excludes the panel.
The existing settle callback then drops requests the layout already served.

Use `test_regression_thq_d14_pass_end_reflows_once_and_preserves_viewport`
for the regression pattern: count `Compositor.reflow` and `reflow_visible`
from the first final `top.set_range` through the restore's `Event.set`
paint callback. Check spacer growth and the reading or live-edge guard
before asserting the counts. The pinned case binds production follow
methods to the small `WindowPanel` fixture. A mutation that removes only
immediate follow must fail the pinned guard while keeping the deferred
follow. The THQ-D14 evidence directory retains that diagnostic plugin.

## Persisted entry geometry hints

`GeometryProfile.from_panel` hashes content width, accessibility mode, active
skin name, and `GEOMETRY_FORMAT_VERSION` through `policy.canonical_json`.
Color theme and resolved density are not profile inputs. Structural layout
changes require a format-version bump. `GeometryHintKey.from_descriptor`
uses the selected source session, entry, revision, profile, and collapse value.

`SessionDB`, through `TranscriptIndex`, owns `ui_geometry_hints_v1`, bounded
reads, caps, and writes. `TranscriptStore.read_geometry_hints` returns typed
`GeometryHints`: valid pairs and corrupt keys within the supplied byte limit.
`_record_geometry_hints` records accepted results. Its caller must check read
identity and lifecycle before recording; the SPR-T4 caller is not implemented
at the SPR-T3 stopping point. The range continuation adds that caller and
replaces the earlier spacer estimates.

`TranscriptWindowController._measure_geometry` reads the final existing
layout after `restore_anchor`. It skips invalid passes, changed profiles,
revision 0, older displayed revisions, other source identities, and hidden
children. Region titles and controls outside entry views have no hint.
Geometry uses `metadata=0` payload charges in `height_reservations`.
Reserve a queue replacement before releasing the old charge. Queue serials
keep charged entries distinct. Close and `evict_caches` invalidate late
results; dequeued writes retain charges outside the map until their worker
returns through cancellation-safe `_worker`.
After `close()`, await the existing geometry writer before asserting a zero
ledger. A held transaction must retain its charge until it returns; an
immediate zero assertion contradicts that pending-worker contract.

Only successful writes and accepted reads set the bounded known-value map.
Equal measurements refresh its least-recently-used order. Fatal SQLite
database errors disable only hint writes on that `SessionDB` instance.
Integrity, operational, and non-SQLite errors drop a batch and keep writes
enabled. Every failed cache write leaves source admission independent.

Fixture details: update an inherited entry through its owning capture.
`SessionDB._init_schema` backfills revision-0 source selections on reopen;
reopen the seeded fixture before taking a full-table equality snapshot.
The geometry tests keep source, revisions, receipts, and selections in that
snapshot. A fixture that omits the backfill reports an unrelated source
change during its reopen check.

## Slot ranges and corrections

`GeometryTable` owns applied block sums and weighted position lookup.
`TranscriptWindowController.slot_table` retains the applied table while
`_slot_current` identifies incoming work. Replacement drops pending input
charges immediately; the pass-end swap releases old block charges. Cache
eviction swaps immediately and uses linear scrollbar mapping until pass end.

`_prepare_slot_blocks` reads descriptor pages, persisted hints, and distinct
root metadata. `ReasoningRegions.valid_root` owns the shared root rejection
rule. Preparation reads no body and evicts no optional view for capacity.
Read charges stay outside `height_reservations`; pending and block charges
stay inside it. A refused stale read cannot change an applied range between
paint checkpoints. A held block retains its values and charge until a
stale-marking input permits preparation again.

The real scrollbar's `grabbed` reactive defers inputs through native drag
release. Pass-end application shares existing anchor restoration and follow
guards. `_measure_geometry` feeds both persisted hints and eligible block
inputs; an unprepared block receives only the persisted write.

A full pass that starts pinned has no reading anchor. If the user unpins
while a store read waits, capture the displayed anchor and current user-row
counter before applying pending estimates. Otherwise the new spacer height
moves the reader without source compensation. The ordinary restore owner
still handles later user deltas.

TG-1 excludes unpublished revision-0 entries from hint keys. Preparation
keeps those slots without stored inputs, so TG-2's sampled average applies
until publication. Foreground collapse comparison also skips those keys.

`_reconcile_slot_inputs` retains the selected page and request. A slot
correction must not run page selection: an extra full pass can refill the
tail or undo an explicit return to live. `_slot_only` merges correction
requests while a normal request takes priority. `GeometryTable.latest_input`
compares the last pending value for one slot or root; comparing any earlier
matching value loses a rapid reversal. Optional reads also check the
service generation before recording a result.

`_slot_published_serial` gates preparation after the table's first paint.
Cold eviction can leave old views attached while a worker returns. Their
presence does not publish a replacement table. A pass can mark only its own
captured table and geometry epoch as painted; an old pass cannot qualify a
table created during its restoration.

`_slot_after_reconcile` starts preparation after the foreground task ends.
Starting inside a pass can compete with later passes already queued in that
task. `_start_slot_worker` therefore requires that task to be absent or done,
as well as the table's matching publication serial.

Textual 8.2.8 `Static.update` requests layout even for unchanged content.
`RangeSpacer.set_range` compares its current content before updating it.
The comparison must use actual content, because preparation and failure
paths can set a status message without changing `RangeSpacer.failed`.

Detached tests supply `_vertical_scrollbar` before applying inputs. The lazy
property starts a widget and needs an active app. Native and headless resize
checks wait for delivered paint before asserting a changed width profile.
Real resume opens a capture and writes an empty receipt; compare source and
revision records separately when testing source equality across that path.

## Failure-only writer observation

`specs/session-presentation-verification/integration/writer_observer.py`
owns `observe_writer_failures(path)` and the controlled `--self-check`.
The range PTY probe enables it with `OUTPUT 160x48-1 --observe-writer`.
The flag reaches the re-executed native child; ordinary probes use no patch.
The observer restores `ArchiveWriter.drain` when its context exits.

Keep the writer's default reentrant condition locked across the original
drain return and state capture. `Condition.wait()` releases all recursion
levels, so the nested call still lets the writer advance. Reacquiring the
condition after a false return creates an observation race. A false return
requires pending work; the failure flag alone does not fail an empty drain.
The writer removes committed work before future callbacks and `on_commit`,
so a later queued operation can wait behind a callback without a storage
failure. A deadline created before `asyncio.to_thread` includes dispatch
delay; record the budget at observer entry.

Capture only counters, flags, lock state, and redacted stack locations.
Write after releasing the condition. Stack samples are sequential, and
database-lock state cannot identify its owner. Successful drains write no
artifact. Controlled checks cover success, held and failed writes, held
callbacks, expired entry deadlines, and database-lock contention.
An observed native run supplies diagnostic evidence, not timing acceptance.
For SPR-T6-I6, both prior isolated repeats and the one approved observed
repetition are used. Further native work requires user direction under
WR-009. The observed failure captures a live writer in SQLite commit and a
navigation reader waiting for the database lock. An unexpired entry budget
and a false failure flag distinguish this boundary from dispatch expiry
or a latched writer failure. One sample cannot measure individual or
cumulative commit latency, or attribute disk and scheduling cost. See the
[observed report](../../../specs/session-presentation-verification/integration/SUMMARY.md#observed-writer-timeout-2026-10-22)
and the historical
[preparation report](../../../specs/session-presentation-verification/integration/SUMMARY.md#writer-observer-preparation-2026-10-22).

## Cumulative writer-cost observation

`specs/session-presentation-verification/integration/writer_costs.py` owns
`observe_writer_costs(db, path)` and `WriterCosts.PHASES`. The range PTY probe
forwards `--observe-writer-costs` to the re-executed child. Install before
writer startup; restore after the writer stops. This probe has one writer
for the selected database. Ordinary invocations use no instrumentation.

Keep fixed counters rather than one timing record per operation. Retain
completed count, total and maximum, plus active start. For drain-interval
cost, subtract completed-plus-active time at entry from that at return.
This clips a phase already running at entry and counts a phase still
running at failure. Completed maxima cover the installation lifetime.
Transaction, lock hold, and append phases overlap; never add their totals.
The elapsed time inside SQLite commit includes scheduling and storage.

Call the original connection, lock, transaction, checkpoint, append, and
callback owners. Preserve return values, exceptions, rollback, deadlines,
and SQLite settings. Sample under the existing failure observer's writer
condition, then write outside the condition. Phase and stack samples are
sequential. Keep the first failed artifact if shutdown also times out;
successful drains produce none. Record no SQL, source content, identities,
locals, or exception messages.

`writer_costs_verify.py` runs six original controls, 11 phase controls, and
three intercepted flag-forwarding controls. It starts no PTY child. One
empty-operation comparison exposes overhead, not a native overhead bound.
Neither an observed failure nor a passing run without a snapshot renews
performance acceptance or establishes historical causation. SPR-T6-I7-PREP
prepares the native command; WR-009 requires approval before execution.
See the [cost report](../../../specs/session-presentation-verification/integration/SUMMARY.md#cumulative-writer-cost-preparation-2026-10-22).

SPR-T6-I7-RUN1 consumes the approved native attempt and passes. No failed
snapshot is produced. An absent artifact supplies no cumulative or maximum
phase duration; never infer those values from a passing drain. The existing
PTY parent also does not retain the child's separate exit status. Keep
parent success separate from child exit evidence. See the
[observed result](../../../specs/session-presentation-verification/integration/SUMMARY.md#approved-native-cost-observation-2026-10-22).

## Isolated writer replay

`specs/session-presentation-verification/integration/writer_replay.py`
freezes production `TranscriptService` and parser submissions before replay.
The recording writer returns immediate synthetic receipts; generation
performs no archive append or display callback. Replay uses real
`ArchiveWriter` receipts in separately seeded temporary databases and
checks contiguous commits, complete source bytes, unchanged operations,
SQLite settings, source hashes, and verified resource limits.

Use baseline/observed/observed/baseline controls separately from a writer-
thread profile. Isolated replay omits rendering, ingress delivery, native
concurrency, and service commit callbacks. Matching operation counts do not
prove identical historical records. Short descriptive controls do not
bound native observer overhead or explain a native timeout.

`cProfile` reports elapsed function costs, including waiting inside SQLite.
`time.thread_time_ns()` reports CPU over the writer lifetime, including
shutdown; that interval differs from submission-and-drain elapsed time.
The closing barrier adds an append, and capture closure adds a transaction.
Do not subtract these clocks as if their scopes matched. See the
[attribution report](../../../specs/session-presentation-verification/integration/SUMMARY.md#isolated-writer-attribution-2026-10-23).

## Successful-drain summaries

`observe_writer_costs(db, path, summary_path=...)` adds a separate summary;
the failure artifact keeps its existing contract. `WriterCosts.DRAIN_SAMPLES`
owns the two-sample bound. Retain the first selected-database returns,
their booleans, timing budgets, phase snapshots and interval costs, total
return count, and final phase counters. Later drains increment the count
without growing the sample list. Other database drains remain excluded.
Write the summary during context cleanup after patch restoration; stop
writers before cleanup. No summary file I/O occurs during a drain. Exceptions still
unwind the observer and produce the summary. Forced termination can prevent
context cleanup, so an absent summary supplies no cost evidence.

The range PTY cost flag supplies `writer-drains.json`. Its parent allows
five seconds after requesting exit before existing SIGTERM cleanup,
records `child-exit.json`, and requires unforced exit code 0 plus the
summary before reporting success. Other probe modes keep immediate
cleanup. This changes no setup drain deadline. Synthetic controls prove
success, nonzero exit, and forced termination separately; they do not prove
native shutdown. Archive shutdown commits the barrier and capture closure
after the submitted operation; include all three in final-counter controls.

The verifier adds six summary controls and three child-exit controls to
the earlier 20. See the
[preparation report](../../../specs/session-presentation-verification/integration/SUMMARY.md#successful-drain-observation-preparation-2026-10-23).
SPR-T6-I8-RUN1 consumes one approved native observation. Both successful
drain samples and final inactive counters survive unforced child exit 0.
The first drain takes 4,885.004 ms and leaves 114.834 ms of its budget.
Its body cost exceeds its commit cost; nested phase totals overlap and
cannot establish the historical timeout's cause. Do not infer storage
latency or native observer overhead from this passing case. See the
[observed result](../../../specs/session-presentation-verification/integration/SUMMARY.md#approved-successful-drain-observation-2026-10-23).
Any further native repetition requires new direction under WR-009.

## Timestamped writer trace alignment

`integration/writer_timing.py` owns the diagnostic APIs `normalize_trace`,
`clock_anchor`, `clock_mapping`, and `mapped_timestamp`. Use the installed
`strace --absolute-timestamps=unix,ns` format. Normalize its epoch prefix
before calling the existing stack parser; preserve incomplete detach tails
and do not add a second stack classifier.

Bracket epoch reads with monotonic offsets from one observer origin.
Intersect epoch-minus-offset intervals before mapping trace timestamps.
Disjoint intervals and decreasing timestamps leave mapping unavailable.
Retain interval bounds rather than a point estimate. Clock-read brackets do
not measure timestamp source accuracy or tracer overhead.

The targeted observer records attachment and the first
`writer_cpu.DRAIN_SAMPLES` drain boundaries. Its wrapper encloses the CPU
observer in native context order. Preserve `Condition.wait`'s release of
all recursive lock levels, restore both patched methods, and retain a
drain's exception type and end anchor before re-raising. Constructor-time
caps can expire before a drain; raw call timestamps and boundary tracer
status expose coverage without proving whole-drain attribution.

`observe_writer_targeted(..., attach_on_drain=True)` selects at construction
and attaches inside the first selected drain. Native stack mode uses this
option; constructor mode stays available for compatibility controls. Forward
the exact caller deadline so attachment consumes its existing budget. A
selected writer that never drains must fail observation. Test CPU nesting
and call coverage directly; a short competitor can stop before attachment.

Stop a writer after failed attachment only after the drain condition releases
and patched methods restore. `ArchiveWriter.finish` waits for a closing
barrier after its drain: holding an outer condition level blocks the worker
from acknowledging that barrier. A nested drain's `Condition.wait` releases
recursive levels, but `Future.result` on the later barrier does not.

The native range harness records `child-exit.json` and checks unforced exit
in every mode, using its existing five-second cleanup grace. A successful
cleanup does not replace a failed setup assertion. An unobserved case can
reproduce the writer deadline failure, so observer presence alone cannot
explain it. Constructor-time stacks can all precede the first drain; check
tracer status and mapped call offsets before attributing that interval.

## Writer CPU boundary observation

`specs/session-presentation-verification/integration/writer_cpu.py` owns
`observe_writer_cpu(db, summary_path)`. Only `ArchiveWriter.drain` receives
a patch; the range probe selects it with `--observe-writer-cpu`. Reject
combination with stack or phase observers. Install before writer startup
and exit after writer shutdown. Native mode requires unforced child exit
0 and `writer-cpu.json`, with the existing five-second exit grace.

Read Linux task user/system ticks and start time at both drain boundaries.
Use `SC_CLK_TCK` for conversion; this host has 10 ms counter resolution.
Reject deltas across task lifetimes. Missing counters produce null CPU
and an explicit reason. Zero ticks do not prove inactivity. Task `comm`
can contain spaces and parentheses; parse fields after the final `)`.

Reserve at most two drain attempts, count returned calls separately, and
write the summary only after patch restoration. Exceptions propagate.
Keep the original deadline and return value. The reentrant writer
condition releases every level during wait, so nested drain calls still
let the writer proceed. No source bytes or identities enter the summary.

CPU reads cover a wider interval than the original call. Retain both
read offsets from drain entry, `elapsed_ns`, `sample_span_ns`, and
`sampling_excess_ns`. Keep monotonic clock origins out of durable records.
Quantization and sampling prevent exact CPU/elapsed subtraction. Non-CPU
time alone cannot distinguish scheduling, locks, or storage waits.
Controlled busy/blocked writers verify the distinction without renewing
native acceptance or establishing native overhead. See the
[preparation report](../../../specs/session-presentation-verification/integration/SUMMARY.md#writer-cpu-observation-preparation-2026-10-23).

A native timeout can coexist with unforced child exit 0 and a delivered
summary. The fixture catches its acceptance assertion, writes failure
state, then shuts down. Use the parent result and failure artifact for
acceptance. Cleanup drain success does not prove complete source bytes.
The single native CPU observation records 1.790 s writer CPU across
4.999927 s elapsed, with 244 operations pending. That difference alone
cannot distinguish scheduling, storage, locks, or observer effects. See
[native observation](../../../specs/session-presentation-verification/integration/SUMMARY.md#native-writer-cpu-observation-2026-10-23).

## Writer scheduler boundary observation

The existing [CPU observer](../../../specs/session-presentation-verification/integration/writer_cpu.py)
also owns task `schedstat` sampling through `--observe-writer-cpu`.
The record's `scheduler_delta` keeps runtime, completed runqueue wait,
and timeslices separate from CPU ticks and elapsed drain time. Missing,
invalid, decreasing, and replaced-task counters retain null scheduler
deltas and reasons; missing scheduler counters preserve available CPU ticks.

Linux 6.8 `sched_info` task accounting does not require enabling
`kernel.sched_schedstats`. Verify actual delivery with separate processes
pinned to one allowed CPU. Python threads can wait on the interpreter
lock instead of the kernel runqueue. The controlled worker affinity must
stay inside those child processes. Readiness and completion waits are bounded.

Counters update at scheduling boundaries. An unfinished runqueue wait can
enter a later delta. Do not subtract these counters to label an exact
storage remainder; locks, interpreter waits, other blocking, and sampling
remain possible causes. Controlled delivery does not prove native
attribution or observer overhead. The
[preparation report](../../../specs/session-presentation-verification/integration/SUMMARY.md#writer-scheduler-attribution-preparation-2026-10-23)
owns upstream sources, verified host delivery, and the prepared command.
Further native repetition retains WR-009 approval requirements.

For a capped stack trace, reuse `writer_stack_bound.stack_counts` to classify
each call and `writer_blocking.trace_totals` to decode syscall durations.
Verify their totals against the retained raw hash and original counters.
Call frequency does not measure time. Constructor-time attachment and a
lifetime syscall cap can include idle time before a drain. Without per-call
timestamps, do not compare the trace total with drain-boundary CPU counters
or infer which wait explains a timeout. Preserve observer-cost uncertainty.

The single native scheduler observation records 1.713 s task runtime and
5.664 ms completed runqueue wait across the failed five-second drain.
Its 20,073 timeslices do not identify a wait cause. Small completed
runqueue time does not establish SQLite storage latency or exclude an
unfinished wait. Preserve separate native failure and successful cleanup
results. See the
[observed report](../../../specs/session-presentation-verification/integration/SUMMARY.md#native-writer-scheduler-observation-2026-10-23).

## Isolated writer blocking traces

`specs/session-presentation-verification/integration/writer_blocking.py`
compares frozen production-generated operations in fresh synthetic databases.
Use an idle case, a Python CPU thread, and a separate interpreter process.
A wall-clock competitor lifetime does not prescribe CPU duration. Retain
pending counts because process readiness lets the writer advance before
drain measurement. Keep original deadlines and report false drains even
when later cleanup preserves all receipts and source bytes.

Installed `strace -ff -T` supplies separate task files. Select the writer
with its recorded native thread ID. Use raw `pread64` and `pwrite64`
arguments to omit source buffers. Retain syscall counts, durations, and
trace hashes; exclude raw traces from commits. Reject incomplete parsing.
Writer-lifetime traces include startup, cleanup, barriers, and capture
closure; their scope differs from drain-boundary counters. Tracer effects
prevent direct latency attribution to unobserved native runs.

Futex latency does not identify the interpreter lock. C stacks can resolve
`take_gil`, but a full stack-traced replay can miss its cleanup deadline
and emit no child result. Preserve that failure and unverified task
identity, receipts, and source checks. Narrow observation before repeating.
See the [report](../../../specs/session-presentation-verification/integration/SUMMARY.md#isolated-writer-blocking-attribution-2026-10-23).
Further native repetition retains WR-009 approval requirements.

The blocking diagnostic writes atomic child results in `finally`. Retain
writer identity, failed stage, initial and cleanup drains, shutdown result,
and final writer state. Leave checks that did not run null. Cleanup-boundary
state and final state have different scope because shutdown can commit more
operations. Preserve exception types without storing private messages.
The parent records child exit and available JSON before checking the exit
code. Missing JSON has an explicit reason; a failed child still fails the
parent. Five real-store and two intercepted parent controls verify this
without tracing. See the [retention report](../../../specs/session-presentation-verification/integration/SUMMARY.md#diagnostic-failure-retention-2026-10-23).

## Changelog

- 2026-10-24: `_release_painted_tail_for_view` runs inside the geometry
  transaction for group reveal, immediate first admission, cached admission,
  and replacement. Calling it after admission returns is too late: hidden
  group publication and replacement cleanup can paint first. The regression
  `test_code_publication_retires_covered_preview_before_geometry_paints`
  checks both revisions before the geometry context can commit. Reuse the
  existing attachment, visibility, and source-range checks; record replacement
  retirement before releasing its preview coverage.

- 2026-10-24: Textual `Widget.watch_scroll_y` queues a scroll refresh. Until
  layout consumes that request, a valid `LayoutUpdate` can still contain the
  preceding geometry. The I29 control verifies ignored null/batch calls,
  preceding geometry, and completed scroll layout through `App._display`
  driver writes. Observe the supplied payload without rendering it again.
  Cached `_visible_map` excludes off-screen page controls; retain cached
  `_full_map` separately with `_full_map_invalidated`. Reading `full_map`
  or a missing widget's `region` can trigger arrangement during observation.
  `marker_rows` covers complete synthetic ASCII markers in cursor-addressed
  runs, including color escapes; it is not a terminal emulator.
  I30 removes `.region` reads for the recorder's four debug widgets. Use
  the valid full map, otherwise the existing visible map; record absent
  geometry as `None`. The mounted regression removes those widgets from
  the visible map and spies on `_arrange_root`, preserving the invalidated
  state. Every eligible-row assertion retains its existing behavior.

- 2026-10-24: `FrameRecorder.display` captures payload and batch eligibility
  before calling Textual's original `_display`. Null payloads and active
  batches produce no frame, event, or paint signal. Valid updates retain
  every source-row assertion. A passing renewal does not explain a historical
  row mismatch without matching evidence from that attempt.
- 2026-10-24: `ArchiveWriter` counts blocked `submit` callers under its
  condition through `try`/`finally`. Successful partial commits notify only
  when submitters wait; an empty queue always notifies drainers. Preserve
  error, retry, admission, stopping, receipt, and deadline behavior. Test
  capacity release while a later write remains blocked, not only after drain.

- 2026-10-24: Add optional first-drain attachment, exact deadline forwarding,
  CPU-nesting and no-drain controls, and attachment-failure cleanup after
  condition release. Preserve fixture timing uncertainty and trace coverage.

- 2026-10-24: Retain native child-exit status without observers and preserve
  failed parent acceptance. Confirm constructor-time stack-cap exhaustion
  before the setup drain; prepare drain-triggered observation next.

- 2026-10-24: Add timestamp normalization, bracketed clock mapping, native
  CPU-observer nesting, and drain-exception controls. Historical traces keep
  their original parsers and diagnostic hashes; native cost remains unverified.

- 2026-10-24: Quantify retained writer stacks with the existing duration
  parser. Preserve the distinction between call counts, syscall time, and
  drain-aligned blocking; capped constructor-time traces lack full coverage.

- 2026-10-24: Record fallback entry, saved-marker, notice, and painted-style
  checks; stream barriers, successful page status, virtualized-body reveal,
  and capture lifecycle exclusions. The I20 diagnostic uses temporary
  synthetic archives and preserves production admission rules.

- 2026-10-24: `startup/pty_probe.py --real-provider` uses the single loaded
  model from localhost port 8080 in a scratch profile. It keeps the real
  credential resolver and `AIAgent`, observing construction and conversation
  without replacing inference. Keep the held MCP handshake and final schema
  checks. Separate the ten-minute inference observation bound from existing
  30-second startup and 23-second exit checks. Raw model paths, responses,
  terminal output, and profiles stay outside committed evidence. Earlier
  scrolling can leave the response outside the viewport after a successful
  turn. Verify the saved assistant response, invoke the existing panel
  return-to-live action, and then verify visible output.

- 2026-10-23: A clean source snapshot sharing the existing virtual environment
  does not verify dependency installation. Create a snapshot-local environment,
  check `pyvenv.cfg`, import with `-I`, verify module paths, and compare every
  installed distribution with the lock. Local uv cutoff/build settings can
  invalidate lock reuse and fail resolution for an unselected extra. Keep
  that failure separate from a scratch `--no-config --locked` install;
  change no user configuration or locked dependency. See the
  [installation report](../../../specs/session-presentation-verification/integration/SUMMARY.md#independent-installation-verification-2026-10-23).

- 2026-10-23: The targeted observer attaches to the selected database's first
  writer after construction. Verify `TracerPid` and task start ticks,
  authorize only the tracer PID, and revoke permission after detach. Check
  background construction and other-database exclusion. Queue removal in
  `ArchiveWriter._run` precedes Future completion; controls must wait for
  acknowledgement before zero-time receipt reads. Deliberate tracer
  termination can leave an unterminated final futex record. Accept it only
  with explicit observer-detach context, count it incomplete, and keep strict
  parsing as the default. See the
  [targeted report](../../../specs/session-presentation-verification/integration/SUMMARY.md#writer-targeted-stack-preparation-2026-10-23).

- 2026-10-23: Bound stack observation by completed syscall count. `strace`
  detaches at the cap; use `-D` to keep the real child waitable by its parent.
  Verify with a delayed nonzero exit. Count incomplete boundary records and
  `too many stack frames` separately. Select the writer by native ID;
  missing symbols in truncated stacks do not exclude other locks. A launch
  cap can expire before native writer creation. See the
  [bounded report](../../../specs/session-presentation-verification/integration/SUMMARY.md#bounded-writer-stack-observation-2026-10-23).

- 2026-10-23: Retain diagnostic failure state and partial checks before
  child exit; preserve failed parent status and historical source hashes.

- 2026-10-23: Add isolated syscall comparisons, writer identity, raw-buffer
  privacy, scope limits, parser controls, and failed full-stack evidence.

- 2026-10-23: Record native scheduler delivery without attributing blocking
  to storage, locks, or interpreter waits from a remainder or timeslices.

- 2026-10-23: Add boundary scheduler counters and controlled same-CPU
  contention; preserve missing evidence and separate accounting intervals.

- 2026-10-23: Separate native acceptance from summary delivery and child
  cleanup; retain failed-drain CPU evidence without assigning a wait cause.

- 2026-10-23: Add bounded writer CPU observations, task-lifetime validation,
  counter granularity, sampling envelopes, and independent native mode.

- 2026-10-23: Add isolated writer replay with frozen production submissions,
  full source and receipt checks, separate profile and CPU scopes, and
  explicit native-causation exclusions.
- 2026-10-23: Record native successful-drain delivery, unforced child exit,
  near-deadline success, and limits on phase-cost interpretation.

- 2026-10-23: Add bounded successful-drain summaries, context-exit-only
  writes, selected-database isolation, and separate child cleanup evidence.

- 2026-10-22: Record successful native cost observation without a failed
  artifact; preserve cost-attribution and separate child-exit limits.

- 2026-10-22: Add cumulative writer-phase diagnostics, active-interval
  clipping, first-failure retention, controlled checks, and overhead limits.

- 2026-10-22: Record the approved observed timeout and distinguish a captured
  commit boundary from an established latency cause. No repetition remains
  authorized.

- 2026-10-22: Add failure-only writer observation, controlled cases, return
  boundary locking, and deadline-dispatch caveats. See the section above.

- 2026-10-21: Reasoning-region publication can finish before the next slice
  starts, with its compositor callback still queued. Textual 8.2.8
  `Screen._refresh_layout` uses `call_later(_compositor_refresh)` inside a
  batch. `MessagePump.on_callback` does not check the batch count; the
  callback reads the current compositor map rather than a captured map.
  `range/publication_check.py` verifies retained provenance and exercises
  installed Textual methods with controlled maps. Seven guards preserve
  pending geometry, outer batches, and request invalidation. Checkpoints
  before reasoning commit and before the next slice are a proposed repair;
  mounted source-row safety and latency remain unverified.

- 2026-10-21: The range timer observer copies `_run` line, count, wait time,
  deadline, sleep-handle deadline, and task-waiter state into scalar buffers.
  `waiter_done=True` distinguishes a ready task from a pending sleep at the
  sample boundary. These samples do not record every future transition.
  The installed timer's sleep deadline precedes its nominal deadline because
  Textual subtracts 0.5 ms before awaiting `asyncio.sleep`. Preserve both.
  Skip the forwarding `frame_screen._refresh_layout` when selecting the
  owning layout caller, but retain the immediate caller separately. Queued
  paints also need the `textual.message_pump` dispatch method; `_invoke`
  alone does not identify the delivery path. The offline caller guard fails
  with forwarding-only selection before the diagnostic pair repeats.

- 2026-10-21: The range boundary analyzer compares retained largest-gap
  events with full raw probes, then partitions time without counting nested
  layout and collection twice. Consecutive layouts in one callback block
  timer delivery even when both surrounding batches stay below one frame.
  `Screen._refresh_layout` can queue a compositor refresh during a batch;
  such a paint does not prove `_on_timer_update` ran. Missing timer identity,
  `_run` state, layout arguments, and caller leaves prevent causal repairs.

- 2026-10-21: `range/gap_probe.py` reads the resource benchmark's installed
  paint callback closure (`measuring`, `last`, `frame_gaps`) without changing
  those cells. Require exact max, p99, and dropped-frame agreement. Record
  event-loop thread collections separately from worker collections, and
  distinguish overlapping asynchronous passes from synchronous work.

- 2026-10-21: Set `SPR_SCROLL_OUT` for the TG-AC3 scroll-baseline probe.
  Check baseline imports before measuring a source snapshot; retain the
  same benchmark test and fixtures in the baseline and candidate. Record
  p95 results separately from TG-AC4's paired gap comparison.

- 2026-10-21: Wrap reconcile-end `clear_capacity()` in the controller's
  `_geometry_update(panel)`. The source-row regression changes from three
  absent rows and 14 displaced rows to all 17 expected rows in the first
  paint. The existing transaction owns batching, follow validity, anchor
  restoration, and the visible reflow after a scroll clamp. The observer's
  `--output` option preserves earlier evidence in separate run directories.

- 2026-10-21: Record separate original-scenario and independent source-row
  outcomes for the mounted capacity-removal diagnostic.

- 2026-10-21: Record the pre-removal source-marker check and trailing
  scrollbar parsing rule for capacity-removal diagnostics.

- 2026-10-21: Record correction-only scheduling, per-slot admission, rapid
  input reversal, cancellation-fixture isolation, table-bound publication,
  foreground-task priority, unchanged-content layout checks, mid-pass unpin,
  and unpublished-slot estimates (SPR-T4).

- 2026-10-20: Record slot-table ownership, preparation charges, drag release,
  shared root validation, and real-resume fixture behavior (SPR-T4).

- 2026-10-20: Record persisted hint identities, bounded writes, pending
  worker charges, measurement guards, and reopen fixture setup (SPR-T3).

- 2026-10-20: Record pass-end layout ownership, pinned resize-request
  cleanup, and paint-callback regression checks (THQ-D14).
- 2026-10-19: The resource benchmark case budget is 600 seconds (user-approved).
  Set the `@pytest.mark.timeout(600)` marker and `HERMES_TEST_TIMEOUT_SECONDS=600`
  together. Cold 160×48 active-bash needs about 374 s for 200 seeks; the alarm
  is a hang guard, and the `policy.py` latency target is acceptance.

- 2026-10-19: Record bounded navigation cache priority and its eviction owner.

- 2026-10-18: Add selected-order query, preparation, geometry, and token APIs.

- 2026-10-18: Resource benchmarks need `HERMES_TEST_TIMEOUT_SECONDS=300`
  as well as their pytest timeout marker. `tests/conftest.py` installs a
  separate alarm with a 30-second default. A long marked case can still
  raise `TimeoutError` under that alarm and leave Textual teardown waiting.
  Keep failed and interrupted runs; renew only with the declared harness cap.

- 2026-10-18: Preparation with `page_entries=1` must still advance missing
  legacy geometry; repeated entry headers provide context for segment work.
  Ready descriptors read current capture state through an indexed capture join.
  Explicit older revisions without cached geometry keep the historical resolver;
  the selected current revision remains on the indexed path.


## Paint checkpoints and requested seeks

Reasoning-region staging must run the existing `_order_children(region)`
before its first visible geometry transaction. The helper owns paragraph
spacing as well as sibling order. The extent probe finds 22 entries and 24
equal segments in both regions, but the replacement initially measures 26
rows instead of 45 because 19 paragraph gaps are absent. The final pass adds
the gaps and restores the source row after displaced frames already paint.
Do not duplicate spacing rules or add another layout to the final transaction.

The reasoning checkpoints run after hidden staging and after
reasoning reconciliation returns. Replacement-pin checks must follow the
first yield; the second boundary precedes the next paint slice. The initial
two-call candidate fails reading safety and is removed. Applying paragraph
spacing during staging permits both checkpoints to pass the mounted checks.
Compensated layout alone does not prove source-row safety: intermediate
scroll bounds can shrink and clamp the reader before final reconciliation.
`specs/session-presentation-verification/geometry/range/publication_regression.py`
contains explicit diagnostic tests for ordering, reading rows, pinned follow,
requested targets, and invalidation. These probes stay outside default test
discovery. `tests/tui/test_reasoning_publication.py` permanently checks both
reading-source sizes. The range report owns the results and open timing gate.

`TranscriptWindowController._paint_pending` has the only explicit screen
update call site. It checks current request and attachment ownership, the
active screen, zero app batches, and absent layout, scroll, or recomposition
requests before servicing dirty paint. Hidden-request cleanup checks panel
attachment before reading `panel.screen`; a detached node raises `NoScreen`
and must still release its owned batch. It creates no dirty region, receipt,
or timestamp. `_paint_checkpoint` compensates pending geometry before service
and yields once without a timed wait. Final group reveal uses that boundary.
The final range/order/focus/restore transaction stays intact.

`capture_anchor(store=False)` reads the displayed source for reading and
pinned panes without replacing `self.anchor`. Only storing callers take
the pinned early return. A pinned pane can have no stored anchor; cold seek
still needs its displayed source before preparation yields. Test both terminal
sizes with separate preparation and cleanup barriers. Force spacer growth
above the retained source and assert its screen row at every paint. After
settlement, compare `TranscriptStore.read_source` bytes with producer input.
`_SeekPublication` retains visible views and ancestor hosts
through their existing charges until target commit or cleanup acknowledgment.
`_retained` protects those identities from optional eviction and host cleanup.
`_prepare_target_publication` checks source, revision, presentation, and
request ownership before `_commit_target_publication` changes compensation
to the destination. Collapsed targets keep `resolve_anchor`'s entry-header fallback without body
reads. The canonical segment locator still owns the nearest
surviving row for removed grammar such as an opening code fence.

Invalidate a cancelled seek synchronously before awaiting shielded retirement.
Keep an invalid navigation guard until a successor replaces it; clearing it
can let a scheduled pass publish the failed destination. Restore saved fields
only while the failed seek still owns the controller. Keep follow generation
separate from service generation. A pass must not capture a newer generation
through deferred follow after its original generation becomes invalid.

After a full layout, serve descendant requests and the panel's own request
in both reading and pinned states before the scroll reflow. This preserves
THQ-D14's one full and one visible reflow. Name the captured navigation
identity `navigation_id`: `reconcile` already has a nested `navigation`
query function.

Mounted pending-layout tests must model receipt of the screen's Layout
message. `widget._check_refresh()` posts that message; it does not deliver
it synchronously. Use exact source byte ranges in fake stores so source-row
checks exercise the source-map owner. Keep actual compositor or display
recording separate from timer-attempt mocks. Functional tests and mutation
checks do not establish the accepted frame-gap limit; the approved TPC spec
owns that independent runtime gate.

`FrameRecorder` in `test_transcript_frame_continuity.py` writes frame,
event, and source dumps only when `TVV_TRACE_DIR` is set. `TPC_TRACE_DIR`
retains the separate controller work trace and does not enable those dumps.
Preserve a failed broad selection when isolated retries pass; retries do
not explain the lost frame or replace the failed result.
The delay-flow eligible-row assertion reports the bad-frame count and the
first complete bad frame, even without `TVV_TRACE_DIR`. Its painted rows
distinguish a missing marker from duplicate preview/archive output. Use the
frame's event sequence with the retained event trace to locate the transition.


The autouse SIGALRM fixture in `tests/conftest.py` reads
`HERMES_TEST_TIMEOUT_SECONDS` (default 30). `--timeout=30` alone does not prove
the effective bound when that fixture resets the alarm. Set the 600-second
override only for the opt-in history benchmark. The TPC handover retains
functional results from a runner that incorrectly used that override and
requires corrected control evidence before acceptance. The continuation
clears the override for functional tests; its corrected final selection still
has an unexplained intermittent frame failure. A passing isolated retry does
not establish a clean integration selection.


## Capacity-removal diagnostics

A passing eligible-row assertion can miss a delayed reveal when its eligible
set uses the same stale body geometry as the paint. Trace notice clearing,
batch count, full reflow, scroll validation, and the first subsequent paint.
Read stored compositor maps directly to avoid adding lazy geometry lookups.
Stack capture must disable source-line lookup to avoid extra source reads.

The [controlled diagnostic](../../../specs/session-presentation-verification/geometry/range/SUMMARY.md#controlled-capacity-removal-diagnostic)
records a full reflow at the old scroll, a later clamp, and a stale map through
one paint. The next layout corrects that map. The historical failing trace
has a different eligible set, so this mechanism alone does not explain that
assertion failure. Keep exact source-byte checks and require an expected-row
check independent of the geometry under test before claiming a repair.

For the single synthetic code body, freeze the last painted source marker
before notice removal. Derive each expected row from retained source order
and the change in scroll offset. Require unchanged source identity, revision,
follow generation, navigation, and terminal dimensions. Verify that the
notice follows the code body. Do not read post-removal body geometry to
choose expected rows. Parse a marker independently of trailing scrollbar
glyphs; full-row string equality can reject correctly painted source text.
`source_row_probe.py` performs these checks after the scenario returns,
using the existing frame and capacity-removal artifacts.

Record the original scenario result separately from the independent check.
The mounted source-row diagnostic can fail after the original scenario and
complete source-byte assertion pass. Its first post-removal paint has 14
eligible markers but 17 independently expected rows. A later passing paint
does not satisfy the first-paint requirement.
