package com.kisekilang.app;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;

/**
 * Clipboard read/write helpers for kiseki-lang Android app.
 */
public final class ClipboardHelper {

    public static String readText(Context ctx) {
        ClipboardManager cm = (ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm == null || !cm.hasPrimaryClip()) {
            return "";
        }
        ClipData clip = cm.getPrimaryClip();
        if (clip == null || clip.getItemCount() == 0) {
            return "";
        }
        CharSequence cs = clip.getItemAt(0).coerceToText(ctx);
        return cs == null ? "" : cs.toString();
    }

    public static void writeText(Context ctx, String label, String text) {
        ClipboardManager cm = (ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null) {
            cm.setPrimaryClip(ClipData.newPlainText(label, text));
        }
    }

    public static String preview(String text) {
        if (text == null) return "";
        String flat = text.replaceAll("\\s+", " ").trim();
        return flat.length() > 42 ? flat.substring(0, 40) + "..." : flat;
    }
}
