package com.kisekilang.app;

import android.app.Activity;
import android.os.Bundle;
import android.widget.Toast;

import com.meme.core.KisekiEngine;

/**
 * Transparent trampoline launched by Quick Settings Tile to read & transform clipboard with focus.
 */
public final class QuickTileActivity extends Activity {

    private boolean handled = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (!hasFocus || handled) {
            return;
        }
        handled = true;

        String clip = ClipboardHelper.readText(this);
        if (clip.trim().isEmpty()) {
            Toast.makeText(this, "剪贴板里没有文字，先复制一句人话再点磁贴", Toast.LENGTH_SHORT).show();
            finish();
            return;
        }
        if (KisekiEngine.isAlreadyKiseki(clip)) {
            Toast.makeText(this, "这段话已经是纯正轨言轨语了", Toast.LENGTH_SHORT).show();
            finish();
            return;
        }

        KisekiPrefs cfg = KisekiPrefs.load(this);
        KisekiEngine engine = KisekiPrefs.getEngine(this);

        if ("llm_with_fallback".equals(cfg.engineMode) || "llm_only".equals(cfg.engineMode)) {
            new Thread(() -> {
                KisekiEngine.KisekiResult res = LlmClient.transformAuto(clip, engine, cfg, null, cfg.engineMode);
                runOnUiThread(() -> {
                    if ("llm_error".equals(res.mode)) {
                        Toast.makeText(this, "❌ 纯 AI 失败（未降级）: " + res.error, Toast.LENGTH_LONG).show();
                    } else {
                        KisekiPrefs.saveLastOriginal(this, clip);
                        ClipboardHelper.writeText(this, "Kiseki-Lang", res.transformed);
                        String tag = "llm".equals(res.mode) ? "✨ AI轨化完成: " : "⚡ AI无效已降级规则: ";
                        Toast.makeText(this, tag + ClipboardHelper.preview(res.transformed), Toast.LENGTH_SHORT).show();
                    }
                    finish();
                });
            }).start();
        } else {
            KisekiPrefs.saveLastOriginal(this, clip);
            KisekiEngine.KisekiResult res = engine.transform(
                    clip, cfg.level, cfg.scene, cfg.enableRollCall, cfg.allowJapanese, cfg.preserveChatTokens, null);
            ClipboardHelper.writeText(this, "Kiseki-Lang", res.transformed);
            Toast.makeText(this, "⚡ 剪贴板已轨化 [" + KisekiEngine.sceneShortName(res.scene) + "]: " + ClipboardHelper.preview(res.transformed), Toast.LENGTH_SHORT).show();
            finish();
        }
    }
}
