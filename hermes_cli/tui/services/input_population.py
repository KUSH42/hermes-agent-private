"""InputPopulationService — populate HermesInput autocomplete state.

Migrated from ThemeService (AUD4-SK M-SK2-5) — these methods touch input
autocomplete state, not theme/skin state.
"""
from __future__ import annotations

import logging
from textual.css.query import NoMatches

from hermes_cli.tui.services.base import AppService

_log = logging.getLogger(__name__)
logger = _log


class InputPopulationService(AppService):
    """Populate HermesInput slash-command and skill autocomplete state."""

    def populate_slash_commands(self, extra: "list[str] | None" = None) -> None:
        """Feed the canonical command list from COMMAND_REGISTRY into HermesInput.

        WIRE-UNK-B divergence contract: `inp._slash_commands` is the **TUI
        surface oracle** — the subset this surface exposes for autocomplete and
        submit-time validation. `gateway_only` commands are filtered out here
        intentionally; the canonical `COMMAND_REGISTRY` remains the system
        oracle (queried via `services/_slash_oracle.is_in_canonical_registry`).
        The delta surfaces the "registered but not wired in this surface"
        category to the user (WIRE-UNK-D), instead of being conflated with
        typos. Forcing the two oracles into sync would either start
        auto-completing gateway-only commands in the TUI or silently swallow
        the unwired-hint signal.
        """
        app = self.app
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            from hermes_cli.commands import COMMAND_REGISTRY, SUBCOMMANDS, SUBCOMMAND_DESCRIPTIONS
            names: list[str] = []
            for cmd in COMMAND_REGISTRY:
                if cmd.gateway_only:
                    continue
                names.append(f"/{cmd.name}")
                for alias in getattr(cmd, "aliases", []):
                    names.append(f"/{alias}")
            descs: dict[str, str] = {}
            args_hints: dict[str, str] = {}
            keybind_hints: dict[str, str] = {}
            for cmd in COMMAND_REGISTRY:
                if cmd.gateway_only:
                    continue
                cmd_desc = getattr(cmd, "description", "") or ""
                cmd_args = getattr(cmd, "args_hint", "") or ""
                cmd_keybind = getattr(cmd, "keybind_hint", "") or ""
                descs[f"/{cmd.name}"] = cmd_desc
                args_hints[f"/{cmd.name}"] = cmd_args
                keybind_hints[f"/{cmd.name}"] = cmd_keybind
                for alias in getattr(cmd, "aliases", []):
                    descs[f"/{alias}"] = cmd_desc
                    args_hints[f"/{alias}"] = cmd_args
                    keybind_hints[f"/{alias}"] = cmd_keybind
            if extra:
                names.extend(extra)
            try:
                inp = app.query_one(_HI)
                inp.set_slash_commands(names)
                inp.set_slash_descriptions(descs)
                inp.set_slash_args_hints(args_hints)
                inp.set_slash_keybind_hints(keybind_hints)
                inp.set_slash_subcommands(dict(SUBCOMMANDS))
                inp.set_slash_subcommand_descriptions(dict(SUBCOMMAND_DESCRIPTIONS))
            except NoMatches:  # il-ex-1-exempt: swallow
                pass
        except Exception:
            _log.warning("populate_slash_commands failed; slash autocomplete may be empty", exc_info=True)

    def populate_skills(self) -> None:
        """Scan installed skills and push SkillCandidate list to HermesInput + KNOWN_SKILLS."""
        app = self.app
        try:
            from hermes_cli.tui.input.widget import HermesInput as _HI
            inp = app.query_one(_HI)
        except NoMatches:  # il-ex-1-exempt: swallow
            # NoMatches is expected in headless/gateway mode where HermesInput
            # is not mounted. populate_skills is a no-op in that case.
            logger.debug("populate_skills: HermesInput not mounted, skipping")
            return
        try:
            from agent.skill_commands import get_skill_commands
            from hermes_cli.tui.types import SkillCandidate
            from hermes_cli.tui.app_constants import refresh_known_skills
            skill_cmds = get_skill_commands()
            candidates = []
            for cmd_key, info in skill_cmds.items():
                bare_name = cmd_key.lstrip("/")
                try:
                    candidate = SkillCandidate.from_skill_info(bare_name, info)
                    candidates.append(candidate)
                except Exception:
                    logger.debug("populate_skills: failed to build candidate for %s", cmd_key, exc_info=True)
            inp.set_skills(candidates)
            refresh_known_skills(c.name for c in candidates)
        except Exception:
            logger.debug("populate_skills: failed", exc_info=True)
