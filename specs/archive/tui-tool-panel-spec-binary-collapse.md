# ToolPanel Binary Collapse Spec

**Status:** Draft 5 — 2026-04-19
**Scope:** Replace 4-level `detail_level` (L0–L3) with binary `collapsed: bool`.
**Non-goal:** Feature flags / gradual migration. Tool Panel v4 is graduated;
this change lands directly on `main` behavior.

---

## 1. Motivation

The 4-level detail model (L0 header / L1 preview / L2 full / L3 args+full+footer)
was inherited from v2. In practice:

- **L1 preview (3-line teaser)** is rarely the right answer. Users either want
  "is this done?" (L0) or "show me the output" (L2). Preview lives in an
  uncanny valley — not compact enough to scan, not full enough to read.
- **L3 ArgsPane** is a power-user detour. Args are already encoded into the
  header tail (`Read foo.py:42-58`) and streaming microcopy. A dedicated
  pane for raw args dict is demanded < 1% of the time.
- **Four keybinds (`0`/`1`/`2`/`3`)** plus `d`/`D` cycle plus `Enter` toggle
  is too much surface area for a feature users treat as binary: "show me
  more / show me less".
- **Auto-collapse thresholds** (`default_collapsed_lines`, diff=20) are a
  hack around the fact that L1 is a poor default. With binary collapse, the
  threshold directly controls the initial state: long output → collapsed,
  short output → expanded.

Binary collapse matches user mental model, reduces state space 4→2, and
simplifies every watcher / test / keybinding.

---

## 2. Model

Replace `detail_level: reactive[int] = reactive(1)` with:

```python
collapsed: reactive[bool] = reactive(False, layout=True)
```

- `collapsed = True` → **header only**. BodyPane hidden, FooterPane hidden.
- `collapsed = False` → **header + body + conditional footer**.

`_user_detail_override: bool` → `_user_collapse_override: bool`. Same
semantics: set when user toggles manually, suppresses auto-behavior.

### 2.1 ArgsPane

**Removed.** Args are already surfaced through:

- Header tail (`Read foo.py:42-58`, `Bash npm test`)
- Streaming microcopy per category
- Tool name + category glyph + gutter accent

Raw args dict has no display path. The `ArgsPane` widget, `args-pane--*`
component classes, `on_resize` wide/narrow toggle, and
`tool_args_format.py` formatter wiring all **deleted**.

If a future need arises for raw-args inspection, it belongs in a keyboard
overlay (`/tool-args`) or context menu action — not an inline pane.

### 2.2 BodyPane

- `set_mode("preview" | "full")` **removed** — only "full" remains.
- `_preview_static` (lazily-mounted `Static`) + `_update_preview()` + `_get_all_plain()`
  preview path **deleted**.
- Visible iff `not collapsed`.

### 2.3 `_result_summary_v4` attribute

`set_result_summary_v4` currently does not store the summary to `self`.
`_has_footer_content()` and `_apply_complete_auto_collapse()` both reference
`self._result_summary_v4`. Add to `__init__`:

```python
self._result_summary_v4: "ResultSummaryV4 | None" = None
```

And at the top of `set_result_summary_v4`:

```python
self._result_summary_v4 = summary
```

### 2.4 FooterPane

Shown iff `not collapsed AND _has_footer_content()`. Existing
`_should_show_footer` logic (which required a level int) collapses to:

```python
def _has_footer_content(self) -> bool:
    rs = self._result_summary_v4
    if rs is None:
        return False
    return bool(rs.chips or rs.stderr_tail or rs.actions or rs.artifacts
                or (rs.exit_code not in (None, 0)))
```

No L3-forced-show branch. Footer follows body.

### 2.5 True architecture: ALL STBs already wrapped in ToolPanel

`MessagePanel.open_streaming_tool_block` (widgets.py:1467) wraps EVERY STB in ToolPanel:

```python
block = _STB(label=label, tool_name=tool_name)
panel = _ToolPanel(block, tool_name=tool_name, id=panel_id)
self._mount_nonprose_block(panel)
return block
```

Every regular tool call (bash, grep, read_file, write_file, execute_code via its own path, etc.)
lands in a ToolPanel. The only unwrapped tool blocks are **static `ToolBlock`** widgets mounted
via `app.mount_tool_block` (used for diff/code previews appended as children of another block).

There are **no standalone STBs**. The "two-system" framing in earlier drafts was wrong.

Consequence: Phase A already applies to all streaming tool output. The inner collapse system
(`ToolHeader.collapsed` + `ToolBodyContainer.expanded`) is already redundant for STBs — it
just hasn't been cleaned up yet, and `set_result_summary_v4` has never been wired to production
(see Phase B, §14).

Resolution for inner system interaction (same as before, now clearly applicable to all STBs):

1. `ToolPanel ToolBodyContainer { display: block; }` CSS descendant rule in `hermes.tcss`.
   App TCSS overrides widget DEFAULT_CSS; `ToolBodyContainer` always visible inside ToolPanel.

2. `ToolPanel.on_mount`: set back-ref on inner block's header:
   ```python
   header = getattr(self._block, "_header", None)
   if header is not None:
       header._panel = self
   ```

3. `ToolHeader._render_v4()` line ~458: suppress ▾/▸ when inside a panel:
   ```python
   if self._has_affordances and self._panel is None:  # ▾/▸ for static ToolBlocks only
       tail.append("  ▾" if not self.collapsed else "  ▸", style="dim")
   ```

4. `ToolBlock.toggle()`: delegate to panel when present:
   ```python
   def toggle(self) -> None:
       panel = getattr(self._header, "_panel", None)
       if panel is not None:
           panel.action_toggle_collapse()
           return
       if not self._header._has_affordances:
           return
       self._header.collapsed = not self._header.collapsed
       if self._header.collapsed:
           self._body.remove_class("expanded")
       else:
           self._body.add_class("expanded")
       self._header.refresh()
   ```

Static `ToolBlock` widgets (unwrapped) keep `ToolHeader.collapsed` + `ToolBodyContainer.expanded`
unchanged — they're the only place those still matter.

---

## 3. Auto-collapse

`_apply_complete_auto_level()` → `_apply_complete_auto_collapse()`:

```python
def _apply_complete_auto_collapse(self) -> None:
    rs = self._result_summary_v4
    if self._user_collapse_override:
        # Error override: if user collapsed but tool errored, force expand
        if rs is not None and rs.is_error and self.collapsed:
            self.collapsed = False
        return
    total = self._body_line_count()
    threshold = _CATEGORY_DEFAULTS[self._category].default_collapsed_lines
    # diff special-case kept: primary_result=="diff" → threshold=20
    if rs is not None:
        spec = _spec_for(self._tool_name or "")
        if spec.primary_result == "diff":
            threshold = 20
    self.collapsed = total > threshold
```

`default_collapsed_lines` keeps its meaning: **output longer than this
collapses by default**. Diff override (20) stays — relevant for `write_file`
(primary_result="diff"). Initial state at mount (pre-completion) is always
`collapsed = False` so users see streaming output live.

`_apply_complete_auto_collapse` uses `spec_for` from `tool_category` — import
inline: `from hermes_cli.tui.tool_category import _CATEGORY_DEFAULTS, spec_for as _spec_for`.

### 3.1 Streaming → complete transition

On `set_result_summary_v4`:
1. Populate footer + header chips.
2. Call `_apply_complete_auto_collapse()`.
3. Post `ToolPanel.Completed`.

No intermediate L1 state. If body exceeds threshold, it collapses in one
step at completion. If user has already toggled, override is respected
(except on error).

### 3.2 Error promotion rule

Was: `L0 → L1 on error if override set`.
Now: `collapsed → expanded on error if override set`.

Same intent: never hide an error behind user's prior collapse choice.

---

## 4. Keybindings

Remove:
- `d` / `D` (cycle forward/reverse)
- `0` / `1` / `2` / `3` (direct level)

Keep / redefine:
- `Enter` → `action_toggle_collapse` (was `action_toggle_l1_l2`)
- `+` / `-` / `*` → OmissionBar (unchanged)

Add:
- Click on `ToolHeader` (in-panel block) → toggle. `ToolHeader.on_click` calls
  `parent.toggle()` → `ToolBlock.toggle()`. The §2.5 update to `ToolBlock.toggle()`
  delegates to `panel.action_toggle_collapse()` when `_panel is not None`. No direct
  edit to `ToolHeader.on_click` needed.

Net: 7 binds → 1 bind + click. Matches user model.

`_build_hint_text` updated (was: `d/D detail  0-3 level  Enter toggle`):
```python
def _build_hint_text(self) -> str:
    from rich.text import Text
    t = Text()
    t.append("  Enter", style="bold")
    t.append(" toggle  ", style="dim")
    bar = self._get_omission_bar()
    if bar is not None:
        t.append("+/-", style="bold")
        t.append(" lines  ", style="dim")
        t.append("*", style="bold")
        t.append(" all  ", style="dim")
    t.append("c", style="bold")
    t.append(" copy", style="dim")
    return t
```

`action_toggle_collapse`:
```python
def action_toggle_collapse(self) -> None:
    self.collapsed = not self.collapsed
    self._user_collapse_override = True
```

---

## 5. Watcher

`watch_detail_level(old, new)` → `watch_collapsed(old, new)`:

```python
def watch_collapsed(self, old: bool, new: bool) -> None:
    bp = self._body_pane
    fp = self._footer_pane
    if bp is None or fp is None:
        return
    want_bp = not new
    want_fp = (not new) and self._has_footer_content()
    if bp.display != want_bp:
        bp.styles.display = "block" if want_bp else "none"
    if fp.display != want_fp:
        fp.styles.display = "block" if want_fp else "none"
```

No preview-mode switch. No ArgsPane show/hide. Single branch.

---

## 6. Initial state at mount

Current logic:
```python
initial = 2 if total_lines > 0 else max(defaults.default_detail, 2)
self.detail_level = max(0, min(3, initial))
```

New logic:
```python
self.collapsed = False  # always start expanded — auto-collapse at completion
```

Rationale: `default_detail` was only used to bias AGENT to L1. Post-quick-wins,
AGENT already auto-expands on completion via the normal threshold path.
`default_detail` field in `CategoryDefaults` becomes dead — remove from dataclass.

Static pre-populated blocks (total_lines > 0 at mount): still start expanded.
If they exceed threshold after mount, `_apply_complete_auto_collapse` triggered
by whoever populates them collapses. If they're mounted with result already
present (rare — synthetic tool panels in tests), call
`_apply_complete_auto_collapse()` from `on_mount` when `_result_summary_v4`
is already set.

---

## 7. OmissionBar interaction

OmissionBar (`+`/`-`/`*`) adjusts body line omission **within** an expanded
panel. It's orthogonal to collapse. When `collapsed = True`:

- `+` / `-` / `*` are no-ops (body is hidden; nothing to expand/collapse).
- Alternative: auto-expand on first `+` keypress. **Not chosen** — surprise
  behavior. If user wanted body, they'd press `Enter`.

When `collapsed = False`: OmissionBar behaves as today.

---

## 8. Migration

### 8.1 Code

Files that touch `detail_level`:

- `hermes_cli/tui/tool_panel.py` — primary. Rename reactive + watcher,
  delete ArgsPane class, delete actions for `0-3`/`d`/`D`, delete
  `_should_show_footer` level branches, simplify `watch_*`.
- `hermes_cli/tui/tool_blocks.py` — per §2.5 (all STBs are in ToolPanel; only static
  `ToolBlock` is unwrapped):
  - `ToolHeader._render_v4()` line ~458: add `and self._panel is None` guard (suppresses
    ▾/▸ for all STBs; static ToolBlocks keep it)
  - `ToolBlock.toggle()`: add panel-delegation branch (see §2.5 snippet)
  - `ToolHeader.collapsed`, `ToolBodyContainer.expanded` CSS, `_on_stream_complete`
    collapse assignments unchanged here — Phase B (§14) cleans these up once result
    wiring is live
- `hermes_cli/tui/tool_category.py` — delete `default_detail` and `args_formatter`
  fields from `CategoryDefaults` (both dead after ArgsPane removal); update all
  `_CATEGORY_DEFAULTS` entries to drop those two positional args.
- `hermes_cli/tui/tool_args_format.py` — **DELETE** the module. No caller
  remains after ArgsPane removed.
- `set_result_summary` (legacy non-v4 path in `tool_panel.py`) — grep callers first;
  likely zero (all live calls go through `set_result_summary_v4` post-graduation).
  If zero callers: delete. If callers remain: update to call `_apply_complete_auto_collapse()`
  and use `_has_footer_content()` (noting it only reads `_result_summary_v4` — legacy
  `ResultSummary` content would be invisible; acceptable if path is nearly dead).
- `set_tool_args()` method + `_tool_args: dict | None` attr — **delete both**. No
  display path remains after ArgsPane removal. Also grep `set_tool_args` callers in
  `app.py` / `cli.py` and remove those call sites.
- `hermes_cli/tui/hermes.tcss` — delete `ArgsPane` block + `args-pane--*` rules;
  add `ToolPanel ToolBodyContainer { display: block; }` descendant rule (§2.5).
- `hermes_cli/tui/app.py` — any places that set `panel.detail_level = N`.

### 8.2 Tests

Grep `detail_level`, `ArgsPane`, `args-pane`, `default_detail`,
`toggle_l1_l2`, `set_level_`, `cycle_detail`. Categories of fix:

- **State assertions** (`panel.detail_level == 2`) → (`panel.collapsed is False`).
- **Keybind tests** for `0/1/2/3/d/D` → delete.
- **Enter toggle** → keep, assert boolean flip.
- **ArgsPane tests** (`test_tool_panel.py`, `test_args_pane.py` if exists)
  → delete.
- **Auto-level tests** → rewrite for binary. E.g., "long output collapses"
  checks `collapsed is True`; "short output stays expanded" checks
  `collapsed is False`.
- **Error promotion tests** → `collapsed=True + is_error → collapsed=False`.
- **Footer visibility tests** → reference `collapsed` not `detail_level`.
- **tool_args_format tests** → delete module + tests.

Estimated test delta: ~40 tests deleted (ArgsPane + L-level + formatter),
~25 tests rewritten (detail_level → collapsed), ~10 new tests for edge
cases (override + error, streaming → complete transition, OmissionBar
no-op while collapsed). Net count likely -5 tests.

### 8.3 Skill notes

Update `tui-tool-panel-v4-skill-notes.md`: replace "L0–L3" vocabulary
throughout with "collapsed/expanded". Add migration note at top. Update
`references/patterns.md` ToolPanel section.

---

## 9. Visual behavior per category (collapsed state)

All categories collapsed render identically — **header only** with:
- Category glyph + gutter accent
- Tool name + args tail
- Duration (right)
- `✓` / `✗` / spinner
- `_primary_hero` (if set)
- `_header_chips` (up to 2 promoted chips)

No category-specific collapsed variants. The header already carries enough
signal (category glyph, primary_hero, chips) to convey state. A collapsed
`execute_code` (CODE glyph, `✓ done` hero) vs collapsed `write_file` (FILE
glyph, diff count chips) are visually distinct without bespoke layouts.

**Expanded state** is category-differentiated exactly as today via
`BodyRenderer.for_category`.

---

## 10. Edge cases

- **Streaming tool errors mid-stream.** `collapsed=False` throughout
  streaming (initial state). On error result, auto-collapse rule checks
  `is_error` → stays expanded. Override-then-error still force-expands.
- **Empty result.** `_body_line_count() == 0` → `0 > threshold` is False
  → `collapsed = False`. User sees empty body + completion state. Fine.
- **Tool with no footer content + short body.** Collapsed-by-auto: no.
  Expanded with no footer: correct (footer hidden via `_has_footer_content`).
- **ToolGroup aggregation.** ToolGroup.Completed message unchanged
  (`set_result_summary_v4` still posts it). Collapse state is per-panel.
- **History replay / scroll back.** No known replay mechanism writes ToolPanel-wrapped blocks from log — this path doesn't exist. Skip.
- **Pinned/hovered panel.** Focus hint row (`--focus-hint`) still shows;
  unaffected by collapse.

---

## 11. Implementation order

1. **Spec review** — this doc to 0 issues.
2. **`tool_panel.py`** — rename reactive + watcher, add `_result_summary_v4`
   attr, delete ArgsPane class + `_tool_args` attr + `set_tool_args()` method,
   delete actions for `0-3`/`d`/`D`, update `_build_hint_text`, update or delete
   `set_result_summary` legacy path (verify callers first — likely zero, delete).
   Delete `tool_args_format.py`.
3. **`tool_blocks.py`** — two targeted changes per §2.5:
   add `and self._panel is None` guard to ▾/▸ in `ToolHeader._render_v4()`;
   update `ToolBlock.toggle()` to delegate to panel when `_panel is not None`.
   `ToolHeader.collapsed` + `ToolBodyContainer.expanded` left intact for static ToolBlocks
   (Phase B cleans dead STB assignments once result wiring lands).
4. **`tool_category.py`** — drop `default_detail` and `args_formatter` fields.
5. **`hermes.tcss`** — delete ArgsPane rules; add `ToolPanel ToolBodyContainer { display: block; }`.
   Do NOT remove `ToolBodyContainer.expanded` rule — standalone STBs still depend on it.
6. **Scan remaining callers** — `app.py` (ToolPanel construction, `COLLAPSE_THRESHOLD`
   import if needed).
7. **Test sweep** — delete obsolete, rewrite level→collapsed, add binary tests.
8. **Skill notes** — rewrite L0–L3 vocabulary.
9. **Smoke test in real session** before merge.

No feature flag. No parallel code paths. **Phase A + Phase B in one PR** (see §14.6).

---

## 12. Open questions

1. **Should click-anywhere-on-panel toggle, or only header?** Today
   `ToolHeader.on_click` handles it. Body click is for text selection.
   Keep current behavior (header-only click toggle).
2. **Should `+` while collapsed auto-expand?** Section 7 says no.
   Reconsider if users hit this; low cost to flip later.
3. **Should a visual indicator mark collapsed panels beyond the absent
   body?** The absent body is itself the indicator. Duration + check/cross
   + chips already convey completion. Skip.
4. **Preserve ArgsPane for keyboard overlay?** Deferred — separate spec
   if demand exists. Not part of this change.

---

## 14. Phase B — Result wiring + inner collapse cleanup

### 14.1 Problem

`set_result_summary_v4` has **zero production callers**. Footer chips, auto-collapse,
and error promotion never fire in live sessions — only in tests. The v4 result parse
pipeline (`tool_result_parse.py`) is complete but unconnected.

Additionally, `STB._on_stream_complete` still sets `_header.collapsed = True/False`
and `_body.remove_class("expanded")` for all STBs (now always inside ToolPanel). These
assignments are no-ops after Phase A's CSS override but leave dead state on every tool call.

### 14.2 Result wiring

**`widgets.py` — `MessagePanel.open_streaming_tool_block`**: add back-ref:
```python
block._tool_panel = panel   # ← add after panel creation
```

**`app.py` — `close_streaming_tool_block`**: extend signature to accept parsed summary:
```python
def close_streaming_tool_block(
    self, tool_call_id: str, duration: str,
    is_error: bool = False,
    summary: "ResultSummaryV4 | None" = None,
) -> None:
    block = self._active_streaming_blocks.pop(tool_call_id, None)
    if block is None:
        return
    block.complete(duration, is_error=is_error)
    if summary is not None:
        panel = getattr(block, "_tool_panel", None)
        if panel is not None:
            panel.set_result_summary_v4(summary)
    ...  # scroll / heat injection unchanged
```

Same extension for `close_streaming_tool_block_with_diff`.

**`cli.py` — `_on_tool_complete`**: parse result before calling close:
```python
from hermes_cli.tui.tool_result_parse import (
    ParseContext, ToolStart, ToolComplete, parse as _parse_result,
)
from hermes_cli.tui.tool_category import spec_for as _spec_for

_summary = None
try:
    _ctx = ParseContext(
        complete=ToolComplete(
            name=function_name,
            raw_result=function_result,
            is_error=_is_tool_error,
        ),
        start=ToolStart(
            name=function_name,
            args=function_args or {},
        ),
        spec=_spec_for(function_name),
    )
    _summary = _parse_result(_ctx)
except Exception:
    pass

tui.call_from_thread(
    tui.close_streaming_tool_block,
    tool_call_id, _stream_duration, _is_tool_error, _summary,
)
```

Same for the `close_streaming_tool_block_with_diff` call site.

`_open_gen_block` path (app.py line ~2016) also goes through `msg.open_streaming_tool_block`
and thus gets `_tool_panel`. No separate change needed there.

### 14.3 Inner collapse cleanup

Once result wiring is live, `STB._on_stream_complete` inner collapse assignments become
explicitly dead (not just CSS-overridden). Remove from `_on_stream_complete`:

```python
# REMOVE these three blocks:
if self._total_received > _collapse_threshold:
    self._header._has_affordances = True
    self._header.collapsed = True            # ← remove
    self._body.remove_class("expanded")      # ← remove
elif self._total_received == 0:
    self._body.styles.display = "none"       # ← remove (ToolPanel handles via collapsed)
    self._header.collapsed = False           # ← remove
else:
    self._header.collapsed = False           # ← remove
```

Keep `_header._has_affordances = True` assignment — it gates the ▾/▸ indicator for the
unlikely case the block is ever used outside a panel, and has no cost.

Remove from `STB._start_streaming` (wherever `_body.add_class("expanded")` is called):
```python
self._body.add_class("expanded")  # ← remove; CSS handles visibility
self._header.collapsed = False     # ← remove; panel always starts expanded
```

### 14.4 `ParseContext` field audit

Actual `ParseContext` struct (tool_result_parse.py:236):
```python
@dataclass(frozen=True, slots=True)
class ParseContext:
    complete: ToolComplete   # name, raw_result, exit_code, is_error, error_kind, duration_ms
    start: ToolStart         # name, args, cwd
    spec: ToolSpec
```

Mapping from `_on_tool_complete` locals:
- `complete.name` ← `function_name` ✓
- `complete.raw_result` ← `function_result` ✓
- `complete.is_error` ← `_is_tool_error` ✓
- `complete.exit_code` ← unknown at call site (no exit_code in tool result dict) → omit (defaults None)
- `start.name` ← `function_name` ✓
- `start.args` ← `function_args` ✓
- `start.cwd` ← not available → omit (defaults None)
- `spec` ← `spec_for(function_name)` from `tool_category` ✓

### 14.5 Phase B test impact

- `test_streaming_tool_block.py`: remove assertions on `_header.collapsed` and `_body.expanded`
  post-completion; add assertions that `set_result_summary_v4` is called on panel.
- `test_tool_output_integration.py`: update completion flow test to pass summary.
- New: `tests/tui/test_result_wiring.py` (or extend existing) — verify
  `close_streaming_tool_block` with summary → `panel.set_result_summary_v4` called,
  panel auto-collapses when total > threshold.

### 14.6 Phase B implementation order

1. `widgets.py`: add `block._tool_panel = panel`
2. `app.py`: extend `close_streaming_tool_block` + `close_streaming_tool_block_with_diff`
3. `cli.py`: parse result + pass summary
4. `tool_blocks.py`: remove dead inner collapse from `_on_stream_complete` + `_start_streaming`
5. Tests: update + add result-wiring tests

**Phase A and Phase B MUST land in the same PR.**

Phase A's CSS override (`ToolPanel ToolBodyContainer { display: block; }`) makes STB inner
collapse a no-op — panels always start expanded and `_on_stream_complete` inner collapse
assignments fire but have no visual effect. Without Phase B result wiring,
`_apply_complete_auto_collapse()` is never called and panels never auto-collapse at completion.
This is a regression vs current behavior (STBs today collapse on `_on_stream_complete`).

Splitting Phase A and Phase B into separate PRs would ship a broken intermediate state where
all tool output stays permanently expanded.

---

## 13. Non-goals

- Not redesigning ToolHeader.
- Not changing OmissionBar controls (beyond no-op-while-collapsed).
- Not changing streaming microcopy, category glyphs, gutter accents,
  primary_hero, or header chips.
- Not changing ToolGroup aggregation.
- Not adding new keybinds beyond the existing `Enter` (repurposed).
