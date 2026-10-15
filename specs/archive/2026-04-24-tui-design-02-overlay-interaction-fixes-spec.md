# TUI Design 02 — Overlay Interaction Fixes Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** OVERLAY-1, OVERLAY-2, OVERLAY-3
**Test files:** `tests/tui/test_overlay_interaction_fixes.py`, `tests/tui/test_config_overlay.py`
**Estimated tests:** 7 new tests + 4 existing ConfigOverlay test updates

---

## Summary

Fix modal interaction failures in ConfigOverlay and InterruptOverlay: remove or wire no-op config buttons, focus the new-session branch input immediately, and expose the existing SUDO/SECRET reveal shortcut in the UI.

---

## OVERLAY-1 — Config options tab presents buttons with no handlers

### Problem

`hermes_cli/tui/overlays/config.py:L144-L169` renders Options buttons for bold keywords, cursor colour, animation colour, and spinner style:

```python
yield Button("✓ On", id="co-bold-on", classes="co-btn")
yield Button("  Off", id="co-bold-off", classes="co-btn")
yield Button("cream", id="co-cur-cream", classes="co-btn")
yield Button("cyan",  id="co-anim-cyan", classes="co-btn")
yield Button("dots",  id="co-spin-dots", classes="co-btn")
```

`hermes_cli/tui/overlays/config.py:L556-L565` stops every button event but only handles YOLO IDs:

```python
if bid == "co-yolo-enable":
    self._set_yolo(True)
elif bid == "co-yolo-disable":
    self._set_yolo(False)
elif bid == "co-yolo-cancel":
    _dismiss_overlay_and_focus_input(self)
```

Every Options button is a stopped no-op.

### Fix

Use the lower-risk first pass: remove the unwired Options tab and all references to it until real handlers exist.

Required changes:

- Remove `("options", "4", "Options")` from `_TABS`.
- Renumber later hotkeys so Reasoning, Verbose, and YOLO remain reachable without a gap. Exact `_TABS` tuple edits:
  ```python
  # Remove:
  ("reasoning", "5", "Reasoning"),
  ("verbose",   "6", "Verbose"),
  ("yolo",      "7", "YOLO"),
  # Replace with:
  ("reasoning", "4", "Reasoning"),
  ("verbose",   "5", "Verbose"),
  ("yolo",      "6", "YOLO"),
  ```
- Remove the `co-body-options` compose block.
- Remove `elif tab == "options"` from `refresh_data()`.
- Update the module docstring in `hermes_cli/tui/overlays/config.py:L1-L11` so it no longer says "7 top-level tabs" or maps tabs 2/3/4 to the old flattened picker layout. It must state the current six tabs exactly: `model / skin / syntax / reasoning / verbose / yolo`.
- Update existing targeted tests in `tests/tui/test_config_overlay.py` that encode the old seven-tab contract:
  - `tests/tui/test_config_overlay.py:L1` docstring: change "canonical 7-tab picker overlay" to six-tab wording.
  - `tests/tui/test_config_overlay.py:L90-L100` `test_hotkeys_switch_tabs`: expect `("4", "reasoning")`, `("5", "verbose")`, and `("6", "yolo")`; remove the old `7` expectation.
  - `tests/tui/test_config_overlay.py:L137-L148` `test_only_active_tab_body_visible`: remove `"options"` from the body-key loop so the test no longer queries deleted `#co-body-options`.
  - `tests/tui/test_config_overlay.py:L213` `test_reasoning_tab_has_six_level_buttons`: update the stale query for `#co-rpo-levels Button`. The current reasoning overlay composes `#co-rpo-list` as an `OptionList`, so the test must query `ov.query_one("#co-rpo-list", OptionList)` and assert it contains the six reasoning options: `none`, `low`, `minimal`, `medium`, `high`, and `xhigh`. (`_REASONING_LEVELS` at `config.py:L54` is `["none", "low", "minimal", "medium", "high", "xhigh"]`; there is no `"off"` or `"auto"` entry.)
  - `tests/tui/test_config_overlay.py:L331-L349` `test_tab_state_preserved_across_switch`: update the verbose hotkey from `6` to `5`.

Before closing OVERLAY-1, run `grep -rn "show_overlay.*options" hermes_cli/tui/` and confirm no slash-command handler, hotkey dispatcher, or service calls `show_overlay(tab="options")`. If any caller is found it must be updated (remove the call or reroute to a valid tab); silently leaving it produces a no-op or `NoMatches` crash at runtime.

If keeping the tab is preferred, every button must call a handler that persists config/component vars and flashes confirmation. Do not keep inert controls.

### Behavior table

| Before | After |
|--------|-------|
| Options tab appears with inert buttons | Options tab absent |
| Pressing `4` opens no-op cosmetic controls | Pressing `4` opens Reasoning after hotkey renumber |
| `tests/tui/test_config_overlay.py` expects seven tabs | Existing ConfigOverlay tests expect six tabs and no options body |
| `config.py` docstring documents seven tabs | Docstring documents the six-tab overlay contract |

### Tests (3)

- `test_config_overlay_has_no_unrouted_option_buttons` — assert no `co-bold-*`, `co-cur-*`, `co-anim-*`, or `co-spin-*` buttons are composed. Use `inspect.getsource(ConfigOverlay)` and assert none of the disallowed ID strings (`"co-bold-"`, `"co-cur-"`, `"co-anim-"`, `"co-spin-"`) appear as string literals anywhere in the class source.
- `test_config_overlay_tab_hotkeys_are_contiguous_after_options_removed` — assert `_TABS` hotkeys are `1..6`.
- `test_config_overlay_button_handler_has_no_stopped_noop_ids` — pure source inspection via `ast.parse(inspect.getsource(ConfigOverlay))`:
  - Walk **all `ast.Call` nodes in the entire `ConfigOverlay` class source** (i.e. `inspect.getsource(ConfigOverlay)`, not just one method) whose `func` resolves to the name `Button`. Extract the string value of the `id=` keyword argument → `button_compose_ids: set[str]`. Using class-level scope is required because YOLO buttons may be instantiated in a helper method (e.g. `_compose_yolo_tab`) called from `compose()` — limiting the walk to `compose()` alone would yield an empty set if the buttons are in such a helper.
  - Walk all `ast.Compare` nodes inside the body of `on_button_pressed()` where the left operand is the name `bid` (or attribute chain `event.button.id`) and the comparator is an `ast.Constant` string → `handled_ids: set[str]`.
  - Assert `button_compose_ids == {"co-yolo-enable", "co-yolo-disable", "co-yolo-cancel"}` (the exact post-removal allowlist; the equality check already implies every composed ID is handled).
  - `Checkbox` and `OptionList` IDs are excluded from `button_compose_ids` — they route through `on_checkbox_changed()` and `on_option_list_option_selected()`, not `on_button_pressed()`.

### Existing test updates

Update `tests/tui/test_config_overlay.py` in the same implementation:

| Test | Required assertion change |
|------|---------------------------|
| `test_hotkeys_switch_tabs` | Hotkey map is `2→skin`, `4→reasoning`, `5→verbose`, `6→yolo`, `1→model`; no `7` assertion; explicitly change the existing assertion `("5", "reasoning")` (currently at L96–97) to `("4", "reasoning")`, and remove the old `7` expectation |
| `test_only_active_tab_body_visible` | Body keys are `("model", "skin", "syntax", "reasoning", "verbose", "yolo")`; no `#co-body-options` query |
| `test_reasoning_tab_has_six_level_buttons` | Replace the stale `#co-rpo-levels Button` query with `ov.query_one("#co-rpo-list", OptionList)` and assert the list contains exactly six options labeled `none`, `low`, `minimal`, `medium`, `high`, and `xhigh` |
| `test_tab_state_preserved_across_switch` | Use hotkey `5` for verbose after renumbering |

---

## OVERLAY-2 — New-session overlay opens without focusing the branch field

### Problem

`hermes_cli/tui/overlays/interrupt.py:L366-L376` focuses the overlay container on activation:

```python
try:
    self.call_after_refresh(self.focus)
except Exception:
    ...
```

`hermes_cli/tui/overlays/interrupt.py:L748-L766` mounts `Input(id="ns-branch-input")` but never focuses it:

```python
body.mount(
    Input(placeholder=spec.placeholder or "feat/my-feature", id="ns-branch-input")
)
```

Typing after opening the new-session flow does not enter the branch name until the user tabs or clicks.

### Fix

**Mirror the existing SUDO/SECRET pattern (`interrupt.py:L651`):**

`_render_masked_input` already calls `self.call_after_refresh(inp.focus)` as its last action (at L651), which is sufficient to focus the Input for SUDO and SECRET kinds. `_render_new_session` lacks this call — that is the entire bug.

Apply the identical pattern: in `_render_new_session` (`L748–L766`), append a `call_after_refresh(inp.focus)` as the final statement after mounting:

```python
inp = Input(placeholder=spec.placeholder or "feat/my-feature", id="ns-branch-input")
body.mount(inp)
self.call_after_refresh(inp.focus)     # mirrors _render_masked_input:L651
```

No changes to `_activate` or any other method are required. No `_pending_input_ref` attribute is needed. The fix is three lines: mount the Input, keep the reference, schedule focus — exactly as SUDO/SECRET do at L651.

Escape from the focused `#ns-branch-input` requires no additional code. `InterruptOverlay` declares `Binding("escape", "dismiss", ..., priority=True)` — priority bindings are checked before the focused widget in all Textual 8.x versions, so Escape is always captured by the overlay regardless of which child holds focus.

Cancellation semantics:

- `hermes_cli/tui/overlays/interrupt.py:L302–L303` Escape/action dismiss calls `dismiss_current("__cancel__")`.
- `hermes_cli/tui/overlays/interrupt.py:L803–L805` the NEW_SESSION Cancel button uses `dismiss_current("")`.
- Do not change Cancel button semantics in this spec.

> **Maintainability note:** The Cancel button (`dismiss_current("")`) and Escape (`dismiss_current("__cancel__")`) call `on_resolve` with different values. Any consumer of `on_resolve` for NEW_SESSION must handle both `""` and `"__cancel__"` as cancellation signals — neither value means "user confirmed". This asymmetry is pre-existing and out of scope for this spec but should be unified in a future pass.

### Tests (2)

- `test_new_session_overlay_focuses_branch_input_on_present` — present `InterruptKind.NEW_SESSION` (construct a direct `InterruptPayload`; `make_new_session_payload()` is unusable here because it has `on_resolve=None`), then tick the event loop twice before asserting. Two ticks suffice: the first tick fires `call_after_refresh(self.focus)` (from `_activate:L371`), the second tick fires `call_after_refresh(inp.focus)` (from `_render_new_session`, mirroring L651):
  ```python
  ov.present(payload)
  await pilot.pause()
  await pilot.pause()
  assert app.focused.id == "ns-branch-input"
  ```
- `test_new_session_escape_still_cancels_when_input_focused` — construct the payload directly with a capture callback:
  ```python
  resolved = []
  payload = InterruptPayload(kind=InterruptKind.NEW_SESSION, on_resolve=lambda v: resolved.append(v))
  ```
  Present the payload, use the same two-pause pattern as test 1 to let both `call_after_refresh` calls settle before pressing Escape:
  ```python
  ov.present(payload)
  await pilot.pause()
  await pilot.pause()
  await pilot.press("escape")
  ```
  Then assert:
  - `resolved == ["__cancel__"]` — Escape fires `dismiss_current("__cancel__")`, which calls `on_resolve("__cancel__")`
  - `ov.current_kind is None`
  - `ov.has_class("--visible") is False`

---

## OVERLAY-3 — SUDO/SECRET reveal shortcut is hidden

### Problem

`hermes_cli/tui/overlays/interrupt.py:L675-L694` implements `Alt+P` reveal/hide for masked prompts:

```python
if event.key == "alt+p":
    inp.password = not self._unmasked
```

`hermes_cli/tui/overlays/interrupt.py:L640-L652` renders only the prompt and input, so users cannot discover the reveal shortcut.

### Fix

Mount a one-line hint below the masked input at the end of `_render_masked_input`, after the `Input` is already mounted. `_render_masked_input` receives a `prefix` parameter from its two callers: `_render_sudo` passes `prefix="sudo"` (L635) and `_render_secret` passes `prefix="secret"` (L638), so the hint Widget IDs resolve to `#sudo-hint` and `#secret-hint` respectively.

Use an inline env-var check for the separator so the accessibility fallback degrades to `-` under `HERMES_NO_UNICODE=1`. This avoids adding a new `overlays → body_renderers` import for a single character — `interrupt.py` already reads `os.environ` inline at L487:

```python
import os as _os  # already imported in interrupt.py

# At the end of _render_masked_input, after body.mount(inp) and the
# existing call_after_refresh(inp.focus) at L651:
_sep = "·" if not _os.environ.get("HERMES_NO_UNICODE") else "-"
body.mount(Static(
    f"[dim]Alt+P reveal temporarily {_sep} Enter submit {_sep} Esc cancel[/dim]",
    id=f"{prefix}-hint",
))
```

The hint mount goes after the `call_after_refresh(inp.focus)` line for DOM order: mounting after `inp` ensures the hint renders below the input in the widget tree. No new TCSS variable is needed. Existing dim markup is enough; if CSS is added, use `color: $text-muted 70%`.

### Tests (2)

- `test_secret_overlay_renders_peek_shortcut_hint` — present `SECRET` and assert `"Alt+P" in str(ov.query_one("#secret-hint", Static).content)`.
- `test_sudo_overlay_renders_peek_shortcut_hint` — present `SUDO` and assert `"Alt+P" in str(ov.query_one("#sudo-hint", Static).content)`.

---

## Implementation order

1. OVERLAY-1 first — removes a critical no-op modal path and may change tab numbering.
2. OVERLAY-2 second — focus fix is independent after tab changes.
3. OVERLAY-3 third — low-risk copy/hint addition.

---

## Test file layout

```python
# tests/tui/test_overlay_interaction_fixes.py

class TestConfigOverlayNoOpControls: ... # 3 tests
class TestNewSessionFocus: ...           # 2 tests
class TestMaskedPromptHints: ...         # 2 tests
# Total: 7 tests
```

Use targeted overlay tests with `run_test` only where focus behavior requires a mounted DOM.
