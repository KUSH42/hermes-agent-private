"""Bottom-bar context size must refresh on user send and at tool boundaries,
not only at end of turn, so users see the window fill while the model works."""
from agent.context_compressor import ContextCompressor


def _cc():
    return ContextCompressor(model="m", config_context_length=100_000, quiet_mode=True)


def test_estimate_notifies_ui_between_api_calls():
    cc, calls = _cc(), []
    cc.on_usage_update = lambda: calls.append(cc.estimated_prompt_tokens)
    cc.note_estimated_tokens(1234)
    assert calls == [1234]


def test_real_usage_replaces_estimate_and_notifies():
    cc, calls = _cc(), []
    cc.note_estimated_tokens(999)
    cc.on_usage_update = lambda: calls.append((cc.estimated_prompt_tokens, cc.last_prompt_tokens))
    cc.update_from_response({"prompt_tokens": 500, "completion_tokens": 5})
    assert calls == [(0, 500)]


def test_failing_ui_callback_does_not_break_agent(caplog):
    cc = _cc()
    def boom():
        raise RuntimeError("ui gone")
    cc.on_usage_update = boom
    cc.update_from_response({"prompt_tokens": 1})
    assert cc.last_prompt_tokens == 1
    assert "on_usage_update callback failed" in caplog.text


def test_session_reset_clears_estimate():
    cc = _cc()
    cc.note_estimated_tokens(50)
    cc.on_session_reset()
    assert cc.estimated_prompt_tokens == 0
