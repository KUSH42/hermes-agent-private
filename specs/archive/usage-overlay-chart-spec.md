# UsageOverlay ASCII Chart + Copy Enhancement

**File:** `hermes_cli/tui/overlays.py` — `class UsageOverlay`
**Branch base:** `feat/textual-migration`
**Status:** Reviewed ✓

---

## Overview

`UsageOverlay` (opened by `/usage`) currently displays session token counts and estimated cost as
plain-text lines inside a single `Static` widget. This spec adds:

1. An ASCII horizontal bar chart visualising the four token buckets (Input, Cache Read, Cache Write,
   Output) proportionally, so the user can see at a glance where context is being spent.
2. A per-turn total-token sparkline that shows how cumulative token usage has grown across API
   calls this session. This requires a new `session_turn_token_log` list on the agent.
3. A `c` keybinding that copies the plain-text stats to the system clipboard and flashes a brief
   confirmation hint.

---

## Current State

### `UsageOverlay` widget (overlays.py:140)

```
layer: overlay; dock: top; display: none; max-height: 20; max-width: 60
Shown by: add_class("--visible")   Hidden by: action_dismiss → remove_class("--visible")
```

- Composes a single `Static(id="usage-content")`.
- `refresh_data(agent)` builds a list of Rich-markup strings and calls `Static.update()`.
- Focus stays on `HermesInput` — the overlay does **not** capture focus, so key bindings with
  `priority=True` would type into the input instead. The comment in the BINDINGS list explains why
  `q` was removed; it is dismissed only via Escape handled at app level.
- No `c` copy binding exists today.

### Agent token fields (run_agent.py:1192–1197)

The agent exposes these cumulative session totals (reset per session):

```python
agent.session_input_tokens       int
agent.session_output_tokens      int
agent.session_cache_read_tokens  int
agent.session_cache_write_tokens int
agent.session_total_tokens       int   # = all four buckets summed
agent.session_api_calls          int
```

There is **no per-turn token history list** on the agent today. The sparkline feature requires one
(see §New Agent Fields).

### Clipboard infrastructure (app.py, _app_theme.py, osc52_probe.py)

The app already has:

- `self._copy_text_with_hint(text)` — copies via OSC-52 or xclip/wl-copy fallback, flashes
  `"⎘  N chars copied"` on HintBar.
- `self._flash_hint(text, duration)` — flashes any text on HintBar for N seconds.
- `self._clipboard_available` / `self._xclip_cmd` — capability flags.

`UsageOverlay` is a Widget, not a Mixin, so it must call `self.app._copy_text_with_hint(text)`.

### Existing bar chart helper (insights.py:95)

```python
def _bar_chart(values: List[int], max_width: int = 20) -> List[str]:
    peak = max(values) if values else 1
    if peak == 0:
        return ["" for _ in values]
    return ["█" * max(1, int(v / peak * max_width)) if v > 0 else "" for v in values]
```

This function outputs bars relative to the **peak value** (i.e. one bucket can always reach
full width). The UsageOverlay chart must instead show bars **proportional to total tokens** so
all four bars together add up to 100 % of bar space — a different semantic. A new inline helper
is required; the insights helper must not be modified.

---

## Proposed Changes

### 1. ASCII Bar Chart

#### Semantics

Each bar represents one token bucket as a fraction of the grand total
(`input + cache_read + cache_write + output`). Bars are **proportional to total**, not relative
to the largest bucket, so the visual breakdown is additive.

#### Character choice

Use solid `█` only (no partial-block `░`). Rationale:

- Partial blocks require combining full + empty characters to achieve a "filled then unfilled"
  look: `████░░░░░░`. But the `░` character signals "empty" rather than "zero", which misleads
  when a bucket is genuinely absent.
- Plain `█` with blank remainder is unambiguous and renders correctly in every terminal font.
- The overlay already uses plain ASCII for all other content.

#### Bar width budget

```
overlay max-width: 60 cols
padding: 1 2  →  inner width: 60 − 4 = 56 cols

Row format:
  label-raw (11) + space (1) + bar (30) + space (1) + count+pct (variable)
  = 43 chars fixed + count+pct
```

Label column width is 11 raw chars + 1 explicit space = 12 effective cols (e.g. `"Cache Read "`,
`"Cache Write"` + space).  Bar width is exactly 30 chars.  The count+pct suffix
(`f"{count:,} ({pct:.0f}%)"`) is 12 chars for typical session totals (e.g. `"40,000 (55%)"`) but
grows to 16–17 chars at 1 M+ tokens.  Values beyond ~200 K tokens may overflow 56 cols; Textual's
`Static` wraps gracefully without crashing.  This is an accepted visual trade-off — the overlay
is a diagnostic display, not a fixed-width table.

#### Row format

```
Cache Read  ██████████████████              12,450 (42%)
```

The blank space (30 − filled) is filled with spaces so the count column aligns.

Exact format string per row (matching the `_build_chart` implementation):

```python
bar_chars = "█" * filled + " " * (BAR_WIDTH - filled)
row = f"{label} {bar_chars} {count:,} ({pct:.0f}%)"
```

Where `label` is an 11-char right-padded string (e.g. `"Cache Read "`, `"Cache Write"`), so
`label` + the one explicit space in the format string = 12 effective label columns.

Fields:
- `filled = round(pct / 100 * BAR_WIDTH)` using Python `round()` (rounds half to even — avoids
  consistent off-by-one when pct is exactly 50 %).
- `BAR_WIDTH = 30`
- `pct = count / total * 100` with `total > 0` guard.

#### Off-by-one verification

With `BAR_WIDTH = 30`:
- When `pct = 0.0`: `round(0.0 / 100 * 30) = 0` → 0 filled chars, 30 spaces. Rows with
  `count == 0` are **skipped** from the chart (see "Rows rendered" below).
- When `pct = 100.0`: `round(1.0 * 30) = 30` → 30 `█`, 0 spaces. ✓
- When `pct = 50.0`: `round(0.5 * 30) = round(15.0) = 15` → bar is half width. ✓
- Sum of all `filled` values may not equal exactly 30 due to rounding; this is acceptable — the
  bars are independent visual indicators, not a stacked bar chart.

#### Zero-total guard

If `total == 0` (no API calls yet): the entire chart section is **omitted**. The overlay shows
only the numeric stats block as today, plus a note: `"  (no token data yet)"`.

#### Rows rendered

Only buckets that are **non-zero** are rendered in the chart. If cache_read and cache_write are
both zero (e.g. non-Anthropic models), only Input and Output rows appear.

All four raw label strings used in `_build_chart` (11 chars each; the format string adds one
explicit space to produce a 12-col effective label field):
```
"Input      "  (5 chars + 6 spaces = 11)
"Cache Read "  (10 chars + 1 space = 11)
"Cache Write"  (11 chars, no trailing space)
"Output     "  (6 chars + 5 spaces = 11)
```

#### Section layout

`refresh_data` assembles sections in this order: `chart_section`, `stats_section`, `sparkline`
(if present), `hint_line`. The `chart_section` contains the breakdown header and bar rows; the
`stats_section` starts with the model line. The final rendered output therefore looks like:

```
── Token Breakdown ─────────────────────────────
Input       ██████████████████████████████  40,000 (55%)
Cache Read  ████████████████████            25,000 (34%)
Cache Write ███                              5,000 (7%)
Output      █                               2,700 (4%)
[Model line]
[blank line]
Input:             40,000
Cache read:        25,000
Cache write:         5,000
Output:              2,700
Total tokens:       72,700
API calls:              12
Cost:             ~$0.1234
[blank line]
Context: 72,700 / 200,000 (36%)
Compressions: 0
[dim]c copy · Esc dismiss[/dim]
```

The section header is a Rich markup dim rule: `"[dim]── Token Breakdown " + "─" * N + "[/dim]"`,
fitting within 56 inner chars.

---

### 2. Per-Turn Token Sparkline

#### Feasibility assessment

There is **no per-turn token history** on the agent today. The agent accumulates only session-level
totals. The `count_turn_tokens()` method on `TrajectoryCompressor` operates on the message
trajectory (not live during streaming) and is not accessible from the TUI overlay.

The sparkline rendering helper (`_build_sparkline`) is implemented in the TUI layer and called by
`refresh_data`, but it is a no-op until the new agent field (`session_turn_token_log`) is added.
That field addition is **deferred to a separate PR** (see §New Agent Fields).  The spec defines
the full interface so both PRs can proceed independently.

#### New agent field required

```python
# run_agent.py — alongside session_total_tokens initialisation (~line 1192)
self.session_turn_token_log: list[int] = []
```

On each API response where usage is processed (~line 7957):

```python
self.session_turn_token_log.append(self.session_total_tokens)
```

This appends the **cumulative** session total after each API call, giving a monotonically
increasing sequence. The sparkline plots this growth curve.

#### Sparkline rendering (deferred)

When `session_turn_token_log` is present and has ≥ 2 entries:

- Show the last min(N, 40) entries (N = len of log), capped at 40 chars wide.
- Map values to 8 block heights: `▁▂▃▄▅▆▇█` (Unicode U+2581–U+2588).
- Normalise to the min/max of the displayed window.
- Show one line below the stats section:
  ```
  Context growth: ▁▁▂▃▄▄▅▆▆▇████ (12 calls)
  ```
  The label uses "calls" (not "turns"), matching `_build_sparkline`'s `({n} calls)` format.
- If only 1 entry: show `"Context growth: █ (1 call)"` — a flat baseline.
- If field absent (old agent instance): section is silently omitted.

---

### 3. Copy Keybinding (`c`)

#### Problem: focus retention and event routing

`UsageOverlay` does not capture focus — HermesInput retains it. Textual's key event bubbling
travels **upward** through the widget tree (child → parent → app). HermesInput's ancestors are
the input container and the app, **not** the overlay widget. An `on_key` on the overlay widget
would therefore never receive keys typed while HermesInput has focus.

This is the same reason the existing BINDINGS comment explains that `q` was removed — widget-level
bindings or handlers on a non-focused widget cannot intercept keys.

**Solution:** Add `c` handling to the **app-level** `on_key` in `_KeyHandlerMixin`
(`_app_key_handler.py`), guarded by `UsageOverlay.has_class("--visible")`. This is the exact
same pattern used for Escape dismissal of the overlay (see `_app_key_handler.py` line 180):

```python
# In _KeyHandlerMixin.on_key, after the escape block:
if key == "c":
    try:
        _uov = self.query_one(UsageOverlay)
        if _uov.has_class("--visible"):
            _uov._do_copy()
            event.prevent_default()
            return
    except NoMatches:
        pass
```

`event.prevent_default()` stops the key from being inserted into HermesInput (which would type
the letter `c`). The guard ensures the copy only fires when the overlay is open.

#### What gets copied

The copy produces the **same content as the overlay display**, but as **plain text** (no Rich
markup, no Unicode block characters). This ensures it pastes cleanly into any text editor or
issue tracker.

Plain-text format:

```
Model: <model>
Input:         40,000
Cache Read:    25,000
Cache Write:     5,000
Output:          2,700
Total tokens:   72,700
API calls:          12
Cost:           ~$0.1234
Context:    72,700 / 200,000 (36%)
Compressions:       0
```

The bar chart ASCII art is **excluded** from the copy; it's visual-only noise in plain text.
The sparkline text (e.g. `▁▂▃▄▆▇`) **is** included — it copies cleanly.

#### Clipboard dispatch

```python
def _do_copy(self) -> None:
    # _last_plain_text is pre-built by refresh_data() on each update
    self.app._copy_text_with_hint(self._last_plain_text)
```

`_do_copy` reads the pre-cached `_last_plain_text` attribute (populated by `refresh_data`) rather
than re-computing it, so no agent reference is needed at copy time.
`_copy_text_with_hint` already handles the OSC-52 / xclip / wl-copy fallback chain and flashes
`"⎘  N chars copied"` on HintBar. No additional flash logic needed in the overlay itself.

If the app has no clipboard capability at all (no xclip, no OSC-52), `_copy_text_with_hint`
calls `set_status_error("no clipboard — install xclip or xsel")` — the overlay shows no separate
warning.

#### Key hint in overlay footer

Add a dim hint line at the bottom of the overlay content:

```
[dim]c copy · Esc dismiss[/dim]
```

This hint is part of the `Static` content, not a separate widget. It is always shown when the
overlay is visible (even when total == 0).

---

## CSS / Layout Changes

```css
UsageOverlay {
    /* increase from 20 to 26 to accommodate chart rows */
    max-height: 26;
}
```

Height budget (worst case: all 4 chart rows shown):

```
1  "── Token Breakdown ──" header    ← from chart_section
4  chart rows (input, cache_read, cache_write, output)
1  model line                         ← first line of stats_section
1  blank                              ← blank between model and numeric stats
7  numeric stat lines (input, cache_read, cache_write, output, total, calls, cost)
1  blank
2  context+compressions
1  key hint line                      ← joined directly, no blank before it
──
18 lines (with 4 chart rows, no sparkline)
```

`max-height: 26` gives comfortable headroom above the 18-line worst case (4-bucket chart, no
sparkline) for the rate-limit section that may append additional lines below (the
`format_rate_limit_display` block), and for the optional sparkline line (+1), without scrolling
in typical use.

The `--visible` class, `action_dismiss`, and focus-return to `HermesInput` patterns are unchanged.

---

## Implementation Notes

### `refresh_data` refactor

Split `refresh_data` into three private helpers:

```python
def refresh_data(self, agent: object) -> None:
    ...
    turn_log: list[int] = list(getattr(agent, "session_turn_token_log", []))

    chart_section = self._build_chart(input_tokens, cache_read, cache_write, output_tokens)
    stats_section = self._build_stats(input_tokens, cache_read, cache_write, output_tokens,
                                      total, calls, cost_result, compressor, agent)
    sparkline = self._build_sparkline(turn_log)
    hint_line = "[dim]c copy · Esc dismiss[/dim]"

    parts = [chart_section, stats_section]
    if sparkline:
        parts.append(sparkline)
    parts.append(hint_line)
    content = "\n".join(s for s in parts if s)

    self.query_one("#usage-content", Static).update(content)
    self._last_plain_text = self._build_plain_text(
        input_tokens, cache_read, cache_write, output_tokens,
        total, calls, cost_result, compressor, agent, turn_log,
    )
```

`self._last_plain_text` is stored as an instance attribute so `_do_copy` can access it without
re-reading the agent. The `_build_sparkline` call is included in `refresh_data` (not deferred);
it returns `""` when the log is absent or empty, so the sparkline line is simply omitted from
content until the agent field is populated.

### `_build_chart` helper

```python
BAR_WIDTH = 30

def _build_chart(self, inp, cr, cw, out) -> str:
    total = inp + cr + cw + out
    if total == 0:
        return "  (no token data yet)"
    buckets = [
        ("Input      ", inp),
        ("Cache Read ", cr),
        ("Cache Write", cw),
        ("Output     ", out),
    ]
    header = "[dim]── Token Breakdown " + "─" * 35 + "[/dim]"
    rows = [header]
    for label, count in buckets:
        if count == 0:
            continue
        pct = count / total * 100
        filled = round(pct / 100 * BAR_WIDTH)
        # Clamp to [0, BAR_WIDTH] — round() is safe but defensive guard
        filled = max(0, min(BAR_WIDTH, filled))
        bar = "█" * filled + " " * (BAR_WIDTH - filled)
        rows.append(f"{label} {bar} {count:,} ({pct:.0f}%)")
    return "\n".join(rows)
```

Note: the section header must fit within 56 inner chars. `"── Token Breakdown "` is 19 chars;
`"─" * 35` is 35 chars; total = 54 chars ≤ 56. ✓

### App-level `c` key handler placement

The `c` copy handler is added to `_KeyHandlerMixin.on_key` in `_app_key_handler.py`, **not** on
the overlay widget. Textual key events bubble upward through the focused widget's ancestors —
since HermesInput retains focus, events from it travel `HermesInput → input container → App`.
The overlay widget is a sibling, not an ancestor of HermesInput, so `on_key` on the overlay
widget would never fire during normal use.

The app-level `on_key` already uses this pattern for all overlay-related key handling (e.g.
Escape dismissal at line 180). The `c` block is added after the Escape block, before other
non-overlay keys:

```python
if key == "c":
    try:
        _uov = self.query_one(UsageOverlay)
        if _uov.has_class("--visible"):
            _uov._do_copy()
            event.prevent_default()
            return
    except NoMatches:
        pass
```

`event.prevent_default()` prevents `c` from being inserted into HermesInput.

---

## New Agent Fields

One new field is required on the agent class (`run_agent.py`):

| Field | Type | Init | Update |
|---|---|---|---|
| `session_turn_token_log` | `list[int]` | `[]` (at session reset, ~line 1283) | Append `self.session_total_tokens` after each API usage accumulation (~line 7963) |

The field must be initialised in **both** the class-level `__init__` (~line 1192) and the
session-reset block (~line 1283), to match the pattern of all other `session_*` fields.

`UsageOverlay.refresh_data` reads it defensively:

```python
turn_log = list(getattr(agent, "session_turn_token_log", []))
```

The sparkline is silently omitted when the list is absent or has fewer than 2 entries.

---

## Tests

All tests go in a new file: `tests/tui/test_usage_overlay_chart.py`

### Chart rendering

| # | Test | Key assertion |
|---|---|---|
| T1 | `total == 0` | `_build_chart` returns `"  (no token data yet)"` |
| T2 | single bucket (input only, others zero) | only "Input" row rendered; `filled == 30` |
| T3 | two buckets equal split (50/50) | each bar has `filled == 15` |
| T4 | four buckets, standard mix | each `filled == round(count/total * 30)`, clamped to [0,30] |
| T5 | very small bucket (count > 0, pct ≈ 0.3 %) | row IS rendered (count != 0 so not skipped); `filled == 0` → bar is 30 spaces, no `█` chars |
| T6 | all four buckets non-zero | all four rows present in output |
| T7 | BAR_WIDTH clamp: `round()` never exceeds 30 | property test over 100 random token vectors |

### Copy keybinding

| # | Test | Key assertion |
|---|---|---|
| T8 | `c` key dispatched while `--visible` not in overlay classes | `_copy_text_with_hint` NOT called; `event.prevent_default()` NOT called (guard condition fails, key falls through) |
| T9 | `c` key dispatched while `--visible` in overlay classes | `_copy_text_with_hint` called on app with non-empty string |
| T10 | plain-text copy excludes bar chart block rows | bar section header and bar-chart rows absent from copied text; sparkline `▁▂▃▄▅▆▇█` chars are permitted as they are part of the sparkline text line |
| T11 | plain-text copy excludes Rich markup | `"[dim]"` not in copied text, `"[bold]"` not in copied text |
| T12 | `event.prevent_default()` called on `c` key when overlay visible | mock event; `event.prevent_default` was called |
| T13 | `c` key when clipboard unavailable | `set_status_error` called (via `_copy_text_with_hint` path) |

### Sparkline (deferred — add when agent field lands)

| # | Test | Key assertion |
|---|---|---|
| T14 | no `session_turn_token_log` attribute | sparkline section absent from output |
| T15 | single-entry log | shows `"Context growth: █ (1 call)"` |
| T16 | two-entry log [100, 200] | shows two sparkline chars, second is `█` (max) |
| T17 | 50-entry log | sparkline displays exactly 40 chars (last 40 entries); label shows `(50 calls)` (total log length, not window) |
| T18 | flat log (all same value) | all chars are `█` (normalised to min=max) |

### Layout / CSS

| # | Test | Key assertion |
|---|---|---|
| T19 | `max-height` CSS value | `"max-height: 26"` in `DEFAULT_CSS` |
| T20 | key hint line present | `"c copy"` and `"Esc dismiss"` both in rendered content |
| T21 | zero total → hint line still present | `"c copy"` present even when chart shows "no token data" |

### Integration

| # | Test | Key assertion |
|---|---|---|
| T22 | `refresh_data` with mock agent (all zeros) | overlay shows "no token data yet", no crash |
| T23 | `refresh_data` with mock agent (realistic usage) | chart section precedes stats section in output |
| T24 | app `on_key` with `c`: overlay visible vs hidden | visible → `_do_copy()` called + `event.prevent_default()`; hidden → neither called |

---

## Out of Scope / Deferred

- Sparkline implementation (blocked on new agent field; T14–T18 are stubs for now).
- Colour-coding individual bars by bucket type (requires TCSS reactive variable declarations per
  the `reference_tcss_variable_gotcha.md` memory note — complexity not warranted for this feature).
- Vertical chart orientation (would require a ScrollableContainer and far more height).
- `reasoning_tokens` bucket in the chart — `CanonicalUsage.reasoning_tokens` exists but is not
  tracked by the session accumulators today; add only if the session fields are extended.
