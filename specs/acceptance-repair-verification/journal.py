import json
from pathlib import Path

_controller = False
_root = Path.cwd() / "specs" / "acceptance-repair-verification"


def pytest_configure(config):
    global _controller
    _controller = not hasattr(config, "workerinput")


def pytest_xdist_node_collection_finished(node, ids):
    if _controller:
        path = _root / "final-collection.json"
        if not path.exists():
            path.write_text(json.dumps(ids))


def pytest_runtest_logstart(nodeid, location):
    if _controller:
        with (_root / "final-journal.jsonl").open("a") as stream:
            stream.write(json.dumps({"event": "start", "nodeid": nodeid}) + "\n")


def pytest_runtest_logreport(report):
    if _controller:
        with (_root / "final-journal.jsonl").open("a") as stream:
            stream.write(json.dumps({"event": "report", "nodeid": report.nodeid,
                                     "when": report.when, "outcome": report.outcome}) + "\n")
