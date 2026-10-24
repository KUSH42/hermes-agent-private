# Shimmer correction evidence — 2026-10-24

The shimmer amendment passes SER-3-AC3 through SER-3-AC5. Other rendering
acceptance and SEA-3 performance retain their previous owners and results.

The tested base is `64efa2dd1f0` plus the shimmer changes. The
[result manifest](results.json) records source hashes, environment, resource
limits, and per-file results. Source changes after this snapshot require
new checks before a claim about that changed source.

`ShimmerEffect` samples elapsed travel against the preceding source length
before source mutations. It anchors travel at those mutations, so intermediate
frame sampling cannot accumulate a wrap error. Ordinary clear starts at the
left margin; preserving clear and prefix removal retain the sampled position.
Classic terminal methods retain their existing movement algorithm.

## Automated verification

Linux runs Python 3.11.13 and Textual 8.2.8. The bounded baseline passes
359 cases. Five new cases pass individually through these full node IDs:

```bash
scripts/run_tests.sh tests/tui/test_stream_effect_rendering_contract.py::test_ser_shimmer_arrivals_preserve_forward_motion -q
scripts/run_tests.sh tests/tui/test_stream_effect_rendering_contract.py::test_ser_shimmer_wrap_follows_extended_text -q
scripts/run_tests.sh tests/tui/test_stream_effect_rendering_contract.py::test_ser_shimmer_arrival_history_survives_frame_jitter -q
```

The first focused wrap check exposes cumulative floating-point wrap error.
Source-mutation anchors correct it; all five cases then pass. The final
bounded run finds a stale library assertion that requires effect spans on
the initial shimmer paint. The approved reset starts the wave outside the
text, so the corrected test permits that frame and requires subsequent
movement and retained demand. Its six parametrized cases pass individually.
The user authorizes a third bounded run under rule 9. That renewed run
passes all 364 cases, with zero failures, errors, or skips.

Each run executes these files serially through `scripts/run_tests.sh`,
`HERMES_TEST_WORKERS=0`, `-q`, and a per-file `--junitxml` argument:

- `tests/tui/test_stream_effects.py`
- `tests/tui/test_stream_effect_config.py`
- `tests/tui/test_se_stream_effects_wire.py`
- `tests/tui/test_thinking_widget_anim.py`
- `tests/tui/test_thinking_widget_v2.py`
- `tests/tui/test_stream_effect_rendering_contract.py`
- `tests/tui/test_stream_presentation.py`
- `tests/tui/test_character_pacer.py`

The systemd user services use CPUQuota 100%, MemoryMax 4 GiB,
MemorySwapMax 0, Nice 19, and idle I/O scheduling. Preflight verifies
`cpu.max=100000 100000`, `memory.max=4294967296`, and
`memory.swap.max=0`. Available memory is 12,371 MiB across 28 CPUs.
Existing pytest timeouts remain unchanged. The default repository suite
includes the prohibited whole TUI suite and does not run. These bounds
prove resource limits, not desktop responsiveness.

## Terminal observation

The [observation launcher](../observe_shimmer.py) runs the existing demo
in a real tmux terminal at 160x48 with `TERM=xterm-256color` and
`COLORTERM=truecolor`. It uses a temporary profile, the public Loop and
arrival-mode controls, shimmer alone, character arrivals at 8 units/s,
and a synthetic 100-character source. Automatic repeat stays disabled.
The launch command from the repository root is:

```bash
env -u NO_COLOR COLORTERM=truecolor venv/bin/python specs/chrome-motion-demo-verification/observe_shimmer.py
```

The first observation inherits `NO_COLOR=1` and captures grayscale output.
That run does not establish truecolor appearance. The corrected run removes
that override. Eight real terminal captures at 2, 3, 4, 6, 8, 10, 12, and
14 seconds show source growth and a moving gold wave. The highlight moves
from source indices 9–11 with 12 visible characters to indices 0–3 with
20 characters, establishing a wrap during growth. Later samples move through
indices 31–43 and 69–84. The [observations](observations.json) retain counts;
`color-02.ansi` through `color-14.ansi` retain terminal colors and text.
The [terminal settings](terminal.json) record the fixture. `stty -g` agrees
before and after quit, and the shell accepts input after exit. No appearance
or timing claim extends to other terminal sizes or production performance.

## Hygiene and recovery

The TUI skill and frame reference capture the source-anchor and first-paint
rules. `agents-links check` passes. Memory writes are skipped because source,
specs, and this evidence retain all facts; no separate fact needs a memory.
No dependency is added. The existing silent catch in
`stream_effects.py::_get_accent_hex` remains outside this change. Numeric
conversion failures already use the documented fallback and warning.
Revert the shimmer source and its tests together; no durable data changes.
