"""Diagrams for technical explanations: boxes and arrows that build up step by step, the current step in the accent
colour, arrows drawing themselves on, and data flowing along "flow" arrows as moving dots.

Like every explainer graphic it is drawn as a small set of states, shared by the preview, the ffmpeg export and the GPU
engine (which composites them): a build of BUILD_STATES per step, then either one resting state or, while any shown
arrow flows, FLOW_PHASES states looping every FLOW_PERIOD seconds. frontend/src/timeline/diagram.ts mirrors the states."""
from __future__ import annotations

import math
import re
from bisect import bisect_right

from PIL import Image, ImageDraw

from app.services.card_graphics import STYLE as CARDS, card, colour_of, tint
from app.services.chart_graphics import _fit, _font, _frame, _smooth, least
from app.services.icon_graphics import draw_icon
from app.services.timeline_schema import Format, Text

BUILD_SECONDS = 0.6   # How long a step takes to appear: boxes fade in, arrows draw on.
BUILD_STATES = 10     # States across that build (the last is the step complete).
FLOW_PHASES = 8       # Moving-dot positions in one loop...
FLOW_PERIOD = 0.8     # ...which takes this long.
MAX_STEPS = 8


def step_count(graphic) -> int:
    used = [n.step for n in graphic.diagram_nodes or []] + [e.step for e in graphic.diagram_edges or []]
    return min(MAX_STEPS, max(used, default=0) + 1)


def step_starts(item: Text) -> list[float]:
    """When each step begins (item-local seconds): the tapped step_times, then the rest evenly over 70% of the item."""
    count = step_count(item.graphic)
    spacing = item.length * 0.7 / count
    timed = [at for at in (item.graphic.step_times or []) if at < item.length][:count]
    starts = list(timed)
    while len(starts) < count:
        starts.append(starts[-1] + spacing if starts else 0.0)
    return [min(at, max(0.0, item.length - 1e-3)) for at in starts]


def _flows_by(graphic, step: int) -> bool:
    return any(edge.flow and edge.step <= step for edge in graphic.diagram_edges or [])


def states(item: Text) -> list[tuple[int, int, int]]:
    """Every distinct picture, in order: (step, build 0..BUILD_STATES-1, flow phase or -1)."""
    table = []
    for step in range(step_count(item.graphic)):
        table += [(step, q, -1) for q in range(BUILD_STATES - 1)]
        table += [(step, BUILD_STATES - 1, phase) for phase in range(FLOW_PHASES)] if _flows_by(item.graphic, step) else [(step, BUILD_STATES - 1, -1)]
    return table


def state_at(item: Text, local: float) -> int:
    starts = step_starts(item)
    step = max(0, bisect_right(starts, local + 1e-9) - 1)
    since = max(0.0, local - starts[step])
    if since < BUILD_SECONDS:
        key = (step, min(BUILD_STATES - 2, int(since / BUILD_SECONDS * (BUILD_STATES - 1) + 1e-9)), -1)
    elif _flows_by(item.graphic, step):
        key = (step, BUILD_STATES - 1, int((since - BUILD_SECONDS) / FLOW_PERIOD * FLOW_PHASES + 1e-9) % FLOW_PHASES)
    else:
        key = (step, BUILD_STATES - 1, -1)
    return states(item).index(key)


def _ease(q: float) -> float:
    return 1 - (1 - q) ** 3


def _edge_point(rect, toward):
    """Where the line from the box's middle towards `toward` leaves the box (plus a small gap)."""
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    half_w, half_h = (x1 - x0) / 2 + 6, (y1 - y0) / 2 + 6
    scale = min(half_w / abs(dx) if dx else math.inf, half_h / abs(dy) if dy else math.inf)
    return cx + dx * scale, cy + dy * scale


def _arrowhead(draw, tip, back, size, fill):
    angle = math.atan2(tip[1] - back[1], tip[0] - back[0])
    left = (tip[0] - size * math.cos(angle - 0.45), tip[1] - size * math.sin(angle - 0.45))
    right = (tip[0] - size * math.cos(angle + 0.45), tip[1] - size * math.sin(angle + 0.45))
    draw.polygon([tip, left, right], fill=fill)


def _shape(draw, node, rect, fill, outline, width):
    x0, y0, x1, y1 = rect
    h = y1 - y0
    if node.shape == 'cylinder':
        lip = h * 0.16
        draw.rectangle((x0, y0 + lip / 2, x1, y1 - lip / 2), fill=fill)
        draw.ellipse((x0, y1 - lip, x1, y1), fill=fill, outline=outline, width=width)
        draw.line((x0, y0 + lip / 2, x0, y1 - lip / 2), fill=outline, width=width)
        draw.line((x1, y0 + lip / 2, x1, y1 - lip / 2), fill=outline, width=width)
        draw.ellipse((x0, y0, x1, y0 + lip), fill=fill, outline=outline, width=width)
    elif node.shape == 'cloud':
        draw.rounded_rectangle(rect, radius=h * 0.45, fill=fill, outline=outline, width=width)
        for share in (0.3, 0.55):
            r = h * 0.28
            cx = x0 + (x1 - x0) * share
            draw.pieslice((cx - r, y0 - r * 0.7, cx + r, y0 + r * 1.3), 180, 360, fill=fill, outline=outline, width=width)
            draw.rectangle((cx - r + width, y0 + 1, cx + r - width, y0 + r * 0.3 + width), fill=fill)
    elif node.shape == 'person':
        draw.rounded_rectangle(rect, radius=h * 0.5, fill=fill, outline=outline, width=width)
        r = h * 0.2
        cx, cy = x0 + h * 0.5, (y0 + y1) / 2
        draw.ellipse((cx - r, cy - r * 1.4, cx + r, cy + r * 0.6), outline=outline, width=width)
        draw.arc((cx - r * 1.6, cy + r * 0.5, cx + r * 1.6, cy + r * 2.8), 200, 340, fill=outline, width=width)
    else:
        draw.rounded_rectangle(rect, radius=h * (0.5 if node.shape == 'round' else 0.14), fill=fill, outline=outline, width=width)


def _draw(item: Text, fmt: Format, progress: float) -> Image.Image:
    graphic, image, draw, (left, top, right, bottom), panel, main, accent = _frame(item, fmt)
    table = states(item)
    step, build, phase = table[min(len(table) - 1, max(0, round(progress * (len(table) - 1))))]
    q = _ease(min(1.0, build / (BUILD_STATES - 1)))
    width_px, height_px = right - left, bottom - top
    line = max(2, round(fmt.height * 0.0035))
    small = least(fmt)
    nodes = {n.id: n for n in graphic.diagram_nodes or []}
    cards = graphic.style == CARDS
    hue = {n.id: colour_of(index, n.color) for index, n in enumerate(graphic.diagram_nodes or [])}
    rects = {n.id: (left + (n.x - n.w / 2) * width_px, top + (n.y - n.h / 2) * height_px,
                    left + (n.x + n.w / 2) * width_px, top + (n.y + n.h / 2) * height_px) for n in nodes.values()}
    from app.services.board_graphics import STYLES
    board = graphic.style in STYLES  # Drawn by hand: outlines only, the words in chalk or marker.
    fill = (0, 0, 0, 0) if board else (30, 34, 44, 240) if not panel else (min(255, panel[0] + 30), min(255, panel[1] + 30), min(255, panel[2] + 36), 248)
    words = main if board else (255, 255, 255, 255)
    quiet = main[:3] + (190,) if board else (205, 210, 220, 255)

    def shown(part_step: int) -> float:
        return 1.0 if part_step < step else q if part_step == step else 0.0

    # Arrows first, under the boxes; their words last, over them, so a short arrow's word is never hidden.
    labels = []
    for edge in graphic.diagram_edges or []:
        amount = shown(edge.step)
        if amount <= 0:
            continue
        a, b = rects[edge.source], rects[edge.target]
        start = _edge_point(a, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
        end = _edge_point(b, ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2))
        tip = (start[0] + (end[0] - start[0]) * amount, start[1] + (end[1] - start[1]) * amount)
        colour = (hue[edge.target] + (235,)) if cards else accent if edge.step == step else main[:3] + (215,)
        if edge.dashed:
            length = math.dist(start, tip)
            dash = max(6, line * 4)
            n = int(length // (dash * 2)) + 1
            for k in range(n):
                f0, f1 = k * dash * 2 / max(1, length), min(1.0, (k * dash * 2 + dash) / max(1, length))
                draw.line((start[0] + (tip[0] - start[0]) * f0, start[1] + (tip[1] - start[1]) * f0,
                           start[0] + (tip[0] - start[0]) * f1, start[1] + (tip[1] - start[1]) * f1), fill=colour, width=line)
        elif board:
            from app.services.explainer_graphics import _wobble
            points = [(start[0] + (tip[0] - start[0]) * k / 12, start[1] + (tip[1] - start[1]) * k / 12) for k in range(13)]
            draw.line(_wobble([(round(x), round(y)) for x, y in points], max(1.2, line * .35)), fill=colour, width=line, joint='curve')
        else:
            draw.line((start, tip), fill=colour, width=line)
        head = max(8, line * 4.5)
        if amount > 0.92:
            _arrowhead(draw, end, start, head, colour)
            if edge.both:
                _arrowhead(draw, start, end, head, colour)
        # Data flowing along a finished arrow: dots spaced evenly, moving one phase per state.
        if edge.flow and amount >= 1 and phase >= 0:
            length = math.dist(start, end)
            spacing = max(24.0, fmt.height * 0.05)
            radius = max(3, line * 1.5)
            offset = spacing * phase / FLOW_PHASES
            at = offset + head
            while at < length - head * 1.2:
                px, py = start[0] + (end[0] - start[0]) * at / length, start[1] + (end[1] - start[1]) * at / length
                draw.ellipse((px - radius, py - radius, px + radius, py + radius), fill=accent)
                at += spacing
        if edge.label and amount > 0.6:
            labels.append((edge, amount, start, end))

    def label(edge, amount, start, end):  # An arrow's word, drawn after the boxes.
        alpha = min(1.0, (amount - 0.6) / 0.4)
        mid = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
        font, box, text = _fit(draw, edge.label, max(small, round(fmt.height * 0.022)), width_px * 0.4, fmt.height * 0.05, small, 'semi')
        tw, th = box[2] - box[0], box[3] - box[1]
        pad = max(4, round(fmt.height * 0.006))
        layer = Image.new('RGBA', image.size)
        pen = ImageDraw.Draw(layer)
        if not board:
            pen.rounded_rectangle((mid[0] - tw / 2 - pad, mid[1] - th / 2 - pad, mid[0] + tw / 2 + pad, mid[1] + th / 2 + pad), radius=pad, fill=(12, 14, 18, 225), outline=(hue[edge.target] + (220,)) if cards else None, width=max(1, line // 2))
        lift = th * .9 if board else 0  # On a board the words sit just above the line.
        pen.text((mid[0] - tw / 2 - box[0], mid[1] - th / 2 - box[1] - lift), text, font=font, fill=words if board else (255, 255, 255, 255))
        if alpha < 1:
            layer.putalpha(layer.getchannel('A').point(lambda v: round(v * alpha)))
        image.alpha_composite(layer)

    # On a board, the pen draws the arrow being drawn.
    if board:
        for edge in graphic.diagram_edges or []:
            amount = shown(edge.step)
            if 0 < amount < 1:
                a, b = rects[edge.source], rects[edge.target]
                start = _edge_point(a, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
                end = _edge_point(b, ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2))
                pen_at = (start[0] + (end[0] - start[0]) * amount, start[1] + (end[1] - start[1]) * amount)
                break
        else:
            pen_at = None
    # Boxes: fade in during their step, the current step's in the accent colour.
    for node in nodes.values():
        amount = shown(node.step)
        if amount <= 0:
            continue
        layer = Image.new('RGBA', image.size)
        pen = ImageDraw.Draw(layer)
        rect = rects[node.id]
        lift = (1 - amount) * fmt.height * 0.01
        rect = (rect[0], rect[1] + lift, rect[2], rect[3] + lift)
        outline = accent if node.step == step else main
        left_in = 0.0
        if cards:  # A lit card in the box's own colour, glowing while it is the step being talked about.
            left_in = card(layer, rect, hue[node.id], node.step == step, max(2, round(line * 0.9)), node.shape == 'round')
            pen = ImageDraw.Draw(layer)
        else:
            _shape(pen, node, rect, fill, outline, max(2, round(line * 0.9)))
        if board and node.shape in ('box', 'round'):
            # Redraw the outline by hand (a slight wobble), over the clean one drawn transparent.
            from app.services.explainer_graphics import _wobble
            x0, y0, x1, y1 = rect
            ring = [(x0 + (x1 - x0) * k / 10, y0) for k in range(11)] + [(x1, y0 + (y1 - y0) * k / 6) for k in range(1, 7)] + \
                   [(x1 - (x1 - x0) * k / 10, y1) for k in range(1, 11)] + [(x0, y1 - (y1 - y0) * k / 6) for k in range(1, 7)]
            layer = Image.new('RGBA', image.size)
            pen = ImageDraw.Draw(layer)
            pen.line(_wobble([(round(x), round(y)) for x, y in ring], max(1.2, line * .4)), fill=outline, width=max(2, round(line * 0.9)), joint='curve')
        inner_w = (rect[2] - rect[0]) * (0.62 if node.shape == 'person' and not cards else 0.86)
        inner_x = rect[0] + (rect[2] - rect[0]) * (0.34 if node.shape == 'person' and not cards else 0.07)
        box_h = rect[3] - rect[1]
        if node.icon:  # The icon on the left, the words in the room to its right.
            gap = (rect[2] - rect[0]) * .05
            size = min(box_h * .46, (rect[2] - rect[0]) * .2)
            icon_x = rect[0] + left_in + gap
            draw_icon(pen, node.icon, icon_x, (rect[1] + rect[3]) / 2 - size / 2, size, (hue[node.id] + (255,)) if cards else outline)
            inner_x = icon_x + size + gap * .8
            inner_w = rect[2] - gap - inner_x
        elif node.badge:  # A filled circle with a letter (a quiz option's A, B, C), the words to its right.
            gap = (rect[2] - rect[0]) * .05
            size = min(box_h * .5, (rect[2] - rect[0]) * .2)
            cx, cy = rect[0] + left_in + gap + size / 2, (rect[1] + rect[3]) / 2
            ring = (hue[node.id] + (255,)) if cards else outline
            pen.ellipse((cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2), fill=ring)
            pen.text((cx, cy), node.badge, font=_font(node.badge, round(size * .56), 'semi'), fill=(11, 18, 32, 255), anchor='mm')
            inner_x = cx + size / 2 + gap * .8
            inner_w = rect[2] - gap - inner_x
        elif left_in:
            inner_x, inner_w = inner_x + left_in / 2, inner_w - left_in / 2
        # The words as one block, centred in the box: the title (wrapping to two lines before it is ever cut short),
        # then the second line in a lighter weight (also up to two lines).
        sub_font, sub_lines = _wrap(pen, node.sub, max(small, round(box_h * (0.17 if cards else 0.2))), inner_w, box_h * 0.4, small) if node.sub else (None, [])
        room = box_h * (0.86 if not sub_lines else 0.78 - 0.17 * len(sub_lines))
        if node.label_size:  # One size for every card (a quiz's options): wraps to two lines, never shrinks.
            font, label_lines = _wrap_fixed(pen, node.label, max(small, round(node.label_size * fmt.height / 1080)), inner_w, 'semi')
        else:
            font, label_lines = _wrap(pen, node.label, max(small, round(box_h * (0.27 if cards else 0.3))), inner_w, room, small, 'semi')
        left = cards and bool(node.icon or node.badge)  # Beside an icon the words line up on its right, as in an app.
        rows = [(said, font.size, 'semi', words) for said, _ in label_lines]
        sub_fill = (tint(hue[node.id], (255, 255, 255), .55) + (255,)) if cards else quiet
        rows += [(said, sub_font.size, 'regular', sub_fill) for said, _ in sub_lines]
        heights = [size * 1.18 for _, size, _, _ in rows]
        gap = box_h * 0.05 if sub_lines else 0
        y = (rect[1] + rect[3]) / 2 - (sum(heights) + gap) / 2
        for index, ((said, size, weight, ink), height) in enumerate(zip(rows, heights)):
            if index == len(label_lines):
                y += gap
            middle = y + height / 2
            x = inner_x if left else inner_x + inner_w / 2
            pen.text((x, middle), said, font=_font(said, size, weight), fill=ink, anchor='lm' if left else 'mm')
            y += height
        if amount < 1:
            layer.putalpha(layer.getchannel('A').point(lambda v: round(v * amount)))
        image.alpha_composite(layer)
    for entry in labels:
        label(*entry)
    if board and pen_at:
        from app.services.board_graphics import pen
        pen(image, graphic.style, pen_at, fmt.height)
    return image


def _wrap(draw, text: str, size: int, width: float, height: float, smallest: int, weight: str = 'regular'):
    """A box's second line, kept whole: on one line if it fits at a readable size, else broken in two (at a ' · ' if it
    has one, else at a space) as evenly as can be; only past that does it end in an ellipsis. (font, [(line, box)])."""
    font, box, shown = _fit(draw, text, size, width, height, max(smallest, round(size * .75)), weight)
    joiner = ' · ' if ' · ' in text else ' '
    parts = text.split(joiner)
    if shown != text and len(parts) < 2:  # One long word: smaller rather than cut, down to the smallest readable size.
        font, box, shown = _fit(draw, text, size, width, height, smallest, weight)
    if shown == text or len(parts) < 2:
        return font, [(shown, box)]
    first, second = min(((joiner.join(parts[:k]), joiner.join(parts[k:])) for k in range(1, len(parts))),
                         key=lambda pair: abs(len(pair[0]) - len(pair[1])))
    size = max(smallest, size)
    while size > smallest:
        boxes = [draw.textbbox((0, 0), line, font=_font(line, size, weight)) for line in (first, second)]
        if max(b[2] - b[0] for b in boxes) <= width and sum(b[3] - b[1] for b in boxes) * 1.25 <= height:
            break
        size -= 1
    fitted = [_fit(draw, line, size, width, height / 2, size, weight) for line in (first, second)]
    return fitted[0][0], [(line, box) for _, box, line in fitted]


def _wrap_fixed(draw, text: str, size: int, width: float, weight: str = 'semi'):
    """At exactly `size`: one line if it fits, else two lines broken where the longer is shortest (at a space; a single
    long name at '_', '$' or '.'); only a line still too wide ends in an ellipsis. (font, [(line, box)])."""
    font = _font(text, size, weight)
    wide = lambda said: draw.textlength(said, font=_font(said, size, weight))
    if wide(text) <= width:
        return font, [(text, draw.textbbox((0, 0), text, font=font))]
    words = text.split(' ')
    pieces, joiner = (words, ' ') if len(words) > 1 else ([p for p in re.split(r'(?<=[_$.])', text) if p], '')
    if len(pieces) < 2:
        font, box, shown = _fit(draw, text, size, width, 10 ** 6, size, weight)
        return font, [(shown, box)]
    pair = min(((joiner.join(pieces[:k]), joiner.join(pieces[k:])) for k in range(1, len(pieces))), key=lambda p: max(wide(p[0]), wide(p[1])))
    fitted = [_fit(draw, line, size, width, 10 ** 6, size, weight) for line in pair]  # smallest == size: never shrinks
    return fitted[0][0], [(shown, box) for _, box, shown in fitted]


def render_diagram(item: Text, fmt: Format, progress: float) -> Image.Image:
    return _smooth(_draw, item, fmt, progress)
