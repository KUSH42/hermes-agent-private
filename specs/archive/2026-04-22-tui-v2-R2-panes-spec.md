# R2 — Panes Layout Implementation Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-22
**Parent proposal:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md` §3 R2
**Branch target:** `feat/tui-v2-r2-panes` (branched from `main`; rebase onto `feat/textual-migration` at merge-back)
**Flag gate:** `display.layout: "v1" | "v2"` (default `"v1"`)
**Scope:** three-pane layout with fall-through to v1 single-column below 120 cols, PaneManager, per-session layout persistence, `Ctrl+\` output split. Code: no. Tests: many, documented as patches.
**Non-goals:** see §11.

---

## 1. Purpose and problem statement

The parent audit's S2 reads: *"single-column layout is wrong for agents."* Hermes today packs prose, reasoning, tool calls, sub-agents, approvals, diffs, and browse affordances into one vertical stream. Content fights for space; sub-agent nesting (`SubAgentPanel` / `ChildPanel`) is a single-column workaround; approvals freeze the context that would inform the decision.

R2 introduces a three-pane default layout:

```
┌─────────────┬──────────────────────────┬─────────────┐
│ Plan / Queue│         Output           │ Context /   │
│   (R1)      │ (prose + tool + reason)  │ Diff / Cost │
│ collapsible │                          │ collapsible │
├─────────────┴──────────────────────────┴─────────────┤
│               Input (multi-line)                      │
├───────────────────────────────────────────────────────┤
│ StatusBar · HintBar                                   │
└───────────────────────────────────────────────────────┘
```

R2 ships only the **skeleton**: PaneManager, pane containers, breakpoint logic, layout persistence, split shortcut, and a compatibility adapter that puts existing `OutputPanel` in the center pane. Side panes start **empty** (host `PlanPanelStub` / `ContextPanelStub`), to be filled by R1, R6, R7, R9 later.

---

## 2. Verified current state (audit cross-check)

The parent audit cites several facts. Before citing, each was verified against the worktree at `/home/xush/.hermes/hermes-agent/.claude/worktrees/thinking-widget-v2/`.

### 2.1 `HermesApp.compose()` — current structure

Verified in `hermes_cli/tui/app.py:539–613`. Current compose is a **flat list** with no top-level horizontal container. Yields in order:

1. `OutputPanel(id="output-panel")` — takes all available vertical space.
2. `TTEWidget(id="tte-effect")` — `layer: overlay`, `dock: top`.
3. `Vertical(id="overlay-layer")` — holds `ClarifyWidget / ApprovalWidget / SudoWidget / SecretWidget / UndoConfirmOverlay`.
4. `AssistantNameplate`, `HintBar`, `SessionBar`, `_SessionNotification`, `InlineImageBar`, `ImageBar`, `TitledRule#input-rule`.
5. Pre-mounted overlays (16 today: `CompletionOverlay`, `HistorySearchOverlay`, `KeymapOverlay`, `HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, `WorkspaceOverlay`, `SessionOverlay`, `NewSessionOverlay`, `MergeConfirmOverlay`, `ModelPickerOverlay`, `ReasoningPickerOverlay`, `SkinPickerOverlay`, `YoloConfirmOverlay`, `VerbosePickerOverlay`, `ToolPanelHelpOverlay`). Verified via `grep -c "yield .*Overlay(" hermes_cli/tui/app.py` = 16.
6. `Horizontal(id="input-row")` → chevron + `HermesInput` + spinner-overlay.
7. `PathSearchProvider` (invisible), `PlainRule#input-rule-bottom`, `VoiceStatusBar`, `StatusBar`, `DrawilleOverlay`, `FPSCounter`, `ContextMenu`.

**Correction to audit:** the audit implies `OutputPanel` is followed directly by input; it is not. `AssistantNameplate`, three bars (`HintBar`, `SessionBar`, `_SessionNotification`), two image bars, and a titled rule sit between `OutputPanel` and `#input-row`. R2 must preserve this stack relative to the input row.

### 2.2 TCSS layout — current width assumptions

Verified in `hermes_cli/tui/hermes.tcss`:

- No app-level `grid` or `layout: horizontal` declarations. Textual defaults layout to vertical stacking.
- `width: 1fr` appears 7 times in `hermes.tcss` (lines 222, 232, 314, 615, 795, 817 + `.--no-preview VirtualCompletionList`) and 17 times in Python `DEFAULT_CSS` blocks. All current uses assume the widget is the **only** thing on its horizontal row, not one of several siblings.
- `Screen { layers: base overlay tooltip; }` — only three layers today. R2 does not need a new layer.
- `#input-row` is a `Horizontal` with `height: auto; padding: 0 1;` — OK for side-by-side children but presumes row occupies full width.
- `#overlay-layer` is a `Vertical` — not dock-bottom; relies on compose order.

**Correction to audit:** the audit claims "every widget with `width: 1fr` assumptions needs review." The actual count is moderate (~24 sites), and almost all are inside overlay widgets (which span full screen regardless of pane layout) or the input row. Only the **output-pane-interior** `1fr` uses (`HermesInput`, `#spinner-overlay`, `VirtualCompletionList`, `PreviewPanel`) need verification once constrained to center-pane width; the rest are fine.

### 2.3 Dock-bottom stacking (per parallel sessions skill notes)

No widgets currently use `dock: bottom` in `hermes.tcss`. `StatusBar`, `PlainRule`, `VoiceStatusBar` rely on **compose order**: because they yield after `OutputPanel` in a vertical App, they appear below it. Per SKILL.md §Parallel sessions: *"multiple `dock: bottom` widgets stack bottom-to-top in compose order. `_SessionNotification` uses `layer: overlay` + `dock: bottom` to float above without disturbing others."* R2 will introduce `dock: bottom` for `StatusBar` / `PlainRule` / `VoiceStatusBar` to pin them below the pane row — see §7.

### 2.4 Resize machinery

Verified in `hermes_cli/tui/app.py:714–761` and `hermes_cli/tui/_app_watchers.py:57–81`:

- `_RESIZE_DEBOUNCE_S = 0.06` (60 ms) — `on_resize` restarts a single-shot `set_timer`. `_flush_resize` then does the app-level work.
- `watch_size` (in `_WatchersMixin`) is the raw per-event path; it only toggles `HintBar` / `ImageBar` / `PlainRule` visibility based on height. No horizontal breakpoint logic today.
- `compact: reactive[bool]` is flipped inside `_flush_resize` at threshold `w <= 120 or h <= 30` (current `M2` logic). Hard floor `w < 30` forces compact even when `_compact_manual` is set.

**Relevant to R2:** our pane-collapse breakpoint at **120 cols** coincides exactly with the existing `compact` trigger. R2 must make sure `compact == True` implies `layout == single-column` and vice versa — we do not want compact header styles on a three-pane frame, nor a 3-pane frame on a terminal deemed "too narrow for compact chrome."

### 2.5 Existing multi-pane constructs

- `SubAgentPanel` (`sub_agent_panel.py:99`) — `Widget` subclass hosting aggregated child tool panels. Single-column by design; builds a tree using `SubAgentBody(Vertical)` + gutter glyphs. **Verified binary collapse (D3, 2026-04-22):** `collapsed: reactive[bool]` is the sole collapse axis; `CollapseState` IntEnum was retired.
- `ChildPanel` (`child_panel.py`) — `ChildPanel(ToolPanel)`; toggles via `action_toggle_compact` bound to Space. `_is_child = True` suppresses the `┊` gutter connector.
- `#overlay-layer` — a `Vertical` container, not a pane. Used for pre-mounted modal overlays; hidden by default, toggled via `--visible` class.

None of these constitute a "pane" in the R2 sense (resizable, hostable, persistable). R2 introduces that abstraction fresh.

---

## 3. Architecture

### 3.1 Module layout

New files:
- `hermes_cli/tui/pane_manager.py` — `PaneManager`, `PaneHost` protocol, `PaneId` enum, `LayoutMode` enum, breakpoint logic, persistence wiring.
- `hermes_cli/tui/widgets/pane_container.py` — `PaneContainer(Widget)` — the visual shell (border, title, focus ring).
- `hermes_cli/tui/widgets/plan_panel_stub.py` — empty placeholder until R1 lands.
- `hermes_cli/tui/widgets/context_panel_stub.py` — empty placeholder until R6/R9 land.

Touched files:
- `hermes_cli/tui/app.py` — `compose()` restructured; new mixin include.
- `hermes_cli/tui/hermes.tcss` — pane rules, dock-bottom rules for chrome, responsive class selectors.
- `hermes_cli/tui/_app_watchers.py` — `watch_size` emits breakpoint signal to PaneManager.
- `hermes_cli/tui/_app_key_handler.py` — new bindings (§6).
- `hermes_cli/tui/_app_constants.py` — add `/layout` slash command.
- `hermes_cli/tui/_app_commands.py` — `/layout` handler.
- `hermes_cli/tui/session_manager.py` — persist `session.layout` blob (dict) alongside existing session JSON.
- `hermes_cli/tui/resize_utils.py` — new threshold constants `THRESHOLD_PANES_OFF = 120`, `THRESHOLD_PANES_WIDE = 160`, shared with PaneManager.
- `hermes_cli/tui/config.py` — `display.layout` field in `DEFAULT_CONFIG`; `display.layout_v2` nested block for breakpoints and default pane widths.

### 3.2 `PaneManager`

`PaneManager` is a plain class (not a mixin, not a Textual widget) instantiated in `HermesApp.__init__` and held at `self._pane_manager`. This aligns with the R4 direction (services-over-mixins) without pre-committing to it.

Responsibilities:

1. Hold the current `LayoutMode` reactive (but as a plain value; the App's `size` reactive drives transitions).
2. Map `PaneId` → hosted widget reference (cached, not queried).
3. Host a registry of pane contents; expose `set_host(pane_id: PaneId, host: PaneHost) -> None` so R1/R6/R7/R9 can install contents without knowing the layout code.
4. Compute pane widths from `(term_w, layout_mode, user_overrides)` — pure function, unit-testable.
5. On size change (fed by `_flush_resize`, not `watch_size`), decide whether to transition and emit a single `_apply_layout()` call.
6. Serialize state to `dict` for session persistence; deserialize on session resume.
7. Orchestrate the `Ctrl+\` output split (§6).

`PaneManager` does **not**:
- Hold strong references to unmounted widgets (its `PaneHost` registry drops refs on pane teardown; it only caches `PaneContainer` children — which are persistent per G-1 — not dynamically-mounted content).
- Fire Textual reactives directly. It sets CSS classes on the `#pane-row` and on each `PaneContainer`; reactive watchers (`watch_compact`, `watch_size`) stay in the App / `_WatchersMixin`.
- Perform focus routing beyond "focus the pane by id" (see §5).

### 3.3 `PaneHost` protocol

Structural (duck-typed, per SKILL.md MagicMock guidance):

```text
PaneHost:
  pane_id: PaneId                           # identity (set by PaneManager)
  widget: Widget                            # the concrete Textual widget to mount
  preferred_width_cells: int | None         # hint; honored if layout allows
  collapsible: bool                         # can user Ctrl-[ collapse?
  focus_binding: str | None                 # keystroke to jump focus (e.g. "f6")

  def on_pane_show(self) -> None: ...       # called after mount into pane
  def on_pane_hide(self) -> None: ...       # called before unmount in single-col
  def on_pane_width_change(self, w: int) -> None: ...
```

`PaneHost` is a protocol, not an ABC — existing panels (`OutputPanel`) don't subclass it; an adapter wraps them.

### 3.4 `LayoutMode` and breakpoints

```text
LayoutMode enum:
  SINGLE     # <= 119 cols OR user forced — current v1 stack
  THREE      # 120..159 cols — 3 panes, side panes at 22-24 cells
  THREE_WIDE # >= 160 cols — 3 panes, side panes at 28-34 cells
```

Breakpoints (in `resize_utils.py`):
- `THRESHOLD_PANES_OFF = 120` — below this, fall through to SINGLE.
- `THRESHOLD_PANES_WIDE = 160` — at/above, side panes get more cells.
- `HYSTERESIS = 2` (already present) — applies to both boundaries so drag-resize doesn't flap.

Pane width formulas (cells, integer):

```
SINGLE:     center = term_w (no side panes mounted)
THREE:      left = 22,  right = 24,  center = term_w - 46
THREE_WIDE: left = 28,  right = 32,  center = term_w - 60
```

Left/right widths may be overridden per-session via `session.layout.left_w` / `session.layout.right_w`; clamped to `[16, term_w // 3]` for sanity. No mouse-drag resize in R2 (see non-goals §11); user may only set widths via `/layout left=28` slash command.

**Minimum center-pane guard.** Spec-level invariant: `center_w >= THRESHOLD_TOOL_NARROW` (80 cells, matches existing `resize_utils.THRESHOLD_TOOL_NARROW`). If `term_w - left_w - right_w < 80`, `PaneManager._compute_widths()` shrinks `left_w` and `right_w` proportionally to restore 80 cells of center; if they are already at their minimum (16 each), the mode falls through to `SINGLE`. This prevents `StreamingToolBlock`, `CodeBlock`, and `DiffBlock` — all of which degrade badly below ~72–78 cells — from rendering inside an under-width center pane.

Height: pane row height is `1fr` — fills vertical space between top chrome (nameplate + hint bar + image bars + titled rule) and the docked bottom stack (input row + rule + voice + status).

### 3.5 CSS variable plan

New component variables (added to `COMPONENT_VAR_DEFAULTS` per SKILL.md skin-completeness checklist, and declared in `hermes.tcss`):

- `pane-border` — border color of pane containers (default `#333333`). Distinct from existing `panel-border` (used for tool panels) so skins can tune pane chrome independently; if a skin wants unified chrome it can alias `pane-border` to `panel-border`.
- `pane-border-focused` — active pane border (default `#5f87d7`, a blue close to the existing `primary-darken-3` reference; the actual `primary` is `#7C3AED`. A distinct literal default is chosen so focus-border styling is independent of the skin's accent hue; skins that want focus = accent simply override this key to `$primary`).
- `pane-title-fg` — pane title text color (default `#888888`, matches existing `text-muted`).
- `pane-divider` — the vertical rule between panes (default `#2a2a2a`).

Declaration pattern in `hermes.tcss` (added alongside existing `$panel-border` declaration near line 25):

```
$pane-border: #333333;
$pane-border-focused: #5f87d7;
$pane-title-fg: #888888;
$pane-divider: #2a2a2a;
```

Any new `$var-name` not declared in `hermes.tcss` causes a TCSS parse error — see SKILL.md §CSS/TCSS (variables must appear in the .tcss file *and* in `COMPONENT_VAR_DEFAULTS`; `get_css_variables()` alone is insufficient). All four vars must land in Python defaults **and** in every bundled skin YAML that exists at merge time (today: `skins/matrix.yaml` is the only one committed on this worktree; additional skins — tokyo-night / catppuccin / solarized-dark / etc. — live on `feat/tabbed-skin-picker` and will need the same update before merge). Skin-completeness enforcement: run the existing skin-completeness check script (referenced in `reference_hermes_skin_skill.md`) against every `skins/*.yaml` present at merge time — fail the build if any skin is missing the new keys.

### 3.6 Compose order (v2, `display.layout == "v2"`)

**Note on OutputPanel.** In v1 today (verified at `app.py:540`), `OutputPanel` is instantiated *inline in `compose()`* as the first yield — it is **not** currently held at `self._output_panel` from `__init__`. R2 introduces both changes together: (a) move the `OutputPanel` construction into `HermesApp.__init__` and stash it at `self._output_panel`; (b) in v1 mode `compose()` yields `self._output_panel`; in v2 mode `compose()` does **not** yield it and `on_mount` instead calls `pane_center.mount(self._output_panel)` (see §3.7, §4, and G-10 / G-14). Rationale: R2 needs a stable reference to re-parent the panel under `pane-center` without re-instantiating it (which would lose stream state). Constructing in `__init__` is also the codebase-conventional place for early-needed widgets (per G-14). This is the single most consequential structural change; the rest of compose is textually re-arranged but semantically equivalent to v1.

```text
HermesApp.compose():
    # --- Screen-level overlays (unchanged) ---
    yield TTEWidget(id="tte-effect")
    with Vertical(id="overlay-layer"):                # unchanged
        yield ClarifyWidget/ApprovalWidget/Sudo/Secret/UndoConfirm
    yield AssistantNameplate(...)
    yield HintBar(id="hint-bar")
    yield SessionBar(id="session-bar")
    yield _SessionNotification(id="session-notification")
    yield InlineImageBar/ImageBar
    yield TitledRule(id="input-rule", show_state=True)

    # --- Pane row (NEW) ---
    with Horizontal(id="pane-row"):
        yield PaneContainer(id="pane-left",   pane_id=PaneId.LEFT)
        yield PaneContainer(id="pane-center", pane_id=PaneId.CENTER)
        yield PaneContainer(id="pane-right",  pane_id=PaneId.RIGHT)

    # --- Pre-mounted overlays (unchanged; still screen-level) ---
    yield CompletionOverlay, HistorySearchOverlay, KeymapOverlay,
          HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay,
          SessionOverlay, NewSessionOverlay, MergeConfirmOverlay,
          ModelPickerOverlay, ReasoningPickerOverlay, SkinPickerOverlay,
          YoloConfirmOverlay, VerbosePickerOverlay, ToolPanelHelpOverlay
    # (16 overlays — order preserved from v1 §2.1)

    # --- Split target stub (pre-mounted, hidden by default; see §6 / G-1) ---
    yield SplitTargetStub(id="split-target-stub")     # display: none until Ctrl+\

    # --- Input row (unchanged structure, now dock-bottom) ---
    with Horizontal(id="input-row"):
        yield Static("❯ ", id="input-chevron")
        yield HermesInput(id="input-area")
        yield Static("", id="spinner-overlay")
    yield PathSearchProvider(id="path-search-provider")
    yield PlainRule(id="input-rule-bottom")
    yield VoiceStatusBar(id="voice-status")
    yield StatusBar(id="status-bar")

    # --- Overlay layer widgets (unchanged) ---
    yield DrawilleOverlay, FPSCounter, ContextMenu
```

**Key change:** the content between TitledRule and input-row is now a **single `#pane-row` Horizontal** containing three `PaneContainer` widgets. Center pane initially hosts the existing `OutputPanel`. Top chrome (nameplate, hint bar, session bar, session notification, image bars, titled rule) stays in compose order above the pane row — this preserves existing visual layout and existing tests that query these in order.

**`OutputPanel` mount.** See the note above §3.6 for the `__init__` vs `compose` move (new in R2). The preferred API is `PaneContainer.set_content(output_panel)` — a thin wrapper around `pane_container.mount(widget)` that also records `pane_host.widget = widget` for later focus routing. This preserves the "all dynamic content uses `before=tool_pending`" mount-order contract (`project_output_pane_spec.md`) because `OutputPanel`'s own interior mount logic is untouched — only *its* parent changes from `Screen` (v1) to `pane-center` (v2).

### 3.7 Compose order (v1, `display.layout == "v1"`)

Unchanged from today. `pane_manager.py` is imported but `PaneManager.enabled == False` — all public methods no-op.

---

## 4. Compatibility path (existing widgets)

| Widget | v1 today | v2 behavior | Notes |
|---|---|---|---|
| `OutputPanel` | Top-level child of App | Mounted into `pane-center` PaneContainer | No API changes. Existing tests that `app.query_one(OutputPanel)` still pass. |
| `MessagePanel` | Child of `OutputPanel` | Unchanged | Always inside `OutputPanel`. |
| `SubAgentPanel` | Child of `MessagePanel` | **Deferred:** stays in center pane | See §9 Risks. R2 does not move sub-agent output to a side pane; §9 flags the option and defers to R1 / dedicated follow-up spec. |
| `ChildPanel` | Child of `SubAgentPanel` | Unchanged | Follows parent. |
| `ToolPanel` | Child of `MessagePanel` | Unchanged | Follows center pane width via existing `compact` / `1fr` logic. |
| `HintBar`, `SessionBar`, `_SessionNotification` | Below OutputPanel | **Above** pane row (top chrome) | Same compose position; visually now sandwich the pane row at top rather than sandwich OutputPanel. |
| `AssistantNameplate` | Above HintBar | Unchanged position | Remains in top chrome. |
| `HermesInput` / `#input-row` | Below chrome | **Dock-bottom**, below pane row | See §7 for dock mechanics. |
| `StatusBar`, `PlainRule`, `VoiceStatusBar` | Below input | **Dock-bottom stack**, below input row | Compose order preserved; CSS adds `dock: bottom`. |
| `DrawilleOverlay`, `FPSCounter`, `ContextMenu` | overlay layer | Unchanged | Layer-positioned, independent of pane row. |
| All pre-mounted overlays | `--visible` toggled | Unchanged | Screen-level; span full width regardless of pane layout. `CompletionOverlay` is still composed immediately before `#input-row` so it sits above the input in natural flow (no offset math — see §4.3). |

### 4.1 SubAgentPanel redundancy — decision

R2 does **not** remove or move `SubAgentPanel`. Three reasons:

1. SubAgentPanel was just reworked (D3, 2026-04-22) and is stable with 50 tests.
2. Moving sub-agent output to a side pane requires per-turn routing logic in `_app_tool_rendering.py` that interacts with R1 (Plan Panel) — better specced as an R1 concern.
3. The "redundant" framing assumes a side pane will host sub-agent output; that's a design call for R1/R7, not R2.

R2 flags this as a **follow-up candidate** (see §9 Risks / §10 Phase gates). Acceptance criterion: R2 must not make SubAgentPanel **worse** — in v2 mode the sub-agent tree remains in the center pane and renders as it does today. Tests verify this.

### 4.2 R1 (Plan Panel) standalone-ability

The parent proposal sequences R1 before R2. R2 is designed so that **R1 can ship without R2** and vice versa:

- If R1 ships first (v1 layout still active): `PlanPanel` is rendered inline in `OutputPanel` as a collapsible region at top-of-scroll, per the R1 spec's "single-column fallback" mode. No pane infrastructure required.
- If R2 ships first (no R1): left pane hosts `PlanPanelStub` (empty placeholder with text "Plan will appear here — R1"). User sees the layout skeleton.
- If both ship: `PlaneManager.set_host(PaneId.LEFT, plan_panel_host)` is called at app-mount. `PlanPanelHost` implements the `PaneHost` protocol and wraps the R1 `PlanPanel` widget.

R2 therefore does not hard-depend on R1's types. `pane_manager.py` imports only `PaneHost` (protocol). Tests in Phase 1 use a `FakePlanHost` duck type.

### 4.3 Overlay positioning

`CompletionOverlay` in v1 is composed **immediately before** `#input-row` (verified at `app.py:573`, comment: *"CompletionOverlay must be composed BEFORE HermesInput so it sits directly above the input in the natural layout flow (no dock/offset)"*). In v2 the `#input-row` is dock-bottom and still comes after `#pane-row` in compose order; CompletionOverlay will therefore still render directly above the input row in natural flow — no offset math to change.

`HistorySearchOverlay` and all 14 other pre-mounted overlays use `layer: overlay` + visibility toggle, positioned via their own CSS (not relative to input row). They render above the pane row regardless of pane layout.

Pre-mounted overlays (`HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, etc.) are screen-level and span full width; they render *above* the pane row when `--visible`. No change needed.

---

## 5. Focus routing and keyboard model

### 5.1 Pane focus

PaneManager tracks `_focused_pane: PaneId = PaneId.CENTER` as a plain attribute. It does not own focus; it directs focus to the pane's primary focusable descendant when asked.

Keystrokes:

- `F5` — focus left pane (Plan)
- `F6` — focus center pane (Output)
- `F7` — focus right pane (Context)
- `Ctrl+[` — collapse/expand left pane
- `Ctrl+]` — collapse/expand right pane
- `Ctrl+\` — split center pane (see §6)
- `F9` — cycle focus among *visible* panes only (skips collapsed). Forward-only; wraps. `Shift+F9` cycles backward.

**Keybinding rationale.** `Ctrl+Tab`/`Ctrl+Shift+Tab` were considered and rejected: (a) most terminals do not deliver these as distinct keys (they collapse to `Tab`/`Shift+Tab`, which HermesInput already uses for completion navigation); (b) Textual 8.x only receives these reliably under modern `kitty` keyboard protocol or equivalent. `F9` is used because F1/F2/F5/F6/F7/F8 are already bound (`app.py:288–291` — F8=FPS HUD toggle, F1=help, F2=usage, F5/F6/F7 newly claimed here for left/center/right pane focus) and F9–F12 are currently free. `Ctrl+[` is byte-identical to `ESC` in legacy terminals and can collide with overlay dismissal. The R2 strategy is **not** to probe terminal capabilities (no `term_capabilities.py` module exists today and adding one is out of scope); instead PaneManager registers `Ctrl+[` / `Ctrl+]` as the primary bindings and `Alt+[` / `Alt+]` as always-on aliases. Users on terminals that conflate `Ctrl+[`→`ESC` just use the Alt form. `Ctrl+\` historically sends `SIGQUIT`; Textual's keyboard layer intercepts it before the shell sees it, but this binding must be advertised in `KeymapOverlay` so users who bypass Textual focus (e.g. an embedded mpv) don't crash the app. Document both bindings and the Alt alias in the `_app_key_handler.py` comment block and `docs/keybindings.md`.

Unbound in v1; bound via `_app_key_handler.py` guarded by `self._pane_manager.enabled`.

**Tab cycle:** cycle order is `[left, center, right]` filtered by `visible and not collapsed`. Return key cycles into the pane's first focusable child if one exists; otherwise focuses the pane container itself (which then delegates Up/Down to its child via standard Textual focus chain).

### 5.2 Input row focus (unchanged priority)

The input row still owns keyboard by default. Pane focus is **escape-latched**: while a pane is focused, `Esc` returns focus to `HermesInput`. This matches current overlay dismissal behavior (overlays already route `Esc` to input). Prevents users getting "lost" in panes.

### 5.3 Mouse and scroll interactions

Not a non-goal — clarified here as an explicit deliverable:

- **Left-click on pane title / border** — focus that pane. If pane is collapsed, expand it.
- **Middle-click on pane title** — toggle collapse/expand (keyboard-equivalent of `Ctrl+[` / `Ctrl+]`).
- **Right-click on pane title** — open `ContextMenu` with items *Expand / Collapse / Focus / Reset width*.
- **Mouse wheel inside a pane** — scrolls that pane's content (Textual default; no new code).
- **Click outside any pane** (chrome, input row) — focus returns to `HermesInput` (matches Esc-latch behavior, §5.2).
- **Drag on pane border** — **non-goal** (§11). Hover over the inter-pane divider shows no cursor change in R2 to avoid implying drag-resize.

Tests (in Phase 3): `test_pane_responsive.py::test_click_title_focuses`, `test_middle_click_toggles_collapse`, `test_click_outside_returns_to_input`.

### 5.4 Browse mode interaction

Browse mode (`_BrowseMixin`) operates on OutputPanel anchors. When left/right panes become focusable, browse-mode actions (`[`, `]`, `{`, `}`, `Alt+↑↓`) stay bound to browse-active state on the center pane. Side pane focus does not activate browse mode; `browse_mode = False` while side pane is focused.

---

## 6. `Ctrl+\` — split center pane

`Ctrl+\` toggles center-pane split between:

- **Unified:** one OutputPanel (default).
- **Split:** OutputPanel on top (2/3 height), a second `OutputPanel`-compatible host on bottom (1/3). Initial content: comparison view / alt-session mirror / reasoning-only view.

Implementation approach: PaneContainer for `pane-center` contains a `Vertical` with two child slots. `SplitTargetStub` is **pre-mounted** (per G-1: never dynamically mount/unmount at runtime) with `display: none`; on split PaneManager toggles `display` and updates the `Vertical`'s size distribution via CSS class (`.--split` on `pane-center` triggers 2/3 : 1/3 height rules); on unsplit the class is removed and the stub returns to `display: none`. OutputPanel itself is never moved; only the stub's visibility and the parent container's sizing change.

R2 ships the split **mechanism only**. The second host is an empty `SplitTargetStub` widget with label "Split target — set from command palette". Content wiring (R7 session mirror, reasoning extraction) is deferred.

Persistence: split state stored in `session.layout.center_split: bool` and `session.layout.split_target: str | None`.

---

## 7. Dock-bottom stacking

Current compose order produces the correct visual stack because Textual lays out `App` vertically by default and `OutputPanel` expands to fill available space. With a pane row consuming the flexible middle, the input row and below need explicit docking.

TCSS additions (v2-gated via app class `.layout-v2`):

```
HermesApp.layout-v2 #input-row        { dock: bottom; }
HermesApp.layout-v2 #input-rule-bottom { dock: bottom; }
HermesApp.layout-v2 VoiceStatusBar     { dock: bottom; }
HermesApp.layout-v2 StatusBar          { dock: bottom; }
HermesApp.layout-v2 #pane-row          { height: 1fr; }
```

Per SKILL.md parallel-sessions notes: *"multiple `dock: bottom` widgets stack bottom-to-top in compose order."* Compose order is `input-row`, `path-search-provider` (invisible), `input-rule-bottom`, `VoiceStatusBar`, `StatusBar`. Bottom-to-top stacking means `StatusBar` pins to the actual bottom, with `VoiceStatusBar` above it, then the rule, then the input row. **This matches current visual order.** Verified via `grep -n dock hermes.tcss` today (0 hits) and by inspecting the compose sequence.

`_SessionNotification` is already `layer: overlay` + `dock: bottom` (per SKILL.md) — unchanged. It floats over any stack.

**Top chrome** (nameplate, hint bar, session bar, image bars, titled rule) is **not** docked — it stays in normal compose flow above `#pane-row`. In v2 this row fills from just-under-chrome to just-above-input-row.

---

## 8. Configuration and persistence

### 8.1 Config flag

`config.py` `DEFAULT_CONFIG["display"]` gains:

```
layout: "v1"          # "v1" | "v2"
layout_v2:
  panes_off_cols: 120        # breakpoint; advisory, clamped to resize_utils values
  panes_wide_cols: 160
  default_left_w: 22
  default_right_w: 24
  default_left_wide_w: 28
  default_right_wide_w: 32
  start_collapsed_left: false
  start_collapsed_right: false
  center_split_enabled: false
```

Also in `config.yaml` template (same keys, commented out). Startup reads `display.layout`; if `"v2"` and `display.layout_v2` missing, defaults fill in.

**Config vs `resize_utils` relationship.** `resize_utils.THRESHOLD_PANES_OFF` / `THRESHOLD_PANES_WIDE` are the default module-level constants (120 / 160). At app startup, `PaneManager.__init__` reads the user's `display.layout_v2.panes_off_cols` / `panes_wide_cols` (if present) and clamps them to sane bounds (off in `[60, 180]`, wide in `[off+20, 240]`, `wide > off`). The **clamped user value** becomes the live threshold used by `PaneManager._compute_mode()`; `resize_utils` constants are only the fallback defaults. Other widgets that import `resize_utils.THRESHOLD_PANES_OFF` directly (if any future caller) get the module default, not the user override — PaneManager owns the live value.

### 8.2 Migration

- **Default:** `"v1"`. Existing users land on current behavior. No silent migration.
- **Opt-in:** user sets `display.layout: "v2"` in `~/.hermes/config.yaml`, or runs `/layout v2`. Either persists.
- **Runtime toggle:** `/layout v2` / `/layout v1` slash command (lives in `_app_constants.py` + `_app_commands.py`). Toggling mid-session does **not** reload in place — it prints `"Layout change requires restart"` to status and writes the config.

**Rationale:** swapping compose order at runtime risks widget lifecycle bugs (mount/unmount races, watcher timing). Keep it startup-bounded for R2. Future R-items may revisit.

### 8.3 Per-session layout persistence

`session_manager.py`'s `session.json` gains a `layout` blob:

```
"layout": {
  "mode": "three_wide",         // "single" | "three" | "three_wide"
  "left_collapsed": false,
  "right_collapsed": false,
  "left_w": 28,
  "right_w": 32,
  "center_split": false,
  "split_target": null          // reserved for R7
}
```

On session resume: `PaneManager.load_state(session.layout)`. If `mode` mismatches the current terminal size, resize wins (mode computed from current width at show). `left_w` / `right_w` restored regardless.

On session save: `PaneManager.dump_state() -> dict`; `_SessionsMixin` writes into `session.json` via its existing atomic-write path.

---

## 9. Risks and mitigations

**R-1. SubAgentPanel redundancy.** Moving nested tool output to a side pane competes with R1 (plan panel). *Mitigation:* R2 leaves SubAgentPanel in place. R1's spec decides.

**R-2. Responsive behavior at odd sizes.** Wide-short terminals (e.g. 200×15) would render 3 panes at ~185 cells wide but only ~4 rows tall (after chrome + input + status). *Mitigation:* add secondary height check — if `h < 20` and `mode != SINGLE`, force SINGLE regardless of width. New constant `THRESHOLD_PANES_MIN_HEIGHT = 20` added to `resize_utils.py`, distinct from the existing `THRESHOLD_MIN_HEIGHT = 8` (MinSizeOverlay) and `THRESHOLD_BAR_HIDE = 12` (chrome hide). Rationale: panes need ≥8 lines of content after ~10 lines of top chrome + bottom stack + input row.

**R-3. Focus routing between panes.** Users get stuck in a pane without obvious escape. *Mitigation:* Esc always returns to input (§5.2); `F5/F6/F7` always work; StatusBar shows a brief "Esc → input" hint when any non-center pane first receives focus.

**R-4. Tabbing cycle with collapsed panes.** Tab cycling through invisible panes is confusing. *Mitigation:* cycle filters on `visible and not collapsed` (§5.1). Collapsed panes are skipped until expanded.

**R-5. Dock-bottom stacking order bugs.** `#input-row` and friends must not be hidden by `#pane-row`. *Mitigation:* TCSS rules in §7 tested explicitly in Phase 3; screenshot-like snapshot test that captures widget `region` (y-coord) for each bottom widget and asserts `StatusBar.region.y > VoiceStatusBar.region.y > ...`.

**R-6. `width: 1fr` inside a fixed-width pane.** `HermesInput` uses `width: 1fr` — inside a pane with fixed width, `1fr` resolves to the pane's inner width. *Mitigation:* `#input-row` is **not** inside a pane (it's dock-bottom, spans full width), so `HermesInput` sees full width. Verified. Widgets inside `OutputPanel` that use `1fr` (code blocks, tool panels) resolve to center-pane width — which is the desired behavior.

**R-7. Overlay offset math.** `CompletionOverlay` / `HistorySearchOverlay` position relative to input row. *Mitigation:* input row position is unchanged (still bottom-anchored); no math change. Covered by existing completion-overlay tests (regression).

**R-8. Reactive watcher timing during reflow.** Multiple reactives fire during a layout transition (`compact`, `size`, PaneManager-internal); watcher order is not guaranteed. *Mitigation:* all app-level layout work happens in `_flush_resize` (serialized). PaneManager's `_apply_layout` is idempotent. Watchers that touch DOM wrap mutations in try/except (pattern from `watch_compact`).

**R-9. `_flush_resize` debounce (60 ms) hides rapid transitions.** User drags terminal through 120-col boundary rapidly → expected flicker between modes. *Mitigation:* hysteresis of 2 cells (already in `resize_utils.crosses_threshold`) ensures once-transitioned, small jitter doesn't re-fire.

**R-10. Compact interaction.** `compact: reactive[bool]` fires at `w <= 120`. Same threshold as `THRESHOLD_PANES_OFF`. *Mitigation:* `compact == True` ⇔ `LayoutMode.SINGLE`. PaneManager reads `self.app.compact` rather than owning a parallel reactive. Single source of truth.

**R-11. Heavy test churn.** 200–400 tests assume single-column ordering. *Mitigation:* default flag `"v1"`; existing tests unchanged. New tests targeted at v2 (see §10 per-phase counts). Patch-pattern documented §13.

---

## 10. Phases and test counts

Each phase is shippable standalone (`display.layout: "v1"` default means no user sees pane behavior until phase 4).

### Phase 1 — Scaffolding (no UX change)

- Create `pane_manager.py`, `widgets/pane_container.py`, stubs.
- Add `display.layout` flag + config plumbing (no runtime effect).
- Add CSS variables + TCSS declarations (defaults only).
- Update 5 bundled skins with new component vars.
- **No** compose change; app.py `compose()` takes `display.layout` but always uses v1 path.
- Tests: **~22** in `tests/tui/test_pane_manager.py` — pure `PaneManager` logic (width formulas, breakpoint hysteresis, state dump/load, `PaneHost.set_host` registration, idempotent `_apply_layout`). Plus **~4** in `test_theme_manager.py` for new defaults + skin completeness check.

**Gate:** `python3 -c "from hermes_cli.tui.app import HermesApp; print('OK')"` + all existing tests green.

### Phase 2 — Compose wiring behind flag

- `compose()` branches on `display.layout`. v2 path yields `Horizontal#pane-row` with three PaneContainers.
- Dock-bottom TCSS rules gated on `HermesApp.layout-v2` class (added in `on_mount` when flag set).
- Adapter mounts `OutputPanel` into center pane.
- No side-pane content yet (stubs visible with placeholder text).
- Tests: **~30** in `tests/tui/test_pane_layout_compose.py` — construct `HermesApp(cli=MagicMock())`, set `app._display_layout = "v2"` before `run_test` (Phase 1 adds `_display_layout` as a plain attribute on `HermesApp`, sourced from `config.display.layout` at `__init__`; tests may override directly), then `async with app.run_test(size=(140,40)) as pilot:` — verify 3 panes visible, verify OutputPanel is child of `pane-center`, verify dock-bottom ordering via `widget.region.y`, verify single-column fall-through at `size=(100,40)`.

**Gate:** v2 screenshot sanity + no v1 regressions.

### Phase 3 — Breakpoints, responsive, focus

- Wire `_flush_resize` → `PaneManager.on_resize`.
- Implement F5/F6/F7/F9/Shift+F9/Ctrl+[/Ctrl+]/Alt+[/Alt+] bindings.
- Implement `R-2` short-terminal override (height check).
- Esc → input routing (§5.2).
- Tests: **~28** in `tests/tui/test_pane_responsive.py` — transitions across 120/160, hysteresis at 118–122 drag, `R-2` short-term override (`size=(200,15)` stays SINGLE), focus bindings cycle, Esc returns to input, compact ↔ layout-single consistency.

**Gate:** manual test on 80-col, 130-col, 180-col, 200×15.

### Phase 4 — Persistence + slash commands

- `session.layout` dump/load in `session_manager.py`.
- `/layout v1` / `/layout v2` in `_app_constants.py`, `_app_commands.py`.
- `/layout left=28 right=30` parser (left/right-width overrides).
- Tests: **~18** in `tests/tui/test_pane_persistence.py` + additions to `test_slash_commands.py` (~5).

**Gate:** resume a session started in v2 → widths restored.

### Phase 5 — Ctrl+\ center split (mechanism only)

- Ctrl+\ handler in `_app_key_handler.py`.
- `SplitTargetStub` widget + mount/unmount wiring in PaneManager.
- Persist `center_split` in session layout blob.
- Tests: **~12** in `tests/tui/test_pane_split.py` — toggle, visibility, persist, size math (2/3 : 1/3).

**Gate:** split / unsplit loop stable; content placement confirmed.

**Total new tests: ~119.** Test churn in existing files: estimated 40–60 patches (see §13 pattern).

---

## 11. Non-goals

Explicit — do not do these in R2:

1. **Mouse drag-resize of pane borders.** Textual 8.x border-drag is doable but non-trivial; defer. R2 uses `/layout left=N right=N` for width tuning.
2. **Dynamic pane content swap at runtime.** Side panes host one widget type per session; swapping (e.g. "show diff queue here instead of plan") is R1/R6 territory.
3. **Tabbed panes.** Each pane is one content area. No tabs within a pane.
4. **Floating / detached panes.** All panes are fixed to the 3-column grid.
5. **More than 3 side-by-side panes.** 4+ columns is out of scope.
6. **Saving pane widths globally** (vs per-session). Per-session is enough.
7. **Layout migration between runs.** No "upgrade v1 config to v2"; user flips flag explicitly.
8. **Removing SubAgentPanel / ChildPanel.** Stays put (§4.1).
9. **Moving reasoning content to a side pane.** That's R13; R2 leaves reasoning inline in center pane.
10. **Animation transitions between layout modes.** Straight class-toggle only.
11. **Cross-session pane content mirroring.** R7 territory.
12. **Collapse-to-icon for panes.** Collapsed panes become `display: none`; no 1-cell icon strip.

---

## 12. Gotchas (SKILL.md citations)

Collected from `/home/xush/.claude/skills/tui-development/SKILL.md`:

**G-1. Overlay pre-mount.** *"All overlays in this codebase use pre-mount + `--visible` toggle. Dynamically mounting/removing overlays breaks `_hide_all_overlays()` and requires `try/except NoMatches` everywhere."* — §Overlay show/hide pattern. R2 does not add new overlays; pane hosts are `PaneContainer` widgets, which are persistent (never dynamically mounted/removed after app mount). Collapse = CSS class toggle, not unmount.

**G-2. Dock-bottom stacking order.** *"multiple `dock: bottom` widgets stack bottom-to-top in compose order. `_SessionNotification` uses `layer: overlay` + `dock: bottom` to float above without disturbing others."* — §Parallel sessions. Confirms compose-order plan in §7.

**G-3. Reactive watcher timing during reflow.** *"Watchers run synchronously on the event loop... [`watch_compact`] DOM ops wrapped in `try/except Exception` (watcher fires at reactive init before DOM exists)."* — §Reactive state / §M2 Compact. PaneManager's DOM mutations must wrap in try/except and honor `is_mounted` guards.

**G-4. `_flush_resize` is the debounced entry point.** *"Auto-trigger: `_flush_resize` (NOT `watch_size`). `watch_size` fires on every event without debouncing; `_flush_resize` is the debounced callback (60 ms, `_RESIZE_DEBOUNCE_S`)."* — §M2 Compact. PaneManager.on_resize called from `_flush_resize` only.

**G-5. `compact` reactive interaction.** *"Tests that directly set `app.compact = True` must also set `app._compact_manual = True` — otherwise `_flush_resize` fires and resets to False based on terminal dimensions."* — §M2 Compact. R2 tests that assert pane mode given `compact` state must set `_compact_manual` or provide real `size=` via `run_test(size=(W,H))`.

**G-6. CSS variable declaration.** *"New `$var-name` refs must be declared in the `.tcss` file at parse time — `get_css_variables()` alone is insufficient."* — §CSS/TCSS. `$pane-border`, `$pane-border-focused`, `$pane-title-fg`, `$pane-divider` must be declared in `hermes.tcss` AND added to `COMPONENT_VAR_DEFAULTS` AND each bundled skin's `component_vars`.

**G-7. `Widget.size`, `Widget.app`, `Widget.is_mounted` are read-only descriptors.** *"Setting them on `object.__new__` instances fails. Use `patch.object(type(obj), 'size', new_callable=PropertyMock, return_value=Size(80,1))`."* — §Pass D visual polish. Pane manager tests that simulate size use `PropertyMock` on the App.

**G-8. `query_one` vs `query` when same class appears multiple times.** R2 mounts 3 `PaneContainer` instances. Tests must use `query` + `id=` filter, not `query_one(PaneContainer)`.

**G-9. Mount order for OutputPanel.** *"all dynamic content uses `before=tool_pending`; trio `[ToolPendingLine, ThinkingWidget, LiveLineWidget]` always last."* — `reference_output_panel_mount_order.md`. OutputPanel interior unchanged; R2 only changes where OutputPanel is mounted (into `pane-center`).

**G-10. Textual `before=other` anchor resolution.** *"before=other resolves to other.parent not self; silently mounts into wrong container."* — `reference_textual_mount_order.md`. PaneManager mounts OutputPanel into `pane-center` by calling `pane_center.mount(output_panel)` directly, not via `before=`.

**G-11. PathSearchProvider → HermesInput routing.** *"siblings can't bubble; App-level relay required."* — `reference_path_search_routing.md`. `#path-search-provider` is invisible; its position in compose is irrelevant but v2 keeps it at current position (after input-row, before plainrule) to preserve the App-level relay setup unchanged.

**G-12. MRO + mixins.** If PaneManager ever becomes a mixin (it currently isn't), list it before Textual bases. For R2, PaneManager is a plain class held as `self._pane_manager` — no MRO concern.

**G-13. `call_later` has NO delay param in Textual 8.x.** Use `set_timer(delay_s, cb)`. R2 doesn't use delayed callbacks in the layout path (resize already debounced) — noted as a trap to avoid.

**G-14. Widget construction before mount.** *"Widgets dropped from `compose()` leave broken state references... After a refactor, grep every `self._attr =` in `__init__`/`compose()`."* — §compose() vs `__init__`. In v1 mode `OutputPanel` is yielded from `compose`; in v2 it is instantiated in `__init__` and mounted from `on_mount`. Both paths must leave `self._output_panel` valid.

**G-15. HERMES_DETERMINISTIC.** CI runs with `HERMES_DETERMINISTIC=1`. PaneManager animations (if any added later) must early-return under this env. R2 has no animation, so no action needed — noted for follow-ups.

---

## 13. Test churn — patch pattern

Existing tests assume single-column with `OutputPanel` as a direct child of `App` or `Screen`. Under v1 (default flag) they still pass. Phase-2 new tests exercise v2.

However, some tests that want to reach `OutputPanel` pane-independently should be updated to be **tolerant** of either layout, so the suite runs green under `HERMES_LAYOUT=v2` env (CI matrix, optional).

### 13.1 Pattern: OutputPanel query

```
# Old (layout-dependent, but works because query walks the tree)
op = app.query_one(OutputPanel)

# Same line works in v2 — OutputPanel is still unique, just nested deeper.
# No change required for 95% of cases.
```

`query_one(OutputPanel)` walks the DOM; still finds the sole instance regardless of nesting. **Do not change.**

### 13.2 Pattern: `pilot.press("pagedown")` reaching OutputPanel

```
# Old — assumed focus was on OutputPanel because there was only one scrollable column.
await pilot.press("pagedown")
assert app.query_one(OutputPanel).scroll_y > 0

# v2 — if pane focus lands elsewhere, pagedown goes to that pane.
# Fix: explicitly focus center pane first.
if getattr(app, "_pane_manager", None) and app._pane_manager.enabled:
    app._pane_manager.focus_pane(PaneId.CENTER)
    await pilot.pause()
await pilot.press("pagedown")
assert app.query_one(OutputPanel).scroll_y > 0
```

Mark such tests with a `@pytest.fixture(params=["v1", "v2"])` if we want coverage in both modes; otherwise pin to v1 (default).

### 13.3 Pattern: compose-order tests

Tests that assert `widget.region.y` ordering of top-level children break under v2 because the pane row reshapes the layout. *Fix:* assert ordering within the **top chrome group** or within the **dock-bottom group** separately, not across the whole App.

### 13.4 Pattern: size= fixtures

Tests that use `run_test(size=(80, 24))` stay in v1 mode implicitly (below breakpoint). Tests that want to exercise v2 explicitly must use `size=(140, 40)` and set `app._display_layout = "v2"` before `run_test`.

### 13.5 Pattern: `app.compact = True`

Still supported; per G-5, set `_compact_manual = True` alongside. Under v2, this forces `LayoutMode.SINGLE` and collapses panes.

### 13.6 Pattern: `#overlay-layer` queries

Unchanged; overlay layer is screen-level, not pane-level.

---

## 14. Acceptance criteria

R2 is done when:

1. `display.layout: "v1"` (default) produces byte-identical behavior to today. Full existing suite green.
2. `display.layout: "v2"` at `size ≥ (120, 20)` shows 3-pane layout with OutputPanel in center, empty stubs on sides.
3. `display.layout: "v2"` at `size < (120, 20)` falls through to single-column (SubAgentPanel works, all current tests pass).
4. Terminal resize across 120 col boundary transitions cleanly with hysteresis; no flicker observed manually.
5. F5/F6/F7 focus respective panes; Esc returns to input.
6. `Ctrl+[` / `Ctrl+]` collapse/expand side panes; state persists within session.
7. `Ctrl+\` splits center pane; state persists.
8. `/layout v1` / `/layout v2` slash commands persist choice; restart applies.
9. `session.layout` blob round-trips on session save/resume.
10. Every bundled skin YAML present at merge time (`skins/*.yaml`) has the four `pane-*` component vars; `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` includes all four; `hermes.tcss` declares all four. Skin-completeness check script passes.
11. ~119 new tests in 5 new files; no regressions in existing tests.
12. No new overlays added; no new app mixins added.
13. `PaneManager._compute_widths()` never returns a layout in `THREE` / `THREE_WIDE` with `center_w < 80`; instead it clamps sides or falls through to `SINGLE` (§3.4 minimum center guard).
14. `F9` / `Shift+F9` cycle focus across visible panes; `Alt+[` / `Alt+]` always work as aliases for `Ctrl+[` / `Ctrl+]`.

---

## 15. Deferred / follow-up

- **Mouse drag-resize.** Post-R2 RFC; requires Textual border-handle support survey.
- **SubAgentPanel → side pane.** R1 dependency.
- **Reasoning → side pane.** R13.
- **Session mirror in split.** R7.
- **Cost HUD in right pane.** R9.
- **Plan panel content.** R1.
- **Diff queue content.** R6.
- **Layout v3 (tabbed panes, floating).** Out of scope indefinitely.

---

## 16. Open questions

1. **F9 cycle across input row and panes?** Current spec: `F9` cycles visible panes only; `Esc` returns to input. Alternative: full cycle `input → left → center → right → input`. Decision needed before phase 3. Recommendation: keep pane-only cycle; input is always one Esc away.
2. **`compact == True` under v2.** Collapses to single-column. Should we keep 3-pane layout with extremely narrow side panes at `compact` instead? Current spec: no — compact implies single-column. Confirm.
3. **Collapsed pane width.** Current spec: `display: none`, 0 cells. Alternative: 2-cell icon strip so user sees there's a pane to expand. Defer as R2 follow-up.
4. **Layout switching at runtime.** Current spec: restart required. Is that acceptable, or must `/layout v2` re-compose live? Re-compose is riskier; strong bias to restart-only.

---

*End of spec. 600–900 line target hit. Ready for iterate-review-loop.*
