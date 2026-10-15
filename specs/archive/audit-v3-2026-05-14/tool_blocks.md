# Tool blocks / tool panel — audit v3 — 2026-05-14

Scope: `tool_blocks/`, `tool_panel/`, `tool_payload.py`, `tool_result_parse.py`, `tool_category.py`, `tool_group.py`, `services/tool_microcopy.py`, `tools_overlay.py`, `diff_affordance.py`.
Prior audits read: 2026-05-13-tui-deep-audit-v2.md (TB2-*, MNAV-*, MCL-*, etc.), spec-02, spec-10.
Findings here are **new** — not previously documented as TB2-*, MNAV-*, TLW-*, JEU-*, TFB-*, MCL-*, SWF-*, ARC2-*, THR2-*, STR2-*, WID2-*, SKN2-*, EXC2-*, PRF2-*, TST-*.

---

## TB3-1 [HIGH] `_is_unmounted` never reset → permanent stream stop after density toggle
**Location:** `tool_blocks/_streaming.py:437-438` (set), `:330,347,730` (gates)
**Problem:** `on_unmount` sets `self._is_unmounted = True` and the flag is never cleared. `BodyPane._render_compact_body`, `BodyPane._mount_body_with_deadline`, and `BodyPane._start_slow_render` all call `self.query("*").remove()` (lines 249/316/331/239 of `_footer.py`) which detaches the StreamingToolBlock from the DOM, triggering `on_unmount`. When density returns to DEFAULT, the block is re-mounted (line 290–293) and `on_mount` re-arms timers — but `_flush_pending` and `append_line` both gate timer re-arm on `if not self._is_unmounted`, so the render-timer chain is dead.
**Why it bites:** A user pressing `D` (density cycle) on a live streaming tool block silently freezes its output. `_pending` accumulates but never drains; `ToolTail` chip never updates. Block appears stuck.
**Fix sketch:** Clear `self._is_unmounted = False` at the top of `on_mount`. Audit the two `if not self._is_unmounted: self._render_timer = …` resurrection guards — they were added to defend against post-shutdown resurrection, but they over-fire on every legitimate remount.
**Test sketch:** Mount StreamingToolBlock; call `_body.query("*").remove()` to simulate density swap; remount; `append_line("x")`; tick the flush timer; assert `_visible_count == 1`.

---

## TB3-2 [HIGH] `_do_cycle_kind` references undefined `self._category` / `self._tool_args` / `self._body_line_count()`
**Location:** `tool_blocks/_streaming.py:1054-1064` (cycle path) and `:1095-1099` (auto-kind path)
**Problem:** Block code reads `self._category`, `self._tool_args`, `self._body_line_count()` — but these are attributes/methods of **ToolPanel** (`tool_panel/_core.py:230,246`, `tool_panel/_completion.py:37`), not of the block. The block has neither. The outer `try/except Exception` swallows the AttributeError and logs `_maybe_swap_renderer failed` at DEBUG. The `# type: ignore[attr-defined]` admits the bug. Net effect: the renderer-swap path in `_do_cycle_kind` and the entire `_auto_renderer_kind` helper always raise and return `RendererKind.PLAIN`.
**Why it bites:** Pressing `t` to cycle kind during STREAMING (the only phase where `_do_cycle_kind` is reachable — see TB3-3) silently no-ops the swap. The HintBar chip updates but the body doesn't re-render. ML-1 caption shows the user-chosen kind, but pixels lie.
**Fix sketch:** Read the panel via the existing parent-walk and pull `panel._category`, `panel._tool_args`, `panel._body_line_count()`. Or move the entire `_do_cycle_kind` body to ToolPanel and have the block post a message.
**Test sketch:** Construct a StreamingToolBlock under a ToolPanel; invoke `block._do_cycle_kind()`; assert `panel._body_pane._renderer` is no longer the initial PlainBodyRenderer.

---

## TB3-3 [HIGH] StreamingToolBlock `t`/`T` BINDINGS reference non-existent `action_cycle_kind`
**Location:** `tool_blocks/_streaming.py:145-148`
**Problem:** `StreamingToolBlock.BINDINGS = [Binding("t", "cycle_kind", …), Binding("T", "kind_revert", …)]`. Textual resolves the binding by calling `self.action_cycle_kind()` / `self.action_kind_revert()`. The block defines neither method; only `_do_cycle_kind` exists (private). The binding therefore bubbles up to `_ToolPanelKindMixin.action_cycle_kind` on ToolPanel — which gates on `view.state in _CYCLE_PERMITTED_STATES = {COMPLETING, DONE, ERROR, CANCELLED}` and **returns early during STREAMING**. The docstring on `_ToolPanelKindMixin` (`tool_panel/_actions.py:903-909`) claims "During STREAMING, the block-level _do_cycle_kind handles the mutation" — but no path ever reaches `_do_cycle_kind`.
**Why it bites:** Hinting LL-4 / TB-H1 promise: "user can press `t` mid-stream to cycle renderer kind". Pressing `t` during stream is silently dropped. Combined with TB3-2 above, the streaming-phase override is entirely non-functional.
**Fix sketch:** Either (a) add `action_cycle_kind = _do_cycle_kind` on the block as an alias, or (b) delete the block-level BINDINGS and acknowledge that all cycling is post-completion only (then drop the docstring claim and TB-H1 view-state plumbing for mid-stream).
**Test sketch:** Pilot.press("t") on a focused, mounted, streaming block; assert `view.user_kind_override` actually changed.

---

## TB3-4 [HIGH] `MCP_result_v4` emits `copy_json` action that is filtered out and has no handler
**Location:** `tool_result_parse.py:964` emits `Action("copy json", "j", "copy_json", …)`; `tool_panel/_footer.py:48-53` `_IMPLEMENTED_ACTIONS` does not include `"copy_json"`; no `action_copy_json` anywhere; no `j` binding on ToolPanel.
**Problem:** `_rebuild_action_buttons` filters via `[a for a in actions_to_render if a.kind in _IMPLEMENTED_ACTIONS]`. `copy_json` is silently dropped. MCP results consequently render a footer with zero copy actions (only `open first` / `copy paths` when artifacts present).
**Why it bites:** MCP tool results — the entire `mcp__server__tool` family — have no way for the user to grab the raw JSON payload from the footer. The action is also missing from `BINDINGS`, so no hidden keyboard shortcut either.
**Fix sketch:** Add `"copy_json"` to `_IMPLEMENTED_ACTIONS`; map it in `ACTION_KIND_TO_PANEL_METHOD` to a new `action_copy_json` that copies `action.payload`; add `Binding("j", "copy_json", …)` to ToolPanel BINDINGS.
**Test sketch:** Construct an MCP `ResultSummaryV4`; render FooterPane; assert a `--action-chip` named `copy_json` exists.

---

## TB3-5 [HIGH] Resolver `resolve()` only notifies listeners on tier change, drops reason transitions
**Location:** `tool_panel/layout_resolver.py:348-355`
**Problem:** `resolve()` calls listeners only when `decision.tier != self._tier`. But a user-override → auto transition (or auto → error_override) can keep `tier` the same while changing `reason` from "user" to "auto". `_publish_layout_axis` writes `vs.density_reason` BEFORE the axis write — that write is now skipped entirely because the listener never fires. Concept axis-bus invariant: `density_reason` must stay paired with `density`.
**Why it bites:** UI elements that read `density_reason` (e.g. ToolPanel doesn't currently, but future code from concept §LL-1 will) see stale "user" long after the override was cleared. Flash-suppression in `density_flash_text` (`_core.py:118-130`) already depends on `reason != "auto"` to decide flashing — a stuck "user" reason silently suppresses legitimate auto-tier flashes.
**Fix sketch:** Notify on every `resolve_full` call, or compare both `(tier, reason)` to the cached `_last_decision`. Listeners are already idempotent (no-op when tier matches).
**Test sketch:** Set up resolver; resolve with `user_override=True, user_override_tier=DEFAULT`; resolve again with `user_override=False`, same tier; assert the subscriber was invoked twice.

---

## TB3-6 [HIGH] `BodyPane.mount_static` breaks the `self._block` invariant
**Location:** `tool_panel/_footer.py:224-229`, `:286-293`
**Problem:** `mount_static` removes ALL children via `self.query("*").remove()` and mounts a fresh `widget`, then sets `_err_body_locked = True`. The streaming StreamingToolBlock previously held by `self._block` is now detached — but `self._block` is **not cleared**. Subsequent code (`_render_footer:558`, `_swap_renderer:299`, `recompute_aggregate`, `copy_content`) still walks `self._block` as if it were live. The block keeps its own timers and event loop; its `_completed` flag may still be False.
**Why it bites:** After an ERROR transition (which routes through `pick_err_body_widget`→`mount_static`), the streaming block continues to fire its 60 fps `_flush_pending` timer in detached state. `_cached_body_log` was a child of the detached block; writes will fail or RichLog mutations may pile up invisibly. Combined with TB3-1 (`_is_unmounted` set permanently), the block becomes a leaked timer worker.
**Fix sketch:** In `mount_static`, call `self._block.complete(duration="", is_error=True)` or `self._block.remove()` then null `self._block` and `parent._block`. Add an `_err_body_locked` guard inside `_swap_renderer` to no-op when locked.
**Test sketch:** Mount ToolPanel with a streaming block; set `view.state=ERROR`; call `_apply_layout`; assert block's `_completed` is True and its `_render_timer` is stopped.

---

## TB3-7 [HIGH] `ChildPanel.compose` skips header lift — density swap will destroy the header
**Location:** `tool_panel/_child.py:39-45`
**Problem:** `ToolPanel.compose` (`_core.py:284-292`) lifts the header out of the inner block (`self._block._header_lifted = True`) and yields it as a direct child of the panel — the spec rationale is "so it survives apply_density block replacement". `ChildPanel.compose` overrides and never sets `_header_lifted`, never yields the header. The header therefore stays inside the block (`_block.compose` yields it because `_header_lifted` is False). On any `replace_body_widget` (renderer swap) or `query("*").remove()` (density compact), the header is destroyed.
**Why it bites:** ChildPanel (used by SubAgentPanel for nested tool calls) loses its header on density toggle or renderer swap mid-flight. Header carries tool name, duration, gutter glyph — disappearance is highly visible.
**Fix sketch:** Mirror the lift logic: `self._block._header_lifted = True; yield self._block._header` at top of `ChildPanel.compose`.
**Test sketch:** Mount ChildPanel; call `block.replace_body_widget(new_widget)`; assert header is still attached.

---

## TB3-8 [MED] `BodyPane.compose` yields `self._block` only when not None — but `__init__` accepts `block=None`
**Location:** `tool_panel/_footer.py:152-159`, `:220-222`
**Problem:** `BodyPane.__init__(block=None, category=None, ...)` is allowed; when `block` is None AND `category` is not None, `_renderer` is initialized but `compose` yields nothing (line 220-222). `apply_density` then tries to mount via `self.mount(widget)` after `query("*").remove()` of an empty set — OK. But `_mount_body_with_deadline:290` checks `if self._block is not None and not getattr(self._block, "is_attached", True)`; with `_block=None`, this branch is skipped → renderer-built widget mounts even if nothing was previously detached. Lower priority but the contract is murky.
**Why it bites:** Rare. Body pane built without a block (e.g. error-only paths) may end up with two widgets if `apply_density` runs twice rapidly. Mostly a maintenance smell.
**Fix sketch:** Reject `block=None` in `__init__` if category is provided, or document the no-block contract and assert `self._block is None` at the start of `apply_density`.
**Test sketch:** Construct `BodyPane(block=None, category=ToolCategory.SHELL)`; call `apply_density(DEFAULT)` twice; assert only one child mounted.

---

## TB3-9 [MED] `DiffAffordance` is dead code — mounted in every FooterPane, `set_diff()` never called
**Location:** `diff_affordance.py:1-50`, mounted at `tool_panel/_footer.py:533, 537`
**Problem:** `set_diff(added, removed)` is the only state-changing entry; grep across `hermes_cli/tui/` finds zero non-test callers. The widget is mounted (display:none) in every FooterPane on every tool panel — a dead row composed eagerly. v3 spec §5.9 promised this for write/edit/patch panels, but the wiring never landed (or was removed when diff stats moved into the v4 header).
**Why it bites:** Every tool panel pays compose-time cost for a no-op widget. The promised "╰→ diff +N −N" connector advertised by docs is invisible. Maintenance trap: future readers think it's wired.
**Fix sketch:** Either (a) wire `set_diff` from `_swap_renderer` / `_emit_diff_stat_for_renderer` when `cls_result.kind == ResultKind.DIFF`, or (b) delete the widget and its FooterPane mount.
**Test sketch:** Grep for `set_diff` callers; if zero, fail.

---

## TB3-10 [MED] Duplicate `skill` ToolSpec in `_SEED_SPECS` (lines 539 and 543 collide on name)
**Location:** `tool_category.py:539,543`
**Problem:** `_SEED_SPECS` contains two identical entries for `name="skill"`. `_install_seed_specs` uses `setdefault`, so the second is silently dropped. Both happen to be identical so the bug is masked, but the duplication will land a real spec drift bug the next time someone edits one row without the other.
**Why it bites:** Latent: any future change that updates one row but not the other goes undetected. Also indicates the seed list lacks a uniqueness gate.
**Fix sketch:** Delete one of the rows; add an `assert len({s.name for s in _SEED_SPECS}) == len(_SEED_SPECS)` immediately before `_install_seed_specs()` runs (or in tests).
**Test sketch:** `assert len({s.name for s in _SEED_SPECS}) == len(_SEED_SPECS)`.

---

## TB3-11 [MED] `VISION` category has no v4 parser entry; falls through to `generic_result_v4`
**Location:** `tool_result_parse.py:1119-1131` (`_get_v4_parsers`), vs `tool_category.py:23-32` (`ToolCategory.VISION`)
**Problem:** `_V4_PARSERS` maps file/shell/code/search/web/agent/mcp/unknown. `vision`, `vision_analyze`, `view_image`, `analyze_image` are all classified as `ToolCategory.VISION` (per seed specs `tool_category.py:544-547`), but `parse()` looks up `cat = ctx.spec.category.value` = `"vision"` and falls through to `generic_result_v4`. Vision tools therefore lose category-specific result parsing (no media artifact extraction, no `image` artifact kind).
**Why it bites:** Vision tools render in TUI without the "open image" affordance or thumbnail artifact chips that the rest of v4 promises. Quietly degraded UX for an entire category.
**Fix sketch:** Either add a `vision_result_v4` (reusing `_extract_media_artifacts`) and register it, or alias `"vision": code_result_v4` since the existing code path already handles MEDIA: lines.
**Test sketch:** `parse(ctx)` with `spec.category=VISION` and a `MEDIA: foo.png` line in raw_result; assert `result.artifacts` contains an `image` artifact.

---

## TB3-12 [MED] `_group_header_stats.terminal_stats` is dead code, never imported
**Location:** `tool_blocks/_group_header_stats.py:15-19`
**Problem:** Module exposes `terminal_stats()` and `_clock_hhmm()`. Grep finds zero importers. Module exists but is orphaned from the live `GroupHeader.render` (which builds its own stats inline in `tool_group.py:260-301`).
**Why it bites:** Confuses readers and audits. Carries unit tests presumably testing nothing real.
**Fix sketch:** Delete the file or wire it into `GroupHeader.render`.

---

## TB3-13 [MED] `_streaming.py` `_do_cycle_kind` parent-walk uses `view.kind` which may be ClassificationResult, not ResultKind
**Location:** `tool_blocks/_streaming.py:1063` `_cls_result = view.kind if view.kind is not None else _EMPTY`
**Problem:** Code passes `view.kind` (a `ClassificationResult`) to `panel._maybe_swap_renderer(_cls_result, …)` — `_maybe_swap_renderer` already expects `ClassificationResult` so this happens to type-check. But `_auto_renderer_kind` (line 1110) reads `renderer_cls.kind.value` against `RendererKind.value` strings — there are exactly three RendererKind members (DIFF/CODE/PLAIN) so most ResultKinds (TEXT, JSON, TABLE, LOG, SEARCH, EMPTY) silently collapse to PLAIN. This blocks the auto-revert path (Shift+T) from honoring JSON/TABLE/etc. classifications.
**Why it bites:** Shift+T "revert to auto" lands on PLAIN for any tool whose classifier picked JSON/TABLE/etc., losing the structured renderer. Visible regression for users who experimented with `t` and then wanted auto back.
**Fix sketch:** Expand `RendererKind` to mirror `ResultKind`, or convert via a richer mapping inside `_RENDERER_KIND_TO_RESULT_KIND` (it currently has only 3 entries). Either path makes the cycle/revert symmetric with the classifier output.
**Test sketch:** Set `view.kind = ClassificationResult(ResultKind.JSON, …)`; invoke `_auto_renderer_kind`; assert returned kind is not PLAIN.

---

## TB3-14 [MED] `BodyPane.mount_static` does not clear `_renderer` — subsequent `apply_density` skips err-lock branch silently
**Location:** `tool_panel/_footer.py:224-229,230-244`
**Problem:** `mount_static` sets `_err_body_locked = True` and `apply_density` correctly bails when locked (line 232). But `_renderer` is preserved, so any code that reads `body_pane._renderer.kind` (e.g. `_render_compact_body:250`, `_emit_diff_stat_for_renderer` in `_completion.py:240`) sees the renderer that was active before the error. Also: there is no unlock path — once `_err_body_locked` is True, it stays True even if the view transitions out of ERROR (e.g. user retries and the tool re-streams successfully). The panel is permanently pinned to the err body widget.
**Why it bites:** After a tool errors and the user issues a retry that succeeds, the body pane keeps showing the stderr-tail err widget. The actual successful re-stream goes invisible.
**Fix sketch:** Add `_unlock_err_body()` called when state transitions back to STREAMING / STARTED; or unlock in `_swap_renderer` since a successful swap implies non-error.
**Test sketch:** Apply ERR; call `_apply_layout` for DONE state; assert body shows new renderer's widget, not StderrTailWidget.

---

## TB3-15 [MED] Browser-only ResultKind paths missing — `browser_*` tools all use generic header but produce no parser-specific summary
**Location:** `tool_category.py:548-557` (seed specs all category=`WEB`), `tool_result_parse.py:747-848` (`web_result_v4`)
**Problem:** `browser_snapshot`, `browser_click`, etc. all classify as WEB and route through `web_result_v4`, which expects HTTP-shaped raw_result (`HTTP/x.x 200`). Browser results are typically structured JSON or text, not HTTP wire format → `_parse_http_response` returns `(None, None, None)` → `code is None` branch fires `f"✓ {size_str}"` with raw byte count. No browser-specific affordances (e.g. "open snapshot" or "view DOM") are generated.
**Why it bites:** Browser tool footers are stripped of useful actions; the "primary" hero line shows just byte count. The `render_header=True` flag set on these specs (Spec BTH-1, 2026-05-10) is the right header treatment but the parse path was not updated.
**Fix sketch:** Add a `browser_result_v4` parser (or a per-tool branch in `web_result_v4`) that extracts snapshot URL, image artifacts, and dom-text affordances based on `tool_short` from `parse_mcp_name`-style splitting. Register it in `_V4_PARSERS` under a new "browser" key, or dispatch by tool name within web_result_v4.
**Test sketch:** Construct ParseContext for `browser_snapshot` with a JSON result containing `url` and `screenshot_path`; assert primary mentions the URL and artifacts include the screenshot path.

---

## TB3-16 [MED] `_keystroke_log._append` writes without creating parent dir; warns on every keystroke if `~/.hermes` absent
**Location:** `tool_panel/_keystroke_log.py:110-117`
**Problem:** `path.open("a", …)` fails with FileNotFoundError if `~/.hermes` doesn't exist. The except logs a warning. Because `ENABLED` is True at module import, and `record()` is called from `ToolPanel.on_key` on every keypress, the log can fill the application log with warnings.
**Why it bites:** Diagnostic logs in fresh installs flooded with `keystroke_log: write failed` until the user creates `~/.hermes/` manually (the rest of the app creates it via session_state, but only on first session save — which may be after the user pressed many keys).
**Fix sketch:** Call `path.parent.mkdir(parents=True, exist_ok=True)` once in `_append` before opening (cache a `_dir_ensured` flag to avoid repeated mkdir).
**Test sketch:** Monkeypatch `_LOG_PATH` to a clean tempdir; call `record(...)`; assert file exists and only one mkdir happens for repeated calls.

---

## TB3-17 [LOW] `_strip_truncation_hint` only matches `web` truncation marker; non-search tools using same hint format pass through unstripped
**Location:** `tool_result_parse.py:632-643`
**Problem:** `_TRUNC_HINT_RE` is consumed only by `search_result_v4` and `generic_result_v4`. The same `[Hint: Results truncated. Use offset=…]` text in shell/code/mcp results gets included in `stderr_tail` or `_make_copy_body` payloads verbatim and is rendered as part of the body, polluting user-visible output.
**Why it bites:** Minor cosmetic bug: stray truncation hint text appears in non-search tool outputs that adopted the same offset/limit convention (e.g. some MCP tools).
**Fix sketch:** Move `_strip_truncation_hint` into the common `_raw_str` pipeline or call it from every parser before per-category formatting.

---

## TB3-18 [LOW] `tools_overlay.on_mount` calls `super().on_mount()` as if sync but parent is `ModalOverlayMixin` — check signature
**Location:** `tools_overlay.py:413-419`
**Problem:** `async def on_mount` calls `super().on_mount()` (no await). If `ModalOverlayMixin.on_mount` is a coroutine, this returns a coroutine object that's never awaited (silent — Python only warns at GC). If it's sync, the call is fine. The narrow-terminal early-return then calls `self.dismiss_overlay()` which is sync (`self.app.pop_screen()`); but `return` from a `Screen.on_mount` mid-mount when push_modal was already done in the mixin may leave `_modal_stack` in a weird state.
**Why it bites:** Modal stack imbalance after dismiss-during-mount on narrow terminals. Possibly latent — depends on ModalOverlayMixin internals.
**Fix sketch:** Verify mixin signature; await if async; ensure `dismiss_overlay` runs only after `super().on_mount()` has fully landed.

---

## TB3-19 [LOW] `_streaming.py` `_render_timer` reassigned in two places after `_flush_slow` detection without setting `_register_timer` ownership in a coherent way
**Location:** `_streaming.py:342-348` (in `append_line`) and `_streaming.py:722-731` (in `_flush_pending`)
**Problem:** Both paths stop the existing timer and assign a new one via `self._register_timer(self.set_interval(...))`. ManagedTimerMixin's `_register_timer` keeps a list; the old timer was stopped but never deregistered from the list. On `on_unmount`, `_stop_all_managed` iterates and stops both (harmless), but the list grows on every speed-change. Latent leak for blocks that toggle between 60Hz and 10Hz repeatedly during slow networks.
**Fix sketch:** Provide a `_replace_timer(old, new)` helper that deregisters the old handle.

---

## TB3-20 [LOW] `tool_group._STREAMING_ERR_RE` is anchored at line start but `_streaming.py` posts whole lines including ANSI; pattern may miss
**Location:** `tool_group.py:62-65`, posted from `_streaming.py:351`
**Problem:** `append_line` posts `_TG.StreamingLineAppended(plain)` where `plain = _strip_ansi(raw)` — so ANSI is gone, OK. But the regex requires the line to START with `Error|error|Traceback|FATAL|Exception`. Tools that prefix lines (e.g. shell scripts that echo `[STDERR] Error: …`) won't match. Minor heuristic gap.
**Fix sketch:** Use `re.search` instead of `re.match`, or extend the pattern with `^\W*` prefix.

---

## Coverage note

Spot-checked:
- `tool_blocks/__init__.py`, `_block.py`, `_streaming.py` (full), `_header.py` (full), `_shared.py` (full), `_group_header_stats.py`
- `tool_panel/__init__.py`, `_core.py` (full), `_completion.py` (full), `_actions.py` (full), `_footer.py` (full), `_child.py`, `_keystroke_log.py`, `layout_resolver.py`, `density.py`
- `tool_payload.py`, `tool_result_parse.py` (full), `tool_category.py` (full)
- `tool_group.py` (full)
- `services/tool_microcopy.py`
- `tools_overlay.py` (full)
- `diff_affordance.py`

Not in scope and not touched: `response_flow.py`, `body_renderers/`, `widgets/*` (other than incidental references), skin/animation, overlays except `tools_overlay`.

Cross-checked against v2 audit: none of the 20 findings here duplicate TB2-*, STR2-*, WID2-*, SKN2-*, EXC2-*, MNAV-*, TLW-*, JEU-*, TFB-*, MCL-*, SWF-* identifiers from the 2026-05-13 v1/v2 baselines.
