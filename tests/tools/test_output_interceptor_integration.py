"""Preserve terminal output while restoring the interceptor's public contract."""

import json
import subprocess
from pathlib import Path

from tools.output_interceptor import OUTPUT_VERBOSITIES
from tools.process_registry import PROCESS_SCHEMA
from tools.terminal_tool import TERMINAL_SCHEMA, terminal_tool


def test_terminal_and_process_keep_the_same_verbosity_contract():
    """A caller must select the same output mode for foreground and background commands."""
    for schema in (TERMINAL_SCHEMA, PROCESS_SCHEMA):
        assert schema["parameters"]["properties"]["verbosity"]["enum"] == list(OUTPUT_VERBOSITIES)


def test_real_terminal_summary_preserves_full_output_for_later_inspection(tmp_path, monkeypatch):
    """A smaller model payload must retain every file from the real command output."""
    monkeypatch.setenv("TERMINAL_ENV", "local")
    monkeypatch.setenv("TERMINAL_CWD", str(tmp_path))
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    for index in range(80):
        (tmp_path / f"synthetic-file-{index:03d}.txt").write_text("synthetic content\n")

    result = json.loads(terminal_tool(
        "git status --porcelain", workdir=str(tmp_path),
        task_id="interceptor-integration", verbosity="summary",
    ))

    assert result["exit_code"] == 0
    assert result["derived_output"] is True
    capture = Path(result["raw_output_path"])
    original = capture.read_text()
    assert "synthetic-file-000.txt" in original
    assert "synthetic-file-079.txt" in original
    assert len(result["output"]) < len(original)

    full = json.loads(terminal_tool(
        "git status --porcelain", workdir=str(tmp_path),
        task_id="interceptor-integration", verbosity="full",
    ))
    assert full["output"] == original
