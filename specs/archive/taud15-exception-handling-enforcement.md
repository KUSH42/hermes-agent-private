# TAUD-15 — Exception-Handling Rule Enforcement Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-16, WID-11, SKIN-9, CORE-5, CORE-10, ANIM-5, ILEX-2
**Test file:** `tests/tui/test_exception_handling_invariant.py`
**Estimated tests:** 14

---

## Summary

CLAUDE.md mandates: every `except` block must (a) re-raise, (b) log with `exc_info=True`, or (c) carry an `il-ex-1-exempt:` comment with explicit "why swallow" justification. Audit found bare untagged swallows in `services/commands.py` (19 sites), `pane_manager.py` (3 sites), `services/theme.py` (7 `logger.debug` calls at DEBUG severity where WARNING is required), and one narrowing gap in `tte_runner.py`. Additionally `streaming_microcopy.py` has two redundant `_stall_text` calls and a missing fallback warning.

This spec adds the missing logs/tags, corrects severity, and lands an AST invariant gate (ILEX-2) that lints the rule across the TUI surface.

**Pre-audit findings (no spec work required):**
- CORE-6 (`_set_view_state` re-entrancy): already implemented — `services/tools.py` logs `logger.warning` and returns on re-entry. No change needed.
- CORE-8 (`feedback.py` FB-L1 ordering): already implemented — re-entry guard at `feedback.py:370` precedes settled-suppression check. No change needed.
- ANIM-7 (`sdf_morph.py` font-load): `sdf_morph.py:37` already carries `il-ex-1-exempt: swallow` for OSError; `sdf_morph.py:100` already logs `logger.warning(..., exc_info=True)`. Compliant.

---

## COMP-16 — `services/commands.py` 19 untagged bare swallows

### Problem

19 `except Exception:` blocks at lines `:268,327,342,376,410,423,445,470,528,551,569,583,617,640,659,696,730,735,748` have no log call and no `il-ex-1-exempt` tag. They silently swallow exceptions with no trace, violating the project exception rule.

```python
# current — representative example at line 268
except Exception:
    pass
```

### Fix

Categorisation rule (apply per site after reading surrounding context):

| Context of except block | Required fix |
|---|---|
| Best-effort DOM lookup (`query_one`, registry get, attribute probe) | `# il-ex-1-exempt: best-effort lookup; failure → silent skip` + `_log.debug(..., exc_info=True)` |
| User-visible command dispatch (action execution, command routing) | `_log.warning(..., exc_info=True)` — no exempt tag |
| Worker body top-level (`@work` / thread) | `_log.exception(...)` + re-raise or explicit recovery |

All 19 sites must end up satisfying at least one arm of the rule: re-raise, `exc_info=True` log, or tagged exempt.

User-visible sites (requiring WARNING): any except wrapping the outermost `try` in a command handler function (lines `:268,376,696,735,748` are candidates; implementer must confirm by reading each call site). All others default to best-effort DEBUG category unless context clearly shows user-visible state mutation.

### Tests (2)

- `test_commands_py_clean` — run `_satisfies_rule` AST scan over `services/commands.py`; assert zero violations.
- `test_commands_py_user_visible_sites_warn` — regex-scan `services/commands.py` for the 5 candidate WARNING sites; assert each handler body contains `_log.warning` (not `_log.debug`) with `exc_info=True`.

---

## WID-11 — `pane_manager.py:293,338,353` three bare swallows

### Problem

Three `except Exception:` blocks at lines `:293,338,353` have no log call and no exempt tag.

```python
# current — line 293
except Exception:
    pass
```

### Fix

Same categorisation rule as COMP-16: best-effort layout/widget queries get `il-ex-1-exempt` + `_log.debug(..., exc_info=True)`; any site that leaves pane state inconsistent gets `_log.warning(..., exc_info=True)`.

### Tests (1)

- `test_pane_manager_clean` — AST scan over `pane_manager.py`; assert zero violations.

---

## SKIN-9 — `services/theme.py` seven DEBUG → WARNING severity bumps

### Problem

`_do_refresh_runtime_skin_consumers` logs theme-subsystem refresh failures at DEBUG (lines `88,95,100,106,113,119,125`). Theme refresh failures leave the UI partially un-styled — a user-visible inconsistency. DEBUG is insufficient; these are already correctly tagged with `exc_info=True` but at the wrong level.

```python
# current — representative example at line 88
except Exception:
    logger.debug("Completion list theme refresh failed", exc_info=True)
```

### Fix

Change `logger.debug(` → `logger.warning(` at all seven sites. No other change.

```python
# fixed
except Exception:
    logger.warning("Completion list theme refresh failed", exc_info=True)
```

### Tests (1)

- `test_theme_refresh_warnings_promoted` — parse `services/theme.py` source; assert all seven `_do_refresh_runtime_skin_consumers` except-handler bodies use `logger.warning` (not `logger.debug`) with `exc_info=True`.

---

## CORE-5 — `streaming_microcopy.py:230,234` redundant `_stall_text` walrus calls

### Problem

`_stall_text(stall_level, colors)` is called and stored in `stall` at line 154. Two walrus expressions at lines 230 and 234 call it again unnecessarily:

```python
# line 230
if (st := _stall_text(stall_level, colors)) is not None:
# line 234
if (st := _stall_text(stall_level, colors)) is not None:
```

This is included in this batch because it was found during the same exception-handling audit pass and removing redundant calls reduces surface for future exception-swallow regressions in the same function.

### Fix

Replace both walrus calls with the already-computed `stall`. Confirmed: `stall` is assigned at line 154 and `result` is the `Text` accumulator at lines 230 and 234 — both are in scope throughout `microcopy_line`'s single function body.

```python
# fixed — use pre-computed stall at both sites (lines 230 and 234)
if stall is not None:
    result.append_text(stall)
```

### Tests (1)

- `test_stall_text_not_called_redundantly` — mock `_stall_text`; call `microcopy_line` for a branch that reaches line 230 or 234; assert `_stall_text` call count is 1 (not 3).

---

## CORE-10 — `streaming_microcopy.py` missing fallback warning for unknown category

### Problem

The final `return Text()` branch at the end of `microcopy_line` (after the `ToolCategory.UNKNOWN` check) is reached silently when `cat` is an unrecognised value. No log is emitted, so unknown categories are invisible.

```python
# current — end of microcopy_line
    return Text()
```

### Fix

```python
# fixed
    _log.warning(
        "microcopy_line: unhandled category %r for tool %r",
        cat,
        spec.name,
    )
    return Text()
```

Ensure `_log = logging.getLogger(__name__)` is present at module level (verify; add if missing).

### Tests (1)

- `test_microcopy_fallback_warns_on_unknown_category` — pass a mocked `spec` with `category` set to a sentinel value not in `ToolCategory`; call `microcopy_line`; assert `_log.warning` was called with the sentinel value and `spec.name`.

---

## ANIM-5 — `tte_runner.py:172` overly broad except hides coercion error

### Problem

`int(params.get("_frame_rate", 0))` at line 170 can raise `ValueError` or `TypeError` if a skin config supplies a non-integer `_frame_rate`. This is caught by the broad `except Exception:` at line 172 and logged only at DEBUG, making misconfigured skin YAML invisible.

```python
# current (lines 152–172)
try:
    ...
    _tc_fr = int(params.get("_frame_rate", 0)) if params else 0
    tc.frame_rate = max(0, _tc_fr)
except Exception:
    _log.debug("tte_runner: skin/gradient apply failed", exc_info=True)
```

### Fix

Split the try block so that `_frame_rate` coercion is performed before the outer try, and the coercion except is narrowed:

```python
# fixed — validate _frame_rate before the skin-apply try
if params:
    try:
        _tc_fr = int(params.get("_frame_rate", 0))
    except (TypeError, ValueError):
        _log.warning(
            "tte_runner: invalid _frame_rate %r in params; defaulting to 0",
            params.get("_frame_rate"),
            exc_info=True,
        )
        _tc_fr = 0
else:
    _tc_fr = 0

try:
    ...
    tc.frame_rate = max(0, _tc_fr)
except Exception:
    _log.debug("tte_runner: skin/gradient apply failed", exc_info=True)
```

### Tests (2)

- `test_tte_runner_frame_rate_invalid_string_warns` — call the frame-rate coercion path with `params={"_frame_rate": "bad"}`; assert `_log.warning` called.
- `test_tte_runner_frame_rate_valid_int_passes` — call with `params={"_frame_rate": 30}`; assert no warning, `tc.frame_rate == 30`.

---

## Invariant gate ILEX-2

### Problem

There is no automated gate preventing future bare swallows from re-appearing in TUI source. The existing ILEX-1 gate in `test_invariants.py` checks for `il-ex-1-exempt` tags on a curated list; ILEX-2 is a complementary full-surface AST scan that enforces the three-arm rule across all files under `hermes_cli/tui/`.

### Fix

Add to `tests/tui/test_invariants.py`:

```python
import ast
import re
from pathlib import Path

TUI_ROOT = Path(__file__).parent.parent.parent / "hermes_cli" / "tui"
TUI_AUDIT_PATHS = sorted(
    p for p in TUI_ROOT.rglob("*.py") if "test" not in p.parts
)
EXEMPT_TAG = re.compile(r"il-ex-1-exempt\b")
# Match both _log.xxx(...) and logger.xxx(...) — some modules use `logger = logging.getLogger()`
# while others use `_log = logging.getLogger()`. Both are valid per project convention
# (services/theme.py defines both: `logger = ...; _log = logger`).
EXC_INFO_LOG = re.compile(r"(?:_log|logger)\.(exception|warning|error|debug|info)\s*\(")


def _satisfies_rule(handler: ast.ExceptHandler, src_lines: list[str]) -> bool:
    """Return True if handler satisfies the exception-handling rule:
    (a) contains a Raise node, OR
    (b) contains a log call with exc_info=True (matches _log.xxx or logger.xxx), OR
    (c) the source slice for the handler body contains 'il-ex-1-exempt'.
    """
    body_src = "\n".join(src_lines[handler.lineno - 1 : handler.end_lineno])
    if EXEMPT_TAG.search(body_src):
        return True
    for node in ast.walk(ast.Module(body=handler.body, type_ignores=[])):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            call_src = ast.unparse(node)
            if "exc_info=True" in call_src and EXC_INFO_LOG.search(call_src):
                return True
            # _log.exception() / logger.exception() imply exc_info automatically
            if isinstance(node.func, ast.Attribute) and node.func.attr == "exception":
                return True
    return False


def test_ilex_2_no_untagged_swallows():
    """Every except block in TUI source must re-raise, log with exc_info, or carry il-ex-1-exempt."""
    violations = []
    for path in TUI_AUDIT_PATHS:
        src = path.read_text()
        src_lines = src.splitlines()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if not _satisfies_rule(node, src_lines):
                    violations.append(f"{path}:{node.lineno}")
    assert not violations, "untagged exception swallows:\n" + "\n".join(violations)
```

### Tests (6)

- `test_ilex_2_no_untagged_swallows` — the gate test itself; scans all `hermes_cli/tui/` source; asserts zero violations. This test is expected to fail until all surface fixes (COMP-16, WID-11, ANIM-5) land.
- `test_ilex_2_catches_bare_swallow` — parse synthetic snippet `"try:\n    pass\nexcept Exception:\n    pass"`; assert `_satisfies_rule` returns False.
- `test_ilex_2_accepts_reraise` — parse `"try:\n    pass\nexcept Exception:\n    raise"`; assert `_satisfies_rule` returns True.
- `test_ilex_2_accepts_log_exception` — parse `"try:\n    pass\nexcept Exception:\n    _log.exception('x')"`; assert True.
- `test_ilex_2_accepts_log_with_exc_info` — parse `"try:\n    pass\nexcept Exception:\n    _log.debug('x', exc_info=True)"`; assert True.
- `test_ilex_2_accepts_exempt_tag` — parse snippet whose except body contains `# il-ex-1-exempt: reason`; assert True.

---

## Implementation order

1. **COMP-16, WID-11** — mechanical tag + log additions across `services/commands.py` and `pane_manager.py`; largest line-count, no logic change.
2. **SKIN-9** — one-word severity bump at seven sites in `services/theme.py`.
3. **CORE-5, CORE-10** — small, isolated changes in `streaming_microcopy.py`.
4. **ANIM-5** — `tte_runner.py` try-block split; verify no regression in existing anim tests.
5. **ILEX-2 gate** — lands LAST; only after all surface fixes are in so the gate passes green on first run.

---

## Test file layout

```python
# tests/tui/test_exception_handling_invariant.py

class TestCOMP16CommandsPyClean:      # 2 tests
class TestWID11PaneManagerClean:      # 1 test
class TestSKIN9ThemeWarnings:         # 1 test
class TestCORE5StallTextDedup:        # 1 test
class TestCORE10MicrocopyFallback:    # 1 test
class TestANIM5FrameRateCoerce:       # 2 tests
class TestILEX2Gate:                  # 6 tests  (test_ilex_2_no_untagged_swallows + 5 unit tests for _satisfies_rule)
# Total: 14 tests
```

All tests use targeted mocks (`unittest.mock.patch`) and source-level AST scanning.
No full app runs required; no mounted DOM.
