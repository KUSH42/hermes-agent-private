● Consolidation Plan — Sequencing the Three Moves

  Three consolidations from the concept. Order matters: do them wrong and the
  second one rewrites the first.

  Dependency graph

          ┌─────────────────────────────┐
          │ 3. Axis bus on ViewState     │ ← foundational; cheap; enables 1+2
          │    (PHASE already there;     │
          │     add KIND + DENSITY)      │
          └──────────────┬───────────────┘
                         │
            ┌────────────┴────────────┐
            ▼                          ▼
     ┌─────────────────┐      ┌──────────────────────┐
     │ 1. Density       │      │ 2. Context-aware     │
     │    resolver      │      │    renderer registry │
     │    (single owner)│      │    (phase + density) │
     └─────────────────┘      └──────────────────────┘

  Do 3 first. It's the cheapest and unblocks the other two. Without a shared
  bus, 1 and 2 each invent their own observable plumbing and you fight to
  reconcile later.

  Then 1 before 2. Density is more contained (single block's geometry). The
  renderer registry change (2) wants to read density to decide tier-aware
  output, so density must be a real, observable value first.

  ---
  Move 3 — Axis bus on ToolCallViewState (foundational)

  What it is: add kind: ClassificationResult | None and density: DensityTier
  fields to ToolCallViewState. PHASE already lives there as state. That's it.
  View-state becomes the single source of truth for the three axes.

  Why first: every other consolidation wants to read and react to axis values.
  Today they live in scattered private flags (ToolPanel._auto_collapsed,
  header's local trim state, classifier results held by whoever called
  pick_renderer last). Co-locating them costs almost nothing and forces each
  subsequent change to plug into one bus.

  Scope:
  - Add fields to ToolCallViewState (services/tools.py)
  - One write site for KIND: ToolRenderingService calls classifier on
  COMPLETING, stamps result onto view-state
  - One write site for DENSITY: deferred until move 1 — until then, density
  still lives where it lives, but the field exists with a default
  - Subscribers (header, body, footer) read from view-state via a watcher hook
  (Textual reactive or a small observer pattern — pick whichever matches
  existing services)

  Risk: low. Pure refactor. Existing call sites keep working; new field is
  additive.

  Test surface: ~10–15 tests. Verify view-state holds the value, watchers fire
  on change, classifier result is stamped exactly once at COMPLETING.

  Estimated size: small spec, single PR, no behavior change.

  ---
  Move 1 — Single DensityResolver (highest leverage)

  What it is: one class per block that owns the density decision. Inputs: PHASE
  (from view-state), error flag, user override, output line count, viewport row
  budget, modal flags (interrupt). Output: a DensityTier value posted onto
  view-state.

  Replaces / unifies:
  - ToolPanel.collapsed reactive
  - ToolPanel._auto_collapsed
  - ToolPanel._user_collapse_override
  - _apply_complete_auto_collapse() logic
  - tool_blocks/_header.py::_DROP_ORDER + _trim_tail_segments (these stay where
  they are, but become a consumer of resolver tier, not an independent decision)

  Why second: resolver needs view-state in place (move 3) so its output has a
  home. Once resolver lands, all three sub-parts (header, body, footer) can
  subscribe uniformly.

  Subscriber contract: each part declares needs(tier) → row_budget. Resolver
  picks the highest tier the row budget allows. This is what unblocks
  footer-tier behavior — footer can finally degrade alongside header instead of
  being all-or-nothing.

  Scope:
  - New module: tool_panel/density.py (resolver + DensityTier enum:
  HERO/DEFAULT/COMPACT/TRACE)
  - Migrate ToolPanel collapse fields to consume resolver output
  - Header's _trim_tail_segments becomes a function of (tier, row_budget) not a
  free-standing decision
  - Footer gains tier-aware rendering (new behavior, not just refactor)
  - Modal overrides (DONE-ERR forces ≥ DEFAULT, RUNNING forbids COMPACT) live in
   resolver

  Risk: medium. This is where behavior actually changes. Auto-collapse rules get
   re-stated; subtle drift possible. Need golden-frame tests.

  Test surface: ~30–40 tests. State-driven matrix: every (phase, error,
  user-override, row-budget) combo gets a deterministic tier.

  Estimated size: medium spec. Probably the headline consolidation, the one that
   delivers most user-visible coherence.

  ---
  Move 2 — Context-aware renderer registry

  What it is: pick_renderer(classification, phase, density) → Renderer.
  Streaming and final-render call the same entry point with different phase arg.
   Renderers declare which phases/densities they accept; registry picks the
  highest-confidence match that accepts the current context.

  Replaces / unifies:
  - Today's split between body_renderers/__init__.py::pick_renderer (Phase C
  only) and the legacy StreamingBodyRenderer hierarchy
  - Implicit "which call site is asking" context — becomes explicit args

  Why last: wants both view-state (move 3) so it knows current phase/density and
   the resolver (move 1) so density is a stable, watchable value.

  Subscriber contract: every renderer implements accepts(phase, density) → bool
  and the existing render(payload). Registry filters by accepts, then ranks by
  classifier confidence + KIND match. Streaming renderers are renderers that
  accepts(STREAMING, *) == True; structured renderers accepts(COMPLETING|DONE, 
  *) == True. A renderer can accept both.

  Scope:
  - Lift StreamingBodyRenderer subclasses into the same registry
  - Add accepts() method to BodyRenderer ABC (default impl: phase in 
  {COMPLETING, DONE})
  - Update pick_renderer signature; update all call sites
  - Optional: user override r to cycle KIND on a focused block (small UI
  affordance, separate spec)

  Risk: medium-high. Touches every renderer and every call site that invokes
  one. Most fragile of the three.

  Test surface: ~40–50 tests. Each renderer × each (phase, density) cell it
  claims to accept. Plus regression coverage on existing classification
  fixtures.

  Estimated size: larger spec. Probably split into 2a (registry signature + ABC
  change + Phase C migration) and 2b (legacy streaming renderers folded in).

  ---
  Suggested actual sequence

  1. Spec move 3 first (axis bus). Small, low risk, lands fast. Sets up
  everything.
  2. Spec move 1 (density resolver). Headline UX win — footer gets graceful
  degradation, auto-collapse rules become legible and testable.
  3. Spec move 2a (registry signature + Phase C). Now that density is
  observable, registry can take it as context. Migrate Phase C only.
  4. Spec move 2b (fold streaming renderers into registry). Last because it's
  the riskiest and benefits from 2a being settled.

  Four specs total. Could compress 3+1 into one if you want, but I'd resist —
  keeping the bus change separate makes review trivial and rolls back cleanly if
   1 has problems.

  What not to do

  - Don't try to do all three in one spec. Cross-cutting refactor at that scale
  = months of bug tail.
  - Don't introduce new tier values yet (T0 hero / T3 trace are listed in the
  concept but not in current code). Move 1 should ship with whatever tiers map
  to today's binary collapse — start with COMPACT + DEFAULT, add HERO and TRACE
  in a follow-up. The resolver makes adding tiers later trivial; trying to add
  them now bundles design uncertainty into a refactor.
  - Don't extend the frame to nested blocks in this round. Parent-child density
  coupling is real but separate. Get the single-block frame solid first.
  - Don't merge skin/grammar work into any of these. Vocabulary is orthogonal;
  mixing it in muddies the contract that "skins reshape vocabulary, never reach
  axes."

  Open questions worth deciding before move 1

  - Should DensityResolver be a Textual reactive-aware object or a plain class
  with a watcher list? (Probably plain — testable in isolation.)
  - Where does the row budget come from? Viewport height, or block-local "I
  deserve ≤N rows" heuristic? (Probably block-local with viewport as a clamp.)
  - Modal overrides as a separate enum or as flags on the resolver? (Lean:
  flags. Enums proliferate.)


