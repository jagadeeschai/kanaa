"""Diagrams: boxes and arrows that build step by step, checked as data, as states (shared with the preview), as
pictures, and on the GPU against the ffmpeg export."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from app.services import diagram_graphics as dg
from app.services import explainer_graphics as eg
from app.services.timeline_schema import Format, Text
from tests.diagram_sample import SAMPLE


def sample(**graphic):
    data = json.loads(json.dumps(SAMPLE))
    data['graphic'].update(graphic)
    return Text.model_validate(data)


class Rules(unittest.TestCase):
    def test_arrows_join_two_boxes_of_the_diagram(self):
        with self.assertRaises(ValidationError):
            sample(diagram_edges=[{'source': 'p', 'target': 'nowhere'}])
        with self.assertRaises(ValidationError):
            sample(diagram_edges=[{'source': 'p', 'target': 'p'}])
        with self.assertRaises(ValidationError):
            sample(diagram_nodes=[{'id': 'a', 'label': 'A', 'x': .2, 'y': .5}, {'id': 'a', 'label': 'B', 'x': .8, 'y': .5}], diagram_edges=[])
        with self.assertRaises(ValidationError):
            sample(step_times=[0, 3, 2, 8])


class States(unittest.TestCase):
    def test_build_then_rest_or_flow(self):
        item = sample()
        self.assertEqual(dg.step_count(item.graphic), 4)
        self.assertEqual(eg.state_count(item, 30), 54)  # 9 build + 1 rest, 9 + 1, 9 + 8 flowing, 9 + 8 flowing.
        self.assertEqual(dg.states(item)[eg.state_at(item, 0.0, 30)], (0, 0, -1))
        self.assertEqual(dg.states(item)[eg.state_at(item, 3.0, 30)], (1, 7, -1))  # 0.5 s into step 2's build.
        self.assertEqual(dg.states(item)[eg.state_at(item, 6.0, 30)], (2, 9, 4))   # 0.4 s after the build: phase 4.
        flowing = {dg.states(item)[eg.state_at(item, 5.65 + k / 10, 30)][2] for k in range(8)}
        self.assertEqual(flowing, set(range(8)), 'the dots move through every phase in a loop')

    def test_untimed_steps_spread_over_the_item(self):
        self.assertEqual([round(at, 6) for at in dg.step_starts(sample(step_times=None))], [0.0, 2.1, 4.2, 6.3])
        self.assertEqual([round(at, 6) for at in dg.step_starts(sample(step_times=[0, 1]))], [0.0, 1.0, 3.1, 5.2])


class Pictures(unittest.TestCase):
    def test_each_step_adds_its_boxes(self):
        import numpy as np
        item = sample()
        fmt = Format(width=640, height=360, fps=30)
        folder = Path(tempfile.mkdtemp())
        seen = []
        for t in (1.0, 9.5):
            target = folder / f'{t}.png'
            eg.render(item, fmt, target, eg.state_at(item, t, 30) / (eg.state_count(item, 30) - 1))
            from PIL import Image
            seen.append(np.asarray(Image.open(target).convert('RGB')).astype(float))
        self.assertEqual(seen[0].shape, (360, 640, 3))
        right = (slice(60, 180), slice(380, 600))  # Where the secondary account appears in step 2.
        self.assertGreater(abs(seen[1][right] - seen[0][right]).mean(), 5, 'the later step adds boxes and arrows')
        shutil.rmtree(folder)

    def test_a_long_second_line_wraps_instead_of_being_cut(self):
        from PIL import Image, ImageDraw
        draw = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
        font, lines = dg._wrap(draw, 'Tri-Secret · PrivateLink · failover', 34, 330, 70, 18)
        self.assertEqual([line for line, _ in lines], ['Tri-Secret', 'PrivateLink · failover'])
        self.assertTrue(all(box[2] - box[0] <= 330 for _, box in lines))
        font, lines = dg._wrap(draw, 'dedicated metastore', 34, 600, 70, 18)
        self.assertEqual([line for line, _ in lines], ['dedicated metastore'], 'one line when it fits')

    def test_a_box_title_wraps_or_shrinks_but_is_never_cut(self):
        from PIL import Image, ImageDraw
        draw = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
        font, lines = dg._wrap(draw, 'Accounts & Security', 40, 230, 120, 14, 'semi')
        self.assertEqual([line for line, _ in lines], ['Accounts', '& Security'])
        font, lines = dg._wrap(draw, 'Architecture', 40, 200, 60, 14, 'semi')
        self.assertEqual([line for line, _ in lines], ['Architecture'], 'one long word gets smaller, not cut')
        self.assertLessEqual(lines[0][1][2] - lines[0][1][0], 200)

    def test_a_badge_is_a_filled_circle_beside_the_words(self):
        with self.assertRaises(ValidationError):
            sample(diagram_nodes=[{'id': 'a', 'label': 'Option', 'x': .5, 'y': .5, 'badge': 'ABC'}])
        nodes = [{'id': 'a', 'label': 'Allow the public IP', 'x': .5, 'y': .5, 'w': .5, 'h': .4, 'color': '#c4b5fd'}]
        fmt = Format(width=640, height=360, fps=30)
        plain = dg.render_diagram(sample(style='cards', diagram_nodes=nodes, diagram_edges=[]), fmt, 1.0)
        nodes[0]['badge'] = 'B'
        badged = dg.render_diagram(sample(style='cards', diagram_nodes=nodes, diagram_edges=[]), fmt, 1.0)
        diff = [abs(a - b) for a, b in zip(plain.convert('L').getdata(), badged.convert('L').getdata())]
        self.assertGreater(sum(d > 40 for d in diff), 200, 'the badge changes the card')
        # The circle sits in the card's left part, filled in the card's colour.
        row = [badged.getpixel((x, 180)) for x in range(160, 320)]
        self.assertTrue(any(abs(r - 0xc4) < 30 and abs(g - 0xb5) < 30 and abs(b - 0xfd) < 30 and a > 200 for r, g, b, a in row))

    def test_a_fixed_label_size_wraps_instead_of_shrinking(self):
        from PIL import Image, ImageDraw
        pen = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
        short_font, short = dg._wrap_fixed(pen, 'Open a case', 34, 640)
        long_font, long = dg._wrap_fixed(pen, 'SAML integration to the Private Link URLs for every user', 34, 640)
        name_font, name = dg._wrap_fixed(pen, 'METADATA$EXTERNAL_TABLE_PARTITION', 34, 640)
        self.assertEqual([short_font.size, long_font.size, name_font.size], [34, 34, 34])
        self.assertEqual((len(short), len(long), len(name)), (1, 2, 2))
        self.assertFalse(any(line.endswith('…') for line, _ in long + name))


class PreviewMatches(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'node runs the preview code')
    def test_the_preview_shows_the_same_state_at_every_moment(self):
        item = sample()
        times = [k / 10 for k in range(120)]
        expected = [eg.state_at(item, t, 30) for t in times]
        root = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'diagram.ts'
        script = f"""import {{ diagramState, diagramStates }} from {json.dumps(str(root))};
const item = {json.dumps(SAMPLE)};
console.log(JSON.stringify([diagramStates(item).length, {json.dumps(times)}.map((t) => diagramState(item, t))]));"""
        done = subprocess.run(['node', '--experimental-strip-types', '--input-type=module', '-e', script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-500:])
        count, states = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(count, eg.state_count(item, 30))
        self.assertEqual(states, expected)
