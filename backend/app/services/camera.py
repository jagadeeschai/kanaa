"""A camera over the whole picture, made into each item's own moves (bake), so every renderer shows it the same way.

The timeline's camera pans (x, y), pushes in (zoom) and has a focus. Each picture and text layer sits at a depth: 1 is
the main plane, 2 twice as far (it moves half as much), 0.5 nearer (it moves twice as much). That difference between
layers is parallax, and it is what makes a flat frame read as space. Picture layers away from the focus go soft, by
the camera's depth_blur.

bake() writes all of this into the items' x, y, scale and blur keys and drops the camera, so the preview
(camera.ts), the ffmpeg export and the GPU engine draw plain keyed items, and a short window of the timeline
(render_window) cuts the camera along with each item. Matches bakeCamera in frontend/src/timeline/camera.ts.
"""
from __future__ import annotations

import math

from app.services.timeline_schema import Keyframe, Timeline, Transform, value_at

DEPTHS = {'near': 0.6, 'main': 1.0, 'back': 2.0, 'far': 4.0}
BLUR_PER_STOP = 0.008  # Depth blur, a share of the frame height, for each doubling of distance from the focus.
SUBSTEP = 1.0  # Where an item's own moves and the camera's meet, a key at least this often (seconds).


def _camera_at(camera, name: str, t: float) -> float:
    return value_at(camera, name, t)


def moving(camera) -> bool:
    return camera is not None and (bool(camera.keyframes) or camera.x != 0 or camera.y != 0 or camera.zoom != 1 or camera.depth_blur > 0)


def _skip(layer, item) -> bool:
    """Items the camera leaves alone: sources (a reference line stays put), and titles that place themselves (pinned
    in a scene, keeping clear of faces, staying with someone)."""
    if layer.kind == 'text':
        if item.graphic is not None and item.graphic.kind == 'source':
            return True
        return bool(item.pin or item.keep_clear or item.stay_with)
    return False


def _times(camera, transform: Transform, start: float, length: float) -> list[float]:
    """Item-local moments for the baked keys: its ends, the camera's keys and its own keys inside it, and where both
    move, one at least every SUBSTEP seconds (the product of two curves is no single ease)."""
    found = {0.0, round(length, 6)}
    for keys in camera.keyframes.values():
        found.update(round(key.t - start, 6) for key in keys if 0 < key.t - start < length)
    own = [key.t for name in ('x', 'y', 'scale') for key in transform.keyframes.get(name, [])]
    found.update(round(t, 6) for t in own if 0 < t < length)
    if own and camera.keyframes:
        pieces = math.ceil(length / SUBSTEP)
        found.update(round(length * n / pieces, 6) for n in range(1, pieces))
    return sorted(found)


DRIVEN_BY = {'x': ('x', 'zoom'), 'y': ('y', 'zoom'), 'scale': ('zoom',), 'blur': ('focus',)}


def _ease(camera, transform: Transform, start: float, t: float, prop: str) -> str:
    """The ease of baked `prop` from local `t` to its next key: that of the camera's move driving it there, else the
    item's own."""
    for name in DRIVEN_BY[prop]:
        keys = camera.keyframes.get(name) or []
        for a, b in zip(keys, keys[1:]):
            if a.t <= start + t < b.t and a.v != b.v:
                return a.ease
    keys = transform.keyframes.get(prop) or []
    for a, b in zip(keys, keys[1:]):
        if a.t <= t < b.t:
            return a.ease
    return 'linear'


def _cover(camera, layer) -> float:
    """How much bigger a full-frame picture at this depth is drawn, so a pan never shows its edge, nor a blur its soft
    rim (three of its widths)."""
    reach = max([abs(camera.x), abs(camera.y), *(abs(key.v) for name in ('x', 'y') for key in camera.keyframes.get(name, []))])
    focuses = [camera.focus, *(key.v for key in camera.keyframes.get('focus', []))]
    soft = max(_soft(camera, layer.depth, focus) for focus in focuses)
    return (1 + 2 * reach / layer.depth) * (1 + 6 * soft)


def _soft(camera, depth: float, focus: float) -> float:
    return min(0.1, camera.depth_blur * BLUR_PER_STOP * abs(math.log2(depth / focus)))


def _blur(camera, depth: float, t: float) -> float:
    return _soft(camera, depth, _camera_at(camera, 'focus', t))


def _bake_item(camera, layer, item) -> object:
    factor = 1 / layer.depth
    transform = item.transform
    start, length = item.start, item.length
    picture = layer.kind == 'video'
    cover = _cover(camera, layer) if picture else 1
    keys: dict[str, list[Keyframe]] = {name: [] for name in ('x', 'y', 'scale', 'blur')}
    for t in _times(camera, transform, start, length):
        at = start + t
        zoom = 1 + (_camera_at(camera, 'zoom', at) - 1) * factor
        pan_x, pan_y = _camera_at(camera, 'x', at) * factor, _camera_at(camera, 'y', at) * factor
        ease = lambda prop: _ease(camera, transform, start, t, prop)
        keys['x'].append(Keyframe(t=t, v=round(0.5 + (value_at(transform, 'x', t) - 0.5 - pan_x) * zoom, 6), ease=ease('x')))
        keys['y'].append(Keyframe(t=t, v=round(0.5 + (value_at(transform, 'y', t) - 0.5 - pan_y) * zoom, 6), ease=ease('y')))
        keys['scale'].append(Keyframe(t=t, v=round(value_at(transform, 'scale', t) * zoom * cover, 6), ease=ease('scale')))
        if picture:
            keys['blur'].append(Keyframe(t=t, v=round(max(value_at(transform, 'blur', t), _blur(camera, layer.depth, at)), 6), ease=ease('blur')))
    found = {name: values for name, values in keys.items() if values and any(key.v != values[0].v for key in values)}
    fixed = {name: values[0].v for name, values in keys.items() if values and name not in found}
    kept = {name: values for name, values in transform.keyframes.items() if name not in keys}
    moved = transform.model_copy(update={**fixed, 'keyframes': {**kept, **found}})
    return item.model_copy(update={'transform': moved})


def bake(timeline: Timeline) -> Timeline:
    """The timeline with its camera made into each item's moves, and no camera."""
    camera = timeline.camera
    if camera is None:
        return timeline
    if not moving(camera):
        return timeline.model_copy(update={'camera': None})
    layers = []
    for layer in timeline.layers:
        if layer.kind not in ('video', 'text') or layer.id.startswith('__'):
            layers.append(layer)
            continue
        items = [item if _skip(layer, item) else _bake_item(camera, layer, item) for item in layer.items]
        layers.append(layer.model_copy(update={'items': items}))
    return timeline.model_copy(update={'layers': layers, 'camera': None})


def preset(name: str, length: float, cuts: list[float] | None = None, depth_blur: float = 0.0) -> dict | None:
    """One-click camera moves over `length` seconds: a slow push in, a drift, or a drift that turns at each cut
    (cuts: main-track cut times, where a change of direction is hidden). None switches the camera off."""
    if name == 'off' or length <= 0:
        return None
    end = round(length, 6)
    if name == 'push':
        keys = {'zoom': [{'t': 0, 'v': 1, 'ease': 'easeInOut'}, {'t': end, 'v': 1.08, 'ease': 'linear'}]}
    elif name in ('left', 'right'):
        sign = -1 if name == 'left' else 1
        keys = {'x': [{'t': 0, 'v': -0.02 * sign, 'ease': 'easeInOut'}, {'t': end, 'v': 0.02 * sign, 'ease': 'linear'}],
                'zoom': [{'t': 0, 'v': 1.03, 'ease': 'linear'}, {'t': end, 'v': 1.03, 'ease': 'linear'}]}
    elif name == 'drift':
        marks = sorted({0.0, *(round(c, 6) for c in (cuts or []) if 2 < c < end - 2), end})
        # Back and forth, turning at each cut where the change of direction is out of sight; gently in and out too.
        x = [{'t': t, 'v': 0.015 * (-1 if n % 2 == 0 else 1), 'ease': 'easeInOut'} for n, t in enumerate(marks)]
        zoom = [{'t': t, 'v': 1.02 if n % 2 == 0 else 1.05, 'ease': 'easeInOut'} for n, t in enumerate(marks)]
        keys = {'x': x, 'zoom': zoom}
    else:
        raise ValueError('Choose push, left, right, drift or off.')
    return {'move': name, 'zoom': 1, 'x': 0, 'y': 0, 'focus': 1, 'depth_blur': depth_blur, 'keyframes': keys}
