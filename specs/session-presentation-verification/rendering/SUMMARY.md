# Session rendering verification

Rendering and complete reasoning copy pass synthetic acceptance on 2026-10-20.
Geometry, startup readiness, earlier paint gates, clean-checkout verification,
real providers, and historical fallback causes remain unverified.

## Tested source and environment

The tested base is `291248b023e`, with the rendering working changes.
[verified.json](verified.json) records source hashes, exact per-file counts,
UTC timestamps, terminal cases, and resource observations. It omits host
names, absolute local paths, raw terminal bytes, and generated home trees.

The environment is Linux, Python 3.11.13, and Textual 8.2.8. Each runner
verifies CPUQuota=200%, MemoryMax=6G, MemorySwapMax=0, Nice=15, and idle I/O.
Files run serially through `scripts/run_tests.sh -n 0`, with one process and
the unchanged 30-second timeout. The final owner run records zero memory
limit or out-of-memory events. These limits do not prove desktop responsiveness.

The working tree includes earlier timer and screen-host changes. They remain
outside this rendering commit. The handover names those files. This evidence
therefore describes the tested working tree, not a clean checkout.

## Acceptance evidence

The [regions child](../../2026-10-20-session-rendering-regions-spec.md) owns
SR-AC1 through SR-AC3. The [copy child](../../2026-10-20-session-reasoning-copy-spec.md)
owns RC-AC1. The [series index](../../2026-10-20-session-presentation-index.md)
keeps the only execution list.

| Criterion | Result | Evidence |
| --- | --- | --- |
| SR-AC1 | passed | Off-page roots, root reentry, separate source sessions with equal IDs, sealed and unsealed collapse, capacity, cancellation, fixed live-tool boundaries, body paging, and resize |
| SR-AC2 | passed | Shared header coordinates, accessible labels, exact widget reservations, code-first eligibility, source-scoped focused reveal, and reachable collapsed controls |
| SR-AC3 | passed | Both widths; formatted prose and code around explicit fallback; prose-newline recovery; unclosed-fence fallback; unchanged stored bytes and projections |
| RC-AC1 | passed | Complete producer bytes, fences and unloaded fragments; root-only and descendant-only targets; recovery cursor on a child; inherited cutoffs; later commits; frozen export; capacity refusal; cancellation charges |

`final-3/` records **562 passed, zero failures, errors, or skips** across
12 owner files. Source hashes match before and after. The selection covers
session rendering, replay, capture, window, copy, code controls, store,
sessions, panel integration, invariants, anchors, and navigation.

`terminal-continuation/` records four passing Linux PTY cases:
80×24 and 160×48, each with default and mono skins. The harness runs the
production `HermesApp.run()` with an offline CLI and clipboard collector.
It uses native Enter for collapse, complete reasoning copy, expansion, and
code copy. It also checks paging, cold root reveal, fixed live-tool order,
inherited source cutoff, and SIGWINCH resize. The 4,756 observed compositor
frames have no duplicate entry identities. This is not a paint-latency gate.

Raw logs, XML, SVG captures, terminal bytes, and generated homes remain local.
The committed JSON contains the sanitized results. The harnesses are
[run.py](run.py) and [pty_probe.py](pty_probe.py).

## Earlier results and repairs

The inherited baseline passes 500 tests, with zero skips. An earlier final
selection reports 532 passed and five failed. Repairs fix reservation removal
by identity, initial region row accounting, detached-host retry, and tagged
intentional stale-read handling. Six focused checks verify those repairs.

The authorized third selection, `final-2/`, passes 561 tests with zero skips.
Caller review then finds two source-key gaps: focused reveal addresses an
owned view, and an inherited body spacer uses a raw ID. Those repairs make
that selection stale. New focused checks verify source-scoped reveal, exact
copy, and inherited body paging before the final selection.

The paging diagnostic initially expects the wrong direction. Its trace shows
that a backward read returns segment sequences `[1, 0]`. A one-record page
therefore starts at the second segment, and its spacer requests the first.
The corrected test checks that request and unchanged reconciliation. Region
reconciliation retains the loaded cursor instead of resetting the body page.

Code-first reasoning keeps the existing `code_can_toggle` eligibility rule.
Its code toggle uses the region's root collapse choice and transfers focus
to the surviving region header. Separate code children retain their controls.

## Exclusions, recovery, and maintenance

The repository-wide suite and whole TUI directory do not run under the
project's targeted TUI rule. No test in the owner selection is skipped.
Geometry, startup readiness, full-series integration, provider behavior, and
older timer/paint gates remain with their existing owners. Historical
fallback causes remain unknown; parser admission stays unchanged.

Recover by reverting this rendering commit. No schema, dependency, archive
migration, or source rewrite needs recovery. Persisted collapse values use
existing metadata. No remote deployment or real-provider request occurs.

Ruff, whitespace, document links, and shared skill links pass. The canonical
TUI skill records source keys, cursor order, collapse focus, and caller rules.
Project, feedback, user, and reference memory writes are skipped: source,
specs, evidence, and the skill own all new facts. Existing silent catches in
`hermes_state.py` rollback cleanup and unrelated window cancellation paths
remain outside this repair. Concept documents remain unchanged.
