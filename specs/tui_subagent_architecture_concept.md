# Textual agent workspace: stage and activity dock

**Status:** APPROVED
**Version:** 0.2
**Date:** 2026-10-17
**Source baseline:** `dev` at `75e526cfb78`
**Authority:** approved stage/dock contracts in SA-2 through SA-12; existing composer, tool, layout, and delegation owners retain their responsibilities under SA-2 and SA-10. No production transfer is implemented.
**Location:** keep this path stable through approval. A separate documentation migration must update incoming links and the concept table before moving it to `docs/`.
**Clause IDs:** a clause is named `SA-<section>`, for example `SA-4` for section 4.
**Template note:** `docs/concept-template.md` sections are merged as follows until approval: Authority and related contracts = the header and section 10; Vocabulary and Model = sections 2 to 4; Lifecycle = sections 3 and 4; Invariants = the "must" statements, named by clause `SA-<section>`; Failure and recovery = the tables in sections 3 to 5; Known drift = section 11. Review and change control, and the changelog, start at version 0.2 (this version: finding fixes from the 2026-10-17 review passes).
**Document type:** Architecture concept, not an implementation spec
**Scope:** Extend the existing Hermes Textual interface
**Implementation approval:** Not requested or granted by this document

The interface gives one agent transcript or file diff the main reading area.
An activity dock keeps other agents visible without dividing every transcript
into a separate pane. The harness owns execution. Changing a view must never
start, stop, pause, or redirect an agent.

This concept defines the stage-and-dock design, the first delivery, and the
boundary between required and future behavior. Runtime and
visual acceptance remain unverified.

## 1. Scope and success criteria

The first delivery adds agent navigation and inspection to the existing
Textual application. It reuses the transcript, composer, tool renderers,
workspace tracker, and delegation controls.

The first delivery must let the user:

- Read the primary agent or a selected child agent in one main stage.
- Find running agents, failures, and requests for input through one dock.
- Inspect applied tool patches and the current workspace diff separately.
- Return to the primary agent without losing a draft or scroll position.
- Request cancellation of a named child without interrupting its siblings.
- Resize the terminal without losing content, focus, or execution state.

An editor, embedded terminal, automatic workspace isolation, temporary splits,
and side-by-side diffs are deferred. The first delivery adds no automatic
merge, rollback, or patch-approval workflow. Existing harness permissions
continue to govern tools. A layout preference must not change permissions.

## 2. Surfaces and ownership

The stage, dock, and composer have separate responsibilities. Selection means
which content the stage shows. Focus means which widget receives keyboard
input. Neither selection nor focus identifies a new message recipient.

| Surface | Responsibility | Must not own |
| --- | --- | --- |
| Stage | Selected transcript or read-only diff | Agent execution or permissions |
| Activity dock | Agent list, state, unread activity, attention | Independent copies of agent status |
| Composer | Draft and submission to the primary agent | Implicit routing to the viewed child |
| Harness | Agent identity, lifecycle, tool execution, cancellation | Widget focus or scroll position |
| Presentation state | Selection, focus, scroll anchors, open views | Claims about unreported execution outcomes |

The stage header displays **To: Primary agent** for ordinary message input.
Viewing a child must not change that recipient. Existing submission behavior,
including primary-agent interruption or queuing, remains unchanged.

`docs/composer-concept.md` owns MODE, KIND, ASSIST, the legend, placeholder,
LOCKED, and "Keys by state". The stage header owns the **To:** label, outside
the composer widget and its assistance surfaces. It remains visible in LOCKED
mode. In bash mode it reads **To: Local shell** until bash mode ends. The
existing composer bash-mode predicate owns detection; see
`docs/composer-concept.md`, MODE axis, BASH row. Reuse that predicate. This label changes no input
route or composer contract (OD-SA-2 resolved).

```text
+--------------------------------------------------+---------------------+
| Viewing: Child A / To: Primary agent             | Agents              |
|                                                  | Primary   Running   |
| Task: inspect parser behavior                    | Child A   Running   |
| Tool calls and output                            | Child B   Failed !  |
|                                                  | Child C   Succeeded |
+--------------------------------------------------+---------------------+
| Message draft                                                         |
+-----------------------------------------------------------------------+
```

The sketch shows surface placement, not fixed cell widths. Section 6 owns
layout behavior.

## 3. Agent identity, events, and lifetime

Agent records must remain available when their views are hidden. Use existing
session and subagent identities. Preserve parent identity for nested agents;
do not use list position or a display name as an execution identifier.

The harness event adapter must update retained state before notifying views.
The stage and dock must consume that same state. A view must not infer success
from silence, elapsed time, a stopped spinner, or disappearance from the
active-agent registry.

| Condition | Required result |
| --- | --- |
| User switches agents | Execution continues; the stage restores the selected agent's view state |
| Stage widget is removed | Execution and retained transcript survive |
| Child completes | Retain its outcome, summary, and transcript for the session |
| Event arrives for an old session | Exclude it from the current session's views |
| Runtime reports a terminal outcome | Later progress must not return the record to Running |
| Event identity is missing | Do not assign the event to the selected agent; log the routing failure |
| Completion cannot be established | Show outcome unavailable; do not invent success or cancellation |

Reuse the existing transcript ordering and generation mechanisms. A future
implementation spec must name the actual event fields and replay behavior.
Do not introduce a second event protocol in the widgets. If a required fact
is absent, identify the producer change before implementing its display.

Textual workers belong to the widget, screen, or app that creates them.
Removing that owner cancels its workers. Agent execution must therefore stay
outside disposable stage and dock widgets. App-owned workers can perform
presentation work, such as loading a diff. See the official
[worker lifetime documentation](https://textual.textualize.io/guide/workers/#worker-lifetime).

Blocking file and Git operations must stay outside the UI event loop. Worker
results must return through the existing Textual message boundary. Rendering
errors must retain the transcript and expose an error state. They must not
cancel agents or close the application.

Closing the application keeps the current harness shutdown behavior. This
concept does not promise that execution survives application exit or restart.

## 4. Execution state and user controls

Agent state describes execution. Activity describes reported work within that
state. Unread content and stopped auto-scroll are separate presentation facts.

| State | Meaning | Allowed following states |
| --- | --- | --- |
| Queued | Harness accepted the task; execution has not started | Running, Cancel requested, Cancelled, Failed |
| Running | Harness reports active execution | Waiting, Cancel requested, Succeeded, Failed, Cancelled |
| Waiting | Harness reports a wait and its reason | Running, Cancel requested, Succeeded, Failed, Cancelled |
| Cancel requested | Presentation state: the UI set it after `interrupt_subagent` returned `True` for that identity; termination is not confirmed | Cancelled, Succeeded, Failed |
| Succeeded | Harness reports successful task completion | None |
| Failed | Harness reports terminal task failure | None |
| Cancelled | Harness confirms cancelled execution | None |

Only show Queued or Waiting when the runtime reports those facts. Producer mapping (proposed, SA-4):

`interrupt_subagent` in
`tools/delegate_tool.py` returns a bool and sets an interrupt flag; it does
not report acceptance. The child result statuses are `completed`, `failed`, `error`,
`timeout` and `interrupted` (`ok` is a tool-trace status, not a child status). Map `completed` to Succeeded; `failed`, `error` and
`timeout` to Failed. Map a terminal `interrupted` result to Cancelled regardless
of whether a parent or user initiated it; do not infer the initiator. Queued and
Waiting stay hidden unless the producer reports their facts. The UI, not the runtime,
creates Cancel requested, and it leaves that state only when a result status
arrives.

A recovered
record without a confirmed state displays **State unavailable** until a
runtime snapshot or retained terminal event resolves it. Unavailable is a
presentation condition, not a successful terminal outcome.

Waiting reasons distinguish rate limiting, retry delay, required input, and
approval when the runtime supports those reasons. A recoverable tool error
does not make the entire agent Failed. A retry after a terminal outcome gets
a new execution identity linked to the previous attempt.

Succeeded does not mean files changed or tests passed. Show changed files and
verification evidence separately. An analysis-only task can succeed without
writing any file.

| User action | Required behavior |
| --- | --- |
| Select an agent | Change stage content only |
| Scroll away from live output | Stop auto-follow for that view; execution continues |
| Activate Follow output | Resume auto-follow and move to the newest output |
| Activate Cancel child | Show the target name and stable identity; request cancellation for that child and its descendants |
| `interrupt_subagent` returns `True` | Show Cancel requested until the runtime reports an outcome |
| Cancellation loses a race with completion | Show the actual terminal outcome |
| `interrupt_subagent` returns `False` | Show the control error; refresh runtime state; do not claim Cancelled. The bool does not distinguish a missing target from an exception; show "Cancellation request failed or target unavailable" |

Cancellation does not revert files already changed. The first delivery must
not offer Pause child or Resume child. Hermes's spawn-pause control blocks
new delegation; it does not suspend running children.

## 5. Workspace changes and diff meaning

The first delivery observes the existing shared workspace. Each agent shows
its reported workspace identity. Shared workspace access is not isolation.
Direct tool writes remain governed by the existing execution policy.

Two diff surfaces have different owners and meanings:

| Surface | Baseline and content | Attribution |
| --- | --- | --- |
| Applied tool patch | Tool-reported before/after change for a completed write | Owning agent and tool-call identity |
| Workspace diff | Current tracked working files compared with the displayed HEAD commit | Aggregate workspace state; not one agent's contribution |

An applied patch appears only after the tool confirms the write. A proposed
or failed patch must carry that outcome and must not appear as an applied
change. If a tool provides no exact patch, show the tool result and a workspace
link. Do not reconstruct an agent-specific patch from aggregate Git output.

Workspace diffs include pre-existing tracked changes. Untracked files appear
as separate file entries; their previews are labelled untracked content.
Binary files show metadata instead of invented text hunks. Renames show old
and new paths. Deleted files remain inspectable in the diff. Outside a Git
repository, show **Workspace Git diff unavailable** and retain tool evidence.

Record the HEAD identity and refresh generation with each workspace result.
If HEAD changes during collection, discard that result and request a fresh
snapshot. Discard results from a previously selected workspace. A workspace
refresh is an observation, not an atomic history of every filesystem write.

Existing file tools serialize guarded writes to the same path. Their stale
content checks can warn while allowing the write. These checks do not provide
a transaction or prevent every overwrite. Shell commands and external editors
can also change files outside those guarded paths.

The dock and tool result must expose reported stale-write warnings. A warning
must not be described as a prevented conflict or an automatic merge. The UI
must not silently retry, overwrite, or roll back a file. Stronger conflict
prevention or isolated workspaces require a separate harness spec.

The existing owners are
[file coordination](../tools/file_state.py),
[file tools](../tools/file_tools.py), and
[workspace tracking](../hermes_cli/tui/workspace_tracker.py).
The file-tool write path owns actual write behavior, including whether a
warning blocks a write.

## 6. Responsive layout

Extend the existing
[PaneManager](../hermes_cli/tui/pane_manager.py).
Keep one layout resolver. Do not copy its breakpoints into the dock, stage,
or stylesheet as independent rules.

The stage receives the remaining content rectangle after the composer,
headers, borders, and dock are allocated. A percentage of terminal width is
not a readability guarantee. Unified diffs support narrow terminals through
horizontal scrolling; they do not guarantee that every code line fits.

| Available space | Layout behavior |
| --- | --- |
| Existing side-pane eligibility and stage minimum both hold | Show stage and side dock |
| Side dock would violate the stage minimum | Use the compact bottom dock |
| Terminal height violates the existing minimum | Disable side dock; use a one-row activity summary |
| Chrome leaves no usable content row | Show a terminal-too-small view; retain drafts and execution |

Evaluate minimums against actual content space, not the outer terminal alone.
Reuse the existing thresholds by name: `PaneManager.MIN_CENTER_W` (80,
`pane_manager.py`), `PaneManager.MIN_HEIGHT` (20) and `THRESHOLD_PANES_OFF` (120, `resize_utils.py`),
`PaneManager.HYSTERESIS` (2) and `THRESHOLD_MIN_HEIGHT` (8, `resize_utils.py`, the MinSizeOverlay trigger). `MIN_CENTER_W` drives the stage minimum, `THRESHOLD_PANES_OFF` drives side-pane eligibility, `MIN_HEIGHT` drives the one-row summary, and `THRESHOLD_MIN_HEIGHT` drives the terminal-too-small view. The dock is a new surface inside
`PaneManager` geometry. OD-SA-3 resolves the dock to existing right-pane geometry. If another right-pane
view occupies that slot, retain that view and use the compact dock; do not
replace it automatically or add a pane slot. A hard content
minimum overrides hysteresis when keeping the old layout would hide controls.

The compact dock summarizes running agents, attention, and unread activity.
It opens the same searchable agent list as the side dock. It must not require
one tab per agent. The list supports more than nine agents, stable ordering,
and nested parent labels. Order the primary agent first, then children by
creation order. State changes must not reorder the selected row.

Resizing preserves the selected agent, composer draft, scroll anchor, and
logical focus. If a focused dock disappears, move focus to its compact
replacement. Restore selection by identity, not the previous row number.

This concept follows PaneManager for pane geometry and adds no second copy of
its thresholds.

## 7. Keyboard and attention behavior

Escape precedence. The app handles Escape in this order
(`hermes_cli/tui/services/keys.py`, `dispatch_key`): undo prompt, modal,
assist overlay, side-pane focus return to the composer (the R2 branch, active
whenever the focused pane is not the center), browse mode, interrupt overlay,
then `cli.agent.interrupt()` while an agent runs. `docs/composer-concept.md`
("Keys by state", Esc row) owns the composer meaning of Escape. The agent list
and stage diff own their local Escape actions before pane-focus return or
agent interruption. Route those view actions explicitly in `dispatch_key`
after existing undo, modal, and assist-overlay handling, and before its R2
pane-focus branch. A consumed view action stops the event and returns.
Do not depend on widget-binding order. A nonempty agent filter clears first;
otherwise the list closes and restores prior focus. Stage diff returns to the
previous transcript. Existing higher-priority handlers keep their order.
The implementation spec must name mounted tests proving that none of these
local Escape actions interrupts an agent or reaches the R2 branch.
This concept changes no Escape meaning in the composer.

Keep the existing Hermes bindings. In particular, do not repurpose function
keys, Alt-digit pane selection, file completion, or application interrupts.
Textual routes input through focus and binding priority; see its
[input documentation](https://textual.textualize.io/guide/input/#bindings).

Expose named actions through the existing command interface: **Show agents**,
**Show primary agent**, **Show workspace changes**, **Follow output**, and
**Cancel child**.
The implementation spec must name the existing command registration owner.
The first delivery requires no new global shortcut.

| Input context | Keys | Behavior |
| --- | --- | --- |
| Composer | Text and existing submit keys | Preserve existing editing and submission |
| Existing browse mode | Tab, Shift+Tab, Enter | Preserve existing tool navigation |
| Agent list search | Printable characters | Filter by displayed name, task, or identity |
| Agent list | Up, Down | Move selection without changing execution |
| Agent list | Enter | Open selected transcript and focus its stage |
| Agent list | Escape | Clear a nonempty filter; otherwise close the list and restore prior focus |
| Stage diff | Escape | Return to the previously viewed transcript |
| Agent list, selected child | Cancel child action | Show the selected name and identity, then request cancellation of that subtree; disable for primary, terminal, or unavailable targets |
| Other contexts | Tab, Shift+Tab, Enter, Escape | Preserve existing widget behavior |

Opening a command interface records the prior focus for restoration. Do not
bind plain Z globally. Typing Z in the composer must insert text.

Background events must not steal focus or switch the stage. The dock shows
explicit text for failures and required input. Icons and color supplement that
text. Reduced-motion mode replaces continuous spinners with static state.

Attention and unread content are separate. Opening an agent acknowledges its
attention marker. Reaching the live end clears its unread marker. New failures
or requests for input create new attention. Successful completion remains
visible in the list without an automatic modal or stage switch.

## 8. Rendering, history, and performance

Reuse the existing transcript and tool rendering path. Agent selection is a
workspace concern above the existing PHASE × KIND × DENSITY contract. The
stage and dock must not introduce new tool phases or density values.

Hidden views retain their records but do not need continuous widget updates.
Batch presentation updates through the existing streaming path. Preserve all
retained transcript content and terminal outcomes; do not discard events to
make a spinner smoother. Use existing history storage and paging policies.

When output is unavailable or truncated, label the gap. Restore scroll using
an existing content anchor where available. If the anchor no longer exists,
show the nearest retained content and disclose the missing history.

Performance acceptance must use a declared terminal size, agent count, output
rate, transcript size, and input-latency target. Those measured limits belong
in the implementation spec. This concept makes no verified throughput claim.

The existing
[tool concept](../docs/concept.md) owns tool rendering.
Changes to the tool concept follow its approval rule in `.claude/CLAUDE.md`;
this concept does not edit it.

## 9. Deferred views

Temporary peeks and side-by-side diffs require a later layout spec. The first
delivery must work without either feature.

A future peek must open through an explicit action. Completion must not close
a focused or pinned peek. Closing a peek affects only presentation. A resize
can collapse an unsupported split while preserving its selected content.

Split eligibility must depend on each pane's usable columns and rows. The
later spec must define minimums and fallback order. Do not reuse a
30-percent pane claim (from an earlier draft, not retained) or a fixed
terminal-width threshold as proof of fit.

An editor or embedded terminal requires separate input ownership, save,
subprocess, and concurrent-write contracts. Isolated workspaces require a
separate integration and conflict policy. None is implicit in stage selection.

## 10. Existing integration owners

These source anchors identify reusable behavior. They do not establish that
all proposed behavior already exists or passes tests.

| Concern | Existing source anchor | Proposed use |
| --- | --- | --- |
| App composition and bindings | `hermes_cli/tui/app.py`, `HermesApp.BINDINGS` | Add surfaces without replacing input behavior |
| Layout | `hermes_cli/tui/pane_manager.py`, `PaneManager` | Resolve geometry and resize state |
| Delegation control | `tools/delegate_tool.py`, `list_active_subagents`, `interrupt_subagent` | Read live identity and request cancellation |
| Delegation events | `tools/delegate_tool.py`, `_build_child_progress_callback` | Route activity by stable child identity |
| Retained transcript | `hermes_cli/tui/services/transcript.py`, `TranscriptService` | Reuse ordering, generation, and history boundaries |
| Nested tool display | `hermes_cli/tui/services/tools.py`, `handle_subagent_event` | Preserve existing child tool rendering |
| Workspace observation | `hermes_cli/tui/workspace_tracker.py`, `WorkspaceTracker`, `GitPoller` | Read aggregate file state |
| File coordination | `tools/file_state.py`, `lock_path`, `check_stale` | Describe actual guarded write behavior |

The active-agent registry removes completed records. It is not a history
store. The stage must retain completed outcomes through the transcript/state
owner before relying on registry refreshes.

## 11. Decision record and implementation dependencies

These decisions resolve concept behavior under the user's approval to fix all
findings. They authorize document edits only.

- OD-SA-1: SA-4 owns status mapping and the generic cancellation-failure text.
  Queued and Waiting require producer facts; absent facts never block showing
  known Running or terminal outcomes. The implementation spec must provide
  retained terminal delivery before registry removal can erase that outcome;
  an absent terminal event displays State unavailable, never success.
- OD-SA-2: SA-2 places recipient text in the stage header. Existing composer
  mode and routing owners remain unchanged; no composer amendment is needed.
- OD-SA-3: SA-6 reuses right-pane geometry and falls back to the compact dock
  when another right-pane view occupies the slot.
- OD-SA-4: SA-7 exposes Cancel child through the existing command interface
  for the selected child. No new global key is required.

Runtime event field names, retention storage, and concrete command registration
belong to the bounded implementation specs in SA-12. Those specs must name
producer changes and source owners before implementation. No behavior choice
is delegated to an implementer through these four decisions.

## 12. Acceptance cases and delivery order

These are proposed test names and assertions, not tests written or executed.
Each implementation spec must assign its cases to the relevant test files.

| Proposed test | Clause | Required assertion |
| --- | --- | --- |
| `test_view_switch_preserves_primary_message_recipient` | SA-2 | Child selection leaves draft and submission target unchanged |
| `test_hidden_agent_continues_execution` | SA-3 | Removing its stage widget does not cancel the child |
| `test_terminal_outcome_survives_late_progress` | SA-3 | Late progress cannot replace the recorded terminal outcome |
| `test_old_session_event_cannot_change_current_stage` | SA-3 | Old generation events do not update current content |
| `test_cancel_child_does_not_interrupt_sibling` | SA-4 | Only the selected child subtree receives the request |
| `test_cancel_request_waits_for_runtime_outcome` | SA-4 | Accepted cancellation stays pending until a terminal report |
| `test_completion_race_preserves_actual_outcome` | SA-4 | A completed task is not relabelled Cancelled |
| `test_analysis_success_does_not_claim_file_changes` | SA-4 | Successful analysis reports no invented patch or verification |
| `test_workspace_diff_does_not_claim_agent_authorship` | SA-5 | Pre-existing and sibling changes remain aggregate workspace content |
| `test_stale_write_warning_does_not_claim_prevention` | SA-5 | Warning display does not claim that a write was blocked |
| `test_resize_preserves_draft_selection_and_anchor` | SA-6 | Width and height transitions retain user context |
| `test_agent_list_supports_more_than_nine_agents` | SA-6 | Search and selection reach every retained agent |
| `test_background_failure_does_not_steal_focus` | SA-7 | Failure creates attention while preserving composer focus |
| `test_existing_input_bindings_remain_available` | SA-7 | Composer, browse, file completion, and pane bindings retain their behavior |
| `test_completed_agent_remains_inspectable` | SA-10 | Registry removal does not remove retained transcript or outcome |
| `test_stale_workspace_result_cannot_replace_current_diff` | SA-5 | Changed HEAD or workspace selection rejects obsolete results |

Split implementation into bounded specs before writing code. Do not turn this
cross-system concept into one combined implementation spec.

1. Specify event-to-state mapping, retention, and cancellation semantics.
   Identify missing producer facts and verify the existing runtime controls.
2. Specify stage, dock, composer boundaries, and responsive layout. Use recorded
   events to verify navigation before connecting live execution.
3. Specify diff attribution and workspace refresh behavior. Reuse the existing
   file tools and tracker; keep stronger write isolation separate.
4. Run targeted Textual checks and visual acceptance for each approved spec.
   Add runtime performance measurements under the declared test workload.
5. Review temporary splits only after the first delivery meets its acceptance
   cases. Keep editors and workspace isolation under separate approval.

The next deliverable is an implementation spec, not production code. This
concept remains DRAFT until review closes its behavior and ownership findings.
Concrete APIs and runtime verification belong to its implementation specs.

## 13. Review and change control

Review findings and cumulative pass counts live in the
[continuation plan](2026-10-17-spec-review-continuation-plan.md). Approval adopts
the proposed contracts in SA-2 through SA-12; it authorizes no production edits.
Existing owners retain the responsibilities assigned to them in SA-2 and
SA-10. A behavior or ownership change returns this concept to DRAFT and needs
explicit user approval before the contract is adopted. Implementation specs
must cite this concept and the retained owners rather than copy contracts.

## 14. Changelog

- 2026-10-17, v0.2: resolve OD-SA-1 through OD-SA-4; define stage-header
  recipient text, existing right-pane placement, cancellation mapping and
  action, and explicit Escape dispatch without assuming binding order.

## Review closure — 2026-10-17

Pass 12 reports zero findings in the fix and shared-contract scope. Production implementation and runtime acceptance remain unverified.
The [continuation record](2026-10-17-spec-review-continuation-plan.md) owns review evidence.
