# TUI Spec 20 — Streaming gaps III

**Date:** 2026-05-14
**Status:** IMPLEMENTED (2026-05-14)
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-14-tui-deep-audit-v3.md` (STR3-1..17)
**Severity:** HIGH (STR3-1..3); MED (STR3-4..11); LOW (STR3-12..17)
**Test file:** `tests/tui/test_streaming_gaps_iii.py`
**Estimated tests:** 25
**Priority:** P1
**Depends on:** Spec 16 (implemented)

---

## Summary

Survivor streaming-pipeline issues after Spec 16. Three correctness regressions land at HIGH: (1) `_dup_body_ring` is double-appended on every primary prose commit because `_guard_cumulative_prefix` and `_commit_to_log` both push (ring effective capacity halved from 8 to 4); (2) `_commit_to_log` unconditionally clears `_last_prose_idx` so the NEP-3 trailing-emoji boundary dedup silently misses any prose-after-rule/math/footnote/code-fence/cite sequence; (3) `InlineImageCache.decrement_refcount(..., 0)` discards a valid cache entry on the first release for any callsite that defaults `widget_id`, firing a TGP delete sequence for an entry no other widget knows is gone.

Adds an `ILRING-2` invariant gate hardening ILRING-1: every ring-append path must be reachable from at most ONE commit chokepoint per prose line, so future drift between `_guard_cumulative_prefix` and `_commit_to_log` cannot re-introduce the STR3-1 double-append.

---

## Goals

1. `_dup_body_ring` receives exactly one append per prose commit (ring capacity restored to 8 effective entries).
2. `_last_prose_idx` is set to the just-committed index after every commit type (not clobbered to None for non-prose commits).
3. `InlineImageCache.decrement_refcount` with an untracked `widget_id` does not destroy a live cache entry.
4. `_classify_cache` evicts least-recently-used entries on overflow (genuine LRU, not FIFO).
5. `_microcopy_text` emits the elapsed suffix for non-AGENT categories when `elapsed_s >= 1.0` and stall is None.
6. All identified LOW/MED code-quality issues are fixed and covered by targeted regression tests.
7. `ILRING-2` AST gate is in place to prevent future double-append drift.

## Non-Goals

- No changes to the public API surface of any renderer or parser.
- No changes to microcopy visual format beyond adding the elapsed suffix to non-AGENT categories.
- No performance profiling or benchmarking beyond the targeted O(1) sort fix in STR3-7.
- No changes to `InlineImageCache.get_strips` return type or cache eviction policy beyond the STR3-3 guard.

## Files Changed

- `hermes_cli/tui/response_flow.py` — STR3-1, STR3-2, STR3-6, STR3-14, STR3-15, STR3-17; ILRING-2 runtime guard
- `hermes_cli/tui/inline_prose.py` — STR3-3, STR3-13
- `hermes_cli/tui/content_classifier.py` — STR3-4
- `hermes_cli/tui/streaming_microcopy.py` — STR3-5
- `hermes_cli/tui/math_renderer.py` — STR3-7, STR3-16
- `hermes_cli/tui/body_renderers/_grammar.py` — STR3-8
- `hermes_cli/tui/body_renderers/streaming.py` — STR3-9, STR3-11
- `hermes_cli/tui/body_renderers/fallback.py` — STR3-10
- `hermes_cli/tui/path_search.py` — STR3-12
- `tests/tui/test_streaming_gaps_iii.py` — new test file (25 tests, including ILRING-2 AST gate)

---

## STR3-1 [HIGH] `_dup_body_ring` double-append on every primary prose commit

### Problem
`response_flow.py:943-944` and `response_flow.py:1044-1045 / 1070-1071 / 1096-1097`.

`_write_prose` (line 1100) calls `_guard_cumulative_prefix(plain)` first. Three of that guard's return branches already append `_normalise_trailing_emoji(plain)` to `_dup_body_ring`:
- baseline arm (line 1044-1045)
- exact-match repeat arm (line 1070-1071)
- non-prefix arm (line 1096-1097)

Control then falls into `_commit_to_log`, which appends the SAME normalised plain again (line 943-944, added by STR2-13 / ILRING-1). Every primary prose commit `≥ _DUP_BODY_MIN_LEN` therefore writes two consecutive identical entries to a `maxlen=8` ring. Effective unique capacity is 4, not 8 — CSDP cross-section dedup loses half its window.

### Fix
Drop the line-943-944 append in `_commit_to_log`. `_guard_cumulative_prefix` is the canonical chokepoint for the prose path; `_commit_to_log_inline` (line 994) keeps its own append because the inline-image path bypasses the guard.

`response_flow.py:940-945` (combined with STR3-2 which also touches this block — both must be applied together):
```python
# STR3-2: mirror _commit_to_log_inline:992 — point at the just-committed line
# rather than clearing to None, which silently disarmed NEP-3 boundary dedup.
self._last_prose_idx = self._logical_index - 1
# STR3-1: removed duplicate _dup_body_ring append. _guard_cumulative_prefix
# is the canonical ring-update chokepoint for the prose path; double-appending
# here halved effective ring capacity from 8 to 4.
self._assert_log_invariant("_commit_to_log")
```

The ILRING-1 AST gate must be updated to allow `_commit_to_log` to omit the append (see ILRING-2 below).

### Tests (2)
- `test_dup_body_ring_no_double_append` — feed three distinct ≥40-char paragraphs through `_write_prose`; assert `len(engine._dup_body_ring) == 3` and the entries match the three inputs (normalised) in order.
- `test_dup_body_ring_inline_path_still_appends` — call `_commit_to_log_inline` directly with a ≥40-char plain; assert exactly one ring entry was added (regression guard for the inline path).

---

## STR3-2 [HIGH] `_commit_to_log` clobbers `_last_prose_idx` for non-prose commits

### Problem
`response_flow.py:940`. `_commit_to_log` unconditionally executes
```python
self._last_prose_idx = None
```
on every successful commit. The inline-comment claims `_write_prose` re-sets it for non-blank prose. But `_commit_to_log` is also the chokepoint for non-prose commits:
- `_render_footnote_section` (lines 1976, 1993)
- `_flush_math_block` (lines 2038, 2050, 2098)
- `_flush_code_fence_buffer` (lines 2195, 2204)
- `_emit_rule` (lines 2253, 2263)
- `_render_cite_dim` (indirect)

After any of these, `_last_prose_idx` is `None` for the next `_write_prose_inline_emojis` boundary-dedup check (around line 1714). The NEP-3 trailing-emoji boundary dedup silently skips even when the just-committed line was eligible — duplicate prose emission after footnote/math/HR/code-fence segments that end on an emoji.

### Fix
Mirror `_commit_to_log_inline` (line 992): set `_last_prose_idx = self._logical_index - 1` inside `_commit_to_log`, then let `_write_prose` overwrite as needed on its own dedup paths. The `None` clear was the bug.

`response_flow.py:936-945`:
```python
self._prose_log.write_with_source(rich_text, plain)
self._log_texts.append(rich_text)
self._log_plains.append(plain)
self._logical_index += 1
# STR3-2: previously set to None unconditionally, which silently disarmed NEP-3
# boundary dedup after every non-prose commit (footnote, math, rule, code-fence,
# cite-dim). Mirror _commit_to_log_inline:992 — point at the just-committed line.
self._last_prose_idx = self._logical_index - 1
self._assert_log_invariant("_commit_to_log")
```

`_write_prose` (line 1124-1125) already re-assigns `_last_prose_idx` after `_commit_to_log` returns; this fix is a no-op for the prose path and a fix for every other path.

### Tests (2)
- `test_last_prose_idx_set_after_rule_commit` — call `_emit_rule()`; assert `engine._last_prose_idx == engine._logical_index - 1` (not None).
- `test_nep3_dedup_fires_across_rule_boundary` — sequence: `_write_prose(non-blank ending in `✨`)` → `_emit_rule()` → `_write_prose(same text stripped of emoji)`. Assert the third write is suppressed by NEP-3 boundary dedup (only two prose entries in `_log_plains`).

---

## STR3-3 [HIGH] `InlineImageCache.decrement_refcount` drops entry on first default-widget-id release

### Problem
`inline_prose.py:145` and `inline_prose.py:186-194`.

`get_strips(span, mode, widget_id=0)` constructs the entry with `widget_ids = set()` when `widget_id` is falsy (line 145: `{widget_id} if widget_id else set()`). The first `decrement_refcount(span, mode, 0)` for that entry runs:
```python
entry.widget_ids.discard(widget_id)     # no-op against empty set
if not entry.widget_ids:                # True (empty)
    self._drop_entry(key)               # fires Kitty TGP delete for image_id
```
The entry is destroyed on the very first release. Any callsite that omits `widget_id` (or passes 0) tears down a valid TGP entry — visible as flickering inline images, repeated re-render on every unmount, possibly orphan Kitty image IDs if the widget remounts.

### Fix
Drop only when the widget_id was actually tracked.

`inline_prose.py:186-194`:
```python
def decrement_refcount(self, span: ImageSpan, mode: _RenderMode, widget_id: int) -> None:
    """Called from InlineProseLog.on_unmount per referenced ImageSpan."""
    key = self._make_key(span, mode)
    if key not in self._entries:
        return
    entry = self._entries[key]
    # STR3-3: untracked widget_id (e.g. 0 from a default-arg callsite) must not
    # destroy a cache entry that other widgets may still reference. Only drop
    # when this widget_id was actually present in the set.
    if widget_id not in entry.widget_ids:
        return
    entry.widget_ids.discard(widget_id)
    if not entry.widget_ids:
        self._drop_entry(key)
```

### Tests (2)
- `test_decrement_refcount_default_widget_id_does_not_drop` — instantiate `InlineImageCache`; call `get_strips(span, mode)` (default `widget_id=0`); call `decrement_refcount(span, mode, 0)`; assert the cache key is still present.
- `test_decrement_refcount_tracked_widget_id_drops` — call `get_strips(span, mode, widget_id=42)`; call `decrement_refcount(span, mode, 42)`; assert the key is gone.

---

## STR3-4 [MED] FIFO eviction described as "oldest" — not LRU on hits

### Problem
`content_classifier.py:46-63`. `_classify_cache` is a plain `dict` evicted via
```python
_classify_cache.pop(next(iter(_classify_cache)))
```
on overflow. There is no `move_to_end` on hit, so eviction is strict FIFO by insertion order. A 17th classification of a hot payload can evict a warm entry while never-touched entries from session start survive. The inline comment "Evict oldest entry when at capacity" is technically correct but misleading next to LRU-shaped infrastructure.

### Fix
Promote to genuine LRU via `OrderedDict.move_to_end` on hit. Two lines:

`content_classifier.py:46-63`:
```python
from collections import OrderedDict
# PRF2-3 / STR3-4: manual LRU with MD5 hash key. Maxsize 16 × 64 KiB ≈ 1 MiB cap.
_classify_cache: OrderedDict[tuple[str, str, str | None], ClassificationResult] = OrderedDict()
_CLASSIFY_CACHE_MAXSIZE = 16


def _cached_classify(output_raw: str, tool_name: str, arg_query: str | None) -> ClassificationResult:
    _hash = hashlib.md5(output_raw.encode(), usedforsecurity=False).hexdigest()
    _key = (_hash, tool_name, arg_query)
    if _key in _classify_cache:
        _classify_cache.move_to_end(_key)  # STR3-4: LRU promotion on hit
        return _classify_cache[_key]
    result = _classify_uncached(output_raw, tool_name, arg_query)
    if len(_classify_cache) >= _CLASSIFY_CACHE_MAXSIZE:
        _classify_cache.popitem(last=False)  # evict least-recently-used
    _classify_cache[_key] = result
    return result
```

### Tests (1)
- `test_classify_cache_lru_on_hit` — insert 16 distinct entries A..P, call `_cached_classify` with A's args again, insert Q; assert A is still present and B was evicted.

---

## STR3-5 [MED] `_microcopy_text` ignores `elapsed_s` for non-AGENT categories

### Problem
`streaming_microcopy.py:123-137`. Signature accepts `elapsed_s` but the function never emits it. Only the AGENT shimmer path (line 78-79) renders an elapsed suffix. SHELL/FILE/SEARCH/WEB/MCP/CODE/UNKNOWN all drop `elapsed_s` on the floor. Either a regression from a prior format that displayed `· 12s` after the last segment, or an undocumented intentional change.

### Fix
Pin the contract by emitting the elapsed segment when `elapsed_s >= 1.0` and `stall is None` (stall already replaces elapsed visually). Match the AGENT path's format.

`streaming_microcopy.py:123-137`:
```python
def _microcopy_text(
    segments: list[tuple[str, str]],
    elapsed_s: float,
    stall: "Text | None",
) -> Text:
    _SEP = _glyph(GLYPH_META_SEP)
    t = Text()
    t.append(_GUTTER, style=_GUTTER_STYLE)
    for i, (frag, style) in enumerate(segments):
        if i > 0:
            t.append(f" {_SEP} ", style=_SEP_STYLE)
        t.append(frag, style=style)
    if stall is not None:
        t.append_text(stall)
    elif elapsed_s >= 1.0:
        # STR3-5: pin elapsed-suffix contract for non-AGENT categories.
        t.append(f" {_SEP} ", style=_SEP_STYLE)
        t.append(f"{int(elapsed_s)}s", style=_ELAPSED_STYLE)
    return t
```

### Tests (2)
- `test_microcopy_emits_elapsed_for_shell` — call `microcopy_line(shell_spec, state(elapsed=5))`; assert rendered plain contains `5s`.
- `test_microcopy_skips_elapsed_when_stalled` — same call with `stall_level=SOFT`; assert plain contains the stall glyph but NOT `5s`.

---

## STR3-6 [MED] `_handle_unknown_state` misleading comment on `_prev_raw` clear

### Problem
`response_flow.py:1473-1481` and `response_flow.py:1636-1637`. The comment on lines 1475-1479 says the clear is "for the next line" — but the caller `process_line` always re-assigns `self._prev_raw = raw` in a try/finally at line 1637, so the clear only affects the CURRENT line's IN_INDENTED_CODE blank-line gate (line 1429), which runs before the finally fires. Behavior is correct today; the comment is fragile against a refactor that moves the gate after the finally write.

### Fix
Update the comment to describe the actual contract and pin it with a regression test.

`response_flow.py:1475-1479`:
```python
# STR3-6: clear _prev_raw so the current-line IN_INDENTED_CODE blank-line gate
# in _dispatch_normal_state (which checks _prev_raw == "" to decide if the
# prior line was blank) sees a clean slate during state recovery. The clear is
# WITHIN-LINE only — process_line's try/finally re-assigns _prev_raw = raw at
# function exit, so the next line still sees its actual predecessor.
self._prev_raw = ""
```

### Tests (1)
- `test_handle_unknown_state_clears_prev_raw_for_current_line_gate` — force `_state = "BOGUS"` with non-empty `_prev_raw`, call `process_line("    indented code")`; assert the IN_INDENTED_CODE branch fired (i.e. an active block was opened) — proves the blank-line gate observed the cleared value.

---

## STR3-7 [MED] `MathRenderer.render_unicode` re-sorts `_SYMBOL_TABLE` per call

### Problem
`math_renderer.py:114-116`:
```python
for key in sorted(_SYMBOL_TABLE, key=len, reverse=True):
    s = s.replace(key, _SYMBOL_TABLE[key])
```
~80 entries sorted on every `render_unicode` call. `_apply_inline_math` (`response_flow.py:1999-2020`) invokes this per math span per line. Math-heavy turns pay O(matches × 80 × log 80) sort cost where it could be O(1).

### Fix
Precompute the sorted key list at module import.

`math_renderer.py:56` (after `_SYMBOL_TABLE` definition):
```python
# STR3-7: precompute longest-first key order once; re-sorting per call is wasted work.
_SYMBOL_KEYS_DESC: tuple[str, ...] = tuple(sorted(_SYMBOL_TABLE, key=len, reverse=True))
```

`math_renderer.py:114-116`:
```python
# 5. Symbol table (longest keys first to avoid partial matches)
for key in _SYMBOL_KEYS_DESC:
    s = s.replace(key, _SYMBOL_TABLE[key])
```

### Tests (1)
- `test_symbol_keys_desc_matches_sorted` — assert `_SYMBOL_KEYS_DESC == tuple(sorted(_SYMBOL_TABLE, key=len, reverse=True))` (regression: future additions to `_SYMBOL_TABLE` must extend the precomputed tuple).

---

## STR3-8 [MED] `SkinColors._hex_re` rejects 3-digit and 8-digit hex

### Problem
`body_renderers/_grammar.py:166`:
```python
_hex_re = __import__("re").compile(r"^#[0-9a-fA-F]{6}$")
```
Strictly six hex digits. `#fff` (CSS shorthand) and `#aabbccdd` (alpha-bearing) silently fall back to defaults with no warning. SKN2-3 fixed the analogous regex elsewhere; this duplicate was missed.

### Fix
Widen the regex and add a debug log when a value is rejected (so silent fallback becomes visible).

`body_renderers/_grammar.py:166-176`:
```python
_hex_re = __import__("re").compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_NON_HEX_KEYS = {"syntax-theme", "syntax-scheme"}

def _get(key: str, fallback: str) -> str:
    v = css_vars.get(key, "").strip()
    if not v:
        return fallback
    if key in _NON_HEX_KEYS or fallback == "ansi_dark":
        return v
    if _hex_re.match(v):
        return v
    # STR3-8: surface silent fallback so skin-author typos are debuggable.
    _log.debug("SkinColors: rejected non-hex value for %s: %r", key, v)
    return fallback
```

### Tests (2)
- `test_skin_colors_accepts_3_digit_hex` — mock `app.get_css_variables` to return `{"primary": "#fff"}`; assert `SkinColors.from_app(app).accent == "#fff"`.
- `test_skin_colors_accepts_8_digit_hex` — mock with `{"primary": "#aabbccdd"}`; assert accent matches input.

---

## STR3-9 [MED] `StreamingSearchRenderer` `2 * _w` truncation threshold inconsistent

### Problem
`body_renderers/streaming.py:531-536`:
```python
if len(raw_t.plain) > 2 * _w:
    raw_t = raw_t.copy()
    raw_t.truncate(_w, overflow="ellipsis")
```
- Lines of length `(_w, 2 * _w]` neither wrap consistently nor truncate.
- `len(raw_t.plain)` counts codepoints, not cells — wide chars trip the threshold sooner than expected.
- The `2 ×` factor is undocumented.

### Fix
Use cell-aware width measurement and simplify the contract to "truncate when the line would exceed two visual rows of wrap" — i.e. the threshold is cells, not codepoints.

`body_renderers/streaming.py:531-536`:
```python
raw_t = Text.from_ansi(raw)
_app_size = getattr(getattr(self, "_app", None), "size", None)
if _app_size is not None:
    _w = _app_size.width
    # STR3-9: cell-aware threshold. Truncate only when the line would scroll past
    # two visual rows of wrap; below that the renderer's wrap handles it.
    if cell_len(raw_t.plain) > 2 * _w:
        raw_t = raw_t.copy()
        raw_t.truncate(_w, overflow="ellipsis")
```
Add the `cell_len` import at the top of `streaming.py` if not already present — import from `rich.cells` (same source used by `response_flow.py`: `from rich.cells import cell_len`).

### Tests (2)
- `test_search_stream_no_truncate_under_2w` — feed `"x" * int(1.5 * width)`; assert the rendered Text plain length equals input length.
- `test_search_stream_truncates_wide_chars` — feed `"漢" * (width + 1)` (cell width = `2 * (width + 1)` > `2 * width`); assert the output ends with the ellipsis glyph and `cell_len(plain) <= width`.

---

## STR3-10 [MED] `_maybe_json_pretty` ignores top-level JSON scalars

### Problem
`body_renderers/fallback.py:29-50, 53-76`. `_maybe_json_pretty` returns `None` for any `obj` that is not `dict` or `list` (line 37-38). Top-level JSON scalars (`"hello"`, `42`) parse via `json.loads` but yield `None` from `_maybe_json_pretty` → `select_body_renderable` returns `fallback_text` by identity. MCP tools that escape-hatch via a JSON-encoded string render literal `\n` instead of unwrapped content.

### Fix
Accept top-level strings by returning a Text containing the unescaped value. Leave numbers/booleans/null to fall through (no useful pretty-print).

`body_renderers/fallback.py:29-50`:
```python
def _maybe_json_pretty(raw: str, colors: "SkinColors") -> "Syntax | Text | None":
    from rich.syntax import Syntax
    from rich.text import Text
    import json
    from hermes_cli.tui.body_renderers._result_filter import filter_result_dict
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, ValueError):  # il-ex-1-exempt: non-JSON input is expected
        return None
    # STR3-10: a top-level JSON-encoded string is a common MCP escape-hatch — unwrap
    # rather than displaying literal `\n` to the user.
    if isinstance(obj, str):
        return Text(obj)
    if not isinstance(obj, (dict, list)):
        return None
    obj = filter_result_dict(obj)
    pretty = json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False)
    ...
```

The return-type annotation widens from `Syntax | None` to `Syntax | Text | None`. `select_body_renderable` already returns the result as `ConsoleRenderable` so no caller signature changes.

### Tests (2)
- `test_maybe_json_pretty_unwraps_top_level_string` — feed `'"line1\\nline2"'`; assert the returned Text plain equals `"line1\nline2"` (real newline).
- `test_maybe_json_pretty_returns_none_for_scalar_number` — feed `'42'`; assert `_maybe_json_pretty` returns `None` (caller falls back to plain text).

---

## STR3-11 [MED] `_render_web_search_results` style string concat is fragile

### Problem
`body_renderers/streaming.py:470`:
```python
t.append(f"  {url}\n", style="cyan link " + url if url.startswith("http") else "cyan")
```
If `url` contains a space, the Rich style parser drops the style entirely (the `link <url>` token boundary breaks). Pre-decoded `%20` URLs render unstyled.

### Fix
Build the style via `rich.style.Style` rather than string concat.

`body_renderers/streaming.py:470`:
```python
if url:
    if url.startswith("http"):
        from rich.style import Style  # noqa: PLC0415
        link_style = Style(color="cyan", link=url)
        t.append(f"  {url}\n", style=link_style)
    else:
        t.append(f"  {url}\n", style="cyan")
```

### Tests (1)
- `test_web_search_url_with_space_renders_styled` — feed `{"url": "https://foo bar.com", "title": "T"}` through `_render_web_search_results`; iterate the resulting Text spans and assert the URL span has a non-default style (cyan color + link payload).

---

## STR3-12 [LOW] `_walk._iwalk` silently swallows OSError

### Problem
`path_search.py:211, 220-221`. Two `except OSError: continue` blocks (tagged `il-ex-1-exempt`) skip the whole directory or the offending entry with no debug log. Silent under-reporting of search hits when the FS is flaky.

### Fix
Add a `_log.debug(..., exc_info=True)` at each catch. Keep the exempt tag.

`path_search.py:205-221`:
```python
                    for entry in it:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                if entry.name not in ignore:
                                    dirs.append(entry.name)
                            else:
                                files.append(entry.name)
                        except OSError:  # il-ex-1-exempt: swallow
                            _log.debug("path_search: entry stat failed in %s", dirpath, exc_info=True)
                            continue
                    ...
            except OSError:  # il-ex-1-exempt: swallow
                _log.debug("path_search: scandir failed for %s", dirpath, exc_info=True)
                continue
```

### Tests (1)
- `test_walk_logs_scandir_failure` — patch `os.scandir` to raise `PermissionError`; call `_iwalk(root)` and consume the iterator; assert a DEBUG record was emitted with the path in the message.

---

## STR3-13 [LOW] `_alt_strips` aliases the same Strip across rows

### Problem
`inline_prose.py:289-291`:
```python
def _alt_strips(self, span: ImageSpan) -> list[Strip]:
    alt = (span.alt_text or "?")[:span.cell_width].ljust(span.cell_width)
    return [Strip([Segment(alt)])] * span.cell_height
```
List multiplication shares the SAME Strip object for every row. Strip is treated as immutable today; latent risk against future API changes.

### Fix
Build via comprehension.

`inline_prose.py:291`:
```python
return [Strip([Segment(alt)]) for _ in range(span.cell_height)]
```

### Tests (1)
- `test_alt_strips_distinct_per_row` — call `_alt_strips` on a span with `cell_height=3`; assert `result[0] is not result[1]` and `result[1] is not result[2]`.

---

## STR3-14 [LOW] `_strip_stray_role_glyph_prefix` invariant comment

### Problem
`response_flow.py:263-276`. The function uses `m.end()` (a codepoint index in `plain`) to slice both `plain[m.end():]` and `rich_text[m.end():]`. Rich Text indexing is codepoint-based, so alignment holds. The invariant is not stated.

### Fix
Add a one-line invariant comment; no logic change.

`response_flow.py:268-276`:
```python
def _strip_stray_role_glyph_prefix(plain: str, rich_text: "Text") -> "tuple[str, Text]":
    """Strip a single leading isolated-emoji-codepoint from section-title prose lines.

    Only strips when the remainder matches _SECTION_TITLE_RE (ALL-CAPS, ≥4 chars).
    Fast path: returns (plain, rich_text) unchanged when no match.

    INVARIANT (STR3-14): m.end() is a codepoint index. plain and rich_text.plain
    must share codepoint indexing — both are Python str / Rich Text, both indexed
    by codepoint, so the offset aligns. Do NOT switch either to byte indexing
    without revisiting this slice.
    """
```

### Tests (1)
- `test_strip_stray_role_glyph_plain_rich_alignment` — feed `"🔥 SECTION TITLE"`; assert the returned `plain` equals `rich_text_result.plain` exactly.

---

## STR3-15 [LOW] `_apply_cont_indent` mixes `len(indent)` with `cell_len`

### Problem
`response_flow.py:507, 520, 545, 558`. `rest_width = max(width - len(indent), 20)` uses codepoints, while `cur_vis = cell_len(indent) + wlen` uses cells. Currently dormant — `_detect_list_cont_indent` always returns ASCII spaces — but inconsistent.

### Fix
Replace `len(indent)` with `cell_len(indent)` in both functions.

`response_flow.py:507`:
```python
rest_width = max(width - cell_len(indent), 20)
```
`response_flow.py:545`:
```python
rest_width = max(width - cell_len(indent), 20)
```

### Tests (1)
- `test_apply_cont_indent_wide_char_budget` — call `_apply_cont_indent(long_line, indent="漢 ", width=40)`; assert the second wrapped line starts with the indent and its `cell_len` ≤ 40 (proves `rest_width` was computed in cells).

---

## STR3-16 [LOW] `_SUP_SINGLE` consumes the backslash in `^\alpha`

### Problem
`math_renderer.py:62, 100-106, 115-119`. `_SUP_SINGLE = re.compile(r"\^(.)")` matches `^\` from `^\alpha`. The single char `\` translates to itself via `_SUPERSCRIPT_MAP`, so the regex consumes the backslash. The surviving `alpha` then gets symbol-table-replaced to `α` (step 5), and step 6 strips remaining backslashes. Net: `^\alpha` renders as `α`, losing the superscript marker.

### Fix
Skip backslash in `_SUP_SINGLE` and `_SUB_SINGLE` so the symbol table gets first crack.

`math_renderer.py:62, 64`:
```python
_SUP_SINGLE = re.compile(r"\^([^\\])")  # STR3-16: don't consume \\ before symbol expansion
_SUB_BRACE  = re.compile(r"_{([^{}]+)}")
_SUB_SINGLE = re.compile(r"_([^\\])")   # STR3-16: same fix on subscript side
```

After this, `^\alpha` → step 3 no-op → step 5 yields `^α` → step 6 leaves `^α`. Acceptable: the user sees the explicit superscript marker before an unmappable symbol, instead of silent loss.

### Tests (1)
- `test_render_unicode_preserves_sup_alpha` — assert `MathRenderer().render_unicode(r"x^\alpha")` contains `α` AND does NOT equal `"xα"` (i.e. the `^` or some marker survives; either `^α` or `xᵅ` is acceptable, plain `xα` is not).

---

## STR3-17 [LOW] `_LITERAL_ANSI_RE` misses `\e` alternation

### Problem
`response_flow.py:237`:
```python
_LITERAL_ANSI_RE = re.compile(r"(?:\\x1b|\\033|\\u001b)\[[0-9;?]*[a-zA-Z]")
```
Bash's `echo -e` convention emits `\e[...]`; pasted shell snippets bypass the bracket-notation replacement.

### Fix
Add `\\e` to the alternation.

`response_flow.py:237`:
```python
_LITERAL_ANSI_RE = re.compile(r"(?:\\x1b|\\033|\\u001b|\\e)\[[0-9;?]*[a-zA-Z]")
```

### Tests (1)
- `test_replace_ansi_literals_handles_backslash_e` — assert `_replace_ansi_literals(r"\e[31mfoo\e[0m")` produces the bracket-notation output (matches the existing `\033` test contract).

---

## ILRING-2 invariant gate

### Motivation
STR3-1 was caused by drift between ILRING-1's mandate ("every commit chokepoint must append to `_dup_body_ring`") and the actual prose-path topology: `_guard_cumulative_prefix` already appends in three of its return branches before falling through to `_commit_to_log`. Mechanically applying ILRING-1 to `_commit_to_log` doubled the append. ILRING-2 tightens the invariant.

### Statement
For every prose line that reaches `_commit_to_log`, `_dup_body_ring` must receive exactly ONE append.

### Enforcement (AST + runtime)
AST-level check: assert that the ONLY `self._dup_body_ring.append(...)` callsites in `response_flow.py` live in (a) `_guard_cumulative_prefix` and (b) `_commit_to_log_inline`. Any other appender is an error.

Runtime-level check: in `_commit_to_log`, after the call returns to `_write_prose` (line 1123), `len(self._dup_body_ring) - prior_len` must be ≤ 1 for non-blank prose. Add a debug-mode assertion gated on `HERMES_DEBUG_RING`:
```python
if os.environ.get("HERMES_DEBUG_RING") == "1":
    delta = len(self._dup_body_ring) - prior_len
    assert delta <= 1, f"ILRING-2: ring grew by {delta} on a single prose commit"
```

### Tests (1)
- `test_ilring_2_ast_gate` — parse `response_flow.py` via `ast`, walk for `Attribute(value=Name('self'), attr='_dup_body_ring')` followed by `.append`, and assert the enclosing function names are exactly `{"_guard_cumulative_prefix", "_commit_to_log_inline"}`. Any other location fails the gate with the function name.

---

## Implementation order

**Phase 1 (HIGH correctness)** — STR3-1, STR3-2, STR3-3. Land STR3-1 together with the ILRING-2 gate so the gate proves the deletion. STR3-2 is a one-line write; STR3-3 is a two-line guard in `inline_prose.py`.

**Phase 2 (MED — `response_flow.py` cluster)** — STR3-6 (comment) and STR3-7 (math-renderer perf) since both edit `response_flow.py` / `math_renderer.py` adjacent to Phase 1.

**Phase 3 (MED — body_renderers cluster)** — STR3-8 (`_grammar.py`), STR3-9 (`streaming.py` search truncate), STR3-10 (`fallback.py` scalar JSON), STR3-11 (`streaming.py` link style). Group because all four live under `body_renderers/`.

**Phase 4 (MED — misc)** — STR3-4 (classifier LRU), STR3-5 (microcopy elapsed).

**Phase 5 (LOW)** — STR3-12 (path_search log), STR3-13 (alt_strips comprehension), STR3-14 (invariant comment), STR3-15 (cell_len indent), STR3-16 (sup backslash), STR3-17 (ANSI `\e`). Order is free.

Test suite target: 25 tests in `tests/tui/test_streaming_gaps_iii.py`, including the ILRING-2 AST gate test (which lives in the same file but exercises module-level parsing).
