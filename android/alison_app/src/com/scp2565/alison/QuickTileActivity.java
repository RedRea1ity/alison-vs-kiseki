package com.scp2565.alison;

import android.app.Activity;
import android.os.Bundle;
import android.widget.Toast;

import com.meme.core.AlisonEngine;

/**
 * Transparent trampoline launched by Quick Settings Tile to satisfy Android 10+ clipboard focus rules.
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
            Toast.makeText(this, "剪贴板里没有文字，先复制朋友的话再点磁贴", Toast.LENGTH_SHORT).show();
            finish();
            return;
        }

        AlisonPrefs cfg = AlisonPrefs.load(this);
        if (AlisonEngine.isMostlyTarget(clip, cfg.target)) {
            Toast.makeText(this, "这段话已经被完全同化了", Toast.LENGTH_SHORT).show();
            finish();
            return;
        }

        AlisonPrefs.saveLastOriginal(this, clip);
        AlisonEngine.InfectionResult res = AlisonPrefs.getEngine(this).infect(
                clip,
                cfg.target,
                cfg.level,
                cfg.intensity,
                cfg.progressive,
                cfg.sticky,
                cfg.preserveChatTokens,
                cfg.avoidExcessiveRepeat,
                null);
        ClipboardHelper.writeText(this, "SCP-2565", res.infected);
        Toast.makeText(this, "⚡ 剪贴板已感染 (" + res.replacedCount + "词): " + ClipboardHelper.preview(res.infected), Toast.LENGTH_SHORT).show();
        finish();
    }
}
