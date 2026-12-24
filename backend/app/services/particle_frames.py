"""Particle-form, magic-form and magic-vanish for titles in the export, drawn as the preview draws them.

The preview (editor/playback.ts, titleParticle) breaks the title into a 150 x 90 grid of cells. Each cell shows the
title shifted by its own random amount, which shrinks to nothing as the animation ends; it is tinted blue, violet or
gold, and fades in at its own moment. Only the title's own pixels move, so the picture under it is never touched.

The export used to scramble the whole frame in fixed blocks instead (shufflepixels), which scattered a title's letters
over the entire video and, on a picture with magic-vanish, turned the whole picture to noise. Here the same maths as
the preview is applied with numpy to the title's picture, for the frames of its entrance and exit only; the frames in
between stay the title's own picture.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from functools import lru_cache
from typing import Callable

import cv2
import numpy as np
from PIL import Image

from app.services import shatter

GRID = (150.0, 90.0)
ENTERS = {'particle-form': 1, 'magic-form': 2, 'write-on': 3, 'dust': 4, 'shatter': 5}  # 1: particles; 2: magic, which travels less; 3: written left to right; 4: gold dust on the wind; 5: broken like glass (shatter.py).
EXITS = {'particle-form': 1, 'magic-vanish': 2, 'dust': 4, 'shatter': 5}
MAGIC = np.array([[.35, .85, 1.], [.85, .35, 1.], [1., .68, .18]], dtype=np.float32)
PEN = np.array([1., .82, .38], dtype=np.float32)  # The bright edge a write-on leaves just behind its front.


def _hash(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """filmHash in playback.ts: fract(sin(dot(p, (127.1, 311.7))) * 43758.5453123)."""
    value = np.sin(x * 127.1 + y * 311.7) * 43758.5453123
    return value - np.floor(value)


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / np.maximum(edge1 - edge0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


@lru_cache(maxsize=2)
def _fields(width: int, height: int):
    """The preview's random grid depends only on output size, never on the title or animation moment."""
    u = (np.arange(width, dtype=np.float32) + 0.5) / width
    v = 1 - (np.arange(height, dtype=np.float32) + 0.5) / height
    cell_x = np.floor(u * GRID[0])[None, :]
    cell_y = np.floor(v * GRID[1])[:, None]
    return u, v, _hash(cell_x + 13, cell_y + 13), _hash(cell_y + 71, cell_x + 71), _hash(cell_x + 109, cell_y + 109)


def write_on_frame(rgba: np.ndarray, progress: float) -> np.ndarray:
    """The title `rgba` (straight alpha) `progress` of the way into being written on, left to right, as playback.ts
    draws it (titleParticle 3): a soft front with a slight hand wobble, and a warm pen edge just behind the front."""
    height, width = rgba.shape[:2]
    if progress >= 0.999:
        return rgba
    u = (np.arange(width, dtype=np.float32) + 0.5) / width          # left to right
    v = 1 - (np.arange(height, dtype=np.float32) + 0.5) / height    # up from the bottom, as the shader sees it
    edge = progress * 1.12 + 0.03 * np.sin(v * 17 + progress * 9)   # per-row wobble, so the front looks drawn
    front = edge[:, None]
    reveal = 1 - _smoothstep(front - 0.10, front, u[None, :])
    band = np.exp(-(((u[None, :] - (front - 0.05)) / 0.04) ** 2))
    picked = rgba.astype(np.float32) / 255
    rgb = np.clip(picked[..., :3] + band[..., None] * PEN * 0.9 * picked[..., 3:4], 0, 1)
    alpha = picked[..., 3] * reveal
    out = np.dstack([rgb, alpha])
    return (out * 255 + 0.5).astype(np.uint8)


DUST_SHEETS, DUST_GRAIN = 10, 2.6  # Grains take one of ten winds, so neighbours part. Sizes are for a frame 1920 long.
DUST_GOLD = np.array([1., .80, .46], dtype=np.float32)


def _grain_hash(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """dustHash in playback.ts and gpu_render.swift: no sin(), so nearly every grain is the same in all three."""
    a, b = x * np.float32(.1031), y * np.float32(.1031)
    a, b = a - np.floor(a), b - np.floor(b)
    d = a * (b + np.float32(33.33)) + b * (a + np.float32(33.33)) + a * (a + np.float32(33.33))
    v = (a + b + 2 * d) * (a + d)
    return v - np.floor(v)


def dust_frame(rgba: np.ndarray, progress: float) -> np.ndarray:
    """The title blown away as gold dust, or gathering out of it: `progress` 1 is at rest. Ten winds are followed back
    from each pixel to the letter it came from; a grain belongs to one of them. The far side comes loose first."""
    height, width = rgba.shape[:2]
    if progress >= 0.999:
        return rgba
    unit = np.float32(1920 / max(width, height))
    ink = np.argwhere(rgba[..., 3] > 0)
    out = np.zeros_like(rgba)
    if not len(ink):
        return out
    # Only where a grain can be: from the letters, on the wind to the right and up.
    (top, left), (bottom, right) = ink.min(0), ink.max(0)
    top, left = max(0, int(top - 420 / unit)), max(0, int(left - 60 / unit))
    bottom, right = min(height, int(bottom + 60 / unit) + 1), min(width, int(right + 520 / unit) + 1)
    x = ((np.arange(left, right, dtype=np.float32) + .5) * unit)[None, :]
    y = ((height - np.arange(top, bottom, dtype=np.float32) - .5) * unit)[:, None]
    wide, gone = width * unit, np.float32(1 - progress)
    side = 2 * max(2, round(36 / unit)) + 1
    near = cv2.dilate(rgba[..., 3], np.ones((side, side), np.uint8)) > 0  # The letters, and room round them.

    def followed(x, y, sheet, b, reach_by):
        """Back along one wind: where the grain now at x, y came from, and how long it has been loose (0..1)."""
        qx, qy, age = x, y, None
        for _ in range(4):
            order = .62 * (1 - _smoothstep(.08, .92, qx / wide)) + .38 * (.5 + .25 * np.sin(qx * .031 + qy * .047 + 1.7) + .25 * np.sin(qx * .071 - qy * .039 + b * 6.28))
            age = np.clip((gone - order * .55) / .45, 0, 1)
            reach = reach_by * 260 * age ** 1.5
            back_x = reach + age * (38 * np.sin(qy * .024 + sheet * 2.4 + age * 2) + 12 * np.sin(qy * .11 + sheet * 4.1))
            back_y = reach * (.28 + .5 * b) + age * (38 * np.cos(qx * .021 + sheet * 1.7) + 12 * np.cos(qx * .093 + sheet * 3.3))
            qx, qy = x - back_x, y - back_y
        return qx, qy, age

    def picked_at(picture, qx, qy):
        columns, rows = np.floor(qx / unit).astype(np.int32), np.floor(height - qy / unit).astype(np.int32)
        inside = (columns >= 0) & (columns < width) & (rows >= 0) & (rows < height)
        return picture[np.clip(rows, 0, height - 1), np.clip(columns, 0, width - 1)], inside

    def one_wind(sheet):
        a, b = (sheet * .618 + .17) % 1, (sheet * .414 + .53) % 1
        reach_by = .35 + 1.1 * a * a + .2 * b
        # First a pixel in every four each way: only the blocks this wind brings letters to are worked out in full.
        qx, qy, age = followed(*np.broadcast_arrays(x[:, ::4], y[::4]), sheet, b, reach_by)
        there, inside = picked_at(near, qx, qy)
        rows, columns = np.nonzero(np.repeat(np.repeat(there & inside & (age < 1), 4, 0), 4, 1)[:y.shape[0], :x.shape[1]])
        qx, qy, age = followed(x[0, columns], y[rows, 0], sheet, b, reach_by)
        cell_x, cell_y = np.floor(qx / DUST_GRAIN), np.floor(qy / DUST_GRAIN)
        mine = np.floor(_grain_hash(cell_x + 7, cell_y + 7) * DUST_SHEETS) == sheet
        rows, columns, qx, qy, age, cell_x, cell_y = (value[mine] for value in (rows, columns, qx, qy, age, cell_x, cell_y))
        picked, inside = picked_at(rgba, qx, qy)
        picked = picked.astype(np.float32) / 255
        own = _grain_hash(cell_x + 31, cell_y + 53)
        size = DUST_GRAIN * (.80 + (.30 + .35 * own - .80) * _smoothstep(0, .45, age))
        off = np.hypot(qx - (cell_x + .5) * DUST_GRAIN, qy - (cell_y + .5) * DUST_GRAIN)
        cover = np.where(age <= 0, 1, (1 - _smoothstep(size - .5, size + .5, off)) * (1 - _smoothstep(.45 + .45 * own, 1, age))) * inside
        gold = (.55 * _smoothstep(0, .4, age))[:, None]
        colour = np.minimum(1, picked[:, :3] * (1 - gold) + DUST_GOLD * (.75 + .5 * own)[:, None] * gold)
        alpha = (picked[:, 3] * cover)[:, None]
        return rows, columns, np.hstack([colour * alpha, alpha])

    total = np.zeros((y.shape[0], x.shape[1], 4), np.float32)  # Colour already times its cover.
    with ThreadPoolExecutor(4) as workers:
        for rows, columns, laid in workers.map(one_wind, range(DUST_SHEETS)):
            total[rows, columns] += laid * (1 - total[rows, columns, 3:4])
    alpha = total[..., 3:4]
    out[top:bottom, left:right] = (np.clip(np.dstack([total[..., :3] / np.maximum(alpha, 1e-6), alpha]), 0, 1) * 255 + .5).astype(np.uint8)
    return out


def particle_frame(rgba: np.ndarray, progress: float, mode: int, place: str = 'center') -> np.ndarray:
    """The title picture `rgba` (H x W x 4, uint8, straight alpha) part of the way (`progress`, 1 at rest) into its
    particles. mode 1 is particle-form, 2 is magic, 3 is write-on, 4 is dust, 5 is shatter, which breaks from where the
    letters are (`place`: top, center or bottom)."""
    if mode == 5:
        return rgba if progress >= 0.999 else shatter.drawn(shatter.mesh(rgba.shape[1], rgba.shape[0], place), 1 - progress, rgba)
    if mode == 4:
        return dust_frame(rgba, progress)
    if mode == 3:
        return write_on_frame(rgba, progress)
    height, width = rgba.shape[:2]
    if progress >= 0.999:
        return rgba
    # Texture coordinates as the shader sees them: x to the right, y up from the bottom.
    u, v, rx, ry, hue = _fields(width, height)
    travel = (1 - progress) ** 1.7 * (0.20 if mode == 2 else 0.34)
    su = u[None, :] + (rx - 0.5) * travel
    sv = v[:, None] + (ry - 0.5) * travel
    # Nearest sample of the title at the shifted place; outside the picture is clear.
    columns = np.floor(su * width).astype(np.int32)
    rows = np.floor((1 - sv) * height).astype(np.int32)
    inside = (columns >= 0) & (columns < width) & (rows >= 0) & (rows < height)
    picked = rgba[np.clip(rows, 0, height - 1), np.clip(columns, 0, width - 1)].astype(np.float32) / 255
    picked[~inside] = 0
    tint = MAGIC[np.where(hue < .33, 0, np.where(hue < .66, 1, 2))]
    rgb = picked[..., :3] * (tint * (1 - progress) + progress)
    alpha = picked[..., 3] * _smoothstep(hue * .72, np.minimum(1, hue * .72 + .24), progress)
    out = np.dstack([rgb, alpha])
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def moments(item, fps: int, frames: int) -> dict[int, tuple[int, float]]:
    """Frame of the title -> (mode, progress) where its particles show; as playback.ts decides it."""
    found: dict[int, tuple[int, float]] = {}
    for k in range(frames):
        local = k / fps
        if item.enter and item.enter.preset in ENTERS and local < item.enter.duration:
            found[k] = (ENTERS[item.enter.preset], min(1.0, local / item.enter.duration))
        elif item.exit and item.exit.preset in EXITS and local > item.length - item.exit.duration:
            found[k] = (EXITS[item.exit.preset], min(1.0, (item.length - local) / item.exit.duration))
    return found


def has_particles(item) -> bool:
    """Whether the fallback draws this title frame by frame: its particles, or its writing in light."""
    from app.services import light_writing
    return light_writing.handles(item) or particles(item)


def particles(item) -> bool:
    return bool((item.enter and item.enter.preset in ENTERS) or (item.exit and item.exit.preset in EXITS))


def sequence(item, fps: int, frames: int, picture_at: Callable[[float], Path], folder: Path, name: str, fmt=None) -> Path:
    """A numbered picture for every frame of the title (links, so the still frames cost nothing), read with -framerate
    exactly frame by frame. Returns the pattern for ffmpeg's -i."""
    target = folder / f'{name}-frames'
    target.mkdir(exist_ok=True)
    k = 0
    for path, count in listing(item, fps, frames, picture_at, folder, name, fmt):
        for _ in range(count):
            (target / f'{k:05d}.png').symlink_to(path.resolve())
            k += 1
    return target / '%05d.png'


def listing(item, fps: int, frames: int, picture_at: Callable[[float], Path], folder: Path, name: str, fmt=None) -> list[tuple[Path, int]]:
    """The title's pictures in order, each with how many frames it shows: its particle frames drawn into `folder`, and
    between them the picture it shows at that moment (`picture_at`, which changes for a karaoke title)."""
    from app.services import light_writing
    shown = moments(item, fps, frames)
    light = light_writing.writing(item, fmt) if fmt else {}
    arrives = {way: light_writing.arrival(table, (fmt.width, fmt.height)) for way, table in light.items()}
    rows: list[tuple[Path, int]] = []
    loaded: dict[Path, np.ndarray] = {}
    for k in range(frames):
        base = picture_at(k / fps)
        writes = light_writing.moment(item, light, k / fps)
        if k in shown or writes:
            if base not in loaded:
                loaded[base] = np.asarray(Image.open(base).convert('RGBA'))
            path = folder / f'{name}-particle{k}.png'
            drawn = loaded[base]
            if k in shown:
                mode, progress = shown[k]
                drawn = particle_frame(drawn, progress, mode, item.position)
            if writes:
                way, clock = writes
                drawn = light_writing.written(drawn, light[way], clock, arrives[way])
            Image.fromarray(drawn).save(path, compress_level=1)
            rows.append((path, 1))
        elif rows and rows[-1][0] == base:
            rows[-1] = (base, rows[-1][1] + 1)
        else:
            rows.append((base, 1))
    return rows
