# Startup composition evidence

The scratch candidate passes parity and cost selection. Production integration
is present. Final regression has no new failure IDs. The 12-start terminal
batch passes; combined acceptance with the launch child remains unverified. The
[execution index](../2026-10-16-startup-optimization-plan.md) owns remaining
work; this report records evidence, not a second task list.

## Environment and attribution

Evidence uses `bbb25f9289c` on `dev`, with external harness changes only.
Python 3.11.13, Textual 8.2.8, and TTE 0.14.0 run on Linux
6.8.0-146-generic x86_64 with glibc 2.39. Scratch profiles use synthetic
credentials and loopback port 9. No model request runs. Dependencies and
effect parameters remain unchanged.

The [launch evidence](../startup-launch-verification/SUMMARY.md) owns the
three all-thread profiles, controls, and timestamped garbage-collection markers.
Every profile covers prelaunch, hero and logo producers, strip construction,
and playback. Inclusive sample weights identify `_FormattedLine.to_strip`
(1.47–1.84 s), `Content.from_rich_text` (0.53–1.12 s), and the reference splice
(1.24–1.52 s). TTE `enforce_framerate` accounts for 5.16–5.27 s across threads;
its source contains intentional sleep. These overlapping weights include
waiting stacks and are not CPU-time totals. Scheduler delays and the cause of
callback gaps remain unresolved; the samples prove owner coverage, not cause.
SBC-1-AC1 passes coverage with those limits.

## Fixed-input comparison

`captured-inputs-frames.json.gz` contains one resolved template and 338 raw
hero/logo selections from the public startup path. Capture runs separately
from sampling and timing. `candidate.py` implements the proposed playback-local
static strips outside production. `probe.py` compares the current reference
against that candidate, then retains every visual until each trial ends.

Run the pinned-version probe from the repository root:

```bash
PYTHONPATH=/tmp/hermes-stt-tte-0140:. venv/bin/python \
  specs/startup-composition-verification/probe.py --benchmark
```

All 1,054 frame comparisons pass across 11 fixtures. Checks cover row counts,
cell widths, glyphs, style attributes, colors, links, original plain text, and
height. Captured frames run at widths 80, 139, and 180. Synthetic fixtures add
short-terminal geometry, disabled logos, wide and combining prefixes, unsafe
boundaries, tabs, trailing spaces, blank rows, folding, and overlap. Unsupported
cases use the reference path; both wider captured fixtures use no fallback.

After one warmup per implementation, five pairs alternate order. Every trial
includes fresh preparation and the complete 338-frame sequence. Allocation
tracing runs in a separate pair. `probe.json` retains all trial values.

| Measure | Reference | Candidate |
| --- | --- | --- |
| Median composition wall time | 3.428293 s | 0.884801 s |
| Median process CPU time | 3.428051 s | 0.884766 s |
| Peak traced allocation | 122,377,131 bytes | 35,664,880 bytes |

Candidate wall time falls 74.2%. CPU time and peak allocation decrease. This
passes the proposed cost gate; it does not measure terminal paint speed.

## Public-entry comparison

The recorder's `--candidate` mode substitutes the scratch compositor through
the existing public dispatcher. It compares each submitted candidate result
with the current reference before returning the prepared visual. The hook adds
comparison overhead and supplies no production startup speed claim.

```bash
uv run --no-project --with pyte==0.8.2 python \
  specs/startup-launch-verification/run.py \
  --tte /tmp/hermes-stt-tte-0140 --label public-candidate \
  --mode hooked --candidate --output specs/startup-composition-verification
```

`public-candidate.json.gz` records 309 successful comparisons and zero fallback
frames. Loaded metadata confirms TTE 0.14.0 and Textual 8.2.8. The completion
log reports `max_wall_s`; this comparison run does not pass runtime acceptance.
SBC-1-AC2 passes selection. SBC-1-AC3 remains unverified until production
integration, targeted regression checks, and the unchanged terminal gate run.


## Production integration and pending verification

`hermes_cli/tui/startup_compositor.py::PreparedStartupBanner` implements the
selected candidate. Fresh generation, prelaunch adoption, cached replay, and
post-fade call `_process_raw_frame` in `cli.py`. The reference remains the
fallback. The frozen scratch implementation remains as historical benchmark
evidence; `test_production_matches_frozen_candidate_to_preserve_selected_output`
compares both copies.

The baseline bounded regression set has 739 passes and 39 failures. The first
post-change set has 756 passes and 39 failures, including two changed failure
IDs. `failure-comparison.json` preserves both sets. The two new failures assert
reference-splice calls that prepared composition replaces. Their tests now
inspect displayed frames with a real template. Both pass individually. All
13 new functions (17 parameterized cases) also pass by individual node ID.
No tests skip or xfail in those runs. The user authorizes the third bounded
regression on 2026-10-17. It finishes with 758 passes, 37 failures, two warnings,
and no skips or xfails in 55.87 s. No failure ID is new against the baseline.
Both baseline startup timing failures now pass. The 37 remaining failure IDs
match baseline IDs; this comparison does not establish unchanged failure causes.

[The command record](third-regression-command.json) names revision
`a9017a15853c2e4dfc8c37472d884a4e57f08fca`, the exact bounded test list, and UTC
start and finish times. The canonical test runner uses the existing checkout
virtual environment without a TTE override. [The output](third-regression.log)
and [the comparison](third-regression-comparison.json) retain the result.
The full repository suite remains excluded under the project's bounded TUI
workflow.

The unhooked tmux batch finishes on 2026-10-17 (UTC 01:08:29Z to 01:11:07Z),
on checkout revision `fbedaccb11c` plus the uncommitted integration. All 12
starts pass: 3 first and 3 second starts for each of TTE 0.14.0 and 0.14.2.
First starts take 6.05 s to 6.45 s with `stop=exhausted`. Second starts take
5.71 s to 6.14 s with `stop=cache`, and hero and logo caches hit on all six.
Each start shows a white redraw capture. `runtime.json` holds the 12 records.
The runtime script records package paths from a separate interpreter with the
same launch environment; timed children load no recorder or profiler hooks.
This environment check alone does not prove same-process loaded paths.
SBC-1-AC3 passes its terminal gate. Combined runtime acceptance (SOP-T6)
remains unverified.

Compilation, whitespace checks, and shared skill-link checks pass. Existing
silent catches in `cli.py` remain outside this change, including optional
imports, logo-settle fallbacks, scrolling, and teardown. New compositor errors
log a traceback and use the reference; a reference failure propagates. The
initial copied module had an indentation error, which compilation found and
the current code fixes. Four initial integration assertions used an unset
mock template; the corrected fixture passes their individual checks.
