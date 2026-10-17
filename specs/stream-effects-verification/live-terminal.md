# SEA-3 live-terminal evidence (STE-T8)

**Status:** in progress. No acceptance claim yet.
**Harness:** `specs/stream-effects-verification/live_terminal/` (revision in each `environment.json`).

## Invocation

```bash
venv/bin/python specs/stream-effects-verification/live_terminal/live_terminal_matrix.py \
  --out /home/xush/.hermes/ste-t8-verification/run2 --all --pairs 3 --seconds 60 --base bd3df504454
venv/bin/python specs/stream-effects-verification/live_terminal/summarize_ledger.py \
  /home/xush/.hermes/ste-t8-verification/run2/ledger.jsonl 312
```

The run is serial on one host and resumes from `run2/ledger.jsonl` if it stops. Raw samples stay
outside the repository in `run2/runs/<cell>/pair<N>/{control,effect,base}/`. Each pair is one
control run (effect `none`) and one effect run, back to back. Each `none` cell pair adds one run of
the pre-change revision `bd3df504454` (the parent of the first STE implementation commit
`37d980f59e8`), extracted with `git archive` into `run2/base-bd3df504454/`.

## Cells

2 sizes (80×24, 160×48) × 2 skins (`hermes`, `mono`) × 2 motion modes (normal, reduced)
× 13 registry effects (`none` and 12 enabled effects) = 104 cells, three pairs each, 312 pairs,
plus 24 base runs. A pair takes about 2.6 minutes, so the run takes about 14 hours.

## Terminal

Each run attaches `xterm` (DejaVu Sans Mono 9, on a private `Xvfb` display) to the tmux session,
so a real emulator parses and paints the bytes. The record keeps xterm, X server, and tmux server
CPU seconds separately from the hermes process CPU. `--emulator none` runs the tmux pane alone.

## Run protocol (60 s window, started at the first Enter)

The fake server (`live_terminal_server.py`) follows a per-request plan:

1. Request 1 (first prompt): reasoning, then the corpus for 6 s, then one `execute_code` call that
   prints 150 synthetic lines at 20 ms intervals (synthetic tool output while title motion runs).
2. Request 2 (after the tool result): the corpus until the Esc abort at 38 s.
3. Request 3 (second prompt at 40 s): exactly 72 corpus segments, a fixed 99,920-character source.

Hermes does not stream assistant text while a tool runs, so the tool output overlaps the title
motion and the settle of the first stream's tail, not new assistant tokens.

Scripted steps: 14 s scroll (6 wheel-up ticks, then groups of 40 wheel-down ticks every 50 ms
until the scroll badge goes), 20 s resize (+10×+4 and back), 26 s F1 overlay open and close
(hide/show), 38 s Esc (abort), 40 s second prompt (flush path). An input-latency probe runs every
second from 4 s: type one non-corpus character, time its first appearance in the pane bytes,
send BSpace, and wait until the character leaves the pane.

After the window: 2 s settle, a 5 s idle observation, the geometry capture, then `/copy`.

## Assertions per run (`assertions` in each `result.json`)

| Assertion | Check |
|---|---|
| `tool_output_displayed` | The last synthetic tool line reaches the pane bytes. |
| `tool_turn_continued` | The server receives request 2 (the tool result returned). |
| `scroll_anchored`, `scroll_rejoined_live_edge` | `OutputPanel.scroll_state` is `anchored` after wheel-up and `pinned` after wheel-down. |
| `abort_stopped_agent` | `agent_running` is false 1.5 s after Esc. |
| `abort_kept_live_follow` | `scroll_state` is `pinned` before and after Esc. If not, the harness rejoins the live edge so the flush turn stays visible (finding 5). |
| `second_turn_started`, `flush_turn_completed` | Request 3 arrives and completes; the agent is idle at the idle end. |
| `overlay_closed` | The command overlay closes. |
| `copy_matches_source` | The `/copy` OSC 52 payload, decoded, equals request 3's source after `strip()` (`_assistant_copy_text` in `cli.py` returns the stored response, which drops the trailing newline). |
| `input_cleared_after_each_probe` | Every probe character leaves the pane within 2 s of its BSpace. |

Geometry (`geometry_matches_reference`, pair level): the settled output-panel rows of the effect
run equal the paired control's rows. The row-end scrollbar glyphs are dropped, because the thumb
position depends on the length of the aborted turn above. The base comparison does not gate on
geometry; see the findings.

## Pair verdict (`verdict` in each ledger record)

Absolute targets: input P95 ≤ 100 ms, whole-frame P95 ≤ one `FRAME_POLICY` period, P99 ≤ two.
Idle: no effect-owned subscription and no effect callbacks in 5 s. Every run assertion above.
Relative to the paired control: input P95 ≤ control + 20 ms, CPU ≤ 1.25×, bytes ≤ 2×, geometry equal.
`verdict_base` (`none` cells) applies the relative latency, CPU, and bytes targets to the HEAD
control against the base run. A record passes only if every value in both verdicts is true.

## Recorded measurements

Whole frame (`Screen._on_timer_update`), layout, compositor refresh, widget render
(`StylesCache.render_widget`), effect `render_tui` (per renderer class), terminal write, clock
callbacks (by subscriber), GC spans and overlap, slow-frame causes, CPU seconds, terminal bytes,
input latency, source-to-display delay (server send of each `§<request>.<index>` marker to its
first complete appearance in the time-stamped pane bytes), intended pacer interval and scheduling
delay (`CharacterPacer._tick`), short-label (nameplate and thinking) callback P95, `VmRSS`/`VmHWM`,
and pane captures. Retained and peak allocation use `VmRSS` and `VmHWM`, not `tracemalloc`.

## Harness facts

- The skin's `stream_effect:` line overrides `terminal.stream_effect.enabled`
  (`widgets/_stream_effect.py:_stream_effect_cfg`). The harness sets the effect in a scratch copy
  of the tested tree's bundled skin with `HERMES_DESIGN_MD_SKINS=1`; `effect_cfg` records the result.
- Esc aborts a running agent only with the output pane at the live edge and no overlay open.
- Typing and message submission preserve the scroll state (output-pane scroll-lock spec), so a
  pane left scrolled up stays frozen through later turns. Single wheel ticks (3 rows) cannot catch
  the stream; groups of 40 ticks rejoin in about 0.5 s.
- Textual resolves a non-priority binding such as BSpace at App level after the key bubbles, but
  `TextArea` inserts a printable key at once. A probe character sent right after BSpace can be
  inserted first and then deleted (finding 1), so each probe waits for the input to clear.
- SIGUSR1 dumps every sample and runs on the UI thread; the harness uses it only after the window.
  Checks inside the window use the SIGUSR2 state dump.
- Textual writes to stderr: never redirect stderr of the launched process.
- `setup_home.sh` copies the `display:` block of `~/.hermes/config.yaml` into each scratch home.

## Invalid run 1

Run 1 (`~/.hermes/ste-t8-verification/run1`, started 2026-10-17T02:55:50Z, stopped after 21 pairs)
is invalid and is kept only as evidence of two harness defects. First, its single 400-tick
wheel-down burst did not rejoin the live edge: from 12 s to 58 s every capture shows the same
scrolled-up view ("↓ 1465 new" through "↓ 8477 new"), so effects did not paint for most of the
window. Second, 23 of 40 latency probes per run were lost to the BSpace ordering race and scored
as 2000 ms. Do not use run 1 for any criterion.

## Findings outside the effect pipeline

1. **Typed keys reorder under load.** In a mounted session that is scrolled up during streaming,
   BSpace followed within about 10 ms by a character leaves the input unchanged: the trace shows
   `TextArea._on_key('Ł')` before `action_delete_left`, which then deletes `Ł`. Fast typing with
   corrections can lose characters. Reproduced 2 of 3 times; not fixed.
2. **Stale "Connecting…" block.** After a completed turn, a `▎Connecting…` block with a braille row
   stays under the response in both HEAD and base. Not fixed.
3. **Hidden gallery preview subscription.** `_GalleryPreview._preview_tick`
   (`widgets/anim_config_panel.py`) keeps a 0.5 s clock subscription while its overlay is hidden,
   so the idle app keeps waking. It is not effect-owned and does not affect the idle criterion.
4. **Base second turn fails.** At `bd3df504454` the second prompt after an abort logs
   `Textual user echo failed` (`CancelledError` in `transcript.py:wait_ui`) and never starts;
   the base pane also repeats "Formatting fallback · plain text" rows. Base runs therefore stream
   about 12 s less and cannot serve as a geometry reference.
5. **Esc abort can drop live follow.** In 1 of 7 smoke runs (80×24 `hermes` normal, control of the
   `nier` pair), `scroll_state` went from `pinned` to `anchored` at the Esc abort, 24 s after the
   wheel rejoin. The second turn then streamed off-screen ("↓ 678 new" at 44 s). Cause not
   established. The scroll-lock behavior table allows `anchored` only after upward user movement.

## Limits

- Source-to-display delay includes time the pane spends scrolled up at 14 s; it has no target.
- Widget render time excludes widgets that override `render_lines` without `StylesCache`
  (`drawbraille_overlay.py`, `body_renderers/web_markdown.py`, Textual's DataTable/Tree/OptionList).
- The emulator runs on `Xvfb` (software rendering); a GPU emulator's paint cost is not measured.
- Effect-owned idle subscribers are matched by name (`EFFECT_OWNED` in the harness); raw names stay in each record.

## Results

Pending. Run 2 started 2026-10-17T03:47:56Z on `ce5e94a5540` (log: `~/.hermes/ste-t8-verification/run2.log`).
To stop it, kill the PID that `pgrep -f "live_terminal_matrix.py --out"` prints; `pkill -f` with the
same pattern also kills the invoking shell. To resume, repeat the invocation above.
