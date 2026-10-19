import collections
import json
import sys
import threading
import time
from pathlib import Path

stop = threading.Event()
counts = collections.Counter()

def sample():
    while not stop.wait(0.02):
        for ident, frame in sys._current_frames().items():
            if ident == threading.get_ident():
                continue
            stack = []
            while frame is not None:
                name = frame.f_code.co_filename
                if "/hermes-agent/" in name:
                    stack.append((name.split("/hermes-agent/", 1)[1], frame.f_lineno, frame.f_code.co_name))
                frame = frame.f_back
            if stack:
                counts[tuple(stack[:8])] += 1

def pytest_sessionstart(session):
    threading.Thread(target=sample, daemon=True).start()

def pytest_sessionfinish(session, exitstatus):
    stop.set()
    Path("/tmp/thq-continuation-20261019/stacks.json").write_text(json.dumps(
        [{"count": count, "stack": stack} for stack, count in counts.most_common()], indent=2))
