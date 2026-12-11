"""Multi-provider LLM client (OpenAI-compat, Anthropic Claude, Google Gemini)
with model discovery, connectivity testing, generation testing, and 3-mode routing.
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

from .config import KisekiConfig
from .engine import KisekiEngine, KisekiResult
from .presets import KISEKI_SYSTEM_PROMPT, LEVELS, SCENES

PROVIDER_PRESETS: list[dict[str, str]] = [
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
        "name": "OpenRouter",
        "protocol": "openai_compat",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4o-mini",
    },
    {
        "id": "anthropic",
        "name": "Claude (Anthropic)",
        "protocol": "anthropic",
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-3-5-haiku-latest",
    },
    {
        "id": "gemini",
        "name": "Gemini (Google)",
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


class LLMClientError(RuntimeError):
    """Raised when an LLM API call cannot complete."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class ModelListResult:
    ok: bool
    models: list[str] = field(default_factory=list)
    latency_ms: int = 0
    endpoint: str = ""
    error: str | None = None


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
    error: str | None = None


def _is_local_url(base_url: str) -> bool:
    try:
        host = (urllib.parse.urlparse(base_url).hostname or "").lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith(("192.168.", "10.", "172.16."))


def resolve_api_key(
    configured_key: str,
    *,
    provider: str = "openai_compat",
    base_url: str = "",
) -> str:
    """Resolve API key from config first, then provider-appropriate env vars."""
    key = (configured_key or "").strip()
    if key:
        return key
    if os.environ.get("KISEKI_API_KEY", "").strip():
        return os.environ["KISEKI_API_KEY"].strip()
    if provider == "anthropic":
        return os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if provider == "gemini":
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


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict | None = None,
    timeout: float = 15.0,
) -> tuple[dict, int]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req_headers = {"User-Agent": "KisekiLang-Client/1.2.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)

    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=max(3.0, float(timeout))) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            elapsed_ms = int((time.perf_counter() - start) * 1000)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        raise LLMClientError(
            f"HTTP {exc.code}: {detail or exc.reason}", status_code=exc.code
        ) from exc
    except urllib.error.URLError as exc:
        raise LLMClientError(f"网络请求失败: {exc.reason}") from exc
    except Exception as exc:
        raise LLMClientError(f"请求异常: {exc}") from exc

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMClientError(f"响应不是有效 JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise LLMClientError("响应 JSON 根节点不是对象")
    return parsed, elapsed_ms


def _clean_model_output(text: str) -> str:
    cleaned = _THINK_TAG_RE.sub("", text or "").strip()
    return cleaned


def _normalize_openai_base(base_url: str) -> str:
    url = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
    for suffix in ("/chat/completions", "/completions", "/models"):
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
    return url


def _normalize_anthropic_base(base_url: str) -> str:
    url = (base_url or "https://api.anthropic.com/v1").strip().rstrip("/")
    for suffix in ("/messages", "/models"):
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
    return url


def _normalize_gemini_base(base_url: str) -> str:
    url = (base_url or "https://generativelanguage.googleapis.com/v1beta").strip().rstrip("/")
    if url.endswith("/models"):
        url = url[: -len("/models")].rstrip("/")
    return url


def _build_user_prompt(
    text: str,
    *,
    level: str,
    scene: str,
    enable_roll_call: bool,
    allow_japanese: bool,
    preserve_chat_tokens: bool,
) -> str:
    level_name = str(LEVELS.get(level, LEVELS["standard"])["name"])
    scene_name = str(SCENES.get(scene, SCENES["auto"])["name"])
    return (
        f"请将以下原句改写为轨言轨语：\n"
        f"- 轨化等级：{level_name}\n"
        f"- 场景取向：{scene_name}\n"
        f"- 多方报菜名：{'开启（仅限原句出现的多方）' if enable_roll_call else '关闭'}\n"
        f"- 允许少量日语感叹词（如 まさか…… / いや、）：{'允许' if allow_japanese else '禁用'}\n"
        f"- 聊天标记（URL/@提及/[表情]/Emoji）：{'原样保留' if preserve_chat_tokens else '可自由处理'}\n\n"
        f"原句：\n{text}"
    )


def fetch_models(
    *,
    base_url: str,
    api_key: str,
    provider: str = "openai_compat",
    timeout: float = 12.0,
) -> ModelListResult:
    """Query the remote API for its available model list."""
    key = resolve_api_key(api_key, provider=provider, base_url=base_url)
    if not key and not _is_local_url(base_url):
        return ModelListResult(ok=False, error="未配置 API Key（本地 Ollama 可留空）")

    try:
        if provider == "anthropic":
            endpoint = f"{_normalize_anthropic_base(base_url)}/models"
            headers = {
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
            }
            data, ms = _http_json(endpoint, headers=headers, timeout=timeout)
            raw_list = data.get("data") or []
            models = [str(item["id"]).strip() for item in raw_list if isinstance(item, dict) and item.get("id")]
            return ModelListResult(ok=True, models=sorted(set(models)), latency_ms=ms, endpoint=endpoint)

        if provider == "gemini":
            endpoint = f"{_normalize_gemini_base(base_url)}/models?pageSize=100"
            headers = {"x-goog-api-key": key} if key else {}
            data, ms = _http_json(endpoint, headers=headers, timeout=timeout)
            raw_list = data.get("models") or []
            models: list[str] = []
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                methods = item.get("supportedGenerationMethods") or []
                if methods and "generateContent" not in methods:
                    continue
                name = str(item.get("name") or "").strip()
                if name.startswith("models/"):
                    name = name[len("models/") :]
                if name:
                    models.append(name)
            return ModelListResult(ok=True, models=sorted(set(models)), latency_ms=ms, endpoint=endpoint)

        # OpenAI-compatible (OpenAI, DeepSeek, Qwen, Zhipu, Kimi, SiliconFlow, OpenRouter, Ollama, relays)
        base = _normalize_openai_base(base_url)
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        candidates = [f"{base}/models"]
        if not base.endswith("/v1") and not re.search(r"/v\d+$", base):
            candidates.append(f"{base}/v1/models")

        last_err: LLMClientError | None = None
        for endpoint in candidates:
            try:
                data, ms = _http_json(endpoint, headers=headers, timeout=timeout)
                models = []
                if isinstance(data.get("data"), list):
                    for item in data["data"]:
                        if isinstance(item, dict) and item.get("id"):
                            models.append(str(item["id"]).strip())
                elif isinstance(data.get("models"), list):
                    for item in data["models"]:
                        if isinstance(item, dict):
                            mid = item.get("id") or item.get("name")
                            if mid:
                                models.append(str(mid).strip())
                return ModelListResult(
                    ok=True,
                    models=sorted(set(models)),
                    latency_ms=ms,
                    endpoint=endpoint,
                )
            except LLMClientError as exc:
                last_err = exc
                if exc.status_code not in (404, 405):
                    break
        return ModelListResult(
            ok=False,
            endpoint=candidates[0],
            error=str(last_err) if last_err else "查询模型列表失败",
        )
    except LLMClientError as exc:
        return ModelListResult(ok=False, error=str(exc))


def transform_with_llm(
    text: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    provider: str = "openai_compat",
    level: str = "standard",
    scene: str = "auto",
    allow_japanese: bool = True,
    enable_roll_call: bool = True,
    preserve_chat_tokens: bool = True,
    timeout: float = 20.0,
) -> str:
    """Call OpenAI-compat, Anthropic Claude, or Google Gemini API using stdlib urllib."""
    resolved_key = resolve_api_key(api_key, provider=provider, base_url=base_url)
    if not resolved_key and not _is_local_url(base_url):
        raise LLMClientError("未配置 API Key（请填写 API Key 或设置环境变量）")

    clean_model = (model or "").strip()
    if not clean_model:
        raise LLMClientError("未指定模型名称（可先点击“查询模型”自动获取）")

    user_prompt = _build_user_prompt(
        text,
        level=level,
        scene=scene,
        enable_roll_call=enable_roll_call,
        allow_japanese=allow_japanese,
        preserve_chat_tokens=preserve_chat_tokens,
    )

    if provider == "anthropic":
        endpoint = f"{_normalize_anthropic_base(base_url)}/messages"
        payload = {
            "model": clean_model,
            "max_tokens": 512,
            "system": KISEKI_SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_prompt}],
            "temperature": 0.85,
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": resolved_key,
            "anthropic-version": "2023-06-01",
        }
        parsed, _ = _http_json(endpoint, method="POST", headers=headers, payload=payload, timeout=timeout)
        blocks = parsed.get("content") or []
        parts = [str(b.get("text") or "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        cleaned = _clean_model_output("\n".join(parts))
        if not cleaned:
            raise LLMClientError("Claude 返回了空内容")
        return cleaned

    if provider == "gemini":
        model_id = clean_model[len("models/") :] if clean_model.startswith("models/") else clean_model
        endpoint = f"{_normalize_gemini_base(base_url)}/models/{urllib.parse.quote(model_id, safe='')}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": KISEKI_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.85},
        }
        headers = {"Content-Type": "application/json"}
        if resolved_key:
            headers["x-goog-api-key"] = resolved_key
        parsed, _ = _http_json(endpoint, method="POST", headers=headers, payload=payload, timeout=timeout)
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

    # OpenAI-compatible protocol
    endpoint = f"{_normalize_openai_base(base_url)}/chat/completions"
    payload = {
        "model": clean_model,
        "messages": [
            {"role": "system", "content": KISEKI_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.85,
    }
    headers = {"Content-Type": "application/json"}
    if resolved_key:
        headers["Authorization"] = f"Bearer {resolved_key}"
    parsed, _ = _http_json(endpoint, method="POST", headers=headers, payload=payload, timeout=timeout)

    try:
        msg = parsed["choices"][0]["message"]
        content = msg.get("content")
        if isinstance(content, list):
            text_out = "\n".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict)
            )
        else:
            text_out = str(content or "")
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise LLMClientError(f"模型响应格式异常: {exc}") from exc

    cleaned = _clean_model_output(text_out)
    if not cleaned:
        raise LLMClientError("模型返回了空内容")
    return cleaned


def test_connection(
    *,
    base_url: str,
    api_key: str,
    model: str,
    provider: str = "openai_compat",
    timeout: float = 12.0,
) -> ConnectionTestResult:
    """Verify API connectivity & authentication; falls back to minimal ping if /models is unsupported."""
    ml = fetch_models(base_url=base_url, api_key=api_key, provider=provider, timeout=timeout)
    if ml.ok:
        return ConnectionTestResult(
            ok=True,
            latency_ms=ml.latency_ms,
            model_count=len(ml.models),
            models=ml.models,
            message=f"接口连通正常（{ml.latency_ms}ms · 发现 {len(ml.models)} 个模型）",
        )

    # Some OpenAI-compat relays don't implement GET /models (404/405); verify via tiny completion
    if ml.error and any(code in ml.error for code in ("HTTP 404", "HTTP 405", "HTTP 501")):
        start = time.perf_counter()
        try:
            _ = transform_with_llm(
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
                message=f"接口连通正常（/models 未开放，已通过对话探测成功 · {ms}ms）",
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
    provider: str = "openai_compat",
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
        out = transform_with_llm(
            sample,
            base_url=base_url,
            api_key=api_key,
            model=model,
            provider=provider,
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
