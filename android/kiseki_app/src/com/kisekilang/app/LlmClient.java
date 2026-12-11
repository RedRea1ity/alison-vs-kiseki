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
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * Multi-provider LLM client (OpenAI-compat, Anthropic Claude, Google Gemini)
 * with model discovery, connectivity test, generation test, and 3-mode routing.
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

    private static final Pattern THINK_RE = Pattern.compile("<think>.*?</think>", Pattern.DOTALL | Pattern.CASE_INSENSITIVE);

    private static final class HttpException extends Exception {
        final int statusCode;

        HttpException(int statusCode, String msg) {
            super(msg);
            this.statusCode = statusCode;
        }
    }

    private static final class HttpResult {
        final JSONObject json;
        final long latencyMs;

        HttpResult(JSONObject json, long latencyMs) {
            this.json = json;
            this.latencyMs = latencyMs;
        }
    }

    private static boolean isLocalUrl(String urlStr) {
        try {
            String host = new URL(urlStr).getHost().toLowerCase(Locale.ROOT);
            return "localhost".equals(host) || "127.0.0.1".equals(host) || "::1".equals(host)
                    || host.startsWith("192.168.") || host.startsWith("10.") || host.startsWith("172.16.");
        } catch (Exception e) {
            return false;
        }
    }

    private static String normalizeOpenAiBase(String baseUrl) {
        String u = (baseUrl == null || baseUrl.trim().isEmpty())
                ? "https://api.openai.com/v1"
                : baseUrl.trim().replaceAll("/+$", "");
        String[] suffixes = {"/chat/completions", "/completions", "/models"};
        for (String suf : suffixes) {
            if (u.endsWith(suf)) {
                u = u.substring(0, u.length() - suf.length()).replaceAll("/+$", "");
            }
        }
        return u;
    }

    private static String normalizeAnthropicBase(String baseUrl) {
        String u = (baseUrl == null || baseUrl.trim().isEmpty())
                ? "https://api.anthropic.com/v1"
                : baseUrl.trim().replaceAll("/+$", "");
        String[] suffixes = {"/messages", "/models"};
        for (String suf : suffixes) {
            if (u.endsWith(suf)) {
                u = u.substring(0, u.length() - suf.length()).replaceAll("/+$", "");
            }
        }
        return u;
    }

    private static String normalizeGeminiBase(String baseUrl) {
        String u = (baseUrl == null || baseUrl.trim().isEmpty())
                ? "https://generativelanguage.googleapis.com/v1beta"
                : baseUrl.trim().replaceAll("/+$", "");
        if (u.endsWith("/models")) {
            u = u.substring(0, u.length() - "/models".length()).replaceAll("/+$", "");
        }
        return u;
    }

    private static String cleanOutput(String raw) {
        if (raw == null) return "";
        return THINK_RE.matcher(raw).replaceAll("").trim();
    }

    private static HttpResult httpJson(
            String endpoint,
            String method,
            Map<String, String> headers,
            JSONObject payload,
            int timeoutMs) throws Exception {
        long start = System.currentTimeMillis();
        HttpURLConnection conn = (HttpURLConnection) new URL(endpoint).openConnection();
        conn.setRequestMethod(method);
        conn.setConnectTimeout(timeoutMs);
        conn.setReadTimeout(timeoutMs);
        conn.setRequestProperty("User-Agent", "KisekiLang-Android/1.2.0");
        if (headers != null) {
            for (Map.Entry<String, String> e : headers.entrySet()) {
                conn.setRequestProperty(e.getKey(), e.getValue());
            }
        }
        if (payload != null) {
            conn.setDoOutput(true);
            byte[] bytes = payload.toString().getBytes(StandardCharsets.UTF_8);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(bytes);
            }
        }
        int code = conn.getResponseCode();
        InputStream stream = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
        StringBuilder resp = new StringBuilder();
        if (stream != null) {
            try (BufferedReader br = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) resp.append(line);
            }
        }
        conn.disconnect();
        long elapsed = System.currentTimeMillis() - start;

        if (code < 200 || code >= 300) {
            String snippet = resp.toString().trim();
            if (snippet.length() > 160) snippet = snippet.substring(0, 160);
            throw new HttpException(code, "HTTP " + code + (snippet.isEmpty() ? "" : ": " + snippet));
        }
        return new HttpResult(new JSONObject(resp.toString()), elapsed);
    }

    private static List<String> fetchModelsInternal(KisekiPrefs cfg, long[] outLatencyMs) throws Exception {
        String provider = cfg.llmProvider == null ? "openai_compat" : cfg.llmProvider;
        String key = cfg.llmApiKey == null ? "" : cfg.llmApiKey.trim();
        if (key.isEmpty() && !isLocalUrl(cfg.llmBaseUrl)) {
            throw new IllegalStateException("未配置 API Key（本地 Ollama 可留空）");
        }
        if (key.isEmpty() && isLocalUrl(cfg.llmBaseUrl)) {
            key = "ollama";
        }

        if ("anthropic".equals(provider)) {
            String endpoint = normalizeAnthropicBase(cfg.llmBaseUrl) + "/models";
            Map<String, String> h = new LinkedHashMap<>();
            h.put("x-api-key", key);
            h.put("anthropic-version", "2023-06-01");
            HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
            outLatencyMs[0] = r.latencyMs;
            Set<String> set = new LinkedHashSet<>();
            JSONArray data = r.json.optJSONArray("data");
            if (data != null) {
                for (int i = 0; i < data.length(); i++) {
                    JSONObject item = data.optJSONObject(i);
                    if (item != null) {
                        String id = item.optString("id", "").trim();
                        if (!id.isEmpty()) set.add(id);
                    }
                }
            }
            List<String> list = new ArrayList<>(set);
            Collections.sort(list);
            return list;
        }

        if ("gemini".equals(provider)) {
            String endpoint = normalizeGeminiBase(cfg.llmBaseUrl) + "/models?pageSize=100";
            Map<String, String> h = new LinkedHashMap<>();
            if (!key.isEmpty()) h.put("x-goog-api-key", key);
            HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
            outLatencyMs[0] = r.latencyMs;
            Set<String> set = new LinkedHashSet<>();
            JSONArray arr = r.json.optJSONArray("models");
            if (arr != null) {
                for (int i = 0; i < arr.length(); i++) {
                    JSONObject item = arr.optJSONObject(i);
                    if (item == null) continue;
                    JSONArray methods = item.optJSONArray("supportedGenerationMethods");
                    if (methods != null && methods.length() > 0) {
                        boolean supports = false;
                        for (int j = 0; j < methods.length(); j++) {
                            if ("generateContent".equals(methods.optString(j))) {
                                supports = true;
                                break;
                            }
                        }
                        if (!supports) continue;
                    }
                    String name = item.optString("name", "").trim();
                    if (name.startsWith("models/")) name = name.substring("models/".length());
                    if (!name.isEmpty()) set.add(name);
                }
            }
            List<String> list = new ArrayList<>(set);
            Collections.sort(list);
            return list;
        }

        // OpenAI-compatible
        String base = normalizeOpenAiBase(cfg.llmBaseUrl);
        Map<String, String> h = new LinkedHashMap<>();
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        List<String> candidates = new ArrayList<>();
        candidates.add(base + "/models");
        if (!base.matches(".*/v\\d+$")) {
            candidates.add(base + "/v1/models");
        }
        Exception lastErr = null;
        for (String endpoint : candidates) {
            try {
                HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
                outLatencyMs[0] = r.latencyMs;
                Set<String> set = new LinkedHashSet<>();
                JSONArray data = r.json.optJSONArray("data");
                if (data != null) {
                    for (int i = 0; i < data.length(); i++) {
                        JSONObject item = data.optJSONObject(i);
                        if (item != null) {
                            String id = item.optString("id", "").trim();
                            if (!id.isEmpty()) set.add(id);
                        }
                    }
                } else {
                    JSONArray modelsArr = r.json.optJSONArray("models");
                    if (modelsArr != null) {
                        for (int i = 0; i < modelsArr.length(); i++) {
                            JSONObject item = modelsArr.optJSONObject(i);
                            if (item != null) {
                                String id = item.optString("id", item.optString("name", "")).trim();
                                if (!id.isEmpty()) set.add(id);
                            }
                        }
                    }
                }
                List<String> list = new ArrayList<>(set);
                Collections.sort(list);
                return list;
            } catch (HttpException he) {
                lastErr = he;
                if (he.statusCode != 404 && he.statusCode != 405) break;
            }
        }
        if (lastErr != null) throw lastErr;
        throw new IllegalStateException("查询模型列表失败");
    }

    public static String fetchModelsJson(KisekiPrefs cfg) {
        JSONObject out = new JSONObject();
        try {
            long[] ms = new long[1];
            List<String> models = fetchModelsInternal(cfg, ms);
            out.put("ok", true);
            out.put("models", new JSONArray(models));
            out.put("count", models.size());
            out.put("latencyMs", ms[0]);
            return out.toString();
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", e.getMessage() != null ? e.getMessage() : "查询模型失败");
            } catch (Exception ignored) {
            }
            return out.toString();
        }
    }

    public static String testConnectionJson(KisekiPrefs cfg) {
        JSONObject out = new JSONObject();
        try {
            long[] ms = new long[1];
            try {
                List<String> models = fetchModelsInternal(cfg, ms);
                out.put("ok", true);
                out.put("latencyMs", ms[0]);
                out.put("models", new JSONArray(models));
                out.put("modelCount", models.size());
                out.put("message", "接口连通正常（" + ms[0] + "ms · 发现 " + models.size() + " 个模型）");
                return out.toString();
            } catch (HttpException he) {
                if (he.statusCode == 404 || he.statusCode == 405 || he.statusCode == 501) {
                    long start = System.currentTimeMillis();
                    callCompletion("你好", cfg, "brushoff");
                    long elapsed = System.currentTimeMillis() - start;
                    out.put("ok", true);
                    out.put("latencyMs", elapsed);
                    out.put("models", new JSONArray());
                    out.put("modelCount", 0);
                    out.put("message", "接口连通正常（/models 未开放，已通过对话探测成功 · " + elapsed + "ms）");
                    return out.toString();
                }
                throw he;
            }
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", e.getMessage() != null ? e.getMessage() : "连通性测试失败");
            } catch (Exception ignored) {
            }
            return out.toString();
        }
    }

    public static String testGenerationJson(String sampleText, KisekiPrefs cfg) {
        JSONObject out = new JSONObject();
        String sample = (sampleText == null || sampleText.trim().isEmpty())
                ? "让产品部和工程部下周把方案定下来。"
                : sampleText.trim();
        long start = System.currentTimeMillis();
        try {
            String generated = callCompletion(sample, cfg, cfg.scene);
            long elapsed = System.currentTimeMillis() - start;
            out.put("ok", true);
            out.put("output", generated);
            out.put("latencyMs", elapsed);
            out.put("model", cfg.llmModel);
            out.put("provider", cfg.llmProvider);
            return out.toString();
        } catch (Exception e) {
            long elapsed = System.currentTimeMillis() - start;
            try {
                out.put("ok", false);
                out.put("latencyMs", elapsed);
                out.put("error", e.getMessage() != null ? e.getMessage() : "生成测试失败");
            } catch (Exception ignored) {
            }
            return out.toString();
        }
    }

    public static KisekiEngine.KisekiResult transformAuto(
            String text,
            KisekiEngine engine,
            KisekiPrefs cfg,
            Long seed,
            String forceMode) {
        String mode = (forceMode != null && !forceMode.isEmpty()) ? forceMode : cfg.engineMode;
        KisekiEngine.KisekiResult local = engine.transform(
                text,
                cfg.level,
                cfg.scene,
                cfg.enableRollCall,
                cfg.allowJapanese,
                cfg.preserveChatTokens,
                seed);

        if ("local".equals(mode)) {
            return local;
        }
        try {
            String aiText = callCompletion(text, cfg, local.scene);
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
            if ("llm_only".equals(mode)) {
                return new KisekiEngine.KisekiResult(
                        text,
                        "",
                        local.scene,
                        local.level,
                        "llm_error",
                        local.parties,
                        Collections.emptyList(),
                        local.alreadyKiseki,
                        e.getMessage());
            }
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

    private static String callCompletion(String text, KisekiPrefs cfg, String resolvedScene) throws Exception {
        String provider = cfg.llmProvider == null ? "openai_compat" : cfg.llmProvider;
        String key = cfg.llmApiKey == null ? "" : cfg.llmApiKey.trim();
        if (key.isEmpty() && !isLocalUrl(cfg.llmBaseUrl)) {
            throw new IllegalStateException("未配置 API Key");
        }
        if (key.isEmpty() && isLocalUrl(cfg.llmBaseUrl)) {
            key = "ollama";
        }
        String model = cfg.llmModel == null ? "" : cfg.llmModel.trim();
        if (model.isEmpty()) {
            throw new IllegalStateException("未指定模型名称（可先点击“查询模型”）");
        }

        String userPrompt = "请将以下原句改写为轨言轨语：\n"
                + "- 等级：" + cfg.level + "\n"
                + "- 场景：" + resolvedScene + "\n"
                + "- 多方报菜名：" + (cfg.enableRollCall ? "开启（仅原句多方）" : "关闭") + "\n"
                + "- 允许日语感叹词：" + (cfg.allowJapanese ? "允许" : "禁用") + "\n\n"
                + "原句：\n" + text;

        if ("anthropic".equals(provider)) {
            String endpoint = normalizeAnthropicBase(cfg.llmBaseUrl) + "/messages";
            JSONObject payload = new JSONObject()
                    .put("model", model)
                    .put("max_tokens", 512)
                    .put("system", SYSTEM_PROMPT)
                    .put("messages", new JSONArray().put(new JSONObject().put("role", "user").put("content", userPrompt)))
                    .put("temperature", 0.85);
            Map<String, String> h = new LinkedHashMap<>();
            h.put("Content-Type", "application/json; charset=UTF-8");
            h.put("x-api-key", key);
            h.put("anthropic-version", "2023-06-01");
            HttpResult r = httpJson(endpoint, "POST", h, payload, 20000);
            JSONArray blocks = r.json.optJSONArray("content");
            StringBuilder out = new StringBuilder();
            if (blocks != null) {
                for (int i = 0; i < blocks.length(); i++) {
                    JSONObject b = blocks.optJSONObject(i);
                    if (b != null && "text".equals(b.optString("type"))) {
                        if (out.length() > 0) out.append('\n');
                        out.append(b.optString("text", ""));
                    }
                }
            }
            String cleaned = cleanOutput(out.toString());
            if (cleaned.isEmpty()) throw new IllegalStateException("Claude 返回了空内容");
            return cleaned;
        }

        if ("gemini".equals(provider)) {
            String modelId = model.startsWith("models/") ? model.substring("models/".length()) : model;
            String endpoint = normalizeGeminiBase(cfg.llmBaseUrl)
                    + "/models/" + URLEncoder.encode(modelId, "UTF-8") + ":generateContent";
            JSONObject payload = new JSONObject()
                    .put("systemInstruction", new JSONObject().put("parts", new JSONArray().put(new JSONObject().put("text", SYSTEM_PROMPT))))
                    .put("contents", new JSONArray().put(new JSONObject()
                            .put("role", "user")
                            .put("parts", new JSONArray().put(new JSONObject().put("text", userPrompt)))))
                    .put("generationConfig", new JSONObject().put("temperature", 0.85));
            Map<String, String> h = new LinkedHashMap<>();
            h.put("Content-Type", "application/json; charset=UTF-8");
            if (!key.isEmpty()) h.put("x-goog-api-key", key);
            HttpResult r = httpJson(endpoint, "POST", h, payload, 20000);
            JSONArray cands = r.json.getJSONArray("candidates");
            JSONArray parts = cands.getJSONObject(0).getJSONObject("content").getJSONArray("parts");
            StringBuilder out = new StringBuilder();
            for (int i = 0; i < parts.length(); i++) {
                JSONObject p = parts.optJSONObject(i);
                if (p != null) {
                    if (out.length() > 0) out.append('\n');
                    out.append(p.optString("text", ""));
                }
            }
            String cleaned = cleanOutput(out.toString());
            if (cleaned.isEmpty()) throw new IllegalStateException("Gemini 返回了空内容");
            return cleaned;
        }

        // OpenAI-compatible
        String endpoint = normalizeOpenAiBase(cfg.llmBaseUrl) + "/chat/completions";
        JSONObject sysMsg = new JSONObject().put("role", "system").put("content", SYSTEM_PROMPT);
        JSONObject usrMsg = new JSONObject().put("role", "user").put("content", userPrompt);
        JSONObject payload = new JSONObject()
                .put("model", model)
                .put("messages", new JSONArray().put(sysMsg).put(usrMsg))
                .put("temperature", 0.85);
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        HttpResult r = httpJson(endpoint, "POST", h, payload, 20000);

        JSONObject msg = r.json.getJSONArray("choices").getJSONObject(0).getJSONObject("message");
        Object contentObj = msg.opt("content");
        String rawText;
        if (contentObj instanceof JSONArray) {
            JSONArray arr = (JSONArray) contentObj;
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < arr.length(); i++) {
                JSONObject part = arr.optJSONObject(i);
                if (part != null) {
                    if (sb.length() > 0) sb.append('\n');
                    sb.append(part.optString("text", ""));
                }
            }
            rawText = sb.toString();
        } else {
            rawText = msg.optString("content", "");
        }
        String cleaned = cleanOutput(rawText);
        if (cleaned.isEmpty()) {
            throw new IllegalStateException("模型返回空内容");
        }
        return cleaned;
    }
}
