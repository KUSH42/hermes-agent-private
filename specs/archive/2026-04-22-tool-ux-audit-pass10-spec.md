# Tool UX Audit — Pass 10 Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-22
**Branch:** `feat/tool-ux-pass10` off `main` (or `feat/textual-migration`)
**Scope:** Output panel + tool block rendering. Addresses 19 issues across themes A–J from the 2026-04-22 audit.
**Predecessors:** Pass 6 (merged 2026-04-22; 19 fixes). Passes 7/8/9 are partial-draft specs — this pass supersedes any overlapping items.

---

## 0 · Goals

Collapse redundant rendering paths into a single source of truth per fact (header, duration, error, collapse, grouping). Preserve all user-visible signals; remove the visual noise that survives from half-completed v2→v4 migrations. Make auto-behaviors legible instead of silent.

**Non-goals:** no new animation, no new overlays, no theme rework. Do not touch SubAgentPanel's 3-state `CollapseState` (it legitimately distinguishes compact from collapsed).

**Backwards compat:** `detail_level: reactive[int]` and `set_result_summary_v4` aliases are retired — no external callers remain (memory confirms, re-verify with `grep`).

---

## 1 · Themes → fixes → phases

| # | Theme | Severity | Phase |
|---|---|---|---|
| A1 | Dual ToolHeaderBar + ToolHeader | **P0** | 1 |
| A2 | Three places carry error info | P1 | 1 |
| A3 | Duration rendered twice | P1 | 1 |
| B1 | Focus hint row overload (14→6) | P1 | 2 |
| B2 | `?` ↔ `F1` swap (menu vs help) | P2 | 2 |
| C1 | Four collapse representations | P1 | 3 |
| C2 | Enter vs Space both toggle | P2 | 3 |
| D1 | Three gutters per nested child | P1 | 4 |
| D2 | Depth indent + grouped padding stack | P2 | 4 |
| E1 | Completion visual storm | P1 | 5 |
| E2 | `--minified` silent hide | **P0** | 5 |
| F1 | Error banner is a mounted widget | P1 | 1 (folds into A2) |
| F2 | Error glyph replaces tool icon | P2 | 1 |
| G1 | OmissionBar 6 buttons | P2 | 6 |
| H1 | CSS grouping + ToolGroup widget both on | P2 | 6 |
| I1 | `close_box` defensive re-add | P2 | 7 |
| I2 | Reasoning stub click-hint redundancy | P2 | 7 |
| J1 | ExecuteCodeBlock first-line-as-label | P2 | 7 |
| J2 | WriteFileBlock dual Static widgets | P2 | 7 |

Phases are ordered so each phase merges independently; later phases do not read state that earlier phases removed.

---

## 2 · Phase 1 — Consolidate the tool header (A1, A2, A3, F1, F2)

### A1 · Kill ToolHeaderBar; keep ToolHeader as sole header

**Decision:** eliminate `hermes_cli/tui/tool_header_bar.py` entirely. `ToolHeader._render_v4` (`tool_blocks/_header.py:615+`) already renders the full segment set (glyph, label, arg-summary, result-pill, line-count, chevron, duration). `ToolHeaderBar` is the residual of a half-landed v4 migration and duplicates every segment.

**Why this direction (not the reverse):** `ToolHeader` owns `_render_v4`, `flash_success`/`flash_error`, `flash_rerun`, `_last_state`, `_error_kind` → `_error_kind_display`, `_primary_hero`, `_is_child_last`. Tests and 80% of Pass 6 callers already use these. `ToolHeaderBar` is a thinner widget with a separate timer (`DurationChip._timer`) that merely duplicates existing functionality.

**Touch points:**

1. **Delete `hermes_cli/tui/tool_header_bar.py`** (and `hermes_cli/tui/result_pill.py` — `ResultPill` is only consumed by `ToolHeaderBar`).

2. **Delete `_PanelContent` class** (`tool_panel.py:80–96`). It is defined solely as "wrapper for ToolHeaderBar + BodyPane". After deletion, `ToolPanel.compose` yields `self._body_pane` (and `self._footer_pane`) directly — no wrapper.

3. **`tool_panel.py:541, 550`** — remove `self._header_bar` attribute and the `ToolHeaderBar(label=...)` constructor call from `ToolPanel.__init__`.

4. **`tool_panel.py:840–940`** — `set_result_summary` replaces `self._header_bar.set_state(...)` / `set_kind(...)` calls with direct attribute assignment on `self._block._header` (the ToolHeader inside BodyPane). Preserve ordering (see E1).

5. **`tool_panel.py`** — all `self._header_bar.flash_*` → route to `self._block._header.flash_*` (already supported in ToolHeader).

6. **`tool_panel.py:1692–1693`** — `on_tool_header_bar_clicked` cycles `detail_level` (deleted in C1). Replace with a plain `on_tool_header_clicked` that toggles `self.collapsed`. Ensure `ToolHeader` posts a `Clicked` message on `on_click` (already does via `_block`).

7. **`_app_watchers.py:84,103`** — `watch_compact` iterates `self.query(ToolHeaderBar)` to sync `--compact` on each bar. After deletion, replace with `self.query(ToolPanel)` and sync the `--compact` class on the panel itself (where it was already being applied in compact mode).

8. **`_header.py:276`** — comment reads `# A2: line count moved to ToolHeaderBar only; not rendered here`. Line count must be restored to `_render_v4` as a tail segment (after `detail_level`/`ArgSummary`). Without this, line count disappears entirely when ToolHeaderBar is deleted.

9. **`tool_panel.py:629`** — `# Sync ToolHeaderBar chevron` block must be removed or rewritten to sync chevron on `ToolHeader` directly.

10. **TCSS (`hermes.tcss:587–697`)** — drop all `ToolHeaderBar { … }`, `DurationChip { … }`, `ResultPill { … }`, `LineCountChip { … }`, `ArgSummary { … }`, `Chevron { … }` rules. Keep any equivalent rules already on `ToolBlock`, `ToolHeader`, `_header` sub-selectors. Verify each before deleting.

11. **Import cleanup** — `tool_panel.py:44` imports `ToolHeaderBar`; `_app_watchers.py:84` imports it lazily. Remove both.

**Test updates:** any test that does `panel.query_one(ToolHeaderBar)` or patches `_header_bar` is updated to `panel._block._header` (the inner ToolHeader). Add one test: `test_single_header_row` — asserts only one header-class widget is mounted per ToolPanel.

**Risk:** `flash_rerun`, `flash_success`, `flash_error` may have different transition durations between the two widgets. Before deleting, diff the two and lift any missing behavior into `ToolHeader`.

### A2 · One error surface (folds F1)

Today errors appear in: (a) red glyph + hero text on ToolHeader, (b) mounted `.error-banner` Static between header and body, (c) remediation row in FooterPane, (d) error chips in FooterPane. Four places; user must scan all four.

**Decision:** the mounted `.error-banner` is removed. Its two responsibilities — the kind/type string ("⏱ Timeout", "🔒 Auth failed") and the remediation line — move into FooterPane's `_remediation_row` (`tool_panel.py:229`), which is already the intended home for remediation. ToolHeader keeps its red glyph + error-kind adjacent chip (see F2); no hero text on error (hero is for success summaries like ✓ 42 lines).

**Rendering:**
- `FooterPane._remediation_row` gains a leading error-kind badge: `"⏱ Timeout · try --timeout 60 or shorter query"`. Single Static, red-styled via new CSS class `footer-remediation--error`.
- Dismiss key `x` binds to `FooterPane.action_dismiss_error_banner` (rename: `action_dismiss_error_remediation`). Dismissal removes the error styling and clears the text only (row stays for non-error content).
- `tool_panel.py:922–935` — remove `banner = _Static(…, classes="error-banner")` and its `_block.mount(banner, after=header)` call. Remove `action_dismiss_error_banner` from `ToolPanel.BINDINGS` → re-add as delegation to footer.
- TCSS: remove `.error-banner { … }` rules. Add `FooterPane > .footer-remediation--error { color: $error; }`.

**Tests:** new `test_error_remediation_in_footer_only`: simulate timeout result, assert no `.error-banner` widget, assert `_remediation_row.renderable` contains `"⏱ Timeout"` and the mitigation hint, assert `footer-remediation--error` class present.

### A3 · Single duration source

`ToolHeader._render_v4` already emits a `("duration", ...)` segment (`_header.py:238`). Remove the parallel timer living on the now-deleted `DurationChip`. Already handled by A1.

Remaining work: ensure `ToolHeader` has its own `set_interval(0.5, self.refresh)` driver while the tool is streaming. Add `_duration_timer: Timer | None` on `ToolHeader`; start in the streaming state setter, stop on completion (final duration is captured on `_completed_at` and re-rendered statically). Tests: verify timer starts once, stops on `set_result_summary`.

### F2 · Error badge, not icon replacement

`_header.py:187–195` currently swaps the tool icon for `⏱ / 🔒 / etc.` via `_error_kind_display`. Loses tool identity at the worst time.

**Fix:** keep the tool glyph as the first segment. Append an adjacent red badge segment `"⏱"` (or `"🔒"`, etc.) directly after the glyph, before the label. `_render_v4`:
```
segments = [glyph, (error_kind_badge if error else None), label, arg_summary, …]
```
Badge style: red background chip, 1-cell wide. No wrapping label — the kind (`Timeout`, `Auth`) moves fully into the footer remediation row (A2).

Accessibility: when `accessibility_mode()`, badge is ASCII `"[TO]"` / `"[AUTH]"` / `"[!]"`.

---

## 3 · Phase 2 — Hint row (B1, B2)

### B1 · Three-tier hint model

`_build_hint_text` (`tool_panel.py:1447–1548`) today enqueues up to 14 distinct hints; caps at 6 (wide) or 3 (narrow). Multiple variants of "copy" (`c` plain, `C` ANSI, `H` HTML, `I` invocation) are top-shelf real estate for features that belong in the help overlay.

**Tier model:**

- **Primary (always, max 2):** context-appropriate Enter action + `c copy`.
  - On streaming panels: `Enter follow`.
  - On completed panels: `Enter toggle` + `c copy`.
  - On error panels: `Enter toggle` + `x dismiss`.
- **Contextual (conditional, max 2):** reads current state.
  - Streaming → `f tail` (if `_follow_tail` available).
  - Long output (>50L) → `* all`, `+/- lines`.
  - URL present in output → `o open`.
  - Stderr present → `e stderr`.
  - Paths in output → `p paths`.
- **Power (overlay only):** `C`, `H`, `I`, `u`, `O`, `⇧↵`, `j/k` — surfaced in the help overlay (triggered by `F1` after B2 swap; see B2). Never in hint row.

**Implementation:**
- `_build_hint_text` rewritten around a list `[primary[:2], contextual[:2]]`. Narrow mode shows only primary (2 hints); wide mode shows primary + up to 2 contextual (4 hints total, well under the current cap). Append `"  F1"` (not `?`) if any power hints were dropped — since after B2, `F1` opens help.
- Remove `C/H/I` handling from the hint-building path; bindings stay active but invisible.
- Add unit test `test_hint_primary_tier_on_streaming` / `…_completed` / `…_error`; verify max 4 visible hints in wide, max 2 in narrow; verify `F1` overflow indicator appears only when power hints exist.

**Help overlay update:** `ToolPanelHelpOverlay` gains sections "Primary", "Contextual", "Power" matching the tiers, so power keys are discoverable.

### B2 · Swap `?` ↔ `F1`

Current (post-Pass 6): `?` → help, `F1` → context menu. Global mental model is F1=help. Swap:
- `Binding("f1", "show_help", …)`
- `Binding("question_mark", "show_context_menu", …)`

Touch: `tool_panel.py:497,500`. Update `ToolPanelHelpOverlay` copy. Update any tests referencing the old bindings.

Note: memory record `project_tool_ux_pass6.md` lists G1 as "? → show_help, F1 → show_context_menu". This pass reverses that deliberately (prior reasoning was "vim `?`"; user-facing consistency with standard help conventions wins). Update memory after merge.

---

## 4 · Phase 3 — Collapse state (C1, C2)

### C1 · One reactive: `collapsed: bool`

Retire four of the five collapse flags on `ToolPanel` / `ToolHeader`:

| Today | After |
|---|---|
| `ToolPanel.collapsed: reactive[bool]` | keep |
| `ToolPanel.detail_level: reactive[int]` | **delete** |
| `ToolPanel.watch_detail_level` | **delete** |
| `ToolPanel._user_collapse_override: bool` | **delete**; replaced by `_auto_collapsed` |
| `ToolHeader.collapsed: reactive[bool]` | keep (mirrors parent; already synced) |
| `SubAgentPanel.collapse_state: CollapseState` | keep (3-state is legit) |
| `ChildPanel._compact_mode: bool` | keep (distinct from collapsed) |

**Pre-flight grep:** before deleting `detail_level`, run:
```
grep -rn "detail_level" hermes_cli/ tests/
```
83 matches exist in `tests/tui/` (confirmed). Migrate: `detail_level = 0` → `collapsed = True`; `detail_level = 1/2/3` → `collapsed = False`. If any test asserts `panel.detail_level == N`, replace with `panel.collapsed == (N == 0)`.

**Methods that write `detail_level` — must be deleted or rewritten:**
- `set_l0`, `set_l1`, `set_l2`, `set_l3` (`tool_panel.py:967–988`) — rewrite to `collapsed = True/False`.
- `inc_detail_level`, `dec_detail_level` (`tool_panel.py:990–1000`) — rewrite as `collapsed = not collapsed` toggle or delete if no external callers.
- `watch_detail_level` stub (`:1002–1003`) — delete.
- `_pre_collapse_level` attribute (written in `action_toggle_l0_restore`, deleted in C2) — also deleted.

**Auto-collapse tracking:** replace `_user_collapse_override` with `_auto_collapsed: bool`. Set to `True` when auto-collapse fires; set to `False` on any user Enter keypress. This single flag answers "should we suppress re-auto-collapse after user expanded?" cleanly.

**Touch points:** `tool_panel.py:506–520`, `:997–1010` (watch_detail_level removal), `:1596–1615` (action toggles). StatusBar currently reads `browse_detail_level: reactive[int]` — that is distinct (browse mode detail level, not per-panel) and stays.

### C2 · One toggle key (Enter)

After C1, `toggle_l0_restore` has no distinct meaning from `toggle_collapse`. Remove `action_toggle_l0_restore` and its Space binding. Space becomes page-down scroll (inherited from container default), matching pager convention.

- `tool_panel.py:473` — delete Space binding.
- `tool_panel.py:1600–1615` — delete `action_toggle_l0_restore`.
- Tests: `test_space_page_scrolls`, `test_space_no_longer_toggles`.
- Update `ToolPanelHelpOverlay` and hint tiers (B1) accordingly.

**Note:** `ChildPanel` has its own `space → toggle_compact` (Pass 6 memory). That stays; ChildPanel's compact is distinct from ToolPanel's collapsed.

---

## 5 · Phase 4 — Nested panel gutters (D1, D2)

### D1 · Suppress redundant chrome inside ChildPanel

At depth ≥ 1, a child tool call today renders (post-Phase-1 state, `_PanelContent` already deleted):
1. `ToolAccent` (1-cell left bar, from ToolPanel compose)
2. `self._body_pane` (BodyPane containing ToolHeader)
3. `FooterPane`
4. Hint row

Stacked inside `SubAgentBody { border-left: vkey }`. Three vertical gutters: vkey border, accent bar, header's `  ┊` gutter, plus tree characters (`╰─` / `├─`) — all before the label. At depth 2 that is 4 left-side columns for a panel that may only be 20 cells wide.

**Fix — override compose in ChildPanel:**
```python
class ChildPanel(ToolPanel):
    def compose(self) -> ComposeResult:
        # No ToolAccent: SubAgentBody's vkey border is the parent-child connector.
        yield self._body_pane
        yield self._footer_pane
```

**ToolHeader in ChildPanel context** drops the `┊` gutter glyph when `self._is_child` is True. Add `_is_child: bool` attribute on ToolHeader, set by ChildPanel. `_render_v4` conditionally omits the gutter prefix.

**Test:** `test_child_panel_single_gutter` — mount a SubAgentPanel with one ChildPanel, assert the rendered column count per row: outer vkey(1) + padding(1) + header(rest). No additional gutter characters.

### D2 · Cap total indent

TCSS: `ToolPanel.tool-panel--grouped { padding-left: 2 }` should NOT stack inside `SubAgentBody`. Scope rule:

```css
/* Only apply grouped padding to top-level groups, not children of SubAgentBody */
ToolPanel.tool-panel--grouped { padding-left: 2; }
SubAgentBody ToolPanel.tool-panel--grouped { padding-left: 0; }
```

Keep `SubAgentPanel.--depth-{1,2,3}` as the sole indent driver within a subagent. Total left budget capped at 6 cells at depth 3.

**Important — H1 interaction:** Phase 6 (H1) deletes the `.tool-panel--grouped` class entirely, making D2's rule dead code. If both phases are implemented in the same branch, implementors may skip D2's TCSS rule and rely solely on Phase 6's `SubAgentBody ToolGroup > ToolPanel { padding-left: 0 }` fix instead.

**Test:** `test_grouped_child_no_extra_padding` — verify rendered `padding-left` on a grouped ChildPanel inside SubAgentBody is 0.

---

## 6 · Phase 5 — Completion transition (E1, E2)

### E1 · Sequenced completion

`set_result_summary` today fires ~10 side effects in one frame: accent state, classify, swap renderer, auto-collapse, flash, mount banner (removed in A2), toggle footer, maybe mini (silent hide), schedule 3 age timers, post Completed message. User sees a jitter; can't tell what happened.

**Sequence (two ticks):**

Tick 0 (synchronous, `set_result_summary`):
1. Update header state (glyph + label final color)
2. Apply classify → `_swap_renderer` if warranted
3. Populate footer content (remediation, chips, artifacts)
4. Post `Completed` message (ToolGroup recomputes)

Tick 1 (one event-loop turn later, via `self.call_after_refresh`):
5. Auto-collapse (if `_auto_should_collapse`)
6. Flash success/error (skipped if step 5 fires — avoid redundant signal)
7. Mini-mode activation (now `set_interval(0.05)` deferred, see E2 for visibility change)
8. Schedule age timers (`_schedule_age_ticks` already a timer — unchanged)

**Rationale:** steps 1–4 are "land the result"; user sees the outcome first. Steps 5–7 are "tidy up"; happen after the user has had ~16ms to read the row.

**Implementation helper:** add `ToolPanel._post_complete_tidy(summary)` method holding steps 5–8. `set_result_summary` schedules it via `self.call_after_refresh(self._post_complete_tidy, summary)`. Tests confirm header/footer are final before tidy runs.

**Skip-flash rule:** inside `_post_complete_tidy`, if auto-collapse ran, skip flash entirely. Visual signal of "completed + collapsed" is already distinctive.

### E2 · Make mini-mode opt-in + visible handle

`meets_mini_criteria` auto-hides common shell output (`ls`, `pwd`, clean `git status`) via `--minified { height: 0 }`. Invisible handle; audit trail lost.

**Fix:**
- Default `display.auto_mini_mode: false` in config.
- `/density` gains explicit optional argument: `/density auto-mini` enables mini-mode. `/density` with no argument continues to cycle `compact ↔ full` (existing behaviour unchanged). To disable: `/density full` or `/density compact`. Do NOT change the no-arg cycle behaviour — users relying on toggle muscle-memory must not be broken.
- When mini mode is active, panel is NOT `height: 0`. It renders a 1-line collapsed-stub row styled like a chevron: `"▸ bash: ls · ✓ 3L"`. Clicking or pressing Enter expands back to full panel. This matches the ReasoningPanel collapsed-stub pattern (I2).
- **Delete `hermes_cli/tui/tool_panel_mini.py`** — the hover-reveal `ToolPanelMini` widget is removed entirely. The stub row rendered by `--minified` ToolPanel is the sole compact representation.
- `_maybe_activate_mini` in `tool_panel.py:818` is gated on `cli._cfg["display"].get("auto_mini_mode", False)`. When False (default), the method returns immediately without adding `--minified`.
- TCSS: `ToolPanel.--minified { height: 1; }` (was `0`). Add `ToolPanel.--minified BodyPane, ToolPanel.--minified FooterPane, ToolPanel.--minified .hint-row { display: none; }`. Header stays visible as the 1-line stub.
- Remove `hermes.tcss:699–701` (`ToolPanelMini { … }` rules).
- Remove the lazy import `from hermes_cli.tui.tool_panel_mini import ToolPanelMini` at `tool_panel.py:829`.

**Tests:**
- `test_mini_mode_disabled_by_default` — clean `ls` completion leaves `--minified` off.
- `test_mini_mode_opt_in_renders_stub` — with config flag, asserts `--minified` applied, asserts row is 1 cell tall (not 0).
- `test_mini_mode_click_expands` — click on minified panel removes `--minified`.

---

## 7 · Phase 6 — OmissionBar & grouping (G1, H1)

### G1 · Two visible buttons, rest behind "more"

Current OmissionBar (`_shared.py:527–656`) yields six buttons total (bottom + top). Majority of users want "show all" (`*` / `[↓all]`). Mid-buffer paging is niche.

**Fix:**
- Default visible: `[show all]` + `[hide]` on bottom bar; `[↑all]` on top bar.
- Advanced buttons (`[↑+50]`, `[↓+50]`, `[reset]`) hidden behind a `[more ▸]` affordance. Clicking `more` expands the row to show them inline; clicking again collapses.
- Bindings `+`, `-`, `*` stay wired; not surfaced as buttons.
- Cap warning label (`⚠ history capped at 10k lines · N truncated`) stays prominently. Memory record calls this out as "working well — keep"; preserve verbatim.

**Tests:** `test_omission_bar_default_two_buttons`, `test_omission_bar_more_reveals_advanced`.

### H1 · Single grouping path

`_do_apply_group_widget` in `tool_group.py:726–729` adds v2 CSS classes (`group-id-{id}`, `tool-panel--grouped`) even when the v4 `ToolGroup` widget is active. Two systems styling the same panels; padding stacks (fixed by D2 but root cause is two paths).

**Decision:** commit to v4 `ToolGroup` widget. Remove v2 classes.

- Remove `panel.add_class(f"group-id-{group_id}")` and `panel.add_class("tool-panel--grouped")` from `_do_apply_group_widget`.
- Remove `display.tool_group_widget` config flag (v4 always on).
- TCSS: delete `.tool-panel--grouped { padding-left: 2 }` and any `.group-id-*` rules. Keep `ToolGroup`-scoped rules.
- Rewrite the D2 fix in terms of the v4 widget: `SubAgentBody ToolGroup > ToolPanel { padding-left: 0 }`.

**Risk:** v2 classes may still be referenced in older tests or deferred-feature shims. Grep for `tool-panel--grouped` and `group-id-` across `hermes_cli/` and `tests/` before removal.

---

## 8 · Phase 7 — Small fixes (I1, I2, J1, J2)

### I1 · Eliminate the race, not the symptom

`message_panel.py:322–324` has:
```python
# Defensive: finalization must never drop the panel from the transcript,
# even if a concurrent class toggle/race stripped visibility earlier.
self.add_class("visible")
```
This is a patch for a race where some other code path removes `visible` during streaming. Find and fix the root.

**Investigation tasks:**
1. `grep -rn 'remove_class("visible")' hermes_cli/tui/widgets/message_panel.py` — enumerate every remover.
2. For each, trace the call site; identify which fires during streaming (open_box → ... → close_box window).
3. Most likely: `_collapse_stub_toggle` or a `watch_*` that fires before `close_box` due to a reactive change during the stream.
4. Guard that path with `if self._is_streaming: return`; or restructure so the toggle only fires post-finalization.
5. Remove the defensive `add_class("visible")` from `close_box`.

**Tests:** `test_reasoning_panel_stays_visible_during_stream_toggle` — simulate the race (stream in progress + class toggle) and assert the panel is in the transcript without the defensive line.

### I2 · Drop the click-hint tail

`widgets/message_panel.py:229`:
```python
t.append("click to expand", style=f"dim {k}")
```
`▸` glyph + `--closeable:hover { background: $accent 5% }` already signal clickability. The text duplicates hover affordance.

**Fix:** remove the "click to expand" append. Stub reads `"▸ Reasoning collapsed · 42L"`. Tests updated accordingly.

### J1 · ExecuteCodeBlock: keep tool name as label

`execute_code_block.py:263` sets `self._header._label = line.strip()[:60]` — first code line becomes the header label. A script starting with `# plot bar chart` makes the header read "# plot bar chart" as if that were the tool.

**Fix:**
- `self._header._label = "execute_code"` (constant).
- First-line snippet moves to `_arg_summary` (secondary position in the header tail). Truncate to 40 chars.
- On completion, preserve the arg-summary; do not overwrite with result hero.

**Tests:** `test_execute_code_label_constant`, `test_execute_code_first_line_in_arg_summary`.

### J2 · WriteFileBlock: single progress widget

`write_file_block.py:102–105` mounts both `_writing_hint: Static("writing…")` and `_progress_label: Static("")` when `cps == 0`. Once bytes start flowing, the hint becomes redundant.

**Fix:** one Static. Text transitions:
- Initial: `"writing…"`
- First byte update: `"writing · 1.2 KB"`
- Final: unmounted (WriteFileBlock swaps to result summary).

Delete `_writing_hint`; rename `_progress_label` → `_progress`; initial text is `"writing…"`; update logic sets `"writing · {n_bytes_human}"`.

**Tests:** `test_write_file_single_progress_widget`, `test_write_file_progress_text_transitions`.

---

## 9 · Implementation order & per-phase test deltas

| Phase | Focus | Est. new tests | Commits | Notes |
|---|---|---|---|---|
| 1 | Header consolidation (A1/A2/A3/F1/F2) | 22 | 3 | Highest-risk; run full tool-panel test suite; line-count restore mandatory |
| 2 | Hint tiers + binding swap (B1/B2) | 8 | 2 | Memory update after merge; verify B1 overflow uses F1 not ? |
| 3 | Collapse single-source (C1/C2) | 12 | 2 | 83 existing tests touch `detail_level`; mass migrate |
| 4 | Nested gutters (D1/D2) | 7 | 2 | Screenshot 3-level nesting; skip D2 TCSS if H1 in same branch |
| 5 | Completion sequencing + mini (E1/E2) | 11 | 2 | Default changes; document `/density auto-mini` in help overlay |
| 6 | OmissionBar + grouping (G1/H1) | 8 | 2 | v2-class grep mandatory before removal |
| 7 | Small fixes (I1/I2/J1/J2) | 6 | 4 | One commit per item |
| — | **Total** | **~74** | **17** | Excludes ~83 existing `detail_level` test updates |

Each phase merges independently into `feat/tool-ux-pass10`, which merges to `main` (or `feat/textual-migration` if TUI-migration branch is still active).

---

## 10 · Systemic cleanups (opportunistic)

These surfaced during the audit; land them alongside whichever phase touches the same file.

- **Replace bare `except: pass` with `_flash_header("…failed")` pattern** — audit every bare except in `tool_panel.py`, `_header.py`, `_block.py`. Add single helper `ToolPanel._safe(fn, *args, _msg="action failed")` that calls `fn` in a try and flashes on exception.
- **"(auto-collapsed)" footer tag** — when E1 auto-collapse fires, add a dim `"(auto-collapsed)"` segment to the footer chips row. Persists until user expands. Addresses the "silent auto-behavior" pattern globally. Wire alongside E1.
- **Cap-style messaging elsewhere** — OmissionBar's `⚠ history capped at 10k lines · N truncated` is named in the audit as the pattern to copy. Apply to other truncation sites: body renderer line cap, error banner 20-line stderr cap. Track as follow-up issue; not in this pass.

---

## 11 · Deferred / explicitly out-of-scope

- SubAgentPanel 3-state `CollapseState` stays (legitimate distinction).
- ChildPanel `_compact_mode` stays (distinct from collapsed).
- ReasoningPanel open/close semantics beyond I1/I2.
- Browse-mode anchor rendering (separate subsystem).
- ToolsScreen and the tree view (Pass 9 territory).

---

## 12 · Files changed

### Deleted
| File | Reason |
|---|---|
| `hermes_cli/tui/tool_header_bar.py` | A1 — ToolHeaderBar eliminated |
| `hermes_cli/tui/result_pill.py` | A1 — only used by ToolHeaderBar |
| `hermes_cli/tui/tool_panel_mini.py` | E2 — ToolPanelMini eliminated |

### Modified
| File | What changes |
|---|---|
| `hermes_cli/tui/tool_panel.py` | A1: remove `_PanelContent`, `_header_bar`, `on_tool_header_bar_clicked`; A2: remove `.error-banner` mount; A3/C1: remove `detail_level`, `set_l0/1/2/3`, `inc/dec_detail_level`, `watch_detail_level`, `_user_collapse_override`; C2: remove `action_toggle_l0_restore`; E1: add `_post_complete_tidy`; E2: gate `_maybe_activate_mini` on config |
| `hermes_cli/tui/tool_blocks/_header.py` | A1: restore line-count segment in `_render_v4`; A3: add `_duration_timer`; F2: add error badge segment; D1: add `_is_child` flag to suppress gutter |
| `hermes_cli/tui/tool_blocks/_shared.py` | G1: OmissionBar default 2-button layout + `[more ▸]` toggle |
| `hermes_cli/tui/_app_watchers.py` | A1: replace `query(ToolHeaderBar)` compact sync with `query(ToolPanel)` |
| `hermes_cli/tui/sub_agent_panel.py` | D1: no change (SubAgentBody vkey border stays) |
| `hermes_cli/tui/child_panel.py` | D1: override `compose` to drop ToolAccent |
| `hermes_cli/tui/tool_group.py` | H1: remove v2 CSS class additions; remove `display.tool_group_widget` flag |
| `hermes_cli/tui/execute_code_block.py` | J1: constant label; first-line → `_arg_summary` |
| `hermes_cli/tui/write_file_block.py` | J2: merge two Statics into one `_progress` widget |
| `hermes_cli/tui/widgets/message_panel.py` | I1: eliminate `visible`-stripping race; remove defensive re-add; I2: remove "click to expand" tail |
| `hermes_cli/tui/hermes.tcss` | A1: remove ToolHeaderBar/ResultPill/DurationChip rules; D2: add SubAgentBody padding override (or skip if H1 done together); E2: fix `--minified` height; H1: remove v2 grouping rules |
| `hermes_cli/tui/_app_commands.py` | E2: extend `/density` to accept `auto-mini` argument |

### New files
None — all changes are in-place edits or deletions.

---

## 13 · Memory updates (after merge)

Replace pass6 entry with pass10 summary; add deprecation notes:

```md
- [Tool call UX audit pass 10](project_tool_ux_pass10.md) — **DONE** 2026-04-22; 19 fixes / 10 themes (A–J)
```

Reference entry body: note `ToolHeaderBar` deletion, `detail_level`/`toggle_l0_restore` removal, `--minified` now opt-in with visible stub, binding swap `f1↔question_mark`.
