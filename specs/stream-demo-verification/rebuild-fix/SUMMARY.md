# STREAM pane readiness repair — 2026-10-24

The reported CLI crash is fixed. The final bounded selection passes 348
tests without failures, errors, or skips. CHROME implementation has not
started; the user directs work to stop before that implementation.
The full repository suite and CHROME runtime acceptance remain unverified.

## Cause and change

`rebuild()` replaces the pane list before its deferred `restart()` callback
creates input assemblers and resource reservations. Mount can complete
before restart. The frame driver then calls `feed()` on a mounted pane with
`charge=None`, producing the reported `NoneType.resize` exception.

The demo keeps `_run_ready` false during replacement and initialization.
Restart waits for mounting and initializes every pane before enabling
arrival admission. This prevents both early admission and the exception.
The production presentation library and CHROME files stay unchanged.

## Automated verification

The base is `a901e855095` plus this repair. [Results](results.json) owns
current source hashes, environment, limits, and individual run counts.
Linux runs Python 3.11.13 and Textual 8.2.8. Resource limits remain one CPU,
4 GiB RAM, zero added swap, Nice 19, and idle I/O. Existing test timeouts
remain unchanged. The default full suite includes the prohibited complete
TUI directory; the same eight-file targeted selection replaces it.

The baseline records 347 passes and one new regression failure. The first
fixture ends its source before the readiness interval; an extended fixture
detects early admission but does not reproduce the exception. The corrected
fixture delays only the restart callback while normal mounting completes.
It reproduces the exact exception at `self.charge.resize(...)` before the
source fix. After the fix, that single regression passes. The final
selection passes all 348 tests, including 24 demo cases. No case is skipped.

The regression runs with this full node ID:

```bash
HERMES_TEST_WORKERS=0 scripts/run_tests.sh tests/tui/test_demo_stream_effects.py::test_sde_rebuild_waits_for_panes_before_admitting_arrivals -q
```

Both bounded selections run these files serially through the same wrapper:

- `test_demo_stream_effects.py`
- `test_stream_presentation.py`
- `test_character_pacer.py`
- `test_timer_pacer_lifecycle.py`
- `test_stream_effects.py`
- `test_stream_effect_config.py`
- `test_stream_effect_rendering_contract.py`
- `test_se_stream_effects_wire.py`

All paths are under `tests/tui/`. Ruff and `git diff --check` pass.
The earlier terminal matrix covers the preceding source revision. This
repair renews readiness, regression, and CLI evidence; it does not repeat
the complete twelve-cell terminal matrix or claim production performance.

## Reported CLI and recovery checks

[The wrapper](run-cli.sh) launches the reported arguments through the
existing virtual environment in a real 160x48 tmux/xterm PTY:

```bash
venv/bin/python scripts/demo_stream_effects.py --effects glitch_morph,nier,zalgo,generator --tps 60
```

The run remains live through virtual time 100.48 seconds. Real `g`, `a`,
`g`, `r`, and `g` key events rebuild or restart the panes without a crash.
`cli-streaming.ansi` records continued arrivals and reveal after those
events. Quit exits zero. Terminal settings match before and after exit,
and the shell reads `restored-input`. The result manifest records those
checks. No provider or CHROME host starts.

Revert this readiness guard with its regression to recover the prior
revision; that revision retains the reported crash. This repair changes
no dependency or durable user data. Canonical TUI skill entries describe
the mounted-but-uninitialized interval and its regression fixture. Memory
writes are skipped because source, tests, and git retain these facts.
No exception handler changes, and the changed demo has no silent catch.
