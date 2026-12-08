"""Captions through libass inside Kanaa: the cover the two ffmpeg runs (over black and over white) gave, and on the GPU
engine the masks laid over black and white by assPicture (cover), against the picture path and the ffmpeg export."""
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

from app.services import ass_masks
from app.services.timeline_schema import Caption, CaptionLayer, Format, Text, Timeline
from app.services.timeline_service import caption_masks, render_text_image

FMT = Format(width=640, height=360, fps=24)
LAYERS = [
    {'style': 'band', 'position': 'bottom', 'color': '#ffffff', 'highlight': '#4fc3f7', 'size': 44},
    {'style': 'outline', 'position': 'top', 'color': '#e8eef5', 'highlight': None, 'size': 52},
    {'style': 'shadow', 'position': 'center', 'color': '#ffffff', 'highlight': '#9be37a', 'size': 40},
]
LINES = ['Every warehouse runs on credits', 'தமிழ் வரிகள் இங்கே வருகின்றன', 'Snowpipe ▼ loads files ▲ fast']


def layer(number, items=()):
    return CaptionLayer.model_validate({'id': f'c{number}', 'kind': 'captions', 'items': list(items), **LAYERS[number]})


def caption(number, start=0.0):
    words = LINES[number].split()
    return Caption.model_validate({'id': f'k{number}', 'start': start, 'length': 2.0, 'words': [{'w': w, 's': i * 0.3} for i, w in enumerate(words)]})


@unittest.skipUnless(ass_masks.available() and shutil.which('ffmpeg'), 'libass and ffmpeg are needed')
class CaptionCover(unittest.TestCase):
    def test_same_cover_as_the_two_ffmpeg_runs(self):
        for number in range(len(LAYERS)):
            item, look = caption(number), layer(number)
            text = Text(id='t', start=0, length=2, text=item.text)
            for lit in (None, 1):
                with tempfile.TemporaryDirectory() as folder:
                    ours, old = Path(folder) / 'ours.png', Path(folder) / 'old.png'
                    render_text_image(text, FMT, ours, layer=look, lit=lit)
                    with patch('app.services.ass_masks.available', lambda: False):
                        render_text_image(text, FMT, old, layer=look, lit=lit)
                    a, b = (np.asarray(Image.open(p).convert('RGBA')).astype(int) for p in (ours, old))
                    self.assertEqual(np.abs(a - b).max(), 0, (item.text, lit))
                    self.assertGreater(b[..., 3].max(), 0)

    def test_shared_pictures_have_no_masks(self):
        look = layer(0).model_copy(update={'shared_images': True})
        self.assertIsNone(caption_masks(Text(id='t', start=0, length=2, text='a b'), FMT, look))


class CaptionsOnTheGpu(unittest.TestCase):
    def test_gpu_lays_the_masks_as_the_export(self):
        if not (sys.platform == 'darwin' and shutil.which('swiftc') and ass_masks.available()):
            raise unittest.SkipTest('Metal and libass require the Mac')
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        from app.services.timeline_service import render_timeline
        width, height = FMT.width, FMT.height
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            root = Path(root); base = root / 'base.png'
            yy, xx = np.mgrid[:height, :width]
            Image.fromarray(np.stack([xx * 255 // width, yy * 255 // height, np.full_like(xx, 140)], 2).astype(np.uint8)).save(base)
            facts = {1: MediaFacts(path=base, media_type='image', width=width, height=height)}
            layers = [layer(n, [caption(n, start=n * 2.0)]).model_dump(by_alias=True) for n in range(len(LAYERS))]
            timeline = Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': 24}, 'layers': [
                {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2.0 * len(LAYERS)}]}, *layers]})
            self.assertFalse(gpu_render.unsupported(timeline, facts.__getitem__))
            plan = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=root)
            captions = [item for item in plan['items'] if item.get('ass_states')]
            self.assertEqual(len(captions), len(LAYERS))
            self.assertEqual(len(captions[0]['ass_states']), len(LINES[0].split()))  # A state per highlighted word.
            cpu = root / 'cpu.mp4'; render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root; tool = helper(gpu_render.SOURCE)
            gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
            with patch('app.services.timeline_service.caption_masks', lambda *args, **kwargs: None):
                pictures = root / 'pictures.mp4'; gpu_render.render(timeline, facts.__getitem__, pictures, tool=tool)

            def read(path):
                return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                                    capture_output=True, check=True).stdout, np.uint8).reshape(-1, height, width, 3).astype(float)

            def psnr(a, b):
                mse = ((a - b) ** 2).mean(axis=(1, 2, 3))
                return float((10 * np.log10(255 ** 2 / np.maximum(mse, 1e-10))).min())
            gpu_frames, picture_frames, cpu_frames = read(gpu), read(pictures), read(cpu)
            # The engine's caption pictures from the masks are within 1/255 of the picture path's frame for frame; the
            # encoder turns those one-step differences at letter edges into about 51 dB here.
            self.assertGreater(psnr(gpu_frames, picture_frames), 48)
            self.assertGreater(psnr(gpu_frames, cpu_frames), 35)


if __name__ == '__main__':
    unittest.main()
