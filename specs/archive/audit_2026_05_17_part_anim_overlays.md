# Audit 2026-05-17 — Animation / Effects / Overlays

Scope: animation engines + drawbraille pipeline + TTE + OSC + overlay
infrastructure. Read-only review against frozen `docs/concept.md` v3.7 and
`docs/spec_thinking_chroma_gradient.md`.

---

## Animation / Effects

### [HIGH] [ANIM-1] Drawbraille fallback timer leaks past unmount
**File:** `hermes_cli/tui/drawbraille_overlay.py:923-945`, `:580-587`
**Problem:** `_start_anim` falls back to `self.set_interval(1/self.fps, self._tick)`
and stores the handle in `self._anim_handle`. The overlay does not inherit
`ManagedTimerMixin`, and `on_unmount` only calls `_stop_anim()` — fine *iff*
`_anim_handle` is reachable. But there is also `_auto_hide_handle` and timers
spawned in `show()` (line 758) plus engine-internal timers (e.g. SDF baker
worker) without a single chokepoint. If `_anim_handle` is replaced by
`watch_fps` (line 683-686) while the previous handle is still in flight on the
clock subscriber path, the previous `_ClockSubscription` is cleanly stopped,
but the fallback `set_interval` branch leaves any stale `Timer` once
`watch_fps` flips between clock and fallback (e.g. `app` becomes None
mid-session via headless test stubs).
**Fix:** Convert `DrawbrailleOverlay` to inherit `ManagedTimerMixin` and use
`_replace_timer(self._anim_handle, …)` in `watch_fps`; have `_stop_anim` set
`self._anim_handle = None` only after `_deregister_timer` runs so the mixin
catches stragglers on unmount.

### [HIGH] [ANIM-2] BrowseMinimap reads stale `app._browse_anchors`
**File:** `hermes_cli/tui/browse_minimap.py:110-111`
**Problem:** Per `feedback_browse_service_anchor_owner.md`, `BrowseService` is
the single owner of `_browse_anchors` / `_browse_cursor` since MMP-M4. The
`app._browse_anchors` / `app._browse_cursor` copies are stale and only kept
for backwards-compat (none is written to outside legacy tests). `render_line`
reads them via `getattr(app, "_browse_anchors", [])` every paint, so the
minimap can paint glyphs from a previous anchor list after a rebuild.
**Fix:** Read through `app._svc_browse._browse_anchors` and
`app._svc_browse._browse_cursor` (the service is the canonical owner).
Same pattern at `:111` for `_browse_cursor`.

### [HIGH] [ANIM-3] `lerp_color_oklab` always returns pure `b` at t=1, but `lerp_color` (linear-RGB) does NOT
**File:** `hermes_cli/tui/animation.py:183-203`, `:268-288`
**Problem:** `lerp_color` uses `round(r1 + (r2 - r1) * t)` — at `t=1.0` the
exact endpoint is recovered, BUT only because Python's float arithmetic of
`a + (b - a) * 1.0` happens to be exact for small ints. For oklab, the
roundtrip through cube/sin destroys that property: `lerp_color_oklab(a, b,
1.0)` returns `b` to within ±1 channel step but not bit-identically. Per
`feedback_lerp_color_exact_endpoint.md`, tests must not assert `result == b`
on the oklab path. Any test in `drawbraille_renderer.py` or thinking-chroma
that asserts `assert lerp_color_oklab(a,b,1.0) == b` is brittle. The renderer
itself is fine; the risk is regression tests.
**Fix:** Document this divergence near both helpers (one already does, the
other does not) and add a `# il-…-exempt: oklab does not preserve exact
endpoint` comment so the gate doesn't lure callers into writing strict-equal
tests.

### [HIGH] [ANIM-4] `AnimationClock` failure eviction has off-by-one for evicted handle
**File:** `hermes_cli/tui/animation.py:382-406`
**Problem:** When a subscriber raises 5 times, `tick()` pops the subscriber
and sets `handle.evicted = True`, but the loop is iterating over
`list(self._subscribers.items())` snapshotted at entry. If a *different*
subscriber raised inside this tick and triggered its own eviction, the
control flow proceeds with `continue` after the failure block. The
`_on_evict` callback is invoked while still holding the implicit iteration
position over the snapshot, and any subscriber whose `_on_evict` schedules
new subscriptions will register sub IDs that the current tick won't visit
this round — which is the intended behavior — but the comment / code mixes
"unsubscribe after failure" with "increment failure count" without resetting
`_subscriber_failures` for *partial* successes earlier in the same tick.
**Fix:** Document the contract on `_on_evict` callbacks: "callbacks must not
re-subscribe via the same clock during a tick". Add an explicit assert in
debug builds.

### [HIGH] [ANIM-5] CharacterPacer drains entire backlog past stop() in `_tick`
**File:** `hermes_cli/tui/character_pacer.py:134-186`
**Problem:** `_tick` reads `now = self._clock()`. If `_reveal_failure_count`
reaches 3 inside the `try`, `self.stop()` runs which sets `self._timer = None`
and clears the timer. But after the except branch returns, the code continues
to `self._next_emit_at += len(batch) * interval` (line 182) and the implicit
"call again" path is gone — fine — but `self._buf` is not cleared, so any
subsequent `feed()` call after the 3-strike stop will re-arm the timer via
`_start_timer()`. That re-arm path silently re-pacing dead state is exactly
what the 3-strike circuit-breaker was meant to prevent.
**Fix:** After the 3-strike `self.stop()`, also clear `self._buf` and set a
permanent `self._dead = True` flag that `feed()` checks before re-arming.

### [HIGH] [ANIM-6] SDF baker race — `_baker.get(ch)` can KeyError between bake completion and engine swap
**File:** `hermes_cli/tui/sdf_morph.py:115-119`, `:115-119` + `:300-318`
**Problem:** `SDFBaker.bake()` builds `new_cache` and swaps atomically (good,
per SKN4-9), but `get(ch)` does `return cache[ch]`. If the engine is
constructed with `text="HERMES"` and `_advance_state` advances `s.char_a` to
'E' BEFORE the baker has rebaked after a text change (e.g. via dynamic
`_TOOL_SDF_LABELS` swap mid-frame), `get(s.char_a)` raises `KeyError`. The
TUI surface around this is `next_frame` returning `""` on `ready.is_set() ==
False`, but once `ready` flips true the lookup is unguarded.
**Fix:** Change `get()` to `cache.get(ch)` and return a transparent
fallback (empty SDF / zeros array) so the engine yields a blank frame rather
than crashing the overlay's `_tick`, which would trip the engine-failsafe
counter.

### [HIGH] [ANIM-7] `TTEWidget` worker swallows exception then sets `done_event` — caller blocks
**File:** `hermes_cli/tui/widgets/tte_widget.py:84-111`
**Problem:** Worker wraps the body in `try/except Exception → log` (good), but
the `finally` clause sets `done_event.set()`. Failure case: if
`safe_call_from_thread` blocks because the app has been torn down between the
`is_mounted` check and the call, the loop exits via exception → `done_event`
is set → caller (e.g. `await done_event.wait()` in startup sequence) returns
treating the animation as complete. Visually this manifests as a missing
banner. The log message is `_log.warning("TTEWidget animation error",
exc_info=True)` — not loud enough; this is a startup correctness path.
**Fix:** Log at `_log.exception` and surface a sentinel (e.g.
`done_event._failed = True`) so the caller can distinguish "completed
normally" from "torn down mid-flight".

### [MEDIUM] [ANIM-8] `tte_runner.iter_frames` swallows `_get_tte_module` failure on `terminaltexteffects.utils.graphics`
**File:** `hermes_cli/tui/tte_runner.py:160-165`
**Problem:** Failure to import `graphics` sets `color_cls = None` and
`color_mod = None`, but only the `_log.debug` is emitted. Subsequent
`_apply_skin_gradient` is skipped silently when `color_cls is None` (line
192), so the TTE plays in default colors — no user-visible warning, no
guidance. The startup user sees an un-themed animation and assumes a skin
bug.
**Fix:** Promote to `_log.warning` with `exc_info=True`. Add a hint to flash
or notify in the calling `play()` path when this branch is taken.

### [MEDIUM] [ANIM-9] `tte_runner._apply_effect_params` swallows `OSError` not in `_coerce_effect_param` whitelist
**File:** `hermes_cli/tui/tte_runner.py:315-318`
**Problem:** Catches `(TypeError, ValueError)` only. If `_coerce_effect_param`
raises something else (e.g. `AttributeError` for a missing enum member during
TTE library upgrade), the exception propagates and aborts the loop midway
through param application, leaving the effect with a partial config.
**Fix:** Either broaden to `Exception` with explicit `exc_info=True` and
"continue" semantics, or wrap each `setattr(cfg, key, value)` to never break
the loop on a single bad param.

### [MEDIUM] [ANIM-10] `_tte_cache` chmod swallowed without flag
**File:** `hermes_cli/tui/_tte_cache.py:165-168`
**Problem:** chmod failure is logged at debug and silently continues. Cache
file may be created with default umask (often 0644), so other users on a
shared system can read cached frames. Not a secret, but the inline comment
"restrict to owner-only" is a promise the code doesn't keep on failure. Spec
38 / 31 procedural rule: contracts must hold.
**Fix:** On chmod failure, unlink the freshly-written file. A non-restricted
cache file is worse than no cache file for users who set `umask 022`.

### [MEDIUM] [ANIM-11] `AnimOrchestrator.get_carousel_engine` ambient guard bypasses on_phase_signal cache
**File:** `hermes_cli/tui/anim_orchestrator.py:260-269`
**Problem:** The ambient guard returns the current engine instance directly
when `visibility == "ambient"`, without consulting `_carousel_crossfade`. If
a crossfade was installed by `on_phase_signal()` and the overlay then
transitioned to ambient before the crossfade completed, the crossfade is
orphaned — never advanced, never freed (held by `self._carousel_crossfade`),
and a subsequent `transition_to_active()` will install a NEW crossfade
overwriting the orphan, losing the visual transition that was promised.
**Fix:** Before the ambient early-return, check
`if self._carousel_crossfade is not None and
self._carousel_crossfade.progress < 1.0: self._carousel_crossfade = None`.

### [MEDIUM] [ANIM-12] `DrawbrailleOverlay.on_resize` does not re-init carousel cells
**File:** `hermes_cli/tui/drawbraille_overlay.py:601-611`
**Problem:** `on_resize` updates `_anim_params.width/height` but does not
call `_apply_layout()`. The overlay's CSS-driven `styles.offset` and
`styles.width/height` (set in `_apply_layout`) become stale after a terminal
resize. The next paint shows the engine drawing into the new params extent
while the widget itself is still anchored at the old offset — visual jump.
**Fix:** Call `self._apply_layout()` at end of `on_resize`.

### [MEDIUM] [ANIM-13] `_thinking_shimmer` triangular-wave shows truncated peak
**File:** `hermes_cli/tui/streaming_microcopy.py:75-86`
**Problem:** STR-5 comment promises `factor == 1.0 at peak`. The math: `raw =
(t + i/N) * 2; factor = raw % 2.0; if factor > 1.0: factor = 2 - factor`. For
`t` in `[0, 2)` and `i in [0, N-1]`, `raw` ranges up to `(2 + (N-1)/N) * 2 ≈
3.998`. After `% 2`, then fold — the peak is hit only when `(t + i/N) * 2`
lands exactly on `1.0` for some integer multiple. Per
`feedback_lerp_color_exact_endpoint.md`, treating "factor reaches 1.0" as a
strict assertion is brittle; the loop integer `i` and float `t` mean the
peak is almost-never bit-exact. The test surface that asserts color == pure
`accent` will be flaky.
**Fix:** Document explicitly that `factor == 1.0` may be reached only at
specific phase offsets; assert |result - accent| < channel_delta instead.

### [MEDIUM] [ANIM-14] `sdf_splash.run_sdf_splash` does not restore terminal title / mouse mode
**File:** `hermes_cli/tui/sdf_splash.py:88-107`
**Problem:** Writes `\x1b[?25l\x1b[2J\x1b[H` on entry and `\x1b[?25h\x1b[2J\x1b[H`
in `finally` — only cursor visibility + screen clear. Many terminals enter
the splash with alt-screen mode (xterm `\x1b[?1049h`) or mouse modes
inherited from a prior aborted Textual session. If the splash runs after a
crash, the user's terminal might be left with stale alt-screen state because
the splash neither pushes nor pops it.
**Fix:** Either also write `\x1b[?1049h` at start / `\x1b[?1049l` at end, or
explicitly document that splash assumes a normal-screen terminal (and add a
TTY-state sniff to back out if not).

### [MEDIUM] [ANIM-15] `osc_progress._tmux_wrap` doubles BEL but BEL is not ESC
**File:** `hermes_cli/tui/osc_progress.py:43-48`
**Problem:** Comment says "Double embedded ESC bytes per tmux passthrough
spec" — correct, but the `_OSC_PROGRESS_START = b"\x1b]9;4;3;\x07"` ends in
BEL (`\x07`), not `ESC \\`. tmux passthrough is fine with that terminator,
but `b"\x1bPtmux;" + inner + b"\x1b\\"` introduces a new ESC `\\` that ALSO
needs to be considered: the inner sequence has been doubled, but the
*outer* DCS terminator is unguarded. The outer-vs-inner contract is held in
this case (only the inner ESC is doubled), but if a future caller passes a
sequence with embedded BEL, tmux may forward it ambiguously.
**Fix:** Add a sanity check on `seq` that rejects embedded `\x07` followed
by data, and document the BEL-vs-ESC-\\\\ terminator choice.

### [LOW] [ANIM-16] `Tooltip.render` returns plain str — no Rich markup support
**File:** `hermes_cli/tui/tooltip.py:37-38`
**Problem:** Constructor accepts `text: str` and renders it verbatim.
TooltipMixin docs `_tooltip_text = "Hover hint"` as "Rich markup supported"
in many places, but `_NoLinksStatic`-style auto-link disabling and markup
parsing are NOT enabled here. Markup in tooltip text is rendered as
literal characters.
**Fix:** Either wrap in `Static(text, markup=True)` semantics, or document
tooltip text is plain only.

### [LOW] [ANIM-17] `desktop_notify._last_fired` dict can grow unbounded across long sessions
**File:** `hermes_cli/tui/desktop_notify.py:35-74`
**Problem:** Cap at 64 (`_MAX_TRACKED`) with a sweep at len >= 32. The sweep
removes entries older than `_DEDUP_WINDOW_S = 10s` then trims excess. For a
session that emits 1000s of unique (title, body) notifications with rapid
fire (< 10s apart), the dict stays at the 64 cap and the linear scans on
every notify become measurable.
**Fix:** Use an `OrderedDict` and drop oldest on insert instead of scanning.

### [LOW] [ANIM-18] `_get_sine_table` warns once per period — `_warned_sine_periods` is a process global
**File:** `hermes_cli/tui/animation.py:110-137`
**Problem:** Cross-test pollution: a test that triggers period > 360 sets
`_warned_sine_periods.add(period)`. A subsequent test that asserts the
warning fires gets a silent pass because the set persists. SKN3-9 registers
`_warned_sine_periods.clear` as a skin-swap consumer (line 160) — but only
on skin swap, not on test teardown.
**Fix:** Add a `pytest` fixture that clears `_warned_sine_periods` between
tests; or document the cross-test bleed.

### [LOW] [ANIM-19] `osc52.write` truncation drops trailing codepoint silently
**File:** `hermes_cli/tui/osc52.py:67-86`
**Problem:** Encodes with `errors="replace"`, then slices at `_MAX_RAW_BYTES`,
then re-decodes with `errors="ignore"` to drop a partial codepoint. The
return reports `truncated=True` with byte-count truncation; OK. But the
warning message "OSC 52 payload truncated: N bytes → M (terminal base64 cap)"
hints at a base64 limit, not a per-codepoint loss — a user trying to copy
exactly 50_001 bytes will see "truncated" without knowing that the final
character is also lost.
**Fix:** Word the warning as "truncated to N bytes; trailing characters
dropped to preserve valid UTF-8 boundary".

---

## Overlays

### [HIGH] [OVL-1] `InterruptOverlay._activate` calls `_capture_focus_caller` AFTER `display = True` + class add
**File:** `hermes_cli/tui/overlays/interrupt.py:393-418`
**Problem:** Sequence: `add_class("--visible")` → `display = True` → urgency
classes → border title → `current_kind = payload.kind` → THEN
`self._capture_focus_caller()` → `push_modal(self)` → `_render_current()`.
By the time `_capture_focus_caller` reads `self.app.focused`, Textual may
have shifted focus to the now-visible overlay (especially with the modal
layer), so the captured "caller" is the overlay itself or a child Input
that just got auto-focus. On dismiss the focus restore goes to the wrong
widget.
**Fix:** Call `self._capture_focus_caller()` FIRST, BEFORE the visibility
mutations. The `present()` entry point reads `self._current_payload is None`
at the top; capturing caller there at entry is cleaner.

### [HIGH] [OVL-2] `ContextMenu.dismiss_overlay` increments `_show_token` but `show()` already invalidated by guard
**File:** `hermes_cli/tui/context_menu.py:213-301`, `:314-343`
**Problem:** `show()` increments `_show_token` at line 227 and checks it at
269 and 291. `dismiss_overlay` increments again at line 324 ("invalidate any
in-flight show()"). But the third check in `show()` (after `await
self.mount(...)`) is at line 291, after which the visible/focused side
effects (`add_class("--visible")`, `self.focus()`) run unconditionally. If
`dismiss_overlay` fires between line 291 and line 301, the menu is mounted
+ visible + focused while `_show_token` has been bumped — the subsequent
on_blur dismiss will fire `_show_token += 1` again and call `pop_modal` on
a stack frame that the bump already invalidated. Net effect: pop_modal
underflow → guarded by AttributeError swallow → silent failure to restore
focus.
**Fix:** After line 301 (`self.focus()`), check `self._show_token == my_token`
one more time and tear down if mismatched.

### [HIGH] [OVL-3] `BrowseMinimap.on_mount` does NOT chain ModalOverlayMixin or call super
**File:** `hermes_cli/tui/browse_minimap.py:49-77`
**Problem:** Decorator `il-super-chain-1-exempt` claims "leaf widget; parent
has no on_mount/on_unmount to chain". Correct for Widget base. But it also
DOES subscribe `self.watch(output, "scroll_y", ...)` and registers a skin
callback — both must be torn down on unmount or they leak. There is no
`on_unmount` defined.
**Fix:** Add `on_unmount` that unregisters the skin callback
(`unregister_skin_callback`) and cancels the watch subscription (assignment
to local handle or via `self.watch(...).stop()`).

### [HIGH] [OVL-4] `ReferenceModal` family: every subclass redeclares `Binding("escape", "dismiss", ...)` — but mixin Esc fires `action_dismiss_modal`
**File:** `hermes_cli/tui/overlays/reference.py:71-76, 175-, 282-, 570-, 664-`
**Problem:** The mixin `BINDINGS` binds Esc to `action_dismiss_modal` →
`dismiss_overlay`. Subclasses redeclare Esc to `dismiss` (a different
action). Both bindings co-exist — Textual's BINDINGS dispatch resolves which
fires by priority, with subclass winning by recency. But the comment at line
71 reads "MUST redeclare Binding... Textual does not flatten mixin
BINDINGS" — that's only true for non-DOMNode mixins. `ModalOverlayMixin`
inherits from no DOM base, so its BINDINGS ARE indeed invisible. The
subclass `dismiss` action exists and matches, so the function works. But:
the diverging action names (`dismiss` vs `dismiss_modal` vs `dismiss_overlay`
vs `dismiss_picker`) across overlays create inconsistent tooltips and make
the audit comment in `_modal_mixin.py:174-180` ("three names by design")
load-bearing — easy to break.
**Fix:** Audit chore — pick one canonical action, alias others to it via
`action_*` shims. Already partly done; finish unification.

### [MEDIUM] [OVL-5] `MinSizeBackdrop.dismiss_overlay = pass` swallows pop_modal
**File:** `hermes_cli/tui/min_size_overlay.py:99-103`
**Problem:** Overrides `dismiss_overlay()` to `pass` (intentional — user
must resize) and `action_dismiss_modal()` to `pass` (CMO5-15). But the
underlying `ModalOverlayMixin.on_unmount` STILL runs `app.pop_modal(self)`
on widget removal. If `_evaluate_min_size_overlay` removes the backdrop
while the user has another modal stacked above it (rare but possible), the
mixin pops the backdrop while it's not the top of the stack, leaving the
top modal's pop_modal call unbalanced.
**Fix:** Document that `_evaluate_min_size_overlay` is the ONLY removal
path and assert backdrop is at stack top before remove. Or use a
`stack.remove(self)`-style targeted removal rather than `pop()`.

### [MEDIUM] [OVL-6] `InterruptOverlay._stop_countdown_timer` deregister NOT through ManagedTimerMixin
**File:** `hermes_cli/tui/overlays/interrupt.py:217-234, 459-465, 535-551, 1106-1115`
**Problem:** Three independent timers: `_countdown_timer`,
`_dismiss_timer`, `_confirm_destructive_timer`. Each is stored on
`self.*` and stopped via `try: t.stop()`. None registered with
`ManagedTimerMixin`. On `_teardown_current` they are stopped (good); on
widget removal — InterruptOverlay is permanent, so `on_unmount` does NOT
fire — these timers must be stopped before remove. If the App ever
implements graceful removal (e.g. session reset), no chokepoint catches
all three.
**Fix:** Either inherit `ManagedTimerMixin` and register each timer via
`_register_timer`, or add a single `_stop_all_timers()` helper that the
present/teardown contract enforces.

### [MEDIUM] [OVL-7] `InterruptOverlay.on_blur` masks sudo/secret without resetting `_unmasked`
**File:** `hermes_cli/tui/overlays/interrupt.py:832-843`
**Problem:** On blur for SUDO/SECRET, the input is forced `password=True`
and `_unmasked = False`. But the `--unmasked` class is also removed.
Sequence: user presses Alt+P (unmask), focus drifts (e.g. mouse-click on
diff), `_unmasked` resets to False but the visible value of the Input is
already showing characters from the previous keystroke. There's no
synchronous refresh, so the typed characters render visible for one frame
before the password setter applies.
**Fix:** Force `inp.refresh()` after `inp.password = True` so the password
mask paints immediately.

### [MEDIUM] [OVL-8] `ContextMenu.on_unmount` is `pass` — leaks watchers if app is recreating context menus
**File:** `hermes_cli/tui/context_menu.py:161-164`
**Problem:** Comment claims "Permanent widget: never removed from DOM." But
the class definition does not enforce this — a test or future refactor
could mount a fresh ContextMenu and the `pass` on_unmount drops the
mixin's pop_modal + focus-restore chain silently.
**Fix:** Either assert in `__init__` that the App only has one
ContextMenu (`assert not self.app.query(ContextMenu)`), or call
`super(ModalOverlayMixin, self).on_unmount()` to walk past the mixin but
not skip Widget base.

### [MEDIUM] [OVL-9] `TooltipMixin._show_tooltip` swallows DuplicateIds without zero state
**File:** `hermes_cli/tui/tooltip.py:113-119`
**Problem:** `screen.mount(t)` failure path sets `self._tooltip_widget =
None` but the freshly-created `t` instance is now an orphan — not in DOM,
not stoppable, and not garbage-collected if the parent (mixin host) holds
the only reference. Pattern: timer fires, mount fails, `_tooltip_widget =
None`, mouse leaves → `_dismiss_tooltip` no-op (None), the orphan stays
until parent dies.
**Fix:** Already minor (Tooltip has no timers itself) — but consider
explicit `t.remove()` before clearing. Or skip `self.app.screen.mount` for
this codepath if mount has failed once recently.

### [MEDIUM] [OVL-10] `InterruptOverlay._render_approval` uses CopyableRichLog with `wrap=False` but no horizontal scroll hint when not long
**File:** `hermes_cli/tui/overlays/interrupt.py:691-742`
**Problem:** B-1 conditionally adds `--scrollable` and `--diff-hint-visible`
when `total_lines > 16`. A diff with 5 lines but very long lines (e.g.
minified JSON) has no wrap, no scroll hint visible, and the user cannot
discover horizontal scroll exists. The contract gates only on line count,
not on rendered width.
**Fix:** Also check max line length against `self.content_size.width`
and show the hint when either dimension exceeds the viewport.

### [LOW] [OVL-11] `_modal_mixin._capture_focus_caller` catches bare Exception with debug-only log
**File:** `hermes_cli/tui/overlays/_modal_mixin.py:72-79`
**Problem:** Per CLAUDE.md rule "Every except block must… have explicit
comment". The comment exists ("app not yet attached") but the level is
debug — if `app.focused` raises mid-session for an unexpected reason (e.g.
NoActiveAppError due to test parallelism), the failure is invisible at the
default log level.
**Fix:** Promote to `_log.debug` with explicit guard on
`NoActiveAppError`/`AttributeError`; re-raise everything else.

### [LOW] [OVL-12] `BrowseService.clear_browse_pips` uses query select on `.--has-pip` — no anchor type filter
**File:** `hermes_cli/tui/services/browse.py:339-362`
**Problem:** Iterates `app.query(".--has-pip")` and removes 6 CSS classes
unconditionally. If a future feature adds a pip class with a different
prefix that happens to be set on the same widget, this method silently
strips it. Adjacent-write hazard.
**Fix:** Either iterate the typed anchor list and remove targeted classes,
or document that `.--has-pip` is the canonical "any pip" marker and any
new pip CSS class must be added to this remove list.

### [LOW] [OVL-13] `ContextMenu.show` mounts widgets via async `await self.mount` but `_apply_selection` not refreshed after second token check
**File:** `hermes_cli/tui/context_menu.py:268-301`
**Problem:** After `await self.mount(*new_widgets)`, the token check at 291
returns early without resetting `_selected_index` or applying the selection.
The next `show()` call increments token + sees `_selected_index = -1` from
init or from prior dismiss — usually fine, but the lack of explicit reset
means a stale `_selected_index` from a previous menu could persist.
**Fix:** Always reset `_selected_index = -1` after `await self.mount`, even
on token-mismatch teardown.

### [LOW] [OVL-14] `SkillPickerOverlay.on_mount` calls `super().on_mount()` which is `ModalOverlayMixin.on_mount` — captures focus, but Mixin already captured in `__init__`?
**File:** `hermes_cli/tui/overlays/skill_picker.py:148-169`
**Problem:** Ephemeral overlay — relies on default `_push_modal_on_mount =
True`. `super().on_mount()` captures focus caller + pushes modal. Then
immediately `self.query_one("#picker-filter", Input).focus()` steals focus
to the input. The captured caller is whoever had focus BEFORE the overlay
mounted — which is HermesInput. On dismiss, focus restores to HermesInput
— correct. No bug, but the comment "ModalOverlayMixin: capture caller,
push_modal, add --modal" should be elevated since this is the only place
in the codebase that relies on the default mount-time capture path. A
future refactor that flips `_push_modal_on_mount = False` here will
silently break focus restore.
**Fix:** Add an assertion or comment block warning future maintainers.

---

## Notable strengths

- `ManagedTimerMixin` (`managed_timer_mixin.py`) enforces MRO ordering via
  `__init_subclass__` and treats `_stop_all_managed` as idempotent — a clean
  contract that most widgets adopt.
- `TimerHandle` (`_timer_handle.py`) explicit thread-discipline assert
  (RuntimeError, not bare assert) and the `context()` form is well-designed.
- `AnimationClock` failure tracking with 5-strike eviction + `_on_evict`
  callback is a robust circuit breaker (modulo ANIM-4 nuance).
- `_modal_mixin.py` `_push_modal_on_mount = False` opt-out for permanent
  widgets correctly addresses the memory `project_startup_input_blocking_fix`
  issue.
- `DrawbrailleOverlay._tick` `try/finally` on `params.t += params.dt`
  (APR-1) is exactly right — engine flakes don't desync the time axis.
- `AnimOrchestrator._make_engine` (SKN4-4) factory consolidation prevents
  `on_mount` skip on ambient / carousel / fallback paths.
- `CharacterPacer` weakref.proxy on `_app` (THR2-16) prevents owner-GC
  leaks; fallback to strong ref for MagicMock is correct.
- `BrowseService.rebuild_browse_anchors` thorough handling of unmounted
  / collapsed / unavailable widget anchors with targeted exception classes.
- `osc52.write` UTF-8 boundary-safe truncation with errors="ignore" on
  re-decode (avoids producing invalid sequences at the cut point).
- `_tte_cache` atomic-rename via tmp file + GC for orphan tmps + format
  version key — correct cache invalidation discipline.
- `InterruptOverlay` C-1 preempt resume (`_remaining_on_preempt`) and G-1
  enter-blocked-until guard (250ms after replace) are subtle but correct
  race protections.
