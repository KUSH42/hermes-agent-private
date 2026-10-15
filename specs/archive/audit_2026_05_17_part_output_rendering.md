# Output Panel + Rendering + Widgets — Deep Audit (2026-05-17)

Scope: `hermes_cli/tui/widgets/*.py` plus `inline_prose.py`, `sub_agent_panel.py`,
`min_size_overlay.py`. Reviewed against `docs/reference_output_panel_mount_order.md`,
`docs/reference_rich_v15.md`, `docs/concept.md` (v3.7), and CLAUDE.md exception-handling
rules.

Reading order followed:
- `widgets/output_panel.py` (mount/anchor contract + scroll state)
- `widgets/message_panel.py` (MessagePanel/ReasoningPanel/UserMessagePanel)
- `widgets/renderers.py` (CopyableRichLog/LiveLineWidget/TitledRule)
- `widgets/prose.py` (InlineProseLog reflow + prefix-sum)
- `widgets/code_blocks.py` (StreamingCodeBlock)
- `widgets/thinking.py` (ThinkingWidget + chroma gradient)
- `widgets/plan_panel.py` / `plan_panel_stub.py`
- `widgets/status_bar.py` / `nameplate.py`
- `widgets/startup_banner.py` / `turn_warning_banner.py`
- `widgets/inline_media.py` / `inline_prose.py`
- `widgets/overlays.py` / `min_size_overlay.py`
- `sub_agent_panel.py`
- `widgets/utils.py` / `_grapheme.py` / `_events.py`

---

## A. Output panel mount/anchor contract

### [HIGH] [OUT-1] OutputPanel.compose omits the OutputPanelScrollBadge documented in mount-order contract
**File:** `hermes_cli/tui/widgets/output_panel.py:348-354` and `:276-281`
**Concept clause:** `reference_output_panel_mount_order.md` §"compose order (fixed children, always present)" lists `StartupBannerWidget … OutputPanelScrollBadge … LiveLineWidget … ThinkingWidget`.
**Problem:** `compose()` yields only `StartupBannerWidget`, `LiveLineWidget`, `ThinkingWidget`; the scroll badge is mounted dynamically in `on_mount()` via `before=self._live_anchor()`. The doc explicitly enumerates the badge as a **fixed child**. The dynamic mount has two real consequences:
1. Until `on_mount` finishes, `query_one(OutputPanelScrollBadge)` is a `NoMatches` — `_update_scroll_badge` is guarded but `OutputPanelScrollBadge.render()` can be called by Textual before that point because `compose()` doesn't include it, so the visible order is only correct after the first `on_mount` round-trip.
2. The doc is wrong **or** the implementation is wrong. Both must converge before audit (3) closes.
**Fix:** Either yield `OutputPanelScrollBadge` from `compose()` (preferred — matches the documented contract) and drop the dynamic mount, or amend the reference doc to record the actual sequence.

### [MED] [OUT-2] `new_message` fallback mounts MessagePanel BEFORE the last child (StartupBanner) when no anchor exists
**File:** `hermes_cli/tui/widgets/output_panel.py:441-444`
**Problem:** When `_live_anchor()` is None and `self.children` is non-empty (only StartupBannerWidget is present), the fallback mounts the panel **before** `self.children[-1]` — i.e. before the banner. The banner therefore ends up *after* the new MessagePanel, violating the documented invariant that the banner is always the first child.
**Fix:** Walk `self.children` from the end and choose the first non-banner child as the `before=` anchor, or append at the end.

### [MED] [OUT-3] `_live_anchor()` returns `LiveLineWidget` even when its display would shift the scroll baseline
**File:** `hermes_cli/tui/widgets/output_panel.py:368-382`
**Problem:** The doc warns: "before=output.live_line → STBs land between ThinkingWidget and LiveLineWidget; after next turn they're stranded below the new turn's content." `_live_anchor()` returns `LiveLineWidget` first when present (it always is), so `_mount_inline_media_widget()` consumers use it as anchor. That's the exact bug the doc says to avoid. The fix worked because callers using `output.new_message()` mount before `ThinkingWidget` via a separate code path (line 423 in message_panel `_mount_nonprose_block` uses `panel.mount(block)` directly into the MessagePanel — not the OutputPanel anchor). But any future caller that follows `_live_anchor()` will re-introduce the bug.
**Fix:** Either rename `_live_anchor()` → `_live_anchor_topmost()` and add a docstring linking the mount-order reference, or have it return `ThinkingWidget` first to match the documented "before=ThinkingWidget" pattern. Add an invariant test that fails if any caller passes the returned widget to `before=`.

### [LOW] [OUT-4] `OutputPanelScrollBadge.render()` queries `self.app.query_one(OutputPanel)` every paint
**File:** `hermes_cli/tui/widgets/output_panel.py:742-751`
**Problem:** Each render does a DOM lookup that returns its parent. Use `self.parent` (always the OutputPanel since the badge is mounted into it) or store a backref. Hot path during scroll badge refresh.
**Fix:** `panel = self.parent; if not isinstance(panel, OutputPanel): return ""`.

---

## B. CopyableRichLog / Strip caching / reflow

### [HIGH] [OUT-5] `_do_reflow()` violates the documented clear()-must-clear-all-three contract by skipping `_rendered_max_width` reset before replay only on parent; subclass path leaves `_logical_visual_rows` stale relative to `_visual_row_offsets` after the drain step
**File:** `hermes_cli/tui/widgets/renderers.py:391-423` and `hermes_cli/tui/widgets/prose.py:335-361`
**Concept clause:** Feedback memo `feedback_copyable_rich_log_clear.md` states "producers that re-render must clear all three: `clear()` + `_source_ops` + `_rendered_max_width`."
**Problem:** `CopyableRichLog._do_reflow` correctly clears all three (lines 410-414) but `_render_all_buffered` in `code_blocks.py:267-285` only clears two:
```python
self._log.clear()
self._log._source_ops.clear()
self._log._rendered_max_width = 0
```
That actually is all three for the parent. **However**, the `InlineProseLog._do_reflow` super call doesn't clear `_render_mode_cache`, and the subclass-only fields `_inline_emit_seen` / `_pending_during_reflow` are reset only at specific points — `_render_mode_cache` is left whatever it was when reflow started. If cell_px changed in the same on_resize that triggered reflow, `_current_render_mode()` returns the stale cached mode during replay.
**Fix:** In `InlineProseLog._do_reflow`, set `self._render_mode_cache = None` before invoking `super()._do_reflow()`.

### [HIGH] [OUT-6] `CopyableRichLog.write` second-attempt `app.size.width - 5` will raise AttributeError when widget is unmounted, but the `except Exception` swallows it with no log
**File:** `hermes_cli/tui/widgets/renderers.py:265-270`
**Problem:** Second `if not _deferred` branch evaluates `self.app.size.width - 5`; `self.app` raises if widget is detached. The bare `except Exception: width = 80` swallows it with comment "# CSS variable unavailable; use default value" — wrong comment, wrong silence. Per CLAUDE.md Rule "every except must re-raise, log with exc_info=True, or have an explicit comment explaining why swallowing is correct."
**Fix:** `except Exception: _log.debug("CopyableRichLog.write width fallback failed", exc_info=True); width = 80`. The current comment is copy-pasted boilerplate, not an actual justification.

### [MED] [OUT-7] `CopyableRichLog.write` plain-text replay-vs-append decision is silently wrong when `_size_known` is False
**File:** `hermes_cli/tui/widgets/renderers.py:228-233`
**Problem:** Capture skips when `_size_known` is False (pre-mount). For deferred writes that re-enter via `call_after_refresh`, the `_deferred=True` branch (line 221 `if not self._wws_active and not _deferred`) already skips capture. So when the deferred write executes, `_size_known` is True but the plain-text list never gets the missed entry. Net result: `copy_content()` is missing the first ~1-2 lines of any pre-layout streaming.
**Fix:** Capture plain text into `_plain_lines` at deferred-write entry independently of `_size_known`, OR retain a `_pending_plain` queue drained when the deferred write fires.

### [MED] [OUT-8] `clear()` doesn't reset `_logical_count`, `_logical_visual_rows`, `_visual_row_offsets`, `_inline_lines`, `_inline_paint` in `InlineProseLog`
**File:** `hermes_cli/tui/widgets/renderers.py:368-374` (base) and `hermes_cli/tui/widgets/prose.py` (no override)
**Problem:** `CopyableRichLog.clear()` resets `_plain_lines/_line_links/_source_ops/_rendered_max_width` but does not reset the inline-prose subclass's prefix-sum and inline tracking. After `clear()` the InlineProseLog has `_logical_count` reflecting old writes, so `_owner_line_for_visual_y` returns wrong rows for the next write. `_do_reflow` resets these, but raw `clear()` callers (e.g. `ReasoningPanel.open_box` at line 183) miss them.
**Fix:** Override `InlineProseLog.clear()` to reset the subclass state, then call super().

### [MED] [OUT-9] `set_streaming(False)` re-dispatches `_do_reflow` without verifying ops are still present, then `_do_reflow` early-returns silently
**File:** `hermes_cli/tui/widgets/renderers.py:380-389` + `:397-399`
**Problem:** `set_streaming(False)` always schedules `_do_reflow` when `_reflow_scheduled` is True. `_do_reflow` early-returns if `_source_ops` is empty — silent. Combined with cap-eviction (REFLOW-M2) it is plausible for `_source_ops` to be empty after eviction of long streams; reflow is then a no-op and the visible content shows pre-resize wrapping. No log.
**Fix:** Log at DEBUG when `_do_reflow` is called with empty ops while `_rendered_max_width > self.size.width` — the silent no-op is a real bug.

### [LOW] [OUT-10] `_source_ops` cap enforcement uses `del self._source_ops[:drop]`, which is O(N) — happens after every write past cap
**File:** `hermes_cli/tui/widgets/renderers.py:244-246`, `:308-310`, `prose.py:162-164`
**Problem:** Once `_SOURCE_OPS_CAP` (2000) is reached, every subsequent write copies the list. Use a deque or amortise eviction.
**Fix:** Switch to `collections.deque(maxlen=self._SOURCE_OPS_CAP)`.

---

## C. Prefix-sum / `_visual_row_offsets` correctness

### [HIGH] [OUT-11] `InlineProseLog.write` increments `_logical_count` even when `super().write()` deferred (delta=0)
**File:** `hermes_cli/tui/widgets/prose.py:252-274`
**Problem:** When `super().write` defers via `call_after_refresh`, `len(self.lines)` does not change (`delta == 0`). The override still appends to `_visual_row_offsets` and increments `_logical_count`. When the deferred write eventually executes, it enters `write()` again with `_deferred=True` and the override runs a *second* time — appending another offset and incrementing the count again. Result: prefix-sum diverges from actual visual rows by exactly 1 per pre-layout write.
**Fix:** Skip the `_logical_count`/`_visual_row_offsets` update on the first call when `delta == 0` (write was deferred) OR detect `_deferred=True` and skip on the deferred-replay path. The stale-rebuild guard at `prose.py:600` masks the symptom in production via full rebuild but logs a WARNING every time.

### [MED] [OUT-12] `_owner_line_for_visual_y` falls back to logical_idx = max(0, …) silently clamps negative indices but doesn't surface the root cause
**File:** `hermes_cli/tui/widgets/prose.py:611-617`
**Problem:** `bisect_right(...)-1` can be -1 when `content_y < 0`. The `max(0, …)` clamp hides this — a negative content_y would mean scroll math is wrong upstream, not a render miss. Per Rule 12 "fail loud."
**Fix:** Assert content_y >= 0 (cheap), or log at DEBUG when clamping fires.

---

## D. ANSI parsing / Rich v15 drift

### [MED] [OUT-13] `_ORPHANED_CSI_RE` in `renderers.py` strips legitimate `[...]` bracket text from prose
**File:** `hermes_cli/tui/widgets/renderers.py:19` and `:584-586`
**Problem:** The regex `r"\[[0-9;]+[A-Za-z]"` matches things like `"[0m"`, `"[38;5;1m"` — but it also matches `"[1a]"` (a hex digit followed by a letter) and similar legitimate prose. `LiveLineWidget.render` strips these from `self._buf` unconditionally. Markdown like `[2K results](url)` would match `[2K]` → swallowed. Combined with v15 `Text.from_ansi` preserving newlines, this regex now sometimes fires on user prose that previously was never reached.
**Fix:** Restrict regex to require leading non-ESC escape *context* (e.g. only strip when the substring is at line start AND there's no whitespace before — i.e. literal escape-stripped CSI tails) OR drop the regex entirely now that v15 handles ANSI more robustly.

### [LOW] [OUT-14] `_ANSI_SEQ_RE` accepts OSC terminated by `\x1b\\` but greedy-matches across multiple OSCs in one chunk
**File:** `hermes_cli/tui/widgets/utils.py:28-34`
**Problem:** `r"\][^\x07\x1b]*(?:\x07|\x1b\\)"` correctly stops on `\x07` or `\x1b\\`. The "not contain `\x1b`" exclusion is correct for ST. Fine, but the wrapping `r"\x1b(?:…)"` doesn't include a non-greedy quantifier and the OSC content class `[^\x07\x1b]*` blocks nested ESCs — looks correct. Mark as low/clean.

---

## E. ThinkingWidget / chroma gradient

### [MED] [OUT-15] `ThinkingWidget._do_hide` removes `--active`/`--fading`/mode classes synchronously, then sets `--reserved`, but a concurrent re-`activate()` race re-adds `--active` while `--reserved` is still present
**File:** `hermes_cli/tui/widgets/thinking.py:867-899`
**Problem:** Sequence: `deactivate()` schedules 150ms hide. During that window, a new turn calls `activate()` (line 731-733 idempotent check passes because `_timer` is None). The new activate sets `--active` again but `--reserved` was set by the still-pending `_do_hide` timer when it later fires. Then the reserve fallback (2s) will call `clear_reserve` and remove `--reserved` even though we're in a new active stream. Result: 1-row jitter at turn boundary on rapid turns.
**Fix:** In `activate()`, also clear any pending `_do_hide`/`_reserve_fallback_timer` and remove `--reserved` class before re-arming. The `_stop_all_managed()` call at line 755 cancels timers but doesn't undo class state.

### [MED] [OUT-16] Chroma gradient phase formula in `_AnimSurface._render_gradient_line` mixes `_frame_tick` with a magic 0.75 step — drifts independently of `chroma_hue_speed`
**File:** `hermes_cli/tui/widgets/thinking.py:321-340`
**Concept clause:** `docs/spec_thinking_chroma_gradient.md` (the project rule cites this — not read here but flagged for cross-check).
**Problem:** `phase_base = (self._frame_tick * 0.75) + (row * 1.35)`. The 0.75 multiplier is hard-coded; the user-facing speed knob `_chroma_hue_speed` is applied only to the hue rotation (`_hue_rotate`) of the source colors, not the gradient sweep speed. So enabling "reduced motion" or lowering hue speed has no effect on the local-position oscillation. Spec audit needed.
**Fix:** Multiply `0.75` by `(1.0 if _chroma_hue_speed > 0 else 0.0)` to disable sweep when speed=0, OR introduce a dedicated `chroma_sweep_speed` token in the spec.

### [LOW] [OUT-17] `_AnimSurface.tick_anim` re-parses every hex color into RGB on every tick
**File:** `hermes_cli/tui/widgets/thinking.py:276-292`
**Problem:** `_hex_to_rgb()` runs unconditionally for `chroma_a`, `chroma_b`, `accent_hex`, `peak_hex`, `background_hex` per tick. At 12 Hz × 5 conversions × hue-rotated colors, this is ~60 int parses/sec. Cheap, but unnecessary.
**Fix:** Skip parse when string equals cached value.

---

## F. Sub-agent panel ownership

### [LOW] [OUT-18] `SubAgentPanel.watch_collapsed` writes both `--collapsed` class AND `density_tier`; race with concurrent `density_tier` reactive write from layout resolver
**File:** `hermes_cli/tui/sub_agent_panel.py:190-198`
**Problem:** `watch_collapsed` sets `density_tier = DensityTier.COMPACT if v else DensityTier.DEFAULT`. The layout resolver also writes `density_tier` based on viewport pressure. When user collapses while pressure is high, the resolver immediately re-overrides. No precedence rule documented.
**Fix:** Document precedence in concept.md or add an `_explicit_collapse` flag the resolver honors.

### [LOW] [OUT-19] `add_child_panel` mutates `_is_child_last` on a non-SubAgentHeader gracefully but doesn't call `_set_gutter` on ChildPanel headers
**File:** `hermes_cli/tui/sub_agent_panel.py:210-229`
**Problem:** `_set_gutter` is only invoked for `SubAgentHeader` instances. `ChildPanel._tool_header` is set but its gutter is left as the depth-0 default. Visual gutter for ChildPanel siblings is then driven only by CSS class — fine if CSS handles it, but the asymmetry is undocumented and the `hdr._is_child_last = True` write on ChildPanel headers is a dead store.
**Fix:** Add a docstring noting "ChildPanel renders the gutter via CSS class `--last-child`; flag is informational only" or remove the dead write.

---

## G. Plan panel pending state

### [MED] [OUT-20] `PlanPanel._on_collapse_changed` is a watch_callback invoked on a reactive defined on `app` but reads `self._collapsed` written from within the same handler — `_collapsed` mirrors app reactive
**File:** `hermes_cli/tui/widgets/plan_panel.py:673-689`
**Problem:** `self._collapsed = collapsed` (line 676) and the `_collapsed` reactive is declared at line 562 (`_collapsed: reactive[bool] = reactive(True)`). Assigning to a reactive from within its own watcher chain doesn't re-fire (Textual de-dupes), but `_rebuild_header` then reads `self._collapsed` directly — that read is fine. However, `_refresh_budget_visibility(has_active, calls)` is not called here. The budget visibility goes stale until the next `_on_planned_calls_changed`/`_on_budget_changed` event fires. UI shows wrong budget visibility after a user-triggered collapse/expand toggle until next data event.
**Fix:** Call `self._refresh_budget_visibility(any(c.state == PlanState.RUNNING for c in self.app.planned_calls), list(self.app.planned_calls))` after `_rebuild_header`.

### [LOW] [OUT-21] `_NowSection._update_now_line` bypasses `_PlanEntry` and uses `Static`, losing `_tool_call_id`
**File:** `hermes_cli/tui/widgets/plan_panel.py:234-237`
**Problem:** `query_one("#now-line", Static).update(text)` — but `#now-line` is a `_PlanEntry` (subclass of Static). Query with `Static` works due to inheritance but the type hint loses focusability/keybindings semantics. More importantly, `_tool_call_id` on the entry is not refreshed if the current call changes between ticks (only `show_call` updates it).
**Fix:** Query with `_PlanEntry`, and if the running call's `tool_call_id` changed, update it too.

---

## H. Startup banner cache invalidation

### [LOW] [OUT-22] `StartupBannerWidget` lacks any code-level reminder to flush `~/.cache/hermes/{tte,banner_geo,banner_data}` after structural changes
**File:** `hermes_cli/tui/widgets/startup_banner.py` (whole file)
**Concept clause:** `feedback_delete_startup_cache.md` mandates cache wipe after TTE/banner/skin/startup-widget changes.
**Problem:** No `_log.debug` or comment near `set_frame()` or `write_static_content` referencing the cache. Editors easily forget. Banner cache layout includes serialised RichText for the static frame.
**Fix:** Add a module-level constant `_CACHE_PATHS_THAT_INVALIDATE_THIS = ("~/.cache/hermes/tte", "~/.cache/hermes/banner_geo", "~/.cache/hermes/banner_data")` with a comment referencing the feedback memo.

---

## I. Silent exception swallows

### [HIGH] [OUT-23] `MessagePanel.show_response_rule` swallows ALL exceptions from `_refresh_live_response_metrics` with comment "# prose render failed; message panel shows empty content"
**File:** `hermes_cli/tui/widgets/message_panel.py:335-339`
**Problem:** The comment is completely wrong — `_refresh_live_response_metrics` updates header tok/s, not prose. Per CLAUDE.md: bare comments lying about justification are forbidden. The `except Exception: pass` here can mask AttributeError on `self.app` during shutdown but also silently swallows real bugs in metrics computation.
**Fix:** `_log.debug("show_response_rule: metrics refresh failed", exc_info=True)`. Same pattern recurs throughout `message_panel.py` and `renderers.py` — line 384, 393, 407, 469, 503, 1019 — all have wrong/boilerplate comments that violate Rule 12.

### [HIGH] [OUT-24] `LiveLineWidget._commit_lines` uses `except NoMatches: pass` for a code path that covers ALL DOM lookups, not just the NoMatches case
**File:** `hermes_cli/tui/widgets/renderers.py:654-655`
**Problem:** The `try` block (lines 605-653) covers `query_one(OutputPanel)`, `panel.current_message`, `msg.current_prose_log()`, and the entire engine loop. Anything raising `NoMatches` (which is narrow) is caught — but other exceptions (engine processing errors, RichLog write errors) propagate. That's actually correct for NoMatches **but** the `except NoMatches: pass` with no log loses observability when OutputPanel really is absent (e.g. test teardown). Should be `_log.debug`.
**Fix:** `except NoMatches: _log.debug("LiveLineWidget._commit_lines: OutputPanel not mounted", exc_info=True)`.

### [MED] [OUT-25] `OutputPanel.evict_old_turns` swallows `child.remove()` failures with bare `except Exception: pass`
**File:** `hermes_cli/tui/widgets/output_panel.py:466-469`
**Problem:** Comment says "# widget may already be mid-removal" — plausible but the `Exception` net is too wide. A real bug here (e.g. AttributeError on a malformed child) is invisible.
**Fix:** `except Widget.RemovalError as e: …` (or whichever specific exception Textual raises), with log at DEBUG.

### [MED] [OUT-26] `flush_live` does not log when ThinkingWidget query fails AND nothing pings the deactivate call
**File:** `hermes_cli/tui/widgets/output_panel.py:476-492`
**Problem:** `try: tw = self.query_one(ThinkingWidget); tw.deactivate(); …` wraps both `query_one` AND `deactivate()` and `reserve_clear_timer` cancellation in one big block. `except NoMatches: pass` (line 491) hides any deactivate or timer failure inside, not just the NoMatches case from the query. CLAUDE.md test: "every except must do exactly one of: re-raise / log / explicit comment."
**Fix:** Split into two `try` blocks (one for the `query_one`, one for the deactivate/timer cleanup) so the exception scopes are narrow.

---

## J. Reactive misuse / mount-order assumptions

### [MED] [OUT-27] `OutputPanel.watch_scroll_y` super().watch_scroll_y() but ScrollableContainer doesn't define watch_scroll_y
**File:** `hermes_cli/tui/widgets/output_panel.py:183-208`
**Problem:** `super().watch_scroll_y(old_y, new_y)` — `ScrollableContainer` inherits `Container` → `Widget`. `Widget.watch_scroll_y` is defined in Textual 8.x to update the scrollbar position. Comment says so. But if a future Textual major rev removes/renames it, this is a silent break (AttributeError surfaced inside the except-less call). No fallback.
**Fix:** Guard with `getattr(super(), "watch_scroll_y", None)` and log if missing.

### [LOW] [OUT-28] `_NowSection` declares `_elapsed_s`, `_timer_handle`, `_start_monotonic`, `_base_text` as class attributes but writes them as instance state
**File:** `hermes_cli/tui/widgets/plan_panel.py:163-166`
**Problem:** Per `feedback_widget_property_leakage.md`, class-level mutable attributes leak between instances in tests. These are immutable primitives so it works in practice but pattern violates the project's own gotcha catalogue.
**Fix:** Move to `__init__`.

---

## K. Grapheme width / inline media

### [LOW] [OUT-29] `_suffix_grapheme_count` accepts ZWJ followed by base char but doesn't enforce the UTS#51 base class on the *preceding* glyph
**File:** `hermes_cli/tui/widgets/_grapheme.py:55-67`
**Problem:** When ZWJ joins a non-emoji preceding glyph (e.g. ASCII letter), the function still counts the ZWJ as continuing. Per UTS#51 §2.4.2 the *preceding* glyph must also be in the joinable set. Edge case (ZWJ rarely appears after ASCII in real text) but it's a stated UTS§ deviation.
**Fix:** Track previous category and break when `prev_cat` is not in the joinable set.

### [LOW] [OUT-30] `InlineThumbnail._tooltip_text` is mutated in `on_mount` AFTER TooltipMixin __init__ has already wired up
**File:** `hermes_cli/tui/widgets/inline_media.py:434-443`
**Problem:** `self._tooltip_text = rel.as_posix()` reassigns the class attr to an instance attr — works in CPython, but if TooltipMixin caches the original reference (some implementations do for hover render), the new value is invisible.
**Fix:** Use `self.update_tooltip(rel.as_posix())` if the mixin exposes such an API; otherwise document the assignment pattern.

---

## L. Min size overlay correctness

### [LOW] [OUT-31] `MinSizeBackdrop.update_size` mutates `_box._w/_h` but doesn't refresh; relies on Static.update inside MinSizeBox.update_size
**File:** `hermes_cli/tui/min_size_overlay.py:52-63` and `:105-106`
**Problem:** `MinSizeBackdrop.update_size(w, h)` calls `self._box.update_size(w, h)` which updates `.min-size-warning` only — the `min-size-hint` Static showing `Resize to ≥…` is never updated. Threshold constants don't change so this is fine, **but** if THRESHOLD_ULTRA_NARROW is hot-reloaded the hint goes stale. Cosmetic.
**Fix:** Update both Statics in `MinSizeBox.update_size`.

---

## M. TitledRule / response rule

### [LOW] [OUT-32] `TitledRule._render_normal` computes `title_w = 2 + len(title) + 1` but `len(title)` counts code points, not cell width
**File:** `hermes_cli/tui/widgets/renderers.py:1066-1072`
**Problem:** Title may include wide CJK or emoji whose `len()` underestimates cell width. The downstream `fill = w - title_w` then over-fills, pushing right-side timestamp off-screen on titles containing wide characters.
**Fix:** Use `rich.cells.cell_len(title)` instead of `len(title)`.

---

## Notable strengths

- `_visual_row_offsets` invariant is enforced by guard at `prose.py:600-610` with explicit warning when stale; aligns with `reference_tui_facts.md`.
- `CopyableRichLog.clear()` resets all three fields per `feedback_copyable_rich_log_clear.md`.
- `_do_reflow` correctly guards against active streaming via `_streaming_active` and reschedules cleanly.
- `OutputPanel._collect_abandoned_blocks` snapshots IDs at turn boundary — clean state-machine.
- `InlineProseLog.write_inline` MSG-DEDUP sub-fixes A/B/C are well-commented and have STR6-2 atomicity guarantees.
- `LiveLineWidget._pre_engine_lines` cap + one-shot warning latch (`_pre_engine_warned`) is the right balance of recovery + observability.
- `ThinkingWidget` uses `ManagedTimerMixin` and `_stop_all_managed` everywhere — timer leak risk is minimal.
- `OutputPanelScrollBadge` uses the W-11 tri-state correctly and badge text obeys `--visible` class gating.
- `InlineImageCache` refcount tracking with widget_id is robust against shared cache entries.
- `SubAgentPanel._notify_child_complete` tracks distinct error_kinds bounded to 3, matching concept §D-2.

---

## Owner-path gate verification

- `widgets/output_panel.py`, `widgets/message_panel.py`, `widgets/renderers.py` are the dominant owner paths in scope. Per the convergence criterion (3) on owner paths, the HIGH issues OUT-1, OUT-5, OUT-11, OUT-23, OUT-24 should be confirmed against `tests/tui/test_invariants.py` and `tests/tui/test_mount_order.py` before next implementation cycle.
- No new clause requests against frozen `docs/concept.md` v3.7 — this audit only highlights drift between code and the existing `reference_output_panel_mount_order.md` (OUT-1, OUT-2, OUT-3).
