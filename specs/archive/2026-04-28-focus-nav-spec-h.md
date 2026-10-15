# Focus / Navigation Spec H — Realisation of v0.7 Concept

**Status:** IMPLEMENTED
**Version:** 0.7
**Last updated:** 2026-04-28
**Frame:** `/home/xush/.hermes/2026-04-28-focus-nav-concept.md` (APPROVED v0.7)
**Scope:** close the realised-rule violations and forward gates surfaced by the H audit. No new behaviour outside the frame.
**Audience:** anyone landing patches across `app.py`, `services/keys.py`, `services/commands.py`, `tool_panel/`, `tool_blocks/`, `widgets/status_bar.py`, `widgets/__init__.py`, `services/browse.py`, `context_menu.py`, `hermes.tcss`, and the new test files `tests/tui/test_focus_nav_invariants.py`, `tests/tui/test_submit_keeps_compose_focus.py`.
**Companion:** H audit findings (this spec's input). Each work item back-cites the audit ID (H-T1..H-T15) and the rule (Z-* / M-* / S-* / B-* / R-* / D-* / F-*).

**Approval vs implementation:**
- Spec APPROVED = review-complete and ready for implementation.
- Implementation Step 0 = update concept doc to v0.7 using the verbatim addenda in the Appendix. All other steps follow.

---

## Goals

1. Convert the 4 realised Z-1 / Z-2 violations into a documented carve-out (frame addendum) or a TCSS fix that keeps focus-channel discipline intact.
2. Land the 8 forward gates the frame names as audit tasks: AT-Z3, AT-S1, AT-D1, AT-R3/R4, AT-F2, AT-B1 carve-out addendum, M-3 `--modal` marker, D-3 first-entry hint.
3. Lift SCROLL from binary → tri-state with a real `jumped` mirror and a visible `anchored` badge.
4. Wire `tests/tui/test_focus_nav_invariants.py` so AT-* rules stop being inspection-only.
5. Pick canonical compose focus target (`query_one(HermesInput).focus()`).

## Non-goals

- Tab cycle (Z-4 future direction, H-T13). Defer — needs design before code.
- Mouse model beyond Z-5 click→focus outcome.
- A11y / ARIA channel.
- HintBar single-sink consolidation (H-T12). Larger refactor; tracked separately.
- Headless paths.

## Frame addenda (require concept v0.6 → v0.7; Implementation Step 0)

Verbatim text to add to the concept doc is in the **Appendix**. These MUST land as Step 0 before any code work begins.

- **FA-1** — B-1 carve-out: `KeyDispatchService.dispatch_key`
- **FA-2** — Z-2 cite extension: locked-mode focus outline
- **FA-3** — Z-1 carve-out: inline-modal prompt widgets
- **FA-4** — F-2 decision: `scroll_to_tool` does NOT call `panel.focus()`

---

## Work items

Grouped by surface. Each item: severity, rule, audit ID, change, tests.

**Implementation ordering:**
- W-9 → W-11 → W-10 (W-11 patches W-9's method; W-10 uses W-11's enum and W-9's helper).
- W-7 → W-10 (W-7 adds `_scroll_hint_shown: bool = False` to `HermesApp.__init__`; W-10 reads it).
- W-7 → W-15 (W-7 adds `_zones_first_entry_seen` to `HermesApp.__init__` and clears it on reset; W-15 reads it).
- W-12 and W-7 are independent.
- All other items are independent and may land in any order after Step 0.

### Z / Ring contract — TCSS

**W-1 [MED] (Z-1 / H-T-finding-#2) ToolGroup ring strip.**
File: `hermes_cli/tui/hermes.tcss:902-905`. Today: ToolGroup paints `border-left vkey $accent 60%` + `background $accent 8%` on `:focus`. Change: replace with `:focus-within` rule that paints `background $accent 6%` only — no `border-left`. Drop the `:focus` rule entirely.
Rationale: ToolGroup is not a zone owner; per Z-6 the innermost focused tool widget owns the ring. The `tool_group.py` collapsed-group focus-bounce methods (`_on_focus`, `_on_collapse_expand`, `_on_toggle_focus`) continue to work because Textual focus on ToolGroup itself is rare-and-transient.
Test: (a) grep `hermes.tcss` for `ToolGroup:focus` followed by `border` on same or next line; assert count == 0; (b) grep for `ToolGroup:focus-within` with `background.*6%` on same or next line; assert count ≥ 1.

**W-2 [MED] (Z-1 / GroupHeader background) GroupHeader focus rule.**
File: `hermes.tcss:926`. Replace `GroupHeader:focus { background: $accent 10%; }` with `ToolGroup:focus-within GroupHeader { background: $boost; }`. Rationale: GroupHeader is reachable only via `ToolGroup._on_focus_within`; signal is "parent focused," not "header focused."
Test: (a) grep `hermes.tcss` for `GroupHeader:focus`; assert count == 0; (b) grep for `ToolGroup:focus-within GroupHeader`; assert count ≥ 1.

**W-3 [MED] (Z-1 / FA-3) Carve-out comment in TCSS.**
File: `hermes.tcss:665-670`. Add comment block above `ClarifyWidget:focus, ApprovalWidget:focus`:
`/* Z-1 carve-out (concept v0.7 FA-3): inline-modal prompts paint a localised focus outline. */`
No behavioural change.
Test: grep `hermes.tcss` for literal string `Z-1 carve-out (concept v0.7 FA-3)`; assert count ≥ 1.

**W-4 [LOW] (Z-1 / FA-2 / SubAgentHeader token drift) SubAgentHeader background token.**
File: `hermes.tcss:1109`. Add 1-line comment:
`/* Z-1 child cue (concept v0.7 FA-2) — uses $boost (non-focus-channel) intentionally. */`
Test: grep `hermes.tcss` for literal string `Z-1 child cue (concept v0.7 FA-2)`; assert count ≥ 1.

### B / Bindings — services/keys.py

**W-5 [MED] (B-1 / FA-1) Carve-out comment in dispatcher.**
File: `services/keys.py` above `dispatch_key` (lines 34-50). Add:
`# B-1 carve-out (concept v0.7 FA-1): global-layer on_key dispatcher peer of input/widget.py:_on_key. Inline event.key reads are intentional.`
No behavioural change. W-16's `test_at_b1_event_key_carve_out` must include `dispatch_key` lines in `_AT_B1_CARVE_OUTS`.
Test: grep `services/keys.py` for literal `B-1 carve-out (concept v0.7 FA-1)`; assert count ≥ 1.

### M / Mode — `--modal` marker

**W-6 [MED] (M-3 / H-T5) Add `--modal` TCSS class to trapped overlays.**
Naming: `--modal` uses the Hermes double-dash modifier convention (same as `--locked`, `--visible`, `--browse-focused`) — intentional, consistent with codebase style.

Eight enumerated trapped-overlay classes (file, class name):
1. `overlays/skill_picker.py` — `SkillPickerOverlay`
2. `overlays/interrupt.py` — `InterruptOverlay`
3. `overlays/config.py` — `ConfigOverlay`
4. `overlays/reference.py` — `ReferenceOverlay`
5. `overlays/_legacy.py` — `SessionOverlay`
6. `tools_overlay.py` — `ToolsScreen`
7. `widgets/overlays.py` — `HistorySearchOverlay`
8. `context_menu.py` — `ContextMenu`

For each: add `self.add_class("--modal")` in `on_mount` and remove `"--modal"` in dismiss/close. `add_class` is idempotent in Textual — calling it twice is safe.

Non-trapped overlays (transient hint flashes, toasts) MUST NOT add the class.

Add no-op TCSS rule in `hermes.tcss`:
```css
.--modal { /* trap marker: overlay captures all keys and dismisses explicitly */ }
```

Test: (a) For each of the 8 named classes above, AST-parse the file and assert the class body calls `add_class("--modal")` somewhere. Enumerate the 8 classes explicitly in the test as `_TRAPPED_OVERLAYS = [("overlays/skill_picker.py", "SkillPickerOverlay"), ...]`. This is an enumerated constant — no self-referencing grep needed. (b) Separately, run the structural check: AST-walk ALL `.py` files under `hermes_cli/tui/`; for any class not in `_TRAPPED_OVERLAYS` that declares `"escape"` in BINDINGS AND calls `pop_screen()` or `dismiss()`, fail with "unlisted trapped overlay found: add to W-6 or to _TRAPPED_OVERLAYS." (c) grep `hermes.tcss` for `.--modal { /* trap marker`; assert count ≥ 1.

### R / Restoration — Z-3, R-5, R-2

**W-7 [MED] (Z-3 / R-5 / AT-Z3 / H-T1) Focus compose on `/clear` and new turn. Prerequisite for W-10 and W-15.**

In `HermesApp.__init__`, add:
```python
self._zones_first_entry_seen: set[str] = set()   # used by W-15
self._scroll_hint_shown: bool = False             # used by W-10
```

**Site 1 — `app.py:_lc_reset_turn_state`** (after existing state-clear block):
```python
self._zones_first_entry_seen.clear()
try:
    self.query_one(HermesInput).focus()
except NoMatches:  # widget not mounted (e.g. headless mode)
    pass
```

**Site 2 — `services/commands.py:handle_clear_tui`** (after `app._flash_hint("✨ Fresh start!", 2.0)`, line ~220):
```python
try:
    app.query_one(HermesInput).focus()
except NoMatches:  # widget not mounted
    pass
```

Test: (a) subtest-A: `app._lc_reset_turn_state()` in pilot; assert `isinstance(app.focused, HermesInput)`. (b) subtest-B: call `services.commands.handle_clear_tui(app)` directly (import the function); assert `isinstance(app.focused, HermesInput)`.

**W-8 [LOW] (R-2 / H-T15) Context menu `--browse-focused` re-add fallback.**
File: `context_menu.py`.

- In `ContextMenu.on_mount`: `self._opener_browse_target: Widget | None = next((w for w in self.app.query(".--browse-focused")), None)`.
- In close handler (`prev is None` branch, before `#input-area` fallback):
  ```python
  if self._opener_browse_target is not None:
      self._opener_browse_target.add_class("--browse-focused")
      return
  ```

Test: create mock widget with `--browse-focused`; open ContextMenu; dismiss with `prev is None`; assert mock widget still has `--browse-focused`; assert `app.focused` is unchanged.

### S / Scroll — gate helper, S-2 binding, tri-state lift, badge

**W-9 [LOW] (AT-S1 / H-T2) Centralise gated scroll_end. Prerequisite for W-11 and W-10.**
File: `widgets/__init__.py` on `OutputPanel`. Add method (W-11 Part B replaces body):
```python
def scroll_end_if_pinned(self, *, animate: bool = False) -> None:
    if not self._user_scrolled_up:
        self.app.call_after_refresh(self.scroll_end, animate=animate)
```

Migrate 11 gated sites (gate-line→call-line):
- `services/io.py:76→77, 115→116`
- `services/tools.py:362→363, 378→379, 395→396, 416→417, 537→538, 563→564, 602→603, 643→644, 1317→1318`

Carve-out: `app.py:1293-1294` stays — sets `_user_scrolled_up=False` then calls `scroll_end` unconditionally.

Tests:
- Linting: grep all `.py` under `hermes_cli/tui/` for `\bscroll_end\b`; assert every match is inside `widgets/__init__.py` OR at `app.py:1294`. Zero others.
- Behavioural: instantiate `OutputPanel` with `_user_scrolled_up = False`; call `scroll_end_if_pinned()`; assert `scroll_end` was called (mock `call_after_refresh`). Instantiate with `_user_scrolled_up = True`; call `scroll_end_if_pinned()`; assert `scroll_end` was NOT called.

**W-10 [MED] (S-2 / H-T3) Catchup binding. Depends on W-9, W-11, and W-7 (for `_scroll_hint_shown`).**

- `app.py BINDINGS` (line 264-294): add `Binding("end", "scroll_to_latest", "Latest", show=False)`.
- `app.py`:
  ```python
  def action_scroll_to_latest(self) -> None:
      panel = self.query_one(OutputPanel)
      panel.scroll_state = ScrollState.PINNED
      panel.scroll_end_if_pinned()
  ```
- HintBar integration. In `HermesApp.on_mount`, subscribe to OutputPanel's reactive:
  ```python
  self.watch(self.query_one(OutputPanel), "scroll_state", self._on_output_scroll_state)
  ```
  Define handler:
  ```python
  def _on_output_scroll_state(self, old: ScrollState, new: ScrollState) -> None:
      if new == ScrollState.PINNED:
          self._scroll_hint_shown = False
      elif not self._scroll_hint_shown:
          self._flash_hint("End → latest", 2.0)
          self._scroll_hint_shown = True
  ```

Tests: all in sequence — (a) scroll up; (b) assert `panel.scroll_state is ScrollState.ANCHORED`; (c) assert `_flash_hint` was called with `("End → latest", 2.0)`; (d) press `End` via pilot; (e) assert `panel.scroll_state is ScrollState.PINNED`; (f) assert panel at scroll-end position.

**W-11 [MED] (SCROLL tri-state / H-T8 / H-T9) Lift SCROLL to enum + anchored badge. Depends on W-9. Patches W-9's method body.**

*Effort note: includes `OutputPanelScrollBadge` widget, `_update_scroll_badge` helper, and TCSS.*

**Part A — enum, reactive, derived property, init (in `widgets/__init__.py`):**

```python
class ScrollState(StrEnum):
    PINNED = "pinned"
    ANCHORED = "anchored"
    JUMPED = "jumped"
```

In `OutputPanel.__init__` add:
```python
self._last_scroll_origin: str | None = None  # None = user-scrolled; "browse_jump" = browse-initiated
self._anchored_pending_count: int = 0        # running total of events since last PINNED
```

On `OutputPanel` class add reactive:
```python
scroll_state: reactive[ScrollState] = reactive(ScrollState.PINNED)
```

Read-only derived property with back-compat setter:
```python
@property
def _user_scrolled_up(self) -> bool:
    return self.scroll_state != ScrollState.PINNED

@_user_scrolled_up.setter
def _user_scrolled_up(self, v: bool) -> None:
    self.scroll_state = ScrollState.ANCHORED if v else ScrollState.PINNED
```

Scroll-event handlers (both clear `_last_scroll_origin`; this is the full state lifecycle reset):
```python
def on_scroll_up(self) -> None:
    self._last_scroll_origin = None     # clear any browse-jump origin
    self.scroll_state = ScrollState.ANCHORED

def on_scroll_down(self) -> None:
    self._last_scroll_origin = None     # clear any browse-jump origin
    if self.scroll_state == ScrollState.JUMPED:
        self.scroll_state = ScrollState.ANCHORED
```

`_last_scroll_origin` lifecycle summary:
- Starts `None` on init.
- Set to `"browse_jump"` in W-11 Part C before browse scroll.
- Reset to `None` in both `on_scroll_up` and `on_scroll_down`.
- JUMPED state requires `_last_scroll_origin == "browse_jump"` (set explicitly in Part C).

Tests for Part A:
- Init: `panel._last_scroll_origin is None`; `panel._anchored_pending_count == 0`; `panel._user_scrolled_up is False`.
- Transition PINNED→ANCHORED: call `panel.on_scroll_up()`; assert `panel.scroll_state is ScrollState.ANCHORED`.
- Transition JUMPED→ANCHORED: set `panel._last_scroll_origin = "browse_jump"`, `panel.scroll_state = ScrollState.JUMPED`; call `panel.on_scroll_down()`; assert `panel.scroll_state is ScrollState.ANCHORED`; assert `panel._last_scroll_origin is None`.
- Setter back-compat: `panel._user_scrolled_up = True`; assert `panel.scroll_state is ScrollState.ANCHORED`. `panel._user_scrolled_up = False`; assert `panel.scroll_state is ScrollState.PINNED`.

**Part B — Replace W-9's `scroll_end_if_pinned` body:**
```python
def scroll_end_if_pinned(self, *, animate: bool = False) -> None:
    if not self._user_scrolled_up:
        self.app.call_after_refresh(self.scroll_end, animate=animate)
    else:
        self._anchored_pending_count += 1   # running total; reset when PINNED
        self._update_scroll_badge()
```
`_anchored_pending_count` is a running total of events received since the last time PINNED. It increments on each call while not PINNED and resets to 0 when state transitions back to PINNED (in `_update_scroll_badge`).

**Part C — browse.py origin marking (`services/browse.py`):**
In `scroll_to_tool` (lines 378-394) and `focus_anchor` (line 274), immediately before each `scroll_to_widget` call:
```python
output._last_scroll_origin = "browse_jump"
output.scroll_state = ScrollState.JUMPED
```

**Part D — `OutputPanelScrollBadge` widget, `_update_scroll_badge` helper, watcher (in `widgets/__init__.py`):**

```python
class OutputPanelScrollBadge(Static):
    def render(self) -> str:
        try:
            panel = self.app.query_one(OutputPanel)
        except NoMatches:
            return ""
        if panel.scroll_state == ScrollState.ANCHORED:
            return f"↓ {panel._anchored_pending_count} new"
        if panel.scroll_state == ScrollState.JUMPED:
            return "↑ jump · End to latest"
        return ""
```

Mount in `OutputPanel.on_mount` as last child: `self.mount(OutputPanelScrollBadge())`.

`_update_scroll_badge` on `OutputPanel`:
```python
def _update_scroll_badge(self) -> None:
    try:
        badge = self.query_one(OutputPanelScrollBadge)
    except NoMatches:
        return   # not yet mounted; NoMatches is expected during startup
    if self.scroll_state == ScrollState.PINNED:
        self._anchored_pending_count = 0
        badge.remove_class("--visible")
    else:
        badge.add_class("--visible")
    badge.refresh()
```

Watcher to drive badge updates on state change:
```python
def watch_scroll_state(self, new: ScrollState) -> None:
    self._update_scroll_badge()
```

TCSS in `hermes.tcss`:
```css
OutputPanelScrollBadge {
    dock: bottom;
    background: $panel-lighten-1 80%;
    color: $text-muted;
    padding: 0 1;
    height: 1;
    display: none;
}
OutputPanelScrollBadge.--visible {
    display: block;
}
```

Test for Part B/D: call `panel.on_scroll_up()` to enter ANCHORED; call `panel.scroll_end_if_pinned()` twice (simulating 2 events); assert `_anchored_pending_count == 2`; assert badge has `--visible`. Set `panel.scroll_state = ScrollState.PINNED`; call `panel._update_scroll_badge()`; assert `_anchored_pending_count == 0`; assert badge missing `--visible`.

**W-12 [LOW] (Glossary / H-T14) Canonical compose focus target sweep. Independent of W-7.**
`query_one(HermesInput).focus()` is canonical. `#input-area` resolves to wrapping container, which Textual descends to first focusable child — works but adds a hop.

Sweep (replace `#input-area` focus calls):
- `app.py:793`
- `widgets/plan_panel.py:122-123`
- `services/keys.py:267`
- `context_menu.py:96, 260`
- `services/context_menu.py:58, 346, 353`

Leave `app.py:2086` (already canonical) and `app.py:1289` echo path (panel scroll, not focus).

Tests:
- Linting: AST-grep all `.py` under `hermes_cli/tui/`; assert zero `query_one("#input-area").focus()` nodes remain.
- Behavioural: for each of the 7 sites, call the enclosing method in a minimal pilot; assert `isinstance(app.focused, HermesInput)`.

### F / Focus × PHASE — F-2 decision

**W-13 [LOW] (AT-F2 / H-T10) Codify F-2 contract in browse service.**
File: `services/browse.py`, inside `scroll_to_tool` (lines 378-394), before the `--browse-focused` flash. Add:
`# F-2 contract (concept v0.7 FA-4): scroll_to_tool flashes --browse-focused, does NOT call panel.focus().`
No code change.
Test: grep `services/browse.py` for `F-2 contract`; assert count ≥ 1. `test_at_f2_browse_does_not_focus` in W-16 independently verifies no `panel.focus()` call.

### D / Discoverability — cap + first-entry

**W-14 [MED] (D-1 / AT-D1 / H-T6) `HINT_MAX_PRIMARY = 3`.**
File: `widgets/status_bar.py`: add `HINT_MAX_PRIMARY = 3` at module level. Slice primary list to `[:HINT_MAX_PRIMARY]` in HintBar render. In `tool_panel/_footer.py`, cap composed primary entries to `HINT_MAX_PRIMARY`.
Test: drive HintBar with 5-item primary list; assert rendered count == 3.

**W-15 [MED] (D-3 / H-T7) First-entry-per-zone extended hint. Depends on W-7.**
*`EXTENDED_HINT` copy below is the spec's decision. No external sign-off gate.*

File: `app.py`. W-7 adds `self._zones_first_entry_seen: set[str] = set()` to `HermesApp.__init__` and clears it on reset. W-15 adds to the existing `watch_focused(self, focused: Widget | None) -> None` watcher:

```python
zone_name = self._derive_zone(focused)   # existing zone-detection helper in app.py
if zone_name and zone_name not in self._zones_first_entry_seen:
    self._flash_hint(EXTENDED_HINT.get(zone_name, ""), 4.0)
    self._zones_first_entry_seen.add(zone_name)
```

If `_derive_zone` does not exist as a named helper, inline via `OutputPanel.has_descendant(focused)` / `ToolPanel.has_descendant(focused)` etc. — match the pattern already present in `watch_focused`.

Module-level constant:
```python
EXTENDED_HINT: dict[str, str] = {
    "output": "↑↓ scroll · g jump · Esc → input · Ctrl+B browse",
    "tool": "Enter toggle · t cmd · c copy · ? help",
    "compose": "Enter submit · Tab complete · ↑ history",
}
```

Test: `with patch.object(app, "_flash_hint") as mock_hint:`. (a) Move focus into OutputPanel; assert `mock_hint.call_args == call(EXTENDED_HINT["output"], 4.0)`. (b) Move focus into OutputPanel again; assert `mock_hint` was NOT called with `EXTENDED_HINT["output"]` on the second entry (compact path).

### Tests / Invariant lint

**W-16 [LOW] (AT-Z2 / AT-B1 / AT-D1 / AT-S1 / AT-S5 / AT-F1 / AT-F2 / AT-R3 / AT-R4 / AT-Z3 / H-T11) Single CI lint file.**
New file: `tests/tui/test_focus_nav_invariants.py`. Template: `tests/tui/test_invariants.py`.

**`test_at_z2_no_runtime_focus_chrome`**
Scope: all `.py` under `hermes_cli/tui/`. Handler pattern (regex): `r'^_?on_focus.*$'` OR `r'^watch_has_focus$'` (covers `on_focus`, `_on_focus`, `on_focus_within`, `_on_focus_within`, all with optional leading `_`).
For each matching function body: (a) assert no `Assign` node has a target whose attribute chain ends in `styles.border*`, `styles.outline*`, or `styles.background*`; (b) assert no `add_class(...)` call has a string literal matching `^--(focus|ring)`. Violation count == 0.

**`test_at_b1_event_key_carve_out`**
Scope: all `.py` under `hermes_cli/tui/`. For each function whose name matches `r'^_?on_key$'` (i.e., `on_key` or `_on_key`), within that function body only: collect `Attribute(attr='key')` reads. Assert every `(relative_filepath, lineno)` tuple is in `_AT_B1_CARVE_OUTS`. Constant structure:
```python
_AT_B1_CARVE_OUTS: set[tuple[str, int]] = {
    # populated by implementer on first run; must include:
    # - lines inside hermes_cli/tui/input/widget.py _on_key body
    # - lines inside hermes_cli/tui/services/keys.py dispatch_key body (FA-1)
}
```

**`test_at_d1_hint_max_primary`**
Instantiate `HintBar` via minimal-app harness. Call `app.query_one(HintBar).set_hints(primary=[f"h{i}" for i in range(5)])`. Assert rendered primary item count == 3.

**`test_at_s1_scroll_end_centralised`**
Grep all `.py` under `hermes_cli/tui/` for `\bscroll_end\b`. Assert every `(relative_filepath, lineno)` is inside `widgets/__init__.py` OR equals `("app.py", 1294)`. Zero other matches.

**`test_at_s5_no_scroll_in_focus_handlers`**
Scope / handler pattern: same as Z-2 (`r'^_?on_focus.*$'` OR `r'^watch_has_focus$'`). For each matching function body: assert no `Call` node has `.func.attr` in `{"scroll_to_widget", "scroll_to_center", "scroll_end"}`. Note: `on_scroll_up` and `on_scroll_down` (added by W-11) are scroll-state-change handlers, not focus event handlers; they are correctly excluded by the focus-handler name pattern. Violation count == 0.

**`test_at_f1_no_phase_focus_blur`**
Scope: `hermes_cli/tui/tool_blocks/`, `hermes_cli/tui/tool_panel/`, `hermes_cli/tui/services/tools.py`. In test:
```python
_PHASE_TRANSITION_NAMES = frozenset({"set_axis", "set_phase", "transition_phase"})
```
For each function body that contains a `Call` node whose callee name (`.func.attr` or `.func.id`) is in `_PHASE_TRANSITION_NAMES` AND whose keywords include `phase=`: assert no sibling `Call` node in the same function body has `.func.attr in {"focus", "blur"}`. Violation count == 0.

**`test_at_f2_browse_does_not_focus`**
Parse AST of `hermes_cli/tui/services/browse.py`. Locate `FunctionDef` named `scroll_to_tool`. Assert no `Call` node in its body has `Attribute(attr='focus')`.

**`test_at_r3_r4_no_focus_in_mount_paths`**
Scope: `hermes_cli/tui/tool_blocks/`, `hermes_cli/tui/tool_panel/`, `hermes_cli/tui/services/tools.py`, plus `echo_user_message` function body in `hermes_cli/tui/app.py` (frame AT-R3 echo-mount path). Handler pattern: `r'^(on_mount|_on_mount|_append_.+|echo_user_message)$'`. For each matching body: assert no `Call` node has `.func.attr == "focus"`. Violation count == 0.

**`test_at_z3_clear_focuses_compose`** — two subtests (separate test functions or `subTest` blocks):
- Subtest-A: `app._lc_reset_turn_state()` in pilot; `await pilot.pause()`; assert `isinstance(app.focused, HermesInput)`.
- Subtest-B: `from hermes_cli.tui.services import commands; commands.handle_clear_tui(app)`; `await pilot.pause()`; assert `isinstance(app.focused, HermesInput)`.

**W-17 [LOW] (AT-R3 / AT-R4 / H-T4) Submit-keeps-compose-focus regression.**
New file: `tests/tui/test_submit_keeps_compose_focus.py`. Via `App.run_test()` pilot:
1. Ensure compose focused. `await pilot.press("enter")`. Await MessagePanel mount. Assert `isinstance(app.focused, HermesInput)`.
2. After submit, trigger tool block append. Await. Assert `isinstance(app.focused, HermesInput)`.
3. Three sequential tool block appends while compose focused. Assert `isinstance(app.focused, HermesInput)` after each.
4. Focus `tb = app.query(ToolBlock).first()`. Append another tool block. Assert `app.focused is tb`.

---

## Out of scope (deferred)

- **H-T12** HintBar single-sink — bundle into "Channels" spec.
- **H-T13** Tab cycle — needs design first.
- **Focus-bounce on collapsed parents** — needs Z-6 sub-rule.
- **`pane_manager.focus_pane_widget`** — deferred to tab-cycle spec.

## Acceptance gate

Spec APPROVED when all of:
1. FA-1..FA-4 verbatim addenda are written in the Appendix (done).
2. W-1..W-17 have complete change + test descriptions with no vague language.
3. All HIGH and MED findings resolved; LOW findings resolved or explicitly cited.
4. A fresh reviewer confirms 0 issues.

Implementation readiness (before code lands, not gating spec approval):
- Concept doc updated to v0.7 with verbatim FA-1..FA-4 text from the Appendix.
- `tests/tui/test_focus_nav_invariants.py` passes all 9 test cases live.
- No HIGH or MED finding in implementation PR review.

---

## Appendix — Verbatim frame addenda (copy into concept doc as v0.7)

These are the exact paragraphs to add to `/home/xush/.hermes/2026-04-28-focus-nav-concept.md` when bumping to v0.7.

### FA-1 — B-1 known-carve-outs addition

> **B-1 carve-out addition:** `services/keys.py:KeyDispatchService.dispatch_key` (entire method body) is a global-layer on_key dispatcher, structurally identical to the already-carved-out `input/widget.py:_on_key`. AT-B1 static analysis MUST exclude this method. Without this exclusion, AT-B1 produces ~30 false positives.

### FA-2 — Z-2 five-shapes list extension

> **Z-2 cite extension:** Append `hermes.tcss:367-368` (`HermesInput.--locked:focus { outline: tall $panel-lighten-1 40%; }`) to the "five TCSS shapes" enumeration in Z-2. This rule is real, intentional, and frame-undocumented at v0.6.

### FA-3 — Z-1 known-carve-outs addition

> **Z-1 carve-out addition:** `ClarifyWidget:focus` and `ApprovalWidget:focus` paint a focus-tokenised outline. These are inline-modal interactive prompt widgets that own keyboard focus when present; they behave as transient zone owners during their visible lifetime. (Alternative considered: downgrade to `:focus-within` painted by OutputPanel — rejected because users need a localised ring to know which prompt to answer when multiple stack.)

### FA-4 — F-2 falsifier addition

> **F-2 falsifier addition:** The rule is also falsified when `services/browse.py:scroll_to_tool` calls `panel.focus()`. Browse mode is navigational, not editing; stealing focus during streaming violates R-3 (compose stays focused on submit). The existing implementation — flashing `--browse-focused` without calling `.focus()` — is the authoritative behaviour. No code change is required; this addendum codifies the decision.

---

## Changelog

- 2026-04-28 — v0.1 DRAFT. Initial draft from H audit.
- 2026-04-28 — v0.2 DRAFT. Review pass 1 fixes.
- 2026-04-28 — v0.3 DRAFT. Review pass 2 fixes.
- 2026-04-28 — v0.4 DRAFT. Review pass 3 fixes.
- 2026-04-28 — v0.5 DRAFT. Review pass 4 fixes.
- 2026-04-28 — v0.6 APPROVED. Review pass 6: 10/10, 0 issues. Review pass 5 fixes: W-6 test uses explicit enumerated 8-class list (not self-referencing grep); W-6 --modal double-dash justified; W-6 idempotency noted; W-15 voice-approval gate removed (spec decides copy); W-11 state machine: both on_scroll_up and on_scroll_down reset _last_scroll_origin to None; full lifecycle documented; W-11 badge count semantics: running total since last PINNED; W-9 behavioural test added; W-10 test steps made sequential; W-11 Part A state-transition tests added; W-12 behavioural test added (7 sites); W-7 except clause narrowed to NoMatches with comment; W-10 dependency on W-7 added to ordering; W-7→W-10 explicit in impl-order section; W-16 test_at_b1 scoped to function bodies only; W-16 test_at_s5 rationale for on_scroll_* exclusion; W-16 test_at_z3 two named subtests; W-4 comment cite updated to FA-2; FA addenda moved to Appendix as verbatim copy-paste text.
