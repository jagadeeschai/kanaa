"""Code on screen for technical explanations: an editor window whose lines are typed in step by step, with syntax
colours, line numbers, and the lines of the current step highlighted.

Drawn as states shared by the preview, the ffmpeg export and the GPU engine: each step types its lines over
TYPE_STATES pictures, then rests on one. frontend/src/timeline/code.ts mirrors the states."""
from __future__ import annotations

import re
from bisect import bisect_right
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.services.chart_graphics import _fit, _frame, _smooth, least
from app.services.timeline_schema import Format, Text

TYPE_SECONDS = 0.9
TYPE_STATES = 12
MAX_STEPS = 8
MONO = Path('/System/Library/Fonts/Menlo.ttc')
FALLBACK = Path(__file__).parents[1] / 'assets' / 'fonts' / 'NotoSans-Bold.ttf'

KEYWORDS = {
    'sql': '''select from where group by order having join left right inner outer full on as and or not in is null create replace alter drop
              table view database schema warehouse role grant revoke to with insert into values update set delete merge using when matched then
              copy stage file format pipe stream task show describe use share account failover replication group enable refresh primary
              secondary connection union all distinct limit case end else if exists true false clone at before timestamp offset'''.split(),
    'python': '''def class return if elif else for while in import from as with try except finally raise yield lambda and or not is None True
                 False pass break continue async await'''.split(),
    'bash': 'if then else fi for do done while case esac function export echo cd ls'.split(),
    'yaml': [], 'json': ['true', 'false', 'null'], 'text': [],
}
COLOURS = {'keyword': (199, 146, 234), 'string': (195, 232, 141), 'number': (247, 140, 108), 'comment': (110, 128, 140),
           'function': (130, 170, 255), 'plain': (220, 226, 236)}
TOKEN = re.compile(r"(?P<comment>--.*|#.*|//.*)|(?P<string>'[^']*'?|\"[^\"]*\"?)|(?P<number>\b\d+(?:\.\d+)?\b)|(?P<word>[A-Za-z_$][\w$]*)|(?P<other>\s+|.)")


def typed_steps(graphic) -> list[int]:
    """Lines shown after each typing step: as set, else a step per line (grouped evenly when there are more than 8)."""
    total = len(graphic.code_lines or [])
    if graphic.code_steps:
        return list(graphic.code_steps)[:MAX_STEPS]
    count = min(MAX_STEPS, max(1, total))
    return [round(total * (n + 1) / count) for n in range(count)]


def code_steps(graphic) -> list[int]:
    """Every step's line count: the typing steps, then a result step (code_result) and a release step (focus_release)
    that type nothing; at most MAX_STEPS in all."""
    ends = typed_steps(graphic)
    extra = [ends[-1]] * ((1 if graphic.code_result else 0) + (1 if graphic.focus_release else 0))
    return (ends + extra)[:MAX_STEPS]


def view(graphic, ends: list[int], step: int) -> tuple[int, int]:
    """(rows the window is sized for, the first line it shows at this step). With code_rows set, longer code is drawn
    that many lines tall and scrolls: the step being explained stays in view, with the lines before it above it."""
    total = len(graphic.code_lines or [])
    rows = graphic.code_rows if graphic.code_rows and graphic.code_rows < total else max(total, 4)
    if rows >= total:
        return rows, 0
    before = ends[step - 1] if step else 0
    return rows, max(0, min(before, ends[step] - rows))


def special_steps(graphic) -> tuple:
    """(the result step, the release step), each None when absent or crowded out."""
    typed, count = len(typed_steps(graphic)), len(code_steps(graphic))
    result = typed if graphic.code_result and count > typed else None
    after = typed + (1 if result is not None else 0)
    release = after if graphic.focus_release and count > after else None
    return result, release


def step_starts(item: Text) -> list[float]:
    count = len(code_steps(item.graphic))
    spacing = item.length * 0.7 / count
    starts = [at for at in (item.graphic.step_times or []) if at < item.length][:count]
    while len(starts) < count:
        starts.append(starts[-1] + spacing if starts else 0.0)
    return [min(at, max(0.0, item.length - 1e-3)) for at in starts]


def states(item: Text) -> list[tuple[int, int]]:
    return [(step, q) for step in range(len(code_steps(item.graphic))) for q in range(TYPE_STATES)]


def state_at(item: Text, local: float) -> int:
    starts = step_starts(item)
    step = max(0, bisect_right(starts, local + 1e-9) - 1)
    since = max(0.0, local - starts[step])
    q = TYPE_STATES - 1 if since >= TYPE_SECONDS else min(TYPE_STATES - 2, int(since / TYPE_SECONDS * (TYPE_STATES - 1) + 1e-9))
    return step * TYPE_STATES + q


def tokens(line: str, language: str) -> list[tuple[str, str]]:
    words = set(KEYWORDS.get(language, []))
    found = []
    for match in TOKEN.finditer(line):
        kind = match.lastgroup
        text = match.group(0)
        if kind == 'comment' and language not in ('sql', 'python', 'bash', 'yaml') and not text.startswith('//'):
            kind = 'other'
        if kind == 'word':
            after = line[match.end():match.end() + 1]
            kind = 'keyword' if text.lower() in words else 'function' if after == '(' else 'plain'
        found.append((text, 'plain' if kind == 'other' else kind))
    return found


def _mono(size: int):
    try:
        return ImageFont.truetype(str(MONO), size, index=0)
    except OSError:
        return ImageFont.truetype(str(FALLBACK), size)


def _draw(item: Text, fmt: Format, progress: float):
    graphic, image, draw, (left, top, right, bottom), panel, main, accent = _frame(item, fmt)
    table = states(item)
    step, q = table[min(len(table) - 1, max(0, round(progress * (len(table) - 1))))]
    ends = code_steps(graphic)
    shown_before = ends[step - 1] if step else 0
    shown_now = ends[step]
    typed = (q + 1) / TYPE_STATES  # Share of this step's characters typed.
    lines = graphic.code_lines or []
    width, height = right - left, bottom - top
    result_step, release = special_steps(graphic)
    window = (15, 18, 25)
    focus = graphic.focus_dim

    def lit_line(n, s):
        if s == release:
            return True
        if s == result_step:
            return False  # The result is what is being explained.
        return (ends[s - 1] if s else 0) <= n < ends[s]

    def bright(n) -> float:  # A line's brightness: earlier steps' lines dim to focus_dim while another step is explained.
        if focus is None:
            return 1.0
        now = 1.0 if lit_line(n, step) else focus
        before = 1.0 if step == 0 or lit_line(n, step - 1) or n >= (ends[step - 1] if step else 0) else focus
        return before + (now - before) * (q / (TYPE_STATES - 1))
    # The window: a dark body, a title bar with three dots and the file name.
    radius = max(6, round(fmt.height * 0.012))
    draw.rounded_rectangle((left, top, right, bottom), radius=radius, fill=(15, 18, 25, 246), outline=(60, 66, 80, 255), width=max(1, round(fmt.height * 0.0012)))
    bar = max(round(fmt.height * 0.04), 18)
    draw.rounded_rectangle((left, top, right, top + bar), radius=radius, fill=(28, 32, 42, 255))
    draw.rectangle((left, top + bar - radius, right, top + bar), fill=(28, 32, 42, 255))
    dot = bar * 0.28
    for n, colour in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        cx = left + bar * 0.6 + n * dot * 2.8
        draw.ellipse((cx - dot / 2, top + bar / 2 - dot / 2, cx + dot / 2, top + bar / 2 + dot / 2), fill=colour)
    if graphic.code_title:
        font, box, title = _fit(draw, graphic.code_title, max(least(fmt), round(bar * 0.45)), width * 0.5, bar * 0.7, least(fmt))
        draw.text((left + (width - (box[2] - box[0])) / 2 - box[0], top + (bar - (box[3] - box[1])) / 2 - box[1]), title, font=font, fill=(170, 178, 192, 255))
    # Text size: every line fits the window (the layout never moves as lines are typed in).
    rows, offset = view(graphic, ends, step)
    code_h = (height - bar) * (0.6 if graphic.code_result else 1.0)  # A result table takes the lower part.
    line_h = code_h / (rows + 1.2)
    longest = max((len(line) for line in lines), default=1) + 5
    size = int(min(line_h * 0.72, width / longest / 0.62))
    font = _mono(max(8, size))
    gutter = left + width * 0.02 + font.getlength('00 ')
    typing = q < TYPE_STATES - 1
    step_chars = sum(len(l) for l in lines[shown_before:shown_now])
    left_to_type = round(step_chars * typed) if typing else None  # Characters of this step typed so far.
    for n, line in enumerate(lines[:shown_now]):
        if n < offset:
            continue  # Scrolled up out of the window.
        y = top + bar + line_h * (0.6 + n - offset)
        current = shown_before <= n < shown_now
        visible = line
        caret = False
        if current and typing:
            if left_to_type <= 0 and line:
                break  # Not reached yet: no line, no number.
            visible = line[:left_to_type]
            caret = left_to_type <= len(line)  # The typing is on this line.
            left_to_type -= len(line)
        if current:
            # A soft band, blended over the window (drawing a see-through colour straight on would cut through it).
            band = Image.new('RGBA', image.size)
            ImageDraw.Draw(band).rectangle((left + 2, y - line_h * 0.12, right - 2, y + line_h * 0.88), fill=(255, 255, 255, 18))
            image.alpha_composite(band)
            draw = ImageDraw.Draw(image)
            draw.rectangle((left + 2, y - line_h * 0.12, left + 2 + max(2, round(fmt.height * 0.003)), y + line_h * 0.88), fill=accent)
        f = bright(n)
        shade = lambda colour: tuple(round(w + (c - w) * f) for c, w in zip(colour, window)) + (255,)
        draw.text((left + width * 0.02, y), f'{n + 1:>2}', font=font, fill=shade((90, 98, 112)))
        x, budget = gutter, len(visible)
        for text, kind in tokens(line, graphic.code_language):
            if budget <= 0:
                break
            text = text[:budget]
            budget -= len(text)
            draw.text((x, y), text, font=font, fill=shade(COLOURS[kind]))
            x += font.getlength(text)
        if caret:
            draw.rectangle((x + 1, y, x + max(2, size * 0.12), y + size * 1.05), fill=accent)
            break
    if graphic.code_result and result_step is not None and step >= result_step:
        _result(draw, graphic.code_result, (left, top + bar + code_h, right, bottom), q / (TYPE_STATES - 1) if step == result_step else 1.0, fmt, window, size)
    return image


def _result(draw, result, area, appear: float, fmt, window, code_size: int):
    """The result grid under the code: a 'Result' label, a header row and the rows, sliding up as they appear."""
    x0, y0, x1, y1 = area
    blend = lambda colour, f=appear: tuple(round(w + (c - w) * f) for c, w in zip(colour, window)) + (255,)
    pad = (x1 - x0) * 0.03
    draw.line((x0 + pad, y0 + 2, x1 - pad, y0 + 2), fill=blend((60, 66, 80)), width=max(1, round(fmt.height * 0.0012)))
    count = len(result.rows) + 1
    row_h = min((y1 - y0) * 0.86 / (count + 0.9), code_size * 1.7)  # Read at the code's own size where there is room.
    font = _mono(max(8, round(min(row_h * 0.58, code_size * 0.9))))
    label = _mono(max(8, round(min(row_h * 0.42, code_size * 0.6))))
    shift = (1 - appear) * row_h * 0.6
    top = y0 + row_h * 0.55 + shift
    draw.text((x0 + pad, y0 + row_h * 0.12 + shift), 'RESULT', font=label, fill=blend((110, 128, 140)))
    widths = [max(len(result.columns[c]), *(len(row[c]) for row in result.rows)) + 2 for c in range(len(result.columns))]
    scale = (x1 - x0 - pad * 2) / sum(widths)
    highlight = set(result.highlight_rows or [])
    for r, row in enumerate([result.columns] + result.rows):
        y = top + r * row_h
        if r == 0:
            draw.rectangle((x0 + pad, y, x1 - pad, y + row_h * 0.92), fill=blend((11, 31, 51)))
        elif r - 1 in highlight:
            draw.rectangle((x0 + pad, y, x1 - pad, y + row_h * 0.92), fill=blend((22, 64, 54)))
        ink = (125, 211, 252) if r == 0 else (167, 243, 208) if r - 1 in highlight else (220, 226, 236)
        x = x0 + pad + row_h * 0.25
        for c, value in enumerate(row):
            room = widths[c] * scale - row_h * 0.3
            shown = value
            while shown and font.getlength(shown) > room:
                shown = shown[:-2] + '…' if len(shown) > 2 else ''
            draw.text((x, y + row_h * 0.46), shown, font=font, fill=blend(ink), anchor='lm')
            x += widths[c] * scale


def render_code(item: Text, fmt: Format, progress: float):
    return _smooth(_draw, item, fmt, progress)


def _draw_parts(item: Text, fmt: Format, progress: float):
    from app.services.sprite_parts import compose
    return compose(_parts(item, fmt, progress), (fmt.width, fmt.height))


def sprite_sheet(item: Text, fmt: Format, fps: int, total: int, folder, prefix: str) -> dict:
    """The GPU engine's code window (sprite_parts.sheet): the window, each line, its number and the caret drawn once."""
    from app.services import explainer_graphics as eg
    from app.services.sprite_parts import post_for, sheet
    item = eg._clocked(item)
    return sheet(item, fmt, fps, total, folder, prefix, _parts, eg.state_count, eg.state_at, post_for(item.graphic, fmt))


def _parts(item: Text, fmt: Format, progress: float) -> list:
    """One state as parts (sprite_parts), laid as _draw draws it: the window, then each line shown (its band and bar
    while current, its number and its words at the line's brightness, the words cut where the typing has reached, the
    caret), then the result sliding up."""
    graphic, _, _, (left, top, right, bottom), panel, main, accent = _frame(item, fmt)
    table = states(item)
    step, q = table[min(len(table) - 1, max(0, round(progress * (len(table) - 1))))]
    ends = code_steps(graphic)
    shown_before = ends[step - 1] if step else 0
    shown_now = ends[step]
    typed = (q + 1) / TYPE_STATES
    lines = graphic.code_lines or []
    width, height = right - left, bottom - top
    result_step, release = special_steps(graphic)
    window = (15, 18, 25)
    focus = graphic.focus_dim

    def lit_line(n, s):
        if s == release:
            return True
        if s == result_step:
            return False
        return (ends[s - 1] if s else 0) <= n < ends[s]

    def bright(n) -> float:
        if focus is None:
            return 1.0
        now = 1.0 if lit_line(n, step) else focus
        before = 1.0 if step == 0 or lit_line(n, step - 1) or n >= (ends[step - 1] if step else 0) else focus
        return before + (now - before) * (q / (TYPE_STATES - 1))

    parts = []
    if panel:
        box, round_by = (left, top, right, bottom), max(5, (bottom - top) // 24)
        parts.append((('panel', box, panel), lambda layer: ImageDraw.Draw(layer).rounded_rectangle(box, radius=round_by, fill=panel), 1.0, 0, 0))
    radius = max(6, round(fmt.height * 0.012))
    bar = max(round(fmt.height * 0.04), 18)

    def frame(layer):
        draw = ImageDraw.Draw(layer)
        draw.rounded_rectangle((left, top, right, bottom), radius=radius, fill=(15, 18, 25, 246), outline=(60, 66, 80, 255), width=max(1, round(fmt.height * 0.0012)))
        draw.rounded_rectangle((left, top, right, top + bar), radius=radius, fill=(28, 32, 42, 255))
        draw.rectangle((left, top + bar - radius, right, top + bar), fill=(28, 32, 42, 255))
        dot = bar * 0.28
        for n, colour in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            cx = left + bar * 0.6 + n * dot * 2.8
            draw.ellipse((cx - dot / 2, top + bar / 2 - dot / 2, cx + dot / 2, top + bar / 2 + dot / 2), fill=colour)
        if graphic.code_title:
            font, box, title = _fit(draw, graphic.code_title, max(least(fmt), round(bar * 0.45)), width * 0.5, bar * 0.7, least(fmt))
            draw.text((left + (width - (box[2] - box[0])) / 2 - box[0], top + (bar - (box[3] - box[1])) / 2 - box[1]), title, font=font, fill=(170, 178, 192, 255))
    parts.append((('window',), frame, 1.0, 0, 0))
    rows, offset = view(graphic, ends, step)
    code_h = (height - bar) * (0.6 if graphic.code_result else 1.0)
    line_h = code_h / (rows + 1.2)
    longest = max((len(line) for line in lines), default=1) + 5
    size = int(min(line_h * 0.72, width / longest / 0.62))
    font = _mono(max(8, size))
    gutter = left + width * 0.02 + font.getlength('00 ')
    typing = q < TYPE_STATES - 1
    step_chars = sum(len(l) for l in lines[shown_before:shown_now])
    left_to_type = round(step_chars * typed) if typing else None
    for n, line in enumerate(lines[:shown_now]):
        if n < offset:
            continue  # Scrolled up out of the window.
        y = top + bar + line_h * (0.6 + n - offset)
        current = shown_before <= n < shown_now
        visible, caret = line, False
        if current and typing:
            if left_to_type <= 0 and line:
                break
            visible = line[:left_to_type]
            caret = left_to_type <= len(line)
            left_to_type -= len(line)
        if current:
            def band(layer, y=y):
                pen = ImageDraw.Draw(layer)
                pen.rectangle((left + 2, y - line_h * 0.12, right - 2, y + line_h * 0.88), fill=(255, 255, 255, 18))
            def mark(layer, y=y):
                ImageDraw.Draw(layer).rectangle((left + 2, y - line_h * 0.12, left + 2 + max(2, round(fmt.height * 0.003)), y + line_h * 0.88), fill=accent)
            parts.append((('band', n, offset), band, 1.0, 0, 0))
            parts.append((('bar', n, offset), mark, 1.0, 0, 0))
        f = bright(n)
        def number(layer, n=n, y=y):
            ImageDraw.Draw(layer).text((left + width * 0.02, y), f'{n + 1:>2}', font=font, fill=(90, 98, 112, 255))
        parts.append((('number', n, offset), number, f, 0, 0))
        x, budget = gutter, len(visible)
        for text, kind in tokens(line, graphic.code_language):
            if budget <= 0:
                break
            text = text[:budget]
            budget -= len(text)
            x += font.getlength(text)
        def words(layer, line=line, y=y):
            pen, at = ImageDraw.Draw(layer), gutter
            for text, kind in tokens(line, graphic.code_language):
                pen.text((at, y), text, font=font, fill=COLOURS[kind] + (255,))
                at += font.getlength(text)
        parts.append((('line', n, offset), words, f, 0, 0, None if len(visible) == len(line) else x))
        if caret:
            def caret_at(layer, x=x, y=y):
                ImageDraw.Draw(layer).rectangle((x + 1, y, x + max(2, size * 0.12), y + size * 1.05), fill=accent)
            parts.append((('caret', n, offset, round(x)), caret_at, 1.0, 0, 0))
            break
    if graphic.code_result and result_step is not None and step >= result_step:
        appear = q / (TYPE_STATES - 1) if step == result_step else 1.0
        count = len(graphic.code_result.rows) + 1
        row_h = min((bottom - (top + bar + code_h)) * 0.86 / (count + 0.9), size * 1.7)
        def result(layer):
            _result(ImageDraw.Draw(layer), graphic.code_result, (left, top + bar + code_h, right, bottom), 1.0, fmt, window, size)
        parts.append((('result',), result, appear, 0, (1 - appear) * row_h * 0.6))
    return parts
