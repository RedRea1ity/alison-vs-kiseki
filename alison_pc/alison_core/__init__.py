"""Public API for the SCP-2565 semantic infection engine."""

from .config import AppConfig, DEFAULT_CONFIG_PATH, load_config, save_config
from .engine import AlisonEngine, InfectionResult, get_default_engine, infect_text, is_mostly_target
from .presets import BUILTIN_TARGETS, DEFAULT_TARGET, LEVEL_ORDER, LEVELS

__all__ = [
    "AlisonEngine",
    "AppConfig",
    "BUILTIN_TARGETS",
    "DEFAULT_CONFIG_PATH",
    "DEFAULT_TARGET",
    "InfectionResult",
    "LEVEL_ORDER",
    "LEVELS",
    "get_default_engine",
    "infect_text",
    "is_mostly_target",
    "load_config",
    "save_config",
]
