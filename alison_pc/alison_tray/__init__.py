"""Windows global hotkey and system tray app for SCP-2565."""

from .app import AlisonTrayApp, run_tray_app
from .hotkeys import GlobalHotkeyManager, normalize_shortcut, parse_shortcut
from .icons import create_tray_icon
from .window import ControlPanelWindow, ToastOverlay

__all__ = [
    "AlisonTrayApp",
    "ControlPanelWindow",
    "GlobalHotkeyManager",
    "ToastOverlay",
    "create_tray_icon",
    "normalize_shortcut",
    "parse_shortcut",
    "run_tray_app",
]
