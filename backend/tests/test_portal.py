"""Portal: a ring of sparks opens onto the next clip and the camera flies through it. How it looks is one file read by both
the preview and the GPU engine (portal.glsl), so what is tested is what the engine is told, and what it draws of it."""
import re
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from app.services import gpu_render, gpu_transitions
from app.services.animation import xfade_name
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline, Transition

FRONTEND = Path(__file__).resolve().parents[2] / 'frontend' / 'src'
W, H, FPS, LASTS = 960, 540, 30, 1.8
BLUE, GREEN = (150, 90, 60), (70, 140, 60)  # The two clips, BGR.


class ThePlan(unittest.TestCase):
    def test_its_light_and_side(self):
        told = lambda **more: gpu_transitions.plan(Transition(kind='portal', duration=LASTS, **more), 54, W, H)['portal']  # noqa: E731
        plain = told()
        self.assertEqual((plain['seconds'], plain['side'], [round(255 * c) for c in plain['color']]), (LASTS, 0, [255, 138, 36]))
        self.assertTrue(Path(plain['shader']).is_file())
        self.assertEqual([told(direction=way)['side'] for way in ('left', 'right', 'up')], [-1, 1, 0])
        self.assertEqual(told(color='#0000ff')['color'], [0, 0, 1])
        self.assertEqual(xfade_name(Transition(kind='portal')), 'circleopen')  # Without the GPU.

    def test_the_preview_draws_the_same_one(self):
        preview = (FRONTEND / 'editor' / 'portal.ts').read_text()
        self.assertEqual(int(re.search(r'PORTAL_SPARKS = (\d+)', preview)[1]), gpu_transitions.PORTAL_SPARKS)
        self.assertIn(f"PORTAL_COLOR = '{gpu_transitions.PORTAL_COLOR}'", (FRONTEND / 'timeline' / 'transitions.ts').read_text())
        # The camera is through where the look's breath of light is, and there its sound lands.
        through = re.search(r'through = \(q - ([0-9.]+)\)', (FRONTEND / 'editor' / 'portal.glsl').read_text())[1]
        self.assertIn(f'THROUGH = {through};', (FRONTEND / 'timeline' / 'effect-sounds.ts').read_text())


class TheEngine(unittest.TestCase):
    def test_it_opens_grows_and_leaves_nothing_behind(self):
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            for n, colour in ((1, BLUE), (2, GREEN)):
                cv2.imwrite(str(folder / f'{n}.png'), np.full((H, W, 3), colour, np.uint8))
            facts = lambda media: MediaFacts(path=folder / f'{media}.png', media_type='image', width=W, height=H)  # noqa: E731
            clips = [{'id': f'c{n}', 'media_id': 1 + n % 2, 'start': 3 * n, 'in': 0, 'out': 3, **({'transition_in': {'kind': 'portal', 'duration': LASTS, **more}} if n else {})}
                     for n, more in enumerate(({}, {}, {'direction': 'left', 'color': '#4060ff'}))]
            work = Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': FPS}, 'layers': [{'id': 'main', 'kind': 'video', 'items': clips}]})
            self.assertEqual(gpu_render.unsupported(work, facts), [])
            gpu_render.render(work, facts, folder / 'gpu.mp4', bitrate=40_000_000, tool=helper(gpu_render.SOURCE))
            film = cv2.VideoCapture(str(folder / 'gpu.mp4'))
            frames = []
            while (read := film.read())[0]:
                frames.append(read[1].astype(int))
        self.assertEqual(len(frames), 9 * FPS)
        at = lambda cut, q: frames[round((cut - LASTS / 2 + q * LASTS) * FPS)]  # noqa: E731
        near = lambda colour, wanted: self.assertLess(np.abs(np.asarray(colour) - wanted).max(), 6, (colour, wanted))  # noqa: E731
        middle = (round(0.47 * H), W // 2)
        OLD, NEW = frames[0][0, 0], frames[round(4.5 * FPS)][0, 0]  # As the video has them.
        # Nothing changes before it, and nothing of it is left after it.
        for frame, colour in ((frames[round((3 - LASTS / 2) * FPS) - 1], OLD), (at(3, 0), OLD), (at(3, 1), NEW), (at(6, 1), OLD)):
            near(frame[::40, ::40].reshape(-1, 3), colour)
        self.assertLess(np.abs(at(3, 53 / 54)[::40, ::40] - NEW).max(), 30)  # And its last frame is nearly there.
        # Half way: the next clip in its middle, the old one round it, and fire between them.
        half = at(3, 0.45)
        self.assertGreater(half[middle][1], half[middle][0] + 30)
        self.assertGreater(half[-1, 0][0], half[-1, 0][1])
        row = half[middle[0]]
        self.assertGreater(row[:, 2].max(), 235)
        self.assertLess(int(np.argmax(row[:W // 2, 2])), W // 2 - 60)
        # What shows of the next clip only grows.
        open_ = [np.mean((frame[..., 1] > frame[..., 0] + 15) & (frame[..., 1] > frame[..., 2] + 15)) for frame in (at(3, q) for q in (0.1, 0.3, 0.5, 0.65, 0.8, 0.95))]
        self.assertTrue(all(b >= a - 0.02 for a, b in zip(open_, open_[1:])), open_)
        self.assertLess(open_[0], 0.02)
        self.assertGreater(open_[-1], 0.9)
        # The second one: blue, and to the left.
        other = at(6, 0.4)
        left, right = (np.abs(other[middle[0], x] - OLD).sum() for x in (round(0.31 * W), round(0.80 * W)))
        self.assertLess(left, right)
        self.assertGreater(other[..., 0].max(), 235)


if __name__ == '__main__':
    unittest.main()
