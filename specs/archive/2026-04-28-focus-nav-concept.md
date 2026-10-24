# Focus / Navigation Concept (TUI)

**Status:** APPROVED v0.7
**Version:** 0.7
**Last updated:** 2026-04-28
**Scope:** how focus, scroll, and keyboard navigation behave across the Hermes TUI — OutputPanel, ToolPanel(s), Composer (HermesInput), StatusBar/Nameplate, and overlays (skill picker, config, tools, reference, interrupt, context menu, sub-agent, browse).
**Audience:** anyone touching `app.py` (root bindings, focus jumps, scroll wiring), `tool_panel/`, `tool_blocks/_header.py` (focus glyph), `input/widget.py`, `overlays/*`, `services/browse.py`, or any widget that owns a `BINDINGS` block.
**Non-goals:** mouse interaction model (covered separately), accessibility (ARIA channel covered by tool-block concept), individual key reassignments, headless / no-tty renderer paths.
**Companion:** `/home/xush/.hermes/hermes-agent/.claude/worktrees/tui-full-suite-run/docs/concept.md` (tool-block frame). Style and rigor target.

---

## Why this document exists

Focus and navigation rules are scattered. `BINDINGS` blocks live on ~16 widgets/overlays. Focus styling is partly TCSS (`:focus-within`, focus-ring tokens), partly imperative (`_focused_gutter_color`, `›` prefix glyph), partly per-widget (`watch_has_focus`, `on_focus`). Auto-scroll fires from at least three sites (`io.py`, `app.py`, `browse.py`). Focus jumps are single-key (`o`, `i`) plus pane f-keys; there is no Tab cycle. Hint copy comes from at least three sinks. There is no single rule for who owns the focus ring, when scroll position is preserved, when overlays trap focus, or where a new user lands after dismissing one.

The audits A–F pinned tool-block surfaces (see MEMORY.md `UX Audit A..F` and project files in `~/.hermes/project_ux_audit_*.md`). Audit-F #7 unified the focus-ring token but did not name the focus-and-nav contract that token serves. Without a frame, the upcoming H audit would degenerate into a nit list.

This note declares the frame. **It describes some rules the code already follows, and some it does not yet enforce.** Each rule is annotated `Implemented in:` and `Falsified when:` so the H audit can distinguish "code violates rule" from "code has not yet realised rule." The latter become H-audit work items, not failures.

### Design voice

The TUI is a quiet console. Focus is **stated, not decorated**: a single chevron, a single ring colour, no bouncing animations. Scroll position is a **conversation memory** — the user's place is preserved unless they explicitly catch up. Keyboard reach is **flat and predictable** — every visible affordance is reachable with at most two key presses from the composer.

---

## The frame at a glance

```
                    ┌───────────────────────────────────────────────┐
                    │              FocusOwner (one widget)          │
                    │  ring · prefix glyph · BINDINGS active here   │
                    └───────────────────────────────────────────────┘
                                       │
              ┌────────────────────────┼─────────────────────────┐
              ▼                        ▼                         ▼
       ┌────────────┐          ┌──────────────┐           ┌─────────────┐
       │  Surfaces  │          │   Scroll     │           │   Bindings  │
       │ (zones)    │          │  Memory      │           │  Layers     │
       └────────────┘          └──────────────┘           └─────────────┘
              │                        │                         │
              ▼                        ▼                         ▼
       Output · Tool · Compose   anchor · catchup · jump   Global · Zone · Overlay
```

Focus/nav is the product of **three nominally orthogonal axes**:

| Axis | Values | Question |
|------|--------|----------|
| **ZONE** | `output, tool, compose, status, overlay` | Which surface owns focus? |
| **MODE** | `idle, navigating, editing, trapped` | What does the keyboard do here right now? |
| **SCROLL** | `pinned-latest, anchored, jumped` | Where is the user's place? |

Each axis has rules (below). Channels (visual ring, glyph prefix, hint copy, ARIA) carry the state redundantly.

### Axis applicability

The 5 × 4 × 3 = 60-cell space is mostly empty. Orthogonality is *nominal*, not *combinatorial*. Reachable cells:

| | idle | navigating | editing | trapped |
|---|---|---|---|---|
| compose | ✓ | — | ✓ | — |
| output  | ✓ | ✓ | — | — |
| tool    | ✓ | ✓ | — | — |
| status  | (passes through) | — | — | — |
| overlay | ✓ (transient/non-modal: hint flashes, toasts) | ✓ | ✓ (overlay-internal field) | ✓ (modal) |

SCROLL applies only to `output` and (transitively, via browse) `tool`. SCROLL × {compose, status, overlay} is undefined and is not an audit target.

---

## Axis 1 — ZONE (which surface owns focus)

The TUI partitions into five zones. At any moment **exactly one** owns focus.

| Zone | Widget | Owner of ring |
|------|--------|---------------|
| `compose` | `HermesInput` | inner Input field |
| `output`  | `OutputPanel` (scrollable container) | container itself |
| `tool`    | `ToolPanel` / `ChildPanel` | the panel block |
| `status`  | StatusBar / Nameplate / HintBar | not normally focusable; focus passes through |
| `overlay` | one of `overlays/*`, `context_menu`, `skill_picker`, `tools_overlay`, `interrupt`, `sub_agent_panel`, `browse` | overlay root |

### ZONE rules

**Z-1 At-most-one ring.** A focus ring renders on at most one zone owner per frame. Some zones intentionally suppress the ring (compose in normal mode — see Z-2). Children inside a zone may use lighter cues (action-row `:focus-within`, background tint) but the **ring** belongs to the zone owner only.
*Implemented in:* `hermes.tcss:838` (tool ring border-left + background tint), `hermes.tcss:391, 735` (compose normal / density-compact suppression), `hermes.tcss:360` (compose bash-mode outline paint), `tool_blocks/_header.py` chevron prefix glyph.
*Falsified when:* a non-zone-owner widget defines a `*:focus` TCSS rule painting a focus-tokenised border / outline / background, OR two zone owners paint focus chrome simultaneously.
*Carve-out:* `ToolPanel.tool-panel--accent` (`hermes.tcss:803-811`) paints `border-left` with `$accent` at non-focus intensities (30-80%) regardless of focus. Z-1 keys on the `:focus` selector, not the property name — the trip-wire is "this rule fires only on `:focus`," not "this rule mentions `border-left`."

**Z-2 Ring contract (current and target).** Today the ring is realised through five TCSS shapes:
- `border-left: vkey $accent 60%` AND `background: $accent 10%` on `ToolPanel:focus` (`hermes.tcss:838`) — tool zone, double-channel (border + background tint).
- `outline: tall $chevron-shell 70%` on `HermesInput.--bash-mode:focus` (`hermes.tcss:360`) — compose, bash-passthrough mode only.
- `outline: none` AND `background: $surface 20%` on `HermesInput:focus` (`hermes.tcss:391`) — compose normal mode; outline is **suppressed** and focus is signalled by background tint.
- `outline: none` on `HermesApp.density-compact HermesInput:focus` (`hermes.tcss:735`) — second outline suppression, density-compact override.
- focus-ring skin token (audit-F #7) on the unified path.
The contract: any focus-related TCSS property resolved through a focus-related skin token, **or explicit suppression** (compose normal outline). The four properties in scope are `border`, `border-left`, `outline`, and `background`. Imperative colour overrides at runtime (e.g. setting `widget.styles.border = …` on focus events) are forbidden. The H audit converges these shapes onto one token chain over time; today's divergence is a known carve-out, not a violation.
*Implemented in:* `hermes.tcss:360, 391, 735, 838`; F7 token in skin DESIGN.md.
*Falsified when:* code sets `widget.styles.border*` / `widget.styles.outline*` / `widget.styles.background` from a focus event handler instead of relying on TCSS state selectors. *(AT-Z2: AST-grep `widget.styles.border`, `widget.styles.border_left`, `widget.styles.outline`, `widget.styles.background` assignments AND runtime `add_class("--focus*")` / `add_class("--ring*")` calls in any handler whose name contains `focus` / `watch_has_focus` / `on_focus`.)*

**Z-3 Default zone and restoration.** On startup, focus lands on `compose`. After overlay dismissal, focus returns per R-1 (zone that opened the overlay). After `/clear` or new turn, focus restoration to `compose` is the **target**; today the lifecycle hook `_lc_reset_turn_state` (`app.py:1587-1599`) clears state but does not call `.focus()`. Today's compose-after-`/clear` behaviour is "wherever focus was."
*Implemented in:* startup focus at `app.py:793` (`#input-area`) and session resume at `app.py:2086`; per-overlay close handlers calling `.focus()` on saved opener.
*Falsified when:* startup leaves focus elsewhere; an overlay dismiss leaves focus on the now-hidden overlay root.
*Audit task (AT-Z3):* install focus restoration in `_lc_reset_turn_state` and `services/commands.py:handle_clear_tui` so the new-turn / `/clear` clauses become invariants instead of targets.

**Z-4 Zone-level focus jumps (current state).** The TUI today provides single-key zone jumps (`o` → output, `i` → input/compose) and pane focus f-keys (`f5..f9`, `shift+f9`) — not a Tab cycle. Tab inside `HermesInput` is intercepted by `_on_key` for completion-accept (`input/widget.py:_on_key`); see B-1 carve-out.
*Implemented in:* `app.py:279-280` (`o`, `i`); `app.py:284-288` (`f5`, `f6`, `f7`, `f9`, `shift+f9`). Lines 281-282 (`ctrl+alt+up/down`) are intra-zone tool nav and live in Z-4b only.
*Falsified when:* `o` or `i` no longer jumps to the named zone, or when a new global plain-letter binding is added that conflicts with editing (see M-2).
*Out of scope for Z-4:* pane collapse (`ctrl+[`/`]`, `alt+[`/`]`) and split toggle (`ctrl+\`) at `app.py:289-294` are pane-shape bindings, not focus jumps.
*Future direction (not contract):* a Tab cycle `compose → output → tool(latest) → compose` has been discussed but is not declared. If introduced, it lives behind a chord prefix or `priority=True` so it does not collide with completion accept.

**Z-4b Intra-zone tool navigation.** Within the `tool` zone, navigation between tool blocks uses additional bindings: turn jumps `alt+up` / `alt+down` (`app.py:272-273`), sub-agent jumps `ctrl+alt+up` / `ctrl+alt+down` (`app.py:281-282`), browse mode `ctrl+b` (`app.py:275`), and per-block focus via `apply_browse_focus` (`services/browse.py:95`) and `focus_anchor` (`services/browse.py:258`). These obey Z-6 (innermost ChildPanel wins).
*Implemented in:* cited above.
*Falsified when:* an intra-zone navigation binding lands focus outside the tool zone, or a non-cited entry point sets `.focused` class on a tool header.

**Z-5 Mouse parity (focus outcome only).** A mouse click sets focus to the same zone Tab-equivalent navigation would; click never raises a different ring than keyboard arrival. Click on a non-zone-owner descendant routes focus to the **innermost zone owner ancestor** (Z-6), never to the descendant itself. Other mouse semantics (drag, hover, wheel) are out of scope here.
*Implemented in:* Textual default click→focus + ancestor-resolution.
*Falsified when:* a click handler calls `.focus()` on a non-zone-owner that paints the ring.

**Z-6 Nested tool focus.** Inside the `tool` zone, ToolPanel and any ChildPanel (`tool_panel/_child.py`) form a nested hierarchy. Only the innermost focused tool widget owns the ring; the outer ancestor uses `:focus-within` cues (lighter background, hint affordances) but no ring. Tab-into-tool resolves to the most recently focused tool block (or the latest if none); it does not fan out to children unless the user explicitly descends.
*Implemented in:* `tool_panel/_child.py:20` BINDINGS; `:focus-within` rules in `hermes.tcss`.
*Falsified when:* both a ToolPanel and its descendant ChildPanel render a focus-ring border simultaneously.

---

## Axis 2 — MODE (what keys mean here)

Each zone is in one of four modes. Mode determines whether keystrokes are **edited** (typed into a field), **navigated** (scroll/select), or **trapped** (overlay only).

| Mode | Triggers | Key behaviour |
|------|----------|---------------|
| `idle` | zone has focus, no input pending | global bindings + zone bindings |
| `navigating` | user pressed nav key (j/k/g/G/PgUp/PgDn) recently | zone scroll bindings active; printable keys ignored or routed back to compose |
| `editing` | inside HermesInput / a text field | text input owns keystrokes; chord prefixes (Ctrl-*, F-keys, Esc, arrows in completion) reach global bindings |
| `trapped` | overlay declared modal | overlay owns Esc + arrow + Enter; everything else either consumed or passed through per overlay contract |

### MODE rules

**M-1 No silent consumption.** A key pressed in zone X must either visibly act in X, route to a documented owner, or surface a one-line hint ("press Esc to exit overlay first"). No key disappears without effect or feedback.
*Implemented in:* per-widget `BINDINGS` + `_flash_hint` paths.
*Falsified when:* a key in a focused zone produces neither effect nor hint and is not a no-op chord prefix.

**M-2 Editing wins inside fields.** Inside `HermesInput`, plain printable keys never trigger global navigation. Only chord prefixes (Ctrl-*, F-keys, Esc, Enter, arrows in completion mode) reach global bindings. Plain-letter globals today: `o` (`app.py:279`), `i` (`app.py:280`) — both shadowed by editing-layer text input. Shifted-letter global: `S` (`app.py:277`) — `shift+S` is treated as a modifier-bearing chord by Textual; shadowing depends on the `Input` widget consuming `shift+letter` events as text input (it does, producing the uppercase letter). Net: all three are inert while compose has focus.
*Implemented in:* Textual binding-resolution order; `app.py:264-294` (no `priority=True` on plain- or shifted-letter globals).
*Falsified when:* a global binding is added with a plain-letter key and `priority=True`, OR when typing a letter into HermesInput triggers a zone-jump action.

**M-3 Trap is explicit.** An overlay with `trapped` mode declares it via a marker (today: presence of own exhaustive `BINDINGS` block + Esc-to-dismiss in `overlays/`; the H audit will introduce a `--modal` TCSS class to make this mechanical). Non-trapped overlays (transient hint flashes, sub-second toasts) do not block global bindings.
*Implemented in:* `overlays/*` per-overlay `BINDINGS` (e.g. `overlays/reference.py`, `overlays/skill_picker.py`).
*Falsified when:* a global binding fires while a modal overlay is visible.
*Audit task:* introduce the `--modal` marker so the rule becomes machine-checkable.

**M-4 Mode visibility.** Mode is reflected in HintBar copy: `idle` shows zone hints, `navigating` shows scroll hints, `editing` shows compose hints, `trapped` shows overlay hints.
*Implemented in:* hint reactives owned by `HermesApp` — `_browse_hint` (`app.py:332`), `_completion_hint` (`app.py:335`), `_anim_hint` (`app.py:346`). Rendered by `widgets/status_bar.py:HintBar`. Tool-zone footer hints in `tool_panel/_footer.py`. Flash variant: `HermesApp._flash_hint` (legacy entry point) → `FeedbackService.flash` (`services/feedback.py`). HintBar is **multi-sink today** (three reactives + flash + footer); the H audit consolidation goal is single-source on `HermesApp`. Indicator counts (`_browse_total` at `app.py:330`) flow through the same StatusBar but are out of HintBar scope.
*Falsified when:* a zone change or mode change leaves stale hint copy referring to a zone the user is no longer in.

---

## Axis 3 — SCROLL (where the user's place is)

OutputPanel is scrollable. The user's place is one of three states.

| State | Means | Visual |
|-------|-------|--------|
| `pinned-latest` | scroll is at end; new content auto-reveals | no indicator (default) |
| `anchored` | user scrolled up; new content arrives off-screen | "↓ N new" badge / jump-to-latest hint *(not yet implemented)* |
| `jumped` | user used `g` / browse / scroll-to-tool to a specific block | target gets `--browse-focused` class (`services/browse.py:391`); panel-wide jump-to-latest hint is *target* (not yet wired) |

**Current code state.** The SCROLL field today is binary (`_user_scrolled_up: bool` on OutputPanel, `widgets/__init__.py:260+`; public read accessor `is_user_scrolled_up()` at `widgets/__init__.py:316`). The "↓ N new" badge does not exist. There is no third-state mirror. Two adjacent surfaces exist but are not SCROLL state:
- `--browse-focused` (`services/browse.py:391`) — target-flash class added by `scroll_to_tool` for browse-mode jump targets. Closest in spirit to a `jumped` marker, but it is a per-target browse-mode class, not a panel-wide SCROLL state.
- `--browse-newly-anchored` (`widgets/code_blocks.py:250`) — gated by `app.browse_mode` + `_browse_markers_enabled` + `_browse_streaming_flash` (lines 246-248), **not** by `_user_scrolled_up`. This is a streaming-finalization browse-mode flash on code blocks; unrelated to SCROLL state.

The H-audit task is to lift the binary field to an explicit enum and to wire a true `jumped` SCROLL state mirror; today only the binary `_user_scrolled_up` exists.

### SCROLL rules

**S-1 Auto-pin only when pinned.** New streamed content calls `scroll_end` only if state is `pinned-latest` (gated by `not panel._user_scrolled_up`). In `anchored` or `jumped`, content arrives silently and (target) the new-count badge increments.
*Implemented in:* 11 of 12 `scroll_end` call sites are gated by `not panel._user_scrolled_up` (or equivalently `not panel.is_user_scrolled_up()`) immediately above the call: `services/io.py:77, 116` (gates `:76, :115`); `services/tools.py:363, 379, 396, 417, 538, 564, 603, 644, 1318` (gates one line above each).
*Carve-out (the 12th):* `app.py:1293-1294` is the user-submit re-pin path — it sets `_user_scrolled_up=False` *then* calls `scroll_end` unconditionally. This is intentional re-engagement on user submit, not a streaming hot path.
*Falsified when:* an unconditional `scroll_end` call exists on a non-user-submit hot path. *(Audit task (AT-S1): centralise `scroll_end` through a single helper so S-5's "no surprise scroll" invariant has one owner.)*

**S-2 Catchup is explicit.** A single binding (target: `G` / `End` / click jump-hint) returns to `pinned-latest`. There is no time-based auto-catchup.
*Implemented in:* — *(target; no current owner — H-audit task to assign the binding)*.
*Falsified when:* a timer-driven `scroll_end` is added.

**S-3 Per-block jump.** `services/browse.py:scroll_to_tool` is the canonical jump path; flashes the destination block and (target) sets state `jumped`.
*Implemented in:* `services/browse.py:378`. State mirror to `jumped` is a target; today the flash class is the only signal.
*Falsified when:* a second jump path is added that bypasses `scroll_to_tool`.

**S-4 Memory across overlays.** Opening and dismissing an overlay must not change SCROLL state. Overlays are visually layered, not navigationally destructive.
*Implemented in:* overlay open/close paths do not touch OutputPanel scroll.
*Falsified when:* an overlay close handler calls `scroll_end` or `scroll_to_widget`.

**S-5 No surprise scroll.** Any scroll caused by something other than a user keystroke or a streamed token in `pinned-latest` is a bug.
*Implemented in:* — *(invariant; not realised by single owner)*.
*Falsified when:* a `scroll_to_widget` / `scroll_to_center` call fires from a focus-only event handler. *(AT-S5: AST-grep `scroll_to_widget` / `scroll_to_center` / `scroll_end` calls inside any handler whose name starts with `on_focus` / `watch_has_focus` / `_on_focus`.)*

---

## Channels

Most focus/nav state reaches the user through more than one channel. Documented exception: within the `tool` zone, the **glyph prefix** is the sole carrier of which block has focus — the ring belongs to the zone owner (Z-6).

| Channel | Carries | Owner |
|---------|---------|-------|
| **Ring** | which ZONE has focus | TCSS `border` / `border-left` / `outline` driven by focus-related skin tokens |
| **Glyph prefix** | within tool zone, which block has focus | `›` chevron in `tool_blocks/_header.py` (FS-1) |
| **HintBar copy** | current MODE; what keys do here now | reactives on `HermesApp` (`_browse_hint app.py:332`, `_completion_hint app.py:335`, `_anim_hint app.py:346`) + tool-footer hints (`tool_panel/_footer.py`) + flash via `HermesApp._flash_hint` → `FeedbackService.flash`. Rendered by `widgets/status_bar.py:HintBar`. Multi-sink today (three reactives + flash + footer compositor); target one consolidated reactive sink (e.g. `_hint_bar_state`) routed through HintBar. |
| **Badge / count** | SCROLL state (anchored badge, new count, jumped flash) | OutputPanel chrome — partial today (browse flash class only) |

A focus change updates the ring **and** the HintBar copy. A scroll change (target) updates the badge **and** (when transitioning out of `pinned-latest`) reveals the jump-to-latest hint.

---

## Bindings layers

Bindings stack in a fixed precedence. Lower layers are shadowed by higher.

1. **Overlay** (highest) — only when MODE=`trapped`. Overlay's `BINDINGS` is exhaustive; nothing falls through.
2. **Editing** — when MODE=`editing` inside HermesInput. Only chord prefixes (Ctrl-*, F-keys, Esc/Enter/arrows in completion) fall through.
3. **Zone** — bindings declared on the focused zone widget (ToolPanel `t/c/r`, OutputPanel scroll keys, etc.).
4. **Global** (lowest) — bindings declared on `HermesApp`. Always candidates unless shadowed.

### Binding-layer rules

**B-1 Declared, not invented.** Every keybinding lives in a `BINDINGS` block. Inline `event.key == ...` checks are permitted only inside overlay `on_key` handlers (where exhaustive trap requires it) and must be paired with a comment naming the layer.
*Implemented in:* `BINDINGS` blocks across `app.py`, `tool_panel/_core.py`, `input/widget.py`, `overlays/*`.
*Falsified when:* a non-overlay widget gates behaviour on `event.key ==` outside an annotated chord-prefix path.
*Known carve-outs (intentional inline keystroke dispatch in `on_key`/`_on_key`):* `overlays/skill_picker.py:254-260` (modal trap), `overlays/interrupt.py:687, 705-708` (modal + dynamic choice ids; the 705-708 block uses `len(event.key) == 1 and event.key.isalpha()` for single-char accelerators), `context_menu.py:270` (modal Esc), `tools_overlay.py:598` (modal Esc), `widgets/plan_panel.py:117-126` (in-row enter/escape; the escape branch at 121-126 calls `query_one("#input-area").focus()` — also a Z-3/R-5 supporting compose-restoration site), `input/widget.py:_on_key` (`hermes_cli/tui/input/widget.py:328+` — editing-layer chord-prefix routing for Tab/Enter/shift+enter/Esc; H-audit candidate to migrate as much as possible to BINDINGS). *(AT-B1: AST-grep `event.key` reads inside any `on_key` / `_on_key` handler outside this carve-out list.)*

**B-2 No layer skipping.** A widget cannot "claim" a key from a layer above it. If ToolPanel needs `Esc`, it coordinates with overlay/editing layers; it does not race them.
*Implemented in:* Textual binding precedence + `priority=True` opt-in.
*Falsified when:* a zone-layer widget binds a key that is already an overlay-layer trap key (Esc/Enter/arrows) without overlay-state guard.

**B-3 Discoverable.** Every zone-layer binding appears either in the HintBar (primary actions) or in the help overlay (secondary). A binding that is neither is a bug.
*Implemented in:* `tool_panel/_footer.py` hint composition; help overlay (`overlays/reference.py`).
*Falsified when:* a `BINDINGS` entry has `show=False` and is not listed in the help overlay.

**B-4 Global is small.** Global layer is reserved for app-level chords (Ctrl-C, Ctrl-D, F-keys, `/`, `?`). Plain-letter globals are tolerated only where M-2 holds (the key is inert while editing). Resist adding more.
*Implemented in:* `app.py:264-294`.
*Falsified when:* a new plain-letter global is added with `priority=True`.

---

## Cross-cutting contracts

### Focus restoration after dismissal

**R-1** Closing an overlay returns focus to the zone that opened it (recorded at open time).
*Implemented in:* per-overlay close handlers calling `.focus()` on the saved opener.
*Falsified when:* overlay close leaves focus on the hidden overlay root.

**R-2** Closing a tool/output context menu returns focus to the block it was opened from. "Opener" is whichever held Textual focus at open time; if no Textual focus existed (e.g. opened over a browse-flashed target — F-2), the fallback is to re-add `--browse-focused` to the prior target without changing Textual focus.
*Implemented in:* `context_menu.py` close path; opener is recorded at open.
*Falsified when:* context menu close lands focus in compose unconditionally, or *(forward-looking — current handler not audited for browse-target opener case)* strips `--browse-focused` from the opener when Textual focus was unset.

**R-3** Submitting a prompt from compose keeps focus in compose; the new tool block does not steal focus.
*Implemented in:* invariant by absence — compose submit path and tool-block mount handlers do not call `.focus()`. *(Audit task (AT-R3): add a regression test `tests/tui/test_submit_keeps_compose_focus.py` and AST-grep `.focus()` calls in mount/append handlers across `tool_blocks/`, `services/tools.py`, `tool_panel/`, and `app.py`'s UMP echo-mount path (`app.py:1289`).)*
*Falsified when:* a tool-block mount handler calls `self.focus()`.

**R-4** A new tool block arriving while ZONE=`tool` does not change which block is focused. New blocks are appended; focus stays where the user put it.
*Implemented in:* invariant by absence — OutputPanel `mount` paths do not call `.focus()` on appended children.
*Falsified when:* tool-block arrival shifts focus off the user's selected block. *(AT-R4: same AST-grep as AT-R3.)*

**R-5 Autofocus on lifecycle boundaries.** App start leaves focus on `compose` (`app.py:793`); session resume re-focuses input (`app.py:2086`). `/clear` and new-turn-start are **targets**: today `_lc_reset_turn_state` (`app.py:1587-1599`) and `services/commands.py:handle_clear_tui` clear state without calling `.focus()`. See AT-Z3.
*Implemented in:* startup at `app.py:793`; session resume at `app.py:2086`.
*Falsified when:* startup leaves focus on a tool block or overlay.

### Discoverability budget

**D-1** No more than three primary hints visible at once. Capacity is a manual cap today (not a coded constant).
*Implemented in:* `tool_panel/_footer.py` (footer composes hint set); `widgets/status_bar.py:HintBar` (renderer).
*Falsified when:* a HintBar render emits more than three primary items.
*Audit task (AT-D1):* introduce `HINT_MAX_PRIMARY = 3` in `widgets/status_bar.py` (renderer side) and have the footer composer respect it.

**D-2** Settled-state suppression (FS-3) applies: hints fade after 600ms idle so they do not chatter during streaming.
*Implemented in:* FS-3 settled-state machinery in `tool_panel/_footer.py` (600ms timer); see project memory `Focus Visibility + Settled State FS-1..FS-3`.
*Falsified when:* a hint repaints during a streaming-active window.

**D-3** First-time-in-zone may flash an extended hint; subsequent entries show the compact form. *(Empty-state polish — concept K *(planned)* — applies the rule per surface.)*
*Implemented in:* — *(target; no current owner)*.
*Falsified when:* extended hint fires every entry, or never fires.

### Discoverability vs. silence

The "monitoring console at rest" voice argues *against* always-on hints. Hints surface **on focus arrival** and **on mode change**, then settle. They do not pulse, scroll, or recur.

### Focus × PHASE

Focus contract intersects the tool-block PHASE axis at every render.

**F-1 Focus is PHASE-stable.** A focused tool block does not lose focus when its PHASE advances (STREAMING → COMPLETING → DONE/ERR/CANCEL). Ring colour follows the existing PHASE token chain (concept.md), not focus state. Focus stays on the block until the user moves it or the block is unmounted.
*Implemented in:* invariant maintained by absence — PHASE transition handlers in `tool_blocks/` and `services/tools.py` do not call `.focus()` / `.blur()`.
*Falsified when:* a watcher on PHASE shifts focus to a sibling block on terminal transition. *(AT-F1: AST-grep PHASE watchers and `set_axis(phase=…)` callsites for `.focus()` / `.blur()` calls.)*

**F-2 Browse advances onto any PHASE.** Browse jump (`scroll_to_tool`) lands on a block regardless of PHASE, including STREAMING. `scroll_to_tool` (`services/browse.py:378-394`) calls `output.scroll_to_widget(...)` and adds `--browse-focused` (`services/browse.py:391`) to the target — but does **not** call Textual `panel.focus()`. So today's `jumped` state is signalled by the `--browse-focused` target-flash class only; Textual focus is unchanged from before the jump.
*Implemented in:* `services/browse.py:378-394`.
*Falsified when:* browse skips streaming blocks or refuses to flash them.
*Audit task (AT-F2):* decide whether `scroll_to_tool` should also `panel.focus()` on jump; today it does not.

---

## What this concept does NOT define

- **Specific keybindings.** Concrete keys (Tab vs F6, g vs Home) are spec-level decisions. The concept names that they exist in `BINDINGS` and follow the layer rules.
- **Mouse behaviour beyond focus outcome.** Hover, drag, wheel, click-through deserve a separate frame.
- **A11y / screen-reader text.** The ARIA channel is the tool-block concept's domain.
- **Cross-process focus.** Whether tmux/kitty/iTerm has the OS focus is out of scope.
- **Headless / no-tty paths.** `headless_session.py` does not render rings or hints; the contract here is TTY-only.

---

## Invariant lint target (CI)

The "invariant by absence" rules (R-3, R-4, F-1, S-5) and the AST-grep AT- tasks (AT-Z2, AT-B1, AT-D1, AT-S1, AT-S5, AT-F1, AT-F2, AT-R3, AT-R4) collectively suggest a single CI test file: `tests/tui/test_focus_nav_invariants.py` — modeled on `tests/tui/test_invariants.py` (existing, see project memory `Invariant Lint Gates`). Each AT- task becomes one test case. Without this file, the rules are inspection-only and silently rot.

## Audit checklist seed (for the upcoming H audit)

Each item is an assertion the H audit can falsify. Cite the rule on any finding.

1. **Z-1** holds iff no widget outside its zone owner paints a focus-ring-tokenised border or outline.
2. **Z-2** holds iff no runtime handler sets `widget.styles.border` / `widget.styles.outline` from a focus event.
3. **Z-3 / R-5** hold iff app start, `/clear`, and new-turn boundaries all land focus on compose.
4. **Z-4** holds iff `o` jumps to output and `i` jumps to compose, and no plain-letter global has `priority=True`. **Z-4b** holds iff intra-zone tool navigation (`alt+up/down`, `ctrl+alt+up/down`, browse) lands focus inside the tool zone only.
5. **Z-5** holds iff click → focus matches keyboard → focus on the same zone owner.
6. **Z-6** holds iff no ToolPanel + ChildPanel pair paints two focus-ring borders simultaneously.
7. **M-1** holds iff every keystroke in every zone produces effect, route, or hint.
8. **M-2** holds iff no plain-letter global fires while HermesInput has focus.
9. **M-3** holds iff no global binding fires while a modal overlay is visible. (Audit task: add `--modal` TCSS class marker so this becomes mechanical.)
10. **M-4** holds iff zone change and mode change both invalidate stale HintBar copy within one frame.
11. **S-1** holds iff every `scroll_end` call is gated by a pinned-state check.
12. **S-2** holds iff at most one binding returns SCROLL to `pinned-latest` (today: zero — forward gate; H audit assigns the binding).
13. **S-3** holds iff every per-block jump routes through `services/browse.py:scroll_to_tool`.
14. **S-4** holds iff overlay open/close handlers do not call any scroll-mutating method on OutputPanel.
15. **S-5** holds iff no `scroll_to_widget` / `scroll_to_center` call fires from a focus-only handler. *(Common offenders: focus watchers, click handlers on static body widgets.)*
16. **B-1** holds iff every non-overlay `event.key ==` site has a comment naming the layer, OR is migrated to a `BINDINGS` entry.
17. **B-3** holds iff every zone-layer binding is either in HintBar or help overlay.
18a. **R-1** holds iff every overlay close handler restores focus to the saved opener (or saved browse target — see R-2).
18b. **R-2** holds iff context-menu close restores Textual focus to the recorded opener, OR re-adds `--browse-focused` to the prior browse target when no Textual opener existed.
18c. **R-3** holds iff no `.focus()` call exists in compose-submit / tool-block mount handlers (AT-R3 grep).
18d. **R-4** holds iff no `.focus()` call exists in OutputPanel append paths for tool blocks (AT-R4 grep — same as AT-R3).
18e. **R-5** holds iff app start (`app.py:793`) and session resume (`app.py:2086`) land focus on `HermesInput`; `/clear` and new-turn-start are forward gates (AT-Z3) — today they leave focus untouched.
19. **F-1** holds iff no PHASE watcher calls `.focus()` / `.blur()`.
20. **F-2** holds iff browse `scroll_to_tool` lands and flashes on STREAMING blocks.

---

## Glossary

- **Zone.** One of five surfaces (compose, output, tool, status, overlay). Used interchangeably with "surface" in prose.
- **Zone owner.** The single widget per zone that holds focus when that zone is active.
- **Mode.** One of `idle`, `navigating`, `editing`, `trapped`. Determines what keystrokes mean in the focused zone.
- **Idle.** Focused zone, no nav-in-progress, no field-edit-in-progress.
- **Navigating.** User is using arrow / vim / page keys to move within the zone.
- **Editing.** Inside a text input field (HermesInput or overlay-internal field).
- **Trapped.** A modal overlay owns the keyboard exhaustively.
- **Ring (focus chrome).** The visible focus signal on the zone owner. TCSS-driven (`border` / `border-left` / `outline` / `background`), skin-tokenised. Some zones (compose normal mode) signal focus through background tint only, with `outline: none`.
- **Glyph prefix.** The `›` chevron in tool block headers indicating block-level focus within the tool zone.
- **HintBar.** The bottom-chrome line that surfaces current-mode key hints.
- **Chord prefix.** A non-printable or modifier-led key (Ctrl-*, F-keys, Esc, Tab, Enter, arrows-in-completion) that reaches global / layer-X bindings regardless of MODE=`editing`, **except where an editing-layer handler explicitly intercepts** (e.g. Tab for completion-accept in HermesInput `_on_key`).
- **Pinned-latest.** SCROLL state where the OutputPanel auto-reveals new content.
- **Anchored.** SCROLL state where the user has scrolled away from latest; new content does not auto-scroll.
- **Jumped.** SCROLL state induced by browse / scroll-to-tool; one block highlights, jump-to-latest hint visible. *(Target state; today the flash class fires but no state mirror.)*
- **Compose.** The HermesInput zone where the user composes prompts.
- **Compose focus target.** The widget that receives `.focus()` for the compose zone. Two paths exist today: `query_one("#input-area").focus()` (`app.py:793`, `widgets/plan_panel.py:122`) — focuses the wrapping container, which Textual resolves to its first focusable descendant — and `query_one(HermesInput).focus()` (`app.py:2086`) — focuses the inner widget directly. Both land on the same `HermesInput`. The H audit may pick one as canonical.

---

## Changelog

- **2026-04-28** — v0.7: FA-1..FA-4 addenda from Spec H review loop.
- **2026-04-28** — v0.6 DRAFT. Pass-5 polish: checklist item 9 named TCSS class explicitly; item 12 reframed S-2 as forward gate ("at most one"); item 18 split into 18a-18e per R-clause; Channels HintBar target reframed as "one consolidated reactive sink" (not "single-source on HermesApp" — already true today); D-1 cite split into composer/renderer roles; R-2 falsifier's browse-strip clause annotated forward-looking.
- **2026-04-28** — v0.5 DRAFT. Pass-4 fixes: MED-1 split Z-1 cite by role (838 ring; 391/735 suppression; 360 bash-mode paint). MED-2/3 added `background` as fourth focus-channel property (`ToolPanel:focus background: $accent 10%`, `HermesInput:focus background: $surface 20%`); added carve-out for `tool-panel--accent border-left` at non-focus intensities; broadened AT-Z2 to include `background`. MED-4 narrowed Z-4 cite to lines 279-280 + 284-288 (excluding intra-zone alt jumps that live in Z-4b). MED-5 named SCROLL accessor pair `_user_scrolled_up` field + `is_user_scrolled_up()` method. MED-6 corrected count to "11 of 12 gated, 12th is carve-out." MED-7 reconciled R-2 with F-2: opener restoration handles browse-flashed (no-Textual-focus) case via `--browse-focused` re-add. MED-8 added "Compose focus target" glossary entry covering `#input-area` vs `HermesInput` paths. LOW-1 broadened B-1 carve-outs (interrupt 705-708 single-char block). LOW-2 widened plan-panel range to 117-126 + cross-cited escape branch as compose-restoration site. LOW-3 added AT-S5 + new "Invariant lint target" section pointing to `tests/tui/test_focus_nav_invariants.py`. LOW-5 expanded glossary "Ring" to "Ring (focus chrome)" with `background` included. LOW-6 differentiated plain `o`/`i` vs shifted `S` shadowing semantics in M-2.
- **2026-04-28** — v0.4 DRAFT. Pass-3 fixes: HIGH-1 corrected SCROLL state-space — `--browse-newly-anchored` is browse-mode streaming flash gated by `browse_mode`+`_browse_streaming_flash`, NOT a SCROLL state mirror; `--browse-focused` (`services/browse.py:391`) is the closest jump marker. HIGH-2 dropped erroneous `tool_panel/_actions.py:on_focus` cite from Z-1 (handler flashes hint, doesn't paint ring). HIGH-3 added fourth TCSS shape `outline:none` at `hermes.tcss:735` (density-compact override). MED-4/5/6 tightened line refs (alt jumps 272-273, reactives 332/335/346, browse helpers 95/258). MED-7 unified F-2 with `--browse-focused` add at line 391. MED-8 broadened AT-Z2 to cover `border_left` + `add_class("--focus*")`. MED-9 split plain (`o`,`i`) vs shifted (`S`) globals. LOW-7 broadened AT-R3 across mount sites. LOW-8 carved Tab-intercept exception into chord-prefix glossary. LOW-9 cited FS-3 timer location. LOW-10 softened Channels redundancy claim with Z-6 exception.
- **2026-04-28** — v0.3 DRAFT. Pass-2 fixes: HIGH-1 corrected `_lc_reset_turn_state` citation (does not focus); HIGH-2 added `outline:none` suppression for compose normal mode + reframed Z-1 to "at-most-one ring"; HIGH-3 added user-submit re-pin carve-out to S-1; HIGH-4 enumerated all 12 `scroll_end` sites (io.py + tools.py + app.py); HIGH-5 corrected hint-reactive ownership to `HermesApp` (not status_bar.py). MED-1 added HermesInput to B-1 carve-outs; MED-2 added AT-Z2 / AT-F1 AST-grep tasks; MED-3 added Z-4b for intra-zone tool nav (alt+up/down, ctrl+alt+up/down, browse); MED-4 reframed SCROLL as "field binary, behaviour tri-valued"; MED-5 extended applicability matrix overlay×idle for transient overlays; MED-6 made D-1 falsifiable + AT-D1; MED-7 added positive falsifiers + AT-R3/R4 for R-3/R-4. LOW-2 voice; LOW-5 glossary chord-prefix; LOW-6 Z-5 nested click rule; LOW-7 F-2 focus-on-jump labelled target.
- **2026-04-28** — v0.2 DRAFT. Calibrated to concept.md rigor: every rule has `Implemented in:` + `Falsified when:` footers; aspirational rules labeled and listed as audit tasks. Added Z-6 (nested tool focus), R-5 (autofocus lifecycle), F-1/F-2 (Focus × PHASE), axis applicability matrix, B-1 known carve-outs, multi-sink HintBar acknowledgement. Reframed Z-2 to current TCSS reality. Reframed Z-4 to current jumps. Reframed SCROLL as binary-today / tri-state-target. Glossary expanded. Audit checklist rewritten as falsifiable assertions.
- **2026-04-28** — v0.1 DRAFT. Initial frame: ZONE × MODE × SCROLL axes; four channels; four binding layers; restoration + discoverability contracts. Companion to G (composer) concept *(planned)*.

---

## Appendix — v0.7 Frame Addenda (FA-1..FA-4)

These addenda were produced during the Spec H review loop and resolve audit findings that required clarification or extension of the v0.6 frame.

### FA-1 — B-1 carve-out addition

**B-1 carve-out addition:** `services/keys.py:KeyDispatchService.dispatch_key` (entire method body) is a global-layer on_key dispatcher, structurally identical to the already-carved-out `input/widget.py:_on_key`. AT-B1 static analysis MUST exclude this method. Without this exclusion, AT-B1 produces ~30 false positives.

### FA-2 — Z-2 five-shapes list extension

**Z-2 cite extension:** Append `hermes.tcss:367-368` (`HermesInput.--locked:focus { outline: tall $panel-lighten-1 40%; }`) to the "five TCSS shapes" enumeration in Z-2. This rule is real, intentional, and frame-undocumented at v0.6.

### FA-3 — Z-1 known-carve-outs addition

**Z-1 carve-out addition:** `ClarifyWidget:focus` and `ApprovalWidget:focus` paint a focus-tokenised outline. These are inline-modal interactive prompt widgets that own keyboard focus when present; they behave as transient zone owners during their visible lifetime. (Alternative considered: downgrade to `:focus-within` painted by OutputPanel — rejected because users need a localised ring to know which prompt to answer when multiple stack.)

### FA-4 — F-2 falsifier addition

**F-2 falsifier addition:** The rule is also falsified when `services/browse.py:scroll_to_tool` calls `panel.focus()`. Browse mode is navigational, not editing; stealing focus during streaming violates R-3 (compose stays focused on submit). The existing implementation — flashing `--browse-focused` without calling `.focus()` — is the authoritative behaviour. No code change is required; this addendum codifies the decision.
