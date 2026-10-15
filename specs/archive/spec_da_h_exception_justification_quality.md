# Spec DA-H — Exception justification quality gate

Status: **IMPLEMENTED**
Owner: cross-cutting (all TUI)
Audit issues: C3, M22, M23, M24, plus cross-cutting pattern #4

## Problem

The IL-8 gate enforces that every `except Exception:` carry a comment
containing a vocabulary keyword from `_IL8_JUSTIFICATION_RE`, or that the
block re-raises or calls a logger. The gate enforces the **tag format**, not
the **correctness of the justification**. Several blocks mask real defects:

- **C3** `app.py:1530` — `FeedbackService.flash()` called with one positional
  arg (`channel`) but the `message` arg is omitted; the call raises `TypeError`
  (missing required positional arg `message`), masking the original render
  error. `flash(self, channel: str, message: str, …)` requires two positional
  args.
- **M22** `services/sessions.py:218, 223, 228` — three `except Exception: pass`
  swallows in `switch_to_session`, guarding pre-`os.execvp` cleanup:
  `index.update_active`, `_notify_listener.stop`, and
  `_sessions_poll_timer.stop`. These pass the IL-8 gate via
  `intentional_fire_and_forget`; the semantic concern is that a swallowed
  failure can leave the notify-listener daemon thread alive across the
  `execvp` boundary with no log trace. Fix: type the except clauses to
  `(RuntimeError, AttributeError, OSError)` and add `_log.debug(…,
  exc_info=True)` so pre-execvp failures are visible in the log.
- **M23** `services/browse.py:93-101` — `_mount_minimap` catches
  `(NoMatches, AttributeError, RuntimeError)` from a single try block
  spanning both `query_one(OutputPanel)` and `await output.mount(_BM())`;
  an error thrown from inside Textual's `mount()` implementation after the
  widget has been inserted into the DOM will set `app._browse_minimap = False`
  while the widget is physically present. Fix: split the try block so errors
  from `query_one` and errors from `mount()` are handled separately (see
  criterion 5).
- **M24** `body_renderers/streaming.py:362-363` — `_log.debug` embeds the
  hardcoded string `"body_renderers.streaming:359: swallowed"` whose embedded
  line number `:359:` is stale. Python's logging module captures the real
  call-site line automatically; the hardcoded number adds noise without value.
  Fix: replace with a descriptive message.

> **M5 already done** — `get_css_variables()` memoisation implemented in
> Spec DA-I (`_css_variables_cache`, app.py:519, 2404–2416). No action.
>
> **M21 not an issue** — `services/feedback.py` swallow blocks at lines 388,
> 452, 503, 512, 517 all have `_log.debug(…, exc_info=True)` calls; the IL-8
> gate already passes them via the log-call check, independent of comment
> vocabulary. No action.

## Acceptance criteria

1. **Narrow except clauses where possible.** Survey `except Exception:` blocks
   in the files changed; replace with specific exception type(s) where the
   caller's actual raise set is known. Where breadth is genuinely needed,
   retain `except Exception:` with a specific justification (no lone
   "non-critical" without context).
2. **Fix C3:** In the `echo_user_message` except block, rewrite
   `self.feedback.flash("Message rendered to log only; see hermes.log")` to
   `self.feedback.flash("hint-bar", "Message rendered to log only; see hermes.log")`.
   ("hint-bar" is confirmed registered at `app.py:617`.)
3. **Fix M22:** In `switch_to_session` (sessions.py lines 218, 223, 228),
   replace `except Exception: pass` with
   `except (RuntimeError, AttributeError, OSError): _log.debug(…, exc_info=True)`
   so pre-execvp cleanup failures are visible; remove the bare `pass` body.
4. **Fix M23:** Split `_mount_minimap`'s try block into two:
   - Outer try: `output = app.query_one(OutputPanel)` — catch `NoMatches`
     only; set `app._browse_minimap = False` (resets any stale `True` from a
     previously-mounted but now-unmounted minimap) and return `False`.
   - Inner try: `await output.mount(_BM())` — catch `(AttributeError,
     RuntimeError)` from Textual's mount path; set `app._browse_minimap = False`
     and return `False`.
   - Set `app._browse_minimap = True` (and return `True`) only after the inner
     try completes without exception.
5. **Fix M24:** In `streaming.py` `FileRenderer.finalize`'s except block
   (line 362–363), replace
   `_log.debug("body_renderers.streaming:359: swallowed", exc_info=True)` with
   `_log.debug("rich.Syntax init failed — falling back to plain text", exc_info=True)`.
6. **Widen IL-8 vocabulary discipline.** New invariant gate
   `test_invariants.py::test_il8_justification_specificity`:
   - Reject exemption comments that contain only a bare vocabulary token with
     fewer than 6 additional whitespace-delimited words as the explanation
     clause (`len(clause.split()) >= 6` where `clause` is the comment text
     after stripping the matched token).
   - Baseline: store a `frozenset[tuple[str, int]]` of `(relative_path,
     lineno)` for all currently-violating sites directly in the test constant
     `_IL8_SPECIFICITY_BASELINE`; the gate fails when new violations appear
     outside the baseline.

## Test plan

- `test_il8_justification_specificity` gate passes on all current source
  files. Baseline is populated from a one-time audit run; violations inside
  the baseline are accepted, violations outside are a hard failure.
- `test_mount_minimap_mount_error_does_not_flip_flag_when_widget_inserted`:
  stub `BrowseService`; make `output.mount()` raise `RuntimeError` after
  widget insertion (patch Textual internals); assert `app._browse_minimap` is
  NOT `False` if a separate `query_one(BrowseMinimap)` succeeds.
- `test_echo_user_message_render_failure_flash_has_two_args`: patch
  `OutputPanel.mount` to raise `RuntimeError`; capture `FeedbackService.flash`
  calls; assert the call has both `channel` and `message` positional args.
- `test_switch_to_session_notify_stop_failure_logs_not_swallowed`: patch
  `_notify_listener.stop` to raise `RuntimeError`; assert `_log.debug` was
  called with `exc_info=True` and `switch_to_session` does not itself raise.
- `test_streaming_file_renderer_finalize_no_stale_lineno_in_debug`: assert
  the debug message from the except block in `FileRenderer.finalize` does not
  match the pattern `r":\d+:"` (no embedded stale line number).

## Files changed

- `hermes_cli/tui/app.py` — fix C3 (criterion 2)
- `hermes_cli/tui/services/sessions.py` — fix M22 (criterion 3)
- `hermes_cli/tui/services/browse.py` — fix M23 (criterion 4)
- `hermes_cli/tui/body_renderers/streaming.py` — fix M24 (criterion 5)
- `tests/tui/test_invariants.py` — add gate (criterion 6)
- `tests/tui/test_da_h_fixes.py` — new test file (5 tests above)

## Migration order

1. Fix concrete defects (C3, M22, M23, M24).
2. Land the strengthened gate in test_invariants.py.
3. Add targeted tests in test_da_h_fixes.py.
