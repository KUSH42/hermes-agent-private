# Gutter Audit — Design + UI/UX

**Date:** 2026-05-19
**Branch:** feat/textual-migration
**Scope:** every left-edge "gutter" surface in `hermes_cli/tui/` — tool block rails, header text glyphs, browse pips, sub-agent connectors, reasoning/user accents, body-renderer line gutters.
**Out of scope:** vertical scrollbars, top/bottom borders, in-text margins unrelated to the left rail.

---

## 1. The gutter inventory

There is no single "gutter" concept. There are at least **eight** parallel mechanisms, owned by four subsystems, with overlapping visual semantics and no shared resolver. Catalogued below.

| # | Mechanism | Owner | Renders | Width | Source of color |
|---|---|---|---|---|---|
| G1 | `ToolPanel` CSS `border-left: vkey` rail | `hermes.tcss:882-894` | every visual row | 1 cell (visual-only, no layout) | `$accent` / `$warning` / `$primary` / `$tool-tier-*-accent`, opacity tier-keyed |
| G2 | `ToolHeader` text-painted glyph prefix | `tool_blocks/_header.py:329-382` | header row only | 4 cells (layout) | `colors().accent` (focused) / `colors().separator_dim` (unfocused); `tool-header-gutter-color` ($00bcd4) on SC-4 path |
| G3 | Browse anchor pip | `hermes.tcss:607-629` | first row of anchored widget | 1 cell (`outer` = adds layout) | `$browse-turn` / `$browse-code` / `$browse-tool` / `$browse-diff` / `$browse-media` / `$browse-subagent` |
| G4 | `ToolGroup` border-left vkey | `hermes.tcss:986-994` | every row of the group | 1 cell visual | `$accent 20%` / `$success 60%` / `$error 60%` |
| G5 | `SubAgentHeader._gutter` Static widget | `sub_agent_panel.py:39,109-118` | header row only | 4 cells (layout) | hardcoded text `"  ┃ "` / `" ├─ "` / `" └─ "` — no skin token |
| G6 | `ReasoningPanel` border-left vkey | `hermes.tcss:279-284` | every row | 1 cell visual | `$tool-tier-agent-accent 60%` |
| G7 | `UserMessagePanel` border-left vkey | `hermes.tcss:897-901` | every row | 1 cell visual | `$user-accent 60%` |
| G8 | Body-renderer line gutters | `_grammar.py:271,308`, `body_renderers/{log,diff,search,streaming}.py` | per line of body | 2-cell (diff) / 8-cell (line-num) / 2-cell (log) | per-renderer (often divergent) |

Eight, not one. The audit findings below all stem from that.

---

## 2. Findings

### HIGH

#### H-GUT-1 — Triple gutter stack on every focused tool block
**Location:** `tool_blocks/_header.py:382` + `hermes.tcss:882-894,943-947` + `hermes.tcss:608-629`

A focused tool block in browse mode simultaneously paints:
- G1 vkey rail (1 cell, `$accent 60%` per the `:focus` override)
- G2 text glyph prefix (4 cells, bold accent)
- G3 anchor pip (1 cell `outer`, browse-category color)
- plus `outline: tall $accent 60%` from `:focus`
- plus `background: $accent 10%` from `:focus`

That is **five** simultaneous accent signals. Concept v3.6 §redundant-signal allows two channels for the same axis; this is five. UX: visual overload, focus state becomes background noise.

**Severity rationale:** focus is the most common interactive state. Default UI burns its visual budget on it.

#### H-GUT-2 — Two diff-gutter implementations, one without `meta={"copyable": False}`
**Location:** `body_renderers/_grammar.py:308-315` (canonical, non-copyable) vs `body_renderers/streaming.py:434,441,448,510,517` (open-coded, copyable).

`diff_gutter("+", colors=)` paints `"+ "` with `meta={"copyable": False}` so a Ctrl-C / mouse-select skips the gutter. `StreamingDiffRenderer.render_diff_line` and `_render_diff_line` open-code the same text with no meta → copying a streaming diff yields `+import os` instead of `import os`. Functional regression once stream commits to a renderer mid-flight.

**Fix surface:** route both paths through `diff_gutter`. Pinned test asserting every diff renderer outputs `Text` with the no-copy meta.

#### H-GUT-3 — Stall glyph clobbers expand/collapse state indicator
**Location:** `tool_blocks/_header.py:343-380`

The DSR-3a fix on this branch flips `▾`↔`▸` in `raw_glyph` to encode collapsed state. The stall branch at 354-365 then unconditionally replaces `raw_glyph` with `◌`/`⚠`/`✗` and drops the state glyph. A stalled-but-expanded block looks identical to a stalled-but-collapsed block. Two axes (PHASE×state) collapse into one cell, losing information.

**Fix surface:** stall paints into the right-side chip slot, not the gutter glyph slot. Gutter glyph always shows state. Concept §redundant-signal explicitly says shape ≠ tone, and PHASE is already encoded by chip + outline; stealing the gutter glyph for it duplicates a chip channel while breaking state.

#### H-GUT-4 — Accessibility ASCII fallback merges focused ↔ unfocused
**Location:** `body_renderers/_grammar.py:48-49,54`

`_ASCII_GLYPHS` maps both `│` (G_GUTTER) and `┃` (G_GUTTER_FOCUSED) to `|`. Under `HERMES_NO_UNICODE` / `HERMES_ACCESSIBLE`, focused and unfocused tool blocks render the identical character with no shape distinction. Accent color is also dimmed by `_accessible_mode()` (no-color terminals). Net: in screen-reader / accessibility mode, focus state is invisible.

**Fix surface:** ASCII fallback for focused → `||` (double bar) or `>`. Concept §FS-1 already mandates a focus prefix glyph; the existing `_FOCUS_PREFIX_ASCII = ">"` is the canonical answer — emit it in the gutter slot under accessible mode.

#### H-GUT-5 — Browse pip vs focus rule specificity collision
**Location:** `hermes.tcss:618-628` vs `hermes.tcss:943-947`

`.--anchor-pip-tool` (single-class specificity) sets `border-left: outer $browse-tool`. `ToolPanel:focus` (element + pseudo-class, equal-ish specificity, declared later) sets `border-left: vkey $accent 60%`. Per CSS resolution, declared-later wins → focusing a tool block in browse mode **drops the browse pip** and breaks the anchor signal that browse mode depends on for the keyboard-nav model.

**Fix surface:** browse pip class should win regardless of focus. Either bump to `&.--anchor-pip-tool` chained selector (higher specificity), or split focus into a non-border channel (outline-only) so the two signals coexist.

#### H-GUT-6 — Gutter slot width inconsistent across tiers
**Location:** `tool_blocks/_header.py:340-381`

`_build_tier_gutter_glyphs()` returns `"│"` (1 char) for HERO, `"▸ │"` (3 chars) for DEFAULT, `"▸"` (1) for COMPACT, `"·"` (1) for TRACE. Line 378 compensates with `f"  {raw_glyph} " if len(raw_glyph) == 1 else f" {raw_glyph} "`. Hardcoded `gutter_w = 4` regardless. So the actual painted character lands at column 2 (1-char glyphs) or column 1 (3-char glyph). Vertical alignment of the glyph drifts as you re-flow between tiers. Visible jitter when a panel transitions DEFAULT→COMPACT.

**Fix surface:** make the glyph a fixed cell. Either right-pad the 1-char case to match the 3-char case visually (anchor on a single column), or right-trim the 3-char to 1-char and put the second character in a separate aligned column. Concept §LP-COL-2 anchors body-indent at 2; the header glyph column should derive from that, not float.

#### H-GUT-7 — `gutter_w = 4` hardcoded in three branches; body-indent declared 2
**Location:** `tool_blocks/_header.py:332,336,381` + `hermes.tcss:902-908` (LP-COL-2: body-indent = 2)

The header's painted gutter is 4 cells wide. Body content sits at column 2 (toolpanel padding-left=1 + bodypane padding-left=1). Header label starts at column 4. Body content starts at column 2. The two columns disagree by 2 cells; users perceive the body as "outdented" relative to the header. Concept §LP-COL-2 explicitly says "body-indent = 2" but the header is shadow-indented at 4.

**Fix surface:** either body shifts to column 4 (matches header) or header glyph slot shrinks to 2 (matches body). Pick one. LP-COL-2 already chose 2; the header should follow.

---

### MEDIUM

#### M-GUT-1 — `tool-header-gutter-color` token diverges from focused vkey
**Location:** `hermes.tcss:71-73` + `tool_blocks/_header.py:200`

SC-4 introduced `$tool-header-gutter-color` for the painted glyph color. The CSS `ToolPanel:focus` rule paints the vkey rail in `$accent 60%`. These are two different colors on a custom skin where `tool-header-gutter-color` is overridden but `accent` is not — focused panel shows a teal rail + a cyan glyph. No skin defines both consistently.

**Fix surface:** delete the SC-4 token. Glyph color = vkey color = `$accent`. One source.

#### M-GUT-2 — Browse anchor pip uses `outer` (layout-affecting) while base rail uses `vkey` (visual-only)
**Location:** `hermes.tcss:609-628` vs `hermes.tcss:882`

`outer` border style adds layout space (the border occupies cells). `vkey` does not. Entering browse mode → every anchored block shifts its body content 1 cell right. Exiting browse mode → shifts back. Whole-screen reflow on mode toggle.

**Fix surface:** pip should be `vkey` too. Color differentiation alone is enough at the pip cell; the extra weight is the bug, not the feature.

#### M-GUT-3 — `SubAgentHeader._gutter` hardcoded text, no skin token, no density
**Location:** `sub_agent_panel.py:39,109-118`

Static text `"  ┃ "` / `" ├─ "` / `" └─ "`. No `SkinColors` lookup, no DensityTier branching. Sub-agent panels in COMPACT/TRACE tier render the same 4-cell connector as in DEFAULT. Custom skins cannot retint the connector — the bar is plain widget background color.

**Fix surface:** route through `_grammar.SkinColors` + tier map. Add `subagent-connector-color` token to the skin contract.

#### M-GUT-4 — `MathBlockWidget`, `InlineCodeFence`, `ReasoningPanel StreamingCodeBlock` ignore parent category accent
**Location:** `hermes.tcss:974-981, 1128, 295`

A math block inside a `category-shell` panel renders with `$accent 40%` rail; the parent rail is `$warning 80%`. The inner block visually claims a different category than its container. Inline code fences are `$primary 30%` regardless of host category. Reasoning panel's nested code blocks use `$surface-darken-2` (a brown box-border, not even a rail).

**Fix surface:** inherit category from the nearest ancestor `category-*` via `*:ancestor` or set the inner border by class composition.

#### M-GUT-5 — `ToolGroup` rail + nested `ToolPanel` rail = double bar
**Location:** `hermes.tcss:987-994` + `hermes.tcss:882-894`

`ToolGroup { border-left: vkey $accent 20% }` wraps a `ToolPanel` which also paints its own border-left. Two parallel rails 1 cell apart. In COMPACT density this is a visible double-vertical artifact.

**Fix surface:** when inside a ToolGroup, the inner ToolPanel suppresses its rail (`ToolGroup > ToolPanel { border-left: none }`). The group rail is the parent signal; the child should not duplicate.

#### M-GUT-6 — Accessible mode emits `[ERR]/[OK]/[..]` BEFORE the gutter glyph, not in place of it
**Location:** `tool_blocks/_header.py:320-327` + `329-382`

Under `_accessible_mode()`, the header prepends `[ERR] ` / `[OK] ` / `[..] ` and **then still renders the gutter glyph + 4-cell prefix**. Total prefix balloons to 8-10 cells. Header label gets squeezed even though it's the only signal that matters in accessible mode.

**Fix surface:** accessible mode replaces the gutter glyph, not stacks on top of it.

#### M-GUT-7 — `GLYPH_GUTTER_FOCUSED` single-use, defined as module-level vocabulary
**Location:** `_grammar.py:25` + `tool_blocks/_header.py:349-350`

Public-looking constant with one caller. The caller imports it lazily inside the function body. Either it's vocabulary (should have several users + skin contract) or it's the local override constant for ERR (move it inline). Currently neither.

**Fix surface:** delete the export, inline the literal at the call site with `# il-glyph-1-exempt:` justification — or, better, route ERR through the redundant-signal stall map so it doesn't need its own glyph.

#### M-GUT-8 — `tool-panel--accent` class adds 30% rail before category class applies
**Location:** `hermes.tcss:882`

Base rule `ToolPanel.tool-panel--accent { border-left: vkey $accent 30% }` is overwritten by every `category-*` variant below. The base rule fires for ~1 paint tick during streaming as classes are added in sequence (`tool-panel--accent` first, `category-*` later). Brief teal flash on tool-block streaming start on file/shell tools. Concept-doc §rhythm calls out flicker; this is one source.

**Fix surface:** apply category class atomically with `tool-panel--accent`, or drop the base rule in favor of an explicit `tool-panel--accent:not(.category-*)` fallback that paints only after the first frame.

---

### LOW

#### L-GUT-1 — `D2` comment claims "ChildPanel 4-cell gutter (was 1) for column alignment" — was-was unverified
**Location:** `tool_blocks/_header.py:330`

Historical "was 1" reference in inline comment. Either delete the comment or move it to changelog.

#### L-GUT-2 — Browse code anchor pip carries asymmetric `border-top: tall $browse-code 25%`
**Location:** `hermes.tcss:614-617`

Only code pips get a top border; all other pip categories are border-left-only. No documented reason. Either drop it (consistency) or add it to all (intentional differentiation — but then document why code is special).

#### L-GUT-3 — `GLYPH_GUTTER_CHILD_PLAIN = "    "` (4-space padding) is a constant
**Location:** `_grammar.py:34`

The 4-space pad is referenced once (`_header.py:331` uses inline `"    "` text, not the constant). Either use the constant or delete it.

#### L-GUT-4 — `GUTTER_LINE_NUM_WIDTH = 6` / `GUTTER_SIGN_WIDTH = 2`, only `_NUM` used
**Location:** `_grammar.py:40-41`

`GUTTER_SIGN_WIDTH` has zero callers. Delete.

#### L-GUT-5 — Tier map cache lazily populated to "avoid circular import", but `DensityTier` imported eagerly at module top
**Location:** `_grammar.py:12` + `_grammar.py:100-108`

The comment claims circular-dep concern; the eager import at line 12 contradicts it. Either move `DensityTier` import inside `_build_tier_gutter_glyphs()` (preserves the claim) or delete the lazy cache layer (it has no real reason to exist).

#### L-GUT-6 — Reasoning panel nested code block uses `border: round` (rectangle, all four sides), inconsistent with every other tool-content surface (left rail only)
**Location:** `hermes.tcss:294`

Visual inconsistency. Choose a side.

---

## 3. Summary table

| ID | Surface | Severity | One-liner |
|---|---|---|---|
| H-GUT-1 | tool block focus | HIGH | 5 simultaneous accent signals on focused panel |
| H-GUT-2 | diff gutter | HIGH | streaming diff gutter is copyable, canonical isn't |
| H-GUT-3 | stall glyph | HIGH | stall clobbers expand/collapse state indicator |
| H-GUT-4 | a11y fallback | HIGH | focused ↔ unfocused indistinguishable in ASCII |
| H-GUT-5 | browse pip vs focus | HIGH | focusing a panel in browse mode drops the anchor pip |
| H-GUT-6 | tier glyph alignment | HIGH | glyph column drifts across tier transitions |
| H-GUT-7 | gutter width vs body indent | HIGH | header gutter 4 cells, body indent 2 cells, columns misalign |
| M-GUT-1 | gutter color token divergence | MED | SC-4 token vs vkey accent color drift |
| M-GUT-2 | browse pip layout style | MED | `outer` reflows screen on browse toggle |
| M-GUT-3 | sub-agent connector | MED | hardcoded text, no skin, no density |
| M-GUT-4 | nested rail category inheritance | MED | math/inline-code/reasoning ignore parent category |
| M-GUT-5 | ToolGroup nested rails | MED | double bar when panel inside group |
| M-GUT-6 | a11y prefix stacking | MED | `[ERR]` stacks on top of gutter glyph |
| M-GUT-7 | dead-ish GLYPH_GUTTER_FOCUSED | MED | single-use module export |
| M-GUT-8 | tool-panel--accent flash | MED | brief teal flash on category panel start |
| L-GUT-1..6 | comments, dead constants, asymmetry | LOW | hygiene |

**Totals:** 7 HIGH · 8 MEDIUM · 6 LOW = 21 issues.

---

## 4. Spec partition (drafts in section 5)

The 21 issues partition into 5 specs by owner-path overlap and rollback grain:

| Spec | Issues | Owner paths | Estimated tests |
|---|---|---|---|
| **GUT-A — Focus & redundant-signal cleanup** | H-GUT-1, H-GUT-3, H-GUT-4, M-GUT-1, M-GUT-6, M-GUT-7 | `tool_blocks/_header.py`, `body_renderers/_grammar.py`, `hermes.tcss` (focus block) | ~14 |
| **GUT-B — Column alignment & tier-glyph normalisation** | H-GUT-6, H-GUT-7, L-GUT-3, L-GUT-4, L-GUT-5 | `tool_blocks/_header.py`, `body_renderers/_grammar.py` | ~10 |
| **GUT-C — Diff gutter unification** | H-GUT-2 | `body_renderers/streaming.py`, `body_renderers/diff.py`, `body_renderers/_grammar.py` | ~8 |
| **GUT-D — Browse pip & rail interaction** | H-GUT-5, M-GUT-2, M-GUT-8, L-GUT-2 | `hermes.tcss`, `services/browse.py` (no logic change, CSS only) | ~9 |
| **GUT-E — Nested rail inheritance & sub-agent skinning** | M-GUT-3, M-GUT-4, M-GUT-5, L-GUT-1, L-GUT-6 | `sub_agent_panel.py`, `hermes.tcss`, `body_renderers/_grammar.py` (skin contract) | ~10 |

All five specs respect the **concept doc freeze (active through 2026-05-11)**: none requires new clauses, new contract surfaces, new axis values, or a v3.7 bump. They are bug fixes and consolidation against the existing v3.6 frame. (Today is 2026-05-19, post-freeze; freeze lifted 8 days ago.)

---

## 5. Spec drafts

Full specs live at:

- `/home/xush/.hermes/spec_gut_a_focus_redundant_signal.md`
- `/home/xush/.hermes/spec_gut_b_column_alignment.md`
- `/home/xush/.hermes/spec_gut_c_diff_gutter_unification.md`
- `/home/xush/.hermes/spec_gut_d_browse_pip_rail.md`
- `/home/xush/.hermes/spec_gut_e_nested_rail_inheritance.md`

Each spec is DRAFT. Per CLAUDE.md spec workflow: needs a review loop before implementation.

**Suggested implementation order:**
1. GUT-B first (column alignment is the geometric foundation everything else paints into).
2. GUT-C in parallel with GUT-B (no overlap).
3. GUT-A after B (focus rules depend on the glyph slot being settled).
4. GUT-D after A (browse pip + focus interaction needs the new focus rules).
5. GUT-E last (touches the most peripheral surfaces; lowest blast radius).

Wave 1: B + C parallel. Wave 2: A. Wave 3: D + E parallel.
