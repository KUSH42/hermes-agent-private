# Polish — Nameplate Single-Mount, Emoji-Boundary Dedup, Glyph Semantics Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-10 MED-1, MED-5, LOW-1, LOW-2, LOW-3
**Test file:** `tests/tui/test_nameplate_and_polish.py` *(new file to be created)*
**Estimated tests:** 14

---

## Summary

Five small, independent polish items surfaced in the 2026-05-10 audit. Bundled into one spec because each individual fix is < 30 lines and the test file naturally groups by surface area. None of these are blocking; they raise the quality floor of the existing surfaces.

---

## NEP-1 — Duplicate `△ Matrix` agent nameplate

### Problem

The screenshot shows two `△ Matrix` rows: one above the assistant response (correct) and one above the input composer (wrong). The duplicate comes from two separate render paths:

1. **`TitledRule`** (`renderers.py`) — renders `accent_char + nameplate_text` in each turn header. This is the **correct** location.
2. **`AssistantNameplate` singleton** (`app.py:628`, `id="nameplate"`) — a persistent app-level widget positioned above the input bar. This is the **wrong** location per the audit.

The composer must not render the agent nameplate; only the response turn header should.

Note: `TitledRule` has a `self._nameplate: "Any | None" = None` hook (initialized in `renderers.py:830`) for future per-turn animated name rendering, but it is currently always `None` (never set after init). The turn header shows the static `title_text` for the name portion. The only live `AssistantNameplate` instance is the app-level singleton.

### Fix

Remove or hide the `AssistantNameplate` singleton at `app.py:628`. First confirm the widget is write-only (no external code reads its reactive state):

```bash
grep -rn "AssistantNameplate\|id=\"nameplate\"\|query_one.*nameplate\|\.transition_to\|\.glitch\|\.set_active_label" hermes_cli/tui/
```

The app-level widget is expected to only receive writes (`transition_to_active`, `transition_to_idle`, `glitch`, `set_active_label`) from the nameplate watcher blocks in `app.py` (approximate lines 1389–1399 and 1839–1849 — confirm exact lines with the grep above). If any other file reads from it, document and decouple before removing.

If the widget drives state consumed by other subscribers (e.g., `link_to_rule`, `status_phase` watchers), decouple by moving that state to the `TitledRule` render path. If the composer needs to indicate which agent is active, use a single colored chip in the status bar — not a duplicate nameplate.

### Tests (3)

- `test_nameplate_single_mount_per_response_turn` — `app.query("AssistantNameplate")` returns at most 1 widget (the `TitledRule`'s private instance, if it is mounted in DOM; otherwise 0). Agent name appears in turn header text.
- `test_composer_does_not_show_nameplate_widget` — no `AssistantNameplate` widget with `id="nameplate"` is visible in the DOM (either absent or `display == "none"`).
- `test_nameplate_count_stable_across_three_turns` — after three message exchanges, `app.query("AssistantNameplate")` count does not grow with turn count.

---

## NEP-2 — Agent presence glyph `△` semantically wrong

### Problem

`△` is a warning-family glyph (paired with `⚠`). It appears as the `accent_char` in each `TitledRule` turn header. `⚠` is correctly used for the 961-commits-behind banner — overloading `△` for both meanings creates ambiguity.

### Current implementation context

In `TitledRule._render_normal()` (`renderers.py:927`), the accent glyph comes from `title_text`:

```python
title = self.title_text                     # e.g. "⚕ Hermes" or "△ Matrix"
accent_index = next(i for i, c in enumerate(title) if not c.isspace())
accent_char = title[accent_index]           # "△" (or "⚕")
```

`accent_char` is then rendered at line 1016: `t.append(accent_char, style=f"bold {glyph_color}")`.

The glyph color is already state-driven (`glyph_idle`, `glyph_active`, `glyph_err`) but the **character itself** is static (read from `title_text`). The fix makes the **character** phase-aware.

### Fix

Add `_compute_phase_glyph()` to `TitledRule` and replace the static `accent_char` at line 1016:

```python
_PHASE_GLYPH: dict[str, str] = {
    "idle":      "●",    # agent not running, no error
    "streaming": "▶",    # agent_running == True
    "settled":   "◆",    # turn just completed (transient, ≈2s)
    "error":     "⚠",    # _glyph_error == True
}

def _compute_phase_glyph(self) -> str:
    if self._glyph_error:
        return _PHASE_GLYPH["error"]
    if getattr(self.app, "agent_running", False):
        return _PHASE_GLYPH["streaming"]
    if self._settled:
        return _PHASE_GLYPH["settled"]
    return _PHASE_GLYPH["idle"]
```

Add `self._settled: bool = False` and `self._settled_timer: "object | None" = None` to `__init__`. Wire it in `_on_state_change()`:

```python
def _on_state_change(self, _value: object = None) -> None:
    was_running = getattr(self, "_was_running", False)
    now_running = getattr(self.app, "agent_running", False) or getattr(self.app, "command_running", False)
    if now_running:
        # Agent restarted — clear stale settled state immediately.
        # _compute_phase_glyph() already prioritises agent_running over _settled,
        # so the glyph is correct either way; clearing avoids stale timer teardown.
        self._settled = False
    elif was_running and not now_running:
        # Agent just stopped. Snap pulse to idle immediately, then show ◆ for 2s.
        self._pulse_stop()   # call before timer so glyph_color snaps to glyph_idle
        self._settled = True
        if self._settled_timer is not None:
            try:
                self._settled_timer.stop()
            except Exception:
                _log.debug("TitledRule: settled timer stop failed", exc_info=True)
        self._settled_timer = self.set_timer(2.0, self._clear_settled)
    self._was_running = now_running
    # ... existing pulse start/stop for running state ...

def _clear_settled(self) -> None:
    self._settled = False
    self._settled_timer = None
    self.refresh()
```

Priority order in `_compute_phase_glyph()` is error → streaming → settled → idle, so even if a stale `_settled` timer fires while the agent is running, the glyph correctly shows `▶` (streaming takes priority over settled).

In `_render_normal()`, replace line 1016:

```python
glyph = self._compute_phase_glyph()
t.append(glyph, style=f"bold {glyph_color}")
```

The existing `glyph_color` interpolation (`glyph_idle → glyph_active` while streaming, `glyph_err` on error) already provides the correct color for each phase. For `◆` settled, use `glyph_idle` (it's a brief completion indicator before returning to idle color).

**Note on `AssistantNameplate.render()`:** The standalone nameplate widget (being removed by NEP-1) renders its own text without a separate glyph prefix. No changes to `AssistantNameplate.render()` are needed for NEP-2. If the widget is kept as `display:none` for state driving, its render output is invisible.

**Leading glyph in `title_text`:** After adding phase-aware `_compute_phase_glyph()`, the static glyph in `title_text` (e.g., `"△ Matrix"`) is no longer used for the accent char display. Add a module-level helper (matching the convention of other module-level helpers in `renderers.py`) and apply it when initializing `title_text`:

```python
# module-level (near other module helpers in renderers.py):
def _strip_leading_glyph(name: str) -> str:
    """Strip exactly one leading non-alphanumeric, non-space character."""
    if name and not name[0].isalnum() and not name[0].isspace():
        return name[1:].lstrip()
    return name
```

In `TitledRule.__init__`:
```python
self.title_text = _strip_leading_glyph(title or _skin_branding("response_label", "⚕ Hermes"))
```

The glyph character is determined by `_compute_phase_glyph()`. The glyph color is set independently by the existing `glyph_color` logic in `_render_normal()` (based on pulse state and `_glyph_error`).

| PHASE | Glyph char | Color (from existing logic) | Condition |
|---|---|---|---|
| idle | `●` | `glyph_idle` (no pulse) | no error, agent not running, not settled |
| streaming | `▶` | `glyph_active` (pulse interpolated) | `agent_running == True` |
| settled | `◆` | `glyph_idle` (pulse stopped on agent stop) | 2s after agent stops running |
| error | `⚠` | `glyph_err` (hard red) | `_glyph_error == True` |

### Tests (5)

- `test_nameplate_glyph_idle` — construct `TitledRule(show_state=True)`, no transitions; `_render_normal()` output contains `"●"`.
- `test_nameplate_glyph_streaming` — set `app.agent_running = True`, call `_on_state_change()`; render → contains `"▶"`.
- `test_nameplate_glyph_settled` — transition agent_running True → False; render immediately after → contains `"◆"`.
- `test_nameplate_glyph_error` — call `set_error(True)`; render → contains `"⚠"`.
- `test_nameplate_glyph_error_blocks_settled` — set `_glyph_error=True`, transition agent_running True → False; render → contains `"⚠"` (not `"◆"`), confirming error priority.

---

## NEP-3 — Emoji-suffix dedup misses "for u 🐸" then bare "for u" boundary

### Problem

Screenshot prose:

```
ew u actually read the news? ... lemme pull some actual stories for u 🐸
some actual stories for u
```

DEDUP-1/2 (`_last_prose_idx routing in _write_prose_inline_emojis`, IMPLEMENTED 2026-05-09) handles the case where the new emit's `plain` **starts with** the previous `plain` (`plain.startswith(prev_plain)` at response_flow.py:1482). It does not handle: previous `plain` ends with `<text> :emoji_name:`, next emit is bare `<text>`.

### Fix

In `_write_prose_inline_emojis` (`response_flow.py:1434`), the actual method signature is:

```python
def _write_prose_inline_emojis(self, rich_text: "Text", plain: str) -> bool:
```

The `_log_plains` list holds committed plain text at each logical index. The existing dedup block at lines 1480–1485 reads:

```python
prev_idx = self._last_prose_idx
prev_plain = self._log_plains[prev_idx] if prev_idx is not None and prev_idx < len(self._log_plains) else ""
if prev_idx is not None and prev_plain and plain.startswith(prev_plain):
    self._apply_write_to_log(prev_idx, rich_text)
```

**Insert** the following 5 lines immediately after the existing `prev_plain = ...` line (i.e., after line 1481, before line 1482). Do NOT replace the existing if/else — the existing `_apply_write_to_log` path must continue to fall through to the `_prose_callback` at line 1497:

```python
# NEW: trailing-emoji boundary check — drop bare text if previous line had trailing emoji.
# Condition `stripped_prev != prev_plain` ensures the check only fires when stripping
# actually removed emoji (avoids firing on pure-text duplicates, which the existing
# startswith check below handles correctly via _apply_write_to_log).
stripped_prev = _strip_trailing_emoji_shortcodes(prev_plain)
if prev_idx is not None and stripped_prev and stripped_prev != prev_plain and plain.rstrip() == stripped_prev:
    _log.debug("dropping prose dedup: trailing-emoji boundary match plain=%r", plain)
    return True  # drop entirely; callback not fired for dropped lines
```

The resulting block (lines 1480–1495) becomes:

```python
prev_idx = self._last_prose_idx
prev_plain = self._log_plains[prev_idx] if prev_idx is not None and prev_idx < len(self._log_plains) else ""
# NEW: boundary check (early exit; before startswith check)
# Only fires when prev_plain actually contained emoji (stripped_prev != prev_plain).
stripped_prev = _strip_trailing_emoji_shortcodes(prev_plain)
if prev_idx is not None and stripped_prev and stripped_prev != prev_plain and plain.rstrip() == stripped_prev:
    _log.debug("dropping prose dedup: trailing-emoji boundary match plain=%r", plain)
    return True  # don't commit a new log entry; no callback needed for dropped lines
# existing DEDUP-1/2 if/else (unchanged):
if prev_idx is not None and prev_plain and plain.startswith(prev_plain):
    self._apply_write_to_log(prev_idx, rich_text)
else:
    prose_log.write_inline(spans)
    self._log_texts.append(rich_text)
    self._log_plains.append(plain)
    self._logical_index += 1
    self._last_prose_idx = self._logical_index - 1
# callback fires for all non-dropped paths (line 1497 — unchanged)
```

Add a private module-level pure helper after `_EMOJI_RE`:

```python
def _strip_trailing_emoji_shortcodes(s: str) -> str:
    """Strip all :emoji_name: shortcodes and trailing whitespace from s."""
    return _EMOJI_RE.sub("", s).rstrip()
```

`_EMOJI_RE` is already defined in `response_flow.py` as `re.compile(r":([a-zA-Z0-9_-]+):")`. The screenshot's `🐸` corresponds to `:frog:` in the internal plain-text representation used by `_log_plains`.

### Behavior table

`stripped_prev != prev_plain` ensures the new check only fires when `prev_plain` contained emoji.

| Last `_log_plains[prev_idx]` | New `plain` | Path | Result |
|---|---|---|---|
| `"foo bar :frog:"` | `"foo bar"` | new boundary check (stripped≠prev, match) | early return; line dropped |
| `"foo bar :frog:"` | `"foo baz"` | new boundary check (no match) → startswith=False → write_inline | write new log entry |
| `"foo bar"` (no emoji) | `"foo bar"` | new boundary check skipped (`stripped==prev`) → startswith=True → `_apply_write_to_log` | update existing entry (existing DEDUP-1/2 path) |
| `"foo bar"` | `"foo bar :frog:"` | new boundary check skipped (`stripped==prev`) → startswith=True → `_apply_write_to_log` | update existing entry (emoji decoration via DEDUP-1/2) |
| `":frog:"` (emoji-only) | `"foo"` | new boundary check — `stripped_prev=""`, guard `if stripped_prev` is False, skipped → startswith=False → write_inline | write new log entry |

### Tests (4)

- `test_prose_dedup_strip_trailing_emoji_then_match_drops` — prev_plain = `"stories for u :frog:"`, new plain = `"stories for u"` → dropped; `_log_plains` length unchanged.
- `test_prose_dedup_strip_trailing_emoji_different_text_commits` — prev_plain = `"stories for u :frog:"`, new plain = `"stories for baz"` → committed; `_log_plains` length increases by 1.
- `test_prose_dedup_no_emoji_uses_existing_path` — prev_plain = `"foo bar"`, new plain = `"foo bar"` → new boundary check skipped (`stripped_prev == prev_plain`); routes through existing `startswith` path → `_apply_write_to_log` (updates existing entry, no new log entry).
- `test_strip_trailing_emoji_shortcodes_unit` — direct unit test of the helper: `":frog:"` → `""`, `"text :frog:"` → `"text"`, `"text"` → `"text"`, `":a: :b:"` → `""`.

---

## NEP-4 — Footer affordance row sparse and visually ambiguous

### Problem

The affordance row below the input area reads `F1 help · ^F search · / cmd · ^J session`. Two issues:

1. **`/` reads as a separator** because the row uses `·` and the slash is not visually distinct.
2. **Static across modes** — the affordances never change as the input mode shifts.

### Implementation context

`InputLegendBar` (`hermes_cli/tui/widgets/input_legend_bar.py`) is the target widget. It already renders mode-specific affordance hints using `LEGEND_ENTRIES` keyed by mode string. Currently it has no `"normal"` key, so it hides in `InputMode.NORMAL`. The `"F1 help · ^F search · / cmd · ^J session"` row the audit refers to is rendered in NORMAL mode by whatever mechanism is currently active (Textual built-in `Footer` or a custom widget — confirm with `grep -rn "F1.*help\|Footer" hermes_cli/tui/`).

**NEP-4b is deferred** — making the entire affordance row mode-aware requires understanding how the NORMAL-mode footer is currently rendered and possibly replacing it. This is a larger surface than the other NEP items. Defer to a dedicated `nep4b-mode-aware-footer-spec.md`.

### Fix (NEP-4a only)

**NEP-4a — Distinguish slash from separator.** This fix is additive: it adds a `"normal"` mode entry to `InputLegendBar` regardless of what the current NORMAL-mode footer renders. The existing NORMAL-mode footer (whether Textual's built-in `Footer` or another widget) continues to work; the investigation step in the Implementation context above determines whether it needs to be hidden or replaced.

In `InputLegendBar`, add a new private method `_build_normal_mode_markup()` and call it from `show_legend()` when `mode == "normal"`. The existing `_build_markup(entries)` remains unchanged for all other modes.

```python
def _cmd_token_color(self) -> str:
    """Resolve slash-command token color from skin vars."""
    try:
        v = self.app.get_css_variables() or {}
        return v.get("slash-cmd-color", v.get("accent-interactive", v.get("primary", "#5f87d7")))
    except Exception:
        _log.debug("InputLegendBar: cmd_token_color failed", exc_info=True)
        return "#5f87d7"

def _build_normal_mode_markup(self) -> str:
    """Build NORMAL mode affordance row with slash in cmd-token color."""
    k = self._key_color()
    cmd_color = self._cmd_token_color()
    return (
        f"[bold {k}]F1[/] [dim]help[/dim]"
        + _SEP
        + f"[bold {k}]^F[/] [dim]search[/dim]"
        + _SEP
        + f"[{cmd_color}]/[/] [dim]cmd[/dim]"   # slash in cmd-token color, not dim
        + _SEP
        + f"[bold {k}]^J[/] [dim]session[/dim]"
    )
```

In `show_legend()`, add:

```python
def show_legend(self, mode: str) -> None:
    if mode == "normal":
        markup = self._build_normal_mode_markup()
    else:
        entries = self.LEGEND_ENTRIES.get(mode)
        markup = self._build_markup(entries) if entries is not None else ""
    # ... existing update/class logic ...
```

The `·` separators remain in dim color. The `/` gets `cmd_token_color` (e.g., `$slash-cmd-color` or `$accent-interactive`).

### Tests (2)

- `test_footer_slash_cmd_token_color_not_dim` — call `show_legend("normal")`, inspect the rendered markup; assert `/` span uses a non-dim color (cmd-token color) while `·` separator spans use dim style.
- `test_footer_affordances_keys_match_input_modes` — assert `InputLegendBar.LEGEND_ENTRIES.keys()` is a subset of valid mode strings (catches staleness when `InputMode` enum changes).

---

## Implementation order

Independent — order does not matter. Recommend:

1. NEP-3 (prose dedup) — most user-visible, smallest surface.
2. NEP-1 (duplicate nameplate) — catch with invariant test.
3. NEP-2 (glyph semantic) — cosmetic but clearly specified.
4. NEP-4a only (slash color) — lowest priority; NEP-4b deferred.

---

## Test file layout

```python
# tests/tui/test_nameplate_and_polish.py  (new file)

class TestNamePlateMountDiscipline:    # 3 tests (NEP-1)
class TestNamePlateGlyphSemantics:     # 5 tests (NEP-2)
class TestProseEmojiBoundaryDedup:     # 4 tests (NEP-3)
class TestFooterAffordances:           # 2 tests (NEP-4)
# Total: 14 tests
```

---

## Out of scope

- Status bar rework (LOW-3 from audit — defer to its own spec if it becomes painful; current behavior is correct, just visually low-resolution).
- Composer-mode enum refactor (already covered by other specs).
- Skin token reassignment for the new agent glyphs (use existing tokens).
- NEP-4b mode-aware affordance switching (deferred — see `nep4b-mode-aware-footer-spec.md`).
