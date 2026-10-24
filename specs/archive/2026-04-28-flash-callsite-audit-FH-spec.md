# Flash Call-Site Audit — FH Spec

**Status:** DRAFT
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** FH-H1, FH-H2, FH-H3, FH-M1, FH-M2, FH-M3, FH-M4, FH-M5, FH-L1, FH-L2, FH-L3, FH-L4
**Test file:** `tests/tui/test_flash_callsites.py`
**Estimated tests:** 28

---

## Summary

`services/feedback.py` was hardened in the FB-H1..FB-L2 audit (commit 5be5cfc04). Its callers were not. ~80 call sites split between two-tier API (`app._flash_hint(text, dur)` ≈70 sites; `app.feedback.flash(channel, ...)` ≈13 sites) reveal: a project-rule violation (bare `except: pass`), magic-number priority literals that invert the documented severity scale, a duplicated `duration=9999` "persist forever" sentinel, error and confirmation flashes competing at equal priority on the hint-bar channel, overbroad exception swallows, and several stale or under-specified conventions (tone, key, emoji, durations).

This spec hardens the call-site layer to the same standard as the service layer — every flash carries deliberate priority, the persistent duration is a named constant, and ad-hoc duration / emoji magic numbers go through a small named-constant set.

Out of scope: changes inside `services/feedback.py` itself (its audit is closed). Changes to the FlashHandle / on_expire / SettledAware contract.

---

## FH-H1 — Bare swallow in tool-discovery flash

### Problem

`hermes_cli/tui/tool_panel/_completion.py:114-124`:

```python
try:
    from hermes_cli.tui.services import feedback as _fb_mod
    self.app.feedback.flash(  # type: ignore[attr-defined]
        "hint-bar",
        "  [?] or F1 → tool keys",
        duration=3.0,
        priority=_fb_mod.LOW,
        key="tool-discovery",
    )
except Exception:  # noqa: bare-except
    pass
```

Violates project CLAUDE.md ("never silently swallow exceptions"). The `# noqa: bare-except` worsens it — the linter is being told to ignore the violation rather than the violation being fixed.

### Fix

Replace the swallow with a `_log.debug(..., exc_info=True)`. Module already imports `_log` (use existing or add `import logging; _log = logging.getLogger(__name__)` at top if missing).

```python
except Exception:
    _log.debug("tool-discovery flash failed", exc_info=True)
```

Verify module has `_log` defined; add the standard pattern if not.

### Tests (2)

- `test_fh_h1_tool_discovery_flash_logs_on_exception` — patch `feedback.flash` to raise; assert one `_log.debug` call with `exc_info` truthy.
- `test_fh_h1_no_noqa_bare_except_in_completion` — AST-walk `tool_panel/_completion.py`; assert no `# noqa: bare-except` comments remain.

---

## FH-H2 — Magic priority literals diverge from constants

### Problem

`hermes_cli/tui/services/watchers.py` uses raw int priorities:

| Line | Site | Raw priority | Stated meaning |
|------|------|--------------|----------------|
| 171  | `compact_warn` (95% ctx)   | `priority=5`  | warn |
| 184  | `compaction_warn_99`       | `priority=8`  | crit |
| 519  | `on_status_error` banner   | `priority=10` | error |

Constants exported from `services/feedback.py`: `LOW=0, NORMAL=10, WARN=20, ERROR=30, CRITICAL=40`. The raw literals do not match this scale:

- `priority=10` (status_error) reads as `NORMAL`.
- `priority=20` (`WARN`) is used by `input/_history.py:100` for "history write failed" — a less critical failure than a status error.
- Result: a status error banner can be preempted by a routine compact-mode toggle confirmation if any caller passes `priority=NORMAL`.

### Fix

In `watchers.py`:

```python
from hermes_cli.tui.services.feedback import WARN, ERROR, CRITICAL

# line 171: 95% context warning
priority=WARN,

# line 184: 99% context warning (crit)
priority=ERROR,

# line 519: status_error banner
priority=CRITICAL,
```

This restores the documented total order: `CRITICAL > ERROR > WARN > NORMAL > LOW`. Status errors top of the stack; context-99% above context-95%; both above any default-priority confirmation flash.

### Behavior table

| Site | Before | After | Outranks |
|------|--------|-------|----------|
| compact_warn 95% | 5 | WARN (20) | NORMAL confirmations |
| compact_warn 99% | 8 | ERROR (30) | WARN, NORMAL |
| status_error | 10 | CRITICAL (40) | every other flash |

### Tests (4)

- `test_fh_h2_compact_warn_95_priority_warn` — call `WatchersService.on_status_compaction_progress(0.96)`; assert `feedback.flash` called with `priority=WARN`.
- `test_fh_h2_compact_warn_99_priority_error` — call with `0.99`; assert `priority=ERROR`.
- `test_fh_h2_status_error_priority_critical` — set `app.status_error="boom"`; assert `priority=CRITICAL`.
- `test_fh_h2_status_error_outranks_compact_warn` — emit compact-warn flash, then status_error; assert second preempts (FlashHandle.displayed=True for both).

---

## FH-H3 — `duration=9999` sentinel duplicated

### Problem

Two sites pass `duration=9999` as a "persist until cancel" sentinel:

- `hermes_cli/tui/services/watchers.py:518` (status_error banner)
- `hermes_cli/tui/input/_history.py:155` (rev-search hint)

No named constant. If `FeedbackService` ever changes its handling of large vs. infinite durations (e.g. clamping, scheduling), both sites silently drift.

### Fix

Add to `services/feedback.py` after the `Priority constants` block (line ~40):

```python
# ---------------------------------------------------------------------------
# Duration constants
# ---------------------------------------------------------------------------

DUR_TICK: float = 0.5        # micro confirmations (✓, copy, done)
DUR_BRIEF: float = 1.5       # short confirmations (mode toggles)
DUR_INFO: float = 2.0        # neutral info (default)
DUR_WARN: float = 3.0        # warning hints
DUR_LONG: float = 6.0        # context-pressure / write-fail warnings
DUR_PERSISTENT: float = 1e9  # "persist until cancel" sentinel; do not use float('inf') —
                             # FlashState.expires_at is computed via time.monotonic()+duration
                             # which would overflow comparisons.
```

Replace both call sites with `DUR_PERSISTENT`. Also export the new constants in the module docstring's "Public surface" section.

### Tests (3)

- `test_fh_h3_dur_persistent_constant_is_finite` — assert `DUR_PERSISTENT` is finite (not `inf`) so `time.monotonic() + DUR_PERSISTENT` does not overflow.
- `test_fh_h3_status_error_uses_dur_persistent` — call status_error path; assert `feedback.flash` called with `duration=DUR_PERSISTENT`.
- `test_fh_h3_rev_search_uses_dur_persistent` — invoke rev-search action; assert flash duration is `DUR_PERSISTENT`.

---

## FH-M1 — Stale comment in code_blocks.flash_copy

### Problem

`hermes_cli/tui/widgets/code_blocks.py:114-123`:

```python
try:
    self.app.feedback.flash(
        f"code-footer::{self.id}",
        flash_label,
        duration=duration,
        key="copy",
    )
except Exception:
    # CSS variable lookup failed; use default theme
    pass
```

Comment refers to CSS variables. Body is a `feedback.flash` call. Likely a copy-paste leftover from earlier code. The "swallow is correct" justification therefore reads as fiction to a future reader.

### Fix

Replace comment with the same wording used in `tool_blocks/_header.py:591` (decorative-flash convention):

```python
except Exception:  # FeedbackService unavailable; flash is decorative, safe to skip
    pass
```

### Tests (1)

- `test_fh_m1_code_blocks_comment_replaced` — read `widgets/code_blocks.py`; assert string `"CSS variable lookup failed"` not present and string `"flash is decorative"` is present in `flash_copy`.

---

## FH-M2 — `_flash_hint` lacks priority — errors clobbered by confirmations

### Problem

`hermes_cli/tui/app.py:2640-2641`:

```python
def _flash_hint(self, text: str, duration: float = 1.5) -> None:
    self.feedback.flash("hint-bar", text, duration=duration)
```

Every caller (~70 sites) lands at default `priority=NORMAL`. Result: warning text and confirmation text compete equally on `hint-bar`.

Examples (`services/commands.py`):

```python
app._flash_hint("⚠  No active agent — send a message first", 2.0)   # warn
app._flash_hint("Left pane width → 30", 2.0)                          # confirmation
app._flash_hint("✗ export failed: permission denied", 3.0)           # error
```

The latter two preempt the first if issued in sequence (NORMAL >= NORMAL).

### Fix

1. Extend signature:

```python
def _flash_hint(
    self,
    text: str,
    duration: float = 1.5,
    *,
    priority: int | None = None,
) -> None:
    from hermes_cli.tui.services.feedback import NORMAL, WARN, ERROR
    if priority is None:
        # Auto-classify by leading glyph for backwards compatibility.
        if text.startswith("✗"):
            priority = ERROR
        elif text.startswith("⚠"):
            priority = WARN
        else:
            priority = NORMAL
    self.feedback.flash("hint-bar", text, duration=duration, priority=priority)
```

2. Document the auto-classification in the method docstring. Glyph contract: `✗` → ERROR, `⚠` → WARN, anything else → NORMAL.

3. No call-site changes required for compatibility — auto-classification handles existing strings. New callers MAY pass `priority=` explicitly.

### Behavior table

| Leading glyph | Auto priority | Example |
|---------------|---------------|---------|
| `✗`           | ERROR         | `"✗ export failed"` |
| `⚠`           | WARN          | `"⚠  No active agent"` |
| (none / `✓` / `✨` / `↩` / `📅` / `ℹ`) | NORMAL | `"✨  Fresh start!"` |

### Tests (5)

- `test_fh_m2_flash_hint_default_normal` — `app._flash_hint("hello", 2.0)`; assert flash called with `priority=NORMAL`.
- `test_fh_m2_flash_hint_warn_glyph` — `"⚠  bad"`; assert `priority=WARN`.
- `test_fh_m2_flash_hint_error_glyph` — `"✗ failed"`; assert `priority=ERROR`.
- `test_fh_m2_flash_hint_explicit_priority_overrides_glyph` — `_flash_hint("⚠ x", 1.0, priority=NORMAL)`; assert `priority=NORMAL`.
- `test_fh_m2_warning_outranks_confirmation` — emit `"⚠  bad"` then `"Left pane width → 30"`; assert second blocked (`displayed=False`).

---

## FH-M3 — Overbroad `except Exception` around `_flash_hint`

### Problem

5 sites swallow `Exception` with comment `# app._flash_hint unavailable`:

- `hermes_cli/tui/tools_overlay.py:805-806, 820-821`
- `hermes_cli/tui/input/widget.py:441-443, 451-453`
- `hermes_cli/tui/input/_autocomplete.py:188-190`

The only "unavailable" failure mode is `AttributeError` (test harness app without `_flash_hint`). Catching `Exception` hides genuine bugs (e.g. `KeyError` from unregistered hint-bar channel, internal `feedback.flash` regressions).

### Fix

Narrow to `AttributeError`:

```python
try:
    self.app._flash_hint(f"sort: {sort_label}", 1.5)
except AttributeError:  # test harness app without _flash_hint
    pass
```

Five sites, mechanical edit. Update comments to match.

### Tests (2)

- `test_fh_m3_only_attribute_error_swallowed` — AST-walk the 5 files; assert each `_flash_hint` call's surrounding `except` clause names exactly `AttributeError`.
- `test_fh_m3_keyerror_propagates` — wire a fake `app._flash_hint` that raises `KeyError`; call `tools_overlay.action_cycle_sort_mode`; assert `KeyError` propagates (not swallowed).

---

## FH-M4 — Bare swallow in `_history.py:147`

### Problem

`hermes_cli/tui/input/_history.py:145-148`:

```python
try:
    self.placeholder = f"reverse-i-search: {query_display}_"  # type: ignore[attr-defined]
except Exception:
    pass
```

No comment. No log. Adjacent to flash sites in the same function.

### Fix

Narrow to `AttributeError` (placeholder may not exist on test stub) and add comment:

```python
try:
    self.placeholder = f"reverse-i-search: {query_display}_"  # type: ignore[attr-defined]
except AttributeError:  # placeholder attribute missing on non-Input subclass
    pass
```

Same treatment for the second swallow at `_history.py:157` (around the rev-search hint flash):

```python
except AttributeError:  # FeedbackService unavailable in test harness
    pass
```

### Tests (1)

- `test_fh_m4_history_swallows_narrow` — AST-walk `input/_history.py`; assert no `except Exception:` immediately followed by `pass` remains in `action_rev_search`.

---

## FH-M5 — `_flash_hint` not on a Protocol; every caller uses `# type: ignore`

### Problem

`grep '_flash_hint.*type: ignore'` returns 7+ sites. Caller pattern is universally:

```python
self.app._flash_hint(...)  # type: ignore[attr-defined]
```

Type-checker has no knowledge that HermesApp exposes `_flash_hint`. Every consumer either pays the `type: ignore` tax or wraps in try/except (FH-M3).

### Fix

Out of scope for this spec — implementing requires touching the App class hierarchy and would conflict with the freeze-respecting "minimal call-site fixes" theme. **Document as deferred work** in the spec changelog. No code change in this spec; recorded so it is not lost.

### Tests (0)

Documentation-only.

---

## FH-L1 — Duration constants

### Problem

12 distinct duration magic numbers across the codebase (0.45, 0.5, 1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 9999). No scale.

### Fix

The constants from FH-H3 (`DUR_TICK / DUR_BRIEF / DUR_INFO / DUR_WARN / DUR_LONG / DUR_PERSISTENT`) become the supported scale. **Migrate `commands.py` only** in this spec — it is the largest single user (~70 calls) and the easiest mechanical sweep. Other modules (`tools_overlay.py`, `app.py`, `input/widget.py`) remain untouched until a future audit.

Mapping for `commands.py`:

| Old | New |
|-----|-----|
| 1.5 | DUR_BRIEF |
| 2.0 | DUR_INFO |
| 2.5 | DUR_INFO (round down) |
| 3.0 | DUR_WARN |
| 4.0 | DUR_WARN (round down) |
| 5.0 | DUR_LONG (round down) |

Edge cases (1.2, 0.45, 0.5, 8.0) do not appear in `commands.py`; leave their original sites alone.

### Tests (2)

- `test_fh_l1_commands_uses_named_durations` — AST-walk `services/commands.py`; assert no float literals appear as the second positional arg of `_flash_hint` calls.
- `test_fh_l1_dur_constants_exported` — `from hermes_cli.tui.services.feedback import DUR_TICK, DUR_BRIEF, DUR_INFO, DUR_WARN, DUR_LONG, DUR_PERSISTENT` succeeds.

---

## FH-L2 — Emoji prefix spacing inconsistent

### Problem

Same glyphs used with 1-space, 2-space, and 3-space gutters across `commands.py`, `watchers.py`, `tools_overlay.py`. E.g. `"⚠ "`, `"⚠  "`, `"⚠   "`. Visually noisy; reads as if priority varies.

### Fix

Define module-level glyph constants in `services/feedback.py`:

```python
# Glyph prefixes (use these to keep spacing consistent across flashes).
GLYPH_WARN: str = "⚠ "       # warning
GLYPH_ERROR: str = "✗ "      # error
GLYPH_OK: str = "✓ "         # success
GLYPH_INFO: str = "ℹ "       # info
GLYPH_NEW: str = "✨ "        # new session / fresh
GLYPH_UNDO: str = "↩ "       # undo / rollback
GLYPH_STOP: str = "⏹ "       # stop
GLYPH_SCHEDULE: str = "📅 "  # schedule
```

Single space after glyph. Migrate `services/commands.py` to use these constants (highest concentration of inconsistency); leave other modules until follow-up.

### Tests (1)

- `test_fh_l2_commands_uses_glyph_constants` — AST-walk `services/commands.py`; assert no string literal passed as first arg to `_flash_hint` starts with `"⚠ "` or similar raw glyphs (must come from `GLYPH_*` constants).

---

## FH-L3 — `key=` dedup feature underused

### Problem

`feedback.flash(key=...)` enables key-based replacement (same-key incoming preempts current). Used at exactly two sites: `_completion.py:121` (`key="tool-discovery"`) and `_header.py:587` (`key="copy"`).

`watchers.py:167,180` (compact_warn 95% / 99%) should be keyed: a 95% flash followed by 99% should *replace* the 95%, not stack as a separate motion event.

### Fix

In `watchers.py`:

```python
# line 167
self.app.feedback.flash(
    "hint-bar",
    f"Context {int(_warn * 100)}% full — /compact available",
    duration=DUR_LONG,
    priority=WARN,
    key="compact-warn",
)

# line 180
self.app.feedback.flash(
    "hint-bar",
    f"Context {int(_crit * 100)}% full — /compact or clear conversation",
    duration=DUR_LONG,
    priority=ERROR,
    key="compact-warn",
)
```

Same `key="compact-warn"` at both sites means 99% replaces 95% in place.

### Tests (2)

- `test_fh_l3_compact_warn_uses_key` — emit 95% flash then 99% flash; assert second `feedback.flash` call passes `key="compact-warn"`.
- `test_fh_l3_compact_99_replaces_95` — emit 95%, capture FlashHandle; emit 99%; assert original is preempted (on_expire fires with `PREEMPTED`).

---

## FH-L4 — `tone=` field used inconsistently

### Problem

`tone=` is set by tool-block sites (`_header.py`, `_actions.py`, `_completion.py`) but never by `commands.py` / `watchers.py` / `tools_overlay.py`. No documented contract — is `tone` a tool-header-only feature, or is it underused on `hint-bar`?

### Fix

Document the contract in `services/feedback.py` module docstring (Public surface section):

```
tone field
----------
Per-channel adapter interpretation. Currently used by tool-header channel
to colour-shift the chip background (success/error/warning). Hint-bar
adapter ignores tone. Other channels: see ChannelAdapter.apply().

When adding a new channel that supports tone, document the supported tone
values in the adapter docstring.
```

No code change beyond the docstring. Establishes that `commands.py` not passing `tone=` is correct, not a bug.

### Tests (1)

- `test_fh_l4_tone_doc_present` — read `services/feedback.py`; assert `"tone field"` appears in module docstring.

---

## Implementation order

1. **FH-H3 (constants)** first — `DUR_PERSISTENT` and other duration constants are dependencies for FH-H1, FH-H2, FH-L1, FH-L3.
2. **FH-L2 (glyph constants)** — depended on by FH-M2 (auto-classification regex / startswith uses raw glyphs from constants).
3. **FH-H2 (priority constants in watchers)** — uses constants only; no other deps.
4. **FH-H1 (bare swallow)** — independent; do early to clear the rule violation.
5. **FH-M1 (stale comment)** — independent.
6. **FH-M2 (`_flash_hint` priority param)** — uses FH-L2 glyph constants for auto-classification.
7. **FH-M3 (narrow except)** — independent mechanical edit.
8. **FH-M4 (history swallows)** — independent.
9. **FH-L1 (commands.py duration migration)** — uses FH-H3 constants.
10. **FH-L3 (compact-warn key)** — uses FH-H2 priorities + FH-H3 durations.
11. **FH-L4 (tone docstring)** — independent; do last.
12. **FH-M5 (Protocol)** — deferred; out of scope.

---

## Test file layout

```python
# tests/tui/test_flash_callsites.py

class TestFhH1ToolDiscoveryFlashLogs: ...    # 2 tests
class TestFhH2WatchersPriorityConstants: ... # 4 tests
class TestFhH3DurPersistentSentinel: ...     # 3 tests
class TestFhM1CodeBlocksStaleComment: ...    # 1 test
class TestFhM2FlashHintPriority: ...         # 5 tests
class TestFhM3NarrowExceptions: ...          # 2 tests
class TestFhM4HistoryNarrowSwallows: ...     # 1 test
class TestFhL1CommandsDurationConstants: ... # 2 tests
class TestFhL2GlyphConstants: ...            # 1 test
class TestFhL3CompactWarnKey: ...            # 2 tests
class TestFhL4ToneDocstring: ...             # 1 test
# Total: 24 tests (4 below estimate; FH-M5 documentation-only)
```

Mocking strategy:
- `FeedbackService` mocked via `MagicMock(spec=FeedbackService)`; assert call args.
- AST-walk tests use `ast.parse` + node visitor (pattern from prior EH/FH meta-tests in `feedback_ast_sweep_kwarg_tests.md` memory entry).
- Priority/preemption tests use the real `FeedbackService` with a fake `Scheduler` (pattern from prior `test_feedback_service.py`).

---

## Out of scope / deferred

- **FH-M5** — `_flash_hint` Protocol declaration (touches App class hierarchy; needs separate spec).
- **FH-L1 (other modules)** — `tools_overlay.py`, `app.py`, `input/widget.py` duration migration; defer to a follow-up sweep.
- **FH-L2 (other modules)** — non-`commands.py` glyph migration; defer.
- All edits inside `services/feedback.py` body — this spec only adds module-level constants and docstring text; the FB audit closed the service-internal logic.
