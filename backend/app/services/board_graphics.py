"""Graphics on a board, for teaching: a chalkboard or a whiteboard behind a step list or a diagram, the words in
handwriting (Kavivanar: Tamil and Latin), chalk strokes with a grainy edge, and lines written on as a pen writes.

Explainer graphics draw their ink as usual (chart_graphics._frame gives board colours and skips the panel; _font gives
the handwriting while a board graphic is drawn); explainer_graphics.render then lays the ink on the board here. The
board and the chalk grain are fixed per frame size, so the states never flicker."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

STYLES = ('chalkboard', 'whiteboard', 'warm-paper')
WRITE_SECONDS = 0.9  # How long a line takes to be written on the board (a step list's build).
HANDWRITING = 'Kavivanar-Regular.ttf'
INK = {'warm-paper': ((64, 46, 34, 255), (157, 66, 39, 255)), 'chalkboard': ((238, 238, 228, 255), (247, 214, 102, 255)), 'whiteboard': ((28, 48, 104, 255), (204, 46, 46, 255))}
_on_board: ContextVar[bool] = ContextVar('on_board', default=False)


def handwriting() -> bool:
    return _on_board.get()


@contextmanager
def drawing_on_board(style: str):
    token = _on_board.set(style in STYLES)
    try:
        yield
    finally:
        _on_board.reset(token)


@lru_cache(maxsize=4)
def _grain(width: int, height: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).random((height, width), dtype=np.float32)


@lru_cache(maxsize=6)
def surface(style: str, width: int, height: int, box: tuple[int, int, int, int]) -> Image.Image:
    """The board within `box` (left, top, right, bottom): the surface, a little texture, and its frame."""
    left, top, right, bottom = box
    image = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    w, h = right - left, bottom - top
    frame = max(6, round(height * 0.018))
    noise = _grain(w, h, 7)
    if style == 'chalkboard':
        base = np.array([34, 54, 45], np.float32)
        body = base + (noise[..., None] - 0.5) * 10
        # Old chalk wiped across the board: faint, wide, lighter streaks.
        streaks = Image.new('L', (w, h), 0)
        pen = ImageDraw.Draw(streaks)
        rng = np.random.default_rng(11)
        for _ in range(6):
            y = int(rng.uniform(0.1, 0.9) * h)
            pen.line((int(rng.uniform(0, .3) * w), y, int(rng.uniform(.6, 1) * w), y + int(rng.uniform(-.05, .05) * h)), fill=int(rng.uniform(14, 26)), width=max(8, h // 14))
        streaks = np.asarray(streaks.filter(ImageFilter.GaussianBlur(max(6, h // 30))), np.float32)
        body += streaks[..., None] * 0.6
        frame_colour = (122, 84, 52, 255)
    elif style == 'warm-paper':
        body = np.array([249, 236, 208], np.float32) + (noise[..., None] - .5) * 6
        frame_colour = (202, 174, 132, 255)
    else:
        base = np.array([245, 245, 241], np.float32)
        body = base + (noise[..., None] - 0.5) * 4
        frame_colour = (196, 200, 206, 255)
    board = Image.fromarray(np.dstack([np.clip(body, 0, 255), np.full((h, w), 255, np.float32)]).astype(np.uint8), 'RGBA')
    image.paste(board, (left, top))
    pen = ImageDraw.Draw(image)
    pen.rectangle((left - frame, top - frame, right + frame, bottom + frame), outline=frame_colour, width=frame)
    shade = tuple(max(0, c - 34) for c in frame_colour[:3]) + (255,)
    pen.line((left - frame, bottom + frame, right + frame, bottom + frame), fill=shade, width=max(2, frame // 3))
    if style == 'whiteboard':  # The marker tray.
        pen.rounded_rectangle((left + w * .3, bottom + frame, left + w * .7, bottom + frame * 2.2), radius=frame // 2, fill=frame_colour)
    return image


def lay(ink: Image.Image, style: str, box: tuple[int, int, int, int]) -> Image.Image:
    """The ink on the board: chalk strokes break up a little (a fixed grain, so nothing flickers between states)."""
    if style == 'chalkboard':
        grain = _grain(ink.width, ink.height, 3)
        alpha = np.asarray(ink.getchannel('A'), np.float32) * (0.62 + 0.38 * (grain > 0.18))
        ink = ink.copy()
        ink.putalpha(Image.fromarray(np.clip(alpha, 0, 255).astype(np.uint8)))
    board = surface(style, ink.width, ink.height, box).copy()
    board.alpha_composite(ink)
    return board


def write_mask(layer: Image.Image, x0: float, x1: float, share: float, soft: float) -> None:
    """Writing on: only what the pen has reached so far (from x0 towards x1) shows, with a soft edge."""
    if share >= 1:
        return
    edge = x0 + (x1 - x0) * share
    xs = np.arange(layer.width, dtype=np.float32)
    ramp = np.clip((edge - xs) / max(1.0, soft), 0, 1)
    alpha = np.asarray(layer.getchannel('A'), np.float32) * ramp[None, :]
    layer.putalpha(Image.fromarray(alpha.astype(np.uint8)))


def pen(image: Image.Image, style: str, tip: tuple[float, float], height: int) -> None:
    """The chalk stick or marker at the point being written, leaning back to the right as a hand holds it."""
    if style not in ('whiteboard', 'chalkboard'):
        return
    size = max(10, height * 0.055)
    layer = Image.new('RGBA', image.size)
    draw = ImageDraw.Draw(layer)
    x, y = tip
    lean = (size * 0.55, size * 0.95)  # From the tip back to the end held in the hand.
    end = (x + lean[0], y - lean[1])
    girth = size * (0.2 if style == 'chalkboard' else 0.26)
    nx, ny = lean[1] / (lean[0] ** 2 + lean[1] ** 2) ** .5 * girth, lean[0] / (lean[0] ** 2 + lean[1] ** 2) ** .5 * girth
    body = [(x + nx * .5, y + ny * .5), (end[0] + nx, end[1] + ny), (end[0] - nx, end[1] - ny), (x - nx * .5, y - ny * .5)]
    if style == 'chalkboard':
        draw.polygon(body, fill=(246, 244, 236, 255))
        draw.line([body[1], body[2]], fill=(214, 210, 200, 255), width=max(1, round(girth * .4)))
    else:
        cap = (x + lean[0] * .28, y - lean[1] * .28)
        draw.polygon(body, fill=(36, 40, 52, 255))
        draw.polygon([(x, y), (cap[0] + nx * .7, cap[1] + ny * .7), (cap[0] - nx * .7, cap[1] - ny * .7)], fill=INK[style][0])
    # A soft shadow below and to the right, so it reads as held above the board.
    shadow = layer.getchannel('A').filter(ImageFilter.GaussianBlur(max(2, size * .08))).point(lambda v: v * 0.35)
    dark = Image.new('RGBA', image.size, (0, 0, 0, 0))
    dark.putalpha(shadow)
    image.alpha_composite(dark, (round(size * .12), round(size * .18)))
    image.alpha_composite(layer)
