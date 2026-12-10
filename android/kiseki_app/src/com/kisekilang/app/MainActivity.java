package com.kisekilang.app;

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

import com.meme.core.KisekiEngine;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Main Orbal dark-gold control panel & sandbox hosted in local WebView.
 */
public final class MainActivity extends Activity {

    private WebView webView;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        KisekiPrefs.getEngine(this);

        Window win = getWindow();
        win.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
        win.setStatusBarColor(0xFF0B0F17);
        win.setNavigationBarColor(0xFF0B0F17);

        webView = new WebView(this);
        webView.setBackgroundColor(0xFF0B0F17);
        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        webView.addJavascriptInterface(new Bridge(), "AndroidBridge");
        setContentView(webView);
        webView.loadUrl("file:///android_asset/index.html");
    }

    private String resultToJson(KisekiEngine.KisekiResult res, boolean ok) {
        try {
            JSONObject out = new JSONObject();
            out.put("ok", ok);
            out.put("transformed", res.transformed);
            out.put("scene", res.scene);
            out.put("sceneShort", KisekiEngine.sceneShortName(res.scene));
            out.put("mode", res.mode);
            out.put("elements", new JSONArray(res.elementsUsed));
            out.put("parties", new JSONArray(res.parties));
            if (res.error != null) out.put("error", res.error);
            return out.toString();
        } catch (Exception e) {
            return "{\"ok\":false}";
        }
    }

    public final class Bridge {

        @JavascriptInterface
        public String getConfigJson() {
            return KisekiPrefs.load(MainActivity.this).toJson();
        }

        @JavascriptInterface
        public String saveConfigJson(String json) {
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            cfg.updateFromJson(json);
            cfg.save(MainActivity.this);
            return cfg.toJson();
        }

        @JavascriptInterface
        public String transformLocal(String text, long seed) {
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            KisekiEngine.KisekiResult res = KisekiPrefs.getEngine(MainActivity.this).transform(
                    text,
                    cfg.level,
                    cfg.scene,
                    cfg.enableRollCall,
                    cfg.allowJapanese,
                    cfg.preserveChatTokens,
                    seed < 0 ? null : seed);
            return resultToJson(res, true);
        }

        @JavascriptInterface
        public void transformAiSandbox(String text) {
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            KisekiEngine engine = KisekiPrefs.getEngine(MainActivity.this);
            new Thread(() -> {
                KisekiEngine.KisekiResult res = LlmClient.transformAuto(text, engine, cfg, null, true);
                String payload = resultToJson(res, true);
                runOnUiThread(() -> webView.evaluateJavascript(
                        "window.onAiSandboxResult && window.onAiSandboxResult(" + JSONObject.quote(payload) + ")",
                        null));
            }).start();
        }

        @JavascriptInterface
        public void transformClipboard() {
            String clip = ClipboardHelper.readText(MainActivity.this);
            if (clip.trim().isEmpty()) {
                showToast("剪贴板里没有文字，先去复制一句吧");
                return;
            }
            if (KisekiEngine.isAlreadyKiseki(clip)) {
                showToast("这段话已经是纯正轨言轨语了");
                return;
            }
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            KisekiEngine engine = KisekiPrefs.getEngine(MainActivity.this);
            KisekiPrefs.saveLastOriginal(MainActivity.this, clip);

            if ("llm_with_fallback".equals(cfg.engineMode)) {
                showToast("✨ 正在吟唱导力术式...");
                new Thread(() -> {
                    KisekiEngine.KisekiResult res = LlmClient.transformAuto(clip, engine, cfg, null, true);
                    ClipboardHelper.writeText(MainActivity.this, "Kiseki-Lang", res.transformed);
                    String prefix = "llm".equals(res.mode) ? "✨ AI轨化完成: " : "⚡ AI不可用已回退本地: ";
                    String payload = resultToJson(res, true);
                    runOnUiThread(() -> {
                        Toast.makeText(MainActivity.this, prefix + ClipboardHelper.preview(res.transformed), Toast.LENGTH_SHORT).show();
                        webView.evaluateJavascript(
                                "window.onClipTransformed && window.onClipTransformed(" + JSONObject.quote(payload) + ")",
                                null);
                    });
                }).start();
                return;
            }

            KisekiEngine.KisekiResult res = engine.transform(
                    clip, cfg.level, cfg.scene, cfg.enableRollCall, cfg.allowJapanese, cfg.preserveChatTokens, null);
            ClipboardHelper.writeText(MainActivity.this, "Kiseki-Lang", res.transformed);
            showToast("⚡ 已轨化剪贴板: " + ClipboardHelper.preview(res.transformed));
            String payload = resultToJson(res, true);
            runOnUiThread(() -> webView.evaluateJavascript(
                    "window.onClipTransformed && window.onClipTransformed(" + JSONObject.quote(payload) + ")",
                    null));
        }

        @JavascriptInterface
        public void undoClipboard() {
            String prev = KisekiPrefs.getLastOriginal(MainActivity.this);
            if (prev == null) {
                showToast("没有可还原的剪贴板记录");
                return;
            }
            ClipboardHelper.writeText(MainActivity.this, "Kiseki-Undo", prev);
            showToast("↩ 已还原剪贴板: " + ClipboardHelper.preview(prev));
        }

        @JavascriptInterface
        public void copyText(String text) {
            ClipboardHelper.writeText(MainActivity.this, "Kiseki-Lang", text == null ? "" : text);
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
