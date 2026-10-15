# TAUD-6 — ASSIST Single-Write-Site Enforcement Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-4, COMP-5, COMP-11, COMP-13
**Test file:** `tests/tui/test_composer_assist_write_site.py`
**Estimated tests:** 10

---

## Summary

`docs/composer-concept.md` clause CC-12 pins `_resolve_assist` as the single write site for `self.assist`. Three bypasses currently exist: (a) `services/keys.py` Esc handler (inside `dispatch_key`) manipulates `--visible` CSS class directly instead of calling `_resolve_assist(NONE)`; (b) `dispatch_input_submitted` early-return branches leave `self.assist` stale after submit; (c) `_resolve_assist`'s PICKER fail-path leaves `self.assist` at its old value when `_open_skill_picker` returns falsy.

This spec routes all assist mutation through `_resolve_assist` and adds an invariant gate forbidding external `self.assist =` assignments.

---

## COMP-4 — `dispatch_input_submitted` calls `_resolve_assist(NONE)` unconditionally

### Problem

`services/keys.py`, `dispatch_input_submitted` (line 598). Full signature:

```python
def dispatch_input_submitted(self, event: Any) -> None:
```

Three early-return branches skip the widget's `action_submit` path, which is where `_resolve_assist(NONE)` is normally called:

- Bash passthrough branch (line 617): returns after `self.app._svc_bash.run(cmd)`.
- Unknown-slash branch (line 636): returns after `self.app._flash_hint(...)`.
- Agent-running / queue branch (lines 653-668): returns after queuing.

After any of these returns, `self.assist` and `self.suggestion` stay stale.

### Fix

Insert the following block immediately after the postamble-flush try/except (after line 611) and before the `from hermes_cli.tui.widgets import ThinkingWidget` import at line 613 — i.e., before any early-return branch:

```python
# Unconditionally clear ASSIST state on every submit path (CC-12).
try:
    from hermes_cli.tui.input_widget import HermesInput as _HI
    _inp = self.app.query_one(_HI)
    _inp._resolve_assist(AssistKind.NONE)
except NoMatches:  # il-ex-1-exempt: swallow
    pass
```

`AssistKind` must be imported at the top of `services/keys.py` (lazy import inside the block is also acceptable to avoid circular imports — follow the pattern used for other lazy imports in that file).

No existing lines are deleted. The three early-return branches are unchanged.

### Tests (3)

- `test_dispatch_clears_assist_on_bash_submit` — patch `_resolve_assist`; dispatch an event with value `"!ls"`; assert `_resolve_assist` called with `AssistKind.NONE` before the bash branch runs.
- `test_dispatch_clears_assist_on_unknown_slash` — patch `_resolve_assist`; dispatch value `"/notreal"`; assert `_resolve_assist` called with `AssistKind.NONE`.
- `test_dispatch_clears_assist_when_agent_running` — patch `_resolve_assist`; set `agent_running=True`; dispatch a non-queue value; assert `_resolve_assist` called with `AssistKind.NONE`.

### Implementation amendment (CMO5-5, 2026-05-16 reconciliation)

**The bash branch is exempt from the unconditional clear.** Shipped code
(`hermes_cli/tui/services/keys.py:582-625`) places the `!cmd` early-return
BEFORE the `_resolve_assist(AssistKind.NONE)` call:

```python
# --- bash passthrough: "!cmd" prefix ---
# CMO5-5: bash early-return must happen BEFORE ASSIST-clear so that
# bash-mode text is never mishandled as a slash command teardown.
if isinstance(text, str) and text.lstrip().startswith("!"):
    ...
    self.app._svc_bash.run(cmd)
    return  # ← returns WITHOUT clearing ASSIST

# Unconditionally clear ASSIST state on every submit path (CC-12).
# CMO5-5: placed AFTER bash early-return so bash-mode bypass is clean.
try:
    ...
    _inp._resolve_assist(AssistKind.NONE)
```

Rationale: clearing ASSIST around a bash submit would teardown an active
slash-completion overlay that the user just opened for the NEXT line of
input. Bash submits don't write to history or close the composer session,
so leaving ASSIST alone is the right contract.

Effective test (see
`tests/tui/test_composer_assist_write_site.py::test_dispatch_does_not_clear_assist_on_bash_submit`):
asserts `_resolve_assist.assert_not_called()` after a `!ls` submit. The
other two COMP-4 tests (unknown-slash, agent-running) are unchanged and
still assert the unconditional clear.

---

## COMP-5 — Esc handler routes through `_resolve_assist(NONE)`

### Problem

`services/keys.py`, inside `dispatch_key`, lines 280-289 (the completion-overlay Esc block):

```python
try:
    from hermes_cli.tui.completion_overlay import CompletionOverlay as _CO
    _co = self.app.query_one(_CO)
    if _co.has_class("--visible"):
        _co.remove_class("--visible")
        _co.remove_class("--slash-only")
        event.prevent_default()
        return
except NoMatches:  # il-ex-1-exempt: swallow
    pass
```

This writes CSS classes directly on the overlay widget instead of routing through `_resolve_assist`. This violates CC-12 and leaves `self.assist` at `AssistKind.OVERLAY` — so `_completion_overlay_visible()` (which reads `self.assist == AssistKind.OVERLAY`, defined in `input/_path_completion.py:94-96`) continues to return `True`, meaning Up/Down arrow key handlers still target a now-hidden overlay.

### Fix

Replace lines 280-289 with:

```python
try:
    from hermes_cli.tui.input_widget import HermesInput as _HI
    _inp = self.app.query_one(_HI)
    if _inp.assist is AssistKind.OVERLAY:
        _inp._resolve_assist(AssistKind.NONE)
        event.prevent_default()
        return
except NoMatches:  # il-ex-1-exempt: swallow
    pass
```

`_resolve_assist(NONE)` already calls `_hide_completion_overlay()` (widget.py line 342), which removes `--visible` and `--slash-only`. The overlay is hidden through the same teardown path as all other OVERLAY→NONE transitions.

`AssistKind` import: follow the same lazy-import pattern used elsewhere in `services/keys.py`.

### Tests (3)

- `test_escape_resolves_assist_to_none` — set `inp.assist = AssistKind.OVERLAY`; dispatch Esc through `dispatch_key`; assert `inp.assist is AssistKind.NONE`.
- `test_escape_removes_visible_css_class` — confirm `--visible` CSS class removed from overlay widget (via `_resolve_assist` / `_hide_completion_overlay`, not the old direct path).
- `test_arrow_keys_inert_after_escape` — set OVERLAY, dispatch Esc, then dispatch Down; assert `_move_highlight` is not called (because `_completion_overlay_visible()` now returns False).

---

## COMP-11 — `dismiss_completion_overlay` and overlay-visible read agree

### Problem

`input/widget.py:313-316`. `dismiss_completion_overlay` already routes through `_resolve_assist` (correct). The historical divergence was that the global Esc path in `services/keys.py` used CSS class reads instead of `self.assist`, creating a split source of truth. COMP-5 closes that gap.

After COMP-5 lands, both `dismiss_completion_overlay` and the Esc handler derive visibility from `self.assist`. The regression-guard tests for this clause must be written AFTER COMP-5 is implemented (see Implementation order below).

### Fix

No production code change in this clause. Regression-guard tests only.

### Tests (2)

- `test_overlay_visible_state_consistent_with_assist` — for transitions NONE→OVERLAY and OVERLAY→NONE via `_resolve_assist`, assert `_completion_overlay_visible()` and `(self.assist == AssistKind.OVERLAY)` agree at every step.
- `test_no_direct_css_class_write_outside_resolve_assist` — AST sweep: in `services/keys.py`, assert no line outside the new COMP-5 block matches `remove_class\("--visible"\)` or `add_class\("--visible"\)` on a completion overlay widget.

---

## COMP-13 — PICKER fail-path restores clean assist

### Problem

`input/widget.py`, `_resolve_assist`, PICKER branch (lines 370-382):

```python
elif target is AssistKind.PICKER:
    self.suggestion = ""
    try:
        self.app.status_ghost_suggestion = False
    except Exception:  # il-ex-1-exempt: swallow
        _log.debug("_resolve_assist: could not propagate ghost state to app")
    opened = self.app._open_skill_picker(
        seed_filter=self._current_trigger.fragment,
        trigger_source=SKILL_PICKER_TRIGGER_PREFIX,
    )
    if not opened:
        return  # ← BUG: self.assist is never updated; stays at old value
```

When `self.app._open_skill_picker(...)` returns falsy, `_resolve_assist` returns early at line 382 without writing `self.assist = target` (the single write site at line 386). `self.assist` remains at its pre-call value. Meanwhile `self.suggestion` was already cleared at line 371. The widget is now in a torn state: no ghost, assist not NONE, legend may show stale affordances.

`self.app._open_skill_picker` is defined on `HermesApp` (not on the widget); it returns a falsy value when the picker cannot be mounted (e.g., another picker is already active or app state is not ready).

`update_suggestion()` is defined in `input/_history.py:373`; it re-evaluates ghost text from history and calls `_apply_assist` which routes through `_resolve_assist` when available.

### Fix

Replace the `if not opened: return` at line 381-382 with:

```python
if not opened:
    # Picker mount failed; roll back to clean NONE state.
    self.assist = AssistKind.NONE   # direct write permitted here: we are inside _resolve_assist
    # self.suggestion was already cleared at line 371; defensive re-clear for clarity.
    self.suggestion = ""
    try:
        self.app.status_ghost_suggestion = False
    except Exception:  # il-ex-1-exempt: swallow
        _log.debug("_resolve_assist: could not propagate ghost state to app")
    self.update_suggestion()  # re-fire ghost if history match exists
    return
```

Note: this uses a direct `self.assist = AssistKind.NONE` write rather than a recursive `_resolve_assist(NONE)` call, to avoid re-running teardown logic that already ran at the top of the PICKER branch (suggestion cleared, status propagated). The ILASSIST-1 invariant gate (below) explicitly allowlists assignments that are textually inside `_resolve_assist`.

### Tests (2)

- `test_picker_fail_resolves_assist_to_none` — patch `self.app._open_skill_picker` to return `False`; call `_resolve_assist(AssistKind.PICKER)` on the widget; assert `widget.assist is AssistKind.NONE` and `widget.suggestion == ""`.
- `test_picker_fail_re_fires_ghost` — patch picker to return `False`; seed history so `update_suggestion` would find a match; assert ghost suggestion re-populated after the call.

### Implementation amendment (CMO4-7 + CMO4-2 + CMO-AUDIT-M8, 2026-05-16 reconciliation)

Shipped code (`hermes_cli/tui/input/widget.py:384-465`) refines the proposed
rollback in three ways:

1. **CMO4-7 helper.** The "direct `self.assist = NONE` write" was extracted
   into `_resolve_assist_to_none()` which itself calls
   `_resolve_assist(AssistKind.NONE)`. This routes through the canonical
   teardown path instead of duplicating it; the ILASSIST-1 gate still
   passes because the call resolves to the single write site.

2. **CMO-AUDIT-M8 defensive dismiss.** Before the rollback, prod calls
   `self._dismiss_skill_picker()` to clean up any partially-mounted picker
   in case `_open_skill_picker` returned `False` *after* mounting some UI.

3. **CMO4-2 deferred re-fire.** `update_suggestion()` is invoked via
   `self.call_after_refresh(self.update_suggestion)` rather than
   synchronously. This prevents synchronous re-entry into `_resolve_assist`
   from triggering a NONE→GHOST→NONE watcher-flicker race during PICKER
   rollback.

Effective shipped block:

```python
if not opened:
    # CMO-AUDIT-M8: defensively dismiss any partially-mounted picker
    self._dismiss_skill_picker()
    # CMO4-7: route through the canonical NONE teardown
    self._resolve_assist_to_none()
    # CMO4-2: defer to prevent synchronous re-entry race
    try:
        self.call_after_refresh(self.update_suggestion)
    except Exception:
        _log.debug("PICKER rollback: call_after_refresh unavailable", exc_info=True)
    return
```

The Tests (2) above still pass; the second test's "ghost re-populated"
assertion is now observable because test stubs treat `call_after_refresh`
as a synchronous shim (see
`tests/tui/test_composer_assist_write_site.py::TestComp13PickerFailPath`).

---

## Invariant gate ILASSIST-1

Add AST sweep to `tests/tui/test_invariants.py`.

### Required helper definitions (add near the top of `test_invariants.py`, after existing helpers)

```python
# ILASSIST-1 helpers
_COMPOSER_INPUT_ROOT = _REPO_ROOT / "hermes_cli" / "tui" / "input"

COMPOSER_PATHS: list[str] = [
    str(p) for p in _COMPOSER_INPUT_ROOT.rglob("*.py")
    if "__pycache__" not in p.parts
]


def _is_self_attr(node: ast.expr, attr: str) -> bool:
    """Return True if node is `self.<attr>`."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        and node.attr == attr
    )


def _enclosing_func(tree: ast.Module, target: ast.stmt) -> str | None:
    """Return the name of the innermost function definition containing `target`, or None."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in ast.walk(node):
                if child is target:
                    return node.name
    return None
```

### Gate

```python
def test_ilassist_1_single_write_site():
    """Only _resolve_assist may assign to self.assist (ast.Assign or ast.AugAssign)."""
    for path in COMPOSER_PATHS:
        tree = ast.parse(pathlib.Path(path).read_text())
        for node in ast.walk(tree):
            # Check both regular assignment and augmented assignment
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if _is_self_attr(target, "assist"):
                        enclosing = _enclosing_func(tree, node)
                        assert enclosing == "_resolve_assist", (
                            f"{path}: self.assist assigned outside _resolve_assist "
                            f"(in function {enclosing!r})"
                        )
            elif isinstance(node, ast.AugAssign):
                if _is_self_attr(node.target, "assist"):
                    enclosing = _enclosing_func(tree, node)
                    assert enclosing == "_resolve_assist", (
                        f"{path}: self.assist augmented-assigned outside _resolve_assist "
                        f"(in function {enclosing!r})"
                    )
```

### Scope notes

- The sweep covers `hermes_cli/tui/input/**/*.py` only (`COMPOSER_PATHS`).
- `_history.py`'s `_apply_assist` helper is a free function that calls `widget._resolve_assist(...)` via `getattr` — it does not write `self.assist` directly and is not flagged by the AST sweep.
- The direct `self.assist = AssistKind.NONE` write added by the COMP-13 fix is inside `_resolve_assist` and is therefore allowlisted by the gate (`_enclosing_func` returns `"_resolve_assist"`).
- Reactive setter dispatch (Textual internals) does not produce an `ast.Assign` node in user-authored source and is not affected.

---

## Implementation order

1. **COMP-4** — insert `_resolve_assist(NONE)` call at top of `dispatch_input_submitted` (`services/keys.py`). Single insertion, no deletions.
2. **COMP-5** — replace CSS-class manipulation block (`services/keys.py:280-289`) with `_resolve_assist(NONE)` call. Deletes 10 lines, adds ~8 lines.
3. **COMP-13** — replace `if not opened: return` in `_resolve_assist` PICKER branch (`input/widget.py:381-382`) with rollback block. Deletes 2 lines, adds ~9 lines.
4. **COMP-11** — write regression-guard tests only (no production code). Depends on COMP-5 being implemented first.
5. **ILASSIST-1** — add helper definitions and gate to `tests/tui/test_invariants.py`.
