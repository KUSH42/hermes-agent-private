# v6 Composer/overlays audit — survivors after Spec 35 (CMO5) + ILCASE-1 + ILMIXIN-INIT-1

**Counts:** HIGH=3, MED=6, LOW=3

Baseline: Spec 35 (CMO5-1..16) merged 2026-05-15 (commit `b7916eaaa`).
Reviewed `hermes_cli/tui/input/*`, `overlays/*`, `widgets/anim_config_panel.py`,
`min_size_overlay.py`, `context_menu.py`, `services/keys.py`, `services/commands.py`,
`app.py` arbiter slice, and the v5 gate tests (`tests/tui/test_composer_overlays_v.py`).

---

## v5 gate verdict

- **ILCASE-1** (slash-key case policy): **PARTIAL.** Gate verifies `_is_known_slash_command` and `_show_subcommand_completions` use `_normalize_slash_key`. Registry is lowercased on write. But the gate does NOT cover (a) `_show_slash_completions` filter which still does case-sensitive `c.startswith("/" + fragment)` against a lowercase registry — see CMO6-1 — and (b) downstream dispatch (`handle_tui_command`) which does case-sensitive `stripped == "/undo"`, so `/Undo` typed by the user passes the gate but is forwarded to the agent — CMO6-2 (HIGH).
- **ILMIXIN-INIT-1** (mixin __init__ registration): **CLOSED for the two registered classes** (`_PathCompletionMixin`, `ContextMenu`). Gate is a class-dict absence check. **Latent residue:** `_DraftStashMixin._draft_before_inject = None` is itself a class-level default (CMO6-7); not currently a footgun because the value is `None` and instance methods always assign before read, but the gate would fail if applied to this class. Recommend extending the gate's registry or removing the class-level default.
- **ILSUPER-CHAIN-1**: `HermesInput.on_unmount` chains `super()`. Verified.

---

## Findings

### CMO6-1 [HIGH] `_show_slash_completions` filters case-sensitively against lowercased registry — typing `/Mod` shows no completions even though `/model` exists
**Problem:** `input/_autocomplete.py:97-106`. The list comprehension does
`if c.startswith("/" + fragment)`. After CMO5-3 `set_slash_commands` lowercases
every entry, so `c == "/model"`. If the user types `/Mod`, `fragment = "Mod"`,
test is `"/model".startswith("/Mod")` → False. The overlay never appears.
Skill completions at L170 use `c.name.lower().startswith(fragment.lower())`
(CMO4-3); slash completions were not normalised the same way.
**Why it bites:** Typing `/Mod` shows no autocomplete; pressing Enter passes
the `_is_known_slash_command` lowercase gate but the user has no visual
feedback that the command exists. Direct regression: ILCASE-1 fixed the gate
but missed the filter, leaving the surfaces inconsistent.
**Fix:** Mirror the skill-completion pattern: `c.startswith("/" + fragment.lower())`
or import `_normalize_slash_key` and compare normalised. Add an ILCASE-1
sub-gate that AST-checks for `_normalize_slash_key` (or `.lower()`) in
`_show_slash_completions`.

---

### CMO6-2 [HIGH] `handle_tui_command` does case-sensitive equality (`stripped == "/undo"`) — `/Undo` passes the validation gate, fails the dispatch table, gets forwarded to the agent as chat text
**Problem:** `services/commands.py:69-110`. Every branch is exact-match
(`stripped == "/undo"`, `stripped == "/density"`, etc.). The slash registry
was normalised to lowercase by CMO5-3 and `_is_known_slash_command` normalises
the input to lowercase before comparison, so `/Undo` validates as known. But
the dispatcher then receives the raw `text` (`/Undo`), and `"/Undo" == "/undo"`
is False, so `handle_tui_command` returns False → falls through to the agent
send path at `keys.py:627-629`. The user typed `/Undo` expecting an undo;
instead it goes to the LLM as a chat message.
**Why it bites:** Direct user-visible breakage; ILCASE-1 implementation
half-solved the case-policy by only normalising the *gate*, not the dispatch.
Reproducible with any capital-letter slash command.
**Fix:** Normalise `stripped = text.strip().lower()` at the top of
`handle_tui_command` (or use `_normalize_slash_key`). Also re-route
`dispatch_input_submitted` slash branch so it passes the normalised text
downstream — currently `event.value` (raw user-typed) feeds the agent.
Extend ILCASE-1 to gate `handle_tui_command` for explicit lowercase comparison
or single-helper use.

---

### CMO6-3 [HIGH] `AnimConfigPanel.action_dismiss` / `AnimGalleryOverlay.action_dismiss` stash a draft via `_stash_draft_before_inject` but never restore it — opening the panel while a live draft is in the composer permanently strands the draft
**Problem:** `widgets/anim_config_panel.py:215-216, 363-368, 721-722, 794-803`.
Both panels call `self._stash_draft_before_inject()` in `show()` (assigns
the live composer text to `_draft_before_inject`), but `action_dismiss` only
removes the visible class and hard-focuses HermesInput; it does NOT call
`_restore_draft_after_dismiss()`. ConfigOverlay (`overlays/config.py:840-843`,
932-935) does call both. Because the panels never *write* `inp.value` either,
the stash is also gratuitous — but the asymmetry means: if user typed text,
opened AnimConfigPanel via `ctrl+shift+a`, then Esc'd, the `_draft_before_inject`
field sits with stale data forever. Worse: `_capture_focus_caller` is called
in `show()`, but `action_dismiss` ignores `_restore_focus_to()` and hardcodes
`HermesInput.focus()` — so any non-input caller (banner button, ToolPanel
chord) is lost.
**Why it bites:** Stashed-but-not-restored is a CMO5-2 regression on the
exact two overlays the spec called out. The hardcoded HermesInput focus
restore re-creates the bug v5 CMO5-1 *thought* it had fixed by adding
`_capture_focus_caller` — the captured caller is never used.
**Fix:** In `action_dismiss` (both panels): replace the manual HermesInput
focus block with `target = self._restore_focus_to(); target and target.focus()`,
and call `self._restore_draft_after_dismiss()`. Or: since neither panel
actually injects a command, drop both `_stash_draft_before_inject` calls and
remove `_DraftStashMixin` from the inheritance — declare them as
non-injecting overlays (cleaner, surfaces the v5 spec misapplication).

---

### CMO6-4 [MED] `MinSizeBackdrop.action_dismiss_modal` is a no-op (CMO5-15 fix) but `dismiss_top_modal` in `app.py` still calls `top.dismiss_overlay()` — the actual Esc dispatch path bypasses the no-op binding and hits the original `dismiss_overlay` which also returns no-op-True, trapping Esc
**Problem:** `app.py:724-747`, `min_size_overlay.py:99-103`. CMO5-15 added
`action_dismiss_modal` as a no-op to make the backdrop non-dismissable, and
the gate test verifies its existence. But `dismiss_top_modal` (line 730)
calls `top.dismiss_overlay()` directly — NOT `action_dismiss_modal`. And
`top_modal()` does not filter `_NON_FOCUS_CAPTURING` types. With backdrop on
top + another modal below: Esc → input widget → `app.dismiss_top_modal()`
→ `top_modal() = MinSizeBackdrop` → `dismiss_overlay()` (the old `pass`) →
returns True (no exception) → reports "dismissed" but nothing happened.
User is stuck — backdrop visible, other modal also stuck, Esc consumed.
**Why it bites:** Same trap CMO5-15 described — the v5 fix shipped a
binding override that the call site doesn't use. The gate test (`test_min_size_backdrop_action_dismiss_modal_is_noop`) passes because it
checks the method exists, not whether `dismiss_top_modal` routes to it.
**Fix:** In `dismiss_top_modal`, walk `_modal_stack` from the top and skip
non-focus-capturing entries (`WorkspaceOverlay`, `MinSizeBackdrop`) to find
the first dismissable target. Or: have `MinSizeBackdrop.dismiss_overlay` return
False / raise a `NonDismissable` sentinel that `dismiss_top_modal` checks.

---

### CMO6-5 [MED] `AnimGalleryOverlay.action_open_config` (CMO5-2 v5) still does not pop its own modal-stack entry before showing AnimConfigPanel — orphan stack entry survives the Gallery→Config→dismiss cycle
**Problem:** `widgets/anim_config_panel.py:836-841`. The v5 fix added
`_stash_draft_before_inject` to gallery, but the underlying CMO5-2 bug
(orphan modal stack entry) is **unchanged**. `action_open_config` calls
`self.remove_class("--visible")` then `AnimConfigPanel.show()`. Show pushes
the panel on the stack; the gallery is still on the stack (never popped).
Dismissing the panel pops only the panel. The gallery entry survives,
permanently invisible (`--visible` removed) but present in `_modal_stack`.
Subsequent `has_focus_capturing_modal()` returns True forever.
**Why it bites:** Reproducible orphan after first Gallery→Config cycle. The
v5 spec named CMO5-2 as the fix target but the gate (lines 57-66 of the test)
only verifies `_DraftStashMixin` inheritance, not the pop_modal order.
**Fix:** In `action_open_config`, call `self.action_dismiss()` (pops self,
restores focus) BEFORE invoking `AnimConfigPanel.show()`. Or:
`self.app.pop_modal(self)` explicit before the show call. Add a test that
asserts `_modal_stack == []` after Gallery → action_open_config → dismiss
the resulting panel.

---

### CMO6-6 [MED] `SkillPickerOverlay._dispatch_selected` writes `inp.value = ...` without `_history_loading=True` guard — `on_text_area_changed` fires while `assist == PICKER`, may re-promote to OVERLAY, flicker
**Problem:** `overlays/skill_picker.py:368-372`. CMO5-4 v5 changed the order
(write value, then `action_submit`) but did not add the `_history_loading`
guard around the value write. The companion Tab path at L402-407 does have
the guard (CMO5-9). On Enter: `inp.value = f"${candidate.name}"` fires
`on_text_area_changed` synchronously; at this moment `assist == PICKER`
(picker still mounted, action_submit hasn't fired). `_update_autocomplete`
detects SKILL_INVOKE context, calls `_show_skill_completions` →
`_resolve_assist(AssistKind.OVERLAY)` → tears down PICKER → mounts
CompletionOverlay → `assist = OVERLAY`. Then `action_submit` clears it.
User sees PICKER→OVERLAY→NONE in a microframe; extra DOM mount/unmount churn.
**Why it bites:** Hard-to-reproduce flicker, latent watcher transitions,
identical to v5 CMO5-4 root cause that the fix addressed only at the
ordering level, not the re-entry level.
**Fix:** Mirror Tab's CMO5-9 pattern: set `inp._history_loading = True`
around the value write (or call `inp._resolve_assist(AssistKind.NONE)` first
so `on_text_area_changed` sees assist=NONE and doesn't promote).

---

### CMO6-7 [MED] `_DraftStashMixin._draft_before_inject = None` is a class-level default — same ILMIXIN-INIT-1 pattern that was banned for `_PathCompletionMixin`; the v5 gate did not register this class
**Problem:** `input/_draft_stash_mixin.py:16`. The class declares
`_draft_before_inject: "str | None" = None  # per-instance; class-level None
is sentinel only`. The comment acknowledges the hazard. The instance methods
always assign before they read, so functionally safe today. But
`monkeypatch.setattr(_DraftStashMixin, "_draft_before_inject", "X")` (or any
plugin that writes the class attr) leaks to every overlay that inherits the
mixin (`ConfigOverlay`, `AnimConfigPanel`, `AnimGalleryOverlay`) until the
first per-instance assignment. The ILMIXIN-INIT-1 gate at
`tests/.../test_composer_overlays_v.py:495` only checks `_PathCompletionMixin`
fields; `_DraftStashMixin` is not in its scope.
**Why it bites:** Latent footgun; documented memory pattern
(`feedback_widget_property_leakage`).
**Fix:** Remove the class-level default; replace with annotation-only
(`_draft_before_inject: "str | None"`). Add an `__init__` that sets
`self._draft_before_inject = None`. Extend ILMIXIN-INIT-1 to register
`_DraftStashMixin` (it's the most-relevant mixin for the audit slice).

---

### CMO6-8 [MED] `dispatch_input_submitted` slash-branch forwards raw `text` (possibly mixed-case) to `handle_tui_command` and `Submitted.value` — the agent receives `/Undo` literally even when the gate normalised the lookup
**Problem:** `services/keys.py:627-639`. After `_is_known_slash_command(text, inp)`
validates the lowercase form, the code calls `handle_tui_command(text)` with
the *raw* text. If `handle_tui_command` returns False (because of CMO6-2
case-sensitive dispatch, or because the command is legitimately agent-bound),
the raw `event.value` continues to the agent. Even after CMO6-2 is fixed
inside `handle_tui_command`, the agent-bound branch (e.g. custom slash skills)
still receives mixed-case text — inconsistent with the documented case policy
(ILCASE-1).
**Why it bites:** Same family as CMO6-2 (HIGH). Splitting it out because
the fix is different — normalise at the dispatch boundary, not just inside
`handle_tui_command`.
**Fix:** In `dispatch_input_submitted`, normalise the leading slash token
before dispatch: split off `cmd, rest = text.split(maxsplit=1)`; rebuild as
`_normalize_slash_key(cmd) + " " + rest`. Or normalise inside `_save_to_history`
+ `event.value` rewrite. Document at one place which case policy wins.

---

### CMO6-9 [MED] `HermesInput._sync_legend_to_mode` / `_sync_picker_legend` query `self.app.query_one("#input-legend-bar", InputLegendBar)` while `_sync_chevron_to_mode` queries `self.query_one("#input-chevron", Label)` — inconsistent scope; chevron query fails after a screen-pop where the chevron parent re-mounts under a new screen
**Problem:** `input/widget.py:998-1006, 962-973, 1008-1025`. The chevron lookup
uses `self.query_one(...)` (relative to the HermesInput's own DOM subtree),
but the chevron Label is mounted as a sibling under the screen root via the
composer compose. `self.query_one(...)` only walks the widget's descendant
tree — so it works only because the chevron is currently mounted inside
HermesInput's sub-tree. If a future refactor moves the chevron to a sibling
node (the legend bar is already a sibling via `self.app.query_one`), the
chevron sync silently swallows NoMatches (`il-ex-1-exempt`) and the chevron
never updates. The asymmetric query target (self vs app) makes future moves
fragile.
**Why it bites:** Latent. Today the chevron is a sibling within HermesInput's
subtree, so it works. The bug surfaces only on a structural change.
**Fix:** Standardise both lookups on `self.app.query_one(...)` (or
`self.screen.query_one(...)`). Document the scope contract on the helpers.

---

### CMO6-10 [LOW] `_DraftStashMixin._stash_draft_before_inject` swallows all exceptions with bare `except` then logs — does not honour the `il-ex-1-*` taxonomy and silently masks any future error from `self.app.query_one`
**Problem:** `input/_draft_stash_mixin.py:29-31, 40-41`. Both methods use
`except Exception: _log.debug(..., exc_info=True)` with no `il-ex-1-*` tag.
The codebase-wide rule is that every swallow needs either an `il-ex-1-exempt`
comment or specific exception types. The mixin escapes the project taxonomy
(see CLAUDE.md "Code quality" rule).
**Why it bites:** Hygiene/standards drift; not a functional bug.
**Fix:** Narrow to `NoMatches` (the documented failure mode of `query_one`)
or add the `il-ex-1-exempt` tag with rationale.

---

### CMO6-11 [LOW] `update_suggestion` in `_history.py:451, 468` calls `_apply_assist_for_tests(self, AssistKind.GHOST, suggestion)` directly — bypasses CMO5-11 `suggestion != self.suggestion` propagation contract on GHOST→GHOST
**Problem:** `input/_history.py:65-75, 451, 468`. `_apply_assist_for_tests`
calls `widget._resolve_assist(kind, suggestion)` when available. Inside
`_resolve_assist`, the GHOST→GHOST idempotent branch (widget.py:393-404)
short-circuits unless `suggestion != self.suggestion`. If `update_suggestion`
re-computes the same suggestion on every keystroke (common case: user is
typing the suggested text character-by-character), the new suggestion
strictly contracts (each keystroke removes one char from the suggestion);
since the new suggestion always differs, the propagation runs. **But** if
the user pastes a chunk that matches a history entry, `update_suggestion`
may compute an identical suggestion to what's already set, and CMO5-11's
guard correctly short-circuits. No live bug — but: any future caller that
uses the bare `_apply_assist_for_tests` shim (test pilots, plugins) bypasses
`_resolve_assist` entirely (line 71-74 fallback) and writes to
`widget.suggestion` directly without firing the watcher. That's a single
write-site violation if the caller is real code, not a test.
**Why it bites:** Latent contract drift; the shim is named `_for_tests` but
is called from production (`update_suggestion`).
**Fix:** Rename the helper or split into two: `_apply_assist_unsafe`
(direct write, test-only) and a production path that always resolves
through the widget. Or assert at entry that `widget._resolve_assist` exists
in non-test contexts.

---

### CMO6-12 [LOW] `SkillPickerOverlay._insert_selected_fragment` (Tab path) calls `self.dismiss_overlay()` BEFORE the value write — picker is unmounted by the time the value mutation fires, so `assist=PICKER` watchers run during a half-torn-down state
**Problem:** `overlays/skill_picker.py:381-408`. Tab path:
1. `self.dismiss_overlay()` → removes overlay, triggers `on_unmount` →
   `pop_modal(self)` → restores focus → `_resolve_assist` is NOT called by
   the overlay (only the input owns assist), so `inp.assist` is still
   `PICKER` after the overlay vanishes.
2. `inp.value = new_value` (with `_history_loading=True` guard from CMO5-9).
3. `inp.cursor_position = len(inp.value)` — writes cursor while
   `assist == PICKER`.

At step 2-3, the input's `assist` reactive still reports PICKER even though
the picker widget is gone. Anything that reads `assist` and queries
`SkillPickerOverlay` (e.g. `_dismiss_skill_picker` called from a later
`_resolve_assist` transition) hits NoMatches. The `_resolve_assist(NONE)`
in widget.py:644 (Esc path) and similar fallbacks tolerate this with
`il-ex-1-exempt`. **But** the underlying state inconsistency (assist=PICKER,
no picker mounted) means downstream code that asserts the invariant
"PICKER ⇒ picker mounted" can crash.
**Why it bites:** Latent; defensive code in the picker teardown chain masks
it today.
**Fix:** Call `inp._resolve_assist(AssistKind.NONE)` BEFORE `dismiss_overlay`
in `_insert_selected_fragment` — symmetric with the dispatch path's order
fix (CMO6-6).

---

## Coverage note

- All 16 CMO5-* findings re-checked. CMO5-1/2 partially fixed for stash but
  focus-restore + dismiss + orphan stack remain (CMO6-3, CMO6-5).
- CMO5-3/6 normalised the gate and the subcommand filter but not
  `_show_slash_completions` (CMO6-1) nor the dispatch table (CMO6-2, CMO6-8).
  ILCASE-1 should be extended to cover both.
- CMO5-4 fix changed order; underlying re-entry flicker remains (CMO6-6).
- CMO5-7, CMO5-8, CMO5-9 (Tab guard), CMO5-10, CMO5-11, CMO5-12 (`_PathCompletionMixin`),
  CMO5-13, CMO5-14 (ContextMenu), CMO5-16: VERIFIED CLOSED.
- CMO5-15 (MinSizeBackdrop): gate-passing but call-site bypass remains (CMO6-4).
- New: CMO6-7 (`_DraftStashMixin` is itself an unregistered ILMIXIN-INIT-1
  candidate); CMO6-9 (chevron/legend query scope drift); CMO6-10–12 (hygiene
  + state-machine consistency).

**Counts:** **3 HIGH · 6 MED · 3 LOW = 12 findings**
