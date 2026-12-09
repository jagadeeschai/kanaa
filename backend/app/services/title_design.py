"""Laid-out titles: the words drawn by libass as every title is, then placed with bars or apart in the same picture.

`layout` decides where the words go and what is drawn behind them, once for both ways of drawing it: the CPU picture
(design_picture: the preview's /api/text-image, and the export's when the GPU engine is off) and the GPU engine's plan
(gpu_plan: the words as libass's masks and the backing as shapes the engine draws itself), so they cannot differ.
- gradient: a bar behind the words from the left edge, solid under them and fading out to the right.
- formal: a light bar across the whole frame with two fine rules, the words centred on it.
- overlap: the subtitle tucked over the end of the title, in its own colour.
- corners: the title in the top left corner and the subtitle in the bottom right.
- clouds, paper, torn, organic: drawn backings and flourishes (title_art.py).
Bars take `band_color` (black for a gradient, ivory for formal when none is chosen); the words are drawn plain on a bar.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from app.services.timeline_schema import Format, Text

ALPHA_EDGE = 8  # Out of 255: what counts as part of the letters when measuring them.
BAR_OPACITY = 0.85
GRADIENT_FADE = 0.3  # Of the frame width: how far past the words the gradient bar fades out.
FORMAL_COLOUR, FORMAL_RULE = '#f4ecdc', '#b08d57'
OVERLAP_TUCK = 0.22  # Of the title's height: how far the subtitle reaches back over the end of the title.
CORNER_MARGIN = 0.06  # Of the frame height, from the corners.


def _rgb(colour: str) -> list[int]:
    return [int(colour[at:at + 2], 16) for at in (1, 3, 5)]


def letters(item: Text, fmt: Format, plain: bool) -> np.ndarray:
    """The words alone as straight RGBA in 0..1, the frame's size, through the same libass path as any title."""
    from app.services.timeline_service import write_title
    from app.services.font_service import fonts_dir
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        write_title(folder / 'title.ass', item.model_copy(update={'design': None}), fmt, plain=plain)
        (folder / 'fonts').symlink_to(fonts_dir())
        result = subprocess.run([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=black@0:s={fmt.width}x{fmt.height}:r=30:d=0.5,format=rgba',
                                 '-vf', 'ass=filename=title.ass:shaping=complex:fontsdir=fonts:alpha=1', '-frames:v', '1', '-update', '1', 'out.png'],
                                cwd=folder, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError('Could not render the text on this timeline.')
        return np.asarray(Image.open(folder / 'out.png').convert('RGBA'), np.float32) / 255


def box_of(picture: np.ndarray) -> tuple[int, int, int, int] | None:
    """The letters' box (x0, y0, x1, y1), exclusive at the end, or None when nothing is drawn."""
    rows, cols = np.nonzero(picture[..., 3] * 255 > ALPHA_EDGE)
    return (int(cols.min()), int(rows.min()), int(cols.max()) + 1, int(rows.max()) + 1) if rows.size else None


def over(top: np.ndarray, under: np.ndarray) -> np.ndarray:
    """Straight RGBA `top` over `under`."""
    a, b = top[..., 3:4], under[..., 3:4]
    alpha = a + b * (1 - a)
    rgb = np.where(alpha > 1e-6, (top[..., :3] * a + under[..., :3] * b * (1 - a)) / np.maximum(alpha, 1e-6), 0)
    return np.concatenate([rgb, alpha], -1)


def moved(picture: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """The picture shifted by whole pixels, the uncovered part clear."""
    out = np.zeros_like(picture)
    height, width = picture.shape[:2]
    xs, ys = slice(max(0, dx), min(width, width + dx)), slice(max(0, dy), min(height, height + dy))
    out[ys, xs] = picture[max(0, -dy):height - max(0, dy), max(0, -dx):width - max(0, dx)]
    return out


class _Drawn:
    """A part's words as a picture (CPU): libass's letters through ffmpeg, as `letters` gives them."""
    def __init__(self, picture: np.ndarray):
        self.picture = picture

    def box(self):
        return box_of(self.picture)

    def moved(self, dx: int, dy: int) -> '_Drawn':
        return _Drawn(moved(self.picture, dx, dy))


class _Masks:
    """A part's words as libass's masks (ass_masks.masks), moved by whole pixels: the GPU engine lays them (assLaid)."""
    def __init__(self, found, size: tuple[int, int], dx: int = 0, dy: int = 0):
        self.found, self.size, self.dx, self.dy = found, size, dx, dy

    def box(self):
        """box_of the picture the masks make, measured from the masks' alpha alone (ass_masks.compose, only over the
        masks' own area): the same box as the CPU picture's, as the two are the same pixels."""
        from app.services import ass_masks
        width, height = self.size
        inside = [(m, c, x, y) for m, c, x, y in self.found if m.size]
        if not inside:
            return None
        x0, y0 = max(0, min(x for _, _, x, _ in inside)), max(0, min(y for _, _, _, y in inside))
        x1 = min(width, max(x + m.shape[1] for m, _, x, _ in inside))
        y1 = min(height, max(y + m.shape[0] for m, _, _, y in inside))
        if x0 >= x1 or y0 >= y1:
            return None
        alpha = ass_masks.compose([(m, (0, 0, 0, c[3]), x - x0, y - y0) for m, c, x, y in inside], (x1 - x0, y1 - y0))[..., 3]
        rows, cols = np.nonzero(alpha > ALPHA_EDGE)
        if not rows.size:
            return None
        return (x0 + int(cols.min()) + self.dx, y0 + int(rows.min()) + self.dy, x0 + int(cols.max()) + 1 + self.dx, y0 + int(rows.max()) + 1 + self.dy)

    def moved(self, dx: int, dy: int) -> '_Masks':
        return _Masks(self.found, self.size, self.dx + dx, self.dy + dy)

    def plan(self) -> list:
        return [(m, c, x + self.dx, y + self.dy) for m, c, x, y in self.found]


def letter_masks(item: Text, fmt: Format, plain: bool):
    """The words as libass's masks (ass_masks.masks) through the same script as `letters`; None without libass."""
    from app.services import ass_masks
    if not ass_masks.available():
        return None
    from app.services.timeline_service import write_title
    from app.services.font_service import fonts_dir
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'title.ass'
        write_title(script, item.model_copy(update={'design': None}), fmt, plain=plain)
        return ass_masks.masks(script.read_text(), fonts_dir(), (fmt.width, fmt.height))


def layout(item: Text, fmt: Format, words) -> tuple[list, list[dict]]:
    """Where a design puts its words and what it draws behind them: the word parts bottom to top (each from
    `words(item, plain)`, moved into place) and the backing as title_art's groups of shapes (empty when there is none).
    The CPU picture (design_picture) and the GPU engine's plan (gpu_plan) are both made from this."""
    width, height = fmt.width, fmt.height
    unit = width / 720
    pad = round(0.35 * max(20, item.size) * unit)
    if item.design in ('gradient', 'formal'):
        # A gradient bar runs from the left edge, so its words sit on the left; a formal bar's words are centred.
        drawn = words(item.model_copy(update={'align': 'left' if item.design == 'gradient' else 'center'}), True)
        box = drawn.box()
        if box is None:
            return [drawn], []
        top, bottom = max(0, box[1] - pad), min(height, box[3] + pad)
        if item.design == 'gradient':
            solid = min(width, box[2] + pad)
            colour = _rgb(item.band_color or '#000000')
            return [drawn], [{'scale': 1, 'parts': [{'kind': 'ramp', 'box': [0, top, width, bottom], 'colour': colour, 'opacity': BAR_OPACITY,
                                                     'solid': solid, 'fade': max(1.0, GRADIENT_FADE * width)}]}]
        rule = max(1, round(1.2 * unit))
        gap = max(2, round(0.18 * pad))
        xs = np.arange(width, dtype=np.float32) + 0.5
        inner = np.nonzero((xs > 0.06 * width) & (xs < 0.94 * width))[0]
        colour = _rgb(item.subtitle_color or FORMAL_RULE)
        parts = [{'kind': 'rect', 'box': [0, top, width, bottom], 'colour': _rgb(item.band_color or FORMAL_COLOUR), 'opacity': 0.94}]
        parts += [{'kind': 'rect', 'box': [int(inner[0]), y, int(inner[-1]) + 1, y + rule], 'colour': colour, 'opacity': 1.0} for y in (top + gap, bottom - gap - rule)]
        return [drawn], [{'scale': 1, 'parts': parts}]
    if item.design == 'overlap':
        title = words(item.model_copy(update={'subtitle': None}), False)
        if not item.subtitle:
            return [title], []
        sub = words(item.model_copy(update={'text': item.subtitle, 'subtitle': None, 'size': item.subtitle_size or round(max(20, item.size) * 0.55),
                                            'color': item.subtitle_color or item.color, 'spacing': item.subtitle_spacing}), False)
        a, b = title.box(), sub.box()
        if a is None or b is None:
            return [title, sub], []
        tall = a[3] - a[1]
        # The subtitle's left edge reaches back over the end of the title, its bottom a little below the title's.
        dx, dy = round(a[2] - OVERLAP_TUCK * tall - b[0]), round(a[3] + 0.12 * tall - b[3])
        # The pair's box, worked out before anything is moved, so neither part is cut at the frame's edge.
        left, right = min(a[0], b[0] + dx), max(a[2], b[2] + dx)
        # Keep the pair where the title alone would sit: centred, or against its side, and inside the frame.
        target = {'left': a[0], 'right': a[2] - (right - left), 'center': round((a[0] + a[2]) / 2 - (right - left) / 2)}[item.align]
        target = min(max(target, 0), max(0, width - (right - left)))
        shift = target - left
        return [title.moved(shift, 0), sub.moved(dx + shift, dy)], []
    if item.design == 'corners':
        margin = round(CORNER_MARGIN * height)
        title = words(item.model_copy(update={'subtitle': None, 'position': 'top', 'align': 'left'}), False)
        pictures = [(title, 'top left')]
        if item.subtitle:
            sub = words(item.model_copy(update={'text': item.subtitle, 'subtitle': None, 'position': 'bottom', 'align': 'right',
                                                'size': item.subtitle_size or round(max(20, item.size) * 0.55), 'color': item.subtitle_color or item.color,
                                                'spacing': item.subtitle_spacing}), False)
            pictures.append((sub, 'bottom right'))
        placed = []
        for drawn, corner in pictures:
            box = drawn.box()
            if box is None:
                continue
            dx = margin - box[0] if corner == 'top left' else width - margin - box[2]
            dy = margin - box[1] if corner == 'top left' else height - margin - box[3]
            placed.append(drawn.moved(dx, dy))
        return placed, []
    if item.design in ('clouds', 'paper', 'torn', 'organic'):
        from app.services.title_art import ART
        # The words plain on a backing, as they are (shadowed) beside flourishes.
        drawn = words(item, item.design != 'organic')
        box = drawn.box()
        if box is None:
            return [drawn], []
        return [drawn], ART[item.design](box, (width, height), item, unit)
    return [words(item, False)], []


def design_picture(item: Text, fmt: Format) -> np.ndarray:
    """The design as one picture on the CPU: the preview's, and the export's when the GPU engine is off."""
    parts, groups = layout(item, fmt, lambda part, plain: _Drawn(letters(part, fmt, plain)))
    out = None
    if groups:
        from app.services.title_art import draw
        out = draw(groups, (fmt.width, fmt.height))
    for part in parts:
        out = part.picture if out is None else over(part.picture, out)
    return np.zeros((fmt.height, fmt.width, 4), np.float32) if out is None else out


def gpu_plan(item: Text, fmt: Format, folder: Path, name: str) -> dict | None:
    """The design for the GPU engine (gpu_render.swift, designPicture): each word part as libass's masks, moved into
    place, laid and premultiplied there, over the backing's groups, which the engine draws itself from their shapes.
    None without libass here (the picture is used then)."""
    from app.services import ass_masks
    if not ass_masks.available():
        return None
    from app.services.gpu_render import ass_plan
    finish = {}
    if item.knockout:
        # Video inside the design: a card cut by the whole design's cover (render_text_image's knockout branch).
        finish['knockout'] = {'colour': [int(item.knockout[i:i + 2], 16) for i in (1, 3, 5)], 'wash': item.knockout_wash or 0,
                              'ring': max(2, round(min(fmt.width, fmt.height) / 300))}
        item = item.model_copy(update={'knockout': None, 'fill': None})
    elif item.fill and not item.karaoke:
        # The design drawn with white words, then its white body refilled across that body's box (text_fill); the
        # engine finds the box itself.
        fill = {'kind': item.fill.kind, 'colours': [], 'picture': ''}
        if item.fill.kind == 'gradient':
            fill['colours'] = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (item.fill.colours + ['#ffffff', '#ffffff'])[:2]]
        elif item.fill.kind == 'picture':
            from app.services.media_service import get_media
            try:
                row = get_media(item.fill.media_id) if item.fill.media_id is not None else None
            except Exception:
                row = None
            fill['picture'] = str(row['absolute_path']) if row is not None and row['media_type'] == 'image' else ''
        if fill['kind'] != 'picture' or fill['picture']:
            finish['fill'] = fill  # A missing picture leaves the words white, as text_fill does.
        item = item.model_copy(update={'fill': None, 'color': '#ffffff', 'subtitle_color': '#ffffff' if item.subtitle_color else None})
    parts, groups = layout(item, fmt, lambda part, plain: _Masks(letter_masks(part, fmt, plain), (fmt.width, fmt.height)))
    return {'words': [ass_plan(part.plan(), folder, f'{name}-words{number}') for number, part in enumerate(parts)], 'groups': groups, **finish}


def render_design(item: Text, fmt: Format, target: Path) -> None:
    picture = design_picture(item, fmt)
    Image.fromarray(np.clip(picture * 255 + 0.5, 0, 255).astype(np.uint8), 'RGBA').save(target)
