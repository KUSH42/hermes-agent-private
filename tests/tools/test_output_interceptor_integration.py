"""Preserve terminal output while checking the interceptor's public contract."""

import json
import subprocess
from pathlib import Path
from typing import get_args

from tools.output_interceptor import Verbosity
from tools.output_interceptor_config import INTERCEPTOR_DEFAULTS
from tools.process_registry import PROCESS_SCHEMA
from tools.terminal_tool import TERMINAL_SCHEMA, terminal_tool


def test_terminal_and_process_keep_the_same_verbosity_contract():
    """Foreground and background callers must accept the interceptor's modes."""
    for schema in (TERMINAL_SCHEMA, PROCESS_SCHEMA):
        assert schema["parameters"]["properties"]["verbosity"]["enum"] == list(get_args(Verbosity))
    assert TERMINAL_SCHEMA["parameters"]["properties"]["verbosity"]["default"] == INTERCEPTOR_DEFAULTS["output_default_verbosity"]


def test_real_terminal_summary_preserves_full_output_for_later_inspection(tmp_path, monkeypatch):
    """A smaller model payload must preserve every file from the command output."""
    monkeypatch.setenv("TERMINAL_ENV", "local")
    monkeypatch.setenv("TERMINAL_CWD", str(tmp_path))
    monkeypatch.setenv("TERMINAL_OUTPUT_INTERCEPTOR_ENABLED", "true")
    monkeypatch.setenv("TERMINAL_INTERCEPTOR_CAPTURE_SUMMARIZED_RAW", "true")
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    for index in range(80):
        (tmp_path / f"synthetic-file-{index:03d}.txt").write_text("synthetic content\n")

    result = json.loads(terminal_tool(
        "git status --porcelain", workdir=str(tmp_path),
        task_id="interceptor-integration", verbosity="summary",
    ))

    assert result["exit_code"] == 0
    assert result["derived_output"] is True
    original = Path(result["raw_output_path"]).read_text()
    for index in range(80):
        assert f"synthetic-file-{index:03d}.txt" in original
    assert len(result["output"]) < len(original)

    full = json.loads(terminal_tool(
        "git status --porcelain", workdir=str(tmp_path),
        task_id="interceptor-integration", verbosity="full",
    ))
    assert full["exit_code"] == 0
    assert full["derived_output"] is False
    assert full["output"] == original
