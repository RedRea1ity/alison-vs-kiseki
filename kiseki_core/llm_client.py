"""Multi-provider & Auto-Routing Relay LLM client
(Auto-Router / TideVerse / New-API / One-API / OpenAI-compat / Anthropic Claude / Google Gemini)
with smart URL sanitization, non-chat model filtering, model discovery, connectivity & generation testing.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .config import KisekiConfig
from .engine import KisekiEngine, KisekiResult
from .presets import KISEKI_SYSTEM_PROMPT, KISEKI_SYSTEM_PROMPT_JA, LEVELS, SCENES

PROVIDER_PRESETS: list[dict[str, str]] = [
    {
        "id": "tideverse",
        "name": "潮汐宇宙 (TideVerse · 自动路由)",
        "protocol": "auto",
        "base_url": "https://www.tideverse.cn/v1",
        "default_model": "gemini-2.5-flash",
    },
    {
        "id": "auto_relay",
        "name": "通用自动路由中转 (New-API / One-API)",
        "protocol": "auto",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "protocol": "openai_compat",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "protocol": "openai_compat",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
    },
    {
        "id": "siliconflow",
        "name": "硅基流动",
        "protocol": "openai_compat",
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "Qwen/Qwen2.5-7B-Instruct",
    },
    {
        "id": "qwen",
        "name": "通义千问",
        "protocol": "openai_compat",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
    },
    {
        "id": "zhipu",
        "name": "智谱 GLM",
        "protocol": "openai_compat",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4-flash",
    },
    {
        "id": "kimi",
        "name": "Moonshot Kimi",
        "protocol": "openai_compat",
        "base_url": "https://api.moonshot.cn/v1",
        "default_model": "moonshot-v1-8k",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter (自动路由)",
        "protocol": "auto",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4o-mini",
    },
    {
        "id": "anthropic",
        "name": "Claude (Anthropic 官方)",
        "protocol": "anthropic",
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-5-haiku-latest",
    },
    {
        "id": "gemini",
        "name": "Gemini (Google 官方)",
        "protocol": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "default_model": "gemini-2.5-flash",
    },
    {
        "id": "ollama",
        "name": "Ollama 本地",
        "protocol": "openai_compat",
        "base_url": "http://localhost:11434/v1",
        "default_model": "qwen2.5:7b",
    },
]

_THINK_TAG_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_VERSION_SUFFIX_RE = re.compile(r"/v\d+(?:beta\d*)?$", re.IGNORECASE)

# Strip accidental pasted web dashboard/docs paths (e.g. https://www.tideverse.cn/pricing)
_WEB_UI_PATHS = (
    "/pricing",
    "/docs",
    "/console",
    "/dashboard",
    "/panel",
    "/token",
    "/tokens",
    "/keys",
    "/login",
    "/register",
    "/about",
    "/playground",
)

# Identify non-text-chat models (image gen, video gen, embeddings, audio/TTS, moderation)
_NON_CHAT_PATTERNS = (
    "image",
    "img-",
    "dall-e",
    "dalle",
    "midjourney",
    "mj_",
    "flux",
    "seedream",
    "seedance",
    "nano-banana",
    "ideogram",
    "kolors",
    "stable-diffusion",
    "sdxl",
    "video",
    "sora",
    "veo",
    "kling",
    "runway",
    "luma",
    "pika",
    "vidu",
    "embedding",
    "embed-",
    "bge-",
    "rerank",
    "whisper",
    "tts",
    "speech",
    "audio",
    "transcribe",
    "moderation",
    "suno",
    "udio",
    "宽审版",
    "480-720p",
    "480-4k",
    "720p",
    "minimax h3",
)


class LLMClientError(RuntimeError):
    """Raised when an LLM API call cannot complete."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        is_html: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.is_html = is_html


@dataclass
class ModelListResult:
    ok: bool
    models: list[str] = field(default_factory=list)
    filtered_non_chat: int = 0
    latency_ms: int = 0
    endpoint: str = ""
    source_note: str = ""
    error: str | None = None
    is_html: bool = False
    status_code: int | None = None


@dataclass
class ConnectionTestResult:
    ok: bool
    latency_ms: int = 0
    model_count: int = 0
    models: list[str] = field(default_factory=list)
    message: str = ""
    error: str | None = None


@dataclass
class GenerationTestResult:
    ok: bool
    sample_input: str = ""
    output: str = ""
    latency_ms: int = 0
    model: str = ""
    provider: str = ""
    route_used: str = ""
    error: str | None = None


@dataclass
class AutoProbeResult:
    ok: bool
    model: str = ""
    route_used: str = ""
    latency_ms: int = 0
    tested_count: int = 0
    models: list[str] = field(default_factory=list)
    skipped_notes: list[str] = field(default_factory=list)
    message: str = ""
    error: str | None = None


def is_non_chat_model(model_id: str) -> bool:
    """Return True if model_id is clearly an image/video/embedding/audio model."""
    low = (model_id or "").strip().lower()
    if not low:
        return True
    return any(tok in low for tok in _NON_CHAT_PATTERNS)


def filter_chat_models(models: list[str]) -> tuple[list[str], int]:
    """Filter out image/video/embedding models; if everything gets filtered, keep raw list."""
    unique = sorted(set(m.strip() for m in models if m and m.strip()))
    chat = [m for m in unique if not is_non_chat_model(m)]
    if not chat:
        return unique, 0
    return chat, len(unique) - len(chat)


def _is_non_retryable_route_error(exc: LLMClientError) -> bool:
    """Stop retrying alternative endpoints on auth/quota/price-cap/timeout/model-unavailable errors."""
    if exc.status_code in (401, 402, 403, 429):
        return True
    low = str(exc).lower()
    markers = (
        "timed out",
        "timeout",
        "smartrouter",
        "价格上限",
        "不提供模型",
        "已下线",
        "model_not_found",
        "insufficient_quota",
        "quota",
        "balance",
        "余额",
        "rate limit",
        "limit exceeded",
    )
    return any(tok in low for tok in markers)


def _enrich_relay_error(message: str) -> str:
    msg = message or "请求失败"
    if "价格上限" in msg or "smartrouter" in msg.lower():
        if "💡" not in msg:
            msg += "\n💡 提示：该模型超出当前中转站 Key 的档位/价格上限或无可用上游线路，请换选低价模型（如 gemini-2.5-flash），或点击「🎯 自动挑可用模型」；若需高档模型请在控制台创建 Pro/Max Key。"
    elif any(k in msg for k in ("不提供模型", "已下线", "model_not_found")):
        if "💡" not in msg:
            msg += "\n💡 提示：该模型在当前中转站已下线或不在当前 Key 绑定的产品分组内，请点击「🎯 自动挑可用模型」自动锁定可用模型。"
    return msg


def _rank_probe_candidates(models: list[str]) -> list[str]:
    """Rank chat models so affordable, stable flash/mini/haiku models are probed first."""
    preferred_exact = {
        "gemini-2.5-flash",
        "deepseek-chat",
        "deepseek-v4.1-flash",
        "gpt-4o-mini",
        "claude-haiku-4-5",
        "claude-3-5-haiku-20241022",
        "qwen-plus",
        "glm-4-flash",
    }
    unique = sorted(set(m.strip() for m in models if m and m.strip() and not is_non_chat_model(m)))

    def score(m: str) -> tuple[int, str]:
        low = m.lower()
        if low in preferred_exact:
            return (0, low)
        has_fast = any(tok in low for tok in ("flash", "mini", "haiku"))
        has_heavy = any(tok in low for tok in ("high", "preview", "thinking"))
        if has_fast and not has_heavy:
            return (1, low)
        if has_fast:
            return (2, low)
        if not has_heavy and not any(tok in low for tok in ("opus", "pro")):
            return (3, low)
        return (4, low)

    return sorted(unique, key=score)


def _apply_tideverse_hint(res: ModelListResult, origin: str) -> ModelListResult:
    if (
        res.ok
        and res.models
        and not res.source_note
        and "tideverse.cn" in (origin or "").lower()
    ):
        lows = [m.lower() for m in res.models]
        if all(m.startswith("gemini-") for m in lows) and not any("gemini-4" in m for m in lows):
            res.source_note = (
                "潮汐宇宙单个 Key 仅返回所绑定「产品分组×档位」内的模型"
                "（如 Gemini 4 需 gemini:max 档位，Claude/GPT 需建对应分组 Key）"
            )
    return res


def _is_local_url(base_url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(base_url).hostname or "").lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith(("192.168.", "10.", "172.16."))


def _get_origin(base_url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    except Exception:
        pass
    return base_url.rstrip("/")


def sanitize_base_url(base_url: str, fallback: str = "https://api.openai.com/v1") -> str:
    """Clean trailing slashes, leaf API paths, and accidental web dashboard paths like /pricing."""
    url = (base_url or fallback).strip()
    if not url:
        url = fallback
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    path = (parsed.path or "").rstrip("/")
    # Strip leaf API suffixes
    for suffix in ("/chat/completions", "/completions", "/responses", "/messages", "/models"):
        if path.lower().endswith(suffix):
            path = path[: -len(suffix)].rstrip("/")
    # Strip accidental pasted site paths (/pricing, /docs, /console, ...)
    for ui_path in _WEB_UI_PATHS:
        if path.lower() == ui_path or path.lower().startswith(ui_path + "/"):
            path = ""
            break
    return f"{parsed.scheme}://{parsed.netloc}{path}".rstrip("/")


def _is_official_google(base_url: str) -> bool:
    host = (urllib.parse.urlparse(base_url).hostname or "").lower()
    return "generativelanguage.googleapis.com" in host


def _is_official_anthropic(base_url: str) -> bool:
    host = (urllib.parse.urlparse(base_url).hostname or "").lower()
    return host == "api.anthropic.com"


def resolve_api_key(
    configured_key: str,
    *,
    provider: str = "auto",
    base_url: str = "",
) -> str:
    """Resolve API key from config first, then provider-appropriate env vars."""
    key = (configured_key or "").strip()
    if key:
        return key
    if os.environ.get("KISEKI_API_KEY", "").strip():
        return os.environ["KISEKI_API_KEY"].strip()
    if provider == "anthropic" or _is_official_anthropic(base_url):
        return os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if provider == "gemini" or _is_official_google(base_url):
        return (
            os.environ.get("GEMINI_API_KEY", "").strip()
            or os.environ.get("GOOGLE_API_KEY", "").strip()
        )
    env_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if env_key:
        return env_key
    if _is_local_url(base_url):
        return "ollama"
    return ""


def _looks_like_html(text: str, content_type: str = "") -> bool:
    ct = (content_type or "").lower()
    if "text/html" in ct or "application/xhtml" in ct:
        return True
    trimmed = (text or "").lstrip().lower()
    return trimmed.startswith(("<!doctype", "<html", "<head", "<body", "<script"))


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
    timeout: float = 15.0,
) -> tuple[Any, int]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req_headers = {
        "Accept": "application/json",
        "User-Agent": "KisekiLang-Client/1.3.2",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)

    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=max(3.0, float(timeout))) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            resp_headers = getattr(resp, "headers", None)
            content_type = resp_headers.get("Content-Type", "") if resp_headers else ""
            elapsed_ms = int((time.perf_counter() - start) * 1000)
    except urllib.error.HTTPError as exc:
        detail = ""
        ct = exc.headers.get("Content-Type", "") if exc.headers else ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        if _looks_like_html(detail, ct):
            raise LLMClientError(
                f"HTTP {exc.code}: 接口返回了 HTML 网页而非 JSON（请检查 Base URL 是否缺少 /v1 或被防火墙拦截）",
                status_code=exc.code,
                is_html=True,
            ) from exc
        extracted = ""
        try:
            err_obj = json.loads(detail)
            if isinstance(err_obj, dict):
                if isinstance(err_obj.get("error"), dict):
                    extracted = str(err_obj["error"].get("message") or "").strip()
                elif err_obj.get("message"):
                    extracted = str(err_obj.get("message") or "").strip()
        except Exception:
            pass
        msg_body = (extracted or detail.strip())[:220] or str(exc.reason)
        raise LLMClientError(
            f"HTTP {exc.code}: {msg_body}",
            status_code=exc.code,
        ) from exc
    except urllib.error.URLError as exc:
        raise LLMClientError(f"网络请求失败: {exc.reason}") from exc
    except Exception as exc:
        raise LLMClientError(f"请求异常: {exc}") from exc

    if _looks_like_html(raw, content_type):
        raise LLMClientError(
            f"接口返回了 HTML 网页而非 JSON（常见原因：Base URL 填成官网首页或缺少 /v1、路径不匹配、或被 Cloudflare 拦截；请求地址: {url}）",
            is_html=True,
        )

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        preview = raw.strip()[:100].replace("\n", " ")
        raise LLMClientError(f"响应不是有效 JSON（{exc.msg}），返回片段：{preview}") from exc
    return parsed, elapsed_ms


def _clean_model_output(text: str) -> str:
    return _THINK_TAG_RE.sub("", text or "").strip()


def _candidate_endpoints(base: str, leaf: str, default_version: str = "/v1") -> list[str]:
    beta_match = re.search(r"/v\d+beta\d*$", base, re.IGNORECASE)
    if default_version == "/v1" and beta_match:
        stripped = base[: beta_match.start()]
        return [f"{stripped}/v1{leaf}", f"{base}{leaf}"]
    if default_version == "/v1beta" and re.search(r"/v1$", base, re.IGNORECASE):
        stripped = base[:-3]
        return [f"{stripped}/v1beta{leaf}", f"{base}{leaf}"]
    if _VERSION_SUFFIX_RE.search(base):
        return [f"{base}{leaf}"]
    return [f"{base}{default_version}{leaf}", f"{base}{leaf}"]


def _extract_models_from_payload(data: Any) -> list[str]:
    models: list[str] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, str) and item.strip():
                models.append(item.strip())
            elif isinstance(item, dict):
                mid = item.get("id") or item.get("model_name") or item.get("name")
                if mid:
                    models.append(str(mid).strip())
        return sorted(set(models))

    if isinstance(data, dict):
        for key in ("data", "models"):
            arr = data.get(key)
            if isinstance(arr, list):
                for item in arr:
                    if isinstance(item, str) and item.strip():
                        models.append(item.strip())
                    elif isinstance(item, dict):
                        # New-API /api/pricing items have supported_endpoint_types & model_name
                        eps = item.get("supported_endpoint_types")
                        if isinstance(eps, list) and eps:
                            if "openai" not in eps and "anthropic" not in eps and "gemini" not in eps:
                                continue
                            if "openai-video" in eps or "image-generation" in eps:
                                continue
                        mid = item.get("id") or item.get("model_name") or item.get("name")
                        if mid:
                            models.append(str(mid).strip())
    return sorted(set(models))


def _fetch_newapi_pricing_models(origin: str, timeout: float) -> tuple[list[str], int, str] | None:
    """Fallback catalog lookup for New-API / One-API / TideVerse relays exposing /api/pricing."""
    endpoint = f"{origin}/api/pricing"
    try:
        data, ms = _http_json(endpoint, timeout=timeout)
    except LLMClientError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        return None
    raw_models = _extract_models_from_payload(data)
    chat_models, _ = filter_chat_models(raw_models)
    if not chat_models:
        return None
    return chat_models, ms, endpoint


_KANA_RE = re.compile(r"[\u3040-\u309F\u30A0-\u30FF]")
_REPAIR_ZH_SYSTEM_PROMPT = (
    "你刚才错误地输出了日文！请将用户提供的这段轨言轨语完整改写为纯简体中文，"
    "完整保留轨迹谜语人腔调、遮蔽、报菜名、原有信息以及所有 @提及/[表情]/Emoji/URL。"
    "严禁保留任何日文句子或平假名/片假名！只输出最终简体中文结果。"
)


def count_japanese_kana(text: str) -> int:
    """Count Japanese Hiragana + Katakana characters in text."""
    return len(_KANA_RE.findall(text or ""))


def is_japanese_drift(text: str, *, allow_japanese: bool = True) -> bool:
    """Detect whether an LLM response drifted into full Japanese output."""
    compact = re.sub(r"\s+", "", text or "")
    if not compact:
        return False
    kana = count_japanese_kana(compact)
    ratio = kana / len(compact)
    if not allow_japanese:
        return kana >= 6 or (kana >= 3 and ratio > 0.15)
    return kana >= 18 or (kana >= 8 and ratio > 0.12)


def _build_system_prompt(output_lang: str, allow_japanese: bool) -> str:
    if output_lang == "ja":
        return KISEKI_SYSTEM_PROMPT_JA
    if not allow_japanese:
        return (
            KISEKI_SYSTEM_PROMPT
            + "\n严格补充：本次已禁用日语感叹词，输出中严禁出现任何日文平假名或片假名，必须 100% 为纯简体中文。"
        )
    return KISEKI_SYSTEM_PROMPT


def _build_user_prompt(
    text: str,
    *,
    level: str,
    scene: str,
    enable_roll_call: bool,
    allow_japanese: bool,
    preserve_chat_tokens: bool,
    output_lang: str = "zh",
) -> str:
    level_name = str(LEVELS.get(level, LEVELS["standard"])["name"])
    scene_name = str(SCENES.get(scene, SCENES["auto"])["name"])
    if output_lang == "ja":
        return (
            f"以下の文章を「軌跡シリーズ」風の日本語セリフ（軌言軌語）に書き換えてください：\n"
            f"- 濃度レベル：{level_name}\n"
            f"- シーン：{scene_name}\n"
            f"- 複数勢力の列挙：{'有効（原文に登場する対象のみ）' if enable_roll_call else '無効'}\n"
            f"- チャット記号（URL/@メンション/[絵文字]/Emoji）：{'そのまま保持' if preserve_chat_tokens else '自由'}\n\n"
            f"原文：\n{text}\n\n"
            f"【指示】必ず自然な日本語（軌跡シリーズ風の口調）のみで書き換えて出力してください。"
        )
    jp_rule = (
        "仅可点缀极少量短词（如 まさか……），主体叙述与台词必须 100% 为简体中文"
        if allow_japanese
        else "严禁任何日文假名"
    )
    tail_ban = "" if allow_japanese else "且严禁包含任何日文假名！"
    return (
        f"请将以下原句改写为轨言轨语：\n"
        f"- 输出语言：简体中文（全文主体必须为简体中文，严禁长段漂移成日文）\n"
        f"- 轨化等级：{level_name}\n"
        f"- 场景取向：{scene_name}\n"
        f"- 多方报菜名：{'开启（仅限原句出现的多方）' if enable_roll_call else '关闭'}\n"
        f"- 日语感叹词：{jp_rule}\n"
        f"- 聊天标记（URL/@提及/[表情]/Emoji）：{'原样保留' if preserve_chat_tokens else '可自由处理'}\n\n"
        f"原句：\n{text}\n\n"
        f"【重要提醒】无论原句多长，请严格使用简体中文输出改写后的轨言轨语，切勿输出整段日文！{tail_ban}"
    )


def fetch_models(
    *,
    base_url: str,
    api_key: str,
    provider: str = "auto",
    timeout: float = 12.0,
) -> ModelListResult:
    """Query remote API for usable text-chat models with auto-routing & New-API /api/pricing support."""
    clean_base = sanitize_base_url(base_url)
    origin = _get_origin(clean_base)
    key = resolve_api_key(api_key, provider=provider, base_url=clean_base)
    if not key and not _is_local_url(clean_base):
        return ModelListResult(ok=False, error="未配置 API Key（本地 Ollama 可留空）")

    effective_proto = provider or "auto"
    if effective_proto == "auto":
        if _is_official_anthropic(clean_base):
            effective_proto = "anthropic"
        elif _is_official_google(clean_base):
            effective_proto = "gemini"

    try:
        if effective_proto == "anthropic":
            headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            candidates = _candidate_endpoints(clean_base, "/models", "/v1")
            last_err: LLMClientError | None = None
            for endpoint in candidates:
                try:
                    data, ms = _http_json(endpoint, headers=headers, timeout=timeout)
                    raw_models = _extract_models_from_payload(data)
                    chat_models, dropped = filter_chat_models(raw_models)
                    return ModelListResult(
                        ok=True,
                        models=chat_models,
                        filtered_non_chat=dropped,
                        latency_ms=ms,
                        endpoint=endpoint,
                    )
                except LLMClientError as exc:
                    last_err = exc
                    if not exc.is_html and exc.status_code not in (404, 405):
                        break
            return ModelListResult(
                ok=False,
                endpoint=candidates[0],
                error=str(last_err) if last_err else "查询 Claude 模型失败",
                is_html=bool(last_err and last_err.is_html),
                status_code=last_err.status_code if last_err else None,
            )

        if effective_proto == "gemini":
            headers = {"x-goog-api-key": key} if key else {}
            if key and not _is_official_google(clean_base):
                headers["Authorization"] = f"Bearer {key}"
            candidates = _candidate_endpoints(clean_base, "/models?pageSize=100", "/v1beta")
            last_err = None
            for endpoint in candidates:
                try:
                    data, ms = _http_json(endpoint, headers=headers, timeout=timeout)
                    raw_list = data.get("models") if isinstance(data, dict) else []
                    raw_models: list[str] = []
                    for item in raw_list or []:
                        if not isinstance(item, dict):
                            continue
                        methods = item.get("supportedGenerationMethods") or []
                        if methods and "generateContent" not in methods:
                            continue
                        name = str(item.get("name") or "").strip()
                        if name.startswith("models/"):
                            name = name[len("models/") :]
                        if name:
                            raw_models.append(name)

                    # On third-party relays (e.g. TideVerse), /v1beta/models often only exposes
                    # image-gen Gemini models! Detect this and automatically fall back to /v1/models.
                    chat_only = [m for m in raw_models if not is_non_chat_model(m)]
                    if not _is_official_google(clean_base) and not chat_only:
                        openai_fallback = fetch_models(
                            base_url=clean_base,
                            api_key=api_key,
                            provider="auto",
                            timeout=timeout,
                        )
                        if openai_fallback.ok and openai_fallback.models:
                            openai_fallback.source_note = (
                                "检测到该中转站 /v1beta 仅返回绘图类 Gemini 模型，已自动改用中转站自动路由拉取全部可用对话模型"
                            )
                            return openai_fallback

                    chat_models, dropped = filter_chat_models(raw_models)
                    return ModelListResult(
                        ok=True,
                        models=chat_models,
                        filtered_non_chat=dropped,
                        latency_ms=ms,
                        endpoint=endpoint,
                    )
                except LLMClientError as exc:
                    last_err = exc
                    if not exc.is_html and exc.status_code not in (404, 405):
                        break
            return ModelListResult(
                ok=False,
                endpoint=candidates[0],
                error=str(last_err) if last_err else "查询 Gemini 模型失败",
                is_html=bool(last_err and last_err.is_html),
                status_code=last_err.status_code if last_err else None,
            )

        # OpenAI-compatible OR Auto-Routing Relay (TideVerse / New-API / One-API / OpenRouter)
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        candidates = _candidate_endpoints(clean_base, "/models", "/v1")
        last_err = None
        for endpoint in candidates:
            try:
                data, ms = _http_json(endpoint, headers=headers, timeout=timeout)
                raw_models = _extract_models_from_payload(data)
                chat_only = [m for m in raw_models if not is_non_chat_model(m)]
                # If an auto-routing relay's /v1/models returned empty or only non-chat models,
                # check New-API/TideVerse public /api/pricing catalog!
                if effective_proto == "auto" and not chat_only:
                    pricing = _fetch_newapi_pricing_models(origin, timeout)
                    if pricing is not None:
                        p_models, p_ms, p_ep = pricing
                        return ModelListResult(
                            ok=True,
                            models=p_models,
                            filtered_non_chat=len(raw_models),
                            latency_ms=p_ms,
                            endpoint=p_ep,
                            source_note="已通过中转站 /api/pricing 自动路由目录获取可用对话模型",
                        )
                chat_models, dropped = filter_chat_models(raw_models)
                return _apply_tideverse_hint(
                    ModelListResult(
                        ok=True,
                        models=chat_models,
                        filtered_non_chat=dropped,
                        latency_ms=ms,
                        endpoint=endpoint,
                    ),
                    origin,
                )
            except LLMClientError as exc:
                last_err = exc
                if not exc.is_html and exc.status_code not in (404, 405):
                    break

        # Final auto-route fallback: New-API /api/pricing catalog (only if not 401 invalid token)
        if effective_proto == "auto" and (last_err is None or last_err.status_code != 401):
            pricing = _fetch_newapi_pricing_models(origin, timeout)
            if pricing is not None:
                p_models, p_ms, p_ep = pricing
                return ModelListResult(
                    ok=True,
                    models=p_models,
                    latency_ms=p_ms,
                    endpoint=p_ep,
                    source_note="已通过中转站 /api/pricing 目录获取可用对话模型",
                )

        return ModelListResult(
            ok=False,
            endpoint=candidates[0],
            error=str(last_err) if last_err else "查询模型列表失败",
            is_html=bool(last_err and last_err.is_html),
            status_code=last_err.status_code if last_err else None,
        )
    except LLMClientError as exc:
        return ModelListResult(ok=False, error=str(exc), is_html=exc.is_html, status_code=exc.status_code)


def _call_openai_chat(
    clean_base: str,
    key: str,
    model: str,
    user_prompt: str,
    timeout: float,
    system_prompt: str = KISEKI_SYSTEM_PROMPT,
) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.85,
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    parsed = None
    last_err: LLMClientError | None = None
    for endpoint in _candidate_endpoints(clean_base, "/chat/completions", "/v1"):
        try:
            parsed, _ = _http_json(endpoint, method="POST", headers=headers, payload=payload, timeout=timeout)
            break
        except LLMClientError as exc:
            last_err = exc
            if not exc.is_html and exc.status_code not in (404, 405):
                raise
    if not isinstance(parsed, dict):
        raise last_err or LLMClientError("OpenAI 兼容接口响应异常")

    try:
        msg = parsed["choices"][0]["message"]
        content = msg.get("content")
        if isinstance(content, list):
            text_out = "\n".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
        else:
            text_out = str(content or "")
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise LLMClientError(f"模型响应格式异常: {exc}") from exc

    cleaned = _clean_model_output(text_out)
    if not cleaned:
        raise LLMClientError("模型返回了空内容")
    return cleaned


def _call_openai_responses(
    clean_base: str,
    key: str,
    model: str,
    user_prompt: str,
    timeout: float,
    system_prompt: str = KISEKI_SYSTEM_PROMPT,
) -> str:
    """Support newer OpenAI /v1/responses-only models (e.g. Codex / GPT-5+ on relays)."""
    payload = {
        "model": model,
        "instructions": system_prompt,
        "input": user_prompt,
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    parsed = None
    last_err: LLMClientError | None = None
    for endpoint in _candidate_endpoints(clean_base, "/responses", "/v1"):
        try:
            parsed, _ = _http_json(endpoint, method="POST", headers=headers, payload=payload, timeout=timeout)
            break
        except LLMClientError as exc:
            last_err = exc
            if not exc.is_html and exc.status_code not in (404, 405):
                raise
    if not isinstance(parsed, dict):
        raise last_err or LLMClientError("Responses API 响应异常")

    text_out = str(parsed.get("output_text") or "")
    if not text_out and isinstance(parsed.get("output"), list):
        chunks: list[str] = []
        for item in parsed["output"]:
            if not isinstance(item, dict):
                continue
            for part in item.get("content") or []:
                if isinstance(part, dict) and part.get("text"):
                    chunks.append(str(part["text"]))
        text_out = "\n".join(chunks)

    cleaned = _clean_model_output(text_out)
    if not cleaned:
        raise LLMClientError("Responses API 返回了空内容")
    return cleaned


def _call_anthropic(
    clean_base: str,
    key: str,
    model: str,
    user_prompt: str,
    timeout: float,
    system_prompt: str = KISEKI_SYSTEM_PROMPT,
) -> str:
    payload = {
        "model": model,
        "max_tokens": 1024,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
        "temperature": 0.85,
    }
    headers = {
        "Content-Type": "application/json",
        "x-api-key": key,
        "anthropic-version": "2023-06-01",
    }
    if key and not _is_official_anthropic(clean_base):
        headers["Authorization"] = f"Bearer {key}"

    parsed = None
    last_err: LLMClientError | None = None
    for endpoint in _candidate_endpoints(clean_base, "/messages", "/v1"):
        try:
            parsed, _ = _http_json(endpoint, method="POST", headers=headers, payload=payload, timeout=timeout)
            break
        except LLMClientError as exc:
            last_err = exc
            if not exc.is_html and exc.status_code not in (404, 405):
                raise
    if not isinstance(parsed, dict):
        raise last_err or LLMClientError("Claude 响应异常")
    blocks = parsed.get("content") or []
    parts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
    cleaned = _clean_model_output("\n".join(parts))
    if not cleaned:
        raise LLMClientError("Claude 返回了空内容")
    return cleaned


def _call_gemini(
    clean_base: str,
    key: str,
    model: str,
    user_prompt: str,
    timeout: float,
    system_prompt: str = KISEKI_SYSTEM_PROMPT,
) -> str:
    model_id = model[len("models/") :] if model.startswith("models/") else model
    leaf = f"/models/{urllib.parse.quote(model_id, safe='')}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.85},
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["x-goog-api-key"] = key
        if not _is_official_google(clean_base):
            headers["Authorization"] = f"Bearer {key}"

    parsed = None
    last_err: LLMClientError | None = None
    for endpoint in _candidate_endpoints(clean_base, leaf, "/v1beta"):
        try:
            parsed, _ = _http_json(endpoint, method="POST", headers=headers, payload=payload, timeout=timeout)
            break
        except LLMClientError as exc:
            last_err = exc
            if not exc.is_html and exc.status_code not in (404, 405):
                raise
    if not isinstance(parsed, dict):
        raise last_err or LLMClientError("Gemini 响应异常")
    try:
        cands = parsed["candidates"]
        parts = cands[0]["content"]["parts"]
        text_out = "\n".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMClientError(f"Gemini 响应格式异常: {exc}") from exc
    cleaned = _clean_model_output(text_out)
    if not cleaned:
        raise LLMClientError("Gemini 返回了空内容")
    return cleaned


def _guard_zh_output(
    out_text: str,
    route_name: str,
    call_fn: Any,
    *,
    clean_base: str,
    resolved_key: str,
    clean_model: str,
    output_lang: str,
    allow_japanese: bool,
    timeout: float,
) -> tuple[str, str]:
    """If Chinese mode drifted into full Japanese on long passages, run 1 Chinese repair pass."""
    if output_lang != "zh" or not is_japanese_drift(out_text, allow_japanese=allow_japanese):
        return out_text, route_name
    repair_user = (
        "请将以下内容完整改写为纯简体中文（保留全部轨言轨语风格与聊天标记，严禁任何日文）：\n\n"
        f"{out_text}"
    )
    try:
        repaired = call_fn(
            clean_base,
            resolved_key,
            clean_model,
            repair_user,
            timeout,
            system_prompt=_REPAIR_ZH_SYSTEM_PROMPT,
        )
        if count_japanese_kana(repaired) < count_japanese_kana(out_text):
            return repaired, f"{route_name}+zh_guard"
    except LLMClientError:
        pass
    return out_text, route_name


def _transform_with_route(
    text: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    provider: str = "auto",
    output_lang: str = "zh",
    level: str = "standard",
    scene: str = "auto",
    allow_japanese: bool = True,
    enable_roll_call: bool = True,
    preserve_chat_tokens: bool = True,
    timeout: float = 20.0,
) -> tuple[str, str]:
    clean_base = sanitize_base_url(base_url)
    resolved_key = resolve_api_key(api_key, provider=provider, base_url=clean_base)
    if not resolved_key and not _is_local_url(clean_base):
        raise LLMClientError("未配置 API Key（请填写 API Key 或设置环境变量）")

    clean_model = (model or "").strip()
    if not clean_model:
        raise LLMClientError("未指定模型名称（可先点击“查询模型”自动获取）")

    if is_non_chat_model(clean_model):
        raise LLMClientError(
            f"当前所选模型「{clean_model}」属于绘图/视频/嵌入模型，无法用于文本改写，请换选对话模型（如 gemini-2.5-flash / deepseek / claude / gpt）。"
        )

    lang = output_lang if output_lang in ("zh", "ja") else "zh"
    sys_prompt = _build_system_prompt(lang, allow_japanese)
    user_prompt = _build_user_prompt(
        text,
        level=level,
        scene=scene,
        enable_roll_call=enable_roll_call,
        allow_japanese=allow_japanese,
        preserve_chat_tokens=preserve_chat_tokens,
        output_lang=lang,
    )

    def finish(out_text: str, route_name: str, fn: Any) -> tuple[str, str]:
        return _guard_zh_output(
            out_text,
            route_name,
            fn,
            clean_base=clean_base,
            resolved_key=resolved_key,
            clean_model=clean_model,
            output_lang=lang,
            allow_japanese=allow_japanese,
            timeout=timeout,
        )

    proto = provider or "auto"
    if proto == "anthropic":
        try:
            out = _call_anthropic(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
            return finish(out, "anthropic", _call_anthropic)
        except LLMClientError as exc:
            raise LLMClientError(_enrich_relay_error(str(exc)), status_code=exc.status_code, is_html=exc.is_html) from exc
    if proto == "gemini":
        try:
            out = _call_gemini(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
            return finish(out, "gemini", _call_gemini)
        except LLMClientError as exc:
            # On third-party relays (like TideVerse), Gemini text models often route via OpenAI /v1/chat/completions
            if not _is_official_google(clean_base) and not _is_non_retryable_route_error(exc):
                try:
                    out = _call_openai_chat(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
                    return finish(out, "openai_compat(fallback)", _call_openai_chat)
                except LLMClientError as exc2:
                    raise LLMClientError(_enrich_relay_error(str(exc2)), status_code=exc2.status_code, is_html=exc2.is_html) from exc2
            raise LLMClientError(_enrich_relay_error(str(exc)), status_code=exc.status_code, is_html=exc.is_html) from exc
    if proto == "openai_compat":
        try:
            out = _call_openai_chat(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
            return finish(out, "openai_compat", _call_openai_chat)
        except LLMClientError as exc:
            if not _is_non_retryable_route_error(exc) and ("responses" in str(exc).lower() or exc.status_code in (404, 405)):
                try:
                    out = _call_openai_responses(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
                    return finish(out, "openai_responses", _call_openai_responses)
                except LLMClientError:
                    pass
            raise LLMClientError(_enrich_relay_error(str(exc)), status_code=exc.status_code, is_html=exc.is_html) from exc

    # Auto-Routing Mode ("auto"): handles TideVerse, New-API, One-API, OpenRouter, & official hosts
    if _is_official_anthropic(clean_base):
        out = _call_anthropic(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
        return finish(out, "auto->anthropic", _call_anthropic)
    if _is_official_google(clean_base):
        out = _call_gemini(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
        return finish(out, "auto->gemini", _call_gemini)

    low_model = clean_model.lower()
    routes: list[tuple[str, Any]] = [("auto->openai", _call_openai_chat)]
    if "claude" in low_model:
        routes.append(("auto->anthropic", _call_anthropic))
    elif "gemini" in low_model:
        routes.append(("auto->gemini", _call_gemini))
    routes.append(("auto->responses", _call_openai_responses))

    first_meaningful_err: LLMClientError | None = None
    last_err: LLMClientError | None = None
    for route_name, fn in routes:
        try:
            out = fn(clean_base, resolved_key, clean_model, user_prompt, timeout, system_prompt=sys_prompt)
            return finish(out, route_name, fn)
        except LLMClientError as exc:
            last_err = exc
            if first_meaningful_err is None and not exc.is_html:
                first_meaningful_err = exc
            if _is_non_retryable_route_error(exc):
                raise LLMClientError(
                    _enrich_relay_error(str(exc)),
                    status_code=exc.status_code,
                    is_html=exc.is_html,
                ) from exc
    final_err = first_meaningful_err or last_err
    if final_err is not None:
        raise LLMClientError(
            _enrich_relay_error(str(final_err)),
            status_code=final_err.status_code,
            is_html=final_err.is_html,
        ) from final_err
    raise LLMClientError("自动路由所有协议均调用失败")


def transform_with_llm(
    text: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    provider: str = "auto",
    output_lang: str = "zh",
    level: str = "standard",
    scene: str = "auto",
    allow_japanese: bool = True,
    enable_roll_call: bool = True,
    preserve_chat_tokens: bool = True,
    timeout: float = 20.0,
) -> str:
    """Call Auto-Router, OpenAI-compat, Anthropic Claude, or Google Gemini API."""
    out, _route = _transform_with_route(
        text,
        base_url=base_url,
        api_key=api_key,
        model=model,
        provider=provider,
        output_lang=output_lang,
        level=level,
        scene=scene,
        allow_japanese=allow_japanese,
        enable_roll_call=enable_roll_call,
        preserve_chat_tokens=preserve_chat_tokens,
        timeout=timeout,
    )
    return out


def test_connection(
    *,
    base_url: str,
    api_key: str,
    model: str,
    provider: str = "auto",
    timeout: float = 12.0,
) -> ConnectionTestResult:
    """Verify API connectivity & auth; falls back to completion probe if /models is unavailable/HTML."""
    ml = fetch_models(base_url=base_url, api_key=api_key, provider=provider, timeout=timeout)
    if ml.ok:
        extra = f"（已过滤 {ml.filtered_non_chat} 个绘图/视频模型）" if ml.filtered_non_chat else ""
        note = f"；{ml.source_note}" if ml.source_note else ""
        return ConnectionTestResult(
            ok=True,
            latency_ms=ml.latency_ms,
            model_count=len(ml.models),
            models=ml.models,
            message=f"接口连通正常（{ml.latency_ms}ms · {len(ml.models)} 个可用对话模型{extra}{note}）",
        )

    if ml.is_html or ml.status_code in (404, 405, 501):
        start = time.perf_counter()
        try:
            _, route = _transform_with_route(
                "你好",
                base_url=base_url,
                api_key=api_key,
                model=model,
                provider=provider,
                level="mild",
                scene="brushoff",
                timeout=timeout,
            )
            ms = int((time.perf_counter() - start) * 1000)
            return ConnectionTestResult(
                ok=True,
                latency_ms=ms,
                model_count=0,
                models=[],
                message=f"接口连通正常（/models 未开放，已通过 {route} 对话探测成功 · {ms}ms）",
            )
        except LLMClientError as exc:
            return ConnectionTestResult(ok=False, error=str(exc))

    return ConnectionTestResult(ok=False, error=ml.error or "连接测试失败")


def test_generation(
    sample_text: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    provider: str = "auto",
    output_lang: str = "zh",
    level: str = "standard",
    scene: str = "auto",
    allow_japanese: bool = True,
    enable_roll_call: bool = True,
    preserve_chat_tokens: bool = True,
    timeout: float = 20.0,
) -> GenerationTestResult:
    """Execute a live Kiseki-lang generation smoke test and measure latency."""
    sample = (sample_text or "").strip() or "让产品部和工程部下周把方案定下来。"
    start = time.perf_counter()
    try:
        out, route = _transform_with_route(
            sample,
            base_url=base_url,
            api_key=api_key,
            model=model,
            provider=provider,
            output_lang=output_lang,
            level=level,
            scene=scene,
            allow_japanese=allow_japanese,
            enable_roll_call=enable_roll_call,
            preserve_chat_tokens=preserve_chat_tokens,
            timeout=timeout,
        )
        ms = int((time.perf_counter() - start) * 1000)
        return GenerationTestResult(
            ok=True,
            sample_input=sample,
            output=out,
            latency_ms=ms,
            model=model,
            provider=provider,
            route_used=route,
        )
    except LLMClientError as exc:
        ms = int((time.perf_counter() - start) * 1000)
        return GenerationTestResult(
            ok=False,
            sample_input=sample,
            latency_ms=ms,
            model=model,
            provider=provider,
            error=str(exc),
        )


def find_working_model(
    *,
    base_url: str,
    api_key: str,
    provider: str = "auto",
    models: list[str] | None = None,
    timeout: float = 8.0,
    max_probes: int = 6,
) -> AutoProbeResult:
    """Fetch (if needed), rank, and probe candidate chat models until one succeeds."""
    candidate_list = [m.strip() for m in (models or []) if m and m.strip()]
    if not candidate_list:
        ml = fetch_models(
            base_url=base_url,
            api_key=api_key,
            provider=provider,
            timeout=min(12.0, max(float(timeout), 8.0)),
        )
        if not ml.ok or not ml.models:
            return AutoProbeResult(ok=False, error=ml.error or "未能获取到可用候选模型")
        candidate_list = ml.models

    ranked = _rank_probe_candidates(candidate_list)
    if not ranked:
        return AutoProbeResult(ok=False, models=candidate_list, error="没有找到可用于文本对话的模型")

    to_try = ranked[: max(1, int(max_probes))]
    skipped: list[str] = []
    for idx, m in enumerate(to_try, start=1):
        start = time.perf_counter()
        try:
            _out, route = _transform_with_route(
                "你好",
                base_url=base_url,
                api_key=api_key,
                model=m,
                provider=provider,
                level="mild",
                scene="brushoff",
                timeout=timeout,
            )
            ms = int((time.perf_counter() - start) * 1000)
            msg = f"已自动锁定可用模型：{m}（{ms}ms · {route}）"
            if skipped:
                msg += f"，跳过 {len(skipped)} 个不可用/超价模型"
            return AutoProbeResult(
                ok=True,
                model=m,
                route_used=route,
                latency_ms=ms,
                tested_count=idx,
                models=candidate_list,
                skipped_notes=skipped,
                message=msg,
            )
        except LLMClientError as exc:
            if exc.status_code == 401:
                return AutoProbeResult(
                    ok=False,
                    tested_count=idx,
                    models=candidate_list,
                    error=str(exc),
                )
            short_reason = str(exc).splitlines()[0][:70]
            skipped.append(f"{m}: {short_reason}")

    return AutoProbeResult(
        ok=False,
        tested_count=len(to_try),
        models=candidate_list,
        skipped_notes=skipped,
        error=f"已探测 {len(to_try)} 个候选模型均不可用：{' | '.join(skipped[:3])}",
    )


def transform_auto(
    text: str,
    engine: KisekiEngine,
    config: KisekiConfig,
    *,
    seed: int | None = None,
    force_llm: bool = False,
    force_mode: str | None = None,
) -> KisekiResult:
    """Route transformation across local, llm_with_fallback, and llm_only modes."""
    mode = force_mode or ("llm_with_fallback" if force_llm and config.engine_mode == "local" else config.engine_mode)
    if mode == "local":
        return engine.transform(
            text,
            level=config.level,
            scene=config.scene,
            enable_roll_call=config.enable_roll_call,
            allow_japanese=config.allow_japanese,
            preserve_chat_tokens=config.preserve_chat_tokens,
            seed=seed,
        )

    local_preview = engine.transform(
        text,
        level=config.level,
        scene=config.scene,
        enable_roll_call=config.enable_roll_call,
        allow_japanese=config.allow_japanese,
        preserve_chat_tokens=config.preserve_chat_tokens,
        seed=seed,
    )
    try:
        llm_text = transform_with_llm(
            text,
            base_url=config.llm_base_url,
            api_key=config.llm_api_key,
            model=config.llm_model,
            provider=config.llm_provider,
            output_lang=config.llm_output_lang,
            level=config.level,
            scene=local_preview.scene if config.scene == "auto" else config.scene,
            allow_japanese=config.allow_japanese,
            enable_roll_call=config.enable_roll_call,
            preserve_chat_tokens=config.preserve_chat_tokens,
            timeout=config.llm_timeout,
        )
        return KisekiResult(
            original=text,
            transformed=llm_text,
            scene=local_preview.scene,
            level=local_preview.level,
            mode="llm",
            parties=local_preview.parties,
            masked_terms=local_preview.masked_terms,
            elements_used=["AI改写"],
            already_kiseki=local_preview.already_kiseki,
        )
    except LLMClientError as exc:
        if mode == "llm_only":
            return KisekiResult(
                original=text,
                transformed="",
                scene=local_preview.scene,
                level=local_preview.level,
                mode="llm_error",
                parties=local_preview.parties,
                masked_terms=local_preview.masked_terms,
                elements_used=[],
                already_kiseki=local_preview.already_kiseki,
                error=str(exc),
            )
        local_preview.mode = "llm_fallback_local"
        local_preview.error = str(exc)
        return local_preview
