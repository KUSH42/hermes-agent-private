# CMD-T3 evidence: layout, keys, and budget control

**Date:** 2026-10-24
**Revision:** working tree on `be3d425aaa1`, branch `dev`.
**Environment:** Linux, Python 3.11.13, Textual 8.2.8.

## Results

CMD-3-AC4 passes at 160x48 and 100x30. The mounted test checks main and
preview child order, total sidebar widths 64 and 36, initial and restored
focus, F2 from a focused input, reduced-motion toggle, effective budget 2,
and invalid input with unchanged budget. The opaque modal blocks F3.

The five-file baseline passes 157 tests. The final set passes 158 tests,
with no skips. Each file runs serially through `scripts/run_tests.sh` with
`HERMES_TEST_WORKERS=1` under `systemd-run --user`: CPUQuota=100%,
MemoryMax=4G, MemorySwapMax=0, Nice=19, IOSchedulingClass=idle.
The checked cgroup values are `100000 100000`, `4294967296`, and `0`.
Available memory before baseline is 16735 MiB; the host has 28 CPUs.

Both runs use these targets, one per wrapper invocation:

```text
tests/tui/test_demo_chrome_motion.py
tests/tui/test_demo_stream_effects.py
tests/tui/test_nameplate.py
tests/tui/test_nameplate_thinking.py
tests/tui/test_polish_animation.py
```

Each invocation adds `-q --junitxml=<local result path>`. Local baseline
and final XML files are beside this report and remain untracked.
The new `test_cmd_layout_and_controls_follow_scene_keys` passes alone.
Two preceding focused runs fail due to test assumptions: `size.width`
excludes border and padding; `ctrl+a` moves the input cursor instead of
selecting all. The corrected test uses `region.width` and `ctrl+a, ctrl+k`.

The final set renews CMD-1-AC1/AC2 and CMD-2-AC1/AC2 after the layout change.
The profile test launches the actual command through a PTY with synthetic
external profile data. No real credential enters evidence.
`ruff check --select F841,F821,F811,F401` and `git diff --check` pass.
`agents-links check` passes with no link drift.

## Limits and next work

The full repository suite does not run: the project forbids the whole TUI
directory, and the spec selects the five files above. Policy recording,
resource retirement, failure guards, and the tmux matrix remain unverified.
`#policy-summary` and `#chrome-failure` are placement slots for those tasks.
No graphical-terminal check runs. CMD-T3 does not claim CMD-3-AC2/AC3 or
CMR-1-AC1. Production motion algorithms and concepts have no changes.

Skill maintenance updates the canonical TUI skill and frame reference.
Project, feedback, user, and reference memory writes are skipped: code,
specs, this report, and git history retain the facts without another owner.
No dependency is added. Existing exception blocks in the changed script
explain each expected rejection; no silent catch is introduced.
