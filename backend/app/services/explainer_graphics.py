"""Frame-exact drawing for arrows, highlights, callouts, spotlights and glow outlines shared by ffmpeg and GPU exports."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.services.timeline_schema import Format, Text

STATES = 24  # Stroke graphics keep their existing cache size. Mirrored by frontend/src/timeline/graphics.ts.
MAX_STATES = 90


def _clocked(item: Text) -> Text:
    """A graphic cut into its own clock (render_window), seen whole again: as long as it was, so its steps, states and
    even timings are the whole graphic's. state_at adds the offset to the moment."""
    offset = item.graphic.clock_offset if item.graphic else 0
    if not offset:
        return item
    return item.model_copy(update={'length_': item.length + offset, 'graphic': item.graphic.model_copy(update={'clock_offset': 0})})


def state_count(item: Text, fps: int) -> int:
    item = _clocked(item)
    """Count-up gets roughly one picture per entrance frame; strokes keep their proven 24 states."""
    if item.graphic and item.graphic.kind == 'compare-divider':
        from app.services.compare_graphics import compare_states
        return len(compare_states(item, fps))
    if item.graphic and item.graphic.kind == 'timeline-bar':
        from app.services.timeline_graphics import timeline_states
        return len(timeline_states(item, fps))
    if item.graphic and item.graphic.kind == 'step-list':
        from app.services.step_graphics import step_states
        return len(step_states(item, fps))
    if item.graphic and item.graphic.kind == 'diagram':
        from app.services.diagram_graphics import states
        return len(states(item))
    if item.graphic and item.graphic.kind == 'code':
        from app.services.code_graphics import states as code_states
        return len(code_states(item))
    if item.graphic and item.graphic.kind == 'visualizer':
        from app.services.visualizer_graphics import visualizer_states
        return visualizer_states(item, fps)
    if item.graphic and item.graphic.kind in ('doodle', 'birds'):
        from app.services import doodle_graphics
        return doodle_graphics.states(item)
    if item.graphic and item.graphic.kind in ('count-up', 'bar-chart', 'line-chart', 'pie-chart', 'map') and item.enter and item.enter.preset == 'reveal':
        duration = max(1e-6, min(item.length, item.enter.duration))
        return min(MAX_STATES, max(2, round(duration * fps) + 1))
    return STATES


def state_at(item: Text, local: float, fps: int = 24) -> int:
    """Quantised stroke state at an item-local time; the preview uses the same formula."""
    if item.graphic and item.graphic.clock_offset:
        local += item.graphic.clock_offset
        item = _clocked(item)
    if item.graphic and item.graphic.kind == 'compare-divider':
        from bisect import bisect_right
        from app.services.compare_graphics import compare_states
        return max(0, bisect_right(compare_states(item, fps), local + 1e-9) - 1)
    if item.graphic and item.graphic.kind == 'timeline-bar':
        from bisect import bisect_right
        from app.services.timeline_graphics import timeline_states
        return max(0, bisect_right(timeline_states(item, fps), local) - 1)
    if item.graphic and item.graphic.kind == 'step-list':
        from bisect import bisect_right
        from app.services.step_graphics import step_states
        return max(0, bisect_right(step_states(item, fps), local) - 1)
    if item.graphic and item.graphic.kind == 'diagram':
        from app.services.diagram_graphics import state_at as diagram_state
        return diagram_state(item, local)
    if item.graphic and item.graphic.kind == 'code':
        from app.services.code_graphics import state_at as code_state
        return code_state(item, local)
    if item.graphic and item.graphic.kind == 'visualizer':
        from bisect import bisect_right
        from app.services.visualizer_graphics import visualizer_states, visualizer_times
        return max(0, min(visualizer_states(item, fps) - 1, bisect_right(visualizer_times(item, fps), local + 1e-9) - 1))
    if item.graphic and item.graphic.kind in ('doodle', 'birds'):
        from app.services import doodle_graphics
        return doodle_graphics.state_at(item, local)
    if not item.graphic or not item.enter or item.enter.preset != 'reveal':
        return state_count(item, fps) - 1
    states = state_count(item, fps)
    duration = max(1e-6, min(item.length, item.enter.duration))
    if item.graphic.kind == 'lower-third' and item.exit and item.exit.preset == 'reveal':
        exit_duration = max(1e-6, min(item.length, item.exit.duration))
        if local > item.length - exit_duration:
            q = min(1, max(0, (item.length - local) / exit_duration))
            return min(states - 1, max(0, round((1 - (1 - q) ** 3) * (states - 1))))
    eased = 1 - (1 - min(1, max(0, local / duration))) ** 3
    return min(states - 1, max(0, round(eased * (states - 1))))


def _shorten(points: list[tuple[int, int]], share: float) -> list[tuple[int, int]]:
    if share >= 1 or len(points) < 2:
        return points
    lengths = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])]
    left = sum(lengths) * max(0, share)
    out = [points[0]]
    for a, b, length in zip(points, points[1:], lengths):
        if left >= length:
            out.append(b); left -= length; continue
        if left > 0 and length:
            q = left / length
            out.append((round(a[0] + (b[0] - a[0]) * q), round(a[1] + (b[1] - a[1]) * q)))
        break
    return out


def _wobble(points: list[tuple[int, int]], amount: float) -> list[tuple[int, int]]:
    """A repeatable pen wobble across the stroke, not a duplicate offset line."""
    if len(points) < 3:
        a, b = points[0], points[-1]
        points = [(round(a[0] + (b[0]-a[0])*n/16), round(a[1] + (b[1]-a[1])*n/16)) for n in range(17)]
    return [(round(x + amount * math.sin(n * 1.73)), round(y + amount * math.sin(n * 2.37 + .8))) for n, (x, y) in enumerate(points)]


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = Path(__file__).parents[1] / 'assets' / 'fonts' / name
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)


def _tamil(text: str) -> bool:
    return any('\u0b80' <= char <= '\u0bff' for char in text)


def format_count(value: int, indian: bool = False, tamil: bool = False) -> str:
    """Format an exact integer with Western or lakh/crore grouping and optional Tamil digits."""
    sign = '-' if value < 0 else ''
    digits = str(abs(value))
    if indian and len(digits) > 3:
        tail, head = digits[-3:], digits[:-3]
        groups = []
        while head:
            groups.insert(0, head[-2:]); head = head[:-2]
        digits = ','.join(groups + [tail])
    elif len(digits) > 3:
        digits = f'{abs(value):,}'
    result = sign + digits
    return result.translate(str.maketrans('0123456789', '௦௧௨௩௪௫௬௭௮௯')) if tamil else result


def count_value(graphic, progress: float) -> int:
    start, end = graphic.count_from, graphic.count_to
    return end if progress >= 1 else round(start + (end - start) * min(1, max(0, progress)))


def render(item: Text, fmt: Format, target: Path, progress: float = 1) -> None:
    from app.services import stroke_graphics
    if stroke_graphics.handles(item):
        # Strokes and icons are shapes the GPU engine draws itself; this is the same drawing on the CPU.
        stroke_graphics.picture(item, fmt, progress).save(target)
        return
    from app.services.board_graphics import STYLES
    if item.graphic and item.graphic.style in STYLES:
        _on_board(item, fmt, target, progress)
        return
    _render(item, fmt, target, progress)


def _on_board(item: Text, fmt: Format, target: Path, progress: float) -> None:
    """Draw the ink in handwriting, then lay it on the board."""
    from PIL import Image as PILImage
    from app.services.board_graphics import drawing_on_board, lay
    from app.services.chart_graphics import panel_box
    with drawing_on_board(item.graphic.style):
        _render(item, fmt, target, progress)
    with PILImage.open(target) as ink:
        lay(ink.convert('RGBA'), item.graphic.style, panel_box(item, fmt)).save(target)


def _render(item: Text, fmt: Format, target: Path, progress: float = 1) -> None:
    item = _clocked(item)
    graphic = item.graphic
    assert graphic is not None
    progress = min(1, max(0, progress))
    image = Image.new('RGBA', (fmt.width, fmt.height), (0, 0, 0, 0))
    value = item.color.lstrip('#')
    colour = tuple(int(value[index:index + 2], 16) for index in (0, 2, 4)) + (255,)
    width = max(2, round(graphic.line_width * fmt.height))
    a = (round(graphic.from_[0] * fmt.width), round(graphic.from_[1] * fmt.height))
    b = (round(graphic.to[0] * fmt.width), round(graphic.to[1] * fmt.height))
    draw = ImageDraw.Draw(image)

    def stroke(points: list[tuple[int, int]], share=progress):
        shown = _shorten(points, share)
        if len(shown) < 2:
            return shown
        if graphic.style == 'hand-drawn':
            shown = _wobble(shown, max(1.2, width * .32))
        draw.line(shown, fill=colour, width=width, joint='curve')
        return shown

    if graphic.kind == 'source':
        from app.services.source_graphics import render_source
        image=render_source(item,fmt,progress)
    elif graphic.kind == 'map':
        from app.services.map_graphics import render_map
        image=render_map(item,fmt,progress)
    elif graphic.kind == 'compare-divider':
        from app.services.compare_graphics import render_compare
        image = render_compare(item, fmt, progress)
    elif graphic.kind == 'icon':
        from app.services.icon_graphics import render_icon
        image = render_icon(item, fmt, progress)
    elif graphic.kind == 'timeline-bar':
        from app.services.timeline_graphics import render_timeline_bar
        image = render_timeline_bar(item, fmt, progress)
    elif graphic.kind == 'step-list':
        from app.services.step_graphics import render_steps
        image = render_steps(item, fmt, progress)
    elif graphic.kind == 'diagram':
        from app.services.diagram_graphics import render_diagram
        image = render_diagram(item, fmt, progress)
    elif graphic.kind == 'code':
        from app.services.code_graphics import render_code
        image = render_code(item, fmt, progress)
    elif graphic.kind in ('bar-chart', 'line-chart', 'pie-chart'):
        from app.services.chart_graphics import render_bar_chart, render_line_chart, render_pie_chart
        image = render_bar_chart(item, fmt, progress) if graphic.kind == 'bar-chart' else render_line_chart(item, fmt, progress) if graphic.kind == 'line-chart' else render_pie_chart(item, fmt, progress)
    elif graphic.kind == 'visualizer':
        from app.services.visualizer_graphics import render_visualizer
        image = render_visualizer(item, fmt, progress)
    elif graphic.kind == 'chapter-card':
        # Drawn from the same parts the GPU engine lays (_chapter_parts), at twice the size, so preview and export agree.
        from app.services.sprite_parts import compose
        big = Format(width=fmt.width * 2, height=fmt.height * 2, fps=fmt.fps)
        image = compose(_chapter_parts(item, big, progress), (big.width, big.height)).convert('RGBa').resize((fmt.width, fmt.height), Image.Resampling.BOX).convert('RGBA')
    elif graphic.kind == 'count-up':
        # Drawn from the same parts the GPU engine lays (_count_parts), at twice the size, so preview and export agree.
        from app.services.sprite_parts import compose
        big = Format(width=fmt.width * 2, height=fmt.height * 2, fps=fmt.fps)
        image = compose(_count_parts(item, big, progress), (big.width, big.height)).convert('RGBa').resize((fmt.width, fmt.height), Image.Resampling.BOX).convert('RGBA')
    elif graphic.kind == 'lower-third':
        # Drawn from the same parts the GPU engine lays (_lower_parts), at twice the size, so preview and export agree.
        from app.services.sprite_parts import smooth
        image = smooth(_lower_parts, item, fmt, progress, shadow=False)
    elif graphic.kind.startswith('arrow'):
        if graphic.kind == 'arrow-curved':
            control = ((a[0] + b[0]) / 2, min(a[1], b[1]) - abs(b[0] - a[0]) * .22)
            points = [(round((1-q)**2*a[0] + 2*(1-q)*q*control[0] + q*q*b[0]), round((1-q)**2*a[1] + 2*(1-q)*q*control[1] + q*q*b[1])) for q in (n / 48 for n in range(49))]
        else:
            points = [a, b]
        shown = stroke(points)
        if len(shown) >= 2 and progress > .04:
            tip, before = shown[-1], shown[-2]
            angle = math.atan2(tip[1] - before[1], tip[0] - before[0]); head = max(width * 4, round(fmt.height * .035))
            left = (round(tip[0] - head * math.cos(angle - .55)), round(tip[1] - head * math.sin(angle - .55)))
            right = (round(tip[0] - head * math.cos(angle + .55)), round(tip[1] - head * math.sin(angle + .55)))
            draw.line(_wobble([left, tip, right], max(1, width * .2)) if graphic.style == 'hand-drawn' else [left, tip, right], fill=colour, width=width, joint='curve')
    elif graphic.kind == 'circle':
        half_w, half_h = graphic.width * fmt.width / 2, graphic.height * fmt.height / 2
        box = (round(b[0]-half_w), round(b[1]-half_h), round(b[0]+half_w), round(b[1]+half_h))
        if graphic.style == 'hand-drawn':
            points = [(round(b[0] + half_w * math.cos(-math.pi/2 + 2*math.pi*n/80)), round(b[1] + half_h * math.sin(-math.pi/2 + 2*math.pi*n/80))) for n in range(81)]
            stroke(points)
        else:
            draw.arc(box, -90, -90 + 360 * progress, fill=colour, width=width)
    elif graphic.kind == 'box':
        half_w, half_h = graphic.width * fmt.width / 2, graphic.height * fmt.height / 2
        left, top, right, bottom = round(b[0]-half_w), round(b[1]-half_h), round(b[0]+half_w), round(b[1]+half_h)
        radius = max(width * 2, round(fmt.height * .025))
        # A sampled rounded rectangle lets the stroke genuinely travel around its perimeter.
        points = []
        for cx, cy, start in ((left+radius, top+radius, math.pi), (right-radius, top+radius, -math.pi/2), (right-radius, bottom-radius, 0), (left+radius, bottom-radius, math.pi/2)):
            points += [(round(cx + radius*math.cos(start + math.pi*n/2/12)), round(cy + radius*math.sin(start + math.pi*n/2/12))) for n in range(13)]
        points.append(points[0]); stroke(points)
    elif graphic.kind == 'spotlight':
        # The rest of the frame darkens while the light closes in on the spot; styles other than clean add a ring.
        grow = 1 + .6 * (1 - progress)
        half_w, half_h = graphic.width * fmt.width / 2 * grow, graphic.height * fmt.height / 2 * grow
        hole = Image.new('L', (fmt.width, fmt.height), 255)
        ImageDraw.Draw(hole).ellipse((round(b[0]-half_w), round(b[1]-half_h), round(b[0]+half_w), round(b[1]+half_h)), fill=0)
        hole = hole.filter(ImageFilter.GaussianBlur(max(2, fmt.height * .03)))
        alpha = (np.asarray(hole, np.float32) * graphic.dim * progress).round().astype(np.uint8)
        shade = Image.new('RGBA', (fmt.width, fmt.height), (0, 0, 0, 0))
        shade.putalpha(Image.fromarray(alpha))
        image = Image.alpha_composite(shade, image)
        draw = ImageDraw.Draw(image)
        if graphic.style != 'clean':
            ring = [(round(b[0] + half_w * math.cos(-math.pi/2 + 2*math.pi*n/80)), round(b[1] + half_h * math.sin(-math.pi/2 + 2*math.pi*n/80))) for n in range(81)]
            stroke(ring)
    elif graphic.kind == 'backlight':
        # A soft light in the graphic's colour behind what is being explained, coming up as it enters; laid under the
        # graphic, it lifts it off a dark background (light_explainer adds one behind each big graphic).
        half_w, half_h = graphic.width * fmt.width / 2, graphic.height * fmt.height / 2
        glow = Image.new('L', (fmt.width, fmt.height), 0)
        ImageDraw.Draw(glow).ellipse((round(b[0]-half_w), round(b[1]-half_h), round(b[0]+half_w), round(b[1]+half_h)), fill=255)
        glow = glow.filter(ImageFilter.GaussianBlur(max(4, min(half_w, half_h) * .4)))
        alpha = (np.asarray(glow, np.float32) * graphic.dim * progress).round().astype(np.uint8)
        light = Image.new('RGBA', (fmt.width, fmt.height), (*colour[:3], 0))
        light.putalpha(Image.fromarray(alpha))
        image = Image.alpha_composite(light, image)
        draw = ImageDraw.Draw(image)
    elif graphic.kind == 'outline':
        points = [(round(x * fmt.width), round(y * fmt.height)) for x, y in graphic.shape or []]
        stroke(points + points[:1])
    else:
        line_progress = min(1, progress / .68)
        stroke([a, b], line_progress)
        if progress > .58:
            opacity = round(255 * min(1, (progress - .58) / .42))
            font = _font('Arima-Bold.ttf' if _tamil(item.text) else 'Inter-Bold.ttf', max(16, round(item.size * fmt.height / 1080)))
            padding = max(8, round(fmt.height * .012)); bounds = draw.textbbox((0, 0), item.text or ' ', font=font)
            tw, th = bounds[2] - bounds[0], bounds[3] - bounds[1]
            # Prefer the right of the pointer, flip to the left at the edge, and clamp vertically.
            right_side = b[0] + tw + padding * 2 <= fmt.width - padding
            x0 = b[0] - padding if right_side else b[0] - tw - padding
            y0 = min(fmt.height - th - padding * 3, max(padding, b[1] - th - padding * 2))
            label = (x0, y0, x0 + tw + padding * 2, y0 + th + padding * 2)
            backing = (245, 193, 27, round(245 * opacity / 255)) if graphic.style == 'documentary' else (15, 15, 18, round(232 * opacity / 255))
            draw.rounded_rectangle(label, radius=padding, fill=backing)
            ink = (20, 20, 20, opacity) if graphic.style == 'documentary' else (255, 255, 255, opacity)
            draw.text((x0 + padding, y0 + padding - bounds[1]), item.text or ' ', font=font, fill=ink)
    if graphic.style == 'neon' or graphic.kind == 'outline':
        # A glow outline always glows; neon glows everything.
        glow = image.filter(ImageFilter.GaussianBlur(max(3, width * 1.6)))
        image = Image.alpha_composite(glow, image)
        if graphic.kind == 'outline':
            image = Image.alpha_composite(image.filter(ImageFilter.GaussianBlur(max(6, width * 3.5))), image)
    image.save(target)


def frames(item: Text, fmt: Format, fps: int, total: int, folder: Path, prefix: str) -> tuple[list[Path], list[int]]:
    states = state_count(item, fps)
    shown = [state_at(item, number / fps, fps) for number in range(total)]
    paths: list[Path] = []
    for state in sorted(set(shown)):
        target = folder / f'{prefix}-{state:02d}.png'
        render(item, fmt, target, state / (states - 1))
        paths.append(target)
    by_state = {int(path.stem.rsplit('-', 1)[1]): index for index, path in enumerate(paths)}
    return paths, [by_state[state] for state in shown]


def _chapter_parts(item: Text, fmt: Format, progress: float) -> list:
    """A chapter card as parts (sprite_parts), laid as _render draws it: the shade and panel fading in, the line drawn
    out (cut where it has reached) and the name sliding in."""
    graphic = item.graphic
    q = min(1, max(0, progress))
    value = item.color.lstrip('#')
    colour = tuple(int(value[index:index + 2], 16) for index in (0, 2, 4)) + (255,)
    width = max(2, round(graphic.line_width * fmt.height))
    full = graphic.card_mode == 'full'
    if full:
        panel_w, panel_h = round(fmt.width * .76), round(fmt.height * .28)
        x0, y0 = round((fmt.width - panel_w) / 2), round((fmt.height - panel_h) / 2)
    else:
        panel_w, panel_h = round(graphic.width * fmt.width), round(graphic.height * fmt.height)
        x0, y0 = round(graphic.to[0] * fmt.width), round(graphic.to[1] * fmt.height)
        x0 = min(fmt.width - panel_w - width * 2, max(width * 2, x0)); y0 = min(fmt.height - panel_h - width * 2, max(width * 2, y0))
    accent = (245, 193, 27, 255) if graphic.style == 'documentary' else colour
    parts = []
    if full:
        parts.append((('shade',), lambda layer: layer.paste((0, 0, 0, 165), (0, 0, fmt.width, fmt.height)), q, 0, 0))
    if not full or graphic.style in ('dark-band', 'bold-colour', 'documentary'):
        fill = (12, 15, 21, 238) if graphic.style == 'dark-band' else (44, 38, 18, 238) if graphic.style == 'documentary' else (58, 70, 180, 238) if graphic.style == 'bold-colour' else (12, 15, 21, 210)
        def panel(layer):
            ImageDraw.Draw(layer).rounded_rectangle((x0, y0, x0 + panel_w, y0 + panel_h), radius=max(8, round(panel_h * .06)), fill=fill)
        parts.append((('panel',), panel, q, 0, 0))
    line_q = min(1, q / .35)
    line_y, line_w = y0 + round(panel_h * .78), max(width, round(fmt.height * .008))
    def line(layer):
        ImageDraw.Draw(layer).line((x0 + round(panel_w * .08), line_y, x0 + round(panel_w * .92), line_y), fill=accent, width=line_w)
    reach = x0 + round(panel_w * (.08 + .84 * line_q))
    parts.append((('line',), line, 1.0, 0, 0, None if line_q >= 1 else reach + 1))
    if q > .25:
        shown = min(1, (q - .25) / .75); slide = round((1 - shown) * panel_w * .1)
        def words(layer):
            draw = ImageDraw.Draw(layer)
            face = 'Arima-Bold.ttf' if _tamil(item.text) else 'Inter-Bold.ttf'
            size = round(panel_h * .3 * item.size / 44) if full else round(item.size * fmt.height / 1080)
            size = max(12, size); font = _font(face, size)
            bounds = draw.textbbox((0, 0), item.text, font=font)
            while size > 12 and (bounds[2] - bounds[0] > panel_w * .84 or bounds[3] - bounds[1] > panel_h * .55):
                size = max(12, round(size * .9)); font = _font(face, size); bounds = draw.textbbox((0, 0), item.text, font=font)
            tw, th = bounds[2] - bounds[0], bounds[3] - bounds[1]
            ink = (245, 193, 27, 255) if graphic.style == 'documentary' else (255, 255, 255, 255)
            draw.text((x0 + (panel_w - tw) // 2, y0 + (panel_h - th) // 2 - bounds[1] - round(panel_h * .05)), item.text, font=font, fill=ink)
        parts.append((('words',), words, shown, -slide, 0))
    return parts


def _source_parts(item: Text, fmt: Format, progress: float) -> list:
    """A source note is one still picture (source_graphics._draw_source): one part."""
    from app.services.source_graphics import _draw_source
    return [(('source',), lambda layer: layer.alpha_composite(_draw_source(item, fmt, progress)), 1.0, 0, 0)]


def _count_parts(item: Text, fmt: Format, progress: float) -> list:
    """A count-up as parts (sprite_parts): its panel, then the number letter by letter (each letter drawn once, so the
    GPU engine lays a changing number from a handful of sprites) and its label."""
    graphic = item.graphic
    value = item.color.lstrip('#')
    colour = tuple(int(value[index:index + 2], 16) for index in (0, 2, 4)) + (255,)
    b = (round(graphic.to[0] * fmt.width), round(graphic.to[1] * fmt.height))
    draw = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    number = f'{graphic.prefix}{format_count(count_value(graphic, progress), graphic.indian_grouping, graphic.tamil_numerals)}{graphic.suffix}'
    label = graphic.label or ''
    number_size = max(22, round(item.size * 1.45 * fmt.height / 1080)); label_size = max(12, round(number_size * .42))
    font_name = 'Arima-Bold.ttf' if graphic.tamil_numerals or _tamil(number + label) else 'Inter-Bold.ttf'
    label_name = 'Arima-Bold.ttf' if _tamil(label) else 'Inter-Bold.ttf'
    number_font, label_font = _font(font_name, number_size), _font(label_name, label_size)
    number_box = draw.textbbox((0, 0), number, font=number_font); label_box = draw.textbbox((0, 0), label or ' ', font=label_font)
    pad = max(8, round(fmt.height * .018))
    room = fmt.width * .9 - 2 * pad
    if max(number_box[2], label_box[2]) > room:
        # A long label (or a big number) shrinks with its number, so the whole panel stays inside the frame.
        factor = room / max(number_box[2], label_box[2])
        number_size = max(8, int(number_size * factor)); label_size = max(6, int(label_size * factor))
        number_font, label_font = _font(font_name, number_size), _font(label_name, label_size)
        number_box = draw.textbbox((0, 0), number, font=number_font); label_box = draw.textbbox((0, 0), label or ' ', font=label_font)
    tw = max(number_box[2], label_box[2]); th = number_box[3] - number_box[1] + (label_box[3] - label_box[1] if label else 0) + round(label_size * .35)
    x0 = round(min(fmt.width - tw - pad * 2, max(pad * 2, b[0] - tw / 2))); y0 = round(min(fmt.height - th - pad * 2, max(pad * 2, b[1] - th / 2)))
    ink = (245, 193, 27, 255) if graphic.style == 'documentary' else (255, 255, 255, 255) if graphic.style == 'bold-colour' else colour
    parts = []
    if graphic.style in ('dark-band', 'bold-colour', 'documentary'):
        fill = (12, 15, 21, 235) if graphic.style == 'dark-band' else (44, 38, 18, 240) if graphic.style == 'documentary' else (58, 70, 180, 240)
        box = (x0 - pad, y0 - pad, x0 + tw + pad, y0 + th + pad)
        parts.append((('panel', box), lambda layer: ImageDraw.Draw(layer).rounded_rectangle(box, radius=pad, fill=fill), 1.0, 0, 0))
    # Each letter where the whole number puts it (kerning included), drawn at a fixed spot and moved there.
    left, top = x0 + (tw - number_box[2]) / 2, y0 - number_box[1]
    home = fmt.width // 4 * 2, fmt.height // 4 * 2
    for index, letter in enumerate(number):
        if letter.isspace():
            continue
        at = number_font.getlength(number[:index + 1]) - number_font.getlength(letter)
        x, y = left + at, top
        # Snapped to whole pixels of the finished frame (even ones here, drawn at twice the size), so each letter is
        # drawn once and the GPU reuses it.
        dx, dy = round((x - home[0]) / 2) * 2, round((y - home[1]) / 2) * 2
        fx, fy = home
        def paint(layer, letter=letter, fx=fx, fy=fy):
            ImageDraw.Draw(layer).text((fx, fy), letter, font=number_font, fill=ink)
        parts.append((('letter', letter, font_name, number_size, fx, fy), paint, 1.0, dx, dy))
    if label:
        position = (x0 + (tw - label_box[2]) / 2, y0 + number_box[3] - number_box[1] + round(label_size * .35) - label_box[1])
        parts.append((('label', position, label_size), lambda layer: ImageDraw.Draw(layer).text(position, label, font=label_font, fill=ink), 1.0, 0, 0))
    return parts


def _lower_parts(item: Text, fmt: Format, progress: float) -> list:
    """A lower third as parts (sprite_parts): the panel fading in, the accent line drawn out (cut where it has reached),
    then the name and role sliding in."""
    graphic = item.graphic
    progress = min(1, max(0, progress))
    value = item.color.lstrip('#')
    colour = tuple(int(value[index:index + 2], 16) for index in (0, 2, 4)) + (255,)
    width = max(2, round(graphic.line_width * fmt.height))
    draw = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    name_size = max(16, round(item.size * fmt.height / 1080)); role_size = max(12, round(name_size * .58))
    name_font = _font('Arima-Bold.ttf' if _tamil(item.text) else 'Inter-Bold.ttf', name_size)
    role_text = graphic.role or ''
    role_font = _font('Arima-Bold.ttf' if _tamil(role_text) else 'Inter-Bold.ttf', role_size)
    name_box = draw.textbbox((0, 0), item.text or ' ', font=name_font)
    role_box = draw.textbbox((0, 0), role_text, font=role_font) if role_text else (0, 0, 0, 0)
    gap = round(name_size * .25) if role_text else 0
    # The panel grows to fit both lines (Tamil letters reach well below the line), however small the frame.
    pad_y = max(4, round(name_size * .3)); pad_x = max(6, round(name_size * .45))
    text_h = (name_box[3] - name_box[1]) + gap + (role_box[3] - role_box[1])
    panel_w = min(fmt.width - width * 4, max(round(graphic.width * fmt.width), max(name_box[2], role_box[2]) + pad_x * 2))
    panel_h = min(fmt.height - width * 4, max(round(graphic.height * fmt.height), text_h + pad_y * 2))
    x0 = round(graphic.to[0] * fmt.width); y0 = round(graphic.to[1] * fmt.height)
    x0 = min(fmt.width - panel_w - width * 2, max(width * 2, x0)); y0 = min(fmt.height - panel_h - width * 2, max(width * 2, y0))
    accent = (245, 193, 27, 255) if graphic.style == 'documentary' else colour
    parts = []
    if graphic.style in ('dark-band', 'bold-colour', 'documentary'):
        fill = (12, 15, 21, 232) if graphic.style == 'dark-band' else (44, 38, 18, 240) if graphic.style == 'documentary' else (58, 70, 180, 240)
        box = (x0, y0, x0 + panel_w, y0 + panel_h)
        parts.append((('panel',), lambda layer: ImageDraw.Draw(layer).rounded_rectangle(box, radius=max(5, round(panel_h * .08)), fill=fill), progress, 0, 0))
    line_share = min(1, progress / .34)
    reach = x0 + round(panel_w * line_share)
    line_w = max(width, round(fmt.height * .008))
    # Whole rows of the finished frame (even ones here, drawn at twice the size), so the line's edge is not left half see-through.
    line_box = (x0, (y0 + panel_h - line_w // 2) // 2 * 2, x0 + panel_w, (y0 + panel_h + (line_w - 1) // 2) // 2 * 2 + 1)
    parts.append((('line',), lambda layer: ImageDraw.Draw(layer).rectangle(line_box, fill=accent),
                  1.0, 0, 0, None if line_share >= 1 else ('rect', -1e5, -1e5, reach + 1, 1e5)))
    if progress > .28:
        q = min(1, (progress - .28) / .72); slide = round((1 - q) * panel_w * .12)
        ink = (245, 193, 27, 255) if graphic.style == 'documentary' else (255, 255, 255, 255)
        px = x0 + pad_x; top = y0 + (panel_h - text_h) // 2
        def words(layer):
            pen = ImageDraw.Draw(layer)
            pen.text((px, top - name_box[1]), item.text, font=name_font, fill=ink)
            if role_text:
                pen.text((px, top + name_box[3] - name_box[1] + gap - role_box[1]), role_text, font=role_font, fill=ink)
        parts.append((('words',), words, q, -slide, 0))
    return parts


def _backlight_parts(item: Text, fmt: Format, progress: float) -> list:
    """A backlight as one part: its ellipse, hard-edged at the light's strength; the engine softens it (post 'blur')."""
    graphic = item.graphic
    value = item.color.lstrip('#')
    colour = tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))
    b = (round(graphic.to[0] * fmt.width), round(graphic.to[1] * fmt.height))
    half_w, half_h = graphic.width * fmt.width / 2, graphic.height * fmt.height / 2
    def paint(layer):
        ImageDraw.Draw(layer).ellipse((round(b[0]-half_w), round(b[1]-half_h), round(b[0]+half_w), round(b[1]+half_h)), fill=(*colour, 255))
    return [(('light',), paint, graphic.dim * min(1, max(0, progress)), 0, 0)]


def backlight_blur(item: Text, fmt: Format) -> float:
    graphic = item.graphic
    return max(4, min(graphic.width * fmt.width / 2, graphic.height * fmt.height / 2) * .4)


SPRITE_KINDS = ('diagram', 'step-list', 'code', 'chapter-card', 'source', 'count-up', 'backlight', 'lower-third', 'timeline-bar',
                'bar-chart', 'line-chart', 'pie-chart', 'map', 'compare-divider')
SHADOWED = ('diagram', 'step-list', 'code', 'source', 'timeline-bar', 'bar-chart', 'line-chart', 'pie-chart', 'map', 'compare-divider')  # Drawn through _smooth.


def _parts_for(kind: str):
    if kind == 'diagram':
        from app.services.diagram_graphics import _parts
    elif kind == 'step-list':
        from app.services.step_graphics import _parts
    elif kind == 'code':
        from app.services.code_graphics import _parts
    elif kind == 'timeline-bar':
        from app.services.timeline_graphics import _parts
    elif kind in ('bar-chart', 'line-chart', 'pie-chart'):
        from app.services.chart_graphics import CHART_PARTS
        _parts = CHART_PARTS[kind]
    elif kind == 'map':
        from app.services.map_graphics import _map_parts as _parts
    elif kind == 'compare-divider':
        from app.services.compare_graphics import _compare_parts as _parts
    else:
        _parts = {'chapter-card': _chapter_parts, 'count-up': _count_parts, 'source': _source_parts, 'backlight': _backlight_parts,
                  'lower-third': _lower_parts}[kind]
    return _parts


def sprite_sheet(item: Text, fmt: Format, fps: int, total: int, folder: Path, prefix: str, still: bool = False) -> dict:
    """The GPU engine's graphic (sprite_parts.sheet): each distinct piece drawn once as a small sprite, laid per frame on
    the GPU, with what goes over the whole graphic: a backlight's softening, neon's glow, the clean style's shadow, or on
    a board the chalk's grain and the board itself under it. `still`: the finished graphic on every frame."""
    from app.services.board_graphics import STYLES
    from app.services.sprite_parts import board_post, on_board, sheet
    offset = (item.graphic.clock_offset if item.graphic else 0) or 0
    item = _clocked(item)
    graphic = item.graphic
    parts = _parts_for(graphic.kind)
    count, at = state_count, state_at
    post = {}
    if still:
        # Shown whole throughout (a graphic in 3D, posed as render_text_image draws it at its end).
        at = lambda item, local, fps=24: state_count(item, fps) - 1
    if graphic.kind == 'backlight':
        # Without a reveal the light is one still picture (as render_text_image draws it); with one it comes up.
        if not (item.enter and item.enter.preset == 'reveal'):
            count, at = (lambda item, fps: 2), (lambda item, local, fps=24: 1)
        post['blur'] = backlight_blur(item, fmt)
    if graphic.style in STYLES:
        parts = on_board(parts, graphic.style)
        post.update(board_post(item, fmt, folder, prefix))
    elif graphic.style == 'neon':
        post['glow'] = max(3, max(2, round(graphic.line_width * fmt.height)) * 1.6)
    elif graphic.style == 'clean' and graphic.kind in SHADOWED:
        post['shadow'] = [max(1, fmt.height * .0018), max(2, fmt.height * .006)]
    if graphic.kind == 'map':
        from app.services.map_graphics import crop_box
        post['crop'] = list(crop_box(item, fmt))  # After the shadow, before neon's glow, as render_map and _render do.
    if offset:
        # A graphic cut into its own clock (render_window): _clocked gave back its whole length, so each frame is the
        # moment `offset` seconds later in that whole graphic, as state_at does for the picture path.
        whole_at = at
        at = lambda item, local, fps=24: whole_at(item, local + offset, fps)
    return sheet(item, fmt, fps, total, folder, prefix, parts, count, at, post or None)


def on_sprites(item: Text) -> bool:
    """Whether the GPU engine lays this graphic from sprites (sprite_sheet) rather than whole pictures."""
    return bool(item.graphic and item.graphic.kind in SPRITE_KINDS)
