"""Automated tests for kiseki_core, LLM fallback, config persistence, and hotkeys."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import io
import json
import sys

import pytest

from kiseki_core import (
    DEFAULT_HOTKEY_CYCLE_LEVEL,
    DEFAULT_HOTKEY_TRANSFORM,
    DEFAULT_HOTKEY_UNDO,
    KisekiConfig,
    KisekiEngine,
    get_app_dir,
    get_resource_path,
    is_already_kiseki,
    load_config,
    save_config,
    transform_auto,
)
from kiseki_core.presets import CATCHPHRASES_CN, RIDDLE_CLOSERS, TRAILS_FACTION_TERMS
from kiseki_tray.hotkeys import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    WM_HOTKEY,
    _Win32HotkeyEventFilter,
    normalize_shortcut,
    parse_shortcut,
)


def test_scene_detection_across_five_recipes():
    engine = KisekiEngine()
    assert engine.detect_scene("好久没见，你还好吗？") == "greeting"
    assert engine.detect_scene("让产品部和工程部下周把方案定下来。") == "work"
    assert engine.detect_scene("今天天气不错。") == "casual"
    assert engine.detect_scene("好的") == "brushoff"
    assert engine.detect_scene("凭什么不把话说清楚？") == "confrontation"


def test_roll_call_only_on_multiple_parties_without_fake_trails_factions():
    engine = KisekiEngine()

    work_res = engine.transform("让产品部和工程部下周把方案定下来。", seed=42)
    assert "产品部" in work_res.parties
    assert "工程部" in work_res.parties
    assert "报菜名" in work_res.elements_used
    assert "产品部、工程部" in work_res.transformed
    for faction in TRAILS_FACTION_TERMS:
        assert faction not in work_res.transformed

    people_res = engine.transform(
        "张三和李四都出差了，王五说要等他俩回来再拍板。", seed=12
    )
    assert len(people_res.parties) >= 2
    assert "张三" in people_res.parties
    assert "李四" in people_res.parties
    assert "报菜名" in people_res.elements_used
    for faction in TRAILS_FACTION_TERMS:
        assert faction not in people_res.transformed

    single_res = engine.transform("今天天气不错。", seed=7)
    assert len(single_res.parties) < 2
    assert "报菜名" not in single_res.elements_used


def test_preserve_chat_tokens_urls_mentions_emojis():
    engine = KisekiEngine()
    text = (
        "@张三 你看看这个链接 https://example.com/test?id=1205\n"
        "兄弟你昨晚在群里发的那段话差点把我CPU干烧了 [捂脸] 😂"
    )
    res = engine.transform(text, level="standard", seed=9)
    assert "@张三" in res.transformed
    assert "https://example.com/test?id=1205" in res.transformed
    assert "[捂脸]" in res.transformed
    assert "😂" in res.transformed


def test_anti_repetition_on_multi_paragraph_input():
    engine = KisekiEngine()
    multi = (
        "产品部和工程部还在争论这个季度的方案。\n"
        "昨天会议室里的气氛有点紧张，大家其实都有各自的想法。\n"
        "王五说下周还要再开一次评审会，才能最后定下来。\n"
        "总之先这样吧。"
    )
    res = engine.transform(multi, level="standard", allow_japanese=False, seed=21)
    paras = [p.strip() for p in res.transformed.split("\n\n") if p.strip()]
    assert len(paras) == 4
    # Catchphrases and closers should not repeat consecutively
    for cp in CATCHPHRASES_CN:
        assert res.transformed.count(cp) <= 1
    for closer in RIDDLE_CLOSERS:
        assert res.transformed.count(closer) <= 1


def test_seed_reproducibility_and_short_input_non_empty():
    engine = KisekiEngine()
    text = "兄弟你昨晚在群里发的那段话差点把我CPU干烧了 [捂脸]"
    r1 = engine.transform(text, level="standard", seed=2026)
    r2 = engine.transform(text, level="standard", seed=2026)
    assert r1.transformed == r2.transformed
    assert r1.scene == r2.scene

    for short in ("好的", "在吗", "吃饭"):
        res = engine.transform(short, level="standard", seed=1)
        assert res.transformed != short
        assert len(res.transformed) > len(short)


def test_allow_japanese_toggle():
    engine = KisekiEngine()
    for seed in range(1, 30):
        res = engine.transform(
            "让产品部和工程部下周把方案定下来。",
            level="abyss",
            allow_japanese=False,
            seed=seed,
        )
        assert "まさか" not in res.transformed
        assert "いや、" not in res.transformed
        assert "なるほど" not in res.transformed


def test_is_already_kiseki_detection():
    sample = (
        "台面上确实不错；真正在动的，是台面下那阵风。"
        "现在还不是说的时候，没有那个必要，那个人早有安排。"
    )
    assert is_already_kiseki(sample)
    assert not is_already_kiseki("兄弟晚上吃火锅吗")


def test_fallback_tokenizer_path(monkeypatch):
    import kiseki_core.engine as engine_mod

    monkeypatch.setattr(engine_mod, "_try_import_jieba_posseg", lambda: None)
    engine = KisekiEngine(use_jieba=True)
    assert engine.backend_name == "fallback"

    res = engine.transform("让产品部和工程部下周把方案定下来。", seed=5)
    assert "产品部" in res.parties
    assert "工程部" in res.parties
    assert res.transformed != "让产品部和工程部下周把方案定下来。"


def test_llm_mocked_success_and_clean_fallback(monkeypatch):
    import urllib.request

    engine = KisekiEngine()
    cfg = KisekiConfig(
        engine_mode="llm_with_fallback",
        llm_base_url="https://mock.local/v1",
        llm_api_key="sk-test-key",
        llm_model="mock-model",
    )

    class _MockResponse:
        def __init__(self, payload: dict) -> None:
            self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=15.0: _MockResponse(
            {"choices": [{"message": {"content": "呵呵……台面上的答案，早就写在那里了。"}}]}
        ),
    )
    ok_res = transform_auto("今天天气不错。", engine, cfg, seed=1)
    assert ok_res.mode == "llm"
    assert ok_res.transformed == "呵呵……台面上的答案，早就写在那里了。"

    # Missing key should gracefully fall back to local engine
    cfg_no_key = KisekiConfig(engine_mode="llm_with_fallback", llm_api_key="")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("KISEKI_API_KEY", raising=False)
    fb_res = transform_auto("今天天气不错。", engine, cfg_no_key, seed=1)
    assert fb_res.mode == "llm_fallback_local"
    assert fb_res.error is not None
    assert "台面" in fb_res.transformed or "原来如此" in fb_res.transformed


def test_config_roundtrip_and_non_conflicting_defaults(tmp_path):
    cfg_file = tmp_path / "config.json"
    cfg = KisekiConfig()
    assert cfg.hotkey_transform == DEFAULT_HOTKEY_TRANSFORM
    assert cfg.hotkey_cycle_level == DEFAULT_HOTKEY_CYCLE_LEVEL
    assert cfg.hotkey_undo == DEFAULT_HOTKEY_UNDO
    # Must not clash with Alison defaults (Alt+Shift+E/C/Z)
    assert cfg.hotkey_transform != "Alt+Shift+E"
    assert cfg.hotkey_cycle_level != "Alt+Shift+C"
    assert cfg.hotkey_undo != "Alt+Shift+Z"

    cfg.level = "abyss"
    cfg.scene = "work"
    cfg.engine_mode = "llm_only"
    cfg.llm_provider = "anthropic"
    cfg.llm_timeout = 999.0  # should clamp to 90.0
    save_config(cfg, cfg_file)

    loaded = load_config(cfg_file)
    assert loaded.level == "abyss"
    assert loaded.scene == "work"
    assert loaded.engine_mode == "llm_only"
    assert loaded.llm_provider == "anthropic"
    assert loaded.llm_timeout == 90.0

    cfg_file.write_text("{broken-json", encoding="utf-8")
    fallback = load_config(cfg_file)
    assert fallback.level == "standard"
    assert fallback.scene == "auto"


def test_hotkey_shortcut_parsing_and_win32_filter():
    mods, vk = parse_shortcut("alt+shift+k")
    assert mods == (MOD_ALT | MOD_SHIFT)
    assert vk == ord("K")
    assert normalize_shortcut("shift + ctrl + k") == "Ctrl+Shift+K"

    for bad in ("", "Ctrl+", "K", "Ctrl+UnknownKey", "Ctrl+A+B"):
        with pytest.raises(ValueError):
            parse_shortcut(bad)

    if sys.platform != "win32":
        pytest.skip("Win32-specific native event filter test")

    received: list[int] = []

    def on_id(hotkey_id: int) -> bool:
        received.append(hotkey_id)
        return hotkey_id == 0x4B53

    flt = _Win32HotkeyEventFilter(on_id)
    msg = ctypes.wintypes.MSG()
    msg.message = WM_HOTKEY
    msg.wParam = 0x4B53
    handled, result = flt.nativeEventFilter(
        b"windows_generic_MSG", ctypes.addressof(msg)
    )
    assert handled is True
    assert result == 0
    assert received == [0x4B53]

    other_msg = ctypes.wintypes.MSG()
    other_msg.message = 0x000F
    handled2, result2 = flt.nativeEventFilter(
        b"windows_generic_MSG", ctypes.addressof(other_msg)
    )
    assert handled2 is False
    assert result2 == 0


def test_frozen_paths_and_bundled_icon(monkeypatch, tmp_path):
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from kiseki_tray.icons import create_tray_icon

    # Unfrozen resolves to repo root
    assert get_resource_path("assets/app.png").exists()
    assert get_resource_path("assets/app.ico").exists()

    # Frozen resolves config beside sys.executable and resources inside _MEIPASS
    fake_exe = tmp_path / "portable" / "轨言轨语生成器.exe"
    fake_meipass = tmp_path / "_MEI12345"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)

    assert get_app_dir() == fake_exe.resolve().parent
    assert get_resource_path("assets/app.png") == Path(fake_meipass) / "assets/app.png"

    monkeypatch.delattr(sys, "_MEIPASS")
    monkeypatch.delattr(sys, "frozen")

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])
    for mode in ("normal", "watching", "flash", "working"):
        icon = create_tray_icon(mode)
        assert not icon.isNull()


def test_dual_track_updater_semver_and_mocked_releases(monkeypatch):
    import urllib.request
    from kiseki_core import check_for_updates, compare_versions

    assert compare_versions("1.2.0", "1.1.1") > 0
    assert compare_versions("1.1.1", "1.1.1") == 0
    assert compare_versions("1.0.9", "1.1.1") < 0

    fake_releases = [
        {
            "tag_name": "alison-v9.9.9",
            "draft": False,
            "html_url": "https://github.com/RedRea1ity/alison-vs-kiseki/releases/tag/alison-v9.9.9",
            "body": "alison track only",
            "assets": [
                {"name": "alison-eckhart-v9.9.9.apk", "browser_download_url": "https://example.com/alison.apk"}
            ],
        },
        {
            "tag_name": "kiseki-v1.2.0",
            "draft": False,
            "html_url": "https://github.com/RedRea1ity/alison-vs-kiseki/releases/tag/kiseki-v1.2.0",
            "body": "new kiseki track release",
            "assets": [
                {"name": "kiseki-lang-windows-v1.2.0.exe", "browser_download_url": "https://example.com/kiseki.exe"}
            ],
        },
    ]

    class _MockResp:
        def read(self) -> bytes:
            return json.dumps(fake_releases).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=10.0: _MockResp())
    info = check_for_updates(current_version="1.1.1", track_prefix="kiseki-v", asset_suffix=".exe")
    assert info.ok is True
    assert info.has_update is True
    assert info.latest_tag == "kiseki-v1.2.0"
    assert info.download_url == "https://example.com/kiseki.exe"


def test_v120_three_modes_multi_provider_models_and_diagnostics(monkeypatch):
    import urllib.request
    from kiseki_core import fetch_models, test_connection, test_generation

    engine = KisekiEngine()

    # 1. Pure AI mode ("llm_only") must NOT silently fall back when API fails
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("KISEKI_API_KEY", raising=False)
    cfg_only = KisekiConfig(engine_mode="llm_only", llm_api_key="")
    err_res = transform_auto("今天天气不错。", engine, cfg_only, seed=1)
    assert err_res.mode == "llm_error"
    assert err_res.transformed == ""
    assert err_res.error

    # 2. Mock all 3 protocols (openai_compat, anthropic, gemini) for models + completion + think stripping
    def fake_urlopen(req, timeout=15.0):
        url = req.full_url
        if "anthropic.local" in url and url.endswith("/models"):
            body = {"data": [{"id": "claude-3-5-haiku-latest"}, {"id": "claude-3-7-sonnet"}]}
        elif "anthropic.local" in url and url.endswith("/messages"):
            assert req.headers.get("X-api-key") == "ant-key"
            body = {"content": [{"type": "text", "text": "呵呵……关于那件事，现在还不是说的时候。"}]}
        elif "gemini.local" in url and "/models?" in url:
            body = {
                "models": [
                    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/embedding-001", "supportedGenerationMethods": ["embedContent"]},
                ]
            }
        elif "gemini.local" in url and ":generateContent" in url:
            assert req.headers.get("X-goog-api-key") == "gem-key"
            body = {"candidates": [{"content": {"parts": [{"text": "<think>思考中</think>台面上确实如此，真相在台面下。"}]}}]}
        elif "localhost:11434" in url and url.endswith("/models"):
            body = {"data": [{"id": "qwen2.5:7b"}, {"id": "deepseek-r1:8b"}]}
        else:
            body = {"choices": [{"message": {"content": "原来如此……看来演员们都到齐了呢。"}}]}

        class _R:
            def read(self) -> bytes:
                return json.dumps(body).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

        return _R()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    # Anthropic models + generation test
    ml_ant = fetch_models(base_url="https://anthropic.local/v1", api_key="ant-key", provider="anthropic")
    assert ml_ant.ok and "claude-3-5-haiku-latest" in ml_ant.models
    gt_ant = test_generation("你好", base_url="https://anthropic.local/v1", api_key="ant-key", model="claude-3-5-haiku-latest", provider="anthropic")
    assert gt_ant.ok and "现在还不是说的时候" in gt_ant.output

    # Gemini models filter + <think> stripping
    ml_gem = fetch_models(base_url="https://gemini.local/v1beta", api_key="gem-key", provider="gemini")
    assert ml_gem.ok and ml_gem.models == ["gemini-2.5-flash"]
    gt_gem = test_generation("今天天气不错", base_url="https://gemini.local/v1beta", api_key="gem-key", model="gemini-2.5-flash", provider="gemini")
    assert gt_gem.ok and "<think>" not in gt_gem.output and "台面下" in gt_gem.output

    # Localhost Ollama works with empty API key
    ct_local = test_connection(base_url="http://localhost:11434/v1", api_key="", model="qwen2.5:7b", provider="openai_compat")
    assert ct_local.ok and ct_local.model_count == 2


def test_v121_html_spa_fallback_and_v1_auto_resolution(monkeypatch):
    import urllib.request
    from kiseki_core import fetch_models, test_connection

    class _MockResp:
        def __init__(self, body: str, content_type: str = "application/json") -> None:
            self._body = body
            self.headers = {"Content-Type": content_type}

        def read(self) -> bytes:
            return self._body.encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    # Case 1: User omits /v1 on a NewAPI/OneAPI relay where /models returns HTML 200 but /v1/models works
    def relay_urlopen(req, timeout=15.0):
        url = req.full_url
        if url == "https://relay.example.com/v1/models":
            return _MockResp(json.dumps({"data": [{"id": "deepseek-chat"}, {"id": "gpt-4o-mini"}]}))
        if url == "https://relay.example.com/v1/chat/completions":
            return _MockResp(json.dumps({"choices": [{"message": {"content": "台面下早有安排。"}}]}))
        return _MockResp("<!doctype html><html><body>SPA Home</body></html>", "text/html")

    monkeypatch.setattr(urllib.request, "urlopen", relay_urlopen)
    ml = fetch_models(base_url="https://relay.example.com", api_key="sk-relay", provider="openai_compat")
    assert ml.ok is True
    assert "deepseek-chat" in ml.models
    assert ml.endpoint == "https://relay.example.com/v1/models"

    # Case 2: Relay returns HTML on /models (and /v1/models) but works on /v1/chat/completions
    def no_models_urlopen(req, timeout=15.0):
        url = req.full_url
        if url.endswith("/chat/completions"):
            return _MockResp(json.dumps({"choices": [{"message": {"content": "原来如此……"}}]}))
        return _MockResp("<!doctype html><html><body>No Models Endpoint</body></html>", "text/html")

    monkeypatch.setattr(urllib.request, "urlopen", no_models_urlopen)
    ct = test_connection(base_url="https://onlychat.example.com", api_key="sk-x", model="gpt-4o-mini", provider="openai_compat")
    assert ct.ok is True
    assert "对话探测成功" in ct.message

    # Case 3: Pure HTML webpage URL gives friendly Chinese diagnosis instead of raw JSON crash
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=15.0: _MockResp("<!doctype html><html><body>Website</body></html>", "text/html"),
    )
    bad = fetch_models(base_url="https://website.example.com/v1", api_key="sk-x", provider="openai_compat")
    assert bad.ok is False
    assert "HTML" in (bad.error or "")

    # Case 4: Top-level JSON array response from /models parses cleanly
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda req, timeout=15.0: _MockResp(json.dumps([{"id": "custom-model-a"}, "custom-model-b"])),
    )
    arr_res = fetch_models(base_url="https://array.example.com/v1", api_key="sk-x", provider="openai_compat")
    assert arr_res.ok is True
    assert arr_res.models == ["custom-model-a", "custom-model-b"]


def test_v130_auto_routing_tideverse_sanitization_and_non_chat_filtering(monkeypatch):
    import urllib.error
    import urllib.request
    from kiseki_core import (
        LLMClientError,
        fetch_models,
        filter_chat_models,
        is_non_chat_model,
        sanitize_base_url,
        test_generation,
        transform_with_llm,
    )

    # 1. URL sanitization strips pasted dashboard / pricing / docs paths and leaf endpoints
    assert sanitize_base_url("https://www.tideverse.cn/pricing") == "https://www.tideverse.cn"
    assert sanitize_base_url("https://www.tideverse.cn/docs/quickstart") == "https://www.tideverse.cn"
    assert sanitize_base_url("https://www.tideverse.cn/v1/chat/completions/") == "https://www.tideverse.cn/v1"
    assert sanitize_base_url("www.tideverse.cn/v1") == "https://www.tideverse.cn/v1"

    # 2. Non-chat model filtering drops image/video/embedding models and blocks generation on them
    mixed = [
        "gemini-3-pro-image",
        "gemini-3.1-flash-image-preview",
        "Seedance 2.0",
        "gpt-image-2.6",
        "text-embedding-3-small",
        "gemini-2.5-flash",
        "claude-sonnet-4-6",
        "deepseek-v4.1-flash",
    ]
    chat_only, dropped = filter_chat_models(mixed)
    assert chat_only == ["claude-sonnet-4-6", "deepseek-v4.1-flash", "gemini-2.5-flash"]
    assert dropped == 5
    assert is_non_chat_model("gemini-3-pro-image") is True
    assert is_non_chat_model("gemini-2.5-flash") is False

    with pytest.raises(LLMClientError, match="绘图/视频/嵌入模型"):
        transform_with_llm(
            "今天天气不错",
            base_url="https://www.tideverse.cn/v1",
            api_key="sk-test",
            model="gemini-3-pro-image",
            provider="auto",
        )

    class _MockResp:
        def __init__(self, body: str, content_type: str = "application/json") -> None:
            self._body = body
            self.headers = {"Content-Type": content_type}

        def read(self) -> bytes:
            return self._body.encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    # 3. TideVerse-like relay where /v1beta/models ONLY returns image Gemini models:
    #    Even if user selected "gemini" protocol with /v1beta, it automatically falls back to /v1/models (or /api/pricing)!
    def tideverse_mock(req, timeout=15.0):
        url = req.full_url
        if "/v1beta/models" in url:
            return _MockResp(
                json.dumps(
                    {
                        "models": [
                            {"name": "models/gemini-3-pro-image", "supportedGenerationMethods": ["generateContent"]},
                            {"name": "models/gemini-3.1-flash-image", "supportedGenerationMethods": ["generateContent"]},
                        ]
                    }
                )
            )
        if url == "https://www.tideverse.cn/v1/models":
            return _MockResp(
                json.dumps(
                    {
                        "data": [
                            {"id": "gemini-3-pro-image"},
                            {"id": "Seedance 2.0"},
                            {"id": "gemini-2.5-flash"},
                            {"id": "claude-sonnet-4-6"},
                            {"id": "deepseek-v4.1-flash"},
                        ]
                    }
                )
            )
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"error":"not found"}'))

    monkeypatch.setattr(urllib.request, "urlopen", tideverse_mock)
    ml_gem_relay = fetch_models(
        base_url="https://www.tideverse.cn/v1beta",
        api_key="sk-tide",
        provider="gemini",
    )
    assert ml_gem_relay.ok is True
    assert ml_gem_relay.models == ["claude-sonnet-4-6", "deepseek-v4.1-flash", "gemini-2.5-flash"]
    assert ml_gem_relay.filtered_non_chat == 2
    assert "自动路由" in ml_gem_relay.source_note

    # 4. Auto-routing relay with empty /v1/models falls back to New-API /api/pricing catalog
    def pricing_fallback_mock(req, timeout=15.0):
        url = req.full_url
        if url == "https://relay-pricing.example.com/v1/models":
            return _MockResp(json.dumps({"data": []}))
        if url == "https://relay-pricing.example.com/api/pricing":
            return _MockResp(
                json.dumps(
                    {
                        "data": [
                            {"model_name": "gemini-2.5-flash", "supported_endpoint_types": ["openai"]},
                            {"model_name": "gemini-3-pro-image", "supported_endpoint_types": ["gemini"]},
                            {"model_name": "Seedance 2.0", "supported_endpoint_types": ["openai-video"]},
                        ]
                    }
                )
            )
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr(urllib.request, "urlopen", pricing_fallback_mock)
    ml_pricing = fetch_models(
        base_url="https://relay-pricing.example.com/pricing",
        api_key="sk-tide",
        provider="auto",
    )
    assert ml_pricing.ok is True
    assert ml_pricing.models == ["gemini-2.5-flash"]
    assert "/api/pricing" in ml_pricing.source_note

    # 5. Auto-routing completion: Claude falls back from /chat/completions (404) -> /messages;
    #    Responses-only GPT falls back to /responses; 401 stops immediately without retrying.
    called_urls: list[str] = []

    def auto_route_completion_mock(req, timeout=15.0):
        url = req.full_url
        called_urls.append(url)
        if "authfail.example.com" in url:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"invalid token"}'))
        if url.endswith("/v1/messages"):
            return _MockResp(json.dumps({"content": [{"type": "text", "text": "呵呵……台面下的安排，已然就绪。"}]}))
        if url.endswith("/v1/responses"):
            return _MockResp(json.dumps({"output_text": "原来如此……看来演员们都到齐了呢。"}))
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"error":"use native route"}'))

    monkeypatch.setattr(urllib.request, "urlopen", auto_route_completion_mock)

    gt_claude = test_generation(
        "今天天气不错",
        base_url="https://smart-relay.example.com/pricing",
        api_key="sk-tide",
        model="claude-sonnet-4-6",
        provider="auto",
    )
    assert gt_claude.ok is True
    assert gt_claude.route_used == "auto->anthropic"
    assert "台面下" in gt_claude.output

    gt_resp = test_generation(
        "今天天气不错",
        base_url="https://smart-relay.example.com/v1",
        api_key="sk-tide",
        model="gpt-6-luna",
        provider="auto",
    )
    assert gt_resp.ok is True
    assert gt_resp.route_used == "auto->responses"
    assert "演员们都到齐了" in gt_resp.output

    called_urls.clear()
    gt_401 = test_generation(
        "今天天气不错",
        base_url="https://authfail.example.com/v1",
        api_key="sk-bad",
        model="claude-sonnet-4-6",
        provider="auto",
    )
    assert gt_401.ok is False
    assert len(called_urls) == 1  # Must not spam retries on 401 invalid token


def test_v131_smartrouter_error_no_hang_and_find_working_model(monkeypatch):
    import socket
    import urllib.error
    import urllib.request
    from kiseki_core import fetch_models, find_working_model, test_generation

    calls: list[str] = []

    class _MockResp:
        def __init__(self, body: str, content_type: str = "application/json") -> None:
            self._buf = io.BytesIO(body.encode("utf-8"))
            self.headers = {"Content-Type": content_type}

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def smart_relay_urlopen(req, timeout=15.0):
        url = req.full_url
        calls.append(url)
        if url == "https://tideverse.cn/v1/models":
            return _MockResp(
                json.dumps(
                    {
                        "data": [
                            {"id": "gemini-3.7-flash-high"},
                            {"id": "gemini-3.7-flash"},
                            {"id": "gemini-3-pro-preview"},
                            {"id": "gemini-2.5-pro"},
                            {"id": "gemini-2.5-flash"},
                        ]
                    }
                )
            )
        if url == "https://tideverse.cn/v1/chat/completions":
            body = json.loads(req.data.decode("utf-8"))
            model = body.get("model", "")
            if model == "gemini-3.7-flash":
                raise urllib.error.HTTPError(
                    url,
                    503,
                    "Service Unavailable",
                    {},
                    io.BytesIO(
                        json.dumps(
                            {"error": {"message": "smartrouter: no eligible automatic route（原因：超出此 Key 的价格上限）"}}
                        ).encode("utf-8")
                    ),
                )
            if model == "gemini-3.7-flash-high":
                raise urllib.error.HTTPError(
                    url,
                    404,
                    "Not Found",
                    {},
                    io.BytesIO(
                        json.dumps(
                            {"error": {"message": "本站当前不提供模型 gemini-3.7-flash-high（可能已下线）"}}
                        ).encode("utf-8")
                    ),
                )
            if model == "gemini-2.5-pro":
                raise socket.timeout("timed out")
            if model == "gemini-2.5-flash":
                return _MockResp(
                    json.dumps({"choices": [{"message": {"content": "呵呵……台面下的安排已经就绪。"}}]})
                )
        raise AssertionError(f"Unexpected fallback request made: {url}")

    monkeypatch.setattr(urllib.request, "urlopen", smart_relay_urlopen)

    # 1. Price cap 503 must stop on first attempt (no 3x retry & no masking) + show hint
    calls.clear()
    gt_cap = test_generation(
        "你好",
        base_url="https://tideverse.cn/v1",
        api_key="sk-tide",
        model="gemini-3.7-flash",
        provider="auto",
    )
    assert gt_cap.ok is False
    assert len(calls) == 1
    assert "价格上限" in (gt_cap.error or "")
    assert "💡" in (gt_cap.error or "")

    # 2. Retired model 404 must stop on first attempt + show hint
    calls.clear()
    gt_404 = test_generation(
        "你好",
        base_url="https://tideverse.cn/v1",
        api_key="sk-tide",
        model="gemini-3.7-flash-high",
        provider="auto",
    )
    assert gt_404.ok is False
    assert len(calls) == 1
    assert "不提供模型" in (gt_404.error or "")
    assert "💡" in (gt_404.error or "")

    # 3. Timeout must stop on first attempt (no 60s 3x hang)
    calls.clear()
    gt_to = test_generation(
        "你好",
        base_url="https://tideverse.cn/v1",
        api_key="sk-tide",
        model="gemini-2.5-pro",
        provider="auto",
    )
    assert gt_to.ok is False
    assert len(calls) == 1

    # 4. TideVerse single-family Gemini list attaches product-group/tier source_note
    ml = fetch_models(base_url="https://tideverse.cn/v1", api_key="sk-tide", provider="auto")
    assert ml.ok is True
    assert "产品分组" in ml.source_note

    # 5. find_working_model prioritizes gemini-2.5-flash or skips failing models
    probe = find_working_model(
        base_url="https://tideverse.cn/v1",
        api_key="sk-tide",
        provider="auto",
        models=["gemini-3.7-flash-high", "gemini-3.7-flash", "gemini-2.5-flash"],
    )
    assert probe.ok is True
    assert probe.model == "gemini-2.5-flash"
    assert probe.route_used == "auto->openai"
    assert probe.tested_count == 1

    # Also verify skipping when prioritized model itself fails (e.g. if gemini-2.5-flash is absent)
    def skip_first_urlopen(req, timeout=15.0):
        url = req.full_url
        if url.endswith("/chat/completions"):
            m = json.loads(req.data.decode("utf-8")).get("model")
            if m == "gemini-3.7-flash":
                raise urllib.error.HTTPError(
                    url,
                    503,
                    "Service Unavailable",
                    {},
                    io.BytesIO(json.dumps({"error": {"message": "smartrouter: 超出此 Key 的价格上限"}}).encode("utf-8")),
                )
            if m == "gemini-2.5-flash":
                return _MockResp(json.dumps({"choices": [{"message": {"content": "真相在台面下。"}}]}))
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr(urllib.request, "urlopen", skip_first_urlopen)
    probe2 = find_working_model(
        base_url="https://tideverse.cn/v1",
        api_key="sk-tide",
        provider="auto",
        models=["gemini-3.7-flash", "gemini-2.5-flash"],
    )
    assert probe2.ok is True and probe2.model == "gemini-2.5-flash"


def test_v132_output_lang_zh_ja_and_anti_japanese_drift_guard(monkeypatch, tmp_path):
    import urllib.request
    from kiseki_core import count_japanese_kana, is_japanese_drift, test_generation

    # 1. Kana counter and drift detector
    assert count_japanese_kana("台面上不过如此，真相在台面下。") == 0
    assert is_japanese_drift("台面上不过如此，真相在台面下。", allow_japanese=True) is False
    # One short Japanese interjection + Chinese body must NOT trigger drift when allow_japanese=True
    assert count_japanese_kana("なるほど……看来这几方终究还是凑到同一张桌子前了，真正在台面下推动的恐怕早另有其人。") == 4
    assert is_japanese_drift("なるほど……看来这几方终究还是凑到同一张桌子前了，真正在台面下推动的恐怕早另有其人。", allow_japanese=True) is False
    # Full Japanese drift MUST be detected
    drifted_jp = "表向きはその案で進めるように見えるが、水面下ではすでにすべてが動いていたのだ。"
    assert count_japanese_kana(drifted_jp) >= 20
    assert is_japanese_drift(drifted_jp, allow_japanese=True) is True
    assert is_japanese_drift("まさか……真相", allow_japanese=False) is True

    # 2. Mocked LLM: test zh anti-drift repair pass & ja direct pass
    payloads_seen: list[dict] = []

    class _MockResp:
        def __init__(self, body: dict) -> None:
            self._buf = io.BytesIO(json.dumps(body, ensure_ascii=False).encode("utf-8"))
            self.headers = {"Content-Type": "application/json"}

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def lang_mock_urlopen(req, timeout=15.0):
        body = json.loads(req.data.decode("utf-8"))
        payloads_seen.append(body)
        sys_msg = body["messages"][0]["content"]
        if "错误地输出了日文" in sys_msg:
            return _MockResp({"choices": [{"message": {"content": "呵呵……台面上看来是那般推进，可真正在台面下推动一切的，恐怕早就另有人在。"}}]})
        if "英雄伝説" in sys_msg or "軌跡シリーズ" in sys_msg:
            return _MockResp({"choices": [{"message": {"content": drifted_jp}}]})
        # First zh call pretends to drift into Japanese on long input
        return _MockResp({"choices": [{"message": {"content": drifted_jp}}]})

    monkeypatch.setattr(urllib.request, "urlopen", lang_mock_urlopen)

    # 2a) output_lang="zh" triggers automatic repair -> returns Chinese with +zh_guard
    res_zh = test_generation(
        "一段很长很长的需要改写的文案内容……",
        base_url="https://mock.local/v1",
        api_key="sk-test",
        model="gemini-2.5-flash",
        provider="auto",
        output_lang="zh",
    )
    assert res_zh.ok is True
    assert res_zh.route_used == "auto->openai+zh_guard"
    assert count_japanese_kana(res_zh.output) == 0
    assert "台面下" in res_zh.output
    assert len(payloads_seen) == 2

    # 2b) output_lang="ja" uses Japanese prompt & skips zh_guard in 1 call
    payloads_seen.clear()
    res_ja = test_generation(
        "让产品部和工程部下周把方案定下来。",
        base_url="https://mock.local/v1",
        api_key="sk-test",
        model="gemini-2.5-flash",
        provider="auto",
        output_lang="ja",
    )
    assert res_ja.ok is True
    assert res_ja.route_used == "auto->openai"
    assert res_ja.output == drifted_jp
    assert len(payloads_seen) == 1
    assert "英雄伝説" in payloads_seen[0]["messages"][0]["content"]

    # 3. KisekiConfig persists llm_output_lang across save/load and clamps invalid values
    cfg_file = tmp_path / "cfg_lang.json"
    cfg = KisekiConfig(llm_output_lang="ja")
    save_config(cfg, cfg_file)
    loaded = load_config(cfg_file)
    assert loaded.llm_output_lang == "ja"

    cfg_bad = KisekiConfig(llm_output_lang="fr").normalized()
    assert cfg_bad.llm_output_lang == "zh"







