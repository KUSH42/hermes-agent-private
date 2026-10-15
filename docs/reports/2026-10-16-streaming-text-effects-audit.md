# Streaming and text-effect audit

The first priority is effect delivery and lifecycle correctness. The supported
archive stream bypasses the existing typewriter and stream-effect widget.
Long-line effects also do work proportional to the whole line after settling.
Live-terminal smoothness, input latency, CPU use, and worker cancellation remain
unverified. This report changes no application behavior or concept contract.

## Scope and evidence

This audit covers stream effects, character pacing, thinking labels, nameplate
pulse/shimmer/decrypt/glitch, the shared frame clock, and inline and suspended
TerminalTextEffects (TTE). `pulsemin` has no match in the searched application,
TUI tests, or TUI skill. The closest named owner is `PulseMixin`.

The source baseline is `edb4fcbab466be7401809b135de6236c068d8546` on
`feat/order-2-tool-identity`. The checkout contains unrelated local changes.
The measurements use Python 3.11.13, Textual 8.2.8, and Rich 14.3.3.
Evidence timestamps use UTC in the linked JSON; the report date uses the
session's local date, October 16, 2026.

Success means tracing active callers, reproducing concrete defects, measuring
isolated renderer cost, and ranking changes with explicit evidence limits.
Those audit criteria are met. Production acceptance is unverified.

The audit follows these owners:

- [Streaming concept](../streaming-concept.md), I-1 and I-2: content has one
  commit owner and exactly-once delivery. Effects must not alter that owner.
- [Motion concept](../motion-concept.md), M-1 through M-3: reduced motion,
  policy, and frame ownership. M-5 through M-7 cover skin parameters, readable
  text, and shared color math. This concept is **DRAFT**, not approved policy.
- [Frame scheduling reference](../../skills/tui-development/references/frame-scheduling.md):
  current scheduling APIs, visibility, GC accounting, and evidence limits.

This is one code audit, not a spec review loop. Tool-block rendering, braille
engine internals, gateway code, and third-party TTE internals are outside scope.
The animation-worker series remains deferred; this report does not reopen it.

## Current paths

The application has separate animation paths with different owners.

| Surface | Owner and caller | Result |
| --- | --- | --- |
| Assistant archive preview | `services/io.py:158`, `transcript/window.py:395`, `_paint_tail:426` | Builds plain Rich `Text`; no character pacer or stream-effect call |
| Older live-line path | `widgets/renderers.py:520`, `LiveLineWidget.feed:788` | CharacterPacer, ANSI handling, effects, and cursor |
| Effect implementations | `hermes_cli/stream_effects.py:33`, factory at 853 | 13 names including `none`; 12 enabled effects |
| Thinking labels | `widgets/thinking.py:365`, `_tick_label:1187` | Reuses stream effects; separate state, braille, and label subscriptions |
| Nameplate | `widgets/nameplate.py:402`, `_advance:443` | Separate startup decrypt, morph, glitch, pulse, shimmer, and idle beats |
| PulseMixin | `animation.py:822`, `_pulse_step:934` | Shared clock, motion policy, monotonic elapsed phase |
| Inline TTE | `widgets/tte_widget.py:29`, `services/io.py:440` | Thread generates ANSI frames; UI callback updates a Static |
| Suspended TTE | `services/io.py:381`, `tte_runner.py:366` | Suspends Textual; executor writes directly to the terminal |

`services/transcript.py:188` sets archive capture enabled. The policy at
`transcript/policy.py:130` states that archive display is the only mode.
Results from the older live-line path must therefore stay separate from
current assistant-stream results.

## Findings

The priorities below combine user impact and current-path exposure. HIGH
means a material behavior or lifecycle gap; MEDIUM means bounded defects or
measured optimization opportunities. Static findings need the stated runtime
checks before a fix claims acceptance.

### F1 — HIGH: archive text bypasses effect and pacing settings

At `services/io.py:158`, an enabled transcript schedules the history window.
Only the alternative branch calls `panel.live_line.feed(chunk)`.
`transcript/window.py:480` constructs plain `Text` and calls `tail.update`.
Neither path applies the configured stream effect or character pacing.

**Impact:** tuning `LiveLineWidget` cannot improve effect delivery on archive
assistant text. Thinking-label and nameplate effects still have active callers.

**Recommendation:** define archive preview as the presentation owner before
porting effects. Keep archive content canonical and make presentation effects
temporary. Reconcile preview removal and final archive mounting without replay,
duplicate text, or lost characters. Record the desired behavior in a change
spec; this audit does not authorize implementation or concept changes.

**Verification:** add an application test with archive capture enabled and
synthetic chunks. A configured effect must produce a styled preview while the
final archive and copied text retain the exact original text. Test reduced
motion, newline, flush, cancellation, and turn replacement.

### F2 — HIGH: inline TTE stop does not retire its producer

`TTEWidget.stop` at `widgets/tte_widget.py:64` hides the widget, clears its
frame, and signals completion. The worker loop at line 98 checks mounting,
but checks no stop flag, cancellation state, or playback generation.
`_update_frame:117` accepts every submitted frame. The worker's `finally`
removes `active` without checking which playback owns that class.

**Impact, inferred from source:** stop can leave CPU work running. An older
worker can publish after stop or hide a replacement playback. Exclusive worker
scheduling alone does not provide a generation check inside this thread loop.
The suspended executor path also lacks an explicit cooperative stop token.
This audit does not reproduce the race in a live application.

**Recommendation:** give each playback an identity and cooperative stop token.
Check both before frame generation and UI publication. Permit only the current
playback to hide the widget or complete current playback state. Use one bounded
latest-frame slot if production can outpace paint.

**Verification:** block an old synthetic iterator, stop playback, start another,
then release the old iterator. Old updates and cleanup must leave the new
playback unchanged. Measure producer exit time separately from widget hiding.

### F3 — MEDIUM: multiline chunks corrupt older live-line effect state

`LiveLineWidget.append` at `widgets/renderers.py:746` commits complete lines
before registering the entire incoming chunk with the effect. `_reveal_chars`
at line 757 repeats this order. Commit clears effect state, then registration
adds text from the lines that have already committed.

**Reproduction:** the probe calls the actual `append` and `_commit_lines`
methods with a mocked panel and engine. For `first\nsecond`, `_buf` becomes
`second`. After settling `glitch_morph`, its rendered text is `first\n`.
The effect indexes stale characters instead of the remaining live buffer.

**Recommendation:** register and clear effect state in the same line-boundary
order as the buffer. Use one helper for append and paced reveal. Preserve the
original content owner; do not repair this with output deduplication.

**Verification:** test one chunk containing several newlines, a chunk extending
an existing partial line, paced flush, and ANSI boundaries. Settled effect text
must equal the live suffix. Current archive text bypasses this defect.

### F4 — MEDIUM: 60-cps pacing undershoots on the 30-Hz clock

`CharacterPacer._start_timer` at `character_pacer.py:172` requests a 60-Hz
projection callback. `FramePolicy.hz` at `animation.py:357` is 30.
The batch calculation at `character_pacer.py:235` uses a floor without including
the character due at the deadline. The two-interval stall guard also operates
near the ordinary frame interval at 60 cps.

**Reproduction:** fake monotonic time advances 60 frames over two seconds.
A 60-cps pacer reveals **62 characters**, against a nominal target of 120.
The probe calls the real clock and pacer; it does not use a terminal timer.

**Recommendation:** calculate due characters against the actual frame cadence
and preserve a bounded time credit. Separate ordinary frame batching from a
real stall. Define the maximum allowed backlog and final-flush behavior.

**Verification:** use fake time at 30-Hz frames for 30, 60, and 120 cps.
Check both average rate and bounded catch-up after a deliberate stall.
This affects older live-line and other pacer users, not the archive preview.

### F5 — MEDIUM: settled text retains character and token work

`stream_effects.py:274` restyles every GlowSettle token, including settled
tokens. GlitchMorph, Cascade, Nier, Zalgo, Cosmic, and Generator render methods
append characters individually. Their settled prefixes remain in effect state.
Shimmer emits one styled span per character even outside its bright window.

**Evidence:** at 8,192 characters, settled character effects still produce
8,192 spans. A settled GlowSettle line fed as 8,192 one-character tokens costs
7.94 ms median per render and produces 8,192 spans. The same line fed as one
token produces one span. Token fragmentation materially changes cost.

**Recommendation:** keep a stable prefix and a bounded active tail. Merge
adjacent equal-style runs. Remove settled animation metadata while retaining
canonical text. For shimmer, style the base once and append or stylize only
the moving window. Cache palettes by effect parameters and theme revision.

**Verification:** compare fresh and settled render output, active metadata,
span count, and render cost at the measured lengths. Include one-character
feeds. Preserve exact source text and clear caches on theme changes.

### F6 — MEDIUM: scrambling changes terminal geometry and paint state

Nier draws Katakana replacements at `stream_effects.py:637`. The probe shows
four ASCII cells becoming **eight terminal cells**. Decrypt at line 342 can
scramble a word's trailing space. GlitchMorph and Cascade also replace spaces.
Zalgo adds combining marks whose terminal appearance needs visual checks.

Decrypt, GlitchMorph, Nier, Zalgo, and Cosmic choose random glyphs inside
`render_tui`. The probe obtains different plain text from two renders at the
same tick for all five effects. Unrelated repaint requests can change the
scramble without an animation advance.

**Recommendation:** preserve whitespace and source cell width during a reveal.
Define behavior for wide glyphs, combining sequences, and emoji. Generate
scramble state once per animation step; render that state without mutation.
Use bounded stored choices or a seed-and-tick mapping rather than an
unbounded cache of random frames.

**Verification:** check repeated same-tick renders, width at a wrap boundary,
spaces, tabs, CJK text, combining accents, and emoji sequences. Verify copy
always reads canonical text. Terminal glyph appearance remains unverified.

### F7 — MEDIUM: effect time and scheduling contracts differ

Breathe at `stream_effects.py:439` samples monotonic time in its renderer, but
inherits `tick_tui() == False`. `LiveLineWidget._se_tick:773` refreshes only on
True. Breathe therefore changes on other paints rather than driving its own
animation there. Thinking labels repaint separately, so they conceal this gap.

Cascade at `stream_effects.py:538` schedules reveal from the character's
absolute line index. After 100 idle ticks, a newly registered first character
already renders as its final value. At default two-tick spacing, character
index 119 reaches full reveal at tick 246. At a nominal 12 Hz, that is 20.5 s.

The requested 12-Hz interval also runs on a 30-Hz frame clock. Because
`AnimationClock.frame:720` schedules the next deadline from the current time,
an exact 30-Hz frame sequence launches that interval every three frames,
about 10 Hz. Scheduling delay can reduce the rate further.

**Recommendation:** define effect duration in monotonic elapsed time, including
arrival-relative reveal timing. Define separate answers for "needs another
frame" and "changed this frame." Generator can return False while later
characters still await their stagger deadline; the probe reproduces this.
Do not stop that effect merely because one tick returns False.

**Verification:** test idle-then-arrive, frame jitter, slow input, long input,
and a pending Generator character after a False tick. Use the shared clock
and preserve required text delivery when decorative work stops.

### F8 — MEDIUM: config forwarding omits supported effect parameters

`widgets/_stream_effect.py:71` forwards length, settle frames, scramble frames,
and optional cascade ticks. It drops `period`, `morph_steps`, `zalgo_marks`,
`fade_frames`, and Generator step/stagger parameters consumed by effect classes.
The result's numeric conversions also occur outside the load-error handlers.
`LiveLineWidget.on_mount:579` calls the reader before its effect-init try block.

**Impact:** supported class parameters cannot all reach stream effects through
this reader. Invalid numeric values can fail initialization. A direct
`BreatheEffect` period of zero also causes division by zero during rendering.
The missing period forwarding currently hides that particular path here.

**Recommendation:** give the registry one deterministic parameter schema,
bounds, and defaults. Reuse that owner in config reading and constructors.
Retain legacy keys through explicit conversion where compatibility requires it.
Do not validate parameters through a language model.

**Verification:** table-test each registered parameter, numeric boundaries,
invalid values, and skin precedence. Unknown effects must retain the declared
fallback. Do not silently enable invalid animation parameters.

### F9 — MEDIUM: config coverage contains four stale imports

The targeted run reports **172 passed, 4 failed**, with no skips reported.
The failing tests in `test_stream_effects.py` import `_stream_effect_cfg`
from `hermes_cli.tui.widgets`. The reader now lives in its own module.
The application caller uses the new location.

The failures are `test_g1_stream_effect_cfg_defaults`,
`test_g2_stream_effect_cfg_custom_length`,
`test_g3_skin_stream_effect_string_override`, and
`test_g4_skin_stream_effect_dict_override_with_cascade_ticks`.
Each raises `ImportError` before checking config behavior. These failures
exist without any application changes from this audit.

**Recommendation:** update tests to the intended public owner, or restore a
compatibility export only if that export remains an intended API. Keep these
test failures separate from measured rendering defects.

### F10 — LOW: nameplate rendering repeats work across title rules

`widgets/nameplate.py:443` advances one shared state, then refreshes the linked
rule and scans visible widgets for other title rules. Each title rule can call
the nameplate renderer again. `_render_active_pulse:418` and the beat renderers
at lines 780 and 793 repeat color interpolation, sine math, Style lookup, and
Text construction for the same frame.

**Recommendation:** cache a prepared frame by tick, state, text, and theme
revision. Share it as read-only content, or copy only for consumers that mutate
it. Cache the current palette before introducing a second sine-table owner.
Measure title-rule fan-out before adding a registry or changing traversal.

**Verification:** count render calls and frame construction with several visible
title rules. Check identical output, theme invalidation, and hidden owners.
No live fan-out cost is measured here, so this remains a lower priority.

## Measurements

These are exploratory microbenchmarks, not end-to-end frame budgets. The
[probe](assets/2026-10-16-stream-effects-audit/probe.py) records 30 samples per
case after one warm-up, with GC enabled. P95 uses the 29th sorted sample.
The [raw results](assets/2026-10-16-stream-effects-audit/results.json) own exact
values, environment versions, timestamps, and reproduction observations.

The input lengths are 80, 1,024, and 8,192 characters. Each initial feed is one
token except the explicitly fragmented GlowSettle experiment. Fresh effects
stay at their initial state during render timing; settle setup runs outside
timing. Continuously moving effects have no true settled state. This probe
does not measure Textual wrapping, layout, compositor filters, terminal writes,
allocation bytes, tick cost, process CPU, or concurrent animation load.

| Case | 8,192-character median | P95 | Spans |
| --- | ---: | ---: | ---: |
| Shimmer, fresh | 4.48 ms | 10.27 ms | 8,192 |
| Nier, fresh | 10.72 ms | 22.10 ms | 8,192 |
| Zalgo, fresh | 19.73 ms | 36.47 ms | 8,192 |
| Zalgo, settled | 6.13 ms | 14.38 ms | 8,192 |
| GlowSettle, settled, one-character tokens | 7.94 ms | 14.17 ms | 8,192 |

The long-line cases establish scaling risk, not ordinary label latency.
For example, fresh 80-character Zalgo stays below one millisecond median in
this run. F5 recommendations target span and active-state growth first.

The clock's 4-ms decoration budget measures callbacks. In LiveLineWidget,
`tick_tui` requests a repaint; expensive `render_tui` work occurs later in
`render`. A cheap measured tick therefore does not prove a cheap frame.
Thinking labels construct their Rich Text inside the callback, so their cost
can instead trigger decorative suspension. Preserve that distinction in
performance instrumentation and acceptance checks.

## Optimization choices

The suggested techniques have different value on these paths. Rank them by
measured work removed, then verify behavior and live paint cost.

| Technique | Assessment for this code |
| --- | --- |
| Bounded active tail and stable prefix | First choice for long lines; removes repeated scans and styled spans |
| Palette lookup tables | Good fit for finite settle ages, glitch stages, and repeated pulse phases; include theme revision in invalidation |
| Memoization | RGB parsing and sine tables already have bounded caches in `animation.py`; cache stable keys, not every text/tick combination |
| Prepared renderables | Good fit for fixed nameplates and labels; avoid precomputing every evolving response prefix |
| Refresh coalescing | Already provided by `AnimationClock.mark_dirty`, `FrameRefreshMixin`, ingress wakes, and the live-tail pending flag; build on those owners |
| Selective refresh | Profile changed rows after fixing spans; an auto-height wrapped line can change layout, so fixed-geometry flags need proof |
| Reduced allocations | Remove settled metadata and merge equal-style runs; measure retained and temporary allocations separately |
| `__slots__` | Lower priority for a few effect objects; Widget inheritance and existing instance dictionaries limit blanket gains |
| Local binding | Consider only inside a measured hot loop after reducing iterations; no speedup is measured here |
| Integer or fixed-point math | Compare with existing float math on the actual interpreter; Python integer and bitwise operations are not automatically faster |
| Numba, Cython, or Rust | No evidence yet justifies a dependency; Rich/Textual object work remains after compiling numerical kernels |

"Zero allocation" does not by itself prove the absence of GC pauses or
micro-stutters. This audit measures neither allocation volume nor collection
overlap. The existing clock already tracks GC overlap separately from callback
overruns. Preserve wall time when measuring the user's visible frame delay.

`StreamEffectRenderer.needs_clock` also does not currently control live-line
subscription creation. `on_mount` starts the effect timer for every configured
name other than `none`, including Flash and GradientTail. After fixing the
frame-demand contract in F7, subscribe only while useful work remains.

## Verification and next work

The audit runs the following commands from the repository root.

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_stream_effect_config.py tests/tui/test_character_pacer.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_frame_scheduler.py tests/tui/test_nameplate.py -q
PYTHONPATH=. venv/bin/python docs/reports/assets/2026-10-16-stream-effects-audit/probe.py > docs/reports/assets/2026-10-16-stream-effects-audit/results.json
```

The targeted test run has 172 passes and the four F9 failures. The probe
finishes successfully. The [sanitized test log](assets/2026-10-16-stream-effects-audit/targeted-tests.txt)
preserves the failures. No tests or production files change. A full-suite
baseline and final run are excluded because this task changes audit artifacts;
the project also prohibits running the whole TUI directory as a suite.
No single-test fix run applies because this audit fixes no test or code.
The probe ran twice while its evidence coverage was expanded; the JSON records
the second run. The targeted suite ran once.

Recommended order is F1 ownership and F2 lifecycle, then F3/F4/F6/F7 behavior,
then F5/F10 optimization. Repair F9 before relying on its config assertions;
use those checks for F8. These are recommendations, not approved change tasks.

A later acceptance run must measure short labels and long previews together,
with scrolling, resizing, hidden content, reduced motion, and concurrent tool
output. Record input-to-display latency, process CPU, frame timing, terminal
bytes, spans, active metadata, and allocation peaks. Include actual terminal
paint; headless and isolated renderer results do not establish smoothness.
Require exact canonical text, bounded effect state, and correct stop behavior
before accepting any measured speedup.

The TUI skill changelog records reusable audit traps. Skill link checks pass.
Memory updates are skipped: the findings and recommendations belong to this
versioned report, with no additional project fact absent from source or history.
