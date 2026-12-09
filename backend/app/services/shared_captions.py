"""Shared caption pictures as parts: the band and each word in each colour it shows (plain, highlighted) are drawn once
at twice the size, scaled down to small sprites, and laid per highlight state. The GPU engine lays the sprites itself
(gpu_render.swift, laidSprites); the preview's picture and the ffmpeg export compose the same sprites on the CPU, so
all three show the same pixels and the export draws no whole picture per state."""
from pathlib import Path

from app.services.gpu_documentary import caption


def _sprites(item, fmt, layer, lits):
    """The caption's sprites and, per lit word in `lits`, which of them it shows bottom to top: (sprites, states),
    each sprite (picture, (x, y)) at its place in the frame."""
    from PIL import Image, ImageDraw
    from app.services.chart_graphics import _font, least
    from app.services.timeline_schema import Format
    big = Format(width=fmt.width * 2, height=fmt.height * 2, fps=fmt.fps)
    draw = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    size = max(18, least(big), round(layer.size * big.height / 1080)); font = _font(item.text, size); space = draw.textlength(' ', font=font)
    lines = []; line = []; width = 0
    for index, word in enumerate(item.text.split()):
        length = draw.textlength(word, font=font)
        if line and width + space + length > big.width * .86: lines.append((line, width)); line = []; width = 0
        line.append((index, word, length)); width += length + (space if len(line) > 1 else 0)
    if line: lines.append((line, width))
    line_h = round(size * 1.5); height = len(lines) * line_h; anchor = {'top': .13, 'center': .5, 'bottom': .85}[layer.position]
    baseline = draw.textbbox((0, 0), item.text, font=font)[1]
    y = max(8, min(big.height - height - 8, round(big.height * anchor - height / 2))); pad = max(6, round(size * .3)); widest = max((width for _, width in lines), default=0)
    stroke = max(1, round(big.height * .001)) if layer.style == 'outline' else 0
    sprites, keys = [], {}

    def sprite(key, box, paint, under=None):
        # Drawn in a small canvas at an even place in the big frame, so its scaled-down pixels are those the whole
        # frame drawn and scaled down would have there.
        if key in keys: return keys[key]
        x0, y0 = max(0, int(box[0]) // 2 * 2 - 2), max(0, int(box[1]) // 2 * 2 - 2)
        x1, y1 = min(big.width, (int(box[2]) + 4) // 2 * 2), min(big.height, (int(box[3]) + 4) // 2 * 2)
        if x1 <= x0 or y1 <= y0: keys[key] = None; return None
        canvas = Image.new('RGBA', (x1 - x0, y1 - y0))
        if under is None:
            paint(ImageDraw.Draw(canvas), x0, y0)
            small = canvas.convert('RGBa').resize(((x1 - x0) // 2, (y1 - y0) // 2), Image.Resampling.BOX).convert('RGBA')
        else:
            small = _over_band(canvas, paint, under, x0, y0)
        keys[key] = len(sprites); sprites.append((small, (x0 // 2, y0 // 2)))
        return keys[key]
    band = under = None
    if layer.style == 'band':
        area = ((big.width - widest) / 2 - pad, y - pad, (big.width + widest) / 2 + pad, y + height + pad)
        under = lambda d, ox, oy: d.rounded_rectangle((area[0] - ox, area[1] - oy, area[2] - ox, area[3] - oy), radius=pad, fill=(17, 20, 25, 220))
        band = sprite('band', area, under)
    placed = []
    for words, width in lines:
        x = (big.width - width) / 2
        for index, word, length in words:
            at = (x - draw.textbbox((0, 0), word, font=font)[0], y - baseline)
            placed.append((index, word, at, draw.textbbox(at, word, font=font, stroke_width=stroke)))
            x += length + space
        y += line_h
    states = []
    for lit in lits:
        shown = [band] if band is not None else []
        for index, word, at, box in placed:
            colour = layer.highlight if index == lit and layer.highlight else layer.color
            shown.append(sprite((index, colour), box, lambda d, ox, oy, word=word, at=at, colour=colour: d.text(
                (at[0] - ox, at[1] - oy), word, font=font, fill=colour, stroke_width=stroke, stroke_fill='#15181f'), under))
        states.append([n for n in shown if n is not None])
    return sprites, states


def _over_band(canvas, paint, under, x0, y0):
    """A word that sits on the band, scaled down. Pillow draws text onto a see-through band by mixing straight colours
    (a little darker at the letters' edges than laying them over it), so the word is kept as the part of (band, then
    word, as Pillow draws them, scaled down) that is not band: what laid over the band sprite gives that picture."""
    import numpy as np
    from PIL import Image, ImageDraw
    both, band = canvas, canvas.copy()
    under(ImageDraw.Draw(both), x0, y0); paint(ImageDraw.Draw(both), x0, y0); under(ImageDraw.Draw(band), x0, y0)

    def premultiplied(image):
        small = image.convert('RGBa').resize((image.width // 2, image.height // 2), Image.Resampling.BOX).convert('RGBA')
        pixels = np.asarray(small, np.float64) / 255
        return np.concatenate([pixels[..., :3] * pixels[..., 3:], pixels[..., 3:]], axis=2)
    whole, below = premultiplied(both), premultiplied(band)
    alpha = np.clip((whole[..., 3:] - below[..., 3:]) / (1 - below[..., 3:]), 0, 1)  # Over: whole = own + (1 - own alpha) × band.
    colour = np.clip(whole[..., :3] - (1 - alpha) * below[..., :3], 0, None)
    colour = np.where(alpha > 0, colour / np.maximum(alpha, 1e-9), 0)
    return Image.fromarray(np.rint(np.concatenate([np.clip(colour, 0, 1), alpha], axis=2) * 255).astype(np.uint8), 'RGBA')


def _compose(sprites, state, size):
    from PIL import Image
    image = Image.new('RGBA', size)
    for n in state:
        image.alpha_composite(sprites[n][0], sprites[n][1])
    return image


def render_image(item, fmt, target, layer, lit):
    """One state's picture (the preview's and the CPU fallback's): the sprites composed as the engine lays them."""
    sprites, states = _sprites(item, fmt, layer, [lit])
    _compose(sprites, states[0], (fmt.width, fmt.height)).save(target)


def sheet(item, fmt, layer, lits, folder, name) -> dict:
    """The GPU engine's caption (gpu_documentary.caption): the sprites saved once, and per state [sprite, 1, 0, 0, -1]."""
    sprites, states = _sprites(item, fmt, layer, lits)
    paths = []
    for number, (picture, _) in enumerate(sprites):
        path = Path(folder) / f'{name}-sprite-{number:03d}.png'; picture.save(path, compress_level=1); paths.append(str(path))
    return {'paths': paths, 'origins': [list(at) for _, at in sprites], 'states': [[[n, 1, 0, 0, -1] for n in state] for state in states], 'post': None}


def pictures(plan, fmt, folder, name) -> list[str]:
    """The engine's sprites composed into a picture per state, for the ffmpeg export."""
    from PIL import Image
    sheet = plan['sprites']; loaded = []
    for path, at in zip(sheet['paths'], sheet['origins']):
        with Image.open(path) as picture: loaded.append((picture.convert('RGBA'), tuple(at)))
    paths = []
    for number, state in enumerate(sheet['states']):
        target = Path(folder) / f'{name}-{number}.png'
        _compose(loaded, [part[0] for part in state], (fmt.width, fmt.height)).save(target, compress_level=1); paths.append(str(target))
    return paths


def add(builder, layer, position, base):
    fps = builder.fmt.fps
    for number, item in enumerate(layer.items):
        name = f'caption-{position}-{number}'; plan = caption(item, layer, builder.fmt, builder.folder, name)
        paths = plan.get('paths') or pictures(plan, builder.fmt, builder.folder, name)
        listing = builder.folder / f'{name}.txt'; rows = []; shown = plan['shown']; begin = 0
        for at in range(1, len(shown) + 1):
            if at < len(shown) and shown[at] == shown[begin]: continue
            rows.extend([f"file '{Path(paths[shown[begin]]).name}'", f'option framerate {fps}', f'duration {(at - begin) / fps:.6f}']); begin = at
        rows.extend([f"file '{Path(paths[shown[-1]]).name}'", f'option framerate {fps}'])
        listing.write_text('\n'.join(rows) + '\n')
        index = builder.add_input('-f', 'concat', '-safe', '0', '-i', str(listing)); output = name.replace('-', '_')
        builder.graph.append(f'[{index}:v]fps={fps},format=gbrap,trim=end_frame={len(shown)},setpts=PTS-STARTPTS,settb=AVTB,tpad=start={round(item.start * fps)}:color=black@0[{output}_late]')
        builder.graph.append(f'[{base}][{output}_late]overlay=format=gbrp:eof_action=pass[{output}]'); base = output
    return base
