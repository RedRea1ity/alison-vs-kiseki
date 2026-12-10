package com.meme.core;

/**
 * Semantic version comparison utility for GitHub dual-track releases (alison-vX.Y.Z / kiseki-vX.Y.Z).
 */
public final class SemverUtil {

    public static String stripTrackPrefix(String tag, String trackPrefix) {
        if (tag == null) return "0.0.0";
        String s = tag.trim();
        if (trackPrefix != null && !trackPrefix.isEmpty() && s.startsWith(trackPrefix)) {
            s = s.substring(trackPrefix.length());
        } else if (s.startsWith("v") || s.startsWith("V")) {
            s = s.substring(1);
        }
        int dash = s.indexOf('-');
        if (dash >= 0) {
            s = s.substring(0, dash);
        }
        return s.trim();
    }

    /**
     * Returns > 0 if remoteVersion > currentVersion, 0 if equal, < 0 if older.
     */
    public static int compareVersions(String remoteVersion, String currentVersion) {
        int[] r = parseParts(remoteVersion);
        int[] c = parseParts(currentVersion);
        int len = Math.max(r.length, c.length);
        for (int i = 0; i < len; i++) {
            int rv = i < r.length ? r[i] : 0;
            int cv = i < c.length ? c[i] : 0;
            if (rv != cv) {
                return Integer.compare(rv, cv);
            }
        }
        return 0;
    }

    private static int[] parseParts(String version) {
        if (version == null || version.trim().isEmpty()) {
            return new int[]{0, 0, 0};
        }
        String clean = version.trim();
        if (clean.startsWith("v") || clean.startsWith("V")) {
            clean = clean.substring(1);
        }
        int dash = clean.indexOf('-');
        if (dash >= 0) {
            clean = clean.substring(0, dash);
        }
        String[] raw = clean.split("\\.");
        int[] out = new int[Math.max(3, raw.length)];
        for (int i = 0; i < raw.length; i++) {
            try {
                out[i] = Integer.parseInt(raw[i].replaceAll("[^0-9]", ""));
            } catch (Exception e) {
                out[i] = 0;
            }
        }
        return out;
    }
}
