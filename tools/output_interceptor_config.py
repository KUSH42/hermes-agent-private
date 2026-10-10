"""Shared terminal interceptor policy for config, schemas, and output shaping."""

from typing import Literal, get_args

Verbosity = Literal["summary", "medium", "full"]
OUTPUT_VERBOSITIES = get_args(Verbosity)

INTERCEPTOR_DEFAULTS = {
    "output_interceptor_enabled": True,
    "output_default_verbosity": "summary",
    "interceptor_persist_large_output": True,
    "interceptor_capture_summarized_raw": True,
    "interceptor_force_capture_background": True,
    "interceptor_force_capture_truncated": True,
    "interceptor_optional_capture_max_raw_chars": 512,
    "interceptor_include_fallback_reason": False,
    # interceptor_persist_threshold_chars: unset = tool_output.max_bytes
    "interceptor_medium_diff_max_files": 5,
    "interceptor_medium_diff_max_lines": 200,
    "interceptor_min_savings_chars": 0,
    "interceptor_min_savings_ratio": 0.0,
}

INTERCEPTOR_ENV_MAP = {
    "output_interceptor_enabled": "TERMINAL_OUTPUT_INTERCEPTOR_ENABLED",
    "output_default_verbosity": "TERMINAL_OUTPUT_DEFAULT_VERBOSITY",
    "interceptor_persist_large_output": "TERMINAL_INTERCEPTOR_PERSIST_LARGE_OUTPUT",
    "interceptor_capture_summarized_raw": "TERMINAL_INTERCEPTOR_CAPTURE_SUMMARIZED_RAW",
    "interceptor_force_capture_background": "TERMINAL_INTERCEPTOR_FORCE_CAPTURE_BACKGROUND",
    "interceptor_force_capture_truncated": "TERMINAL_INTERCEPTOR_FORCE_CAPTURE_TRUNCATED",
    "interceptor_optional_capture_max_raw_chars": "TERMINAL_INTERCEPTOR_OPTIONAL_CAPTURE_MAX_RAW_CHARS",
    "interceptor_include_fallback_reason": "TERMINAL_INTERCEPTOR_INCLUDE_FALLBACK_REASON",
    "interceptor_persist_threshold_chars": "TERMINAL_INTERCEPTOR_PERSIST_THRESHOLD_CHARS",
    "interceptor_medium_diff_max_files": "TERMINAL_INTERCEPTOR_MEDIUM_DIFF_MAX_FILES",
    "interceptor_medium_diff_max_lines": "TERMINAL_INTERCEPTOR_MEDIUM_DIFF_MAX_LINES",
    "interceptor_min_savings_chars": "TERMINAL_INTERCEPTOR_MIN_SAVINGS_CHARS",
    "interceptor_min_savings_ratio": "TERMINAL_INTERCEPTOR_MIN_SAVINGS_RATIO",
}
INTERCEPTOR_CONFIG_ENV_MAP = {
    f"terminal.{key}": value for key, value in INTERCEPTOR_ENV_MAP.items()
}
