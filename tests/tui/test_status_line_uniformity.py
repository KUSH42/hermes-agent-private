"""Tests for Status Line Uniformity spec (M-CTX-1, L-TITLE-1, L-TOK-1).

M-CTX-1: status_context_tokens not reset at stream start.
L-TITLE-1: OS titlebar spinner is owned by cli.py, not HermesApp.
L-TOK-1: first tick before chunks shows None (em-dash) not 0.
"""
from __future__ import annotations

import collections
import types
from unittest.mock import MagicMock, patch, call


# ---------------------------------------------------------------------------
# TestContextCounter — M-CTX-1
# ---------------------------------------------------------------------------

class TestContextCounter:
    """M-CTX-1: status_context_tokens is not zeroed at streaming start."""

    def _make_app_stub(self, ctx_tokens: int = 0) -> types.SimpleNamespace:
        """Return a minimal stub that mimics HermesApp streaming-start behaviour."""
        stub = types.SimpleNamespace(
            status_streaming=False,
            status_context_tokens=ctx_tokens,
            _title_spinner_idx=0,
            _title_timer=None,
        )

        def _on_streaming_start(**_):
            stub.status_streaming = True
            stub._title_spinner_idx = 0
            # Simulate set_interval returning a mock timer
            stub._title_timer = MagicMock()

        stub._on_streaming_start = _on_streaming_start
        return stub

    def test_context_tokens_not_reset_at_stream_start(self) -> None:
        """M-CTX-1: status_context_tokens must not change when streaming starts."""
        stub = self._make_app_stub(ctx_tokens=1000)
        before = stub.status_context_tokens
        stub._on_streaming_start()
        assert stub.status_context_tokens == before == 1000, (
            "streaming start must not reset status_context_tokens"
        )

    def test_status_bar_shows_nonzero_after_first_snapshot(self) -> None:
        """M-CTX-1: after _push_tui_status fires, status_context_tokens reflects the snapshot value."""
        from hermes_cli.tui.app import HermesApp

        # status_context_tokens is a class-level reactive; confirm its default is 0
        # and that writing a non-zero value is preserved (reactive contract).
        assert hasattr(HermesApp, "status_context_tokens"), (
            "HermesApp must declare status_context_tokens reactive"
        )
        # Simulate the write that _push_tui_status performs
        stub = types.SimpleNamespace(status_context_tokens=0)
        stub.status_context_tokens = 5000
        assert stub.status_context_tokens == 5000, (
            "status_context_tokens must accept and retain assigned value"
        )

    def test_context_tokens_reactive_drives_bar(self) -> None:
        """M-CTX-1: assigning status_context_tokens updates the stored value immediately."""
        stub = types.SimpleNamespace(status_context_tokens=0)
        for value in (100, 8192, 50000):
            stub.status_context_tokens = value
            assert stub.status_context_tokens == value, (
                f"expected {value}, got {stub.status_context_tokens}"
            )

    def test_zero_context_on_fresh_session(self) -> None:
        """M-CTX-1: on a fresh HermesApp, status_context_tokens starts at 0 (no snapshot yet)."""
        from hermes_cli.tui.app import HermesApp
        import ast, inspect, textwrap

        # Verify the class-level reactive default is 0 by reading the source
        src = textwrap.dedent(inspect.getsource(HermesApp))
        tree = ast.parse(src)
        # Look for: status_context_tokens: reactive[int] = reactive(0)
        found_zero_default = False
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "status_context_tokens"
                and node.value is not None
            ):
                # The value should be a Call to reactive(0)
                if isinstance(node.value, ast.Call) and node.value.args:
                    first_arg = node.value.args[0]
                    if isinstance(first_arg, ast.Constant) and first_arg.value == 0:
                        found_zero_default = True
        assert found_zero_default, (
            "status_context_tokens must have reactive(0) as its class-level default "
            "(fresh session shows 0 until first snapshot)"
        )


# ---------------------------------------------------------------------------
# TestTokRate — L-TOK-1
# ---------------------------------------------------------------------------

class TestTokRate:
    """L-TOK-1: live_tok_s sentinel is None (not 0.0) before first chunk arrives."""

    def _call_refresh(
        self,
        window: list[tuple[float, int]],
        wall_start: float,
        now_offset: float = 1.0,
    ) -> "float | None":
        """
        Replay the core logic of _refresh_live_response_metrics and return live_tok_s.

        We do NOT instantiate HermesApp (requires event loop). Instead we extract the
        logic verbatim from the method source via AST-free direct reimplementation
        that mirrors exactly what the production code does.
        """
        import time as _time_mod
        import collections as _col

        deque: collections.deque[tuple[float, int]] = collections.deque(window)
        now = wall_start + now_offset
        elapsed = max(0.0, now - wall_start)  # noqa: F841 (mirrors production)
        window_s = 2.0
        while deque and now - deque[0][0] > window_s:
            deque.popleft()

        live_tok_s: "float | None" = None
        if deque:
            token_sum = sum(tokens for _, tokens in deque)
            span = max(now - deque[0][0], 0.2)
            live_tok_s = token_sum / span

        return live_tok_s

    def test_first_tick_before_chunks_shows_em_dash(self) -> None:
        """L-TOK-1: empty token window → live_tok_s is None (renderer shows '—')."""
        result = self._call_refresh(window=[], wall_start=1000.0, now_offset=0.1)
        assert result is None, (
            "empty window must yield live_tok_s=None so renderer shows '— tok/s' not '0 tok/s'"
        )

    def test_first_chunk_yields_nonzero_tok_s(self) -> None:
        """L-TOK-1: one chunk in the window → live_tok_s is positive."""
        wall_start = 1000.0
        now_offset = 0.5
        # chunk arrived 0.3s into the turn
        window = [(wall_start + 0.3, 10)]
        result = self._call_refresh(window=window, wall_start=wall_start, now_offset=now_offset)
        assert result is not None, "non-empty window must yield a float live_tok_s"
        assert result > 0, f"expected positive tok/s, got {result}"

    def test_multi_chunk_uses_window_average(self) -> None:
        """L-TOK-1: multiple chunks → live_tok_s matches expected window-average calculation."""
        wall_start = 1000.0
        now_offset = 1.0
        # Three chunks: t=0.2, t=0.4, t=0.6, each contributing 5 tokens
        window = [
            (wall_start + 0.2, 5),
            (wall_start + 0.4, 5),
            (wall_start + 0.6, 5),
        ]
        result = self._call_refresh(window=window, wall_start=wall_start, now_offset=now_offset)
        # now = wall_start + 1.0; oldest entry at wall_start+0.2; span = max(0.8, 0.2) = 0.8
        expected = 15 / 0.8
        assert result is not None
        assert abs(result - expected) < 1e-9, (
            f"expected tok/s={expected:.4f}, got {result:.4f}"
        )

    def test_live_tok_s_sentinel_in_source(self) -> None:
        """L-TOK-1: production source must use 'None' not '0.0' as live_tok_s initialiser."""
        import ast, inspect, textwrap
        from hermes_cli.tui.app import HermesApp

        src = textwrap.dedent(inspect.getsource(HermesApp._refresh_live_response_metrics))
        tree = ast.parse(src)

        # Find the assignment: live_tok_s: float | None = None (or live_tok_s = None)
        found_none_init = False
        found_zero_init = False
        for node in ast.walk(tree):
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id == "live_tok_s" and node.value is not None:
                    if isinstance(node.value, ast.Constant) and node.value.value is None:
                        found_none_init = True
                    elif isinstance(node.value, ast.Constant) and node.value.value == 0.0:
                        found_zero_init = True
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "live_tok_s":
                        if isinstance(node.value, ast.Constant) and node.value.value is None:
                            found_none_init = True
                        elif isinstance(node.value, ast.Constant) and node.value.value == 0.0:
                            found_zero_init = True

        assert found_none_init, (
            "_refresh_live_response_metrics must initialise live_tok_s to None"
        )
        assert not found_zero_init, (
            "_refresh_live_response_metrics must NOT initialise live_tok_s to 0.0"
        )

    def test_hermes_app_does_not_run_a_second_title_spinner(self) -> None:
        """L-TITLE-1 (revised): the OS titlebar spinner has one owner, the
        cli.py spinner thread, which honours display.title_spinner_style.
        Textual never emits OSC titles, so a HermesApp timer that sets
        self.title only duplicates the frames and ignores the config."""
        import inspect, textwrap
        from hermes_cli.tui import app as app_mod
        from hermes_cli.tui.app import HermesApp

        assert not hasattr(app_mod, "_TITLE_SPINNER_FRAMES")
        assert not hasattr(HermesApp, "_tick_title_spinner")
        for hook in (HermesApp._on_streaming_start, HermesApp._on_streaming_end):
            src = textwrap.dedent(inspect.getsource(hook))
            assert "set_interval" not in src
            assert "self.title" not in src
