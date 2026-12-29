"""Render assets/extreme.ico + assets/extremeappplayer.png from the SVG mark.

Run:  python tools/make_icon.py     (needs Pillow: pip install pillow)
The drawing mirrors assets/icon.svg (dark tile + orange bolt) so the
repo can regenerate icons without a design tool.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"


def render(size: int) -> Image.Image:
    s = size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # tile
    draw.rounded_rectangle([s * 0.03, s * 0.03, s * 0.97, s * 0.97],
                           radius=s * 0.20, fill=(17, 27, 48, 255),
                           outline=(38, 51, 84, 255), width=max(1, s // 80))
    # bolt polygon (relative coords from icon.svg, viewBox 256)
    pts_rel = [(146, 28), (74, 140), (118, 140), (102, 228), (184, 108), (138, 108)]
    pts = [(x / 256 * s, y / 256 * s) for x, y in pts_rel]
    # vertical gradient fill for the bolt
    bolt = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bolt)
    bd.polygon(pts, fill=(255, 122, 0, 255))
    top = (255, 176, 58, 255)
    bottom = (255, 106, 0, 255)
    for y in range(s):
        t = y / max(1, s - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(4))
        row = Image.new("RGBA", (s, 1), color)
        bolt.paste(Image.composite(row, Image.new("RGBA", (s, 1), (0, 0, 0, 0)),
                                   bolt.split()[3].crop((0, y, s, y + 1))), (0, y))
    img.alpha_composite(bolt)
    return img


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    png = render(512)
    png.save(ASSETS / "extremeappplayer.png")
    sizes = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40),
             (48, 48), (64, 64), (128, 128), (256, 256)]
    # Save from the 256px render: Pillow embeds every requested size.
    render(256).save(ASSETS / "extreme.ico", format="ICO", sizes=sizes)
    print("wrote", ASSETS / "extreme.ico")
    print("wrote", ASSETS / "extremeappplayer.png")


if __name__ == "__main__":
    main()
