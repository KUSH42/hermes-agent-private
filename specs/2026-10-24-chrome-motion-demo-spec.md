# CHROME motion demo: specification index

**Status:** APPROVED
**Implementation:** partial (host and report complete; thinking not started)
**Acceptance:** partial
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `d70e3c229a27bf32fd2313358315730871fb3d3e`
**Concept owners:** [Motion](../docs/motion-concept.md), CHROME owners,
design voice, M-1 through M-5, M-7, and M-9
**Addresses:** CHROME preview gaps identified on 2026-10-24

## Summary

Draft an optional CHROME preview alongside the existing streaming demo.
Show production nameplate, spinner, status, and thinking surfaces without
connecting a model or starting a Hermes session. This index owns discovery
and child order. The children own behavior, tasks, and acceptance.

## Scope and split

The host and thinking preview need separate acceptance. The host owns app
state, policy, clock, and nameplate/spinner/status coordination. Thinking
adds activation, delayed removal, mode resolution, and chroma verification.
Its integration can be removed while retaining the host. Splitting starts
no review loop and authorizes no implementation.

| Child | Scope and requirement owner | Dependency | Estimated test functions |
| --- | --- | --- | ---: |
| [CHROME host](2026-10-24-chrome-motion-demo-host-spec.md) | CMD-1 through CMD-3; opt-in mode, phase scenes, policy controls, isolation, retirement, and terminal checks | SDE-T4; observational scope and host dependency map | 11 |
| [Policy report](2026-10-24-chrome-motion-demo-report-spec.md) | CMR-1; report rows, recorders, compliance rules, and display | CMD-T3; host observational scope | 1 |
| [Thinking preview](2026-10-24-thinking-motion-demo-spec.md) | TMD-1/TMD-2; production widget, modes, chroma, and retirement | CMD-T4; observational mode and replacement contracts | 6 |

## Shared owners and boundaries

Motion concept CHROME owners and M-1/M-2/M-3 retain widget ownership,
policy, and scheduling. M-4 retains overlay trigger vocabulary; the demo
uses the existing app `Phase` enum without adding a phase or overlay event.
M-5/M-7 retain skin and interpolation contracts. M-9 retains layout rules.
The host child owns only the proposed demo integration contract. It adds
no shared production vocabulary, so no concept amendment is proposed.

The [STREAM demo](2026-10-24-stream-effects-demo-spec.md) retains arrival,
reveal, finish, export, and continuous-preview behavior. CMD-1 owns its
conditional real-time controls while CHROME is enabled. The
[library](2026-10-24-stream-presentation-library-spec.md) retains its API
and archive migration. These drafts change neither library requirements
nor its APPROVED status. They reuse the same demo caller.

TTE banners, overlay engines, tool-block motion, gateway, Ink, provider
connections, and production motion repairs remain outside these children.
Exhaustive STREAM-effect integration coverage remains outside this CHROME
draft; the existing SDE/SPL criteria still use representative finite effects.

## Implementation order

Complete focused review of both children before approving the index.
After approval and explicit implementation authority, complete SDE-T4,
then CMD-T1 through CMD-T3, CMR-T1, and CMD-T4. Add TMD-T1/TMD-T2 after
CMD-T4. Each child owns
its execution table; this index duplicates no task list.

## Open findings and verification

The user selects observational scope on 2026-10-24: show and report
production policy failures. CMR-1 in the report child owns reporting; the host dependency map
resolves CMD-O2. TMD-1/TMD-2 define mode observations and replacement.
The [policy repair follow-up](2026-10-24-chrome-motion-policy-repair-spec.md)
owns separately proposed production work. Those DRAFT repairs do not block
observational demo approval. The motion concept remains unchanged.

Drafting provides document evidence only. All runtime criteria remain
unverified. No production, test, concept, or skill implementation changes
are authorized by this index. Review and implementation need separate
requests.

## Draft evidence and hygiene

Document checks at `2026-10-24T04:24:50Z` use Python 3.13.11 on Linux at
`42068ba82d7a72167031f34aafe2c98b59206818` plus these document changes.
Source inspection starts at the header revision; the intervening commit
changes only the unrelated agent-CLI evaluation plan. Source locations in
these drafts therefore retain their inspected meaning.

The check resolves 13 local links in the three new documents, matches all
11 criterion/evidence pairs, counts 16 unique test names and five pending
task IDs, and checks catalog and follow-up links. All three headers remain
DRAFT, not-started implementation, and unverified acceptance. The motion
concept, chroma owner, and APPROVED library have no diff. Whitespace checks
pass. These are document checks, not a formal review or runtime acceptance.

Pytest baseline, individual tests, final tests, and PTY checks are skipped
because this task drafts specifications without changing executable code.
The named runtime tests remain future work, including the three proposed
demo test files. No dependency or test framework is added.

Skill updates are skipped because no API or TUI behavior is implemented.
Project, feedback, user, and reference memory updates are skipped because
the drafts and git history retain the findings and proposed decisions;
this task adds no fact that requires a separate memory owner.

## Review loop — 2026-10-24

The user authorizes review of this index and both children. STREAM and
production owners are read-only references. No implementation is authorized.
Each pass uses a fresh reviewer and returns findings only. Fix HIGH before
MEDIUM before LOW; stop at zero findings or the ten-pass initial limit.
Apply the repository's narrowed-review rule if the finding trend requires it.
Unresolved behavior or ownership keeps the affected specs DRAFT.

| Review task | Owner | Dependency | Scope | State | Verification | Evidence and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMD-R1 | Both children's open decisions and acceptance criteria | User review request; continuation on 2026-10-24 | Review and correct the three documents within the pass limit. | complete | Fresh reviewers find zero unresolved issues, or record the stop condition. | Pass 6 finds zero HIGH, MEDIUM, or LOW issues in the last fix and shared contracts. All prior findings fixed; none rejected. Three demo specs APPROVED; implementation not started; runtime acceptance unverified. |
| CMD-R2 | Document integrity | Pass 6 snapshot | Check links, criterion/evidence coverage, task IDs, and scope; commit the reviewed documents. | complete | Local links resolve, every criterion has an evidence row, and the task diff contains no executable changes. | Final Python check passes: three APPROVED headers, 17 local links, 11 unverified criterion/evidence pairs, 16 unique test names, five implementation tasks. Whitespace passes; this commit records the reviewed snapshot. Runtime checks skipped: documents only. |

| Pass | HIGH | MEDIUM | LOW | Disposition | Lines after fixes: index / host / thinking |
| --- | ---: | ---: | ---: | --- | --- |
| 1 | 6 | 0 | 0 | Fixed all six: observational decision; dependency map; Auto resize replacement; rapid re-entry removal; early-output removal; restarting-control eligibility. None rejected. | 116 / 351 / 236 |
| 2 | 0 | 2 | 0 | Both findings remain open at the user's stop; none rejected. No pass 3. | 167 / 351 / 236 |
| 3 | 1 | 0 | 0 | Both pass-2 findings resolved. Fixed host/thinking retirement conflict: separate thinking identity, preserve active STREAM arrivals, assert later units survive. None rejected. | 193 / 361 / 254 |
| 4 | 1 | 0 | 0 | Fixed automatic-Idle retirement conflict: CMD-2 owns explicit scene departure and preserves finish/preview callbacks at automatic Idle. None rejected. | 204 / 365 / 254 |
| 5 | 1 | 0 | 0 | Fixed OFF retirement: remove never-active widgets directly; guard deactivation; assert OFF-to-Idle/Tool creates no delayed work or row. None rejected. | 217 / 365 / 263 |
| 6 | 0 | 0 | 0 | Narrowed review of the pass-5 fix and shared contracts finds zero issues. All previous findings fixed; none rejected. Stop and approve the three demo specs. | 247 / 365 / 263 |

## Historical handover — stopped after pass 2

The user requests handover and explicitly says no pass 3 on 2026-10-24.
Two initial passes have run; the loop has not reached zero findings.
Keep all three demo headers DRAFT, implementation not started, acceptance
unverified. Start no further review until the user requests it.

The next session must address these pass-2 findings before another review.
The continuation below records their resolution; this table preserves the
stopped snapshot.

| Finding | Severity / owner | Evidence | Exact pending fix |
| --- | --- | --- | --- |
| CMD-RF2-1 | MEDIUM; host CMD-3 | Host lines 238 onward require a real channel/tier for every surface. Status streaming subscribes without either (`widgets/status_bar.py:792–805`; motion D-8). | Define absent channel/tier as `not declared` and absent start gate as `not called`. Keep real subscription/output observations. Report missing admission as a production violation; add this case to CMD-3-AC1. |
| CMD-RF2-2 | MEDIUM; thinking TMD-2 | Forced removal cancels delayed `_do_hide`. `ThinkingWidget.activate` adds app class `thinking-active` (`thinking.py:922`); `_do_hide` clears it (`:971`); `on_unmount` does not (`:581–596`). | After awaited removal, make the demo host clear `thinking-active` when no active thinking widget remains. Cover Reasoning to OFF and early Streaming handoff. Change no production code. |

Pass 1 fixes the six reported HIGH findings. The two MEDIUM findings above
remain unfixed at handover. Pass 2 covers the full revised
demo scope and shared contracts. No finding-trend narrowing applies yet.
After explicit continuation, preserve this pass history and apply the
repository continuation limits; do not reset the initial pass count.

The separate [production repair index](2026-10-24-chrome-motion-policy-repair-spec.md)
and its four children are drafts requested during this task. They have not
received a formal review. Shared accounting API/arbitration, spinner tier,
and idle-beat policy decisions remain open in their named owners. Those
follow-ups authorize no code or concept edits and do not block observational
demo approval once its own findings resolve.

Document evidence uses Linux and the repository Python interpreter at
`211ca096daf9781a12fa6cfd99bb2771f2a18c8d` plus these eight document changes.
That commit lands concurrently during review; it contains the pre-existing
STREAM implementation work, not this task's changes. Existing source
citations retain their named baseline; the host dependency map and pass-2
findings use inspected current source. Whitespace and local-link checks
provide document integrity only. Runtime acceptance remains unverified.

Pytest baseline, individual tests, final tests, and real-PTY checks are
skipped because no executable file changes. Skill maintenance is skipped:
this task adds proposed contracts, not reusable implemented APIs or behavior.
Project/feedback/user/reference memory writes are skipped: the specs and
this handover retain the decisions, source findings, and next actions;
no additional durable fact needs another owner. No dependency is added.

Final document checks pass on 2026-10-24: eight DRAFT headers, 34 local links,
16 criterion/evidence pairs, and whitespace. All eight existing follow-up
test targets exist. Tests are not executed. File accounting for this session:
30 unique files read and eight written; source tracing and dependency-map
verification explain reads beyond twice the two handover/index links in the
final response. The 25 existing review files and five new follow-up drafts
supply that count. No production, test, concept, or skill file is written.

## Continuation — 2026-10-24

The user requests continuation after the pass-2 handover. Two initial
passes remain counted. This request permits at most five additional passes,
numbered 3 through 7; stop earlier at zero unresolved findings. Each pass
uses a fresh reviewer without inherited conversation context.

Before pass 3, CMD-RF2-1 is fixed in host CMD-3 and CMD-3-AC1: report absent
admission metadata and missing start gates while retaining real observations.
CMD-RF2-2 is fixed in thinking TMD-2 and TMD-2-AC1: clear the demo app class
after awaited removal when no active thinking widget remains. No production
repair or concept change is included. Both changes need fresh review;
all runtime acceptance remains unverified.

Pass 3 reviews the full demo scope and shared contracts. Its one HIGH
finding, CMD-RF3-1, identifies a conflict between host dependency-map row 8
and TMD-2's first-unit removal. The fix limits row 8's arrival stopping to
host retirement or leaving Streaming and gives thinking callbacks a separate
identity. TMD-2-AC1 and its handoff test require later units from the active
STREAM run after thinking removal. Pass 4 verifies the revised integration.
The finding count falls from six in pass 1 to one in pass 3, so review
narrowing does not apply. No finding is rejected.

Pass 4 finds one HIGH issue, CMD-RF4-1: dependency-map row 8 and CMD-2's
departure wording conflict with automatic Idle preservation. CMD-2 now owns
scene retirement in one place and distinguishes explicit scene selection
from automatic reveal completion. CMD-2-AC2 requires unchanged generation
and continued finish/preview paint at automatic Idle. Pass 5 reviews this
fix and shared integration. The count remains one, centred on the shared
retirement boundary; the existing host/thinking split already isolates the
scopes. Another split would duplicate that host-owned contract rather than
resolve the wording conflict. No finding is rejected.

Pass 5 finds one HIGH issue, CMD-RF5-1: unconditional deactivation of an
OFF widget schedules production hiding and creates a reserved row. TMD-2
now guards deactivation through production classes and directly removes
never-active widgets. TMD-2-AC1 adds OFF-to-Idle/Tool assertions for the
existing mode/lifecycle tests. No finding is rejected.

Pass 5's count equals pass 3's count. Apply the finding-trend rule to later
passes: review the last fix diff plus shared contracts, stop at no HIGH or
MEDIUM findings, and fix any LOW findings without another pass. This
retirement issue belongs to the existing thinking child; no further split
resolves it. Passes 6 and 7 remain available within this continuation.

Pass 6 returns zero HIGH, MEDIUM, and LOW findings. It verifies the OFF
removal guard against production lifecycle behavior and the shared
retirement and STREAM completion contracts. The loop stops after four
continuation passes, numbered 3 through 6; no pass 7 runs. All prior
findings are fixed; none are rejected. The three demo specs are APPROVED,
implementation remains not started, and acceptance remains unverified.
Production repair drafts remain outside this review.

### Continuation evidence and hygiene

Review uses Linux at `0672b4e0bcf` plus the three demo document changes.
The inline Python document check passes at `2026-10-24T05:24:21Z` with
Python 3.13.11: three APPROVED headers, 17 local links, eleven unverified
criterion/evidence pairs, sixteen unique test names, and five implementation
task IDs. `git diff --check` passes. The final diff contains only the three
demo specs. These checks establish document integrity only; all eleven
runtime criteria remain unverified.

Pytest baseline, individual tests, final tests, and real-PTY checks are
skipped because no executable file changes. No dependency is added. Skill
maintenance is skipped because no API or TUI behavior is implemented.
Project, feedback, user, and reference memory writes are skipped: the
specs and git history retain these contract fixes and review evidence;
no additional durable fact needs another owner. Only the three demo specs
change; production, tests, concepts, repair drafts, and skills have no diff.

Continuation accounting: thirteen unique files read and three written.
Extra reads verify shared contracts and production lifecycle paths.

## CMD-3 amendment review — 2026-10-24

Before CMD-T3, the user approves a CMD-3 amendment and a review loop on it.
The amendment returns the host child to DRAFT. The host defines the budget
input, layout and keys, preview replacement, the hidden screen, the failure
guard, and the tmux procedure. It also adds dependency-map row 9
(`_HermesScreen`) and the Idle start scene from CMD-T2 evidence. After pass
A2, the report rows, recorders, and compliance rules belong to the new
report child (CMR-1), which is in review scope. This index and the
thinking child change only if a finding requires it.

This is a new review request, so the initial limit of ten passes applies;
passes are numbered A1 onward. Each pass uses a fresh reviewer without
inherited context and reviews the amended CMD-3, row 9, the CMD-2 start
scene, the report child, and the contracts they share with CMD-1, CMD-2,
and the thinking child. Fix HIGH before MEDIUM before LOW. No
implementation is authorized until the host and report children are
APPROVED.

| Review task | Owner | Dependency | Scope | State | Verification | Evidence and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMD-R3 | Host CMD-3 amendment | User approval on 2026-10-24; continuation after A5 | Review and correct the amendment within the pass limit. | complete | Apply the narrowed-review stop rule: no HIGH or MEDIUM finding; fix LOW findings without another pass. | A7 finds zero HIGH, MEDIUM, or LOW issues in the A6 fix diff plus shared contracts. All prior findings fixed; none rejected. The host, report, and index are APPROVED. Runtime acceptance remains unverified; no implementation starts in this review task. |

| Pass | HIGH | MEDIUM | LOW | Disposition | Lines after fixes: host / report |
| --- | ---: | ---: | ---: | --- | --- |
| A1 | 6 | 12 | 5 | Fixed all 23; none rejected. HIGH fixes: guard keeps CMD-2 eligibility; rows assigned by callback name and per-channel registration; nameplate rows merged with ungated `_set_timer_rate` start; TMD-1 owns a thinking row; `h` and `p` state their STREAM and thinking retirement, and TMD-2 cites them; work evidence defined per row. Thinking child changes one sentence. | 504 |
| A2 | 10 | 13 | 7 | Fixed all 30; none rejected. Findings rose from 23 and centred on the report rules, so the report moved to the new [policy report child](2026-10-24-chrome-motion-demo-report-spec.md) (CMR-1). HIGH fixes: start gating by sequence instead of caller frames; records join rows by caller and callback; V1 to V6 rules with drift IDs; separate start-gate field; per-row samples; unmount snapshot before dispose; read-only owner counts; thinking row in CMR-1; modal hidden screen. | host 433, report 174 |
| A3 | 6 | 17 | 5 | Fixed all 28; none rejected. HIGH fixes: report states that `ReducedMotionChanged` reaches no widget; quit leaks compare against the mount baseline; V5 needs a live eligible handle; short forms fit the 36-column sidebar; CMD-T3 now holds layout and controls before CMR-T1, and CMD-T4 holds retirement and terminal checks; title motion compares styles and samples the glitch window. Thinking child and index follow the task split. | host 459, report 195 |
| A4 | 5 | 9 | 4 | Fixed all 18; none rejected. Narrowed to the A3 fix diff and shared contracts. HIGH fixes: status cadences join `cad` by the `sync_frame_status` caller; the `tick_spinner` cadence handle is the live handle of `spin`; the report child depends on CMD-T3; tmux case (c) compares with a headless mount driven by the same keys; a refused `p` disables every key except quit. | host 473, report 199 |
| A5 | 2 | 6 | 2 | Fixed all 10; none rejected; A6 reviews these fixes. HIGH fixes: hidden-screen queries resolve through `App.default_screen`, not `get_screen("_default")`; `_sync_label_timer` is a thinking start site with a gate. MEDIUM fixes: `subscribe` records hold the caller; `motion_allowed` records join `strm`; only `cad` has kind `status`; a refused `p` also disables widgets and has an AC2 step; the tmux headless comparisons fix scene, flags, keys, and compared fields. | host 477, report 199 |
| A6 | 0 | 1 | 0 | Fixed the repeated thinking-query classification; none rejected. `_sync_label_timer` appears in both start and tick queries, starts work only on a new `_label_timer`, and updates `gate` without a subscription. CMR-1-AC1 adds the denied-query sequence and rejects a false V1. A7 reviews this fix. | host 477, report 206 |
| A7 | 0 | 0 | 0 | Fresh narrowed review finds zero issues in the A6 fix diff plus shared contracts. Approve the host, report, and index; stop the loop. | host 477, report 206 |

The user resumes the loop after A5 on 2026-10-24. This continuation permits
up to five passes, A6 through A10, within the initial ten-pass limit.
A6 reviews `git diff 62eaacbef3d 7d2c6550a6e -- specs/` and shared
contracts through a fresh reviewer without inherited context. Source
inspection confirms `App.default_screen` query resolution and finds the
repeated thinking query above. All 26 local links resolve before the A6
fix. Runtime tests and acceptance remain unverified: only specs change.

A7 reviews `git diff 7d2c6550a6e -- specs/` before the approval metadata
changes. The fresh reviewer checks M-2, the thinking child, and the
production query and subscription paths. No unresolved finding remains.
Implementation order remains CMD-T3, CMR-T1, CMD-T4, then the thinking
child, after implementation authority. The earlier handover's A5 stop
record is historical; this section owns the current review state.

The final document check on `dev` at `7d2c6550a6e` plus these spec changes
uses Python 3 on Linux. It verifies three APPROVED headers with unverified
acceptance, 26 local link targets, and all eight criterion/evidence pairs.
`git diff --check` passes. Host and report line counts are 477 and 206.
The commit records this reviewed snapshot; these checks prove no runtime
acceptance.

Pytest baseline, individual tests, final tests, and PTY checks are skipped
because only specifications change. Skill updates are skipped because no
API or TUI behavior is implemented. Project, feedback, user, and reference
memory writes are skipped because the specs and git history retain these
facts; no separate durable fact or correction needs a memory owner.

## Implementation handover — 2026-10-24

The user authorizes implementation after A7. Host CMD-T3 is committed as
`453f0ce5c10`; CMR-T1 and CMD-T4 follow on `dev`. Their owning execution
tables record the results without another task list. Host and report code
and tests are complete. The final targeted set passes 164 tests, with no
skips. [Final evidence](chrome-motion-demo-verification/cmd-t4/SUMMARY.md)
records the 20 policy cases, synthetic V1–V6 checks, resource counts,
failure recovery, and 37 real-terminal captures.

Graphical-terminal glyph rendering remains unverified under CMD-3-AC3.
The thinking child remains not started; its implementation order follows
CMD-T4. The production policy repair drafts remain outside this work.
No push is authorized or performed. The index retains APPROVED status and
partial implementation/acceptance because its thinking child remains.
