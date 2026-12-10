"""Core SCP-2565 (Alison Eckhart) semantic infection engine."""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from typing import Iterable

from .presets import (
    AE_ENGLISH_STRICT_KEEP,
    AE_STRICT_KEEP_WORDS,
    DEFAULT_TARGET,
    ENGLISH_STOPWORDS,
    LEVELS,
    SKELETON_WORDS,
)

# Pre-sorted descending by length for greedy skeleton isolation in fallback mode
_SORTED_SKELETON_DESC: tuple[str, ...] = tuple(
    sorted(SKELETON_WORDS, key=len, reverse=True)
)

_URL_RE = r"https?://[^\s<>\"'\]\)]+"
_CHAT_EMOJI_TAG_RE = r"\[[^\[\]\r\n]{1,8}\]"
_MENTION_RE = r"@[\w\u4e00-\u9fff.-]+"
_UNICODE_EMOJI_RE = r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+"
_NEWLINE_RE = r"\r?\n"
_SPACE_RE = r"[ \t]+"
_PUNCT_RE = r"[^\w\s\u4e00-\u9fff]+"

_CHINESE_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ASCII_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_FALLBACK_CHUNK_RE = re.compile(
    r"[\u4e00-\u9fff]+|[A-Za-z]+(?:'[A-Za-z]+)?|\d+(?:\.\d+)?|."
)


@dataclass
class InfectionResult:
    """Result returned by AlisonEngine.infect()."""

    original: str
    infected: str
    replaced_count: int
    total_tokens: int
    infected_terms: list[str] = field(default_factory=list)
    already_saturated: bool = False


@dataclass
class _Segment:
    text: str
    protected: bool
    is_target: bool = False
    is_whitespace: bool = False


@dataclass
class _Token:
    text: str
    pos: str
    protected: bool
    is_target: bool = False
    is_whitespace: bool = False
    weight: float = 0.0


def _try_import_jieba_posseg():
    """Import jieba.posseg quietly, returning None if unavailable."""
    try:
        import jieba  # type: ignore
        import jieba.posseg as pseg  # type: ignore

        jieba.setLogLevel(logging.WARNING)
        return jieba, pseg
    except Exception:
        return None


def _is_cjk(text: str) -> bool:
    return bool(_CHINESE_RUN_RE.fullmatch(text))


def _is_english_word(text: str) -> bool:
    return bool(_ASCII_WORD_RE.fullmatch(text))


def _is_number(text: str) -> bool:
    return bool(_NUMBER_RE.fullmatch(text))


def is_mostly_target(text: str, target: str = DEFAULT_TARGET) -> bool:
    """Return True if text is already predominantly composed of target."""
    cleaned_text = re.sub(r"\s+", "", text or "")
    cleaned_target = re.sub(r"\s+", "", target or "")
    if not cleaned_text or not cleaned_target:
        return False
    count = cleaned_text.count(cleaned_target)
    if count == 0:
        return False
    covered_chars = count * len(cleaned_target)
    return (covered_chars / len(cleaned_text)) >= 0.70


class AlisonEngine:
    """Semantic replacement engine modeled after SCP-2565."""

    def __init__(self, use_jieba: bool = True) -> None:
        self._use_jieba = use_jieba
        self._jieba_pair = _try_import_jieba_posseg() if use_jieba else None
        self._warmed_up = False

    @property
    def backend_name(self) -> str:
        """Active segmentation backend ('jieba' or 'fallback')."""
        return "jieba" if self._jieba_pair is not None else "fallback"

    def warmup(self) -> str:
        """Preload jieba dictionary in advance to avoid first-hotkey lag."""
        if self._jieba_pair is not None and not self._warmed_up:
            jieba_mod, pseg_mod = self._jieba_pair
            try:
                jieba_mod.initialize()
                list(pseg_mod.cut("艾莉森"))
                self._warmed_up = True
            except Exception:
                self._jieba_pair = None
        return self.backend_name

    def _split_protected_segments(
        self, text: str, target: str, preserve_chat_tokens: bool
    ) -> list[_Segment]:
        patterns: list[tuple[str, str]] = [("NEWLINE", _NEWLINE_RE)]
        if target:
            patterns.append(("TARGET", re.escape(target)))
        if preserve_chat_tokens:
            patterns.extend(
                [
                    ("URL", _URL_RE),
                    ("CHAT_EMOJI", _CHAT_EMOJI_TAG_RE),
                    ("MENTION", _MENTION_RE),
                    ("UNICODE_EMOJI", _UNICODE_EMOJI_RE),
                ]
            )
        patterns.extend(
            [
                ("SPACE", _SPACE_RE),
                ("PUNCT", _PUNCT_RE),
            ]
        )

        master_re = re.compile(
            "|".join(f"(?P<{name}>{pat})" for name, pat in patterns)
        )
        segments: list[_Segment] = []
        pos = 0
        for match in master_re.finditer(text):
            start, end = match.span()
            if start > pos:
                segments.append(_Segment(text=text[pos:start], protected=False))
            kind = match.lastgroup
            segments.append(
                _Segment(
                    text=match.group(0),
                    protected=True,
                    is_target=(kind == "TARGET"),
                    is_whitespace=(kind in ("SPACE", "NEWLINE")),
                )
            )
            pos = end
        if pos < len(text):
            segments.append(_Segment(text=text[pos:], protected=False))
        return segments

    def _fallback_cut(self, text: str) -> Iterable[tuple[str, str]]:
        """Heuristic tokenizer used when jieba is unavailable."""
        for m in _FALLBACK_CHUNK_RE.finditer(text):
            chunk = m.group(0)
            if _is_english_word(chunk):
                yield chunk, "eng"
            elif _is_number(chunk):
                yield chunk, "m"
            elif _is_cjk(chunk):
                yield from self._fallback_cut_cjk(chunk)
            else:
                yield chunk, "x"

    def _fallback_cut_cjk(self, run: str) -> Iterable[tuple[str, str]]:
        """Isolate skeleton words and chunk remaining CJK runs into 2-char units."""
        i = 0
        n = len(run)
        buf: list[str] = []

        def flush_buf() -> list[tuple[str, str]]:
            if not buf:
                return []
            joined = "".join(buf)
            buf.clear()
            out: list[tuple[str, str]] = []
            idx = 0
            while idx < len(joined):
                rem = len(joined) - idx
                if rem == 3:
                    out.append((joined[idx : idx + 3], "n"))
                    break
                out.append((joined[idx : idx + 2], "n"))
                idx += 2
            return out

        while i < n:
            matched_skel = None
            for skel in _SORTED_SKELETON_DESC:
                if run.startswith(skel, i):
                    matched_skel = skel
                    break
            if matched_skel is not None:
                for item in flush_buf():
                    yield item
                yield matched_skel, "skeleton"
                i += len(matched_skel)
            else:
                buf.append(run[i])
                i += 1

        for item in flush_buf():
            yield item

    def _cut_segment(self, text: str) -> list[tuple[str, str]]:
        if self._jieba_pair is not None:
            _, pseg_mod = self._jieba_pair
            try:
                return [(w.word, w.flag) for w in pseg_mod.cut(text) if w.word]
            except Exception:
                self._jieba_pair = None
        return list(self._fallback_cut(text))

    def _compute_weight(self, word: str, pos: str, level: str) -> float:
        """Compute POS-based susceptibility weight (0.0 means strictly keep)."""
        lower = word.lower()

        if pos == "x":
            return 0.0

        # English words
        if pos == "eng" or _is_english_word(word):
            if level == "ae_class":
                return 0.25 if lower in AE_ENGLISH_STRICT_KEEP else 1.05
            if lower in ENGLISH_STOPWORDS:
                return 0.0
            if len(word) <= 2:
                return 0.45 if level == "mild" else 0.70
            return 0.85 if level == "mild" else 1.0

        # Skeleton protection
        if level == "ae_class":
            if word in AE_STRICT_KEEP_WORDS or pos in ("u", "uj", "ul", "ud", "uv", "uz", "y", "e", "o", "c"):
                return 0.0
            if pos in ("p", "d") and word in SKELETON_WORDS:
                return 0.15
            return 1.05

        if pos == "skeleton" or word in SKELETON_WORDS:
            return 0.0

        # POS weighting for mild & standard
        if pos.startswith(("nr", "ns", "nt", "nz")):
            return 1.15
        if pos.startswith("n"):
            return 1.05
        if pos.startswith("r"):
            # Pronouns (你, 我, 他, 这, 大家)
            return 0.85 if level == "mild" else 1.0
        if pos == "t":
            # Time nouns (昨天, 今晚)
            return 0.75 if level == "mild" else 0.95
        if pos.startswith("a"):
            return 0.0 if level == "mild" else 0.78
        if pos.startswith("m") or pos.startswith("q"):
            return 0.25 if level == "mild" else 0.72
        if pos.startswith("v"):
            if level == "mild":
                return 0.0
            if pos == "vn":
                return 0.85
            return 0.55
        if pos in ("i", "l"):
            # Idioms / phrases
            return 0.75 if level == "mild" else 0.95
        if pos in ("d", "p", "c", "u", "y", "e", "o"):
            return 0.0

        return 0.35 if level == "mild" else 0.65

    def infect(
        self,
        text: str,
        *,
        target: str = DEFAULT_TARGET,
        level: str = "standard",
        intensity: float | None = None,
        progressive: bool = True,
        sticky_infection: bool = True,
        preserve_chat_tokens: bool = True,
        avoid_excessive_repeat: bool = True,
        seed: int | None = None,
    ) -> InfectionResult:
        """Apply SCP-2565 semantic replacement to `text`."""
        if not text:
            return InfectionResult(
                original=text,
                infected=text,
                replaced_count=0,
                total_tokens=0,
                infected_terms=[],
                already_saturated=False,
            )

        clean_target = (target or "").strip() or DEFAULT_TARGET
        active_level = level if level in LEVELS else "standard"
        level_meta = LEVELS[active_level]
        base_prob = (
            float(level_meta["default_intensity"])
            if intensity is None
            else max(0.0, min(1.0, float(intensity)))
        )
        max_consecutive = int(level_meta["max_consecutive"])
        rng = random.Random(seed)
        saturated = is_mostly_target(text, clean_target)

        segments = self._split_protected_segments(
            text, clean_target, preserve_chat_tokens
        )
        tokens: list[_Token] = []
        for seg in segments:
            if seg.protected:
                tokens.append(
                    _Token(
                        text=seg.text,
                        pos="protected",
                        protected=True,
                        is_target=seg.is_target,
                        is_whitespace=seg.is_whitespace,
                        weight=0.0,
                    )
                )
            else:
                for word, pos in self._cut_segment(seg.text):
                    weight = self._compute_weight(word, pos, active_level)
                    tokens.append(
                        _Token(
                            text=word,
                            pos=pos,
                            protected=False,
                            weight=weight,
                        )
                    )

        candidate_indices = [
            idx
            for idx, tok in enumerate(tokens)
            if not tok.protected and tok.weight > 0.0
        ]
        total_candidates = len(candidate_indices)
        candidate_rank = {
            tok_idx: rank for rank, tok_idx in enumerate(candidate_indices)
        }

        infected_vocab: set[str] = set()
        preserved_vocab: set[str] = set()
        replaced_flags = [False] * len(tokens)
        consecutive_target = 0
        replaced_count = 0
        infected_terms: list[str] = []

        for idx, tok in enumerate(tokens):
            if tok.protected or tok.weight <= 0.0:
                if tok.is_target:
                    consecutive_target += 1
                elif not tok.is_whitespace:
                    consecutive_target = 0
                continue

            if base_prob <= 0.0:
                consecutive_target = 0
                continue

            key = tok.text.lower()
            rank = candidate_rank[idx]
            progress = rank / max(1, total_candidates - 1) if total_candidates > 1 else 1.0

            should_replace = False
            if sticky_infection and key in infected_vocab:
                should_replace = True
            elif active_level == "mild" and sticky_infection and key in preserved_vocab:
                should_replace = False
            else:
                prob = base_prob * tok.weight
                if progressive:
                    prob *= 0.75 + 0.50 * progress
                prob = max(0.0, min(0.98 if active_level != "ae_class" else 0.99, prob))
                should_replace = rng.random() < prob

            if (
                should_replace
                and avoid_excessive_repeat
                and consecutive_target >= max_consecutive
            ):
                should_replace = False

            if should_replace:
                replaced_flags[idx] = True
                replaced_count += 1
                consecutive_target += 1
                infected_vocab.add(key)
                if tok.text not in infected_terms:
                    infected_terms.append(tok.text)
            else:
                consecutive_target = 0
                if active_level == "mild":
                    preserved_vocab.add(key)

        # 保底触发机制：短句对线至少替换一个核心实词，避免按了热键毫无反应
        if (
            base_prob > 0.0
            and replaced_count == 0
            and candidate_indices
            and not saturated
        ):
            best_idx = max(
                candidate_indices,
                key=lambda i: (tokens[i].weight, len(tokens[i].text), i),
            )
            replaced_flags[best_idx] = True
            replaced_count = 1
            infected_terms.append(tokens[best_idx].text)

        out_parts = [
            clean_target if replaced_flags[i] else tok.text
            for i, tok in enumerate(tokens)
        ]
        return InfectionResult(
            original=text,
            infected="".join(out_parts),
            replaced_count=replaced_count,
            total_tokens=len(tokens),
            infected_terms=infected_terms,
            already_saturated=saturated,
        )


_DEFAULT_ENGINE: AlisonEngine | None = None


def get_default_engine() -> AlisonEngine:
    """Return a shared singleton AlisonEngine instance."""
    global _DEFAULT_ENGINE
    if _DEFAULT_ENGINE is None:
        _DEFAULT_ENGINE = AlisonEngine()
    return _DEFAULT_ENGINE


def infect_text(
    text: str,
    *,
    target: str = DEFAULT_TARGET,
    level: str = "standard",
    intensity: float | None = None,
    progressive: bool = True,
    sticky_infection: bool = True,
    preserve_chat_tokens: bool = True,
    avoid_excessive_repeat: bool = True,
    seed: int | None = None,
) -> InfectionResult:
    """Convenience function calling the shared AlisonEngine."""
    return get_default_engine().infect(
        text,
        target=target,
        level=level,
        intensity=intensity,
        progressive=progressive,
        sticky_infection=sticky_infection,
        preserve_chat_tokens=preserve_chat_tokens,
        avoid_excessive_repeat=avoid_excessive_repeat,
        seed=seed,
    )
