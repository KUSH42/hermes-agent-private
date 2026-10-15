# TUI — Help & Keymap Overlay Wiring Reconciliation

**Status:** IMPLEMENTED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** TUI-WIRE-9, TUI-WIRE-10
**Test file:** `tests/tui/test_help_keymap_wiring.py`
**Estimated tests:** 13

---

## Summary

Two unrelated overlay classes — `KeymapOverlay`
(`hermes_cli/tui/widgets/overlays.py:378`) and `HelpOverlay`
(`hermes_cli/tui/overlays/reference.py:146`) — currently sit behind the same
user intent (“general help”) but are reached through different paths: F1
toggles `KeymapOverlay` (`app.py:2216-2226` → `action_show_help` →
`query_one(KeymapOverlay)`), while the `/help` slash command opens
`HelpOverlay` (`services/commands.py:132-138`). A third overlay,
`ToolPanelHelpOverlay` (`overlays/_legacy.py:575`), is pre-mounted at screen
level (`app.py:918-919`) and bound to F1 from within the focused ToolPanel
(`tool_panel/_core.py:214` — `Binding("f1", "show_help", "Help", show=False)`
→ `tool_panel/_actions.py:637-650`); contrary to
the originating audit note, it is **not** dead — it is triggered when a
ToolPanel has focus and F1 reaches the panel-level binding before the
global one. The collision that matters is therefore: pressing F1 with the
global app focus opens `KeymapOverlay` (keyboard shortcuts), while typing
`/help` opens `HelpOverlay` (richer command reference), and no path exposes
the ToolPanel-specific reference from a discoverable, dedicated key.

This spec resolves both wires by (1) promoting `HelpOverlay` to canonical
“general help”, rebinding F1 and the `/help` slash command to it, and
exposing `KeymapOverlay` as a sub-view reachable from inside `HelpOverlay`
(TUI-WIRE-9); and (2) replacing the ToolPanel’s F1 binding with `question_mark`
(`?`) so the ToolPanel-scoped help has its own ergonomic, panel-local key
distinct from the app-global F1, and reassigning the existing
`show_context_menu` action to a different ToolPanel key (TUI-WIRE-10).

---

## TUI-WIRE-9 — Canonical general-help overlay

### Problem

Two overlays answer the same user intent through different doors.

`app.py:2216-2226`:

```python
def action_show_help(self) -> None:
    """Toggle the keyboard-shortcut reference overlay."""
    try:
        overlay = self.query_one(KeymapOverlay)
        if overlay.has_class("--visible"):
            overlay.dismiss_overlay()
        else:
            overlay.show()
    except NoMatches:
        pass
```

`services/commands.py:132-138`:

```python
if stripped == "/help":
    app.ctx.dismiss_all_info_overlays()
    try:
        app.query_one(HelpOverlay).show_overlay()
    except NoMatches:
        pass
    return True
```

`app.py:304` binds F1 to `show_help`; `app.py:909-910` pre-mounts both
`KeymapOverlay(id="keymap-help")` and `HelpOverlay(id="help-overlay")` at
the screen.

The two overlays display unrelated content (keyboard shortcuts vs
slash-command reference) but the user has no way to know that without
opening both. The intent “show me how to use this thing” is currently split
across two surfaces with no cross-link.

### Fix

Promote `HelpOverlay` to canonical general help. F1 and `/help` both open
it. `KeymapOverlay` becomes a sub-view reachable from inside `HelpOverlay`
via a `K` keybinding; it is no longer triggered directly by F1.

1. **`hermes_cli/tui/app.py:2216-2226`** — rewrite `action_show_help` to
   toggle `HelpOverlay`, not `KeymapOverlay`:

   ```python
   def action_show_help(self) -> None:
       """Toggle the canonical help overlay (HelpOverlay)."""
       try:
           overlay = self.query_one(HelpOverlay)
           if overlay.has_class("--visible"):
               overlay.dismiss_overlay()
           else:
               # No dismiss_all_info_overlays() call — see pass-3 MED-1:
               # the --visible guard above ensures HelpOverlay is closed at
               # this point; HelpOverlay is in the floating-panel dismissal
               # set (step 4), so calling dismiss_all_info_overlays() here
               # would dismiss-then-reshow racily. The has_class guard is
               # the only correct gate.
               overlay.show_overlay()
       except NoMatches:  # il-ex-1-exempt: best-effort DOM query
           pass
   ```

2. **`hermes_cli/tui/overlays/reference.py:178-183`** — add a `ctrl+k`
   binding on `HelpOverlay` that opens `KeymapOverlay`, plus an explicit
   `f1` dismiss binding so HelpOverlay closes itself rather than relying
   on global F1 fall-through (which is unreliable while `#help-search`
   Input holds focus):

   ```python
   BINDINGS = [
       Binding("escape", "dismiss", priority=True),
       Binding("f1", "dismiss", priority=True),
       # priority=False: when #help-search Input has focus, q inserts normally.
       # When the overlay itself has focus, q fires dismiss.
       Binding("q", "dismiss", priority=False),
       # ctrl+k chosen (not "k", not "f2"/"f3"):
       #   - "k" collides with #help-search Input printable capture at
       #     priority=False; the user would inadvertently insert "k" into
       #     the filter every time they wanted Keymap.
       #   - "f2" is taken by global show_usage (app.py:305).
       #   - "f3" is taken by global show_commands (app.py:306).
       #   ctrl+k is a non-printable chord, free across the global and
       #   overlay BINDING maps, and the "k" mnemonic still surfaces.
       #   priority=True so it fires even while the Input holds focus.
       Binding("ctrl+k", "show_keymap", "Keymap", priority=True),
   ]
   ```

   Add `action_show_keymap` method on `HelpOverlay` (insert after
   `action_dismiss` at `overlays/reference.py:249-251`):

   ```python
   def action_show_keymap(self) -> None:
       """Open KeymapOverlay as a sub-view; dismiss self first."""
       from hermes_cli.tui.widgets.overlays import KeymapOverlay
       self.dismiss_overlay()
       try:
           self.app.query_one(KeymapOverlay).show_overlay()
       except NoMatches:  # il-ex-1-exempt: best-effort DOM query
           pass
   ```

   `KeymapOverlay.show_overlay()` exists at `widgets/overlays.py:470` as
   the canonical alias to the legacy `show()`; both spec call sites use
   `show_overlay()` for contract consistency (LOW-1 pass-2 resolution).

   Update the overlay title to advertise the sub-view. The exact site is
   `HelpOverlay._modal_title` at `overlays/reference.py:150` (currently
   `_modal_title = "Commands"`); change to a single canonical string:

   ```python
   _modal_title = "Commands  ·  [Ctrl+K] Keymap"
   ```

   The Esc hint is redundant (every modal in this app dismisses on Esc) and
   is omitted to keep one canonical title string used by both the rendered
   border title and the discovery test.

3. **`hermes_cli/tui/services/commands.py:132-138`** — add a "already
   visible" guard so a second `/help` typed while `HelpOverlay` is still
   visible (but unfocused, because the slash arrived through the
   composer) is a no-op instead of `dismiss_all_info_overlays() →
   reopen`, which loses the user's current filter state (MED-3 pass-2):

   ```python
   if stripped == "/help":
       try:
           overlay = app.query_one(HelpOverlay)
           if overlay.has_class("--visible"):
               return True  # already open; preserve filter state
       except NoMatches:  # il-ex-1-exempt: best-effort DOM query
           pass
       app.ctx.dismiss_all_info_overlays()
       try:
           app.query_one(HelpOverlay).show_overlay()
       except NoMatches:  # il-ex-1-exempt: best-effort DOM query
           pass
       return True
   ```

5. **`hermes_cli/tui/widgets/overlays.py:328-374`** — refresh BOTH
   `KeymapOverlay` section maps (wide `_KM_SECTIONS_WIDE` at lines
   328-342 and narrow `_KM_SECTIONS_NARROW` at lines 369-374) so the
   rendered rows match the post-spec bindings. The wide map is the
   default for ≥80 cols (most-seen rendering), and its line 341
   `("Context menu  ·  Help",       "?", "F1")` row is doubly stale
   (`?` is now ToolPanel help and `F1` opens app-global HelpOverlay,
   not panel-scoped help). The narrow map at line 372-373 shows the
   same drift split across two rows. (HIGH-1 pass-3.)

   **5a. Wide layout — `_KM_SECTIONS_WIDE`** (`widgets/overlays.py:328-342`).
   Replace the existing Tool Panel section. The "Tool Panel" title
   string with its `[dim](press ? for full menu)[/dim]` suffix is
   preserved verbatim; only the row tuples below it change. Drop the
   combined `("Context menu  ·  Help", "?", "F1")` line; substitute two
   distinct rows so each binding is independently grep-able:

   ```python
   ("Tool Panel  [dim](press ? for full menu)[/dim]", [
       ("Toggle collapse",             "Enter"),
       ("Scroll body  ·  top / end",   "j", "k", "J", "K", "<", ">"),
       ("Rerun tool",                  "r"),
       ("Copy: plain / +color / HTML", "c", "C", "H"),
       ("Copy: input / invocation",    "Y", "I"),
       ("Copy: stderr / paths / URLs", "e", "p", "u"),
       ("Copy: full path",             "P"),
       ("Density cycle ↓ / ↑",        "D", "Shift+D"),
       ("Render kind / revert",        "t", "T"),
       ("Edit cmd / args",             "E", "a"),
       ("Tail follow",                 "f"),
       ("Dismiss error banner",        "x"),
       ("Panel help",                  "?"),
       ("Context menu",                "Ctrl+Space"),
   ]),
   ```

   And inside `_KM_SECTIONS_WIDE`'s literal `"Overlays & Modes"`
   section at `widgets/overlays.py:312-319` (NOT the later "Pane
   Layout" section), append:

   ```python
   ("Help",                            "F1"),
   ("Keymap",                          "Ctrl+K"),
   ```

   **5b. Narrow layout — `_KM_SECTIONS_NARROW`**
   (`widgets/overlays.py:369-374`). Replace the existing Tool Panel
   section:

   ```python
   ("Tool Panel", [
       ("Toggle collapse",   "Enter"),
       ("Copy / Rerun",      "c", "r"),
       ("Panel help",        "?"),
       ("Context menu",      "Ctrl+Space"),
   ]),
   ```

   And in the "Overlays & Modes" section (`widgets/overlays.py:364-368`),
   add the keymap card cross-link rows immediately after the existing
   "Workspace" row:

   ```python
   ("Help",              "F1"),
   ("Keymap",            "Ctrl+K"),
   ```

4. **`hermes_cli/tui/app.py:2322-2339`** — extend `_dismiss_floating_panels`
   to also dismiss `HelpOverlay`. Since HelpOverlay is now canonical
   general help, it must be treated as a stacking peer of KeymapOverlay
   and HistorySearchOverlay (agent-triggered overlays should not compete
   with it for screen space). Insert a third try/except block immediately
   after the existing `KeymapOverlay` block (after line 2339):

   ```python
   try:
       ho = self.query_one(HelpOverlay)
       if ho.has_class("--visible"):
           ho.dismiss_overlay()
   except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
       pass
   ```

   Add `HelpOverlay` to the imports at the top of `app.py` if not already
   imported (verify with `grep -n "^from hermes_cli.tui.overlays" app.py`).
   The `dismiss_all_info_overlays()` helper at
   `services/context_menu.py:423-449` already covers `HelpOverlay` and
   is unchanged.

   Also audit any direct `query_one(KeymapOverlay)` call sites; they
   remain valid (KeymapOverlay is still mounted and dismissable) but no
   longer open via F1. No code change there, only confirm none assumes
   F1 ownership.

5. **Do NOT** delete or rename `KeymapOverlay`. It remains a real,
   user-reachable surface — just reached via `K` from inside `HelpOverlay`
   (and still dismissable by Esc/F1/q via its own BINDINGS at
   `widgets/overlays.py:401-405`). The `f1`-as-dismiss inside KeymapOverlay
   BINDINGS stays, so once it is open the user’s F1 still closes it.

### Behavior table

| User action | Focus state | Before | After |
|---|---|---|---|
| F1 | App (no panel focus) | KeymapOverlay opens | HelpOverlay opens |
| F1 | KeymapOverlay focused | KeymapOverlay dismisses | KeymapOverlay dismisses (unchanged — its own `f1` binding) |
| F1 | HelpOverlay focused (Input has focus) | (Input does not capture F1; passes to global → toggles KeymapOverlay) | HelpOverlay dismisses (new explicit `Binding("f1", "dismiss", priority=True)` on HelpOverlay) |
| `/help` typed | Any | HelpOverlay opens | HelpOverlay opens (unchanged) |
| `/help` typed | HelpOverlay focused (Input owns keys) | (degenerate — Input intercepts `/`) | (degenerate — out of scope; user must Esc first) |
| `/help` typed | HelpOverlay visible but unfocused (composer focus) | `dismiss_all_info_overlays()` then re-show; filter cleared | no-op; filter preserved (MED-3 guard) |
| `Ctrl+K` inside HelpOverlay | HelpOverlay focused | (no binding) | HelpOverlay closes, KeymapOverlay opens |
| Esc inside KeymapOverlay | KeymapOverlay focused | dismisses | dismisses (unchanged) |
| `F2` globally | App, HelpOverlay closed | Usage overlay opens | Usage overlay opens (unchanged — F2 remains bound to `show_usage` at app.py:305) |
| `F1` while interrupt / config / other modal is open | Other modal focused | (no binding on those modals) | HelpOverlay stacks on top of the existing modal (Textual modal stack supports nesting; both can be dismissed independently with Esc/F1). Chosen over "F1 no-op inside other modals" because (a) the user's intent ("show help") is the same regardless of context, (b) modal nesting is already the documented pattern for KeymapOverlay over HistorySearchOverlay, and (c) introducing per-modal F1 no-op bindings adds 4+ binding sites that would silently rot. (MED-2 pass-2 resolution) |

### Tests (8)

- `test_help_canonical_overlay` — call `app.action_show_help()` from a
  mounted app stub; assert `HelpOverlay` has `--visible` and
  `KeymapOverlay` does not.
- `test_help_canonical_overlay_second_press_dismisses` — call
  `action_show_help` twice; assert `HelpOverlay` is dismissed on second
  call.
- `test_slash_help_opens_help_overlay` — feed `/help` through the slash
  dispatcher in `services/commands.py`; assert `HelpOverlay.show_overlay`
  was invoked (mock) and `KeymapOverlay.show` was not.
- `test_keymap_reachable_from_help` — instantiate `HelpOverlay`, invoke
  `action_show_keymap`; assert `HelpOverlay` dismissed and
  `KeymapOverlay.show_overlay` invoked. Also scan `HelpOverlay.BINDINGS`
  and assert a `Binding("ctrl+k", "show_keymap", ...)` is present (not
  `"k"`, not `"f2"`, not `"f3"`) and that `Binding("f1", "dismiss", ...)`
  is present with `priority=True`.
- `test_help_overlay_advertises_keymap_in_title` — assert
  `HelpOverlay._modal_title` equals `"Commands  ·  [Ctrl+K] Keymap"`
  (exact string match against the single canonical title) so the
  sub-view is discoverable from the rendered title bar.
- `test_double_slash_help_preserves_filter` — open `HelpOverlay` via
  `/help`, populate its `#help-search` Input value with `"foo"`, feed a
  second `/help` through the slash dispatcher; assert
  `dismiss_all_info_overlays` was NOT invoked and the Input value is
  still `"foo"` (MED-3 guard pass-2).
- `test_dismiss_floating_panels_dismisses_help_overlay` — instantiate a
  mounted-app stub with `HelpOverlay --visible`, call
  `app._dismiss_floating_panels()`, assert `HelpOverlay` no longer has
  `--visible` (MED-1 pass-2).
- `test_keymap_overlay_rows_reflect_new_bindings` — import BOTH
  `_KM_SECTIONS_WIDE` and `_KM_SECTIONS_NARROW` from
  `widgets/overlays.py` and assert against each independently
  (parametrise over the two maps). For each map:
  (a) `("Panel help", "?")` is present in the Tool Panel section;
  (b) `("Context menu", "Ctrl+Space")` is present in the Tool Panel section;
  (c) `("Help", "F1")` is present in the upper "Overlays & Modes" /
      equivalent section;
  (d) `("Keymap", "Ctrl+K")` is present in the same section as (c);
  (e) NO tuple in the map contains both `"?"` and `"F1"` as adjacent
      hotkeys (regression-pins the dropped doubly-stale wide row
      `("Context menu  ·  Help", "?", "F1")`);
  (f) the stale standalone `("Context menu", "?")` narrow row is absent.
  (HIGH-1 pass-3, HIGH-2 pass-2.)

---

## TUI-WIRE-10 — ToolPanel help binding

### Problem

`tool_panel/_core.py:214` binds `f1` → `show_help`, which opens
`ToolPanelHelpOverlay` (`tool_panel/_actions.py:637-650`). This collides
with the global F1 (now canonical `HelpOverlay` per TUI-WIRE-9); Textual
resolves the conflict by panel-first focus order, which means a user with
ToolPanel focused gets ToolPanel-specific help while the same key
elsewhere gets general help. That is inconsistent and undiscoverable.

`tool_panel/_core.py:217` also binds `question_mark` → `show_context_menu`,
which is a separate ToolPanel feature.

The audit recommendation (“bind `?` to ToolPanelHelpOverlay”) collides with
this existing context-menu binding.

### Fix

1. **`hermes_cli/tui/tool_panel/_core.py:214`** — change the F1 binding to
   `question_mark`:

   ```python
   Binding("question_mark", "show_help",         "Help",    show=False),
   ```

2. **`hermes_cli/tui/tool_panel/_core.py:217`** — change `show_context_menu`
   to `ctrl+space`. Verified free against ToolPanel scope by
   `grep -n 'Binding("m"\|Binding("M"\|Binding("ctrl+space"' tool_panel/*.py`
   (no hits as of HEAD `5aad12a30`); `ctrl+space` is preferred over `m`/`M`
   because the lowercase/uppercase `m` keys remain available for future
   per-ToolPanel actions and `ctrl+space` is the conventional context-menu
   chord:

   ```python
   Binding("ctrl+space", "show_context_menu", "Menu", show=False),
   ```

3. **`hermes_cli/tui/tool_panel/_actions.py:637-650`** — replace the raw
   `add_class("--visible")` / `remove_class("--visible")` with the proper
   show/dismiss path through the overlay’s own contract (matches
   TUI-WIRE-9’s canonical pattern and unblocks the dismissed-by-Esc tests
   relied on at `tests/tui/test_tool_panel.py:1177`). `show_overlay` is
   defined at `overlays/_legacy.py:720` on `ToolPanelHelpOverlay`:

   ```python
   def action_show_help(self) -> None:
       from . import _completion as _comp_mod
       _comp_mod._DISCOVERY_GLOBAL_SHOWN = True
       from hermes_cli.tui.overlays import ToolPanelHelpOverlay
       from textual.css.query import NoMatches
       try:
           overlay = self.app.query_one(ToolPanelHelpOverlay)  # type: ignore[attr-defined]
           if overlay.has_class("--visible"):
               overlay.dismiss_overlay()
           else:
               overlay.show_overlay()
       except NoMatches:  # il-ex-1-exempt: overlay may not be mounted; intentional_fire_and_forget
           pass
   ```

4. **`hermes_cli/tui/app.py:918-919`** — the pre-mount of
   `ToolPanelHelpOverlay` stays. The audit prompt asserted it was
   trigger-less; that was incorrect (it is reached via
   `tool_panel/_actions.py:637`). The only edit here is to **insert a new
   single-line comment immediately above line 918** noting the trigger so
   the next auditor does not redraw the same conclusion. The existing
   `import`/`yield` pair is unchanged.

   New comment text:

   ```python
   # Triggered by `?` inside focused ToolPanel — see tool_panel/_core.py:217.
   ```

   For context, the resulting block reads:

   ```python
   # C1: pre-mount ToolPanelHelpOverlay at screen level so layer: overlay
   # resolves against Screen (not a child ToolPanel).
   # Triggered by `?` inside focused ToolPanel — see tool_panel/_core.py:217.
   from hermes_cli.tui.overlays import ToolPanelHelpOverlay as _TPHO
   yield _TPHO(id="tool-panel-help-overlay")
   ```

5. **`hermes_cli/tui/services/keys.py:659`** — update the user-facing flash
   text from `"(F1 for help)"` to `"(F1 for help, ? inside tool panels)"`
   so the panel-scoped key is discoverable.

### Behavior table

| User action | Focus state | Before | After |
|---|---|---|---|
| F1 | ToolPanel focused | `ToolPanelHelpOverlay` opens (panel-local) | `HelpOverlay` opens (app-global, per TUI-WIRE-9) |
| `?` | ToolPanel focused | Context menu opens | `ToolPanelHelpOverlay` opens |
| `?` | App focus (no panel) | (no binding) | (no binding — unchanged) |
| `ctrl+space` (or chosen key) | ToolPanel focused | (no binding) | Context menu opens |
| Esc | `ToolPanelHelpOverlay` focused | dismisses | dismisses (unchanged) |

### Tests (5)

- `test_tool_panel_help_question_binding` — instantiate `ToolPanel`, scan
  `BINDINGS`; assert a `Binding("question_mark", "show_help", ...)` is
  present and that no `Binding("f1", "show_help", ...)` remains on
  `ToolPanel`.
- `test_tool_panel_help_no_dead_mount` — (a) scan `ToolPanel.BINDINGS`
  and assert exactly one `Binding(key="question_mark", action="show_help", ...)`
  entry exists; (b) monkey-patch `ToolPanelHelpOverlay.show_overlay` with a
  `MagicMock`, instantiate a `ToolPanel` fixture, call
  `_ToolPanelActionsMixin.action_show_help` with the patched overlay
  reachable via `self.app.query_one`, and assert the mock was invoked
  exactly once. This pins both the binding existence and the reachability
  of the pre-mounted overlay (regression for the "dead pre-mount" audit
  claim).
- `test_tool_panel_context_menu_rebinding` — scan `ToolPanel.BINDINGS`;
  assert `show_context_menu` is bound to a key other than `question_mark`
  and the chosen key is not already bound to another action in the same
  list.
- `test_tool_panel_action_show_help_uses_show_overlay` — call
  `_ToolPanelActionsMixin.action_show_help` with a mocked overlay; assert
  `show_overlay()` (or `dismiss_overlay()` on toggle) was called, not raw
  `add_class("--visible")`.
- `test_keys_flash_text_mentions_question_mark` — invoke the slash
  validation code path in `services/keys.py` with an unknown slash
  command (e.g. `"/nonexistent"`) against a stub app whose `_flash_hint`
  is a `MagicMock`; assert the mock was called once with a message that
  includes both `"F1"` and `"?"` (substring check, not source-text
  match). Reads literal source were brittle and would silently rot if
  the f-string were refactored; the behavioural invocation pins the
  observable user-facing string (LOW-2 pass-2).

---

## Implementation order

1. **TUI-WIRE-9 first** — establishes canonical `HelpOverlay` and the
   F1 / `/help` reconciliation. TUI-WIRE-10 depends on the global F1
   surface being settled before reassigning the ToolPanel-scoped key.
2. **TUI-WIRE-10 second** — rebinds ToolPanel’s F1 → `?` and moves
   `show_context_menu` to a free key. Must come after TUI-WIRE-9 so
   the F1 fallback path to canonical `HelpOverlay` exists when ToolPanel
   loses its F1 binding.

---

## Test file layout

```python
# tests/tui/test_help_keymap_wiring.py

class TestWire9HelpCanonical:        # 8 tests
    # test_help_canonical_overlay
    # test_help_canonical_overlay_second_press_dismisses
    # test_slash_help_opens_help_overlay
    # test_keymap_reachable_from_help
    # test_help_overlay_advertises_keymap_in_title
    # test_double_slash_help_preserves_filter
    # test_dismiss_floating_panels_dismisses_help_overlay
    # test_keymap_overlay_rows_reflect_new_bindings
    ...

class TestWire10ToolPanelHelp:       # 5 tests
    # test_tool_panel_help_question_binding
    # test_tool_panel_help_no_dead_mount
    # test_tool_panel_context_menu_rebinding
    # test_tool_panel_action_show_help_uses_show_overlay
    # test_keys_flash_text_mentions_question_mark
    ...

# Total: 13 tests
```

All tests use `types.SimpleNamespace` for app/services stubs and direct
class-level BINDINGS introspection where possible. The two tests that
require a mounted overlay (`test_help_canonical_overlay`,
`test_keymap_reachable_from_help`) use the existing minimal-app fixture
already used in `tests/tui/test_overlays_med_spec.py`.

---

## Review responses (pass 1)

- **H-1**: Replaced `Binding("k", ...)` with `Binding("f2", "show_keymap", priority=True)`. `#help-search` Input captures printable keys at `priority=False` per the inline comment at `reference.py:180-181`; `f2` is non-printable so Input cannot consume it, avoiding the filter-insert hazard without forcing `priority=True` on a letter key.
- **H-2**: Added explicit `Binding("f1", "dismiss", priority=True)` on HelpOverlay, mirroring KeymapOverlay's pattern at `widgets/overlays.py:403`. Pass-through to global F1 is unreliable because `#help-search` holds focus and global F1 now toggles a different overlay (`HelpOverlay` itself, per TUI-WIRE-9), which would re-toggle rather than close cleanly.
- **M-1**: Added a "degenerate — out of scope" row to the behavior table for `/help` typed while HelpOverlay is focused (Input intercepts `/`).
- **M-2**: Committed to `ctrl+space` for `show_context_menu`; documented verification command and result (no collision against HEAD `5aad12a30`).
- **M-3**: Rewrote step 4 to make explicit that only a new single-line comment is inserted; existing `import`/`yield` lines at `app.py:918-919` are unchanged.
- **M-4**: Sharpened `test_tool_panel_help_no_dead_mount` to (a) BINDINGS scan for `Binding("question_mark", "show_help", ...)` and (b) MagicMock-patched `ToolPanelHelpOverlay.show_overlay` invocation via `action_show_help`.
- **L-1**: Quoted the literal `Binding("f1", "show_help", "Help", show=False)` at `_core.py:214` in the Problem section so future drift is grep-detectable.
- **L-2**: Cited `_legacy.py:720` as the existence proof for `ToolPanelHelpOverlay.show_overlay`.
- **L-3**: Collapsed two competing title strings into one canonical `"Commands  ·  [F2] Keymap"`; dropped the redundant `[Esc] close` hint; updated the matching test assertion to an exact equality check.

---

## Review responses (pass 2)

- **HIGH-1**: F2 collides with global `show_usage` (app.py:305), F3 with `show_commands` (app.py:306). Switched HelpOverlay sub-view key from `f2` → `ctrl+k`. Non-printable chord, no collision in global or overlay BINDING maps, "k" mnemonic preserved, `priority=True` so it fires while `#help-search` Input has focus. Title updated to `"Commands  ·  [Ctrl+K] Keymap"`.
- **HIGH-2**: Added step 5 to WIRE-9 specifying exact replacement of `widgets/overlays.py:369-374` Tool Panel `_rows`: drop stale `("Context menu", "?")` and `("Help", "F1")`; insert `("Panel help", "?")` and `("Context menu", "Ctrl+Space")`; add `("Help", "F1")` + `("Keymap", "Ctrl+K")` to the Global section. New test `test_keymap_overlay_rows_reflect_new_bindings`.
- **MED-1**: Step 4 of WIRE-9 now adds a third `try/except NoMatches` block to `_dismiss_floating_panels` (`app.py:2322-2339`) that calls `HelpOverlay.dismiss_overlay()` when `--visible`. New test `test_dismiss_floating_panels_dismisses_help_overlay`.
- **MED-2**: Behavior table row added — F1 inside other modals stacks a new HelpOverlay over the existing modal. Justification: matches the existing nesting pattern (KeymapOverlay over HistorySearchOverlay), preserves consistent F1 semantics across contexts, and avoids 4+ silent-rot no-op bindings per modal.
- **MED-3**: WIRE-9 step 3 now adds an early-return guard in `services/commands.py`: if `HelpOverlay.has_class("--visible")`, `/help` is a no-op (preserves filter state). New test `test_double_slash_help_preserves_filter`.
- **LOW-1**: Sub-view call in `action_show_keymap` switched from `.show()` to `.show_overlay()` to match `HelpOverlay`'s contract. Both `KeymapOverlay.show()` (widgets/overlays.py:453) and `KeymapOverlay.show_overlay()` (widgets/overlays.py:470) exist; the latter is the canonical modal-stack-aware alias.
- **LOW-2**: `test_keys_flash_text_mentions_question_mark` rewritten to invoke the slash-validation code path with a `MagicMock` `_flash_hint` and substring-assert on the captured argument, instead of reading literal source.
- **LOW-3**: Behavior table row added — `F2` globally with HelpOverlay closed continues to open Usage (unchanged; F2 remains bound to `show_usage` at app.py:305).

---

## Review responses (pass 3)

- **HIGH-1**: Pass-2 step 5 only patched the narrow `_KM_SECTIONS_NARROW` map at `widgets/overlays.py:369-374`. Verified by reading `widgets/overlays.py:320-349` against HEAD `5aad12a30`: the wide `_KM_SECTIONS_WIDE` map at line 341 contains a doubly-stale `("Context menu  ·  Help", "?", "F1")` row (combines stale `?`-as-context-menu with stale F1-as-panel-help). Since wide is the default for ≥80 cols (most-seen rendering), this is the higher-impact drift. Step 5 split into **5a (wide)** and **5b (narrow)**: 5a drops the combined wide row and substitutes separate `("Panel help", "?")` + `("Context menu", "Ctrl+Space")` rows while preserving the wide Tool Panel section's full row inventory and `[dim](press ? for full menu)[/dim]` title suffix verbatim; both 5a and 5b add `("Help", "F1")` + `("Keymap", "Ctrl+K")` cross-link rows. `test_keymap_overlay_rows_reflect_new_bindings` rewritten to parametrise over both maps with six independent assertions per map, including a regression pin (assertion (e)) against the doubly-stale combined row.
- **MED-1**: Pass-2 left a dismiss-loop in `action_show_help`: the `dismiss_all_info_overlays()` call (added inside the rewritten action body) would iterate the floating-panel set — which step 4 of WIRE-9 just added `HelpOverlay` to — and dismiss the very overlay the next line tries to show. Path: `action_show_help` → `dismiss_all_info_overlays()` → `HelpOverlay.dismiss_overlay()` → `overlay.show_overlay()`. Racy and wasteful. Applied option (a): removed the `dismiss_all_info_overlays()` call from `action_show_help` entirely. The `has_class("--visible")` early-return guard ensures this branch only runs when HelpOverlay is already closed; dismissing other floating panels is not in scope for "user pressed F1 to open help" — those panels (KeymapOverlay, HistorySearchOverlay) cohabit with HelpOverlay via the Textual modal stack, consistent with the MED-2 pass-2 modal-nesting decision. Inline comment in the rewritten action body documents the rationale so future audits do not redraw the call.
- **LOW-1**: Won't fix. The il-token comment style at `app.py:918` is cosmetic; per "no need to over-engineer comments" the existing in-tree style is acceptable and changing it adds churn without behaviour change.
