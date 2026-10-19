# THQ implementation checkpoint

THQ is partially implemented. Acceptance does not pass. THS remains unstarted.
The user requests a stop before THS, an updated handover, and push.
The [manifest](manifest.json) records the final source hashes and environment.

## Functional evidence

The baseline passes 128 tests in 13.55 s without skips. The combined 18-file
selection reports 708 passed and four failed in 220.05 s without skips.
The four failures concern deleted-session lookup, a token-aware test wrapper,
and two expected-exception tag checks. Those four corrected cases and two new
mounted recovery cases pass together: six passed in 7.12 s without skips.
Two backup/migration and receipt cases pass in 1.00 s. Three final edge cases
pass in 0.97 s: one-record preparation, capture lifecycle labels, and explicit
older revisions after migration. No third combined run occurs.

Earlier focused checks pass oracle comparisons and indexed SQL work at 100,
1,000, and 10,000 entries; preparation comparisons pass for ancestry, segments,
and unrelated sessions at those sizes. Six mounted local/inherited cases pass.
The final edge fixes change the source fingerprint. Renew the combined checks,
raw SQL samples/plans, and preparation lock samples before claiming acceptance.
The earlier assertions alone do not satisfy the retained-evidence criteria.

## Resource gate

The first serial matrix stops with one failure and two passes. The global
30-second alarm in `tests/conftest.py` overrides the benchmark's timeout marker.
The warm 80×24 mixed-session case completes 196 of 200 movements before that
alarm. With `HERMES_TEST_TIMEOUT_SECONDS=300`, that single case passes in 31.94 s.
Warm 80×24 large-tool and large-assistant cases each complete 200 movements.

The remaining-case run uses the same 300-second cap. Warm 80×24 active-bash
completes two 100-movement cycles but fails the policy-owned warm latency gate:
p95 is 1,080.95 ms and 1,082.49 ms. The assertion fails at
`tests/tui/test_transcript_resources.py:767`. A warm 160×48 mixed-session case
also passes before the run is interrupted. Remaining cases do not complete.
The final edge fixes invalidate these runs as acceptance of the final tree;
retain them as diagnostic evidence. Do not increase policy limits to close
this gate without separate measured justification and authorization.

The retained compressed logs preserve every failed or interrupted run.
Resource JSON files preserve raw movement samples and allocation evidence.
No benchmark or combined selection is described as passing in full.

## Remaining acceptance and operations

Diagnose active-bash latency, then renew the complete resource matrix, SQL
work evidence, combined checks, and parent TVV frame/PTY procedures.
TVR-AC3's historical resize proof remains unverified under the user's exception.
The reference amendment and database backup remain rollout requirements.
No live database migration, deployment, or THS implementation runs.

The disposable migration test uses SQLite's backup API before dropping only
derived tables to simulate the old schema. Reopening `SessionDB` adds the tables;
bounded preparation preserves canonical rows and receipts. Reopening the backup
verifies recovery of the original ready archive. These are test procedures,
not authorization to replace a live database after later writes.

Run targeted checks through `scripts/run_tests.sh`. The whole TUI directory is
excluded by repository policy. Before a third combined run, obtain approval
under WR-009. Benchmark invocations must set `HERMES_HISTORY_BENCHMARK=1`,
`HERMES_TEST_TIMEOUT_SECONDS=300`, and `HERMES_TEST_WORKERS=1`. Use
`HERMES_HISTORY_BENCHMARK_RESULTS` to retain the matrix samples.

Skill hygiene updates the canonical TUI skill and output-history reference;
`agents-links check` passes. Model-origin benchmark-alarm feedback is saved, with its pointer mirrored into
the project indexes. Project, user, and reference memory writes are skipped:
tracked owners contain the decisions and gaps; no new role or external pointer
is established.
No dependency is added. Existing silent catches remain in `hermes_state.py`
(for example, rollback cleanup); they are outside this change.

## Continuation — 2026-10-19

The [continuation report](continuation-20261019/SUMMARY.md) supersedes the
pending third-run result above: the approved selection passes 723 tests in
844.87 seconds without failures or skips. SQL navigation and preparation
samples are renewed. Active-bash latency still fails. No production fix,
complete resource matrix, parent visual renewal, or THS implementation occurs.
