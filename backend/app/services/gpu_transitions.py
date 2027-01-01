"""The transitions that move pixels, planned for the GPU engine (gpu_render.swift's `movedTransition`).

The ffmpeg export builds these from xfade (wipe, slide, zoom, circle open and close; animation.xfade_name) and from
moving_transitions.py (spin, doorway, puzzle, mosaic, ripple, cube, swap, page turn). Here the same moves are written
per frame as numbers for the engine:

- `ops`: pieces laid in order over a clear frame. Each piece is the clip before (0) or this clip (1), a rectangle of
  it [x, y, w, h], the four places its corners land (top left, top right, bottom left, bottom right; a perspective
  when they are not a rectangle), the columns and rows it may show in [x0, x1, y0, y1], and a paper tint (the page
  turn's back: value · show + add). All in frame pixels from the top left, with ffmpeg's own integer steps (overlay's
  truncated positions, scale's even sizes) so the pieces land on the same pixels.
- `shatter`: the shards and where each is (shatter.plan), drawn in 3D over the new clip.
- `portal`: a ring of sparks opens onto the new clip and the camera flies through it. How it looks is one file shared with
  the preview (frontend/src/editor/portal.glsl), so only its colour, side and length are said here. `dream` (the picture
  sways and melts into the next) is another such file, dream.glsl, drawn by the same passes without sparks.
- zoom, circle open and close and ripple are drawn per pixel by kernels with xfade's and displace's own maths;
  `shape` carries what they need.

Frame k of n is q = k/n through the transition, xfade's progress p = 1 − q (1 shows the clip before).
"""
from __future__ import annotations

import math
from pathlib import Path

from app.services import shatter
from app.services.moving_transitions import (DOOR_BACK, MOSAIC_COLS, MOSAIC_ROWS, MOSAIC_STAGGER, MOSAIC_STEP, PAPER, PAPER_SHOW,
                                             PUZZLE_COLS, PUZZLE_ROWS, PUZZLE_STAGGER, RIPPLE_AMP, RIPPLE_SPEED, RIPPLE_WAVES,
                                             SPIN_TURNS, card_corners)

KINDS = ('wipe', 'slide', 'zoom', 'circle-open', 'circle-close', 'spin-in', 'spin-out', 'doorway', 'puzzle-left', 'puzzle-right',
         'mosaic', 'ripple', 'cube', 'swap', 'page-curl-left', 'page-curl-right', 'shatter', 'portal', 'dream')
KERNELS = ('zoom', 'circle-open', 'circle-close', 'ripple')
OLD, NEW = 0, 1
PORTAL_LOOK = Path(__file__).resolve().parents[3] / 'frontend' / 'src' / 'editor' / 'portal.glsl'
PORTAL_COLOR, PORTAL_SPARKS = '#ff8a24', 2600  # Fire unless another colour is chosen. As portal.ts.
DREAM_LOOK, DREAM_COLOR = PORTAL_LOOK.with_name('dream.glsl'), '#ffe6b8'


def _even(size: float) -> int:
    """scale's w='max(2,trunc(size/2)*2)'."""
    return max(2, math.trunc(size / 2) * 2)


def _op(source: int, corners, crop=None, clip=None, tint=(1.0, 0.0), width: int = 0, height: int = 0) -> list[float]:
    cx, cy, cw, ch = crop or (0, 0, width, height)
    x0, x1, y0, y1 = clip or (-1e6, 1e6, -1e6, 1e6)
    return [source, cx, cy, cw, ch, *[round(v, 4) for point in corners for v in point], x0, x1, y0, y1, round(tint[0], 6), round(tint[1], 6)]


def _rect(x: float, y: float, w: float, h: float):
    return [(x, y), (x + w, y), (x, y + h), (x + w, y + h)]


class _Frame:
    def __init__(self, width: int, height: int):
        self.width, self.height, self.ops = width, height, []

    def lay(self, source: int, x: float = 0, y: float = 0, w: float | None = None, h: float | None = None, crop=None, clip=None, corners=None, tint=(1.0, 0.0)):
        """A piece of `source` (its `crop`, the whole frame when none) laid at x, y at w × h, or onto `corners`."""
        if corners is None:
            cw, ch = (crop[2], crop[3]) if crop else (self.width, self.height)
            corners = _rect(x, y, cw if w is None else w, ch if h is None else h)
        self.ops.append(_op(source, corners, crop, clip, tint, self.width, self.height))


def _wipe(f: _Frame, p: float, direction: str) -> None:
    W, H = f.width, f.height
    # xfade wipe<direction>: the new clip shows past z (x > z or y > z), z moving with p.
    if direction == 'left':
        z = int(p * W); f.lay(OLD); f.lay(NEW, clip=(z + 1, W, 0, H))
    elif direction == 'right':
        z = int((1 - p) * W); f.lay(NEW); f.lay(OLD, clip=(z + 1, W, 0, H))
    elif direction == 'up':
        z = int(p * H); f.lay(OLD); f.lay(NEW, clip=(0, W, z + 1, H))
    else:
        z = int((1 - p) * H); f.lay(NEW); f.lay(OLD, clip=(0, W, z + 1, H))


def _slide(f: _Frame, p: float, direction: str) -> None:
    W, H = f.width, f.height
    # xfade slide<direction>: both pictures pushed along together, the new one following the old.
    if direction == 'left':
        f.lay(OLD, x=-W + int(p * W)); f.lay(NEW, x=int(p * W))
    elif direction == 'right':
        f.lay(OLD, x=W - int(p * W)); f.lay(NEW, x=-int(p * W))
    elif direction == 'up':
        f.lay(OLD, y=-H + int(p * H)); f.lay(NEW, y=int(p * H))
    else:
        f.lay(OLD, y=H - int(p * H)); f.lay(NEW, y=-int(p * H))


def _spin(f: _Frame, q: float, inward: bool) -> None:
    W, H = f.width, f.height
    e = q * q * (3 - 2 * q)
    moving, still = (NEW, OLD) if inward else (OLD, NEW)
    size = max(e, 0.001) if inward else max(1 - e, 0.001)
    turn = (1 - e) * 2 * math.pi * SPIN_TURNS if inward else e * 2 * math.pi * SPIN_TURNS
    w, h = _even(W * size), _even(H * size)
    x, y = math.trunc((W - w) / 2), math.trunc((H - h) / 2)
    # rotate turns clockwise for a positive angle; a='-turn' turns it anticlockwise about the frame's middle.
    c, s = math.cos(turn), math.sin(turn)
    corners = [(W / 2 + (px - W / 2) * c + (py - H / 2) * s, H / 2 - (px - W / 2) * s + (py - H / 2) * c) for px, py in _rect(x, y, w, h)]
    f.lay(still)
    f.lay(moving, corners=corners)


def _doorway(f: _Frame, q: float) -> None:
    W, H = f.width, f.height
    e = q * q * (3 - 2 * q)
    half = W // 2
    factor = DOOR_BACK + (1 - DOOR_BACK) * e
    w, h = _even(W * factor), _even(H * factor)
    f.lay(NEW, x=math.trunc((W - w) / 2), y=math.trunc((H - h) / 2), w=w, h=h)
    f.lay(OLD, x=math.trunc(-e * W / 2), crop=(0, 0, half, H))
    f.lay(OLD, x=math.trunc(half + e * W / 2), crop=(half, 0, W - half, H))


def _puzzle(f: _Frame, q: float, from_right: bool) -> None:
    W, H = f.width, f.height
    cols, rows, stagger = PUZZLE_COLS, PUZZLE_ROWS, PUZZLE_STAGGER
    order = lambda c, r: ((cols - 1 - c) if from_right else c) + r  # noqa: E731
    pieces = sorted(((c, r) for r in range(rows) for c in range(cols)), key=lambda piece: order(*piece))
    f.lay(OLD)
    for c, r in pieces:
        x0, x1 = round(c * W / cols), round((c + 1) * W / cols)
        y0, y1 = round(r * H / rows), round((r + 1) * H / rows)
        progress = min(1, max(0, (q - stagger * order(c, r) / (cols - 1 + rows - 1)) / (1 - stagger)))
        offset = (1 - progress) ** 3 * W * (1 if from_right else -1)
        f.lay(NEW, x=math.trunc(x0 + offset), y=y0, crop=(x0, y0, x1 - x0, y1 - y0))


def _mosaic(f: _Frame, q: float) -> None:
    W, H = f.width, f.height
    cols, rows, stagger, step = MOSAIC_COLS, MOSAIC_ROWS, MOSAIC_STAGGER, MOSAIC_STEP
    tiles = cols * rows
    for r in range(rows):
        y0, y1 = round(r * H / rows), round((r + 1) * H / rows)
        for c in range(cols):
            index = c + r * cols
            x0, x1 = round(c * W / cols), round((c + 1) * W / cols)
            wide, tall = x1 - x0, y1 - y0
            progress = min(1, max(0, (q - stagger * ((index * step + 3) % tiles) / (tiles - 1)) / (1 - stagger)))
            source, narrow = (OLD, 1 - 2 * progress) if progress < 0.5 else (NEW, 2 * progress - 1)
            tw = _even(wide * narrow)
            # Each tile is drawn on its own clear tile, so a turned tile never reaches past its place.
            f.lay(source, x=x0 + math.trunc((wide - tw) / 2), y=y0, w=tw, h=tall, crop=(x0, y0, wide, tall), clip=(x0, x1, y0, y1))


def _card(kind: str, which: str, q: float, W: int, H: int):
    names = {'sin': math.sin, 'cos': math.cos, 'PI': math.pi}
    return [(eval(x, {'__builtins__': {}}, names), eval(y, {'__builtins__': {}}, names))  # noqa: S307 - our own numeric expressions
            for x, y in card_corners(kind, which, repr(q), W, H, W / 2, H / 2)]


def _cards(f: _Frame, q: float, kind: str, k: int, frames: int) -> None:
    W, H = f.width, f.height
    old, new = _card(kind, 'a', q, W, H), _card(kind, 'b', q, W, H)
    if kind == 'cube' or k < frames / 2:
        # Cube: the new face over the old. Swap: the new card behind the old until halfway, then in front.
        order = [(OLD, old), (NEW, new)] if kind == 'cube' else [(NEW, new), (OLD, old)]
    else:
        order = [(OLD, old), (NEW, new)]
    for source, corners in order:
        f.lay(source, corners=corners)


def _page(f: _Frame, q: float, from_right: bool) -> None:
    W, H = f.width, f.height
    e = q * q * (3 - 2 * q)
    fold = math.floor(W * (1 - e))
    start = 2 * fold - W
    first = len(f.ops)
    f.lay(NEW)
    f.lay(OLD, clip=(0, fold, 0, H))
    # The turned flap: the old picture mirrored (hflip: its left edge lands on the right), on light paper.
    f.lay(OLD, corners=[(start + W, 0), (start, 0), (start + W, H), (start, H)], clip=(start, fold, 0, H), tint=(PAPER_SHOW, PAPER / 255))
    if not from_right:
        # From the left: the same with everything mirrored (the pieces are whole frames, so mirroring moves corners only).
        for op in f.ops[first:]:
            tl, tr, bl, br = [(W - op[5 + 2 * n], op[6 + 2 * n]) for n in range(4)]
            op[5:13] = [*tr, *tl, *br, *bl]
            x0, x1 = op[13], op[14]
            op[13], op[14] = W - x1, W - x0


def plan(transition, frames: int, width: int, height: int, folder: Path | None = None) -> dict:
    """The engine's plan for a moving transition: per-frame `ops`, or the `shape` its kernel needs."""
    kind = transition.kind
    direction = transition.direction or 'left'
    out: dict = {}
    if kind in KERNELS:
        if kind == 'ripple':
            out['shape'] = [RIPPLE_AMP * height, RIPPLE_WAVES, RIPPLE_SPEED, math.hypot(width / 2, height / 2)]
        return out
    if kind in ('portal', 'dream'):
        look, plain, sparks = (PORTAL_LOOK, PORTAL_COLOR, PORTAL_SPARKS) if kind == 'portal' else (DREAM_LOOK, DREAM_COLOR, 0)
        color = transition.color or plain
        return {'portal': {'shader': str(look), 'seconds': transition.duration, 'side': {'left': -1, 'right': 1}.get(transition.direction, 0),
                           'color': [int(color[n:n + 2], 16) / 255 for n in (1, 3, 5)], 'sparks': sparks}}
    if kind == 'shatter':
        return {'shatter': shatter.plan(shatter.mesh(width, height), [k / frames for k in range(frames)], folder)} if folder else out
    ops = []
    for k in range(frames):
        q = k / frames
        p = 1 - q
        f = _Frame(width, height)
        if kind == 'wipe':
            _wipe(f, p, direction)
        elif kind == 'slide':
            _slide(f, p, direction)
        elif kind in ('spin-in', 'spin-out'):
            _spin(f, q, kind == 'spin-in')
        elif kind == 'doorway':
            _doorway(f, q)
        elif kind in ('puzzle-left', 'puzzle-right'):
            _puzzle(f, q, kind == 'puzzle-left')
        elif kind == 'mosaic':
            _mosaic(f, q)
        elif kind in ('cube', 'swap'):
            _cards(f, q, kind, k, frames)
        elif kind in ('page-curl-left', 'page-curl-right'):
            _page(f, q, kind == 'page-curl-left')
        ops.append(f.ops)
    out['ops'] = ops
    return out
