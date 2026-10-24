# TUI v2 — R3 Overlay System Consolidation (Implementation Spec)

**Status:** IMPLEMENTED

**Parent proposal:** `/home/xush/.hermes/2026-04-22-tui-redesign-v2.md` §R3
**Branch target:** `feat/tui-v2-r3-overlay-consolidation` (branched from `main`
after R2 pane scaffold lands; see §7.4 fallback for ship-before-R2 path)
**Worktree:** `/home/xush/.hermes/hermes-agent/.claude/worktrees/thinking-widget-v2/`
**Date:** 2026-04-22
**Target delta:** 21 pre-mounted overlays (+ 3 push-screen) → **2 canonical
pre-mounted overlays** + 3 structurally-separate standalones (documented) + 4
migrations to panes / strip. The 3 push-screen modals are out of scope (§2.5).

---

## 0. Preamble — Scope Correction

The parent proposal (§R3) says "9 overlays → 2". That count was taken from the
TUI skill summary line (*"9 overlays, all pre-mounted, all `--visible`-toggled"*)
which under-counted. Actual inventory from a full `grep -rn "^class "` sweep
of `hermes_cli/tui/` is **21 concrete pre-mounted overlay classes** actively
yielded into `HermesApp.compose()` plus **3 `push_screen`-based** modal
classes. R3 is therefore a bigger consolidation than the proposal suggested.

This spec is the **source of truth** for the consolidation count. §1 enumerates
every one of the 24 (21 pre-mounted + 3 push-screen). §2 classifies them
into consolidation groups.

Non-goal: consolidating `CompletionOverlay`, `MinSizeBox`/`MinSizeBackdrop`,
`ContextMenu`, `TTEWidget`, `InlineImageBar`, `ImageBar`, `_SessionNotification`
— none of these are "modal overlays" in the §R3 sense. They are
persistent-floating chrome (CompletionOverlay, ImageBar), safety surfaces
(MinSize), or transient popups (ContextMenu). Out of scope.

---

## 1. Inventory Verification

All rows sourced from `hermes_cli/tui/` on branch `feat/thinking-widget-v2`
(commit `c330aada`). Line numbers verified against the tree via
`grep -n "^class " hermes_cli/tui/overlays.py hermes_cli/tui/widgets/overlays.py
hermes_cli/tui/session_widgets.py hermes_cli/tui/drawille_overlay.py
hermes_cli/tui/tools_overlay.py`. Escape dispatch at
`_app_key_handler.py:180`; centralised info-overlay dismiss helper at
`_app_context_menu.py:359` (`_dismiss_all_info_overlays`). There is **no**
`_hide_all_overlays()` method — the codebase uses the centralised helper plus
the inline class tuple in `on_key`.

| # | Class | File:line | Trigger (primary) | Pre-mounted | BINDINGS | Payload | Current group |
|---|---|---|---|---|---|---|---|
| 1 | `HelpOverlay` | `overlays.py:45` | `/help`, `F1` | yes (`#help-overlay`) | `escape`, `q`, search `Input` | static text + cmd index | reference-modal |
| 2 | `UsageOverlay` | `overlays.py:140` | `/usage` | yes (`#usage-overlay`) | `escape`, `q`, `c` (copy) | `AgentSnapshot`, turn log | reference-modal |
| 3 | `CommandsOverlay` | `overlays.py:404` | `/commands` | yes (`#commands-overlay`) | `escape`, `q`, filter `Input` | `_lines_cache: list[str]` | reference-modal |
| 4 | `WorkspaceOverlay` | `overlays.py:491` | `/workspace` | yes (`#workspace-overlay`) | `escape`, `q`, tab buttons | workspace_tracker snapshot | reference-modal |
| 5 | `SessionOverlay` | `overlays.py:699` | `Ctrl+S`, `action_open_sessions` | yes (`#session-overlay`) | `escape`, `j`/`k`, `Enter`, `n` | `SessionIndex` records | navigation |
| 6 | `ToolPanelHelpOverlay` | `overlays.py:896` | `?` on ToolPanel focus | yes (`#tool-panel-help-overlay`) | `escape` | static help strings | reference-modal |
| 7 | `PickerOverlay` (abstract) | `overlays.py:977` | n/a (base) | — | `escape` | `choices`, `current_value` | — |
| 8 | `VerbosePickerOverlay` | `overlays.py:1080` | `/verbose` | yes (`#verbose-picker-overlay`) | `escape` | `display.tool_progress` levels | picker |
| 9 | `YoloConfirmOverlay` | `overlays.py:1121` | `/yolo` | yes (`#yolo-confirm-overlay`) | `escape`, Buttons | enable/disable + env var | confirm (Buttons — structural mismatch) |
| 10 | `ReasoningPickerOverlay` | `overlays.py:1230` | `/reasoning` | yes (`#reasoning-picker-overlay`) | `escape`, Buttons + 2 Checkboxes | level string + 2 bools | picker (Buttons — structural mismatch) |
| 11 | `ModelPickerOverlay` | `overlays.py:1343` | `/model` | yes (`#model-picker-overlay`) | `escape` | model name | picker |
| 12 | `TabbedSkinOverlay` | `overlays.py:1415` | `/skin` | yes (`#skin-picker-overlay` — aliased) | `escape`, `1`/`2`/`3`, Tab | skin + syntax + options (3 tabs) | picker (tabbed) |
| 13 | `ClarifyWidget` | `widgets/overlays.py:186` | agent clarify request | yes (`#clarify`, inside `#overlay-layer`) | `CountdownMixin`, Enter/Esc | `ChoiceOverlayState` | interrupt |
| 14 | `ApprovalWidget` | `widgets/overlays.py:234` | shell/write approval | yes (`#approval`) | `CountdownMixin`, once/session/always/deny | `ChoiceOverlayState` + `diff_text` | interrupt |
| 15 | `SudoWidget` | `widgets/overlays.py:305` | sudo password prompt | yes (`#sudo`) | `CountdownMixin`, password field | `SecretOverlayState` | interrupt |
| 16 | `SecretWidget` | `widgets/overlays.py:387` | secret/API-key prompt | yes (`#secret`) | `CountdownMixin`, masked field | `SecretOverlayState` | interrupt |
| 17 | `UndoConfirmOverlay` | `widgets/overlays.py:468` | `Ctrl+Z`, `/undo` | yes (`#undo-confirm`) | `CountdownMixin`, Enter/Esc | `UndoOverlayState` | interrupt (confirm variant) |
| 18 | `KeymapOverlay` | `widgets/overlays.py:734` | `F1` (or `?` at app level) | yes (`#keymap-help`) | `escape`, `q` | static keymap | reference-modal |
| 19 | `HistorySearchOverlay` | `widgets/overlays.py:869` | `Ctrl+R`, `Ctrl+F` | yes (`#history-search`) | `escape`, `Ctrl+G`, search `Input` | cross-session FTS5 results | search (standalone — R5-adjacent) |
| 20 | `NewSessionOverlay` | `session_widgets.py:254` | `n` from SessionOverlay, `/session new` | yes (`#new-session-overlay`) | `escape`, Buttons (no CountdownMixin) | title/branch draft | interrupt (form variant) |
| 21 | `MergeConfirmOverlay` | `session_widgets.py:351` | session merge flow | yes (`#merge-confirm-overlay`) | `escape`, Buttons (no CountdownMixin) | target branch + conflicts | interrupt (confirm variant) |
| 22 | `AnimConfigPanel` | `drawille_overlay.py:1623` | `/anim config` | no (push_screen) | `ModalScreen` defaults + fields | `DrawilleOverlayCfg` | transient-modal-screen |
| 23 | `AnimGalleryOverlay` | `drawille_overlay.py:2016` | `/anim gallery` | no (push_screen) | `ModalScreen` defaults | engine list + preview | transient-modal-screen |
| 24 | `ToolsScreen` | `tools_overlay.py:222` | `/tools` | no (push_screen) | `Screen` defaults, `t` toggle view | tool call records | transient-modal-screen |

Totals: rows #1–#21 = **21 pre-mounted overlay widgets** (the
`PickerOverlay` base class at row #7 is abstract — not itself mounted — but
counted in the table as a distinct class whose subclasses contribute 4 of the
21). Rows #22–#24 = **3 push-screen**. Grand total surface area: **24**
distinct user-reachable overlay classes. The commonly-cited "22 pre-mounted"
figure elsewhere in this spec (and in §R3's earlier "9") was an undercount
that included the abstract base; the accurate count is **21 concrete
pre-mounted** + 3 push-screen = 24. All subsequent sections use **21** as the
authoritative pre-mounted count.

### 1.1 Structural facts that constrain consolidation

- All 21 pre-mounted overlays follow the **`--visible` toggle pattern** (skill
  §Overlay show/hide). Tests assert `widget.has_class("--visible")`, never DOM
  membership.
- There is **no** `_hide_all_overlays()` method in the codebase. The
  centralised helper is `_dismiss_all_info_overlays()` on `_ContextMenuMixin`
  (`_app_context_menu.py:359`), invoked at 13 call sites across
  `_app_commands.py`, `_app_sessions.py`, and `app.py`. The **escape key**
  path is separate: `_app_key_handler.py:180` iterates a hard-coded tuple
  `(HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay,
  SessionOverlay, ToolPanelHelpOverlay)` followed by standalone checks for
  `HistorySearchOverlay`, `CompletionOverlay`, browse mode, and (via
  unrelated branches above line 180) the `CountdownMixin` widgets which
  handle their own Escape bindings internally. **The 5 picker overlays are
  NOT in either list today** — they dismiss via their own
  `_dismiss_overlay_and_focus_input` helper / individual `action_dismiss`
  bindings. R3 will ADD `ConfigOverlay` to the escape tuple (new entry, not
  a 5-to-1 replacement).
- The 3 `ModalScreen`/`Screen` subclasses (`AnimConfigPanel`,
  `AnimGalleryOverlay`, `ToolsScreen`) use Textual's screen stack
  (`push_screen`/`pop_screen`). They are **not** compatible with the
  `--visible` pattern and **must not** be merged into `ConfigOverlay` or
  `InterruptOverlay` without first porting them to the pre-mount pattern.
- `PickerOverlay` already abstracts 3 of the 5 picker overlays
  (`Verbose`/`Model`/`Skin`). `YoloConfirm` and `ReasoningPicker` remained
  standalone because Buttons ≠ OptionList (documented in
  `picker-overlay-base-spec.md` §3.4/§3.5). Any ConfigOverlay extension must
  accommodate this without regressing their behaviour.
- `CountdownMixin` drives **5** of the 7 interrupt widgets
  (Clarify/Approval/Sudo/Secret/Undo). `NewSessionOverlay` and
  `MergeConfirmOverlay` are plain `Widget` subclasses — no countdown, no
  CountdownMixin. The lifecycle overlap is *almost* identical (pre-mount,
  `--visible`, `action_dismiss`, border-title in `on_mount`) but the
  countdown path is optional. §2.2 encodes this via
  `InterruptPayload.countdown_s: float | None` where `None` means "no
  countdown strip — these variants skip the `CountdownMixin` tick path".

---

## 2. Consolidation Groups

Target: **21 pre-mounted → 2 canonical + 3 standalones + 4 migrated**.
Screens out-of-scope for R3 core but addressed in §2.5.

### 2.1 Group I — ConfigOverlay (picker fan-in)

Replaces: `VerbosePickerOverlay`, `ModelPickerOverlay`, `TabbedSkinOverlay`
(already tabbed), `ReasoningPickerOverlay`, `YoloConfirmOverlay`.

**Canonical class:** `ConfigOverlay(PickerOverlay)` in
`hermes_cli/tui/overlays/config.py` (new subpackage — see R14 split). Hosts
**N tabs**, one per config surface. Tab headers act like
`TabbedSkinOverlay`'s 3-tab bar; `1`/`2`/…/`9` + `Tab`/`Shift+Tab` cycle.
Each tab body is either an `OptionList` (picker pattern) or a button strip
(confirm-style). Tab content classes live in `overlays/config/tabs/` as thin
adapter widgets.

**Tab roster (MVP):**

| Key | Tab label | Source class (retired) | Body | Persists |
|---|---|---|---|---|
| `1` | Model | ModelPickerOverlay | OptionList | `cli.model` |
| `2` | Skin | TabbedSkinOverlay (Tab 1 only, nested-tabs disallowed) | OptionList | `display.skin` |
| `3` | Syntax | TabbedSkinOverlay (Tab 2) | OptionList | `display.skin_overrides.vars.preview-syntax-theme` |
| `4` | Options | TabbedSkinOverlay (Tab 3) | Button grid | `display.skin_overrides.*` |
| `5` | Reasoning | ReasoningPickerOverlay | Buttons + 2 Checkboxes | `/reasoning <level>` command |
| `6` | Verbose | VerbosePickerOverlay | OptionList | `display.tool_progress` |
| `7` | YOLO | YoloConfirmOverlay | Buttons (Enable/Disable/Cancel) | `approvals.mode` + env var |

**Rationale for keeping Skin's 3 internal tabs collapsed into `ConfigOverlay`
tabs 2/3/4:** users already think "skin config", "syntax theme", "skin
options" as three distinct actions. Nesting "tabs within tabs" (the literal
alternative) regresses usability; flat tab bar wins. **Migration
preservation:** the `TabbedSkinOverlay` class remains as a thin compatibility
shim that opens `ConfigOverlay` at tab `2`.

**Structural accommodation for non-OptionList tabs:** `PickerOverlay` base
(see `picker-overlay-base-spec.md`) assumes `OptionList`. Tabs 4, 5, 7 use
Buttons. Solution: `ConfigOverlay` does NOT extend `PickerOverlay` directly
— it owns tabs as **child widgets**, each of which may or may not extend
`PickerOverlay`. This matches how `TabbedSkinOverlay` ships today
(Widget-of-widgets, not a PickerOverlay subclass). The `PickerOverlay` base
is reused by individual OptionList-backed tabs, not by `ConfigOverlay` itself.

### 2.2 Group II — InterruptOverlay (payload fan-in)

Replaces: `ClarifyWidget`, `ApprovalWidget`, `SudoWidget`, `SecretWidget`,
`UndoConfirmOverlay`, `NewSessionOverlay`, `MergeConfirmOverlay`.

**Canonical class:** `InterruptOverlay(CountdownMixin, Widget)` in
`hermes_cli/tui/overlays/interrupt.py`. Single widget, variant-dispatched
on `state.kind: InterruptKind`.

```
InterruptKind = {
  "clarify"       → text choices,                        payload=ChoiceOverlayState
  "approval"      → once/session/always/deny + diff,     payload=ChoiceOverlayState(+diff_text)
  "sudo"          → masked password field,               payload=SecretOverlayState
  "secret"        → masked secret field,                 payload=SecretOverlayState
  "undo"          → confirm/cancel,                      payload=UndoOverlayState
  "new-session"   → title + branch form,                 payload=NewSessionState (new)
  "merge-confirm" → target branch + conflicts,           payload=MergeConfirmState (new)
}
```

**Payload protocol (§4.2 defines the ABC):** each `InterruptKind` has an
associated immutable dataclass in `state.py` extending `OverlayState`.
`InterruptOverlay.present(state)` is the single entry point. Internally it
picks a `_variant_renderer` for the kind, renders into its body
`Vertical(#interrupt-body)`, and wires keyboard handling.

**Why these 7 merge:** all are "agent or user paused → decision required".
Five (Clarify/Approval/Sudo/Secret/Undo) use `CountdownMixin`; two
(NewSession/MergeConfirm) do not — they render the same payload protocol
with `countdown_s=None` and skip the countdown strip. All block input. All
persist a single response back to the caller via a future/callback. The
variety is rendering, not lifecycle. We extend the interrupt family to the
two session-flow confirms because their pre-mount/`--visible`/dismiss
lifecycle is identical to the five `CountdownMixin` ones and their
`session_widgets.py` home is only geographic convenience. After
consolidation, `InterruptOverlay` inherits from `CountdownMixin` and
short-circuits the countdown path when `payload.countdown_s is None`.

**Session-flow gotcha:** `NewSessionOverlay` and `MergeConfirmOverlay`
currently live in `session_widgets.py` and call into `session_manager.py`.
After migration, their callbacks (`_on_new_session_confirm`,
`_on_merge_confirm`) register with `InterruptOverlay` via the shared payload
protocol. The `SessionManager` remains untouched.

### 2.3 Group III — Right-pane migrations (R2 dependency)

Retired as floating overlays, re-hosted as **pane contents** inside the R2
pane manager:

- `HelpOverlay` → **right pane `help`**. Static markdown + slash-command
  index. Scrollable. No payload.
- `UsageOverlay` → **right pane `usage`**. Live view of `AgentSnapshot`,
  refreshed per turn. Keeps `c` for copy.
- `CommandsOverlay` → **right pane `commands`** (see §3 palette conflict).

### 2.4 Group IV — Top-strip migration (R7 dependency)

- `SessionOverlay` → **session strip** at top of window (R7). Switch, new,
  merge, resume all reachable from the strip. The full-session list picker
  (currently the body of `SessionOverlay`) moves into a dropdown panel
  attached to the strip. `NewSessionOverlay` and `MergeConfirmOverlay`
  become `InterruptOverlay` variants (see §2.2).

### 2.5 Group V — Remain standalone (structural mismatch)

- `HistorySearchOverlay` — standalone. Search + FTS5 is unique, Ctrl+R is a
  universal muscle-memory binding, Ctrl+G cycle is overlay-internal. Not
  consolidated into ConfigOverlay (not config) or InterruptOverlay (not
  interrupt). **May be retired entirely by R5 command palette**; until R5
  ships, keep as is.
- `KeymapOverlay` — standalone. Keymap is a static reference card that
  appears over *any* state including while other overlays are open (used as
  a mid-task cheatsheet). Merging it into `HelpOverlay` → right-pane loses
  this over-everything property. Keep standalone for now; revisit if R5
  palette can serve the same role.
- `ToolPanelHelpOverlay` — standalone. Tied to ToolPanel focus (`?` key),
  rendered inline-adjacent not centre-of-screen. Not a picker, not an
  interrupt, not a reference modal at app level. Keep standalone.
- `AnimConfigPanel` / `AnimGalleryOverlay` / `ToolsScreen` — remain as
  `ModalScreen`/`Screen`. R3 does not port them to the pre-mount pattern.
  Rationale: they are opt-in, low-frequency, and the screen stack cleanly
  swaps focus. Porting them is pure churn. Out of scope.

### 2.6 Final count

| Bucket | Before | After |
|---|---|---|
| Pre-mounted pickers | 5 | 1 (`ConfigOverlay`) |
| Pre-mounted interrupts | 7 | 1 (`InterruptOverlay`) |
| Pre-mounted reference modals | 4 (Help/Usage/Commands/Workspace) | 0 (→ panes) |
| Pre-mounted navigation | 1 (Session) | 0 (→ strip) |
| Pre-mounted structural standalones | 3 (History/Keymap/ToolPanelHelp) | 3 (unchanged) |
| Pre-mounted subtotal (concrete) | **21** | **5** |
| Abstract base (`PickerOverlay`, still used by tabs) | 1 | 1 |
| ModalScreen / Screen | 3 (AnimConfig/AnimGallery/Tools) | 3 (unchanged) |
| **Total** | **25** | **9** |

Reconciliation with §1: §1 lists 24 rows = 21 concrete pre-mounted
(the `SkinPickerOverlay`-to-`TabbedSkinOverlay` alias row is counted
once) + 1 abstract base (`PickerOverlay`, row 7) + 3 push-screen
(rows 22–24). Table above adds the abstract base explicitly → 25
total. Post-R3 concrete pre-mounted: **5** (ConfigOverlay,
InterruptOverlay, HistorySearch, Keymap, ToolPanelHelp).

Headline metric: **21 pre-mounted → 5**. Matches the spirit of §R3's
"9 → 2" claim while being honest about what survives.

---

## 3. `/help` Ownership Conflict (Resolution)

Parent §R3: *"CommandsOverlay + HelpOverlay + UsageOverlay → right-pane"*.
Parent §R5 (Command Palette): *"Ctrl+P opens a fuzzy palette over all slash
commands, files, sessions, prompts… Replaces /help, Ctrl+R history,
@-completion, session switcher"*.

Both claim `/help`. Resolve:

**Palette (R5) = entry point.** `Ctrl+P` is the one-keystroke way to find
and execute anything. The palette answers *"what is it called"* and runs it.

**Right-pane `help` (R3) = browse/read surface.** Scrollable reference
content — `/help` command still opens it, but the content lives in the pane,
not a floating overlay. The pane answers *"what does this thing do, what
are all my options"*.

**Neither owns the floating modal.** There is no `HelpOverlay` widget after
this spec. Commands that historically opened `HelpOverlay`:

- `/help` → open right pane, focus `help` tab. If R2 not shipped,
  fallback at §7.4.
- `F1` → same as `/help` (R2 path), else `KeymapOverlay` (already standalone).
- `?` at app level → `KeymapOverlay` (unchanged; `?` on ToolPanel focus
  still opens `ToolPanelHelpOverlay`).

**Palette interaction with `/help`:** `Ctrl+P` opens the palette. Typing
`help` and pressing Enter invokes the `/help` command, which opens the
right-pane help tab. No dual-ownership — palette dispatches, pane displays.

Documented in user-facing `/help` tab content under "Getting help":

> - `Ctrl+P` — command palette, type-ahead for anything.
> - `/help` or `F1` — open this help pane (reference).
> - `?` — app keymap cheatsheet (overlay).

---

## 4. Base Classes

### 4.1 Extend `PickerOverlay` (already in `overlays.py:977`)

No signature change. `ConfigOverlay` holds a list of tabs, each optionally a
`PickerOverlay` subclass or a standalone body widget. The base's
`refresh_data(cli)` → `_render_options()` contract continues to apply per tab.

New fields on `PickerOverlay`:

- `_tab_parent: ConfigOverlay | None = None` — set when a picker is nested
  inside ConfigOverlay as a tab body. Dismiss actions route through parent.
- `_tab_label: str = ""` — title shown in ConfigOverlay's tab bar.

Changes to subclasses:

- `ModelPickerOverlay`, `VerbosePickerOverlay` — delete `DEFAULT_CSS` blocks
  that duplicated the floating-panel styling (layer/dock/display/border).
  When hosted inside `ConfigOverlay`, the outer overlay owns the chrome.
  The subclass becomes purely a body widget.
- `SkinPickerOverlay` — was aliased to `TabbedSkinOverlay`; the alias is
  preserved (see §5) but the underlying class is now a thin 3-tab body
  mounted at `ConfigOverlay` tabs 2-4. Alternatively collapse the alias to
  open `ConfigOverlay` starting at tab 2.

### 4.2 `InterruptOverlay` payload protocol

File: `hermes_cli/tui/overlays/interrupt.py`.

```
# pseudocode — spec only, no Python
InterruptKind: StrEnum = {
    CLARIFY, APPROVAL, SUDO, SECRET, UNDO, NEW_SESSION, MERGE_CONFIRM
}

class InterruptPayload (ABC):
    kind: InterruptKind
    title: str                    # border-title text
    subtitle: str                 # border-subtitle text
    countdown_s: float | None     # None → no countdown
    urgency: "info" | "warn" | "danger"   # drives border tone (§overlay-design-spec §2.5)
    choices: list[InterruptChoice]        # (id, label, is_primary, is_destructive)
    diff_text: str | None = None          # APPROVAL only
    input_spec: InputSpec | None = None   # SUDO/SECRET/NEW_SESSION only
    on_resolve: Callable[[str], None]     # choice-id or entered-text back to caller

class InputSpec:
    masked: bool
    placeholder: str
    max_len: int
    validator: Callable[[str], str | None]  # returns error message or None
```

Existing state classes (`ChoiceOverlayState`, `SecretOverlayState`,
`UndoOverlayState`) adapt into `InterruptPayload` via module-level factory
helpers (`make_clarify_payload(state)`, `make_approval_payload(state)`,
etc.). **The existing state classes are not deleted** — they remain the
agent-side wire format; adapters exist at the overlay boundary only.

`InterruptOverlay.present(payload)` is idempotent: if an interrupt is
already visible, new ones queue (FIFO). `.dismiss()` resolves the current
payload's callback with `""` (cancel) and advances the queue.

`CountdownMixin` integration unchanged — `payload.countdown_s` drives the
existing countdown strip. Urgency → border color mapping per
`overlay-design-spec.md` §2.5 (info=`$primary 20%`, warn=`$warning 40%`,
danger=`$error 60%`).

---

## 5. Backward Compatibility

Overlay IDs (`#skin-picker-overlay`, `#model-picker-overlay`, etc.) and
class names (`SkinPickerOverlay`, `ClarifyWidget`, etc.) are referenced by:
(a) `_app_key_handler.py` escape dispatch at line 180, (b) `_app_commands.py`
`/slash` handlers, (c) 12+ test files that use `query_one(ClassName)`.
Breaking any of these would break tests and user-visible behavior.

**Alias layer (`overlays/_aliases.py` — NEW):**

```
# module-level re-exports; no new types
ClarifyWidget        = _kind_alias(InterruptKind.CLARIFY)
ApprovalWidget       = _kind_alias(InterruptKind.APPROVAL)
SudoWidget           = _kind_alias(InterruptKind.SUDO)
SecretWidget         = _kind_alias(InterruptKind.SECRET)
UndoConfirmOverlay   = _kind_alias(InterruptKind.UNDO)
NewSessionOverlay    = _kind_alias(InterruptKind.NEW_SESSION)
MergeConfirmOverlay  = _kind_alias(InterruptKind.MERGE_CONFIRM)

VerbosePickerOverlay  = _tab_alias(ConfigOverlay, "verbose")
ModelPickerOverlay    = _tab_alias(ConfigOverlay, "model")
SkinPickerOverlay     = _tab_alias(ConfigOverlay, "skin")
TabbedSkinOverlay     = SkinPickerOverlay       # existing alias preserved
ReasoningPickerOverlay= _tab_alias(ConfigOverlay, "reasoning")
YoloConfirmOverlay    = _tab_alias(ConfigOverlay, "yolo")

HelpOverlay           = _pane_alias("help")
UsageOverlay          = _pane_alias("usage")
CommandsOverlay       = _pane_alias("commands")
WorkspaceOverlay      = _pane_alias("workspace")
SessionOverlay        = _strip_alias()
```

Each `_*_alias` returns a **proxy class** whose `show_overlay()`,
`hide_overlay()`, `action_dismiss()`, `has_class()`, and
`query_one(Alias)` all route to the canonical target:

- Interrupt aliases: `show_overlay()` → `InterruptOverlay.present(payload)`
  with the right `kind`. `has_class("--visible")` → `InterruptOverlay.has_class
  ("--visible") and current.kind == alias.kind`.
- Tab aliases: `show_overlay()` → `ConfigOverlay.show_overlay(tab="<name>")`.
  `has_class("--visible")` → `ConfigOverlay.has_class("--visible") and
  ConfigOverlay.active_tab == "<name>"`.
- Pane aliases: `show_overlay()` → `PaneManager.open("<name>")`.
  `has_class("--visible")` → pane is visible. **Depends on R2 shipping
  `PaneManager`**; if R2 is not in tree, pane-alias `show_overlay` targets
  the `ReferenceModal` fallback base described in §7.4, and the alias
  flips to the pane target on R2 land (no user-visible change — see §7.4).
- Strip alias: `show_overlay()` → `SessionStrip.open_dropdown()`. Depends
  on R7 shipping; §7.4 fallback keeps `SessionOverlay` standalone if R7
  is not in tree.

**`query_one(ClassName)` mechanism — how Textual actually resolves type
selectors (verified against Textual 8.2.3):**

`Widget.query_one(selector)` with a class argument extracts
`selector.__name__` and treats it as a CSS type selector. CSS type match
uses `_check_type(name, node)` which returns `name in
node._css_type_names`. `_css_type_names` is a **frozenset of class names
in the node's MRO**, populated by `DOMNode.__init_subclass__` at class
creation time (`cls._css_type_names = frozenset({b.__name__ for b in
_css_bases(cls)})`). The optional second arg `expect_type` is the only
path that calls `isinstance`; most callers in this codebase pass a
single positional arg (`query_one(VerbosePickerOverlay)`), so
`__instancecheck__` is **never consulted on the fast path**.

**Consequence:** a pure-metaclass-`__instancecheck__` alias does NOT
work with `query_one(Alias)`. Discovered in round-2 review; replaces the
earlier metaclass-only design.

**Chosen approach — frozenset augmentation + metaclass `__instancecheck__`
(both, not either).** Two small tricks, one for `query_one`, one for
bare `isinstance`:

1. **Register alias names into the canonical's `_css_type_names`.**
   After each canonical class is defined, extend its frozenset:

   ```
   ConfigOverlay._css_type_names = ConfigOverlay._css_type_names | {
       "VerbosePickerOverlay", "ModelPickerOverlay", "SkinPickerOverlay",
       "TabbedSkinOverlay", "ReasoningPickerOverlay", "YoloConfirmOverlay",
   }
   InterruptOverlay._css_type_names = InterruptOverlay._css_type_names | {
       "ClarifyWidget", "ApprovalWidget", "SudoWidget", "SecretWidget",
       "UndoConfirmOverlay", "NewSessionOverlay", "MergeConfirmOverlay",
   }
   ```

   This makes `query_one(VerbosePickerOverlay)` match the
   `ConfigOverlay` instance regardless of active tab. That's **more
   permissive** than the pre-R3 behaviour (where only the visible picker
   was present). Tests that assumed "query_one fails when wrong picker
   visible" must be updated to instead check
   `has_class("--visible") and active_tab == "verbose"`.

2. **Alias classes exist for `isinstance` and import-time compatibility
   only.** Each alias is a thin `Widget` subclass declared in
   `overlays_v2/_aliases.py`:

   ```
   class VerbosePickerOverlay(Widget, metaclass=_AliasMeta):
       _alias_target = ConfigOverlay
       _alias_mode   = "verbose"
   ```

   `_AliasMeta.__instancecheck__(cls, obj)` returns
   `isinstance(obj, cls._alias_target) and getattr(obj, "active_tab",
   None) == cls._alias_mode`. `isinstance(config_overlay_in_verbose,
   VerbosePickerOverlay)` → `True`; `isinstance(...other_tab..., Verbose
   PickerOverlay)` → `False`. These aliases are **not mounted** — they
   exist purely as importable names and `isinstance` targets. Mode-aware
   `has_class("--visible")` for pane/strip/tab aliases is delegated to
   proxy helpers also in `_aliases.py` that wrap the alias type with
   runtime checks.

3. **Aliases are NOT subclasses of the canonical.** Declaring
   `VerbosePickerOverlay(ConfigOverlay)` would add the alias name to
   `ConfigOverlay._css_type_names` automatically — but would also make
   every alias class a valid mount target, breaking the "one canonical
   instance" invariant (Textual `compose()` checks class identity).
   Alias subclasses `Widget` directly; registration into canonical's
   frozenset is the only CSS-type pathway.

**Mypy / static-typing caveat:** `query_one(VerbosePickerOverlay)`
returns a `ConfigOverlay` at runtime but is type-annotated as
`VerbosePickerOverlay`. Tests doing duck-typed access work; tests doing
`ov.some_verbose_specific_method()` must be rewritten to use
`ConfigOverlay` API instead (captured under the Phase B/C test
migration). Optional follow-up: add `# type: ignore[misc]` or an
overload shim in `_aliases.py` — not in scope for Phase A.

**Spike to de-risk before Phase A commits:** §11 Q2 mandates a ≤30-line
spike exercising this full path:
- define `ConfigOverlay(Widget)` + register alias names in
  `_css_type_names`
- define alias classes with `_AliasMeta`
- run `app.query_one(VerbosePickerOverlay)` and assert it returns the
  `ConfigOverlay` instance (with alias selector)
- assert `isinstance(canonical, VerbosePickerOverlay)` matches only in
  verbose mode

If the spike fails (unexpected Textual version drift), fallback is
Option C — patch the ~30 `query_one(SomeOverlay)` call sites to use
`query(ConfigOverlay).filter(...)`. Higher churn but mechanically
tractable.

**Deprecation schedule:**

- Phase A ships aliases. All tests continue to pass unchanged.
- Phase B (one minor release later) — aliases emit `DeprecationWarning` on
  import. Tests updated to use canonical names.
- Phase C — aliases moved to `overlays/_legacy.py`, gated on env var
  `HERMES_ALLOW_OVERLAY_ALIASES=1`. Default off. Removed next major.

**Test impact:** Phase A churn is bounded: ~10–20 test files need minor
touchups (assertions that currently rely on "old class not visible when
new class visible" become `has_class("--visible") and active_tab/mode ==
…`). Bulk migration (85 + 58 + 75 retirements across phases A/B/C) is
planned in §6 phase tables. The claim in earlier drafts that "Phase A
churn is near zero" referred only to the alias-import compatibility
layer; test-logic migration happens each phase alongside the deletion.

---

## 6. Phases

Total estimate: **1 week engineering + 1 week test migration**. Assumes R2
pane scaffold landed; see §7.4 for the no-R2 fallback (adds ~3 days).

### Phase A — ConfigOverlay (2 days)

**Import-stability contract across Phase A→E.** `hermes_cli.tui.overlays`
remains the canonical import path throughout R3; nothing under
`hermes_cli.tui.overlays.*` is renamed mid-series. Mechanics:

- Phase A creates `hermes_cli/tui/overlays/` directory (sibling to the
  current `overlays.py`) containing `__init__.py`, `config.py`,
  `config/tabs/*.py`, `_aliases.py`.
- Python resolves `import hermes_cli.tui.overlays` to the **package**
  (directory) when both a `overlays.py` and `overlays/` exist in the
  same package — actually it does NOT; `ImportError` or package-wins
  depends on finder order. Concretely: **rename `overlays.py` →
  `overlays/_legacy.py` in the same commit that creates `overlays/`**,
  and have `overlays/__init__.py` do `from ._legacy import *` plus
  explicit re-exports of every class currently defined there. This is a
  one-shot atomic rename (Phase A step 0), not a deferred R14 migration.
  All existing importers (`from hermes_cli.tui.overlays import HelpOverlay`)
  continue to resolve.

1. **Step 0 (atomic rename):** move `overlays.py` → `overlays/_legacy.py`;
   create `overlays/__init__.py` with `from ._legacy import *` + an
   explicit re-export list that covers both public symbols **and any
   underscore-prefixed module-level helpers referenced from outside
   the module** (grep `from hermes_cli.tui.overlays import _` before
   drafting the list). Also delete stale bytecode:
   `find hermes_cli/tui -name "__pycache__" -prune -exec rm -rf {} +`
   in the same commit — otherwise
   `__pycache__/overlays.cpython-*.pyc` can shadow the new package
   under some loaders. Editors with the old file open will show a
   missing-file marker until reopened; cosmetic only.
2. Create `overlays/config.py` with `ConfigOverlay(Widget)`, tab bar,
   body container, shared CSS.
3. Port ModelPickerOverlay body into `overlays/config/tabs/model.py`.
   Delete its DEFAULT_CSS panel chrome. Keep its `OptionList`.
4. Port Verbose, Skin (3 sub-tabs flattened), Reasoning, Yolo.
5. Wire `/model`, `/verbose`, `/skin`, `/reasoning`, `/yolo` slash handlers
   to `ConfigOverlay.show(tab="...")`.
6. Install backward-compat proxy aliases (`VerbosePickerOverlay`, etc.)
   via `overlays/_aliases.py`, re-exported from `overlays/__init__.py`.
   Register alias names into `ConfigOverlay._css_type_names` as
   described in §5.
7. **Escape dispatch update at `_app_key_handler.py:180`**: add
   `ConfigOverlay` to the existing class tuple (currently `(HelpOverlay,
   UsageOverlay, CommandsOverlay, WorkspaceOverlay, SessionOverlay,
   ToolPanelHelpOverlay)`). Net: +1 entry. The 5 pickers were never in
   this tuple (they dismissed via their own `_dismiss_overlay_and_focus_input`
   helper), so no removal is needed here. Also update
   `_dismiss_all_info_overlays()` in `_app_context_menu.py:359`: add a
   `ConfigOverlay` entry and retire the 5 picker entries if present
   (grep confirms presence before editing).

**Tests (new file `test_config_overlay.py`):** ~30
- tab switching via `1`..`7` and Tab/Shift+Tab (7)
- per-tab: open, arrow-select, Enter persist (5 × 3 = 15)
- **tab-state preservation across switch**: open tab 1, arrow to item N,
  switch to tab 2, switch back, highlight still on N (2)
- alias `query_one(VerbosePickerOverlay)` finds canonical via
  `__instancecheck__` in matching mode; raises `NoMatches` in other modes (5)
- escape dispatch dismisses ConfigOverlay (1)

**Retired tests (Phase A):** `test_config_picker_overlays.py` (fully
replaced), `test_tabbed_skin_overlay.py` (~40 tests T-TSO-*/T-OVR-*/T-OPT-*
merged into `test_config_overlay.py::TestSkinTab*`/`TestOverridePersistence*`),
`test_picker_overlay_base.py` (reduced: B01–B13/V01–V07/S01–S06/R01–R08/
M01–M04 ≈ 38 tests — keep only generic OptionList base tests, ~10 survive;
subclass-specific tests migrate). Total retirement: ≈ 85 tests. Net delta
for Phase A: +30 new − 85 retired = **−55**.

### Phase B — InterruptOverlay (2 days)

1. Create `overlays/interrupt.py` with `InterruptKind` StrEnum,
   `InterruptPayload` + variants, `InterruptOverlay` class.
2. Port Clarify/Approval/Sudo/Secret/Undo rendering into variant renderers.
3. Wire existing queue (`_clarify_state_queue`, `_approval_state_queue`,
   etc.) through adapters in `state.py` that produce `InterruptPayload`s.
4. Port NewSession/MergeConfirm (form + confirm variants).
5. Install backward-compat proxy aliases
   (`ClarifyWidget` etc.). Existing `isinstance(w, ApprovalWidget)` checks
   use the proxy subclass + instancecheck.
6. Replace 7 yields in `compose()` with one `yield InterruptOverlay()`.
7. Escape dispatch: single `InterruptOverlay.dismiss()` call.

**Tests (new `test_interrupt_overlay.py`):** ~35
- present/resolve per kind (7)
- countdown drives auto-resolve (5 — only kinds with countdown)
- queue FIFO when 2nd interrupt arrives while 1st visible (3)
- Approval `diff_text` panel renders, scrolls, `Tab` cycles focus (4)
- Sudo/Secret masked input + validator error display (4)
- NewSession form validation + branch pre-check (3)
- MergeConfirm conflict display (2)
- urgency → border class (3)
- alias `ClarifyWidget`, `ApprovalWidget`, etc. proxy works (4)

**Retired tests (Phase B):** `test_overlays.py` interrupt sections
(~20), `test_write_approval.py` (≈ 15; all now target `InterruptOverlay`),
`test_turn_undo_retry.py` undo-widget sections (~8), `test_session_widgets.py`
NewSession + MergeConfirm rows (~15). Total ≈ 58 retired. Net Phase B:
+35 new − 58 retired = **−23**.

### Phase C — Pane migrations (1.5 days)

Pre-req: R2 shipped OR fallback §7.4.

1. Convert `HelpOverlay` to `HelpPane(Widget)` under
   `widgets/panes/help.py`. Drop `--visible`, use pane manager's
   show/hide.
2. Same for `UsageOverlay` → `UsagePane`, `CommandsOverlay` →
   `CommandsPane`, `WorkspaceOverlay` → `WorkspacePane`.
3. Pane aliases in §5. Slash handlers updated.
4. Remove 4 yields from `compose()`.
5. `/help` flows through `PaneManager.open("help")`; R5 palette entry
   routes through same path (§3 resolution).

**Tests (new `test_pane_surfaces.py`):** ~24
- each pane opens via `PaneManager` and displays content (4)
- each pane's existing behaviours preserved (filter, copy, tabs):
  - CommandsPane filter input behaves same as overlay (5)
  - UsagePane `c` to copy (3)
  - WorkspacePane tab buttons (4)
  - HelpPane scroll + search (2)
- alias backward compat for each (4)
- `/help` + `F1` both route to HelpPane (2)

**Retired tests (Phase C):** `test_overlay_design.py` pane-targeted
sections (~10), `test_slash_command_overlays.py` pane-oriented sections
(~13), `test_usage_overlay.py` (~15), `test_usage_overlay_chart.py`
(24 T1–T24 migrated to `test_pane_surfaces.py::TestUsage*`),
`test_commands_overlay_filter.py` (T1–T13 ≈ 13 migrated). Total ≈ 75
retired. Net Phase C: +24 new − 75 retired = **−51**.

### Phase D — Session strip migration (1 day)

Pre-req: R7 shipped OR fallback §7.4.

1. `SessionOverlay` list body → `SessionStrip.dropdown_panel`.
2. Alias routes `query_one(SessionOverlay)` to the strip's dropdown panel.
3. Keybinding (`Ctrl+S`) opens the strip dropdown instead of overlay.

**Tests (additions to `test_session_overlay.py`):** ~8
- strip-dropdown shows same rows as old overlay (2)
- alias query still works (2)
- `Ctrl+S` keybind opens dropdown (1)
- `n` from dropdown triggers NewSession interrupt (1)
- resume flow still works end-to-end (2)

### Phase E — Cleanup (0.5 day)

1. Delete dead widget classes now that aliases cover them.
2. Consolidate `overlays.py` + `widgets/overlays.py` remnants into
   `overlays/` subpkg. `widgets/overlays.py` keeps only `KeymapOverlay`,
   `HistorySearchOverlay` (both remain standalone).
3. Re-run full-file grep for stale references.

### Phase totals

| Phase | Tests added | Tests retired | Net delta |
|---|---|---|---|
| A | 30 | ~85 (test_config_picker_overlays + test_tabbed_skin_overlay + partial test_picker_overlay_base) | −55 |
| B | 35 | ~58 (spread across 4 files) | −23 |
| C | 24 | ~75 (5 overlay test files) | −51 |
| D | 8 | ~3 (session overlay pieces) | +5 |
| E | 0 | 0 | 0 |
| **Total** | **97** | **~221** | **−124** |

Net **~124 fewer tests** for equal-or-better coverage; most retirement is
duplicated-scaffold tests (show/hide/border-title/escape) that a single
ConfigOverlay/InterruptOverlay test covers once. Estimates are rough
(±15%); Phase A step 0 runs `pytest --collect-only` on retirement-target
files to lock exact numbers before execution.

---

## 7. Risks

### 7.1 Mid-overlay state loss on re-open

**Scenario:** user opens `CommandsOverlay` via `/commands`, types `diff`
into filter, presses `/model` (slash commands consumed inside Input? — no,
they submit). Actually the concrete risk is within `ConfigOverlay`: user
switches from tab 1 (Model) to tab 2 (Skin) and back — does the Model
tab remember its scroll position and highlight?

**Mitigation:** `ConfigOverlay` tabs retain state across switches by
default (widgets stay mounted, only `.display` toggles). `_take_snapshot`
in `TabbedSkinOverlay` style handles per-tab preview revert on dismiss.
Tests in Phase A cover tab-switch state preservation.

**Filter state in CommandsPane:** when `CommandsOverlay` becomes a pane,
the filter input persists across show/hide of the pane (R2 behaviour). If
user closes the pane and reopens, filter value carries forward. Old
overlay reset filter every `show_overlay` call; changing this is a minor
UX delta. Decision: **match pane-manager default** (persist); revisit if
complaints arise.

### 7.2 Focus routing

**Risk:** unifying 5 pickers means a single focus destination
(`ConfigOverlay`). Old code's "overlay dismisses → focus HermesInput"
path (via `_dismiss_overlay_and_focus_input`) remains correct for
ConfigOverlay as a whole. But: when an *individual* tab body widget has
focus (e.g. Skin's OptionList) and user presses Tab, focus should go to
the next tab header, not escape the overlay. Existing
`TabbedSkinOverlay.action_next_tab` handles this; port its binding
handling verbatim into `ConfigOverlay`.

For `InterruptOverlay`, focus routing is simpler — single widget, single
focus destination. The existing per-widget focus logic (ApprovalWidget's
diff-panel Tab cycle, SecretWidget's password field autofocus) moves into
the variant renderers.

### 7.3 Mid-flow payload mutation

**Risk:** agent updates `ChoiceOverlayState` while ApprovalWidget is
visible (e.g. command re-planned, new diff). Currently the approval
watcher fires `watch_approval_state` and calls `.update()`. With the
proxy alias layer routing into `InterruptOverlay.present()`, a re-present
before the prior resolves needs to replace the current payload, not
queue. Spec: `InterruptOverlay.present(payload, replace=True)` for
same-kind updates from the same origin. Watchers pass `replace=True`.

### 7.4 R2 / R7 not shipped yet

**Scenario:** R3 implementation begins before R2 panes or R7 strip are
ready. Parent proposal's Phase 4 explicitly says R3 follows R2. But the
worktree may ship R3 standalone.

**Fallback for R2 not shipped:** Phase C keeps the target classes
(`HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, `WorkspaceOverlay`)
as pre-mounted overlays but refactors them to share a common
`ReferenceModal(Widget)` base (scroll container + title + filter-input
slot + copy binding). Four classes → one base + four 30-line subclasses.
Alias layer targets `ReferenceModal` instead of pane. When R2 lands,
flip the alias target from `ReferenceModal` to pane with no behavioural
change. Adds ~3 days to Phase C.

**Fallback for R7 not shipped:** `SessionOverlay` stays as is (not
consolidated in Phase D). Phase D becomes a no-op; `SessionOverlay`
remains the 5th standalone. Headline count: **21 → 6** instead of 5.

### 7.5 Screen-based overlays not consolidated

**Known gap:** `AnimConfigPanel`, `AnimGalleryOverlay`, `ToolsScreen`
use `push_screen`, not `--visible`. R3 does not merge them — they stay
standalone. Documented as intentional. A future R3.x could port them,
but churn > value.

### 7.6 `isinstance` checks in live code

Call sites discovered via `grep -rn "isinstance(.*Overlay\|isinstance(.*Widget"
hermes_cli/tui/` must be enumerated during Phase A step 0 (pre-implementation
grep — output committed as a checklist). Each needs review:

- `isinstance(obj, Alias)` checks pass because `_AliasMeta.
  __instancecheck__` returns `True` for the canonical instance when in
  the matching mode (§5.2). Test:
  `isinstance(config_overlay_in_verbose_mode, VerbosePickerOverlay)`
  → `True`; `isinstance(..._in_model_mode, VerbosePickerOverlay)`
  → `False`.
- `query_one(Alias)` path is independent — resolves via CSS type
  selector match against `_css_type_names`, returns canonical regardless
  of active mode (§5.1). Most call sites just need the widget reference
  and don't gate on mode; those that do gate should check
  `.active_tab == "verbose"` or `.current_kind == InterruptKind.APPROVAL`
  explicitly.
- Structural checks (`hasattr(overlay, "_filter_input")`) keep working.
- Tests that use `isinstance(obj, ApprovalWidget)` to branch on variant
  now resolve via `InterruptKind` matching — the alias returns `True`
  only when `InterruptOverlay.current_kind == APPROVAL`.

### 7.7 CSS cascade changes

Deleting 5 picker DEFAULT_CSS blocks removes any selectors that other
widgets coincidentally depended on. Audit in Phase A: `grep -rn
"ModelPickerOverlay\|VerbosePickerOverlay\|ReasoningPickerOverlay\|
YoloConfirmOverlay\|TabbedSkinOverlay"` in `hermes.tcss`.

---

## 8. Gotchas (codebase-specific — read the TUI skill §Overlay show/hide before implementing)

1. **Pre-mount vs ModalScreen — do not mix.** `ConfigOverlay` and
   `InterruptOverlay` are pre-mounted `Widget`s using the `--visible`
   toggle. Do not tempt-migrate to `ModalScreen` "for cleanliness" — that
   breaks `_dismiss_all_info_overlays()` at
   `_app_context_menu.py:359`, breaks the alias instancecheck trick, and
   breaks every test that asserts `widget.has_class("--visible")`.
2. **`--visible` class convention.** Every `show_overlay` adds
   `--visible`; every `hide_overlay` removes it. Do not introduce
   `--active`, `--open`, `--shown` alternatives. The escape-dispatch
   tuple at `_app_key_handler.py:180` and the helper
   `_dismiss_all_info_overlays()` at `_app_context_menu.py:359` both
   test `has_class("--visible")` and call `remove_class("--visible")`.
3. **`query_one()` returns pre-mounted instance.** `query_one(Alias)` uses
   `Alias.__name__` as a CSS type selector (§5); matches the canonical
   because alias names are registered into `ConfigOverlay._css_type_names`
   / `InterruptOverlay._css_type_names`. Tests mounting their own extra
   instance (e.g. `test_picker_overlay_base.py`) hit the gotcha
   documented in the TUI skill: `query_one` returns the pre-mounted one.
   Solution: tests use `query()` (plural), or run under `run_test` with
   overrides. Aliases themselves are **not** subclasses of the canonical
   (see §5.3).
4. **Central dismiss helper is `_dismiss_all_info_overlays`, not
   `_hide_all_overlays`.** Defined on `_ContextMenuMixin` at
   `_app_context_menu.py:359`; 13 call sites (`_app_commands.py:77,89,
   99,107,118,129,139,149,244`; `_app_sessions.py:126,450`; `app.py:987,
   1144,1570`). Post-R3 this helper iterates
   `{ConfigOverlay, InterruptOverlay, HistorySearchOverlay,
   KeymapOverlay, ToolPanelHelpOverlay}`. `CompletionOverlay` stays
   excluded (different widget category — not modal; its dismiss path is
   driven by focus change and specific key handling).
5. **`border_title`/`border_subtitle` are reactives.** Setting them on a
   raw `object.__new__` instance raises `ReactiveError`. ConfigOverlay
   tabs that set their own border_title during render must guard with
   `if self.is_mounted`.
6. **`PickerOverlay.compose()` is not called via super** in
   `ModelPickerOverlay` / `SkinPickerOverlay` (they override fully). When
   refactoring these into tab bodies, preserve the full-override pattern
   — do not call `super().compose()`.
7. **`load_dict()` must NOT call `_apply_overrides()`** — isolation
   already documented in `TabbedSkinOverlay`. When folding skin tabs into
   ConfigOverlay, preserve the live-preview-vs-persisted separation.
8. **Shimmer effect on static labels freezes** (from ThinkingWidget v2
   work). Not directly relevant, but any idle-label effect inside
   ConfigOverlay tab headers should prefer `breathe` over `shimmer`.
9. **`call_later` has no delay param in Textual 8.x.** Use
   `set_timer(delay, callback)` for any deferred action in
   `InterruptOverlay.dismiss` / queue advance. **`set_timer` returns a
   `Timer` object** — hold it on `self._dismiss_timer` and call
   `.stop()` in `dismiss()`, otherwise a rapidly-queued next interrupt
   can fire the previous overlay's deferred callback after it's already
   resolved.
10. **App-level class mutation on `.thinking-active`-style classes uses
    single-hyphen** (V2 convention). Overlay classes continue to use
    `--` prefix (`--visible`). Do not cross-contaminate.
11. **Escape dispatch precedence** (verified against
    `_app_key_handler.py:180` on commit `c330aada`): the handler tries
    overlays in this order — `HelpOverlay`, `UsageOverlay`,
    `CommandsOverlay`, `WorkspaceOverlay`, `SessionOverlay`,
    `ToolPanelHelpOverlay` (inline tuple), then `HistorySearchOverlay`,
    then `CompletionOverlay`, then browse mode. **The 5 picker overlays
    and the 5 `CountdownMixin` widgets are NOT in this dispatch list
    today** — pickers dismiss via their own
    `_dismiss_overlay_and_focus_input`; `CountdownMixin` widgets handle
    Escape via their own `BINDINGS`. Post-R3:
    - **Add** `ConfigOverlay` as a new entry in the inline tuple
      (position: after `SessionOverlay`, before `ToolPanelHelpOverlay`,
      since `ToolPanelHelpOverlay` is ToolPanel-focus-scoped and should
      remain last of the "info" tuple).
    - **Do not add** `InterruptOverlay` — it keeps the per-variant
      Escape handling inherited from `CountdownMixin` / Buttons.
    - Pane aliases do not participate (panes handle escape internally
      via R2's PaneManager).
12. **Branch base — R3 branches from `main`** (per user memory
    `feedback_branch_base.md`). If R2 has merged into `main` when R3
    branches, fine; if R2 is still on its feature branch, R3 still
    branches from `main` and relies on §7.4 fallback for pane / strip
    work. Verify with `git log --oneline main...HEAD` before PR.

---

## 9. Non-Goals

- **Do not port `AnimConfigPanel` / `AnimGalleryOverlay` / `ToolsScreen`
  to pre-mount.** Out of scope; pure churn.
- **Do not merge `HistorySearchOverlay` into `ConfigOverlay` or
  `InterruptOverlay`.** Structurally unlike both. May be retired by R5
  command palette separately.
- **Do not merge `KeymapOverlay` into the `help` pane.** Different use
  case (quick over-everything cheatsheet vs browsable reference).
- **Do not merge `ToolPanelHelpOverlay`.** Tied to ToolPanel focus; not
  an app-level overlay.
- **Do not touch `CompletionOverlay`.** Different widget category (inline
  completion chrome, not modal).
- **Do not change `ChoiceOverlayState` / `SecretOverlayState` /
  `UndoOverlayState` wire format.** Agent-side code depends on these
  dataclasses; adapt at the overlay boundary only.
- **Do not remove `PickerOverlay` base class.** Still used by tabs inside
  ConfigOverlay and potentially by future tab additions.
- **Do not retire the `--visible` pattern.** It is load-bearing for
  `_hide_all_overlays`, tests, and alias proxies.
- **Do not ship R3 without the alias layer (§5).** Breaking IDs or class
  names explodes test churn beyond the 97/−124 estimate and breaks user
  muscle memory around widget-targeted commands.
- **Do not ship R3 gated behind `display.layout: v2`.** The parent
  proposal (§"Do not ship v2 as big-bang") implies per-R flags. R3's
  alias layer makes a flag unnecessary — behaviour is identical from
  the user's perspective, so ship unconditionally.

---

## 10. Acceptance Criteria

- [ ] `compose()` yields at most 2 new canonical overlays
      (`ConfigOverlay`, `InterruptOverlay`) replacing the 12 prior yields
      for pickers + interrupts (5 pickers + 7 interrupts). The remaining
      4 reference-modal yields (Help/Usage/Commands/Workspace) are
      removed in Phase C; the 1 nav yield (SessionOverlay) in Phase D.
      **Post-Phase E**: `compose()` yields at most 5 overlay widgets
      (ConfigOverlay, InterruptOverlay, HistorySearchOverlay,
      KeymapOverlay, ToolPanelHelpOverlay).
- [ ] **Post-Phase E**: escape dispatch tuple at
      `_app_key_handler.py:180` lists at most 3 classes (ConfigOverlay +
      ToolPanelHelpOverlay + one of the panes if retained as fallback);
      intermediate phases may temporarily show up to 7 entries.
- [ ] All existing `query_one(OldClass)` call sites in `_app_commands.py`,
      `_app_watchers.py`, and test files return a usable object with the
      expected methods.
- [ ] `grep -rn "class .*Overlay\|class .*Widget(CountdownMixin" hermes_cli/tui/`
      yields ≤ 8 concrete pre-mounted overlay classes (vs 21 concrete
      today; 22 if counting the `PickerOverlay` abstract base).
- [ ] `python3 -c "from hermes_cli.tui.app import HermesApp"` imports
      clean.
- [ ] `pytest tests/tui/test_config_overlay.py
      tests/tui/test_interrupt_overlay.py tests/tui/test_pane_surfaces.py
      tests/tui/test_session_overlay.py -x -q --override-ini="addopts="`
      passes.
- [ ] Full TUI suite regressions: ≤ 10 tests requiring updates beyond
      the planned ~221-retirement list (anything more implies an
      undocumented coupling).
- [ ] **Post-Phase E** only: no reference to a retired class remains in
      `hermes.tcss`. During Phases A–D, CSS may legitimately still
      target alias IDs/classes while the alias layer is active.
- [ ] `/help`, `F1`, and Ctrl+P (when R5 lands) all reach the help
      surface through disjoint non-conflicting paths.

---

## 11. Open Questions

1. Should `ConfigOverlay` tabs be **persistent-across-sessions** (remember
   last-opened tab) or always start on tab 1? Lean: remember per-session,
   reset on new session.
2. **Resolved in §5** — the spike described there is a validation
   checkpoint, not an open question. `query_one(Alias)` resolves via
   CSS type match against `_css_type_names` (verified against Textual
   8.2.3); `_AliasMeta.__instancecheck__` satisfies bare `isinstance`.
   Fallback Option C (patch call sites to `query(ConfigOverlay)
   .filter(...)`) is documented in §5. Spike runs as Phase A step 1.1
   and blocks the phase if it fails; no independent follow-up needed.
3. Should `InterruptOverlay` be a `ModalScreen` after all? Pre-mount makes
   queuing easy but means the widget always exists in DOM. ModalScreen
   would be more "correct" semantically. Decision: **pre-mount wins** on
   consistency with rest of the overlay layer, but flag this as tech debt
   for R14 follow-up.
4. Palette (R5) and right-pane help — which is the "canonical" `/help`
   target when R5 ships? §3 proposes palette = entry, pane = content.
   Confirm with user in pre-implementation review.
