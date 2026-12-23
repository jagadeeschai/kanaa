"""Which part of a wide picture a narrower video shows. A tall video keeps little more than a third of a 3:2 picture, and
its middle often cuts through a face: each shot is moved sideways, no more than it must, until the people are inside."""
from __future__ import annotations

from typing import Callable

NARROW = 1.25  # The picture is this many frames wide before it is worth moving.
MARGIN = 0.1  # Of the frame, kept free beside the people.
EACH = 2  # Shots of one person before the next one's turn.


def middle_of(span: tuple[float, float], window: float) -> float:
    """The picture's point to put in the middle of the frame, so `span` is inside: its own middle when that does."""
    if span[1] - span[0] >= window * (1 - 2 * MARGIN):
        return (span[0] + span[1]) / 2
    room = window * (0.5 - MARGIN)
    return min(span[0] + room, max(span[1] - room, 0.5))


def aim(found: dict, window: float, turn: int) -> float | None:
    """Where across the picture a shot looks: at everyone when they fit, or at least at every face; people farther apart
    than that take turns, so nobody is left out of the song and nobody's face is cut by the edge. None with nobody there."""
    people, faces = found.get('people') or [], found.get('face_boxes') or []
    if not people:
        return None
    span = lambda boxes: (min(box[0] for box in boxes), max(box[2] for box in boxes))
    everyone, heads = span(people), span(faces or people)
    if everyone[1] - everyone[0] <= window:
        return middle_of(everyone, window)
    if heads[1] - heads[0] <= window * (1 - MARGIN):
        return (heads[0] + heads[1]) / 2  # Every face, with a shoulder or an arm outside.
    one = sorted(people, key=lambda box: (box[0] - box[2]) * (box[3] - box[1]))[turn // EACH % len(people)]  # The largest first.
    if one[2] - one[0] > window:  # Closer than their shoulders: their face.
        one = next((face for face in faces if one[0] <= (face[0] + face[2]) / 2 <= one[2]), one)
    return middle_of((one[0], one[2]), window)


def frame_people(timeline: dict, sizes: dict[int, tuple[float, float]], people_in: Callable[[int, float], dict | None]) -> int:
    """Moves each picture of the main track sideways so its people are on the frame. Run after fill_frame. A pan
    keeps its travel. Returns how many shots moved."""
    fw, fh = timeline['format']['width'], timeline['format']['height']
    seen: dict[int, dict | None] = {}
    turns: dict[str, int] = {}
    moved = 0
    for clip in timeline['layers'][0]['items']:
        picture = int(clip['media_id'])
        if clip['id'].startswith('brand-intro') or picture not in sizes:
            continue
        w, h = sizes[picture]
        share = w * min(fw / w, fh / h) / fw
        move = clip['transform']
        keys = move.get('keyframes') or {}
        across = share * min([key['v'] for key in keys.get('scale') or []] or [move.get('scale', 1)])  # The picture's width in frames, at its smallest.
        if across < NARROW:
            continue
        if picture not in seen:
            seen[picture] = people_in(picture, 0.0)
        xs = [key['v'] for key in keys.get('x') or []] or [move.get('x', 0.5)]
        rest = (xs[0] + xs[-1]) / 2
        scene = '-'.join(clip['id'].split('-')[:3])  # Shots of one scene are lyric-scene-3, lyric-scene-3-2...
        point = aim(seen[picture] or {}, 1 / across, turns.get(scene, 0))
        turns[scene] = turns.get(scene, 0) + 1
        if point is None:
            continue
        edge = (across - 1) / 2 - 0.0005  # Beyond this the picture's own side would show.
        inside = lambda value: round(0.5 + max(-edge, min(edge, value - 0.5)), 4)
        to = 0.5 - (point - 0.5) * across
        for key in keys.get('x') or []:
            key['v'] = inside(to + key['v'] - rest)
        move['x'] = inside(to + move.get('x', 0.5) - rest)
        moved += 1
    return moved
