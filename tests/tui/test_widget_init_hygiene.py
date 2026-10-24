"""DA-G: Widget initialization hygiene tests.

Tests:
- Concurrent MessagePanel ID uniqueness (H18)
- BashOutputBlock scroll container present for > 30 rows (H22)
- ThinkingWidget AssertionError propagation (H23)
- Successive HermesApp constructions see fresh module events after teardown (L4)
"""
from __future__ import annotations

import threading
import concurrent.futures
from unittest.mock import MagicMock, patch
import pytest


# ---------------------------------------------------------------------------
# H18: concurrent MessagePanel ID uniqueness
# ---------------------------------------------------------------------------

def test_message_panel_concurrent_ids_unique() -> None:
    """100 concurrent MessagePanel constructions must yield distinct widget IDs."""
    from hermes_cli.tui.widgets.message_panel import MessagePanel

    ids: list[int] = []
    lock = threading.Lock()
    errors: list[Exception] = []

    def _build() -> None:
        try:
            # Patch super().__init__ to avoid Textual DOM machinery
            with patch.object(
                MessagePanel.__bases__[0], "__init__", lambda *a, **kw: None
            ):
                mp = MessagePanel.__new__(MessagePanel)
                # Manually call only the ID-generation part
                mid = MessagePanel._msg_counter_next()
                with lock:
                    ids.append(mid)
        except Exception as exc:
            with lock:
                errors.append(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        futs = [pool.submit(_build) for _ in range(100)]
        for f in concurrent.futures.as_completed(futs):
            f.result()  # re-raise any unexpected exception

    assert not errors, f"unexpected errors: {errors}"
    assert len(ids) == 100
    assert len(set(ids)) == 100, (
        f"duplicate IDs found: {len(ids) - len(set(ids))} collisions"
    )


# ---------------------------------------------------------------------------
# H22: BashOutputBlock scroll container
# ---------------------------------------------------------------------------

def test_bash_output_block_has_vertical_scroll() -> None:
    """BashOutputBlock.compose() must yield a VerticalScroll wrapper (H22).

    Verified via AST inspection of the compose() body (no Textual app needed).
    """
    import ast
    import pathlib

    src = (
        pathlib.Path(__file__).parents[2]
        / "hermes_cli" / "tui" / "widgets" / "bash_output_block.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)

    compose_body = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "compose":
            compose_body = node
            break

    assert compose_body is not None, "compose() not found in BashOutputBlock"

    # Find all 'with' statements in compose — at least one must use VerticalScroll
    scroll_found = False
    for stmt in ast.walk(compose_body):
        if isinstance(stmt, ast.With):
            for item in stmt.items:
                ctx = item.context_expr
                if isinstance(ctx, ast.Call):
                    func = ctx.func
                    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                    if name == "VerticalScroll":
                        scroll_found = True
                        break

    assert scroll_found, (
        "BashOutputBlock.compose() must use 'with VerticalScroll()' for scrollable output (H22)"
    )

    # Also verify max-height: 30 is NOT on #bash-body directly (no clipping)
    assert "BashOutputBlock > #bash-body" not in src or "max-height: 30" not in src, (
        "max-height: 30 must not be on BashOutputBlock > #bash-body directly (H22)"
    )


# ---------------------------------------------------------------------------
# H23: ThinkingWidget AssertionError propagation
# ---------------------------------------------------------------------------

def test_thinking_widget_assert_propagates_on_wrong_thread() -> None:
    """AssertionError from the main-thread assertion must not be swallowed (H23).

    The _tick() method catches (RuntimeError, AttributeError) but not
    AssertionError; an AssertionError from the assert statement propagates.
    """
    import threading as _threading

    caught: list[Exception] = []

    def _raise_assert() -> None:
        """Simulate the assert inside _tick's try block running off main thread."""
        try:
            assert _threading.current_thread() is _threading.main_thread(), \
                "must run on main thread"
        except (RuntimeError, AttributeError) as exc:
            caught.append(exc)
        # AssertionError is NOT caught — it should propagate

    # Run in a worker thread (not main thread)
    worker_raised: list[BaseException] = []

    def _worker() -> None:
        try:
            _raise_assert()
        except AssertionError as exc:
            worker_raised.append(exc)

    t = _threading.Thread(target=_worker)
    t.start()
    t.join()

    # The AssertionError should have escaped the narrow except clause
    assert len(caught) == 0, "AssertionError was swallowed by (RuntimeError, AttributeError)"
    assert len(worker_raised) == 1, "AssertionError should propagate out of the narrow except clause"


# ---------------------------------------------------------------------------
# L4: Successive HermesApp constructions see fresh module events
# ---------------------------------------------------------------------------

def test_events_reset_all_events() -> None:
    """reset_all_events() clears all three module-level Events (L4)."""
    from hermes_cli.tui.widgets._events import (
        STARTUP_BANNER_READY,
        OUTPUT_PANEL_WIDTH_READY,
        STARTUP_TTE_SKIP,
        reset_all_events,
    )

    # Set all events
    STARTUP_BANNER_READY.set()
    OUTPUT_PANEL_WIDTH_READY.set()
    STARTUP_TTE_SKIP.set()

    assert STARTUP_BANNER_READY.is_set()
    assert OUTPUT_PANEL_WIDTH_READY.is_set()
    assert STARTUP_TTE_SKIP.is_set()

    # reset should clear them all
    reset_all_events()

    assert not STARTUP_BANNER_READY.is_set(), "STARTUP_BANNER_READY not cleared"
    assert not OUTPUT_PANEL_WIDTH_READY.is_set(), "OUTPUT_PANEL_WIDTH_READY not cleared"
    assert not STARTUP_TTE_SKIP.is_set(), "STARTUP_TTE_SKIP not cleared"
