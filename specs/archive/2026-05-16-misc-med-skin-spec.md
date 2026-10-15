# Skin / Theme — MED + LOW Remediation Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** `audit_2026-05-16_skin.md` M-1, M-2, M-3, M-4, M-5 + L-2, L-3, L-4, L-5, L-6.
   (Skin L-1 spinner alias and L-7 `_load_path` triple are claimed by `2026-05-16-skin-thread-safety-spec.md`; both IMPLEMENTED 2026-05-16.)
**Test file:** `tests/tui/test_skin_med_spec.py`
**Estimated tests:** ~12
**Dependency:** `2026-05-16-skin-thread-safety-spec.md` MUST be merged before this spec begins, since M-1/M-2 collapse onto the post-H-tier `_swap_source` / `_source_lock` surface. Verified IMPLEMENTED (commit 9be9edb5f).

---

## Summary

Closes the 10 remaining skin/theme audit items after the HIGH-tier
thread-safety pass landed. Five issues are residual lock-contract
hygiene (M-1, M-2, M-4, L-6), two are dead-symbol cleanups (M-5, L-5),
two are exception-narrowing (L-3, L-4), and one is the silent
DESIGN.md drift that `feedback_skin_design_md_overrides_tcss.md` was
filed to catch (M-3). All edits land in `theme_manager.py`,
`services/theme.py`, and the bundled DESIGN.md files; no concept-doc
edits.

---

## M-1 — `_apply_hot_reload_payload` reads `_source_path` outside `_source_lock`

### Problem

`theme_manager.py:916` reads `self._source_path` outside the lock:

```python
if self._source_path != path:
    return
```

The event-loop thread is currently the only writer, so today this is
benign, but the documented invariant is "lock guards atomicity of the
source triple". A future caller adding a non-event-loop write would
regress silently. Per skin audit: "the contract is 'lock guards
atomicity'".

### Fix

Read under `_source_lock`:

```python
with self._source_lock:
    current_source = self._source_path
if current_source != path:
    return
```

### Tests (1)

- `test_apply_hot_reload_payload_reads_source_path_under_lock` —
  `ast`-walk `_apply_hot_reload_payload`; assert every read of
  `self._source_path` is inside a `with self._source_lock:` block.
  Acceptance via AST attribute-reference scan.

---

## M-2 — `_watch_loop` reads `_source_path` outside `_source_lock`

### Problem

`theme_manager.py:880`:

```python
path = self._source_path
```

runs from the watcher thread; `_swap_source` writes from the event
loop under `_source_lock`. Reference assignment is GIL-atomic, but
once H-1/L-7 routes all fingerprint writes through `_swap_source`,
the watcher must read the source path under the same lock to avoid
picking up a stale path and then calling `_is_changed(path)` against
the new path's fingerprints.

### Fix

```python
with self._source_lock:
    path = self._source_path
if path is None:
    return
```

The early-return shape is unchanged. Lock is held only across the
single attribute read.

### Tests (1)

- `test_watch_loop_reads_source_path_under_lock` — `ast`-walk
  `_watch_loop`; assert the `self._source_path` read occurs inside a
  `with self._source_lock:` block.

---

## M-3 — Bundled DESIGN.md skins miss 14 component vars (silent drift)

### Problem

Per `feedback_skin_design_md_overrides_tcss.md`: tokens that live in
`COMPONENT_VAR_DEFAULTS` but receive no skin override silently
revert to the Python default (e.g. `#d8d8d8`, `#888888`). A scan of
`hermes_cli/skins/*/DESIGN.md` shows 14 keys missing from **every**
bundled skin:

- First-class tokens (must be palette-driven):
  `browse-subagent`, `fps-hud-fg`, `fps-hud-fg-dim`,
  `tooltip-bg`, `tooltip-border`, `tooltip-fg`, `yolo-fg`
- Deprecated tier-accent aliases (already in
  `_PYTHON_ONLY_COMPONENT_VARS`):
  `tool-tier-browse-accent`, `tool-tier-read-accent`,
  `tool-tier-search-accent`, `tool-tier-shell-accent`,
  `tool-tier-thinking-accent`, `tool-tier-tooling-accent`,
  `tool-tier-write-accent`

Without skin coverage the first-class tokens render at the Python
default in every bundled skin — invisible palette bug.

**Note:** the source audit (M-3) says "populate the 6 first-class tokens"
but the audit's own enumeration lists 7 keys. This spec treats 7 as
authoritative (`browse-subagent`, `fps-hud-fg`, `fps-hud-fg-dim`,
`tooltip-bg`, `tooltip-border`, `tooltip-fg`, `yolo-fg`). The audit's
"6" is a typo.

### Fix

Two-part:

1. **First-class tokens (7):** add entries for `browse-subagent`,
   `fps-hud-fg`, `fps-hud-fg-dim`, `tooltip-bg`, `tooltip-border`,
   `tooltip-fg`, `yolo-fg` to every bundled DESIGN.md under
   `hermes_cli/skins/*/DESIGN.md`. Per skin, choose values that match
   the existing palette character (do not pick generic greys).
   Reviewer should accept any value that (a) is a valid `#RRGGBB`
   hex and (b) is not identical to the Python default at
   `COMPONENT_VAR_DEFAULTS[<key>]`.
2. **Deprecated tier-accent aliases (7):** confirm membership in
   `_PYTHON_ONLY_COMPONENT_VARS` (`theme_manager.py`) and drop them
   from the missing-key check at the test layer; no DESIGN.md edits
   needed for these — being Python-only is the documented state.

### Behavior table

| Token category | Source | Fix |
|----------------|--------|-----|
| `browse-subagent`, `fps-hud-fg*`, `tooltip-*`, `yolo-fg` | First-class palette | Add `#RRGGBB` to every bundled DESIGN.md `component_vars:` |
| `tool-tier-{browse,read,search,shell,thinking,tooling,write}-accent` | `_PYTHON_ONLY_COMPONENT_VARS` | No edits; document by exclusion in test |

### Tests (3)

- `test_all_bundled_skins_define_first_class_tokens` — for every dir
  under `hermes_cli/skins/*/`, parse its DESIGN.md `component_vars:`
  block; assert the 7 first-class tokens above are present and each
  matches `^#[0-9a-fA-F]{6}$`.
- `test_python_only_aliases_remain_python_only` — assert the 7
  tier-accent aliases are in `_PYTHON_ONLY_COMPONENT_VARS` (regression
  guard against future re-additions to TCSS).
- `test_no_silent_palette_default_drift` — for every bundled skin, run
  the existing `_check_drift` helper and assert zero entries. Import as
  `from hermes_cli.tui.theme_manager import _check_drift`. Verifies
  `feedback_skin_design_md_overrides_tcss.md` failure mode no longer
  reproduces.

---

## M-4 — `_is_changed` docstring claims lock-free safety

### Problem

`theme_manager.py:828-830` docstring:

> Not thread-safe on its own — callers own synchronisation
> (only one caller path active at a time)

is false after H-1 lands: `_watch_loop` (line 884) and the event loop
both mutate `_source_mtime_ns` / `_source_digest`. Per audit H-1 fix
the writes now happen under the lock inside `_is_changed`, so the
docstring lies in either direction.

### Fix

Replace the docstring with a description that matches the H-1
implementation:

```python
def _is_changed(self, path: Path) -> bool:
    """Return True if `path`'s mtime/digest differ from the last seen.

    Writes `_source_mtime_ns` and `_source_digest` under `_source_lock`.
    Safe to call from `_watch_loop` (watcher thread) or the event loop
    concurrently; the lock serialises the read-modify-write of the
    fingerprint pair against `_swap_source` and `_load_path`.
    """
```

No behaviour change; doc-only edit (paired with the H-1 fingerprint
write that already lives under the lock).

### Tests (1)

- `test_is_changed_docstring_documents_lock` — assert
  `_is_changed.__doc__` contains the substring `"_source_lock"` and
  does not contain `"only one caller path active"`.

---

## M-5 — Seven defaults declared but never read

### Problem

Cross-walk of TCSS refs (`hermes.tcss`), `DEFAULT_CSS` refs, and
bare Python string searches shows these seven vars declared but no
consumer reads them via `$ref` or `css.get(...)`:

| Var | TCSS line | Python line |
|-----|-----------|-------------|
| `plan-now-fg` | 49 | 316 |
| `plan-pending-fg` | 51 | 321 |
| `reasoning-accent` | 68 | 388 |
| `running-indicator-hi-color` | 116 | 442 |
| `tool-tier-exec-accent` | 137 | 442 |
| `tool-tier-mcp-accent` | 163 | 480 |
| `tool-tier-query-accent` | 165 | 481 |

Note: `tool-tier-{exec,mcp,query}-accent` are the *canonical* tier
tokens per the TOK-1 comment at `theme_manager.py:442-446`. If the
canonical tokens are unused, the entire 4-tier scheme is dead-on-arrival.
Audit likely cause: the gutter-color lookup ended up using different
keys; TOK-1 was wired into the spec but never reached the renderer.

### Fix

Pick **(b) delete**, paired with a documentation entry. Reasoning:
no caller reads them; wiring them into renderers retroactively is a
behaviour change requiring its own design pass (out of scope for a
MED cleanup spec). Delete from:

1. `hermes_cli/tui/hermes.tcss` — remove the seven `$var:` declarations
   at the lines above.
2. `hermes_cli/tui/theme_manager.py` `COMPONENT_VAR_DEFAULTS` — remove
   the seven entries.
3. Any bundled `DESIGN.md` `component_vars:` entry for these keys
   (sweep `hermes_cli/skins/*/DESIGN.md`).

If a reviewer flags that re-wiring TOK-1 is preferred over deletion,
this spec MUST escalate to a follow-up design spec; the delete path
is the default because audit said "Don't leave them half-wired."

### Tests (2)

- `test_seven_dead_defaults_removed` — assert none of the seven keys
  appear in `COMPONENT_VAR_DEFAULTS`; assert none appear in
  `hermes.tcss` via plain-text grep; assert none appear in any
  bundled `DESIGN.md`.
- `test_no_caller_reads_dead_defaults` — `ast`-walk all `.py` under
  `hermes_cli/tui/`; assert zero references to the seven string
  literals outside this test file.

---

## L-2 — VarSpec used for only 5 thinking-* keys

### Problem

`theme_manager.py:387-416`: only 5 of ~105 component vars use
`VarSpec`. The generator (`build_skin_vars.py:_as_specs`) coerces
every str entry to `VarSpec(default=v, description="",
category="misc")` at hash time. The hash stamped into the generated
TCSS block has no meaningful category/description data for 100 of the
105 keys. Not a correctness bug, but `_compute_hash` is brittle: any
str→VarSpec edit shifts the hash even when `default` is unchanged.

### Fix

Pick **drop the hash**. Reasoning: the test suite uses `_check_drift`
(scan-based) for the real invariant; `_compute_hash` is a fingerprint
used nowhere load-bearing. Remove:

1. `_compute_hash` function and its **two** caller sites in `build_skin_vars.py`
   (confirmed: lines 450 and 468). Delete both call sites and the function
   definition at line 393.
2. The hash comment block from the generated TCSS block.
3. The 5 thinking-* `VarSpec` definitions — convert to plain string
   entries so `COMPONENT_VAR_DEFAULTS` is uniform.

Note: `VarSpec` is **defined** in `theme_manager.py` (line 107), not imported.
After step 3, the class definition itself can be removed ONLY IF no other caller
in the codebase uses it (grep `hermes_cli/tui/` for `VarSpec` before removing the
class definition). If `build_skin_vars.py` or tests import `VarSpec`, delete
those imports too but keep the class until no external consumers remain.

If a reviewer flags that `VarSpec` description text is reachable via
some doc-generation pipeline, abort this section and route to "convert
the full table to VarSpec" instead (one-time mechanical sweep).

### Tests (1)

- `test_var_spec_no_longer_used` — assert every value in `COMPONENT_VAR_DEFAULTS`
  is a `str` (not a `VarSpec` instance); assert `_compute_hash` does not exist
  in `build_skin_vars` module; assert the `_compute_hash` call sites at lines 450
  and 468 are absent (via ast-walk or source grep).

---

## L-3 — `_apply_override_dict` swallows exception class

### Problem

`services/theme.py:336-338`:

```python
except Exception:
    _log.warning("apply override failed", exc_info=True)
    return False
```

Per project rule "every except block must re-raise, log with
`exc_info=True`, or comment why swallow is correct" — the rule is
satisfied. But a `SkinValidationError` (user-input failure mode)
is swallowed identically to a programmer typo (bug mode). Caller
cannot distinguish.

### Fix

Split the exception path:

```python
except SkinValidationError as exc:
    _log.warning("apply override failed: skin validation: %s", exc)
    return False
except Exception:
    _log.exception("apply override failed: unexpected error")
    raise
```

`SkinValidationError` → user-input failure, swallow + warn + return
False (current behaviour). Anything else → log full traceback and
re-raise (fail loud per CLAUDE.md "Rule 12 — Fail loud").

### Tests (2)

- `test_apply_override_swallows_skin_validation_error` — patch
  `_apply_overrides` to raise `SkinValidationError("bad hex")`; call
  `_apply_override_dict`; assert returns `False`, warning logged, no
  exception propagated.
- `test_apply_override_reraises_unexpected` — patch `_apply_overrides`
  to raise `RuntimeError("bug")`; call `_apply_override_dict`; assert
  `RuntimeError` propagates and `_log.exception` was called.

---

## L-4 — Duplicate consumer-callback exception swallow walks

### Problem

`services/theme.py:88-91` (`refresh_skin_consumers`) and `:153-156`
(`_do_refresh_runtime_skin_consumers`) both walk `_skin_consumers`
with `except Exception: logger.warning(...)` per callback. A failing
consumer logs once per walk; `apply()` triggers both walks, so the
same failure is logged twice. Recurring failure → duplicate log noise.

### Fix

Deduplicate so the consumer walk happens once per `apply()`. The
inline comment at `services/theme.py:148` already says "registration
moved to animation module load; no re-register here" — extend the
intent: have `_do_refresh_runtime_skin_consumers` skip the consumer
walk entirely (its other side effects — animation refresh, runtime
state — stay), and let `apply()` always dispatch through
`refresh_skin_consumers()` exactly once.

Concretely:

1. Delete the `for cb in self._skin_consumers: ...` loop from
   `_do_refresh_runtime_skin_consumers` (lines 153-156).
2. Verify `apply()` calls `refresh_skin_consumers()` exactly once
   on the success path (it does today via the existing dispatch;
   confirm with a grep during implementation).
3. Update the comment at line 148 to read:
   "Consumer walk is owned by `refresh_skin_consumers`; this method
   only refreshes runtime/animation state."

### Tests (2)

- `test_apply_walks_consumers_once` — register a counter callback as
  a skin consumer; call `apply()`; assert callback fired exactly once.
- `test_refresh_runtime_skin_consumers_skips_consumer_walk` —
  `ast`-walk `_do_refresh_runtime_skin_consumers`; assert no `for`
  loop iterates `self._skin_consumers`.

---

## L-5 — `_NON_HEX_COMPONENT_VARS` and `_NON_HEX_TYPES` parallel structures

### Problem

`theme_manager.py:173-186` declares two structures that must stay in
sync:

```python
_NON_HEX_COMPONENT_VARS: frozenset[str] = frozenset({...})
_NON_HEX_TYPES: dict[str, type] = {...}
```

The validator (line 214) uses `_NON_HEX_TYPES.get(name, str)` — so
`str` is silently used when a key is in the frozenset but missing
from the dict. Currently consistent; one edit risks divergence.

### Fix

Make the dict the single source of truth:

```python
_NON_HEX_TYPES: dict[str, type] = {
    # ... existing entries
}
_NON_HEX_COMPONENT_VARS: frozenset[str] = frozenset(_NON_HEX_TYPES.keys())
```

### Tests (1)

- `test_non_hex_component_vars_derived_from_types` — assert
  `_NON_HEX_COMPONENT_VARS == frozenset(_NON_HEX_TYPES.keys())`;
  assert (via AST or source-text scan) that the frozenset is
  constructed from `_NON_HEX_TYPES.keys()` (regression guard).

---

## L-6 — `_apply_overrides` doesn't validate before mutating

### Problem

`theme_manager.py:966-977`: `_apply_override_dict` does a lightweight
`isinstance(..., dict)` check then delegates to
`tm._apply_overrides(overrides)`. No hex-validation. The comment at
line 313-317 cites this as intentional ("Full `validate_skin_payload()`
is skipped here — already run by `load()`"), but the
`tm._apply_overrides` path is reachable from
`services/theme.py:_apply_override_dict` (`apply_override`) directly
without going through `load()`. A caller injecting
`{"vars": {"primary": "not-a-color"}}` lands the bad value in
`_css_vars` un-validated.

### Fix

Run `validate_skin_payload` inside `_apply_override_dict` before
delegating to `tm._apply_overrides`:

```python
# services/theme.py — `theme_manager` is the existing module alias
# imported at top of file: `from hermes_cli.tui import theme_manager`
def _apply_override_dict(self, overrides: dict) -> bool:
    if not isinstance(overrides, dict):
        return False
    try:
        theme_manager.validate_skin_payload(
            {"vars": overrides.get("vars", {}),
             "component_vars": overrides.get("component_vars", {})},
            source="override",
            warn_missing=False,
        )
    except theme_manager.SkinValidationError as exc:
        _log.warning("skin override rejected: %s", exc)
        return False
    return theme_manager.apply_overrides(overrides)
```

(If the file uses `import hermes_cli.tui.theme_manager as tm` instead,
use `tm.validate_skin_payload(...)` etc. The exact alias is the one
already present at top of `services/theme.py`; do not introduce a new
alias.)

Pairs with L-3 — the new `except SkinValidationError` arm there
catches the same exception if `_apply_overrides` itself raises after
validation has somehow been bypassed (defence-in-depth).

### Tests (1)

- `test_apply_override_validates_before_mutating` — call
  `_apply_override_dict({"vars": {"primary": "not-a-color"}})`;
  assert returns `False`, warning logged, `_css_vars["primary"]`
  unchanged.

---

## Implementation order

1. **M-1, M-2, M-4** — lock-contract / docstring cleanup. Single-file
   edits in `theme_manager.py`. Land first.
2. **L-5** — single-source-of-truth refactor for `_NON_HEX_*`. Trivial.
3. **L-3, L-6** — exception narrowing + validation. Same file
   (`services/theme.py` and `theme_manager.py`); L-6's bug is partly
   masked by L-3's wider catch, so they ship together.
4. **L-4** — consumer-walk dedup. Independent.
5. **L-2** — VarSpec / `_compute_hash` removal. Touches
   `theme_manager.py` + `build_skin_vars.py`; smallest risk, but
   higher-blast-radius edit (changes the generated TCSS hash block).
6. **M-3** — DESIGN.md sweep. Last because it touches every bundled
   skin file; review-heavy palette decision.
7. **M-5** — dead-default deletion. Last because it depends on M-3's
   first-class-token sweep confirming nothing newly-needed.

---

## Test file layout

```python
# tests/tui/test_skin_med_spec.py

class TestM1ApplyHotReloadSourcePathLock: ...  # 1 test (M-1)
class TestM2WatchLoopSourcePathLock: ...       # 1 test (M-2)
class TestM3BundledDesignMdCoverage: ...       # 3 tests (M-3)
class TestM4IsChangedDocstring: ...            # 1 test (M-4)
class TestM5DeadDefaultsRemoved: ...           # 2 tests (M-5)
class TestL2VarSpecRetired: ...                # 1 test (L-2)
class TestL3ApplyOverrideExceptionSplit: ...   # 2 tests (L-3)
class TestL4ConsumerWalkDedup: ...             # 2 tests (L-4)
class TestL5NonHexComponentVarsSource: ...     # 1 test (L-5)
class TestL6ApplyOverrideValidates: ...        # 1 test (L-6)
# Total: 15 tests (within ~12-15 estimate)
```

All tests use `ThemeManager()` constructor directly or `_FakeApp` for
`services/theme.py`. No mounted DOM required.
