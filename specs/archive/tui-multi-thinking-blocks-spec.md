# TUI multi-thinking-block spec

## Overview

This spec changes the TUI turn model from "one reasoning panel per assistant
message" to "zero or more thinking blocks per assistant message." The goal is
to preserve the real structure of a turn when the agent reasons, calls a tool,
reasons again, and only then emits more user-visible response text.

Today, Hermes treats reasoning as separate from the assistant response, but
the TUI only provides a single reasoning slot on each `MessagePanel`. That
slot is reopened and cleared if a second reasoning phase happens in the same
turn. As a result, the TUI loses earlier thinking content, and it cannot show
the true alternation between thinking, tool activity, and response prose.

After this change, the TUI must preserve each thinking phase as its own block
inside the same assistant message. A message may therefore contain content in
this order:

1. thinking block
2. tool block
3. thinking block
4. response prose
5. code block
6. thinking block
7. more response prose

This spec is intentionally TUI-focused. It does not redefine model/provider
semantics for reasoning tokens. It defines how Hermes stores, streams, orders,
and renders multiple thinking phases that already exist within a single agent
turn.

## Goals

This change exists to make the TUI faithful to the actual turn lifecycle.

- Preserve every thinking phase that occurs within one assistant turn.
- Keep thinking content visually distinct from assistant response content.
- Keep tool output visually distinct from both thinking and response content.
- Preserve chronological order inside one message.
- Avoid rewriting prior blocks when a later thinking phase begins.
- Keep thread-safe `call_from_thread` update patterns intact.
- Keep copy behavior and history/search semantics predictable.

## Non-goals

This spec narrows scope to the TUI rendering model and its CLI bridge.

- Do not merge thinking into assistant response prose.
- Do not change provider-specific reasoning extraction logic.
- Do not require messaging platforms or prompt-toolkit mode to adopt the same
  block model in the same patch.
- Do not expose hidden reasoning to users when `show_reasoning` is off.
- Do not redesign tool blocks, response markdown rendering, or scroll physics
  outside the areas directly affected by multiple thinking blocks.

## Current behavior

The current implementation has one `ReasoningPanel` per `MessagePanel`.
`MessagePanel.__init__()` creates exactly one `_reasoning_panel`, and the app
bridge always targets that single panel for the current message.

This architecture means Hermes has one mutable "reasoning slot" per assistant
message, not a list of preserved reasoning phases. The critical reset happens
in `ReasoningPanel.open_box()`, which clears `_live_buf` and `_plain_lines`
before showing the panel again.

Current code paths:

- `hermes_cli/tui/widgets.py`
  - `MessagePanel.__init__()` creates one `ReasoningPanel`
  - `ReasoningPanel.open_box()` clears previous content
- `hermes_cli/tui/app.py`
  - `_current_reasoning()` returns the current message's single panel
  - `open_reasoning()` forwards to `rp.open_box(...)`
  - `append_reasoning()` forwards to `rp.append_delta(...)`
  - `close_reasoning()` forwards to `rp.close_box()`
- `cli.py`
  - `_stream_reasoning_delta()` opens the reasoning box on first token
  - `_emit_stream_text()` closes reasoning before response output begins
  - `_reset_stream_state()` resets turn-stream bookkeeping at tool boundaries

There is already a test that documents the current limitation:
`tests/tui/test_turn_lifecycle.py` asserts that a second reasoning block in
the same turn overwrites the first because `open_box()` clears old lines.

## Problem statement

Hermes already distinguishes reasoning from response. The bug is not semantic.
The bug is representational.

When the model emits a second thinking phase after a tool call, that content is
still reasoning. It is not part of the assistant response. However, the TUI has
no way to append a new reasoning artifact to the message. It can only reopen
the one existing reasoning panel, which destroys earlier reasoning content.

This causes four user-visible problems:

- Earlier thinking disappears within the same turn.
- Copy and search operate on the latest thinking block only.
- The visual order of a turn becomes lossy rather than chronological.
- The UI model diverges from the true agent lifecycle.

## Proposed model

The TUI must treat a `MessagePanel` as a timeline of content blocks rather than
as a fixed shell with one hard-coded reasoning child and one hard-coded
response child.

Within a single assistant message, the TUI must support these block types:

- thinking block
- prose response block
- code block
- tool block

Tool blocks are part of the same assistant-turn chronology as thinking and
response. A design that preserves multiple thinking blocks but still leaves
tool blocks outside the message-owned timeline is not sufficient for the final
state described by this spec.

### Semantic rule

Reasoning remains reasoning even when it appears:

- before any response text
- between tool calls
- after earlier response prose in the same assistant turn

The TUI must never silently reclassify later reasoning as normal response text
just because a response block already exists.

### Display rule

Each distinct open-to-close reasoning phase becomes one `ThinkingBlock`
instance in the current `MessagePanel`. Reopening reasoning in the same turn
creates a new block. It must not clear or rewrite prior blocks.

## Block lifecycle

This section defines the required runtime behavior.

### Start of message

At the start of a new assistant message, `MessagePanel` has no thinking blocks.
It may either:

- own one bootstrap prose block immediately, for compatibility with the
  current `response_log` contract, or
- lazily create the first prose block on first response output

Both behaviors are acceptable during migration. The final implementation must
keep an always-addressable prose destination for live response streaming.

### On first reasoning delta

When the CLI bridge receives the first reasoning delta for the current phase,
the app must:

1. create a new `ThinkingBlock` for the current `MessagePanel`
2. mark it as the active thinking block
3. stream deltas into that block until the phase closes

### On more reasoning deltas in the same phase

While a thinking phase is open, deltas append to the active thinking block.

### On reasoning close

When the phase closes, the active thinking block flushes any partial line,
switches to its closed state, exposes collapse affordances, and remains mounted
in the message timeline.

### On second reasoning phase in the same turn

When another reasoning phase starts later in the same assistant turn, the app
must create a second `ThinkingBlock`. It must not reopen or clear the prior
block.

### On response prose

Response prose continues to route through `ResponseFlowEngine` and prose/code
widgets. Thinking blocks are separate siblings in the same message timeline.

### On turn end

Any open thinking block must flush and close. The block remains visible as part
of the finished message.

## Ordering requirements

The message timeline must preserve the order in which blocks become visible.
This is the main behavioral requirement of the change.

Given a turn like this:

1. reasoning
2. tool call A
3. reasoning
4. visible response
5. tool call B
6. reasoning
7. final response

the user must see the same order represented in the transcript. A later
thinking block must appear after tool A and before the subsequent response
prose, not be merged into the earlier thinking block near the top.

The current `OutputPanel` architecture makes this difficult because tool blocks
are siblings of `MessagePanel`, not children of it. That architecture is the
main reason the TUI cannot represent a full per-turn timeline correctly.

This spec therefore requires a full timeline strategy:

- each assistant turn owns one `MessagePanel`
- that `MessagePanel` owns all user-visible blocks for the turn
- tool blocks for that turn are mounted inside the owning `MessagePanel`
- thinking, tool, prose, and code blocks appear in strict chronological order

The implementation may use compatibility shims during refactor, but the final
architecture must make `MessagePanel` the owner of the entire turn transcript.

## Proposed widget architecture

This change needs a new message-internal block list instead of fixed singletons
for reasoning and response, and it also needs message-level ownership of tool
blocks.

### New concepts

Add these concepts to `hermes_cli/tui/widgets.py`:

- `ThinkingBlock`
  - replaces the current single-use role of `ReasoningPanel`
  - owns one thinking phase from open to close
  - keeps current visual treatment: dim, italic, left gutter, collapsible on
    close
- `MessageToolBlock`
  - wraps the existing tool block UI or reuses `ToolBlock` inside
    `MessagePanel`
  - represents one completed or streaming tool phase in the message timeline
- `MessagePanel._content_blocks`
  - ordered list of mounted blocks owned by the message
- `MessagePanel._active_thinking_block`
  - reference to the currently open thinking block, or `None`
- `MessagePanel._active_prose_block`
  - current prose destination for response text, if needed by the chosen
    implementation

### MessagePanel responsibilities

`MessagePanel` must own creation and ordering of its content blocks.

Required helpers:

- `open_thinking_block(title: str) -> ThinkingBlock`
- `append_thinking(delta: str) -> None`
- `close_thinking_block() -> None`
- `open_message_tool_block(...) -> MessageToolBlock`
- `append_message_tool_block(...) -> None`
- `close_message_tool_block(...) -> None`
- `ensure_prose_block() -> CopyableBlock`
- `mount_message_block(block, before_anchor=...) -> None`

`MessagePanel` must stop assuming there is one permanent `_reasoning_panel`.
It must also stop assuming tool UI lives outside the message tree.

### ThinkingBlock responsibilities

`ThinkingBlock` may reuse most of the current `ReasoningPanel` behavior, but it
must become single-phase and append-only after mount:

- `open_box()` initializes only the newly created block
- `append_delta()` streams into that block only
- `close_box()` closes that block only

It must not contain logic that clears some prior sibling block. Resetting state
on `open_box()` is fine for a freshly created widget, but reopening the same
instance for a second phase is forbidden by design.

## App bridge changes

The app-level bridge in `hermes_cli/tui/app.py` must stop routing reasoning to
"the current message's one reasoning panel" and instead route it to the current
message's active thinking block.

Required behavior:

- `open_reasoning()` calls `msg.open_thinking_block(title)`
- `append_reasoning()` calls `msg.append_thinking(delta)`
- `close_reasoning()` calls `msg.close_thinking_block()`

The helper name `_current_reasoning()` no longer matches the model. Replace it
with a message-level helper that returns the current `MessagePanel`, not a
single reasoning widget.

The same ownership change applies to tool-block mounting APIs. Any app helper
that currently mounts tool UI directly into `OutputPanel` must instead resolve
the current `MessagePanel` and mount the tool block there.

This includes the existing streaming tool-block flow:

- `open_streaming_tool_block(...)`
- `append_streaming_line(...)`
- `close_streaming_tool_block(...)`

The `_active_streaming_blocks` lookup may remain app-level for convenience, but
its values must be blocks mounted inside the owning `MessagePanel`, not direct
children of `OutputPanel`.

## CLI bridge changes

The CLI bridge in `cli.py` already treats reasoning as distinct from response.
That semantic split stays correct.

Required updates:

- `_stream_reasoning_delta()` must continue to call TUI reasoning APIs, but
  those APIs now open and append to distinct thinking blocks per phase.
- `_close_reasoning_box()` must close only the active thinking phase.
- `_reset_stream_state()` must not erase already-mounted thinking blocks in the
  current message.
- the current `if _stream_box_opened: return` suppression in
  `_stream_reasoning_delta()` must be removed or replaced, because later
  reasoning in the same assistant turn is valid and must render as a new
  thinking block rather than being dropped

The replacement rule is:

- if a reasoning phase starts while prose is currently streaming, flush any
  open prose live buffer to its prose block first
- then create a new thinking block in the same message
- continue streaming reasoning into that new block

The presence of earlier response prose in the message must not block later
thinking phases from being rendered.

The `_reasoning_shown_this_turn` flag still solves a different problem: it
prevents the post-response preview path from duplicating reasoning that was
already shown live. Keep that flag unless the implementation replaces it with a
strictly better per-turn state model.

## Response flow integration

`ResponseFlowEngine` must remain the destination for visible assistant response
text. It must not become the destination for thinking content.

Thinking blocks and response blocks therefore have separate ownership:

- thinking: created and owned by the message timeline layer
- response prose and code: created and owned by `ResponseFlowEngine`

If the implementation later introduces a generic `MessageBlock` protocol, both
surfaces can share ordering helpers while keeping separate render logic.

### Bootstrap prose compatibility

The current code expects `MessagePanel.response_log` and an initial
`_response_block`. To reduce churn, the implementation may keep a bootstrap
response block and preserve the `response_log` property as "the first prose
destination for this message." Additional prose or code segments created later
in the message timeline may be tracked separately.

This compatibility rule is important because `LiveLineWidget`, message copy
helpers, and `ResponseFlowEngine` currently assume an always-available prose
destination.

## OutputPanel and turn ownership

`OutputPanel` still owns cross-turn concerns such as scroll state, live-line
streaming, and the terminal-tail trio. That does not change.

What changes is turn ownership:

- `OutputPanel` owns the ordered list of assistant turns
- each turn is one `MessagePanel`
- each `MessagePanel` owns all content blocks for that turn

The current invariant that places tool blocks directly before
`tool_pending/thinking/live_line` must be replaced with a new invariant:

- only top-level turn containers and the live-output trio are children of
  `OutputPanel`
- tool, thinking, prose, and code blocks for a turn are children of that turn's
  `MessagePanel`

This matters because several current helpers assume that adding a tool block is
an `OutputPanel` mutation. After this change, adding a tool block is a
`MessagePanel` mutation, and scroll-follow behavior must be triggered from the
message-level mount path.

## Copy and search behavior

Copy and search behavior must stay predictable when a message has multiple
thinking blocks.

### Copy behavior

Each `ThinkingBlock` must support copying its own content independently.

Message-level "copy full response" behavior must keep excluding thinking unless
the UI explicitly offers a new "copy full message" action. This preserves the
existing semantic boundary between reasoning and final assistant response.

Optional but recommended:

- add "Copy thinking block" to the thinking block context menu
- add "Copy all thinking in message" to the message-level context menu

### History/search behavior

History search preview must continue to prioritize visible response text, not
thinking. Thinking content is auxiliary and may be sensitive or noisy. Do not
change search ranking to prefer thinking.

If message-level full-text search includes thinking at all, it must be a later,
explicit design choice. This spec does not require it.

## Visual design

The UI must keep the current visual distinction between thinking and response.

Thinking block visual rules:

- dim italic content
- left gutter via CSS border
- no response title rule
- collapsible only after close
- visible in transcript after close

When multiple thinking blocks appear in one message, they must look like
separate sections, not one visually continuous slab. The simplest acceptable
treatment is normal vertical spacing from block mounting order. If needed, add
subtle top margin between adjacent thinking blocks, but do not introduce heavy
box chrome.

## Thread-safety requirements

The current thread model remains valid.

From agent/background threads:

- `open_reasoning()`, `append_reasoning()`, and `close_reasoning()` must still
  be called via `call_from_thread`
- thinking block creation and DOM mutation remain event-loop work only

This change must not introduce direct background-thread DOM access.

## Failure and interrupt cases

The design must handle incomplete phases cleanly.

### Interrupted turn

If the agent is interrupted while a thinking block is open, the app must flush
its partial line and close that block. It must not delete the block.

### Missing close event

If a second `open_reasoning()` arrives without a matching close for the prior
phase, the app must auto-close the active thinking block before creating the
new one. This is defensive state recovery. It preserves content and avoids two
simultaneous active thinking blocks in one message.

### Empty phase

If a thinking phase opens and closes without visible text, the implementation
must not leave an empty visible block in the transcript.

The required behavior is staged-open:

- `open_reasoning()` records pending phase state on the current message
- the actual `ThinkingBlock` widget is mounted on first non-empty
  `append_reasoning()`
- `close_reasoning()` clears the staged phase if no content was ever appended

This rule removes ambiguity around empty phases and matches the current bridge
shape, where `open_reasoning()` may arrive before the first content delta.

## Migration plan

This change can land incrementally.

### Phase 1

Introduce `ThinkingBlock` and message-owned block helpers while keeping the
existing `ReasoningPanel` code available during refactor if that reduces risk.

### Phase 2

Switch app bridge methods to message-level block helpers.

### Phase 3

Update tests to validate multiple preserved thinking blocks in one message.

### Phase 4

Remove any temporary compatibility shims that still allow tool blocks to mount
outside `MessagePanel`.

## Testing requirements

This change must add or update TUI tests. At minimum, cover these cases.

### Unit and widget tests

Add or update tests in `tests/tui/test_reasoning_panel.py` or a renamed file:

- opening one thinking block streams and closes normally
- opening a second thinking block in the same message preserves the first
- reopening after a missing close auto-closes the prior block
- empty thinking phases do not leave empty visual artifacts

### Turn lifecycle tests

Update `tests/tui/test_turn_lifecycle.py`:

- replace the current overwrite assertion with preservation assertions
- verify two or more thinking blocks remain mounted in one message
- verify block order matches actual event order
- verify tool blocks for a turn are mounted under that turn's `MessagePanel`,
  not as direct `OutputPanel` children

### Bridge tests

Update `tests/cli/test_reasoning_tui_bridge.py`:

- multiple open/append/close cycles in one turn create multiple TUI blocks
- `_reset_stream_state()` does not remove already-mounted thinking blocks
- post-response preview path does not duplicate already-streamed thinking
- reasoning that starts after response prose has already begun creates a new
  thinking block instead of being suppressed

### Integration tests

Add an integration test that simulates:

1. reasoning
2. tool output
3. reasoning
4. response text

and asserts that both thinking blocks remain visible and ordered.

Add another integration test that simulates:

1. response text
2. reasoning
3. more response text

and asserts that the later thinking phase is preserved as a separate block in
the same message.

## Acceptance criteria

This spec is complete when all of the following are true:

- one assistant message can display multiple preserved thinking blocks
- later thinking does not overwrite earlier thinking in the same turn
- thinking stays visually distinct from response prose
- block order is chronological within the message transcript
- tool blocks for a turn are owned by that turn's `MessagePanel`
- reasoning that starts after response prose is already visible still renders
- existing thread-safe update patterns remain intact
- tests cover multi-phase reasoning behavior explicitly

## Open questions

This spec leaves two decisions to implementation review.

### Should tool blocks eventually move under MessagePanel?

Yes for architectural cleanliness, maybe not in the first patch. The current
spec does not require it if multiple thinking blocks can land safely without
ordering regressions.

### Should message-level copy include thinking?

Not by default. The safer default is to keep "response" and "thinking"
separate, then add explicit copy affordances for thinking later if useful.
