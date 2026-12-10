"""Optional OpenAI-compatible LLM enhancement with clean local fallback."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .config import KisekiConfig
from .engine import KisekiEngine, KisekiResult
from .presets import KISEKI_SYSTEM_PROMPT, LEVELS, SCENES


class LLMClientError(RuntimeError):
    """Raised when the optional LLM API call cannot complete."""


def resolve_api_key(configured_key: str) -> str:
    """Resolve API key from config first, then environment variables."""
    key = (configured_key or "").strip()
    if key:
        return key
    return (
        os.environ.get("KISEKI_API_KEY", "").strip()
        or os.environ.get("OPENAI_API_KEY", "").strip()
    )


def transform_with_llm(
    text: str,
    *,
    base_url: str,
    api_key: str,
    model: str,
    level: str = "standard",
    scene: str = "auto",
    allow_japanese: bool = True,
    enable_roll_call: bool = True,
    preserve_chat_tokens: bool = True,
    timeout: float = 15.0,
) -> str:
    """Call an OpenAI-compatible /chat/completions endpoint using stdlib urllib."""
    resolved_key = resolve_api_key(api_key)
    if not resolved_key:
        raise LLMClientError("未配置 API Key（请填写或设置 OPENAI_API_KEY）")

    endpoint = (base_url or "https://api.openai.com/v1").strip().rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    level_name = str(LEVELS.get(level, LEVELS["standard"])["name"])
    scene_name = str(SCENES.get(scene, SCENES["auto"])["name"])

    user_prompt = (
        f"请将以下原句改写为轨言轨语：\n"
        f"- 轨化等级：{level_name}\n"
        f"- 场景取向：{scene_name}\n"
        f"- 多方报菜名：{'开启（仅限原句出现的多方）' if enable_roll_call else '关闭'}\n"
        f"- 允许少量日语感叹词（如 まさか…… / いや、）：{'允许' if allow_japanese else '禁用'}\n"
        f"- 聊天标记（URL/@提及/[表情]/Emoji）：{'原样保留' if preserve_chat_tokens else '可自由处理'}\n\n"
        f"原句：\n{text}"
    )

    payload = {
        "model": (model or "gpt-4o-mini").strip(),
        "messages": [
            {"role": "system", "content": KISEKI_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.85,
    }

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {resolved_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=max(3.0, float(timeout))) as resp:
            raw_body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:160]
        except Exception:
            pass
        raise LLMClientError(f"HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise LLMClientError(f"网络请求失败: {exc.reason}") from exc
    except Exception as exc:
        raise LLMClientError(f"请求异常: {exc}") from exc

    try:
        parsed = json.loads(raw_body)
        content = parsed["choices"][0]["message"]["content"]
        cleaned = str(content).strip()
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise LLMClientError(f"模型响应格式异常: {exc}") from exc

    if not cleaned:
        raise LLMClientError("模型返回了空内容")
    return cleaned


def transform_auto(
    text: str,
    engine: KisekiEngine,
    config: KisekiConfig,
    *,
    seed: int | None = None,
    force_llm: bool = False,
) -> KisekiResult:
    """Transform using local engine or LLM-with-local-fallback according to config."""
    use_llm = force_llm or config.engine_mode == "llm_with_fallback"
    if not use_llm:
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
        local_preview.mode = "llm_fallback_local"
        local_preview.error = str(exc)
        return local_preview
