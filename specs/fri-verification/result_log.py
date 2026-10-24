"""Record pytest reports before a timeout can discard the terminal summary."""

from datetime import datetime, timezone
import json
from pathlib import Path

RESULT_LOG_OPTION = "--fri-result-log"
_stream = None


def _record(event, **fields):
    if _stream is not None:
        timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        _stream.write(json.dumps({"event": event, "time": timestamp, **fields}) + "\n")


def pytest_addoption(parser):
    parser.addoption(
        RESULT_LOG_OPTION, help="Write incremental reports to a new JSONL file"
    )


def pytest_configure(config):
    global _stream
    target = config.getoption(RESULT_LOG_OPTION)
    if target is None or hasattr(config, "workerinput"):
        return
    path = Path(target).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    _stream = path.open("x", encoding="utf-8", buffering=1)
    _record("session_start")


def pytest_runtest_logreport(report):
    _record(
        "test_report",
        nodeid=report.nodeid,
        phase=report.when,
        outcome=report.outcome,
        duration_seconds=report.duration,
        expected_failure=bool(getattr(report, "wasxfail", False)),
    )


def pytest_collectreport(report):
    if report.failed:
        _record("collection_report", nodeid=report.nodeid, outcome=report.outcome)


def pytest_sessionfinish(session, exitstatus):
    if _stream is not None:
        _record("session_finish", exitstatus=int(exitstatus))
        _stream.close()
