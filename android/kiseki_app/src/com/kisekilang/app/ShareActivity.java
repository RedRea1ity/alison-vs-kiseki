package com.kisekilang.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;

import com.meme.core.KisekiEngine;

/**
 * Handles system Share Sheet ("分享到 -> 轨言轨语").
 */
public final class ShareActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent intent = getIntent();
        String text = intent != null ? intent.getStringExtra(Intent.EXTRA_TEXT) : null;
        if (text == null || text.trim().isEmpty()) {
            Toast.makeText(this, "没有收到可轨化的文本", Toast.LENGTH_SHORT).show();
            finish();
            return;
        }
        KisekiPrefs cfg = KisekiPrefs.load(this);
        KisekiEngine engine = KisekiPrefs.getEngine(this);

        if ("llm_with_fallback".equals(cfg.engineMode) || "llm_only".equals(cfg.engineMode)) {
            new Thread(() -> {
                KisekiEngine.KisekiResult res = LlmClient.transformAuto(text, engine, cfg, null, cfg.engineMode);
                runOnUiThread(() -> {
                    if ("llm_error".equals(res.mode)) {
                        Toast.makeText(this, "❌ 纯 AI 失败（未降级）: " + res.error, Toast.LENGTH_LONG).show();
                    } else {
                        KisekiPrefs.saveLastOriginal(this, text);
                        ClipboardHelper.writeText(this, "Kiseki-Lang", res.transformed);
                        String tag = "llm".equals(res.mode) ? "✨ AI已轨化并复制: " : "⚡ AI无效已降级规则: ";
                        Toast.makeText(this, tag + ClipboardHelper.preview(res.transformed), Toast.LENGTH_SHORT).show();
                    }
                    finish();
                });
            }).start();
        } else {
            KisekiPrefs.saveLastOriginal(this, text);
            KisekiEngine.KisekiResult res = engine.transform(
                    text, cfg.level, cfg.scene, cfg.enableRollCall, cfg.allowJapanese, cfg.preserveChatTokens, null);
            ClipboardHelper.writeText(this, "Kiseki-Lang", res.transformed);
            Toast.makeText(this, "⚡ 已轨化并复制: " + ClipboardHelper.preview(res.transformed), Toast.LENGTH_SHORT).show();
            finish();
        }
    }
}
