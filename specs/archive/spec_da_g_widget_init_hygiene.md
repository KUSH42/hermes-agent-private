# Spec DA-G — Widget initialization hygiene

Status: **IMPLEMENTED**
Owner: widgets layer
Audit issues: H16, H17, H18, H19, H20, H21, H22, H23, M13, L4

## Problem

Multiple widget defects cluster around three patterns:

1. **Pre-`super().__init__` mutation.** `widgets/message_panel.py:289-320`
   instantiates child Textual widgets (`TitledRule`, `CopyableBlock`) before
   `super().__init__`. Violates DOMNode init contract. (`_EchoBullet.__init__`
   is correct — it calls `super().__init__` first.)

2. **Class-attribute defaults for mutable instance state.** `widgets/thinking.py:428-473`
   declares ~40 class-scope attributes including `_timer`, `_substate`,
   `_anim_surface`, `_label_line`, `_effects_lock`, `_short_engine_pool`, and
   many others (color defaults, tuples, etc.). Hot-reload / parallel tests exhibit
   cross-instance state bleed (`feedback_widget_property_leakage.md`).

3. **Local reactives mirroring app reactives.** `PlanPanel._collapsed`
   (`plan_panel.py:563, 678`) mirrors `app.plan_panel_collapsed` via manual sync;
   watcher failure leaves stale local copy.

Plus the discrete defects:

- **H16** `widgets/prose.py:269-275` — `_visual_row_offsets` deferred-write path
  captures `idx` at function entry; replay can write to stale slot.
- **H18** `MessagePanel._msg_counter += 1` unsynchronised; duplicate widget IDs
  under concurrent construction.
- **H20** `widgets/nameplate.py:130-135` — duplicate `__init__` assignment
  (botched merge).
- **H22** `widgets/bash_output_block.py:43-46` — `max-height: 30` causes output
  > 30 rows to be silently clipped.
- **H23** `widgets/thinking.py:999-1006, 1033-1040` — `assert
  threading.current_thread() is main_thread()` at lines 999/1033 is wrapped by
  `except Exception:` at lines 1005-1006/1039-1040, swallowing `AssertionError`.
- **M13** `widgets/output_panel.py:71, 113-115` — `_user_scrolled_up.setter`
  writes `scroll_state` which triggers `watch_scroll_state` which can re-enter.
- **L4** `widgets/_events.py:13-19` — three module-level `threading.Event`
  sentinels inherit state across `HermesApp` constructions in tests.

## Acceptance criteria

1. **`super().__init__` first.** New invariant gate
   `test_invariants.py::test_super_init_first`:
   AST sweep — every `class *Widget(*)` `__init__` body must call `super().__init__`
   before any `self.<name> = …` assignment that constructs a Widget/Reactive.
   Whitelist: assignments of scalar primitive constants.
2. **Class-attribute mutable state ban.** AST sweep flags class-body
   assignments of `list`, `dict`, `set`, or constructed widget instances inside
   `class *Widget(*)`. Migrate to `__init__`.
3. **`_msg_counter` migrates to instance scope** seeded from `id(self)` or
   `itertools.count()` guarded by a lock; widget IDs are unique under concurrent
   construction.
4. **Plan panel reactive sync** uses a watcher only (no manual mirror); reads
   `app.plan_panel_collapsed` directly.
5. **`_visual_row_offsets` deferred-write fix:** `idx` is passed through the
   deferral closure with the row payload — write goes to the slot that was current
   when the call was issued; if `_logical_count` advanced past it, the deferred
   replay reflows instead of writing.
6. **`MessagePanel.__init__` ordering** repaired: `super().__init__` first, then
   children. (`_EchoBullet` already correct; no change needed there.)
7. **`nameplate.py:130-135`** duplicate removed.
8. **`bash_output_block.py`** gets a scroll container; `max-height: 30` removed.
9. **`thinking.py:1005-1006, 1039-1040`** — `except Exception:` changed to
   `except (RuntimeError, AttributeError):` so `AssertionError` propagates.
10. **`output_panel.py` scroll-state setter** uses a re-entrancy guard (boolean
    flag `_updating_scroll_state`; return early if set).
11. **`widgets/_events.py` module-level Events** reset on app teardown via a
    `reset_all_events()` helper called from `HermesApp.on_unmount`.

## Files Changed

**Modified:**
- `hermes_cli/tui/widgets/message_panel.py` — fix `super().__init__` ordering,
  fix `_msg_counter` to instance scope with lock
- `hermes_cli/tui/widgets/thinking.py` — migrate class-scope mutable attrs to
  `__init__`; fix `except Exception:` at lines 1005-1006, 1039-1040
- `hermes_cli/tui/widgets/plan_panel.py` — remove `_collapsed` reactive mirror
- `hermes_cli/tui/widgets/prose.py` — fix deferred-write `idx` closure capture
- `hermes_cli/tui/widgets/nameplate.py` — remove duplicate assignment at 130-135
- `hermes_cli/tui/widgets/bash_output_block.py` — add scroll container, remove
  `max-height: 30`; update `BashOutputBlock > #bash-body` CSS selector to account
  for new VerticalScroll wrapper in DOM hierarchy
- `hermes_cli/tui/widgets/output_panel.py` — add re-entrancy guard to
  `_user_scrolled_up.setter`
- `hermes_cli/tui/widgets/_events.py` — add `reset_all_events()` helper
- `hermes_cli/tui/app.py` — call `widgets._events.reset_all_events()` in
  `on_unmount`
- `tests/tui/test_invariants.py` — add `test_super_init_first` and
  `test_widget_class_attr_mutable_ban` gates

**New:**
- `tests/tui/test_widget_init_hygiene.py` — concurrent ID test, deferred-write
  contention test, bash scroll test, thinking assert propagation test,
  HermesApp successive-construction test

## Implementation Plan

1. **Fix `thinking.py` exception handlers** (H23, lowest risk):
   Lines 1005-1006 and 1039-1040 — change `except Exception:` to
   `except (RuntimeError, AttributeError):`.

2. **Fix `nameplate.py` duplicate** (H20): remove the duplicate assignment at
   line 134.

3. **Fix `bash_output_block.py` clipping** (H22): wrap content in a
   `VerticalScroll` container; remove `max-height: 30` CSS rule.

4. **Fix `output_panel.py` re-entrancy** (M13): add `_updating_scroll_state`
   bool field; guard setter with early return when set.

5. **Add `_events.py` reset helper** (L4): add `reset_all_events()` that calls
   `.clear()` on all three module-level `threading.Event` objects; call from
   `HermesApp.on_unmount`.

6. **Migrate `thinking.py` class attrs to `__init__`** (H17): move all ~40
   class-scope mutable attributes into `__init__` body, preserving current
   default values.

7. **Fix `MessagePanel.__init__` ordering** (H19): move `super().__init__()` call
   before child widget construction (lines 297-318 in message_panel.py).
   `_EchoBullet` already correct; no change needed.

8. **Fix `_msg_counter`** (H18): replace class-level counter with `itertools.count()`
   instance seeded from `id(self) % (2**31)`; guard increment with `threading.Lock`.

9. **Fix `plan_panel.py` mirror** (M, AC#4): delete `_collapsed` reactive;
   replace all reads with direct `self.app.plan_panel_collapsed` access.

10. **Fix `prose.py` deferred-write** (H16): capture `idx` in the closure at call
    time; add guard to reflow if `_logical_count` has advanced past the captured
    slot by the time the write runs.

11. **Add invariant gates** to `test_invariants.py`:
    - `test_super_init_first`: AST sweep over `hermes_cli/tui/widgets/`;
      verify `super().__init__` precedes widget-constructing assignments.
    - `test_widget_class_attr_mutable_ban`: AST sweep for class-body assignments
      of `list`, `dict`, `set`, or constructed Widget calls.

12. **Write `test_widget_init_hygiene.py`**: concurrent MessagePanel IDs,
    deferred-write contention, bash scroll reachability, thinking assertion
    propagation, successive HermesApp constructions.

## Test plan

- `tests/tui/test_invariants.py::test_super_init_first` — gate.
- `tests/tui/test_invariants.py::test_widget_class_attr_mutable_ban` — gate.
- Construct 100 MessagePanels concurrently → all unique IDs.
- Drive `_visual_row_offsets` deferred-write under contention; prefix sum stays
  consistent.
- Bash output with 100 rows → scrollable (scroll container present).
- Assertion in `thinking.py` actually fires (stub off-main-thread call raises
  AssertionError, not silently swallowed).
- Successive `HermesApp` constructions in tests see fresh module events after
  each teardown.
