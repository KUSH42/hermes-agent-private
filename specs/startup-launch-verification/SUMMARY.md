# Startup launch measurement

The replacement recorder validates 30 starts, including runtime metadata and
three all-thread profiles. The reported several-second takeover delay does not
reproduce. No launch change is selected. Final production regression and runtime
acceptance for banner composition remain unverified. The
[execution index](../2026-10-16-startup-optimization-plan.md) owns remaining work.

## Procedure and retained evidence

The recorder launches the existing public `~/.local/bin/hermes` executable in a
140-by-45 pseudoterminal (PTY). Its repository virtual environment uses Textual
8.2.8 and locked TTE 0.14.0. Scratch profiles use the canonical configuration
from the prior STP runner, synthetic credentials, loopback port 9, and separate
scratch caches. No Enter key or model request occurs. Normal startup imports
no recorder code. OS filesystem caches remain uncontrolled.

Run collection and replay separately, without concurrent tests or benchmarks:

```bash
uv run --no-project --with pyte==0.8.2 python \
  specs/startup-launch-verification/run.py \
  --tte /tmp/hermes-stt-tte-0140 --batch baseline \
  --output specs/startup-launch-verification/verified-runs
uv run --no-project --with pyte==0.8.2 python \
  specs/startup-launch-verification/run.py \
  --tte /tmp/hermes-stt-tte-0140 --batch profiles \
  --output specs/startup-launch-verification/verified-runs
uv run --no-project --with pyte==0.8.2 python \
  specs/startup-launch-verification/validate.py \
  specs/startup-launch-verification/verified-runs \
  --output specs/startup-launch-verification/validation.json
```

The TTE directory includes distribution metadata. The sampler uses py-spy
0.4.1 at 100 Hz with all threads, including idle threads. The recorder resolves
its executable before the spawn timestamp. Metadata uses UTC RFC 3339 with
`Z`; child markers and parent receipt times use the host monotonic clock.
Markers use a separate inherited pipe. After each observation window, the
parent signals only the recorded Python child for loaded-version metadata.
Shutdown then stops only the recorded process group.

The first-paint predicate uses zero-based rows: row 9 starts with `╭─`, row 41
starts with `⚕ Hermes`, and row 43 starts with 100 `─` glyphs. The recorder
checks every PTY chunk. Readiness requires intact `startup-ready-check` in rows
35–44, followed by its removal after Ctrl+U. Printable input preserves normal
startup skip behavior. Completion pairs send no input. Snapshots run at most
10 Hz; raw PTY events retain byte offsets and monotonic receipt timestamps.
Known machine paths are redacted; PTY redaction preserves byte lengths.

`verified-runs/` owns the 24 baseline and six sampling/control trials, plus
three speedscope artifacts. `validation.json` records zero replay, byte-offset,
clock-order, milestone, or runtime-metadata failures across all 30 starts.
All 30 recorded Python child PIDs are absent after collection. Hooked completion
pairs identify hero and logo lookups separately. First starts miss both;
second starts hit the logo and miss the hero. The hero reaches `max_wall_s`,
which suppresses its cache write. Only the logo has a completed raw cache file.
No hero cache acceptance follows from these baseline starts.

`runs/` retains historical pilots and the original collection with metadata
gaps. Three trials in `overlap-runs/` overlap replay load and are excluded.
Three trials in `attribution-runs/` are superseded when the first pair's old
logo attribution is found. Every replacement preserves a fresh completion
pair and a copied-cache readiness trial. These excluded artifacts do not enter
accepted medians. Earlier `uv run` pilots that selected a temporary Hermes
executable remain invalid and outside this repository.

## Results and attribution limits

Each median below uses three trials. Completion trials have no input-ready
observation; readiness trials need no completion or cache write.

| Trial and mode | State | Takeover, s | First paint, s | Input ready, s |
| --- | --- | --- | --- | --- |
| Completion control | first | 1.048384 | 2.652454 | inapplicable |
| Completion hooked | first | 1.079213 | 2.607216 | inapplicable |
| Completion control | second | 1.045721 | 2.623919 | inapplicable |
| Completion hooked | second | 1.060135 | 2.549479 | inapplicable |
| Readiness control | first | 1.048504 | 2.660708 | 2.759666 |
| Readiness hooked | first | 1.033292 | 2.740436 | 2.776600 |
| Readiness control | second | 1.038116 | 2.667838 | 2.751508 |
| Readiness hooked | second | 1.034928 | 2.637254 | 2.678273 |

Hooked/control takeover and input-ready differences stay below 10% of their
control medians. The sampling controls have median takeover 1.039296 s and
paint 2.669130 s; sampled medians are 1.109165 s and 3.025534 s. Sampling adds
about 6.7% to takeover and 13.4% to first paint. Those timings do not replace
unprofiled launch measurements.

Before takeover, hooked stages locate about 0.40 s in `cli` import, 0.08 s in
CLI construction, 0.06 s in the application import, and 0.03 s in application
construction. Public dispatch before `cli` import remains partly unattributed.
Widget composition and mount occur after takeover; banner work starts later.
Nested spans overlap and must not be added as a critical-path total. These
measurements locate work but justify no guessed launch patch. SLL-1-AC1 is unverified
(public dispatch before `cli` import stays partly unattributed; delay unreproduced); SLL-2 decisions remain open.

Every profile covers prelaunch, hero generation, logo generation, reference
splicing, Textual conversion, strip construction, and the playback callback.
TTE `enforce_framerate` contains intentional sleep. Inclusive sampled stack
weights include waits and are not CPU-time totals. Speedscope thread profiles
start at their own zero, so they do not supply a shared absolute sample clock
for proving garbage-collection overlap with a particular callback gap.
Garbage-collection markers retain host-clock times, but callback-stall cause
and scheduler delay remain unresolved. The
[composition report](../startup-composition-verification/SUMMARY.md) owns
selection evidence and its limits.

## Verification and remaining work

Compilation, whitespace checks, and skill-link checks pass. The user approves
remaining source and evidence reads on 2026-10-16. The recorder's metadata gap
is repaired and the final retained artifacts pass replay validation. Production
composition changes now exist separately from this launch measurement.
The [composition report](../startup-composition-verification/SUMMARY.md) owns their regression comparison and runtime acceptance.

Skill updates record reusable recorder and compositor details. Project,
feedback, user, and reference memory additions are skipped: source, specs,
and retained evidence own these facts; no additional lasting correction or
external constraint requires a memory entry. Catalog refresh remains deferred.
The unrelated `AGENTS.md` edit remains untouched. Compositor work landed in `9e7af9513c1`; some `cli.py` edits remain uncommitted
while final verification is pending.

## SOP-T4 attribution (2026-10-17)

Scratch `HERMES_HOME`, `venv/bin/python`, revision `94f172e6b9f`. Three
`-X importtime` runs of `import cli`: 0.44-0.45 s (one cold run 0.76 s).
`model_tools` takes 0.29 s, of which 0.18 s is its own body, from
`discover_builtin_tools()`. Five timed scans of `_module_registers_tools` over 77
files give 0.136-0.139 s. `discover_plugins()` takes about 0.08 s (one run).
No raw data is retained. Commands: `python -X importtime -c 'import cli'`, and a loop that times
`tools.registry._module_registers_tools` over `tools/*.py`.
