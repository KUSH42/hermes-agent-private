# Skin / Theme — Thread-Safety Lock-Bracket Remediation Spec

**Status:** IMPLEMENTED — landed 2026-05-16 in commit 9be9edb5f (skin H + tool-block H-1..H-3); pre-existing invariant fixes in 98bd71382.
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** Audit `/home/xush/.hermes/audit_2026-05-16_skin.md` — H-1, H-2, H-3, H-4, L-1, L-7; also fixes bare `_source_mtime_ns` write in `check_for_changes` (see L-8 section)
**Test file:** `tests/tui/test_theme_manager_thread_safety.py`
**Estimated tests:** 23

---

## Summary

The skin/theme subsystem documents two locks (`_component_vars_lock` guarding
`_css_vars` + `_component_vars`; `_source_lock` guarding the
`_source_path`/`_source_mtime_ns`/`_source_digest` triple) via S-1, S-6, S-9
invariants in `theme_manager.py`. Audit 2026-05-16 found six concrete sites
where writers bypass these locks, the most exploitable being H-1 (`_is_changed`
mutates fingerprints from the watcher thread without holding `_source_lock`
while `_swap_source` writes them on the event-loop thread under the lock).
This spec closes H-1..H-4 plus the three co-located LOWs (L-1 `spinner-shimmer-dim`
mislabel, L-7 `_load_path` post-swap fingerprint write outside lock, L-8
`check_for_changes` bare `_source_mtime_ns` write at line 862). MEDs
(M-1..M-5) are explicitly deferred to a separate MED-MISC spec. After this
spec lands, every write to `_css_vars`, `_component_vars`, or the
`_source_*` triple goes through a documented lock path, and the audit's
two-lock invariant becomes mechanically auditable (verifiable via the success-criteria grep).

---

## H-1 — `_is_changed()` mutates `_source_*` outside `_source_lock`

### Problem

`hermes_cli/tui/theme_manager.py:824-842`

`_is_changed()` is called from `_watch_loop()` (watcher thread, line 884) and
mutates `self._source_mtime_ns` and `self._source_digest` directly. The
event-loop thread writes the same fields via `_swap_source()` under
`self._source_lock`. The docstring's claim "only one caller path active at a
time" is false: `_watch_loop` polls concurrently with
`apply_skin → _swap_source`.

Concrete race: between `_swap_source`'s lock release and `_load_path`'s post-swap
patch (line 1008, L-7), a watcher tick can run `_is_changed(new_path)`, see
`stat.st_mtime_ns > self._source_mtime_ns` (the swap zeroed mtime), and persist
mtime+digest computed against `new_path` while the event loop is about to
overwrite them with values computed against `old_path` bytes captured earlier.
Result: the watcher's fingerprint for the new path is silently lost, and the
next legitimate edit may be suppressed.

```python
# current — theme_manager.py:824-842
def _is_changed(self, path: Path) -> bool:
    """... Not thread-safe on its own — callers own synchronisation ..."""
    stat = path.stat()
    if stat.st_mtime_ns > self._source_mtime_ns:
        self._source_mtime_ns = stat.st_mtime_ns
        self._source_digest = hashlib.sha256(path.read_bytes()).digest()
        return True
    if stat.st_mtime_ns == self._source_mtime_ns:
        digest = hashlib.sha256(path.read_bytes()).digest()
        if digest != self._source_digest:
            self._source_digest = digest
            return True
    return False
```

### Fix

Compute the stat+digest first, then perform the compare-and-swap entirely under
`self._source_lock`. The blocking filesystem reads stay outside the lock (no
event-loop stall risk; watcher is already off-thread). Update the docstring.

```python
def _is_changed(self, path: Path) -> bool:
    """Return True if path changed since last check; update fingerprints atomically.

    Both reads and writes of (_source_mtime_ns, _source_digest) happen under
    _source_lock so the watcher thread and the event-loop thread (via
    _swap_source / _load_path) cannot interleave torn updates (S-6).
    """
    stat = path.stat()
    new_mtime = stat.st_mtime_ns
    # Read+compare under lock; only hash the file if mtime hints a change.
    with self._source_lock:
        cur_mtime = self._source_mtime_ns
        cur_digest = self._source_digest
    if new_mtime > cur_mtime:
        new_digest = hashlib.sha256(path.read_bytes()).digest()
        with self._source_lock:
            # Re-check: another writer (e.g. _swap_source) may have raced us.
            if new_mtime > self._source_mtime_ns:
                self._source_mtime_ns = new_mtime
                self._source_digest = new_digest
                return True
            return False
    if new_mtime == cur_mtime:
        new_digest = hashlib.sha256(path.read_bytes()).digest()
        with self._source_lock:
            if (self._source_mtime_ns == new_mtime
                    and new_digest != self._source_digest):
                self._source_digest = new_digest
                return True
            return False
    return False
```

### Tests (4)

- `test_is_changed_writes_mtime_under_source_lock` — wrap `_source_lock.acquire`
  in a probe that records the call stack; assert every call to `_is_changed`
  that returns `True` recorded at least one `acquire` from within
  `_is_changed`'s own frame.
- `test_is_changed_loses_race_to_swap_source` — preload `_source_mtime_ns=100`;
  use a `threading.Event` to coordinate: (a) the test thread acquires
  `_source_lock` and sets `_source_mtime_ns=200`, then signals `_is_changed` to
  proceed; (b) `_is_changed(path)` is called with `path.stat().st_mtime_ns=150`
  and is made to block on the second `_source_lock` acquire (the re-check block)
  until the test thread releases. The ordering guarantee is: stat()+hash happen
  before the lock is contested; the re-check inside the lock sees
  `150 > 200 == False` and returns `False`. Assert return value is `False` and
  final `_source_mtime_ns==200` (the winning writer's value persists).
- `test_is_changed_same_mtime_different_digest_atomic` — fingerprint patched so
  `stat.st_mtime_ns == _source_mtime_ns`; bytes differ; assert digest updates
  under lock and returns `True`.
- `test_is_changed_docstring_no_longer_claims_lock_free` — `inspect.getdoc(
  ThemeManager._is_changed)` must not contain "callers own synchronisation" or
  "not thread-safe".

---

## H-2 — `load()` rollback writes `_css_vars` and `_source_*` outside locks

### Problem

`hermes_cli/tui/theme_manager.py:615-621, 625-631`

Both `except` arms in `load()` perform rollback writes bare:

```python
self._css_vars = _snap_css                   # bypasses _component_vars_lock
with self._component_vars_lock:
    self._component_vars = _snap_comp
self._source_path = _snap_source             # bypasses _source_lock
self._source_mtime_ns = _snap_mtime
self._source_digest = _snap_digest
```

Per S-1/S-9 the lock guards **both** dicts; a concurrent `css_variables`
property read can observe new `_component_vars` paired with stale `_css_vars`
(or the reverse during the rollback window). The three `_source_*` writes
similarly bypass `_source_lock`, so `_watch_loop`/`_is_changed` can see a
torn triple.

### Fix

Bracket the two-dict rollback with `_component_vars_lock` and route the triple
rollback through `_swap_source(_snap_source, _snap_mtime, _snap_digest)`.
Apply identical change to both `except` arms (first arm at 612-621, second
arm at 622-631 — the pattern below repeats verbatim in each arm):

```python
# both rollback arms (lines 612-621 and 622-631) — replace identically
with self._component_vars_lock:
    self._css_vars = _snap_css
    self._component_vars = _snap_comp
self._swap_source(_snap_source, _snap_mtime, _snap_digest)
```

### Tests (3)

- `test_load_rollback_css_vars_under_lock` — monkeypatch `_load_path` to raise
  `SkinValidationError` mid-load; assert the rollback write to `_css_vars`
  occurred while `_component_vars_lock` was held (probe via lock subclass).
- `test_load_rollback_source_triple_via_swap_source` — same scenario; spy on
  `_swap_source`; assert it was invoked exactly once with the snapshot
  `(path, mtime, digest)` arguments during rollback.
- `test_load_generic_exception_rollback_locked` — make `_load_path` raise
  bare `RuntimeError`; assert both rollback paths (generic arm at 622) take
  both locks (probe).

---

## H-3 — `load()` snapshot reads taken without locks

### Problem

`hermes_cli/tui/theme_manager.py:574, 577-579`

`_snap_css = dict(self._css_vars)` reads `_css_vars` without
`_component_vars_lock`; `_snap_source / _snap_mtime / _snap_digest` read the
source triple without `_source_lock`. If the watcher is mid-`_is_changed`
(H-1), the snapshot we'd rollback to is itself torn.

```python
# current — lines 572-579
_snap_css = dict(self._css_vars)              # unlocked
with self._component_vars_lock:
    _snap_comp = dict(self._component_vars)
_snap_source = self._source_path              # unlocked
_snap_mtime = self._source_mtime_ns           # unlocked
_snap_digest = self._source_digest            # unlocked
```

### Fix

Take both snapshots under their respective locks. Collapse the existing
`_component_vars_lock` block to cover `_css_vars` as well.

```python
with self._component_vars_lock:
    _snap_css = dict(self._css_vars)
    _snap_comp = dict(self._component_vars)
with self._source_lock:
    _snap_source = self._source_path
    _snap_mtime = self._source_mtime_ns
    _snap_digest = self._source_digest
```

### Tests (2)

- `test_load_snapshot_css_under_lock` — `_component_vars_lock` subclass logs
  acquire; call `load(path)` with a path that succeeds; assert `_css_vars` was
  read inside an acquired-lock window (matched begin/end markers spanning the
  dict() call).
- `test_load_snapshot_source_triple_under_lock` — same pattern for
  `_source_lock`; assert all three reads happen between one acquire/release
  pair.

---

## H-4 — `_css_vars` full-dict replacement at six sites bypasses lock

### Problem

`hermes_cli/tui/theme_manager.py:659, 670, 718, 764, 920` (plus the two H-2
rollback paths, already covered by H-2)

Every full-dict replacement of `self._css_vars` is performed bare; only the
`_component_vars` write is locked. Per S-1, `_component_vars_lock` guards
**both** fields; the `css_variables` property reader (line 946-948) atomically
copies both under the same lock, so bare `_css_vars` writers create a window
where readers observe stale `_css_vars` paired with new `_component_vars`.

Sites:

| File:line | Method | Current pattern |
|-----------|--------|-----------------|
| 659-661 | `load_with_fallback` reset | `self._css_vars = {}` then locked `_component_vars` write |
| 670-672 | `load_with_fallback` post-default-failure reset | same |
| 718-723 | `load_dict` | `self._css_vars = {...}` then locked `_component_vars` write |
| 764-766 | `load_skin` | `self._css_vars = dict(payload.css_vars)` then locked `_component_vars` write |
| 920-922 | `_apply_hot_reload_payload` | `self._css_vars = css_vars` then locked `_component_vars` write |
| 999-1001 | `_load_path` | `self._css_vars = css_vars` then locked `_component_vars` write |

### Fix

At every site, move the `_css_vars` assignment **inside** the existing
`with self._component_vars_lock:` block so both fields update atomically.
The `updated_component` (or `_defaults_as_strs()`) right-hand value is already
computed outside the lock — only the assignment moves.

```python
# uniform replacement pattern at all six sites
with self._component_vars_lock:
    self._css_vars = <new_css_vars_value>
    self._component_vars = <new_component_vars_value>
```

Specific per-site replacements:

- 659-661: both `self._css_vars = {}` and `self._component_vars = _defaults_as_strs()` inside one lock block.
- 670-672: same.
- 718-723: `self._css_vars = {str(k): str(v) for k, v in d.items()}` (line 718 expression) moves inside the existing lock block at 722-723.
- 764-766: `self._css_vars = dict(payload.css_vars)` moves inside the lock block at 765-766.
- 920-922: `self._css_vars = css_vars` moves inside the lock block at 921-922.
- 999-1001: `self._css_vars = css_vars` moves inside the lock block at 1000-1001.

### Behavior table

| Site | Before | After |
|------|--------|-------|
| All six | `_css_vars = X` (bare); `with lock: _component_vars = Y` | `with lock: _css_vars = X; _component_vars = Y` |

### Tests (6)

- `test_load_dict_writes_both_dicts_under_lock` — `_component_vars_lock`
  subclass logs every acquire; call `load_dict({...})`; assert exactly one
  acquire frame spans both `_css_vars` and `_component_vars` writes.
- `test_load_skin_writes_both_under_lock` — same for `load_skin("default")`.
- `test_load_with_fallback_reset_locked` — force configured-skin load to fail;
  assert the reset writes (`_css_vars = {}`, `_component_vars = defaults`)
  occur in one locked window.
- `test_load_with_fallback_default_fail_reset_locked` — same for the bundled-default
  failure path (line 670).
- `test_apply_hot_reload_payload_locked` — call `_apply_hot_reload_payload(
  path, css_vars, component_vars)`; assert the lock spans both writes.
- `test_load_path_writes_both_under_lock` — call `_load_path(path)`; assert one
  locked window covers both writes (this also touches the post-swap fingerprint
  hygiene; see L-7).

---

## L-7 — `_load_path` post-swap fingerprint write outside `_source_lock`

### Problem

`hermes_cli/tui/theme_manager.py:1002-1011`

After `_swap_source(path)` zeroes mtime/digest under lock, the next lines patch
`_source_mtime_ns` / `_source_digest` **outside the lock**:

```python
self._swap_source(path)
# SKN3-3: ... write them back from the post-load stat ...
try:
    import hashlib as _hashlib
    self._source_mtime_ns = path.stat().st_mtime_ns
    self._source_digest = _hashlib.sha256(raw_bytes).digest() if raw_bytes else b""
except OSError:
    self._source_mtime_ns = 0
```

A watcher tick landing between `_swap_source` and these writes observes
`(path, 0, b"")`, runs `_is_changed`, and triggers a redundant reload — the
exact regression SKN3-3 was meant to prevent.

### Fix

The `_swap_source(path, mtime, digest)` signature already exists (line 537-553).
Compute mtime + digest first, then call `_swap_source` once with all three
arguments. One lock acquisition, no window.

```python
# replace lines 1002-1011
try:
    _mtime_ns = path.stat().st_mtime_ns
    _digest = hashlib.sha256(raw_bytes).digest() if raw_bytes else b""
except OSError:  # il-ex-1-exempt: stat race during load — leave fingerprints at 0
    _mtime_ns = 0
    _digest = b""
self._swap_source(path, _mtime_ns, _digest)
```

Note: the existing `import hashlib as _hashlib` local alias becomes
unnecessary because `hashlib` is already imported at module top (used by
`_is_changed`). Drop the local import.

### Tests (3)

- `test_load_path_single_swap_source_call` — spy on `_swap_source`; call
  `_load_path(path)` once; assert `_swap_source` was invoked exactly once with
  `(path, mtime_ns_from_stat, digest_of_raw_bytes)` and no subsequent bare
  writes to `_source_mtime_ns` or `_source_digest`.
- `test_load_path_stat_race_zeroes_fingerprints` — patch `path.stat` to raise
  `OSError`; assert `_swap_source` is still called once with `(path, 0, b"")`.
- `test_load_path_watcher_sees_no_zeroed_window` — wrap `_source_lock.acquire`
  in a probe; from a second thread, repeatedly read the source triple while
  `_load_path` runs; assert no observed triple has `path is not None and
  mtime_ns == 0`. The fix eliminates (not merely closes) this window: because
  the two `_swap_source` calls are collapsed into one, the zeroed intermediate
  state (`path, 0, b""`) never materialises.

---

## L-1 — `spinner-shimmer-dim` mislabel: deprecated but actively read

### Problem

`hermes_cli/tui/theme_manager.py:384` comments `spinner-shimmer-dim` as
`# DEPRECATED: use shimmer-dim`, but `hermes_cli/tui/services/spinner.py:93`
reads it as the **primary** key:

```python
_shimmer_dim = _cvars.get("spinner-shimmer-dim", "#555555")
```

The intended successor `shimmer-dim` is never consulted. Either the
deprecation is premature, or the consumer never migrated. User explicitly
declined to remove the deprecated key; the correct fix per the audit
recommendation is to update the consumer to prefer the canonical name and fall
back to the deprecated one for backward compat with user skins still defining
the old key.

### Fix

`hermes_cli/tui/services/spinner.py:93` — read `shimmer-dim` first, fall back
to `spinner-shimmer-dim`, then to the hardcoded literal:

```python
_shimmer_dim = _cvars.get("shimmer-dim",
                          _cvars.get("spinner-shimmer-dim", "#555555"))
```

No change to `theme_manager.py:384` (the deprecation comment is now accurate).

### Tests (2)

- `test_spinner_prefers_shimmer_dim_over_deprecated` — build a fake `_cvars`
  containing both keys with distinct values; assert the consumer reads the
  canonical key value.
- `test_spinner_falls_back_to_deprecated_when_canonical_missing` — `_cvars`
  contains only `spinner-shimmer-dim`; assert that value is read.

---

## L-1.5 — Docstring drift on `_is_changed` (covered by H-1 test 4)

Folded into H-1 test `test_is_changed_docstring_no_longer_claims_lock_free`;
no separate section needed.

---

## L-8 — `check_for_changes` bare `_source_mtime_ns` write at line 862

### Problem

`hermes_cli/tui/theme_manager.py:862` writes `self._source_mtime_ns` outside
`_source_lock`, bypassing the S-6 invariant:

```python
# check_for_changes — SKN2-16 guard
try:
    self._load_path(self._source_path)
    self._source_mtime_ns = stat.st_mtime_ns   # ← unlocked write
```

After the L-7 fix, `_load_path` already calls `_swap_source(path, mtime, digest)`
atomically under `_source_lock`. The line-862 write re-stamps `_source_mtime_ns`
with the stat captured at the top of `check_for_changes` (potentially earlier
than the stat done inside `_load_path`). This is intentional per SKN2-16
(only persist mtime after a successful load), but it bypasses `_source_lock`,
leaving the `_source_*` triple open to a torn read from the watcher thread.

The success-criterion grep (`grep -nE "self\\._source_(path|mtime_ns|digest)\\s*="`)
would flag this write and fail until it is addressed.

### Fix

Wrap line 862 in `_source_lock`:

```python
# check_for_changes — SKN2-16 guard (lock required per S-6)
try:
    self._load_path(self._source_path)
    with self._source_lock:
        self._source_mtime_ns = stat.st_mtime_ns   # SKN2-16: only on success
```

No other changes to `check_for_changes`. The write is not moving into
`_swap_source` because the SKN2-16 contract requires this stamp to be
conditional on load success, which happens outside `_load_path`'s internal
`_swap_source` call.

### Tests (1)

- `test_check_for_changes_mtime_update_under_source_lock` — monkeypatch
  `_load_path` to succeed; wrap `_source_lock.acquire` in a probe; assert
  the `stat.st_mtime_ns` write happens inside an acquired-lock window.

---

## Implementation order

The audit explicitly recommends ordering. This spec follows it:

1. **H-2 + H-3 + H-4 (single commit: "lock-bracket pass").** All `_css_vars`
   writes and `_source_*` rollback writes move inside their documented locks.
   Six sites for H-4 + two for H-2 + two snapshot blocks for H-3. No semantic
   change, only lock placement. Reason: this normalises the simple
   non-watcher writers first so the H-1 fix has a clean baseline.
2. **H-1 + L-7 + L-8 (single commit: "fingerprint-write hygiene").**
   `_is_changed` becomes lock-safe; `_load_path` post-swap patch collapses
   into a single `_swap_source(path, mtime, digest)` call; `check_for_changes:862`
   bare `_source_mtime_ns` write is bracketed with `_source_lock`. Reason:
   requires H-2/H-3/H-4 in place so the only remaining unlocked `_source_*`
   writers are the three named here. After this commit the lock contract is
   auditable from one place and the success-criteria grep passes cleanly.
3. **L-1 (single commit: "spinner shimmer-dim canonical-first read").**
   Independent of the lock work; can land in any order but kept last so the
   lock-bracket diffs are not co-mingled with a consumer-side change.

---

## Test file layout

```python
# tests/tui/test_theme_manager_thread_safety.py

class _LoggingLock:
    """threading.Lock subclass that records every acquire/release with caller frame."""
    ...

class TestH1IsChangedLocked:           # 4 tests
class TestH2LoadRollbackLocked:        # 3 tests
class TestH3LoadSnapshotLocked:        # 2 tests
class TestH4CssVarsFullDictLocked:     # 6 tests
class TestL7LoadPathSingleSwap:        # 3 tests
class TestL8CheckForChangesMtimeLock:  # 1 test
class TestL1SpinnerShimmerDim:         # 2 tests   (lives here for co-located coverage; spinner consumer test)
class TestDocstringDrift:              # 2 tests   (covers H-1 doc + S-9 doc accuracy after fix)

# Total: 23 tests
```

All tests use `_LoggingLock` (a `threading.Lock` subclass capturing
acquire/release call frames via `inspect.stack`), `types.SimpleNamespace` for
the `app` reference passed to `ThemeManager.__init__`, and direct
monkeypatching of `_load_path` / `path.stat` / `path.read_bytes`. No full
Textual app run. Hot-reload race tests use real `threading.Thread` with
short joins (≤200 ms) and `threading.Event` for synchronisation; no
`time.sleep` polling.

---

## Success criteria

- All 23 named tests pass.
- `pytest tests/tui/test_theme_manager_thread_safety.py
   tests/tui/test_skin_loader.py tests/tui/test_theme_service.py
   tests/tui/test_skin_validation.py` green (targeted suite for
   `theme_manager.py`, `skin_loader.py`, `services/theme.py`).
- `tests/tui/test_invariants.py` green on every commit (IL-A1, IL-EX-1 in
  particular for the new `except OSError` arm in `_load_path`).
- `grep -n "self\._css_vars\s*=" hermes_cli/tui/theme_manager.py` shows
  every write either inside `with self._component_vars_lock:` or
  inside the lock-bracketed snapshot in `load()` (post-fix).
- `grep -nE "self\._source_(path|mtime_ns|digest)\s*=" hermes_cli/tui/theme_manager.py`
  shows exactly three writer sites: `_swap_source()` (all three fields, under lock),
  `_is_changed()` (mtime + digest, under lock after fix), and `check_for_changes:862`
  (mtime only, under `_source_lock` after L-8 fix). No bare writers remain.
- `inspect.getdoc(ThemeManager._is_changed)` contains the new locked-contract
  language and does not contain "callers own synchronisation".

---

## Reviewer-pass-ready checklist

- [ ] Every issue has file:line, problem snippet, exact fix snippet, named tests.
- [ ] H-4 site enumeration matches the six lines in the audit (659, 670, 718, 764, 920, 999).
- [ ] H-1 fix preserves the same-tick sha256 fallback (audit calls out this is needed for slow filesystems).
- [ ] H-1 fix performs stat()/read_bytes() **outside** the lock; only compare-and-swap inside. (No event-loop stall risk regardless because `_is_changed` runs only on the watcher thread today, but reviewers will check `check_for_changes` — which does NOT call `_is_changed` — is unchanged.)
- [ ] L-7 fix uses the existing 3-arg `_swap_source` signature; no new public surface.
- [ ] L-8 fix wraps `check_for_changes:862` with `_source_lock`; SKN2-16 comment preserved.
- [ ] L-1 fix is consumer-side only; `theme_manager.py:384` comment is unchanged (deprecation now correct).
- [ ] Implementation order respects the audit recommendation: lock-bracket → fingerprint hygiene → consumer fix.
- [ ] No MED issue (M-1..M-5) is touched; MED-MISC spec owns those.
- [ ] Test count ≤25 (actual: 23). No split required.
- [ ] All `except` blocks introduced or modified comply with project rule: re-raise, `exc_info=True`, or explicit `il-ex-1-exempt:` comment.
- [ ] No `--no-verify` / no skipped invariant gates.
- [ ] Skin/theme docstring updates: `_is_changed` (H-1) and `_swap_source` (no change, already documents S-6).
- [ ] After implementation, `~/.cache/hermes/{tte,banner_geo,banner_data}` deletion is **not** required (no skin-token defaults or DESIGN.md changed); confirm with reviewer.
- [ ] Skill changelog entry queued for `~/.claude/skills/tui-development/SKILL.md` describing the new lock-contract chokepoints (`_swap_source` + `_component_vars_lock`-spanning writes).
