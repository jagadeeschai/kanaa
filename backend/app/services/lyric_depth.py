"""Cinematic depth: lyric lines take turns, one from far behind the person in the picture, one from in front of the camera.

A line from behind grows out from behind the person and comes to rest beside them, its edge at most just tucked behind;
a line from the front flies in past the camera and rests clear of everyone. No letter ever ends up hidden. This plans
only: which way each line comes and where it rests. timeline/lyric-depth.ts writes it on the video, as ordinary keys and
an ordinary layer of people cut out in front, so preview and export draw it as they draw everything else."""
from __future__ import annotations

import copy
from typing import Callable

import cv2
import numpy as np

from kanaa_mcp import clear_words
from kanaa_mcp.framing import photo_of
from kanaa_mcp.lyrics import length_of

GROWS = 1.07  # A line at rest keeps coming nearer, this much by its end.
MOST_HIDDEN = 0.02  # Of a line's ink, at any moment it rests: the edge of a letter, never a letter.
TUCKED = 0.005  # From here on it is seen to stand behind them.
STEP, STEPS = 0.004, 36  # How far a line is moved towards the person to tuck its edge behind them.
QUICKEST, SLOWEST = 0.35, 0.6  # Seconds it takes to arrive: it has landed as its first word is sung.
OVER = 0.6  # A line may outlast its picture by this much and still come from behind somebody in it.
FLIGHT = 1.65  # A picture that flies on into the next one shows both in its last 2 s; it sets off slowly.
JOINING = 0.65  # A picture may still be arriving for this long as the line begins: the person in front fades in with it.
SMALLEST = 0.12  # Of the frame's height: somebody smaller is no one to come out from behind.
SEEN = (480, 270)  # The longer and shorter side cover is measured at.

Cover = Callable[[dict, float], 'np.ndarray | None']


def arrival(line: dict) -> float:
    """How long the line may take to come: until its first word is sung, when the words' times are known."""
    first = ((line.get('karaoke') or {}).get('words') or [0])[0]
    return round(max(min(QUICKEST, line['length'] / 4), min(SLOWEST, first + 0.05)), 3)


def settle(line: dict, measure, fmt: dict) -> None:
    """The line resting where it now ends up, growing slowly, placed from the frame's middle so it grows about itself."""
    move = line.get('transform') or {}
    at = line['length'] / 2
    x, y, scale = clear_words.value(move, 'x', at, 0.5), clear_words.value(move, 'y', at, 0.5), clear_words.value(move, 'scale', at, 1)
    middle = lambda box, n: ((box[n] + box[n + 2]) / 2 - 0.5) * scale if box else 0
    was = measure(line, fmt)
    line['position'] = 'center'
    now = measure(line, fmt)
    line['transform'] = {'x': x + middle(was, 0) - middle(now, 0), 'y': y + middle(was, 1) - middle(now, 1), 'scale': scale, 'opacity': 1, 'rotation': 0,
                         'keyframes': {'scale': [{'t': 0, 'v': scale}, {'t': line['length'], 'v': scale * GROWS}]}}


def stage(timeline: dict, line: dict) -> dict | None:
    """The one picture somebody could stand in front of this line in, or None."""
    clips = timeline['layers'][0]['items']
    for number, clip in enumerate(clips):
        end = clip['start'] + length_of(clip)
        if not clip['start'] <= line['start'] + 0.05 < end:
            continue
        if any(clip.get(name) for name in ('reverse', 'ramp', 'stabilise', 'cutout', 'freeze3d')) or clip.get('freeze') is not None or clip.get('enabled') is False:
            return None
        after = clips[number + 1] if number + 1 < len(clips) else None
        joined = ((clip.get('transition_in') or {}).get('duration') or 0)
        joining = max(0.0, clip['start'] + joined - line['start'])
        flies = bool((clip.get('living') or {}).get('fly'))
        leaves = FLIGHT if flies else ((after or {}).get('transition_in') or {}).get('duration') or 0
        until = min(end - leaves, line['start'] + line['length'])
        if joining > JOINING or line['start'] + line['length'] > until + (0 if flies else OVER) + 0.01:
            return None
        return {'clip': clip, 'until': round(until, 3), 'joins': round(joining, 3) if joining > 0.05 else None}
    return None


def stands(people: list, clip: dict, at: float, answer: dict, fmt: dict) -> tuple[float, float, float, float] | None:
    """The largest person on the frame, or None when nobody is large enough."""
    boxes = [box for box in (clear_words.on_frame(each, clip, at, (answer['width'], answer['height']), fmt) for each in people) if box]
    best = max(boxes, key=lambda box: (box[2] - box[0]) * (box[3] - box[1]), default=None)
    return best if best and best[3] - best[1] >= SMALLEST else None


def on_the_frame(mask: np.ndarray, clip: dict, at: float, fmt: dict, size: tuple[int, int]) -> np.ndarray:
    """People's cut-out (0 to 1) as it lies on the frame `at` seconds into the clip."""
    tall, wide = mask.shape[:2]
    fit = min(fmt['width'] / wide, fmt['height'] / tall)
    move = clip.get('transform') or {}
    scale = fit * clear_words.value(move, 'scale', at, 1) * size[0] / fmt['width']
    x, y = clear_words.value(move, 'x', at, 0.5) * size[0], clear_words.value(move, 'y', at, 0.5) * size[1]
    return cv2.warpAffine(mask, np.float32([[scale, 0, x - scale * wide / 2], [0, scale, y - scale * tall / 2]]), size, flags=cv2.INTER_AREA)


def hidden(ink: np.ndarray, line: dict, x: float, scale: float, cover: np.ndarray) -> float:
    """How much of the line's ink lies behind the cover."""
    high, wide = ink.shape
    y = line['transform']['y']
    laid = cv2.warpAffine(ink, np.float32([[scale, 0, x * wide - scale * wide / 2], [0, scale, y * high - scale * high / 2]]), (wide, high))
    return float((laid * cover).sum() / max(1e-6, laid.sum()))


def tuck(ink: np.ndarray, line: dict, person: float, covers: list[tuple[np.ndarray, float]]) -> float | None:
    """Where the line rests across the frame so that its edge just meets the person: x. None when too much of it is
    hidden wherever it is tried. A person too far off is not gone after: the line then rests in its own clear place."""
    own, scale = line['transform']['x'], line['transform']['scale']
    towards = 1 if person > own else -1
    at = lambda x: max(hidden(ink, line, x, scale * grown, cover) for cover, grown in covers)
    away = 0
    while at(own - towards * away * STEP) > MOST_HIDDEN:
        away += 1
        if away > STEPS / 2:
            return None
    best = own - towards * away * STEP
    if away:
        return best
    for step in range(STEPS):
        share = at(own + towards * step * STEP)
        if share > MOST_HIDDEN:
            break
        if share > TUCKED:
            return own + towards * step * STEP
    return best


def plan(timeline: dict, ids: list[str], people_in: Callable[[int, float], dict | None], cover_at: Cover, ink_of: Callable[[dict, dict, tuple[int, int]], 'np.ndarray | None'],
         measure=clear_words.ink, heard: Callable[[str, int], None] = lambda phase, percent: None) -> list[dict]:
    """How each line comes and where it rests. people_in: as clear_words.finder. cover_at(clip, source seconds): the
    people in that picture cut out, 0 to 1, or None. ink_of(line, format, size): the line's letters alone, 0 to 1."""
    shown = copy.deepcopy(timeline)
    fmt, wanted = shown['format'], set(ids)
    shown['layers'].sort(key=lambda layer: layer['kind'] != 'video')  # The main track first, wherever a layer of blur or words was put below it.
    lines = sorted((item for layer in shown['layers'] if layer['kind'] == 'text' for item in layer['items'] if item['id'] in wanted), key=lambda item: item['start'])
    for line in lines:
        settle(line, measure, fmt)
    heard('Looking for the people in each picture', 2)
    clear_words.place(shown, people_in, measure=measure, chosen=lambda item: item['id'] in wanted, larger=False, heard=lambda done, total: heard('Looking for the people in each picture', 2 + done * 38 // max(1, total)))
    size = SEEN if fmt['width'] >= fmt['height'] else SEEN[::-1]
    plans, last = [], None
    for number, line in enumerate(lines):
        heard('Cutting them out in front of the words', 40 + number * 58 // len(lines))
        move, arrive = line['transform'], arrival(line)
        scale = clear_words.value(move, 'scale', 0, 1)
        found = {'id': line['id'], 'way': 'front', 'x': round(move['x'], 4), 'y': round(move['y'], 4), 'scale': round(scale, 4), 'arrive': arrive, 'from_x': None, 'until': None, 'joins': None}
        place = stage(shown, line) if last != 'behind' else None
        if place:
            behind = _behind(line, place, arrive, scale, fmt, size, people_in, cover_at, ink_of)
            if behind:
                found.update(way='behind', until=place['until'], joins=place['joins'], **behind)
        plans.append(found)
        last = found['way']
    return plans


def _behind(line: dict, place: dict, arrive: float, scale: float, fmt: dict, size, people_in, cover_at: Cover, ink_of) -> dict | None:
    clip = place['clip']
    first, end = line['start'] + arrive, place['until'] - 0.1
    if end <= first:
        return None
    source = lambda at: round(clip.get('in', 0) + (at - clip['start']) * clip.get('speed', 1), 2)
    half = (first + end) / 2
    answer = people_in(int(clip['media_id']), round(source(half), 1))
    if not (answer or {}).get('people'):
        original = (clip.get('living') or {}).get('original_media_id')
        answer = people_in(photo_of(clip), 0.0) if original else None
    person = stands(answer['people'], clip, half - clip['start'], answer, fmt) if (answer or {}).get('people') else None
    if not person:
        return None
    covers = []
    for at in (first, half, end):
        mask = cover_at(clip, source(at))
        if mask is None:
            return None
        covers.append((on_the_frame(mask, clip, at - clip['start'], fmt, size), 1 + (GROWS - 1) * (at - line['start']) / line['length']))
    if covers[1][0].mean() < 0.004:
        return None  # Somebody was seen, but not cut out: nothing would stand in front.
    ink = ink_of(line, fmt, size)
    if ink is None:
        return None
    middle = (person[0] + person[2]) / 2
    line['transform']['scale'] = scale
    x = tuck(ink, line, middle, covers)
    return None if x is None else {'x': round(x, 4), 'from_x': round(middle, 4)}
