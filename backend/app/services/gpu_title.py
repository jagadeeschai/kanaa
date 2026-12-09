"""Plan native title surfaces from one shaped glyph texture. Only geometry and timing are sampled here.

The engine (drawTitle in native/gpu_render.swift) draws a 3D title as title3d_render.frame_at does, step for step:
the material, glint and surface reveal on the front face; then each letter moved, sized and faded about its middle
(the letter tricks, from title_letters' map); then the picture tricks (sideways streak, chromatic, prism and echo
copies, wipes, rise, line); then each depth layer warped by its corners, back to front, the sides coloured after the
tricks; the whole title blurred; and a fly-reveal's black matte with its letter window. The per-frame values are
sampled here with the same functions title3d_render uses, so the two agree.
"""
import math
from pathlib import Path

from PIL import Image
import numpy as np
from app.services import title3d
from app.services.animation import LETTER_PRESETS, LETTER_REST, letter_looks
from app.services.title3d_render import alpha_box, text_colour, trick_bounds
from app.services.title_material import MATERIALS, sweep_at

REVEALS = ('ink-reveal', 'smoke-reveal', 'ember-reveal')


def uses_surface(text):
    return bool(text.depth and text.depth.material or
                any(move and move.preset in REVEALS for move in (text.enter, text.exit)))


def supported(text):
    """Whether the engine draws this 3D title itself: depth, tilt, pins, glints, the cinema moves (rise-behind,
    push-through, fly-reveal, fly-through-3d), the material reveals and every letter and picture trick. A graphic's
    3D title still comes as title3d_render's pictures (its picture changes as the graphic plays)."""
    return not text.graphic


def reveal_at(text, local):
    excess = max(1, sum(move.duration for move in (text.enter, text.exit) if move) / text.length)
    for move, elapsed in ((text.enter, local), (text.exit, text.length - local)):
        if move and move.preset in REVEALS and elapsed < move.duration / excess:
            return [1 + REVEALS.index(move.preset), max(0, elapsed * excess / move.duration)]
    return [0, 1]


def picture_box(image):
    """alpha_box of a title picture on disk."""
    with Image.open(image) as picture:
        return alpha_box(np.asarray(picture.convert('RGBA').getchannel('A')))


def _lettered(text, fmt, folder, name):
    """The letter map (saved as a grey PNG, each pixel its letter's number) and each letter's box, as _drawer finds them."""
    if not any(move and move.preset in LETTER_PRESETS for move in (text.enter, text.exit)) or folder is None:
        return None
    from app.services.title_letters import letters_for
    labels, boxes = letters_for(text, fmt)
    if not boxes:
        return None
    path = Path(folder) / f'{name}-letters.png'
    Image.fromarray(labels, 'L').save(path, compress_level=1)
    return str(path), boxes


def trick_state(look, lh):
    """picture_tricks' values for the engine ([split px, trick, reveal, soft, rise, line, streak px]), or None when it
    leaves the picture as it is."""
    split, trick = look.get('split', 0), look.get('trick', 0)
    reveal, rise, line, streak = look.get('reveal', 1), look.get('rise', 1), look.get('line', -1), look.get('streak', 0)
    if not ((split > 0 and trick) or reveal < 1 or rise < 1 or line >= 0 or streak > 0):
        return None
    return [split * lh if trick else 0, trick if split > 0 else 0, reveal, look.get('soft', 0), rise, line, streak * lh]


def surface(text, box, fmt, frames, pin_at, folder=None, name='title'):
    """The engine's plan for a 3D title. `box`: the letters' box as shares of the picture (alpha_box), or a picture's path."""
    from app.services.timeline_schema import value_at
    from app.services.fly_reveal import state_at
    from app.services.title_letters import word_numbers
    if isinstance(box, (str, Path)):
        box = picture_box(box)
    width, height = size = (fmt.width, fmt.height)
    normal = box or (0, 0, 1, 1)
    letters = [v * size[i % 2] for i, v in enumerate(normal)]
    bounds = trick_bounds(text, letters, size)
    lw, lh = letters[2] - letters[0], letters[3] - letters[1]
    depth = text.depth
    shares = list(reversed(title3d.layers(depth, height)))
    material = depth.material if depth else None
    lettered = _lettered(text, fmt, folder, name) if box else None
    if lettered:
        middle, wide = (letters[0] + letters[2]) / 2, max(1.0, lw)
        us = [((b[0] + b[2]) / 2 - middle) / wide for b in lettered[1]]
        words, times = word_numbers(text), list(text.karaoke.words) if text.karaoke else None
    states = []
    for n in range(frames):
        local = n / fmt.fps
        pose, look = title3d.pose_at(text, local)
        pin = pin_at(text.start + local) if pin_at else None
        opacity = look['opacity'] * max(0.0, min(1.0, value_at(text.transform, 'opacity', local)))
        if pin and text.pin and text.pin.region:
            opacity *= title3d.pin_fade(pin, pose['cx'] * width, pose['cy'] * height)
        corners = [title3d.corners(pose, bounds, size, share, depth.amount if depth else 0, pin,
                                   depth.angle if depth else title3d.DEFAULT_DEPTH_ANGLE) for share in shares]
        state = {'corners': corners, 'alpha': opacity if box else 0, 'blur': look['blur'] * height,
                 'sweep': sweep_at(text, local), 'reveal': reveal_at(text, local),
                 'glint': (.25 + .75 * math.sin(local * 2.4) ** 4) if text.glint else 0}
        if lettered:
            looks = letter_looks(text.enter, text.exit, local, text.length, us, words, times)
            if any(one != LETTER_REST for one in looks):
                state['letters'] = [[one['dx'] * lw, one['dy'] * lh, one['scale'], one['opacity']] for one in looks]
        trick = trick_state(look, lh)
        if trick:
            state['trick'] = trick
        fly = state_at(text, local)
        if fly is not None:
            state['fly'] = list(fly)
        states.append(state)
    colour = depth.color if depth else '#000000'
    return {'letters': letters, 'bounds': bounds, 'material': MATERIALS.index(material)+1 if material else 0,
            'bevel': depth.bevel if depth else 0, 'shine': depth.shine if depth else 0,
            'colour': [int(colour[i:i+2], 16)/255 for i in (1, 3, 5)], 'line_colour': list(text_colour(text)),
            'labels': lettered[0] if lettered else None, 'boxes': [list(b) for b in lettered[1]] if lettered else None,
            'shades': [title3d.layer_shade(depth, share) if depth else 1 for share in shares], 'states': states}
