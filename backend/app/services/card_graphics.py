"""Floating cards: the look where a diagram's boxes and a list's steps float on the picture as lit cards, with no
panel behind them. Each card is glass-dark with a soft shadow under it, a thin border and a bar down its left side in its
own colour (from PALETTE, in order, unless a box has its own), and the card being talked about glows in that colour.
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFilter

STYLE = 'cards'
# Sky, cyan, blue and indigo: one cool family, so the cards read as a set rather than a rainbow. Neighbours differ by at
# least 40 degrees of hue or 0.2 of lightness (OKLCH), and each colour is 6:1 or more against a card's dark fill.
PALETTE = ('#38bdf8', '#a5b4fc', '#5eead4', '#60a5fa', '#a5f3fc', '#c4b5fd', '#22d3ee', '#93c5fd')
BASE = (14, 18, 28)


def rgb(colour: str) -> tuple[int, int, int]:
    colour = colour.lstrip('#')
    return tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4))


def colour_of(index: int, own: str | None = None) -> tuple[int, int, int]:
    return rgb(own) if own else rgb(PALETTE[index % len(PALETTE)])


def tint(colour: tuple[int, int, int], towards: tuple[int, int, int], share: float) -> tuple[int, int, int]:
    return tuple(round(a + (b - a) * share) for a, b in zip(colour, towards))


def _soft(layer: Image.Image, rect, radius: float, fill, blur: float) -> None:
    """A blurred rounded rectangle composited into `layer`, blurring only the area around it."""
    margin = round(blur * 3) + 2
    x0, y0, x1, y1 = (round(v) for v in rect)
    patch = Image.new('RGBA', (x1 - x0 + 2 * margin, y1 - y0 + 2 * margin))
    ImageDraw.Draw(patch).rounded_rectangle((margin, margin, margin + x1 - x0, margin + y1 - y0), radius=round(radius), fill=fill)
    patch = patch.filter(ImageFilter.GaussianBlur(blur))
    _paste(layer, patch, x0 - margin, y0 - margin)


def _paste(layer: Image.Image, patch: Image.Image, x: int, y: int) -> None:
    crop_x, crop_y = max(0, -x), max(0, -y)
    patch = patch.crop((crop_x, crop_y, patch.width, patch.height))
    layer.alpha_composite(patch, (max(0, x), max(0, y)))


def card(layer: Image.Image, rect, colour: tuple[int, int, int], current: bool, line: int, round_ends: bool = False) -> float:
    """Draw one card into `layer`; returns how far its words should start in from the left edge (past the bar)."""
    x0, y0, x1, y1 = rect
    height = y1 - y0
    radius = height / 2 if round_ends else max(6, height * .14)
    _soft(layer, (x0, y0 + height * .08, x1, y1 + height * .08), radius, (0, 0, 0, 150), max(4, height * .12))
    if current:
        _soft(layer, (x0 - line, y0 - line, x1 + line, y1 + line), radius, colour + (120,), max(6, height * .2))
    pen = ImageDraw.Draw(layer)
    pen.rounded_rectangle(rect, radius=radius, fill=tint(BASE, colour, .16) + (236,), outline=colour + (255 if current else 165,), width=max(2, line))
    bar = max(4, round(height * .05))
    if not round_ends:
        inset = max(2, line) + 1
        pen.rounded_rectangle((x0 + inset, y0 + inset + radius * .4, x0 + inset + bar, y1 - inset - radius * .4), radius=bar / 2, fill=colour + (255,))
        return inset + bar
    return 0.0
