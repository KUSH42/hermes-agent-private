"""Shared helpers for classifying tool result payloads."""

from __future__ import annotations

import json
from typing import Any

from utils import safe_json_loads


FILE_MUTATING_TOOL_NAMES = frozenset({"write_file", "patch"})


def file_mutation_result_landed(tool_name: str, result: Any) -> bool:
    """Return True when a file mutation result proves the write landed."""
    if tool_name not in FILE_MUTATING_TOOL_NAMES or not isinstance(result, str):
        return False
    try:
        data = json.loads(result.strip())
    except Exception:
        return False
    if not isinstance(data, dict) or data.get("error"):
        return False
    if tool_name == "write_file":
        return "bytes_written" in data
    if tool_name == "patch":
        return data.get("success") is True
    return False


def classify_tool_failure(tool_name: str, result: str | None) -> tuple[bool, str]:
    """Classify root failure fields while preserving terminal and text tags."""
    if result is None:
        return False, ""
    data = safe_json_loads(result)
    if tool_name == "terminal":
        if isinstance(data, dict):
            exit_code = data.get("exit_code")
            if exit_code is not None and exit_code != 0:
                return True, f" [exit {exit_code}]"
        return False, ""
    if isinstance(data, dict):
        error = data.get("error")
        if (tool_name == "memory" and data.get("success") is False
                and isinstance(error, str) and "exceed the limit" in error):
            return True, " [full]"
        if error or data.get("success") is False or data.get("failed") is True:
            return True, " [error]"
        return False, ""
    lower = result[:500].lower()
    if '"error"' in lower or '"failed"' in lower or result.startswith("Error"):
        return True, " [error]"
    return False, ""
