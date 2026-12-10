"""Windows global hotkey registration via Win32 RegisterHotKey and PySide6."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

_MODIFIER_MAP: dict[str, int] = {
    "CTRL": MOD_CONTROL,
    "CONTROL": MOD_CONTROL,
    "ALT": MOD_ALT,
    "SHIFT": MOD_SHIFT,
    "WIN": MOD_WIN,
    "META": MOD_WIN,
    "SUPER": MOD_WIN,
}

_SPECIAL_KEYS: dict[str, int] = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "INSERT": 0x2D,
    "INS": 0x2D,
    "DELETE": 0x2E,
    "DEL": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PGUP": 0x21,
    "PAGEDOWN": 0x22,
    "PGDN": 0x22,
}

for _fn in range(1, 13):
    _SPECIAL_KEYS[f"F{_fn}"] = 0x6F + _fn  # F1 = 0x70 .. F12 = 0x7B


def parse_shortcut(shortcut: str) -> tuple[int, int]:
    """Parse a shortcut like 'Alt+Shift+K' into (win32_modifiers, vk_code)."""
    raw = (shortcut or "").strip()
    if not raw:
        raise ValueError("快捷键不能为空")

    parts = [p.strip().upper() for p in raw.split("+") if p.strip()]
    if not parts:
        raise ValueError("快捷键格式无效")

    modifiers = 0
    key_token: str | None = None

    for part in parts:
        if part in _MODIFIER_MAP:
            modifiers |= _MODIFIER_MAP[part]
        elif key_token is None:
            key_token = part
        else:
            raise ValueError(f"快捷键包含多个主键: {shortcut}")

    if key_token is None:
        raise ValueError(f"快捷键缺少主键: {shortcut}")

    if len(key_token) == 1 and "A" <= key_token <= "Z":
        vk_code = ord(key_token)
    elif len(key_token) == 1 and "0" <= key_token <= "9":
        vk_code = ord(key_token)
    elif key_token in _SPECIAL_KEYS:
        vk_code = _SPECIAL_KEYS[key_token]
    else:
        raise ValueError(f"不支持的按键名称: {key_token}")

    is_function_key = key_token.startswith("F") and key_token[1:].isdigit()
    if modifiers == 0 and not is_function_key:
        raise ValueError("全局快捷键至少需要包含一个修饰键 (Ctrl/Alt/Shift/Win)")

    return modifiers, vk_code


def normalize_shortcut(shortcut: str) -> str:
    """Return a canonical representation of a valid shortcut string."""
    mods, vk = parse_shortcut(shortcut)
    names: list[str] = []
    if mods & MOD_CONTROL:
        names.append("Ctrl")
    if mods & MOD_ALT:
        names.append("Alt")
    if mods & MOD_SHIFT:
        names.append("Shift")
    if mods & MOD_WIN:
        names.append("Win")

    key_name = None
    for k, v in _SPECIAL_KEYS.items():
        if v == vk and k not in ("INS", "DEL", "PGUP", "PGDN"):
            key_name = k.title() if len(k) > 2 and not k.startswith("F") else k
            break
    if key_name is None:
        key_name = chr(vk)
    names.append(key_name)
    return "+".join(names)


class _Win32HotkeyEventFilter(QAbstractNativeEventFilter):
    """Qt native event filter forwarding WM_HOTKEY messages."""

    def __init__(self, on_hotkey_id: Callable[[int], bool]) -> None:
        super().__init__()
        self._on_hotkey_id = on_hotkey_id

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        if sys.platform != "win32":
            return False, 0
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    handled = self._on_hotkey_id(int(msg.wParam))
                    return bool(handled), 0
            except Exception:
                return False, 0
        return False, 0


class GlobalHotkeyManager(QObject):
    """Manages Windows global hotkeys bound to the active Qt GUI thread."""

    triggered = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._next_id = 0x4B53  # 'KS'
        self._action_to_id: dict[str, int] = {}
        self._id_to_action: dict[int, str] = {}
        self._user32 = (
            ctypes.WinDLL("user32", use_last_error=True)
            if sys.platform == "win32"
            else None
        )
        self._filter = _Win32HotkeyEventFilter(self._handle_hotkey_id)
        app = QCoreApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._filter)

    def _handle_hotkey_id(self, hotkey_id: int) -> bool:
        action = self._id_to_action.get(hotkey_id)
        if action is None:
            return False
        self.triggered.emit(action)
        return True

    def register(self, action_name: str, shortcut_str: str) -> tuple[bool, str]:
        """Register or re-register a global hotkey for `action_name`."""
        try:
            mods, vk = parse_shortcut(shortcut_str)
        except ValueError as exc:
            return False, str(exc)

        self.unregister(action_name)

        if self._user32 is None:
            return False, "当前系统不支持 Win32 全局热键"

        hotkey_id = self._next_id
        self._next_id += 1

        ok = self._user32.RegisterHotKey(None, hotkey_id, mods | MOD_NOREPEAT, vk)
        if not ok:
            err = ctypes.get_last_error()
            return (
                False,
                f"快捷键 {shortcut_str} 注册失败（可能已被其他程序占用，错误码 {err}）",
            )

        self._action_to_id[action_name] = hotkey_id
        self._id_to_action[hotkey_id] = action_name
        return True, normalize_shortcut(shortcut_str)

    def unregister(self, action_name: str) -> None:
        """Unregister a single action's global hotkey if registered."""
        hotkey_id = self._action_to_id.pop(action_name, None)
        if hotkey_id is None:
            return
        self._id_to_action.pop(hotkey_id, None)
        if self._user32 is not None:
            try:
                self._user32.UnregisterHotKey(None, hotkey_id)
            except Exception:
                pass

    def unregister_all(self) -> None:
        """Unregister all registered hotkeys and remove native event filter."""
        for action_name in list(self._action_to_id.keys()):
            self.unregister(action_name)
        app = QCoreApplication.instance()
        if app is not None:
            try:
                app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
