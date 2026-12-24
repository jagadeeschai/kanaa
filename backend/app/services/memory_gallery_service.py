"""A memory gallery: photos hang in the night air over still water, among lanterns and strings of lamps. The camera comes
down from above, flies from one photo to the next and looks at each, then draws back until all of them are seen. Drawn on
the GPU (native/memory_gallery.swift) once per photos, words, look and size, as one video. No CPU version.

`plan` decides everything that can be decided without a GPU: where each photo hangs, and where the camera is, looks and
focuses at every moment. One unit is a share of the frame: a thing 2 units away fills the frame's height when it is 2
units tall."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Callable

import numpy as np

from app.core.config import settings
from app.services.title_sequence_service import FONTS, LATIN, _clean, _smooth, _step, film, rows

SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'memory_gallery.swift'
VERSION = 1
STYLES = ('lamps', 'moon', 'rose')
FEWEST, MOST = 3, 20
OPENING, OPENING_WORDS = 2.2, 3.8  # Coming down to the first photo: longer when there are words to read.
EACH, LEAST_EACH, MOST_EACH = 3.4, 2.2, 6.0  # Seconds from one photo to the next.
LOOKS = 0.62  # This much of them it stays with the photo.
APART, ASIDE, TURNED = 3.3, 1.42, 0.46  # How far on the next one hangs, how far to the side, and how it is turned to the camera.
CLEAR = 0.45
WATER = -1.5
MOMENTS, MOST_MOMENTS = 28, 96
SHUTTER = 0.5
LENS = 0.050
AREA = 2.3  # Of a photo, whatever its shape.
EDGE = 0.045  # The paper round it, as in memory_gallery.swift.
FOOT = 0.17  # More paper under every photo when any of them has a caption.
HANDWRITING = 'Kavivanar-Regular'  # Tamil and English.
CAPTION = 40  # Letters: longer ones would be too small to read.


def closing(photos: int) -> float:
    """Drawing back past all of them at the end, and a moment to see them together."""
    return 3.6 + 0.2 * photos


def length_for(photos: int, words: bool, each: float = EACH) -> float:
    return round((OPENING_WORDS if words else OPENING) + photos * each + closing(photos), 3)


def each_for(photos: int, words: bool, seconds: float) -> float:
    """How long each photo has in a gallery of `seconds`."""
    return (seconds - (OPENING_WORDS if words else OPENING) - closing(photos)) / photos


def noted(captions: list[str] | None, photos: int) -> list[str]:
    """A caption for each photo, '' for none."""
    given = [_clean(caption, CAPTION) for caption in captions or []][:photos]
    return given + [''] * (photos - len(given))


def hang(sizes: list[tuple[int, int]], aspect: float, foot: float = 0.0) -> list[dict]:
    """Where each photo hangs, by turns to the right and the left, and where the camera stands to look at it. `foot`: the
    paper for a caption. A photo's place is the middle of its paper."""
    hung: list[dict] = []
    for index, (width, height) in enumerate(sizes):
        shape = min(2.4, max(0.45, width / height))
        tall = min(1.75, math.sqrt(AREA / shape))
        wide = min(2.25, tall * shape)
        tall = wide / shape
        side = 1 if index % 2 == 0 else -1
        away = max((tall + foot + 2 * EDGE * max(wide, tall)) / 0.84, (wide + 2 * EDGE * max(wide, tall)) / (0.88 * aspect))
        # Far enough on that the camera, looking at this one, has the one before it at its back.
        far = hung[-1]['at'][2] + max(APART, math.cos(TURNED) * away + math.sin(TURNED) * hung[-1]['wide'] / 2 + CLEAR) if hung else 0.0
        at = [side * (ASIDE * min(1.0, 0.45 + 0.55 * aspect) + 0.25 * max(0.0, wide - 1.6)), 0.10 + 0.12 * math.sin(index * 2.3), far]
        hung.append({'at': at, 'yaw': side * TURNED, 'wide': round(wide, 4), 'tall': round(tall, 4), 'sway': round(index * 1.9 % 6.28, 3), 'away': away,
                     'stand': [at[0] - math.sin(side * TURNED) * away, at[1] - 0.02, at[2] - math.cos(TURNED) * away]})
    return hung


def dressing(count: int, far: float, seed: float) -> tuple[list[dict], list[list[float]], list[list[float]]]:
    """Lanterns, the small lamps on their strings, and the cords: (lanterns, bulbs, cords)."""
    luck = np.random.default_rng(int(seed * 65536))
    lanterns, bulbs, cords = [], [], []
    for index, z in enumerate(np.arange(-4.0, far + 12, 1.55)):
        side = 1 if index % 2 else -1
        out = luck.uniform(2.9, 5.2)
        at = [round(side * out, 3), round(luck.uniform(0.2, 2.5), 3), round(float(z) + luck.uniform(-.5, .5), 3)]
        lanterns.append({'at': at, 'size': round(luck.uniform(0.15, 0.27), 3)})
        cords += [[at[0], at[1] + lanterns[-1]['size'] * .9, at[2], 0.004], [at[0], 6.0, at[2], 0.004]]
    # Strings of lamps swing from post to post along both sides, and now and then across.
    def string(a, b, sag, every=0.21):
        length = math.dist(a, b)
        steps = max(6, int(length / every))
        points = [[a[k] + (b[k] - a[k]) * n / steps - (sag * 4 * (n / steps) * (1 - n / steps) if k == 1 else 0) for k in range(3)] for n in range(steps + 1)]
        for n, point in enumerate(points):
            bulbs.append([round(value, 3) for value in (point[0], point[1] - .035, point[2])] + [0.014])
            if n:
                cords.extend([[*points[n - 1], 0.0035], [*point, 0.0035]])
    posts = np.arange(-6.0, far + 16, 4.4)
    for side in (-1, 1):
        for a, b in zip(posts, posts[1:]):
            string([side * 3.4, 2.45, float(a)], [side * 3.4, 2.45, float(b)], .55)
    for z in posts[2:]:
        string([-3.4, 2.45, float(z)], [3.4, 2.45, float(z)], .62)
    # Small lamps afloat on the water, more of them near the photos.
    for _ in range(60 + count * 14):
        side = luck.choice([-1, 1])
        bulbs.append([round(float(side * (0.5 + 6.5 * luck.random() ** 1.4)), 2), round(WATER + .014, 3), round(float(luck.uniform(-6, far + 12)), 2), round(float(luck.uniform(.018, .034)), 3)])
    # Far off between the trees, too small and soft to be anything but light.
    for _ in range(150):
        side = luck.choice([-1, 1])
        bulbs.append([round(float(side * luck.uniform(7, 20)), 2), round(float(WATER + luck.uniform(.1, 2.6)), 2), round(float(luck.uniform(0, far + 30)), 2), round(float(luck.uniform(.02, .045)), 3)])
    return lanterns, bulbs, cords


def plan(photos: list[dict], words: str, seconds: float, fps: float, width: int, height: int, style: str = 'lamps', seed: float = .37, captions: list[str] | None = None) -> dict:
    """What hangs where, and every frame's cameras. `photos`: {path, width, height} each, in order."""
    words, aspect = _clean(words), width / height
    if not FEWEST <= len(photos) <= MOST or style not in STYLES:
        raise ValueError(f'A gallery has {FEWEST} to {MOST} photos.')
    each = each_for(len(photos), bool(words), seconds)
    if not LEAST_EACH - 1e-6 <= each <= MOST_EACH + 1e-6:
        raise ValueError('This gallery is too short or too long for its photos.')
    notes = noted(captions, len(photos))
    foot = FOOT if any(notes) else 0.0
    hung, begin = hang([(photo['width'], photo['height']) for photo in photos], aspect, foot), (OPENING_WORDS if words else OPENING)
    back = max(5.4, 4.6 / min(1.0, aspect))  # A tall frame sees less to the sides, so it stands further off.
    wide_in, wide_out = [0.0, 1.55, -back - 1.2], [0.0, 2.05, -back - 2.4]

    # Where it is, turns to and focuses, at the times that matter; the way between is smoothed.
    keys: list[tuple[float, list[float]]] = [(0.0, [*wide_in, 0.0, -0.17, back - (.4 if words else -1.2)]), (max(0.4, begin - 1.7), [wide_in[0], wide_in[1] - .30, wide_in[2] + .55, 0.0, -0.14, back - (.9 if words else -.6)])]
    for index, photo in enumerate(hung):
        start, x, y, z = begin + each * index, *photo['stand']
        turned = photo['yaw']
        nearer = photo['away'] * .075  # It drifts closer while it looks.
        ahead = [math.sin(turned) * nearer, 0, math.cos(turned) * nearer]
        keys += [(start, [x, y, z, turned, 0.0, photo['away']]), (start + each * LOOKS, [x + ahead[0], y, z + ahead[2], turned, 0.0, photo['away'] - nearer])]
    leave = begin + each * len(hung) - each * (1 - LOOKS) * .5
    rest = seconds - 2.0
    keys = [key for key in keys if key[0] < leave] + [(rest, [*wide_out, 0.0, -0.165, back + 1.3]), (seconds + 1, [wide_out[0], wide_out[1] + .06, wide_out[2] - .22, 0.0, -0.165, back + 1.5])]
    fine = 120
    t = np.arange(int((seconds + 1) * fine)) / fine
    times, values = np.array([key[0] for key in keys]), np.array([key[1] for key in keys])
    # Eased from key to key, so it leaves and arrives gently, then smoothed so no corner is ever felt.
    k = np.clip(np.searchsorted(times, t, 'right') - 1, 0, len(times) - 2)
    share = np.clip((t - times[k]) / (times[k + 1] - times[k]), 0, 1)
    staying = np.isin(k, [n for n in range(len(keys) - 1) if times[n + 1] - times[n] > each * LOOKS * .98 and 2 <= n < 2 + 2 * len(hung) and (n % 2 == 0)])
    eased = np.where(staying, share, share * share * share * (share * (share * 6 - 15) + 10))
    tracks = [_smooth(values[k, column] + (values[k + 1, column] - values[k, column]) * eased, sigma * fine) for column, sigma in enumerate((.20, .22, .20, .20, .24, .16))]
    x, y, z, yaw, pitch, focus = tracks
    yaw = yaw + .010 * np.sin(t * .7)
    y = y + .012 * np.sin(t * .9 + 1)
    roll = np.clip(-_smooth(np.gradient(yaw, 1 / fine), .18 * fine) * .045, -.06, .06)

    at = lambda track, when: float(np.interp(when, t, track))  # noqa: E731
    frames = []
    for index in range(max(1, round(seconds * fps))):
        when = index / fps
        here, there = ([at(track, moment) for track in (x, y, z)] for moment in (max(0, when - .5 / fps), when + .5 / fps))
        rush = math.dist(here, there) + 1.5 * abs(at(yaw, when + .5 / fps) - at(yaw, max(0, when - .5 / fps)))
        many = int(min(MOST_MOMENTS, max(MOMENTS, rush * 700)))
        frames.append({'cameras': [[round(at(track, max(0.0, when + SHUTTER / fps * (n / many - .5))), 5) for track in (x, y, z, yaw, pitch, roll)] for n in range(many)],
                       'focus': round(max(.6, at(focus, when)), 4), 'lens': LENS, 'seconds': round(when, 4),
                       'fade': round(float(_step(0, .9, np.array(when + 1 / fps)) * (1 - _step(seconds - .8, seconds - 1 / fps, np.array(when)))), 4),
                       'words': round(float(max(_step(.3, 1.3, np.array(when)) * (1 - _step(begin - 1.2, begin - .55, np.array(when))), _step(rest - .9, rest + .1, np.array(when)))), 4) if words else 0})
    lanterns, bulbs, cords = dressing(len(hung), hung[-1]['at'][2] + APART, seed)
    for photo in hung:  # Each hangs by two cords from its top corners.
        across, top = photo['wide'] * .40, photo['at'][1] + (photo['tall'] + foot) / 2 + .05
        for side in (-1, 1):
            px, pz = photo['at'][0] + side * across * math.cos(photo['yaw']), photo['at'][2] - side * across * math.sin(photo['yaw'])
            cords += [[px, top, pz, .0045], [px, 6.0, pz, .0045]]
    return {'width': width, 'height': height, 'seed': seed, 'style': style, 'water': WATER, 'fonts': [str(path) for path in sorted(FONTS.glob('*.ttf'))], 'latin': LATIN, 'tamil': 'Arima-Bold', 'hand': HANDWRITING, 'foot': foot,
            # Each caption is written as the camera comes to its photo.
            'prints': [{'picture': str(photo['path']), **{key: hung_[key] for key in ('at', 'yaw', 'wide', 'tall', 'sway')}, 'note': note, 'writes': round(begin + each * index - .25, 3)} for index, (photo, hung_, note) in enumerate(zip(photos, hung, notes))],
            'lanterns': lanterns, 'bulbs': bulbs, 'cords': cords,
            'words': {'lines': rows(words), 'at': [0.0, 1.78, -1.6], 'wide': 3.6, 'tall': 0.80} if words else None, 'frames': frames}


def target_path(photos: list[str], words: str, seconds: float, fps: float, width: int, height: int, style: str, captions: list[str] | None = None) -> Path:
    """`photos` name the pictures themselves (their contents), so the same ones in the same order are made once."""
    notes = noted(captions, len(photos))  # Left out when there are none, so older galleries keep their names.
    ident = json.dumps([VERSION, photos, _clean(words), round(seconds, 3), fps, width, height, style, *([notes] if any(notes) else [])], ensure_ascii=False)
    return settings.data_dir / 'media' / f'gallery-{hashlib.sha256(ident.encode()).hexdigest()[:20]}.mp4'


def make(target: Path, photos: list[dict], words: str, seconds: float, fps: float, width: int, height: int, style: str = 'lamps',
         on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False, captions: list[str] | None = None) -> Path:
    if target.is_file():
        return target
    return film(SOURCE, plan(photos, words, seconds, fps, width, height, style, captions=captions), target, fps, 'the memory gallery', on_progress, should_cancel)
