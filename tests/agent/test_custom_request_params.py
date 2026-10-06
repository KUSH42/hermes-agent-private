"""Per-model ``request_params`` for custom providers (spec 2026-10-06 CRP-1..4).

No existing fixture in tests/agent feeds ``build_api_kwargs``, so ``_agent``
below is a stub.  Attributes read by ``build_api_kwargs`` (found by running
until no AttributeError remained): tools, api_mode, provider, model, base_url,
_base_url_lower, max_tokens, reasoning_config, request_overrides,
providers_allowed/ignored/order, provider_sort, provider_require_parameters,
provider_data_collection, session_id, _ollama_num_ctx,
openrouter_min_coding_score, plus the methods _get_transport,
_is_qwen_portal, _is_openrouter_url, _resolved_api_call_timeout,
_prepare_messages_for_non_vision_model, _max_tokens_param,
_supports_reasoning_extra_body, _github_models_reasoning_extra_body,
_lmstudio_reasoning_options_cached; the Codex path also reads
_base_url_hostname.
"""

import logging
import math
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agent.chat_completion_helpers import _effective_request_overrides, build_api_kwargs
from agent.transports import get_transport
from hermes_cli.config import (
    get_custom_provider_context_length,
    get_custom_provider_request_params,
)

URL = "https://pod.example.com/v1"
MODEL = "qwen3.8-27b"


def _cfg(params, url=URL, model=MODEL, **extra):
    return [{"name": "pod", "base_url": url, "models": {model: {**extra, "request_params": params}}}]


class TestRequestParamsLookup:
    def test_context_length_lookup_unchanged_after_extraction(self):
        cps = [
            {"base_url": URL + "/", "models": {MODEL: {"context_length": 4096}}},
            {"base_url": "https://other/v1", "models": {MODEL: {"context_length": 1}}},
        ]
        # Guards against the shared generator changing the match rule.
        assert get_custom_provider_context_length(MODEL, URL, custom_providers=cps) == 4096
        assert get_custom_provider_context_length(MODEL, "https://nope/v1", custom_providers=cps) is None
        bad = [{"base_url": URL, "models": {MODEL: {"context_length": "x"}}}]
        assert get_custom_provider_context_length(MODEL, URL, custom_providers=bad) is None
        zero = [{"base_url": URL, "models": {MODEL: {"context_length": 0}}}]
        assert get_custom_provider_context_length(MODEL, URL, custom_providers=zero) is None
        assert get_custom_provider_context_length("", URL, custom_providers=cps) is None

    @pytest.mark.parametrize(
        "cps, warns",
        [
            (_cfg({"chat_template_kwargs": "x", "top_p": 0.9}), True),
            (_cfg("nope"), True),
            (_cfg({"top_p": float("nan")}), True),
            (_cfg({"top_p": float("inf")}), True),
            ([{"base_url": URL}], False),
            ([{"base_url": URL, "models": {MODEL: "str"}}], False),
        ],
    )
    def test_request_params_invalid_values_dropped_with_warning(self, cps, warns, caplog):
        # Invalid values must never reach the server; only the matched model warns.
        with caplog.at_level(logging.WARNING, logger="hermes_cli.config"):
            res = get_custom_provider_request_params(MODEL, URL, custom_providers=cps)
        assert "chat_template_kwargs" not in res.get("extra_body", {})
        assert "nan" not in str(res) and "inf" not in str(res)
        assert bool(caplog.records) is warns

    def test_request_params_other_model_invalid_entry_no_warning(self, caplog):
        # A broken entry for another model on the same base_url is not our business.
        cps = [{"base_url": URL, "models": {"other": {"request_params": "bad"}, MODEL: {"request_params": {"top_p": 0.9}}}}]
        with caplog.at_level(logging.WARNING, logger="hermes_cli.config"):
            res = get_custom_provider_request_params(MODEL, URL, custom_providers=cps)
        assert res == {"top_p": 0.9}
        assert not caplog.records

    def test_request_params_first_entry_with_key_wins(self):
        # An earlier entry without the key must not hide a later one that has it.
        cps = [
            {"base_url": URL, "models": {MODEL: {"context_length": 1}}},
            {"base_url": URL, "models": {MODEL: {"request_params": {"top_p": 0.5}}}},
            {"base_url": URL, "models": {MODEL: {"request_params": {"top_p": 0.1}}}},
        ]
        assert get_custom_provider_request_params(MODEL, URL, custom_providers=cps) == {"top_p": 0.5}

    def test_request_params_split_top_level_and_extra_body(self):
        # The OpenAI SDK breaks on unknown top-level kwargs, so top_k must nest.
        res = get_custom_provider_request_params(
            MODEL, URL, custom_providers=_cfg({"top_p": 0.95, "top_k": 20, "chat_template_kwargs": {"a": 1}})
        )
        assert res == {"top_p": 0.95, "extra_body": {"top_k": 20, "chat_template_kwargs": {"a": 1}}}

    def test_request_params_match_ignores_trailing_slash(self):
        # Same match rule as context_length; a mismatch would silently drop tuning.
        assert get_custom_provider_request_params(MODEL, URL + "/", custom_providers=_cfg({"top_p": 0.5})) == {"top_p": 0.5}

    def test_request_params_unknown_key_dropped_with_warning(self, caplog):
        # A typo must be visible in the log and not be sent.
        with caplog.at_level(logging.WARNING, logger="hermes_cli.config"):
            res = get_custom_provider_request_params(MODEL, URL, custom_providers=_cfg({"top_pp": 0.5}))
        assert res == {}
        assert "top_pp" in caplog.text

    def test_request_params_bool_rejected(self):
        # True is an int in Python and would be sent as 1.
        assert get_custom_provider_request_params(MODEL, URL, custom_providers=_cfg({"top_p": True, "top_k": False})) == {}

    def test_request_params_both_config_shapes(self):
        # providers: and custom_providers: must give equal results.
        params = {"top_p": 0.9, "top_k": 5}
        as_providers = {"providers": {"pod": {"base_url": URL, "models": {MODEL: {"request_params": params}}}}}
        as_custom = {"custom_providers": _cfg(params)}
        a = get_custom_provider_request_params(MODEL, URL, config=as_providers)
        b = get_custom_provider_request_params(MODEL, URL, config=as_custom)
        assert a == b == {"top_p": 0.9, "extra_body": {"top_k": 5}}

    def test_request_params_no_entry_returns_empty(self):
        # Absent config must leave current behavior unchanged.
        assert get_custom_provider_request_params(MODEL, URL, custom_providers=[]) == {}
        assert get_custom_provider_request_params("", URL, custom_providers=[]) == {}


def _stub(**kw):
    base = dict(
        model=MODEL, provider="custom:pod", base_url=URL, _config_request_params={},
        request_overrides=None, _primary_runtime={}, _transport_cache={},
    )
    base.update(kw)
    return SimpleNamespace(**base)


class TestEffectiveOverrides:
    def test_effective_overrides_per_turn_wins_over_config(self):
        # Fast mode is a live user choice and must beat static config.
        a = _stub(_config_request_params={"top_p": 0.9}, request_overrides={"top_p": 0.1})
        assert _effective_request_overrides(a) == {"top_p": 0.1}

    def test_effective_overrides_extra_body_merges_one_level(self):
        # A per-turn extra_body key must not delete top_k.
        a = _stub(
            _config_request_params={"extra_body": {"top_k": 20, "n": {"a": 1}}},
            request_overrides={"extra_body": {"speed": "fast", "n": {"b": 2}}},
        )
        assert _effective_request_overrides(a)["extra_body"] == {"top_k": 20, "speed": "fast", "n": {"b": 2}}

    def test_gateway_reassignment_keeps_config_params(self):
        # gateway/run.py replaces agent.request_overrides after construction.
        a = _stub(_config_request_params={"top_p": 0.9})
        a.request_overrides = {"service_tier": "x"}
        assert _effective_request_overrides(a) == {"top_p": 0.9, "service_tier": "x"}

    def test_switch_model_recomputes_config_params(self):
        # A /model switch to a model without request_params must stop sending old values.
        from agent.agent_runtime_helpers import refresh_config_request_params

        a = _stub(_config_request_params={"top_p": 0.9})
        a.model = "other"
        refresh_config_request_params(a, custom_providers=_cfg({"top_p": 0.9}))
        assert a._config_request_params == {}

    def test_fallback_activation_recomputes_config_params(self):
        # try_activate_fallback must call the refresh after it swaps model/base_url.
        import inspect
        from agent import chat_completion_helpers as cch

        src = inspect.getsource(cch.try_activate_fallback)
        assert src.index("agent.base_url = fb_base_url") < src.index("refresh_config_request_params(agent)")

    def test_try_recover_primary_transport_recomputes_config_params(self):
        # A transport recovery that swaps the model must also swap the tuning.
        import inspect
        from agent import agent_runtime_helpers as arh

        src = inspect.getsource(arh.try_recover_primary_transport)
        assert src.index('agent.base_url = rt["base_url"]') < src.index("refresh_config_request_params(agent)")

    def test_restore_primary_recomputes_config_params(self):
        # After fallback and restore, the primary model's tuning must return.
        import inspect
        from agent import agent_runtime_helpers as arh

        src = inspect.getsource(arh.restore_primary_runtime)
        assert src.index('agent.base_url = rt["base_url"]') < src.index("refresh_config_request_params(agent)")

    def test_refresh_without_custom_providers_loads_config_once(self, caplog):
        # custom_providers=None makes the lookup load config exactly once; failure gives {}.
        from agent.agent_runtime_helpers import refresh_config_request_params

        a = _stub()
        with patch("hermes_cli.config.get_compatible_custom_providers", return_value=_cfg({"top_p": 0.5})) as m:
            refresh_config_request_params(a, custom_providers=None)
        assert m.call_count == 1
        assert a._config_request_params == {"top_p": 0.5}
        with patch(
            "hermes_cli.config.get_custom_provider_request_params", side_effect=RuntimeError("boom")
        ), caplog.at_level(logging.WARNING):
            refresh_config_request_params(a)
        assert a._config_request_params == {}
        assert "refresh failed" in caplog.text

    def test_effective_overrides_tolerates_missing_attribute(self):
        # Agents built before this change have no _config_request_params.
        a = SimpleNamespace(request_overrides=None)
        assert _effective_request_overrides(a) == {}


class TestLegacyExtraBodyMerge:
    @pytest.fixture
    def transport(self):
        import agent.transports.chat_completions  # noqa: F401
        return get_transport("chat_completions")

    def _build(self, transport, overrides, **kw):
        return transport.build_kwargs(
            model="m", messages=[{"role": "user", "content": "hi"}], tools=None,
            request_overrides=overrides, **kw,
        )

    def test_legacy_overrides_extra_body_merges_not_replaces(self, transport):
        # A replaced extra_body would silently drop provider reasoning settings.
        out = self._build(
            transport, {"extra_body": {"top_k": 20}},
            extra_body_additions={"reasoning": {"enabled": True}},
        )
        assert out["extra_body"] == {"reasoning": {"enabled": True}, "top_k": 20}

    def test_legacy_overrides_top_level_keys_still_replace(self, transport):
        # Non-extra_body keys keep their replace semantics.
        out = self._build(transport, {"temperature": 0.3, "service_tier": "x"})
        assert out["temperature"] == 0.3 and out["service_tier"] == "x"

    def test_profile_and_legacy_paths_agree_on_overrides(self, transport):
        # The two paths must not diverge again on override handling.
        from providers import get_provider_profile

        ov = {"top_p": 0.9, "extra_body": {"top_k": 7}}
        legacy = self._build(transport, ov)
        prof = self._build(transport, ov, provider_profile=get_provider_profile("nvidia"))
        assert legacy["top_p"] == prof["top_p"] == 0.9
        assert legacy["extra_body"]["top_k"] == prof["extra_body"]["top_k"] == 7


def _agent(provider, params, overrides=None, api_mode="chat_completions"):
    import agent.transports.chat_completions  # noqa: F401

    a = SimpleNamespace(
        tools=None, api_mode=api_mode, provider=provider, model=MODEL, base_url=URL,
        _base_url_lower=URL.lower(), max_tokens=None, reasoning_config=None,
        request_overrides=overrides, providers_allowed=None, providers_ignored=None,
        providers_order=None, provider_sort=None, provider_require_parameters=False,
        provider_data_collection=None, session_id="s", _ollama_num_ctx=None,
        openrouter_min_coding_score=None, _config_request_params=params,
        _is_qwen_portal=lambda: False, _is_openrouter_url=lambda: False,
        _resolved_api_call_timeout=lambda: 60.0,
        _prepare_messages_for_non_vision_model=lambda m: m,
        _max_tokens_param=lambda n: {"max_tokens": n},
        _supports_reasoning_extra_body=lambda: False,
        _github_models_reasoning_extra_body=lambda: None,
        _lmstudio_reasoning_options_cached=lambda: None,
        _get_transport=lambda: get_transport(
            "codex_responses" if api_mode == "codex_responses" else "chat_completions"
        ),
    )
    return a


MSGS = [{"role": "user", "content": "hi"}]


class TestSamplingEndToEnd:
    @pytest.mark.parametrize("provider", ["custom:runpod-a40", "nvidia"])
    def test_regression_ow1_sampling_reaches_api_kwargs(self, provider):
        # OW-1: configured sampling values never reached the request.
        from providers import get_provider_profile

        params = get_custom_provider_request_params(
            MODEL, URL, custom_providers=_cfg({"top_p": 0.95, "top_k": 20})
        )
        assert (get_provider_profile(provider) is None) == (provider.startswith("custom"))
        kw = build_api_kwargs(_agent(provider, params), MSGS)
        assert kw["top_p"] == 0.95
        assert kw["extra_body"]["top_k"] == 20

    @pytest.mark.parametrize("provider", ["custom:runpod-a40", "nvidia"])
    def test_no_request_params_leaves_kwargs_unchanged(self, provider):
        # Without the block, the request must equal what it was before this spec.
        with_empty = build_api_kwargs(_agent(provider, {}), MSGS)
        no_attr = _agent(provider, {})
        del no_attr._config_request_params
        assert build_api_kwargs(no_attr, MSGS) == with_empty
        assert "top_p" not in with_empty
        assert "top_k" not in with_empty.get("extra_body", {})

    def test_codex_path_ignores_config_request_params(self):
        # Scope guard: Codex must see only the raw per-turn overrides.
        a = _agent("openai-codex", {"top_p": 0.95}, overrides={"service_tier": "x"}, api_mode="codex_responses")
        a._get_transport = lambda: SimpleNamespace(build_kwargs=lambda **kw: kw)
        a._base_url_hostname = "pod.example.com"
        out = build_api_kwargs(a, MSGS)
        assert out["request_overrides"] == {"service_tier": "x"}
