# Startup implementation verification

Both startup children pass synthetic acceptance on 2026-10-22. The final
owner selection records **654 passed, 12 unchanged baseline failures, zero
errors, and zero skips across 14 serial files**. All 31 startup cases and
248 invariant cases pass. At that stopping point, series integration, real providers, clean checkout,
recovery, whole-launch improvement, paint latency, and the post-turn `/quit`
diagnostic remain unverified.

The later [integration continuation](../integration/SUMMARY.md) repairs the
command-reader cause of the post-turn diagnostic and verifies clean tracked
source and startup recovery. It retains separate exclusions and failed runs.

[Sanitized evidence](verified.json) owns counts, failure identities, source
hashes, versions, resource limits, and timestamps. Raw logs, XML, terminal
bytes, cell captures, and scratch profiles remain local. The tested candidate
starts at `6485677acd1`; the source hashes identify its runtime changes.
The [series index](../../2026-10-20-session-presentation-index.md#implementation-order)
owns execution. The local-readiness and exit-cleanup children own SU-AC1
through SU-AC4. Review approval and runtime acceptance remain separate.

## Changes and ownership

The runtime adds one CLI-owned readiness gate and final MCP cleanup.

- `HermesCLI._tool_readiness` holds chat before credentials, archive input,
  and agent construction. Initial discovery and failed-job replacements use
  shared daemon jobs. Reloads serialize through the same gate.
- `tools.mcp_tool.get_mcp_readiness()` owns enabled and failed server names.
  Pending, ready, partial, and failed states retain the approved child rules.
- Public dispatch defers discovery only for supported interactive Textual
  launches. Query, image, oneshot, management, and other dispatch paths keep
  their discovery and consent order.
- App retirement ends gate waits and refuses later UI state delivery.
  Pending banners bypass stale MCP cache data. Pending refreshes omit only
  `mcp_status`; ordinary refresh workers retain their zero-argument call.
- Pending user echoes wait with the turn. The existing archive `wait_ui()`
  barrier completes the echo before stream-reader binding and credentials.
- Only `_run_cleanup` requests `shutdown_mcp_servers(final=True)`. Final
  cleanup closes admission and awaits tracked, unregistered connection tasks
  with registered shutdowns. Reload retains the default shutdown path.

No dependency, configuration migration, archive schema, gateway behavior,
provider policy, or concept document changes. The canonical TUI skill records
new APIs and fixture details. Existing memory indexes stay unchanged because
source, contracts, evidence, and skill notes own the new facts.

## Environment and limits

The runner verifies its effective cgroup before starting tests or PTY cases.

| Item | Recorded value |
| --- | --- |
| Python | 3.11.13 (main, Aug  8 2025, 17:07:28) [Clang 20.1.4 ] |
| Textual | 8.2.8 |
| MCP SDK | 1.26.0 |
| Platform | Linux-6.8.0-147-generic-x86_64-with-glibc2.39 |
| CPU ceiling | 200% |
| Memory ceiling | 6 GiB |
| Additional swap | 0 |
| Scheduling | Nice 15, idle I/O, serial files, one active pytest process |
| Per-test timeout | Unchanged 30 s |
| Native terminal | Linux PTY, xterm-256color, 80×24 and 160×48 |

Before the baseline, the host has 28 CPUs and 12,604 MiB available memory.
The limits leave capacity for other work. No responsiveness claim follows
from serial execution. Final owner and PTY source hashes match before and
after; recorded memory-limit events remain zero. No resource-limit stop occurs.

## Functional and native results

The checks cover each criterion without asserting whole-series readiness.

| Criterion | Passing evidence |
| --- | --- |
| SU-AC1 | Two original-dispatch held-handshake comparisons; four native candidate cases with saved source, input, clearing, wheel navigation, resize, and exit |
| SU-AC2 | Shared job and retry; partial setup; held prompt and attachments; no early echo, credentials, or schema; five cancel paths; real queued-action dispatch; one provider-stub request with the discovered tool |
| SU-AC3 | Real SDK before/after stdio process-group check; pending HTTP and stdio cancellation; final admission refusal; close-error and timeout records; default reload checks |
| SU-AC4 | Reload and watcher serialization; retired callbacks and waiters; eager-entry spies; management consent boundary; native exits |

The original-dispatch comparison loads `hermes_cli.main` from
`6485677acd1` while other runtime files remain at the candidate. Both cases
paint nothing before the 30-second held-handshake deadline. They paint after
release at 32.295 s and 32.063 s from spawn. The retained original-module hash
and scratch import path identify this comparison. It isolates the dispatch
wait before CLI construction; it is not a clean-checkout baseline.

All four candidate cases paint saved source and a composer while discovery
remains held. Profiles contain no model credentials. Send cases invoke a
provider stub only after the gate releases.

| Native case | Local readiness from spawn | Provider-stub calls | Result |
| --- | --- | --- | --- |
| 80x24-held-exit | 2.994 s | 0 | passed |
| 80x24-send | 2.941 s | 1 | passed |
| 160x48-held-exit | 2.897 s | 0 | passed |
| 160x48-send | 2.870 s | 1 | passed |

The send cases retain zero model-user writes and no archive turn while held.
Their credential and schema timestamps follow handshake release. Each builds
`mcp_synthetic_ping` into its schema and sends `synthetic prompt` once.
Held-exit cases use native `/quit`; send cases use native Ctrl+C. Original
comparison teardown schedules `App.exit` on its event loop after release.

The pre-change stdio check returns while two synthetic processes survive.
The final check returns in **2.113 s**, with its MCP task done,
session closed, loop stopped, and no surviving child or grandchild. The
control process remains alive. The 15-second close wait, 5-second loop join,
and 2-second orphan wait retain their existing values. Tests preserve the
23-second criterion bound, timeout exclusions, and signal-exit exclusions.

## Baselines and repairs

The renewed selection preserves the baseline failure set exactly.

The initial ten-file baseline records 339 passed, 12 failed, zero errors,
and zero skips. All 12 failures belong to `test_status_widgets.py`. They
remain outside this repair. The two added banner baseline files pass 36 tests.
The full default suite does not run because project rules require targeted
Textual files. The final selection adds startup checks and all invariants.

The first final selection finds three cache-worker compatibility failures
and one attribute-owner guard failure. Cache refresh now passes its optional
argument only on the pending path. Seven readiness reads declare their CLI
owner instead of changing the guard baseline. Six focused cases pass,
including two failed-reload cases. The user approves the third owner
selection under WR-009. The renewed selection records no new failure.

Earlier scaffolding checks expose incomplete UI stub fields and a provider
stub without `interrupt()`. The native observer first reports a mounted view
before saved rows paint; it now requires painted source. Virtual history can
change source while `scroll_y` stays zero, so navigation checks compare source
rows too. The corrected final fixtures pass. These diagnostics remain local.

A separate post-turn `/quit` diagnostic fails with stale stream admission
before command dispatch. Its cause remains unverified; passing Ctrl+C exit
and held `/quit` checks do not explain it. SPR-T6 owns follow-up evidence.

## Static checks and existing catches

Static verification covers source, links, and the existing skill links.

Ruff passes for the new gate, tests, and harness files. The modified Python
selection retains four pre-existing `PLW1514` sites in `cli.py`; the baseline
has the same four. Compilation and whitespace checks pass. The final link
check and canonical skill-link check are recorded with the handover.

The changed runtime files contain 337 pre-existing `except` bodies that only
`pass`, including documented intentional catches. Their counts and base lines
are in `verified.json`. This task adds no such runtime catch and changes none
of those bodies. New discovery and reload exception paths log tracebacks.

## Commands and recovery

The tracked harnesses retain exact test and PTY procedures. For example:

```bash
systemd-run --user --scope --quiet \
  -p CPUQuota=200% -p MemoryMax=6G -p MemorySwapMax=0 \
  nice -n 15 ionice -c 3 venv/bin/python \
  specs/session-presentation-verification/startup/run.py FRESH_DIRECTORY \
  tests/hermes_cli/test_startup_readiness.py
```

Use a fresh evidence directory; the runner refuses reuse. The final JSON
lists all 14 owner targets. `pty_probe.py OUTPUT` runs the candidate matrix.
`pty_probe.py OUTPUT '*' 6485677acd1` runs the two original-dispatch cases.

Recover by reverting the complete startup change. That restores eager
startup and removes final-exit admission together, without an intermediate
deferred launch that lacks cleanup. Preserve configuration and stored data.
No remote deployment or durable-data migration occurs. A revert exercise,
clean-checkout verification, and SPR-T6 integration remain unrun. Earlier
geometry exclusions, real-provider acceptance, SLL performance, and the
separate 33 ms paint gate retain their owners and thresholds.
