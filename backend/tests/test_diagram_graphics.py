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

    def test_a_crowded_box_shrinks_its_words_to_stay_inside(self):
        # A two-line title over a second line in a short box spilled past the border; every row now shrinks together.
        from PIL import Image, ImageDraw
        draw = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
        white = (255, 255, 255, 255)
        rows = [('Knowledge', 30, 'semi', white, False), ('graph', 30, 'semi', white, False), ('relationships', 22, 'regular', white, False)]
        fitted, gap = dg._inside(draw, rows, 6, 150, 70)
        wide = max(draw.textlength(said, font=dg._font(said, size, weight)) for said, size, weight, _, _ in fitted)
        self.assertLessEqual(wide, 150)
        self.assertLessEqual(sum(size * 1.18 for _, size, _, _, _ in fitted) + gap, 70)
        ratios = [a[1] / b[1] for a, b in zip(fitted, rows)]
        self.assertLess(max(ratios) - min(ratios), .08, 'all rows by the same amount')
        self.assertLess(max(ratios), 1)
        roomy, same_gap = dg._inside(draw, rows, 6, 600, 400)
        self.assertEqual((roomy, same_gap), (rows, 6), 'words that fit are left alone')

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

    def test_a_brick_is_its_colour_with_studs_on_top_and_drops_into_place(self):
        node = {'id': 'a', 'label': 'Snowpipe', 'sub': 'INGESTION', 'x': .5, 'y': .6, 'w': .4, 'h': .2, 'shape': 'brick', 'color': '#f2c230'}
        item = sample(diagram_nodes=[node], diagram_edges=[], step_times=[0])
        fmt = Format(width=640, height=360, fps=30)
        left, top, right, bottom = dg._frame(item, fmt)[3]
        box_top = top + (node['y'] - node['h'] / 2) * (bottom - top)
        yellow = lambda p: p[0] > 180 and 130 < p[1] < 215 and p[2] < 90 and p[3] > 200
        def rows(picture):
            return [y for y in range(fmt.height) if any(yellow(picture.getpixel((x, y))) for x in range(0, fmt.width, 2))]
        done = dg.render_diagram(item, fmt, 1.0)
        filled = rows(done)
        self.assertTrue(filled, 'the brick is drawn in its own colour')
        self.assertLess(min(filled), box_top - 3, 'studs stand above the brick')
        middle = (round((left + right) / 2), round(box_top + node['h'] * (bottom - top) * .3))
        # Its words are dark on a light brick.
        dark = [done.getpixel((x, y)) for x in range(middle[0] - 60, middle[0] + 60) for y in range(middle[1] - 12, middle[1] + 12)]
        self.assertTrue(any(p[0] < 60 and p[1] < 60 and p[3] > 200 for p in dark))
        # Part way through its step it is still above where it lands.
        early = rows(dg.render_diagram(item, fmt, 4 / (len(dg.states(item)) - 1)))
        self.assertTrue(early and min(early) < min(filled) - 5)

    def test_puzzle_pieces_lock_together_and_a_wrong_one_is_pushed_out(self):
        piece = lambda id, x, colour, **more: {'id': id, 'label': id, 'x': x, 'y': .5, 'w': .3, 'h': .3, 'shape': 'puzzle', 'color': colour, **more}
        nodes = [piece('A', .25, '#3b82f6'), piece('B', .55, '#22c55e', step=1, resolve='wrong', resolve_step=2, resolve_note='no')]
        item = sample(diagram_nodes=nodes, diagram_edges=[], step_times=[0, 3, 6])
        fmt = Format(width=640, height=360, fps=30)
        left, top, right, bottom = dg._frame(item, fmt)[3]
        x = lambda share: round(left + share * (right - left))
        mid = round(top + .5 * (bottom - top))
        blue = lambda p: p[2] > 200 and p[0] < 120 and p[3] > 200
        first = dg.render_diagram(item, fmt, dg.states(item).index((0, dg.BUILD_STATES - 1, -1)) / (len(dg.states(item)) - 1))
        # A's knob reaches past its right edge; its socket leaves a hole in its left edge.
        edge_a = x(.25 + .15)
        self.assertTrue(any(blue(first.getpixel((px, mid))) for px in range(edge_a + 2, edge_a + 14)), 'the knob')
        self.assertFalse(blue(first.getpixel((x(.25 - .15) + 6, mid))), 'the socket')
        # B, once ruled out, has moved down out of its slot.
        green = lambda p: p[1] > p[0] + 30 and p[1] > p[2] + 15  # Green, even faded.
        placed = dg.render_diagram(item, fmt, dg.states(item).index((1, dg.BUILD_STATES - 1, -1)) / (len(dg.states(item)) - 1))
        out = dg.render_diagram(item, fmt, 1.0)
        rows = lambda picture: [y for y in range(fmt.height) if any(green(picture.getpixel((px, y))) for px in range(x(.45), x(.65), 3))]
        self.assertTrue(rows(placed) and rows(out))
        self.assertGreater(min(rows(out)), min(rows(placed)) + 20)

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


RICH = dict(focus_dim=.4, focus_release=True, step_times=None,
            diagram_groups=[{'id': 'cloud', 'label': 'AWS', 'x': .25, 'y': .5, 'w': .45, 'h': .9, 'icon': 'cloud', 'step': 0}],
            diagram_nodes=[{'id': 's3', 'label': 'S3 bucket', 'icon': 'bucket', 'shape': 'tile', 'x': .25, 'y': .3, 'w': .3, 'h': .3, 'step': 0},
                           {'id': 'pipe', 'label': 'Snowpipe', 'icon': 'pipe', 'shape': 'tile', 'x': .75, 'y': .3, 'w': .3, 'h': .3, 'step': 1},
                           {'id': 'tbl', 'label': 'Table', 'icon': 'table', 'x': .75, 'y': .75, 'w': .3, 'h': .25, 'step': 2,
                            'resolve': 'right', 'resolve_step': 4},
                           {'id': 'csv', 'label': 'CSV export', 'icon': 'file', 'x': .25, 'y': .75, 'w': .3, 'h': .25, 'step': 2,
                            'resolve': 'wrong', 'resolve_step': 3, 'resolve_note': 'loses governance'}],
            diagram_edges=[{'source': 's3', 'target': 'pipe', 'step': 1, 'flow': True},
                           {'source': 'pipe', 'target': 'tbl', 'step': 2, 'route': 'elbow'}])


class Architecture(unittest.TestCase):
    def test_rules_for_groups_and_answers(self):
        with self.assertRaises(ValidationError):  # A ruling needs its step.
            sample(**{**RICH, 'diagram_nodes': [{**RICH['diagram_nodes'][2], 'resolve_step': None}]})
        with self.assertRaises(ValidationError):  # Group names are unique.
            sample(**{**RICH, 'diagram_groups': RICH['diagram_groups'] * 2})
        with self.assertRaises(ValidationError):
            sample(**{**RICH, 'diagram_edges': [{**RICH['diagram_edges'][0], 'route': 'curvy'}]})

    def test_rulings_and_the_release_add_steps(self):
        rich = sample(**RICH)
        self.assertEqual(dg.step_count(rich.graphic), 6)  # Steps 0-2 build, 3 and 4 rule, 5 lights everything again.
        self.assertEqual(dg.release_step(rich.graphic), 5)
        self.assertEqual(dg.step_count(sample(**{**RICH, 'focus_release': False}).graphic), 5)

    def test_focus_dims_what_is_not_being_explained_then_releases(self):
        rich = sample(**RICH)
        fmt = Format(width=640, height=360, fps=30)
        states = dg.states(rich)
        last = lambda s: max(n for n, k in enumerate(states) if k[0] == s) / (len(states) - 1)
        mean = lambda image, box: sum(image.crop(box).convert('L').getdata()) / ((box[2] - box[0]) * (box[3] - box[1]))
        s3 = (120, 70, 200, 130)  # The S3 tile, lit at step 0, a bystander by step 2.
        early, middle, release = (dg._draw(rich, fmt, last(s)) for s in (0, 2, 5))
        self.assertLess(mean(middle, s3), mean(early, s3) * .8)
        self.assertGreater(mean(release, s3), mean(middle, s3) * 1.15)

    def test_a_wrong_answer_fades_and_the_right_one_glows(self):
        rich = sample(**{**RICH, 'focus_dim': None, 'focus_release': False})
        fmt = Format(width=640, height=360, fps=30)
        image = dg._draw(rich, fmt, 1.0).convert('RGB')
        g = lambda box: [sum(c) / len(c) for c in zip(*image.crop(box).getdata())]
        right, wrong = g((380, 215, 550, 290)), g((90, 215, 262, 290))
        self.assertGreater(right[1], right[0] + 8)  # Green leans in the ruled-in box.
        self.assertLess(sum(wrong), sum(right))

    @unittest.skipUnless(shutil.which('node'), 'node runs the preview code')
    def test_the_preview_counts_the_same_steps(self):
        rich = sample(**RICH)
        root = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'diagram.ts'
        times = [k / 10 for k in range(120)]
        script = f"""import {{ diagramState, diagramStates }} from {json.dumps(str(root))};
const item = {rich.model_dump_json(by_alias=True)};
console.log(JSON.stringify([diagramStates(item).length, {json.dumps(times)}.map((t) => diagramState(item, t))]));"""
        done = subprocess.run(['node', '--experimental-strip-types', '--input-type=module', '-e', script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-500:])
        count, states = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual((count, states), (eg.state_count(rich, 30), [eg.state_at(rich, t, 30) for t in times]))
