"""Living pictures: a still picture becomes a shot in which the camera really moves past what stands in front.

Three layers are made from the picture once and kept: people (found by Vision), what else stands out of the scene by its
depth (trees, pillars, rocks), and the scene itself, each filled in behind the one before on this Mac (LaMa) and each with
its own nearness (Depth Anything V2 Small). People have a layer to themselves, their nearness almost flat, because a face
that shares one with the pillar beside it is pulled out of shape as the camera moves. native/living_render.swift then
moves a camera past them on the GPU, with mist, dust and weather in the depth between, so another move takes only seconds.

There is no CPU version: every Mac Kanaa runs on has the GPU. The lyric screen's 3D glide (depth_motion_service) uses
the same layers and keeps its older one-layer warp only for when these can't be made.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import struct
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

import numpy as np

from app.core.config import settings
from app.services import day_night_service, depth_motion_service, local_fill, night_alive_service, people_moves
from app.services.cutout_service import SOURCE as PERSON_FINDER, helper
from app.services.job_service import JobCancelled

logger = logging.getLogger(__name__)
FACE_FINDER = Path(__file__).resolve().parents[2] / 'native' / 'focus_points.swift'
BOX_FINDER = Path(__file__).resolve().parents[2] / 'native' / 'human_boxes.swift'
NEARER = (1, .45, .22)  # Shares of the picture looked at round a place, until somebody whole is found there.
JOINT_FINDER = Path(__file__).resolve().parents[2] / 'native' / 'body_joints.swift'
RENDERER = Path(__file__).resolve().parents[2] / 'native' / 'living_render.swift'
VERSION = 2  # Of the finished videos.
LAYERS = 9  # Of the saved layers.
SIDES = (2560, 2560)  # The video's long side, least and most: a close shot shows half of it, so 1920 looked soft.
DEPTH_SIDE = 770  # The depth model's long side here: finer than the glide's 518, so outlines sit closer.
LOOKS = (960, 1280)  # The sizes a picture is looked at in for whole figures.
STANDS_OUT = 0.10  # How much nearer than the scene beside it a thing must be to go in front.
MIN_AREA = 0.0015
STEP = 0.05  # A change of nearness this sudden is the edge of a thing, not a surface going on.
LOST = 14  # Put together again, the layers may differ this much (of 255) from the picture before it counts as something lost.
RIM = 7  # What is lost this close to the cut (at 1920) goes with the thing, not the scene.
SPECK = 16  # Specks up to this wide (at 1920) are taken out of filled parts.
SMALLEST_FACE = 0.018  # Faces smaller than this share of the picture's height are not looked after one by one.
CROWD = 4  # So many faces left in the scene make it a crowd: its depth changes slowly all over.
SCRAP = 0.008  # Beside people left in the scene, a thing must be this much of the picture to move by itself: a fist or half a drum is theirs.
WHOLE = 0.93  # A face this much in one layer is whole there; one less than 1 minus this in it is not in it at all.
SAME_FAR = 0.05  # Nearness this close is the same person.
SMALLER = 0.45  # Somebody less tall than this share of the tallest who is cut out, and farther off, stays in the scene.
THING = (0.0004, 0.10)  # How much of the picture something they hold or sit on can be.
TOUCH = 25  # And how long (at 1920) it must touch them.
ARM = 0.012  # A joint is cut out when the cut comes within this share of the picture's long side of it.
LARGE = 0.35  # Somebody left in the scene who is this much of its height is held at one distance, with what they hold.
THEIRS = 0.12  # A piece with this much of itself round such a person is a scrap of theirs.
MOST_CHOSEN = 8  # People who can be chosen to turn to dust, or for the light.
FAR = 0.18  # The farthest scene still moves this share of the nearest thing's move.
FPS = (24, 25, 30, 50, 60)
STRENGTH = (0.3, 1.6)
SECONDS = (1.0, 60.0)
ROUGH = 'Someone in this picture could not be cut out cleanly, so it keeps a plain zoom.'
# Each move, end to end, for the nearest thing: across and up (shares of the picture), nearer (share of its size).
# Orbits turn around the people, who stay put while the scene swings behind them.
MOVES = {
    'orbit-right': {'across': 0.075, 'zoom': 0.05, 'orbit': True},
    'orbit-left': {'across': -0.075, 'zoom': 0.05, 'orbit': True},
    'push-in': {'zoom': 0.22},
    'pull-out': {'zoom': 0.22, 'back': True},
    'drift-right': {'across': 0.07, 'zoom': 0.04},
    'drift-left': {'across': -0.07, 'zoom': 0.04},
    'rise': {'up': 0.07, 'zoom': 0.05},
    'still': {},  # The camera holds, for a picture that only has weather in it.
}
WEATHERS = ('none', 'rain', 'snow', 'petals', 'leaves', 'fireflies', 'glitter')  # In living_render's order. Mist is a setting of its own.
CLOUDS = ('rain', 'snow')  # What falls from clouds.
RAIN_MIST = 0.4  # Heavy rain hides what is far away.
TO_DUST = ('none', 'away', 'away-gold', 'form', 'form-gold')  # The people blow away as dust near the end, or gather out of it at the start.
LIGHTS, HUES = ('ribbons', 'energy'), ('gold', 'blue', 'rose', 'fire')  # In living_render's order: light trails circling the people, or energy along their outline.
ENERGY = ('none', *(f'{kind}-{hue}' for kind in LIGHTS for hue in HUES))
DUST_SECONDS = 3.8  # From the first grain to the last,
DUST_SHARE = 0.65  # never more than this much of the shot,
DUST_REST = 0.9  # and this long before the end (or after the start) it is over, for a transition's sake.
NOBODY = 'Kanaa found no person in this picture to turn to dust.'
DAYS = day_night_service.DAYS  # Whether it is day or night in the picture.
FRAME = '<32f'  # living_render's Frame.
FRAME_BYTES = struct.calcsize(FRAME)
_making = threading.Lock()  # One picture's layers at a time: two at once fight for the processor and take far longer.


Who = tuple[tuple[float, float], ...]  # Places on the people who are chosen, as shares of the picture.


def available() -> bool:
    return depth_motion_service.available() and local_fill.available()


def nearness(rgb: np.ndarray) -> np.ndarray:
    import cv2
    near = depth_motion_service.depth_of(rgb, DEPTH_SIDE)
    guide = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    return np.clip(cv2.ximgproc.guidedFilter(guide, near, max(4, round(max(near.shape) / 200)), 1e-4), 0, 1)


def outlined(rgb: np.ndarray) -> np.ndarray:
    """Vision's soft outline of the people in a picture, 0..1."""
    height, width = rgb.shape[:2]
    out = subprocess.run([str(helper(PERSON_FINDER)), str(width), str(height)], input=rgb.tobytes(), capture_output=True, timeout=120).stdout
    return np.frombuffer(out, np.uint8).reshape(height, width).astype(np.float32) / 255 if len(out) == width * height else np.zeros((height, width), np.float32)


def figures_in(rgb: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Each whole figure as (left, top, right, bottom) shares. Looked for at two sizes: each finds some the other misses."""
    import cv2
    from app.services.focus_service import figures
    height, width = rgb.shape[:2]
    kept: list[tuple[float, float, float, float]] = []
    for side in LOOKS:
        small = cv2.resize(rgb, tuple(max(2, round(length * side / max(width, height))) for length in (width, height)), interpolation=cv2.INTER_AREA)
        for x, y, w, h, _ in figures(small[..., ::-1]):
            if not any(x < c and a < x + w and y < d and b < y + h and (min(x + w, c) - max(x, a)) * (min(y + h, d) - max(y, b)) > 0.6 * max(w * h, (c - a) * (d - b)) for a, b, c, d in kept):
                kept.append((x, y, x + w, y + h))
    return kept


def faces_in(rgb: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Each face as (left, top, right, bottom) in pixels, with Apple's Vision: in the whole picture, and again in six
    pieces of it, where the faces at the back of a crowd are large enough to be found. Empty where Vision is not here."""
    import cv2
    height, width = rgb.shape[:2]
    pieces = [(0.0, 0.0, 1.0, 1.0)] + [(x, y, x + 0.4, y + 0.6) for y in (0.0, 0.4) for x in (0.0, 0.3, 0.6)]
    kept: list[tuple[float, float, float, float]] = []
    try:
        finder = helper(FACE_FINDER)
        with tempfile.TemporaryDirectory() as folder:
            running = []
            for n, (a, b, c, d) in enumerate(pieces):
                x0, y0, x1, y1 = round(a * width), round(b * height), round(c * width), round(d * height)
                shot = Path(folder) / f'{n}.png'
                cv2.imwrite(str(shot), rgb[y0:y1, x0:x1, ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])
                running.append(((x0, y0, x1 - x0, y1 - y0), subprocess.Popen([str(finder), str(shot)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)))
            answers = [(place, json.loads(one.communicate(timeout=60)[0])['faces']) for place, one in running]
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        logger.warning('Could not look for faces: %s', exc)
        return []
    for (left, top, wide, tall), found in answers:
        for x, y, w, h, _ in found:
            a, b, c, d = left + x * wide, top + y * tall, left + (x + w) * wide, top + (y + h) * tall
            if d - b >= SMALLEST_FACE * height and not any(k[0] < (a + c) / 2 < k[2] and k[1] < (b + d) / 2 < k[3] for k in kept):
                kept.append((a, b, c, d))
    return kept


def joints_in(rgb: np.ndarray) -> list[dict[str, list[tuple[float, float]]]]:
    """Where each person's body, left arm, right arm, knees and ankles are (pixels), with Apple's Vision. Empty where it is not here."""
    import cv2
    height, width = rgb.shape[:2]
    try:
        with tempfile.TemporaryDirectory() as folder:
            shot = Path(folder) / 'picture.png'
            cv2.imwrite(str(shot), rgb[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])
            answer = subprocess.run([str(helper(JOINT_FINDER)), str(shot)], capture_output=True, text=True, timeout=60, check=True).stdout
        found = json.loads(answer)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        logger.warning('Could not look for arms: %s', exc)
        return []
    return [{part: [(x * width, y * height) for name, x, y, _ in person if name == part] for part in ('body', 'left', 'right', 'knee', 'ankle')} for person in found]


def head_far(face: tuple[float, float, float, float], xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """How far each pixel is from the middle of a face's head: 1 at its outline, forehead and chin included."""
    left, top, right, bottom = face
    return np.hypot((xs - (left + right) / 2) / (0.62 * (right - left)), (ys - (top + 0.42 * (bottom - top))) / (0.72 * (bottom - top)))


def share_of(cover: np.ndarray, face: tuple[float, float, float, float]) -> tuple[np.ndarray, tuple[slice, slice]]:
    """The pixels of a head, and where they are."""
    height, width = cover.shape
    left, top, right, bottom = face
    tall = bottom - top
    place = (slice(max(0, int(top - 0.5 * tall)), min(height, int(bottom + 0.4 * tall))), slice(max(0, int(left - 0.3 * tall)), min(width, int(right + 0.3 * tall))))
    ys, xs = np.mgrid[place]
    return head_far(face, xs.astype(np.float32), ys.astype(np.float32)) < 1, place


def whole_only(cover: np.ndarray, faces: list[tuple[float, float, float, float]], any_face: bool = False, near: np.ndarray | None = None) -> np.ndarray:
    """What was cut out, without the pieces that hold part of somebody's face (`any_face`: or a face at all). In a crowd
    the cut goes through people, and a face half in one layer and half in the next comes apart as the camera moves:
    those people stay together in the scene behind. `near`: nearness, which tells the rest of a face from the sky beside
    a narrow one, or good cut-outs were thrown away with it."""
    import cv2
    if not faces:
        return cover
    count, labels, facts, _ = cv2.connectedComponentsWithStats((cover > 0.3).astype(np.uint8), connectivity=8)
    torn = set()
    for face in faces:
        head, place = share_of(cover, face)
        inside, whose = cover[place] > 0.5, labels[place]
        share = float(inside[head].mean()) if head.any() else 0.0
        torn_here = share < WHOLE
        if torn_here and share > 0.5 and near is not None:
            here = near[place]
            torn_here = float((np.abs(here[head & ~inside] - np.median(here[head & inside])) < SAME_FAR).sum()) > (1 - WHOLE) * head.sum()
        if share > 1 - WHOLE and (any_face or torn_here):
            torn |= set(np.unique(whose[head & inside]).tolist())
    torn.discard(0)
    if any_face or torn:
        torn |= {k for k in range(1, count) if facts[k, cv2.CC_STAT_AREA] < (SCRAP if any_face else MIN_AREA) * cover.size}
    if not torn:
        return cover
    whose = spread(labels, labels > 0)  # The soft edge goes with the piece it belongs to.
    return np.where(np.isin(whose, list(torn)), 0, cover).astype(np.float32)


def with_arms(cover: np.ndarray, bodies: list[dict[str, list[tuple[float, float]]]]) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """What was cut out, without anybody whose arm or leg is not: hands that stay on what they hold while the body moves come
    off at the shoulder. An ankle lower than all that was cut out is no leg left behind but its reflection in wet sand. Those people stay whole in the scene. Also where the joints are of everybody who is left in it."""
    import cv2
    if not bodies:
        return cover, []
    height, width = cover.shape
    reach = max(2, round(ARM * max(height, width)))
    count, labels, facts, _ = cv2.connectedComponentsWithStats((cover > 0.3).astype(np.uint8), connectivity=8)

    def pieces(point: tuple[float, float]) -> set[int]:
        x, y = int(np.clip(point[0], 0, width - 1)), int(np.clip(point[1], 0, height - 1))
        return set(np.unique(labels[max(0, y - reach):y + reach + 1, max(0, x - reach):x + reach + 1]).tolist()) - {0}
    torn: set[int] = set()
    for body in bodies:
        own = set().union(*(pieces(point) for point in body['body'])) if body['body'] else set()
        if own and any(not pieces(point) for arm in ('left', 'right') for point in body[arm] if 0 <= point[0] < width and 0 <= point[1] < height):
            torn |= own
        elif own:
            lowest = max(facts[k, cv2.CC_STAT_TOP] + facts[k, cv2.CC_STAT_HEIGHT] for k in own)
            legs = [*body.get('knee', []), *(point for point in body.get('ankle', []) if point[1] < lowest)]
            if any(not pieces(point) for point in legs if 0 <= point[0] < width and 0 <= point[1] < height):
                torn |= own
    if torn:
        torn |= {k for k in range(1, count) if facts[k, cv2.CC_STAT_AREA] < MIN_AREA * cover.size}
        cover = np.where(np.isin(spread(labels, labels > 0), list(torn)), 0, cover).astype(np.float32)
    left = [point for body in bodies for points in body.values() for point in points
            if cover[int(np.clip(point[1], 0, height - 1)), int(np.clip(point[0], 0, width - 1))] <= 0.5]
    return cover, left


def without_scraps(cover: np.ndarray) -> np.ndarray:
    """The things cut out of the scene, without small pieces that stand alone in it: a tuft of grass or the top of a post hung
    in the air by itself over the next picture when the camera flew on into it. What reaches in from the side stays."""
    import cv2
    count, labels, facts, _ = cv2.connectedComponentsWithStats((cover > 0.3).astype(np.uint8), connectivity=8)
    height, width = cover.shape
    alone = [k for k in range(1, count) if facts[k, cv2.CC_STAT_AREA] < SCRAP * cover.size and facts[k, 0] > 2 and facts[k, 1] > 2 and facts[k, 0] + facts[k, 2] < width - 2 and facts[k, 1] + facts[k, 3] < height - 2]
    return np.where(np.isin(spread(labels, labels > 0), alone), 0, cover).astype(np.float32) if alone else cover


def without_the_far(cover: np.ndarray, near: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """What was cut out, without the small people far behind the large ones, and where those are. They stay in the scene,
    which moves them well enough: cut out so small they come without a leg or what they hold, and it stays behind."""
    import cv2
    count, labels, facts, _ = cv2.connectedComponentsWithStats((cover > 0.3).astype(np.uint8), connectivity=8)
    if count < 3:
        return cover, np.zeros(cover.shape, bool)
    sure = cover > 0.5
    far_off = {k: float(np.median(near[(labels == k) & sure])) if ((labels == k) & sure).any() else 0.0 for k in range(1, count)}
    tallest = max(range(1, count), key=lambda k: facts[k, cv2.CC_STAT_HEIGHT])
    small = [k for k in range(1, count) if facts[k, cv2.CC_STAT_HEIGHT] < SMALLER * facts[tallest, cv2.CC_STAT_HEIGHT] and far_off[k] < far_off[tallest] - SAME_FAR]
    if not small:
        return cover, np.zeros(cover.shape, bool)
    return np.where(np.isin(spread(labels, labels > 0), small), 0, cover).astype(np.float32), np.isin(labels, small)


def without(cover: np.ndarray, points: list[tuple[float, float]]) -> np.ndarray:
    """The things cut out of the scene, but none that has an arm or a body of somebody who stays in it."""
    import cv2
    if not points:
        return cover
    height, width = cover.shape
    _, labels = cv2.connectedComponents((cover > 0.3).astype(np.uint8), connectivity=8)
    held = {int(labels[int(np.clip(y, 0, height - 1)), int(np.clip(x, 0, width - 1))]) for x, y in points} - {0}
    return np.where(np.isin(spread(labels, labels > 0), list(held)), 0, cover).astype(np.float32) if held else cover


def around(rgb: np.ndarray, x: float, y: float, folder: Path) -> tuple[float, float, float, float] | None:
    """The box (pixels) round the whole person at this place, looked for in the whole picture and then from closer by."""
    import cv2
    height, width = rgb.shape[:2]
    for share in NEARER:
        wide, tall = round(width * share), round(height * share)
        left, top = round(float(np.clip(x * width - wide / 2, 0, width - wide))), round(float(np.clip(y * height - tall / 2, 0, height - tall)))
        shot = folder / f'look-{share}.png'
        cv2.imwrite(str(shot), rgb[top:top + tall, left:left + wide, ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])
        try:
            answer = subprocess.run([str(helper(BOX_FINDER)), str(shot)], capture_output=True, text=True, timeout=60, check=True).stdout
            boxes = [(left + a * wide, top + b * tall, left + (a + c) * wide, top + (b + d) * tall) for a, b, c, d, _ in json.loads(answer)]
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            logger.warning('Could not look for the whole person: %s', exc)
            return None
        here = [box for box in boxes if box[0] <= x * width <= box[2] and box[1] <= y * height <= box[3]]
        if here:  # Of two who stand close, the one whose middle was tapped.
            return min(here, key=lambda box: abs((box[0] + box[2]) / 2 - x * width) / (box[2] - box[0]))
    return None


def chosen(rgb: np.ndarray, who: Who) -> np.ndarray:
    """How much of each pixel is one of the people pointed at (`who`: places on them, as shares)."""
    import cv2
    from app.services import click_select
    if not click_select.available():
        raise ValueError('Choosing people in a photo needs the click-to-choose model, which is not on this Mac.')
    height, width = rgb.shape[:2]
    cover = np.zeros((height, width), np.float32)
    with tempfile.TemporaryDirectory() as folder:
        for number, (x, y) in enumerate(who):
            # Looked at twice: from afar for how large they are, then from close by for their hands.
            box, loose = around(rgb, x, y, Path(folder)), None
            if box is None:  # Nobody stands there as people do (they fall, or are half hidden): what was tapped, then.
                place = Path(folder) / f'{number}.png'
                cv2.imwrite(str(place), rgb[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])
                loose = cv2.resize(click_select.mask_at(place, [{'x': x, 'y': y}]).astype(np.uint8), (width, height), interpolation=cv2.INTER_NEAREST)
                down, across = np.flatnonzero(loose.any(axis=1)), np.flatnonzero(loose.any(axis=0))
                if not down.size:
                    raise ValueError('Nobody was found there. Tap the middle of the person.')
                left, top, right, bottom = across[0], down[0], across[-1], down[-1]
            else:
                left, top, right, bottom = box
            size = max(right - left, bottom - top, 64)
            x0, x1 = max(0, int(left - 0.25 * size)), min(width, int(right + 0.25 * size))
            y0, y1 = max(0, int(top - 0.25 * size)), min(height, int(bottom + 0.25 * size))
            near = rgb[y0:y1, x0:x1]
            close = Path(folder) / f'{number}-close.png'
            cv2.imwrite(str(close), near[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])
            inside = ((left - x0) / (x1 - x0), (top - y0) / (y1 - y0), (right - x0) / (x1 - x0), (bottom - y0) / (y1 - y0)) if box else None
            mask = click_select.mask_at(close, [{'x': (x * width - x0) / (x1 - x0), 'y': (y * height - y0) / (y1 - y0)}], box=inside)
            mask = cv2.resize(mask.astype(np.float32), (x1 - x0, y1 - y0), interpolation=cv2.INTER_LINEAR)
            if loose is not None and (mask > 0.5).sum() < 0.5 * loose[y0:y1, x0:x1].sum():  # Only a coat, or a face.
                mask = loose[y0:y1, x0:x1].astype(np.float32)
            seen = outlined(np.ascontiguousarray(near))  # Vision's edge is softer, wherever it saw them too.
            body = cv2.dilate((mask > 0.5).astype(np.uint8), disc(0.02 * size)) > 0
            cover[y0:y1, x0:x1] = np.maximum(cover[y0:y1, x0:x1], np.where(body, np.maximum(cv2.GaussianBlur(mask, (0, 0), 1.2), seen), 0))
    return cover


def middles(where: np.ndarray) -> list[tuple[float, float]]:
    """A place (pixels) well inside each piece."""
    import cv2
    count, labels = cv2.connectedComponents(where.astype(np.uint8), connectivity=8)
    found = []
    for k in range(1, count):
        y, x = np.unravel_index(int(cv2.distanceTransform((labels == k).astype(np.uint8), cv2.DIST_L2, 5).argmax()), where.shape)
        found.append((float(x), float(y)))
    return found


def left_whole(rgb: np.ndarray, cover: np.ndarray, bodies: list[dict[str, list[tuple[float, float]]]]) -> list[tuple[tuple[float, float, float, float], list[tuple[float, float]]]]:
    """The box (pixels) round each large person who stays in the scene, and where their body is in it."""
    height, width = cover.shape
    inside = lambda x, y: cover[int(np.clip(y, 0, height - 1)), int(np.clip(x, 0, width - 1))] > 0.5
    stay = [body for body in bodies if body['body'] and np.mean([inside(x, y) for x, y in body['body']]) < 0.5]
    if not stay:
        return []
    boxes = [(a * width, b * height, c * width, d * height) for a, b, c, d in figures_in(rgb)]
    found = []
    for body in stay:
        points = [point for part in body.values() for point in part]
        x, y = np.mean(body['body'], axis=0)
        around_them = [box for box in boxes if box[0] < x < box[2] and box[1] < y < box[3]]
        xs, ys = zip(*body['body'])
        trunk = max(max(ys) - min(ys), max(xs) - min(xs))  # Bent over a beam they may not be found whole: as tall as their trunk says, then.
        guess = (min(xs) - 0.3 * trunk, max(0, min(ys) - trunk), max(xs) + 0.3 * trunk, min(height, max(ys) + 2 * trunk))
        left, top, right, bottom = min(around_them, key=lambda box: abs((box[0] + box[2]) / 2 - x)) if around_them else guess
        xs, ys = zip(*points)
        box = (min(left, *xs), min(top, *ys), max(right, *xs), max(bottom, *ys))
        if box[3] - box[1] >= LARGE * height:
            found.append((box, body['body']))
    return found


def steady_bodies(near: np.ndarray, held: list) -> np.ndarray:
    """Nearness with each large person left in the scene, and what they hold, all at one distance, easing out into what is
    round them: where the depth steps from an arm to the wall, the arm was drawn twice as the camera moved."""
    height, width = near.shape
    ys, xs = np.mgrid[:height, :width].astype(np.float32)
    total, weight, most = np.zeros_like(near), np.full_like(near, 1e-6), np.zeros_like(near)
    for (left, top, right, bottom), points in held:
        tall = bottom - top
        out = np.hypot(np.maximum(0, np.maximum(left - xs, xs - right)), np.maximum(0, np.maximum(top - ys, ys - bottom)))
        t = np.clip(1.08 - out / (0.5 * tall), 0, 1)  # A little room round them, then half their height to ease out in.
        pull = t * t * (3 - 2 * t)
        value = float(np.median([near[int(np.clip(y, 0, height - 1)), int(np.clip(x, 0, width - 1))] for x, y in points]))
        total, weight, most = total + pull * value, weight + pull, np.maximum(most, pull)
    return (near * (1 - most) + total / weight * most).astype(np.float32) if held else near


def not_theirs(cover: np.ndarray, held: list) -> np.ndarray:
    """What was cut out, without scraps of those who stay in the scene: a chain in their hand, a corner of their cloth."""
    import cv2
    if not held:
        return cover
    count, labels = cv2.connectedComponents((cover > 0.3).astype(np.uint8), connectivity=8)
    sizes, scraps = np.bincount(labels.ravel(), minlength=count), set()
    for (left, top, right, bottom), _ in held:
        here = np.bincount(labels[max(0, int(top)):int(bottom) + 1, max(0, int(left)):int(right) + 1].ravel(), minlength=count)
        scraps |= {k for k in range(1, count) if here[k] > THEIRS * sizes[k]}
    return np.where(np.isin(spread(labels, labels > 0), list(scraps)), 0, cover).astype(np.float32) if scraps else cover


def steady_heads(near: np.ndarray, faces: list[tuple[float, float, float, float]]) -> np.ndarray:
    """Nearness with every head all at one distance, so it moves as one solid thing, and only a slow change between one
    head and the next: the faces of a crowd were pulled out of shape where the depth steps from one person to another."""
    import cv2
    if not faces:
        return near
    height, width = near.shape
    small = (max(1, width // 4), max(1, height // 4))
    low = cv2.resize(near, small, interpolation=cv2.INTER_AREA)
    ys, xs = np.mgrid[:small[1], :small[0]].astype(np.float32)
    ys, xs = ys * height / small[1], xs * width / small[0]
    crowd = len(faces) >= CROWD
    size = float(np.median([face[3] - face[1] for face in faces]))
    soft = cv2.GaussianBlur(low, (0, 0), max(2.0, size * 0.2, small[0] * 0.05 if crowd else 0))
    total, weight, closest = np.zeros_like(low), np.zeros_like(low), np.full_like(low, 99)
    for face in faces:
        far = head_far(face, xs, ys)
        head = far < 0.8
        value = float(np.median(soft[head])) if head.any() else float(soft[min(small[1] - 1, int(face[1] / 4)), min(small[0] - 1, int(face[0] / 4))])
        pull = 1 / np.maximum(far, 0.15) ** 8
        total, weight, closest = total + pull * value, weight + pull, np.minimum(closest, far)
    ease = lambda t: t * t * (3 - 2 * t)
    held = ease(np.clip((2.2 - closest) / 1.0, 0, 1))
    calm_here = ease(np.clip((6 - closest) / 3.0, 0, 1))  # Shoulders and what is between two heads.
    soft = soft * (1 - held) + total / weight * held
    up = lambda values: cv2.resize(values, (width, height), interpolation=cv2.INTER_LINEAR)
    much = np.ones_like(near) if crowd else up(calm_here)
    return (near * (1 - much) + up(soft) * much).astype(np.float32)


def people(rgb: np.ndarray) -> np.ndarray:
    """How much of each pixel is a person: seen in the whole picture, and again close up on each figure. Someone small is
    missed altogether in the whole picture (and was then cut out as a thing, roughly, shoes left behind), and a face
    against a bright sky can lose a piece of its outline."""
    height, width = rgb.shape[:2]
    seen = outlined(rgb).copy()
    for left, top, right, bottom in figures_in(rgb):
        wide, tall = right - left, bottom - top
        x0, x1 = max(0, int((left - 0.35 * wide) * width)), min(width, int((right + 0.35 * wide) * width))
        y0, y1 = max(0, int((top - 0.12 * tall) * height)), min(height, int((bottom + 0.12 * tall) * height))
        if x1 - x0 > 16 and y1 - y0 > 16:
            seen[y0:y1, x0:x1] = np.maximum(seen[y0:y1, x0:x1], outlined(np.ascontiguousarray(rgb[y0:y1, x0:x1])))
    return seen


def missed(rgb: np.ndarray, cover: np.ndarray, scene: np.ndarray, left: np.ndarray | None = None) -> bool:
    """Whether someone in the picture was not cut out, or part of someone is still in the scene behind: either would smear
    as the camera moves. `cover` is who was cut out, `scene` the picture without them, `left` who was meant to
    stay in it."""
    height, width = cover.shape
    known = cover if left is None else np.maximum(cover, left)
    part = lambda values, box: values[int(box[1] * height):int(np.ceil(box[3] * height)), int(box[0] * width):int(np.ceil(box[2] * width))]
    if any((part(known, box) > 0.5).mean() < 0.08 for box in figures_in(rgb)):
        return True
    return any((part(cover, box) > 0.5).mean() > 0.2 for box in figures_in(scene))


def edged(rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """A rough mask drawn to the thing's own outline: near its edge, each pixel goes with the colours it is more like,
    the thing's or the scene's just there (GrabCut, a tile at a time). Solid inside, with a narrow soft edge: a wide one let
    the scene show through a lantern and left a ghost of it as the camera moved."""
    import cv2
    unit = max(mask.shape) / 1920
    size = (max(1, mask.shape[1] // 2), max(1, mask.shape[0] // 2))
    rough = cv2.resize(mask.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
    small = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)[..., ::-1]
    sure, maybe = cv2.erode(rough, disc(2.5 * unit)), cv2.dilate(rough, disc(4.5 * unit))
    marks = np.where(sure > 0, cv2.GC_FGD, np.where(maybe == 0, cv2.GC_BGD, np.where(rough > 0, cv2.GC_PR_FGD, cv2.GC_PR_BGD))).astype(np.uint8)
    drawn, tile, room = rough.copy(), 192, 64
    cv2.setRNGSeed(1)  # The same picture always gives the same outline.
    for y in range(0, size[1], tile):
        for x in range(0, size[0], tile):
            if not (marks[y:y + tile, x:x + tile] >= cv2.GC_PR_BGD).any():
                continue
            y0, x0 = max(0, y - room), max(0, x - room)
            part = marks[y0:y + tile + room, x0:x + tile + room].copy()
            if min((part == cv2.GC_FGD).sum(), (part == cv2.GC_BGD).sum()) < 50:
                continue
            cv2.grabCut(np.ascontiguousarray(small[y0:y + tile + room, x0:x + tile + room]), part, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
            drawn[y:y + tile, x:x + tile] = (part & 1)[y - y0:y - y0 + tile, x - x0:x - x0 + tile]
    drawn = cv2.morphologyEx(drawn, cv2.MORPH_CLOSE, disc(1.5 * unit))
    soft = cv2.GaussianBlur(cv2.resize(drawn.astype(np.float32), mask.shape[::-1], interpolation=cv2.INTER_LINEAR), (0, 0), 1.2 * unit)
    return np.clip((soft - 0.1) / 0.8, 0, 1)


def standing(near: np.ndarray) -> np.ndarray:
    """Where the picture is clearly nearer than the scene beside it, with the fainter rest of the same thing (half a
    lantern can fall just short), as far as the edge its nearness has."""
    import cv2
    height, width = near.shape
    small = cv2.resize(near, (max(1, width // 8), max(1, height // 8)), interpolation=cv2.INTER_AREA)
    side = max(3, round(max(small.shape) * 0.24) | 1)  # The scene beside a thing: the farthest nearby, smoothed.
    beside = cv2.GaussianBlur(cv2.erode(small, np.ones((1, side), np.uint8)), (0, 0), side / 6)
    beside = cv2.resize(beside, (width, height), interpolation=cv2.INTER_LINEAR)
    unit, out = max(height, width) / 1920, near - beside
    sure = out > STANDS_OUT
    rest = (out > 0.5 * STANDS_OUT) & steps(near, 12) & (cv2.dilate(sure.astype(np.uint8), disc(16 * unit)) > 0)
    whole = sure | (cv2.morphologyEx((sure | rest).astype(np.uint8), cv2.MORPH_OPEN, disc(5 * unit)) > 0)  # Not slivers along an edge.
    _, labels = cv2.connectedComponents(whole.astype(np.uint8), connectivity=8)
    return whole & np.isin(labels, np.unique(labels[sure]))


def whole_people(near: np.ndarray, found: np.ndarray) -> np.ndarray:
    """People as Vision found them, with what it missed: whatever joins them, stands out and is as near as they are
    (an arm against a bright valley, the edge of dark hair)."""
    import cv2
    core = cv2.erode(found.astype(np.uint8), disc(max(near.shape) / 640)) > 0
    if not core.any():
        return found
    beside = cv2.dilate(found.astype(np.uint8), disc(max(near.shape) * 0.03)) > 0
    joined = found | (beside & standing(near) & (np.abs(near - spread(near, core)) < 0.09))
    joined = cv2.morphologyEx(joined.astype(np.uint8), cv2.MORPH_CLOSE, disc(max(near.shape) / 480))
    _, labels = cv2.connectedComponents(joined, connectivity=8)
    return np.isin(labels, np.unique(labels[core])) & (joined > 0)


def people_edge(seen: np.ndarray, whole: np.ndarray) -> np.ndarray:
    """How much of each pixel is a person: Vision's own soft outline, which has the hair and the line of a face, with
    whatever `whole_people` added only well inside its shape. Redrawing the outline from the picture's brightness
    smeared a face into a night sky as dark as the skin."""
    import cv2
    unit = max(seen.shape) / 1920
    fine = np.clip((seen - 0.08) / 0.84, 0, 1)
    inside = cv2.erode(whole.astype(np.uint8), disc(6 * unit)).astype(np.float32)
    return np.maximum(fine, cv2.GaussianBlur(inside, (0, 0), 1.2 * unit)).astype(np.float32)


def things_of(rgb: np.ndarray, near: np.ndarray) -> np.ndarray:
    """How much of each pixel is a standing thing, 0..1: whatever is clearly nearer than the scene around it."""
    import cv2
    height, width = near.shape
    on = standing(near).astype(np.uint8)
    on = cv2.morphologyEx(on, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(on, 8)
    keep = np.isin(labels, [k for k in range(1, count) if stats[k, cv2.CC_STAT_AREA] >= MIN_AREA * on.size])
    # A gap inside a big near thing (the middle of a wide pillar) is part of it: as near as the front around it.
    count, labels, stats, _ = cv2.connectedComponentsWithStats((~keep).astype(np.uint8), 8)
    for k in range(1, count):
        gap = labels == k
        if stats[k, cv2.CC_STAT_AREA] < 0.12 * on.size:
            rim = cv2.dilate(gap.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & keep
            if rim.any() and near[gap].mean() > near[rim].mean() - 0.12:
                keep = keep | gap
    return edged(rgb, keep.astype(np.float32))


def cut_straight(rgb: np.ndarray, near: np.ndarray, cover: np.ndarray) -> np.ndarray:
    """0..1: the rest of what the people's outline cuts along a ruler. Each figure is looked at close up inside a box, and
    what is on their back can reach out of it: the top of a globe stayed in the scene while its lower half moved with the
    man who carries it. Nothing in a picture ends in a level line, with the same colours on both sides, but at such a box."""
    import cv2
    unit = max(rgb.shape[:2]) / 1920
    theirs, found = (cover > 0.5).astype(np.uint8), np.zeros_like(cover)
    rim = cv2.dilate(theirs, np.ones((2 * round(4 * unit) + 1,) * 2, np.uint8)) - theirs
    edge = theirs - cv2.erode(theirs, np.ones((3, 3), np.uint8))
    if not any(cv2.morphologyEx(edge, cv2.MORPH_OPEN, np.ones(shape, np.uint8))[4:-4, 4:-4].any() for shape in ((1, round(70 * unit)), (round(70 * unit), 1))):  # Nearly always, and quickly known.
        return found
    count, labels, facts, _ = cv2.connectedComponentsWithStats(((things_of(rgb, near) > 0.5) & (theirs == 0)).astype(np.uint8), 8)
    colours = cv2.cvtColor(cv2.GaussianBlur(rgb, (0, 0), 1.2 * unit), cv2.COLOR_RGB2LAB).astype(np.float32)
    height, width = cover.shape
    for k in range(1, count):
        if not MIN_AREA * labels.size < facts[k, cv2.CC_STAT_AREA] < 0.12 * labels.size:
            continue
        ys, xs = np.nonzero((labels == k) & (rim > 0))
        for along, across, level in ((xs, ys, True), (ys, xs, False)):
            if not len(ys):
                break
            at = int(np.median(across))
            on = np.abs(across - at) <= 5 * unit
            if on.mean() < 0.7 or len(np.unique(along[on])) < 70 * unit:
                continue
            places = np.unique(along[on])
            step = lambda away: colours[np.full(len(places), int(np.clip(at + away * unit, 0, height - 1))), places] if level else colours[places, np.full(len(places), int(np.clip(at + away * unit, 0, width - 1)))]
            jump = np.linalg.norm(step(8) - step(-8), axis=1)
            beside = (np.linalg.norm(step(24) - step(8), axis=1) + np.linalg.norm(step(-24) - step(-8), axis=1)) / 2
            if np.median(jump) < 1.5 * np.median(beside) + 6:
                found[labels == k] = 1
    if not found.any():
        return found
    whole = cv2.morphologyEx(np.maximum(found, theirs).astype(np.uint8), cv2.MORPH_CLOSE, disc(6 * unit)) * cv2.dilate(found.astype(np.uint8), disc(8 * unit))
    return np.clip((cv2.GaussianBlur(whole.astype(np.float32), (0, 0), 1.2 * unit) - 0.1) / 0.8, 0, 1)


def whole_thing(rgb: np.ndarray, thing: np.ndarray, theirs: np.ndarray) -> np.ndarray | None:
    """A thing found by how near it is, with what that missed (the foot of a wheel is as near as the road it stands on), as the
    click-to-choose model sees it. None when that sees something else there: a corner of a car, a few steps of a stair.
    Without the model on this Mac, the thing as it was found."""
    import cv2
    from app.services import click_select
    if not click_select.available():
        return thing
    height, width = thing.shape
    down, across = np.flatnonzero(thing.any(axis=1)), np.flatnonzero(thing.any(axis=0))
    left, right, top, bottom = across[0], across[-1] + 1, down[0], down[-1] + 1
    size = max(right - left, bottom - top)
    x0, x1, y0, y1 = max(0, int(left - 0.3 * size)), min(width, int(right + 0.3 * size)), max(0, int(top - 0.3 * size)), min(height, int(bottom + 0.3 * size))
    # Two places well inside it, the second far from the first.
    inside = cv2.distanceTransform(np.pad(thing[y0:y1, x0:x1].astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    ys, xs = np.mgrid[:y1 - y0, :x1 - x0]
    first = np.unravel_index(int(inside.argmax()), inside.shape)
    second = np.unravel_index(int((inside * np.hypot(ys - first[0], xs - first[1])).argmax()), inside.shape)
    clicks = [{'x': (x + 0.5) / (x1 - x0), 'y': (y + 0.5) / (y1 - y0)} for y, x in (first, second)]
    found = np.zeros_like(thing)
    with tempfile.TemporaryDirectory() as folder:
        place = Path(folder) / 'thing.png'
        cv2.imwrite(str(place), rgb[y0:y1, x0:x1, ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])
        for looked in (clicks[:1], clicks[1:], clicks):
            mask = cv2.resize(click_select.mask_at(place, looked).astype(np.uint8), (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST) > 0
            mask &= ~theirs[y0:y1, x0:x1]
            if (mask & thing[y0:y1, x0:x1]).sum() > 0.6 * mask.sum():  # Not the road under it as well.
                found[y0:y1, x0:x1] |= mask
    return (thing | found) if (thing & found).sum() > 0.6 * thing.sum() else None


def kept_with(rgb: np.ndarray, near: np.ndarray, cover: np.ndarray) -> np.ndarray:
    """0..1: the rest of what people hold or sit on, where the cut went through it. Half a cart went with the man on it and
    its wheels stayed behind; a guitar lost its lower half. It is theirs when it stands out of the scene as they do, touches
    them along a good length, is as near as they are there, and is a thing by itself: not ground, nor a wall that goes on
    out of the picture."""
    import cv2
    unit = max(rgb.shape[:2]) / 1920
    theirs, found = (cover > 0.5).astype(np.uint8), np.zeros_like(cover)
    if not theirs.any():
        return found
    height, width = cover.shape
    things = ((things_of(rgb, near) > 0.5) & (theirs == 0)).astype(np.uint8)
    count, labels, facts, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(things, cv2.MORPH_OPEN, disc(2 * unit)), 8)
    beside = cv2.dilate(theirs, disc(6 * unit)) > 0
    person = spread(near, cv2.erode(theirs, disc(4 * unit)) > 0)
    for k in range(1, count):
        left, top, wide, tall, area = facts[k]
        if not THING[0] * labels.size < area < THING[1] * labels.size or left <= 2 or left + wide >= width - 2 or top <= 2:
            continue
        thing = labels == k
        touch = thing & beside
        if touch.sum() < max(TOUCH * unit * 6 * unit, 0.02 * area) or np.median(np.abs(near[touch] - person[touch])) > SAME_FAR:
            continue
        seen = whole_thing(rgb, thing, (theirs > 0) & ~thing)
        if seen is not None:
            found[seen] = 1
    if not found.any():
        return found
    whole = cv2.morphologyEx(np.maximum(found, theirs).astype(np.uint8), cv2.MORPH_CLOSE, disc(5 * unit)) * cv2.dilate(found.astype(np.uint8), disc(7 * unit))
    return np.clip((cv2.GaussianBlur(whole.astype(np.float32), (0, 0), 1.2 * unit) - 0.1) / 0.8, 0, 1)


def spread(values: np.ndarray, known: np.ndarray) -> np.ndarray:
    """`values` where `known`, and the nearest known value everywhere else."""
    import cv2
    if not known.any():
        return values
    _, labels = cv2.distanceTransformWithLabels((~known).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    table = np.zeros((labels.max() + 1, *values.shape[2:]), values.dtype)
    table[labels[known]] = values[known]
    return table[labels]


def disc(radius: float) -> np.ndarray:
    import cv2
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * max(1, round(radius)) + 1,) * 2)


def calm(near: np.ndarray, core: np.ndarray) -> np.ndarray:
    """Each person's nearness, almost flat: their own average with only a slow change across them, so nobody bends."""
    import cv2
    sigma = max(near.shape) * 0.05
    inside = core.astype(np.float32)
    slow = cv2.GaussianBlur(near * inside, (0, 0), sigma) / np.maximum(cv2.GaussianBlur(inside, (0, 0), sigma), 1e-4)
    count, labels = cv2.connectedComponents(core.astype(np.uint8), connectivity=8)
    out = near.copy()
    for k in range(1, count):
        one = labels == k
        out[one] = 0.7 * np.median(near[one]) + 0.3 * slow[one]
    return out


def quiet(plate: np.ndarray, hole: np.ndarray, unit: float) -> np.ndarray:
    """The filled part without the small bright specks the model makes up from flowers and jewels at its edge: whatever is
    far brighter than the real picture around there. Texture as bright as its surroundings (paving, planks) stays."""
    import cv2
    grey = plate.astype(np.float32).mean(axis=2)
    size = (max(1, grey.shape[1] // 8), max(1, grey.shape[0] // 8))
    shrink = lambda values: cv2.resize(values, size, interpolation=cv2.INTER_AREA)
    small, squares, real = shrink(grey), shrink(grey * grey), cv2.resize((~hole).astype(np.float32), size, interpolation=cv2.INTER_AREA)
    real = np.where(real > 0.99, 1.0, 1e-6).astype(np.float32)
    around = lambda values: cv2.GaussianBlur(values * real, (0, 0), 12 * unit) / np.maximum(cv2.GaussianBlur(real, (0, 0), 12 * unit), 1e-9)
    mean = around(small)
    limit = mean + 2.5 * np.sqrt(np.maximum(0, around(squares) - mean * mean)) + 10
    extra = grey - cv2.resize(limit, grey.shape[::-1], interpolation=cv2.INTER_LINEAR)
    speck = cv2.dilate(((extra > 0) & hole).astype(np.uint8), disc(5 * unit)).astype(np.float32)
    much = (cv2.GaussianBlur(speck, (0, 0), 2 * unit) * hole)[..., None]
    calmer = cv2.GaussianBlur(cv2.morphologyEx(plate, cv2.MORPH_OPEN, disc(SPECK * unit)), (0, 0), 3 * unit)
    return (plate * (1 - much) + calmer * much + 0.5).astype(np.uint8)


def steps(near: np.ndarray, reach: float) -> np.ndarray:
    """Within `reach` (at 1920) of where nearness changes suddenly: the edge of a thing, not a surface going on."""
    import cv2
    unit = max(near.shape) / 1920
    smooth = cv2.GaussianBlur(near, (0, 0), 2 * unit)
    return cv2.dilate((cv2.dilate(smooth, disc(6 * unit)) - cv2.erode(smooth, disc(6 * unit)) > STEP).astype(np.uint8), disc(reach * unit)) > 0


def mended(rgb: np.ndarray, colour: np.ndarray, cover: np.ndarray, plate: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Colours, cover and what is behind, with whatever the cut lost put back. Laid over each other the two must give the
    picture again, but the space filled in reaches a little past the cut, and what is thin there (the strings of a harp, a
    crown, a blade, a shoe half found) was painted over and gone. Where they differ, the picture's own pixels go back:
    into the layer in front at its cut and close beside it, else into the one behind."""
    import cv2
    unit = max(rgb.shape[:2]) / 1920
    whole = rgb.astype(np.float32)
    for _ in range(2):  # What is put back softly at its edge the first time is whole after the second.
        much = cover[..., None]
        wrong = np.abs(colour * much + plate * (1 - much) - whole).max(axis=2)
        lost = cv2.GaussianBlur(wrong, (0, 0), 1.5 * unit) > LOST
        lost = cv2.morphologyEx(lost.astype(np.uint8), cv2.MORPH_CLOSE, disc(4 * unit))
        count, labels, facts, _ = cv2.connectedComponentsWithStats(lost, 8)
        lost = np.isin(labels, [k for k in range(1, count) if facts[k, cv2.CC_STAT_AREA] > 30 * unit * unit]).astype(np.uint8)
        if not lost.any():
            break
        back = cv2.GaussianBlur(cv2.dilate(lost, disc(3 * unit)).astype(np.float32), (0, 0), 1.2 * unit)
        near_it = cv2.dilate((cover > 0.5).astype(np.uint8), disc(RIM * unit)).astype(np.float32)  # Left behind, a rim shows as a second outline.
        front = np.maximum(cover, cv2.GaussianBlur(near_it, (0, 0), 1.2 * unit))
        ahead, behind = (back * front)[..., None], (back * (1 - front))[..., None]
        colour = np.where(ahead > 0.02, whole, colour)
        cover = np.clip(cover * (1 - back) + front * back, 0, 1).astype(np.float32)
        plate = plate * (1 - behind) + whole * behind
    return (colour + 0.5).astype(np.uint8), cover, (plate + 0.5).astype(np.uint8)


def lift(rgb: np.ndarray, near: np.ndarray, cover: np.ndarray, flat: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One layer taken off the picture: (its colours, how much it covers, its nearness, the picture with the space behind it filled in)."""
    import cv2
    from PIL import Image
    unit = max(rgb.shape[:2]) / 1920
    core = cover > 0.95
    if not core.any():
        return rgb, cover, near, rgb
    colour = np.where(core[..., None], rgb, spread(rgb, core))  # The edge keeps the thing's own colour, not the scene's.
    inner = cv2.erode(core.astype(np.uint8), disc(3 * unit)) > 0
    if not flat:
        inner |= core & ~steps(near, 4)  # And it moves with the rest of its surface, right up to the cut.
    inner = inner if inner.any() else core
    own = cv2.GaussianBlur(spread(calm(near, inner) if flat else near, inner), (0, 0), 6 * unit)
    covered = (cover > 0.02).astype(np.uint8)
    hole = cv2.dilate(covered, disc(10 * unit))
    if not flat:  # Planks that go on past the cut are the same surface: beside it the picture stays as it is.
        hole = np.where(steps(near, 10), hole, covered).astype(np.uint8)
    plate = np.asarray(local_fill.fill(Image.fromarray(rgb), Image.fromarray(hole * 255)))
    if flat:
        plate = quiet(plate, hole > 0, unit)
    edge = cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 2 * unit)[..., None]
    colour, cover, plate = mended(rgb, colour, cover, np.where(hole[..., None] > 0, plate, rgb * (1 - edge) + plate * edge).astype(np.uint8))
    return colour, cover, own, plate


def layers(rgb: np.ndarray, on_progress: Callable[[int], None] = lambda _: None, notes: dict | None = None, who: Who = ()) -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """back, middle and front, each (colours, cover 0..1, nearness 0..1). The back is whole, so its cover says instead
    which things count as in front of words laid in the scene. `notes` gets `rough`: whether someone was missed.
    `who`: only these are cut out as people; everybody else stays in the scene."""
    import cv2
    unit = max(rgb.shape[:2]) / 1920
    near = nearness(rgb)
    on_progress(18)
    faces, bodies = faces_in(rgb), joints_in(rgb)
    small = np.zeros(near.shape, bool)
    if who:
        people_cover = chosen(rgb, who)
    else:
        seen = people(rgb)
        people_cover = whole_only(people_edge(seen, whole_people(near, seen > 0.5)), faces, near=near)
        people_cover = np.maximum(people_cover, whole_only(cut_straight(rgb, near, people_cover), faces, any_face=True))
        people_cover, small = without_the_far(people_cover, near)
        people_cover = np.maximum(people_cover, whole_only(kept_with(rgb, near, people_cover), faces, any_face=True))
    whole, arms = with_arms(people_cover, bodies)
    people_cover = people_cover if who else whole
    # Few enough to look after one by one; a crowd is held by its heads.
    held = left_whole(rgb, people_cover, bodies) if len(bodies) < CROWD else []
    people_cover = people_cover if who else not_theirs(people_cover, held)
    left_behind = [face for face in faces if (lambda head, place: (people_cover[place][head] > 0.5).mean() < 0.5)(*share_of(people_cover, face))]
    on_progress(26)
    people_colour, people_cover, people_near, scene = lift(rgb, near, people_cover, True)
    if notes is not None:
        notes['rough'] = not who and missed(rgb, people_cover, scene, small.astype(np.float32))
    on_progress(38)
    # What is behind people is as near as what is beside them.
    gone = cv2.dilate((people_cover > 0.02).astype(np.uint8), disc(13 * unit)) > 0
    scene_near = near
    if gone.any():
        again = nearness(scene)  # Of the filled picture: a pillar goes on behind a shoulder. Put on the first one's scale.
        seen, was = again[~gone][::97], near[~gone][::97]
        fit = np.polyfit(seen, was, 1) if seen.size > 10 and seen.std() > 1e-3 else (1, 0)
        soft = cv2.GaussianBlur(gone.astype(np.float32), (0, 0), 8 * unit)
        scene_near = near * (1 - soft) + np.clip(again * fit[0] + fit[1], 0, 1) * soft
        scene_near = np.where(gone, np.clip(again * fit[0] + fit[1], 0, 1), scene_near).astype(np.float32)
    on_progress(44)
    things = without(whole_only(things_of(scene, scene_near), left_behind, any_face=True), arms + middles(small))
    things = not_theirs(things, held)
    if (people_cover > 0.5).mean() > 0.002:  # Where nobody was found, a small piece can be somebody (`figures`).
        things = without_scraps(things)
    things_colour, things, things_near, back = lift(scene, scene_near, things, False)
    away = (cv2.dilate((things > 0.02).astype(np.uint8), disc(16 * unit)) == 0) | ((things <= 0.02) & ~steps(scene_near, 16))
    back_near = spread(scene_near, away)
    back_near = np.where(away, back_near, cv2.GaussianBlur(back_near, (0, 0), 40 * unit))
    back_near = steady_bodies(steady_heads(cv2.GaussianBlur(back_near, (0, 0), 5 * unit), left_behind), held)
    people_near = steady_heads(people_near, [face for face in faces if face not in left_behind])
    # What covers words laid in the scene (the lyric screen): only what stands well out of its row, so a line stays readable.
    covers = cv2.GaussianBlur(depth_motion_service.standing(near).astype(np.float32) / 255, (0, 0), 1.5 * unit)
    return {'back': (back, covers, back_near), 'middle': (things_colour, things, things_near), 'front': (people_colour, people_cover, people_near)}


HALO = 80  # How far round somebody their light reaches, at 1920: the rim of sun in their hair, and the hairs themselves.
ASIDE = 0.12  # Scenery this much farther off than they are is cleared of it; ground and people beside them stay as they are.


def cleared(folder: Path) -> Path:
    """The scene as it is once the people have turned to dust (`clean.png`), made once. The scene behind them keeps the
    light round their edge and their loose hairs, which belong there while they stand before it; left alone they are
    an outline of nobody. Its alpha says where the layer of things is let go of as well: pieces of it that were only ever
    the filled part, cut out as if something stood there."""
    import cv2
    from PIL import Image
    target = folder / 'clean.png'
    if target.is_file():
        return target
    back = cv2.cvtColor(cv2.imread(str(folder / 'back.png'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGB)
    things = cv2.imread(str(folder / 'middle.png'), cv2.IMREAD_UNCHANGED)[..., 3] > 5
    made_up = np.zeros(things.shape, np.uint8)
    people_ = cv2.imread(str(folder / 'front.png'), cv2.IMREAD_UNCHANGED)[..., 3] > 5
    near, far = (cv2.imread(str(folder / f'{name}-near.png'), cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535 for name in ('front', 'back'))
    unit = max(back.shape[:2]) / 1920
    if people_.any():
        wide = cv2.dilate(people_.astype(np.uint8), disc(HALO * unit)) > 0
        hole = (people_ | (wide & (far < near - ASIDE))).astype(np.uint8)
        hole = cv2.morphologyEx(hole, cv2.MORPH_OPEN, disc(3 * unit)) | people_.astype(np.uint8)
        plate = quiet(np.asarray(local_fill.fill(Image.fromarray(back), Image.fromarray(hole * 255))), hole > 0, unit)
        soft = cv2.GaussianBlur(cv2.erode(hole, disc(5 * unit)).astype(np.float32), (0, 0), 3 * unit)[..., None]
        back = (back * (1 - soft) + plate * soft + 0.5).astype(np.uint8)
        count, pieces, sizes, _ = cv2.connectedComponentsWithStats(things.astype(np.uint8), 8)
        hidden = np.bincount(pieces[hole > 0], minlength=count) / np.maximum(1, sizes[:, cv2.CC_STAT_AREA])
        made_up = cv2.dilate(np.isin(pieces, [k for k in range(1, count) if hidden[k] > 0.6]).astype(np.uint8), disc(4 * unit)) * 255
    temporary = target.with_suffix('.tmp.png')
    cv2.imwrite(str(temporary), np.dstack([back[..., ::-1], made_up]))
    temporary.replace(target)
    return target


def read_picture(path: Path) -> np.ndarray:
    """The picture the right way up, RGB, at the video's size (even sides)."""
    from PIL import Image, ImageFilter, ImageOps
    try:
        with Image.open(path) as opened:
            picture = ImageOps.exif_transpose(opened)
            if 'A' in picture.getbands() and np.mean(np.asarray(picture.getchannel('A')) < 250) > 0.01:
                raise ValueError('This picture has a see-through background. Living pictures need a whole scene.')
            picture = picture.convert('RGB')
    except (OSError, SyntaxError) as exc:
        raise ValueError('Could not read this picture.') from exc
    if max(picture.size) > 6 * min(picture.size):
        raise ValueError('This picture is too long and thin for a camera move.')
    scale = min(SIDES[1], max(SIDES[0], max(picture.size))) / max(picture.size)
    sized = picture.resize(tuple(max(2, round(side * scale / 2) * 2) for side in picture.size), Image.LANCZOS)
    if scale > 1.05:  # Enlarging softens: put the edge back, gently.
        sized = sized.filter(ImageFilter.UnsharpMask(radius=scale, percent=60, threshold=2))
    return np.asarray(sized)


def picked(who: object) -> Who:
    """The people chosen in a photo, as places on them (shares of the picture). Raises when they are not places."""
    try:
        places = tuple((round(float(x), 3), round(float(y), 3)) for x, y in (who or ()))  # type: ignore[attr-defined]
    except (TypeError, ValueError) as exc:
        raise ValueError('Tap the people you mean.') from exc
    if len(places) > MOST_CHOSEN or any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in places):
        raise ValueError(f'Choose up to {MOST_CHOSEN} people in the picture.')
    return places


def layers_folder(picture: Path, version: int = LAYERS, who: Who = ()) -> Path:
    from app.services.asset_service import content_key, folder_for
    chosen_ = f"-{hashlib.sha256(json.dumps(who).encode()).hexdigest()[:10]}" if who else ''
    return folder_for(content_key(picture)) / f'living-{version}{chosen_}'


def rough(picture: Path) -> bool | None:
    """Whether someone in it could not be cut out whole; None when its layers are not made yet."""
    facts = layers_folder(picture) / 'facts.json'
    return bool(json.loads(facts.read_text()).get('rough')) if facts.is_file() else None


def light_of(rgb: np.ndarray) -> list[float]:
    """The colour of the scene's light, from its brightest parts: what dust and mist are lit by."""
    small = rgb[::8, ::8].reshape(-1, 3).astype(np.float32)
    grey = small.mean(axis=1)
    colour = small[grey >= np.percentile(grey, 94)].mean(axis=0)
    colour = colour / max(1.0, float(colour.max()))
    return [round(float(value), 4) for value in 0.8 * colour + 0.2]


def prepare(picture: Path, on_progress: Callable[[int], None] = lambda _: None, who: Who = ()) -> Path:
    """The picture's layers, as living_render reads them, made once and kept with its other prepared files."""
    import cv2
    folder = layers_folder(picture, who=who)
    with _making:
        if (folder / 'facts.json').is_file():
            return folder
        rgb = read_picture(picture)
        on_progress(5)
        notes: dict = {'rough': False}
        made = layers(rgb, on_progress, notes, who)
        front_cover, front_near = made['front'][1], made['front'][2]
        near = np.where(made['middle'][1] > 0.5, made['middle'][2], made['back'][2])
        height, width = near.shape
        people_here = front_cover > 0.5
        if people_here.mean() > 0.002:
            ys, xs = np.nonzero(people_here)
            pivot, centre = float(np.median(front_near[people_here])), [float(np.median(xs)) / width, float(np.percentile(ys, 30)) / height]
        else:
            pivot, centre = float(np.median(near[height // 3:2 * height // 3, width // 3:2 * width // 3])), [0.5, 0.5]
        folder.mkdir(parents=True, exist_ok=True)
        for name, (colour, cover, depth) in made.items():
            pixels = np.dstack([colour, (np.clip(cover, 0, 1) * 255 + 0.5).astype(np.uint8)])
            cv2.imwrite(str(folder / f'{name}.png'), cv2.cvtColor(pixels, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_PNG_COMPRESSION, 2])
            cv2.imwrite(str(folder / f'{name}-near.png'), (np.clip(depth, 0, 1) * 65535).astype(np.uint16), [cv2.IMWRITE_PNG_COMPRESSION, 2])
        # Written last: its presence says the layers are whole.
        (folder / 'facts.json').write_text(json.dumps({'width': width, 'height': height, 'pivot': max(0.01, pivot), 'centre': centre, 'light': light_of(rgb), **({'who': len(who)} if who else {}), **notes}))
    return folder


def dusted(to_dust: str, at: float, seconds: float) -> float:
    """How far the people have turned to dust `at` seconds into the shot: 0 whole, 1 gone."""
    if to_dust == 'none':
        return 0.0
    rest = min(DUST_REST, seconds * 0.15)
    lasts = min(DUST_SECONDS, seconds * DUST_SHARE)
    part = (at - (seconds - rest - lasts)) / lasts if to_dust.startswith('away') else 1 - (at - rest) / lasts
    return min(1.0, max(0.0, part))


def people_box(folder: Path, main: bool = False) -> tuple[float, float, float, float]:
    """The part of the picture its people fill; `main`: only the largest of them, with whoever is close beside. Raises when there is nobody."""
    import cv2
    people = cv2.imread(str(folder / 'front.png'), cv2.IMREAD_UNCHANGED)[..., 3] > 127
    if people.mean() < 0.0005:
        raise ValueError(NOBODY)
    if main:
        small = cv2.resize(people.astype(np.uint8), None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA)
        _, groups = cv2.connectedComponents(cv2.dilate(small, np.ones((max(3, round(max(small.shape) * 0.03)) | 1,) * 2, np.uint8)))
        largest = 1 + int(np.argmax(np.bincount(groups[small > 0], minlength=2)[1:]))
        people &= cv2.resize((groups == largest).astype(np.uint8), people.shape[::-1], interpolation=cv2.INTER_NEAREST) > 0
    down, across = np.flatnonzero(people.any(axis=1)), np.flatnonzero(people.any(axis=0))
    return float(across[0]), float(down[0]), float(across[-1] + 1), float(down[-1] + 1)


def frames(move: dict, count: int, fps: float, facts: dict, strength: float = 1.0, dust: float = 0.0, mist: float = 0.0, seed: float = 1.0, far: float = FAR,
           people_only: bool = False, weather: str = 'none', amount: float = 0.0, to_dust: str = 'none', ends: float | None = None, energy: str = 'none', day: str = 'none') -> bytes:
    """The camera at every frame, as living_render reads it (its Frame): starts and stops gently, and zoomed in just
    enough that no edge of the picture ever shows. `ends`: when people blowing away must be gone, if before the end."""
    width, height = facts['width'], facts['height']
    across, up, zoom = (move.get(key, 0.0) * strength for key in ('across', 'up', 'zoom'))
    pivot = facts['pivot'] if move.get('orbit') else 0.0
    turning = far + (1 - far) * pivot if pivot else 0.0
    reach = max(1 - turning, abs(far - turning))
    base = 1.01 + max(abs(across), abs(up)) * reach  # Half the move each way, hidden on both sides.
    # A push heads for the people; a sideways move keeps to the middle, so its edges stay hidden on both sides.
    centre = facts['centre'] if not across and not up else [0.5, 0.5]
    if weather == 'rain':
        mist = max(mist, RAIN_MIST * amount)
    air = (float(WEATHERS.index(weather)), amount, facts['pivot'], facts.get('level', 0.5))
    box, gold = facts.get('box') or (0, 0, width, height), float(to_dust.endswith('gold'))
    kind, _, hue = energy.partition('-')
    lights = (LIGHTS.index(kind) + 1.0, float(HUES.index(hue))) if hue else (0.0, 0.0)
    out = []
    for index in range(count):
        gone = dusted(to_dust, index / fps, count / fps if ends is None or not to_dust.startswith('away') else min(count / fps, ends + DUST_REST))
        t = index / max(1, count - 1)
        eased = 0.75 * t * t * (3 - 2 * t) + 0.25 * t
        if move.get('back'):
            eased = 1 - eased
        out.append(struct.pack(FRAME, across * (eased - 0.5) * width, up * (eased - 0.5) * height, zoom * eased, base,
                               centre[0] * width, centre[1] * height, pivot, far, index / fps, dust, mist, seed, *facts['light'], float(people_only), *air,
                               gone, gold, *box, *lights, *day_night_service.night(day, index / max(1, count - 1)), 0.0, 0.0))
    return b''.join(out)


def render(folder: Path, cameras: bytes, fps: float, target: Path | None, on_progress: Callable[[int], None] = lambda _: None,
           should_cancel: Callable[[], bool] = lambda: False, mask: Path | None = None, marks: np.ndarray | None = None,
           onward: tuple[Path, np.ndarray | None] | None = None, acts: tuple = (None, None)) -> None:
    """The move drawn on the GPU into `target`; `mask`, when given, gets what stands in front, moved with it.
    With no `target`, only the mask is made. `marks` says which standing things count, instead of the picture's own.
    `acts`: how the people of each picture move by themselves (people_moves.prepared).
    `onward`: the next picture's layers and its marks, when the camera flies on into it; `cameras` are then fly_through.records."""
    import cv2
    from app.services import cutout_service, fly_through
    from app.services.lens_service import hardware_encoder
    facts = json.loads((folder / 'facts.json').read_text())
    each = fly_through.RECORD if onward else FRAME_BYTES
    nights = [{struct.unpack_from('<f', cameras, at + 112 + 128 * index)[0] for at in range(0, len(cameras), each)} - {0.0} for index in range(2 if onward else 1)]  # Which picture has a night, below nothing when it is its own.
    width, height, total = facts['width'], facts['height'], len(cameras) // each
    tool, ffmpeg = helper(RENDERER), shutil.which('ffmpeg')
    place = target or mask
    assert place
    place.parent.mkdir(parents=True, exist_ok=True)
    temporary, mask_temporary = place.with_suffix('.tmp.mp4'), place.with_suffix('.mask.tmp.mp4')
    picture = ['-map', '[picture]', *hardware_encoder(ffmpeg, height), '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-movflags', '+faststart', str(temporary)]
    convert = 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p'
    if mask:
        small = cutout_service.MASK_SIDE / max(width, height)
        size = f'{max(2, round(width * small / 2) * 2)}:{max(2, round(height * small / 2) * 2)}'
        cover = f'alphaextract,scale={size}:flags=area,gblur=sigma={cutout_service.EDGE_SOFTNESS}[mask]'
        graph = f'[0:v]split[a][b];[a]{convert}[picture];[b]{cover}' if target else f'[0:v]{cover}'
        picture = (picture if target else []) + ['-map', '[mask]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', str(mask_temporary)]
    else:
        graph = f'[0:v]{convert}[picture]'
    with tempfile.TemporaryDirectory() as raw, tempfile.TemporaryFile() as problems:
        sources = []
        for index, (source, wanted) in enumerate([(folder, marks), *([onward] if onward else [])]):
            place, size = Path(raw) / str(index), json.loads((source / 'facts.json').read_text())
            place.mkdir()
            act, held = acts[index] or (None, None)
            if act:
                (place / 'act.f32').write_bytes(act)
            for piece in sorted(held.glob('held*.png')) if held else ():
                cv2.cvtColor(cv2.imread(str(piece), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA).tofile(place / f'{piece.stem}.rgba')
            for name in ('back', 'middle', 'front'):
                own = held / f'{name}.png' if held else None  # Without what they hold.
                pixels = cv2.cvtColor(cv2.imread(str(own if own and own.is_file() else source / f'{name}.png'), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA)
                if name == 'back' and wanted is not None:
                    pixels[..., 3] = wanted
                pixels.tofile(place / f'{name}.rgba')
                (cv2.imread(str(source / f'{name}-near.png'), cv2.IMREAD_UNCHANGED).astype(np.float32) / 65535).tofile(place / f'{name}.f32')
            if any(struct.unpack_from('<f', cameras, at + 80 + 128 * index)[0] > 0 for at in range(0, len(cameras), each)) and not (held and (held / 'back.png').is_file()):
                cv2.cvtColor(cv2.imread(str(cleared(source)), cv2.IMREAD_UNCHANGED), cv2.COLOR_BGRA2RGBA).tofile(place / 'clean.rgba')
            if nights[index] and min(nights[index]) < 0:
                falls, much = struct.unpack_from('<2f', cameras, 64 + 128 * index)
                night_alive_service.write(source, place, clouds=much > 0 and WEATHERS[int(falls)] in CLOUDS)
            elif nights[index]:
                day_night_service.write(source, place)
            sources += [str(size['width']), str(size['height']), str(place)]
        draw = subprocess.Popen([str(tool), *sources], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=problems)
        write = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{width}x{height}', '-r', f'{fps}', '-i', '-',
                                  '-filter_complex', graph, *picture], stdin=draw.stdout, stderr=problems)
        assert draw.stdin and draw.stdout
        draw.stdout.close()
        try:
            try:
                for index in range(total):
                    if should_cancel():
                        raise JobCancelled()
                    draw.stdin.write(cameras[index * each:(index + 1) * each])
                    draw.stdin.flush()
                    on_progress(100 * (index + 1) // total)
                draw.stdin.close()
            except BrokenPipeError:
                pass  # The helper stopped; what it said is reported below.
            if draw.wait() or write.wait() or not (temporary if target else mask_temporary).is_file():
                problems.seek(0)
                logger.error('Could not draw the living picture: %s', problems.read()[-1500:])
                raise RuntimeError('Could not make the living picture. See the server log for details.')
            if mask:
                mask.parent.mkdir(parents=True, exist_ok=True)
                mask_temporary.replace(mask)
            if target:
                temporary.replace(target)
        finally:
            for process in (draw, write):
                if process.poll() is None:
                    process.kill()
                    process.wait()
            try:
                draw.stdin.close()
            except BrokenPipeError:
                pass
            temporary.unlink(missing_ok=True)
            mask_temporary.unlink(missing_ok=True)


def clouded(weather: str, amount: float, day: str) -> bool:
    """Rain and snow fall from clouds: a night picture that is alive has no stars then."""
    return day == 'alive' and weather in CLOUDS and amount > 0


def target_path(picture: Path, seconds: float, fps: int, move: str, strength: float, dust: float, mist: float, weather: str = 'none', amount: float = 0.0,
                to_dust: str = 'none', fly: str = '', energy: str = 'none', day: str = 'none', who: Who = (), act: str = '', version: int = LAYERS, starry_rain: bool = False, outlined: bool = False) -> Path:
    """`starry_rain`: the name it had when a night picture that is alive still had stars in the rain.
    `outlined`: the name it had when the light round the people stayed behind as they turned to dust."""
    from app.services import fly_through
    from app.services.asset_service import content_key
    ident = [VERSION, version, content_key(picture), round(seconds, 2), fps, move, round(strength, 2), round(dust, 2), round(mist, 2)]
    if weather != 'none' and amount > 0:  # Left out otherwise, so videos made before there was weather keep their names.
        ident += [weather, round(amount, 2)]
    if to_dust != 'none':
        ident += ['dust', to_dust, *([] if outlined else ['cleared'])]
    if energy != 'none':
        ident += ['energy', energy]
    if day != 'none':
        ident += ['day', day, night_alive_service.VERSION if day == 'alive' else day_night_service.VERSION]
    if who and (to_dust != 'none' or energy != 'none'):
        ident += ['who', who]
    if act:
        ident += ['act', people_moves.MOVES, act]
    if fly:
        ident += fly_through.named(fly_through.resolved(fly))
    if not starry_rain and (clouded(weather, amount, day) or fly and clouded(*(fly_through.resolved(fly)['choice'][place] for place in (4, 5, 9)))):
        ident += ['clouded']
    return settings.data_dir / 'media' / f'living-{hashlib.sha256(json.dumps(ident).encode()).hexdigest()[:16]}.mp4'


def choice_of(link: dict) -> tuple:
    """A clip's `living` link as version_of and target_path take it: move, strength, dust, mist, weather, how much, to dust,
    the flight on into the next picture as JSON ('' for none), the light round the people, whether day turns to night, who is chosen for the dust and the light,
    and how the people move by themselves as JSON ('' when they don't)."""
    return (str(link['move']), float(link.get('strength', 1)), float(link.get('dust', 0)), float(link.get('mist', 0)),
            str(link.get('weather') or 'none'), float(link.get('weather_amount') or 0), str(link.get('to_dust') or 'none'),
            json.dumps(link['fly'], sort_keys=True) if link.get('fly') else '', str(link.get('energy') or 'none'), str(link.get('day') or 'none'),
            picked(link.get('who')) if (link.get('to_dust') or 'none') != 'none' or (link.get('energy') or 'none') != 'none' else (), act_of(link.get('act')))


def act_of(asked: object) -> str:
    """How the people move by themselves, checked, as it goes into names: '' when they don't."""
    act = people_moves.checked(asked)
    return json.dumps(act, sort_keys=True) if act else ''


def level_of(folder: Path) -> float:
    """How bright the scene is, 0 to 1: what falls through it is lit no better than it is."""
    import cv2
    scene = cv2.imread(str(folder / 'back.png'), cv2.IMREAD_REDUCED_COLOR_8)
    return float(scene.mean() / 255) if scene is not None else 0.5


def seed_of(folder: Path) -> float:
    return int(hashlib.sha256(str(folder.parent.name).encode()).hexdigest()[:6], 16) % 97 + 1.0


def figures(folder: Path) -> np.ndarray | None:
    """Where nobody was recognised: the things that stand by themselves, which is where a small or dark figure was
    kept. Ground, planks and posts that reach the foot of the picture are left out. None when somebody was."""
    import cv2
    if (cv2.imread(str(folder / 'front.png'), cv2.IMREAD_UNCHANGED)[..., 3] > 127).mean() > 0.002:
        return None
    middle, back = (cv2.imread(str(folder / f'{name}.png'), cv2.IMREAD_UNCHANGED)[..., 3] for name in ('middle', 'back'))
    count, labels, facts, _ = cv2.connectedComponentsWithStats(((middle > 127) & (back > 127)).astype(np.uint8))
    height = labels.shape[0]
    kept = [n for n in range(1, count) if facts[n][cv2.CC_STAT_TOP] + facts[n][cv2.CC_STAT_HEIGHT] < height * 0.9 and facts[n][cv2.CC_STAT_AREA] > labels.size * 0.0005]
    soft = max(3, round(max(labels.shape) / 200)) | 1  # The things' own soft edge lies just outside.
    return cv2.dilate(np.isin(labels, kept).astype(np.uint8) * 255, np.ones((soft, soft), np.uint8))


def version_of(video: Path, picture: Path, seconds: float, fps: float, choice: tuple) -> int | None:
    """Which layers (LAYERS) this living picture was drawn from, when it is `picture` with these choices (move, strength,
    dust, mist, weather, how much, to dust): its file name is made from all of them. None when it is not."""
    if not picture.is_file():
        return None
    try:
        for version in range(LAYERS, 1, -1):  # Videos made before the layers got better still play in people's projects.
            for step in (0, -1, 1, -2, 2):  # The video's length is whole frames; what was asked for may be a little either side.
                if any(target_path(picture, round(seconds + step / 100, 2), round(fps), *choice, version=version, starry_rain=starry, outlined=outlined).name == video.name for starry, outlined in ((False, False), (True, False), (False, True), (True, True))):
                    return version
    except Exception:  # noqa: BLE001  It flew on into a picture that is no longer in Kanaa.
        logger.info('The picture after %s is gone, so how it was made cannot be told.', video.name)
    return None


def recipe_of(video: Path, seconds: float, fps: float) -> dict | None:
    """How a living picture was made, from the clips that use it: its photo, move and settings. Its file name is made
    from all of them, so a link that gives this name is the right one."""
    from app.db.database import get_connection
    from app.services.media_service import get_media

    def links(node):
        if isinstance(node, dict):
            if isinstance(node.get('living'), dict):
                yield node['living']
            for value in node.values():
                yield from links(value)
        elif isinstance(node, list):
            for value in node:
                yield from links(value)
    with get_connection() as conn:
        recipes = [row[0] for row in conn.execute("SELECT recipe FROM projects WHERE recipe LIKE '%\"living\"%'")]
    tried = set()
    for link in (link for recipe in recipes for link in links(json.loads(recipe))):
        try:
            choice = (int(link['original_media_id']), *choice_of(link))
        except (KeyError, TypeError, ValueError):
            continue
        if choice in tried or choice[1] not in MOVES:
            continue
        tried.add(choice)
        try:
            picture = Path(get_media(choice[0])['absolute_path'])
        except Exception:  # noqa: BLE001  The photo is no longer in Kanaa.
            continue
        version = version_of(video, picture, seconds, fps, choice[1:])
        if version:
            return {'picture': picture, 'move': choice[1], 'strength': choice[2], 'to_dust': choice[7], 'fly': choice[8], 'who': choice[11], 'act': choice[12], 'version': version}
    return None


def person_mask(video: Path, seconds: float, fps: float, mask: Path, on_progress: Callable[[int], None] = lambda _: None,
                should_cancel: Callable[[], bool] = lambda: False) -> bool:
    """The people in a living picture, from the layer they were moved on: exact, where finding them again in the
    finished video misses small or dark figures. False when it can't be told how the video was made."""
    recipe = recipe_of(video, seconds, fps)
    folder = layers_folder(recipe['picture'], recipe['version'], recipe['who']) if recipe else None
    if not recipe or not folder or not (folder / 'facts.json').is_file():
        return False
    marks = figures(folder)
    if marks is not None and not marks.any():
        return False
    cameras, onward, acts = shot(folder, seconds, fps, recipe['move'], recipe['strength'], to_dust=recipe['to_dust'], fly=recipe['fly'], people_only=marks is None, for_mask=True, act=recipe['act'])
    render(folder, cameras, fps, None, on_progress, should_cancel, mask, marks, onward, acts)
    return True


def shot(folder: Path, seconds: float, fps: float, move: str, strength: float, dust: float = 0.0, mist: float = 0.0, weather: str = 'none', amount: float = 0.0,
         to_dust: str = 'none', fly: str = '', people_only: bool = False, for_mask: bool = False, energy: str = 'none', day: str = 'none', act: str = '') -> tuple[bytes, tuple[Path, np.ndarray | None] | None, tuple]:
    """What render() draws: the camera at every frame, the next picture's layers and marks when it flies on into that, and how
    the people of both move by themselves."""
    from app.services import fly_through

    def own(place: Path, length: float, people: bool, choice: tuple, ends: float | None = None) -> tuple[bytes, dict]:
        which, much, specks, haze, falls, how_much, dusty = choice[:7]
        facts = json.loads((place / 'facts.json').read_text())
        if falls != 'none':
            facts['level'] = level_of(place)
        glow = 'none' if for_mask else choice[8]
        falling = 'none' if for_mask else choice[9]
        if dusty != 'none' or glow != 'none':
            facts['box'] = people_box(place, main=dusty == 'none' and not facts.get('who'))
        return frames(MOVES[which], max(2, round(length * fps)), fps, facts, much, specks, haze, seed_of(place), people_only=people, weather=falls, amount=how_much, to_dust=dusty, ends=ends, energy=glow, day=falling), facts
    onto = fly_through.resolved(fly) if fly else None
    here, facts = own(folder, seconds, people_only, (move, strength, dust, mist, weather, amount, to_dust, '', energy, day), onto and onto['at'] - onto['lasts'])
    moving = lambda place, length, how: people_moves.prepared(place, how, max(2, round(length * fps)), fps) if how else None
    acting = moving(folder, seconds, act)
    if not onto:
        return here, None, (acting, None)
    onward = prepare(onto['picture'], who=onto['choice'][10])
    marks = figures(onward) if for_mask else None
    theirs, _ = own(onward, onto['length'], for_mask and marks is None, onto['choice'])
    return fly_through.records(here, theirs, FRAME_BYTES, onto, fps, facts, folder), (onward, marks), (acting, moving(onward, onto['length'], onto['choice'][11]))


def make(picture: Path, seconds: float, fps: int = 30, move: str = 'orbit-right', strength: float = 1.0, dust: float = 0.0, mist: float = 0.0,
         on_progress: Callable[[int], None] = lambda _: None, should_cancel: Callable[[], bool] = lambda: False, clean_only: bool = False,
         weather: str = 'none', amount: float = 0.0, to_dust: str = 'none', fly: str = '', energy: str = 'none', day: str = 'none', who: Who = (), act: str = '') -> Path:
    """The picture as a silent `seconds`-long shot. Made once for each set of choices. `clean_only`: refused when someone in
    it could not be cut out whole, for builds that make many at once and keep a plain zoom there instead.
    `who`: places on the people the dust and the light are for (shares of the picture); left out, all of them.
    `act`: how the people move by themselves (act_of)."""
    if move not in MOVES:
        raise ValueError('Choose one of the camera moves.')
    if weather not in WEATHERS:
        raise ValueError('Choose one of the kinds of weather.')
    if to_dust not in TO_DUST:
        raise ValueError('Choose how the people turn to dust.')
    if energy not in ENERGY:
        raise ValueError('Choose one of the lights.')
    if day not in day_night_service.DAYS:
        raise ValueError('Choose the time of day.')
    who = picked(who) if to_dust != 'none' or energy != 'none' else ()
    target = target_path(picture, seconds, fps, move, strength, dust, mist, weather, amount, to_dust, fly, energy, day, who, act)
    if target.is_file() and not clean_only:
        return target
    folder = prepare(picture, on_progress, who)
    if should_cancel():
        raise JobCancelled()
    on_progress(60)
    facts = json.loads((folder / 'facts.json').read_text())
    if clean_only and facts.get('rough'):
        raise ValueError(ROUGH)
    if target.is_file():
        return target
    if day != 'none':
        (night_alive_service if day == 'alive' else day_night_service).check(folder)
    cameras, onward, acts = shot(folder, seconds, fps, move, strength, dust, mist, weather, amount, to_dust, fly, energy=energy, day=day, act=act)
    render(folder, cameras, fps, target, lambda done: on_progress(60 + done * 39 // 100), should_cancel, onward=onward, acts=acts)
    on_progress(100)
    return target
