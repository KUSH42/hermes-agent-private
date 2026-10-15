# Audit 2 Structural Cleanup Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-24  
**Branch base:** feat/textual-migration  
**Source audit:** 2026-04-24-tui-audit-2-tool-call-surface.md  
**Issues:** B2, B12, B13, B14, B15, B16  
**Estimated tests:** 38

Two phases: Phase 1 (B12–B16) is mechanical cleanup with no user-visible risk. Phase 2 (B2) is architectural — unifying the three completion paths — and carries higher risk; implement Phase 1 first and get test coverage before touching Phase 2.

---

## Phase 1 — Mechanical Cleanup

### B15 — Simplify `_safe_collapsed`

**File:** `hermes_cli/tui/tool_blocks/_header.py:58–68`

**Current:** Three-level fallback with two try/except blocks, masking wiring bugs:
```python
def _safe_collapsed(header: "ToolHeader") -> bool:
    panel = getattr(header, "_panel", None)
    if panel is not None:
        try:
            return bool(panel.collapsed)
        except Exception:
            return False
    try:
        return bool(header.collapsed)
    except Exception:
        return bool(getattr(header, "__dict__", {}).get("collapsed", False))
```

**Fix:** Keep `_panel` fallback (it IS valid — ToolHeader can exist without a panel during tests), but surface real bugs:
```python
def _safe_collapsed(header: "ToolHeader") -> bool:
    panel = getattr(header, "_panel", None)
    return bool(panel.collapsed if panel is not None else False)
```

`header.collapsed` should never be read directly — ToolHeader delegates collapse state to its panel. The third fallback (`header.__dict__.get("collapsed")`) indicates a historical race that no longer exists.

**Tests (3)** in `tests/tui/test_tool_blocks.py`:
- `test_safe_collapsed_with_panel` — `_panel.collapsed = True` → returns True
- `test_safe_collapsed_without_panel` — `_panel = None` → returns False
- `test_safe_collapsed_no_try_except` — `inspect.getsource(_safe_collapsed)` does not contain "except"

---

### B13 — Document FooterPane non-remountability

**File:** `hermes_cli/tui/tool_panel.py`

`FooterPane.compose()` stores widget refs as instance attrs (`self._content`, `self._stderr_row`, etc.). If the widget were detached and remounted, refs would point to new widgets while old ones might still receive updates.

**Fix:** Add a class-level guard. Not worth converting to `query_one`-on-demand (hot path called on every tool completion). Instead, add a single-mount assertion:

```python
def on_mount(self) -> None:
    if getattr(self, "_mounted_once", False):
        raise RuntimeError("FooterPane is not re-mountable; create a new instance")
    self._mounted_once = True
```

This surfaces the bug immediately rather than silently producing stale refs.

**Tests (2)** in `tests/tui/test_tool_blocks.py`:
- `test_footer_pane_sets_mounted_flag` — after mount, `_mounted_once is True`
- `test_footer_pane_refs_set_in_compose` — `_content`, `_stderr_row`, `_artifact_row` are set after compose

---

### B14 — ChildPanel `_user_touched` guard for auto-uncompact

**File:** `hermes_cli/tui/child_panel.py`

**Current:** `set_result_summary` auto-uncompacts on error regardless of whether the user has interacted with the panel:
```python
if getattr(summary, "is_error", False) and self._compact_mode:
    self.set_compact(False)
```

**Fix:** Track whether the user has manually toggled compact mode. Only auto-uncompact if user hasn't touched it:

```python
# In __init__:
self._user_touched_compact: bool = False

# In action_toggle_compact:
def action_toggle_compact(self) -> None:
    self._user_touched_compact = True
    self.set_compact(not self._compact_mode)

# In set_result_summary:
if getattr(summary, "is_error", False) and self._compact_mode and not self._user_touched_compact:
    self.set_compact(False)
```

**Tests (5)** in `tests/tui/test_child_panel.py` (new or extend):
- `test_auto_uncompact_on_error` — fresh panel, error result → `_compact_mode is False`
- `test_no_auto_uncompact_when_user_touched` — user called `action_toggle_compact` first → error result leaves compact state unchanged
- `test_user_touched_set_on_toggle` — `action_toggle_compact()` sets `_user_touched_compact = True`
- `test_user_touched_false_initially` — fresh `ChildPanel.__init__` → `_user_touched_compact is False`
- `test_no_auto_uncompact_on_success` — non-error result → compact state unchanged regardless of `_user_touched_compact`

---

### B12 — Diff renderer N:N word-diff

**File:** `hermes_cli/tui/tool_blocks/_block.py:166–209`

**Current:** Pairs consecutive `-`/`+` lines 1:1. Three deletions then one addition only word-diffs the last pair; preceding deletions render as plain `-` lines.

**Fix:** Extend to N:M pairing using `difflib.SequenceMatcher` on full deletion/addition chunks:

```python
def _render_diff_chunk(removed: list[str], added: list[str]) -> list[Text]:
    """Word-level diff for N removed + M added lines."""
    import difflib
    from rich.text import Text
    result: list[Text] = []
    sm = difflib.SequenceMatcher(None, " ".join(removed), " ".join(added), autojunk=False)
    # Build per-line output using opcodes
    ...
```

Implementation approach:
1. Accumulate consecutive `-` lines into `_pending_removed: list[str]` and consecutive `+` lines into `_pending_added: list[str]`
2. A context line (or end-of-diff) flushes both lists: call `_render_diff_chunk(_pending_removed, _pending_added)` once, then clear both accumulators. Also flush when a new `-` line arrives while `_pending_added` is non-empty (signals that the previous `+` run ended without a context line separator).
3. Pair `min(N, M)` of each side using the combined SequenceMatcher; excess removals (when N > M) get plain `--word-diff-removed` line-level style; excess additions (when M > N) get plain `--word-diff-added` line-level style

The current `pending_removed: str | None` field becomes `_pending_removed: list[str]`; add a parallel `_pending_added: list[str]`. A `+` line no longer triggers an immediate flush — it appends to `_pending_added`. Only a context/unrecognised line or end-of-diff flushes the chunk. This is strictly additive — the 1:1 path still handles the common case; N:M only activates when `len(_pending_removed) > 1 or len(_pending_added) > 1`.

**Document the limitation:** Add a comment that N:M pairing uses concatenated text for SequenceMatcher, so word boundaries may not align perfectly across lines. Acceptable for visual diff rendering.

**Tests (5)** in `tests/tui/test_tool_block_diff.py` (new):
- `test_single_pair_word_diff` — 1 removal + 1 addition → word-level highlighting (existing behavior)
- `test_multi_removal_single_add` — 3 removals + 1 addition → 1 pair gets per-word highlighting; the 2 excess removals get plain `--word-diff-removed` line-level style (not dropped)
- `test_single_removal_multi_add` — 1 removal + 3 additions → 1 pair gets per-word highlighting; the 2 excess additions get plain `--word-diff-added` line-level style (not dropped)
- `test_unpaired_removals_get_plain_style` — 3 removals + 0 additions (context flushes mid-block): all 3 removals get plain `--word-diff-removed` line-level style (same as current 1:1 unpaired path)
- `test_context_line_flushes_pending` — a non-`-`/`+` line between chunks doesn't merge across chunks

---

### B16 — Split `tool_panel.py` (1745 lines)

**File:** `hermes_cli/tui/tool_panel.py` → `tool_panel/` subpackage

Pattern mirrors `input/` subpackage split. **Important difference from `input/`:** `input_widget.py` and `input/` coexist because they have different module names. `tool_panel.py` and `tool_panel/` cannot coexist — Python resolves the directory first and ignores the `.py` file entirely. Therefore `tool_panel.py` must be **deleted**; `tool_panel/__init__.py` serves as the backward-compat re-export layer (no separate shim file at old path).

**Architecture:** follows the `input/` subpackage mixin pattern. `_actions.py` and `_completion.py` define mixin classes (`_ToolPanelActionsMixin`, `_ToolPanelCompletionMixin`); `_core.py` defines `ToolPanel` inheriting from both. `_footer.py` and `_child.py` define standalone classes (`FooterPane`, `BodyPane`, `DiffAffordance`, `ChildPanel`). No module-level action functions — all action_* methods live on `_ToolPanelActionsMixin`.

**Target subpackage layout:**

```
hermes_cli/tui/tool_panel/
    __init__.py        — re-exports all public names (ToolPanel, FooterPane, BodyPane, DiffAffordance, ...)
    _core.py           — ToolPanel(__init__, compose, on_mount, on_unmount, watch_collapsed, reactives) inheriting _ToolPanelActionsMixin + _ToolPanelCompletionMixin
    _completion.py     — _ToolPanelCompletionMixin: set_result_summary, set_result_summary_v4, _apply_complete_auto_collapse, _body_line_count
    _actions.py        — _ToolPanelActionsMixin: all action_* methods (retry, copy_*, scroll_*, open_*, show_help, ...)
    _footer.py         — FooterPane, BodyPane, DiffAffordance, _rebuild_action_buttons (after B5)
    _child.py          — ChildPanel (currently child_panel.py — move here, keep old path as shim)
```

**`tool_panel.py` is deleted.** `tool_panel/__init__.py` is the new public surface and must export every name previously importable from `tool_panel.py`. Run `grep -h "from hermes_cli.tui.tool_panel import" tests/tui/*.py hermes_cli/tui/**/*.py | sort -u` to enumerate required exports before writing `__init__.py`.

**Migration constraints:**
- All existing import paths (`from hermes_cli.tui.tool_panel import ToolPanel`) must continue to work
- `child_panel.py` stays at its current path as a shim; `ChildPanel` moves to `tool_panel/_child.py`
- `_IMPLEMENTED_ACTIONS` goes in `_core.py`; `_COLLAPSED_ACTIONS` (from Discovery B1) and `_DISCOVERY_GLOBAL_SHOWN` (from Discovery B9) also go in `_core.py` — but these only exist after the Discovery spec is merged, which is why B16 must land after it
- Do not change any existing test imports — `tool_panel/__init__.py` re-exports handle backward compat

**Tests (8)** in `tests/tui/test_tool_panel_split.py` (new):
- `test_tool_panel_import_from_old_path` — `from hermes_cli.tui.tool_panel import ToolPanel` succeeds
- `test_footer_pane_import_from_old_path` — `from hermes_cli.tui.tool_panel import FooterPane` succeeds
- `test_child_panel_import_from_old_path` — `from hermes_cli.tui.child_panel import ChildPanel` succeeds
- `test_tool_panel_core_not_empty` — `tool_panel._core.ToolPanel` has `compose` method
- `test_actions_in_actions_module` — `tool_panel._actions._ToolPanelActionsMixin` has `action_retry` method
- `test_footer_in_footer_module` — `tool_panel._footer.FooterPane` exists
- `test_completion_in_completion_module` — `tool_panel._completion._ToolPanelCompletionMixin` has `_apply_complete_auto_collapse` method
- `test_no_circular_imports` — importing all submodules in order doesn't raise

---

## Phase 2 — Completion Path Unification (B2)

**Risk: HIGH.** Do not implement until Phase 1 is merged and green.

### Problem

Three completion display paths exist:
1. **Streamed:** `StreamingToolBlock` inside `ToolPanel` — full featured (header, footer, actions, retry, copy, artifacts)
2. **Static (non-streamed):** `ToolBlock` mounted directly — no `FooterPane`, no `ResultSummaryV4`, no retry/copy/artifact
3. **ChildPanel:** `StreamingToolBlock` inside `ChildPanel(ToolPanel)` — full featured but compact-mode tree

Path 2 (`ToolBlock` static) produces a degraded UI for tool results that arrive non-streamed (cached responses, replay, batch API). This is a silent regression for affected users.

### Fix

**Always use `StreamingToolBlock` + `ToolPanel`** for result display. `ToolBlock` is retained as a widget class but its role changes: it becomes the *initial streaming container* only. On completion, all finalization goes through `StreamingToolBlock._complete()` → `ToolPanel.set_result_summary_v4()`.

**Step 1 — Audit all `ToolBlock` instantiation sites** (grep `ToolBlock(` outside `_block.py` and `_streaming.py`):
- `message_panel.py` — `mount_tool_block()` in `ToolRenderingService`
- Any replay/restore path in `services/io.py` or `sessions/`

**Step 2 — For each static-result site**, replace `ToolBlock(lines, ...)` instantiation with a `StreamingToolBlock`-based path. `StreamingToolBlock` uses `CopyableRichLog` and OmissionBar which are Textual widgets — do NOT feed lines before mounting (widget methods are unsafe pre-DOM). Instead, use the existing `append_line()` + `_flush_pending()` path after mounting, or pass lines via the `_pending` buffer with an `on_mount` hook:

```python
# In mount_tool_block / ToolRenderingService:
streaming = StreamingToolBlock(label=label, tool_name=tool_name, tool_input=tool_input)
panel = ToolPanel(streaming, tool_name=tool_name)
# Queue lines for flush after mount — StreamingToolBlock drains _pending on its flush timer
for line, plain in zip(lines, plain_lines):
    streaming._pending.append((Text.from_ansi(line), plain))
# mount panel; after first flush tick, call finalize:
await mount(panel)
streaming.complete(is_error=is_error, duration_ms=duration_ms)
panel.set_result_summary_v4(summary)
```

The exact API (`complete` vs `_complete`, parameter names) must be verified against the current `StreamingToolBlock` implementation before implementing. If `_pending` is not safe to pre-populate before mount, add a `_pre_mount_lines: list` buffer in `StreamingToolBlock.__init__` that `on_mount` drains into `_pending` on the first tick.

**Step 3 — Preserve `ToolBlock` as an alias**, not a subclass. `ToolBlock` is currently the *base* class; `StreamingToolBlock(ToolBlock)` inherits from it. Making `ToolBlock(StreamingToolBlock)` would create circular inheritance — Python raises `TypeError` at class definition time. Instead:

```python
# _block.py — ToolBlock becomes an alias pointing to StreamingToolBlock
# The original ToolBlock class body is deleted (its non-streaming content
# was the only reason it existed; that role is now gone).
ToolBlock = StreamingToolBlock
"""DEPRECATED: alias retained for import compat. Use StreamingToolBlock directly."""
```

Any attributes that were on `ToolBlock` but not `StreamingToolBlock` (e.g., constructor parameters unique to the static path) must be absorbed into `StreamingToolBlock.__init__` or dropped if no longer needed after the migration.

**Tests (15)** in `tests/tui/test_completion_parity.py` (new):
- `test_static_result_has_footer_pane` — non-streamed result creates panel with `FooterPane`
- `test_static_result_has_retry_action` — error result via static path → `action_retry` binding exists
- `test_static_result_has_copy_action` — copy binding exists on panel from static path
- `test_static_result_has_artifacts` — result with artifacts → artifact chips mounted
- `test_static_result_header_complete` — `_is_complete = True` on header after static construction
- `test_static_result_shows_correct_exit_chip` — exit code chip present in header for shell category
- `test_streamed_result_same_structure` — streamed result panel has same widget tree as static result panel
- `test_tool_block_is_streaming_subclass` — `issubclass(ToolBlock, StreamingToolBlock)`
- `test_no_new_tool_block_instantiation` — grep `ToolBlock(` across all `hermes_cli/tui/**/*.py` returns 0 non-deprecated matches (scope must cover `io.py`, session restore paths, and `message_panel.py`)
- `test_result_summary_v4_set_on_static_path` — `panel._result_summary_v4 is not None`
- `test_auto_collapse_fires_on_static_path` — `_apply_complete_auto_collapse` called for static results
- `test_flash_on_static_path_respects_is_error` — static error → `flash_error()`, not `flash_success()`
- `test_child_panel_path_unchanged` — `ChildPanel` still uses `StreamingToolBlock` (no regression)
- `test_tool_block_import_compat` — `from hermes_cli.tui.tool_blocks import ToolBlock` still works
- `test_parity_linecount_segment` — both paths render linecount segment in header for >10 lines

---

## Implementation order

**Phase 1a — before Discovery spec:**
1. B15 (`_safe_collapsed` simplification) — 3 lines, `_header.py` only
2. B13 (`FooterPane` mount guard) — 3 lines, adds `on_mount` to existing class (doesn't conflict with Discovery B5 which adds new methods)
3. B14 (`_user_touched_compact`) — 5 lines, contained in `child_panel.py`
4. B12 (N:N word-diff) — medium scope, contained in `_block.py`

**Phase 1b — after Discovery spec is merged:**
5. B16 (module split) — splits `tool_panel.py` into subpackage; must land after Discovery B1/B5/B9 have already added their code to `tool_panel.py`, so the split captures the final file shape. `_COLLAPSED_ACTIONS` (B1) and `_DISCOVERY_GLOBAL_SHOWN` (B9) go into `_core.py`.

**Phase 2 — after Phase 1b:**
6. B2 (completion unification) — after full Phase 1 merged + green CI

---

## Constraints

- **B16 must land after Discovery spec is merged** — Discovery B1/B5/B9 all add code to `tool_panel.py`. Splitting before they land forces Discovery to target submodule paths instead of the monolith, creating unnecessary coupling. Merge order: Quick Wins → Phase 1a → Discovery → B16 → B2.
- **B16 must not change any existing test import paths** — all 48 test files that import from `tool_panel` must continue unchanged. Verify with `python -m pytest --collect-only tests/tui/ 2>&1 | grep ERROR` after split.
- **B2 Phase 2 is gated on Phase 1b.** Do not combine in one PR.
- **B12 word-diff must not affect streaming path.** The streaming `_block.py` is the LINE-BUFFER path. Changes to `_render_diff_chunk` must not increase per-line latency. Use pre-accumulated chunks, not per-line SequenceMatcher.
