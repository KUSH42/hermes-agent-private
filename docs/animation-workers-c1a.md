# Animation workers C1a evidence

C1a adds optional process computation without enabling a real engine adapter.
C1b owns prepared visual publication, memory limits, and failure accounting.
C2 owns timeout, recovery, and shutdown deadline enforcement.

The external C1a spec is `~/.hermes/2026-10-10-textual-animation-workers-spec-C.md`.
The [result record](animation-workers-c1a-results.json) owns test counts and names.
`docs/motion-concept.md` M-1 and M-2 retain reduced-motion and motion gates.

## Verification scope

The baseline runs seven owner test files. The verification adds the new C1a
file and two app owner files. Both use `scripts/run_tests.sh` with four workers.

```bash
scripts/run_tests.sh tests/tui/test_anim_overlay.py \
  tests/tui/test_drawbraille_overlay.py tests/tui/test_drawbraille_cleanup.py \
  tests/tui/test_anim_orchestrator.py \
  tests/tui/test_anim_crossfade_and_sdf_timeout.py \
  tests/tui/test_animation.py tests/tui/test_invariants.py -q
```

The verification adds `test_animation_worker_isolation.py`,
`test_app_services_cleanup.py`, and `test_app_exception_discipline.py` from
`tests/tui/`. Baseline: 519 passed, 2 failed, 0 skipped. Verification: 536 passed,
26 failed, 0 skipped. Nine new C1a failures share a fixture style-lookup cause.
Three new invariant failures require explicit exception and lifecycle tags.
Corrective single-test runs pass for all 15 C1a tests and all three invariants.
The two baseline failures remain. Twelve extra app failures also fail on an
unchanged detached checkout at the base revision. No third combined run occurs.
The whole TUI suite is prohibited by the project test workflow.

Real spawn-process tests verify serialized state mutation, controller-thread
spawn, forced failure redaction, and nonwaiting ingress during slow computation.
Final single-test checks cover process-scoped wire stop, ordered update
coalescing across owners, and both carousel and layer eligibility changes.
Detailed logs live outside git in `~/.hermes/c1a-verification/`.

## APIs and limits

`animation_workers.py` owns `WORKER_POLICY`, `ENGINE_ADAPTERS`, `Command`,
`CommandQueue`, and `AnimationWorkerController`. `HermesApp.animation_workers()`
constructs the controller lazily. The first owner create requests a spawn.
One controller thread owns process transport. Mailbox reads and command
submissions use a short lock.

Pending samples keep their queue positions. A replacement drops the old payload
and leaves a bounded tombstone. Updates coalesce only across uninterrupted update
commands. Releases retain owner capacity until acknowledgement. The policy owns
all numeric bounds; tests import those values.

`DrawbrailleRenderer.evaluate_fade()` steps UI fade state.
`render_resolved()` converts a frame from resolved fade values in the worker.
The synchronous `render_frame()` composes both methods in its existing order.
Worker-mode ticks keep heat, fade, and time advancement when computation is
unavailable. A session change replaces the owner before sampling.

All real adapter flags remain false. Existing engines keep the synchronous path
until C1b supplies verified adapters. C1a does not prove live CPU or latency
improvements. The combined series load fixture belongs to C2. No new dependency,
archive barrier, configuration setting, or engine failure threshold is added.

Existing intentional exception swallows remain in `app.py` and
`drawbraille_overlay.py`; their existing annotations explain startup and teardown
fallbacks. The new worker exception path returns frame locations for controller
redaction. Controller redaction always uses `force=True` before publication.
