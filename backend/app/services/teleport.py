"""Teleport: a ring of sparks opens beside somebody in a video, passes over them and closes, and they are gone; or it leaves them
behind it, come from another place. Where the ring is at every frame is planned here, without a GPU; living_render.swift
draws it (its Ring).

The ring is a circle standing in space at the person's own distance, turned a little to the camera: its far half passes
behind them, its near half before them. What it has passed over is in the other place, so it is seen only through the ring, and
the cut is never seen. It opens where it stands in the scene, goes along with the person while it passes them, and closes
where it then stands.
"""
from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from app.services.media_probe import MediaFacts

SECONDS, SHARE, REST = 2.7, 0.8, 0.35  # From the first spark to the last; never more of the clip than this; and this long before its end (or after its start). As effect-sounds.ts.
LEAST = 1.5  # A part shorter than this has no time for it.
VERSION = 1  # Of how it looks.
OPENED, PASSED = 0.38, 0.80  # When the ring begins to pass over them, and when it has.
HIGH = 0.60  # Half its height, in their heights: past their head and their feet.
SLIM = 0.52  # Half its width, in half its height: how far it is turned to the camera.
NUMBERS = 16  # living_render's Ring.
PLACE = 1280  # The other place is seen for a second or two, behind sparks: this wide is enough.
TOO_MUCH = 0.45  # With this much of it hidden by people there is no place left to fill in from; only its light and colours are kept.


def progress(arrives: bool, at: float, seconds: float) -> float:
    """How far through it is `at` seconds into the part: 0 before the first spark, 1 when the ring has closed."""
    rest, lasts = min(REST, seconds * 0.1), min(SECONDS, seconds * SHARE)
    return min(1.0, max(0.0, (at - (rest if arrives else seconds - rest - lasts)) / lasts))


def smooth(x: float | np.ndarray, a: float = 0.0, b: float = 1.0):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _steadied(values: np.ndarray, over: float) -> np.ndarray:
    """A line through `values`, each the mean of those about it (a bell `over` frames wide)."""
    if len(values) < 3 or over < 0.3:
        return values.copy()
    reach = int(np.ceil(over * 3))
    bell = np.exp(-0.5 * (np.arange(-reach, reach + 1) / over) ** 2)
    held = np.pad(values, reach, mode='edge')
    return np.convolve(held, bell / bell.sum(), 'valid')


def _widest(values: np.ndarray, reach: int, pick) -> np.ndarray:
    held = np.pad(values, reach, mode='edge')
    return np.array([pick(held[k:k + 2 * reach + 1]) for k in range(len(values))])


def which_side(boxes: np.ndarray, moves: float, width: float, arrives: bool) -> float:
    """1: the ring stands at their right and passes to the left; -1 the other way round. They walk into it, or out of it;
    who stands still has it where there is more room. `moves`: how far they go in a second, in pixels, to the right."""
    left, right = boxes[0], width - boxes[2]
    walks = moves / max(1.0, boxes[3] - boxes[1])
    if abs(walks) > 0.25:
        return float(np.sign(walks)) * (-1.0 if arrives else 1.0)
    return 1.0 if (right >= left) != arrives else -1.0


def plan(boxes: np.ndarray, camera: np.ndarray, fps: float, size: tuple[int, int], arrives: bool, seen: bool = False, air: tuple[float, float, float] = (1.0, 0.86, 0.62)) -> np.ndarray:
    """The ring at every frame, as living_render reads it. `boxes`: what they fill in each frame (left, top, right, bottom, in
    pixels; what they hold too), `camera`: how the scene has moved since the first frame (matrices, in shares of the width).
    `seen`: there is a picture of the other place, whose light is `air`; otherwise there is only light."""
    count, (width, height) = len(boxes), size
    out = np.zeros((count, NUMBERS), np.float32)
    q = np.array([progress(arrives, k / fps, count / fps) for k in range(count)])
    out[:, 8] = np.where(q <= OPENED, 2.0 if arrives else 0.0, np.where(q < PASSED, 1.0, 0.0 if arrives else 2.0))
    there = np.flatnonzero((q > 0) & (q < 1))
    if not len(there):
        return out
    opened = int(np.argmax(q >= OPENED))
    passed = int(np.argmax(q >= PASSED)) if (q >= PASSED).any() else count - 1
    around = max(1, round(0.12 * fps))
    left, right = _steadied(_widest(boxes[:, 0], around, np.min), 0.10 * fps), _steadied(_widest(boxes[:, 2], around, np.max), 0.10 * fps)
    top, bottom = _steadied(boxes[:, 1], 0.35 * fps), _steadied(boxes[:, 3], 0.35 * fps)
    high = _steadied(HIGH * (boxes[:, 3] - boxes[:, 1]), 0.5 * fps)
    scale = np.diag([1 / width, 1 / width, 1.0])

    def carried(x: float, y: float, from_: int, to: int) -> tuple[float, float, float]:
        """A place in the scene at one frame, where it is at another, and how much larger."""
        way = np.linalg.inv(scale) @ camera[to] @ np.linalg.inv(camera[from_]) @ scale
        p = way @ np.array([x, y, 1.0])
        return p[0] / p[2], p[1] / p[2], float(np.sqrt(abs(np.linalg.det(way[:2, :2]))))

    middle = (left + right) / 2
    ahead, back = (opened, max(0, opened - round(0.8 * fps))) if not arrives else (min(count - 1, passed + round(0.8 * fps)), passed)
    moves = 0.0
    if ahead > back:
        was = carried(middle[back], (top[back] + bottom[back]) / 2, back, ahead)[0]
        moves = (middle[ahead] - was) / (ahead - back) * fps
    side = which_side(np.array([left[opened], top[opened], right[opened], bottom[opened]]), moves, width, arrives)

    def centre(k: int) -> tuple[float, float, float]:
        wide = high[k] * SLIM
        near, far = (right[k], left[k]) if side > 0 else (left[k], right[k])
        # Leaving, it starts past the side it stands at and ends just past the other; arriving, the other way round.
        first, last = near + side * (0.35 * wide + 0.004 * width), far - side * 0.15 * wide
        if arrives:
            first, last = far - side * (0.35 * wide + 0.004 * width), near + side * 0.15 * wide
        share = (q[k] - OPENED) / (PASSED - OPENED)
        eased = 0.7 * smooth(share) + 0.3 * share
        return first + (last - first) * eased, (top[k] + bottom[k]) / 2, high[k]

    for k in there:
        if k < opened:
            x, y, h = centre(opened)
            x, y, grown = carried(x, y, opened, k)
            h *= grown
        elif k > passed:
            x, y, h = centre(passed)
            x, y, grown = carried(x, y, passed, k)
            h *= grown
        else:
            x, y, h = centre(k)
        now, closing = q[k], np.clip((q[k] - PASSED) / (0.97 - PASSED), 0, 1)
        open_ = 1 - (1 - np.clip((now - 0.15) / 0.20, 0, 1)) ** 3
        h *= (0.55 + 0.45 * smooth(now, 0.03, 0.34)) * max(0.03, 1 - closing ** 1.7)
        lights = 1 - smooth(now, OPENED, PASSED) if not arrives else smooth(now, OPENED, PASSED)
        ground = bottom[k] if bottom[k] < 0.97 * height else 9.0 * height
        out[k] = (x, y, h, SLIM, 1.0 + lights, open_, smooth(now, 0.0, 0.22), side, out[k, 8], smooth(now, 0.0, 0.05) * (1 - smooth(now, 0.95, 1.0)), ground, (k - there[0]) / fps, *air, float(seen))
    return out


# ---- The other place ----------------------------------------------------------------------------------------------

def other_place(facts: MediaFacts, at: float, finder: list[str] | None = None, run=None) -> np.ndarray:
    """What is seen through the ring: a photo, or this moment of a video, with nobody in it (or they would be in two places)."""
    import cv2
    from PIL import Image, ImageOps

    from app.services import local_fill
    from app.services.cutout_service import helper
    from app.services.video_magic_service import _reader
    if facts.media_type == 'image':
        with Image.open(facts.path) as opened:
            whole = ImageOps.exif_transpose(opened).convert('RGB')
        whole.thumbnail((PLACE, PLACE), Image.LANCZOS)
        rgb = np.asarray(whole)
    else:
        share = min(1.0, PLACE / max(facts.width or 2, facts.height or 2))
        size = tuple(max(2, round((side or 2) * share / 2) * 2) for side in (facts.width, facts.height))
        at = min(max(0.0, at), max(0.0, (facts.duration or 0) - 0.1))
        read = _reader(facts, at, at + 0.5, size, 'rgb24')
        try:
            data = read.stdout.read(size[0] * size[1] * 3)
        finally:
            read.kill()
            read.wait()
        if len(data) < size[0] * size[1] * 3:
            raise ValueError('The other place could not be read.')
        rgb = np.frombuffer(data, np.uint8).reshape(size[1], size[0], 3)
    height, width = rgb.shape[:2]
    out = subprocess.run([*(finder or [str(helper())]), str(width), str(height), 'all'], input=rgb.tobytes(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    if len(out) < width * height:
        raise RuntimeError('Could not find the people in the other place.')
    reach = max(5, round(max(width, height) * 0.02)) | 1
    hidden = cv2.dilate((np.frombuffer(out[:width * height], np.uint8).reshape(height, width) > 60).astype(np.uint8), np.ones((reach, reach), np.uint8))
    if hidden.mean() > TOO_MUCH or (hidden.any() and run is None and not local_fill.available()):
        return cv2.GaussianBlur(rgb, (0, 0), max(width, height) * 0.05)
    return np.asarray(local_fill.fill(Image.fromarray(rgb), Image.fromarray(hidden * 255), run)) if hidden.any() else rgb


def light_of_place(rgb: np.ndarray) -> tuple[float, float, float]:
    """The light there, for whoever is seen in it: its mean colour, as bright as it is."""
    mean = np.asarray(rgb, np.float32).reshape(-1, 3).mean(axis=0) / 255
    return tuple(float(each) for each in np.clip(0.25 + 1.1 * mean, 0, 1.2))
