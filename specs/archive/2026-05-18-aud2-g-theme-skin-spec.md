# Theme / Skin / OSC — AUD2-TH Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-TH-1..6, L-TH-1..7 (13 issues from `/tmp/audit_theme_skin.md`)
**Test file:** `tests/tui/test_aud2_th_theme_skin.py`
**Estimated tests:** 13

---

## Summary

Closes 13 theme/skin/OSC pipeline issues. No HIGH. Mediums: double
consumer walk in `apply_named_skin`, OSC52 tmux wrap fragility, kitty
probe type-contract drift, watcher-thread leak on dict-load, broad
`_resolve_color` except, DESIGN.md selection→boost fan-out drift.

---

## M-TH-1 — `apply_named_skin` walks consumers twice

### Problem

`services/theme.py:182–186`. `apply_named_skin` calls
`load_skin(name)`, which internally calls `self.apply()` at
`theme_manager.py:766`. `apply()` (lines 781–791 of `theme_manager.py`)
calls `refresh_skin_consumers()`. Then `apply_named_skin` calls
`_refresh_runtime_skin_consumers()` (line 186), which schedules
`_do_refresh_runtime_skin_consumers`, which calls `apply()` again at
`services/theme.py:213`. That second `apply()` triggers a second
consumer walk.

Exact first apply: `theme_manager.py:766`:
```python
if not self.apply():  # il-skin-1-exempt: caller (apply_named_skin/apply_skin) walks consumers after load_skin returns
```

Exact second apply: `services/theme.py:213`:
```python
if not app._theme_manager.apply():  # il-skin-1-exempt: consumers walked above (lines 133-142); this apply refreshes CSS only
```

The il-skin-1 exemption comment at `services/theme.py:213` is stale —
it claims "consumers walked above" but the consumer walk happens inside
`apply()`, not separately above it.

### Fix

1. Remove the `apply()` call and its warning from
   `_do_refresh_runtime_skin_consumers` at `services/theme.py:213–214`.
   That is, remove these two lines:
   ```python
   if not app._theme_manager.apply():  # il-skin-1-exempt: consumers walked above (lines 133-142); this apply refreshes CSS only
       logger.warning("[THEME] apply() failed in _do_refresh_runtime_skin_consumers; CSS not refreshed")
   ```
   The first apply at `theme_manager.py:766` already refreshes CSS and
   walks consumers. The `_do_refresh_runtime_skin_consumers` method only
   needs to refresh runtime widget state (hints, ToolBlocks, etc.).

2. Update the il-skin-1 exempt comment at `theme_manager.py:766` from:
   ```python
   # il-skin-1-exempt: caller (apply_named_skin/apply_skin) walks consumers after load_skin returns
   ```
   to:
   ```python
   # il-skin-1-exempt: single consumer walk here via refresh_skin_consumers() inside apply()
   ```

   L-TH-1 (update il-skin-1 rationale at `theme_manager.py:766`) and
   L-TH-2 (update dead exempt comment at `services/theme.py:213`) are
   both subsumed by this fix: L-TH-1 is step 2 above, and L-TH-2 is
   moot because the line at `services/theme.py:213` is deleted.

### Tests (2)
- `test_m_th_1_single_apply_per_skin_change` — calls `apply_named_skin`
  on a `ThemeService` stub; asserts `theme_manager.apply()` is called
  exactly once (not twice) via a `MagicMock` spy on
  `app._theme_manager.apply`.
- `test_m_th_1_do_refresh_does_not_call_apply` — calls
  `_do_refresh_runtime_skin_consumers` in isolation; asserts
  `app._theme_manager.apply` is never called.

---

## M-TH-2 — OSC52 tmux wrap does not double embedded ESCs

### Problem

`osc52.py:92–93`. `seq` at this point is a `str` (set at line 89:
`seq = f"\033]52;c;{b64}\a"`). The tmux wrap at line 93 is:
```python
seq = f"\033Ptmux;\033{seq}\033\\"
```
This embeds `seq` (which begins with `\033]`) verbatim inside the DCS
passthrough, producing `\033Ptmux;\033\033]52;c;...\a\033\\`. The
tmux passthrough protocol requires any `\x1b` byte inside the payload
to be doubled (`\x1b\x1b`). `osc_progress._tmux_wrap` (at
`osc_progress.py:46`) follows the correct pattern:
```python
inner = seq.replace(b"\x1b", b"\x1b\x1b")
return b"\x1bPtmux;" + inner + b"\x1b\\"
```
Today `b64` is pure ASCII (no `\x1b`), so the only embedded ESC is at
the start of the OSC payload — and the current string concatenation
happens to double it by placing `\033` before `seq`. However, a future
change that adds a sub-sequence inside the OSC payload could silently
corrupt the tmux passthrough. Consistency with `osc_progress._tmux_wrap`
prevents that class of future bug.

Note: `seq` here is `str`, not `bytes`. The fix must use str replacement.

### Fix

Replace lines 91–93 of `osc52.py`:
```python
# Before:
    # tmux requires DCS passthrough so the sequence reaches the outer terminal.
    if os.environ.get("TMUX"):
        seq = f"\033Ptmux;\033{seq}\033\\"
```
```python
# After:
    # tmux requires DCS passthrough so the sequence reaches the outer terminal.
    # Double embedded ESC bytes per tmux passthrough spec (matching osc_progress._tmux_wrap).
    if os.environ.get("TMUX"):
        inner = seq.replace("\x1b", "\x1b\x1b")
        seq = f"\x1bPtmux;{inner}\x1b\\"
```

### Tests (1)
- `test_m_th_2_inner_esc_is_doubled` — constructs a `seq` string with an
  embedded `\x1b` (e.g. `"\x1b]52;c;ABC\a"`), applies the new tmux wrap
  logic, and asserts the resulting string contains `\x1b\x1b]52` (the
  embedded ESC was doubled) and starts with `\x1bPtmux;`.

---

## M-TH-3 — `_apc_probe` / `_sixel_probe` pass `str` to `write_osc(bytes)`

### Problem

`kitty_graphics.py:194, 249`. Both call
`_osc_writer.write_osc(_probe_seq, app=app)` where `_probe_seq` is a
`str`. The `write_osc` signature at `_osc_writer.py:14` declares `seq:
bytes`. While the implementation body handles `str` via `isinstance`
checks (lines 31 and 36 of `_osc_writer.py`), the declared type
contract is violated, which breaks static analysis and confuses callers.

Exact call sites:
- `kitty_graphics.py:192`: `_probe_seq = "\x1b_Gi=31,s=1,v=1,a=q,t=d,f=32;AAAA\x1b\\"` (str)
- `kitty_graphics.py:194`: `_osc_writer.write_osc(_probe_seq, app=app)` — passes str
- `kitty_graphics.py:247`: `_da1_seq = "\x1b[c"` (str)
- `kitty_graphics.py:249`: `_osc_writer.write_osc(_da1_seq, app=app)` — passes str

### Fix

Widen the `write_osc` signature at `_osc_writer.py:14` to accept both:
```python
# Before:
def write_osc(seq: bytes, *, app: object = None) -> None:
```
```python
# After:
def write_osc(seq: bytes | str, *, app: object = None) -> None:
    """Write an OSC sequence, preferring the Textual driver when available.

    Args:
        seq:  The raw OSC byte sequence or str to emit. str values are
              encoded as latin-1 when passed to os.write directly.
        app:  Textual App instance (optional).
    """
```
The implementation body already handles both types (lines 31 and 36);
only the annotation and docstring change.

### Tests (1)
- `test_m_th_3_write_osc_accepts_str` — calls `write_osc` with a `str`
  argument (no `app`) and asserts it does not raise `TypeError`; also
  calls with `bytes` and asserts same. Verifies the str path reaches
  `os.write` by patching `os.write` and asserting it was called.

---

## M-TH-4 — `_swap_source(None)` leaves watcher thread polling forever

### Problem

`theme_manager.py:718`. `load_dict` resets `_source_path=None` via
`self._swap_source(None)` but does not stop a running watcher thread.
If a skin file was previously loaded (which starts the watcher via
`start_hot_reload()`), calling `load_dict()` leaves the watcher thread
alive polling a path it can no longer reach — or worse, polling `None`
and raising unhandled exceptions.

`stop_hot_reload()` exists at `theme_manager.py:813–819`.

### Fix

Add `self.stop_hot_reload()` at `theme_manager.py` inside `load_dict`,
immediately before the `self._swap_source(None)` call at line 718:
```python
# Before (line 718):
        self._swap_source(None)  # dict loads cannot hot-reload
```
```python
# After:
        self.stop_hot_reload()   # dict loads cannot hot-reload; stop watcher if running
        self._swap_source(None)
```

### Tests (1)
- `test_m_th_4_load_dict_stops_watcher` — creates a `ThemeManager`
  with `start_hot_reload()` called; then calls `load_dict({})`; asserts
  `_watcher_stop` is set (i.e., `_watcher_stop.is_set()` is `True`) and
  `_watcher_thread` is `None` after the call.

---

## M-TH-5 — `_resolve_color` over-broad `except Exception`

### Problem

`color_utils.py:133`. The `except Exception:` clause wraps the entire
CSS-vars lookup block. The code is:
```python
        except Exception:  # il-ex-1-exempt: app.get_css_variables() unavailable (e.g. test env) — use default
            resolved_hex = _DRAWBRAILLE_FALLBACK
```
This swallows any exception — including programming errors in
`get_css_variables()`, `_hex_expand()`, etc. The only expected failure
is `AttributeError` (no `app` attribute on the widget during test
startup) or `KeyError` (CSS var not present in the map).

### Fix

Narrow the except at `color_utils.py:133` to `(AttributeError, KeyError)`
and re-raise anything else after logging:
```python
# Before:
        except Exception:  # il-ex-1-exempt: app.get_css_variables() unavailable (e.g. test env) — use default
            resolved_hex = _DRAWBRAILLE_FALLBACK
```
```python
# After:
        except (AttributeError, KeyError):  # il-ex-1-exempt: get_css_variables() unavailable (test env / startup) — use default
            resolved_hex = _DRAWBRAILLE_FALLBACK
        except Exception:
            _log.debug("_resolve_color: unexpected error in css vars lookup", exc_info=True)
            raise
```

### Tests (1)
- `test_m_th_5_narrow_except_and_logs_unexpected` — patches
  `get_css_variables` to raise `RuntimeError`; calls `_resolve_color`;
  asserts `RuntimeError` propagates (not swallowed), and that
  `_log.debug` was called with `exc_info=True`. Also asserts that
  `AttributeError` is swallowed (returns the fallback color instead of
  raising).

---

## M-TH-6 — DESIGN.md `selection` does not reach `$boost`

### Problem

**This issue is a false positive against HEAD.** `skin_engine.py:1447`
already does:
```python
for target in _SEMANTIC_MAP.get(semantic_key, ()):
    css_vars.setdefault(target, v)
```
where `_SEMANTIC_MAP` is imported from `skin_loader._SEMANTIC_MAP`, and
`skin_loader.py:56` has:
```python
"selection":  ("boost",),
```
The `semantic_keys` dict at `skin_engine.py:1430–1435` maps
`"selection" → "selection"` (design key → semantic key), so DESIGN.md
`selection:` correctly fans out to `boost` via `_SEMANTIC_MAP`. No fix
needed. Drop this issue.

### Tests (2)
- `test_m_th_6_design_md_selection_yields_boost_var` — calls
  `skin_engine.load_design_md_payload` (line 1391) with a minimal
  DESIGN.md path that contains `colors.selection: "#aabbcc"` in its
  frontmatter; asserts the returned `SkinPayload.css_vars` dict contains
  `"boost": "#aabbcc"`. This test documents the existing correct
  behaviour as a regression guard.
- `test_m_th_6_yaml_path_unchanged` — imports `skin_loader._SEMANTIC_MAP`
  directly and asserts `_SEMANTIC_MAP["selection"]` is a tuple containing
  `"boost"`.

---

## L-TH-1 and L-TH-2

**L-TH-1** (`theme_manager.py:766`) and **L-TH-2**
(`services/theme.py:213`) are subsumed by **M-TH-1**:
- L-TH-1 (update il-skin-1 rationale at `theme_manager.py:766`) is step
  2 of the M-TH-1 fix.
- L-TH-2 (update dead exempt comment at `services/theme.py:213`) is moot
  because M-TH-1 deletes that line entirely.

No separate implementation or test needed beyond M-TH-1.

---

## L-TH-3..7

- **L-TH-3** `kitty_graphics.py:192` — replace comment `# Query: transmit
  a 1×1 white pixel PNG as a capability probe` with citation of the Kitty
  `a=q` semantics: `# Query (a=q): send 1×1 dummy payload; Kitty responds
  with OK if the graphics protocol is active`.
- **L-TH-4** `ansi.py:18` — the `_ANSI_RE` regex at line 18 does not
  handle tmux DCS passthrough sequences (`\x1bP...\x1b\\`). Add a comment
  documenting this limitation: `# Note: does not strip tmux DCS
  passthrough (\x1bP...\x1b\\); callers must unwrap before stripping`.
- **L-TH-5** `hermes.tcss:425, 671, 787–788, 906, 911, 914` — strip `$`
  from comment-only references. TCSS comments with `$body-indent` or
  `$rev-search-accent` are misleading since `$` is not valid TCSS comment
  syntax. Exact lines:
  - Line 425: `/* TODO(post-A-freeze): replace with $rev-search-accent per A4 tier rule. */`
    → `/* TODO(post-A-freeze): replace with rev-search-accent per A4 tier rule. */`
  - Line 671: `* column ($body-indent = 2) carried by BodyPane's accumulated padding-left.`
    → `* column (body-indent = 2) carried by BodyPane's accumulated padding-left.`
  - Line 787: `* Pairs with LP-COL-2 canonical indent ($body-indent: 2 → 1 in compact).`
    → `* Pairs with LP-COL-2 canonical indent (body-indent: 2 → 1 in compact).`
  - Line 788: `* When changing $body-indent, also update this rule. */`
    → `* When changing body-indent, also update this rule. */`
  - Line 906: `* ToolPanel padding-left (1) + BodyPane padding-left (1) = $body-indent (2).`
    → `* ToolPanel padding-left (1) + BodyPane padding-left (1) = body-indent (2).`
  - Line 911: `padding-left: 1;          /* half of $body-indent; vkey rail is visual-only */`
    → `padding-left: 1;          /* half of body-indent; vkey rail is visual-only */`
  - Line 914: `padding-left: 1;          /* + parent padding-left 1 = $body-indent (2) total */`
    → `padding-left: 1;          /* + parent padding-left 1 = body-indent (2) total */`
- **L-TH-6** `osc8.py:67` — remove "Kitty etc." from VTE_VERSION comment.
  Current: `# VTE-based terminals (GNOME Terminal, Tilix, Kitty etc.)`
  → `# VTE-based terminals (GNOME Terminal, Tilix)`.
  Kitty does not use VTE; it is detected separately at line 71 via
  `KITTY_WINDOW_ID`.
- **L-TH-7** `color_utils.py:28–29` — document expected hex format on
  `contrast_ratio`. Current docstring `"""WCAG relative luminance contrast
  ratio for two #rrggbb hex strings."""` already states the format; extend
  it to document the failure mode:
  ```python
  # Before:
  def contrast_ratio(fg: str, bg: str) -> float:
      """WCAG relative luminance contrast ratio for two #rrggbb hex strings."""
  ```
  ```python
  # After:
  def contrast_ratio(fg: str, bg: str) -> float:
      """WCAG relative luminance contrast ratio for two #rrggbb hex strings.

      Args:
          fg: Foreground color as '#rrggbb'.
          bg: Background color as '#rrggbb'.

      Returns:
          Contrast ratio in the range [1, 21].

      Raises:
          ValueError: If either hex string cannot be parsed by _hex_to_rgb
              (e.g. wrong length or non-hex characters).
      """
  ```

**Tests (5):**
- `test_l_th_3_kitty_probe_comment_cites_aq` — reads `kitty_graphics.py`
  source as text; asserts that the line containing `_probe_seq =` (near
  line 192) is immediately preceded or followed by a comment containing
  `a=q`.
- `test_l_th_4_ansi_re_tmux_note` — reads `ansi.py` source as text;
  asserts that within 5 lines of `_ANSI_RE = re.compile(` there is a
  comment mentioning `DCS` or `tmux`.
- `test_l_th_5_no_dollar_in_tcss_comments` — reads `hermes.tcss` as text
  and scans every comment token (content between `/*` and `*/`); asserts
  no comment body matches `\$[a-z][a-z-]+` (a `$` followed by a
  CSS-var-shaped identifier). This guards against the 7 specific lines
  listed above and prevents future regressions.
- `test_l_th_6_vte_comment_no_kitty` — reads `osc8.py` source as text;
  asserts the line containing `VTE_VERSION` in a comment does not also
  contain the substring `"Kitty"` (case-sensitive).
- `test_l_th_7_contrast_ratio_docstring` — imports `contrast_ratio` from
  `hermes_cli.tui.color_utils`; asserts `contrast_ratio.__doc__` contains
  `#rrggbb` (documents the expected input format).

---

## Implementation order

1. **M-TH-3** — annotation-only change in `_osc_writer.py`; no logic.
2. **M-TH-4** — single-line addition in `theme_manager.py`; independent.
3. **M-TH-5** — narrow except in `color_utils.py`; independent.
4. **M-TH-1 + L-TH-1 + L-TH-2** — paired: delete lines 213–214 in
   `services/theme.py`, update comment at `theme_manager.py:766`.
5. **M-TH-2** — str-based tmux wrap fix in `osc52.py`; independent.
6. **M-TH-6** — no code change (false positive); write regression tests only.
7. **L-TH-3..7** — comment/doc batch; no dependencies.

---

## Test file layout

```python
class TestMTHThemeServiceFlow: ...    # 2  (M-TH-1: single apply + do_refresh no apply)
class TestMTHOSCWrap: ...             # 1  (M-TH-2: inner ESC doubled)
class TestMTHOSCWriterType: ...       # 1  (M-TH-3: str accepted by write_osc)
class TestMTHWatcherLifecycle: ...    # 1  (M-TH-4: load_dict stops watcher)
class TestMTHColorUtils: ...          # 1  (M-TH-5: narrow except + logs unexpected)
class TestMTHSelectionFanOut: ...     # 2  (M-TH-6: selection→boost regression guards)
class TestLTHComments: ...            # 5  (L-TH-3,4,5,6,7 comment checks)
# Total: 13
```
