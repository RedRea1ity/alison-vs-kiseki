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

    private void dispatchJs(String fnName, String jsonPayload) {
        runOnUiThread(() -> webView.evaluateJavascript(
                "window." + fnName + " && window." + fnName + "(" + JSONObject.quote(jsonPayload) + ")",
                null));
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
            String runMode = "llm_only".equals(cfg.engineMode) ? "llm_only" : "llm_with_fallback";
            new Thread(() -> {
                KisekiEngine.KisekiResult res = LlmClient.transformAuto(text, engine, cfg, null, runMode);
                dispatchJs("onAiSandboxResult", resultToJson(res, !"llm_error".equals(res.mode)));
            }).start();
        }

        @JavascriptInterface
        public void fetchModels() {
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            new Thread(() -> dispatchJs("onModelsResult", LlmClient.fetchModelsJson(cfg))).start();
        }

        @JavascriptInterface
        public void probeWorkingModel(String candidatesJson) {
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            new Thread(() -> dispatchJs("onProbeWorkingResult", LlmClient.findWorkingModelJson(cfg, candidatesJson))).start();
        }

        @JavascriptInterface
        public void testConnection() {
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            new Thread(() -> dispatchJs("onConnTestResult", LlmClient.testConnectionJson(cfg))).start();
        }

        @JavascriptInterface
        public void testGeneration(String sampleText) {
            KisekiPrefs cfg = KisekiPrefs.load(MainActivity.this);
            new Thread(() -> dispatchJs("onGenTestResult", LlmClient.testGenerationJson(sampleText, cfg))).start();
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

            if ("llm_with_fallback".equals(cfg.engineMode) || "llm_only".equals(cfg.engineMode)) {
                showToast("llm_only".equals(cfg.engineMode)
                        ? "✨ 纯 AI 模式请求中（不降级）..."
                        : "✨ 正在吟唱导力术式...");
                new Thread(() -> {
                    KisekiEngine.KisekiResult res = LlmClient.transformAuto(clip, engine, cfg, null, cfg.engineMode);
                    if ("llm_error".equals(res.mode)) {
                        String payload = resultToJson(res, false);
                        runOnUiThread(() -> {
                            Toast.makeText(MainActivity.this, "❌ 纯 AI 失败（未降级）: " + res.error, Toast.LENGTH_LONG).show();
                            webView.evaluateJavascript(
                                    "window.onClipTransformed && window.onClipTransformed(" + JSONObject.quote(payload) + ")",
                                    null);
                        });
                        return;
                    }
                    KisekiPrefs.saveLastOriginal(MainActivity.this, clip);
                    ClipboardHelper.writeText(MainActivity.this, "Kiseki-Lang", res.transformed);
                    String prefix = "llm".equals(res.mode) ? "✨ AI轨化完成: " : "⚡ AI无效已降级规则: ";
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

            KisekiPrefs.saveLastOriginal(MainActivity.this, clip);
            KisekiEngine.KisekiResult res = engine.transform(
                    clip, cfg.level, cfg.scene, cfg.enableRollCall, cfg.allowJapanese, cfg.preserveChatTokens, null);
            ClipboardHelper.writeText(MainActivity.this, "Kiseki-Lang", res.transformed);
            showToast("⚡ 已轨化剪贴板: " + ClipboardHelper.preview(res.transformed));
            dispatchJs("onClipTransformed", resultToJson(res, true));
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
            new Thread(() -> dispatchJs("onUpdateResult", UpdateHelper.checkLatestJson())).start();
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
