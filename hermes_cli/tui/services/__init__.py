from .base import AppService
from .lifecycle_hooks import LifecycleService
# ARC2-6: AppHooksService removed; use LifecycleService instead.
# Backward-compat shim for any out-of-tree code that imported AppHooksService.
AppHooksService = LifecycleService
from .bash_service import BashService
from .io import IOService
from .spinner import SpinnerService
from .tools import ToolRenderingService
from .browse import BrowseService
from .context_menu import ContextMenuService
from .sessions import SessionsService
from .theme import ThemeService
from .commands import CommandsService
from .watchers import WatchersService
from .keys import KeyDispatchService
from .motion import MotionService, Channel, Tier

__all__ = [
    "AppService", "LifecycleService", "AppHooksService", "BashService", "IOService",
    "SpinnerService", "ToolRenderingService", "BrowseService", "ContextMenuService",
    "SessionsService", "ThemeService", "CommandsService", "WatchersService",
    "KeyDispatchService", "MotionService", "Channel", "Tier",
]
