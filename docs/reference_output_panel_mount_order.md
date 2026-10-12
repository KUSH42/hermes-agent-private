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

**All dynamic content mounts use `output._live_anchor()` as the canonical anchor:**

`_live_anchor()` returns the first present of (LiveLineWidget, ThinkingWidget), or None if neither is composed.
If the anchor is None the mount is skipped (logged at DEBUG).

| Widget | Call | Mount target |
|---|---|---|
| MessagePanel | `output.new_message()` | `output.mount(mp, before=output._live_anchor())` |
| UserEchoPanel | `app.echo_user_message()` | `output.mount(uep, before=output._live_anchor())` |
| InlineMediaWidget | `app._mount_inline_media_widget()` | `anchor = output._live_anchor(); output.mount(widget, before=anchor)` |

**Why this works across turns:** When turn N+1 starts, new content is inserted at `before=output._live_anchor()`. Turn N's ToolBlocks/STBs (already mounted before the live anchor) stay correctly ordered *between* turn N's MessagePanel and turn N+1's UserEchoPanel. No orphaning.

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
