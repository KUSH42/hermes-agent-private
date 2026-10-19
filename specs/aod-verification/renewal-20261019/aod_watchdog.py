"""Bound test teardown while retaining the runner's 30-second test limit."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time

import pytest


def _record(event, nodeid):
    directory = Path(os.environ["AOD_JOURNAL_DIR"])
    path = directory / f"journal-{os.getpid()}.jsonl"
    with path.open("a") as stream:
        stream.write(json.dumps(dict(event=event, nodeid=nodeid,
                                     monotonic=time.monotonic(),
                                     utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))) + "\n")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    _record("start", item.nodeid)

    def terminate():
        _record("watchdog", item.nodeid)
        os._exit(124)

    timer = threading.Timer(45, terminate)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        _record("finish", item.nodeid)


def pytest_runtest_logreport(report):
    if report.when == "call" or report.failed:
        _record(report.outcome, report.nodeid)
