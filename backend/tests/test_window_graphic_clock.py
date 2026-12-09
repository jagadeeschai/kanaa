"""A look at one moment (render_window.cut) shows step lists, diagrams and code exactly as the whole timeline does at
that moment: their steps keep their own clock when the start of the timeline is cut away."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.services import explainer_graphics as eg
from app.services.render_window import cut
from app.services.timeline_schema import Timeline
from tests.diagram_sample import SAMPLE
from tests.test_code_graphics import SAMPLE as CODE


def timeline(item):
    return Timeline.model_validate({'format': {'width': 1280, 'height': 720, 'fps': 30},
                                    'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'bg-clip', 'media_id': 1, 'start': 0, 'in': 0, 'out': 60}]},
                                               {'id': 'g', 'kind': 'text', 'name': 'Graphics', 'items': [item]}]})


STEPS = {'id': 's', 'start': 20, 'length': 40, 'text': 'Steps', 'color': '#ffffff', 'enter': {'preset': 'reveal', 'duration': .65},
         'graphic': {'kind': 'step-list', 'style': 'documentary', 'from': [.5, .5], 'to': [.5, .5], 'width': .8, 'height': .7,
                     'steps': ['one', 'two', 'three', 'four'], 'step_times': [.4, 10, 20, 30]}}


class StepClock(unittest.TestCase):
    def check(self, item, moments):
        whole = timeline(item)
        original = whole.layers[1].items[0]
        for at in moments:
            part, moved = cut(whole, at, at + 2)
            self.assertGreater(moved, 0, 'cut, not drawn whole')
            shown = part.layers[1].items[0]
            local_whole, local_part = at - original.start, at - moved - shown.start
            self.assertEqual(eg.state_at(shown, local_part, 30), eg.state_at(original, local_whole, 30), f'at {at} s')

    def test_a_step_list_keeps_its_steps(self):
        self.check(STEPS, [25, 31, 45, 55])

    def test_a_step_list_with_even_steps_keeps_them(self):
        steps = json.loads(json.dumps(STEPS)); steps['graphic']['step_times'] = None
        self.check(steps, [20.3, 21, 40])

    def test_a_diagram_and_code_keep_their_steps(self):
        diagram = json.loads(json.dumps(SAMPLE)); diagram.update(start=20, length=30)
        self.check(diagram, [24, 33.1, 45])
        code = json.loads(json.dumps(CODE)); code.update(start=20, length=30)
        self.check(code, [21.5, 23.3, 40])

    def test_the_gpu_sprites_keep_the_clock_too(self):
        # The engine lays these graphics from sprites (sprite_sheet): each frame's state must be the whole graphic's at
        # that moment, not the graphic restarted where the look begins.
        diagram = json.loads(json.dumps(SAMPLE)); diagram.update(start=20, length=30)
        code = json.loads(json.dumps(CODE)); code.update(start=20, length=30)
        for item, moments in ((STEPS, [31, 45]), (diagram, [33.1, 45]), (code, [23.3, 40])):
            whole = timeline(item)
            original = whole.layers[1].items[0]
            for at in moments:
                part, moved = cut(whole, at, at + 2)
                shown = part.layers[1].items[0]
                local_whole, local_part = at - original.start, at - moved - shown.start
                seen = {}
                with mock.patch('app.services.sprite_parts.sheet', side_effect=lambda *args, **_: seen.update(item=args[0], at=args[8])), \
                        tempfile.TemporaryDirectory() as folder:
                    eg.sprite_sheet(shown, whole.format, 30, 60, Path(folder), 'g')
                self.assertEqual(seen['at'](seen['item'], local_part, 30), eg.state_at(original, local_whole, 30), f'{original.graphic.kind} at {at} s')
