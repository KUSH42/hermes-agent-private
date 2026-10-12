"""Request planning protects extraction work without losing usable source."""

import asyncio
import logging
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from tools import web_tools as web
from agent.error_classifier import ClassifiedError, FailoverReason

pytestmark = pytest.mark.asyncio


def response(text="summary text"):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class APIError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status_code = status
        self.body = {"error": {"message": message}}


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    """No test may probe a real endpoint or read real provider configuration."""
    client = SimpleNamespace(base_url="https://example.com/v1", api_key="synthetic-key")
    resolve = MagicMock(return_value=(client, "synthetic-model", {"synthetic": True}))
    metadata = MagicMock(return_value=web._WEB_SUMMARY_CONTEXT_CEILING)
    config = MagicMock(return_value={"auxiliary": {"web_extract": {"provider": "auto"}}})
    call = AsyncMock(return_value=response())
    sleep = AsyncMock()
    monkeypatch.setattr(web, "_resolve_web_extract_auxiliary", resolve)
    monkeypatch.setattr(web, "get_model_context_length", metadata)
    monkeypatch.setattr(web, "load_config", config)
    monkeypatch.setattr(web, "async_call_llm", call)
    monkeypatch.setattr(web.asyncio, "sleep", sleep)
    return SimpleNamespace(client=client, resolve=resolve, metadata=metadata, config=config, call=call, sleep=sleep)


def assert_guarded_calls(backend, context):
    """Check the actual wire messages and output together against capacity."""
    planning = min(context, web._WEB_SUMMARY_CONTEXT_CEILING)
    margin = max(web._WEB_SUMMARY_MARGIN_MIN,
                 (planning + web._WEB_SUMMARY_MARGIN_DIVISOR - 1) // web._WEB_SUMMARY_MARGIN_DIVISOR)
    for call in backend.call.await_args_list:
        kwargs = call.kwargs
        assert kwargs["model"] == "synthetic-model"
        assert kwargs["max_tokens"] <= min(web._WEB_SUMMARY_OUTPUT_CEILING, planning // 8)
        assert web._estimate_web_summary_request_tokens(kwargs["messages"]) + kwargs["max_tokens"] + margin <= planning
        assert all(isinstance(message["content"], str) for message in kwargs["messages"])


class TestSummaryBudget:
    async def test_short_page_avoids_summary_calls_to_preserve_raw_content(self, backend):
        assert await web.process_content_with_llm("short page") is None
        backend.resolve.assert_not_called()
        backend.metadata.assert_not_called()
        backend.call.assert_not_awaited()

    async def test_refused_page_avoids_summary_calls_to_bound_processing(self, backend):
        result = await web.process_content_with_llm("x" * (web._WEB_SUMMARY_CONTENT_LIMIT + 1))
        assert result.startswith("[Content too large to process: 2.0MB.")
        backend.resolve.assert_not_called()
        backend.metadata.assert_not_called()
        backend.call.assert_not_awaited()

    async def test_output_reservation_prevents_context_overcommit(self, backend):
        for context, requested in [(4096, 100), (4096, 10_000), (32_768, 20_000), (262_144, 20_000)]:
            backend.metadata.return_value = context
            plan = await web._resolve_web_summary_plan(None)
            output, capacity = plan.budget(requested)
            capped = min(context, web._WEB_SUMMARY_CONTEXT_CEILING)
            expected_output = min(requested, web._WEB_SUMMARY_OUTPUT_CEILING, capped // 8)
            expected_margin = max(web._WEB_SUMMARY_MARGIN_MIN,
                                  (capped + web._WEB_SUMMARY_MARGIN_DIVISOR - 1) // web._WEB_SUMMARY_MARGIN_DIVISOR)
            assert output == expected_output
            assert capacity == capped - expected_output - expected_margin
            backend.call.reset_mock()
            assert await web._call_summarizer_llm("source", "", None, max_tokens=requested, plan=plan) == "summary text"
            assert backend.call.await_args.kwargs["max_tokens"] == output
            assert_guarded_calls(backend, context)
        # Public page processing also clips provider output to the owned allowance.
        backend.call.return_value = response("s" * (web._WEB_SUMMARY_FINAL_LIMIT + 1))
        result = await web.process_content_with_llm("x" * 6000)
        assert result[:web._WEB_SUMMARY_FINAL_LIMIT] == "s" * web._WEB_SUMMARY_FINAL_LIMIT
        assert "summary truncated" in result[web._WEB_SUMMARY_FINAL_LIMIT:]

    async def test_full_prompt_accounting_prevents_metadata_overcommit(self, backend):
        result = await web.process_content_with_llm("x" * 6000, "https://example.com/page", "Synthetic title")
        assert result == "summary text"
        messages = backend.call.await_args.kwargs["messages"]
        assert "Synthetic title" in messages[1]["content"]
        assert "https://example.com/page" in messages[1]["content"]
        assert "CONTENT TO PROCESS:" in messages[1]["content"]
        assert web._estimate_web_summary_request_tokens(messages) >= sum(len(m["content"].encode("utf-8")) for m in messages)
        assert web._estimate_web_summary_request_tokens(messages) > 6000
        chunk = web._build_web_summary_messages("x", "Title: synthetic\n", True, "[Processing chunk 1 of 2]")
        assert "Processing chunk 1 of 2" in chunk[1]["content"]
        assert "SECTION CONTENT:" in chunk[1]["content"]
        assert_guarded_calls(backend, backend.metadata.return_value)

    async def test_utf8_allowance_protects_dense_source_content(self, backend, monkeypatch):
        content = "界" * 12_000
        result = await web.process_content_with_llm(content)
        assert result == "summary text"
        assert backend.call.await_count > 2
        assert all("SECTION CONTENT:" in call.kwargs["messages"][1]["content"]
                   for call in backend.call.await_args_list[:-1])
        messages = web._build_web_summary_messages(content, "")
        assert web._estimate_web_summary_request_tokens(messages) > web.estimate_request_tokens_rough(messages)
        assert_guarded_calls(backend, backend.metadata.return_value)
        monkeypatch.setattr(web, "estimate_request_tokens_rough", lambda messages: 999_999)
        assert web._estimate_web_summary_request_tokens([{"content": "x"}]) == 999_999

    async def test_small_model_budget_prevents_using_main_model_capacity(self, backend, monkeypatch):
        custom = [{"name": "synthetic-provider", "models": [{"id": "synthetic-model", "context_length": 4096}]}]
        backend.config.return_value = {
            "model": {"context_length": 1_000_000}, "custom_providers": custom,
            "auxiliary": {"web_extract": {"provider": "synthetic-provider"}},
        }
        backend.metadata.return_value = 4096
        backend.client.api_key = lambda: "synthetic-key"
        threaded = AsyncMock(side_effect=lambda function, *args, **kwargs: function(*args, **kwargs))
        monkeypatch.setattr(web.asyncio, "to_thread", threaded)
        await web.process_content_with_llm("x" * 6000)
        backend.metadata.assert_called_once_with(
            "synthetic-model", base_url=backend.client.base_url, api_key="",
            provider="synthetic-provider", custom_providers=custom,
        )
        threaded.assert_awaited_once()
        assert backend.resolve.call_count == 1
        assert_guarded_calls(backend, 4096)

    async def test_unknown_metadata_ceiling_limits_unverified_capacity(self, backend, caplog):
        backend.metadata.return_value = 262_144
        with caplog.at_level(logging.INFO, logger=web.__name__):
            await web.process_content_with_llm("x" * 40_000)
        assert f"estimated capacity: resolved=262144 planning={web._WEB_SUMMARY_CONTEXT_CEILING}" in caplog.text
        assert backend.metadata.call_count == 1
        assert backend.resolve.call_count == 1
        assert_guarded_calls(backend, 262_144)
        assert backend.metadata.call_args.kwargs["provider"] == ""
        assert backend.metadata.call_args.kwargs["api_key"] == "synthetic-key"

    async def test_invalid_budget_avoids_impossible_provider_request(self, backend, caplog):
        for context in [True, False, 0, -1, None, "4096", 12]:
            backend.metadata.return_value = context
            result = await web.process_content_with_llm("x" * 6000)
            assert result.startswith("x" * web._WEB_SUMMARY_FINAL_LIMIT)
            assert web._web_summary_advice("budget")[1] in result
            backend.call.assert_not_awaited()
        backend.metadata.side_effect = RuntimeError("synthetic metadata failure")
        await web.process_content_with_llm("x" * 6000)
        assert any(record.exc_info and "planning budget" in record.message for record in caplog.records)
        backend.metadata.side_effect = None
        backend.metadata.return_value = web._WEB_SUMMARY_CONTEXT_CEILING
        for title, url in [("t" * 40_000, ""), ("", "https://example.com/" + "u" * 40_000)]:
            result = await web.process_content_with_llm("x" * 6000, url=url, title=title)
            assert web._web_summary_advice("budget")[1] in result
            backend.call.assert_not_awaited()
        # A direct private caller must also pass the guard.
        with pytest.raises(web._WebSummaryFailure):
            await web._call_summarizer_llm("x" * 40_000, "", None)
        backend.call.assert_not_awaited()


class TestSummaryChunks:
    async def test_chunk_partition_preserves_source_without_overbudget_calls(self, backend):
        backend.metadata.return_value = 4096
        content = "abc界🙂\n" * 2500
        plan = await web._resolve_web_summary_plan(None)
        chunks = web._plan_web_summary_chunks(content, "Title: synthetic\n", plan)
        assert "".join(chunks) == content
        assert all(chunks)
        assert len(chunks) > 1
        result = await web.process_content_with_llm(content, title="synthetic")
        assert result == "summary text"
        actual_chunks = []
        for call in backend.call.await_args_list[:-1]:
            message = call.kwargs["messages"][1]["content"]
            actual_chunks.append(message.split("SECTION CONTENT:\n", 1)[1].split("\n\nExtract all important", 1)[0])
        assert "".join(actual_chunks) == content
        assert_guarded_calls(backend, 4096)

    async def test_chunk_limit_prevents_unbounded_small_context_work(self, backend, monkeypatch):
        backend.metadata.return_value = 4096
        monkeypatch.setattr(web, "_WEB_SUMMARY_MAX_CHUNKS", 2)
        result = await web.process_content_with_llm("x" * 20_000)
        backend.call.assert_not_awaited()
        assert result.startswith("x" * web._WEB_SUMMARY_FINAL_LIMIT)
        assert web._web_summary_advice("budget")[1] in result

    async def test_partial_chunk_failure_preserves_usable_sections(self, backend):
        backend.metadata.return_value = 4096
        release = asyncio.Event()
        finished = []
        synthesis = []

        async def call(**kwargs):
            message = kwargs["messages"][1]["content"]
            match = re.search(r"Processing chunk (\d+) of (\d+)", message)
            if not match:
                synthesis.append(message)
                return response("final summary")
            index = int(match[1])
            if index == 1:
                await release.wait()
            if index == 2:
                finished.append(index)
                release.set()
                raise APIError(400, "invalid request")
            finished.append(index)
            return response(f"facts for section {index}")

        backend.call.side_effect = call
        result = await web.process_content_with_llm("x" * 8000)
        assert finished[0] == 2
        assert "missing sections: 2" in result
        assert "1 failed sections" in result
        assert synthesis
        assert synthesis[0].index("## Section 1") < synthesis[0].index("## Section 3")
        assert "## Section 2" not in synthesis[0]
        # One surviving section keeps its number and reports all omitted sections.
        async def one_success(**kwargs):
            match = re.search(r"Processing chunk (\d+) of (\d+)", kwargs["messages"][1]["content"])
            assert match
            if int(match[1]) == 2:
                return response("surviving facts")
            raise APIError(400, "invalid request")
        backend.call.reset_mock()
        backend.call.side_effect = one_success
        result = await web.process_content_with_llm("x" * 8000)
        assert result.startswith("## Section 2\nsurviving facts")
        assert "missing sections: 1, 3" in result

    async def test_all_chunk_failures_preserve_source_for_user_recovery(self, backend, caplog):
        backend.metadata.return_value = 4096
        backend.call.side_effect = APIError(413, "payload too large")
        content = "source facts " * 800
        result = await web.process_content_with_llm(content)
        assert result.startswith(content[:web._WEB_SUMMARY_FINAL_LIMIT])
        assert "failed sections" in result
        assert "missing sections:" in result
        assert web._web_summary_advice(FailoverReason.payload_too_large)[1] in result
        failure_logs = [record for record in caplog.records if record.message.startswith("Summary request exceeds")]
        assert sum(bool(record.exc_info) for record in failure_logs) == backend.call.await_count
        backend.sleep.assert_not_awaited()

    async def test_synthesis_shortening_prevents_secondary_context_overflow(self, backend):
        backend.metadata.return_value = 8192
        synthesis_messages = []
        async def call(**kwargs):
            message = kwargs["messages"][1]["content"]
            match = re.search(r"Processing chunk (\d+) of (\d+)", message)
            if match:
                return response(f"facts{match[1]}:" + "s" * (12_000 + int(match[1])))
            synthesis_messages.append(message)
            return response("unified facts")
        backend.call.side_effect = call
        result = await web.process_content_with_llm("x" * 20_000)
        assert result.startswith("unified facts")
        assert web._WEB_SUMMARY_SHORTENED_NOTICE in result
        message = synthesis_messages[0]
        sections = re.findall(r"## Section (\d+)\n(.*?)(?=\n\n---|\n\nCreate a single)", message, re.S)
        assert len(sections) == backend.call.await_count - 1
        assert all(f"facts{index}:" in text and web._WEB_SUMMARY_SHORTENED_NOTICE in text for index, text in sections)
        assert len({len(text) for _, text in sections}) == 1
        assert backend.metadata.call_count == 1
        assert_guarded_calls(backend, 8192)
        # Complete sections lose reserved markers; only shortened sections keep them.
        plan = await web._resolve_web_summary_plan(None)
        messages, shortened = web._plan_web_synthesis("", [(1, "short facts"), (2, "s" * 20_000)], plan)
        assert shortened
        assert "## Section 1\nshort facts\n\n---" in messages[1]["content"]
        assert messages[1]["content"].count(web._WEB_SUMMARY_SHORTENED_NOTICE) == 1

    async def test_impossible_synthesis_preserves_completed_summary_work(self, backend, monkeypatch):
        backend.metadata.return_value = 4096
        original = web._build_web_synthesis_messages
        monkeypatch.setattr(web, "_build_web_synthesis_messages", lambda context, summaries: original("t" * 40_000, summaries))
        result = await web.process_content_with_llm("x" * 8000)
        assert result.startswith("## Section 1\nsummary text")
        assert web._web_summary_advice("budget")[1] in result
        assert all("SECTION CONTENT:" in call.kwargs["messages"][1]["content"] for call in backend.call.await_args_list)
        monkeypatch.setattr(web, "_build_web_synthesis_messages", original)
        for failure in [APIError(401, "invalid credentials"), None]:
            async def call(**kwargs):
                if "SECTION CONTENT:" in kwargs["messages"][1]["content"]:
                    return response("usable facts" * 600)
                if failure:
                    raise failure
                return response("")
            backend.call.reset_mock()
            backend.sleep.reset_mock()
            backend.call.side_effect = call
            result = await web.process_content_with_llm("x" * 8000)
            assert result.startswith("## Section 1\nusable facts")
            assert len(result.split("\n\n[... summary truncated", 1)[0]) == web._WEB_SUMMARY_FINAL_LIMIT
            reason = FailoverReason.auth if failure else "empty"
            assert web._web_summary_advice(reason)[1] in result
            assert web._WEB_SUMMARY_SHORTENED_NOTICE in result
            synthesis_count = sum("SECTION SUMMARIES:" in call.kwargs["messages"][1]["content"] for call in backend.call.await_args_list)
            assert synthesis_count == (1 if failure else 2)
            assert_guarded_calls(backend, 4096)
        # A positive fair allowance is mandatory even if the empty fixed prompt fits.
        plan = await web._resolve_web_summary_plan(None)
        fixed = original("", [(1, ""), (2, "")])
        marker_only = original("", [(1, "\n" + web._WEB_SUMMARY_SHORTENED_NOTICE), (2, "\n" + web._WEB_SUMMARY_SHORTENED_NOTICE)])
        capacity = web._estimate_web_summary_request_tokens(fixed)
        assert web._estimate_web_summary_request_tokens(marker_only) > capacity
        monkeypatch.setattr(web._WebSummaryPlan, "budget", lambda self, requested: (1, capacity))
        with pytest.raises(web._WebSummaryFailure):
            web._plan_web_synthesis("", [(1, "facts"), (2, "facts")], plan)


class TestSummaryFailures:
    async def test_context_rejection_avoids_identical_retry_and_timeout_advice(self, backend):
        backend.call.side_effect = APIError(400, "maximum context length is 196608 tokens, requested 282281 tokens")
        result = await web.process_content_with_llm("x" * 6000)
        assert result.startswith("x" * web._WEB_SUMMARY_FINAL_LIMIT)
        assert web._web_summary_advice(FailoverReason.context_overflow)[1] in result
        assert "timed out" not in result
        backend.call.assert_awaited_once()
        backend.sleep.assert_not_awaited()

    async def test_permanent_failure_avoids_wasted_summary_retries(self, backend):
        for status, message, reason in [
            (401, "invalid credentials", FailoverReason.auth),
            (402, "insufficient credits", FailoverReason.billing),
            (400, "invalid request", FailoverReason.format_error),
            (404, "model not found", FailoverReason.model_not_found),
            (413, "payload too large", FailoverReason.payload_too_large),
        ]:
            backend.call.reset_mock()
            backend.call.side_effect = APIError(status, message)
            result = await web.process_content_with_llm("x" * 6000)
            assert web._web_summary_advice(reason)[1] in result
            backend.call.assert_awaited_once()
            backend.sleep.assert_not_awaited()
            assert message not in result

    async def test_transient_failure_retains_one_bounded_recovery_attempt(self, backend, monkeypatch):
        errors = [TimeoutError("synthetic timeout"), APIError(429, "rate limit"), APIError(500, "server error"), APIError(503, "overloaded")]
        for error in errors:
            backend.call.reset_mock()
            backend.sleep.reset_mock()
            backend.call.side_effect = [error, response("recovered summary")]
            assert await web.process_content_with_llm("x" * 6000) == "recovered summary"
            assert backend.call.await_count == 2
            backend.sleep.assert_awaited_once_with(2)
            assert backend.call.await_args_list[0] == backend.call.await_args_list[1]
            backend.call.reset_mock()
            backend.sleep.reset_mock()
            backend.call.side_effect = [error, error]
            result = await web.process_content_with_llm("x" * 6000)
            assert web._web_summary_advice(web.classify_api_error(error).reason)[1] in result
            assert backend.call.await_count == 2
            backend.sleep.assert_awaited_once_with(2)
        # Even a whitelisted reason cannot retry when the shared hint forbids it.
        monkeypatch.setattr(web, "classify_api_error", lambda *args, **kwargs: ClassifiedError(FailoverReason.timeout, retryable=False))
        backend.call.reset_mock()
        backend.sleep.reset_mock()
        backend.call.side_effect = TimeoutError("synthetic timeout")
        await web.process_content_with_llm("x" * 6000)
        backend.call.assert_awaited_once()
        backend.sleep.assert_not_awaited()

    async def test_unknown_runtime_failure_is_not_reported_as_missing_configuration(self, backend, caplog):
        backend.call.side_effect = RuntimeError("synthetic runtime failure")
        result = await web.process_content_with_llm("x" * 6000)
        assert web._web_summary_advice(FailoverReason.unknown)[1] in result
        assert "not configured" not in result
        assert "synthetic runtime failure" not in result
        backend.call.assert_awaited_once()
        backend.sleep.assert_not_awaited()
        assert any(record.levelno == logging.ERROR and record.exc_info for record in caplog.records)

    async def test_empty_response_fallback_explains_missing_summary(self, backend):
        cases = [([response(""), response("")], "empty"),
                 ([TimeoutError("synthetic timeout"), response("")], "empty"),
                 ([response(""), TimeoutError("synthetic timeout")], FailoverReason.timeout)]
        for outcomes, reason in cases:
            backend.call.reset_mock()
            backend.sleep.reset_mock()
            backend.call.side_effect = outcomes
            result = await web.process_content_with_llm("x" * 6000)
            assert result.startswith("x" * web._WEB_SUMMARY_FINAL_LIMIT)
            assert web._web_summary_advice(reason)[1] in result
            assert backend.call.await_count == 2
            backend.sleep.assert_awaited_once_with(2)
        backend.call.reset_mock()
        backend.sleep.reset_mock()
        backend.call.side_effect = [response(""), response("recovered facts")]
        assert await web.process_content_with_llm("x" * 6000) == "recovered facts"
        assert backend.call.await_count == 2

    async def test_failure_advice_preserves_the_actual_recovery_action(self, backend, monkeypatch, caplog):
        for reason in [*FailoverReason, "budget", "empty", "unavailable"]:
            priority, advice = web._web_summary_advice(reason)
            assert priority >= 0
            assert ("timed out" in advice) == (reason == FailoverReason.timeout)
            if isinstance(reason, FailoverReason):
                backend.call.reset_mock()
                backend.sleep.reset_mock()
                backend.call.side_effect = RuntimeError("synthetic provider detail")
                monkeypatch.setattr(web, "classify_api_error", lambda *args, reason=reason, **kwargs: ClassifiedError(reason, retryable=False))
                result = await web.process_content_with_llm("x" * 6000)
                assert advice in result
                assert "synthetic provider detail" not in result
                assert advice in caplog.text
                backend.call.assert_awaited_once()
        backend.resolve.return_value = (None, None, {})
        result = await web.process_content_with_llm("x" * 6000)
        assert web._web_summary_advice("unavailable")[1] in result
        backend.resolve.return_value = (backend.client, "synthetic-model", {})
        backend.metadata.return_value = 4096
        # Chunk failures use category priority, even when the higher priority is later.
        async def call(**kwargs):
            match = re.search(r"Processing chunk (\d+) of (\d+)", kwargs["messages"][1]["content"])
            assert match
            raise web._WebSummaryFailure("timeout" if int(match[1]) == 1 else "budget")
        backend.call.side_effect = call
        monkeypatch.setattr(web, "classify_api_error", lambda error, **kwargs: ClassifiedError(
            FailoverReason.timeout if error.reason == "timeout" else FailoverReason.context_overflow,
            retryable=False,
        ))
        result = await web.process_content_with_llm("x" * 8000)
        assert web._web_summary_advice("budget")[1] in result
        assert "timed out" not in result

    async def test_cancellation_stops_summary_work_instead_of_returning_fallback(self, backend):
        backend.call.side_effect = asyncio.CancelledError()
        with pytest.raises(asyncio.CancelledError):
            await web._call_summarizer_llm("source", "", None)
        with pytest.raises(asyncio.CancelledError):
            await web.process_content_with_llm("x" * 6000)
        backend.metadata.return_value = 4096
        with pytest.raises(asyncio.CancelledError):
            await web.process_content_with_llm("x" * 8000)
        backend.sleep.assert_not_awaited()
