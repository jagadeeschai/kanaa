"""Laid-out titles (title_design) on the GPU engine: the words as libass's masks and the backing (bars, clouds, paper,
torn band, vines) drawn by the engine itself (designPicture), against the engine's old way (the CPU picture as a PNG)
and the ffmpeg export of the same timeline."""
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
from app.services.timeline_schema import Format, Text, Timeline

FMT = Format(width=640, height=360, fps=24)
DESIGNS = ['gradient', 'formal', 'overlap', 'corners', 'clouds', 'paper', 'torn', 'organic']
LOOKS = {
    'gradient': {'position': 'bottom', 'enter': {'preset': 'slide-right', 'duration': 0.4}},
    'formal': {'position': 'bottom', 'color': '#3b2f1e'},
    'overlap': {'text': 'Pongal', 'subtitle': 'பொங்கல்', 'size': 84, 'subtitle_size': 54, 'color': '#ef4444', 'subtitle_color': '#ffffff'},
    'corners': {'subtitle': '12 March', 'subtitle_color': '#ffd400'},
    'clouds': {'color': '#1f2937', 'enter': {'preset': 'pop', 'duration': 0.4}},
    'paper': {'color': '#1f2937', 'position': 'top', 'exit': {'preset': 'fade', 'duration': 0.3}},
    'torn': {'position': 'bottom'},
    'organic': {'color': '#f4d35e'},
}
SPAN = 1.0  # Seconds each title shows.


def title(number: int, design: str) -> Text:
    return Text.model_validate({'id': f'd{number}', 'start': number * SPAN, 'length': SPAN, 'text': 'Meena Kumar', 'subtitle': 'மதுரை 2026',
                                'style': 'shadow', 'color': '#ffffff', 'size': 48, 'position': 'center', 'design': design, **LOOKS[design]})


class DesignPlan(unittest.TestCase):
    def test_the_gpu_layout_is_the_cpu_layout(self):
        """The masks are measured and moved as the CPU picture is: laid on the CPU (ass_masks.compose) they give the
        picture's words to the pixel, and the backing's shapes are the same."""
        if not (shutil.which('ffmpeg') and ass_masks.available()):
            raise unittest.SkipTest('needs ffmpeg and libass')
        from app.services import title_design as design
        for name in DESIGNS:
            item = title(0, name)
            drawn, shapes = design.layout(item, FMT, lambda part, plain: design._Drawn(design.letters(part, FMT, plain)))
            masks, groups = design.layout(item, FMT, lambda part, plain: design._Masks(design.letter_masks(part, FMT, plain), (FMT.width, FMT.height)))
            self.assertEqual(repr(shapes), repr(groups), name)
            self.assertEqual(len(drawn), len(masks), name)
            for picture, found in zip(drawn, masks):
                laid = ass_masks.compose(found.plan(), (FMT.width, FMT.height))
                self.assertTrue(np.array_equal(np.clip(picture.picture * 255 + 0.5, 0, 255).astype(np.uint8), laid), name)


class DesignsOnTheGpu(unittest.TestCase):
    def test_every_design_is_drawn_by_the_engine_as_the_export_draws_it(self):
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
            items = [title(n, name).model_dump(by_alias=True) for n, name in enumerate(DESIGNS)]
            timeline = Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': FMT.fps}, 'layers': [
                {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': SPAN * len(DESIGNS)}]},
                {'id': 'titles', 'kind': 'text', 'items': items}]})
            self.assertFalse(gpu_render.unsupported(timeline, facts.__getitem__))
            plan = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=root)
            titles = [item for item in plan['items'] if item.get('kind') == 'image' and item.get('path') == '']
            self.assertEqual(len(titles), len(DESIGNS))
            self.assertTrue(all(item.get('design') for item in titles), 'every design drawn by the engine, no picture')
            cpu = root / 'cpu.mp4'; render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root; tool = helper(gpu_render.SOURCE)
            gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
            with patch('app.services.title_design.gpu_plan', lambda *args, **kwargs: None):
                pictures = root / 'pictures.mp4'; gpu_render.render(timeline, facts.__getitem__, pictures, tool=tool)

            def read(path):
                return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                                    capture_output=True, check=True).stdout, np.uint8).reshape(-1, height, width, 3).astype(float)

            def psnr(a, b):
                mse = ((a - b) ** 2).mean(axis=(1, 2, 3))
                return 10 * np.log10(255 ** 2 / np.maximum(mse, 1e-10))
            drawn, old, export = read(gpu), read(pictures), read(cpu)
            frames = round(SPAN * FMT.fps)
            for number, name in enumerate(DESIGNS):
                # The middle of each title's time, clear of the frames where one title gives way to the next.
                shown = slice(number * frames + 2, (number + 1) * frames - 2)
                against_old, against_export = psnr(drawn[shown], old[shown]).min(), psnr(drawn[shown], export[shown]).min()
                old_export = psnr(old[shown], export[shown]).min()
                print(f'{name}: engine vs old picture {against_old:.1f} dB, vs ffmpeg export {against_export:.1f} dB (old picture vs export {old_export:.1f} dB)')
                self.assertGreater(against_old, 45, name)
                self.assertGreater(against_export, old_export - 1.5, name)


if __name__ == '__main__':
    unittest.main()
