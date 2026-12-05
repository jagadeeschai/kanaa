"""Readable step lists and event-aligned cached states, shared by every renderer."""
from __future__ import annotations

import re

import numpy as np
from PIL import Image
from app.services.card_graphics import STYLE as CARDS, card, colour_of
from app.services.chart_graphics import _fit, _font, _frame, _smooth, clusters, least, number


def step_starts(item):
    count = len(item.graphic.steps)
    duration = min(item.length, item.enter.duration) if item.enter else .65
    defaults = [index * max(0, duration - .18) / max(1, count - 1) for index in range(count)]
    # Trimming the clip shorter must not make the project invalid: a tapped time past the end is simply not used.
    timed = [at for at in item.graphic.step_times or [] if at < item.length]
    if timed:
        # A partially tapped list leaves the remaining steps evenly spaced after the last tap.
        remaining = count - len(timed)
        return list(timed) + [timed[-1] + (item.length - timed[-1]) * (i + 1) / (remaining + 1) for i in range(remaining)]
    return defaults


def build_seconds(item) -> float:
    """How long a step takes to appear: a quick slide, or on a board the time a line takes to be written."""
    from app.services.board_graphics import STYLES, WRITE_SECONDS
    return WRITE_SECONDS if item.graphic.style in STYLES else .18


def step_states(item, fps):
    """At most 81 states, including every exact event. Never quantise an event to an earlier frame."""
    starts = step_starts(item)
    times = {0.0}
    build = build_seconds(item)
    for index, at in enumerate(starts):
        end = min(item.length - 1e-8, at + build, starts[index + 1] if index + 1 < len(starts) else item.length)
        for n in range(10):
            times.add(at + (end - at) * n / 9)
    return sorted(times)


def wrapped(draw, text, size, width, height, smallest, weight='bold'):
    """Two lines maximum, breaking on words where possible and only whole letters otherwise."""
    size = max(smallest, size)
    while size > smallest and draw.textbbox((0, 0), 'கஊ', font=_font(text, size, weight))[3] * 2 > height:
        size -= 1
    font = _font(text, size, weight)
    sample = draw.textbbox((0, 0), 'கஊ', font=font)
    if (sample[3] - sample[1]) * 2 + 2 > height:
        return [_fit(draw, text, size, width, height, smallest, weight)]
    if draw.textbbox((0, 0), text, font=font)[2] <= width:
        return [_fit(draw, text, size, width, height, smallest, weight)]
    letters = clusters(text); cut = 0
    for i in range(1, len(letters) + 1):
        if draw.textbbox((0, 0), ''.join(letters[:i]), font=font)[2] > width: break
        cut = i
    prefix = ''.join(letters[:max(1, cut)])
    space = prefix.rfind(' ')
    # Break between words whenever the first line has one; only a single long word is broken between letters.
    if space > 0 and cut < len(letters): cut = len(clusters(prefix[:space]))
    elif ' ' in text.strip() and cut < len(letters): cut = len(clusters(text[:text.index(' ', 1)]))  # First word too wide: shrink it, don't split it.
    cut = max(1, cut)
    return [_fit(draw, ''.join(letters[:cut]).strip(), size, width, height // 2, smallest, weight),
            _fit(draw, ''.join(letters[cut:]).strip(), size, width, height // 2, smallest, weight)]


OWN_NUMBER = re.compile(r'^\s*(\d{1,3})[.):]?\s+(?=\S)')


def own_number(text: str) -> tuple[str | None, str]:
    """A step written with its own number ("7 Dynamic tables…", "3. Fail-safe…"): the number, shown in the badge in place
    of a dot or a count, and the words without it, so a step never reads as a bullet and then a number."""
    found = OWN_NUMBER.match(text)
    return (found.group(1), text[found.end():]) if found else (None, text)


def _draw_steps(item, fmt, local):
    graphic, image, draw, (left, top, right, bottom), _, main, accent = _frame(item, fmt)
    starts = step_starts(item); current = max((i for i, at in enumerate(starts) if local >= at), default=-1)
    pending_pen = None
    small = max(18, least(fmt)); pad = max(6, round(fmt.height * .02))
    row_h = (bottom - top - 2 * pad) / len(starts); badge = max(small, min(round(row_h * .65), round(fmt.height * .046)))
    # Text grows with the room each step has (3 steps in a tall panel read large), but never past a title's size.
    size = max(small, round(item.size * fmt.height / 1080), min(round(row_h * .3), round(fmt.height * .065) * item.size // 44))
    badge = max(badge, min(round(size * 1.35), round(row_h * .8)))
    for index, (text, at) in enumerate(zip(graphic.steps, starts)):
        if local < at: continue
        # A visible first state at the exact event, then a short slide/fade. Previous states contain no pixels for it.
        # On a board the line is written instead: no slide, the pen reveals it from left to right.
        from app.services.board_graphics import STYLES, write_mask
        board = graphic.style in STYLES
        q = min(1, max(.08, (local - at) / build_seconds(item))); opacity = 255 if board else round(255 * q)
        layer = Image.new('RGBA', image.size); from PIL import ImageDraw
        pen = ImageDraw.Draw(layer)
        y = top + pad + row_h * index; slide = 0 if board else round((1 - q) * pad)
        ink = accent if graphic.highlight_current and index == current else main
        own, text = own_number(text)
        cards = graphic.style == CARDS
        if cards:  # Each step its own lit card, a filled badge in its colour; the step being talked about glows.
            hue = colour_of(index)
            line = max(2, round(fmt.height * .002))
            left_in = card(layer, (left + pad + slide, y + row_h * .08, right - pad + slide, y + row_h * .92), hue, index == current, line)
            pen = ImageDraw.Draw(layer)
            ink = (255, 255, 255, 255)
            cx, cy = left + pad * 2 + left_in + badge / 2 + slide, y + row_h / 2
            pen.ellipse((cx - badge / 2, cy - badge / 2, cx + badge / 2, cy + badge / 2), fill=hue + (255,))
            if not graphic.step_bullets or own:
                f, box, label = _fit(pen, own or number(index + 1, graphic), max(small, round(badge * .5)), badge * .7, badge * .75, small)
                pen.text((cx - (box[2] - box[0]) / 2 - box[0], cy - (box[3] - box[1]) / 2 - box[1]), label, font=f, fill=(14, 18, 28, 255))
            x = left + pad * 3 + left_in + badge + slide
        elif graphic.step_bullets and own is None:
            r = max(2, badge // 7); pen.ellipse((left + pad + badge // 2 - r, y + row_h / 2 - r, left + pad + badge // 2 + r, y + row_h / 2 + r), fill=ink)
        else:
            cy = y + row_h / 2; pen.ellipse((left + pad, cy - badge / 2, left + pad + badge, cy + badge / 2), outline=ink, width=max(1, round(fmt.height * .002)))
            f, box, label = _fit(pen, own or number(index + 1, graphic), max(small, round(badge * .55)), badge * .75, badge * .8, small)
            pen.text((left + pad + (badge - box[2] + box[0]) / 2 - box[0], cy - (box[3] - box[1]) / 2 - box[1]), label, font=f, fill=ink)
        if not cards:
            x = left + pad * 2 + badge + slide
        lines = wrapped(pen, text, round(size * .88) if cards else size, right - pad * (2 if cards else 1) - x, row_h * (.8 if cards else 1) - 2, small, 'semi' if cards else 'bold')
        heights = [box[3] - box[1] for _, box, _ in lines]; gap = max(1, round(fmt.height * .003))
        ty = y + (row_h - sum(heights) - gap * (len(lines) - 1)) / 2
        for (font, box, shown), height in zip(lines, heights):
            pen.text((x - box[0], ty - box[1]), shown, font=font, fill=ink); ty += height + gap
        if board:
            share = min(1, (local - at) / build_seconds(item))
            write_mask(layer, left + pad, right - pad, share, soft=max(4, fmt.height * .01))
            if share < 1:  # The pen at the end of what is written so far.
                written = np.asarray(layer.getchannel('A'))
                columns = np.nonzero(written.max(axis=0) > 40)[0]
                if len(columns):
                    tip_x = float(columns[-1])
                    column = np.nonzero(written[:, int(tip_x)] > 40)[0]
                    pending_pen = (tip_x, float(column.mean()) if len(column) else y + row_h / 2)
        else:
            layer.putalpha(layer.getchannel('A').point(lambda a: round(a * opacity / 255)))
        image.alpha_composite(layer)
    if pending_pen:
        from app.services.board_graphics import pen
        pen(image, graphic.style, pending_pen, fmt.height)
    return image


def render_steps(item, fmt, progress):
    times = step_states(item, fmt.fps)
    local = times[min(len(times) - 1, round(progress * (len(times) - 1)))]
    return _smooth(_draw_steps, item, fmt, local)
