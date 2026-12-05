"""Light the explainer (lighting.py) and the backlight graphic: a finish, a backlight behind each big graphic on its own
layer under the graphics, breathing, again replacing, off removing; drawn the same on the GPU as by ffmpeg."""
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

from app.services import gpu_render
from app.services.lighting import light
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Text, Timeline, Format
from app.services.timeline_service import render_text_image, render_timeline

W, H = 426, 240
STEPS = {'kind': 'step-list', 'from': [.5, .5], 'to': [.5, .5], 'width': .6, 'height': .5, 'steps': ['One', 'Two']}
CODE = {'kind': 'code', 'from': [.6, .5], 'to': [.6, .5], 'width': .5, 'height': .5, 'code_lines': ['SELECT 1;']}


def timeline() -> dict:
    return Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': 24}, 'finish': {'vignette': .7}, 'layers': [
        {'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 12}]},
        {'id': 'words', 'kind': 'text', 'items': [{'id': 'steps', 'start': 1, 'length': 9, 'text': 'Steps', 'color': '#ffffff', 'graphic': STEPS},
                                                  {'id': 'label', 'start': 10, 'length': 2, 'text': 'Just words', 'color': '#ffffff'}]},
        {'id': 'more', 'kind': 'text', 'depth': 0.6, 'items': [{'id': 'code', 'start': 3, 'length': 4, 'text': 'Code', 'color': '#ffffff', 'graphic': CODE}]}]}).model_dump(mode='json', by_alias=True)


class Light(unittest.TestCase):
    def test_lights_each_big_graphic_under_the_graphics(self):
        lit = light(timeline())
        Timeline.model_validate(lit)
        self.assertEqual(lit['finish']['vignette'], .7)  # Never weaker than set.
        self.assertEqual(lit['finish']['grain'], .12)
        ids = [layer['id'] for layer in lit['layers']]
        self.assertEqual(ids, ['main', 'backlights', 'backlights-2', 'words', 'more'])  # Overlapping lights: two lanes.
        first = lit['layers'][1]['items'][0]
        self.assertEqual((first['start'], first['length'], first['graphic']['kind']), (1, 9, 'backlight'))
        self.assertGreater(len(first['transform']['keyframes']['opacity']), 3)  # It breathes.
        self.assertEqual(lit['layers'][2]['depth'], 0.6)  # At its graphic's depth, for the camera.

    def test_again_replaces_and_off_removes(self):
        twice = light(light(timeline()))
        self.assertEqual(sum(layer['id'].startswith('backlights') for layer in twice['layers']), 2)
        self.assertFalse(any(layer['id'].startswith('backlights') for layer in light(twice, off=True)['layers']))

    def test_a_backlight_is_a_soft_coloured_light(self):
        item = Text.model_validate({'id': 'b', 'start': 0, 'length': 2, 'text': 'Backlight', 'color': '#3aa3c9', 'graphic': {'kind': 'backlight', 'from': [.5, .5], 'to': [.5, .5], 'width': .5, 'height': .5, 'dim': .5}})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'b.png'
            render_text_image(item, Format(width=W, height=H, fps=24), path)
            pixels = np.asarray(Image.open(path).convert('RGBA')).astype(int)
        centre, corner = pixels[H // 2, W // 2], pixels[5, 5]
        self.assertGreater(centre[3], 100)
        self.assertEqual(corner[3], 0)
        self.assertGreater(centre[2], centre[0])  # Its colour: blue-green.

    def test_lit_stays_on_the_gpu(self):
        facts = {1: MediaFacts(path=Path('a.png'), media_type='image', width=W, height=H)}
        self.assertEqual(gpu_render.unsupported(Timeline.model_validate(light(timeline())), facts.__getitem__), [])


@unittest.skipUnless(shutil.which('ffmpeg') and sys.platform == 'darwin' and shutil.which('swiftc'), 'needs ffmpeg and Metal')
class LightOnTheGpu(unittest.TestCase):
    def test_the_gpu_lights_as_the_export_does(self):
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            yy, xx = np.mgrid[:H, :W]
            Image.fromarray(np.stack([20 + xx * 40 // W, 30 + yy * 40 // H, np.full_like(xx, 60)], 2).astype(np.uint8)).save(root / 'a.png')
            facts = {1: MediaFacts(path=root / 'a.png', media_type='image', width=W, height=H)}
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root
                tool = helper(gpu_render.SOURCE)
            read = lambda path: np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout, np.uint8).reshape(-1, H, W, 3).astype(float)
            data = light(timeline())
            data['layers'] = [layer for layer in data['layers'] if layer['id'] in ('main', 'backlights')]  # The lights themselves.
            lit = Timeline.model_validate(data)
            cpu, gpu = root / 'cpu.mp4', root / 'gpu.mp4'
            with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
                render_timeline(lit, facts.__getitem__, lambda a: a, cpu, lambda _: None, hardware=False)
            gpu_render.render(lit, facts.__getitem__, gpu, tool=tool)
            a, b = read(cpu), read(gpu)
            psnr = 10 * np.log10(255 ** 2 / np.maximum(((a - b) ** 2).mean(axis=(1, 2, 3)), 1e-10))
            print('light GPU dB: worst', round(float(psnr.min()), 2), 'average', round(float(psnr.mean()), 2))
            self.assertGreaterEqual(psnr.min(), 30)
            self.assertGreater(psnr.mean(), 35)
            self.assertGreater(a[5 * 24][H // 2, W // 2].sum(), a[0][H // 2, W // 2].sum() + 20, 'the backlight shows')


if __name__ == '__main__':
    unittest.main()
