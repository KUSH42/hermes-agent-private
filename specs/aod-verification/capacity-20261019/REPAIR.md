# Shutdown capacity repair — 2026-10-19

The approved repair passes 34 checks with no skips. AOD selection
acceptance remains separate; the owning spec tracks the continuation.

`TranscriptService.finish_close` now catches parser-drain `CapacityError`
separately from storage failure. It logs the redacted traceback and finishes
the writer with interrupted capture state under the existing deadline. Raw
admitted source remains recoverable. Other unexpected failures propagate.
The archive path stays owned by `docs/streaming-concept.md` I-1.

## Verification

The repository runner uses Python 3.11.13 on Linux, serial execution, the
unchanged 30-second test timeout, and systemd resource limits. The resource
ceilings are two CPUs, 6 GiB RAM, zero swap, and 256 tasks, with Nice 15 and
idle I/O priority. Full repository and TUI-directory suites are excluded by
project policy.

| Evidence | Result |
| --- | --- |
| `baseline.xml` | 30 passed; original backpressure teardown fails with `CapacityError`. |
| `regression-before.xml` | First fixture fails its interrupted-state assertion; a lone tail reuses an entry and does not force metadata allocation. |
| `regression-corrected.xml` | Corrected fixture reproduces metadata allocation failure before the repair. |
| `regression-after.xml` | Corrected single regression passes after the repair. |
| `final.xml` | 34 passed, zero failed, zero skipped. |

The baseline runs `tests/tui/test_output_panel.py` and
`tests/tui/test_transcript_lifecycle.py`. The final run adds
`tests/tui/test_transcript_capture.py::test_shutdown_cannot_resurrect_widgets`
and `tests/tui/test_invariants.py::test_ilex_2_no_untagged_swallows`. Both use
`scripts/run_tests.sh`, `HERMES_TEST_WORKERS=0`, `-q`, `--tb=short`, and
`--junitxml` with the corresponding evidence path.

The new regression checks raw source, recovery ranges, interrupted capture
state, writer termination, and workspace/cache reservation release. It
commits a prefix before retaining a tail, then holds all available ledger
bytes. Its cleanup closes the writer even when the baseline fails.

## Hygiene and scope

The canonical TUI skill records the shutdown and fixture rules. Link checks
and whitespace checks pass. The handover memory pointer is updated; its
index path stays valid. New project, feedback, and user memories are skipped:
tracked source, skill, and evidence already own these facts. No dependency,
concept, or durable format changes occur. Existing exception catches remain;
the coalesced display-wake catch documents why it keeps no traceback. No
deployment applies. Reverting the isolated repair restores the prior
shutdown behavior without changing stored archives. Nothing is pushed.
