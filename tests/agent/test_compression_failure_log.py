"""A failed summary must log a warning, not 'done', so ops can trust the log."""
import logging
from unittest.mock import MagicMock

from agent.conversation_compression import compress_context


def _agent(summary_error, aborted):
    a = MagicMock()
    a._compression_feasibility_checked = True
    a._session_db = None
    a._memory_manager = None
    a.session_id = "s1"
    a.context_compressor.compression_count = 0
    a.context_compressor._last_compress_aborted = aborted
    a.context_compressor._last_summary_error = summary_error
    a.context_compressor.compress.return_value = [{"role": "user", "content": "x"}]
    a._todo_store.format_for_injection.return_value = ""
    return a


def _run(agent, caplog):
    with caplog.at_level(logging.INFO):
        compress_context(agent, [{"role": "user", "content": "a"}] * 5, "sys")
    return [(r.levelno, r.getMessage()) for r in caplog.records]


def test_summary_failure_logs_warning_not_done(caplog):
    recs = _run(_agent("524 timeout", False), caplog)
    assert any(l == logging.WARNING and "compression failed" in m for l, m in recs)
    assert not any("compression done" in m for _, m in recs)


def test_abort_logs_warning(caplog):
    recs = _run(_agent("524 timeout", True), caplog)
    assert any(l == logging.WARNING and "compression aborted" in m for l, m in recs)


def test_success_logs_done(caplog):
    recs = _run(_agent(None, False), caplog)
    assert any("compression done" in m for _, m in recs)
