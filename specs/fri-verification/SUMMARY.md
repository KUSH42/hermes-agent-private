# FRI implementation evidence

FRI's 18 named tests expand to 96 passing cases. The combined targeted
comparison reports no new failure. FRI-4-AC4 failed in the first run because
the real read body showed its raw envelope. RFB-1 fixed that body, and the
[re-run](#re-run-after-rfb-1) passes. The sections below keep the first-run record.

## Revision and environment

The baseline uses `edb4fcbab46` in the main checkout. The implementation uses
an isolated checkout at that revision plus the FRI changes. The default suite
runs against each checkout without changing either runtime during its run.
The six runtime and test files are integrated into the main checkout; their
SHA-256 hashes match the tested isolated checkout. The post-change default suite times out at 98%; the full failure comparison
remains unverified.

The environment is Linux 6.8.0-146-generic, x86_64, glibc 2.39, Python 3.11.13,
pytest 9.0.2, and Textual 8.2.8. The test wrapper sets UTC, C.UTF-8,
PYTHONHASHSEED=0, and four workers, and removes credentials.

## Automated acceptance

The command combines the commands in FRI-T1 through FRI-T4 without repeating
shared files:

```bash
scripts/run_tests.sh \
  tests/tui/test_file_result_model.py \
  tests/tui/test_tool_call_lifecycle_regression.py \
  tests/tui/test_tool_body_compose.py \
  tests/tui/test_tool_result_parse.py \
  tests/tui/test_content_classifier.py \
  tests/tui/test_render_search_overhaul.py \
  tests/tui/test_tool_body_renderer_regression.py \
  tests/tui/test_renderer_registry_streaming.py \
  tests/tui/test_invariants.py
```

The baseline omits the new test file: 463 passed, 3 failed, 1 skipped.
The implementation reports 559 passed, 3 failed, 1 skipped. All 96 FRI cases
pass, including the four mounted completion cases and existing read forwarding.
The N2 pagination regression passes. The skipped test is
`TestB4FilenameColor::test_filename_default_text_color`: the old TUI skins
directory is absent (`skins dir not found`). The unchanged failures are:

- `test_tool_result_parse.py::test_web_result_open_url_shown_when_url_present`
- `test_tool_body_compose.py::TestB1ActionChipsRow::test_action_chip_copy_err_has_error_class`
- `test_tool_body_compose.py::TestB1ActionChipsRow::test_action_chip_text_format`

The wrapper's default suite runs once before and once after the change, each
with a 1,200-second limit. The baseline finishes in 1,069.87 seconds: 38,340 passed, 2,987 failed,
166 errors, 112 skipped, 2 xfailed, 264 warnings, and 4 reruns. The post-change
run collects 41,702 cases and times out at 98% after 1,200 seconds (exit 124).
It emits no final summary or failure node IDs. The unfinished tests cannot be
named from the progress-only log; all tests outside the completed targeted
command remain unverified for regression comparison. No third default-suite
run is attempted. Their logs are
`~/.hermes/tui-e2e-harness/evidence/fri/full-suite/baseline-console.log`
and `post-change-console.log`. The [manifest](full-suite-manifest.json)
records their SHA-256 hashes and outcomes. Both durable copies match the
original `/tmp/fri-verification/` logs byte for byte.

The [baseline log](baseline-targeted.log) and
[implementation log](final-targeted.log) preserve the exact test output.

The first FRI run reports 95 passed and one incorrect color assertion.
The assertion compared Rich's `Color` object with a string. After correction,
the named single test passes, then the combined targeted command passes all
96 FRI cases. The model's named single test also passes its 28 cases.
No production change follows those results.

## Real-terminal acceptance

The synthetic provider issues real `search_files` calls for files-only, count,
empty, and truncated content output, followed by one real `read_file` call.
Each run starts the installed `hermes` entry point in tmux with a scratch
`HERMES_HOME`, file tools only, `TERM=tmux-256color`, and a 120x40 terminal.
No remote model service is used. The provider and captures live under
`~/.hermes/tui-e2e-harness/`; the reusable procedure is
`~/.hermes/tui-e2e-harness/fri_acceptance.py`. Set `FRI_ROOT` to test an
isolated checkout and `FRI_HISTORY_MODE=legacy` for legacy mode.

The fixture has two text files containing three `needle` lines. The truncated
content call uses `limit=1, context=1`. Positive context makes the producer
fetch more than the page limit and emit its real truncation trailer. The first
probe used `limit=1` alone and did not produce a trailer; it does not prove
truncated-content acceptance.

| Run | Capture directory under `~/.hermes/tui-e2e-harness/evidence/fri/` | Result |
| --- | --- | --- |
| Initial implementation probe | `20261015T215418Z/` | Five calls complete; content output is not truncated, so that part is unverified |
| Archive mode | `20261015T215517Z/` | Files and count rows, `(no matches)`, and truncated content render without the search envelope or trailer; read summary is `43b`; read body shows raw JSON |
| Legacy mode | `20261015T215518Z/` | Same result as archive mode |
| Unchanged baseline | `20261015T215612Z/` | Same raw read body; read summary measures the envelope |

Each directory contains `results.json` with the producer output, timestamped
terminal captures, `final.term`, and `result.json` with environment details.
For search rows and the empty body, inspect the archive run's middle captures.
For the truncated content and read body, inspect `final.term`. All five real
tool calls complete in each run.

Sanitized copies preserve the [search rows](archive-search.term),
[archive completion](archive-final.term), [legacy completion](legacy-final.term),
and [unchanged baseline](baseline-final.term). Fixture paths are redacted.

FRI-4-AC4 was **failed**, not waived, in this first run. Read-body changes need a separate scope
decision because FRI's summary and exclusions limit the read change to size.
Real-provider behavior remains unverified.

## Static checks and existing debt

The implementation compiles. `git diff --check` passes.
`ruff format --check` passes for the two new Python files.
The package formatter in `docs-writer` is unrelated to this Python change.

`ruff check --select=F841,F821,F811 hermes_cli/tui/` reports 37 errors both
before and after the change. No new error appears in the changed code.
`vulture hermes_cli/tui/ --min-confidence 80` has identical output before and
after the change, with no finding in the new module or changed methods.
Existing static findings are not repaired by FRI.

The default suite regenerates four tracked web-renderer SVG snapshots. Those
artifacts are restored after both runs. Unrelated stream-effects spec
files appear during testing and remain untouched. The implementation source
hashes still match the isolated checkout after integration.

Existing silent catches remain outside the change: `cli.py` has 130 handlers
with a direct `pass`; `content_classifier.py` has one; `search.py` has three.
The search JSON parsers also return `None` on decode errors. Several existing
handlers explain their fallback in comments. FRI adds no silent catch; the new
interpretation owner logs decode errors with stack traces at debug level.

The spec already reports concept drift and duplicate search parsing. This
implementation follows the new file-result owner for `search_files` and keeps
the existing generic owners for other tools. No concept changes are made.

## Rollout and recovery

The change stores no new durable data and changes no producer output.
Revert the implementation commit to recover previous rendering. Archived
results keep their original payload. No deployment or push runs.

## Tracking and maintenance

The FRI spec, completion plan, handover, catalog, and canonical TUI skill are
updated. Ten automated criteria pass. FRI-4-AC4 failed in the first run and passes in the
re-run after RFB-1. The implementation is complete, and acceptance is passed. A10 closes
with this re-run. No review loop restarts and no concept changes occur.

A feedback memory records the user correction to write test evidence to a
file. Its pointer is added to the project memory indexes. Other memory writes
are skipped: source and this evidence contain the remaining new facts.
The existing mounted-view feedback remains valid. No dependencies are added.

## Incremental result capture

The initial runs save console output, but pytest defers failure details until
the final summary. The post-change timeout therefore loses failure IDs.
The user corrects this evidence capture on 2026-10-16 ("*to a file").

[The report plugin](result_log.py) writes a line-buffered JSONL record for each
setup, call, and teardown report in the pytest controller. Workers do not
open the file, so xdist does not duplicate or interleave reports. Each record
has a UTC timestamp, node ID, phase, and outcome. The target must be a new file.
A missing `session_finish` record identifies an unfinished run.

Run the wrapper with the plugin before starting a long suite:

```bash
FRI_EVIDENCE_DIR="$HOME/.hermes/tui-e2e-harness/evidence/fri/full-suite"
FRI_RUN_ID=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$FRI_EVIDENCE_DIR"
PYTHONPATH="$PWD/specs/fri-verification${PYTHONPATH:+:$PYTHONPATH}" \
  timeout 1200 scripts/run_tests.sh -p result_log \
  --fri-result-log "$FRI_EVIDENCE_DIR/$FRI_RUN_ID-results.jsonl" \
  > "$FRI_EVIDENCE_DIR/$FRI_RUN_ID-console.log" 2>&1
```

For a scoped run, pass test paths after `scripts/run_tests.sh`. This optional
plugin changes no production code and is not loaded by the default test command.

A synthetic probe runs one passing test, one intentional failing test, and
one long test. The eight-second timeout returns 124. The
[probe file](capture-timeout-probe.jsonl) preserves both completed call
outcomes and the failure ID, without a session-finish event. This expected
probe failure is separate from the FRI regression results.

A separate run of `tests/tui/test_file_result_model.py` with this plugin passes
all 96 cases in 5.18 seconds. Its [result file](fri-results.jsonl) contains 290
records: session start, 288 test-phase reports, and session finish. No test is
skipped. These checks verify capture; they do not complete or reconstruct the
earlier full-suite comparison. No third default-suite run is made.

Final document checks pass for 1044 local targets and 25 heading
anchors in FRI tracking, evidence, the catalog, and the TUI skill. The memory
index has 107 pre-existing missing local targets; its missing-target set
equals HEAD. The new feedback target exists, and the three master memory
indexes remain byte-identical. Existing broken memory links stay outside FRI.

## Re-run after RFB-1

FRI-4-AC4 passes on 2026-10-17. The first run failed because the read body
showed its raw JSON envelope. RFB-1 (`2b71d80442a`) decodes that body. The
re-run uses `dev` at `0dab2823dc3`, the unchanged
`~/.hermes/tui-e2e-harness/fri_acceptance.py`, `FRI_ROOT` set to this checkout,
tmux-256color, 120x40, Linux 6.8.0-146, and a scratch `HERMES_HOME`.

| Run | Capture directory under `~/.hermes/tui-e2e-harness/evidence/fri/` | Result |
| --- | --- | --- |
| Archive mode | `20261017T072008Z/` | All five tool results complete. Files, count, `(no matches)`, and truncated content render as rows. The read block shows `✓ 43b` and decoded lines `1|needle one`, `2|needle two`. |
| Legacy mode | `20261017T072028Z/` | Same result. |

No capture contains `total_count`, `[Hint:`, or the `"content":` envelope.
Real-provider behavior remains unverified. The post-change full-suite
comparison also remains unverified. This re-run does not change either item.
