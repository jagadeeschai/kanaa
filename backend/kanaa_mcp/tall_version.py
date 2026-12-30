"""A tall (9:16) version of a finished wide lyric video, as a timeline of its own. It is turned from the video as it now
is, never built again, so the words, times, colours, credits and everything a person changed by hand come along:

- pictures fill the tall frame and each shot keeps its people in it (framing.py), its zoom and its pan;
- lyrics grow to a size to read in the hand and stand clear of faces (clear_words.py);
- what follows a picture (someone in front of the words, a blur over a face) follows it still;
- light effects and the record label's intro are made in the tall shape, credits are set as on a tall film
  (turnCredits in film-credits.ts), and logos keep their size and their corner.
"""
from __future__ import annotations

import json
import logging
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from kanaa_mcp import clear_words, framing
from kanaa_mcp.lyrics import length_of

logger = logging.getLogger(__name__)
WIDTH, HEIGHT = 1080, 1920
LARGEST_SCALE = 8.0  # timeline_schema.Transform.
ZOOM = 1.1  # A shot that can't be a living picture: how much closer it comes, slowly.
FULL = 0.98  # Covering this much of the frame both ways is filling it.
TITLE_GROWS, TITLE_LARGEST = 1.5, 100
CLOSING_LOGO = 1.5
EDGE = 0.03  # Words never come closer to the frame's edge than this.
HIDDEN = {'title': 0.35, 'lyric': 0.2}  # Words behind people with more of them covered than this can't be read: they come in front, off their faces.
LETTERING = 0.9  # How wide words drawn as a picture may be on the frame.
SOFT_BALLS = ('bokeh',)  # Large pale discs: on a tall frame people fill the picture, and these cover their faces.
LYRIC_LAYERS = ('lyric-titles', 'lyrics-answer')
EFFECT_FILE = re.compile(r'^([a-z-]+?)-\d+x\d+(?:-[0-9a-f]{10})?-v\d+\.mp4$')
Size = tuple[float, float]


def is_credit(item: dict) -> bool:
    return item['id'].startswith(('credit-', 'opening-', 'closing-', 'house-'))


def is_lyric(layer: dict, item: dict) -> bool:
    return layer['kind'] == 'text' and (item['id'].startswith('lyric-line') or (layer['id'] in LYRIC_LAYERS and not is_credit(item) and not item.get('layout') and not item.get('graphic')))


def main_layer(timeline: dict) -> dict | None:
    layers = [layer for layer in timeline['layers'] if layer['kind'] == 'video']
    return next((layer for layer in layers if layer.get('magnetic')), layers[0] if layers else None)


def why_not(timeline: dict) -> str | None:
    """Why this video can't be turned, in plain words; None when it can."""
    fmt = timeline.get('format') or {}
    if fmt.get('width', 0) <= fmt.get('height', 0):
        return 'This video is not wide, so there is nothing to turn.'
    main = main_layer(timeline)
    if not main or not main['items'] or not any(is_lyric(layer, item) for layer in timeline['layers'] for item in layer['items']):
        return 'A tall version is made from a finished lyric video: one with pictures and lyrics.'
    return None


# ---- Where a picture lies on the frame -----------------------------------------------------------------------------

def value(move: dict, name: str, at: float) -> float:
    from app.services.timeline_schema import Transform, value_at
    return value_at(Transform.model_validate(move), name, at)


def shape(clip: dict, size: Size) -> Size:
    """The picture as it is shown: turned, and stretched."""
    wide, tall = size
    if (clip.get('adjust') or {}).get('rotation') in (90, 270):
        wide, tall = tall, wide
    return wide * clip.get('stretch', 1), tall


def shares(size: Size, fmt: dict) -> Size:
    """The fitted picture's width and height at scale 1, in frames."""
    fit = min(fmt['width'] / size[0], fmt['height'] / size[1])
    return size[0] * fit / fmt['width'], size[1] * fit / fmt['height']


def scales(move: dict) -> list[float]:
    return [key['v'] for key in (move.get('keyframes') or {}).get('scale') or []] or [move.get('scale', 1)]


def fills(clip: dict, size: Size, fmt: dict) -> bool:
    least = min(scales(clip['transform']))
    return min(shares(shape(clip, size), fmt)) * least >= FULL


def cover(clip: dict, size: Size, old: dict, new: dict) -> None:
    """The picture fills the new frame, as much closer than it need be as it was, about the same point of the picture."""
    was, now = shares(shape(clip, size), old), shares(shape(clip, size), new)
    move = clip['transform']
    keys = move.get('keyframes') or {}
    grow = (1 / min(now)) / min(1 / min(was), *scales(move))  # A picture with bars beside it fills the frame now.
    before = deepcopy(move)
    move['scale'] = round(min(LARGEST_SCALE, move.get('scale', 1) * grow), 4)
    for key in keys.get('scale') or []:
        key['v'] = round(min(LARGEST_SCALE, key['v'] * grow), 4)
    for axis, a, b in (('x', was[0], now[0]), ('y', was[1], now[1])):
        frames = keys.get(axis) or []
        values = [key['v'] for key in frames] or [before.get(axis, 0.5)]
        middle, closer = (values[0] + values[-1]) / 2, b * grow / a
        travel = min(1.0, closer)  # A pan keeps its pace: as far over the picture as before would leave people behind.

        def put(v: float, scale: float) -> float:
            room = max(0.0, (b * scale - 1) / 2 - 0.0005)
            return round(0.5 + max(-room, min(room, (middle - 0.5) * closer + (v - middle) * travel)), 4)
        for key in frames:
            key['v'] = put(key['v'], value(move, 'scale', key['t']))
        move[axis] = put(before.get(axis, 0.5) if not frames else middle, min(scales(move)))


def fit_drawing(clip: dict, size: Size, box: tuple[float, float, float, float], old: dict, new: dict) -> bool:
    """A see-through picture as large as the frame with something drawn in a part of it (`box`), such as words made with
    another tool: all of that stays on the frame, in the same place. False when filling the frame keeps it whole anyway."""
    was, now = shares(shape(clip, size), old), shares(shape(clip, size), new)
    move, wide, tall = clip['transform'], box[2] - box[0], box[3] - box[1]
    if wide * now[0] / min(now) <= LETTERING and tall * now[1] / min(now) <= LETTERING:
        return False
    grow = min(LETTERING / (wide * now[0]), LETTERING / (tall * now[1])) / max(scales(move))
    place = [value(move, name, length_of(clip) / 2) + ((box[n] + box[n + 2]) / 2 - 0.5) * was[n] * max(scales(move)) for n, name in enumerate(('x', 'y'))]
    keys = move.get('keyframes') or {}
    for key in keys.get('scale') or []:
        key['v'] = round(key['v'] * grow, 4)
    move['scale'] = round(move.get('scale', 1) * grow, 4)
    for n, name in enumerate(('x', 'y')):
        half = (box[n + 2] - box[n]) * now[n] * max(scales(move)) / 2
        middle = max(half + EDGE, min(1 - half - EDGE, place[n])) if half + EDGE < 0.5 else 0.5
        move[name] = round(middle - ((box[n] + box[n + 2]) / 2 - 0.5) * now[n] * max(scales(move)), 4)
        keys.pop(name, None)
    return True


def soft_film(clip: dict, size: Size, box: tuple[float, float, float, float] | None, new: dict) -> None:
    """A dark intro that can't be made again: its logo and words as large as the frame lets them be, its top and bottom
    edges fading into the black."""
    now = shares(shape(clip, size), new)
    if box:
        larger = max(1.0, min(LETTERING / (max(0.5 - box[0], box[2] - 0.5) * 2 * now[0]), 1 / min(now)))
        clip['transform'].update(x=0.5, y=0.5, scale=round(larger, 4), keyframes={})
        now = now[0] * larger, now[1] * larger
    if now[1] < FULL and not clip.get('shape_mask'):
        clip['shape_mask'] = {'points': [[x, round(0.5 + side * (now[1] / 2 - 0.05), 4)] for x, side in ((-0.1, -1), (1.1, -1), (1.1, 1), (-0.1, 1))], 'feather': 0.05}


def carry(clip: dict, size: Size, old: dict, new: dict, larger: float = 1.0) -> None:
    """Something small over the picture (a logo, a small picture): as large as it was, by the same corner."""
    was, now = shares(shape(clip, size), old), shares(shape(clip, size), new)
    move = clip['transform']
    keys = move.get('keyframes') or {}
    grow = was[0] * old['width'] / (now[0] * new['width']) * larger
    grow = min(grow, 0.9 / (max(now) * max(scales(move))))
    rest = {axis: value(move, axis, length_of(clip) / 2) for axis in ('x', 'y')}
    move['scale'] = round(move.get('scale', 1) * grow, 4)
    for key in keys.get('scale') or []:
        key['v'] = round(key['v'] * grow, 4)
    for axis, side, share in (('x', 'width', now[0]), ('y', 'height', now[1])):
        by = 0.0 if rest[axis] < 1 / 3 else 1.0 if rest[axis] > 2 / 3 else 0.5  # The edge it stands by, or the middle.
        ratio = old[side] / new[side]
        half = share * max(scales(move)) / 2
        there = by + (rest[axis] - by) * ratio
        inside = max(half, min(1 - half, there)) if half < 0.5 else 0.5
        for spot in [*(keys.get(axis) or []), None]:
            v = spot['v'] if spot else move.get(axis, 0.5)
            v = round(by + (v - by) * ratio + inside - there, 4)
            if spot:
                spot['v'] = v
            else:
                move[axis] = v


class Pictures:
    """The main track before and after, for whatever must stay on the same spot of the picture."""
    def __init__(self, before: list[dict], after: list[dict], sizes: dict[int, Size], old: dict, new: dict):
        self.before, self.after, self.sizes, self.old, self.new = before, after, sizes, old, new

    def at(self, moment: float) -> tuple[dict, dict] | None:
        return next(((was, now) for was, now in zip(self.before, self.after) if was['start'] - 1e-6 <= moment < was['start'] + length_of(was) and was['media_id'] in self.sizes and now['media_id'] in self.sizes), None)

    def through(self, x: float, y: float, moment: float) -> tuple[float, float, float] | None:
        """Where this point of the old frame's picture is on the new one, and how many times larger the picture is, in pixels."""
        pair = self.at(moment)
        if pair is None:
            return None
        was, now = pair
        a, b = shares(shape(was, self.sizes[was['media_id']]), self.old), shares(shape(now, self.sizes[now['media_id']]), self.new)
        t = max(0.0, moment - was['start'])
        s, z = value(was['transform'], 'scale', t), value(now['transform'], 'scale', t)
        there = [value(now['transform'], name, t) + (v - value(was['transform'], name, t)) * (b[n] * z) / (a[n] * s) for n, (name, v) in enumerate((('x', x), ('y', y)))]
        return there[0], there[1], b[0] * z * self.new['width'] / (a[0] * s * self.old['width'])

    def path(self, item: dict) -> bool:
        """The item's own place, moment by moment, moved to the same spots of the picture. False with no picture under it."""
        move, length = item['transform'], item['length']
        keys = move.setdefault('keyframes', {})
        times = {0.0, round(length, 3), *(round(key['t'], 3) for name in ('x', 'y') for key in keys.get(name) or [] if key['t'] <= length)}
        times |= {round(edge - item['start'], 3) for clip in self.before for edge in (clip['start'], clip['start'] + length_of(clip) - 0.02) if 0 < edge - item['start'] < length}
        times |= {round(step * 0.25, 3) for step in range(int(length / 0.25) + 1)} if any(clip['transform'].get('keyframes') for clip in self.after) else set()
        places = []
        for t in sorted(times)[:1900]:
            found = self.through(value(move, 'x', t), value(move, 'y', t), item['start'] + min(t, length - 0.001))
            if found:
                places.append((t, *found))
        if not places:
            return False
        for n, name in enumerate(('x', 'y'), 1):
            move[name] = round(places[0][n], 4)
            keys[name] = [{'t': place[0], 'v': round(place[n], 4), 'ease': 'linear'} for place in places] if max(abs(place[n] - places[0][n]) for place in places) > 0.002 else []
        for name in ('x', 'y'):
            if not keys[name]:
                del keys[name]
        return True


# ---- Words ---------------------------------------------------------------------------------------------------------

def settle(item: dict) -> bool:
    """A title that was moved about to keep clear of people, stay with someone or lie on a surface goes back to where it
    was put by hand: those paths belong to the wide frame. True when it followed something and no longer does."""
    item.pop('lyric_depth', None)  # What Off would put back was laid out for the wide frame.
    move = item['transform']
    for name, fields in (('keep_clear', ('x', 'y')), ('stay_with', ('x', 'y', 'scale'))):
        kept = item.pop(name, None)
        if not kept:
            continue
        keys = move.setdefault('keyframes', {})
        for field in fields:
            move[field] = kept.get(field, move.get(field))
            keys.pop(field, None)
            if kept.get(f'{field}_keys'):
                keys[field] = kept[f'{field}_keys']
        if name == 'stay_with':
            return True
    return item.pop('pin', None) is not None


def follows(item: dict) -> bool:
    """Its path has many points over more than a moment: it follows something in the picture, and is no entrance."""
    keys = item['transform'].get('keyframes') or {}
    return any(len(keys.get(name) or []) > 4 and keys[name][-1]['t'] - keys[name][0]['t'] > 1.5 for name in ('x', 'y'))


def middle_of(item: dict, fmt: dict, measure) -> tuple[Size, Size] | None:
    """The middle and the size of a title's own letters on the frame, half way through it."""
    letters = measure(item, fmt)
    if letters is None:
        return None
    t = item['length'] / 2
    x, y, scale = (value(item['transform'], name, t) for name in ('x', 'y', 'scale'))
    return (x + ((letters[0] + letters[2]) / 2 - 0.5) * scale, y + ((letters[1] + letters[3]) / 2 - 0.5) * scale), ((letters[2] - letters[0]) * scale, (letters[3] - letters[1]) * scale)


def move_by(item: dict, by: Size) -> None:
    move = item['transform']
    for name, more in zip(('x', 'y'), by):
        move[name] = round(move.get(name, 0.5) + more, 4)
        for key in (move.get('keyframes') or {}).get(name) or []:
            key['v'] = round(key['v'] + more, 4)


def resize(item: dict, grow: float) -> None:
    for name in ('size', 'subtitle_size'):
        if item.get(name):
            item[name] = max(10, min(TITLE_LARGEST, round(item[name] * grow)))


def keep_inside(item: dict, fmt: dict, measure) -> None:
    """A title moved by hand stays on the frame all the way. A place mostly off it is where it comes from or goes to: that stays."""
    keys = item['transform'].get('keyframes') or {}
    letters = measure(item, fmt) if keys.get('x') or keys.get('y') else None
    if letters is None:
        return
    for n, name in enumerate(('x', 'y')):
        for key in keys.get(name) or []:
            scale = value(item['transform'], 'scale', key['t'])
            half, away = (letters[n + 2] - letters[n]) * scale / 2, ((letters[n] + letters[n + 2]) / 2 - 0.5) * scale
            middle = key['v'] + away
            if half < 0.5 - EDGE and 0 < middle < 1:
                key['v'] = round(max(EDGE + half, min(1 - EDGE - half, middle)) - away, 4)


def runs_by(item: dict) -> bool:
    """A line that runs across the frame from side to side, as a ticker."""
    keys = (item['transform'].get('keyframes') or {}).get('x') or []
    return bool(keys) and abs(keys[-1]['v'] - keys[0]['v']) > 0.9


def turn_ticker(item: dict) -> None:
    """The same share of the width, so it runs on as many rows as it did, under the lyrics (or over them)."""
    low = value(item['transform'], 'y', item['length'] / 2) > 0.5
    item['transform'].update(y=0.87 if low else 0.06)
    item['transform']['keyframes'].pop('y', None)


def together(items: list[dict]) -> list[list[dict]]:
    """Titles on screen at the same time, as one group each, in order."""
    groups: list[list[dict]] = []
    until = -1.0
    for item in sorted(items, key=lambda each: each['start']):
        if item['start'] < until - 1e-6:
            groups[-1].append(item)
        else:
            groups.append([item])
        until = max(until, item['start'] + item['length'])
    return groups


def turn_titles(group: list[dict], old: dict, new: dict, measure) -> None:
    """Titles that are neither lyrics nor credits: larger, in the same part of the frame, all of them inside it, and none
    over another. Graphics and laid-out designs are set by shares of the frame, and a knockout fills it: they stay."""
    before = [(item, found) for item in group if not (item.get('graphic') or item.get('design') or item.get('knockout')) and (found := middle_of(item, old, measure))]
    if not before:
        return
    for item, _ in before:
        if len(before) > 1 or item.get('subtitle') or item.get('layout'):  # Others stand round it, or it is a block: its rows stay as they are.
            resize(item, min(TITLE_GROWS, clear_words.ROW / max(1e-6, middle_of(item, new, measure)[1][0]), TITLE_LARGEST / item['size']))
        else:
            clear_words.enlarge(item, new, measure)
    before.sort(key=lambda each: each[1][0][1])
    first, last = before[0][1][0][1], before[-1][1][0][1]
    tall = [middle_of(item, new, measure)[1][1] for item, _ in before]
    top, bottom = clear_words.ROOM['tall']
    high, low = max(first, min(0.5, top + tall[0] / 2)), min(last, max(0.5, bottom - tall[-1] / 2))
    place = (lambda y: high + (y - first) * (low - high) / (last - first)) if last - first > 1e-3 else (lambda y: min(low, high))
    ys = [place(found[0][1]) for _, found in before]
    # Closer together than before, they may need to be smaller; lines that were on one row side by side don't count.
    fit = min([(b - a) / ((h + k) / 2 * 1.15) for a, b, h, k, one, two in zip(ys, ys[1:], tall, tall[1:], before, before[1:]) if two[1][0][1] - one[1][0][1] > 0.02], default=1.0)
    for (item, found), y in zip(before, ys):
        if fit < 1:
            resize(item, max(0.5, fit))
        middle, size = middle_of(item, new, measure)
        best = clear_words.spot(size, (found[0][0], y), [], (0.0, 1.0))
        move_by(item, (best[0] - middle[0], best[1] - middle[1]))


def follow_card(item: dict, share: float, old: dict, new: dict, measure) -> None:
    """Words typed over a card that is kept whole: the card is as wide as the frame still, so are they; only up and down
    shrinks with it. `share`: the card's height, of what it was."""
    before, after = middle_of(item, old, measure), middle_of(item, new, measure)
    if before and after:
        move_by(item, (before[0][0] - after[0][0], 0.5 + (before[0][1] - 0.5) * share - after[0][1]))


# A signature card (signature_card_service.py): the poet's portrait at the left of a sheet of paper, the words typed at the right.
PORTRAIT, PORTRAIT_SHARE, PAPER_ONLY = (0.3, 0.47), 0.326, 0.835  # Its middle, how wide it is, and the middle of the empty part.
PORTRAIT_WIDE, PORTRAIT_Y, PORTRAIT_ENDS, CARD_WORDS = 0.5, 0.21, 0.4, (0.06, 0.42, 0.94, 0.86)
PORTRAIT_ALONE = 0.44, 0.72  # With no words on it: its middle, and how wide.


def turn_card(timeline: dict, main: dict, clip: dict, words: list[dict], size: Size, old: dict, new: dict, measure) -> bool:
    """The card on a tall sheet: its own paper fills the frame, the portrait stands at the top and the words under it.
    False when there is no layer free for the portrait, or its words are part of the picture."""
    from app.services.timeline_schema import MAX_LAYERS
    found = [(item, place) for item in words if (place := middle_of(item, old, measure))]
    videos = [layer for layer in timeline['layers'] if layer['kind'] == 'video']
    ends = clip['start'] + length_of(clip)
    free = next((layer for layer in videos if layer is not main and layer.get('blend', 'normal') == 'normal' and not layer.get('hidden')
                 and all(item['start'] + length_of(item) <= clip['start'] or item['start'] >= ends for item in layer['items'])), None)
    if (words and not found) or (free is None and len(videos) >= MAX_LAYERS):
        return False
    wide, tall = shares(shape(clip, size), new)
    portrait = {**deepcopy(clip), 'id': f"{clip['id'][:50]}-portrait", 'name': 'Portrait', 'transition_in': None}
    ends_at, y, across = (PORTRAIT_ENDS, PORTRAIT_Y, PORTRAIT_WIDE) if found else (1.1, *PORTRAIT_ALONE)
    larger = across / (PORTRAIT_SHARE * wide)
    portrait['transform'].update(scale=round(larger, 4), x=round(0.5 - (PORTRAIT[0] - 0.5) * wide * larger, 4), y=round(y - (PORTRAIT[1] - 0.5) * tall * larger, 4), keyframes={})
    portrait['shape_mask'] = {'points': [[-0.1, -0.1], [1.1, -0.1], [1.1, ends_at], [-0.1, ends_at]], 'feather': 0.02}
    fill = 1.004 / min(wide, tall)
    clip['transform'].update(scale=round(fill, 4), x=round(0.5 - (PAPER_ONLY - 0.5) * wide * fill, 4), y=0.5, keyframes={})
    if free is None:
        free = {**{key: value for key, value in main.items() if key != 'items'}, 'id': 'signature-portrait', 'name': 'Portrait', 'magnetic': False, 'items': []}
        timeline['layers'].insert(timeline['layers'].index(main) + 1, free)
    free['items'] = sorted([*free['items'], portrait], key=lambda item: item['start'])
    if not found:
        return True
    # The words keep their places among themselves, as one block.
    edges = [(m[0] - s[0] / 2, m[1] - s[1] / 2, m[0] + s[0] / 2, m[1] + s[1] / 2) for _, (m, s) in found]
    box = min(e[0] for e in edges), min(e[1] for e in edges), max(e[2] for e in edges), max(e[3] for e in edges)
    grow = min((CARD_WORDS[2] - CARD_WORDS[0]) * new['width'] / ((box[2] - box[0]) * old['width']), (CARD_WORDS[3] - CARD_WORDS[1]) * new['height'] / ((box[3] - box[1]) * old['height']))
    for item, (middle, _) in found:
        for name in ('size', 'subtitle_size'):
            if item.get(name):
                item[name] = max(8, min(TITLE_LARGEST, round(item[name] * grow * old['width'] / new['width'])))
        there = [sum(CARD_WORDS[n::2]) / 2 + (middle[n] - (box[n] + box[n + 2]) / 2) * old[side] * grow / new[side] for n, side in enumerate(('width', 'height'))]
        now = middle_of(item, new, measure)[0]
        move_by(item, (there[0] - now[0], there[1] - now[1]))
    return True


# ---- The whole video -----------------------------------------------------------------------------------------------

def turn(timeline: dict, *, size_of: Callable[[int], Size | None], people_in: Callable[[int, float], dict | None], remake: Callable[[dict], 'tuple[int, bool] | None'] = lambda clip: None,
         intro: Callable[[dict], int | None] = lambda clip: None, effect: Callable[[int], 'tuple[str, int] | None'] = lambda media_id: None,
         drawn: Callable[[int, bool], 'tuple[float, float, float, float] | None'] = lambda media_id, film: None, card: Callable[[int], bool] = lambda media_id: False,
         credits: Callable[[dict, dict], dict] = lambda timeline, old: timeline, refly: Callable[[dict], int | None] = lambda clip: None, measure=clear_words.ink, say: Callable[[str, int], None] = lambda phase, percent: None) -> tuple[dict, dict]:
    """(the tall timeline, what was done). `timeline` itself is not touched.
    remake(clip): a living picture made by an older Kanaa again -> (media id, True), or (photo, False) to keep a plain zoom.
    intro(clip): the same intro made tall; effect(media id): a light's name and the same light made tall.
    drawn(media id, film): the part of a see-through picture (film: of a dark film) that has anything in it. card(media id):
    whether it is a signature card with its words typed over it. credits(timeline, the old format) sets the credits.
    refly(clip): a living picture made again with the flight its link now asks for -> media id, or None."""
    from app.services.timeline_schema import Timeline
    problem = why_not(timeline)
    if problem:
        raise ValueError(problem)
    timeline = Timeline.model_validate(timeline).model_dump(by_alias=True, mode='json')
    old = dict(timeline['format'])
    new = timeline['format'] = {**old, 'width': WIDTH, 'height': HEIGHT}
    main = main_layer(timeline)
    done: dict[str, Any] = {'shots': len(main['items']), 'framed': 0, 'lines': 0, 'moved': 0, 'remade': 0, 'plain': 0, 'let_go': 0, 'kept_whole': 0, 'graphics': 0, 'lights_out': 0}
    before = deepcopy(main['items'])
    known: dict[int, Size | None] = {}
    others = [layer for layer in timeline['layers'] if layer['kind'] == 'video' and layer is not main]

    def size(media_id: int) -> Size | None:
        if media_id not in known:
            known[media_id] = size_of(media_id)
        return known[media_id]

    # 1. The pictures themselves. An older living picture is made again: its cut-outs were rougher, and show more this close.
    living = [clip for clip in main['items'] if clip.get('living')]
    for number, clip in enumerate(living):
        say(f'Making the moving pictures, {number + 1} of {len(living)}', 5 + 60 * number // len(living))
        again = remake(clip)
        if again is None:
            continue
        shown, moving = again
        copies = [item for layer in others for item in layer['items'] if item['media_id'] == clip['media_id'] and clip['start'] - 1e-3 <= item['start'] < clip['start'] + length_of(clip)]
        for item in (clip, *copies):
            if not moving:
                item.update({'in': 0, 'out': round(length_of(item), 6), 'speed': 1, 'ramp': None, 'living': None})
            item['media_id'] = shown
        if moving:
            done['remade'] += 1
        else:
            done['plain'] += 1
            start = clip['transform'].get('scale', 1)
            clip['transform'].setdefault('keyframes', {})['scale'] = [{'t': 0, 'v': start, 'ease': 'linear'}, {'t': round(length_of(clip), 3), 'v': round(start * ZOOM, 4), 'ease': 'linear'}]
    counted = lambda phase, start, end: lambda number, total: say(f'{phase}, {number} of {total}', start + (end - start) * number // total)
    say('Framing the people', 66)
    whole = []  # Cards and intros drawn for a wide frame, which cropping would cut.
    for clip in main['items']:
        if clip['id'].startswith('brand-intro'):
            made = intro(clip)
            if made is not None:
                clip['media_id'] = made
                continue
            whole.append(clip)
            if size(clip['media_id']):
                soft_film(clip, size(clip['media_id']), drawn(clip['media_id'], True), new)
        elif clip['id'].startswith('signature') or card(clip['media_id']):
            whole.append(clip)
        elif size(clip['media_id']):
            cover(clip, size(clip['media_id']), old, new)
    kept_ids = {clip['id'] for clip in whole} | {clip['id'] for clip in main['items'] if clip['id'].startswith('brand-intro')}
    framed = {**main, 'items': [clip for clip in main['items'] if clip['id'] not in kept_ids]}
    done['framed'] = framing.frame_people({'format': new, 'layers': [framed]}, {media_id: found for media_id, found in known.items() if found}, people_in, counted('Framing the people', 66, 74))

    # 2. What lies over them.
    say('Placing everything over the pictures', 74)
    pictures = Pictures(before, main['items'], {media_id: found for clip in (*before, *main['items']) for media_id in [clip['media_id']] if (found := size(media_id))}, old, new)
    done['lights_out'] = turn_overlays(others, before, main['items'], pictures, size, effect, drawn, people_in, old, new)
    for clip in (item for layer in timeline['layers'] if layer['kind'] == 'video' for item in layer['items']):
        if clip.get('shape_mask'):
            points = [pictures.through(x, y, clip['start'] + length_of(clip) / 2) for x, y in clip['shape_mask']['points']]
            if all(points):
                clip['shape_mask']['points'] = [[round(max(-0.1, min(1.1, x)), 4), round(max(-0.1, min(1.1, y)), 4)] for x, y, _ in points]
    for layer in timeline['layers']:
        for item in layer['items'] if layer['kind'] == 'blur' else []:
            if item['width'] < 1 or item['height'] < 1:
                larger = (pictures.through(0.5, 0.5, item['start'] + item['length'] / 2) or (0, 0, 1))[2]
                if pictures.path(item):
                    item['width'] = round(max(0.02, min(1, item['width'] * larger * old['width'] / new['width'])), 4)
                    item['height'] = round(max(0.02, min(1, item['height'] * larger * old['height'] / new['height'])), 4)
        for item in layer['items'] if layer['kind'] == 'adjust' else []:
            item['cinema_bars'] = False
        if layer['kind'] == 'captions':
            layer['size'] = min(TITLE_LARGEST, round(layer['size'] * 1.4))
    if timeline.get('finish'):
        timeline['finish']['letterbox'] = False  # Bars at the top and bottom are for wide films.

    # 3. Words.
    texts = [layer for layer in timeline['layers'] if layer['kind'] == 'text']
    lyric_ids = {item['id'] for layer in texts for item in layer['items'] if is_lyric(layer, item)}
    titles = [item for layer in texts for item in layer['items'] if item['id'] not in lyric_ids and not (layer['id'].startswith('credits-') and item.get('layout') in ('film', 'corner'))]
    say('Placing the words', 78)
    for layer in texts:
        for item in layer['items']:
            done['let_go'] += settle(item)
            done['graphics'] += bool(item.get('graphic'))
            if item['id'] in lyric_ids:
                item['text'] = item['text'].replace('…', '...')  # Arima draws … as a single dot.
    for clip in list(whole):
        words = [item for item in titles if clip['start'] <= item['start'] + item['length'] / 2 < clip['start'] + length_of(clip)]
        if not size(clip['media_id']):
            continue
        if (card(clip['media_id']) or (clip['id'].startswith('signature') and words)) and turn_card(timeline, main, clip, words, size(clip['media_id']), old, new, measure):
            whole.remove(clip)
        else:
            for item in words:
                follow_card(item, shares(size(clip['media_id']), new)[1] / shares(size(clip['media_id']), old)[1], old, new, measure)
        titles = [item for item in titles if item not in words]
    done['kept_whole'] = len(whole)
    for item in [item for item in titles if runs_by(item) and not follows(item)]:
        turn_ticker(item)
        titles.remove(item)
    for group in together([item for item in titles if not (follows(item) and pictures.path(item))]):
        turn_titles(group, old, new, measure)
    behind = behind_people(timeline) & (lyric_ids | {item['id'] for item in titles})
    timeline = credits(timeline, old)
    main = main_layer(timeline)
    say('Placing the lyrics clear of people', 86)
    done['lines'] = len(lyric_ids)
    texts = [layer for layer in timeline['layers'] if layer['kind'] == 'text']
    shown = {'format': new, 'layers': [{**main, 'items': [clip for clip in main['items'] if clip['id'] not in kept_ids]}, *copy_of_items(texts)]}
    # On the narrower frame somebody can stand in front of words that were clear of them.
    hidden: dict[str, float] = {}
    done['moved'] = clear_words.place(shown, people_in, measure=measure, chosen=lambda item: item['id'] in lyric_ids, hidden=hidden, heard=counted('Placing the lyrics clear of people', 86, 97))
    clear_words.place(shown, people_in, measure=measure, chosen=lambda item: item['id'] in behind - lyric_ids, larger=False, move=move_by, hidden=hidden)
    unread = {name for name, share in hidden.items() if name in behind and share > HIDDEN['lyric' if name in lyric_ids else 'title']}
    if unread:
        come_forward(timeline, unread)
        clear_words.place(shown, people_in, measure=measure, chosen=lambda item: item['id'] in unread - lyric_ids, larger=False, move=move_by, face=4 * clear_words.FACE)
    for item in titles:
        keep_inside(item, new, measure)
    for layer in [layer for layer in timeline['layers'] if layer['kind'] == 'text']:
        style, sizes = layer.get('style') or {}, [item['size'] for item in layer['items'] if item['id'] in lyric_ids]
        if sizes and style.get('size'):  # The layer's own size, which new lines take.
            style['size'] = max(set(sizes), key=sizes.count)
    fly_again(timeline, size, refly)
    return Timeline.model_validate(timeline).model_dump(by_alias=True, mode='json'), done


def fly_again(timeline: dict, size: Callable[[int], Size | None], refly: Callable[[dict], int | None]) -> None:
    """The camera flying on into the next picture (fly_through.py) is drawn for how both are framed, so it is made again."""
    from app.services import fly_through
    items, frame = main_layer(timeline)['items'], (timeline['format']['width'], timeline['format']['height'])

    def lies(clip: dict, end: bool) -> dict:
        keys = clip['transform'].get('keyframes') or {}
        return {key: keys[key][-1 if end else 0]['v'] if keys.get(key) else clip['transform'].get(key, 1 if key == 'scale' else 0.5) for key in ('x', 'y', 'scale')}
    for clip, following in zip(items, [*items[1:], None]):
        fly = (clip.get('living') or {}).get('fly')
        if not fly:
            continue
        sizes = following and following.get('living') and (size(clip['media_id']), size(following['media_id']))
        if sizes and all(sizes):
            clip['living']['fly'] = {**fly, **fly_through.framed(lies(clip, True), lies(following, False), frame, sizes)}
        else:  # The next picture is no longer one it can fly into.
            clip['living']['fly'] = None
        made = refly(clip)
        if made is None:
            clip['living']['fly'] = fly  # As it was: a small jump at the cut, and the editor puts it right.
            continue
        was = clip['media_id']
        for layer in timeline['layers']:
            for item in layer['items'] if layer['kind'] == 'video' else []:
                if item['media_id'] == was and clip['start'] - 1e-3 <= item['start'] < clip['start'] + length_of(clip):
                    item['media_id'] = made
                    if item is not clip and item.get('living'):
                        item['living'] = deepcopy(clip['living'])


def same_shape(item: dict, size: Size, clip: dict, under: Size) -> bool:
    a, b = shape(item, size), shape(clip, under)
    return abs(a[0] / a[1] - b[0] / b[1]) <= 0.02 * b[0] / b[1]


def same_place(item: dict, clip: dict) -> bool:
    """Whether this lies exactly on the picture under it, and moves with it."""
    later = item['start'] - clip['start']
    last = min(length_of(item), length_of(clip) - later)
    return all(abs(value(item['transform'], name, t) - value(clip['transform'], name, max(0.0, later + t))) < 0.02 for t in (0.0, last / 2, last) for name in ('x', 'y', 'scale'))


def turn_overlays(layers: list[dict], before: list[dict], after: list[dict], pictures: Pictures, size: Callable[[int], Size | None], effect, drawn, people_in, old: dict, new: dict) -> int:
    """Every picture layer over the main track. Returns how many lights were left out."""
    from app.services.shorts import _with_picture
    left_out = 0

    def on_a_face(item: dict) -> bool:
        moments = [item['start'] + length_of(item) * part for part in (0.2, 0.5, 0.8)]
        for moment in moments:
            clip = next((clip for clip in after if clip['start'] <= moment < clip['start'] + length_of(clip)), None)
            found = clip and people_in(clip['media_id'], round(clip['in'] + (moment - clip['start']) * clip['speed'], 1))
            if found and any(clear_words.on_frame(box, clip, moment - clip['start'], (found['width'], found['height']), new) for box in found['face_boxes']):
                return True
        return False
    owners = {clip['popout']['person_clip_id']: clip for clip in after if clip.get('popout')}
    for layer in layers:
        for item in list(layer['items']):
            item['transform'].setdefault('keyframes', {})
            if item['id'] in owners:  # The person of a pop-out moves with their picture.
                item['transform'] = deepcopy(owners[item['id']]['transform'])
                continue
            shown = size(item['media_id'])
            if not shown:
                continue
            pair = pictures.at(item['start'] + 1e-3)
            # A copy of the picture (someone in front of the words, the ground), or a light drawn for it (the glow of a lamp).
            if pair and same_place(item, pair[0]) and (item['media_id'] == pair[1]['media_id'] or (same_shape(item, shown, pair[0], size(pair[0]['media_id'])) and not effect(item['media_id']))):
                item['transform'] = _with_picture(item, pair[1])
                continue
            if fills(item, shown, old):
                made = effect(item['media_id'])
                if made and made[0] in SOFT_BALLS and on_a_face(item):
                    layer['items'].remove(item)
                    left_out += 1
                    continue
                if made and size(made[1]):
                    item['media_id'] = made[1]
                    if fills(item, size(made[1]), new):
                        continue
                box = None if made else drawn(item['media_id'], False)
                if not (box and fit_drawing(item, shown, box, old, new)):
                    cover(item, size(item['media_id']), old, new)
            else:
                carry(item, shown, old, new, CLOSING_LOGO if item['id'] == 'closing-logo' else 1.0)
    return left_out


def copy_of_items(layers: list[dict]) -> list[dict]:
    """The layers with lists of their own, holding the same items: taking one out of a layer leaves these as they were."""
    return [{**layer, 'items': list(layer['items'])} for layer in layers]


def stands_in_front(layer: dict) -> list[dict]:
    return [item for item in layer['items'] if item.get('cutout') == 'remove'] if layer['kind'] == 'video' else []


def behind_people(timeline: dict) -> set[str]:
    """The words with somebody cut out on a layer over them. A knocked-out title is a card, not words behind anyone."""
    found = set()
    for n, layer in enumerate(timeline['layers']):
        if layer['kind'] == 'text':
            fronts = [item for above in timeline['layers'][n + 1:] for item in stands_in_front(above)]
            found |= {item['id'] for item in layer['items'] if not item.get('knockout') and any(front['start'] < item['start'] + item['length'] / 2 < front['start'] + length_of(front) for front in fronts)}
    return found


def come_forward(timeline: dict, unread: set[str]) -> None:
    """These words go to a layer over the people who stood in front of them; the others stay behind them."""
    layers = timeline['layers']
    for layer in [layer for layer in layers if layer['kind'] == 'text' and any(item['id'] in unread for item in layer['items'])]:
        moved = [item for item in layer['items'] if item['id'] in unread]
        layer['items'] = [item for item in layer['items'] if item['id'] not in unread]
        top = max(n for n, other in enumerate(layers) if stands_in_front(other))
        # The second lyric layer, when it is free: the editor treats what is on it as lyrics.
        name = LYRIC_LAYERS[1] if layer['id'] == LYRIC_LAYERS[0] and all(other['id'] != LYRIC_LAYERS[1] for other in layers) else f"{layer['id'][:40]}-clear"
        layers.insert(top + 1, {**layer, 'id': name, 'name': f"{(layer.get('name') or 'Words')[:40]} (in front)", 'items': moved})
    timeline['layers'] = [layer for layer in layers if layer['items'] or layer['kind'] != 'text']


# ---- With Kanaa running --------------------------------------------------------------------------------------------

def drawn_part(path: Path, film: bool) -> tuple[float, float, float, float] | None:
    """The part of a see-through picture, or of the last half of a dark film, that has anything in it, as shares of it."""
    import cv2
    import numpy as np
    seen = None
    if film:
        video = cv2.VideoCapture(str(path))
        count = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
        for part in (0.55, 0.7, 0.85):
            video.set(cv2.CAP_PROP_POS_FRAMES, int(count * part))
            read, frame = video.read()
            if read:
                bright = frame.max(axis=2) > 90
                seen = bright if seen is None else seen | bright
        video.release()
    else:
        picture = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if picture is not None and picture.ndim == 3 and picture.shape[2] == 4:
            seen = picture[..., 3] > 24
    if seen is None or not seen.any():
        return None
    ys, xs = np.flatnonzero(seen.any(axis=1)), np.flatnonzero(seen.any(axis=0))
    height, width = seen.shape
    return float(xs[0] / width), float(ys[0] / height), float((xs[-1] + 1) / width), float((ys[-1] + 1) / height)


def make(api, timeline: dict, say: Callable[[str, int], None] = lambda phase, percent: None) -> tuple[dict, dict]:
    """turn(), its pieces made by Kanaa (its REST API, as the lyric builder uses it)."""
    from app.core.config import settings
    from app.services import brand_intro_service, effect_service
    from app.services import living_picture_service as living
    from kanaa_mcp import film_credits, signature
    shown: dict[int, dict | None] = {}
    old = timeline['format']

    def media(media_id: int) -> dict | None:
        if media_id not in shown:
            try:
                shown[media_id] = api.get(f'/photos/{media_id}')
            except Exception:  # noqa: BLE001 - deleted since: it stays as it is, and the editor says so.
                shown[media_id] = None
        return shown[media_id]

    def size_of(media_id: int) -> Size | None:
        item = media(media_id) or {}
        return (float(item['width']), float(item['height'])) if item.get('width') and item.get('height') else None

    def finished(made: dict, key: str, ready: str | None = None) -> int:
        """The media a request made, at once or as a job."""
        if made.get('job_id'):
            status = api.wait(made['job_id'], timeout=1800)
            return int(status.get(key) or (status.get('result') or {})[key])
        return int(made[ready or key])

    def remake(clip: dict) -> tuple[int, bool] | None:
        link, video = clip['living'], media(clip['media_id'])
        photo = media(int(link['original_media_id']))
        if not video or not photo or not video.get('duration'):
            return None
        seconds, choice = float(video['duration']), living.choice_of(link)
        if living.version_of(Path(video['absolute_path']), Path(photo['absolute_path']), seconds, old['fps'], choice) in (None, living.LAYERS):
            return None
        try:
            made = api.post(f"/photos/{photo['id']}/living", {'seconds': round(max(seconds, clip['out']), 2), 'fps': old['fps'], 'clean_only': True, **dict(zip(('move', 'strength', 'dust', 'mist', 'weather', 'weather_amount', 'to_dust'), choice)), 'energy': choice[8], 'day': choice[9], 'who': choice[10], 'act': json.loads(choice[11]) if choice[11] else None})
            return finished(made, 'output_photo_id'), True
        except Exception as problem:  # noqa: BLE001
            return (int(photo['id']), False) if living.ROUGH in str(problem) else None  # Anything else: the one it has is still good.

    def refly(clip: dict) -> int | None:
        link, video = clip['living'], media(clip['media_id'])
        if not video or not video.get('duration'):
            return None
        try:
            return finished(api.post(f"/photos/{link['original_media_id']}/living", {**{key: value for key, value in link.items() if key != 'original_media_id'}, 'seconds': round(float(video['duration']), 2), 'fps': old['fps']}), 'output_photo_id')
        except Exception:  # noqa: BLE001 - the flight it has is still a flight.
            return None

    def intro(clip: dict) -> int | None:
        name = Path((media(clip['media_id']) or {}).get('absolute_path') or '').name
        pictures = {item['media_id'] for layer in timeline['layers'] if layer['kind'] == 'video' for item in layer['items'] if 'logo' in item['id']}
        for logo in sorted(pictures):
            path = Path((media(logo) or {}).get('absolute_path') or '')
            if path.is_file() and brand_intro_service.intro_path(path, old['width'], old['height'], brand_intro_service.DEFAULT_TAMIL, brand_intro_service.DEFAULT_ENGLISH).name == name:
                return finished(api.post('/brand-intro', {'logo_media_id': logo, 'width': WIDTH, 'height': HEIGHT}), 'media_id')
        return None  # Its own words, or another logo: the wide one is kept whole.

    def effect(media_id: int) -> tuple[str, int] | None:
        path = Path((media(media_id) or {}).get('absolute_path') or '')
        found = EFFECT_FILE.match(path.name) if path.parent.name == 'effects' else None
        if not found or found[1] not in effect_service.BY_ID or effect_service.effect_path(found[1], effect_service.work_size(old['width'], old['height'])).name != path.name:
            return None
        made = api.post(f'/effects/{found[1]}', {'width': WIDTH, 'height': HEIGHT})
        return found[1], int(made['media']['id']) if made.get('media') else finished(made, 'media_id')

    def drawn(media_id: int, film: bool) -> tuple[float, float, float, float] | None:
        item = media(media_id) or {}
        return drawn_part(Path(item['absolute_path']), film) if item.get('absolute_path') and bool(item.get('duration')) == film else None

    saved = signature.store(settings.data_dir)
    cards = {int(each['cards']['picture']) for each in (json.loads(saved.read_text(encoding='utf-8')) if saved.is_file() else {}).values() if (each.get('cards') or {}).get('picture')}

    def credits(turned: dict, was: dict) -> dict:
        if not any(layer['id'].startswith('credits-') for layer in turned['layers']):
            return turned
        return film_credits.place(turned, {}, kind='tall', focus=film_credits.opening_focus(api, turned), **{'from': was})['timeline']
    # A movie title sequence is a picture of a wide opening: it is made again for the tall one, once the rest is in place.
    sequence = next((clip for layer in timeline['layers'] if layer['kind'] == 'video' for clip in layer['items'] if clip.get('title_sequence')), None)
    if sequence:
        timeline = {**timeline, 'layers': [layer for layer in ({**layer, 'items': [item for item in layer['items'] if not item.get('title_sequence')]} if layer['kind'] == 'video' else layer for layer in timeline['layers'])
                                           if layer['items'] or layer['id'] != 'credits-sequence']}
    tall, done = turn(timeline, size_of=size_of, people_in=clear_words.finder(api), remake=remake, intro=intro, effect=effect, drawn=drawn, card=cards.__contains__, credits=credits, refly=refly, say=say)
    # A memory gallery or a storybook was framed for a wide video too: the same photos again, for a tall one.
    for clip in [item for layer in tall['layers'] if layer['kind'] == 'video' for item in layer['items'] if item.get('gallery')]:
        say('Making the photos tall', 94)
        try:
            made = api.post('/memory-gallery', {**clip['gallery'], 'format': tall['format'], 'seconds': round(float(media(clip['media_id'])['duration']), 2)})
            clip.update({'media_id': made['media_id'] if made.get('media_id') else finished(made, 'media_id'), 'transform': {'x': .5, 'y': .5, 'scale': 1, 'opacity': 1, 'rotation': 0}, 'crop': None})
        except Exception:  # noqa: BLE001 - the wide one still shows, cut to the tall frame.
            logger.exception('A memory gallery could not be made tall')
    if sequence:
        link = sequence['title_sequence']
        say('Making the title sequence tall', 95)
        try:
            tall, _ = film_credits.sequence(api, tall, link['title'], link['roles'], link['style'])
        except Exception:  # noqa: BLE001 - the names still open the film, standing still.
            logger.exception('The title sequence could not be made tall')
            still = film_credits.place(tall, {'title': link['title'], 'roles': link['roles'], 'rights': ''}, kind='opening', focus=film_credits.opening_focus(api, tall))
            tall = still['timeline'] or tall
    return tall, done


def create(api, project_id: int, timeline: dict | None = None, say: Callable[[str, int], None] = lambda phase, percent: None) -> dict:
    """The tall version of a project as a new one beside it. The wide one is only read."""
    project = api.get(f'/projects/{project_id}')
    tall, done = make(api, timeline or project['recipe'], say)
    say('Saving the new project', 98)
    first = next(clip for clip in main_layer(tall)['items'] if not clip['id'].startswith('brand-intro'))
    made = api.post('/projects', {'name': tall_name(project['name'], {row['name'] for row in api.get('/projects')}), 'kind': 'edit', 'media_ids': [first['media_id']]})
    api.put(f"/projects/{made['id']}/recipe", {'recipe': tall})
    return {'project_id': made['id'], 'name': made['name'], **done}


def tall_name(name: str, taken: set[str]) -> str:
    base = f'{name[:100].rstrip()} – Tall'
    return next(each for each in (base, *(f'{base} {n}' for n in range(2, 1000))) if each not in taken)
