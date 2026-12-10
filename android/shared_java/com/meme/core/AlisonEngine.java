package com.meme.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure-Java port of SCP-2565 (Alison Eckhart) semantic infection engine.
 */
public final class AlisonEngine {

    public static final String DEFAULT_TARGET = "艾莉森·埃尔卡特";

    public static final class InfectionResult {
        public final String original;
        public final String infected;
        public final int replacedCount;
        public final int totalTokens;
        public final List<String> infectedTerms;
        public final boolean alreadySaturated;

        public InfectionResult(
                String original,
                String infected,
                int replacedCount,
                int totalTokens,
                List<String> infectedTerms,
                boolean alreadySaturated) {
            this.original = original;
            this.infected = infected;
            this.replacedCount = replacedCount;
            this.totalTokens = totalTokens;
            this.infectedTerms = infectedTerms;
            this.alreadySaturated = alreadySaturated;
        }
    }

    private static final class Segment {
        final String text;
        final boolean isProtected;
        final boolean isTarget;
        final boolean isWhitespace;

        Segment(String text, boolean isProtected, boolean isTarget, boolean isWhitespace) {
            this.text = text;
            this.isProtected = isProtected;
            this.isTarget = isTarget;
            this.isWhitespace = isWhitespace;
        }
    }

    private static final class TokenItem {
        final String text;
        final String pos;
        final boolean isProtected;
        final boolean isTarget;
        final boolean isWhitespace;
        final double weight;

        TokenItem(String text, String pos, boolean isProtected, boolean isTarget, boolean isWhitespace, double weight) {
            this.text = text;
            this.pos = pos;
            this.isProtected = isProtected;
            this.isTarget = isTarget;
            this.isWhitespace = isWhitespace;
            this.weight = weight;
        }
    }

    private static final Set<String> SKELETON_WORDS = new HashSet<>(Arrays.asList(
            "的", "地", "得", "了", "着", "过", "吗", "呢", "吧", "啊", "呀", "哦",
            "哈", "嗯", "嘛", "罢", "呗", "啦", "哇", "呐", "呵", "么", "唉", "哎",
            "在", "把", "被", "对", "从", "向", "给", "让", "跟", "和", "与", "或",
            "及", "并", "但", "但是", "然而", "因为", "所以", "如果", "虽然", "可是",
            "不过", "而且", "并且", "就", "都", "也", "还", "又", "再", "才", "很",
            "太", "真", "更", "最", "不", "没", "没有", "别", "莫", "挺", "好", "于",
            "以", "将", "而", "则", "却", "只", "刚", "正", "已经", "居然", "竟然",
            "简直", "到底", "难道",
            "是", "有", "会", "要", "能", "可以", "应该", "想要", "觉得", "认为",
            "知道", "感觉", "变成", "成为", "去", "来", "说", "想", "看", "做", "搞"
    ));

    private static final Set<String> AE_STRICT_KEEP_WORDS = new HashSet<>(Arrays.asList(
            "的", "地", "得", "了", "着", "过", "吗", "呢", "吧", "啊", "呀", "哦",
            "哈", "嗯", "嘛", "罢", "呗", "啦", "哇", "呐", "呵", "么", "唉", "哎",
            "在", "把", "被", "对", "从", "向", "给", "让", "跟", "和", "与", "或",
            "但", "但是", "因为", "所以", "如果", "虽然", "是", "有", "不", "没",
            "没有", "别", "都", "也", "就"
    ));

    private static final Set<String> ENGLISH_STOPWORDS = new HashSet<>(Arrays.asList(
            "a", "an", "the", "is", "am", "are", "was", "were", "be", "been", "being",
            "to", "of", "in", "on", "at", "for", "with", "by", "from", "into", "about",
            "as", "and", "or", "but", "not", "no", "if", "so", "than", "then", "do",
            "does", "did", "can", "could", "will", "would", "should", "shall", "may",
            "might", "must", "that", "this", "these", "those", "it", "its", "just",
            "very", "too"
    ));

    private static final Set<String> AE_ENGLISH_STRICT_KEEP = new HashSet<>(Arrays.asList(
            "a", "an", "the", "is", "am", "are", "was", "were", "be", "to", "of",
            "in", "on", "at", "for", "with", "by", "and", "or", "but", "not", "if", "so"
    ));

    private static final Pattern ENGLISH_WORD_RE = Pattern.compile("[A-Za-z]+(?:'[A-Za-z]+)?");
    private static final String URL_PAT = "https?://[^\\s<>\"'\\]\\)]+";
    private static final String CHAT_EMOJI_PAT = "\\[[^\\[\\]\\r\\n]{1,8}\\]";
    private static final String MENTION_PAT = "@[\\w\\u4e00-\\u9fff.-]+";
    private static final String UNICODE_EMOJI_PAT = "[\\x{1F300}-\\x{1FAFF}\\u2600-\\u27BF]+";
    private static final String NEWLINE_PAT = "\\r?\\n";
    private static final String SPACE_PAT = "[ \\t]+";
    private static final String PUNCT_PAT = "[^\\w\\s\\u4e00-\\u9fff]+";

    private final MiniSegmenter segmenter;

    public AlisonEngine(MiniSegmenter segmenter) {
        this.segmenter = segmenter != null ? segmenter : new MiniSegmenter();
    }

    public static double defaultIntensityFor(String level) {
        if ("mild".equals(level)) {
            return 0.45;
        }
        if ("ae_class".equals(level)) {
            return 0.95;
        }
        return 0.72;
    }

    public static int maxConsecutiveFor(String level) {
        return "ae_class".equals(level) ? 3 : 2;
    }

    public static boolean isMostlyTarget(String text, String target) {
        if (text == null || target == null) {
            return false;
        }
        String cleanedText = text.replaceAll("\\s+", "");
        String cleanedTarget = target.replaceAll("\\s+", "");
        if (cleanedText.isEmpty() || cleanedTarget.isEmpty()) {
            return false;
        }
        int count = 0;
        int idx = 0;
        while ((idx = cleanedText.indexOf(cleanedTarget, idx)) >= 0) {
            count++;
            idx += cleanedTarget.length();
        }
        if (count == 0) {
            return false;
        }
        return ((double) (count * cleanedTarget.length()) / cleanedText.length()) >= 0.70;
    }

    public InfectionResult infect(
            String text,
            String target,
            String level,
            Double intensity,
            boolean progressive,
            boolean stickyInfection,
            boolean preserveChatTokens,
            boolean avoidExcessiveRepeat,
            Long seed) {
        if (text == null || text.isEmpty()) {
            return new InfectionResult(
                    text == null ? "" : text,
                    text == null ? "" : text,
                    0, 0, new ArrayList<>(), false);
        }
        String cleanTarget = (target == null || target.trim().isEmpty()) ? DEFAULT_TARGET : target.trim();
        String activeLevel = ("mild".equals(level) || "standard".equals(level) || "ae_class".equals(level))
                ? level : "standard";
        double baseProb = intensity == null
                ? defaultIntensityFor(activeLevel)
                : Math.max(0.0, Math.min(1.0, intensity));
        int maxConsecutive = maxConsecutiveFor(activeLevel);
        Random rng = seed == null ? new Random() : new Random(seed);
        boolean saturated = isMostlyTarget(text, cleanTarget);

        List<Segment> segments = splitProtectedSegments(text, cleanTarget, preserveChatTokens);
        List<TokenItem> tokens = new ArrayList<>();
        for (Segment seg : segments) {
            if (seg.isProtected) {
                tokens.add(new TokenItem(seg.text, "protected", true, seg.isTarget, seg.isWhitespace, 0.0));
            } else {
                for (MiniSegmenter.Token tok : segmenter.cut(seg.text)) {
                    double w = computeWeight(tok.word, tok.pos, activeLevel);
                    tokens.add(new TokenItem(tok.word, tok.pos, false, false, false, w));
                }
            }
        }

        List<Integer> candidateIndices = new ArrayList<>();
        Map<Integer, Integer> candidateRank = new HashMap<>();
        for (int i = 0; i < tokens.size(); i++) {
            TokenItem tok = tokens.get(i);
            if (!tok.isProtected && tok.weight > 0.0) {
                candidateRank.put(i, candidateIndices.size());
                candidateIndices.add(i);
            }
        }

        int totalCandidates = candidateIndices.size();
        Set<String> infectedVocab = new HashSet<>();
        Set<String> preservedVocab = new HashSet<>();
        boolean[] replacedFlags = new boolean[tokens.size()];
        int consecutiveTarget = 0;
        int replacedCount = 0;
        List<String> infectedTerms = new ArrayList<>();

        for (int i = 0; i < tokens.size(); i++) {
            TokenItem tok = tokens.get(i);
            if (tok.isProtected || tok.weight <= 0.0) {
                if (tok.isTarget) {
                    consecutiveTarget++;
                } else if (!tok.isWhitespace) {
                    consecutiveTarget = 0;
                }
                continue;
            }
            if (baseProb <= 0.0) {
                consecutiveTarget = 0;
                continue;
            }

            String key = tok.text.toLowerCase(Locale.ROOT);
            int rank = candidateRank.get(i);
            double progress = totalCandidates > 1 ? ((double) rank / (totalCandidates - 1)) : 1.0;

            boolean shouldReplace;
            if (stickyInfection && infectedVocab.contains(key)) {
                shouldReplace = true;
            } else if ("mild".equals(activeLevel) && stickyInfection && preservedVocab.contains(key)) {
                shouldReplace = false;
            } else {
                double prob = baseProb * tok.weight;
                if (progressive) {
                    prob *= (0.75 + 0.50 * progress);
                }
                double cap = "ae_class".equals(activeLevel) ? 0.99 : 0.98;
                prob = Math.max(0.0, Math.min(cap, prob));
                shouldReplace = rng.nextDouble() < prob;
            }

            if (shouldReplace && avoidExcessiveRepeat && consecutiveTarget >= maxConsecutive) {
                shouldReplace = false;
            }

            if (shouldReplace) {
                replacedFlags[i] = true;
                replacedCount++;
                consecutiveTarget++;
                infectedVocab.add(key);
                if (!infectedTerms.contains(tok.text)) {
                    infectedTerms.add(tok.text);
                }
            } else {
                consecutiveTarget = 0;
                if ("mild".equals(activeLevel)) {
                    preservedVocab.add(key);
                }
            }
        }

        if (baseProb > 0.0 && replacedCount == 0 && !candidateIndices.isEmpty() && !saturated) {
            int bestIdx = candidateIndices.get(0);
            for (int idx : candidateIndices) {
                TokenItem cur = tokens.get(idx);
                TokenItem best = tokens.get(bestIdx);
                if (cur.weight > best.weight
                        || (cur.weight == best.weight && cur.text.length() > best.text.length())
                        || (cur.weight == best.weight && cur.text.length() == best.text.length() && idx > bestIdx)) {
                    bestIdx = idx;
                }
            }
            replacedFlags[bestIdx] = true;
            replacedCount = 1;
            infectedTerms.add(tokens.get(bestIdx).text);
        }

        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < tokens.size(); i++) {
            sb.append(replacedFlags[i] ? cleanTarget : tokens.get(i).text);
        }
        return new InfectionResult(
                text,
                sb.toString(),
                replacedCount,
                tokens.size(),
                infectedTerms,
                saturated);
    }

    private List<Segment> splitProtectedSegments(String text, String target, boolean preserveChatTokens) {
        List<String> names = new ArrayList<>();
        List<String> pats = new ArrayList<>();

        names.add("NEWLINE");
        pats.add(NEWLINE_PAT);
        if (target != null && !target.isEmpty()) {
            names.add("TARGET");
            pats.add(Pattern.quote(target));
        }
        if (preserveChatTokens) {
            names.add("URL");
            pats.add(URL_PAT);
            names.add("CHATEMOJI");
            pats.add(CHAT_EMOJI_PAT);
            names.add("MENTION");
            pats.add(MENTION_PAT);
            names.add("UNICODEEMOJI");
            pats.add(UNICODE_EMOJI_PAT);
        }
        names.add("SPACE");
        pats.add(SPACE_PAT);
        names.add("PUNCT");
        pats.add(PUNCT_PAT);

        StringBuilder regex = new StringBuilder();
        for (int i = 0; i < names.size(); i++) {
            if (i > 0) {
                regex.append('|');
            }
            regex.append("(?<").append(names.get(i)).append('>').append(pats.get(i)).append(')');
        }
        Pattern master = Pattern.compile(regex.toString());
        Matcher m = master.matcher(text);

        List<Segment> segments = new ArrayList<>();
        int pos = 0;
        while (m.find()) {
            if (m.start() > pos) {
                segments.add(new Segment(text.substring(pos, m.start()), false, false, false));
            }
            boolean isTarget = target != null && !target.isEmpty() && m.group("TARGET") != null;
            boolean isWs = m.group("NEWLINE") != null || m.group("SPACE") != null;
            segments.add(new Segment(m.group(), true, isTarget, isWs));
            pos = m.end();
        }
        if (pos < text.length()) {
            segments.add(new Segment(text.substring(pos), false, false, false));
        }
        return segments;
    }

    private double computeWeight(String word, String pos, String level) {
        if ("x".equals(pos)) {
            return 0.0;
        }
        String lower = word.toLowerCase(Locale.ROOT);
        if ("eng".equals(pos) || ENGLISH_WORD_RE.matcher(word).matches()) {
            if ("ae_class".equals(level)) {
                return AE_ENGLISH_STRICT_KEEP.contains(lower) ? 0.25 : 1.05;
            }
            if (ENGLISH_STOPWORDS.contains(lower)) {
                return 0.0;
            }
            if (word.length() <= 2) {
                return "mild".equals(level) ? 0.45 : 0.70;
            }
            return "mild".equals(level) ? 0.85 : 1.0;
        }

        if ("ae_class".equals(level)) {
            if (AE_STRICT_KEEP_WORDS.contains(word)
                    || "u".equals(pos) || "uj".equals(pos) || "ul".equals(pos)
                    || "ud".equals(pos) || "uv".equals(pos) || "uz".equals(pos)
                    || "y".equals(pos) || "e".equals(pos) || "o".equals(pos) || "c".equals(pos)) {
                return 0.0;
            }
            if (("p".equals(pos) || "d".equals(pos)) && SKELETON_WORDS.contains(word)) {
                return 0.15;
            }
            return 1.05;
        }

        if (SKELETON_WORDS.contains(word)) {
            return 0.0;
        }
        if (pos.startsWith("nr") || pos.startsWith("ns") || pos.startsWith("nt") || pos.startsWith("nz")) {
            return 1.15;
        }
        if (pos.startsWith("n")) {
            return 1.05;
        }
        if (pos.startsWith("r")) {
            return "mild".equals(level) ? 0.85 : 1.0;
        }
        if ("t".equals(pos)) {
            return "mild".equals(level) ? 0.75 : 0.95;
        }
        if (pos.startsWith("a")) {
            return "mild".equals(level) ? 0.0 : 0.78;
        }
        if (pos.startsWith("m") || pos.startsWith("q")) {
            return "mild".equals(level) ? 0.25 : 0.72;
        }
        if (pos.startsWith("v")) {
            if ("mild".equals(level)) {
                return 0.0;
            }
            return "vn".equals(pos) ? 0.85 : 0.55;
        }
        if ("i".equals(pos) || "l".equals(pos)) {
            return "mild".equals(level) ? 0.75 : 0.95;
        }
        if ("d".equals(pos) || "p".equals(pos) || "c".equals(pos)
                || "u".equals(pos) || "y".equals(pos) || "e".equals(pos) || "o".equals(pos)) {
            return 0.0;
        }
        return "mild".equals(level) ? 0.35 : 0.65;
    }
}
