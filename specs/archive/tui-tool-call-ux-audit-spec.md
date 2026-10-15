# Tool Call UX Audit — Fix Spec

**Date:** 2026-04-21  
**Branch:** `worktree-tool-call-ux-audit-spec`  
**Audit source:** `/home/xush/.hermes/hermes-agent` — tool call system full review  
**Files in scope:** `tool_blocks.py`, `tool_panel.py`, `streaming_microcopy.py`, `tool_result_parse.py`, `tool_category.py`, `tool_group.py`, `body_renderer.py`, `execute_code_block.py`, `write_file_block.py`, `osc8.py`, `tools_overlay.py`, `cli.py`

---

## Overview

25 issues found across the tool call system: 5 P0 (silent failures / broken flows), 10 P1 (real UX debt), 10 P2 (polish). This spec describes the fix for each, organized by priority.

Implementation order: P0 → P1 → P2. Each section lists: description, root cause, fix, test target, affected files.

---

## P0 Issues

### P0-1 — Write_file with typewriter disabled shows blank body

**Description:** When `write_file_typewriter_cps = 0` (typewriter disabled), `WriteFileBlock` body is empty from mount until `_rehighlight_body()` fires at completion. For large files this is 2–5s of blank pane — user has no signal the tool is running.

**Root cause:** `WriteFileBlock` only pipes content through `CharacterPacer`; with CPS=0 the pacer is a no-op and nothing is written to the CopyableRichLog until finalize.

**Fix:**
- Add `_writing_hint: Static | None = None` attr to `WriteFileBlock.__init__`.
- In `WriteFileBlock.on_mount()`, read `self._cps` (already stored from init).
- When `self._cps == 0`: `self._writing_hint = Static("writing…", classes="--wfb-writing-hint"); await self._body.mount(self._writing_hint)` — mount inside `ToolBodyContainer` (`self._body`). This avoids touching `_panel` (which may not be set during `on_mount`).
- In `_set_state(_STATE_COMPLETED)`: `if self._writing_hint is not None: self._writing_hint.remove(); self._writing_hint = None`.
- CSS: `WriteFileBlock .--wfb-writing-hint { color: $text-muted; opacity: 0.5; text-style: italic; height: 1; }`
- No new config needed.

**Tests:** 2 new tests in `tests/tui/test_write_file_block.py`:
- `test_cps_zero_shows_writing_hint` — hint visible after mount with CPS=0
- `test_cps_zero_hint_cleared_on_complete` — hint gone after `complete()`

**Files:** `hermes_cli/tui/write_file_block.py`, `hermes_cli/tui/hermes.tcss`

---

### P0-2 — ECB cursor hides at code-finalize, not at execution-complete

**Description:** `ExecuteCodeBlock` blinking cursor (`▏`) disappears when `CharacterPacer.flush()` fires — this is the code *streaming* finalize, not the *execution result*. The cursor is the "still running" signal; its disappearance before output arrives misleads the user.

**Root cause:** `_cursor_visible = False` is triggered inside `_finalize_code()` which runs as soon as the code argument streaming ends — before the tool has actually executed.

**Fix:**
- Decouple cursor lifecycle from code finalize.
- `_finalize_code()`: cancel `self._cursor_blink_timer` (call `.stop()` or `.cancel()` per Textual's Timer API) but do NOT set `_cursor_visible = False` and do NOT touch the cursor widget. Leave `▏` visible as a static (non-blinking) indicator.
- `_set_state(_STATE_COMPLETED)`: hide cursor. ECB already stores a reference to the cursor widget — check if stored as `self._cursor_widget` (or equivalent instance attr). If so: `if self._cursor_widget is not None: self._cursor_widget.display = False`. If found via `query_one("#code-live-cursor")`: wrap in `try/except NoMatches`. Read the live code to confirm which pattern is used.
- The cursor now means "execution pending or running"; gone means "done".

**Tests:** 2 new tests in `tests/tui/test_execute_code_block.py`:
- `test_cursor_visible_after_code_finalize` — cursor still present after finalize_code, before complete
- `test_cursor_hidden_after_state_completed` — cursor gone after set_state(COMPLETED)

**Files:** `hermes_cli/tui/execute_code_block.py`

---

### P0-3 — `payload_truncated=True` has no UI surface

**Description:** `ResultSummaryV4.payload_truncated` is set when result payload exceeds 65kB. No chip, no hint, no indicator — user sees partial results silently.

**Root cause:** `FooterPane._render_footer()` never checks whether any action's copy payload was truncated.

**Fix:**
- In `FooterPane._render_footer()` (called by `_rebuild_chips` and `update_summary_v4`): after rendering the chip row, check `any(a.payload_truncated for a in summary.actions)`. If true, append a warning chip entry inline:
  ```python
  if any(a.payload_truncated for a in summary.actions):
      parts.append(" truncated ", style=_TONE_STYLES["warning"])
  ```
  Optionally: also render a remediation hint below (same `_remediation_row` mechanism already used for chip remediations).
- `Action.payload_truncated` is the correct field (set by `_truncate_payload()` in `tool_result_parse.py` when copy body/err exceeds `_PAYLOAD_CAP`). `ResultSummaryV4` has no `payload_truncated` field.
- No changes to parse layer needed; field already set.

**Tests:** 1 new test in `tests/tui/test_tool_panel.py`:
- `test_payload_truncated_chip_shown` — chip present when `payload_truncated=True`

**Files:** `hermes_cli/tui/tool_panel.py §FooterPane._rebuild_chips`

---

### P0-4 — ToolPanelHelpOverlay not in dismiss loop

**Description:** `?` opens `ToolPanelHelpOverlay` but it is not in `_dismiss_all_info_overlays()` and not handled in the escape Priority -2 block in `app.py §on_key`. If escape doesn't reach it, user is stuck.

**Root cause:** `ToolPanelHelpOverlay` was added to `overlays.py` but not wired into the app-level dismiss infrastructure.

**Fix:**
- Add `ToolPanelHelpOverlay` to the escape Priority -2 dismiss block in `app.py §on_key`:
  ```python
  for cls in (HistorySearchOverlay, ..., ToolPanelHelpOverlay):
      try:
          self.query_one(cls).remove()  # info overlays are Widgets, not Modal — use remove() not dismiss()
      except NoMatches:
          pass
  ```
- Add `ToolPanelHelpOverlay` to `_dismiss_all_info_overlays()` (same `remove()` pattern used by HelpOverlay, CommandsOverlay, etc.).
- Add `Binding("escape", "action_close", show=False)` + `action_close = self.remove` on `ToolPanelHelpOverlay` itself as belt-and-suspenders.

**Tests:** 1 new test in `tests/tui/test_tool_panel.py`:
- `test_help_overlay_dismissed_by_escape` — overlay gone after escape keypress

**Files:** `hermes_cli/tui/app.py §on_key/_dismiss_all_info_overlays`, `hermes_cli/tui/overlays.py §ToolPanelHelpOverlay`

---

### P0-5 — Diff path parsing grabs wrong file from `---` in body content

**Description:** `inject_diff()` uses `---` as the marker to find the old-file path. If tool body content contains `---` (YAML separator, markdown divider), the wrong path gets captured and shown in the ToolHeader.

**Root cause:** Pattern matches bare `---` without requiring the standard git diff `--- a/` prefix.

**Fix:**
- Change `_DIFF_OLD_RE` / `_DIFF_NEW_RE` in `tool_blocks.py` to require the standard `a/`/`b/` prefix:
  ```python
  _DIFF_OLD_RE = re.compile(r"^--- (a/(.+)|/dev/null)")
  _DIFF_NEW_RE = re.compile(r"^\+\+\+ (b/(.+)|/dev/null)")
  ```
- Extract path: `m.group(2)` gives the path without the `a/` prefix (group 2 is the capturing group inside `a/(.+)`); it is `None` when the match is `/dev/null`, so `m.group(2) or None` is the safe extraction.
- In `inject_diff()`, use `m.group(2) or None` for both old/new path; if both are None (`/dev/null` → `/dev/null`), `_diff_file_path` stays None.
- If no match found at all, `_diff_file_path` stays `None` — header renders without crash (already guarded).

**Tests:** 2 new tests in `tests/tui/test_tool_blocks.py`:
- `test_diff_path_ignores_yaml_separator` — `---` in body doesn't become diff path
- `test_diff_path_git_format_parsed` — `--- a/foo/bar.py` → path `foo/bar.py`

**Files:** `hermes_cli/tui/tool_blocks.py §inject_diff/_DIFF_OLD_RE/_DIFF_NEW_RE`

---

## P1 Issues

### P1-1 — Tools overlay frozen; running tools show stale duration

**Description:** `ToolsScreen` takes a snapshot at open time. Tools still executing show frozen durations with no live update. The "● live" staleness indicator implies currency but only measures time since overlay opened.

**Fix:**
- Add `_refresh_timer: Timer | None = None` on `ToolsScreen`.
- In `on_mount()`: read the snapshot rows; if any row has its in-progress state True (verify attribute name by reading live `ToolsScreen` snapshot data — likely `row.end_time is None` or `row.in_progress`), start `self._refresh_timer = self.set_interval(2.0, self._auto_refresh)`.
- `_auto_refresh()`: calls the existing snapshot refresh method (verify name — likely `action_refresh()` or `_rebuild_rows()`); after refresh, checks if any rows still in-progress; if none, cancels `self._refresh_timer` and sets it to None.
- Stop timer in `on_unmount()`: `if self._refresh_timer: self._refresh_timer.stop(); self._refresh_timer = None`.
- Update staleness text: "● live (auto)" when `_refresh_timer is not None`, "○ stale" otherwise.
- **Pre-implementation:** read `tools_overlay.py §ToolsScreen.on_mount/_render_staleness` to confirm attribute names before coding.

**Tests:** 2 new tests in `tests/tui/test_tools_overlay.py`:
- `test_auto_refresh_starts_when_tool_in_progress`
- `test_auto_refresh_stops_when_no_in_progress_tools`

**Files:** `hermes_cli/tui/tools_overlay.py`

---

### P1-2 — Edit-cmd action overwrites unsaved HermesInput content

**Description:** `action_edit_cmd()` does `input_widget.value = cmd_text`. If user had started typing a message, it's silently replaced. No warning, no save-to-history.

**Fix:**
- Before overwriting, check `input_widget.text.strip()`:
  - If non-empty: append to input history ring. **Pre-implementation:** read `input_widget.py §action_submit` to find the exact history append call (likely `self._history.append(text)` or `self._save_to_history(text)` on `HermesInput`). Use the same pattern.
  - Then set `input_widget.load_text(cmd_text)` or `input_widget.replace(cmd_text)` (read live code to confirm which sets the value correctly for multiline TextArea).
  - If empty: call `input_widget.load_text(cmd_text)` directly.
- Flash hint via `self.app._show_hint("previous input saved to history")` or the existing hint flash mechanism.

**Tests:** 1 new test in `tests/tui/test_ux_phase4_p1.py`:
- `test_edit_cmd_saves_existing_input_to_history`

**Files:** `hermes_cli/tui/tool_panel.py §action_edit_cmd`

---

### P1-3 — Omission bar labels stale when bar hidden then shown

**Description:** `_refresh_omission_bars()` skips `set_counts()` when `display == False`. When bar becomes visible again, labels show last-set values even if lines changed since.

**Fix:**
- Remove the `display` guard from `_refresh_omission_bars()`.
- Always call `set_counts()` regardless of bar visibility; the bar itself handles display.
- Guard is still needed on `is_mounted` to prevent calling before DOM attach.

**Tests:** 1 new test in `tests/tui/test_omission_bar.py`:
- `test_counts_updated_while_bar_hidden`

**Files:** `hermes_cli/tui/tool_blocks.py §_refresh_omission_bars`

---

### P1-4 — AGENT shimmer jumps on overloaded event loop

**Description:** `_thinking_shimmer(elapsed_s)` computes phase from wall clock. When event loop is behind, `elapsed_s` jumps by >1 phase unit between renders, causing the shimmer to teleport rather than scroll.

**Fix:**
- Track `_shimmer_phase: float = 0.0` as an instance attribute on `StreamingToolBlock`.
- Each `_update_microcopy()` call (AGENT category only): increment `_shimmer_phase += 0.05` (constant delta regardless of wall clock), wrap at 2.0.
- Change `microcopy_line()` signature in `streaming_microcopy.py`: replace `elapsed_s: float` with `shimmer_phase: float = 0.0` for the AGENT shimmer path. Keep `elapsed_s` for the elapsed suffix logic — both params needed.
  Updated signature: `microcopy_line(..., elapsed_s: float = 0.0, shimmer_phase: float = 0.0, ...)`.
- `_thinking_shimmer()` renamed to `_thinking_shimmer(shimmer_phase: float)` — takes pre-computed phase, not wall-clock elapsed.
- This makes shimmer advance at a constant apparent rate regardless of render frequency.

**Tests:** 1 new test in `tests/tui/test_streaming_microcopy.py`:
- `test_shimmer_phase_increments_linearly`

**Files:** `hermes_cli/tui/tool_blocks.py §_update_microcopy`, `hermes_cli/tui/streaming_microcopy.py §_thinking_shimmer`

---

### P1-5 — MCP tool names mangled in tools_overlay Gantt rows

**Description:** `tools_overlay.py` builds label from `tool_name` directly. For `mcp__github__create_issue` this shows the raw underscore-separated name rather than `github::create_issue()` as rendered in the actual ToolHeader.

**Fix:**
- In `render_tool_row()`, derive the spec first: `spec = spec_for(tool_name)`, then apply `header_label_v4(tool_name, tool_input, spec)` for the label column — same function used by `ToolHeader._render_v4()`.
- Import `header_label_v4` from `hermes_cli.tui.tool_blocks` and `spec_for` from `hermes_cli.tui.tool_category`.
- This ensures Gantt labels are consistent with panel headers.

**Tests:** 1 new test in `tests/tui/test_tools_overlay.py`:
- `test_mcp_tool_label_uses_header_label_v4`

**Files:** `hermes_cli/tui/tools_overlay.py §render_tool_row`

---

### P1-6 — Secondary args row vanishes permanently when streaming starts

**Description:** `ToolBodyContainer.set_microcopy()` removes the `--secondary-args` class (and therefore hides the secondary args text). Once streaming starts, secondary args (e.g., `cwd: /project`, `env: DEBUG=1`) are gone for the rest of the tool lifecycle.

**Fix:**
- Move secondary args out of the microcopy slot. Add a dedicated `_secondary_row: Static` above `ToolBodyContainer` in `BodyPane.compose()`.
- `_secondary_row` is always visible when non-empty, independent of microcopy state.
- `BodyPane.update_secondary_args(text: str)` sets `self._secondary_row.update(text); self._secondary_row.display = bool(text)`.
- Current callers of secondary args: `StreamingToolBlock.__init__` calls `self._body.update_secondary_args()` — `self._body` is the `ToolBodyContainer`. After the move, callers need updating. Preferred approach: add a passthrough `update_secondary_args(text)` on `StreamingToolBlock` that calls `self._panel.query_one(BodyPane).update_secondary_args(text)`. Wrap in `try/except NoMatches` for the case where the block isn't yet wrapped in a panel.  
- **Pre-implementation:** read `tool_panel.py §BodyPane.compose` to confirm `BodyPane` attribute name for `ToolPanel` (likely `_body_pane` or accessed via `query_one(BodyPane)`).
- Remove `_secondary_text`, `update_secondary_args()`, and CSS secondary-args logic from `ToolBodyContainer`.
- CSS: `BodyPane ._secondary-row { color: $text-muted; opacity: 0.6; text-style: italic; height: 1; display: none; }` (hidden when empty)

**Tests:** 2 new tests in `tests/tui/test_tool_panel.py`:
- `test_secondary_args_visible_during_streaming`
- `test_secondary_args_persists_after_microcopy_set`

**Files:** `hermes_cli/tui/tool_panel.py §BodyPane`, `hermes_cli/tui/tool_blocks.py §ToolBodyContainer`, `hermes_cli/tui/hermes.tcss`

---

### P1-7 — No "paths are clickable" affordance hint for users

**Description:** OSC 8 hyperlinks in tool output are applied silently. Users in supported terminals have no indication that file paths are clickable. The focus-hint row shows `o open` but only when the block is focused.

**Fix:**
- When a `ToolPanel` gains focus AND the block's `ToolHeader._path_clickable` is True AND `osc8.is_supported()` returns False (fallback terminal), emit a one-shot hint via the existing hint system.
- Gated by `HermesApp._path_open_hint_shown: bool = False` — set True after first hint; never shown again in that session.
- In `ToolPanel.on_focus()`: define `class PathFocused(Message): panel: "ToolPanel"` (inner class on ToolPanel). Post `self.post_message(ToolPanel.PathFocused(self))`.
- In `HermesApp`: add handler `on_tool_panel_path_focused(event: ToolPanel.PathFocused)`. Check `_path_open_hint_shown`, `event.panel.query_one(ToolHeader)._path_clickable`, `not osc8.is_supported()`. If all true: flash hint using the existing pattern (`self._hint_text = "press o to open file"; self.set_timer(2.0, lambda: setattr(self, '_hint_text', ""))`) and set `_path_open_hint_shown = True`.
- **Pre-implementation:** read `app.py §_hint_text/_flash_hint_expires` to confirm the exact hint flash pattern used elsewhere (e.g., `_show_status_hint()` or direct reactive assignment).
- In terminals with OSC 8, paths are self-evidently clickable — no hint needed.

**Tests:** 1 new test in `tests/tui/test_tool_panel.py`:
- `test_open_hint_shown_on_first_path_tool_focus_without_osc8`

**Files:** `hermes_cli/tui/app.py §on_tool_panel_path_focused/_path_open_hint_shown`, `hermes_cli/tui/tool_panel.py §on_focus/PathFocused`

---

### P1-8 — Tools overlay export fails silently outside `.hermes/` dir

**Description:** Export writes to `.hermes/tools_TIMESTAMP.json`. If `.hermes/` doesn't exist or isn't writable, `OSError` is swallowed and user sees nothing.

**Fix:**
- Wrap export write in `try/except OSError as e`.
- On failure: flash error in overlay status label: `"Export failed: {e.strerror}"` for 3s.
- On success: flash path: `"Exported to .hermes/tools_TIMESTAMP.json"`.
- Also: `mkdir(parents=True, exist_ok=True)` before writing.

**Tests:** 2 new tests in `tests/tui/test_tools_overlay.py`:
- `test_export_success_shows_path`
- `test_export_failure_shows_error`

**Files:** `hermes_cli/tui/tools_overlay.py §_action_export`

---

### P1-9 — Group collapse hides all children with no escape

**Description:** Collapsing a `ToolGroup` (Enter or GroupHeader click) hides all child `ToolPanel`s. No way to inspect a single panel without expanding the whole group. Painful for write groups with multiple files.

**Fix:**
- Add a "peek" action on `ToolGroup`: `shift+enter` expands only the focused child, collapses all others.
- `ToolGroup.action_peek_focused()`: 
  ```python
  panels = list(self.query(ToolPanel))
  # has_focus = panel itself has focus; walk_children for deeply nested focus
  focused = [p for p in panels if p.has_focus or any(c.has_focus for c in p.walk_children())]
  if not focused:
      focused = panels[:1]  # fallback: first panel
  for p in panels:
      p.collapsed = (p not in focused)
  ```
- Note: Do NOT use `has_class("--focus-within")` — that's a CSS pseudo-class, not a Python method. Use `p.has_focus` (panel itself) or `walk_children()` to detect nested focus.
- Binding: `Binding("shift+enter", "peek_focused", "peek focused")` on `ToolGroup`.
- `GroupHeader.render()`: when group is collapsed and `len(panels) > 1`, append dim `"  shift+enter to peek"` suffix to the rendered text.

**Tests:** 2 new tests in `tests/tui/test_tool_group.py` (new file):
- `test_peek_expands_focused_only`
- `test_peek_hint_shown_on_multi_child_group`

**Files:** `hermes_cli/tui/tool_group.py §GroupBody/GroupHeader`

---

### P1-10 — Rate deque window inaccurate at high throughput

**Description:** `StreamingToolBlock._rate_samples: deque(maxlen=20)` computes `_bytes_per_second()` by filtering to last 2s. At high throughput (shell tools, fast file writes), 20 samples can arrive in <1s, shrinking the actual window below 2s without feedback.

**Fix:**
- Increase `maxlen` to 60 (supports 30fps × 2s comfortably).
- No config needed; the 2s filter already handles the denominator correctly.

**Tests:** 1 new test in `tests/tui/test_tool_blocks.py`:
- `test_rate_deque_maxlen_is_60`

**Files:** `hermes_cli/tui/tool_blocks.py §StreamingToolBlock.__init__`

---

## P2 Issues

### P2-1 — Copy flash (1.5s) vs flash_header TTL (1.2s) mismatch

**Description:** Flash hint shows for 1.2s (`_flash_expires` TTL) but `_copy_text_with_hint()` posts a 1.5s visual. On back-to-back copies, first flash disappears before second starts — gap is visible.

**Fix:** Unify both to 1.2s. Change `_copy_text_with_hint()` flash duration to 1.2s.

**Tests:** No new test needed (timing-only change; existing flash tests cover behavior).

**Files:** `hermes_cli/tui/tool_panel.py §_copy_text_with_hint`

---

### P2-2 — Body renderer fallback shows no user-visible indicator

**Description:** `BodyPane.__init__` catches all renderer exceptions, falls back to `PlainBodyRenderer()`, and logs only to debug. User sees plain text with no explanation.

**Fix:**
- Add `--body-degraded` CSS class to `BodyPane` when fallback fires.
- CSS: `BodyPane.--body-degraded { border-left: solid $warning; }`
- Same pattern as `--header-degraded` on `ToolHeader`.

**Tests:** 1 new test in `tests/tui/test_tool_panel.py`:
- `test_body_degraded_class_on_renderer_exception`

**Files:** `hermes_cli/tui/tool_panel.py §BodyPane.__init__`, `hermes_cli/tui/hermes.tcss`

---

### P2-3 — VISION category missing `$tool-vision-accent` CSS var and seed spec gaps

**Description:** `ToolCategory.VISION` has a `CategoryDefaults` entry (already present in live code), but the referenced `tool-vision-accent` TCSS variable is not declared in `hermes.tcss` or `COMPONENT_VAR_DEFAULTS`. Any tool that resolves to VISION category renders with a broken/missing accent. Additionally, `view_image` and `analyze_image` lack seed `ToolSpec` entries (only `vision` and `vision_analyze` exist).

**Fix:**
- Do NOT add a new `_CATEGORY_DEFAULTS` entry — VISION already has one with:
  - `default_collapsed_lines: 10` (existing value; 25 would be too high for non-verbose vision output)
  - `ascii_fallback: "V"`
  - `accent_var: "tool-vision-accent"`
  - `glyph_var: "tool-glyph-vision"`
- Add `$tool-vision-accent` to `hermes.tcss` (near the other `$tool-*-accent` declarations).
- Add `"tool-vision-accent"` to `COMPONENT_VAR_DEFAULTS` in `theme_manager.py`.
- Add seed specs for `view_image`, `analyze_image` in `tool_category.py`:
  ```python
  ToolSpec(name="view_image",    category=_VISION, primary_arg="image_path", primary_result="lines", streaming=False),
  ToolSpec(name="analyze_image", category=_VISION, primary_arg="image_path", primary_result="lines", streaming=False),
  ```

**Tests:** 2 new tests in `tests/tui/test_tool_spec.py`:
- `test_vision_category_has_defaults`
- `test_view_image_classifies_as_vision`

**Files:** `hermes_cli/tui/tool_category.py`, `hermes_cli/tui/hermes.tcss`, `hermes_cli/tui/theme_manager.py`

---

### P2-4 — Shell pipeline grouping 250ms threshold not configurable

**Description:** Two consecutive `bash` calls 300ms apart (common for network + local cleanup patterns) don't group. Threshold is hardcoded.

**Fix:**
- Add `display.shell_pipeline_ms: int = 500` to `DEFAULT_CONFIG`.
- Read at call time (NOT module load) inside the grouping evaluation function: `threshold_ms = get_config().get("display", {}).get("shell_pipeline_ms", 500)`.
- Module-level constant removed to avoid config-not-loaded-yet bugs at import time.
- Default bumped from 250ms → 500ms (empirically more useful for remote tool patterns).

**Tests:** 1 new test in `tests/tui/test_tool_spec.py`:
- `test_shell_pipeline_threshold_configurable`

**Files:** `hermes_cli/tui/tool_category.py`, `hermes_cli/config.py §DEFAULT_CONFIG.display`

---

### P2-5 — Diff attachment 10s window hardcoded

**Description:** `_DIFF_ATTACH_WINDOW_S = 10` hardcoded in `tool_group.py`. Slow file writers or large patches miss the window, leaving orphaned diff blocks.

**Fix:**
- Add `display.diff_attach_window_s: float = 15.0` to `DEFAULT_CONFIG`.
- Read in `tool_group.py` at group evaluation time via `get_config()`.
- Default bumped 10s → 15s.

**Tests:** 1 new test in `tests/tui/test_tool_group.py` (new):
- `test_diff_attach_window_configurable`

**Files:** `hermes_cli/tui/tool_group.py`, `hermes_cli/config.py §DEFAULT_CONFIG.display`

---

### P2-6 — Focus hint row needs narrow-screen truncation

**Description:** `_build_hint_text()` shows up to 8 action hints. On <50-char terminals this wraps to 3+ rows, pushing the tool body out of view.

**Fix:**
- In `_build_hint_text()`, check `self.size.width` (with `or 80` fallback).
- When `width < 50`: show at most 3 hints — prioritize: error hints first, then `? help`, then `c copy`.
- When `width >= 50`: current behavior (all hints).

**Tests:** 1 new test in `tests/tui/test_tool_panel.py`:
- `test_hint_row_truncated_on_narrow_screen`

**Files:** `hermes_cli/tui/tool_panel.py §_build_hint_text`

---

### P2-7 — `[+N more]` artifact chip missing tooltip about `u` key

**Description:** Users see `[+3 more]` chip for truncated artifacts but don't know `u` copies all URLs. No hint.

**Fix:**
- Set `remediation="press u to copy all URLs"` on the `[+N more]` overflow chip. (`Chip.remediation` exists — reuse existing field rather than adding `tooltip`.)
- Only when `any(a.kind == "url" for a in summary.artifacts[_ARTIFACT_DISPLAY_CAP:])`.
- When all overflow artifacts are files (not URLs), set `remediation="press p to copy paths"` instead.

**Tests:** 1 new test in `tests/tui/test_tool_panel.py`:
- `test_artifact_overflow_chip_has_url_remediation`

**Files:** `hermes_cli/tui/tool_panel.py §FooterPane._rebuild_chips`

---

### P2-8 — Icon mode inconsistency: emoji mode missing from `resolve_icon_final`

**Description:** `_artifact_icon(kind)` has emoji/nerdfont/ascii branches. `resolve_icon_final()` only has nerdfont/ascii. In emoji mode, artifact chips get emoji icons but tool headers get NerdFont glyphs.

**Fix:**
- In `resolve_icon_final()`, add an emoji-mode guard at the top before the `nerd_font` path:
  ```python
  from agent.display import get_tool_icon_mode
  if get_tool_icon_mode() == "emoji":
      defaults = _CATEGORY_DEFAULTS.get(spec.category)
      return defaults.ascii_fallback if defaults else "?"
  ```
- Do NOT add a `TOOL_EMOJI_ICONS` dict — there are no safe single-cell emoji available universally. Emoji mode for header icons degrades to `ascii_fallback` (same as ascii mode). The emoji visual difference lives in artifact chips and footers (wider slots), not header icons which are 1-cell constrained.
- The `nerd_font: bool` param continues to govern the nerdfont/ascii decision when not in emoji mode; no signature change needed.

**Tests:** 1 new test in `tests/tui/test_tool_spec.py`:
- `test_resolve_icon_emoji_mode_returns_ascii` — emoji mode for headers returns `ascii_fallback`, not wide emoji (header slot is 1 cell wide)

**Files:** `hermes_cli/tui/tool_category.py §resolve_icon_final`

---

### P2-9 — OmissionBar button states briefly inconsistent during refresh

**Description:** `_refresh_omission_bars()` calls top bar `set_counts()` then bottom bar `set_counts()` separately. Brief window where bars are mismatched.

**Fix:**
- Compute all counts once, then set both bars in a single logical step.
- P1-3 already removes the `display` guard, so bars always get updated when mounted.
- Combined fix (incorporating P1-3):
  ```python
  visible_start = self._visible_start
  visible_end = self._visible_start + self._visible_count
  total = len(self._all_plain)
  if self._omission_bar_top.is_mounted:
      self._omission_bar_top.set_counts(visible_start, visible_end, total)
  if self._omission_bar_bottom.is_mounted:
      self._omission_bar_bottom.set_counts(visible_start, visible_end, total)
  ```
- Both bars read identical snapshot values; `display` guard removed (P1-3); `is_mounted` guard preserved.

**Tests:** No new test (timing-window issue; existing bar tests cover behavior).

**Files:** `hermes_cli/tui/tool_blocks.py §_refresh_omission_bars`

---

### P2-10 — Tools overlay export path may not exist; no mkdir

**Description:** Export writes to `.hermes/tools_TIMESTAMP.json` without ensuring the directory exists. Covered in P1-8 above (`mkdir(parents=True, exist_ok=True)` added). This entry tracks the directory creation explicitly.

**Note:** Fully addressed by P1-8 fix. No separate implementation needed.

---

## Implementation Plan

### Phase 1 — P0 fixes (5 items)
Files: `write_file_block.py`, `execute_code_block.py`, `tool_panel.py`, `app.py`, `overlays.py`, `tool_blocks.py`, `hermes.tcss`
Target: 8 new tests (P0-1: 2, P0-2: 2, P0-3: 1, P0-4: 1, P0-5: 2)

### Phase 2 — P1 fixes (10 items)  
Files: `tools_overlay.py`, `tool_panel.py`, `tool_blocks.py`, `streaming_microcopy.py`, `tool_group.py`, `app.py`, `hermes.tcss`
Target: 14 new tests (P1-1: 2, P1-2: 1, P1-3: 1, P1-4: 1, P1-5: 1, P1-6: 2, P1-7: 1, P1-8: 2, P1-9: 2, P1-10: 1)

### Phase 3 — P2 fixes (10 items, P2-10 rolled into P1-8)  
Files: `tool_panel.py`, `tool_category.py`, `tool_group.py`, `config.py`, `hermes.tcss`, `theme_manager.py`
Target: 8 new tests (P2-1: 0, P2-2: 1, P2-3: 2, P2-4: 1, P2-5: 1, P2-6: 1, P2-7: 1, P2-8: 1, P2-9: 0, P2-10: 0)

**Total new tests: ~30**

---

## Non-Goals

- Restructuring the ToolPanel/ToolBlock architecture
- Changing `ResultSummaryV4` schema
- Modifying `_on_tool_complete` in `cli.py` (out of scope for UX fixes)
- Rewriting `OmissionBar` (separate spec exists)
- Fixing rate deque accuracy beyond maxlen increase (P1-10)
