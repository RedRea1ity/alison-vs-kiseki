package com.meme.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Pure-Java port of kiseki-lang (轨言轨语) transformation engine.
 */
public final class KisekiEngine {

    public static final class KisekiResult {
        public final String original;
        public final String transformed;
        public final String scene;
        public final String level;
        public final String mode;
        public final List<String> parties;
        public final List<String> elementsUsed;
        public final boolean alreadyKiseki;
        public final String error;

        public KisekiResult(
                String original,
                String transformed,
                String scene,
                String level,
                String mode,
                List<String> parties,
                List<String> elementsUsed,
                boolean alreadyKiseki,
                String error) {
            this.original = original;
            this.transformed = transformed;
            this.scene = scene;
            this.level = level;
            this.mode = mode;
            this.parties = parties;
            this.elementsUsed = elementsUsed;
            this.alreadyKiseki = alreadyKiseki;
            this.error = error;
        }
    }

    private static final class ExtractedInfo {
        final List<String> parties;
        final List<String> persons;
        final List<String> orgs;
        final List<String> places;
        final List<String> topics;

        ExtractedInfo(List<String> parties, List<String> persons, List<String> orgs, List<String> places, List<String> topics) {
            this.parties = parties;
            this.persons = persons;
            this.orgs = orgs;
            this.places = places;
            this.topics = topics;
        }
    }

    private static final class CardDeck {
        private final Random rng;
        private final Map<String, List<String>> pools = new HashMap<>();
        private final Map<String, String> lastDrawn = new HashMap<>();

        CardDeck(Random rng) {
            this.rng = rng;
        }

        String draw(String name, String[] items, String avoid) {
            if (items == null || items.length == 0) {
                return "";
            }
            List<String> pool = pools.get(name);
            if (pool == null || pool.isEmpty()) {
                pool = new ArrayList<>(Arrays.asList(items));
                Collections.shuffle(pool, rng);
                String prev = avoid != null ? avoid : lastDrawn.get(name);
                if (prev != null && pool.size() > 1 && prev.equals(pool.get(0))) {
                    Collections.swap(pool, 0, pool.size() - 1);
                }
                pools.put(name, pool);
            }
            if (avoid != null && pool.size() > 1 && avoid.equals(pool.get(0))) {
                for (int i = 1; i < pool.size(); i++) {
                    if (!avoid.equals(pool.get(i))) {
                        Collections.swap(pool, 0, i);
                        break;
                    }
                }
            }
            String picked = pool.remove(0);
            lastDrawn.put(name, picked);
            return picked;
        }
    }

    private static final String[] MASK_PERSON = {"那个人", "那位大人", "那位存在", "那家伙", "某位人物"};
    private static final String[] MASK_ORG = {"那一方", "那个组织", "台面上的那拨人", "那边"};
    private static final String[] MASK_PLACE = {"那个地方", "那片舞台", "那里", "那座城"};
    private static final String[] MASK_EVENT = {"那件事", "那起事件", "那个变数", "那桩账"};

    private static final String[] GREETING_OPENERS = {
            "好久不见——不，这么说或许有些唐突，毕竟上一次面对面，应该是在……算了，就当是初次见面吧。",
            "没想到会在这里见到你。",
            "上次见面，应该还是在风平浪静的时候吧。",
            "虽然之前有所耳闻，但实际见面……果然跟传闻不太一样呢。",
            "不管见过没见过，初次见面——看来你也走到这里了。",
            "不愧是身处风暴中心的人，终于还是撞上了啊。"
    };
    private static final String[] GREETING_OPENERS_MILD = {
            "好久不见，没想到会在这里碰到。",
            "上次见面，应该也是很久以前的事了吧。",
            "虽然早有耳闻，但亲自照面还是头一回。"
    };
    private static final String[] CATCHPHRASES_CN = {
            "原来如此……", "果然……", "果然还是……", "也就是说……", "有意思……",
            "这样啊……", "交给我吧。", "正如我所料。", "呵……", "还真是让人意外呢。"
    };
    private static final String[] CATCHPHRASES_JP = {"まさか……", "いや、", "なるほど……"};

    private static final String[] PIVOT_TOPIC_JP = {
            "关于“{topic}”那件事——不，准确说，是关于{masked}。",
            "表面上谈的是“{topic}”——不，应该说，这或许正是那个人所期望的局势。",
            "你以为关键在于“{topic}”？いや、没有那个必要把话说得这么满，重点从来都在{masked}那边。",
            "本来该顺着“{topic}”往下谈的——不，准确地说，真正被遮住的其实是{masked}。"
    };
    private static final String[] PIVOT_TOPIC_NO_JP = {
            "关于“{topic}”那件事——不，准确说，是关于{masked}。",
            "表面上谈的是“{topic}”——不，应该说，这或许正是那个人所期望的局势。",
            "你以为关键在于“{topic}”？不，没有那个必要把话说得这么满，重点从来都在{masked}那边。",
            "本来该顺着“{topic}”往下谈的——不，准确地说，真正被遮住的其实是{masked}。"
    };
    private static final String[] PIVOT_BODY = {
            "{body}——不，应该说，这或许正是那个人所期望的。",
            "按常规来看，{body}；可真要算起来，没有那个必要这么笃定。",
            "台面上是{body}——不，准确地说，真正动起来的其实是台面下的那一步。"
    };
    private static final String[] ROLL_CALL_TEMPLATES = {
            "{parties}——台面上写得出名字的，也就这些了。",
            "{parties}，台面上摆出来的，不过是这几个名字。",
            "排在台面上的，无非就是{parties}那几张面孔。",
            "{parties}……看来这几方终究还是凑到同一张桌子前了。"
    };
    private static final String[] RIDDLE_CLOSERS = {
            "看来演员们都到齐了呢。",
            "你们的意志，就由我来见证吧。",
            "一切都按计划进行。",
            "现在还不是说的时候。",
            "真相，就在台面下。",
            "看来时机还没到。",
            "这场戏，现在才刚刚拉开帷幕。",
            "台面上的平静，从来都维持不了太久。"
    };
    private static final String[] BRUSHOFF_CLOSERS = {
            "现在还不是说的时候。",
            "没有那个必要。",
            "真相，就在台面下。",
            "……原来如此。",
            "台面上确实如此，仅此而已。"
    };
    private static final String[] KISEKI_MARKERS = {
            "台面上", "台面下", "没有那个必要", "演员们都到齐了", "现在还不是说的时候",
            "真相，就在台面下", "原来如此……", "正如我所料", "你们的意志",
            "一切都按计划进行", "不，应该说", "那个人", "那件事", "那一方", "まさか……"
    };
    private static final String[] TRAILS_FACTIONS = {
            "游击士协会", "特务支援科", "托尔兹士官学院", "地下万事屋", "噬身之蛇",
            "结社", "七耀教会", "星杯骑士团", "铁血宰相", "帝国解放战线",
            "猎兵团", "黑月", "赤色星座", "西风旅团"
    };

    private static final Set<String> ORG_STOPWORDS = new HashSet<>(Arrays.asList(
            "全部", "部分", "内部", "外部", "局部", "大部", "小组", "分组", "公司",
            "社会", "机会", "可能", "不会", "一会", "会儿", "开会", "散会", "约会",
            "聚会", "体会", "误会", "学会", "理会", "学院", "医院", "法院", "团队",
            "排队", "集团", "社团", "平时", "一直", "以后", "之前", "东西", "今天",
            "明天", "昨天", "晚上", "早上", "下午", "下周", "本周", "上周"
    ));

    private static final Set<String> NON_ENTITY_WORDS = new HashSet<>(Arrays.asList(
            "大家", "自己", "人家", "别人", "这里", "那里", "哪里", "怎么", "什么",
            "为什么", "今天", "昨天", "明天", "昨晚", "今晚", "现在", "下周", "上周",
            "本周", "时候", "东西", "事情", "情况", "问题", "方案", "天气", "群里",
            "电脑", "手机", "火锅", "咖啡", "兄弟", "哥们", "姐妹", "朋友", "他们",
            "她们", "我们", "你们", "他俩", "她俩", "俩人", "回来", "出去", "出差",
            "上班", "下班", "开会", "定下来", "拍板", "干烧", "说话", "吃饭", "睡觉",
            "差点", "差点儿", "几乎", "刚才", "刚刚", "本来", "其实", "好像", "似乎",
            "果然", "突然"
    ));

    private static final Set<String> ROLE_WORDS = new HashSet<>(Arrays.asList(
            "老板", "甲方", "乙方", "群主", "主管", "经理", "总监", "策划", "运营",
            "前端", "后端", "测试", "同事", "室友", "学长", "学姐", "前辈", "领导"
    ));

    private static final String[] GREETING_HINTS = {
            "好久不见", "好久没见", "初次见面", "久违", "别来无恙", "还好吗",
            "最近怎么样", "最近如何", "过得怎样", "幸会", "认识一下", "打个招呼",
            "早上好", "晚上好", "你好", "在吗"
    };
    private static final String[] WORK_HINTS = {
            "方案", "项目", "需求", "上线", "排期", "下周", "本周", "汇报", "复盘",
            "对接", "拍板", "出差", "加班", "会议", "开会", "任务", "交付", "验收",
            "工期", "预算", "合同", "定下来", "安排", "负责", "部门"
    };
    private static final String[] CONFRONTATION_HINTS = {
            "凭什么", "到底", "干嘛", "怎么回事", "难道", "别跟我", "不可能", "不同意",
            "拒绝", "警告", "负责", "算账", "对线", "干烧", "有病", "离谱", "搞笑",
            "荒谬", "谁让你", "少废话", "说清楚", "交代", "必须", "！", "？"
    };
    private static final String[] CASUAL_HINTS = {
            "天气", "吃饭", "火锅", "奶茶", "咖啡", "晚饭", "午饭", "睡觉", "摸鱼",
            "游戏", "周末", "不错", "今天", "昨晚", "哈哈", "笑死", "离谱", "逛街", "看电影"
    };
    private static final Set<String> BRUSHOFF_EXACT = new HashSet<>(Arrays.asList(
            "嗯", "嗯嗯", "哦", "哦哦", "好", "好的", "行", "行吧", "好吧", "算了",
            "随便", "无所谓", "知道了", "收到", "了解", "没啥", "没事", "懒得管",
            "不去了", "就这样", "ok", "okay", "kk", "6", "?", "？"
    ));

    private static final Pattern URL_RE = Pattern.compile("https?://[^\\s<>\"'\\]\\)]+");
    private static final Pattern CHAT_EMOJI_TAG_RE = Pattern.compile("\\[[^\\[\\]\\r\\n]{1,8}\\]");
    private static final Pattern MENTION_RE = Pattern.compile("@[\\w\\u4e00-\\u9fff.-]+");
    private static final Pattern UNICODE_EMOJI_RE = Pattern.compile("[\\x{1F300}-\\x{1FAFF}\\u2600-\\x{27BF}]+");
    private static final Pattern LEADING_MENTION_RE = Pattern.compile("^\\s*(@[\\w\\u4e00-\\u9fff.-]+)\\s*");
    private static final Pattern ORG_PATTERN = Pattern.compile(
            "[\\u4e00-\\u9fff]{2,6}(?:部|组|司|局|会|院|科|队|团|社|厂|盟|派|工作室|中心|委员会)");
    private static final String ORG_LEAD_EXCLUDE = "让把叫找跟和与及对向从给被在由是有将使请令都也又还就才并或";
    private static final Pattern COORD_PATTERN = Pattern.compile(
            "([\\u4e00-\\u9fffA-Za-z0-9]{2,3})(?:、|和|跟|与|以及)([\\u4e00-\\u9fffA-Za-z0-9]{2,3})");
    private static final Pattern ASCII_PROPER_RE = Pattern.compile("\\b[A-Z][a-z]{2,14}\\b");
    private static final Pattern PAIR_COLLAPSE_RE = Pattern.compile(
            "(?:那个人|另一位|那一方|另一方)(?:、|和|跟|与)(?:那个人|另一位|那一方|另一方)");

    private final MiniSegmenter segmenter;

    public KisekiEngine(MiniSegmenter segmenter) {
        this.segmenter = segmenter != null ? segmenter : new MiniSegmenter();
    }

    public static boolean isAlreadyKiseki(String text) {
        if (text == null || text.trim().isEmpty()) {
            return false;
        }
        int hits = 0;
        for (String marker : KISEKI_MARKERS) {
            if (text.contains(marker)) {
                hits++;
            }
        }
        return hits >= 3;
    }

    public static String sceneShortName(String sceneId) {
        if ("greeting".equals(sceneId)) return "寒暄";
        if ("confrontation".equals(sceneId)) return "对峙";
        if ("casual".equals(sceneId)) return "闲聊";
        if ("work".equals(sceneId)) return "正事";
        if ("brushoff".equals(sceneId)) return "敷衍";
        return "自动";
    }

    private static String stripEdgePunct(String text) {
        return text == null ? "" : text.replaceAll("^[\\s。！？!?，,；;：:]+|[\\s。！？!?，,；;：:]+$", "");
    }

    private static String lstripLeadChars(String s) {
        int i = 0;
        while (i < s.length() && ORG_LEAD_EXCLUDE.indexOf(s.charAt(i)) >= 0) {
            i++;
        }
        return s.substring(i);
    }

    public String detectScene(String text) {
        String stripped = stripEdgePunct(text);
        String lowered = stripped.toLowerCase(Locale.ROOT);
        if (stripped.isEmpty()) {
            return "brushoff";
        }
        if (BRUSHOFF_EXACT.contains(lowered) || (stripped.length() <= 4
                && !containsAny(stripped, GREETING_HINTS)
                && !containsAny(stripped, WORK_HINTS)
                && !containsAny(stripped, CASUAL_HINTS))) {
            return "brushoff";
        }
        int g = 0, w = 0, c = 0, ca = 0;
        for (String kw : GREETING_HINTS) if (stripped.contains(kw)) g += 3;
        for (String kw : WORK_HINTS) if (stripped.contains(kw)) w += 2;
        for (String kw : CONFRONTATION_HINTS) if (stripped.contains(kw)) c += 2;
        for (String kw : CASUAL_HINTS) if (stripped.contains(kw)) ca += 2;
        if (text.contains("！") || (text.contains("？") && g == 0)) {
            c += 1;
        }
        if (g >= 3) {
            return "greeting";
        }
        String best = "work";
        int bestScore = w;
        if (c > bestScore) { best = "confrontation"; bestScore = c; }
        if (ca > bestScore) { best = "casual"; bestScore = ca; }
        if (g > bestScore) { best = "greeting"; bestScore = g; }
        if (bestScore == 0) {
            return stripped.length() <= 18 ? "casual" : "confrontation";
        }
        return best;
    }

    private static boolean containsAny(String text, String[] hints) {
        for (String h : hints) {
            if (text.contains(h)) return true;
        }
        return false;
    }

    private ExtractedInfo extractEntities(String text) {
        List<String> orgs = new ArrayList<>();
        List<String> persons = new ArrayList<>();
        List<String> places = new ArrayList<>();
        List<String> topics = new ArrayList<>();

        for (String faction : TRAILS_FACTIONS) {
            if (text.contains(faction)) addUnique(orgs, faction);
        }
        Matcher om = ORG_PATTERN.matcher(text);
        while (om.find()) {
            String cand = lstripLeadChars(om.group());
            if (!cand.isEmpty() && !ORG_STOPWORDS.contains(cand) && cand.length() >= 3) {
                addUnique(orgs, cand);
            }
        }

        List<MiniSegmenter.Token> posTokens = segmenter.cut(text);
        for (MiniSegmenter.Token t : posTokens) {
            String word = t.word;
            String flag = t.pos;
            if (word.length() < 2) continue;
            if (flag.startsWith("nr") && !NON_ENTITY_WORDS.contains(word)) {
                addUnique(persons, word);
            } else if (flag.startsWith("nt") && !ORG_STOPWORDS.contains(word)) {
                addUnique(orgs, word);
            } else if (flag.startsWith("ns") && !NON_ENTITY_WORDS.contains(word)) {
                addUnique(places, word);
            } else if (ROLE_WORDS.contains(word)) {
                addUnique(persons, word);
            } else if (word.length() >= 3 && !ORG_STOPWORDS.contains(word)
                    && (word.endsWith("部") || word.endsWith("组") || word.endsWith("科")
                    || word.endsWith("局") || word.endsWith("院") || word.endsWith("司") || word.endsWith("会"))) {
                addUnique(orgs, word);
            }
        }

        if (segmenter.size() == 0) {
            Matcher cm = COORD_PATTERN.matcher(text);
            while (cm.find()) {
                String left = lstripLeadChars(cm.group(1));
                String right = lstripLeadChars(cm.group(2));
                if (!NON_ENTITY_WORDS.contains(left) && !NON_ENTITY_WORDS.contains(right)
                        && left.length() >= 2 && right.length() >= 2) {
                    if (persons.contains(left) || persons.contains(right)
                            || ROLE_WORDS.contains(left) || ROLE_WORDS.contains(right)) {
                        addUnique(persons, left);
                        addUnique(persons, right);
                    }
                }
            }
        }

        Matcher am = ASCII_PROPER_RE.matcher(text);
        while (am.find()) {
            String cand = am.group();
            String up = cand.toUpperCase(Locale.ROOT);
            if (!"CPU".equals(up) && !"GPU".equals(up) && !"API".equals(up)
                    && !"URL".equals(up) && !"HTTP".equals(up) && !"HTTPS".equals(up) && !"OK".equals(up)) {
                addUnique(persons, cand);
            }
        }

        Set<String> excluded = new HashSet<>();
        excluded.addAll(orgs);
        excluded.addAll(persons);
        excluded.addAll(places);
        excluded.addAll(NON_ENTITY_WORDS);
        excluded.addAll(ORG_STOPWORDS);
        Set<String> timeWords = new HashSet<>(Arrays.asList("现在", "昨天", "今天", "明天", "昨晚", "今晚", "下周", "本周", "上周"));

        for (MiniSegmenter.Token t : posTokens) {
            String word = t.word;
            String flag = t.pos;
            if (excluded.contains(word) || word.length() < 2 || word.length() > 10 || timeWords.contains(word)) {
                continue;
            }
            if ("n".equals(flag) || "vn".equals(flag) || "nz".equals(flag) || "eng".equals(flag)) {
                if (!topics.contains(word)) {
                    topics.add(word);
                }
            }
        }
        if (topics.isEmpty() && text.contains("天气")) {
            topics.add("天气");
        }
        if (topics.size() > 4) {
            topics = new ArrayList<>(topics.subList(0, 4));
        }

        LinkedHashSet<String> merged = new LinkedHashSet<>();
        merged.addAll(orgs);
        merged.addAll(persons);
        List<String> allParties = new ArrayList<>(merged);
        allParties.sort(Comparator.comparingInt(item -> {
            int pos = text.indexOf(item);
            return pos >= 0 ? pos : 9999;
        }));
        return new ExtractedInfo(allParties, persons, orgs, places, topics);
    }

    private static void addUnique(List<String> bucket, String item) {
        String cleaned = item.trim();
        if (!cleaned.isEmpty() && !bucket.contains(cleaned) && !NON_ENTITY_WORDS.contains(cleaned)) {
            bucket.add(cleaned);
        }
    }

    public KisekiResult transform(
            String text,
            String level,
            String scene,
            boolean enableRollCall,
            boolean allowJapanese,
            boolean preserveChatTokens,
            Long seed) {
        String activeLevel = ("mild".equals(level) || "standard".equals(level) || "abyss".equals(level))
                ? level : "standard";
        if (text == null || text.trim().isEmpty()) {
            return new KisekiResult(
                    text == null ? "" : text,
                    text == null ? "" : text,
                    "auto".equals(scene) ? "casual" : scene,
                    activeLevel,
                    "local",
                    new ArrayList<>(),
                    new ArrayList<>(),
                    false,
                    null);
        }

        boolean already = isAlreadyKiseki(text);
        List<String> leadingMentions = new ArrayList<>();
        List<String> trailingTokens = new ArrayList<>();
        String cleaned = extractChatTokens(text, preserveChatTokens, leadingMentions, trailingTokens);

        String targetForScene = cleaned.isEmpty() ? text : cleaned;
        String resolvedScene;
        if ("greeting".equals(scene) || "confrontation".equals(scene)
                || "casual".equals(scene) || "work".equals(scene) || "brushoff".equals(scene)) {
            resolvedScene = scene;
        } else {
            resolvedScene = detectScene(targetForScene);
        }

        Random rng = seed == null ? new Random() : new Random(seed);
        CardDeck deck = new CardDeck(rng);
        Map<String, String> state = new HashMap<>();

        List<String> paragraphs = new ArrayList<>();
        for (String part : targetForScene.split("\\r?\\n+")) {
            String trimmed = part.trim();
            if (!trimmed.isEmpty()) {
                paragraphs.add(trimmed);
            }
        }
        if (paragraphs.isEmpty()) {
            paragraphs.add(text.trim());
        }

        List<String> outParas = new ArrayList<>();
        List<String> allParties = new ArrayList<>();
        List<String> allElements = new ArrayList<>();

        for (int i = 0; i < paragraphs.size(); i++) {
            List<String> pParties = new ArrayList<>();
            List<String> pElements = new ArrayList<>();
            String transformedPara = transformParagraph(
                    paragraphs.get(i),
                    resolvedScene,
                    activeLevel,
                    enableRollCall,
                    allowJapanese,
                    deck,
                    rng,
                    i,
                    paragraphs.size(),
                    state,
                    pParties,
                    pElements);
            outParas.add(transformedPara);
            for (String p : pParties) if (!allParties.contains(p)) allParties.add(p);
            for (String e : pElements) if (!allElements.contains(e)) allElements.add(e);
        }

        StringBuilder result = new StringBuilder(String.join("\n\n", outParas));
        if (!leadingMentions.isEmpty()) {
            result.insert(0, String.join(" ", leadingMentions) + " ");
        }
        if (!trailingTokens.isEmpty()) {
            result.append(" ").append(String.join(" ", trailingTokens));
        }

        return new KisekiResult(
                text,
                result.toString(),
                resolvedScene,
                activeLevel,
                "local",
                allParties,
                allElements,
                already,
                null);
    }

    private String extractChatTokens(
            String text,
            boolean preserve,
            List<String> leadingMentions,
            List<String> trailingTokens) {
        if (!preserve) {
            return text;
        }
        String working = text;
        while (true) {
            Matcher m = LEADING_MENTION_RE.matcher(working);
            if (!m.find()) break;
            leadingMentions.add(m.group(1));
            working = working.substring(m.end());
        }
        Pattern[] patterns = {URL_RE, CHAT_EMOJI_TAG_RE, MENTION_RE, UNICODE_EMOJI_RE};
        for (Pattern pat : patterns) {
            Matcher m = pat.matcher(working);
            while (m.find()) {
                String tok = m.group();
                if (!trailingTokens.contains(tok)) {
                    trailingTokens.add(tok);
                }
            }
            working = pat.matcher(working).replaceAll(" ");
        }
        return working.replaceAll("[ \\t]{2,}", " ").trim();
    }

    private Map<String, String> buildMaskMap(ExtractedInfo info, CardDeck deck, boolean maskTopics) {
        Map<String, String> map = new LinkedHashMap<>();
        for (int i = 0; i < info.persons.size(); i++) {
            String p = info.persons.get(i);
            if (i == 0) map.put(p, "那个人");
            else if (i == 1) map.put(p, "另一位");
            else map.put(p, deck.draw("mask_person", MASK_PERSON, null));
        }
        for (int i = 0; i < info.orgs.size(); i++) {
            String o = info.orgs.get(i);
            if (i == 0) map.put(o, "那一方");
            else if (i == 1) map.put(o, "另一方");
            else map.put(o, deck.draw("mask_org", MASK_ORG, null));
        }
        for (String pl : info.places) {
            map.put(pl, deck.draw("mask_place", MASK_PLACE, null));
        }
        if (maskTopics) {
            for (String top : info.topics) {
                if (!map.containsKey(top)) {
                    map.put(top, deck.draw("mask_event", MASK_EVENT, null));
                }
            }
        }
        return map;
    }

    private String applyMask(String text, Map<String, String> maskMap) {
        if (maskMap.isEmpty()) {
            return text;
        }
        List<String> keys = new ArrayList<>(maskMap.keySet());
        keys.sort((a, b) -> Integer.compare(b.length(), a.length()));
        String masked = text;
        for (String k : keys) {
            if (masked.contains(k)) {
                masked = masked.replace(k, maskMap.get(k));
            }
        }
        masked = PAIR_COLLAPSE_RE.matcher(masked).replaceAll("那几方");
        masked = masked.replace("他俩", "那两个人").replace("她俩", "那两个人");
        return masked;
    }

    private String pickCatchphrase(CardDeck deck, boolean allowJp, Random rng, String avoid) {
        if (allowJp && rng.nextDouble() < 0.22) {
            return deck.draw("catch_jp", CATCHPHRASES_JP, avoid);
        }
        return deck.draw("catch_cn", CATCHPHRASES_CN, avoid);
    }

    private String formatRollCall(List<String> parties, CardDeck deck) {
        int end = Math.min(4, parties.size());
        String joined = String.join("、", parties.subList(0, end));
        String tpl = deck.draw("roll_call", ROLL_CALL_TEMPLATES, null);
        return tpl.replace("{parties}", joined);
    }

    private String transformParagraph(
            String para,
            String scene,
            String level,
            boolean enableRollCall,
            boolean allowJp,
            CardDeck deck,
            Random rng,
            int paraIndex,
            int totalParas,
            Map<String, String> state,
            List<String> outParties,
            List<String> outElements) {
        ExtractedInfo info = extractEntities(para);
        outParties.addAll(info.parties);

        boolean maskTopics = "abyss".equals(level) || ("standard".equals(level) && !"casual".equals(scene));
        Map<String, String> maskMap = buildMaskMap(info, deck, maskTopics);
        String maskedBodyClean = stripEdgePunct(applyMask(para, maskMap));
        String mainTopic = info.topics.isEmpty() ? "" : info.topics.get(0);
        String maskedRef = !info.parties.isEmpty()
                ? maskMap.get(info.parties.get(0))
                : deck.draw("mask_event", MASK_EVENT, null);

        boolean isFirst = paraIndex == 0;
        boolean isLast = paraIndex == totalParas - 1;
        boolean isMiddle = !isFirst && !isLast;
        List<String> lines = new ArrayList<>();

        if (isMiddle) {
            outElements.add("遮蔽");
            if (enableRollCall && info.parties.size() >= 2 && !"1".equals(state.get("rolled"))) {
                lines.add(formatRollCall(info.parties, deck));
                outElements.add("报菜名");
                state.put("rolled", "1");
            } else if (rng.nextDouble() < 0.45) {
                String cp = pickCatchphrase(deck, allowJp, rng, state.get("last_cp"));
                state.put("last_cp", cp);
                lines.add(cp + maskedBodyClean + "。");
                outElements.add("定番台词");
            } else {
                lines.add(maskedBodyClean + "。");
            }
            return String.join("\n", lines);
        }

        if ("mild".equals(level)) {
            outElements.add("遮蔽");
            if ("greeting".equals(scene)) {
                lines.add(deck.draw("greeting_mild", GREETING_OPENERS_MILD, null));
                outElements.add("定番寒暄");
                lines.add("台面上看着还好，只是" + maskedBodyClean + "。");
            } else if ("brushoff".equals(scene)) {
                String closer = deck.draw("brushoff", BRUSHOFF_CLOSERS, state.get("last_closer"));
                state.put("last_closer", closer);
                lines.add(maskedBodyClean + "……" + closer);
                outElements.add("谜语收尾");
                return String.join("\n", lines);
            } else {
                String cp = pickCatchphrase(deck, allowJp, rng, state.get("last_cp"));
                state.put("last_cp", cp);
                outElements.add("定番台词");
                if (!mainTopic.isEmpty()) {
                    lines.add(cp + "关于“" + mainTopic + "”，" + maskedBodyClean + "。");
                } else {
                    lines.add(cp + maskedBodyClean + "。");
                }
            }
            if (enableRollCall && info.parties.size() >= 2 && isFirst) {
                lines.add(formatRollCall(info.parties, deck));
                outElements.add("报菜名");
            }
            if (isLast) {
                String closer = deck.draw("closer", RIDDLE_CLOSERS, state.get("last_closer"));
                state.put("last_closer", closer);
                lines.add(closer);
                outElements.add("谜语收尾");
            }
            return String.join("\n", lines);
        }

        if ("brushoff".equals(scene)) {
            outElements.add("遮蔽");
            String closer = deck.draw("brushoff", BRUSHOFF_CLOSERS, state.get("last_closer"));
            state.put("last_closer", closer);
            lines.add(!mainTopic.isEmpty() ? mainTopic + "？……" + closer : "台面上不过如此——" + closer);
            outElements.add("谜语收尾");
            return String.join("\n", lines);
        }

        if ("greeting".equals(scene)) {
            lines.add(deck.draw("greeting", GREETING_OPENERS, null));
            outElements.add("定番寒暄");
            String cp = pickCatchphrase(deck, allowJp, rng, state.get("last_cp"));
            state.put("last_cp", cp);
            outElements.add("定番台词");
            if (enableRollCall && info.parties.size() >= 2) {
                lines.add(formatRollCall(info.parties, deck));
                outElements.add("报菜名");
            }
            outElements.add("遮蔽");
            lines.add(cp + "台面上，我们都还算体面；至于台面下" + maskedRef + "究竟在盘算什么，还是不打听为妙。");
            if (isLast) {
                String closer = deck.draw("closer", RIDDLE_CLOSERS, state.get("last_closer"));
                state.put("last_closer", closer);
                lines.add(closer);
                outElements.add("谜语收尾");
            }
            return String.join("\n", lines);
        }

        if ("work".equals(scene)) {
            outElements.add("遮蔽");
            String[] topicPool = allowJp ? PIVOT_TOPIC_JP : PIVOT_TOPIC_NO_JP;
            if (!mainTopic.isEmpty() && !"topic".equals(state.get("last_pivot"))) {
                String tpl = deck.draw("pivot_topic", topicPool, null);
                lines.add(tpl.replace("{topic}", mainTopic).replace("{masked}", maskedRef));
                state.put("last_pivot", "topic");
            } else {
                String tpl = deck.draw("pivot_body", PIVOT_BODY, null);
                lines.add(tpl.replace("{body}", maskedBodyClean));
                state.put("last_pivot", "body");
            }
            outElements.add("车轱辘否定");
            if (enableRollCall && info.parties.size() >= 2) {
                lines.add(formatRollCall(info.parties, deck));
                outElements.add("报菜名");
            }
            String cp = pickCatchphrase(deck, allowJp, rng, state.get("last_cp"));
            state.put("last_cp", cp);
            outElements.add("定番台词");
            if ("abyss".equals(level)) {
                lines.add(cp + "台面上写着“" + maskedBodyClean + "”，真正在台面下推动的，恐怕早就不是那点小事了。");
            } else {
                lines.add(cp + "至于真正拍板的，想必早就在台面下谈过一轮了。");
            }
            if (isLast) {
                String closer = deck.draw("closer", RIDDLE_CLOSERS, state.get("last_closer"));
                state.put("last_closer", closer);
                lines.add(closer);
                outElements.add("谜语收尾");
            }
            return String.join("\n", lines);
        }

        if ("confrontation".equals(scene)) {
            outElements.add("遮蔽");
            String cp = pickCatchphrase(deck, allowJp, rng, state.get("last_cp"));
            state.put("last_cp", cp);
            outElements.add("定番台词");
            if (enableRollCall && info.parties.size() >= 2) {
                lines.add(formatRollCall(info.parties, deck));
                outElements.add("报菜名");
            }
            String[] topicPool = allowJp ? PIVOT_TOPIC_JP : PIVOT_TOPIC_NO_JP;
            if (!mainTopic.isEmpty() && !"topic".equals(state.get("last_pivot"))) {
                String tpl = deck.draw("pivot_topic", topicPool, null);
                lines.add(cp + tpl.replace("{topic}", mainTopic).replace("{masked}", maskedRef));
                state.put("last_pivot", "topic");
            } else {
                String tpl = deck.draw("pivot_body", PIVOT_BODY, null);
                lines.add(cp + tpl.replace("{body}", maskedBodyClean));
                state.put("last_pivot", "body");
            }
            outElements.add("车轱辘否定");
            if ("abyss".equals(level)) {
                lines.add("台面上的风声越紧，台面下" + maskedRef + "的动作就越藏不住。");
            } else {
                lines.add("台面上看着是“" + maskedBodyClean + "”，真正在台面下较劲的，恐怕另有一番光景。");
            }
            if (isLast) {
                String closer = deck.draw("closer", RIDDLE_CLOSERS, state.get("last_closer"));
                state.put("last_closer", closer);
                lines.add(closer);
                outElements.add("谜语收尾");
            }
            return String.join("\n", lines);
        }

        // casual
        outElements.add("遮蔽");
        String cp = pickCatchphrase(deck, allowJp, rng, state.get("last_cp"));
        state.put("last_cp", cp);
        outElements.add("定番台词");
        lines.add(!mainTopic.isEmpty() ? mainTopic + "？……" + cp : cp);
        if (enableRollCall && info.parties.size() >= 2) {
            lines.add(formatRollCall(info.parties, deck));
            outElements.add("报菜名");
        }
        if ("abyss".equals(level)) {
            lines.add("台面上摆着“" + maskedBodyClean + "”这几个字，真正在动的，是台面下那阵谁也没提起的风。");
        } else {
            lines.add("台面上看似是" + maskedBodyClean + "；真正在动的，是台面下那阵谁也没提起的风。");
        }
        if (isLast) {
            String closer = deck.draw("closer", RIDDLE_CLOSERS, state.get("last_closer"));
            state.put("last_closer", closer);
            lines.add(closer);
            outElements.add("谜语收尾");
        }
        return String.join("\n", lines);
    }
}
