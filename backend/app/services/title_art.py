"""Drawn backings for laid-out titles (title_design.py): a cloud bank, a torn paper strip, a band with a torn top edge,
and curling flourishes either side of the words. Drawn in code at twice the size and shrunk, so edges are smooth;
the randomness is seeded, so the same title always gets the same shapes (the preview and export share the picture).
Each returns the backing as groups of shapes (ellipses, rounded boxes, polygons, lines, in frame pixels), each group
drawn at its scale, softened, shrunk, grained and faded: `draw` paints them with Pillow, and the GPU engine paints the
same groups itself (gpu_render.swift, designBacking), so the shapes are worked out once, here.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SUPER = 2  # Drawn this much larger, then shrunk, for smooth edges.
CLOUD_COLOUR, PAPER_COLOUR, TORN_COLOUR, TEAR_COLOUR = '#8ecae6', '#f4f1ea', '#141414', '#f3efe4'
GRAIN, GRAIN_SEED = 0.025, 29  # The paper's grain: its spread (of full scale) and where its noise starts (grain_noise).


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[at:at + 2], 16) for at in (1, 3, 5))


def _canvas(width: int, height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new('RGBA', (width * SUPER, height * SUPER), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def _done(image: Image.Image, width: int, height: int, blur: float = 0) -> np.ndarray:
    if blur > 0:
        image = image.filter(ImageFilter.GaussianBlur(blur * SUPER))
    small = image.resize((width, height), Image.LANCZOS)
    return np.asarray(small, np.float32) / 255


def _rough(start: float, end: float, base: float, step: float, wobble: float, rng: np.random.Generator) -> list[tuple[float, float]]:
    """Points along a torn edge from `start` to `end` (along x), wandering about `base` by up to `wobble`."""
    count = max(2, int(abs(end - start) / max(step, 1)))
    xs = np.linspace(start, end, count + 1)
    slow = np.cumsum(rng.normal(0, wobble * 0.35, xs.size))
    slow -= np.linspace(slow[0], slow[-1], xs.size)  # Starts and ends on the base line.
    fast = rng.uniform(-wobble, wobble, xs.size) * 0.6
    return [(float(x), float(base + s + f)) for x, s, f in zip(xs, slow, fast)]


def clouds(box, size, item, unit: float) -> list[dict]:
    """A puffy cloud behind the words: bumps along its top and round ends, a flat bottom, and a light rim on top."""
    pad = 0.35 * max(20, item.size) * unit
    x0, y0, x1, y1 = box
    tall = (y1 - y0) + 2 * pad
    colour = _rgb(item.band_color or CLOUD_COLOUR)
    light = tuple(min(255, round(c + (255 - c) * 0.55)) for c in colour)
    left, right, bottom = x0 - 1.2 * pad, x1 + 1.2 * pad, y1 + pad
    rng = np.random.default_rng(11)
    bumps, x = [], left + 0.45 * tall
    while x < right - 0.45 * tall:
        bumps.append((x, y0 - 0.1 * pad + rng.uniform(-0.12, 0.12) * tall, tall * rng.uniform(0.32, 0.5)))
        x += tall * rng.uniform(0.38, 0.55)
    bumps.append((right - 0.45 * tall, y0 + 0.05 * tall, tall * 0.42))
    ends = [(left + 0.45 * tall, y0 + 0.35 * tall, 0.45 * tall), (right - 0.45 * tall, y0 + 0.35 * tall, 0.45 * tall)]
    parts = []

    def bank(shade, drop):
        for cx, cy, r in [*bumps, *ends]:
            parts.append({'kind': 'ellipse', 'box': [cx - r, cy - r + drop, cx + r, cy + r + drop], 'colour': [*shade, 255]})
        # The body starts at the same height in both, so the rim only shows along the bumps.
        # It starts high enough that every bump overlaps it: no gap shows through under a small bump.
        parts.append({'kind': 'round', 'box': [left, y0 + 0.05 * tall, right, bottom], 'radius': 0.45 * tall, 'colour': [*shade, 255]})
    bank(light, 0)  # The rim: the whole cloud in the light colour,
    bank(colour, 0.07 * tall)  # then the cloud itself a little lower, leaving light along the top.
    return [{'scale': SUPER, 'parts': parts, 'blur': 0.6 * unit, 'alpha': 0.96}]


def paper(box, size, item, unit: float) -> list[dict]:
    """A strip of paper behind the words, torn at both ends, with a little grain and a soft shadow."""
    rng = np.random.default_rng(23)
    pad = 0.35 * max(20, item.size) * unit
    x0, y0, x1, y1 = box
    left, right, top, bottom = x0 - 1.3 * pad, x1 + 1.3 * pad, y0 - pad, y1 + pad
    step, wobble = 3 * unit, 0.18 * pad
    left_edge = [(x + left, y) for y, x in _rough(top, bottom, 0, step, wobble, rng)]
    right_edge = [(x + right, y) for y, x in _rough(bottom, top, 0, step, wobble, rng)]
    shape = [[x, y] for x, y in [*left_edge, *right_edge]]
    return [{'scale': SUPER, 'parts': [{'kind': 'polygon', 'points': shape, 'offset': 3 * unit, 'colour': [0, 0, 0, 110]}], 'blur': 3 * unit},
            {'scale': SUPER, 'parts': [{'kind': 'polygon', 'points': shape, 'colour': [*_rgb(item.band_color or PAPER_COLOUR), 255]}],
             'grain': GRAIN, 'seed': GRAIN_SEED}]


def torn(box, size, item, unit: float) -> list[dict]:
    """A band across the frame from below the words up past them, its top edge torn, with pale paper fibres along the tear."""
    width, height = size
    rng = np.random.default_rng(37)
    pad = 0.35 * max(20, item.size) * unit
    x0, y0, x1, y1 = box
    # A lower third's band runs to the bottom of the frame; elsewhere it ends a little below the words.
    top, bottom = y0 - 1.3 * pad, height if item.position == 'bottom' else min(height, y1 + 1.6 * pad)
    edge = _rough(-4, width + 4, top, 4 * unit, 0.22 * pad, rng)
    fibres = [(x, y - rng.uniform(0.6, 2.4) * unit) for x, y in edge]
    return [{'scale': SUPER, 'parts': [
        {'kind': 'polygon', 'points': [[x, y] for x, y in [*fibres, (width + 4, bottom), (-4, bottom)]], 'colour': [*_rgb(TEAR_COLOUR), 255]},
        {'kind': 'polygon', 'points': [[x, y] for x, y in [*edge, (width + 4, bottom), (-4, bottom)]], 'colour': [*_rgb(item.band_color or TORN_COLOUR), 255]}]}]


def organic(box, size, item, unit: float) -> list[dict]:
    """Curling vines with leaves reaching out either side of the words, and a fine line beneath them with a diamond."""
    width, height = size
    pad = 0.35 * max(20, item.size) * unit
    x0, y0, x1, y1 = box
    colour = [*_rgb(item.subtitle_color or item.color), 255]
    stroke = max(2, round(2.2 * unit * SUPER))  # In drawn (SUPER) pixels, as Pillow takes a line's width.
    # Sized and placed by the title line, not the subtitle under it.
    title_px = max(20, item.size) * unit
    middle = min((y0 + y1) / 2, y0 + 0.62 * title_px)
    reach = min(1.5 * title_px, 0.16 * width)
    curl_at = 0.62
    parts = []
    for side in (-1, 1):
        start = x0 - 0.3 * pad if side < 0 else x1 + 0.3 * pad
        wave = lambda t: middle + 0.28 * reach * math.sin(math.pi * t * 1.6)  # noqa: E731
        points = [(start + side * reach * t, wave(t)) for t in np.linspace(0, curl_at, 50)]
        # The end curls inwards and upwards into a spiral that tightens.
        cx, cy = start + side * reach * curl_at, wave(curl_at)
        radius0 = 0.3 * reach
        centre = (cx, cy - radius0)
        for t in np.linspace(0, 1, 60):
            angle = t * 1.75 * math.pi
            radius = radius0 * (1 - 0.7 * t)
            points.append((centre[0] + side * radius * math.sin(angle), centre[1] + radius * math.cos(angle)))
        parts.append({'kind': 'line', 'points': [[float(x), float(y)] for x, y in points], 'width': stroke, 'colour': colour})
        for at, tilt in ((10, -1), (22, 1), (34, -1)):
            px, py = points[at]
            leaf = 0.16 * reach
            lx, ly = px + side * leaf * 0.15, py + tilt * leaf * 0.55
            parts.append({'kind': 'ellipse', 'box': [float(v) for v in (lx - leaf * 0.5, ly - leaf * 0.24, lx + leaf * 0.5, ly + leaf * 0.24)], 'colour': colour})
    line_y = y1 + 0.55 * pad
    parts.append({'kind': 'line', 'points': [[x0 + 0.4 * pad, line_y], [x1 - 0.4 * pad, line_y]], 'width': max(1, stroke // 2), 'colour': colour})
    diamond = 0.28 * pad
    mx = (x0 + x1) / 2
    parts.append({'kind': 'polygon', 'points': [[mx, line_y - diamond], [mx + diamond, line_y], [mx, line_y + diamond], [mx - diamond, line_y]], 'colour': colour})
    return [{'scale': SUPER, 'parts': parts}]


def _fract(x: np.ndarray) -> np.ndarray:
    return x - np.floor(x)


def _hash(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    q = [_fract(v * np.float32(0.1031)) for v in (x, y, x)]
    mixed = q[0] * (q[1] + np.float32(33.33)) + q[1] * (q[2] + np.float32(33.33)) + q[2] * (q[0] + np.float32(33.33))
    q = [v + mixed for v in q]
    return _fract((q[0] + q[1]) * q[2])


def grain_noise(width: int, height: int, spread: float, seed: float) -> np.ndarray:
    """The paper's grain, the frame's size: a normal spread made from each pixel's place (a hash, Box-Muller), the same
    sums as the GPU engine's designGrain in float32, so the preview's paper and the export's carry the same grain."""
    x = np.arange(width, dtype=np.float32)[None, :] + np.float32(0.5)
    y = np.float32(height) - np.arange(height, dtype=np.float32)[:, None] - np.float32(0.5)  # The engine's rows run up.
    x, y = np.broadcast_to(x, (height, width)), np.broadcast_to(y, (height, width))
    seed = np.float32(seed)
    u = np.maximum(_hash(x + seed, y + np.float32(0.37) * seed), np.float32(1e-7))
    v = _hash(y + (np.float32(13.1) + seed), x + np.float32(7.7))
    return (np.float32(spread) * np.sqrt(np.float32(-2) * np.log(u)) * np.cos(np.float32(6.2831853) * v)).astype(np.float32)


def draw(groups: list[dict], size: tuple[int, int]) -> np.ndarray:
    """A backing's groups drawn on the CPU (the preview's picture, and the export's when the GPU is off): each group's
    parts with Pillow at its scale, softened, shrunk, grained and faded, the groups laid bottom to top. The GPU engine
    draws the same groups itself (gpu_render.swift, designBacking)."""
    width, height = size
    out = None
    for group in groups:
        scale = group.get('scale', 1)
        if scale == 1:
            # Bars: whole pixels, worked out per column as the engine does (designRamp, designRect).
            layer = None
            xs = np.arange(width, dtype=np.float32) + 0.5
            for part in group['parts']:
                x0, y0, x1, y1 = (int(v) for v in part['box'])
                piece = np.zeros((height, width, 4), np.float32)
                piece[y0:y1, x0:x1, :3] = np.array([c / 255 for c in part['colour'][:3]], np.float32)
                if part['kind'] == 'ramp':
                    alpha = part['opacity'] * np.clip(1 - (xs - part['solid']) / part['fade'], 0, 1)
                    piece[y0:y1, :, 3] = alpha[None, :]
                    piece[y0:y1, :x0, 3] = piece[y0:y1, x1:, 3] = 0
                else:
                    piece[y0:y1, x0:x1, 3] = part['opacity']
                layer = piece if layer is None else _over(piece, layer)
        else:
            image, ink = _canvas(width, height)
            for part in group['parts']:
                fill = tuple(int(c) for c in part['colour'])
                if part['kind'] == 'ellipse':
                    ink.ellipse([v * scale for v in part['box']], fill=fill)
                elif part['kind'] == 'round':
                    ink.rounded_rectangle([v * scale for v in part['box']], radius=part['radius'] * scale, fill=fill)
                elif part['kind'] == 'polygon':
                    shift = part.get('offset', 0) * scale
                    ink.polygon([(x * scale + shift, y * scale + shift) for x, y in part['points']], fill=fill)
                elif part['kind'] == 'line':
                    ink.line([(x * scale, y * scale) for x, y in part['points']], fill=fill, width=int(part['width']), joint='curve')
            layer = _done(image, width, height, blur=group.get('blur', 0))
            if group.get('grain'):
                grain = grain_noise(width, height, group['grain'], group['seed'])[..., None]
                layer[..., :3] = np.clip(layer[..., :3] + grain, 0, 1)
            if group.get('alpha', 1) != 1:
                layer[..., 3] *= group['alpha']
        out = layer if out is None else _over(layer, out)
    return np.zeros((height, width, 4), np.float32) if out is None else out


def _over(top: np.ndarray, under: np.ndarray) -> np.ndarray:
    a, b = top[..., 3:4], under[..., 3:4]
    alpha = a + b * (1 - a)
    rgb = np.where(alpha > 1e-6, (top[..., :3] * a + under[..., :3] * b * (1 - a)) / np.maximum(alpha, 1e-6), 0)
    return np.concatenate([rgb, alpha], -1)


ART = {'clouds': clouds, 'paper': paper, 'torn': torn, 'organic': organic}
