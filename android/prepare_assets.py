"""Prepare compact jieba dictionary and Android launcher/tile icons for both APKs."""

from __future__ import annotations

import math
from pathlib import Path

import jieba
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ANDROID_DIR = ROOT / "android"
SHARED_ASSETS = ANDROID_DIR / "shared_assets"
ALISON_RES = ANDROID_DIR / "alison_app" / "res"
KISEKI_RES = ANDROID_DIR / "kiseki_app" / "res"
TITA_PNG = ROOT / "assets" / "app.png"

MIPMAP_BUCKETS: list[tuple[str, int]] = [
    ("mipmap-mdpi", 48),
    ("mipmap-hdpi", 72),
    ("mipmap-xhdpi", 96),
    ("mipmap-xxhdpi", 144),
    ("mipmap-xxxhdpi", 192),
]

EXTRA_DICT_ENTRIES: list[tuple[str, str]] = [
    ("产品部", "nt"),
    ("工程部", "nt"),
    ("研发部", "nt"),
    ("技术部", "nt"),
    ("测试部", "nt"),
    ("运营部", "nt"),
    ("设计部", "nt"),
    ("市场部", "nt"),
    ("财务部", "nt"),
    ("人事部", "nt"),
    ("法务部", "nt"),
    ("项目组", "nt"),
    ("张三", "nr"),
    ("李四", "nr"),
    ("王五", "nr"),
    ("赵六", "nr"),
    ("老王", "nr"),
    ("老张", "nr"),
    ("老李", "nr"),
    ("艾莉森", "nr"),
    ("埃尔卡特", "nr"),
    ("埃卡尔特", "nr"),
    ("下周", "t"),
    ("本周", "t"),
    ("上周", "t"),
    ("昨晚", "t"),
    ("今晚", "t"),
    ("天气", "n"),
    ("今天", "t"),
    ("游击士协会", "nt"),
    ("特务支援科", "nt"),
    ("托尔兹士官学院", "nt"),
    ("地下万事屋", "nt"),
    ("噬身之蛇", "nt"),
    ("七耀教会", "nt"),
    ("星杯骑士团", "nt"),
    ("帝国解放战线", "nt"),
    ("赤色星座", "nt"),
    ("西风旅团", "nt"),
]


def _is_cjk_only(word: str) -> bool:
    return bool(word) and all("\u4e00" <= ch <= "\u9fff" for ch in word)


def build_mini_dict(limit: int = 25000) -> Path:
    """Export top-N CJK words + POS tags from jieba's dict.txt into dict_mini.tsv."""
    SHARED_ASSETS.mkdir(parents=True, exist_ok=True)
    jieba_dict = Path(jieba.__file__).parent / "dict.txt"

    entries: list[tuple[int, str, str]] = []
    seen: set[str] = set()
    for word, pos in EXTRA_DICT_ENTRIES:
        seen.add(word)

    with jieba_dict.open("r", encoding="utf-8") as fh:
        for line in fh:
            parts = line.strip().split()
            if len(parts) < 2:
                continue
            word = parts[0]
            if len(word) < 2 or len(word) > 6 or not _is_cjk_only(word):
                continue
            if word in seen:
                continue
            try:
                freq = int(parts[1])
            except ValueError:
                continue
            pos = parts[2] if len(parts) >= 3 else "n"
            entries.append((freq, word, pos))

    entries.sort(key=lambda item: item[0], reverse=True)
    selected = entries[:limit]

    out_path = SHARED_ASSETS / "dict_mini.tsv"
    lines: list[str] = [f"{w}\t{p}" for w, p in EXTRA_DICT_ENTRIES]
    for _freq, word, pos in selected:
        if word not in seen:
            seen.add(word)
            lines.append(f"{word}\t{pos}")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


def _load_bold_font(size: int) -> ImageFont.ImageFont:
    for candidate in (
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/arialbd.ttf",
    ):
        p = Path(candidate)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except OSError:
                pass
    return ImageFont.load_default()


def _render_alison_icon(size: int) -> Image.Image:
    """Render SCP-2565 green containment 'AE' icon using Pillow."""
    scale = 4
    hi = size * scale
    img = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(hi * 0.04)
    draw.ellipse((pad, pad, hi - pad, hi - pad), fill=(13, 17, 23, 255))

    ring_pad = int(hi * 0.10)
    ring_w = max(2, int(hi * 0.06))
    for start in (25, 145, 265):
        draw.arc(
            (ring_pad, ring_pad, hi - ring_pad, hi - ring_pad),
            start=start,
            end=start + 92,
            fill=(57, 211, 83, 255),
            width=ring_w,
        )

    cx = cy = hi / 2.0
    r_outer = hi * 0.40
    r_inner = hi * 0.31
    tick_w = max(2, int(hi * 0.04))
    for angle_deg in (90, 210, 330):
        rad = math.radians(angle_deg)
        x1 = cx + math.cos(rad) * r_outer
        y1 = cy - math.sin(rad) * r_outer
        x2 = cx + math.cos(rad) * r_inner
        y2 = cy - math.sin(rad) * r_inner
        draw.line((x1, y1, x2, y2), fill=(88, 166, 255, 255), width=tick_w)

    font = _load_bold_font(int(hi * 0.36))
    bbox = draw.textbbox((0, 0), "AE", font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(
        (cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]),
        "AE",
        fill=(230, 237, 243, 255),
        font=font,
    )
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _render_alison_tile(size: int = 48) -> Image.Image:
    """Monochrome white Quick Settings tile icon for Alison."""
    hi = size * 4
    img = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(hi * 0.10)
    ring_w = max(4, int(hi * 0.08))
    for start in (20, 140, 260):
        draw.arc(
            (pad, pad, hi - pad, hi - pad),
            start=start,
            end=start + 90,
            fill=(255, 255, 255, 255),
            width=ring_w,
        )
    font = _load_bold_font(int(hi * 0.38))
    bbox = draw.textbbox((0, 0), "AE", font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    cx = cy = hi / 2.0
    draw.text(
        (cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]),
        "AE",
        fill=(255, 255, 255, 255),
        font=font,
    )
    return img.resize((size, size), Image.Resampling.LANCZOS)


def _render_kiseki_tile(size: int = 48) -> Image.Image:
    """Monochrome white Quick Settings tile icon for Kiseki (Orbal '轨' emblem)."""
    hi = size * 4
    img = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(hi * 0.10)
    ring_w = max(4, int(hi * 0.08))
    for start in (25, 115, 205, 295):
        draw.arc(
            (pad, pad, hi - pad, hi - pad),
            start=start,
            end=start + 58,
            fill=(255, 255, 255, 255),
            width=ring_w,
        )
    font = _load_bold_font(int(hi * 0.42))
    bbox = draw.textbbox((0, 0), "轨", font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    cx = cy = hi / 2.0
    draw.text(
        (cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]),
        "轨",
        fill=(255, 255, 255, 255),
        font=font,
    )
    return img.resize((size, size), Image.Resampling.LANCZOS)


def build_all_icons() -> None:
    """Generate mipmap launcher icons & tile drawables for both Android apps."""
    if not TITA_PNG.exists():
        raise FileNotFoundError(f"Missing Tita PNG: {TITA_PNG}")
    tita = Image.open(TITA_PNG).convert("RGBA")

    for bucket, px in MIPMAP_BUCKETS:
        alison_dir = ALISON_RES / bucket
        kiseki_dir = KISEKI_RES / bucket
        alison_dir.mkdir(parents=True, exist_ok=True)
        kiseki_dir.mkdir(parents=True, exist_ok=True)

        _render_alison_icon(px).save(alison_dir / "ic_launcher.png", format="PNG")
        tita.resize((px, px), Image.Resampling.NEAREST).save(
            kiseki_dir / "ic_launcher.png", format="PNG"
        )

    for res_root, renderer in (
        (ALISON_RES, _render_alison_tile),
        (KISEKI_RES, _render_kiseki_tile),
    ):
        for bucket, px in (("drawable-xhdpi", 48), ("drawable-xxhdpi", 72)):
            d = res_root / bucket
            d.mkdir(parents=True, exist_ok=True)
            renderer(px).save(d / "ic_tile.png", format="PNG")


def main() -> None:
    dict_path = build_mini_dict()
    build_all_icons()
    print(f"Prepared dictionary: {dict_path} ({dict_path.stat().st_size} bytes)")
    print("Prepared launcher & tile icons for alison_app and kiseki_app.")


if __name__ == "__main__":
    main()
