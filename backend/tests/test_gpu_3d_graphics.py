"""Graphics in 3D and laid-out titles with a knockout, a fill or 3D, drawn by the GPU engine itself: the graphic's
sprites, strokes or the design's masks and shapes laid there (laidSprites, strokePicture, designPicture with designFinished), measured there
(measureAndExit) and posed by drawTitle, against the ffmpeg export of the same timeline and the engine's old way (the
CPU picture as a PNG)."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services import ass_masks, gpu_title, title3d
from app.services.timeline_schema import Format, Text, Timeline

FMT = Format(width=640, height=360, fps=24)
SPAN = 1.5
TILT = {'tilt_x': 14, 'tilt_y': -18}
WORDS = {'text': 'Meena Kumar', 'subtitle': 'மதுரை 2026', 'style': 'shadow', 'color': '#ffffff', 'size': 48, 'position': 'center'}
ITEMS = [
    ('bar-chart-3d', {'text': 'Bars', 'color': '#ffffff', 'size': 44, 'depth': {'amount': .3}, 'transform': TILT,
                      'graphic': {'kind': 'bar-chart', 'style': 'documentary', 'from': [.5, .5], 'to': [.5, .5], 'width': .8, 'height': .7, 'line_width': .006,
                                  'data': [{'label': 'Loss', 'value': -100000}, {'label': 'Gain', 'value': 150000}], 'show_values': True}}),
    ('count-up-tilt', {'text': 'n', 'color': '#7cc8f0', 'transform': TILT, 'enter': {'preset': 'rise-behind', 'duration': .8},
                       'graphic': {'kind': 'count-up', 'style': 'dark-band', 'from': [.5, .5], 'to': [.5, .4], 'width': .4, 'height': .25,
                                   'count_from': 0, 'count_to': 1250000, 'prefix': '₹', 'suffix': '+', 'label': 'credits saved', 'indian_grouping': True}}),
    ('lower-third-gold', {'text': 'கனா Kanaa', 'color': '#ffffff', 'size': 44, 'depth': {'amount': .25, 'material': 'gold'},
                          'graphic': {'kind': 'lower-third', 'style': 'dark-band', 'from': [.07, .78], 'to': [.07, .78], 'width': .42, 'height': .14,
                                      'role': 'இயக்குநர் · Director'}}),
    ('backlight-glint', {'text': 'Light', 'color': '#ffffff', 'glint': True,
                         'graphic': {'kind': 'backlight', 'style': 'clean', 'from': [.5, .5], 'to': [.5, .5], 'width': .4, 'height': .4, 'dim': .45}}),
    ('paper-3d', {**WORDS, 'color': '#1f2937', 'design': 'paper', 'depth': {'amount': .35}, 'transform': TILT}),
    ('clouds-push', {**WORDS, 'color': '#1f2937', 'design': 'clouds', 'enter': {'preset': 'push-through', 'duration': .8}}),
    ('formal-gold-fill', {**WORDS, 'design': 'formal', 'position': 'bottom', 'fill': {'kind': 'gold'}}),
    ('torn-gradient', {**WORDS, 'design': 'torn', 'fill': {'kind': 'gradient', 'colours': ['#ff5f6d', '#ffc371']}}),
    ('paper-fill-3d', {**WORDS, 'design': 'paper', 'fill': {'kind': 'gold'}, 'transform': TILT}),
    ('gradient-knockout', {**WORDS, 'design': 'gradient', 'size': 72, 'knockout': '#101820'}),
    ('organic-soft-knockout', {**WORDS, 'design': 'organic', 'size': 72, 'knockout': '#f5efe0', 'knockout_wash': .6}),
    # Strokes and icons in 3D: their shapes drawn by the engine (strokePicture), then posed.
    ('box-3d', {'text': 'Box', 'color': '#ffcc00', 'depth': {'amount': .3}, 'transform': TILT,
                'graphic': {'kind': 'box', 'style': 'documentary', 'from': [.3, .3], 'to': [.7, .7], 'width': .4, 'height': .4}}),
    ('arrow-neon-tilt', {'text': 'Arrow', 'color': '#40e0ff', 'transform': TILT,
                         'graphic': {'kind': 'arrow-curved', 'style': 'neon', 'from': [.2, .7], 'to': [.7, .35], 'width': .3, 'height': .25}}),
    ('icon-gear-3d', {'text': 'Gear', 'color': '#ffffff', 'depth': {'amount': .25, 'material': 'gold'},
                      'graphic': {'kind': 'icon', 'style': 'dark-band', 'icon': 'gear', 'icon_badge': True, 'from': [.5, .5], 'to': [.5, .5], 'width': .3, 'height': .3}}),
    ('callout-3d', {'text': 'Look here', 'color': '#ffcc00', 'transform': TILT,
                    'graphic': {'kind': 'callout', 'style': 'documentary', 'from': [.2, .7], 'to': [.6, .4], 'width': .3, 'height': .25}}),
]


def titles() -> list[dict]:
    return [{'id': name, 'start': n * SPAN, 'length': SPAN, **data} for n, (name, data) in enumerate(ITEMS)]


def base_picture(root: Path) -> Path:
    yy, xx = np.mgrid[:FMT.height, :FMT.width]
    path = root / 'base.png'
    Image.fromarray(np.stack([xx * 255 // FMT.width, yy * 255 // FMT.height, np.full_like(xx, 140)], 2).astype(np.uint8)).save(path)
    return path


def read(path: Path) -> np.ndarray:
    return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                        capture_output=True, check=True).stdout, np.uint8).reshape(-1, FMT.height, FMT.width, 3).astype(float)


def psnr(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return 10 * np.log10(255 ** 2 / np.maximum(((a - b) ** 2).mean(axis=(1, 2, 3)), 1e-10))


def on_mac() -> bool:
    return sys.platform == 'darwin' and bool(shutil.which('swiftc')) and ass_masks.available()


class Supported(unittest.TestCase):
    def test_graphics_and_designs_in_3d_are_the_engines(self):
        for item in titles():
            text = Text.model_validate(item)
            self.assertTrue(gpu_title.supported(text), item['id'])
        self.assertTrue(title3d.is_3d(Text.model_validate(titles()[0])))


class OnTheGpu(unittest.TestCase):
    def test_drawn_by_the_engine_as_the_export_draws_them(self):
        if not on_mac():
            raise unittest.SkipTest('Metal and libass require the Mac')
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        from app.services.timeline_service import render_timeline
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            root = Path(root)
            facts = {1: MediaFacts(path=base_picture(root), media_type='image', width=FMT.width, height=FMT.height)}
            timeline = Timeline.model_validate({'format': FMT.model_dump(), 'layers': [
                {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': SPAN * len(ITEMS)}]},
                {'id': 'titles', 'kind': 'text', 'items': titles()}]})
            self.assertEqual(gpu_render.unsupported(timeline, facts.__getitem__), [])
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root; tool = helper(gpu_render.SOURCE)
            with patch('app.services.cutout_service.helper', lambda *_: tool):
                plan_folder = root / 'plan'; plan_folder.mkdir()
                made = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=plan_folder)
                shown = made['items'][1:]
                self.assertEqual(len(shown), len(ITEMS))
                self.assertTrue(all(item['path'] == '' and not item.get('paths') for item in shown), 'no CPU pictures')
                self.assertFalse(list(plan_folder.rglob('*-frame-*')))  # No title3d_render pictures.
                gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
                with patch('app.services.gpu_render._surface_source', lambda *_: None), patch('app.services.title_design.gpu_plan', lambda *a, **k: None):
                    old = root / 'old.mp4'; gpu_render.render(timeline, facts.__getitem__, old, tool=tool)
            cpu = root / 'cpu.mp4'
            render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
            new, before, export = read(gpu), read(old), read(cpu)
            self.assertEqual(len(new), len(export))
            frames = round(SPAN * FMT.fps)
            print('\nitem                   new/ffmpeg mean (min)   old/ffmpeg mean (min)')
            for n, (name, _) in enumerate(ITEMS):
                span = slice(n * frames + 1, (n + 1) * frames - 1)
                ours, theirs = psnr(new[span], export[span]), psnr(before[span], export[span])
                print(f'{name:22s} {ours.mean():6.1f} ({ours.min():5.1f})          {theirs.mean():6.1f} ({theirs.min():5.1f})')
                if os.environ.get('KANAA_SHEETS'):
                    middle = n * frames + frames * 2 // 3
                    Image.fromarray(np.concatenate([new[middle], export[middle]], 1).astype(np.uint8)).save(Path(os.environ['KANAA_SHEETS']) / f'{name}.png')
                self.assertGreater(ours.mean(), 35, name)
                self.assertGreater(ours.mean(), theirs.mean() - 2, name)


class PlanTime(unittest.TestCase):
    def test_a_3d_chart_plans_quicker_than_its_frames(self):
        """A 1080p bar chart in 3D: the engine's plan (sprites, measured on the GPU) against title3d_render's CPU frames."""
        if not on_mac():
            raise unittest.SkipTest('Metal and libass require the Mac')
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.title3d_render import render_title_sequence
        from app.services.timeline_service import render_text_image
        fmt = Format(width=1920, height=1080, fps=30)
        item = Text.model_validate({**titles()[0], 'start': 0, 'length': 4})
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = folder; tool = helper(gpu_render.SOURCE)
            with patch('app.services.cutout_service.helper', lambda *_: tool):
                began = time.perf_counter(); gpu_render._title(item, fmt, folder, 'new'); new = time.perf_counter() - began
            began = time.perf_counter()
            render_text_image(item, fmt, folder / 'old.png')
            render_title_sequence(item, folder / 'old.png', (fmt.width, fmt.height), fmt.fps, round(item.length * fmt.fps), folder, 'old-frame')
            old = time.perf_counter() - began
        print(f'\n1080p 3D bar chart plan: GPU {new:.2f} s, old CPU frames {old:.2f} s')
        self.assertLess(new, old)


if __name__ == '__main__':
    unittest.main()
