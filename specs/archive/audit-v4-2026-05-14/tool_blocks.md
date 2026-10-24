# v4 Tool blocks audit — survivors after Spec 21

Scope: `tool_blocks/`, `tool_panel/`, `body_renderers/{fallback,browser_*,_result_filter}.py`, `tool_result_parse.py` (browser path), `tool_category.py`, `services/tool_microcopy.py`. Baseline: v3 (TB3-1..20) implemented at commit `05365c4d6` (2026-05-14). Findings below are NEW or REGRESSION; v3 items only re-listed when Spec 21 half-fixed them.

**Counts:** HIGH=7, MED=8, LOW=3

## Findings

### TB4-1 [HIGH] `j` binding shadowing — copy_json always consumes keypress; scroll-down dead on non-MCP tools
**Problem:** `tool_panel/_core.py:202-203` declares two `Binding("j", ...)` entries: first `"copy_json"`, then `"scroll_body_down"`. Textual resolves the **first** matching binding only. `action_copy_json` (`_actions.py:421-434`) returns silently when `_result_summary_v4 is None` or no `copy_json` action exists — Textual still treats the action as handled. Net: `j` does NOT scroll the body on any non-MCP tool (search, file, shell, code, web). The TB3-4 fix accidentally killed the `j/k` scroll pair.
**Why it bites:** Vim-style scroll keys are advertised in the binding table (`show=False` but still active). Users pressing `j` to scroll a long file/shell output get nothing; no flash, no diagnostic.
**Fix sketch:** Make `action_copy_json` raise `SkipAction` (or return `False`) when no payload is available so Textual falls through to the second binding. Alternative: gate the `j → copy_json` binding to MCP-category panels only via runtime check.
**Test sketch:** Mount a ToolPanel for category=SHELL with `_result_summary_v4=None`; pilot.press("j"); assert `_block._body.query_one(CopyableRichLog).scroll_offset.y > 0`.

---

### TB4-2 [HIGH] `_unlock_err_body` is dead code — err-body lock never releases
**Problem:** `tool_panel/_footer.py:248-260` defines `BodyPane._unlock_err_body()` (Spec 21 TB3-14). Grep across `hermes_cli/tui/` finds **zero non-test callers**. `_core.py:522-534` `_apply_layout` checks `_err_body_locked` and bypasses, but no state-machine transition (e.g. `ToolCallState.ERROR → STREAMING/STARTED` on retry) ever calls the unlocker. The lock therefore sticks across the full panel lifetime.
**Why it bites:** Spec 21 declared TB3-14 fixed: "BodyPane._unlock_err_body() method added." But the call site is missing. Users retrying a failed tool see the err body pinned permanently — the original v3 TB3-14 bug **is still live**. REGRESSION of TB3-14.
**Fix sketch:** Wire `_unlock_err_body()` into the view-state axis watcher: when `axis=="state"` transitions from ERROR to STREAMING/STARTED/COMPLETING. Call site goes in `_core.py:_on_axis_change` (or wherever the panel observes view-state changes). After unlock, re-invoke `_apply_layout(resolver.resolve_full())`.
**Test sketch:** Set view.state=ERROR + mount_static; transition view.state to STARTED; assert `_err_body_locked is False` and `body_pane.children` is the streaming block again.

---

### TB4-3 [HIGH] `StreamingToolBlock._do_kind_revert` writes view state but never re-renders body
**Problem:** `tool_blocks/_streaming.py:1146-1159`. `_do_kind_revert` sets `self._kind_override = None`, calls `set_user_kind_override(view, None, ...)`, then posts `KindOverrideChanged`. Unlike `_ToolPanelKindMixin.action_kind_revert` (`_actions.py:1013-1019`), it does **not** call `panel._maybe_swap_renderer(view.kind, ...)`. Because TB3-3 routes the `T` binding to the block (block-first bubble order), the panel's revert handler never fires.
**Why it bites:** After streaming completes, a user has cycled `t` once (renderer swapped to e.g. JSON) and then presses `T` to revert. The view state correctly clears `user_kind_override=None`, the HintBar caption disappears — but the body keeps showing the JSON renderer because no swap is triggered. Pixels lie. Mid-stream revert is OK (no swap allowed there anyway), but post-stream is broken.
**Fix sketch:** After `set_user_kind_override(...)` in `_do_kind_revert`, mirror the cycle path: if `view.state` is in `_CYCLE_PERMITTED_STATES`, look up `panel = self.parent.parent` and call `panel._maybe_swap_renderer(view.kind, _build_panel_payload(panel))`.
**Test sketch:** Post-stream block with `_kind_override=RendererKind.JSON`; call `_do_kind_revert()`; assert `panel._body_pane._renderer` is NOT `JsonRenderer` anymore.

---

### TB4-4 [HIGH] `BrowserConsoleRenderer.can_render` is exact-match — MCP-wrapped browser tools miss
**Problem:** `body_renderers/browser_console.py:15,42` — `_CONSOLE_TOOLS = frozenset({"browser_console"})` and `can_render` returns `name in _CONSOLE_TOOLS`. MNAV-1 (project_mnav1_mcp_suffix_match.md, 2026-05-12) introduced the suffix-match pattern (`name == tok or name.endswith(f"__{tok}")`) for BrowserSnapshotRenderer (`browser_snapshot.py:113-119`). `BrowserConsoleRenderer` was missed in that sweep and remains exact-match.
**Why it bites:** MCP-routed browser tools (`mcp__browser__browser_console`, `mcp__playwright__browser_console`) fall through to `JsonRenderer` or `FallbackRenderer`, losing the level-tinted console rendering (info/warn/error styles). Inconsistent UX between direct and MCP-wrapped browser invocations.
**Fix sketch:** Adopt the MNAV-1 suffix-match idiom: `name = (getattr(payload, "tool_name", "") or "").lower(); return any(name == t or name.endswith(f"__{t}") for t in _CONSOLE_TOOLS)`.
**Test sketch:** Build payload with `tool_name="mcp__browser__browser_console"`; assert `BrowserConsoleRenderer.can_render(...)` is True.

---

### TB4-5 [HIGH] Block-level `_kind_override` drifts from `view.user_kind_override` — cycle ordering wrong after override clear by axis
**Problem:** `tool_blocks/_streaming.py:222` initializes `self._kind_override=None`. `_do_cycle_kind:1023-1029` cycles `kinds.index(self._kind_override)` — purely block-local counter. The view-state axis can be mutated by other writers (e.g. `_ToolPanelKindMixin.action_cycle_kind` post-streaming, or external `set_user_kind_override(view, None)` callers in completion path). The block never reads back from `view.user_kind_override` to resync. After a panel-level revert or external clear, the next block-level `t` press continues from the **stale** local counter instead of view truth.
**Why it bites:** Two sources of truth for the same axis. Sequence: streaming → `t` cycles block to DIFF, view writes DIFF. Stream completes. Panel's `T` revert (now eligible) clears view to None — but block keeps `_kind_override=DIFF`. User presses `t` again: block computes "DIFF → CODE", view (which was None) jumps to CODE — but pick_renderer's `user_kind_override=None`-vs-CODE expectations are not the same as a fresh cycle from None.
**Fix sketch:** Drop `self._kind_override` entirely; read/write through `view.user_kind_override` only. Or make `_do_cycle_kind` resync `self._kind_override = view.user_kind_override` at the top of every call.
**Test sketch:** Set view.user_kind_override=None externally after block recorded DIFF; call `_do_cycle_kind`; assert next_kind is `kinds[0]` (start from None), not `kinds[(DIFF_idx+1)%n]`.

---

### TB4-6 [HIGH] `StreamingToolBlock.complete()` calls `_stop_all_managed()` then immediately calls `_flush_pending()` — but the flush expects the timer to still be live
**Problem:** `_streaming.py:472,476`. Order is: `self._stop_all_managed()` (cancels render_timer), then `self._flush_pending()` (synchronous one-shot drain). Inside `_flush_pending` at line 731-744: the "slow-flush" branch checks `self._completed` and `self._is_unmounted`, and if neither, tries to `_replace_timer(self._render_timer, set_interval(...))`. Because we just set `self._completed=True` at line 465, the slow-flush branch is correctly skipped — but only by luck of the `not self._completed` guard. The deeper issue: after `complete()` writes `_completed=True`, the render-timer entry in `_managed_timers` is marked `stopped=True` but the dict entry persists. A subsequent test or re-mount sequence that calls `_flush_pending` directly will see a stale `_render_timer` attribute that's already stopped. Worse: `_flush_pending` may call `_replace_timer(self._render_timer, ...)` in the **append_line** path at line 350-353 if `append_line` arrives in a race **after** `complete()` was called. Line 309-310 guards `if self._completed: return`, so OK in practice — but the protection is one-deep and easy to break.
**Why it bites:** Latent — current control flow blocks the bad path, but a single change to `append_line` to skip the early-return (e.g. for late-arriving error lines) reintroduces a stopped/orphaned timer. Maintenance bomb.
**Fix sketch:** Null `self._render_timer = None` immediately after `_stop_all_managed()` in `complete()`. Then any subsequent `_replace_timer(None, ...)` call is benign (the mixin handles None old-timer).
**Test sketch:** Call `complete()`; assert `self._render_timer is None`. Then call `append_line("x")` (after clearing `_completed`); assert no second render timer is registered.

---

### TB4-7 [HIGH] `view.kind` axis stamped from inside swap path can race with streaming-tier classifier
**Problem:** `tool_panel/_completion.py:360-364` — `_maybe_swap_renderer` writes `view.kind` (via `_set_axis`) **before** calling `_swap_renderer`. The streaming-tier renderer's `finalize` (called from the completion handler in `_completion.py` near line 225) ALSO writes axes. If two completion paths race (e.g. a parser-driven swap and a classifier-driven swap on overlapping turns), the axis-bus guard added in AXIS-V2 (project_axis_bus_sweep_v2.md) protects writes via `_set_axis` but cannot order them; the late writer wins. The block's `_on_axis_change` then reacts to the stale write and clears `_streaming_kind_hint` based on the wrong `kind`.
**Why it bites:** Stamping `view.kind` from `_maybe_swap_renderer` looks like correct axis ownership, but the classifier in `_completion.py:225` also wants to own that axis. Concept axis-bus invariant says one writer per axis; this is a two-writer setup hidden behind both calls being on the message thread. Latent until two tool completions queue against the same panel in one tick.
**Fix sketch:** Move axis write into a single chokepoint — either always `_maybe_swap_renderer` OR always the classifier callback, never both. Probably the classifier should win since it has authoritative confidence info; `_maybe_swap_renderer` should consume the already-stamped `view.kind` instead of re-writing it.
**Test sketch:** Drive two `_maybe_swap_renderer` calls with different ClassificationResult.kind in one tick; assert only the last stamp survives but also assert `_on_axis_change` only fires for legit transitions, not for intermediate phantom writes.

---

### TB4-8 [MED] `BodyPane.mount_static` removes block but doesn't deregister it from outer SubAgentPanel children registry
**Problem:** `tool_panel/_footer.py:227-246`. After Spec 21 TB3-6, `mount_static` correctly calls `_old_block.complete()` and `_old_block.remove()` and nulls `parent._block`. But `ChildPanel` (and its parent `SubAgentPanel`) may also hold the block reference in their own registries (`SubAgentPanel._child_panels`, `_block_ids_seen`, etc.). The "outer" registries are not notified.
**Why it bites:** Stale refs cause two-class issues: (a) SubAgentPanel iterates `_child_panels` and tries to call methods on a removed block; (b) gen_index pairing logic (`_pop_pending_gen_for` from TAUD-3) may match an already-removed block.
**Fix sketch:** Post a `BlockRemoved` message from `mount_static` so the parent (SubAgentPanel or ToolGroup) can update its registry.
**Test sketch:** Mount ChildPanel with streaming block; trigger mount_static on its BodyPane; assert SubAgentPanel doesn't include the removed block in its child enumeration.

---

### TB4-9 [MED] `_do_cycle_kind` builds `ToolPayload` with `output_raw=self.copy_content()` which returns stale plain text mid-stream
**Problem:** `_streaming.py:1067,1106`. `copy_content()` (line 1165-1169) returns `self._rendered_plain_text` (set by `replace_body_widget` at body swap, **stale** during streaming) OR `"\n".join(self._all_plain)`. Mid-stream, `_rendered_plain_text` is empty (no swap has fired), so the join path is used — but `_all_plain` is a deque-like list with `_visible_cap` enforcement that may have been evicted (line 335-339, `del self._all_plain[:self._EVICT_CHUNK]`). The payload passed to `pick_renderer` therefore reflects only the **tail** of the stream, not the full output. Result: the classifier picks a renderer based on a truncated suffix.
**Why it bites:** Long shell outputs that evict history will misclassify on `t`-cycle. Confusing UX — same content cycles to different renderers depending on history-cap state.
**Fix sketch:** Pass `line_count=panel._body_line_count()` (already done) and accept that the classifier sees only what's available. Add a docstring noting the truncation, or use a sentinel for evicted streams to force `RendererKind.PLAIN`.

---

### TB4-10 [MED] `ToolBlock.replace_body_widget` doesn't stop StreamingToolBlock's `_duration_timer` 
**Problem:** `tool_blocks/_streaming.py:1171-1177` overrides `replace_body_widget` and calls `_stop_all_managed()` only when `not self._completed`. But `_duration_timer` (registered at `on_mount:249`) is part of `_managed_timers` and gets stopped. Fine. However, the timer's callback `_tick_duration` (line 610-621) calls `self._update_microcopy()` — which calls `_body.set_microcopy(...)`. After `replace_body_widget` swaps the body, the `_body` reference is still the **old** `ToolBodyContainer`. If timing is unlucky, a queued `_tick_duration` invocation can fire after the swap but before the timer-stop took effect, writing to a detached body.
**Why it bites:** Microcopy may flicker to a detached widget that's about to be GC'd. Visual artifact; doesn't crash because `set_microcopy` is best-effort.
**Fix sketch:** Add `if not self.is_mounted: return` at the top of `_tick_duration`.

---

### TB4-11 [MED] `ChildPanel.compose` lifts header but doesn't yield the `_collapsed_strip` that parent `ToolPanel.compose` yields
**Problem:** Compare `_core.py:280-293` (ToolPanel) vs `_child.py:39-50` (ChildPanel). ToolPanel yields: `_collapsed_strip`, header, body, footer, hint_row. ChildPanel yields: header, body, footer, hint_row — **no `_collapsed_strip`**. But `_actions.py` and CSS reference `_CollapsedActionStrip` (the focused-and-collapsed action chip row). ChildPanel inherits all `_actions.py` mixins, including action handlers that query `self._collapsed_strip` (defined in `__init__`-equivalent? no — only in `ToolPanel.compose`).
**Why it bites:** When a ChildPanel is collapsed+focused, the collapsed-action affordance row is missing. Inherited action handlers that try to interact with the strip get `AttributeError` or NoMatches. Either inconsistent UX or silent error log.
**Fix sketch:** Either yield `_collapsed_strip` from ChildPanel.compose (mirroring ToolPanel), or document that ChildPanel intentionally omits it and gate consumers.
**Test sketch:** Mount ChildPanel, collapse+focus; assert `_CollapsedActionStrip` exists in DOM OR consumer guards exist.

---

### TB4-12 [MED] `BrowserNavigateRenderer` / `BrowserSnapshotRenderer` use suffix match but `_browser_result_v4` dispatches on raw `tool_name`
**Problem:** `tool_result_parse.py:797-806` `web_result_v4` strips MCP prefix via `_parse_mcp_name` and then checks `short.startswith("browser_")`. Good. But the **renderer** layer (`browser_navigate.py`, `browser_snapshot.py`) has its own suffix-match on `payload.tool_name` (full MCP form). Two parallel canonicalisation paths: parser strips, renderer suffix-matches. Easy to drift when a new browser tool is added — only one side gets updated.
**Why it bites:** Maintenance trap. Already evident: `BrowserConsoleRenderer` (TB4-4) was missed in the renderer-side update.
**Fix sketch:** Centralise: add a `parse_mcp_name(tool_name).tool_short` call at the renderer's `can_render` entry, then exact-match against the short name. Single source of canonicalisation.

---

### TB4-13 [MED] `_render_compact_body` swallows `_block` detach state without restoring it on tier exit
**Problem:** `tool_panel/_footer.py:281-304`. `_render_compact_body` does `self.query("*").remove()` which detaches `self._block`. Then `_mount_body_with_deadline:325-328` checks `if self._block is not None and not getattr(self._block, "is_attached", True)` and re-mounts the block. OK as long as we transition COMPACT → DEFAULT. But if the user transitions COMPACT → TRACE, the same logic applies — and TRACE may build a fresh widget via `renderer.build_widget` and mount it via `self.mount(widget)` at line 352, **without** remounting `self._block`. The block stays detached, its timers (if completed=False during a streaming compact-switch) keep firing on a detached widget. v3 TB3-1 was about `_is_unmounted`; this is a different leak path.
**Why it bites:** Mid-stream density cycle through COMPACT → TRACE → DEFAULT leaves the block detached during the TRACE phase. `_flush_pending` calls `self._body.query_one(CopyableRichLog)` on a detached body — NoMatches raised, `_flush_retry` counter increments, eventually `_broken=True`.
**Fix sketch:** In `_mount_body_with_deadline`, after `self.query("*").remove()`, always re-attach `self._block` first if non-None, then build the renderer widget alongside it (or wrap renderer output around the block).

---

### TB4-14 [MED] `FooterPane._refresh_visibility` reads `parent._block._completed` but TB3-6 nulls `parent._block` on ERROR
**Problem:** `tool_panel/_footer.py:537-552`. `_refresh_visibility` does `_block = getattr(getattr(self, "parent", None), "_block", None)` and gates on `_block._completed is False`. TB3-6 (`_footer.py:240-243`) nulls `parent._block = None` on `mount_static`. After ERROR mount-static, `_block` is None → `_completed` check returns None → `is False` is False → footer is shown. OK behavior, but the comment at FH-3 (line 538) says "streaming gate"; the gate is now bypassed for ERROR panels even if some terminal arrives streaming-mode. Behavior change vs pre-Spec 21 expectations.
**Why it bites:** Footer visibility logic changed silently; tests that captured "footer suppressed during streaming" may pass for the wrong reason after ERROR. Maintenance smell.
**Fix sketch:** Explicit comment in `_refresh_visibility` documenting that `_block is None → not streaming`. Optionally add an `_is_streaming` flag on FooterPane that's set/cleared by axis watcher.

---

### TB4-15 [MED] `_streaming.py` `_dismiss_skeleton` stops `_skeleton_pulse_timer` but never deregisters it from `_managed_timers`
**Problem:** `_streaming.py:389-391` registers `_skeleton_pulse_timer` via `self._register_timer(...)`. `_dismiss_skeleton:428-431` calls `pulse.stop()` directly and nulls `self._skeleton_pulse_timer`, but the entry in `_managed_timers` is not removed — it stays in the list as a stopped entry. ManagedTimerMixin's `_stop_all_managed` (later, on unmount) re-iterates and tries to stop the already-stopped timer (idempotent, harmless). But across density cycles + skeleton re-arms (TB4-13 path), `_managed_timers` grows unbounded.
**Why it bites:** Slow memory growth on long sessions with many tool blocks. Latent leak.
**Fix sketch:** Use `_replace_timer(self._skeleton_pulse_timer, None)` (with explicit None new) — but mixin currently expects a real new timer. Add a `_deregister_timer(old)` helper.

---

### TB4-16 [LOW] `RendererKind` cycle order omits CODE→PLAIN→JSON→TABLE→LOG→DIFF wrap consistency
**Problem:** `body_renderers/__init__.py:29-39`. After Spec 21 TB3-13 added JSON/TABLE/LOG, the cycle order via `list(RendererKind)` is now `DIFF, CODE, PLAIN, JSON, TABLE, LOG`. Pressing `t` repeatedly: DIFF→CODE→PLAIN→JSON→TABLE→LOG→DIFF. Six steps before returning. Not bad UX, but cycling past PLAIN once you're trying to find "code" requires 5 more presses. Pre-TB3-13 cycle was 3 steps. No microcopy hint explains the expanded set.
**Fix sketch:** Document the cycle in `_do_cycle_kind` docstring; consider a "popular subset" cycle (DIFF/CODE/PLAIN) with a long-press for the structured trio.

---

### TB4-17 [LOW] `BrowserSnapshotRenderer.summary_line` returns "(snapshot)" for malformed JSON but `_count_nodes` is also called on possibly-None snapshot
**Problem:** `body_renderers/browser_snapshot.py:177-194`. After `json.loads` fails, the try/except returns "(snapshot)". For success path, `node_count = _count_nodes(snapshot or {})` — `_count_nodes:101-104` does `if not isinstance(node, dict) or not node: return 0`. OK for None. But for `snapshot=None` and `data` having `title` or `url`, it falls through and returns `label[:60]` without a node count, which is correct. The dead branch at line 187 (`isinstance(snapshot, str)`) handles text-tree case fine. Minor: the success path runs `_count_nodes` even when `snapshot=None` — pure waste.
**Fix sketch:** Short-circuit: `node_count = _count_nodes(snapshot) if snapshot else 0`.

---

### TB4-18 [LOW] `tool_blocks/__init__.py` exports do not include `StallLevelChanged` message class
**Problem:** `_streaming.py:169-170` defines `StreamingToolBlock.StallLevelChanged` (an inner Message class). Consumers that want to subscribe (e.g. a future tier banner) must import the inner class — not re-exported from `tool_blocks/__init__.py`. Forces deep imports.
**Fix sketch:** Add `StreamingToolBlock.StallLevelChanged` to the `__init__.py` re-exports if external subscribers exist; otherwise document the deep-import expectation.

---

## Coverage note

Read in full: `tool_blocks/_streaming.py`, `tool_blocks/_block.py`, `tool_blocks/_header.py`, `tool_panel/_footer.py` (BodyPane + FooterPane), `tool_panel/_actions.py` (action_copy_json, action_open_url, _ToolPanelKindMixin), `tool_panel/_completion.py` (_maybe_swap_renderer + _swap_renderer), `tool_panel/_child.py`, `body_renderers/__init__.py`, `body_renderers/fallback.py`, `body_renderers/browser_snapshot.py`, `body_renderers/browser_console.py` (partial), `body_renderers/streaming.py` (MCPBodyRenderer), `body_renderers/_result_filter.py`, `services/tool_microcopy.py`, `tool_result_parse.py` (browser path).

Cross-checked against Spec 21 (TB3-1..20) — TB3-14 found REGRESSION (TB4-2). Cross-checked against MNAV-1 — found incomplete sweep (TB4-4). All other findings are NEW.
