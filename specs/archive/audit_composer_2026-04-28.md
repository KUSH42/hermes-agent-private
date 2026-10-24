# UX Audit G — Composer Surface

**Status:** IMPLEMENTED (2026-04-28)
**Concept:** `docs/composer-concept.md` v1.0 (APPROVED 2026-04-28)
**Date:** 2026-04-28
**Branch under audit:** `feat/textual-migration`
**Implementation evidence:** primary commit `1eabbdfab` (composer surface audit fixes); residue + closure session adds NEW-M2 cleanup, three uncommented swallows in `widget.py` (409, 575, 782), and `_autocomplete.py:84` skill-picker fallback flash swallow. Specs 7 (drive-by L-items) and 8 (frame-shape refactor G-X-H1) deferred by design. Verification: `tests/tui/test_composer_invariants.py` 17/17 pass; broader composer test set 129/129 pass. Status walk and closure addendum: `audit_composer_2026-04-28-status.md`.
**Scope:** the prompt-entry surface — chevron, TextArea, ghost suggestion, legend bar, completion overlay, app-level relays.

This is a discovery audit document. Each spec reference in fix scopes ("one small spec", "one spec") refers to a child spec to be written and implemented separately. The IMPLEMENTED transition on this audit document is reached when all child specs are merged. The implementation order section names the child specs and their sequencing.

This audit maps the live code in `hermes_cli/tui/input/`, `hermes_cli/tui/widgets/input_legend_bar.py`, the completion overlay module set, and app-level relays against the MODE × KIND × ASSIST frame established by the concept. Findings are grouped by axis, then by a Cross-axis section, then by New findings the concept did not predict. Drift items §1..§16 from the concept are explicitly Confirmed / Refined / N-A at the end.

Severity key: **HIGH** = contract violation (channel redundancy, axis precedence, axis-bus ordering, undocumented exception swallow per project CLAUDE.md). **MED** = drift confirmed in code with concrete fix locus, or latent contract violation that triggers under specific input. **LOW** = cosmetic / vocabulary / typing issue with no behavioral impact.

---

## MODE axis

### G-MODE-H1 — `--locked` CSS class is decoupled from `disabled`, breaking MODE redundancy under the partial-lock path
- **Severity:** HIGH
- **Files:** `hermes_cli/tui/input/widget.py:213-225`, `widget.py:652-662`
- **Observed:** `_set_input_locked(True)` adds the `--locked` class and re-runs `_refresh_placeholder()` but does *not* set `self.disabled = True`. `_compute_mode()` resolves `LOCKED` solely from `self.disabled` (line 654). With the setter alone the composite is `--locked` CSS on, MODE = NORMAL/BASH/etc., chevron unchanged (`❯`/`$`/…), placeholder still IDLE/BASH (because `_refresh_placeholder()`'s LOCKED branch at line 198 also gates on `self.disabled`).
- **Contract:** concept §MODE axis pins `LOCKED` to three signals — `--locked` CSS + `⊘` chevron + locked placeholder. Concept §Channels redundancy contract requires every signal to ride **at least two** channels. Under a setter-only call the lock is carried on **one** channel (the CSS class). Concept drift §2 names the decoupling as drift but the concept's redundancy contract elevates it to a contract violation when the partial path is used.
- **Fix scope:** **Option (a) chosen** — make `_set_input_locked()` flip `self.disabled`. Implementation contract:
  - Guard against double-lock: add `if locked and self._locked: return` (and `if not locked and not self._locked: return`) at the top of the setter to make it idempotent on repeated calls. Track lock state in a `self._locked: bool = False` field.
  - On `locked=True`: stash current `disabled` state as `self._pre_lock_disabled = self.disabled`; set `self.disabled = True`; set `self._locked = True`.
  - On `locked=False`: restore `self.disabled = self._pre_lock_disabled`; set `self._locked = False`.
  - Drop the redundant `_compute_mode()` call at line 223 (it fires via the `disabled` reactive watcher).
  - Update the docstring at `widget.py:214` which currently says "Does NOT set self.disabled" — it will now set/restore it.
  - **`__init__` requirement:** declare `self._pre_lock_disabled: bool = False` and `self._locked: bool = False` in `HermesInput.__init__()` (or the mixin's init-equivalent) so that an unlock call before any lock call does not raise `AttributeError`.
  Rationale: `disabled` is Textual's canonical focus-blocking property; duplicating mode-resolution logic in `has_class()` (option b) creates two sources of truth. The stash/restore pattern handles the case where `disabled` was externally set before `_set_input_locked` was called. The idempotency guard makes double-lock safe. Document the chosen contract in concept drift §2 close-out. One child spec, ~2 file edits + named tests below.
- **Named tests:**
  - `test_set_input_locked_without_disabled_resolves_locked_mode` — call `_set_input_locked(True)` on widget with `disabled=False`; assert `_compute_mode()` returns `InputMode.LOCKED`
  - `test_set_input_locked_fires_placeholder_rewrite_to_locked_text` — call `_set_input_locked(True)`; assert placeholder text contains `⊘` locked sentinel (not IDLE/BASH text)
  - `test_locked_mode_yields_locked_chevron_glyph` — with `_set_input_locked(True)`, assert `_CHEVRON_GLYPHS[_compute_mode()]` equals `⊘`
  - `test_unlock_restores_prior_disabled_state` — set widget `disabled=True`; call `_set_input_locked(True)` then `_set_input_locked(False)`; assert `self.disabled == True` (prior state restored, not unconditionally cleared)
  - `test_unlock_resolves_normal_mode` — call `_set_input_locked(True)` then `_set_input_locked(False)` on widget with `disabled=False`; assert `_compute_mode()` returns `InputMode.NORMAL`
  - `test_double_lock_is_idempotent` — call `_set_input_locked(True)` twice; assert `_pre_lock_disabled` is not overwritten by the second call (i.e. stash retains the original pre-lock value, not `True`)
  - `test_set_input_locked_false_when_already_unlocked_does_not_raise` — on a freshly constructed widget (never locked); call `_set_input_locked(False)`; assert no `AttributeError` raised (verifies `_pre_lock_disabled` and `_locked` are declared in `__init__` with defaults)

### G-MODE-H2 — `_compute_mode()` swallow without comment
- **Severity:** HIGH
- **File:** `hermes_cli/tui/input/widget.py:222-225`
- **Observed:** `try: self._mode = self._compute_mode() except Exception: pass` — no logger call, no justifying comment.
- **Contract:** project CLAUDE.md §Exception handling requires every `except` block to either re-raise, log with `exc_info=True`, or carry an explicit comment.
- **Fix scope:** narrow to `AttributeError` (only plausible failure is attribute access during partial mount) and add `_log.debug("_compute_mode partial-mount: %s", exc, exc_info=True)` plus a one-line comment naming the cause. Same pattern needed in `_path_completion.py:62-64` and `:82-84`. Bundled into the exception-hygiene child spec with G-MODE-H3, G-KIND-H1, G-KIND-H2, G-ASSIST-H1.
- **Named tests:**
  - `test_compute_mode_swallow_logs_debug_on_attribute_error` — patch `_compute_mode` to raise `AttributeError`; assert `_log.debug` called with `exc_info=True`
  - `test_compute_mode_swallow_does_not_propagate_to_caller` — patch `_compute_mode` to raise `AttributeError`; assert no exception escapes the try block at the call site

### G-MODE-H3 — `_sync_legend_to_mode()` swallow without comment
- **Severity:** HIGH
- **File:** `hermes_cli/tui/input/widget.py:692-693`
- **Observed:** `except Exception: pass` after a chain of operations: `import InputLegendBar`, `query_one`, `show_legend`/`hide_legend`. The sibling `_sync_chevron_to_mode()` swallow at line 676 has an explicit comment justifying it; this one does not.
- **Contract:** same project rule as G-MODE-H2.
- **Fix scope:** narrow outer to `NoMatches` for the `query_one` path (legend bar absent during early mount) with `_log.debug(..., exc_info=True)`; widen to `except Exception as exc: _log.debug(..., exc_info=True)` for anything broader. Add the justifying comment matching `_sync_chevron_to_mode`'s pattern.
- **Named tests:**
  - `test_sync_legend_swallow_logs_debug_when_query_one_raises_no_matches` — patch `query_one` to raise `NoMatches`; assert `_log.debug` called
  - `test_sync_legend_swallow_logs_debug_on_unexpected_error` — patch `query_one` to raise `RuntimeError`; assert `_log.debug(..., exc_info=True)` called (not silent pass)

### G-MODE-M1 — REV_SEARCH host-widget visual signal lives on the chevron only
- **Severity:** MED (drift §6 confirmed; not a contract break by the strict ≥2-channel reading because chevron carries both glyph and visual)
- **Files:** `widget.py:35-48` (`_CHEVRON_GLYPHS`/`_CHEVRON_VAR`), `widget.py:569` (no `--rev-search` class set anywhere), `hermes.tcss:343-372` (no `--rev-search` rule)
- **Observed:** there is no `--rev-search` host CSS class. The host TextArea border, background, and outline are identical to NORMAL. The only REV_SEARCH-specific visual is the chevron color via `_CHEVRON_VAR[REV_SEARCH] = "chevron-rev-search"` and the chevron glyph `⟲`. Plus the placeholder text "reverse-i-search: <query>_" via `_idle_placeholder` rewrite (a11y channel).
- **Contract:** concept §Channels redundancy table credits the chevron with both glyph and visual; technically passes ≥2. But concept drift §6 calls the redundancy "thin" and high-risk in low-vision configurations, and the host-widget surface stays mute.
- **Fix scope:** add `--rev-search` host class toggle in the same place `_rev_mode` is set/cleared (`_history.py:138, 189`). For the TCSS rule: **do not introduce a new skin token** while UX Audit A's `$*-accent` surface is still frozen (A4 opacity tier rule). Instead, declare a `--rev-search` rule in `hermes.tcss` next to lines 361-370 using `$text-muted` at 30% opacity as a placeholder left border-side (chosen as a de-emphasis token that does not conflict with Spec A's `$*-accent` surface). Add `# TODO(post-A-freeze): replace with $rev-search-accent per A4 tier rule`. After Spec A → IMPLEMENTED, replace with the proper token. This approach respects the freeze and still closes the structural gap.
- **Named tests:**
  - `test_rev_mode_entry_adds_rev_search_class` — call rev-search entry path; assert `widget.has_class("--rev-search")`
  - `test_rev_mode_exit_removes_rev_search_class` — enter then exit rev-search; assert `not widget.has_class("--rev-search")`

### G-MODE-M2 — BASH triggers on any leading `!` after `lstrip()`
- **Severity:** MED (drift §9 confirmed)
- **File:** `hermes_cli/tui/input/widget.py:569` (predicate `self.text.lstrip().startswith("!")`)
- **Observed:** pasting `!important note` or typing `   !foo` flips the host into `--bash-mode`, recolors chevron to `$`, swaps placeholder to shell legend, and silently changes the submission semantics. No confirmation, no escape hatch beyond Ctrl+C or backspace.
- **Contract:** concept §MODE BASH row names `lstrip()` as deliberate. Drift §9 flags the breadth of the predicate.
- **Fix scope:** **Option chosen: `self.text.startswith("!")`** (no lstrip). Rationale: simplest, most predictable — `!` must be the literal first character; leading whitespace is common in multi-line pastes and should not trigger BASH mode. Gate owner: composer (widget.py predicate at line 569). Add a one-shot HINT_FLASH "shell mode — Ctrl+C to exit" emitted the first time BASH mode activates per session (gate on `self._bash_hint_shown: bool = False`, declared in `HermesInput.__init__()`). Note: history entries already submitted under the current (lstrip) rule are unaffected — MODE is re-derived from current text, not stored entries. Tests: `test_bash_mode_not_triggered_by_leading_space_bang` (pastes `  !foo`, asserts `_compute_mode() != BASH`), `test_bash_mode_triggered_by_leading_bang` (pastes `!foo`, asserts BASH), `test_bash_hint_flash_shown_once_per_session` (enters BASH twice, asserts HINT_FLASH fired only once).

### G-MODE-M3 — `watch__mode()` has no oscillation log
- **Severity:** MED (latent — debugging blocker)
- **File:** `hermes_cli/tui/input/widget.py:664-667`
- **Observed:** `watch__mode(old, new)` immediately fans out to `_sync_chevron_to_mode` and `_sync_legend_to_mode` with no `_log.debug("[MODE] %s → %s", old, new)`. Concept §MODE axis explicitly notes "Mode is reactive but not history-tracked. There is no transition log; debugging mode oscillation requires logging in `watch__mode()`."
- **Contract:** not a hard contract violation; concept calls it out as a known debugging gap.
- **Fix scope:** one debug line in `watch__mode`. Trivial.
- **Named tests:**
  - `test_watch_mode_logs_debug_on_transition` — patch `_log.debug`; set `_mode` to a new `InputMode` value; assert `_log.debug` called with a message containing both the old and new mode names (e.g. `"[MODE]"` in message)

### G-MODE-L1 — `_LEGEND_KEY` has no entry for `InputMode.NORMAL`
- **Severity:** LOW (cosmetic; current behavior is correct)
- **File:** `hermes_cli/tui/input/widget.py:49-54`, `widget.py:684-691`
- **Observed:** `_LEGEND_KEY` lacks NORMAL; `_sync_legend_to_mode()` falls through to the "hide legend unless ghost" branch. The behavior is intentional but the absence of NORMAL is a vocabulary asymmetry the table preamble in concept §MODE does not flag.
- **Fix scope:** add an explicit `InputMode.NORMAL: None` sentinel entry to `_LEGEND_KEY` to make the table dense and self-documenting. No TCSS or concept-doc edit required — the existing fallback behavior is unchanged; this is a vocabulary-only edit that makes the absence intentional rather than accidental.

---

## KIND axis

### G-KIND-H1 — SKILL_INVOKE branch swallows picker-mount exception without comment or logging
- **Severity:** HIGH
- **File:** `hermes_cli/tui/input/_autocomplete.py:71-77`
- **Observed:** `try: self.app._open_skill_picker(...) except Exception: pass`. `_open_skill_picker` (`app.py:2540-2562`) does DOM mounts and reactive writes — failures are not the narrow "picker not mounted" case, they could be CSS errors, `MountError`, etc.
- **Contract:** project CLAUDE.md §Exception handling. Combined with the lack of any inline overlay dismissal here (see G-KIND-M2), a silent failure leaves the user typing `$` with neither overlay nor picker.
- **Fix scope:** `except Exception as exc: _log.exception("skill picker open failed for fragment=%r", trigger.fragment)`. Add a HINT_FLASH "skill picker unavailable" so the user gets feedback rather than silence. Bundled into the exception-hygiene child spec. **Note:** the structural gap named here (no `_hide_completion_overlay()` before picker open) is a separate finding — G-KIND-M2 — and its fix belongs in child spec 4 (ASSIST resolver), not this exception-hygiene spec.
- **Named tests:**
  - `test_skill_invoke_open_failure_logs_exception` — patch `app._open_skill_picker` to raise `MountError`; assert `_log.exception` called with `trigger.fragment` in the log message
  - `test_skill_invoke_open_failure_does_not_propagate_to_autocomplete` — same; assert no exception escapes `_update_autocomplete()`

### G-KIND-H2 — `_flash_hint` swallow without comment in `_show_slash_completions`
- **Severity:** HIGH
- **File:** `hermes_cli/tui/input/_autocomplete.py:129-132`
- **Observed:** `try: self.app._flash_hint(hint, duration) except Exception: pass`. No comment.
- **Contract:** project rule.
- **Fix scope:** narrow to `AttributeError` (test harness without `_flash_hint`) with `_log.debug("flash_hint unavailable: %s", exc, exc_info=True)`. Add a one-line comment: `# AttributeError: test harness or early-mount context without _flash_hint`. Bundled into exception-hygiene child spec.
- **Named tests:**
  - `test_flash_hint_swallow_logs_debug_on_attribute_error` — patch `app._flash_hint` to raise `AttributeError`; assert `_log.debug` called with `exc_info=True`
  - `test_flash_hint_swallow_does_not_propagate` — same; assert no exception escapes `_show_slash_completions()`

### G-KIND-M1 — Early SLASH branch suppression in BASH is coincidental, not gated
- **Severity:** MED (drift §8 confirmed with file:line evidence)
- **File:** `hermes_cli/tui/input/_autocomplete.py:42-43` (the early-branch single-line guard plus `self.value.startswith("/")` predicate)
- **Observed:** the early SLASH dispatch checks `"\n" not in self.value` and `self.value.startswith("/")` — neither consults `_bash_mode` or `InputMode.BASH`. Suppression in BASH works only because BASH gates on `text.lstrip().startswith("!")` — the two predicates cannot both hold for the same first byte. Any future loosening (alternate sigils, paste prepending, trimming-aware SLASH match) reopens the gap silently.
- **Contract:** concept §KIND axis "KIND is partially gated by MODE" and drift §8 ("BASH suppression of SLASH is coincidental, not explicit").
- **Fix scope:** insert `if self._mode is InputMode.BASH: return` as the first statement of the early branch (or, cheaper, gate on `self.has_class("--bash-mode")` to avoid the reactive fetch).
- **Named tests:**
  - `test_slash_dispatch_suppressed_in_bash_mode` — set `widget._mode = InputMode.BASH`; call `_update_autocomplete()` with value `!foo /cmd`; assert `_show_completion_overlay()` not called
  - `test_slash_dispatch_explicit_bash_gate_not_coincidental` — after fix, confirm `if self._mode is InputMode.BASH: return` exists in the early branch via AST; pinning the gate in code, not in coincidence with the `!` predicate

### G-KIND-M2 — SKILL_INVOKE branch does not dismiss any in-flight inline overlay
- **Severity:** MED (drift §1b confirmed; structurally improbable but unguarded)
- **File:** `hermes_cli/tui/input/_autocomplete.py:67-78`
- **Observed:** when KIND transitions to `SKILL_INVOKE` the branch opens (or updates) the skill picker via `app._open_skill_picker(...)` and `return`s. It does not call `_hide_completion_overlay()`. Concept §ASSIST states OVERLAY and PICKER are mutually exclusive but enforced at write-time; no resolver guarantees the invariant on this transition. The path that *would* mount an inline overlay for a `$`-prefixed fragment does not exist today, so coexistence is improbable — but a future change to `detect_context()` or to the dispatch chain that lands an overlay first (e.g. partial fragment resolution) would put both up at once.
- **Contract:** concept §ASSIST mutual exclusion + drift §4 (no central ASSIST resolver) + drift §1b.
- **Fix scope:** add an explicit `self._hide_completion_overlay()` call at the top of the SKILL_INVOKE branch, before the picker open. Cheap, defensive, structurally aligns with mutual-exclusion intent.
- **Named tests:**
  - `test_skill_invoke_hides_completion_overlay_before_picker_open` — set `_completion_overlay_active = True`; trigger SKILL_INVOKE branch; assert `_completion_overlay_active == False` and `_hide_completion_overlay()` was called before `app._open_skill_picker()`

### G-KIND-M3 — `_completion_overlay_visible()` queries DOM on every call, including from `_compute_mode()` on the hot key path
- **Severity:** MED (latent perf; supports drift §1 fix scope)
- **File:** `hermes_cli/tui/input/_path_completion.py:86-90`, called from `widget.py:660` inside `_compute_mode()`
- **Observed:** the predicate does `self.screen.query_one(CompletionOverlay).has_class("--visible")` every invocation. `_compute_mode()` is invoked from `_set_input_locked`, `_show_completion_overlay`, `_hide_completion_overlay`, and on every `watch_text`/keystroke that re-derives `_mode`. On rapid typing this is a per-keystroke DOM scan + class lookup.
- **Contract:** concept drift §1 explicitly names the proper fix as "a `_completion_overlay_active` reactive mirror on `HermesInput` that the predicate already maintains" so the hot-render path does not call `query_one(CompletionOverlay)`.
- **Fix scope:** mirror the `--visible` state on a `_completion_overlay_active: bool = False` instance flag declared on `HermesInput`. Write from `_show_completion_overlay()`/`_hide_completion_overlay()` (the only mutation sites). Declare `_completion_overlay_active: bool = False` in `HermesInput.__init__()`. Replace the body of `_completion_overlay_visible()` in `_path_completion.py` entirely with `return self._completion_overlay_active` — remove the `self.screen.query_one(CompletionOverlay).has_class("--visible")` call entirely; no fallback. Also resolves G-ASSIST-M4 and G-X-M2 in one move. One small spec; ~3 edits.
- **Named tests:**
  - `test_show_completion_overlay_sets_active_flag` — call `_show_completion_overlay()`; assert `widget._completion_overlay_active == True`
  - `test_hide_completion_overlay_clears_active_flag` — call `_hide_completion_overlay()` after show; assert `widget._completion_overlay_active == False`
  - `test_compute_mode_reads_mirror_flag_not_dom` — patch `type(widget).screen` with `PropertyMock` returning a `mock_screen`; set `widget._completion_overlay_active = True` without calling `add_class`; call `_compute_mode()`; assert return value is `InputMode.COMPLETION` **and** `mock_screen.query_one.call_count == 0` (DOM not consulted — proves the flag, not the DOM class, is the source of truth)

### G-KIND-L1 — `CompletionContext` declared in numeric order but documented in semantic order
- **Severity:** LOW
- **File:** `hermes_cli/tui/completion_context.py:33-41`
- **Observed:** enum declares `NONE, SLASH_COMMAND, PATH_REF, NATURAL, PLAIN_PATH_REF, ABSOLUTE_PATH_REF, SLASH_SUBCOMMAND, SKILL_INVOKE`. Concept §KIND axis and §Glossary use `NONE, NATURAL, SLASH_COMMAND, SLASH_SUBCOMMAND, PATH_REF, PLAIN_PATH_REF, ABSOLUTE_PATH_REF, SKILL_INVOKE` and explicitly notes both orders are valid.
- **Fix scope:** none required; concept already calls this out. Logged for completeness.

---

## ASSIST axis

### G-ASSIST-H1 — `suggestion` write sites in `_path_completion.py` and `_history.py` swallow `_compute_mode` failures without comment
- **Severity:** HIGH
- **Files:** `hermes_cli/tui/input/_path_completion.py:62-64, 82-84`; `hermes_cli/tui/input/_history.py` blocks at ~145-148, 151-158, 160-163 (rev-search entry/mode setup), and `_save_to_history` swallow surface
- **Observed:** four+ `try/except Exception: pass` blocks across the ASSIST surface have no comments. The `_path_completion.py` `_compute_mode` swallows are the most consequential — failure leaves the axis bus stale (MODE not refreshed after overlay open/close) while everything downstream renders against the prior mode.
- **Contract:** project CLAUDE.md §Exception handling.
- **Fix scope:** sweep all six (`_path_completion.py:62-64`, `:82-84`; `_autocomplete.py:71-77`, `:129-132`; `widget.py:222-225`, `:692-693`) into a single `composer-exception-hygiene` child spec: narrow each, add `_log.debug(..., exc_info=True)`, and add the justifying comment. Match the EH-A..EH-E sweep template already merged for the tool-block subsystem.
- **Named tests:**
  - `test_path_completion_show_swallow_logs_debug_on_compute_mode_fail` — patch `_compute_mode` to raise `AttributeError` inside `_show_completion_overlay`; assert `_log.debug` called with `exc_info=True`
  - `test_path_completion_hide_swallow_logs_debug_on_compute_mode_fail` — same for `_hide_completion_overlay`
  - `test_history_rev_entry_swallow_logs_debug_on_mode_fail` — patch mode setter in rev-search entry block (~line 145-148); assert `_log.debug` called
  - `test_save_to_history_swallow_logs_debug_on_io_error` — patch the file-write path in `_save_to_history` to raise `OSError`; assert `_log.debug` called with `exc_info=True` (verifies the `_save_to_history` swallow site in `_history.py` is narrowed and logged, not silently swallowed)

### G-ASSIST-M1 — No central ASSIST resolver; mutual exclusion enforced at every write site
- **Severity:** MED (drift §4 confirmed)
- **Files:** `_path_completion.py:56` (overlay-show clears `suggestion`), `_history.py:150` (rev-search clears `suggestion`), `_autocomplete.py:67-78` (SKILL_INVOKE skips overlay-clear — see G-KIND-M2), `widget.py` various
- **Observed:** there is no `_resolve_assist()` function. GHOST/OVERLAY exclusion is enforced by the overlay-show site setting `self.suggestion = ""`. PICKER/OVERLAY exclusion is **not** enforced (G-KIND-M2). HINT_FLASH and ERROR_FLASH coexist with everything because they ride orthogonal channels.
- **Contract:** concept §ASSIST + drift §4. The risk: every new write site must remember to clear competitors. A central resolver would make G-KIND-M2 structurally impossible.
- **Fix scope:** one child spec. Declare `AssistKind` enum in a new module `hermes_cli/tui/input/_assist.py` (keeps it importable by all five owner files without circular imports). Values: `NONE | GHOST | OVERLAY | PICKER` (HINT_FLASH and ERROR_FLASH are orthogonal event channels, not persistent assist states — they are excluded). Add `_resolve_assist(kind: AssistKind, suggestion: str = "") -> None` method on `HermesInput` — the `suggestion` parameter is only used when `kind == AssistKind.GHOST`; it is ignored for all other kinds. Implementation:
  - On `NONE`: clears `self.suggestion = ""`, calls `_hide_completion_overlay()`, dismisses picker if mounted
  - On `GHOST`: clears overlay (`_hide_completion_overlay()`) + dismisses picker, then sets `self.suggestion = suggestion`
  - On `OVERLAY`: sets `self.suggestion = ""`, dismisses picker, calls `_show_completion_overlay()`
  - On `PICKER`: calls `_hide_completion_overlay()`, then calls `app._open_skill_picker()` unconditionally (the picker implementation handles idempotency internally via update-or-mount semantics; `_resolve_assist` does not guard on whether the picker is already mounted)
  Note on vocabulary: HINT_FLASH and ERROR_FLASH are excluded from `AssistKind` because they are transient event channels with no persistent state to resolve, consistent with concept §ASSIST. This diverges from the concept's ASSIST table which lists them — the divergence is intentional; the resolver only manages persistent ASSIST state, not ephemeral channels.
  File edits: (1) `_path_completion.py` overlay-show/hide sites, (2) `_history.py:150` rev-search clear, (3) `_autocomplete.py:67-78` SKILL_INVOKE branch, (4) `_autocomplete.py:56` GHOST accept site, (5) `widget.py` error/draft clear sites. **Prerequisite:** `_completion_overlay_active: bool = False` must already be declared in `HermesInput.__init__()` by child spec 2 (G-KIND-M3) before child spec 4 starts — child spec 4 does not redeclare it. **Merge-conflict note:** spec 4 and spec 6 both touch `widget.py` error/draft-clear sites; spec 4 owns calling `_resolve_assist()` from those sites, spec 6 owns unrelated drift items (G-ASSIST-M7 draft stash, G-MODE-M3 debug log, etc.) — if they land in the same PR, review `widget.py` hunks carefully to avoid one spec's changes clobbering the other. **The two post-migration AST contract tests (`test_suggestion_mutated_only_through_resolve_assist_in_owner_files` and `test_hide_overlay_only_called_from_resolve_assist_in_owner_files`) are owned by this child spec 4 and must be wired in the same PR that completes the migration of all direct `self.suggestion =` assignments and `_hide_completion_overlay()` calls in the owner files. They must not be committed before the migration is complete.** ~15 contract tests total.
- **Named tests (all 15):**
  - `test_resolve_overlay_clears_suggestion` — call `_resolve_assist(AssistKind.OVERLAY)` with `suggestion="foo"`; assert `self.suggestion == ""`
  - `test_resolve_picker_hides_overlay` — set `_completion_overlay_active = True`; call `_resolve_assist(AssistKind.PICKER)`; assert `_completion_overlay_active == False`
  - `test_resolve_ghost_dismisses_picker` — mount a mock picker; call `_resolve_assist(AssistKind.GHOST, suggestion="")`; assert picker.dismiss() called
  - `test_resolve_none_clears_all_three` — set suggestion, `_completion_overlay_active=True`, mounted picker; call `_resolve_assist(AssistKind.NONE)`; assert `suggestion == ""`, `_completion_overlay_active == False`, picker.dismiss() called
  - `test_skill_invoke_branch_uses_resolve_assist_picker` — trigger SKILL_INVOKE; assert `_resolve_assist` called with `AssistKind.PICKER` (not raw `_hide_completion_overlay`)
  - `test_resolve_none_when_nothing_active_is_idempotent` — call `_resolve_assist(AssistKind.NONE)` with no active state; assert no exception raised, no dismiss called
  - `test_resolve_ghost_twice_updates_suggestion` — call `_resolve_assist(AssistKind.GHOST, suggestion="a")`; call `_resolve_assist(AssistKind.GHOST, suggestion="b")`; assert `self.suggestion == "b"` (idempotent on repeat)
  - `test_resolve_overlay_when_overlay_already_visible_is_noop` — `_resolve_assist(AssistKind.OVERLAY)` must include a re-entry guard: `if kind == AssistKind.OVERLAY and self._completion_overlay_active: return`. Test: set `_completion_overlay_active = True`; call `_resolve_assist(AssistKind.OVERLAY)` again; assert `_show_completion_overlay()` was not called a second time
  - `test_resolve_ghost_after_overlay_clears_overlay` — show overlay (`_completion_overlay_active = True`); call `_resolve_assist(AssistKind.GHOST)`; assert `_completion_overlay_active == False`, `_hide_completion_overlay()` called
  - `test_resolve_picker_called_twice_calls_open_picker_twice` — call `_resolve_assist(AssistKind.PICKER)` twice; assert `app._open_skill_picker` called twice (unconditional — idempotency is the picker's responsibility, not the resolver's)
  - `test_resolve_none_with_only_picker_dismisses_picker` — mount picker, no overlay, no suggestion; call `_resolve_assist(AssistKind.NONE)`; assert picker.dismiss() called
  - `test_resolve_none_with_only_suggestion_clears_suggestion` — set `suggestion="foo"`, no overlay, no picker; call `_resolve_assist(AssistKind.NONE)`; assert `suggestion == ""`
  - `test_resolve_overlay_when_picker_open_dismisses_picker` — mount picker; call `_resolve_assist(AssistKind.OVERLAY)`; assert picker.dismiss() called, overlay shown
  - `test_suggestion_mutated_only_through_resolve_assist_in_owner_files` — AST-walk the six owner files (`_path_completion.py`, `_history.py`, `_autocomplete.py:56-78`, `widget.py` relevant sections); assert no `self.suggestion =` assignment appears outside `_resolve_assist()` body in those files (structural gate; excludes callers outside owner files such as test helpers). **Post-migration contract test** — this will fail on unmodified code and must only be wired after all direct `self.suggestion =` assignments in the owner files are migrated through `_resolve_assist()`.
  - `test_hide_overlay_only_called_from_resolve_assist_in_owner_files` — same AST sweep of six owner files; assert `_hide_completion_overlay()` is not called directly from any site in those files other than `_resolve_assist()` itself (action_dismiss_autocomplete and other app-level callers outside owner files are excluded from this gate). **Post-migration contract test** — same caveat as above; must only be run after full migration.

### G-ASSIST-M2 — ERROR_FLASH is suppressed by BASH and LOCKED, mode-conditionally breaking redundancy
- **Severity:** MED (drift §7 confirmed)
- **File:** `hermes_cli/tui/input/widget.py:198-208` (`_refresh_placeholder()` priority chain `disabled > --bash-mode > error_state > idle`)
- **Observed:** if `error_state` is set and the user types `!`, the BASH branch fires first and the `⚠ <snippet>  ·  Esc to clear` placeholder is replaced with shell hint. The error is now carried on **zero** observable channels (no border, no motion, glyph `⚠` is gone with the placeholder, host class `--bash-mode` overrode). LOCKED similarly hides it.
- **Contract:** concept §Channels redundancy contract requires ≥2 channels per signal. Concept drift §7 explicitly names this as mode-conditional redundancy gap.
- **Fix scope:** in-scope for Audit G (this is on `HermesInput`, not ToolHeader which is frozen under Spec C). Add a stable visual channel: toggle a `--error` class on the host `HermesInput` whenever `error_state` is set/cleared, and declare a `--error` TCSS rule (a red left border-side) independent of the placeholder priority chain. The placeholder remains lower-priority than BASH/LOCKED — the border-side provides the second channel that survives any mode override. One small spec, ~3 edits.
- **Named tests:**
  - `test_error_state_adds_error_class_to_host` — set `widget.error_state = True`; assert `widget.has_class("--error")`
  - `test_error_class_survives_bash_mode` — set `widget.error_state = True` then enter BASH mode; assert `widget.has_class("--error")` still (error channel not suppressed by BASH)

### G-ASSIST-M3 — A12 ghost-legend gate one-shot per session, never reset
- **Severity:** MED (drift §5 confirmed)
- **Files:** `hermes_cli/tui/input/widget.py:154` (`_ghost_legend_shown: bool = False`); `_history.py:10-26` (read at line 10, set True at line 14, read again at line 24 with no reset)
- **Observed:** flag flips True on the first GHOST offered; nothing resets it. `clear-history` keystroke (if present) does not re-arm. Surviving across `_load_history()` is intended; surviving across "user has explicitly cleared history" is not.
- **Fix scope:** reset `_ghost_legend_shown = False` in `_load_history()` when the `deduped` list is empty after the dedup pass (i.e. add `if not deduped: self._ghost_legend_shown = False` in the success path, not in the `OSError` branch). Note: there is no existing clear-history user action in the codebase (`grep -n "clear.history\|clear_history"` in `_history.py` finds nothing; the file only appends). If a clear-history feature is added in the future, it must also reset this flag.
- **Named tests:**
  - `test_ghost_legend_shown_resets_on_empty_history_load` — set `_ghost_legend_shown = True`; mock `safe_read_file` (or the `Path.open` call inside `_load_history()`) to return an empty string so `_load_history()` runs and produces an empty deduped list; assert `_ghost_legend_shown == False` after `_load_history()` completes (the actual function must run, not be mocked out)

### G-ASSIST-M4 — COMPLETION mode does not change the placeholder
- **Severity:** MED (drift §1 confirmed)
- **File:** `hermes_cli/tui/input/widget.py:193-208` — priority chain has no COMPLETION tier
- **Observed:** when overlay is up, the underlying mode's placeholder still shows. The user typing `/c` over an empty input sees the IDLE placeholder peeking through the overlay ghosts.
- **Contract:** concept §MODE table COMPLETION row + drift §1. The proper fix requires the `_completion_overlay_active` mirror flag (G-KIND-M3); without it, the placeholder path would have to call `query_one(CompletionOverlay)` on every keystroke.
- **Fix scope:** introduce the mirror flag (G-KIND-M3) first, then add a COMPLETION branch to `_refresh_placeholder()` between BASH and ERROR (concept-driven choice). The branch sets `self.placeholder` to a COMPLETION-specific string (e.g. `"↑↓ select  ·  Tab accept  ·  Esc close"`) when `self._completion_overlay_active == True`. Both changes are paired in **child spec 2** (axis-bus mirror flag spec). G-ASSIST-M4 is NOT part of child spec 6.
- **Named tests:**
  - `test_refresh_placeholder_completion_branch_shows_completion_text` — set `widget._completion_overlay_active = True`; call `_refresh_placeholder()`; assert `widget.placeholder != widget._idle_placeholder` (COMPLETION branch ran, not IDLE)
  - `test_refresh_placeholder_completion_branch_does_not_show_bash_text` — set `widget._completion_overlay_active = True` and `widget.text = "!cmd"`; call `_refresh_placeholder()`; assert the COMPLETION branch fires before BASH (overlay takes priority over BASH in the priority chain)

### G-ASSIST-M5 — REV_SEARCH placeholder is set once per session, not per-query
- **Severity:** MED (drift §12 confirmed)
- **Files:** `hermes_cli/tui/input/_history.py:138-189` (Ctrl+R entry/exit), no per-keystroke placeholder rewrite during rev-search query updates
- **Observed:** entering rev-search sets a placeholder/legend; subsequent ↑/↓ updates `_rev_query` but the rendered surface is the legend bar (`feedback.flash` with duration=9999, `_history.py:152`) plus the static placeholder. The `reverse-i-search: <query>_` text the concept describes in the canonical mock is not visible to the user as their query updates — only the legend hint persists.
- **Contract:** concept §Canonical composer mocks REV_SEARCH cell shows the live query. Drift §12 confirms.
- **Fix scope:** rewrite the placeholder on every `_rev_query` mutation by calling `_refresh_placeholder()` from the reactive watcher for `_rev_query`. The flash channel (`feedback.flash`) rides a separate queue unaffected by `_refresh_placeholder()` — no special guard is needed; calling `_refresh_placeholder()` per-keystroke does not touch the flash. The live query rides the placeholder independently.
- **Named tests:**
  - `test_rev_query_change_rewrites_placeholder` — enter rev-search; set `widget._rev_query = "foo"`; assert `widget.placeholder` contains `"foo"` (live query visible in placeholder)

### G-ASSIST-M6 — Mid-word completion accept blocked
- **Severity:** MED (drift §13 confirmed)
- **File:** `hermes_cli/tui/input/_autocomplete.py:185-191`
- **Observed:** `action_accept_autocomplete()` requires cursor at end-of-value; otherwise it dismisses the overlay and flashes "Tab: move cursor to end to accept". No structural reason for the restriction; the completion has a `start: int` field that names exactly where the fragment begins.
- **Fix scope:** the existing early-return guard `if self.cursor_position < len(self.value): return` (line 185) blocks all candidates at mid-cursor. Remove this blanket guard and handle each candidate branch individually:
  - `PathCandidate`: replace `[:cursor]` substitution with `value[:trigger.start] + completion + value[cursor:]` (no cursor restriction needed since trigger.start identifies the exact splice point)
  - `SlashCandidate`: remove the cursor guard for this branch too — `c.command + " "` always replaces the whole value regardless of cursor, so mid-cursor acceptance is already correct behavior; there is no meaningful "mid-word" for a slash command
  This is option (a): remove the early-return guard entirely (all candidates accept mid-cursor). ~10 LOC + 4 tests:
  - `test_accept_autocomplete_path_mid_word_single_line` — PathCandidate, cursor mid-value; assert text spliced correctly at trigger.start
  - `test_accept_autocomplete_path_end_of_value` — PathCandidate, cursor at end; assert existing behavior preserved
  - `test_accept_autocomplete_path_trailing_text_preserved` — PathCandidate, text after cursor; assert not truncated
  - `test_accept_autocomplete_slash_at_mid_cursor_replaces_value` — SlashCandidate, cursor mid-value (no longer blocked by early return after fix); assert `new_value == c.command + " "` (full-replace is correct and intentional)

### G-ASSIST-M7 — Draft stash leaks across rapid mode toggles
- **Severity:** MED (drift §15 confirmed)
- **Files:** `hermes_cli/tui/input/widget.py:152` (`_draft_stash`), `:232` (set), `:539` (cleared on edit), `_history.py:282-291` (cleared in nav)
- **Observed:** `_draft_stash` is cleared in `action_submit()` and on history navigation, but entering and exiting rev-search without typing leaves it populated. Subsequent history-prev will load a stale draft as if the user had been mid-edit.
- **Fix scope:** clear `_draft_stash` in `_exit_rev_mode()` and on any mode transition where the user clearly abandoned the edit. One assignment.
- **Named tests:**
  - `test_draft_stash_cleared_on_exit_rev_mode` — set `_draft_stash = "some draft"`; call `_exit_rev_mode()`; assert `_draft_stash == ""`

### G-ASSIST-M8 — `_save_to_history()` appends to disk; in-memory dedup masks file accumulation
- **Severity:** MED (drift §10 confirmed)
- **File:** `hermes_cli/tui/input/_history.py:64-85`
- **Observed:** dedup happens in `self._history` list before append; the disk file is opened in append mode (`safe_write_file(..., mode="a")`). Duplicates accumulate on disk, are collapsed only on next `_load_history()`. Users with long histories pay the read-time cost forever.
- **Fix scope:** on every save, rewrite the file atomically with the full deduped `self._history` contents (replace the append-only path entirely). Use `tempfile.NamedTemporaryFile` + `os.replace()` (confirmed: `safe_write_file` in `io_boundary.py:505-519` does a plain `open(resolved, mode)` without rename semantics, so do not use it here). Serialize using the **same wire format as the append path**: entries are separated by blank lines; **no leading blank line before the first entry** (i.e. the file starts with `+<line>\n` for the first logical line of the first entry). For each subsequent entry, emit a blank line (`\n`) then the entry's lines. Each logical line of an entry (whether the entry is single-line or multi-line) becomes exactly one `+<physical-line>\n` record in the file, with no blank line between consecutive records of the same entry — blank lines only appear between entries. A logical newline character within a single history entry string is encoded as a record boundary: the substring before the newline becomes one `+<line>\n` record and the substring after becomes the next `+<line>\n` record in the same entry block. No escaping of newlines or other characters is used. Example: a two-entry history where entry 1 is `"foo"` (single-line) and entry 2 is `"bar\nbaz"` (two logical lines) serializes as: `+foo\n\n+bar\n+baz\n`. A trailing newline after the final entry's last `+<line>` record is **required** — the file always ends with `\n`. This matches what `_load_history()` parses — runs of `+<line>` lines separated by blank lines — without producing a spurious empty entry from a leading blank or from a missing terminal newline. Conformance requirement: a file written by the rewrite path must round-trip through `_load_history()` and produce the same entries. The additional I/O is negligible for a multi-KB history file.
- **Named tests:**
  - `test_save_to_history_no_duplicates_on_disk` — submit the same text twice; load the history file; assert only one entry exists on disk (not two)
  - `test_save_to_history_rewrite_roundtrips_through_load_history` — populate `self._history` with two multi-line entries; call `_save_to_history()` (rewrite path); call `_load_history()` on the written file; assert the loaded entries match the original two entries exactly (same text, same order, no blank-line/separator corruption)
  - `test_save_to_history_single_entry_roundtrips` — populate `self._history` with exactly one single-line entry; call `_save_to_history()`; call `_load_history()`; assert exactly one entry returned (guards against leading-blank producing a spurious empty entry)

### G-ASSIST-M9 — No custom ARIA on overlay, list, picker
- **Severity:** MED (drift §16 confirmed)
- **Files:** `completion_overlay.py`, `completion_list.py`, skill picker overlay — none declare `role=` or `aria_*`
- **Observed:** the doc cannot make a screen-reader-sufficiency claim. The shimmer "⌛ searching…" text is the only redundant a11y hint emitted today.
- **Fix scope:** **DEFERRED.** Textual 8.2.3 does not expose terminal-accessible ARIA hooks (no `_ARIA_ROLE` class attribute, no AT-SPI/accessibility tree integration in the 8.x changelog). Standard HTML `role=` / `aria-*` attributes are not passed through to any accessibility API by terminal emulators — adding them would produce inert strings with no effect on any screen reader. The redundant channel today is the shimmer "⌛ searching…" text. Re-open when a Textual version documents a confirmed AT-SPI or accessibility-tree integration path. Remove child spec 8 from the implementation order.

### G-ASSIST-L1 — `suggestion` is an ad-hoc dynamic attribute
- **Severity:** LOW (drift §11 confirmed; cosmetic typing)
- **Files:** every assignment to `self.suggestion` carries `# type: ignore[attr-defined]` (`_history.py:150, 331, 340, 346, 349, 354, 358, 363, 366`; `_path_completion.py:56`)
- **Observed:** the field is set on the instance with no class-level declaration on `HermesInput` or any base class.
- **Fix scope:** declare `suggestion: str = ""` as a class-level field on `HermesInput` directly (not in `_HistoryMixin` — the field is consumed by the ghost-suggestion rendering path on `HermesInput`, not by the mixin exclusively). Remove all nine `# type: ignore[attr-defined]` comments at the same time (`_history.py:150, 331, 340, 346, 349, 354, 358, 363, 366`; `_path_completion.py:56`). Trivial.

### G-ASSIST-L2 — Paste-handler focus drift
- **Severity:** LOW (drift §14 confirmed but not reproduced)
- **File:** `hermes_cli/tui/input/widget.py:497-514`
- **Observed:** large pastes call `app._flash_hint(...)`; some terminals are reported to drift focus to the hint surface during the flash. No code-side proof this happens; the failure is environment-specific.
- **Fix scope:** prefer to call `self.focus()` after the flash (cheap, idempotent, harmless if already focused) as a defensive measure regardless of reproduction. Defer only if `self.focus()` itself causes visible regressions (focus-trap conflicts). Low priority.

---

## Cross-axis findings

### G-X-H1 — Axis bus has no single write site; `_mode` is reactive but `_current_trigger` is not, and ASSIST has no field at all
- **Severity:** MED (structural risk — no active user-facing contract violation today, but the shape makes G-KIND-M2 and G-ASSIST-M1 possible; downgraded from HIGH because the channels function correctly via ad-hoc patterns; defer to child spec 9 unless items 1–8 prove insufficient)
- **Files:** `widget.py` (`_mode` reactive declaration + watcher), `widget.py:146-148` (`_current_trigger` plain instance field), no assist field
- **Observed:** the concept's diagram shows MODE/KIND/ASSIST as a single axis bus. In code, only MODE has a watcher (`watch__mode`). KIND is a plain dataclass field with a re-entry guard but no subscriber fan-out. ASSIST is the union of four uncoordinated states. Subscribers to KIND must watch `_update_autocomplete()`'s side effects (overlay class flips) instead of subscribing to a value. This is the structural shape that makes G-KIND-M2 (PICKER skip) and G-ASSIST-M1 (no resolver) possible.
- **Contract:** concept §Frame at a glance, §UX intent per axis, drift §4. The frame is described as three axes; the code implements one axis (MODE) plus two ad-hoc state tangles.
- **Fix scope:** large — deferred to child spec 8. The decision gate: open child spec 8 only if, after child specs 1–7 are all merged, a follow-up targeted-test run or audit still surfaces write-ordering races or write-site omissions that the `_resolve_assist()` resolver (spec 4) and the `_completion_overlay_active` mirror flag (spec 2) together do not close. "Write-ordering races or write-site omissions" is the sole criterion — drop child spec 8 and mark this finding closed if no such failures appear after 1–7 merge. The G-ASSIST-M1 resolver (child spec 4) closes the most acute structural gap without the full refactor. If child spec 8 opens, its gate test is:
- **Named test (child spec 8 only):**
  - `test_axis_bus_write_ordering_invariant` — trigger `_update_autocomplete()` with a SKILL_INVOKE context; immediately assert `_mode`, `_current_trigger` (the new reactive field from spec 8), and `_completion_overlay_active` are all consistent with the resolved KIND in the same event-loop tick (e.g. `_mode == InputMode.COMPLETION` only when `_completion_overlay_active == True`, never the converse); assert no intermediate inconsistent state was observed via a before/after snapshot (pre: snapshot all three fields; call; post: assert they match the expected post-resolve triplet)

### G-X-M1 — `_current_trigger` re-entry guard prevents fan-out duplication but has no broader debounce
- **Severity:** MED (latent — under high-rate paste / IME composition)
- **File:** `hermes_cli/tui/input/_autocomplete.py:60-64`
- **Observed:** the guard `if trigger == self._current_trigger: return` (line 62-63) blocks redundant dispatch when the same trigger re-derives from the same text+cursor. Each typed/deleted character produces a different fragment, so type-delete-retype walks distinct triggers and dispatches each. The path branch has its own 120ms debounce (`_path_completion.py:194-195`), but slash dispatch fires synchronously on every keystroke.
- **Contract:** concept §KIND axis "re-entry guard" comment is faithful to code. Drift §3 was correctly retracted in v0.2.
- **Fix scope:** **DEFERRED.** Accept the synchronous cost for now. Re-open as a standalone fix only when paste-driven slash dispatch hitch is reproduced in manual or automated testing. If opened: add a 60ms debounce on the slash branch (mirrors the path-completion debounce at `_path_completion.py:194-195`).

### G-X-M2 — `_completion_overlay_visible()` is read by `_compute_mode()` which is called from inside `_show_completion_overlay()` and `_hide_completion_overlay()`
- **Severity:** MED (axis-bus ordering — write-then-read sequence)
- **Files:** `_path_completion.py:54` (overlay add `--visible`), `:62` (`self._mode = self._compute_mode()`), `:75` (overlay remove `--visible`), `:82` (`self._mode = self._compute_mode()`)
- **Observed:** the overlay show site does `add_class("--visible")` first, then sets `_mode` by re-running `_compute_mode()` which reads back the class. This is correct only because `add_class` is synchronous in Textual. If Textual's class-mutation semantics ever change (deferred apply in a future version), MODE would lag the overlay by one tick. The dependency is implicit.
- **Contract:** concept §The frame at a glance pins axis-bus writes as atomic. The current implementation is correct only by coincidence of Textual's synchronous class-mutation API.
- **Fix scope:** resolved by G-KIND-M3's `_completion_overlay_active` flag — write the flag, then `_compute_mode()` reads the flag, not the DOM. Also add a regression invariant (see Missing-1).

---

## New findings (concept did not predict)

### G-NEW-H1 — No invariant test gates MODE channel-count; redundancy can go single-channel without CI failure
- **Severity:** HIGH
- **Files:** `hermes_cli/tui/hermes.tcss:343-372` — chevron rules exist but no `--rev-search` host rule; concept §Channels redundancy table credits `chevron color only`
- **Observed:** the chevron color *is* changed via `_CHEVRON_VAR[REV_SEARCH] = "chevron-rev-search"`, but only on the chevron Label widget. The host TextArea has no rev-search-specific styling. If a skin omits `$chevron-rev-search` entirely (e.g. a minimal skin), the chevron falls back to default and the only remaining REV_SEARCH signal is the glyph + placeholder (a11y), still ≥2 channels. But the contract holds **only because the placeholder rewrite carries a11y**; if a future change removes either signal, REV_SEARCH goes single-channel without any CI catch.
- **Contract:** concept §Channels redundancy contract. The gap is structural: there is no invariant test asserting ≥2 channels per MODE.
- **Fix scope:** create `tests/tui/test_composer_invariants.py` with:
  - `test_each_mode_has_at_least_two_channels` — parametrize over all `InputMode` values; for each mode assert at least 2 of: (1) `_CHEVRON_GLYPHS.get(mode) != _CHEVRON_GLYPHS.get(InputMode.NORMAL)` (glyph distinct), (2) the expected host CSS class for that mode exists in `_EXPECTED_MODE_CLASSES` dict and `widget.has_class(cls)` (class set), (3) after `widget._refresh_placeholder()`, `widget.placeholder != widget._idle_placeholder` (placeholder distinct from IDLE), (4) `mode in widget._LEGEND_KEY and widget._LEGEND_KEY[mode] is not None` (legend key defined). The `_EXPECTED_MODE_CLASSES` dict is defined in the test module as: `{InputMode.LOCKED: "--locked", InputMode.BASH: "--bash-mode", InputMode.REV_SEARCH: "--rev-search", InputMode.COMPLETION: "--visible"}` — `NORMAL` is intentionally absent (no host class expected for it; its channels are the standard chevron glyph + IDLE placeholder). Closing G-MODE-M1 (adding `--rev-search` host class) gives REV_SEARCH a structural third channel and makes the parametrize test trivially robust.
  - `test_mode_stable_after_overlay_show` — patch `type(widget).screen` using `PropertyMock` (per the project Textual property mock pattern in `reference_textual_impl_gotchas.md`) to return a `mock_screen`; call `widget._show_completion_overlay()`; assert `widget._mode == InputMode.COMPLETION` and `mock_screen.query_one.call_count == 1`. The expected count is **1, not 0**: `_show_completion_overlay()` itself still calls `query_one(CompletionOverlay)` once to invoke `add_class("--visible")` on the overlay DOM node (this DOM mutation call is retained after spec 2). The eliminated call is the one that used to happen inside `_completion_overlay_visible()` → `_compute_mode()` — pre-fix call count was 2; post-fix is 1. The assertion guards against regression where `_compute_mode()` re-adds a `query_one` call (which would make the count ≥ 2). This is the regression guard for G-X-M2.

### G-NEW-M1 — Slash hint dedup key uses fragment, not (fragment, timestamp)
- **Severity:** MED (correctness — false-negative dedup)
- **File:** `hermes_cli/tui/input/_autocomplete.py:127`
- **Observed:** `_last_slash_hint_fragment` keys on the typed fragment. If the user types `/foo`, sees "Unknown command: /foo", clears, and types `/foo` again, the hint will not re-flash because the fragment matches the cached one — even though the user has had time to forget.
- **Fix scope:** add `self._last_slash_hint_time: float = 0.0` as a class-level instance attribute on the same class that owns `_last_slash_hint_fragment` in `_autocomplete.py` (declare alongside it, not in a separate `__init__`). Suppress the hint if `fragment == _last_slash_hint_fragment` AND `time.monotonic() - _last_slash_hint_time < 2.0`. Update both fields on each flash. ~5 lines + one test: `test_slash_hint_reflashes_after_cooldown` — flash for `/foo`, advance mock time by 2.5s, flash for `/foo` again, assert HINT_FLASH fired a second time.

### G-NEW-M2 — `_rev_mode` boolean is read via `getattr(self, "_rev_mode", False)` but written as a plain attribute
- **Severity:** MED (latent — the `getattr` default masks initialization-order bugs)
- **Files:** `widget.py:656` (`getattr(self, "_rev_mode", False)`), `_history.py:131, 138, 189` (read/write sites), `_history.py:325` (also `getattr`)
- **Observed:** every read uses `getattr` with a False default; the field is set by mixin code that may or may not have run before `_compute_mode()` fires for the first time. The pattern hides ordering bugs and makes the field invisible to typing tools.
- **Fix scope:** declare `_rev_mode: bool = False` as a class-level attribute on `_HistoryMixin` (the mixin that sets and reads the field at `_history.py:131, 138, 189, 325`) — not on `HermesInput` directly. Remove the `getattr` defaults at `widget.py:656` and `_history.py:325`, replacing them with direct attribute reads. ~5 lines total across 3 files.
- **Named tests:**
  - `test_rev_mode_declared_as_class_attribute` — inspect `_HistoryMixin.__dict__`; assert `"_rev_mode"` is present with default `False` (not relying on `getattr` fallback)

### G-NEW-M3 — Skill-picker auto-dismiss reads `_trigger` via `getattr` and compares to a string literal
- **Severity:** MED (latent — string-literal coupling)
- **File:** `hermes_cli/tui/input/_autocomplete.py:84-86`
- **Observed:** `if getattr(picker, "_trigger", None) == "prefix": picker.dismiss()`. The string `"prefix"` is also passed at the open site (line 74). A future rename of trigger source values silently breaks the auto-dismiss.
- **Fix scope:** lift `"prefix"` to a module-level constant `TRIGGER_PREFIX = "prefix"` in `_autocomplete.py` (both the open site at line 74 and dismiss site at line 86 are in that file). Trivial.
- **Named tests:**
  - `test_trigger_prefix_constant_used_at_both_sites` — AST-walk `_autocomplete.py`; assert `TRIGGER_PREFIX` (not the string literal `"prefix"`) is referenced at both the open site (line ~74) and dismiss site (line ~86)

### G-NEW-L1 — `_set_overlay_mode(slash_only=...)` uses positional CSS class toggle, no enum
- **Severity:** LOW (vocabulary — keyword-arg API hides the third state "narrow")
- **File:** `hermes_cli/tui/input/_path_completion.py:42-47`
- **Observed:** the method accepts only `slash_only: bool`; `--narrow` is set elsewhere (in the overlay's own resize watcher). The overlay has three orthogonal class flags (`--visible`, `--slash-only`, `--narrow`) but the host-side helper only manages one. Asymmetric.
- **Fix scope:** none required — the asymmetry is correct (narrow is a function of width, not host intent). Document the asymmetry in the concept channel table preamble.

---

## Concept drift status

| Drift # | Concept name | Status | Audit ID(s) |
|---|---|---|---|
| §1 | COMPLETION mode does not change placeholder | Confirmed | G-ASSIST-M4 (with G-KIND-M3 dependency) |
| §1b | PICKER does not dismiss in-flight inline OVERLAY | Confirmed | G-KIND-M2 |
| §2 | `--locked` decoupled from `disabled` and MODE | Refined → HIGH | G-MODE-H1 |
| §3 | (retracted in concept v0.2) | N-A | — |
| §4 | ASSIST has no central resolver | Confirmed | G-ASSIST-M1, G-X-H1 |
| §5 | A12 ghost-legend gate one-shot, no reset | Confirmed | G-ASSIST-M3 |
| §6 | REV_SEARCH host-widget visual signal thin | Confirmed | G-MODE-M1, G-NEW-H1 |
| §7 | ERROR_FLASH suppressed under BASH/LOCKED | Confirmed | G-ASSIST-M2 |
| §8 | BASH/SLASH suppression coincidental | Confirmed | G-KIND-M1 |
| §9 | Bash mode triggers on any leading `!` | Confirmed | G-MODE-M2 |
| §10 | History dedup in-memory only | Confirmed | G-ASSIST-M8 |
| §11 | `suggestion` ad-hoc dynamic attribute | Confirmed | G-ASSIST-L1 |
| §12 | Rev-search placeholder set once | Confirmed | G-ASSIST-M5 |
| §13 | Mid-word completion accept blocked | Confirmed | G-ASSIST-M6 |
| §14 | Paste handler focus drift | Confirmed (unreproduced) | G-ASSIST-L2 |
| §15 | Draft stash leaks across rapid mode toggles | Confirmed | G-ASSIST-M7 |
| §16 | No custom ARIA on overlay/list/picker | Confirmed | G-ASSIST-M9 |

All 16 concept drift items mapped. 7 HIGHs total: 5 exception-handling project rule violations (G-MODE-H2, G-MODE-H3, G-KIND-H1, G-KIND-H2, G-ASSIST-H1); 1 the `--locked` decoupling (G-MODE-H1, refined from drift §2); 1 the redundancy-CI gap (G-NEW-H1). G-X-H1 downgraded from HIGH to MED (structural risk, no active user-facing contract violation today). 11 MEDs and 3 LOWs across the surface.

## Implementation order (child specs)

Mechanical sweeps first, then structural fixes, then redundancy / a11y polish:

1. **Child spec: exception-hygiene sweep** (G-MODE-H2, G-MODE-H3, G-KIND-H1, G-KIND-H2, G-ASSIST-H1) — six swallows, mirrors the EH-A..EH-E pattern. Unblocks future failures being observable.
2. **Child spec: axis-bus mirror flag** (G-KIND-M3 + G-ASSIST-M4 + G-X-M2) — `_completion_overlay_active` flag, COMPLETION placeholder branch (G-ASSIST-M4 lands here, not in spec 6), removes DOM query from hot path. **Spec 2 owns the COMPLETION branch in `_refresh_placeholder()`; spec 6 must not add a parallel branch there.**
3. **Child spec: `--locked` contract decision** (G-MODE-H1) — option (a) already chosen (see finding). Pure code-and-test task: stash/restore `disabled` in `_set_input_locked`, declare `_locked` and `_pre_lock_disabled` in `__init__`, drop redundant `_compute_mode()` call, update docstring. ~2 file edits + 7 named tests.
4. **Child spec: ASSIST resolver** (G-ASSIST-M1 + G-KIND-M2) — `AssistKind` enum + `_resolve_assist()` setter, central mutual-exclusion, ~5 file edits, ~15 contract tests.
5. **Child spec: redundancy gaps** (G-MODE-M1 + G-ASSIST-M2 + **G-NEW-H1**) — REV_SEARCH `--rev-search` host class (freeze-safe), ERROR_FLASH `--error` border channel, `test_composer_invariants.py` (MODE channel-count test + axis-bus ordering regression guard).
6. **Child spec: drift cleanups** (G-MODE-M2, G-MODE-M3, G-ASSIST-M3, G-ASSIST-M5, G-ASSIST-M6, G-ASSIST-M7, G-ASSIST-M8, G-NEW-M1, G-NEW-M2, G-NEW-M3) — small or bundle. Note: G-ASSIST-M4 is NOT in this spec — it is in child spec 2. Dependency note: G-ASSIST-M5 (rev-search placeholder per-keystroke) is independent of child spec 2 — it calls `_refresh_placeholder()` which does not use `_completion_overlay_active`; it can land before or after spec 2. Merge note: both spec 2 and spec 6 touch `_refresh_placeholder()` — spec 2 adds the COMPLETION branch, spec 6 adds the per-keystroke watcher call; if they land in the same PR, merge carefully to avoid the watcher call being omitted. All other items in this spec are independent of spec 2.
7. **Drive-by typing/cosmetic** (G-ASSIST-L1, G-ASSIST-L2, G-MODE-L1, G-KIND-L1, G-NEW-L1) — apply during child specs above.
8. **Child spec: frame-shape refactor** (G-X-H1) — only if (1)–(7) are merged and a follow-up audit still surfaces write-ordering races or write-site omissions that spec 2 + spec 4 together do not close. Drop if no such failures appear.
   *(G-ASSIST-M9 a11y: DEFERRED — no Textual 8.x ARIA integration path confirmed; re-open when upstream support lands.)*
