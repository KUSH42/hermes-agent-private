# CHROME baseline assertion repairs

Four existing assertions fail before CHROME executable changes at
`6377fc0d1cb`. The repairs change tests only. Production behavior stays with
its existing owners.

The thinking regression requires the resolved effect during STARTED. Commit
`4f905ed8fc3` replaced its historical static flash label. The SDF regressions
request the first frame before checking the lazily created baker's timeout.
The skin regression requires a warning for unsupported shorthand hex and
checks that the loader preserves its raw value.

The four-file baseline records 144 passing tests and four failures across
`test_demo_stream_effects.py`, `test_nameplate.py`,
`test_nameplate_thinking.py`, and `test_polish_animation.py`. Each repaired
test passes in its own invocation. The final four-file result is 148 passes,
with no failures, errors, or skips. Evidence is recorded in
`preexisting-final.log` and its four JUnit XML files.

All invocations use `scripts/run_tests.sh`, `HERMES_TEST_WORKERS=0`, serial
files, and unchanged test timeouts. The verified systemd cgroup settings are
`cpu.max=100000 100000`, `memory.max=4294967296`, and `memory.swap.max=0`.
Nice is 19 and I/O scheduling is idle. The full repository suite does not
run because its default collection includes the prohibited full TUI run.

The changed polish file already contains silent catches in its unrelated
APR-1 simulations and orchestrator test. This repair leaves those blocks
unchanged. No exception handler or dependency changes. Canonical TUI skill
guidance records the test contracts. Memory writes are skipped because code,
tests, and git history retain every finding and decision.
