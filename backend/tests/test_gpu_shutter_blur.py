"""Blur on fast moves (Timeline.shutter_blur): which items the engine smears, and a real render of a fast slide, whose
edge spreads over the distance it travels while a 180° shutter is open, while still things stay exactly as they were."""
import subprocess
import unittest
from types import SimpleNamespace

import numpy as np

from app.services import gpu_render
from app.services.timeline_schema import Timeline
from tests import test_gpu_render as base


def work(shutter=True, **title):
    """One second at 30 fps: a still picture, an orange square sliding across fast, a still logo and a title."""
    return Timeline.model_validate({'format': {'width': 640, 'height': 360, 'fps': 30}, 'shutter_blur': shutter, 'layers': [
        {'id': 'main', 'kind': 'video', 'items': [{'id': 'm', 'media_id': 2, 'start': 0, 'in': 0, 'out': 1}]},
        {'id': 'over', 'kind': 'video', 'items': [{'id': 'square', 'media_id': 5, 'start': 0, 'in': 0, 'out': 1,
            'transform': {'y': .5, 'scale': .3, 'keyframes': {'x': [{'t': 0, 'v': .15}, {'t': 1, 'v': .85}]}}}]},
        {'id': 'still', 'kind': 'video', 'items': [{'id': 'logo', 'media_id': 5, 'start': 0, 'in': 0, 'out': 1, 'transform': {'x': .9, 'y': .15, 'scale': .1}}]},
        {'id': 'words', 'kind': 'text', 'items': [{'id': 't', 'start': 0, 'length': 1, 'text': 'FAST', 'size': 40, 'style': 'plain',
            'transform': {'keyframes': {'y': [{'t': 0, 'v': .9}, {'t': 1, 'v': .6}]}}, **title}]}]})


class Plan(unittest.TestCase):
    facts = staticmethod(lambda _: SimpleNamespace(path='x.png', media_type='image', width=400, height=400, rotation=0, is_hdr=False, duration=None))

    def test_moving_items_get_the_shutter_and_only_when_it_is_on(self):
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            items = gpu_render.plan(work(), self.facts, Path(folder) / 'o.mp4', 4000, Path(folder))['items']
            self.assertTrue(all(item.get('shutter') == [1] * item['frames'] for item in items), [item.get('shutter') for item in items])
            off = gpu_render.plan(work(False), self.facts, Path(folder) / 'o.mp4', 4000, Path(folder))['items']
            self.assertTrue(all(item.get('shutter') is None for item in off))

    def test_3d_and_knockout_titles_keep_sharp(self):
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            for title in ({'transform': {'tilt_x': 20}}, {'knockout': '#000000'}):
                items = gpu_render.plan(work(**title), self.facts, Path(folder) / 'o.mp4', 4000, Path(folder))['items']
                self.assertIsNone(items[-1].get('shutter'), title)

    def test_a_transition_keeps_sharp(self):
        from pathlib import Path
        import tempfile
        timeline = work()
        timeline.layers[0].items[0].out = .5
        second = timeline.layers[0].items[0].model_copy(update={'id': 'n', 'start': .5})
        second.transition_in = type(second).model_fields['transition_in'].annotation.__args__[0](kind='crossfade', duration=.2)
        timeline.layers[0].items.append(second)
        with tempfile.TemporaryDirectory() as folder:
            first, after = gpu_render.plan(timeline, self.facts, Path(folder) / 'o.mp4', 4000, Path(folder))['items'][:2]
        self.assertEqual(first['shutter'][-6:], [0] * 3 + [0] * 3)  # Its last 3 frames and the 3 it plays on for.
        self.assertEqual(first['shutter'][0], 1)
        self.assertEqual(after['shutter'][:6], [0] * 6)
        self.assertEqual(after['shutter'][-1], 1)


class Rendered(base.Rendered):
    def frame(self, path, k, width=640, height=360):
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-vf', f'select=eq(n\\,{k})', '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                             capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(height, width, 3).astype(float)

    def test_a_fast_slide_smears_over_its_shutter_and_still_things_do_not(self):
        sharp, smeared, empty = self.root / 'sharp.mp4', self.root / 'smeared.mp4', self.root / 'empty.mp4'
        gpu_render.render(work(False), self.facts.__getitem__, sharp, tool=self.tool)
        gpu_render.render(work(True), self.facts.__getitem__, smeared, tool=self.tool)
        without = work(True)
        without.layers[1].items[0].transform.opacity = 0
        gpu_render.render(without, self.facts.__getitem__, empty, tool=self.tool)
        a, b, under = self.frame(sharp, 15), self.frame(smeared, 15), self.frame(empty, 15)
        # The square moves 0.7 × 640 px a second: 15 px a frame, 7.5 px while the shutter is open. Along a row through it,
        # its left edge's ramp (pixels part way between the picture under it and the square) widens by about that much.
        def ramp(picture):
            cover = np.abs(picture - under).sum(axis=2)[180]
            cover = cover / cover.max()
            first_inside = int(np.argmax(cover > .9))
            last_outside = max(x for x in range(first_inside) if cover[x] < .1)
            return first_inside - last_outside
        print(f'\nedge ramp: sharp {ramp(a)} px, with the shutter {ramp(b)} px')
        self.assertLessEqual(ramp(a), 3)
        self.assertGreaterEqual(ramp(b), 6)
        self.assertLessEqual(ramp(b), 11)
        # The still logo (top right) and the still picture away from the square are untouched by the shutter.
        corner = (slice(20, 90), slice(540, 620))
        self.assertLess(np.abs(a[corner] - b[corner]).mean(), 1.0)
        band = (slice(10, 60), slice(0, 400))
        self.assertLess(np.abs(a[band] - b[band]).mean(), 1.0)


if __name__ == '__main__':
    unittest.main()
