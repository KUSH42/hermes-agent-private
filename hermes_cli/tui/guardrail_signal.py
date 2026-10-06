"""TLW-1: Typed signal for tool-loop guardrail decisions."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ToolGuardrailWarning:
    code: str
    action: str        # "warn" | "halt" | "block"
    count: int
    tool_name: str
    tool_call_id: str


# Matches the suffix appended by append_toolguard_guidance (warn/halt path).
# Group 1 is the guardrail code, group 2 the count (None if absent).
_GUARDRAIL_SUFFIX_RE = re.compile(
    r"\n\n\[Tool loop (?:warning|hard stop): ([^;\]]+)(?:; count=(\d+);)?[^\]]*\]\s*\Z"
)


