# v5 Tool blocks audit — survivors after Spec 21 + Spec 27 + convergence

Scope: `hermes_cli/tui/tool_blocks/`, `hermes_cli/tui/tool_panel/`, `tool_blocks/_shared.py`, `tool_group.py`, `sub_agent_panel.py`, `body_renderers/{browser_*,fallback,_result_filter,empty,base,streaming}.py`, `services/tools.py` axis surface. Baseline: HEAD `28028b57b` (feat/textual-migration). Spec 21 (TB3-1..20), Spec 27 (TB4-1..18) and the convergence merge are presumed live; only new/regressed issues are listed. TB5-N numbering.

**Counts:** HIGH=6, MED=8, LOW=4 (18 total)

## Findings

### TB5-1 [HIGH] Kind-cycle ordering disagrees in three places — mid-stream cycle, post-stream cycle, and hint label all use different sequences
**Files:**
- `tool_blocks/_streaming.py:1074` — `kinds = list(RendererKind)` → `DIFF, CODE, PLAIN, JSON, TABLE, LOG` (six RendererKind enum order; mid-stream `t`)
- `tool_panel/_actions.py:22-32` `_build_cycle_kinds()` → `(None, CODE, DIFF, SEARCH, LOG, JSON, TABLE)` (seven ResultKind values; post-stream `t` via `_ToolPanelKindMixin.action_cycle_kind` at line 1012-1016)
- `tool_panel/_actions.py:647` `_next_kind_label` cycle constant → `(None, CODE, JSON, DIFF, TABLE, LOG, SEARCH)` (used by the hint row label `("t", f"as {next_label}")` at line 746)

**Why it bites:** Three different orderings for the same user action. Concretely:
1. User cycles `t` mid-stream and lands on `DIFF` (RendererKind.DIFF in `_do_cycle_kind` writes ResultKind.DIFF via `_RENDERER_KIND_TO_RESULT_KIND`).
2. Stream completes. User presses `t` again. Panel-side `_next_kind(ResultKind.DIFF)` returns `SEARCH` (panel cycle).
3. The hint-row "as <next>" label says `JSON` (third cycle).
   The displayed next-kind doesn't match the actual landing kind and post-stream cycling resumes from a different ordering than the user was navigating.

`_next_kind_label` and `_build_cycle_kinds` even disagree on whether `SEARCH` is the next-after-CODE or the last entry. Pure UX disaster vector — last touched in two independent edits.

**Fix sketch:** One canonical cycle constant in `tool_payload.py` or `body_renderers/__init__.py`; both `_next_kind_label` and `_build_cycle_kinds` import it; `_do_cycle_kind` maps RendererKind→ResultKind through it and follows the same order.
**Test sketch:** `assert _build_cycle_kinds()[1:] == _next_kind_label_cycle[1:]` (drop the leading None vs auto sentinel). Drive a 2-step cycle through both code paths; assert the second landing kind is identical.

---

### TB5-2 [HIGH] `FooterPane._render_footer` still gates action chips on stale `_block._completed` read
**File:** `tool_panel/_footer.py:601-605, 633`
```python
_block = getattr(getattr(self, "parent", None), "_block", None)
_is_streaming = (
    _block is not None and
    getattr(_block, "_completed", True) is False
)
...
self._rebuild_action_buttons(summary, actions_to_render if not _is_streaming else [])
```
**Why it bites:** TB4-14 introduced an explicit `_is_streaming` flag set/cleared by the panel axis watcher (`_core.py:402-405`) and `_refresh_visibility` correctly uses it. `_render_footer` was missed in that sweep. After `mount_static` nulls `parent._block = None` (`_footer.py:243`), this local `_is_streaming` becomes False (because `_block is None`) — so for ERROR mount-static the actions render, but for a real post-stream completion the result is correct only by accident. Worse: after Spec 21 TB3-6 sequence (`_block` nulled on ERROR), action chips for a panel that **was** streaming and is now ERROR will diverge from `_refresh_visibility`'s gating. Two writers / two sources of truth for "is streaming" within the same widget.
**Fix sketch:** Replace lines 601-605 with `_is_streaming = bool(self._is_streaming)` and remove the `_block`-walk fallback. Single source of truth.
**Test sketch:** Panel transitions STREAMING → mount_static(error widget) → `_render_footer` invoked; assert actions are rendered (not gated by streaming). Then panel STREAMING with `_is_streaming=True`; assert actions list is empty.

---

### TB5-3 [HIGH] `BodyPane.mount_static` posts `BlockRemoved` but `tool_call_id` is the OLD streaming block's id, not panel's, so on_block_removed prunes the wrong entry
**File:** `tool_blocks/_shared.py:149-157` + `tool_panel/_footer.py:227-252` + `tool_panel/_core.py:420-424`
```python
# _footer.py:230
_replaced_tc_id = getattr(_old_block, "_tool_call_id", None)
...
self.post_message(BlockRemoved(tool_call_id=_replaced_tc_id))

# _core.py:420
def on_block_removed(self, message: "Any") -> None:
    tc_id = getattr(message, "tool_call_id", None)
    if tc_id is not None:
        self._slow_renderer_classes_by_block.pop(tc_id, None)
```
**Why it bites:** `_slow_renderer_classes_by_block` is keyed by `_get_block_id()` which prefers `view.tool_call_id` (the **panel's** view-state tool_call_id), **not** the block's `_tool_call_id`. Two scenarios:

1. Streaming block tool_call_id is None (test stub) → no eviction.
2. Block's `_tool_call_id` differs from `view.tool_call_id` (e.g. block was preview-mounted with a transient gen-index id, view later took over with a real tool_call_id) → `pop(_old_block_tcid)` is a miss, entry leaks.

The slow-renderer registry can accumulate stale entries across many ERROR mount_static events; eventually hits the 64-cap eviction (`_SLOW_RENDERER_CACHE_MAXSIZE`) and oldest *valid* entries get evicted before the stale ones.

**Fix sketch:** In `mount_static`, capture the panel's `view.tool_call_id` (via `parent._view_state.tool_call_id`) instead of the block's `_tool_call_id`. Both keys must use `_get_block_id()`'s resolution rules.
**Test sketch:** Mount panel with view.tool_call_id="abc", block._tool_call_id=None; tag panel slow with `{type}`; trigger mount_static; assert `_slow_renderer_classes_by_block.get("abc")` is now empty.

---

### TB5-4 [HIGH] `_apply_layout` writes density axis but never re-runs `_lookup_view_state` after view-state attaches — TBM-5 replay path drops the CSS class state
**File:** `tool_panel/_core.py:506-515` (`_replay_pending_layout`)
```python
def _replay_pending_layout(self, vs: "Any") -> None:
    while self._pending_layout_decisions:
        decision = self._pending_layout_decisions.pop(0)
        self._publish_layout_axis(vs, decision)
```
**Why it bites:** Replay only re-fires the axis bus write (`set_axis(vs, "density", decision.tier)` and `density_reason`). It does NOT re-run the CSS class toggle, footer visibility update, body pane apply_density, or reactive `density`/`collapsed` assignments. Those side-effects happened at queue time (`_apply_layout` lines 543-602) against a panel that didn't yet have a view — fine for CSS/reactives, but axis watchers (e.g. `_on_view_axis_change`) registered AFTER view-state attaches do NOT receive the historical density writes. A late axis watcher (`_attach_axis_watcher` at line 487) registers and immediately misses every prior density transition.

Concretely: tier flapped `DEFAULT → COMPACT → DEFAULT` before view-state arrived. Replay fires three set_axis calls so watchers see them, but each watcher run also assumes `_publish_layout_axis` is the **single** path that mirrors to UI — and that path is bypassed during replay. Watchers that read `vs.density` directly are correct; watchers that expect to observe each transition see a compressed history that doesn't match the live UI state at watcher-attach time.

**Fix sketch:** Replay only the LAST pending decision (consume queue, take final); or fire watchers manually for each intermediate transition with the documented old→new pair.
**Test sketch:** Queue three decisions with tiers DEFAULT/COMPACT/HERO. Wire view. Replay. Assert watcher saw exactly one transition (DEFAULT → HERO) OR all three.

---

### TB5-5 [HIGH] `StreamingToolBlock.complete()` calls `_dismiss_skeleton()` BEFORE `_stop_all_managed()` — re-entrant timer iteration risk
**File:** `tool_blocks/_streaming.py:496-506`
```python
def complete(self, duration: str, is_error: bool = False) -> None:
    if self._completed: return
    self._completed = True
    ...
    self._dismiss_skeleton()       # ← calls _deregister_timer for two entries
    self._stop_all_managed()       # ← iterates _managed_timers
    self._render_timer = None
```
`_dismiss_skeleton` (line 447-466) calls `_deregister_timer(timer)` and `_deregister_timer(pulse)`, both of which mutate `_managed_timers`. Immediately after, `_stop_all_managed` iterates that same list. The fix relies on `_deregister_timer` having removed entries cleanly before the iteration starts — but `_register_timer`/`_deregister_timer` is implemented as a plain list (per `managed_timer_mixin.py`); if `_dismiss_skeleton` ever sets `_skeleton_timer` to a one-shot that **fires** between line 504 and line 506, the fired callback (`_maybe_mount_skeleton`) reads `_completed=True` and returns — but if it had reached `self.mount(...)` it would race with `_stop_all_managed`. Plus the inline ordering documents a contract ("dismiss skeleton → then stop timers") that's actually inverted from the safer order ("stop all → then dismiss visible widget"). Maintenance trap.

**Why it bites:** Latent today (synchronous list mutation by `_deregister_timer` is safe). One async refactor of `_deregister_timer` (e.g. to scheduled cleanup) reintroduces a race where the skeleton mount fires after `_stop_all_managed` already snapshotted the list.
**Fix sketch:** Swap order: `self._stop_all_managed()` first, then `self._dismiss_skeleton()` to unmount the visual. Or: dismiss-then-stop is intentional → add a comment + an `assert self._skeleton_timer is None` after the dismiss to document the contract.

---

### TB5-6 [HIGH] `_update_kind_from_classifier` runs on a panel whose `_block` was nulled by `mount_static` — writes `view.kind` from empty output
**File:** `tool_panel/_completion.py:198-238` invoked from `set_result_summary` at line 548.
```python
def _update_kind_from_classifier(self, line_count: int) -> None:
    ...
    block = self._block
    if block is not None:
        _untrunc = getattr(block, "_renderer_output_raw", None)
        if _untrunc: output_raw = _untrunc
        else:
            for attr in ("_all_plain", ...):
                lines = getattr(block, attr, None)
                ...
    payload = ToolPayload(..., output_raw=output_raw, ...)  # output_raw="" when block is None
    result = classify_content(payload)
    ...
    _set_axis(view, "kind", result)        # writes view.kind based on ""
    self._maybe_swap_renderer(result, payload)
```
**Why it bites:** When `set_result_summary` is called on a panel that already underwent `mount_static` (ERROR path nulls `self._block = None` per `_footer.py:243`), the classifier runs on **empty** content and writes `view.kind = ClassificationResult(kind=TEXT, ...)` regardless of the actual original output. Downstream `_maybe_swap_renderer` then bails on TEXT (line 360-361), but the bad `view.kind` value persists. Any subsequent action (e.g. user pressing `t` post-error) reads this stale TEXT kind.

**Fix sketch:** Early-return from `_update_kind_from_classifier` when `self._block is None` OR when `view.state == ToolCallState.ERROR`. The view-state ERROR path already has its own pick_err_body_widget rendering; classification is meaningless.
**Test sketch:** Panel.mount_static(stderr); panel.set_result_summary(error_summary); assert view.kind is None (unchanged from pre-error).

---

### TB5-7 [MED] `streaming_kind_hint` axis is dead — only writer is a "clear to None" path; no producer ever sets it to a non-None value
**Files:**
- `services/tools.py:97,133,283` — axis declared, default None, only cleared to None.
- `body_renderers/base.py:222`, `body_renderers/code.py:63`, `body_renderers/diff.py:386`, `body_renderers/json.py:97` — classmethod `streaming_kind_hint(first_chunk)` defined per renderer.
- `tool_blocks/_header.py:251` — header reads/displays it; lines 258-260, 273-274 clear it defensively.

**Why it bites:** Nothing in the production path calls any renderer's `streaming_kind_hint(first_chunk)` and writes the result to `view.streaming_kind_hint`. The SLR-3 feature (per-kind glyph during STREAMING) is fully wired on the read side and dead on the write side. The axis still consumes a frozenset slot in `_AXIS_FIELDS` and validates via `__setattr__`. Maintenance debt — looks live, isn't.

**Fix sketch:** Either (a) wire the missing writer in `_streaming.py.append_line` on the first chunk (call `renderer_cls.streaming_kind_hint(first_chunk)` and `set_axis(view, "streaming_kind_hint", result)`) — making the feature live; or (b) delete the axis field, the classmethod stubs, the header watcher branch, and the SLR-3 clear in `_set_view_state`.

---

### TB5-8 [MED] `_dismiss_skeleton`'s `_deregister_timer` only runs when timer object is not-None — leaves the post-fire one-shot entry leaked
**File:** `tool_blocks/_streaming.py:452-461`
```python
timer = getattr(self, "_skeleton_timer", None)
if timer is not None:
    self._deregister_timer(timer)
    self._skeleton_timer = None
```
**Why it bites:** `_maybe_mount_skeleton` (line 385-416) is the one-shot that fires the skeleton-delay timer. Line 387 sets `self._skeleton_timer = None` **before** the timer's actual underlying handle is dereg'd from `_managed_timers`. Subsequently `_dismiss_skeleton` sees `self._skeleton_timer is None` and never calls `_deregister_timer` for the now-stopped-by-textual one-shot. `_managed_timers` grows by one entry per skeleton-fired block.

TB4-15's fix (Spec 27) addressed the `_skeleton_pulse_timer` registration leak — but `_skeleton_timer` (the delay one-shot) was missed.

**Fix sketch:** In `_maybe_mount_skeleton`, before nulling, `self._deregister_timer(self._skeleton_timer)`. Mirror the pattern at line 414-416 where `_skeleton_pulse_timer` is registered through `_register_timer`.

---

### TB5-9 [MED] `set_user_kind_override` `source_widget` parameter is accepted but documented as "ignored" — every caller still passes it, masking dead-arg drift
**File:** `services/tools.py:207-215`
```python
def set_user_kind_override(view, value, *, source_widget=None) -> None:
    # source_widget accepted for backward compatibility but ignored — header
    # refresh is now driven by the axis watcher ...
    set_axis(view, "user_kind_override", value)
```
All four callers (`_streaming.py:1096`, `_actions.py:888, 1015, 1023`) still pass `source_widget=self`. The kw is a vestigial limb. A future maintainer reading the call site reasonably expects `source_widget` to MATTER for routing/identity — they'd be wrong.
**Fix sketch:** Delete the kwarg from the signature; update the four call sites. Or document the deprecation timeline in the docstring.

---

### TB5-10 [MED] `ChildPanel` creates `_collapsed_strip` but never yields it; inherited `_refresh_collapsed_strip` has a guard but downstream `action_*` paths don't
**File:** `tool_panel/_child.py:51-52` + `tool_panel/_completion.py:103-104`
```python
# _child.py
from hermes_cli.tui.tool_panel._footer import _CollapsedActionStrip
self._collapsed_strip = _CollapsedActionStrip()  # created — but never yielded
```
TB4-11 fix added the `if not strip.is_mounted: return` guard in `_refresh_collapsed_strip`. But the widget is **constructed** (allocates DOM identity, IDs, CSS classes) every time a ChildPanel is created, only to be immediately abandoned and garbage-collected. Pure waste.
**Fix sketch:** Don't construct it: `self._collapsed_strip = None`; guard `_refresh_collapsed_strip` on `is None` as well as `is_mounted`. (Both are correct semantically.) Saves ~one widget allocation per ChildPanel.

---

### TB5-11 [MED] `_swap_renderer` reassigns `self._block = new_widget` in the no-ToolBlock fallback path — but `parent._block` is never re-synced
**File:** `tool_panel/_completion.py:320-337`
```python
else:
    # Fallback: no ToolBlock wrapper present
    ...
    self._body_pane.mount(new_widget)
    self._block = new_widget                # ← panel._block reassigned
    self._body_pane._block = new_widget     # ← body_pane._block reassigned
```
**Why it bites:** ToolPanel's `_block` is now `new_widget` (e.g. an arbitrary renderer Widget — not a `ToolBlock` subclass). All downstream code that assumes `self._block` has ToolBlock methods (`_render_body`, `replace_body_widget`, `copy_content`, `_microcopy_shown`, `_all_plain`) silently fails or returns wrong types. `_completion.py:50-63` (`copy_content`) tries `getattr(self._block, "copy_content", None)` → some widgets have `.copy_content` from CopyableRichLog mixin and others don't. Some paths get strings, others get unrelated objects.

The TB3-6 / ER-3 design assumed the no-wrapper branch was a degenerate test-only path. It's exposed by anyone instantiating ToolPanel without a ToolBlock subclass (e.g. raw `Widget` for the body).

**Fix sketch:** Either (a) raise/log if `not hasattr(old_block, "replace_body_widget")` and bail; (b) keep `self._block` pointing at the renderer widget but adopt a Protocol guard at every consumer site that says "if block is not ToolBlock instance, skip".

---

### TB5-12 [MED] `_kind_revert` path skips body re-render when `view.kind is None` — auto-revert leaves stale renderer in place
**File:** `tool_blocks/_streaming.py:1198-1242` `_do_kind_revert`
```python
_cls = view.kind if view.kind is not None else _EMPTY
panel._maybe_swap_renderer(_cls, _tp)
```
`_maybe_swap_renderer` (line 359-361) has `if override is None and result.kind in (TEXT, EMPTY): return`. After `set_user_kind_override(view, None, ...)`, override is None and `_cls=_EMPTY` → return on TEXT/EMPTY guard. Body is NOT swapped back to the auto-classified renderer.

Comparison: TB4-3 (Spec 27) wired the swap "post-stream paths trigger a renderer swap so body re-renders." The fix works IF `view.kind` is a non-EMPTY ClassificationResult. When view.kind has never been classified (e.g. zero-output streaming block reverted via `T`), the swap-on-revert is a no-op.

**Why it bites:** User presses `t` to cycle to JSON, then `T` to revert. Body keeps the JSON renderer. Pixels still lie — but only in the corner case where view.kind was never classified.
**Fix sketch:** In `_do_kind_revert`, when `view.kind is None`, run `_update_kind_from_classifier(self.copy_content().count("\n"))` (or a synchronous classification call) first to populate view.kind, then dispatch swap.

---

### TB5-13 [MED] `mount_static` calls `_old_block.complete(duration="", is_error=True)` — fires success/error flash from a block already known to be replaced
**File:** `tool_panel/_footer.py:231-234`
```python
try:
    _old_block.complete(duration="", is_error=True)
except Exception:
    ...
```
`StreamingToolBlock.complete` (line 547) runs `self._header.flash_error()`. The header was lifted out of the block onto the ToolPanel (`_block._header_lifted=True`, `_core.py:294`), so the flash fires on the panel's header — fine. But `complete()` also mounts media (`_try_mount_media` at line 548), sets `_compact_success` class, writes `cwd:` to body (line 538-543), and posts `ImageMounted`. All of these are happening on a block we're about to `remove()`. Wasted work, possible message-bus pollution (`ImageMounted` posted for a doomed block).
**Fix sketch:** Add a `from_replacement: bool = False` kwarg to `complete()`; in that mode skip media mount, cwd write, microcopy. Mount_static passes True.

---

### TB5-14 [MED] `_pulse_paused` flag is never cleared in `_pulse_stop` — sticky False positive across blocks if header instance is reused
**File:** `animation.py:481, 506-517`
```python
_pulse_paused: bool = False  # class attribute default

def _pulse_stop(self) -> None:
    ...
    if self._pulse_timer is not None:
        self._pulse_timer.stop()
        self._pulse_timer = None
    self._pulse_t = 0.0
    # _pulse_paused NOT cleared
```
Set to True from `_streaming.py:738` on motion-FROZEN. Cleared from `_streaming.py:741` only on motion-ACTIVE. If a block enters FROZEN then completes (which calls `_pulse_stop`), `_pulse_paused` stays True on the header instance. If the same header reference is reused for a re-mounted block (not the current architecture — but ToolPanel lifts the header to itself and survives apply_density block swap), the next `_pulse_start` runs but `_pulse_step` immediately returns at line 529 because `_pulse_paused` is still True.
**Fix sketch:** In `_pulse_stop`, append `self._pulse_paused = False`.

---

### TB5-15 [LOW] `_render_compact_body` calls `_renderer.summary_line(...)` which can return "(no output)" — fallback at line 297-302 then writes `f"({len(lines)} rows)"` but loses the renderer's natural language summary
**File:** `tool_panel/_footer.py:287-310`
The summary_line returning "(no output)" is treated as a sentinel that means "no data to summarise". But some renderers legitimately return "(no output)" for empty inputs. The fallback path constructs `f"({len(lines)} rows)"` from the streaming block's `_all_plain` — bypassing renderer.summary_line entirely. Result: COMPACT-tier summary for, e.g., an empty `ls` shell call says "(0 rows)" when the renderer might have wanted to say "(empty directory)".
**Fix sketch:** Use a None sentinel (`renderer.summary_line(...) or self._fallback_summary()`) rather than string match.

---

### TB5-16 [LOW] `_secondary_args_text` AGENT branch builds a "thought" label but `_AGENT_PRIMARY_ARGS` already covers "thought" / "description" / "task" — duplicate work, possible double-display
**File:** `tool_blocks/_shared.py:297-304` + `tool_blocks/_shared.py:412-418` (`header_label_v4`)
For an AGENT tool with `args={"task": "..."}`, `header_label_v4` already renders the task as the primary header label. `_secondary_args_text` then ALSO formats "thought | task" as a secondary args row. The streaming block displays both — header shows "task" italic, body args row shows "thought/task". Duplication or, when they differ, confusion.
**Fix sketch:** In `_secondary_args_text` AGENT branch, skip any key already used by `header_label_v4` (consult spec.primary_arg).

---

### TB5-17 [LOW] `_AGENT_MAX_CELLS` (40) is shorter than the generic `available` budget — agent labels truncate early on wide terminals
**File:** `tool_blocks/_shared.py:347, 412-418, 498-504`
The generic `header_label_v4` paths use `available` (computed from terminal width); the AGENT special-case clamps to `_AGENT_MAX_CELLS=40` regardless of available width. On a 200-col terminal, agent task labels are still cut at 40 chars while file paths and queries use the full width. Inconsistent.
**Fix sketch:** Use `min(_AGENT_MAX_CELLS, available)` as the cap so wide terminals can show more, narrow terminals still clamp.

---

### TB5-18 [LOW] `RendererKind` enum vs `ResultKind` enum dual-write: `_RENDERER_KIND_TO_RESULT_KIND` map lives in `_streaming.py` only; if `RendererKind` gains a new variant (e.g. CSV), this map silently lacks it
**File:** `tool_blocks/_streaming.py:62-78`
The map is populated lazily, no test gate ensures every RendererKind has a ResultKind mapping. A new RendererKind variant added in `body_renderers/__init__.py` without a `_ensure_renderer_kind_map` update silently returns `None` at `_RENDERER_KIND_TO_RESULT_KIND.get(next_kind)` (line 1094); `set_user_kind_override(view, None, ...)` then silently clears the override instead of setting the requested kind.
**Fix sketch:** Add a one-shot module-load check `assert set(_RENDERER_KIND_TO_RESULT_KIND.keys()) == set(RendererKind)`. Or move the map into `body_renderers/__init__.py` alongside the enum.

---

## Cross-slice themes

1. **Axis ownership is now formally enforced** by `__setattr__` + AXIS_FIELDS (services/tools.py:144-159), and Spec 27's TB4-7 fixed the kind-axis dual-writer. ✅ — but `streaming_kind_hint` axis is dead (TB5-7) and `density_reason` is a sibling field of the density axis that is NOT in `_AXIS_FIELDS` — written directly by `_publish_layout_axis` (`_core.py:503`). Worth promoting to formal axis or removing from view-state.

2. **Cycle-list duplication** is the new TB-axis surface — three independent cycle definitions exist for the same `t` action (TB5-1). Specs 21 and 27 added them piecemeal; no single canonical sequence.

3. **`_block` lifecycle** post-`mount_static` continues to leak through unexpected paths: TB5-2 (footer), TB5-6 (classifier), TB5-13 (replaced-block flash). Each `getattr(parent._block, ...)` site needs the same "is-replaced" check, and the panel-side state is incomplete.

4. **Convergence criteria** (per `feedback_tool_block_done_definition.md` 4-criterion gate): blocks do converge — `_completed=True`, `_render_timer=None`, `_duration_timer=None`, `_stop_all_managed` runs. `_abandoned` flag via `_sweep_abandoned_children` covers the timeout path. No findings against the convergence gate itself; the issues are in adjacent state (cycle lists, dead axes, slow-renderer registry).

5. **MCP suffix-match completeness**: TB4-4 closed `browser_console`; TB4-12 unified the parser/renderer paths via `strip_mcp_prefix` (`tool_category.py`). Spot-check passed — all `body_renderers/browser_*.py:can_render` and `body_renderers/{code,log,table,json,fallback,empty,shell,diff,search}.py:can_render` now use the canonical helper or don't check tool_name at all. No new survivors in this category.

## Coverage note
Read in full: `tool_blocks/_streaming.py` (1286L), `tool_blocks/_block.py` (440L), `tool_blocks/_shared.py` (813L), `tool_blocks/_header.py` (key sections incl. `_on_axis_change`, render_v4, pulse), `tool_panel/_core.py` (705L), `tool_panel/_completion.py` (605L), `tool_panel/_footer.py` (794L incl. BodyPane + FooterPane), `tool_panel/_actions.py` (1052L), `tool_panel/_child.py` (116L), `sub_agent_panel.py` (294L), `services/tools.py` (axis surface, lines 90-300), `body_renderers/browser_*.py` (can_render audit), `body_renderers/__init__.py` (registry walk + cycle order). Cross-checked against v4 (TB4-1..18) and v3 (TB3-1..20). No re-findings against Spec 27.
