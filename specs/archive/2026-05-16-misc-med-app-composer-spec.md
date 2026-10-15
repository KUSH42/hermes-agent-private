# App+Services + Composer — MED + LOW Remediation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:**
- `audit_2026-05-16_app_services.md` MED-1 + LOW-1, LOW-2, LOW-3, LOW-4
- `audit_2026-05-16_composer.md` MED-1, MED-2, MED-3 + LOW-1, LOW-2, LOW-3, LOW-4, LOW-5, LOW-6
**Test file:** `tests/tui/test_app_composer_med_spec.py`
**Estimated tests:** ~15
**Dependency:** None — independent of the other misc-med sub-specs.

---

## Summary

Closes the 13 remaining app/services + composer audit items. The two
subsystems are bundled because each carries fewer than 6 actionable
issues (app/services: 1 MED + 4 LOW; composer: 3 MED + 6 LOW). They
share a theme of "doc drift + cosmetic dead-code removal" with no
shared module surface, but the bundling keeps the test file
manageable. Composer edits target `docs/composer-concept.md` (not
under freeze; v1.3 → v1.4 changelog bump). App/services edits touch
`services/browse.py`, `services/__init__.py`, `services/workspace.py`,
`services/theme.py`, and a doc note in `services/base.py`.

---

## A-MED-1 — Redundant `__getattr__` + instance alias for `mount_minimap_default`

### Problem

`services/browse.py:28-31, 40`: `BrowseService` defines both a
`__getattr__` fallback returning `_mount_minimap_default_compat` *and*
assigns `self.mount_minimap_default = self._mount_minimap_default_compat`
in `__init__`. The instance attribute always wins, so `__getattr__`
is dead. Two backward-compat aliases for one symbol is a maintenance
hazard; future readers will assume `__getattr__` covers callsites the
instance assignment misses.

### Fix

Delete the `__getattr__` method (lines 28-31). The instance alias in
`__init__` is sufficient.

```python
# services/browse.py — DELETE
def __getattr__(self, name):
    if name == "mount_minimap_default":
        return self._mount_minimap_default_compat
    raise AttributeError(name)
```

Note: `__getattr__` on an instance does not cover class-level access
(`BrowseService.mount_minimap_default`), so the dead branch protects
nothing.

### Tests (1)

- `test_browse_service_no_getattr_fallback` — assert
  `BrowseService.__getattr__ is object.__getattr__` (default,
  unoverridden); assert `instance.mount_minimap_default` still
  resolves via the `__init__` alias.

---

## A-LOW-1 — `AppHooksService` backward-compat shim still exported

### Problem

`services/__init__.py:3-5, 20`: `AppHooksService = LifecycleService`
is still exported. Per memory `project_app_services_cleanup_a1_a8.md`,
A-8 retired the shim. Repo-internal grep shows zero in-tree consumers.

### Fix

Pick **full retirement**. Reasoning: A-8 explicitly intended retirement;
external out-of-tree callers should have migrated by now (the alias
has been a shim for at least one minor cycle). Delete:

1. The `AppHooksService = LifecycleService` line.
2. `"AppHooksService"` from `__all__`.
3. Any docstring reference to the alias.

If a reviewer flags external-callers risk, fallback is to wrap the
alias in `warnings.warn(DeprecationWarning, ...)` at attribute access;
this spec defaults to deletion.

### Tests (1)

- `test_app_hooks_service_alias_removed` — `from hermes_cli.tui.services
  import AppHooksService` raises `ImportError`; `__all__` does not
  contain `"AppHooksService"`.

---

## A-LOW-2 — `WorkspaceService` is a forwarder, not an owner

### Problem

`services/workspace.py`: exposes 6 methods each delegating to
`self.app._init_workspace_tracker()` etc. The docstring acknowledges
the deferral. State lives on `HermesApp` (`_workspace_tracker`,
`_git_poller`, `_git_poll_h`), violating service-encapsulation and
creating two ownership boundaries.

### Fix

Pick **(b) demote to documented forwarder**. Reasoning: the full
state migration is a follow-up spec; demoting the indirection layer
to a typed-namespace doc with explicit "forwarder, not owner" status
preserves the surface for callers while making the structural debt
visible.

Concretely:

1. Update the class docstring on `WorkspaceService` to lead with:
   > **STATUS:** Forwarder only — state lives on `HermesApp` (`_workspace_tracker`,
   > `_git_poller`, `_git_poll_h`). Full extraction tracked as
   > `project_workspace_service_extraction.md` follow-up spec. Do not
   > add state to this class until the extraction lands.
2. Write a placeholder pointer file at
   `/home/xush/.hermes/project_workspace_service_extraction.md` (one
   paragraph, status = "DEFERRED — re-open when WorkspaceService
   needs new methods").
3. Do NOT delete the forwarder methods — external callers expect
   them.

### Tests (1)

- `test_workspace_service_status_docstring` — assert
  `WorkspaceService.__doc__` contains `"Forwarder only"` and
  `"State lives on HermesApp"`.

---

## A-LOW-3 — `theme.py` "copy failed — see log" paired with `_log.debug` only

### Problem

`services/theme.py:482`: when `app.copy_to_clipboard(text)` raises,
the service logs at `_log.debug(...)` then aggregates an unsuccessful
`CopyResult` that flows into `_dispatch_copy_feedback`. The user-facing
message is `"copy failed — see log"` but the only log entry is DEBUG
(invisible by default). The "see log" contract from CLAUDE.md is
broken: "If you write it, the `except` block above it must call
`_log.exception(...)`."

**Note:** the source audit cites two sites (`481-483, 524-525`). On
re-read, line 525 is the user-facing `set_status_error("copy failed —
see log", ...)` call, not a second `_log.debug` site. Only line 482 is
an actionable log-level edit. The implementer should verify by
re-reading `services/theme.py` and treat 482 as the sole site; if a
second `except` swallow turns up during the edit pass, apply the same
promotion to it.

### Fix

Promote line 482 from debug to warning + traceback:

```python
# theme.py:482 (before)
_log.debug("textual copy_to_clipboard failed", exc_info=True)
# (after)
_log.warning("textual copy_to_clipboard failed", exc_info=True)
```

### Tests (1)

- `test_copy_to_clipboard_failure_warns` — patch
  `app.copy_to_clipboard` to raise `RuntimeError("X11 unavailable")`;
  call the copy path; capture `_log.warning` calls; assert one
  warning with message containing `"textual copy_to_clipboard failed"`
  and `exc_info` set.

---

## A-LOW-4 — `FeedbackService.__init__` signature inconsistent with `AppService`

### Problem

`services/feedback.py:302`:
`FeedbackService.__init__(self, scheduler: Scheduler, app: Any = None)`
— positional `scheduler` first, optional `app`. All other services
extend `AppService` with `__init__(self, app: "HermesApp")`. The
asymmetry forces special-case construction at the registration site.

### Fix

Per audit: "scope guidance excluded `feedback.py` from this audit —
report as observed structural drift, not a fix-required item." Add a
documentation note in `services/base.py` so future service authors do
not pattern-match on `FeedbackService`:

```python
# services/base.py — append to module docstring or class docstring
class AppService:
    """Base class for HermesApp services.

    Subclass and accept `app` as the first/only positional argument:

        class MyService(AppService):
            def __init__(self, app: "HermesApp") -> None:
                super().__init__(app)

    Exception: `FeedbackService` (services/feedback.py) accepts a
    `Scheduler` first for legacy reasons. Do not copy that pattern;
    its asymmetry is tracked but not yet reconciled.
    """
```

No code change; doc-only.

### Tests (1)

- `test_app_service_docstring_notes_feedback_exception` — assert
  `AppService.__doc__` contains the substring `"FeedbackService"`
  and `"do not copy that pattern"`.

---

## C-MED-1 — `_apply_assist` test shim writes `widget.suggestion` outside `_resolve_assist`

### Problem

`input/_history.py:61-75`: `_apply_assist(widget, kind, suggestion)`
has a test-shim path that bypasses `_resolve_assist` and writes
`widget.suggestion` directly when the resolver is absent. Concept
§"ASSIST axis scope (CC-12)" declares `_resolve_assist` the single
write site. The shim is gated on `getattr(widget, "_resolve_assist", None)`
so production never hits it, but its existence means tests can drift
from production behaviour by short-circuiting `_resolve_assist`'s side
effects (`status_ghost_suggestion`, OVERLAY/PICKER teardown).

### Fix

Pick **(a) delete the shim, require tests to mock `_resolve_assist`**.
Reasoning: the shim is a single mixin module; callers all pass
through `_HistoryMixin`. Mocking `_resolve_assist` directly is trivial.

```python
# input/_history.py:61-75 — delete the test-shim branch
def _apply_assist(self, widget, kind, suggestion):
    resolver = getattr(widget, "_resolve_assist", None)
    if resolver is None:
        raise AttributeError(
            "_apply_assist requires widget._resolve_assist; "
            "test setup must provide it"
        )
    return resolver(kind, suggestion)
```

Update tests that relied on the shim. Known affected files (sweep at
implementation time to confirm and discover any newly-added cases):

1. `tests/tui/test_composer_polish.py` — `TestCO1_ApplyAssistRename.test_apply_assist_callable_in_production_and_tests`
   (around lines 35-60) asserts the bare-widget fallback path works.
   **Action:** rewrite the test to assert that a bare-widget call now
   raises `AttributeError` (matching the new contract), or delete the
   test entirely as it asserts dead behaviour. Pick deletion if the
   test serves no other purpose.
2. `tests/tui/test_cd_h1_h4_composer_dispatch_picker.py` — around lines
   112-124, calls `_HistoryMixin._show_subcommand_completions` with a
   `SimpleNamespace` lacking `_resolve_assist`; an inline comment
   references the shim. **Action:** add
   `ns._resolve_assist = Mock()` to the `SimpleNamespace` setup; remove
   the obsolete comment.
3. `tests/tui/test_polish_composer.py` — around line 142, imports
   `_apply_assist_for_tests`. This import is already inconsistent with
   `_history.py` (which only exports `_apply_assist`). **Action:** at
   implementation time, determine whether this is a stale import that
   was already broken (delete the import + the dependent tests) or a
   rename that never landed (update to `_apply_assist`). Either way the
   resolution must happen in the same commit as the shim deletion so
   the test suite stays green.

If the implementation sweep discovers additional test files relying on
the shim (grep for `widget.suggestion =` outside `widget.py`), apply
the same Mock pattern.

### Tests (2)

- `test_apply_assist_requires_resolver` — call `_apply_assist(widget,
  "OVERLAY", "txt")` on a widget with no `_resolve_assist`; assert
  `AttributeError` raised with message containing
  `"requires widget._resolve_assist"`.
- `test_apply_assist_delegates_to_resolver` — set
  `widget._resolve_assist = Mock(return_value="ok")`; call; assert
  resolver invoked with `("OVERLAY", "txt")` and return propagated.

---

## C-MED-2 — Drift §12 closed in code but listed open in concept doc

### Problem

`docs/composer-concept.md:320` (drift §12) says: "Subsequent ↑/↓
during rev-search update `_rev_query` but the placeholder is not
re-rendered until exit." Code at `input/widget.py:1006-1008`
(`watch__rev_query` → `_refresh_placeholder()`) and
`input/_history.py:350,365` (`_rev_search_find` → `_refresh_placeholder()`)
refreshes the placeholder both on `_rev_query` reactive write and on
every `_rev_search_find` traversal. The drift item is stale.

### Fix

Close §12 in `docs/composer-concept.md` with a dated note and add a
v1.4 changelog entry. Composer concept is NOT under freeze; doc edits
are allowed.

```markdown
## §12 — Rev-search placeholder refresh
**Status:** CLOSED 2026-05-16 (audit MED-2)
**Evidence:** `widget.py:1006-1008` (watch__rev_query →
_refresh_placeholder); `_history.py:350,365` (_rev_search_find →
_refresh_placeholder).

(Original drift text retained below for history.)
> Subsequent ↑/↓ during rev-search update `_rev_query` but the
> placeholder is not re-rendered until exit.
```

Append to v1.4 changelog at top of file. **Important ordering note:**
the v1.4 changelog block is a composite owned jointly by C-MED-2,
C-MED-3, C-LOW-1, C-LOW-2, and C-LOW-6. It is written **once** during
the doc-edit pass (implementation order step 5 in this spec), not
incrementally per issue. The full block reads:

```markdown
### v1.4 — 2026-05-16

- Closed §9 (BASH `!\w` trigger) — wording updated to reflect the
  CMP-11 narrowing (audit LOW-1).
- Closed §12 (rev-search placeholder refresh) — already implemented
  via `watch__rev_query` and `_rev_search_find` refresh hooks
  (audit MED-2).
- Closed §14 (paste focus drift) — current focus behaviour documented;
  no code change (audit LOW-2).
- Closed §15 (draft stash leak) — cause corrected to name
  `on_text_area_changed` as the third clear site; remaining leak
  scoped to no-op rev-search exit (audit MED-3).
- Annotated §16 (custom ARIA) as INTENTIONALLY OPEN to prevent
  accidental closure in future sweeps (audit LOW-6).
- Updated placeholder mock to byte-exact match
  `_idle_placeholder` default (audit LOW-4).
```

### Tests (1)

- `test_composer_concept_drift_12_closed` — read
  `docs/composer-concept.md`; assert §12 contains `"CLOSED 2026-05-16"`
  and the v1.4 changelog entry exists.

---

## C-MED-3 — Drift §15 partially closed; doc and code disagree on cause

### Problem

`docs/composer-concept.md:326` (drift §15) claims `_draft_stash` is
cleared on `action_submit()` and `_exit_rev_mode()` only. In fact,
`on_text_area_changed` at `widget.py:803-806` also clears it whenever
user types something different from the stash (when
`_history_idx == -1`). `widget.py:867` (`load_text("")` after submit)
also triggers this path. The "rev-search entered and exited without
typing" leak still holds (rev-search loads history entries via
`_history_loading=True`, suppressing the watch), but the cause is
misnamed.

### Fix

Rewrite §15 in `docs/composer-concept.md`:

```markdown
## §15 — Draft stash leak (rev-search no-op exit)
**Status:** PARTIALLY CLOSED 2026-05-16 (audit MED-3)
**Cause (corrected):** `_draft_stash` is cleared at three sites:
  1. `action_submit()`
  2. `_exit_rev_mode()` (explicit clear)
  3. `on_text_area_changed` when `text != _draft_stash` and
     `_history_idx == -1` (passive clear on user keystroke)
**Remaining leak:** entering rev-search and exiting without typing
or matching any entry leaves the stale stash because rev-search
sets `_history_loading=True` (suppressing on_text_area_changed) and
exits via the no-match path that does not call `_exit_rev_mode`.
**Recommended close:** clear `_draft_stash` at the start of
`action_rev_search` (mirrors `_exit_rev_mode`); deferred to v1.5.
```

Pair with the v1.4 changelog entry from C-MED-2.

### Tests (1)

- `test_composer_concept_drift_15_corrected_cause` — read
  `docs/composer-concept.md`; assert §15 contains
  `"on_text_area_changed"` and `"three sites"`.

---

## C-LOW-1 — Drift §9 (BASH `!\w` trigger) doc text stale

### Problem

`docs/composer-concept.md:314` (drift §9): still says "any leading `!`"
but CMP-11 narrowed the trigger to `!\w` (any `!` followed by a word
character). Pasting `! foo` no longer trips BASH; `!important` still
does.

### Fix

Update §9 text in the doc:

```markdown
## §9 — BASH trigger
**Status:** CLOSED 2026-05-16 (audit LOW-1)
**Current behaviour:** Bash mode triggers on `!\w` (any `!` followed
by a word character). CMP-11 added a first-entry hint and
Backspace-at-col-1 escape hatch.
**Evidence:** `widget.py:841` — `_re.match(r"!\w", self.text)`.
```

### Tests (1)

- `test_composer_concept_drift_9_updated` — assert
  `docs/composer-concept.md` §9 contains `"!\\w"` (or `"!\\\\w"`
  depending on markdown escape) and not `"any leading \`!\`"`.

---

## C-LOW-2 — Drift §14 (paste focus) — `focus()` only on len>80

### Problem

`input/widget.py:776-781`: `self.focus()` is called only when
`len(event.text) > 80` (the flash-paste path). Small pastes via other
flash channels (e.g. FilesDropped) do not re-focus.

### Fix

Close §14 in concept doc with a note (no code change for cosmetic
LOW):

```markdown
## §14 — Paste focus drift
**Status:** CLOSED 2026-05-16 (audit LOW-2)
**Current behaviour:** `self.focus()` runs in `_on_paste` only when
`len(event.text) > 80` (the flash-paste path). The other flash
channels do not re-focus; this is intentional — large-paste flash is
the only path that visibly steals focus elsewhere.
**Evidence:** `widget.py:776-781`.
```

If a reviewer prefers code change (drop the `len > 80` conditional),
escalate to a follow-up — this spec defaults to doc-close.

### Tests (1)

- `test_composer_concept_drift_14_closed` — assert §14 contains
  `"CLOSED 2026-05-16"`.

---

## C-LOW-3 — `action_rev_search` `move_cursor` vs CMPDRIFT-6 flat-offset

### Problem

`input/_history.py:257`: `action_rev_search` calls
`self.move_cursor((0, len(...)))` — a 2-tuple form. CMPDRIFT-6 test
requires `_history_load`, `_exit_rev_mode`, `_rev_search_find` to use
the flat-offset `cursor_pos = len(...)` setter. `action_rev_search` is
not in that audit list; behaviour is correct either way.

### Fix

Add a code comment explaining the intentional asymmetry (entry-point
vs navigation):

```python
# input/_history.py:257
# Note: action_rev_search uses 2-tuple move_cursor by design — it is
# the rev-search entry point, not a navigation step. CMPDRIFT-6 audits
# only the navigation paths (_history_load, _exit_rev_mode,
# _rev_search_find) for flat-offset conversion. Do not "normalise" this
# to cursor_pos = len(...) without revising CMPDRIFT-6 scope.
self.move_cursor((0, len(text)))
```

### Tests (1)

- `test_action_rev_search_intent_commented` —
  `inspect.getsource(action_rev_search)`; assert source contains
  `"CMPDRIFT-6"` and `"entry point"`.

---

## C-LOW-4 — `_idle_placeholder` mismatch with concept doc mock

### Problem

`input/widget.py:153-176, 335-340`: default placeholder uses
`· @file · /cmd · $skill · !shell` (Latin midpoint, space-padded).
Concept doc mock for `NORMAL · NATURAL · NONE` shows
`Type a message @file /cmd !shell` (no midpoint separators,
no `$skill`).

### Fix

Update the concept doc mock to byte-exact match the code. Reasoning:
code is the more recent change; doc mock is schematic and out of date.

```markdown
## §placeholder mock — NORMAL · NATURAL · NONE
(byte-exact match to `input/widget.py:_idle_placeholder` default)
> Type a message · @file · /cmd · $skill · !shell
```

### Tests (1)

- `test_composer_concept_placeholder_mock_byte_exact` — extract the
  placeholder string from the concept doc by reading the markdown
  fenced block under "§placeholder mock" and stripping the leading
  `> ` (or `│ ❯ `) prompt prefix; read
  `input.widget.HermesInput._idle_placeholder` default; assert the
  extracted string equals the runtime default exactly. Do NOT do a
  raw string-equality on the unstripped doc line — the leading prompt
  glyphs would cause a vacuous mismatch. Use `.splitlines()` +
  `.lstrip("│ ❯> ")` (or equivalent) to recover the bare placeholder
  before comparing.

---

## C-LOW-5 — `_dym_timer` typed as `object | None`

### Problem

`input/widget.py:189`, `_autocomplete.py:147, 198`:
`self._dym_timer: "object | None" = None`. Deliberately loose;
`_cancel_dym_timer` calls `.stop()`. Tightening to `Timer | None`
makes the contract explicit.

### Fix

Forward-ref `Timer` and annotate:

```python
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from textual.timer import Timer

# widget.py:189
self._dym_timer: "Timer | None" = None
# _autocomplete.py:147, 198 — same annotation
```

### Tests (1)

- `test_dym_timer_annotated_timer_or_none` — `inspect.getsource` of
  widget.py near line 189; assert annotation reads `"Timer | None"`
  not `"object | None"`.

---

## C-LOW-6 — Drift §16 (no custom ARIA) — intentionally open

### Problem

`docs/composer-concept.md:328` drift §16: still open, no
implementation, candidate for future spec.

### Fix

Annotate §16 with "intentionally open" so it does not get accidentally
closed in a future sweep:

```markdown
## §16 — Custom ARIA
**Status:** INTENTIONALLY OPEN — candidate for future spec; no current
implementation. Re-evaluate when a11y review begins.
```

No code change.

### Tests (1)

- `test_composer_concept_drift_16_intentionally_open` — assert §16
  contains `"INTENTIONALLY OPEN"`.

---

## Implementation order

1. **A-MED-1, A-LOW-1, A-LOW-4** — services trivial cleanups (delete
   `__getattr__`, drop shim, add doc note in `base.py`).
2. **A-LOW-3** — promote log severity in `theme.py`. Single edit.
3. **A-LOW-2** — `WorkspaceService` docstring demote + placeholder
   pointer file. Cosmetic but reviewer-visible.
4. **C-MED-1** — `_apply_assist` shim deletion + test sweep. Touches
   `input/_history.py` and any composer test that depended on the
   shim. Highest risk in this spec; ship after the services cleanups
   are green.
5. **C-MED-2, C-MED-3, C-LOW-1, C-LOW-2, C-LOW-4, C-LOW-6** — single
   doc-edit pass on `docs/composer-concept.md` (close §9, §12, §14,
   §15, §16 + placeholder mock + v1.4 changelog block).
6. **C-LOW-3** — `action_rev_search` comment. Trivial.
7. **C-LOW-5** — `_dym_timer` annotation tightening. Trivial.

---

## Test file layout

```python
# tests/tui/test_app_composer_med_spec.py

# App + services
class TestAMed1BrowseServiceGetattr: ...        # 1 test
class TestALow1AppHooksServiceRetired: ...      # 1 test
class TestALow2WorkspaceServiceForwarder: ...   # 1 test
class TestALow3CopyFailureWarning: ...          # 1 test
class TestALow4AppServiceDocstring: ...         # 1 test

# Composer
class TestCMed1ApplyAssistShimRemoved: ...      # 2 tests
class TestCMed2ConceptDrift12Closed: ...        # 1 test
class TestCMed3ConceptDrift15Corrected: ...     # 1 test
class TestCLow1ConceptDrift9Updated: ...        # 1 test
class TestCLow2ConceptDrift14Closed: ...        # 1 test
class TestCLow3ActionRevSearchCommented: ...    # 1 test
class TestCLow4PlaceholderByteExact: ...        # 1 test
class TestCLow5DymTimerAnnotation: ...          # 1 test
class TestCLow6ConceptDrift16Intentional: ...   # 1 test
# Total: 15 tests
```

All tests use direct instantiation + `Mock`/`patch`. Concept-doc tests
read `docs/composer-concept.md` as a string; no mounted widgets.
