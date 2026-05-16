---
name: OutputPanel mount order — canonical widget ordering contract
description: The invariant layout order in OutputPanel and the correct anchor for all dynamic mounts
type: reference
originSessionId: 66c9c022-2174-4259-82c9-399028aab58c
---
**OutputPanel compose order (fixed children, always present):**
```
StartupBannerWidget   (always present; display toggled by skin/startup state)
[...dynamic content mounts here, before ThinkingWidget...]
OutputPanelScrollBadge  (mounted in on_mount() via before=live_anchor())
LiveLineWidget        (always present)
ThinkingWidget        (display:none by default; activated during streaming)
```

**All dynamic content mounts use `output._live_anchor()` as the canonical anchor:**

`_live_anchor()` returns the first present of (LiveLineWidget, ThinkingWidget), or None if neither is composed.
If the anchor is None the mount is skipped (logged at DEBUG).

| Widget | Call | Mount target |
|---|---|---|
| MessagePanel | `output.new_message()` | `output.mount(mp, before=output.query_one(ThinkingWidget))` |
| UserEchoPanel | `app.echo_user_message()` | `output.mount(uep, before=output.query_one(ThinkingWidget))` |
| InlineMediaWidget | `app._mount_inline_media_widget()` | `anchor = output._live_anchor(); output.mount(widget, before=anchor)` |

**Why this works across turns:** When turn N+1 starts, new content is inserted at `before=ThinkingWidget`. Turn N's ToolBlocks/STBs (already mounted before ThinkingWidget) stay correctly ordered *between* turn N's MessagePanel and turn N+1's UserEchoPanel. No orphaning.

**Bugs this prevents:**
- `before=output.live_line` → STBs land between ThinkingWidget and LiveLineWidget; after next turn they're stranded below the new turn's content
- `panel.mount(tb)` (no anchor) → appends ToolBlock at END of MessagePanel, after response text (wrong visual order)
- `ThinkingWidget.activate()` changing display toggles virtual height — when it was at the top of OutputPanel (before any messages), every toggle caused a layout shift and scroll position corruption

**Integration tests:** `tests/tui/test_mount_order.py` (12 tests)
