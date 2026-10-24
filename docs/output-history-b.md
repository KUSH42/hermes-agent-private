# Output history B: viewport loading and resource bounds

Spec B adds bounded viewport loading for the Textual output panel. The archive
display is the only output-history mode (`spec_output_history_single_mode.md`,
2026-10-15). The original B rollout kept `legacy` as the default.
[Output history C](output-history-c.md) owns the current display.

## Owners and behavior

`hermes_cli/tui/transcript/policy.py` owns resource limits, configuration
validation, and the measured local latency targets. Invalid configuration falls
back to the complete default policy. Storage preflight checks actual identities
and complete serialized envelopes before accepting records.

`ResidentLedger` reserves decoded payload, metadata, and descendant widgets
before reads and construction. Pending workers retain their reservations until
completion, including after cancellation. Capacity pressure releases optional
views while producer threads wait. Explicit Stop remains the tool control.

`TranscriptWindowController` loads visible segments and nearby segments. A
bounded mounted cache retains its charges. Latest revisions govern restoration.
Collapsed revisions release cached bodies. Focus, selection, approval, and modal
ownership pin controls. Body removal preserves running agents and bash processes.

`HistoricalSegment` paints requested rows with a bounded row cache. Departing
widgets clear Textual style caches before removal. The projection workspace
stays reserved while sources remain active or draining. Large renderer bodies
use paged text when their payload or descendant reservations cannot fit.

`SOURCE_BYTE_MAP` records UTF-8 projection-to-source runs. Anchors use source
identity and offsets across loading, correction, and wrapping. Unsupported
transforms use explicit raw-text fallback. Legacy unequal spans without maps
restore the same entry header.

Archive copy freezes revisions, endpoints, selection, and session generation.
Complete copies reserve intermediate buffers before allocation. Response copy
preserves assistant-prose selection. Copy-all includes accepted projections.
Search states **Search loaded output** and reserves its snapshot and query.
The existing cross-session search hook remains a placeholder; Spec C owns
archive-wide navigation and sessions.

Configuration imports policy before the application. Lazy application and
service package exports prevent startup import cycles. A fresh-process test
checks configuration, policy defaults, application identity, and service exports.

## Verification evidence

The baseline revision is `d6fbbbbbb70a8ea0c08eb2f7f68a95631416b298`.
The two baseline owner selections contain 878 tests: 841 pass, 32 fail,
and five skip. Verification uses `scripts/run_tests.sh`, synthetic content,
and temporary SQLite databases.

The approved combined verification reports 919 passed, 34 failed, and 37 skipped.
The 32 baseline failures remain. Two new exception-handling invariants pass in
individual checks after traceback logging was added. Startup checks pass in a
fresh process, and `hermes --help` succeeds. The user selects the completed combined run and targeted startup checks.
No additional combined run is performed.

The 32 baseline failures are:

- Fifteen resize checks using stale panel and RichLog stubs.
- Two streaming-buffer checks missing fake application IO state.
- Three context-menu checks with stale mock behavior.
- Five bash service checks with stale app service mocks.
- One IO thread-safety check with incomplete state.
- Six direct RichLog capture checks against changed capture semantics.

Five skips belong to the baseline. The other 32 skips are opt-in benchmark
cases; the separate workload matrix executes those cases. The whole repository
suite and whole TUI directory are omitted because project instructions require
selected TUI owner tests.

Existing silent exception handlers remain outside this implementation. Examples
include rollback cleanup and the WAL checkpoint before `SessionDB.vacuum()`.
The frozen concept note remains unchanged. No dependency is added or updated.

## Local performance evidence

The first complete matrix passes memory growth checks in all 32 cases. The
original 50 ms warm and 250 ms cold proposals miss in 26 cases. Maximum measured
p95 values are 262.4 ms warm and 1,011.8 ms cold. The user approves calibration
from full measurements on 2026-10-09. The policy owner sets 350 ms warm and
1,300 ms cold, adding 25 percent headroom and rounding upward to 50 ms.

An intermediate matrix finds two warm misses at 160×48 and is interrupted
after 18 completed cases. Removed fence offsets miss the warmed page cache.
Two individual regressions verify the canonical nearest-segment cache lookup
and cached row-index reuse. The corrected-code matrix passes all 32 cases in 1,723.28 seconds. Maximum
p95 values are 149.5 ms warm and 718.5 ms cold. Maximum retained growth is
564,880 bytes. All cases pass the memory and resource accounting checks.
[The recorded results](output-history-b-results.json) retain all 6,400 latency
samples, allocation evidence, and source file hashes.

The benchmark uses real page-control or scrollbar events and painted-frame
completion. Each case runs two cycles of
100 movements. The matrix combines four workloads, two modes, two terminal
sizes, and warm or cold preparation. Cold movements release caches first.

Workloads include 10,000 turns, 32 MiB tool and assistant bodies, and active
bash output. Allocation tracing starts after fixture inputs are released.
The memory check includes all allocation sites without unexplained subtraction.
The acceptance rule permits second-cycle growth of five percent of resident
payload capacity plus 1 MiB.

The machine uses an Intel Core i7-14700K CPU, 28 logical CPUs, and 33,400,270,848
bytes of physical memory. Python is 3.11.13; Textual is 8.2.8. Benchmark records
include the source revision and the dirty working-tree state.

| Workload | Mode | Terminal | Warm p95 maximum (ms) | Cold p95 maximum (ms) |
|---|---|---|---:|---:|
| active-bash | paged | 80×24 | 110.9 | 347.1 |
| active-bash | paged | 160×48 | 146.1 | 684.7 |
| active-bash | windowed | 80×24 | 113.7 | 345.2 |
| active-bash | windowed | 160×48 | 149.5 | 718.5 |
| large-assistant | paged | 80×24 | 46.1 | 315.5 |
| large-assistant | paged | 160×48 | 80.0 | 379.9 |
| large-assistant | windowed | 80×24 | 47.4 | 316.0 |
| large-assistant | windowed | 160×48 | 83.2 | 395.5 |
| large-tool | paged | 80×24 | 45.2 | 136.0 |
| large-tool | paged | 160×48 | 81.0 | 163.4 |
| large-tool | windowed | 80×24 | 46.0 | 130.5 |
| large-tool | windowed | 160×48 | 82.7 | 163.8 |
| mixed-session | paged | 80×24 | 88.8 | 344.6 |
| mixed-session | paged | 160×48 | 118.7 | 660.2 |
| mixed-session | windowed | 80×24 | 91.1 | 342.6 |
| mixed-session | windowed | 160×48 | 121.6 | 664.9 |

Run the complete matrix without concurrent test workloads:

```sh
HERMES_HISTORY_BENCHMARK=1 \
HERMES_TEST_TIMEOUT_SECONDS=300 \
HERMES_HISTORY_BENCHMARK_RESULTS=.pytest_cache/history-benchmarks-verified \
scripts/run_tests.sh tests/tui/test_transcript_resources.py \
  -k history_workloads -n 0 --tb=short
```

Skill references and project-memory indexes record the reusable cache and import
constraints. Feedback, user, and external-resource memory updates are skipped
because this task adds no reusable correction, preference, or external resource.

Spec B acceptance is complete. The external spec header remains `APPROVED`
because the active sandbox permits writes only inside the checkout and `/tmp`.
The external spec status update is the only blocked documentation step.

Git staging is blocked because the sandbox mounts `.git` read-only.
No task commit or push is made. The working-tree implementation is preserved.
