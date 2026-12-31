"""Strokes and icons drawn as shapes, on the GPU: arrows (straight and curved), circles, boxes, callouts, spotlights,
glow outlines and line icons, still or written on (the reveal entrance).

Each state of the graphic is a short list of layers, laid bottom to top, each one of:
  0 lines   polylines `half` wide either side, with round ends and joins (a capsule round every segment),
  1 disc    a filled circle,
  2 hole    the whole frame bar an ellipse (a spotlight's shade, softened afterwards),
  3 panel   a filled rounded rectangle,
  4 ring    a circle's outline,
  5 filled  a filled polygon, its edges given as segments (hand-drawn marks and birds, doodle_graphics).
Every pixel's cover is worked out from its centre's distance to the shape (one pixel of soft edge), so there is no
picture to draw: the engine runs the same sums in a Metal compute kernel (gpu_render.swift, strokeSource and strokePicture) and the CPU
picture (the preview, the ffmpeg export) runs them here in NumPy. A callout's words are libass's masks (as titles'
are), coloured and laid by the engine (assLaid) and faded in, and composed the same way for the CPU picture. Over the laid layers: neon's and a glow outline's glow and an
icon's clean shadow, both sides softening as Pillow's GaussianBlur does (boxGaussian), and on a board the chalk and the
board itself (sprite_parts.board_post)."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from app.services.timeline_schema import Format, Text

KINDS = ('arrow-straight', 'arrow-curved', 'circle', 'box', 'callout', 'spotlight', 'outline', 'icon', 'doodle', 'birds')


def handles(item: Text) -> bool:
    return bool(item.graphic and item.graphic.kind in KINDS)


def _rgba(colour) -> list[float]:
    return [colour[0] / 255, colour[1] / 255, colour[2] / 255, (colour[3] if len(colour) > 3 else 255) / 255]


class _Ink:
    """A state's layers, as the engine reads them: 16 numbers each (kind, first segment, segments, half or radius;
    colour 0-1 straight; the box it can touch; the shape's numbers), and the segments [ax, ay, bx, by] in pixels."""

    def __init__(self, fmt: Format):
        self.fmt = fmt
        self.layers: list[list[float]] = []
        self.segments: list[list[float]] = []

    def lines(self, polylines, half: float, colour) -> None:
        first = len(self.segments)
        for points in polylines:
            if len(points) == 1:
                points = [points[0], points[0]]
            for a, b in zip(points, points[1:]):
                self.segments.append([float(a[0]), float(a[1]), float(b[0]), float(b[1])])
        count = len(self.segments) - first
        if not count:
            return
        found = np.asarray(self.segments[first:])
        reach = half + 1
        box = [found[:, [0, 2]].min() - reach, found[:, [1, 3]].min() - reach, found[:, [0, 2]].max() + reach, found[:, [1, 3]].max() + reach]
        self.layers.append([0, first, count, half, *_rgba(colour), *box, 0, 0, 0, 0])

    def polygon(self, points, colour) -> None:
        self.lines([[*points, points[0]]], 0, colour)
        self.layers[-1][0] = 5

    def disc(self, cx, cy, radius, colour) -> None:
        self.layers.append([1, 0, 0, 0, *_rgba(colour), cx - radius - 1, cy - radius - 1, cx + radius + 1, cy + radius + 1, cx, cy, radius, 0])

    def ring(self, cx, cy, radius, half, colour) -> None:
        reach = radius + half + 1
        self.layers.append([4, 0, 0, half, *_rgba(colour), cx - reach, cy - reach, cx + reach, cy + reach, cx, cy, radius, 0])

    def panel(self, x0, y0, x1, y1, radius, colour) -> None:
        self.layers.append([3, 0, 0, radius, *_rgba(colour), x0 - 1, y0 - 1, x1 + 1, y1 + 1, x0, y0, x1, y1])


def _written(points, share: float):
    """The polyline as far as the pen has gone (a share of its length), the last segment cut where it stops."""
    if share >= 1 or len(points) < 2:
        return list(points)
    if share <= 0:
        return []
    lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])]
    left = sum(lengths) * share
    out = [points[0]]
    for a, b, length in zip(points, points[1:], lengths):
        if left >= length:
            out.append(b)
            left -= length
            continue
        if left > 1e-6 and length:
            q = left / length
            out.append((a[0] + (b[0] - a[0]) * q, a[1] + (b[1] - a[1]) * q))
        break
    return out


def _ellipse(cx, cy, rx, ry, count):
    return [(cx + rx * math.cos(-math.pi / 2 + 2 * math.pi * n / count), cy + ry * math.sin(-math.pi / 2 + 2 * math.pi * n / count)) for n in range(count + 1)]


_LABEL_FONTS = {'Inter-Bold.ttf': 'Inter', 'Arima-Bold.ttf': 'Arima'}


@lru_cache(maxsize=None)
def _em(name: str) -> float:
    """libass sizes a font by its whole line (winAscent + winDescent), Pillow by its em: the size libass needs for the
    same letters as a Pillow font of 1 pixel."""
    from fontTools.ttLib import TTFont
    font = TTFont(str(Path(__file__).parents[1] / 'assets' / 'fonts' / name), lazy=True)
    return (font['OS/2'].usWinAscent + font['OS/2'].usWinDescent) / font['head'].unitsPerEm


@lru_cache(maxsize=64)
def _drawn_words(text: str, name: str, size: int, ink: tuple[int, int, int], width: int, height: int):
    """The words as libass draws them (ass_masks.masks), with their ink's box: masks laid by the engine (assLaid) and
    composed the same way for the CPU picture, so no picture of them is drawn."""
    from app.services import ass_masks
    from app.services.timeline_service import ass_text, fonts_dir
    room = (width * 3, height * 2)  # Room enough that libass clips nothing.
    script = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {room[0]}
PlayResY: {room[1]}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: W,{_LABEL_FONTS[name]},{round(size * _em(name), 2)},&H00{ink[2]:02X}{ink[1]:02X}{ink[0]:02X},&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:10.00,W,,0,0,0,,{{\\pos({size},{size})}}{ass_text(text or ' ')}
"""
    found = ass_masks.masks(script, fonts_dir(), room)
    boxes = []
    for mask, _, x, y in found:
        rows, cols = np.nonzero(mask)
        if rows.size:
            boxes.append((int(x + cols.min()), int(y + rows.min()), int(x + cols.max()) + 1, int(y + rows.max()) + 1))
    if not boxes:
        return [], (0, 0, 0, 0)
    return list(found), (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _label(item: Text, fmt: Format, b):
    """A callout's label: its backing box, padding and colour, and its words as libass's masks placed in the box
    ((mask, colour, x, y) each, ink at the box's padding)."""
    from app.services.explainer_graphics import _tamil
    name = 'Arima-Bold.ttf' if _tamil(item.text) else 'Inter-Bold.ttf'
    size = max(16, round(item.size * fmt.height / 1080))
    padding = max(8, round(fmt.height * .012))
    documentary = item.graphic.style == 'documentary'
    ink = (20, 20, 20) if documentary else (255, 255, 255)
    found, ink_box = _drawn_words(item.text or ' ', name, size, ink, fmt.width, fmt.height)
    tw, th = ink_box[2] - ink_box[0], ink_box[3] - ink_box[1]
    # Prefer the right of the pointer, flip to the left at the edge, and clamp vertically.
    right_side = b[0] + tw + padding * 2 <= fmt.width - padding
    x0 = b[0] - padding if right_side else b[0] - tw - padding
    y0 = min(fmt.height - th - padding * 3, max(padding, b[1] - th - padding * 2))
    box = (x0, y0, x0 + tw + padding * 2, y0 + th + padding * 2)
    dx, dy = x0 + padding - ink_box[0], y0 + padding - ink_box[1]
    words = [(mask, colour, int(x + dx), int(y + dy)) for mask, colour, x, y in found]
    backing = (245, 193, 27, 245) if documentary else (15, 15, 18, 232)
    return box, padding, backing, words


def _words_picture(words, fmt: Format) -> np.ndarray:
    """The placed words composed as ffmpeg's ass filter lays them on a clear frame (ass_masks.compose): premultiplied
    already (each channel moved from 0 towards its colour by the cover), as the engine's assLaid gives them."""
    from app.services import ass_masks
    return ass_masks.compose(words, (fmt.width, fmt.height)).astype(np.float64) / 255


def state(item: Text, fmt: Format, progress: float) -> dict:
    """One state's layers and segments, a spotlight's hole and shade, and how far a callout's label has come in."""
    graphic = item.graphic
    progress = min(1, max(0, progress))
    ink = _Ink(fmt)
    found = {'hole': None, 'shade': 0.0, 'label': 0.0}
    if graphic.kind in ('icon', 'doodle', 'birds'):
        if graphic.kind == 'icon':
            _icon(item, fmt, progress, ink)
        else:
            from app.services.doodle_graphics import lay
            lay(item, fmt, progress, ink)
        found.update(layers=[v for layer in ink.layers for v in layer], segments=[v for s in ink.segments for v in s])
        return found
    from app.services.explainer_graphics import _wobble
    value = item.color.lstrip('#')
    colour = tuple(int(value[index:index + 2], 16) for index in (0, 2, 4)) + (255,)
    width = max(2, round(graphic.line_width * fmt.height))
    half = width / 2
    hand = graphic.style == 'hand-drawn'
    a = (round(graphic.from_[0] * fmt.width), round(graphic.from_[1] * fmt.height))
    b = (round(graphic.to[0] * fmt.width), round(graphic.to[1] * fmt.height))

    def stroke(points, share=progress):
        # The hand's wobble is the stroke's own, kept still while it is written on.
        points = _wobble(points, max(1.2, width * .32)) if hand else points
        shown = _written(points, share)
        if len(shown) >= 2:
            ink.lines([shown], half, colour)
        return shown

    kind = graphic.kind
    if kind.startswith('arrow'):
        if kind == 'arrow-curved':
            control = ((a[0] + b[0]) / 2, min(a[1], b[1]) - abs(b[0] - a[0]) * .22)
            points = [((1-q)**2*a[0] + 2*(1-q)*q*control[0] + q*q*b[0], (1-q)**2*a[1] + 2*(1-q)*q*control[1] + q*q*b[1]) for q in (n / 48 for n in range(49))]
        else:
            points = [a, b]
        shown = stroke(points)
        if len(shown) >= 2 and progress > .04:
            tip, before = shown[-1], shown[-2]
            angle = math.atan2(tip[1] - before[1], tip[0] - before[0]); head = max(width * 4, round(fmt.height * .035))
            left = (tip[0] - head * math.cos(angle - .55), tip[1] - head * math.sin(angle - .55))
            right = (tip[0] - head * math.cos(angle + .55), tip[1] - head * math.sin(angle + .55))
            ink.lines([_wobble([left, tip, right], max(1, width * .2)) if hand else [left, tip, right]], half, colour)
    elif kind == 'circle':
        half_w, half_h = graphic.width * fmt.width / 2, graphic.height * fmt.height / 2
        if hand:
            stroke(_ellipse(b[0], b[1], half_w, half_h, 80))
        else:  # Inside its box, as Pillow's arc is drawn.
            stroke(_ellipse(b[0], b[1], max(1, half_w - half), max(1, half_h - half), 96))
    elif kind == 'box':
        half_w, half_h = graphic.width * fmt.width / 2, graphic.height * fmt.height / 2
        left, top, right, bottom = b[0]-half_w, b[1]-half_h, b[0]+half_w, b[1]+half_h
        radius = max(width * 2, round(fmt.height * .025))
        points = []  # A sampled rounded rectangle, so the stroke travels round it.
        for cx, cy, start in ((left+radius, top+radius, math.pi), (right-radius, top+radius, -math.pi/2), (right-radius, bottom-radius, 0), (left+radius, bottom-radius, math.pi/2)):
            points += [(cx + radius*math.cos(start + math.pi*n/2/12), cy + radius*math.sin(start + math.pi*n/2/12)) for n in range(13)]
        points.append(points[0])
        stroke(points)
    elif kind == 'spotlight':
        # The rest of the frame darkens while the light closes in on the spot; styles other than clean add a ring.
        grow = 1 + .6 * (1 - progress)
        half_w, half_h = graphic.width * fmt.width / 2 * grow, graphic.height * fmt.height / 2 * grow
        found.update(hole=[b[0], b[1], half_w, half_h], shade=graphic.dim * progress)
        if graphic.style != 'clean':
            stroke(_ellipse(b[0], b[1], half_w, half_h, 80))
    elif kind == 'outline':
        points = [(x * fmt.width, y * fmt.height) for x, y in graphic.shape or []]
        if points:
            stroke(points + points[:1])
    else:  # A callout: the pointer drawn, then its label coming in.
        stroke([a, b], min(1, progress / .68))
        if progress > .58:
            opacity = min(1, (progress - .58) / .42)
            box, padding, backing, _ = _label(item, fmt, b)
            ink.panel(*box, padding, backing[:3] + (backing[3] * opacity,))
            found['label'] = opacity
    found.update(layers=[v for layer in ink.layers for v in layer], segments=[v for s in ink.segments for v in s])
    return found


def _icon(item: Text, fmt: Format, progress: float, ink: _Ink) -> None:
    """A line icon in its box, its shapes written on one after another (icon_graphics._draw_icon, laid out at twice the
    size as it was and halved)."""
    from app.services.chart_graphics import _frame
    from app.services.icon_graphics import TECH, paths, tech_paths
    big = Format(width=fmt.width * 2, height=fmt.height * 2, fps=fmt.fps)
    graphic, _, _, (left, top, right, bottom), panel, main, accent = _frame(item, big)
    if panel:
        ink.panel(left / 2, top / 2, (right + 1) / 2, (bottom + 1) / 2, max(5, (bottom - top) // 24) / 2, panel)
    size = min(right - left, bottom - top); x = (left + right - size) / 2; y = (top + bottom - size) / 2
    if graphic.icon_badge:
        ring = max(2, round(size * .025))
        radius = size * .48 / 2
        ink.disc((x + size / 2) / 2, (y + size / 2) / 2, radius, panel or (24, 27, 32, 220))
        ink.ring((x + size / 2) / 2, (y + size / 2) / 2, radius - ring / 4, ring / 4, accent if graphic.style in ('documentary', 'bold-colour') else main)
    stroke = max(3, round(size * .065))
    shapes = tech_paths(graphic.icon) if graphic.icon in TECH else paths(graphic.icon)
    for index, shape in enumerate(shapes):
        q = max(0, min(1, progress * len(shapes) - index))
        if q <= 0:
            continue
        shown = _written([((x + u * size) / 2, (y + v * size) / 2) for u, v in shape], q)
        if shown:
            ink.lines([shown], stroke / 4, main)


def post(item: Text, fmt: Format) -> dict:
    """What lies over every state: glows, the clean icon's shadow, a spotlight's softening, the board."""
    graphic = item.graphic
    width = max(2, round(graphic.line_width * fmt.height))
    found: dict = {}
    if graphic.kind != 'icon' and (graphic.style == 'neon' or graphic.kind == 'outline'):
        found['glow'] = [max(3, width * 1.6)] + ([max(6, width * 3.5)] if graphic.kind == 'outline' else [])
    if graphic.kind == 'icon' and graphic.style == 'clean':
        found['shadow'] = [max(1, fmt.height * .0018), max(2, fmt.height * .006)]
    if graphic.kind == 'spotlight':
        found['hole_blur'] = max(2, fmt.height * .03)
    return found


def _cover(layer, segments, shape) -> np.ndarray:
    """One layer's cover, as the engine's kernel works it out: from each pixel centre's distance to the shape."""
    height, width = shape
    kind, first, count, half = layer[:4]
    x0, y0, x1, y1 = layer[8:12]
    v = layer[12:16]
    if kind == 2:
        ys, xs = np.mgrid[:height, :width].astype(np.float64) + .5
        q = ((xs - v[0]) / v[2]) ** 2 + ((ys - v[1]) / v[3]) ** 2
        return (q > 1).astype(np.float64)
    out = np.zeros(shape)
    # Pixel centres inside the layer's box: p - .5 within [x0, x1].
    c0, r0 = max(0, math.ceil(x0 - .5)), max(0, math.ceil(y0 - .5))
    c1, r1 = min(width, math.floor(x1 - .5) + 1), min(height, math.floor(y1 - .5) + 1)
    if c1 <= c0 or r1 <= r0:
        return out
    ys, xs = np.mgrid[r0:r1, c0:c1].astype(np.float64) + .5
    if kind == 0:
        d = np.full(xs.shape, 1e9)
        for ax, ay, bx, by in segments[int(first):int(first + count)]:
            ex, ey = bx - ax, by - ay
            t = np.clip(((xs - ax) * ex + (ys - ay) * ey) / max(ex * ex + ey * ey, 1e-12), 0, 1)
            d = np.minimum(d, np.hypot(xs - ax - ex * t, ys - ay - ey * t))
        cover = half + .5 - d
    elif kind == 1:
        cover = v[2] + .5 - np.hypot(xs - v[0], ys - v[1])
    elif kind == 3:
        cx, cy = (v[0] + v[2]) / 2, (v[1] + v[3]) / 2
        ex, ey = (v[2] - v[0]) / 2 - half, (v[3] - v[1]) / 2 - half
        qx, qy = np.abs(xs - cx) - ex, np.abs(ys - cy) - ey
        d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - half
        cover = .5 - d
    elif kind == 5:
        d, inside = np.full(xs.shape, 1e9), np.zeros(xs.shape, bool)
        for ax, ay, bx, by in segments[int(first):int(first + count)]:
            ex, ey = bx - ax, by - ay
            t = np.clip(((xs - ax) * ex + (ys - ay) * ey) / max(ex * ex + ey * ey, 1e-12), 0, 1)
            d = np.minimum(d, np.hypot(xs - ax - ex * t, ys - ay - ey * t))
            if ay != by:
                inside ^= ((ay > ys) != (by > ys)) & (xs < ex * (ys - ay) / ey + ax)
        cover = .5 + np.where(inside, d, -d)
    else:
        cover = half + .5 - np.abs(np.hypot(xs - v[0], ys - v[1]) - v[2])
    out[r0:r1, c0:c1] = np.clip(cover, 0, 1)
    return out


def laid(layers, segments, shape) -> np.ndarray:
    """The layers laid bottom to top, premultiplied, 0-1."""
    canvas = np.zeros((*shape, 4))
    segments = [segments[i:i + 4] for i in range(0, len(segments), 4)]
    for n in range(0, len(layers), 16):
        layer = layers[n:n + 16]
        r, g, b, a = layer[4:8]
        cover = _cover(layer, segments, shape)[..., None] * a
        canvas = np.concatenate([cover * [r, g, b], cover], axis=2) + canvas * (1 - cover)
    return canvas


def _blurred(canvas: np.ndarray, radius: float) -> np.ndarray:
    """Pillow's GaussianBlur on the premultiplied picture (what boxGaussian does on the GPU)."""
    image = Image.fromarray(np.clip(canvas * 255 + .5, 0, 255).astype(np.uint8), 'RGBa')
    return np.asarray(image.filter(ImageFilter.GaussianBlur(radius)), np.float64) / 255


def picture(item: Text, fmt: Format, progress: float) -> Image.Image:
    """The CPU picture of one state: the same layers and finish the engine lays."""
    from app.services.explainer_graphics import _clocked
    item = _clocked(item)
    shape = (fmt.height, fmt.width)
    found = state(item, fmt, progress)
    finish = post(item, fmt)
    canvas = np.zeros((*shape, 4))
    if found['hole'] is not None and found['shade'] > 0:
        hole = _cover([2, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, *found['hole']], [], shape)
        soft = np.asarray(Image.fromarray(np.clip(hole * 255 + .5, 0, 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(finish['hole_blur'])), np.float64) / 255
        canvas[..., 3] = soft * found['shade']
    ink = laid(found['layers'], found['segments'], shape)
    canvas = ink + canvas * (1 - ink[..., 3:])
    if found['label'] > 0:
        _, _, _, words = _label(item, fmt, (round(item.graphic.to[0] * fmt.width), round(item.graphic.to[1] * fmt.height)))
        top = _words_picture(words, fmt) * found['label']
        canvas = top + canvas * (1 - top[..., 3:])
    for radius in finish.get('glow', []):
        canvas = canvas + _blurred(canvas, radius) * (1 - canvas[..., 3:])
    image = Image.fromarray(np.clip(canvas * 255 + .5, 0, 255).astype(np.uint8), 'RGBa').convert('RGBA')
    if finish.get('shadow'):
        from app.services.chart_graphics import shadowed
        image = shadowed(image, fmt)
    from app.services.board_graphics import STYLES, lay
    if item.graphic.style in STYLES:
        from app.services.chart_graphics import panel_box
        image = lay(image, item.graphic.style, panel_box(item, fmt))
    return image


def plan(item: Text, fmt: Format, fps: int, total: int, folder, prefix: str) -> tuple[dict, list[int]]:
    """The engine's graphic: per state shown, its layers and segments (no pictures), and the finish; a callout's
    words as libass's masks. Returns it and, per frame, which state shows."""
    from app.services.explainer_graphics import _clocked, state_at, state_count
    item_clocked = _clocked(item)
    count = state_count(item, fps)
    by_frame = [state_at(item, number / fps, fps) for number in range(total)]
    wanted = sorted(set(by_frame))
    states = [state(item_clocked, fmt, s / max(1, count - 1)) for s in wanted]
    found = {'states': states, **post(item_clocked, fmt)}
    if any(s['label'] > 0 for s in states):
        _, _, _, words = _label(item_clocked, fmt, (round(item.graphic.to[0] * fmt.width), round(item.graphic.to[1] * fmt.height)))
        if words:
            # libass's masks themselves, coloured and laid by the engine (assLaid), as titles are.
            from app.services.gpu_render import ass_plan
            found['words'] = ass_plan(words, Path(folder), f'{prefix}-words')
    from app.services.board_graphics import STYLES
    if item.graphic.style in STYLES:
        from app.services.sprite_parts import board_post
        found.update(board_post(item_clocked, fmt, folder, prefix))
    return found, [wanted.index(s) for s in by_frame]
