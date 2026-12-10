package com.kisekilang.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;

import com.meme.core.KisekiEngine;

/**
 * Handles Android floating text selection menu ("轨言轨语").
 */
public final class ProcessTextActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent intent = getIntent();
        CharSequence selected = intent != null ? intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT) : null;
        boolean readOnly = intent != null && intent.getBooleanExtra(Intent.EXTRA_PROCESS_TEXT_READONLY, true);

        if (selected == null || selected.length() == 0) {
            finish();
            return;
        }
        String src = selected.toString();
        KisekiPrefs cfg = KisekiPrefs.load(this);
        KisekiEngine engine = KisekiPrefs.getEngine(this);

        if ("llm_with_fallback".equals(cfg.engineMode)) {
            new Thread(() -> {
                KisekiEngine.KisekiResult res = LlmClient.transformAuto(src, engine, cfg, null, true);
                runOnUiThread(() -> complete(src, res, readOnly));
            }).start();
        } else {
            KisekiEngine.KisekiResult res = engine.transform(
                    src, cfg.level, cfg.scene, cfg.enableRollCall, cfg.allowJapanese, cfg.preserveChatTokens, null);
            complete(src, res, readOnly);
        }
    }

    private void complete(String src, KisekiEngine.KisekiResult res, boolean readOnly) {
        if (!readOnly) {
            Intent out = new Intent();
            out.putExtra(Intent.EXTRA_PROCESS_TEXT, res.transformed);
            setResult(RESULT_OK, out);
            Toast.makeText(this, "⚡ 已原地轨化 (" + KisekiEngine.sceneShortName(res.scene) + ")", Toast.LENGTH_SHORT).show();
        } else {
            KisekiPrefs.saveLastOriginal(this, src);
            ClipboardHelper.writeText(this, "Kiseki-Lang", res.transformed);
            Toast.makeText(this, "⚡ 已轨化并复制: " + ClipboardHelper.preview(res.transformed), Toast.LENGTH_SHORT).show();
        }
        finish();
    }
}
