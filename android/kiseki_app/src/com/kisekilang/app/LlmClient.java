package com.kisekilang.app;

import com.meme.core.KisekiEngine;

import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONTokener;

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
 * with HTML/SPA detection, automatic /v1 path resolution, JSONArray support,
 * model discovery, connectivity test, generation test, and 3-mode routing.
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
    private static final Pattern VERSION_SUFFIX_RE = Pattern.compile(".*/v\\d+(?:beta\\d*)?$", Pattern.CASE_INSENSITIVE);

    private static final class ApiException extends Exception {
        final int statusCode;
        final boolean isHtml;

        ApiException(int statusCode, boolean isHtml, String msg) {
            super(msg);
            this.statusCode = statusCode;
            this.isHtml = isHtml;
        }
    }

    private static final class HttpResult {
        final Object jsonRoot; // JSONObject or JSONArray
        final long latencyMs;
        final String endpoint;

        HttpResult(Object jsonRoot, long latencyMs, String endpoint) {
            this.jsonRoot = jsonRoot;
            this.latencyMs = latencyMs;
            this.endpoint = endpoint;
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

    private static boolean looksLikeHtml(String raw, String contentType) {
        if (contentType != null) {
            String ct = contentType.toLowerCase(Locale.ROOT);
            if (ct.contains("text/html") || ct.contains("application/xhtml")) {
                return true;
            }
        }
        if (raw == null) return false;
        String t = raw.trim().toLowerCase(Locale.ROOT);
        return t.startsWith("<!doctype") || t.startsWith("<html")
                || t.startsWith("<head") || t.startsWith("<body") || t.startsWith("<script");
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

    /**
     * When user omits /v1 (e.g. "https://relay.example.com"), try /v1 first so SPA frontends
     * serving index.html on root paths don't hijack /models or /chat/completions.
     */
    private static List<String> candidateEndpoints(String base, String leaf, String defaultVersion) {
        List<String> list = new ArrayList<>();
        if (VERSION_SUFFIX_RE.matcher(base).matches()) {
            list.add(base + leaf);
        } else {
            list.add(base + defaultVersion + leaf);
            list.add(base + leaf);
        }
        return list;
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
        String currentUrl = endpoint;
        HttpURLConnection conn = null;
        int code = 0;

        // Follow up to 3 redirects cleanly (including http -> https)
        for (int hop = 0; hop < 4; hop++) {
            conn = (HttpURLConnection) new URL(currentUrl).openConnection();
            conn.setInstanceFollowRedirects(false);
            conn.setRequestMethod(method);
            conn.setConnectTimeout(timeoutMs);
            conn.setReadTimeout(timeoutMs);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("User-Agent", "KisekiLang-Android/1.2.1");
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
            code = conn.getResponseCode();
            if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                String loc = conn.getHeaderField("Location");
                conn.disconnect();
                if (loc == null || loc.trim().isEmpty()) {
                    break;
                }
                currentUrl = new URL(new URL(currentUrl), loc.trim()).toString();
                continue;
            }
            break;
        }

        String contentType = conn != null ? conn.getContentType() : "";
        InputStream stream = null;
        if (conn != null) {
            stream = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
        }
        StringBuilder resp = new StringBuilder();
        if (stream != null) {
            try (BufferedReader br = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) resp.append(line);
            }
        }
        if (conn != null) conn.disconnect();
        long elapsed = System.currentTimeMillis() - start;

        String raw = resp.toString();
        boolean isHtml = looksLikeHtml(raw, contentType);

        if (code < 200 || code >= 300) {
            if (isHtml) {
                throw new ApiException(code, true,
                        "HTTP " + code + ": 接口返回了 HTML 网页而非 JSON（请检查 Base URL 是否缺少 /v1 或被防火墙拦截）");
            }
            String snippet = raw.trim();
            if (snippet.length() > 160) snippet = snippet.substring(0, 160);
            throw new ApiException(code, false, "HTTP " + code + (snippet.isEmpty() ? "" : ": " + snippet));
        }

        if (isHtml) {
            throw new ApiException(code, true,
                    "接口返回了 HTML 网页而非 JSON（常见原因：Base URL 填成官网首页或缺少 /v1、路径不对、或被 Cloudflare 拦截；探测地址：" + currentUrl + "）");
        }

        try {
            Object parsed = new JSONTokener(raw.trim()).nextValue();
            if (!(parsed instanceof JSONObject) && !(parsed instanceof JSONArray)) {
                String preview = raw.trim().replaceAll("\\s+", " ");
                if (preview.length() > 80) preview = preview.substring(0, 80);
                throw new ApiException(code, false, "响应不是有效 JSON 对象/数组，返回片段：" + preview);
            }
            return new HttpResult(parsed, elapsed, currentUrl);
        } catch (ApiException ae) {
            throw ae;
        } catch (Exception je) {
            String preview = raw.trim().replaceAll("\\s+", " ");
            if (preview.length() > 80) preview = preview.substring(0, 80);
            throw new ApiException(code, false, "响应解析 JSON 失败：" + preview);
        }
    }

    private static List<String> extractModels(Object root) {
        Set<String> set = new LinkedHashSet<>();
        if (root instanceof JSONArray) {
            addModelsFromArray((JSONArray) root, set);
        } else if (root instanceof JSONObject) {
            JSONObject obj = (JSONObject) root;
            addModelsFromArray(obj.optJSONArray("data"), set);
            addModelsFromArray(obj.optJSONArray("models"), set);
        }
        List<String> list = new ArrayList<>(set);
        Collections.sort(list);
        return list;
    }

    private static void addModelsFromArray(JSONArray arr, Set<String> out) {
        if (arr == null) return;
        for (int i = 0; i < arr.length(); i++) {
            Object item = arr.opt(i);
            if (item instanceof String) {
                String s = ((String) item).trim();
                if (!s.isEmpty()) out.add(s);
            } else if (item instanceof JSONObject) {
                JSONObject o = (JSONObject) item;
                String id = o.optString("id", o.optString("name", "")).trim();
                if (!id.isEmpty()) out.add(id);
            }
        }
    }

    private static List<String> fetchModelsInternal(KisekiPrefs cfg, long[] outLatencyMs, String[] outEndpoint) throws Exception {
        String provider = cfg.llmProvider == null ? "openai_compat" : cfg.llmProvider;
        String key = cfg.llmApiKey == null ? "" : cfg.llmApiKey.trim();
        if (key.isEmpty() && !isLocalUrl(cfg.llmBaseUrl)) {
            throw new IllegalStateException("未配置 API Key（本地 Ollama 可留空）");
        }
        if (key.isEmpty() && isLocalUrl(cfg.llmBaseUrl)) {
            key = "ollama";
        }

        if ("anthropic".equals(provider)) {
            String base = normalizeAnthropicBase(cfg.llmBaseUrl);
            Map<String, String> h = new LinkedHashMap<>();
            h.put("x-api-key", key);
            h.put("anthropic-version", "2023-06-01");
            Exception lastErr = null;
            for (String endpoint : candidateEndpoints(base, "/models", "/v1")) {
                try {
                    HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
                    outLatencyMs[0] = r.latencyMs;
                    outEndpoint[0] = r.endpoint;
                    return extractModels(r.jsonRoot);
                } catch (ApiException ae) {
                    lastErr = ae;
                    if (!ae.isHtml && ae.statusCode != 404 && ae.statusCode != 405) break;
                }
            }
            if (lastErr != null) throw lastErr;
            throw new IllegalStateException("查询 Claude 模型失败");
        }

        if ("gemini".equals(provider)) {
            String base = normalizeGeminiBase(cfg.llmBaseUrl);
            Map<String, String> h = new LinkedHashMap<>();
            if (!key.isEmpty()) h.put("x-goog-api-key", key);
            Exception lastErr = null;
            for (String endpoint : candidateEndpoints(base, "/models?pageSize=100", "/v1beta")) {
                try {
                    HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
                    outLatencyMs[0] = r.latencyMs;
                    outEndpoint[0] = r.endpoint;
                    Set<String> set = new LinkedHashSet<>();
                    if (r.jsonRoot instanceof JSONObject) {
                        JSONArray arr = ((JSONObject) r.jsonRoot).optJSONArray("models");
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
                    }
                    List<String> list = new ArrayList<>(set);
                    Collections.sort(list);
                    return list;
                } catch (ApiException ae) {
                    lastErr = ae;
                    if (!ae.isHtml && ae.statusCode != 404 && ae.statusCode != 405) break;
                }
            }
            if (lastErr != null) throw lastErr;
            throw new IllegalStateException("查询 Gemini 模型失败");
        }

        // OpenAI-compatible
        String base = normalizeOpenAiBase(cfg.llmBaseUrl);
        Map<String, String> h = new LinkedHashMap<>();
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        Exception lastErr = null;
        for (String endpoint : candidateEndpoints(base, "/models", "/v1")) {
            try {
                HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
                outLatencyMs[0] = r.latencyMs;
                outEndpoint[0] = r.endpoint;
                return extractModels(r.jsonRoot);
            } catch (ApiException ae) {
                lastErr = ae;
                if (!ae.isHtml && ae.statusCode != 404 && ae.statusCode != 405) break;
            }
        }
        if (lastErr != null) throw lastErr;
        throw new IllegalStateException("查询模型列表失败");
    }

    public static String fetchModelsJson(KisekiPrefs cfg) {
        JSONObject out = new JSONObject();
        try {
            long[] ms = new long[1];
            String[] ep = new String[1];
            List<String> models = fetchModelsInternal(cfg, ms, ep);
            out.put("ok", true);
            out.put("models", new JSONArray(models));
            out.put("count", models.size());
            out.put("latencyMs", ms[0]);
            out.put("endpoint", ep[0] != null ? ep[0] : "");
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
            String[] ep = new String[1];
            try {
                List<String> models = fetchModelsInternal(cfg, ms, ep);
                out.put("ok", true);
                out.put("latencyMs", ms[0]);
                out.put("models", new JSONArray(models));
                out.put("modelCount", models.size());
                out.put("message", "接口连通正常（" + ms[0] + "ms · 发现 " + models.size() + " 个模型）");
                return out.toString();
            } catch (ApiException ae) {
                if (ae.isHtml || ae.statusCode == 404 || ae.statusCode == 405 || ae.statusCode == 501) {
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
                throw ae;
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

    private static JSONObject postWithFallback(
            List<String> endpoints,
            Map<String, String> headers,
            JSONObject payload) throws Exception {
        Exception lastErr = null;
        for (String ep : endpoints) {
            try {
                HttpResult r = httpJson(ep, "POST", headers, payload, 20000);
                if (r.jsonRoot instanceof JSONObject) {
                    return (JSONObject) r.jsonRoot;
                }
                throw new ApiException(200, false, "响应不是 JSON 对象");
            } catch (ApiException ae) {
                lastErr = ae;
                if (!ae.isHtml && ae.statusCode != 404 && ae.statusCode != 405) break;
            }
        }
        if (lastErr != null) throw lastErr;
        throw new IllegalStateException("对话接口请求失败");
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
            String base = normalizeAnthropicBase(cfg.llmBaseUrl);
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
            JSONObject json = postWithFallback(candidateEndpoints(base, "/messages", "/v1"), h, payload);
            JSONArray blocks = json.optJSONArray("content");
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
            String base = normalizeGeminiBase(cfg.llmBaseUrl);
            String leaf = "/models/" + URLEncoder.encode(modelId, "UTF-8") + ":generateContent";
            JSONObject payload = new JSONObject()
                    .put("systemInstruction", new JSONObject().put("parts", new JSONArray().put(new JSONObject().put("text", SYSTEM_PROMPT))))
                    .put("contents", new JSONArray().put(new JSONObject()
                            .put("role", "user")
                            .put("parts", new JSONArray().put(new JSONObject().put("text", userPrompt)))))
                    .put("generationConfig", new JSONObject().put("temperature", 0.85));
            Map<String, String> h = new LinkedHashMap<>();
            h.put("Content-Type", "application/json; charset=UTF-8");
            if (!key.isEmpty()) h.put("x-goog-api-key", key);
            JSONObject json = postWithFallback(candidateEndpoints(base, leaf, "/v1beta"), h, payload);
            JSONArray cands = json.getJSONArray("candidates");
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
        String base = normalizeOpenAiBase(cfg.llmBaseUrl);
        JSONObject sysMsg = new JSONObject().put("role", "system").put("content", SYSTEM_PROMPT);
        JSONObject usrMsg = new JSONObject().put("role", "user").put("content", userPrompt);
        JSONObject payload = new JSONObject()
                .put("model", model)
                .put("messages", new JSONArray().put(sysMsg).put(usrMsg))
                .put("temperature", 0.85);
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        JSONObject json = postWithFallback(candidateEndpoints(base, "/chat/completions", "/v1"), h, payload);

        JSONObject msg = json.getJSONArray("choices").getJSONObject(0).getJSONObject("message");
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
