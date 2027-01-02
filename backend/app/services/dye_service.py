"""Clothes in another colour: tap a shirt, a sari or its border in a photo and choose a colour. The folds, the light and
the weave stay, and so do skin, jewellery and everything else. The picture is made once, as a new one, in native/dye_render.swift
(GPU only); the photo itself is never changed.

What was tapped is outlined by MobileSAM (click_select), from close by when somebody is small in the picture, and within
that only what has the cloth's own colour is dyed: an outline alone often takes the arms too. Skin is told apart by the
colour of the faces in the same picture. `everywhere` looks for the colour all over the people instead of in the tapped
piece only (a border and the small flowers on it), and is how the same clothes are found again in other pictures."""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from app.core.config import settings

SOURCE = Path(__file__).resolve().parents[2] / 'native' / 'dye_render.swift'
VERSION = 1
MOST_PARTS, MOST_TAPS, PREVIEW_SIDE = 6, 12, 1280
BRIGHT = np.array([.299, .587, .114], np.float32)
REACH = {'little': .20, 'some': .30, 'lots': .44}  # How far from the tapped colour still counts, its brightness left out.
LEAST = .15  # Of how much of somebody it covered in the picture that was tapped: with less it is not those clothes, only a stripe of that colour.
DARKEST = .17  # Of the cloth's usual brightness: darker than this is no fold of it.
ASTRAY = 1.6  # How many times REACH a hollow or a patch of sun in the cloth may be from its colour.
SUNLIT = .036  # How wide the lit edge of a sleeve can be, for somebody who would fill a square of side 1.
PLAN = ('mask', 'cloth', 'others', 'dye', 'mid', 'reach', 'everywhere')


def hue_of(colour: np.ndarray) -> np.ndarray:
    """Colours (0 to 1) without their brightness, as the shader sees them."""
    return (colour + .02) / ((colour @ BRIGHT)[..., None] + .02)


def apart(picture: np.ndarray, colour, turning: float = 1.5) -> np.ndarray:
    """How far each pixel is from a colour, as cloth: as `apart` in the shader. Deeper or paler counts little, another colour a lot."""
    u, v = hue_of(picture) - 1, hue_of(np.asarray(colour, np.float32)) - 1
    p, q = np.linalg.norm(u, axis=-1), float(np.linalg.norm(v))
    turn = np.arccos(np.clip((u @ v) / np.maximum(p * q, 1e-6), -1, 1))
    return np.hypot(.6 * (p - q), turning * np.minimum(p, q) * np.minimum(turn, 1.2))


def _step(x, low: float, high: float):
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def likeness(picture: np.ndarray, cloth, others, reach: float, mid: float | None = None) -> np.ndarray:
    """The shader's judgement of each pixel, as it is when looking all over somebody: `mid` is how bright the cloth is."""
    own = apart(picture, cloth)
    if mid:
        own = own + .5 * _step(np.abs(np.log2(np.maximum(picture @ BRIGHT, .004) / mid)), 1.2, 2.2)
    other = np.min([apart(picture, each, 3) for each in others], axis=0) if len(others) else np.full(own.shape, 9.0)
    return (1 - _step(own, .75 * reach, 1.25 * reach)) * _step((other - own) / (other + own + 1e-4), -.08, .12)


def colour_at(picture: np.ndarray, x: float, y: float, share: float = .006) -> list[float]:
    """The colour of the cloth round a tap: the middle one of a small patch, so a thread or a button says nothing."""
    height, width = picture.shape[:2]
    reach = max(2, round(share * max(width, height)))
    cx, cy = min(width - 1, int(x * width)), min(height - 1, int(y * height))
    patch = picture[max(0, cy - reach):cy + reach + 1, max(0, cx - reach):cx + reach + 1].reshape(-1, 3)
    order = np.argsort(patch @ BRIGHT)
    return [round(float(v), 4) for v in np.median(patch[order[len(order) // 4:max(len(order) // 4 + 1, 3 * len(order) // 4)]], axis=0)]


def skin_of(picture: np.ndarray, faces: list[list[float]]) -> list[list[float]]:
    """The colour of up to two faces' cheeks."""
    found = []
    for x, y, w, h in sorted(faces, key=lambda face: -face[2] * face[3])[:2]:
        height, width = picture.shape[:2]
        part = picture[int((y + .45 * h) * height):int((y + .75 * h) * height) + 1, int((x + .2 * w) * width):int((x + .8 * w) * width) + 1].reshape(-1, 3)
        if len(part):
            found.append([round(float(v), 4) for v in np.median(part, axis=0)])
    return found


def _close(x: float, y: float, figures: list[tuple], least: float = .7) -> tuple[float, float, float, float]:
    """The part of the picture to look at for a tap: round the person it is on, with room, or all of it when they are large."""
    on = [(w * h, (cx, cy, w, h)) for cx, cy, w, h in figures if cx <= x <= cx + w and cy <= y <= cy + h]
    if not on:
        return 0.0, 0.0, 1.0, 1.0
    left, top, w, h = min(on)[1]
    if max(w, h) > least:
        return 0.0, 0.0, 1.0, 1.0
    return max(0.0, left - .25 * w), max(0.0, top - .15 * h), min(1.0, left + 1.25 * w), min(1.0, top + 1.15 * h)


def _picked(path: Path, image, taps: list[dict], figures, size: tuple[int, int], folder: Path, like: np.ndarray | None = None) -> np.ndarray:
    """What the taps outline, as a mask of `size` (width, height). Each tap is asked about by itself: a shirt is often two pieces."""
    import cv2
    from app.services import click_select
    width, height = size
    found = np.zeros((height, width), bool)
    for tap in taps:
        x0, y0, x1, y1 = _close(tap['x'], tap['y'], figures)
        box = tuple(round(v) for v in (x0 * image.width, y0 * image.height, x1 * image.width, y1 * image.height))
        place = path
        if (x0, y0, x1, y1) != (0.0, 0.0, 1.0, 1.0):
            place = folder / f"{hashlib.sha1(repr(box).encode()).hexdigest()[:10]}.png"
            if not place.exists():
                image.crop(box).save(place)
        mask = click_select.mask_at(place, [{'x': (tap['x'] - x0) / (x1 - x0), 'y': (tap['y'] - y0) / (y1 - y0), 'keep': True}])
        left, top, right, bottom = (round(v) for v in (x0 * width, y0 * height, x1 * width, y1 * height))
        piece = cv2.resize(mask.astype(np.uint8), (right - left, bottom - top), interpolation=cv2.INTER_NEAREST) > 0
        if like is None or piece.any() and like[top:bottom, left:right][piece].mean() > .6:  # Given what the cloth looks like: only outlines that are mostly it.
            found[top:bottom, left:right] |= piece
    return found


def _looked(path: Path) -> dict:
    """What every step needs of a picture: itself at two sizes, its people and its faces."""
    from PIL import Image, ImageOps
    from app.services import living_picture_service
    from app.services.lamp_glow_service import faces_in
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert('RGB')
    scale = min(1.0, 1600 / max(image.size))
    small = np.asarray(image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS), np.float32) / 255
    figures = [(x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in living_picture_service.figures_in((small * 255).astype(np.uint8))]
    return {'path': path, 'image': image, 'small': small, 'figures': figures, 'faces': _faces_close(image, figures, faces_in(path))}


def _body_at(small: np.ndarray, cx: float, cy: float, side: float) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """People looked for from close by round a place (in pixels), wider and wider until all of them is in it. And the part looked at."""
    import cv2
    from app.services.time_freeze_service import find_people
    height, width = small.shape[:2]
    for _ in range(5):
        high, across = min(height, round(side)), min(width, round(side))
        left, top = int(min(max(0, cx - across / 2), width - across)), int(min(max(0, cy - high / 2), height - high))
        part = small[top:top + high, left:left + across]
        scale = 720 / max(part.shape[:2])
        seen = np.asarray(find_people((cv2.resize(part, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC).clip(0, 1)[..., ::-1] * 255).astype(np.uint8).copy()))
        seen = cv2.resize(seen.astype(np.float32), (across, high)) > .4
        if not ((top > 0 and seen[0].any()) or (top + high < height and seen[-1].any())):
            break
        side *= 1.6
    body = np.zeros((height, width), np.uint8)
    body[top:top + high, left:left + across] = seen
    return body, (left, top, across, high)


def _one_at(small: np.ndarray, x: float, y: float) -> np.ndarray | None:
    """The one small person at a place (shares of the picture), or nobody."""
    import cv2
    height, width = small.shape[:2]
    px, py = min(width - 1, int(x * width)), min(height - 1, int(y * height))
    bodies = cv2.connectedComponents(_body_at(small, px, py, max(height, width) / 8)[0])[1]
    return bodies == bodies[py, px] if bodies[py, px] else None


def _box_of(mask: np.ndarray) -> tuple[float, float, float, float]:
    down, across = np.nonzero(mask)
    height, width = mask.shape
    return across.min() / width, down.min() / height, (across.max() + 1 - across.min()) / width, (down.max() + 1 - down.min()) / height


def _faces_close(image, figures: list[tuple], faces: list) -> list:
    """Faces with those of small people, too few pixels for the finder in the whole picture: their skin and hair must be known."""
    from PIL import Image
    from app.services.lamp_glow_service import faces_in
    out = list(faces)
    for x, y, w, h in figures:
        if h > .6 or any(x <= fx + fw / 2 <= x + w and y <= fy + fh / 2 <= y + h for fx, fy, fw, fh in out):
            continue
        side = max(.45 * h * image.height, w * image.width) * 1.3  # Head and shoulders, with room.
        left, top = max(0, round((x + w / 2) * image.width - side / 2)), max(0, round(y * image.height - .15 * side))
        part = image.crop((left, top, min(image.width, round(left + side)), min(image.height, round(top + side))))
        with tempfile.TemporaryDirectory(prefix='dye-face-') as made:
            path, scale = Path(made) / 'part.png', 720 / max(part.size)
            part.resize((round(part.width * scale), round(part.height * scale)), Image.BICUBIC).save(path)
            found = [face for face in faces_in(path) if face[2] > .1]
        if found:
            fx, fy, fw, fh = max(found, key=lambda face: face[2] * face[3])[:4]
            out.append([(left + fx * part.width) / image.width, (top + fy * part.height) / image.height, fw * part.width / image.width, fh * part.height / image.height])
    return out


def _persons(looked: dict) -> list[np.ndarray]:
    """Everybody in the picture, one mask each, a little wider than their outline: small ones looked at from close by.
    Without a whole figure (feet, a hand), the separate pieces of what is a person."""
    import cv2
    from app.services.time_freeze_service import find_people
    small = looked['small']
    height, width = small.shape[:2]
    seen = lambda part: (lambda found: np.asarray(found).reshape(found.shape[:2]))(find_people((part[..., ::-1] * 255).astype(np.uint8).copy()))
    fit = lambda found, w, h: cv2.resize(found.astype(np.float32), (w, h)) if found.shape != (h, w) else found
    whole = fit(seen(small), width, height) > .4
    out, taken = [], np.zeros((height, width), bool)
    for figure in looked['figures']:
        x0, y0, x1, y1 = _close(figure[0] + figure[2] / 2, figure[1] + figure[3] / 2, [figure])
        left, top, right, bottom = (round(v) for v in (x0 * width, y0 * height, x1 * width, y1 * height))
        mask = np.zeros((height, width), bool)
        if (x0, y0, x1, y1) != (0.0, 0.0, 1.0, 1.0):
            part = small[top:bottom, left:right]
            scale = max(1.0, 640 / max(part.shape[:2]))
            mask[top:bottom, left:right] = fit(seen(cv2.resize(part, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC).clip(0, 1)), right - left, bottom - top) > .4
        else:
            mask = whole.copy()
        box = np.zeros((height, width), bool)
        l, t, w, h = figure
        box[max(0, round((t - .04 * h) * height)):round((t + 1.04 * h) * height) + 1, max(0, round((l - .06 * w) * width)):round((l + 1.06 * w) * width) + 1] = True
        out.append(mask & box)
        taken |= box
    count, pieces, facts, _ = cv2.connectedComponentsWithStats((whole & ~taken).astype(np.uint8))
    for k in range(1, count):
        if facts[k, 4] > .004 * width * height:
            out.append(pieces == k)
        elif facts[k, 4] > 60:  # A piece of somebody small: all of them, from close by.
            y, x = np.argwhere(pieces == k)[facts[k, 4] // 2]
            body = _one_at(small, (x + .5) / width, (y + .5) / height)
            if body is not None and not any((body & one).sum() > .5 * body.sum() for one in out):
                out.append(body)
    return [_wider(mask) for mask in out if mask.any()]


def _wider(mask: np.ndarray) -> np.ndarray:
    """A little past the outline, by how large they are, or a tiny figure gets a halo."""
    import cv2
    by = int(np.clip(round(.01 * float(mask.sum()) ** .5), 1, 4))
    return cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * by + 1,) * 2)) > 0


def _closed(like: np.ndarray) -> np.ndarray:
    """The cloth with its hollows and patches of sun, which hardly have its colour but have cloth all round them."""
    import cv2
    height, width = like.shape
    unit = max(1, round(max(height, width) * min(.02, .25 * float(like.mean()) ** .5)))
    edge = 2 * unit
    wide = cv2.copyMakeBorder(like.astype(np.uint8), edge, edge, edge, edge, cv2.BORDER_REPLICATE)  # Clothes go on past the edge of the picture.
    return cv2.morphologyEx(wide, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * unit + 1,) * 2))[edge:-edge, edge:-edge] > 0


def _middles(like: np.ndarray, most: int = 3) -> list[dict]:
    """Places well inside the cloth, as taps."""
    import cv2
    height, width = like.shape
    deep, out = cv2.distanceTransform(cv2.copyMakeBorder(like.astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.DIST_L2, 5)[1:-1, 1:-1], []
    for _ in range(most):
        y, x = np.unravel_index(int(np.argmax(deep)), deep.shape)
        if deep[y, x] < 3:
            break
        out.append({'x': (x + .5) / width, 'y': (y + .5) / height})
        cv2.circle(deep, (int(x), int(y)), round(2.5 * float(deep[y, x])), 0, -1)
    return out


def _small_ones(looked: dict, cloth: dict, skin) -> list[np.ndarray]:
    """People the finders passed over, looked for from close by wherever something has the colour of their clothes."""
    import cv2
    small = looked['small']
    height, width = small.shape[:2]
    like = (likeness(small, cloth['cloth'], [*skin, *cloth['others']][:8], REACH[cloth['much']], cloth['mid']) > .5).astype(np.uint8)
    count, pieces, facts, middles = cv2.connectedComponentsWithStats(cv2.morphologyEx(like, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)))
    out = []
    for k in sorted(range(1, count), key=lambda k: -facts[k, 4])[:6]:
        if facts[k, 4] < 20:
            break
        cx, cy = middles[k]
        body, _ = _body_at(small, cx, cy, max(120, 10 * facts[k, 4] ** .5))
        number, bodies = cv2.connectedComponents(body)
        on = bodies[(pieces == k) & (bodies > 0)]
        if len(on):
            out.append(_wider(bodies == np.bincount(on).argmax()))
    return out


def _jewels(like: np.ndarray, small: np.ndarray, skin) -> np.ndarray:
    """Small things of the cloth's colour with skin round them: a gold chain, an earring, a bangle."""
    import cv2
    out = np.zeros(like.shape, bool)
    if not len(skin):
        return out
    bare = np.min([apart(small, each, 3) for each in skin], axis=0) < .16
    count, pieces, facts, _ = cv2.connectedComponentsWithStats(like.astype(np.uint8), connectivity=8)
    most, near = .12 * max(facts[1:, 4], default=0), np.ones((7, 7), np.uint8)
    for k in range(1, count):
        x, y, w, h, area = facts[k]
        if area > most:
            continue
        part = (slice(max(0, y - 5), y + h + 5), slice(max(0, x - 5), x + w + 5))
        piece = pieces[part] == k
        ring = (cv2.dilate(piece.astype(np.uint8), near) > 0) & ~(cv2.dilate(piece.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
        if ring.any() and bare[part][ring].mean() > .3:
            out[part] |= cv2.dilate(piece.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return out


def _heads(looked: dict) -> np.ndarray:
    """Faces with their hair and the shade under the chin: no clothes, unless somebody taps there (a sari over the head)."""
    height, width = looked['small'].shape[:2]
    out = np.zeros((height, width), np.uint8)
    import cv2
    for x, y, w, h in looked['faces']:
        for down, across, tall in ((.02, .98, .78), (.50, .60, .64)):  # The hair, and the face with the shade under it.
            cv2.ellipse(out, (round((x + w / 2) * width), round((y + down * h) * height)), (round(across * w * width), round(tall * h * height)), 0, 0, 360, 1, -1)
    return out > 0


def whose(persons: list[np.ndarray], mask: np.ndarray) -> int | None:
    """Which of them has most of `mask`."""
    shares = [float((person & mask).sum()) for person in persons]
    return int(np.argmax(shares)) if shares and max(shares) > 0 else None


def _meet(looked: dict, places: list[tuple[float, float]]) -> None:
    """Whoever was tapped and passed over by the finders, looked for from close by, once."""
    for x, y in places:
        if any(l <= x <= l + w and t <= y <= t + h for l, t, w, h in looked['figures']) or (round(x, 2), round(y, 2)) in looked.setdefault('asked', set()):
            continue
        looked['asked'].add((round(x, 2), round(y, 2)))
        body = _one_at(looked['small'], x, y)
        if body is not None and _box_of(body)[3] < .7:
            looked['figures'].append(_box_of(body))
            looked['faces'] = _faces_close(looked['image'], looked['figures'][-1:], looked['faces'])


def planned(looked: dict, parts: list[dict], folder: Path) -> list[dict]:
    """Each part as the helper reads it, its mask written into `folder`. A part is {'taps': [{x, y, keep}], 'colour': '#rrggbb',
    'everywhere': bool, 'much': little/some/lots}, or 'cloth' (a colour to look for, everywhere) in the place of taps."""
    from PIL import Image
    import cv2
    small = looked['small']
    height, width = small.shape[:2]
    _meet(looked, [(tap['x'], tap['y']) for part in parts for tap in part.get('taps') or [] if tap.get('keep', True)])
    skin = skin_of(small, looked['faces'])
    out, persons = [], None
    cloths, wearers = [], []
    for part in parts[:MOST_PARTS]:
        first = next((tap for tap in part.get('taps') or [] if tap.get('keep', True)), None)
        cloths.append(part.get('cloth') or (colour_at(small, first['x'], first['y']) if first else None))
        on = [k for k, (x, y, w, h) in enumerate(looked['figures']) if first and x <= first['x'] <= x + w and y <= first['y'] <= y + h]
        wearers.append(part.get('who', on[0] if on else None))
    heads = _heads(looked)
    for number, part in enumerate(parts[:MOST_PARTS]):
        taps = part.get('taps') or []
        wanted, unwanted = [t for t in taps if t.get('keep', True)], [t for t in taps if not t.get('keep', True)]
        cloth = cloths[number]
        if cloth is None:
            continue
        everywhere = bool(part.get('everywhere')) or not wanted
        reach = REACH[part.get('much', 'some')]
        others = [*([float(v) for v in each] for each in part.get('others') or []), *skin, *(each for k, each in enumerate(cloths) if k != number and each and wearers[k] == wearers[number])]
        if everywhere:
            persons = _persons(looked) if persons is None else persons
            mask = np.zeros((height, width), bool)
            if wanted:  # On whoever was tapped, or on everybody when that was nobody.
                on = [person for person in persons if person[min(height - 1, int(wanted[0]['y'] * height)), min(width - 1, int(wanted[0]['x'] * width))]] or persons
                for person in on:
                    mask |= person
            elif part.get('area') is not None:
                mask |= part['area']
        else:
            mask = np.zeros((height, width), bool)
        mask |= _picked(looked['path'], looked['image'], wanted, looked['figures'], (width, height), folder) if wanted else False
        if unwanted:
            mask &= ~_picked(looked['path'], looked['image'], unwanted, looked['figures'], (width, height), folder)
        if not any(heads[min(height - 1, int(t['y'] * height)), min(width - 1, int(t['x'] * width))] for t in wanted):
            mask &= ~heads
        # A tapped colour close to skin (a tan shirt) would lose to it everywhere.
        others = [each for each in others if np.linalg.norm(hue_of(np.array(each, np.float32)) - hue_of(np.array(cloth, np.float32))) > .12][:8]
        mid = part.get('mid') or float(np.median((small @ BRIGHT)[likeness(small, cloth, others, reach) * mask > .5])) if (likeness(small, cloth, others, reach) * mask > .5).any() else .5
        mask &= small @ BRIGHT > mid * DARKEST  # No fold is as dark as the hair over it.
        like = likeness(small, cloth, others, reach, mid if everywhere else None) * mask
        if not (like > .5).any():
            continue
        file = folder / f'mask-{number}.png'
        sure = like > .5
        jewels = _jewels(sure, small, skin)
        mask, sure = mask & ~jewels, sure & ~jewels
        lies = _picked(looked['path'], looked['image'], wanted if not everywhere else _middles(sure), looked['figures'], (width, height), folder, sure)
        own = apart(small, cloth)
        nearer = own < np.min([apart(small, each, 3) for each in others], axis=0) if others else True  # Nothing that is rather skin, or another of the clothes.
        strength = np.linalg.norm(hue_of(small) - 1, axis=-1)  # Shade and sun make a cloth paler or a little deeper, never cream into mustard.
        nearer &= strength < 1.25 * float(np.linalg.norm(hue_of(np.array(cloth, np.float32)) - 1)) + .06
        sure = (_closed(sure) | lies) & nearer & (own < ASTRAY * reach) & mask | sure  # A red bangle on a cream sari is too far off.
        colour = part['colour'].lstrip('#')
        out.append({'mask': str(file), 'cloth': [float(v) for v in cloth], 'others': others, 'dye': [int(colour[k:k + 2], 16) / 255 for k in (0, 2, 4)],
                    'mid': round(max(.03, float(np.median((small @ BRIGHT)[like > .5]))), 4), 'reach': reach, 'everywhere': everywhere, 'share': round(float((like > .5).mean()), 5), 'part': number, 'like': like > .5, 'rather': ~np.broadcast_to(nearer, like.shape), 'where': [mask, np.zeros_like(mask), sure]})
    if out:
        whole = np.any([part['area'] for part in parts if part.get('area') is not None] or (_persons(looked) if persons is None else persons) or [heads], axis=0)
        _sunlit(out, small, whole & ~heads)
    soft = lambda of: (cv2.GaussianBlur(of.astype(np.float32), (0, 0), 1.0) * 255).astype(np.uint8)
    for made in out:
        Image.fromarray(np.dstack([soft(each) for each in made.pop('where')])).save(made['mask'])
    return out


def _sunlit(made: list[dict], small: np.ndarray, whole: np.ndarray) -> None:
    """Full sun takes the colour out of a cloth: the lit edge of a yellow sleeve looks like the cream sari, and that of a blue one like
    skin. So what is that bright along somebody's outline goes to whatever is nearest to it: this cloth, another, or their skin."""
    import cv2
    _, people, sizes, _ = cv2.connectedComponentsWithStats(whole.astype(np.uint8))
    reach = (SUNLIT * np.sqrt(sizes[:, 4].astype(np.float32)))[people]  # By how large each of them is in the picture.
    lit = whole & (small.max(axis=2) > .86) & (small[..., 0] >= small[..., 2])  # The sun is warm; a strip of sky beside a shoulder is not.
    far = lambda of: cv2.distanceTransform((~of).astype(np.uint8), cv2.DIST_L2, 5)
    out = cv2.copyMakeBorder((~whole).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT)  # The edge of the picture is no outline.
    lit &= far(out[1:-1, 1:-1] > 0) < reach
    bodies = []
    for each in made:  # Its large pieces: a butterfly has no edge in the sun.
        _, pieces, facts, _ = cv2.connectedComponentsWithStats((each['where'][2] & ~lit).astype(np.uint8))
        large = [k for k in range(1, len(facts)) if facts[k, 4] > .25 * facts[1:, 4].max()]
        bodies.append(far(np.isin(pieces, large)))
    for number, each in enumerate(made):
        # Whatever else of them is nearer has the sun on itself: an arm, another cloth, tapped or not. Not this cloth half in the sun.
        others = whole & ~lit & ~each['where'][2] & each.pop('rather') & (bodies[number] >= reach / 2)
        others = far(far(far(~others) > reach / 4) <= reach / 4)  # Nor the thin strip of ground or sky just outside their outline.
        astray = lit & (bodies[number] > others)
        for channel in (0, 2):
            each['where'][channel] &= ~astray
        edge = lit & (bodies[number] < reach) & (bodies[number] < others)
        if not edge.any():
            continue
        # And the strip between the lit edge and the cloth, half in the sun.
        edge |= whole & ~lit & (far(edge) < reach / 2) & (bodies[number] < reach / 2) & (bodies[number] < others)
        each['where'][1] |= edge
        for k, one in enumerate(made):
            if k != number:
                one['where'][0] &= ~edge
                one['where'][2] &= ~edge


def render(path: Path, parts: list[dict], target: Path, side: int | None = None, looked: dict | None = None) -> list[dict]:
    """The photo at `path` with its parts in their new colours, written to `target`. What was dyed, with its share of the picture."""
    from app.services.cutout_service import helper
    with tempfile.TemporaryDirectory(prefix='dye-') as made:
        folder = Path(made)
        plan = planned(looked or _looked(path), parts, folder)
        if not plan:
            raise ValueError('Nothing of that colour was found there. Tap the middle of the clothes.')
        (folder / 'plan.json').write_text(json.dumps({'parts': [{key: each[key] for key in PLAN} for each in plan]}))
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f'{target.stem}.making{target.suffix}')
        done = subprocess.run([str(helper(SOURCE)), str(path), str(temporary), str(folder / 'plan.json'), *([str(side)] if side else [])], capture_output=True, text=True, timeout=120)
        if done.returncode or not temporary.is_file():
            temporary.unlink(missing_ok=True)
            raise RuntimeError('The colour could not be changed in this picture.')
        temporary.replace(target)
    return plan


def clothes_of(looked: dict, parts: list[dict], plan: list[dict]) -> list[dict]:
    """What to look for in other pictures: each part's colour, how bright it is, how much of its wearer it covers, and which
    parts are worn together."""
    persons = _persons(looked)
    out = []
    for made in plan:
        who = whose(persons, made['like'])
        covers = float((persons[who] & made['like']).sum() / persons[who].sum()) if who is not None else 0.0
        part = parts[made['part']]
        out.append({'cloth': made['cloth'], 'others': made['others'], 'mid': made['mid'], 'colour': part['colour'], 'much': part.get('much', 'some'), 'who': who, 'covers': round(covers, 4)})
    return out


def _wearer(small: np.ndarray, persons: list[np.ndarray], worn: list[dict], skin, strong: int) -> tuple[np.ndarray, list[bool]] | None:
    """Who of them wears all this, or most of it, and which of it is to be seen."""
    best, most = None, 0.0
    for person in persons:
        size = max(1, int(person.sum()))
        found = [float(((likeness(small, each['cloth'], [*skin, *each['others']][:8], REACH[each['much']], each['mid']) > .5) & person).sum()) / size for each in worn]
        there = [share >= LEAST * each['covers'] for share, each in zip(found, worn)]
        score = sum(min(1.0, share / max(1e-4, each['covers'])) for share, each in zip(found, worn)) if there[strong] else 0.0
        if score > most:
            best, most = (person, there), score
    return best


def same_clothes(looked: dict, clothes: list[dict]) -> list[dict]:
    """The same clothes in another picture: parts for planned(), each to be looked for on the one person who wears them.
    What is worn together is found together, so a cream sari is not taken for somebody else's cream veshti."""
    small, persons = looked['small'], _persons(looked)
    skin = skin_of(small, looked['faces'])
    out, taken = [], np.zeros(small.shape[:2], bool)
    for who in dict.fromkeys(each['who'] for each in clothes):
        worn = [each for each in clothes if each['who'] == who]
        # The strongest colour says who it is; cream and grey are on everybody.
        strong = max(range(len(worn)), key=lambda k: float(np.linalg.norm(hue_of(np.array(worn[k]['cloth'], np.float32)) - 1)))
        free = lambda people: [each for each in people if (each & taken).sum() < .5 * each.sum()]
        best = _wearer(small, free(persons), worn, skin, strong) or _wearer(small, free(_small_ones(looked, worn[strong], skin)), worn, skin, strong)
        if best:
            person, there = best
            taken |= person
            looked['faces'] = _faces_close(looked['image'], [_box_of(person)], looked['faces'])
            out += [{key: each[key] for key in ('cloth', 'others', 'mid', 'colour', 'much', 'who')} | {'area': person} for each, here in zip(worn, there) if here]
    return out


def _folder() -> Path:
    return settings.data_dir / 'cache' / 'dyed'  # Redrawn when it is asked for again.


def token_of(photo: Path, asked: object) -> str:
    from app.services.asset_service import content_key
    return hashlib.sha256(f'{content_key(photo)}|{json.dumps(asked, sort_keys=True)}|{VERSION}'.encode()).hexdigest()[:20]


def made_path(token: str) -> Path:
    return _folder() / f'dyed-{token}.jpg'


def preview(photo: Path, parts: list[dict]) -> dict:
    """A small picture of the change, at once, and how much of the picture each part covers (0: nothing found there)."""
    token = token_of(photo, ['preview', parts])
    facts = made_path(token).with_suffix('.json')
    if not (facts.is_file() and made_path(token).is_file()):
        plan = render(photo, parts, made_path(token), PREVIEW_SIDE, _look_once(photo))
        facts.write_text(json.dumps({made['part']: made['share'] for made in plan}))
    shares = json.loads(facts.read_text())
    return {'token': token, 'shares': [shares.get(str(number), 0) for number in range(len(parts))]}


_last: dict[str, dict] = {}


def _look_once(photo: Path) -> dict:
    """The picture being worked on is looked at once, not at every tap."""
    from app.services.asset_service import content_key
    key = content_key(photo)
    found = _last.get(key)
    if found is None:
        found = _looked(photo)
        _last.clear()
        _last[key] = found
    return found


def make_all(photo: Path, parts: list[dict], others: dict[int, Path], progress=lambda _: None, should_cancel=lambda: False) -> dict:
    """The tapped photo and the same clothes in the others, whole size, none of them in the library yet. `found`: {media id: token}
    of the others that have them; `missed`: those that do not."""
    from app.services.job_service import JobCancelled
    looked = _look_once(photo)
    token = token_of(photo, parts)
    plan = render(photo, parts, made_path(token), looked=looked)
    clothes = clothes_of(looked, parts, plan)
    found, missed = {}, []
    for number, (media, path) in enumerate(others.items()):
        if should_cancel():
            raise JobCancelled()
        progress(round(100 * (number + 1) / (len(others) + 1)))
        its = token_of(path, clothes)
        if not made_path(its).is_file():
            there = _looked(path)
            same = same_clothes(there, clothes)
            if not same:
                missed.append(media)
                continue
            try:
                render(path, same, made_path(its), looked=there)
            except ValueError:
                missed.append(media)
                continue
        found[media] = its
    return {'token': token, 'found': found, 'missed': missed}


def keep(token: str) -> Path:
    """The made picture, in the library's own folder from now on."""
    import shutil
    target = settings.data_dir / 'media' / f'dyed-{token}.jpg'
    if not target.is_file():
        source = made_path(token)
        if not source.is_file():
            raise ValueError('This picture is not ready any more. Make it again.')
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.making.jpg')
        shutil.copyfile(source, temporary)
        temporary.replace(target)
    return target
