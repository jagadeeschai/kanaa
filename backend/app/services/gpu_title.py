"""Plan native title surfaces from one shaped glyph texture. Only geometry and timing are sampled here."""
import math

from PIL import Image
import numpy as np
from app.services import title3d
from app.services.animation import PICTURE_PRESETS
from app.services.title3d_render import alpha_box, trick_bounds
from app.services.title_material import MATERIALS, sweep_at

REVEALS = ('ink-reveal', 'smoke-reveal', 'ember-reveal')


def uses_surface(text):
    return bool(text.depth and text.depth.material or
                any(move and move.preset in REVEALS for move in (text.enter, text.exit)))


def supported(text):
    """Whether the engine draws this 3D title itself: depth, tilt, pins, glints, the cinema moves (rise-behind,
    push-through) and the material reveals. Letter tricks and fly-throughs still come as title3d_render's pictures."""
    return (not text.graphic and
            all(not move or move.preset not in (PICTURE_PRESETS - set(REVEALS)) | {'fly-reveal', 'fly-through-3d'}
                for move in (text.enter, text.exit)))


def reveal_at(text, local):
    excess = max(1, sum(move.duration for move in (text.enter, text.exit) if move) / text.length)
    for move, elapsed in ((text.enter, local), (text.exit, text.length - local)):
        if move and move.preset in REVEALS and elapsed < move.duration / excess:
            return [1 + REVEALS.index(move.preset), max(0, elapsed * excess / move.duration)]
    return [0, 1]


def surface(text, image, fmt, frames, pin_at):
    from app.services.timeline_schema import value_at
    with Image.open(image) as picture:
        box = alpha_box(np.asarray(picture.convert('RGBA').getchannel('A')))
    width, height = size = (fmt.width, fmt.height)
    normal = box or (0, 0, 1, 1)
    letters = [v * size[i % 2] for i, v in enumerate(normal)]
    bounds = trick_bounds(text, letters, size)
    depth = text.depth
    shares = list(reversed(title3d.layers(depth, height)))
    material = depth.material if depth else None
    states = []
    for n in range(frames):
        local = n / fmt.fps
        pose, look = title3d.pose_at(text, local)
        pin = pin_at(text.start + local) if pin_at else None
        opacity = look['opacity'] * value_at(text.transform, 'opacity', local)
        if pin and text.pin and text.pin.region:
            opacity *= title3d.pin_fade(pin, pose['cx'] * width, pose['cy'] * height)
        corners = [title3d.corners(pose, bounds, size, share, depth.amount if depth else 0, pin,
                                   depth.angle if depth else title3d.DEFAULT_DEPTH_ANGLE) for share in shares]
        states.append({'corners': corners, 'alpha': opacity, 'blur': look['blur'] * height,
                       'sweep': sweep_at(text, local), 'reveal': reveal_at(text, local),
                       'glint': (.25 + .75 * math.sin(local * 2.4) ** 4) if text.glint else 0})
    colour = depth.color if depth else '#000000'
    return {'letters': letters, 'bounds': bounds, 'material': MATERIALS.index(material)+1 if material else 0,
            'bevel': depth.bevel if depth else 0, 'shine': depth.shine if depth else 0,
            'colour': [int(colour[i:i+2], 16)/255 for i in (1, 3, 5)],
            'shades': [title3d.layer_shade(depth, share) if depth else 1 for share in shares], 'states': states}
