import importlib

_EXPORTS = {
    "AppService": "base", "LifecycleService": "lifecycle_hooks",
    "BashService": "bash_service", "IOService": "io",
    "SpinnerService": "spinner", "ToolRenderingService": "tools",
    "BrowseService": "browse", "ClipboardService": "clipboard",
    "TextualClipboardService": "clipboard", "ContextMenuService": "context_menu",
    "FeedbackService": "feedback", "SessionsService": "sessions",
    "ThemeService": "theme", "CommandsService": "commands",
    "WatchersService": "watchers", "KeyDispatchService": "keys",
    "MotionService": "motion", "Channel": "motion", "Tier": "motion",
}


def __getattr__(name):
    # Boundary helpers must load without importing services that use them.
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(f"{__name__}.{module}"), name)
    globals()[name] = value
    return value

__all__ = list(_EXPORTS)
