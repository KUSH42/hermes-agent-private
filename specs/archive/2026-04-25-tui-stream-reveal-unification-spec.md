# TUI — Stream Reveal Unification Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-25
**Branch base:** `main`
**Addresses:** Streaming reveal subsystem consolidation (foundation for inline-fence + tool-body specs that follow)
**Test file:** `tests/tui/test_stream_reveal.py`
**Estimated tests:** 36

---

## Summary

Three independent typewriter / character-pacer subsystems exist in the TUI but
none are visible to users without manual YAML edits:

| Subsystem | Purpose | Current key | Default |
|---|---|---|---|
| `LiveLineWidget` typewriter | Assistant prose streaming reveal | `terminal.typewriter.{enabled,speed,burst_threshold,cursor}` | `enabled=False` |
| `CharacterPacer` (execute_code) | Code-arg streaming reveal | `display.execute_code_typewriter_cps` | `0` (off) |
| `CharacterPacer` (write_file) | File-content streaming reveal | `display.write_file_typewriter_cps` | `0` (off) |

This spec consolidates the three control surfaces into a single
`display.stream_reveal.*` block, adds a `/typewriter` slash command, brings
`LiveLineWidget` into reduced-motion compliance (only the two pacer sites
honor it today), and turns the unified subsystem on by default at 120cps —
gated behind a one-shot first-run telegraph (SR-8) so existing users see a
hint flash before defaults change. Legacy keys remain readable as fallback
for one release cycle and emit a one-shot deprecation log entry per key.
No new code paths are added — this is a wiring + defaults + UX-affordance
change. The two follow-up specs (inline-fenced code in assistant prose;
tool-body renderers) depend on this one.

**File reference convention.** Section headers and problem blocks both cite
the same line numbers; if drift occurs during implementation, update the
problem block (the canonical reference) and re-cite from the header.

---

## SR-1 — Unified `display.stream_reveal` config schema

### Problem

Three independent config namespaces govern the same animation:

`hermes_cli/tui/widgets/utils.py:230` (LiveLineWidget):
```python
def _typewriter_enabled() -> bool:
    ...
    return bool(read_raw_config().get("terminal", {}).get("typewriter", {}).get("enabled", False))
```

`hermes_cli/tui/execute_code_block.py:134`:
```python
cps = int(read_raw_config().get("display", {}).get("execute_code_typewriter_cps", 0))
```

`hermes_cli/tui/write_file_block.py:85`:
```python
"write_file_typewriter_cps", 0
```

Three places to edit, three keys to remember, two namespaces (`terminal.*`
vs `display.*`), zero discoverability, zero default visibility. Users do not
see typewriter reveal unless they hand-edit YAML.

### Fix

Introduce one config block, one accessor module, and one default. New
schema (added to docs and to the example config — implementation merely
*reads* this block, no schema validator required):

```yaml
display:
  stream_reveal:
    enabled: true              # master switch — overrides per-site cps when false
    cps: 120                   # chars-per-second; 0 disables reveal entirely (pass-through)
    respect_reduced_motion: true
    burst_threshold: 128       # >N chars in queue → flush immediately (LiveLineWidget only)
    cursor: true               # show typewriter cursor (LiveLineWidget only)
```

New module `hermes_cli/tui/stream_reveal_config.py`:

```python
"""Single-source-of-truth accessors for stream-reveal config.

Reads from ``display.stream_reveal.*`` with one-shot fallback to legacy keys
(``terminal.typewriter.*``, ``display.execute_code_typewriter_cps``,
``display.write_file_typewriter_cps``). Each legacy key emits a deprecation
log exactly once per process; distinct keys log independently.
"""
from __future__ import annotations

import logging
import os
from types import MappingProxyType
from typing import Final, Mapping

_log = logging.getLogger(__name__)

_DEFAULTS: Final[Mapping[str, object]] = MappingProxyType({
    "enabled": True,
    "cps": 120,
    "respect_reduced_motion": True,
    "burst_threshold": 128,
    "cursor": True,
})

# Per-key warning idempotence — distinct legacy keys each warn once.
_legacy_warned: set[str] = set()

_MISSING = object()


def _load_block() -> dict:
    """Return the ``display.stream_reveal`` mapping, or ``{}`` on absence.

    ``read_raw_config`` already returns ``{}`` on read failure, so the only
    failure modes here are ImportError (defensive — config module always
    importable in normal builds) and a non-dict value at the path. A
    non-dict value (e.g. user wrote ``stream_reveal: false`` at the wrong
    nesting level) is logged at WARNING so the user can see why their
    config was ignored.
    """
    try:
        from hermes_cli.config import read_raw_config
    except ImportError as exc:
        _log.debug("stream_reveal: config module unavailable: %s", exc)
        return {}
    raw = read_raw_config()
    blk = raw.get("display", {}).get("stream_reveal", _MISSING)
    if blk is _MISSING:
        return {}
    if not isinstance(blk, dict):
        _log.warning(
            "display.stream_reveal must be a mapping; got %s — using defaults. "
            "Did you mean display.stream_reveal.enabled: %r?",
            type(blk).__name__, blk,
        )
        return {}
    return dict(blk)


def _legacy_get(path: tuple[str, ...], default):
    """Walk *path* through the raw config; return *default* iff any segment
    is missing. Distinguishes "key absent" (returns default) from "key
    explicitly set to {}" (returns {}). Type errors at intermediate
    segments also return default.
    """
    try:
        from hermes_cli.config import read_raw_config
    except ImportError:
        return default
    cur = read_raw_config()
    for p in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(p, _MISSING)
        if cur is _MISSING:
            return default
    return cur


def _warn_legacy_once(which: str) -> None:
    if which in _legacy_warned:
        return
    _legacy_warned.add(which)
    _log.warning(
        "stream_reveal: legacy config key %s used; migrate to display.stream_reveal.* "
        "(this warning fires once per process per key).", which,
    )


def reveal_enabled() -> bool:
    """Master switch.

    ``HERMES_TYPEWRITER`` env override (``"1"``/``"0"``) wins for tests/dev,
    but only forces the *enabled* flag — `reveal_cps` still flows from
    config (or default).
    """
    env = os.environ.get("HERMES_TYPEWRITER")
    if env == "1":
        return True
    if env == "0":
        return False
    blk = _load_block()
    if "enabled" in blk:
        return bool(blk["enabled"])
    legacy = _legacy_get(("terminal", "typewriter", "enabled"), None)
    if legacy is not None:
        _warn_legacy_once("terminal.typewriter.enabled")
        return bool(legacy)
    return _DEFAULTS["enabled"]


def reveal_cps(*, site: str) -> int:
    """Chars-per-second for the named site.

    *site* is one of: ``"prose"`` (LiveLineWidget), ``"execute_code"``,
    ``"write_file"``. The unified block always wins. Per-site legacy keys
    are honored only when the unified ``cps`` is absent.
    """
    blk = _load_block()
    if "cps" in blk:
        try:
            return max(0, int(blk["cps"]))
        except (TypeError, ValueError):
            return int(_DEFAULTS["cps"])

    if site == "execute_code":
        legacy = _legacy_get(("display", "execute_code_typewriter_cps"), None)
        if legacy is not None:
            _warn_legacy_once("display.execute_code_typewriter_cps")
            try:
                return max(0, int(legacy))
            except (TypeError, ValueError):
                return int(_DEFAULTS["cps"])

    if site == "write_file":
        legacy = _legacy_get(("display", "write_file_typewriter_cps"), None)
        if legacy is not None:
            _warn_legacy_once("display.write_file_typewriter_cps")
            try:
                return max(0, int(legacy))
            except (TypeError, ValueError):
                return int(_DEFAULTS["cps"])

    if site == "prose":
        legacy_speed = _legacy_get(("terminal", "typewriter", "speed"), None)
        if legacy_speed is not None:
            _warn_legacy_once("terminal.typewriter.speed")
            try:
                return max(0, int(legacy_speed))
            except (TypeError, ValueError):
                return int(_DEFAULTS["cps"])

    return int(_DEFAULTS["cps"])


def respect_reduced_motion() -> bool:
    blk = _load_block()
    if "respect_reduced_motion" in blk:
        return bool(blk["respect_reduced_motion"])
    return bool(_DEFAULTS["respect_reduced_motion"])


def burst_threshold() -> int:
    blk = _load_block()
    if "burst_threshold" in blk:
        try:
            return max(1, int(blk["burst_threshold"]))
        except (TypeError, ValueError):
            return _DEFAULTS["burst_threshold"]
    legacy = _legacy_get(("terminal", "typewriter", "burst_threshold"), None)
    if legacy is not None:
        _warn_legacy_once("terminal.typewriter.burst_threshold")
        try:
            return max(1, int(legacy))
        except (TypeError, ValueError):
            return int(_DEFAULTS["burst_threshold"])
    return int(_DEFAULTS["burst_threshold"])


def cursor_enabled() -> bool:
    blk = _load_block()
    if "cursor" in blk:
        return bool(blk["cursor"])
    legacy = _legacy_get(("terminal", "typewriter", "cursor"), None)
    if legacy is not None:
        _warn_legacy_once("terminal.typewriter.cursor")
        return bool(legacy)
    return bool(_DEFAULTS["cursor"])


def reset_legacy_warning_for_tests() -> None:
    """Test helper — let unit tests assert the once-per-process guarantee."""
    _legacy_warned.clear()
```

Notes on resilience contract:

- `read_raw_config()` itself returns `{}` on read/parse failure, so callers
  here do not need broad `try/except` around it. The only narrow catches
  guard `ImportError` for the (unlikely) case that `hermes_cli.config`
  fails to import — see project rule on exception handling.
- Each `try/except` either logs at `debug` or returns a typed default;
  none silently swallow.

### Behavior table

| `display.stream_reveal.enabled` | `display.stream_reveal.cps` | Legacy keys present | `HERMES_TYPEWRITER` | Result |
|---|---|---|---|---|
| `true` | `120` | n/a | unset | Reveal at 120cps everywhere |
| `false` | `120` | n/a | unset | Pass-through (cps treated as 0 at every site) |
| absent | absent | `terminal.typewriter.enabled=true`, `terminal.typewriter.speed=60` | unset | Prose 60cps; exec/write at default 120cps; one-shot deprecation log per key |
| absent | absent | `display.execute_code_typewriter_cps=200` only | unset | exec_code 200cps; prose+write at default 120cps; deprecation log |
| `true` | `0` | n/a | unset | Pass-through (explicit cps=0 wins over enabled) |
| absent | absent | none | `1` | Forced enabled; cps falls through to default 120cps |
| `false` | `80` | n/a | `1` | Forced enabled; cps=80 from config (env wins on enabled only) |
| `true` | `120` | n/a | `0` | Forced disabled regardless of config |

`HERMES_TYPEWRITER` only forces the *enabled* axis. `cps` always reads from
config / legacy / default. There is no `HERMES_TYPEWRITER_CPS` env var in
this spec.

### Tests (9)

- `test_defaults_returned_when_no_config` — empty config → `enabled=True, cps=120, respect_reduced_motion=True, burst_threshold=128, cursor=True`
- `test_load_block_warns_on_non_dict` — config has `display.stream_reveal: false` (wrong nesting level) → `_load_block()` returns `{}` and `_log.warning` fires once mentioning the type and the suggested key
- `test_explicit_block_wins_over_legacy` — both `display.stream_reveal.cps=80` and `terminal.typewriter.speed=60` set → returns 80 for site=prose, no deprecation log
- `test_env_override_typewriter_zero` — `HERMES_TYPEWRITER=0` → `reveal_enabled()` returns False regardless of config
- `test_env_override_typewriter_one_keeps_config_cps` — `HERMES_TYPEWRITER=1`, `display.stream_reveal.cps=80` → `reveal_enabled()=True`, `reveal_cps(site="prose")=80` (env does NOT clobber cps)
- `test_env_one_overrides_disabled_config` — `HERMES_TYPEWRITER=1`, `display.stream_reveal.enabled=false` → `reveal_enabled()=True`
- `test_burst_threshold_legacy_fallback_and_clamp` — only `terminal.typewriter.burst_threshold=0` set → returns 1 (clamped to ≥1), one warning logged
- `test_cursor_default_and_legacy_fallback` — empty config → cursor_enabled()=True; only `terminal.typewriter.cursor=false` set → False, warning logged
- `test_reveal_cps_clamps_negative_and_non_int` — `display.stream_reveal.cps=-50` → 0; `cps="abc"` → 120 (default)

---

## SR-2 — Migrate `LiveLineWidget` to unified accessors

### Problem

`hermes_cli/tui/widgets/renderers.py:336-341` (cps cached in `on_mount`,
not `__init__` — see L3 in commentary):
```python
self._tw_enabled: bool = _w._typewriter_enabled()
self._tw_delay: float = _w._typewriter_delay_s()
self._tw_burst: int = _w._typewriter_burst_threshold()
self._tw_cursor: bool = _w._typewriter_cursor_enabled()
```

These four helpers in `widgets/utils.py:230-277` each call `read_raw_config()`
independently and read from `terminal.typewriter.*`. They do NOT respect
reduced-motion (only the two `CharacterPacer` sites do — see SR-5).

### Fix

In `hermes_cli/tui/widgets/renderers.py`, replace the four imports with a
single set of imports into `stream_reveal_config`:

```python
# OLD
from hermes_cli.tui.widgets import (
    ...,
    _typewriter_burst_threshold,
    _typewriter_cursor_enabled,
    _typewriter_delay_s,
    _typewriter_enabled,
)

# NEW
from hermes_cli.tui.stream_reveal_config import (
    burst_threshold as _sr_burst_threshold,
    cursor_enabled as _sr_cursor_enabled,
    reveal_cps as _sr_reveal_cps,
    reveal_enabled as _sr_reveal_enabled,
    respect_reduced_motion as _sr_respect_rm,
)
```

In `LiveLineWidget.on_mount()` at `hermes_cli/tui/widgets/renderers.py:337`
(verified: this is where the four `_tw_*` assignments currently live;
**not** `__init__` — moving them would change first-paint behavior),
replace the four assignments with:

```python
self._tw_enabled = _sr_reveal_enabled()
cps = _sr_reveal_cps(site="prose")
# SR-5 reduced-motion gate (see SR-5).
if cps > 0 and _sr_respect_rm():
    try:
        css_vars = self.app.get_css_variables()
        if css_vars.get("reduced-motion", "0") not in ("0", "", None):
            cps = 0
    except (AttributeError, RuntimeError) as exc:
        # NoActiveAppError (RuntimeError subclass in Textual) or
        # AttributeError when self.app is unavailable in unit tests.
        # Reduced-motion treated as off; default cps applies.
        _log.debug(
            "LiveLineWidget reduced-motion probe failed: %s", exc, exc_info=True,
        )
if cps == 0:
    self._tw_enabled = False
self._tw_delay = (1.0 / cps) if cps > 0 else 0.0
self._tw_burst = _sr_burst_threshold()
self._tw_cursor = _sr_cursor_enabled()
```

The reduced-motion gate is folded directly into this block (SR-5 expansion
below documents the rationale and tests). The widget's `_log` already exists
or must be added at module top: `import logging; _log = logging.getLogger(__name__)`.

The four legacy helpers (`_typewriter_enabled` etc.) in `widgets/utils.py`
remain in place as thin shims that delegate to `stream_reveal_config` —
removed in a follow-up after one release cycle. This preserves any
external callers (test fixtures pin them via `monkeypatch`).

```python
# widgets/utils.py — replace bodies but keep names
def _typewriter_enabled() -> bool:
    from hermes_cli.tui.stream_reveal_config import reveal_enabled
    return reveal_enabled()

def _typewriter_delay_s() -> float:
    from hermes_cli.tui.stream_reveal_config import reveal_cps
    cps = reveal_cps(site="prose")
    return (1.0 / cps) if cps > 0 else 0.0

def _typewriter_burst_threshold() -> int:
    from hermes_cli.tui.stream_reveal_config import burst_threshold
    return burst_threshold()

def _typewriter_cursor_enabled() -> bool:
    from hermes_cli.tui.stream_reveal_config import cursor_enabled
    return cursor_enabled()
```

### Tests (3)

- `test_live_line_reads_unified_block` — set `display.stream_reveal.cps=200` →
  new `LiveLineWidget` reports `_tw_delay == 1/200`
- `test_live_line_cps_zero_disables` — `display.stream_reveal.cps=0` →
  `_tw_enabled is False` even when `enabled=True`
- `test_legacy_helpers_still_work` — calling `_typewriter_enabled()` on the
  shim module returns same value as `reveal_enabled()`; verifies external
  monkeypatch entry points unchanged

---

## SR-3 — Migrate `execute_code_block` `CharacterPacer` to unified accessors

### Problem

`hermes_cli/tui/execute_code_block.py:131-150`:
```python
cps = 0
try:
    from hermes_cli.config import read_raw_config
    cps = int(read_raw_config().get("display", {}).get("execute_code_typewriter_cps", 0))
except Exception:
    pass

# Reduced-motion check
try:
    css_vars = self.app.get_css_variables()
    if css_vars.get("reduced-motion", "0") not in ("0", "", None):
        cps = 0
except Exception:
    pass

self._pacer = CharacterPacer(cps=cps, on_reveal=self.append_code_chars, app=self.app)
```

Two problems:

1. Reads from the legacy per-site key directly, bypassing the unified block.
2. Default of `0` means users with no config see no effect.

A third subtle change introduced by SR-1 — pre-spec code unconditionally
honored reduced-motion; SR-3 honors it only when `respect_reduced_motion=true`.
That is intentional (parity with prose, single accessibility opt-out
surface) but is a behavior change for users who set
`display.execute_code_typewriter_cps` and depend on the implicit
reduced-motion clamp. Documented explicitly in this spec; not buried in
the diff. The default value of `respect_reduced_motion` is `true`, so
users who never touch the new flag get identical accessibility behavior.

### Fix

Replace with:

```python
from hermes_cli.tui.stream_reveal_config import (
    reveal_enabled as _sr_reveal_enabled,
    reveal_cps as _sr_reveal_cps,
    respect_reduced_motion as _sr_respect_rm,
)

cps = _sr_reveal_cps(site="execute_code") if _sr_reveal_enabled() else 0

if cps > 0 and _sr_respect_rm():
    try:
        css_vars = self.app.get_css_variables()
        if css_vars.get("reduced-motion", "0") not in ("0", "", None):
            cps = 0
    except (AttributeError, RuntimeError) as exc:
        # NoActiveAppError (RuntimeError subclass) or app not yet attached
        # in unit tests.
        _log.debug(
            "execute_code reduced-motion probe failed: %s", exc, exc_info=True,
        )

self._pacer = CharacterPacer(cps=cps, on_reveal=self.append_code_chars, app=self.app)
```

`_log` must already exist in this module (project rule) — add the
`logging.getLogger(__name__)` line at module top if absent.

`CharacterPacer(cps=0)` semantics: per existing implementation in
`hermes_cli/tui/character_pacer.py`, `cps=0` is the documented "pass-through"
mode (full burst on each call, no animation). SR-1's "cps=0 wins over
enabled" row in the behavior table relies on this contract. A test below
asserts the contract end-to-end.

### Tests (3)

- `test_execute_code_uses_unified_cps` — `display.stream_reveal.cps=80,
  enabled=true` → pacer instantiated with `cps=80`
- `test_execute_code_reduced_motion_overrides` — `enabled=true, cps=120`,
  `app.get_css_variables()["reduced-motion"] == "1"` → pacer instantiated
  with `cps=0`
- `test_execute_code_cps_zero_passthrough_contract` — pacer constructed
  with `cps=0` reveals all queued chars immediately on the next tick (no
  delay loop). Pins the pass-through contract that SR-1's behavior table
  depends on.

---

## SR-4 — Migrate `write_file_block` `CharacterPacer` to unified accessors

### Problem

`hermes_cli/tui/write_file_block.py:78-90` (lines 82–86 hold the actual
`cps = 0` initialization and int-cast read) mirrors SR-3 — same shape, same
issue, different key (`display.write_file_typewriter_cps`).

### Fix

Same substitution as SR-3 with `site="write_file"`. The reduced-motion gate
lives identically in this file; rewrite to use `_sr_respect_rm()` and the
narrow `_log.debug(..., exc)` exception pattern.

### Tests (2)

- `test_write_file_uses_unified_cps` — set `display.stream_reveal.cps=200`
  → pacer cps == 200
- `test_write_file_legacy_per_site_key_still_honored` — only
  `display.write_file_typewriter_cps=80` set, no unified block → pacer cps
  == 80, deprecation log fired exactly once

---

## SR-5 — `LiveLineWidget` honors reduced-motion

### Problem

The two `CharacterPacer` sites read `app.get_css_variables()["reduced-motion"]`
and clamp `cps` to 0 when set. `LiveLineWidget` never checks. A user with
the `reduced-motion` CSS variable active therefore still sees prose
typewriter — silently violating the reduced-motion contract that the rest
of the TUI honors (see `project_audit3_quick_wins` I3 for the
reduced-motion CSS var pipeline).

Note that two reduced-motion probe styles exist in the codebase today:
`app.get_css_variables()["reduced-motion"]` (used by both pacer sites) and
`app.has_class("reduced-motion")` (used by `completion_list.py`). This spec
adopts the *CSS variable* style for parity with the existing pacer sites,
keeping the three reveal sites uniform. Migration of the `has_class` callers
is out of scope.

### Fix

Already folded into the SR-2 block above. The behavior:

- `respect_reduced_motion=true` + CSS `reduced-motion="1"` → cps clamped
  to 0, `_tw_enabled=False`.
- `respect_reduced_motion=false` → user explicitly opted out of compliance,
  CSS var ignored.

Behavior change vs pre-spec: pre-spec pacer sites had no opt-out; users
could not bypass the reduced-motion clamp. This spec adds an opt-out
(`respect_reduced_motion=false`) that affects all three sites. Default is
`true`, so accessibility behavior is preserved by default.

### Behavior table

| `respect_reduced_motion` | CSS `reduced-motion` | Result |
|---|---|---|
| true | `"1"` | Pass-through (cps=0, typewriter disabled) |
| true | `"0"` or absent | Typewriter at configured cps |
| false | `"1"` | Typewriter at configured cps (user opted out of compliance) |
| false | `"0"` | Typewriter at configured cps |

### Tests (4)

- `test_live_line_reduced_motion_disables_typewriter` —
  `respect_reduced_motion=true`, CSS var `reduced-motion="1"` →
  `_tw_enabled is False`
- `test_live_line_reduced_motion_opt_out` —
  `respect_reduced_motion=false`, CSS var `reduced-motion="1"` →
  `_tw_enabled is True` (user explicitly opted out)
- `test_live_line_reduced_motion_absent` —
  `respect_reduced_motion=true`, CSS var absent (lookup returns `"0"`) →
  `_tw_enabled is True` (no clamp)
- `test_live_line_reduced_motion_app_unavailable` — `self.app` raises
  `NoActiveAppError` (RuntimeError subclass) during the probe →
  `_tw_enabled is True`, `_log.debug` fires once with `exc_info=True`

---

## SR-6 — `/typewriter` slash command

### Problem

No discoverable on/off/speed control. Users must edit YAML and restart.

### Fix

Add `CommandDef` to `hermes_cli/commands.py:108` (next to the `/anim` entry):

```python
CommandDef(
    "typewriter",
    "Toggle / configure streaming reveal speed (assistant prose, code, file writes)",
    "Configuration",
    tui_only=True,    # writes to YAML; only meaningful in interactive TUI
    args_hint="[on|off|<cps>]",
    subcommands=("on", "off"),
),
```

`tui_only=True` alone is sufficient: per the existing dataclass contract,
`tui_only` already excludes the gateway / non-TUI dispatch. Setting both
`cli_only=True` and `tui_only=True` (as `/workspace` does) is redundant
and we do not mirror it. Reasoning: `/typewriter` only changes
TUI-rendered animation; running it from a non-TUI gateway would write
config the gateway never reads.

Add `/typewriter` to `KNOWN_SLASH_COMMANDS` in `_app_constants.py` so the
input autocomplete surfaces it.

Dispatch in `services/commands.py:handle_tui_command` (insert immediately
before the `if stripped.startswith("/anim"):` branch — locate by anchor,
not line number, since dispatch order is otherwise unstable):

```python
if stripped.startswith("/typewriter"):
    self.handle_typewriter_command(stripped)
    return True
```

Implementation:

```python
def handle_typewriter_command(self, stripped: str) -> None:
    """Handle /typewriter [on|off|<cps>] subcommand.

    With no args: prints current state in the hint bar.
    on:           sets enabled=True; cps untouched on disk
    off:          sets enabled=False
    <int 0-1000>: sets enabled=(cps>0), cps=<int>

    Persistence affects future widgets only — already-mounted prose / code /
    file widgets keep their cached cps. The flash message says "(next message)"
    to telegraph this.
    """
    app = self.app
    rest = stripped[len("/typewriter"):].strip()

    from hermes_cli.tui.stream_reveal_config import (
        reveal_enabled, reveal_cps,
    )

    if not rest:
        en = reveal_enabled()
        cps_prose = reveal_cps(site="prose")
        cps_exec = reveal_cps(site="execute_code")
        cps_write = reveal_cps(site="write_file")
        if not en or (cps_prose == 0 and cps_exec == 0 and cps_write == 0):
            state = "off"
        elif cps_prose == cps_exec == cps_write:
            state = f"on @ {cps_prose}cps"
        else:
            # Divergent — happens when only legacy per-site keys are set.
            state = f"on (prose={cps_prose}, exec={cps_exec}, write={cps_write}cps)"
        app._flash_hint(f"Typewriter: {state} — /typewriter on|off|<cps>", 3.0)
        return

    arg = rest.split()[0].lower()

    if arg == "on":
        if self._persist_stream_reveal({"enabled": True}):
            app._flash_hint("Typewriter: on (next message)", 1.8)
        return

    if arg == "off":
        if self._persist_stream_reveal({"enabled": False}):
            app._flash_hint("Typewriter: off (next message)", 1.8)
        return

    try:
        cps_val = int(arg)
    except ValueError:
        app._flash_hint("Usage: /typewriter on|off|<cps 0-1000>", 2.0)
        return

    if not (0 <= cps_val <= 1000):
        app._flash_hint("CPS must be 0–1000", 2.0)
        return

    if self._persist_stream_reveal({"enabled": cps_val > 0, "cps": cps_val}):
        if cps_val == 0:
            app._flash_hint("Typewriter: off (cps=0, next message)", 1.8)
        else:
            app._flash_hint(f"Typewriter: on @ {cps_val}cps (next message)", 1.8)


def _persist_stream_reveal(self, partial: dict) -> bool:
    """Merge *partial* into display.stream_reveal in YAML config.

    Returns True iff the write completed. False on managed-mode block,
    missing config path, or write failure (a hint is flashed in those
    cases so callers can omit a success flash).

    Note: ``read_raw_config`` returns a fresh dict each call (yaml.safe_load
    parses on every invocation), so mutating ``cfg`` in-place is safe.
    Switching to a cached read would break this assumption.

    KNOWN CONSEQUENCE — YAML round-trip strips comments and reformats the
    file. ``save_config`` uses ``atomic_yaml_write`` which dumps a fresh
    YAML stream; user comments, blank lines, and key ordering are lost.
    This is not a regression introduced by this spec — ``/anim``,
    ``/title``, and other persisting slash commands already do this, and
    the project accepts the precedent. Surface it in the SR-6 behavior
    table below so users running ``/typewriter on`` against a hand-edited
    config understand the trade-off.
    """
    import logging
    log = logging.getLogger(__name__)
    try:
        from hermes_cli.config import (
            read_raw_config, save_config, get_config_path, is_managed,
        )
        if is_managed():
            self.app._flash_hint("Cannot persist — managed install", 2.5)
            return False
        config_path = get_config_path()
        if not config_path.exists():
            log.warning("Config path missing: %s", config_path)
            self.app._flash_hint("Config file missing — cannot persist", 2.5)
            return False
        cfg = read_raw_config()
        existing = cfg.setdefault("display", {}).setdefault("stream_reveal", {})
        existing.update(partial)
        save_config(cfg)
        return True
    except Exception as exc:
        log.warning(
            "Failed to persist stream_reveal config: %s", exc, exc_info=True,
        )
        self.app._flash_hint("Failed to persist — see log", 2.5)
        return False
```

### Behavior table

| Input | Persisted change | Hint flashed |
|---|---|---|
| `/typewriter` | none | `Typewriter: on @ 120cps — /typewriter on\|off\|<cps>` |
| `/typewriter on` | `enabled: true` | `Typewriter: on (next message)` |
| `/typewriter off` | `enabled: false` | `Typewriter: off (next message)` |
| `/typewriter 80` | `enabled: true, cps: 80` | `Typewriter: on @ 80cps (next message)` |
| `/typewriter 0` | `enabled: false, cps: 0` | `Typewriter: off (cps=0, next message)` |
| `/typewriter 9999` | none | `CPS must be 0–1000` |
| `/typewriter foo` | none | `Usage: /typewriter on\|off\|<cps 0-1000>` |
| `/typewriter on` (managed install) | none | `Cannot persist — managed install` |
| `/typewriter on` (write raises) | none | `Failed to persist — see log` |
| Any persisting variant against a hand-edited YAML | `display.stream_reveal.*` set | (success hint) — comments and blank lines are lost; precedent matches `/anim`, `/title` |

### Tests (7)

- `test_typewriter_command_no_args_shows_state` — registry returns enabled
  + 120cps → `_flash_hint` called with text containing `"on @ 120cps"`
- `test_typewriter_command_on_persists` — `/typewriter on` → YAML
  `display.stream_reveal.enabled` set to `true`, `_flash_hint` called with
  `"Typewriter: on (next message)"`
- `test_typewriter_command_cps_persists` — `/typewriter 80` → YAML
  `display.stream_reveal.cps == 80, enabled == True`
- `test_typewriter_command_invalid_argument` — `/typewriter foo` → no
  config write; `_flash_hint` called with `"Usage:"`
- `test_typewriter_command_out_of_range` — `/typewriter 9999` → no
  config write; `_flash_hint` called with `"CPS must be 0–1000"`
- `test_typewriter_command_preserves_unrelated_keys` — YAML pre-state has
  `display.layout: "v2"` and `terminal.theme: "dark"`; `/typewriter on` →
  both unrelated keys still present after the write
- `test_typewriter_command_managed_install_blocks_write` — `is_managed()`
  returns True → no `save_config` call; `_flash_hint` called with
  `"Cannot persist — managed install"`


---

## SR-7 — One-shot per-key deprecation log

### Problem

Three legacy keys (`terminal.typewriter.enabled`, `…speed`,
`…burst_threshold`, `…cursor`, plus `display.execute_code_typewriter_cps`,
`display.write_file_typewriter_cps`) all need to log exactly once per
process per key — not once total — so users with multiple legacy keys see
all the migration paths in one log scrape.

### Fix

The `_legacy_warned: set[str]` state in SR-1 already implements per-key
idempotence. SR-7 contains no separate code change beyond what SR-1
defines; this section is a contract restatement and the documentation
piece below.

Document the behavior change in two places (per project rule on skill
and memory hygiene in `.claude/CLAUDE.md`):

1. `~/.claude/skills/tui-development/SKILL.md` changelog — dated entry
   describing the new schema, accessor module, slash command, and
   first-run telegraph.
2. `~/.claude/projects/-home-xush--hermes-hermes-agent/memory/feedback_stream_reveal_defaults_change.md`
   — feedback memory describing the defaults flip + opt-out paths so
   future sessions don't re-litigate it.

Suggested wording for the SKILL.md changelog line:

> **Stream reveal defaults changed** — assistant prose, code-arg streaming,
> and write_file streaming now use a unified
> `display.stream_reveal.{enabled,cps}` config block, on by default at
> 120cps. Set `display.stream_reveal.enabled: false` (or run
> `/typewriter off`) to restore previous behavior. Legacy keys
> (`terminal.typewriter.*`, `display.{execute_code,write_file}_typewriter_cps`)
> are still read for one release cycle and emit a one-shot log warning.

### Tests (3)

- `test_legacy_warning_fires_once_per_key` — read `terminal.typewriter.speed`
  twice → `_log.warning` called exactly once for that key
- `test_legacy_warning_distinct_keys` — read both
  `terminal.typewriter.speed` and `display.execute_code_typewriter_cps`
  → two separate warnings logged
- `test_no_warning_when_unified_block_present` — both unified block AND
  legacy keys present → unified wins, no warning logged

---

## SR-8 — First-run telegraph for default-on behavior change

### Problem

This spec turns three previously-opt-in animations on by default. Users
who upgrade and have *no* `terminal.typewriter.*` /
`display.{execute_code,write_file}_typewriter_cps` keys in their config
get the new behavior with zero warning. That is a UX regression even
though the animation itself is benign — silent surprise breaks trust.

### Fix

Add a one-shot first-run telegraph. Implementation in
`stream_reveal_config.py` and one wiring call from app startup:

```python
# stream_reveal_config.py  — appended

def first_run_state() -> str:
    """Return one of:

    * ``"acknowledged"`` — telegraph already shown (marker present), or
      a unified block exists with the user-managed marker absent (a
      previous version's writes left ``enabled``/``cps``; treat as
      acknowledged for compatibility)
    * ``"legacy"``  — at least one legacy key is present, no unified block
    * ``"first_run"`` — no unified block and no legacy keys (defaults-on
      will apply silently if we don't telegraph)
    """
    blk = _load_block()
    if blk.get("_first_run_telegraphed") is True:
        return "acknowledged"
    if blk:
        # Some other code already wrote unified keys; assume acknowledged.
        return "acknowledged"
    legacy_paths = (
        ("terminal", "typewriter", "enabled"),
        ("terminal", "typewriter", "speed"),
        ("terminal", "typewriter", "burst_threshold"),
        ("terminal", "typewriter", "cursor"),
        ("display", "execute_code_typewriter_cps"),
        ("display", "write_file_typewriter_cps"),
    )
    for path in legacy_paths:
        if _legacy_get(path, None) is not None:
            return "legacy"
    return "first_run"
```

The marker key `_first_run_telegraphed` lives inside the
`display.stream_reveal` block. It is **not** a user-visible setting
(prefix underscore signals "internal bookkeeping"); accessor functions
read only `enabled`, `cps`, `respect_reduced_motion`, `burst_threshold`,
`cursor` and ignore unknown keys, so the marker has no functional effect.
Crucially, persisting the marker does **not** flip the user's `enabled`
or `cps` to explicit values — defaults still flow from `_DEFAULTS`. If
the user later runs `/typewriter off`, the on-disk shape becomes
`{_first_run_telegraphed: true, enabled: false}` and behavior matches
intent.

#### Wiring location

Wire from `HermesApp.on_mount` after splash dismissal. Verified during
spec review: there is no pre-existing `_on_first_mount` hook in
`services/commands.py`; the splash overlay's `on_unmount` handler is
the natural callback. Concrete steps:

1. Add an instance attribute `self._stream_reveal_telegraphed: bool = False`
   to `HermesApp.__init__`.
2. After the splash dismissal callback completes, call
   `self.commands.maybe_telegraph_stream_reveal_first_run()` exactly once,
   guarded by the instance flag.

```python
# HermesApp post-splash hook (anchored, not line-numbered)
def _after_splash_dismissed(self) -> None:
    # ...existing post-splash work...
    if not self._stream_reveal_telegraphed:
        self._stream_reveal_telegraphed = True
        self.commands.maybe_telegraph_stream_reveal_first_run()
```

```python
# services/commands.py
def maybe_telegraph_stream_reveal_first_run(self) -> None:
    """One-shot hint after upgrade. Idempotent across calls.

    Persists only an internal marker key; user-facing settings
    (`enabled`, `cps`) remain unwritten so defaults continue to flow
    from `_DEFAULTS`. The user's YAML is therefore untouched in any
    user-visible way.
    """
    from hermes_cli.tui.stream_reveal_config import first_run_state
    if first_run_state() != "first_run":
        return
    persisted = self._persist_stream_reveal({"_first_run_telegraphed": True})
    msg = "Typewriter on by default at 120cps — /typewriter off to disable"
    self.app._flash_hint(msg, 4.0)
    if not persisted:
        # Managed install: telegraph fires on every start until packagers
        # bake the marker into the pinned config. Logged once per process
        # so the surface event is observable.
        import logging
        logging.getLogger(__name__).info(
            "stream_reveal first-run telegraph shown but config not persisted (managed install)",
        )
```

The `HermesApp._stream_reveal_telegraphed` instance flag handles the
within-process race (e.g. splash dismissal firing twice in a single
session); the on-disk marker handles the across-process race (next
launch should not telegraph again).

### Tests (5)

- `test_first_run_state_acknowledged_marker` — config has
  `display.stream_reveal._first_run_telegraphed=true` and nothing else
  → `first_run_state() == "acknowledged"`; `reveal_enabled()` returns
  the default (True) — marker key does not affect user-facing accessors
- `test_marker_coexists_with_user_setting` — config has
  `display.stream_reveal: {_first_run_telegraphed: true, enabled: false}`
  (the post-`/typewriter off` shape after telegraph) →
  `first_run_state() == "acknowledged"`, `reveal_enabled() is False`,
  `reveal_cps(site="prose") == 120` (default cps still flows; no
  `cps` key was written)
- `test_first_run_state_legacy` — only `terminal.typewriter.speed=60`
  → `"legacy"`
- `test_first_run_state_blank` — empty config → `"first_run"`
- `test_telegraph_fires_once_across_two_mounts` — call
  `maybe_telegraph_stream_reveal_first_run()` twice in a row;
  `_flash_hint` called exactly once on the first call; second call
  returns early because the marker is now persisted

---

## Implementation order

1. **SR-1** — new module `stream_reveal_config.py` first; nothing else
   compiles without it. Includes the `set[str]`-based per-key warning
   state and `first_run_state()`.
2. **SR-2** — wire `LiveLineWidget`. Confirm legacy shim helpers in
   `widgets/utils.py` still work (`tests/tui/test_typewriter.py`
   exercises them).
3. **SR-3** + **SR-4** — pacer site migrations. Independent; can land
   in parallel commits.
4. **SR-5** — folded into SR-2 fix block; no separate step beyond
   adding the `respect_reduced_motion=False` opt-out test.
5. **SR-6** — slash command. Update `KNOWN_SLASH_COMMANDS` and
   `COMMAND_REGISTRY`; both feed autocomplete and help.
6. **SR-7** — documentation entry only (the code change is in SR-1).
7. **SR-8** — first-run telegraph; wire after SR-6 because it depends
   on `_persist_stream_reveal`.

**Single-PR justification.** The project rule (`.claude/CLAUDE.md`)
splits specs that touch >2 independent subsystems or exceed ~35 tests.
This spec touches a single subsystem (the streaming-reveal subsystem)
even though it threads through three call sites. SR-2/SR-3/SR-4 are
mechanical migrations to the SR-1 accessor and revert atomically as one
unit; SR-6/SR-8 are the user-facing surface for the same defaults flip
and cannot ship without SR-1. Test count (36) is just above the
~35 guidance threshold but well within range. Ship as one PR; the alternative (splitting SR-6/SR-8 into
a follow-up) lands defaults-on without the discoverable opt-out
(`/typewriter off`) and without the first-run telegraph, which is
user-hostile. No partial-rollback phase is risky enough on its own to
justify a split.

---

## Test file layout

```python
# tests/tui/test_stream_reveal.py
# Module-level test functions, matching the convention in
# tests/tui/test_typewriter.py. Total: 36 tests.

# SR-1: 9 tests
def test_defaults_returned_when_no_config(): ...
def test_explicit_block_wins_over_legacy(): ...
def test_env_override_typewriter_zero(): ...
def test_env_override_typewriter_one_keeps_config_cps(): ...
def test_env_one_overrides_disabled_config(): ...
def test_burst_threshold_legacy_fallback_and_clamp(): ...
def test_cursor_default_and_legacy_fallback(): ...
def test_reveal_cps_clamps_negative_and_non_int(): ...
def test_load_block_warns_on_non_dict(): ...                  # MED-01

# SR-2: 3 tests
def test_live_line_reads_unified_block(): ...
def test_live_line_cps_zero_disables(): ...
def test_legacy_helpers_still_work(): ...

# SR-3: 3 tests
def test_execute_code_uses_unified_cps(): ...
def test_execute_code_reduced_motion_overrides(): ...
def test_execute_code_cps_zero_passthrough_contract(): ...

# SR-4: 2 tests
def test_write_file_uses_unified_cps(): ...
def test_write_file_legacy_per_site_key_still_honored(): ...

# SR-5: 4 tests
def test_live_line_reduced_motion_disables_typewriter(): ...
def test_live_line_reduced_motion_opt_out(): ...
def test_live_line_reduced_motion_absent(): ...
def test_live_line_reduced_motion_app_unavailable(): ...      # MED-02

# SR-6: 7 tests
def test_typewriter_command_no_args_shows_state(): ...
def test_typewriter_command_on_persists(): ...
def test_typewriter_command_cps_persists(): ...
def test_typewriter_command_invalid_argument(): ...
def test_typewriter_command_out_of_range(): ...
def test_typewriter_command_preserves_unrelated_keys(): ...
def test_typewriter_command_managed_install_blocks_write(): ...

# SR-7: 3 tests
def test_legacy_warning_fires_once_per_key(): ...
def test_legacy_warning_distinct_keys(): ...
def test_no_warning_when_unified_block_present(): ...

# SR-8: 5 tests
def test_first_run_state_acknowledged_marker(): ...
def test_marker_coexists_with_user_setting(): ...             # LOW-02
def test_first_run_state_legacy(): ...
def test_first_run_state_blank(): ...
def test_telegraph_fires_once_across_two_mounts(): ...        # HIGH-03
```

Hand count: 9+3+3+2+4+7+3+5 = **36**. Header value at the top of this
document matches.

All tests use `monkeypatch` over `read_raw_config` / `save_config` /
`is_managed` / `get_config_path` and `types.SimpleNamespace` for `app`
stand-ins — no full app run required. SR-2/SR-5 LiveLineWidget
construction tests use the existing `widgets/__init__.py` shim helpers
as the patching surface, matching the pattern in
`tests/tui/test_typewriter.py`.

Reset `_legacy_warned` between tests via
`stream_reveal_config.reset_legacy_warning_for_tests()` (autouse fixture
at the top of the test file).

---

## Out of scope (handled by follow-up specs)

- Inline fenced code in assistant prose buffer-and-pace pipeline → Spec 2
  (`tui-stream-reveal-inline-fences`).
- Tool result body renderers (CodeRenderer / JsonRenderer / DiffRenderer)
  pacer integration → Spec 3 (`tui-stream-reveal-tool-bodies`).
- Live reconfiguration of already-mounted widgets when `/typewriter` runs
  → deferred. The flash message telegraphs `"(next message)"` to set
  expectations; broadcasting `StreamRevealConfigChanged` to live widgets
  is a follow-up if user feedback demands it.
- Removal of legacy `_typewriter_*` helpers in `widgets/utils.py` → next
  release cycle, separate PR with its own deprecation cliff.
- Migration of `app.has_class("reduced-motion")` callers
  (`completion_list.py`) to the CSS-variable style → out of scope; this
  spec preserves the existing dual-style coexistence.
- Pre-existing `except Exception: pass` swallows in
  `hermes_cli/tui/character_pacer.py` (around lines 50-51, 63-64,
  78-80, 94-96 — timer.stop guards) → out of scope; this spec exercises
  the pacer's `cps=0` pass-through contract but does not refactor its
  exception handling. Track separately in a logging-sweep PR.

---

## Post-implementation checklist

Per project rule (`.claude/CLAUDE.md` skill and memory hygiene):

- Add a memory entry under `~/.claude/projects/.../memory/` for this
  spec; update `MEMORY.md` index pointer.
- Update `~/.claude/skills/tui-development/SKILL.md` changelog with:
  - new accessor module `hermes_cli/tui/stream_reveal_config.py`
  - new schema `display.stream_reveal.*`
  - `/typewriter` slash command
  - first-run telegraph pattern (`first_run_state()` + persistence-on-first-observation)
- Update `reference_textual_impl_gotchas.md` if any new gotcha surfaces
  during reduced-motion CSS variable probing in `LiveLineWidget`.
- Flip spec header from `DRAFT` → `IMPLEMENTED` once code + tests merge.
