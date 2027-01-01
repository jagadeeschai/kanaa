"""Dream wave: the picture sways in long soft waves and melts into the next. Its look is one file read by both the preview and
the GPU engine (dream.glsl), so what is tested is what the engine is told, and what it draws of it."""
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
W, H, FPS, LASTS = 960, 540, 30, 2.0


class Dream(unittest.TestCase):
    def test_what_the_engine_is_told(self):
        told = gpu_transitions.plan(Transition(kind='dream', duration=LASTS), 60, W, H)['portal']
        self.assertEqual((Path(told['shader']).name, told['seconds'], told['sparks']), ('dream.glsl', LASTS, 0))
        self.assertTrue(Path(told['shader']).is_file())
        self.assertEqual(gpu_transitions.plan(Transition(kind='dream', color='#0000ff'), 60, W, H)['portal']['color'], [0, 0, 1])
        self.assertIn(f"DREAM_COLOR = '{gpu_transitions.DREAM_COLOR}'", (FRONTEND / 'timeline' / 'transitions.ts').read_text())
        self.assertEqual(xfade_name(Transition(kind='dream')), 'fade')  # Without the GPU.

    def test_it_sways_melts_and_comes_to_rest(self):
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            old = np.full((H, W, 3), (150, 90, 60), np.uint8)
            old[:, W // 2 - 20:W // 2 + 20] = 235  # A white post, to see it sway.
            cv2.imwrite(str(folder / '1.png'), old)
            cv2.imwrite(str(folder / '2.png'), np.full((H, W, 3), (70, 140, 60), np.uint8))
            facts = lambda media: MediaFacts(path=folder / f'{media}.png', media_type='image', width=W, height=H)  # noqa: E731
            clips = [{'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2}, {'id': 'b', 'media_id': 2, 'start': 2, 'in': 0, 'out': 2, 'transition_in': {'kind': 'dream', 'duration': LASTS}}]
            work = Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': FPS}, 'layers': [{'id': 'main', 'kind': 'video', 'items': clips}]})
            self.assertEqual(gpu_render.unsupported(work, facts), [])
            gpu_render.render(work, facts, folder / 'gpu.mp4', bitrate=40_000_000, tool=helper(gpu_render.SOURCE))
            film, frames = cv2.VideoCapture(str(folder / 'gpu.mp4')), []
            while (read := film.read())[0]:
                frames.append(read[1].astype(int))
        self.assertEqual(len(frames), 4 * FPS)
        at = lambda q: frames[round((2 - LASTS / 2 + q * LASTS) * FPS)]  # noqa: E731
        # Still at both ends: it starts as the old picture and ends as the next one.
        self.assertLess(np.abs(at(0) - frames[0]).max(), 12)
        self.assertLess(np.abs(at(59 / 60) - frames[-1]).max(), 12)
        # In between the post is no longer straight: its middle moves from row to row, as a long wave does.
        early = at(0.3)
        rows = np.arange(20, H - 20, 10)
        light = early[rows].sum(2) - np.median(early[rows].sum(2), axis=1, keepdims=True)
        middles = (np.clip(light, 30, None) * np.arange(W)).sum(1) / np.clip(light, 30, None).sum(1)
        self.assertGreater(np.ptp(middles), 8)
        self.assertLess(np.abs(np.diff(middles)).max(), 8)
        # No dark edge shows at any moment, and half way both are there.
        for q in (0.2, 0.35, 0.5, 0.65, 0.8):
            frame = at(q)
            edge = np.concatenate([frame[:3].reshape(-1, 3), frame[-3:].reshape(-1, 3), frame[:, :3].reshape(-1, 3), frame[:, -3:].reshape(-1, 3)])
            self.assertGreater(edge.sum(1).min(), 230, q)
        half = at(0.5)[H // 2 - 60:H // 2 + 60, :200].mean((0, 1))
        self.assertTrue(85 < half[0] < 190 and 95 < half[1] < 190, half)


if __name__ == '__main__':
    unittest.main()
