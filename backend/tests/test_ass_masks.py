"""Titles through libass inside Kanaa (ass_masks): the same picture ffmpeg's ass filter gave, and on the GPU engine the
letter masks coloured and laid by assPicture, against the ffmpeg export of the same title."""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services import ass_masks
from app.services.font_service import fonts_dir
from app.services.timeline_schema import Format, Text, Timeline
from app.services.timeline_service import title_masks

FMT = Format(width=640, height=360, fps=24)
TITLES = [
    {'text': 'Snowflake Building Blocks', 'style': 'plain', 'size': 64, 'color': '#ffffff'},
    {'text': 'தமிழ் தலைப்பு வணக்கம்', 'style': 'shadow', 'size': 60, 'color': '#f4d35e'},
    {'text': 'Band title · பட்டை', 'style': 'band', 'size': 52, 'color': '#ffffff'},
    {'text': 'Outline ▼ symbols ▲', 'style': 'outline', 'size': 56, 'color': '#7cc8f0'},
]


def title(number, **extra):
    data = {'id': f't{number}', 'start': 0, 'length': 1.5, 'position': 'center', **TITLES[number], **extra}
    return Text.model_validate(data)


def ffmpeg_picture(item, fmt) -> np.ndarray:
    """The old way: the title's script through ffmpeg's ass filter on a clear frame."""
    from app.api.schemas import VideoEditRequest
    from app.services.timeline_service import write_lyrics, write_title
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        if item.designed:
            write_title(folder / 'l.ass', item, fmt)
        else:
            edit = VideoEditRequest(canvas='original', lyric_style='shadow' if item.style == 'plain' else item.style, lyric_size=max(20, item.size),
                                    lyric_position=item.position, lyric_color=item.color, lyrics=[{'start': 0, 'end': 1, 'text': item.text}])
            write_lyrics(folder / 'l.ass', edit, Path('/dev/null'), size=(fmt.width, fmt.height), marks=None, mark_color=None)
        (folder / 'fonts').symlink_to(fonts_dir())
        subprocess.run([shutil.which('ffmpeg'), '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=black@0:s={fmt.width}x{fmt.height}:r=30:d=0.5,format=rgba',
                        '-vf', 'ass=filename=l.ass:shaping=complex:fontsdir=fonts:alpha=1', '-frames:v', '1', '-update', '1', 'out.png'], cwd=folder, check=True)
        return np.asarray(Image.open(folder / 'out.png').convert('RGBA'))


@unittest.skipUnless(ass_masks.available() and shutil.which('ffmpeg'), 'libass and ffmpeg are needed')
class AssMasks(unittest.TestCase):
    def test_titles_asked_for_together_set_libass_up_once(self):
        """Two setups at once freed the first one's message callback while the library still held it: Kanaa crashed."""
        made, together = [], threading.Barrier(6)
        real = ass_masks._MESSAGES

        def slowly(call):
            made.append(real(call))
            time.sleep(0.05)
            return made[-1]

        def ask():
            together.wait()
            ass_masks._lib()
        with patch.object(ass_masks, '_state', {}), patch.object(ass_masks, '_MESSAGES', slowly):
            threads = [threading.Thread(target=ask) for _ in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(len(made), 1)
            self.assertIs(ass_masks._state['quiet'], made[0])

    def test_same_picture_as_ffmpeg(self):
        for number in range(len(TITLES)):
            item = title(number)
            found = title_masks(item, FMT)
            self.assertTrue(found, item.text)
            ours = ass_masks.compose(found, (FMT.width, FMT.height))
            self.assertEqual(np.abs(ours.astype(int) - ffmpeg_picture(item, FMT)).max(), 0, item.text)

    def test_each_title_starts_fresh(self):
        # A fallback font found for one title's symbols must not change how a later title is laid out.
        first = ass_masks.compose(title_masks(title(3), FMT), (FMT.width, FMT.height))
        title_masks(title(1), FMT)
        again = ass_masks.compose(title_masks(title(3), FMT), (FMT.width, FMT.height))
        self.assertTrue((first == again).all())

    def test_designed_titles_have_no_masks(self):
        self.assertIsNone(title_masks(title(0).model_copy(update={'design': {'kind': 'any'}}), FMT))


class AssOnTheGpu(unittest.TestCase):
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
            items = [title(n, start=n * 1.5).model_dump(by_alias=True) for n in range(len(TITLES))]
            timeline = Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': 24}, 'layers': [
                {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': 1.5 * len(TITLES)}]},
                {'id': 'titles', 'kind': 'text', 'items': items}]})
            self.assertFalse(gpu_render.unsupported(timeline, facts.__getitem__))
            plan = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=root)
            self.assertTrue(all(item.get('ass') for item in plan['items'] if item.get('kind') == 'image' and item.get('path') == ''))
            cpu = root / 'cpu.mp4'; render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root; tool = helper(gpu_render.SOURCE)
            gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
            with patch('app.services.timeline_service.title_masks', lambda *args, **kwargs: None):
                pictures = root / 'pictures.mp4'; gpu_render.render(timeline, facts.__getitem__, pictures, tool=tool)

            def read(path):
                return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                                    capture_output=True, check=True).stdout, np.uint8).reshape(-1, height, width, 3).astype(float)

            def psnr(a, b):
                mse = ((a - b) ** 2).mean(axis=(1, 2, 3))
                return float((10 * np.log10(255 ** 2 / np.maximum(mse, 1e-10))).min())
            # Against the engine's old way (the libass picture as a PNG) the masks give the same frames; against the ffmpeg
            # export the engine stays where it was (about 36 dB on these small frames, from how titles fade and scale).
            self.assertGreater(psnr(read(gpu), read(pictures)), 60)
            self.assertGreater(psnr(read(gpu), read(cpu)), 35)

    def test_karaoke_lines_are_masks_per_word(self):
        if not (sys.platform == 'darwin' and shutil.which('swiftc') and ass_masks.available()):
            raise unittest.SkipTest('Metal and libass require the Mac')
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        from app.services.timeline_service import karaoke_states, render_timeline
        width, height = FMT.width, FMT.height
        sung = [{'id': 'k0', 'start': 0, 'length': 3, 'text': 'நிலவே நீ வா', 'style': 'shadow', 'position': 'center', 'size': 60, 'color': '#ffffff',
                 'karaoke': {'color': '#7cc8f0', 'words': [0.2, 1, 2], 'glow': True, 'levels': [0, 0, 1, 1, 2, 2, 2, 1, 0, 0] * 3}},
                {'id': 'k1', 'start': 3, 'length': 2.5, 'text': 'Every word lights up', 'style': 'outline', 'position': 'bottom', 'size': 52, 'color': '#ffffff',
                 'enter': {'preset': 'fade', 'duration': 0.4}, 'karaoke': {'color': '#9be37a', 'words': [0.1, 0.6, 1.1, 1.6]}}]
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            root = Path(root); base = root / 'base.png'
            yy, xx = np.mgrid[:height, :width]
            Image.fromarray(np.stack([xx * 255 // width, yy * 255 // height, np.full_like(xx, 140)], 2).astype(np.uint8)).save(base)
            facts = {1: MediaFacts(path=base, media_type='image', width=width, height=height)}
            timeline = Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': 24}, 'layers': [
                {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': 5.5}]},
                {'id': 'titles', 'kind': 'text', 'items': sung}]})
            plan = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=root)
            lines = [item for item in plan['items'] if item.get('ass_states')]
            self.assertEqual([len(item['ass_states']) for item in lines], [len(karaoke_states(Text.model_validate(line))) for line in sung])
            cpu = root / 'cpu.mp4'; render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
            with patch('app.services.cutout_service.settings') as settings:
                settings.data_dir = root; tool = helper(gpu_render.SOURCE)
            gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
            with patch('app.services.timeline_service.title_masks', lambda *args, **kwargs: None):
                pictures = root / 'pictures.mp4'; gpu_render.render(timeline, facts.__getitem__, pictures, tool=tool)

            def read(path):
                return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                                    capture_output=True, check=True).stdout, np.uint8).reshape(-1, height, width, 3).astype(float)

            def psnr(a, b):
                mse = ((a - b) ** 2).mean(axis=(1, 2, 3))
                return 10 * np.log10(255 ** 2 / np.maximum(mse, 1e-10))
            masks, old, export = read(gpu), read(pictures), read(cpu)
            print('karaoke: masks vs pictures', psnr(masks, old).min(), 'vs ffmpeg export', np.sort(psnr(masks, export))[:3])
            self.assertGreater(psnr(masks, old).min(), 48)
            # The export lights a line's first word a frame late (test_gpu_render): that frame aside, as close as titles.
            self.assertGreater(np.sort(psnr(masks, export))[2], 35)

    def test_knockout_and_filled_titles(self):
        if not (sys.platform == 'darwin' and shutil.which('swiftc') and ass_masks.available()):
            raise unittest.SkipTest('Metal and libass require the Mac')
        from app.services import gpu_render
        from app.services.cutout_service import helper
        from app.services.media_probe import MediaFacts
        from app.services.timeline_service import render_timeline
        width, height = FMT.width, FMT.height
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {'KANAA_GPU_RENDER': '0'}):
            root = Path(root); base, inside = root / 'base.png', root / 'inside.jpg'
            yy, xx = np.mgrid[:height, :width]
            Image.fromarray(np.stack([xx * 255 // width, yy * 255 // height, np.full_like(xx, 140)], 2).astype(np.uint8)).save(base)
            # A photo-like picture (soft shapes); Core Image's Lanczos and Pillow's differ most on pixel-sharp patterns.
            Image.fromarray(np.stack([128 + 100 * np.sin(xx / 23), 128 + 100 * np.cos(yy / 17), 128 + 90 * np.sin((xx + yy) / 31)], 2).astype(np.uint8)[:300, :500]).save(inside, quality=95)
            facts = {1: MediaFacts(path=base, media_type='image', width=width, height=height)}
            looks = [{'knockout': '#1b2a4a'}, {'knockout': '#f2f2f2', 'knockout_wash': 0.35}, {'fill': {'kind': 'gold'}},
                     {'fill': {'kind': 'gradient', 'colours': ['#4fc3f7', '#b388ff']}}, {'fill': {'kind': 'picture', 'media_id': 9}}]
            items = [{**title(n % 3).model_dump(by_alias=True, exclude_none=True), 'id': f'f{n}', 'start': n * 1.5, 'size': 80, **look} for n, look in enumerate(looks)]
            timeline = Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': 24}, 'layers': [
                {'id': 'main', 'kind': 'video', 'items': [{'id': 'base', 'media_id': 1, 'start': 0, 'in': 0, 'out': 1.5 * len(looks)}]},
                {'id': 'titles', 'kind': 'text', 'items': items}]})
            row = {'media_type': 'image', 'absolute_path': str(inside)}
            with patch('app.services.media_service.get_media', lambda media_id: row):
                plan = gpu_render.plan(timeline, facts.__getitem__, root / 'p.mp4', 4_000_000, folder=root)
                finished = [item['ass'] for item in plan['items'] if item.get('ass')]
                self.assertEqual([('knockout' in a, 'fill' in a) for a in finished], [(True, False)] * 2 + [(False, True)] * 3)
                cpu = root / 'cpu.mp4'; render_timeline(timeline, facts.__getitem__, lambda _: None, cpu, lambda _: None, hardware=False)
                with patch('app.services.cutout_service.settings') as settings:
                    settings.data_dir = root; tool = helper(gpu_render.SOURCE)
                gpu = root / 'gpu.mp4'; gpu_render.render(timeline, facts.__getitem__, gpu, tool=tool)
                with patch('app.services.timeline_service.title_masks', lambda *args, **kwargs: None):
                    pictures = root / 'pictures.mp4'; gpu_render.render(timeline, facts.__getitem__, pictures, tool=tool)

            def read(path):
                return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                                                    capture_output=True, check=True).stdout, np.uint8).reshape(-1, height, width, 3).astype(float)

            def psnr(a, b):
                mse = ((a - b) ** 2).mean(axis=(1, 2, 3))
                return 10 * np.log10(255 ** 2 / np.maximum(mse, 1e-10))
            masks, old, export = read(gpu), read(pictures), read(cpu)
            per = [round(float(psnr(masks[k * 36:(k + 1) * 36], old[k * 36:(k + 1) * 36]).min()), 1) for k in range(len(looks))]
            print('knockout and fill: masks vs pictures', per, 'vs ffmpeg export', round(float(psnr(masks, export).min()), 1))
            self.assertGreater(min(per), 40)
            self.assertGreater(psnr(masks, export).min(), 30)

if __name__ == '__main__':
    unittest.main()
