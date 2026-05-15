"""Compatibility shim: SkillCandidate moved to hermes_cli.tui.types."""
from hermes_cli.tui.types import SkillCandidate, _classify_source

__all__ = ["SkillCandidate", "_classify_source"]
