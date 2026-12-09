"""Blend modes, blur boxes, colour match, edge tightening, light wrap and long captions drawn by the GPU engine, against
the ffmpeg export (KANAA_GPU_RENDER=0, hardware=False)."""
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

from app.services.timeline_schema import Timeline

W, H, FPS = 426, 240, 24
# The plain picture alone, engine (hardware encoder) against the ffmpeg export (libx264), scores about 35.6 dB on this
# textured picture and a plain layer over it 34 dB: the two encoders, not the drawing. Each feature must stay near that.
FLOOR = 33


def psnr(a, b):
    return 10 * np.log10(255 ** 2 / max(((a - b) ** 2).mean(), 1e-10))


def read(path):
    return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                        capture_output=True, check=True).stdout, np.uint8).reshape(-1, H, W, 3).astype(float)


def gpu_ready():
    return sys.platform == 'darwin' and shutil.which('swiftc') and shutil.which('ffmpeg')


def base_layer(length=1.0):
    return {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': length}]}


def caption(words=30, size=17):
    return {'id': 'long', 'start': 0, 'length': 1, 'words': [{'w': 'அ' * size + str(n), 's': n / words} for n in range(words)]}


class Accepted(unittest.TestCase):
    def test_unsupported_no_longer_lists_them(self):
        from app.services import gpu_render
        from app.services.media_probe import MediaFacts
        facts = lambda _: MediaFacts(path=Path('a.png'), media_type='image', width=W, height=H)
        for mode in ('multiply', 'overlay', 'darken', 'lighten'):
            timeline = Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': FPS}, 'layers': [
                base_layer(), {'id': 'top', 'kind': 'video', 'blend': mode, 'items': [{'id': 'over', 'media_id': 2, 'start': 0, 'in': 0, 'out': 1}]}]})
            self.assertEqual(gpu_render.unsupported(timeline, facts), [], mode)
        timeline = Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': FPS}, 'layers': [
            base_layer(), {'id': 'top', 'kind': 'video', 'items': [{'id': 'over', 'media_id': 2, 'start': 0, 'in': 0, 'out': 1,
                                                                    'composite': {'choke': .5, 'wrap': .8, 'match': .6, 'match_gain': [1.3, 1, .7]}}]},
            {'id': 'hide', 'kind': 'blur', 'items': [{'id': 'b', 'start': 0, 'length': 1}]},
            {'id': 'cc', 'kind': 'captions', 'items': [caption()]}]})
        self.assertGreater(len(timeline.layers[3].items[0].text), 500)
        self.assertEqual(gpu_render.unsupported(timeline, facts), [])


class OnTheGpu(unittest.TestCase):
    def setUp(self):
        if not gpu_ready():
            raise unittest.SkipTest('Metal requires the Mac')
        from app.core.config import settings
        from app.services.media_probe import MediaFacts
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        patcher = patch.object(settings, 'data_dir', self.root)
        patcher.start(); self.addCleanup(patcher.stop)
        yy, xx = np.mgrid[:H, :W]
        # A busy picture under everything, so a blur or blocks show: a gradient with stripes and checks.
        wave = 50 * np.sin(xx / 6.0) * np.cos(yy / 5.0)
        base = np.stack([40 + xx * 170 // W + wave, 40 + yy * 170 // H + wave, 120 - wave], 2)
        Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).save(self.root / 'a.png')
        # A colourful layer, and a soft disc on clear for the cut-out tricks.
        top = np.stack([(np.sin(xx / 9.0) * 120 + 128), (np.cos(yy / 7.0) * 120 + 128), (xx + yy) * 255 // (W + H)], 2)
        Image.fromarray(np.clip(top, 0, 255).astype(np.uint8)).save(self.root / 'b.png')
        disc = np.zeros((H, W, 4), np.uint8); disc[..., :3] = (230, 190, 60)
        distance = np.hypot(xx - W / 2, yy - H / 2)
        disc[..., 3] = np.clip((90 - distance) * 255 / 6, 0, 255).astype(np.uint8)
        Image.fromarray(disc, 'RGBA').save(self.root / 'c.png')
        self.facts = {n: MediaFacts(path=self.root / name, media_type='image', width=W, height=H) for n, name in ((1, 'a.png'), (2, 'b.png'), (3, 'c.png'))}

    def compare(self, layers, name, least):
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.timeline_service import render_timeline
        timeline = Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': FPS}, 'layers': layers})
        self.assertEqual(gpu_render.unsupported(timeline, self.facts.__getitem__), [])
        target = self.root / f'{name}-gpu.mp4'
        gpu_render.render(timeline, self.facts.__getitem__, target, tool=helper(gpu_render.SOURCE))
        with patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            cpu = self.root / f'{name}-cpu.mp4'
            render_timeline(timeline, self.facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
        drawn, export = read(target), read(cpu)
        count = min(len(drawn), len(export))
        worst = min(psnr(drawn[k], export[k]) for k in range(count))
        print(f'{name}: engine vs ffmpeg export, worst frame {worst:.1f} dB')
        if os.environ.get('KANAA_KEEP_FRAMES'):
            middle = count // 2
            Image.fromarray(np.concatenate([drawn[middle], export[middle]], 1).astype(np.uint8)).save(Path(os.environ['KANAA_KEEP_FRAMES']) / f'{name}.png')
        self.assertGreater(worst, least, name)

    def test_blend_modes(self):
        for mode in ('multiply', 'overlay', 'darken', 'lighten'):
            with self.subTest(mode=mode):
                self.compare([base_layer(), {'id': 'top', 'kind': 'video', 'blend': mode, 'items': [
                    {'id': 'over', 'media_id': 2, 'start': 0, 'in': 0, 'out': 1, 'transform': {'scale': .7, 'opacity': .8}}]}], f'blend-{mode}', FLOOR)

    def test_blur_boxes(self):
        moving = {'x': .4, 'y': .5, 'keyframes': {'x': [{'t': 0, 'v': .3}, {'t': 1, 'v': .7}]}}
        for style, shape in (('blur', 'oval'), ('pixelate', 'box'), ('pixelate', 'oval')):
            with self.subTest(style=style, shape=shape):
                self.compare([base_layer(), {'id': 'hide', 'kind': 'blur', 'items': [
                    {'id': 'b', 'start': 0, 'length': 1, 'style': style, 'shape': shape, 'amount': .6, 'width': .35, 'height': .45, 'transform': moving}]}],
                    f'blurbox-{style}-{shape}', FLOOR)

    def test_colour_match_edge_tightening_and_light_wrap(self):
        for name, composite in (('match', {'match': .7, 'match_gain': [1.4, 1.0, .6]}), ('choke', {'choke': .6}), ('wrap', {'wrap': 1.0}),
                                ('all', {'choke': .4, 'wrap': .7, 'match': .5, 'match_gain': [.8, 1.1, 1.3]})):
            with self.subTest(name=name):
                self.compare([base_layer(), {'id': 'top', 'kind': 'video', 'items': [
                    {'id': 'disc', 'media_id': 3, 'start': 0, 'in': 0, 'out': 1, 'composite': composite}]}], f'composite-{name}', FLOOR)

    def test_captions_longer_than_a_title(self):
        # Past a typed lyric line's 500 characters (caption_edit lets a caption's own checked words through): the caption
        # shows with its highlighted word lit, and matches the ffmpeg export.
        from app.services import gpu_render
        from app.services.cutout_service import helper
        layers = [base_layer(), {'id': 'cc', 'kind': 'captions', 'highlight': '#ffd400', 'items': [caption(words=30, size=17)]}]
        timeline = Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': FPS}, 'layers': layers})
        self.assertGreater(len(timeline.layers[1].items[0].text), 500)
        self.assertEqual(gpu_render.unsupported(timeline, self.facts.__getitem__), [])
        target = self.root / 'long-gpu.mp4'
        gpu_render.render(timeline, self.facts.__getitem__, target, tool=helper(gpu_render.SOURCE))
        plain = self.root / 'plain-gpu.mp4'
        gpu_render.render(Timeline.model_validate({'format': {'width': W, 'height': H, 'fps': FPS}, 'layers': [base_layer()]}), self.facts.__getitem__, plain, tool=helper(gpu_render.SOURCE))
        drawn, under = read(target), read(plain)
        self.assertEqual(len(drawn), FPS)
        changed = np.abs(drawn - under).max(axis=2) > 60
        self.assertGreater(changed.mean(), .02)  # letters drawn over the picture
        yellow = (drawn[..., 0] > 200) & (drawn[..., 1] > 170) & (drawn[..., 2] < 90)
        self.assertGreater(yellow[FPS // 2].sum(), 20)  # a word lit in the highlight colour
        if os.environ.get('KANAA_KEEP_FRAMES'):
            Image.fromarray(drawn[FPS // 2].astype(np.uint8)).save(Path(os.environ['KANAA_KEEP_FRAMES']) / 'long-caption.png')
        # 500+ characters at 426×240 cover the frame in hard white and black letter edges, where the two encoders differ
        # most (about 29 dB here; the frames match by eye, the same letters in the same places).
        self.compare(layers, 'long-caption', 27)


if __name__ == '__main__':
    unittest.main()
