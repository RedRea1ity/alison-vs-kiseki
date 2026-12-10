"""Core kiseki-lang (轨言轨语) semantic transformation engine."""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from typing import Sequence

from .presets import (
    BRUSHOFF_CLOSERS,
    CATCHPHRASES_CN,
    CATCHPHRASES_JP,
    GREETING_OPENERS,
    GREETING_OPENERS_MILD,
    KISEKI_MARKERS,
    LEVELS,
    MASK_EVENT,
    MASK_ORG,
    MASK_PERSON,
    MASK_PLACE,
    PIVOT_BODY_TEMPLATES,
    PIVOT_TOPIC_TEMPLATES,
    PIVOT_TOPIC_TEMPLATES_NO_JP,
    RIDDLE_CLOSERS,
    ROLL_CALL_TEMPLATES,
    SCENES,
    TRAILS_FACTION_TERMS,
)

_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")
_CHAT_EMOJI_TAG_RE = re.compile(r"\[[^\[\]\r\n]{1,8}\]")
_MENTION_RE = re.compile(r"@[\w\u4e00-\u9fff.-]+")
_UNICODE_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+")

_ORG_SUFFIXES = r"(?:部|组|司|局|会|院|科|队|团|社|厂|盟|派|工作室|中心|委员会)"
_ORG_PATTERN = re.compile(rf"[\u4e00-\u9fff]{{2,6}}{_ORG_SUFFIXES}")
_ORG_LEAD_EXCLUDE = "让把叫找跟和与及对向从给被在由是有将使请令都也又还就才并或"
_COORD_PATTERN = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9]{2,3})(?:、|和|跟|与|以及)([\u4e00-\u9fffA-Za-z0-9]{2,3})"
)
_ASCII_PROPER_RE = re.compile(r"\b[A-Z][a-z]{2,14}\b")

_ORG_STOPWORDS: frozenset[str] = frozenset(
    {
        "全部",
        "部分",
        "内部",
        "外部",
        "局部",
        "大部",
        "小组",
        "分组",
        "公司",
        "社会",
        "机会",
        "可能",
        "不会",
        "一会",
        "会儿",
        "开会",
        "散会",
        "约会",
        "聚会",
        "体会",
        "误会",
        "学会",
        "理会",
        "学院",
        "医院",
        "法院",
        "团队",
        "排队",
        "集团",
        "社团",
        "平时",
        "一直",
        "以后",
        "之前",
        "东西",
        "今天",
        "明天",
        "昨天",
        "晚上",
        "早上",
        "下午",
        "下周",
        "本周",
        "上周",
    }
)

_NON_ENTITY_WORDS: frozenset[str] = frozenset(
    {
        "大家",
        "自己",
        "人家",
        "别人",
        "这里",
        "那里",
        "哪里",
        "怎么",
        "什么",
        "为什么",
        "今天",
        "昨天",
        "明天",
        "昨晚",
        "今晚",
        "现在",
        "下周",
        "上周",
        "本周",
        "时候",
        "东西",
        "事情",
        "情况",
        "问题",
        "方案",
        "天气",
        "群里",
        "电脑",
        "手机",
        "火锅",
        "咖啡",
        "兄弟",
        "哥们",
        "姐妹",
        "朋友",
        "他们",
        "她们",
        "我们",
        "你们",
        "他俩",
        "她俩",
        "俩人",
        "回来",
        "出去",
        "出差",
        "上班",
        "下班",
        "开会",
        "定下来",
        "拍板",
        "干烧",
        "说话",
        "吃饭",
        "睡觉",
        "差点",
        "差点儿",
        "几乎",
        "刚才",
        "刚刚",
        "本来",
        "其实",
        "好像",
        "似乎",
        "果然",
        "突然",
    }
)

_ROLE_WORDS: tuple[str, ...] = (
    "老板",
    "甲方",
    "乙方",
    "群主",
    "主管",
    "经理",
    "总监",
    "策划",
    "运营",
    "前端",
    "后端",
    "测试",
    "同事",
    "室友",
    "学长",
    "学姐",
    "前辈",
    "领导",
)

_COMMON_ORG_WORDS: tuple[str, ...] = (
    "产品部",
    "工程部",
    "研发部",
    "技术部",
    "测试部",
    "运营部",
    "设计部",
    "市场部",
    "财务部",
    "人事部",
    "法务部",
    "项目组",
)

_COMMON_PERSON_WORDS: tuple[str, ...] = (
    "张三",
    "李四",
    "王五",
    "赵六",
    "老王",
    "老张",
    "老李",
)

_GREETING_HINTS: tuple[str, ...] = (
    "好久不见",
    "好久没见",
    "初次见面",
    "久违",
    "别来无恙",
    "还好吗",
    "最近怎么样",
    "最近如何",
    "过得怎样",
    "幸会",
    "认识一下",
    "打个招呼",
    "早上好",
    "晚上好",
    "你好",
    "在吗",
)

_WORK_HINTS: tuple[str, ...] = (
    "方案",
    "项目",
    "需求",
    "上线",
    "排期",
    "下周",
    "本周",
    "汇报",
    "复盘",
    "对接",
    "拍板",
    "出差",
    "加班",
    "会议",
    "开会",
    "任务",
    "交付",
    "验收",
    "工期",
    "预算",
    "合同",
    "定下来",
    "安排",
    "负责",
    "部门",
)

_CONFRONTATION_HINTS: tuple[str, ...] = (
    "凭什么",
    "到底",
    "干嘛",
    "怎么回事",
    "难道",
    "别跟我",
    "不可能",
    "不同意",
    "拒绝",
    "警告",
    "负责",
    "算账",
    "对线",
    "干烧",
    "有病",
    "离谱",
    "搞笑",
    "荒谬",
    "谁让你",
    "少废话",
    "说清楚",
    "交代",
    "必须",
    "！",
    "？",
)

_CASUAL_HINTS: tuple[str, ...] = (
    "天气",
    "吃饭",
    "火锅",
    "奶茶",
    "咖啡",
    "晚饭",
    "午饭",
    "睡觉",
    "摸鱼",
    "游戏",
    "周末",
    "不错",
    "今天",
    "昨晚",
    "哈哈",
    "笑死",
    "离谱",
    "逛街",
    "看电影",
)

_BRUSHOFF_EXACT: frozenset[str] = frozenset(
    {
        "嗯",
        "嗯嗯",
        "哦",
        "哦哦",
        "好",
        "好的",
        "行",
        "行吧",
        "好吧",
        "算了",
        "随便",
        "无所谓",
        "知道了",
        "收到",
        "了解",
        "没啥",
        "没事",
        "懒得管",
        "不去了",
        "就这样",
        "ok",
        "okay",
        "kk",
        "6",
        "?",
        "？",
    }
)


@dataclass
class KisekiResult:
    """Result returned by KisekiEngine.transform()."""

    original: str
    transformed: str
    scene: str
    level: str
    mode: str = "local"
    parties: list[str] = field(default_factory=list)
    masked_terms: list[str] = field(default_factory=list)
    elements_used: list[str] = field(default_factory=list)
    already_kiseki: bool = False
    error: str | None = None


@dataclass
class _ExtractedInfo:
    parties: list[str]
    persons: list[str]
    orgs: list[str]
    places: list[str]
    topics: list[str]


class _CardDeck:
    """Shuffled non-repeating deck so catchphrases/pivots/closers rotate cleanly."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng
        self._pools: dict[str, list[str]] = {}
        self._last_drawn: dict[str, str] = {}

    def draw(self, name: str, items: Sequence[str], *, avoid: str | None = None) -> str:
        if not items:
            return ""
        pool = self._pools.get(name)
        if not pool:
            pool = list(items)
            self._rng.shuffle(pool)
            # Avoid immediate repeat across refill boundary if possible
            prev = avoid or self._last_drawn.get(name)
            if prev and len(pool) > 1 and pool[0] == prev:
                pool[0], pool[-1] = pool[-1], pool[0]
            self._pools[name] = pool

        if avoid and len(pool) > 1 and pool[0] == avoid:
            for i in range(1, len(pool)):
                if pool[i] != avoid:
                    pool[0], pool[i] = pool[i], pool[0]
                    break

        picked = pool.pop(0)
        self._last_drawn[name] = picked
        return picked


def _try_import_jieba_posseg():
    """Import jieba.posseg quietly, returning None if unavailable."""
    try:
        import jieba  # type: ignore
        import jieba.posseg as pseg  # type: ignore

        jieba.setLogLevel(logging.WARNING)
        return jieba, pseg
    except Exception:
        return None


def is_already_kiseki(text: str) -> bool:
    """Return True if text already carries at least 3 distinct Kiseki markers."""
    if not text or not text.strip():
        return False
    hits = sum(1 for marker in KISEKI_MARKERS if marker in text)
    return hits >= 3


def _strip_edge_punct(text: str) -> str:
    return text.strip(" \t\r\n。！？!?，,；;：:")


class KisekiEngine:
    """Local rule + NLP engine implementing Vincent-the-gamer's kiseki-lang skill."""

    def __init__(self, use_jieba: bool = True) -> None:
        self._use_jieba = use_jieba
        self._jieba_pair = _try_import_jieba_posseg() if use_jieba else None
        self._warmed_up = False

    @property
    def backend_name(self) -> str:
        """Active segmentation backend ('jieba' or 'fallback')."""
        return "jieba" if self._jieba_pair is not None else "fallback"

    def warmup(self) -> str:
        """Preload jieba dictionary and register common org/Trails terms."""
        if self._jieba_pair is not None and not self._warmed_up:
            jieba_mod, pseg_mod = self._jieba_pair
            try:
                jieba_mod.initialize()
                for term in (*_COMMON_ORG_WORDS, *TRAILS_FACTION_TERMS):
                    jieba_mod.add_word(term, freq=20000, tag="nt")
                for person in _COMMON_PERSON_WORDS:
                    jieba_mod.add_word(person, freq=20000, tag="nr")
                jieba_mod.add_word("下周", freq=20000, tag="t")
                jieba_mod.suggest_freq(("今天", "天气"), True)
                list(pseg_mod.cut("台面下的那个人"))
                self._warmed_up = True
            except Exception:
                self._jieba_pair = None
        return self.backend_name

    def _ensure_warmup(self) -> None:
        if self._jieba_pair is not None and not self._warmed_up:
            self.warmup()

    def _cut_pos(self, text: str) -> list[tuple[str, str]]:
        self._ensure_warmup()
        if self._jieba_pair is not None:
            _, pseg_mod = self._jieba_pair
            try:
                return [(w.word, w.flag) for w in pseg_mod.cut(text) if w.word]
            except Exception:
                self._jieba_pair = None
        # Fallback heuristic segmentation
        tokens: list[tuple[str, str]] = []
        for chunk in re.findall(r"[\u4e00-\u9fff]+|[A-Za-z0-9]+|.", text):
            if re.fullmatch(r"[A-Za-z]+", chunk):
                tokens.append((chunk, "eng"))
            elif re.fullmatch(r"[\u4e00-\u9fff]+", chunk):
                tokens.append((chunk, "n"))
            else:
                tokens.append((chunk, "x"))
        return tokens

    def _extract_chat_tokens(
        self, text: str, preserve_chat_tokens: bool
    ) -> tuple[str, list[str], list[str]]:
        """Separate @mentions, [emoji], Unicode emojis, and URLs cleanly."""
        if not preserve_chat_tokens:
            return text, [], []

        leading_mentions: list[str] = []
        trailing_tokens: list[str] = []

        working = text
        # Preserve leading @mentions separately so replies keep their ping
        while True:
            m = re.match(r"^\s*(@[\w\u4e00-\u9fff.-]+)\s*", working)
            if not m:
                break
            leading_mentions.append(m.group(1))
            working = working[m.end() :]

        for pattern in (_URL_RE, _CHAT_EMOJI_TAG_RE, _MENTION_RE, _UNICODE_EMOJI_RE):
            for match in pattern.finditer(working):
                tok = match.group(0)
                if tok not in trailing_tokens:
                    trailing_tokens.append(tok)
            working = pattern.sub(" ", working)

        working = re.sub(r"[ \t]{2,}", " ", working).strip()
        return working, leading_mentions, trailing_tokens

    def detect_scene(self, text: str) -> str:
        """Classify cleaned text into one of the 5 SKILL.md scene recipes."""
        stripped = _strip_edge_punct(text)
        lowered = stripped.lower()

        if not stripped:
            return "brushoff"
        if lowered in _BRUSHOFF_EXACT or (
            len(stripped) <= 4
            and not any(h in stripped for h in _GREETING_HINTS)
            and not any(h in stripped for h in _WORK_HINTS)
            and not any(h in stripped for h in _CASUAL_HINTS)
        ):
            return "brushoff"

        scores: dict[str, int] = {
            "greeting": 0,
            "work": 0,
            "confrontation": 0,
            "casual": 0,
            "brushoff": 0,
        }

        for kw in _GREETING_HINTS:
            if kw in stripped:
                scores["greeting"] += 3
        for kw in _WORK_HINTS:
            if kw in stripped:
                scores["work"] += 2
        for kw in _CONFRONTATION_HINTS:
            if kw in stripped:
                scores["confrontation"] += 2
        for kw in _CASUAL_HINTS:
            if kw in stripped:
                scores["casual"] += 2

        if "！" in text or ("？" in text and scores["greeting"] == 0):
            scores["confrontation"] += 1

        # Prefer greeting if clear greeting phrases are present
        if scores["greeting"] >= 3:
            return "greeting"
        best_scene = max(
            ("work", "confrontation", "casual", "greeting", "brushoff"),
            key=lambda s: scores[s],
        )
        if scores[best_scene] == 0:
            return "casual" if len(stripped) <= 18 else "confrontation"
        return best_scene

    def extract_entities(self, text: str) -> _ExtractedInfo:
        """Extract parties (for 报菜名 & masking), places, and key topics."""
        orgs: list[str] = []
        persons: list[str] = []
        places: list[str] = []
        topics: list[str] = []

        def add_unique(bucket: list[str], item: str) -> None:
            cleaned = item.strip()
            if cleaned and cleaned not in bucket and cleaned not in _NON_ENTITY_WORDS:
                bucket.append(cleaned)

        # 1. Explicit org / department regex & Trails factions if present in input
        for faction in TRAILS_FACTION_TERMS:
            if faction in text:
                add_unique(orgs, faction)

        for m in _ORG_PATTERN.finditer(text):
            cand = m.group(0).lstrip(_ORG_LEAD_EXCLUDE)
            if cand and cand not in _ORG_STOPWORDS and len(cand) >= 3:
                add_unique(orgs, cand)

        # 2. Jieba POS tagging for nr (person), nt (org), ns (place), n/vn (topics)
        pos_tokens = self._cut_pos(text)
        for word, flag in pos_tokens:
            if len(word) < 2:
                continue
            if flag.startswith("nr") and word not in _NON_ENTITY_WORDS:
                add_unique(persons, word)
            elif flag.startswith("nt") and word not in _ORG_STOPWORDS:
                add_unique(orgs, word)
            elif flag.startswith("ns") and word not in _NON_ENTITY_WORDS:
                add_unique(places, word)
            elif word in _ROLE_WORDS:
                add_unique(persons, word)
            elif word.endswith(("部", "组", "科", "局", "院", "司", "会")) and len(word) >= 3 and word not in _ORG_STOPWORDS:
                add_unique(orgs, word)

        # 3. Coordinated pairs (fallback heuristic when jieba is unavailable)
        if self._jieba_pair is None:
            for m in _COORD_PATTERN.finditer(text):
                left = m.group(1).lstrip(_ORG_LEAD_EXCLUDE)
                right = m.group(2).lstrip(_ORG_LEAD_EXCLUDE)
                if (
                    left not in _NON_ENTITY_WORDS
                    and right not in _NON_ENTITY_WORDS
                    and len(left) >= 2
                    and len(right) >= 2
                ):
                    if left in persons or right in persons or left in _ROLE_WORDS or right in _ROLE_WORDS:
                        add_unique(persons, left)
                        add_unique(persons, right)

        # 4. English proper nouns (e.g., Alice, Bob)
        for m in _ASCII_PROPER_RE.finditer(text):
            cand = m.group(0)
            if cand.upper() not in ("CPU", "GPU", "API", "URL", "HTTP", "HTTPS", "OK"):
                add_unique(persons, cand)

        # 5. Topics (key non-entity nouns / English acronyms like CPU)
        excluded = set(orgs) | set(persons) | set(places) | _NON_ENTITY_WORDS | _ORG_STOPWORDS
        # Keep meaningful topics like 方案, 天气, CPU, 火锅, etc.
        topic_candidates: list[str] = []
        for word, flag in pos_tokens:
            if word in excluded or len(word) < 2 or len(word) > 10:
                continue
            if flag in ("n", "vn", "nz", "eng"):
                if word not in topic_candidates and word not in (
                    "现在",
                    "昨天",
                    "今天",
                    "明天",
                    "昨晚",
                    "今晚",
                    "下周",
                    "本周",
                    "上周",
                ):
                    topic_candidates.append(word)
        if not topic_candidates and "天气" in text:
            topic_candidates.append("天气")
        topics.extend(topic_candidates[:4])

        # Combined distinct parties for 报菜名 (preserve order of appearance in text)
        all_parties = list(dict.fromkeys([*orgs, *persons]))
        all_parties.sort(key=lambda item: text.find(item) if item in text else 9999)

        return _ExtractedInfo(
            parties=all_parties,
            persons=persons,
            orgs=orgs,
            places=places,
            topics=topics,
        )

    def _build_mask_map(
        self,
        info: _ExtractedInfo,
        deck: _CardDeck,
        *,
        level: str,
        mask_topics: bool,
    ) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for idx, person in enumerate(info.persons):
            if idx == 0:
                mapping[person] = "那个人"
            elif idx == 1:
                mapping[person] = "另一位"
            else:
                mapping[person] = deck.draw("mask_person", MASK_PERSON)

        for idx, org in enumerate(info.orgs):
            if idx == 0:
                mapping[org] = "那一方"
            elif idx == 1:
                mapping[org] = "另一方"
            else:
                mapping[org] = deck.draw("mask_org", MASK_ORG)

        for place in info.places:
            mapping[place] = deck.draw("mask_place", MASK_PLACE)

        if mask_topics:
            for topic in info.topics:
                if topic not in mapping:
                    mapping[topic] = deck.draw("mask_event", MASK_EVENT)

        # In mild mode, keep the first topic visible; mask only people/orgs/places
        if level == "mild" and not mask_topics:
            pass
        return mapping

    def _apply_mask(self, text: str, mask_map: dict[str, str]) -> tuple[str, list[str]]:
        if not mask_map:
            return text, []
        masked = text
        used: list[str] = []
        # Replace longest keys first to avoid partial overlap
        for src in sorted(mask_map.keys(), key=len, reverse=True):
            if src in masked:
                masked = masked.replace(src, mask_map[src])
                if src not in used:
                    used.append(src)
        # Clean awkward duplicates from paired replacements like "那个人和另一位都..." -> keep readable
        masked = re.sub(r"(?:那个人|另一位|那一方|另一方)(?:、|和|跟|与)(?:那个人|另一位|那一方|另一方)", "那几方", masked)
        masked = re.sub(r"他俩|她俩", "那两个人", masked)
        return masked, used

    def _pick_catchphrase(
        self,
        deck: _CardDeck,
        *,
        allow_japanese: bool,
        rng: random.Random,
        avoid: str | None = None,
    ) -> str:
        if allow_japanese and rng.random() < 0.22:
            return deck.draw("catch_jp", CATCHPHRASES_JP, avoid=avoid)
        return deck.draw("catch_cn", CATCHPHRASES_CN, avoid=avoid)

    def _format_roll_call(
        self,
        parties: list[str],
        deck: _CardDeck,
        *,
        rng: random.Random,
        max_parties: int = 4,
    ) -> str:
        shown = parties[:max_parties]
        # SKILL.md Example 5: if 3 parties and the 3rd acts separately, listing the first 2-3 is super natural
        joined = "、".join(shown)
        tpl = deck.draw("roll_call", ROLL_CALL_TEMPLATES)
        return tpl.format(parties=joined)

    def _transform_paragraph(
        self,
        para: str,
        *,
        scene: str,
        level: str,
        enable_roll_call: bool,
        allow_japanese: bool,
        deck: _CardDeck,
        rng: random.Random,
        para_index: int,
        total_paras: int,
        state: dict[str, str],
    ) -> tuple[str, list[str], list[str], list[str]]:
        """Transform one logical paragraph while keeping multi-paragraph rotation."""
        info = self.extract_entities(para)
        elements: list[str] = []

        # Decide whether to mask topics directly in the narrative clause
        mask_topics = level == "abyss" or (level == "standard" and scene != "casual")
        mask_map = self._build_mask_map(info, deck, level=level, mask_topics=mask_topics)
        masked_body, masked_terms = self._apply_mask(para, mask_map)
        masked_body_clean = _strip_edge_punct(masked_body)

        main_topic = info.topics[0] if info.topics else ""
        masked_ref = (
            mask_map.get(info.parties[0])
            if info.parties
            else deck.draw("mask_event", MASK_EVENT)
        )

        is_first = para_index == 0
        is_last = para_index == total_paras - 1
        is_middle = not is_first and not is_last

        lines: list[str] = []

        # Middle paragraphs stay restrained ("留白") to avoid formulaic repetition
        if is_middle:
            elements.append("遮蔽")
            if info.parties and len(info.parties) >= 2 and enable_roll_call and not state.get("rolled"):
                lines.append(self._format_roll_call(info.parties, deck, rng=rng))
                elements.append("报菜名")
                state["rolled"] = "1"
            elif rng.random() < 0.45:
                cp = self._pick_catchphrase(
                    deck,
                    allow_japanese=allow_japanese,
                    rng=rng,
                    avoid=state.get("last_cp"),
                )
                state["last_cp"] = cp
                lines.append(f"{cp}{masked_body_clean}。")
                elements.append("定番台词")
            else:
                lines.append(f"{masked_body_clean}。")
            return "\n".join(lines), info.parties, masked_terms, elements

        # Mild mode: lighter touch, keep sentence readable and punchy
        if level == "mild":
            elements.append("遮蔽")
            if scene == "greeting":
                opener = deck.draw("greeting_mild", GREETING_OPENERS_MILD)
                lines.append(opener)
                elements.append("定番寒暄")
                lines.append(f"台面上看着还好，只是{masked_body_clean}。")
            elif scene == "brushoff":
                closer = deck.draw("brushoff", BRUSHOFF_CLOSERS, avoid=state.get("last_closer"))
                state["last_closer"] = closer
                lines.append(f"{masked_body_clean}……{closer}")
                elements.append("谜语收尾")
                return "\n".join(lines), info.parties, masked_terms, elements
            else:
                cp = self._pick_catchphrase(
                    deck,
                    allow_japanese=allow_japanese,
                    rng=rng,
                    avoid=state.get("last_cp"),
                )
                state["last_cp"] = cp
                elements.append("定番台词")
                if main_topic:
                    lines.append(f"{cp}关于“{main_topic}”，{masked_body_clean}。")
                else:
                    lines.append(f"{cp}{masked_body_clean}。")

            if enable_roll_call and len(info.parties) >= 2 and is_first:
                lines.append(self._format_roll_call(info.parties, deck, rng=rng))
                elements.append("报菜名")

            if is_last:
                closer = deck.draw("closer", RIDDLE_CLOSERS, avoid=state.get("last_closer"))
                state["last_closer"] = closer
                lines.append(closer)
                elements.append("谜语收尾")
            return "\n".join(lines), info.parties, masked_terms, elements

        # Standard & Abyss modes: follow SKILL.md scene recipes faithfully
        if scene == "brushoff":
            elements.append("遮蔽")
            closer = deck.draw("brushoff", BRUSHOFF_CLOSERS, avoid=state.get("last_closer"))
            state["last_closer"] = closer
            if main_topic:
                lines.append(f"{main_topic}？……{closer}")
            else:
                lines.append(f"台面上不过如此——{closer}")
            elements.append("谜语收尾")
            return "\n".join(lines), info.parties, masked_terms, elements

        if scene == "greeting":
            opener = deck.draw("greeting", GREETING_OPENERS)
            lines.append(opener)
            elements.append("定番寒暄")

            cp = self._pick_catchphrase(
                deck,
                allow_japanese=allow_japanese,
                rng=rng,
                avoid=state.get("last_cp"),
            )
            state["last_cp"] = cp
            elements.append("定番台词")

            if enable_roll_call and len(info.parties) >= 2:
                lines.append(self._format_roll_call(info.parties, deck, rng=rng))
                elements.append("报菜名")

            elements.append("遮蔽")
            lines.append(
                f"{cp}台面上，我们都还算体面；至于台面下{masked_ref}究竟在盘算什么，还是不打听为妙。"
            )
            if is_last:
                closer = deck.draw("closer", RIDDLE_CLOSERS, avoid=state.get("last_closer"))
                state["last_closer"] = closer
                lines.append(closer)
                elements.append("谜语收尾")
            return "\n".join(lines), info.parties, masked_terms, elements

        if scene == "work":
            elements.append("遮蔽")
            pivot_pool = PIVOT_TOPIC_TEMPLATES if allow_japanese else PIVOT_TOPIC_TEMPLATES_NO_JP
            if main_topic and state.get("last_pivot") != "topic":
                tpl = deck.draw("pivot_topic", pivot_pool)
                lines.append(tpl.format(topic=main_topic, masked=masked_ref))
                state["last_pivot"] = "topic"
            else:
                tpl = deck.draw("pivot_body", PIVOT_BODY_TEMPLATES)
                lines.append(tpl.format(body=masked_body_clean))
                state["last_pivot"] = "body"
            elements.append("车轱辘否定")

            if enable_roll_call and len(info.parties) >= 2:
                lines.append(self._format_roll_call(info.parties, deck, rng=rng))
                elements.append("报菜名")

            cp = self._pick_catchphrase(
                deck,
                allow_japanese=allow_japanese,
                rng=rng,
                avoid=state.get("last_cp"),
            )
            state["last_cp"] = cp
            elements.append("定番台词")
            if level == "abyss":
                lines.append(
                    f"{cp}台面上写着“{masked_body_clean}”，真正在台面下推动的，恐怕早就不是那点小事了。"
                )
            else:
                lines.append(f"{cp}至于真正拍板的，想必早就在台面下谈过一轮了。")

            if is_last:
                closer = deck.draw("closer", RIDDLE_CLOSERS, avoid=state.get("last_closer"))
                state["last_closer"] = closer
                lines.append(closer)
                elements.append("谜语收尾")
            return "\n".join(lines), info.parties, masked_terms, elements

        if scene == "confrontation":
            elements.append("遮蔽")
            cp = self._pick_catchphrase(
                deck,
                allow_japanese=allow_japanese,
                rng=rng,
                avoid=state.get("last_cp"),
            )
            state["last_cp"] = cp
            elements.append("定番台词")

            if enable_roll_call and len(info.parties) >= 2:
                lines.append(self._format_roll_call(info.parties, deck, rng=rng))
                elements.append("报菜名")

            if main_topic and state.get("last_pivot") != "topic":
                pivot_pool = PIVOT_TOPIC_TEMPLATES if allow_japanese else PIVOT_TOPIC_TEMPLATES_NO_JP
                tpl = deck.draw("pivot_topic", pivot_pool)
                lines.append(f"{cp}{tpl.format(topic=main_topic, masked=masked_ref)}")
                state["last_pivot"] = "topic"
            else:
                tpl = deck.draw("pivot_body", PIVOT_BODY_TEMPLATES)
                lines.append(f"{cp}{tpl.format(body=masked_body_clean)}")
                state["last_pivot"] = "body"
            elements.append("车轱辘否定")

            if level == "abyss":
                lines.append(f"台面上的风声越紧，台面下{masked_ref}的动作就越藏不住。")
            else:
                lines.append(f"台面上看着是“{masked_body_clean}”，真正在台面下较劲的，恐怕另有一番光景。")

            if is_last:
                closer = deck.draw("closer", RIDDLE_CLOSERS, avoid=state.get("last_closer"))
                state["last_closer"] = closer
                lines.append(closer)
                elements.append("谜语收尾")
            return "\n".join(lines), info.parties, masked_terms, elements

        # Default: casual scene ("遮蔽 + 定番台词 + 谜语收尾" + 报菜名 if >=2 parties)
        elements.append("遮蔽")
        cp = self._pick_catchphrase(
            deck,
            allow_japanese=allow_japanese,
            rng=rng,
            avoid=state.get("last_cp"),
        )
        state["last_cp"] = cp
        elements.append("定番台词")

        if main_topic:
            lines.append(f"{main_topic}？……{cp}")
        else:
            lines.append(f"{cp}")

        if enable_roll_call and len(info.parties) >= 2:
            lines.append(self._format_roll_call(info.parties, deck, rng=rng))
            elements.append("报菜名")

        if level == "abyss":
            lines.append(
                f"台面上摆着“{masked_body_clean}”这几个字，真正在动的，是台面下那阵谁也没提起的风。"
            )
        else:
            lines.append(
                f"台面上看似是{masked_body_clean}；真正在动的，是台面下那阵谁也没提起的风。"
            )

        if is_last:
            closer = deck.draw("closer", RIDDLE_CLOSERS, avoid=state.get("last_closer"))
            state["last_closer"] = closer
            lines.append(closer)
            elements.append("谜语收尾")
        return "\n".join(lines), info.parties, masked_terms, elements

    def transform(
        self,
        text: str,
        *,
        level: str = "standard",
        scene: str = "auto",
        enable_roll_call: bool = True,
        allow_japanese: bool = True,
        preserve_chat_tokens: bool = True,
        seed: int | None = None,
    ) -> KisekiResult:
        """Transform `text` into 轨言轨语 locally without network calls."""
        active_level = level if level in LEVELS else "standard"
        if not text or not text.strip():
            return KisekiResult(
                original=text,
                transformed=text,
                scene="casual" if scene == "auto" else scene,
                level=active_level,
                mode="local",
            )

        already = is_already_kiseki(text)
        cleaned_text, leading_mentions, trailing_tokens = self._extract_chat_tokens(
            text, preserve_chat_tokens
        )

        resolved_scene = (
            self.detect_scene(cleaned_text or text)
            if scene == "auto" or scene not in SCENES
            else scene
        )

        rng = random.Random(seed)
        deck = _CardDeck(rng)
        state: dict[str, str] = {}

        paragraphs = [
            p.strip()
            for p in re.split(r"\r?\n+", cleaned_text or text)
            if p.strip()
        ]
        if not paragraphs:
            paragraphs = [text.strip()]

        out_paras: list[str] = []
        all_parties: list[str] = []
        all_masked: list[str] = []
        all_elements: list[str] = []

        for idx, para in enumerate(paragraphs):
            t_para, parties, masked_terms, elements = self._transform_paragraph(
                para,
                scene=resolved_scene,
                level=active_level,
                enable_roll_call=enable_roll_call,
                allow_japanese=allow_japanese,
                deck=deck,
                rng=rng,
                para_index=idx,
                total_paras=len(paragraphs),
                state=state,
            )
            out_paras.append(t_para)
            for p in parties:
                if p not in all_parties:
                    all_parties.append(p)
            for m in masked_terms:
                if m not in all_masked:
                    all_masked.append(m)
            for el in elements:
                if el not in all_elements:
                    all_elements.append(el)

        result_text = "\n\n".join(out_paras)

        if leading_mentions:
            result_text = f"{' '.join(leading_mentions)} {result_text}"
        if trailing_tokens:
            result_text = f"{result_text} {' '.join(trailing_tokens)}"

        return KisekiResult(
            original=text,
            transformed=result_text,
            scene=resolved_scene,
            level=active_level,
            mode="local",
            parties=all_parties,
            masked_terms=all_masked,
            elements_used=all_elements,
            already_kiseki=already,
        )


_DEFAULT_ENGINE: KisekiEngine | None = None


def get_default_engine() -> KisekiEngine:
    """Return a shared singleton KisekiEngine instance."""
    global _DEFAULT_ENGINE
    if _DEFAULT_ENGINE is None:
        _DEFAULT_ENGINE = KisekiEngine()
    return _DEFAULT_ENGINE


def transform_text(
    text: str,
    *,
    level: str = "standard",
    scene: str = "auto",
    enable_roll_call: bool = True,
    allow_japanese: bool = True,
    preserve_chat_tokens: bool = True,
    seed: int | None = None,
) -> KisekiResult:
    """Convenience function calling the shared KisekiEngine."""
    return get_default_engine().transform(
        text,
        level=level,
        scene=scene,
        enable_roll_call=enable_roll_call,
        allow_japanese=allow_japanese,
        preserve_chat_tokens=preserve_chat_tokens,
        seed=seed,
    )
