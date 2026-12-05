"""Writes camera cases and the timelines Python bakes from them, for the frontend to check (camera.test.mjs).

Usage: backend/.venv/bin/python tools/camera_fixture.py > frontend/tests/camera-cases.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.services import camera  # noqa: E402
from app.services.timeline_schema import Timeline  # noqa: E402

LAYERS = [
    {'id': 'back', 'kind': 'video', 'depth': 2, 'items': [{'id': 'bg', 'media_id': 1, 'start': 0, 'in': 0, 'out': 6}]},
    {'id': 'front', 'kind': 'video', 'depth': 0.6, 'items': [
        {'id': 'card', 'media_id': 2, 'start': 1, 'in': 0, 'out': 4, 'transform': {'scale': 0.5, 'keyframes': {'y': [{'t': 0, 'v': 0.4, 'ease': 'easeOut'}, {'t': 4, 'v': 0.6}]}}}]},
    {'id': 'words', 'kind': 'text', 'items': [{'id': 'title', 'start': 0.5, 'length': 5, 'text': 'Map', 'position': 'center', 'size': 40}]},
    {'id': 'notes', 'kind': 'text', 'items': [{'id': 'note', 'start': 0, 'length': 6, 'text': 'Source', 'graphic': {'kind': 'source', 'from': [.5, .95], 'to': [.5, .95]}}]},
]
CAMERAS = [
    {'keyframes': {'zoom': [{'t': 0, 'v': 1, 'ease': 'easeInOut'}, {'t': 6, 'v': 1.2}]}},
    {'depth_blur': 1, 'keyframes': {'x': [{'t': 0, 'v': -0.05}, {'t': 6, 'v': 0.05}], 'focus': [{'t': 2, 'v': 1}, {'t': 4, 'v': 2, 'ease': 'easeInOut'}]}},
    {'y': 0.02, 'zoom': 1.1, 'depth_blur': 0.5},
    camera.preset('drift', 6, [3]),
]
cases = []
for cam in CAMERAS:
    timeline = Timeline.model_validate({'format': {'width': 1280, 'height': 720, 'fps': 30}, 'camera': cam, 'layers': LAYERS})
    baked = camera.bake(timeline).model_dump(by_alias=True, mode='json', exclude_defaults=True)
    cases.append({'timeline': timeline.model_dump(by_alias=True, mode='json'), 'baked': {layer['id']: [item.get('transform', {}) for item in layer['items']] for layer in baked['layers']}})
json.dump(cases, sys.stdout, indent=1)
print()
