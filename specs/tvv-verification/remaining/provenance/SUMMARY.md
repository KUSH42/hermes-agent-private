# TVP baseline provenance report

All 16 isolated baseline cases have evidence and independent provenance and
execution dispositions. Historical attribution remains unverified. Paging at
80×24 and delays at 160×48 time out with effects on. The
[authorized new experiment](new-baseline-b87d5f20/SUMMARY.md)
reports 16 passes with verified new-run attribution. Historical provenance
stays unverified. A later [pre-fix reconstruction](pre-fix-14aa221/SUMMARY.md)
supplies parent TVV-T1 baseline evidence without recovering historical origin.

## Scope and evidence

This report implements TVP-T1 and TVP-T2 from the
[approved TVP spec](../../../2026-10-18-tvv-baseline-provenance-spec.md).
The audit reads retained files and Git objects at `e61886448b8`; it changes no
runtime source, branch, original evidence, or acceptance requirement.
The audit uses Linux and system Python 3.11.13 with the standard library.
These are audit tools, not the historical test environment.

[The inventory](inventory.json) owns paths, SHA-256 values, observed timestamps,
monotonic trace intervals, phase lists, metadata gaps, and hash comparisons.
Every retained gzip file preserves its original bytes. The inventory covers
67 artifacts: baseline 25, baseline-corrected 20, baseline-isolated 16,
baseline-paging 2, baseline-paging-full 2, and baseline-delays-full 2.
Only the isolated directory has the complete 16-case investigation matrix.
Other directories contain retries, partial matrices, and non-matrix tests;
the audit preserves them separately and does not combine their outcomes.

The retained [isolated log](retained/baseline-isolated.log.gz) comes from
`<temporary>/tvv-baseline-isolated.log`. Its gzip copy replaces personal
path prefixes with `<repo>` and `<home>`. The inventory records raw, published, and gzip hashes.
`<temporary>` identifies the host temporary directory. The raw log remains
outside Git. Trace content is synthetic and unchanged.

## Case dispositions

All provenance dispositions are unverified under the shared gaps below.
The log reports 14 passes and two timeout failures in 41.09 seconds.
A reported pass establishes the log's outcome, not a certified source pair
or an independently recorded completion marker for the trace.

| Flow | Initial size | Effects | Trace | Last phase | Execution | Provenance |
| --- | --- | --- | --- | --- | --- | --- |
| delays | 160×48 | off | [46 frames](retained/baseline-isolated/delays-160-False.jsonl.gz) | forced-capacity | Reported pass; no completion sentinel | Unverified |
| delays | 160×48 | on | [87 frames](retained/baseline-isolated/delays-160-True.jsonl.gz) | delays | Incomplete: timeout | Unverified |
| delays | 80×24 | off | [64 frames](retained/baseline-isolated/delays-80-False.jsonl.gz) | forced-capacity | Reported pass; no completion sentinel | Unverified |
| delays | 80×24 | on | [60 frames](retained/baseline-isolated/delays-80-True.jsonl.gz) | forced-capacity | Reported pass; no completion sentinel | Unverified |
| overflow | 160×48 | off | [62 frames](retained/baseline-isolated/overflow-160-False.jsonl.gz) | overflow | Reported pass; no completion sentinel | Unverified |
| overflow | 160×48 | on | [66 frames](retained/baseline-isolated/overflow-160-True.jsonl.gz) | overflow | Reported pass; no completion sentinel | Unverified |
| overflow | 80×24 | off | [67 frames](retained/baseline-isolated/overflow-80-False.jsonl.gz) | overflow | Reported pass; no completion sentinel | Unverified |
| overflow | 80×24 | on | [73 frames](retained/baseline-isolated/overflow-80-True.jsonl.gz) | overflow | Reported pass; no completion sentinel | Unverified |
| paging | 160×48 | off | [81 frames](retained/baseline-isolated/paging-160-False.jsonl.gz) | resize-anchored | Reported pass; no completion sentinel | Unverified |
| paging | 160×48 | on | [58 frames](retained/baseline-isolated/paging-160-True.jsonl.gz) | resize-anchored | Reported pass; no completion sentinel | Unverified |
| paging | 80×24 | off | [65 frames](retained/baseline-isolated/paging-80-False.jsonl.gz) | resize-anchored | Reported pass; no completion sentinel | Unverified |
| paging | 80×24 | on | [89 frames](retained/baseline-isolated/paging-80-True.jsonl.gz) | paging | Incomplete: timeout | Unverified |
| turns | 160×48 | off | [45 frames](retained/baseline-isolated/turns-160-False.jsonl.gz) | turns | Reported pass; no completion sentinel | Unverified |
| turns | 160×48 | on | [46 frames](retained/baseline-isolated/turns-160-True.jsonl.gz) | turns | Reported pass; no completion sentinel | Unverified |
| turns | 80×24 | off | [45 frames](retained/baseline-isolated/turns-80-False.jsonl.gz) | turns | Reported pass; no completion sentinel | Unverified |
| turns | 80×24 | on | [52 frames](retained/baseline-isolated/turns-80-True.jsonl.gz) | turns | Reported pass; no completion sentinel | Unverified |

The log names `[True-size0-paging]` and `[True-size1-delays]` at decompressed lines
440–441. The retained traces corroborate that mapping: `paging-80-True`
records only `paging`, while `delays-160-True` records only `delays`.
The other paging trace reaches `resize-anchored`. The available harness
parameter table maps `size0` to 80×24 and `size1` to 160×48; its exact
historical revision remains unknown. Both failure stacks show
`TimeoutError: Test exceeded 30 second timeout` at lines 57 and 268.
No per-case numeric exit status is retained. The aggregate log reports two
failures; the audit does not invent a shell exit code.

Trace timestamps bound observed paints only. They do not give process start
or end times. Neither valid JSON nor a final phase proves successful teardown.
The timeout traces remain incomplete even though they contain valid frames.

## Historical attribution

The following retained records support limited claims, not an immutable origin:

| Field | Retained evidence | Disposition |
| --- | --- | --- |
| Invocation | [Invocation index](retained/invocations.json), `commands` | Commands identify five other scopes or trace destinations. No exact `baseline-isolated` invocation, working directory identity, or command-to-artifact binding exists. |
| Runtime revision | Invocation index, `baseline_revision`; [implementation state](retained/implementation-state.json), `head` | Both name `14aa221487335fa163130c6e1d092907329c3535`. The Git commit exists, but neither record binds that revision to this matrix. |
| Runtime patch | Invocation index, `runtime_diff_sha256` | The fingerprint is a claim. No corresponding complete retained runtime patch is identified. A partial service patch in the temporary directory has a different hash and cannot substitute for it. |
| Harness revision and patch | Implementation state, frame-test SHA-256 | The recorded hash differs from the current file and the first committed harness. The baseline commit contains no frame harness. Exact harness source and patch for this matrix remain unknown. |
| Environment | Isolated log, lines 1–18 | The log reports Linux, Python 3.11.13, pytest 9.0.2, four workers, UTC, C.UTF-8, hash seed 0, and plugin versions. Textual version, complete resolved dependencies, local source identities, full environment, and executable binding to the trace remain unknown. The logged executable alias is `<repo>/venv/bin/python`. |
| Runtime and harness hashes | Implementation-state hash map | Four of ten hashes match current files. Three recorded hashes match files in `b87d5f20f8faef813f1ac797de659929bc005fce`. No checked file matches its recorded hash in the claimed baseline commit. Current matches establish present identity only. |
| Run boundaries and result | Trace UTC/monotonic fields; isolated log | Observed paint intervals and aggregate outcomes exist. Exact invocation, process boundaries, numeric exits, and immutable log/trace association remain unknown. |

`inventory.json` records each current hash comparison and each Git-object
comparison, including absent paths as null. It separates runtime paths from
harness paths. The implementation-state file describes an implementation
snapshot; it does not establish a before-fix run. In particular, `anchor.py`
and its test already match the later fixed commit. That match does not date
the baseline or prove that baseline tests used those files.

The retained invocation index does not contain an expected hash for any
baseline trace. This audit computes hashes to preserve current evidence;
those hashes cannot retrospectively certify creation-time identity.
Original evidence remains unchanged. The report does not infer a clean
snapshot from a diff fingerprint, filenames, or filesystem timestamps.

The owning contracts remain `docs/streaming-concept.md`, I-1 archive path,
and `docs/output-history-b.md`, Owners and behavior. This audit changes
neither contract. It does not test source retention or viewport behavior.
Parent TVV-T1 stays in-progress because its before-fix requirement lacks proof.

## Replacement boundary

The original audit blocks TVP-T3 on a recoverable before-fix pair. The claimed
baseline commit exists, but its dirty runtime patch and frame harness are
not recoverable from the inspected records. The first committed frame harness
is in the later repair commit `b87d5f20f8faef813f1ac797de659929bc005fce`.
Using it with another runtime would define a new experiment, not recover the
historical pair. The audit proposes no executable replacement without the
complete manifest required by the owning spec.

During the original audit, no runtime run, exported snapshot, replacement
manifest, terminal check, or acceptance waiver occurs. TVP-AC3 then remains
unverified. The original next action is to
supply the missing sources or select a new experiment with an exact commit,
retained patches, harness sources, executable/module paths, and complete
hashed environment manifest before execution. Any later result must occupy
a distinct directory and retain the original timeout dispositions.

## Verification and recovery

Evidence validation checks all 67 gzip files, parses every JSON record,
verifies each SHA-256 and contiguous frame sequence, checks the 16-case
Cartesian product, and checks both timeout identities. It also validates
retained-record hashes, copied bytes against originals, document links,
and scoped whitespace. The validation result is recorded in the owning spec.

Runtime baseline, focused, final, and PTY tests are skipped because this
change adds evidence and documentation only. No production code or test
behavior changes. The full default suite cannot verify historical origin.
No exception handlers or dependencies change. No deployment or durable
application data change occurs. Recovery removes only this task's report
and tracking edits; original evidence remains intact.

Skill updates are skipped: no runtime API or reusable domain rule changes.
Memory updates are skipped: this tracked report owns the findings, and no
new project fact absent from source and Git history needs a separate memory.

## Authorized implementation renewal — 2026-10-18

The user authorizes TVP-T1/T2 implementation after review pass 15. The existing
inventory and report meet that scope; renewed artifact and attribution checks
pass without changing historical evidence. The
[renewal record](renewal-validation.json) records the tested revision,
environment, procedure, results, current hash comparisons, and skipped checks.
The owning spec records execution and criterion states.

All 67 retained traces match their originals. The audit validates 4,232 frame
records, the complete 16-case matrix, both timeout identities, retained metadata,
and Git-object hashes. Historical attribution and replacement evidence remain
unverified. The raw temporary log is not rechecked; the retained published and
compressed log hashes pass. Runtime tests and replacement execution are skipped.

## Authorized T3 completion — 2026-10-18

The user selects a new experiment at `b87d5f20f8faef813f1ac797de659929bc005fce`.
Its [report](new-baseline-b87d5f20/SUMMARY.md) records 16 passes, unchanged
runtime/harness source hashes, and verified new-run attribution. TVP-T3
completes and TVP-AC3 passes. This experiment replaces no historical artifact
or requirement. Parent TVV-T1 remains in-progress and historical provenance
remains unverified.

## Parent TVV-T1 completion — 2026-10-18

The [new pre-fix reconstruction](pre-fix-14aa221/SUMMARY.md) uses a committed
runtime from before both fixes and a separately retained later harness.
Parent TVV-T1 completes baseline collection. The original historical
provenance remains unverified; original artifacts and dispositions stay intact.
This completion changes neither TVP procedure acceptance nor parent runtime
acceptance. The parent execution table owns the current task state.
