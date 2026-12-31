"""Scenes in the letters: all the photos hang edge to edge on one great wall. The camera whips from one to the next, faster
and faster, then draws back; the light goes out everywhere but inside the letters of a title, and the letters turn to metal
with the scenes still moving in them. Drawn on the GPU (native/letter_film.swift) once per photos, words, look and size, as
one video. No CPU version.

`plan` decides everything that can be decided without a GPU: which photo hangs where, when the camera reaches each, and how
far the light has gone. One unit is the height of a photo on the wall; at distance 1 a photo fills the frame. A photo is
never cut to the next: the wall passes, so nothing flashes, and pictures much brighter than the rest are held back a little
while they rush by."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Callable

import numpy as np

from app.core.config import settings
from app.services.title_sequence_service import FONTS, _clean, _smooth, _step, film, rows

SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'letter_film.swift'
VERSION = 4
PRINTED = 1  # Of the white borders, for the names of the videos that have them.
STYLES = ('red', 'gold', 'silver')
FEWEST, MOST = 3, 40
VISITS = 24  # Photos it stops at; the others are seen on the wall.
LEAST_RUN, MOST_RUN = 3.0, 14.0  # Seconds from photo to photo.
FIRST, LAST = .95, .22  # The longest and the shortest it stays with one.
BACK, WRITTEN, TURNED, HELD = 2.6, 1.5, 1.4, 2.3  # Drawing back, the light leaving, the letters turning to metal, the title.
ENDING = BACK + WRITTEN + TURNED + HELD
MOST_BACK = 12.0  # Drawing back can be slower than BACK, to look at the whole wall for longer.
OVER_TALL = 3.1  # A portrait painted on the wall while the camera draws back: how many photos high.
MOMENTS, MOST_MOMENTS = 8, 48
SHUTTER = .5
FAR = 5.6  # How many photos high the frame is when the title is read.
WIDE, TALL_SHARE = .86, .58  # Of the frame, for the title.


def length_for(run: float, hold: float | None = None, back: float | None = None) -> float:
    return run + ENDING - HELD + (hold or HELD) - BACK + (back or BACK)


def run_for(seconds: float, hold: float | None = None, back: float | None = None) -> float:
    return seconds - ENDING + HELD - (hold or HELD) + BACK - (back or BACK)


def arrivals(count: int, run: float, beats: list[float] | None = None) -> list[float]:
    """When the camera reaches each photo it stops at: quicker each time, on the song's beats where there are any."""
    most = min(count, VISITS)
    gaps: list[float] = []
    first = min(FIRST, .3 + .08 * run)  # A short run is quick from the start.
    for stops in range(most, 0, -1):  # As many as there is time for, from slow to quick.
        gaps = [first * (LAST / first) ** (n / max(1, stops - 1)) for n in range(stops)]
        if sum(gaps) <= run + 1e-6 or stops == 1:
            break
    scale = run / sum(gaps)
    at = [0.0, *np.cumsum([gap * scale for gap in gaps])[:-1].tolist()]
    if beats:
        grid = sorted({round(value, 4) for one, two in zip(beats, beats[1:]) for value in (one, (one + two) / 2)} | {round(beats[-1], 4)})
        kept = [0.0]
        for when in at[1:]:
            near = min(grid, key=lambda beat: abs(beat - when))
            when = near if abs(near - when) < .3 else when
            if when - kept[-1] >= .19 and when < run - .15:
                kept.append(when)
        at = kept
    return [round(value, 4) for value in at]


def places(count: int) -> list[tuple[int, int]]:
    """A path over the wall that ends in the middle, a neighbour each time, turning often."""
    path, spot, way, leg = [(0, 0)], (0, 0), 0, 1
    ways = ((1, 0), (0, 1), (-1, 0), (0, -1))
    while len(path) < count:
        for _ in range(2):
            for _ in range(leg):
                spot = (spot[0] + ways[way][0], spot[1] + ways[way][1])
                path.append(spot)
            way = (way + 1) % 4
        leg += 1
    return path[:count][::-1]


def wall(count: int, stops: int, seed: float = 3.0) -> list[list[int]]:
    """Which photo hangs at each place, rows of a square with the middle in the middle: those it stops at on its path, the
    others round them, again and again as far as the frame can see, and never one beside itself."""
    half = 9
    hung = {place: n for n, place in enumerate(places(stops))}
    used = [0] * count
    for n in hung.values():
        used[n] += 1
    rest = sorted(((x, y) for x in range(-half, half + 1) for y in range(-half, half + 1) if (x, y) not in hung), key=lambda p: (max(abs(p[0]), abs(p[1])), math.atan2(p[1], p[0])))
    random = np.random.default_rng(int(seed * 1000))
    for x, y in rest:
        beside = [(x + dx, y + dy) for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2) if (dx, dy) != (0, 0)]
        near = {hung[p] for p in beside if p in hung and max(abs(p[0] - x), abs(p[1] - y)) == 1}
        far = {hung[p] for p in beside if p in hung}
        choice = min(range(count), key=lambda n: ((n in near) * 100 + (n in far) * 3 + used[n], random.random()))
        hung[(x, y)] = choice
        used[choice] += 1
    return [[hung[(x, y)] for x in range(-half, half + 1)] for y in range(-half, half + 1)]


def on_wall(camera: list[float], u: float, v: float, aspect: float) -> list[float]:
    """Where on the wall a place of the frame looks, as `ray` in letter_film.swift does."""
    x, y, away, yaw, pitch, roll = camera
    a, b = (u - .5) * aspect, .5 - v
    a, b = a * math.cos(roll) - b * math.sin(roll), a * math.sin(roll) + b * math.cos(roll)
    b, c = b * math.cos(pitch) + math.sin(pitch), -b * math.sin(pitch) + math.cos(pitch)
    a, c = a * math.cos(yaw) + c * math.sin(yaw), -a * math.sin(yaw) + c * math.cos(yaw)
    return [round(x + a / c * away, 4), round(y + b / c * away, 4)]


def plan(photos: list[dict], words: str, seconds: float, fps: float, width: int, height: int, style: str = 'red', beats: list[float] | None = None, hold: float | None = None, seed: float = 3.0, back: float | None = None, over: str | None = None, printed: bool = False) -> dict:
    """The wall and every frame's cameras and light. `photos`: {path, focus?} each, in the order they are seen; `beats`: the
    song's, in seconds from the start of it; `hold`: how long the title stays; `back`: how long the camera takes to draw
    back; `over`: a picture with a clear ground painted on the wall meanwhile, a portrait; `printed`: the scenes become
    photos with a white border as the camera leaves them."""
    words, aspect, run = _clean(words), width / height, run_for(seconds, hold, back)
    if not FEWEST <= len(photos) <= MOST or style not in STYLES or not words:
        raise ValueError(f'It is made of a title and {FEWEST} to {MOST} photos.')
    if not LEAST_RUN - 1e-3 <= run <= MOST_RUN + 1e-3:
        raise ValueError('This is too short or too long.')
    lasts = back or BACK
    if not BACK <= lasts <= MOST_BACK:
        raise ValueError('This is too short or too long.')
    at = arrivals(len(photos), run, beats)
    path = places(len(at))
    # Where the camera is over the wall, in photos: it stays with one, then whips to the next, there as the beat falls.
    fine = 240
    t = np.arange(int((seconds + 1) * fine)) / fine
    x, y = np.zeros_like(t) + path[0][0], np.zeros_like(t) + path[0][1]
    away = np.full_like(t, .94)
    for n in range(1, len(at)):
        whip = min(.30, (at[n] - at[n - 1]) * .62)
        share = _step(at[n] - whip * .72, at[n] + whip * .28, t)
        x += (path[n][0] - path[n - 1][0]) * share
        y += (path[n][1] - path[n - 1][1]) * share
        away += .16 * np.sin(np.pi * share) ** 2
    ends = [*at[1:], run]
    for start, end in zip(at, ends):  # A slow push while it stays.
        inside = (t >= start) & (t < end)
        away[inside] -= .05 * ((t[inside] - start) / max(.3, end - start))
    away, x, y = _smooth(away, .035 * fine), _smooth(x, .012 * fine), _smooth(y, .012 * fine)
    # Slower than usual, most of the way goes at once and the rest slowly, so that the wall is seen whole for long.
    gone, slow = _step(run, run + lasts, t), min(1.0, (lasts - BACK) / 3)
    gone = gone * (1 - slow) + (.62 * _step(run, run + 1.8, t) + .38 * gone) * slow
    gone = gone - .035 * _step(run + lasts * .8, seconds + 1, t)  # Never at rest: once read, the title comes on slowly.
    away = np.exp(np.log(away) * (1 - gone) + math.log(FAR) * gone)
    lean = np.sin(np.pi * _step(run - .2, run + lasts + 1.6, t))
    yaw, pitch, roll = .30 * lean, -.12 * lean, -.05 * lean
    x, y = x + .30 * np.sin((t - run) * .5) * gone, y + .12 * np.sin((t - run) * .37) * gone  # The scenes go on moving in the letters.
    tracks = [x * aspect, -y, away, yaw, pitch, roll]
    written = _step(run + lasts - BACK * .45, run + lasts + WRITTEN, t)
    turned = _step(run + lasts + WRITTEN * .7, run + lasts + WRITTEN + TURNED, t)
    painted = _step(run + lasts * .08, run + lasts * .08 + 1.3, t) * (1 - _step(run + lasts - 2.1, run + lasts - .7, t)) if over else 0 * t
    bordered = _step(run - .1, run + .9, t) if printed else 0 * t  # Out of nothing: while the camera is with a scene it fills the frame.

    # In the middle of the frame, a little above it, half way through its time.
    spot = on_wall([float(np.interp(run + lasts * .5, t, track)) for track in tracks], .5, .43, aspect)

    def camera(when: float) -> list[float]:
        return [round(float(np.interp(max(0.0, when), t, track)), 5) for track in tracks]
    frames = []
    for index in range(max(1, round(seconds * fps))):
        when = index / fps
        here, there = camera(when - .5 / fps * SHUTTER), camera(when + .5 / fps * SHUTTER)
        rush = (math.hypot(here[0] - there[0], here[1] - there[1]) + abs(here[2] - there[2]) * .5) / here[2]
        many = int(min(MOST_MOMENTS, max(MOMENTS, rush * 260)))
        frames.append({'cameras': [camera(when + SHUTTER / fps * (n / many - .5)) for n in range(many)], 'seconds': round(when, 4),
                       'written': round(float(np.interp(when, t, written)), 4), 'turned': round(float(np.interp(when, t, turned)), 4), 'painted': round(float(np.interp(when, t, painted)), 4), 'printed': round(float(np.interp(when, t, bordered)), 4),
                       'rush': round(float(np.clip((when - run * .35) / (run * .4), 0, 1) * (1 - _step(run, run + BACK * .5, np.array(when)))), 4),
                       'fade': round(float(_step(0, .25, np.array(when + 1 / fps)) * (1 - _step(seconds - .7, seconds - 1 / fps, np.array(when)))), 4)})
    lines = rows(words) if width > height else words.split(' ')
    return {'width': width, 'height': height, 'seed': seed, 'style': style, 'fonts': [str(path) for path in sorted(FONTS.glob('*.ttf'))], 'latin': 'Inter-Bold', 'tamil': 'Catamaran-Bold',
            'photos': [{'path': photo['path'], 'focus': [round(float(value), 4) for value in photo.get('focus') or (.5, .45)]} for photo in photos], 'near': len(at), 'wall': wall(len(photos), len(at), seed),
            'lines': lines, 'far': FAR, 'over': over or '', 'overAt': [*spot, OVER_TALL], 'room': [WIDE, TALL_SHARE], 'frames': frames}


def target_path(photos: list[str], words: str, seconds: float, fps: float, width: int, height: int, style: str, beats: list[float] | None = None, hold: float | None = None, back: float | None = None, over: str | None = None, printed: bool = False) -> Path:
    """`photos` (and `over`) name the pictures themselves (their contents), so the same ones in the same order are made once."""
    ident = json.dumps([VERSION, photos, _clean(words), round(seconds, 3), fps, width, height, style, [round(beat, 3) for beat in beats or []], round(hold or HELD, 3), *([round(back or BACK, 3), over] if back or over else []), *(['printed', PRINTED] if printed else [])], ensure_ascii=False)
    return settings.data_dir / 'media' / f'letters-{hashlib.sha256(ident.encode()).hexdigest()[:20]}.mp4'


def make(target: Path, photos: list[dict], words: str, seconds: float, fps: float, width: int, height: int, style: str = 'red',
         on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False, beats: list[float] | None = None, hold: float | None = None, back: float | None = None, over: str | None = None, printed: bool = False) -> Path:
    if target.is_file():
        return target
    return film(SOURCE, plan(photos, words, seconds, fps, width, height, style, beats, hold, back=back, over=over, printed=printed), target, fps, 'the scenes in the letters', on_progress, should_cancel)
