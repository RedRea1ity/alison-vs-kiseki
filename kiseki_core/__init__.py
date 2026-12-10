"""Kiseki-lang (轨言轨语) transformation core package."""

from __future__ import annotations

from .config import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_HOTKEY_CYCLE_LEVEL,
    DEFAULT_HOTKEY_TRANSFORM,
    DEFAULT_HOTKEY_UNDO,
    KisekiConfig,
    get_app_dir,
    get_resource_path,
    load_config,
    save_config,
)
from .engine import KisekiEngine, KisekiResult, get_default_engine, is_already_kiseki, transform_text
from .llm_client import LLMClientError, transform_auto, transform_with_llm
from .presets import LEVEL_ORDER, LEVELS, SANDBOX_PRESETS, SCENE_ORDER, SCENES
from .updater import (
    CURRENT_VERSION,
    GITHUB_REPO,
    RELEASES_PAGE,
    TRACK_PREFIX,
    UpdateInfo,
    check_for_updates,
    compare_versions,
)

__all__ = [
    "CURRENT_VERSION",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_HOTKEY_CYCLE_LEVEL",
    "DEFAULT_HOTKEY_TRANSFORM",
    "DEFAULT_HOTKEY_UNDO",
    "GITHUB_REPO",
    "KisekiConfig",
    "KisekiEngine",
    "KisekiResult",
    "LEVELS",
    "LEVEL_ORDER",
    "LLMClientError",
    "RELEASES_PAGE",
    "SANDBOX_PRESETS",
    "SCENES",
    "SCENE_ORDER",
    "TRACK_PREFIX",
    "UpdateInfo",
    "check_for_updates",
    "compare_versions",
    "get_app_dir",
    "get_default_engine",
    "get_resource_path",
    "is_already_kiseki",
    "load_config",
    "save_config",
    "transform_auto",
    "transform_text",
    "transform_with_llm",
]
