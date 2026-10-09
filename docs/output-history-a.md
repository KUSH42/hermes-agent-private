# Output history A: durable capture and passive replay

Spec A adds an opt-in durable archive for the Textual output panel. Set
`display.output_history.mode` to `paged` and restart the app to use the archive.
The default remains `legacy`. Specs B and C remain outside this implementation.

## Owners and behavior

`hermes_state.py` owns the additive SQLite schema, transactions, receipts, and
bounded queries. Archive rows cascade during session deletion and pruning.
Model-context replacement preserves the archive.

`hermes_cli/tui/transcript/policy.py` owns mode names, the initial default,
format version, and proposed limits. The limits come from Spec B. Performance
acceptance remains unmeasured; this implementation does not enable the final
windowed default.

`TranscriptService` owns capture ordering and source admission. CLI preflight
creates the CLI-resolved session row before input becomes available. The archive
writer keeps admitted records until their receipts acknowledge successful writes.
Producer threads wait outside the UI when admission reaches the byte limit.
Storage failure pauses admission and presents Retry and Stop actions.

`ArchiveParser` shares `ResponseFlowEngine` grammar with passive destinations.
Sources preserve accepted bytes before display loss. Projections preserve parser
corrections with stable entry identities. Large projection revisions stage their
segments before publishing the revision. Historical reads cannot select an
unpublished revision.

`ManualHistoryReader` reads preceding segments before preceding entries. Each
read has a byte limit and an explicit revision. The reader rejects delayed pages
whose revisions differ from the mounted boundary. Passive historical views use
no agent, tool, bash process, plan transition, or liveness timer.

Interrupted captures retain their committed prefix. Display-owning bytes beyond
the projection cursor remain available through a bounded recovery control.
Argument sources and superseded streams stay outside the recovered final body.

## Verification evidence

The source revision is `5017ed38f1196eac447da935e42e6202a5c73455`. Verification
uses synthetic sources, temporary databases, and `scripts/run_tests.sh`.

The baseline owner selection reports 658 passed and 10 failed. The first
implementation pass reports 680 passed and 17 failed. Targeted checks verify
fixes for the seven new failures. All 29 new tests pass across the recorded
verification and targeted checks. A third owner pass was not run because the
project rule requires approval. The 29 new tests cover storage, capture, pressure,
replay, and lifecycle behavior in these files:

- `tests/tui/test_transcript_store.py`: six storage tests.
- `tests/tui/test_transcript_capture.py`: six capture, six pressure, and five
  lifecycle tests.
- `tests/tui/test_transcript_replay.py`: six passive replay and paging tests.

The ten baseline failures remain outside this change:

- Two model-message tool-count checks in `tests/test_hermes_state.py`.
- One thread-safety check in `tests/tui/test_io_service.py`.
- Four legacy queue-overflow checks in
  `tests/tui/test_io_service_queue_overflow.py`.
- One pending-source flush check in `tests/tui/test_response_flow_parser.py`.
- Two bash flag-recovery checks in
  `tests/tui/test_bash_service_running_flag_recovery.py`.

The whole repository suite and whole TUI directory were not run. The project
requires selected owner tests for TUI work. No dependency or performance test was
added. A real HermesApp smoke check verifies preflight, user echo, assistant
capture, three sequential turns, the manual control, and graceful shutdown.
Shutdown deadline checks verify interrupted recovery when projection drain cannot
finish before the deadline. Writer admission freezes operation records before
receipt hashing. Tool stream projections preserve line boundaries while their
sources preserve original callback bytes.

## Existing gaps and references

`docs/reference_output_panel_mount_order.md` has stale examples, as recorded in
Spec A. The current `OutputPanel._live_anchor()` code remains the placement
owner. The concept note describes append-only tool history, while the runtime
bounds attempt history. The archive preserves that runtime bound. The frozen
concept note remains unchanged.

Existing silent exception handlers remain outside the implementation scope.
Examples include rollback cleanup in `SessionDB._execute_write()` and legacy
CLI result parsing. The new archive paths retain stack frames and exception
classes while omitting exception messages and source-code lines that can contain
output or arguments.

The external spec lives at
`/home/xush/.hermes/2026-10-09-output-history-A-store-replay-spec.md`. The following
specs own viewport resource acceptance, navigation, session rollout, and the
final default change.

Skill references and project-memory pointers are updated. Feedback, user, and
external-resource memories are skipped because the task adds no correction,
user preference, or new external resource. The external specs already exist.
