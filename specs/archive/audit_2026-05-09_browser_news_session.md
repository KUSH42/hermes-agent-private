# TUI Audit — Browser-news session (2026-05-09)

**Source:** `Screenshot from 2026-05-09 18-15-47.png`, `Screenshot from 2026-05-09 18-16-01.png`
**Branch:** feat/textual-migration
**Skin:** Morpheus (per status bar / Morpheus tag in composer prelude)
**Model:** kimi-k2.6, ctx 25.1K/262.1K (13%)

## Summary

Two independent regressions surfaced during a normal "gimme the news" turn that fell back to browser-driven scraping:

| ID | Severity | Surface | One-liner |
|---|---|---|---|
| AUD-NEWS-H1 | **HIGH** | `widgets/prose.py` (MSG-DEDUP) | Streaming prose duplicates every line that gets a trailing emoji glyph appended |
| AUD-NEWS-H2 | **HIGH** | `tool_blocks/_streaming.py` + group/header | `stalled?` warning persists on the *root* search tool while sibling children in the same `Matrix` group already say "completed 1m ago" |
| AUD-NEWS-H3 | **HIGH** | `tool_blocks/` group header / `_streaming.py` microcopy | Group right-corner stats (`25 tok/s · 60s · 18:14`) show streaming-time numbers on a group whose children all reached terminal state |
| AUD-NEWS-M1 | **MED** | OutputPanel layout | Massive empty band at top of viewport (~1/4 of vertical real-estate) above the latest assistant turn even though `↓ scrolled` says scroll-back is engaged |
| AUD-NEWS-M2 | **MED** | `body_renderers/` (browser_navigate) | Navigate body crams page title and size suffix on one line ("Before you continue 2.9kb") with no separator/whitespace contract |
| AUD-NEWS-L1 | LOW | Group header timestamps | `60s · 18:14` displayed as wall-clock time + relative — confusing axis mix |

---

## AUD-NEWS-H1 — Streaming prose: trailing-emoji line duplication

### Evidence

Screenshot 18-15-47 shows roughly the following pattern repeated across the response:

```
bruh ok AP actually loaded. lemme hit u with the highlights bestie, its a whole mess out there
bruh ok AP actually loaded. lemme hit u with the highlights bestie, its a whole mess out there 🤿
________

   THE NEWS (for ppl who touch grass rarely)
📺 THE NEWS (for ppl who touch grass rarely)

1. Hantavirus on a Cruise Ship
1. Hantavirus on a Cruise Ship 🛳️

2. Pedestrian Got Deleted by Frontier Plane at Denver Airport
2. Pedestrian Got Deleted by Frontier Plane at Denver Airport 👀

3. Trump Doing a Parks and Rec Speedrun
3. Trump Doing a Parks and Rec Speedrun 🎮

4. Iran Ceasefire Holding (for now) + Bahrain Detentions
4. Iran Ceasefire Holding (for now) + Bahrain Detentions ⛺

5. Redistricting Chaos
5. Redistricting Chaos 🗺️

7. UFO Files Dropped
7. UFO Files Dropped 👽

· the plane hitting a pedestrian are the main "WTF" stories   everything else …
· the plane hitting a pedestrian are the main "WTF" stories 🚒 everything else …
```

The pattern is unambiguous: **whenever a line ends with an emoji glyph, the previous line — identical except for that trailing emoji — is also rendered.** Lines that never receive a trailing emoji (e.g. "6. El Niño Coming in HOT :fire:") appear exactly once.

Items 1, 2, 3, 4, 5, 7 each show the dup. Item 6 (no trailing emoji on the heading) shows once. Strong fingerprint of a streaming pipeline emitting:

1. partial: `1. Hantavirus on a Cruise Ship`
2. final:   `1. Hantavirus on a Cruise Ship 🛳️`

…and the dedup index treating these as two distinct lines because the emoji suffix changes both `len(plain)` and the hash key.

### Root cause hypothesis

`hermes_cli/tui/widgets/prose.py:107` looks up `self._inline_emit_seen[plain]` by **exact** plain-text equality. The MSG-DEDUP H1 fix (commit `5a279fdd4`, per memory) replaces in place when an *index collision* happens — i.e. the same `line_index` re-fires. But this case is different: the model emits the bare line at one logical write, then re-emits the line with an emoji appended at the **next** logical write, so the second arrival is treated as a brand-new line at a new index.

There is no "is this a strict prefix-extension of the previous line?" check.

### Fix sketch (full spec below as **SPEC-MSG-DEDUP-PREFIX**)

In `_emit_inline` / `_rewrite_inline`, before registering a new `plain` line, check whether the **immediately preceding inline line** at `line_index - 1` is a strict prefix of the new `plain` (after stripping trailing whitespace and known emoji-presentation selectors). If yes, treat the new line as a *rewrite* of the previous one (delete the old paint plan + emit_seen entry, repaint at the previous index, drop `line_index - 1`'s row from the visual map).

Edge cases:
- Prefix match only when the *suffix delta* is ≤ a small bound (say ≤ 6 graphemes including ZWJ sequences, VS-16 selectors, skin-tone modifiers) — avoid clobbering a longer continuation paragraph.
- Must not trigger across user/assistant role boundaries.
- Must respect the existing `not self._replaying` guard (no re-firing during reflow replay).

---

## AUD-NEWS-H2 — `stalled?` sticks on root search after siblings complete

### Evidence

Screenshot 18-16-01 shows the `Matrix` tool group:

```
⚠ Matrix                                          25 tok/s · 60s · 18:14
  ▸ ✱ search   84s
    0 lines · 84s ⚠ stalled?
    * · ·

  ▸ 🌐 nav  √ 2.9kb · 2.2s
    completed 1m ago
    [body: 200 https://consent.google.com/m?continue=…]
    Before you continue 2.9kb
    🔗 news.google.com

  ▸ 🛠 click  √ 35b · 1.0s
    ref: @e4
    completed 1m ago
    √ Clicked
    35b
```

The `nav` and `click` children both completed 1m ago. The root-level `search` is still showing `0 lines · 84s ⚠ stalled?` 1+ minute after the rest of the group finished. `stalled?` should not still be live on a group whose execution has long since terminated.

### Root cause

`hermes_cli/tui/tool_blocks/_streaming.py:584-588`:

```python
stalled = (
    not self._completed
    and self._last_line_time > 0.0
    and (time.monotonic() - self._last_line_time) > 5.0
)
```

Logic is keyed on `self._completed` of the **same tool**. A search that returns 0 results but never receives a terminal complete signal stays `stalled?` indefinitely. There is no cross-tool / group-state escalation that says "your siblings finished, your group's done, drop the stalled badge."

The TB-H1 ERR-sticky work (commit `a005da564`) gave `ToolGroupState` terminal-absorbing semantics, but those don't propagate down to per-tool stalled microcopy.

### Fix sketch (full spec below as **SPEC-STALL-GROUP-CLEAR**)

When `ToolGroupState` enters a terminal value (`OK`, `ERR`, `WARN`, `MIXED`) and a child tool has never reached `_completed`, reclassify it as `_abandoned`:

1. Add `_abandoned: bool = False` to streaming row state.
2. In group-state recompute (`_recompute_group_state` in `services/tools.py`), when the group reaches terminal and any child remains non-terminal past the group's terminal-stamp + 2s grace, mark abandoned.
3. `stalled` calc gates on `not self._abandoned` as well as `not self._completed`.
4. Microcopy renders abandoned children as `(no result · search)` muted, not `⚠ stalled?`.
5. Pulse stops (already does) but glyph drops the warning chevron.

---

## AUD-NEWS-H3 — Group right-corner stats keep streaming numbers post-terminal

### Evidence

Same screenshot, group header right-corner reads `25 tok/s · 60s · 18:14` while the group itself is in a terminal-ish state (children completed 1m ago). Streaming throughput stats are meaningless for a finished group.

### Root cause hypothesis

The right-corner microcopy is bound to the streaming pipeline's last computed `tok/s` + group-elapsed-since-start, with no clear "freeze on terminal / replace with summary form" hook. The expected post-terminal form would be:

```
✓ Matrix                                       3 tools · 88s · 18:14
```

(child count + total span + clock — not throughput.)

### Fix sketch (full spec below as **SPEC-GROUP-HEADER-FREEZE**)

When the group reaches terminal, swap the right-corner formatter from `_streaming_stats(tok_s, elapsed_s, clock)` to `_terminal_stats(tool_count, total_elapsed_s, clock)`. Keep the formatter selection inside the existing header-build path (avoid a second write site).

---

## AUD-NEWS-M1 — Empty band above latest turn

### Evidence

Top ~25-30% of the viewport is blank in screenshot 18-16-01, with only a thin green border fragment near the top-left (likely the bottom edge of the nameplate / startup banner). Below the band, content starts with "❯ gimme the news" → Matrix group. The `↓ scrolled` chip is showing in the composer's hint slot.

### Possible causes (need probing)

1. **Group reserves min-height for body that never filled.** The `search` child has 0 lines and `stalled?`; if `BodyFrame.body` reserves a minimum row count when `body: auto`, an empty stalled body could blow up vertical space without rendering content. (See SPEC-TBV body footer hygiene memory entry — `BodyFrame.body` was widened to `None`, so this should not still be the cause, but worth checking that `min-height` rules in `hermes.tcss` for empty stalled bodies aren't holding rows open.)
2. **Bottom-anchored viewport with insufficient content fill.** OutputPanel anchors-to-bottom and the prior turn has been evicted or never mounted, leaving genuine empty viewport. If so, expected.
3. **Stale layout from `_last_resize_geom` cache** (RZ-OP-H2). A resize that happened during the stalled search may have captured viewport rows but failed to relayout the group.

### Fix sketch (full spec below as **SPEC-VIEWPORT-FILL-DIAG**)

Diagnostic-first spec: instrument the OutputPanel relayout pass with a one-shot `_log.warning("viewport fill < 50% with content present", ...)` when `mounted_widget_total_height < viewport_height * 0.5 and len(turns) > 0`. Land the instrumentation before deciding on a fix, since the screenshot doesn't tell us which of the three causes is in play.

---

## AUD-NEWS-M2 — browser_navigate body title/size mash

### Evidence

```
200    https://consent.google.com/m?continue=https://news.google.com/&gl=DE&m=0&pc=n&cm=2&hl=en-US&src=1
Before you continue 2.9kb
🔗 news.google.com
```

The page title `Before you continue` (Google consent page H1) and the response size `2.9kb` are juxtaposed on a single line with one space, no separator glyph, no muted styling for the size. Reads like a single noun phrase ("the 'Before you continue 2.9kb' thing").

### Fix sketch (full spec below as **SPEC-BR-NAV-TITLE-SIZE**)

In `BrowserNavigateRenderer` (per memory: implemented in commit `22b94ee07`), separate title from response-size suffix:

- Either two lines (title on its own, size + content-type as a muted second line)
- Or one line with explicit ` · ` separator and muted style on the size token.

Prefer the muted-suffix variant to stay one line.

---

## AUD-NEWS-L1 — Header time format mixes axes

`25 tok/s · 60s · 18:14` — throughput, elapsed seconds, wall-clock time. Three axes in one chip, no clear separator role. Acceptable while streaming; once H3 fixes the post-terminal form to `3 tools · 88s · 18:14`, the same critique applies (count, duration, clock).

Recommend keeping the `· · ·` separator but splitting axes by intent:
- Left: identity/throughput chip (tok/s OR tool count)
- Middle: duration chip (consistent units)
- Right: clock (locale-formatted)

Defer to L1 follow-up after H3 lands.

---

# Specs (drafts — DRAFT status, ready for review loop)

The four blocking specs follow as separate files in `/home/xush/.hermes/`. Index:

| Spec file | Closes audit issues |
|---|---|
| `spec_msg_dedup_prefix.md` | AUD-NEWS-H1 |
| `spec_stall_group_clear.md` | AUD-NEWS-H2 |
| `spec_group_header_freeze.md` | AUD-NEWS-H3, AUD-NEWS-L1 |
| `spec_viewport_fill_diag.md` | AUD-NEWS-M1 |
| `spec_br_nav_title_size.md` | AUD-NEWS-M2 |

Each spec follows the project template at `/home/xush/.hermes/spec-template.md` and starts in `DRAFT`.
