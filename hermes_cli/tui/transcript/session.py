"""Typed session-owner success delivered only after the session commit."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SessionTransitionSuccess:
    transition_kind: Literal["new", "resume", "branch", "compression"]
    resolved_session_id: str
    parent_id: str | None
    operation_token: str
