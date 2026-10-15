# TUI Spec 21 — Tool blocks III: KIND override correctness + dead-affordance sweep

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Priority:** P1
**Depends on:** Spec 14 (ARC2 / body_renderers public re-exports), Spec 16 (STR2 streaming gaps), Spec 17 (WID2 modal arbiter), Spec 19 (EXC2 worker discipline), project_bth_browser_tool_headers, project_brf1_snapshot_hardening
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (TB3-1..20)
**Severity:** HIGH (TB3-1..7); MED (TB3-8..16); LOW (TB3-17..20)
**Test file:** `tests/tui/test_tool_blocks_iii.py`
**Estimated tests:** 28

---

## Summary

Twenty findings on the tool block / tool panel stack, post-TB2 / MNAV / TLW / JEU / TFB / MCL / SWF / ARC2 / STR2 / WID2 / SKN2 / EXC2 / PRF2 / TST baselines.

**Headline cluster — TB3-1 + TB3-2 + TB3-3.** Together these make the streaming-phase `t` / `T` kind override entirely non-functional and break density toggles on live tool blocks. The three findings are one bug split across three layers:

1. **TB3-3** — `StreamingToolBlock.BINDINGS` declares `t`/`T` but defines no `action_cycle_kind` / `action_kind_revert`; Textual bubbles the binding to the parent ToolPanel, where `_ToolPanelKindMixin.action_cycle_kind` early-returns during STREAMING.
2. **TB3-2** — even if reached, `_do_cycle_kind` references `self._category`, `self._tool_args`, `self._body_line_count()` — none of which exist on the block; the outer `try/except` silently swallows the AttributeError and the renderer swap never fires.
3. **TB3-1** — `_is_unmounted` is set in `on_unmount` but never reset; density-toggle remount survives DOM detach, but the timer-resurrection gate `if not self._is_unmounted` permanently blocks reattaching the 60Hz flush timer, freezing visible output.

Fix all three in one wiring pass with a single integration test that drives the full path: press `t` → block emits a swap → density toggles → output keeps streaming. Treat them as a coordinated fix, not three independent patches.

Adds an `ILBIND-1` invariant gate: every `BINDINGS` action name on a widget that does not also forward to a parent via `BINDINGS_GROUP_FORWARDS` must resolve to a callable `action_<name>` on `self` or on a direct DOM ancestor reachable through standard Textual bubbling (which excludes mixin classes that are not DOMNode subclasses — see `feedback_textual_mixin_bindings_invisible.md`).

---

## Goals

1. Pressing `t`/`T` on a live streaming tool block cycles/reverts the renderer kind without bubbling to ToolPanel and without silently raising `AttributeError`.
2. After a density toggle (compact ↔ default), the streaming block's 60Hz render-timer re-arms correctly and visible output continues.
3. `mount_static()` (error body) closes out the streaming block cleanly — no leaked timers, no stale `_block` reference.
4. `ChildPanel` header survives density swaps (equivalent header-lift to `ToolPanel`).
5. `layout_resolver.resolve()` notifies listeners on reason-only transitions (`"user"` → `"auto"` same tier).
6. MCP tool footers render a working JSON-copy chip (`j` binding).
7. `DiffAffordance` and `_group_header_stats.py` are deleted (zero callers confirmed).
8. `VISION` category tools use the code parser and correctly extract `MEDIA:` artifacts.
9. Browser tool results route through a browser-specific parse path (not the HTTP fallback).
10. ILBIND-1 invariant gate: every BINDINGS action on a DOMNode widget resolves to a callable `action_<name>` in the DOM-visible MRO.

## Non-Goals

- Adding new visual affordances beyond those listed (e.g. new browser DOM-text rendering is out of scope).
- Changing `RendererKind` into a user-facing concept or skin token.
- Re-implementing the `╰→ diff +N −N` connector view (deferred to a future spec if needed).
- Adding a dedicated `vision_result_v4` function (aliasing to `code_result_v4` is sufficient per Rule 2).

---

## Files Changed

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_blocks/_streaming.py` | TB3-1 (reset `_is_unmounted` in existing `on_mount`), TB3-2 (`_do_cycle_kind` reads panel attrs), TB3-3 (`action_cycle_kind`/`action_kind_revert` aliases), TB3-19 (`_replace_timer` usage), TB3-20 (err-regex search) |
| `hermes_cli/tui/body_renderers/__init__.py` | TB3-13 (expand `RendererKind` enum or add mapping table) |
| `hermes_cli/tui/tool_panel/_footer.py` | TB3-4 (add `"copy_json"` to `_IMPLEMENTED_ACTIONS`), TB3-6 (`mount_static` block cleanup + `_swap_renderer` guard), TB3-8 (`apply_density` single-widget guard), TB3-9 (remove `DiffAffordance` mount lines), TB3-14 (expose `_unlock_err_body`) |
| `hermes_cli/tui/tool_panel/_actions.py` | TB3-3 (update `_ToolPanelKindMixin` docstring), TB3-4 (`action_copy_json` + mapping entry) |
| `hermes_cli/tui/tool_panel/_core.py` | TB3-4 (`Binding("j", "copy_json", ...)`) |
| `hermes_cli/tui/tool_panel/layout_resolver.py` | TB3-5 (`_last_decision` field + reason-aware notify) |
| `hermes_cli/tui/tool_panel/_child.py` | TB3-7 (header-lift block in `compose`) |
| `hermes_cli/tui/tool_category.py` | TB3-10 (delete duplicate `"skill"` ToolSpec + uniqueness assert) |
| `hermes_cli/tui/tool_result_parse.py` | TB3-11 (alias `"vision"` → `code_result_v4` in `_V4_PARSERS`), TB3-15 (`_browser_result_v4` + dispatch in `web_result_v4`), TB3-17 (apply `_strip_truncation_hint` in `parse()`) |
| `hermes_cli/tui/tool_blocks/_group_header_stats.py` | **DELETE** (TB3-12: zero importers) |
| `hermes_cli/tui/diff_affordance.py` | **DELETE** (TB3-9: zero callers of `set_diff`) |
| `hermes_cli/tui/tool_panel/__init__.py` | TB3-9 (remove `DiffAffordance` re-export) |
| `hermes_cli/tui/tool_panel/_keystroke_log.py` | TB3-16 (`_DIR_ENSURED` mkdir-once pattern) |
| `hermes_cli/tui/managed_timer_mixin.py` | TB3-19 (add `_replace_timer` helper) |
| `hermes_cli/tui/tools_overlay.py` | TB3-18 (async/sync super call defence) |
| `hermes_cli/tui/tool_group.py` | TB3-20 (`_STREAMING_ERR_RE` + `re.search`) |
| `tests/tui/test_tool_blocks_iii.py` | New test file (TB3-1..20 tests, 27 cases) |
| `tests/tui/test_il_bind_1_action_resolution.py` | New test file (ILBIND-1 gate, 1 case) |

---

## TB3-1 [HIGH] `_is_unmounted` never reset → permanent stream stop after density toggle

### Problem
`tool_blocks/_streaming.py:437-438` (set), `:347,730` (gates). `on_unmount` sets `self._is_unmounted = True` and the flag is never cleared. `BodyPane._render_compact_body`, `BodyPane._mount_body_with_deadline`, and `BodyPane.apply_density` (`_footer.py:239,249,316`) all call `self.query("*").remove()`, which detaches the StreamingToolBlock from the DOM and triggers `on_unmount`. When density returns to DEFAULT, the block is re-mounted (composed back into BodyPane), but `append_line` (`:347`) and `_flush_pending` (`:730`) both gate timer reattach on `if not self._is_unmounted` — so the render-timer chain stays dead.

User-visible: pressing `D` (density cycle) on a live streaming tool block silently freezes its output. `_pending` accumulates and never drains; the ToolTail chip stops ticking.

### Fix
Clear the flag at the top of the **existing** `on_mount` (line 238 in `_streaming.py`). `on_mount` already exists and has a substantial body — prepend one statement as the very first line.

Diff at `_streaming.py:238`:
```python
def on_mount(self) -> None:
    self._is_unmounted = False  # TB3-1: clear unmount sentinel so density-cycle remounts re-arm timers.
    self._header._has_affordances = False
    self._stream_started_at = time.monotonic()
    ...rest of existing body unchanged...
```

Do **not** add a new `on_mount` — one already exists. Do **not** drop the `_is_unmounted` guards at 347/730 — they remain correct under genuine post-shutdown resurrection where `on_unmount` ran and `on_mount` did not.

### Tests (2)
- `test_streaming_block_resumes_after_density_detach_remount` — mount StreamingToolBlock under a stub parent; call `block.query("*").remove()` then re-mount; call `append_line("x")`; advance the simulated 60Hz timer; assert `_visible_count == 1` and the RichLog received the write.
- `test_is_unmounted_cleared_on_remount` — set `_is_unmounted = True` manually; trigger `on_mount`; assert the flag is False before any other init runs.

---

## TB3-2 [HIGH] `_do_cycle_kind` references undefined `self._category` / `self._tool_args` / `self._body_line_count()`

### Problem
`tool_blocks/_streaming.py:1054-1064` (cycle path) and `:1095-1099` (auto-kind path) read `self._category`, `self._tool_args`, `self._body_line_count()`. These are attributes/methods of **ToolPanel**, not of the block (`tool_panel/_core.py:230,246`; `tool_panel/_completion.py:37`). The outer `try/except Exception` swallows the resulting `AttributeError` and logs `_maybe_swap_renderer failed` at DEBUG. `# type: ignore[attr-defined]` on lines 1095-1099 admits the bug.

Net effect: the renderer-swap branch of `_do_cycle_kind` and the entire `_auto_renderer_kind` helper always raise and the cycle returns `RendererKind.PLAIN`.

### Fix
Resolve the panel via the existing parent-walk pattern at `_streaming.py:1083-1084` and read the attributes from the panel, not from `self`.

Diff in `_do_cycle_kind` (`_streaming.py:~1054`):
```python
panel = getattr(self, "parent", None)
panel = getattr(panel, "parent", None) if panel is not None else None
if panel is None:
    return

try:
    from hermes_cli.tui.tool_payload import ToolPayload as _TP
    from hermes_cli.tui.body_renderers import _STREAMING_EMPTY_CLS as _EMPTY
    _output_raw = self.copy_content()
    _tp_payload = _TP(
        tool_name=self._tool_name,
        category=panel._category,                  # TB3-2: read from panel
        args=panel._tool_args or {},               # TB3-2
        input_display=None,
        output_raw=_output_raw,
        line_count=panel._body_line_count(),       # TB3-2
    )
    _cls_result = view.kind if view.kind is not None else _EMPTY
    panel._maybe_swap_renderer(_cls_result, _tp_payload)
except Exception:
    logger.exception("_do_cycle_kind: _maybe_swap_renderer failed")
```

Apply the same rewrite in `_auto_renderer_kind` (`:1093-1099`). Drop the `# type: ignore[attr-defined]` comments since the attributes now resolve on `panel`.

Also: bump the swallow from `logger.debug` to `logger.exception`. Spec EXC-V2 (project_exc_v2_worker_discipline) raised this discipline for worker-level paths — this is a user-input handler, same tier.

### Tests (2)
- `test_do_cycle_kind_swaps_renderer_during_stream` — mount ToolPanel containing StreamingToolBlock with `panel._category=SHELL`, `panel._tool_args={}`, `view.state=STREAMING`, `view.kind=ClassificationResult(ResultKind.JSON, ...)`; call `block._do_cycle_kind()`; assert `panel._body_pane._renderer` is now the JSON renderer (or whatever pick_renderer chose), and **not** the initial PlainBodyRenderer.
- `test_auto_renderer_kind_reads_panel_attributes` — same setup, call `block._auto_renderer_kind()`; assert it returns the non-PLAIN kind matching `view.kind` (this fails before the fix because AttributeError → PLAIN fallback fires).

---

## TB3-3 [HIGH] StreamingToolBlock `t`/`T` BINDINGS reference non-existent `action_cycle_kind`

### Problem
`tool_blocks/_streaming.py:145-148`:
```python
BINDINGS = [
    Binding("t", "cycle_kind", "Cycle renderer kind"),
    Binding("T", "kind_revert", "Revert to auto kind"),
]
```
Textual resolves bindings by looking up `self.action_cycle_kind()` / `self.action_kind_revert()`. The block defines neither — only the private `_do_cycle_kind`. The binding therefore bubbles to `_ToolPanelKindMixin.action_cycle_kind` on ToolPanel (`tool_panel/_actions.py:903+`), which gates on `view.state in _CYCLE_PERMITTED_STATES = {COMPLETING, DONE, ERROR, CANCELLED}` and **returns early during STREAMING**. The mixin docstring claims "During STREAMING, the block-level `_do_cycle_kind` handles the mutation" — but no path reaches `_do_cycle_kind`.

### Fix
Add explicit `action_*` aliases on the block. Bubbling to the panel does the wrong thing during STREAMING; the block must handle its own phase.

Diff at `_streaming.py:~1045` (just below the existing `_do_cycle_kind`):
```python
def action_cycle_kind(self) -> None:
    """TB3-3: Textual-resolved alias for the `t` binding (see BINDINGS)."""
    self._do_cycle_kind()

def action_kind_revert(self) -> None:
    """TB3-3: Textual-resolved alias for the `T` binding."""
    self._do_kind_revert()
```

If `_do_kind_revert` does not yet exist, factor the auto-revert path out of `_do_cycle_kind` so both bindings have a target.

Also: update `_ToolPanelKindMixin`'s docstring to match — the mixin no longer needs the "block handles streaming" claim; the block's `action_cycle_kind` is the streaming entry point, and the mixin is the post-completion entry point. Two non-overlapping action handlers, dispatched by Textual's bubble walk (block first, then panel).

**Note re ILBIND-1 (proposed at end):** the new gate would have caught this — `Binding("t", "cycle_kind", ...)` with no `action_cycle_kind` on `StreamingToolBlock` and no plausible bubble target during STREAMING.

### Tests (2)
- `test_streaming_block_t_binding_invokes_local_action` — focus a StreamingToolBlock, set `view.state=STREAMING`, simulate `Pilot.press("t")`; assert `block.view.user_kind_override` advanced. (Combine with TB3-2 fix so the swap actually completes; this is the integration test promised in the Summary.)
- `test_streaming_block_T_binding_reverts` — same setup with an override pre-set; press `Shift+T`; assert override cleared.

---

## TB3-4 [HIGH] `MCP_result_v4` emits `copy_json` action that is filtered out and has no handler

### Problem
`tool_result_parse.py:964` emits `Action("copy json", "j", "copy_json", …)`. `tool_panel/_footer.py:48-53` `_IMPLEMENTED_ACTIONS` does not include `"copy_json"`; there is no `action_copy_json` on ToolPanel; no `j` binding. `_rebuild_action_buttons` filters via `[a for a in actions_to_render if a.kind in _IMPLEMENTED_ACTIONS]`, so `copy_json` is dropped silently. MCP tool footers render with zero JSON-copy affordance and no keyboard shortcut.

### Fix
Three-line change:

1. `_footer.py:48-53` — add `"copy_json"` to `_IMPLEMENTED_ACTIONS`.
2. `tool_panel/_actions.py` (in the `ACTION_KIND_TO_PANEL_METHOD` mapping) — add `"copy_json": "action_copy_json"`.
3. `tool_panel/_actions.py` — define `action_copy_json`:
   ```python
   def action_copy_json(self) -> None:
       """TB3-4: copy the raw JSON payload for MCP results."""
       action = self._find_action_by_kind("copy_json")
       if action is None or not action.payload:
           return
       self._copy_to_clipboard(action.payload, "JSON copied")
   ```
4. `tool_panel/_core.py` `BINDINGS` — add `Binding("j", "copy_json", "Copy JSON", show=False)`. Match the existing `c` / `o` / `r` patterns.

### Tests (2)
- `test_mcp_footer_renders_copy_json_chip` — build an MCP `ResultSummaryV4` with `payload="{\"x\":1}"`; mount FooterPane; assert one `--action-chip` has `name="copy_json"` and label includes "json".
- `test_j_binding_copies_mcp_json` — same setup mounted in a focused ToolPanel; `Pilot.press("j")`; assert clipboard write occurred with the payload.

---

## TB3-5 [HIGH] Resolver `resolve()` drops listener notification on reason-only transitions

### Problem
`tool_panel/layout_resolver.py:348-355`:
```python
def resolve(self, inputs: LayoutInputs) -> DensityTier:
    decision = self.resolve_full(inputs)
    if decision.tier != self._tier:
        self._tier = decision.tier
        for fn in self._listeners:
            fn(decision)
    return decision.tier
```
A user-override → auto transition (or auto → error_override) can keep `tier` the same while changing `reason` from `"user"` to `"auto"`. `_publish_layout_axis` (the listener) writes `vs.density_reason` — that write is skipped entirely. The axis-bus invariant requires `density_reason` to stay paired with `density`.

Downstream impact: `density_flash_text` (`_core.py:118-130`) suppresses flashing when `reason != "auto"`. A stuck `"user"` reason silently suppresses legitimate auto-tier flashes after the user clears the override.

### Fix
Compare both `(tier, reason)` against a cached `_last_decision`. Listeners are already idempotent (no-op when tier unchanged), so over-notification is safe.

Diff:
```python
def resolve(self, inputs: LayoutInputs) -> DensityTier:
    decision = self.resolve_full(inputs)
    last = self._last_decision  # type: LayoutDecision | None
    changed = (
        last is None
        or last.tier != decision.tier
        or last.reason != decision.reason
    )
    if changed:
        self._tier = decision.tier
        self._last_decision = decision
        for fn in self._listeners:
            try:
                fn(decision)
            except Exception:
                _log.exception("layout_resolver listener raised")
    return decision.tier
```

Initialise `self._last_decision: LayoutDecision | None = None` in `__init__`. The `try/except` around `fn(decision)` is a defensive add — currently a single buggy listener kills the rest of the dispatch.

### Tests (2)
- `test_resolver_notifies_on_reason_only_change` — subscribe a counting listener; call `resolve(user_override=True, user_override_tier=DEFAULT)`; call `resolve(user_override=False)` (same tier, reason changes from `"user"` to `"auto"`); assert listener was invoked twice.
- `test_resolver_no_notify_on_identity_resolve` — call `resolve` twice with identical inputs; listener invoked once.

---

## TB3-6 [HIGH] `BodyPane.mount_static` breaks the `self._block` invariant

### Problem
`tool_panel/_footer.py:224-229`:
```python
def mount_static(self, widget: Widget) -> None:
    self.query("*").remove()
    self.mount(widget)
    self._err_body_locked = True
```
`query("*").remove()` detaches the StreamingToolBlock; `self._block` is **not cleared**. `_render_footer:558`, `_swap_renderer:299`, `recompute_aggregate`, and `copy_content` still walk `self._block` as if it were live. The detached block keeps its own 60Hz `_flush_pending` timer; `_cached_body_log` is a child of the detached block, so writes either fail or accumulate invisibly.

Combined with TB3-1 (`_is_unmounted` set permanently), the block becomes a leaked timer worker. The leak is one-per-errored-tool-call for the lifetime of the session.

### Fix
Close out the block cleanly inside `mount_static`:
```python
def mount_static(self, widget: Widget) -> None:
    """ER-3: bypass renderer pipeline — unmount existing children and mount widget verbatim."""
    if self._block is not None:
        _old_block = self._block  # TB3-6: capture before nulling
        try:
            _old_block.complete(duration="", is_error=True)
        except Exception:
            _log.exception("TB3-6: block.complete() during mount_static failed")
        try:
            _old_block.remove()
        except Exception:
            _log.exception("TB3-6: block.remove() during mount_static failed")
        self._block = None
        # Also null the parent's view of the block so _swap_renderer no-ops.
        parent = getattr(self, "parent", None)
        if parent is not None and getattr(parent, "_block", None) is _old_block:
            parent._block = None
    self.query("*").remove()
    self.mount(widget)
    self._err_body_locked = True
```

Note: the parent check must compare against `_old_block`, not `self._block` (which is already `None` at that point).

Add a defensive guard at the top of `_swap_renderer`:
```python
def _swap_renderer(self, ...):
    if self._err_body_locked:
        return  # TB3-6: don't disturb err-locked body
```

### Tests (2)
- `test_mount_static_stops_block_timers` — mount ToolPanel with a streaming block; spy on `block.complete` and `block._render_timer.stop`; call `body_pane.mount_static(StderrTailWidget(...))`; assert `complete` invoked once and `_block is None` after.
- `test_swap_renderer_no_op_when_err_locked` — set `_err_body_locked=True`; call `_swap_renderer(...)`; assert no widget mount occurred.

---

## TB3-7 [HIGH] `ChildPanel.compose` skips header lift — density swap destroys the header

### Problem
`ToolPanel.compose` (`tool_panel/_core.py:284-292`) lifts the header out of the inner block via `self._block._header_lifted = True; yield header`, so it survives `apply_density` block replacement. `ChildPanel.compose` (`tool_panel/_child.py:39-45`) overrides and never lifts:
```python
def compose(self) -> ComposeResult:
    self._body_pane = BodyPane(self._block, category=self._category)
    self._footer_pane = FooterPane()
    self._hint_row = Static("", classes="--focus-hint")
    yield self._body_pane
    yield self._footer_pane
    yield self._hint_row
```
The header stays inside the block (`_block.compose` yields it because `_header_lifted` is False). On any `replace_body_widget` or `query("*").remove()` (density compact), the header — carrying tool name, duration, gutter glyph — disappears.

### Fix
Mirror the lift block at the top of `ChildPanel.compose`:
```python
def compose(self) -> ComposeResult:
    header = getattr(self._block, "_header", None)
    if header is not None:
        self._block._header_lifted = True
        yield header
    self._body_pane = BodyPane(self._block, category=self._category)
    self._footer_pane = FooterPane()
    self._hint_row = Static("", classes="--focus-hint")
    yield self._body_pane
    yield self._footer_pane
    yield self._hint_row
```

`ChildPanel.on_mount` already mutates `_block._header._is_child = True` (`_child.py:49-52`), so the header DOM target stays consistent post-lift.

### Tests (1)
- `test_child_panel_header_survives_density_swap` — mount a ChildPanel; capture `header_id = id(panel._block._header)`; call `panel._body_pane.apply_density(DensityTier.COMPACT)`; assert the header widget with that id is still mounted and reachable via `panel.query_one("ToolHeader")`.

---

## TB3-8 [MED] `BodyPane.__init__(block=None)` allowed but `compose` contract is murky

### Problem
`tool_panel/_footer.py:152-159,220-222`. `BodyPane.__init__(block=None, category=None, ...)` accepts no-block construction. When `block` is None but `category` is not, `_renderer` initialises but `compose` yields nothing. `_mount_body_with_deadline:290` checks `if self._block is not None and not getattr(self._block, "is_attached", True)` — with `_block=None`, the branch is skipped → the renderer-built widget mounts unconditionally. Two rapid `apply_density` calls can mount two widgets.

### Fix
Document the no-block contract and enforce at `apply_density` entry:
```python
def apply_density(self, tier: "object") -> None:
    if self._err_body_locked:
        return
    if self._renderer is None:
        return
    # TB3-8: when block is None (renderer-driven body), enforce single-widget invariant.
    if self._block is None and self.children:
        self.query("*").remove()
    ...
```

Lower-impact change than rejecting `block=None`; preserves the error-only construction path.

### Tests (1)
- `test_bodypane_no_block_apply_density_idempotent` — construct `BodyPane(block=None, category=ToolCategory.SHELL)`; call `apply_density(DEFAULT)` twice; assert exactly one child mounted.

---

## TB3-9 [MED] `DiffAffordance` is dead code — mounted in every FooterPane, `set_diff` never called

### Problem
`diff_affordance.py:1-50`; mounted at `tool_panel/_footer.py:533,537`. `set_diff(added, removed)` is the only state-changing entry. Grep across `hermes_cli/tui/` finds zero non-test callers. The widget mounts (display:none) in every FooterPane — compose-time cost for a no-op. Maintenance trap.

### Fix
**Delete the widget and its mount points.** v4 already shows diff stats in the header (per Spec BTH-1 / project_bth_browser_tool_headers and the v4 result summary header line); the `╰→ diff +N −N` connector advertised by older docs is superseded.

1. Delete `hermes_cli/tui/diff_affordance.py`.
2. Remove the two mount lines in `tool_panel/_footer.py:533,537`.
3. Remove `DiffAffordance` from any `__init__.py` re-exports.
4. Update any test that imports `DiffAffordance` (`tests/tui/test_diff_affordance.py` if present).

If the v3 connector treatment is still wanted, that is a separate spec — not this one.

### Tests (1)
- `test_no_diffaffordance_in_footer` — mount FooterPane for a diff-tool result; assert `len(footer.query("DiffAffordance")) == 0` (or import-fails as proof of deletion).

---

## TB3-10 [MED] Duplicate `skill` entry in `_SEED_SPECS`

### Problem
`tool_category.py:539,543`. Two identical `ToolSpec(name="skill", ...)` rows. `_install_seed_specs` uses `setdefault`, so the second is dropped. Currently masked by identity; future edits will diverge silently.

### Fix
Delete the duplicate row. Add a uniqueness assert immediately before `_install_seed_specs()` executes:
```python
_seed_names = [s.name for s in _SEED_SPECS]
assert len(set(_seed_names)) == len(_seed_names), (
    f"TB3-10: duplicate ToolSpec names in _SEED_SPECS: "
    f"{[n for n in _seed_names if _seed_names.count(n) > 1]}"
)
```

### Tests (1)
- `test_seed_specs_unique_names` — `assert len({s.name for s in _SEED_SPECS}) == len(_SEED_SPECS)`.

---

## TB3-11 [MED] `VISION` category has no v4 parser — falls through to `generic_result_v4`

### Problem
`tool_result_parse.py:1119-1131` `_V4_PARSERS` maps file/shell/code/search/web/agent/mcp/unknown. `tool_category.py:23-32` defines `ToolCategory.VISION`; seed specs `vision`, `vision_analyze`, `view_image`, `analyze_image` (`tool_category.py:544-547`) all classify as VISION. `parse()` looks up `ctx.spec.category.value == "vision"` → not present → falls through to `generic_result_v4`. Vision tools lose media-artifact extraction (`MEDIA:` lines) and the "open image" affordance.

### Fix
Two acceptable shapes; pick (a) for surgical scope:

(a) Alias VISION to the code parser, which already extracts `MEDIA:` lines:
```python
_V4_PARSERS: dict[str, Callable[[ParseContext], ResultSummaryV4]] = {
    "file": file_result_v4,
    "shell": shell_result_v4,
    "code": code_result_v4,
    "vision": code_result_v4,   # TB3-11
    ...
}
```

(b) Write a dedicated `vision_result_v4` that wraps `_extract_media_artifacts` and emits an image-first primary line.

(a) is one line, no new functions; (b) is the right answer if vision-specific affordances diverge later. **Do (a)** — minimum code that solves the problem (Rule 2).

### Tests (1)
- `test_vision_result_v4_extracts_media_artifact` — build `ParseContext(spec=ToolSpec(name="view_image", category=VISION), raw_result="MEDIA: /tmp/x.png\n")`; call `parse(ctx)`; assert `result.artifacts` contains an image artifact pointing at `/tmp/x.png`.

---

## TB3-12 [MED] `_group_header_stats.terminal_stats` is dead code

### Problem
`tool_blocks/_group_header_stats.py:15-19`. Module exports `terminal_stats()` and `_clock_hhmm()`; zero importers across `hermes_cli/tui/`. `GroupHeader.render` (`tool_group.py:260-301`) builds its own stats inline.

### Fix
**Delete the file.** If any test imports it, delete that test too. The live path (`tool_group.py:260-301`) is the canonical implementation; nothing to wire.

### Tests (1)
- `test_group_header_stats_deleted` — `import hermes_cli.tui.tool_blocks._group_header_stats` raises `ModuleNotFoundError` (proof of deletion).

---

## TB3-13 [MED] `_RENDERER_KIND_TO_RESULT_KIND` collapses JSON/TABLE/etc. to PLAIN

### Problem
`tool_blocks/_streaming.py:1110-1113`. `_auto_renderer_kind` reads `renderer_cls.kind.value` (a `ResultKind` from `body_renderers/base.py:19`) and matches against `RendererKind.value` strings. `RendererKind` has only `DIFF / CODE / PLAIN` — any other `ResultKind` (TEXT, JSON, TABLE, LOG, SEARCH, EMPTY) silently collapses to PLAIN. Shift+T "revert to auto" therefore lands on PLAIN for tools whose classifier picked JSON/TABLE/etc., losing the structured renderer.

### Fix
Expand `RendererKind` (the enum lives in `hermes_cli/tui/body_renderers/__init__.py`, imported into `_streaming.py` from there) to mirror `ResultKind`, OR add a richer mapping table:
```python
_RESULT_KIND_TO_RENDERER_KIND: dict[ResultKind, RendererKind] = {
    ResultKind.DIFF: RendererKind.DIFF,
    ResultKind.CODE: RendererKind.CODE,
    ResultKind.JSON: RendererKind.JSON,    # add enum member
    ResultKind.TABLE: RendererKind.TABLE,  # add enum member
    ResultKind.LOG: RendererKind.LOG,      # add enum member
    ...
}
```

If the enum is part of an external contract (HintBar chip label rendering), prefer the mapping-table fix and keep `RendererKind` minimal — emit the mapped value at the chip-display layer with `ResultKind` as the source of truth.

### Tests (1)
- `test_auto_renderer_kind_preserves_json` — set `view.kind=ClassificationResult(ResultKind.JSON, ...)` and a JSON body payload; call `_auto_renderer_kind`; assert returned kind matches JSON, not PLAIN.

---

## TB3-14 [MED] `_err_body_locked` has no unlock path — successful retry stays pinned to err widget

### Problem
`tool_panel/_footer.py:224-244`. `mount_static` sets `_err_body_locked=True`; `apply_density` correctly bails when locked. But `_renderer` is preserved (so renderer.kind reads stale), and there is no unlock path. Once locked, the panel is permanently pinned to the err widget even if the view transitions back to STREAMING / STARTED on a retry.

### Fix
Unlock when the view re-enters a non-error phase. Cleanest hook: `ToolPanel._on_view_state_change` (or whatever signal handler routes phase transitions). Add:
```python
def _unlock_err_body(self) -> None:
    """TB3-14: clear err-body lock when view transitions back to streaming."""
    bp = self._body_pane
    if not getattr(bp, "_err_body_locked", False):
        return
    bp._err_body_locked = False
    bp.query("*").remove()  # drop the stderr widget
    bp._renderer = None     # force rebuild
    # Caller is responsible for re-running apply_density / renderer rebuild.
```
Call from the view-state transition handler whenever `new_state in {STARTED, STREAMING}` and `old_state in {ERROR, CANCELLED}`.

### Tests (1)
- `test_err_lock_clears_on_retry` — apply ERROR → lock asserted; transition view to STREAMING; assert `_err_body_locked` is False and body_pane children include the new streaming block.

---

## TB3-15 [MED] `browser_*` tools route through `web_result_v4` and lose useful summary

### Problem
`tool_category.py:548-557` — all browser specs `category=WEB`. `tool_result_parse.py:747-848` `web_result_v4` expects HTTP wire format (`HTTP/x.x 200`). Browser results are typically JSON or text → `_parse_http_response` returns `(None, None, None)` → fallback `f"✓ {size_str}"` with raw byte count. No browser-specific affordances (no "open snapshot", no DOM-text chip).

The Spec BTH-1 (`project_bth_browser_tool_headers`, 2026-05-10) wired `render_header=True` on these specs — the right header treatment — but the parse path was not updated to match.

### Fix
Add a tool-name dispatch inside `web_result_v4` rather than a new category (avoids re-classifying all browser tools). Use `parse_mcp_name` to canonicalise then branch on `tool_short`:
```python
def web_result_v4(ctx: ParseContext) -> ResultSummaryV4:
    short = parse_mcp_name(ctx.spec.name).tool_short if "__" in ctx.spec.name else ctx.spec.name
    if short.startswith("browser_"):
        return _browser_result_v4(ctx, short)
    ...existing HTTP path...

def _browser_result_v4(ctx: ParseContext, short: str) -> ResultSummaryV4:
    # Parse JSON envelope; pull url + screenshot_path; emit artifacts.
    ...
```

`_browser_result_v4` should:
- Extract `url` from JSON envelope; primary line: `f"→ {url}"` or similar.
- Detect `screenshot_path` / `image_path` keys → emit `image` artifact + `open_first` action.
- For `browser_snapshot`, route DOM text through `_make_copy_body`.

The existing `_render_text_snapshot` (spec BRF-1, project_brf1_snapshot_hardening) handles snapshot rendering; reuse it.

### Tests (2)
- `test_browser_snapshot_emits_url_primary` — `ParseContext(spec=ToolSpec(name="browser_snapshot", category=WEB), raw_result='{"url":"https://x","screenshot_path":"/tmp/s.png"}')`; assert primary mentions `https://x` and artifacts contains an image artifact for `/tmp/s.png`.
- `test_browser_click_routes_to_browser_parser` — same construction for `browser_click`; assert the browser branch was taken (not the HTTP fallback).

---

## TB3-16 [MED] `_keystroke_log._append` does not create parent dir → log flooded with warnings

### Problem
`tool_panel/_keystroke_log.py:110-117`. `path.open("a", …)` fails with `FileNotFoundError` if `~/.hermes/` does not exist. The except logs a warning. `ENABLED` is True at module import; `record()` runs on every keypress via `ToolPanel.on_key`. Fresh installs flood the app log until session_state creates the dir on first save.

### Fix
Create parent dir once, cache the success:
```python
_DIR_ENSURED: bool = False

def _append(line: str) -> None:
    global _DIR_ENSURED
    if not _DIR_ENSURED:
        try:
            _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            _DIR_ENSURED = True
        except Exception:
            _log.exception("TB3-16: keystroke_log mkdir failed")
            return
    try:
        with _LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        _log.exception("keystroke_log: write failed")
```

The `_DIR_ENSURED` flag means we only mkdir once per process; subsequent keystrokes are zero syscalls beyond the open+write.

### Tests (1)
- `test_keystroke_log_creates_parent_dir` — monkeypatch `_LOG_PATH` to `tmp_path / "fresh" / "keystrokes.log"` (parent does not exist); call `record(...)` twice; assert file exists, contains both records, and `_DIR_ENSURED is True`.

---

## TB3-17 [LOW] `_strip_truncation_hint` only applied by search/generic parsers

### Problem
`tool_result_parse.py:632-643`. `_TRUNC_HINT_RE` is consumed by `search_result_v4` and `generic_result_v4`. Shell/code/mcp results containing the same `[Hint: Results truncated. Use offset=…]` text get the marker in `stderr_tail` / `_make_copy_body` verbatim, polluting visible output.

### Fix
Apply the strip in the shared `_raw_str` normalisation path (or at the top of `parse()`), so all per-category formatters see hint-free text.

```python
def parse(ctx: ParseContext) -> ResultSummaryV4:
    ctx.raw_result = _strip_truncation_hint(ctx.raw_result or "")
    ...existing dispatch...
```

### Tests (1)
- `test_truncation_hint_stripped_for_shell` — `ParseContext(spec=shell_spec, raw_result="...[Hint: Results truncated. Use offset=10]")`; assert the hint does not appear in `result.stderr_tail` or any copy body.

---

## TB3-18 [LOW] `tools_overlay.on_mount` async/sync mismatch with `ModalOverlayMixin`

### Problem
`tools_overlay.py:413-419`. `async def on_mount` calls `super().on_mount()` without `await`. If `ModalOverlayMixin.on_mount` is a coroutine, the returned coroutine is never awaited (silent — only GC warns). The narrow-terminal early-return then calls `self.dismiss_overlay()` which may run before `super().on_mount()` has fully completed, leaving `_modal_stack` imbalanced.

### Fix
Inspect `ModalOverlayMixin.on_mount` signature; the spec-10 audit recorded it as plain (`overlays/_modal_mixin.py:77, sync`). If sync: the missing `await` is fine but indicates fragile coupling — add a comment. If async (post-spec-10 churn): `await super().on_mount()`.

Concrete diff (defensive — works in both cases):
```python
async def on_mount(self) -> None:
    result = super().on_mount()
    if asyncio.iscoroutine(result):
        await result
    if self.size.width < _MIN_TOOLS_OVERLAY_WIDTH:
        self.call_after_refresh(self.dismiss_overlay)  # defer dismiss past mount
        return
    ...rest...
```

`asyncio` is already imported at the top of `tools_overlay.py` (line 10) — no new import required. `call_after_refresh` for `dismiss_overlay` defers the pop past the current mount cycle, fixing the modal stack imbalance regardless of super() type.

### Tests (1)
- `test_tools_overlay_narrow_terminal_dismisses_cleanly` — push a ToolsOverlay onto a 30-col app; assert no exception and `app._modal_stack` is empty after mount completes.

---

## TB3-19 [LOW] `_render_timer` reassignment leaks managed-timer registry entries

### Problem
`_streaming.py:342-348` (in `append_line`) and `:722-731` (in `_flush_pending`). Both paths stop the existing timer and assign a new one via `self._register_timer(self.set_interval(...))`. `ManagedTimerMixin._register_timer` appends to a list; the stopped timer is never deregistered. On `on_unmount`, `_stop_all_managed` iterates and re-stops both (harmless), but the list grows on every speed transition. Blocks that toggle 60/10 Hz on slow networks accumulate dead handles.

### Fix
Add `_replace_timer(old, new)` to `ManagedTimerMixin`:
```python
def _replace_timer(self, old: "Timer | None", new: "Timer") -> "Timer":
    if old is not None:
        try:
            old.stop()
        except Exception:
            _log.exception("ManagedTimerMixin._replace_timer: old.stop failed")
        try:
            self._managed_timers.remove(old)
        except ValueError:
            pass
    self._managed_timers.append(new)
    return new
```

Use at both `_streaming.py` callsites:
```python
self._render_timer = self._replace_timer(
    self._render_timer,
    self.set_interval(1 / 60, self._flush_pending),
)
```

### Tests (1)
- `test_replace_timer_deregisters_old` — mount a widget that uses ManagedTimerMixin; register a timer, then call `_replace_timer(old, new)` 100 times; assert `len(self._managed_timers) == 1`.

---

## TB3-20 [LOW] `_STREAMING_ERR_RE` line-anchored — prefixed error lines miss the match

### Problem
`tool_group.py:62-65`. The regex requires the line to START with `Error|error|Traceback|FATAL|Exception`. Shell scripts that emit `[STDERR] Error: ...` or `2026-05-14 13:00:00 [ERROR] ...` don't match.

### Fix
Switch to `re.search` and tighten the alternation slightly so it still rejects "Errors:" mid-prose:
```python
_STREAMING_ERR_RE = re.compile(
    r"(?:^|\W)(Error|error|Traceback|FATAL|Exception)(?:\W|:|$)"
)
```

Use `_STREAMING_ERR_RE.search(plain)` at the existing call site (per audit, `_streaming.py:351`).

### Tests (1)
- `test_streaming_err_re_matches_prefixed_line` — `_STREAMING_ERR_RE.search("[STDERR] Error: boom")` is truthy; `.search("Errors are common")` is falsy.

---

## Invariant gate — ILBIND-1

### Rationale
TB3-3 is a class of bug: a widget declares a `Binding(key, action_name, ...)` but defines no `action_<action_name>` method, *and* the bubble target either doesn't exist or refuses the call during the relevant phase. AST-detectable.

### Gate
File: `tests/tui/test_il_bind_1_action_resolution.py`. AST-scan all classes in `hermes_cli/tui/**/*.py` with a `BINDINGS` class attribute:

1. For each `Binding(key, action, ...)`:
   - The action string is the method-name suffix (e.g. `"cycle_kind"` → `action_cycle_kind`).
   - Resolve: walk the class's MRO **restricted to DOMNode subclasses** (mixins not derived from DOMNode are invisible to Textual binding dispatch — see `feedback_textual_mixin_bindings_invisible.md`).
   - If no DOMNode-derived class in MRO defines `action_<name>`, AND the widget is not in the allowlist (e.g. widgets that explicitly forward to parent panel via documented `BINDINGS_GROUP_FORWARDS`), the test fails with the action name and class.

2. Exemption: a class-level comment `# il-bind-1-exempt: <reason>` adjacent to the BINDINGS list opts out.

Skeleton:
```python
def test_il_bind_1_every_binding_has_action():
    failures = []
    for cls in _all_widget_classes():
        bindings = getattr(cls, "BINDINGS", None) or []
        for b in bindings:
            action = b.action if hasattr(b, "action") else b[2]
            if not _resolves_via_dom_mro(cls, f"action_{action}"):
                failures.append(f"{cls.__module__}.{cls.__name__}: BINDINGS({action}) → no action_{action} in DOM-visible MRO")
    assert not failures, "\n".join(failures)
```

The TB3-3 fix lands `action_cycle_kind` / `action_kind_revert` aliases on `StreamingToolBlock`, so this gate will pass after that fix.

---

## Implementation order

**Phase 1 — HIGH cluster (single coordinated patch).**
TB3-1 + TB3-2 + TB3-3 in one commit. Integration test (`test_streaming_block_t_binding_invokes_local_action` + density toggle) exercises all three. Land ILBIND-1 gate in the same commit so the wiring is self-policing going forward.

**Phase 2 — remaining HIGH.**
TB3-4 (copy_json wiring), TB3-5 (resolver reason notify), TB3-6 (mount_static block cleanup), TB3-7 (ChildPanel header lift). Each independent; ordering by dependency: TB3-6 before TB3-14 since the unlock path (TB3-14) builds on the close-out logic.

**Phase 3 — MED.**
TB3-8 (BodyPane no-block contract), TB3-9 (delete DiffAffordance), TB3-10 (seed-spec uniqueness assert), TB3-11 (VISION → code parser alias), TB3-12 (delete dead module), TB3-13 (renderer-kind mapping), TB3-14 (err lock unlock path), TB3-15 (browser parser branch), TB3-16 (keystroke_log mkdir).

**Phase 4 — LOW.**
TB3-17 (truncation-hint strip), TB3-18 (overlay async/sync), TB3-19 (managed-timer replace helper), TB3-20 (err regex search).

Phase 1 unblocks the user-facing freeze + dead-keyboard regression. Phases 2–4 may ship across separate commits within the same PR.
