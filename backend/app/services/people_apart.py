"""Who is who in a part of a video, so an effect can be for one of them: each person is told apart, followed through the part,
and shown as a small round picture to tap (video_magic_service uses the choice).

Apple Vision tells people apart in one frame at a time, numbers them afresh in each, now and then misses somebody and takes two
small ones for one. So they are followed outwards from the moment that tells them apart best, forwards and backwards: where
each was is carried along by the picture's movement, and says who a cut-out belongs to, how one that holds two is shared
between them, and where somebody missed still is. Somebody who left and came back is known again by their colours.

A choice is kept as a place on the person at a moment (`at` seconds into the source, x and y shares of the picture), never as a
number, so it still means the same person when the part changes or they are looked for again.
"""
from __future__ import annotations

import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import numpy as np

from app.services.job_service import JobCancelled
from app.services.media_probe import MediaFacts

VERSION = 1
LOOKS, MOST_LOOKS = 10, 400  # Times a second people are looked for, and at most in a part.
WIDE = 640  # The longer side of what the finder is given.
HALF = 2  # Everything after the finder is worked out at half of that.
SMALLEST = 0.004  # Of the picture: anybody smaller is part of the scene, as for the effects (video_magic_service.SMALLEST).
SHORTEST = 0.12  # Of the part: anybody seen for less is passing by.
MOST = 8  # Shown to choose from.
ALIKE = 0.72  # How alike the colours of two who are never seen together must be for them to be one (Bhattacharyya, 0..1).
PARTED, SURELY = 3, 0.25  # Looks after two were taken for one in which their clothes say who is who, and by how much.
SAME = 22.0  # Grey levels: where the picture is less like what it was, nobody is taken to be still there.
PORTRAIT = 192
Choice = list[list[float]]  # [[at, x, y], ...]


def folder(source: Path, start: float, end: float) -> Path:
    from app.services.asset_service import content_key, folder_for
    return folder_for(content_key(source)) / f'people-{VERSION}-{round(start * 1000)}-{round(end * 1000)}'


def found(source: Path, start: float, end: float) -> list[dict] | None:
    """Those worth choosing, left to right: {id, at, x, y, share}. None until they were looked for."""
    path = folder(source, start, end) / 'people.json'
    return json.loads(path.read_text())['people'] if path.is_file() else None


def portrait_path(source: Path, start: float, end: float, number: int) -> Path:
    return folder(source, start, end) / f'person-{number}.jpg'


def parse(who: object) -> Choice | None:
    """A choice as it is sent and kept, or None for everyone."""
    if not who:
        return None
    if not isinstance(who, list) or len(who) > MOST:
        raise ValueError('Choose the people again.')
    try:
        out = sorted([round(float(at), 3), round(float(x), 4), round(float(y), 4)] for at, x, y in who)
    except (TypeError, ValueError) as exc:
        raise ValueError('Choose the people again.') from exc
    if any(at < 0 or not 0 <= x <= 1 or not 0 <= y <= 1 for at, x, y in out):
        raise ValueError('Choose the people again.')
    return out


# ---- Following them -----------------------------------------------------------------------------------------------

def _overlap(a: np.ndarray, b: np.ndarray) -> float:
    either = np.count_nonzero(a | b)
    return np.count_nonzero(a & b) / either if either else 0.0


def _nearest(places: np.ndarray) -> np.ndarray:
    """For each pixel, which of these places (many, height, width; bool) is nearest."""
    import cv2
    return np.argmin([cv2.distanceTransform((~place).astype(np.uint8), cv2.DIST_L2, 3) if place.any() else np.full(place.shape, 1e6, np.float32) for place in places], axis=0)


def _whole(place: np.ndarray) -> np.ndarray:
    """A place without its loose crumbs."""
    import cv2
    many, groups, facts, _ = cv2.connectedComponentsWithStats(place.astype(np.uint8))
    if many <= 2:
        return place
    sizes = facts[1:, cv2.CC_STAT_AREA]
    return np.isin(groups, 1 + np.flatnonzero(sizes >= 0.2 * sizes.max()))


class _Follower:
    """Everyone's place from look to look in one direction. `shapes`: number -> their place now."""

    def __init__(self, shapes: dict[int, np.ndarray], fresh: Callable[[], int], hold: int):
        self.shapes, self.fresh, self.hold = shapes, fresh, hold
        self.missed = dict.fromkeys(shapes, 0)
        self.wore: dict[int, np.ndarray] = {}  # What each wears, from when they were seen for themselves.
        self.unsure: dict[int, int] = {}  # Those who were taken for one with somebody, or missed, a moment ago.

    def _by_clothes(self, whose: dict[int, int], cuts: list[np.ndarray], picture: np.ndarray) -> dict[int, tuple[int, np.ndarray]]:
        """Two who part again may have changed sides while they were one: their clothes say who is who."""
        worn = {number: (index, _colours(picture, cuts[index])) for index, number in whose.items()}
        doubtful = [number for number in worn if self.unsure.get(number) and number in self.wore]
        for place, one in enumerate(doubtful):
            for other in doubtful[place + 1:]:
                (a, now_a), (b, now_b) = worn[one], worn[other]
                if _alike(self.wore[one], now_b) + _alike(self.wore[other], now_a) > _alike(self.wore[one], now_a) + _alike(self.wore[other], now_b) + SURELY:
                    whose[a], whose[b] = other, one
                    worn[one], worn[other] = (b, now_b), (a, now_a)
        return worn

    def step(self, moved: Callable[[np.ndarray], tuple[np.ndarray, float]], cuts: list[np.ndarray], picture: np.ndarray) -> dict[int, tuple[np.ndarray, bool]]:
        """Everyone in this look: their place, and whether the finder saw them alone (or it was worked out)."""
        import cv2
        was, like = {}, {}
        for number, shape in self.shapes.items():
            place, like[number] = moved(shape)
            was[number] = _whole(place)
        # Each cut-out goes on with the one it fits best; the finder is right far more often than what was carried along.
        fits = sorted(((_overlap(place, cut), number, index) for number, place in was.items() for index, cut in enumerate(cuts)), reverse=True)
        whose: dict[int, int] = {}
        for fit, number, index in fits:
            if fit >= 0.2 and index not in whose and number not in whose.values():
                whose[index] = number
        before = dict(whose)
        worn = self._by_clothes(whose, cuts, picture)
        for index, number in before.items():
            if whose[index] != number:  # They changed sides: so did where each was.
                was[whose[index]] = cuts[index]
        missed = [number for number in was if number not in whose.values()]
        out: dict[int, tuple[np.ndarray, bool]] = {}
        for index, cut in sorted(enumerate(cuts), key=lambda each: (each[0] not in whose, -np.count_nonzero(each[1]))):
            size, number = np.count_nonzero(cut), whose.get(index)
            mine = was[number] if number else np.zeros(cut.shape, bool)
            # It holds somebody else too, whom the finder did not see for themselves.
            rivals = [each for each in missed if like[each] < SAME and np.count_nonzero(was[each] & cut & ~mine) > max(0.1 * size, 0.4 * np.count_nonzero(was[each]))]
            if number is None and rivals and _overlap(np.logical_or.reduce([was[each] for each in rivals]), cut) < 0.4:
                rivals = []
            if rivals:
                sharing = ([number] if number else []) + rivals
                nearest = _nearest(np.stack([mine if each == number else was[each] & ~mine for each in sharing]))
                for place, each in enumerate(sharing):
                    part = cut & (nearest == place)
                    out[each] = (part | out[each][0] if each in out else part, len(sharing) == 1)
                continue
            if number is None:
                # A part of somebody who was found already (a skirt apart from its blouse), or somebody new.
                beside = cv2.dilate(cut.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
                rest = [each for each, (place, _) in out.items() if each in was and size < 0.6 * np.count_nonzero(place) and np.count_nonzero(was[each] & cut) > 0.6 * size and (place & beside).any()]
                if rest:
                    out[rest[0]] = (out[rest[0]][0] | cut, out[rest[0]][1])
                    continue
                if size < SMALLEST * cut.size / 4:
                    continue
                number = self.fresh()
            out[number] = (cut, True)
        taken = np.logical_or.reduce([place for place, _ in out.values()]) if out else None
        for number, place in was.items():  # Missed by the finder: still where the picture carried them, for a while.
            if number in out:
                self.missed[number] = 0
                continue
            self.missed[number] += 1
            left = _whole(place & ~taken) if taken is not None else place
            if self.missed[number] <= self.hold and like[number] < SAME and np.count_nonzero(left) > 0.25 * SMALLEST * left.size:
                out[number] = (left, False)
        self.shapes = {number: place for number, (place, _) in out.items() if place.any()}
        for number, (place, alone) in out.items():
            self.missed.setdefault(number, 0)
            if not alone:
                self.unsure[number] = PARTED
            elif self.unsure.get(number):
                self.unsure[number] -= 1
            else:
                now = worn[number][1] if number in worn else _colours(picture, place)
                self.wore[number] = now if number not in self.wore else self.wore[number] * 0.8 + now * 0.2
        return out


def _alike(one: np.ndarray, other: np.ndarray) -> float:
    """How alike two sets of shares are, 0..1 (Bhattacharyya)."""
    return float(np.sqrt(one * other).sum())


def _flow(now: np.ndarray, before: np.ndarray) -> Callable[[np.ndarray], tuple[np.ndarray, float]]:
    """Carries a place in the look `before` to where it is `now` (grey pictures), and says how unlike the picture is there (0..255)."""
    import cv2
    height, width = now.shape
    move = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST).calc(now, before, None)
    across, down = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))
    across, down = across + move[..., 0], down + move[..., 1]
    off = cv2.absdiff(cv2.GaussianBlur(cv2.remap(before, across, down, cv2.INTER_LINEAR), (0, 0), 1.0), cv2.GaussianBlur(now, (0, 0), 1.0))

    def carried(place: np.ndarray) -> tuple[np.ndarray, float]:
        there = cv2.remap(place.astype(np.uint8) * 255, across, down, cv2.INTER_LINEAR) > 127
        size, was = np.count_nonzero(there), np.count_nonzero(place)
        return there, float(off[there].mean()) if size and 0.6 < size / was < 1.6 else 255.0
    return carried


def _colours(picture: np.ndarray, place: np.ndarray) -> np.ndarray:
    """What somebody wears, as shares: their upper and lower half apart."""
    import cv2
    down = np.flatnonzero(place.any(axis=1))
    middle = (down[0] + down[-1]) // 2
    parts = []
    for half in (np.s_[:middle + 1], np.s_[middle + 1:]):
        mask = np.zeros(place.shape, np.uint8)
        mask[half] = place[half]
        parts.append(cv2.calcHist([picture], [0, 1, 2], mask, [6, 8, 8], [0, 256] * 3).ravel())
    out = np.concatenate(parts)
    return out / max(1.0, out.sum())


def tell_apart(looks: np.ndarray, cuts: list[list[np.ndarray]], hold: int, short: int = 3) -> tuple[np.ndarray, dict[int, dict[int, float]]]:
    """Who is where in each look: labels (looks, height, width; 0 nobody, else a number from 1), and for each number the looks
    they are in and how much they look like themselves there (0..1; little where they were worked out). `looks`: small colour
    pictures (Lab); `cuts`: each look's cut-outs; `hold` and `short`: looks somebody missed is kept for, and what is in fewer
    looks than `short` and always against the same person is a part of them (raised arms, a bag)."""
    import cv2
    count, height, width = looks.shape[:3]
    labels = np.zeros((count, height, width), np.uint8)
    seen: dict[int, dict[int, float]] = {}
    if not any(cuts):
        return labels, seen
    greys = looks[..., 0]
    given = [0]

    def fresh() -> int:
        given[0] += 1
        return given[0]
    colours: dict[int, dict[int, np.ndarray]] = {}

    def keep(index: int, everyone: dict[int, tuple[np.ndarray, bool]]) -> None:
        for number, (place, alone) in sorted(everyone.items(), key=lambda each: -np.count_nonzero(each[1][0])):
            if number > 255 or not place.any():
                continue
            labels[index][place] = number
            seen.setdefault(number, {})[index] = 0.3
            if alone:
                colours.setdefault(number, {})[index] = _colours(looks[index], place)
    # The moment that tells the most of them apart, the larger the better.
    first = max(range(count), key=lambda index: sum(np.count_nonzero(cut) ** 0.5 for cut in cuts[index]))
    start = {fresh(): cut for cut in cuts[first] if np.count_nonzero(cut) >= SMALLEST * cut.size / 4}
    keep(first, {number: (place, True) for number, place in start.items()})
    for way in (range(first + 1, count), range(first - 1, -1, -1)):
        follower, last = _Follower(dict(start), fresh, hold), first
        for index in way:
            keep(index, follower.step(_flow(greys[index], greys[last]), cuts[index], looks[index]))
            last = index

    def join(one: int, other: int) -> None:
        labels[labels == other] = one
        seen[one] = seen.pop(other) | seen[one]
        colours[one] = colours.pop(other, {}) | colours.get(one, {})
    for number in sorted(seen, key=lambda each: len(seen[each])):
        if len(seen[number]) >= short or len(seen) < 2:
            continue
        beside: dict[int, int] = {}
        for index in seen[number]:
            rim = labels[index][cv2.dilate((labels[index] == number).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0]
            against = np.bincount(rim[(rim > 0) & (rim != number)], minlength=1)
            if against.any():
                beside[int(against.argmax())] = beside.get(int(against.argmax()), 0) + 1
        whose = max(beside, key=beside.get, default=0)
        if beside.get(whose, 0) >= 0.6 * len(seen[number]):
            join(whose, number)

    def wears(number: int) -> np.ndarray:
        usual = np.median(np.stack(list(colours[number].values())), axis=0)
        return usual / max(1e-6, usual.sum())

    # The same person under two numbers: never seen together, and dressed alike.
    usual = {number: wears(number) for number in seen if colours.get(number)}
    while True:
        pairs = [(_alike(usual[a], usual[b]), a, b) for a in usual for b in usual if a < b and len(seen[a].keys() & seen[b].keys()) <= 1]
        score, one, other = max(pairs, default=(0.0, 0, 0))
        if score < ALIKE:
            break
        join(one, other)
        usual.pop(other)
        usual[one] = wears(one)
    for number, mine in usual.items():
        seen[number] |= {index: max(0.3, _alike(mine, there)) for index, there in colours[number].items() if index in seen[number]}
    return labels, seen


# ---- Finding them -------------------------------------------------------------------------------------------------

def _cut_outs(facts: MediaFacts, start: float, end: float, every: int, size: tuple[int, int], tool: list[str], should_cancel: Callable[[], bool], on_progress: Callable[[float], None],
              window: tuple[tuple[int, int], tuple[int, int], np.ndarray] | None = None) -> tuple[np.ndarray, list[list[np.ndarray]]]:
    """Small Lab pictures of every look, and the cut-outs in it, at half of `size`. `window`: (whole, cut, corners) looks only there."""
    import cv2
    from app.services.video_magic_service import _reader
    whole, cut, corners = window or (size, size, None)
    small = (size[0] // HALF, size[1] // HALF)
    read = _reader(facts, start, end, whole, 'rgb24', hardware=whole[0] > WIDE)
    look = subprocess.Popen([*tool, str(cut[0]), str(cut[1]), 'apart'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    pictures, cuts, index = [], [], 0
    total = max(1, round((end - start) * (facts.fps or 30)))
    try:
        while len(chunk := read.stdout.read(whole[0] * whole[1] * 3)) == whole[0] * whole[1] * 3:
            if should_cancel():
                raise JobCancelled()
            if index % every == 0:
                rgb = np.frombuffer(chunk, np.uint8).reshape(whole[1], whole[0], 3)
                left, top = corners[min(len(pictures), len(corners) - 1)] if corners is not None else (0, 0)
                look.stdin.write(rgb[top:top + cut[1], left:left + cut[0]].tobytes())
                look.stdin.flush()
                head = look.stdout.read(1)
                here = []
                for _ in range(head[0] if head else 0):
                    mask = look.stdout.read(cut[0] * cut[1])
                    if len(mask) < cut[0] * cut[1]:
                        raise RuntimeError('Could not find the people in this clip.')
                    full = np.zeros((whole[1], whole[0]), np.uint8)
                    full[top:top + cut[1], left:left + cut[0]] = np.frombuffer(mask, np.uint8).reshape(cut[1], cut[0])
                    place = _whole(cv2.resize(full, small, interpolation=cv2.INTER_AREA) > 110)
                    if place.any():
                        here.append(place)
                if not head:
                    raise RuntimeError('Could not find the people in this clip.')
                pictures.append(cv2.cvtColor(cv2.resize(rgb, small, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2Lab))
                cuts.append(here)
                on_progress(min(1.0, index / total))
            index += 1
    finally:
        for process in (read, look):
            if process.poll() is None:
                process.kill()
            process.wait()
    if not pictures:
        raise ValueError('This part of the video could not be read.')
    return np.stack(pictures), cuts


def _faces(size: tuple[int, int]) -> Callable[[np.ndarray], list]:
    """The face finder, when it is on this Mac already; it is never fetched for this."""
    from app.core.config import settings
    from app.services import face_service
    if not (settings.model_cache_dir / 'face' / face_service.MODEL_NAME).is_file():
        return lambda _: []
    return face_service.yunet(size)


def _portrait(facts: MediaFacts, moments: list[tuple[float, float, np.ndarray]], target: Path) -> int:
    """Their head and shoulders, with whoever is beside them darker, from the best of these moments (seconds, how good, their
    place): one that shows their face, if there is any. Which one it was."""
    import cv2
    from app.services.cutout_service import colour
    from app.services.instance_service import read_frame
    shrink = min(1.0, 1280 / max(facts.width or 1280, facts.height or 720))
    size = tuple(max(2, round((side or 2) * shrink / 2) * 2) for side in (facts.width, facts.height))
    detect, best = _faces(size), None
    with ThreadPoolExecutor(4) as several:
        pictures = list(several.map(lambda moment: read_frame(facts.path, max(0.0, moment[0]), size, gray=False, extra=f'{colour(facts)},'), moments))
    for index, (picture, (_, worth, place)) in enumerate(zip(pictures, moments)):
        on = cv2.resize(place.astype(np.float32), size, interpolation=cv2.INTER_LINEAR)
        face = max((box for box, _ in detect(picture[..., ::-1].copy()) if on[min(size[1] - 1, int(box[1] * size[1])), min(size[0] - 1, int(box[0] * size[0]))] > 0.5), key=lambda box: box[3], default=None)
        sharp = float(np.abs(cv2.Laplacian(cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY), cv2.CV_32F))[on > 0.5].mean()) if (on > 0.5).any() else 0.0
        worth *= (1.8 if face else 1.0) * (sharp + 0.5) ** 0.5
        if best is None or worth > best[0]:
            best = worth, index, picture, on, face
    _, index, picture, on, face = best
    mask = cv2.GaussianBlur(on, (0, 0), size[0] / 320)
    down, across = np.flatnonzero((on > 0.5).any(axis=1)), np.flatnonzero((on > 0.5).any(axis=0))
    top, tall, wide = down[0], down[-1] - down[0] + 1, across[-1] - across[0] + 1
    side = round(min(max(tall * 0.34, min(tall, wide) * 0.72, 24), min(size)))
    head = np.flatnonzero((on[top:top + max(2, side // 2)] > 0.5).any(axis=0))
    middle, up = (head[0] + head[-1]) / 2, top - side * 0.12
    if face:
        side = round(min(max(face[3] * size[1] * 2.3, 24), min(size)))
        middle, up = face[0] * size[0], face[1] * size[1] - side * 0.46
    left, up = int(np.clip(middle - side / 2, 0, size[0] - side)), int(np.clip(up, 0, size[1] - side))
    crop, own = picture[up:up + side, left:left + side].astype(np.float32), mask[up:up + side, left:left + side, None]
    level = np.average(crop.mean(axis=2), weights=own[..., 0] + 1e-3) / 255
    crop = 255 * (crop / 255) ** float(np.clip(np.log(0.42) / np.log(max(level, 0.05)), 0.55, 1.0))  # Somebody against the light is still to be known.
    dull = crop.mean(axis=2, keepdims=True) * 0.45
    out = cv2.resize(np.clip(crop * own + dull * (1 - own), 0, 255).astype(np.uint8), (PORTRAIT, PORTRAIT), interpolation=cv2.INTER_AREA if side > PORTRAIT else cv2.INTER_CUBIC)
    cv2.imwrite(str(target), out[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 88])
    return index


def find(facts: MediaFacts, start: float, end: float, on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False, finder: list[str] | None = None) -> Path:
    """Everyone in the part, made once: people.json (those worth choosing), labels.npz (who is where) and a picture of each."""
    import cv2
    from app.services import instance_service
    from app.services.cutout_service import helper
    from app.services.reverse_service import lock_for
    from app.services.video_magic_service import CLOSE_UP, boxes, window_round
    place = folder(facts.path, start, end)
    with lock_for(str(place)):
        if (place / 'people.json').is_file():
            return place
        fps = facts.fps or 30
        every = max(1, round(fps / min(LOOKS, MOST_LOOKS / (end - start))))
        shrink = WIDE / max(facts.width or WIDE, facts.height or WIDE)
        size = tuple(max(4, round((side or WIDE) * shrink / 4) * 4) for side in (facts.width, facts.height))
        tool = finder or [str(helper(instance_service.SOURCE))]
        rate = fps / every
        # A few quick looks first: small in a wide shot, two are easily taken for one, so they are then looked at from close by.
        _, far = _cut_outs(facts, start, end, every * 4, size, tool, should_cancel, lambda share: on_progress(round(share * 15)))
        window = None
        if any(far):
            large = [[cut for cut in each if np.count_nonzero(cut) >= SMALLEST * cut.size] for each in far]
            round_them = boxes(np.stack([np.logical_or.reduce(each) if each else np.zeros((size[1] // HALF, size[0] // HALF), bool) for each in large]), rate / 4)
            many = max(1, round((end - start) * rate))
            then = np.stack([np.interp(np.arange(many) / 4, np.arange(len(far)), round_them[:, side]) for side in range(4)], axis=1)
            window = window_round(facts, then, size, CLOSE_UP)
        looks, cuts = _cut_outs(facts, start, end, every, size, tool, should_cancel, lambda share: on_progress(15 + round(share * 70)), window)
        labels, seen = tell_apart(looks, cuts, max(2, round(rate * 2.5)), max(2, round(SHORTEST * len(looks))))
        on_progress(94)
        temporary = place.with_name(f'{place.name}.{threading.get_ident()}')
        temporary.mkdir(parents=True, exist_ok=True)
        people, area = [], labels.shape[1] * labels.shape[2]
        for number, there in seen.items():
            shares = {index: np.count_nonzero(labels[index] == number) / area for index in there}
            if max(shares.values()) < SMALLEST or len(there) < max(2, SHORTEST * len(looks)):
                continue
            people.append((sum(shares.values()), number, there, shares))
        people.sort(key=lambda each: -each[0])
        listed = []
        for _, number, there, shares in people[:MOST]:
            def shows(index: int) -> float:
                """How good a moment it is for their picture: large, whole in the frame, seen alone and clear of the others."""
                mask = labels[index] == number
                edge = np.count_nonzero(mask[0]) + 0.5 * (np.count_nonzero(mask[:, 0]) + np.count_nonzero(mask[:, -1]))
                beside = np.count_nonzero((cv2.dilate(mask.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0) & (labels[index] > 0) & ~mask) / max(1, np.count_nonzero(mask))
                return shares[index] ** 0.5 * there[index] ** 3 / (1 + edge / 12) / (1 + 12 * beside)
            good: list[int] = []
            for index in sorted(there, key=shows, reverse=True):
                if len(good) < 4 and all(abs(index - other) >= rate * 0.4 for other in good):
                    good.append(index)
            best = good[_portrait(facts, [(start + (index * every + 0.25) / fps, shows(index), labels[index] == number) for index in good], temporary / f'person-{number}.jpg')]
            mask = (labels[best] == number).astype(np.uint8)
            deep = cv2.distanceTransform(np.pad(mask, 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
            y, x = np.unravel_index(int(np.argmax(deep)), deep.shape)
            at = start + best * every / fps
            listed.append({'id': number, 'at': round(at, 3), 'x': round((x + 0.5) / mask.shape[1], 4), 'y': round((y + 0.5) / mask.shape[0], 4), 'share': round(shares[best], 4)})
        listed.sort(key=lambda each: each['x'])
        np.savez_compressed(temporary / 'labels.npz', labels=labels)
        (temporary / 'people.json').write_text(json.dumps({'every': every, 'fps': fps, 'people': listed}))
        temporary.replace(place)
        on_progress(100)
    return place


# ---- Those who were chosen ----------------------------------------------------------------------------------------

def numbers_of(labels: np.ndarray, who: Choice, start: float, every: int, fps: float) -> set[int]:
    """Whom these places are on; one just beside somebody is still theirs."""
    import cv2
    out = set()
    for at, x, y in who:
        here = labels[int(np.clip(round((at - start) * fps / every), 0, len(labels) - 1))]
        row, column = min(here.shape[0] - 1, int(y * here.shape[0])), min(here.shape[1] - 1, int(x * here.shape[1]))
        if not here[row, column] and here.any():
            away = {number: float(cv2.distanceTransform((here != number).astype(np.uint8), cv2.DIST_L2, 3)[row, column]) for number in np.unique(here) if number}
            nearest = min(away, key=away.get)
            if away[nearest] <= 0.06 * max(here.shape):
                out.add(int(nearest))
        elif here[row, column]:
            out.add(int(here[row, column]))
    return out


def regions(place: Path, who: Choice, start: float) -> tuple[np.ndarray, int]:
    """For every look, the part of the picture that is nearer to those chosen than to anybody else (0..255), and how many
    frames lie between two looks. Nothing when none of them is in this part."""
    import cv2
    known = json.loads((place / 'people.json').read_text())
    with np.load(place / 'labels.npz') as file:
        labels = file['labels']
    chosen = numbers_of(labels, who, start, known['every'], known['fps'])
    out = np.zeros(labels.shape, np.uint8)
    reach = 0.09 * max(labels.shape[1:])
    for index, here in enumerate(labels):
        mine = np.isin(here, list(chosen)) if chosen else np.zeros(here.shape, bool)
        if not mine.any():
            continue
        own = cv2.distanceTransform((~mine).astype(np.uint8), cv2.DIST_L2, 5)
        others = (here > 0) & ~mine
        away = cv2.distanceTransform((~others).astype(np.uint8), cv2.DIST_L2, 5) if others.any() else np.full(here.shape, 1e6, np.float32)
        out[index] = np.clip((np.minimum(away, reach) - own) * 60 + 127.5, 0, 255)
    if len(out) > 2:  # One look that gave a sleeve to somebody else is voted out by those round it.
        out[1:-1] = np.median(np.stack([out[:-2], out[1:-1], out[2:]]), axis=0).astype(np.uint8)
    return out, known['every']
