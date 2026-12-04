"""Graphics on a chalkboard or a whiteboard: handwriting, lines written on, the board under the ink, the preview in
step with the exports."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from app.services import explainer_graphics as eg
from app.services.step_graphics import step_states
from app.services.timeline_schema import Format, Text

STEPS = {'id': 's', 'start': 0, 'length': 8, 'text': 'Facts', 'color': '#ffffff', 'size': 44,
         'graphic': {'kind': 'step-list', 'style': 'chalkboard', 'from': [.5, .5], 'to': [.5, .5], 'width': .8, 'height': .75,
                     'steps': ['Only NOT NULL is enforced', 'Fail-safe: 7 days', 'தரவு பகிர்வு'], 'step_times': [0, 2, 4]}}


def steps(style='chalkboard'):
    data = json.loads(json.dumps(STEPS))
    data['graphic']['style'] = style
    return Text.model_validate(data)


class Board(unittest.TestCase):
    def picture(self, item, at):
        folder = Path(tempfile.mkdtemp())
        target = folder / 'x.png'
        eg.render(item, Format(width=640, height=360, fps=30), target, eg.state_at(item, at, 30) / (eg.state_count(item, 30) - 1))
        image = np.asarray(Image.open(target).convert('RGBA')).astype(float)
        shutil.rmtree(folder)
        return image

    def test_the_board_sits_under_the_ink(self):
        chalk, white = self.picture(steps(), 7), self.picture(steps('whiteboard'), 7)
        middle = (slice(170, 190), slice(600 // 2 + 200, 600 // 2 + 230))
        self.assertLess(chalk[middle][..., :3].mean(), 80, 'a dark green chalkboard')
        self.assertGreater(white[middle][..., :3].mean(), 200, 'a white whiteboard')
        self.assertTrue((chalk[..., 3][150:200, 300:400] == 255).all(), 'the board is solid')

    def test_a_line_is_written_left_to_right(self):
        item = steps()
        half, done = self.picture(item, 4.45), self.picture(item, 6)
        row = slice(250, 300)  # The third line.
        written = lambda image, cols: abs(image[row, cols][..., :3] - self.picture(item, 3.9)[row, cols][..., :3]).mean()
        self.assertGreater(written(half, slice(90, 140)), 3, 'its start is written halfway through')
        self.assertLess(written(half, slice(420, 600)), 1, 'its end is not written yet')
        self.assertGreater(written(done, slice(90, 140)), 3)

    def test_the_pen_writes_and_then_goes(self):
        item = steps()
        writing, written = self.picture(item, 4.45), self.picture(item, 6)
        # The chalk stick: near-white pixels just past the written part of the third line, gone once it is written.
        stick = lambda image: (image[220:300, 100:640][..., :3].min(axis=2) > 225).sum()
        self.assertGreater(stick(writing), 20)
        self.assertLess(stick(written), stick(writing) / 4)

    def test_board_lines_take_longer_to_appear(self):
        quick = steps('documentary')
        self.assertAlmostEqual(max(step_states(steps(), 30)) - 4, 0.9, places=6)
        self.assertAlmostEqual(max(step_states(quick, 30)) - 4, 0.18, places=6)

    @unittest.skipUnless(shutil.which('node'), 'node runs the preview code')
    def test_the_preview_writes_at_the_same_pace(self):
        root = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'sequence-graphics.ts'
        for item in (steps(), steps('documentary')):
            script = f"""import {{ stepStates }} from {json.dumps(str(root))};
console.log(JSON.stringify(stepStates({item.model_dump_json(by_alias=True)})));"""
            done = subprocess.run(['node', '--experimental-strip-types', '--input-type=module', '-e', script], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-500:])
            preview = json.loads(done.stdout.strip().splitlines()[-1])
            self.assertEqual([round(t, 9) for t in preview], [round(t, 9) for t in step_states(item, 30)])
