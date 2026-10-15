# Tool-Block Stalled-Flock UX Audit — 2026-05-11

**Source:** Screenshots `2026-05-11 09-56-04.png`, `2026-05-11 09-56-18.png`
**Surface:** tool-block subsystem (`docs/concept.md` §PHASE×KIND×DENSITY, §perception-budgets)
**Concept freeze:** v3.6 in force through 2026-05-11 — fixes below are clarification/bug-fix scope, not new clauses.

---

## Observed state (one paragraph)

User typed "gimme the news". Assistant loaded the `news` skill, then tried to drive
a browser through `browser_navigate` → `browser_scroll` → `browser_snapshot`
repeatedly. **Every tool call stalls at "connecting · 0B · Xs ⚠ stalled?"** and
never produces output. The screen ends up filled with 5+ near-identical
3-row stalled blocks separated by the assistant's prose ("alright bestie...",
"woahhh ok..."), with a permanent SK-1 skeleton row (`▽ · · ·`, `▢ · · ·`,
`⊕ · · ·`) under each one. Streaming spinner is still active in the footer
("● streaming"). Footer rule is warning-coloured ("⚠ Matrix") but assistant
keeps talking as if everything is fine.

---

## Issues, ranked

### HIGH

#### H1 — Stalled tool blocks pile up indefinitely; no escalation past "stalled?"

After ~5 s the stall hint "⚠ stalled?" appears (`streaming_microcopy._stall_text`).
After 50–60 s the hint **still says "stalled?"** and the block continues
animating "connecting · 0B". `_mark_abandoned` exists but is only invoked by
`ToolGroup._sweep_abandoned_children` on **group-terminal grace expiry** — a
single live tool that never returns never gets reclassified. The user has no
signal that the tool has effectively failed.

**Evidence (screenshot 1):** `nav 52.5s · connecting · 0B · 52.5s ⚠ stalled?` —
52 s of nothing, still rendered as live-streaming.

**Impact:** The most actionable state ("this is dead, ^C it") is indistinguishable
from "still warming up".

#### H2 — Repeated stalled siblings are not coalesced

Screenshot 2 shows four `browser_*` blocks in sequence, all stalled at
"connecting · 0B", all 3 rows tall. Concept doc §perception-budgets caps
redundancy on the spatial channel but `ToolGroup` doesn't collapse repeated
stalled children into a single "4× stalled" row. Each takes ~4 rows including
the skeleton strip → 16+ rows wasted on zero information.

**Impact:** Screen real estate eaten by visual noise that conveys one bit
("network is down"). Scrolling becomes necessary to see assistant text.

#### H3 — Assistant keeps streaming prose while every tool stalls

Footer says "● streaming" and assistant produces flowery commentary
("woahhh ok this is straight up apocalyptic energy rn") while every underlying
tool has produced **zero bytes**. The assistant has clearly hallucinated the
"Top stories so far" list from prior context. The TUI's `⚠ Matrix` rule turns
warning-orange to flag this **but nothing else does** — there is no "model is
inventing content while tools are dead" affordance.

**Scope note:** Hallucination itself is upstream; the TUI's job is to surface
the inconsistency (tools 0B + assistant 100s of tokens). Currently it doesn't.

---

### MEDIUM

#### M1 — SK-1 skeleton row becomes permanent for never-streaming tools

`_SKELETON_GLYPH = "· · ·"` (`tool_blocks/_streaming.py:65`) is a pre-first-chunk
placeholder. For a tool that **never** receives a chunk (stalled connecting)
the skeleton row stays visible forever, producing the orphan-looking
`▽ · · ·` / `▢ · · ·` / `⊕ · · ·` row under each block in both screenshots.
The skeleton's job is "bridge the gap before first chunk"; once a stall has
been declared, it's no longer doing its job and is just decoration.

#### M2 — `0 lines` is the wrong unit for `skill` loads

Screenshot 1: `skill 57.7s · 0 lines · 57.7s ⚠ stalled?`. A skill load
either succeeds (skill activated) or fails (skill not found / file error).
`lines` is meaningless. Microcopy spec selection in
`streaming_microcopy.microcopy_line` falls through to a generic line/byte
counter when no category-specific text fits.

#### M3 — Body rendering of "connecting · 0B · Xs" is identical to header time

Header already shows "nav 52.5s". Body shows "connecting · 0B · 52.5s ⚠ stalled?".
The 52.5s timer is duplicated. Concept doc §redundant-signals row C2 forbids
redundant temporal signals when one suffices on the primary axis.

#### M4 — Right-edge "▶▶" double-arrow on the Matrix footer rule is unlabeled

Both screenshots show two right-aligned arrows on the warning-orange Matrix
TitledRule above the composer. No visible affordance, no key hint nearby
explains them. If they mean "scroll down to live tail" (likely, given there's
also `↓ scrolled` in screenshot 1), they need either a label or a key hint.

---

### LOW

#### L1 — Top horizontal rule above first user line is visually orphaned

Screenshot 1 shows a thin horizontal rule across the top of the output pane
above "● gimme the news" with nothing above it. Either a stale anchor
TitledRule from a prior turn or a leftover separator from `OutputPanel`
mount path. Cosmetic.

#### L2 — Kind glyphs `▽` (skill) / `▢` (nav) / `⊕` (scroll) lack a legend

Three different kind glyphs appear in five lines. None are labeled. Concept
doc lists them but a first-time user has no clue what they mean. A skill
load looks like a "down-arrow"; a snapshot looks like a "camera" (clear),
nav looks like a folder — inconsistent metaphors.

**Defer:** symbol vocabulary debate, not a stalled-flock blocker.

---

## Spec breakdown

Three specs, ordered by criticality. Each is intentionally small enough to ship
under the v3.6 concept freeze (bug-fix scope only — no new axis values,
no new clauses, no version bump).

| Spec file | Issue IDs | Risk |
|---|---|---|
| `2026-05-11-stall-escalation-spec.md` | H1, M1 | medium |
| `2026-05-11-stall-coalesce-spec.md` | H2, M3 | medium |
| `2026-05-11-tool-hallucination-affordance-spec.md` | H3 | low (visual only) |

M2, M4, L1, L2 are folded into the first two specs as minor adjacent fixes
(M2 into stall-escalation, M4 into coalesce) — they're cheap and adjacent.

---

## Out of scope

- Upstream model hallucination (the assistant inventing news while tools fail)
- Browser/MCP retry semantics (a TUI audit can't fix `browser_navigate` itself)
- Symbol vocabulary redesign (L2) — concept-freeze territory
- `news` skill content — unrelated
