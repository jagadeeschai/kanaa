"""Graphics as parts: one state of an explainer graphic (a diagram, a code window) is a list of layers, each drawn at
rest and laid on with a strength, an offset and (for text being typed) a right edge it is cut at. The CPU picture
composites them (compose); the GPU engine gets each distinct layer once, drawn at twice the size, scaled down and
trimmed to a small sprite (sheet), and lays them per frame (gpu_render.swift, laidSprites). So the preview's pictures
and the export are built from the same layers, and the export draws no whole picture per state.

A part is (key, paint, strength, dx, dy) or (key, paint, strength, dx, dy, clip): `key` names what paint draws (two
parts with one key draw the same pixels), paint(layer) draws into a clear layer the size of the frame, dx and dy move
it (pixels), and clip keeps only what lies left of that x (pixels, before the move). A clip may also be
('rect', x0, y0, x1, y1): only what lies inside; ('soft', edge, soft): written on up to `edge` with a soft edge
(board_graphics.write_mask); or ('sweep', cx, cy, start, span): only what lies within `span` degrees clockwise of
`start` about (cx, cy), as Pillow's pieslice measures angles; or ('scaled', k, tx, ty): enlarged by k and moved, edge
coordinates (a pixel i spans i to i + 1) going to k·e + t (a map's land drawn at a nearby zoom). All in pixels before
the move."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from app.services.timeline_schema import Format


def compose(parts, size) -> Image.Image:
    """The CPU picture: every part drawn and laid on in order."""
    image = Image.new('RGBA', size, (0, 0, 0, 0))
    drawn = {}
    for key, paint, strength, dx, dy, *rest in parts:
        if strength <= 0.001:
            continue
        if key not in drawn:
            layer = Image.new('RGBA', size)
            paint(layer)
            drawn[key] = layer
        layer = drawn[key]
        clip = rest[0] if rest and rest[0] is not None else None
        if isinstance(clip, tuple):
            layer = _clipped(layer, clip)
        elif clip is not None:
            layer = layer.crop((0, 0, max(0, min(size[0], round(clip))), size[1]))
        if strength < 1:
            layer = layer.copy()
            layer.putalpha(layer.getchannel('A').point(lambda v: round(v * strength)))
        dx, dy = round(dx), round(dy)
        sx, sy = max(0, -dx), max(0, -dy)
        if sx or sy:
            layer = layer.crop((sx, sy, layer.width, layer.height))
        image.alpha_composite(layer, (max(0, dx), max(0, dy)))
    return image


def _clipped(layer: Image.Image, clip: tuple) -> Image.Image:
    """A layer cut by a rect, soft or sweep clip (see the module's note), as the engine cuts it (laidSprites)."""
    kind, *values = clip
    width, height = layer.size
    if kind == 'rect':
        x0, y0, x1, y1 = (round(v) for v in values)
        keep = Image.new('L', layer.size, 0)
        if x1 > x0 and y1 > y0:
            keep.paste(255, (max(0, x0), max(0, y0), min(width, x1), min(height, y1)))
        factor = np.asarray(keep, np.float32) / 255
    elif kind == 'scaled':
        # As the engine does it: the layer at the finished frame's size (half this), enlarged there with bilinear
        # sampling, and each of its pixels made a 2×2 block again, so scaling the whole picture down returns it.
        k, tx, ty = values
        small = layer.convert('RGBa').resize((width // 2, height // 2), Image.Resampling.BOX)
        moved = small.transform(small.size, Image.Transform.AFFINE, (1 / k, 0, -tx / 2 / k, 0, 1 / k, -ty / 2 / k), Image.Resampling.BILINEAR)
        return moved.resize((width, height), Image.Resampling.NEAREST).convert('RGBA')
    elif kind == 'soft':
        edge, soft = values
        xs = np.arange(width, dtype=np.float32)
        factor = np.broadcast_to(np.clip((edge - xs) / max(1.0, soft), 0, 1)[None, :], (height, width))
    else:
        cx, cy, start, span = values
        ys, xs = np.mgrid[:height, :width].astype(np.float32)
        angle = np.degrees(np.arctan2(ys + .5 - cy, xs + .5 - cx))
        factor = (np.mod(angle - start, 360) <= span).astype(np.float32)
    layer = layer.copy()
    layer.putalpha(Image.fromarray((np.asarray(layer.getchannel('A'), np.float32) * factor).astype(np.uint8)))
    return layer


def _encoded(clip) -> list:
    """A clip for the engine, at the finished frame's size (the parts are drawn at twice it): [clip x, mode, a, b, c, d]."""
    if clip is None:
        return [-1]
    if not isinstance(clip, tuple):
        return [round(clip) / 2]
    kind, *values = clip
    if kind == 'rect':
        return [-1, 1] + [max(-1e5, min(1e5, v)) / 2 for v in values]
    if kind == 'soft':
        return [-1, 2, values[0] / 2, values[1] / 2, 0, 0]
    if kind == 'scaled':
        return [-1, 4, round(values[0], 6), round(values[1] / 2, 4), round(values[2] / 2, 4), 0]
    return [-1, 3, values[0] / 2, values[1] / 2, values[2], values[3]]


def smooth(parts, item, fmt: Format, progress: float, shadow: bool = True) -> Image.Image:
    """The CPU picture of one state from its parts, as chart_graphics._smooth draws a whole one: at twice the size,
    scaled down, with the clean style's shadow."""
    big = Format(width=fmt.width * 2, height=fmt.height * 2, fps=fmt.fps)
    image = compose(parts(item, big, progress), (big.width, big.height)).convert('RGBa').resize((fmt.width, fmt.height), Image.Resampling.BOX).convert('RGBA')
    if shadow and item.graphic and item.graphic.style == 'clean':
        from app.services.chart_graphics import shadowed
        image = shadowed(image, fmt)
    return image


def on_board(parts, style: str):
    """Parts drawn on a board (board_graphics): the geometry and every paint in handwriting and the board's inks."""
    from app.services.board_graphics import drawing_on_board

    def boarded(item, fmt, progress):
        with drawing_on_board(style):
            found = parts(item, fmt, progress)

        def wrap(paint):
            def painted(layer):
                with drawing_on_board(style):
                    paint(layer)
            return painted
        return [(key, wrap(paint), *rest) for key, paint, *rest in found]
    return boarded


def sheet(item, fmt: Format, fps: int, total: int, folder, prefix: str, parts, state_count, state_at, post=None) -> dict:
    """The GPU engine's graphic: `parts(item, fmt, progress)` for every state the item's frames show, each distinct
    part drawn once at twice the size and scaled down (as chart_graphics._smooth draws the whole picture), trimmed and
    saved; per state the parts as [sprite, strength, dx, dy, clip] in frame pixels (clip -1: none)."""
    count = state_count(item, fps)
    by_frame = [state_at(item, number / fps, fps) for number in range(total)]
    wanted = sorted(set(by_frame))
    big = Format(width=fmt.width * 2, height=fmt.height * 2, fps=fmt.fps)
    sprites, paths, origins, table = {}, [], [], []
    for state in wanted:
        laid = []
        for key, paint, strength, dx, dy, *rest in parts(item, big, state / max(1, count - 1)):
            if strength <= 0.001:
                continue
            if key not in sprites:
                layer = Image.new('RGBA', (big.width, big.height))
                paint(layer)
                box = layer.getbbox()
                if box is None:
                    sprites[key] = None
                else:
                    x0, y0 = box[0] // 2 * 2, box[1] // 2 * 2
                    x1, y1 = min(big.width, (box[2] + 1) // 2 * 2), min(big.height, (box[3] + 1) // 2 * 2)
                    small = layer.crop((x0, y0, x1, y1)).convert('RGBa').resize(((x1 - x0) // 2, (y1 - y0) // 2), Image.Resampling.BOX).convert('RGBA')
                    path = Path(folder) / f'{prefix}-sprite-{len(paths):03d}.png'
                    small.save(path, compress_level=1)
                    sprites[key] = len(paths)
                    paths.append(str(path))
                    origins.append([x0 / 2, y0 / 2])
            if sprites[key] is not None:
                clip = rest[0] if rest and rest[0] is not None else None
                laid.append([sprites[key], round(strength, 4), round(dx) / 2, round(dy) / 2, *_encoded(clip)])
        table.append(laid)
    return {'paths': paths, 'origins': origins, 'states': table, 'post': post, 'shown': [wanted.index(s) for s in by_frame]}


def board_post(item, fmt: Format, folder, prefix: str) -> dict:
    """A graphic on a board, for the engine: the chalk's fixed grain (board_graphics.lay) as a grey picture the ink is
    multiplied by, and the board itself, laid under the ink. Each made once per graphic, not per state."""
    from app.services.board_graphics import _grain, surface
    from app.services.chart_graphics import panel_box
    style = item.graphic.style
    found = {}
    if style == 'chalkboard':
        grain = _grain(fmt.width, fmt.height, 3)
        path = Path(folder) / f'{prefix}-chalk.png'
        Image.fromarray(np.where(grain > 0.18, 255, round(.62 * 255)).astype(np.uint8), 'L').save(path, compress_level=1)
        found['chalk'] = str(path)
    path = Path(folder) / f'{prefix}-board.png'
    surface(style, fmt.width, fmt.height, panel_box(item, fmt)).save(path, compress_level=1)
    found['board'] = str(path)
    return found


def post_for(graphic, fmt: Format):
    """What the engine lays over the whole graphic: the clean style's shadow, or neon's glow (explainer_graphics)."""
    if graphic.style == 'clean':
        return {'shadow': [max(1, fmt.height * .0018), max(2, fmt.height * .006)]}
    if graphic.style == 'neon':
        return {'glow': max(3, max(2, round(graphic.line_width * fmt.height)) * 1.6)}
    return None
