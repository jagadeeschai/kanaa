"""The camera (camera.py): parallax by depth, depth blur, one-click moves, a cut window, and the GPU engine against
the ffmpeg export."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services import camera, gpu_render, render_window
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline, value_at
from app.services.timeline_service import playing_timeline, render_timeline

W, H = 426, 240


def timeline(cam: dict | None, back_depth: float = 2) -> Timeline:
    return Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': 24}, 'camera': cam, 'layers': [
        {'id': 'back', 'kind': 'video', 'depth': back_depth, 'items': [{'id': 'bg', 'media_id': 1, 'start': 0, 'in': 0, 'out': 3}]},
        {'id': 'front', 'kind': 'video', 'items': [{'id': 'card', 'media_id': 2, 'start': 0, 'in': 0, 'out': 3, 'transform': {'scale': 0.5}}]},
        {'id': 'words', 'kind': 'text', 'items': [
            {'id': 'title', 'start': 0, 'length': 3, 'text': 'Exam map', 'color': '#ffffff', 'style': 'shadow', 'position': 'center', 'size': 40}]},
        {'id': 'notes', 'kind': 'text', 'items': [
            {'id': 'note', 'start': 0, 'length': 3, 'text': 'Source', 'graphic': {'kind': 'source', 'from': [.5, .95], 'to': [.5, .95]}}]}]})


def item(baked: Timeline, identifier: str):
    return next(i for layer in baked.layers for i in layer.items if i.id == identifier)


PUSH = {'keyframes': {'zoom': [{'t': 0, 'v': 1, 'ease': 'easeInOut'}, {'t': 3, 'v': 1.2}]}}
PAN = {'keyframes': {'x': [{'t': 0, 'v': -0.05}, {'t': 3, 'v': 0.05}]}}


class Bake(unittest.TestCase):
    def test_no_camera_changes_nothing(self):
        plain = timeline(None)
        self.assertIs(camera.bake(plain), plain)

    def test_a_push_in_grows_far_layers_less(self):
        baked = camera.bake(timeline(PUSH))
        self.assertIsNone(baked.camera)
        card, bg, title = item(baked, 'card'), item(baked, 'bg'), item(baked, 'title')
        self.assertAlmostEqual(value_at(card.transform, 'scale', 3), 0.5 * 1.2, 5)
        self.assertAlmostEqual(value_at(bg.transform, 'scale', 3), 1.1, 5)  # Twice as far: half the push.
        self.assertAlmostEqual(value_at(title.transform, 'scale', 3), 1.2, 5)
        self.assertEqual(card.transform.keyframes['scale'][0].ease, 'easeInOut')  # The camera's own ease.

    def test_a_pan_moves_far_layers_less_and_covers_their_edges(self):
        baked = camera.bake(timeline(PAN))
        card, bg = item(baked, 'card'), item(baked, 'bg')
        self.assertAlmostEqual(value_at(card.transform, 'x', 3), 0.45, 5)
        self.assertAlmostEqual(value_at(bg.transform, 'x', 3), 0.475, 5)
        self.assertAlmostEqual(bg.transform.scale, 1.05, 5)  # Drawn big enough that the pan never shows an edge.

    def test_sources_stay_put(self):
        note = item(camera.bake(timeline(PAN)), 'note')
        self.assertEqual(note.transform.keyframes, {})

    def test_depth_blur_softens_pictures_away_from_the_focus(self):
        baked = camera.bake(timeline({**PUSH, 'depth_blur': 1}))
        self.assertAlmostEqual(item(baked, 'bg').transform.blur, camera.BLUR_PER_STOP, 6)  # One doubling from the focus.
        self.assertEqual(item(baked, 'card').transform.blur, 0)
        self.assertEqual(item(baked, 'title').transform.blur, 0)  # Text stays sharp.

    def test_a_focus_pull_is_keyed(self):
        pull = {'depth_blur': 1, 'keyframes': {'focus': [{'t': 0, 'v': 1}, {'t': 3, 'v': 2}]}}
        bg = item(camera.bake(timeline(pull)), 'bg')
        self.assertAlmostEqual(value_at(bg.transform, 'blur', 0), camera.BLUR_PER_STOP, 6)
        self.assertAlmostEqual(value_at(bg.transform, 'blur', 3), 0, 6)

    def test_item_moves_and_camera_moves_combine(self):
        data = timeline(PAN).model_dump(by_alias=True)
        data['layers'][1]['items'][0]['transform'] = {'scale': 0.5, 'keyframes': {'y': [{'t': 0, 'v': 0.4}, {'t': 3, 'v': 0.6}]}}
        card = item(camera.bake(Timeline.model_validate(data)), 'card')
        self.assertAlmostEqual(value_at(card.transform, 'y', 3), 0.6, 5)
        self.assertAlmostEqual(value_at(card.transform, 'x', 3), 0.45, 5)
        self.assertGreaterEqual(len(card.transform.keyframes['x']), 4)  # A key every second where both move.

    def test_playing_timeline_bakes(self):
        self.assertIsNone(playing_timeline(timeline(PUSH)).camera)

    def test_a_cut_window_keeps_the_camera_where_it_was(self):
        whole = camera.bake(timeline(PUSH))
        part, moved = render_window.cut(timeline(PUSH), 1.5, 3)
        self.assertEqual(moved, 1.5)
        for name in ('card', 'bg'):
            self.assertAlmostEqual(value_at(item(part, name).transform, 'scale', 0.5), value_at(item(whole, name).transform, 'scale', 2.0), 4)


class Fixture(unittest.TestCase):
    def test_the_preview_cases_are_current(self):
        import json
        root = Path(__file__).resolve().parents[2]
        fresh = json.loads(subprocess.run([sys.executable, str(root / 'tools' / 'camera_fixture.py')], capture_output=True, text=True, check=True).stdout)
        saved = json.loads((root / 'frontend' / 'tests' / 'camera-cases.json').read_text())
        self.assertEqual(fresh, saved, 'Run tools/camera_fixture.py again: camera.py changed.')


class Presets(unittest.TestCase):
    def test_moves_are_valid_cameras(self):
        for name in ('push', 'left', 'right', 'drift'):
            with self.subTest(name):
                Timeline.model_validate({**timeline(None).model_dump(by_alias=True), 'camera': camera.preset(name, 20, [6, 12.5])})
        self.assertIsNone(camera.preset('off', 20))

    def test_a_drift_turns_at_each_cut(self):
        keys = camera.preset('drift', 20, [1, 6, 12.5])['keyframes']['x']
        self.assertEqual([k['t'] for k in keys], [0, 6, 12.5, 20])  # Too near the start for a turn: none at 1.
        self.assertEqual([k['v'] > 0 for k in keys], [False, True, False, True])


class GpuSupport(unittest.TestCase):
    def test_the_camera_stays_on_the_gpu(self):
        facts = {1: MediaFacts(path=Path('a.png'), media_type='image', width=W, height=H), 2: MediaFacts(path=Path('b.png'), media_type='image', width=W, height=H)}
        self.assertEqual(gpu_render.unsupported(playing_timeline(timeline({**PUSH, **PAN, 'keyframes': {**PUSH['keyframes'], **PAN['keyframes']}, 'depth_blur': 1})), facts.__getitem__), [])


@unittest.skipUnless(shutil.which('ffmpeg') and sys.platform == 'darwin' and shutil.which('swiftc'), 'needs ffmpeg and Metal')
class CameraOnTheGpu(unittest.TestCase):
    def test_the_gpu_draws_the_camera_as_the_export_does(self):
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            yy, xx = np.mgrid[:H, :W]
            Image.fromarray(np.stack([xx * 255 // W, yy * 255 // H, np.full_like(xx, 120)], 2).astype(np.uint8)).save(root / 'a.png')
            Image.fromarray(np.stack([np.full_like(xx, 230), yy * 200 // H, np.full_like(xx, 60)], 2).astype(np.uint8)).save(root / 'b.png')
            facts = {1: MediaFacts(path=root / 'a.png', media_type='image', width=W, height=H), 2: MediaFacts(path=root / 'b.png', media_type='image', width=W, height=H)}
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root
                tool = helper(gpu_render.SOURCE)
            read = lambda path: np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout, np.uint8).reshape(-1, H, W, 3).astype(float)
            both = {'depth_blur': 1, 'keyframes': {**PUSH['keyframes'], **PAN['keyframes']}}
            for name, cam in (('push', PUSH), ('pan and depth blur', both)):
                # Pictures only: a growing title's letters already differ by a few dB between the two (without a camera too).
                pictures = lambda: Timeline.model_validate({**(data := timeline(cam).model_dump(by_alias=True)), 'layers': data['layers'][:2]})
                with self.subTest(name):
                    cpu, gpu = root / f'{name}-cpu.mp4', root / f'{name}-gpu.mp4'
                    with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
                        render_timeline(pictures(), facts.__getitem__, lambda a: a, cpu, lambda _: None, hardware=False)
                    gpu_render.render(pictures(), facts.__getitem__, gpu, tool=tool)
                    a, b = read(cpu), read(gpu)
                    psnr = 10 * np.log10(255 ** 2 / np.maximum(((a - b) ** 2).mean(axis=(1, 2, 3)), 1e-10))
                    print(f'camera {name} GPU dB: worst', round(float(psnr.min()), 2), 'average', round(float(psnr.mean()), 2))
                    self.assertGreaterEqual(psnr.min(), 30)  # As test_gpu_render for moving clips: sub-pixel edges.
                    self.assertGreater(psnr.mean(), 35)
                    self.assertGreater(np.abs(a[-1] - a[0]).mean(), 3, 'the camera moves')


if __name__ == '__main__':
    unittest.main()
