# UX Audit C — Affordance / Discoverability Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings F7, F8, F9, F10, F21, F22
**Test file:** `tests/tui/test_ux_audit_c_affordance.py`
**Estimated tests:** 17

---

## Summary

Closes five discoverability gaps where features exist but users can't find
them: the unrendered remediation hint contracted by concept §C-2, hidden
ghost-text legend in compact density, the unreachable session panel
(SessionBar `display:none` with no S-key hint), dynamic header tooltip
context, and SkillPicker footer hint inconsistencies.

Touches `tool_blocks/_header.py`, `widgets/status_bar.py`,
`overlays/skill_picker.py`, `input/widget.py`, `app.py`, and `hermes.tcss`.
No state-machine or service changes.

**Note — C4 removed from scope:** Textual 8.x does not reserve layout space
for `display: none` widgets. The reported 24-column HintBar truncation was a
false premise; no CSS width change is needed.

---

## C1 — Implement `_remediation_hint` for collapsed-error headers

### Problem

`hermes_cli/tui/tool_blocks/_header.py:148`: `self._remediation_hint = None`
is declared but never assigned or rendered. Concept §C-2 promises "collapsed
error rows show a remediation hint." Currently a collapsed errored ToolPanel
shows just `"ERR"` with no hint about recovery action.

### Fix

1. Wire `_remediation_hint` from the view-state on header build.
   `_view_state` lives on `ToolPanel` (accessed via `self._panel`), not on
   `ToolHeader` directly. Use `self.collapsed` (the Textual reactive, default
   `True` — `True` means collapsed, `False` means expanded); there is no
   `self._collapsed`:

   ```python
   def _refresh_remediation_hint(self) -> None:
       view = getattr(self._panel, "_view_state", None) if self._panel else None
       if view is None or not view.is_error or not self.collapsed:
           self._remediation_hint = None
           return
       category = getattr(view, "error_category", None)
       # error_category may be stored as an ErrorCategory enum instance.
       # ErrorCategory is a StrEnum (class ErrorCategory(str, Enum)), so
       # ErrorCategory(str, Enum) instances compare equal to strings for dict.get()
       # (StrEnum equality means d.get(ErrorCategory.TIMEOUT) == d.get("timeout")).
       # The .value normalization is kept for defensive clarity:
       # ErrorCategory(str, Enum) instances compare equal to their string values
       # (dict lookup works without normalization). The hasattr guard is kept for
       # defensive clarity — it is a no-op for StrEnum but documents intent.
       if hasattr(category, "value"):
           category = category.value
       self._remediation_hint = _REMEDIATION_BY_CATEGORY.get(category)
   ```

   **Sync note:** `view.is_error` and `self._tool_icon_error` are always in sync
   by the time `watch_collapsed` fires. `set_error()` (which sets
   `_tool_icon_error = True`) is called before the state watcher that drives
   `watch_collapsed`, so using `view.is_error` as the gate here is safe and
   consistent with the ERR pin block's own `self._tool_icon_error` guard in
   `_render_v4`.

2. Define the lookup table at module level with keys matching `ErrorCategory`
   StrEnum `.value` strings exactly (errno-style names are uppercase; semantic
   names are lowercase — see `hermes_cli.tui.services.error_taxonomy`):

   ```python
   _REMEDIATION_BY_CATEGORY = {
       "EACCES":  "→ Approve & retry",
       "timeout": "→ Retry",
       "EINVAL":  "→ Edit args",
       "usage":   "→ Edit args",
       "ENOENT":  "→ Edit path",
       "ENOTDIR": "→ Edit path",
       "signal":  "→ Resume",
       # "error" (UNKNOWN), "ENETUNREACH", "runtime" — no hint
   }
   ```

3. Render the hint **inside the ERR pin branch** of `_render_v4`. The ERR
   cell rule unconditionally replaces `tail_segments` with a fixed list.
   Appending the hint *before* that block is dead code. Add only the
   `if self._remediation_hint:` block immediately after the existing
   `tail_segments = [...]` assignment — do not change the existing two elements:

   ```python
   # Inside the existing ERR pin block (self._tool_icon_error == True):
   # --- existing code, do not change ---
   tail_segments = [
       ("error-category", ...),   # existing element, unchanged
       ("outcome", ...),           # existing element, unchanged
   ]
   # --- new code, add after the existing assignment ---
   if self._remediation_hint:
       tail_segments.append(
           ("remediation", Text(f"  {self._remediation_hint}", style="dim"))
       )
   ```

   The ERR pin block has a code comment that currently reads something like
   `# exactly 2 chips, no trim, no elision at any tier`. Update it to reflect
   the new maximum: `# up to 3 chips (error-category, outcome, optional
   remediation), no trim, no elision at any tier`. This preserves the intent
   of the comment (no elision guarantee) while correcting the count.

4. Call `_refresh_remediation_hint()` from two hooks:
   - `watch_collapsed(self, value: bool)` — Textual calls `watch_<attr>` if the
     method EXISTS on the class whenever the reactive changes (Textual does not
     auto-create the method — you must define it). As of this spec, `ToolHeader`
     has **no existing `watch_collapsed` body** — create it. The reactive
     declaration already triggers repaints; the watcher is solely for calling
     `_refresh_remediation_hint`. This is the primary fire path.
   - `_on_axis_change` state branch — the existing `if axis == "state"` block
     contains one inner conditional `if new in (COMPLETING, DONE, ERROR,
     CANCELLED) and self._streaming_kind_hint is not None:`. The new check goes
     **alongside** that inner block (same indentation level), not inside it —
     placing it inside would gate it on `_streaming_kind_hint is not None`,
     making it near-dead:

     ```python
     # In _on_axis_change, within the existing axis == "state" block:
     if new in (COMPLETING, DONE, ERROR, CANCELLED) and self._streaming_kind_hint is not None:
         ...  # existing logic, unchanged
     # New lines — alongside (same indentation), NOT inside, the existing block:
     if new == ToolCallState.ERROR:
         self._refresh_remediation_hint()
         if self.is_attached:
             self.refresh()
     ```

     `view.is_error` is set in `_terminalize_tool_view` at line 938 (see comment
     "Mirror is_error... BEFORE the state write"), so `view.is_error` IS True
     by the time `_on_axis_change` fires. The `if self.is_attached: self.refresh()`
     call is required here because `watch_collapsed` is only invoked when the
     `collapsed` reactive **changes value**. If the header is already collapsed
     when the ERROR state arrives (user collapsed the panel before the tool
     finished), `collapsed` does not change, `watch_collapsed` never fires, and
     `_render_v4` never picks up the newly written `_remediation_hint`. The
     explicit `refresh()` guarantees the hint is painted immediately. For the
     normal flow (header was expanded, then collapses on error), `watch_collapsed`
     fires first, sets the hint AND triggers Textual's automatic repaint via
     `repaint=True` — the explicit `refresh()` here adds one redundant repaint,
     which is a negligible cost (single frame, no observable flicker) compared to
     the alternative of the hint silently never appearing on pre-collapsed headers.

### Behavior table

| collapsed | is_error | error_category   | Hint shown                        |
|-----------|----------|------------------|-----------------------------------|
| False     | any      | any              | No                                |
| True      | False    | any              | No                                |
| True      | True     | None             | No                                |
| True      | True     | `"error"`        | No — `UNKNOWN.value == "error"`, not in table |
| True      | True     | `"timeout"`      | "→ Retry"                         |
| True      | True     | `"EACCES"`       | "→ Approve & retry"               |
| True      | True     | `"usage"`        | "→ Edit args"                     |

Values not in `_REMEDIATION_BY_CATEGORY` (`"error"`, `"ENETUNREACH"`,
`"runtime"`) fall through to `None` = no hint shown.

**Note:** In production, `error_category` on the view-state is stored as an
`ErrorCategory` enum instance (e.g., `ErrorCategory.TIMEOUT`). After the
`.value` normalization in `_refresh_remediation_hint`, the lookup key becomes
`"timeout"`. The table above shows post-normalization `.value` strings.

### Tests (5)

- `test_remediation_none_when_expanded` — `collapsed=False`; hint is None.
- `test_remediation_none_when_no_error` — `collapsed=True`, `is_error=False`;
  hint is None.
- `test_remediation_renders_for_known_category` — `collapsed=True`,
  `is_error=True`, `error_category="timeout"`; rendered text contains "→ Retry".
- `test_remediation_falls_through_unknown_category` — `error_category=
  "alien_thing"`; hint is None.
- `test_remediation_normalises_enum_category` — pass
  `error_category=ErrorCategory.TIMEOUT` (enum instance, not a string);
  assert `_remediation_hint == "→ Retry"`. This covers the `hasattr(.value)`
  normalization branch — the production code path.

**Test construction:** `collapsed` is a Textual `reactive[bool]` (data
descriptor). Both `setattr(h, "collapsed", True)` and direct `__dict__` writes
fail on a `__new__`-constructed instance because Textual's `Reactive.__set__`
and `Reactive.__get__` both check `hasattr(obj, "_id")` (set by Textual's own
`__init__`) and raise `ReactiveError` if it is missing. Do NOT use plain
`object.__new__(ToolHeader)` + `setattr` for `collapsed`.

Instead, create an isolated subclass that shadows `collapsed` with a plain
property, then construct via `__new__` on that subclass. Use a fresh subclass
per test class (not per test method) to avoid property-mock leakage across
the pytest session:

```python
class _TestHeader(ToolHeader):
    @property
    def collapsed(self):
        return self.__dict__.get("_test_collapsed", False)

# In each test:
h = object.__new__(_TestHeader)
h.__dict__["_test_collapsed"] = True   # True = collapsed
h.__dict__["_panel"] = SimpleNamespace(
    _view_state=SimpleNamespace(is_error=True, error_category="timeout")
)
h._refresh_remediation_hint()
assert h._remediation_hint == "→ Retry"
```

`_remediation_hint` is a plain instance attr (not a reactive); the assignment
inside `_refresh_remediation_hint` writes to `h.__dict__` directly. All 5 C1
tests and all 3 C5 tests must use this isolated-subclass pattern.

**Important:** `_TestHeader.collapsed` is a read-only property (no setter). Do
NOT use `h.collapsed = True` — it raises `AttributeError`. Always use direct
dict injection `h.__dict__["_test_collapsed"] = True` to control the returned
value. The property getter reads from `self.__dict__.get("_test_collapsed", False)`.

`ToolCallState` in `_on_axis_change` is available via a local import
(`from hermes_cli.tui.services.tools import ToolCallState`) that lives inside
the `if axis == "state":` block, one line before the existing inner conditional.
There is no module-level `ToolCallState` import. The new
`if new == ToolCallState.ERROR:` line is in the same block scope and uses the
existing local import — do NOT add a second import anywhere.

---

## C2 — Compact-mode ghost-text affordance via HintBar

### Problem

`hermes.tcss:369-371`:
`.density-compact InputLegendBar.--legend-ghost { display: none; }` hides the
Tab/ghost-text affordance row in compact mode. New users on small terminals
never discover ghost-text completion.

### Fix

**Architecture note:** `_build_hints()` is the module-level function in
`status_bar.py` whose result is cached by `_hints_for(phase, key_color)`.
`HintBar` (not `StatusBar`) calls `_hints_for` and owns hint rendering.
`StatusBar.render()` is a completely separate path (model name, context bar,
tok/s counter) and never calls `_build_hints`. All wiring in this section
targets `HintBar`.

**Step A — expose density tier on HermesApp:**

Add `status_density_tier: reactive[str] = reactive("default")` to `HermesApp`
alongside the other `status_*` reactives. The initial value `"default"` matches
`DensityTier.DEFAULT.value` so the HintBar comparison below starts correct.
Wire it in `app.py`'s `watch_compact`. Note: `watch_compact` in `app.py` is a
stub that delegates to `self._svc_watchers.on_compact(value)` — the actual
compact logic lives in `WatchersService.on_compact`. Add the reactive write
**before** the delegation call so `status_density_tier` is already updated when
`on_compact` runs (prevents a window where density tier lags behind compact
state). The assignment is safe before delegation: `WatchersService.on_compact`
does not write `status_density_tier` (it handles layout/CSS, not reactive
flags).

Add the import to `app.py` at module level if not already present:
`from hermes_cli.tui.tool_panel.density import DensityTier`.

```python
# app.py — watch_compact stub:
def watch_compact(self, value: bool) -> None:
    self.status_density_tier = DensityTier.COMPACT.value if value else DensityTier.DEFAULT.value
    self._svc_watchers.on_compact(value)   # existing delegation — keep as-is
```

TRACE density is per-panel (not app-global), so it is **not** wired here.
The Tab hint is only shown when compact mode is active (`DensityTier.COMPACT`).
TRACE is intentionally excluded from this spec: TRACE is a per-panel debug
mode, not a user-facing density toggle, and showing navigation hints there is
out of scope. If a TRACE panel also hides the ghost-text legend, that is a known
limitation — address it in a follow-on spec.

**Step B — expose ghost-suggestion state on HermesApp:**

**Critical architecture note:** `HermesInput` extends `TextArea`.
`TextArea` declares `suggestion: reactive[str] = reactive("")` as a class-level
reactive descriptor. `HermesInput` currently shadows it with
`suggestion: str = ""` (a plain string class attribute), which prevents
TextArea from using its reactive descriptor for `suggestion` on HermesInput
instances.

**Do NOT convert `HermesInput.suggestion` to `reactive[str]`.** Doing so would
create a NEW reactive data descriptor in `HermesInput.__dict__` that intercepts
every `self.suggestion = ...` write — including the writes that TextArea itself
makes on keystrokes (e.g., clearing the ghost-text when the typed prefix no
longer matches). This would drive `app.status_ghost_suggestion = False` on
every keystroke that doesn't complete a suggestion, causing the Tab hint to
flicker off while the user is typing. The plain-string shadow must remain.

Instead, propagate the ghost state directly from `_resolve_assist` at the end
of each branch. `_resolve_assist` is the single production write site for
`self.suggestion` (in production, `_apply_assist` always delegates to
`_resolve_assist` and returns early — lines 49–52 of `_history.py` are only
reached for test fakes). Verify that `input/widget.py` has
`import logging; _log = logging.getLogger(__name__)` at module level (add it
if missing):

The propagation snippet is:

```python
try:
    self.app.status_ghost_suggestion = bool(self.suggestion.strip())
except Exception:
    # Expected before mount (NoActiveAppError) or on non-HermesApp pilots.
    _log.debug("_resolve_assist: could not propagate ghost state to app")
```

Add this inside **each branch**, before its `return`. Four branch-specific
notes:

**NONE branch** — `self.suggestion = ""` is assigned at line 265, before
`return` at line 268. `bool("".strip())` is always `False`. Place the
propagation snippet after the `self.suggestion = ""` assignment.

**GHOST branch** — `self.suggestion = suggestion` is assigned at line 272,
before `return` at line 273. `bool(suggestion.strip())` is `True` when a
non-empty suggestion is set. Place the propagation snippet after the
`self.suggestion = suggestion` assignment.

**OVERLAY branch** — `self.suggestion = ""` is assigned at line 275 —
**before** the `if self._completion_overlay_active: return` guard at line 277.
Both exit points (early return and normal return) therefore have `self.suggestion`
already cleared. The standard `bool(self.suggestion.strip())` snippet (evaluating
`False` in both cases) is correct for both exits. This branch has two `return`
statements; add the propagation snippet before **both**. An implementer who adds
it only before the final `return` will silently leave `status_ghost_suggestion`
stale (`True` from a prior GHOST call) when `_completion_overlay_active=True`.

**PICKER branch** — this branch **never writes `self.suggestion`**; it only
opens the skill picker. Do NOT use `bool(self.suggestion.strip())` here — that
would read a stale value from a prior GHOST call and propagate `True` while the
skill picker is open. Instead propagate `False` explicitly:

```python
try:
    self.app.status_ghost_suggestion = False
except Exception:
    _log.debug("_resolve_assist: could not propagate ghost state to app")
```

Do NOT add propagation after the final `if kind is AssistKind.PICKER:` block
— every branch of `_resolve_assist` returns early, so code placed after line 287
is unreachable (the only exit after the last branch is `raise ValueError(...)`).

**What the guard catches:** The two expected failure modes are:
1. Widget not yet mounted — `self.app` raises `NoActiveAppError` (caught).
2. App has no `status_ghost_suggestion` attr — raises `AttributeError` (caught).
Omit `exc_info=True` here — this is an expected-at-startup failure on a hot
path; building a full traceback object on every early keystroke is wasteful. Per
project severity guidance, `_log.debug(msg)` without `exc_info` is correct for
"teardown/best-effort failure where partial failure is fine."

Add `status_ghost_suggestion: reactive[bool] = reactive(False)` to
`HermesApp`.

**Step C — HintBar watches both and appends the dynamic suffix in `render()`:**

**Append** the two new attrs to the existing `HintBar.__init__` body — do not
create a new `__init__`. The existing `__init__` already initializes several
phase/width attrs. Do not use `on_mount` for these attrs — Textual may call
`render()` before `on_mount` fires, so `__init__` is the only safe location:

```python
self._density_tier: str = DensityTier.DEFAULT.value
self._has_ghost_suggestion: bool = False
```

**Append** these two lines inside the **existing** `HintBar.on_mount()` body —
do not replace the body. The existing `on_mount` already calls
`self.watch(self.app, "status_streaming", ...)` and initializes `self._kind_chip`;
replacing it would silently drop those watchers:

```python
self.watch(self.app, "status_ghost_suggestion", self._on_ghost_change)
self.watch(self.app, "status_density_tier", self._on_density_tier_change)
```

`_on_ghost_change(value: bool)` and `_on_density_tier_change(value: str)` each
store the value as a plain attr and call `self.refresh()`.

The dynamic Tab suffix must live outside the cached `_build_hints()` path.
Extract a helper method on `HintBar` so the logic is directly testable without
a running Textual app. `HintBar.render()` computes its bucket inline from
`content_size.width` — there is no `_width_bucket` attribute. The helper takes
the bucket name explicitly:

```python
def _tab_hint_suffix(self, bucket: str, k: str) -> str:
    if (self._density_tier == DensityTier.COMPACT.value
            and self._has_ghost_suggestion
            and bucket in ("long", "medium")):
        return _SEP + f"[bold {k}]Tab[/] suggest"
    return ""
```

The `bucket in ("long", "medium")` condition intentionally excludes `"short"`
(width 48–78 cols). At those widths the main action hints already compete for
space and adding the Tab hint would cause visual crowding. The ghost-text row
CSS rule hides the legend at all narrow widths regardless, so omitting the
suffix from `short` does not create a new discoverability gap compared to the
status quo.

`_SEP` is a module-level constant in `status_bar.py` (line 44:
`_SEP = " [dim]·[/dim] "`). Since `HintBar` lives in the same module,
`_tab_hint_suffix` can reference `_SEP` directly — no import needed.

In `HintBar.render()`, restructure the existing width branches to produce an
explicit `bucket` variable, then append the suffix. The existing fallback on
the wide branch is `hints["medium"]` (not `hints["minimal"]`) — preserve it:

Replace from the `if w >= 118:` line through `return Text.from_markup(variant)`
(do NOT replace the existing `hints = _hints_for(...)` line above it — that
stays as-is). The existing `key_color = self._get_key_color()` and
`hints = _hints_for(self._phase, key_color)` lines remain unchanged above.

**Variable rename:** the existing code uses `variant` as the local name for the
selected hint string. The replacement block uses `bucket` (str) and `hint_text`
(str) instead of `variant`. Remove all uses of `variant` — after applying the
replacement, `variant` no longer exists in the method. `hint_text` remains a
plain `str` until `Text.from_markup(hint_text)` converts it — do NOT convert it
to `Text` before the `_tab_hint_suffix` concatenation or the `+` operator will
fail (Rich `Text` does not support `str` concatenation via `+`):

```python
# Replace: if w >= 118: ... return Text.from_markup(variant)
if w >= 118:
    bucket, hint_text = "long", hints.get("long", hints["medium"])
elif w >= 78:
    bucket, hint_text = "medium", hints["medium"]
elif w >= 48:
    bucket, hint_text = "short", hints["short"]
else:
    bucket, hint_text = "minimal", hints["minimal"]
hint_text = hint_text + self._tab_hint_suffix(bucket, key_color)
return Text.from_markup(hint_text)  # replaces: return Text.from_markup(variant)
```

Note: `_build_hints` returns `{"long": long_, "medium": ..., "short": ...,
"minimal": ...}` — the dict key is `"long"` (the local variable is named
`long_` to avoid shadowing, but the key is `"long"`).

Import at `HintBar`'s module top:
```python
from hermes_cli.tui.tool_panel.density import DensityTier
```

### Tests (4)

- `test_hintbar_shows_tab_hint_in_compact_with_ghost` — set `_density_tier =
  DensityTier.COMPACT.value`, `_has_ghost_suggestion = True`; call
  `bar._tab_hint_suffix("long", "cyan")`; assert `"Tab"` in result.
- `test_hintbar_hides_tab_hint_no_ghost` — `_has_ghost_suggestion = False`;
  assert `"Tab"` not in `_tab_hint_suffix("long", "cyan")`.
- `test_hintbar_hides_tab_hint_in_default_tier` — `_density_tier =
  DensityTier.DEFAULT.value`; assert `"Tab"` not in result.
- `test_ghost_suggestion_propagated_from_resolve_assist` — integration:
  requires a Textual pilot. Define a minimal app fixture in the test file itself:

  ```python
  class _MinimalApp(App):
      CSS = ""
      status_ghost_suggestion: reactive[bool] = reactive(False)

      def compose(self):
          yield HermesInput()
  ```

  Then: `async with _MinimalApp().run_test() as pilot:`. Retrieve the input
  widget (`hermes_input = pilot.app.query_one(HermesInput)`), call
  `hermes_input._resolve_assist(AssistKind.GHOST, "some_suggestion")` then
  `await pilot.pause()` and assert `app.status_ghost_suggestion is True`.
  **Do not** test via `hermes_input.suggestion = "..."` — that bypasses
  `_resolve_assist` and would not trigger the propagation. One `await
  pilot.pause()` is sufficient — Textual flushes pending callbacks within one
  message-loop cycle in Textual 8.2.x. If flaky, add a second `pause()`.
  Do **not** use `HermesApp` directly — it crashes with VarSpec error on
  `run_test()`. Note: `HermesInput.on_mount` calls `_load_history()` (guarded
  by `try/except OSError`) and `_sync_height_to_content()` (may produce layout
  warnings — expected noise, not a test setup error).

**Test construction (C2 first three):** Instantiate `HintBar` via
`object.__new__(HintBar)`, manually set `_density_tier` and
`_has_ghost_suggestion` as instance attrs, and call `_tab_hint_suffix("long",
"cyan")`. `object.__new__` skips `__init__`, so neither `_density_tier` nor
`_has_ghost_suggestion` is pre-populated — set them explicitly before calling
the helper. No Textual pilot needed. Note: unlike `ToolHeader.collapsed`,
`_density_tier` and `_has_ghost_suggestion` are plain attrs (not reactives),
so `object.__new__` + `setattr` is safe here.

Note also: `Widget.watch(self.app, attr, cb)` in `on_mount` returns `None` —
do not store the return value. Textual auto-unregisters watchers on unmount.

---

## C3 — S-key hint for SessionBar in HintBar idle phase

### Problem

`hermes.tcss:256-257`: `SessionBar { display: none !important; }` with
comment "indicator folded into StatusBar; use S key for session panel" — but
no UI element advertises the S key. New users can't reach the session panel.

### Fix

`status_bar.py` owns `_build_hints`. The hint composition for idle/default
density uses `_fmt(...)` which caps at `HINT_MAX_PRIMARY = 3`. Appending inside
`_fmt([...])` would silently drop the S-key. Instead, append it **outside**
`_fmt` as a suffix on the `long_` and `medium` variants only.

The S-hint is static (unconditional), so it is safe to place inside
`_build_hints` — unlike C2's dynamic suffix, it does not depend on per-instance
state and the cached result is always correct.

Add `KEY_S = "S"` as a module-level constant alongside the other `KEY_*`
constants (per the E4 key-symbol convention). Note: existing `KEY_*` constants
cover control/function keys; `KEY_S` is a letter key. The constant exists for
the same reason as other `KEY_*` constants — it appears in a user-visible hint
and must be consistent if the binding ever changes. Do not use the string `"S"`
inline.

Apply the patch **only inside the `if phase == "idle":` branch**, not the
fallback `else` branch (which handles unknown phases and must not show the
S-hint):

```python
# In _build_hints, idle phase — change only the long_ assignment:
_s_hint = f"[bold {k}]{KEY_S}[/] [dim]session[/dim]"

long_   = _fmt([...existing entries...]) + _SEP + _s_hint
medium  = long_   # leave this line unchanged; it inherits the suffix from long_
short   = _fmt([...existing short entries...])   # omit: too narrow for S hint
minimal = f"[bold {k}]F1[/]"                    # unchanged
```

The only line to change is the `long_` assignment. Leave `medium = long_`
exactly as-is — do not convert it to a separate string expression. Because
`long_ = ... + _s_hint` runs first and `medium = long_` is the immediately
following line, changing only the `long_` assignment is sufficient; `medium`
is assigned the updated string in the same sequential pass. If the two lines
are ever separated by a future refactor, `medium` would need to be updated
independently — that is a future-author concern, not the current implementer's.

The `short` and `minimal` variants are **unchanged** — do not modify them.
Only `long_` is patched; `medium` picks up the change via sequential assignment.

The dict returned is `{"long": long_, "medium": medium, "short": short,
"minimal": minimal}` — key is `"long"` (not `"long_"`; the Python local is
named `long_` to avoid shadowing the builtin, but the dict key is `"long"`).

**Cache note:** `_hints_for` caches by `(phase, key_color)`. Because the
S-hint is static, the cached result is always correct once `_build_hints` is
patched. Tests for C3 should call `_build_hints` directly (bypassing
`_hints_for`) to avoid stale-cache issues from other tests running before this
one. If a test does use `_hints_for`, clear the module-level cache before each test.
The C3 tests in `test_ux_audit_c_affordance.py` use pytest (not `unittest.TestCase`),
so `setUp` is not called. Use an `autouse` fixture instead:

```python
from hermes_cli.tui.widgets.status_bar import _hint_cache, _build_hints
# _hint_cache is confirmed as a module-level dict at line 42 of status_bar.py:
# _hint_cache: dict[tuple[str, str], dict[str, str]] = {}

@pytest.fixture(autouse=True)
def _clear_hint_cache():
    _hint_cache.clear()
    yield
    _hint_cache.clear()
```

**`HINT_MAX_PRIMARY` bypass:** `_fmt([...])` caps output at `HINT_MAX_PRIMARY = 3`
visible tokens. By appending `_SEP + _s_hint` *outside* `_fmt`, the S-hint
intentionally bypasses that cap and produces 4 visible tokens in `long_` and
`medium`. This is by design — the S-hint is a navigation pointer, not a primary
action hint, and the 4-token `long_`/`medium` still fits comfortably inside the
118+ / 78+ column budgets. The `short` and `minimal` variants are unchanged and
remain within the cap. Note: `test_invariants.py` IL-3 audits `_collect_hints` (tool-block action
hints), not `status_bar.py` hint text — it does not need updating. If any other
future test explicitly counts hint tokens in `_build_hints` output and fails,
the bypass is intentional — update that test's expected count for the
`long`/`medium` variants in `idle` phase.

### Tests (2)

- `test_idle_default_hint_contains_s_session` — call `_build_hints("idle", k)`
  directly; inspect the `"long"` key; assert both `"S"` and `"session"` in
  rendered hint text.
- `test_idle_minimal_hint_omits_s_session` — inspect the `"minimal"` key;
  assert `"session"` not in rendered hint text.

---

## C5 — Dynamic ToolHeader tooltip text

### Problem

`hermes_cli/tui/tool_blocks/_header.py`: `_tooltip_text` is a class-level
string `"Left-click: open/collapse  Right-click: menu"` (declared near the top
of `ToolHeader` alongside other class-level attrs). For a collapsed ERR row the
hover affordance is generic and wastes a chance to surface context.

### Fix

Add `_compute_tooltip_text()` method and override `_show_tooltip()` to
refresh `self._tooltip_text` before the tooltip widget is mounted. This is the
correct hook — `TooltipMixin._show_tooltip()` reads `self._tooltip_text`
directly; there are no `self.tooltip = self._tooltip_text` assignment sites to
redirect.

```python
def _compute_tooltip_text(self) -> str:
    view = getattr(self._panel, "_view_state", None) if self._panel else None
    if self.collapsed and view and view.is_error:
        return "Click to expand error detail · Right-click for menu"
    if self.collapsed:
        return "Click to expand · Right-click for menu"
    # When expanded, preserve the existing full-path tooltip behavior: line ~536
    # sets self._full_path when the displayed label is truncated. Return it here
    # so the path tooltip is not silently replaced with the collapse hint.
    # Behavioral change: originally _tooltip_text was set to _full_path only
    # for truncated paths (non-truncated expanded headers kept the class-level
    # default "Left-click: open/collapse  Right-click: menu"). Now all expanded
    # headers with a path show the full path; others show "Click to collapse..."
    # The class-level default is intentionally NOT updated — it serves as fallback
    # for contexts where _show_tooltip is never called (e.g., accessibility tools
    # that read the default before hover). Wording difference between the class-
    # level default and the computed fallback is intentional.
    return getattr(self, "_full_path", None) or "Click to collapse · Right-click for menu"

def _show_tooltip(self) -> None:
    self._tooltip_text = self._compute_tooltip_text()
    super()._show_tooltip()
```

The class-level `_tooltip_text = "..."` fallback remains for contexts where
`_show_tooltip` is not called (e.g., test construction without a mounted app).
Inside `_render_v4`, there is a conditional block guarded by
`if self._path_clickable and self._full_path and ...` that contains two
assignments: `self._full_path = ...` (or similar path capture) and
`self._tooltip_text = self._full_path`. The `self._tooltip_text = ...`
assignment is now superseded — `_compute_tooltip_text()` reads `_full_path`
directly at hover time, making the per-render write redundant. Remove the
`self._tooltip_text = self._full_path` line from that conditional block.
The block should keep setting `self._full_path` unchanged.

**Guard safety:** `TooltipMixin.on_mouse_enter` (not `_show_tooltip`) contains
the guard `if not self._tooltip_text: return` at `tooltip.py:55`. Removing the
per-render write does NOT break this guard because `_tooltip_text` is a
class-level attribute with a non-empty default value (`"Left-click:
open/collapse  Right-click: menu"`). That default is always present on any
`ToolHeader` instance; `not self._tooltip_text` is always `False` and the guard
is always passed. `_show_tooltip` (line 69) has no such guard — it runs
unconditionally after the timer fires.

### Tests (3)

- `test_tooltip_collapsed_error` — `collapsed=True`, `view.is_error=True`;
  call `header._compute_tooltip_text()` directly; assert result contains
  `"error detail"`.
- `test_tooltip_collapsed_no_error` — `collapsed=True`, `view.is_error=False`;
  assert result contains `"expand"` and not `"error"`.
- `test_tooltip_expanded` — `collapsed=False`; assert result contains
  `"collapse"`.

**Test construction:** `collapsed` is a reactive data descriptor — do NOT use
plain `object.__new__(ToolHeader)` + `setattr`. Use the same isolated subclass
pattern from C1 (a test-file-level `_TestHeader5` subclass with
`collapsed = property(...)`).

All three C5 tests must set `_panel` in the instance dict — `_compute_tooltip_text`
reads `self._panel` on its first line (before evaluating `self.collapsed`).
The access is guarded (`if self._panel else None`), so a missing `_panel` in
`instance.__dict__` would raise `AttributeError` (not safely return `None`)
because `__init__` was skipped. Always set it explicitly:

```python
class _TestHeader5(ToolHeader):
    @property
    def collapsed(self):
        return self.__dict__.get("_test_collapsed", False)

# test_tooltip_collapsed_error:
h = object.__new__(_TestHeader5)
h.__dict__["_test_collapsed"] = True
h.__dict__["_panel"] = SimpleNamespace(
    _view_state=SimpleNamespace(is_error=True)
)
assert "error detail" in h._compute_tooltip_text()

# test_tooltip_collapsed_no_error:
h = object.__new__(_TestHeader5)
h.__dict__["_test_collapsed"] = True
h.__dict__["_panel"] = SimpleNamespace(
    _view_state=SimpleNamespace(is_error=False)
)
assert "expand" in h._compute_tooltip_text() and "error" not in h._compute_tooltip_text()

# test_tooltip_expanded:
h = object.__new__(_TestHeader5)
h.__dict__["_test_collapsed"] = False
h.__dict__["_panel"] = None  # _compute_tooltip_text uses getattr for _panel check
# Do NOT set _full_path — __init__ is skipped so it's absent; getattr returns None
assert "collapse" in h._compute_tooltip_text()
```

---

## C6 — SkillPicker footer hint formatting + clarity

### Problem

`hermes_cli/tui/overlays/skill_picker.py:127-129`:
`"[Enter] invoke · [Tab] insert · [?] open SKILL.md · [Esc] cancel"` —

- `[?]` is literal bracket text, not colored Rich markup like other hint keys.
- "invoke" vs "insert" jargon unclear to newcomers.

### Fix

Extract footer-string construction into a static helper so it can be unit-tested
without a Textual pilot. Keep `Static("", id="picker-footer")` in `compose()`.
In `on_mount()`, call the helper and apply the result:

```python
@staticmethod
def _build_footer_text(k: str) -> str:
    return (
        f"[bold {k}]Enter[/] run  ·  "
        f"[bold {k}]Tab[/] paste  ·  "
        f"[bold {k}]?[/] view docs  ·  "
        f"[bold {k}]Esc[/] cancel"
    )
```

The existing `on_mount` in `skill_picker.py` (line 131) contains:
`self.add_class("--modal")`, `self.border_title = ...`, `self._load_candidates()`,
`self._rebuild_list()`, `self._refresh_detail()`, and a focus call. **Append**
the footer update block at the end of the existing body — do not replace it:

```python
def on_mount(self) -> None:
    # ... existing on_mount body unchanged above this line ...
    try:
        # Use "primary" (not "accent-interactive") — SkillPickerOverlay is a modal,
        # not a status widget. "primary" matches the existing picker key-chip
        # color convention used in other overlays.
        k = self.app.get_css_variables().get("primary", "cyan")
    except Exception:
        # get_css_variables() may raise before CSS is fully resolved;
        # unstyled fallback is functionally identical to the user.
        # exc_info=True required by project exception-handling contract.
        _log.debug("SkillPickerOverlay.on_mount: get_css_variables failed", exc_info=True)
        k = ""
    footer_text = self._build_footer_text(k) if k else (
        # Fallback plain text — must stay in sync with _build_footer_text verbs.
        "Enter run  ·  Tab paste  ·  ? view docs  ·  Esc cancel"
    )
    self.query_one("#picker-footer", Static).update(footer_text)
```

Wording: "invoke" → "run", "insert" → "paste", "open SKILL.md" → "view docs".

### Tests (3)

- `test_skill_picker_footer_uses_colored_key_markup` — call
  `SkillPickerOverlay._build_footer_text("cyan")` directly; assert result matches
  `r"\[bold [^\]]+\]Enter\[/\]"` (use `[^\]]+` not `\w+` since color values
  may be hex strings like `#5f87d7`). No pilot needed.
- `test_skill_picker_footer_uses_user_friendly_verbs` — call
  `SkillPickerOverlay._build_footer_text("cyan")`; assert `"run"`, `"paste"`,
  `"view docs"` in result; assert `"invoke"` and `"insert"` not in result.
- `test_skill_picker_footer_fallback_verbs_match_builder` — assert that each
  verb from the plain-text fallback string (`"run"`, `"paste"`, `"view docs"`,
  `"cancel"`) also appears in `SkillPickerOverlay._build_footer_text("cyan")`, so the
  two paths can't silently drift.

---

## Implementation order

1. **C3** first — static S-hint inside `_build_hints`; no coupling.
2. **C2** — propagate ghost state from `_resolve_assist` to `status_ghost_suggestion`;
   `status_density_tier` on HermesApp from `watch_compact`; HintBar init +
   watcher wiring; dynamic Tab suffix in `HintBar.render()`. **Do NOT convert
   `HermesInput.suggestion` to reactive** (see Step B warning).
3. **C5** — `_compute_tooltip_text()` + `_show_tooltip()` override; small.
4. **C6** — SkillPicker `on_mount` footer; isolated.
5. **C1** last — lookup table, ERR pin branch render, two refresh hooks.

---

## Test file layout

```python
# tests/tui/test_ux_audit_c_affordance.py

class TestC1RemediationHint: ...    # 5
class TestC2GhostTextHint: ...      # 4 (includes wiring integration test)
class TestC3SessionHint: ...        # 2
class TestC5HeaderTooltip: ...      # 3
class TestC6SkillPickerFooter: ...  # 3
# Total: 17 tests
```

C1/C5 tests use `_FakeViewState = SimpleNamespace(is_error=..., error_category=...)`.
C2 first three tests instantiate `HintBar` via `__new__`; the fourth uses a
Textual pilot with a minimal app fixture (not `HermesApp`). C3 tests call
`_build_hints` directly. C6 tests assert on the footer string directly.
