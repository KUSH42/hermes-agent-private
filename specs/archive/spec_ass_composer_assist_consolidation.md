# Composer — ASSIST Consolidation + composer-concept doc closure (SPEC-ASS)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** H1, H2, M6, M9, M11, CC-1, CC-2, CC-3, CC-4, CC-5, CC-6, CC-7, CC-8, CC-9, CC-10, CC-11, CC-12
**Test file:** `tests/tui/test_composer_assist_consolidation.py`
**Estimated tests:** 33
**Concept doc:** `docs/composer-concept.md` — active, no freeze. Edits permitted; this spec also closes a long-running drift catalogue inside the doc.

---

## Summary

`composer-concept.md` mandates `_resolve_assist()` as the single write site for the ASSIST axis. In practice ASSIST state is spread across **three independent reactives/flags**: `_completion_overlay_active` (Python bool on `HermesInput`), the `--visible` CSS class on `CompletionOverlay`, and an implicit DOM probe for `SkillPickerOverlay`. AutoDismiss flips one of those three but not the others, leaving MODE wedged at COMPLETION indefinitely (CC-1, H2). Placeholder priority order inverts the BASH > COMPLETION contract (CC-2). Legend literals are not byte-exact with `LEGENDS` (CC-3). The doc itself has six stale drift catalogue entries (CC-5/6/9/10/11) that lag the code.

This spec introduces a single reactive `assist: AssistKind` on `HermesInput` (typed enum, single source of truth), migrates every consumer (mode, chevron, placeholder, `--visible`, watchers) to read it, fixes priority/literal/lock-gate bugs, removes scope-creep findings (CC-12), and closes the drift catalogue with documented "CLOSED" annotations.

---

## ASS-1 — Introduce `AssistKind` reactive on `HermesInput`

### Problem

Multiple readers consult inconsistent sources for ASSIST state. `_completion_overlay_active` is a plain `bool` (CC-9 partial). No central read gate.

### Fix

`AssistKind` already exists in `hermes_cli/tui/input/_assist.py` (imported by `widget.py`) with the correct values (`NONE`, `GHOST`, `OVERLAY`, `PICKER` via `auto()`). **Do not redefine it in `widget.py`.**

The only change in `widget.py` is:

1. Add a `reactive` field to `HermesInput` at class level:

```python
from textual.reactive import reactive
# (already imported; this line is for reference only)

class HermesInput(_HistoryMixin, _AutocompleteMixin, _PathCompletionMixin, TextArea, can_focus=True):
    assist: reactive[AssistKind] = reactive(AssistKind.NONE)
```

2. Remove `self._completion_overlay_active: bool = False` from `__init__` (line 176). All reads of `_completion_overlay_active` are replaced with `self.assist == AssistKind.OVERLAY`; all writes are replaced by calls to `_resolve_assist`.

3. `_resolve_assist(target: AssistKind)` becomes the **only** site that writes `self.assist = target` (a single assignment at the end of the function after all side-effects). No other site may assign to `self.assist` directly.

### Tests (3)

- `test_assist_reactive_default_is_none`
- `test_resolve_assist_is_only_write_site` (AST-walk asserting no `self.assist =` outside `_resolve_assist`)
- `test_assist_enum_values_match_concept_doc` (verifies `AssistKind` has NONE/GHOST/OVERLAY/PICKER; does not check string values since `auto()` is used)

---

## ASS-2 — PICKER state drives chevron/legend/placeholder via `watch_assist` (closes M11, partial CC-4)

### Problem

`HermesInput` has no mechanism to update chevron, legend, or placeholder when `assist == PICKER`. Chevron/legend lie about state during SkillPicker open. CC-4 (docstring `InputMode.AGENT`) is a doc-side symptom of this gap.

### Fix

Decision: do **not** add `InputMode.PICKER`. The picker is an ASSIST-level state, not a MODE-level state — MODE remains the underlying user mode (NORMAL/BASH/etc.) while ASSIST overlays the picker chrome. Concept doc agrees with this.

Instead, add a `watch_assist` watcher on `HermesInput` that handles PICKER-specific chrome:

```python
def watch_assist(self, old: AssistKind, new: AssistKind) -> None:
    """Sync chevron and legend when ASSIST changes to/from PICKER."""
    if new == AssistKind.PICKER or old == AssistKind.PICKER:
        self._sync_picker_chevron(new == AssistKind.PICKER)
        self._sync_picker_legend(new == AssistKind.PICKER)
    self._refresh_placeholder()

def _sync_picker_chevron(self, picker_active: bool) -> None:
    """Show picker glyph '$' when PICKER is active; restore mode chevron when not."""
    if picker_active:
        try:
            self.query_one("#input-chevron", Label).update(RichText("$ "))
        except Exception:
            # NoMatches or unmounted: chevron not yet rendered — best-effort update, safe to skip.
            pass
    else:
        self._sync_chevron_to_mode(self._mode)

def _sync_picker_legend(self, picker_active: bool) -> None:
    """Show picker legend when PICKER is active; restore mode legend when not."""
    try:
        from hermes_cli.tui.widgets.input_legend_bar import InputLegendBar
        legend = self.app.query_one("#input-legend-bar", InputLegendBar)
        if picker_active:
            legend.show_legend("picker")
        else:
            self._sync_legend_to_mode(self._mode)
    except NoMatches:
        pass  # legend bar may not be mounted yet
    except Exception as exc:
        _log.debug("picker legend sync failed: %s", exc, exc_info=True)
```

Also update `_refresh_placeholder` to set `placeholder = "(skill)"` when `assist == PICKER` (insert before the BASH branch — PICKER wins over all other states during picker session):

```python
def _refresh_placeholder(self) -> None:
    if self.assist == AssistKind.PICKER:             # PICKER wins
        self.placeholder = "(skill)"
        return
    if self._rev_mode:                               # REV_SEARCH second
        ...
```

- Add `LEGENDS["picker"]` entry to the canonical table (see ASS-5 for the exact string).
- Update SkillPickerOverlay docstring (`overlays/skill_picker.py:3-6, 43, 143`) replacing all `InputMode.AGENT` → `InputMode.NORMAL` (CC-4).

### Tests (4)

- `test_chevron_reads_picker_when_assist_is_picker`
- `test_legend_picker_tier_takes_priority_over_mode`
- `test_skill_picker_docstring_uses_input_mode_normal` (grep test)
- `test_legends_table_has_picker_entry`

---

## ASS-3 — `_refresh_placeholder` priority order matches concept (CC-2)

### Problem

`widget.py:239-244` puts the COMPLETION placeholder branch **before** BASH. Concept doc drift §1 mandates BASH > COMPLETION (the function docstring at line 229 even documents the intended order).

### Fix

Reorder branches (PICKER branch is added by ASS-2's `watch_assist`; `_refresh_placeholder` still needs the full priority chain for when it is called):

```python
def _refresh_placeholder(self) -> None:
    if self.assist == AssistKind.PICKER:                # PICKER wins (ASS-2)
        self.placeholder = "(skill)"
        return
    if self._rev_mode:                                  # REV_SEARCH next
        self.placeholder = self._rev_search_placeholder()
        return
    if self.has_class("--bash-mode"):                   # BASH next
        self.placeholder = "$ bash command…"
        return
    if self.assist == AssistKind.OVERLAY:               # COMPLETION — leave unchanged
        return  # leave placeholder from underlying mode (see ASS-4)
    if self._error_state:                               # ERROR after
        ...
    self.placeholder = self._normal_placeholder()       # NORMAL last
```

### Tests (2)

- `test_placeholder_bash_wins_over_overlay`
- `test_placeholder_overlay_wins_over_error_normal`

---

## ASS-4 — COMPLETION placeholder behavior matches concept mock (CC-8)

### Problem

Concept mock for COMPLETION mode says "(unchanged from underlying mode)" — overlay floats over the unchanged underlying placeholder. Code at `widget.py:241` overwrites with `"↑↓ select  ·  Tab accept  ·  Esc close"`.

### Fix

Code follows doc (**Resolution A only** — Resolution B is rejected because it pollutes BASH placeholder and contradicts the concept doc).

The assist branch in `_refresh_placeholder` becomes a no-op (the function returns early without reassigning `placeholder`), preserving whatever the underlying mode set:

```python
if self.assist == AssistKind.OVERLAY:
    return  # leave placeholder from underlying mode
```

Note: this is the branch in ASS-3 that was previously `self.placeholder = ""`. Replace the body with `return`.

`CompletionOverlay` must carry the nav hint as a `border_subtitle`. Code search confirms no `border_subtitle` is set today. Add it to `CompletionOverlay`'s `on_mount`:

```python
def on_mount(self) -> None:
    self.border_subtitle = "↑↓ select  ·  Tab accept  ·  Esc close"
```

(Use the exact string above — double-spaces around `·`.)

**Resolution B (rejected):** overwrite placeholder. Pollutes BASH placeholder and contradicts doc.

### Tests (3)

- `test_overlay_assist_does_not_overwrite_placeholder`
- `test_underlying_bash_placeholder_visible_when_overlay_active`
- `test_completion_overlay_subtitle_carries_nav_hint`

---

## ASS-5 — `LEGENDS["completion"]` byte-exact with concept doc (CC-3)

### Problem

`widgets/input_legend_bar.py:31` reads `"@file  ·  Tab=insert  ·  Enter=run  ·  Esc=cancel"`. Concept doc table (`composer-concept.md`, MODE table row for COMPLETION) says `"@file  ·  Tab=accept  ·  Enter=accept  ·  Esc=cancel"`.

### Fix

Update `LEGENDS["completion"]` in `widgets/input_legend_bar.py` to the value mandated by the concept doc:

```python
"completion": "@file  ·  Tab=accept  ·  Enter=accept  ·  Esc=cancel",
```

(The old verbs `insert`/`run` are incorrect per the concept doc; update the doc's changelog if needed.)

Add `LEGENDS["picker"]` (new), matching the literal legend shown inside `SkillPickerOverlay` at `overlays/skill_picker.py:163`:

```python
"picker": "Enter run  ·  Tab paste  ·  ? view docs  ·  Esc cancel",
```

(Uses `·` separators with double-spaces — match the format of the existing picker footer label exactly, since both surfaces must be consistent.)

### Tests (2)

- `test_legends_completion_byte_exact_with_doc` — string equality test comparing `LEGENDS["completion"]` to the exact string above.
- `test_legends_picker_present_and_consistent` — asserts `LEGENDS["picker"]` equals the exact string above.

---

## ASS-6 — `AutoDismiss` triggers `_hide_completion_overlay` properly (closes H2, CC-1)

### Problem

`completion_overlay.py:180-186` (`on_virtual_completion_list_auto_dismiss`) removes `--visible` and `--slash-only` CSS but does **not** call `_hide_completion_overlay` on `HermesInput`. Old `_completion_overlay_active` stays True; with the ASS-1 refactor, `self.assist` would stay `OVERLAY`. MODE/legend/placeholder all wedge.

### Fix

Define `_AutoDismissBubble` as a `Message` subclass inside `CompletionOverlay` in `hermes_cli/tui/completion_overlay.py`:

```python
class _AutoDismissBubble(Message):
    """Bubbles up to HermesInput to trigger full ASSIST tear-down."""
    bubble = True
```

Replace the existing `on_virtual_completion_list_auto_dismiss` body with a bubble instead of direct CSS manipulation:

```python
def on_virtual_completion_list_auto_dismiss(
    self, _message: VirtualCompletionList.AutoDismiss,
) -> None:
    self.post_message(CompletionOverlay._AutoDismissBubble())
```

Add a handler in `HermesInput` (`widget.py`):

```python
def on_completion_overlay__auto_dismiss_bubble(
    self, ev: CompletionOverlay._AutoDismissBubble,
) -> None:
    self._hide_completion_overlay()  # single tear-down site: stops timer, resets assist
    ev.stop()
```

Note: Textual's auto-handler naming for a nested message `CompletionOverlay._AutoDismissBubble` is `on_completion_overlay__auto_dismiss_bubble`. Verify the exact handler name in tests via `message.handler_name`.

After ASS-1 lands, `_hide_completion_overlay` in `_path_completion.py` replaces line 74 (`self._completion_overlay_active = False`) with nothing — the `_completion_overlay_active` field is deleted entirely. `_hide_completion_overlay` handles only CSS/DOM/timer side-effects; `self.assist` is written exclusively by `_resolve_assist` after `_hide_completion_overlay` returns. Do **not** call `_resolve_assist` from inside `_hide_completion_overlay` — that would create a call cycle.

### Tests (3)

- `test_auto_dismiss_triggers_hide_completion_overlay`
- `test_auto_dismiss_resets_assist_to_none`
- `test_auto_dismiss_clears_path_debounce_timer`

---

## ASS-7 — `_resolve_assist(PICKER)` properly tears down OVERLAY (closes H1)

### Problem

`widget.py:282-333` PICKER branch hides completion overlay inline but doesn't stop `_path_debounce_timer`. Stale path-search timer can post-mount items into a now-stale overlay after PICKER opened.

### Fix

PICKER branch calls `self._hide_completion_overlay()` (the single tear-down site, which also stops the timer) before adding the picker. Inline hide logic deleted.

The refactored `_resolve_assist` in `widget.py` follows this structure (existing method names are preserved; `_dismiss_skill_picker` is the existing tear-down method at `widget.py:288,297`):

```python
def _resolve_assist(self, target: AssistKind) -> None:
    current = self.assist
    if current == target:
        return
    # Tear down current ASSIST first.
    if current == AssistKind.OVERLAY:
        self._hide_completion_overlay()   # stops _path_debounce_timer + hides overlay
    elif current == AssistKind.PICKER:
        self._dismiss_skill_picker()      # existing method name in widget.py
    elif current == AssistKind.GHOST:
        self.suggestion = ""              # ghost is cleared by blanking suggestion
    # Build target state (existing logic from current OVERLAY/PICKER branches).
    if target == AssistKind.OVERLAY:
        self._show_completion_overlay()
    elif target == AssistKind.PICKER:
        self.app._open_skill_picker(...)  # same args as current PICKER branch
    # Write reactive last — single write site.
    self.assist = target
```

Note: `_clear_ghost_suggestion` does not exist as a separate method; the equivalent is `self.suggestion = ""` (clears the ghost suggestion string on `HermesInput`).

### Tests (3)

- `test_overlay_to_picker_stops_path_debounce_timer`
- `test_overlay_to_picker_hides_completion_overlay_widget`
- `test_resolve_assist_idempotent_on_same_target`

---

## ASS-8 — Middle-click paste respects `disabled` (CC-7, partial H5)

### Problem

`widget.py:199-220` `on_click` handles button==2 and inserts pasted text via a `safe_run` lambda. The lambda checks only `is_mounted`; **does not check `self.disabled`**, so paste succeeds while composer is in LOCKED mode (agent streaming). H5 also flagged that the lambda calls `self.insert(out)` directly, bypassing `_sanitize_input_text`.

### Fix

Add a `disabled` check at the top of the click handler, and replace the inline lambda with a named `_handle_paste_result` method that sanitizes via `insert_text` (which internally calls `_sanitize_input_text`):

```python
def on_click(self, event: Any) -> None:
    """Middle-click pastes primary selection (X11: xclip, Wayland: wl-paste)."""
    import sys
    if getattr(event, "button", 1) != 2:
        return
    event.stop()
    if sys.platform != "linux":
        return
    if self.disabled:
        return  # composer locked; ignore paste
    cmd = _primary_selection_cmd()
    if cmd is None:
        _log.debug("middle-click paste: no primary selection tool found (xclip/wl-paste)")
        return
    safe_run(
        self,
        cmd,
        timeout=1,
        on_success=lambda out, err, rc: self._handle_paste_result(out),
    )

def _handle_paste_result(self, out: str) -> None:
    if not self.is_mounted or self.disabled:
        return
    self.insert_text(out)  # insert_text() calls _sanitize_input_text() internally
```

`insert_text` (at `widget.py:764`) already calls `_sanitize_input_text(text)` before inserting. Do **not** call `_sanitize_input_text` again in `_handle_paste_result` — that would double-sanitize. The `safe_run` signature is `safe_run(widget, cmd, timeout, on_success)` where `on_success` receives `(out, err, rc)`.

### Tests (3)

- `test_middle_click_paste_no_op_when_disabled`
- `test_middle_click_paste_sanitizes_input` — asserts `insert_text` is called (not `insert` directly), and that the text was sanitized
- `test_middle_click_paste_uses_insert_text_not_insert` — AST or mock-based check that the lambda routes through `_handle_paste_result`

---

## ASS-9 — `_show_path_completions` searching=True ordering (closes M6)

### Problem

`input/_path_completion.py:188-199`: order is `_push_to_list([])` → `_set_searching(True)` → `_resolve_assist(OVERLAY)`. Empty-list reactive may dispatch before searching=True is set; user sees one frame of "no results" before shimmer.

### Fix

Reorder:

```python
self._set_searching(True)         # shimmer first
self._push_to_list([])             # clear list under shimmer
self._resolve_assist(AssistKind.OVERLAY)  # show overlay
```

### Tests (1)

- `test_path_search_shimmer_set_before_list_cleared` — asserts that `_set_searching(True)` is called before `_push_to_list([])` by verifying call order via mock (e.g., `call_args_list` index check)

---

## ASS-10 — `--slash-only` class clears on empty items (closes M9)

### Problem

`completion_list.py:335-359`. When slash-only overlay receives empty items, `--slash-only` class persists; SlashDescPanel still renders for nothing.

### Fix

In `watch_items` (parameter names are `old` and `new`):

```python
if not new and self.has_class("--slash-only"):
    self.remove_class("--slash-only")
```

Add this block after the existing `if new: self.empty_reason = ""` line.

### Tests (1)

- `test_slash_only_class_removes_on_empty_items`

---

## ASS-11 — `SkillPickerOverlay` handles Enter inside picker-filter properly (closes H4)

### Problem

`overlays/skill_picker.py:301-303` `on_key` handles Enter via `event.stop()` + `_dispatch_selected()` unconditionally. When focus is inside `#picker-filter` (the `Input` widget), Enter dispatches the highlighted skill rather than emitting `Input.Submitted` — surprising UX.

### Fix

In `on_key`, skip dispatch when focus is inside the filter input:

```python
def on_key(self, event: events.Key) -> None:
    if event.key == "enter":
        focused = self.app.focused
        if getattr(focused, "id", None) == "picker-filter":
            return  # let Input.Submitted handler take it (do not event.stop())
        event.stop()
        self._dispatch_selected()
    elif event.key == "tab":
        ...
```

Add an `on_input_submitted` handler in `SkillPickerOverlay` to handle confirmation from the filter:

```python
def on_input_submitted(self, event: Input.Submitted) -> None:
    if event.input.id == "picker-filter":
        self._dispatch_selected()
```

Both paths (navigated Enter from option list + typed Enter in filter) reach `_dispatch_selected` with no duplicate dispatch risk because `on_key` returns early when focus is in the filter.

### Tests (2)

- `test_picker_enter_in_filter_does_not_dispatch_skill`
- `test_picker_input_submitted_dispatches_highlighted_skill`

---

## ASS-12 — `_dispatch_selected` saves draft stash (closes M7)

### Problem

`overlays/skill_picker.py:317-331` (`_dispatch_selected`) calls `inp.value = f"${candidate.name}"` and `inp.action_submit()` without first calling `inp.save_draft_stash()`. Any draft text the user had typed before opening the picker is silently lost. Also, if `inp.disabled` at the time of dispatch, `action_submit` is a silent no-op with no user feedback.

### Fix

Replace the existing body of `_dispatch_selected` (keeping the existing `candidate = self._selected_candidate()` guard and `self.dismiss()` call):

```python
def _dispatch_selected(self) -> None:
    """Enter: submit $name and close."""
    candidate = self._selected_candidate()
    if candidate is None:
        return
    self.dismiss()  # calls dismiss_overlay() per existing delegation
    try:
        from hermes_cli.tui.input_widget import HermesInput as _HI
        inp = self.app.query_one(_HI)
        if inp.disabled:
            self.app._flash_hint("composer locked — skill not run")
            return
        inp.save_draft_stash()  # preserve draft per concept locked stash/restore
        inp.focus()
        inp.value = f"${candidate.name}"
        inp.action_submit()
    except Exception:
        _log.debug("SkillPickerOverlay._dispatch_selected failed", exc_info=True)
```

Note: `self.dismiss()` is called before the `inp.disabled` check so the picker always closes even when dispatch is blocked. The `_flash_hint` call uses `self.app._flash_hint` (existing helper) because the picker is already dismissed at that point.

### Tests (3)

- `test_dispatch_selected_saves_draft_stash` — verifies `inp.save_draft_stash()` is called before `inp.value` is mutated
- `test_dispatch_selected_flashes_when_locked` — verifies `app._flash_hint` is called and `action_submit` is NOT called when `inp.disabled`
- `test_dispatch_selected_does_not_call_action_submit_when_disabled`

---

## ASS-13 — Remove duplicated `_rev_query` declaration (closes CC-11)

### Problem

`widget.py:160` declares `self._rev_query: str = ""` in `__init__`; `widget.py:186` declares `_rev_query: reactive[str] = reactive("")` at class level. The `__init__` assignment shadows the reactive; `watch__rev_query` may not fire on changes from `_rev_search_find()`.

### Fix

Delete `self._rev_query = ""` at line 160. The reactive declaration at line 186 provides correct initialization (`reactive("")`).

### Tests (1)

- `test_rev_query_changes_trigger_watcher`

---

## ASS-14 — Composer-concept doc drift catalogue closure (closes CC-5, CC-6, CC-9, CC-10)

### Problem

The drift catalogue inside `composer-concept.md` lists open items that have been (partially) closed by code:

- **drift §1** — `_completion_overlay_active` reactive mirror: code uses bool flag (closed differently than doc described).
- **drift §6** — `--rev-search` host class: code added it (`_history.py:179, 222`); doc still says "no class today."
- **drift §11** — `suggestion` field declared at class level now (`widget.py:89`). (There is no drift §9 in the concept doc — the numbering skips from §8 to §10; no action needed.)
- **drift §10** — `Alt+$` chord trigger: docstring promises it but no binding implements it (CC-10).

### Fix

In `composer-concept.md`, mark each item `CLOSED YYYY-MM-DD` with a one-line note:

```
drift §1: CLOSED 2026-05-02 — superseded by ASSIST reactive (SPEC-ASS).
drift §6: CLOSED 2026-05-02 — --rev-search class added in input/_history.py.
drift §10: REMOVED 2026-05-02 — Alt+$ chord trigger spec dropped; use $ prefix only.
           SkillPickerOverlay docstring updated to remove chord references.
drift §11: CLOSED 2026-05-02 — suggestion field declared at class level in widget.py:89.
```

For drift §10, also remove the `Alt+$` references from `SkillPickerOverlay` docstring + `border_title`.

For CC-12 (out-of-scope `context_menu.py`), add a one-line note to the "Audience/Scope" section of `composer-concept.md`: "ContextMenu is not part of the composer subsystem; do not include in composer audits."

### Tests (2)

- `test_composer_concept_doc_drift_items_closed`  — grep test confirming "CLOSED" annotations on §1, §6, §11; "REMOVED" on §10.
- `test_skill_picker_docstring_no_alt_dollar_chord`

---

## Implementation order

1. **ASS-1** first — introduces `AssistKind` reactive; everything else depends on it.
2. **ASS-2** — chevron/legend/placeholder readers wired to new reactive.
3. **ASS-3 + ASS-4 + ASS-5** — placeholder/legend correctness (BASH-mode regression risk).
4. **ASS-6 + ASS-7** — write-site discipline; closes H1, H2, CC-1.
5. **ASS-8 + ASS-9 + ASS-10 + ASS-11 + ASS-12** — per-overlay fixes, parallel.
6. **ASS-13** — single-line deletion.
7. **ASS-14** — doc closure last; lands with the final code patch.

---

## Test file layout

```python
# tests/tui/test_composer_assist_consolidation.py

class TestAssistReactive: ...           # 3   ASS-1
class TestComputeMode: ...              # 4   ASS-2
class TestPlaceholderPriority: ...      # 2   ASS-3
class TestPlaceholderOverlayBehavior: ...# 3  ASS-4
class TestLegendsLiterals: ...          # 2   ASS-5
class TestAutoDismiss: ...              # 3   ASS-6
class TestResolveAssist: ...            # 3   ASS-7
class TestMiddleClickPaste: ...         # 3   ASS-8
class TestPathSearchOrdering: ...       # 1   ASS-9
class TestSlashOnlyClass: ...           # 1   ASS-10
class TestPickerKeyDispatch: ...        # 2   ASS-11
class TestDispatchSelected: ...         # 3   ASS-12
class TestRevQueryReactive: ...         # 1   ASS-13
class TestDocDriftClosure: ...          # 2   ASS-14
# Total: 33
```

Tests use `Pilot`-mounted `HermesInput` (or a `_TestApp(App)` with HermesInput in compose) plus `caplog` for log assertions.

---

## Note on scope creep

CC-12 (context_menu.py is outside composer scope) is intentionally a **doc-only** fix in ASS-14 — no code change. Future composer audits will skip it per the updated scope statement.
