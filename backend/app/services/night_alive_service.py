"""A night picture that is alive (`day` of a living link: 'alive'): its stars twinkle, its moon glows and breathes and
its light plays on the water, and its flames burn. day_night_service.py makes night of day; this is for a picture that
is at night already, and changes nothing else in it.

At night all warm light comes from lamps and fires, so all of it plays, on walls and faces too; only what sways has to be
found. Worked out once a picture from its layers, and kept with them; living_render.swift
draws it (`alive`), each light in the layer it stands in, so it moves with the camera."""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np

VERSION = 1
MOST = 40  # Lights a picture can have.
FLAME, FIRE = 4, 5  # A flame sways on its wick; a fire rolls upwards.
SIDE = 1600  # The long side it is studied at.
NIGHT = 0.30  # A sky lighter than this (0..1, in the middle of it) has no stars.
NOTHING = 'There is no night sky, moon or flame in this picture to bring alive.'


def moon_in(rgb: np.ndarray, sky: np.ndarray) -> list[float] | None:
    """The moon's place (shares) and radius (share of the long side): a round bright disc with dark sky round it."""
    import cv2
    height, width = sky.shape
    grey = cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (0, 0), 1.5)
    best: tuple[float, list[float]] | None = None
    for level in (235, 215, 190, 165, 140):  # Its seas are darker than its rim: lower levels close it.
        bright = (grey > level).astype(np.uint8)
        bright[int(height * .62):] = 0
        for contour in cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
            hull = cv2.convexHull(contour)
            (x, y), r = cv2.minEnclosingCircle(contour)
            if not .006 * width < r < .13 * width or y - r < 0:
                continue
            filled = cv2.contourArea(hull) / (math.pi * r * r)
            if filled < .82 or cv2.contourArea(contour) / cv2.contourArea(hull) < .78:
                continue
            ys, xs = np.mgrid[max(0, int(y - 2.2 * r)):min(height, int(y + 2.2 * r) + 1), max(0, int(x - 2.2 * r)):min(width, int(x + 2.2 * r) + 1)]
            ring = np.hypot(xs - x, ys - y)
            ring = (ring > 1.5 * r) & (ring < 2.2 * r)
            around, open_ = grey[ys[ring], xs[ring]], sky[ys[ring], xs[ring]]
            if np.median(around) > 125 or (open_ > .4).mean() < .4:
                continue
            score = filled * math.sqrt(r)
            if best is None or score > best[0]:
                best = (score, [float(x / width), float(y / height), float(r / max(width, height))])
    return best[1] if best else None


def flames_in(rgb: np.ndarray, moon: list[float] | None = None) -> list[list[float]]:
    """Flames and fires that sway: [x, y, half its width (share of the long side), height over width, kind, power], the
    largest first. What only glows (bulbs, windows, faces by firelight) needs no finding: the shader lets all warm light
    play. A flame is taller than wide, white-hot inside, warm at its edge, and dark beside it."""
    import cv2
    height, width = rgb.shape[:2]
    longest = max(height, width)
    grey = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    warmth = rgb[..., 0].astype(np.float32) - rgb[..., 2]
    smooth, warm = cv2.GaussianBlur(grey, (0, 0), 1.0), cv2.GaussianBlur(warmth, (0, 0), 1.0)
    out: list[list[float]] = []

    def free(x: float, y: float) -> bool:
        return all(abs(x - light[0] * width) > 1.3 * light[2] * longest or abs(y - light[1] * height) > 1.3 * light[2] * light[3] * longest for light in out)
    for level in (150, 185, 215):  # A fire: a large patch, taller than wide, white-hot in places and ragged all over.
        blaze = cv2.morphologyEx(((rgb[..., 0] > level) & ((warmth > 70) | (grey > 235))).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(blaze)
        for n in range(1, count):
            x, y, w, h, area = stats[n]
            if area < .008 * width * height or h < 1.15 * w or not free(x + w / 2, y + h / 2):
                continue
            spot, part = labels[y:y + h, x:x + w] == n, np.s_[y:y + h, x:x + w]
            white = (grey[part] > 232) & (warmth[part] < 110) & spot
            ragged = float(np.abs(cv2.Laplacian(smooth[part], cv2.CV_32F))[spot].mean())
            if .02 < white.sum() / spot.sum() < .6 and ragged > 4 and area > .2 * w * h:
                out.append([(x + w / 2) / width, (y + h / 2) / height, w / 2 / longest, h / w, FIRE, 1.0])
    for level in (247, 238, 225, 205):  # A flame: from its heart outwards, so the bowl under it is not taken for it.
        count, _, stats, centres = cv2.connectedComponentsWithStats((smooth > level).astype(np.uint8))
        for n in range(1, count):
            _, top, w, h, area = stats[n]
            x, y = centres[n]
            if area < 12 or not 1.45 * w <= h <= 6 * w or h > .09 * longest or w < 3 or area < .5 * w * h or not free(x, y):
                continue
            if moon and math.hypot(x / width - moon[0], (y / height - moon[1]) * height / width) < 1.6 * moon[2] * longest / width:
                continue
            row, rows = int(y), slice(max(0, int(y - h * .25)), int(y + h * .25) + 1)
            beside = [int(np.clip(x + way * (w * reach + add), 0, width - 1)) for way in (-1, 1) for reach, add in ((.5, 2), (1.1, 5))]
            edge = max(warm[rows, beside[0]].mean(), warm[rows, beside[2]].mean())
            dark = level - max(smooth[rows, beside[1]].mean(), smooth[rows, beside[3]].mean())
            above = level - smooth[max(0, int(top - h * .45)), int(x)]
            if edge > 45 and dark > 55 and above > 50 and warm[row, int(x)] < 150:
                out.append([x / width, y / height, w / 2 / longest, h / w, FLAME, 1.0])
    out.sort(key=lambda light: -light[2] * light[2] * light[3])
    return out[:MOST]


def study(folder: Path) -> dict:
    """What there is to bring alive, beside the picture's layers: `alive-1.json`, and its sky and clouds in a picture."""
    import cv2
    from app.services.day_night_service import clouds_of, sky_of
    from app.services.living_picture_service import nearness
    kept = folder / f'alive-{VERSION}.json'
    if kept.is_file():
        return json.loads(kept.read_text())
    layers = {name: cv2.imread(str(folder / f'{name}.png'), cv2.IMREAD_UNCHANGED) for name in ('back', 'middle', 'front')}
    back = layers['back'][..., :3]
    whole = back.astype(np.float32)
    covers = [layers[name][..., 3].astype(np.float32) / 255 for name in ('middle', 'front')]
    for name, cover in zip(('middle', 'front'), covers):
        whole = whole * (1 - cover[..., None]) + layers[name][..., :3] * cover[..., None]
    height, width = back.shape[:2]
    sky = sky_of(back, nearness(np.ascontiguousarray(back[..., ::-1])))
    clouds = clouds_of(back, sky)
    size = (round(width * SIDE / max(width, height)), round(height * SIDE / max(width, height)))
    small = cv2.resize(whole.astype(np.uint8), size, interpolation=cv2.INTER_AREA)[..., ::-1].copy()
    open_ = cv2.resize(sky, size, interpolation=cv2.INTER_AREA)
    light = small.astype(np.float32) @ np.array([.2126, .7152, .0722], np.float32) / 255
    stars = open_.mean() > .08 and float(np.median(light[open_ > .5])) < NIGHT
    moon = moon_in(small, open_)
    dark = float(np.median(light)) < .35 and (open_.mean() < .03 or float(np.median(light[open_ > .5])) < NIGHT)  # By daylight or before a sunset what is warm and bright is no fire.
    lights = flames_in(small, moon) if dark else []
    for lamp in lights:  # Which layer it stands in: 0 the scene, 1 what stands in it, 2 the people.
        row, column = min(height - 1, int(lamp[1] * height)), min(width - 1, int(lamp[0] * width))
        lamp.append(2 if covers[1][row, column] > .5 else 1 if covers[0][row, column] > .5 else 0)
    rows = np.flatnonzero((sky > .5).mean(axis=1) > .02)
    warm = (light > .55) & (small[..., 0].astype(int) - small[..., 2] > 60)
    facts = {'stars': bool(stars), 'warm': round(float(warm.mean()), 5) if dark else 0.0, 'moon': moon, 'horizon': float(rows.max() / height) if rows.size else 0.0,
             'moon_in': int(covers[0][int(moon[1] * height), int(moon[0] * width)] > .5) if moon else 0,
             'lights': [[round(float(value), 5) for value in lamp] for lamp in lights]}
    cv2.imwrite(str(folder / f'alive-{VERSION}.png'), np.dstack([np.zeros_like(sky, np.uint8), (clouds * 255 + .5).astype(np.uint8), (sky * 255 + .5).astype(np.uint8)]), [cv2.IMWRITE_PNG_COMPRESSION, 2])
    kept.write_text(json.dumps(facts))
    return facts


def write(folder: Path, into: Path) -> None:
    """For living_render, in the files a night has: its Night (tone unused, horizon, moon, how many lights, then whether
    there are stars, which layer the moon is in and whether warm light plays), and a Lamp for each light: `near` holds its height over its width and `when` its layer."""
    import cv2
    from app.services.day_night_service import HEAD, LAMP
    facts = study(folder)
    cv2.cvtColor(cv2.imread(str(folder / f'alive-{VERSION}.png')), cv2.COLOR_BGR2RGBA).tofile(into / 'night.rgba')
    luck = np.random.default_rng(len(facts['lights']) + 7)
    lamps = b''.join(struct.pack(LAMP, x, y, tall, size, layer, kind, float(luck.random()), power) for x, y, size, tall, kind, power, layer in facts['lights'])
    (into / 'night.f32').write_bytes(struct.pack(HEAD, 1, 1, 1, facts['horizon'], *(facts['moon'] or [0, 0, 0]), len(facts['lights']), float(facts['stars']), facts['moon_in'], float(facts['warm'] > 0), *[0.0] * 5) + lamps)


def check(folder: Path) -> None:
    facts = study(folder)
    if not (facts['stars'] or facts['moon'] or facts['lights'] or facts['warm'] > .004):
        raise ValueError(NOTHING)
