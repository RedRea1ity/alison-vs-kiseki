package com.scp2565.alison;

import android.content.Context;
import android.content.SharedPreferences;

import com.meme.core.AlisonEngine;
import com.meme.core.MiniSegmenter;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.InputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * SharedPreferences storage and singleton AlisonEngine provider.
 */
public final class AlisonPrefs {

    private static final String PREF_NAME = "alison_cfg";
    private static final List<String> BUILTIN_TARGETS = Arrays.asList(
            "艾莉森·埃尔卡特",
            "艾莉森埃卡尔特",
            "[数据删除]",
            "[已编辑]"
    );

    private static volatile AlisonEngine cachedEngine;

    public String target = AlisonEngine.DEFAULT_TARGET;
    public List<String> recentTargets = new ArrayList<>(BUILTIN_TARGETS);
    public String level = "standard";
    public double intensity = 0.72;
    public boolean progressive = true;
    public boolean sticky = true;
    public boolean preserveChatTokens = true;
    public boolean avoidExcessiveRepeat = true;

    public static AlisonEngine getEngine(Context ctx) {
        if (cachedEngine == null) {
            synchronized (AlisonPrefs.class) {
                if (cachedEngine == null) {
                    MiniSegmenter seg = new MiniSegmenter();
                    try (InputStream is = ctx.getApplicationContext().getAssets().open("dict_mini.tsv")) {
                        seg.load(is);
                    } catch (Exception ignored) {
                    }
                    cachedEngine = new AlisonEngine(seg);
                }
            }
        }
        return cachedEngine;
    }

    public static AlisonPrefs load(Context ctx) {
        SharedPreferences sp = ctx.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
        AlisonPrefs cfg = new AlisonPrefs();
        cfg.target = sp.getString("target", AlisonEngine.DEFAULT_TARGET);
        if (cfg.target == null || cfg.target.trim().isEmpty()) {
            cfg.target = AlisonEngine.DEFAULT_TARGET;
        } else {
            cfg.target = cfg.target.trim();
        }
        cfg.level = sp.getString("level", "standard");
        if (!"mild".equals(cfg.level) && !"standard".equals(cfg.level) && !"ae_class".equals(cfg.level)) {
            cfg.level = "standard";
        }
        cfg.intensity = Math.max(0.0, Math.min(1.0, (double) sp.getFloat("intensity", 0.72f)));
        cfg.progressive = sp.getBoolean("progressive", true);
        cfg.sticky = sp.getBoolean("sticky", true);
        cfg.preserveChatTokens = sp.getBoolean("preserve_chat_tokens", true);
        cfg.avoidExcessiveRepeat = sp.getBoolean("avoid_excessive_repeat", true);

        Set<String> merged = new LinkedHashSet<>();
        merged.add(cfg.target);
        try {
            JSONArray arr = new JSONArray(sp.getString("recent_targets", "[]"));
            for (int i = 0; i < arr.length(); i++) {
                String item = arr.optString(i, "").trim();
                if (!item.isEmpty()) merged.add(item);
            }
        } catch (Exception ignored) {
        }
        merged.addAll(BUILTIN_TARGETS);
        cfg.recentTargets = new ArrayList<>(merged);
        if (cfg.recentTargets.size() > 8) {
            cfg.recentTargets = cfg.recentTargets.subList(0, 8);
        }
        return cfg;
    }

    public void save(Context ctx) {
        if (target == null || target.trim().isEmpty()) {
            target = AlisonEngine.DEFAULT_TARGET;
        } else {
            target = target.trim();
        }
        Set<String> merged = new LinkedHashSet<>();
        merged.add(target);
        merged.addAll(recentTargets);
        merged.addAll(BUILTIN_TARGETS);
        recentTargets = new ArrayList<>(merged);
        if (recentTargets.size() > 8) {
            recentTargets = recentTargets.subList(0, 8);
        }

        JSONArray arr = new JSONArray();
        for (String t : recentTargets) arr.put(t);

        SharedPreferences sp = ctx.getApplicationContext().getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
        sp.edit()
                .putString("target", target)
                .putString("recent_targets", arr.toString())
                .putString("level", level)
                .putFloat("intensity", (float) intensity)
                .putBoolean("progressive", progressive)
                .putBoolean("sticky", sticky)
                .putBoolean("preserve_chat_tokens", preserveChatTokens)
                .putBoolean("avoid_excessive_repeat", avoidExcessiveRepeat)
                .apply();
    }

    public String toJson() {
        try {
            JSONObject obj = new JSONObject();
            obj.put("target", target);
            obj.put("recentTargets", new JSONArray(recentTargets));
            obj.put("level", level);
            obj.put("intensity", intensity);
            obj.put("progressive", progressive);
            obj.put("sticky", sticky);
            obj.put("preserveChatTokens", preserveChatTokens);
            obj.put("avoidExcessiveRepeat", avoidExcessiveRepeat);
            return obj.toString();
        } catch (Exception e) {
            return "{}";
        }
    }

    public void updateFromJson(String jsonStr) {
        try {
            JSONObject obj = new JSONObject(jsonStr);
            if (obj.has("target")) target = obj.optString("target", target).trim();
            if (obj.has("level")) {
                String lvl = obj.optString("level", level);
                if ("mild".equals(lvl) || "standard".equals(lvl) || "ae_class".equals(lvl)) {
                    level = lvl;
                }
            }
            if (obj.has("intensity")) {
                intensity = Math.max(0.0, Math.min(1.0, obj.optDouble("intensity", intensity)));
            }
            if (obj.has("progressive")) progressive = obj.optBoolean("progressive", progressive);
            if (obj.has("sticky")) sticky = obj.optBoolean("sticky", sticky);
            if (obj.has("preserveChatTokens")) preserveChatTokens = obj.optBoolean("preserveChatTokens", preserveChatTokens);
            if (obj.has("avoidExcessiveRepeat")) avoidExcessiveRepeat = obj.optBoolean("avoidExcessiveRepeat", avoidExcessiveRepeat);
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
