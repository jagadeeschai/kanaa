"""Chroma key on the GPU engine: the keyed picture over a backing, as the export's chromakey + despill draws it."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from app.services import gpu_render
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline

W, H = 426, 240
KEY = {'color': '#00b140', 'similarity': 0.08, 'softness': 0.06, 'spill': 0.5}


def timeline(chroma=None) -> Timeline:
    return Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': 24}, 'layers': [
        {'id': 'main', 'kind': 'video', 'items': [{'id': 'back', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2}]},
        {'id': 'over', 'kind': 'video', 'items': [{'id': 'screen', 'media_id': 2, 'start': 0, 'in': 0, 'out': 2, **({'chroma': chroma} if chroma else {})}]}]})


def facts_for(root: Path):
    return {1: MediaFacts(path=root / 'back.png', media_type='image', width=W, height=H),
            2: MediaFacts(path=root / 'screen.png', media_type='image', width=W, height=H)}


def pictures(root: Path):
    yy, xx = np.mgrid[:H, :W]
    Image.fromarray(np.stack([xx * 255 // W, np.full_like(xx, 60), yy * 255 // H], 2).astype(np.uint8)).save(root / 'back.png')
    green = Image.new('RGB', (W, H), (0, 177, 64))
    draw = ImageDraw.Draw(green)
    draw.ellipse((W // 2 - 60, H // 2 - 60, W // 2 + 60, H // 2 + 60), fill=(210, 90, 40))
    draw.rectangle((30, 30, 120, 90), fill=(240, 220, 60))
    green.save(root / 'screen.png')


class ChromaSupport(unittest.TestCase):
    def test_a_keyed_clip_stays_on_the_gpu(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pictures(root)
            facts = facts_for(root)
            self.assertEqual(gpu_render.unsupported(timeline(KEY), facts.__getitem__), [])

    def test_the_key_constants_match_the_shader(self):
        key = gpu_render.key_constants(Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': 24}, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 2, 'start': 0, 'in': 0, 'out': 1, 'chroma': KEY}]}]}).layers[0].items[0].chroma)
        self.assertEqual(key['kind'], 1, 'a green screen pulls green')
        self.assertAlmostEqual(key['u'], round(128 + 224 * ((64 / 255) - (0.2126 * 0 + 0.7152 * (177 / 255) + 0.0722 * (64 / 255))) / 1.8556) / 255, places=5)
        blue = dict(KEY, color='#1040c0')
        item = Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': 24}, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 2, 'start': 0, 'in': 0, 'out': 1, 'chroma': blue}]}]}).layers[0].items[0]
        self.assertEqual(gpu_render.key_constants(item.chroma)['kind'], 2, 'a blue screen pulls blue')


@unittest.skipUnless(shutil.which('ffmpeg') and sys.platform == 'darwin' and shutil.which('swiftc'), 'needs ffmpeg and Metal')
class ChromaOnTheGpu(unittest.TestCase):
    def test_the_gpu_keys_as_the_export_does(self):
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pictures(root)
            facts = facts_for(root)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root
                tool = helper(gpu_render.SOURCE)
            read = lambda path: np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout, np.uint8).reshape(-1, H, W, 3).astype(float)
            cpu, gpu = root / 'cpu.mp4', root / 'gpu.mp4'
            with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
                render_timeline(timeline(KEY), facts.__getitem__, lambda a: a, cpu, lambda _: None, hardware=False)
            gpu_render.render(timeline(KEY), facts.__getitem__, gpu, tool=tool)
            a, b = read(cpu), read(gpu)
            psnr = 10 * np.log10(255 ** 2 / np.maximum(((a - b) ** 2).mean(axis=(1, 2, 3)), 1e-10))
            print('chroma GPU dB: worst', round(float(psnr.min()), 2), 'average', round(float(psnr.mean()), 2))
            self.assertGreaterEqual(psnr.min(), 30)
            # The key actually happened: the backing shows where the green was.
            middle = a[10, H // 2 - 80, W // 2]
            self.assertGreater(middle[0], 100, 'the circle subject stays')


if __name__ == '__main__':
    unittest.main()
