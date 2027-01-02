"""Titles that are made of something: liquid gold poured into the letters, lightning that strikes them alight,
flowers that fly in on the wind and form the words, words on a stroke of paint that a brush sweeps behind them,
words carved in a board of pale wood that fill with paint as they are sung, and words written by hand.

This file only decides what happens: when gold reaches each part of a letter, how each bolt forks, where every flower
lands. `writing` gives it as a table of `bits` (streams, drops, sparks, bolts, flowers; ROW numbers each) and a `field`,
a small picture over the letters holding how far each point is from their edge, which way their rounded surface faces,
and when it is reached. What it all looks like is written once, in frontend/src/editor/title-magic.glsl: the GPU engine
(magicPicture in native/gpu_render.swift) and the preview (editor/title-magic.ts) both draw with that same file.

There is no CPU version: without a GPU the title only appears.
"""
from __future__ import annotations

import base64
import colorsys
import math
from pathlib import Path

import cv2
import numpy as np

SHADER = Path(__file__).resolve().parents[3] / 'frontend' / 'src' / 'editor' / 'title-magic.glsl'
KINDS = {'molten-gold': 0, 'lightning': 1, 'marigold': 2, 'roses': 3, 'jasmine': 4, 'paint': 5, 'wood': 6, 'ink': 7}
FLOWERS = {'marigold', 'roses', 'jasmine'}
ROW = 12  # Numbers a bit takes; what they are depends on its kind, the ninth (see each function here and title-magic.glsl).
STREAM, DROP, EMBER, GLINT, BOLT, SPARK, FLOWER, PETAL, STROKE, SPLASH, BOARD, PIGMENT = range(12)
FIELD_MOST = 960  # The field's longer side: distances are smooth, so it need not be as large as the title.
FALL = .24  # Seconds a stream of gold takes to come down.
PAINT = '#f2542d'  # Where the title names no colour of its own for it (its band_color).
FALLS, STAYS = .6, .45  # Seconds a handwritten letter takes to go, at most, and that it stays after it is written.
SHADOW_WAITS = .11  # How far round a stroke its shadow waits for the strokes beside it, in heights of a letter.
SHADOW_LATE = .25  # The longest it waits, in seconds.
INK = '#ffc83d'  # Wet ink, where the title names no colour of its own for it (its band_color).
WOODEN = .36  # Seconds the board takes to be set down, before the first word is painted.
SUNG_MOST = .7  # A sung word is filled, struck or covered in this at most.


def handles(item) -> bool:
    """Flat words drawn by libass. A laid-out design, a 3D title and video inside the words only appear."""
    from app.services import ass_masks, title3d
    return (any(move and move.preset in KINDS for move in (item.enter, item.exit)) and bool(item.text.strip())
            and not (item.graphic or item.design or item.knockout or title3d.is_3d(item)) and ass_masks.available())


def _box(ink: np.ndarray, pad: float) -> tuple[int, int, int, int]:
    rows, columns = np.flatnonzero(ink.any(axis=1)), np.flatnonzero(ink.any(axis=0))
    height, width = ink.shape
    return (max(0, int(columns[0] - pad)), max(0, int(rows[0] - pad)), min(width, int(columns[-1] + pad) + 1), min(height, int(rows[-1] + pad) + 1))


def _nearest(letters: list[dict], box) -> np.ndarray:
    """Which letter each point of the box belongs to: its own, or the nearest."""
    left, top, right, bottom = box
    marks = np.zeros((bottom - top, right - left), np.uint8)
    numbers = np.full(marks.shape, -1, np.int32)
    for n, letter in enumerate(letters):
        at = np.s_[letter['top'] - top:letter['bottom'] - top, letter['left'] - left:letter['right'] - left]
        own = letter['own'] > 0
        marks[at][own] = 1
        numbers[at][own] = n
    _, near = cv2.distanceTransformWithLabels(1 - marks, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    of = np.zeros(int(near.max()) + 1, np.int32)
    of[near[marks > 0]] = numbers[marks > 0]
    return of[near]


def _field(ink: np.ndarray, box, nib: float, when: np.ndarray) -> np.ndarray:
    """Over the box: how far inside the letters a point is (less than nothing outside), which way their surface faces
    across and down, and `when` it is reached."""
    left, top, right, bottom = box
    inside = (ink[top:bottom, left:right] > 127).astype(np.uint8)
    into, out = cv2.distanceTransform(inside, cv2.DIST_L2, 5), cv2.distanceTransform(1 - inside, cv2.DIST_L2, 5)
    far = cv2.GaussianBlur(np.where(inside > 0, into - .5, .5 - out).astype(np.float32), (0, 0), .7)
    rise = np.clip(into / (1.1 * nib), 0, 1)
    height = cv2.GaussianBlur((nib * np.sqrt(1 - (1 - rise) ** 2)).astype(np.float32), (0, 0), max(.8, .16 * nib))
    down, across = np.gradient(height)
    steep = np.sqrt(1 + 1.7 ** 2 * (across ** 2 + down ** 2))
    field = np.dstack([far, -1.7 * across / steep, -1.7 * down / steep, when.astype(np.float32)]).astype(np.float32)
    scale = min(1.0, FIELD_MOST / max(field.shape[:2]))
    if scale < 1:
        field = cv2.resize(field, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return field


def _order(letters: list[dict]) -> np.ndarray:
    """0 for the first letter to 1 for the last, lines one after another but well overlapped."""
    lines = max(letter['line'] for letter in letters) + 1
    out = []
    for letter in letters:
        row = [other for other in letters if other['line'] == letter['line']]
        begins, ends = min(one['left'] for one in row), max(one['right'] for one in row)
        across = ((letter['left'] + letter['right']) / 2 - begins) / max(1, ends - begins)
        out.append((across + .45 * letter['line']) / (1 + .45 * (lines - 1)))
    return np.array(out)


def _times(letters: list[dict], first: float, lasts: float, each: float, sung: dict, luck) -> tuple[np.ndarray, np.ndarray]:
    """When each letter begins and how long it takes: left to right over `lasts`, or from when its word is sung."""
    order = _order(letters)
    starts, takes = first + order * max(0.0, lasts - first - each), np.full(len(letters), each)
    if sung:
        belongs = np.array([sung['word_of'](letter) for letter in letters])
        edges = [*sung['words'], max(sung['length'], sung['words'][-1] + .3)]
        for number, at in enumerate(sung['words']):
            chosen = np.flatnonzero(belongs == number)
            if len(chosen):
                room = float(np.clip(edges[number + 1] - at, .2, SUNG_MOST))
                starts[chosen] = at + np.linspace(0, .35 * room, len(chosen))
                takes[chosen] = .65 * room
    else:
        starts = np.clip(starts + luck.uniform(-.06, .06, len(letters)) * min(1.0, lasts), first, max(first, lasts - each))
    return starts, takes


def _gold(letters, box, nib, tall, unit, shape, seconds, leaving, sung, length, luck):
    """Each letter is a mould: a stream comes down into it, it fills from the bottom, and the gold cools."""
    each = float(np.clip(.42 * seconds, .22, 1.1))
    starts, takes = _times(letters, 0 if leaving else min(FALL, .3 * seconds), seconds * (.8 if leaving else 1), each, sung, luck)
    near = _nearest(letters, box)
    tops, bottoms = (np.array([letter[side] for letter in letters], float) for side in ('top', 'bottom'))
    y = np.arange(box[1], box[3])[:, None] + .5
    up = np.clip((bottoms[near] - y) / np.maximum(1, bottoms - tops)[near], -.15, 1.15)
    full = up if not leaving else 1 - up  # Going, it runs out from the top down.
    when = starts[near] + takes[near] * np.sign(full) * np.abs(full) ** 1.15
    bits = []
    for n, letter in enumerate(letters):
        own, begins, takes_it = letter['own'], starts[n], takes[n]
        high = letter['bottom'] - letter['top']
        columns = own[:max(1, int(.55 * high))].sum(axis=0).astype(float)
        columns = np.convolve(columns, np.ones(max(1, int(nib))), 'same')
        x = letter['left'] + float(np.argmax(columns)) + .5
        wide = float(np.clip(.55 * nib * luck.uniform(.8, 1.2), 1.8 * unit, .16 * tall)) * (.7 if high < .3 * tall else 1)
        if not leaving:
            bits.append([x, 0, letter['top'], letter['bottom'], begins - FALL, begins, begins + takes_it * .94, wide, STREAM, luck.random(), letter['line'], 0])
        many = int(np.clip(10 * high / tall, 3, 12)) if not leaving else int(np.clip(6 * high / tall, 2, 7))
        for _ in range(many):
            q = luck.uniform(.02, .9)
            at = begins + takes_it * q
            if leaving:  # Drops hang from the bottom and fall.
                foot = letter['left'] + luck.choice(np.flatnonzero(own[-max(1, int(.2 * high)):].any(axis=0)))
                bits.append([foot, letter['bottom'] - .3 * nib, 0, 30 * unit, at, luck.uniform(.5, .9), wide * luck.uniform(.5, .95), luck.random(), DROP, 0, 0, 0])
                continue
            side = luck.choice([-1, 1])
            surface = letter['bottom'] - high * q ** (1 / 1.15)
            bits.append([x + side * wide, surface, side * luck.uniform(40, 330) * unit, -luck.uniform(120, 520) * unit, at, luck.uniform(.35, .8),
                         unit * luck.uniform(1.4, 4.2), luck.random(), DROP, 0, 0, 0])
        for _ in range(3 if not leaving else 4):
            bits.append([letter['left'] + luck.random() * (letter['right'] - letter['left']), letter['bottom'] - luck.random() * high, luck.uniform(-26, 26) * unit, -luck.uniform(40, 120) * unit,
                         begins + takes_it * luck.uniform(.3, 1.6), luck.uniform(.7, 1.6), unit * luck.uniform(.8, 1.7), luck.random(), EMBER, 0, 0, 0])
    if not leaving:
        # Set, it catches the light: a few stars on its upper edges, now and then.
        ready, at = float((starts + takes).max()) + .7, 0
        spots = [(letter['left'] + int(c) + .5, letter['top'] + int(np.argmax(letter['own'][:, c])) + .3 * nib)
                 for letter in letters for c in luck.choice(np.flatnonzero(letter['own'].any(axis=0)), 2)]
        while ready < length - .4 and at < 40:
            x, y = spots[luck.integers(len(spots))]
            bits.append([x, y, 0, 0, ready, luck.uniform(.5, .9), tall * luck.uniform(.3, .55), luck.random(), GLINT, 0, 0, 0])
            ready += luck.uniform(.35, 1.1)
            at += 1
    return bits, when, {'strikes': [0, 0, 0, 0]}


def bolt(start, end, luck, rough: float = .2, fine: float = 9.0) -> np.ndarray:
    """A jagged way from one point to another: its middle pushed aside, then the middle of each half, less each time."""
    points, reach = np.array([start, end], float), rough * math.dist(start, end)
    while np.hypot(*np.diff(points, axis=0).T).max() > fine and len(points) < 600:
        middles, way = (points[:-1] + points[1:]) / 2, np.diff(points, axis=0)
        across = np.c_[-way[:, 1], way[:, 0]] / np.maximum(np.hypot(*way.T), 1e-6)[:, None]
        middles += across * (luck.normal(0, .5, len(middles)) * reach)[:, None]
        points = np.insert(points, np.arange(1, len(points)), middles, axis=0)
        reach *= .56
    return points


def _lightning(letters, box, nib, tall, unit, shape, seconds, leaving, sung, length, luck):
    """Bolts come down on the words, two lesser and then the great one (never more than three in a second), and what
    each strikes lights up outward from there."""
    height, width = shape
    left, top, right, bottom = box
    middle = lambda n: ((letters[n]['left'] + letters[n]['right']) / 2, letters[n]['top'] + .25 * (letters[n]['bottom'] - letters[n]['top']))
    many = len(letters)
    if leaving:
        plan = [(.22 * seconds, many // 2, 1.0)]
    elif sung:  # One bolt a word; only the first lights the sky.
        belongs = [sung['word_of'](letter) for letter in letters]
        plan = [(at, belongs.index(n) + belongs.count(n) // 2, 1.0 if n == 0 else .45) for n, at in enumerate(sung['words']) if n in belongs]
    else:
        plan = [(.1 * seconds, int(.18 * many), .5), (.36 * seconds, min(many - 1, int(.84 * many)), .6), (.66 * seconds, many // 2, 1.0)]
        if many < 4:
            plan = plan[1:]
    bits, hits = [], []
    x, y = np.arange(left, right)[None, :] + .5, np.arange(top, bottom)[:, None] + .5
    near = _nearest(letters, box)
    when = np.full((bottom - top, right - left), 1e3)
    for turn, (at, n, power) in enumerate(plan):
        hit = middle(n)
        hits.append((at, *hit, power))
        sky = (float(np.clip(hit[0] + luck.uniform(-.22, .22) * width, .04 * width, .96 * width)), -.02 * height)
        main = bolt(sky, hit, luck, .13, max(5 * unit, 5))
        whole = np.r_[0, np.cumsum(np.hypot(*np.diff(main, axis=0).T))]
        wide = (1.1 + 1.7 * power) * unit

        def lay(points, begins, strength, thick):
            along = np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))]
            for k in range(len(points) - 1):
                fades = 1 - .75 * along[k] / along[-1] if strength < .9 else 1
                bits.append([*points[k], *points[k + 1], begins + .035 * along[k] / max(1, whole[-1]), at, thick * (1 if strength > .9 else .6 + .4 * fades), power * strength * fades, BOLT, luck.random(), turn, 0])
        lay(main, at - .035, 1.0, wide)
        for _ in range(int(4 + 5 * power)):  # Its forks, thinner and going nowhere.
            k = int(luck.integers(len(main) // 8, max(len(main) // 8 + 1, int(.85 * len(main)))))
            way = np.array(hit) - main[k]
            turnt = luck.choice([-1, 1]) * luck.uniform(.35, 1.0)
            size = luck.uniform(.18, .5) * (whole[-1] - whole[k]) + .4 * tall
            way = way / max(1e-6, np.hypot(*way))
            to = main[k] + size * np.array([way[0] * math.cos(turnt) - way[1] * math.sin(turnt), way[0] * math.sin(turnt) + way[1] * math.cos(turnt)])
            lay(bolt(main[k], to, luck, .16, max(5 * unit, 5)), at - .035 + .035 * whole[k] / whole[-1], .5, .55 * wide)
        for _ in range(3 if many > 3 and not sung else 1):  # And it jumps on from letter to letter.
            other = int(np.clip(n + luck.choice([-1, 1]) * luck.integers(1, max(2, many // 3 + 1)), 0, many - 1))
            if other != n:
                spot = (middle(other)[0], letters[other]['top'] + luck.random() * (letters[other]['bottom'] - letters[other]['top']))
                lay(bolt(hit, spot, luck, .2, max(4 * unit, 4)), at, .7, .6 * wide)
        for _ in range(int(34 * power)):
            turnt, speed = luck.uniform(-math.pi, 0), 90 + 620 * luck.random() ** 1.7
            bits.append([*hit, math.cos(turnt) * speed * unit, math.sin(turnt) * speed * .8 * unit, at + luck.uniform(0, .05), luck.uniform(.3, .95), unit * luck.uniform(.9, 2.0), luck.random(), SPARK, 0, 0, 0])
        reach = .28 * seconds if turn == len(plan) - 1 and not sung else .22 * seconds
        run = np.hypot(x - hit[0], y - hit[1])
        if sung:
            belongs_here = np.isin(near, [k for k, letter in enumerate(letters) if sung['word_of'](letter) == turn])
            when = np.where(belongs_here, at + .12 * run / max(1, run[belongs_here].max() if belongs_here.any() else 1), when)
        else:
            whole_way = max(1.0, max(math.dist(hit, corner) for corner in ((left, top), (right, top), (left, bottom), (right, bottom))))
            # The lesser ones light only the letters round them, each of them whole; the last lights the rest.
            far = np.array([math.dist(hit, ((letter['left'] + letter['right']) / 2, (letter['top'] + letter['bottom']) / 2)) for letter in letters])[near]
            lit = np.ones_like(run, bool) if turn == len(plan) - 1 else far < .3 * whole_way
            when = np.where(lit, np.minimum(when, at + reach * (.7 * far + .3 * run) / whole_way), when)
    when = np.minimum(when, 60)
    great = max(hits, key=lambda one: one[3])
    return bits, when, {'strikes': [great[0], great[1], great[2], hits[0][0] if len(hits) > 1 else -9]}


def _along(points: np.ndarray, step) -> list[tuple[float, float, float, float]]:
    """Places along a stroke (x, y, half its width there, its direction), `step(half)` apart, from end to end."""
    if len(points) < 2:
        return [(*points[0], 0.0)]
    ends = []
    for a, b in ((points[0], points[min(2, len(points) - 1)]), (points[-1], points[max(-3, -len(points))])):
        way = a[:2] - b[:2]  # A thinned line stops short of the letter's end.
        ends.append([*(a[:2] + way / max(1e-6, np.hypot(*way)) * .5 * a[2]), a[2]])
    points = np.array([ends[0], *points, ends[1]])
    way = np.r_[0, np.cumsum(np.hypot(*np.diff(points[:, :2], axis=0).T))]
    at, places = 0.0, []
    while at <= way[-1] + 1e-6:
        x, y, half = (float(np.interp(at, way, points[:, k])) for k in range(3))
        k = min(len(points) - 2, int(np.searchsorted(way, at, 'right')) - 1)
        turn = math.atan2(points[k + 1, 1] - points[k, 1], points[k + 1, 0] - points[k, 0])
        places.append((x, y, half, turn))
        at += max(1.0, step(half))
    return places


def _flowers(kind: str, letters, box, nib, tall, unit, shape, seconds, leaving, sung, length, luck):
    """Flowers strung along the letters' own strokes, each blown in from its own side, tumbling, to its place."""
    from app.services.light_writing import path_of
    height, width = shape
    flight = float(np.clip(.48 * seconds, .3, 1.4))
    starts, takes = _times(letters, 0, max(.05, seconds - (0 if leaving else flight)), .32 * seconds, sung, luck)
    near = _nearest(letters, box)
    landing = []
    look = np.random.default_rng([len(letters), 7])  # Which flower lies where: the same for coming and going, so none changes as they leave.
    for n, letter in enumerate(letters):
        taken: list[tuple[float, float, float]] = []

        def lay(x, y, size):
            """One flower, unless one like it is there already: strokes that meet or run close share theirs."""
            if any((x - a) ** 2 + (y - b) ** 2 < (.62 * min(size, c)) ** 2 for a, b, c in taken):
                return
            taken.append((x, y, size))
            begins = starts[n] + takes[n] * luck.random() * (.6 if sung else 1)
            landing.append([x, y, size, look.uniform(0, 6.283), begins, look.random()])
        strokes = path_of(letter)
        if not strokes:
            continue
        for points in strokes:
            half = lambda h: float(np.clip(h, .62 * nib, 1.5 * nib))
            if kind == 'marigold':
                for x, y, h, _ in _along(points, lambda h: 1.18 * half(h)):
                    lay(x, y, half(h) * look.uniform(1.12, 1.3))
            elif kind == 'roses':
                for x, y, h, _ in _along(points, lambda h: 1.25 * half(h)):
                    lay(x, y, half(h) * look.uniform(1.12, 1.32))
            else:
                for k, (x, y, h, turn) in enumerate(_along(points, lambda h: .62 * half(h))):
                    aside = .42 * half(h) * (1 if k % 2 else -1)
                    lay(x - math.sin(turn) * aside, y + math.cos(turn) * aside, half(h) * look.uniform(.72, .9))
    look.shuffle(landing)
    bits = []
    for x, y, size, angle, begins, own in landing:
        side = -1 if luck.random() < .62 else 1  # Most come on the wind from the left.
        away = np.array([side * luck.uniform(.35, .95) * width, luck.uniform(-.75, .3) * height])
        if leaving:
            away = np.array([luck.uniform(.35, 1.0) * width, -luck.uniform(.15, .8) * height])
        lands = begins if leaving else (begins + flight if not sung else begins + .3)
        takes_it = flight * luck.uniform(.8, 1.0) if not sung else flight * luck.uniform(.8, 1.2)
        if leaving:
            takes_it = max(.2, seconds - begins) * luck.uniform(.8, 1.0)
        bits.append([x, y, size, angle, lands, takes_it, own, 0, FLOWER, away[0], away[1], luck.uniform(-1.4, 1.4)])
    whole = max(1, int(np.clip(len(landing) * .35, 14, 90)))
    for _ in range(whole):  # Petals that only blow past.
        begins, lasts = luck.uniform(-.2, .8) * seconds, luck.uniform(1.2, 2.4)
        x = luck.uniform(-.3, .75) * width
        bits.append([x, luck.uniform(-.1, .85) * height, luck.uniform(.25, .6) * width / lasts, luck.uniform(.02, .32) * height / lasts, begins, lasts,
                     float(np.clip(nib * luck.uniform(.5, 1.15), 3 * unit, 26 * unit)), luck.random(), PETAL, 0, 0, 0])
    if not leaving:
        at = seconds + .4
        while at < length and landing:  # And one lets go, now and then.
            x, y, size, *_ = landing[luck.integers(len(landing))]
            bits.append([x, y, luck.uniform(10, 60) * unit, luck.uniform(50, 100) * unit, at, luck.uniform(2.2, 3.4), float(np.clip(.7 * size, 3 * unit, 20 * unit)), luck.random(), PETAL, 1, 0, 0])
            at += luck.uniform(.35, .9)
    lands = starts + takes + (0 if leaving else flight * .72) if not sung else starts + .2
    return bits, lands[near], {'strikes': [0, 0, 0, 0]}


def _paint(letters, box, nib, tall, unit, shape, seconds, leaving, sung, length, luck):
    """A brush sweeps a stroke of paint behind each line, or behind each word as it is sung; a few drops fly off it. The
    letters come out from under the brush as it passes, and stand on the paint. Leaving, it is wiped away the same way."""
    look = np.random.default_rng([len(letters), 5])  # The stroke that goes is the one that came.
    belongs = [sung['word_of'](letter) if sung else 0 for letter in letters]
    parts = sorted({(letter['line'], word) for letter, word in zip(letters, belongs)})
    lines = max(line for line, _ in parts) + 1
    edges = [*sung['words'], max(sung['length'], sung['words'][-1] + .3)] if sung else []
    x = np.arange(box[0], box[2]) + .5
    near, bits = _nearest(letters, box), []
    when = np.zeros((box[3] - box[1], box[2] - box[0]))
    for line, word in parts:
        row = [letter for letter in letters if letter['line'] == line]
        own = [n for n, letter in enumerate(letters) if letter['line'] == line and belongs[n] == word]
        top, bottom = min(letter['top'] for letter in row), max(letter['bottom'] for letter in row)
        begins, ends = min(letters[n]['left'] for n in own) - .34 * tall, max(letters[n]['right'] for n in own) + .34 * tall
        half, middle = .60 * (bottom - top), (top + bottom) / 2
        tips = [middle + look.uniform(-.05, .05) * tall for _ in range(2)]
        if sung:
            at, takes = edges[word], float(np.clip(.8 * (edges[word + 1] - edges[word]), .16, .5))
        else:
            takes = seconds / (1 + .6 * (lines - 1))
            at = .6 * takes * line
        bits.append([begins, tips[0], ends, tips[1], at, takes, half, look.random(), STROKE, line, look.uniform(-.09, .09), 0])
        across = np.clip((x - begins) / max(1, ends - begins), 0, 1)
        when = np.where(np.isin(near, own), at + takes * (1 - np.sqrt(1 - across)), when)  # The brush slows down towards the end.
        for _ in range(int(look.integers(3, 7))):
            along = look.random() ** .6
            side = look.choice([-1, 1])
            bits.append([begins + along * (ends - begins) + .5 * half, middle + side * half * look.uniform(1.08, 1.42), 0, 0, at + takes * along, .12,
                         max(1.2 * unit, half * look.uniform(.025, .085)), look.random(), SPLASH, 0, 0, 0])
    return bits, when, {'strikes': [0, 0, 0, 0]}


def _wood(letters, box, nib, tall, unit, shape, seconds, leaving, sung, length, luck, colours):
    """A board behind each line, with the letters carved in it; each word fills from left to right with paint when it is
    sung (or one after another while the title comes in), in the next of the `colours`. The board is set down and taken
    up in a few poses, as in stop motion; the shader does that by the title's clock."""
    belongs = [sung['word_of'](letter) if sung else 0 for letter in letters]
    lines = max(letter['line'] for letter in letters) + 1
    near, x = _nearest(letters, box), np.arange(box[0], box[2]) + .5
    when, bits, words = np.zeros((box[3] - box[1], box[2] - box[0])), [], []
    heights = []
    for line in range(lines):
        row = [letter for letter in letters if letter['line'] == line]
        top, bottom = min(letter['top'] for letter in row), max(letter['bottom'] for letter in row)
        heights.append((top, bottom))
        bits.append([min(one['left'] for one in row) - .42 * tall, top - .26 * tall, max(one['right'] for one in row) + .42 * tall, bottom + .26 * tall,
                     0, 0, .16 * tall, luck.random(), BOARD, line, 0, 0])
        if sung:
            groups = [[n for n, letter in enumerate(letters) if letter['line'] == line and belongs[n] == word] for word in sorted({belongs[n] for n, letter in enumerate(letters) if letter['line'] == line})]
        else:  # Words are where the gaps are wide.
            order, groups = sorted((n for n, letter in enumerate(letters) if letter['line'] == line), key=lambda n: letters[n]['left']), [[]]
            reach = None
            for n in order:
                if reach is not None and letters[n]['left'] - reach > .30 * tall:
                    groups.append([])
                groups[-1].append(n)
                reach = max(reach or 0, letters[n]['right'])
        words += [(line, group) for group in groups if group]
    if sung:
        words.sort(key=lambda one: belongs[one[1][0]])
        edges = [*sung['words'], max(sung['length'], sung['words'][-1] + .3)]
    each = max(.12, (seconds - WOODEN) / max(1, len(words)))
    for number, (line, group) in enumerate(words):
        if sung:
            word = belongs[group[0]]
            at, takes = max(WOODEN * .5, edges[word]), float(np.clip(.8 * (edges[word + 1] - edges[word]), .12, SUNG_MOST))
        else:
            at, takes = WOODEN + number * each, .9 * each
        begins, ends = min(letters[n]['left'] for n in group), max(letters[n]['right'] for n in group)
        colour = colours[(belongs[group[0]] if sung else number) % len(colours)]
        red, green, blue = (int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5))
        bits.append([begins - .06 * tall, heights[line][0] - .1 * tall, ends + .06 * tall, heights[line][1] + .1 * tall, at, takes, red, green, PIGMENT, blue, 0, 0])
        across = np.clip((x - begins) / max(1, ends - begins), 0, 1)
        when = np.where(np.isin(near, group), at + takes * across, when)
    return bits, when, {'strikes': [0, 0, 0, 0]}


def _written(ink, tall, seconds, sung) -> np.ndarray:
    """When the pen reaches each point of the picture, each word as it is sung."""
    from app.services.light_writing import _strokes, arrival
    strokes = _strokes(ink, seconds, **({**sung, 'most': SUNG_MOST} if sung else {}))
    return _soft_round(arrival({'strokes': strokes, 'tall': tall, 'end': float(strokes[:, 5].max())}, (ink.shape[1], ink.shape[0]))[0], ink, tall)


def _soft_round(when: np.ndarray, ink: np.ndarray, tall: float) -> np.ndarray:
    """Outside the letters the times run into each other. Each point there goes by its nearest stroke, so beside a stroke
    still to come the shadow ended along a straight line. It waits for what is near it, never comes before it, and the
    letters themselves keep their times."""
    reach = max(2, round(SHADOW_WAITS * tall))
    wait = lambda of, far: cv2.GaussianBlur(cv2.dilate(of, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * far + 1,) * 2)), (0, 0), .5 * far)
    when = when.astype(np.float32)
    late = np.minimum(wait(when, reach), when + SHADOW_LATE)  # Not until the next word is sung.
    late = wait(late, max(1, round(.4 * reach)))
    off = cv2.distanceTransform((ink <= 100).astype(np.uint8), cv2.DIST_L2, 5)
    share = np.clip((off - 1.5) / max(1, .35 * reach), 0, 1)
    return when * (1 - share) + late * share


def _ink(ink, letters, box, tall, unit, seconds, leaving, sung, luck, written):
    """A pen follows each letter's own strokes, each word as it is sung. Leaving, the line goes from its first letter to
    its last, one row after another, with small white petals blown off it. `written`: when each point was written, on the
    exit's own clock, for the last words may still be coming as the first ones go."""
    left, top, right, bottom = box
    bits, still = [], {'strikes': [0, 0, 0, 0]}
    if not leaving:
        return bits, _written(ink, tall, seconds, sung)[top:bottom, left:right], still
    last = seconds - min(.42 * seconds, FALLS)  # When the last letter begins to go. As in the shader.
    rows = max(letter['line'] for letter in letters) + 1
    when, near, across = np.zeros((bottom - top, right - left)), _nearest(letters, box), np.arange(left, right) + .5
    lines = np.array([letter['line'] for letter in letters])[near]
    for line in range(rows):
        row = [letter for letter in letters if letter['line'] == line]
        if row:
            begins, ends = min(letter['left'] for letter in row), max(letter['right'] for letter in row)
            when = np.where(lines == line, last * (line + np.clip((across - begins) / max(1, ends - begins), 0, 1)) / rows, when)
    came = np.full(when.shape, -99.0) if written is None else written[top:bottom, left:right]
    when = np.maximum(when, np.minimum(last, came + STAYS))
    for letter in letters:
        for _ in range(int(luck.integers(1, 4))):
            x, y = luck.uniform(letter['left'], letter['right']), luck.uniform(letter['top'], letter['bottom'])
            at = float(when[int(y) - top, int(x) - left]) + luck.uniform(0, .08) * min(seconds, 1.2)
            pace = tall / min(seconds, 1.2)
            bits.append([x, y, luck.uniform(1.2, 3.6) * pace, -luck.uniform(.2, 1.5) * pace, at, max(.1, min(1.6, seconds - at) * luck.uniform(.8, 1)),
                         max(4.5 * unit, tall * luck.uniform(.10, .19)), luck.random(), PETAL, 1, 0, 0])
    return bits, when, {**still, 'written': came}


def kind_of(preset: str, colour: str = '#ffffff') -> float:
    """The number the shader knows a kind by. Lightning in a title with a clear colour of its own strikes white and blue
    and then turns to that colour, so its number carries the hue: 1.01 to 1.49. White and pale titles keep the blue."""
    number = float(KINDS[preset])
    if preset != 'lightning' or len(colour) < 7:
        return number
    hue, saturation, value = colorsys.rgb_to_hsv(*(int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5)))
    return number if saturation < .45 or value < .35 else number + .01 + .48 * hue


def colour_for(item, preset: str) -> str:
    """The colour its kind asks for: the paint is what stands behind the words, everything else goes by the words' own."""
    return (item.band_color or PAINT) if preset == 'paint' else (item.band_color or INK) if preset == 'ink' else item.color


def _table(kind: str, ink: np.ndarray, seconds: float, length: float, leaving: bool, dressed: bool, opened: bool, sung: dict, colour: str = '#ffffff', colours: list[str] | None = None, written: np.ndarray | None = None) -> dict | None:
    from app.services.light_writing import _letters, path_of, tall_of
    letters = _letters(ink > 100)
    if not letters:
        return None
    unit, tall = max(ink.shape) / 1920, tall_of(letters)
    widths = np.concatenate([stroke[:, 2] for letter in letters for stroke in path_of(letter)] or [np.array([.08 * tall])])
    nib = float(max(1.0, np.median(widths)))
    box = _box(ink > 100, max(1.0 * tall, 40 * unit))
    luck = np.random.default_rng([len(letters), KINDS[kind], int(leaving)])
    make = _gold if kind == 'molten-gold' else _lightning if kind == 'lightning' else _paint if kind == 'paint' else (lambda *all: _wood(*all, colours or [colour])) if kind == 'wood' else lambda *all: _flowers(kind, *all)
    bits, when, more = _ink(ink, letters, box, tall, unit, seconds, leaving, sung, luck, written) if kind == 'ink' else make(letters, box, nib, tall, unit, ink.shape, seconds, leaving, sung, length, luck)
    left, top, right, bottom = box
    if kind in ('paint', 'ink'):  # Nothing strikes: these numbers are its colour.
        more = {**more, 'strikes': [*(int(colour[k:k + 2], 16) / 255 for k in (1, 3, 5)), 0]}
    field = _field(ink, box, nib, when)
    if 'written' in more:  # In the place of which way the surface faces, which a letter that goes has no use for.
        field[..., 1] = cv2.resize(more['written'].astype(np.float32), field.shape[1::-1], interpolation=cv2.INTER_LINEAR)
    return {'bits': np.array(bits, np.float32).reshape(-1, ROW), 'field': field,
            'set': [float(ink.shape[1]), float(ink.shape[0]), 0.0, float(length), float(tall), nib, unit, float(seconds),
                    kind_of(kind, colour), float(leaving), float(dressed), float(opened), float(left), float(top), float(right - left), float(bottom - top),
                    *map(float, more['strikes'])]}


def writing(item, fmt) -> dict:
    """{'enter': table, 'exit': table}, each there when the title has it. The entrance's times are the title's own
    seconds, and it draws the title until its exit; the exit's count from when it begins."""
    if not handles(item):
        return {}
    from app.services.light_writing import letters_of
    from app.services.timeline_service import title_masks
    from app.services.timeline_schema import value_at
    ink = letters_of(title_masks(item, fmt) or [], (fmt.width, fmt.height))
    if not ink.any():
        return {}
    # Moved down or made smaller, the title's own picture no longer reaches the top of the frame: what falls from
    # there begins softly instead of at a cut edge.
    size, y = (value_at(item.transform, key, item.length / 2) for key in ('scale', 'y')) if item.transform else (1, .5)
    opened = y - .5 * size <= .01
    made, sung = {}, {}
    if item.enter and item.enter.preset in KINDS:
        if item.karaoke and item.karaoke.words:
            from app.services.title_letters import letters_for, word_numbers
            labels, _ = letters_for(item, fmt)
            numbers = word_numbers(item)

            def word_of(letter):
                found = labels[letter['top']:letter['bottom'], letter['left']:letter['right']][letter['own'] > 0]
                found = found[found > 0]
                return numbers[int(np.bincount(found).argmax()) - 1] if len(found) else 0
            sung = {'words': [min(max(0.0, at), item.length) for at in item.karaoke.words], 'length': item.length, 'word_of': word_of}
        made['enter'] = _table(item.enter.preset, ink, item.enter.duration, item.length, False, True, opened, sung, colour_for(item, item.enter.preset), item.word_colors)
    if item.exit and item.exit.preset in KINDS:
        dressed = bool(item.enter and item.enter.preset == item.exit.preset)
        written = None
        if dressed and item.exit.preset == 'ink':
            from app.services.light_writing import _letters, tall_of
            letters = _letters(ink > 100)
            written = _written(ink, tall_of(letters), item.enter.duration, sung) - (item.length - item.exit.duration) if letters else None
        made['exit'] = _table(item.exit.preset, ink, item.exit.duration, item.exit.duration, True, dressed, opened, sung if item.exit.preset == 'wood' and item.enter and item.enter.preset == 'wood' else {}, colour_for(item, item.exit.preset), item.word_colors, written)
    return {way: table for way, table in made.items() if table}


def moment(item, made: dict, local: float) -> tuple[str, float] | None:
    """Which table draws the title `local` seconds in, and its own clock then; None when it is an ordinary title. As
    magicMoment in title-magic.ts."""
    if 'exit' in made and local > item.length - item.exit.duration:
        return 'exit', local - (item.length - item.exit.duration)
    return ('enter', local) if 'enter' in made else None


def plan(item, fmt, fps: int, frames: int, folder: Path, name: str) -> dict | None:
    """For the GPU engine: files of floats holding the bits and the field, and each frame's [which table, its clock]."""
    made = writing(item, fmt)
    if not made:
        return None
    ways, tables = list(made), []
    for way, table in made.items():
        bits, field = folder / f'{name}-{way}-bits.f32', folder / f'{name}-{way}-field.f16'
        (table['bits'] if len(table['bits']) else np.zeros((1, ROW), np.float32)).astype('<f4').tofile(bits)
        table['field'].astype('<f2').tofile(field)
        tables.append({'bits': str(bits), 'count': len(table['bits']), 'field': str(field), 'size': [table['field'].shape[1], table['field'].shape[0]], 'set': table['set']})
    shown = [moment(item, made, k / fps) for k in range(frames)]
    return {'shader': str(SHADER), 'tables': tables, 'frames': [[] if at is None else [ways.index(at[0]), round(at[1], 6)] for at in shown]}


def for_page(item, fmt) -> dict:
    """The same tables for the preview, their numbers packed in base64."""
    pack = lambda numbers, kind: base64.b64encode(numbers.astype(kind).tobytes()).decode()
    return {way: {'bits': pack(table['bits'], '<f4'), 'field': pack(table['field'], '<f2'), 'size': [table['field'].shape[1], table['field'].shape[0]], 'set': table['set']}
            for way, table in writing(item, fmt).items()}
