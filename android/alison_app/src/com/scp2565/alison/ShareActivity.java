package com.scp2565.alison;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;

import com.meme.core.AlisonEngine;

/**
 * Handles system Share Sheet ("分享到 -> 艾莉森污染").
 */
public final class ShareActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent intent = getIntent();
        String text = intent != null ? intent.getStringExtra(Intent.EXTRA_TEXT) : null;
        if (text != null && !text.trim().isEmpty()) {
            AlisonPrefs cfg = AlisonPrefs.load(this);
            AlisonPrefs.saveLastOriginal(this, text);
            AlisonEngine.InfectionResult res = AlisonPrefs.getEngine(this).infect(
                    text,
                    cfg.target,
                    cfg.level,
                    cfg.intensity,
                    cfg.progressive,
                    cfg.sticky,
                    cfg.preserveChatTokens,
                    cfg.avoidExcessiveRepeat,
                    null);
            ClipboardHelper.writeText(this, "SCP-2565", res.infected);
            Toast.makeText(this, "⚡ 已污染并复制: " + ClipboardHelper.preview(res.infected), Toast.LENGTH_SHORT).show();
        } else {
            Toast.makeText(this, "没有收到可污染的文本", Toast.LENGTH_SHORT).show();
        }
        finish();
    }
}
