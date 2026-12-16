package com.kisekilang.app;

import android.content.Context;
import android.content.SharedPreferences;

import com.meme.core.KisekiEngine;
import com.meme.core.MiniSegmenter;

import org.json.JSONObject;

import java.io.InputStream;

/**
 * SharedPreferences persistence and singleton KisekiEngine provider.
 */
public final class KisekiPrefs {

    private static final String PREF_NAME = "kiseki_cfg";
    private static volatile KisekiEngine cachedEngine;

    public String level = "standard";
    public String scene = "auto";
    public boolean enableRollCall = true;
    public boolean allowJapanese = true;
    public boolean preserveChatTokens = true;
    public String engineMode = "local"; // "local" | "llm_with_fallback" | "llm_only"
    public String llmProvider = "auto"; // "auto" | "openai_compat" | "anthropic" | "gemini"
    public String llmOutputLang = "zh"; // "zh" | "ja"
    public String llmBaseUrl = "https://api.openai.com/v1";
    public String llmApiKey = "";
    public String llmModel = "gpt-4o-mini";

    public static KisekiEngine getEngine(Context ctx) {
        if (cachedEngine == null) {
            synchronized (KisekiPrefs.class) {
                if (cachedEngine == null) {
                    MiniSegmenter seg = new MiniSegmenter();
                    try (InputStream is = ctx.getApplicationContext().getAssets().open("dict_mini.tsv")) {
                        seg.load(is);
                    } catch (Exception ignored) {
                    }
                    cachedEngine = new KisekiEngine(seg);
                }
            }
        }
        return cachedEngine;
    }

    public static KisekiPrefs load(Context ctx) {
        SharedPreferences sp = ctx.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
        KisekiPrefs cfg = new KisekiPrefs();
        cfg.level = sp.getString("level", "standard");
        if (!"mild".equals(cfg.level) && !"standard".equals(cfg.level) && !"abyss".equals(cfg.level)) {
            cfg.level = "standard";
        }
        cfg.scene = sp.getString("scene", "auto");
        if (!"auto".equals(cfg.scene) && !"greeting".equals(cfg.scene) && !"confrontation".equals(cfg.scene)
                && !"casual".equals(cfg.scene) && !"work".equals(cfg.scene) && !"brushoff".equals(cfg.scene)) {
            cfg.scene = "auto";
        }
        cfg.enableRollCall = sp.getBoolean("enable_roll_call", true);
        cfg.allowJapanese = sp.getBoolean("allow_japanese", true);
        cfg.preserveChatTokens = sp.getBoolean("preserve_chat_tokens", true);
        cfg.engineMode = sp.getString("engine_mode", "local");
        if (!"local".equals(cfg.engineMode)
                && !"llm_with_fallback".equals(cfg.engineMode)
                && !"llm_only".equals(cfg.engineMode)) {
            cfg.engineMode = "local";
        }
        cfg.llmProvider = sp.getString("llm_provider", "auto");
        if (!"auto".equals(cfg.llmProvider)
                && !"openai_compat".equals(cfg.llmProvider)
                && !"anthropic".equals(cfg.llmProvider)
                && !"gemini".equals(cfg.llmProvider)) {
            cfg.llmProvider = "auto";
        }
        cfg.llmOutputLang = sp.getString("llm_output_lang", "zh");
        if (!"zh".equals(cfg.llmOutputLang) && !"ja".equals(cfg.llmOutputLang)) {
            cfg.llmOutputLang = "zh";
        }
        cfg.llmBaseUrl = sp.getString("llm_base_url", "https://api.openai.com/v1");
        cfg.llmApiKey = sp.getString("llm_api_key", "");
        cfg.llmModel = sp.getString("llm_model", "gpt-4o-mini");
        return cfg;
    }

    public void save(Context ctx) {
        SharedPreferences sp = ctx.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
        sp.edit()
                .putString("level", level)
                .putString("scene", scene)
                .putBoolean("enable_roll_call", enableRollCall)
                .putBoolean("allow_japanese", allowJapanese)
                .putBoolean("preserve_chat_tokens", preserveChatTokens)
                .putString("engine_mode", engineMode)
                .putString("llm_provider", llmProvider)
                .putString("llm_output_lang", llmOutputLang)
                .putString("llm_base_url", llmBaseUrl == null ? "https://api.openai.com/v1" : llmBaseUrl.trim())
                .putString("llm_api_key", llmApiKey == null ? "" : llmApiKey.trim())
                .putString("llm_model", llmModel == null ? "" : llmModel.trim())
                .apply();
    }

    public String toJson() {
        try {
            JSONObject obj = new JSONObject();
            obj.put("level", level);
            obj.put("scene", scene);
            obj.put("enableRollCall", enableRollCall);
            obj.put("allowJapanese", allowJapanese);
            obj.put("preserveChatTokens", preserveChatTokens);
            obj.put("engineMode", engineMode);
            obj.put("llmProvider", llmProvider);
            obj.put("llmOutputLang", llmOutputLang);
            obj.put("llmBaseUrl", llmBaseUrl);
            obj.put("llmApiKey", llmApiKey);
            obj.put("llmModel", llmModel);
            return obj.toString();
        } catch (Exception e) {
            return "{}";
        }
    }

    public void updateFromJson(String jsonStr) {
        try {
            JSONObject obj = new JSONObject(jsonStr);
            if (obj.has("level")) {
                String lvl = obj.optString("level", level);
                if ("mild".equals(lvl) || "standard".equals(lvl) || "abyss".equals(lvl)) level = lvl;
            }
            if (obj.has("scene")) {
                String sc = obj.optString("scene", scene);
                if ("auto".equals(sc) || "greeting".equals(sc) || "confrontation".equals(sc)
                        || "casual".equals(sc) || "work".equals(sc) || "brushoff".equals(sc)) {
                    scene = sc;
                }
            }
            if (obj.has("enableRollCall")) enableRollCall = obj.optBoolean("enableRollCall", enableRollCall);
            if (obj.has("allowJapanese")) allowJapanese = obj.optBoolean("allowJapanese", allowJapanese);
            if (obj.has("preserveChatTokens")) preserveChatTokens = obj.optBoolean("preserveChatTokens", preserveChatTokens);
            if (obj.has("engineMode")) {
                String em = obj.optString("engineMode", engineMode);
                if ("local".equals(em) || "llm_with_fallback".equals(em) || "llm_only".equals(em)) {
                    engineMode = em;
                }
            }
            if (obj.has("llmProvider")) {
                String pr = obj.optString("llmProvider", llmProvider);
                if ("auto".equals(pr) || "openai_compat".equals(pr) || "anthropic".equals(pr) || "gemini".equals(pr)) {
                    llmProvider = pr;
                }
            }
            if (obj.has("llmOutputLang")) {
                String lang = obj.optString("llmOutputLang", llmOutputLang);
                if ("zh".equals(lang) || "ja".equals(lang)) {
                    llmOutputLang = lang;
                }
            }
            if (obj.has("llmBaseUrl")) llmBaseUrl = obj.optString("llmBaseUrl", llmBaseUrl).trim();
            if (obj.has("llmApiKey")) llmApiKey = obj.optString("llmApiKey", llmApiKey).trim();
            if (obj.has("llmModel")) llmModel = obj.optString("llmModel", llmModel).trim();
        } catch (Exception ignored) {
        }
    }

    public static void saveLastOriginal(Context ctx, String original) {
        SharedPreferences sp = ctx.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
        sp.edit().putString("last_original", original).apply();
    }

    public static String getLastOriginal(Context ctx) {
        SharedPreferences sp = ctx.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
        return sp.getString("last_original", null);
    }
}
