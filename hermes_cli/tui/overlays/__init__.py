"""Overlay widgets package.  # il-glyph-exempt: pre-DSR literal

R3 consolidation migrates legacy widgets into:
- config.py → ConfigOverlay (replaces 5 pickers)
- interrupt.py → InterruptOverlay (replaces 7 interrupts, Phase B)

Aliased picker class names (ModelPickerOverlay, TabbedSkinOverlay, etc.)
are re-exported from ._aliases and resolve via CSS-type registration +
_AliasMeta. See 2026-04-22-tui-v2-R3-overlay-consolidation-spec.md §5.

Legacy-only symbols (SessionOverlay, ToolPanelHelpOverlay, session
banner/row, config helpers, FIXTURE_CODE) are still re-exported from
._legacy during Phases A–C.
"""

from hermes_cli.tui.overlays._legacy import (
    FIXTURE_CODE,
    SessionOverlay,
    ToolPanelHelpOverlay,
    _cfg_get_hermes_home,
    _cfg_read_raw_config,
    _cfg_save_config,
    _cfg_set_nested,
    _SessionResumedBanner,
    _SessionRow,
    SessionResumedBanner,  # ARC2-4: public alias
)

# R3 Phase C: HelpOverlay, UsageOverlay, CommandsOverlay, WorkspaceOverlay
# migrated from _legacy.py to reference.py (ReferenceModal subclasses).
from hermes_cli.tui.overlays.reference import (  # noqa: E402
    CommandsOverlay,
    HelpOverlay,
    ReferenceModal,
    UsageOverlay,
    WorkspaceOverlay,
)

# ConfigOverlay first — it registers aliases into its _css_type_names on import.
from hermes_cli.tui.overlays.config import ConfigOverlay  # noqa: E402

# InterruptOverlay — registers interrupt-kind aliases into its _css_type_names.
from hermes_cli.tui.overlays.interrupt import (  # noqa: E402
    InputSpec,
    InterruptChoice,
    InterruptKind,
    InterruptOverlay,
    InterruptPayload,
)

from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay  # noqa: E402
from hermes_cli.tui.overlays.gquota import GQuotaOverlay  # noqa: E402  WIRE-13b
from hermes_cli.tui.overlays.curator import CuratorOverlay  # noqa: E402  WIRE-6
from hermes_cli.tui.overlays.cron import CronOverlay  # noqa: E402  WIRE-4
from hermes_cli.tui.overlays.kanban import KanbanOverlay  # noqa: E402  WIRE-5
from hermes_cli.tui.overlays.paste_preview import PastePreviewModal  # noqa: E402  WIRE-11
from hermes_cli.tui.overlays.error_detail import ErrorDetailModal  # noqa: E402  WIRE-12
from hermes_cli.tui.overlays.plugins import PluginsOverlay  # noqa: E402  WIRE-14
from hermes_cli.tui.overlays.toolsets import ToolsetsOverlay  # noqa: E402  WIRE-14
from hermes_cli.tui.overlays.effects import EffectsOverlay  # noqa: E402  WIRE-15

# Aliases — these take precedence over the same-named classes in _legacy.
# Importers like `from hermes_cli.tui.overlays import ModelPickerOverlay`
# now get the alias (which resolves to ConfigOverlay at runtime).
from hermes_cli.tui.overlays._aliases import (  # noqa: E402
    ApprovalWidget,
    ClarifyWidget,
    MergeConfirmOverlay,
    ModelPickerOverlay,
    NewSessionOverlay,
    ReasoningPickerOverlay,
    SecretWidget,
    SkinPickerOverlay,
    SudoWidget,
    TabbedSkinOverlay,
    UndoConfirmOverlay,
    VerbosePickerOverlay,
    YoloConfirmOverlay,
)

__all__ = [
    # ARC2-4: trimmed to actually-consumed names only
    "ApprovalWidget",
    "ClarifyWidget",
    "CommandsOverlay",
    "ConfigOverlay",
    "CronOverlay",
    "CuratorOverlay",
    "EffectsOverlay",
    "ErrorDetailModal",
    "GQuotaOverlay",
    "PluginsOverlay",
    "ToolsetsOverlay",
    "HelpOverlay",
    "InputSpec",
    "InterruptChoice",
    "InterruptKind",
    "InterruptOverlay",
    "InterruptPayload",
    "KanbanOverlay",
    "MergeConfirmOverlay",
    "ModelPickerOverlay",
    "NewSessionOverlay",
    "PastePreviewModal",
    "ReasoningPickerOverlay",
    "ReferenceModal",
    "SecretWidget",
    "SessionOverlay",
    "SessionResumedBanner",  # public name (ARC2-4); _SessionResumedBanner kept for compat
    "SkillPickerOverlay",
    "SkinPickerOverlay",
    "SudoWidget",
    "TabbedSkinOverlay",
    "ToolPanelHelpOverlay",
    "UndoConfirmOverlay",
    "UsageOverlay",
    "VerbosePickerOverlay",
    "WorkspaceOverlay",
    "YoloConfirmOverlay",
]
