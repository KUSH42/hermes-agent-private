# Tool Block Convergence Sweep — TB-MED-1 / TB-MED-2 / TB-MED-5

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** TB-MED-1, TB-MED-2, TB-MED-5 (round-2 audit `audit_2026-05-03_tool_blocks_round2.md`)
**Test file:** `tests/tui/test_tb_convergence_sweep.py`
**Estimated tests:** 20

**Convergence note.** Closes 3 of the 5 surviving MED findings. Intended to bring round-3 audit to ≤3 MED / 0 HIGH (best case 2 MED — TB-MED-3 `bind_children` and TB-MED-4 `retry_count` remain) and green-bar convergence DoD criterion 4, starting the 14-day clock.

**Dependency.** This sweep assumes the P0 work from round-1 has landed: `THRESHOLDS` dict in `hermes_cli/tui/tool_panel/layout_resolver.py:34-59` exists with keys `LONG_CALL_THRESHOLD_S`, `LARGE_PAYLOAD_ROWS`, `GROUP_CAP_DEFAULT`, `GROUP_CAP_COMPACT`, `GROUP_CAP_TRACE`. Round-2 audit verified this (TB-H4 closed). No clause edits to `docs/concept.md` v3.6 are required — every fix lands against an existing FROZEN clause. Concept doc is FROZEN through 2026-05-11; this spec touches code only.

---

## Summary

Three independent gaps left by P0:

1. **TB-MED-5** — three bare `except Exception: pass` blocks in `tool_group.py` (lines 404-405, 558-559, 1009-1010) lack the comment / log / re-raise required by project CLAUDE.md exception rules. Trivial 3-line patch; lands first to keep the file uniform before the structural changes below.
2. **TB-MED-1** — concept lines 411-415 specify two static chip promotions (`duration > LONG_CALL_THRESHOLD_S` keeps duration chip through COMPACT; `row_count > LARGE_PAYLOAD_ROWS` keeps linecount chip one tier longer). `THRESHOLDS` keys exist; no consumer reads them. `trim_tail_for_tier` takes `(segments, budget, tier)` only. Extends signature to accept promotion inputs; wires header caller.
3. **TB-MED-2** — concept lines 848-857 specify a per-tier `child_render_cap` on group bodies with an overflow chip. `GROUP_CAP_*` keys exist; no consumer in `tool_group.py`. `ToolGroup` always renders all children. Adds a `tier` reactive on `ToolGroup`, gates `GroupBody` child visibility, mounts a focusable overflow chip on the footer, and wires `Enter` on the chip to lift the group to HERO.

---

## TB-MED-5 — bare swallow comments in `tool_group.py`

### Problem

Per `/home/xush/.claude/CLAUDE.md` and project CLAUDE.md exception-handling rules: every `except` block must re-raise, log with `exc_info=True`, or carry an explicit comment explaining why the swallow is correct. Round-2 audit verifies three sites in `hermes_cli/tui/tool_group.py` still have the bare `except Exception: pass` pattern with no comment:

**Site A — line 404-405** (focus-walk in `collapsed` setter):
```python
        try:
            focused = self.app.focused
            if focused is not None and focused is not self:
                for ancestor in focused.ancestors:
                    if ancestor is self:
                        self.focus()
                        break
        except Exception:
            pass
```

**Site B — line 558-559** (`set_class` on group header during recompute):
```python
        try:
            self._header.set_class(error_count > 0, "--group-has-error")
        except Exception:
            pass
```

**Site C — line 1009-1010** (browse-anchor rebuild after group append):
```python
    try:
        group.app._svc_browse.rebuild_browse_anchors()
    except Exception:
        pass
```

(Note: exactly three uncommented bare swallows exist — `except` at lines 404, 558, and 1009; corresponding `pass` at lines 405, 559, 1010. Line 415 already carries a comment and must not be touched. The AST test uses `end_lineno` which is the `pass` statement's line number.)

### Fix

Append a one-line reason comment to each, matching the surrounding style. No behavioural change, no log added (best-effort sites where partial failure is intended to be silent during teardown / test mounts).

**Site A — line 404:**
```python
        except Exception:
            # focus may be unparented in test mounts; best-effort walk
            pass
```

**Site B — line 558:**
```python
        except Exception:
            # header may be unmounted during teardown; --group-has-error is decorative
            pass
```

**Site C — line 1009:**
```python
    except Exception:
        # _svc_browse may be absent (test mount) or unmounted (teardown);
        # browse-anchor rebuild is best-effort
        pass
```

### Tests (1)

- `test_tool_group_swallow_sites_have_comments` — open `hermes_cli/tui/tool_group.py`, parse with `ast` to locate all `ExceptHandler` nodes whose body is exactly `[Pass()]` and whose type catches `Exception` (broad); record their `end_lineno` values. Then read raw source lines; for each handler, check `source_lines[end_lineno - 1]` (the `pass` line) and `source_lines[end_lineno - 2]` (the preceding line) — at least one must contain a `#` character. Whitelist by **enclosing function name** (not line number) so the whitelist is stable against line-number shifts. Do NOT whitelist `watch_collapsed` as a whole — it contains two `except Exception: pass` handlers (line 404 uncommented before fix, line 415 already commented). Both must pass the check after the fix. Pre-existing commented sites to whitelist by function name (functions that have pre-existing commented swallows that are correct-by-design and should not be re-checked): `_get_header_label`, `_find_diff_target`, `_is_diff_panel`, `_grouping_enabled`. Do NOT include `on_tool_panel_completed` in the whitelist — its outer `except Exception: _log.exception(...)` has body `[Expr(Call(...))]`, not `[Pass()]`, so the AST filter never selects it. Adding it to the whitelist would silently approve any future bare pass added inside that function. Fails if any handler in a non-whitelisted function has no comment.

---

## TB-MED-1 — long-call / large-payload chip promotion

### Problem

Concept `docs/concept.md` lines 411-415 (FROZEN v3.6):
> **Promotion rules (chips that earn an extra tier).** Two static promotions override the baseline ordering:
> - **Long-call promotion.** A call with `duration > LONG_CALL_THRESHOLD` (in `THRESHOLDS`, currently 5s) keeps its duration chip through COMPACT and is dropped only at TRACE — long calls are interesting and the chip is the only signal saying so.
> - **Large-payload promotion.** A body with `row_count > LARGE_PAYLOAD_ROWS` (in `THRESHOLDS`, currently 200) keeps its row-count chip one tier longer than baseline.

`hermes_cli/tui/tool_panel/layout_resolver.py:173-183`:
```python
def trim_tail_for_tier(
    tail_segments: "list[tuple[str, Text]]",
    tail_budget: int,
    tier: DensityTier,
) -> "list[tuple[str, Text]]":
    """Tier-aware wrapper around _trim_tail_segments."""
    if tier == DensityTier.TRACE:
        return list(tail_segments)
    order = _DROP_ORDER_BY_TIER.get(tier, _DROP_ORDER_DEFAULT)
    protect = (tier == DensityTier.HERO)
    return _trim_tail_segments(tail_segments, tail_budget, drop_order=order, protect_hero=protect)
```

No `duration_s` / `row_count` parameters; drop-order arrays are static per-tier; `THRESHOLDS["LONG_CALL_THRESHOLD_S"]` and `THRESHOLDS["LARGE_PAYLOAD_ROWS"]` are unread.

### Fix

#### Resolver-side: extend `trim_tail_for_tier` signature

`hermes_cli/tui/tool_panel/layout_resolver.py`:

```python
def trim_tail_for_tier(
    tail_segments: "list[tuple[str, Text]]",
    tail_budget: int,
    tier: DensityTier,
    *,
    duration_s: float = 0.0,
    row_count: int = 0,
) -> "list[tuple[str, Text]]":
    """Tier-aware wrapper around _trim_tail_segments.

    Promotions (concept lines 411-415):
    - duration_s > THRESHOLDS["LONG_CALL_THRESHOLD_S"]: 'duration' chip is
      promoted — kept through COMPACT, dropped only at TRACE.
    - row_count > THRESHOLDS["LARGE_PAYLOAD_ROWS"]: 'linecount' chip is
      promoted one tier longer than baseline (DEFAULT->COMPACT, COMPACT->dropped
      after 'kind').
    """
    if tier == DensityTier.TRACE:
        # TRACE drops everything regardless of promotion; concept line 413
        # explicitly caps long-call promotion at "dropped only at TRACE".
        return list(tail_segments)

    order = _DROP_ORDER_BY_TIER.get(tier, _DROP_ORDER_DEFAULT)

    # Apply promotions by mutating a copy of the drop order: move promoted
    # chip names later in the list (i.e. closer to "exit" / always-keep).
    long_call = duration_s > THRESHOLDS["LONG_CALL_THRESHOLD_S"]
    large_payload = row_count > THRESHOLDS["LARGE_PAYLOAD_ROWS"]
    if long_call or large_payload:
        order = _promote_drop_order(order, tier,
                                    promote_duration=long_call,
                                    promote_linecount=large_payload)

    protect = (tier == DensityTier.HERO)
    return _trim_tail_segments(tail_segments, tail_budget, drop_order=order, protect_hero=protect)


def _promote_drop_order(
    order: "list[str]",
    tier: DensityTier,
    *,
    promote_duration: bool,
    promote_linecount: bool,
) -> "list[str]":
    """Return a copy of `order` with promoted chip names moved tail-ward.

    The drop-order list is "first dropped first". Moving a name closer to the
    end of the list = drops later = effectively higher priority.

    - 'duration' on COMPACT promotion: removed from current position and
      reinserted just before 'chevron'. At COMPACT, 'hero' sits between 'duration'
      and 'chevron' in the baseline order, so 'hero' drops before 'duration' at
      tight budgets. This is intentional: for long-running calls the duration chip
      is the last-resort signal (concept line 413); the primary summary word
      ('hero') is considered less important than the elapsed time indicator.
      Effect: duration is preserved through COMPACT and only sheds at TRACE.
    - 'linecount' on DEFAULT/COMPACT promotion: removed and reinserted one
      slot tail-ward of its baseline position. At COMPACT, linecount (index 1)
      moves to index 2: flash (index 2 baseline) is now at index 1 and drops
      first, causing linecount to survive one drop cycle longer than baseline.
      Effect: linecount survives one tier longer than baseline.
    """
    out = list(order)
    if promote_duration and "duration" in out:
        out.remove("duration")
        # Insert just before 'chevron' (or 'trace_pending' if 'chevron'
        # absent — defensive). Both COMPACT and DEFAULT contain 'chevron'.
        anchor = "chevron" if "chevron" in out else "trace_pending"
        if anchor in out:
            out.insert(out.index(anchor), "duration")
        else:
            out.append("duration")  # fallback: very-late drop
    if promote_linecount and "linecount" in out:
        idx = out.index("linecount")
        if idx + 1 < len(out):
            out.pop(idx)
            out.insert(idx + 1, "linecount")
    return out
```

The `ToolBlockLayoutResolver.trim_header_tail` method (line 328-334) gains the same kwargs and forwards them:

```python
    def trim_header_tail(
        self,
        segments: "list[tuple[str, Text]]",
        budget: int,
        tier: DensityTier,
        *,
        duration_s: float = 0.0,
        row_count: int = 0,
    ) -> "list[tuple[str, Text]]":
        return trim_tail_for_tier(segments, budget, tier,
                                  duration_s=duration_s, row_count=row_count)
```

#### Caller-side: wire from `_header.py`

`hermes_cli/tui/tool_blocks/_header.py:541-563`. The header has `self._duration` (a *string* like `"3.4s"`) and `self._line_count` (int). We need numeric `duration_s`. Two viable sources:

- **Preferred:** read `self._panel._block` lifecycle timestamps if present. Many call sites already compute duration_ms; expose as `self._duration_seconds` set when `self._duration` string is set.
- **Fallback:** parse `self._duration` string. The format is `"{int}ms"` for <5s and `"{float}s"` for >=5s (per `tool_group.py:218-222` which mirrors header logic). Parsing is brittle.

The clean fix: introduce `self._duration_seconds: float = 0.0` on `ToolBlockHeader.__init__`, set it at every site that sets `self._duration` string. There are exactly **5** assignment sites (verified by grep):

| File | Line (approx) | Source of elapsed | `_duration_seconds` assignment |
|------|---------------|-------------------|-------------------------------|
| `tool_blocks/_streaming.py` | on_mount init | literal `0.0` | `self._header._duration_seconds = 0.0` |
| `tool_blocks/_streaming.py` | complete path 1 | `elapsed_ms` (int, milliseconds) | `self._header._duration_seconds = elapsed_ms / 1000` |
| `tool_blocks/_streaming.py` | complete path 2 (else branch) | N/A — string kwarg `duration` passed by caller; no `elapsed_ms` in scope | `self._header._duration_seconds = 0.0  # no start time recorded` |
| `tool_blocks/_streaming.py` | `_tick_duration` | `elapsed_ms` | `self._header._duration_seconds = elapsed_ms / 1000` |
| `tool_panel/_completion.py` | completion handler | `elapsed` (float, **seconds**) | `header._duration_seconds = elapsed` — no division; also set `header._elapsed_ms = int(elapsed * 1000)` to keep the two fields in sync |

`_header.py:135` (`self._duration: str = ""`) is the declaration only; it initialises to `""` and is never assigned from outside. The `_duration_seconds` companion field is declared on the same line or immediately below the `_duration` declaration in `__init__`.

Implementer: run `grep -rn 'self\._header\._duration\s*=\|header\._duration\s*=' hermes_cli/tui/tool_blocks/ hermes_cli/tui/tool_panel/` to locate all 5 sites before editing.

At the trim call site (`_header.py:563`):
```python
        else:
            tail_segments = _resolver.trim_header_tail(
                tail_segments,
                tail_budget,
                _tier,
                duration_s=getattr(self, "_duration_seconds", 0.0),
                row_count=getattr(self, "_line_count", 0),
            )
```

`self._line_count` already exists (line 119, 128 of `_header.py`).

### Behavior table

| `tier`   | `duration_s` | `row_count` | Effect |
|----------|--------------|-------------|--------|
| HERO     | any          | any         | Promotion is computed (no HERO early-return; only TRACE gets one), but is effectively a no-op: HERO budgets accommodate all chips so reordering never causes a drop. No visible behaviour change. |
| DEFAULT  | <=5          | <=200       | Baseline drop order; no promotion |
| DEFAULT  | >5           | any         | duration promoted: moved to just before 'chevron' (the anchor in `_promote_drop_order`); survives tighter budgets that would otherwise drop it after chip/linecount; no visible effect when budget keeps all chips. (`_DROP_ORDER_DEFAULT` order: chip, linecount, duration, kind, flash, chevron, diff, hero, trace_pending, exit.) |
| DEFAULT  | any          | >200        | linecount moves one slot tail-ward (drops after duration instead of before) |
| COMPACT  | <=5          | <=200       | Baseline: linecount drops at slot 1, duration drops at slot 5, hero drops at slot 6 |
| COMPACT  | >5           | <=200       | duration moved before chevron — survives COMPACT (only sheds at TRACE) |
| COMPACT  | any          | >200        | linecount moves one slot tail-ward (drops after flash instead of before) |
| COMPACT  | >5           | >200        | both promotions stack |
| TRACE    | any          | any         | All chips dropped (function early-returns); promotion does not bypass |
| ERR phase| any          | any         | trim_tail_for_tier never called (caller bypasses for ER cell — `_header.py:549-561`); promotion irrelevant |

### Tests (5)

- `test_promote_duration_at_compact` — construct segments `[("chip", Text(" b")), ("linecount", Text(" 12L")), ("duration", Text(" 5.2s")), ("hero", Text(" read")), ("chevron", Text(" v"))]` (plain ASCII only — no emoji, no wide chars — so `Text.cell_len == len(plain)` exactly; widths chip=2, linecount=4, duration=5, hero=5, chevron=2; total=18). Set `budget=7` (forces drop of many chips). `_DROP_ORDER_COMPACT` baseline: chip(2)→linecount(4)→flash(skip, not in list)→kind(skip)→diff(skip)→duration(5)→hero(5)→chevron(2). With this 5-segment list and no flash/kind/diff, effective order: chip, linecount, duration, hero, chevron. At budget=7: chip(2)→16>7; linecount(4)→12>7; duration(5)→7≤7; result=[hero(5), chevron(2)]=7. Duration dropped. Promoted (duration_s=10.0): duration moves before chevron (anchor), effective order becomes: chip, linecount, hero, duration, chevron. chip(2)→16>7; linecount(4)→12>7; hero(5)→7≤7; result=[duration(5), chevron(2)]=7. Duration survives. Assert: promoted → `("duration", ...)` in result; unpromoted → absent.
- `test_promote_linecount_at_default` — construct segments `[("chip", Text(" b")), ("linecount", Text(" 12L")), ("duration", Text(" 3.0s")), ("hero", Text(" read"))]` (plain ASCII spaces; exact widths chip=2, linecount=4, duration=5, hero=5; total=16). Set `budget=9` (forces drop of chip(2)+linecount(4)=6 at baseline, leaving duration+hero=10 > 9, so one more drop needed — baseline drops chip then linecount). With `row_count=300` (promote linecount): linecount moves one slot past duration's baseline slot; chip drops first (2W) leaving linecount+duration+hero=14 > 9, then duration drops (5W) → linecount+hero=9 ≤ budget, so linecount survives. With `row_count=50` (no promotion): chip drops (2W) then linecount drops (4W) → duration+hero=10 > 9, then duration drops → hero survives alone. Assert: promoted → result contains `("linecount", ...)` and `("hero", ...)`; unpromoted → `len(result) == 1` and result contains only `("hero", ...)`.
- `test_promote_linecount_at_compact` — segments `[("chip", Text(" b")), ("linecount", Text(" 12L")), ("flash", Text(" d")), ("hero", Text(" read"))]` (plain ASCII; widths chip=2, linecount=4, flash=2, hero=5; total=13). `tier=COMPACT`, `budget=9`. Drop trace — unpromoted (baseline order [chip, linecount, flash, hero]): chip(2)→11>9; linecount(4)→7≤9; result=[flash(2),hero(5)]=7; linecount absent. Promoted (order becomes [chip, flash, linecount, hero]): chip(2)→11>9; flash(2)→9≤9; result=[linecount(4),hero(5)]=9; linecount present. Assert: with `row_count=300`, `("linecount", ...)` in result; with `row_count=50`, `("linecount", ...)` absent.
- `test_promote_caps_at_trace` — pass `segments_with_duration_and_linecount`, `tier=TRACE`, `duration_s=999.0`, `row_count=999`; assert result equals the input segment list unchanged. (`trim_tail_for_tier` at TRACE early-returns `list(tail_segments)` — all segments pass through, promotion logic is never reached; the test verifies the early-return contract, not an empty result.)
- `test_promote_no_op_when_chip_absent` — segments without 'duration' chip + `duration_s=10.0` is a no-op; no exceptions raised. Also verify `trim_tail_for_tier(full_segments, budget=999, tier=HERO, duration_s=10.0, row_count=300)` returns all segments unchanged (promotion is computed but budget accommodates all — no drop occurs).

---

## TB-MED-2 — group `child_render_cap` per tier + overflow chip

### Problem

Concept `docs/concept.md` lines 848-857 (FROZEN v3.6):
> **Group overflow rule.** Large fan-outs need a body cap — a 50-child plan even at TRACE is 50 rows. The group body has a `child_render_cap` per tier:
>
> | Group tier | Max visible children | Overflow chip |
> |------------|----------------------|---------------|
> | HERO       | unbounded            | — |
> | DEFAULT    | 12                   | `…+N more children · N_err errors · N_running running` |
> | COMPACT    | 4                    | same pattern, only ERR + RUNNING children visible above the chip |
> | TRACE      | 0 (children hidden)  | `… N children · N_err errors` |
>
> ERR children are always promoted past the cap (an error is never compacted away — same rule as the cube's ER cell). The overflow chip is focusable; pressing `Enter` expands the group to HERO, lifting the cap.

Note: the concept table's "TRACE: 0" is the cap value for **non-pinned** children. The ERR-promotion rule overrides it: `_apply_child_render_cap_inner` computes `visible_rest` from the non-pinned remainder only, so ERR children are always visible at TRACE regardless of the cap value of 0.

Note on chip text N: concept wording "N children" means **hidden count** (`n_more = total − ERR-pinned`), not total child count. With 50 children and 3 ERR pinned, the chip reads `… 47 children · 3 errors`, not `… 50 children`. This interpretation is embedded in `GroupOverflowChip.render()` and confirmed by the behavior table tests.

`hermes_cli/tui/tool_group.py` has no cap logic. `ToolGroup` renders all children unconditionally; no `tier` state, no overflow chip widget, no `Enter`-to-HERO binding on a chip.

### Fix

Three pieces: (a) tier state on `ToolGroup`, (b) child visibility gate in render, (c) overflow chip widget mounted on the footer.

#### (a) Tier state on `ToolGroup`

Add to the **module-level imports** block in `hermes_cli/tui/tool_group.py` (alongside `from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS, DensityTier` from the `_CAP_FOR_TIER` constant — same import, same line):

```python
from hermes_cli.tui.tool_panel.layout_resolver import THRESHOLDS, DensityTier
```

Then add the reactive as a **class attribute** on `ToolGroup` (`hermes_cli/tui/tool_group.py:338`):

```python
    tier: reactive[DensityTier] = reactive(DensityTier.DEFAULT, layout=True)
```

```python
    # In __init__:
    from hermes_cli.tui.tool_panel.layout_resolver import ToolBlockLayoutResolver
    self._resolver = ToolBlockLayoutResolver()
    self._user_hero: bool = False  # True while user has explicitly lifted group to HERO
```

```python
    def set_group_tier(self, tier: "DensityTier") -> None:
        """Set the group-level tier. Called by OutputPanel pressure sweep and
        chip-Enter. ERR children always bypass cap regardless of this value
        (concept lines 848-857).
        """
        if tier != self.tier:
            self.tier = tier  # reactive triggers watch_tier

    def watch_tier(self, old, new) -> None:
        """Re-render children visibility on tier change."""
        self._apply_child_render_cap()
```

#### Pressure-driven group tier resolution

`ToolGroup` resolves its own tier through the same `ToolBlockLayoutResolver` as blocks, called from `OutputPanel._resolve_pass`. This keeps group tier on the same pressure axis as blocks and avoids a second tier-source rule (concept lines 848-857 treat group tier as an input; the source doesn't matter as long as it's consistent).

`kind=None` is passed to the resolver so HERO is **never** reachable via auto-resolution (`None ∉ _HERO_KINDS`). HERO is only set via chip-Enter (see below).

Add to `ToolGroup`:

```python
    def _resolve_group_tier(
        self,
        *,
        pressure: float,
        viewport_rows: int,
        is_offscreen: bool,
    ) -> None:
        """Resolve and apply the group tier via the pressure resolver.

        Called from OutputPanel._resolve_pass after the block pass. Does nothing
        if _user_hero is True — the user explicitly lifted this group to HERO
        via the overflow chip; keep it there until the user collapses/expands.

        kind=None ensures HERO is ineligible via auto-resolve (concept lines 848-857:
        Enter on overflow chip is the only path to HERO for a group).
        """
        if self._user_hero:
            return
        from hermes_cli.tui.tool_panel.layout_resolver import LayoutInputs
        # ToolCallState is already at module scope (tool_group.py:43); no local import needed.
        # _GROUP_STATE_TO_TOOL_STATE is a module-level constant (defined near _CAP_FOR_TIER)
        phase = _GROUP_STATE_TO_TOOL_STATE.get(self._group_state, ToolCallState.DONE)
        is_error = (self._group_state == ToolGroupState.ERR)

        # RUNNING/PENDING → STREAMING: in _compute_tier, the STREAMING branch sets
        # base=DEFAULT, but pressure_forces_compact runs unconditionally afterward
        # (layout_resolver.py lines 426-428). So at pressure ≥ 0.85, unfocused RUNNING
        # groups are also compacted to COMPACT — same as DONE groups. There is no
        # special immunity for RUNNING groups in the current resolver.

        # body_line_count: child count is a reasonable proxy for group height.
        # threshold=GROUP_CAP_DEFAULT (12) so groups with ≤12 children auto-resolve
        # to DEFAULT without pressure; groups with >12 children auto-resolve to COMPACT.
        # Setting threshold=0 would cause every non-empty group to resolve to COMPACT
        # immediately (body_line_count > 0 always True), which is wrong.
        child_count = (
            len([c for c in self._body.children]) if self._body is not None else 0
        )
        inputs = LayoutInputs(
            phase=phase,
            is_error=is_error,
            has_focus=self.has_focus,
            user_scrolled_up=False,
            user_override=False,
            user_override_tier=None,
            body_line_count=child_count,
            threshold=THRESHOLDS["GROUP_CAP_DEFAULT"],  # 12; groups ≤12 children → DEFAULT
            kind=None,           # HERO ineligible for groups via auto-resolve
            parent_clamp=None,
            width=self.size.width,  # returns 0 before mount (Size(0,0)); hero gate handles 0 gracefully
            user_collapsed=self.collapsed,
            has_footer_content=False,
            is_streaming=(phase in (ToolCallState.STARTED, ToolCallState.STREAMING)),
            # Note: is_streaming only affects footer_visible in resolve_full; it does NOT
            # prevent pressure_forces_compact from overriding base. The STREAMING branch in
            # _compute_tier sets base=DEFAULT, but pressure_forces_compact runs afterward
            # and may demote to COMPACT — RUNNING groups are not immune to pressure.
            pressure=pressure,
            viewport_rows=viewport_rows,
            is_offscreen=is_offscreen,
        )
        new_tier = self._resolver.resolve(inputs)
        self.set_group_tier(new_tier)
```

**Both `action_toggle_collapse` and `on_click` must clear `_user_hero`** when the user collapses/expands — otherwise a mouse-click collapse after chip-Enter leaves the HERO lock active. **Do not replace either method** — prepend `self._user_hero = False` as the first statement in each:

```python
    def action_toggle_collapse(self) -> None:
        """Toggle group collapse via keyboard (parity with on_click)."""
        self._user_hero = False          # ADD: clear HERO lock on explicit user action
        self._user_collapsed = not self.collapsed   # existing
        self.collapsed = self._user_collapsed       # existing

    def on_click(self, event: object) -> None:
        if getattr(event, "button", 1) != 1:    # existing — do not move
            return
        if not isinstance(getattr(event, "widget", None), GroupHeader):  # existing — do not move
            return
        self._user_hero = False          # ADD: after both guards — only clears on actual collapse
        self._user_collapsed = not self.collapsed   # existing
        self.collapsed = self._user_collapsed       # existing
        if hasattr(event, "stop"):                  # existing
            event.stop()
```

#### OutputPanel wiring

In `OutputPanel._resolve_pass` (`hermes_cli/tui/widgets/output_panel.py`), after the existing `for block in self._iter_visible_blocks()` loop, add a second pass over ToolGroup instances in the same scroll container:

```python
        from hermes_cli.tui.tool_group import ToolGroup as _TG
        for group in self.query(_TG):
            if not group.display:
                continue
            grp_y = getattr(getattr(group, "region", None), "y", 0)
            grp_h = group.size.height if group.size else 0
            grp_offscreen = (grp_y + grp_h) < scroll_top or grp_y > viewport_bottom
            group._resolve_group_tier(
                pressure=pressure,
                viewport_rows=viewport_rows,
                is_offscreen=grp_offscreen,
            )
```

This runs after block tiers are set; groups therefore see the post-pass-1 pressure (same two-pass structure as blocks — both passes call `_resolve_pass`, so groups get two resolution attempts, consistent with blocks).

`set_group_tier` short-circuits if the tier is unchanged (`if tier != self.tier`), so if both passes resolve to the same tier the `watch_tier` watcher fires exactly once. Two firings only occur on band crossings between passes (the same cadence as block tier changes).

#### (b) Child visibility gate on `ToolGroup` / via `display` attribute

`GroupBody` is a layout container, not a custom-render widget. Use CSS `display: none` on capped children:

```python
    def _apply_child_render_cap(self) -> None:
        """Hide children past the cap; ERR children are always visible.

        Concept lines 848-857: HERO unbounded, DEFAULT=12, COMPACT=4, TRACE=0.
        ERR children bypass cap. At COMPACT, only ERR + RUNNING are visible above
        the chip (i.e. DONE/CANCELLED children hide preferentially).
        """
        try:
            self._apply_child_render_cap_inner()
        except Exception:
            # Cap state going stale on teardown is harmless; next pressure sweep
            # reapplies it. Log at debug — this is expected during widget teardown.
            _log.debug("_apply_child_render_cap skipped", exc_info=True)

    def _apply_child_render_cap_inner(self) -> None:
        # ToolCallState is at module scope (tool_group.py:43); no local import needed.
        from hermes_cli.tui.tool_panel import ToolPanel as _TP
        # NOTE: GroupOverflowChip is also mounted as a body child. The isinstance(_TP)
        # filter intentionally excludes it — the chip is never counted in children,
        # n_hidden, n_err, or n_running.

        if self._body is None:
            return
        cap = _CAP_FOR_TIER.get(self.tier, None)
        children = [c for c in self._body.children if isinstance(c, _TP)]

        # Partition: ERR children always visible; at COMPACT also pin RUNNING.
        def is_err(p: "_TP") -> bool:
            vs = getattr(p, "_view_state", None)
            return vs is not None and vs.state == ToolCallState.ERROR

        def is_running(p: "_TP") -> bool:
            vs = getattr(p, "_view_state", None)
            return vs is not None and vs.state in (
                ToolCallState.STARTED, ToolCallState.STREAMING, ToolCallState.COMPLETING,
            )

        if cap is None:  # HERO
            for c in children:
                c.display = True
            self._set_overflow_chip_visible(False)
            return

        # Build visible set: pinned (ERR + RUNNING-when-COMPACT) first, then
        # the remaining children up to cap, in DOM order.
        pinned_pred = is_err if self.tier != DensityTier.COMPACT else (
            lambda p: is_err(p) or is_running(p)
        )
        pinned = [c for c in children if pinned_pred(c)]
        rest = [c for c in children if not pinned_pred(c)]
        visible_rest = rest[:max(0, cap - len(pinned))] if cap > 0 else []
        visible = set(id(c) for c in pinned) | set(id(c) for c in visible_rest)

        n_hidden = 0
        n_err = sum(1 for c in children if is_err(c))
        n_running = sum(1 for c in children if is_running(c))
        for c in children:
            shown = id(c) in visible
            c.display = shown
            if not shown:
                n_hidden += 1

        self._set_overflow_chip_visible(n_hidden > 0,
                                        n_more=n_hidden,
                                        n_err=n_err,
                                        n_running=n_running,
                                        tier=self.tier)
```

Module-level constant block in `tool_group.py` — **insert after `_recompute_group_state` (~line 300) and before `class ToolGroup` (~line 308)**. `ToolGroupState` must be defined before this block is evaluated. Implementer: before inserting, run `grep -n "^class ToolGroupState" hermes_cli/tui/tool_group.py` to confirm `ToolGroupState` is defined above line 300. It is a module-level enum/class; placing the constant block before `class ToolGroup` satisfies the ordering if (and only if) `ToolGroupState` appears above the insertion point. If `ToolGroupState` is defined inside `ToolGroup`, move the constant block inside `ToolGroup` instead (after `ToolGroupState` is defined there). In the current codebase, `ToolGroupState` is at module scope (~line 244) and the insertion point (~line 300) is safely below it:
```python
# Import already added to the module-level imports block in section (a) — do not add again:

# Module-level constant: avoid per-call dict allocation in _resolve_group_tier.
_GROUP_STATE_TO_TOOL_STATE: "dict[ToolGroupState, ToolCallState]" = {
    ToolGroupState.PENDING:   ToolCallState.STARTED,
    ToolGroupState.RUNNING:   ToolCallState.STREAMING,
    ToolGroupState.DONE:      ToolCallState.DONE,
    ToolGroupState.ERR:       ToolCallState.ERROR,
    ToolGroupState.CANCELLED: ToolCallState.DONE,
}

_CAP_FOR_TIER = {
    DensityTier.HERO:    None,                         # unbounded
    DensityTier.DEFAULT: THRESHOLDS["GROUP_CAP_DEFAULT"],
    DensityTier.COMPACT: THRESHOLDS["GROUP_CAP_COMPACT"],
    DensityTier.TRACE:   THRESHOLDS["GROUP_CAP_TRACE"],
}
```

Call `_apply_child_render_cap` from: (i) `watch_tier`, (ii) tail of `recompute_aggregate` after children change, (iii) `on_tool_panel_completed` after group state recompute. The tier that drives the cap is set by OutputPanel's pressure sweep (via `_resolve_group_tier`) — no explicit `_apply_child_render_cap` call is needed from the OutputPanel path because `watch_tier` fires automatically when `set_group_tier` updates the reactive.

Insertion points:

```python
# (ii) At end of recompute_aggregate, after self._header.update(**kwargs):
        self._last_header_kwargs = dict(kwargs)
        self._header.update(**kwargs)
        self._apply_child_render_cap()   # ← ADD THIS LINE
```

Note: `recompute_aggregate` has an early-return guard at line 491-494 (`if len(children) > 20: return`). For groups with >20 children this call is never reached — cap state is maintained solely via `watch_tier`. This is acceptable: groups that large always change tier under any pressure, so `watch_tier` is the operative path.

```python

# (iii) Inside the outer try of on_tool_panel_completed (line 616), after the set_class block.
# Insert before the outer except Exception: _log.exception(...) at line 646.
            except NoMatches:
                _log.debug("set_class skipped: ToolGroup not fully mounted (state=%s)", self._group_state)
            self._apply_child_render_cap()   # ← ADD THIS LINE (inside outer try, not after it)
        except Exception:
            _log.exception("toolgroup: on_tool_panel_completed failed")  # existing — do not move
```

#### (c) Overflow chip widget

Add `GroupOverflowChip` widget in the same module, focusable, mounted as the last child of `GroupBody` (or as a sibling in `ToolGroup`'s compose). On `Enter`, lift the group to HERO:

```python
class GroupOverflowChip(Widget):
    """Focusable overflow indicator for capped group bodies (concept lines 848-857).

    Wording per tier (concept line 853-855):
      DEFAULT/COMPACT: '…+N more children · N_err errors · N_running running'
      TRACE:           '… N children · N_err errors'

    Enter / Space lifts the parent group to HERO (lifts the cap).
    """
    DEFAULT_CSS = """
    GroupOverflowChip { height: 1; padding-left: 2; }
    GroupOverflowChip:focus { background: $boost; }
    """
    can_focus = True
    BINDINGS = [
        Binding("enter", "lift_to_hero", "Show all", show=False),
        Binding("space", "lift_to_hero", "Show all", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._n_more = 0
        self._n_err = 0
        self._n_running = 0
        self._tier = DensityTier.DEFAULT

    def update(self, *, n_more: int, n_err: int, n_running: int,
               tier: DensityTier) -> None:
        self._n_more = n_more
        self._n_err = n_err
        self._n_running = n_running
        self._tier = tier
        self.refresh()

    def render(self) -> Text:
        from hermes_cli.tui.body_renderers._grammar import GLYPH_META_SEP, glyph as _glyph
        sep = f" {_glyph(GLYPH_META_SEP)} "
        if self._tier == DensityTier.TRACE:
            # N = n_more = hidden count (total − ERR-pinned), NOT total child count.
            # Concept "N children" = "N children you cannot see."
            label = f"… {self._n_more} children"
            if self._n_err:
                label += f"{sep}{self._n_err} errors"
        else:
            label = f"…+{self._n_more} more children"
            if self._n_err:
                label += f"{sep}{self._n_err} errors"
            if self._n_running:
                label += f"{sep}{self._n_running} running"
        return Text(label, style="dim")

    def action_lift_to_hero(self) -> None:
        for a in self.ancestors_with_self:
            if isinstance(a, ToolGroup):
                a._user_hero = True          # lock HERO against next pressure sweep
                a.set_group_tier(DensityTier.HERO)
                if a.is_mounted:
                    try:
                        a.focus()
                    except Exception:
                        # focus() may raise if the widget is detaching mid-teardown;
                        # HERO lock is already set — the focus failure is cosmetic only.
                        _log.debug("action_lift_to_hero: focus() skipped (widget detaching)", exc_info=True)
                return
```

`ToolGroup._set_overflow_chip_visible` mounts the chip lazily on first need:

```python
    _overflow_chip: "GroupOverflowChip | None" = None

    def _set_overflow_chip_visible(self, visible: bool, *,
                                   n_more: int = 0, n_err: int = 0,
                                   n_running: int = 0,
                                   tier: "DensityTier | None" = None) -> None:
        if not visible:
            if self._overflow_chip is not None:
                self._overflow_chip.display = False
            return
        if self._overflow_chip is None:
            self._overflow_chip = GroupOverflowChip()
            chip_mounted = False
            try:
                # is_mounted is necessary but not sufficient — mount() may still raise
                # MountError if the app is exiting (is_attached=False). The except
                # block handles that case.
                if self._body is not None and self._body.is_mounted:
                    self._body.mount(self._overflow_chip)
                    chip_mounted = True
            except Exception:
                _log.debug("overflow chip mount deferred (body not mounted)", exc_info=True)
            if not chip_mounted:
                # Widget was __init__'d but never mounted: no Textual reactive watchers
                # were registered, so dropping the reference is safe. Next call to
                # _set_overflow_chip_visible(visible=True) will retry the mount.
                self._overflow_chip = None
                return
        self._overflow_chip.display = True
        self._overflow_chip.update(n_more=n_more, n_err=n_err,
                                   n_running=n_running,
                                   tier=tier if tier is not None else self.tier)
```

### Behavior table

| Group tier | Total children | ERR children | RUNNING children | Visible | Chip shown | Chip text |
|------------|----------------|--------------|------------------|---------|------------|-----------|
| HERO       | 50             | 2            | 1                | 50      | no         | — |
| DEFAULT    | 8              | 0            | 0                | 8       | no         | — |
| DEFAULT    | 20             | 1            | 2                | 12 (incl. ERR pinned) | yes | `…+8 more children · 1 errors · 2 running` |
| DEFAULT    | 20             | 13           | 0                | 13 (all ERR pinned, exceeds cap) | yes | `…+7 more children · 13 errors` |
| COMPACT    | 10             | 1            | 2                | 4 (ERR + 2 RUNNING + 1 other ²) | yes | `…+6 more children · 1 errors · 2 running` ¹ |
| COMPACT    | 10             | 5            | 0                | 5 (all ERR pinned) | yes | `…+5 more children · 5 errors` |
| TRACE      | 50             | 3            | 1                | 3 (ERR pinned only) | yes | `… 47 children · 3 errors` |
| TRACE      | 50             | 0            | 0                | 0       | yes        | `… 50 children` |
| Enter on chip → tier=HERO | any | any | any | all | no | — |
| pressure=0.9, group DONE, no focus, `_resolve_group_tier` | any | any | any | per COMPACT cap (4) | yes if >4 | COMPACT cap text |
| pressure=0.3, group DONE, `_resolve_group_tier` | any | any | any | per DEFAULT cap (12) | yes if >12 | DEFAULT cap text |
| pressure=0.9, group RUNNING, no focus, `_resolve_group_tier` | any | any | any | per COMPACT cap (4) — `pressure_forces_compact` overrides the STREAMING-branch DEFAULT | yes if >4 | COMPACT cap text |

¹ `n_err` / `n_running` in chip text count **all** children with those states, not just hidden ones.
² The single non-pinned visible child (at COMPACT cap=4 with 3 pinned) is the first in DOM insertion order among non-ERR, non-RUNNING children. Tests must set up children in a defined order for deterministic assertions.

### Tests (8)

- `test_cap_hero_unbounded` — `tier=HERO` with 50 children: all visible, chip hidden.
- `test_cap_default_12` — `tier=DEFAULT` with 20 children, no ERR/RUNNING: 12 visible, chip text `…+8 more children`.
- `test_cap_compact_4` — `tier=COMPACT` with 10 children, 1 ERR, 2 RUNNING: 4 visible (ERR + 2 RUNNING + 1 other), chip text contains `1 errors · 2 running`.
- `test_cap_trace` — single test method with two assertion blocks (parametrize optional). (a) `tier=TRACE`, 50 children, 3 ERR: 3 visible (ERR pinned), chip text `… 47 children · 3 errors` (n_more=47 = hidden count); (b) `tier=TRACE`, 50 DONE children: 0 visible, chip text `… 50 children` (n_more=50).
- `test_err_children_bypass_cap` — `tier=DEFAULT`, 20 children all ERR: all 20 visible (ERR pinned); assert `group._overflow_chip is None or group._overflow_chip.display is False` (because `n_hidden=0` → `_set_overflow_chip_visible(visible=False, ...)`). Do not assert chip text — the chip is not rendered.
- `test_overflow_chip_focusable` — `chip.can_focus is True`; `chip.action_lift_to_hero()` walks ancestors, sets parent group tier to HERO, refocuses group.
- `test_lift_to_hero_shows_all_children` — call `action_lift_to_hero` on chip in 20-child DEFAULT group; afterward all 20 children have `display = True` and chip is hidden.
- `test_overflow_chip_wording_no_running` — at DEFAULT with 0 running, 1 error, 5 hidden: `…+5 more children · 1 errors` (no trailing `· 0 running`).
- `test_group_pressure_resolves_compact` — call `group._resolve_group_tier(pressure=0.9, viewport_rows=40, is_offscreen=False)` on a group with `_user_hero=False`, `_group_state=DONE`, `child_count=5` (< GROUP_CAP_DEFAULT=12 so the body-size path does not trigger COMPACT; COMPACT is reached only via `pressure_forces_compact`); assert `group.tier == DensityTier.COMPACT`.
- `test_group_no_pressure_resolves_default` — `group._group_state=DONE`, `child_count=5` (< GROUP_CAP_DEFAULT=12), `pressure=0.3`; assert `group.tier == DensityTier.DEFAULT`. (5 < threshold=12 → `want_hero=False`, `body_line_count ≤ threshold` → `base=DEFAULT`; `pressure_forces_compact` requires ≥0.85 → not triggered.) Confirms kind=None does not auto-promote to HERO.
- `test_group_hero_locked_against_pressure` — simulate chip-Enter: set `group._user_hero = True`, call `group.set_group_tier(DensityTier.HERO)`; then call `group._resolve_group_tier(pressure=0.9, ...)`. Assert `group.tier == DensityTier.HERO` (lock bypasses resolver). Then call `group.action_toggle_collapse()` and assert `group._user_hero is False` (lock cleared on explicit collapse).
- `test_overflow_chip_deferred_mount_retries` — unit test (no Pilot). Monkey-patch `group._body.mount` to a no-op `lambda *a, **kw: None` (patch is needed only for sub-case (b) where `mount()` is called; apply upfront). (a) Deferred path: set `group._body._is_mounted = False`; call `group._set_overflow_chip_visible(True, n_more=3, n_err=0, n_running=0, tier=DensityTier.DEFAULT)`; assert `group._overflow_chip is None` (`is_mounted=False` guard fires, mount is never called, chip resets to None — patch not exercised). (b) Retry path: set `group._body._is_mounted = True`; call again; `mount()` is now called — the no-op patch prevents `MountError` in non-app context; assert `group._overflow_chip is not None` and `group._overflow_chip.display is True`.
- `test_on_click_clears_user_hero` — set `group._user_hero = True`; simulate `on_click` with `event.button=1` and `event.widget=group._header`; assert `group._user_hero is False`.
- `test_on_click_right_click_does_not_clear_user_hero` — set `group._user_hero = True`; simulate `on_click` with `event.button=2` and `event.widget=group._header`; assert `group._user_hero is True` (right-click returns before the clear).

---

## Implementation order

1. **TB-MED-5** first — three single-line comments, no behaviour change. Makes `tool_group.py` exception-handling uniform before the structural changes below land. Tested via AST scan; cannot regress.
2. **TB-MED-1** second — `trim_tail_for_tier` signature change is additive (new kwargs default to old behaviour); all existing callers continue to work without edits. Caller-side wiring in `_header.py` adds two kwargs to one call site. Low blast radius.
3. **TB-MED-2** last — structurally largest. New widget class, new module-level cap constant, two new methods on `ToolGroup`, render-time CSS toggling. Independent of MED-1 (different file, no shared types). Land last so a partial revert of MED-2 does not block MED-1's convergence credit.

---

## Risks and rollback

- **MED-1 risk:** `_duration_seconds` field needs synchronisation with `_duration` string at every assignment site. If a site is missed, promotion silently no-ops (defaults to 0.0). Mitigation: use the grep from the Caller-side section to locate all 5 sites before editing. The table in the Caller-side section enumerates them explicitly; verify the grep count matches 5 before committing.
- **MED-2 risk:** Setting `child.display = False` on a Textual widget hides it but keeps it in the DOM and reactively bound. Any callers iterating `body.children` and assuming all are visible may need adjustment. Mitigation: existing iteration sites in `tool_group.py` (line 491-493, 631-632) already filter by `isinstance(_TP)`; visibility-aware variants only needed if a future caller cares.
- **MED-2 risk:** `_user_hero` lock persists until `action_toggle_collapse` fires. If the user never collapses, HERO is permanent — which is the correct UX (user explicitly asked to see everything). A future spec could add a "reset on group completion" rule, but that would need concept doc changes (post-freeze). For now the lock survives the group's lifetime.
- **MED-2 risk:** `_apply_child_render_cap` is invoked from three sites. If a fourth site mutates children without invoking it, cap state goes stale until the next `recompute_aggregate`. Mitigation: a single watcher on body children would be cleaner but is out-of-scope; revisit if drift is observed.
- **Rollback:** each finding is independently revertable. MED-1 revert = restore old `trim_tail_for_tier` signature (callers ignore extra kwargs gracefully if signature gets `**_`). MED-2 revert = delete `_apply_child_render_cap`, `GroupOverflowChip`, `_CAP_FOR_TIER`; reactive `tier` becomes harmless dead state. MED-5 revert is one-line per site.

---

## Out of scope

- **TB-MED-3** — `bind_children` rejection rules. Concept lines 839, 841 specify the entry-point and its two rejections, but the entry-point itself does not exist on `PlanSyncBroker`. Adding it is post-freeze concept reconciliation work (membership is currently class-based). Separate spec after 2026-05-11.
- **TB-MED-4** — `retry_count` chip and field. Concept line 622 unimplemented; touches `ToolCallViewState`, `r`-action handler, and `_header.py` chip set. Separate spec.
- **is_running in body_line_count.** `_resolve_group_tier` passes `child_count` as `body_line_count`. This is a proxy, not actual row height. A future refinement could sum child panel heights via `widget.size.height`. The proxy is conservative (child count ≤ actual row height) so pressure thresholds trigger at least as aggressively as they would with true heights — safe to defer.
- **Concept doc edits.** None proposed. Every fix lands against an existing FROZEN clause.

---

## Test file layout

```python
# tests/tui/test_tb_convergence_sweep.py

class TestTBMed5SwallowComments:
    # 1 test (AST scan)
    ...

class TestTBMed1Promotions:
    # 5 tests
    ...

class TestTBMed2GroupCap:
    # 14 tests: 6 cap-math + 2 chip-UX (focusable + hero-lift) + 3 pressure-resolver
    #           + 1 deferred-mount-retry + 2 on_click-hero-clear
    ...

# Total: 20 tests. Targeted; matches owner-path test list rules in CLAUDE.md.
```

Test context guide:
- **Pure unit tests** (no Pilot, no app): all `TestTBMed5`, `TestTBMed1Promotions`, cap-table tests in `TestTBMed2GroupCap` that only set `child.display`, pressure-resolver tests, `test_overflow_chip_deferred_mount_retries`. Widget `display` setters work without an app context in Textual 8.x.
- **Require a real parent chain** (manually constructed via reparenting or SimpleNamespace ancestors): `test_overflow_chip_focusable`, `test_lift_to_hero_shows_all_children`, `test_on_click_clears_user_hero`, `test_on_click_right_click_does_not_clear_user_hero`, `test_group_hero_locked_against_pressure`. These call `action_lift_to_hero` or `on_click` which walks `ancestors_with_self`; the method works with a manually wired `_parent` chain on a stub, no full app needed.
- No full app runs (`app.run_test()` / Pilot) required for any test in this spec.
