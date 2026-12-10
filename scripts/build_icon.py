"""Build transparent 256x256 PNG and multi-size Windows ICO from the Tita pixel sprite."""

from __future__ import annotations

from collections import deque
from pathlib import Path

from PIL import Image

SOURCE_PNG = Path(
    "C:/Users/zetad/.gemini/antigravity/brain/4af88b05-2a6a-4d28-afad-1623a8112190"
    "/.user_uploaded/media_1796907581774_279bdb6d.png"
)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
OUT_PNG = ASSETS_DIR / "app.png"
OUT_ICO = ASSETS_DIR / "app.ico"

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _strip_outer_white_backdrop(img: Image.Image) -> Image.Image:
    """Flood-fill outer near-white pixels from image corners to transparent alpha."""
    rgba = img.convert("RGBA")
    width, height = rgba.size
    pixels = rgba.load()

    def is_backdrop(r: int, g: int, b: int, a: int) -> bool:
        return a == 0 or (r >= 238 and g >= 238 and b >= 238)

    visited = [[False] * width for _ in range(height)]
    queue: deque[tuple[int, int]] = deque()

    for sx, sy in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
        r, g, b, a = pixels[sx, sy]
        if is_backdrop(r, g, b, a):
            visited[sy][sx] = True
            queue.append((sx, sy))

    while queue:
        x, y = queue.popleft()
        pixels[x, y] = (0, 0, 0, 0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height and not visited[ny][nx]:
                r, g, b, a = pixels[nx, ny]
                if is_backdrop(r, g, b, a):
                    visited[ny][nx] = True
                    queue.append((nx, ny))

    return rgba


def build_icons(src: Path = SOURCE_PNG) -> tuple[Path, Path]:
    """Generate crisp 256x256 PNG and multi-resolution ICO in assets/."""
    if not src.exists():
        raise FileNotFoundError(f"Source icon not found: {src}")

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    cleaned = _strip_outer_white_backdrop(Image.open(src))

    # Center onto a square 50x50 transparent canvas before integer/nearest upscaling
    side = max(cleaned.width, cleaned.height, 50)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    offset_x = (side - cleaned.width) // 2
    offset_y = (side - cleaned.height) // 2
    square.paste(cleaned, (offset_x, offset_y), cleaned)

    png_256 = square.resize((256, 256), Image.Resampling.NEAREST)
    png_256.save(OUT_PNG, format="PNG")

    # Build multi-size ICO keeping pixel-art edges crisp
    png_256.save(OUT_ICO, format="ICO", sizes=ICO_SIZES)
    return OUT_PNG, OUT_ICO


if __name__ == "__main__":
    png_path, ico_path = build_icons()
    print(f"Generated: {png_path} ({png_path.stat().st_size} bytes)")
    print(f"Generated: {ico_path} ({ico_path.stat().st_size} bytes)")
