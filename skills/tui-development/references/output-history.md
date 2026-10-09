# Durable output history

The output-history series separates the UI archive from model conversation
history. Spec A owns capture and passive paging. Specs B and C own viewport
bounds and session rollout. The initial mode is `legacy`; `paged` enables A.

## Storage and capture

`SessionDB` owns every archive query and transaction. `TranscriptStore` is the
UI adapter; widgets must not access the database connection. `append_batch`
uses capture-local operation sequences and idempotent receipts. Conflicting
retries raise an integrity error. Session deletion cascades; model-context
replacement preserves archive rows.

`HistoryPolicy` owns all proposed limits. `read_source` counts encoded bytes,
requires a UTF-8 boundary, and returns `insufficient-limit` without advancing
when the next code point cannot fit. Descriptor and segment pages count complete
serialized records. Segment cursors include entry and revision identity.

`TranscriptService` uses one ordered writer. Producer-thread admission waits on
byte capacity. UI producers defer admission; `producer_call_from_thread` waits
on that deferred admission only after Textual returns to the producer thread.
Startup preflight uses the CLI session metadata owner without a model call.

Large revisions use `stage_revision`, `stage_segment`, and `publish_revision`.
Only publication advances the selected revision. Stage operations preserve
immutable source and segment bytes; unchanged segments reuse their references.
Explicit historical reads cannot select unpublished revisions.

`ArchiveParser` shares `ResponseFlowEngine` decisions with passive destinations.
It captures accepted append and correction operations. Code destinations never
mount widgets or start timers. Source bytes precede the display queue.
Argument, stream, final-result, and stderr sources have separate identities.
Runtime attempt validation precedes archive capture.

## Replay and lifecycle

`HistoricalEntry` constructs passive header/body widgets. Historical bash must
never use `BashOutputBlock`. Historical tools stay outside live indexes and plan
transitions. Persist semantic roles, links, and continuation metadata instead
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
