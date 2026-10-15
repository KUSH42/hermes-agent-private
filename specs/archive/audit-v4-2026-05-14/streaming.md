# v4 Streaming audit — survivors after Spec 20

Scope: response_flow.py, inline_prose.py, partial_json.py, streaming_microcopy.py,
body_renderers/{streaming,fallback,search,code}.py, tool_blocks/_streaming.py,
content_classifier.py, math_renderer.py.

Baseline: v3 streaming.md + Spec 20 (commit 78f1ee636 — STR3-1..17).
Spec 20 fixes verified in code: STR3-1 (ring double-append), STR3-2 (_last_prose_idx
clear), STR3-3 (widget_id=0 drop), STR3-4 (LRU promotion), STR3-5 (elapsed suffix),
STR3-6 (comment + behaviour), STR3-7 (precomputed key tuple), STR3-10 (string unwrap),
STR3-15 (cell_len indent), STR3-16 (^\ skip), STR3-17 (\e alternation).

**Counts:** HIGH=4, MED=8, LOW=4

## Findings

### STR4-1 [HIGH] STR3-2 over-corrects: `_last_prose_idx` now armed on blank/separator commits, violating the "non-blank prose" contract
**Problem:** `response_flow.py:950` (after Spec 20 STR3-2) unconditionally sets
`self._last_prose_idx = self._logical_index - 1` inside `_commit_to_log`. But
this method also commits:
- SECT-2 injected blank lines (`self._commit_to_log(Text(""), "")` at line 919),
- footnote separator rule (`"─" * 40`, line 1985),
- footnote bodies (line 2002),
- math fallback lines (lines 2047, 2059, 2107),
- HR rules (line 2272),
- code-fence buffer fallback lines (lines 2204, 2213).

After any of these, `_last_prose_idx` points at a NON-prose line. Field docstring
at `response_flow.py:815` still asserts "index of most-recently committed
**non-blank** prose line". The NEP-3 boundary-dedup check at line 1726 reads
`_log_plains[_nep3_prev_idx]` (the separator string `─"*40` or a footnote
`¹ body`), runs `_strip_trailing_emoji_shortcodes` on it, and compares
against incoming `plain.rstrip()`. False positives are unlikely but the
`_write_prose_inline_emojis` emoji-suffix branch at line 1780 (`plain.startswith(prev_plain)`)
will fire spuriously when an emoji-suffixed prose line starts with the separator's
prefix or matches a footnote-ref body.
**Why it bites:** After a footnote section finalizes, the next emoji-bearing
prose line in the same/next turn can be silently dropped or have its rich_text
replayed in place of the rule line — corrupted display.
**Fix sketch:** Either (a) guard the assignment with `if plain.strip():`, or
(b) introduce a separate `_last_prose_strip_idx` set only from `_write_prose`/
`_write_prose_inline_emojis` (not from `_commit_to_log` directly). STR3-2's
original intent — re-arming after a non-prose commit didn't disarm — is met
either way; the unconditional set is the over-correction.
**Test sketch:** call `_emit_rule()` then `_write_prose_inline_emojis(rich, "── X ── 🔥")`;
assert no `_apply_write_to_log` invocation against the rule index.

---

### STR4-2 [HIGH] `_dup_body_ring` no longer populated on footnote/math/HR commits → cross-section dedup window shrinks for long-output turns
**Problem:** Spec 20 STR3-1 correctly removed the duplicate ring append from
`_commit_to_log` (line 951 comment) — but the only remaining append in the prose
path is inside `_guard_cumulative_prefix` (`response_flow.py:1054, 1080, 1106`),
which is called from `_write_prose` only. The footnote-section path (`_render_footnote_section`
lines 1985, 2002), math fallback (`_flush_math_block` lines 2047/2059/2107),
HR path (`_emit_rule` line 2272), and `_flush_code_fence_buffer` fallback
(lines 2204, 2213) all call `_commit_to_log` DIRECTLY, bypassing
`_guard_cumulative_prefix`. None of these committed bodies are now ring-tracked.
**Why it bites:** A long footnote body, math block, or buffered code line that
repeats across sections (e.g. cross-turn footnote re-render) will no longer be
caught by CSDP-2 cross-section dedup. The ring was sized for 8 entries to cover
exactly this kind of mid-flush re-emission. Real-world impact today: visible
when an LLM regenerates a footnote citation block twice in adjacent turns —
v2 dedup caught it; post-Spec-20 it doesn't.
**Fix sketch:** Either (a) restore a ring append inside `_commit_to_log` BUT
gate it on `not self._injecting_section_blank` and `len(plain) >= _DUP_BODY_MIN_LEN`
(so the inner injected-blank doesn't compete), or (b) thread the ring
update through a thin helper called by all five sites that bypass the
guard. Document which path is canonical so future commits don't double-write.
**Test sketch:** call `_render_footnote_section` once with a long body,
then again (simulated re-render); assert second invocation's body is dropped
by CSDP-2 ring check.

---

### STR4-3 [HIGH] `_apply_write_to_log` leaves stale `_dup_body_ring` entries when emoji-suffix rewrites a prior committed line
**Problem:** `_write_prose_inline_emojis` (line 1793) calls
`_apply_write_to_log(prev_idx, rich_text)` to overwrite a previously-committed
prose line with its emoji-decorated extension. `_apply_write_to_log`
(`response_flow.py:1007-1026`) replaces `_log_texts[prev_idx]` and
`_log_plains[prev_idx]` with the new (longer) content and clear+rewrites the
prose log — but it does NOT touch `_dup_body_ring`. The ring still contains
the normalised OLD shorter plain. A subsequent cross-section emission of the
shorter plain will hit the ring and be silently dropped as a "duplicate" of a
line that no longer exists in the log.
**Why it bites:** After emoji-decoration replaces "Step 1: do X" with
"Step 1: do X 🔥", future plain "Step 1: do X" emissions (e.g. summary
recap, or a re-render after a panel switch) are silently dropped because the
old plain still lives in `_dup_body_ring`.
**Fix sketch:** In `_apply_write_to_log`, find the OLD plain in the ring and
replace with the new (or just call `_dup_body_ring.remove(old_norm); append(new_norm)`
under a guard). Or simpler: re-normalise the ring when this seam fires.
**Test sketch:** commit "long body ≥40 chars", then emoji-decorate via
`_apply_write_to_log`; ring should contain decorated norm, not the old.
Then re-emit the old plain and assert it's NOT dropped.

---

### STR4-4 [HIGH] `MCPBodyRenderer.finalize` AttributeError leak — `obj.get` called on non-dict without proper guard scope
**Problem:** `body_renderers/streaming.py:748-757`:
```python
obj = json.loads(joined)
items = obj.get("content", []) if isinstance(obj, dict) else []
texts = [i["text"] for i in items if isinstance(i, dict) ...]
```
Wrapped in `except (json.JSONDecodeError, TypeError, KeyError)`. But the
`isinstance(obj, dict)` guard means `items=[]` for str/list. If `obj` is a
**list** of MCP content items (a documented MCP envelope variant), this branch
returns no texts and falls through to JEU-1's `select_body_renderable` path.
That's intentional — but `select_body_renderable` calls `_maybe_json_pretty`,
which after STR3-10 returns `Text(obj)` for str only, and for **list** falls
into the dict/list branch and pretty-prints. So a top-level MCP `[{"type":"text","text":"..."}]`
list is re-JSONed instead of having its text content extracted. The envelope
extract path silently misses the list-form envelope.
**Why it bites:** Some MCP servers emit `[{"type":"text","text":"foo"}]` as the
top-level response. Users see pretty-printed JSON of the envelope instead of
the unwrapped text body — a regression from intent of the envelope-extract path.
**Fix sketch:** Change line 749 to also accept `list[dict]`:
`items = obj if isinstance(obj, list) else (obj.get("content", []) if isinstance(obj, dict) else [])`.
**Test sketch:** `MCPBodyRenderer.finalize(['{"type":"text","text":"hi"}'])` —
assert returned Text plain is `"hi"` not pretty-printed JSON.

---

### STR4-5 [MED] `_INLINE_MATH_RE` accepts non-math `$x_1$` only via callback check — but the callback returns `m.group(0)` losing escape context
**Problem:** `response_flow.py:2022-2027`. `replace_math` returns `m.group(0)` (the
original `$...$` token) when the inner doesn't contain `\`/`^`/`_`. The regex
`(?<!\$)\$([^$\n]{1,120})(?<!\s)\$` would also match `$5.00$` (if no space
before close `$`); group(1)="5.00" — no math indicators → returns `$5.00$`.
Fine. BUT for `$ABC$` (no math marker), returns `$ABC$` literally. Later
prose pipeline applies markdown which may re-interpret `$$...$$` as bold via
markdown but not single `$`. Latent issue: legitimate currency amounts wrapped
like `$50$` (rare typo case) are passed through unchanged.
**Why it bites:** Very minor. Listed for completeness — the callback-based
math indicator gate is the only correct path through the inline-math layer.
**Fix sketch:** Document the contract in `_apply_inline_math` docstring; no
code change.
**Test sketch:** assert `_apply_inline_math("price $50$")` returns `"price $50$"`.

---

### STR4-6 [MED] `body_renderers/code.py:_FENCE_RE` uses O(n²) negative lookahead on body
**Problem:** `body_renderers/code.py:28`:
```python
_FENCE_RE = re.compile(r"^```([a-zA-Z0-9_+-]*)\n((?:(?!```)[\s\S])*)\n```\s*\Z")
```
The `(?:(?!```)[\s\S])*` runs the negative-lookahead at every body character.
For a 10 KiB fenced body Python's regex engine does ~10k × 3-char lookahead.
Not catastrophic for usual code-block sizes but Phase-C `CodeRenderer.build`
is called once per render — and `_rehighlight_body` calls it again on density
changes. With multiple code-kind tool outputs in a turn the cost compounds.
**Why it bites:** Latency cost grows with body size × number of renders;
shows up as "code-block render hitch" on density toggles.
**Fix sketch:** Replace with `r"^```([a-zA-Z0-9_+-]*)\n(.*?)\n```\s*\Z"` using
`re.DOTALL` — non-greedy `.*?` is linear with Python's regex backtracker for
this shape.
**Test sketch:** time `_detect_lang_from_fence` on a 50 KiB body twice and
assert <5ms each, vs current ~30-50ms.

---

### STR4-7 [MED] `body_renderers/streaming.py:_RG_LINE_RE` and `extract_sidecar` mis-parse Windows-style and colon-bearing paths
**Problem:** `body_renderers/streaming.py:489`: `_RG_LINE_RE = re.compile(r"^([^:]+):(\d+):")`.
And `extract_sidecar` (line 577) splits on `":"` and takes `[0]`. For a Windows
absolute path `C:\proj\foo.py:42:content`, group(1)=`"C"`, line_num=`"\\proj\\foo"`.
Path-header emits `"C"` — wrong path. Sidecar appends `"C"` — wrong.
**Why it bites:** Search results from a tool that returned Windows paths (rare
but observed for cross-platform MCP servers) show the wrong file header and
populate `result_paths` with single-letter junk. Users can't open them.
**Fix sketch:** Allow `[A-Za-z]:` prefix to be skipped, or anchor with
`[^:\n]+:(?:\d+):` only AFTER a non-letter-colon prefix. Or detect via
`os.path.splitdrive` (cross-platform-safe). Document Linux-only intent if
that's the chosen contract.
**Test sketch:** `_RG_LINE_RE.match(r"C:\foo\bar.py:42:hit")` should yield
`(group1, group2) == (r"C:\foo\bar.py", "42")`, or document that Windows is
unsupported.

---

### STR4-8 [MED] `FallbackRenderer._select_body_renderable` ANSI guard runs on JSON-encoded payload, not unwrapped string
**Problem:** `body_renderers/fallback.py:116-128`. After STR3-10,
`select_body_renderable` may return `Text(obj_string)` where `obj_string` is
the decoded JSON string — which can contain literal `\x1b[…m` ANSI escape
sequences (e.g. a JSON-encoded shell output). The guard at line 126 checks
`_contains_ansi(raw)` against the ORIGINAL JSON-encoded text (which contains
escaped `\\u001b`, not real ESC), so the guard sees no ANSI and calls
`select_body_renderable`. The returned Text contains real ANSI bytes but
isn't re-wrapped via `Text.from_ansi` — Rich renders the raw bytes as visible
garbage glyphs.
**Why it bites:** MCP/web tools that return `"[31merror[0m"` as a
JSON-encoded scalar display the escape codes inline instead of as a red word.
**Fix sketch:** In `_maybe_json_pretty`'s `isinstance(obj, str)` branch
(line 41), return `Text.from_ansi(obj)` rather than `Text(obj)` so embedded
ANSI is rendered correctly.
**Test sketch:** `_maybe_json_pretty(r'"[31mfoo[0m"', colors)`
returns a Text whose first span is styled red, not literal escape glyphs.

---

### STR4-9 [MED] `_render_web_search_results` truncation uses `len(desc)` for cell math
**Problem:** `body_renderers/streaming.py:477-481`:
```python
if len(desc) > 120:
    dropped = len(desc) - 117
    desc_main = desc[:117]
    t.append(f"  {desc_main}", style="dim")
    t.append(f"…+{dropped}\n", style=colors.muted)
```
`len(desc)` is codepoint count, not cell width. A description containing CJK or
emoji at 80 codepoints can occupy 160 cells, breaking the visual contract.
Truncating at codepoint 117 mid-grapheme-cluster (e.g. mid-emoji-ZWJ-sequence)
produces broken display.
**Why it bites:** Web search results with CJK descriptions wrap differently
than intended and may show fractured glyph clusters.
**Fix sketch:** Use `cell_len(desc)` for the threshold and a grapheme-aware
slice (e.g. iterate cells via `rich.cells.set_cell_size`).
**Test sketch:** feed `desc = "你好" * 80` (160 chars, 320 cells); assert
truncation point is before 120 cells, not at codepoint 117.

---

### STR4-10 [MED] `partial_json.PartialJSONCodeExtractor` `seek` state never validates `_seek_needle` survives a `_buf` trim
**Problem:** `partial_json.py:74-78` — when needle is not found, we keep
`-keep = len(needle)-1` trailing chars. If chunk size is smaller than
`len(needle)` and the needle straddles chunks but the chunk delivery is
unusual (e.g. `'"co', 'de":"x'`), the first call leaves `_buf = 'co'` (2
chars, keep = 5); second call appends, `_buf = 'code":"x'`. Find succeeds.
OK. But: if a chunk contains a partial-match-then-rejection (e.g.
`'"codename":42, "code":"x'`), the first `find` matches at offset 0, advances
past `"code"`, enters `after_colon`, sees `n` (not colon/whitespace), bails
to `seek` — but slices buf past the consumed prefix `"codename"`, leaving
`":42, "code":"x` — second find succeeds. OK.

The real issue: `_seek_needle = f'"{field}"'`. For `field="code"` and JSON
`{"code_block": ..., "code": "..."}`, the first `find` finds `"code"` at the
start of `"code_block"`. After consuming, `after_colon` sees `_` (not `:` not
ws) — bails back to seek. Good. But each false-positive miss costs an O(n)
re-scan from current position. Not a bug, just a perf trap for adversarial
field names that overlap with prefixes of common JSON keys.
**Why it bites:** Theoretical perf; not observed in practice (`"code"` is the
target field name and overlaps are uncommon).
**Fix sketch:** Use a more strict needle `f'"{field}":'` (require colon
adjacency, skipping whitespace requires lookahead — complicates). Document the
quadratic-worst-case on overlapping field names.
**Test sketch:** N/A — perf only.

---

### STR4-11 [MED] `_handle_unknown_state` flushes orphan block but doesn't reset `_fence_opened_at` / fence config until next fence opens
**Problem:** `response_flow.py:1469` calls `_reset_fence_state()` at entry — good.
But after it sets `_state = "NORMAL"` and `_active_block = None`, `_fence_opened_at`
has already been set to None by `_reset_fence_state`. So far so good. BUT
`_handle_unknown_state` is reached when `_state` is none of NORMAL / IN_CODE /
IN_INDENTED_CODE / IN_MATH. The only way to enter this state today is via
direct mutation (test paths). If a future code path sets `_state = "IN_TABLE"`
or similar without owning fence state, `_reset_fence_state` would reset the
backtick char + depth of an unrelated fence-in-progress on a NEXT process_line.
**Why it bites:** Latent — no current entry path. Defensive only.
**Fix sketch:** Add `assert self._state in ("NORMAL", "IN_CODE", "IN_INDENTED_CODE",
"IN_MATH")` at process_line entry, with an il-ex-1-exempt tag if necessary,
so unknown states are surfaced not silently recovered.
**Test sketch:** N/A.

---

### STR4-12 [MED] `_NUMBERED_LINE_RE` captures `\d{1,3}` but `_code_fence_buffer` cap allows runaway 500-line accumulation before fallback
**Problem:** `response_flow.py:298, 2152-2158`. The InlineCodeFence trigger
requires ≥2 numbered lines; until then the buffer accumulates. The cap
`_MAX_CODE_FENCE_BUFFER = 500` drops overflow silently. But there is NO timeout
or flush trigger on a SINGLE pending numbered line that's followed by 499
other non-numbered prose lines — wait, actually `_flush_code_fence_buffer`
is called liberally throughout the dispatch path. Re-checking…
`_dispatch_normal_state` line 1390/1396/1411 calls it before math/fence/indent
transitions. `_dispatch_prose` doesn't explicitly call it. So a stream of
prose that interleaves one numbered line with normal prose accumulates one
entry until a non-prose dispatch event fires. Effective: 1-line buffer + flush
on event boundary. OK, but: when `_flush_pending_heading` fires inside
`_flush_code_fence_buffer` (line 2177), it can mount a heading BEFORE the
single buffered numbered line is written, reordering them visually.
**Why it bites:** Stashed ATX heading + 1-numbered-line buffer: heading
appears AFTER the numbered line is written, but the heading was emitted
earlier in the input stream. Out-of-order render.
**Fix sketch:** Move `_flush_pending_heading` BEFORE the buffer drain in
`_flush_code_fence_buffer`, OR write buffered lines after the heading flush
completes (current order should be: stash → numbered line → heading-target
arrives → flush_buffer → wrote numbered → … → heading commit later). Audit
the call-order and document.
**Test sketch:** feed `"## H1"`, `"1 | code"`, `"more text"`, then end-of-turn
flush; assert the H1 commits BEFORE the numbered code prose.

---

### STR4-13 [LOW] `_make_rule` uses `app.size.width - 6` cap but `_resolve_log_width` already includes a similar fallback — possible double-discount on pre-layout
**Problem:** `response_flow.py:368-378` cascades `_resolve_log_width` →
`log.app.size.width` → 80. Then caps at `app.size.width - 6`. The
`_resolve_log_width` fallback at line 355 already subtracts 6. So a
freshly-mounted log returns `app.size.width - 6` from `_resolve_log_width`,
then `_make_rule` caps it at `app.size.width - 6` (same number). No drift,
but the cap line is dead code in the pre-layout path. Latent — could become
mis-cap if either fallback's `-6` is ever tweaked independently.
**Why it bites:** Maintenance hazard. No visible bug.
**Fix sketch:** Comment the duplication: "_resolve_log_width already applied
-6 fallback; cap is a defensive ceiling for the post-layout branch."
**Test sketch:** N/A.

---

### STR4-14 [LOW] `streaming_microcopy._microcopy_text` doubles the separator glyph between segments AND elapsed when both pad with spaces
**Problem:** `streaming_microcopy.py:131-140`. Output shape for the SHELL path
with elapsed: `"▸ 5 lines · 1.2kB · 12s"`. Same `_SEP` glyph reused 3 times
with same dim style. No grouping cue between "data segments" and "elapsed"
suffix — visually they read as 3 peer values rather than 2 data + 1 time.
Concept doc § microcopy contract calls for elapsed to be visually subordinate
(parenthesized or dimmed differently). Current emit pads all segments the
same.
**Why it bites:** Style-only; reader can't tell at a glance which value is the
duration. LOW.
**Fix sketch:** Either parenthesise the elapsed: `t.append(f" ({int(elapsed_s)}s)", style="dim italic")`
or use a different separator before elapsed.
**Test sketch:** N/A — visual contract.

---

### STR4-15 [LOW] `_apply_inline_math` returns early on `"$" not in line` but a `$$x$$` re-substitution can introduce new `$` markers
**Problem:** `response_flow.py:2008-2020`. Two-stage substitution:
1. `_INLINE_DOUBLE_MATH_RE.sub(...)` replaces `$$x$$` with unicode (which
   never contains `$` — `_SYMBOL_TABLE` has no `$` mappings).
2. Re-check `if "$" not in line:` before single-`$` pass.

The second check is correct today. But if `_SYMBOL_TABLE` ever gains an entry
producing `$` (e.g. some currency macro), the second `$` pass would run on the
output of pass 1, potentially mis-substituting. Comment the invariant.
**Why it bites:** Latent.
**Fix sketch:** Add a module-level assertion that `_SYMBOL_TABLE` values contain
no `$`, or comment the invariant.
**Test sketch:** N/A.

---

### STR4-16 [LOW] `extract_sidecar` swallows ALL exceptions including the `result_paths[:]` slice on `None`
**Problem:** `body_renderers/streaming.py:570-586`. The bare `except` catches
the `paths and hasattr(tool_call, "result_paths")` branch's assignment, but
swallows any error in the path parsing itself silently. Mirror of STR3-12
(path_search.py) but in the search renderer. Adding a debug log here would
help diagnose silent sidecar misses.
**Why it bites:** Silent — when sidecar fails (e.g. `tool_call.result_paths`
is a tuple, not a mutable list), the failure is invisible and Enter-to-open
just doesn't work.
**Fix sketch:** Replace the bare `except` with `except Exception: _log.debug(...,
exc_info=True)`.
**Test sketch:** patch `tool_call` to be a `SimpleNamespace(result_paths=())`
and assert a DEBUG log is emitted.

---

## Clean spot-checks (no findings)

- `inline_prose.py` post-STR3-3 — `decrement_refcount` is now correct;
  `_alt_strips` already uses comprehension (STR3-13 wasn't on the v3 spec).
- `partial_json.py` — STR2-4/5 still intact; state machine sound.
- `body_renderers/diff.py` — unchanged since v3; word-diff stat parsing
  correct.
- `body_renderers/{empty,_frame,_result_filter,browser_navigate,browser_console}.py`
  — too narrow to host streaming bugs.

## Coverage note

Lines deeply read:
- response_flow.py: 1-2100 deeply; 2100-2425 (`_emit_rule`, `_flush_block_buf`,
  ReasoningFlowEngine) spot-checked.
- inline_prose.py: full file (332 lines).
- partial_json.py: full file.
- streaming_microcopy.py: full file.
- body_renderers/streaming.py: 1-788 (all streaming-tier renderers).
- body_renderers/fallback.py: full file.
- body_renderers/search.py: 1-450 (parsing + virtual list); body widget
  internals skimmed.
- body_renderers/code.py: full file.
- body_renderers/__init__.py: 1-343 (registry, pick_renderer).
- tool_blocks/_streaming.py: 1-1000 (StreamingToolBlock + ToolTail) deeply,
  remainder spot-checked.
- content_classifier.py: full file.
- math_renderer.py: full file.

Skipped or surface-only:
- body_renderers/table.py — Phase C only, not in streaming slice.
- body_renderers/log.py / shell.py / json.py — sampled; outside streaming
  pipeline.
- tool_blocks/_streaming.py lines 1000-1193 — adoption/settled timer machinery,
  not streaming-content flow.
