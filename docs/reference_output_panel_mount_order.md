---
name: OutputPanel mount order — canonical widget ordering contract
description: The invariant layout order in OutputPanel and the correct anchor for all dynamic mounts
type: reference
originSessionId: 66c9c022-2174-4259-82c9-399028aab58c
---
**OutputPanel compose order (fixed children, always present):**
```
StartupBannerWidget   (always present; display toggled by skin/startup state)
[...dynamic content mounts here, before `_live_anchor()`...]
OutputPanelScrollBadge  (mounted in on_mount() via before=live_anchor())
LiveLineWidget        (always present)
ThinkingWidget        (display:none by default; activated during streaming)
```

**Dynamic mount order:** Dynamic content mounts before the live anchor,
except `MessagePanel`, which mounts after the latest `UserMessagePanel` when
one exists. Without a user panel, it mounts before the live anchor.

`_live_anchor()` returns the first present of (LiveLineWidget, ThinkingWidget), or None if neither is composed.
If the anchor is None the mount is skipped (logged at DEBUG).

| Widget | Call | Mount target |
|---|---|---|
| MessagePanel | `output.new_message()` | `output.mount(mp, after=<last UserMessagePanel>)`; without a user panel, `output.mount(mp, before=output._live_anchor())` |
| UserEchoPanel | `app.echo_user_message()` | `output.mount(uep, before=output._live_anchor())` |
| InlineMediaWidget | `app._mount_inline_media_widget()` | `anchor = output._live_anchor(); output.mount(widget, before=anchor)` |

**Why this works across turns:** The table above owns dynamic mount order.
Dynamic content mounts before the live anchor, except `MessagePanel`, which
mounts after the latest `UserMessagePanel` when one exists. Without a user
panel, it mounts before the live anchor. Views inside a message shell use
resolved display keys. `TranscriptStore.mount_order_key` resolves durable
anchors, and `transcript/store.py::display_order_key` owns their comparison.
OutputPanel paging and cursor comparisons keep integer `entry_seq` order.

## Order of prose and live widgets

Inside a `MessagePanel`, prose admitted before a tool's mounting event appears
above the tool. Prose admitted after the event appears below the tool. A live
`ToolPanel` or `SubAgentPanel` keeps its sibling order. Archive views and the
stream preview move around live tools.

`services/stream_ingress.py::MOUNTING_KINDS` owns the boundary events.
`_Pending.order_after` carries the preceding archive entry. Admission selects
one generation identity for both capture and projection. An adopted generation
keeps its original anchor and admission ordinal. The tool entry stores both
values for reload. Old archives and nested tools retain compatibility ordering.

`TranscriptService.order_gap` separates preview text across mounting events.
The preview shows the earliest pending gap. Rendered segments release held
preview lines through raw byte intervals under
`transcript/policy.py::PREVIEW_CONSUMED_RANGES`. Selection ranges keep their
separate copy contract.

These rules implement [placement stability](concept.md#ux-guarantees-the-contract-these-intents-create).

**Bugs this prevents:**
- `before=output.live_line` → STBs land between ThinkingWidget and LiveLineWidget; after next turn they're stranded below the new turn's content
- `panel.mount(tb)` (no anchor) → appends ToolBlock at END of MessagePanel, after response text (wrong visual order)
- `ThinkingWidget.activate()` changing display toggles virtual height — when it was at the top of OutputPanel (before any messages), every toggle caused a layout shift and scroll position corruption

**Integration tests:** `tests/tui/test_mount_order.py` (12 tests)

**Archive mode:** The top spacer, historical entries, bottom spacer, and session
chrome precede the live anchor. Session transitions remove owned history and
chrome while preserving `LiveLineWidget`, `ThinkingWidget`, and the scroll badge.
Resume adds one banner. Generated recap belongs to session chrome, not the archive.
See [output history C](output-history-c.md) for ownership and verification.
