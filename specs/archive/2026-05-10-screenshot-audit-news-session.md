# Screenshot Audit — 2026-05-10 — kimi-k2.6 "gimme the news" session

**Source:** `/home/xush/Screenshot from 2026-05-10 00-23-49.png`
**Session:** `20260510_000850_e59cf3`
**Model:** kimi-k2.6 (Nous Research)
**Reviewer:** screenshot pass
**Status:** FINDINGS

---

## Severity legend

- **HIGH** — broken render / data loss / unreadable user-facing output
- **MED**  — visual / discoverability / contract drift, fixable without rearchitecture
- **LOW**  — polish, microcopy, stale labels

---

## HIGH-1 — Streaming content duplication in reasoning channel renders nonsensical text

**Where:** Assistant turn body, lines 1–2 (numbered code-block-styled rows) under the "△ Matrix" header.

**Observed text (line 1, verbatim):**

> `one sec fetching fetching the fetching the freshest fetching the freshest cope fetching the freshest cope from fetching the freshest cope from fetching the freshest cope from the fetching the freshest cope from the…`

**What this is:** the model emitted progressive token deltas of the phrase *"one sec fetching the freshest cope from the interwebs"*, but each successive delta appears to have been **appended whole** instead of diffed against prior content. Every prefix substring of the final phrase is present concatenated to the next-longer prefix.

**Root cause hypothesis:** the R-B1 stream-content dedup (`_commit_to_log` / `_apply_write_to_log`, IMPLEMENTED 2026-05-09 per project memory) only dedups **per-line whole-write commits**. This payload looks like **token-level streaming where each delta is a cumulative substring of the previous emit + N new tokens** — i.e. the provider sent:

```
"one sec fetching"
"one sec fetching the"
"one sec fetching the freshest"
"one sec fetching the freshest cope"
…
```

…and the renderer treated each as an additive write rather than a replacement. Existing dedup keys on `(role, idx, hash)` won't trigger because each emit is a different string.

**Fix (high-level):**

1. Detect cumulative-prefix streaming (current chunk starts-with(previous chunk)) and treat as **replace-tail** instead of **append**.
2. For the inline-prose log, the heuristic should live in `services/feedback.py` or wherever raw chunks land before commit. Tag the chunk with `stream_mode=cumulative|delta` and let the resolver collapse.
3. If the provider adapter knows it's cumulative-stream (anthropic-style `text_delta` vs openai-style `content` snapshots), the adapter — not the renderer — must normalize to delta-only **before** the chunk reaches the response flow.

**Tests required:**

- `test_stream_cumulative_prefix_collapse` — feed 5 cumulative-prefix chunks, assert final RichLog content == longest prefix only.
- `test_stream_cumulative_then_delta_mix` — provider switches mid-message (cumulative for 4 chunks, delta-only for next 4). Assert no duplication.
- `test_stream_cumulative_with_emoji_at_boundary` — cumulative chunk ends in 4-byte codepoint, next chunk starts with same emoji; ensure no UTF-8 split corruption.

---

## HIGH-2 — Prose content mis-routed to code-block renderer

**Where:** same response, lines 1–2.

The streaming text above is rendered with **left-margin line numbers ("1", "2") and a code-block left rule** — i.e. routed through the code/markdown-fence renderer, not the prose flow.

**Observed:** `1   one sec fetching ...` ... `2    fetching the freshest cope from the interwebs… omg bestie wants the tea :tea: let me just pull up the current headlines real quick`

This is conversational prose. Routing it to the code renderer:

1. Forces a monospace/numbered frame around what should be free-flowing chat.
2. Disables word-wrap heuristics → the line bleeds off-screen right (line 1 is clipped past viewport).
3. Skips emoji rendering (`:tea:` shortcode is **not converted to 🍵** — proof the prose pipeline didn't run).

**Root cause hypothesis:** the streaming text contains raw newlines or whitespace that triggers fence detection. Most likely `response_flow.py` is matching a heuristic like "starts with N spaces" or "looks like indented block" and lifting it into a `code` block. With cumulative streaming (HIGH-1), the chunk eventually contains enough whitespace patterns to false-positive.

**Fix:**

- The fence detection in `body_renderers/` (or upstream parser) must require an **explicit ``` fence open** or a markdown code-indent (4+ leading spaces *and* a preceding blank line). Heuristic guesses on streaming chunks are forbidden.
- If a block was opened mid-stream and the close-fence never arrives by stream end, **demote to prose** at finalization rather than leaving the user staring at a numbered chat message.

**Tests required:**

- `test_prose_with_indent_in_middle_does_not_become_code` — chunk contains `"  some indented thought"` mid-prose; assert renderer = prose.
- `test_unclosed_fence_demotes_at_finalization` — open ` ``` ` arrives, close never does, finalization runs; assert demoted to prose with literal backticks.
- `test_emoji_shortcode_renders_in_prose` — `:tea:` in prose flow → 🍵 in output Strip.

---

## HIGH-3 — Tool call body has no PHASE chrome (naked one-liner)

**Where:** Below the prose, the tool call appears as a single bare line:

> `browser_navigate(url="https://www.reuters.com")`

No phase glyph (no `◌`/`▶`/`✓`/`✗`), no status text, no header rule, no body frame. Compare to `docs/concept.md` v3.6 contract: every tool call MUST have a header (KIND glyph + name + status) regardless of DENSITY.

**Hypothesis:** the tool block was emitted **before** the `ToolGroup` mounted its header, OR the body renderer for `browser_navigate` (per `body_renderers/browser_navigate*.py`) is rendering its own one-liner *outside* the standard tool block frame.

**Verify:** check `body_renderers/browser_navigate.py` — does its `render_header` flag get respected? Compare to BASHHDR-1/2 fix (project memory: `render_header=True explicit on bash ToolSpec`). Possible the same fix is needed on browser tools.

**Fix:**

- Audit all `body_renderers/browser_*.py` for `render_header` flag default. If unset, set to `True`.
- Add an IL gate (extension of `ILTOK-1` or new `ILBR-1`): every browser_* tool call must produce a header line containing the KIND glyph. Concept doc is FROZEN through 2026-05-11, so this gate is added under "bug-fix to existing clauses" interpretation (existing concept already requires headers).

**Tests required:**

- `test_br_navigate_renderer_emits_header` — render `browser_navigate` ToolCall, assert header line with glyph present.
- Same for `browser_console`, `browser_snapshot`, `browser_click`, `browser_type`.

---

## MED-1 — Emoji-suffix dedup misses "for u 🐸" boundary

**Where:** Response prose:

> `ew u actually read the news? ... lemme pull some actual stories for u 🐸`
> `some actual stories for u`

The phrase `some actual stories for u` repeats verbatim across the emoji line break. The DEDUP-1/2 fix (`_last_prose_idx routing in _write_prose_inline_emojis`, IMPLEMENTED 2026-05-09) was supposed to handle this. It evidently doesn't catch the case where the **previous prose line ends with `<text> <emoji>`** and the next emit is **the bare `<text>` again** (no emoji).

**Fix:**

- In `_write_prose_inline_emojis`, when a new prose write arrives and `_last_prose_idx` is set, additionally check: does the last committed line, **stripped of trailing emoji + whitespace**, end with the new write? If yes → suppress.
- Add `test_prose_dedup_strip_trailing_emoji_then_match` covering exactly the screenshot's pattern.

---

## MED-2 — Banner ASCII art clipped on left edge

**Where:** Top-left of startup panel:

```
   /####/         \\####\\
   /####/_________\\####\\
  /############################\\
  /############################\\
```

The leading `/` of the wider rows is at column 2; the framing border is at column 0. Visually OK but the **first two narrow rows** show `/####/` at column 4-ish while the wide rows start at column 2. Inconsistent indent → the silhouette looks broken.

**Hypothesis:** banner is an ASCII payload with hardcoded indent designed for a wider panel, and the current panel width (looks ~50 cols) is one column too narrow → overflow caused renderer to crop one leading char from wide rows. (Not from narrow rows, because they fit.)

**Fix:**

- `startup/banner_geo.py` (or whatever owns the geometry): when measured panel width < banner ideal width, **scale or center** uniformly, never clip. If clipping is unavoidable, drop the entire wide-row art and fall back to a smaller banner variant.
- Clear `~/.cache/hermes/banner_geo` after fix (per memory rule on banner cache).

---

## MED-3 — Available Skills panel: cascade of "…+N more" truncations

**Where:** Skills list:

```
autonomous-ai-agents: claude-code, codex, hermes-agent, opencode
creative: architecture-diagram, baoyu-comic …+10 more
data-science: jupyter-live-kernel
devops: kanban-orchestrator, kanban-worker …+1 more
general: caveman, code-review-sonnet, frontend-design …+6 more
github: codebase-inspection, github-auth …+4 more
mlops: audiocraft-audio-generation, axolotl …+28 more  ←← !!!
productivity: airtable, linear, maps, ocr-and-documents …+1 more
research: arxiv, blogwatcher, llm-wiki, polymarket …+1 more
software-development: debugging-hermes-tui-commands …+10 more
```

**Problem:** `…+28 more` (mlops) and `…+10 more` (creative, software-development) is **discoverability theater**. The user knows there are skills but cannot see or invoke them from this surface.

**Fix paths (pick one — MED, not HIGH):**

1. **Vertical-fit the panel** to show all skills, scrolling within if needed (panel is currently fixed-height, top-pinned).
2. **Promote** to a paginated overlay (`F2` or `?` to expand). Surface still shows the truncated form on startup but the user has a discoverable expand affordance.
3. **Top-K-by-recency** instead of top-K-alphabetical. The user's recently-invoked skills shown first, plus a stable "and N more, press X to browse" trailer.

Recommend (3) + a discoverable affordance row at panel bottom: `↳ press ? for full skill index`.

---

## MED-4 — Stale `u dismiss` keybind glyph in 961-commits-behind banner

**Where:** Bottom of startup panel:

> `⚠ 961 commits behind — run hermes update to update`
> `   u dismiss   run hermes update to install`

Recent commit `9fc043696` ("feat(banner): replace u-dismiss keybind with /dismiss slash command") replaced the `u` keybind. The banner still renders the `u` letter glyph as the dismiss affordance.

**Fix:**

- `startup/banner.py` (or wherever the version-check banner ack row is composed) — replace `u dismiss` with `/dismiss` (slash-command form) to match the new contract.
- If the banner rendering happens via cached geometry, clear the cache: `rm -rf ~/.cache/hermes/banner_geo ~/.cache/hermes/banner_data`.

---

## MED-5 — Duplicate `△ Matrix` agent label

**Where:** Two `△ Matrix` rows appear:

1. Above the assistant response (header for the turn) — expected.
2. Above the input prompt (`> Type a message · @file ...`) — unexpected. The composer should not mirror the agent label; only the just-written turn should be tagged.

**Hypothesis:** the AgentNamePlate widget is mounting both inside the response panel AND inside the composer header strip. Likely a regression from the recent statusbar/banner work (commits 7e72760dc, efd18c5fc).

**Fix:**

- Find the `△ Matrix` mount sites — `grep -r "△ Matrix\|nameplate" hermes_cli/tui/`. Constrain to **one mount in the OutputPanel turn header**. The composer must not render the nameplate.
- Add `test_nameplate_single_mount_per_turn` invariant — DOM query for nameplate widgets returns exactly one per turn.

---

## LOW-1 — Warning-triangle (`△`) glyph for agent presence is wrong semantic

The `△` character in the Unicode "warning sign" family signals **caution / error**. Using it as the static presence/identity glyph for the assistant agent ("Matrix") communicates "warning: Matrix" to a cold reader.

Use a neutral identity dot (`●`, `▸`, `◆`) or a phase-aware glyph (`▶` while streaming, `●` once settled). Reserve `△` / `⚠` strictly for actual warnings (e.g. the 961-commits-behind row, which uses it correctly).

---

## LOW-2 — Footer affordance row is sparse vs the available keymap

**Footer:** `F1 help · ^F search · / cmd · ^J session`

Four affordances surfaced. The keybinding system supports far more (history, dismiss, focus cycle, plan toggle, etc.). Either:

- Cycle the visible affordances by composer mode (CHAT vs PLAN vs SLASH-PICKER) — affordances should be **mode-aware**, not a static list.
- Or surface a `^?` "show all keys" affordance that opens the full keymap overlay.

Also: the affordance separators alternate `·` (middle dot) — fine, but `/ cmd` reads as "divide cmd" because the leading slash isn't visually distinguished from the separator. Quote it: `` `/` cmd `` or use a wider separator (`  ·  `).

---

## LOW-3 — Status bar context% reads "10%" for what looks like a fresh session

`kimi-k2.6 · ▪▫▫▫▫▫▫▫▫▫ · 10% · 20.6K/262.1K ctx`

Math checks out (20.6/262.1 ≈ 7.9% rounded up to 10% with one bar lit), but a user with a 15-second-old session sees "10% used" and thinks something's leaking. Either:

- Show **2 decimal places** at low percentages (`7.9%`) and round-up only above 10%.
- Or split the bar into 20 segments instead of 10 so the visual grain matches the percent grain.

---

## Convergence note

This screenshot is the strongest single argument for **why HIGH-1 (cumulative-prefix streaming) and HIGH-2 (renderer mis-routing) need fixing before the concept-doc freeze lifts on 2026-05-11**. The current state means a real user asking a real question gets an unreadable wall of repeated text. No amount of v3.7-clause polish helps when the core stream-to-prose pipeline produces this output.

**Recommended order:**

1. HIGH-1 (cumulative-prefix dedup) — blocks legibility of every streaming model emit.
2. HIGH-3 (browser tool header) — easy fix, IL gate prevents regression.
3. HIGH-2 (fence false-positive) — depends on HIGH-1 fix to know if the fence trigger goes away once the text isn't garbage.
4. MED-1..5 in any order.
5. LOW-1..3 deferrable.

See companion spec `2026-05-10-news-session-fixes-spec.md` for implementation contracts.
