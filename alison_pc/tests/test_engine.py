"""Automated tests for alison_core, config persistence, and hotkey parsing."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys

import pytest

from alison_core import (
    AlisonEngine,
    AppConfig,
    DEFAULT_TARGET,
    is_mostly_target,
    load_config,
    save_config,
)
from alison_tray.hotkeys import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    WM_HOTKEY,
    _Win32HotkeyEventFilter,
    normalize_shortcut,
    parse_shortcut,
)


def test_levels_increase_replacement_density():
    engine = AlisonEngine()
    sample = (
        "站点主管张伟昨晚在生物站点里喝着冰美式咖啡看天气预报，"
        "突然发现太平洋上空飘来奇怪的黑色乌云和三十只机械海鸥，大家瞬间慌了。"
    )
    res_mild = engine.infect(sample, level="mild", seed=42)
    res_std = engine.infect(sample, level="standard", seed=42)
    res_ae = engine.infect(sample, level="ae_class", seed=42)

    assert 0 < res_mild.replaced_count <= res_std.replaced_count <= res_ae.replaced_count
    assert DEFAULT_TARGET in res_mild.infected
    assert DEFAULT_TARGET in res_ae.infected
    assert "的" in res_ae.infected or "在" in res_ae.infected


def test_short_chat_sentence_guarantees_replacement():
    engine = AlisonEngine()
    for text in ("你今天怎么不说话", "兄弟救命啊", "晚上吃火锅吗"):
        res = engine.infect(text, level="mild", intensity=0.05, seed=7)
        assert res.replaced_count >= 1
        assert res.infected != text
        assert DEFAULT_TARGET in res.infected


def test_sticky_infection_consistency():
    engine = AlisonEngine()
    text = "苹果真好吃，我昨天买了苹果，今天还想吃苹果和苹果。"
    res = engine.infect(
        text,
        level="standard",
        intensity=0.9,
        progressive=False,
        sticky_infection=True,
        avoid_excessive_repeat=False,
        seed=1,
    )
    assert res.infected.count(DEFAULT_TARGET) >= 4
    assert "苹果" not in res.infected


def test_preserve_chat_tokens_urls_mentions_emojis_and_newlines():
    engine = AlisonEngine()
    text = (
        "@张三 你看看这个链接 https://example.com/test?id=2565\n"
        "昨晚把电脑CPU干烧了 [捂脸] [狗头] 😂"
    )
    res = engine.infect(text, level="ae_class", intensity=0.95, seed=12)
    assert "@张三" in res.infected
    assert "https://example.com/test?id=2565" in res.infected
    assert "[捂脸]" in res.infected
    assert "[狗头]" in res.infected
    assert "😂" in res.infected
    assert "\n" in res.infected


def test_english_and_mixed_text_preserves_stopwords():
    engine = AlisonEngine()
    text = "The server is running Python on Windows and my coffee exploded."
    res = engine.infect(text, level="standard", intensity=0.9, seed=10)
    assert DEFAULT_TARGET in res.infected
    assert "The " in res.infected or " is " in res.infected
    assert " and " in res.infected


def test_seed_reproducibility():
    engine = AlisonEngine()
    text = "兄弟你昨晚在群里发的那段话差点把我电脑干烧了，你是不是没睡觉？"
    r1 = engine.infect(text, level="standard", seed=12345)
    r2 = engine.infect(text, level="standard", seed=12345)
    assert r1.infected == r2.infected
    assert r1.replaced_count == r2.replaced_count


def test_fallback_tokenizer_path(monkeypatch):
    import alison_core.engine as engine_mod

    monkeypatch.setattr(engine_mod, "_try_import_jieba_posseg", lambda: None)
    engine = AlisonEngine(use_jieba=True)
    assert engine.backend_name == "fallback"

    text = "兄弟你昨晚在群里发的那段话差点把电脑干烧了"
    res = engine.infect(text, level="standard", seed=9)
    assert res.replaced_count >= 1
    assert DEFAULT_TARGET in res.infected
    assert "的" in res.infected and "在" in res.infected


def test_is_mostly_target():
    assert is_mostly_target("艾莉森·埃尔卡特的艾莉森·埃尔卡特", "艾莉森·埃尔卡特")
    assert not is_mostly_target("今天晚上吃什么火锅", "艾莉森·埃尔卡特")


def test_config_roundtrip_and_corrupted_recovery(tmp_path):
    cfg_file = tmp_path / "config.json"
    cfg = AppConfig()
    cfg.record_target("张三")
    cfg.level = "ae_class"
    cfg.intensity = 1.5  # out of range, should clamp to 1.0
    cfg.auto_watch_clipboard = True
    save_config(cfg, cfg_file)

    loaded = load_config(cfg_file)
    assert loaded.target == "张三"
    assert loaded.recent_targets[0] == "张三"
    assert loaded.level == "ae_class"
    assert loaded.intensity == 1.0
    assert loaded.auto_watch_clipboard is True

    # Corrupted JSON should fall back to safe defaults
    cfg_file.write_text("{not-valid-json", encoding="utf-8")
    fallback = load_config(cfg_file)
    assert fallback.target == DEFAULT_TARGET
    assert fallback.level == "standard"


def test_hotkey_shortcut_parsing():
    mods, vk = parse_shortcut("ctrl+alt+e")
    assert mods == (MOD_CONTROL | MOD_ALT)
    assert vk == ord("E")
    assert normalize_shortcut("alt + ctrl + shift + e") == "Ctrl+Alt+Shift+E"

    mods_f, vk_f = parse_shortcut("F9")
    assert mods_f == 0
    assert vk_f == 0x78

    for bad in ("", "Ctrl+", "A", "Ctrl+UnknownKey", "Ctrl+A+B"):
        with pytest.raises(ValueError):
            parse_shortcut(bad)


def test_win32_hotkey_event_filter():
    if sys.platform != "win32":
        pytest.skip("Win32-specific native event filter test")

    received: list[int] = []

    def on_id(hotkey_id: int) -> bool:
        received.append(hotkey_id)
        return hotkey_id == 0x2565

    flt = _Win32HotkeyEventFilter(on_id)

    msg = ctypes.wintypes.MSG()
    msg.message = WM_HOTKEY
    msg.wParam = 0x2565
    handled, result = flt.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))
    assert handled is True
    assert result == 0
    assert received == [0x2565]

    other_msg = ctypes.wintypes.MSG()
    other_msg.message = 0x000F  # WM_PAINT
    handled2, result2 = flt.nativeEventFilter(
        b"windows_generic_MSG", ctypes.addressof(other_msg)
    )
    assert handled2 is False
    assert result2 == 0
