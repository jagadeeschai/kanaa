"""Which part of a wide picture a narrower video shows. A tall video keeps little more than a third of a 3:2 picture, and
its middle often cuts through a face: each shot is moved sideways, no more than it must, until the people are inside."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable

NARROW = 1.25  # The picture is this many frames wide before it is worth moving.
MARGIN = 0.1  # Of the frame, kept free beside the people.
SAME = 0.3  # Boxes sharing this much of their area are the same person.
EACH = 2  # Shots of one person before the next one's turn.


def middle_of(span: tuple[float, float], window: float, centred: bool = False) -> float:
    """The picture's point to put in the middle of the frame, so `span` is inside: its own middle when that does."""
    if centred or span[1] - span[0] >= window * (1 - 2 * MARGIN):
        return (span[0] + span[1]) / 2
    room = window * (0.5 - MARGIN)
    return min(span[0] + room, max(span[1] - room, 0.5))


def span(boxes: list) -> tuple[float, float]:
    return min(box[0] for box in boxes), max(box[2] for box in boxes)


def aim(found: dict, window: float, turn: int) -> tuple[list, bool] | None:
    """The boxes a shot keeps in the frame, and whether in its middle: everyone when they fit, or at least every face; people farther apart
    than that take turns, so nobody is left out of the song and nobody's face is cut by the edge. None with nobody there."""
    people, faces = found.get('people') or [], found.get('face_boxes') or []
    if not people:
        return None
    everyone, heads = span(people), span(faces or people)
    if everyone[1] - everyone[0] <= window:
        return people, False
    if heads[1] - heads[0] <= window * (1 - MARGIN):
        return faces or people, True  # Every face, with a shoulder or an arm outside.
    one = sorted(people, key=lambda box: (box[0] - box[2]) * (box[3] - box[1]))[turn // EACH % len(people)]  # The largest first.
    if one[2] - one[0] > window:  # Closer than their shoulders: their face.
        one = next((face for face in faces if one[0] <= (face[0] + face[2]) / 2 <= one[2]), one)
    return [one], False


def follow(box: list, found: dict) -> list:
    """The same person or face a moment later in a moving shot; where they were when the finder misses them."""
    def shared(other) -> float:
        area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
        both = max(0.0, min(box[2], other[2]) - max(box[0], other[0])) * max(0.0, min(box[3], other[3]) - max(box[1], other[1]))
        return both / max(1e-9, area(box) + area(other) - both)
    nearest = max((found.get('people') or []) + (found.get('face_boxes') or []), key=shared, default=box)
    return nearest if shared(nearest) >= SAME else box


def look_all(asked: set[tuple[int, float]], people_in: Callable[[int, float], dict | None], heard: Callable[[int, int], None] = lambda done, total: None) -> dict[tuple[int, float], dict | None]:
    """Every (media, seconds) looked at, a few at a time. `heard`: told how many are done."""
    asks, answers = sorted(asked), {}
    with ThreadPoolExecutor(3) as pool:
        try:
            for number, (ask, answer) in enumerate(zip(asks, pool.map(lambda ask: people_in(*ask), asks)), 1):
                answers[ask] = answer
                heard(number, len(asks))
        except BaseException:  # Stopped: the looks still waiting are not taken.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
    return answers


def moments(clip: dict) -> list[float]:
    """When a moving shot is looked at, source seconds: as it starts, half-way and as it ends."""
    return [round(clip['in'] + (clip['out'] - clip['in']) * part, 1) for part in (0.02, 0.5, 0.98)]


def photo_of(clip: dict) -> int:
    return int((clip.get('living') or {}).get('original_media_id') or clip['media_id'])


def frame_people(timeline: dict, sizes: dict[int, tuple[float, float]], people_in: Callable[[int, float], dict | None], heard: Callable[[int, int], None] = lambda done, total: None) -> int:
    """Moves each picture of the main track sideways so its people are on the frame. Run after fill_frame. A pan
    keeps its travel. Run again once the shots are living videos: their camera carries people sideways, so whoever the
    photo says to frame is followed through the shot. Returns how many shots moved."""
    fw, fh = timeline['format']['width'], timeline['format']['height']
    shots = [clip for clip in timeline['layers'][0]['items'] if not clip['id'].startswith('brand-intro') and int(clip['media_id']) in sizes]
    seen = look_all({(photo_of(clip), 0.0) for clip in shots} | {(int(clip['media_id']), at) for clip in shots if clip.get('living') for at in moments(clip)}, people_in, heard)
    turns: dict[str, int] = {}
    moved = 0
    for clip in shots:
        picture = int(clip['media_id'])
        w, h = sizes[picture]
        share = w * min(fw / w, fh / h) / fw
        move = clip['transform']
        keys = move.get('keyframes') or {}
        across = share * min([key['v'] for key in keys.get('scale') or []] or [move.get('scale', 1)])  # The picture's width in frames, at its smallest.
        if across < NARROW:
            continue
        xs = [key['v'] for key in keys.get('x') or []] or [move.get('x', 0.5)]
        rest = (xs[0] + xs[-1]) / 2
        scene = '-'.join(clip['id'].split('-')[:3])  # Shots of one scene are lyric-scene-3, lyric-scene-3-2...
        # Who to frame comes from the photo: in a moving shot the finder can miss someone for a moment.
        aimed = aim(seen[photo_of(clip), 0.0] or {}, 1 / across, turns.get(scene, 0))
        turns[scene] = turns.get(scene, 0) + 1
        if aimed is None:
            continue
        kept, centred = aimed
        if clip.get('living'):
            kept = [follow(box, seen[picture, at] or {}) for box in kept for at in moments(clip)]
        point = middle_of(span(kept), 1 / across, centred)
        edge = (across - 1) / 2 - 0.0005  # Beyond this the picture's own side would show.
        inside = lambda value: round(0.5 + max(-edge, min(edge, value - 0.5)), 4)
        to = 0.5 - (point - 0.5) * across
        for key in keys.get('x') or []:
            key['v'] = inside(to + key['v'] - rest)
        move['x'] = inside(to + move.get('x', 0.5) - rest)
        moved += 1
    return moved
