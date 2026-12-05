"""Reveal sounds: a soft pop each time a step, box or line of an explainer graphic appears, so the build is heard as well
as seen. One click places them as ordinary sound clips on their own layers ("Reveal sounds"), which can be moved,
turned down or deleted like any other; running it again places them afresh, and off=True takes them away.

A step that appears with its graphic gets no pop when the documentary whoosh is on: the whoosh already marks it.
"""
from __future__ import annotations

import copy

from app.services.sound_effect_service import use
from app.services.timeline_schema import Text

PREFIX = 'reveal-sounds'
VOLUME = 0.22
KINDS = ('step-list', 'diagram', 'code')


def _starts(item: Text) -> list[float]:
    kind = item.graphic.kind
    if kind == 'step-list':
        from app.services.step_graphics import step_starts
    elif kind == 'diagram':
        from app.services.diagram_graphics import step_starts
    else:
        from app.services.code_graphics import step_starts
    return step_starts(item)


def times(timeline: dict) -> list[float]:
    """Seconds on the timeline when a step of a graphic appears, in order, without near-duplicates."""
    whoosh = bool((timeline.get('documentary_sound') or {}).get('enabled'))
    found = []
    for layer in timeline['layers']:
        if layer['kind'] != 'text' or layer.get('hidden') or layer['id'].startswith('__'):
            continue
        for raw in layer['items']:
            if (raw.get('graphic') or {}).get('kind') not in KINDS:
                continue
            item = Text.model_validate(raw)
            for local in _starts(item):
                if whoosh and local < 0.25:
                    continue
                found.append(round(item.start + local, 3))
    kept = []
    for at in sorted(found):
        if not kept or at - kept[-1] >= 0.12:
            kept.append(at)
    return kept


def place(timeline: dict, off: bool = False) -> dict:
    """The timeline (a dict, as saved) with a soft pop at each reveal, or with the pops taken away."""
    after = copy.deepcopy(timeline)
    after['layers'] = [layer for layer in after['layers'] if not layer['id'].startswith(PREFIX)]
    if off:
        return after
    moments = times(after)
    if not moments:
        return after
    pop = use('kanaa-pop')
    lanes: list[list[dict]] = []
    for number, at in enumerate(moments):
        clip = {'id': f'reveal-pop-{number}', 'asset_id': pop['asset_id'], 'start': at, 'in': 0, 'out': pop['duration'], 'volume': VOLUME,
                'duck': False, 'name': 'Soft pop', 'fade_in': 0, 'fade_out': 0.05}
        lane = next((lane for lane in lanes if lane[-1]['start'] + pop['duration'] <= at + 1e-6), None)
        if lane is None:
            lane = []
            lanes.append(lane)
        lane.append(clip)
    for index, lane in enumerate(lanes):
        after['layers'].append({'id': PREFIX if index == 0 else f'{PREFIX}-{index + 1}', 'kind': 'audio', 'name': 'Reveal sounds', 'items': lane})
    return after
