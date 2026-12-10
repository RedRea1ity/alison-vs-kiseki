package com.meme.core;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Lightweight Maximum-Forward-Matching Chinese POS segmenter backed by dict_mini.tsv.
 */
public final class MiniSegmenter {

    public static final class Token {
        public final String word;
        public final String pos;

        public Token(String word, String pos) {
            this.word = word;
            this.pos = pos;
        }
    }

    private static final Pattern CHUNK_PATTERN = Pattern.compile(
            "[\\u4e00-\\u9fff]+|[A-Za-z]+(?:'[A-Za-z]+)?|\\d+(?:\\.\\d+)?|.");
    private static final Pattern CJK_PATTERN = Pattern.compile("[\\u4e00-\\u9fff]+");
    private static final Pattern ENG_PATTERN = Pattern.compile("[A-Za-z]+(?:'[A-Za-z]+)?");
    private static final Pattern NUM_PATTERN = Pattern.compile("\\d+(?:\\.\\d+)?");

    private final Map<String, String> dict = new HashMap<>(32768);
    private int maxWordLen = 1;

    public MiniSegmenter() {
    }

    public MiniSegmenter(InputStream dictStream) throws IOException {
        load(dictStream);
    }

    public void load(InputStream dictStream) throws IOException {
        if (dictStream == null) {
            return;
        }
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(dictStream, StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                String trimmed = line.trim();
                if (trimmed.isEmpty()) {
                    continue;
                }
                int tab = trimmed.indexOf('\t');
                if (tab <= 0 || tab >= trimmed.length() - 1) {
                    continue;
                }
                String word = trimmed.substring(0, tab);
                String pos = trimmed.substring(tab + 1);
                dict.put(word, pos);
                if (word.length() > maxWordLen) {
                    maxWordLen = word.length();
                }
            }
        }
    }

    public int size() {
        return dict.size();
    }

    public List<Token> cut(String text) {
        List<Token> out = new ArrayList<>();
        if (text == null || text.isEmpty()) {
            return out;
        }
        Matcher m = CHUNK_PATTERN.matcher(text);
        while (m.find()) {
            String chunk = m.group();
            if (ENG_PATTERN.matcher(chunk).matches()) {
                out.add(new Token(chunk, "eng"));
            } else if (NUM_PATTERN.matcher(chunk).matches()) {
                out.add(new Token(chunk, "m"));
            } else if (CJK_PATTERN.matcher(chunk).matches()) {
                cutCjk(chunk, out);
            } else {
                out.add(new Token(chunk, "x"));
            }
        }
        return out;
    }

    private void cutCjk(String run, List<Token> out) {
        int i = 0;
        int n = run.length();
        while (i < n) {
            String matched = null;
            String matchedPos = null;
            int maxTry = Math.min(maxWordLen, n - i);
            for (int len = maxTry; len >= 2; len--) {
                String sub = run.substring(i, i + len);
                String pos = dict.get(sub);
                if (pos != null) {
                    matched = sub;
                    matchedPos = pos;
                    break;
                }
            }
            if (matched != null) {
                out.add(new Token(matched, matchedPos));
                i += matched.length();
            } else {
                String ch = run.substring(i, i + 1);
                String singlePos = dict.get(ch);
                out.add(new Token(ch, singlePos != null ? singlePos : "n"));
                i += 1;
            }
        }
    }
}
