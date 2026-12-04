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


def code_steps(graphic) -> list[int]:
    """Lines shown after each step: as set, else a step per line (grouped evenly when there are more than 8 lines)."""
    total = len(graphic.code_lines or [])
    if graphic.code_steps:
        return list(graphic.code_steps)[:MAX_STEPS]
    count = min(MAX_STEPS, max(1, total))
    return [round(total * (n + 1) / count) for n in range(count)]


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
    rows = max(len(lines), 4)
    line_h = (height - bar) / (rows + 1.2)
    longest = max((len(line) for line in lines), default=1) + 5
    size = int(min(line_h * 0.72, width / longest / 0.62))
    font = _mono(max(8, size))
    gutter = left + width * 0.02 + font.getlength('00 ')
    typing = q < TYPE_STATES - 1
    step_chars = sum(len(l) for l in lines[shown_before:shown_now])
    left_to_type = round(step_chars * typed) if typing else None  # Characters of this step typed so far.
    for n, line in enumerate(lines[:shown_now]):
        y = top + bar + line_h * (0.6 + n)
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
        draw.text((left + width * 0.02, y), f'{n + 1:>2}', font=font, fill=(90, 98, 112, 255))
        x, budget = gutter, len(visible)
        for text, kind in tokens(line, graphic.code_language):
            if budget <= 0:
                break
            text = text[:budget]
            budget -= len(text)
            draw.text((x, y), text, font=font, fill=COLOURS[kind] + (255,))
            x += font.getlength(text)
        if caret:
            draw.rectangle((x + 1, y, x + max(2, size * 0.12), y + size * 1.05), fill=accent)
            break
    return image


def render_code(item: Text, fmt: Format, progress: float):
    return _smooth(_draw, item, fmt, progress)
