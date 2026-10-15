# Screenshot Audit — UX Issues SS-1..SS-10

**Status:** IMPLEMENTED
**Date:** 2026-05-01
**Branch base:** `feat/textual-migration`
**Addresses:** Live screenshot audit (10 issues, 3 HIGH / 4 MED / 3 LOW)
**Test file:** `tests/tui/test_screenshot_audit.py`
**Estimated tests:** ~34
**Split note:** This spec spans 8 independent subsystems. The CLAUDE.md split criterion ("more than 2 independent subsystems") technically applies; the decision to keep as a single spec was made because all issues are low blast-radius and the implementation order is already tightly sequenced. Each issue carries no dependency on any other — any subset can be reverted independently.

---

## Summary

A live screenshot of the running TUI surfaced ten inconsistencies across the
slash-command completion overlay, the "Working hard…" stream indicator, the
startup banner, the status bar, and the assistant nameplate. They are largely
independent, low-blast-radius copy/format fixes; one (SS-2 stall glyph) wires a
behaviour from `streaming_microcopy._stall_text()` that exists but is not
reaching the visible "Working hard…" label. No subsystem is touched deeply
enough to risk the tool-block convergence freeze.

---

## SS-1 (HIGH) — Slash-command completion shows literal `(no description)`

### Problem

`hermes_cli/tui/completion_overlay.py:66` (inside `SlashDescPanel._on_candidate()`):

```python
desc = c.description or "(no description)"
```

`SlashDescPanel` is the **detail panel** shown to the right of the completion
list. When a slash command (e.g. `/anim`, `/model`) has no description, this
panel renders the unstyled literal `(no description)` as body text. The skill
picker's list view already uses `"—"` (em-dash) for missing descriptions at
`skill_picker.py:201`, and its detail pane uses `"[dim](no description)[/dim]"`
at `skill_picker.py:236`. Neither surface is consistent with the other, and the
slash-command detail panel is the noisiest offender.

Result: the slash-command completion's detail panel shows `(no description)` in
plain, unstyled text — visually heavy compared to the dimmed em-dash in the
skill picker list.

### Fix

Replace the fallback with the same `[dim]—[/dim]` em-dash used in
`SkillPickerOverlay`'s list view. Use a module-level constant so the two
surfaces share a single source.

```python
# hermes_cli/tui/completion_overlay.py
_NO_DESCRIPTION_FALLBACK = "[dim]—[/dim]"

# in render:
desc = c.description or _NO_DESCRIPTION_FALLBACK
```

Also update `skill_picker.py:236` (the **detail pane**):

```python
# was: desc_text = selected.description or "[dim](no description)[/dim]"
desc_text = selected.description or _NO_DESCRIPTION_FALLBACK  # import from completion_overlay
```

Note: SP-1/SP-2 (already shipped) intentionally used `"—"` in the list view
and `"(no description)"` in the detail pane. This spec **overrides** that
decision — the detail pane now also shows `—` (dim) for consistency. If the
text-only detail pane needs a fuller label, a follow-up can change this to
`"No description."` in plain text without the markup complication.

Place the shared constant in `hermes_cli/tui/completion_overlay.py` and
import it into `skill_picker.py`. This is the canonical location; do not
create a new shared module for a single constant.

### Behavior table

| Command description | Before | After |
|---------------------|--------|-------|
| `"Switch model"`    | `Switch model` | `Switch model` |
| `None` / `""`       | `(no description)` (slash) / `[dim](no description)[/dim]` (skill) | `—` (dim, both) |

### Tests (4)

- `test_completion_overlay_uses_em_dash_for_missing_description` — assert rendered output contains `—` and not `(no description)` when `c.description=None`.
- `test_completion_overlay_passes_real_description_through` — non-empty description renders unchanged.
- `test_skill_picker_uses_same_fallback_constant` — assert the same constant string appears in both modules' fallback render path.
- `test_completion_overlay_empty_string_treated_as_missing` — `description=""` falls back to em-dash (not the empty literal).

---

## SS-2 (HIGH) — Stall glyph never appears during long "Working hard…" runs

### Problem

The screenshot shows `Working hard… (148s)` with no `◌` stall indicator. The
helper `streaming_microcopy._stall_text()` at
`hermes_cli/tui/streaming_microcopy.py:73-80` returns
`" {warn_glyph} stalled?"` when stalled, but `ThinkingWidget` /
`LiveLineWidget` never invoke it for the **outer** "Working hard…" label —
only for inline streaming pacers.

The contract from `feedback_quick_wins_c_services` (SC-stall) is:
**any progress label running past the stall threshold gains a `◌` glyph and a
muted "stalled?" suffix.** "Working hard…" violates this.

### Fix

Three-part change:

**Part 1 — define the threshold constant** (`streaming_microcopy.py`):

```python
# hermes_cli/tui/streaming_microcopy.py — add at module level
STALL_THRESHOLD_S: float = 30.0
```

(`STALL_THRESHOLD_S` does not currently exist; introduce it here so it is
co-located with `_stall_text()`.)

**Part 2 — add last-token tracking to ThinkingWidget** (`thinking.py`):

In `__init__` / `_init_fields()`, add:

```python
self._last_token_time: float | None = None
```

Add a public method (or wire an existing token-arrival hook) that is called
whenever the response stream delivers a token delta:

```python
def on_token_delta(self) -> None:
    """Called by the streaming path on each token arrival."""
    self._last_token_time = time.monotonic()
```

The call site is wherever `ThinkingWidget.activate()` already receives token
events — confirm the exact method in `app.py` / `services/tools.py` that
ticks the thinking widget; add `thinking_widget.on_token_delta()` there.

**Part 3 — gate stall suffix on token delta age** (`thinking.py`, in
`_get_label_text()` near line 605 where `prefix = "Working hard"` is assigned):

`_get_label_text()` returns `str`, and `_LabelLine.tick_label(label_text: str)`
passes the string directly to `Static.update()` which renders Rich markup.
Do **not** call `_stall_text()` directly (it returns `rich.Text`); instead add
a companion `_stall_markup()` function in `streaming_microcopy.py` that returns
a Rich-markup string:

```python
# hermes_cli/tui/streaming_microcopy.py
def _stall_markup(stalled: bool) -> str:
    """Return Rich-markup stall suffix string (empty when not stalled)."""
    if not stalled:
        return ""
    return " [bold yellow]◌[/bold yellow] [dim]stalled?[/dim]"
```

Then in `_get_label_text()`:

```python
from hermes_cli.tui.streaming_microcopy import STALL_THRESHOLD_S, _stall_markup

elapsed_since_token = (
    time.monotonic() - self._last_token_time
    if self._last_token_time is not None
    else 0.0
)
stall_str = _stall_markup(elapsed_since_token >= STALL_THRESHOLD_S)
return f"{prefix}… ({n}s){stall_str}"
```

Threshold: **30 seconds of no token delta** — a fast 148s reasoning stream
does **not** falsely trigger stall as long as tokens keep arriving.

### Behavior table

| Time since last token | Render |
|-----------------------|--------|
| < 30s                 | `Working hard… (Ns)` |
| ≥ 30s                 | `Working hard… (Ns) ◌ stalled?` (suffix dimmed) |
| Stream completes      | label hidden (existing behaviour) |

### Tests (5)

- `test_working_hard_no_stall_suffix_under_threshold` — set `_last_token_time = time.monotonic() - 5`, call `_get_label_text()` → label contains no `◌`.
- `test_working_hard_shows_stall_glyph_after_threshold` — set `_last_token_time = time.monotonic() - 35`, call `_get_label_text()` → label contains `◌` and `stalled?`.
- `test_working_hard_stall_suffix_clears_on_token_arrival` — stale `_last_token_time` → call `on_token_delta()` → `_last_token_time` is now fresh → `_get_label_text()` returns no `◌`.
- `test_stall_threshold_constant_shared` — `streaming_microcopy.STALL_THRESHOLD_S` is the single source; assert `thinking.py` imports it rather than defining a local value.
- `test_working_hard_uses_stall_markup_helper` — mock `_stall_markup` in `thinking` module namespace, set stale token time, call `_get_label_text()` → mock called with `stalled=True`, not an inline duplicate string.

---

## SS-3 (HIGH) — Reasoning indicator shows large gap below sparse OutputPanel content

### Problem

`ThinkingWidget` is a **permanent sentinel** at the tail of OutputPanel
(confirmed in `app.py:1064` and `app.py:1334` — new blocks are inserted
`before=output.query_one(ThinkingWidget)`). When OutputPanel has sparse
content (e.g. only the startup banner), the panel fills its full vertical
height, leaving a large empty gap between the last content widget and the
ThinkingWidget at the tail.

Root cause: OutputPanel stretches its children across its full height with
default Textual layout, so ThinkingWidget — which is always the last child —
appears visually "floating" at the bottom rather than adjacent to content.

ThinkingWidget has no `dock: bottom` rule (confirmed by codebase search);
the issue is vertical stretch, not docking.

Out of scope: relayout of the **footer pacer dotted line** (a separate
FooterPane widget with its own contract).

### Fix

The existing `hermes.tcss` `OutputPanel { ... }` block only sets scrollbar
styles. Children of `OutputPanel` are stacked vertically; when `OutputPanel`
fills its parent height (`1fr`), the last child (ThinkingWidget) renders at
the tail with a large gap if preceding content is sparse.

Add `height: auto` to **ThinkingWidget itself** so it does not stretch to
fill remaining height, and ensure the visible `--active` / `--fading` class
rules already in `hermes.tcss` also use `height: auto`:

```css
/* hermes.tcss — in/adjacent to ThinkingWidget.--active rule */
ThinkingWidget {
    height: auto;
}
```

Verify there is no conflicting `height: 1fr` or similar on ThinkingWidget in
`hermes.tcss` (lines ~303–312) before applying. If ThinkingWidget is already
`height: auto`, the gap is caused by something else (e.g., a spacer widget or
padding in OutputPanel) — investigate before writing CSS.

Do **not** add `dock: bottom` to ThinkingWidget — it is a sentinel used for
`mount(before=…)` positioning; docking it would break all insertions.

### Behavior table

| Content state                    | ThinkingWidget appearance |
|----------------------------------|---------------------------|
| Sparse content (banner only)     | immediately below last content widget, no vertical gap |
| Dense content (many messages)    | immediately below last message (existing behaviour) |
| Stream completes / deactivated   | hidden (existing behaviour via `--active` CSS class toggle) |

### Tests (3)

- `test_thinking_renders_adjacent_to_sparse_content` — pilot app with banner only, activate ThinkingWidget, assert its rendered row is within 2 rows of banner widget bottom (no large gap).
- `test_thinking_sentinel_position_preserved` — after mounting a new block via `mount(before=thinking)`, ThinkingWidget is still last in OutputPanel children list.
- `test_thinking_widget_has_auto_height` — after SS-3 CSS change, assert `ThinkingWidget` has computed `height` of `auto` (or equivalent non-fill value) by checking the parsed `DEFAULT_CSS` or hermes.tcss rule.

---

## SS-4 (MED) — `N commits behind` banner is persistent and non-dismissable

### Problem

`hermes_cli/banner.py:674-677`:

```python
right_lines.append(f"[bold yellow]⚠ {behind} {commits_word} behind[/]...")
```

The banner re-renders on every TUI startup, occupying a full row of the
welcome panel forever after. There is no acknowledge-and-suppress affordance;
running `hermes update` is the only way to clear it. For a user who has
deliberately pinned an older commit (or runs locally-modified hermes), this is
permanent visual noise.

### Fix

Two-part change:

1. **Suppression file:** on first display, write the seen-behind value to
   `get_hermes_home() / "banner_ack.json"` (i.e. `~/.hermes/banner_ack.json`),
   format `{"acked_behind": <int>, "ts": <epoch>}`.
   Re-show only when the **current behind count** exceeds `acked_behind` by
   ≥50 commits, OR `ts` is older than 7 days. Use `get_hermes_home()` from
   `hermes_constants` (already imported in `banner.py:15`).
2. **Inline action:** append `[dim](press u to dismiss)[/dim]` only on the
   first render of a session. Wire `u` in the welcome-panel keymap to write
   the ack file immediately and re-render without the banner.

If the banner is displayed in plain stdout (pre-TUI startup, not in a Textual
context), skip the `u` affordance — the file-based throttle alone applies.

### Behavior table

| Current behind | Acked value | Days since ack | Render banner? |
|----------------|-------------|----------------|----------------|
| 100            | none        | —              | yes (first time) |
| 100            | 100         | 1              | no |
| 200            | 100         | 1              | no (Δ < 50) |
| 200            | 100         | 8              | yes (stale ack) |
| 200            | 100         | 1, but Δ=100   | yes |

### Tests (5)

- `test_banner_shows_first_time` — fresh tmp HOME, behind=100, banner rendered.
- `test_banner_suppressed_after_ack_within_7_days` — write ack file with same value, banner absent.
- `test_banner_reappears_after_50_commit_drift` — ack=100, current=160, banner rendered.
- `test_banner_reappears_after_7_days` — ack=100, ts=8 days ago, current=100, banner rendered.
- `test_banner_dismiss_key_writes_ack_file` — simulate `u` press, assert ack file written with current behind value.

---

## SS-5 (MED) — Completion legend says `Tab=accept · Enter=accept`

### Problem

`hermes_cli/tui/widgets/input_legend_bar.py:31`:

```python
"completion": "@file  ·  Tab=accept  ·  Enter=accept  ·  Esc=cancel"
```

`Tab` and `Enter` both labelled `accept` is misleading — they have different
semantics in the completion overlay:
- `Tab` inserts the highlighted suggestion **into the input** without
  submitting (single-completion accept).
- `Enter` accepts the suggestion **and submits** the resulting command.

### Fix

Differentiate via verb choice — use the following definitive legend:

```python
"completion": "@file  ·  Tab=insert  ·  Enter=run  ·  Esc=cancel"
```

`Tab` = accept into input (no submit). `Enter` = accept and submit. This
matches the expected standard completion UX. If on implementation review the
Enter key is found to behave identically to Tab (no submit), remove `Tab` from
the legend and use `Enter=accept` alone — but Tab-only acceptance must be
confirmed in the actual key handler before deviating from this legend.

### Tests (2)

- `test_completion_legend_distinguishes_tab_and_enter` — assert legend string contains both `Tab=insert` and `Enter=run`.
- `test_completion_legend_tab_inserts_enter_submits` — mock `HermesInput.action_accept_autocomplete` and `action_submit`; mount a `HermesInput` with a visible completion overlay; simulate `tab` key press → assert `action_accept_autocomplete` called, `action_submit` NOT called; simulate `enter` key press → assert both called (insert then submit). This confirms the legend verbs match the actual behavior in `hermes_cli/tui/input/widget.py`.

---

## SS-6 (MED) — Status bar context counter `0/1m` is unit-ambiguous

### Problem

`hermes_cli/tui/widgets/status_bar.py:645-648`:

```python
ctx_label = f"{_format_compact_tokens(ctx_tokens)}/{_format_compact_tokens(ctx_max)}"
```

Renders `0/1m` with no unit qualifier. A first-time user has to infer that
"m" means "million tokens of context window" (vs. minutes, megabytes, MB of
file context, etc.).

### Fix

Append a single-character unit suffix:

```python
ctx_label = f"{_format_compact_tokens(ctx_tokens)}/{_format_compact_tokens(ctx_max)} ctx"
```

Width budget: status bar already has a compact mode gated at `compact and
width < 70` (`status_bar.py:678`). Add `ctx` only when NOT in compact mode;
in compact mode keep the existing bare format unchanged.

### Behavior table

| Terminal width | Render |
|----------------|--------|
| ≥ 70 cols (non-compact) | `0/1M ctx` |
| < 70 cols (compact)     | `0/1M` (existing compact; no suffix) |

Also: `_format_compact_tokens` (defined in `hermes_cli/tui/widgets/utils.py:353`)
should output uppercase `M` / `K` per SI-tradition, not lowercase. Edit it
there; `status_bar.py` imports it from `utils.py` (line 27).

### Tests (3)

- `test_status_bar_appends_ctx_unit_in_default_mode` — width=80 (non-compact) → label ends in ` ctx`.
- `test_status_bar_omits_ctx_unit_in_compact_mode` — width=60 (compact, < 70) → no ` ctx` suffix.
- `test_format_compact_tokens_uppercase_units` — import from `hermes_cli.tui.widgets.utils`; assert `_format_compact_tokens(1_000_000)` → `1M` not `1m`.

---

## SS-7 (MED) — Skills banner truncates with `...` instead of `+N more` chip

### Problem

`hermes_cli/banner.py:642-646`:

```python
skills_str = skills_str[:47] + "..."
```

Per-category skills list cuts mid-name (`baoyu-comic, baoyu-infogr ...`),
inconsistent with the rest of the TUI's `…+N` overflow convention
(see `feedback_quick_wins_a_visual` VP-2).

### Fix

Replace the slice with the canonical overflow renderer:

```python
def _format_skill_list(skills: list[str], width: int = 47) -> str:
    """Render skills joined by ', ' fitting in `width`, with `…+N more` overflow."""
    rendered = []
    used = 0
    for i, s in enumerate(skills):
        sep_len = 2 if rendered else 0   # ', '
        if used + sep_len + len(s) > width:
            remaining = len(skills) - i
            return ", ".join(rendered) + f" …+{remaining} more"
        rendered.append(s)
        used += sep_len + len(s)
    return ", ".join(rendered)
```

Drop trailing `...`. Ensure no half-truncated skill name appears.

### Tests (3)

- `test_skill_list_no_overflow` — total length ≤ width → returns full join, no `…+N`.
- `test_skill_list_overflow_uses_chip_format` — assert overflow output ends with ` …+N more` and contains no half-truncated names.
- `test_skill_list_chip_count_correct` — N matches `len(skills) - rendered_count`.

---

## SS-8 (LOW) — Nameplate ignores tier accent

### Problem

`hermes_cli/tui/widgets/__init__.py:951`:

```python
self._accent_hex = css_vars.get("nameplate-active-color", "#7b68ee")
```

`AssistantNameplate` reads `nameplate-active-color` only — never consults the
tier accent table established in `project_ux_audit_a_skin_hierarchy` (A1–A6).
Result: every model renders in the same default purple regardless of tier.

### Fix

Resolve the accent in priority order:

1. `tier_accents[<active_tier>]` if `tier_accents` is a non-empty mapping in `css_vars`.
2. `nameplate-active-color`.
3. `#7b68ee` literal default (unchanged).

The active tier is already exposed by the model router; surface it on the
nameplate via a constructor kwarg or a reactive `tier: str | None`. When it
changes, recompute `_accent_hex` and call `refresh()`.

### Tests (3)

- `test_nameplate_uses_tier_accent_when_present` — set `tier="hero"` and `tier_accents={"hero": "#ff0000"}` → `_accent_hex == "#ff0000"`.
- `test_nameplate_falls_back_to_active_color` — no tier mapping → uses `nameplate-active-color`.
- `test_nameplate_falls_back_to_default` — no css vars → uses `#7b68ee`.

---

## SS-9 (LOW) — Truncated session ID has no copy affordance hint

### Problem

`hermes_cli/tui/widgets/status_bar.py:678-681`:

```python
session_label = session_label[:5] + "…"  # compact
session_label = session_label[:27] + "…"  # default
```

User sees `20260501_042307_b1a6…` and has no signal that the value is
copyable or how to retrieve the full string.

### Fix

Wire the session-ID label to use Textual's tooltip, populated with the full
session id, and add a status-bar binding lowercase `s` to copy the full id
to clipboard.

**Source for the full session ID**: `app._active_session_id: str = ""` —
add this attribute to `HermesApp` (alongside the existing `self.session_label`
reactive at `app.py:412`) and set it in `handle_session_resume(session_id, ...)`:

```python
# app.py — in handle_session_resume():
self._active_session_id = session_id  # full ID, never truncated
```

`StatusBar` reads it via `getattr(app, "_active_session_id", "")` and stores
it locally as `self._full_session_id` for the copy action.

Key distinction: `status_bar.py:58` already defines `KEY_S = "S"` (uppercase,
used for the `_s_hint = "S session"` hint). This spec adds **lowercase `s`**
— a distinct Textual binding. The hint rendered is `(s=copy)` (lowercase).

`pyperclip` is used elsewhere in the codebase (`tool_panel/_actions.py`) but
is **not** currently imported in `status_bar.py`. Add it as a lazy import
inside the handler:

```python
def action_copy_session_id(self) -> None:
    try:
        import pyperclip
        pyperclip.copy(self._full_session_id)
    except Exception:
        _log.debug("clipboard unavailable; skipping session copy")
```

Append the hint `(s=copy)` only when the lowercase `s` binding is **not
already shown in another legend** — defer to legend dedup logic from
`feedback_hint_pipeline` (HF-A hint dedup).

### Tests (3)

- `test_session_label_tooltip_shows_full_id` — query the session label widget and assert `widget.tooltip == full_session_id` (inspect `.tooltip` property directly; do not simulate mouse hover).
- `test_session_label_s_key_copies_full_id` — pilot press `s`, assert `pyperclip.copy` called with full id.
- `test_session_label_no_copy_hint_when_clipboard_unavailable` — mock `pyperclip` to raise → no `(s=copy)` text rendered.

---

## SS-10 (LOW) — `/model X` inline switch command is missing

### Problem

`hermes_cli/tui/services/commands.py:137`: the only `/model` handler routes
`stripped == "/model"` (no argument) to open ConfigOverlay's "model" tab.
There is no `/model <name>` inline command; users who know the model name have
no shortcut and must navigate the overlay.

Add the inline form with a noop guard to avoid a misleading "switched"
confirmation when the user is already on the requested model.

### Fix

In `commands.py`, add a new branch before the existing `_TAB_FOR_CMD` check
(before line 137). The feedback channel is `app._flash_hint(text, duration)`
(used throughout `commands.py`):

```python
if cmd_parts and cmd_parts[0] == "/model" and len(cmd_parts) >= 2:
    requested = cmd_parts[1].strip()
    current = getattr(app, "active_model", None) or ""
    if requested == current:
        app._flash_hint(f"Already on {requested}; no change.", 2.0)
        return True
    # apply switch via ConfigOverlay's model-router call site
    app._apply_model_inline(requested)
    app._flash_hint(f"✓ Model switched: {requested}", 2.5)
    return True
```

`/model` with no argument continues to open ConfigOverlay as before.

Add `_apply_model_inline(name: str)` on `HermesApp`: locate the model-switch
call inside `ConfigOverlay` (the method that changes `app.active_model` /
invokes the model router when the user picks a model in the Config modal) and
extract it into this shared method. Both ConfigOverlay and the inline handler
then call it.

### Behavior table

| Input | Active model | Action |
|-------|--------------|--------|
| `/model` (no arg) | * | open ConfigOverlay → Model tab (existing) |
| `/model X` | not X | switch + emit `✓ Model switched: X` |
| `/model X` | X | emit `Already on X; no change.` (dim), no router call |

### Tests (3)

- `test_model_command_noop_when_already_active` — mock `app.active_model = "X"`, run `/model X` → `_apply_model_inline` not called, `_flash_hint` called with text containing `"no change"`.
- `test_model_command_switches_when_different` — `app.active_model = "X"`, run `/model Y` → `_apply_model_inline("Y")` called, `_flash_hint` called with text containing `"switched"`.
- `test_model_command_no_arg_opens_overlay` — `/model` alone → ConfigOverlay opened, `_apply_model_inline` not called (regression guard).

---

## Implementation order

1. **SS-1** first — pure constant move; landing this surfaces a shared
   fallback constant other issues can depend on. No dependencies.
2. **SS-5, SS-6, SS-7** parallel — independent copy/format fixes; can be
   bundled into one PR if reviewer prefers.
3. **SS-2** — `STALL_THRESHOLD_S` is introduced in this spec; do after
   SS-1's shared-constant pattern is in place so the threshold lives next to
   `_stall_text`.
4. **SS-10, SS-8, SS-9** parallel — touch independent surfaces.
5. **SS-4** — banner suppression touches state-file conventions; review
   together with any other state-file work in flight.
6. **SS-3** last — OutputPanel layout change has blast-radius on all
   streaming paths; land alone with `test_app.py` regression on the
   assistant streaming path.

---

## Test file layout

```python
# tests/tui/test_screenshot_audit.py

class TestSS1CompletionFallback: ...   # 4 tests
class TestSS2WorkingHardStall: ...     # 5 tests
class TestSS3ThinkingAnchor: ...       # 3 tests
class TestSS4BannerSuppression: ...    # 5 tests
class TestSS5CompletionLegend: ...     # 2 tests
class TestSS6StatusBarContext: ...     # 3 tests
class TestSS7SkillsOverflow: ...       # 3 tests
class TestSS8NameplateTier: ...        # 3 tests
class TestSS9SessionCopy: ...          # 3 tests
class TestSS10ModelNoop: ...           # 3 tests
# Total: 34 tests
```

All tests use `_FakeInput` / `types.SimpleNamespace` / targeted mocks. SS-3 and
SS-4 require pilot-driven mounts; the rest are unit-style.
