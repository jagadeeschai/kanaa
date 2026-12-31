"""Hand-drawn marks (music notes, strum lines, hearts, sparkles) and little flying birds.

Both are shapes, laid by stroke_graphics on the GPU: polylines `half` wide, discs and filled polygons. A mark is written on
stroke by stroke and then never quite holds still: the same hand draws it three times, and the three take turns, five
a second, as in a drawn film. A bird has eight poses to a beat of its wings; where it flies is the item's own position keys.
frontend/src/timeline/doodles.ts works out the same states."""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

DOODLES = ('note', 'notes', 'pair', 'heart', 'hearts', 'love', 'sparkle', 'sparkles', 'burst', 'ring', 'strum', 'swirl', 'coil', 'drops',
           'puff', 'idea', 'waves', 'shiver', 'swoosh', 'wow', 'what', 'boom', 'stitches', 'arrow')
KINDS = ('doodle', 'birds')
RATE = 10          # A mark's pictures a second while it is written; then each drawing of it is held for two.
DRAWINGS = 3
BIRD_RATE, BEAT = 15, 8
MOST_WRITTEN = 40
CREAM, DARK = (255, 246, 224), (24, 20, 16)


def states(item) -> int:
    return BEAT if item.graphic.kind == 'birds' else _written(item) + DRAWINGS


def _written(item) -> int:
    if not item.enter or item.enter.preset != 'reveal':
        return 0
    return min(MOST_WRITTEN, max(1, math.floor(min(item.length, item.enter.duration) * RATE + .5)))


def state_at(item, local: float) -> int:
    local = max(0.0, local)
    if item.graphic.kind == 'birds':
        return math.floor(local * BIRD_RATE + 1e-6) % BEAT
    step, written = math.floor(local * RATE + 1e-6), _written(item)
    return step if step < written else written + (step - written) // 2 % DRAWINGS


# ---- The marks: strokes in a box from -0.5 to 0.5, each a list of points; ('fill', points) is a filled shape.

def _arc(cx, cy, r, start, end, count=30, ry=None):
    return [(cx + r * math.cos(math.radians(start + (end - start) * n / count)), cy + (ry or r) * math.sin(math.radians(start + (end - start) * n / count))) for n in range(count + 1)]


def _soft(points, steps=6):
    """A smooth line through the points."""
    p, out = np.array(points, float), []
    for i in range(len(p) - 1):
        a, b, c, d = p[max(0, i - 1)], p[i], p[i + 1], p[min(len(p) - 1, i + 2)]
        for k in range(steps):
            t = k / steps
            out.append(tuple(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)))
    return out + [tuple(p[-1])]


def _ray(angle, near, far):
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return [(near * c, near * s), (far * c, far * s)]


def _heart(cx=0.0, cy=0.0, s=.5):
    turn = [math.tau * n / 44 + .05 for n in range(45)]
    return [(cx + s * math.sin(t) ** 3, cy - s * (.85 * math.cos(t) - .33 * math.cos(2 * t) - .13 * math.cos(3 * t) - .05 * math.cos(4 * t))) for t in turn]


def _star(cx, cy, r, waist=.28, points=4):
    return [(cx + r * (1 if n % 2 == 0 else waist) * math.sin(math.pi * n / points), cy - r * (1 if n % 2 == 0 else waist) * math.cos(math.pi * n / points)) for n in range(2 * points + 1)]


def _drop(angle, near, far, wide=.09):
    c, s, out = math.cos(math.radians(angle)), math.sin(math.radians(angle)), []
    for n in range(25):
        t = math.tau * n / 24
        u, v = near + (far - near) * (.5 - .5 * math.cos(t)), wide * math.sin(t) * (1.25 - .6 * math.cos(t))
        out.append((u * c - v * s, u * s + v * c))
    return out


def _moved(strokes, x, y, size, turn=0.0):
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    place = lambda points: [(x + size * (u * c - v * s), y + size * (u * s + v * c)) for u, v in points]
    return [('fill', place(one[1])) if one[0] == 'fill' else place(one) for one in strokes]


NOTE = [[(.12, .32), (.14, -.46)], _soft([(.14, -.46), (.24, -.26), (.42, -.18), (.36, .04)]), ('fill', _arc(-.06, .34, .19, 0, 360, ry=.14))]
PAIR = [[(-.2, .32), (-.16, -.36)], [(.36, .22), (.38, -.46)], [(-.16, -.36), (.38, -.46)], [(-.17, -.22), (.38, -.32)],
        ('fill', _arc(-.35, .34, .17, 0, 360, ry=.13)), ('fill', _arc(.2, .24, .17, 0, 360, ry=.13))]


@lru_cache(maxsize=None)
def marks(name: str) -> tuple:
    """The mark as groups of strokes; each group takes the next of the item's colours."""
    one = {
        'note': [NOTE], 'pair': [PAIR],
        'notes': [_moved(NOTE, -.3, .24, .46, -8), _moved(PAIR, .04, -.12, .46, 6), _moved(NOTE, .36, -.3, .36, 10)],
        'heart': [[_heart()]], 'hearts': [[_heart(-.2, .16, .28)], [_heart(.2, -.06, .2)], [_heart(-.04, -.36, .13)]],
        'love': [[_soft([(-.55, .5), (-.3, .42), (-.12, .2), (-.24, .06), (-.38, .2), (-.2, .38), (.02, .22), (.12, .02)]), _heart(.26, -.22, .27)]],
        'sparkle': [[_star(0, 0, .5)]], 'sparkles': [[_star(-.12, .04, .4)], [_star(.36, -.3, .18)], [_star(.3, .36, .13)]],
        'burst': [[_ray(a, .28, .5) for a in (-150, -120, -90, -60, -30)]], 'ring': [[_ray(a, .36 if n % 2 else .34, .5 if n % 2 else .46) for n, a in enumerate(range(0, 360, 30))]],
        'strum': [[_arc(-.7, 0, r, -a, a) for r, a in ((.55, 32), (.8, 28), (1.06, 24))]],
        'swirl': [[[(.06 * (1 + t) * math.cos(t), .06 * (1 + t) * math.sin(t)) for t in (n * .22 for n in range(34))]]],
        'coil': [[_soft([(-.55, .1), (-.3, -.3), (-.12, .05), (-.3, .22), (-.28, -.1), (0, -.28), (.12, .06), (-.03, .2), (0, -.1), (.25, -.26), (.38, .08), (.55, .18)])]],
        'drops': [[_drop(a, .16, r) for a, r in ((-140, .46), (-105, .55), (-72, .55), (-38, .46))]],
        'puff': [[_arc(-.2, .12, .2, 60, 250), _arc(-.02, -.1, .22, 190, 360), _arc(.2, .08, .18, -80, 110), [(.44, .2), (.62, .24)], [(.42, .02), (.6, -.04)]]],
        'idea': [[_soft([(-.13, .24), (-.2, .06), (-.3, -.12), (-.2, -.36), (0, -.44), (.2, -.36), (.3, -.12), (.2, .06), (.13, .24)]), [(-.13, .28), (.13, .28)], [(-.1, .38), (.1, .38)],
                  _soft([(-.08, .2), (-.1, -.08), (0, .02), (.1, -.08), (.08, .2)])]],
        'waves': [[_arc(-.4, 0, r, -42, 42) for r in (.25, .48, .72)]],
        'shiver': [[_soft([(x - .05, -.42), (x + .09, -.22), (x - .08, -.04), (x + .09, .14), (x - .04, .36)], 4) for x in (-.32, 0, .32)]],
        'swoosh': [[_soft([(-.5, .4), (-.1, .02), (.5, -.38)]), _soft([(-.3, .02), (-.08, -.18), (.14, -.32)]), _soft([(-.1, .42), (.12, .18), (.34, .02)])]],
        'wow': [[[(-.16, -.46), (-.12, .16)], [(.2, -.46), (.14, .16)], ('fill', _arc(-.11, .4, .065, 0, 360)), ('fill', _arc(.13, .4, .065, 0, 360))]],
        'what': [[_soft([(-.4, -.24), (-.3, -.44), (-.08, -.42), (-.04, -.2), (-.2, -.02), (-.22, .16)]), ('fill', _arc(-.22, .4, .065, 0, 360)), [(.3, -.46), (.22, .16)], ('fill', _arc(.2, .4, .065, 0, 360))]],
        'boom': [[_star(0, 0, .5, .68, 9)]],
        'stitches': [[[(x, .03 * (-1) ** n), (x + .13, -.03 * (-1) ** n)] for n, x in enumerate((-.5, -.27, -.04, .19, .42))]],
        'arrow': [[_soft([(-.46, .4), (-.2, .3), (.1, .02), (.42, -.38)]), [(.12, -.36), (.44, -.4), (.42, -.06)]]],
    }[name]
    return tuple(tuple(group) for group in one)


def _light(colour) -> bool:
    return .299 * colour[0] + .587 * colour[1] + .114 * colour[2] > 190


def _hand(points, seed: int):
    """The same line drawn once more: never quite where it was."""
    luck, p = np.random.default_rng(seed).normal(0, .012, (3, 4)), np.array(points, float)
    if len(p) == 2:
        p = np.linspace(p[0], p[1], 10)
    wave = lambda along, k, a, b: luck[k, a] * np.sin((k + 1) * 3 * along + luck[k, b] * 90)
    return p + np.stack([sum(wave(p[:, 1], k, 0, 1) for k in range(3)), sum(wave(p[:, 0], k, 2, 3) for k in range(3))], 1)


def _rgb(value: str) -> tuple[int, int, int]:
    return tuple(int(value[n:n + 2], 16) for n in (1, 3, 5))


def lay(item, fmt, progress: float, ink) -> None:
    """One state's shapes onto `ink` (stroke_graphics._Ink)."""
    number = round(min(1, max(0, progress)) * (states(item) - 1))
    if item.graphic.kind == 'birds':
        return _birds(item, fmt, number, ink)
    from app.services.stroke_graphics import _written as cut
    graphic, written = item.graphic, _written(item)
    share, drawing = ((number + 1) / written, number // 2 % DRAWINGS) if number < written else (1.0, (number - written + (written + 1) // 2) % DRAWINGS)
    size, half = graphic.height * fmt.height, max(1.0, graphic.line_width * fmt.height / 2)
    x, y = graphic.to[0] * fmt.width, graphic.to[1] * fmt.height
    colours = [_rgb(value) for value in graphic.colors or [item.color]]
    groups, shown = marks(graphic.doodle or 'note'), []
    whole, before = sum(map(len, groups)), 0
    for group_number, group in enumerate(groups):
        for one in group:
            q, before = min(1.0, share * whole - before), before + 1
            if q <= 0:
                continue
            fill = one[0] == 'fill'
            points = [(x + size * u, y + size * v) for u, v in _hand(one[1] if fill else one, drawing + 7 * before)]
            shown.append((fill, points if fill else cut(points, q), colours[group_number % len(colours)]))
    if graphic.style != 'clean' and graphic.style != 'neon':  # A paler or darker edge keeps it clear on any picture.
        for fill, points, colour in shown:
            edge = (*DARK, 120) if _light(colour) else (*CREAM, 235)
            ink.lines([points], half + max(1.0, .003 * fmt.height), edge)
    for fill, points, colour in shown:
        if fill:
            ink.polygon(points, (*colour, 255))
        ink.lines([points], half * (.5 if fill else 1), (*colour, 255))


# ---- The birds

FLOCK = [(0, 0), (-1.25, .5), (-1.3, -.55), (-2.55, .95), (-2.6, -.12), (-3.7, .4)]  # In bird lengths, behind the first.
SIZES = [1, .88, .92, .8, .86, .78]


def _birds(item, fmt, number: int, ink) -> None:
    graphic = item.graphic
    size, many = graphic.height * fmt.height, graphic.birds or 3
    flock = FLOCK[:many]
    middle = [(min(p[k] for p in flock) + max(p[k] for p in flock)) / 2 for k in (0, 1)]
    way = -1 if graphic.facing == 'left' else 1
    colours = [_rgb(value) for value in graphic.colors or [item.color]]
    birds = [(graphic.to[0] * fmt.width + way * (x - middle[0]) * size, graphic.to[1] * fmt.height + (y - middle[1]) * size, size * SIZES[n], colours[n % len(colours)], number / BEAT + .35 * n)
             for n, (x, y) in enumerate(flock)]
    if graphic.from_above:
        for x, y, s, _, beat in birds:  # Their shadow on the ground, all of it one shape.
            wing = .3 + .3 * (.5 + .5 * math.sin(math.tau * beat))
            at = lambda u, v: (x + way * s * u + .28 * s, y + s * v + .38 * s)
            ink.lines([[at(-.5, 0), at(.42, 0)], [at(.05, 0), at(-.1, -wing)], [at(.05, 0), at(-.1, wing)]], .075 * s, (14, 26, 14, 90))
    for bird in reversed(birds):
        _bird(ink, *bird, way, graphic.from_above)


def _bird(ink, x, y, s, colour, beat, way, above) -> None:
    turn = math.tau * beat
    dark, pale = [round(.62 * c) for c in colour], [round(min(255, 1.1 * c + 16)) for c in colour]
    mid = [round(.82 * c) for c in colour]
    beak = (240, 150, 40, 255)

    def shape(points, tone, soft=True):
        points = _soft([*points, points[0]], 4) if soft else points
        ink.polygon([(x + way * s * u, y + s * v) for u, v in points], (*tone[:3], 255))
    if above:
        wide, lean = .45 + .42 * (.5 + .5 * math.sin(turn)), .1 * math.cos(turn)
        for side in (-1, 1):
            shape([(.16, .05 * side), (.12 + .4 * lean, .45 * side * wide), (-.02 + lean, .84 * side * wide), (-.2 + lean, .91 * side * wide), (-.2, .47 * side * wide), (-.2, .05 * side)], dark if side < 0 else mid)
        shape([(-.28, -.05), (-.62, -.13), (-.56, 0), (-.62, .13), (-.28, .05)], dark)
        shape([(.36, 0), (.2, -.1), (-.1, -.12), (-.34, 0), (-.1, .12), (.2, .1)], colour)
        shape([(.5, 0), (.4, -.09), (.27, -.09), (.2, 0), (.27, .09), (.4, .09)], pale)
        return shape([(.48, -.03), (.6, 0), (.48, .03)], beak, False)
    bob = -.05 * math.sin(turn + .6)

    def wing(root, tone, late):
        lift, flick = math.sin(turn + late), math.sin(turn + late - .85)
        elbow = (root - .1, bob - .06 - .34 * lift)
        tip = (root - .34 - .08 * abs(flick), elbow[1] - .42 * flick)
        inner = ((elbow[0] + tip[0]) / 2 - .13, (elbow[1] + tip[1]) / 2 + .1)
        shape([(root + .13, bob - .07), (root + .09, bob - .06 - .2 * lift), elbow, ((elbow[0] + tip[0]) / 2 + .02, (elbow[1] + tip[1]) / 2 - .03 * flick), tip,
               (tip[0] - .07, tip[1] + .09), inner, (inner[0] - .02, inner[1] + .09), (root - .24, bob - .02)], tone)
    wing(.05, [round(.85 * c) for c in dark], .12)
    shape([(-.27, bob), (-.66, bob - .1), (-.6, bob + .01), (-.68, bob + .08), (-.27, bob + .08)], dark)
    shape([(.3, bob - .02), (.16, bob - .16), (-.1, bob - .13), (-.34, bob), (-.14, bob + .15), (.12, bob + .17), (.26, bob + .1)], colour)
    shape([(.2, bob + .12), (.06, bob + .05), (-.14, bob + .09), (-.12, bob + .145), (.1, bob + .165)], pale)
    shape([(.45, bob - .1), (.39, bob - .21), (.27, bob - .23), (.17, bob - .15), (.17, bob - .03), (.27, bob + .04), (.39, bob + .01)], [round((a + b) / 2) for a, b in zip(colour, pale)])
    shape([(.43, bob - .13), (.57, bob - .075), (.43, bob - .03)], beak, False)
    ink.disc(x + way * s * .34, y + s * (bob - .12), max(.8, .026 * s), (22, 24, 30, 255))
    wing(0, mid, 0)
