# TUI Spec 29 — Composer / Overlays IV: draft-stash symmetry, modal-mixin state, picker/inline parity

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/audit-v4-2026-05-14/composer_overlays.md` (CMO4-1..16)
**Severity:** HIGH (CMO4-1..4); MED (CMO4-5..12); LOW (CMO4-13..16)
**Test file:** `tests/tui/test_composer_overlays_iv.py`
**Estimated tests:** ~21 new test methods in `test_composer_overlays_iv.py` (+ 2 gate test methods in `test_invariants.py`)

---

## Summary

Three sub-themes survive the Spec 23 / CMO3 pass on `feat/textual-migration`:

- **Draft-stash symmetry (CMO4-1, CMO4-14).** CMO3-14 externalised the draft
  stash through `_stash_draft_before_inject` / restore for `ConfigOverlay`,
  but `SkillPickerOverlay._dispatch_selected` still writes `inp.value = …`
  directly, which fires `on_text_area_changed` and wipes `_draft_stash`
  before submit. `_AutocompleteMixin.action_accept_autocomplete` is the
  same bug class on a different surface (Tab-accept while browsing).
- **`ModalOverlayMixin` per-instance state (CMO4-4).** `_focus_caller: Widget
  | None = None` is class-scoped. Eleven `ModalOverlayMixin` subclasses
  share the class attribute until each writes its own. Latent today, hot
  the moment a fixture patches the class.
- **Picker-vs-inline filter parity (CMO4-3).** `_show_skill_completions`
  uses `startswith` case-sensitive; `SkillPickerOverlay._filtered_candidates`
  uses `lower()` substring. Same fragment shows different sets across the
  two surfaces. Plus re-entry hazards (CMO4-2/CMO4-7), idempotent-reuse
  stack ordering (CMO4-5), context-menu token discipline (CMO4-6/CMO4-13),
  and three doc/refactor LOWs (CMO4-15..16).

Land HIGHs first; CMO4-2 and CMO4-7 are tightly coupled and ship together.

---

## CMO4-1 [HIGH] `SkillPickerOverlay._dispatch_selected` loses live draft

### Problem

`hermes_cli/tui/overlays/skill_picker.py:317-334`:

```python
def _dispatch_selected(self) -> None:
    candidate = self._selected_candidate()
    if candidate is None:
        return
    self.dismiss_overlay()
    try:
        from hermes_cli.tui.input.widget import HermesInput as _HI
        inp = self.app.query_one(_HI)
        if inp.disabled:
            self.app._flash_hint("composer locked — skill not run")
            return
        inp.save_draft_stash()                 # L329
        inp.focus()
        inp.value = f"${candidate.name}"       # L331 — load_text fires on_text_area_changed
        inp.action_submit()                    # L332
    except Exception:
        _log.debug("SkillPickerOverlay._dispatch_selected failed", exc_info=True)
```

At `input/widget.py:735-738`, `on_text_area_changed` invalidates `_draft_stash`
when `text != _draft_stash` and `_history_idx == -1`. `inp.value = …` writes
the skill command, triggers the watcher, and wipes the stash. By the time
`action_submit()` runs, the user's pre-picker draft is gone. CMO3-14 fixed
the same flow in `ConfigOverlay._confirm_model` / `_inject_reasoning_command`
via `_stash_draft_before_inject` (`overlays/config.py:823-852`) but the
pattern was not applied to the skill picker.

### Why it bites

User types `live draft`, hits Alt+$, picks `$skill`, Enter — `live draft`
disappears from the composer when control returns. Same UX symptom as
CMO3-14, different overlay.

### Fix

Mirror the CMO3-14 pattern in `SkillPickerOverlay`. Two equivalent options:

**Option A (recommended) — externalised stash on the picker:**

1. Add `self._draft_before_dispatch: str | None = None` to
   `SkillPickerOverlay.__init__`.
2. Add helpers (parallel to `ConfigOverlay._stash_draft_before_inject` /
   restore):
   ```python
   def _stash_draft_before_dispatch(self, inp) -> None:
       text = getattr(inp, "text", "")
       self._draft_before_dispatch = text if text else None

   def _restore_draft_after_dispatch(self, inp) -> None:
       if self._draft_before_dispatch:
           inp.load_text(self._draft_before_dispatch)
       self._draft_before_dispatch = None
   ```
3. Rewrite `_dispatch_selected` body to:
   ```python
   self._stash_draft_before_dispatch(inp)
   inp.focus()
   inp.value = f"${candidate.name}"
   inp.action_submit()
   self._restore_draft_after_dispatch(inp)
   ```
   `action_submit` clears the composer; restore writes the draft back.

**Why the restore is safe post-submit:** `action_submit` clears the composer and resets `_draft_stash = None` (the in-widget stash). Our externalised `_draft_before_dispatch` is independent of `_draft_stash`. When `_restore_draft_after_dispatch` calls `inp.load_text(...)`, it triggers `on_text_area_changed` which checks `_draft_stash` (now None). Since `_draft_stash is None`, the stash-invalidation branch at `widget.py:735-738` does NOT fire (the guard requires `text != _draft_stash` AND `_draft_stash is not None`). The draft text is restored without side effects.

**Option B (smaller diff) — `_history_loading` flag around the write:**

Set `inp._history_loading = True` around the value write so
`on_text_area_changed` short-circuits at the `_history_loading` guard
(`input/widget.py:725-727`) before reaching the stash invalidation at L736.
Then `action_submit` consumes the stash via the normal path. This relies on
`action_submit` reading `_draft_stash` rather than re-entering the watcher.

Pick **Option A**. It mirrors the CMO3-14 pattern exactly (same accessors,
same call sites), is greppable for future audits, and decouples the fix from
`_history_loading` semantics. Drop `inp.save_draft_stash()` at L329 — it is
now redundant with the externalised stash.

### Tests (2)

- `test_skill_picker_dispatch_preserves_draft` — set `inp.text = "live draft"`,
  `_history_idx = -1`; mount picker; call `_dispatch_selected` with a
  candidate; assert `inp.text == "live draft"` after dispatch (post
  action_submit re-render).
- `test_skill_picker_dispatch_no_draft_clears` — `inp.text = ""`; dispatch;
  assert `self._draft_before_dispatch is None` post-dispatch and no exception.

---

## CMO4-2 [HIGH] `_resolve_assist` PICKER rollback re-enters via `update_suggestion()`

### Problem

`hermes_cli/tui/input/widget.py:401-418`:

```python
elif target is AssistKind.PICKER:
    self.suggestion = ""
    ...
    opened = self.app._open_skill_picker(...)
    if not opened:
        self._dismiss_skill_picker()
        self.assist = AssistKind.NONE          # L410 direct write
        self.suggestion = ""
        try:
            self.app.status_ghost_suggestion = False
        except Exception:
            _log.debug("...")
        self.update_suggestion()               # L417 — synchronous re-entry
        return
```

`update_suggestion` (in `_HistoryMixin`) calls `_apply_assist_for_tests`
which routes to `widget._resolve_assist(GHOST, suggestion)`. This is a
**synchronous re-entry into `_resolve_assist`** before the outer call has
returned. The inner call mutates `self.assist` and `self.suggestion`; the
outer call's `return` then skips the L422 single-write site, but the
internal state has already moved through NONE → GHOST mid-frame. `watch_assist`
fires twice; chevron/legend flicker.

### Why it bites

Visible chevron/legend flicker on the rollback path. Coupled with CMO4-7
(rollback duplicates NONE-target teardown). State machine becomes hard to
reason about when re-entry can write across outer-call invariants.

### Fix

Defer `update_suggestion()` to the next frame so the outer transaction
completes first:

```python
if not opened:
    self._dismiss_skill_picker()
    self.assist = AssistKind.NONE
    self.suggestion = ""
    try:
        self.app.status_ghost_suggestion = False
    except Exception:
        _log.debug("...")
    try:
        self.call_after_refresh(self.update_suggestion)
    except Exception:  # il-ex-1-route: app not yet mounted in test pilots
        _log.debug("PICKER rollback: call_after_refresh unavailable", exc_info=True)
    return
```

`call_after_refresh` is from Textual's `Widget` base class, available because HermesInput inherits from TextArea → Widget. It posts a callback to run after the current message-pump cycle. By then, the outer `_resolve_assist` has returned and the watcher fires for `NONE` exactly once.

### Tests (2)

- `test_picker_rollback_no_reentry` — patch `_open_skill_picker` to return
  `False`; set up history with a ghost match; spy on `_resolve_assist`;
  trigger picker; assert `_resolve_assist` is called exactly once
  synchronously (the rollback's deferred call lands on the next refresh).
- `test_picker_rollback_assist_lands_none` — same setup; after the
  rollback returns, assert `self.assist is AssistKind.NONE` and exactly one
  `watch_assist` fire with `new=NONE` in the current frame.

---

## CMO4-3 [HIGH] Inline `_show_skill_completions` and `SkillPickerOverlay._filtered_candidates` disagree on case

### Problem

`hermes_cli/tui/input/_autocomplete.py:159-161`:

```python
for c in self._skills
if c.enabled and c.name.startswith(fragment)
```

— case-sensitive prefix.

`hermes_cli/tui/overlays/skill_picker.py:180-187`:

```python
def _filtered_candidates(self) -> list:
    q = self._filter.lower()
    if not q:
        return list(self._candidates)
    return [
        c for c in self._candidates
        if q in c.name.lower() or q in c.description.lower()
    ]
```

— case-insensitive substring.

Same `$Test` fragment: inline shows nothing (`startswith` fails on case);
picker (opened via Alt+$ seeded with `Test`) shows `$test-thing`. Two
surfaces presenting the same dataset disagree on the match predicate.

### Why it bites

Reproducible inconsistency. Users learn the inline list is "broken" when in
fact the picker is using a different rule.

### Fix

Pick one casefold convention and apply to both. Match the existing
`_show_slash_completions` convention (case-sensitive prefix on `cmd[1:]`)
is **not** appropriate here because the picker already accepts substring
search — narrowing the picker would break a documented affordance. Widen
the inline filter instead:

`input/_autocomplete.py:159-161` — replace `c.name.startswith(fragment)` with
`c.name.lower().startswith(fragment.lower())`. Document that the picker
remains substring; the inline list remains prefix-only (so it stays short
in the dropdown), but both are case-insensitive.

### Tests (2)

- `test_inline_skill_filter_case_insensitive` — build `SkillCandidate(name=
  "test-skill", enabled=True)`; call `_show_skill_completions("Te")`; assert
  the candidate is in the resulting list. Test via unit test on an isolated
  `_AutocompleteMixin` instance with a mocked `self._skills` list; calling
  private methods directly is acceptable in unit tests for mixin behaviour.
- `test_picker_and_inline_agree_on_case` — same candidate; assert both
  `_show_skill_completions("Te")` and `SkillPickerOverlay(seed_filter="Te")
  ._filtered_candidates()` return non-empty lists containing `test-skill`.

---

## CMO4-4 [HIGH] `ModalOverlayMixin._focus_caller` is a class-scoped mutable

### Problem

`hermes_cli/tui/overlays/_modal_mixin.py:52`:

```python
class ModalOverlayMixin:
    ...
    _focus_caller: Widget | None = None
```

Class scope. Eleven `ModalOverlayMixin` subclasses
(`SkillPickerOverlay`, `ConfigOverlay`, `ReferenceModal`, `SessionOverlay`,
`ToolPanelHelpOverlay`, `InterruptOverlay`, `ContextMenu`, `MinSizeBackdrop`,
`ToolsScreen`, `KeymapOverlay`, `HistorySearchOverlay`) share the class
attribute until each instance writes via `_capture_focus_caller`. A test
fixture that patches `ModalOverlayMixin._focus_caller = sentinel` (or any
subclass's class-scoped `_focus_caller = X`) leaks to every other
subclass. The MEMORY entries `feedback_module_split_mutable_globals` and
`feedback_widget_property_leakage` document the canonical bug class.

### Why it bites

Latent today (no code writes the class attribute). Becomes a footgun the
moment a regression test patches `_focus_caller` at the class level to
verify the mixin's behaviour.

### Fix

Initialise `_focus_caller` in `__init__`:

```python
class ModalOverlayMixin:
    BINDINGS = [...]
    _push_modal_on_mount: bool = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._focus_caller: Widget | None = None
```

Drop the class-level annotation at L52. `super().__init__(*args, **kwargs)`
chains into `Widget.__init__` / `Screen.__init__` for downstream subclasses.

**MRO verification for ToolsScreen:** `ToolsScreen.__init__` currently calls `super().__init__()` (no args). Under the new MRO (ToolsScreen → ModalOverlayMixin → Screen), `ModalOverlayMixin.__init__(*args=(), **kwargs={})` calls `super().__init__()` with no positional args — matching Screen's `__init__(self, name=None, id=None, classes=None)` signature. This is safe. For any other subclass, the `*args, **kwargs` passthrough is also safe because those subclasses must already be calling `super().__init__()` correctly in their own `__init__`.

### Tests (2)

- `test_modal_mixin_focus_caller_per_instance` — patch
  `ModalOverlayMixin._focus_caller` to `sentinel`; instantiate two
  subclasses (`SkillPickerOverlay`, `ConfigOverlay`); assert each has
  `instance._focus_caller is None` (in `__dict__`), not the sentinel.
- `test_modal_mixin_focus_caller_not_class_attr` — `assert
  "_focus_caller" not in ModalOverlayMixin.__dict__`.

---

## CMO4-5 [MED] `_open_skill_picker` idempotent-reuse skips top-of-stack guard

### Problem

`hermes_cli/tui/app.py:772-787`. The CMO3-1 loop iterates `_modal_stack`
reversed, skips `_NON_BLOCKING`, and `break`s on `SkillPickerOverlay`.
Correct when the picker is topmost. **However**, if the stack is
`[ConfigOverlay, SkillPickerOverlay]`, the reversed iteration sees the
picker first, breaks, falls through to `set_filter`, and reuses the mount.
Esc on the picker then dismisses it; focus restores to ConfigOverlay's
predecessor (the HermesInput from before config opened) instead of
ConfigOverlay.

### Why it bites

Mostly theoretical (no flow currently puts the picker on top of
ConfigOverlay). Becomes real the moment Alt+$ is allowed while config is
open.

### Fix

Tighten the guard: when the loop sees a `SkillPickerOverlay` at the top,
verify nothing focus-capturing sits *below* it. Walk further in the
reversed iteration; if a non-`_NON_BLOCKING` entry exists below the picker
and is not also a `SkillPickerOverlay`, refuse to reuse.

```python
for i, entry in enumerate(reversed(self._modal_stack)):
    if isinstance(entry, _NON_BLOCKING):
        continue
    if isinstance(entry, SkillPickerOverlay):
        # ensure no focus-capturing modal sits below
        # When reversed iteration is at position i from the top,
        # _modal_stack[: -1 - i] gives all entries BELOW that position.
        # At i=0 (top entry): [:-1] = all but top = entries below.
        # At i=1 (second from top): [:-2] = entries below the second.
        for below in self._modal_stack[: -1 - i]:
            if isinstance(below, _NON_BLOCKING):
                continue
            if not isinstance(below, SkillPickerOverlay):
                logger.debug(
                    "_open_skill_picker: blocked — focus-capturing modal below picker"
                )
                return False
        break
    logger.debug(
        "_open_skill_picker: blocked — focus-capturing modal at top: %r", entry
    )
    return False
```

### Tests (1)

- `test_open_skill_picker_blocked_when_other_modal_below` — push
  ConfigOverlay then SkillPickerOverlay onto `_modal_stack`; call
  `_open_skill_picker(seed_filter="")`; assert returns `False`.

---

## CMO4-6 [MED] `ContextMenu.show` two-invariant fragility (`--modal` class + `_show_token`)

### Problem

`hermes_cli/tui/context_menu.py:208-298`. CMO3-4 added the
`if "--modal" not in self.classes: return` guard at L288 (the file now
reads L288 after the prior edits). The `_show_token` invariant (L264, L284)
runs in parallel. Today both invariants agree; a future refactor that
removes one without the other would reintroduce the CMO3-4 race.

### Why it bites

Defensive — the code is correct today. The layering of two parallel
invariants is a maintenance hazard.

### Fix

Consolidate on `_show_token`. After every await, check token only; remove
the `--modal` class check at L288. The `--modal` class is a CSS concern
(applies the modal layer), not a flow-control gate. The `--modal` class is
added in `ModalOverlayMixin.on_mount` (not in `show()`), so removing it
from the flow-control guard in `show()` does not affect CSS application —
the class will still be present when the menu is painted.

```python
# After the second mount-await:
if self._show_token != my_token:
    return
# (drop the --modal class check; the token is the canonical guard.)
```

### Tests (1)

- `test_context_menu_show_dismiss_race_token_only` — patch `mount` to await
  on a release event; fire `show()`; fire `dismiss_overlay()` from another
  task (simulating `on_blur`); release the mount; assert menu hidden,
  `_modal_stack` empty, `_show_token` bumped past `my_token`.

---

## CMO4-7 [MED] `_resolve_assist` PICKER→NONE rollback duplicates the NONE-target teardown

### Problem

Same call site as CMO4-2 (`input/widget.py:401-418`). The rollback branch
manually clears suggestion + writes `self.assist = NONE` + clears
`status_ghost_suggestion` + returns. The "normal" NONE-target branch at
L366-372 does the same teardown and then falls through to the L422 single
write site, firing `watch_assist` exactly once. The rollback duplicates the
teardown and emits its own write; coupled with CMO4-2's re-entry it
produces a NONE→GHOST→NONE sequence on the watcher.

### Why it bites

Visible chevron/legend flicker. Coupled to CMO4-2; without the CMO4-2 fix
this finding is half-mitigated. Together they restore single-write
discipline.

### Fix

Extract a `_resolve_assist_to_none()` helper and call it from both branches:

```python
def _resolve_assist_to_none(self) -> None:
    self.suggestion = ""
    try:
        self.app.status_ghost_suggestion = False
    except Exception:  # il-ex-1-route: app pre-mount
        _log.debug("status_ghost_suggestion propagation failed", exc_info=True)
    self.assist = AssistKind.NONE
```

In the rollback branch:

```python
if not opened:
    self._dismiss_skill_picker()
    self._resolve_assist_to_none()
    try:
        self.call_after_refresh(self.update_suggestion)
    except Exception:  # il-ex-1-route: see CMO4-2
        _log.debug("...", exc_info=True)
    return
```

The L366-372 NONE branch is left intact (already passes through the L422
single-write site). The helper consolidates the rollback's three-line
duplication into one call.

**Single-write-site note:** The helper `_resolve_assist_to_none()` writes `self.assist = AssistKind.NONE` directly — it is a second write site for the NONE transition. This is intentional: the L422 site handles the normal NONE-target branch; the rollback path calls the helper instead, avoiding double-fire. The two sites are mutually exclusive: normal path reaches L422 via fall-through; rollback returns before L422.

### Tests (1)

- `test_picker_rollback_single_watcher_fire` — patch `_open_skill_picker`
  → False; spy on `watch_assist`; trigger rollback; assert `watch_assist`
  is called exactly once in the current frame with `new=NONE`.

---

## CMO4-8 [MED] `_save_to_history` resets `_history_idx` AFTER `_history.append`

### Problem

`hermes_cli/tui/input/_history.py:93-122`:

```python
self._history.append(text)        # L107
self._history_idx = -1            # L108
payload = _serialize_history_entries(self._history)
...
os.replace(tmp_path, _HISTORY_FILE)
```

CMO3-11 moved the `_history_idx = -1` reset out of `action_submit` into
`_save_to_history` (L108). The reset happens **after** the in-memory
append on L107. A held Up-arrow keystroke arriving between L107 and L108
reads `_history_idx` at its pre-append value (e.g. 5); `action_history_prev`
decrements to 4 and loads `_history[4]` — which is now offset by one
relative to the user's mental model (the just-appended entry pushed the
indices).

### Why it bites

Narrower window than CMO3-11 (the disk-write race is gone) but still
present. Held Up after Enter shows an off-by-one entry.

### Fix

Swap the two lines: reset `_history_idx = -1` **before** the append.

```python
self._history_idx = -1            # CMO4-8: reset before append so any
                                  # interleaved reader sees consistent state
self._history.append(text)
payload = _serialize_history_entries(self._history)
...
```

The disk-write window after this point is irrelevant — the reset and the
append are now atomic from any reader's perspective (Python list ops and
attribute writes do not yield to the message pump within a single
function frame; cross-thread access is the only concern and that is
already covered by `_history_loading`).

### Tests (1)

- `test_save_to_history_idx_reset_before_append` — patch `_history.append`
  to call `action_history_prev` mid-call (between the `_history_idx = -1`
  write and the actual append); assert that after `_save_to_history`
  returns, `_history_idx == -1` and `_history` contains the new entry as
  its last element.

---

## CMO4-9 [MED] `_is_known_slash_command` permissive when subs is empty list

### Problem

`hermes_cli/tui/services/keys.py:22-43`:

```python
subs = getattr(inp, "_slash_subcommands", {}).get(cmd, [])
if subs and len(parts) > 1:
    first_sub = parts[1].lower()
    if first_sub not in subs:
        return False, f"Unknown subcommand: {first_sub}"
return True, None
```

`subs` defaults to `[]` when `cmd` is not in the registry — interpreted as
"free-form args allowed". But if the registry **explicitly** maps
`"/foo": []`, the same falsy result lets `/foo bar` pass validation. The
validator can't distinguish "no entry" from "entry with no subs".

### Why it bites

Commands that should reject args silently accept them. Downstream
handlers must filter, defeating the validator's purpose.

### Fix

Use a sentinel for "not registered". Define `_NOT_REGISTERED = object()` as a **module-level singleton** at the top of `services/keys.py`, before the function definitions. Module-level ensures a single identity throughout the process lifetime, making the `is` check reliable.

```python
_NOT_REGISTERED = object()

def _is_known_slash_command(text, inp):
    parts = text.split()
    if not parts:
        return False, None
    cmd = parts[0].lower()
    known = getattr(inp, "_slash_commands", [])
    if cmd not in known:
        return False, f"Unknown command: {cmd}"
    subs = getattr(inp, "_slash_subcommands", {}).get(cmd, _NOT_REGISTERED)
    if subs is _NOT_REGISTERED:
        # No subcommand registry entry — free-form args allowed.
        return True, None
    if len(parts) > 1:
        first_sub = parts[1].lower()
        if first_sub not in subs:
            return False, f"Unknown subcommand: {first_sub}"
    return True, None
```

### Tests (1)

- `test_known_slash_command_empty_subs_rejects_args` — set
  `inp._slash_commands = ["/foo"]`, `inp._slash_subcommands = {"/foo": []}`;
  assert `_is_known_slash_command("/foo bar", inp)` returns
  `(False, "Unknown subcommand: bar")`.

---

## CMO4-10 [MED] `_AutoDismissBubble` posts after a focus-capturing modal opens

### Problem

`hermes_cli/tui/completion_overlay.py:197-202`:

```python
def on_virtual_completion_list_auto_dismiss(self, _message):
    self._clear_highlighted_candidate()
    self.post_message(CompletionOverlay._AutoDismissBubble())
```

`VirtualCompletionList._fire_auto_dismiss` posts the message; the timer is
cancelled via `_hide_completion_overlay` on the HermesInput, which queries
the list and calls `_cancel_auto_close`. If the list query raises
`NoMatches` mid-teardown, the cancel is skipped and the bubble propagates
to `widget.py:917 on_completion_overlay__auto_dismiss_bubble`, which calls
`self._resolve_assist(AssistKind.NONE)` — collapsing assist state while a
focus-capturing modal is on the stack.

### Why it bites

Edge case but possible. The handler runs `_resolve_assist(NONE)` while a
modal is up, which fights the modal's focus discipline.

### Fix

Guard the consumer (`widget.py:917`) — it is the single chokepoint and
already exists, so the diff is small:

```python
def on_completion_overlay__auto_dismiss_bubble(self, ev):
    try:
        if self.app.has_focus_capturing_modal():
            ev.stop()
            return
    except Exception:  # il-ex-1-route: app pre-mount; fall through to normal handling
        _log.debug("has_focus_capturing_modal probe failed", exc_info=True)
    self._resolve_assist(AssistKind.NONE)
    try:
        ev.stop()
    except AttributeError:  # il-ex-1-exempt: CMO3-9
        _log.debug("auto-dismiss bubble has no stop()")
```

### Tests (1)

- `test_auto_dismiss_bubble_noop_under_modal` — push an
  `InterruptOverlay` onto `_modal_stack`; fire the
  `_AutoDismissBubble` directly via `inp.on_completion_overlay__auto_dismiss_bubble`;
  assert `_resolve_assist` is NOT called.

---

## CMO4-11 [MED] `InterruptOverlay._activate` pushes modal AFTER render

### Problem

`hermes_cli/tui/overlays/interrupt.py:393-422`. Order:

```python
self.add_class("--visible")              # L393
self.display = True
... # urgency class
if self.is_mounted: ...                   # L400 — border titles
self.current_kind = payload.kind          # L412
self._render_current()                    # L413
self._capture_focus_caller()              # L417
try:
    self.app.push_modal(self)             # L419
except Exception: ...
```

If `_render_current` raises (e.g. variant-specific renderer fails on
malformed payload), `--visible` is set and `display=True` but
`push_modal(self)` never runs. Esc routed via `dismiss_top_modal` finds
the overlay absent from `_modal_stack` and doesn't dispatch.

### Why it bites

Rendering failure leaves a visible overlay that Esc cannot dismiss.
Mitigated by per-variant try/except in some renderers but not all
(`_render_clarify`, `_render_undo` lack outer try).

### Fix

Push first, render second. Wrap `_render_current` in try/except that
tears down on failure:

```python
self.current_kind = payload.kind
self._capture_focus_caller()
try:
    self.app.push_modal(self)
except Exception:  # il-ex-1-route: app pre-mount or no push_modal
    _log.debug("InterruptOverlay._activate: push_modal failed", exc_info=True)
try:
    self._render_current()
except Exception:
    _log.exception("InterruptOverlay._activate: render failed; tearing down")
    self.dismiss_overlay()
    return
```

`dismiss_overlay` pops the modal stack symmetrically.

### Tests (1)

- `test_interrupt_overlay_render_fail_pops_stack` — patch
  `_render_clarify` to raise; call `_activate(clarify_payload)`; assert
  the overlay is not in `_modal_stack` after the call AND Esc dispatch
  is a no-op (no exception).

---

## CMO4-12 [MED] `watch_items` highlight match collapses on `SlashCandidate`

### Problem

`hermes_cli/tui/completion_list.py:354-360`:

```python
if old and new and 0 <= self.highlighted < len(old):
    prev = old[self.highlighted]
    for i, c in enumerate(new):
        if c.display == prev.display and getattr(c, "insert_text", "") == getattr(prev, "insert_text", ""):
            self.highlighted = i
            break
```

`SlashCandidate` has no `insert_text` attribute. Both `getattr` calls
return `""`; the match collapses to `c.display == prev.display`. Aliases
with identical display strings collide.

### Why it bites

When two slash aliases share a `display` (e.g. `/foo` and a `/foo` alias
to a different command), the highlight preserves the first match in the
new list — which may be the wrong alias.

### Fix

Match on a type-specific tuple key. Define `_highlight_key` as a **module-level helper** in `completion_list.py`, not inside `watch_items`.

```python
def _highlight_key(c):
    return (
        type(c).__name__,
        c.display,
        getattr(c, "command", None),
        getattr(c, "insert_text", None),
    )

if old and new and 0 <= self.highlighted < len(old):
    prev_key = _highlight_key(old[self.highlighted])
    for i, c in enumerate(new):
        if _highlight_key(c) == prev_key:
            self.highlighted = i
            break
    else:
        self.highlighted = 0 if new else -1
```

`SlashCandidate` differentiates on `command`; `PathCandidate` on
`insert_text`. Either being `None` for the other class doesn't collide
because the type name is also in the tuple.

### Tests (1)

- `test_watch_items_preserves_slash_alias_highlight` — build two
  `SlashCandidate`s with `display="X"` but different `command` values
  (`/x1`, `/x2`); push them into the list in order `[x1, x2]`; set
  `highlighted = 1` (`x2`); push a new batch in reversed order
  `[x2, x1]`; assert `highlighted` points to the `x2` item.

---

## CMO4-13 [LOW] `ContextMenu.dismiss()` alias is a quiet maintenance hazard

### Problem

`hermes_cli/tui/context_menu.py:342-344`:

```python
def dismiss(self) -> None:
    """Hide the context menu (idempotent). Delegates to dismiss_overlay."""
    self.dismiss_overlay()
```

`_ContextItem.on_click` and `on_blur` both call `dismiss()` (L91 and L348
respectively). `dismiss_overlay` bumps `_show_token` — correct, but any
future caller that does not realise `dismiss()` invalidates pending
shows could surprise themselves.

### Why it bites

Maintenance hazard only. Today the behaviour is right.

### Fix

Two options:

1. Delete `dismiss()` and update the two callers (`_ContextItem.on_click`
   at L91, `on_blur` at L348) to call `dismiss_overlay()` directly.
2. Keep the alias and add a docstring note: "Delegates to
   `dismiss_overlay()` which bumps `_show_token` and invalidates any
   in-flight `show()` coroutine."

Pick option 1 — fewer indirections, no behaviour change. The single-method
exit point is also easier to grep for during the next audit.

### Tests (1)

- AST gate addition: `test_context_menu_no_dismiss_alias` — parse
  `context_menu.py`; assert `ContextMenu` class has no `FunctionDef` named
  `dismiss` (only `dismiss_overlay`). Add to
  `tests/tui/test_composer_overlays_iv.py` (not `test_invariants.py` — this
  check is scoped to `context_menu.py` only, not a global invariant).

---

## CMO4-14 [LOW] `action_accept_autocomplete` nukes `_draft_stash`

### Problem

`hermes_cli/tui/input/_autocomplete.py:264-266`:

```python
self.value = new_value
self.cursor_position = new_cursor
self._resolve_assist(AssistKind.NONE)
```

`self.value = new_value` calls `load_text(new_value)` (widget.py:454-456),
which fires `on_text_area_changed`. At widget.py:735-738, if `text !=
_draft_stash` and `_history_idx == -1`, the stash is invalidated. Accepting
a completion always mutates text, so accepting a completion while a stash
exists wipes it.

### Why it bites

Subtle but reproducible: press Up (saves draft), Tab to accept a
completion that fuzzy-ranks against the history entry, expect the live
draft on subsequent Down — it's gone.

### Fix

Wrap the value write in the `_history_loading` flag so
`on_text_area_changed` bails at the top:

```python
prev_loading = self._history_loading  # type: ignore[attr-defined]
self._history_loading = True          # type: ignore[attr-defined]
try:
    self.value = new_value
    self.cursor_position = new_cursor
finally:
    self._history_loading = prev_loading  # type: ignore[attr-defined]
self._resolve_assist(AssistKind.NONE)
```

The flag short-circuits the watcher's history-index reset (L725-727) and
by extension the stash-invalidation block (L735-738).

**Attribute availability:** `_history_loading` is set in `HermesInput.__init__` (widget.py:169). `_AutocompleteMixin` is always used as a mixin into `HermesInput`; the `# type: ignore[attr-defined]` suppressions are correct. A standalone `_AutocompleteMixin` instance would lack this attribute; enforce via the `# type: ignore` and document that the mixin requires `HermesInput` as host.

### Tests (1)

- `test_accept_autocomplete_preserves_draft_stash` — set `_draft_stash =
  "live"`, `_history_idx = 0`; trigger
  `action_accept_autocomplete` against a `SlashCandidate`; assert
  `_draft_stash == "live"` post-accept.

---

## CMO4-15 [LOW] `TooltipMixin._ensure_tooltip_state` survives subclass `on_mouse_enter` override

### Problem

`hermes_cli/tui/tooltip.py:49-58`. HYG3 fixed the shared-class-attr issue
via lazy `self.__dict__` init in `_ensure_tooltip_state`. But the mixin
has no `__init__`; if a subclass overrides `on_mouse_enter` without
calling super and skips `_ensure_tooltip_state`, the first `_show_tooltip`
runs with no instance state. Today every subclass either chains super or
calls `_ensure_tooltip_state` directly; future subclasses might not.

### Why it bites

Future-subclass hazard. The lazy init is a documentation contract; a
real `__init__` would be a structural contract.

### Fix

Add `__init__`:

```python
class TooltipMixin:
    _tooltip_text: str = ""
    _TOOLTIP_DELAY: float = 0.5

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._tooltip_timer: Any = None
        self._tooltip_widget: "Tooltip | None" = None
```

Keep `_ensure_tooltip_state` as-is for backward compat with any subclass
that constructs without chaining super. Make it a one-line no-op after
the `__init__` path covers the common case:

```python
def _ensure_tooltip_state(self) -> None:
    if "_tooltip_timer" not in self.__dict__:
        self._tooltip_timer = None
    if "_tooltip_widget" not in self.__dict__:
        self._tooltip_widget = None
```

Note: the `_ensure_tooltip_state` body is unchanged from the current implementation — the docstring update (noting that `__init__` now covers the normal case) is the only modification. `_ensure_tooltip_state` remains as defence in depth for subclasses that do not chain `super().__init__()`.

### Tests (1)

- `test_tooltip_mixin_init_sets_instance_state` — instantiate a
  `TooltipMixin`-using widget without calling any hover handler; assert
  `instance.__dict__["_tooltip_timer"] is None` and
  `instance.__dict__["_tooltip_widget"] is None`.

---

## CMO4-16 [LOW] `composer-concept.md` misses CMO3-10 (`_path_overlay_pending` cleared on OVERLAY target)

### Problem

`hermes_cli/tui/input/widget.py:388-392`. CMO3-10 added the
`_path_overlay_pending = False` reset inside the OVERLAY branch of
`_resolve_assist`. `docs/composer-concept.md §17` (per the v1.1 entry on
2026-05-12) does not document this — the doc still says the pending flag
is cleared only via `_hide_completion_overlay`.

### Why it bites

Doc drift. Future audits re-investigating why the flag clears in two
places lose CMO3-10's context.

### Fix

Append one sentence to `composer-concept.md §17` (or wherever
`_path_overlay_pending` is described):

> Promotion to `AssistKind.OVERLAY` also clears `_path_overlay_pending`
> (CMO3-10); a slash/skill overlay supersedes any pending path promotion.
> Path-search batches in flight are dropped via the same `_path_search_token`
> bump that runs on completion-overlay hide.

Add a v1.2 entry to the concept doc's version log noting CMO4-16 closes
the drift.

### Tests

None. Documentation-only.

---

## § Invariant gate ILPICKER-1

**Purpose:** Every overlay subclass of `ModalOverlayMixin` that injects
text into the composer must externalise the draft via
`_stash_draft_before_inject` (or equivalent prefix) before assigning to
`inp.value` / `inp.text`, and restore on dismiss.

**Location:** `tests/tui/test_invariants.py` (new `TestILPICKER1Gate`).

**Algorithm:**

1. Walk `hermes_cli/tui/overlays/` and `hermes_cli/tui/` for files
   defining a class that inherits from `ModalOverlayMixin`.
2. For each class, AST-scan its method bodies for `Assign` nodes where
   the target is `Attribute(value=Name("inp" | "input_widget" | ...), attr in {"value", "text"})`
   or `Call(func=Attribute(attr="load_text"))` on the composer reference.
3. If the assignment is inside an `_inject_*`, `_dispatch_*`, or
   `_confirm_*` method, require that the surrounding method body
   contains a prior call to a `_stash_draft_before_*` helper, OR carry a
   `# il-picker-1-exempt: <reason>` tag on the line.
4. Assert zero unflagged violations.
5. For each method that has a stash call, also verify a matching
   `_restore_draft_after_*` or `_restore_draft_*` call exists in the same
   method body (not necessarily adjacent). Missing restore is flagged as a
   WARNING (not ERROR) since some flows legitimately stash without restore
   (e.g., when submit consumes the draft).

**Approved owners (must be present on impl):**

- `ConfigOverlay._stash_draft_before_inject` / `_restore_draft_after_inject` (existing, CMO3-14).
- `SkillPickerOverlay._stash_draft_before_dispatch` / `_restore_draft_after_dispatch` (new, CMO4-1).

**Exemptions:** `# il-picker-1-exempt: <reason>` tag on the assignment
line. Required for any future picker that intentionally clears the
composer without preservation.

### Tests (1)

- `test_ilpicker1_walks_overlay_subclasses` — fixture with three synthetic
  overlay snippets: one matches the canonical stash/restore pattern, one
  is bare (no stash), one carries the exempt tag. Assert only the bare
  one is flagged.

---

## § Invariant gate ILMODAL-1

**Purpose:** No `ModalOverlayMixin` subclass (including
`ModalOverlayMixin` itself, excluding the dedicated `__init__` site) may
declare class-level mutable attributes — specifically `Widget` references,
`dict`, `list`, `set`. `Optional[Widget]` defaults to `None` were the
CMO4-4 footgun; `None` defaults are allowed only when the class also
declares `__init__` that assigns the same name on `self`.

**Location:** `tests/tui/test_invariants.py` (new `TestILMODAL1Gate`).

**Algorithm:**

1. Walk `hermes_cli/tui/` for classes whose bases include
   `ModalOverlayMixin` (resolve via AST `ClassDef.bases` matching `Name`
   nodes named `ModalOverlayMixin`).
2. For each class body, collect `Assign` / `AnnAssign` nodes at class
   scope (not inside `FunctionDef`).
3. Flag any of:
   - `Assign` with value `Dict`, `List`, `Set`, or `Call` to one of these
     types — these are mutable defaults.
   - `AnnAssign` with annotation containing `Widget`, `Optional[Widget]`,
     `Widget | None`, or any of the four mutable types, AND a value
     present.
4. For flagged attributes, verify the same class (or `ModalOverlayMixin`)
   has an `__init__` that contains an `Assign` to `self.<attr>`. If yes,
   allow with a note; if no, fail.
5. `_focus_caller` is the canonical case — the fix in CMO4-4 moves it to
   `__init__`. Adding a new class-level `Widget | None = None` without a
   matching `__init__` assignment fails the gate. The gate runs on every CI
   invocation and will catch any future regression that re-introduces a
   class-level `Widget | None = None` default — including if CMO4-4's fix is
   reverted. It is not limited to new code.

**Exemptions:** `# il-modal-1-exempt: <reason>` on the offending line.
Required only for documented configuration knobs (e.g.
`_push_modal_on_mount: bool = True` is an immutable `bool` and not
flagged; no exempt needed).

### Tests (1)

- `test_ilmodal1_flags_class_level_widget_default` — fixture with two
  synthetic `ModalOverlayMixin` subclasses: one declares `_x: Widget |
  None = None` at class scope with no `__init__`; the other declares the
  same with an `__init__` that writes `self._x = None`. Assert only the
  first is flagged.

---

## § Convergence criteria

1. All 16 CMO4 findings closed; production code and docs match the
   prescribed fixes line-for-line.
2. New gates `ILPICKER-1` and `ILMODAL-1` land in
   `tests/tui/test_invariants.py` and pass on `feat/textual-migration`.
3. Targeted test file `tests/tui/test_composer_overlays_iv.py` runs
   green with no skipped tests.
4. Manual smoke run — three steps, all observed:
   - Type `live draft` in composer, hit Alt+$, pick `$any-skill`, Enter;
     after the skill submits, the composer reflows back to `live draft`.
   - Type `$Cap` (capital C) in composer; inline completion list shows
     the same set of candidates as opening the picker via Alt+$ seeded
     with `Cap`.
   - With `ConfigOverlay` open, attempt `Alt+$` — picker refuses to
     mount (logged "blocked — focus-capturing modal at top").
5. `git grep "_focus_caller: Widget | None = None"` returns zero matches
   outside `__init__` bodies and `# il-modal-1-exempt`-tagged sites.

---

## § Test plan summary

| Section | New tests | Notes |
|---|---|---|
| CMO4-1 | 2 | Picker draft preserve + empty-draft no-op |
| CMO4-2 | 2 | Re-entry suppression + single watcher fire |
| CMO4-3 | 2 | Case-insensitive inline + picker parity |
| CMO4-4 | 2 | Per-instance state + class-attr absent |
| CMO4-5 | 1 | Picker blocked when modal below |
| CMO4-6 | 1 | Token-only race guard |
| CMO4-7 | 1 | Single watcher fire on rollback |
| CMO4-8 | 1 | idx reset before append |
| CMO4-9 | 1 | Empty subs list rejects args |
| CMO4-10 | 1 | Bubble suppressed under modal |
| CMO4-11 | 1 | Render-fail pops stack |
| CMO4-12 | 1 | Slash alias highlight preservation |
| CMO4-13 | 1 | Dismiss alias removed (AST) |
| CMO4-14 | 1 | Accept-completion preserves stash |
| CMO4-15 | 1 | TooltipMixin __init__ instance state |
| CMO4-16 | 0 | Doc-only |
| ILPICKER-1 | 1 | Synthetic three-class fixture |
| ILMODAL-1 | 1 | Synthetic two-class fixture |
| **Total** | **~21** | + 2 gate test methods in `test_invariants.py` |

Implementation order: HIGHs (CMO4-1, CMO4-4, CMO4-2 + CMO4-7 together,
CMO4-3); then gates (`ILPICKER-1`, `ILMODAL-1`) so producer-side cleanup
gets gate signal; then MEDs in audit order; then LOWs.
