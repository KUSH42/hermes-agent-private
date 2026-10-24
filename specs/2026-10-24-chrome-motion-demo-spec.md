# CHROME motion demo: specification index

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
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
| [CHROME host](2026-10-24-chrome-motion-demo-host-spec.md) | CMD-1 through CMD-3; opt-in mode, phase scenes, policy, isolation, and terminal checks | SDE-T4; observational scope and host dependency map | 10 |
| [Thinking preview](2026-10-24-thinking-motion-demo-spec.md) | TMD-1/TMD-2; production widget, modes, chroma, and retirement | CMD-T3; observational mode and replacement contracts | 6 |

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
then CMD-T1 through CMD-T3. Add TMD-T1/TMD-T2 after CMD-T3. Each child owns
its execution table; this index duplicates no task list.

## Open findings and verification

The user selects observational scope on 2026-10-24: show and report
production policy failures. CMD-3 owns reporting; the host dependency map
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
| CMD-R1 | Both children's open decisions and acceptance criteria | User review request | Review and correct the three documents within the pass limit. | pending | Fresh reviewers find zero unresolved issues, or record a user-requested stop. | User stops after pass 2; two MEDIUM findings remain. Resume only on explicit request. |
| CMD-R2 | Document integrity | Pass 2 snapshot | Check links, criterion/evidence coverage, task IDs, and scope; commit the DRAFT snapshot and handover. | complete | Local links resolve, every criterion has an evidence row, and the task diff contains no executable changes. | Python document check passes: eight DRAFT headers, 34 local links, 16 criterion/evidence pairs; whitespace check passes. Runtime checks skipped: documents only. |

| Pass | HIGH | MEDIUM | LOW | Disposition | Lines after fixes: index / host / thinking |
| --- | ---: | ---: | ---: | --- | --- |
| 1 | 6 | 0 | 0 | Fixed all six: observational decision; dependency map; Auto resize replacement; rapid re-entry removal; early-output removal; restarting-control eligibility. None rejected. | 116 / 351 / 236 |
| 2 | 0 | 2 | 0 | Both findings remain open at the user's stop; none rejected. No pass 3. | 167 / 351 / 236 |

## Handover — stopped after pass 2

The user requests handover and explicitly says no pass 3 on 2026-10-24.
Two initial passes have run; the loop has not reached zero findings.
Keep all three demo headers DRAFT, implementation not started, acceptance
unverified. Start no further review until the user requests it.

The next session must address these pass-2 findings before another review:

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
