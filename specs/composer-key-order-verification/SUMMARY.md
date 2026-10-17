# Composer key-order verification

Both KO-1 acceptance criteria pass. Source base: `c48b8da41a5` plus the KO
source/test diff. Environment: Linux, Python 3.11.13, Textual 8.2.8.

Baseline: the four-file KO-1-T1 command gives 98 passed / 11 failed, zero
skips. Final: adding `test_composer_key_order.py` gives 110 passed / the same
11 failed, zero skips. `failure-ids.json` preserves the comparison. All six
named tests pass individually (12 parameter cases).

The first new-file run has a wrong service-class import; after correction,
the before-fix run has five failures and seven passes. The delete trace
initially observes `insert`; printable input uses `_replace_via_keyboard`.
The corrected trace passes with local handling, fails with reversed order
when local handling is disabled, and passes after exact source restoration.
The unfocused case waits for deferred startup focus before selecting its target.

Live KO-1-AC2: `terminal-result.json` records 40/40 exact composer and pane
checks during a scrolled-up stream, in Linux tmux-256color at 80×24. The
first probe uses a fixed 200 ms capture delay and samples one stale input
and two stale panes. The corrected probe polls for up to three seconds,
records delay, and verifies both composer text and painted text. KO-1-AC2
specifies order, with no 200 ms deadline. The separate SEA-3 input-latency
blocker remains open. Raw runs stay under `/tmp/hermes-ko1-20261017-live1`
and `/tmp/hermes-ko1-20261017-live2`; 40 captures remain in each run.

Ruff F821/F841/F811 passes for `source-hashes.json` paths. Local spec links
and whitespace checks pass. Full TUI-suite execution is excluded by project
instructions. Real-provider behavior remains unverified.

Reproduce with the following command when no tests or STE-T8 matrix run:

```bash
venv/bin/python specs/composer-key-order-verification/live_probe.py --out /tmp/ko1-verification-UNIQUE
```

Ignored local logs: `baseline.log`, `before-fix.log`, `final.log`, and
`delete-mutation.log`. Recovery: revert the KO-1 source block. No persistent
data format changes.
