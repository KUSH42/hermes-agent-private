# v5 Streaming audit — survivors after Spec 26 + f8a92cb02 restoration

**Date:** 2026-05-15
**Slice:** streaming pipeline
**HEAD:** `28028b57b` (branch `feat/textual-migration`)
**Scope:** `hermes_cli/tui/response_flow.py`, `inline_prose.py`,
`streaming_microcopy.py`, `stall_level.py`, `partial_json.py`,
`content_classifier.py`, `tool_result_parse.py`, `body_renderers/*.py`,
`widgets/output_panel.py`, `widgets/prose.py`, `tool_blocks/_streaming.py`.

**Prior audits referenced:**
- `/home/xush/.hermes/2026-05-14-tui-deep-audit-v4.md` (v4 summary)
- `/home/xush/.hermes/audit-v4-2026-05-14/streaming.md` (STR4-1..16)
- `/home/xush/.hermes/2026-05-14-tui-spec-26-streaming-iv.md` (Spec 26 — landed in f8a92cb02 + bb3418af2)
- `/home/xush/.hermes/2026-05-14-tui-spec-20-streaming-gaps-iii.md`

**Spec 26 landing verified:**
`_record_committed_prose` exists at `response_flow.py:896-912`, wired into
`_commit_to_log` (L979) and `_commit_to_log_inline` (L1032);
`_apply_write_to_log` ring-refresh at L1049-1064; `STR4-4` MCP list-form fix
at `body_renderers/streaming.py:777-782`; STR4-6 `_FENCE_RE` linearized at
`body_renderers/code.py:31-34`; STR4-8 `Text.from_ansi` unwrap at
`body_renderers/fallback.py:45`; STR4-9 cell-aware truncation at
`body_renderers/streaming.py:480-495`; STR4-14 italic-dim elapsed at
`streaming_microcopy.py:184`; STR4-15 SYMBOL_TABLE assert at
`math_renderer.py:71`; STR4-16 debug log at
`body_renderers/streaming.py:603-605`.

---

## Severity tally

- HIGH = 3
- MED = 7
- LOW = 4
- Total = 14

## Headline

**STR5-1**: literal `"{GLYPH_ERR}"` strings (no `f` prefix) at **8 call sites** in
`tool_result_parse.py` — shell/web/agent/mcp error summaries render the
literal text `{GLYPH_ERR}` instead of the error glyph. User-visible across
every tool error path that uses one of these 8 lines.

---

## Findings

### STR5-1 [HIGH] `tool_result_parse.py` — 8 occurrences of literal `"{GLYPH_ERR}"` missing the `f` prefix
**File:** `hermes_cli/tui/tool_result_parse.py`
**Lines:** 312, 436, 521 (partial), 653, 755, 825, 920, 1107.

```python
# L312, 653, 755, 920, 1107 — same shape:
primary="{GLYPH_ERR} error", exit_code=None, chips=(),
# L436, 825:
primary="{GLYPH_ERR} timeout", ...
# L521:
primary = "{GLYPH_ERR} timeout" if error_kind == "timeout" else f"{GLYPH_ERR} exit {code_str}"
```

`GLYPH_ERR` is imported (L18) and the **interpolated** sibling branches
(L451, L840, L858, L961, L978, L997) use `f"…"`. The 8 sites above
omit the `f` prefix → the literal six-char string `"{GLYPH_ERR}"` is shown
to the user as the tool-result primary line.

**Why it bites:** Every tool error / timeout via shell_result, web_result,
agent_result, mcp_result, and the generic fallback at L1107 emits a
header like `{GLYPH_ERR} timeout` rendered verbatim. This regression
landed silently — no current test asserts the rendered glyph is non-literal.

**Scope:** ANY tool returning an error or timeout in v4 result summary.

**Fix sketch:** Prefix the 8 string literals with `f`. Tests on these paths
must assert the rendered string does NOT contain the substring `"{GLYPH_ERR}"`.

---

### STR5-2 [HIGH] `_commit_to_log` populates the dup ring but never *checks* it — STR4-2 only half-fixes CSDP-2 for non-prose paths
**File:** `hermes_cli/tui/response_flow.py:926-983`.

`_record_committed_prose` (L896-912, called from `_commit_to_log` L979)
**appends** to `_dup_body_ring` for every long body. But `_commit_to_log`
itself contains NO ring **membership** check — only `_guard_cumulative_prefix`
(`response_flow.py:1093-1159`) does that, and it is invoked only from
`_write_prose` (L1164). Footnote bodies, math fallbacks, HR rules, and
code-fence buffer fallbacks all call `_commit_to_log` directly (L2055,
L2072, L2117, L2129, L2177, L2274, L2283, L2332, L2342) and therefore
bypass the CSDP-2 dedup check.

The STR4-2 spec (`test_footnote_re_render_dropped_by_csdp2` in Spec 26
§STR4-2 Tests) explicitly asserts the second render of an identical
footnote body must be dropped by CSDP-2. Today the second invocation
goes through `_commit_to_log` → ISPD-1 trailing-emoji dedup (which fires
only on emoji-bearing pairs) → straight to `_prose_log.write_with_source`.
Nothing drops it.

**Why it bites:** Long footnote / math / HR bodies re-emitted across turns
(common pattern: model re-rendering a citation footer at turn end) appear
twice in the output. The audit-v4 STR4-2 fix populated the ring but the
check was never added to the chokepoint that owns the bypass paths.

**Repro:** Call `_render_footnote_section` twice in succession with the
same `_footnote_defs`; second call writes the same separator + bodies
again. Spec 26 test (if landed) would fail.

**Fix sketch:** Either (a) add a ring-check block in `_commit_to_log`
parallel to the ISPD-1 branch — drop the commit when
`len(plain) >= _DUP_BODY_MIN_LEN and _normalise_trailing_emoji(plain) in
self._dup_body_ring`; or (b) route footnote / math / HR commits through a
new helper that does the check AND the commit. Document which.

---

### STR5-3 [HIGH] `InlineProseLog.write_inline` silently drops duplicate writes, leaving `_log_texts`/`_log_plains` desynchronized
**File:** `hermes_cli/tui/widgets/prose.py:120-126` (silent drop) vs
`hermes_cli/tui/response_flow.py:1023-1026` (caller).

```python
# prose.py write_inline:
if plain and plain in self._inline_emit_seen and not self._replaying:
    _log.warning(
        "write_inline: duplicate plain text emit at idx=%d, prior idx=%d — skipping append",
        line_index,
        self._inline_emit_seen[plain],
    )
    return                              # <— silent early return, no _logical_count bump

# response_flow.py _commit_to_log_inline:
self._prose_log.write_inline(spans)     # may have dropped silently
self._log_texts.append(rich_text)       # appends regardless
self._log_plains.append(plain)
self._logical_index += 1                # advances regardless
```

After this race, `_log_texts[idx]` references a line that does NOT exist
in the rendered `InlineProseLog`. A subsequent `_apply_write_to_log(idx, …)`
(emoji-suffix decoration, ISPD-1 rewrite) clears the prose log and rewrites
from `_log_texts` — re-introducing the "dropped" duplicate.

**Why it bites:** The MSG-DEDUP-H1 Sub-fix B drop is asymmetric across the
two state stores. The dedup that was meant to suppress producer-re-emits
of identical plain-text inline-image lines now leaves the engine's parallel
state in a state where `_log_texts` and the actual log disagree by one entry.
Triggers when an inline-image line is committed twice with identical plain
text (different ImageSpan instances, same alt text / image path).

**Fix sketch:** Either (a) make `write_inline` raise a sentinel value the
caller checks before bumping `_log_texts`, or (b) move the dedup check to
the caller so the early-return doesn't leave the state machines split.
Option (b) is preferable — the engine owns the contract, not the widget.

---

### STR5-4 [MED] `_microcopy_text` AGENT and skill branches bypass `_trim_segments_for_width` → narrow-terminal overflow
**File:** `hermes_cli/tui/streaming_microcopy.py:282-301`.

`microcopy_line` accepts a `width` parameter (default 120) and the
SHELL/FILE/SEARCH/WEB/MCP/CODE/UNKNOWN branches all route through
`_trim_segments_for_width`. AGENT (L291-301) calls `_thinking_shimmer`
directly and ignores `width`; the skill branch (L283-289) similarly
calls `_microcopy_text` without `width` clamping logic — well, skill
does pass through `_trim_segments_for_width` via lines 288. So the bug
is AGENT only.

`_thinking_shimmer` always renders 9 chars + `{elapsed}s` suffix + chevron.
Combined with the appended stall suffix ("no response (90s+)" = 17 chars),
on a 40-cell narrow split-pane terminal the line wraps awkwardly.

**Why it bites:** Narrow-terminal users see line wrap on agent/thinking
microcopy. Minor cosmetic; not a correctness issue.

**Fix sketch:** Inside AGENT branch, compute `cell_len` of the rendered
shimmer + stall + elapsed and truncate the label suffix when it exceeds
`width - 2`. Or document that AGENT shimmer is exempt from width trimming.

---

### STR5-5 [MED] Single caller of `microcopy_line` never passes terminal width — default 120 is invariant
**File:** `hermes_cli/tui/tool_blocks/_streaming.py:756-762`.

```python
text = microcopy_line(
    spec, state,
    reduced_motion=reduced_motion,
    shimmer_phase=self._shimmer_phase,
    stall_level=stall_level,
    colors=colors,
)
```

`width` argument defaulted to 120 at `streaming_microcopy.py:196`. Since
the only call site doesn't pass it, the trimming logic in
`_trim_segments_for_width` (designed for narrow terminals) never engages
below 120 cells. Terminals at 80 cells display untrimmed microcopy that
overflows — STR-7 was a no-op in production from day one.

**Why it bites:** Narrow-terminal users see microcopy lines wider than the
viewport. The trim machinery is dead code at runtime.

**Fix sketch:** Pass `width=self.app.size.width - 4` (or similar) at the
call site, with a fallback default for headless contexts.

---

### STR5-6 [MED] `_apply_write_to_log` STR2-7 tail-window rewrite erases earlier on-screen content when user has scrolled up
**File:** `hermes_cli/tui/response_flow.py:1065-1077`.

```python
if logical_index >= len(self._log_texts) - 32:
    # Earlier entries are already scrolled off screen; no clear needed.
    tail_start = max(0, len(self._log_texts) - 32)
    self._prose_log.clear()                          # <— wipes ALL log content
    for t, p in zip(self._log_texts[tail_start:], self._log_plains[tail_start:]):
        self._prose_log.write_with_source(t, p)      # <— only tail-32 restored
```

The comment claims "earlier entries are already scrolled off screen" but
`_prose_log.clear()` empties the entire `CopyableRichLog` display
regardless of where the user is scrolled. After the rewrite only the
tail-32 logical lines remain visible. A user scrolled UP to inspect
earlier prose sees those lines vanish the instant an emoji-suffix
decoration fires on the latest line.

`_apply_write_to_log` fires from `_write_prose_inline_emojis` L1863
(emoji-decoration of the just-committed line) and ISPD-1 dedup at L965/L1013
(trailing-emoji dedup of the just-committed line). Both cases mutate
only the tail; the full clear is overkill.

**Why it bites:** Scrolled-up users have on-screen content disappear on
every emoji-decoration of an incoming chunk. Narrow surface (only the
scrolled-up case) but very disorienting.

**Fix sketch:** Use `RichLog`'s line-index API to rewrite only the
affected logical line instead of clear+replay (Textual's RichLog exposes
internal line tracking; alternatively, accept the limitation and document
that scrolled-up state is reset on rewrite). The "tail-32 partial replay"
is a half-measure that produces worse UX than a full replay would in this
scenario.

---

### STR5-7 [MED] `_handle_unknown_state` resets `_prev_raw` mid-line but `process_line`'s `try/finally` re-assigns from THE SAME RAW — recovery clears state correctly for the *previous* line, not for the recovered one
**File:** `hermes_cli/tui/response_flow.py:1527-1554`, `1682-1711`.

`_handle_unknown_state` clears `self._prev_raw = ""` (L1553) to give the
recovery path a clean slate. Then control returns False so `process_line`
falls through to NORMAL → `_dispatch_prose`. At end of `process_line`,
L1711 sets `self._prev_raw = raw` (the CURRENT raw, not the cleared one).

The intended semantics (per STR3-6 comment): the IN_INDENTED_CODE
blank-line gate sees a "clean slate" during recovery. But the gate is
checked inside `_dispatch_normal_state` L1491 (`self._prev_raw.strip() == ""`).
The clear happens BEFORE `_dispatch_normal_state` runs — yet the order is:

1. `_dispatch_non_normal_state` → `_handle_unknown_state` → sets `_prev_raw = ""`, returns False.
2. Fall through; `if self._state == "NORMAL"` (now true after reset).
3. `_dispatch_normal_state(raw, intro_candidate)` runs, reads `_prev_raw` = `""` (clear)
4. `finally:` `_prev_raw = raw`.

So the recovery DOES see the cleared state correctly on the current line.
The problem: this is correct only for the FIRST line after recovery. The
SECOND line sees `_prev_raw = <first raw>` — which is the original line
that triggered the unknown-state, NOT the cleared blank. The blank-line
gate's notion of "preceded by blank" is therefore inconsistent across
the recovery boundary.

**Why it bites:** Latent. No current production path reaches
`_handle_unknown_state` (test-only entry). But the asymmetry between
within-line and cross-line `_prev_raw` semantics is a documentation gap
that will burn the next contributor adding a real entry path.

**Fix sketch:** Document the contract explicitly: `_handle_unknown_state`
clears `_prev_raw` only for the current line; the next line's `_prev_raw`
will be whatever the recovered raw was. Or, more robust: set `_prev_raw =
""` at end of `process_line` only when `_handle_unknown_state` ran this
turn (track a flag).

---

### STR5-8 [MED] `_stall_frozen` + render-timer stop on DEAD prevents microcopy recovery if a stream resumes
**File:** `hermes_cli/tui/tool_blocks/_streaming.py:722-747`.

```python
if stall_level == StallLevel.DEAD:
    if self._stall_frozen:
        return                  # <— never resumes
    self._stall_frozen = True
…
if stall_level == StallLevel.DEAD and self._render_timer is not None:
    self._render_timer.stop()
    self._render_timer = None   # <— never restarted
```

`_stall_frozen` is set True permanently on first DEAD; never cleared.
`_render_timer` is stopped and nulled. If a chunk arrives later
(`append_line` updates `_last_line_time = now`), `_update_microcopy`
returns early at L725 because `_stall_frozen=True`. The display never
recovers to a live state even though data is flowing.

**Why it bites:** Rare but real — long-running shell tools that resume
after a >90s stall (e.g. a build that ran a quiet test phase) stay
stuck on "no response (90s+)" forever. The render timer also can't drive
elapsed updates because it was nulled.

**Fix sketch:** On chunk arrival (in `append_line`), if `_stall_frozen`
clear it and reschedule `_render_timer`. Or detect stall_level transition
DEAD → lower in `_update_microcopy` and reset both fields.

---

### STR5-9 [MED] `_EMOJI_RE` token allows leading digit but matches arbitrary timestamps like `:42:` and `:3:` in shell output
**File:** `hermes_cli/tui/response_flow.py:170`.

```python
_EMOJI_RE = re.compile(r":([a-zA-Z0-9_-]+):")
```

`:42:`, `:0:`, `:3-4:`, `:r2-d2:` all match. `_substitute_unicode_shortcodes`
guards with `registry.get(name) is not None` and `shortcode_to_unicode(name) is None`
(L200-204), so unknown digit-only names pass through unchanged. **However**,
`_strip_trailing_emoji_shortcodes` (`response_flow.py:175`) uses the same
regex and blindly strips:

```python
def _strip_trailing_emoji_shortcodes(s: str) -> str:
    return _EMOJI_RE.sub("", s).rstrip()
```

A prose line containing `"see logs at 12:34:56 today"` is normalised to
`"see logs at 1256 today"` (strips `:34:`). The normalised form feeds
into NEP-3 boundary dedup at `response_flow.py:1791`, which then compares
against the live incoming line — strips `:34:` from BOTH and may produce
a false-positive prefix match.

**Why it bites:** Prose containing time-of-day patterns triggers spurious
dedup. Observable when an LLM mentions a timestamp inside a citation
boundary check.

**Fix sketch:** Either (a) require at least one ASCII letter in the
match: `_EMOJI_RE = re.compile(r":([a-zA-Z][a-zA-Z0-9_-]*):")`, or (b)
require the matched name to be at least 2 chars and contain a letter.

---

### STR5-10 [MED] `_render_footnote_section` calls `_sync_prose_log()` inside the per-footnote loop but `_commit_to_log` (called from inside) does its own sync — redundant + race
**File:** `hermes_cli/tui/response_flow.py:2047-2072`.

```python
def _render_footnote_section(self) -> None:
    …
    self._sync_prose_log()                        # L2052
    sep = Text("─" * 40, style="dim")
    self._dup_trace("prose_separator", "─" * 40)
    self._commit_to_log(sep, "─" * 40)            # commit on log A
    …
    for label in self._footnote_order:
        # STR2-14: re-sync prose log identity each iteration so a panel switch
        # mid-render doesn't write to a stale log instance.
        self._sync_prose_log()                    # L2060
        body = self._footnote_defs.get(label, "")
        …
        self._commit_to_log(line, sup + " " + body_plain)
```

`_sync_prose_log` may reset `_log_texts` / `_log_plains` / `_dup_body_ring`
when log identity changes (`_reset_log_state` at `response_flow.py:1208`).
Between the separator commit (L2055) and the first body commit (L2072),
the loop's `_sync_prose_log` at L2060 can drop the separator's ring entry,
breaking CSDP-2 dedup for the separator across re-renders. Compounds with
STR5-2: even the populated-but-unchecked ring is now reset before any
check can fire.

**Why it bites:** Footnote re-render dedup window is even narrower than
STR5-2 suggested; ring is wiped mid-flush. Surface narrows further but
the bug is also more annoying when reproducing — relies on a panel switch
mid-footnote-render, which is rare but possible during a multi-panel turn.

**Fix sketch:** Move the loop's `_sync_prose_log` outside the loop (it
already ran at L2052), or document that mid-loop log-identity changes are
explicitly NOT supported here.

---

### STR5-11 [LOW] STR4-11 warning at `process_line` entry was NOT landed; only the in-handler warning exists
**File:** `hermes_cli/tui/response_flow.py:1530`, `1682-1711`.

Spec 26 §STR4-11 prescribed adding a `_log.warning` at `process_line`
entry to surface unknown `_state` values before they fall through to
`_handle_unknown_state`. The current code logs only inside the handler
(L1530). The handler-only log is functionally equivalent for the test
case (`test_process_line_warns_on_unknown_state`) but the test as
specified expects the warning at the entry, not inside the handler.

**Why it bites:** Cosmetic. The test (if literally implemented from the
spec) would assert log placement; with current code it still works
because the warning fires once.

**Fix sketch:** Either land the spec-prescribed entry warning OR update
the test to assert the handler-internal warning. Pick one.

---

### STR5-12 [LOW] `_microcopy_text` `_SEP` glyph is fetched via `_glyph(GLYPH_META_SEP)` on EVERY call — O(N) lookup on hot path
**File:** `hermes_cli/tui/streaming_microcopy.py:170`.

```python
def _microcopy_text(segments, elapsed_s, stall):
    _SEP = _glyph(GLYPH_META_SEP)           # <— per-call lookup
    t = Text()
    t.append(_GUTTER, style=_GUTTER_STYLE)
    …
```

`_microcopy_text` is invoked roughly once per `_trim_segments_for_width`
iteration (`_trim_segments_for_width` calls it 1-4 times to measure
candidates) plus the final emit. `_glyph` does a dict lookup on
`GLYPH_REGISTRY` — not free, but small. Hot path during streaming with
multiple tools concurrently means a few hundred lookups per second.

**Why it bites:** Perf only. Latent; not currently visible.

**Fix sketch:** Cache `_SEP = _glyph(GLYPH_META_SEP)` at module level after
glyph registry is initialised, or memoize `_glyph` with `functools.cache`.

---

### STR5-13 [LOW] `_apply_write_to_log` doesn't validate that the rotation-skip path agrees with the ring `maxlen` contract
**File:** `hermes_cli/tui/response_flow.py:1055-1064`.

```python
old_norm = _normalise_trailing_emoji(old_plain)
try:
    self._dup_body_ring.remove(old_norm)
except ValueError:
    pass
…
if len(new_plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(_normalise_trailing_emoji(new_plain))
```

When the rotation-skip path fires (ring evicted old before rewrite), the
new norm is still appended. Good. But if the OLD norm was evicted EXACTLY
because the deque hit `maxlen=8`, evicting the OLDEST entry — the new
append now adds one more, potentially evicting a DIFFERENT old entry.
The contract "ring tracks last 8 long bodies" is preserved, but the
fact that `_apply_write_to_log` can perturb the ring at a non-tail
position is a subtle behaviour worth a comment.

**Why it bites:** Theoretical. Documented but not enforced.

**Fix sketch:** Add a comment near the rotation-skip block explaining
that the append after a missing-remove can perturb ring composition;
this is acceptable because all entries are valid past commits.

---

### STR5-14 [LOW] `_emit_rule` adds the **combined** heading+rule key to `_dup_body_ring` via direct `.append()` (L2337) — bypasses `_record_committed_prose` and is correctly `il-stream-1-exempt`-tagged, but the tag rationale is wrong
**File:** `hermes_cli/tui/response_flow.py:2333-2339`.

```python
if len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(heading_key)  # il-stream-1-exempt: CSDP-2.A heading dedup, not a prose commit
    combined_key = _normalise_trailing_emoji(plain + "\n---")
    self._dup_body_ring.append(combined_key)  # il-stream-1-exempt: CSDP-2.A heading+rule composite key
```

The exempt tag says "not a prose commit" — but the immediately-preceding
`_commit_to_log(combined, plain + "\n---")` IS a prose commit, and the
`_record_committed_prose` call inside it ALSO appends
`_normalise_trailing_emoji(plain + "\n---")` if length ≥ 40. So `combined_key`
is double-appended (helper adds it once, here adds it again). The exempt
tag describes a "not a prose commit" exemption which is misleading because
`_commit_to_log` was just called.

The heading_key (`_normalise_trailing_emoji(plain)`) is genuinely a new
append (the helper added the combined key, not the heading-alone key).
Only the second `.append(combined_key)` is the actual duplicate.

**Why it bites:** Maintenance only. Double-appending the combined key
wastes one slot in the 8-deep ring (effective capacity reduced by 1 for
heading+rule turns).

**Fix sketch:** Drop the `combined_key` append, or change the exempt tag
on the heading_key line to "CSDP-2.A heading-alone key — not added by
_record_committed_prose which only saw the heading+rule combined key".
Audit the test that verifies "STR-10: combined heading+rule key also
ring-tracked" — it likely passes today because of the double-append.

---

## Cross-slice themes (for synthesis)

**T1 — chokepoint contract still half-fixed (STR5-2 + STR5-3):**
Spec 26's `_record_committed_prose` solved the "ring-population" half of
the chokepoint problem but did NOT add the "ring-check" half to the
chokepoint owner. The dedup contract still lives in `_guard_cumulative_prefix`,
which is only reached from `_write_prose`. Footnote/math/HR/code-fence
paths feed the ring but no consumer ever queries it for those paths.
**Recommendation:** the next chokepoint pass must add a dual-direction
contract (populate + check) at a single site, with an ILSTREAM-2 gate
asserting both operations happen at each commit.

**T2 — render-state vs engine-state desync (STR5-3 + STR5-6):**
The engine's `_log_texts`/`_log_plains` parallel arrays and the widget's
displayed content are mutated through two independent code paths. When
either side has an early-return (write_inline dedup; clear+replay), the
other side doesn't know. Repeated bites in different forms. **Recommendation:**
treat the widget as a thin view; engine owns the data and the widget
re-renders on demand. Or: post-condition assertion after each commit
that compares `_log_texts.length` to whatever the widget's logical
counter reports.

**T3 — f-string drift (STR5-1):**
Eight literal `"{GLYPH_ERR}"` strings landed across `tool_result_parse.py`
without ever being flagged by a test. This category of bug (forgot-the-f)
is invisible to existing test patterns that assert "primary string
non-empty" or "primary contains `error`" but not "primary doesn't
contain the substring `{GLYPH_`". **Recommendation:** an AST-level
gate (akin to ILSTREAM-1) walking `tool_result_parse.py` for string
literals containing `"{GLYPH_"` and asserting they are f-string nodes,
not regular Str/Constant nodes.

**T4 — stall lifecycle one-shot fields (STR5-8):**
`_stall_frozen`, `_render_timer = None`, `_stall_level` are mutated on
escalation but never re-evaluated on de-escalation. **Recommendation:**
make stall-related state changes symmetric — every "set on rise" should
have a "clear on fall" counterpart.
