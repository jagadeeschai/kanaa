"""Fly through the scenes: at the end of a living picture the camera dives on into it, past its people and what stands
near, and its distance opens onto the next picture, which draws nearer until it is exactly where its own shot begins.

It is the tail of the first picture's made video (living_picture_service), so the cut after it is a plain one and
nothing on the timeline moves. Both pictures are drawn from their own layers (living_render.swift, its Flight), so
what passes the camera is the people and things themselves. A moving camera blurs: each frame is the average of a few
moments while its shutter is open.
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np

SECONDS = 2.0  # From the first pull forward to the next picture at rest; a short shot has less (frontend/src/timeline/flights.ts).
SHUTTER, MOMENTS = 0.6, 8  # The shutter is open this much of each frame, seen at this many moments.
GROWS = (2.4, 6.0, 16.0)  # How much larger the scene, what stands in it and the people are as the camera passes them.
FAR_BACK = 0.78  # How small the next picture is when it is first seen.
SOFT = (0.030, 0.055)  # How far out of focus things and people are as they pass the lens, as a share of the frame.
FLIGHT = '<16f'  # living_render's Flight.
PLAIN = struct.pack(FLIGHT, *[0.0] * 16)
MOMENT = '<4f'  # Its share of the frame, whether it is the frame's first, whether its last.

RECORD = 2 * 128 + struct.calcsize(FLIGHT) + struct.calcsize(MOMENT)  # Two of living_render's Frames, a Flight and a moment.


def _smooth(a: float, b: float, x: float) -> float:
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def heading(folder: Path, view: tuple[float, ...] = (0.0, 0.0, 1.0, 1.0)) -> list[float]:
    """Where the camera heads, in shares of the picture: into the open distance, clear of people, near the middle of
    the part that shows (`view`: left, top, right, bottom)."""
    import cv2

    def small(name: str) -> np.ndarray:
        return cv2.resize(cv2.imread(str(folder / name), cv2.IMREAD_UNCHANGED), (320, 180), interpolation=cv2.INTER_AREA)
    near = small('back-near.png').astype(np.float32) / 65535
    covered = np.maximum(small('front.png')[..., 3], small('middle.png')[..., 3]) > 60
    clear = cv2.distanceTransform((~covered).astype(np.uint8), cv2.DIST_L2, 5)
    y, x = np.mgrid[0:180, 0:320]
    x, y = (x + 0.5) / 320, (y + 0.5) / 180
    near_by, far_off = float(np.percentile(near, 80)), float(np.percentile(near, 5))
    far = 1 - np.clip((near - far_off) / max(1e-3, near_by - far_off), 0, 1)
    left, top, right, bottom = view
    off = np.hypot((x - (left + right) / 2) / (0.30 * (right - left)), (y - (top + 0.42 * (bottom - top))) / (0.24 * (bottom - top)))
    score = cv2.GaussianBlur(far, (0, 0), 8) + 0.8 * np.clip(clear / 45, 0, 1) - 0.55 * off ** 2
    row, column = np.unravel_index(int(np.argmax(score)), score.shape)
    return [round(float(x[row, column]), 4), round(float(y[row, column]), 4)]


def flight(u: float, at: list[float], width: int, height: int, place: tuple[float, ...], reach: float = 1.0) -> bytes:
    """The camera `u` (0..1) of the way through. `place`: the next picture's pixel for this picture's pixel p is
    p · scale + (x, y), so that they line up on the frame where one shot hands over to the other.
    `reach`: how wide the part that shows is, as a share of the picture."""
    pull = u ** 2.1
    scales = [math.exp(math.log(most) * pull * (1.0 if n else 1.1)) for n, most in enumerate(GROWS)]
    opened = _smooth(0.22, 0.80, u) if u < 1 else 1.0
    here = 1 - (1 - FAR_BACK) * (1 - _smooth(0.12, 1.0, u)) ** 1.9
    near = [_smooth(1.35, 2.8, scales[1]), _smooth(1.35, 2.9, scales[2])]  # How near the lens: 1 is right at it.
    keep = [1 - _smooth(1.9, 3.4, scales[1]), 1 - _smooth(2.1, 4.2, scales[2])]
    soft = [most * share * max(width, height) for most, share in zip(SOFT, near)]
    return struct.pack(FLIGHT, 1.0, *scales, at[0] * width, at[1] * height, opened, here, *place, *keep, reach * width, *soft)


def resolved(asked: str) -> dict:
    """What a `fly` of a living link (timeline_schema.Flight, as JSON) says, with the next picture's file and how its own
    video was made. Raises when that picture is no longer in Kanaa."""
    from app.services.living_picture_service import choice_of
    from app.services.media_service import get_media
    fly = json.loads(asked)
    picture = Path(get_media(int(fly['next']['original_media_id']))['absolute_path'])
    if not picture.is_file():
        raise ValueError('The next picture is missing.')
    return {'picture': picture, 'choice': choice_of({**fly['next'], 'fly': None}), 'length': round(float(fly['length']), 2),
            'at': round(float(fly['at']), 3), 'begin': round(float(fly['begin']), 3), 'lasts': round(float(fly['lasts']), 3),
            'speed': round(float(fly.get('speed', 1)), 4), 'place': tuple(round(float(value), 4) for value in fly['place']),
            'view': tuple(round(float(value), 4) for value in fly['view'])}


def named(fly: dict) -> list:
    """What it adds to the made video's name."""
    from app.services.asset_service import content_key
    return ['fly', content_key(fly['picture']), list(fly['choice'][:8]) + [light for light in fly['choice'][8:] if light and light != 'none'], fly['length'], fly['at'], fly['begin'], fly['lasts'], fly['speed'], list(fly['place']), list(fly['view'])]


def records(here: bytes, onward: bytes, size: int, fly: dict, fps: float, facts: dict, folder: Path) -> bytes:
    """Every frame of the video as living_render reads it with two pictures: `here` and `onward` are the cameras of
    this shot and the next one, `size` bytes a frame. `facts` and `folder`: this picture's."""
    at, reach = heading(folder, fly['view']), fly['view'][2] - fly['view'][0]
    total, following = len(here) // size, len(onward) // size
    plain, only = onward[:size] + PLAIN, struct.pack(MOMENT, 1.0, 1.0, 1.0, 0.0)
    out = []
    for index in range(total):
        mine = here[index * size:(index + 1) * size]
        gone = (index / fps - (fly['at'] - fly['lasts'])) / fly['lasts']
        if gone <= 0:
            out.append(mine + plain + only)
            continue
        there = min(following - 1, max(0, round((fly['begin'] + (index / fps - fly['at']) * fly['speed']) * fps)))
        theirs = onward[there * size:(there + 1) * size]
        moments = MOMENTS if gone < 1 else 1
        for moment in range(moments):
            back = SHUTTER * (1 - (moment + 0.5) / moments) / (fly['lasts'] * fps) if gone < 1 else 0.0
            out.append(mine + theirs + flight(min(1.0, max(0.0, gone - back)), at, facts['width'], facts['height'], fly['place'], reach)
                       + struct.pack(MOMENT, 1 / moments, float(moment == 0), float(moment == moments - 1), 0.0))
    return b''.join(out)



def framed(here: dict, onward: dict, frame: tuple[int, int], sizes: tuple[tuple[float, float], tuple[float, float]]) -> dict:
    """A Flight's `place` and `view`, from how the two clips lie in the video's frame (`x`, `y` and `scale` of their
    transforms) and the sizes of their pictures. Mirrors framedFor in flights.ts."""
    fits = [min(frame[0] / width, frame[1] / height) * clip['scale'] for clip, (width, height) in zip((here, onward), sizes)]
    at = [((here[key] - onward[key]) * frame[n] - sizes[0][n] / 2 * fits[0]) / fits[1] + sizes[1][n] / 2 for n, key in enumerate(('x', 'y'))]
    spans = [(0.5 - here[key] * frame[n] / (sizes[0][n] * fits[0]), frame[n] / (sizes[0][n] * fits[0])) for n, key in enumerate(('x', 'y'))]
    edges = [min(1.0, max(0.0, start + share * span)) for share in (0, 1) for start, span in spans]
    return {'place': [round(fits[0] / fits[1], 4), round(at[0], 2), round(at[1], 2)], 'view': [round(value, 4) for value in edges]}
