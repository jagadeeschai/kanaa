"""Written in light: a point of light travels along each letter's own strokes, round the loops of a Tamil letter as a
hand would go, and the letter stays, cooling from white hot to its own colour.

This file finds the path. libass's letters are thinned to their centre lines, and a pen is sent along each from its
top left, straight on where strokes cross, lifting only when there is nothing left to follow. `table` is the whole
writing as short strokes with their times, in the title's own seconds: the GPU engine (gpu_render.swift, lightSource)
and the preview (playback.ts, LIGHT shaders) both draw from it, so they follow the very same hand. A karaoke line is
written as it is sung, each word from its own moment.
"""
from __future__ import annotations

import base64
import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

PRESET = 'light-write'
STROKE = 8  # Numbers in a row: x0, y0, x1, y1 (the frame's pixels, from the top left), t0, t1 (seconds), half the stroke's width there, 1 where a letter ends.
SPARK = 8  # x, y, how it flies (pixels a second), when it is struck, how long it lives, its size, how white it is.
WORK_TALL = 72  # Letters are followed at about this height, however large the title is: finer finds only the edges' roughness.
TRIES = 14  # Places a letter's first stroke is tried from.
STEP = 3.0  # Pixels of that size to a stroke.
SPEED = 70.0  # The fastest a pen goes, in letter heights a second: beyond it, several pens write at once.
LEAST, SUNG_MOST = 0.16, 0.9  # Seconds a letter takes at least; a sung word at most.
AFTER = 0.8  # Seconds the light takes to leave the letters once they are written.
LEAVING = 0.72  # Going away, the light passes over the letters in this share of the time and they burn out behind it.
SPARKS, FALL, DRAG = 0.75, 420.0, 2.2  # Struck by each stroke; pixels a second a second on a frame 1920 long; how fast they slow.


def letters_of(masks, size: tuple[int, int]) -> np.ndarray:
    """The letters alone (not their outline or shadow) as one grey picture, from ass_masks.masks."""
    width, height = size
    out = np.zeros((height, width), np.uint8)
    for (mask, _, x, y), kind in zip(masks, getattr(masks, 'kinds', [0] * len(masks))):
        if kind != 0:
            continue
        x0, y0, x1, y1 = max(0, x), max(0, y), min(width, x + mask.shape[1]), min(height, y + mask.shape[0])
        if x0 < x1 and y0 < y1:
            out[y0:y1, x0:x1] = np.maximum(out[y0:y1, x0:x1], mask[y0 - y:y1 - y, x0 - x:x1 - x])
    return out


def lines_of(ink: np.ndarray) -> list[tuple[int, int]]:
    """The rows each line of words takes. Dots and hooks standing just clear of their letters belong to them."""
    rows = np.flatnonzero(ink.any(axis=1))
    if not len(rows):
        return []
    parts = [[int(part[0]), int(part[-1]) + 1] for part in np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1)]
    tallest = max(b - a for a, b in parts)
    lines = [parts[0]]
    for n, (a, b) in enumerate(parts[1:], 1):
        above = a - lines[-1][1]
        below = parts[n + 1][0] - b if n + 1 < len(parts) else above + 1
        # What is small belongs to whatever is nearer: a dot between two lines is the lower one's more often than not.
        if above < 0.3 * tallest and (lines[-1][1] - lines[-1][0] < 0.35 * tallest or (b - a < 0.35 * tallest and above <= below)):
            lines[-1][1] = b
        else:
            lines.append([a, b])
    return [(a, b) for a, b in lines]


def _letters(ink: np.ndarray) -> list[dict]:
    """Each letter in reading order: its line, its box and its own pixels. Pieces that stand over or inside one another
    (a dot and its letter, the two halves of a sign) are one letter."""
    found = []
    for number, (top, bottom) in enumerate(lines_of(ink)):
        count, labels, stats, _ = cv2.connectedComponentsWithStats(ink[top:bottom].astype(np.uint8), connectivity=8)
        pieces = sorted((int(stats[n, 0]), int(stats[n, 0] + stats[n, 2]), n) for n in range(1, count) if stats[n, 4] >= 6)
        line: list[dict] = []
        for left, right, n in pieces:
            last = line[-1] if line else None
            if last and min(right, last['right']) - left > 0.5 * min(right - left, last['right'] - last['left']):
                last['right'] = max(last['right'], right); last['parts'].append(n)
            else:
                line.append({'line': number, 'left': left, 'right': right, 'parts': [n]})
        for letter in line:
            part = np.isin(labels[:, letter['left']:letter['right']], letter['parts'])
            rows = np.flatnonzero(part.any(axis=1))
            letter.update(top=top + int(rows[0]), bottom=top + int(rows[-1]) + 1, own=part[rows[0]:rows[-1] + 1].astype(np.uint8))
        found += line
    return found


_AROUND = [(-1, 0), (0, -1), (0, 1), (1, 0), (-1, -1), (-1, 1), (1, -1), (1, 1)]


def _near(at: tuple[int, int], among) -> list[tuple[int, int]]:
    return [(at[0] + r, at[1] + c) for r, c in _AROUND if (at[0] + r, at[1] + c) in among]


def _trimmed(line: set, least: float) -> set:
    """Without the whiskers a corner or a square end is thinned into: loose ends that soon run into another line."""
    kept = set(line)
    for end in sorted(at for at in line if len(_near(at, line)) == 1):
        run, at = [end], end
        while len(run) <= least:
            on = [p for p in _near(at, kept) if p not in run]
            if len(on) != 1:
                break
            at = on[0]
            run.append(at)
        if len(run) <= least and len(_near(run[-1], kept)) > 2:
            kept -= set(run[:-1])
    return kept


def _run(at, left: set, joined: list) -> list:
    """One stroke from `at`, straight on where lines cross, until there is no way on. Takes its pixels out of `left`."""
    run = joined + [at]
    left.discard(at)
    while True:
        ways = _near(at, left)
        if not ways:
            return run
        back = run[max(0, len(run) - 7)]
        ahead = (at[0] - back[0], at[1] - back[1])
        size = math.hypot(*ahead) or 1
        on = max(ways, key=lambda p: ((p[0] - at[0]) * ahead[0] + (p[1] - at[1]) * ahead[1]) / size / math.hypot(p[0] - at[0], p[1] - at[1]))
        left.discard(on)
        for p in ways:  # A corner cut across leaves a pixel behind that is not a way of its own.
            if p in left and not _near(p, left):
                left.discard(p)
        at = on
        run.append(at)


def _from(start, whole: set, ends: set, whisker: float) -> tuple[float, list]:
    """The whole of one piece written from `start`, and what it costs: lifts, and beginning far from the left."""
    left, strokes, at, lifted = set(whole), [], start, 0.0
    tall = 1 + max(p[0] for p in whole) - min(p[0] for p in whole)
    while left:
        joined = _near(at, whole - left)[:1] if strokes else []  # So no gap shows at a crossing.
        run = _run(at, left, joined)
        if not strokes or len(run) > max(3, whisker):
            strokes.append(run)
            at = run[-1]
        else:
            at = strokes[-1][-1]
        if left:  # The nearest place still to write; a loose end when one is about as near.
            on = min(left, key=lambda p: math.hypot(p[0] - at[0], p[1] - at[1]) - (4 if p in ends else 0))
            lifted += math.hypot(on[0] - at[0], on[1] - at[1]) / tall
            at = on
    across = [p[1] for p in whole]
    return 0.6 * len(strokes) + lifted + 3 * (start[1] - min(across)) / (1 + max(across) - min(across)) + 0.2 * (start[0] - min(p[0] for p in whole)) / tall, strokes


def follow(line: np.ndarray, whisker: float = 0) -> list[list[tuple[int, int]]]:
    """A hand's way over a thinned letter (rows, columns): strokes, each a run of touching pixels. Of the places a
    stroke can begin (loose ends, and where lines meet) it takes the one with the fewest lifts and nearest the left, so
    வ starts in its curl and leaves by its stem, as it is written. Dots come after the letter."""
    count, labels = cv2.connectedComponents(line.astype(np.uint8), connectivity=8)
    pieces = [{(int(r), int(c)) for r, c in np.argwhere(labels == n)} for n in range(1, count)]
    strokes: list = []
    for piece in sorted(pieces, key=lambda piece: (len(piece) < 0.2 * max(map(len, pieces)), min(p[1] for p in piece))):
        whole = _trimmed(piece, whisker)
        ends = {at for at in whole if len(_near(at, whole)) <= 1}
        meets = {p for at in whole if len(_near(at, whole)) > 2 for p in _near(at, whole)}
        starts = sorted(ends | meets or {min(whole, key=lambda p: p[1] + 0.6 * p[0])}, key=lambda p: (p[1], p[0]))
        strokes += min((_from(start, whole, ends, whisker) for start in starts[:TRIES]), key=lambda found: found[0])[1]
    return strokes


def _smooth(points: np.ndarray, reach: int = 2) -> np.ndarray:
    """A thinned line goes in steps of a pixel; a hand does not. Its ends stay where they are."""
    if len(points) < 2 * reach + 1:
        return points
    padded = np.pad(points, ((reach, reach), (0, 0)), mode='edge')
    out = np.stack([np.convolve(padded[:, n], np.full(2 * reach + 1, 1 / (2 * reach + 1)), 'valid') for n in (0, 1)], axis=1)
    out[[0, -1]] = points[[0, -1]]
    return out


@lru_cache(maxsize=512)
def _path(shape: tuple[int, int], pixels: bytes) -> list[np.ndarray]:
    own = np.pad(np.frombuffer(pixels, np.uint8).reshape(shape), 2)
    scale = min(1.0, WORK_TALL / own.shape[0])
    small = own if scale == 1 else (cv2.resize(own * 255, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) > 110).astype(np.uint8)
    if not small.any():
        small, scale = own, 1.0
    wide = cv2.distanceTransform(small, cv2.DIST_L2, 5)
    thin = cv2.ximgproc.thinning(small * 255) > 0
    if not thin.any():
        thin = wide == wide.max()
    strokes = []
    for run in follow(thin, 1.6 * float(np.median(wide[thin]))):
        rows = np.array(run, dtype=np.float64)
        points = _smooth(rows)
        keep = np.unique(np.r_[np.arange(0, len(points), STEP).astype(int), len(points) - 1])
        width = wide[rows[keep, 0].astype(int), rows[keep, 1].astype(int)]
        strokes.append(np.c_[(points[keep][:, ::-1] + 0.5) / scale - 2, np.maximum(1, width / scale)])
    return strokes


def path_of(letter: dict) -> list[np.ndarray]:
    """One letter's strokes in the order they are written, each rows of (x, y, half its width there) in the frame's
    pixels. A letter that comes back is followed once."""
    return [stroke + (letter['left'], letter['top'], 0) for stroke in _path(letter['own'].shape, letter['own'].tobytes())]


def _strokes(ink: np.ndarray, seconds: float, words: list[float] | None = None, length: float = 0, word_of=None, most: float = SUNG_MOST) -> np.ndarray:
    """Every stroke of the writing (STROKE numbers a row), in the order it is written. `ink`: the letters (letters_of).
    Without `words` they are written over `seconds`, one after another, or several at once when that would be too fast
    to see. `words`: when each word is sung; each is written from then. `word_of` says which word a letter belongs to."""
    letters = _letters(ink > 100)
    if not letters:
        return np.zeros((0, STROKE), np.float32)
    paths = [path_of(letter) for letter in letters]
    lengths = np.array([max(1.0, sum(float(np.hypot(*np.diff(stroke[:, :2], axis=0).T).sum()) for stroke in path)) for path in paths])
    tall = tall_of(letters)
    starts, takes = np.zeros(len(letters)), np.zeros(len(letters))

    def spread(chosen: np.ndarray, begin: float, lasts: float):
        """These letters written between `begin` and `begin + lasts`: longer strokes take longer."""
        if not len(chosen):
            return
        own = np.clip(lengths[chosen] / (SPEED * tall), min(LEAST, lasts), lasts)
        own = np.maximum(own, lengths[chosen] / lengths[chosen].sum() * lasts)
        order = np.r_[0, np.cumsum(lengths[chosen])[:-1]] / max(1e-6, lengths[chosen].sum() - lengths[chosen][-1])
        starts[chosen] = begin + order * np.maximum(0, lasts - own[-1]) if len(chosen) > 1 else begin
        takes[chosen] = np.minimum(own, begin + lasts - starts[chosen])
    if words:
        belongs = np.array([word_of(letter) for letter in letters])
        edges = [*words, max(length, words[-1] + LEAST)]
        for number, at in enumerate(words):
            spread(np.flatnonzero(belongs == number), max(0.0, at), float(np.clip(edges[number + 1] - at, LEAST, most)))
        spread(np.flatnonzero(belongs >= len(words)), 0.0, seconds)  # A subtitle is not sung.
    else:
        spread(np.arange(len(letters)), 0.0, seconds)
    rows = []
    for number, path in enumerate(paths):
        done = 0.0
        for stroke in path:
            along = np.r_[0, np.cumsum(np.hypot(*np.diff(stroke[:, :2], axis=0).T))] + done
            when = starts[number] + takes[number] * along / lengths[number]
            done = along[-1]
            if len(stroke) == 1:
                rows.append([*stroke[0, :2], *stroke[0, :2], when[0], when[0], stroke[0, 2], 0])
            rows += [[*a[:2], *b[:2], t0, t1, (a[2] + b[2]) / 2, 0] for a, b, t0, t1 in zip(stroke, stroke[1:], when, when[1:])]
        if path:
            rows[-1][7] = 1
    return np.array(rows, np.float32).reshape(-1, STROKE)


def tall_of(letters: list[dict]) -> float:
    return float(np.median([letter['bottom'] - letter['top'] for letter in letters])) if letters else 1.0


def sparks_of(strokes: np.ndarray, unit: float) -> np.ndarray:
    """What the pen strikes off as it goes (SPARK numbers a row): the same sparks every time for the same words."""
    luck = np.random.default_rng(len(strokes))
    struck = strokes[luck.random(len(strokes)) < SPARKS]
    if not len(struck):
        return np.zeros((0, SPARK), np.float32)
    way = struck[:, 2:4] - struck[:, 0:2]
    way /= np.maximum(np.hypot(*way.T), 1e-6)[:, None]
    n = len(struck)
    turn, speed = luck.uniform(0, 2 * np.pi, n), 260 * unit * luck.random(n) ** 1.6 + 30 * unit
    flies = np.c_[np.cos(turn), np.sin(turn)] * speed[:, None] - way * 70 * unit - (0, 60 * unit)
    return np.c_[struck[:, :2], flies, struck[:, 4], luck.uniform(.35, 1.1, n), unit * luck.uniform(1.0, 2.3, n) , luck.random(n)].astype(np.float32)


def _table(ink: np.ndarray, seconds: float, after: float, leaving: bool, **sung) -> dict | None:
    strokes = _strokes(ink, seconds, **sung)
    if not len(strokes):
        return None
    unit = max(ink.shape) / 1920
    tall = tall_of(_letters(ink > 100))
    return {'strokes': strokes, 'sparks': sparks_of(strokes, unit), 'end': float(strokes[:, 5].max()), 'after': after,
            'tall': tall, 'unit': unit, 'leaving': leaving}


def handles(item) -> bool:
    """Whether a title is written in light: flat words drawn by libass. A laid-out design, a 3D title and video inside
    the words only fade."""
    from app.services import ass_masks, title3d
    return (bool(item.enter and item.enter.preset == PRESET or item.exit and item.exit.preset == PRESET)
            and not (item.graphic or item.design or item.knockout or title3d.is_3d(item)) and ass_masks.available())


def writing(item, fmt) -> dict:
    """{'enter': table, 'exit': table}, each there when the title has it. The entrance's times are the title's own
    seconds, the exit's count from when it begins."""
    if not handles(item):
        return {}
    from app.services.timeline_service import title_masks
    masks = title_masks(item, fmt)
    ink = letters_of(masks or [], (fmt.width, fmt.height))
    made = {}
    if item.enter and item.enter.preset == PRESET:
        sung = {}
        if item.karaoke and item.karaoke.words:
            from app.services.title_letters import letters_for, word_numbers
            labels, _ = letters_for(item, fmt)
            numbers = word_numbers(item)

            def word_of(letter):
                found = labels[letter['top']:letter['bottom'], letter['left']:letter['right']][letter['own'] > 0]
                found = found[found > 0]
                return numbers[int(np.bincount(found).argmax()) - 1] if len(found) else 0
            sung = {'words': [min(max(0.0, at), item.length) for at in item.karaoke.words], 'length': item.length, 'word_of': word_of}
        made['enter'] = _table(ink, item.enter.duration, AFTER, False, **sung)
    if item.exit and item.exit.preset == PRESET:
        made['exit'] = _table(ink, item.exit.duration * LEAVING, item.exit.duration * (1 - LEAVING), True)
    return {way: table for way, table in made.items() if table}


def moment(item, made: dict, local: float) -> tuple[str, float] | None:
    """Which writing shows `local` seconds into the title, and its own clock then; None when the title is at rest.
    As lightMoment in playback.ts."""
    if 'exit' in made and local > item.length - item.exit.duration:
        return 'exit', local - (item.length - item.exit.duration)
    if 'enter' in made and local < made['enter']['end'] + made['enter']['after']:
        return 'enter', local
    return None


def plan(item, fmt, fps: int, frames: int, folder: Path, name: str) -> dict | None:
    """For the GPU engine: files holding the strokes and sparks, and each frame's [which table, its clock]."""
    made = writing(item, fmt)
    if not made:
        return None
    ways, tables = list(made), []
    for way in ways:
        files = {part: folder / f'{name}-{way}-{part}.f32' for part in ('strokes', 'sparks')}
        for part, path in files.items():
            made[way][part].astype('<f4').tofile(path)
        tables.append({**{part: str(path) for part, path in files.items()}, 'counts': [len(made[way]['strokes']), len(made[way]['sparks'])],
                       **{key: made[way][key] for key in ('end', 'after', 'tall', 'unit', 'leaving')}})
    shown = [moment(item, made, k / fps) for k in range(frames)]
    return {'tables': tables, 'frames': [[] if at is None else [ways.index(at[0]), round(at[1], 6)] for at in shown]}


def for_page(item, fmt) -> dict:
    """The same tables for the preview, their numbers packed as base64 floats."""
    return {way: {**{key: table[key] for key in ('end', 'after', 'tall', 'unit', 'leaving')},
                  **{part: base64.b64encode(table[part].astype('<f4').tobytes()).decode() for part in ('strokes', 'sparks')}}
            for way, table in writing(item, fmt).items()}


# How the light looks. The engine (lightSource in gpu_render.swift) and the preview (LIGHT shaders in playback.ts) hold
# the same numbers and the same maths; what follows is the fallback, and what their tests compare with.
HOT, GOLD, EMBER = np.array([1., .96, .86]), np.array([1., .74, .32]), np.array([1., .42, .10])
TRAIL, COOL, BURN, SOFT = .24, .36, .10, .3  # Seconds: the glow behind the pen, the letters' own heat, burning out, and a shadow coming up.


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / np.maximum(edge1 - edge0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


def arrival(table: dict, size: tuple[int, int]) -> np.ndarray:
    """When the pen reaches each pixel, and how far outside the letters it is (0..1): the first stroke whose own body
    covers it, else the nearest stroke."""
    width, height = size
    strokes, reach = table['strokes'], .5 * table['tall']
    near, lines = np.full((height, width), 1e9, np.float32), np.stack([np.full((height, width), table['end'], np.float32), np.ones((height, width), np.float32)])
    for x0, y0, x1, y1, t0, t1, half, _ in strokes:
        r = half + reach
        left, right, top, bottom = max(0, int(min(x0, x1) - r)), min(width, int(max(x0, x1) + r) + 1), max(0, int(min(y0, y1) - r)), min(height, int(max(y0, y1) + r) + 1)
        if left >= right or top >= bottom:
            continue
        x, y = np.arange(left, right)[None, :] + .5, np.arange(top, bottom)[:, None] + .5
        ex, ey = x1 - x0, y1 - y0
        along = np.clip(((x - x0) * ex + (y - y0) * ey) / max(ex * ex + ey * ey, 1e-6), 0, 1)
        far = np.hypot(x - x0 - ex * along, y - y0 - ey * along)
        when = t0 + (t1 - t0) * along
        key = np.where(far < half, .5 * when / table['end'] if table['end'] > 0 else 0, np.where(far < r, .5 + .5 * far / r, 1e9))
        box = np.s_[top:bottom, left:right]
        won = key < near[box]
        near[box][won], lines[0][box][won], lines[1][box][won] = key[won], when[won], np.clip((far - half) / reach, 0, 1)[won]
    return lines


def _erf(x):
    """Near enough to erf, and the same three lines in each shader."""
    a = np.abs(x)
    v = 1 + a * (.278393 + a * (.230389 + a * (.000972 + a * .078108)))
    return np.sign(x) * (1 - 1 / v ** 4)


def light_at(table: dict, t: float, size: tuple[int, int]) -> np.ndarray:
    """The light in the air at `t`: the glow of what has just been written, the pen itself, and its sparks."""
    width, height = size
    total = np.zeros((height, width, 3), np.float32)
    tall, unit = table['tall'], table['unit']
    lasting = 1 - _smoothstep(table['end'], table['end'] + table['after'], t)

    def add(x, y, reach, draw):
        left, right, top, bottom = max(0, int(x - reach)), min(width, int(x + reach) + 1), max(0, int(y - reach)), min(height, int(y + reach) + 1)
        if left < right and top < bottom:
            total[top:bottom, left:right] += draw(np.arange(left, right)[None, :] + .5, np.arange(top, bottom)[:, None] + .5)
    for x0, y0, x1, y1, t0, t1, half, last in table['strokes']:
        if t < t0:
            continue
        part = min(1.0, (t - t0) / (t1 - t0)) if t1 > t0 else 1.0
        ex, ey, age = (x1 - x0) * part, (y1 - y0) * part, max(0.0, t - t1)
        warm = math.exp(-age / TRAIL) * lasting
        if warm > .01:
            long = math.hypot(ex, ey)
            ux, uy = (ex / long, ey / long) if long > 1e-4 else (1.0, 0.0)
            tight, wide = 1.5 * half + unit, .30 * tall

            def glow(x, y):
                s, d = (x - x0) * ux + (y - y0) * uy, (y - y0) * ux - (x - x0) * uy
                out = 0
                for sigma, much, colour in ((tight, .8, GOLD), (wide, .34, EMBER)):
                    out = out + (much * warm * np.exp(-d * d / (sigma * sigma)) * .5 * (_erf(s / sigma) - _erf((s - long) / sigma)))[..., None] * colour
                return out
            add(x0 + ex / 2, y0 + ey / 2, 2.4 * wide + long / 2 + half, glow)
        nib = 1.0 if t < t1 else math.exp(-age / .07) * lasting if last else 0.0
        if nib > .01:
            px, py, core, halo = x0 + ex, y0 + ey, 1.4 * half + unit, .42 * tall

            def star(x, y):
                dx, dy = x - px, y - py
                d2 = dx * dx + dy * dy
                rays = np.exp(-np.abs(dx) / (.32 * tall) - (dy / (1.1 * unit)) ** 2) + np.exp(-np.abs(dy) / (.11 * tall) - (dx / (1.1 * unit)) ** 2)
                return nib * ((2.2 * np.exp(-d2 / (core * core)))[..., None] * HOT + (.65 * np.exp(-np.sqrt(d2) / (.4 * halo)))[..., None] * GOLD + (1.1 * rays)[..., None] * HOT)
            add(px, py, 1.4 * tall, star)
    for x0, y0, vx, vy, t0, life, wide, white in table['sparks']:
        age = t - t0
        if not 0 <= age < life:
            continue
        x, y, vx, vy = spark_at(x0, y0, vx, vy, age, unit)
        q = age / life
        shine = (1 - q) ** 1.3 * (.75 + .25 * math.sin(age * 40 + white * 20)) * 1.5 * lasting
        fast = math.hypot(vx, vy)
        ux, uy, long = (vx / fast, vy / fast, min(.02 * fast, 9 * unit)) if fast > 1e-3 else (1.0, 0.0, 0.0)
        colour = GOLD + (HOT - GOLD) * white * (1 - q)

        def spark(px, py):
            s, d = (px - x) * ux + (py - y) * uy, (py - y) * ux - (px - x) * uy
            s = np.maximum(np.abs(s) - long / 2, 0)
            d2 = (s * s + d * d) / (wide * wide)
            return (shine * (np.exp(-d2) + .16 * np.exp(-d2 / 14)))[..., None] * colour
        add(x, y, 9 * wide + long, spark)
    return total


def spark_at(x, y, vx, vy, age, unit):
    """Where a spark is `age` seconds after it is struck, and how it flies then: slowed by the air, falling."""
    slow = math.exp(-DRAG * age)
    run = (1 - slow) / DRAG
    return x + vx * run, y + vy * run + .5 * FALL * unit * age * age, vx * slow, vy * slow + FALL * unit * age


def written(rgba: np.ndarray, table: dict, t: float, when: np.ndarray | None = None) -> np.ndarray:
    """The title `rgba` (straight alpha) at `t` on its writing's clock."""
    size = (rgba.shape[1], rgba.shape[0])
    when = arrival(table, size) if when is None else when
    when, outside = when
    age = t - when
    lasting = 1 - _smoothstep(table['end'], table['end'] + table['after'], t)
    picked = rgba.astype(np.float32) / 255
    since = np.maximum(age, 0)
    if table['leaving']:
        cover, heat = np.where(age < 0, 1, np.exp(-since / BURN) * lasting), np.where(age < 0, 0, 1 - np.exp(-since / .03))
    else:
        cover, heat = _smoothstep(-.012, .012 + SOFT * np.minimum(1, 5 * outside), age), np.exp(-since / COOL) * lasting
    # Hot letters are lit by how bright they are of their own, so an outline or shadow stays dark.
    bright = picked[..., :3].max(axis=2)
    hot = EMBER + (HOT - EMBER) * np.exp(-since / BURN)[..., None] if table['leaving'] else GOLD + (HOT - GOLD) * _smoothstep(.45, .95, heat)[..., None]
    amount = (heat * _smoothstep(.12, .5, bright))[..., None]
    rgb, alpha = picked[..., :3] * (1 - amount) + hot * amount, (picked[..., 3] * cover)[..., None]
    light = 1 - np.exp(-light_at(table, t, size))
    seen = light.max(axis=2, keepdims=True)
    total, whole = light + rgb * alpha * (1 - seen), seen + alpha * (1 - seen)
    return (np.clip(np.dstack([total / np.maximum(whole, 1e-6), whole]), 0, 1) * 255 + .5).astype(np.uint8)
