"""Canonical list of result keys suppressed from rendered tool bodies.

Keys here are kept by tools (for logs / API consumers) but stripped by
renderers before display. Membership decisions are documented inline.
"""
from __future__ import annotations
from typing import Any

# Initial members — extend with a one-line rationale.
SUPPRESSED_RESULT_KEYS: frozenset[str] = frozenset({
    # browser_tool.py:2292 — operator telemetry, not user content.
    "stealth_warning",
})


def filter_result_dict(data: Any) -> Any:
    """Return a shallow copy of `data` with SUPPRESSED_RESULT_KEYS removed.

    Non-dict inputs are returned unchanged (renderer is expected to handle
    the type). Only top-level keys are filtered; nested dicts are left
    alone (the suppression list is for tool-result envelopes only).
    """
    if not isinstance(data, dict):
        return data
    return {k: v for k, v in data.items() if k not in SUPPRESSED_RESULT_KEYS}
