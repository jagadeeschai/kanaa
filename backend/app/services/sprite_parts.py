"""Graphics as parts: one state of an explainer graphic (a diagram, a code window) is a list of layers, each drawn at
rest and laid on with a strength, an offset and (for text being typed) a right edge it is cut at. The CPU picture
composites them (compose); the GPU engine gets each distinct layer once, drawn at twice the size, scaled down and
trimmed to a small sprite (sheet), and lays them per frame (gpu_render.swift, laidSprites). So the preview's pictures
and the export are built from the same layers, and the export draws no whole picture per state.

A part is (key, paint, strength, dx, dy) or (key, paint, strength, dx, dy, clip): `key` names what paint draws (two
parts with one key draw the same pixels), paint(layer) draws into a clear layer the size of the frame, dx and dy move
it (pixels), and clip keeps only what lies left of that x (pixels, before the move)."""
from __future__ import annotations

from pathlib import Path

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
        if clip is not None:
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
                laid.append([sprites[key], round(strength, 4), round(dx) / 2, round(dy) / 2, -1 if clip is None else round(clip) / 2])
        table.append(laid)
    return {'paths': paths, 'origins': origins, 'states': table, 'post': post, 'shown': [wanted.index(s) for s in by_frame]}


def post_for(graphic, fmt: Format):
    """What the engine lays over the whole graphic: the clean style's shadow, or neon's glow (explainer_graphics)."""
    if graphic.style == 'clean':
        return {'shadow': [max(1, fmt.height * .0018), max(2, fmt.height * .006)]}
    if graphic.style == 'neon':
        return {'glow': max(3, max(2, round(graphic.line_width * fmt.height)) * 1.6)}
    return None
