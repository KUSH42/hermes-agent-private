# Textual pipeline — Current handover

**Updated at:** 2026-10-12
**Workspace:** `/home/xush/.hermes/hermes-agent`
**Branch at checkpoint:** `feat/textual-migration`
**HEAD at checkpoint:** `6e09df89e5c`, pushed to `private` 2026-10-12 (Frame B amendment GC recorded 2026-10-12; C1b amendment Q IMPLEMENTED at `77b274c`, acceptance partial; on `private/feat/textual-migration`)
**Execution state:** C1b amendment P (`98c76ed3650`) and amendment Q (`fe33f02c3c6`, prepared lines without the styles cache) implemented and pushed. Amendment Q is IMPLEMENTED (2026-10-12, `77b274c`; acceptance partial); the P-2 benchmark passes for all seven fixtures. Parent C1b spec stays APPROVED. Production keeps rows mode; 28 adapters disabled. Headless I7 (p95 1.2-1.5 ms) and 30 s CPU measured 2026-10-12; live-tty paint and input latency unmeasured

The user authorized C1a implementation, handover update, and push on 2026-10-11.
C1b is APPROVED at 2026-10-11T07:15:34Z. C2 remains DRAFT and is deferred (2026-10-12).
The user authorizes C1b implementation, handover update, and push on 2026-10-11.
Real adapters remain disabled until the C1b conversion benchmark passes.
C1b stays APPROVED with partial implementation and failed acceptance. Its
maximum-frame mounted benchmark reports p95 36.96838 ms against 2 ms.
Baseline: 591 passed, 3 failed, 0 skipped. Verification: 604 passed, the same
3 failed, 0 skipped. All 13 named C1b tests pass. Portable evidence:
`docs/animation-workers-c1b.md` and its linked JSON record. A separate approved
C1a limit amendment is the next step; do not enable adapters from the smaller
diagnostic fixture. No third combined run occurs. Live CPU and latency remain
unmeasured.

The following paragraph retains C1a verification evidence.
The C1a baseline reports 519 passed and 2 failed. The broader verification
reports 536 passed and 26 failed. Corrective individual runs pass all 15 C1a
tests and three invariant tests. Twelve extra app failures reproduce on
unchanged code. Two baseline failures remain. No third combined run occurs.
Portable evidence: `docs/animation-workers-c1a.md` and its linked JSON record.
Detailed logs: `~/.hermes/c1a-verification/`. Live CPU and latency are unmeasured.

## Outcome and evidence limits

Frame B uses one bounded frame owner for projection, status, decoration, and
combined dirty refresh. The baseline reports 741 passed, 31 failed, 0 skipped.
The broader verification reports 914 passed, 52 failed, 0 skipped. All 23 named
spec tests and six extra regressions pass. Corrective single tests verify the
new deterministic failures. A mounted bridge timeout passes its first rerun.
Ten additional owner failures reproduce on unchanged code. No third complete
pass runs. Existing failures remain. Manual 30-second CPU and latency targets
are unmeasured in full and reduced motion. Portable evidence and the complete
timer inventory are `docs/frame-scheduling-b.md` and its linked JSON record.

The following paragraphs retain Stream isolation A evidence.

Stream isolation A separates reader callbacks from archive admission and UI
projection. Its baseline reports 529 passed, 0 failed, and 32 skipped. The complete
verification pass reports 554 passed, 9 failed, and 32 skipped. Eight deterministic
failures pass after corrective single-test runs. The viewport overlap failure
passes on its first rerun and remains recorded as intermittent. No third complete
pass runs. All 29 named spec tests pass in the verification pass. Seven additional
regressions cover live-consumer charges, pipe pressure, real Textual context,
legacy transitions, stale readers, and completion after turn end. Detailed evidence
is `docs/stream-isolation-a.md` and its JSON record. The 32 skipped resource cases
remain opt-in. Live proxy replay and the closing peer remain unverified.

The following paragraphs retain earlier Output-history C evidence.

Output-history C adds archive navigation, immutable copy/export snapshots,
compression cutoff lineage, session-transition gates, and native history dialogs.
The shared mode is `windowed`; explicit `legacy` and `paged` preserve rollback.
The final resource matrix passes 32 cases and 6,400 movements after committed-prefix
recovery and cutoff row-geometry fixes. Maximum p95 is 301.04 ms warm and
677.84 ms cold, within the policy targets. Output-history C is IMPLEMENTED.

The targeted final pass reports 666 passed, 34 failed, and 32 skipped. Of those
failures, 24 match baseline failures. All 10 new failures pass after corrective
single-test runs. Two additional complete-path cases and legacy resume pass after
session chrome moves to `SessionsService`. A third targeted suite does not run.
Portable evidence is `docs/output-history-c.md` and its linked JSON records.
Unrelated existing `AGENTS.md` changes stay outside this implementation commit.

TRC-1 through TRC-3 and terminal parsing remain IMPLEMENTED. Earlier pipeline
A/B/C drafts remain unchanged. The earlier broad baseline was interrupted by
logout and reboot. The restored test safety guard remains active.

The user reports UI-thread CPU of 2.99 seconds over three seconds and about
60 KB of unread HTTPS data across three checks. Without UI callbacks, the same
proxy delivered 698 tool-call chunks in 19.18 seconds with valid arguments and
normal completion. Prior source inspection confirms synchronous per-chunk UI
calls and an additional transcript-admission wait. These support slow consumption.
The component closing the connection remains unverified. Live stack inspection
was denied in the earlier diagnostic task. Do not claim a confirmed closing peer.

`HERMES_REDUCED_MOTION=1 hermes` is temporary relief supplied by the diagnostic.
No configuration change was made. Raised timeouts do not remove UI blocking.

## Read first and resume safely

Read current project instructions before acting. This handover is execution
state, not approval to implement a DRAFT or permission to bypass project rules.

1. Read this handover and the applicable `AGENTS.md` files.
2. Check current branch, HEAD, and working-tree changes. Preserve unrelated work.
3. Read the status header and relevant issues of the next owning spec.
4. Confirm existing implementation and evidence; a header alone does not prove
   that current source meets the spec.
5. If the next spec remains DRAFT, obtain approval before implementation.
6. Define the step's success checks and follow the project's testing workflow.
7. Update this handover after the step, before another milestone or transfer.

Use Textual only. Do not use the inherited Ink launcher for acceptance evidence.
Read `docs/concept.md` before tool-rendering changes. Keep each requirement in
its owning spec. Do not silently change approved archive specs or concept rules.
Do not spawn subagents unless the current user turn explicitly authorizes them.

## Spec status and recommended order

The table records spec status. Read each spec header again before work.
Output-history A/B report IMPLEMENTED. The current C targeted pass includes their archive owners.
Output-history C is IMPLEMENTED; final resource acceptance and corrective single tests pass.

| Order | Spec | Header | Work boundary |
| --- | --- | --- | --- |
| Existing base | [Output-history A](2026-10-09-output-history-A-store-replay-spec.md) | IMPLEMENTED | Capture, archive receipts, replay, recovery, and shutdown |
| 1 | [Tool-result classification](2026-10-10-a-tool-result-classification-spec.md) | IMPLEMENTED | Correct shared execution outcomes |
| 2 | [Terminal parsing](2026-10-10-b-terminal-result-parsing-spec.md) | IMPLEMENTED | Correct empty/malformed completion payloads |
| 3 | [Output-history B](2026-10-09-output-history-B-window-resources-spec.md) | IMPLEMENTED | Shared resource policy and viewport window |
| 4 | [Output-history C](2026-10-09-output-history-C-navigation-sessions-spec.md) | IMPLEMENTED | Session gates, navigation, copy, and committed snapshots |
| 5 | [Stream isolation A](2026-10-10-textual-stream-isolation-spec-A.md) | IMPLEMENTED | Nonwaiting reader delivery and archive/session integration |
| 6 | [Frame pipeline B](2026-10-10-textual-frame-pipeline-spec-B.md) | IMPLEMENTED | Shared cadence, visibility, batching, and aggregate budgets |
| 7 | [Animation workers C1a](2026-10-10-textual-animation-workers-spec-C.md) | IMPLEMENTED | Compute pool, commands, eligibility, `_tick` contract (15 tests); real adapters disabled |
| 8 | [Animation workers C1b](2026-10-11-textual-animation-workers-spec-C1b.md) | APPROVED | Frame publication, memory limits, owner lifecycle, failure counting (13 tests); publication/lifecycle code verified; rows-mode conversion acceptance failed; amendment P (12 tests) implemented at `98c76ed3650`, direct gate failed on I6r; amendment Q ([spec](2026-10-11-c1b-amendment-Q-direct-render-lines.md), 4 tests) IMPLEMENTED 2026-10-12, direct gate passes |
| 9 | [Animation workers C2](2026-10-11-textual-animation-workers-spec-C2.md) | DRAFT (deferred 2026-10-12) | Timeout, crash recovery, shutdown deadline (5 tests); depends on C1a and C1b; deferred by the user |
| Independent | [Web extraction budget](2026-10-10-web-extraction-budget-spec.md) | IMPLEMENTED | Auxiliary request planning and bounded retries |

Distinguish the output-history A/B/C series from the Textual pipeline A/B/C series
in every report. Classification and terminal parsing can proceed independently;
the table gives the recommended integration order. Web budgeting is independent.

Output-history C, Stream isolation A, Frame pipeline B, and animation C1a are
IMPLEMENTED. C1a acceptance remains partial because the combined pass retains
existing failures. C1b is approved with partial implementation and failed conversion acceptance. C2 is DRAFT and deferred by the user (2026-10-12), with the rest of the animation-worker series. Preserve the
completed archive barriers, operation tokens, cutoff lineage, and cancellation
accounting.

## Integration requirements to preserve

The owning specs contain the exact rules and tests. The following pointers name
boundaries that can be lost during implementation.

- OH-A2/OH-A3 own archive sequence, receipts, source selection, failure recovery,
  and one writer. Stream delivery sequence is local handoff order only.
- SI-2 preserves archive-worker backpressure. Reader handoff never waits for
  capacity; explicit required overflow interrupts and records incomplete capture.
  Handoff acceptance is volatile and must not be reported as a durable receipt.
- OH-B owns `TranscriptPolicy` and resident accounting. Stream A reuses that
  owner and proposes only the additional event-count field. Do not create a
  second independent payload budget or serializer.
- TERM-PARSE owns `[]` versus `None`, `use_stream`, warnings, and raw-source
  retention. Queued completion must preserve those values and source selection.
- TRC owns resolved `is_error`. Ingress transports the value; historical replay
  keeps recorded outcomes and never reclassifies old payloads.
- OH-C3 owns session transitions. SI-4 includes accepted handoff content in its
  drain and barrier. Intentional preflight and child-binding waits stay on control
  workers; per-chunk submission stays nonwaiting.
- OH-C2 owns committed copy/export cutoffs. Pending ingress and later commits
  do not widen an already frozen snapshot.
- OH-C1 owns exact locators, selected revisions, layout completion, and focus.
  Frame batching must preserve those boundaries.
- Every delayed delivery or compute result checks session ID and generation.
  Successful switches invalidate old optional work; same-session resume is a no-op.
- Optional animation workers never participate in archive barriers or storage
  Retry. Historical reveal remains passive and starts no engines.

## Current verification and deferred work

The animation-worker series names 33 tests: C1a 15, C1b 13, C2 5.
All 15 C1a tests pass individually in prior evidence. All 13 C1b tests now
pass individually. C2 tests remain proposed. C1b approval resolves the
aggregate-bound wording: 64 x 256 KiB equals 16 MiB.
C2 must amend `test_spawn_failure_moves_owner_to_static_uncounted` for its crash
rules. Runtime adapters stay disabled because C1b maximum-frame conversion
acceptance failed. Every real adapter has per-key parity evidence; runtime
eligibility still requires the conversion gate.

Web extraction budget is IMPLEMENTED in `ff3a6b293e7`; C1a push also includes that existing local commit.
Its [implementation record](2026-10-10-web-extraction-budget-spec.md#implementation-record)
owns exact commands and evidence under `~/.hermes/web-budget-verification/`.
All 85 web tests and 21 named individual tests pass, without skips.
Broad baseline: 25,630 passed, 162 failed, 13 errors, 73 skipped.
Broad verification: 25,654 passed, 159 failed, 13 errors, 73 skipped.
The sole new vision failure passes its first isolated rerun.
Both broad runs exclude the whole-TUI tree, integration, and end-to-end tests.
Existing failures and skips remain; live provider validation is unverified.

Use the owning spec's targeted Textual commands. Do not run the whole
`tests/tui/` tree. Preserve baseline failures, skipped cases, and evidence limits.
No third combined run occurs without approval. C1a uses corrective single-test
runs. The whole TUI suite and npm checks are skipped by the project workflow.
C1a skill notes and memory mirrors are updated. Push is authorized for this task. Re-check branch, HEAD, and working tree before edits.
The earlier uncommitted turn-beacon changes are no longer current: the present
working tree is clean. Do not infer permission to alter unrelated code.

## Handover maintenance

Update this file after each completed step, before ending or transferring work.
Keep current state, evidence links, unresolved limits, and the active loop log.
Prune superseded checkpoints; retain evidence in each owning document.
Use UTC RFC 3339 timestamps. Store no secrets, raw arguments, or personal data.
Record scope, completed work, verification, state, remaining issues, and next action.

## Current implementation checkpoint

### 2026-10-11T07:06:34Z — C1a verification and finalization

Scope: C1a compute pool and tick contract only.
Completed: controller, command schemas, bounded queues, worker engine ownership,
fade split, eligibility changes, session recreation, and app accessor. All real
adapters stay disabled. Updated C1a status, skills, portable evidence, and memory.
Verification: all 15 named C1a tests and three corrected invariant tests pass
individually. Real spawn tests pass. Twelve extra app failures reproduce on the
unchanged base. Baseline and verification counts are above. No third combined run.
State: C1a IMPLEMENTED, acceptance partial; C1b/C2 DRAFT.
Remaining: C1b/C2 review and implementation on request. Live CPU and latency
remain unmeasured.
Next at this historical checkpoint: review C1b on request.
Hygiene: no relevant user-authored Codex skill exists; those writes are skipped.
Feedback and user memory writes are skipped because no new preference is given.

### 2026-10-11T07:08:51Z — C1a commit and push complete

Committed C1a as `6fe1a5a7810b9f3d8ad2c06a24246f4701c5f835` and pushed `feat/textual-migration` to `private`.
The remote-tracking revision equals HEAD. `git status --short` is empty.
The push also includes the existing web-budget commit `ff3a6b293e7`.
C1a stays IMPLEMENTED with partial acceptance. C1b/C2 remain DRAFT.
All real adapters remain disabled. Portable evidence and logs are retained.
No third combined test run occurs. Whole-TUI, live CPU/latency, and series load
checks remain outside the verified C1a evidence.

### 2026-10-11T07:25:44Z — C1b publication and lifecycle checkpoint

Scope: approved C1b only; C2 remains DRAFT.
Completed: shared pure row calculations, validation, dispatch reservations,
logical memory ledger, UI publication, owner lifecycle, and process-death
isolation. Added all 13 named tests and a mounted conversion benchmark harness.
Verification: baseline 591 passed, 3 failed, 0 skipped. All 13 named tests pass
individually after correcting the memory fixture. Real process-crash coverage
passes. Benchmark and complete targeted verification remain pending.
State: C1b APPROVED, implementation partial; real adapters remain disabled.
Next: complete conversion benchmark, run one targeted verification, update
skills and memory, commit, and push to private/feat/textual-migration.

### 2026-10-11T07:29:27Z — C1b verification and acceptance gate

Completed: all 13 named tests pass individually and in combined verification.
Real spawn, process-crash isolation, and app shutdown ordering pass.
Verification: 604 passed, 3 failed, 0 skipped; all failures match baseline.
The mounted maximum-frame conversion has p95 36.96838 ms
against 2 ms. Acceptance is failed. Real adapters remain disabled; C1b cannot
be marked IMPLEMENTED under its completion rule. No policy limit changes.
A 200-run, 4,400-byte diagnostic records p95 0.45678 ms.
Recommend a separately approved C1a limit amendment, followed by exact-ceiling
benchmark and real-geometry checks. C2 remains DRAFT.
Evidence: `docs/animation-workers-c1b.md` and linked JSON. Live CPU/latency and
series load checks remain unmeasured. No third combined run occurs.
Next: finish required skill/memory updates, commit, and push the gated work.

### 2026-10-11T07:32:19Z — C1b commit and push complete

Committed gated C1b work as `946c6d9d96e207912dfef834effb3acea969338a` and pushed
`feat/textual-migration` to `private`. Remote-tracking revision equals HEAD;
working tree is clean. The external owning spec and this handover are updated.
C1b remains APPROVED, implementation partial, acceptance failed. Every real
adapter stays disabled. C2 remains DRAFT and unchanged.

All 13 named tests pass. Verification has 604 passes and the same three
baseline failures, with no skips. Benchmark p95 is 36.96838 ms against 2 ms.
No third combined run, whole-TUI suite, live CPU/latency, or C2 series checks run.
Next: separately review and approve lower C1a result limits, then remeasure
the exact ceiling and review real overlay geometry before enabling adapters.

Hygiene: TUI skill notes and the matching frame reference are updated;
unrelated source/repository skill differences are preserved. Reference memories
and the three project-memory pointers are updated. User-authored Codex skill,
project-fact memory, feedback memory, and user memory writes are skipped:
no qualifying additional knowledge exists beyond the recorded evidence.
Work size: 24 files read for the spec, owners, tests, and evidence; 48 files
written, including 24 verification logs and benchmark artifacts.

### 2026-10-11T18:55:00Z — C1b amendment P implemented; acceptance failed

The user approved amendment P and its eight decisions and gave the instruction
to implement. Commit `98c76ed3650` (not pushed) adds prepared mode behind
`publication="strips"`, the geometry charges, the P-4 `perlin_flow` fix, 12
tests, and the rewritten benchmark. Baseline: 671 passed, 3 failed.
Verification: 739 passed, the same 3 failed. Ordinary-subscriber runs pass for
all six dense fixtures (I6 p95 at most 0.652 ms). The direct gate fails for six
of seven fixtures on `render_lines` (I6 + I6r p95 3.089 ms to 10.876 ms against
2 ms). Details: the "Amendment implementation record" of the C1b spec and
`docs/animation-workers-c1b.md`. Logs: `~/.hermes/c1b-verification/amendment-p/`.
Next: the user decides how to reduce I6r; that needs a new approved spec
change. Do not enable adapters and do not switch the default mode. This
checkpoint replaces the earlier "lower C1a result limits" next step.

### 2026-10-12 — Frame B amendment GC implemented; local benchmark passes

Frame B now excludes garbage-collection time (any thread) from a decoration callback's overrun (`2e78ad5`, record `c73ab82a80b`). The cloud session reports 775 passed on 15 targeted files, the same 3 failures (crossfade, SDF bake log, IL-8), ruff count 39. Local result: three benchmark runs at `c73ab82a80b` all `accepted: true` with 0 suspensions. Adapters stay disabled. Next: the user approves or rejects the C1a limit values. If a suspension appears later, find its non-collection cause (a reviewer saw one 4.2 ms overrun in the cloud).

Approval 2026-10-12: the user approved the C1a limit values (unchanged from the implementation). This closes the limit part of the adapter gate only. Adapters stay disabled; C2 is DRAFT; live-tty latency and CPU are unmeasured. Next: C2 or the live-tty measurements.

### 2026-10-12 — Animation-worker series deferred

The user deferred the animation-worker series. Reason: the Drawbraille engines are optional decoration, and the user can turn them off if they cause problems. The worker system serves only those engines (`drawbraille_overlay.py` is the one consumer), and all 28 adapters are disabled.

State: C1a is `Status: IMPLEMENTED` (set 2026-10-12 by user decision) and C1b keeps `Status: APPROVED`; both carry a `Deferred` header line; their implemented code stays in place. C2 keeps `Status: DRAFT` with a `Deferred` header line. The C2 review loop stopped at 10 passes without convergence, and the pass-10 fixes are unreviewed.

Deferred work: C2 review and implementation, adapter enabling, the C1b conversion acceptance (I6r), and live-tty latency and CPU measurements for workers. This checkpoint replaces the earlier "Next: C2 or the live-tty measurements" step. Next: none for this series unless the user reopens it.
