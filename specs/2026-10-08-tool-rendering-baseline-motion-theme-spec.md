# Tool rendering — Motion and theme fixture ownership spec

**Status:** IMPLEMENTED
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** B-M, B-T1, B-T2, B-T3, B-T4
**Test file:** `tests/tui/test_reduced_motion_gate.py`, `tests/tui/test_theme_manager.py`
**Estimated tests:** 10 changed

## Summary

Motion and theme fixture ownership closes the bounded issues below. Deferred work has explicit blockers.
An approved header covers only the included fixes, not deferred policy choices.

## Scope and evidence

Stage 4 is specification work only. Implementation requires a separate user
message. Source references use repository HEAD `10bfb2a8546`. Stage 1–3 notes
under `docs/reports/` own observations and their execution limits. Physical
appearance and real tool execution remain unverified.

Use `scripts/run_tests.sh` for the named owner files before and after an
implementation. Run a changed test by its exact node ID between those runs.
Never run the entire TUI directory. Include `test_invariants.py` for production
changes to tool rendering. Preserve baseline failures outside the selected
scope. Use synthetic data, temporary HOME/HERMES_HOME, and recording stubs.

The current renderer uses `build_widget`; the concept's `render` reference is
stale. Keep the concept and instruction files unchanged. The remediation
restriction remains active despite the historical Spec C status header.

## B-M — Exercise startup and the motion service instead of removed APIs

### Problem

`test_reduced_motion_gate.py:46–110` calls missing app resolver/setter methods.
`app.py:1079–1087` reads startup config/environment.
`services/motion.py:80–110` owns state, CSS class, and notification writes.

### Fix

Replace the two resolver-only fixtures with mounted `HermesApp.run_test`
startup checks. Patch `hermes_cli.config.read_raw_config` at its definition,
not an absent app symbol. Set env=0/config=True for the first check and
ENV=true/config={} for the second. Assert enabled service/app state and the
`reduced-motion` CSS class. Isolate HOME/HERMES_HOME and stub runtime dispatch.
For the setter fixture, call `MotionService(app_stub).set_reduced_motion(True)`
on the main thread. Retain app flag, CSS class, and posted
`ReducedMotionChanged(enabled=True)` assertions. Do not restore removed APIs.

### Behavior table

These existing cases do not decide False-config precedence.

| Config/environment | Expected |
| --- | --- |
| True / 0 | Reduced motion enabled |
| Absent / true | Reduced motion enabled |
| Setter True | State, class, and message agree |

### Tests (3)

Rename the resolver tests to
`test_startup_config_true_keeps_motion_reduced_with_env_zero` and
`test_startup_env_true_keeps_motion_reduced_without_config`.
Rename the setter test to
`test_motion_service_notifies_consumers_when_motion_is_reduced`.
No config=False/env=true policy change is included.

## B-T1–T4 — Preserve theme intent with valid fixtures and current APIs

### Problem

Stage 3 T1–T4 records seven stale fixtures in `test_theme_manager.py`.
The loader wrapper is absent; invalid colors prevent successful initial load;
reload writes `_source_mtime` instead of testing actual nanosecond file time.

### Fix

For `test_css_vars_matches_load_skin` at line 46, call `load_skin_full` and
assert explicit semantic fan-out: accent maps to primary and accent, and fg
maps to foreground and text, as owned by `skin_loader._SEMANTIC_MAP`. Assert component
variables stay separate. Do not add a compatibility wrapper.

For the component/nonmutation tests at lines 116/127, replace `#gold`/`#abc`
with `#aabbcc`; use `#ffffff` for the primary value. Preserve primary and
component assertions. Compare the entire caller input with `copy.deepcopy`.
Do not relax validation or alter separate invalid-color rejection tests.

For the first/second fallback tests at lines 157/165, use `#aaaaaa`/`#bbbbbb`.
Assert the winning primary value. Spy on `_load_path` to prove the first valid
path prevents reads of later paths. Keep deliberate missing-file warnings.

For polling/background reload tests at lines 250/277, assert initial load
succeeds, write the updated valid skin, and advance the actual file timestamp
with `os.utime(ns=...)` beyond its recorded `st_mtime_ns`. Do not assign a
private manager timestamp. Queue worker `call_from_thread` requests and drain
that queue on the test's main thread. Use a monotonic deadline, retain thread
IDs for loader reads and refresh calls, and stop the watcher in `finally`.
Assert new primary color, refresh, worker read, and main-thread apply.
`ThemeManager._source_mtime_ns` and `skin_loader._HEX_RE` remain canonical owners.

### Behavior table

The table preserves the seven original fixture purposes.

| Fixture group | Required result |
| --- | --- |
| Semantic loader | Correct CSS fan-out and separate components |
| Component/nonmutation | Override applies; caller input unchanged |
| First/second fallback | First eligible path wins with its color |
| Polling/worker reload | Valid replacement loads and refreshes on main thread |

### Tests (7)

Retain the seven T1–T4 node identities from the Stage 3 ledger except rename
`test_css_vars_matches_load_skin` to
`test_semantic_skin_values_reach_all_current_css_consumers`.
Add intent docstrings to changed tests. Preserve every assertion purpose above.

## Implementation order and verification

B-M and B-T are independent; each touches only its test file. Correct valid
initial-load fixtures before reload assertions. Run both complete named owner
files for baseline and verification. Run the corrected worker reload node
separately between those passes. Estimated tests count functions, not cases.
No production motion/theme change or new dependency is included.

## Review record

Current-session review: one MEDIUM issue (fg fan-out assertion was indirect).
Fixed with explicit foreground/text assertions and the map owner. Zero
remaining included-scope issues. Scope APPROVED. False-config precedence
and external compatibility remain outside scope.
No production changes or tests run during review.
