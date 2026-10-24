# Tool Calls — Error Recovery Contract Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-26
**Branch base:** `feat/textual-migration`
**Addresses:** TCS audit 2026-04-26 issue E-1 (recovery surface fragmentation), with knock-ons for E-2 (action auto-injection contract) and E-3 (is_error definition drift) handled in polish-pass spec
**Test file:** `tests/tui/test_tool_error_recovery_contract.py`
**Estimated tests:** 20

---

## Summary

When a tool call errors, the user sees the same information echoed across five surfaces:

| Surface          | Today                                                                |
|------------------|----------------------------------------------------------------------|
| Header icon      | red variant + error_kind icon swap                                   |
| Header tail      | `exit N` chip + `⚠ stderr (e)` warn chip + `hint:remediation` chip   |
| Body             | stays expanded (modal override per concept.md)                       |
| Footer           | stderr_tail (8 lines), auto-injected `retry` button, `copy err` button |
| Hint row         | `ERROR_HINTS` variant with `[r] retry`, `[e] stderr`                 |

The duplication is unintentional — each was added by a different audit. The user has to scan all five to understand what failed and what to do about it. There is no canonical answer to "where do I look first?"

This spec declares a recovery contract:

> **Header surfaces the *category* of error (icon + exit chip).
> Body surfaces the *evidence* (stderr_tail, expanded).
> Footer surfaces the *action* (retry button, copy err button).**

Each surface owns one responsibility. The chips that violate this contract — `⚠ stderr` warn chip in the header, `hint:remediation` chip in the header, stderr_tail in the footer's compact mode, `[e] stderr` in the hint row when the footer already has the chip — are removed or moved.

The `is_error` ambiguity (three definitions across `_actions._is_error()`, `ToolCallViewState.is_error`, `summary.is_error`) is handled in the polish-pass spec (E-3).

---

## ER-1 — Body owns evidence: always render stderr_tail in body, never footer

### Problem

`tool_panel/_footer.py:323–338` renders stderr in the footer:

```python
def _render_stderr(self, tail: str) -> "Any":
    ...
    if self.has_class("compact"):
        result.append(f"  {lines[-1]}  (e for full)", style=f"dim {_err}")
        return result
    for i, line in enumerate(lines[-8:]):
        if i > 0:
            result.append("\n")
        result.append(f"  {line}", style=f"dim {_err}")
    return result
```

The footer is supposed to be the *action* surface. Putting evidence (stderr text) there crowds the chips and creates the compact-mode hack `(e for full)` that asks the user to press `e` to copy the *thing they are already looking at*.

The body, meanwhile, already stays expanded for errors (modal override in `LayoutResolver._compute_tier:259–261`) and renders the *full* stderr as part of the classified output — but only if the tool's output happens to include stderr. If the tool emits a structured error result with `stderr_tail` populated separately, the body never shows it.

### Fix

Move stderr_tail rendering into the body. Add a stderr-tail strip that mounts inside `ToolBodyContainer` below the main body widget, visible only when `summary.stderr_tail` is non-empty:

```python
# tool_blocks/_header.py — ToolBodyContainer.compose (extend)

DEFAULT_CSS = """
ToolBodyContainer { height: auto; display: none; }
ToolBodyContainer.expanded { display: block; }
ToolBodyContainer .--microcopy { ... }
ToolBodyContainer .--args-row { ... }
ToolBodyContainer .--stderr-tail {           /* NEW */
    height: auto;
    max-height: 8;
    display: none;
    color: $error 80%;
    padding: 0 2;
}
ToolBodyContainer .--stderr-tail.--active { display: block; }
"""

def compose(self) -> ComposeResult:
    yield Static("", classes="--args-row")
    parent_block = self._omission_parent_block
    if parent_block is not None:
        # ... omission bar top
    yield Static("", classes="--microcopy")
    yield CopyableRichLog(markup=False, highlight=False, wrap=False)
    yield Static("", classes="--stderr-tail")    # NEW — between body widget and bottom omission bar
    if parent_block is not None:
        # ... omission bar bottom (AFTER --stderr-tail, not before)

def set_stderr_tail(self, tail: "str | None") -> None:
    """Mount/unmount the stderr-tail strip below the body."""
    from textual.css.query import NoMatches
    try:
        w = self.query_one(".--stderr-tail", Static)
    except NoMatches:
        return
    if not tail:
        w.remove_class("--active")
        w.update("")
        return
    from rich.text import Text
    from hermes_cli.tui.body_renderers._grammar import SkinColors
    err = SkinColors.from_app(getattr(self, "app", None)).error
    out = Text()
    for i, line in enumerate(tail.splitlines()[-8:]):
        if i > 0:
            out.append("\n")
        out.append(line, style=f"dim {err}")
    w.update(out)
    w.add_class("--active")
```

In `tool_panel/_completion.py::CompletionMixin.set_result_summary`, after the `update_summary_v4` call, add:

```python
body = getattr(self._block, "_body", None)
if body is not None and hasattr(body, "set_stderr_tail"):
    body.set_stderr_tail(summary.stderr_tail or None)
```

This is the single update point. Do not call `set_stderr_tail` from inside `_footer.py`; the footer must not know about `ToolBodyContainer`.

Remove stderr rendering from `FooterPane`:

```python
# _footer.py — DELETE these blocks (lines 205–218):
#   FooterPane > .footer-stderr { ... }
#   FooterPane.has-stderr > .footer-stderr { display: block; }
#   FooterPane.compact > .footer-stderr { ... }

# _footer.py — DELETE _render_stderr (lines 323–338).
# _footer.py — DELETE the stderr_row Static and its yield (lines 310, 317).
# _footer.py — DELETE has-stderr class management (lines 407–412).

# _footer.py:304 and _completion.py:30 — REMOVE rs.stderr_tail from the
# _has_footer_content disjunction:
#   Before: rs.chips or rs.stderr_tail or rs.actions or rs.artifacts
#   After:  rs.chips or rs.actions or rs.artifacts
# Rationale: stderr is now body's responsibility; a block with only stderr_tail
# and no chips/actions/artifacts should show no footer (not a blank row).
```

### Behavior table

| State                                | Body shows stderr | Footer shows stderr |
|--------------------------------------|-------------------|---------------------|
| terminal, error, stderr_tail present | yes (expanded)    | no                  |
| terminal, error, no stderr_tail      | no                | no                  |
| terminal, ok, stderr_tail present    | yes               | no                  |
| streaming, error                     | progressive        | no                  |
| collapsed                            | hidden (collapsed body)  | no            |

### Tests (6)

- `test_set_stderr_tail_mounts_strip_with_text`
- `test_set_stderr_tail_none_hides_strip`
- `test_set_stderr_tail_truncates_to_8_lines`
- `test_footer_no_longer_renders_stderr` — `assert not hasattr(FooterPane, "_render_stderr")`.
- `test_footer_no_has_stderr_class_after_summary_update`
- `test_footer_hidden_when_only_stderr_tail_present` — build `ResultSummaryV4` with non-empty `stderr_tail` but empty `chips`, `actions`, `artifacts`; assert `FooterPane` `display` is `"none"` (i.e., `_has_footer_content` returns `False`).

---

## ER-2 — Header owns category: drop `⚠ stderr` warn chip and `hint:remediation` chip

### Problem

`tool_blocks/_header.py:358–392` renders two header chips that overlap with body/footer:

```python
# stderrwarn — points to the footer (now moves to body per ER-1)
tail_segments.append(("stderrwarn", Text("  ⚠ stderr (e)", style=f"bold {warn_color}")))

# remediation — duplicates remediation already in summary.actions footer chips
tail_segments.append(("remediation", Text(f"  hint:{_rh}", style=self._colors().warning_dim)))
```

Both chips are pointers to information that lives elsewhere (stderr → body now per ER-1; remediation → footer chip). They are pure crowding.

### Fix

Delete the two segment branches:

```python
# _header.py — REMOVE lines 358–374 (stderrwarn block) and 388–392 (remediation block)
```

Drop them from drop-order arrays:

```python
# layout_resolver.py — REMOVE "stderrwarn" and "remediation" entries from
# _DROP_ORDER_DEFAULT, _DROP_ORDER_HERO, _DROP_ORDER_COMPACT
```

The header keeps the `exit` chip (category indicator: `exit 1`, `exit 127`, `ok`) and the icon error variant. The category answer is "this returned a non-zero exit code"; the body shows what stderr said; the footer shows the retry/copy actions.

**Footer remediation row (also remove):** The footer has a separate `_remediation_row` widget distinct from the header chip — this is older infrastructure that pre-dates the chip and must be removed alongside it:

```python
# _footer.py — DELETE _remediation_row Static and its yield (lines 311, 318).
# _footer.py — DELETE has-remediation CSS (lines 219–225).
# _footer.py — DELETE has-remediation class management (lines 414–415).
# _completion.py:436–438 — DELETE the block that writes to _footer_pane._remediation_row.
```

All drop-order arrays (`_DROP_ORDER_DEFAULT`, `_DROP_ORDER_HERO`, `_DROP_ORDER_COMPACT`, and any `_DROP_ORDER_TRACE` variant) must also drop `"stderrwarn"` and `"remediation"`.

### Behavior table

| Header chip | Before | After |
|-------------|--------|-------|
| exit code   | shown  | shown |
| ⚠ stderr    | shown  | removed |
| hint:remediation | shown | removed |
| icon error variant | shown | shown |

### Tests (5)

- `test_header_no_stderrwarn_segment` — render error block; `"stderrwarn"` not in segment names.
- `test_header_no_remediation_segment` — render block with `_remediation_hint` set; `"remediation"` not in segment names.
- `test_header_keeps_exit_chip` — error block; `"exit"` segment present with `exit N`.
- `test_drop_order_no_stderrwarn_remediation` — all drop-order arrays (`_DROP_ORDER_DEFAULT`, `_DROP_ORDER_HERO`, `_DROP_ORDER_COMPACT`) don't list `"stderrwarn"` or `"remediation"`.
- `test_footer_no_remediation_row_after_spec_lands` — `assert not hasattr(FooterPane, "_remediation_row")` and `"has-remediation"` not in `FooterPane.DEFAULT_CSS`.

---

## ER-3 — Footer owns action: retry + copy err become first-class chips

### Problem

`_footer.py:384–400` auto-injects retry and copy_err actions:

```python
if summary.is_error and not any(a.kind == "retry" for a in actions_to_render):
    actions_to_render.insert(0, _Action(label="retry", hotkey="r", kind="retry", payload=None))

if summary.stderr_tail and not any(a.kind == "copy_err" for a in actions_to_render):
    actions_to_render.append(_Action(label="copy err", hotkey="e", kind="copy_err", payload=None))
```

Auto-injection is a contract violation (E-2 in audit) — fixed in polish-pass spec by moving to parse-time. Here we keep injection for now but make the chips the *primary* recovery affordance: they're always first in the row, with prominent style, and the hint row defers to them.

### Fix

Update `_rebuild_action_buttons` to sort actions with retry/copy_err first and tag them with a `--recovery-action` class:

```python
# _footer.py — replacement for _rebuild_action_buttons (lines 480–501)

_RECOVERY_KINDS = ("retry", "copy_err")
_RECOVERY_ORDER = {k: i for i, k in enumerate(_RECOVERY_KINDS)}

def _rebuild_action_buttons(
    self, summary: "ResultSummaryV4", actions_to_render: list
) -> None:
    from rich.text import Text as RichText
    from textual.css.query import NoMatches
    action_row = getattr(self, "_action_row", None)
    if action_row is None:
        return
    try:
        for btn in list(action_row.query(".--action-chip")):
            btn.remove()
    except NoMatches:
        pass  # no chips mounted yet — expected on first call
    filtered = [a for a in actions_to_render if a.kind in _IMPLEMENTED_ACTIONS]
    # Recovery first, preserving definition order (retry before copy_err)
    filtered.sort(key=lambda a: (_RECOVERY_ORDER.get(a.kind, len(_RECOVERY_KINDS)), a.kind))
    if not filtered:
        self.remove_class("has-actions")
        return
    buttons = []
    for action in filtered:
        label = RichText(f"[{action.hotkey}] {action.label}", no_wrap=True)
        cls = "--action-chip"
        if action.kind in _RECOVERY_KINDS:
            cls += " --recovery-action"
        btn = Button(label, classes=cls, name=action.kind)
        buttons.append(btn)
    if buttons:
        action_row.mount(*buttons)
    self.add_class("has-actions")
```

CSS:

```css
/* _footer.py DEFAULT_CSS */
FooterPane > .action-row > .--action-chip.--recovery-action {
    color: $accent;
    text-style: bold;
}
FooterPane > .action-row > .--action-chip.--recovery-action:hover {
    color: $accent;
    background: $accent 20%;
}
```

The hint row (per H-2 in hint-pipeline spec) already dedups against visible footer chips; with retry+copy_err chips first-class, `[r] retry` and `[e] stderr` are reliably suppressed from the hint row when the footer is visible. **Audit cross-reference:** when the recovery contract lands together with hint H-2, the hint row says `Enter toggle · y copy · F1 help` for an error block — recovery is in the footer where it belongs.

### Tests (4)

- `test_recovery_actions_sorted_first`
- `test_recovery_action_has_recovery_class`
- `test_non_recovery_action_no_recovery_class`
- `test_retry_first_then_copy_err`

---

## ER-4 — Hint row defers stderr/retry hints to footer

### Problem

`tool_panel/_actions.py:21–22` (current static tuples — being replaced by hint-pipeline spec H-1):

```python
DEFAULT_HINTS: tuple[str, ...] = ("[y] copy", "[t] kind", "[r] retry", "[e] stderr", "[f1] all")
ERROR_HINTS: tuple[str, ...] = ("[y] copy", "[e] stderr ▸", "[r] retry", "[f1] all")
```

Even after the hint-pipeline rewrite (H-2), the dynamic `_collect_hints` would re-add `[r] retry` and `[e] stderr` *unless* dedup against visible footer chips fires. The dedup is conditional on `_visible_footer_action_kinds()` returning the kinds — which itself depends on the footer being visible (`fp.styles.display != "none"`).

When budget=0 (HERO tier, user_collapsed) the footer is hidden, so the dedup short-circuits and the hint row gets the chip back. **That is the right behavior** in HERO/collapsed: the user can't see the footer button, so they need the keyboard hint. This is documented behavior, not a bug.

### Fix

No new code in this spec. The existing `_build_hint_text` in `_actions.py:614` already contains the correct dedup logic (lines 638–661) — when the footer is visible and shows a `copy_err`/`retry` chip, the hint row omits those entries. This section adds a documentation comment inside `_build_hint_text` to make the contract explicit, and tests that verify it:

```python
# _actions.py — inside _build_hint_text, next to the retry/stderr branches (~line 638)

# Recovery — dedup against visible footer chips. When footer is hidden
# (HERO, collapsed), the hint row provides the only keyboard surface,
# so add the hint.
if has_stderr and "copy_err" not in visible:
    contextual.append(("e", "stderr"))
if is_error and "retry" not in visible and not streaming:
    contextual.append(("r", "retry"))
```

The footer chip dedup is correct as written. The recovery contract requires no further code change here, only the *tests* that verify the contract holds in both the visible-footer and hidden-footer cases.

### Tests (3)

- `test_recovery_hint_suppressed_when_footer_visible_with_chip`
- `test_recovery_hint_present_when_footer_hidden_in_hero`
- `test_recovery_hint_present_when_user_collapsed_footer_zero_budget`

---

## ER-5 — Header `_render_v4` cleans up dropped names from segment iteration

### Problem

`_header.py:264` and the trim path use stable names (`"hero"`, `"chip"`, `"diff"`, `"chevron"`, `"linecount"`, `"flash"`, `"duration"`, `"exit"`, plus the now-deleted `"stderrwarn"`, `"remediation"`, `"badge"`, `"spinner"`). After ER-2 deletes `stderrwarn` and `remediation`, no test or call site should reference those names.

### Fix

Audit and remove. Search for the strings and clean any test fixtures or comments that still mention them:

```bash
grep -rn '"stderrwarn"\|"remediation"' hermes_cli/ tests/
```

Any remaining hits become test-only fixtures asserting absence (per ER-2 tests) or get deleted.

### Tests (2)

- `test_no_stderrwarn_in_codebase` — meta-test: `grep -rn '"stderrwarn"' hermes_cli/` returns zero hits. (The name is unique enough that any hit is a bug.)
- `test_no_remediation_chip_segment_in_codebase` — meta-test: `grep -rn 'tail_segments.*"remediation"' hermes_cli/tool_blocks/` returns zero hits. Use the targeted grep (not bare `'"remediation"'`) so that delete-list comments and `_remediation_hint` variable references do not produce false positives.

(Per `feedback_ast_sweep_kwarg_tests.md`, bare string grep flags comments and variable names. The targeted pattern `tail_segments.*"remediation"` restricts to segment-construction call sites.)

---

## ER-6 — Update `audit_tui_full_2026-04-25.md` cross-references

### Problem

Prior audit memory has entries (`project_audit1_error_prominence`, `project_audit3_completion_accept`) that touched some of these surfaces. The recovery contract supersedes them; documentation should reflect this.

### Fix

Update `MEMORY.md` index entry for the recovery contract once IMPLEMENTED. The relevant text:

```
## Error Recovery Contract (2026-04-26)
- [Error Recovery Contract](project_error_recovery_contract.md) — IMPLEMENTED 2026-XX-XX; ER-1..ER-5; body=evidence/header=category/footer=action; stderr moved to body; stderrwarn+remediation chips removed; recovery class on retry/copy_err; N tests; commit XXX
```

No code change for ER-6; documentation only. Listed for completeness.

### Tests (0)

Documentation step.

---

## Implementation order

1. **ER-1 + ER-2 together** — ER-2 deletes the header chip that pointed to footer stderr; ER-1 removes stderr from the footer and moves it to the body. These must land in the same commit to avoid a window where stderr is invisible (chip gone, footer stderr gone, body strip not yet present). ER-2 is purely deletion with no behavior risk; ER-1 adds the body strip.
2. **ER-3** — recovery action sort + class. Independent; can land in parallel with ER-1/ER-2.
3. **ER-4** — verify dedup contract holds (doc comment + tests only; no logic change).
4. **ER-5** — meta-tests + grep cleanup. Run after ER-1/ER-2 land so the meta-tests start green.
5. **ER-6** — memory index update at IMPLEMENTED transition.

---

## Test file layout

```python
# tests/tui/test_tool_error_recovery_contract.py

class TestStderrInBody:                   # ER-1, 6 tests
class TestHeaderNoStderrwarnRemediation:   # ER-2, 5 tests
class TestFooterRecoveryActions:           # ER-3, 4 tests
class TestHintRowDefersToFooter:           # ER-4, 3 tests
class TestNoLegacyChipNames:               # ER-5, 2 tests
# Total: 20 tests
```

---

## Behavior diff summary

| Surface       | Information shown after this spec lands              |
|---------------|------------------------------------------------------|
| Header icon   | error variant (red, error_kind icon) — unchanged    |
| Header chips  | `exit N` only (was `exit N · ⚠ stderr · hint:remediation`) |
| Body          | classified output + new `--stderr-tail` strip below |
| Footer chips  | `[r] retry` (recovery) · `[e] stderr` (recovery) · other actions |
| Footer stderr | removed                                              |
| Hint row      | `Enter toggle · y copy · F1 help` (when footer visible) |

Net: every piece of error information lives in exactly one place, with predictable navigation between surfaces (`e` from anywhere → footer `copy err` button → copies stderr to clipboard).
