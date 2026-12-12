"""Diagrams for technical explanations: boxes and arrows that build up step by step, the current step in the accent
colour, arrows drawing themselves on, and data flowing along "flow" arrows as moving dots.

Like every explainer graphic it is drawn as a small set of states, shared by the preview, the ffmpeg export and the GPU
engine (which composites them): a build of BUILD_STATES per step, then either one resting state or, while any shown
arrow flows, FLOW_PHASES states looping every FLOW_PERIOD seconds. frontend/src/timeline/diagram.ts mirrors the states."""
from __future__ import annotations

import math
import re
from bisect import bisect_right

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app.services.card_graphics import STYLE as CARDS, card, colour_of, tint
from app.services.chart_graphics import _fit, _font, _frame, _smooth, least
from app.services.icon_graphics import draw_icon


def _glyph(layer, pen, owner, x, y, size, colour) -> bool:
    """The owner's official cloud icon in its own colours if it has one on this Mac, else its line icon; whether one was drawn."""
    if owner.logo:
        from app.services import cloud_icon_service
        picture = cloud_icon_service.picture(owner.logo, size)
        if picture is not None:
            spot = (round(x), round(y))
            if spot[0] >= 0 and spot[1] >= 0 and spot[0] + picture.width <= layer.width and spot[1] + picture.height <= layer.height:
                layer.alpha_composite(picture, spot)
            else:
                layer.paste(picture, spot, picture)
            return True
    if owner.icon:
        draw_icon(pen, owner.icon, x, y, size, colour)
        return True
    return False
from app.services.timeline_schema import Format, Text

BUILD_SECONDS = 0.6   # How long a step takes to appear: boxes fade in, arrows draw on.
BUILD_STATES = 10     # States across that build (the last is the step complete).
FLOW_PHASES = 8       # Moving-dot positions in one loop...
FLOW_PERIOD = 0.8     # ...which takes this long.
MAX_STEPS = 8


EMERALD = (52, 211, 153)   # A revealed (right) box.
CORAL = (251, 113, 133)    # A ruled-out (wrong) box's cross and reason.
GROUP = (125, 211, 252)    # A boundary's default colour.


def _base_steps(graphic) -> int:
    nodes = graphic.diagram_nodes or []
    used = [n.step for n in nodes] + [e.step for e in graphic.diagram_edges or []] + [g.step for g in graphic.diagram_groups or []]
    if graphic.spread_step is not None:
        used.append(graphic.spread_step)
    used += [n.resolve_step for n in nodes if n.resolve_step is not None]
    return min(MAX_STEPS, max(used, default=0) + 1)


def step_count(graphic) -> int:
    """Steps: up to the last part's (or reveal's) step, plus a closing step lighting everything when focus_release."""
    if graphic.comparison_labels:
        return 2 if len(graphic.step_times or []) > 1 else 1
    return min(MAX_STEPS, _base_steps(graphic) + (1 if graphic.focus_release else 0))


def release_step(graphic):
    count = step_count(graphic)
    return count - 1 if graphic.focus_release and count > _base_steps(graphic) else None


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
    build_seconds = BUILD_SECONDS
    if item.scene_anchor:
        end = starts[step + 1] if step + 1 < len(starts) else item.length
        build_seconds = min(BUILD_SECONDS, max(1e-6, (end - starts[step]) * .7))
    if since < build_seconds:
        key = (step, min(BUILD_STATES - 2, int(since / build_seconds * (BUILD_STATES - 1) + 1e-9)), -1)
    elif _flows_by(item.graphic, step):
        key = (step, BUILD_STATES - 1, int((since - build_seconds) / FLOW_PERIOD * FLOW_PHASES + 1e-9) % FLOW_PHASES)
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


def _length(path) -> float:
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def _at(path, distance: float):
    """The point `distance` along a polyline."""
    for a, b in zip(path, path[1:]):
        step = math.dist(a, b)
        if distance <= step and step > 0:
            f = distance / step
            return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
        distance -= step
    return path[-1]


def _slice(path, d0: float, d1: float):
    """The part of a polyline between two distances along it."""
    points, walked = [_at(path, d0)], 0.0
    for a, b in zip(path, path[1:]):
        walked += math.dist(a, b)
        if d0 < walked < d1:
            points.append(b)
    points.append(_at(path, d1))
    return points


def _route(a, b, elbow: bool):
    """An arrow's path from box a to box b: straight between the edges, or across-down-across (an elbow)."""
    ca, cb = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2), ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    if not elbow:
        return [_edge_point(a, cb), _edge_point(b, ca)]
    dx, dy = cb[0] - ca[0], cb[1] - ca[1]
    if abs(dx) >= abs(dy):
        sx, ex = (a[2] + 6, b[0] - 6) if dx > 0 else (a[0] - 6, b[2] + 6)
        mx = (sx + ex) / 2
        path = [(sx, ca[1]), (mx, ca[1]), (mx, cb[1]), (ex, cb[1])]
    else:
        sy, ey = (a[3] + 6, b[1] - 6) if dy > 0 else (a[1] - 6, b[3] + 6)
        my = (sy + ey) / 2
        path = [(ca[0], sy), (ca[0], my), (cb[0], my), (cb[0], ey)]
    out = [path[0]]
    for point in path[1:]:
        if math.dist(point, out[-1]) > 0.5:
            out.append(point)
    return out if len(out) > 1 else path[:1] + path[-1:]


def _mix(a, b, f: float):
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b))


def _dashed_box(pen, rect, colour, width, dash):
    x0, y0, x1, y1 = rect
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    total, at = _length(ring), 0.0
    while at < total:
        pen.line(_slice(ring, at, min(total, at + dash)), fill=colour, width=width)
        at += dash * 2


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


def _shade(colour, f: float):
    return tuple(max(0, min(255, round(c * f))) for c in colour[:3])


def _brick(pen, rect, colour, glow, line):
    """A toy building brick seen from the front, in its own colour: a soft shadow, the body (lit along the top, darker
    along the bottom), and studs standing on top, about one per brick-height of width. Studs rise above rect, so a brick
    drawn later and stacked on it covers them, as if snapped on. Returns the colour its words are written in."""
    x0, y0, x1, y1 = rect
    h, w = y1 - y0, x1 - x0
    edge = _shade(colour, 0.55) + (255,)
    radius = max(2, h * 0.07)
    pen.rounded_rectangle((x0 + h * 0.04, y0 + h * 0.1, x1 + h * 0.04, y1 + h * 0.1), radius=radius, fill=(0, 0, 0, 90))
    count = max(1, round(w / (h * 1.05)))
    pitch = w / count
    stud_w, stud_h = pitch * 0.6, h * 0.2
    for k in range(count):
        cx = x0 + pitch * (k + 0.5)
        sx0, sx1 = cx - stud_w / 2, cx + stud_w / 2
        pen.rounded_rectangle((sx0, y0 - stud_h, sx1, y0 + radius), radius=max(1, stud_w * 0.12), fill=_shade(colour, 0.86) + (255,), outline=edge, width=max(1, line // 2))
        pen.ellipse((sx0, y0 - stud_h - stud_h * 0.32, sx1, y0 - stud_h + stud_h * 0.32), fill=tint(colour, (255, 255, 255), .28) + (255,), outline=edge, width=max(1, line // 2))
    pen.rounded_rectangle(rect, radius=radius, fill=colour[:3] + (255,))
    pen.rectangle((x0 + 1, y1 - h * 0.15, x1 - 1, y1 - radius), fill=_shade(colour, 0.74) + (255,))
    pen.rounded_rectangle((x0, y1 - h * 0.15, x1, y1), radius=radius, fill=_shade(colour, 0.74) + (255,))
    pen.line((x0 + radius, y0 + max(1, line * 0.6), x1 - radius, y0 + max(1, line * 0.6)), fill=tint(colour, (255, 255, 255), .4) + (255,), width=max(1, line // 2))
    pen.rounded_rectangle(rect, radius=radius, outline=glow if glow else edge, width=max(2, line if glow else line // 2 + 1))
    return _ink_on(colour)


def _ink_on(colour):
    """Dark words on a light colour, white on a dark one."""
    light = 0.2126 * colour[0] + 0.7152 * colour[1] + 0.0722 * colour[2]
    return (15, 20, 30, 255) if light > 140 else (255, 255, 255, 255)


PUZZLE_KNOB = 0.31  # How far a puzzle piece's knob reaches past its right edge (and its socket into its left), in heights.


def _puzzle(layer, rect, colour, glow, line):
    """A jigsaw piece in its own colour: a socket cut into its left side and a knob on its right, so pieces placed edge
    to edge (the next one's left edge on this one's right) lock together, each knob showing through the next piece's
    socket. Drawn as a mask (body plus knob, less socket) with a soft shadow, a darker base and an outline along the cut.
    Returns the colour its words are written in."""
    x0, y0, x1, y1 = rect
    h = y1 - y0
    d, pad = h * PUZZLE_KNOB, max(4, round(h * 0.16))
    ox, oy = int(x0 - pad), int(y0 - pad)
    size = (int(x1 + d + pad * 2 - ox) + 1, int(y1 + pad * 2 - oy) + 1)
    mask = Image.new('L', size, 0)
    pen = ImageDraw.Draw(mask)
    def knob(edge, fill):
        cx, cy, r, neck = edge + h * 0.16 - ox, (y0 + y1) / 2 - oy, h * 0.15, h * 0.1
        pen.rectangle((edge - ox - 1, cy - neck, cx, cy + neck), fill=fill)
        pen.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)
    pen.rounded_rectangle((x0 - ox, y0 - oy, x1 - ox, y1 - oy), radius=max(2, h * 0.07), fill=255)
    knob(x1, 255)
    knob(x0, 0)
    shadow = Image.new('L', size, 0)
    shadow.paste(mask.point(lambda v: v * 90 // 255), (round(h * 0.04), round(h * 0.1)))
    piece = Image.new('RGBA', size, (0, 0, 0, 0))
    piece.paste((0, 0, 0, 255), (0, 0), shadow.filter(ImageFilter.GaussianBlur(max(1, h * 0.03))))
    body = Image.new('RGBA', size, colour[:3] + (255,))
    shade = ImageDraw.Draw(body)
    shade.rectangle((0, y1 - h * 0.14 - oy, size[0], size[1]), fill=_shade(colour, 0.74) + (255,))
    shade.line((0, y0 - oy + max(1, line * 0.6), size[0], y0 - oy + max(1, line * 0.6)), fill=tint(colour, (255, 255, 255), .4) + (255,), width=max(1, line // 2))
    piece.paste(body, (0, 0), mask)
    width = max(2, line if glow else line // 2 + 1)
    edge = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(width * 2 + 1)))
    piece.paste(glow if glow else _shade(colour, 0.55) + (255,), (0, 0), edge)
    layer.alpha_composite(piece, (max(0, ox), max(0, oy)), (max(0, -ox), max(0, -oy)))
    return _ink_on(colour)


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

    # Focus: parts of earlier steps dim to focus_dim while the current step is explained (blended over the build);
    # the release step lights everything again. Arrows touching the current step's boxes stay lit.
    focus, release = graphic.focus_dim, release_step(graphic)
    def now_boxes(s):
        return {n.id for n in nodes.values() if n.step == s or n.resolve_step == s}

    def lit(part_step, ids, s):
        return s == release or part_step == s or bool(ids & now_boxes(s))

    def bright(part_step, ids=frozenset()) -> float:
        if focus is None:
            return 1.0
        now = 1.0 if lit(part_step, ids, step) else focus
        before = 1.0 if part_step == step or step == 0 or lit(part_step, ids, step - 1) else focus
        return before + (now - before) * q

    # Boundaries first, behind everything: a soft tint, a dashed edge and a label tab at the top left.
    for group in graphic.diagram_groups or []:
        amount = shown(group.step)
        if amount <= 0:
            continue
        colour = tuple(int(group.color[k:k + 2], 16) for k in (1, 3, 5)) if group.color else GROUP
        rect = (left + (group.x - group.w / 2) * width_px, top + (group.y - group.h / 2) * height_px,
                left + (group.x + group.w / 2) * width_px, top + (group.y + group.h / 2) * height_px)
        layer = Image.new('RGBA', image.size)
        pen = ImageDraw.Draw(layer)
        pen.rounded_rectangle(rect, radius=max(6, fmt.height * 0.012), fill=colour + (18,))
        if group.dashed:
            _dashed_box(pen, rect, colour + (200,), max(2, line - 1), max(8, line * 4))
        else:
            pen.rounded_rectangle(rect, radius=max(6, fmt.height * 0.012), outline=colour + (200,), width=max(2, line - 1))
        size = max(small, round(fmt.height * 0.022))
        x, y = rect[0] + size * 0.6, rect[1] + size * 0.5
        if (group.icon or group.logo) and _glyph(layer, pen, group, x, y - size * 0.1, size * 1.3, colour + (255,)):
            x += size * 1.7
        font, box, said = _fit(pen, group.label, size, (rect[2] - x) * 0.95, size * 1.6, small, 'semi')
        pen.text((x - box[0], y + size * 0.58 - (box[1] + box[3]) / 2), said, font=font, fill=colour + (255,))
        if amount < 1:
            layer.putalpha(layer.getchannel('A').point(lambda v: round(v * amount)))
        image.alpha_composite(layer)
    draw = ImageDraw.Draw(image)
    dimmed = {}  # Edge layers by brightness, composited after the arrows.

    def pen_for(factor):
        if factor >= 0.999:
            return draw
        key = round(factor, 3)
        if key not in dimmed:
            dimmed[key] = Image.new('RGBA', image.size)
        return ImageDraw.Draw(dimmed[key])

    # Arrows first, under the boxes; their words last, over them, so a short arrow's word is never hidden.
    labels = []
    for edge in graphic.diagram_edges or []:
        amount = shown(edge.step)
        if amount <= 0:
            continue
        factor = bright(edge.step, {edge.source, edge.target})
        pen = pen_for(factor)
        path = _route(rects[edge.source], rects[edge.target], edge.route == 'elbow')
        length = _length(path)
        drawn = length * amount
        colour = (hue[edge.target] + (235,)) if cards else accent if edge.step == step else main[:3] + (215,)
        if edge.dashed:
            dash, at = max(6, line * 4), 0.0
            while at < drawn:
                pen.line(_slice(path, at, min(drawn, at + dash)), fill=colour, width=line)
                at += dash * 2
        elif board:
            from app.services.explainer_graphics import _wobble
            count = max(12, len(path) * 8)
            points = [_at(path, drawn * k / count) for k in range(count + 1)]
            pen.line(_wobble([(round(x), round(y)) for x, y in points], max(1.2, line * .35)), fill=colour, width=line, joint='curve')
        else:
            pen.line(_slice(path, 0, drawn), fill=colour, width=line, joint='curve')
        head = max(8, line * 4.5)
        if amount > 0.92:
            _arrowhead(pen, path[-1], path[-2], head, colour)
            if edge.both:
                _arrowhead(pen, path[0], path[1], head, colour)
        # Data flowing along a finished arrow: dots spaced evenly, moving one phase per state.
        if edge.flow and amount >= 1 and phase >= 0:
            spacing = max(24.0, fmt.height * 0.05)
            radius = max(3, line * 1.5)
            at = spacing * phase / FLOW_PHASES + head
            dot = (tint(hue[edge.target], (255, 255, 255), .45) + (255,)) if cards else accent  # Cards: the arrow's own colour, lighter.
            while at < length - head * 1.2:
                px, py = _at(path, at)
                pen.ellipse((px - radius, py - radius, px + radius, py + radius), fill=dot)
                at += spacing
        if edge.label and amount > 0.6:
            labels.append((edge, amount, factor, _at(path, length / 2)))
    for factor, layer in dimmed.items():
        layer.putalpha(layer.getchannel('A').point(lambda v, f=factor: round(v * f)))
        image.alpha_composite(layer)
    draw = ImageDraw.Draw(image)

    def label(edge, amount, factor, mid):  # An arrow's word, drawn after the boxes.
        alpha = min(1.0, (amount - 0.6) / 0.4) * factor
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
                path = _route(rects[edge.source], rects[edge.target], edge.route == 'elbow')
                pen_at = _at(path, _length(path) * amount)
                break
        else:
            pen_at = None
    # Boxes: fade in during their step, the current step's in the accent colour.
    for node in nodes.values():
        amount = shown(node.step)
        if amount <= 0:
            continue
        # Ruled out or revealed: r runs 0 -> 1 over the reveal step.
        r = 0.0 if node.resolve_step is None or step < node.resolve_step else (q if step == node.resolve_step else 1.0)
        wrong, right = node.resolve == 'wrong' and r > 0, node.resolve == 'right' and r > 0
        colour = _mix(hue[node.id], EMERALD, r) if node.resolve == 'right' else hue[node.id]
        strength = amount * bright(node.step, {node.id}) * (1 - 0.62 * r if node.resolve == 'wrong' else 1.0)
        layer = Image.new('RGBA', image.size)
        pen = ImageDraw.Draw(layer)
        rect = rects[node.id]
        brick, piece = node.shape == 'brick', node.shape == 'puzzle'
        # A box rises gently into place; a brick drops in from a brick's height above and snaps down; a puzzle piece
        # slides in from the right into its place, and a ruled-out piece is pushed down out of the slot it didn't fit.
        lift = -(1 - amount) * (rect[3] - rect[1]) * 1.1 if brick else 0 if piece else (1 - amount) * fmt.height * 0.01
        shift = (1 - amount) * (rect[2] - rect[0]) * 0.5 if piece else 0
        if piece and node.resolve == 'wrong':
            lift += r * (rect[3] - rect[1]) * 1.2
            shift += r * (rect[2] - rect[0]) * 0.05
        rect = (rect[0] + shift, rect[1] + lift, rect[2] + shift, rect[3] + lift)
        glowing = node.step == step or right
        outline = (EMERALD + (255,)) if right else accent if node.step == step else main
        left_in = 0.0
        tile = node.shape == 'tile'
        ink_words = None
        if brick or piece:
            base = _mix(colour, EMERALD, r) if right else colour
            # The brick or piece being talked about is outlined in a pale tint of its own colour (never the frame's accent).
            glow = (EMERALD + (255,)) if right else (tint(base, (255, 255, 255), .7) + (255,)) if node.step == step else None
            ink_words = _brick(pen, rect, base, glow, line) if brick else _puzzle(layer, rect, base, glow, line)
        elif cards:  # A lit card in the box's own colour, glowing while it is the step being talked about.
            left_in = card(layer, rect, colour, glowing, max(2, round(line * 0.9)), node.shape == 'round')
            pen = ImageDraw.Draw(layer)
        else:
            _shape(pen, node if not tile else node.model_copy(update={'shape': 'round'}), rect, fill, outline, max(2, round(line * 0.9)))
        if board and node.shape in ('box', 'round', 'tile'):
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
        text_top = rect[1]
        ink = ink_words if brick or piece else (colour + (255,)) if cards else outline
        mark = box_h * 0.36 if node.resolve else 0  # Room on the right for the cross or tick of a reveal.
        if tile:  # A big icon at the top, the words centred under it.
            size = min(box_h * 0.44, (rect[2] - rect[0]) * 0.42)
            if _glyph(layer, pen, node, (rect[0] + rect[2]) / 2 - size / 2, rect[1] + box_h * 0.1, size, ink):
                text_top = rect[1] + box_h * 0.1 + size
        elif node.icon or node.logo:  # The icon on the left, the words in the room to its right.
            gap = (rect[2] - rect[0]) * .05
            size = min(box_h * .46, (rect[2] - rect[0]) * .2)
            icon_x = rect[0] + left_in + gap
            _glyph(layer, pen, node, icon_x, (rect[1] + rect[3]) / 2 - size / 2, size, ink)
            inner_x = icon_x + size + gap * .8
            inner_w = rect[2] - gap - inner_x
        elif node.badge:  # A filled circle with a letter (a quiz option's A, B, C), the words to its right.
            gap = (rect[2] - rect[0]) * .05
            size = min(box_h * .5, (rect[2] - rect[0]) * .2)
            cx, cy = rect[0] + left_in + gap + size / 2, (rect[1] + rect[3]) / 2
            pen.ellipse((cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2), fill=(colour + (255,)) if cards else outline)
            pen.text((cx, cy), node.badge, font=_font(node.badge, round(size * .56), 'semi'), fill=(11, 18, 32, 255), anchor='mm')
            inner_x = cx + size / 2 + gap * .8
            inner_w = rect[2] - gap - inner_x
        elif left_in:
            inner_x, inner_w = inner_x + left_in / 2, inner_w - left_in / 2
        if piece:  # Clear of the socket on the left.
            inner_x = rect[0] + box_h * (PUZZLE_KNOB + 0.12)
            inner_w = rect[2] - (rect[2] - rect[0]) * 0.04 - inner_x
        inner_w -= mark
        area = rect[3] - text_top
        # The words as one block, centred in the box (under a tile's icon): the title (wrapping to two lines before it is
        # ever cut short), then the second line in a lighter weight (a ruled-out box's reason in its place).
        sub = node.resolve_note if wrong and node.resolve_note else node.sub
        sub_font, sub_lines = _wrap(pen, sub, max(small, round(box_h * (0.13 if tile else 0.17 if cards else 0.2))), inner_w, area * 0.4, small) if sub else (None, [])
        room = area * (0.86 if not sub_lines else 0.78 - 0.17 * len(sub_lines))
        if node.label_size:  # One size for every card (a quiz's options): wraps to two lines, never shrinks.
            font, label_lines = _wrap_fixed(pen, node.label, max(small, round(node.label_size * fmt.height / 1080)), inner_w, 'semi')
        else:
            font, label_lines = _wrap(pen, node.label, max(small, round(box_h * (0.16 if tile else 0.27 if cards else 0.3))), inner_w, room, small, 'semi')
        left = cards and bool(node.icon or node.logo or node.badge) and not tile and not brick and not piece  # Beside an icon the words line up on its right, as in an app.
        rows = [(said, font.size, 'semi', ink_words or words, False) for said, _ in label_lines]
        sub_fill = ink_words[:3] + (215,) if brick or piece else (tint(colour, (255, 255, 255), .55) + (255,)) if cards else quiet
        rows += [(said, sub_font.size, 'regular', (253, 164, 175, 255) if wrong and node.resolve_note else sub_fill, wrong and bool(node.resolve_note)) for said, _ in sub_lines]
        gap = box_h * 0.05 if sub_lines else 0
        text_bottom = rect[3] - box_h * 0.15 if brick or piece else rect[3]  # Above a brick's or piece's darker base.
        rows, gap = _inside(pen, rows, gap, inner_w, text_bottom - text_top - box_h * 0.16)
        heights = [size * 1.18 for _, size, _, _, _ in rows]
        y = text_top + (text_bottom - text_top) / 2 - (sum(heights) + gap) / 2
        overlay = Image.new('RGBA', image.size) if node.resolve and r > 0 else None
        for index, ((said, size, weight, colour_of_row, on_top), height) in enumerate(zip(rows, heights)):
            if index == len(label_lines):
                y += gap
            middle = y + height / 2
            x = inner_x if left else inner_x + inner_w / 2
            (ImageDraw.Draw(overlay) if on_top else pen).text((x, middle), said, font=_font(said, size, weight), fill=colour_of_row, anchor='lm' if left else 'mm')
            y += height
        if strength < 1:
            layer.putalpha(layer.getchannel('A').point(lambda v: round(v * strength)))
        image.alpha_composite(layer)
        if overlay is not None:  # The cross or tick of a reveal (and a ruled-out box's reason), at full strength over the faded box.
            mark_pen = ImageDraw.Draw(overlay)
            d = mark * 0.82
            cx, cy = rect[2] - mark * 0.62, (rect[1] + rect[3]) / 2
            tone = CORAL if node.resolve == 'wrong' else EMERALD
            mark_pen.ellipse((cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2), fill=tone + (255,))
            draw_icon(mark_pen, 'cross' if node.resolve == 'wrong' else 'tick', cx - d * 0.36, cy - d * 0.36, d * 0.72, (11, 18, 32, 255), max(2, round(d * 0.1)))
            seen = r * amount * bright(node.step, {node.id}) ** 0.5
            if seen < 1:
                overlay.putalpha(overlay.getchannel('A').point(lambda v: round(v * seen)))
            image.alpha_composite(overlay)
    for entry in labels:
        label(*entry)
    if board and pen_at:
        from app.services.board_graphics import pen
        pen(image, graphic.style, pen_at, fmt.height)
    return image


def _inside(draw, rows, gap, width: float, height: float):
    """A box's words kept inside it: if the wrapped title and second line together are wider or taller than the room
    (a long title on two lines over a second line, in a short box), every row shrinks by the same amount until they fit,
    so nothing spills past the border. Returns the rows and the gap between title and second line."""
    if not rows or width <= 0 or height <= 0:
        return rows, gap
    wide = max(draw.textlength(said, font=_font(said, size, weight)) for said, size, weight, _, _ in rows)
    tall = sum(size * 1.18 for _, size, _, _, _ in rows) + gap
    scale = min(1.0, width / max(wide, 1e-6), height / max(tall, 1e-6))
    if scale >= 1:
        return rows, gap
    return [(said, max(6, int(size * scale)), weight, fill, top) for said, size, weight, fill, top in rows], gap * scale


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
    from app.services.board_graphics import STYLES
    if item.graphic.style in STYLES:  # On a board: drawn from the same parts in handwriting (sprite_parts.on_board).
        from app.services.sprite_parts import on_board, smooth
        return smooth(on_board(_parts, item.graphic.style), item, fmt, progress)
    return _smooth(_draw_parts, item, fmt, progress)


# Parts: a diagram state as a list of layers (a boundary, an arrow as far as it has drawn, its dots, a box, a reveal's
# mark, an arrow's word), each drawn at rest and then laid on with a strength and an offset. The CPU picture composites
# them here; the GPU engine gets each distinct layer once as a small sprite (sprite_sheet) and lays them per frame, so the
# export never redraws a whole picture per state. On a board the boxes are outlined by hand, the arrows wobble, their
# words sit above them without a backing and the pen is one more part, moved to where the arrow being drawn has reached.
Part = tuple  # (key, paint(layer), strength, dx, dy)


def _parts(item: Text, fmt: Format, progress: float) -> list:
    graphic = item.graphic
    if not graphic.comparison_labels:
        return _ordinary_parts(item, fmt, progress)
    states_for_item = states(item)
    step, build, _ = states_for_item[round(progress * (len(states_for_item) - 1))]
    triggered = step == step_count(graphic) - 1
    amount = _ease(build / (BUILD_STATES - 1)) if triggered else 0
    # No canvas of its own: the comparison replaces the diagram on screen (placeComparison ends the diagram as it begins),
    # so it sits on the project's own background or video like any graphic.
    _, _, _, bounds, _, _, accent = _frame(item, fmt)
    parts = []
    middle = (bounds[0] + bounds[2]) / 2
    def divider(layer):
        ImageDraw.Draw(layer).line((middle, bounds[1] + fmt.height * .08, middle, bounds[3] - fmt.height * .08),
                                   fill=accent[:3] + (120,), width=max(1, fmt.width // 550))
    parts.append((('comparison-divider',), divider, 1, 0, 0))
    nodes = [node.model_copy(update={'label_size': max(8, round(node.label_size * .65)) if node.label_size else None})
             for node in graphic.diagram_nodes]
    changed = graphic.comparison_labels

    def pane(offset, labels):
        panel = graphic.model_copy(update={'comparison_labels': None, 'width': graphic.width * .48,
                'to': (graphic.to[0] + offset * graphic.width, graphic.to[1]), 'step_times': None,
                'diagram_nodes': [node.model_copy(update={'label': labels.get(node.id, node.label)}) for node in nodes]})
        return item.model_copy(update={'graphic': panel})

    def is_changed(key):
        return key[0] in ('node', 'mark') and key[1] in changed

    parts += [(('left', key), *rest) for key, *rest in _ordinary_parts(pane(-.25, {}), fmt, 1)]
    # The right side waits with a "?" in each box that will change, so the two sides differ from the start,
    # and the new label crosses in on the cue word.
    waiting = pane(.25, {key: '?' for key in changed})
    for key, paint, strength, *placement in _ordinary_parts(waiting, fmt, 1):
        fade = (1 - amount) if is_changed(key) else 1
        if strength * fade > 0:
            parts.append((('right', key), paint, strength * fade, *placement))
    if amount:
        answer = pane(.25, changed)
        parts += [(('right-new', key), paint, strength * amount, *placement)
                  for key, paint, strength, *placement in _ordinary_parts(answer, fmt, 1) if is_changed(key)]
        _, _, _, (left, top, right, bottom), _, _, accent = _frame(answer, fmt)
        for node in nodes:
            if node.id not in changed:
                continue
            x, y = left + node.x * (right-left), top + node.y * (bottom-top)
            w, h = node.w * (right-left) / 2, node.h * (bottom-top) / 2
            def outline(layer, box=(x-w, y-h, x+w, y+h)):
                ImageDraw.Draw(layer).rounded_rectangle(box, radius=max(2, fmt.height // 75),
                                                        outline=accent, width=max(2, fmt.height // 120))
            parts.append((('comparison-highlight', node.id), outline, amount, 0, 0))
    return parts


def _ordinary_parts(item: Text, fmt: Format, progress: float) -> list:
    graphic, _, _, (left, top, right, bottom), panel, main, accent = _frame(item, fmt)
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
    board = graphic.style in STYLES
    fill = (0, 0, 0, 0) if board else (30, 34, 44, 240) if not panel else (min(255, panel[0] + 30), min(255, panel[1] + 30), min(255, panel[2] + 36), 248)
    words = main if board else (255, 255, 255, 255)
    quiet = main[:3] + (190,) if board else (205, 210, 220, 255)
    parts = []
    if panel:
        box, radius = (left, top, right, bottom), max(5, (bottom - top) // 24)
        parts.append((('panel', box, panel), lambda layer: ImageDraw.Draw(layer).rounded_rectangle(box, radius=radius, fill=panel), 1.0, 0, 0))

    def shown(part_step: int) -> float:
        return 1.0 if part_step < step else q if part_step == step else 0.0

    focus, release = graphic.focus_dim, release_step(graphic)
    def now_boxes(s):
        return {n.id for n in nodes.values() if n.step == s or n.resolve_step == s}

    def lit(part_step, ids, s):
        return s == release or part_step == s or bool(ids & now_boxes(s))

    def bright(part_step, ids=frozenset()) -> float:
        if focus is None:
            return 1.0
        now = 1.0 if lit(part_step, ids, step) else focus
        before = 1.0 if part_step == step or step == 0 or lit(part_step, ids, step - 1) else focus
        return before + (now - before) * q

    for index, group in enumerate(graphic.diagram_groups or []):
        amount = shown(group.step)
        if amount <= 0:
            continue
        def paint(layer, group=group):
            colour = tuple(int(group.color[k:k + 2], 16) for k in (1, 3, 5)) if group.color else GROUP
            rect = (left + (group.x - group.w / 2) * width_px, top + (group.y - group.h / 2) * height_px,
                    left + (group.x + group.w / 2) * width_px, top + (group.y + group.h / 2) * height_px)
            pen = ImageDraw.Draw(layer)
            pen.rounded_rectangle(rect, radius=max(6, fmt.height * 0.012), fill=colour + (18,))
            if group.dashed:
                _dashed_box(pen, rect, colour + (200,), max(2, line - 1), max(8, line * 4))
            else:
                pen.rounded_rectangle(rect, radius=max(6, fmt.height * 0.012), outline=colour + (200,), width=max(2, line - 1))
            size = max(small, round(fmt.height * 0.022))
            x, y = rect[0] + size * 0.6, rect[1] + size * 0.5
            if (group.icon or group.logo) and _glyph(layer, pen, group, x, y - size * 0.1, size * 1.3, colour + (255,)):
                x += size * 1.7
            font, box, said = _fit(pen, group.label, size, (rect[2] - x) * 0.95, size * 1.6, small, 'semi')
            pen.text((x - box[0], y + size * 0.58 - (box[1] + box[3]) / 2), said, font=font, fill=colour + (255,))
        parts.append((('group', index), paint, amount, 0, 0))

    lines, dimmed, labels = [], [], []
    for index, edge in enumerate(graphic.diagram_edges or []):
        amount = shown(edge.step)
        if amount <= 0:
            continue
        factor = bright(edge.step, {edge.source, edge.target})
        path = _route(rects[edge.source], rects[edge.target], edge.route == 'elbow')
        length = _length(path)
        colour = (hue[edge.target] + (235,)) if cards else accent if edge.step == step else main[:3] + (215,)
        head = max(8, line * 4.5)
        drawn = round(amount, 4)
        def paint(layer, edge=edge, path=path, length=length, colour=colour, drawn=drawn):
            pen = ImageDraw.Draw(layer)
            reach = length * drawn
            if edge.dashed:
                dash, at = max(6, line * 4), 0.0
                while at < reach:
                    pen.line(_slice(path, at, min(reach, at + dash)), fill=colour, width=line)
                    at += dash * 2
            elif board:
                from app.services.explainer_graphics import _wobble
                count = max(12, len(path) * 8)
                points = [_at(path, reach * k / count) for k in range(count + 1)]
                pen.line(_wobble([(round(x), round(y)) for x, y in points], max(1.2, line * .35)), fill=colour, width=line, joint='curve')
            else:
                pen.line(_slice(path, 0, reach), fill=colour, width=line, joint='curve')
            if drawn > 0.92:
                _arrowhead(pen, path[-1], path[-2], head, colour)
                if edge.both:
                    _arrowhead(pen, path[0], path[1], head, colour)
        (lines if factor >= 0.999 else dimmed).append((('edge', index, drawn, colour), paint, factor, 0, 0))
        if edge.flow and amount >= 1 and phase >= 0:
            dot = (tint(hue[edge.target], (255, 255, 255), .45) + (255,)) if cards else accent
            def dots(layer, path=path, length=length, dot=dot, phase=phase):
                pen = ImageDraw.Draw(layer)
                spacing, radius = max(24.0, fmt.height * 0.05), max(3, line * 1.5)
                at = spacing * phase / FLOW_PHASES + head
                while at < length - head * 1.2:
                    px, py = _at(path, at)
                    pen.ellipse((px - radius, py - radius, px + radius, py + radius), fill=dot)
                    at += spacing
            (lines if factor >= 0.999 else dimmed).append((('dots', index, phase, dot), dots, factor, 0, 0))
        if edge.label and amount > 0.6:
            mid = _at(path, length / 2)
            def paint_label(layer, edge=edge, mid=mid):
                pen = ImageDraw.Draw(layer)
                font, box, text = _fit(pen, edge.label, max(small, round(fmt.height * 0.022)), width_px * 0.4, fmt.height * 0.05, small, 'semi')
                tw, th = box[2] - box[0], box[3] - box[1]
                pad = max(4, round(fmt.height * 0.006))
                if not board:
                    pen.rounded_rectangle((mid[0] - tw / 2 - pad, mid[1] - th / 2 - pad, mid[0] + tw / 2 + pad, mid[1] + th / 2 + pad), radius=pad, fill=(12, 14, 18, 225), outline=(hue[edge.target] + (220,)) if cards else None, width=max(1, line // 2))
                lift = th * .9 if board else 0  # On a board the words sit just above the line.
                pen.text((mid[0] - tw / 2 - box[0], mid[1] - th / 2 - box[1] - lift), text, font=font, fill=words if board else (255, 255, 255, 255))
            labels.append((('label', index), paint_label, min(1.0, (amount - 0.6) / 0.4) * factor, 0, 0))
    # As _draw: the arrows at full strength first, then the dimmed ones over them, grouped by how dim.
    parts += lines + sorted(dimmed, key=lambda p: [round(d[2], 3) for d in dimmed].index(round(p[2], 3)))

    for node in nodes.values():
        amount = shown(node.step)
        if amount <= 0:
            continue
        r = 0.0 if node.resolve_step is None or step < node.resolve_step else (q if step == node.resolve_step else 1.0)
        r = round(r, 4)
        wrong, right = node.resolve == 'wrong' and r > 0, node.resolve == 'right' and r > 0
        strength = amount * bright(node.step, {node.id}) * (1 - 0.62 * r if node.resolve == 'wrong' else 1.0)
        rest = rects[node.id]
        brick, piece = node.shape == 'brick', node.shape == 'puzzle'
        lift = -(1 - amount) * (rest[3] - rest[1]) * 1.1 if brick else 0 if piece else (1 - amount) * fmt.height * 0.01
        shift = (1 - amount) * (rest[2] - rest[0]) * 0.5 if piece else 0
        if graphic.spread_step is not None:
            spread = shown(graphic.spread_step)
            shift += (0.5 - node.x) * width_px * 0.32 * (1 - spread)
        if piece and node.resolve == 'wrong':
            lift += r * (rest[3] - rest[1]) * 1.2
            shift += r * (rest[2] - rest[0]) * 0.05
        current = node.step == step
        mix = r if node.resolve == 'right' else 0.0
        def paint(layer, node=node, rect=rest, current=current, mix=mix, wrong=wrong, right=right):
            _node(layer, node, rect, current, mix, wrong, right, hue[node.id], cards, fill, main, accent, words, quiet, line, small, fmt, board=board, paper=graphic.style == 'warm-paper')
        parts.append((('node', node.id, current, mix, wrong, right), paint, strength, shift, lift))
        if node.resolve and r > 0:
            def mark(layer, node=node, rect=rest, current=current, mix=mix, wrong=wrong, right=right):
                reason = (lambda target: _node(target, node, rect, current, mix, wrong, right, hue[node.id], cards, fill, main, accent, words, quiet, line, small, fmt, reason_only=True, board=board)) if wrong and node.resolve_note else None
                _mark(layer, node, rect, fmt, small, reason)
            parts.append((('mark', node.id, current, mix, wrong), mark, r * amount * bright(node.step, {node.id}) ** 0.5, shift, lift))
    parts += labels
    if graphic.style in ('chalkboard', 'whiteboard'):  # The chalk stick or marker at the tip of the arrow being drawn, drawn once and moved there.
        for edge in graphic.diagram_edges or []:
            amount = shown(edge.step)
            if 0 < amount < 1:
                path = _route(rects[edge.source], rects[edge.target], edge.route == 'elbow')
                parts.append(pen_part(graphic.style, _at(path, _length(path) * amount), fmt))
                break
    return parts


def pen_part(style: str, tip, fmt: Format):
    """board_graphics.pen as a part: drawn at a fixed spot and moved to `tip` in whole pixels of the finished frame
    (even ones here, drawn at twice the size), so the GPU reuses one sprite wherever the pen goes."""
    from app.services.board_graphics import pen
    home = fmt.width // 4 * 2, fmt.height // 4 * 2
    dx, dy = round((tip[0] - home[0]) / 2) * 2, round((tip[1] - home[1]) / 2) * 2
    return (('pen', style, home), lambda layer: pen(layer, style, home, fmt.height), 1.0, dx, dy)


def _draw_parts(item: Text, fmt: Format, progress: float) -> Image.Image:
    """The CPU picture of one state, from its parts (the same layers the GPU engine lays as sprites)."""
    from app.services.sprite_parts import compose
    return compose(_parts(item, fmt, progress), (fmt.width, fmt.height))


def _node(target, node, rect, current, mix, wrong, right, hue, cards, fill, main, accent, words, quiet, line, small, fmt, reason_only=False, board=False, paper=False):
    """One box at rest, as _draw draws it. A ruled-out box's reason is drawn apart (reason_only), with its mark over the
    faded box: then the box itself goes to a scratch layer and only the reason to `target`."""
    layer = Image.new('RGBA', target.size) if reason_only else target
    pen = ImageDraw.Draw(layer)
    colour = _mix(hue, EMERALD, mix) if node.resolve == 'right' else hue
    brick, piece, tile = node.shape == 'brick', node.shape == 'puzzle', node.shape == 'tile'
    glowing = current or right
    outline = (EMERALD + (255,)) if right else accent if current else main
    left_in, ink_words = 0.0, None
    if brick or piece:
        base = _mix(colour, EMERALD, mix) if right else colour
        glow = (EMERALD + (255,)) if right else (tint(base, (255, 255, 255), .7) + (255,)) if current else None
        ink_words = _brick(pen, rect, base, glow, line) if brick else _puzzle(layer, rect, base, glow, line)
    elif cards:
        left_in = card(layer, rect, colour, glowing, max(2, round(line * 0.9)), node.shape == 'round')
        pen = ImageDraw.Draw(layer)
    else:
        _shape(pen, node if not tile else node.model_copy(update={'shape': 'round'}), rect, fill, outline, max(2, round(line * 0.9)))
    if paper and node.shape in ('box', 'round', 'tile'):
        x0, y0, x1, y1 = rect
        cut = [(x0, y0 + line), (x1 - line, y0), (x1, y1 - line), (x0 + line, y1)]
        pen.polygon([(x + line * 1.8, y + line * 2.3) for x, y in cut], fill=(80, 57, 41, 95))
        pen.polygon(cut, fill=tint(colour, (255, 245, 223), .77) + (255,), outline=main)
    elif board and node.shape in ('box', 'round', 'tile'):
        # The outline redrawn by hand (a slight wobble) in place of the clean one, as _draw does.
        from app.services.explainer_graphics import _wobble
        layer.paste((0, 0, 0, 0), (0, 0, layer.width, layer.height))
        x0, y0, x1, y1 = rect
        ring = [(x0 + (x1 - x0) * k / 10, y0) for k in range(11)] + [(x1, y0 + (y1 - y0) * k / 6) for k in range(1, 7)] + \
               [(x1 - (x1 - x0) * k / 10, y1) for k in range(1, 11)] + [(x0, y1 - (y1 - y0) * k / 6) for k in range(1, 7)]
        pen = ImageDraw.Draw(layer)
        pen.line(_wobble([(round(x), round(y)) for x, y in ring], max(1.2, line * .4)), fill=outline, width=max(2, round(line * 0.9)), joint='curve')
    inner_w = (rect[2] - rect[0]) * (0.62 if node.shape == 'person' and not cards else 0.86)
    inner_x = rect[0] + (rect[2] - rect[0]) * (0.34 if node.shape == 'person' and not cards else 0.07)
    box_h = rect[3] - rect[1]
    text_top = rect[1]
    ink = ink_words if brick or piece else (colour + (255,)) if cards else outline
    mark = box_h * 0.36 if node.resolve else 0
    if tile:
        size = min(box_h * 0.44, (rect[2] - rect[0]) * 0.42)
        if _glyph(layer, pen, node, (rect[0] + rect[2]) / 2 - size / 2, rect[1] + box_h * 0.1, size, ink):
            text_top = rect[1] + box_h * 0.1 + size
    elif node.icon or node.logo:
        gap = (rect[2] - rect[0]) * .05
        size = min(box_h * .46, (rect[2] - rect[0]) * .2)
        icon_x = rect[0] + left_in + gap
        _glyph(layer, pen, node, icon_x, (rect[1] + rect[3]) / 2 - size / 2, size, ink)
        inner_x = icon_x + size + gap * .8
        inner_w = rect[2] - gap - inner_x
    elif node.badge:
        gap = (rect[2] - rect[0]) * .05
        size = min(box_h * .5, (rect[2] - rect[0]) * .2)
        cx, cy = rect[0] + left_in + gap + size / 2, (rect[1] + rect[3]) / 2
        pen.ellipse((cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2), fill=(colour + (255,)) if cards else outline)
        pen.text((cx, cy), node.badge, font=_font(node.badge, round(size * .56), 'semi'), fill=(11, 18, 32, 255), anchor='mm')
        inner_x = cx + size / 2 + gap * .8
        inner_w = rect[2] - gap - inner_x
    elif left_in:
        inner_x, inner_w = inner_x + left_in / 2, inner_w - left_in / 2
    if piece:
        inner_x = rect[0] + box_h * (PUZZLE_KNOB + 0.12)
        inner_w = rect[2] - (rect[2] - rect[0]) * 0.04 - inner_x
    inner_w -= mark
    area = rect[3] - text_top
    sub = node.resolve_note if wrong and node.resolve_note else node.sub
    sub_font, sub_lines = _wrap(pen, sub, max(small, round(box_h * (0.13 if tile else 0.17 if cards else 0.2))), inner_w, area * 0.4, small) if sub else (None, [])
    room = area * (0.86 if not sub_lines else 0.78 - 0.17 * len(sub_lines))
    if node.label_size:
        font, label_lines = _wrap_fixed(pen, node.label, max(small, round(node.label_size * fmt.height / 1080)), inner_w, 'semi')
    else:
        font, label_lines = _wrap(pen, node.label, max(small, round(box_h * (0.16 if tile else 0.27 if cards else 0.3))), inner_w, room, small, 'semi')
    left = cards and bool(node.icon or node.logo or node.badge) and not tile and not brick and not piece
    rows = [(said, font.size, 'semi', ink_words or words, False) for said, _ in label_lines]
    sub_fill = ink_words[:3] + (215,) if brick or piece else (tint(colour, (255, 255, 255), .55) + (255,)) if cards else quiet
    rows += [(said, sub_font.size, 'regular', sub_fill, wrong and bool(node.resolve_note)) for said, _ in sub_lines]
    gap = box_h * 0.05 if sub_lines else 0
    text_bottom = rect[3] - box_h * 0.15 if brick or piece else rect[3]
    rows, gap = _inside(pen, rows, gap, inner_w, text_bottom - text_top - box_h * 0.16)
    heights = [size * 1.18 for _, size, _, _, _ in rows]
    y = text_top + (text_bottom - text_top) / 2 - (sum(heights) + gap) / 2
    words_pen = ImageDraw.Draw(target)
    for index, ((said, size, weight, colour_of_row, on_top), height) in enumerate(zip(rows, heights)):
        if index == len(label_lines):
            y += gap
        if on_top == reason_only:  # A ruled-out box's reason is drawn with its mark, at full strength over the faded box.
            words_pen.text((inner_x if left else inner_x + inner_w / 2, y + height / 2), said, font=_font(said, size, weight), fill=(253, 164, 175, 255) if on_top else colour_of_row, anchor='lm' if left else 'mm')
        y += height


def _mark(layer, node, rect, fmt, small, reason=None):
    """A reveal's cross or tick at the box's right (and, for a ruled-out box, its reason: `reason` draws it)."""
    if reason:
        reason(layer)
    pen = ImageDraw.Draw(layer)
    box_h = rect[3] - rect[1]
    mark = box_h * 0.36
    d = mark * 0.82
    cx, cy = rect[2] - mark * 0.62, (rect[1] + rect[3]) / 2
    tone = CORAL if node.resolve == 'wrong' else EMERALD
    pen.ellipse((cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2), fill=tone + (255,))
    draw_icon(pen, 'cross' if node.resolve == 'wrong' else 'tick', cx - d * 0.36, cy - d * 0.36, d * 0.72, (11, 18, 32, 255), max(2, round(d * 0.1)))



def sprite_sheet(item: Text, fmt: Format, fps: int, total: int, folder, prefix: str) -> dict:
    """The GPU engine's diagram (sprite_parts.sheet): each distinct box, arrow and word drawn once as a small sprite."""
    from app.services import explainer_graphics as eg
    from app.services.sprite_parts import post_for, sheet
    item = eg._clocked(item)
    return sheet(item, fmt, fps, total, folder, prefix, _parts, eg.state_count, eg.state_at, post_for(item.graphic, fmt))
