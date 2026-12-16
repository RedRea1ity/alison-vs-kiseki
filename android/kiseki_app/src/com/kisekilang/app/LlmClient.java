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
import java.net.SocketTimeoutException;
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
            + "5. 语言铁律（中文模式）：全文必须严格使用简体中文输出！绝对禁止在长文改写中翻译或漂移成整段日文；即使开启日语感叹词点缀，也仅限句首极少量（1~2处）短词，正文叙述与对白必须 100% 为简体中文。\n"
            + "6. 只输出改写结果，不要解释。";

    private static final String SYSTEM_PROMPT_JA =
            "あなたは「英雄伝説 軌跡シリーズ」特有の謎めいた言い回し（軌言軌語 / kiseki-lang）に特化したリライト端末です。"
            + "ユーザーが入力した文章（日本語・中国語・英語など）を、自然で重厚な日本語の軌跡シリーズ風フレーズに書き換えてください。\n"
            + "ルール：\n"
            + "1. 核心：明らかなことも「まだ真実が見えていない」かのように語り、正体が分かっている相手も「あのお方 / 例の人物」と伏せる。\n"
            + "2. 固有名詞・組織名・出来事は「あのお方 / 表向きは / 水面下では / 例の計画 / あの件」などにぼかす。複数の勢力や人物が原文に並んでいる場合のみ、順番に名前を挙げて意味深に並べる。\n"
            + "3. 「なるほど……」「表向きは……いや、正確には」「その必要はない」「真実はいつも水面下に」などの定番セリフを同じ表現の連続なく織り交ぜる。\n"
            + "4. 原文の @メンション、[絵文字]、Emoji、URL はそのまま保持する。\n"
            + "5. 全文を自然な日本語のみで出力すること。解説・注釈・前置きは一切書かないこと。";

    private static final String SYSTEM_PROMPT_ZH_REPAIR =
            "你刚才错误地输出了日文！请将用户提供的这段轨言轨语完整改写为纯简体中文，"
            + "完整保留轨迹谜语人腔调、遮蔽、报菜名、原有信息以及所有 @提及/[表情]/Emoji/URL。"
            + "严禁保留任何日文句子或平假名/片假名！只输出最终简体中文结果。";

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

    private static boolean isNonRetryableRouteError(Exception e) {
        if (e == null) return false;
        if (e instanceof SocketTimeoutException) return true;
        if (e instanceof ApiException) {
            int sc = ((ApiException) e).statusCode;
            if (sc == 401 || sc == 402 || sc == 403 || sc == 429) return true;
        }
        String msg = e.getMessage() == null ? "" : e.getMessage().toLowerCase(Locale.ROOT);
        String[] markers = {
                "timed out", "timeout", "smartrouter", "价格上限", "不提供模型",
                "已下线", "model_not_found", "insufficient_quota", "quota",
                "balance", "余额", "rate limit", "limit exceeded"
        };
        for (String tok : markers) {
            if (msg.contains(tok)) return true;
        }
        return false;
    }

    private static String enrichRelayError(String message) {
        String msg = (message == null || message.trim().isEmpty()) ? "请求失败" : message;
        String low = msg.toLowerCase(Locale.ROOT);
        if (msg.contains("价格上限") || low.contains("smartrouter")) {
            if (!msg.contains("💡")) {
                msg += "\n💡 提示：该模型超出当前中转站 Key 的档位/价格上限或无可用上游线路，请换选低价模型（如 gemini-2.5-flash），或点击「🎯 自动挑可用模型」；若需高档模型请在控制台创建 Pro/Max Key。";
            }
        } else if (msg.contains("不提供模型") || msg.contains("已下线") || low.contains("model_not_found")) {
            if (!msg.contains("💡")) {
                msg += "\n💡 提示：该模型在当前中转站已下线或不在当前 Key 绑定的产品分组内，请点击「🎯 自动挑可用模型」自动锁定可用模型。";
            }
        }
        return msg;
    }

    private static List<String> rankProbeCandidates(List<String> models) {
        Set<String> preferred = new LinkedHashSet<>();
        Collections.addAll(preferred,
                "gemini-2.5-flash", "deepseek-chat", "deepseek-v4.1-flash",
                "gpt-4o-mini", "claude-haiku-4-5", "claude-3-5-haiku-20241022",
                "qwen-plus", "glm-4-flash");

        Set<String> unique = new LinkedHashSet<>();
        if (models != null) {
            for (String m : models) {
                if (m != null && !m.trim().isEmpty() && !isNonChatModel(m)) {
                    unique.add(m.trim());
                }
            }
        }
        List<String> ranked = new ArrayList<>(unique);
        Collections.sort(ranked, (a, b) -> {
            int sa = candidateBucket(a.toLowerCase(Locale.ROOT), preferred);
            int sb = candidateBucket(b.toLowerCase(Locale.ROOT), preferred);
            if (sa != sb) return Integer.compare(sa, sb);
            return a.toLowerCase(Locale.ROOT).compareTo(b.toLowerCase(Locale.ROOT));
        });
        return ranked;
    }

    private static int candidateBucket(String low, Set<String> preferred) {
        if (preferred.contains(low)) return 0;
        boolean hasFast = low.contains("flash") || low.contains("mini") || low.contains("haiku");
        boolean hasHeavy = low.contains("high") || low.contains("preview") || low.contains("thinking");
        if (hasFast && !hasHeavy) return 1;
        if (hasFast) return 2;
        if (!hasHeavy && !low.contains("opus") && !low.contains("pro")) return 3;
        return 4;
    }

    private static ModelsFetchResult applyTideverseHint(ModelsFetchResult res, String origin) {
        if (res != null
                && !res.models.isEmpty()
                && res.sourceNote.isEmpty()
                && origin != null
                && origin.toLowerCase(Locale.ROOT).contains("tideverse.cn")) {
            boolean allGemini = true;
            boolean hasGen4 = false;
            for (String m : res.models) {
                String low = m.toLowerCase(Locale.ROOT);
                if (!low.startsWith("gemini-")) allGemini = false;
                if (low.contains("gemini-4")) hasGen4 = true;
            }
            if (allGemini && !hasGen4) {
                return new ModelsFetchResult(
                        res.models,
                        res.filteredNonChat,
                        res.latencyMs,
                        res.endpoint,
                        "潮汐宇宙单个 Key 仅返回所绑定「产品分组×档位」内的模型（Gemini 4 需 gemini:max 档位，Claude/GPT 需建对应分组 Key）"
                );
            }
        }
        return res;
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
            conn.setRequestProperty("User-Agent", "KisekiLang-Android/1.3.2");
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
            String extracted = "";
            try {
                Object errParsed = new JSONTokener(raw.trim()).nextValue();
                if (errParsed instanceof JSONObject) {
                    JSONObject eo = (JSONObject) errParsed;
                    JSONObject inner = eo.optJSONObject("error");
                    if (inner != null) {
                        extracted = inner.optString("message", "").trim();
                    }
                    if (extracted.isEmpty()) {
                        extracted = eo.optString("message", "").trim();
                    }
                }
            } catch (Exception ignored) {
            }
            String snippet = !extracted.isEmpty() ? extracted : raw.trim();
            if (snippet.length() > 220) snippet = snippet.substring(0, 220);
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
                return applyTideverseHint(
                        new ModelsFetchResult(chat, dropped[0], r.latencyMs, r.endpoint, ""),
                        origin
                );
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
                    CompletionResult cr = callCompletionWithRoute("你好", cfg, "brushoff", null, 20000);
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
            CompletionResult cr = callCompletionWithRoute(sample, cfg, cfg.scene, null, 20000);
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
            CompletionResult cr = callCompletionWithRoute(text, cfg, local.scene, null, 20000);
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

    public static String findWorkingModelJson(KisekiPrefs cfg, String candidatesJson) {
        JSONObject out = new JSONObject();
        try {
            List<String> candidateList = new ArrayList<>();
            if (candidatesJson != null && !candidatesJson.trim().isEmpty()) {
                try {
                    JSONArray arr = new JSONArray(candidatesJson);
                    for (int i = 0; i < arr.length(); i++) {
                        String s = arr.optString(i, "").trim();
                        if (!s.isEmpty()) candidateList.add(s);
                    }
                } catch (Exception ignored) {
                }
            }
            if (candidateList.isEmpty()) {
                ModelsFetchResult fetched = fetchModelsInternal(cfg, null);
                candidateList = fetched.models;
            }
            if (candidateList.isEmpty()) {
                out.put("ok", false);
                out.put("error", "未能获取到可用候选模型");
                return out.toString();
            }

            List<String> ranked = rankProbeCandidates(candidateList);
            if (ranked.isEmpty()) {
                out.put("ok", false);
                out.put("models", new JSONArray(candidateList));
                out.put("error", "没有找到可用于文本对话的模型");
                return out.toString();
            }

            int limit = Math.min(6, ranked.size());
            List<String> skipped = new ArrayList<>();
            for (int i = 0; i < limit; i++) {
                String candidate = ranked.get(i);
                long start = System.currentTimeMillis();
                try {
                    CompletionResult cr = callCompletionWithRoute("你好", cfg, "brushoff", candidate, 8000);
                    long elapsed = System.currentTimeMillis() - start;
                    String msg = "已自动锁定可用模型：" + candidate + "（" + elapsed + "ms · " + cr.routeUsed + "）";
                    if (!skipped.isEmpty()) {
                        msg += "，跳过 " + skipped.size() + " 个不可用/超价模型";
                    }
                    out.put("ok", true);
                    out.put("model", candidate);
                    out.put("routeUsed", cr.routeUsed);
                    out.put("latencyMs", elapsed);
                    out.put("testedCount", i + 1);
                    out.put("skippedCount", skipped.size());
                    out.put("models", new JSONArray(candidateList));
                    out.put("message", msg);
                    return out.toString();
                } catch (Exception e) {
                    if (e instanceof ApiException && ((ApiException) e).statusCode == 401) {
                        out.put("ok", false);
                        out.put("testedCount", i + 1);
                        out.put("models", new JSONArray(candidateList));
                        out.put("error", e.getMessage());
                        return out.toString();
                    }
                    String firstLine = e.getMessage() == null ? "失败" : e.getMessage().split("\\r?\\n")[0];
                    if (firstLine.length() > 70) firstLine = firstLine.substring(0, 70);
                    skipped.add(candidate + ": " + firstLine);
                }
            }

            StringBuilder summary = new StringBuilder();
            for (int i = 0; i < Math.min(3, skipped.size()); i++) {
                if (i > 0) summary.append(" | ");
                summary.append(skipped.get(i));
            }
            out.put("ok", false);
            out.put("testedCount", limit);
            out.put("skippedCount", skipped.size());
            out.put("models", new JSONArray(candidateList));
            out.put("error", "已探测 " + limit + " 个候选模型均不可用：" + summary);
            return out.toString();
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", e.getMessage() != null ? e.getMessage() : "自动探测失败");
            } catch (Exception ignored) {
            }
            return out.toString();
        }
    }

    private static JSONObject postWithFallback(
            List<String> endpoints,
            Map<String, String> headers,
            JSONObject payload,
            int timeoutMs) throws Exception {
        Exception lastErr = null;
        for (String ep : endpoints) {
            try {
                HttpResult r = httpJson(ep, "POST", headers, payload, timeoutMs);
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

    private static String callOpenAiChat(String cleanBase, String key, String model, String systemPrompt, String userPrompt, int timeoutMs) throws Exception {
        JSONObject sysMsg = new JSONObject().put("role", "system").put("content", systemPrompt);
        JSONObject usrMsg = new JSONObject().put("role", "user").put("content", userPrompt);
        JSONObject payload = new JSONObject()
                .put("model", model)
                .put("messages", new JSONArray().put(sysMsg).put(usrMsg))
                .put("temperature", 0.85);
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, "/chat/completions", "/v1"), h, payload, timeoutMs);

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

    private static String callOpenAiResponses(String cleanBase, String key, String model, String systemPrompt, String userPrompt, int timeoutMs) throws Exception {
        JSONObject payload = new JSONObject()
                .put("model", model)
                .put("instructions", systemPrompt)
                .put("input", userPrompt);
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        if (!key.isEmpty()) h.put("Authorization", "Bearer " + key);
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, "/responses", "/v1"), h, payload, timeoutMs);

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

    private static String callAnthropic(String cleanBase, String key, String model, String systemPrompt, String userPrompt, int timeoutMs) throws Exception {
        JSONObject payload = new JSONObject()
                .put("model", model)
                .put("max_tokens", 1024)
                .put("system", systemPrompt)
                .put("messages", new JSONArray().put(new JSONObject().put("role", "user").put("content", userPrompt)))
                .put("temperature", 0.85);
        Map<String, String> h = new LinkedHashMap<>();
        h.put("Content-Type", "application/json; charset=UTF-8");
        h.put("x-api-key", key);
        h.put("anthropic-version", "2023-06-01");
        if (!key.isEmpty() && !isOfficialAnthropic(cleanBase)) {
            h.put("Authorization", "Bearer " + key);
        }
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, "/messages", "/v1"), h, payload, timeoutMs);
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

    private static String callGemini(String cleanBase, String key, String model, String systemPrompt, String userPrompt, int timeoutMs) throws Exception {
        String modelId = model.startsWith("models/") ? model.substring("models/".length()) : model;
        String leaf = "/models/" + URLEncoder.encode(modelId, "UTF-8") + ":generateContent";
        JSONObject payload = new JSONObject()
                .put("systemInstruction", new JSONObject().put("parts", new JSONArray().put(new JSONObject().put("text", systemPrompt))))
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
        JSONObject json = postWithFallback(candidateEndpoints(cleanBase, leaf, "/v1beta"), h, payload, timeoutMs);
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

    public static int countJapaneseKana(String text) {
        if (text == null || text.isEmpty()) return 0;
        int count = 0;
        for (int i = 0; i < text.length(); i++) {
            char ch = text.charAt(i);
            if ((ch >= '\u3040' && ch <= '\u309F') || (ch >= '\u30A0' && ch <= '\u30FF')) {
                count++;
            }
        }
        return count;
    }

    public static boolean isJapaneseDrift(String text, boolean allowJapanese) {
        if (text == null) return false;
        String compact = text.replaceAll("\\s+", "");
        if (compact.isEmpty()) return false;
        int kana = countJapaneseKana(compact);
        double ratio = (double) kana / compact.length();
        if (!allowJapanese) {
            return kana >= 6 || (kana >= 3 && ratio > 0.15);
        }
        return kana >= 18 || (kana >= 8 && ratio > 0.12);
    }

    private static String buildSystemPrompt(String outputLang, boolean allowJapanese) {
        if ("ja".equals(outputLang)) {
            return SYSTEM_PROMPT_JA;
        }
        if (!allowJapanese) {
            return SYSTEM_PROMPT
                    + "\n严格补充：本次已禁用日语感叹词，输出中严禁出现任何日文平假名或片假名，必须 100% 为纯简体中文。";
        }
        return SYSTEM_PROMPT;
    }

    private static String buildUserPrompt(String text, KisekiPrefs cfg, String resolvedScene, String outputLang) {
        if ("ja".equals(outputLang)) {
            return "以下の文章を「軌跡シリーズ」風の日本語セリフ（軌言軌語）に書き換えてください：\n"
                    + "- 濃度レベル：" + cfg.level + "\n"
                    + "- シーン：" + resolvedScene + "\n"
                    + "- 複数勢力の列挙：" + (cfg.enableRollCall ? "有効（原文に登場する対象のみ）" : "無効") + "\n\n"
                    + "原文：\n" + text + "\n\n"
                    + "【指示】必ず自然な日本語（軌跡シリーズ風の口調）のみで書き換えて出力してください。";
        }
        String jpRule = cfg.allowJapanese
                ? "仅可点缀极少量短词（如 まさか……），主体叙述与台词必须 100% 为简体中文"
                : "严禁任何日文假名";
        String tailBan = cfg.allowJapanese ? "" : "且严禁包含任何日文假名！";
        return "请将以下原句改写为轨言轨语：\n"
                + "- 输出语言：简体中文（全文主体必须为简体中文，严禁长段漂移成日文）\n"
                + "- 等级：" + cfg.level + "\n"
                + "- 场景：" + resolvedScene + "\n"
                + "- 多方报菜名：" + (cfg.enableRollCall ? "开启（仅原句多方）" : "关闭") + "\n"
                + "- 日语感叹词：" + jpRule + "\n\n"
                + "原句：\n" + text + "\n\n"
                + "【重要提醒】无论原句多长，请严格使用简体中文输出改写后的轨言轨语，切勿输出整段日文！" + tailBan;
    }

    private static String invokeRouteFn(
            String fnKey, String cleanBase, String key, String model,
            String systemPrompt, String userPrompt, int timeoutMs) throws Exception {
        if ("anthropic".equals(fnKey)) {
            return callAnthropic(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
        } else if ("gemini".equals(fnKey)) {
            return callGemini(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
        } else if ("responses".equals(fnKey)) {
            return callOpenAiResponses(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
        }
        return callOpenAiChat(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
    }

    private static CompletionResult guardZhOutput(
            String outText, String routeLabel, String fnKey,
            String cleanBase, String key, String model,
            String outputLang, boolean allowJapanese, int timeoutMs) {
        if (!"zh".equals(outputLang) || !isJapaneseDrift(outText, allowJapanese)) {
            return new CompletionResult(outText, routeLabel);
        }
        String repairPrompt = "请将以下内容完整改写为纯简体中文（保留全部轨言轨语风格与聊天标记，严禁任何日文）：\n\n" + outText;
        try {
            String repaired = invokeRouteFn(fnKey, cleanBase, key, model, SYSTEM_PROMPT_ZH_REPAIR, repairPrompt, timeoutMs);
            if (countJapaneseKana(repaired) < countJapaneseKana(outText)) {
                return new CompletionResult(repaired, routeLabel + "+zh_guard");
            }
        } catch (Exception ignored) {
        }
        return new CompletionResult(outText, routeLabel);
    }

    private static Exception rethrowEnriched(Exception e) {
        if (e instanceof ApiException) {
            ApiException ae = (ApiException) e;
            return new ApiException(ae.statusCode, ae.isHtml, enrichRelayError(ae.getMessage()));
        }
        return new IllegalStateException(enrichRelayError(e.getMessage()), e);
    }

    private static CompletionResult callCompletionWithRoute(
            String text,
            KisekiPrefs cfg,
            String resolvedScene,
            String overrideModel,
            int timeoutMs) throws Exception {
        String provider = (cfg.llmProvider == null || cfg.llmProvider.isEmpty()) ? "auto" : cfg.llmProvider;
        String outputLang = "ja".equals(cfg.llmOutputLang) ? "ja" : "zh";
        String cleanBase = sanitizeBaseUrl(cfg.llmBaseUrl, "https://api.openai.com/v1");
        String key = cfg.llmApiKey == null ? "" : cfg.llmApiKey.trim();
        if (key.isEmpty() && !isLocalUrl(cleanBase)) {
            throw new IllegalStateException("未配置 API Key");
        }
        if (key.isEmpty() && isLocalUrl(cleanBase)) {
            key = "ollama";
        }
        String rawModel = (overrideModel != null && !overrideModel.trim().isEmpty()) ? overrideModel : cfg.llmModel;
        String model = rawModel == null ? "" : rawModel.trim();
        if (model.isEmpty()) {
            throw new IllegalStateException("未指定模型名称（可先点击“查询模型”）");
        }
        if (isNonChatModel(model)) {
            throw new IllegalStateException(
                    "当前所选模型「" + model + "」属于绘图/视频/嵌入模型，无法用于文本改写，请换选对话模型（如 gemini-2.5-flash / deepseek / claude / gpt）。");
        }

        String systemPrompt = buildSystemPrompt(outputLang, cfg.allowJapanese);
        String userPrompt = buildUserPrompt(text, cfg, resolvedScene, outputLang);

        if ("anthropic".equals(provider)) {
            try {
                String out = callAnthropic(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
                return guardZhOutput(out, "anthropic", "anthropic", cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
            } catch (Exception e) {
                throw rethrowEnriched(e);
            }
        }

        if ("gemini".equals(provider)) {
            try {
                String out = callGemini(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
                return guardZhOutput(out, "gemini", "gemini", cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
            } catch (Exception e) {
                if (!isOfficialGoogle(cleanBase) && !isNonRetryableRouteError(e)) {
                    try {
                        String out = callOpenAiChat(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
                        return guardZhOutput(out, "openai_compat(fallback)", "openai", cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
                    } catch (Exception e2) {
                        throw rethrowEnriched(e2);
                    }
                }
                throw rethrowEnriched(e);
            }
        }

        if ("openai_compat".equals(provider)) {
            try {
                String out = callOpenAiChat(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
                return guardZhOutput(out, "openai_compat", "openai", cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
            } catch (Exception e) {
                String msgLow = e.getMessage() == null ? "" : e.getMessage().toLowerCase(Locale.ROOT);
                boolean status404Or405 = (e instanceof ApiException) && (((ApiException) e).statusCode == 404 || ((ApiException) e).statusCode == 405);
                if (!isNonRetryableRouteError(e) && (msgLow.contains("responses") || status404Or405)) {
                    try {
                        String out = callOpenAiResponses(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
                        return guardZhOutput(out, "openai_responses", "responses", cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
                    } catch (Exception ignored) {
                    }
                }
                throw rethrowEnriched(e);
            }
        }

        // Auto-Routing Mode ("auto")
        if (isOfficialAnthropic(cleanBase)) {
            String out = callAnthropic(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
            return guardZhOutput(out, "auto->anthropic", "anthropic", cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
        }
        if (isOfficialGoogle(cleanBase)) {
            String out = callGemini(cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
            return guardZhOutput(out, "auto->gemini", "gemini", cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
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

        Exception firstMeaningfulErr = null;
        Exception lastErr = null;
        for (String route : routeOrder) {
            try {
                String out = invokeRouteFn(route, cleanBase, key, model, systemPrompt, userPrompt, timeoutMs);
                return guardZhOutput(out, "auto->" + route, route, cleanBase, key, model, outputLang, cfg.allowJapanese, timeoutMs);
            } catch (Exception e) {
                lastErr = e;
                boolean isHtml = (e instanceof ApiException) && ((ApiException) e).isHtml;
                if (firstMeaningfulErr == null && !isHtml) {
                    firstMeaningfulErr = e;
                }
                if (isNonRetryableRouteError(e)) {
                    throw rethrowEnriched(e);
                }
            }
        }
        Exception finalErr = firstMeaningfulErr != null ? firstMeaningfulErr : lastErr;
        if (finalErr != null) throw rethrowEnriched(finalErr);
        throw new IllegalStateException("自动路由所有协议均调用失败");
    }
}
