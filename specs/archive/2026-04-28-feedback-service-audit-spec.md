# services/feedback — Audit Fix Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** Audit findings on `hermes_cli/tui/services/feedback.py` (FB-H1, FB-H2, FB-M1, FB-M2, FB-M3, FB-M4, FB-L1, FB-L2)
**Test file:** `tests/tui/services/test_feedback_service.py` (extend existing)
**Estimated tests:** 20 new (0 existing tests need updating — see "Test file layout" footer)

---

## Summary

Tighten the FeedbackService contract around three failure modes uncovered by audit:
(1) callers leak when their flash is silently replaced or suppressed, (2) a
single channel can be left painted with a stale flash if `apply()` raises after
preemption, and (3) settled-suppression depends on a private attribute name and
on adapters whose `widget` property happens to be wired. The fixes are
contract-level — every blocked / replaced / unmounted path now fires a
predictable `on_expire` reason, post-preempt apply() failures restore the
channel to rest, and `_settled` access goes through a small typed protocol so
all adapters opt in deliberately. Low-priority items add a new `SUPPRESSED`
expire reason, a `register_channel` double-registration warning, and turn the
hardcoded state-change tone allow-list into a documented module constant.

---

## FB-H1 — Equal-priority replace silently drops `on_expire`

### Problem

`feedback.py:297-299` — when a new flash arrives at the same priority as the
active one, `_stop_flash_internal` is called instead of `_cancel_flash_internal`.
That helper deliberately does not fire the previous flash's `on_expire`. Any
caller that registered a callback to clean up state (revert a chip, drop a
pending action, signal a coroutine) leaks: the previous handle was already
returned `displayed=True`, the only signal that the flash ended is the
callback, and that callback never fires.

```python
# feedback.py:297-299
elif priority == existing.priority:
    # Equal priority replaces (last-write-wins), no on_expire fired
    self._stop_flash_internal(channel, existing)
```

### Fix

Equal-priority replacement is preemption — fire `on_expire(PREEMPTED)` for the
displaced flash. Collapse the `>` and `==` branches: any incoming flash with
priority `>= existing.priority` (and no key match shortcut already handled
above) preempts the active one.

```python
# feedback.py:289-307 — replace the three-branch block with two
if channel in self._active:
    existing = self._active[channel]
    if key is not None and existing.key == key:
        self._cancel_flash_internal(channel, existing, ExpireReason.PREEMPTED)
    elif priority >= existing.priority:
        self._cancel_flash_internal(channel, existing, ExpireReason.PREEMPTED)
    else:
        _log.debug(
            "flash preempted: incoming=%r (p=%s) blocked by current=%r (p=%s)",
            message, priority, existing.message, existing.priority,
        )
        return FlashHandle(displayed=False)
```

`_stop_flash_internal` is no longer called from `flash()`. Keep it as a private
helper only if a future caller needs callback-suppressing replace; otherwise
delete it (sweep at end of spec).

### Required docstring updates

Three docstrings currently say "blocked by a higher-priority active flash" —
update all three to match the new contract ("equal-or-higher priority preempts;
strictly-lower priority is blocked"):

- `FlashHandle.__doc__` at `feedback.py:160-165` — change line 163 to:
  `False means it was blocked by a strictly-higher-priority active flash, or suppressed by a settled-aware widget (see ExpireReason.SUPPRESSED).`
- `FeedbackService.flash` docstring at `feedback.py:262-271` — line 264 to:
  `Returns FlashHandle with .displayed=True if applied, False if blocked or suppressed.`
- `FeedbackService.would_flash` docstring at `feedback.py:385-388` — add a
  one-liner: `Equal-priority returns True (incoming would preempt).`

### Behavior table

Branch precedence in `flash()`: **key match short-circuits before priority compare.**
Read top-to-bottom; first matching row wins:

| Condition (in order)                              | Existing `on_expire` reason | Incoming `displayed` |
|---------------------------------------------------|-----------------------------|----------------------|
| channel not in `_active` (no existing flash)      | n/a                         | True                 |
| key matches existing.key (any priorities)         | PREEMPTED                   | True                 |
| no key match AND incoming priority ≥ existing     | PREEMPTED                   | True                 |
| no key match AND incoming priority < existing     | (existing untouched, no fire) | False              |

### Tests (3)

- `test_equal_priority_replace_fires_preempted` — register callback on first flash, fire second flash same priority, assert callback fired with `PREEMPTED`.
- `test_equal_priority_new_flash_displayed` — second handle returns `displayed=True`; `peek()` shows new message.
- `test_lower_priority_blocked_does_not_fire_existing_callback` — existing callback NOT called when blocked.

---

## FB-H2 — `apply()` failure after preempt leaves stale paint

### Problem

`feedback.py:289-333` — when an incoming flash preempts the existing one, the
existing flash's timer is cancelled but the widget still shows its message.
The new flash then calls `adapter.apply(state)`. If `apply()` raises
`ChannelUnmountedError`, the function returns `FlashHandle(displayed=False)`
with no entry in `_active`. The widget is now painted with the *old* flash,
no expiry timer, no record — a permanent stale visual until something else
flashes that channel.

```python
# feedback.py:325-333
try:
    adapter.apply(state)
except ChannelUnmountedError:
    if on_expire is not None:
        try:
            on_expire(ExpireReason.UNMOUNTED)
        except Exception:
            _log.debug("on_expire callback raised on ChannelUnmountedError", exc_info=True)
    return FlashHandle(displayed=False)
```

### Fix

On `ChannelUnmountedError`, attempt `adapter.restore()` before returning.
`restore()` is documented as a silent no-op on unmounted widgets, so it is
safe to call defensively after `apply()` decided the widget is gone.

```python
# feedback.py — replace the except block
try:
    adapter.apply(state)
except ChannelUnmountedError:
    try:
        adapter.restore()
    except Exception:  # widget already gone (ChannelUnmountedError just fired);
        # restore() failure here is teardown-tier per global rule — debug is correct.
        _log.debug("post-preempt restore failed for %r", channel, exc_info=True)
    if on_expire is not None:
        try:
            on_expire(ExpireReason.UNMOUNTED)
        except Exception:  # user-supplied callback must not crash flash()
            _log.debug("on_expire callback raised on ChannelUnmountedError", exc_info=True)
    return FlashHandle(displayed=False)
```

### Tests (2)

- `test_apply_unmounted_after_preempt_restores_channel` — `FakeAdapter` exposes a counter `fail_after_n_applies = 1`: first `apply()` succeeds, second raises `ChannelUnmountedError`. Flash A succeeds, flash B at equal priority preempts and triggers the failure path. Assert `restore()` was called once after the failure (not after A's natural flow), `displayed=False` for B, A's `on_expire` already fired with `PREEMPTED` from the H1 path.
- `test_apply_unmounted_no_preempt_still_restores` — same `FakeAdapter` but `fail_after_n_applies = 0` so the very first `apply()` raises; no prior flash. `restore()` called once, no crash, `on_expire(UNMOUNTED)` fired.

---

## FB-M1 — Generic `apply()` exceptions escape `flash()`

### Problem

`feedback.py:325` only catches `ChannelUnmountedError`. `ToolHeaderAdapter.apply`
calls `hdr.refresh()`, `CodeFooterAdapter.apply` calls `footer._copy.update(...)`
and `footer.add_class(...)`. Any of these may raise for reasons unrelated to
unmount (e.g. Rich render error, removed CSS class). The exception propagates
up through `flash()` to whatever called it — a worker, a watcher, a key
handler — crashing the caller and leaving the channel painted.

### Fix

Add a second except branch for `Exception`: log with `_log.exception`, call
`adapter.restore()` defensively, fire `on_expire(UNMOUNTED)`, return
`displayed=False`. Keep `ChannelUnmountedError` as a separate (debug-level)
branch so genuine unmount stays quiet.

`adapter.restore()` is idempotent against partial-apply state by construction:
both production adapters reset their flash mutations from a known-good origin
(`ToolHeaderAdapter.restore` clears `_flash_msg`/`_flash_tone`/`_flash_expires`
unconditionally; `CodeFooterAdapter.restore` resets `_copy.update(footer._copy_original)`
and removes the `--flash-copy` class — both safe even if `apply()` only got
partway through). New adapters MUST preserve this invariant.

FB-M1 lands on top of FB-H2 — keep the H2 except block verbatim and append
the Exception branch immediately below it. Final consolidated form:

```python
try:
    adapter.apply(state)
except ChannelUnmountedError:
    # FB-H2 path (verbatim)
    try:
        adapter.restore()
    except Exception:  # widget already gone (ChannelUnmountedError just fired);
        # restore() failure here is teardown-tier per global rule — debug is correct.
        _log.debug("post-preempt restore failed for %r", channel, exc_info=True)
    if on_expire is not None:
        try:
            on_expire(ExpireReason.UNMOUNTED)
        except Exception:  # user-supplied callback must not crash flash()
            _log.debug("on_expire callback raised on ChannelUnmountedError", exc_info=True)
    return FlashHandle(displayed=False)
except Exception:
    # Generic-Exception branch: log full traceback (user-visible "see log for
    # details" is now backed by an actual ERROR-level entry).
    _log.exception("adapter.apply() failed for channel %r", channel)
    try:
        adapter.restore()
    except Exception:  # restore is best-effort after a broken apply()
        _log.debug("restore after apply failure raised for %r", channel, exc_info=True)
    if on_expire is not None:
        try:
            on_expire(ExpireReason.UNMOUNTED)
        except Exception:  # user-supplied callback must not crash flash()
            _log.debug("on_expire callback raised after apply failure", exc_info=True)
    return FlashHandle(displayed=False)
```

### Companion fix — narrow `HintBarAdapter._get_bar`

`feedback.py:521-531` currently re-wraps every `Exception` (NoMatches, render
errors, AttributeError, etc.) as `ChannelUnmountedError`. Without narrowing,
the new generic-`Exception` branch in M1 is unreachable for HintBar — every
HintBar failure routes to the cheap UNMOUNTED debug path, masking real bugs.
Narrow `_get_bar` to only re-wrap `NoMatches` (the documented failure mode of
`query_one` when the widget is absent — the actual unmount signal):

```python
# feedback.py — replace _get_bar's broad except
def _get_bar(self) -> Any:
    from textual.css.query import NoMatches
    from hermes_cli.tui.widgets import HintBar
    try:
        bar = self._app.query_one(HintBar)
    except NoMatches as exc:
        raise ChannelUnmountedError("HintBar not found") from exc
    if not bar.is_mounted:
        raise ChannelUnmountedError("HintBar not mounted")
    return bar
```

After this change, render/AttributeError failures inside `apply()` propagate
into the new generic-Exception branch and are logged at ERROR level with
traceback, as M1 intends.

### Tests (3)

- `test_hint_bar_get_bar_propagates_render_error` — patch `query_one` to raise `RuntimeError`; assert `RuntimeError` propagates (not re-wrapped), so the M1 branch in `flash()` catches it and logs at ERROR level.
- `test_apply_generic_exception_does_not_crash_flash` — adapter raises `RuntimeError` from `apply()`; `flash()` returns `displayed=False`, log captured at ERROR level with traceback, callback fired with `UNMOUNTED`.
- `test_apply_generic_exception_calls_restore` — same adapter; `restore()` invoked once.

---

## FB-M2 — Settled-suppression has no caller signal

### Problem

`feedback.py:277-283` — when a flash is suppressed because the target widget is
in `_settled` state, the function returns `FlashHandle(displayed=False)` and
never fires `on_expire`. Callers cannot distinguish "blocked by priority"
(transient — try later) from "blocked by settled" (this widget is done — give
up). Callers that registered cleanup via `on_expire` leak.

### Fix

Add a new `ExpireReason.SUPPRESSED` value. Fire it on the settled-suppression
path. Document that `SUPPRESSED` means "the flash was never displayed because
the channel is in a state that intentionally blocks motion".

```python
# feedback.py:46-50
class ExpireReason(StrEnum):
    NATURAL = "natural"
    CANCELLED = "cancelled"
    PREEMPTED = "preempted"
    UNMOUNTED = "unmounted"
    SUPPRESSED = "suppressed"
```

```python
# feedback.py — module-level helper (NOT a method on FeedbackService). Placed
# adjacent to other module helpers so FB-M2 can land before FB-M3 without
# referencing an undefined name. FB-M3 rewrites this helper's body in place
# (signature stays the same) to use the SettledAware protocol.
def _widget_is_settled(widget: Any) -> bool:
    return bool(getattr(widget, "_settled", False))


# feedback.py:277-283 — settled branch inside flash().
# This block REPLACES the existing literal at line 281
# (`if _widget is not None and getattr(_widget, "_settled", False):`).
# The literal must be deleted; the helper above is the new sole call site.
if not _settled_tone_exempt:
    _record = self._channels[channel]
    _widget = _record.adapter.widget
    if _widget is not None and _widget_is_settled(_widget):
        _log.debug("flash suppressed: channel=%r settled block", channel)
        if on_expire is not None:
            try:
                on_expire(ExpireReason.SUPPRESSED)
            except Exception:  # user-supplied callback must not crash flash()
                _log.debug("on_expire raised on SUPPRESSED", exc_info=True)
        return FlashHandle(displayed=False)
```

### Tests (2)

- `test_settled_suppression_fires_suppressed_reason` — adapter exposes settled widget, flash returns `displayed=False`, callback fires once with `SUPPRESSED`.
- `test_settled_exempt_tones_unaffected` — `tone="focus"` and `tone="err-enter"` still display on settled widgets; no `SUPPRESSED` fired.

---

## FB-M3 — `_settled` private-attr coupling

### Problem

`feedback.py:281` uses `getattr(_widget, "_settled", False)`. Renaming
`_settled` on any widget silently disables suppression. There is no protocol,
no typing, no test that catches this regression.

### Fix

Define a `SettledAware` protocol with a public `is_settled() -> bool` method.
Rewrite the `_widget_is_settled` helper introduced in FB-M2 to use a
protocol-isinstance check instead of `getattr`. Update every widget currently
relying on the `_settled` attribute path so suppression continues to work after
the protocol gate lands.

**Atomic edit list — all of the following must land in the same PR (the FB-M3
PR; FB-M2 may either be folded into the same PR or land separately first since
its helper is `getattr`-based and behaviour-equivalent to current code):**

1. Add `SettledAware` protocol + rewritten helper in `feedback.py`.
2. Add `is_settled()` to `StreamingToolBlock` (the only production widget that
   currently sets `self._settled`; verified by grep over `hermes_cli/tui/`).
   FB-M4's footer wiring re-uses this same widget via the ancestor walk, so no
   additional widget edits are required.
3. Test fixture sweep: any test (existing or new) that wants suppression
   triggered on a fake widget must give the fake an `is_settled()` method
   instead of (or in addition to) a `_settled` attribute. Verified at
   spec-write time: no existing test in `tests/tui/services/test_feedback_service.py`
   or `tests/tui/test_feedback_contract.py` exercises the `_settled=True`
   branch (grep finds only `widget=None` adapters), so no existing test
   updates are required for production widgets — only new tests in this spec
   need the new method shape.

If a future widget grows a `_settled` flag without also implementing
`is_settled()`, suppression will silently disengage for it. The protocol gate
is the documentation; the test below is the regression net.

```python
# feedback.py — near other protocols
@runtime_checkable
class SettledAware(Protocol):
    def is_settled(self) -> bool: ...


def _widget_is_settled(widget: Any) -> bool:
    if isinstance(widget, SettledAware):
        return widget.is_settled()
    return False
```

```python
# tool_blocks/_streaming.py — StreamingToolBlock
def is_settled(self) -> bool:
    return bool(self._settled)
```

`StreamingToolBlock` conforms to `SettledAware` **structurally** — no explicit
base class is needed because `@runtime_checkable` Protocol matches by method
shape. Do not add `SettledAware` to the base list (it would force a circular
import: `tool_blocks/_streaming.py` → `services/feedback.py`).

### Behavior table

| Adapter `widget` returns | Implements `SettledAware` | `is_settled()` | flash with non-exempt tone |
|--------------------------|---------------------------|----------------|----------------------------|
| None                     | n/a                       | n/a            | applied                    |
| Widget                   | no                        | n/a            | applied                    |
| Widget                   | yes                       | False          | applied                    |
| Widget                   | yes                       | True           | suppressed → `SUPPRESSED`  |

### Tests (3)

- `test_settled_protocol_required_for_suppression` — widget has `_settled=True` but no `is_settled()`; flash IS applied.
- `test_settled_protocol_true_suppresses` — widget implements `is_settled()` returning True; flash suppressed.
- `test_settled_protocol_false_applies` — widget implements `is_settled()` returning False; flash applied.

---

## FB-M4 — `HintBarAdapter` / `CodeFooterAdapter` opt out of settled

### Freeze-compliance note

`services/feedback.py` is an owner path under the v3.6 concept-doc freeze. The
`widget` property docstring change here is a **clarification** of an already-
implicit contract (today, returning `None` already opts out of settled-
suppression — the docstring just spells it out) and the `CodeFooterAdapter`
wiring is a bug-fix of an existing surface, not a new contract. No new clause
or surface is added to `docs/concept.md`.

### Problem

`feedback.py:515,577` — neither adapter overrides the `widget` property, so
`record.adapter.widget` returns `None` (base class default at line 124).
Settled-suppression therefore never engages on those channels, regardless of
whether their underlying widgets implement `SettledAware`. This may be
intentional (HintBar is app-level, CodeBlockFooter has its own lifecycle), but
it is undocumented and easy to miss.

### Fix

Two-part: (1) document the contract on `ChannelAdapter.widget` to spell out
that returning `None` opts the channel out of settled-suppression entirely;
(2) leave `HintBarAdapter` returning `None` (app-level — there is no per-block
settled state) and add a comment explaining why; wire `CodeFooterAdapter.widget`
to return the footer's closest `SettledAware` ancestor (today only
`StreamingToolBlock`, but defined by the protocol — not pinned to that class)
so footers participate in suppression once the parent block is settled.
`CodeBlockFooter` itself does not implement `SettledAware`, so returning the
footer directly would be a no-op against the stated goal. If the footer's
parent is some other `ToolBlock` subclass that does NOT implement
`SettledAware`, `widget` returns `None` (opt-out — same as today).

Resolve the ancestor lazily (the footer's parent chain is only stable after
mount) by walking `self._footer.ancestors_with_self` for the first
`SettledAware`. Cache the result on first hit. Return `None` if no ancestor is
found (treat as opt-out — equivalent to current behaviour).

```python
# feedback.py — ChannelAdapter.widget docstring
@property
def widget(self) -> "Any | None":
    """Return the target widget, or None to opt out of settled-suppression.

    A return value of None means the channel is global / app-level and is
    never blocked by settled state. Per-block adapters should return the
    block widget (or its closest SettledAware ancestor) so suppression can
    take effect once the block is finalised.
    """
    return None
```

```python
# CodeFooterAdapter — add widget property that resolves the SettledAware ancestor.
# Cache invariant: an adapter is constructed per-footer; the footer is owned by
# exactly one StreamingToolBlock for its lifetime. The retry path in
# _streaming.py:805,808 calls _clear_settled() on the same block — it never
# replaces the block — so the cached ancestor reference stays valid.
#
# `None` results are intentionally NOT cached: a pre-mount call returns []
# from ancestors_with_self, and we want the next call (post-mount) to walk
# again and find the ancestor.
#
# Reparenting safety: CodeBlockFooter is never reparented in current code, but
# nothing in the type system enforces single-owner. Add a defensive `clear_cache()`
# method on the adapter and have CodeBlockFooter.on_unmount() call it (best-effort
# via WeakRef from adapter → footer would also work; explicit method keeps the
# contract visible). If a future refactor reparents footers, the cache will be
# refreshed on next widget access.
@property
def widget(self) -> "Any | None":
    cached = getattr(self, "_settled_ancestor", None)
    if cached is not None:
        return cached
    # ancestors_with_self is a Textual DOMNode property; returns [] before mount.
    for node in self._footer.ancestors_with_self:
        if isinstance(node, SettledAware):
            self._settled_ancestor = node
            return node
    return None
```

```python
# HintBarAdapter — keep widget=None, add comment
# HintBar is app-level chrome — no per-block lifecycle; settled-suppression
# does not apply. Override widget to None implicitly via the base class.
```

### Tests (3)

- `test_hint_bar_adapter_widget_is_none` — explicit assertion documenting opt-out.
- `test_code_footer_adapter_resolves_settled_ancestor` — mount a fake footer whose `ancestors_with_self` chain contains a stub `SettledAware` block; `widget` returns the block, second access returns the cached value (same object). Footer with no `SettledAware` ancestor returns `None` and the next call re-walks (None is not cached).
- `test_code_footer_adapter_cache_survives_clear_settled` — set up the cache; toggle `block._settled` directly (the test pokes the private flag because it is testing the adapter's cache + protocol read path, NOT the block's lifecycle timer machinery — `is_settled()` reads `self._settled`, so writing the flag is the supported test seam). Sequence: True → False → True. Assert: (a) `widget` still returns the same cached ancestor reference (block identity unchanged on retry); (b) a non-exempt flash on the footer channel succeeds while `_settled=False`; (c) after toggling back to True, the same flash is suppressed via the cached ancestor (`displayed=False`, `on_expire(SUPPRESSED)`). Regression-protects FB-M4's "footers participate in suppression" goal across the retry cycle.

---

## FB-L1 — `register_channel` silently overwrites

### Problem

`feedback.py:226` — re-registering a name replaces the prior adapter without
warning. Double-registration (e.g. a widget that registers in `on_mount` but
the previous instance never deregistered) is a real bug class, and it is
silent.

### Fix

Log at WARNING level if `name` is already in `self._channels`. Do not raise —
overwrite is sometimes legitimate (test fixtures, hot-reload).

```python
def register_channel(
    self, name: str, adapter: ChannelAdapter, *, lifecycle_aware: bool = False,
) -> None:
    if name in self._channels:
        _previous = type(self._channels[name].adapter).__name__
        _incoming = type(adapter).__name__
        _log.warning(
            "FeedbackService: channel %r re-registered; previous=%s dropped, new=%s",
            name, _previous, _incoming,
        )
        # Cancel any active flash on the OLD adapter before swap so its timer
        # cannot later fire restore() on the NEW adapter. UNMOUNTED matches the
        # caller-visible semantics ("the channel as you knew it is gone") and
        # deliberately skips restore() (per _cancel_flash_internal contract:
        # only CANCELLED restores; UNMOUNTED assumes the widget is gone).
        # Re-entry guard: if an on_expire callback fires during the cancel
        # below and itself calls flash() on this channel, that flash would
        # land in _active against the OLD adapter and its timer would later
        # call restore() on the NEW adapter. Set _registering and have flash()
        # short-circuit with a WARNING when this channel is mid-swap.
        self._registering.add(name)
        try:
            if name in self._active:
                self._cancel_flash_internal(name, self._active[name], ExpireReason.UNMOUNTED)
            self._channels[name] = _ChannelRecord(adapter=adapter, lifecycle_aware=lifecycle_aware)
        finally:
            self._registering.discard(name)
    else:
        self._channels[name] = _ChannelRecord(adapter=adapter, lifecycle_aware=lifecycle_aware)
```

**Required state field + flash() guard:**

```python
# FeedbackService.__init__ — add alongside _channels / _active
self._registering: set[str] = set()
```

```python
# feedback.py — at the top of flash(), immediately after the
# `if channel not in self._channels:` KeyError-or-noop block (current line ~272,
# before the settled-suppression branch), insert:
if channel in self._registering:
    _log.warning(
        "flash() ignored during register_channel re-entry on %r", channel,
    )
    return FlashHandle(displayed=False)
```

### Tests (3)

- `test_register_channel_warns_on_overwrite` — first register silent, second register emits WARNING with channel name + previous/new adapter type names.
- `test_register_channel_reentrant_flash_blocked` — register channel X with adapter A whose `restore()` calls `service.flash(X, "re-entry")` (simulated via `on_expire`); re-register X with adapter B. Assert: A's `on_expire` fired with UNMOUNTED, the re-entrant `flash()` returned `displayed=False` and emitted a WARNING, B is now installed, B's `restore()` was never called.
- `test_register_channel_cancels_active_flash_on_overwrite` — flash on channel X using adapter A (registers `on_expire`), re-register channel X with adapter B; assert A's `on_expire` fired with `UNMOUNTED`, `_active` no longer contains X, and B's `restore()` was not invoked as a side effect of the overwrite (record call count on B; assert 0 before B is itself flashed). The cancellation pop is what guarantees no later timer fire reaches B.

---

## FB-L2 — Hardcoded state-change tone allow-list

### Problem

`feedback.py:277` — `tone in ("focus", "err-enter")` is inline. Any future
state-change tone (e.g. `"adopt"`, `"phase"`) silently inherits suppression,
which is the wrong default for tones that encode state changes rather than
motion.

### Fix

Promote to a module constant with a comment that documents the rule.

```python
# feedback.py — module level
# Tones that encode state changes (not incidental motion). These flash even on
# settled widgets because they signal that something the user cares about just
# changed. Add a tone here only when its semantics match.
_STATE_CHANGE_TONES: frozenset[str] = frozenset({"focus", "err-enter"})
```

```python
# in flash()
_settled_tone_exempt = tone in _STATE_CHANGE_TONES
```

### Tests (1)

- `test_unlisted_tone_is_suppressed_on_settled_widget` — flash with a tone NOT in `_STATE_CHANGE_TONES` (e.g. `tone="adopt"`) on a settled-aware widget where `is_settled()` returns True; assert `displayed=False` and `on_expire(SUPPRESSED)` fires. This proves the constant is consulted (vs. a stale inline literal) and documents the default-suppression contract for new tones.

---

## Implementation order

1. **FB-H1** — equal-priority `on_expire`. Touches the central preemption
   block; subsequent fixes depend on the simplified branch shape.
2. **FB-H2** — apply-after-preempt restore. Builds on the H1 path.
3. **FB-M1** — generic `apply()` except. Same try-block as H2; land together.
4. **FB-M2** — `SUPPRESSED` reason + extract `_widget_is_settled` helper
   (initially still `getattr`-based). Touches settled branch.
5. **FB-M3 + FB-M4 (must land in the same PR)** — `SettledAware` protocol +
   adapter `widget` contract clarification + `CodeFooterAdapter` wiring
   through the `SettledAware` ancestor. Bundling rationale: FB-M3 alone is
   functionally a no-op in production today (no production adapter currently
   exposes a `SettledAware` widget — `ToolHeaderAdapter.widget` returns the
   `ToolHeader` which has no `_settled`; `CodeFooterAdapter.widget` returns
   `None` until FB-M4 lands), and FB-M4 cannot land without M3 because it
   relies on the protocol type. Atomic edits inside this PR:
     a. Add `SettledAware` protocol + rewrite `_widget_is_settled` body.
     b. Add `is_settled()` to `StreamingToolBlock` (sole `_settled` setter,
        verified by grep over `hermes_cli/tui/`).
     c. Wire `CodeFooterAdapter.widget` to the `SettledAware` ancestor walk.
     d. Update `ChannelAdapter.widget` docstring + `HintBarAdapter` comment.
7. **FB-L1** — register warning.
8. **FB-L2** — tone constant.

---

## Test file layout

```python
# tests/tui/services/test_feedback_service.py — extend existing file

class TestEqualPriorityReplace:        # FB-H1, 3 tests
class TestApplyFailureAfterPreempt:    # FB-H2, 2 tests
class TestApplyGenericException:       # FB-M1, 3 tests
class TestSettledSuppressionReason:    # FB-M2, 2 tests
class TestSettledProtocol:             # FB-M3, 3 tests
class TestAdapterWidgetContract:       # FB-M4, 3 tests
class TestRegisterOverwriteWarning:    # FB-L1, 3 tests
class TestStateChangeTonesConstant:    # FB-L2, 1 test

# Total: 20 new tests; 0 existing tests updated.
#
# Audit of existing assertions (verified against test_feedback_service.py and
# test_feedback_contract.py at spec-write time):
# - T2 (line 112): A→B equal-priority NORMAL/NORMAL — pre-spec went through
#   _stop_flash_internal (no restore on A); post-spec goes through
#   _cancel_flash_internal(PREEMPTED) (still no restore on A — only CANCELLED
#   restores). Net restore count unchanged → test still passes.
# - T3 (line 133): A→B NORMAL→ERROR — already exercises PREEMPTED firing on
#   higher-priority preempt; H1 doesn't change this case → unchanged.
# - No existing test sets `widget._settled=True` (verified by grep) so M2/M3
#   suppression-callback semantics are exercised only by new tests.
```

All tests use `FakeScheduler` and small adapter fakes from the existing test
module. **Required test-fixture extension:** `FakeAdapter` (existing helper) needs two
new kwargs to drive deterministic failure sequences across FB-H2 and FB-M1:

- `fail_after_n_applies: int | None = None` — the count of successful `apply()`
  calls before the next call raises. None means never raise.
- `apply_exception: type[BaseException] = ChannelUnmountedError` — the
  exception class to raise when the count is reached. FB-H2 uses the default
  (`ChannelUnmountedError`); FB-M1 sets `apply_exception=RuntimeError` to
  exercise the new generic-Exception branch.
- `settled: bool = False` — when True, `widget` returns a `SettledAware` stub
  whose `is_settled()` returns True; when False, `widget` returns `None`.
  Used by FB-M2 / FB-M3 / FB-M4 tests to drive the suppression branch
  without constructing a real `StreamingToolBlock`. Provide a small
  `_FakeSettledWidget` helper (4-line class with `is_settled()` returning
  the bool) in the test module.

Land both kwargs (and the helper) together in the FB-H2 PR (FB-M1, FB-M2,
FB-M3, FB-M4 all re-use the fixture). No full app run required.
