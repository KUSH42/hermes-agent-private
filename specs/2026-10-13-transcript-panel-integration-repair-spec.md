# Transcript — Panel Integration Repair Spec

**Status:** IMPLEMENTED
**Implementation:** complete <!-- not started | partial | complete -->
**Acceptance:** passed <!-- unverified | partial | passed | failed; set from evidence, not from Status -->
**Date:** 2026-10-13
**Branch base:** `feat/textual-migration`
**Addresses:** `handover.md` (commit `ce152470c08`), "Transcript panel integration handover"
**Test file:** `tests/tui/test_transcript_panel_integration.py`
**Estimated tests:** 33

---

## Summary

In `windowed` output history, the archive window paints every assistant body.
The window does not know which message panel owns a body. It mounts prose,
reasoning, and tool views as siblings of the message panel in `OutputPanel`.
The message panel stays empty, and the tool output appears twice. This spec
gives each message shell, reasoning region, tool panel, and replayed body one
owner. The owner is derived from archive identities (`turn_id`,
`parent_entry_id`, `entry_seq`), so live output, unloading, cold replay, and
session resume produce the same grouping and order.

This spec does not authorize implementation. Implementation starts only after
the status is `APPROVED` and the user asks for it.

Review loop completed on 2026-10-13. Fresh pass 10 reports 0 HIGH, 0 MEDIUM,
and 0 LOW findings. Implementation is committed locally at `ddd847290d4`.
Combined verification passes: 454 passed, 1 skipped in 95.18 seconds.
All three retained failures are fixed. Both terminal sizes pass wheel, keyboard,
anchor, visibility, streaming, completion, cold reload, and resume checks.
Required lint has 39 diagnostics identical to HEAD. See
`docs/transcript-panel-integration.md` for evidence, the skip, and limits.
U1 is verified; U2 remains unknown. O2 remains outside scope.

### Terms

- Archive entry: one row of the transcript archive (`hermes_state.py`). It has
  an `entry_id`, a `kind`, and the three identity fields above.
- Archive view: the passive widget that paints one archive entry from stored
  data. The class is `HistoricalEntry` (`transcript/replay.py:251`); its text
  rows are `HistoricalSegment` children. `TranscriptWindowController` mounts
  and removes archive views as the user scrolls. An archive view has no
  producer and no live state.
- Live widget: a widget that a producer writes during a turn, for example
  `MessagePanel`, `ToolPanel`, and `ReasoningPanel`.
- Message shell: the container of one turn's assistant output. Live:
  `MessagePanel`. Cold: `HistoricalTurn` (TPI-5).

### User decisions (2026-10-13)

The user gave these decisions in the session of 2026-10-13. They do not set
the status to `APPROVED`; the review loop sets that status (`AGENTS.md`,
"Specs").

| Item | Decision |
| --- | --- |
| OD-1 | Approved: reasoning uses the archive view in live and cold states. |
| OD-2 | Store the header text in the archive. TPI-5 defines the storage. |
| OD-3 | Fix the empty prose entries in this spec. TPI-8 defines the fix. |
| OD-4 | Approved: the D1, D2, and D3 doc changes, which include the `docs/concept.md` clause change. TPI-9 defines the text. |
| A1 | Approved: a new reasoning region starts expanded. |

---

## Evidence

### Reproduction (2026-10-13, commit `ce152470c08`)

One mixed turn ran through the real producer entry points of `HermesApp`
(`echo_user_message`, `open_reasoning`, `append_reasoning`, `close_reasoning`,
`write_output`, `flush_output`, `start_tool_call`, `append_tool_output`,
`complete_tool_call`) under `run_test`, at 80×24 and 160×48. Both sizes gave
the same tree. The scratch script is not in the repository.

Rendered `OutputPanel` children at 80×24 (heights in rows):

```
UserMessagePanel            h=2  entries=[user]
  HistoricalEntry           h=1  kind=user seq=1            <- hosted, correct
HistoricalEntry             h=2  kind=reasoning seq=2       <- detached reasoning
HistoricalEntry             h=1  kind=prose seq=3           <- detached prose
HistoricalEntry             h=0  kind=prose seq=4           <- empty entry
HistoricalEntry             h=5  kind=tool seq=5 (header)   <- tool copy 1
HistoricalEntry             h=1  kind=prose seq=6
HistoricalEntry             h=0  kind=prose seq=7           <- empty entry
MessagePanel                h=7  entries=[reasoning only]
  TitledRule                h=0                             <- header never shown
  ToolPanel                 h=5  entries=[tool]             <- tool copy 2
  CopyableBlock (response)  h=0                             <- empty message body
RangeSpacer, PageControl    h=0                             <- below messages, correct
```

`history_window.body_hosts` held one key: the user entry. Every assistant view
had `parent is OutputPanel`.

### Facts, inferences, and unknowns

| ID | Class | Statement |
| --- | --- | --- |
| F1 | Fact (reproduced) | Assistant prose, reasoning, and tool views mount in `OutputPanel`, not in the turn's `MessagePanel`. |
| F2 | Fact (reproduced) | The tool body renders twice: one headered `HistoricalEntry` and one live `ToolPanel`. |
| F3 | Fact (reproduced) | `MessagePanel._history_entries` holds only the first entry of the turn. |
| F4 | Fact (code) | With the archive enabled, `open_reasoning` and `append_reasoning` return before they touch `MessagePanel` (`services/tools.py:549`, `:564`). No live `ReasoningPanel` exists. |
| F5 | Fact (code) | Archive entries carry `turn_id`, `parent_entry_id`, and `entry_seq` (`hermes_state.py:695`, `SELECT e.*`). `entry_seq` followed chronological order in the reproduction. |
| I1 | Inference | F2 occurs because `ToolPanel._body_pane` is created in `compose` (`tool_panel/_core.py:288`), after `bind_widget` reads it (`services/stream_ingress.py:725`). |
| I2 | Inference | A reasoning run with more than one paragraph renders one toggle per paragraph. `ArchiveParser.new_entry` reserves one child entry per paragraph (`transcript/parser.py:162`), and `HistoricalEntry.compose` gives each a toggle (`transcript/replay.py:384`). Not reproduced. |
| U1 | Unknown | In the reproduction, `complete_tool_call` logged `no view for call-1`. The script may have passed a wrong `attempt` value. Live tool completion inside the integrated panel is therefore unverified. Step 1 of the implementation order resolves U1 before any code change. |
| U2 | Unknown | The link between this defect and upstream gap recovery (handover, paragraph 1). Not examined. |
| U3 | Unknown | Live terminal appearance. No PTY check ran. |
| O1 | Fact (reproduced 2026-10-13) | Two prose entries have zero height (seq 4 and 7). Each uses one widget reservation. Cause: a blank line in assistant text commits an empty paragraph, and `ArchiveParser.commit_paragraph` reserves an entry for it (`transcript/parser.py:213-220`). `project` with empty text writes no segment. A second run with the input `para one\n`, `\n`, `para two\n` gave three prose entries; the middle one had `sealed == 1`, `segment_count == 0`, and height 0. TPI-8 fixes O1. |
| O2 | Observation | Archive views have no vertical gap between paragraphs. `HistoricalEntry` has no margin rule, and the blank entry has height 0. Not fixed in this spec; TPI-8 does not change the rendered rows. |

### Contracts used

- `docs/reference_output_panel_mount_order.md`, "Archive mode": "The top
  spacer, historical entries, bottom spacer, and session chrome precede the
  live anchor." This spec keeps that clause. The same file, table row
  `MessagePanel`, states `output.mount(mp, before=output._live_anchor())`.
- `docs/output-history-c.md`, "Contract owners": "`ArchiveLocator` carries
  source session, entry, source offset, segment, and revision." and "Resume
  loads the latest bounded page and adds one banner."
- `docs/streaming-concept.md`, I-1: "Only
  `ResponseFlowEngine.commit_paragraph` … may invoke `write_inline` or
  `write_with_source` on a prose log." This spec adds no prose-log writer.
  Archive views use `HistoricalSegment`, which is not a prose log.
- `docs/concept.md`, "User overrides": "User input that overrides a resolver
  is recorded on `ToolCallViewState`, not on the widget that received the
  keypress." TPI-2 keeps the live `ToolPanel` and its view-state unchanged.
- `docs/renderers-concept.md`, "Swap semantics (`_swap_renderer` in
  `tool_panel/_completion.py`)". TPI-2 keeps `_history_renderer_owned`
  (`_completion.py:458`) as the signal that the renderer owns the body.

### Contract drift (doc changes approved 2026-10-13; see TPI-9)

- D1: `docs/concept.md`, "Persistence and scrollback semantics", states "The
  cube is in-session only. View-state is not durable across restarts". The
  archive already stores `user_kind_override` and `user_collapse_override`
  (`services/transcript.py:1334`) and replays tools after restart
  (`transcript/replay.py:351`). The doc and the code disagree. The user
  approved the clause change on 2026-10-13.
- D2: `docs/reference_output_panel_mount_order.md` row `MessagePanel` states
  `before=output._live_anchor()`. `output_panel.py:591` mounts
  `after=last_ump`. The doc is stale for this row.
- D3: `docs/streaming-concept.md` does not state that windowed mode bypasses
  the live `ResponseFlowEngine` (`services/io.py:158`) and parses through
  `ArchiveParser`. The doc has no clause for the archive path.

---

## Ownership model

This table is the owner of the ownership rules. The issue sections cite it.

| Region | Identity | Owner (mount parent) | Order key |
| --- | --- | --- | --- |
| User message | entry with `kind == "user"` | `UserMessagePanel` (live) or `OutputPanel` (cold). Unchanged. | `entry_seq` |
| Message shell | `turn_id` | Live: the `MessagePanel` tracked for that turn. Cold: one `HistoricalTurn` per `turn_id` (TPI-5). Parent is `OutputPanel`. | lowest mounted `entry_seq` of the turn |
| Reasoning region | entry with `kind == "reasoning"` | The message shell of its `turn_id`. | `entry_seq` |
| Reasoning paragraph or code | entry with `parent_entry_id` equal to a reasoning entry and `metadata.channel == "reasoning"` | The view of the parent reasoning entry (TPI-3). | `entry_seq` |
| Tool panel | entry with `kind == "tool"` | Live: the `ToolPanel` in the message shell; its body pane hosts the archive view (TPI-2). Cold: one headered `HistoricalEntry` in the message shell. | `entry_seq` |
| Prose, code, media | every other entry with a `turn_id` | The message shell of its `turn_id`. | `entry_seq` |
| Entry without a turn | `turn_id IS NULL` (status, bash, session chrome) | `OutputPanel`. Unchanged. | `entry_seq` |

`entry_seq` is the single owner of chronological order. No widget attribute
and no mount-time order replaces it.

Subagent child entries (`parent_entry_id` equal to a tool entry) keep the
current behavior. They are outside this spec.

---

## TPI-1 — The message shell owns the bodies of its turn

### Problem

`TranscriptWindowController.reconcile` mounts a view into a registered body
host, otherwise into `OutputPanel` (`transcript/window.py:487-504`).
`bind_turn_entry` marks the message panel as a shell and registers no host
(`services/transcript.py:1289-1303`):

```python
entries = getattr(widget, "_history_entries", {})
# Archive views own individual prose ranges; the turn shell owns one identity.
if not entries or entry_id in entries:
    entries[entry_id] = self._entries[entry_id]["revision"]
widget._history_entries = entries
widget._history_shell_only = True
```

Result: F1 and F3. The response header (`TitledRule`) also stays hidden,
because only the live engine path calls `show_response_rule`
(`widgets/output_panel.py:678`, `widgets/renderers.py:691`).

### Fix

1. Add `self.turn_hosts = {}` (`turn_id -> weakref`) to
   `TranscriptWindowController.__init__` (`transcript/window.py:86`).
2. Add `TranscriptWindowController.mount_turn(turn_id, shell)`. It stores
   `weakref.ref(shell)` in `turn_hosts` and calls `schedule()`.
3. In `TranscriptService.track_message` (`services/transcript.py:1282`), after
   the widget is recorded, call `self._post(controller.mount_turn, self.turn_id, widget)`
   when `self.turn_id` is not `None` and the controller exists.
   Host registration and scheduling run on the application thread, not the
   deferred capture worker. Capture the turn identity before posting.
4. Add one function, `TranscriptWindowController.host_for(descriptor)`. It is
   the only place that selects a mount parent. It returns `(parent, header)`.
   `parent is None` means "wait" (TPI-2).

```python
def host_for(self, descriptor):
    """Owner of archive mount placement. See the spec's ownership model."""
    entry_id, metadata = descriptor["entry_id"], descriptor["metadata"]
    turn_id = descriptor.get("turn_id")
    cold = self.cold_turns.get(turn_id)
    if descriptor["kind"] != "user" and cold is not None and cold.is_attached and self.turn_has_views(turn_id):
        region = descriptor.get("parent_entry_id")
        parent = self.views.get(region)
        if region in self.page_entry_ids and metadata.get("channel") == "reasoning" and parent is not None and parent.is_attached and cold in parent.ancestors:
            return parent, False
        if region in self.page_entry_ids and metadata.get("channel") == "reasoning":
            return None, False                     # wait for region preparation
        return cold, True
    shell_ref = self.body_hosts.get(entry_id)
    shell = shell_ref() if shell_ref is not None else None
    if shell is not None and shell.is_attached:
        body = resolve_body(shell)
        if body is not None and body.is_attached:
            return body, False
        if not self.body_has_composed(entry_id):
            return None, False                     # TPI-2; wait for compose
    region = descriptor.get("parent_entry_id")
    if region in self.page_entry_ids and metadata.get("channel") == "reasoning":
        parent = self.views.get(region)
        if parent is not None and parent.is_attached:
            return parent, False                   # TPI-3
        return None, False                         # wait for region preparation
    turn_id = descriptor.get("turn_id")
    if turn_id is not None and descriptor["kind"] != "user":
        return self.turn_host(turn_id), True       # live shell, else TPI-5
    return self.panel, True
```

`page_entry_ids` is the set of IDs in the current descriptor page, not retained
views. `body_has_composed` reads controller lifecycle state set when a bound
body first attaches. Reset that state when replacing or clearing the binding.
An in-page parent pending preparation causes the child to wait; parent absence
from `views` alone never authorizes a continued label.
For region-preparation waiting, finish or retry parent preparation before
processing the child; do not schedule through a tool shell refresh. Only the
uncomposed-tool wait uses `shell.call_after_refresh`.

5. `turn_host(turn_id)` is a synchronous lookup. It returns an attached cold
   shell that contains views before considering an attached live shell.
   Otherwise it returns the attached live shell or an already prepared cold
   shell. It returns `None` when neither exists. TPI-5 prepares cold shells
   before host selection; `host_for` never reserves or mounts a shell.
6. Replace the two host lookups in `reconcile` (`window.py:368-369` and
   `:449-452`) and the mount branch (`:485-504`) with `host_for`. Call
   `host_for` again after every `await` that precedes the mount (TPI-6).
7. Mount position inside a message shell: mount the view before the first
   child whose order key is greater than the view's `entry_seq`. The order key
   of a child is `child.descriptor["entry_seq"]` for a `HistoricalEntry`. For a
   live widget with `_history_entries`, the key is the `entry_seq` of its entry
   in the current descriptor page; a live widget whose entry is not in the page
   has no key and is skipped. If no child has a greater key, mount before
   `shell._response_block` for a `MessagePanel`, and at the end for a
   `HistoricalTurn`.
8. Mount position of entries whose parent is `OutputPanel` (existing code,
   `window.py:490-504`): unchanged. The existing walk to the `OutputPanel`
   child already places a view relative to a nested view's shell.
9. When the first view mounts into a live `MessagePanel`, call
   `shell.show_response_rule()` once.
10. In `bind_turn_entry`, record every committed entry of the turn in
    `widget._history_entries`. Delete the condition
    `if not entries or entry_id in entries:` and its comment.
    In both `track_message` and `bind_turn_entry`, remove the outer
    `projection_kind` restriction for entries with a matching non-null
    `turn_id`. Preserve that restriction for the null-turn fallback. Include
    tool entries without `projection_kind` and the reasoning root.

### Behavior table

| Entry | Live shell attached | Result |
| --- | --- | --- |
| prose, `turn_id` = T | yes | View mounts inside the `MessagePanel` of T, ordered by `entry_seq`. |
| prose, `turn_id` = T | no | View mounts inside `HistoricalTurn` of T (TPI-5). |
| status, `turn_id` NULL | n/a | View mounts in `OutputPanel`. Unchanged. |
| user | n/a | View mounts in `UserMessagePanel` or `OutputPanel`. Unchanged. |

### Acceptance criteria

- AC-1.1. Precondition: `HermesApp` from `make_app` in
  `tests/tui/test_transcript_rollout.py`, empty store, size 80×24. Action: one
  mixed turn through the nine producer entry points named in "Evidence".
  Result: every view whose descriptor has the turn's `turn_id` and
  `kind != "user"` has the turn's `MessagePanel` in `ancestors`; no
  `HistoricalEntry` with that `turn_id` is a direct child of `OutputPanel`.
  Failure: any such view has `parent is OutputPanel`. Verification: Pilot
  (`run_test`), 80×24 and 160×48, evidence in the test log.
- AC-1.2. Same fixture. Result: the `entry_seq` values of the shell's children
  that have an order key are strictly increasing in DOM order. Failure: one
  inversion.
- AC-1.3. Same fixture. Result: `TitledRule` of the shell has class `visible`
  after the first view mounts. Failure: class absent.
- AC-1.4. Terminal appearance at 80×24 and 160×48: unverified until a tmux
  PTY check records terminal type, size, and OS.

### Tests (3)

- `test_mixed_turn_keeps_bodies_in_owning_panels` — asserts AC-1.1 and AC-1.2
  at both sizes. Matters because detached bodies leave empty message borders.
  Record registration thread identity and assert application-thread
  registration with no archive admission failure when `controller.task is None`.
- `test_message_shell_tracks_every_turn_entry` — asserts
  `MessagePanel._history_entries` equals the set of committed entries of the
  turn. Matters because unload safety (TPI-6) reads this set.
  Include the reasoning root and a committed tool entry with no output and
  no `projection_kind`. Assert the live tool receives its chronological key.
- `test_message_shell_header_shows_on_first_archive_view` — asserts AC-1.3.
  Matters because the archive path bypasses the engine that showed the header.

---

## TPI-2 — The live tool panel hosts its archive body

### Problem

`bind_widget` reads the body container at bind time
(`services/transcript.py:1312-1318`):

```python
body = getattr(widget, "_body_pane", None)
...
if controller is not None and body is not None:
    controller.mount_body(entry_id, body)
```

`StreamIngress._project_one` calls `bind_widget` directly after the
`start_tool_call` callback (`services/stream_ingress.py:722-725`).
`ToolPanel._body_pane` is `None` until `compose` runs
(`tool_panel/_core.py:257`, `:288`). No host is registered, and the window
mounts a headered tool view in `OutputPanel` (F2, I1).

### Fix

1. Move the three-branch body lookup from `bind_widget`
   (`services/transcript.py:1312-1316`) into one function,
   `resolve_body(shell)`, in `hermes_cli/tui/transcript/live.py`. It returns
   the body container or `None`. `bind_widget` no longer reads the body.
2. `bind_widget` calls `controller.mount_body(entry_id, widget)` for every
   widget for which the old code could produce a body: a widget with a
   `_body_pane` attribute, a `UserMessagePanel`, or a `BashOutputBlock`.
   `body_hosts` now stores a weak reference to the shell, not to the body.
3. `host_for` resolves the body at reconcile time (TPI-1, step 4).
4. Wait rule: when the shell has never composed its body and `host_for`
   returns `(None, False)`, `reconcile` skips the
   entry, mounts no view for the entry, and calls
   `shell.call_after_refresh(self.schedule)` once per pass. The shell is
   attached, so one refresh composes the body. The window never mounts a
   fallback view in `OutputPanel` for an entry that has an attached shell.
   Track whether the body has composed. If a previously composed body is
   detached, select the message shell with `header=True` instead of waiting.
   `host_for` checks the resolved body's attachment, not only the shell's.
   After every host change, recheck renderer ownership before reading or
   mounting a body. Renderer-owned bodies receive no archive view.
5. Run `host_for` before renderer suppression. Suppress the archive view only
   when the selected parent is the attached resolved live body and
   `getattr(parent, "_history_renderer_owned", False)` is true. Ignore the
   flag when the selected parent is a message shell or cold shell. Apply
   this condition after every yield. A selected renderer-owned live body
   gets no archive view.

### Behavior table

| Shell state | Body | Result |
| --- | --- | --- |
| attached | not composed | Skip the entry; schedule one pass after refresh. |
| attached | composed, not renderer-owned | Mount the view with `header=False` in the body. |
| attached | composed, renderer-owned | Mount no view; count `host.size.height` rows. Unchanged. |
| detached or collected | n/a | Use the turn rule of `host_for`: headered view in the message shell. |

### Acceptance criteria

- AC-2.1. Fixture of AC-1.1. Action: the mixed turn, with the tool call driven
  to DONE through `complete_tool_call` with the view's real `attempt` value
  (U1). Result: exactly one widget in `OutputPanel` shows the tool output text;
  `history_window.body_hosts` has the tool entry; no headered `HistoricalEntry`
  with `kind == "tool"` exists while the `ToolPanel` is attached. Failure: two
  widgets contain the output text. Verification: Pilot, both sizes.
- AC-2.2. Precondition: `ToolPanel` constructed and bound before `compose`.
  Action: one reconcile pass, then one refresh, then one pass. Result: the
  first pass mounts nothing for the entry; the second mounts one view in the
  body pane. Failure: a view with `parent is OutputPanel` or a message shell.

### Tests (2)

- `test_tool_output_renders_once_in_live_panel` — asserts AC-2.1. Matters
  because a duplicate tool body doubles the output and the widget budget.
- `test_tool_body_bound_before_compose_waits_for_host` — asserts AC-2.2.
  Matters because bind runs before compose on the real ingress path.

---

## TPI-3 — One collapsible region for each reasoning run

### Problem

`ArchiveParser.new_entry` reserves one entry per reasoning paragraph, with
`parent_entry_id` set to the first reasoning entry and `channel` copied
(`transcript/parser.py:157-168`). `HistoricalEntry.compose` yields a toggle for
every such entry (`transcript/replay.py:384`):

```python
if self.header and (kind == "reasoning" or (kind == "prose" and metadata.get("channel") == "reasoning")):
    yield Button(f"▾ {title}", classes="history-reasoning-toggle")
```

A reasoning run with N paragraphs shows N toggles (I2). The toggle hides only
its own children (`replay.py:333-335`).

### Fix

1. A reasoning region is the view of an entry with `kind == "reasoning"`. Only
   that view yields the toggle. Change the condition to
   `self.header and self.descriptor["kind"] == "reasoning"`.
2. Child entries of the region mount inside the region view with
   `header=False` (`host_for`, TPI-1 step 4). They yield no toggle and no
   label. A child with `projection_kind == "code"` keeps its **Copy code**
   button.
   Apply the TPI-1 `entry_seq` insertion rule inside reasoning regions too.
   Keep the toggle first; insert before the first child view with a greater
   key, or append when none exists. Body segments of the parent stay before
   child-entry views. Backward paging must not reverse paragraph order.
3. `projected_widget_count` (`replay.py:230`) counts the toggle only for
   `descriptor["kind"] == "reasoning"`. Keep the function as the single owner
   of the count.
4. If the parent descriptor is outside the loaded page, the child mounts in the message shell with
   `header=True` and yields a static label `Reasoning (continued)` instead of
   a toggle. The label is one new constant, `REASONING_CONTINUED`, in
   `transcript/replay.py`.
   If the parent descriptor is in the page, prepare the region view before
   its children in both paging directions. Preserve `entry_seq` DOM order;
   preparation order does not replace chronological order. Do not use a
   continued label while waiting for an in-page parent. Recheck the parent
   of existing child views before the unchanged-view shortcut. Reparent or
   rebuild children when their region becomes available.
5. The toggle hides and shows every child of the region view except the
   toggle. Existing loop, `replay.py:333-335`; no change.
6. When a region view is dropped (`_drop`), drop its child views first. Reuse
   the `owned` rule of `prune_offscreen` (`window.py:627-632`): collect views
   that have the region view in `ancestors`.
   `_drop` returns `True` without changes when the entry is already absent.
   This makes snapshot loops safe after recursive removal. For present
   entries, preserve the existing pinned-view check before removal.

### Acceptance criteria

- AC-3.1. Fixture of AC-1.1. Action: `open_reasoning`, then
  `append_reasoning` with two paragraphs and one fenced code block, then
  `close_reasoning`. Result: exactly one `.history-reasoning-toggle` button in
  the message shell; every reasoning view is the region view or has the region
  view in `ancestors`. Failure: toggle count is not 1. Verification: Pilot.
- AC-3.2. Action: press the toggle once. Result: every child of the region
  except the toggle has `display == False`; the label starts with `▸`.
  Failure: any reasoning text remains visible.
- AC-3.3. No widget in the turn renders the text `prose` as a label.

### Tests (2)

- `test_reasoning_run_has_one_toggle_and_nested_paragraphs` — asserts AC-3.1
  and AC-3.3. Matters because the user requires one collapsible panel.
- `test_reasoning_toggle_hides_all_nested_bodies` — asserts AC-3.2. Matters
  because a partial collapse leaves reasoning text in the transcript.

---

## TPI-4 — Reasoning collapse state

### Problem

The toggle stores state on the widget (`replay.py:331`,
`self._reasoning_collapsed`). Unloading discards it. `compose` always renders
`▾` (`replay.py:385`), also when `metadata.user_collapse_override` is true and
the body is not loaded (`replay.py:409`).

### Fix

The owner of the reasoning collapse state is `metadata.user_collapse_override`
on the reasoning entry. This is the field that tools already use
(`services/transcript.py:1334`, `transcript/window.py:387`).

1. On toggle, the region view calls
   `service.defer(service.update_overrides, entry_id, None, collapsed)`.
   Remove `_reasoning_collapsed`.
2. `update_overrides` returns without a write for an entry of an earlier
   capture (`services/transcript.py:1339`). For that case the controller keeps
   a local value: `self.local_collapse[entry_id] = collapsed`. `reconcile`
   reads `collapsed = self.local_collapse.get(entry_id, bool(metadata.get("user_collapse_override")))`
   at `window.py:387`. At the end of each pass, `reconcile` deletes every key
   of `local_collapse` that is not in `keep`. The map cannot exceed one
   descriptor page.
3. `compose` renders `▸` when the effective collapsed value is true, else `▾`.
   The effective value is passed to `historical_factory` as a new keyword,
   `collapsed`.
   Store the effective value on the passive view. Use that value, not stored
   metadata alone, for body visibility, widget counts, anchor visibility,
   unchanged-view checks, and cache reuse. Rebuild a view when the value
   changes. A toggle computes the next value from the effective value and
   schedules reconciliation after recording the choice.
4. A collapsed region loads no body (`window.py:422-424`, unchanged). Child
   entries of a collapsed region mount no view: first drop existing child
   views and release their cached bodies and charges, then skip an entry
   whose reasoning parent has an effective collapsed value of true.
   When the parent descriptor is outside the page, continued children remain
   visible. No parent metadata lookup extends the descriptor page. This
   bounded-page rule also applies when the stored parent is collapsed.

### Behavior table (state policy)

| Event | Entry capture | Result |
| --- | --- | --- |
| New reasoning run | current | Expanded. (Assumption A1.) |
| Toggle | current | Value written to the archive. |
| Unload, then reload in the same session | current | Recorded value restored. |
| Toggle while the run streams | current | Collapse hides the region. Capture continues. Expand shows all text committed so far. |
| Session resume | earlier | Recorded value restored. |
| Toggle after resume | earlier | Value kept in `local_collapse` while the entry is in the loaded page. After the entry leaves the page, the recorded value applies again. |
| Branch | none | No inherited output; no state. Unchanged. |

### Acceptance criteria

- AC-4.1. Fixture of AC-3.1, turn closed. Action: press the toggle; wait for
  `writer.drain`; call `history_window.evict_caches()`; schedule one pass.
  Result: the reloaded region has label `▸`, no `HistoricalSegment`
  descendants, and descriptor metadata `user_collapse_override == True`.
  Failure: region reloads expanded.
- AC-4.2. Action after AC-4.1: session resume through
  `prepare_session_transition("resume")` and `complete_session_transition`
  back to the same session. Result: region label `▸`. Press the toggle.
  Result: label `▾`, reasoning text visible, `len(local_collapse) == 1`, and
  the stored metadata is unchanged. Toggle again, then expand again: no
  segments remain while collapsed; all committed segments return on expand.
- AC-4.3. Action: collapse during an open reasoning run, append one more
  paragraph, expand. Result: both paragraphs visible, each once.

### Tests (3)

- `test_reasoning_collapse_survives_history_reload` — asserts AC-4.1. Matters
  because unloading must not reset a user choice.
- `test_reasoning_collapse_after_resume_is_local_and_bounded` — asserts
  AC-4.2. Matters because earlier captures are read-only and state must stay
  bounded.
- `test_reasoning_collapse_during_stream_loses_no_text` — asserts AC-4.3.
  Matters because collapse must not drop or duplicate streamed text.

---

## TPI-5 — Cold replay restores the message shell

### Problem

After `detach_view` removes a live `MessagePanel`
(`services/transcript.py:1392`), and after session resume removes every child
(`services/transcript.py:414-420`), no shell exists for a `turn_id`. The
window mounts each entry as a separate child of `OutputPanel`
(`window.py:489-504`). Grouping is lost.

The live header line is a `TitledRule` (`widgets/message_panel.py:352`). It
shows a title, the response metrics, and the creation time as `HH:MM`
(`widgets/renderers.py:1041-1053`, `:1155-1157`). The archive stores none of
these values, so a reloaded turn cannot show the line.

### Fix

1. Add `HistoricalTurn(Vertical)` to `transcript/replay.py`. It is passive: no
   bindings, no focus, `DEFAULT_CSS = "HistoricalTurn { height: auto; }"`. It
   stores `turn_id` and sets `_history_turn_id`. It shows a header rule only
   from stored header data (steps 8 to 13).
2. Add `MessagePanel, HistoricalTurn` as a shared selector for the base rule at
   `hermes_cli/tui/hermes.tcss:232` and for the `margin-bottom` rule that the
   comment on that line names. Do not copy the declarations.
3. An asynchronous preparation step creates the cold shell when no live
   shell is attached and no cold shell exists in `self.cold_turns`
   (`turn_id -> HistoricalTurn`). Run preparation before `host_for`.
   It reserves two widgets, one for the shell and one for the header rule:
   `ledger.reserve("history-turn:" + turn_id, widgets=2)`. A shell without a
   header keeps the reservation of two.
   It mounts the shell in `OutputPanel` with the existing position rule
   (`window.py:490-504`), using the `entry_seq` of the entry being mounted.
   Await shell attachment before selecting it as a child host. Use the
   existing bounded `_release_optional` admission path for the reservation.
   If admission fails, show the existing capacity state, preserve visible
   views, and mount no shell. Do not raise any residency limit. On mounting
   failure, cancellation, or supersession, remove the empty shell and release
   its charge. Recheck generation and request identity after the await.
   A failed header update logs its traceback and keeps the body shell;
   remove any partially mounted rule. The two-widget reservation remains
   owned by the shell until shell removal.
4. A cold shell exists only while it has at least one child view. `_drop`
   removes the shell and releases its reservation when the last child view is
   dropped or cached. A cached view (`cached_views`) is re-mounted through
   `host_for`; its parent is never assumed.
   On every reconcile exit, including capacity exits and exceptions, remove
   prepared cold shells without controller-owned descendant views. Release
   their reservations and delete their `cold_turns` entries. Keep shells
   with existing views. Apply this cleanup in `finally`, including body-read
   failure and replacement-admission failure before the first view mounts.
5. When a live `MessagePanel` for the same `turn_id` attaches later (not
   expected; defensive rule), views stay in the cold shell. One turn never has
   two shells that contain views.
6. A turn that crosses the descriptor page boundary has a shell that contains
   only the loaded entries. Body partial pages keep `BodyRangeSpacer`
   (`replay.py:414-425`); no change.
7. Resume uses the same path. Entries read from an ancestor session
   (`descriptor["source_session_id"]`) group by their own `turn_id`.
   `TranscriptWindowController.close()` also removes cold shells and releases
   every shell charge, including when no reconcile pass is active. Clear
   `cold_turns`, `turn_hosts`, `local_collapse`, and body-compose tracking.
   Keep existing entry/cache/height cleanup. Cleanup is idempotent so close
   and reconcile cancellation cannot release the same charge twice.

Header storage (user decision OD-2):

8. The owner of the stored header is the metadata key `response_header` on
   the header entry of the turn. The header entry is the first entry that
   `reserve_entry` creates with `turn_id == T` and `kind != "user"`. No other
   entry of the turn carries the key. The value is:

```python
{"title": "Hermes",                       # TitledRule.title_text of the live shell
 "created_at": "2026-10-13T09:15:02Z",    # UTC, RFC 3339
 "tok_s": 41.7,                           # float or None
 "elapsed_s": 3.2}                        # seconds; float or None
```

9. In `reserve_entry` (`services/transcript.py:720`), after the entry is
   recorded: if `self.turn_id is not None`, `kind != "user"`, and
   `self._header_entry[0] != self.turn_id`, set
   `self._header_entry = (self.turn_id, entry_id)`. Initialize
   `self._header_entry = (None, None)` in `__init__`. The slot holds one turn.
10. Move the body of `update_overrides` (`services/transcript.py:1334-1352`)
    into `update_metadata(entry_id, updates)`. `update_overrides` builds its
    `updates` dict as it does now and calls `update_metadata`. Behavior of
    `update_overrides` is unchanged, including the return for an entry of an
    earlier capture.
    Preserve `response_header` as display metadata in `_bound_metadata`,
    including descriptor recovery after the entry leaves `_entries`.
    Apply the existing metadata byte budget; do not add a second budget.
    Preserve the four header fields and all existing required display fields.
    If the title exceeds the remaining budget, truncate its Unicode text to
    the longest prefix whose serialized metadata fits. Do not split a code
    point. Store the resulting title on the live rule too, so cold and live
    titles agree. If even an empty title cannot fit, log the failure with a
    traceback and store no header; keep the existing metadata unchanged.
11. Add `TranscriptService.update_turn_header(turn_id, header, generation)`. It
    returns without a write when `turn_id != self._header_entry[0]` or when
    `self._turn_widgets.get(turn_id)` is `None`. Otherwise it calls
    `update_metadata(self._header_entry[1], {"response_header": header})`.
    The caller captures `header` on the application thread. Its `title` is
    `shell._response_rule.title_text`; `created_at` is
    `shell._created_at.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")`.
    Reject a superseded generation before storage. After storage selects a
    bounded title, use `service._post` to assign the live rule's `title_text`
    on the application thread. The posted callback checks the captured
    generation and turn identity before assignment. Worker code must not
    mutate reactive widget fields. A superseded callback writes nothing.
12. `HermesApp.finalize_response_metrics` (`app.py:2150`) is the only caller.
    After `msg.set_response_metrics(...)` it calls
    `self._svc_transcript.defer(self._svc_transcript.update_turn_header, msg._history_turn_id, header, generation)`
    when the transcript service is enabled and `msg._history_turn_id` is not
    `None`. A turn that ends without `finalize_response_metrics` stores no
    header.
    Capture all four header fields and the transcript generation before
    deferring storage, including `tok_s` and `elapsed_s` from finalization.
13. At the end of each `reconcile` pass, for each shell in `cold_turns`: take
    the first descriptor of the page with that `turn_id` and a
    `response_header` in its metadata, and call `shell.set_header(value)`;
    call `shell.set_header(None)` when no descriptor matches.
    `HistoricalTurn.set_header(value)` keeps at most one `TitledRule` as the
    first child. For a value, it mounts
    `TitledRule(title=value["title"], created_at=<created_at parsed and converted with .astimezone()>)`
    and calls `set_response_metrics(tok_s=value["tok_s"], elapsed_s=value["elapsed_s"], streaming=False)`.
    Before mounting, assign `rule.title_text = value["title"]`. Stored titles
    bypass further normalization, including empty titles and leading
    non-alphanumeric characters; constructor branding must not replace them.
    An explicit `title` disables the nameplate animation
    (`widgets/renderers.py:920`, `:953`). For `None`, it removes the rule.
    A call with the value already shown does nothing.

### Behavior table (cold header)

| Stored header | Header entry in the loaded page | Result |
| --- | --- | --- |
| yes | yes | One header rule above the turn's views: title, metrics, local `HH:MM`. |
| yes | no (turn crosses the page boundary) | No header rule. The top of the turn is not loaded. |
| no (turn ended without finalize, or archive older than this spec) | n/a | No header rule. |

### Acceptance criteria

- AC-5.1. Fixture of AC-2.1, turn closed, a second user turn added so the
  first turn is sealed. Action: scroll far from the first turn until
  `prune_offscreen` detaches its `MessagePanel`; then `seek` to its first
  entry. Result: exactly one `HistoricalTurn` with that `turn_id`; it contains
  the turn's reasoning region, prose, and one headered tool view in
  `entry_seq` order; no `HistoricalTurn` has zero children; no entry of the
  turn is mounted twice. Failure: any listed condition false. Verification:
  Pilot, both sizes.
- AC-5.2. Action: `evict_caches()`. Result: no `HistoricalTurn` remains and
  `ledger.widgets` returns to its value before the turn loaded.
- AC-5.3. Action: session resume into a session whose archive has one mixed
  turn. Result: same grouping and order as AC-5.1.
- AC-5.4. Fixture of AC-5.1, with `finalize_response_metrics(42.0, 3.5)`
  called before the second user turn and `writer.drain` awaited. Result:
  exactly one descriptor of the turn has `response_header`; it is the entry
  with the lowest `entry_seq` and `kind != "user"`; its `created_at` matches
  `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$`. After the cold reload, the
  `HistoricalTurn` has exactly one `TitledRule`; it is the first child; its
  `title_text` equals the live shell's `title_text`; `_response_metrics_text()`
  returns `"42 tok/s · " + _format_elapsed_compact(3.5)`. Failure: no rule, two rules, or different text.
- AC-5.5. Fixture of AC-5.1 without `finalize_response_metrics`. Result: the
  `HistoricalTurn` has no `TitledRule`, and no descriptor of the turn has
  `response_header`.

### Tests (5)

- `test_cold_replay_restores_panel_grouping` — asserts AC-5.1. Matters
  because reload must not scatter a turn or leave empty shells.
- `test_cold_turn_shell_releases_with_last_view` — asserts AC-5.2. Matters
  because archive residency must stay bounded.
- `test_resume_restores_mixed_turn_order` — asserts AC-5.3. Matters because
  resume replays from committed history only.
- `test_cold_turn_shows_stored_header` — asserts AC-5.4. Matters because the
  user requires the header line after reload.
- `test_cold_turn_without_stored_header_shows_no_rule` — asserts AC-5.5.
  Matters because a header without stored data would show invented values.

---

## TPI-6 — Yield safety, unload rules, and storage failure

### Problem

1. `reconcile` awaits the body read, ledger release, and frame admission
   between host selection and mount (`window.py:426`, `:461`, `:474`). Commit
   `decceae048f` rechecks `host.is_attached` (`window.py:485`) and then falls
   back to `OutputPanel`. With TPI-1 the fallback target is wrong for an entry
   that has a `turn_id`.
2. `unloadable(widget)` (`services/transcript.py:1353`) reads
   `widget._history_entries`. With F3 the set held one entry, so a message
   shell could unload while later entries of its turn were not sealed.
3. A failed body read sets the top spacer text and continues
   (`window.py:434-437`). The entry leaves a silent gap inside its turn.

### Fix

1. After each `await` and directly before the mount, call
   `host_for(descriptor)` again. Rules:
   - If a turn has lost its live shell and has no attached cold shell, await
     the TPI-5 preparation step, recheck generation and request identity,
     then select the host again. Apply the same admission and cleanup rules
     as initial preparation. Missing-shell preparation is not the wait rule
     for an attached tool whose body has never composed.
   - Parent changed: use the new parent and the new `header` value. If
     `header` changed, build the view again with `historical_factory`, and
     release the old widget charge before replacement admission with
     `projected_widget_count`. Preserve the retained body charge during
     replacement. If replacement admission fails, release both charges and
     apply the existing capacity state without mounting a replacement.
   - Parent is `None` (wait rule): release `charge` and `retained_charge`,
     mount nothing, schedule one pass.
   - Before the mount, if `entry_id in self.views`, `_drop` it. One entry has
     at most one mounted view.
2. `unloadable(widget)`: if `widget._history_turn_id` is not `None`, return
   `False` when it equals `self.turn_id`. With TPI-1 step 10 the entry set is
   complete, so the existing sealed-and-committed check covers the turn.
3. `prune_offscreen` keeps its order: drop nested views, then detach the shell
   (`window.py:627-636`). After the shell detaches, delete its `turn_hosts`
   key.
4. Failed body read: mount
   `historical_factory(descriptor, (), unavailable="History unavailable · Retry", header=header, controller=self)`
   in the parent that `host_for` returns. Keep `self._failed = True` and the
   top spacer text. The next successful pass replaces the view, because its
   unavailable state differs. Exclude unavailable views from the unchanged-
   view shortcut and retry their body read on the next pass. A successful
   read replaces the unavailable view even when it returns zero segments.
   Add `unavailable` to `projected_widget_count` and pass the same value as
   the factory. Count the actual unavailable early-return subtree, including
   its `Static`, instead of counting normal body children. The count owner
   remains `projected_widget_count`; add no separate error-view estimate.
5. No rule in this spec pins a turn or raises a residency limit. Do not retain
   whole turns to hide an ownership defect (handover, "Required spec scope").

### Behavior table

| Yield outcome | Result |
| --- | --- |
| Live shell detached during the body read | View mounts in the cold shell of the turn. One view. |
| Tool body pane detached during frame admission | Headered view mounts in the message shell. One view. |
| Request superseded or generation changed | No mount; charges released. Unchanged. |
| Body read status not `ok` | One `unavailable` view at the entry's position. |

### Acceptance criteria

- AC-6.1. Precondition: mixed turn closed; body read patched to await an
  event. Action: start one pass, remove the turn's `MessagePanel` during the
  read, release the event. Result: each entry of the turn has exactly one view,
  all inside one `HistoricalTurn`; `ledger` values equal those of an
  uninterrupted cold load. Failure: a view under `OutputPanel`, a duplicate, or
  a leaked reservation.
- AC-6.2. Action: while a turn streams prose, scroll its shell beyond
  `unload_viewports`. Result: `unloadable(shell)` is `False`; the shell stays
  attached.
- AC-6.3. Action: wheel and keyboard scroll (`pageup`, `pagedown`) across a
  loaded mixed turn. Result: `capture_anchor()` before and after one
  reconcile names the same entry and offset; every view that was visible
  before stays attached.
- AC-6.4. Action: one body read returns a page with status not `ok`. Result:
  the turn shell contains one view with the text `History unavailable · Retry`
  at that entry's position; sibling views are unchanged.

### Tests (2 + 2)

- `test_reconciliation_rechecks_detached_host` — asserts AC-6.1. Matters
  because a host removed during a yield must not lose or duplicate a body.
- `test_active_turn_shell_is_not_unloadable` — asserts AC-6.2. Matters
  because unloading an active shell breaks live output.
- `test_scroll_preserves_visible_mixed_turn` — asserts AC-6.3. Matters
  because nested views must keep the logical scroll anchor.
- `test_failed_body_read_marks_gap_inside_turn` — asserts AC-6.4. Matters
  because a silent gap hides a storage failure.

---

## TPI-7 — History controls (verification only)

### Problem

Commit `031bc188350` already shows page controls only for unloaded ranges and
moves the bottom spacer and **Load later output** before the live anchor
(`window.py:544-557`). The reproduction shows both below the `MessagePanel`.
Nested views (TPI-1, TPI-5) change which widgets are `first` and `last`.

### Fix

No code change is expected. `first` and `last` read `self.views`
(`window.py:534`), which stays ordered by `entry_seq` and does not depend on
the parent. If the test below fails, amend this section before any code
change.

### Acceptance criteria

- AC-7.1. Precondition: store with 64 entries plus one live mixed turn.
  Result at the live edge: `later.display == False`,
  `earlier.display == True`. After `load_page("backward")` to the first
  entry: `earlier.display == False`. In every state, `bottom` and `later` are
  after the last message shell and before `_live_anchor()` in
  `OutputPanel.children`.

### Tests (1)

- `test_history_controls_match_unloaded_ranges` — asserts AC-7.1. Matters
  because a visible control with nothing to load misleads the user.

---

## TPI-8 — A blank paragraph reserves no archive entry

### Problem

`ArchiveParser.commit_paragraph` reserves one entry for every accepted
paragraph (`transcript/parser.py:213-220`):

```python
if accepted and self._logical_index > previous:
    entry = self.new_entry("prose")
    self.keys.append(entry)
    self.project(entry, plain, annotations=semantic_annotations(rich_text), sealed=True, map_source=True)
```

A blank line commits a paragraph with `plain == ""`. The entry gets no
segment, because `project` writes none for empty text. The window mounts a
view of height 0 and reserves one widget for it (O1). A reasoning run has the
same defect, because it uses the same parser.

### Fix

1. In `ArchiveParser.commit_paragraph`, when `plain.strip()` is empty: call
   no `new_entry` and no `project`; append `None` to `self.keys`. `keys` stays
   aligned with `_logical_index`.
2. In `ArchiveParser._apply_write_to_log` and `_rewrite_prose_at_index`
   (`parser.py:222-231`), project only when `self.keys[index]` is not `None`.
   A rewrite of a blank row writes nothing to the archive.
3. No change to source offsets. `_advance_projection` (`parser.py:354`)
   already advances `projected_offset` past the blank line.
4. Existing archives and blank-only sources still hold empty entries. In
   `reconcile`, before any reservation for a descriptor, skip the descriptor
   and drop its view when all four conditions hold: `kind == "prose"`,
   `sealed` is true, `segment_count == 0`, and
   `metadata.get("projection_kind", "prose") == "prose"`. The last condition
   keeps media entries, which also have no segment
   (`parser.py:242-245`). Put the test in one function,
   `is_empty_prose(descriptor)`, in `transcript/replay.py`.
5. Rendered rows do not change: the blank entry had height 0 before the fix.
   Paragraph spacing (O2) is outside this spec.

### Behavior table

| Assistant text | Entries before | Entries after |
| --- | --- | --- |
| `one line\n` | 1 prose | 1 prose |
| `para one\n`, `\n`, `para two\n` | 3 prose, the middle one empty | 2 prose |
| `para one\n\n` | 2 prose, the last one empty | 1 prose |
| `\n` only | 1 prose, empty | 1 prose, empty; the window mounts no view (step 4) |

### Acceptance criteria

- AC-8.1. Fixture of AC-1.1. Action: `echo_user_message`, then
  `write_output("para one\n")`, `write_output("\n")`,
  `write_output("para two\n")`, `flush_output`. Result: the turn has exactly
  two entries with `kind == "prose"`; each has `segment_count == 1`; the
  source record has `projected == offset`. Failure: an entry with
  `segment_count == 0`, or `projected < offset`.
- AC-8.2. Same action. Result: no mounted view in `history_window.views` has
  `size.height == 0`; `ledger.widgets` equals its value for the same turn
  written without the blank line.
- AC-8.3. Precondition: a store that holds one sealed prose entry with no
  segment between two prose entries (written with `store.append_batch`).
  Action: one reconcile pass. Result: `history_window.views` has no key for
  the empty entry; the two other entries have views. A media entry with no
  segment in the same store has a view.

### Tests (3)

- `test_blank_paragraph_reserves_no_archive_entry` — asserts AC-8.1. Matters
  because an empty entry uses a descriptor slot and a widget reservation.
- `test_blank_paragraph_mounts_no_zero_height_view` — asserts AC-8.2. Matters
  because the widget budget must count only visible bodies.
- `test_window_skips_stored_empty_prose_entry` — asserts AC-8.3. Matters
  because archives written before the fix still hold empty entries, and a
  media entry must stay visible.

---

## TPI-9 — Doc changes (approved 2026-10-13)

### Problem

Three docs disagree with the code (D1, D2, D3). The user approved the changes
on 2026-10-13, which include the clause change in `docs/concept.md`.

### Fix

Make the doc edits in the commit that completes TPI-5, not before.

1. D1, `docs/concept.md:978`, bullet "Persistence and scrollback semantics".
   Replace the bullet text after the bold label with:

   > The cube resolves in-session. In `windowed` output history, the
   > transcript archive records two fields of `ToolCallViewState` on the tool
   > entry: `user_kind_override` and `user_collapse_override`. After unload,
   > restart, or session resume, a historical tool block renders as a passive
   > archive view from the recorded phase and these two fields. No live
   > classifier or producer runs for the archive view. The historical density
   > resolver uses recorded phase, kind, and overrides. The density tier
   > itself is not persisted. No other tool view-state is durable. Scrub-mode and replay of a
   > finished plan stay out of scope — they would need a serialization
   > contract for the full `ToolCallViewState`.

   Set `**Version:**` to `3.10` and `**Last updated:**` to the edit date. Add
   a changelog entry `### v3.10 — <date> — Archive persistence of user
   overrides (TPI-9)` that states the old sentence, the new text, and the
   code sites (`services/transcript.py:1334`, `transcript/replay.py:351`).
   Update the version text in `.claude/CLAUDE.md` ("`docs/concept.md` is
   v3.9") to v3.10.
2. D2, `docs/reference_output_panel_mount_order.md:23`, row `MessagePanel`.
   Replace the mount cell with:
   ``output.mount(mp, after=<last UserMessagePanel>)``; when no
   `UserMessagePanel` exists, `output.mount(mp, before=output._live_anchor())`.
   Before the edit, read `widgets/output_panel.py:585-600` and confirm the
   `NoMatches` branch; if it differs, write what the code does.
   Replace the introductory dynamic-mount rule with: "Dynamic content mounts
   before the live anchor, except `MessagePanel`, which mounts after the
   latest `UserMessagePanel` when one exists. Without a user panel, it mounts
   before the live anchor." Replace the corresponding claim in "Why this
   works across turns" with the same rule and cite the table as its owner.
3. D3, `docs/streaming-concept.md`, section "I-1 — Single chokepoint". Append
   one paragraph:

   > **Archive path.** In `windowed` output history, live assistant text does
   > not reach a prose log. `ArchiveParser` (`transcript/parser.py`), a
   > subclass of `ResponseFlowEngine`, runs the same grammar against a passive
   > log and writes archive entries; `HistoricalSegment` paints them. I-1
   > still holds: the archive path adds no prose-log writer.

   Add changelog entry `0.1f (<date>, archive path note)` with "No clause
   additions; no version bump."

### Acceptance criteria

- AC-9.1. `grep -n "not durable across restarts" docs/concept.md` returns no
  line outside the changelog. `docs/concept.md` header reads `3.10`.
- AC-9.2. `tests/tui/test_invariants.py` passes after the doc edits.
- AC-9.3. Side effect, stated for the user: the version bump re-opens the
  tool-block convergence clock (`.claude/CLAUDE.md`, "definition of done",
  criterion 2).

### Tests (0)

Doc-only. No test is added.

---

## Assumptions and decisions

All five items were decided by the user on 2026-10-13 ("User decisions").

- A1 (approved): a new reasoning region starts expanded. This matches the
  current `▾` default (`replay.py:385`).
- OD-1 (approved): reasoning uses the archive view in live and cold states.
  The live `ReasoningPanel` stays unused in windowed mode. Rejected
  alternative: make `ReasoningPanel` a body host. It gives two renderers for
  one region and a visual change at unload.
- OD-2 (decided): the archive stores the header text. See TPI-5, steps 8 to
  13.
- OD-3 (decided): TPI-8 fixes O1.
- OD-4 (approved): TPI-9 makes the D1, D2, and D3 doc changes.

Open after these decisions: U1, U2, U3, and O2.

---

## Implementation order

1. U1 first — extend the reproduction so `complete_tool_call` reaches the live
   view. If the cause is a product defect and not a script error, amend this
   spec before any code change.
2. TPI-2 — `resolve_body` and shell-based `body_hosts`. `host_for` depends on
   it.
3. TPI-1 — `host_for`, `turn_hosts`, ordering, complete entry set.
4. TPI-5 — cold shell. `turn_host` depends on TPI-1.
5. TPI-3 — reasoning region. Depends on `host_for`.
6. TPI-4 — collapse state. Depends on TPI-3.
7. TPI-6 — yield and unload rules. Depends on all host rules.
8. TPI-7 — verification.
9. TPI-9 — doc edits, in the commit that completes TPI-5.

TPI-8 is independent of steps 2 to 8. Implement it as step 1a, directly after
U1, so the later tests run without empty entries.

TPI-1 without TPI-5 leaves cold replay scattered. Do not merge step 3 alone.

---

## Verification plan

- Baseline and final run:
  `scripts/run_tests.sh tests/tui/test_transcript_window.py tests/tui/test_transcript_replay.py tests/tui/test_transcript_live.py tests/tui/test_transcript_rollout.py tests/tui/test_transcript_capture.py tests/tui/test_transcript_lifecycle.py tests/tui/test_tool_panel.py tests/tui/test_invariants.py`
  plus the new test file in the final run. Do not run `tests/tui/` as a whole.
- `ruff check --select=F841,F821,F811 hermes_cli/tui/`.
- Supported `HermesApp` acceptance at 80×24 and 160×48 with streaming, tool
  completion, scrolling, unload and reload, and session resume. Check the
  rendered tree (Pilot) and the terminal appearance (tmux PTY; record terminal
  type, size, and OS). Without the PTY check, AC-1.4 stays unverified and
  `Acceptance` cannot be `passed`.

---

## Change control

If an `APPROVED` spec changes behavior, set `Status` back to `DRAFT`, name the
changed issue IDs, and mark their evidence unverified. Editorial fixes do not
reset approval. `Acceptance` stays `unverified` until evidence exists; do not
infer it from `IMPLEMENTED`.

---

## Test file layout

```python
# tests/tui/test_transcript_panel_integration.py

class TestTurnShellOwnership: ...    # 3 tests (TPI-1)
class TestToolBodyHost: ...          # 2 tests (TPI-2)
class TestReasoningRegion: ...       # 2 tests (TPI-3)
class TestReasoningCollapse: ...     # 3 tests (TPI-4)
class TestColdReplay: ...            # 5 tests (TPI-5)
class TestYieldAndUnload: ...        # 4 tests (TPI-6)
class TestHistoryControls: ...       # 1 test  (TPI-7)
class TestBlankParagraph: ...        # 3 tests (TPI-8)
# Additional regression tests: 10 (review passes)
# Total: 33 tests
```

All tests mount `HermesApp` through `make_app` and `ready` from
`tests/tui/test_transcript_rollout.py`. Ownership depends on the real producer
path; stub hosts cannot prove it. Exception: the precondition of AC-8.3 writes
its stored entries with `store.append_batch`, because the fixed parser no
longer produces an empty entry.

### Review regression tests

These tests use the same application fixture and belong to the named issue's
test class. They supplement the acceptance criteria above.

- TPI-5: `test_superseded_cold_shell_mount_releases_charge` blocks shell
  mounting, supersedes the request, and asserts no empty shell or charge
  remains. Superseded loading must not leak residency.
- TPI-5: `test_late_live_shell_keeps_turn_in_cold_owner` attaches a live shell
  after cold views exist, adds an entry, and asserts all views stay cold.
  Include a late composed `ToolPanel`; no view moves into its body.
  Set `_history_renderer_owned=True` on that body and assert one headered
  archive view stays in the cold shell with exact ledger counts.
  A turn must not split between shells.
- TPI-3: `test_backward_page_prepares_reasoning_parent_first` loads backward
  with parent and children in the page and asserts one toggle and nested
  children. Paging direction must not change ownership.
  Delay parent preparation and assert no child or continued label mounts
  before the parent attaches.
  Assert strictly increasing `entry_seq` for nested child views too.
- TPI-3: `test_page_boundary_reparents_continued_reasoning` loads children
  without their parent, then includes the parent and asserts nested children
  with no continued labels. A page change must restore region ownership.
  Also retain a parent view outside the new descriptor page and assert the
  child uses a continued label in the message shell, not the retained parent.
- TPI-4: `test_collapsed_out_of_page_parent_keeps_continuations_visible`
  asserts continued children remain visible without a parent lookup.
  Collapse must not require unbounded descriptor reads.
- TPI-5: `test_long_turn_header_survives_capture_pruning` finalizes after the
  first entry leaves `_entries` and asserts stored header restoration.
  Capture pruning must not discard the turn header.
- TPI-5: `test_header_title_respects_metadata_budget` uses a synthetic long
  Unicode title and asserts bounded metadata, preserved display fields, and
  equal live and cold titles. Include an empty retained title and a retained
  title beginning with a non-alphanumeric character. Header storage must not
  exceed the budget or normalize stored text again.
  Record the live assignment thread and assert application-thread assignment.
  Supersede the update with a session transition and assert its posted callback
  makes no live assignment.
- TPI-6: `test_detached_tool_body_rechecks_owner_during_admission` detaches
  a composed body during admission and asserts one headered view in the turn
  shell, with exact ledger equality to an uninterrupted load. Also detach
  the body before reconciliation and assert the same owner. A detached body
  must not remain a host.
  Include `_history_renderer_owned=True` on the detached body; the shell
  fallback still contains one headered archive view with exact ledger counts.
- TPI-5: `test_cold_shell_admission_preserves_visible_views_at_limit` fills
  the widget budget, requests a cold turn, and asserts the capacity state,
  unchanged visible views, and no empty shell. Loading must obey the limit.
  Include successful shell admission followed by failed body/widget admission;
  assert no shell charge or empty shell remains and visible views stay intact.

Extend `test_failed_body_read_marks_gap_inside_turn` with a successful empty
read after failure; assert the unavailable marker disappears. Storage recovery
must clear the failure marker even when the body contains no segments.
Assert exact widget charges before failure, during failure, and after recovery.

- TPI-5: `test_controller_close_releases_cold_shell_charges` loads cold turns,
  closes an idle controller, and asserts no shell reservations or new-map
  entries remain. Repeat close and assert no double release. Controller
  shutdown must release archive residency without another reconcile pass.

Extend `test_cold_turn_shell_releases_with_last_view` to evict a reasoning
region with multiple child entries. Assert no exception or residual charge.
Recursive removal must remain safe for snapshot-based eviction.

`turn_has_views(turn_id)` checks controller views with that descriptor turn
identity. It does not count a header rule or live shell chrome as a view.
