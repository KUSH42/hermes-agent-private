# Skin / Theme Subsystem Audit — 2026-05-16

Scope: `hermes_cli/tui/theme_manager.py`, `hermes_cli/tui/skin_loader.py`,
`hermes_cli/tui/build_skin_vars.py`, `hermes_cli/tui/hermes.tcss`,
`hermes_cli/tui/services/theme.py`, `docs/project_skin_palette_spec.md`.

Static scans: `_check_drift()` (clean — 0 entries); declaration vs
reference cross-walk; `scan_bundled_skins` vs `COMPONENT_VAR_DEFAULTS`;
manual reads of every lock site.

## HIGH

### H-1 — `_is_changed()` writer races `_source_lock` snapshot
- **File:** `hermes_cli/tui/theme_manager.py:832-841`
- **Problem:** The watcher thread calls `_is_changed()` which writes
  `self._source_mtime_ns` and `self._source_digest` **without** taking
  `self._source_lock`. Meanwhile `_swap_source()` (event-loop thread)
  writes all three fields under the lock. Result: a watcher tick can
  interleave between `_swap_source`'s three writes and the event-loop
  thread's subsequent `_source_mtime_ns = path.stat().st_mtime_ns` patch
  (`_load_path` line 1008), so the watcher persists fingerprints from
  the **old** path against the **new** path. Docstring claim "only one
  caller path active at a time" is false: `_watch_loop` runs concurrently
  with `apply_skin → _swap_source`.
- **Fix:** Hold `self._source_lock` around the three writes inside
  `_is_changed` (or move the assignment back through `_swap_source` once
  the load succeeds). Drop the misleading "callers own synchronisation"
  docstring.

### H-2 — `load()` rollback writes `_css_vars` and `_source_*` outside their locks
- **File:** `hermes_cli/tui/theme_manager.py:616-621, 626-631`
- **Problem:** On `SkinValidationError`/`OSError` (and the generic
  Exception arm), rollback does:
  ```
  self._css_vars = _snap_css
  with self._component_vars_lock: self._component_vars = _snap_comp
  self._source_path = _snap_source
  self._source_mtime_ns = _snap_mtime
  self._source_digest  = _snap_digest
  ```
  The `_css_vars` write and all three `_source_*` writes bypass both
  `_component_vars_lock` (per the S-1/S-9 invariant that **both**
  `_css_vars` and `_component_vars` are guarded by it, see line 525) and
  `_source_lock`. A concurrent `css_variables` property read or
  `_watch_loop` `_is_changed` call can observe `_css_vars` from an old
  snapshot paired with `_component_vars` from a new write.
- **Fix:** Wrap the `_css_vars`/`_component_vars` rollback in a single
  `with self._component_vars_lock` block and the three `_source_*`
  writes in `with self._source_lock` (or just call
  `self._swap_source(_snap_source, _snap_mtime, _snap_digest)`).

### H-3 — `load()` snapshot of `_css_vars` and `_source_*` taken without locks
- **File:** `hermes_cli/tui/theme_manager.py:574, 577-579`
- **Problem:** `_snap_css = dict(self._css_vars)` reads `_css_vars`
  without `_component_vars_lock`; `_snap_source / _snap_mtime /
  _snap_digest` read the source triple without `_source_lock`. If the
  watcher thread is mid-`_is_changed()` (already an H-1 race), the
  snapshot we'd rollback to is itself torn.
- **Fix:** Bracket the snapshot reads with the same two locks.

### H-4 — `load_dict()` / `load_skin()` / emergency fallback write `_css_vars` outside the lock
- **File:** `hermes_cli/tui/theme_manager.py:718, 764, 920` (plus 659,
  670 in `load_with_fallback`)
- **Problem:** Every full-dict replacement of `self._css_vars` is done
  bare; only the `_component_vars` write is locked. `css_variables`
  property (line 946-948) atomically copies *both* under the same lock,
  but bare writers can leave a window where readers see new
  `_component_vars` paired with stale `_css_vars` (and vice-versa). The
  S-1 docstring explicitly states the lock guards both.
- **Fix:** Write both fields under one `with self._component_vars_lock`
  block at every site. Audit: 718, 764, 920, 659, 670 (and the rollback
  paths called out in H-2).

## MED

### M-1 — `_apply_hot_reload_payload` reads `_source_path` without lock
- **File:** `hermes_cli/tui/theme_manager.py:916`
- **Problem:** `if self._source_path != path: return` reads
  `_source_path` outside `_source_lock`. The event-loop thread is the
  only writer, so today this is benign, but the contract is "lock
  guards atomicity", so a future caller adding a non-event-loop write
  would silently regress.
- **Fix:** Read under `_source_lock` (single-statement: `with self._source_lock: current = self._source_path`).

### M-2 — `_watch_loop` reads `_source_path` without lock
- **File:** `hermes_cli/tui/theme_manager.py:880`
- **Problem:** `path = self._source_path` runs from the watcher thread;
  `_swap_source` writes from the event-loop thread under `_source_lock`.
  Reference assignment is atomic in CPython, but the same-loop iteration
  can pick up a stale-path reference and then call `_is_changed(path)`
  (H-1) that mutates `_source_mtime_ns`/`_source_digest` against the new
  path's fingerprints.
- **Fix:** `with self._source_lock: path = self._source_path` — and as
  per H-1, do not let `_is_changed` write back without the lock.

### M-3 — Bundled DESIGN.md skins miss 14 component vars across the board (silent drift)
- **File:** `hermes_cli/skins/*/DESIGN.md`
- **Problem:** Per `feedback_skin_design_md_overrides_tcss.md`, when a
  token lives in `COMPONENT_VAR_DEFAULTS` but no skin overrides it, the
  skin's intended palette silently reverts to the Python default
  (#d8d8d8, #888888 etc.). Scanner shows these 14 keys missing from
  **every** bundled DESIGN.md:
  `browse-subagent, fps-hud-fg, fps-hud-fg-dim, tool-tier-{browse,read,
  search,shell,thinking,tooling,write}-accent, tooltip-{bg,border,fg},
  yolo-fg`. Several are deprecated aliases (`tool-tier-{read,write,
  search,shell,browse,thinking,tooling}-accent` per `_PYTHON_ONLY_
  COMPONENT_VARS`), but `browse-subagent`, `fps-hud-fg*`, `tooltip-*`,
  `yolo-fg` are first-class tokens with no override anywhere.
- **Fix:** Either (a) populate the 6 first-class tokens in each
  bundled DESIGN.md, or (b) document them as "Python-only defaults" by
  adding them to `_PYTHON_ONLY_COMPONENT_VARS` and removing them from
  `hermes.tcss` `$var:` declarations. Pick one — the current state is
  the exact failure mode the feedback file warns against.

### M-4 — `_is_changed` docstring claims lock-free safety
- **File:** `hermes_cli/tui/theme_manager.py:828-830`
- **Problem:** "Not thread-safe on its own — callers own synchronisation
  (only one caller path active at a time)" is false. `_watch_loop`
  (line 884) calls `_is_changed`; the event loop's `apply_skin →
  load_skin → _swap_source` runs concurrently and rebinds the source
  triple. So the watcher and the event-loop are *both* mutators of
  `_source_mtime_ns`/`_source_digest`.
- **Fix:** Either lock inside `_is_changed` (H-1 fix) or restrict
  `_is_changed` strictly to event-loop use and have `_watch_loop` do
  the mtime/digest read+compare under `_source_lock` itself.

### M-5 — Seven defaults are TCSS-declared and Python-declared but never read anywhere
- **File:** `hermes_cli/tui/theme_manager.py:316, 321, 388, 442, 443, 457, 480, 481`; `hermes.tcss:49, 51, 68, 116, 137, 163, 165`
- **Problem:** Cross-walk of TCSS refs, `DEFAULT_CSS` refs, and bare
  Python string searches: these seven vars are declared but no consumer
  reads them via `$ref` or `css.get(...)`: `plan-now-fg`,
  `plan-pending-fg`, `reasoning-accent`, `running-indicator-hi-color`,
  `tool-tier-exec-accent`, `tool-tier-mcp-accent`, `tool-tier-query-accent`.
  Note `tool-tier-exec/mcp/query-accent` are *canonical* tier tokens
  per the TOK-1 comment (line 442-446) — if the canonical tiers are
  truly unused, that whole 4-tier scheme is dead-on-arrival in the
  prod codebase even though the deprecated aliases are exempted as
  `_PYTHON_ONLY_COMPONENT_VARS`. Likely smoke: TOK-1 was wired but
  the actual gutter-color lookup uses different keys.
- **Fix:** Audit consumers. Either (a) wire them into the renderer
  paths that should be using them (TOK-1 intent), or (b) delete from
  both `hermes.tcss` and `COMPONENT_VAR_DEFAULTS`. Don't leave them
  half-wired.

## LOW

### L-1 — Deprecated alias `spinner-shimmer-dim` still actively read
- **File:** `hermes_cli/tui/services/spinner.py:93`
- **Problem:** Comment on `theme_manager.py:384` says `spinner-shimmer-
  dim` is "DEPRECATED: use shimmer-dim", but `services/spinner.py:93`
  still reads it as the primary key with `_cvars.get("spinner-shimmer-
  dim", "#555555")`. The fallback `shimmer-dim` is never tried.
- **Fix:** Either revert the deprecation comment (it's not deprecated
  yet) or update `services/spinner.py:93` to read `shimmer-dim` first
  and fall back to `spinner-shimmer-dim` for compat.

### L-2 — VarSpec only used for 5 thinking-* keys despite being the canonical record
- **File:** `hermes_cli/tui/theme_manager.py:387-416`
- **Problem:** Only 5 of 105 component vars use `VarSpec`. The
  generator (`build_skin_vars.py:_as_specs`) coerces every str entry to
  `VarSpec(default=v, description="", category="misc")` at hash time,
  which means the hash stamped into the generated TCSS block has no
  meaningful category/description data for 100 of the 105 keys. Not a
  correctness bug — but the `_compute_hash` is brittle: any future edit
  that converts a str → VarSpec changes the hash even when the default
  value is unchanged.
- **Fix:** Either convert the full table to VarSpec (one-time spec) or
  drop the hash and rely on `_check_drift` (which is what the test
  suite actually uses).

### L-3 — `_apply_override_dict` swallows exception class
- **File:** `hermes_cli/tui/services/theme.py:336-338`
- **Problem:** `except Exception: _log.warning(...)` does not narrow.
  Per project rule "Every except block must re-raise, log with
  `exc_info=True`, or comment why swallow is correct", the log call
  does include `exc_info=True` — OK on the rule. But a `SkinValidation
  Error` thrown from `_apply_overrides` would be swallowed identically
  to a programmer typo. Caller can't tell user-input failure from bug.
- **Fix:** Split: `except SkinValidationError: _log.warning(...); return False` then `except Exception: _log.exception(...); raise` (or keep swallow but tag the bug-vs-user-error distinction in the log line).

### L-4 — `services/theme.py:90` and `:155` swallow consumer-callback exceptions identically
- **File:** `hermes_cli/tui/services/theme.py:88-91, 153-156`
- **Problem:** Both `refresh_skin_consumers` and
  `_do_refresh_runtime_skin_consumers` walk `_skin_consumers` and
  `except Exception: logger.warning(...)` per cb. A failing consumer
  is logged once per walk, twice per `apply()` (consumers walked from
  `apply()` and again from `_do_refresh_runtime_skin_consumers`).
  Duplicate noise on a recurring failure.
- **Fix:** Deduplicate the two walk sites; have `apply()` always
  delegate to `refresh_skin_consumers()` only and let
  `_do_refresh_runtime_skin_consumers` skip the consumer walk (its
  comment line 148 already says "registration moved to animation
  module load; no re-register here" — extend that to "consumers walked
  by apply() upstream").

### L-5 — `_NON_HEX_COMPONENT_VARS` and `_NON_HEX_TYPES` could drift
- **File:** `hermes_cli/tui/theme_manager.py:173-186`
- **Problem:** Two parallel structures: `_NON_HEX_COMPONENT_VARS:
  frozenset` and `_NON_HEX_TYPES: dict`. The validator (line 214) uses
  `_NON_HEX_TYPES.get(name, str)` — so `str` is silently used as the
  default ctor when a key is in the frozenset but missing from the
  dict. Currently consistent; one edit to add a non-hex key risks
  diverging the two.
- **Fix:** Make the dict the single source: `_NON_HEX_COMPONENT_VARS =
  frozenset(_NON_HEX_TYPES.keys())`.

### L-6 — `_apply_overrides` doesn't validate before mutating
- **File:** `hermes_cli/tui/theme_manager.py:966-977`
- **Problem:** `_apply_override_dict` does a lightweight `isinstance(..., dict)` check then calls `tm._apply_overrides(overrides)`. No hex-validation. Comment (line 313-317) cites this is intentional ("Full `validate_skin_payload()` is skipped here (already run by load())"). But the `tm._apply_overrides` path is reachable from `services/theme.py:_apply_override_dict` (`apply_override`) directly bypassing `load()`. A caller that injects `{"vars": {"primary": "not-a-color"}}` lands it in `_css_vars` un-validated.
- **Fix:** Either run `validate_skin_payload({"vars": ..., "component_vars": ...}, source="override", warn_missing=False)` inside `_apply_override_dict` before delegating, or document that callers must validate first.

### L-7 — `_load_path` writes mtime/digest outside `_source_lock`
- **File:** `hermes_cli/tui/theme_manager.py:1006-1011`
- **Problem:** `_swap_source(path)` writes the triple under lock with
  zeroed mtime/digest, then lines 1008-1009 patch
  `_source_mtime_ns`/`_source_digest` directly **outside the lock**.
  A watcher tick between `_swap_source` and the patch reads
  `(path, 0, b"")`, computes `mtime > 0 = True`, runs `_is_changed`
  again, and triggers a redundant reload (the very thing SKN3-3 was
  meant to prevent).
- **Fix:** Combine: pass mtime + digest through `_swap_source(path, mtime, digest)` — that signature exists (line 537-553) but isn't used here. One call, one lock acquisition, no window.

## Summary

| Sev | Count |
|-----|-------|
| HIGH | 4 |
| MED  | 5 |
| LOW  | 7 |
| **Total** | **16** |

### Verdict

**NOT READY** for the convergence definition. Four HIGH thread-safety
gaps (H-1..H-4) leave `_css_vars`/`_source_*` writable outside their
documented locks despite the S-1/S-6/S-9 invariants asserting otherwise.
H-1 is the most exploitable: under hot-reload + concurrent skin swap,
the watcher persists fingerprints from one path against another and
suppresses the next legitimate reload.

The MED bucket adds two more sites (M-1/M-2) where the lock contract
is conspicuously absent and M-3 (silent DESIGN.md drift) is the exact
pattern `feedback_skin_design_md_overrides_tcss.md` was filed to
prevent.

Recommended ordering: H-2/H-3/H-4 (single-commit lock-bracket pass on
load/load_dict/load_skin/load_with_fallback) → H-1+M-2+L-7 (single-commit
fingerprint-write hygiene through `_swap_source`) → M-3 (skin DESIGN.md
sync sweep) → MED+LOW cleanups. After H+M-1..M-2,M-4,L-7 are closed,
the lock contract becomes auditable from one place (`_swap_source` and
`_component_vars_lock`'s critical sections).
