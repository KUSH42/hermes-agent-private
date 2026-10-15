# TUI Spec 26 — Streaming IV: chokepoint imbalance redux + ANSI/regex/router tail

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v4.md` (streaming slice STR4-1..16; cross-slice theme 1)
**Severity:** HIGH (STR4-1..4); MED (STR4-5..13); LOW (STR4-14..16)
**Test file:** `tests/tui/test_streaming_iv.py`
**Estimated tests:** ~32 new tests in `test_streaming_iv.py` + 1 new invariant class (ILSTREAM-1) in `test_invariants.py`

---

## Summary

Spec 20 (STR3-1, STR3-2) cleaned up the `_commit_to_log` chokepoint by removing
the duplicate `_dup_body_ring` append and re-arming `_last_prose_idx` after
every commit. That patch was correct for the **two prose paths** the audit had
looked at — but the engine has **twelve commit sites** (footnote rule
+ body, math sync/late/fallback × 3, HR/heading-rule × 2, code-fence-buffer
fallback × 2, plus the prose path). Four sites bypass
`_guard_cumulative_prefix` and now disagree with the two patched paths:

- **STR4-1**: `_last_prose_idx` is unconditionally re-armed even on blank /
  separator / footnote / math / HR commits, violating the "non-blank prose"
  field contract. NEP-3 boundary-dedup + emoji-suffix `startswith` rewrite now
  fire against non-prose lines.
- **STR4-2**: `_dup_body_ring` is populated **only** in `_guard_cumulative_prefix`
  (the prose path). Footnote/math/HR/code-fence commits no longer ring-track,
  so CSDP-2 cross-section dedup goes blind on long-output turns.
- **STR4-3**: `_apply_write_to_log` overwrites `_log_plains[prev_idx]` for
  emoji-suffix decoration but leaves the **old** plain in `_dup_body_ring` —
  later legitimate re-emissions of the old plain are dropped silently.

The fix lands a single helper that owns BOTH `_last_prose_idx` and
`_dup_body_ring` updates and routes every prose commit through it, then adds
**ILSTREAM-1**: an AST gate that walks `response_flow.py` and asserts every
prose-commit site agrees on the contract — no caller can re-introduce the
divergence by adding a fifth bypass path. The remainder of the spec sweeps the
ANSI / regex / renderer-routing tail flagged by STR4-4..16.

The chokepoint cluster (STR4-1..3) is the load-bearing work; without the
invariant gate, the same regression will recur on the next Spec 20-style
cleanup.

---

## STR4-1 [HIGH] STR3-2 over-corrects: `_last_prose_idx` armed on non-prose commits

### Problem

`hermes_cli/tui/response_flow.py:950`:

```python
self._prose_log.write_with_source(rich_text, plain)
self._log_texts.append(rich_text)
self._log_plains.append(plain)
self._logical_index += 1
# STR3-2: previously set to None unconditionally, which silently disarmed NEP-3
# boundary dedup after every non-prose commit (footnote, math, rule, code-fence,
# cite-dim). Mirror _commit_to_log_inline:992 — point at the just-committed line.
self._last_prose_idx = self._logical_index - 1
```

Field docstring at L815 still asserts:

```python
self._last_prose_idx: "int | None" = None  # index of most-recently committed non-blank prose line
```

`_commit_to_log` is the canonical sink for twelve call sites (verified by
`grep -n "self._commit_to_log\b" hermes_cli/tui/response_flow.py`):

| Line | Caller | Commit kind |
|---|---|---|
| 919 | `_commit_to_log` (self-recursion, SECT-2 blank injection) | blank |
| 1132 | `_write_prose` | prose |
| 1770 | `_write_prose_inline_emojis` (SECT-2 blank inject) | blank |
| 1985 | `_render_footnote_section` (separator rule) | rule |
| 2002 | `_render_footnote_section` (footnote body) | non-prose body |
| 2047 | `_flush_math_block` (sync unicode fallback) | math |
| 2059 | `_flush_math_block` (panel-missing fallback) | math |
| 2107 | `_mount_math_unicode` (late-arriving worker) | math |
| 2204 | `_flush_code_fence_buffer` (multi-line fallback) | code |
| 2213 | `_flush_code_fence_buffer` (single-line fallback) | code |
| 2262 | `_emit_rule` (heading + rule combined) | rule |
| 2272 | `_emit_rule` (HR only) | rule |

The unconditional set at L950 arms `_last_prose_idx` against the separator
`"─" * 40` (L1985), footnote bodies (L2002), math fallback strings (L2047/59/107),
HR rules (L2272), and code-fence fallback lines (L2204/13). NEP-3 dedup at
L1726 then reads `_log_plains[_nep3_prev_idx]` — which is now a rule string —
and emoji-suffix decoration at L1780 fires `plain.startswith(prev_plain)`
against `"─" * 40` or a footnote body prefix.

### Why it bites

After a footnote section finalizes, the next emoji-bearing prose line in the
same/next turn can be silently dropped (if its prefix coincides with a
separator) or have its `rich_text` replayed *over* the rule line via
`_apply_write_to_log` — a corrupted display where the rule is replaced by an
emoji-decorated prose line.

User-visible: footnote-heavy turn → next emoji prose line vanishes or
overwrites the footnote separator rule.

### Fix

Introduce a private helper that owns the `_last_prose_idx` + `_dup_body_ring`
contract together. The helper is the **only** place either field is mutated
from `_commit_to_log` / `_commit_to_log_inline`. Bypass paths
(`_apply_write_to_log`, `_guard_cumulative_prefix`) are handled separately
(STR4-3 and existing).

**Step 1.** Insert a helper immediately after the `_assert_log_invariant` METHOD DEFINITION CLOSES (i.e., add a new `def _record_committed_prose` at module/class level after the closing line of `def _assert_log_invariant`; do not insert inside `_assert_log_invariant`'s body):

```python
def _record_committed_prose(self, plain: str) -> None:
    """STR4-1/2: single source of truth for post-commit prose-tracking state.

    Updates _last_prose_idx ONLY when plain is non-blank (per field
    docstring at L815: "most-recently committed non-blank prose line").
    Appends to _dup_body_ring for long bodies, mirroring the contract
    that _guard_cumulative_prefix enforces for the prose path.

    Called from _commit_to_log and _commit_to_log_inline AFTER
    _log_texts/_log_plains have been mutated and _logical_index bumped.
    NOT called from blank-injection self-recursion (SECT-2): the injected
    blank carries `plain == ""` and the strip-guard skips it naturally.
    """
    if plain.strip():
        self._last_prose_idx = self._logical_index - 1
    if len(plain) >= _DUP_BODY_MIN_LEN:
        self._dup_body_ring.append(_normalise_trailing_emoji(plain))
```

**Step 2.** Replace `_commit_to_log` L950 (the unconditional set) with:

```python
self._prose_log.write_with_source(rich_text, plain)
self._log_texts.append(rich_text)
self._log_plains.append(plain)
self._logical_index += 1
# STR4-1/2: route prose-tracking updates through _record_committed_prose.
# - _last_prose_idx armed only when plain.strip() (field docstring at L815).
# - _dup_body_ring fed from every commit path, not just _guard_cumulative_prefix.
self._record_committed_prose(plain)
# STR3-1: removed duplicate _dup_body_ring append. _guard_cumulative_prefix
# still appends for the prose-path; _record_committed_prose is idempotent
# w.r.t. the ring (deque dedup is not required — see ILSTREAM-1 §B).
self._assert_log_invariant("_commit_to_log")
```

**Step 3.** Replace `_commit_to_log_inline` L1001-1004:

```python
# Before (current):
self._last_prose_idx = self._logical_index - 1
self._guard_last_plain = plain
if len(plain) >= _DUP_BODY_MIN_LEN:
    self._dup_body_ring.append(_normalise_trailing_emoji(plain))
```

```python
# After:
# (`_guard_last_plain = plain` is intentionally preserved — SCP-2 baseline tracking is a separate concern from STR4-1/2)
self._guard_last_plain = plain
self._record_committed_prose(plain)
```

The `_guard_last_plain = plain` set is preserved (SCP-2 baseline tracking is a
distinct concern from STR4-1/2).

**Step 4 — double-write audit.** `_guard_cumulative_prefix` already appends to
`_dup_body_ring` at L1054, L1080, L1106. With Step 2 added, the prose path
runs `_write_prose` → `_guard_cumulative_prefix` (appends) →
`_commit_to_log` → `_record_committed_prose` (appends again). This is
acceptable: the ring is a bounded `deque` (maxlen 8), and the second append of
the same normalised key is a no-op for dedup purposes (the membership test
`_norm in self._dup_body_ring` succeeds either way). Documented inline in the
helper docstring; **do not** add a membership check before append — the cost
is `O(8)` × ring size and not on a hot path. ILSTREAM-1 §B records that
double-appends are tolerated.

### Tests

- `test_last_prose_idx_not_armed_on_blank_commit` — call
  `_commit_to_log(Text(""), "")`; assert `_last_prose_idx` unchanged from the
  prior value (or `None` if pre-init).
- `test_last_prose_idx_not_armed_on_rule_commit` — call `_emit_rule()` (which
  routes through `_commit_to_log(rule, "---")`); assert `_last_prose_idx`
  unchanged.
- `test_last_prose_idx_armed_on_real_prose` — call `_write_prose(rt, "real
  prose content here")`; assert `_last_prose_idx == _logical_index - 1`.
- `test_emoji_suffix_decoration_skips_separator` — emit a footnote separator
  (`"─" * 40` via `_commit_to_log`), then call
  `_write_prose_inline_emojis(rich, "── X ── 🔥")`. Use `unittest.mock.MagicMock`
  to patch `_apply_write_to_log`; assert `_apply_write_to_log` is NOT called with
  the separator line's logical index (i.e., no call where `logical_index == <separator_idx>`).

---

## STR4-2 [HIGH] `_dup_body_ring` no longer populated on footnote/math/HR commits → cross-section dedup window shrinks

### Problem

`response_flow.py:951` comment removed the ring append from `_commit_to_log`:

```python
# STR3-1: removed duplicate _dup_body_ring append. _guard_cumulative_prefix
# is the canonical ring-update chokepoint for the prose path; double-appending
# here halved effective ring capacity from 8 to 4.
```

Of the 12 `self._commit_to_log` call sites enumerated in STR4-1, only **one**
(L1132, `_write_prose`) is preceded by `_guard_cumulative_prefix`. The other
eleven bypass the guard:

- `_render_footnote_section` separator (L1985) and bodies (L2002)
- `_flush_math_block` fallbacks (L2047, L2059)
- `_mount_math_unicode` late-arriving (L2107)
- `_flush_code_fence_buffer` fallback lines (L2204, L2213)
- `_emit_rule` heading + rule (L2262) and HR (L2272)
- SECT-2 blank injection (L919, L1770) — intentionally short; below
  `_DUP_BODY_MIN_LEN` cutoff regardless.

Spec 20 STR3-1's claim "canonical ring-update chokepoint" is correct **for the
prose path only**. The other ten committed-line categories were untracked
post-Spec-20.

### Why it bites

CSDP-2 cross-section dedup was sized for 8 entries to catch
mid-flush re-emissions of long bodies (footnote re-render, math block re-emit,
HR after rule). Post-Spec-20 the ring is fed only from `_write_prose`, so a
footnote/math/HR body that recurs across turns slips past the CSDP-2 guard
unconditionally — v2 dedup caught it; v3+ doesn't.

Real-world surface: long footnote body or math block re-emitted in the next
turn renders twice.

### Fix

STR4-1's `_record_committed_prose` already handles this — it appends to
`_dup_body_ring` for any commit whose plain is `>= _DUP_BODY_MIN_LEN`,
regardless of which `_commit_to_log` caller invoked it. No additional code
beyond STR4-1's helper.

**Step 5 (documentation only).** Update the STR3-1 comment at L951:

```python
# STR4-2: ring update lives in _record_committed_prose so all commit paths
# (footnote/math/HR/code-fence/prose) contribute, restoring CSDP-2 coverage
# on long re-emitted bodies. Double-append by the prose path
# (_guard_cumulative_prefix L1054/80/106 + _record_committed_prose) is harmless;
# membership tests dedup ring hits naturally.
```

### Tests

- `test_footnote_body_ring_tracked` — call `_render_footnote_section` with one
  long body (≥40 chars); assert the normalised body is present in
  `_dup_body_ring`.
- `test_footnote_re_render_dropped_by_csdp2` — render the footnote section
  twice (simulated re-render); assert the second invocation's body
  `_commit_to_log` does NOT produce a `write_with_source` (mock-spy on
  `self._prose_log.write_with_source`). Use `unittest.mock.MagicMock()` to
  replace `self._prose_log.write_with_source`; call `_render_footnote_section`
  twice with the same long body (≥40 chars); assert
  `write_with_source.call_count == 1` (second call is dedup-dropped). Note:
  today's bypass paths skip CSDP-2 entirely; this test will fail pre-fix and
  pass post-fix.
- `test_math_block_ring_tracked` — call `_mount_math_unicode("long unicode
  expression ≥40 chars")`; assert normalised plain is in `_dup_body_ring`.

---

## STR4-3 [HIGH] `_apply_write_to_log` leaves stale `_dup_body_ring` entry after emoji-suffix rewrite

### Problem

L1007-1030 (`response_flow.py`):

> **Note:** The Problem header (L1007-1030) describes the full method section
> relevant to this item; the Patch target (L1020-1026) in the Fix section below
> is the specific lines to modify within it.

`response_flow.py:1007-1030` rewrites `_log_plains[prev_idx]` with a longer
(emoji-decorated) plain, but does NOT touch `_dup_body_ring`. The ring still
contains the normalised **old** plain. Subsequent prose committing the
**old** plain (e.g. recap, re-render) hits the ring at `_guard_cumulative_prefix`
L1101 and is dropped as a "cross-section dup" of a line that no longer
visually exists.

Call path that triggers the bug:

1. `_write_prose("Step 1: do X")` commits via `_commit_to_log` →
   `_record_committed_prose` appends `"Step 1: do X"` to ring (≥40 chars).
2. Next chunk arrives as `"Step 1: do X 🔥"` (emoji-suffix decoration).
3. `_write_prose_inline_emojis` L1793 calls
   `_apply_write_to_log(prev_idx, rich_text)` → mutates `_log_plains[prev_idx]`
   to the decorated form. Ring is **not** updated; still holds the old
   `"Step 1: do X"`.
4. Later: prose recap or panel switch re-emits `"Step 1: do X"`. CSDP-2 check
   at L1101 fires → drop. The line is silently lost.

### Why it bites

Visible after emoji-decoration: the underlying base line becomes
permanently dedup-blocked. Most common at session-end recaps that quote
earlier prose; sometimes during multi-panel switches.

### Fix

In `_apply_write_to_log`, refresh the ring entry: remove the old normalised
plain, append the new normalised plain. Patch at L1020-1026:

```python
if logical_index < len(self._log_texts):
    # STR4-3: refresh _dup_body_ring entry so the post-rewrite normalised
    # plain replaces the pre-rewrite one. Otherwise CSDP-2 silently blocks
    # future re-emissions of the OLD plain that no longer exists in the log.
    old_plain = self._log_plains[logical_index]
    new_plain = new_text.plain
    if len(old_plain) >= _DUP_BODY_MIN_LEN:
        old_norm = _normalise_trailing_emoji(old_plain)
        try:
            self._dup_body_ring.remove(old_norm)  # il-stream-1-exempt: STR4-3 ring refresh on rewrite — not a fresh commit
            # ILEX-1 exemption: bare ValueError pass is the rotation case; il-ex-1-exempt
            # (separate from il-stream-1-exempt tags above — different invariant scheme)
        except ValueError:
            # Ring rotated past the old entry — already evicted; no action needed.
            pass  # il-ex-1-exempt: deque.remove on absent member is the rotation case
    self._log_texts[logical_index] = new_text
    self._log_plains[logical_index] = new_plain
    if len(new_plain) >= _DUP_BODY_MIN_LEN:
        self._dup_body_ring.append(_normalise_trailing_emoji(new_plain))  # il-stream-1-exempt: STR4-3 ring refresh on rewrite — not a fresh commit
    self._prose_log.clear()
    for t, p in zip(self._log_texts, self._log_plains):
        self._prose_log.write_with_source(t, p)
    self._assert_log_invariant("_apply_write_to_log")
```

The `try/except ValueError` covers the rotation case where the old entry has
already been evicted by ring overflow — `deque.remove` raises `ValueError` on
absent member; the post-rewrite append is still correct. The `il-ex-1-exempt` tag on the `except ValueError: pass` is for the **ILEX-1** exception-handler gate (Spec 19); the `il-stream-1-exempt` tags on the `.remove()` and `.append()` calls are for **ILSTREAM-1**. These are two separate exemption schemes; the test `test_apply_write_to_log_ring_rotation_exempt_tag_present` verifies only the ILSTREAM-1 tags.

### Tests

- `test_apply_write_to_log_refreshes_ring` — commit a long prose body
  (`"long body content with enough chars to exceed dup body min len"`, ≥40 chars);
  assert old norm in ring. Then call `_apply_write_to_log(idx, new_text)`
  with emoji-decorated text; assert old norm NOT in ring, new norm IN ring.
- `test_apply_write_to_log_no_false_drop_of_pre_decoration_plain` — same setup;
  after rewrite, call `_write_prose(rt, "long body content with enough chars
  to exceed dup body min len")` again; assert it commits successfully (NOT
  dropped by CSDP-2). Mock-spy on `_prose_log.write_with_source`. Assert
  `_prose_log.write_with_source.call_count == 2` after the second `_write_prose`
  call (first call established the log entry; second call must NOT be dropped by
  CSDP-2 and must produce a second write — call_count must be exactly 2, not 1 or 0).
- `test_apply_write_to_log_handles_ring_rotation` — fill ring with 9 entries
  (ring size 8 → first evicted). Call `_apply_write_to_log` rewriting the
  evicted line. Assert no exception, new norm appended.
- `test_apply_write_to_log_ring_rotation_exempt_tag_present` — parse
  `response_flow.py` source; assert the `_apply_write_to_log` function body
  contains at least one line with `# il-stream-1-exempt:` (specifically on the
  `_dup_body_ring.remove(...)` and `_dup_body_ring.append(...)` lines per
  STR4-3); confirms the ring-refresh exemption tags were not silently removed
  during refactors.

---

## STR4-4 [HIGH] `MCPBodyRenderer.finalize` misses top-level list MCP envelope

### Problem

L747-757 (`body_renderers/streaming.py`):

```python
try:
    obj = json.loads(joined)
    items = obj.get("content", []) if isinstance(obj, dict) else []
    texts = [
        i["text"] for i in items
        if isinstance(i, dict) and i.get("type") == "text" and "text" in i
    ]
    if texts:
        return Text("\n\n".join(texts))
except (json.JSONDecodeError, TypeError, KeyError):  # il-ex-1-exempt
    pass
```

The `isinstance(obj, dict)` guard means `items=[]` for str/list. When `obj` is
a **list** of MCP content items — a documented MCP envelope variant
(`[{"type":"text","text":"foo"}, ...]`) — `items` stays empty, `texts` is
empty, and the path falls through to `select_body_renderable` (JEU-1, L759).
That seam in turn calls `_maybe_json_pretty`, which for `list` instances
pretty-prints rather than unwrapping. The MCP envelope's `text` content is
buried inside a re-serialised JSON dump.

### Why it bites

MCP servers that emit `[{"type":"text","text":"foo"}]` as the top-level
response show pretty-printed JSON instead of the unwrapped text body — a
regression from the envelope-extract path's intent.

### Fix

`body_renderers/streaming.py:749`:

Before:
```python
items = obj.get("content", []) if isinstance(obj, dict) else []
```

After:
```python
# STR4-4: accept both `{"content": [...]}` (dict envelope) and bare list-form
# `[{"type":"text","text":"..."}]` (documented MCP variant).
if isinstance(obj, list):
    items = obj
elif isinstance(obj, dict):
    items = obj.get("content", [])
else:
    items = []
```

### Tests

- `test_mcp_finalize_dict_envelope` — `finalize(['{"content":[{"type":"text","text":"hi"}]}'])`
  returns `Text` with plain `"hi"`.
- `test_mcp_finalize_list_envelope` — `finalize(['[{"type":"text","text":"hi"}]'])`
  returns `Text` with plain `"hi"` (currently returns JSON-pretty).
- `test_mcp_finalize_non_envelope_list_falls_through` —
  `finalize(['[1,2,3]'])` (list of non-dicts) → empty `texts` → falls
  through to `select_body_renderable` (pretty JSON). Confirms the
  list-acceptance path doesn't break non-envelope lists.

---

## STR4-5 [MED] `_INLINE_MATH_RE` callback contract under-documented

### Problem

`response_flow.py:2022-2027`. `replace_math` returns `m.group(0)` (original
`$...$`) when the inner has no `\` / `^` / `_`. Behaviour is correct today —
all currency / shell-variable / typo cases pass through unchanged. The
contract is implicit; no docstring explains why the callback path is the only
correct gate (the regex alone matches `$5.00$`-style false positives).

### Why it bites

Latent maintenance hazard. A future contributor refactoring the regex to
"reject non-math at the regex level" would break legitimate `$5.00$`-style
pass-through.

### Fix

Documentation only. Update `_apply_inline_math` docstring at L2008:

```python
def _apply_inline_math(self, line: str) -> str:
    """Replace $...$ and $$...$$ spans in a prose line with unicode approximations.

    STR4-5 contract: the single-$ regex (_INLINE_MATH_RE) intentionally matches
    any $X$ where X has no $ or newline. The math-vs-currency gate lives in the
    `replace_math` callback (L2025): only inner strings containing \\, ^, or _
    are substituted; everything else returns m.group(0) unchanged. Do NOT
    push this filter into the regex itself — currency / shell-var pass-through
    relies on the callback returning the original literal.
    """
```

### Tests

- `test_apply_inline_math_currency_passthrough` —
  `_apply_inline_math("price $50$")` returns `"price $50$"` unchanged.
- `test_apply_inline_math_substitutes_real_math` —
  `_apply_inline_math("set $x_1$")` returns the unicode-substituted form
  (some non-`$x_1$` string).

---

## STR4-6 [MED] `body_renderers/code.py:_FENCE_RE` O(n²) negative lookahead

### Problem

`body_renderers/code.py:28`:

```python
_FENCE_RE = re.compile(r"^```([a-zA-Z0-9_+-]*)\n((?:(?!```)[\s\S])*)\n```\s*\Z")
```

The `(?:(?!```)[\s\S])*` runs a 3-char negative lookahead at every body
codepoint. For a 10 KiB body that is ~10k × 3-char lookahead. `_detect_lang_from_fence`
(L37-42) is called once per `CodeRenderer.build` and once per
`_rehighlight_body` density toggle — costs compound across multiple
code-result tool outputs.

### Why it bites

Density-toggle latency hitch on turns with several large code blocks.
Observable on multi-block turns at ≥10 KiB each (~30-50ms × N at present
vs <5ms × N with linear pattern).

### Fix

Replace with non-greedy `.*?` + `re.DOTALL`:

```python
# STR4-6: replace O(n²) negative lookahead with linear non-greedy + DOTALL.
# Python's regex engine handles `.*?` against a literal terminator in linear
# time for this shape (no nested quantifier interaction).
_FENCE_RE = re.compile(
    r"^```([a-zA-Z0-9_+-]*)\n(.*?)\n```\s*\Z",
    re.DOTALL,
)
```

The `\Z` anchor preserves the "fence must be the only thing in `text`"
contract — `.*?` is non-greedy, so it grabs the smallest match satisfying the
trailing `\n```\s*\Z` anchor.

### Tests

- `test_fence_re_matches_simple_fence` —
  `_detect_lang_from_fence("```python\nprint(1)\n```")` returns
  `("python", "print(1)")`.
- `test_fence_re_no_internal_fences` — body contains "```" mid-line; assert
  no match (anchor + `\Z` still rejects).
- `test_fence_re_performance` — body of 50 KiB; assert
  `_detect_lang_from_fence` completes in <50ms (loose ceiling; pre-fix is
  10-100× slower). Use `time.perf_counter`; gate via `pytest.mark.perf` if
  the suite runs in resource-constrained CI.

---

## STR4-7 [MED] `_RG_LINE_RE` and `extract_sidecar` mis-parse colon-bearing paths

### Problem

`body_renderers/streaming.py:489`:

```python
_RG_LINE_RE = re.compile(r"^([^:]+):(\d+):")
```

And `extract_sidecar` at L577:
```python
candidate = line.split(":")[0].strip()
```

For a Windows path `C:\proj\foo.py:42:content`: `_RG_LINE_RE.match` yields
`group(1)="C"`, `group(2)` does not match `\d+` (sees `\proj\foo`), so the
match fails entirely and the path header is not emitted. The `extract_sidecar`
split yields `"C"`, paths list contains `"C"` — unopenable.

Linux paths `/proj/foo.py:42:hit` work correctly. The audit scope chose the
Linux contract today; doc it.

### Why it bites

MCP-relayed search results from cross-platform servers show no path header
and silently lose openable paths. User can't jump to file from search hit.

### Fix

Document the contract; reject Windows-style absolute paths from the sidecar
path push so junk `"C"` entries do not pollute `result_paths`. Patch
`extract_sidecar` at L577:

```python
# grep format: "file:line:content"
if ":" in line:
    candidate = line.split(":")[0].strip()
    # STR4-7: skip single-letter candidates (Windows drive-letter prefix
    # mis-parse); the Linux contract requires multi-char paths.
    if candidate and "/" in candidate and len(candidate) > 1:
        paths.append(candidate)
```

Add a module-level doc comment near `_RG_LINE_RE` at L489:

```python
# STR4-7: Linux-only path contract. Windows drive-letter paths
# (`C:\proj\foo.py:42:content`) fail the `\d+` anchor and are silently
# skipped; cross-platform support deferred until an MCP relay reports it.
_RG_LINE_RE = re.compile(r"^([^:]+):(\d+):")
```

### Tests

- `test_rg_line_re_linux_path_matches` —
  `_RG_LINE_RE.match("/proj/foo.py:42:hit")` yields `("/proj/foo.py", "42")`.
- `test_rg_line_re_windows_path_no_match` —
  `_RG_LINE_RE.match(r"C:\foo\bar.py:42:hit")` returns `None` (documented
  pre-fix behaviour preserved; the regex is the source of the limitation).
- `test_extract_sidecar_skips_single_letter_candidate` — feed
  `["C:\\foo\\bar.py:42:hit"]`; assert `result_paths` stays empty (no `"C"`
  junk entry).

---

## STR4-8 [MED] `_maybe_json_pretty` returns `Text(obj)` for ANSI-bearing JSON-encoded scalar

### Problem

`body_renderers/fallback.py:40-41`:

```python
if isinstance(obj, str):
    return Text(obj)
```

STR3-10's unwrap path. When `obj` is a JSON-decoded string that contains
real ANSI bytes (e.g. an MCP-relayed shell output JSON-encoded as
`"[31merror[0m"`), `json.loads` decodes the `` to a real
ESC byte. The current `Text(obj)` constructor treats those ESC bytes as
literal characters; Rich renders them as visible glyphs instead of as a red
color span.

The `FallbackRenderer._select_body_renderable` ANSI guard at L126 runs
against the **raw JSON-encoded** string (which contains the escaped
`` sequence, not real ESC bytes), so it sees no ANSI and routes
through `select_body_renderable` → `_maybe_json_pretty`. The unwrap then
exposes the real ESC bytes too late.

### Why it bites

MCP / web tools that return JSON-encoded `"\x1b[31mfoo\x1b[0m"` strings
display the escape codes as literal garbage (`␛[31m`-style glyphs) instead
of as a red word.

### Fix

`body_renderers/fallback.py:40-41`:

Before:
```python
if isinstance(obj, str):
    return Text(obj)
```

After:
```python
if isinstance(obj, str):
    # STR4-8: JSON-decoded string may contain real ANSI bytes (`...`
    # in the encoded form). Use Text.from_ansi so escapes render as
    # style spans, not literal glyphs.
    return Text.from_ansi(obj)
```

`Text.from_ansi(plain_str)` is a no-op for ANSI-free input (returns a plain
`Text(plain_str)`), so the non-ANSI case is unaffected.

### Tests

- `test_maybe_json_pretty_unwraps_ansi_string` —
  `_maybe_json_pretty(r'"[31mfoo[0m"', colors)` returns a `Text`
  whose first span carries `color=red`. Inspect `Text._spans` or render to
  console and grep the span styles.
- `test_maybe_json_pretty_plain_string_unchanged` —
  `_maybe_json_pretty('"plain text"', colors).plain == "plain text"`.

---

## STR4-9 [MED] `_render_web_search_results` truncation uses codepoint length not cell width

### Problem

`body_renderers/streaming.py:477-481`:

```python
if len(desc) > 120:
    dropped = len(desc) - 117
    desc_main = desc[:117]
    t.append(f"  {desc_main}", style="dim")
    t.append(f"…+{dropped}\n", style=colors.muted)
```

`len(desc)` counts codepoints. CJK text at 80 codepoints occupies 160 cells —
the 120-codepoint threshold breaks. Slicing at `desc[:117]` can land mid
emoji-ZWJ-sequence and produce a fractured cluster.

### Why it bites

Web search results with CJK descriptions over-wrap and can show broken
glyphs at the truncation point.

### Fix

Switch to `cell_len` for the threshold and a cell-aware slice. Patch L477-481:

```python
if desc:
    from rich.cells import cell_len  # noqa: PLC0415
    desc_cells = cell_len(desc)
    if desc_cells > 120:
        # STR4-9: cell-aware truncation. Find the largest prefix whose
        # cell-width is ≤ 117; slice there to avoid mid-cluster cuts.
        cut = 0
        accum = 0
        for ch in desc:
            w = cell_len(ch)
            if accum + w > 117:
                break
            accum += w
            cut += 1
        dropped = desc_cells - accum
        desc_main = desc[:cut]
        t.append(f"  {desc_main}", style="dim")
        t.append(f"…+{dropped}\n", style=colors.muted)
    else:
        t.append(f"  {desc}\n", style="dim")
```

The per-char `cell_len` loop is O(n) and the prefix length is ≤ 120 cells,
so the loop terminates in ≤ 120 iterations regardless of input. For full
grapheme-cluster awareness see HYG3-17 (separate spec); inline math here
deliberately keeps cluster handling to "advance whole-codepoint" since the
v4 audit scopes cluster correctness to HYG3-17.

### Tests

- `test_web_search_truncation_cjk` — feed `desc = "你好" * 80` (160
  codepoints, 320 cells); assert the visible prefix has cell-width ≤ 117 and
  the suffix shows `…+{dropped}` with `dropped == 320 - prefix_cell_width`.
- `test_web_search_truncation_ascii_unchanged` — feed
  `desc = "a" * 200`; assert truncation point at codepoint 117 (cells ==
  codepoints for ASCII; threshold matches old behaviour).

---

## STR4-10 [MED] `PartialJSONCodeExtractor._seek_needle` perf trap on overlapping field prefixes

### Problem

`partial_json.py:67-78`. The seek state uses `_seek_needle = f'"{field}"'` —
no colon. For `{"code_block": ..., "code": "..."}`, the first `find` matches
`"code"` at offset 0, advances, sees `_` in `after_colon`, bails back to
seek. Each false-positive miss is `O(n)` re-scan. Adversarial field names
(target `code` against a JSON with `code_block`, `code_id`, etc.) trigger
quadratic behaviour.

### Why it bites

Theoretical. Today's only consumer field is `"code"`; observed JSON
schemas don't exhibit the overlap pattern.

### Fix

Document the limitation; do not change the needle (a colon-strict needle
requires multi-state lookahead for whitespace tolerance, adding complexity
that is not worth the cost for a theoretical concern). Patch the docstring
near `_drain` at L63:

```python
def _drain(self) -> str:
    """Consume buffered input through the seek → after_colon → before_open_quote
    → in_string state machine.

    STR4-10 perf note: _seek_needle is `f'"{field}"'` (no trailing colon).
    For JSON keys that are prefixes of OTHER keys (e.g. extracting "code" from
    a doc that also has "code_block"), each false-positive match costs an
    O(n) re-scan. Worst case is quadratic in chunk-count × overlapping-key-count.
    Today's only consumer field is "code"; no observed schema triggers this.
    If a future consumer hits the quadratic, switch to a colon-strict needle
    (requires whitespace lookahead — see comment block below for sketch).
    """
```

### Tests

- N/A — perf trap, no functional regression. Document-only fix.

---

## STR4-11 [MED] `_handle_unknown_state` recovers silently from impossible states

### Problem

`response_flow.py:1467-1490`. The method is reached when `_state` is none of
NORMAL / IN_CODE / IN_INDENTED_CODE / IN_MATH. There is no current production
entry path — only test mutations can set `_state` to e.g. `"IN_TABLE"`. The
method silently resets to NORMAL, hiding the bug class "code wrote an
unsupported state".

The L1469 `_reset_fence_state` call also resets `_fence_char` / `_fence_depth`
defensively; harmless today but means a future contributor adding a new
state would have their fence configuration silently reset on recovery.

### Why it bites

Latent. Defensive. The next contributor adding a new `_state` value gets a
silent bug instead of a loud surface.

### Fix

Add an assertion at the top of `process_line` (L1618-1626) so unknown states
surface as a warning, not a silent recovery:

```python
def process_line(self, raw: str) -> None:
    """Process one complete line (no trailing newline)."""
    if self._detached:
        return
    # STR4-11: surface unknown _state values rather than silently recovering.
    # _handle_unknown_state is the test-only recovery path; production code
    # must keep _state ∈ {NORMAL, IN_CODE, IN_INDENTED_CODE, IN_MATH}.
    if self._state not in ("NORMAL", "IN_CODE", "IN_INDENTED_CODE", "IN_MATH"):
        _log.warning(
            "response_flow.process_line: unknown _state=%r; will route through "
            "_handle_unknown_state. Production code must not produce this state.",
            self._state,
        )  # il-ex-1-route: state-recovery diagnostic; not an error path
    # _prev_raw must hold the PREVIOUS line's raw when _dispatch_normal_state ...
```

Do **not** raise — backward compatibility with the existing tests that exercise
the recovery path (TAUD-4 regression) is preserved. The warning is the
surface; existing `_handle_unknown_state` still recovers.

### Tests

- `test_process_line_warns_on_unknown_state` — set `_state = "IN_TABLE"`;
  call `process_line("foo")`; assert `_log.warning` was invoked once with
  `"unknown _state"` substring.
- `test_process_line_normal_state_no_warning` — call `process_line("foo")`
  with `_state == "NORMAL"`; assert no warning. (Regression-resistance: the
  diagnostic must not spam normal traffic.)

---

## STR4-12 [MED] `_flush_code_fence_buffer` flushes heading BEFORE buffered numbered lines → out-of-order render

### Problem

`response_flow.py:2168-2213`. `_flush_code_fence_buffer` at L2177 calls
`_flush_pending_heading()` BEFORE draining the numbered-line buffer. Input
ordering `[heading, numbered_line, prose]`:

1. `"## H1"` arrives → stashed in `_pending_heading` via
   `_stash_or_commit_prose`.
2. `"1 | code"` arrives → buffered via `_commit_prose_line` L2153.
3. `"more text"` arrives → `_commit_prose_line` non-numbered branch →
   `_flush_code_fence_buffer()` at L2160.

The flush at L2177 commits the heading FIRST, then drains the numbered line
at L2204/13. Visual order: heading → numbered line. Input order: heading →
numbered line → text. Both ordered the same? Yes — but the heading was
**stashed** at step 1, meaning it should commit AFTER the numbered line if
the numbered line were a rule-merge candidate. It isn't (numbered lines are
not rule candidates), so the visual order is correct today.

The latent bug: if a future contributor adds another buffered-prose
category (e.g. citation-buffer, plan-buffer) and routes it through
`_flush_code_fence_buffer` similarly, the heading-first flush order can
reorder them against the input stream. Document the contract.

### Why it bites

Latent maintenance. No visible bug today.

### Fix

Documentation. Add a contract comment at `_flush_code_fence_buffer` L2168:

```python
def _flush_code_fence_buffer(self) -> None:
    """Flush any buffered numbered-code lines.

    If buffer has ≥ 2 lines → mount InlineCodeFence widget.
    If buffer has < 2 → write to prose log normally.

    STR4-12 ordering contract: _flush_pending_heading() runs BEFORE the
    buffer drain (L2177). This is correct ONLY because numbered lines are
    never rule-merge candidates — the heading cannot be merged with the
    next emitted line. If a future contributor adds another buffered
    prose category that COULD merge with a heading, swap the order
    (drain first, then flush heading), or document why the new category
    is safe.
    """
```

### Tests

- `test_heading_flush_before_buffer_drain_for_numbered_lines` — feed
  `["## H1", "1 | code", "more text"]`; assert
  `_log_plains` contains `["## H1", "1 | code", "more text"]` in input
  order. (Regression test for the documented contract; would fail if a
  future contributor swapped the order without auditing other buffers.)

---

## STR4-13 [LOW] `_make_rule` width cap duplicates `_resolve_log_width` fallback

### Problem

`response_flow.py:368-378`. `_resolve_log_width` at L355 already applies
`max(log.app.size.width - 6, 20)` as a fallback. `_make_rule` at L374-378
then caps the resulting `w` at the same `app.size.width - 6`. On a freshly
mounted log both paths return the same number; no drift. Latent maintenance
hazard if either `-6` constant is tweaked independently.

### Why it bites

Maintenance only.

### Fix

Documentation. Patch the cap block at L374-378:

```python
try:
    # STR4-13: cap is defensive for the post-layout branch
    # (scrollable_content_region.width). _resolve_log_width's pre-layout
    # fallback already applies the same -6 discount; the two paths are
    # intentionally redundant. Keep the constants in sync.
    app_cap = max(log_widget.app.size.width - 6, 20)
    w = min(w, app_cap)
except Exception:  # il-ex-1-exempt: swallow
    pass  # app size unavailable; skip cap — rule may overflow by ≤6 cells
```

### Tests

- N/A — comment-only fix.

---

## STR4-14 [LOW] `_microcopy_text` separator glyph used identically for data segments + elapsed

### Problem

`streaming_microcopy.py:131-140`. Output `"▸ 5 lines · 1.2kB · 12s"` uses
the same `_SEP` glyph with the same dim style three times. No visual cue
distinguishes data segments from elapsed.

### Why it bites

Style-only. Reader can't tell at a glance which segment is the duration.

### Fix

Style the elapsed segment as italic-dim to subordinate it. Patch L137-140:

```python
elif elapsed_s >= 1.0:
    # STR3-5: pin elapsed-suffix contract for non-AGENT categories.
    # STR4-14: italic-dim style subordinates elapsed visually from data
    # segments that use the same separator glyph.
    t.append(f" {_SEP} ", style=_SEP_STYLE)
    t.append(f"{int(elapsed_s)}s", style="dim italic")
```

Optionally add a module-level `_ELAPSED_STYLE = "dim italic"` if a style
token already exists in the skin layer (verify during impl); the inline
literal is fine if not.

### Tests

- `test_microcopy_elapsed_styled_italic` — call `_microcopy_text` with
  `elapsed_s=5.0`, no stall; assert the last span carries
  `style="dim italic"` (or whatever the final form is). Inspect `Text._spans`.

---

## STR4-15 [LOW] `_apply_inline_math` re-substitution invariant under-asserted

### Problem

`response_flow.py:2008-2020`. Two-stage substitution; the `if "$" not in line:`
re-check (L2019) is correct only because `_SYMBOL_TABLE` values contain no
`$` — an unwritten invariant.

### Why it bites

Latent. A future `_SYMBOL_TABLE` entry containing `$` would re-trigger the
single-`$` pass on pass-1 output.

### Fix

Module-level assertion in `math_renderer.py` (where `_SYMBOL_TABLE` lives):

```python
# STR4-15: _apply_inline_math re-checks `"$" not in line` between the
# double-$ and single-$ passes. That invariant holds only if no symbol
# replacement re-introduces $. Assert at module load.
assert not any("$" in v for v in _SYMBOL_TABLE.values()), (
    "_SYMBOL_TABLE values must not contain '$' — would break "
    "_apply_inline_math two-pass invariant"
)
```

### Tests

- `test_symbol_table_no_dollar_values` — import `_SYMBOL_TABLE`; assert all
  values dollar-free. Catches the same invariant at test time.

---

## STR4-16 [LOW] `extract_sidecar` swallows all exceptions silently

### Problem

`body_renderers/streaming.py:572-586`. Bare `except Exception: pass` with an
`il-ex-1-exempt: noqa: bare-except` tag. When `tool_call.result_paths` is a
tuple (not list), the `[:]` assignment raises and the failure is invisible
— Enter-to-open silently does nothing.

### Why it bites

Silent. User clicks "open" on a search hit and nothing happens; no log
trace.

### Fix

Promote the swallow to a debug log. Patch L585-586:

```python
except Exception:
    # STR4-16: log shape mismatch (e.g. result_paths is a tuple) so the
    # silent Enter-to-open failure mode is diagnosable.
    _log.debug("extract_sidecar: path extraction failed", exc_info=True)
    # il-ex-1-route: best-effort sidecar; failure is non-fatal
```

Add `import logging` + module logger if not present (verify at impl;
`streaming.py` likely already has `_log` since other renderers use it).

### Tests

- `test_extract_sidecar_logs_on_tuple_result_paths` — pass
  `tool_call = SimpleNamespace(result_paths=())` (immutable tuple); call
  `extract_sidecar(tool_call, ["a/b:1:hit"])`. Assert `_log.debug` was
  called with substring `"extract_sidecar"`.

---

## § Invariant gate ILSTREAM-1

### Scope

Asserts every prose-commit site in `response_flow.py` agrees on the
post-commit contract:

- `_last_prose_idx` is armed ONLY for non-blank prose (STR4-1).
- `_dup_body_ring` receives long bodies from EVERY commit path (STR4-2).

Both contracts are now mediated by `_record_committed_prose`. The gate
asserts that every `self._commit_to_log` / `self._commit_to_log_inline` body
invokes `_record_committed_prose` exactly once (or marks itself exempt with
`# il-stream-1-exempt: <reason>`).

### Sketch — AST walk

All modules used (`ast`, `tokenize`, `pathlib`) are Python 3.10+ stdlib; no additional dependencies required for the gate.

The gate is structurally similar to the `ILCFT-1` walker in
`tests/tui/test_invariants.py`:

1. `ast.parse(response_flow.py source)`.
2. Find the class node `ResponseFlowEngine` (the engine that owns the
   commit chokepoints).
3. For each `FunctionDef` whose body contains a direct
   `self._commit_to_log(...)` or `self._commit_to_log_inline(...)` call,
   the function is a **commit-caller**, not a chokepoint owner — skip.
4. For `FunctionDef.name in ("_commit_to_log", "_commit_to_log_inline")`
   (the chokepoint owners themselves), assert their body contains exactly
   one `self._record_committed_prose(...)` call. Walk the FunctionDef
   subtree with `ast.walk`; collect `ast.Call` nodes whose `func` is
   `ast.Attribute(value=ast.Name("self"), attr="_record_committed_prose")`.
   Expect `len(calls) == 1`.
5. Per-line exemption: if the line containing the `_commit_to_log` call
   has a trailing comment `# il-stream-1-exempt: <reason>`, skip the
   assertion. Use `tokenize` to map line numbers to comments, the same
   pattern Spec 19 uses for `il-ex-1` tag enforcement.

### Sketch — direct-call discovery

A defence-in-depth side check: assert that NO function in
`response_flow.py` mutates `self._last_prose_idx` or appends to
`self._dup_body_ring` **outside** of:

- `_record_committed_prose` (canonical)
- `_apply_write_to_log` (STR4-3 ring refresh; tagged
  `# il-stream-1-exempt: STR4-3 ring refresh on rewrite — not a fresh commit`)
- `_guard_cumulative_prefix` L1054/80/106 (pre-existing prose path;
  tagged `# il-stream-1-exempt: SCP-2 prose-path ring entry`)
- `_reset_log_state` (clears, not mutates)
- `__init__` / `_init_fields` (initial values).

The walker collects every `ast.Assign` and `ast.AugAssign` against
`self._last_prose_idx` plus every `self._dup_body_ring.append(...)` and
`self._dup_body_ring.remove(...)` call, and checks each occurrence's
enclosing function name against the allowlist.

### §B — Double-append tolerance

The prose path runs `_write_prose` → `_guard_cumulative_prefix` (appends normalised key to `_dup_body_ring`) → `_commit_to_log` → `_record_committed_prose` (appends again). The deque ring has `maxlen=8`; the second append of the same normalised key occupies one slot and is a de-facto no-op for dedup purposes (the `_norm in self._dup_body_ring` membership test succeeds whether the key appears once or twice). ILSTREAM-1 does NOT prohibit double-appends from the prose path — the exemption tags on `_guard_cumulative_prefix` lines mark this pattern as approved. Adding a membership check before each append is explicitly NOT required; the `O(8)` overhead is negligible and the check adds complexity for no correctness gain.

### Author note

The spec brief originally framed the gate against `inline_prose.py` write
sites. That file's `.write` calls (L250 `out.write(seq)`, L302 graphics
OSC writer) are not prose-commit sites — they are low-level ANSI / Kitty
serialisers. The contract violated by STR4-1..3 lives in `response_flow.py`,
which is where this gate is scoped.

### Sample exemption tags

| Site | Tag |
|---|---|
| `_apply_write_to_log` ring refresh (STR4-3) | `# il-stream-1-exempt: STR4-3 ring refresh on rewrite — not a fresh commit` |
| `_guard_cumulative_prefix` L1054 | `# il-stream-1-exempt: SCP-2 prose-path ring entry (called before _record_committed_prose)` |
| `_guard_cumulative_prefix` L1080 | `# il-stream-1-exempt: SCP-2 prose-path ring entry` |
| `_guard_cumulative_prefix` L1106 | `# il-stream-1-exempt: SCP-2 prose-path ring entry` |

The double-append of the prose path's normalised key into the deque is
documented as harmless (STR4-1 Step 4 and STR4-2 fix comment).

### Gate tests

- `test_record_committed_prose_called_in_both_chokepoints` — AST walk;
  assert `_commit_to_log` body contains exactly one
  `self._record_committed_prose(...)` call AND `_commit_to_log_inline`
  body does too.
- `test_no_unauthorised_last_prose_idx_mutation` — AST walk; collect
  all `Assign(target=self._last_prose_idx)` nodes; assert each enclosing
  `FunctionDef.name` is in the allowlist or the line carries an exempt
  tag.
- `test_no_unauthorised_dup_body_ring_mutation` — same shape for
  `self._dup_body_ring.append(...)` / `.remove(...)`.
- `test_at_least_one_exempt_tag_present` — assert at least one
  `# il-stream-1-exempt:` tag exists in `response_flow.py` (proves the
  exempt path is used; regression-resistance against silent tag removal).

---

## § Convergence criteria

- All STR4-1..16 fixes landed (production code in `response_flow.py`,
  `body_renderers/{streaming,fallback,code}.py`, `streaming_microcopy.py`,
  `partial_json.py`, `math_renderer.py`).
- `tests/tui/test_streaming_iv.py` green (≈32 new tests).
- ILSTREAM-1 gate green; at least one `# il-stream-1-exempt:` tag present
  in `response_flow.py` (the `_apply_write_to_log` ring-refresh site or
  the three `_guard_cumulative_prefix` sites — implementation may pick
  the canonical exempt set).
- Manual smoke: a footnote-heavy turn (≥3 footnote bodies, ≥40 chars
  each) followed by an emoji-bearing prose line in the next turn shows
  the prose line rendered intact (no `_apply_write_to_log` overwrite of
  the separator). Verify by visual inspection of a recorded session
  trace or by running an end-to-end test that drives the live engine.
  (Manual only — not counted in test plan totals.)

---

## § Test plan summary

- **New tests:** ~32 in `tests/tui/test_streaming_iv.py`, split:
  - STR4-1: 4 tests
  - STR4-2: 3 tests
  - STR4-3: 4 tests
  - STR4-4: 3 tests
  - STR4-5: 2 tests
  - STR4-6: 3 tests
  - STR4-7: 3 tests
  - STR4-8: 2 tests
  - STR4-9: 2 tests
  - STR4-10: 0 (perf-only, documented)
  - STR4-11: 2 tests
  - STR4-12: 1 test
  - STR4-13: 0 (comment-only)
  - STR4-14: 1 test
  - STR4-15: 1 test
  - STR4-16: 1 test
- **ILSTREAM-1 gate:** 4 tests in `tests/tui/test_invariants.py` under
  a new `TestILSTREAM1` class.
- **Total:** ~32 streaming-iv tests + 4 invariant tests = ~36 total.
- **Runtime estimate:** ~3-4 s on a workstation (`pytest -x
  tests/tui/test_streaming_iv.py tests/tui/test_invariants.py::TestILSTREAM1`).
  No worker-thread machinery beyond what existing streaming tests already
  exercise.
