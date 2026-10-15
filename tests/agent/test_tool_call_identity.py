"""TGI acceptance: preserve call ownership while keeping legacy callbacks valid."""

from dataclasses import FrozenInstanceError
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from agent.tool_call_identity import (
    GenerationMatch, ToolCallIdentity, declares_keyword_only,
    match_generation, normalize_call_id,
)


class TestIdentitySchemaAndMatch:
    @pytest.mark.parametrize("ids,slot", [(["a", "b"], 1), (["b", "a"], 0)])
    def test_tgi_1_match_by_provider_call_id_ignores_slot_order(self, ids, slot):
        """Reordered final calls must keep the preview owned by their provider ID."""
        candidates = {i: ToolCallIdentity("r", value) for i, value in enumerate(ids)}
        before = candidates.copy()
        assert match_generation(candidates, ToolCallIdentity("r", "b")) == GenerationMatch("matched", slot)
        assert candidates == before
        with pytest.raises(FrozenInstanceError):
            candidates[0].call_id = "changed"

    def test_tgi_1_identified_mismatch_returns_none(self):
        """A missing preview must not adopt another identified call's panel."""
        candidates = {0: ToolCallIdentity("r", "a"), 1: ToolCallIdentity("r", "b")}
        before = candidates.copy()
        assert match_generation(candidates, ToolCallIdentity("r", "c")) == GenerationMatch("none")
        assert candidates == before

    @pytest.mark.parametrize("ids,target,fallback", [
        (["a", None], "c", {1}), ([None, None], None, {0, 1}),
        (["a", None], None, {1}),
    ])
    def test_tgi_1_unresolved_excludes_identified_generations(self, ids, target, fallback):
        """Fallback must never take a panel with a known owner."""
        candidates = {i: ToolCallIdentity("r", value) for i, value in enumerate(ids)}
        before = candidates.copy()
        assert match_generation(candidates, ToolCallIdentity("r", target)) == GenerationMatch(
            "unresolved", fallback_slots=frozenset(fallback))
        assert candidates == before

    def test_tgi_1_other_response_candidates_are_ignored(self):
        """A later response must never adopt an earlier response's preview."""
        candidates = {0: ToolCallIdentity("old", "a"), 1: ToolCallIdentity("old", None)}
        before = candidates.copy()
        assert match_generation(candidates, ToolCallIdentity("new", "a")) == GenerationMatch("none")
        assert match_generation(candidates, ToolCallIdentity("new", None)) == GenerationMatch("unresolved")
        assert candidates == before

    @pytest.mark.parametrize("slots", [(0, 1), (0, 1, 9)])
    def test_tgi_1_duplicate_provider_id_returns_none_and_warns(self, caplog, slots):
        """A duplicate provider ID is a visible defect; guessing can misroute output."""
        candidates = {i: ToolCallIdentity("r", "a") for i in slots}
        before = candidates.copy()
        assert match_generation(candidates, ToolCallIdentity("r", "a")) == GenerationMatch("none")
        assert candidates == before
        records = [r for r in caplog.records if r.name == "agent.tool_call_identity"]
        assert len(records) == 1 and records[0].levelname == "WARNING"
        assert all(str(slot) in records[0].getMessage() for slot in slots)

    @pytest.mark.parametrize("value,expected", [(None, None), ("", None), ("  ", None), (5, None), (" x ", "x")])
    def test_tgi_1_normalize_call_id_canonical_form(self, value, expected):
        """One canonical form prevents empty IDs and whitespace from causing false matches."""
        assert normalize_call_id(value) == expected

    def test_tgi_1_declares_keyword_only_matches_attempt_rule(self, caplog):
        """Identity and attempt opt-in must share one rule, including inspection failures."""
        from agent.tool_executor import _declares_attempt

        def declaring(*, attempt=None, identity=None):
            return None

        def positional(attempt=None, identity=None):
            return None

        def kwargs(**kwargs):
            return None

        for callback, expected in [(declaring, True), (positional, False), (kwargs, False)]:
            assert declares_keyword_only(callback, "identity") is expected
            assert _declares_attempt(callback) is expected
        with caplog.at_level("DEBUG"):
            assert not declares_keyword_only(dict, "identity")
            for error in (ValueError("no signature"), TypeError("no signature")):
                with patch("agent.tool_executor.inspect.signature", side_effect=error):
                    assert not _declares_attempt(declaring)
        assert all(record.exc_info for record in caplog.records)
        assert any(record.name == "agent.tool_executor" for record in caplog.records)


def _run_stream(agent, producer="chat", *, chunks=None):
    """Use real producer loops and normalize final calls through their provider transport."""
    from tests.agent.test_tool_response_identity_lifecycle import _chunk

    if producer == "chat":
        agent.api_mode = "chat_completions"
        client = MagicMock()
        client.chat.completions.create.return_value = iter(chunks if chunks is not None else [_chunk(two=True)])
        with patch.object(agent, "_create_request_openai_client", return_value=client):
            return agent._interruptible_streaming_api_call({}).choices[0].message.tool_calls
    if producer == "anthropic":
        from agent.transports.anthropic import AnthropicTransport
        agent.api_mode = "anthropic_messages"
        blocks = [SimpleNamespace(type="tool_use", name="terminal", id=f"id-{s}", input={}) for s in ("a", "b")]
        events = [SimpleNamespace(type="content_block_start", index=i, content_block=block)
                  for i, block in enumerate(blocks)]
        stream = MagicMock()
        stream.__iter__.return_value = iter(events)
        stream.get_final_message.return_value = SimpleNamespace(content=blocks, stop_reason="tool_use")
        agent._anthropic_client = MagicMock()
        agent._anthropic_client.messages.stream.return_value.__enter__.return_value = stream
        with patch.object(agent, "_try_refresh_anthropic_client_credentials"):
            response = agent._interruptible_streaming_api_call({})
        return AnthropicTransport().normalize_response(response).tool_calls
    agent.api_mode = "bedrock_converse"
    events = []
    for suffix in ("a", "b"):
        events.extend([
            {"contentBlockStart": {"start": {"toolUse": {"toolUseId": f"id-{suffix}", "name": "terminal"}}}},
            {"contentBlockDelta": {"delta": {"toolUse": {"input": "{}"}}}},
            {"contentBlockStop": {}},
        ])
    client = MagicMock()
    client.converse_stream.return_value = {"stream": events}
    with patch("agent.bedrock_adapter._get_bedrock_runtime_client", return_value=client):
        return agent._interruptible_streaming_api_call({}).choices[0].message.tool_calls


def _assert_producer_identity(producer):
    from tests.agent.test_tool_blocked_callback import _make_agent
    received = []

    def generation(slot, name, *, identity=None):
        received.append((slot, name, identity))

    agent = _make_agent(tool_gen_callback=generation)
    response_id = agent._begin_tool_response()
    calls = _run_stream(agent, producer)
    assert received == [(i, "terminal", ToolCallIdentity(response_id, f"id-{suffix}"))
                        for i, suffix in enumerate(("a", "b"))]
    assert [call.id for call in calls] == [event[2].call_id for event in received]


class TestGenerationIdentityEmission:
    def test_tgi_3_chat_stream_generation_carries_provider_call_id(self):
        """Chat final calls must carry the same match key as their previews."""
        _assert_producer_identity("chat")

    def test_tgi_3_anthropic_stream_generation_carries_block_id(self):
        """Anthropic normalization must preserve each streamed block's match key."""
        _assert_producer_identity("anthropic")

    def test_tgi_3_bedrock_stream_generation_carries_tool_use_id(self):
        """Bedrock previews must carry the toolUseId preserved in final calls."""
        _assert_producer_identity("bedrock")

    @pytest.mark.parametrize("producer", ["chat", "anthropic", "bedrock"])
    def test_tgi_3_legacy_generation_callback_receives_no_identity(self, producer):
        """Existing consumers must keep their two positional arguments on every producer."""
        from tests.agent.test_tool_blocked_callback import _make_agent
        received = []
        agent = _make_agent(tool_gen_callback=lambda *args: received.append(args))
        agent._begin_tool_response()
        _run_stream(agent, producer)
        assert received == [(0, "terminal"), (1, "terminal")]

    @pytest.mark.parametrize("retire", ["interrupt", "begin", "end", "bar_clear"])
    def test_tgi_3_stale_or_interrupted_generation_is_not_delivered(self, retire):
        """A reentrant lifecycle change must reject the next delta in the same chunk."""
        from tests.agent.test_tool_blocked_callback import _make_agent
        from tests.agent.test_tool_response_identity_lifecycle import _chunk
        received = []

        def generation(slot, name, *, identity=None):
            received.append(slot)
            if retire == "interrupt":
                agent.interrupt()
            elif retire == "begin":
                agent._begin_tool_response()
            elif retire == "end":
                agent._end_tool_turn()
            else:
                agent._bar_tool_workers()
                agent.clear_interrupt()

        agent = _make_agent(tool_gen_callback=generation)
        agent._begin_tool_response()
        try:
            _run_stream(agent, chunks=[_chunk(two=True)])
        except InterruptedError:
            # The helper can see the interrupt before or after its worker exits.
            assert retire == "interrupt"
        assert received == [0]

    def test_tgi_3_stale_or_interrupted_args_delta_is_not_delivered(self):
        """Retired deltas must not update a later preview, including during admitted delivery."""
        from tests.agent.test_tool_blocked_callback import _make_agent
        from tests.agent.test_tool_response_identity_lifecycle import (
            _assert_delivery_serializes_retirement, _chunk,
        )
        received = []
        agent = _make_agent(tool_gen_callback=lambda i, n, *, identity=None: None,
                            tool_gen_args_delta_callback=lambda *args: received.append(args))
        _delta_retirement_sequence(agent)
        assert received == [(0, "terminal", "1", "1"), (0, "terminal", "2", "2")]

        received = []
        agent = _make_agent(tool_gen_args_delta_callback=lambda *args: received.append(args))

        def interrupt_on_generation(i, n, *, identity=None):
            agent.interrupt()

        agent.tool_gen_callback = interrupt_on_generation
        agent._begin_tool_response()
        try:
            _run_stream(agent, chunks=[_chunk(two=True)])
        except InterruptedError:
            # Join-loop timing determines whether the helper observes the interrupt.
            assert agent._interrupt_requested
        assert received == [(0, "terminal", "{}", "{}")]

        agent = _make_agent(tool_gen_callback=lambda i, n, *, identity=None: None)
        _assert_delivery_serializes_retirement(
            agent, lambda r: agent._fire_tool_gen_args_delta(0, "terminal", "x", "x", response_id=r),
            begin_later=False,
        )

    @pytest.mark.parametrize("generation", [None, lambda i, n: None])
    def test_tgi_3_legacy_args_delta_delivery_unchanged(self, generation):
        """Legacy generation consumers must receive all deltas until identity opt-in."""
        from tests.agent.test_tool_blocked_callback import _make_agent
        received = []
        agent = _make_agent(tool_gen_callback=generation,
                            tool_gen_args_delta_callback=lambda *args: received.append(args))
        _delta_retirement_sequence(agent)
        assert received == [(0, "terminal", str(i), str(i)) for i in (1, 9, 2, 3, 4, 5)]


def _delta_retirement_sequence(agent):
    r1 = agent._begin_tool_response()
    agent._fire_tool_gen_args_delta(0, "terminal", "1", "1", response_id=r1)
    r2 = agent._begin_tool_response()
    agent._fire_tool_gen_args_delta(0, "terminal", "9", "9", response_id=r1)
    agent._fire_tool_gen_args_delta(0, "terminal", "2", "2", response_id=r2)
    agent._bar_tool_workers()
    agent._fire_tool_gen_args_delta(0, "terminal", "3", "3", response_id=r2)
    r3 = agent._begin_tool_response()
    agent._end_tool_turn()
    agent._fire_tool_gen_args_delta(0, "terminal", "4", "4", response_id=r3)
    r4 = agent._begin_tool_response()
    agent.interrupt()
    agent._fire_tool_gen_args_delta(0, "terminal", "5", "5", response_id=r4)


class TestStartAndBlockedIdentity:
    @pytest.mark.parametrize("path", ["sequential", "concurrent"])
    def test_tgi_4_start_and_blocked_carry_same_response_identity(self, monkeypatch, path):
        """A blocked call and its survivor must retain separate IDs within one response."""
        import json
        import run_agent
        from tests.agent.test_tool_blocked_callback import _make_agent, _block_by_plugin
        from tests.agent.test_tool_response_identity_lifecycle import _response
        received, completed = [], []

        def start(call_id, name, args, *, attempt=None, identity=None):
            received.append(("start", call_id, identity, attempt))

        def blocked(call_id, name, args, *, identity=None):
            received.append(("blocked", call_id, identity, None))

        agent = _make_agent(tool_start_callback=start, tool_blocked_callback=blocked,
                            tool_complete_callback=lambda *args, **kwargs: completed.append(kwargs))
        agent._disable_streaming = True
        monkeypatch.setattr(agent, "_execute_tool_calls", getattr(agent, f"_execute_tool_calls_{path}"))
        _block_by_plugin(monkeypatch, {"printf synthetic-a"})
        monkeypatch.setattr(run_agent, "handle_function_call", lambda *a, **k: '{"output":"synthetic"}')
        monkeypatch.setattr(agent, "_invoke_tool", lambda *a, **k: '{"output":"synthetic"}')
        calls = [SimpleNamespace(id=f"id-{suffix}", function=SimpleNamespace(
            name="terminal", arguments=json.dumps({"command": f"printf synthetic-{suffix}"})))
            for suffix in ("a", "b")]
        agent.client.chat.completions.create.side_effect = [_response(calls=calls), _response()]
        agent.run_conversation("synthetic question")
        assert [(kind, cid, identity) for kind, cid, identity, _ in received] == [
            ("blocked", "id-a", ToolCallIdentity("resp-1", "id-a")),
            ("start", "id-b", ToolCallIdentity("resp-1", "id-b")),
        ]
        assert received[1][3] is not None
        assert completed and all("identity" not in kwargs for kwargs in completed)

    @pytest.mark.parametrize("declaring", [False, True])
    def test_tgi_4_legacy_start_and_blocked_callbacks_unchanged(self, declaring):
        """Legacy callbacks and agents without requests must never get an identity keyword."""
        from agent.tool_executor import _call_identity, _invoke_tool_callback, _notify_tool_blocked
        from tests.agent.test_tool_blocked_callback import _make_agent
        received = []
        if declaring:
            def callback(*args, identity="not supplied"):
                received.append((args, identity))
        else:
            def callback(*args):
                received.append((args, "not supplied"))
        agent = _make_agent(tool_blocked_callback=callback)
        if not declaring:
            agent._begin_tool_response()
        identity = _call_identity(agent, " x ")
        if not declaring:
            assert identity == ToolCallIdentity("resp-1", "x")
        else:
            assert identity is None
        _invoke_tool_callback(callback, "x", "terminal", {}, attempt=None, identity=identity)
        _notify_tool_blocked(agent, "x", "terminal", {})
        assert received == [(("x", "terminal", {}), "not supplied")] * 2

    def test_tgi_4_user_retry_start_carries_no_identity(self, monkeypatch):
        """A user retry must not adopt a generation from the current response."""
        from agent.agent_runtime_helpers import retry_tool
        from tests.agent.test_tool_blocked_callback import _make_agent
        received = []

        def start(*args, attempt=None, identity="not supplied"):
            received.append((attempt, identity))

        agent = _make_agent(tool_start_callback=start)
        agent._begin_tool_response()
        monkeypatch.setattr("agent.agent_runtime_helpers.invoke_tool", lambda *a, **k: "synthetic result")
        assert retry_tool(agent, "terminal", {}, "id-a", "synthetic-attempt", "synthetic-task") == "synthetic result"
        assert received == [("synthetic-attempt", "not supplied")]
