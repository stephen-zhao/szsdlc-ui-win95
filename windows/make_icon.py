"""Draw the app's icon, src/szsdlc_ui_win95/icon.ico: a window holding a small tree.

Run it only to change the icon; the result is committed.

    uv run --with pillow python windows/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parents[1] / "src" / "szsdlc_ui_win95" / "icon.ico"
FACE, LIGHT, SHADOW, DARK = "#c0c0c0", "#ffffff", "#808080", "#000000"
TITLE, PAPER, NODES = "#000080", "#ffffff", ("#008080", "#808000", "#800000")


def draw(size: int, title: int, node: int, nodes: int) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    top, end = size // 16, size - 1
    d.rectangle((0, top, end, end - top), fill=FACE)
    d.line((0, end - top, 0, top, end, top), fill=LIGHT)
    d.line((0, end - top, end, end - top, end, top), fill=DARK)
    if size >= 32:
        d.line((1, end - top - 1, end - 1, end - top - 1, end - 1, top + 1), fill=SHADOW)
    d.rectangle((2, top + 2, end - 2, top + 1 + title), fill=TITLE)
    paper = (2, top + 3 + title, end - 2, end - top - 2)
    d.rectangle(paper, fill=PAPER)
    # A tree: one parent, two children, joined by elbows.
    left, y = paper[0] + 1 + size // 32, paper[1] + 1
    step = (paper[3] - paper[1]) // nodes
    stem = left + node // 2
    for i, colour in enumerate(NODES[:nodes]):
        x, at = left + (0 if i == 0 else node + 1 + size // 16), y + i * step
        if i:
            d.line((stem, y + node, stem, at + node // 2, x, at + node // 2), fill=SHADOW)
        d.rectangle((x, at, x + node - 1, at + node - 1), fill=colour)
        d.line((x + node + 1, at + node // 2, end - 3 - (i % 2) * (size // 8), at + node // 2), fill=SHADOW)
    return image


small, large = draw(16, 2, 2, 2), draw(32, 5, 4, 3)
sizes = {16: small, 32: large, 48: large.resize((48, 48), Image.NEAREST),
         64: large.resize((64, 64), Image.NEAREST), 256: large.resize((256, 256), Image.NEAREST)}
sizes[256].save(OUT, sizes=[(s, s) for s in sizes], append_images=[sizes[s] for s in (16, 32, 48, 64)])
