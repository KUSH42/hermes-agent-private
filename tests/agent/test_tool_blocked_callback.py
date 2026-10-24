"""SLI-1 — the executor announces policy-blocked calls in batch order.

Spec: /home/xush/.hermes/spec_tool_blocked_slot_identity.md (SLI-1).
The display pairs generation slots with calls by order. A plugin- or
guardrail-blocked call never starts, so without a blocked notification the
next same-name start adopts the blocked call's generation panel.
"""
from __future__ import annotations

import inspect
import json
import logging
import threading
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import run_agent
from agent.tool_guardrails import ToolCallGuardrailController, ToolGuardrailDecision
from hermes_cli.tui.services.stream_ingress import StreamDeliveryError
from run_agent import AIAgent

PATHS = ("_execute_tool_calls_sequential", "_execute_tool_calls_concurrent")
COMMANDS = ("printf synthetic-a", "printf synthetic-b", "printf synthetic-c")
PLUGIN_MESSAGE = "blocked by synthetic policy"


def _tool_defs(*names):
    return [{"type": "function", "function": {
        "name": n, "description": f"{n} tool", "parameters": {"type": "object", "properties": {}}}}
        for n in names]


def _make_agent(**callbacks):
    with (
        patch("run_agent.get_tool_definitions", return_value=_tool_defs("terminal")),
        patch("run_agent.check_toolset_requirements", return_value={}),
        patch("run_agent.OpenAI"),
    ):
        agent = AIAgent(
            api_key="test-key-1234567890",
            base_url="https://openrouter.ai/api/v1",
            quiet_mode=True,
            tool_delay=0,
            skip_context_files=True,
            skip_memory=True,
            **callbacks,
        )
    agent.client = MagicMock()
    return agent


class _Run:
    """Real agent with recording callbacks and mocked tool execution."""

    def __init__(self, monkeypatch, *, blocked_callback=True):
        self.events = []
        self.executions = []
        self._lock = threading.Lock()
        callbacks = dict(
            tool_start_callback=self._start,
            tool_complete_callback=self._complete,
        )
        if blocked_callback:
            callbacks["tool_blocked_callback"] = self._blocked
        self.agent = _make_agent(**callbacks)
        self.agent._invoke_tool = self._execute_concurrent
        monkeypatch.setattr(run_agent, "handle_function_call", self._execute_sequential)

    def _record(self, item):
        with self._lock:
            self.events.append(item)

    def _start(self, tool_call_id, name, args, *, attempt=None):
        self._record(("start", tool_call_id, args["command"], attempt))

    def _complete(self, tool_call_id, name, args, result, *, attempt=None):
        self._record(("complete", tool_call_id, args["command"], attempt))

    def _blocked(self, tool_call_id, name, args):
        self._record(("blocked", tool_call_id, args["command"]))

    def _execute(self, args):
        with self._lock:
            self.executions.append(args["command"])
        return json.dumps({"output": "synthetic", "exit_code": 0})

    def _execute_concurrent(self, name, args, task_id, tool_call_id, **_kwargs):
        return self._execute(args)

    def _execute_sequential(self, name, args, task_id, **_kwargs):
        return self._execute(args)

    def run(self, path, calls):
        message = SimpleNamespace(content="", tool_calls=[
            SimpleNamespace(id=call_id, function=SimpleNamespace(
                name="terminal", arguments=json.dumps({"command": command})))
            for call_id, command in calls])
        messages = []
        getattr(self.agent, path)(message, messages, "synthetic-task")
        return messages

    def dispositions(self):
        return [(kind, call_id, command) for kind, call_id, command, *_ in self.events
                if kind in ("start", "blocked")]


def _calls():
    return [(f"call-{i}", command) for i, command in enumerate(COMMANDS)]


def _block_by_plugin(monkeypatch, blocked):
    import hermes_cli.plugins as plugins
    monkeypatch.setattr(
        plugins, "get_pre_tool_call_block_message",
        lambda name, args, task_id="": PLUGIN_MESSAGE if args.get("command") in blocked else None)


class _BlockingGuardrails(ToolCallGuardrailController):
    def __init__(self, blocked):
        super().__init__()
        self.blocked = blocked
        self.checked = []

    def before_call(self, tool_name, args):
        self.checked.append(args.get("command"))
        if args.get("command") in self.blocked:
            return ToolGuardrailDecision(action="block", code="synthetic_block",
                                         message="synthetic guardrail block", tool_name=tool_name)
        return super().before_call(tool_name, args)


def _expected(position, outcome):
    return [(outcome if i == position else "start", f"call-{i}", command)
            for i, command in enumerate(COMMANDS)]


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("position", [0, 1, 2], ids=["first", "middle", "last"])
def test_sli_1_plugin_block_notification_preserves_batch_order(monkeypatch, path, position):
    """A plugin block must consume its slot in batch order, or a survivor adopts it."""
    _block_by_plugin(monkeypatch, {COMMANDS[position]})
    run = _Run(monkeypatch)
    messages = run.run(path, _calls())
    assert run.dispositions() == _expected(position, "blocked")
    assert sorted(run.executions) == sorted(c for i, c in enumerate(COMMANDS) if i != position)
    assert not [e for e in run.events if e[1] == f"call-{position}" and e[0] != "blocked"]
    assert [m["tool_call_id"] for m in messages] == ["call-0", "call-1", "call-2"]
    assert messages[position]["content"] == json.dumps({"error": PLUGIN_MESSAGE}, ensure_ascii=False)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("position", [0, 1, 2], ids=["first", "middle", "last"])
def test_sli_1_guardrail_block_notification_preserves_batch_order(monkeypatch, path, position):
    """Guardrail blocks must not bypass slot pairing, and policy is checked once."""
    _block_by_plugin(monkeypatch, set())
    run = _Run(monkeypatch)
    guardrails = _BlockingGuardrails({COMMANDS[position]})
    run.agent._tool_guardrails = guardrails
    messages = run.run(path, _calls())
    assert run.dispositions() == _expected(position, "blocked")
    assert guardrails.checked.count(COMMANDS[position]) == 1
    assert sorted(run.executions) == sorted(c for i, c in enumerate(COMMANDS) if i != position)
    assert not [e for e in run.events if e[1] == f"call-{position}" and e[0] != "blocked"]
    decision = ToolGuardrailDecision(action="block", code="synthetic_block",
                                     message="synthetic guardrail block", tool_name="terminal")
    assert [m["tool_call_id"] for m in messages] == ["call-0", "call-1", "call-2"]
    assert messages[position]["content"] == run.agent._guardrail_block_result(decision)


@pytest.mark.parametrize("path", PATHS)
def test_sli_1_all_blocked_calls_notify_without_execution(monkeypatch, path):
    """Every blocked slot must be consumed even though no call starts."""
    _block_by_plugin(monkeypatch, set(COMMANDS))
    run = _Run(monkeypatch)
    messages = run.run(path, _calls())
    assert run.events == [("blocked", f"call-{i}", c) for i, c in enumerate(COMMANDS)]
    assert run.executions == []
    assert [m["content"] for m in messages] == [json.dumps({"error": PLUGIN_MESSAGE})] * 3


@pytest.mark.parametrize("path", PATHS)
def test_sli_1_repeated_call_ids_do_not_merge_block_notifications(monkeypatch, path):
    """Notifications follow calls, not ID keys; a repeated ID still has two slots."""
    _block_by_plugin(monkeypatch, {COMMANDS[0]})
    run = _Run(monkeypatch)
    run.run(path, [("same-id", COMMANDS[0]), ("same-id", COMMANDS[1])])
    assert run.dispositions() == [("blocked", "same-id", COMMANDS[0]),
                                  ("start", "same-id", COMMANDS[1])]
    assert run.executions == [COMMANDS[1]]


@pytest.mark.parametrize("path", PATHS)
def test_sli_1_unset_callback_keeps_policy_results_and_attempt_tokens(monkeypatch, path):
    """The blocked observer is optional; without it, execution must not change."""
    _block_by_plugin(monkeypatch, {COMMANDS[1]})
    # Each run patches the sequential tool entry, so run them one after the other.
    observed = _Run(monkeypatch)
    observed_messages = observed.run(path, _calls())
    unset = _Run(monkeypatch, blocked_callback=False)
    assert unset.agent.tool_blocked_callback is None
    unset_messages = unset.run(path, _calls())
    assert unset_messages == observed_messages
    assert sorted(unset.executions) == sorted(observed.executions) == sorted([COMMANDS[0], COMMANDS[2]])
    starts = [e for e in unset.events if e[0] == "start"]
    completes = [e for e in unset.events if e[0] == "complete"]
    assert [e[1] for e in starts] == ["call-0", "call-2"]
    assert all(e[3] for e in starts) and starts[0][3] != starts[1][3]
    assert sorted((e[1], e[3]) for e in starts) == sorted((e[1], e[3]) for e in completes)


@pytest.mark.parametrize("path", PATHS)
def test_sli_1_required_block_delivery_failure_stops_later_starts(monkeypatch, caplog, path):
    """A lost blocked event must stop the batch; a later start would pair the wrong slot."""
    _block_by_plugin(monkeypatch, {COMMANDS[1]})
    run = _Run(monkeypatch)

    def fail(tool_call_id, name, args):
        run._record(("blocked", tool_call_id, args["command"]))
        raise StreamDeliveryError("projection")

    run.agent.tool_blocked_callback = fail
    with caplog.at_level(logging.ERROR, logger="run_agent"), pytest.raises(StreamDeliveryError):
        run.run(path, _calls())
    assert run.dispositions() == [("start", "call-0", COMMANDS[0]), ("blocked", "call-1", COMMANDS[1])]
    assert run.agent._interrupt_requested
    failures = [r for r in caplog.records if r.getMessage() == "Stream callback failed"]
    assert len(failures) == 1 and failures[0].exc_info is not None
    # Sequential ran A before B and must not replay it; concurrent workers never launched.
    expected = [COMMANDS[0]] if path == "_execute_tool_calls_sequential" else []
    assert run.executions == expected


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("position", [0, 1, 2], ids=["first", "middle", "last"])
@pytest.mark.parametrize("policy", ["plugin", "guardrail"])
def test_sli_delivery_failure_repairs_history_before_next_request(monkeypatch, path, position, policy):
    """A lost blocked notice must stop execution without poisoning the next provider request."""
    blocked = {COMMANDS[position]}
    _block_by_plugin(monkeypatch, blocked if policy == "plugin" else set())
    run = _Run(monkeypatch)
    agent = run.agent
    if policy == "guardrail":
        agent._tool_guardrails = _BlockingGuardrails(blocked)
    monkeypatch.setattr(run_agent, "_should_parallelize_tool_batch",
                        lambda calls: path == "_execute_tool_calls_concurrent")
    agent._cached_system_prompt = "Synthetic system prompt."
    agent._disable_streaming = True
    agent._use_prompt_caching = False
    agent.compression_enabled = False

    def fail(tool_call_id, name, args):
        run._record(("blocked", tool_call_id, args["command"]))
        raise StreamDeliveryError("projection")

    agent.tool_blocked_callback = fail
    calls = [SimpleNamespace(id=call_id, type="function", function=SimpleNamespace(
        name="terminal", arguments=json.dumps({"command": command})))
        for call_id, command in _calls()]
    responses = iter([
        SimpleNamespace(choices=[SimpleNamespace(finish_reason="tool_calls",
            message=SimpleNamespace(content="", tool_calls=calls))], usage=None),
        SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop",
            message=SimpleNamespace(content="synthetic continuation", tool_calls=None))], usage=None),
    ])
    requests = []

    def create(**kwargs):
        requests.append(deepcopy(kwargs["messages"]))
        # Model a strict provider: every call needs exactly one contiguous result.
        pending = set()
        for message in requests[-1]:
            if message["role"] == "tool":
                assert message["tool_call_id"] in pending
                pending.remove(message["tool_call_id"])
            else:
                assert not pending
                pending = {call["id"] for call in message.get("tool_calls", [])}
        assert not pending
        return next(responses)

    agent.client.chat.completions.create.side_effect = create
    persisted = []
    with (
        patch.object(agent, "_persist_session", side_effect=lambda messages, history: persisted.append(deepcopy(messages))),
        patch.object(agent, "_save_trajectory"),
        patch.object(agent, "_cleanup_task_resources"),
    ):
        result = agent.run_conversation("synthetic first request")
        assert result["interrupted"] and result["turn_exit_reason"] == "interrupted"
        assert len(requests) == 1
        assert not agent._interrupt_requested
        messages = result["messages"]
        results = [message for message in messages if message["role"] == "tool"]
        assert [message["tool_call_id"] for message in results] == [call_id for call_id, _ in _calls()]
        completed = position if path == "_execute_tool_calls_sequential" else 0
        assert run.executions == list(COMMANDS[:completed])
        for index, message in enumerate(results):
            if index < completed:
                assert json.loads(message["content"])["output"] == "synthetic"
            else:
                assert "Error executing tool:" in message["content"]
        assert persisted[-1] == messages
        assert run.dispositions() == [
            ("blocked" if index == position else "start", f"call-{index}", command)
            for index, command in enumerate(COMMANDS[:position + 1])]
        resumed = agent.run_conversation("synthetic next request", conversation_history=messages)

    assert len(requests) == 2
    wire_fields = ("role", "name", "content", "tool_call_id")
    assert [message for message in requests[-1] if message["role"] == "tool"] == [
        {key: message[key] for key in wire_fields} for message in results]
    assert resumed["final_response"] == "synthetic continuation"
    assert resumed["completed"] and not resumed["interrupted"]
    assert run.executions == list(COMMANDS[:completed])


@pytest.mark.parametrize("path", PATHS)
def test_sli_1_interrupt_skips_and_retries_are_not_policy_blocks(monkeypatch, path):
    """Only policy blocks consume a slot; interrupt skips and retries never do."""
    _block_by_plugin(monkeypatch, set(COMMANDS))
    run = _Run(monkeypatch)
    run.agent._interrupt_requested = True
    messages = run.run(path, _calls())
    assert run.events == [] and run.executions == []
    assert len(messages) == 3
    run.agent._interrupt_requested = False
    run.agent.retry_tool("terminal", {"command": COMMANDS[0]}, "call-0", "synthetic-attempt",
                         task_id="synthetic-task")
    assert [e[0] for e in run.events] == ["start", "complete"]


def test_sli_1_callback_wiring_preserves_existing_callers():
    """Positional callers keep working; the new observer defaults to None."""
    from agent.agent_init import init_agent
    params = list(inspect.signature(AIAgent.__init__).parameters.values())
    assert params[-2].name == "tool_blocked_callback" and params[-2].default is None
    assert params[-1].name == "tool_response_callback" and params[-1].default is None
    init_param = inspect.signature(init_agent).parameters["tool_blocked_callback"]
    assert init_param.default is None
    assert _make_agent().tool_blocked_callback is None

    def observer(tool_call_id, name, args):
        return None

    assert _make_agent(tool_blocked_callback=observer).tool_blocked_callback is observer
