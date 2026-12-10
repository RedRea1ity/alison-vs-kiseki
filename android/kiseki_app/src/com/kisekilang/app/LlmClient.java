package com.kisekilang.app;

import com.meme.core.KisekiEngine;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Collections;

/**
 * Optional OpenAI-compatible HTTP client with automatic fallback to local KisekiEngine.
 */
public final class LlmClient {

    private static final String SYSTEM_PROMPT =
            "你是一个专精“轨言轨语（kiseki-lang）”的改写终端，负责把普通语句改写成《英雄传说：轨迹系列》谜语人腔调。\n"
            + "核心口诀：把已经清楚的事，说成还没看清的样子；把已经知道的人，说成还不能直呼其名的那个人。\n"
            + "规则：\n"
            + "1. 把具体人名/地名/组织/事件遮蔽成“那个人/那件事/那一方/台面上/台面下”。\n"
            + "2. 仅当原句出现两方以上可点名的人或组织时，把原句自己的这几方列队报菜名，绝不向非轨迹场景硬塞轨迹阵营。\n"
            + "3. 定番台词/车轱辘否定/谜语收尾要错开轮换，禁止复读。\n"
            + "4. 保留原句中的 @提及、[表情]、Emoji 和 URL。\n"
            + "5. 只输出改写结果，不要解释。";

    public static KisekiEngine.KisekiResult transformAuto(
            String text,
            KisekiEngine engine,
            KisekiPrefs cfg,
            Long seed,
            boolean forceLlm) {
        KisekiEngine.KisekiResult local = engine.transform(
                text,
                cfg.level,
                cfg.scene,
                cfg.enableRollCall,
                cfg.allowJapanese,
                cfg.preserveChatTokens,
                seed);
        boolean useLlm = forceLlm || "llm_with_fallback".equals(cfg.engineMode);
        if (!useLlm) {
            return local;
        }
        try {
            String aiText = callChatCompletions(text, cfg, local.scene);
            return new KisekiEngine.KisekiResult(
                    text,
                    aiText,
                    local.scene,
                    local.level,
                    "llm",
                    local.parties,
                    Collections.singletonList("AI改写"),
                    local.alreadyKiseki,
                    null);
        } catch (Exception e) {
            return new KisekiEngine.KisekiResult(
                    local.original,
                    local.transformed,
                    local.scene,
                    local.level,
                    "llm_fallback_local",
                    local.parties,
                    local.elementsUsed,
                    local.alreadyKiseki,
                    e.getMessage());
        }
    }

    private static String callChatCompletions(String text, KisekiPrefs cfg, String resolvedScene) throws Exception {
        String key = cfg.llmApiKey == null ? "" : cfg.llmApiKey.trim();
        if (key.isEmpty()) {
            throw new IllegalStateException("未配置 API Key");
        }
        String base = (cfg.llmBaseUrl == null || cfg.llmBaseUrl.trim().isEmpty())
                ? "https://api.openai.com/v1"
                : cfg.llmBaseUrl.trim().replaceAll("/+$", "");
        String endpoint = base.endsWith("/chat/completions") ? base : (base + "/chat/completions");

        String userPrompt = "请将以下原句改写为轨言轨语：\n"
                + "- 等级：" + cfg.level + "\n"
                + "- 场景：" + resolvedScene + "\n"
                + "- 多方报菜名：" + (cfg.enableRollCall ? "开启（仅原句多方）" : "关闭") + "\n"
                + "- 允许日语感叹词：" + (cfg.allowJapanese ? "允许" : "禁用") + "\n\n"
                + "原句：\n" + text;

        JSONObject sysMsg = new JSONObject().put("role", "system").put("content", SYSTEM_PROMPT);
        JSONObject usrMsg = new JSONObject().put("role", "user").put("content", userPrompt);
        JSONArray msgs = new JSONArray().put(sysMsg).put(usrMsg);
        JSONObject body = new JSONObject()
                .put("model", (cfg.llmModel == null || cfg.llmModel.trim().isEmpty()) ? "gpt-4o-mini" : cfg.llmModel.trim())
                .put("messages", msgs)
                .put("temperature", 0.85);

        HttpURLConnection conn = (HttpURLConnection) new URL(endpoint).openConnection();
        conn.setRequestMethod("POST");
        conn.setConnectTimeout(12000);
        conn.setReadTimeout(15000);
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
        conn.setRequestProperty("Authorization", "Bearer " + key);

        byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
        try (OutputStream os = conn.getOutputStream()) {
            os.write(bytes);
        }

        int code = conn.getResponseCode();
        InputStream stream = code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream();
        StringBuilder resp = new StringBuilder();
        if (stream != null) {
            try (BufferedReader br = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    resp.append(line);
                }
            }
        }
        conn.disconnect();

        if (code < 200 || code >= 300) {
            throw new IllegalStateException("HTTP " + code);
        }
        JSONObject parsed = new JSONObject(resp.toString());
        String content = parsed.getJSONArray("choices")
                .getJSONObject(0)
                .getJSONObject("message")
                .getString("content")
                .trim();
        if (content.isEmpty()) {
            throw new IllegalStateException("模型返回空内容");
        }
        return content;
    }
}
