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
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Multi-provider & Auto-Routing Relay LLM client
 * (Auto-Router / TideVerse / New-API / One-API / OpenRouter / OpenAI-compat / Anthropic / Gemini)
 * with URL sanitization, non-chat model filtering, New-API /api/pricing discovery,
 * HTML/SPA detection, /v1/responses fallback, and 3-mode routing.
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
    private static final Pattern BETA_SUFFIX_RE = Pattern.compile("/v\\d+beta\\d*$", Pattern.CASE_INSENSITIVE);
    private static final Pattern V1_SUFFIX_RE = Pattern.compile("/v1$", Pattern.CASE_INSENSITIVE);

    private static final String[] WEB_UI_PATHS = {
            "/pricing", "/docs", "/console", "/dashboard", "/panel",
            "/token", "/tokens", "/keys", "/login", "/register", "/about", "/playground"
    };

    private static final String[] NON_CHAT_PATTERNS = {
            "image", "img-", "dall-e", "dalle", "midjourney", "mj_", "flux",
            "seedream", "seedance", "nano-banana", "ideogram", "kolors",
            "stable-diffusion", "sdxl", "video", "sora", "veo", "kling",
            "runway", "luma", "pika", "vidu", "embedding", "embed-", "bge-",
            "rerank", "whisper", "tts", "speech", "audio", "transcribe",
            "moderation", "suno", "udio", "宽审版", "480-720p", "480-4k",
            "720p", "minimax h3"
    };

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

    private static final class ModelsFetchResult {
        final List<String> models;
        final int filteredNonChat;
        final long latencyMs;
        final String endpoint;
        final String sourceNote;

        ModelsFetchResult(List<String> models, int filteredNonChat, long latencyMs, String endpoint, String sourceNote) {
            this.models = models;
            this.filteredNonChat = filteredNonChat;
            this.latencyMs = latencyMs;
            this.endpoint = endpoint;
            this.sourceNote = sourceNote == null ? "" : sourceNote;
        }
    }

    private static final class CompletionResult {
        final String text;
        final String routeUsed;

        CompletionResult(String text, String routeUsed) {
            this.text = text;
            this.routeUsed = routeUsed;
        }
    }

    public static boolean isNonChatModel(String modelId) {
        if (modelId == null) return true;
        String low = modelId.trim().toLowerCase(Locale.ROOT);
        if (low.isEmpty()) return true;
        for (String tok : NON_CHAT_PATTERNS) {
            if (low.contains(tok)) return true;
        }
        return false;
    }

    private static List<String> filterChatModels(List<String> rawModels, int[] outDropped) {
        Set<String> unique = new LinkedHashSet<>();
        for (String m : rawModels) {
            if (m != null && !m.trim().isEmpty()) {
                unique.add(m.trim());
            }
        }
        List<String> sorted = new ArrayList<>(unique);
        Collections.sort(sorted);

        List<String> chat = new ArrayList<>();
        for (String m : sorted) {
            if (!isNonChatModel(m)) {
                chat.add(m);
            }
        }
        if (chat.isEmpty()) {
            outDropped[0] = 0;
            return sorted;
        }
        outDropped[0] = sorted.size() - chat.size();
        return chat;
    }

    private static boolean isLocalUrl(String urlStr) {
        try {
            String host = new URL(sanitizeBaseUrl(urlStr, "https://api.openai.com/v1")).getHost().toLowerCase(Locale.ROOT);
            return "localhost".equals(host) || "127.0.0.1".equals(host) || "::1".equals(host)
                    || host.startsWith("192.168.") || host.startsWith("10.") || host.startsWith("172.16.");
        } catch (Exception e) {
            return false;
        }
    }

    private static boolean isOfficialGoogle(String baseUrl) {
        try {
            String host = new URL(baseUrl).getHost().toLowerCase(Locale.ROOT);
            return host.contains("generativelanguage.googleapis.com");
        } catch (Exception e) {
            return false;
        }
    }

    private static boolean isOfficialAnthropic(String baseUrl) {
        try {
            String host = new URL(baseUrl).getHost().toLowerCase(Locale.ROOT);
            return "api.anthropic.com".equals(host);
        } catch (Exception e) {
            return false;
        }
    }

    private static String getOrigin(String baseUrl) {
        try {
            URL u = new URL(baseUrl);
            int port = u.getPort();
            return u.getProtocol() + "://" + u.getHost() + (port > 0 ? ":" + port : "");
        } catch (Exception e) {
            return baseUrl.replaceAll("/+$", "");
        }
    }

    /**
     * Clean trailing slashes, leaf API paths, and accidental pasted site paths like /pricing or /docs.
     */
    public static String sanitizeBaseUrl(String baseUrl, String fallback) {
        String raw = (baseUrl == null || baseUrl.trim().isEmpty()) ? fallback : baseUrl.trim();
        if (!raw.toLowerCase(Locale.ROOT).startsWith("http://") && !raw.toLowerCase(Locale.ROOT).startsWith("https://")) {
            raw = "https://" + raw;
        }
        try {
            URL u = new URL(raw);
            String path = u.getPath();
            if (path == null) path = "";
            path = path.replaceAll("/+$", "");
            String[] leafSuffixes = {"/chat/completions", "/completions", "/responses", "/messages", "/models"};
            for (String suf : leafSuffixes) {
                if (path.toLowerCase(Locale.ROOT).endsWith(suf)) {
                    path = path.substring(0, path.length() - suf.length()).replaceAll("/+$", "");
                }
            }
            String lowPath = path.toLowerCase(Locale.ROOT);
            for (String uiPath : WEB_UI_PATHS) {
                if (lowPath.equals(uiPath) || lowPath.startsWith(uiPath + "/")) {
                    path = "";
                    break;
                }
            }
            int port = u.getPort();
            String authority = u.getHost() + (port > 0 ? ":" + port : "");
            return (u.getProtocol() + "://" + authority + path).replaceAll("/+$", "");
        } catch (Exception e) {
            return raw.replaceAll("/+$", "");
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

    private static List<String> candidateEndpoints(String base, String leaf, String defaultVersion) {
        List<String> list = new ArrayList<>();
        Matcher betaMatcher = BETA_SUFFIX_RE.matcher(base);
        if ("/v1".equals(defaultVersion) && betaMatcher.find()) {
            String stripped = base.substring(0, betaMatcher.start());
            list.add(stripped + "/v1" + leaf);
            list.add(base + leaf);
            return list;
        }
        Matcher v1Matcher = V1_SUFFIX_RE.matcher(base);
        if ("/v1beta".equals(defaultVersion) && v1Matcher.find()) {
            String stripped = base.substring(0, v1Matcher.start());
            list.add(stripped + "/v1beta" + leaf);
            list.add(base + leaf);
            return list;
        }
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

        for (int hop = 0; hop < 4; hop++) {
            conn = (HttpURLConnection) new URL(currentUrl).openConnection();
            conn.setInstanceFollowRedirects(false);
            conn.setRequestMethod(method);
            conn.setConnectTimeout(timeoutMs);
            conn.setReadTimeout(timeoutMs);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("User-Agent", "KisekiLang-Android/1.3.0");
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
                if (loc == null || loc.trim().isEmpty()) break;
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
                JSONArray eps = o.optJSONArray("supported_endpoint_types");
                if (eps != null && eps.length() > 0) {
                    boolean hasTextEp = false;
                    boolean hasMediaEp = false;
                    for (int j = 0; j < eps.length(); j++) {
                        String ep = eps.optString(j, "");
                        if ("openai".equals(ep) || "anthropic".equals(ep) || "gemini".equals(ep)) {
                            hasTextEp = true;
                        }
                        if ("openai-video".equals(ep) || "image-generation".equals(ep)) {
                            hasMediaEp = true;
                        }
                    }
                    if (!hasTextEp || hasMediaEp) continue;
                }
                String id = o.optString("id", "").trim();
                if (id.isEmpty()) id = o.optString("model_name", "").trim();
                if (id.isEmpty()) id = o.optString("name", "").trim();
                if (!id.isEmpty()) out.add(id);
            }
        }
    }

    private static ModelsFetchResult fetchNewApiPricingModels(String origin, int priorFiltered) {
        String endpoint = origin + "/api/pricing";
        try {
            HttpResult r = httpJson(endpoint, "GET", null, null, 12000);
            if (!(r.jsonRoot instanceof JSONObject)) return null;
            JSONObject obj = (JSONObject) r.jsonRoot;
            if (obj.optJSONArray("data") == null) return null;
            List<String> raw = extractModels(obj);
            int[] dropped = new int[1];
            List<String> chat = filterChatModels(raw, dropped);
            if (chat.isEmpty()) return null;
            return new ModelsFetchResult(
                    chat,
                    Math.max(priorFiltered, dropped[0]),
                    r.latencyMs,
                    r.endpoint,
                    "已通过中转站 /api/pricing 自动路由目录获取可用对话模型"
            );
        } catch (Exception ignored) {
            return null;
        }
    }

    private static ModelsFetchResult fetchModelsInternal(KisekiPrefs cfg, String overrideProvider) throws Exception {
        String provider = (overrideProvider != null && !overrideProvider.isEmpty())
                ? overrideProvider
                : (cfg.llmProvider == null || cfg.llmProvider.isEmpty() ? "auto" : cfg.llmProvider);
        String cleanBase = sanitizeBaseUrl(cfg.llmBaseUrl, "https://api.openai.com/v1");
        String origin = getOrigin(cleanBase);
        String key = cfg.llmApiKey == null ? "" : cfg.llmApiKey.trim();
        if (key.isEmpty() && !isLocalUrl(cleanBase)) {
            throw new IllegalStateException("未配置 API Key（本地 Ollama 可留空）");
        }
        if (key.isEmpty() && isLocalUrl(cleanBase)) {
            key = "ollama";
        }

        String effectiveProto = provider;
        if ("auto".equals(effectiveProto)) {
            if (isOfficialAnthropic(cleanBase)) effectiveProto = "anthropic";
            else if (isOfficialGoogle(cleanBase)) effectiveProto = "gemini";
        }

        if ("anthropic".equals(effectiveProto)) {
            Map<String, String> h = new LinkedHashMap<>();
            h.put("x-api-key", key);
            h.put("anthropic-version", "2023-06-01");
            if (!key.isEmpty() && !isOfficialAnthropic(cleanBase)) {
                h.put("Authorization", "Bearer " + key);
            }
            Exception lastErr = null;
            for (String endpoint : candidateEndpoints(cleanBase, "/models", "/v1")) {
                try {
                    HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
                    List<String> raw = extractModels(r.jsonRoot);
                    int[] dropped = new int[1];
                    List<String> chat = filterChatModels(raw, dropped);
                    return new ModelsFetchResult(chat, dropped[0], r.latencyMs, r.endpoint, "");
                } catch (ApiException ae) {
                    lastErr = ae;
                    if (!ae.isHtml && ae.statusCode != 404 && ae.statusCode != 405) break;
                }
            }
            if (lastErr != null) throw lastErr;
            throw new IllegalStateException("查询 Claude 模型失败");
        }

        if ("gemini".equals(effectiveProto)) {
            Map<String, String> h = new LinkedHashMap<>();
            if (!key.isEmpty()) {
                h.put("x-goog-api-key", key);
                if (!isOfficialGoogle(cleanBase)) {
                    h.put("Authorization", "Bearer " + key);
                }
            }
            Exception lastErr = null;
            for (String endpoint : candidateEndpoints(cleanBase, "/models?pageSize=100", "/v1beta")) {
                try {
                    HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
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
                    List<String> rawList = new ArrayList<>(set);
                    Collections.sort(rawList);

                    // Detect relays (e.g. TideVerse) whose /v1beta/models only exposes image-gen Gemini models
                    boolean hasAnyChat = false;
                    for (String m : rawList) {
                        if (!isNonChatModel(m)) {
                            hasAnyChat = true;
                            break;
                        }
                    }
                    if (!isOfficialGoogle(cleanBase) && !hasAnyChat) {
                        try {
                            ModelsFetchResult autoFallback = fetchModelsInternal(cfg, "auto");
                            if (!autoFallback.models.isEmpty()) {
                                return new ModelsFetchResult(
                                        autoFallback.models,
                                        Math.max(autoFallback.filteredNonChat, rawList.size()),
                                        autoFallback.latencyMs,
                                        autoFallback.endpoint,
                                        "检测到该中转站 /v1beta 仅返回绘图类 Gemini 模型，已自动切换中转站自动路由拉取全部对话模型"
                                );
                            }
                        } catch (Exception ignored) {
                        }
                    }

                    int[] dropped = new int[1];
                    List<String> chat = filterChatModels(rawList, dropped);
                    return new ModelsFetchResult(chat, dropped[0], r.latencyMs, r.endpoint, "");
                } catch (ApiException ae) {
                    lastErr = ae;
                    if (!ae.isHtml && ae.statusCode != 404 && ae.statusCode != 405) break;
                }
            }
            if (lastErr != null) throw lastErr;
            throw new IllegalStateException("查询 Gemini 模型失败");
        }

        // OpenAI-compatible OR Auto-Routing Relay (TideVerse / New-API / One-API / OpenRouter)
        Map<String, String> h = new LinkedHashMap<>();
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        ApiException lastApiErr = null;
        Exception lastErr = null;
        for (String endpoint : candidateEndpoints(cleanBase, "/models", "/v1")) {
            try {
                HttpResult r = httpJson(endpoint, "GET", h, null, 12000);
                List<String> raw = extractModels(r.jsonRoot);
                boolean hasAnyChat = false;
                for (String m : raw) {
                    if (!isNonChatModel(m)) {
                        hasAnyChat = true;
                        break;
                    }
                }
                if ("auto".equals(effectiveProto) && !hasAnyChat) {
                    ModelsFetchResult pricing = fetchNewApiPricingModels(origin, raw.size());
                    if (pricing != null) return pricing;
                }
                int[] dropped = new int[1];
                List<String> chat = filterChatModels(raw, dropped);
                return new ModelsFetchResult(chat, dropped[0], r.latencyMs, r.endpoint, "");
            } catch (ApiException ae) {
                lastApiErr = ae;
                lastErr = ae;
                if (!ae.isHtml && ae.statusCode != 404 && ae.statusCode != 405) break;
            }
        }

        if ("auto".equals(effectiveProto) && (lastApiErr == null || lastApiErr.statusCode != 401)) {
            ModelsFetchResult pricing = fetchNewApiPricingModels(origin, 0);
            if (pricing != null) return pricing;
        }

        if (lastErr != null) throw lastErr;
        throw new IllegalStateException("查询模型列表失败");
    }

    public static String fetchModelsJson(KisekiPrefs cfg) {
        JSONObject out = new JSONObject();
        try {
            ModelsFetchResult res = fetchModelsInternal(cfg, null);
            out.put("ok", true);
            out.put("models", new JSONArray(res.models));
            out.put("count", res.models.size());
            out.put("filteredNonChat", res.filteredNonChat);
            out.put("latencyMs", res.latencyMs);
            out.put("endpoint", res.endpoint != null ? res.endpoint : "");
            out.put("sourceNote", res.sourceNote);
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
            try {
                ModelsFetchResult res = fetchModelsInternal(cfg, null);
                String extra = res.filteredNonChat > 0 ? ("（已过滤 " + res.filteredNonChat + " 个绘图/视频模型）") : "";
                String note = !res.sourceNote.isEmpty() ? ("；" + res.sourceNote) : "";
                out.put("ok", true);
                out.put("latencyMs", res.latencyMs);
                out.put("models", new JSONArray(res.models));
                out.put("modelCount", res.models.size());
                out.put("filteredNonChat", res.filteredNonChat);
                out.put("sourceNote", res.sourceNote);
                out.put("message", "接口连通正常（" + res.latencyMs + "ms · " + res.models.size() + " 个可用对话模型" + extra + note + "）");
                return out.toString();
            } catch (ApiException ae) {
                if (ae.isHtml || ae.statusCode == 404 || ae.statusCode == 405 || ae.statusCode == 501) {
                    long start = System.currentTimeMillis();
                    CompletionResult cr = callCompletionWithRoute("你好", cfg, "brushoff");
                    long elapsed = System.currentTimeMillis() - start;
                    out.put("ok", true);
                    out.put("latencyMs", elapsed);
                    out.put("models", new JSONArray());
                    out.put("modelCount", 0);
                    out.put("message", "接口连通正常（/models 未开放，已通过 " + cr.routeUsed + " 对话探测成功 · " + elapsed + "ms）");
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
            CompletionResult cr = callCompletionWithRoute(sample, cfg, cfg.scene);
            long elapsed = System.currentTimeMillis() - start;
            out.put("ok", true);
            out.put("output", cr.text);
            out.put("latencyMs", elapsed);
            out.put("model", cfg.llmModel);
            out.put("provider", cfg.llmProvider);
            out.put("routeUsed", cr.routeUsed);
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
            CompletionResult cr = callCompletionWithRoute(text, cfg, local.scene);
            return new KisekiEngine.KisekiResult(
                    text,
                    cr.text,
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

    private static String callOpenAiChat(String cleanBase, String key, String model, String userPrompt) throws Exception {
        JSONObject sysMsg = new JSONObject().put("role", "system").put("content", SYSTEM_PROMPT);
        JSONObject usrMsg = new JSONObject().put("role", "user").put("content", userPrompt);
        JSONObject payload = new JSONObject()
                .put("model", model)
                .put("messages", new JSONArray().put(sysMsg).put(usrMsg))
                .put("temperature", 0.85);
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, "/chat/completions", "/v1"), h, payload);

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
        if (cleaned.isEmpty()) throw new IllegalStateException("模型返回空内容");
        return cleaned;
    }

    private static String callOpenAiResponses(String cleanBase, String key, String model, String userPrompt) throws Exception {
        JSONObject payload = new JSONObject()
                .put("model", model)
                .put("instructions", SYSTEM_PROMPT)
                .put("input", userPrompt);
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, "/responses", "/v1"), h, payload);

        String rawText = json.optString("output_text", "");
        if (rawText.isEmpty()) {
            JSONArray outputArr = json.optJSONArray("output");
            if (outputArr != null) {
                StringBuilder sb = new StringBuilder();
                for (int i = 0; i < outputArr.length(); i++) {
                    JSONObject item = outputArr.optJSONObject(i);
                    if (item == null) continue;
                    JSONArray contentArr = item.optJSONArray("content");
                    if (contentArr == null) continue;
                    for (int j = 0; j < contentArr.length(); j++) {
                        JSONObject part = contentArr.optJSONObject(j);
                        if (part != null && !part.optString("text", "").isEmpty()) {
                            if (sb.length() > 0) sb.append('\n');
                            sb.append(part.optString("text", ""));
                        }
                    }
                }
                rawText = sb.toString();
            }
        }
        String cleaned = cleanOutput(rawText);
        if (cleaned.isEmpty()) throw new IllegalStateException("Responses API 返回空内容");
        return cleaned;
    }

    private static String callAnthropic(String cleanBase, String key, String model, String userPrompt) throws Exception {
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
        if (!key.isEmpty() && !isOfficialAnthropic(cleanBase)) {
            h.put("Authorization", "Bearer " + key);
        }
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, "/messages", "/v1"), h, payload);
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

    private static String callGemini(String cleanBase, String key, String model, String userPrompt) throws Exception {
        String modelId = model.startsWith("models/") ? model.substring("models/".length()) : model;
        String leaf = "/models/" + URLEncoder.encode(modelId, "UTF-8") + ":generateContent";
        JSONObject payload = new JSONObject()
                .put("systemInstruction", new JSONObject().put("parts", new JSONArray().put(new JSONObject().put("text", SYSTEM_PROMPT))))
                .put("contents", new JSONArray().put(new JSONObject()
                        .put("role", "user")
                        .put("parts", new JSONArray().put(new JSONObject().put("text", userPrompt)))))
                .put("generationConfig", new JSONObject().put("temperature", 0.85));
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        if (!key.isEmpty()) {
            h.put("x-goog-api-key", key);
            if (!isOfficialGoogle(cleanBase)) {
                h.put("Authorization", "Bearer " + key);
            }
        }
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, leaf, "/v1beta"), h, payload);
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

    private static CompletionResult callCompletionWithRoute(String text, KisekiPrefs cfg, String resolvedScene) throws Exception {
        String provider = (cfg.llmProvider == null || cfg.llmProvider.isEmpty()) ? "auto" : cfg.llmProvider;
        String cleanBase = sanitizeBaseUrl(cfg.llmBaseUrl, "https://api.openai.com/v1");
        String key = cfg.llmApiKey == null ? "" : cfg.llmApiKey.trim();
        if (key.isEmpty() && !isLocalUrl(cleanBase)) {
            throw new IllegalStateException("未配置 API Key");
        }
        if (key.isEmpty() && isLocalUrl(cleanBase)) {
            key = "ollama";
        }
        String model = cfg.llmModel == null ? "" : cfg.llmModel.trim();
        if (model.isEmpty()) {
            throw new IllegalStateException("未指定模型名称（可先点击“查询模型”）");
        }
        if (isNonChatModel(model)) {
            throw new IllegalStateException(
                    "当前所选模型「" + model + "」属于绘图/视频/嵌入模型，无法用于文本改写，请换选对话模型（如 gemini-2.5-flash / deepseek / claude / gpt）。");
        }

        String userPrompt = "请将以下原句改写为轨言轨语：\n"
                + "- 等级：" + cfg.level + "\n"
                + "- 场景：" + resolvedScene + "\n"
                + "- 多方报菜名：" + (cfg.enableRollCall ? "开启（仅原句多方）" : "关闭") + "\n"
                + "- 允许日语感叹词：" + (cfg.allowJapanese ? "允许" : "禁用") + "\n\n"
                + "原句：\n" + text;

        if ("anthropic".equals(provider)) {
            return new CompletionResult(callAnthropic(cleanBase, key, model, userPrompt), "anthropic");
        }

        if ("gemini".equals(provider)) {
            try {
                return new CompletionResult(callGemini(cleanBase, key, model, userPrompt), "gemini");
            } catch (ApiException ae) {
                if (!isOfficialGoogle(cleanBase) && ae.statusCode != 401 && ae.statusCode != 403) {
                    return new CompletionResult(callOpenAiChat(cleanBase, key, model, userPrompt), "openai_compat(fallback)");
                }
                throw ae;
            }
        }

        if ("openai_compat".equals(provider)) {
            try {
                return new CompletionResult(callOpenAiChat(cleanBase, key, model, userPrompt), "openai_compat");
            } catch (ApiException ae) {
                String msgLow = ae.getMessage() == null ? "" : ae.getMessage().toLowerCase(Locale.ROOT);
                if (msgLow.contains("responses") || ae.statusCode == 404 || ae.statusCode == 405) {
                    try {
                        return new CompletionResult(callOpenAiResponses(cleanBase, key, model, userPrompt), "openai_responses");
                    } catch (Exception ignored) {
                    }
                }
                throw ae;
            }
        }

        // Auto-Routing Mode ("auto")
        if (isOfficialAnthropic(cleanBase)) {
            return new CompletionResult(callAnthropic(cleanBase, key, model, userPrompt), "auto->anthropic");
        }
        if (isOfficialGoogle(cleanBase)) {
            return new CompletionResult(callGemini(cleanBase, key, model, userPrompt), "auto->gemini");
        }

        String lowModel = model.toLowerCase(Locale.ROOT);
        List<String> routeOrder = new ArrayList<>();
        routeOrder.add("openai");
        if (lowModel.contains("claude")) {
            routeOrder.add("anthropic");
        } else if (lowModel.contains("gemini")) {
            routeOrder.add("gemini");
        }
        routeOrder.add("responses");

        Exception lastErr = null;
        for (String route : routeOrder) {
            try {
                if ("openai".equals(route)) {
                    return new CompletionResult(callOpenAiChat(cleanBase, key, model, userPrompt), "auto->openai");
                } else if ("anthropic".equals(route)) {
                    return new CompletionResult(callAnthropic(cleanBase, key, model, userPrompt), "auto->anthropic");
                } else if ("gemini".equals(route)) {
                    return new CompletionResult(callGemini(cleanBase, key, model, userPrompt), "auto->gemini");
                } else {
                    return new CompletionResult(callOpenAiResponses(cleanBase, key, model, userPrompt), "auto->responses");
                }
            } catch (ApiException ae) {
                lastErr = ae;
                if (ae.statusCode == 401) throw ae;
            } catch (Exception e) {
                lastErr = e;
            }
        }
        if (lastErr != null) throw lastErr;
        throw new IllegalStateException("自动路由所有协议均调用失败");
    }
}
