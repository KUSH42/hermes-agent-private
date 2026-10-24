# Streaming pipeline deep audit v3 — 2026-05-14

Scope: response_flow.py, body_renderers/, partial_json.py, content_classifier.py,
streaming_microcopy.py, inline_prose.py, cwd_strip.py, path_search.py, math_renderer.py.

Survivors and regressions from v1 (STR-*) + v2 (STR2-*) audits land below.
Skipping anything covered by Spec 16 (streaming gaps II) or earlier specs that
the v2 finding index already enumerated.

---

## STR3-1 [HIGH] `_dup_body_ring` double-append on every prose commit
**Location:** `response_flow.py:944` and `response_flow.py:1045/1071/1097`
**Problem:** `_write_prose` → `_guard_cumulative_prefix` already appends the
normalised plain to `_dup_body_ring` in three of its return branches. Control
then continues to `_commit_to_log`, which appends the SAME normalised plain
again at line 944 (added by STR2-13 / ILRING-1). Every primary prose commit
≥ 40 chars therefore writes two consecutive identical entries into a
ring sized `maxlen=8`. Effective unique capacity is 4, not 8.
**Why it bites:** CSDP cross-section dedup loses half its window. Real-world
slow-streaming sessions with > 4 distinct long bodies between repeats stop
catching duplicates the spec was designed to suppress.
**Fix sketch:** Drop the line-944 append in `_commit_to_log`; the guard is the
canonical chokepoint for the prose path. Keep the append in
`_commit_to_log_inline` (line 995) because the inline path bypasses the guard.
Verify by emitting two non-equal long bodies through `_write_prose`, then
checking `_dup_body_ring` length is 2 not 4.
**Test sketch:** Feed three distinct ≥ 40-char paragraphs through `_write_prose`;
assert `len(engine._dup_body_ring) == 3` (not 6) and `engine._dup_body_ring[0]`
equals normalised first paragraph.

---

## STR3-2 [HIGH] `_commit_to_log` clobbers `_last_prose_idx` for non-prose commits
**Location:** `response_flow.py:940`
**Problem:** `_commit_to_log` unconditionally sets
`self._last_prose_idx = None` after every successful commit. The comment says
"_write_prose sets it for non-blank prose" — but `_commit_to_log` is also
called by `_render_footnote_section` (line 1976, 1993), `_flush_math_block`
(line 2038, 2050, 2098), `_flush_code_fence_buffer` (line 2195, 2204),
`_emit_rule` (line 2253, 2263), and `_render_cite_dim` indirectly. After any
of these primary commits, `_last_prose_idx` is `None` for the next
`_write_prose_inline_emojis` boundary-dedup check (line 1714), causing the
NEP-3 trailing-emoji boundary dedup to silently skip even when the
just-committed line was eligible.
**Why it bites:** Spurious duplicate prose emission after footnote/math/HR
segments that end with an emoji.
**Fix sketch:** Move the `_last_prose_idx = None` clear out of
`_commit_to_log` and into `_write_prose` itself (only when committing a
blank). Or: set `_last_prose_idx = self._logical_index - 1` for non-blank
commits inside `_commit_to_log` (matching `_commit_to_log_inline` at line
992) and let `_write_prose` overwrite only on its own dedup paths.
**Test sketch:** Sequence `_write_prose(non-blank-with-emoji)` then
`_emit_rule()` then `_write_prose(same-stripped)`; assert NEP-3 fires and
the second prose is dropped.

---

## STR3-3 [HIGH] `InlineImageCache.decrement_refcount` drops entry on first
default-widget-id decrement
**Location:** `inline_prose.py:145` and `inline_prose.py:186-194`
**Problem:** `get_strips(span, mode, widget_id=0)` creates the entry with
`widget_ids = set()` (line 145 — empty when widget_id=0). On the very first
`decrement_refcount(...,0)` for that entry, `entry.widget_ids.discard(0)` is
a no-op against an empty set, and `not entry.widget_ids` evaluates True →
the entry is dropped via `_drop_entry`, which fires a Kitty delete sequence
for any non-zero `image_id`. Any callsite that omits `widget_id` (or passes
0) destroys a valid TGP entry the first time it tries to release.
**Why it bites:** Flickering inline images, repeated full re-render on every
unmount cycle, possibility of orphan Kitty image IDs if the widget remounts.
**Fix sketch:** Either (a) require widget_id ≠ 0 (assert at `get_strips`),
or (b) treat the `widget_id == 0` path as untracked (skip `discard` AND skip
the `not entry.widget_ids → drop` branch). Simplest: in `decrement_refcount`
only drop when widget_id was actually present in the set (`if widget_id in
entry.widget_ids: discard; if not entry.widget_ids: drop`).
**Test sketch:** Construct an `InlineImageCache`, call `get_strips(span, mode)`
twice (no widget_id), call `decrement_refcount(span, mode, 0)`; assert the
cache key is still present.

---

## STR3-4 [MED] FIFO eviction wrongly described as "oldest" — actually NOT
LRU on hits
**Location:** `content_classifier.py:48-63`
**Problem:** `_cached_classify` looks up by MD5 hash but never re-orders on a
hit. The eviction policy is therefore strict FIFO by insertion. The comment
"Evict oldest entry when at capacity" is accurate but misleading next to an
LRU-shaped dict + OrderedDict mental model — `_classify_cache.pop(next(iter
(_classify_cache)))` removes the FIRST inserted key, regardless of how often
it has been hit. A 17th classification of a hot 64 KiB payload can evict a
warm entry while never-touched stale entries from earlier session start
survive longer.
**Why it bites:** Reclassification work on hot tool outputs when many distinct
payloads flow through in a session. Minor — 16 × 64 KiB ≈ 1 MiB cap is fine
either way; mainly a correctness-of-comment issue, but the same hash hitting
classification multiple times in a 16-slot FIFO is a real cost.
**Fix sketch:** Either move to genuine LRU
(`OrderedDict` + `move_to_end` on hit) or rename `_classify_cache` →
`_classify_fifo` and rewrite the comment. The former is two lines.
**Test sketch:** Insert 16 entries A..P, hit A again, insert Q; assert A is
still present (not B).

---

## STR3-5 [MED] `_microcopy_text` ignores `elapsed_s` — silent removal of
elapsed counter for SHELL/FILE/SEARCH/WEB/MCP/CODE/UNKNOWN
**Location:** `streaming_microcopy.py:123-137`
**Problem:** `_microcopy_text(segments, elapsed_s, stall)` accepts
`elapsed_s` but never emits it. Only the AGENT path (line 78-79) and the
shimmer label render an elapsed-seconds suffix. Every other category — SHELL,
FILE, SEARCH, WEB, MCP, CODE, UNKNOWN — drops `elapsed_s` on the floor.
This is either a regression from a prior format that used `· 12s` after the
last segment, or a deliberate change that should be documented.
**Why it bites:** Users lose at-a-glance "how long has this tool been
streaming?" cue for every non-agent category — the header still shows
duration, but the streaming line that previously displayed `2 lines · 1.2kB
· 12s` now reads `2 lines · 1.2kB`. The parameter being unused is a smell
that the test suite likely doesn't pin the elapsed-suffix contract.
**Fix sketch:** Either delete the `elapsed_s` param + all call-site arguments,
or append `f" {GLYPH_META_SEP} {int(elapsed_s)}s"` (matching the AGENT
branch) when `elapsed_s >= 1.0`. Pick one and add a regression test.
**Test sketch:** For each category, call `microcopy_line(spec, state(elapsed=5))`
and assert the rendered plain contains either `5s` (if displayed) or assert
it doesn't (if intentionally removed) — pin the contract.

---

## STR3-6 [MED] `_handle_unknown_state` blank-line gate vs try/finally write-back
**Location:** `response_flow.py:1473-1481` and `response_flow.py:1636-1637`
**Problem:** `_handle_unknown_state` returns False and clears `_prev_raw = ""`
inside the dispatcher. The caller `process_line` runs in a try/finally that
ALWAYS re-assigns `self._prev_raw = raw` at the finally block (line 1637).
So the cleared `_prev_raw` is immediately overwritten to the recovery-line's
raw. The IN_INDENTED_CODE blank-line gate checked in `_dispatch_normal_state`
(line 1429) runs INSIDE this same `process_line` invocation BEFORE the
finally fires — so the clear is correct for the current line — but the
comment on line 1475-1479 ("for the next line") is wrong: the clear only
affects within-line classification. STR2-6 listed this; v2 said the
try/finally handled ordering. It does, but the comment is misleading and a
future refactor that moves the gate AFTER the finally write would silently
break.
**Why it bites:** Latent — correct today, fragile next time someone touches
prev_raw ordering.
**Fix sketch:** Pin with a unit test that verifies `_prev_raw == ""` is
visible to `_dispatch_normal_state` during recovery. Update the comment to
say "current-line gate" not "for the next line".
**Test sketch:** Force `_state = "BOGUS"`, call `process_line("    code")`
where the prior `_prev_raw` is non-empty; assert IN_INDENTED_CODE branch
fired (the blank-line gate saw `""`).

---

## STR3-7 [MED] `_apply_inline_math` runs `_get_math_renderer()` per match
without caching the result
**Location:** `response_flow.py:1999-2020`
**Problem:** Each call to `_get_math_renderer()` is cheap after first call
(module singleton), but `replace_double_math` and `replace_math` both call
`_get_math_renderer().render_unicode(...)`. `render_unicode` iterates
`sorted(_SYMBOL_TABLE, key=len, reverse=True)` (~80 entries) for EVERY inline
math span on EVERY line. With multiple `$x_1^2$` spans per line in a long
math paragraph this is O(matches × 80) per line. Not catastrophic, but
`_SYMBOL_TABLE` sort + iteration is unhashable per-call work that could be
precomputed module-level (sorted-keys list cached once).
**Why it bites:** Modest CPU on math-heavy assistant turns; latency budget
risk on slow terminals.
**Fix sketch:** Precompute `_SYMBOL_KEYS_DESC = sorted(_SYMBOL_TABLE, key=len,
reverse=True)` at module import in `math_renderer.py` and use it in
`render_unicode`.
**Test sketch:** N/A — perf-only; profile before/after on 1k-call benchmark.

---

## STR3-8 [MED] `SkinColors._hex_re` rejects valid 3-digit and 8-digit hex
**Location:** `body_renderers/_grammar.py:166`
**Problem:** `_hex_re = re.compile(r"^#[0-9a-fA-F]{6}$")` — strictly six hex
digits. `#fff` (3-digit shorthand) and `#aabbccdd` (8-digit with alpha) are
silently rejected and fall back to defaults. SKN2-3 in v2 raised the analogous
issue in `_resolve_color`; the same regex shape is duplicated here and was
not updated to match. Skin authors switching to a CSS-style shorthand silently
get default colors with no warning.
**Why it bites:** Skin changes don't take effect; debugging requires reading
the regex. Renderer colors silently revert to hardcoded defaults.
**Fix sketch:** Either reuse the canonical HEX_RE from skin_engine (the
consolidated regex from STR2 SKN2 work) or update to
`^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$`. Log a warning at
fallback time so silent rejection is visible.
**Test sketch:** Mock `app.get_css_variables` to return `{"primary": "#fff"}`;
assert `SkinColors.from_app(app).accent == "#fff"` (or the upcast equivalent).

---

## STR3-9 [MED] `StreamingSearchRenderer.render_stream_line` truncation
threshold uses `2 * _w` but truncates to `_w`
**Location:** `body_renderers/streaming.py:531-536`
**Problem:** `if len(raw_t.plain) > 2 * _w: raw_t.truncate(_w,
overflow="ellipsis")`. A 1.5×terminal-width line is left untouched and
wraps; a 2.01× line is hard-truncated to one terminal width. The threshold
factor is undocumented and inconsistent: lines in the gap `(w, 2w]` neither
truncate nor wrap consistently with surrounding renderers. Also: `len(raw_t.
plain)` counts characters, not cell widths — wide-char content (CJK,
emoji) crosses the threshold sooner than expected.
**Why it bites:** Inconsistent visual contract for search results that span
near the terminal width. Wide-char content surprises.
**Fix sketch:** Document the intent ("only truncate lines that would scroll
beyond 2 visual rows of wrap") and use `cell_len(raw_t.plain)` to make the
threshold cell-aware. Or replace with a simpler `if cell_len > _w` truncate
contract.
**Test sketch:** Stream a line of `len = 1.5 * width`; assert it is NOT
truncated. Stream `len = 2.1 * width`; assert it IS truncated to `_w` cells
with ellipsis.

---

## STR3-10 [MED] `select_body_renderable` short-circuits on JSON pretty when
content is a top-level JSON scalar
**Location:** `body_renderers/fallback.py:29-50, 53-76`
**Problem:** `_maybe_json_pretty` accepts `dict` or `list` only (line 37-38),
which is correct — but the call site `select_body_renderable` doesn't guard
against `raw` being a JSON-encoded string (`"hello"`) or number (`42`). These
parse successfully via `json.loads` but return None at line 38, then
`fallback_text` is returned by identity — fine in isolation, but MCPBody-
Renderer.finalize (streaming.py:721-757) compares `selected is fallback_text`
to decide "plain text → let stream stand". For a payload that IS a top-level
JSON scalar but contains escape sequences the user expects unescaped, we
display the raw `"hello\\nworld"` instead of pretty-printing or unescaping.
**Why it bites:** MCP tools that return a JSON-encoded string (a common
escape hatch) display with literal backslash-n instead of unwrapped content.
**Fix sketch:** In `_maybe_json_pretty`, accept `str` as well — if `isinstance(
obj, str)`, return a Text containing the unescaped string. Or document
the intentional behavior and add a regression test for the contract.
**Test sketch:** Feed `'"line1\\nline2"'` (valid JSON string with escaped
newline) through MCPBodyRenderer.finalize; assert output contains a real
newline OR explicitly assert the literal-`\\n` contract.

---

## STR3-11 [MED] `_render_web_search_results` style mixes link + non-link via
string concat without space
**Location:** `body_renderers/streaming.py:470`
**Problem:**
```python
t.append(f"  {url}\n", style="cyan link " + url if url.startswith("http") else "cyan")
```
Python parses this as
`f"...{url}\n", style=(("cyan link " + url) if url.startswith("http") else "cyan")`
— correct. But if `url` contains a space (e.g. mangled URL with `%20`
already decoded), the resulting style string parses incorrectly in Rich.
Rich style parser would then drop the entire style. Minor robustness gap.
**Why it bites:** Edge case — mangled or pre-decoded URLs render unstyled.
**Fix sketch:** Use `Style(color="cyan", link=url)` directly via
`from rich.style import Style` rather than string concatenation.
**Test sketch:** Feed `{"url": "https://foo bar.com"}` and assert the entry
renders as cyan (style accepted).

---

## STR3-12 [LOW] `_walk._iwalk` silently swallows OSError for the entire
directory on `os.scandir` failure
**Location:** `path_search.py:220-221`
**Problem:** `except OSError: continue` (il-ex-1-exempt) skips the WHOLE
directory on any `os.scandir` failure. There is no debug log even at
TRACE — when scanning fails due to permissions, transient FS error, or a
race against rmdir, the user sees fewer results with no signal. The inner
loop (line 211) is the same.
**Why it bites:** Silent under-reporting of search hits when the FS is
flaky or contains protected dirs.
**Fix sketch:** Add `_log.debug("path_search: scandir failed for %s",
dirpath, exc_info=True)` (still cheap; only fires when broken). Same for
the inner per-entry catch. The exempt tag stays.
**Test sketch:** Patch `os.scandir` to raise PermissionError; assert a
DEBUG log was emitted naming the path.

---

## STR3-13 [LOW] `_alt_strips` returns aliased Strip objects across rows
**Location:** `inline_prose.py:289-291`
**Problem:** `return [Strip([Segment(alt)])] * span.cell_height` — list
multiplication shares the SAME Strip object for every row. Strip is treated
as immutable in current code paths, but any future render code that mutates
a strip in place (e.g. an `adjust_cell_length` that mutates rather than
returns new) would corrupt every row of the multi-row alt-text fallback.
**Why it bites:** Defensive — latent risk against future Strip API changes.
**Fix sketch:** `return [Strip([Segment(alt)]) for _ in range(span.cell_height)]`
**Test sketch:** Assert `_alt_strips(span_height_2)[0] is not result[1]`.

---

## STR3-14 [LOW] `_strip_stray_role_glyph_prefix` allows offset-mismatch
between plain and rich_text when emoji is multi-byte
**Location:** `response_flow.py:263-276`
**Problem:** `offset = m.end()` is a Python str index; `rich_text[offset:]`
slices the Text by the same index. For BMP emoji this aligns. For non-BMP
emoji codepoints (e.g. `\U0001F300`), Python str indexes by codepoint, and
Rich Text indexing also uses codepoint indexing internally, so this works.
But the `_EMOJI_BASE` regex includes `\U0001F300-\U0001FAFF` (line 244) —
single codepoints in str. OK in practice. The risk is when callers feed in
a Text whose `_text` is the result of `Text.from_ansi` of pre-grapheme-cluster
content that may have been NFC-normalised differently. Latent.
**Why it bites:** Possible visual misalignment of the role-glyph stripped
output for unusual inputs. Not exploitable today.
**Fix sketch:** Add an assertion `len(plain) == cell_len(rich_text.plain)`
or comment the invariant explicitly. No code change unless a failure is
observed in the wild.
**Test sketch:** Feed `"🔥 TITLE"` and assert `(tail, rich_text[end:])`
plain matches `rich_text[end:].plain`.

---

## STR3-15 [LOW] `_apply_cont_indent` measures `len(indent)` for cell width
**Location:** `response_flow.py:506-529, 545-557`
**Problem:** `rest_width = max(width - len(indent), 20)` and `cur_vis =
cell_len(indent) + wlen`. The mix of `len(indent)` (codepoints) and
`cell_len(indent)` (cells) is internally inconsistent. For ASCII-only
indents this is fine, but emoji-bullet continuation indents (computed by
`_detect_list_cont_indent` line 494 as `" " * (prefix_cells + 1)`) are
ASCII spaces, so the bug is currently dormant. Still: `len(indent)` and
`cell_len(indent)` should be the same call.
**Why it bites:** Inconsistent. If continuation indents ever switch to
non-ASCII characters, wrap budget will drift.
**Fix sketch:** Replace `len(indent)` with `cell_len(indent)` in both
`_apply_cont_indent` and `_apply_cont_indent_ansi`.
**Test sketch:** Construct an indent containing a wide-cell char and verify
the wrap budget reduces correctly.

---

## STR3-16 [LOW] `MathRenderer.render_unicode` `_SUP_SINGLE` consumes the
backslash of `^\alpha`, losing the superscript intent
**Location:** `math_renderer.py:62, 100-106, 115-119`
**Problem:** `_SUP_SINGLE = re.compile(r"\^(.)")` greedily matches `^\` from
`^\alpha`, substituting to `\` (no mapping in `_SUPERSCRIPT_MAP`).
Subsequent symbol-table replacement turns the surviving `\alpha` into `α`,
and step-6 backslash-strip removes nothing extra. Net result: `^\alpha`
renders as `α` (loses the superscript marker entirely). The translate maps
silently produce the original char when no entry exists.
**Why it bites:** Math expressions like `x^\alpha` lose semantic content.
**Fix sketch:** Either run symbol-table replacement BEFORE `_SUP_SINGLE`, or
make `_SUP_SINGLE` skip `\` (`r"\^([^\\])"`).
**Test sketch:** `render_unicode(r"x^\alpha")` → expect a result containing
`α` AS a superscript marker (e.g. literal `^α` or `xᵅ`), not bare `xα`.

---

## STR3-17 [LOW] `_LITERAL_ANSI_RE` matches `\\033` and `\\u001b` but not
the typed `\e` form
**Location:** `response_flow.py:237`
**Problem:** Pattern `(?:\\x1b|\\033|\\u001b)\[…`. Many shells, especially
in shell logs, also emit `\e[` (the bash echo -e convention). v2 STR2-18 added
`\033` and ``; `\e` is not in the alternation. Low: rare in tool
outputs but observable in pasted shell snippets.
**Why it bites:** Pasted shell content with `\e[` literals doesn't get the
dim bracket-notation replacement.
**Fix sketch:** Add `\\e` to the alternation: `(?:\\x1b|\\033|\\u001b|\\e)`.
**Test sketch:** Assert `_replace_ansi_literals(r"\e[31mfoo\e[0m")` produces
the bracket-notation output.

---

## Clean sections (spot-checked, no findings)

- `cwd_strip.py` — small file, regex is correctly backreferenced (no
  cross-pair overmatch). Returns cleaned text and rstripped. Clean.
- `partial_json.py` — STR2-4 / STR2-5 fixes both present and correct.
  State transitions verified: lone surrogates handled at 5 distinct sites
  (escape-flush, in-string `\\`-escape, literal char, close-quote, and
  BMP-after-pending). Position-indexed `_drain` avoids O(n²). No new bugs.
- `body_renderers/diff.py` — STR2 word-diff logic structurally sound; the
  stat parsing handles trailing `pending_removed` correctly at function
  end. The `_hunk_context` regex isn't anchored at end but `^` anchored
  is sufficient. No issues found.
- `body_renderers/_grammar.py` (other than STR3-8) — glyph fallback table
  complete; default/from_app symmetry holds.
- `body_renderers/empty.py`, `_frame.py`, `_result_filter.py` — too small
  to host streaming bugs; nothing of interest.

## Coverage note

Files/regions spot-checked:
- response_flow.py: all of lines 1-1100 deeply; 1250-1750 deeply;
  1750-2415 spot-checked. Skipped: `ReasoningFlowEngine` overrides
  (lines 2336-2415) since most are stubs.
- body_renderers/streaming.py: all 780 lines.
- body_renderers/_grammar.py: lines 1-353.
- body_renderers/__init__.py: lines 1-340 (registry + pick_renderer).
- body_renderers/fallback.py: full file.
- body_renderers/diff.py: lines 1-400; remainder is widget plumbing.
- body_renderers/search.py: lines 1-120 (parsing); widget body skimmed.
- body_renderers/browser_snapshot.py: header + walker (lines 1-80).
- body_renderers/base.py: full file (lines 1-100 deeply).
- partial_json.py: full file.
- content_classifier.py: full file.
- streaming_microcopy.py: full file.
- inline_prose.py: full file.
- cwd_strip.py: full file.
- path_search.py: full file.
- math_renderer.py: full file.

Not deeply read (out of slice or low risk for this audit slot):
- body_renderers/{browser_console, browser_navigate, code, json, log,
  shell, table}.py — sampled headers; no obvious bugs in those files'
  finalize/render contracts but a fresh reviewer should sweep table.py
  width-budgeting and shell.py exit-code coloring.
