# TVV — Baseline provenance

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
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
| --- | --- | --- | --- | --- | --- | --- |
| TVP-T1 | TVP-AC1 | Review and execution authorization | Inventory baseline artifacts | complete | Account for all 16 cases and both timeouts | [Inventory report](tvv-verification/remaining/provenance/SUMMARY.md#case-dispositions): 16 cases, 67 retained artifacts; [renewed validation](tvv-verification/remaining/provenance/renewal-validation.json) passes; paging 80×24 and delays 160×48 time out with effects on. |
| TVP-T2 | TVP-AC2 | TVP-T1 | Check attribution evidence | complete | Every claim has a retained source or explicit gap | [Attribution table](tvv-verification/remaining/provenance/SUMMARY.md#historical-attribution): [renewed validation](tvv-verification/remaining/provenance/renewal-validation.json) passes; exact invocation and runtime/harness sources remain unknown; parent TVV-T1 stays in-progress. |
| TVP-T3 | TVP-AC3 | TVP-T2; authorization for any new run | Define and, if authorized, execute a replacement baseline | complete | Distinct reproducible evidence; no historical relabelling | [New experiment](tvv-verification/remaining/provenance/new-baseline-b87d5f20/SUMMARY.md): 16 passed, no skips or timeouts; all 3,387 source hashes remain unchanged. Historical provenance stays unverified. |

## Verification evidence

The user authorizes implementation on 2026-10-18. The evidence audit runs on
Linux at `e61886448b8`, with unrelated working-tree edits preserved. No runtime
run occurs. The [report](tvv-verification/remaining/provenance/SUMMARY.md) owns
field attribution and the [inventory](tvv-verification/remaining/provenance/inventory.json)
owns artifact hashes and case metadata.

| Criterion | Result | Tested revision/worktree | Environment | Command or procedure and evidence target | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- |
| TVP-AC1 | passed | `e61886448b8`; evidence/document edits only | Local Linux; Python standard library | Parse and SHA-256 check all 67 retained baseline artifacts; account for all 16 isolated cases and both timeouts in the report | Runtime tests skipped; evidence-only change |
| TVP-AC2 | passed | Same audit; no historical runtime attribution claimed | Same audit environment | Compare retained invocation/state records with current hashes and Git objects; report every missing field | Historical provenance remains unverified; parent TVV-T1 stays in-progress |
| TVP-AC3 | passed | Runtime and harness at `b87d5f20f8faef813f1ac797de659929bc005fce`; empty patches | Exported snapshot; Python 3.11.13; Textual 8.2.8; [environment](tvv-verification/remaining/provenance/new-baseline-b87d5f20/environment.json) | [Manifest and exact invocation](tvv-verification/remaining/provenance/new-baseline-b87d5f20/manifest.json) retained before execution; [results and hashes](tvv-verification/remaining/provenance/new-baseline-b87d5f20/result.json) record 16 passes and unchanged sources | Full default suite and terminal checks skipped; historical provenance remains unverified |

[Validation evidence](tvv-verification/remaining/provenance/validation.json)
records the original audit checks, environment, and outcomes. The authorized
new experiment below passes TVP-AC3, so procedure acceptance is passed. No
historical origin or parent runtime criterion becomes passing through this audit.

## Open decisions

Historical attribution can remain irrecoverable. The user must approve any
change to parent TVV-T1's before-fix acceptance requirement; this implementation changes
no such requirement. The user selects a new experiment at
`b87d5f20f8faef813f1ac797de659929bc005fce`; historical attribution remains
unverified.

## Rollout and recovery

This evidence audit makes no deployment or durable application-data change.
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

## TVP-T1/T2 review continuation — 2026-10-18

The user requests a review-fix loop for TVP-T1 and TVP-T2 after
`cdf9b4d1647`. This continuation permits passes 14–18, with a fresh reviewer
for each pass. It reviews the inventory and attribution procedure, recorded
acceptance, and shared contracts. TVP-T3 and runtime execution remain outside
this review. Historical provenance and replacement evidence stay unverified.

This table tracks the review only; the implementation table owns execution.

| Task ID | Owning criterion | Depends on | Bounded change | State | Verification and expected result |
| --- | --- | --- | --- | --- | --- |
| TVP-R1 | TVP-AC1; TVP-AC2 | User review request | Review and fix the T1/T2 spec and linked tracking index | complete | Fresh findings-only review reaches zero issues; local links, tables, criterion/task coverage, and scoped whitespace checks pass |

| Pass | Findings | Disposition | Spec lines after fixes |
| --- | --- | --- | --- |
| 14 | 0 HIGH, 1 MEDIUM, 1 LOW | Correct the linked index to reflect passed TVP-AC1/AC2 and partial acceptance; fix the seven-column execution-table delimiter. The fresh reviewer finds the delimiter issue; the current session finds the stale index statement. No findings rejected. | 198 |
| 15 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review of the fixes and shared contracts finds no issues. No findings rejected. APPROVED, partial implementation, and partial acceptance remain. Stop the loop. | 213 |

Runtime baseline, focused, final, and terminal checks are skipped for this
spec-only review. Existing evidence remains unchanged.

Pass 15 closes TVP-R1. Document verification on local Linux at
`2fca5c03817` plus these spec/index edits uses Python standard-library
`pathlib`, `re`, `json`, and `urllib.parse`. It checks 35 local links,
20 heading anchors, table-column counts, task/criterion states, and inventory
metadata: 16 cases, 67 artifact entries, and the two named timeouts.
Scoped `git diff --check` passes. These checks verify the review edits;
they do not repeat the retained-artifact hash audit or certify historical
runtime provenance. The prior artifact validation remains recorded in
`tvv-verification/remaining/provenance/validation.json`.

Skill changelog, project memory, feedback memory, and user/reference memory
updates are skipped. This review changes no runtime API or reusable domain
rule and adds no fact absent from tracked specs and Git history.

## Authorized T1/T2 evidence renewal — 2026-10-18

The user authorizes TVP-T1/T2 implementation after review pass 15. Both tasks
already have retained implementation artifacts. Renew their checks against the
approved procedure before changing either completion claim. The execution
table above remains the sole task list; this section records the renewal.

The renewal passes at `18acc35e297` with evidence/document edits only.
[Renewed validation](tvv-verification/remaining/provenance/renewal-validation.json)
records the audit environment, UTC boundaries, monotonic interval, procedure,
and results. All 67 retained traces match their originals; 4,232 frame records
pass parsing, sequence, phase, timestamp, and interval checks. All 16 cases
and both timeout identities match the inventory and retained log. Retained
metadata and Git-object hashes match their recorded values. Four of ten
current files match the retained implementation-state hashes; present identity
does not establish historical run attribution. The raw temporary log is not
rechecked; its retained published and compressed hashes pass.

TVP-AC1 and TVP-AC2 pass; TVP-T1 and TVP-T2 remain complete. TVP-AC3 remains
unverified. TVP-T3 stays blocked and parent TVV-T1 stays in-progress. Partial
implementation and acceptance remain unchanged. No replacement run occurs.

Document checks cover local links and heading anchors, table columns, criterion
results, task states, and scoped whitespace. Runtime baseline, focused, final,
and terminal checks are skipped because this scope changes evidence and
tracking only. No runtime tests change, so no individual runtime test runs.
No deployment or durable application-data change requires rollout or recovery.

Skill changelog, project memory, feedback memory, and user/reference memory
updates are skipped. The tracked report owns the evidence gaps; this renewal
adds no reusable API, domain rule, or fact absent from tracked evidence and
Git history.

## Authorized T3 new experiment — 2026-10-18

The user selects a new baseline at
`b87d5f20f8faef813f1ac797de659929bc005fce`, the first committed frame harness.
This experiment uses that commit for both runtime and harness, with empty
patches. Its results describe a new baseline after repairs; they cannot prove
historical before-fix behavior. Parent TVV-T1 retains its before-fix requirement.

TVP-T3 completes with [retained evidence](tvv-verification/remaining/provenance/new-baseline-b87d5f20/SUMMARY.md).
The exact invocation and hashed manifests precede the run. The snapshot's
`scripts/run_tests.sh` runs only
`test_investigation_flows_retain_painted_frame_traces`. All 16 cases pass with
zero skips or timeouts. All 3,387 exported source/configuration hashes match
after execution. The result records process boundaries, case completion, and
1,190 retained frame records. The published XML passes parsing after its
attribute-escaping correction; no runtime rerun occurs.

TVP-AC1, TVP-AC2, and TVP-AC3 pass, so TVP implementation is complete and
procedure acceptance passes. Historical origin remains unverified; parent
TVV-T1 stays in-progress. The parent runtime acceptance remains unchanged.
[Final checks](tvv-verification/remaining/provenance/new-baseline-b87d5f20/validation.json)
pass for artifact hashes, trace parsing, XML, 78 local links, 19 anchors,
tables, criterion/task states, published personal-path removal, and scoped
whitespace. Full-suite and terminal checks are skipped for this evidence scope.
Runtime and harness changes, replacement of historical artifacts, and a waiver
of parent acceptance remain outside this experiment. No deployment occurs.
