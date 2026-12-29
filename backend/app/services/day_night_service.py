"""Day to night in a living picture: what living_render.swift needs to know of a photo to let evening fall over it.

Its sky and the clouds in it, the colour its daylight has, where a moon can stand, and where lights come on: far off
across the land, small oil lamps on the ground by the people, or, when the picture ends above their feet, bulbs hanging
out of focus behind them. Worked out once a picture from its layers, and kept with them."""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np

VERSION = 1
DAYS = ('none', 'to-night', 'night', 'to-day', 'alive')  # Evening falls, it is night all through, or morning comes; or a picture at night already comes alive (night_alive_service.py).
DARK = 0.17  # The middle brightness of a picture that is at night already, whatever is in it,
MOONLIT = (0.33, 0.32, 0.5)  # and of one by moonlight, whose upper part is dim, and brighter only as it is bluer.
ALREADY = 'It is already dark in this picture. Choose one taken in daylight, or Night comes alive for this one.'
FALLS = (0.08, 0.76)  # Shares of the shot between which it goes from day to night,
LIGHTS = (0.44, 0.82)  # and between which the lights come on, one after another.
MOST = 96  # Lights a picture can have, as in living_render.
AFAR, OIL, BULB = 0, 1, 2
LAMP = '<8f'  # Where (shares), how near, how large (share of the long side), when it comes on (0..1), its kind, its own number, how bright.
HEAD = '<16f'  # living_render's Night.


def dark(rgb: np.ndarray) -> bool:
    small = rgb[::8, ::8].astype(np.float32) / 255
    light, top = small @ np.array([.2126, .7152, .0722], np.float32), len(small) // 4
    middle = float(np.median(light))
    blue = float((small[:top, :, 2] - small[:top, :, 0]).mean())
    return middle < DARK or (middle < MOONLIT[0] and blue > 0 and float(np.percentile(light[:top], 70)) < MOONLIT[1] + MOONLIT[2] * blue)


def night(day: str, share: float) -> tuple[float, float]:
    """How far night has fallen and how many of the lights are on, 0..1 each, `share` of the way through the shot."""
    if day == 'none':
        return 0.0, 0.0
    if day == 'night':
        return 1.0, 1.0
    if day == 'alive':
        return -1.0, 1.0  # Below nothing: living_render keeps the picture's own night.
    share = share if day == 'to-night' else 1 - share
    ease = lambda t: t * t * (3 - 2 * t)  # noqa: E731
    part = lambda ends: min(1.0, max(0.0, (share - ends[0]) / (ends[1] - ends[0])))  # noqa: E731
    return ease(part(FALLS)), part(LIGHTS)


def sky_of(back: np.ndarray, near: np.ndarray) -> np.ndarray:
    """Where the scene is sky, 0..1: as far away as anything is, joined to the top of the picture, up to the land's own edge."""
    import cv2
    height, width = near.shape
    far = near < 0.007
    _, labels = cv2.connectedComponents(far.astype(np.uint8))
    tops = [label for label in np.unique(labels[:max(2, height // 40)]) if label]
    rough = np.isin(labels, tops) & far
    if rough.mean() < 0.01:
        return np.zeros((height, width), np.float32)
    small = (max(2, width // 2), max(2, height // 2))
    lab = cv2.cvtColor(cv2.resize(back, small, interpolation=cv2.INTER_AREA).astype(np.float32) / 255, cv2.COLOR_BGR2LAB)
    cover, depth = (cv2.resize(what.astype(np.float32), small, interpolation=cv2.INTER_AREA) for what in (rough, near))
    # Between leaves and round them the nearness is the tree's, but what is seen there is still the sky. Its colour there,
    # carried in from the open sky, against the darkest of what stands there: how far each pixel is from one to the other.
    around, colour = np.zeros_like(cover), np.zeros_like(lab)
    for reach in (small[0] / 25, small[0] / 70):  # From farther off only where nothing nearer is known.
        here = cv2.GaussianBlur(cover, (0, 0), reach)
        known = np.clip(here / .1, 0, 1)
        colour = colour * (1 - known[..., None]) + known[..., None] * cv2.GaussianBlur(lab * cover[..., None], (0, 0), reach) / (here[..., None] + 1e-4)
        around = np.maximum(around, here)
    leaf = cv2.blur(cv2.erode(lab[..., 0], np.ones((25, 25), np.uint8)), (25, 25))
    between = np.clip(((lab[..., 0] - leaf) / np.maximum(colour[..., 0] - leaf, 24) - .42) / .34, 0, 1)
    tint = np.linalg.norm((lab - colour)[..., 1:], axis=2)
    level = np.flatnonzero((cover > .5).mean(axis=1) > .02).max() + 2  # Water and fields under the sky can have its colour too.
    alike = between * np.clip((48 - tint) / 12, 0, 1) * np.clip((around - .004) / .02, 0, 1) * (depth < .6) * (np.arange(small[1])[:, None] <= level)
    _, parts = cv2.connectedComponents((np.maximum(cover, alike) > .4).astype(np.uint8))
    joined = cv2.dilate(np.isin(parts, [part for part in np.unique(parts[cover > .5]) if part]).astype(np.uint8), np.ones((3, 3), np.uint8))
    whole = cv2.GaussianBlur(np.maximum(cover, alike * joined), (0, 0), .8)
    return cv2.resize(whole, (width, height), interpolation=cv2.INTER_LINEAR).clip(0, 1)


def clouds_of(back: np.ndarray, sky: np.ndarray) -> np.ndarray:
    """How much cloud each part of the sky has, 0..1: what is brighter or darker than the sky about it, not the sun's glow."""
    import cv2
    small = (max(2, back.shape[1] // 8), max(2, back.shape[0] // 8))
    grey = cv2.resize(back, small, interpolation=cv2.INTER_AREA).astype(np.float32).mean(axis=2) / 255
    own = cv2.resize(sky, small, interpolation=cv2.INTER_AREA) + 1e-4
    around = cv2.GaussianBlur(grey * own, (0, 0), small[0] * .035) / cv2.GaussianBlur(own, (0, 0), small[0] * .035)
    detail = cv2.GaussianBlur(np.abs(grey - around), (0, 0), 1.2)
    return cv2.resize(np.clip((detail - .008) / .07, 0, 1) * np.clip(cv2.GaussianBlur(own, (0, 0), 6) * 2 - 1, 0, 1), back.shape[1::-1], interpolation=cv2.INTER_CUBIC).clip(0, 1)


def moon_of(back: np.ndarray, sky: np.ndarray, before: np.ndarray) -> list[float]:
    """Where a moon stands, as shares, and its size, or size 0 for none: over the sun's own glitter when the sun is in the
    picture, so what shines on the water still has its reason; else high in the widest open sky."""
    import cv2
    small = (160, max(2, round(160 * back.shape[0] / back.shape[1])))
    open_ = cv2.resize(sky * (1 - np.clip(before, 0, 1)), small, interpolation=cv2.INTER_AREA)
    grey = cv2.GaussianBlur(cv2.resize(back, small, interpolation=cv2.INTER_AREA).astype(np.float32).mean(axis=2), (0, 0), 2)
    room = cv2.distanceTransform((np.pad(open_, ((1, 1), (1, 1)), constant_values=0) > .9).astype(np.uint8), cv2.DIST_L2, 5)[1:-1, 1:-1]
    if room.max() < 5:
        return [0.5, 0.2, 0.0]
    ys, xs = np.mgrid[:small[1], :small[0]]
    sun = np.where(open_ > .5, grey, 0)
    worth = np.minimum(room, 14) / 14 - 0.9 * ys / small[1]
    if sun.max() > 238 and (sun > sun.max() - 6).mean() < .04:
        worth = worth - 6 * np.abs(xs - np.median(xs[sun > sun.max() - 6])) / small[0]
    else:
        worth = worth - .7 * np.abs(np.abs(xs / small[0] - .5) - .27)  # To one side.
    worth = np.where(room >= 5, worth, -99)
    y, x = np.unravel_index(int(np.argmax(worth)), worth.shape)
    return [float((x + .5) / small[0]), float((y + .5) / small[1]), 0.0135]


def lamps_of(back: np.ndarray, near: np.ndarray, sky: np.ndarray, before: np.ndarray, people: np.ndarray, who: float, seed: int) -> list[list[float]]:
    import cv2
    height, width = near.shape
    luck, unit = np.random.default_rng(seed), max(height, width)
    out: list[list[float]] = []
    ys, xs = np.nonzero(people > .5)
    feet = float(ys.max() / height) if ys.size > .0005 * people.size else None
    # Far off: where things stand on the land (houses, trees), not on open water, grass or sand, which lie flat.
    small = (max(2, width // 8), max(2, height // 8))
    grey = cv2.resize(back, small, interpolation=cv2.INTER_AREA).astype(np.float32).mean(axis=2)
    busy = cv2.GaussianBlur(np.abs(cv2.Laplacian(grey, cv2.CV_32F)), (0, 0), 3)
    far, clear = cv2.resize(near, small, interpolation=cv2.INTER_AREA), cv2.resize(np.maximum(np.maximum(sky, before), people), small, interpolation=cv2.INTER_AREA)
    rows = np.arange(small[1])[:, None] / small[1]
    lies = np.median(far, axis=1, keepdims=True)  # How near flat ground is at this height, more or less.
    stands = cv2.blur((np.abs(cv2.Laplacian(cv2.GaussianBlur(far, (0, 0), 1.2), cv2.CV_32F)) / (.04 + .5 * (far + lies)) > .018).astype(np.float32), (7, 7))
    away = cv2.distanceTransform((clear < .05).astype(np.uint8), cv2.DIST_L2, 3)
    chance = np.clip((busy - 5) / 14, 0, 1) * np.clip(stands * 3 - .25, 0, 1) * (far > .012) * (far < min(.42, .6 * who)) * (away > 1.5) * (rows < (feet or 1) - .05)
    if chance.sum() > .004 * chance.size:
        places = np.argwhere(chance > .15)
        order = places[luck.permutation(len(places))]
        kept: list[tuple[float, float]] = []
        for row, column in order:
            size = .0011 + .0042 * float(far[row, column])
            x, y = (column + .5) / small[0], (row + .5) / small[1]
            if luck.random() > chance[row, column] or any(math.hypot(x - a, (y - b) * height / width) < 7 * size for a, b in kept):
                continue
            kept.append((x, y))
            out.append([x, y, float(far[row, column]), size, float(luck.random()), AFAR, float(luck.random()), .55 + .45 * float(luck.random())])
            if len(out) >= 66:
                break
    moon = moon_of(back, sky, np.maximum(before, people))
    solid = np.maximum(people, before)
    if feet is not None and feet < .93:  # On the ground by their feet, a little nearer and farther, never on them.
        left, right = xs.min() / width, xs.max() / width
        wide = max(.16, (right - left) * .5 + .10)
        for n in range(60):
            x = (left + right) / 2 + (2 * luck.random() - 1) * wide * 1.35
            y = feet + (luck.random() - .35) * (.99 - feet) * .75
            if not (.02 < x < .98 and y < .985):
                continue
            row, column = int(y * height), int(x * width)
            ground = float(near[row, column])
            if ground < .45 * who:
                continue  # Beyond the edge of what they stand on.
            size = .0052 * (.55 + .75 * ground) * (1 + 1.2 * (y - feet))
            if solid[max(0, row - int(4 * size * unit)):row + int(2 * size * unit) + 1, max(0, column - int(3 * size * unit)):column + int(3 * size * unit) + 1].max(initial=0) > .1 or sky[row, column] > .1:
                continue
            if any(lamp[5] == OIL and math.hypot(lamp[0] - x, (lamp[1] - y) * height / width) < 9 * size for lamp in out):
                continue
            out.append([x, y, ground, size, float(luck.random()), OIL, float(luck.random()), 1.0])
            if sum(lamp[5] == OIL for lamp in out) >= 14:
                break
    elif feet is not None:  # Close to the camera: two strings sagging behind them, soft as the scene behind a face is.
        for row in range(2):
            for n in range(15):
                x = -.02 + 1.04 * n / 14 + (luck.random() - .5) * .02
                y = .10 + .13 * row + .10 * math.sin(math.pi * ((x * (1.5 + .4 * row) + .3 * row) % 1)) + (luck.random() - .5) * .012
                if moon[2] and math.hypot(x - moon[0], (y - moon[1]) * height / width) < .035:
                    continue
                out.append([x, y, who * .55, .0046 + .0026 * luck.random(), float(luck.random()), BULB, float(luck.random()), .55 + .45 * float(luck.random())])
    return out[-MOST:]


def prepare(folder: Path) -> Path:
    """The picture's night, beside its layers: `sky` and `clouds` in a picture, everything else in numbers."""
    import cv2
    from app.services.living_picture_service import nearness, seed_of
    facts = folder / f'night-{VERSION}.json'
    if facts.is_file():
        return facts
    layers = {name: cv2.imread(str(folder / f'{name}.png'), cv2.IMREAD_UNCHANGED) for name in ('back', 'middle', 'front')}
    back = layers['back'][..., :3]
    whole = back[..., ::-1].astype(np.float32)
    for name in ('middle', 'front'):
        cover = layers[name][..., 3:].astype(np.float32) / 255
        whole = whole * (1 - cover) + layers[name][..., 2::-1] * cover
    near = nearness(np.ascontiguousarray(back[..., ::-1]))
    things, people = (layers[name][..., 3].astype(np.float32) / 255 for name in ('middle', 'front'))
    sky = sky_of(back, near)
    linear = (whole[::4, ::4] / 255) ** 2.2
    land = linear[sky[::4, ::4] < .1] if (sky < .1).mean() > .02 else linear.reshape(-1, 3)
    tone = land.mean(axis=0)
    tone = tone / max(1e-4, float(tone @ np.array([.2126, .7152, .0722])))
    cv2.imwrite(str(folder / f'night-{VERSION}.png'), np.dstack([np.zeros_like(sky, np.uint8), (clouds_of(back, sky) * 255 + .5).astype(np.uint8), (sky * 255 + .5).astype(np.uint8)]), [cv2.IMWRITE_PNG_COMPRESSION, 2])
    rows = np.flatnonzero((sky > .5).mean(axis=1) > .02)
    facts.write_text(json.dumps({'dark': dark(whole), 'tone': [round(float(value), 4) for value in np.clip(tone, .3, 2.5)], 'sky': round(float(sky.mean()), 4), 'horizon': float(rows.max() / len(sky)) if rows.size else 0.0,
                                 'moon': moon_of(back, sky, np.maximum(things, people)), 'lamps': [[round(value, 5) for value in lamp] for lamp in lamps_of(back, near, sky, things, people, json.loads((folder / 'facts.json').read_text())['pivot'], int(seed_of(folder)))]}))
    return facts


def write(folder: Path, into: Path) -> None:
    """For living_render: `night.rgba` (sky, clouds) and `night.f32` (its Night, then a lamp after another)."""
    import cv2
    facts = json.loads(prepare(folder).read_text())
    cv2.cvtColor(cv2.imread(str(folder / f'night-{VERSION}.png')), cv2.COLOR_BGR2RGBA).tofile(into / 'night.rgba')
    lamps = facts['lamps']
    (into / 'night.f32').write_bytes(struct.pack(HEAD, *facts['tone'], facts['horizon'], *facts['moon'], float(len(lamps)), *[0.0] * 8) + b''.join(struct.pack(LAMP, *lamp) for lamp in lamps))


def check(folder: Path) -> None:
    if json.loads(prepare(folder).read_text())['dark']:
        raise ValueError(ALREADY)
