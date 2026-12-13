"""Adjustment layers on the GPU engine: a span grades everything below it, fading in and out, as the export does."""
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
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline

W, H = 426, 240


def timeline(**span) -> Timeline:
    return Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': 24}, 'layers': [
        {'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 3}]},
        {'id': 'mood', 'kind': 'adjust', 'items': [{'id': 'm', 'start': 0.5, 'length': 2, 'fade_in': 0.5, 'fade_out': 0.5, **span}]},
        {'id': 'words', 'kind': 'text', 'items': [{'id': 't', 'start': 0, 'length': 3, 'text': 'நிலவே', 'color': '#ffffff', 'style': 'shadow', 'position': 'center', 'size': 50}]}]})


class AdjustSupport(unittest.TestCase):
    def test_a_grade_and_a_glow_stay_on_the_gpu(self):
        facts = {1: MediaFacts(path=Path('a.png'), media_type='image', width=W, height=H)}
        self.assertEqual(gpu_render.unsupported(timeline(look='warm'), facts.__getitem__), [])
        self.assertEqual(gpu_render.unsupported(timeline(dreamy_glow={'intensity': 0.5}), facts.__getitem__), [])  # tests/test_gpu_fx.py


@unittest.skipUnless(shutil.which('ffmpeg') and sys.platform == 'darwin' and shutil.which('swiftc'), 'needs ffmpeg and Metal')
class AdjustOnTheGpu(unittest.TestCase):
    def test_the_gpu_grades_as_the_export_does(self):
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            yy, xx = np.mgrid[:H, :W]
            Image.fromarray(np.stack([xx * 255 // W, yy * 255 // H, np.full_like(xx, 140)], 2).astype(np.uint8)).save(root / 'a.png')
            facts = {1: MediaFacts(path=root / 'a.png', media_type='image', width=W, height=H)}
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root
                tool = helper(gpu_render.SOURCE)
            read = lambda path: np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout, np.uint8).reshape(-1, H, W, 3).astype(float)
            for name, span in (('warm', {'look': 'warm'}), ('mono', {'look': 'mono', 'adjust': {'contrast': 1.2}}), ('wheels', {'look': 'vivid', 'wheels': {'shadows': {'hue': 220, 'amount': 0.3}, 'highlights': {'hue': 40, 'amount': 0.3, 'brightness': 0.1}}})):
                with self.subTest(name):
                    cpu, gpu = root / f'{name}-cpu.mp4', root / f'{name}-gpu.mp4'
                    with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
                        render_timeline(timeline(**span), facts.__getitem__, lambda a: a, cpu, lambda _: None, hardware=False)
                    gpu_render.render(timeline(**span), facts.__getitem__, gpu, tool=tool)
                    a, b = read(cpu), read(gpu)
                    psnr = 10 * np.log10(255 ** 2 / np.maximum(((a - b) ** 2).mean(axis=(1, 2, 3)), 1e-10))
                    print(f'adjust {name} GPU dB: worst', round(float(psnr.min()), 2), 'average', round(float(psnr.mean()), 2))
                    self.assertGreaterEqual(psnr.min(), 35)
                    self.assertGreater(np.abs(a[36] - a[0]).mean(), 3, 'the grade shows mid-span')


class CinemaBars(unittest.TestCase):
    """A span's cinema bars (adjust_layer.bar_height): 2.39 bars eased in over fade_in and out over fade_out."""
    def test_heights_ease_in_hold_and_ease_out(self):
        from app.services.adjust_layer import bar_height
        span = timeline(cinema_bars=True).layers[1].items[0]
        full = round((1 - (W / H) / 2.39) / 2 * H)
        self.assertEqual([bar_height(span, t, W, H) for t in (0.4, 0.5, 1.0, 1.5, 2.5)], [0, 0, full, full, 0])
        self.assertAlmostEqual(bar_height(span, 0.75, W, H), full * 0.5, delta=1)  # Halfway in: smoothstep(0.5) is 0.5.
        self.assertLess(bar_height(span, 0.6, W, H), round(full * 0.2))  # Eased: slow at first.
        self.assertEqual(bar_height(span, 1.0, 240, 426), 0)  # Upright frames get none, as the finish's bars.
        self.assertEqual(bar_height(timeline().layers[1].items[0], 1.0, W, H), 0)

    def test_bars_alone_grade_nothing_and_stay_on_the_gpu(self):
        facts = {1: MediaFacts(path=Path('a.png'), media_type='image', width=W, height=H)}
        work = timeline(cinema_bars=True)
        self.assertEqual(gpu_render.unsupported(work, facts.__getitem__), [])
        with tempfile.TemporaryDirectory() as folder:
            grade = next(item for item in gpu_render.plan(work, facts.__getitem__, Path(folder) / 'o.mp4', 4000, Path(folder))['items'] if item['kind'] == 'grade')
        self.assertEqual(set(grade['opacity']), {0})
        self.assertEqual(max(grade['cinema_bars']), round((1 - (W / H) / 2.39) / 2 * H))


@unittest.skipUnless(shutil.which('ffmpeg') and sys.platform == 'darwin' and shutil.which('swiftc'), 'needs ffmpeg and Metal')
class CinemaBarsOnTheGpu(unittest.TestCase):
    def test_bars_cover_the_picture_under_the_title_as_the_export_does(self):
        from app.services.cutout_service import helper
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            yy, xx = np.mgrid[:H, :W]
            Image.fromarray(np.stack([xx * 255 // W, yy * 255 // H, np.full_like(xx, 140)], 2).astype(np.uint8)).save(root / 'a.png')
            facts = {1: MediaFacts(path=root / 'a.png', media_type='image', width=W, height=H)}
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root
                tool = helper(gpu_render.SOURCE)
            read = lambda path: np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout, np.uint8).reshape(-1, H, W, 3).astype(float)
            for name, span in (('bars', {'cinema_bars': True}), ('bars-and-look', {'cinema_bars': True, 'look': 'film'})):
                with self.subTest(name):
                    work = timeline(**span)
                    work.layers[2].items[0].position = 'bottom'  # The title sits over the bottom bar: it must stay in front.
                    cpu, gpu = root / f'{name}-cpu.mp4', root / f'{name}-gpu.mp4'
                    with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
                        render_timeline(work, facts.__getitem__, lambda a: a, cpu, lambda _: None, hardware=False)
                    gpu_render.render(work, facts.__getitem__, gpu, tool=tool)
                    a, b = read(cpu), read(gpu)
                    from app.services.adjust_layer import bar_height
                    bars = [bar_height(work.layers[1].items[0], k / 24, W, H) for k in range(len(a))]
                    # The two rows about a bar's edge are left out: where a bar is an odd number of rows tall, the two
                    # encoders share colour between row pairs differently across the hard black edge (about 30 levels).
                    keep = np.ones((len(a), H), bool)
                    for k, bar in enumerate(bars):
                        if bar:
                            keep[k, [max(0, bar - 1), min(H - 1, bar), H - bar - 1, min(H - 1, H - bar)]] = False
                    error = (((a - b) ** 2).mean(axis=(2, 3)) * keep).sum(axis=1) / keep.sum(axis=1)
                    psnr = 10 * np.log10(255 ** 2 / np.maximum(error, 1e-10))
                    print(f'cinema {name} GPU dB: worst', round(float(psnr.min()), 2), 'average', round(float(psnr.mean()), 2))
                    self.assertGreaterEqual(psnr.min(), 35)
                    for k, bar in enumerate(bars):  # And the bars are as tall in both: their rows well inside are black.
                        if bar > 2:
                            self.assertLess(max(a[k, :bar - 1, : W // 4].mean(), b[k, :bar - 1, : W // 4].mean()), 6, k)
                            self.assertGreater(min(a[k, bar + 1, : W // 4].mean(), b[k, bar + 1, : W // 4].mean()), 20, k)
                    full = round((1 - (W / H) / 2.39) / 2 * H)
                    for frames in (a, b):
                        self.assertLess(frames[36, :full - 2, : W // 4].mean(), 4, 'the top bar is down mid-span')
                        self.assertGreater(frames[0, :full - 2, : W // 4].mean(), 30, 'no bar before the span')
                        self.assertGreater(frames[66, :full - 2, : W // 4].mean(), 30, 'none after it')
                        self.assertGreater(frames[36, H - full:].max(axis=2).max(), 200, 'the title stays over the bottom bar')



if __name__ == '__main__':
    unittest.main()
