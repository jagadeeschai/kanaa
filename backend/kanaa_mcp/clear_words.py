"""Lyric lines that stand clear of the people in the picture, and are large enough on a tall video.

Each line's letters are measured as they are drawn, the people on screen while it is sung are found (focus_service, on
this Mac), and the line keeps its own place when nobody is there. Otherwise it goes to the clearest place near it: a
face costs far more than a sleeve. Used by the lyric builder once every shot has its final picture, size and length."""
from __future__ import annotations

from itertools import combinations
from typing import Callable

from kanaa_mcp.framing import look_all
from kanaa_mcp.lyrics import length_of

Box = tuple[float, float, float, float]  # Left, top, right, bottom, as shares of the frame.
TALL_SIZE = 1.7  # A phone held upright is narrow: the same share of its width is small in the hand.
LARGEST = 70  # Larger than this, a line of a few words needs more rows than can be read at a glance.
ROW = 0.82  # The widest a row may be: a title wraps by itself a little beyond this.
SIDE = 0.05  # Kept free at the left and right.
# Kept free at the top and bottom. On a tall video, Shorts and Reels lay their own words and buttons over the bottom.
ROOM = {'wide': (0.08, 0.86), 'tall': (0.1, 0.8)}
AIR = 0.018  # Around the letters.
FACE = 5.0  # A face counts this many times a body.
NEAR = 0.12  # What a move across the whole frame costs, so a line stays by its own place when places are as clear.
CLEAR = 0.04  # A line this little covered stays where it is.
STEPS = 13
SMALLEST = 26


def is_tall(fmt: dict) -> bool:
    return fmt['height'] > fmt['width'] * 1.2


def value(transform: dict, name: str, at: float, rest: float) -> float:
    """A move's value `at` seconds into its item, straight between its keys."""
    keys = (transform.get('keyframes') or {}).get(name) or []
    if not keys:
        return transform.get(name, rest)
    if at <= keys[0]['t']:
        return keys[0]['v']
    for a, b in zip(keys, keys[1:]):
        if at <= b['t']:
            return a['v'] + (b['v'] - a['v']) * (at - a['t']) / max(1e-6, b['t'] - a['t'])
    return keys[-1]['v']


def on_frame(box, clip: dict, at: float, picture: tuple[float, float], fmt: dict) -> Box | None:
    """A box of the clip's own picture, where it lies on the frame `at` seconds into the clip. None when off the frame."""
    width, height = picture
    fit = min(fmt['width'] / width, fmt['height'] / height)
    move = clip.get('transform') or {}
    scale = value(move, 'scale', at, 1)
    across, down = width * fit / fmt['width'] * scale, height * fit / fmt['height'] * scale
    x, y = value(move, 'x', at, 0.5), value(move, 'y', at, 0.5)
    x0, y0, x1, y1 = x + (box[0] - 0.5) * across, y + (box[1] - 0.5) * down, x + (box[2] - 0.5) * across, y + (box[3] - 0.5) * down
    found = (max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1))
    return found if found[0] < found[2] and found[1] < found[3] else None


def ink(line: dict, fmt: dict) -> Box | None:
    """The line's own letters on the frame before its transform, measured from what libass draws."""
    from app.services import ass_masks
    from app.services.timeline_schema import Format, Text
    from app.services.timeline_service import title_masks
    letters = title_masks(Text.model_validate({key: part for key, part in line.items() if key not in ('fill', 'knockout', 'karaoke', 'transform', 'enter', 'exit')}), Format.model_validate(fmt))
    box = ass_masks.letters_box(letters) if letters else None
    return box and (box[0] / fmt['width'], box[1] / fmt['height'], (box[2] + 1) / fmt['width'], (box[3] + 1) / fmt['height'])


def rows_of(text: str, count: int) -> str | None:
    """The words on `count` rows as even as they go; None when there are too few words."""
    words = text.split()
    if len(words) < count:
        return None
    ways = [[' '.join(words[a:b]) for a, b in zip((0, *cuts), (*cuts, len(words)))] for cuts in combinations(range(1, len(words)), count - 1)]
    return '\n'.join(min(ways, key=lambda rows: max(map(len, rows))))


def enlarge(line: dict, fmt: dict, measure: Callable[[dict, dict], Box | None] = ink, room: float = ROW) -> None:
    """A line of a tall video at a size to read in the hand: larger, on two or three rows when one would be wider than
    `room`. On a wide video it keeps its size where that fits."""
    move = line['transform']
    if not (move.get('keyframes') or {}).get('scale'):
        # The size itself says how large the letters are: a line drawn larger and then shrunk would wrap by its larger width.
        line['size'] = max(8, round(line['size'] * move.get('scale', 1)))
        move['scale'] = 1
    want, scale = min(LARGEST, round(line['size'] * (TALL_SIZE if is_tall(fmt) else 1))), move.get('scale', 1)
    best = None
    for count in (1, 2, 3):
        text = rows_of(line['text'], count)
        if text is None:
            break
        # Measured small, so the drawing itself never wraps a row, then in proportion.
        box = measure({**line, 'text': text, 'size': 20}, fmt)
        if box is None:
            return
        size = min(want, int(20 * room / ((box[2] - box[0]) * scale)))
        if best is None or size > best[0] * 1.08:
            best = (size, text)
        if size >= want:
            break
    if best:
        line.update(size=max(min(line['size'], SMALLEST), best[0]), text=best[1])


def covered(place: Box, people: list[Box], faces: list[Box], face: float = FACE) -> float:
    """How much of these words lies over people, 0 to 1, and a face's share again `face` times."""
    area = (place[2] - place[0]) * (place[3] - place[1])

    def share(boxes: list[Box]) -> float:
        return min(1.0, sum(max(0.0, min(place[2], b[2]) - max(place[0], b[0])) * max(0.0, min(place[3], b[3]) - max(place[1], b[1])) for b in boxes) / area)
    return share(people) + face * share(faces)


def spot(size: tuple[float, float], own: tuple[float, float], moments: list[tuple[list[Box], list[Box]]], room: tuple[float, float], face: float = FACE) -> tuple[float, float]:
    """The middle of the clearest place for words of this size: their own when it is clear, else the best near it.
    moments: the people and the faces on screen at a few times while the line is sung; the worst of them counts most."""
    wide, tall = size[0] + 2 * AIR, size[1] + 2 * AIR
    left, right = min(0.5, SIDE + wide / 2), max(0.5, 1 - SIDE - wide / 2)
    middle = sum(room) / 2
    top, bottom = min(middle, room[0] + tall / 2), max(middle, room[1] - tall / 2)

    def cost(x: float, y: float) -> float:
        box = (x - wide / 2, y - tall / 2, x + wide / 2, y + tall / 2)
        each = [covered(box, people, faces, face) for people, faces in moments]
        return (max(each) * 0.6 + sum(each) / len(each) * 0.4) if each else 0.0
    own = (min(right, max(left, own[0])), min(bottom, max(top, own[1])))
    if cost(*own) <= CLEAR:
        return own
    places = [own] + [(left + (right - left) * a / (STEPS - 1), top + (bottom - top) * b / (STEPS - 1)) for a in range(STEPS) for b in range(STEPS)]
    return min(places, key=lambda place: cost(*place) + NEAR * ((place[0] - own[0]) ** 2 + (place[1] - own[1]) ** 2) ** 0.5)


def shift(line: dict, by: tuple[float, float]) -> None:
    """Moves where the line rests; a line that glides in still starts where it started."""
    move = line['transform']
    for name, more in zip(('x', 'y'), by):
        move[name] = round(move.get(name, 0.5) + more, 4)
        keys = (move.get('keyframes') or {}).get(name) or []
        for key in keys[1:] if len(keys) > 1 else keys:
            key['v'] = round(key['v'] + more, 4)


def place(timeline: dict, people_in: Callable[[int, float], dict | None], original: Callable[[dict], int | None] = lambda clip: (clip.get('living') or {}).get('original_media_id'),
          measure: Callable[[dict, dict], Box | None] = ink, chosen: Callable[[dict], bool] = lambda item: item['id'].startswith('lyric-line'),
          larger: bool = True, move: Callable[[dict, tuple[float, float]], None] = shift, face: float = FACE, hidden: dict[str, float] | None = None,
          heard: Callable[[int, int], None] = lambda done, total: None) -> int:
    """Enlarges the lyric lines of a tall video, then puts every line clear of the people behind it. people_in(media id,
    source seconds) -> focus_service.find_people's answer, or None. `chosen`: which titles (the lyrics); `larger`: whether they
    grow; `move`: how one is moved; `face`: what a face counts; `hidden`: filled with how much of each lies over people
    even so, 0 to 1 at the worst moment. Returns how many moved."""
    fmt = timeline['format']
    tall = is_tall(fmt)
    lines = [item for layer in timeline['layers'] if layer['kind'] == 'text' for item in layer['items'] if chosen(item)]
    clips = [clip for clip in timeline['layers'][0]['items'] if not clip['id'].startswith('brand-intro')]
    for line in lines:
        line.setdefault('transform', {'x': 0.5, 'y': 0.5, 'scale': 1, 'opacity': 1, 'rotation': 0})
        if tall and larger:
            enlarge(line, fmt, measure)
    looks: dict[str, list[tuple[dict, float]]] = {}
    for line in lines:
        begin, finish = line['start'] + min(0.6, line['length'] / 2), line['start'] + line['length'] - min(0.2, line['length'] / 4)
        times = sorted({round(begin, 1), round((begin + finish) / 2, 1), round(finish, 1)})
        looks[line['id']] = [(clip, at - clip['start']) for at in times for clip in clips if clip['start'] <= at < clip['start'] + length_of(clip)][:6]
    source = lambda clip, at: round(clip.get('in', 0) + at * clip.get('speed', 1), 1)
    asked = {(int(clip['media_id']), source(clip, at)) for found in looks.values() for clip, at in found}
    answers = look_all(asked, people_in, heard)
    # A made video whose people were missed: where they are in its own photo is close enough.
    spare: dict[int, dict | None] = {}
    moved = 0
    for line in lines:
        moments = []
        for clip, at in looks[line['id']]:
            answer = answers[(int(clip['media_id']), source(clip, at))]
            photo = original(clip)
            if photo and not (answer or {}).get('people'):
                if photo not in spare:
                    spare[photo] = people_in(int(photo), 0.0)
                answer = spare[photo]
            if not answer:
                continue
            where = lambda boxes: [box for box in (on_frame(b, clip, at, (answer['width'], answer['height']), fmt) for b in boxes) if box]
            moments.append((where(answer['people']), where(answer['face_boxes'])))
        letters = measure(line, fmt)
        if letters is None:
            continue
        rest = line['transform']
        # Where it comes to rest: a line moved by hand has its place in its keys.
        scale = value(rest, 'scale', line['length'], 1)
        middle = tuple(value(rest, name, line['length'], 0.5) + ((letters[n] + letters[n + 2]) / 2 - 0.5) * scale for n, name in enumerate(('x', 'y')))
        size = ((letters[2] - letters[0]) * scale, (letters[3] - letters[1]) * scale)
        best = spot(size, middle, moments, ROOM['tall' if tall else 'wide'], face)
        if hidden is not None:
            box = (best[0] - size[0] / 2, best[1] - size[1] / 2, best[0] + size[0] / 2, best[1] + size[1] / 2)
            hidden[line['id']] = max((covered(box, people, [], 0) for people, _ in moments), default=0.0)
        by = (best[0] - middle[0], best[1] - middle[1])
        if max(map(abs, by)) > 0.002:
            move(line, by)
            moved += 1
    return moved


def finder(api) -> Callable[[int, float], dict | None]:
    """people_in for place(), asking Kanaa. None when it can't tell: the line then stays where it is."""
    def people_in(media_id: int, at: float) -> dict | None:
        try:
            found = api.get(f'/photos/{media_id}/focus?at={at:.1f}&people=true&point=false')
            return found if isinstance(found.get('people'), list) and found.get('width') and found.get('height') else None
        except Exception:  # Only a nicer place for the words: never a reason to fail the build.
            return None
    return people_in
