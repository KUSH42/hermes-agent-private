"""Check notice-removal paints using source order and a pre-removal marker."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

import pytest

from capacity_probe import BOUNDARY_FILE


def painted_code(frame):
    """Read source markers without treating a trailing scrollbar as source text."""
    return [(row, match[0]) for row, text in enumerate(frame["rows"])
            if (match := re.match(r"print\(\d+\)(?=\s|$)", text.lstrip()))]


def check_recording(directory):
    """A stale body map must not exclude newly exposed source rows from checks."""
    directory = Path(directory)
    source_paths = list((directory / "frames").glob("*.sources.json"))
    assert len(source_paths) == 1, "This diagnostic requires exactly one mounted case"
    source_path = source_paths[0]
    frame_path = source_path.with_name(
        source_path.name.removesuffix(".sources.json") + ".jsonl")
    paths = (directory / BOUNDARY_FILE, frame_path, source_path)
    contents = [path.read_bytes() for path in paths]
    boundary = json.loads(contents[0])
    frames = [json.loads(line) for line in contents[1].splitlines()]
    sources = json.loads(contents[2])
    clears = [record for record in boundary["records"]
              if record["kind"] == "capacity-clear-begin"]
    assert len(clears) == 1, "This diagnostic requires exactly one visible notice removal"
    clear = clears[0]
    before = frames[clear["frame"] - 1]
    assert before["frame"] == clear["frame"] - 1
    assert before["scroll"] == clear["scroll"] == clear["maximum"]
    assert len(before["views"]) == 1, "This diagnostic requires one unchanged code view"
    view = before["views"][0]
    source_ids = {value["source_id"] for segment in view["sources"] for value in segment}
    selected = [source for source in sources if source["source"] in source_ids]
    assert len(selected) == 1, "Code rows need one retained source"
    source = selected[0]
    assert len(source["text"].encode("utf-8")) == source["accepted"] == source["projected"]
    lines = source["text"].splitlines()
    assert lines[0] == "```python"
    code = lines[1:]
    assert code and all(line == f"print({index})" for index, line in enumerate(code))
    positions = {line: index for index, line in enumerate(code)}
    painted = painted_code(before)
    assert painted, "The pre-removal paint must provide a source marker"
    anchor_row, anchor = painted[-1]
    assert anchor == code[-1], "The last source row must already be painted"
    origin = anchor_row + before["scroll"] - positions[anchor]
    assert all(row + before["scroll"] == origin + positions[marker]
               for row, marker in painted), "Pre-removal source rows must be unwrapped and contiguous"
    panel = next(value["full"] for value in clear["maps"]
                 if value["kind"] == "OutputPanel")
    x, y, width, height = panel["region"]
    clip_x, clip_y, clip_width, clip_height = panel["clip"]
    assert x == clip_x == y == clip_y == 0
    assert width == clip_width and clip_height >= height
    body = next(value["full"] for value in clear["maps"]
                if value["identity"] == view["identity"])
    notices = [value["full"] for value in clear["maps"]
               if value["kind"] == "CapacityStatus" and value["display"]]
    assert notices and all(value["region"][1] >= body["region"][1] + body["region"][3]
                           for value in notices), "The removed notice must follow the code body"
    paint_records = [record for record in boundary["records"]
                     if record["kind"] == "paint-exit" and record["sequence"] > clear["sequence"]]
    assert paint_records and paint_records[0]["painted_frame"] == clear["frame"]
    checks = []
    for record in paint_records:
        frame = frames[record["painted_frame"]]
        current_panel = next(value["full"] for value in record["maps"]
                             if value["kind"] == "OutputPanel")
        assert current_panel["region"] == panel["region"]
        assert current_panel["clip"] == panel["clip"]
        assert all(not value["display"] for value in record["maps"]
                   if value["kind"] == "CapacityStatus")
        for key in ("views", "follow_generation", "request", "navigation", "follow",
                    "at_live_edge", "startup_hold", "user_scroll_active"):
            assert frame[key] == before[key], ("The bounded source-row premise changed", key)
        assert frame["follow"] == "pinned" and frame["at_live_edge"]
        assert not frame["startup_hold"] and not frame["user_scroll_active"]
        assert frame["scroll"] == frame["maximum"]
        assert len(frame["rows"]) == len(before["rows"])
        expected = []
        for index, marker in enumerate(code):
            row = origin + index - frame["scroll"]
            if 0 <= row < height:
                actual = [row_index for row_index, text in painted_code(frame) if text == marker]
                expected.append(dict(marker=marker, row=row, actual=actual))
        assert expected, "An empty expected-row set cannot prove visibility"
        wrong = [value for value in expected if value["actual"] != [value["row"]]]
        checks.append(dict(frame=frame["frame"], expected_count=len(expected), wrong=wrong,
                           missing=[value["marker"] for value in wrong if not value["actual"]]))
    return dict(input_hashes={str(path): hashlib.sha256(content).hexdigest()
                              for path, content in zip(paths, contents)},
                baseline_frame=before["frame"], anchor=anchor, source_rows=len(code),
                passed=all(not check["wrong"] for check in checks), checks=checks)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    """Preserve the existing scenario and fail when its first paint delays source rows."""
    outcome = yield
    if outcome.excinfo is not None:
        # Preserve the original failure; an independent passing diagnostic cannot replace it.
        return
    directory = Path(os.environ["TVV_TRACE_DIR"]).parent
    result = check_recording(directory)
    (directory / "source-rows.json").write_text(json.dumps(result, indent=2) + "\n",
                                               encoding="utf-8")
    if outcome.excinfo is None and not result["passed"]:
        outcome.force_exception(AssertionError(("Expected source rows must survive the first paint",
                                                next(check for check in result["checks"]
                                                     if check["wrong"]))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    result = check_recording(arguments.directory)
    arguments.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "input_hashes"}))
    sys.exit(0 if result["passed"] else 1)
