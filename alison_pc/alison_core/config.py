"""Configuration dataclass and JSON persistence for Alison Eckhart tool."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .presets import BUILTIN_TARGETS, DEFAULT_TARGET, LEVELS

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"
MAX_RECENT_TARGETS = 10


@dataclass
class AppConfig:
    """Application settings shared between tray UI, hotkeys, and CLI."""

    target: str = DEFAULT_TARGET
    recent_targets: list[str] = field(default_factory=lambda: list(BUILTIN_TARGETS))
    level: str = "standard"
    intensity: float = 0.72
    progressive: bool = True
    sticky_infection: bool = True
    preserve_chat_tokens: bool = True
    avoid_excessive_repeat: bool = True
    auto_watch_clipboard: bool = False
    show_toast: bool = True
    hotkey_infect: str = "Alt+Shift+E"
    hotkey_cycle_level: str = "Alt+Shift+C"
    hotkey_undo: str = "Alt+Shift+Z"

    def normalized(self) -> "AppConfig":
        """Clamp and sanitize field values in-place and return self."""
        target = (self.target or "").strip()
        self.target = target if target else DEFAULT_TARGET

        if self.level not in LEVELS:
            self.level = "standard"

        try:
            val = float(self.intensity)
        except (TypeError, ValueError):
            val = float(LEVELS[self.level]["default_intensity"])
        self.intensity = max(0.0, min(1.0, val))

        deduped: list[str] = []
        seen: set[str] = set()
        for item in [self.target, *(self.recent_targets or []), *BUILTIN_TARGETS]:
            cleaned = str(item).strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                deduped.append(cleaned)
            if len(deduped) >= MAX_RECENT_TARGETS:
                break
        self.recent_targets = deduped

        self.hotkey_infect = (self.hotkey_infect or "Alt+Shift+E").strip()
        self.hotkey_cycle_level = (
            self.hotkey_cycle_level or "Alt+Shift+C"
        ).strip()
        self.hotkey_undo = (self.hotkey_undo or "Alt+Shift+Z").strip()
        return self

    def record_target(self, new_target: str) -> str:
        """Set active target and push it to the front of recent_targets."""
        cleaned = (new_target or "").strip() or DEFAULT_TARGET
        self.target = cleaned
        merged = [cleaned] + [t for t in self.recent_targets if t != cleaned]
        self.recent_targets = merged[:MAX_RECENT_TARGETS]
        return cleaned


def _from_dict(raw: dict[str, Any]) -> AppConfig:
    defaults = AppConfig()
    return AppConfig(
        target=str(raw.get("target", defaults.target)),
        recent_targets=list(raw.get("recent_targets", defaults.recent_targets))
        if isinstance(raw.get("recent_targets"), list)
        else list(defaults.recent_targets),
        level=str(raw.get("level", defaults.level)),
        intensity=raw.get("intensity", defaults.intensity),
        progressive=bool(raw.get("progressive", defaults.progressive)),
        sticky_infection=bool(raw.get("sticky_infection", defaults.sticky_infection)),
        preserve_chat_tokens=bool(
            raw.get("preserve_chat_tokens", defaults.preserve_chat_tokens)
        ),
        avoid_excessive_repeat=bool(
            raw.get("avoid_excessive_repeat", defaults.avoid_excessive_repeat)
        ),
        auto_watch_clipboard=bool(
            raw.get("auto_watch_clipboard", defaults.auto_watch_clipboard)
        ),
        show_toast=bool(raw.get("show_toast", defaults.show_toast)),
        hotkey_infect=str(raw.get("hotkey_infect", defaults.hotkey_infect)),
        hotkey_cycle_level=str(
            raw.get("hotkey_cycle_level", defaults.hotkey_cycle_level)
        ),
        hotkey_undo=str(raw.get("hotkey_undo", defaults.hotkey_undo)),
    ).normalized()


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load configuration from disk, safely falling back to defaults on errors."""
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        return AppConfig().normalized()
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return AppConfig().normalized()
        return _from_dict(data)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return AppConfig().normalized()


def save_config(cfg: AppConfig, path: str | Path | None = None) -> Path:
    """Persist configuration to JSON with UTF-8 encoding."""
    cfg.normalized()
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(asdict(cfg), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return cfg_path
