"""Tests for shared tool result classification helpers."""

import json

from agent.tool_result_classification import classify_tool_failure, file_mutation_result_landed


def test_write_file_with_nested_lint_error_counts_as_landed():
    result = json.dumps({
        "bytes_written": 12,
        "lint": {"status": "error", "output": "SyntaxError: invalid syntax"},
    })

    assert file_mutation_result_landed("write_file", result) is True


def test_patch_with_nested_lsp_diagnostics_counts_as_landed():
    result = json.dumps({
        "success": True,
        "diff": "--- a/tmp.py\n+++ b/tmp.py\n",
        "lsp_diagnostics": "<diagnostics>ERROR [1:1] type mismatch</diagnostics>",
    })

    assert file_mutation_result_landed("patch", result) is True


def test_top_level_file_mutation_error_does_not_count_as_landed():
    result = json.dumps({"success": True, "error": "post-write verification failed"})

    assert file_mutation_result_landed("patch", result) is False


def test_completed_write_keeps_lint_diagnostics_without_false_failure():
    for count in (0, 12):
        assert classify_tool_failure("write_file", json.dumps({
            "bytes_written": count, "lint": {"status": "error"},
        })) == (False, "")


def test_completed_patch_keeps_diff_and_diagnostics_without_false_failure():
    for diagnostics in ({"lint": {"status": "error"}}, {"diff": "\"error\""},
                        {"lsp_diagnostics": "ERROR"}):
        assert classify_tool_failure("patch", json.dumps({
            "success": True, **diagnostics,
        })) == (False, "")


def test_explicit_failure_flags_prevent_false_success():
    for fields in ({"success": False}, {"failed": True}):
        assert classify_tool_failure("write_file", json.dumps({
            "bytes_written": 12, **fields,
        })) == (True, " [error]")


def test_root_error_wins_over_success_and_result_preview_length():
    for padding in ("", "x" * 600):
        assert classify_tool_failure("patch", json.dumps({
            "success": True, "output": padding, "error": "verification failed",
        })) == (True, " [error]")


def test_empty_root_errors_do_not_turn_success_into_failure():
    for error in (None, False, 0, ""):
        assert classify_tool_failure("example", json.dumps({
            "error": error, "output": "\"failed\"",
        })) == (False, "")


def test_nested_fields_and_nonboolean_failed_values_do_not_override_result():
    for failed in (False, 0, "true"):
        assert classify_tool_failure("example", json.dumps({
            "failed": failed, "nested": {"error": "diagnostic", "success": False},
        })) == (False, "")
    assert classify_tool_failure("example", "{\"status\":\"error\"}") == (False, "")


def test_opaque_result_fallback_preserves_legacy_failure_tags():
    for result in ("{\"error\":", "[\"FAILED\"]", "Error unavailable"):
        assert classify_tool_failure("example", result) == (True, " [error]")
    for result in ("clean text", "[\"clean\"]"):
        assert classify_tool_failure("example", result) == (False, "")


def test_terminal_exit_codes_preserve_command_failure_semantics():
    for result in ("{\"exit_code\":0,\"error\":\"diagnostic\"}", "{}",
                   "{\"exit_code\":null}", "Error unavailable"):
        assert classify_tool_failure("terminal", result) == (False, "")
    assert classify_tool_failure("terminal", "{\"exit_code\":2}") == (True, " [exit 2]")


def test_memory_full_tag_preserves_capacity_advice_without_null_error_crash():
    assert classify_tool_failure("memory", json.dumps({
        "success": False, "error": "would exceed the limit",
    })) == (True, " [full]")
    assert classify_tool_failure("memory", "{\"success\":false,\"error\":null}") == (True, " [error]")


def test_missing_result_does_not_invent_tool_failure():
    for name in ("terminal", "memory", "example"):
        assert classify_tool_failure(name, None) == (False, "")
