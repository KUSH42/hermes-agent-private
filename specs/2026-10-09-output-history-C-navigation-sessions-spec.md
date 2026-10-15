# Textual output history — C: navigation, copy, and session integration

**Status:** IMPLEMENTED
**Date:** 2026-10-09
**Branch base:** `feat/textual-migration`
**Source revision:** `5017ed38f1196eac447da935e42e6202a5c73455`
**Addresses:** OH-C1 through OH-C4
**Test files:** `tests/tui/test_transcript_navigation.py`,
`tests/tui/test_transcript_copy.py`, `tests/tui/test_transcript_sessions.py`,
`tests/tui/test_transcript_rollout.py`
**Estimated tests:** 24 new tests
**Depends on:** [Spec A](2026-10-09-output-history-A-store-replay-spec.md) and
[Spec B](2026-10-09-output-history-B-window-resources-spec.md) must be IMPLEMENTED.

## Summary

Make archived content usable through existing browse, plan jumps, copy, and
session-resume flows. Users must reach content even when its widgets are
unloaded. Session changes must discard stale reads and preserve archive ownership.
Enable automatic loading by default only after the full series passes acceptance.

## Scope and existing boundaries

Extend existing Textual surfaces and controls. Add no new global search command,
model-history reconstruction feature, or cross-platform UI. Use Spec A's archive
entry identity and Spec B's window controller and policy. Keep the existing
PHASE/KIND/DENSITY behavior and explicit tool retry contract.

Within the active capture, browsing a detached failed attempt can preserve its
existing retry affordance. Across app restarts, archived tools are passive and
must not offer runtime retry. Model history and active agent state remain owned
by the CLI; loading historical UI entries must not feed them into the model.

All source locations below refer to the source revision in the header.

## OH-C1 — Navigate by archive identity instead of widget references

### Problem

`browse_types.py:63–67` stores a strong widget reference in every `BrowseAnchor`.
`services/browse.py:185` walks mounted children to rebuild navigation.
`:334–344` can redirect a missing anchor to another anchor of the same type.
`:471` finds only mounted tools. Those behaviors fail with cold history.

### Fix

Extend the existing browse anchor with a logical archive locator. In archive
modes, a source locator is
`(source_session_id, entry_id, source_id, source_byte_offset)`; byte offsets
follow A's UTF-8 contract. A source-free locator uses
`(source_session_id, entry_id, segment_key)`. Both carry an optional requested
revision. Resolve an omitted revision once before loading; compression ancestry
uses OH-C3's cutoff revision. Every segment read preserves that selected revision
and source identity. Equal offsets in different sources are distinct targets.
Store a widget weak reference only for a mounted target. Keep the current
legacy anchor path behind legacy mode (legacy mode removed 2026-10-15). Retain existing anchor types and filter
semantics; do not infer a new type from presentation density.

Add bounded archive navigation queries: next/previous anchor by entry sequence,
first/last matching anchor, anchor by entry ID, and latest accepted attempt by
tool-call ID. Query the archive index; cache only Spec B's bounded descriptor
pages. The minimap uses page aggregates and counts, not one widget or Python
anchor object per entry. Entry labels are bounded previews, not source payloads.

Add `TranscriptService.reveal(locator, focus=False)` returning an asynchronous
result: `revealed`, `missing`, `unavailable`, `cancelled`, or `stale_session`.
It loads the necessary page/segment through the window controller, waits for
layout, then scrolls to the exact logical locator and enters JUMPED state.
Only the newest reveal request may move the viewport. Cancelled requests must
release their decoded results under B's reservation-release contract.
A missing entry returns `missing`; a read failure returns `unavailable` with
reason `read_failure`; B's capacity rejection returns `unavailable` with reason
`capacity`. Callers preserve viewport and focus on each failure. Show
`History target unavailable` for missing targets, `History unavailable · Retry`
for read failures, and B's capacity control for capacity rejection. Retry repeats
the same locator through a new reveal request. Cancellation and stale-session
results produce no navigation or feedback in the replacement session.

Replace the same-type fallback with an explicit missing-target result. Normal
unload must never change the target's identity. Preserve existing navigation
wrapping: next at the end reaches the first matching anchor; previous at the
start reaches the last. Tool J/K focus navigation uses the archive order and
passes `focus=True`. A plan jump passes `focus=False` and must not steal focus.

Update the immediate plan callers in `widgets/plan_panel.py:234`, `:579`, and
`:589` for the async reveal result. Replace `scroll_to_tool()`'s mounted-only
boolean with an awaitable operation in archive modes, and update each caller.
A plan target with no attempt locator resolves to its latest accepted attempt.
An explicit attempt locator always wins. Generation-only entries have their own
entry IDs and cannot be mistaken for an accepted runtime attempt.

If a same-capture failed attempt remains eligible under the existing retry
owner, reveal can recreate a bounded runtime history view from archive data.
Reconstruct only the requested attempt. Run the existing retry preconditions
and attempt-token validation; do not relax them or duplicate retry rules.
If another app run owns the entry, show passive actions only.

### Behavior table

| Request | Condition | Expected |
| --- | --- | --- |
| Browse next/previous | Target unloaded | Load exact target and preserve filter/wrap behavior. |
| Plan tool jump | Target unloaded | Reveal latest accepted attempt; preserve keyboard focus. |
| Exact retry-attempt jump | Call ID reused | Reveal the requested attempt, not its latest sibling. |
| New reveal during pending reveal | Different target | Only the newest request moves scroll/focus. |
| Missing entry | Explicit deletion | Show `History target unavailable`; keep the current position. |
| Prior-capture tool | Restored after restart | Passive actions; no runtime retry. |

### Tests (6)

- `test_browse_reaches_unloaded_exact_anchor` — unload several same-type
  anchors and assert reveal reaches the requested entry rather than a substitute.
- `test_browse_filters_and_wrapping_include_cold_history` — next/previous and
  first/last honor current filters across loaded and unloaded pages.
- `test_plan_jump_restores_tool_without_stealing_focus` — a cold tool target
  becomes visible while the plan widget retains focus. Exhaust mandatory pins
  and assert `unavailable/capacity` preserves viewport/focus and exposes B's
  capacity control. Fail a read; assert Retry targets the same locator.
- `test_attempt_locator_prevents_retry_target_confusion` — reused call IDs
  reveal exact attempts; prior-capture entries cannot invoke retry. Give stream
  and final-result sources the same byte offset and assert source identity wins.
  Assert all mounted segments use the locator's selected immutable revision.
- `test_superseded_reveal_cannot_move_viewport` — complete two reads in reverse
  order and assert only the newest request changes anchor or focus.
- `test_navigation_index_cannot_retain_entire_session` — minimap and browse
  metadata remain bounded while navigation reaches first and last entries.

## OH-C2 — Copy and inspect source without loading every widget

### Problem

`message_panel.py:860` collects prose from mounted blocks.
`services/context_menu.py:353` and `widgets/overlays.py:695` consume that result.
Unloaded body segments disappear from those methods. Full-source concatenation
can exceed the memory budget during copy or detail display.

### Fix

Move archive-mode callers to async source/projection range APIs. Copy uses the
archive's source selection contract, not the mounted DOM or capped replay log.
User-text copy uses full submitted source; assistant rendered-prose copy uses
its accepted display projections; assistant raw copy uses admitted raw source.
Tool copy preserves the current stream/final-result selection recorded by A.
Selection copy uses logical endpoints and excludes continuation/control marks.

At action start, freeze a request snapshot: active session generation, ordered
logical endpoints, and a committed `commit_seq` cutoff for each source session.
Freeze the lineage boundary with the action. For each compression ancestor,
use the lesser of the action-time committed cutoff and its recorded lineage
cutoff. Apply that effective cutoff to entry inclusion, revision selection,
display/source selection, and source high-water limits. For each included entry,
select its latest immutable revision through that effective cutoff.
Resolve entry snapshots lazily through bounded index pages; do not retain one
snapshot descriptor per entry. Reads use only those revisions and endpoints.
Later appends and corrections belong to a later action. A source endpoint must
include its `source_id`; never reuse an offset against a replacement source.
Recheck generation before clipboard handoff or export replacement. Missing
snapshot data fails the action; never substitute a newer revision.

If selected content fits the remaining resident payload budget, read it in
bounded pages and use the existing clipboard service. Reserve the bytes before
reading, release them after clipboard handoff, and include the assembled string
in resource accounting. Clipboard OS/backend allocations are external; do not
keep a second UI copy after handoff. If the selection exceeds the budget, offer
`Export complete output` instead of copying a truncated prefix.

Add a Textual export dialog owned by `services/context_menu.py`, using existing
modal mount and dismissal patterns. The dialog contains a destination-path input,
Export, and Cancel. Resolve relative paths against the CLI working directory.
Require a nonempty path, an existing writable parent directory, and a regular-file
or absent destination. Reject directories and symbolic-link destinations.
Keep validation errors in the dialog without starting archive reads.
If a file exists, show a second confirmation naming its resolved destination;
Cancel returns to the path input. Confirmation authorizes replacement of that
observed file only. Record its device, inode, size, and nanosecond modification
time; for an absent destination, record absence.

Stream the request snapshot to a uniquely created temporary file beside the
destination. Write UTF-8 text without visual continuation marks or whole-source
materialization. Before atomic replacement, recheck session generation and
compare the destination with the recorded identity or absence. If the destination
changed, preserve it, remove the temporary file, and return to path selection
with `Destination changed; choose or confirm again`. The check and replacement
must run as one bounded worker step; concurrent external modification after the
check remains an explicit filesystem race, not a guarantee against other writers.
After success, dismiss the dialog and show `Output exported` with the path.
On cancellation or failure, remove only the export's temporary file and preserve
an existing destination. Show an error with Retry in the dialog. Log failures
with traceback and record identity, without content or arguments.

Detail overlays page their source and keep a logical target locator. They may
pin a target shell while open, but they cannot pin the whole result. Closing an
overlay releases decoded pages, references, and pins. A cold target can open
details without mounting its complete transcript subtree.

Archive read failures leave the clipboard unchanged and show Retry. Cancellation
or session change must not overwrite the clipboard with partial or stale data.
If source capture has a gap, copy/export shows an explicit incomplete-history
confirmation before emitting retained content. Do not label that result complete.

### Behavior table

| Action | Condition | Expected |
| --- | --- | --- |
| Copy | Fits remaining budget | Read all requested content; copy exactly once. |
| Copy | Exceeds remaining budget | Offer complete export; leave clipboard unchanged. |
| Selection | Crosses cold pages | Use logical endpoints; exclude display-only marks. |
| Detail | Large result | Page content; keep one bounded overlay window. |
| Read failure/session switch | Before completion | Preserve clipboard/destination; cancel stale work. |
| Export | Complete archive | Stream full requested content without whole-source materialization. |

### Tests (6)

- `test_copy_includes_unloaded_content_in_order` — copy across cold ranges
  and assert complete requested text with no omission or duplicate page boundary.
- `test_raw_and_rendered_copy_use_their_owned_sources` — parser corrections
  and control markers differ correctly between raw and rendered-prose actions.
  Delay reads while appending source and correcting projections; assert copy and
  export use only their frozen revisions, selection, and high-water endpoints.
- `test_large_copy_offers_export_without_partial_clipboard` — exceed available
  budget and assert no clipboard update and a complete-export action.
- `test_export_streams_complete_unicode_source` — export a large source in
  bounded reads and assert UTF-8 parity without continuation annotations.
  Assert path validation, explicit overwrite confirmation, sibling temporary-file
  placement, success feedback, and rejection when a destination identity changes.
- `test_copy_and_export_cancellation_preserve_existing_data` — cancel, fail,
  and switch sessions during reads; keep clipboard and existing files intact.
- `test_detail_overlay_releases_cold_content_and_pins` — inspect a large cold
  result, close the overlay, and verify bounded pages and released references.

## OH-C3 — Reset session generations and recover existing history safely

### Problem

`app.py:2390` clears the panel and mounts a resume banner.
`services/sessions.py:647` relies on the CLI to notify the app once.
`cli.py:8510` resolves compression descendants, and `:8540` restores model
conversation history. Replaying that history directly would duplicate recap
output and could revive live UI behavior. Automatic compression changes the
agent session in `agent/conversation_compression.py:385–402`; CLI synchronization
occurs after the running turn. A CLI-only gate misses that boundary.

### Fix

Treat the CLI's successful session-change notification as authoritative.
Do not switch archives on a requested resume that later fails.
Same-session resume is a no-op: preserve capture ID, generation, viewport, pins,
and admission. Resolve that no-op before acquiring a transition gate. On successful
new/resume/branch/session-ID change, increment `session_generation`, stop old
admission, finish its accepted backlog, cancel old read/reveal/copy operations,
release old pins and indexes, and attach the resolved session's archive.
Callbacks carry generation and session ID; either mismatch discards the result.

Add `prepare_session_transition(kind)` before a session owner mutates a Textual
session. Manual resume/new/branch paths invoke it through the CLI.
The preflight stops content-producing admission, drains the old IO/parser queue,
and commits A's projection barrier. Resume, new-session, branch, and compression
handoff paths must use it. A worker waits on the preflight result without blocking
the UI thread. A failed preflight preserves the old session and exposes Retry/Stop.
After CLI failure, release the preflight gate and keep the old capture active.
After success, bind the new capture before releasing the gate for new output.
Preserve old writer ownership until its admitted records commit or its failure
state is recorded. Never retag old pending records with the new session ID.

For automatic or manual compression, add a Textual transition callback at
`agent/conversation_compression.py`'s session-split owner. After successful
compression preparation, invoke preflight before ending the parent session or
changing the agent session ID. Wait only for already admitted IO/parser work
and its projection barrier, never for the running turn to finish. Keep the UI
loop and internal drain admission active while the producer worker waits.
An aborted compression does not acquire a gate or create an archive link.

Stage the child session ID without publishing it. Under SessionDB's existing
transaction owner, create the child session row, record its compression link and
barrier cutoff, and end the parent session atomically. If the transaction fails,
preserve the parent ID/capture and release the gate with Retry/Stop feedback;
no child link or ended-parent mutation may remain. Publish the new agent/CLI ID
and typed success notification only after commit. The worker waits for the UI
to bind the child's capture before further output. If child archive preflight
or binding fails after commit, keep admission gated on the committed child and
show A's recovery choices; do not resume capture into the ended parent.
The delayed end-of-turn CLI synchronization must not publish a second handoff.
Every transition carries an operation token; duplicate success delivery for that
token cannot advance generation or reopen a capture.

Use the existing CLI-resolved session ID. Ordinary resume opens that session's
archive, then loads only its latest bounded page. Show one resume banner as
session chrome outside the archive. Route the existing generated recap to that
chrome while archive mode is active so it neither replaces nor duplicates
historical entries. Keep the existing recap in legacy mode (legacy mode removed 2026-10-15).

Compression and branching must use the existing lineage owner rather than
guessing from timestamps. A compression descendant can read ancestor archives
in root-to-tip order through a lazy lineage adapter; parent lookup follows
`SessionDB._session_lineage_root_to_tip()` semantics. Add a bounded page form
under the same owner instead of loading all ancestor entries. Source session
and entry IDs remain part of each locator. Do not copy ancestor archive blobs
into descendants during compaction.

Add archive lineage metadata through `SessionDB`: child session ID, parent
session ID, transition type, and the parent's session-wide `commit_seq` cutoff
owned by A. Take the cutoff from the committed projection-barrier receipt.
Record a compression link only on the CLI's successful compression-session
transition. Add a typed success notification carrying `transition_kind`, resolved
session ID, and parent ID; values are `new`, `resume`, `branch`, and `compression`.
The archive adapter follows compression links only. It must not infer transition
type from a model parent ID. Persist the parent ID as a tombstone reference
without a cascading foreign key so removal can retain an unavailable marker.

Compression links expose entries whose first revision committed through the
cutoff. For each entry, select the latest revision with `commit_seq <= cutoff`;
read sources only through that revision's recorded high-water byte offsets.
Traverse those entries in `entry_seq` order, then descendant entries. Later parent appends remain outside the
descendant's archive view. A missing ancestor produces an unavailable marker;
it must not masquerade as an empty history range. Cache lineage pages within
Spec B's metadata budget. Detect repeated session IDs and show an unavailable
lineage marker instead of following a cycle.

For `/branch`, create a new owned archive and show
`Model context inherited; output capture starts here`. Do not inherit or copy
the parent's UI archive. The parent remains accessible through ordinary resume.
This explicit boundary avoids a second source owner and a large data transfer
during parent deletion. Branch transcript inheritance is outside this series.
Existing model-context branching remains unchanged. The branch success path
must not reuse a pending source or projection from the parent.

If the resolved session has no UI archive, show
`Earlier output is unavailable; capture starts here`. Keep the existing recap
available in session chrome. Start capture for future output. Do not reconstruct
unrecorded UI ordering, reasoning, warnings, or attempts from model messages.
If an archive has an interrupted manifest, show the committed prefix and A's
interrupted marker. Viewport restore metadata is optional across app restarts;
resume begins PINNED at the archived tail. In-app browsing remains anchored.

New-session switching while a producer is active must follow the existing
cancellation/admission gate before the archive changes. If old capture failure
cannot close safely, retain the old recovery state and refuse the switch with
its existing Retry/Stop choices. Do not silently abandon admitted content.

### Behavior table

| Event | Expected |
| --- | --- |
| Resume succeeds | Attach resolved session; bounded tail load; one banner. |
| Resume fails | Preserve current session archive, viewport, and generation. |
| Delayed old callback | Discard UI result; writer retains original ownership. |
| Compression descendant | Read recorded ancestor order lazily; no copied blobs. |
| Branch | Start an owned archive with an inherited-context boundary; preserve parent archive. |
| Older session without archive | Show archive boundary and recap; capture future output only. |

### Tests (6)

- `test_successful_resume_restores_tail_once` — one CLI success notification
  attaches the resolved archive, loads one bounded tail window, and shows one banner.
- `test_failed_resume_preserves_current_reading_state` — failed resolution or
  restore changes neither archive generation nor current viewport. Resume the
  already active session; assert unchanged capture, generation, viewport, pins,
  and admission gate.
- `test_old_session_callbacks_cannot_contaminate_new_session` — delayed
  reads/writes/copy callbacks retain original ownership and cannot mount stale data.
- `test_compression_lineage_is_paged_without_duplicate_history` — a chain
  reads root-to-tip entries lazily and preserves IDs and missing-parent markers.
  Append and revise parent entries after linking; assert the descendant selects
  cutoff revisions and source endpoints and excludes post-cutoff entries.
  Copy/export from the descendant must use the same frozen lineage cutoffs.
  Trigger compression during an active turn with queued parent output; assert
  barrier-before-link ordering, immediate child ownership, one generation change,
  and no wait for turn completion. Abort compression and inject child-transaction
  and post-commit bind failures; assert the defined parent/child recovery states.
- `test_branch_archive_has_independent_content_ownership` — branch starts with
  an explicit boundary; parent appends/deletion cannot change branch-owned output.
- `test_legacy_and_interrupted_sessions_have_explicit_boundaries` — no archive
  yields an unavailable-prefix banner; interrupted capture retains committed output.

## OH-C4 — Enable the completed behavior with an explicit rollback

Superseded 2026-10-15 by spec_output_history_single_mode.md: legacy and paged modes are removed; this rollback no longer exists.

### Problem

The current output panel silently drops earlier turn widgets. Archive capture,
viewport bounds, and cold-history actions must work together before replacing
that behavior by default.

### Fix

After A, B, and C acceptance passes, change the shared policy's default mode
to `"windowed"`. `DEFAULT_CONFIG` derives that default from the same owner.
Existing configs gain the additive key through the current deep merge.
An explicitly configured `legacy` or `paged` value remains authoritative.
Do not modify `.env` or bump the migration version for an additive setting.

Do not silently select legacy mode when the archive cannot open. In windowed
or paged mode, show the storage error and Retry action before accepting new
content-producing input. Users can explicitly choose legacy mode on the next
app start. State that legacy mode retains existing turn deletion and does not
capture new recoverable history. Preserve archived records during mode changes.

Verify the complete user path at 80×24 and 160×48: stream mixed content, scroll
back during active output, resize, jump from a plan to a cold tool, inspect/copy,
return to live, resume, and branch. Run with normal and reduced motion, keyboard
navigation, and one alternate skin. Use synthetic content only. Capture evidence
through the Textual launcher already used by the app; do not use the unsupported
Ink launcher as acceptance evidence.

The series must pass Spec B's resource and local latency acceptance before the
default changes. Use the exact policy owner, not a copied budget in this spec.
If acceptance fails, keep windowed mode opt-in, record the failing assertion,
and keep this spec short of IMPLEMENTED. Do not replace numeric assertions
with a claim that the UI feels fast.

Use the existing `docs/spec-workflow.md` reference process after implementation.
Update the output mount-order reference with factual corrections, add a lasting
archive/window contract reference, and link the new owner from `docs/README.md`.
Update TUI skill files and required project-memory mirrors only with verified
APIs, decisions, and evidence. These are implementation completion steps; the
current review task edits only Spec C.

### Behavior table

| Configuration/state | Expected |
| --- | --- |
| No explicit mode after completed rollout | Use windowed capture and loading. |
| Explicit paged mode | Manual history movement with resource bounds. |
| Explicit legacy mode | Existing panel behavior; preserve old archive rows. |
| Archive unavailable | Explicit recovery state; no silent fallback. |
| Rollback | Change mode at next start; preserve data and model history. |
| Resource/performance acceptance fails | Keep automatic mode opt-in. |

### Tests (6)

- `test_default_mode_changes_only_after_complete_rollout` — final shared
  default and derived config agree; explicit modes remain authoritative.
- `test_archive_open_failure_cannot_silently_drop_history` — failed open shows
  Retry and blocks archive-mode input instead of selecting legacy eviction.
- `test_full_long_session_path_preserves_content_and_anchor` — exercise the
  complete user path with cold history, live output, resize, copy, and resume.
- `test_keyboard_and_reduced_motion_keep_history_usable` — navigate cold
  targets and return to live with unchanged focus and content guarantees.
- `test_explicit_rollback_preserves_archive_and_model_history` — reopen in
  paged and legacy modes without rewriting either stored history owner.
- `test_default_windowed_mode_bounds_history_without_config` — start without
  an explicit mode, load long history, and assert recoverable content and B's bounds.

## Implementation order

Implement only after this spec is APPROVED and A/B are IMPLEMENTED.

1. Implement OH-C3 session-generation ownership and lineage/cutoff queries.
2. Implement OH-C1 stable navigation, async plan callers, and cold reveal.
3. Implement OH-C2 bounded detail, copy, and export actions.
4. Run OH-C4 complete-path checks and Spec B's local performance acceptance.
5. Change the default, update verified references/skills, and mark IMPLEMENTED.

## Verification and completion

No production code, tests, or reference files change during drafting.
The proposed layout has six navigation tests, six copy/detail tests, six session
tests, and six rollout tests: 24 total. Use fake delayed readers, temporary
databases, synthetic sources, and mounted Textual tests only where required.

Follow project baseline and verification rules through `scripts/run_tests.sh`.
Include targeted browse, plan, clipboard, output-panel, mount-order, session,
and invariant checks for affected owners. Never run the whole TUI directory.
Record every skipped check. The prior three passing eviction/history checks
do not establish any requirement in this spec.

Rollback requires only an explicit mode change on the next app start. Do not
drop tables, rewrite archive sources, or mutate model conversation history.
Keep A, B, and C independently versioned and update their headers when each
lifecycle transition actually completes.

## Review record

Review passes change this spec only. Performance budgets remain proposed and
unmeasured until Spec B's implementation acceptance runs.

- Pass 1: Fixed 4 HIGH and 1 MEDIUM issues. Defined source-aware locators,
  commit-sequence cutoff revisions, export controls, immutable action snapshots,
  and reveal failure feedback. No findings rejected.
- Pass 2: Fixed 1 HIGH and 1 MEDIUM issue. Defined compression-owner preflight,
  atomic session/link creation, child binding, and lineage-bounded copy snapshots.
  Clarified same-session resume as a no-op. No findings rejected.
- Pass 3: Fresh reviewer reported zero remaining HIGH, MEDIUM, or LOW issues.
  Set status to APPROVED. Implementation and performance acceptance did not run.

## Implementation record — 2026-10-10

Production owners and tests implement OH-C1 through OH-C4. The final complete
resource matrix passes 32 cases and 6,400 movements in 2,505.74 seconds.
Maximum cycle p95 is 301.04 ms warm and 677.84 ms cold; both meet the
policy targets. The matrix includes committed-prefix recovery and cutoff row
geometry. The shared default is `windowed`; explicit `legacy` and `paged`
preserve rollback. Superseded 2026-10-15 by spec_output_history_single_mode.md: legacy and paged modes are removed; this rollback no longer exists. Earlier superseded measurements remain named in the
verification record. Completion time: `2026-10-10T16:59:44Z`.

The final targeted pass reports 666 passed, 34 failed, and 32 skipped. Of those
failures, 24 match the recorded baseline. All 10 new failures pass after fixes
in individual test runs. The whole TUI directory and a third targeted suite run
are excluded by project rules. Resource cases run separately from their 32
opt-in skips in the functional pass.

Portable evidence and exact baseline failures:
`hermes-agent/docs/output-history-c.md`,
`hermes-agent/docs/output-history-c-verification.json`, and
`hermes-agent/docs/output-history-c-results.json`.

Named coverage uses the spec's navigation and rollout test names. Copy ordering
uses `test_copy_all_includes_unmounted_archive_projections_in_order` and
`test_selection_crosses_cold_pages_without_control_marks`. Source ownership uses
`test_raw_and_rendered_copy_use_frozen_sources_after_corrections`. Atomic cutoff
coverage uses `test_compression_lineage_preserves_cutoff_revisions_without_copying_blobs`
and `test_failed_compression_transaction_cannot_end_parent_or_leave_child`.
The complete path covers tail resume, duplicate transition tokens, branch
boundaries, active output, and resize. Interrupted manifests use
`test_interrupted_manifest_keeps_committed_prefix_visible`.

Implementation commit: `1258c0fb187afa153e9603335ad7432667e6e621`. Push verified on `private/feat/textual-migration`
at `2026-10-10T17:01:33Z`. The local spec and handover remain outside the repository.
