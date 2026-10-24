# STREAM demo verification — 2026-10-24

The [pane-readiness repair](rebuild-fix/SUMMARY.md) supersedes the original
readiness result below. It owns the current source hashes, the reproduced
CLI crash, 348 passing final cases, and renewed CLI evidence. CHROME remains
unimplemented at the user's stop instruction.

The demo implements SDE-T1 through SDE-T4. All eight scoped criteria pass.
The base is `f64d68f8d75` plus the changes hashed in [results](results.json).
Production performance, provider behavior, and the CHROME children remain
outside this result. Xterm's selected font lacks the emoji fixture's glyph;
the decoder retains the cluster, and combining accents and CJK text render.

## Automated checks

Linux runs Python 3.11.13 and Textual 8.2.8. The seven-file baseline passes
324 cases. The final eight-file selection passes 346 cases, including 22
new demo cases, without failures, errors, or skips. Each file runs serially
through `scripts/run_tests.sh`, `HERMES_TEST_WORKERS=0`, `-q`, and its
`--junitxml` path in this directory. The result manifest names every file.
The default repository suite includes the prohibited full TUI directory,
so these targeted files replace it for this change.

Each new function also runs alone through its full pytest node ID. The
initial focused runs find a missing asyncio marker, an obsolete Static
property, and an incorrect normalized-config key in the new tests. Corrections
pass. These failures precede the final selection; no production regression
appears. After that selection, stronger assertions verify exact 30/120 cps
deadlines and partial decoder refusal during both SGR and OSC controls.
Those six focused cases pass. Twelve further focused cases verify per-pane
arrival admission and pausing during the gradient fade. Production source
stays unchanged; the earlier
final result covers the preceding test revision, and the manifest hashes
the strengthened test revision. No third combined selection runs.

The bounded systemd user services use CPUQuota 100%, MemoryMax 4 GiB,
MemorySwapMax 0, Nice 19, and idle I/O. Preflight confirms `cpu.max` equals
`100000 100000`, `memory.max` equals `4294967296`, and `memory.swap.max`
equals `0`. The host has 28 CPUs and about 12 GiB available RAM; 9.9 GiB
of existing swap is occupied. Existing test timeouts stay unchanged.
These limits do not establish desktop responsiveness or SEA-3 performance.
Ruff and `git diff --check` pass for the changed files.

## Criterion evidence

The new file is `tests/tui/test_demo_stream_effects.py`. Its test names
identify the protected behavior.

| Criterion | Evidence and result |
| --- | --- |
| SDE-1-AC1 | Four rate cases compare all panes, verify exact reveal deadlines, and observe arrival admission before deferred projection callbacks. Checkbox actions toggle production pacing. |
| SDE-1-AC2 | Final-input checks retain split SGR, OSC links, accents, emoji sequences, source styles, and the final grapheme. Pause holds output for one wall-clock second; scale two advances every virtual deadline together. |
| SDE-1-AC3 | Budget one retains one CURSOR registration across panes. Reduced motion promotes accepted text and does not replay it. Both strengthened refusal cases consume emitted units before raising; required reconstruction retains the newline, styles, control continuation, and later arrivals. Rebuild and exit return ledger/group counts to zero. |
| SDE-2-AC1 | Eight effect/pacing/finish-duration cases verify flash's final decorated frame, at least three gradient fade samples, exact canonical styles, a one-second paused fade, cursor removal, zero demand, and stable output ten seconds later. |
| SDE-2-AC2 | Finite settling precedes the hold. Shimmer, breathe, and mixed grids retain their generation through 80 virtual seconds. Existing renderer tests verify cycle behavior. The independent shimmer evidence remains in `../chrome-motion-demo-verification/shimmer/SUMMARY.md`. |
| SDE-2-AC3 | Empty input, final newline, burst promotion, source refusal, restart, rebuild, stale callbacks, and quit pass. Inputs, optional reservations, and subscriptions retire. |
| SDE-3-AC1 | Export parses as YAML, normalizes through SEC-1, and round-trips through production readers. Rates 0.25, 0.75, and 30.5 resolve to 0, 1, and 30. Invalid values retain accepted settings. No user config is written. |
| SDE-3-AC2 | The real-terminal matrix and focused blink observation below verify the six required effects, pacing/cursor states, pause, burst, resize, loop, and exit. Emoji font coverage is excluded as stated above. |

## Real-terminal checks

[The observation launcher](observe_terminal.py) runs the real demo in xterm
390, attached to a dedicated tmux socket under Xvfb display `:93`. This is
a real PTY and terminal emulator. `TERM=xterm-256color` and
`COLORTERM=truecolor` select color output; `NO_COLOR` is unset. A temporary
profile sets 12 cps, cursor enabled, and burst threshold 4096. The fixture
contains an accent, CJK text, an emoji sequence, and a final newline.

Twelve cells cover `none`, `flash`, `gradient_tail`, `decrypt`, `shimmer`, and
`breathe`, with pacing/cursor disabled and enabled. Each cell pauses from
0.45 to 0.95 seconds, bursts at 1.2 seconds, and enables looping at 3.6
seconds. The terminal starts at 160x48; the initial tmux status consumes
one row, so the first app reports 160x47. Resize observations report 120x40
and 160x48. [State observations](terminal-observations.json) retain actual
states, styled text, dimensions, clocks, and generations. Continuous cells
retain their run; finite cells finish and can repeat after the hold.

The launch procedure is:

```bash
Xvfb :93 -screen 0 1920x1080x24 -nolisten tcp
tmux -L hermes-sde new-session -d -s matrix -x 160 -y 48 'bash specs/stream-demo-verification/run-terminal.sh'
xterm -display :93 -geometry 160x48+0+0 -fa 'DejaVu Sans Mono' -fs 11 -e tmux -L hermes-sde attach-session -t matrix
```

Run Xvfb and xterm as separately tracked processes. The
[terminal wrapper](run-terminal.sh) records terminal settings before and
after the app. Their bytes match. The child exits zero, and the shell reads
`restored-input` after exit. [Cleanup](terminal-cleanup.json) records zero
channels, subscriptions, required bytes, and optional bytes.

[The focused cursor launcher](observe_cursor.py) holds one paced character
and 17 pending units. Its cursor carries Rich's `blink` style; actual tmux
output contains SGR 5 before `▌`. The first unfocused xterm captures do not
prove blink. With xterm focused and `-bc -bcn 300 -bcf 300`, twelve captures
at 0.12-second intervals show alternating cursor pixels. Frames
`focused-cursor-0.png` and `focused-cursor-2.png` differ only within
`(606, 41, 612, 60)`, the presentation cursor. This verifies visible blink,
independently of changes to source text or the terminal's hardware cursor.

## Recovery and hygiene

Revert the demo and its tests together to recover the previous preview.
This task changes no durable user data or dependency. The canonical TUI
skill and frame reference record shared-clock admission and required fallback.
Memory writes are skipped because source, specs, and evidence own the facts.
The changed demo has no silent exception handler. Expected input rejection
keeps accepted settings and displays a notice; capacity refusal logs with
a traceback and reconstructs required content.
