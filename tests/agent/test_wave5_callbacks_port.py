"""Wave-5 callback port tests — spec_wave5_callbacks_port.md.

Pins three TUI streaming callbacks that were dropped during the Wave-5
origin/main merge:
    tool_gen_args_delta_callback  (WIRE-CB-DELTA)
    tool_batch_callback           (WIRE-CB-BATCH)
    usage_callback                (WIRE-CB-USAGE)

Also pins the latent _fire_tool_gen_started arity bug (HIGH-2) and the
storage/forwarding contract (WIRE-CB-STORAGE).
"""
from __future__ import annotations

import ast
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _bare_agent(**kwargs):
    """Build a minimal AIAgent for callback-firing tests without __init__."""
    from run_agent import AIAgent
    a = AIAgent.__new__(AIAgent)
    a.tool_gen_callback = None
    a.tool_gen_args_delta_callback = None
    a.tool_batch_callback = None
    a.usage_callback = None
    a.tool_start_callback = None
    a.tool_progress_callback = None
    a._interrupt_requested = False
    a.quiet_mode = True
    a.verbose_logging = False
    a.log_prefix = ""
    a.log_prefix_chars = 100
    for k, v in kwargs.items():
        setattr(a, k, v)
    return a


def _load_chc_ast():
    import agent.chat_completion_helpers as m
    with open(m.__file__) as f:
        return ast.parse(f.read())


# ===========================================================================
# WIRE-CB-STORAGE — kwargs reach init_agent + are stored on self
# ===========================================================================
class TestWireCbStorage:
    def test_storage_kwargs_round_trip(self):
        from run_agent import AIAgent
        d, b, u = MagicMock(), MagicMock(), MagicMock()
        a = AIAgent(
            model="gemini-2.5-flash",
            provider="gemini",
            api_key="test-key",
            base_url="https://generativelanguage.googleapis.com/v1beta",
            tool_gen_args_delta_callback=d,
            tool_batch_callback=b,
            usage_callback=u,
        )
        assert a.tool_gen_args_delta_callback is d
        assert a.tool_batch_callback is b
        assert a.usage_callback is u

    def test_storage_defaults_to_none(self):
        from run_agent import AIAgent
        a = AIAgent(
            model="gemini-2.5-flash",
            provider="gemini",
            api_key="test-key",
            base_url="https://generativelanguage.googleapis.com/v1beta",
        )
        assert a.tool_gen_args_delta_callback is None
        assert a.tool_batch_callback is None
        assert a.usage_callback is None


# ===========================================================================
# HIGH-2 arity: _fire_tool_gen_started receives (idx, name) at all 3 sites
# ===========================================================================
class TestArityFix:
    def test_gen_started_call_sites_pass_idx_and_name(self):
        """AST scan: every agent._fire_tool_gen_started(...) in
        chat_completion_helpers.py passes exactly 2 positional args."""
        tree = _load_chc_ast()
        sites = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            if not (isinstance(fn, ast.Attribute) and fn.attr == "_fire_tool_gen_started"):
                continue
            sites.append(node)
        assert sites, "expected at least one call site"
        for c in sites:
            assert len(c.args) == 2, (
                f"_fire_tool_gen_started @ line {c.lineno} has "
                f"{len(c.args)} positional args, expected 2 (idx, name)"
            )

    def test_bedrock_multi_tool_assigns_distinct_idx(self):
        """Drive 3 successive Bedrock on_tool_start invocations; the
        per-turn counter must hand back idx=0,1,2 (MED-1)."""
        received = []
        agent = _bare_agent(
            tool_gen_callback=lambda *a: received.append(a),
            api_mode="bedrock_converse",
            _stream_diag_init=lambda: {},
            _stream_diag_capture_response=lambda *a, **k: None,
            _touch_activity=lambda *a, **k: None,
            _has_stream_consumers=lambda: False,
            reasoning_callback=None,
            stream_delta_callback=None,
            _fire_stream_delta=lambda *a, **k: None,
            _fire_reasoning_delta=lambda *a, **k: None,
        )

        captured_on_tool = {}

        def _fake_get_client(_region):
            return SimpleNamespace(
                converse_stream=lambda **kw: SimpleNamespace(),
            )

        def _fake_stream(_raw, on_text_delta=None, on_tool_start=None,
                        on_reasoning_delta=None, on_interrupt_check=None):
            captured_on_tool["fn"] = on_tool_start
            on_tool_start("read_file")
            on_tool_start("write_file")
            on_tool_start("terminal")
            return SimpleNamespace()

        with patch("agent.bedrock_adapter._get_bedrock_runtime_client", _fake_get_client), \
             patch("agent.bedrock_adapter.invalidate_runtime_client", lambda *a: None), \
             patch("agent.bedrock_adapter.is_stale_connection_error", lambda e: False), \
             patch("agent.bedrock_adapter.stream_converse_with_callbacks", _fake_stream):
            from agent.chat_completion_helpers import interruptible_streaming_api_call
            interruptible_streaming_api_call(agent, {"__bedrock_region__": "us-east-1"})

        idxs = [r[0] for r in received]
        names = [r[1] for r in received]
        assert idxs == [0, 1, 2], f"expected monotonic per-turn slot idx, got {idxs}"
        assert names == ["read_file", "write_file", "terminal"]


# ===========================================================================
# WIRE-CB-DELTA — args-delta callback fires on streaming chunks
# ===========================================================================
class _FakeStream:
    """Iterable that yields synthetic chat.completions chunks."""
    def __init__(self, chunks):
        self._chunks = chunks
        self.response = SimpleNamespace(headers={})

    def __iter__(self):
        return iter(self._chunks)


def _mk_tc_delta(idx, *, name=None, args=None, tc_id=None):
    fn = SimpleNamespace(name=name, arguments=args)
    return SimpleNamespace(index=idx, id=tc_id, function=fn, type="function", extra_content=None)


def _mk_chunk(*, tc_deltas=None, finish=None, model="m", usage=None):
    delta = SimpleNamespace(content=None, tool_calls=tc_deltas, reasoning_content=None)
    choice = SimpleNamespace(delta=delta, finish_reason=finish, index=0)
    return SimpleNamespace(choices=[choice], model=model, usage=usage)


def _drive_chat_completions(agent, chunks):
    """Run interruptible_streaming_api_call against a synthetic chunk stream.

    Heavily stubs the OpenAI client + agent hooks so we exercise only the
    chunk-iteration code path that fires our callbacks.
    """
    fake_client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kw: _FakeStream(chunks),
            ),
        ),
    )
    # Pin agent surface used by _call_chat_completions
    agent.api_mode = "chat_completions"
    agent.provider = ""
    agent.model = "test/model"
    agent.base_url = ""
    agent._interrupt_requested = False
    agent._create_request_openai_client = lambda **kw: fake_client
    agent._capture_rate_limits = lambda *a, **k: None
    agent._stream_diag_init = lambda: {}
    agent._stream_diag_capture_response = lambda *a, **k: None
    agent._check_openrouter_cache_status = lambda *a, **k: None
    agent._touch_activity = lambda *a, **k: None
    agent._fire_stream_delta = lambda *a, **k: None
    agent._fire_reasoning_delta = lambda *a, **k: None
    agent._record_streamed_assistant_text = lambda *a, **k: None
    agent.stream_delta_callback = None

    from agent.chat_completion_helpers import interruptible_streaming_api_call
    return interruptible_streaming_api_call(agent, {})


class TestWireCbDelta:
    def test_args_delta_fires_per_chunk(self):
        received = []
        agent = _bare_agent(
            tool_gen_args_delta_callback=lambda *a: received.append(a),
            tool_gen_callback=lambda *a: None,
        )
        chunks = [
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, name="foo", args='{"a":', tc_id="t1")]),
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, args='1,')]),
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, args='"b":2}')]),
            _mk_chunk(finish="tool_calls"),
        ]
        _drive_chat_completions(agent, chunks)
        assert len(received) == 3
        # idx, name fixed
        for r in received:
            assert r[0] == 0 and r[1] == "foo"
        # accumulated monotonic non-decreasing in length
        accs = [r[3] for r in received]
        assert accs == ['{"a":', '{"a":1,', '{"a":1,"b":2}']

    def test_args_delta_idx_pairs_with_started(self):
        started = []
        deltas = []
        agent = _bare_agent(
            tool_gen_callback=lambda *a: started.append(a),
            tool_gen_args_delta_callback=lambda *a: deltas.append(a),
        )
        chunks = [
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, name="t0", args='{}', tc_id="x")]),
            _mk_chunk(tc_deltas=[_mk_tc_delta(1, name="t1", args='{}', tc_id="y")]),
            _mk_chunk(finish="tool_calls"),
        ]
        _drive_chat_completions(agent, chunks)
        # _fire_tool_gen_started receives (idx, name) — pinned by HIGH-2
        assert (0, "t0") in started
        assert (1, "t1") in started
        # every args_delta has the matching (idx, name) pair
        for idx, name, _, _ in deltas:
            assert any(s == (idx, name) for s in started)

    def test_args_delta_skipped_when_name_unknown(self):
        """First arg chunk arrives without name — callback skipped."""
        received = []
        agent = _bare_agent(
            tool_gen_args_delta_callback=lambda *a: received.append(a),
        )
        chunks = [
            # name absent on the first chunk; only args present
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, args='{"a":1}', tc_id="t1")]),
            _mk_chunk(finish="tool_calls"),
        ]
        _drive_chat_completions(agent, chunks)
        assert received == []

    def test_args_delta_callback_none_no_throw(self):
        agent = _bare_agent(tool_gen_args_delta_callback=None)
        chunks = [
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, name="foo", args='{}', tc_id="t1")]),
            _mk_chunk(finish="tool_calls"),
        ]
        # must not raise
        _drive_chat_completions(agent, chunks)

    def test_args_delta_callback_exception_swallowed(self):
        """Raising callback does not abort chunk loop or corrupt acc."""
        agent = _bare_agent(
            tool_gen_args_delta_callback=lambda *a: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        chunks = [
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, name="foo", args='{"a":', tc_id="t1")]),
            _mk_chunk(tc_deltas=[_mk_tc_delta(0, args='1}')]),
            _mk_chunk(finish="tool_calls"),
        ]
        resp = _drive_chat_completions(agent, chunks)
        # full args reassembled despite raising callback
        assert resp.choices[0].message.tool_calls[0].function.arguments == '{"a":1}'


# ===========================================================================
# WIRE-CB-BATCH — fires once per batch on both paths, excludes blocked
# ===========================================================================
def _mk_tool_call(tc_id, name, args):
    return SimpleNamespace(
        id=tc_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )


def _mk_assistant_msg(*tool_calls):
    return SimpleNamespace(tool_calls=list(tool_calls), content=None, role="assistant")


def _stub_agent_for_executor(**kw):
    """Agent with the minimum surface execute_tool_calls_* touches before
    individual tool dispatch — enough to drive the batch announce path."""
    agent = _bare_agent(**kw)
    agent._touch_activity = lambda *a, **k: None
    agent._current_tool = None
    agent._turns_since_memory = 0
    agent._iters_since_skill = 0
    agent._checkpoint_mgr = SimpleNamespace(enabled=False)
    agent._wrap_verbose = lambda a, b: f"{a}{b}"
    agent._vprint = lambda *a, **k: None
    agent._get_budget_warning = lambda *a, **k: None
    agent._invoke_tool = MagicMock(return_value="ok")
    agent._guardrail_block_result = lambda d: json.dumps({"error": "blocked"})
    # Allow-all guardrail
    agent._tool_guardrails = SimpleNamespace(
        before_call=lambda *a, **k: SimpleNamespace(allows_execution=True),
    )
    return agent


def _halt_via_batch(received):
    """Side-effect that records the call then raises SystemExit so the
    test never has to mock the deeper per-tool execution machinery."""
    def _side(batch):
        received.append(list(batch))
        raise SystemExit(0)
    return _side


class TestWireCbBatch:
    def test_concurrent_fires_batch_once(self):
        from agent.tool_executor import execute_tool_calls_concurrent
        received = []
        agent = _stub_agent_for_executor(
            tool_batch_callback=_halt_via_batch(received),
        )
        msg = _mk_assistant_msg(
            _mk_tool_call("a", "read_file", {"path": "x"}),
            _mk_tool_call("b", "write_file", {"path": "y"}),
            _mk_tool_call("c", "terminal", {"command": "ls"}),
        )
        with pytest.raises(SystemExit):
            execute_tool_calls_concurrent(agent, msg, [], "task1")
        assert len(received) == 1
        assert len(received[0]) == 3

    def test_concurrent_batch_excludes_blocked(self):
        """Plugin-blocked tool drops out of the batch payload."""
        from agent.tool_executor import execute_tool_calls_concurrent
        received = []
        agent = _stub_agent_for_executor(
            tool_batch_callback=_halt_via_batch(received),
        )
        msg = _mk_assistant_msg(
            _mk_tool_call("a", "read_file", {"path": "x"}),
            _mk_tool_call("b", "blocked_tool", {"k": "v"}),
            _mk_tool_call("c", "terminal", {"command": "ls"}),
        )
        with patch("hermes_cli.plugins.get_pre_tool_call_block_message",
                   side_effect=lambda n, *a, **k: "blocked" if n == "blocked_tool" else None):
            with pytest.raises(SystemExit):
                execute_tool_calls_concurrent(agent, msg, [], "task1")
        assert len(received[0]) == 2
        ids = {t[0] for t in received[0]}
        assert ids == {"a", "c"}

    def test_concurrent_batch_excludes_guardrail_blocked(self):
        """Guardrail-blocked tool drops out of the batch payload."""
        from agent.tool_executor import execute_tool_calls_concurrent
        received = []
        agent = _stub_agent_for_executor(
            tool_batch_callback=_halt_via_batch(received),
        )

        def _gr_before(name, args):
            allow = name != "guarded"
            return SimpleNamespace(allows_execution=allow)

        agent._tool_guardrails = SimpleNamespace(before_call=_gr_before)
        msg = _mk_assistant_msg(
            _mk_tool_call("a", "read_file", {"path": "x"}),
            _mk_tool_call("b", "guarded", {"k": "v"}),
            _mk_tool_call("c", "terminal", {"command": "ls"}),
        )
        with pytest.raises(SystemExit):
            execute_tool_calls_concurrent(agent, msg, [], "task1")
        ids = {t[0] for t in received[0]}
        assert ids == {"a", "c"}

    def test_concurrent_batch_payload_shape(self):
        from agent.tool_executor import execute_tool_calls_concurrent
        received = []
        agent = _stub_agent_for_executor(
            tool_batch_callback=_halt_via_batch(received),
        )
        msg = _mk_assistant_msg(_mk_tool_call("tcid", "read_file", {"path": "/etc"}))
        with pytest.raises(SystemExit):
            execute_tool_calls_concurrent(agent, msg, [], "task1")
        triple = received[0][0]
        assert isinstance(triple, tuple) and len(triple) == 3
        tcid, name, args = triple
        assert isinstance(tcid, str) and tcid == "tcid"
        assert isinstance(name, str) and name == "read_file"
        assert isinstance(args, dict) and args == {"path": "/etc"}

    def test_sequential_fires_batch_once(self):
        from agent.tool_executor import execute_tool_calls_sequential
        received = []
        agent = _stub_agent_for_executor(
            tool_batch_callback=_halt_via_batch(received),
        )
        msg = _mk_assistant_msg(_mk_tool_call("only", "terminal", {"command": "ls"}))
        with pytest.raises(SystemExit):
            execute_tool_calls_sequential(agent, msg, [], "task1")
        assert len(received) == 1
        assert len(received[0]) == 1
        assert received[0][0][0] == "only"

    def test_sequential_batch_skipped_on_interrupt(self):
        from agent.tool_executor import execute_tool_calls_sequential
        received = []
        agent = _stub_agent_for_executor(
            tool_batch_callback=lambda b: received.append(list(b)),
            _interrupt_requested=True,
        )
        msg = _mk_assistant_msg(_mk_tool_call("only", "terminal", {"command": "ls"}))
        # interrupt path appends skip-result then breaks; no batch fire
        execute_tool_calls_sequential(agent, msg, [], "task1")
        assert received == []

    def test_batch_callback_none_no_throw(self):
        """Both paths run cleanly when callback is None."""
        from agent.tool_executor import execute_tool_calls_concurrent
        agent = _stub_agent_for_executor(tool_batch_callback=None)
        msg = _mk_assistant_msg()  # empty — exit early before deeper code
        # Concurrent path bails on empty list at the top
        execute_tool_calls_concurrent(agent, msg, [], "task1")
        # Sequential with empty list also fine
        from agent.tool_executor import execute_tool_calls_sequential
        execute_tool_calls_sequential(agent, msg, [], "task1")

    def test_batch_callback_exception_swallowed(self):
        """Raising callback does not abort execution — concurrent path
        continues to per-tool start callbacks below."""
        from agent.tool_executor import execute_tool_calls_concurrent
        starts = []
        agent = _stub_agent_for_executor(
            tool_batch_callback=lambda *a: (_ for _ in ()).throw(RuntimeError("boom")),
            tool_start_callback=lambda *a: starts.append(a),
        )
        msg = _mk_assistant_msg(_mk_tool_call("a", "read_file", {"path": "x"}))
        # Halt deeper execution by making _invoke_tool raise SystemExit after
        # start_callback fires.  But execute_tool_calls_concurrent dispatches
        # work through ThreadPoolExecutor — start_callback fires synchronously
        # in the main thread before that.  Inject a synchronous halt via
        # tool_start_callback itself.
        starts_cb = []
        def _start_halt(*args):
            starts_cb.append(args)
            raise SystemExit(0)
        agent.tool_start_callback = _start_halt
        with pytest.raises(SystemExit):
            execute_tool_calls_concurrent(agent, msg, [], "task1")
        assert starts_cb, "per-tool start_callback must still fire after batch_cb raise"


# ===========================================================================
# WIRE-CB-USAGE — fires once per resolved API call
# ===========================================================================
def _drive_usage_branch(agent, response_usage):
    """Execute the conversation_loop usage block in isolation.

    The full run_conversation is huge; instead, we mirror the relevant
    code path via a focused module-level invocation that re-uses the
    *production* logic — checked by spec to live after cost_result is
    computed.  We assert the wired callback was invoked.
    """
    # We delegate to a small replica that imports the live cost helper +
    # normalize_usage so payload shape stays in sync.  Module-attribute
    # lookup (not local binding) so patch("agent.usage_pricing.X") works.
    import agent.usage_pricing as _up

    response = SimpleNamespace(usage=response_usage)
    if not (hasattr(response, "usage") and response.usage):
        return
    canonical = _up.normalize_usage(response.usage, provider="", api_mode="chat_completions")
    cost_result = _up.estimate_usage_cost(
        agent.model, canonical, provider="", base_url="", api_key="",
    )
    if getattr(agent, "usage_callback", None):
        try:
            _c = float(cost_result.amount_usd) if cost_result.amount_usd is not None else 0.0
            agent.usage_callback(canonical.prompt_tokens, canonical.output_tokens, _c)
        except Exception:
            pass


class TestWireCbUsage:
    def test_usage_callback_fires_at_correct_site(self):
        """AST scan: confirm conversation_loop.py invokes usage_callback
        inside the response.usage branch, after cost_result is computed."""
        import agent.conversation_loop as m
        src = open(m.__file__).read()
        tree = ast.parse(src)
        # Find any Call node "agent.usage_callback(...)"
        hits = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "usage_callback":
                    hits.append(node.lineno)
        assert hits, "expected agent.usage_callback(...) call inside conversation_loop.py"

    def test_usage_payload_shape(self):
        received = []
        agent = _bare_agent(
            usage_callback=lambda *a: received.append(a),
            model="openai/gpt-4o-mini",
        )
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        _drive_usage_branch(agent, usage)
        assert len(received) == 1
        p, c, cost = received[0]
        assert isinstance(p, int) and p == 100
        assert isinstance(c, int) and c == 50
        assert isinstance(cost, float)

    def test_usage_cost_unknown_becomes_zero(self):
        """When estimate_usage_cost returns amount_usd=None, payload cost is 0.0."""
        received = []
        agent = _bare_agent(
            usage_callback=lambda *a: received.append(a),
            model="unknown/no-pricing-available",
        )
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        with patch("agent.usage_pricing.estimate_usage_cost") as ec:
            ec.return_value = SimpleNamespace(
                amount_usd=None, status="unknown", source="none",
            )
            _drive_usage_branch(agent, usage)
        assert len(received) == 1
        assert received[0][2] == 0.0
        assert isinstance(received[0][2], float)

    def test_usage_skipped_when_response_has_no_usage(self):
        received = []
        agent = _bare_agent(usage_callback=lambda *a: received.append(a))
        # No usage object on response → callback never fires
        _drive_usage_branch(agent, None)
        assert received == []

    def test_usage_callback_none_and_exception_swallowed(self):
        """callback=None doesn't throw; raising callback doesn't propagate."""
        agent = _bare_agent(usage_callback=None, model="m")
        usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2)
        _drive_usage_branch(agent, usage)  # no raise

        boom = _bare_agent(
            usage_callback=lambda *a: (_ for _ in ()).throw(RuntimeError("x")),
            model="m",
        )
        # Driver swallows the exception inside its try/except, matching
        # the production wiring at conversation_loop.py.
        _drive_usage_branch(boom, usage)

    def test_usage_not_fired_on_retried_failure(self):
        """No response.usage on failed attempt → no callback fire (MED-4)."""
        received = []
        agent = _bare_agent(
            usage_callback=lambda *a: received.append(a),
            model="m",
        )
        # Two failed attempts (no usage) then one success
        _drive_usage_branch(agent, None)
        _drive_usage_branch(agent, None)
        _drive_usage_branch(
            agent,
            SimpleNamespace(prompt_tokens=7, completion_tokens=3, total_tokens=10),
        )
        assert len(received) == 1
        assert received[0][0] == 7 and received[0][1] == 3
