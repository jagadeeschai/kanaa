"""Light the explainer: one click that lights a talk-over-graphics video like a modern documentary.

The whole video gets a finish (a vignette that pulls the eye in, a soft glow and a little grain, never weaker than what
is already set), and each big graphic gets a backlight: a soft light in an accent colour behind it, on its own layer
just under the graphics, that comes up as the graphic enters and breathes gently while it stays (micro-motion on a
still frame). Running it again replaces the backlights; light(off=True) takes them away (the finish stays, as edited).
"""
from __future__ import annotations

import copy

BIG = ('step-list', 'diagram', 'code', 'bar-chart', 'line-chart', 'pie-chart', 'timeline-bar', 'count-up', 'chapter-card', 'compare-divider')
PREFIX = 'backlights'
BREATH = 4.0  # Seconds for one breath of a backlight, in and out.


def _breath(length: float) -> list[dict]:
    keys, t, up = [{'t': 0, 'v': 1, 'ease': 'easeInOut'}], BREATH / 2, False
    while t < length - 0.5:
        keys.append({'t': round(t, 3), 'v': 1 if up else 0.78, 'ease': 'easeInOut'})
        t += BREATH / 2
        up = not up
    return keys if len(keys) > 1 else []


def light(timeline: dict, colour: str = '#3aa3c9', strength: float = 0.55, off: bool = False) -> dict:
    """The timeline (a dict, as saved) lit: a finish over it all and a backlight behind each big graphic."""
    after = copy.deepcopy(timeline)
    after['layers'] = [layer for layer in after['layers'] if not layer['id'].startswith(PREFIX)]
    if off:
        return after
    finish = dict(after.get('finish') or {})
    for name, least in (('vignette', 0.4), ('glow', 0.2), ('grain', 0.12)):
        finish[name] = max(float(finish.get(name) or 0), least)
    after['finish'] = finish
    found = []  # (layer index, item) for each big graphic.
    for number, layer in enumerate(after['layers']):
        if layer['kind'] != 'text' or layer.get('hidden') or layer['id'].startswith('__'):
            continue
        for item in layer['items']:
            graphic = item.get('graphic') or {}
            if graphic.get('kind') in BIG:
                found.append((number, item, layer.get('depth', 1)))
    if not found:
        return after
    lanes: list[list[dict]] = []
    for _, item, depth in sorted(found, key=lambda entry: entry[1]['start']):
        graphic = item['graphic']
        to = graphic.get('to') or [0.5, 0.5]
        light_item = {'id': f"backlight-{item['id']}"[:64], 'start': item['start'], 'length': item['length'], 'text': 'Backlight', 'style': 'plain',
                      'position': 'center', 'size': 40, 'color': colour,
                      'graphic': {'kind': 'backlight', 'style': 'clean', 'from': list(to), 'to': list(to),
                                  'width': round(min(1, float(graphic.get('width', 0.24)) * 1.7), 4), 'height': round(min(1, float(graphic.get('height', 0.18)) * 1.9), 4),
                                  'dim': strength},
                      'enter': {'preset': 'fade', 'duration': min(0.8, item['length'] / 3)}, 'exit': {'preset': 'fade', 'duration': min(0.6, item['length'] / 4)}}
        if keys := _breath(item['length']):
            light_item['transform'] = {'x': 0.5, 'y': 0.5, 'scale': 1, 'opacity': 1, 'rotation': 0, 'keyframes': {'opacity': keys}}
        lane = next((lane for lane in lanes if all(other['start'] + other['length'] <= item['start'] + 1e-6 or other['start'] >= item['start'] + item['length'] - 1e-6 for other in lane)), None)
        if lane is None:
            lane = []
            lanes.append(lane)
        light_item['_depth'] = depth
        lane.append(light_item)
    first = min(number for number, _, _ in found)
    made = []
    for index, lane in enumerate(lanes):
        depth = lane[0].pop('_depth')
        for other in lane[1:]:
            other.pop('_depth', None)
        made.append({'id': PREFIX if index == 0 else f'{PREFIX}-{index + 1}', 'kind': 'text', 'name': 'Backlights', 'depth': depth, 'items': lane})
    after['layers'][first:first] = made  # Just under the first graphics layer: above the pictures, below the graphics.
    return after
