# SEA-3 live-terminal evidence (STE-T8)

**Status:** in progress. No acceptance claim yet.
**Harness:** `specs/stream-effects-verification/live_terminal/` at commit `158a505c782`.

## Invocation

```bash
venv/bin/python specs/stream-effects-verification/live_terminal/live_terminal_matrix.py \
  --out /home/xush/.hermes/ste-t8-verification/run1 --all --pairs 3 --seconds 60
```

Started 2026-10-17T02:55:50Z, serial, on one host. The run resumes from `run1/ledger.jsonl`
if it stops. Raw samples stay outside the repository in `run1/runs/<cell>/pair<N>/{control,effect}/`.
Each pair is one control run (effect `none`) and one effect run, back to back.

## Cells

2 sizes (80×24, 160×48) × 2 skins (`hermes`, `mono`) × 2 motion modes (normal, reduced)
× 13 registry effects (`none` and 12 enabled effects) = 104 cells, three pairs each,
312 pairs. At about 3 minutes per pair the run takes about 15.6 hours.

## Run protocol (60 s window, started at the first Enter)

- Boot and wait for the prompt, then one prompt starts a streamed turn (reasoning, then the corpus).
- Input-latency probe every 1 s from 4 s: type one non-corpus character, time its first
  appearance in the tmux pane byte stream, then send BSpace.
- Scripted steps at 8 s (wheel up 6, then a 400-tick wheel-down burst to rejoin the live edge),
  16 s (resize +10×+4 and back), 24 s (F1 overlay open and close = hide/show),
  38 s (Esc = abort), 40 s (second prompt, which the server ends after 14 s = flush path).
- After the window: 2 s settle, then a 5 s idle observation by SIGUSR1 probe dumps.

## Harness facts and deviations

- The skin's `stream_effect:` line overrides `terminal.stream_effect.enabled`
  (`widgets/_stream_effect.py:_stream_effect_cfg`). The harness sets the effect in a scratch copy of the bundled skin
  under `HERMES_HOME/skins/` with `HERMES_DESIGN_MD_SKINS=1`. `probe.json` records the resolved `effect_cfg`.
- Esc aborts a running agent only with the output pane at the live edge and no overlay open. Ctrl+C does not.
- Textual writes to stderr: never redirect stderr of the launched process.
- Missed latency probes (not displayed within 2 s) count as 2000 ms samples and are listed in `latency_ms.missed_at_s`.
- Effect-owned idle subscribers are matched by name (`EFFECT_OWNED` in the harness); raw names stay in each record.
- The tmux pane is the terminal. No outer terminal emulator renders the bytes, so emulator paint cost is not measured.
- "Concurrent synthetic tool output" is not implemented: the fake server emits no tool calls. This is a gap.
- Source/copy and geometry assertions are not implemented. Only lifecycle assertions run
  (abort stops the agent, second turn starts, flush turn completes, overlay closes).
- Retained and peak allocation use `VmRSS` and `VmHWM`, not `tracemalloc`, to avoid timing distortion.
- No pre-change-revision comparison of short-label paths is run by this harness.
- Whole-frame time is the duration of `Screen._on_timer_update`, which includes layout, compositor refresh, and the terminal write.

## Results

Pending. Smoke pairs (30 to 60 s, single cell) showed controls that already miss absolute targets
(for example 160×48 `mono` reduced: control frame P95 92 ms). These are harness checks, not evidence.
