# AOD verification handover — 2026-10-19

AOD remains APPROVED, partially implemented, and partially accepted. The
user requests a handover instead of approving the third AOD targeted run.
The corrected source remains uncommitted. THQ-D2 does not resume, THS stays
unstarted, and no push runs.

## Source and ownership

The source base is `65ba1e23ba043efbd5e89aa7dc37cad00453ae96` on `dev`.
The pending diff contains 18 production files and ten test files. Eight
test files gain permitted mock stubs during this session. The invariant
and thinking-label edits already exist at session start. No production
file changes during this session.

`handover-source-manifest.json` records every pending source and test hash.
All runtime hashes match the renewed PTC and ORD terminal checks. The two
modified report SVGs and unrelated untracked evidence remain untouched.

The owner is [the AOD spec](../../spec_archive_only_display.md).
PTC and ATM are IMPLEMENTED with acceptance passed. Commit `370b5d19463`
already contains AOD-2, AOD-3, and their regressions. The pending production
diff implements AOD-1. AOD-4 document work remains pending.

## Evidence and limits

The following results retain failures and skips. They do not establish
corrected-tree acceptance.

| Check | Result | Evidence |
| --- | --- | --- |
| Historical T3/T4 versus T1 | Its only added failing node is the expected red flag invariant | `historical-comparison.json` |
| Removal regressions before `370b5d19463` | Both fail for the removed route and method | `pre-removal-regressions.log` and `.xml` |
| Three acceptance regressions on pending production | 3 passed | `acceptance-focused.log` and `.xml` |
| Renewed 80-file HEAD reference | Interrupted: 1,746 passed, 128 failed, 7 errors, 16 skipped | `reference.log` and `.xml` |
| Initial 80-file pending discovery | Interrupted: 1,565 passed, 158 failed, 16 skipped | `pending.log` and `.xml` |
| Missing reference nodes | 20 passed | `reference-missing.log` and `.xml` |
| Completed 82-file discovery renewal | 1,867 passed, 113 failed, 15 errors, 16 skipped; 523.59 seconds | `final.xml`, `final.log.gz`, `final-journal/` |
| Corrected mock nodes | 50 parameterized nodes pass after 44 stub lines in eight files | `stub-changes.json`; [per-node table](../aod-1-test-changes.md) |
| Lifecycle/state-machine files | 45 and 60 passed | `changed-test_tool_call_lifecycle_regression-final.xml`, `changed-test_tool_call_state_machine.xml` |
| Corrected consumer files | 42 passed; five reference failures remain; no added failure | `consumer-files.xml` |
| New paging setup timeouts | All eight pass in isolation; 39.87 seconds | `paging-isolated.xml` |
| Same-content spacing failure | Fails on both HEAD and pending production in isolation | `spacing-reference.xml`, `spacing-isolated.xml` |
| Window/frame files in completed renewal | 77 passed | `final.xml` |
| Ruff and Vulture | No added diagnostics | `lint-comparison.json`; before/after text files |
| PTC terminal check | Startup, first-turn order, resume, escapes, and log checks pass at 120×40 | `ptc/live-result.json` and captures |
| ORD terminal check | 69 header captures; zero order violations at 160×48 | `ord/result.json` and captures |

The broad reference and pending runs stop after about 24 minutes without
complete results. The parent receives SIGINT, then remaining owned workers
receive SIGTERM. The reference export includes the new invariant, so its
expected failure is intentional. `comparison.json` retains missing nodes.

The completed discovery renewal is named `final` in its filenames. It
precedes the last two mock stubs and is **not final-tree acceptance**.
Its comparison has 11 added failing nodes: the reproduced HEAD spacing
failure, eight setup timeouts, and two mock consumer watchdog exits. The
two consumer cases pass after permitted stubs. The eight setup cases pass
serially. No spacing, paging, or production fix occurs.

The apparent `.py::` missing node in `final-comparison.json` represents an
empty-classname infrastructure record, not an omitted test. The per-node
journals retain watchdog identities.

## Timeout cause and test isolation

`tests/conftest.py::_timeout_handler` raises ordinary `TimeoutError`.
`IOService.consume_output` catches `Exception`. If a mock transcript makes
the consumer await a non-awaitable mock, recovery can spin without yielding
and can catch the repository timeout. Cancellation then cannot run.

The evidence-only `aod_watchdog.py` bounds the whole test protocol,
including teardown, with a process exit. The normal test timeout remains
unchanged. Per-node journals retain starts, outcomes, and watchdog exits.
`aod_watchdog_discovery.py` preserves the earlier plugin version. The current
version also records UTC timestamps. No production timeout changes occur.

Fresh file processes are proposed for the next AOD selection. Run files
serially. For the two consumer files, xdist can retain remaining tests after
a watchdog exits. Other files can use `-n 0`. Preserve all baseline failure
identities and report any incomplete nodes. Do not infer a product defect
from a setup timeout that passes in isolation.

## Decisions and next action

The user approves the AOD-3-AC2 exception for its required absence assertion.
The user also authorizes diagnosis and continuation after the spacing
finding. Both decisions occur on 2026-10-19 and are recorded in the spec.

The next agent must obtain approval for the third AOD targeted selection
before running it. The latest user reply is: “handover for next agent
unless there's a good reason not to”. It does not approve that selection.
`final-command.json` and `selection-audit.json` identify the 82 files.

After approval, finish AOD-T5 against the recorded reference, finish AOD-4,
and reconcile AOD-T7 with the terminal runtime hashes. Renew terminal
checks if production hashes change. Update the owner, completion plan,
handover, canonical skill, and memory. Commit AOD source only after its
required checks pass. Do not push.

Then resume THQ-D2 under
`specs/2026-10-18-transcript-query-scaling-spec.md`. Renew the complete
resource matrix, SQL samples and plans, preparation and lock durations,
and parent terminal acceptance against the committed AOD source. The
723-test combined result predates the cache fix. A fourth THQ combined
run remains unauthorized. TVR-AC3 remains unverified under the recorded
exception. THQ acceptance remains partial; THS remains unstarted.

## Hygiene and scope

The canonical TUI skill records the timeout and mock-harness findings.
Existing pass-only exception handlers remain unchanged; their locations
are in `existing-pass-handlers.json`. No dependency, concept, deployment,
schema, or durable user-data change occurs. New feedback and user-preference
memories are skipped because no lasting correction or preference arises.
The existing handover reference and memory indexes point to this work.
The full repository suite and whole TUI directory remain excluded by the
project's targeted TUI policy.

Retained evidence replaces personal home prefixes with `~` and removes
trailing diagnostic whitespace. Expand that
prefix before executing command arrays from JSON. `final.log.gz` retains
the complete normalized discovery log; it is compressed for review.

Handover validation confirms all 50 corrected mock-node results, all 28
pending source/test hashes, local links, watchdog syntax, and the three
memory-index mirrors. `agents-links check` and `git diff --check` pass.
Runtime test reruns are skipped for this documentation-only checkpoint.
New project facts and feedback memories are skipped because the tracked
owners contain the findings. The existing handover reference is updated.
