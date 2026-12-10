package com.scp2565.alison;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.widget.Toast;

import com.meme.core.AlisonEngine;

import org.json.JSONObject;

/**
 * Main dark-mode control panel & sandbox hosted in local WebView.
 */
public final class MainActivity extends Activity {

    private WebView webView;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        AlisonPrefs.getEngine(this);

        Window win = getWindow();
        win.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
        win.setStatusBarColor(0xFF0D1117);
        win.setNavigationBarColor(0xFF0D1117);

        webView = new WebView(this);
        webView.setBackgroundColor(0xFF0D1117);
        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        webView.addJavascriptInterface(new Bridge(), "AndroidBridge");
        setContentView(webView);
        webView.loadUrl("file:///android_asset/index.html");
    }

    public final class Bridge {

        @JavascriptInterface
        public String getConfigJson() {
            return AlisonPrefs.load(MainActivity.this).toJson();
        }

        @JavascriptInterface
        public String saveConfigJson(String json) {
            AlisonPrefs cfg = AlisonPrefs.load(MainActivity.this);
            cfg.updateFromJson(json);
            cfg.save(MainActivity.this);
            return cfg.toJson();
        }

        @JavascriptInterface
        public String infectText(String text, long seed) {
            AlisonPrefs cfg = AlisonPrefs.load(MainActivity.this);
            AlisonEngine engine = AlisonPrefs.getEngine(MainActivity.this);
            AlisonEngine.InfectionResult res = engine.infect(
                    text,
                    cfg.target,
                    cfg.level,
                    cfg.intensity,
                    cfg.progressive,
                    cfg.sticky,
                    cfg.preserveChatTokens,
                    cfg.avoidExcessiveRepeat,
                    seed < 0 ? null : seed);
            try {
                JSONObject out = new JSONObject();
                out.put("infected", res.infected);
                out.put("replacedCount", res.replacedCount);
                out.put("alreadySaturated", res.alreadySaturated);
                return out.toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public String infectClipboard() {
            String clip = ClipboardHelper.readText(MainActivity.this);
            if (clip.trim().isEmpty()) {
                showToast("剪贴板里没有文字，先去复制一句吧");
                return "{\"ok\":false,\"msg\":\"剪贴板为空\"}";
            }
            AlisonPrefs cfg = AlisonPrefs.load(MainActivity.this);
            if (AlisonEngine.isMostlyTarget(clip, cfg.target)) {
                showToast("这段话已经被完全同化了");
                return "{\"ok\":false,\"msg\":\"已同化\"}";
            }
            AlisonPrefs.saveLastOriginal(MainActivity.this, clip);
            AlisonEngine.InfectionResult res = AlisonPrefs.getEngine(MainActivity.this).infect(
                    clip,
                    cfg.target,
                    cfg.level,
                    cfg.intensity,
                    cfg.progressive,
                    cfg.sticky,
                    cfg.preserveChatTokens,
                    cfg.avoidExcessiveRepeat,
                    null);
            ClipboardHelper.writeText(MainActivity.this, "SCP-2565", res.infected);
            showToast("⚡ 已感染剪贴板 (" + res.replacedCount + "词): " + ClipboardHelper.preview(res.infected));
            try {
                JSONObject out = new JSONObject();
                out.put("ok", true);
                out.put("infected", res.infected);
                out.put("replacedCount", res.replacedCount);
                return out.toString();
            } catch (Exception e) {
                return "{\"ok\":true}";
            }
        }

        @JavascriptInterface
        public String undoClipboard() {
            String prev = AlisonPrefs.getLastOriginal(MainActivity.this);
            if (prev == null) {
                showToast("没有可还原的剪贴板记录");
                return "{\"ok\":false}";
            }
            ClipboardHelper.writeText(MainActivity.this, "SCP-2565-Undo", prev);
            showToast("↩ 已还原剪贴板: " + ClipboardHelper.preview(prev));
            return "{\"ok\":true}";
        }

        @JavascriptInterface
        public void copyText(String text) {
            ClipboardHelper.writeText(MainActivity.this, "SCP-2565", text == null ? "" : text);
            showToast("📋 已复制到剪贴板");
        }

        @JavascriptInterface
        public void showToast(String msg) {
            runOnUiThread(() -> Toast.makeText(MainActivity.this, msg, Toast.LENGTH_SHORT).show());
        }

        @JavascriptInterface
        public void checkForUpdates() {
            new Thread(() -> {
                String json = UpdateHelper.checkLatestJson();
                runOnUiThread(() -> webView.evaluateJavascript(
                        "window.onUpdateResult && window.onUpdateResult(" + JSONObject.quote(json) + ")",
                        null));
            }).start();
        }

        @JavascriptInterface
        public void openUrl(String url) {
            if (url == null || url.trim().isEmpty()) return;
            runOnUiThread(() -> {
                try {
                    Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url.trim()));
                    startActivity(intent);
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "无法打开链接: " + e.getMessage(), Toast.LENGTH_SHORT).show();
                }
            });
        }
    }
}
