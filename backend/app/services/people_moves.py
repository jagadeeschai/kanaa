"""The people in a picture move by themselves (the `act` of a living link): they breathe, sway, bounce on the song's beat or
pull together, their hair and cloth stir, they blink, and what one of them holds (a drumstick, a brush) swings stiffly with
the hand. `study` finds once a picture who is in it: joints (native/body_joints.swift, Apple Vision, which reads drawn people
too), eyes, and whether they wear cloth that hangs between their feet. `plan` says how each of them moves at every frame, and
is tested without a GPU. native/living_render.swift bends the picture's layers with it before anything else is drawn
(`posed`, `dressed`), so dust, light, a flight and words behind people all follow. Whoever could not be cut out moves
within the scene itself, which bends a little round them. No CPU version.
One picture has one pose: nobody walks, turns or sings, and a hidden arm stays hidden."""
from __future__ import annotations

import hashlib
import itertools
import json
import logging
import subprocess
import tempfile
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)
VERSION = 1  # Of what is known about a picture (people-1.json, held-1-...).
MOVES = 2  # Of how they move. All of it is small: at three times this, faces and clothes swam like something under water.
STYLES = ('gentle', 'beat', 'pull')
AMOUNT = (0.3, 1.6)
MOST_PEOPLE, MOST_HELD, MOST_BEATS = 8, 4, 300
SMALLEST = 0.10  # From neck to feet, as a share of the picture's height: anybody smaller is left as they are.
BEAT = 0.5  # Seconds, where there is no song.
SLOWEST_FLASH = 0.36  # Seconds between two rings of light at least: never near three a second.
RINGS = 3  # How many are on their way at once.
PERSON = 36  # Numbers for each person, as living_render reads them (its Person).
DRIVE = 8  # And for each of them at every frame (its Drive).
HELD = 8
NOBODY = 'Kanaa found nobody large enough in this picture to move by themselves.'
NOTHING_HELD = 'Kanaa could not tell what they hold there. Tap the middle of it.'


def eyes_near(lab: np.ndarray, one: tuple[float, float], two: tuple[float, float]) -> list[tuple[float, float, float, float, float]] | None:
    """The two eyes near where Vision puts them (on a drawn face that is often the brow): (x, y, half width, half height,
    tilt) each. A pair of whites with an iris, alike, level with the face and with skin under them; None when it is not
    sure, and then they don't blink. `lab`: the picture in OpenCV's Lab."""
    import cv2
    apart = float(np.hypot(one[0] - two[0], one[1] - two[1]))
    if not 14 <= apart <= 0.2 * lab.shape[1]:
        return None
    middle, reach = ((one[0] + two[0]) / 2, (one[1] + two[1]) / 2), int(1.7 * apart)
    x0, y0 = max(0, int(middle[0]) - reach), max(0, int(middle[1]) - reach)
    part = lab[y0:int(middle[1]) + reach, x0:int(middle[0]) + reach].astype(np.float32)
    zoom = 110 / reach
    part = cv2.resize(part, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA if zoom < 1 else cv2.INTER_CUBIC)
    d = apart * zoom
    ys, xs = np.mgrid[:part.shape[0], :part.shape[1]].astype(np.float32)
    cx, cy = (middle[0] - x0) * zoom, (middle[1] - y0) * zoom
    light, colour = part[..., 0], np.hypot(part[..., 1] - 128, part[..., 2] - 128)
    face = np.hypot(xs - cx, ys - cy - 0.35 * d) < 0.9 * d
    if not face.any():
        return None
    skin = face & (light > np.percentile(light[face], 35))
    if not skin.any():
        return None
    skin_light, skin_colour = float(np.median(light[skin])), float(np.median(colour[skin]))
    if skin_colour < 8:  # A grey picture: white is not to be told from skin.
        return None
    white = ((colour < skin_colour * 0.62) & (light > skin_light * 0.9) & (part[..., 2] > 121)).astype(np.uint8)  # Not bluish: the sky beside a face, or in spectacles.
    white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    dark = light < skin_light * 0.6
    count, labels, facts, centres = cv2.connectedComponentsWithStats(white)
    parts = [k for k in range(1, count) if 0.0025 * d * d < facts[k][4] < 0.35 * d * d and facts[k][2] < 0.75 * d and facts[k][3] < 0.6 * d
             and abs(centres[k][0] - cx) < 1.25 * d and -0.6 * d < centres[k][1] - cy < 1.15 * d]
    groups = [{k} for k in parts]
    for a, b in itertools.combinations(parts, 2):  # The whites on either side of an iris are one eye.
        one_, two_ = facts[a], facts[b]
        gap = max(one_[0], two_[0]) - min(one_[0] + one_[2], two_[0] + two_[2])
        level = min(one_[1] + one_[3], two_[1] + two_[3]) - max(one_[1], two_[1])
        if gap < 0.34 * d and level > 0.3 * min(one_[3], two_[3]):
            left, right = sorted((centres[a][0], centres[b][0]))
            row = int((centres[a][1] + centres[b][1]) / 2)
            between = dark[max(0, row - 2):row + 3, int(left):int(right) + 1]
            if between.size and between.mean() > 0.2:
                first, second = (next(group for group in groups if k in group) for k in (a, b))
                if first is not second:
                    first |= second
                    groups.remove(second)
    odd = lambda share, least: max(least, int(share * d)) | 1
    found = []
    for group in groups:
        eye = np.isin(labels, list(group)).astype(np.uint8)
        rows = np.nonzero(eye)[0]
        top, bottom = rows.min(), rows.max()
        tall = max(3, bottom - top)
        near = cv2.dilate(eye, np.ones((odd(0.07, 1), odd(0.34, 3)), np.uint8)) > 0
        iris = (dark & near & (ys >= top + 0.12 * tall) & (ys <= bottom + 0.05 * tall)).astype(np.uint8)
        iris = cv2.morphologyEx(iris, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (odd(0.09, 3),) * 2))  # Not the lashes.
        if iris.sum() < 0.12 * eye.sum():
            continue
        shape = cv2.moments(cv2.convexHull(cv2.findNonZero(eye | iris)))
        area = shape['m00']
        if area < 0.012 * d * d:
            continue
        x, y, a, b, c = shape['m10'] / area, shape['m01'] / area, shape['mu20'] / area, shape['mu02'] / area, shape['mu11'] / area
        tilt, spread = 0.5 * np.arctan2(2 * c, a - b), np.hypot((a - b) / 2, c)
        wide, high = 2 * np.sqrt((a + b) / 2 + spread), 2 * np.sqrt(max((a + b) / 2 - spread, 0.1))
        if abs(tilt) > 0.8:
            if high / wide < 0.72:
                continue
            tilt, wide, high = tilt - np.sign(tilt) * np.pi / 2, high, wide
        across, down = (xs - x) * np.cos(tilt) + (ys - y) * np.sin(tilt), -(xs - x) * np.sin(tilt) + (ys - y) * np.cos(tilt)
        out = np.hypot(across / wide, down / high)
        under = (out > 1.3) & (out < 1.9) & (down > 0) & (np.abs(across) < wide * 0.8)
        if not under.any() or ((light[under] > skin_light * 0.55) & (colour[under] > skin_colour * 0.55)).mean() < 0.55 or eye[out <= 1.1].mean() < 0.12:
            continue
        if 0.11 * d < wide < 0.5 * d and high / wide > 0.3:
            found.append((x, y, wide, high, tilt, area))
    best, line = None, np.arctan2(two[1] - one[1], two[0] - one[0])
    for a, b in itertools.combinations(sorted(found), 2):
        gap = np.hypot(b[0] - a[0], b[1] - a[1])
        off = abs((np.arctan2(b[1] - a[1], b[0] - a[0]) - line + np.pi / 2) % np.pi - np.pi / 2)
        unlike = max(a[5], b[5]) / min(a[5], b[5])
        if not 0.5 * d < gap < 1.9 * d or off > 0.6 or unlike > 4.5 or gap < 1.15 * (a[2] + b[2]):
            continue
        cost = 1.2 * off + 0.8 * abs(np.log(gap / d)) + 0.35 * np.log(unlike) + 0.8 * np.hypot((a[0] + b[0]) / 2 - cx, (a[1] + b[1]) / 2 - cy - 0.2 * d) / d
        if cost < 1.7 and (best is None or cost < best[0]):
            best = (cost, a, b)
    return [(float(x / zoom + x0), float(y / zoom + y0), float(wide / zoom), float(high / zoom), float(tilt)) for x, y, wide, high, tilt, _ in best[1:]] if best else None


def whole(folder: Path) -> tuple[np.ndarray, np.ndarray]:
    """The picture put together again from its layers (BGR), and who is cut out of it, 0 to 1."""
    import cv2
    back, middle, front = (cv2.imread(str(folder / f'{name}.png'), cv2.IMREAD_UNCHANGED) for name in ('back', 'middle', 'front'))
    out = back[..., :3].astype(np.float32)
    for layer in (middle, front):
        cover = layer[..., 3:].astype(np.float32) / 255
        out = out * (1 - cover) + layer[..., :3] * cover
    return (out + 0.5).astype(np.uint8), front[..., 3].astype(np.float32) / 255


def person_of(joints: dict[str, list[tuple[float, float]]], size: tuple[int, int]) -> dict | None:
    """Somebody as they are moved: where their feet, hips, neck and head are, how tall they are and their arms (shoulder,
    elbow and wrist: None where not seen). None when too little of them is seen, or they are too small."""
    width, height = size
    middle = lambda *names: (lambda points: tuple(np.mean(points, axis=0)) if points else None)([point for name in names for point in joints.get(name, [])])
    shoulders = middle('leftShoulder', 'rightShoulder') if joints.get('leftShoulder') and joints.get('rightShoulder') else None
    neck = middle('neck') or shoulders
    head = middle('nose') or middle('eye') or middle('ear')
    if neck is None:
        return None
    root = middle('root') or middle('leftHip', 'rightHip')
    if head is None:  # Seen from behind.
        if root is None:
            return None
        head = tuple(np.add(neck, np.multiply(np.subtract(neck, root), 0.38)))
    far = float(np.hypot(*np.subtract(head, neck)))
    if root is None:
        root = (neck[0], neck[1] + 2.4 * far)
    trunk = float(np.hypot(*np.subtract(neck, root)))
    if far > 1.2 * trunk or trunk < 1:  # Joints of two people taken for one.
        return None
    feet = [point for name in ('leftAnkle', 'rightAnkle') for point in joints.get(name, []) if point[1] > root[1]]
    knees = [point for name in ('leftKnee', 'rightKnee') for point in joints.get(name, []) if point[1] > root[1]]
    if feet:
        foot = (float(np.mean([x for x, _ in feet])), max(y for _, y in feet) + 0.10 * trunk)
    elif knees:
        foot = (float(np.mean([x for x, _ in knees])), max(y for _, y in knees) + 0.7 * trunk)
    else:
        foot = (root[0], root[1] + 1.2 * trunk)
    foot = (foot[0], min(foot[1], 1.1 * height))  # Seen to the waist: held where the picture ends.
    tall = foot[1] - neck[1]
    if tall < SMALLEST * height or tall < 0.8 * trunk:
        return None
    arms = []
    for side in ('left', 'right'):
        shoulder, elbow, wrist = (middle(f'{side}{name}') for name in ('Shoulder', 'Elbow', 'Wrist'))
        arms.append(None if elbow is None or wrist is None and shoulder is None else (elbow, wrist or tuple(np.add(elbow, np.multiply(np.subtract(elbow, shoulder), 0.8)))))
    return {'foot': foot, 'root': root, 'neck': neck, 'head': head, 'far': far, 'tall': tall, 'arms': arms, 'feet': feet}


def hangs(person: dict, cover: np.ndarray) -> float:
    """1 when cloth hangs between their feet, a saree or a veshti: there is something of them all the way between."""
    if len(person['feet']) < 2:
        return 0.0
    (one, two), root = person['feet'], person['root']
    seen = []
    for share in (0.70, 0.78):
        ends = [np.add(root, np.multiply(np.subtract(foot, root), share)) for foot in (one, two)]
        if abs(ends[0][0] - ends[1][0]) < 0.12 * person['tall']:
            return 0.0  # Feet close together: trousers would look the same.
        line = np.linspace(ends[0], ends[1], 24)[4:-4]
        ys, xs = np.clip(line[:, 1], 0, cover.shape[0] - 1).astype(int), np.clip(line[:, 0], 0, cover.shape[1] - 1).astype(int)
        seen.append(float((cover[ys, xs] > 0.5).mean()))
    return 1.0 if min(seen) > 0.9 else 0.0


def looked(picture: np.ndarray) -> list[dict[str, list[tuple[float, float]]]]:
    """The joints of everyone in a picture (BGR), by name, in pixels."""
    import cv2
    from app.services.cutout_service import helper
    from app.services.living_picture_service import JOINT_FINDER
    height, width = picture.shape[:2]
    with tempfile.TemporaryDirectory() as place:
        shot = Path(place) / 'picture.png'
        cv2.imwrite(str(shot), picture, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        found = json.loads(subprocess.run([str(helper(JOINT_FINDER)), str(shot), 'all'], capture_output=True, text=True, timeout=60, check=True).stdout)
    out = []
    for person in found['people']:
        joints: dict[str, list[tuple[float, float]]] = {}
        for name, x, y, sure in person:
            if sure > (0.15 if name in ('nose', 'eye', 'ear', 'neck') else 0.3):
                joints.setdefault(name, []).append((x * width, y * height))
        out.append(joints)
    return out


def study(folder: Path) -> list[dict]:
    """Who can move in the picture whose layers are in `folder`, the largest first. Looked at once and kept with them."""
    import cv2
    kept = folder / f'people-{VERSION}.json'
    if kept.is_file():
        return json.loads(kept.read_text())
    picture, cover = whole(folder)
    height, width = cover.shape
    lab, people = cv2.cvtColor(picture, cv2.COLOR_BGR2LAB), []
    for joints in looked(picture):
        person = person_of(joints, (width, height))
        if not person:
            continue
        points = [person['neck'], person['root'], np.mean([person['neck'], person['root']], axis=0)]
        inside = [cover[int(np.clip(y, 0, height - 1)), int(np.clip(x, 0, width - 1))] > 0.5 for x, y in points]
        person['front'] = sum(inside) >= 2
        person['cloth'] = hangs(person, cover) if person['front'] else 0.0
        eyes = joints.get('eye', [])
        person['eyes'] = eyes_near(lab, *eyes) if len(eyes) == 2 else None
        people.append(person)
    people = sorted(people, key=lambda person: -person['tall'])[:MOST_PEOPLE]
    temporary = kept.with_suffix('.tmp')
    temporary.write_text(json.dumps(people, default=float))
    temporary.replace(kept)
    return people


def held_folder(folder: Path, holds: list) -> Path:
    return folder / f"held-{VERSION}-{hashlib.sha256(json.dumps(holds).encode()).hexdigest()[:10]}"


def hold(folder: Path, holds: list) -> tuple[Path, list[dict]]:
    """What was tapped in somebody's hand, each cut out as a piece of its own (`held0.png`...), and the layer it was in with
    what was behind it filled in. Kept beside the layers. Raises when nothing is to be told apart there."""
    import cv2
    from PIL import Image
    from app.services import click_select, local_fill
    from app.services.living_picture_service import edged
    place = held_folder(folder, holds)
    if (place / 'held.json').is_file():
        return place, json.loads((place / 'held.json').read_text())
    people = study(folder)
    picture, _ = whole(folder)
    height, width = picture.shape[:2]
    layers = {name: cv2.imread(str(folder / f'{name}.png'), cv2.IMREAD_UNCHANGED) for name in ('back', 'middle', 'front')}
    place.mkdir(parents=True, exist_ok=True)
    rgb, facts = picture[..., ::-1].copy(), []
    with tempfile.TemporaryDirectory() as raw:
        shot = Path(raw) / f'{folder.parent.name}.png'
        cv2.imwrite(str(shot), picture, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        for n, (x, y) in enumerate(holds):
            rough = cv2.resize(click_select.mask_at(shot, [{'x': x, 'y': y, 'keep': True}]).astype(np.float32), (width, height), interpolation=cv2.INTER_LINEAR) > 0.5
            count, labels = cv2.connectedComponents(rough.astype(np.uint8))
            here = labels[min(height - 1, int(y * height)), min(width - 1, int(x * width))]
            rough = labels == here if here else rough
            if not 0.00005 < rough.mean() < 0.08:
                raise ValueError(NOTHING_HELD)
            cut = edged(rgb, rough)
            rows, columns = np.nonzero(cut > 0.5)
            arms = [(float(np.hypot(columns - arm[1][0], rows - arm[1][1]).min()), who, side) for who, person in enumerate(people) for side, arm in enumerate(person['arms']) if arm]
            if not len(rows) or not arms:
                raise ValueError(NOTHING_HELD if not len(rows) else NOBODY)
            _, who, side = min(arms)
            pivot, wrist = people[who]['arms'][side]
            away = np.hypot(columns - wrist[0], rows - wrist[1])
            tip = (float(np.median(columns[away > np.percentile(away, 97)])), float(np.median(rows[away > np.percentile(away, 97)])))
            name = next(name for name in ('front', 'middle', 'back') if name == 'back' or (layers[name][..., 3][cut > 0.5] > 127).mean() > 0.5)
            layer = layers[name]
            # Struck: there is more of them, a drum, all round its far end.
            ys, xs = np.ogrid[:height, :width]
            unit = max(height, width) / 1920
            out = np.hypot(xs - tip[0], ys - tip[1])
            around = (out < 34 * unit) & (cv2.dilate((cut > 0.02).astype(np.uint8), np.ones((9, 9), np.uint8)) == 0)
            strikes = bool(name == 'front' and around.any() and (layer[..., 3][around] > 127).mean() > 0.75)
            if strikes:  # Its own middle, where the light comes from.
                ends = (cut > 0.5) & (out < 24 * unit)
                tip = (float(np.nonzero(ends)[1].mean()), float(np.nonzero(ends)[0].mean())) if ends.any() else tip
            piece = np.dstack([picture, (np.clip(cut, 0, 1) * 255 + 0.5).astype(np.uint8)])
            cv2.imwrite(str(place / f'held{n}.png'), piece, [cv2.IMWRITE_PNG_COMPRESSION, 2])
            hole = cv2.dilate((cut > 0.02).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * round(4 * unit) + 1,) * 2))
            x0, x1, y0, y1 = (max(0, columns.min() - 260), min(width, columns.max() + 260), max(0, rows.min() - 260), min(height, rows.max() + 260))
            filled = np.asarray(local_fill.fill(Image.fromarray(picture[y0:y1, x0:x1, ::-1]), Image.fromarray(hole[y0:y1, x0:x1] * 255)).convert('RGB'))[..., ::-1]
            soft = cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 1.2)[y0:y1, x0:x1, None]
            # Where it stuck out past the person there is nothing of them behind it.
            if name != 'back':
                disk = lambda radius: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * max(1, round(radius * unit)) + 1,) * 2)
                bare = np.where(cut > 0.02, 0, layer[..., 3]).astype(np.uint8)[y0:y1, x0:x1]
                solid = cv2.morphologyEx(cv2.morphologyEx(bare, cv2.MORPH_OPEN, disk(9)), cv2.MORPH_CLOSE, disk(26))  # Without the thin rim that was round it.
                beside = cv2.dilate((cut > 0.02).astype(np.uint8), disk(14))[y0:y1, x0:x1] > 0
                layer[y0:y1, x0:x1, 3] = np.where(beside, np.where(cut[y0:y1, x0:x1] > 0.02, solid, np.minimum(layer[y0:y1, x0:x1, 3], solid)), layer[y0:y1, x0:x1, 3])
            layer[y0:y1, x0:x1, :3] = (layer[y0:y1, x0:x1, :3] * (1 - soft) + filled * soft + 0.5).astype(np.uint8)
            picture = picture.copy()
            picture[y0:y1, x0:x1] = (picture[y0:y1, x0:x1] * (1 - soft) + filled * soft + 0.5).astype(np.uint8)
            facts.append({'person': who, 'side': side, 'layer': ('back', 'middle', 'front').index(name), 'strikes': strikes, 'tip': tip})
    for name in {('back', 'middle', 'front')[fact['layer']] for fact in facts}:
        cv2.imwrite(str(place / f'{name}.png'), layers[name], [cv2.IMWRITE_PNG_COMPRESSION, 2])
    (place / 'held.json').write_text(json.dumps(facts))
    return place, facts


def steady_beats(beats: list[float], seconds: float) -> np.ndarray:
    """The beats, carried on before the first and after the last, so there is always one before and one after."""
    beats = sorted(set(round(float(beat), 3) for beat in beats))
    each = float(np.clip(np.median(np.diff(beats)), 0.3, 1.2)) if len(beats) > 1 else BEAT
    beats = beats or [0.0]
    before = np.arange(beats[0] - each, -3 * each, -each)[::-1]
    return np.concatenate([before, beats, np.arange(beats[-1] + each, seconds + 3 * each, each)])


def _ease(value, start: float, end: float):
    t = np.clip((value - start) / (end - start), 0, 1)
    return t * t * (3 - 2 * t)


def struck(since: np.ndarray) -> np.ndarray:
    """A blow: there at once, then it dies away."""
    return np.exp(-since * 7) * (1 - np.exp(-since * 60))


def blinks(times: np.ndarray, who: int) -> np.ndarray:
    """How far their eyes are closed, 0 to 1: about every three seconds, sometimes twice, nobody at the same moment."""
    dice = np.random.default_rng(7 + 31 * who)
    out, at = np.zeros_like(times), 0.6 + 2.2 * dice.random()
    while at < times[-1] + 1:
        for again in ((0.0, 0.3) if dice.random() < 0.2 else (0.0,)):
            out = np.maximum(out, _ease(1 - np.abs(times - at - again) / 0.11, 0, 1))
        at += 2.0 + 2.6 * dice.random()
    return out


def plan(people: list[dict], held: list[dict], style: str, amount: float, beats: list[float], count: int, fps: float, light: bool) -> tuple[np.ndarray, np.ndarray]:
    """How everyone moves: (frames, people, DRIVE) of bounce (pixels down at the head), lean, nod, left arm, right arm
    (radians, clockwise as seen), breath (pixels), closed eyes and how strong the wind in their hair and cloth is; and
    (frames, 4): how long ago the last three hits were, and the newest one's strength."""
    times = np.arange(count) / fps
    marks = steady_beats(beats, count / fps)
    at = np.clip(np.searchsorted(marks, times + 1e-6, 'right') - 1, 0, len(marks) - 2)
    since, each = times - marks[at], np.diff(marks)[at]
    part = np.clip(since / each, 0, 1)
    # Even and odd beats are counted from the first of the song's own, so the sway never jumps.
    number = at - int(np.searchsorted(marks, (sorted(beats) or [0.0])[0] - 1e-6))
    swing = number + part
    raised = np.sin(np.pi * np.clip((part - 0.35) / 0.65, 0, 1)) ** 1.5  # Up before each beat, down on it.
    out = np.zeros((count, len(people), DRIVE), np.float32)
    leaning = np.sign(sum(person['neck'][0] - person['foot'][0] for person in people)) or 1.0
    for n, person in enumerate(people):
        tall, own = person['tall'], n * 1.7
        alone = person['neck'][0] - person['foot'][0]
        side = float(np.sign(alone)) if abs(alone) > 0.18 * tall else float(leaning)
        lift = [-float(np.sign(arm[1][0] - arm[0][0]) or 1.0) if arm else 0.0 for arm in person['arms']]  # The way that brings the hand up.
        out[:, n, 5] = 0.0032 * tall * np.sin(2 * np.pi * times / 3.8 + own)
        out[:, n, 6] = blinks(times, n) if person.get('eyes') else 0
        out[:, n, 7] = 1.0
        if style == 'gentle':
            out[:, n, 1] = 0.0035 * np.sin(2 * np.pi * 0.14 * times + own)
            out[:, n, 2] = 0.014 * np.sin(2 * np.pi * 0.17 * times + 1.3 * own)
            arms = [0.006 * np.sin(2 * np.pi * 0.15 * times + own + k) for k in (0.0, 2.0)]
        elif style == 'beat':
            turn = np.pi * swing + (np.pi if n % 2 else 0)
            out[:, n, 0] = 0.0065 * tall * (1 + np.cos(2 * np.pi * part)) / 2  # Down on the beat and up between, never a jolt.
            out[:, n, 1] = 0.006 * np.sin(turn)
            out[:, n, 2] = 0.024 * np.sin(turn + 0.5)
            arms = [0.016 * raised * way for way in lift]
        else:
            step = np.maximum(0, swing - 0.05 * (n % 3))
            pair = (step % 2) / 2
            heave = _ease(pair, 0, 0.30) * (1 - _ease(pair, 0.5, 0.98))  # A hard pull on one beat, held, a breath on the next.
            out[:, n, 1] = side * 0.026 * heave
            out[:, n, 2] = side * 0.022 * heave + 0.006 * np.sin(2 * np.pi * 0.3 * times + own)
            out[:, n, 0] = 0.005 * tall * heave
            arms = [np.zeros(count), np.zeros(count)]
        for k, turn in enumerate(arms):
            out[:, n, 3 + k] = turn
    for piece in held:
        person, k = people[piece['person']], piece['side']
        elbow = person['arms'][k][0]
        up = -float(np.sign(piece['tip'][0] - elbow[0]) or 1.0)
        if style == 'beat':
            out[:, piece['person'], 3 + k] = up * (0.110 * raised if piece['strikes'] else 0.20 * (raised - 0.5))
    out[..., :6] *= amount
    hits = np.full((count, RINGS + 1), 99.0, np.float32)
    hits[:, RINGS] = 0
    if light and style == 'beat':
        lit = []
        for mark in marks:
            if not lit or mark - lit[-1] >= SLOWEST_FLASH:
                lit.append(mark)
        ages = times[:, None] - np.asarray(lit)[None]
        ages = np.sort(np.where(ages < 0, 99.0, ages), axis=1)[:, :RINGS]
        hits[:, :ages.shape[1]] = ages
        hits[:, RINGS] = struck(ages[:, 0])
    return out, hits


def record(people: list[dict], held: list[dict], drives: np.ndarray, hits: np.ndarray, fps: float) -> bytes:
    """What living_render reads (act.f32): sixteen numbers, each person, each thing held, then every frame's drives and hits."""
    source = next((piece['tip'] for piece in held if piece['strikes']), None)
    lit = source is not None and bool((hits[:, RINGS] > 0).any())
    head = np.zeros(16, np.float32)
    head[:9] = len(people), len(drives), fps, len(held), float(lit), *(source or (0, 0)), 1.0, 0.0
    who = np.zeros((len(people), PERSON), np.float32)
    for row, person in zip(who, people):
        row[:12] = *person['foot'], *person['root'], *person['neck'], *person['head'], person['far'], person['tall'], person['cloth'], float(person['front'])
        for k, arm in enumerate(person['arms']):
            if arm:
                row[12 + 4 * k:16 + 4 * k] = *arm[0], *arm[1]
                row[20 + k] = 1
        for k, eye in enumerate(person.get('eyes') or []):
            row[24 + 5 * k:29 + 5 * k] = eye
        row[22] = float(bool(person.get('eyes')))
    things = np.zeros((len(held), HELD), np.float32)
    for row, piece in zip(things, held):
        row[:5] = piece['person'], piece['side'], piece['layer'], float(piece['strikes']), 0
        row[5:7] = piece['tip']
    return b''.join(part.astype('<f4').tobytes() for part in (head, who, things, np.concatenate([drives.reshape(len(drives), -1), hits], axis=1)))


def checked(act: object) -> dict | None:
    """The `act` of a living link as it is used, or None. Raises when it is not one."""
    if not act:
        return None
    try:
        style, amount = str(act['style']), round(float(act.get('amount') or 1), 2)  # type: ignore[index,attr-defined]
        beats = [round(float(beat), 3) for beat in act.get('beats') or []]  # type: ignore[attr-defined]
        holds = [[round(float(x), 3), round(float(y), 3)] for x, y in act.get('holds') or []]  # type: ignore[attr-defined]
        light = bool(act.get('light'))  # type: ignore[attr-defined]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError('Choose how the people move.') from exc
    if style not in STYLES or not AMOUNT[0] <= amount <= AMOUNT[1] or len(beats) > MOST_BEATS or len(holds) > MOST_HELD or any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in holds):
        raise ValueError('Choose how the people move.')
    return {'style': style, 'amount': amount, 'beats': [] if style == 'gentle' else beats, 'holds': sorted(holds), 'light': light and bool(holds) and style == 'beat'}


def prepared(folder: Path, act: str, count: int, fps: float) -> tuple[bytes, Path | None]:
    """What living_render needs for `act` (checked, as JSON): its numbers, and the folder with what they hold."""
    asked = json.loads(act)
    people = study(folder)
    if not people:
        raise ValueError(NOBODY)
    place, held = hold(folder, asked['holds']) if asked['holds'] else (None, [])
    drives, hits = plan(people, held, asked['style'], asked['amount'], asked['beats'], count, fps, asked['light'])
    return record(people, held, drives, hits, fps), place
