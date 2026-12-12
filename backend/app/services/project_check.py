"""Project check: what a viewer would notice that the editor can miss, found before an export.

Every title and graphic is drawn once (the same libass and graphic pictures the export lays) and posed as the export
poses it at its middle moment: its full-frame picture scaled about the centre and laid with that centre at (x, y).
From those it finds words running off the frame, graphics and titles covering each other, words too small for a phone,
titles over the captions and words hard to read against the picture behind them; and from the clips, moments with no
picture at all and long stretches where nothing changes on a still. It changes nothing.

Limits: each item is judged at its middle moment, not through its whole entrance or keyframed path; the picture behind
a title is the main track's own frame (a clip's framing, overlays and effects are not drawn), so contrast is a guide.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image

from app.services.timeline_schema import Text, Timeline, value_at

QUARTER = 4          # Masks are compared at a quarter of the frame's size.
GAP = 0.1            # Seconds without any picture that count as a black gap.
STILL = 8.0          # Seconds of a still picture with nothing over it.
TOGETHER = 0.3       # Seconds two items must share before covering each other matters.
COVER = 0.05         # Share of the smaller item hidden by the other.
TOUCH = 0.005        # Titles: share of the smaller one touching the other, each grown by a little.
GROW = 0.006         # How much a title's letters grow for that, as a share of the frame's height.
BACKDROP = 0.5       # A picture covering this much of the frame is a backdrop (a full card), not compared.
OUTSIDE = 0.01       # Share of the frame's height letters may reach past an edge before it counts.
SMALL = 0.022        # Capital letters shorter than this share of the frame's height are hard to read on a phone.
CONTRAST = {'plain': 3.0, 'shadow': 1.8}  # WCAG contrast ratio below which words are hard to read.

_masks: dict[str, np.ndarray] = {}


def _key(item: Text, fmt) -> str:
    body = item.model_dump(mode='json', by_alias=True, exclude={'id', 'start'})
    return hashlib.sha1(json.dumps([body, fmt.width, fmt.height], sort_keys=True).encode()).hexdigest()


def _picture(item: Text, fmt) -> np.ndarray:
    """The item's alpha as the export draws it, at full size (cached by everything that changes it)."""
    key = _key(item, fmt)
    if key not in _masks:
        from app.services.timeline_service import render_text_image
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'item.png'
            render_text_image(item, fmt, target)
            with Image.open(target) as image:
                _masks[key] = np.asarray(image.convert('RGBA'))[..., 3].copy()
        if len(_masks) > 600:
            _masks.pop(next(iter(_masks)))
    return _masks[key]


def _capital(item: Text, fmt) -> float:
    """How tall the item's capital letters are drawn, in pixels before its scale: an H in its font and size."""
    probe = item.model_copy(update={'text': 'H', 'subtitle': None, 'style': 'plain', 'transform': item.transform.model_copy(update={'keyframes': {}}),
                                    'enter': None, 'exit': None, 'karaoke': None, 'depth': None})
    ys = np.nonzero(_picture(probe, fmt).max(axis=1) > 128)[0]
    return float(ys.max() - ys.min() + 1) if len(ys) else 0.0


def _shown_from(item: Text) -> float:
    """When anything of it is on screen: a graphic that builds step by step starts at its first step."""
    times = item.graphic.step_times if item.graphic else None
    return item.start + (times[0] if times else 0)


def _pose(item: Text):
    middle = item.length / 2
    transform = item.transform
    return value_at(transform, 'x', middle), value_at(transform, 'y', middle), value_at(transform, 'scale', middle)


def _placed(alpha: np.ndarray, item: Text, fmt) -> tuple[Optional[tuple[float, float, float, float]], np.ndarray]:
    """Where the letters land in the frame (x0, y0, x1, y1, pixels, may lie outside) and a quarter-size mask of them."""
    W, H = fmt.width, fmt.height
    x, y, scale = _pose(item)
    ys, xs = np.nonzero(alpha > 16)
    small = np.zeros((H // QUARTER, W // QUARTER), bool)
    if not len(xs):
        return None, small
    box = (x * W + (xs.min() - W / 2) * scale, y * H + (ys.min() - H / 2) * scale,
           x * W + (xs.max() + 1 - W / 2) * scale, y * H + (ys.max() + 1 - H / 2) * scale)
    size = (max(1, round(W * scale / QUARTER)), max(1, round(H * scale / QUARTER)))
    shrunk = np.asarray(Image.fromarray(alpha).resize(size, Image.BILINEAR)) > 16
    left, top = round((x * W - W * scale / 2) / QUARTER), round((y * H - H * scale / 2) / QUARTER)
    a0, b0 = max(0, top), max(0, left)
    a1, b1 = min(small.shape[0], top + size[1]), min(small.shape[1], left + size[0])
    if a1 > a0 and b1 > b0:
        small[a0:a1, b0:b1] = shrunk[a0 - top:a1 - top, b0 - left:b1 - left]
    return box, small


def _grown(mask: np.ndarray) -> np.ndarray:
    import cv2
    reach = max(1, round(GROW * mask.shape[0] * QUARTER / QUARTER))
    return cv2.dilate(mask.astype(np.uint8), np.ones((2 * reach + 1, 2 * reach + 1), np.uint8)) > 0


def _luminance(rgb) -> float:
    c = np.asarray(rgb, float) / 255
    c = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    return float(c @ [.2126, .7152, .0722])


def _hex(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _label(item: Text) -> str:
    if item.graphic:
        return f'{item.graphic.kind} graphic' + (f' “{item.text[:40]}”' if item.text and item.graphic.kind not in ('diagram', 'code', 'step-list') else '')
    return f'title “{item.text[:40]}”'


def check(timeline: Timeline, picture_at: Optional[Callable[[float], Optional[np.ndarray]]] = None,
          is_still: Optional[Callable[[int], bool]] = None) -> dict:
    """Issues, earliest first: {kind, start, end, item_id, layer, message}. `picture_at(t)` gives the main track's picture
    at timeline second t (RGB, any size) for contrast; `is_still(media_id)` says a clip is a photo, for still stretches."""
    fmt = timeline.format
    W, H = fmt.width, fmt.height
    end = timeline.duration
    issues: list[dict] = []

    def issue(kind, start, stop, message, item=None, layer=None):
        issues.append({'kind': kind, 'start': round(start, 2), 'end': round(stop, 2), 'item_id': item.id if item else None,
                       'layer': (layer.name or layer.id) if layer else None, 'message': message})

    videos = [layer for layer in timeline.layers if layer.kind == 'video' and not layer.hidden]
    clips = [clip for layer in videos for clip in layer.items if clip.enabled]
    spans = sorted((clip.start, clip.start + clip.length) for clip in clips)
    reached = 0.0
    for a, b in spans + [(end, end)]:
        if a - reached >= GAP:
            issue('gap', reached, a, f'No picture for {a - reached:.1f} s: the video is black here.')
        reached = max(reached, b)

    texts = [(layer, item) for layer in timeline.layers if layer.kind == 'text' and not layer.hidden for item in layer.items]
    captions = [caption for layer in timeline.layers if layer.kind == 'captions' and not layer.hidden for caption in layer.items]
    caption_layer = next((layer for layer in timeline.layers if layer.kind == 'captions' and not layer.hidden and layer.items), None)
    placed = []
    for layer, item in texts:
        alpha = _picture(item, fmt)
        box, mask = _placed(alpha, item, fmt)
        if box is None:
            continue
        placed.append((layer, item, box, mask))
        stop = item.start + item.length
        if mask.sum() > BACKDROP * (H // QUARTER) * (W // QUARTER):
            continue  # A backdrop (a full card's shade): not words, and not compared with others.
        margin = OUTSIDE * H
        sides = [side for side, out in (('top', -box[1]), ('bottom', box[3] - H), ('left', -box[0]), ('right', box[2] - W)) if out > margin]
        if sides:
            issue('off-frame', item.start, stop, f'The {_label(item)} runs off the {" and ".join(sides)} of the picture.', item, layer)
        if not item.graphic:
            capital = _capital(item, fmt) * _pose(item)[2]
            if 0 < capital < SMALL * H:
                issue('small', item.start, stop, f'The {_label(item)} is small to read on a phone: its capitals are {capital / H * 100:.1f}% of the picture\'s height ({SMALL * 100:.1f}% or more reads well).', item, layer)
        if caption_layer and not item.graphic and box[3] > H * .78 and caption_layer.position == 'bottom':
            spoken = [c for c in captions if c.start < stop and item.start < c.start + c.length_]
            if spoken:
                issue('captions', max(item.start, spoken[0].start), min(stop, spoken[-1].start + spoken[-1].length_),
                      f'The {_label(item)} sits where the captions show.', item, layer)
        if picture_at and not item.graphic and item.style in CONTRAST and not (item.knockout or item.fill or item.design):
            behind = picture_at(item.start + item.length / 2)
            if behind is not None:
                region = np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).resize((behind.shape[1], behind.shape[0])))
                if (region > 0).any():
                    under = _luminance(np.median(behind[region > 0], axis=0))
                    ink = _luminance(_hex(item.color))
                    ratio = (max(under, ink) + .05) / (min(under, ink) + .05)
                    if ratio < CONTRAST[item.style]:
                        issue('contrast', item.start, stop, f'The {_label(item)} is hard to read on the picture behind it (contrast {ratio:.1f}:1).', item, layer)

    frame = (H // QUARTER) * (W // QUARTER)
    for i, (layer_a, a, _, mask_a) in enumerate(placed):
        area_a = mask_a.sum()
        if not area_a or area_a > BACKDROP * frame:
            continue
        for layer_b, b, _, mask_b in placed[i + 1:]:
            together = min(a.start + a.length, b.start + b.length) - max(_shown_from(a), _shown_from(b))
            area_b = mask_b.sum()
            if together < TOGETHER or not area_b or area_b > BACKDROP * frame:
                continue
            if not a.graphic and not b.graphic:
                # Words against words: letters that touch already read as one jumble, so grow each a little first.
                shared = np.logical_and(_grown(mask_a), _grown(mask_b)).sum()
                limit = TOUCH * min(area_a, area_b)
            else:
                shared = np.logical_and(mask_a, mask_b).sum()
                limit = COVER * min(area_a, area_b)
            if shared > limit:
                start = max(_shown_from(a), _shown_from(b))
                issue('covers', start, start + together, f'The {_label(a)} and the {_label(b)} cover each other.', b, layer_b)

    if is_still:
        main = next((layer for layer in timeline.layers if layer.kind == 'video'), None)
        overlays = [clip for layer in videos if layer is not main for clip in layer.items if clip.enabled]
        busy = sorted([(item.start, item.start + item.length) for _, item, _, _ in placed] +
                      [(clip.start, clip.start + clip.length) for clip in overlays])
        for clip in (main.items if main and not main.hidden else []):
            if not clip.enabled or not is_still(clip.media_id) or clip.transform.keyframes:
                continue
            at, stop = clip.start, clip.start + clip.length
            for a, b in busy + [(stop, stop)]:
                if b <= at:
                    continue
                if min(a, stop) - at >= STILL:
                    issue('still', at, min(a, stop), f'Nothing changes for {min(a, stop) - at:.0f} s: a still picture with nothing over it.')
                at = max(at, b)
                if at >= stop:
                    break

    issues.sort(key=lambda found: (found['start'], found['kind']))
    counts: dict[str, int] = {}
    for found in issues:
        counts[found['kind']] = counts.get(found['kind'], 0) + 1
    return {'issues': issues, 'counts': counts, 'checked': {'titles_and_graphics': len(placed), 'seconds': round(end, 2)}}
