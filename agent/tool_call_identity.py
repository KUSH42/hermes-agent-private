"""Shared tool-call identity, matching, and callback capability rules (TGI-1)."""

import inspect
import logging
from dataclasses import dataclass
from typing import Literal, Mapping, Optional

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolCallIdentity:
    response_id: str
    call_id: Optional[str]


def normalize_call_id(value) -> Optional[str]:
    """Canonical form: a non-empty stripped str, else None."""
    if isinstance(value, str):
        return value.strip() or None
    return None


@dataclass(frozen=True)
class GenerationMatch:
    decision: Literal["matched", "none", "unresolved"]
    slot: Optional[int] = None
    fallback_slots: frozenset = frozenset()


def match_generation(
    candidates: Mapping[int, ToolCallIdentity], target: ToolCallIdentity
) -> GenerationMatch:
    """Match within one response; fallback can use only unidentified slots."""
    kept = {
        slot: normalize_call_id(identity.call_id)
        for slot, identity in candidates.items()
        if identity.response_id == target.response_id
    }
    fallback = frozenset(slot for slot, call_id in kept.items() if call_id is None)
    target_id = normalize_call_id(target.call_id)
    if target_id is None:
        return GenerationMatch("unresolved", fallback_slots=fallback)
    matches = [slot for slot, call_id in kept.items() if call_id == target_id]
    if len(matches) == 1:
        return GenerationMatch("matched", slot=matches[0])
    if len(matches) > 1:
        _log.warning("Duplicate provider call ID in generation slots %s", matches)
        return GenerationMatch("none")
    if not fallback:
        return GenerationMatch("none")
    return GenerationMatch("unresolved", fallback_slots=fallback)


def declares_keyword_only(callback, name: str, *, log: Optional[logging.Logger] = None) -> bool:
    """Require an explicit keyword-only parameter; **kwargs does not opt in."""
    try:
        parameter = inspect.signature(callback).parameters.get(name)
    except (ValueError, TypeError):
        (log if log is not None else _log).debug(
            "cannot inspect tool callback signature; calling without %s",
            name, exc_info=True,
        )
        return False
    return parameter is not None and parameter.kind is inspect.Parameter.KEYWORD_ONLY


RESPONSE_OUTCOMES = frozenset({"executed", "rejected", "no_tools", "abandoned"})
