# Layout Audit: OutputPanel + Message Panels

**Date:** 2026-05-09
**Surfaces:** OutputPanel, UserMessagePanel, MessagePanel, ToolPanel (body/footer), ReasoningPanel, CopyableBlock
**Trigger:** Visible misalignment in screenshot — `❯ what is on the news?` user message indent differs from tool block body indent below it.

---

## Frame: Current Layout Model

Two-layer hierarchy with nested indent/gutter contracts:

1. **OutputPanel** — `hermes_cli/tui/widgets/output_panel.py:51–57`. ScrollableContainer; `height: 1fr; overflow-y: auto; overflow-x: hidden`. Hosts UserMessagePanel, MessagePanel, and ToolPanel widgets in temporal order.
2. **UserMessagePanel** — `widgets/message_panel.py:806–829`. `height: auto; margin: 1 0 0 0; padding: 0 2`. Renders `_EchoBullet` (line 685) which inlines `❯ ` as text — chevron is **not** a CSS-positioned element.
3. **MessagePanel** — `widgets/message_panel.py:251–682`. `height: auto; margin: 1 0 0 0`, no padding. Hosts TitledRule, CopyableBlock, ReasoningPanel, ToolPanel.
4. **CopyableBlock (prose)** — `widgets/renderers.py:323–374`. `height: auto; margin: 0 2` — pure whitespace gutter, no accent.
5. **ReasoningPanel** — `widgets/message_panel.py:40–248`. `margin: 0 2`, `padding: 0 1`, `border-left: vkey $reasoning-accent 60%` — gutter is a vkey rail.
6. **ToolPanel** — `tool_panel/_core.py:159–169`. `height: auto; layout: vertical`; tier rules in `hermes.tcss`. Visual accent is `border-left: vkey` per category (`hermes.tcss:861–870`).
7. **BodyPane** — `tool_panel/_footer.py`. `height: auto`, no padding.
8. **FooterPane** — `tool_panel/_footer.py:380`. `height: auto; padding: 0 1`.

Three competing left-edge contracts coexist: **whitespace gutter (margin:0 2)** for prose; **vkey rail border-left (no layout consumption)** for ReasoningPanel and ToolPanel; **inline text bullet** for `_EchoBullet`. None align to the same column.

---

## HIGH

### H1 — User message vs. tool block left edge misalignment
**Files:** `widgets/message_panel.py:810` (UserMessagePanel `padding: 0 2`) vs. `hermes.tcss:861–870` (ToolPanel `border-left: vkey`).

UserMessagePanel content sits at column 3 (after 2-col padding-left). ToolPanel uses vkey border-left for the accent — vkey borders do **not** consume layout space — so body text starts at column 1 (or column 6 inside CodeSection/OutputSection per H/M1). The screenshot shows exactly this: `❯ what is on the news?` is indented further right than the tool body text directly below it.

**Fix:** Either drop UserMessagePanel padding-left to 1 (match a notional 1-cell rail), or add explicit left padding to ToolPanel BodyPane to compensate for the visual weight of the vkey accent. Pick one column and pin all top-level content to it.

### H2 — FooterPane (`padding: 0 1`) vs. body/prose (`margin: 0 2`)
**Files:** `tool_panel/_footer.py:380` vs. `widgets/renderers.py:326`.

Footer chips/stderr tail sit 1 column further LEFT than the body content above. Visible jog at the body→footer boundary inside every ToolPanel.

**Fix:** Change FooterPane to `padding: 0 2` to match BodyPane gutter contract.

### H3 — Tier-dependent `margin-bottom` causes oscillating inter-block rhythm
**File:** `hermes.tcss:878–892`.

```
ToolPanel { margin-bottom: 0; }
ToolPanel.tier-hero, .tier-default { margin-bottom: 1; }
ToolPanel.tier-compact, .tier-trace { margin-bottom: 0; }
ToolPanel.tool-panel--error { margin-bottom: 1; }
```

Sequence default → compact → default produces gaps `1 / 0 / 1` — visual jitter. Screenshot shows two consecutive tool blocks with a visible row gap that does not match the gap above (user→tool).

**Fix:** Pick one rhythm (recommend `margin-bottom: 1` always at top level) and apply density compression INSIDE the ToolPanel (line clamps, body height) rather than collapsing inter-block gaps.

---

## MED

### M1 — `ToolBodyContainer CopyableRichLog padding-left: 0` vs. `CodeSection/OutputSection padding-left: 6`
**File:** `hermes.tcss:636–649`.

Non-ExecuteCodeBlock tool output (shell stderr, search results) bypasses the section wrapper and lands at column 1, while ExecuteCodeBlock output sits at column 6. Cross-tool body alignment is broken.

**Fix:** Pick a single body-content column. Either drop `padding-left: 6` from CodeSection/OutputSection in favour of a single body indent, or wrap all non-section body widgets in a baseline-padded container.

### M2 — Dead base rule
**File:** `hermes.tcss:878`. `ToolPanel { margin-bottom: 0; }` is shadowed by every tier rule below it. Tier class is mandatory at mount time, so the base value never wins. Remove or replace with a comment.

### M3 — Inconsistent gutter philosophy: vkey rail vs. whitespace
**Files:** `widgets/message_panel.py:55` (ReasoningPanel border-left vkey) vs. `widgets/renderers.py:326` (CopyableBlock plain whitespace) vs. `_EchoBullet` inline `❯` text.

Three sibling block types use three different gutter conventions. Visual rail on reasoning suggests structural hierarchy that prose does not share.

**Fix:** Apply a uniform gutter convention across CopyableBlock, ReasoningPanel, _EchoBullet — pick rail or whitespace, not both. If keeping rails, pick category-specific colours that map to a documented contract (assistant accent / reasoning accent / user accent).

### M4 — Adjacent margin-collapse assumption (`margin: 1 0 0 0` on UserMessagePanel + MessagePanel)
**Files:** `widgets/message_panel.py:809` and `:175`.

Both declare `margin-top: 1`. Whether the gap between turn-end and next user message is 1 row or 2 depends on Textual 8.x margin-collapse semantics — not pinned in tests.

**Fix:** Add a targeted test asserting actual rendered gap, or switch to single-source margins (e.g., margin-bottom on MessagePanel only) so the contract is unambiguous.

---

## LOW

### L1 — `density-compact` UserMessagePanel padding override undocumented
**Files:** `hermes.tcss:760` vs. `widgets/message_panel.py:810`. Compact mode silently switches padding from `0 2` to `0 1`. Add a code comment cross-referencing the override so future edits don't desync.

### L2 — OutputPanelScrollBadge dock:bottom + height:1
**File:** `hermes.tcss:1257–1267`. Badge may obscure last content row when content fills viewport. Consider opaque bg or 1-row reserved space.

---

## Summary Table

| ID | Sev | Surface | File:Line | Fix |
|---|---|---|---|---|
| H1 | HIGH | User vs. tool indent | message_panel.py:810 ↔ hermes.tcss:861 | Pin both surfaces to one column |
| H2 | HIGH | Footer vs. body | _footer.py:380 ↔ renderers.py:326 | Footer `padding: 0 2` |
| H3 | HIGH | Inter-tool rhythm | hermes.tcss:878–892 | Uniform `margin-bottom: 1` at top level |
| M1 | MED | Tool body indent | hermes.tcss:636–649 | Single body column |
| M2 | MED | Dead rule | hermes.tcss:878 | Delete |
| M3 | MED | Gutter philosophy | message_panel.py:55, renderers.py:326 | Uniform gutter style |
| M4 | MED | Margin-collapse | message_panel.py:809, :175 | Single-source margin |
| L1 | LOW | Compact override | hermes.tcss:760 | Comment cross-ref |
| L2 | LOW | Scroll badge | hermes.tcss:1257 | Opaque bg or reserve row |

---

## Recommended order of operations

1. **H1 + H2 + M1 first** — they are the same root cause (no canonical body column). Define a single `--tool-body-indent` and apply uniformly across UserMessagePanel padding-left, FooterPane padding-left, BodyPane content, CodeSection/OutputSection.
2. **H3** — replace tier-conditional margin-bottom with uniform 1-row rhythm; move density compression inside the panel.
3. **M3 + M4** — pick gutter style; pick single-source margin owner.
4. **M2 + L1 + L2** — cleanup pass.

H1–H3 should not be split — fixing one without the others leaves visible misalignment intact.
