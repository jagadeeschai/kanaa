"""Music visualizer graphic: bars, a mirror or a wave that move with the song's loudness.

The loudness is baked into the graphic when it is added (`values`, one amplitude 0..1 per state, taken from the
song's own peaks), so the preview and both exports draw the same frames with no audio decoding at draw time.
States run across the graphic's whole length (unlike count-up, which animates only its entrance).
"""
from __future__ import annotations

from PIL import Image, ImageDraw

from app.services.chart_graphics import _frame, _smooth
from app.services.timeline_schema import Format, Text

STATES_PER_SECOND = 15  # Enough for a musical pulse; a 20 s visualizer stays at 300 cached frames.
MAX_STATES = 300


def visualizer_states(item: Text, fps: int) -> int:
    return min(MAX_STATES, max(2, round(item.length * STATES_PER_SECOND)))


def visualizer_times(item: Text, fps: int) -> list[float]:
    states = visualizer_states(item, fps)
    return [item.length * index / (states - 1) for index in range(states)]


def level_at(values: list[float], share: float) -> float:
    """Loudness at a share of the graphic's length, linear between baked states, lightly smoothed."""
    if not values:
        return 0.0
    at = min(1.0, max(0.0, share)) * (len(values) - 1)
    low = int(at)
    high = min(len(values) - 1, low + 1)
    q = at - low
    here = values[low] * (1 - q) + values[high] * q
    before = values[max(0, low - 1)]
    after = values[min(len(values) - 1, high + 1)]
    return min(1.0, max(0.0, here * .6 + (before + after) * .2))


def _draw(item: Text, fmt: Format, progress: float) -> Image.Image:
    graphic, image, draw, (left, top, right, bottom), _, main, accent = _frame(item, fmt)
    values = list(graphic.values or [])
    width, height = right - left, bottom - top
    pad = max(4, round(min(width, height) * .06))
    bars = max(8, graphic.viz_bars)
    inner_w, inner_h = width - 2 * pad, height - 2 * pad
    gap = max(2, inner_w // (bars * 6))
    bar_w = max(2, (inner_w - gap * (bars - 1)) / bars)
    levels = []
    for index in range(bars):
        # Scrolling loudness history: the newest moment at the right edge, the last bars/15 seconds behind it.
        ago = (bars - 1 - index) / STATES_PER_SECOND
        levels.append(level_at(values, progress - ago / max(1e-6, item.length)))
    peak = max(range(bars), key=lambda index: levels[index]) if any(levels) else -1
    mid = top + pad + inner_h / 2
    for index, level in enumerate(levels):
        x0 = left + pad + index * (bar_w + gap)
        colour = accent if index == peak else main
        if graphic.viz_mode == 'wave':
            y = mid - (level - .5) * inner_h
            r = max(2, bar_w / 2)
            draw.ellipse((x0 + bar_w / 2 - r, y - r, x0 + bar_w / 2 + r, y + r), fill=colour)
            if index:
                draw.line((x0 - gap + bar_w / 2, mid - (levels[index - 1] - .5) * inner_h, x0 + bar_w / 2, y), fill=colour, width=max(2, round(bar_w / 3)))
        elif graphic.viz_mode == 'mirror':
            half = max(2, level * inner_h / 2)
            draw.rounded_rectangle((round(x0), round(mid - half), round(x0 + bar_w), round(mid + half)), radius=max(1, round(bar_w / 4)), fill=colour)
        else:
            bar_h = max(2, level * inner_h)
            draw.rounded_rectangle((round(x0), round(bottom - pad - bar_h), round(x0 + bar_w), round(bottom - pad)), radius=max(1, round(bar_w / 4)), fill=colour)
    return image


def render_visualizer(item: Text, fmt: Format, progress: float) -> Image.Image:
    return _smooth(_draw, item, fmt, progress)


def gpu_bars(item, fmt):
    """Geometry and loudness for the Core Image compositor; the GPU draws the panel and rounded bars."""
    g = item.graphic
    width, height = round(g.width * fmt.width), round(g.height * fmt.height)
    left = min(fmt.width-width-3, max(3, round(g.to[0]*fmt.width)-width//2))
    top = min(fmt.height-height-3, max(3, round(g.to[1]*fmt.height)-height//2))
    pad = max(2, min(width, height)*.06)
    count = max(8, g.viz_bars)
    times = visualizer_times(item, fmt.fps)
    levels = [[level_at(g.values or [], (t-(count-1-i)/STATES_PER_SECOND)/item.length)
               for i in range(count)] for t in times]
    return {'bounds': [left, fmt.height-top-height, width, height], 'pad': pad,
            'gap': max(1, (width-2*pad)/(count*6)), 'levels': levels, 'length': item.length,
            'mode': g.viz_mode, 'style': g.style,
            'rgb': [int(item.color[i:i+2],16)/255 for i in (1,3,5)]}
