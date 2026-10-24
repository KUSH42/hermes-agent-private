# Order-1 implementation evidence

TGI and TRL scoped acceptance passes. The final run has 975 passes, zero
failures, and zero skips. TUI adoption, response-close notifications, and
shutdown liveness remain unverified until order 2. The six provider setup
errors are fixed by the user-requested test-fixture repair.

## Scope and tested revision

The implementation follows
[TGI](../spec_tool_generation_identity_contract.md) and
[TRL](../spec_tool_response_identity_lifecycle.md), in their required order:
TGI-1, TRL, then TGI-3/4. Their execution tables own the task states and
acceptance mapping. No further spec review runs.

- Baseline revision: `75d8d899b1b` on local `dev`.
- Final tested code tree: `fd845f451965ee67c7fbad06786074af0bcdafe9`.
- Initial implementation comparison tree: `23aaaa0e5c7846930f25e78a25585c535ada5a67`.
- Evidence recorded: 2026-10-15T11:45:21Z.
- Environment: Linux, Python 3.11.13, four xdist workers, UTC,
  `LANG=C.UTF-8`, `PYTHONHASHSEED=0`, credentials removed by the test wrapper.
- Lint environment: Ruff 0.15.4.

The final tree includes the provider-fixture repair. Subsequent changes
update documents and evidence only. No source or test changes follow final
verification. Tree IDs identify exact code and tests without relying on a
future commit ID.

## Behavior and ownership

[The identity module](../../agent/tool_call_identity.py) owns the frozen
schema, provider ID canonical form, ordered matcher, callback detector,
and response outcomes. The matcher restricts fallback to unidentified
slots in the same response. Duplicate IDs produce one warning and no match.
The existing executor attempt detector delegates to the shared detector.

`AIAgent` owns response state and serializes lifecycle changes with a
reentrant lock. Each request attempt and streaming-helper retry gets a new
response ID. A producer captures the response ID before delivery. Turn exit
closes the response and bars worker retries. A failed worker retry begin
reaches the joining thread without another provider request.

Generation delivery and argument-delta delivery use the same guard. The
response lock covers the guard and the full synchronous callback. The
acceptance races observe actual lock contention with Events; no sleeps
arrange their ordering. Reentrant lifecycle calls reject the next generation
in the same streamed chunk.

Chat, Anthropic, and Bedrock producers preserve provider IDs. Anthropic's
existing transport already preserves `block.id`; no transport edit is
required. Its real normalization path is covered by the acceptance test.
Starts and policy-blocked calls carry the same response ID through both
executors. Completion callbacks and user retry starts keep their existing
arguments. Legacy consumers remain unchanged until explicit `identity`
opt-in.

These checks exercise `docs/tool-call-identity-concept.md`, IC-V, IC-M,
IC-L, IC-D1 through IC-D4, and IC-C. IC-D5's CLI wait and IC-D6's visual
ownership remain integration responsibilities of order 2. The concept is
unchanged.

## Commands and results

[The regression file list](regression-files.txt) resolves the spec's baseline
to 33 files. [The acceptance node list](acceptance-nodes.txt) names all 17
TGI tests and six TRL tests using single-test syntax.

```bash
scripts/run_tests.sh $(cat specs/order-1-verification/regression-files.txt) -q
scripts/run_tests.sh $(cat specs/order-1-verification/acceptance-nodes.txt) -q --tb=short
scripts/run_tests.sh $(cat specs/order-1-verification/regression-files.txt) \
  $(cat specs/order-1-verification/acceptance-nodes.txt) -q --tb=short
```

The baseline and both regression comparisons use a 1,200-second outer
timeout. All test runs use the repository wrapper.

| Check | Result | Evidence |
| --- | --- | --- |
| Baseline before source changes | 928 passed, six failed, no skips; all six failures require provider setup | [Extracted baseline output](baseline.log) |
| TGI-T1 single-test checks | Seven named tests; 15 cases passed | [TGI-1 output](tgi-1.log) |
| TRL-T1 single-test checks | Four cases passed | [TRL-T1 output](trl-t1.log) |
| All new single-test checks after source cleanup | 23 named tests; 41 cases passed | [Acceptance output](acceptance.log) |
| Initial regression comparison | 969 passed, the same six failed, no skips; no new failure | [Extracted comparison output](regression.log) |
| User-requested provider-fixture repair | All six single-test checks passed | [Fixture repair output](provider-fixtures.log) |
| Final regression comparison after repair | 975 passed, zero failures or skips | [Final output](final.log) |
| Ruff F821/F841/F811 on changed source and new tests | Five existing findings, zero new findings against the baseline | [Lint comparison and existing handler inventory](lint.json) |
| Ruff default checks on the new module and all three changed test files | Passed | Command below |
| Whitespace and tested code tree comparison | Passed | `git diff --check`; code paths match the final tested tree |

The six provider tests use the existing `_make_agent` fixture from
`tests/agent/test_tool_blocked_callback.py`. The fixture sets an isolated
mock provider. No user configuration or credentials change. The ordering
test now requires batch and start callbacks to run, in order. The callback
failure test requires execution to finish and a traceback to be logged.
The previous permissive exception catches and conditional assertion are
removed from those tests.

```bash
scripts/run_tests.sh \
  tests/agent/test_tool_batch_callback.py::test_aiagent_accepts_tool_batch_callback \
  tests/agent/test_tool_batch_callback.py::test_aiagent_accepts_usage_callback \
  tests/agent/test_tool_batch_callback.py::test_tool_batch_callback_default_none \
  tests/agent/test_tool_batch_callback.py::test_usage_callback_default_none \
  tests/agent/test_tool_batch_callback.py::test_tool_batch_callback_fires_before_tool_start_sequential \
  tests/agent/test_tool_batch_callback.py::test_tool_batch_callback_crash_does_not_crash_agent \
  -q --tb=short
ruff check agent/tool_call_identity.py \
  tests/agent/test_tool_call_identity.py \
  tests/agent/test_tool_response_identity_lifecycle.py \
  tests/agent/test_tool_batch_callback.py
```

## Existing findings and skipped checks

The five existing lint findings remain unchanged: `RateLimitState` is
undefined; `MINIMUM_CONTEXT_LENGTH`, `set_session_context`, and
`set_current_write_origin` have repeated imports; one `exc` variable is
unused. The comparison ignores line shifts in diagnostic messages.
[The lint inventory](lint.json) records the paths and 105 existing pass-only
exception handlers in the touched production files. Those handlers remain
unchanged. The two modified start-callback handlers now log traceback data.

One existing duplicate remains: `_MAX_TOOL_WORKERS` is defined in both
`run_agent.py` and `agent/tool_executor.py`. Both define the same value.
No test file names the constant. The executor definition has the newer
commit date and owns the active pool calculation; the other definition
remains for separate cleanup. This change adds no worker-count definition.

The full repository suite is not run. Verification uses the approved
spec's bounded regression set, including the SLI TUI integration file.
All tests in that set run. The full TUI suite is prohibited by project
instructions. No build, live provider request, terminal visual acceptance,
or order-2 integration check runs: order 1 adds agent protocol fields and
state without a declaring CLI consumer. No repository-wide formatter runs.

The first optional lint invocation uses a missing `.venv/bin/ruff` path.
The installed Ruff executable supplies the recorded lint results. A first
lint comparison rejects a line-number shift in an existing diagnostic;
the corrected comparison matches paths, codes, and messages with source
line offsets removed. Neither issue changes code or test results.

TGP, TRB, and TRF remain DRAFT. FU-8 shutdown liveness, FU-2 GPR re-review,
and the FU-1 user decision retain their existing owners and gates. The
TRB-2 real-CLI retirement regression remains deferred until order 2.
Missing or late provider IDs retain TGI's documented known limits.

Static checks also confirm 37 new or edited local links, 17 passing
acceptance rows, unchanged DRAFT status for the three order-2 specs, and
the exact tested code tree. All checks pass.

## Recovery and maintenance

No deployment, configuration, schema, or durable data changes. Response IDs
stay in process memory. Reverting the implementation commit restores the
previous behavior. Operational checks belong to the later CLI consumer;
these tests do not establish production readiness.

Skill writes are skipped: no user-authored skill covers this agent identity
domain. TUI skill updates do not apply because TUI production code is
unchanged. New memory entries are skipped: source, specs, and this evidence
record the results. Two existing placement memories lose stale DRAFT
claims and point to the tracked owners. Their index pointers stay valid.
The three master memory indexes have matching hashes and remain unchanged.
No feedback, user, or reference memory is added. Archival is skipped because
the placement workstream remains open. No push runs.
