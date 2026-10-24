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
| [CHROME host](2026-10-24-chrome-motion-demo-host-spec.md) | CMD-1 through CMD-3; opt-in mode, phase scenes, policy, isolation, and terminal checks | SDE-T4; approval blockers CMD-O1/CMD-O2 | 10 |
| [Thinking preview](2026-10-24-thinking-motion-demo-spec.md) | TMD-1/TMD-2; production widget, modes, chroma, and retirement | CMD-T3; approval blocker TMD-O1 | 6 |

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

Resolve the children's approval blockers before approving either child.
After approval and explicit implementation authority, complete SDE-T4,
then CMD-T1 through CMD-T3. Add TMD-T1/TMD-T2 after CMD-T3. Each child owns
its execution table; this index duplicates no task list.

## Open findings and verification

CMD-O1 concerns known motion-policy drift. CMD-O2 concerns the standalone
host's production-service dependencies. TMD-O1 concerns policy denial and
static thinking labels. Each child states the required resolution.
These findings block approval; the split does not resolve them.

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
