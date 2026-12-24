"""A storybook: photos on the pages of a book that lies on a table under a lamp and turns by itself. The cover opens, the
camera goes from page to page as they turn, and at the end the pages run back and the book closes. Drawn on the GPU
(native/storybook.swift) once per photos, captions, words, look and size, as one video. No CPU version.

`plan` decides everything that can be decided without a GPU: how each photo lies on its page, how far every sheet has
turned, and where the camera is and focuses at every moment. One unit is a share of the frame, as in the memory gallery:
a thing 2 units away fills the frame's height when it is 2 units tall."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Callable

import numpy as np

from app.core.config import settings
from app.services.memory_gallery_service import EACH, FEWEST, HANDWRITING, LEAST_EACH, LOOKS, MOST, MOST_EACH, noted
from app.services.title_sequence_service import FONTS, LATIN, _clean, _smooth, _step, film, rows

SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'storybook.swift'
VERSION = 1
STYLES = ('classic', 'wedding', 'playful')
OPENING, OPENING_WORDS = 3.2, 4.4  # The closed book, then its cover opens: longer when there are words on it.
OPENS = 1.7  # Seconds the cover takes,
TURNS = 1.55  # a page takes at most,
RUNS = 1.5  # all of them take to run back at the end,
SHUTS = 1.35  # and the cover to close.
CLOSING = 5.2  # From the last photo: drawing back, all of that, and a moment with the closed book.
MOMENTS, MOST_MOMENTS = 28, 72
SHUTTER = 0.5
LENS = 0.030
FOOT = 0.12  # Under every photo when any of them has a caption.


def length_for(photos: int, words: bool, each: float = EACH) -> float:
    return round((OPENING_WORDS if words else OPENING) + photos * each + CLOSING, 3)


def each_for(photos: int, words: bool, seconds: float) -> float:
    """How long each photo has in a book of `seconds`."""
    return (seconds - (OPENING_WORDS if words else OPENING) - CLOSING) / photos


def page_size(aspect: float) -> tuple[float, float]:
    """A page that suits the frame: a wide album for a wide one, a tall one for a tall one."""
    return (1.30, 1.05) if aspect > 1.2 else (1.0, 1.32) if aspect < 0.8 else (1.12, 1.12)


def mounted(photos: list[dict], notes: list[str], page: tuple[float, float]) -> tuple[list[dict], float]:
    """How each photo lies on its page, and the room under it for a caption."""
    foot = FOOT if any(notes) else 0.0
    laid = []
    for index, (photo, note) in enumerate(zip(photos, notes)):
        shape = min(3.0, max(0.33, photo['width'] / photo['height']))
        wide = min(page[0] * 0.85, (page[1] * 0.85 - foot) * shape)
        laid.append({'picture': str(photo['path']), 'wide': round(wide, 4), 'tall': round(wide / shape, 4), 'up': round(foot / 2, 4), 'lean': round(0.013 * math.sin(index * 2.4 + .8), 4), 'note': note})
    return laid, foot


def lamps(page: tuple[float, float], seed: float) -> list[list[float]]:
    """A string of small lamps lying behind the book, and more of them far off."""
    luck = np.random.default_rng(int(seed * 65536))
    out = []
    for n in range(46):
        x = -3.4 + 6.8 * n / 45
        out.append([round(x, 3), .03, round(page[1] / 2 + .42 + .16 * math.sin(x * 2.3 + 1) + .05 * math.sin(x * 7), 3), .011])
    for _ in range(70):
        out.append([round(float(luck.uniform(-9, 9)), 2), round(float(luck.uniform(.1, 3.4)), 2), round(float(luck.uniform(4.5, 11)), 2), round(float(luck.uniform(.03, .06)), 3)])
    return out


def turning(photos: int, begin: float, each: float) -> Callable[[float], list[float]]:
    """How far the cover and each sheet have turned at a time: 0 lies on the right, 1 on the left. A sheet has a photo on
    each side; the first page, on the right, is the first photo."""
    sheets, lasts = photos // 2, min(TURNS, each * 0.48)
    back = begin + photos * each - each * (1 - LOOKS) * .5 + .75  # They run back one after another, the last turned first.
    apart = (RUNS - .85) / (sheets - 1) if sheets > 1 else 0
    shut = back + RUNS - .25
    gentle = lambda share: share * share * share * (share * (share * 6 - 15) + 10)  # noqa: E731
    part = lambda when, start, long: min(1.0, max(0.0, (when - start) / long))  # noqa: E731

    def at(when: float) -> list[float]:
        cover = gentle(part(when, begin - OPENS - .25, OPENS)) - gentle(part(when, shut, SHUTS))
        out = [cover]
        for sheet in range(sheets):
            start = begin + (2 * sheet + LOOKS) * each - .10
            out.append(part(when, start, lasts) - part(when, back + apart * (sheets - 1 - sheet), .85))
        return [round(max(0.0, value), 5) for value in out]
    return at


def plan(photos: list[dict], words: str, seconds: float, fps: float, width: int, height: int, style: str = 'classic', seed: float = .37, captions: list[str] | None = None) -> dict:
    """What is on which page, and every frame's cameras and pages. `photos`: {path, width, height} each, in order."""
    words, aspect = _clean(words), width / height
    if not FEWEST <= len(photos) <= MOST or style not in STYLES:
        raise ValueError(f'A storybook has {FEWEST} to {MOST} photos.')
    each = each_for(len(photos), bool(words), seconds)
    if not LEAST_EACH - 1e-6 <= each <= MOST_EACH + 1e-6:
        raise ValueError('This storybook is too short or too long for its photos.')
    begin, page, notes = (OPENING_WORDS if words else OPENING), page_size(aspect), noted(captions, len(photos))
    pages, foot = mounted(photos, notes, page)
    for index, one in enumerate(pages):
        one['writes'] = round(begin + each * index + .05, 3)
    turned = turning(len(photos), begin, each)

    # The camera looks at a point of the book from a distance: where across it, how far, from how high up, how turned.
    near = max(page[1] / .90, page[0] / (.84 * aspect))
    shut = max(page[1] * 1.75, page[0] * 1.45 / aspect)  # The closed book, with some of the table round it.
    whole = max(page[1] * 1.5, page[0] * 2.12 / aspect)
    middle = page[0] / 2
    keys = [(0.0, [middle, .05, shut * 1.10, -.76, -.10]), (max(.3, begin - OPENS - .5), [middle, .03, shut, -.86, -.05])]
    for index in range(len(photos)):
        start, side = begin + each * index, 1 if index % 2 == 0 else -1
        keys += [(start, [side * middle, -.015, near, -1.33, side * .030]), (start + each * LOOKS, [side * middle * .985, -.012, near * .955, -1.345, side * .012])]
    leave = begin + each * len(photos) - each * (1 - LOOKS) * .5
    keys = keys + [(leave, keys[-1][1]), (leave + 1.5, [middle * .25, 0, whole, -1.02, .02]), (seconds - 1.5, [middle, .03, shut * .98, -.88, .05]), (seconds + 1, [middle, .04, shut * 1.05, -.86, .06])]
    fine = 120
    t = np.arange(int((seconds + 1) * fine)) / fine
    times, values = np.array([key[0] for key in keys]), np.array([key[1] for key in keys])
    k = np.clip(np.searchsorted(times, t, 'right') - 1, 0, len(times) - 2)
    share = np.clip((t - times[k]) / (times[k + 1] - times[k]), 0, 1)
    looking = np.isin(k, [n for n in range(2, 2 + 2 * len(photos), 2)])
    eased = np.where(looking, share, share * share * share * (share * (share * 6 - 15) + 10))
    tracks = [_smooth(values[k, column] + (values[k + 1, column] - values[k, column]) * eased, sigma * fine) for column, sigma in enumerate((.18, .20, .20, .22, .22))]
    # It rises a little as it crosses, and well clear of a page that turns under it.
    turns = np.isin(k, [3 + 4 * n for n in range(len(photos) // 2)]) & (k < 2 * len(photos) + 1)
    crosses = np.isin(k, [5 + 4 * n for n in range(len(photos) // 2)]) & (k < 2 * len(photos) + 1)
    tracks[2] = tracks[2] + _smooth(np.sin(np.pi * share) ** 2 * (np.where(turns, max(.20 * near, page[0] * 1.55 - near), 0) + np.where(crosses, .05 * near, 0)), .08 * fine)
    x, z, away, pitch, yaw = tracks
    yaw, x = yaw + .008 * np.sin(t * .7), x + .004 * np.sin(t * .9 + 1)

    def camera(when: float) -> list[float]:
        px, pz, far, down, side = (float(np.interp(max(0.0, when), t, track)) for track in (x, z, away, pitch, yaw))
        ahead = (math.sin(side) * math.cos(down), math.sin(down), math.cos(side) * math.cos(down))
        return [round(value, 5) for value in (px - far * ahead[0], .05 - far * ahead[1], pz - far * ahead[2], side, down, 0.0)]
    frames = []
    for index in range(max(1, round(seconds * fps))):
        when = index / fps
        here, there = camera(when - .5 / fps), camera(when + .5 / fps)
        swept = max((abs(a - b) for a, b in zip(turned(when - .5 / fps), turned(when + .5 / fps))), default=0) * math.pi * page[0]
        rush = math.dist(here[:3], there[:3]) + .8 * swept
        many = int(min(MOST_MOMENTS, max(MOMENTS, rush * 520)))
        moments = [when + SHUTTER / fps * (n / many - .5) for n in range(many)]
        frames.append({'cameras': [camera(moment) for moment in moments], 'turns': [turned(moment) for moment in moments],
                       'focus': round(float(np.interp(when, t, away)), 4), 'lens': LENS, 'seconds': round(when, 4),
                       'fade': round(float(_step(0, .9, np.array(when + 1 / fps)) * (1 - _step(seconds - .8, seconds - 1 / fps, np.array(when)))), 4)})
    return {'width': width, 'height': height, 'seed': seed, 'style': style, 'fonts': [str(path) for path in sorted(FONTS.glob('*.ttf'))], 'latin': LATIN, 'tamil': 'Arima-Bold', 'hand': HANDWRITING,
            'page': list(page), 'thick': round(.050 + .0022 * len(photos), 4), 'foot': foot, 'pages': pages, 'title': rows(words) if words else [],
            'bulbs': lamps(page, seed), 'strewn': 60, 'frames': frames}


def target_path(photos: list[str], words: str, seconds: float, fps: float, width: int, height: int, style: str, captions: list[str] | None = None) -> Path:
    """`photos` name the pictures themselves (their contents), so the same ones in the same order are made once."""
    ident = json.dumps([VERSION, photos, _clean(words), round(seconds, 3), fps, width, height, style, noted(captions, len(photos))], ensure_ascii=False)
    return settings.data_dir / 'media' / f'storybook-{hashlib.sha256(ident.encode()).hexdigest()[:20]}.mp4'


def make(target: Path, photos: list[dict], words: str, seconds: float, fps: float, width: int, height: int, style: str = 'classic',
         on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False, captions: list[str] | None = None) -> Path:
    if target.is_file():
        return target
    return film(SOURCE, plan(photos, words, seconds, fps, width, height, style, captions=captions), target, fps, 'the storybook', on_progress, should_cancel)
