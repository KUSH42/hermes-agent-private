# Env Truthy Parsing Unification (SPEC-ENV-TRUTHY)

**Status:** IMPLEMENTED (2026-05-13)
**Date:** 2026-05-13
**Branch base:** `feat/textual-migration`
**Addresses:** ENV-H1
**Priority:** P2
**Test files:** new `tests/tui/test_env_truthy_unified.py`, extend `tests/tui/test_invariants.py`
**Estimated tests:** 6

---

## Summary

TAUD-11 unified env-truthy parsing through `_env.is_truthy_env` to fix the `"false" → True` bug. Adoption stopped at 3 sites: `_tte_cache.py`, `_banner_geo_cache.py`, `_banner_data_cache.py`. ~8 remaining sites in `hermes_cli/tui/` use ad-hoc `os.environ.get("X") == "1"` or `in ("1", "true", "yes")` forms with inconsistent vocabularies.

Concrete current bug: `HERMES_DUP_TRACE=true` silently fails because `response_flow.py:860` only accepts `== "1"`.

This spec sweeps all boolean flag sites onto `_env.is_truthy_env` and adds an AST gate that fails on any new legacy pattern.

---

## ENV-1 — Sweep all sites onto `_env.is_truthy_env`

### Sites (verified by grep against HEAD on 2026-05-13)

All 7 migration targets are in `hermes_cli/tui/`. Line numbers as of HEAD.

| File | Approx line | Var name | Current pattern |
|---|---|---|---|
| `response_flow.py` | 860 | `HERMES_DUP_TRACE` | `== "1"` |
| `app.py` | 904 | `HERMES_REDUCED_MOTION` | `.lower() in ("1", "true", "yes")` |
| `app.py` | 546 | `HERMES_REDUCED_MOTION` | `bool(environ.get(...))` — inconsistent second read of same var |
| `app.py` | 930 | `HERMES_YOLO_MODE` | `== "1"` |
| `constants.py` | 19 | `HERMES_NO_UNICODE`, `HERMES_ACCESSIBLE` | `.strip().lower() in ("1", "true", "yes")` |
| `tool_panel/_keystroke_log.py` | 42 | `HERMES_CI` | `== "1"` |
| `tool_panel/_keystroke_log.py` | 44 | `HERMES_KEYSTROKE_LOG` | `== "1"` |
| `_app_utils.py` | 45 | `NO_ANIMATIONS`, `REDUCE_MOTION` | `.strip().lower() in ("1", "true", "yes")` |

**Excluded sites (3-state probes — not boolean flags):**

- `osc8.py`: `if override == "1": return True; if override == "0": return False` — intentional `1`=force-on / `0`=force-off / missing=auto-detect. Do not migrate.
- `osc_progress.py`: same 3-state pattern for `HERMES_OSC_PROGRESS`. Do not migrate.
- `widgets/utils.py` (`HERMES_TYPEWRITER`): same 3-state pattern (`1`=on / `0`=off / missing=read config). Do not migrate.

### Fix

#### Import

`is_truthy_env` is already at `hermes_cli/tui/_env.py`. Each affected file adds:
```python
from hermes_cli.tui._env import is_truthy_env
```
For `app.py`, the three `os` imports are **inside method bodies** (`import os as _os` / `import os as _os2`). Add the `is_truthy_env` import alongside the existing lazy `import os as _os` at each site, or add a single top-level import — the latter is preferred since `_env` has no heavy dependencies.

#### response_flow.py (~line 860)
```python
# Before:
self._DUP_TRACE_ENABLED = os.environ.get("HERMES_DUP_TRACE") == "1"
# After:
self._DUP_TRACE_ENABLED = is_truthy_env("HERMES_DUP_TRACE")
```

#### app.py — two HERMES_REDUCED_MOTION reads

Both reads of `HERMES_REDUCED_MOTION` must be unified to `is_truthy_env` so they agree.

```python
# Before (line ~546, inside on_mount):
self._reduced_motion: bool = bool(_os.environ.get("HERMES_REDUCED_MOTION"))
# After:
self._reduced_motion: bool = is_truthy_env("HERMES_REDUCED_MOTION")
```

```python
# Before (line ~904, inside _apply_startup_env):
if _os.environ.get("HERMES_REDUCED_MOTION", "").lower() in ("1", "true", "yes"):
# After:
if is_truthy_env("HERMES_REDUCED_MOTION"):
```

#### app.py — HERMES_YOLO_MODE (~line 930)
```python
# Before:
self.yolo_mode = _os2.environ.get("HERMES_YOLO_MODE") == "1"
# After:
self.yolo_mode = is_truthy_env("HERMES_YOLO_MODE")
```

#### constants.py (~line 19)
```python
# Before:
for key in ("HERMES_NO_UNICODE", "HERMES_ACCESSIBLE"):
    if _os.environ.get(key, "").strip().lower() in ("1", "true", "yes"):
        return True
# After:
for key in ("HERMES_NO_UNICODE", "HERMES_ACCESSIBLE"):
    if is_truthy_env(key):
        return True
```
`_os` is `import os as _os` in this file; add `from hermes_cli.tui._env import is_truthy_env` alongside it.

#### tool_panel/_keystroke_log.py (~lines 42–44)
```python
# Before:
if os.environ.get("HERMES_CI") == "1":
    return False
if os.environ.get("HERMES_KEYSTROKE_LOG") == "1":
    return True
# After:
if is_truthy_env("HERMES_CI"):
    return False
if is_truthy_env("HERMES_KEYSTROKE_LOG"):
    return True
```

#### _app_utils.py (~line 45)
```python
# Before:
for key in ("NO_ANIMATIONS", "REDUCE_MOTION"):
    val = _os_mod.environ.get(key, "").strip().lower()
    if val in ("1", "true", "yes"):
        return False
# After:
for key in ("NO_ANIMATIONS", "REDUCE_MOTION"):
    if is_truthy_env(key):
        return False
```
`_os_mod` is `import os as _os_mod` in this file; add `from hermes_cli.tui._env import is_truthy_env` alongside it.

### Implementation order

No dependencies between sites. Any order is correct.

### Tests (3)

All three tests live in `class TestEnvTruthyUnified(unittest.TestCase)` in `test_env_truthy_unified.py`.

- `TestEnvTruthyUnified::test_dup_trace_accepts_true` — patch `os.environ["HERMES_DUP_TRACE"] = "true"` via `unittest.mock.patch.dict`; import `is_truthy_env` from `hermes_cli.tui._env`; assert `is_truthy_env("HERMES_DUP_TRACE") is True`. Verifies the concrete bug in the summary is fixed.
- `TestEnvTruthyUnified::test_yolo_mode_accepts_yes` — patch `HERMES_YOLO_MODE=yes`; assert `is_truthy_env("HERMES_YOLO_MODE") is True`.
- `TestEnvTruthyUnified::test_keystroke_log_rejects_false` — patch `HERMES_KEYSTROKE_LOG=false`, `HERMES_CI` absent; import `_is_enabled` from `hermes_cli.tui.tool_panel._keystroke_log`; assert `_is_enabled() is False`.

---

## ENV-2 — AST gate against legacy patterns

### Problem

Future regressions are silent without a gate.

### Fix

Add to `tests/tui/test_invariants.py`:

```python
import re
from pathlib import Path

class TestILENV1NoLegacyTruthy(unittest.TestCase):
    """ILENV-1: env-truthy parsing must use _env.is_truthy_env, not == '1' or in ('1','true','yes')."""

    # Matches: os.environ.get("X") == "1"  /  os.getenv("X") == "1"
    _LEGACY_EQ1_RE = re.compile(
        r"os\.(?:environ\.get|getenv)\([^)]+\)\s*==\s*['\"]1['\"]"
    )
    # Matches single-expression form: .strip().lower() in ("1",  or  .lower() in ("1",
    # Note: does NOT match the split-line form (val = ...; if val in ()), which is
    # already excluded from migration as a pre-existing _app_utils.py pattern.
    _LEGACY_IN_RE = re.compile(
        r'\.(?:strip\(\)\.)?lower\(\)\s+in\s+\(["\']1["\']'
    )
    # project_root / rel must point to a real file for each entry
    _EXEMPT_FILES = {
        # _env.py defines the canonical parser
        "hermes_cli/tui/_env.py",
        # osc8/osc_progress/utils use intentional 3-state probes (1/0/missing), not boolean flags
        "hermes_cli/tui/osc8.py",
        "hermes_cli/tui/osc_progress.py",
        "hermes_cli/tui/widgets/utils.py",
        # Test files that intentionally construct legacy patterns
        "tests/tui/test_env_truthy_unified.py",
    }

    # project root: test file is at tests/tui/test_invariants.py → parents[2] = project root
    _PROJECT_ROOT = Path(__file__).resolve().parents[2]

    def test_no_legacy_truthy_in_tui(self):
        scan_root = self._PROJECT_ROOT / "hermes_cli" / "tui"
        offenders = []
        for path in scan_root.rglob("*.py"):
            rel = path.relative_to(self._PROJECT_ROOT).as_posix()
            if rel in self._EXEMPT_FILES:
                continue
            text = path.read_text()
            for pattern in (self._LEGACY_EQ1_RE, self._LEGACY_IN_RE):
                for m in pattern.finditer(text):
                    line = text.count("\n", 0, m.start()) + 1
                    offenders.append(f"{rel}:{line}: {m.group()}")
        if offenders:
            self.fail("Legacy env-truthy patterns found:\n  " + "\n  ".join(offenders))

    def test_exempt_files_exist(self):
        """Exempt list must not contain phantom paths (catches renamed files)."""
        for rel in self._EXEMPT_FILES:
            path = self._PROJECT_ROOT / rel
            if not path.exists():
                self.fail(f"Exempt file does not exist: {rel}")
```

### Tests (2)
- `TestILENV1NoLegacyTruthy::test_no_legacy_truthy_in_tui` — passes on a clean tree after ENV-1 migration; fails when a new `== "1"` or `in ("1", "true", "yes")` pattern is introduced in a non-exempt TUI file.
- `TestILENV1NoLegacyTruthy::test_exempt_files_exist` — asserts every path in `_EXEMPT_FILES` exists on disk; fails if an exempt file is renamed or deleted without updating the list.

---

## Success criteria

1. Every boolean flag from the site table works with `1`, `true`, `yes`, `on` (case-insensitive).
2. Both `app.py` reads of `HERMES_REDUCED_MOTION` return the same value for any input.
3. ILENV-1 gate (`test_no_legacy_truthy_in_tui`) passes on a clean tree after ENV-1; fails when a new legacy pattern is introduced in a non-exempt file.
4. `test_exempt_files_exist` passes; each entry in `_EXEMPT_FILES` maps to a real file.
5. Manual: `HERMES_DUP_TRACE=true python -m hermes_cli` produces dup-trace logs (previously `"true"` was silently ignored).

## Known gate limitations

- `_LEGACY_IN_RE` matches only the single-expression form (`.lower() in ("1",`). It does not catch the split-line form (`val = ...; if val in (...)`). The only current split-line instance is `_app_utils.py:45`, which ENV-1 migrates. Future split-line regressions would require code review to catch; no AST gate covers them.

## Rejected alternatives

- **Pydantic env settings.** Too heavy for boolean flags.
- **Replace flags with config file.** Out of scope; many flags are dev-only.
- **Migrate osc8/osc_progress/HERMES_TYPEWRITER.** These are 3-state probes (`1`=force-on, `0`=force-off, missing=auto-detect); `is_truthy_env` is not the right abstraction.
