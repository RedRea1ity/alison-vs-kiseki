"""Configuration dataclass and JSON persistence for kiseki-lang generator."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .presets import LEVELS, SCENES

ENGINE_MODES: tuple[str, ...] = ("local", "llm_with_fallback", "llm_only")
LLM_PROTOCOLS: tuple[str, ...] = ("auto", "openai_compat", "anthropic", "gemini")
LLM_OUTPUT_LANGS: tuple[str, ...] = ("zh", "ja")


def get_app_dir() -> Path:
    """Return writable directory beside the executable when frozen, else repo root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative_path: str) -> Path:
    """Return path to a bundled read-only resource (PyInstaller _MEIPASS or repo root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass is not None:
        return Path(meipass) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path


DEFAULT_CONFIG_PATH = get_app_dir() / "config.json"

DEFAULT_HOTKEY_TRANSFORM = "Alt+Shift+K"
DEFAULT_HOTKEY_CYCLE_LEVEL = "Alt+Shift+L"
DEFAULT_HOTKEY_UNDO = "Alt+Shift+R"


@dataclass
class KisekiConfig:
    """Application settings shared between tray UI, hotkeys, LLM client, and CLI."""

    level: str = "standard"
    scene: str = "auto"
    enable_roll_call: bool = True
    allow_japanese: bool = True
    preserve_chat_tokens: bool = True
    auto_watch_clipboard: bool = False
    show_toast: bool = True
    hotkey_transform: str = DEFAULT_HOTKEY_TRANSFORM
    hotkey_cycle_level: str = DEFAULT_HOTKEY_CYCLE_LEVEL
    hotkey_undo: str = DEFAULT_HOTKEY_UNDO
    engine_mode: str = "local"  # "local" | "llm_with_fallback" | "llm_only"
    llm_provider: str = "auto"  # "auto" | "openai_compat" | "anthropic" | "gemini"
    llm_output_lang: str = "zh"  # "zh" | "ja"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout: float = 20.0

    def normalized(self) -> "KisekiConfig":
        """Sanitize and clamp all fields in-place and return self."""
        if self.level not in LEVELS:
            self.level = "standard"
        if self.scene not in SCENES:
            self.scene = "auto"
        if self.engine_mode not in ENGINE_MODES:
            self.engine_mode = "local"
        if self.llm_provider not in LLM_PROTOCOLS:
            self.llm_provider = "auto"
        if self.llm_output_lang not in LLM_OUTPUT_LANGS:
            self.llm_output_lang = "zh"

        self.hotkey_transform = (
            self.hotkey_transform or DEFAULT_HOTKEY_TRANSFORM
        ).strip()
        self.hotkey_cycle_level = (
            self.hotkey_cycle_level or DEFAULT_HOTKEY_CYCLE_LEVEL
        ).strip()
        self.hotkey_undo = (self.hotkey_undo or DEFAULT_HOTKEY_UNDO).strip()

        default_url = (
            "https://api.anthropic.com/v1"
            if self.llm_provider == "anthropic"
            else "https://generativelanguage.googleapis.com/v1beta"
            if self.llm_provider == "gemini"
            else "https://api.openai.com/v1"
        )
        self.llm_base_url = (self.llm_base_url or default_url).strip().rstrip("/")
        self.llm_api_key = (self.llm_api_key or "").strip()
        self.llm_model = (self.llm_model or "gpt-4o-mini").strip()

        try:
            timeout_val = float(self.llm_timeout)
        except (TypeError, ValueError):
            timeout_val = 20.0
        self.llm_timeout = max(3.0, min(90.0, timeout_val))
        return self


def _from_dict(raw: dict[str, Any]) -> KisekiConfig:
    defaults = KisekiConfig()
    return KisekiConfig(
        level=str(raw.get("level", defaults.level)),
        scene=str(raw.get("scene", defaults.scene)),
        enable_roll_call=bool(
            raw.get("enable_roll_call", defaults.enable_roll_call)
        ),
        allow_japanese=bool(raw.get("allow_japanese", defaults.allow_japanese)),
        preserve_chat_tokens=bool(
            raw.get("preserve_chat_tokens", defaults.preserve_chat_tokens)
        ),
        auto_watch_clipboard=bool(
            raw.get("auto_watch_clipboard", defaults.auto_watch_clipboard)
        ),
        show_toast=bool(raw.get("show_toast", defaults.show_toast)),
        hotkey_transform=str(
            raw.get("hotkey_transform", defaults.hotkey_transform)
        ),
        hotkey_cycle_level=str(
            raw.get("hotkey_cycle_level", defaults.hotkey_cycle_level)
        ),
        hotkey_undo=str(raw.get("hotkey_undo", defaults.hotkey_undo)),
        engine_mode=str(raw.get("engine_mode", defaults.engine_mode)),
        llm_provider=str(raw.get("llm_provider", defaults.llm_provider)),
        llm_output_lang=str(raw.get("llm_output_lang", defaults.llm_output_lang)),
        llm_base_url=str(raw.get("llm_base_url", defaults.llm_base_url)),
        llm_api_key=str(raw.get("llm_api_key", defaults.llm_api_key)),
        llm_model=str(raw.get("llm_model", defaults.llm_model)),
        llm_timeout=raw.get("llm_timeout", defaults.llm_timeout),
    ).normalized()


def load_config(path: str | Path | None = None) -> KisekiConfig:
    """Load configuration from disk, safely falling back to defaults on error."""
    cfg_path = Path(path) if path is not None else (get_app_dir() / "config.json")
    if not cfg_path.exists():
        return KisekiConfig().normalized()
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return KisekiConfig().normalized()
        return _from_dict(data)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return KisekiConfig().normalized()


def save_config(cfg: KisekiConfig, path: str | Path | None = None) -> Path:
    """Persist configuration to JSON using UTF-8 encoding."""
    cfg.normalized()
    cfg_path = Path(path) if path is not None else (get_app_dir() / "config.json")
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(asdict(cfg), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return cfg_path
