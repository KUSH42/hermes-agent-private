"""CTC-1/CTC-2: reasoning choices must reach opted-in custom requests only."""

import copy
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from agent.agent_runtime_helpers import (
    refresh_config_thinking_style, restore_primary_runtime, switch_model,
    try_recover_primary_transport,
)
from agent.chat_completion_helpers import build_api_kwargs, try_activate_fallback
from agent.transports.custom_thinking import qwen_chat_template_extras
from agent.transports.chat_completions import ChatCompletionsTransport
from hermes_cli.config import (
    DEFAULT_CUSTOM_PROVIDER_THINKING_STYLE as OLLAMA,
    QWEN_CHAT_TEMPLATE_THINKING_STYLE as QWEN,
    get_custom_provider_thinking_style,
)
from providers import get_provider_profile
from tests.agent.test_custom_request_params import MODEL, MSGS, URL, _agent


def _providers(style=QWEN, model=MODEL):
    return [{"name": "example", "base_url": URL, "models": {model: {"thinking_style": style}}}]


@pytest.fixture(autouse=True)
def synthetic_config(monkeypatch):
    """Lifecycle tests must not depend on machine provider settings."""
    monkeypatch.setattr("hermes_cli.config.load_config", lambda: {
        "custom_providers": _providers(),
    })


def _runtime_agent():
    agent = MagicMock()
    agent.model = MODEL
    agent.provider = "custom"
    agent.base_url = URL
    agent.api_mode = "chat_completions"
    agent.api_key = "synthetic-key"
    agent._config_thinking_style = QWEN
    agent._config_request_params = {}
    agent._client_kwargs = {}
    agent._transport_cache = {}
    agent._fallback_activated = False
    agent._fallback_index = 0
    agent._fallback_chain = []
    agent._rate_limited_until = 0
    agent.log_prefix = ""
    agent.context_compressor = None
    agent._is_openrouter_url.return_value = False
    agent._is_azure_openai_url.return_value = False
    agent._is_direct_openai_url.return_value = False
    agent._provider_model_requires_responses_api.return_value = False
    agent._anthropic_prompt_cache_policy.return_value = (False, False)
    agent._primary_runtime = {
        "model": MODEL, "provider": "custom", "base_url": URL,
        "api_mode": "chat_completions", "api_key": "synthetic-key",
        "client_kwargs": {}, "use_prompt_caching": False,
        "compressor_model": MODEL, "compressor_context_length": 4096,
        "compressor_base_url": URL, "compressor_api_key": "synthetic-key",
        "compressor_provider": "custom",
    }
    return agent


def _build(reasoning, *, profile=True, overrides=None, style=QWEN, eligible=True):
    return ChatCompletionsTransport().build_kwargs(
        model=MODEL, messages=MSGS, reasoning_config=reasoning,
        provider_profile=get_provider_profile("custom") if profile else None,
        thinking_style=style, custom_thinking_eligible=eligible,
        request_overrides=overrides, ollama_num_ctx=4096,
    )


class TestThinkingStyleLookup:
    def test_style_lookup_matches_shared_provider_rules(self, caplog):
        """Both config shapes must opt in the same exact model and URL."""
        assert OLLAMA == "ollama" and QWEN == "qwen_chat_template"
        for config in [
            {"custom_providers": _providers()},
            {"providers": {"example": _providers()[0]}},
        ]:
            assert get_custom_provider_thinking_style(MODEL, URL + "/", config=config) == QWEN
            for model, url in [("", URL), (MODEL, ""), ("other", URL), (MODEL.upper(), URL), (MODEL, URL + "/other")]:
                assert get_custom_provider_thinking_style(model, url, config=config) == OLLAMA
        for providers in [[], [{"base_url": URL}], [{"base_url": URL, "models": []}]]:
            assert get_custom_provider_thinking_style(MODEL, URL, providers) == OLLAMA
        assert not caplog.records

    @pytest.mark.parametrize("invalid", [None, False, 1, [], {}, "QWEN_CHAT_TEMPLATE", " qwen_chat_template "])
    def test_style_lookup_invalid_entries_warn_and_try_later(self, invalid, caplog):
        """Invalid or omitted styles must not hide a later explicit opt-in."""
        providers = [
            {"base_url": URL, "models": {MODEL: {}}},
            *_providers(invalid), *_providers(), *_providers(OLLAMA),
        ]
        with caplog.at_level(logging.WARNING):
            assert get_custom_provider_thinking_style(MODEL, URL, providers) == QWEN
        assert len(caplog.records) == 1
        assert MODEL in caplog.text and "thinking_style" in caplog.text
        assert get_custom_provider_thinking_style(MODEL, URL, _providers(OLLAMA) + _providers()) == OLLAMA

    def test_style_lookup_failure_preserves_ollama_default(self, caplog):
        """Config failures must retain the default and expose a traceback."""
        with patch("hermes_cli.config.get_compatible_custom_providers", side_effect=RuntimeError("synthetic failure")):
            assert get_custom_provider_thinking_style(MODEL, URL) == OLLAMA
        assert caplog.records[-1].exc_info

    def test_init_style_uses_resolved_fallback_model(self):
        """Startup fallback must use the final model rather than primary tuning."""
        from run_agent import AIAgent

        client = SimpleNamespace(api_key="synthetic-key", base_url=URL)
        with (
            patch("agent.auxiliary_client.resolve_provider_client", side_effect=[(None, None), (client, MODEL)]),
            patch("run_agent.get_tool_definitions", return_value=[]),
            patch("run_agent.check_toolset_requirements", return_value={}),
            patch("run_agent.OpenAI"),
        ):
            agent = AIAgent(
                provider="alibaba-coding-plan", model="primary-model",
                fallback_model={"provider": "custom", "model": MODEL},
                quiet_mode=True, skip_context_files=True, skip_memory=True,
            )
        assert agent.model == MODEL and agent.base_url == URL
        assert agent._config_thinking_style == QWEN

    def test_switch_model_refreshes_style_to_stop_old_mapping(self):
        """A model without opt-in must stop using the previous model's mapping."""
        agent = _runtime_agent()
        with patch("hermes_cli.timeouts.get_provider_request_timeout", return_value=None):
            switch_model(agent, "other", "custom", base_url=URL, api_mode="chat_completions")
        assert agent.model == "other" and agent._config_thinking_style == OLLAMA

    def test_fallback_refreshes_style_for_new_model(self):
        """Fallback must clear the primary model's dynamic template choice."""
        agent = _runtime_agent()
        agent._fallback_chain = [{"provider": "custom", "model": "other", "base_url": URL}]
        client = SimpleNamespace(api_key="synthetic-key", base_url=URL)
        with (
            patch("agent.auxiliary_client.resolve_provider_client", return_value=(client, "other")),
            patch("agent.chat_completion_helpers.get_provider_request_timeout", return_value=None),
        ):
            assert try_activate_fallback(agent)
        assert agent.model == "other" and agent._config_thinking_style == OLLAMA

    def test_restore_refreshes_primary_style(self):
        """A new turn must restore the primary model's template control."""
        agent = _runtime_agent()
        agent._fallback_activated = True
        agent.model = "other"
        agent._config_thinking_style = OLLAMA
        agent.context_compressor = MagicMock()
        assert restore_primary_runtime(agent)
        assert agent.model == MODEL and agent._config_thinking_style == QWEN

    def test_transport_recovery_refreshes_style(self):
        """Rebuilt primary transport must use the recovered model's opt-in."""
        agent = _runtime_agent()
        agent.model = "other"
        agent._config_thinking_style = OLLAMA
        error = type("ReadTimeout", (Exception,), {})()
        with patch("agent.agent_runtime_helpers.time.sleep"):
            assert try_recover_primary_transport(agent, error, retry_count=2, max_retries=2)
        assert agent.model == MODEL and agent._config_thinking_style == QWEN

    def test_refresh_style_loads_live_config_once(self, caplog):
        """Refresh must read live config once and safely clear stale state."""
        agent = _runtime_agent()
        with patch("hermes_cli.config.get_compatible_custom_providers", return_value=_providers()) as load:
            refresh_config_thinking_style(agent)
            load.assert_called_once_with(None)
            assert agent._config_thinking_style == QWEN
            refresh_config_thinking_style(agent, custom_providers=_providers(OLLAMA))
            assert load.call_count == 1
            assert agent._config_thinking_style == OLLAMA
        with patch("hermes_cli.config.get_custom_provider_thinking_style", side_effect=RuntimeError("synthetic failure")):
            refresh_config_thinking_style(agent)
        assert agent._config_thinking_style == OLLAMA
        assert caplog.records[-1].exc_info


class TestQwenTemplateMapping:
    @pytest.mark.parametrize("reasoning", [{"enabled": False, "effort": "high"}, {"effort": "none"}, {"enabled": True, "effort": " NONE "}])
    def test_disable_wins_over_conflicting_effort(self, reasoning):
        """An explicit disable must beat a contradictory effort choice."""
        assert qwen_chat_template_extras(reasoning, include_effort=True) == (
            {"chat_template_kwargs": {"enable_thinking": False}}, {},
        )

    @pytest.mark.parametrize("effort", ["minimal", "low", "medium", "high", "xhigh", " HIGH "])
    def test_supported_effort_reenables_template_thinking(self, effort):
        """Selecting effort after disable must enable the template again."""
        assert qwen_chat_template_extras({"effort": effort}) == (
            {"chat_template_kwargs": {"enable_thinking": True}}, {},
        )

    @pytest.mark.parametrize("reasoning, expected", [
        (None, None), ([], None), ("high", None), ({}, None),
        ({"effort": "unknown"}, None), ({"effort": 1}, None),
        ({"enabled": 1}, None), ({"effort": []}, None),
        ({"enabled": True}, True), ({"enabled": True, "effort": "unknown"}, True),
    ])
    @pytest.mark.parametrize("profile", [True, False])
    def test_unset_or_unknown_reasoning_preserves_defaults(self, reasoning, expected, profile):
        """Missing choices must preserve caller template and effort defaults."""
        original = copy.deepcopy(reasoning)
        out = _build(reasoning, profile=profile, overrides={
            "reasoning_effort": "high", "extra_body": {"chat_template_kwargs": "caller-value"},
        })
        template = out["extra_body"]["chat_template_kwargs"]
        assert template == ("caller-value" if expected is None else {"enable_thinking": expected})
        assert out["reasoning_effort"] == "high"
        assert reasoning == original

    @pytest.mark.parametrize("profile", [True, False])
    def test_qwen_style_omits_ollama_think_and_keeps_context(self, profile):
        """Qwen controls must preserve only the profile's existing context option."""
        out = _build({"enabled": False}, profile=profile)
        assert "think" not in out["extra_body"]
        assert out["extra_body"].get("options") == ({"num_ctx": 4096} if profile else None)
        explicit = _build({"enabled": False}, profile=profile, overrides={"extra_body": {"think": "caller-value"}})
        assert explicit["extra_body"]["think"] == "caller-value"

    def test_ollama_and_non_custom_behavior_stays_unchanged(self):
        """Default and unrelated providers must retain their previous request shape."""
        for provider in ["custom", *get_provider_profile("custom").aliases]:
            agent = _agent(provider, {})
            agent.reasoning_config = {"enabled": False}
            out = build_api_kwargs(agent, MSGS)
            assert out["extra_body"]["think"] is False
            assert "chat_template_kwargs" not in out["extra_body"]
        agent = _agent("nvidia", {})
        agent.reasoning_config = {"enabled": False}
        before = build_api_kwargs(agent, MSGS)
        agent._config_thinking_style = QWEN
        assert build_api_kwargs(agent, MSGS) == before
        for profile in [True, False]:
            out = _build({"enabled": False}, profile=profile, eligible=False)
            assert "chat_template_kwargs" not in out.get("extra_body", {})

    @pytest.mark.parametrize("profile", [True, False])
    @pytest.mark.parametrize("per_turn", [None, {"preserve_thinking": False, "enable_thinking": False}, "malformed"])
    def test_dynamic_template_overlay_preserves_surviving_static_keys(self, profile, per_turn):
        """Dynamic enable must win without mutating inputs or restoring replaced keys."""
        params = {"extra_body": {"top_k": 20, "chat_template_kwargs": {
            "preserve_thinking": False, "enable_thinking": False, "static_only": True,
        }}}
        overrides = None if per_turn is None else {"extra_body": {"chat_template_kwargs": per_turn}}
        agent = _agent("custom" if profile else "custom:example", params, overrides)
        agent._config_thinking_style = QWEN
        agent.reasoning_config = {"effort": "high"}
        original = copy.deepcopy((params, overrides, agent.reasoning_config))
        out = build_api_kwargs(agent, MSGS)
        template = out["extra_body"]["chat_template_kwargs"]
        assert template["enable_thinking"] is True
        assert out["extra_body"]["top_k"] == 20
        if per_turn != "malformed":
            assert template["preserve_thinking"] is False
        assert ("static_only" in template) is (per_turn is None)
        assert (params, overrides, agent.reasoning_config) == original

    def test_real_agent_build_forwards_named_custom_style(self):
        """Real assembly must include named custom providers and registered aliases."""
        for provider in ["custom:example-local", "custom", *get_provider_profile("custom").aliases]:
            agent = _agent(provider, {})
            agent._config_thinking_style = QWEN
            agent.reasoning_config = {"effort": "high"}
            out = build_api_kwargs(agent, MSGS)
            assert out["extra_body"]["chat_template_kwargs"]["enable_thinking"] is True
            del agent._config_thinking_style
            assert "chat_template_kwargs" not in build_api_kwargs(agent, MSGS).get("extra_body", {})
        for mode in ["codex_responses", "bedrock_converse", "anthropic_messages"]:
            agent = _agent("custom", {}, api_mode=mode)
            agent._config_thinking_style = QWEN
            agent._get_transport = lambda: SimpleNamespace(build_kwargs=lambda **kw: kw)
            agent._base_url_hostname = "example.invalid"
            agent._prepare_anthropic_messages_for_api = lambda m: m
            agent._is_anthropic_oauth = False
            agent._anthropic_preserve_dots = lambda: False
            out = build_api_kwargs(agent, MSGS)
            assert "thinking_style" not in out and "custom_thinking_eligible" not in out


class TestReasoningEffortField:
    @pytest.mark.parametrize("effort", ["minimal", "low"])
    @pytest.mark.parametrize("profile", [True, False])
    def test_effort_low_and_minimal_map_to_low(self, effort, profile):
        """Both small effort choices must use the verified low server value."""
        assert _build({"effort": effort}, profile=profile)["reasoning_effort"] == "low"

    @pytest.mark.parametrize("profile", [True, False])
    def test_effort_medium_reaches_server_kwargs(self, profile):
        """Medium must reach final request kwargs on both transports."""
        assert _build({"effort": "medium"}, profile=profile)["reasoning_effort"] == "medium"

    @pytest.mark.parametrize("effort", ["high", "xhigh"])
    @pytest.mark.parametrize("profile", [True, False])
    def test_effort_high_and_xhigh_map_to_high(self, effort, profile):
        """Both large effort choices must use the verified high server value."""
        assert _build({"effort": effort}, profile=profile)["reasoning_effort"] == "high"

    @pytest.mark.parametrize("reasoning", [{"effort": "none"}, {"enabled": False, "effort": "high"}])
    @pytest.mark.parametrize("profile", [True, False])
    def test_disabled_thinking_removes_conflicting_effort(self, reasoning, profile):
        """Disabled thinking must remove a contradictory per-turn effort."""
        out = _build(reasoning, profile=profile, overrides={"reasoning_effort": "high"})
        assert "reasoning_effort" not in out

    def test_effort_mapping_excludes_ollama_and_other_providers(self):
        """Opt-in effort must not change unrelated provider request contracts."""
        for style, eligible in [(OLLAMA, True), (QWEN, False)]:
            for profile in [True, False]:
                assert "reasoning_effort" not in _build({"effort": "high"}, profile=profile, style=style, eligible=eligible)
        agent = _agent("nvidia", {})
        agent._config_thinking_style = QWEN
        agent.reasoning_config = {"effort": "high"}
        assert "reasoning_effort" not in build_api_kwargs(agent, MSGS)

    @pytest.mark.parametrize("provider", ["custom", "custom:example-local"])
    @pytest.mark.parametrize("reasoning, expected", [({"effort": "low"}, "low"), ({}, "high"), ({"effort": "unknown"}, "high")])
    def test_real_agent_build_dynamic_effort_wins(self, provider, reasoning, expected):
        """Dynamic effort must beat overrides while unset choices preserve them."""
        overrides = {"reasoning_effort": "high"}
        agent = _agent(provider, {}, overrides)
        agent._config_thinking_style = QWEN
        agent.reasoning_config = reasoning
        out = build_api_kwargs(agent, MSGS)
        assert out["reasoning_effort"] == expected
        assert overrides == {"reasoning_effort": "high"}
