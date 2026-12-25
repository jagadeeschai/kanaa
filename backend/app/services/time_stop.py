"""Freeze time: somebody in a video goes on moving while everything else in it stands still, and then time runs on.

Every frame is made of two moments: them as they are now, and the world as it was when it came to a stand, without them (the
empty scene fills the place where they then stood) and as the camera sees it now. The world slows down until it stands. At the
end a ripple runs out from them, and inside it time runs again. What falls (weather) falls in the world's time: rain hangs in the air.
The times are planned here, without a GPU; living_render.swift draws it (its Still).
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Callable, Iterator, NamedTuple

import numpy as np

if TYPE_CHECKING:
    from app.services.media_probe import MediaFacts

STOPPING = 0.7  # Seconds in which the world comes to a stand; the moment chosen is in their middle.
HOLDS = (0.5, 20.0)  # How long it may stand.
LEAST = 1.5  # A part shorter than this has no time for it.
TO_END = 0.15  # With less than this left after time runs again everywhere, it stands until the end instead.
WAVE = 1.1  # Seconds the ripple takes to cross the picture as time stops;
BACK = 0.8  # and as it runs again.
QUIET = 0.45  # How loud the video's own sound is while the world stands, dulled.
ROOM = 1.0  # At least this long before the end it stops.
VERSION = 1  # Of how it looks.
TALL = 0.3  # Somebody lower than this in the picture is so far off that they are part of the place.
NUMBERS = 20  # living_render's Still.


def smooth(x, a: float = 0.0, b: float = 1.0):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


class Times(NamedTuple):
    moment: np.ndarray  # Which of the video's frames the world is, at every frame.
    calm: np.ndarray  # How still it stands, 0..1.
    clock: np.ndarray  # What falls has fallen this long (in frames).
    first: int  # The frame where the world begins to stop,
    runs: int  # and the one where the ripple starts that sets it going again; as many as there are when it stands to the end.


def world(count: int, fps: float, at: int, stands: int, seconds: float) -> Times:
    """`at`: the frame it stops about, `stands`: the frame it then stands at (one of `near`), `seconds`: for how long."""
    frame = np.arange(count, dtype=float)
    half = min(round(STOPPING * fps / 2), at)  # Right at the start it stands already.
    first, runs = at - half, at + half + round(seconds * fps)
    u = np.clip((frame - first) / max(2 * half, 1e-6), 0, 1)
    # It goes on as fast as it went and slows until it is there.
    slows = first + 2 * half * (u ** 3 - 2 * u ** 2 + u) + (stands - first) * (3 * u ** 2 - 2 * u ** 3)
    time, calm = np.where(frame < first, frame, slows), np.where(frame < first, 0.0, smooth(u))
    back = round(BACK * fps)
    if runs + back > count - 1 - TO_END * fps:
        runs = back = count
    since = np.maximum(0.0, frame - runs)
    ease = 0.4 * fps  # It starts to fall again as softly as it stopped.
    clock = time + np.where(since < ease, since ** 2 / (2 * ease), since - ease / 2)
    moment = np.where(frame < runs + back, np.minimum(np.round(time), frame), frame).astype(int)
    return Times(moment, np.where(frame < runs, calm, 1 - smooth(since / fps, 0.0, BACK)), clock, first, min(runs, count))


def near(count: int, fps: float, at: int) -> np.ndarray:
    """The frames the world may stand at when it stops about `at`: another third of the way and it would have to run back, or on."""
    half = min(round(STOPPING * fps / 2), at)
    return np.arange(at - half + int(np.ceil(2 * half / 3)), min(count - 1, at - half + 4 * half // 3) + 1)


def best(sharp: np.ndarray, crowded: np.ndarray, may: np.ndarray, at: int) -> int:
    """Which of these frames to stand at, for it is looked at for long: a clear one (`sharp`), with nobody close behind or before
    them (`crowded`, 0..1)."""
    score = sharp[may] / max(1e-6, float(sharp[may].max())) - 1.5 * crowded[may] - 0.15 * np.abs(may - at) / max(1, len(may) // 2)
    return int(may[np.argmax(score)])


def frame_of(known: dict, at: float) -> int:
    """The frame the world is to stop about, `at` seconds into the part."""
    return min(max(0, known['frames'] - 1 - round(ROOM * known['fps'])), max(0, round(at * known['fps'])))


# ---- What is needed of the video ----------------------------------------------------------------------------------

def clearest(facts: MediaFacts, start: float, end: float, kept: dict, known: dict, at: int) -> int:
    """The frame the world is to stand at when it stops about the frame `at` (`best`)."""
    import cv2
    from app.services import video_magic_service as magic
    count, fps = known['frames'], known['fps']
    may = near(count, fps, at)
    first, last = int(may[0]), int(may[-1])
    sharp, crowded = np.zeros(count), np.zeros(count)
    width, height = known['mask']
    read = magic._reader(facts, start + first / fps, start + (last + 1) / fps, (width, height), 'gray')
    try:
        for index in range(first, last + 1):
            chunk = read.stdout.read(width * height)
            if len(chunk) < width * height:
                break
            sharp[index] = cv2.Laplacian(np.frombuffer(chunk, np.uint8).reshape(height, width), cv2.CV_32F).std()
            everyone, them = magic.cutouts(kept, index)
            about = (cv2.dilate(them, np.ones((25, 25), np.uint8)) > 100) & (them < 60)
            crowded[index] = float((everyone[about] > 100).mean()) if about.any() else 0.0
    finally:
        read.kill()
        read.wait()
    return best(sharp, crowded, may, at) if sharp.any() else at


def places(rows: int, columns: int) -> tuple[np.ndarray, np.ndarray]:
    """The middle of every cell of a sheet, in cells."""
    return tuple(each.astype(np.float32) for each in np.meshgrid(np.arange(columns), np.arange(rows)))


def moved_by(sheet: np.ndarray, by: np.ndarray) -> np.ndarray:
    """What `sheet` says at each place moved `by` (both in cells)."""
    import cv2
    across, down = places(*sheet.shape[:2])
    return cv2.remap(sheet, across + by[..., 0], down + by[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def undone(sheet: np.ndarray, target: np.ndarray) -> np.ndarray:
    """The way back: for places that `target` moves to, how far from here the place is that `sheet` moves to the same (in cells)."""
    out = target - moved_by(sheet, target)
    for _ in range(4):
        out = target - moved_by(sheet, out)
    return out


def matched(now: np.ndarray, other: np.ndarray, free: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """How far from each pixel of `now` its like is in `other` (both grey), and where that is sure: found there and back again."""
    import cv2
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    there, back = flow.calc(now, other, None), flow.calc(other, now, None)
    across, down = np.meshgrid(np.arange(now.shape[1], dtype=np.float32), np.arange(now.shape[0], dtype=np.float32))
    returned = cv2.remap(back, across + there[..., 0], down + there[..., 1], cv2.INTER_LINEAR, borderValue=(99, 99))
    detail = cv2.GaussianBlur(np.abs(cv2.Laplacian(now, cv2.CV_32F)), (0, 0), 2.0) > 1.5  # An even wall says nothing.
    return there, (free > 0.5) & detail & (np.abs(there + returned).max(axis=2) < 0.8)


def terms(x: np.ndarray, y: np.ndarray, near: np.ndarray) -> np.ndarray:
    """What a camera's movement does to a place in its picture (x, y from the middle, in shares of the width; `near`: one over how
    far it is), one row across and one down for every place. Turned, it all goes alike; walking, the nearer the more, away from
    where it is headed. Nothing else: what is nearer than all that was matched must still go the right way."""
    none, one = np.zeros_like(x), np.ones_like(x)
    return np.stack([np.stack([one, x, y, none, none, none, near, none, near * x, x * x, x * y], -1),
                     np.stack([none, none, none, one, x, y, none, near, near * y, x * y, y * y], -1)], 0)


STIFF = np.array([0, 0, 0, 0, 0, 0, 0.02, 0.02, 0.02, 0.05, 0.05])  # So much are the finer movements held back when little says they are there.


def camera_move(x: np.ndarray, y: np.ndarray, near: np.ndarray, moved: np.ndarray, width: float) -> np.ndarray | None:
    """The one movement of a camera that explains how far these places `moved` (n × 2; shares of the width), whatever a few
    say; None when they are too few. One movement, or people who sit still would be pulled out of shape."""
    if len(x) < 40:
        return None
    rows = terms(x, y, near)
    a, b = rows.reshape(-1, rows.shape[-1]).astype(np.float64), np.concatenate([moved[:, 0], moved[:, 1]]).astype(np.float64)
    # As much say for the few far away as for the many on the ground, and for one side as for the other.
    where = np.clip((near * 6).astype(int), 0, 5) * 3 + np.clip(((x + 0.5) * 3).astype(int), 0, 2)
    many = np.bincount(where, minlength=18)
    say = 1 / np.maximum(many[where], 0.02 * len(x))
    say /= say.mean()
    weight, found = say, None
    for _ in range(8):
        w = np.concatenate([weight, weight])[:, None]
        found = np.linalg.solve((a * w).T @ a + np.diag(STIFF) * weight.sum() * 1e-3 + np.eye(a.shape[1]) * 1e-9, (a * w).T @ b)
        off = np.hypot(*(a @ found - b).reshape(2, -1)) * width
        weight = say / (1 + (off / max(0.7, 2.0 * float(np.median(off)))) ** 2)
    return found


def figures(alone: np.ndarray) -> tuple[np.ndarray, list[int], list[int]]:
    """A cut-out's parts: (every pixel's part, those near enough to pass by on their own, those far off)."""
    import cv2
    many, parts, facts, _ = cv2.connectedComponentsWithStats((alone > 100).astype(np.uint8))
    tall = [facts[each, cv2.CC_STAT_HEIGHT] >= TALL * alone.shape[0] or facts[each, cv2.CC_STAT_AREA] >= 0.04 * alone.size for each in range(1, many)]
    return parts, [each for each in range(1, many) if tall[each - 1]], [each for each in range(1, many) if not tall[each - 1] and facts[each, cv2.CC_STAT_AREA] >= 12]


def standing_near(kept: dict, stands: int) -> tuple[np.ndarray, np.ndarray]:
    """How near everything is in the frame the world stands at: the place without anybody in it, and whoever else stands there,
    each of them as one, to the edges of the picture (whoever is closest to a spot says how near it is)."""
    import cv2
    from app.services import video_magic_service as magic
    near = kept['near'][min(stands, len(kept['near']) - 1)].astype(np.float32) / 255
    size = near.shape[::-1]
    everyone, them = magic.with_held(kept, stands)
    clear = cv2.resize(cv2.dilate(everyone, np.ones((21, 21), np.uint8)), size, interpolation=cv2.INTER_AREA) < 20
    # Behind somebody it is as near as beside them: the ground goes on under them, and so does a wall.
    place = np.where(clear, near, magic.spread_in(near[..., None], clear.astype(np.float32))[..., 0]).astype(np.float32)
    across = np.arange(size[0])
    for row in np.flatnonzero(~clear.all(axis=1)):
        if clear[row].sum() > 0.08 * size[0]:
            place[row, ~clear[row]] = np.interp(across[~clear[row]], across[clear[row]], near[row, clear[row]])
    place = np.where(clear, place, cv2.GaussianBlur(place, (0, 0), 3.0))
    # The edge between near and far lies outside what is near, so the outline of what stands there stays whole.
    place = cv2.GaussianBlur(cv2.dilate(place, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))), (0, 0), 1.6)
    parts, tall, low = figures(cv2.resize(np.where(them > 60, 0, everyone).astype(np.uint8), size, interpolation=cv2.INTER_AREA))
    for each in low:  # Part of the place, but as one: or the camera's passing would lean them.
        here = parts == each
        place[cv2.dilate(here.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = np.median(near[here])
    place = cv2.GaussianBlur(place, (0, 0), 0.8)
    if not tall:
        return place, place
    others = np.isin(parts, tall)
    whose = cv2.distanceTransformWithLabels((~others).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_CCOMP)[1]
    people = np.zeros_like(near)
    for each in np.unique(whose[others]):
        people[whose == each] = np.median(near[others & (whose == each)])
    return place, people


def followed(facts: MediaFacts, start: float, end: float, kept: dict, known: dict, stands: int, span: tuple[int, int], should_cancel: Callable[[], bool]) -> tuple[dict[int, np.ndarray], dict[int, np.ndarray]]:
    """For every frame of the span, how far each place in it is from where it was in the frame the world stands at: a small sheet
    (in cells), of the place and then of whoever else stands there; and each frame small, in its colours. What is near passes
    by as the camera walks on and what is far stays: one flat picture of the world would make the sun grow."""
    import cv2
    from app.services import video_magic_service as magic
    from app.services.job_service import JobCancelled
    width, height = known['mask']
    little = (magic.WORK, max(2, round(height * magic.WORK / width / 2) * 2)) if width >= height else (max(2, round(width * magic.WORK / height / 2) * 2), magic.WORK)
    first, last = span
    rows, columns = max(2, round(magic.GRID * little[1] / little[0])), magic.GRID
    greys, frees, colours = {}, {}, {}
    read = magic._reader(facts, start, end, little, 'rgb24', hardware=True)
    try:
        for index in range(last + 1):
            chunk = read.stdout.read(little[0] * little[1] * 3)
            if len(chunk) < little[0] * little[1] * 3:
                break
            if index < first:
                continue
            picture = np.frombuffer(chunk, np.uint8).reshape(little[1], little[0], 3)
            greys[index], colours[index] = cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY), cv2.resize(picture, (columns, rows), interpolation=cv2.INTER_AREA)
            frees[index] = (cv2.resize(cv2.dilate(magic.with_held(kept, index)[0], np.ones((11, 11), np.uint8)), little, interpolation=cv2.INTER_LINEAR) < 60).astype(np.float32)
    finally:
        read.kill()
        read.wait()
    depth, people = (cv2.resize(each, (columns, rows), interpolation=cv2.INTER_AREA) for each in standing_near(kept, stands))
    pixel = np.meshgrid(np.arange(little[0], dtype=np.float32), np.arange(little[1], dtype=np.float32))
    middles = [(pixel[0] + 0.5) / little[0] - 0.5, (pixel[1] + 0.5 - little[1] / 2) / little[0]]
    cells = places(rows, columns)
    cell_x, cell_y = (cells[0] + 0.5) / columns - 0.5, ((cells[1] + 0.5) / rows - 0.5) * little[1] / little[0]
    some = np.zeros(pixel[0].shape, bool)
    some[2::5, 2::5] = True

    def one_way(order: list[int]) -> dict[int, np.ndarray]:
        out, before = {}, stands
        whole = np.zeros((*pixel[0].shape, 2), np.float32)  # Of the frame before, in pixels.

        def laid(index: int, moved: np.ndarray, sure: np.ndarray, least: float) -> np.ndarray | None:
            """The camera's movement between this frame and the standing one, laid out again for every cell."""
            use = some & sure
            if use.sum() < least * some.sum():
                return None
            near = cv2.remap(depth, (pixel[0] + moved[..., 0] + 0.5) * columns / little[0] - 0.5, (pixel[1] + moved[..., 1] + 0.5) * rows / little[1] - 0.5, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            move = camera_move(middles[0][use], middles[1][use], near[use], moved[use] / little[0], little[0])
            if move is None:
                return None
            both = []
            for how_near, here in ((depth, sheet[..., :2]), (people, sheet[..., 2:])):
                for _ in range(6):  # How near a place is, is only known where it was: found nearer each time.
                    near = cv2.remap(how_near, cells[0] + here[..., 0] * columns, cells[1] + here[..., 1] * columns, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                    here = 0.3 * here + 0.7 * (terms(cell_x, cell_y, near) @ move).transpose(1, 2, 0).astype(np.float32)
                both.append(here)
            return np.concatenate(both, axis=-1)
        sheet = np.zeros((rows, columns, 4), np.float32)
        for index in order:
            if should_cancel():
                raise JobCancelled()
            by, sure = matched(greys[index], greys[before], frees[index])
            sure &= cv2.remap(frees[before], pixel[0] + by[..., 0], pixel[1] + by[..., 1], cv2.INTER_LINEAR) > 0.9
            by = by + cv2.remap(whole, pixel[0] + by[..., 0], pixel[1] + by[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            found = laid(index, by, sure, 0.02)
            sheet = sheet if found is None else found
            # And straight from the standing frame, so the small errors do not add up.
            whole = cv2.resize(sheet[..., :2], little, interpolation=cv2.INTER_LINEAR) * little[0]
            x, y = pixel[0] + whole[..., 0], pixel[1] + whole[..., 1]
            by, sure = matched(greys[index], cv2.remap(greys[stands], x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), frees[index] * cv2.remap(frees[stands], x, y, cv2.INTER_LINEAR, borderValue=0))
            sure &= np.abs(by).max(axis=2) < 0.04 * little[0]
            found = laid(index, by + cv2.remap(whole, pixel[0] + by[..., 0], pixel[1] + by[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), sure, 0.05)
            if found is not None:
                sheet = found
                whole = cv2.resize(sheet[..., :2], little, interpolation=cv2.INTER_LINEAR) * little[0]
            out[index], before = sheet * columns, index
        return out
    with ThreadPoolExecutor(2) as both:
        after, earlier = both.submit(one_way, [k for k in range(stands + 1, last + 1) if k in greys]), both.submit(one_way, [k for k in range(stands - 1, first - 1, -1) if k in greys])
        found = {stands: np.zeros((rows, columns, 4), np.float32), **after.result(), **earlier.result()}
    # Eased against the camera's own movement, so it does not tremble.
    order = sorted(found)
    spots = np.stack([cell_x + 0.5, cell_y + 0.5 * little[1] / little[0], np.ones_like(cell_x)])
    flat = []
    for index in order:
        way = kept['camera'][stands] @ np.linalg.inv(kept['camera'][min(index, len(kept['camera']) - 1)])
        at = np.tensordot(way, spots, 1)
        flat.append(np.stack([at[0] / at[2] - spots[0], at[1] / at[2] - spots[1]] * 2, axis=-1) * columns)
    own = np.stack([found[index] - each for index, each in zip(order, flat)]).astype(np.float32)
    if len(own) > 4:
        own = cv2.GaussianBlur(own.reshape(len(own), -1), (1, 7), 0, borderType=cv2.BORDER_REPLICATE).reshape(own.shape)
    own -= own[order.index(stands)]  # The standing frame is itself.
    return {index: (each + one).astype(np.float32) for index, each, one in zip(order, flat, own)}, colours


class Stops:
    """Time standing still over a part: which moment the world is at every frame, and what living_render needs of both."""

    def __init__(self, known: dict, at: int, stands: int, seconds: float) -> None:
        count = known['frames']
        self.moment, self.calm, self.clock, self.first, self.runs = world(count, known['fps'], at, stands, seconds)
        self.stands, self.known = stands, known
        self.on = self.moment != np.arange(count)
        self.groups: dict[int, tuple] = {}
        self.hidden: dict[int, np.ndarray] = {}
        self.lock = threading.RLock()

    def hushed(self) -> str | None:
        """ffmpeg's filters for the sound: dull and far off while the world stands, as under water. None when it never does."""
        if not self.on.any():
            return None
        fps, half = self.known['fps'], np.flatnonzero(self.calm >= 1)
        eased = lambda since, lasts: f'(pow(clip((t-{since:.3f})/{lasts:.3f},0,1),2)*(3-2*clip((t-{since:.3f})/{lasts:.3f},0,1)))'  # noqa: E731
        stops = eased(self.first / fps, max(0.02, ((half[0] if len(half) else len(self.calm)) - self.first) / fps))
        calm = stops if self.runs >= len(self.calm) else f'{stops}*(1-{eased(self.runs / fps, BACK)})'
        return (f"asetnsamples=256,asplit[one][other];[one]volume='1-{calm}':eval=frame[near];"
                f"[other]lowpass=f=420,lowpass=f=420,volume='{QUIET}*{calm}':eval=frame[far];[near][far]amix=inputs=2:normalize=0")

    @property
    def looked_at(self) -> np.ndarray:
        """The frames somebody is cut out of: these, and the moments the world is seen at."""
        other = np.flatnonzero(self.on)
        return np.union1d(other, self.moment[other])

    @property
    def span(self) -> tuple[int, int]:
        """The frames whose scene without them is needed: those with another moment's world, and those moments."""
        other = np.flatnonzero(self.on)
        return (int(min(self.stands, self.moment[other].min())), int(other[-1])) if len(other) else (self.stands, self.stands)

    def seen(self, kept: dict, plate: tuple[int, np.ndarray], sheets: list[np.ndarray], size: tuple[int, int], found: tuple[dict[int, np.ndarray], dict[int, np.ndarray]]) -> None:
        self.kept, self.plate, self.sheets, self.size, (self.ways, self.colours) = kept, plate, sheets, size, found

    def table(self) -> bytes:
        """living_render's Still for every frame."""
        width, height = self.size
        fps, across = self.known['fps'], float(np.hypot(width, height))
        first, ways = self.plate
        out, shares = np.zeros((len(self.moment), NUMBERS), np.float32), np.diag([1 / width, 1 / width, 1.0])
        for index in np.flatnonzero(self.on):
            row, then = out[index], int(self.moment[index])
            box = self.kept['boxes'][index] * np.array([width, height, width, height])
            running = index >= self.runs
            since = (index - (self.runs if running else self.first)) / fps / (BACK if running else WAVE)
            strong = np.clip(since * 6, 0, 1) * (1 - smooth(since, 0.7, 1.0) if running else 1 - smooth(since, 0.35, 1.0))
            row[:8] = 1.0, self.calm[index], (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, smooth(since, 0.0, 1.35) * across * 1.25, strong, float(running), then
            row[8:11], row[12:15], row[16:19] = ways[min(max(0, then - first), len(ways) - 1)] @ shares
        return out.tobytes()

    def once(self, kept: dict, key: int, make: Callable[[], object]):
        """The last few are kept: the world stands for long."""
        with self.lock:
            if key not in kept:
                kept[key] = make()
                for old in list(kept)[:-6]:
                    del kept[old]
            return kept[key]

    def painted(self, then: int) -> tuple[np.ndarray, np.ndarray]:
        """Where they and whoever else is there are painted out of the world's moment, and round the others: the place beside them."""
        from app.services import video_magic_service as magic

        def look() -> tuple[np.ndarray, np.ndarray]:
            (everyone, them), (alone, whole, _, _) = magic.with_held(self.kept, then), self.others(then)
            theirs = magic.hiding(them, everyone)
            if not alone.any():
                return theirs, alone
            beside = magic.hiding(whole, np.zeros_like(whole))
            return np.maximum(theirs, beside), np.minimum(beside, 255 - theirs)
        return self.once(self.hidden, then, look)

    def others(self, then: int) -> tuple:
        """Whoever else is near in the world's moment: (cut out closely, as they were found, its parts, how near each of those is)."""
        import cv2
        from app.services import video_magic_service as magic

        def look() -> tuple:
            everyone, them = magic.with_held(self.kept, then)
            whole = np.where(cv2.dilate(them, np.ones((5, 5), np.uint8)) > 100, 0, everyone).astype(np.uint8)
            parts, tall, _ = figures(whole)
            whole = np.where(cv2.dilate(np.isin(parts, tall).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0, whole, 0).astype(np.uint8)
            close = whole
            if then in self.kept.get('outlines', {}) and tall:
                # Trimmed at the edge only: seen through, somebody slim would be a ghost.
                inner = cv2.distanceTransform(cv2.copyMakeBorder((whole > 100).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_REPLICATE), cv2.DIST_L2, 5)[1:-1, 1:-1]
                core = np.zeros(whole.shape, np.float32)
                for each in tall:
                    here = parts == each
                    core[here] = smooth(inner[here], 0.12 * inner[here].max(), 0.3 * inner[here].max())
                close = np.minimum(whole, np.maximum(self.kept['outlines'][then][1], 255 * core)).astype(np.uint8)
            near = cv2.resize(self.kept['near'][min(then, len(self.kept['near']) - 1)], whole.shape[::-1], interpolation=cv2.INTER_LINEAR)
            return close, whole, parts, [(each, float(np.median(near[parts == each])) / 255) for each in tall]
        return self.once(self.groups, then, look)

    def sheet(self, index: int, then: int) -> np.ndarray:
        """How far each place in a frame is from where it is in the world's moment (shares of the width); then whoever else is there."""
        ways = self.ways
        now, was = (ways[each if each in ways else min(ways, key=lambda k: abs(k - each))] for each in (index, then))
        return (now if then == self.stands else np.concatenate([undone(was[..., k:k + 2], now[..., k:k + 2]) for k in (0, 2)], axis=-1)) / now.shape[1]

    def seen_well(self, sheet: np.ndarray) -> np.ndarray:
        """Where the world's moment is still good to look at, 0..1: ground the camera has long walked up to is spread too thin."""
        import cv2
        cells = sheet * sheet.shape[1]
        across, down = (cv2.Sobel(cells, cv2.CV_32F, *way, ksize=3, scale=1 / 8) for way in ((1, 0), (0, 1)))
        size = np.abs((1 + across[..., 0]) * (1 + down[..., 1]) - across[..., 1] * down[..., 0])
        return smooth(cv2.GaussianBlur(np.sqrt(size), (0, 0), 3.0), 1 / 2.4, 1 / 1.5)

    def lighter(self, index: int, then: int, sheet: np.ndarray) -> np.ndarray:
        """How much lighter the world's moment is than this frame, about each place: a phone's camera opens and closes as it goes."""
        import cv2
        from app.services import video_magic_service as magic
        if index not in self.colours or then not in self.colours:
            return np.zeros((*sheet.shape[:2], 3), np.float32)
        rows, columns = sheet.shape[:2]
        across, down = places(rows, columns)
        x, y = across + sheet[..., 0] * columns, down + sheet[..., 1] * columns
        nobody = [cv2.resize(cv2.dilate(magic.cutouts(self.kept, each)[0], np.ones((21, 21), np.uint8)), (columns, rows), interpolation=cv2.INTER_AREA).astype(np.float32) for each in (index, then)]
        there = cv2.remap(self.colours[then].astype(np.float32), x, y, cv2.INTER_LINEAR)
        clear = (nobody[0] < 20) & (cv2.remap(nobody[1], x, y, cv2.INTER_LINEAR, borderValue=255) < 20)
        off = there - self.colours[index]
        clear &= np.abs(off).max(axis=2) < 40  # Something else is there now.
        small = (columns // 5, max(2, rows // 5))
        weight = cv2.resize(clear.astype(np.float32), small, interpolation=cv2.INTER_AREA)
        off = magic.spread_in(cv2.resize(off * clear[..., None], small, interpolation=cv2.INTER_AREA) / np.maximum(weight, 1e-3)[..., None], weight)
        return cv2.resize(cv2.GaussianBlur(off.astype(np.float32), (0, 0), 1.5), (columns, rows), interpolation=cv2.INTER_CUBIC) / 255

    def parts(self) -> Iterator[np.ndarray]:
        """For every frame with another moment's world: five grey pictures (where everybody is painted out of it; whoever else is
        there with the place beside them, and without it, and those of them who stand nearer than they do now; and how much of
        the ground about them now is seen), then the sheets that lay the empty scene in it, it in this frame, and its light."""
        with ThreadPoolExecutor(4) as several:
            waiting, left = [], [(int(index), int(self.moment[index])) for index in np.flatnonzero(self.on)]
            while left or waiting:
                while left and len(waiting) < 8:
                    waiting.append(several.submit(self.part, *left.pop(0)))
                yield from waiting.pop(0).result()

    def part(self, index: int, then: int) -> list[np.ndarray]:
        import cv2
        (painted, beside), (alone, _, parts, groups), about = self.painted(then), self.others(then), self.about(index)
        nearer = np.zeros(painted.shape, np.uint8)
        for each, near in groups:
            share = smooth(near - float(self.kept['who'][index]), 0.0, 0.03)
            if share > 0:
                theirs = cv2.dilate((parts == each).astype(np.uint8), np.ones((5, 5), np.uint8))
                nearer = np.maximum(nearer, (np.where(theirs > 0, alone, 0) * share).astype(np.uint8))
        found = self.sheet(index, then).astype(np.float32)
        ways = np.zeros((2 * found.shape[0], found.shape[1], 4), np.float32)
        ways[:found.shape[0], :, :2], ways[:found.shape[0], :, 2], ways[:found.shape[0], :, 3] = found[..., :2], self.seen_well(found[..., :2]), found[..., 2]
        ways[found.shape[0]:, :, :3], ways[found.shape[0]:, :, 3] = self.lighter(index, then, found[..., :2]), found[..., 3]
        return [painted, beside, alone, nearer, about, np.concatenate([self.sheets[then], ways.astype(np.float16)])]

    def about(self, index: int) -> np.ndarray:
        """The ground at their feet, seen as it is now, for their shadow and their reflection: never where somebody else is."""
        import cv2
        from app.services import video_magic_service as magic
        everyone, them = magic.with_held(self.kept, index)
        rows = np.flatnonzero((them > 100).any(axis=1))
        if not len(rows) or rows[-1] > 0.985 * len(them):  # Their feet are not in the picture.
            return np.zeros(them.shape, np.uint8)
        tall = max(8.0, float(rows[-1] - rows[0]))
        by = cv2.distanceTransform((them < 100).astype(np.uint8), cv2.DIST_L2, 5)
        low = smooth(np.arange(len(them), dtype=np.float32), rows[-1] - 0.16 * tall, rows[-1] - 0.04 * tall)[:, None]
        others = cv2.dilate(np.where(them > 60, 0, everyone).astype(np.uint8), np.ones((9, 9), np.uint8))
        return (255 * (1 - smooth(by, 0.0, 0.09 * tall)) * low * (1 - others / 255.0)).astype(np.uint8)
