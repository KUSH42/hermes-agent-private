"""Slash-command oracle helpers (WIRE-UNK-B).

Two registries describe "known" slash commands:

  - The **canonical registry** (`hermes_cli.commands.COMMAND_REGISTRY`) — the
    full set the system understands, including `gateway_only` entries.
  - The **TUI surface oracle** (`HermesInput._slash_commands`) — the subset
    that this surface exposes for autocomplete and submit-time validation.
    Populated by `InputPopulationService.populate_slash_commands`, which
    filters out `gateway_only` commands.

The divergence is intentional: `gateway_only` commands should not
autocomplete in the TUI, but they ARE registered. WIRE-UNK-D uses the
delta to distinguish "registered but not wired in this surface" from a
genuine typo.
"""
from __future__ import annotations

import logging
from typing import Any

_log = logging.getLogger(__name__)


def is_in_canonical_registry(cmd_name: str) -> bool:
    """True iff cmd_name exists in COMMAND_REGISTRY (any surface)."""
    try:
        from hermes_cli.commands import resolve_command
    except ImportError:  # il-ex-1-exempt: hermes_cli.commands is an optional package and may be absent in slim dev environments; absence means no canonical registry to consult so degrade gracefully to False
        _log.debug("is_in_canonical_registry: hermes_cli.commands unavailable", exc_info=True)
        return False
    bare = cmd_name.lstrip("/")
    if not bare:
        return False
    return resolve_command(bare) is not None


def is_in_tui_surface(cmd_name: str, inp: Any) -> bool:
    """True iff cmd_name is in the widget oracle (this surface)."""
    from hermes_cli.tui._composer_shared import _normalize_slash_key
    if inp is None or not cmd_name:
        return False
    coerced = cmd_name if cmd_name.startswith("/") else f"/{cmd_name}"
    cmd = _normalize_slash_key(coerced)
    return cmd in getattr(inp, "_slash_commands", [])
