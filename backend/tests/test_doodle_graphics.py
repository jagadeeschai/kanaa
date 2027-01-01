"""Hand-drawn marks and flying birds: their states are the page's own, each is drawn, moves and stays in its place, and the
GPU engine draws what the CPU picture shows (Mac only)."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

from app.services import doodle_graphics as dg
from app.services import explainer_graphics as eg
from app.services import stroke_graphics as sg
from app.services.timeline_schema import Format, Text

FMT = Format(width=480, height=270, fps=24)
PAGE = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'doodles.ts'


def item(kind='doodle', style='hand-drawn', enter=.65, **graphic) -> Text:
    return Text.model_validate({'id': 'a', 'start': 0, 'length': 2, 'text': 'x', 'style': 'plain', 'position': 'center', 'color': '#ffcc00', 'size': 44, 'enter': {'preset': 'reveal', 'duration': enter} if enter else None,
                                'graphic': {'kind': kind, 'style': style, 'from': [.5, .5], 'to': [.5, .5], 'width': .2, 'height': .4, 'line_width': .014, **graphic}})


def cover(one, progress=1.0) -> np.ndarray:
    return np.asarray(sg.picture(one, FMT, progress))[..., 3]


class Doodles(unittest.TestCase):
    def test_every_mark_is_drawn_about_its_place(self):
        for name in dg.DOODLES:
            with self.subTest(name):
                ink = cover(item(doodle=name)) > 100
                self.assertGreater(ink.sum(), 150)
                rows, cols = np.nonzero(ink)
                self.assertTrue(abs(cols.mean() - 240) < 40 and abs(rows.mean() - 135) < 40)
                self.assertFalse(ink[0].any() or ink[-1].any() or ink[:, 0].any() or ink[:, -1].any())

    def test_a_mark_is_written_on_and_then_never_holds_still(self):
        one = item(doodle='heart')
        many = dg.states(one)
        pictures = [cover(one, n / (many - 1)) for n in range(many)]
        inked = [int((p > 100).sum()) for p in pictures]
        self.assertLess(inked[0], inked[3]); self.assertLess(inked[3], inked[many - 4])
        for a, b in ((-1, -2), (-2, -3), (-1, -3)):
            self.assertGreater(np.abs(pictures[a].astype(int) - pictures[b]).max(), 60)
            self.assertLess(abs(inked[a] - inked[b]), .12 * inked[a])  # The same mark, by the same hand.

    def test_each_part_takes_the_next_colour(self):
        seen = np.asarray(sg.picture(item(doodle='hearts', style='clean', colors=['#ff0000', '#00ff00', '#0000ff']), FMT, 1)).astype(int)
        for k in range(3):
            self.assertGreater(((seen[..., k] > 200) & (seen[..., :3].sum(-1) < 260) & (seen[..., 3] > 200)).sum(), 40)

    def test_birds_beat_their_wings_in_eight_poses_and_face_where_they_fly(self):
        right, left = (item('birds', 'clean', None, birds=1, height=.5, facing=way) for way in ('right', 'left'))
        self.assertEqual(dg.states(right), 8)
        poses = [cover(right, n / 7) for n in range(8)]
        self.assertGreater(min(np.abs(a.astype(int) - b).mean() for n, a in enumerate(poses) for b in poses[:n]), .5)
        self.assertLess(np.abs(cover(left)[:, ::-1].astype(int) - cover(right)).mean(), 6)
        flock = [(cover(item('birds', 'clean', None, birds=many, height=.1)) > 100).sum() for many in (1, 3, 6)]
        self.assertTrue(flock[0] < flock[1] < flock[2])

    def test_kokku_butterflies_and_bees_fly_too(self):
        seen = {}
        for name in dg.BIRDS:
            poses = [cover(item('birds', 'clean', None, birds=1, height=.45, bird=name), n / 7) for n in range(8)]
            self.assertGreater(min((p > 100).sum() for p in poses), 150, name)
            self.assertGreater(max(np.abs(p.astype(int) - poses[0]).mean() for p in poses), .3, name)
            self.assertFalse(any(p[0].any() or p[-1].any() for p in poses), name)
            left = cover(item('birds', 'clean', None, birds=1, height=.45, bird=name, facing='left'))
            self.assertLess(np.abs(left[:, ::-1].astype(int) - poses[-1]).mean(), 6, name)
            seen[name] = poses[2]
        self.assertGreater(np.abs(seen['bird'].astype(int) - seen['egret']).mean(), 3)
        self.assertTrue(np.array_equal(seen['bird'], cover(item('birds', 'clean', None, birds=1, height=.45), 2 / 7)))  # As it was before.

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_page_counts_the_same_states(self):
        cases = [item(), item(enter=None), item(enter=3), item('birds', 'clean', None)]
        times = [n / 24 for n in range(49)]
        script = (f"import {{doodleStates, doodleState, DOODLES}} from {json.dumps(PAGE.as_uri())};"
                  "const {items, times} = JSON.parse(process.argv[1]);"
                  "console.log(JSON.stringify([DOODLES.map((one) => one.id).sort(), items.map((one) => [doodleStates(one), times.map((t) => doodleState(one, t))])]));")
        sent = json.dumps({'items': [one.model_dump(by_alias=True) for one in cases], 'times': times})
        names, counted = json.loads(subprocess.run(['node', '--input-type=module', '-e', script, sent], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(names, sorted(dg.DOODLES))
        self.assertEqual(counted, [[dg.states(one), [dg.state_at(one, t) for t in times]] for one in cases])
        self.assertEqual([eg.state_count(one, 24) for one in cases], [dg.states(one) for one in cases])

    def test_a_filled_shape_covers_what_is_inside_it(self):
        ink = np.asarray(sg.picture(item('birds', 'clean', None, birds=1, height=.6), FMT, 0))
        self.assertGreater(ink[128:142, 232:246, 3].min(), 250)  # Its body has no holes.


class OnTheGpu(unittest.TestCase):
    def test_marks_and_birds_on_the_gpu(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from test_sequence_graphics import compare_gpu
        for make, style, least in ((lambda: item(doodle='notes'), 'hand-drawn', 32), (lambda: item(doodle='what'), 'clean', 34), (lambda: item(doodle='sparkles'), 'neon', 34),
                                   (lambda: item('birds', enter=None, height=.14), 'clean', 34), (lambda: item('birds', enter=None, height=.14, from_above=True), 'clean', 34),
                                   *((lambda bird=bird: item('birds', enter=None, height=.3, birds=2, bird=bird), 'clean', 30) for bird in ('egret', 'butterfly', 'bee'))):
            worst, _ = compare_gpu(make, style, 480, 270)
            print('\n', make().graphic.kind, style, round(worst, 1), 'dB')
            self.assertGreater(worst, least, style)


if __name__ == '__main__':
    unittest.main()
