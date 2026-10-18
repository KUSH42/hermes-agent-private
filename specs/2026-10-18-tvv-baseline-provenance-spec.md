# TVV — Baseline provenance

**Status:** APPROVED
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-18
**Branch base:** `dev`
**Source revision:** `aa8729036042e98e1467e42e46134a8dfe226887`
**Concept owners:** `docs/streaming-concept.md`, I-1 archive path; `docs/output-history-b.md`, Owners and behavior.
**Addresses:** TVP-1; continuation of TVV-3
**Test files:** No new runtime tests; retained TVV frame matrix and evidence validation.
**Estimated tests:** 0 new tests; 16 baseline matrix cases to account for

## Summary

Determine which retained baseline artifacts have verifiable before-fix origin.
Keep missing provenance and timed-out cases explicit. A new run cannot recover
historical facts that were never recorded.

## Scope and owners

TVP owns evidence attribution for parent TVV-T1, not runtime acceptance.
[TVV-3](2026-10-18-transcript-visibility-viewport-spec.md#tvv-3--classify-remaining-disappearance-and-layout-reports)
owns the flow/settings matrix and frame contract. The
[continuation index](2026-10-18-tvv-remaining-issues-index.md) maps dependencies.
No archive schema or concept change is required.

## TVP-1 — Establish an auditable baseline boundary

### Problem

`specs/tvv-verification/invocations.json:2–10` names a baseline revision,
diff fingerprint, and commands, but none names `baseline-isolated`.
The [approval report](tvv-verification/approval-followup/SUMMARY.md#trace-review-and-dispositions)
records 16 baseline traces, including two effects-on timeouts. Their immutable
before-fix attribution remains unverified. Directory names prove no revision.

### Required procedure

Create a provenance report under `tvv-verification/remaining/provenance/` only
after execution authorization. Inspect retained baseline artifacts and Git
objects without changing the current branch or original evidence.

1. Inventory each of the 16 flow/settings cases. Record artifact path and
   SHA-256, available invocation, environment, runtime revision/diff, harness
   revision/diff, exit status, and trace completion. Mark absent fields unknown.
2. Link each claimed field to retained evidence. Verify available hashes
   against the referenced files. Separate runtime source from harness changes.
   A matching current file hash alone does not prove the file used during a run.
3. Classify provenance and execution independently using the table below.
   List the two timed-out cases by actual flow, size, and effect setting.
4. If retained evidence cannot establish origin, record the exact missing
   fields and classify historical attribution as unverified. Do not invent
   an invocation or infer a clean snapshot from the diff fingerprint alone.
5. Propose a replacement baseline only with an exact commit plus retained
   patch, harness source, executable/module paths, and environment manifest.
   Run it from a separate exported snapshot after authorization. Preserve
   original failures; label new results as a new baseline, never historical.

| Evidence condition | Required classification |
| --- | --- |
| Complete origin evidence matches retained runtime and harness artifacts | Verified provenance; assess execution separately |
| Origin evidence is absent or conflicts | Unverified provenance; name missing or conflicting fields |
| Trace ends at a timeout | Incomplete execution, even with verified provenance |
| Later reproduction uses a pinned snapshot | New reproduction; original provenance stays unchanged |

### New-run manifest

This section owns identity metadata for all continuation runs, including
runs unrelated to baseline recovery. Before execution, retain the exact
command, working directory alias, synthetic fixture/seed, environment settings,
Python/Textual versions, operating system and platform, resolved installed
dependency versions, executable/module paths, runtime commit plus patch,
and separate harness source plus patch. For editable or local dependencies,
retain their source revision and patch, or source snapshot when no revision
exists. Link the environment manifest from each run and retain its SHA-256.
Compute SHA-256 hashes of the tested
runtime and harness files before the run and verify them after it. Preserve
patches and source artifacts needed to reproduce a dirty snapshot. A hash
without its corresponding source or commit is insufficient.

Record UTC RFC 3339 start/end times with `Z`, monotonic intervals, exit status,
case identity, expected/observed outcome, and all skipped or timed-out checks.
Give each run a separate directory and link artifacts by relative path.
Keep synthetic content only; redact personal paths in published copies and
record their aliases. Preserve the raw synthetic trace before summarizing it.
If hashes change, mark the run's attribution unverified and name affected
criteria. Never relabel the prior run as passing.

### Acceptance criteria

- **TVP-AC1:** Apply the inventory to all retained baseline cases. Each case
  has provenance and execution dispositions with evidence pointers. Missing
  or conflicting metadata must remain explicit. An omitted case fails.
- **TVP-AC2:** Attempt attribution from retained records. The report either
  proves the runtime/harness pair or records why proof is unavailable.
  Keep parent TVV-T1 in-progress when its before-fix requirement lacks proof.
  A complete inventory alone cannot close that task.
- **TVP-AC3:** Before any replacement run, retain its proposed manifest and
  exact invocation. After an authorized run, retain outcomes and hashes in a
  distinct directory. Without a run, mark replacement evidence unverified.
  Renewed results must not overwrite historical metadata.

## Implementation order

This table owns TVP execution; parent TVV-T1 consumes the resulting report.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TVP-T1 | TVP-AC1 | Review and execution authorization | Inventory baseline artifacts | pending | Account for all 16 cases and both timeouts | Not run |
| TVP-T2 | TVP-AC2 | TVP-T1 | Check attribution evidence | pending | Every claim has a retained source or explicit gap | Exact isolated invocation remains unknown |
| TVP-T3 | TVP-AC3 | TVP-T2; authorization for any new run | Define and, if authorized, execute a replacement baseline | pending | Distinct reproducible evidence; no historical relabelling | Identify recoverable before-fix runtime first |

## Verification evidence

All proposed checks remain unrun. Existing observations belong to the linked
approval report and do not establish these new criteria.

| Criterion | Result | Tested revision/worktree | Environment | Command or procedure and evidence target | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- |
| TVP-AC1 | unverified | Not run | Not recorded; TVP manifest required | Inventory report in `tvv-verification/remaining/provenance/` | Draft only; inspect retained case identities |
| TVP-AC2 | unverified | Not run | Not recorded; TVP manifest required | Field-to-evidence attribution table in that report | Exact origin remains unknown |
| TVP-AC3 | unverified | Not run | Not recorded; TVP manifest required | Separate replacement manifest and run result | No replacement run authorized by drafting |

## Open decisions

Historical attribution can remain irrecoverable. The user must approve any
change to parent TVV-T1's before-fix acceptance requirement; this draft changes
no such requirement. A replacement baseline revision remains to be established.

## Rollout and recovery

This draft authorizes no implementation, deployment, or durable-data change.
Use synthetic sessions and separate evidence directories during authorized
execution. Preserve prior evidence. Revert only the task's patch if its checks
fail; do not alter unrelated working-tree changes or delete archive sources.

## Change control

Review and explicit implementation authorization precede execution. Follow
[the spec template](../docs/spec-template.md#change-control). A runtime cause
found during diagnosis requires a concrete repair proposal, named failing
assertions, and review before runtime edits. No review loop runs for drafting.

## Review continuation — 2026-10-18

The user requests `review fix loop spec 1` after `2b94dc8e115`. This
continuation reviews TVP only and permits at most five passes, numbered
12–16 after the parent's passes 1–11. Fresh reviewers return findings only.
Review approval does not authorize execution or prove runtime acceptance.

| Pass | Findings | Disposition | Spec lines after fixes |
| --- | --- | --- | --- |
| 12 | 0 HIGH, 1 MEDIUM, 0 LOW | Require platform and resolved dependency identity, including editable/local sources, and a hashed environment manifest. No findings rejected. | 160 |
| 13 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review finds no issues in the fix and shared contracts. Set Status to APPROVED; implementation remains not started and acceptance remains unverified. | 169 |

Pass 13 ends this loop with zero remaining findings. Historical attribution
and the replacement revision remain execution questions under TVP-T1–T3;
approval accepts the procedure, not a baseline origin or replacement result.

Document checks cover local links, criterion/evidence coverage, unique task
IDs, and whitespace.
Document verification passes on local Linux at `2b94dc8e115` plus these two
document edits: a Python `pathlib`/regular-expression check finds 28 existing
local links, valid reviewed-target anchors, three criterion evidence rows,
and three unique tasks. Scoped `git diff --check` passes.
Runtime baseline, focused, final, and terminal checks are skipped. Skill and memory
updates are skipped: this spec owns the review finding, and no runtime API
or fact absent from code and Git history changes.
