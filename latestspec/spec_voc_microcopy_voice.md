# Microcopy Voice + Shared Format Helpers (SPEC-VOC)

**Status:** IMPLEMENTED
**Date:** 2026-05-14
**Branch base:** `feat/textual-migration`
**Addresses:** DS-7, DS-8, DS-9, DS-11, CMP-6, TB-9, TB-11 (wording side)
**Test file:** `tests/tui/test_microcopy_voice.py`
**Estimated tests:** ~20
**Concept doc:** None affected (voice guide is meta-policy).

---

## Summary

Flash hints, truncation chips, "ago" formatters, and warning prefixes each picked their own verb/voice across multiple waves. Toasts read as if written by five different authors. Three phrasings exist for "terminal too small"; four verbs for "output exceeded a bound"; two phrasings + a floor-mismatch for "Ns ago". `⚠ ` prefix is sometimes embedded in the message literal, sometimes added by the flash-hint caller.

This spec defines three voices, adds two shared format helpers, and rewrites the worst offenders.

---

## Implementation order

VOC-2, VOC-3, VOC-4 first (pure additions — no semantics change). Then VOC-1 (API addition + lint gate). Then VOC-5, VOC-6 (polish). **Never implement VOC-1 lint gate before VOC-2/3/4 helpers exist** — the gate would fire on still-valid call sites.

---

## VOC-1 — Three voices for flash/hint/toast strings

### Problem

Sampling `services/commands.py`, `services/context_menu.py`, and `app.py`:

| Site | Current | Voice |
|---|---|---|
| Interrupt | `Command interrupted` | result (past tense) |
| Affordance | `press o to open file` | imperative |
| Assignment | `Color → {color}` | arrow notation |
| State | `Compact ON  (/density to toggle)` | state + parenthetical |
| State | `clipboard empty` | state, lowercase |
| Error | `⚠  Cannot retry while agent is running` | warn prefix in literal |
| Error | `composer locked — skill not run` | no warn prefix |

### Fix

Document three voices in `docs/microcopy-voice.md` (new file, 1 page):

- **state**: `Compact: on` · `Clipboard: empty` (lowercase noun; colon-pair; no period)
- **result**: `Color set to {color}` · `Skill canceled` (past-participle; preserves user agency)
- **error**: `⚠ Cannot retry while agent is running` (warn prefix added by the caller via `level=WARN`, NOT literal)

Add `level` parameter to `HermesApp._flash_hint` (in `hermes_cli/tui/app.py`):

```python
def _flash_hint(
    self,
    text: str,
    duration: float = 1.5,
    *,
    level: int = NORMAL,           # imported from services.feedback
    key: str | None = None,
    priority: int = 0,
) -> None:
    prefix = {INFO: "", WARN: "⚠ ", ERROR: "✗ "}.get(level, "")
    self.feedback.flash("hint-bar", prefix + text, duration=duration, ...)
```

where `INFO`, `WARN`, `ERROR` are the existing constants from `services/feedback.py` (values 0/20/30 or similar). Note: `FeedbackService` itself does **not** grow a `flash_hint` method — the entry point is `HermesApp._flash_hint` only.

Rewrite the sample sites listed above to drop the `⚠ ` literal and pass `level=WARN` instead. `⚠ ` literal in message strings becomes a lint violation after this change.

**Known `⚠ ` literal sites that must be migrated (not exhaustive — see grep gate):**

- `services/commands.py`: 16 occurrences (lines 128, 215, 230, 288, 293, 553, 684, 781, 784, 788, 815, 836, 840, 844, 859, 882)
- `services/context_menu.py`: 4 occurrences of `"⚠ copy failed"` (lines 237, 246, 329, 344)
- `services/theme.py`: 1 occurrence — `f"⚠ {msg}"` pattern; replace with `level=WARN` call
- `app.py:1714`: `"⚠  Agent started, undo cancelled"` → `level=WARN`
- `tools_overlay.py:421,454`: `"⚠  terminal too narrow..."` — migrated via VOC-4
- `min_size_overlay.py:39,52`: `"⚠  Terminal too small..."` — migrated via VOC-4
- `tool_panel/_footer.py:629`: `" ⚠ payload truncated "` — migrated via VOC-2

Sites that are **exempt** (not flash literals; `⚠` used as display glyph or log text):
- `tool_blocks/_streaming.py:886,890,899` — cap_msg strings passed to `OmissionBar.set_counts`, not flash hints; addressed by VOC-2 rewrite
- `body_renderers/fallback.py:49` — `"… {N} more lines"` inline annotation, not a flash
- `widgets/turn_warning_banner.py:16,27` — banner widget, not a flash; addressed by VOC-6
- `body_renderers/browser_console.py:123` — status chip text, not a flash
- `body_renderers/base.py:189` — body renderer chip, not a flash
- `overlays/_legacy.py:591,593` — severity glyphs in `result.append`, not flash literals
- `session_widgets.py:166` — icon glyph, not a flash
- `perf.py:150,372,591` — performance log/label text, exempt
- `tool_group.py:343` — stall chip glyph, exempt
- `overlays/reference.py:740` — complexity label, exempt
- `body_renderers/_grammar.py:34,56` — glyph constant definitions, exempt
- `constants.py:49` — `ICON_WARNING = "⚠"` glyph constant, exempt
- `overlays/interrupt.py:591,593,1085` — severity glyphs and confirm text, exempt
- `emoji_registry.py:61` — emoji map entry, exempt

### Tests

- `test_flash_hint_warn_adds_prefix_once` — call `_flash_hint("text", level=WARN)`; assert delivered message is `"⚠ text"` not `"⚠ ⚠ text"`; catches double-prefix if caller and method both embed glyph
- `test_flash_hint_info_no_prefix` — call with `level=INFO`; assert delivered message has no `⚠ ` prefix; catches regression where INFO level accidentally prepends glyph
- `test_no_warn_prefix_in_message_literal` — grep gate: assert no `_flash_hint` call in migrated files contains `"⚠"` in its first positional argument; catches re-introduction of literal prefix
- `test_voice_guide_doc_exists` — assert `docs/microcopy-voice.md` exists and contains the three voice names ("state", "result", "error")

---

## VOC-2 — Shared `format_truncation()` helper

### Problem

`tool_blocks/_streaming.py:886,890,899` (three `⚠ ...` cap_msg variants), `tool_panel/_footer.py:629` (`" ⚠ payload truncated "`), `body_renderers/fallback.py:49` (`"… {N} more lines"`). Same condition, inconsistent messages and glyphs.

Note: `overlays/interrupt.py` queue cap is only `_log.warning(...)` (line 303) — it is **not** a user-visible flash and is **not** a call site for this helper.

### Fix

Add to `tool_blocks/_shared.py` (this module already exists with no import from `services/`, so no new dep is introduced):

```python
def format_truncation(kept: int, total: int, unit: str = "lines") -> str:
    """Canonical truncation chip. e.g. '200/300 lines (100 truncated)'."""
    dropped = max(0, total - kept)
    if dropped == 0:
        return f"{kept} {unit}"
    return f"{kept}/{total} {unit} ({dropped} truncated)"
```

All four user-visible call sites route through it. Verb is always "truncated". The `⚠ ` glyph is stripped from the message string at these sites; the cap_msg display context in `OmissionBar` may render with its own styling. When the truncation is structural (mid-JSON-array), append ` · mid-structure` (see TB-10).

**Migration for `_streaming.py:886,890,899`**: replace the three `cap_msg = "⚠ ..."` branches with `format_truncation`-based strings, dropping the embedded `⚠ ` glyph.

**Migration for `_footer.py:629`**: replace `" ⚠ payload truncated "` with `format_truncation`-based chip text.

**Migration for `fallback.py:49`**: replace `f"… {len(lines) - MAX} more lines"` with `format_truncation(MAX, len(lines))`.

### Tests

- `test_format_truncation_zero_dropped` — `format_truncation(200, 200)` returns `"200 lines"`, no slash; catches regression where zero-drop produces `"200/200 lines (0 truncated)"`
- `test_format_truncation_with_unit` — `format_truncation(5, 10, "items")` returns `"5/10 items (5 truncated)"`; catches hardcoded "lines" unit
- `test_streaming_uses_format_truncation` — grep/AST gate: assert `cap_msg` assignment sites in `_streaming.py` no longer contain the literal `"⚠"` glyph in their string; catches re-introduction of embedded glyph
- `test_fallback_json_truncation_marks_structural` — stub: call path through fallback renderer with oversized JSON; assert output contains "truncated"; catches regression to old "more lines" phrasing

---

## VOC-3 — Shared `format_relative_time()` helper

### Problem

`overlays/_legacy.py:539-549` (inline block: `"just now"`, `"{m}m ago"`, `"{h}h ago"`, `"{d}d ago"`, `"{w}w ago"`, absolute date fallback); `tool_panel/_footer.py:31-36` (function `_format_age`: `"completed {s}s ago"`, `"completed {m}m ago"`, `"completed {h}h ago"` — no floor, sub-60s renders as `"completed 0s ago"` for s=0). Same data, different framing; different floor; different unit coverage.

### Fix

Add to `tool_blocks/_shared.py`:

```python
def format_relative_time(seconds: float, *, verb: str | None = None) -> str:
    """'just now' | '3m ago' | 'completed 3m ago'.

    Floor: seconds < 5 → 'just now'.
    Units: s (5–59), m (60–3599), h (3600–86399), d (86400–604799),
           w (604800–4838399), absolute date (≥4838400).
    Negative seconds are treated as 0 (just now).
    seconds=5 is the first value that does NOT return 'just now'.
    """
    if seconds < 5:
        return f"{verb} just now" if verb else "just now"
    if seconds < 60:
        n, unit = int(seconds), "s"
    elif seconds < 3600:
        n, unit = int(seconds // 60), "m"
    elif seconds < 86400:
        n, unit = int(seconds // 3600), "h"
    elif seconds < 604800:
        n, unit = int(seconds // 86400), "d"
    elif seconds < 4838400:
        n, unit = int(seconds // 604800), "w"
    else:
        # absolute date fallback — caller passes epoch via seconds arg
        from datetime import datetime as _dt
        import time as _time
        abs_ts = _time.time() - seconds  # reconstruct epoch for formatting
        body = _dt.fromtimestamp(abs_ts).strftime("%Y-%m-%d")
        return f"{verb} {body}" if verb else body
    body = f"{n}{unit} ago"
    return f"{verb} {body}" if verb else body
```

**Note on `_legacy.py`**: the session list passes `diff = now - float(last_active)` (a delta in seconds). To preserve the absolute-date fallback in the absolute branch, the helper must accept `last_active_epoch` separately OR `_legacy.py` retains only the date-formatting fallback branch and routes the rest through the helper. Recommended: route sub-4838400s cases through the helper; keep the strftime branch locally with a `# VOC-3-exempt: absolute date` comment. The implementation detail must be specified during implementation, not deferred.

**Deletion instruction**: remove `_format_age` from `tool_panel/_footer.py` (lines 31-36) and replace all callers in that file with `format_relative_time(..., verb="completed")`. The inline block in `overlays/_legacy.py:539-549` is partially replaced (sub-4838400 cases); add a `# VOC-3-exempt: absolute date` comment on the retained strftime branch.

### Behavior table

| Input | Expected output (no verb) |
|---|---|
| seconds = -1 | `"just now"` |
| seconds = 0 | `"just now"` |
| seconds = 4 | `"just now"` |
| seconds = 5 | `"5s ago"` |
| seconds = 59 | `"59s ago"` |
| seconds = 60 | `"1m ago"` |
| seconds = 3599 | `"59m ago"` |
| seconds = 3600 | `"1h ago"` |
| seconds = 86399 | `"23h ago"` |
| seconds = 86400 | `"1d ago"` |
| seconds = 3600 with verb="completed" | `"completed 1h ago"` |

### Tests

- `test_format_relative_time_floor_just_now` — `format_relative_time(4)` returns `"just now"`; `format_relative_time(5)` returns `"5s ago"`; `format_relative_time(-1)` returns `"just now"`; catches off-by-one at the floor boundary
- `test_format_relative_time_with_verb` — `format_relative_time(3600, verb="completed")` returns `"completed 1h ago"`; catches verb being dropped or mis-placed
- `test_format_relative_time_units` — assert correct unit for s/m/h/d/w boundaries; catches wrong threshold values
- `test_session_list_uses_helper` — grep/AST gate: assert `overlays/_legacy.py` no longer contains the inline `f"{int(diff/60)}m ago"` f-string; catches failure to route through helper
- `test_tool_footer_uses_helper` — grep/AST gate: assert `_format_age` no longer defined in `tool_panel/_footer.py`; catches failure to delete old function

---

## VOC-4 — Shared `terminal_size_message()`

### Problem

`min_size_overlay.py:39,52` `⚠  Terminal too small ({w}×{h})`; `tools_overlay.py:421` `⚠  terminal too narrow for /tools overlay`; `tools_overlay.py:454` `⚠  terminal too narrow for /tools overlay` (duplicate, same text); `tools_overlay.py:127` `(terminal too narrow — resize to ≥60 cols)`. Four occurrences, three phrasings, three casings, three structures.

### Fix

Add to `services/feedback.py` (no new import dep — `feedback.py` does not import from `tool_blocks`):

```python
def terminal_size_message(
    *,
    min_cols: int,
    min_rows: int | None = None,
    feature: str | None = None,
) -> str:
    """Return a bare message string (no ⚠ prefix).

    Examples:
      terminal_size_message(min_cols=60)
        → "Terminal too small — resize to ≥60 cols"
      terminal_size_message(min_cols=60, min_rows=20)
        → "Terminal too small — resize to ≥60×20"
      terminal_size_message(min_cols=60, feature="/tools")
        → "Terminal too narrow for /tools — resize to ≥60 cols"
    """
```

Four sites route through it. `⚠ ` glyph added by callers via `level=WARN` on `_flash_hint` (VOC-1). For `tools_overlay.py:127` (a dim inline `Text` widget, not a flash), produce the bare message without glyph.

**All four sites to update:**
1. `min_size_overlay.py:39` — replace f-string with `terminal_size_message(min_cols=..., min_rows=...)` + `level=WARN`
2. `min_size_overlay.py:52` — same
3. `tools_overlay.py:421` — `terminal_size_message(min_cols=60, feature="/tools")` + `level=WARN`
4. `tools_overlay.py:454` — same as 3 (duplicate call)
5. `tools_overlay.py:127` — `terminal_size_message(min_cols=60)` (no glyph; already wrapped in `Text(..., style="dim")`)

### Tests

- `test_terminal_size_message_minimum_cols_only` — assert output is `"Terminal too small — resize to ≥60 cols"` for `min_cols=60`; catches wrong casing or missing resize clause
- `test_terminal_size_message_with_feature` — assert output is `"Terminal too narrow for /tools — resize to ≥60 cols"` for `min_cols=60, feature="/tools"`; catches feature suffix being dropped
- `test_terminal_size_message_cols_and_rows` — assert output contains `≥60×20` for `min_cols=60, min_rows=20`; catches rows being ignored
- `test_overlays_use_helper` — grep/AST gate: assert `min_size_overlay.py` and `tools_overlay.py` no longer contain the `⚠  Terminal too` or `⚠  terminal too narrow` literal strings; catches failure to migrate all sites

---

## VOC-5 — Empty-state copy with action path

### Problem

`overlays/skill_picker.py:209` — description fallback is `"no description"` (lowercase, no styling). `overlays/skill_picker.py:228,230` — filter-empty and install-empty states are `"[dim]No skills match your filter.[/dim]"` and `"[dim]No skills installed.[/dim]"` with no recovery hint.

### Fix

Empty states get a `· {hint}` suffix when an action is available:

- `No skills installed · see /help skills` (skill picker, line 230)
- `No skills match your filter · press Escape to clear` (skill picker, line 228)

Missing description for a real skill: italic `(undocumented)` not the string literal `"no description"` (line 209).

### Tests

- `test_skill_picker_empty_state_has_hint` — mount skill picker with empty skill list; assert rendered text contains `"No skills installed"` and `"/help skills"`; catches hint suffix being dropped
- `test_skill_undocumented_marked_italic` — construct candidate with no description; assert description cell contains `"(undocumented)"` and does not contain `"no description"`; catches regression to old literal
- `test_help_filter_empty_has_hint` — mount skill picker; set filter with no matches; assert text contains `"No skills match"` and `"Escape"`; catches hint suffix being dropped on filter-empty path

---

## VOC-6 — Banner text grammar for redundant warnings (TB-9 wording)

### Problem

`widgets/turn_warning_banner.py:16` — `DEFAULT_CONTENT = "⚠ tools returning no output - content below may be invented"`. Lowercase "tools", hyphen instead of em-dash, no count, no jump affordance, `⚠ ` embedded in class constant.

### Fix

`TurnWarningBanner` gains a `count` parameter. Constructor signature becomes:

```python
def __init__(
    self,
    *,
    count: int = 1,
    has_jump_binding: bool = False,
    title: str | None = None,   # preserved for existing callers
    body: str | None = None,    # preserved for existing callers
) -> None:
```

When `title`/`body` are None (new-style invocation), render:
```
⚠ {count} tool(s) produced no output · output may be invented
```
with `· press w to focus` appended only when `has_jump_binding=True`.

`⚠ ` is part of the rendered string (banner is a Static, not a flash — `level=WARN` pattern does not apply here). `DEFAULT_CONTENT` is removed; the constructor always computes the string.

Update the call site(s) in `app.py` that mount `TurnWarningBanner` to pass `count=` and `has_jump_binding=`.

### Tests

- `test_turn_warning_banner_includes_count` — `TurnWarningBanner(count=3)` renders a string containing `"3"`; catches count being ignored
- `test_turn_warning_banner_omits_jump_when_no_binding` — `TurnWarningBanner(count=1, has_jump_binding=False)` renders without `"press w"`; catches jump hint appearing unconditionally
- `test_turn_warning_banner_includes_jump_when_binding` — `TurnWarningBanner(count=1, has_jump_binding=True)` renders with `"press w"`; catches hint being suppressed when binding exists
- `test_turn_warning_banner_uses_shared_warn_prefix` — rendered string starts with `"⚠ "`; catches glyph being dropped

---

## Out of scope

- The full microcopy literal sweep. This spec lands the helpers + voice guide + high-visibility rewrites; future cleanup tracked as opportunistic edits with the new gates blocking regressions.
- `overlays/interrupt.py:1085` confirm-text (`"Press Enter again to confirm..."`) — imperative voice is correct here; no change.
- `tools_overlay.py:728` (`"⚠  panel not found"`) — low-frequency error path; deferred to the full literal sweep.
- `app.py:1916` (`f"⚠ {title} — {body}"`) — TurnWarningBanner body construction for guardrail banners; addressed by VOC-6 constructor change if it routes through `TurnWarningBanner`, otherwise deferred.

## Rollout

Helpers first (VOC-2, VOC-3, VOC-4) — pure additions, no semantics change. Then VOC-1 (flash_hint level) + lint gate. Then VOC-5, VOC-6 polish. Three PRs if branch-base limits. The lint gate (`test_no_warn_prefix_in_message_literal`) must not be merged before the migration of the flash sites is complete.
