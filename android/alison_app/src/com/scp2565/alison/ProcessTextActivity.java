package com.scp2565.alison;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;

import com.meme.core.AlisonEngine;

/**
 * Handles Android floating text selection menu ("艾莉森同化").
 */
public final class ProcessTextActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent intent = getIntent();
        CharSequence selected = intent != null ? intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT) : null;
        boolean readOnly = intent != null && intent.getBooleanExtra(Intent.EXTRA_PROCESS_TEXT_READONLY, true);

        if (selected != null && selected.length() > 0) {
            String src = selected.toString();
            AlisonPrefs cfg = AlisonPrefs.load(this);
            AlisonEngine.InfectionResult res = AlisonPrefs.getEngine(this).infect(
                    src,
                    cfg.target,
                    cfg.level,
                    cfg.intensity,
                    cfg.progressive,
                    cfg.sticky,
                    cfg.preserveChatTokens,
                    cfg.avoidExcessiveRepeat,
                    null);

            if (!readOnly) {
                Intent out = new Intent();
                out.putExtra(Intent.EXTRA_PROCESS_TEXT, res.infected);
                setResult(RESULT_OK, out);
                Toast.makeText(this, "⚡ 已原地同化 (" + res.replacedCount + "词)", Toast.LENGTH_SHORT).show();
            } else {
                AlisonPrefs.saveLastOriginal(this, src);
                ClipboardHelper.writeText(this, "SCP-2565", res.infected);
                Toast.makeText(this, "⚡ 已污染并复制: " + ClipboardHelper.preview(res.infected), Toast.LENGTH_SHORT).show();
            }
        }
        finish();
    }
}
