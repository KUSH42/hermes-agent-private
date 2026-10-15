# v5 Composer/overlays audit — survivors after Spec 29 (CMO4) + MODANIM/CMPDRIFT

**Counts:** HIGH=4, MED=8, LOW=4

Baseline: v4 (CMO4-1..16) implemented in commit `c396c8807`; MODANIM/LIF3/CMPDRIFT
follow-on in `20d64ea6b` + `767ee700c`; super()-chain guards landed in HEAD
`28028b57b` on 2026-05-15. Reviewed `hermes_cli/tui/input/*`, `overlays/*`,
`completion_*.py`, `context_menu.py`, `min_size_overlay.py`, `tooltip.py`,
`services/keys.py` (slash validator), `app.py` arbiter slice,
`widgets/anim_config_panel.py`.

---

## Findings

### CMO5-1 [HIGH] `AnimConfigPanel.show()` / `AnimGalleryOverlay.show()` push the modal AFTER focus is grabbed, AND there is no `_capture_focus_caller` — Esc-to-restore breaks
**Problem:** `widgets/anim_config_panel.py:210-219` (`AnimConfigPanel.show`) does
`self.add_class("--visible")` → `self.focus()` → `self.app.push_modal(self)` — focus
is stolen *before* push, and `_capture_focus_caller()` is **never called**. The
mixin's `_focus_caller` stays `None` (per-instance default from CMO4-4 init), so
on dismiss `_restore_focus_to()` falls through to the HermesInput fallback. That
masks the bug for the common case, but if the panel was opened from a non-input
context (banner button, ToolPanel chord, completion overlay), the original caller
is lost — focus always lands on HermesInput regardless of trigger.
Same pattern in `AnimGalleryOverlay.show()` at lines 710-720. Also `action_dismiss`
(L352-362, L782-792) calls `pop_modal` then `remove_class("--visible")` then
manually focuses HermesInput, completely bypassing the mixin's `_restore_focus_to`
chain. Both overlays escape the CMO4-4 / MOD-R5 focus discipline.
**Why it bites:** Focus-restore inconsistency across overlay surfaces. Pressing
Esc on AnimConfigPanel always returns to HermesInput even if the user was in
ToolPanel. Worse: no symmetry with the rest of the codebase — every other
permanent overlay uses `_capture_focus_caller()` + `_restore_focus_to()`.
**Fix sketch:** In `show()`: call `self._capture_focus_caller()` BEFORE
`self.focus()` and BEFORE `push_modal`. In `action_dismiss()`: replace the
manual HermesInput focus with `target = self._restore_focus_to()` /
`target.focus()` (matching `ConfigOverlay.dismiss_overlay` at config.py:239-254).
Also: both overlays override `action_dismiss` but inherit `action_dismiss_modal`
from `ModalOverlayMixin` — Esc routes to `action_dismiss_modal` → `dismiss_overlay`
(default `remove()`). Since these are permanent (`_push_modal_on_mount=False`),
the inherited `dismiss_overlay()` would `self.remove()` — fatal. They must
override `dismiss_overlay` too.
**Test sketch:** Mount AnimConfigPanel, push something else first (so it captures
that as focus_caller). Show → Esc → assert focus restored to the captured caller,
not HermesInput. Also assert `action_dismiss_modal` (Esc binding from mixin) does
not call `self.remove()`.

---

### CMO5-2 [HIGH] AnimConfigPanel / AnimGalleryOverlay never stash the live draft — opening either while a draft is in flight loses focus return semantics, and any later `inp.value =` from these panels would wipe text without restore
**Problem:** `widgets/anim_config_panel.py:483-538` (`_push_to_overlay`) and the
gallery's preview/select paths don't currently mutate `inp.value`, so CMO3-14 /
CMO4-1 stash bypass works by accident. **But** `action_dismiss` at L352-362
falls through to focus HermesInput while leaving `assist` (PICKER/GHOST/OVERLAY)
state intact on the input. There is no `_resolve_assist(NONE)` call on the way
out — if the user typed `$ski`, pressed the AnimConfigPanel hotkey
(`ctrl+shift+a`), the picker rolled back to NONE via `push_modal` collapse hook
(app.py:684-692), then dismissed the panel — the input now has `$ski` text but
`assist=NONE` and no ghost. Acceptable. **However,** if the user opens the
gallery from the AnimConfigPanel via `action_open_config` (L824-829), the
gallery removes the `--visible` class on the panel but **does not pop the
modal stack entry for the panel** — panel was push_modal'd in show() but the
chain `AnimGalleryOverlay.action_open_config → AnimConfigPanel.remove_class`
never calls `pop_modal(panel)`. Stack now has both panel and gallery; popping
the gallery restores focus to its caller (which may be HermesInput), leaving the
panel stack entry orphaned. Subsequent `has_focus_capturing_modal()` returns
True forever.
**Why it bites:** Reproducible orphan modal stack entry. After one Config →
Gallery cycle, the arbiter is permanently in "modal active" state until app
restart.
**Fix sketch:** In `AnimGalleryOverlay.action_open_config` call
`self.app.pop_modal(panel)` before showing the gallery. Or: have the panel call
`self.action_dismiss()` (which pops itself) then mount the gallery.
**Test sketch:** Open AnimConfigPanel, press `s` (action_open_config). Dismiss
the gallery. Assert `app._modal_stack == []`, not `[panel]`.

---

### CMO5-3 [HIGH] `_is_known_slash_command` lower-cases `cmd` / `first_sub` but compares against possibly-mixed-case registry → false rejection when registries hold any case other than lowercase
**Problem:** `services/keys.py:38-50`. `cmd = parts[0].lower()` then
`if cmd not in known` (line 40). `first_sub = parts[1].lower()` then
`if first_sub not in subs` (line 48). If `inp._slash_commands` was populated with
e.g. `/Help` (capital H — happens with auto-generated entries from plugin
manifests) then typing `/Help` becomes `/help`, "/help" not in `["/Help",…]`
→ "Unknown command: /help". Reverse case: if user types `/HELP`, lowercased
to `/help`, **matches** if registry has lowercase entries; user sees command
execute. Inconsistent. Same for subcommands.
The autocomplete completion overlay does `c.startswith("/" + fragment)` (case-
sensitive) at `_autocomplete.py:106`, and the picker filter does
`c.name.lower().startswith(fragment.lower())` (case-insensitive, fixed by CMO4-3).
Three different case policies across three surfaces sharing the same registry.
**Why it bites:** Skill-/plugin-registered commands with mixed-case names are
silently un-runnable from the input — autocomplete shows them, picker shows them,
but submit rejects them. Reverse: lowercased inputs that match lowercase
registries pass through validation but downstream `_svc_commands.handle_tui_command`
may dispatch by exact name and fail to resolve.
**Fix sketch:** Normalise the registry at write time
(`set_slash_commands` → `[c.lower() for c in commands]`) — single source of
truth. Or: normalise both sides of the `in` comparison with `casefold()`.
Pick the same policy across `_show_slash_completions`,
`SkillPickerOverlay._filtered_candidates`, and `_is_known_slash_command`.
**Test sketch:** Register `inp._slash_commands = ["/Help"]`. Submit `/Help`;
assert flash hint is NOT shown. Submit `/help`; assert it routes.

---

### CMO5-4 [HIGH] `SkillPickerOverlay._dispatch_selected` dismisses the overlay BEFORE `inp.action_submit()` — `action_submit` calls `_resolve_assist(NONE)` which tries to dismiss an already-removed picker; `inp.value` write between them re-triggers `_update_autocomplete` while `assist` is still `PICKER`
**Problem:** `overlays/skill_picker.py:351-369`. Order:
1. `self.dismiss_overlay()` → `self.remove()` (async; on_unmount fires
   `pop_modal(self)`, restores focus to caller).
2. `inp.focus()` — but mixin already restored focus on step 1's
   `on_unmount`; this is a redundant re-focus that may race.
3. `inp.value = f"${candidate.name}"` — `load_text` fires `on_text_area_changed`.
   At this moment `inp.assist == AssistKind.PICKER` (the picker reactive was set
   by `_resolve_assist`; nothing has cleared it). `_update_autocomplete` reads
   `value="$candidate"`, detects SKILL_INVOKE context, calls
   `_show_skill_completions` → `_resolve_assist(AssistKind.OVERLAY)`. Inside
   `_resolve_assist`, current=PICKER → teardown calls `_dismiss_skill_picker()`
   → queries for `SkillPickerOverlay` → NoMatches (already removed). OK. Then
   it sets target=OVERLAY → mounts CompletionOverlay → assist=OVERLAY.
4. `inp.action_submit()` — calls `_resolve_assist(NONE)` (current=OVERLAY now).
   Teardown hides completion overlay. Submit posts message and `load_text("")`.
5. `self._restore_draft_after_dispatch(inp)` — restores draft text after submit
   cleared the input.
The visible behaviour is mostly correct but the path passes through
PICKER→OVERLAY→NONE in microseconds, fires three watch_assist transitions, mounts
+ instantly unmounts CompletionOverlay (extra DOM churn), and resets
`_history_idx` mid-flight via the text-mutation hook. The draft restore on step 5
collides with `_history_idx==-1` post-submit; if any of these transitions
intermixes a path_search batch arrival, state is hard to reason about.
**Why it bites:** Hard-to-reproduce flicker / extra completion-overlay mount-cycle
visible on every `$skill` Enter via the picker. Per CMO4-2 the rollback path
went through `call_after_refresh` for re-entry safety; this happy path didn't get
the same treatment.
**Fix sketch:** Call `inp._resolve_assist(AssistKind.NONE)` BEFORE
`inp.value = ...` so `on_text_area_changed` sees `assist=NONE` and doesn't
re-promote to OVERLAY. Or set `inp._history_loading = True` around the value
write (mirrors CMO4-14 fix in `action_accept_autocomplete`).
**Test sketch:** Open SkillPickerOverlay with one candidate `test`. Patch
`inp._resolve_assist` to record calls. Press Enter. Assert exactly two transitions
(PICKER→NONE on action_submit, no OVERLAY round-trip).

---

### CMO5-5 [MED] `dispatch_input_submitted` ASSIST-clear (CC-12) happens BEFORE bash-passthrough early return — `!shell` submission tears down assist for no benefit, and the duplicate effort hides a bug where assist isn't actually cleared on bash error paths
**Problem:** `services/keys.py:592-617`. The CC-12 chokepoint at L595-599 calls
`_inp._resolve_assist(AssistKind.NONE)` unconditionally before the bash check
at L605-617. The bash early-return paths ("Agent running", "Command running",
"Empty bash command") return without further state work. The early `_resolve_assist`
call has already mutated UI (chevron, legend, placeholder) for a submit that
will never happen — wasted DOM churn. More subtly: bash mode itself sets
`--bash-mode` class via `on_text_area_changed`, not via assist. So clearing assist
*before* the bash check is correct (idempotent NONE→NONE) but ordering reveals
asymmetry: the slash and `$skill` validation checks at L619-637 also pre-clear
assist via L595-599, BUT they then flash a hint and return *without restoring
the user's text* — the input retains the rejected text, but the assist state
machine has been hard-reset to NONE mid-typing. Next keystroke re-runs
`_update_autocomplete` and re-establishes overlay/ghost, costing a microframe.
**Why it bites:** Wasted work on every reject path. Not a correctness bug today
but masks future regressions — anyone adding state to `_resolve_assist(NONE)`
that has side effects (e.g. status_bar updates) will fire them spuriously on
every bash/skill/slash submit rejection.
**Fix sketch:** Move the CC-12 ASSIST-clear into the *accept* paths
(after each successful dispatch) rather than the gate. Or: guard the call so it
only runs when the submit will actually proceed (not on validation failure /
bash-busy rejection).
**Test sketch:** Submit `/unknown_cmd`. Assert `inp._resolve_assist` was called
once (the post-accept call site) not twice. Today's count is 2 (validation
gate fires it, then validation fails and returns without further work).

---

### CMO5-6 [MED] `_show_subcommand_completions` filters subcommand options case-insensitively but `_is_known_slash_command` checks the registry membership case-sensitively → autocomplete shows subcommands that submit rejects
**Problem:** `input/_history.py:383`: `[o for o in options if o.lower().startswith(fragment.lower())]`.
`services/keys.py:47-49`: `first_sub = parts[1].lower()` then `if first_sub not in subs`. If subs registry stores `["List", "Status"]`, typing `/cmd L` shows "List" in the overlay; pressing Tab accepts `/cmd List`; pressing Enter triggers `first_sub="list"`, `"list" not in ["List","Status"]` → "Unknown subcommand: list". User sees autocomplete suggest then submit reject the same string.
**Why it bites:** Visible UX inconsistency. Same root as CMO5-3 but specifically for the subcommand surface, which CMO4-9 fixed for the empty-list case but not for case normalisation.
**Fix sketch:** Normalise subcommand registry at `set_slash_subcommands` time, or both sides use `casefold()` for comparison. Single policy across overlay filter and submit gate.
**Test sketch:** Register `subcommands={"/cmd": ["List"]}`. Submit `/cmd list`. Assert no "Unknown subcommand" hint.

---

### CMO5-7 [MED] `HermesInput.on_unmount` does not chain `super().on_unmount()` — mixin teardown hooks added by future mixins (or by Textual itself) are silently skipped
**Problem:** `input/widget.py:267-278`. Method overrides on_unmount to cancel
DYM timer, debounce timer, and bump path search token. Does NOT call
`super().on_unmount()`. The mixin stack is `HermesInput(_HistoryMixin,
_AutocompleteMixin, _PathCompletionMixin, TextArea)`. None of the mixins
currently define `on_unmount`, but the commit `28028b57b` just added super-chain
guards to TooltipMixin/ModalOverlayMixin/PulseMixin precisely because future
mixins might. HermesInput is exempt from the audit.
**Why it bites:** Latent. Adding `on_unmount` to any input mixin (e.g. a future
clipboard or rev-search teardown) silently no-ops. The pre-existing pattern in
`28028b57b` for mixins is `parent_fn = getattr(super(), "on_unmount", None); if
callable(parent_fn): parent_fn()` — HermesInput should follow.
**Fix sketch:** Add the getattr-guarded super-chain call at the end of
`on_unmount` and `on_mount` (line 220) on HermesInput, matching the mixin
pattern in `tooltip.py:140-143` and `_modal_mixin.py:122-124`.
**Test sketch:** Add a stub `_TestMixin` with `on_unmount` to a subclass;
assert it fires on unmount.

---

### CMO5-8 [MED] `_open_skill_picker` reuse path calls `set_filter` without re-capturing focus_caller — second-trigger picker loses the focus restore target if focus moved between first and second open
**Problem:** `app.py:800-803`. When a SkillPickerOverlay already exists, the
reuse path calls `results.first().set_filter(seed_filter)` and returns. The
existing picker's `_focus_caller` was captured at its original `on_mount` time
(when `_push_modal_on_mount=True` by default for SkillPickerOverlay). If between
the first open and the second trigger, focus moved (e.g. user clicked a
ToolPanel header), the picker still thinks the original input is its caller.
On dismiss, focus restores to the **original** focus_caller, not the one the
user expects.
**Why it bites:** Edge case (focus must move while picker is mounted), but
reproducible. Picker is dock=bottom and lives in the modal stack, so focus does
typically stay on it — but reactive widgets like SessionResumedBanner or new
toasts can capture focus mid-life.
**Fix sketch:** In `app.py:802`, before returning, call
`results.first()._capture_focus_caller()` to re-snapshot.
**Test sketch:** Mount picker; manually move focus elsewhere; call
`_open_skill_picker` (reuse path); dismiss; assert focus restored to the
*latest* focused widget at second-open time, not the original.

---

### CMO5-9 [MED] `SkillPickerOverlay._insert_selected_fragment` writes `inp.value =` without `_history_loading` guard — wipes draft stash (same root as CMO4-14, missed in skill_picker)
**Problem:** `overlays/skill_picker.py:371-397`. Tab path (insert fragment, no
dispatch). Line 392: `inp.value = f"${candidate.name} {suffix}".rstrip(" ") + " "`.
This calls `load_text`, fires `on_text_area_changed`. At
`widget.py:790-793`, if `text != _draft_stash`, `_draft_stash = None`. Tab from
the picker therefore destroys the live-draft stash the same way CMO4-1 fixed for
Enter and CMO4-14 fixed for `action_accept_autocomplete`. CMO4-1's
`_stash_draft_before_dispatch` is NOT called on the Tab path (only Enter at
L363).
**Why it bites:** User browses history with Up, opens picker (drops live draft
into stash via picker mount → assist=PICKER), presses Tab on a skill → draft
stash wiped. Pressing Down to recover the live draft now loads empty string
instead of the original draft.
**Fix sketch:** Either guard with `_history_loading = True` around line 392
(matches CMO4-14 fix), or stash+restore around the Tab write (matches CMO4-1
Enter fix). Stash-restore is more correct since Tab insert is supposed to be
draft-preserving by design.
**Test sketch:** Set `_draft_stash = "live"`, `_history_idx = 0`, open picker,
Tab on candidate. Assert `_draft_stash == "live"`.

---

### CMO5-10 [MED] `InterruptOverlay._activate` re-renders body via `_render_current` which mounts widgets that may raise — pop_modal happens in `_teardown_current` but only on the resolve path; an exception in `_render_current` leaves the overlay visible AND pushed, with empty body
**Problem:** `overlays/interrupt.py:414-424`. After CMO4-11 fix, push_modal
happens BEFORE `_render_current` (good). But `_render_current` mounts variant
widgets (e.g. `_render_new_session` mounts Input + Buttons + Horizontals at
L851-869). If `body.mount(...)` raises (DuplicateIds from a stale tear-down,
e.g.), the body is partially populated, `current_kind = payload.kind` already
set, overlay is `--visible` with display=True. Esc → `action_dismiss` →
`dismiss_current("__cancel__")` → `_teardown_current(resolve=True, value="__cancel__")`
→ calls `payload.on_resolve("__cancel__")`. OK — the cancel routes correctly. **But**
during `_teardown_current`, body.children iteration to remove may hit half-mounted
children that raise on `.remove()`; the for-loop swallows but
`self._current_payload = None` runs before cleanup completes. Subsequent activate
re-runs `_render_new_session` which mounts widgets with the *same ids* (e.g.
`#ns-branch-input`) and crashes on DuplicateIds.
**Why it bites:** Reproducible if the first `_render_current` ever raises:
the overlay enters a permanently-broken state. The CMO4-11 fix moved push_modal
before render but did not add a try/except around render to teardown on failure.
**Fix sketch:** Wrap `_render_current()` call at L424 in try/except. On failure,
call `_teardown_current(resolve=False, value=None)` and rethrow / log so the
overlay is left in a clean state.
**Test sketch:** Patch `_render_new_session` to raise on first call. Activate
NEW_SESSION payload; assert overlay is not `--visible` and stack is empty after
the failed activate.

---

### CMO5-11 [MED] `_resolve_assist` GHOST→GHOST same-target update writes to `self.suggestion` and `app.status_ghost_suggestion` even when the new suggestion is empty — clears the existing ghost without updating watch_assist
**Problem:** `input/widget.py:393-403`. Idempotent branch:
```python
if current == target:
    if target is AssistKind.GHOST and suggestion:
        self.suggestion = suggestion
        ...
    return
```
The `and suggestion` guard means: when `_resolve_assist(GHOST, "")` is called
while already in GHOST state, the function returns without clearing
`self.suggestion`. So if `update_suggestion` no longer finds a match (e.g.
typing past the longest history prefix), the call resolves to GHOST with
empty suggestion, and the existing suggestion stays painted. **However**: the
upstream caller `_apply_assist_for_tests` only enters the GHOST branch with a
non-empty suggestion (see `_history.py:60-69`); empty case routes to
`_resolve_assist(NONE)`. So the bug is gated by the caller. **But** any future
direct call to `_resolve_assist(AssistKind.GHOST, "")` (e.g. from a test or
plugin) silently leaves stale ghost text.
**Why it bites:** Latent. The single-write-site invariant says
`_resolve_assist` is the chokepoint; the chokepoint has a sneaky no-op path.
**Fix sketch:** Change the guard to `if target is AssistKind.GHOST:`, then
assign `self.suggestion = suggestion` (which clears when empty). Or add a
separate idempotent NONE-equivalent for empty-GHOST.
**Test sketch:** Set assist=GHOST with suggestion="foo". Call
`_resolve_assist(AssistKind.GHOST, "")`. Assert `self.suggestion == ""`.

---

### CMO5-12 [MED] `_path_overlay_pending` declared as class attribute on `_PathCompletionMixin` — same CMO4-4 pattern (shared default) but not initialised per-instance in `HermesInput.__init__`
**Problem:** `input/_path_completion.py:42-44`. `_path_overlay_pending: bool =
False` is a class-level default. `HermesInput.__init__` initialises many other
mixin attrs but not this one. The pattern is exactly the CMO4-4 hazard for
`_focus_caller`. Currently no code writes the class attribute, but if any test
or plugin assigns `_PathCompletionMixin._path_overlay_pending = True` (e.g. via
`monkeypatch.setattr`), the change leaks to every HermesInput instance until
the first per-instance assignment via `self._path_overlay_pending = ...`.
Similar issue with `_overlay_commands_only: bool = False` (L41) and
`_current_search_cwd: "Path | None" = None` (L38) on the same mixin, and
`_current_batch_key: str = ""` (L37) / `_path_search_token: int = 0` (L36).
**Why it bites:** Latent footgun; matches the documented MEMORY pattern
`feedback_widget_property_leakage` and `feedback_module_split_mutable_globals`.
CMO4-4 fixed it on ModalOverlayMixin via `__init__`; PathCompletionMixin was
missed. (Note that `__init__.py` does set `_path_search_token = 0` and
`_current_batch_key = ""` and `_path_debounce_timer = None` for the host
widget — but **`_path_overlay_pending`, `_overlay_commands_only`, and
`_current_search_cwd` are NOT initialised in `HermesInput.__init__`** —
they rely on the class-attr default.)
**Fix sketch:** Initialise the three missing attrs in `HermesInput.__init__`
between L198 and L204. Even better: give `_PathCompletionMixin` an `__init__`
that calls `super().__init__(*args, **kwargs)` and sets all six.
**Test sketch:** `monkeypatch.setattr(_PathCompletionMixin,
"_path_overlay_pending", True)`; mount two HermesInputs; assert each has
its own `_path_overlay_pending is False`, not True.

---

### CMO5-13 [LOW] `_compute_mode` returns `LOCKED` based on `self.disabled`, but `_set_input_locked(False)` restores `self.disabled` from `_pre_lock_disabled` then calls `_compute_mode()` — sequence is correct, but `_pre_lock_disabled` is initialised at `__init__` to `False` and never updated unless `_set_input_locked(True)` runs first
**Problem:** `input/widget.py:201,331-360`. `_pre_lock_disabled` defaults to
False at init. If external code disables the composer (`inp.disabled = True`)
*without* going through `_set_input_locked(True)`, then later calls
`_set_input_locked(False)`, the unlock branch executes `self.disabled =
self._pre_lock_disabled` → `False` — silently overriding the external disabled
state. CMP-4 was supposed to fix this, but the fix only works if external
callers used the lock pipeline. Direct `.disabled = True` writes (e.g. from
BashService running, status updates) bypass the stash.
**Why it bites:** Edge case (lock flow must be entered without external disable
having been stashed). Could surface during an interrupt that disables the
composer for a worker, then the worker calls `_set_input_locked(False)` as
cleanup, re-enabling the composer prematurely.
**Fix sketch:** Either route all `.disabled` writes through a single setter, or
have `_set_input_locked(False)` only restore `_pre_lock_disabled` if
`self._locked` was True at entry. The current guard at L345 catches the no-op
case but not the "unlock without prior lock" case.
**Test sketch:** Set `inp.disabled = True` externally. Call
`inp._set_input_locked(False)`. Assert `inp.disabled is True`.

---

### CMO5-14 [LOW] `ContextMenu._show_token` has a class-level default `_show_token: int = 0` (L141) that overlaps the per-instance init at L148 — works today, but the same CMO4-4 pattern as `_focus_caller` (token bumps via `cls._show_token += 1` would leak across instances)
**Problem:** `context_menu.py:141`, `148`. Line 141 declares `_show_token: int =
0  # WID2-8: class-level default for __new__ compat`. Line 148 then does
`self._show_token: int = 0` per instance. The class default exists "for __new__
compat" — meaning a stub built via `MagicMock(spec=ContextMenu)` would see the
class attr. But if any consumer ever writes `ContextMenu._show_token = X` (e.g.
to reset between tests), all instances inherit that until their `__init__`
overrides — which only happens on first construction. Past-instance values
persist on the class until shadowed.
**Why it bites:** Latent. The intent (compat) is reasonable but the same MEMORY
pattern as CMO4-4. Documented as a hazard in MEMORY:
`feedback_widget_property_leakage`.
**Fix sketch:** Document that `cls._show_token` must never be assigned, or
remove the class default and rely on `__init__` exclusively (breaks __new__
fakes — accept the cost).
**Test sketch:** `ContextMenu._show_token = 42`; build instance; assert
instance `_show_token == 0`, not 42.

---

### CMO5-15 [LOW] `MinSizeBackdrop.dismiss_overlay` is a no-op pass but inherits the mixin's `action_dismiss_modal` which calls `dismiss_overlay()` — Esc dispatched via `dismiss_top_modal()` returns successfully but the backdrop stays visible
**Problem:** `min_size_overlay.py:99-100`:
```python
def dismiss_overlay(self) -> None:
    pass  # removal controlled by _evaluate_min_size_overlay, not Esc
```
`HermesApp.dismiss_top_modal()` at `app.py:718-741` calls
`top.dismiss_overlay()` and returns True on success. With MinSizeBackdrop atop
the stack (terminal too small + something also modal), Esc routes to
`dismiss_top_modal` → `MinSizeBackdrop.dismiss_overlay` → no-op → returns True
→ `dismiss_top_modal` returns True → Esc is consumed but nothing dismisses.
The user is trapped: Esc does nothing, backdrop stays.
**Why it bites:** Reproducible if MinSizeBackdrop is pushed (terminal too small)
while another modal is alive: backdrop becomes top, Esc no-ops. CMO4 noted
`MinSizeBackdrop` discipline ok because it's excluded from
`has_focus_capturing_modal()` — but `dismiss_top_modal` doesn't share that
exclusion list.
**Fix sketch:** Have `dismiss_top_modal` skip non-focus-capturing entries
(WorkspaceOverlay, MinSizeBackdrop) when finding the dispatch target — search
from the top for the first focus-capturing modal. Or return False from
MinSizeBackdrop.dismiss_overlay so the loop falls through.
**Test sketch:** Push another modal, then push MinSizeBackdrop. Call
`dismiss_top_modal`; assert the *other* modal was dismissed, not the backdrop.

---

### CMO5-16 [LOW] `_path_completion.py` line 44 default `_path_overlay_pending: bool = False` documented as "between _show_path_completions and first batch arrival" — but `_set_overlay_mode` at L55-64 is the only setter for `_overlay_commands_only` and it has no `_path_overlay_pending` interaction; race when `_set_overlay_mode(slash_only=True)` fires while a path batch is still pending
**Problem:** `_path_overlay_pending` is meant to defer the OVERLAY transition
until the first batch arrives, so Up doesn't navigate an empty list. But if the
user starts typing `@p` then quickly types `/c`, the path search debounce fires
(`_path_overlay_pending=True`), then `_update_autocomplete` re-routes to slash,
calls `_set_overlay_mode(slash_only=True)`, calls `_resolve_assist(OVERLAY)`.
In `_resolve_assist` (widget.py:434-438), the OVERLAY target branch clears
`_path_overlay_pending` (CMO3-10 fix). Good. **But** the path batch arriving
afterwards (`_path_completion.on_path_search_provider_batch_result`) checks
`message.query != self._current_batch_key` at L258 — if the slash transition
bumped `_path_search_token` (which line 438 in widget.py does), the batch_key
no longer matches and the batch is dropped. OK. So the race is handled — but
the invariant is fragile: the OVERLAY-target branch must always bump
`_path_search_token`. If any future PATH→OVERLAY routing forgets, batch
acceptance leaks.
**Why it bites:** Latent — race-window correctness depends on remembering to
bump the token at every assist transition that supersedes a pending path
batch. Defensive.
**Fix sketch:** Document the contract more loudly inline, or move the token
bump into a helper that every assist-change must call. Add an invariant test:
"every OVERLAY transition from any path increments `_path_search_token` if
`_path_overlay_pending` was True".
**Test sketch:** AST sweep: every `self.assist = AssistKind.OVERLAY` site must
either be inside `_resolve_assist` or call `_path_search_token += 1`.

---

## Coverage note

- All 16 v4 CMO4-* findings were checked for residue. CMO4-1 (`_stash_draft_before_dispatch`) was applied to skill_picker Enter path but **not** to the Tab path (CMO5-9). CMO4-4 (per-instance `_focus_caller`) was applied to ModalOverlayMixin, but the same hazard remains for the PathCompletionMixin class-level attrs (CMO5-12) and ContextMenu's compat default (CMO5-14).
- CMO5-1/2 are new findings on the AnimConfigPanel / AnimGalleryOverlay surface: these overlays bypass the mixin focus capture/restore protocol entirely. The user-visible bug is orphaned modal stack entries after Config→Gallery cycle (CMO5-2).
- CMO5-3/6 are new case-sensitivity drift between the slash submit gate and the overlay/picker filters — same family as CMO4-3 but on different code paths.
- CMO5-4/5 are new state-machine flicker issues uncovered by reading the dispatch_input_submitted ordering and the skill picker Enter path together. The CC-12 ASSIST-clear pre-fires for every reject path; the picker Enter pivots through PICKER→OVERLAY→NONE in microseconds.
- CMO5-7 is a missed super-chain — companion to the `28028b57b` commit which guarded all mixin chains but didn't extend the pattern to HermesInput proper.
- CMO5-8 is a focus-restore drift on the picker reuse path.
- CMO5-10 is a survival issue on InterruptOverlay's render-after-push order — CMO4-11 moved push before render, but didn't add a try/except so a render failure leaves the overlay broken.
- CMO5-11 is a chokepoint no-op path: GHOST→GHOST with empty suggestion silently leaves stale ghost.
- CMO5-13 / CMO5-15 are edge-case correctness bugs: lock-without-prior-stash and MinSizeBackdrop trapping Esc.
- CMO5-16 is a defensive note on `_path_overlay_pending` race-window invariants.
- Counts: **4 HIGH · 8 MED · 4 LOW = 16 findings**.
