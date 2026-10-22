# Session presentation integration, 2026-10-22

The continuation repairs command output after a completed turn and verifies
startup recovery from tracked source. All 446 owner cases pass. The 12 native
settings have passing coverage; geometry setup times out in the initial matrix
and first isolated rerun before passing its second, observed rerun. Series
acceptance remains partial. The writer-delay cause, extra 100×32 resize,
real providers, independent dependency installation, live-profile recovery,
earlier geometry and fallback causes, and separate performance gates remain
unverified.

The [series index](../../2026-10-20-session-presentation-index.md#series-integration-continuation-2026-10-22)
owns SPR-T6-I1 through SPR-T6-I4. The [handover](../../2026-10-20-session-rendering-implementation-handover.md)
owns the current stopping point. The startup children retain SU-AC1 through
SU-AC4; this report records integration evidence without changing those
requirements. Raw logs, XML, terminal bytes, captures, and scratch profiles
remain local. The [sanitized record](verified.json) retains results and source
hashes.

## Command failure and repair

The saved post-turn `/quit` traceback stops in the command echo, before
`process_command`. A native `/status` reproduction isolates the same path.
The rejected event and current identity have the same session, generation,
and capture. The event retains the completed turn ID; the current turn is
`None`. This is a runtime command-boundary failure.

The serialized CLI process reader now drains the prior accepted prefix with
the existing `policy.shutdown_drain_ms` deadline. It then calls the existing
`StreamIngress.bind_turn()` before command output. Provider readers retain
their bindings. No stale validation, archive schema, timeout, credential
policy, or admission rule changes. `docs/output-history-c.md`, Contract
owners, retains capture and session ownership; `docs/streaming-concept.md`,
I-1 and I-2, retains archive publication and delivery ownership.

The new native pytest case fails before repair with `StreamDeliveryError`
reason `stale`. After repair, `/status` reaches dispatch and returns true;
`/quit` reaches dispatch, returns false, and exits 0. The existing isolated
late-reader case passes. The native probe records input submission, rejected
event identities, and command dispatch.

One focused attempt and the first clean owner renewal time out in the probe.
The clean trace shows `/agents ` in the composer, with no command submission.
Enter accepts an old autocomplete choice before the options refresh. The
revised probe types each command, checks the exact composer text, then uses
the existing Ctrl+S explicit-submit binding. Its focused check passes in both
the working tree and the fresh candidate snapshot. `/help` opens a local
overlay, so that initial diagnostic does not test CLI queue dispatch.

Scratch native launches set `TIRITH_ENABLED=false` to prevent unrelated
binary downloads. Earlier attempts inherit the product's download default;
their temporary profiles remain outside the commit. The observer changes
add no production behavior or dependency.

## Clean source and recovery

The checks use Git tree archives without a branch change or a worktree.
Separate private Git indexes compare every tracked file against the owning
tree before and after verification. The candidate archives contain 9,276
tracked files. Fresh imports of `cli`, `HermesApp`, and `tools.mcp_tool`
resolve inside the snapshot. The snapshots share the existing virtual
environment; this is clean-source coverage, not a fresh dependency install.

The first candidate tree is `e9404e374f95246b5a3839b2ca611d078c1a6b5f`.
The revised probe tree is `d4c8b76db14bedc19c5b33833dabd60c1350aa68`.
The runtime repair is identical in both trees; the probe changes native
command submission. Tracking and skill updates follow those source snapshots.

Recovery reverses the complete difference from the first candidate to
`6485677acd14fcf0910db8bf51fefccffd6c6ae3`, the startup commit's parent.
All 9,270 tracked files match that parent. This removes deferred startup and
the command repair together. The current checkout, user profiles, and branch
remain unchanged. No stored-data migration occurs.

The recovered public launch paints nothing during the held 30-second MCP
handshake. After release, it paints saved history at 32.302 seconds from
spawn and exits 0. The recovered `hermes_cli.main` hash matches the earlier
original-dispatch comparison. The recovery probe only adapts observer fields
absent before startup and copies the recovered dispatcher unchanged. Public
`--help` prints usage and exits 0. Independent dependencies, real providers,
and recovery from a live user profile are excluded.

## Test results and resources

The seven-file baseline passes 445 cases with zero failures, errors, or
skips. The first clean renewal records 445 passed and one new probe timeout,
with zero errors or skips. The user approves a third owner run and native
matrices under WR-009 after the revised regression passes focused checks.
The approved final owner run passes all 446 cases, with zero failures,
errors, or skips. Source hashes match before and after; all memory-limit
event counters remain zero.

| Native matrix | Result |
| --- | --- |
| Startup | Four cases pass at 80×24 and 160×48, including held exit, one released provider-stub turn, `/status`, and `/quit`. Local readiness is 2.915–3.055 s. |
| Rendering | Four cases pass with default and mono skins at both sizes. Each records three clipboard checks and the inherited cutoff. |
| Geometry | Three cases pass in the initial matrix. The 160×48 effects-on case hits the known five-second writer-drain setup timeout, repeats it once alone, then passes the second isolated check with a failure-only observer. |

The failed geometry checks stop before wheel navigation. The second observer
records writer state and thread stacks only after a failed drain; the passing
run emits no timeout snapshot. All four geometry settings have passing wheel,
keyboard, stationary and moving scrollbar, pinned resize, late hint, and late
body-page checks with exact source hashes. The initial matrix remains failed
evidence; no complete matrix rerun occurs. Both permitted isolated repeats
are used. The setup delay's cause remains unverified.

The renewed real SDK stdio check returns in 2.113 s, closes its child and
grandchild, preserves the control process, and leaves no running MCP loop.
Native matrices and isolated checks retain the resource limits and assertions.
Final tracked snapshot bytes and current runtime hashes match after all runs.

Each test runner verifies two CPUs, 6 GiB RAM, zero added swap, Nice 15, and
idle I/O before starting. Each owner selection uses one pytest process and
serial files, with the unchanged 30-second per-test timeout. Diagnostic runs
overlap owner selections during investigation; final renewal and native
matrices run sequentially. No desktop responsiveness claim follows.

The full default suite and whole TUI directory do not run under the project's
targeted Textual rule. The 12 pre-existing status-widget failures from the
startup report remain outside this seven-file selection. This report does
not claim that the full repository suite passes.

## Remaining work and hygiene

The extra 100×32 resize remains assigned to SPR-T6. Source inspection finds
that HermesApp's debounce timer and Textual 8.2.8's screen-resize timer both
use `_resize_timer`. This is a concrete collision to test; this continuation
does not prove its role in the historical missing pane event or change it.
The recurring setup-drain delay belongs to SPR-T6. `ArchiveWriter.drain`
returns false when records remain pending at its deadline or its failed flag
is set. The failed runs retain neither writer state nor stacks, so inspection
cannot distinguish those conditions. The next diagnostic must retain both
at the failing boundary; the completed observer run supplies no causal proof.
The two historical continuity failures retain their owners. The separate
33 ms paint gate, whole-launch performance, SPR-T3
spacer acceptance, fallback causes, and SPR-T4-MIX4 optimization stay open.

The canonical TUI skill records the command boundary and native fixture
method. Memory writes are skipped because code, tracking, evidence, and
skill notes contain the new facts. Existing exception handlers remain
unchanged: `cli.py` has 424 handlers, including 128 pass-only bodies.
Four existing `PLW1514` encoding findings remain; new test and probe Ruff
checks pass. Compilation, 146 local link targets, whitespace, and shared
skill links pass. Staged source checks confirm the verified runtime bytes.
