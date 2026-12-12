package com.kisekilang.app;

import com.meme.core.SemverUtil;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * Checks GitHub Releases on the Kiseki-Lang dual-track ("kiseki-v*").
 */
public final class UpdateHelper {

    public static final String REPO = "RedRea1ity/alison-vs-kiseki";
    public static final String TRACK_PREFIX = "kiseki-v";
    public static final String CURRENT_VERSION = "1.3.0";
    public static final String RELEASES_PAGE = "https://github.com/" + REPO + "/releases";

    public static String checkLatestJson() {
        JSONObject out = new JSONObject();
        try {
            out.put("currentVersion", CURRENT_VERSION);
            out.put("track", "轨言轨语主线");
            out.put("releasesPage", RELEASES_PAGE);

            URL url = new URL("https://api.github.com/repos/" + REPO + "/releases?per_page=20");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(10000);
            conn.setRequestProperty("Accept", "application/vnd.github+json");
            conn.setRequestProperty("User-Agent", "KisekiLang-Android/" + CURRENT_VERSION);

            int code = conn.getResponseCode();
            InputStream stream = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
            StringBuilder sb = new StringBuilder();
            if (stream != null) {
                try (BufferedReader br = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = br.readLine()) != null) sb.append(line);
                }
            }
            conn.disconnect();

            if (code < 200 || code >= 300) {
                out.put("ok", false);
                out.put("error", "GitHub API HTTP " + code);
                return out.toString();
            }

            JSONArray releases = new JSONArray(sb.toString());
            JSONObject matched = null;
            for (int i = 0; i < releases.length(); i++) {
                JSONObject rel = releases.getJSONObject(i);
                if (rel.optBoolean("draft", false)) continue;
                String tag = rel.optString("tag_name", "");
                if (tag.startsWith(TRACK_PREFIX)) {
                    matched = rel;
                    break;
                }
            }

            if (matched == null) {
                out.put("ok", true);
                out.put("hasUpdate", false);
                out.put("latestTag", TRACK_PREFIX + CURRENT_VERSION);
                out.put("message", "当前主线尚无更新发布");
                return out.toString();
            }

            String tag = matched.optString("tag_name", "");
            String remoteVer = SemverUtil.stripTrackPrefix(tag, TRACK_PREFIX);
            String htmlUrl = matched.optString("html_url", RELEASES_PAGE);
            String body = matched.optString("body", "").trim();
            if (body.length() > 140) body = body.substring(0, 138) + "...";

            String downloadUrl = htmlUrl;
            JSONArray assets = matched.optJSONArray("assets");
            if (assets != null) {
                for (int i = 0; i < assets.length(); i++) {
                    JSONObject asset = assets.getJSONObject(i);
                    String name = asset.optString("name", "");
                    if (name.endsWith(".apk")) {
                        downloadUrl = asset.optString("browser_download_url", htmlUrl);
                        break;
                    }
                }
            }

            boolean hasUpdate = SemverUtil.compareVersions(remoteVer, CURRENT_VERSION) > 0;
            out.put("ok", true);
            out.put("hasUpdate", hasUpdate);
            out.put("latestTag", tag);
            out.put("latestVersion", remoteVer);
            out.put("downloadUrl", downloadUrl);
            out.put("htmlUrl", htmlUrl);
            out.put("notes", body);
            return out.toString();
        } catch (Exception e) {
            try {
                out.put("ok", false);
                out.put("error", e.getMessage() != null ? e.getMessage() : "网络连接失败");
            } catch (Exception ignored) {
            }
            return out.toString();
        }
    }
}
