"""A picture, or a title's letters, breaking like glass: cracks run out from one point, then the shards fly.

The same numbers draw it everywhere. `mesh` cuts the frame into shards, `poses` says where each one is `q` of the way
through (a matrix taking the picture's pixels to the frame's, in true perspective, and how it catches the light). frontend/src/timeline/shatter.ts is the same maths for the preview (tests/test_shatter.py
holds the two together), native/gpu_render.swift draws the shards for the export, and `surface` here is the fallback when
the GPU is not used. Positions are frame pixels from the top left.
"""
from __future__ import annotations

import math
from functools import lru_cache
from hashlib import sha1
from pathlib import Path

import cv2
import numpy as np

CRACKS = 0.2  # This much of the time the picture only cracks.
CAMERA = 1.2  # Frame widths from the camera to the glass.
RINGS, SPOKES = 7, 16
TITLE_RINGS, TITLE_SPOKES = 13, 30  # Letters break finer.
TITLE_AT = {'top': 0.14, 'center': 0.5, 'bottom': 0.86}
FLASH = (0.5, -0.6, 0.6245)  # Where a shard has to face to flash: never at rest.
SHINE = (0.35, -0.55, 0.758)
GLASS = np.array([0.92, 0.97, 1.0], np.float32)  # The colour a cut edge shines.
CORNERS = 8  # The most a shard has: four, and one more for each side of the frame it is cut by.


def _hash(n, k: float):
    """Exact in doubles, so the preview's shards are these."""
    a, b = (n * 0.1031) % 1, (k * 0.1031 + 0.37) % 1
    d = a * (b + 33.33) + b * (a + 33.33) + a * (a + 33.33)
    return ((a + b + 2 * d) * (a + d)) % 1


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _clipped(points: list, width: float, height: float) -> list:
    for axis, limit, sign in ((0, 0, 1), (0, width, -1), (1, 0, 1), (1, height, -1)):
        kept = []
        for n, p in enumerate(points):
            o = points[n - 1]
            inside, before = (p[axis] - limit) * sign >= 0, (o[axis] - limit) * sign >= 0
            if inside != before:
                t = (limit - o[axis]) / (p[axis] - o[axis])
                kept.append((o[0] + (p[0] - o[0]) * t, o[1] + (p[1] - o[1]) * t))
            if inside:
                kept.append(p)
        points = kept
    return points


def _area(points: list) -> float:
    return sum(points[n - 1][0] * p[1] - p[0] * points[n - 1][1] for n, p in enumerate(points)) / 2


def _convex(points: list) -> bool:
    turns = [(points[n - 1][0] - points[n - 2][0]) * (p[1] - points[n - 1][1]) - (points[n - 1][1] - points[n - 2][1]) * (p[0] - points[n - 1][0]) for n, p in enumerate(points)]
    return all(turn > 0 for turn in turns) or all(turn < 0 for turn in turns)


@lru_cache(maxsize=16)
def mesh(width: int, height: int, title: str | None = None) -> dict:
    """The shards: convex pieces that together are exactly the frame. `title`: letters at that place ('bottom')."""
    cx, cy = (width * 0.5, height * TITLE_AT.get(title, 0.5)) if title else (width * 0.53, height * 0.44)
    reach = max(math.hypot(x - cx, y - cy) for x in (0, width) for y in (0, height))
    rings, spokes = (TITLE_RINGS, TITLE_SPOKES) if title else (RINGS, SPOKES)

    def at(ring: int, spoke: int) -> tuple:
        if ring == 0:
            return cx, cy
        n = ring * 100 + spoke % spokes
        gap = (ring / rings) ** 1.5 - ((ring - 1) / rings) ** 1.5
        r = 1.4 if ring == rings else (ring / rings) ** 1.5 + (_hash(n, 1) - 0.5) * 0.6 * gap
        angle = (spoke + 0.5 * (ring % 2) + (_hash(n, 2) - 0.5) * 0.7) * 2 * math.pi / spokes
        return cx + math.cos(angle) * r * reach, cy + math.sin(angle) * r * reach

    pieces = []
    for ring in range(rings):
        for spoke in range(spokes):
            a, b, c, d = at(ring, spoke), at(ring, spoke + 1), at(ring + 1, spoke + 1), at(ring + 1, spoke)
            n = ring * 100 + spoke
            if ring == 0:
                pieces.append([a, c, d])
            elif _convex([a, b, c, d]) and _hash(n, 3) < 0.4:
                pieces.append([a, b, c, d])
            elif _convex([a, b, c, d]) and _hash(n, 4) < 0.5 or not _inside_cut(a, b, c, d):
                pieces += [[a, b, d], [b, c, d]]
            else:
                pieces += [[a, b, c], [a, c, d]]
    shards = []
    for points in pieces:
        points = _clipped(points, width, height)
        if len(points) > 2 and abs(_area(points)) > 1e-3:
            shards.append(points if _area(points) > 0 else points[::-1])
    number = np.arange(1, len(shards) + 1, dtype=float)
    return {'width': width, 'height': height, 'at': (cx, cy), 'reach': reach, 'title': title or '', 'shards': shards,
            'middles': np.array([(sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)) for points in shards]),
            'chance': [_hash(number, k) for k in range(11, 22)]}


def _inside_cut(a, b, c, d) -> bool:
    """Whether the cut from a to c stays inside the four-sided piece."""
    side = lambda p: (c[0] - a[0]) * (p[1] - a[1]) - (c[1] - a[1]) * (p[0] - a[0])  # noqa: E731
    return side(b) * side(d) < 0


def poses(made: dict, q: float) -> np.ndarray:
    """Every shard still to be seen `q` (0..1) of the way through, furthest first: a row each of its number, then the
    matrix taking the picture's pixels to the frame's (nine numbers), its light, its flash, how much it shows, whether
    it is loose, how its edge shines, and a nought."""
    width, height, (ox, oy), reach = made['width'], made['height'], made['at'], made['reach']
    camera, mx, my = CAMERA * width, width / 2, height / 2
    front = cracked(made, q)
    power, fall = (0.55, 0.38) if made['title'] else (1.0, 0.62)
    x, y, h = made['middles'][:, 0], made['middles'][:, 1], made['chance']
    away = np.hypot(x - ox, y - oy)
    r, dx, dy = away / reach, (x - ox) / np.maximum(away, 1), (y - oy) / np.maximum(away, 1)
    start = CRACKS + 0.16 * r + 0.05 * h[0]
    age = np.clip((q - start) / (1 - start), 0, 1)
    shows = 1 - _smooth(0.72 + 0.2 * h[5], 1, age)
    burst = 1 - (1 - age) ** 1.7
    out = (0.2 + 0.42 * h[1]) * width * power * burst * (0.4 + r)
    tx, ty = dx * out, dy * out + fall * height * age ** 2.2 * (0.7 + 0.6 * h[2])
    tz = camera * (0.1 + 0.72 * h[3] ** 1.5) * power * burst
    ax, ay, az = h[6] - 0.5, h[7] - 0.5, (h[8] - 0.5) * 0.5
    long = np.maximum(np.sqrt(ax * ax + ay * ay + az * az), 1e-6)
    ax, ay, az = ax / long, ay / long, az / long
    turn = (1.2 + 3.2 * h[4]) * (0.6 * burst + 0.4 * age)
    c, s = np.cos(turn), np.sin(turn)
    k = 1 - c
    # Turned about its own middle, moved, then seen: X, Y and Z of a picture pixel (px, py) are each a·px + b·py + c.
    turned = (((c + ax * ax * k, ax * ay * k - az * s), x - mx + tx), ((ay * ax * k + az * s, c + ay * ay * k), y - my + ty), ((az * ax * k - ay * s, az * ay * k + ax * s), tz))
    across, down, deep = [(a, b, e - a * x - b * y) for (a, b), e in turned]
    w = (-deep[0] / camera, -deep[1] / camera, 1 - deep[2] / camera)
    nx, ny, nz = ax * az * k + ay * s, ay * az * k - ax * s, c + az * az * k  # Where its face looks.
    hit = _smooth(0, 0.12 * reach, front - away)  # Once a crack has gone round it, it no longer sits quite flat.
    light = np.clip(1 + (0.26 * h[9] - 0.13) * hit + 0.6 * (nx * SHINE[0] + ny * SHINE[1] + np.abs(nz) * SHINE[2] - SHINE[2]), 0.35, 1.4)
    flash = 0.85 * np.abs(nx * FLASH[0] + ny * FLASH[1] + nz * FLASH[2]) ** 24
    rows = np.stack([np.arange(len(x)), *[across[i] + mx * w[i] for i in range(3)], *[down[i] + my * w[i] for i in range(3)], *w,
                     light, flash, shows, age > 0, 0.12 + 0.88 * h[10] ** 2, np.zeros(len(x))], 1)
    order = np.argsort(tz, kind='stable')
    return rows[order[shows[order] > 0]]


def behind(q: float) -> tuple[float, float]:
    """The picture behind the glass: how large it is laid, and its light."""
    e = _smooth(0.1, 1, q)
    return 1.07 - 0.07 * e, 0.6 + 0.4 * e


def cracked(made: dict, q: float) -> float:
    """How far the cracks have run, in pixels from where the glass was hit."""
    return made['reach'] * 1.1 * min(1.0, q / CRACKS) ** 0.7


def table(made: dict) -> np.ndarray:
    """The shards as the GPU reads them: a row each of how many corners, three noughts, then CORNERS places."""
    rows = np.zeros((len(made['shards']), 4 + 2 * CORNERS), '<f4')
    for row, points in zip(rows, made['shards']):
        row[0] = len(points)
        row[4:4 + 2 * len(points)] = np.array(points).ravel()
    return rows


def plan(made: dict, moments: list[float | None], folder: Path) -> dict:
    """For the GPU engine: files holding the shards and every pose, and for each frame which poses are its own
    ([first, how many, how far the cracks have run, the picture behind's size and light]; empty when nothing breaks).
    Titles that break alike share the files."""
    folder.mkdir(parents=True, exist_ok=True)
    name = f"shatter-{made['width']}x{made['height']}-{made['title'] or 'picture'}"
    wanted = sorted({q for q in moments if q is not None})
    shards, posed = folder / f'{name}.f32', folder / f'{name}-{sha1(repr(wanted).encode()).hexdigest()[:12]}.f32'
    rows, frames, first = [], {}, 0
    for q in wanted:
        rows.append(poses(made, q).astype('<f4'))
        frames[q] = [first, len(rows[-1]), round(float(cracked(made, q)), 3), *(round(float(v), 5) for v in behind(q))]
        first += len(rows[-1])
    if not shards.exists():
        table(made).tofile(shards)
    if rows and not posed.exists():
        np.concatenate(rows).tofile(posed)
    return {'shards': str(shards.resolve()), 'poses': str(posed.resolve()), 'at': [round(v, 3) for v in made['at']],
            'title': bool(made['title']), 'frames': [[] if q is None else frames[q] for q in moments]}


def surface(made: dict, q: float) -> dict[str, np.ndarray]:
    """The shards as the fallback sees them, frame-sized: where in the picture each pixel reads from (`x`, `y`, whole
    pixels), how it is lit (`light` times the picture, plus `glow`) and how much it covers. The nearest shard wins."""
    width, height = made['width'], made['height']
    unit, front, (ox, oy) = max(width, height) / 1920, cracked(made, q), made['at']
    out = {name: np.zeros((height, width), np.float32) for name in ('x', 'y', 'light', 'glow', 'cover')}
    for row in poses(made, q):
        points = np.array(made['shards'][int(row[0])])
        matrix, (light, flash, shows, loose, shine) = row[1:10].reshape(3, 3), row[10:15]
        seen = np.c_[points, np.ones(len(points))] @ matrix.T
        if seen[:, 2].min() < 0.02 or abs(np.linalg.det(matrix)) < 1e-9:
            continue
        seen = seen[:, :2] / seen[:, 2:]
        x0, y0 = np.maximum(0, np.floor(seen.min(0)) - 1).astype(int)
        x1, y1 = np.minimum((width, height), np.ceil(seen.max(0)) + 2).astype(int)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        gy, gx = np.mgrid[y0:y1, x0:x1] + 0.5
        back = np.linalg.inv(matrix) @ np.stack([gx.ravel(), gy.ravel(), np.ones(gx.size)])
        px, py = (back[0] / back[2]).reshape(gx.shape), (back[1] / back[2]).reshape(gx.shape)
        inside = np.full(gx.shape, 1e9)
        for a, b in zip(points, np.roll(points, -1, 0)):
            inside = np.minimum(inside, ((b[0] - a[0]) * (py - a[1]) - (b[1] - a[1]) * (px - a[0])) / max(math.hypot(*(b - a)), 1e-6))
        across, down = np.gradient(inside)
        cover = np.clip(inside / np.maximum(np.hypot(across, down), 1e-6), 0, 1) if loose else (inside > -1e-6).astype(float)  # Neighbours meet with no gap.
        reach = shine * (1.0 if loose else 1 - np.clip((np.hypot(px - ox, py - oy) - front) / (40 * unit) + 0.5, 0, 1))
        here = cover > 0
        edge = 1 - _smooth(0.5, 1.6, inside / unit)
        glow = ((0.4 if made['title'] else 0.7) * edge + 0.1 * np.clip(1 - inside / unit / 9, 0, 1)) * reach + flash
        for name, value in (('x', np.clip(np.floor(px), 0, width - 1)), ('y', np.clip(np.floor(py), 0, height - 1)), ('light', np.broadcast_to(light, px.shape)), ('glow', glow), ('cover', cover * shows)):
            out[name][y0:y1, x0:x1][here] = value[here]
    return out


def drawn(made: dict, q: float, rgba: np.ndarray) -> np.ndarray:
    """The shards of a title's picture (H × W × 4, uint8, straight alpha) over nothing: the fallback's drawing."""
    seen = surface(made, q)
    texel = rgba[seen['y'].astype(int), seen['x'].astype(int)].astype(np.float32) / 255
    colour = np.clip(texel[..., :3] * seen['light'][..., None] + seen['glow'][..., None] * GLASS, 0, 1)
    return (np.dstack([colour, texel[..., 3] * seen['cover']]) * 255 + 0.5).astype(np.uint8)


def build(moves, a: str, b: str, folder: Path) -> str:
    """The transition in an ffmpeg graph, for an export without the GPU: `surface` written as maps, the old clip read
    through them (remap), lit, and laid over the new one."""
    width, height, made = moves.width, moves.height, mesh(moves.width, moves.height)
    maps = folder / f'{moves.name}-shatter'
    maps.mkdir(parents=True, exist_ok=True)
    xs, ys = np.arange(width) + 0.5, np.arange(height) + 0.5
    for k in range(moves.frames):
        q = k / moves.frames
        seen, (size, light) = surface(made, q), behind(q)
        glow = np.clip(seen['glow'][..., None] * GLASS * 255 + 0.5, 0, 255).astype(np.uint8)
        back = [np.clip((v - n / 2) / size + n / 2, 0, n - 1).astype(np.uint16) for v, n in ((xs, width), (ys, height))]
        for name, picture in (('ax', seen['x'].astype(np.uint16)), ('ay', seen['y'].astype(np.uint16)), ('light', (seen['light'] / 1.4 * 255 + 0.5).astype(np.uint8)),
                              ('glow', glow[..., ::-1]), ('cover', (seen['cover'] * 255 + 0.5).astype(np.uint8)),
                              ('bx', np.tile(back[0], (height, 1))), ('by', np.tile(back[1][:, None], (1, width))), ('dim', np.full((height, width), round(light * 255), np.uint8))):
            cv2.imwrite(str(maps / f'{name}{k:04d}.png'), picture, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    label = moves.label

    def read(name: str, pixels: str) -> str:
        out = label(name)
        where = (maps / f'{name}%04d.png').as_posix().replace("'", "")
        moves.lines.append(f"movie=filename='{where}':format_name=image2,setpts=N/{moves.fps}/TB,settb=AVTB,format={pixels}[{out}]")
        return out

    def through(source: str, x: str, y: str) -> str:
        flat, out = label('flat'), label('through')
        moves.lines.append(f"[{source}]format=gbrp[{flat}]")
        moves.lines.append(f"[{flat}][{read(x, 'gray16le')}][{read(y, 'gray16le')}]remap=format=color[{out}]")
        return out

    shard, lit, bright, glass, new, out = (label(name) for name in ('shard', 'lit', 'bright', 'glass', 'new', 'broken'))
    moves.lines += [f"[{through(a, 'ax', 'ay')}][{read('light', 'gbrp')}]blend=all_mode=multiply,lutrgb=r='clip(val*1.4,0,255)':g='clip(val*1.4,0,255)':b='clip(val*1.4,0,255)'[{lit}]",
                    f"[{lit}][{read('glow', 'gbrp')}]blend=all_mode=addition[{bright}]",
                    f"[{bright}][{read('cover', 'gray')}]alphamerge[{glass}]",
                    f"[{through(b, 'bx', 'by')}][{read('dim', 'gbrp')}]blend=all_mode=multiply,format=rgba[{new}]"]
    moves.lines.append(f'[{moves.over(new, glass, "0", "0")}]null[{out}]')
    return out
