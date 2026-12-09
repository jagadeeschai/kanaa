"""Reversed, steadied, background-blurred and focus-pulled clips (their prepared copies), a frozen cut-out and a shape mask
drawn by the GPU engine, compared frame by frame with the ffmpeg export."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.services import gpu_render
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline

FPS = 30


def timeline():
    clips = [
        {'id': 'back', 'media_id': 1, 'start': 0, 'in': 1, 'out': 3, 'reverse': True},
        {'id': 'steady', 'media_id': 1, 'start': 2, 'in': 2, 'out': 4, 'stabilise': True},
        {'id': 'soft', 'media_id': 1, 'start': 4, 'in': 1, 'out': 3, 'cutout': 'blur'},
        {'id': 'pull', 'media_id': 1, 'start': 6, 'in': 3, 'out': 5, 'cutout': 'blur', 'focus_pull': {'at': 4, 'length': 0.5}},
        {'id': 'held', 'media_id': 1, 'start': 8, 'in': 2, 'out': 4, 'freeze': 2.5, 'cutout': 'remove'},
        {'id': 'shaped', 'media_id': 1, 'start': 10, 'in': 0, 'out': 2,
         'shape_mask': {'points': [[0.1, 0.9], [0.5, 0.08], [0.93, 0.85], [0.55, 0.6]], 'feather': 0.01},
         'transform': {'scale': 0.9, 'x': 0.52}},
        {'id': 'backshaped', 'media_id': 1, 'start': 12, 'in': 4, 'out': 6, 'reverse': True, 'stabilise': True,
         'shape_mask': {'points': [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]], 'feather': 0}},
    ]
    return Timeline.model_validate({'format': {'width': 960, 'height': 540, 'fps': FPS}, 'layers': [
        {'id': 'ground', 'kind': 'video', 'items': [{'id': 'bg', 'media_id': 2, 'start': 0, 'in': 0, 'out': 14}]},
        {'id': 'main', 'kind': 'video', 'items': clips}]})


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('swiftc'), 'needs ffmpeg and Swift')
class PreparedOnTheGpu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        make = lambda name, source, *more: subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', source, *more, '-c:v', 'libx264',
                                                            '-pix_fmt', 'yuv420p', '-g', '30', str(cls.root / name)], check=True)
        make('v.mp4', 'testsrc=s=1280x720:r=30:d=10')
        subprocess.run(['ffmpeg', '-v', 'error', '-i', str(cls.root / 'v.mp4'), '-vf', 'reverse', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        '-g', '30', str(cls.root / 'back.mp4')], check=True)
        make('steady.mp4', 'testsrc2=s=1280x720:r=30:d=10')
        make('back-steady.mp4', 'smptehdbars=s=1280x720:r=30:d=10', '-vf', 'hue=h=t*40')
        make('portrait.mp4', 'mandelbrot=s=1280x720:r=30', '-t', '10')
        make('pull.mp4', 'testsrc2=s=1280x720:r=30:d=10', '-vf', 'negate')
        make('mask.mp4', 'color=black:s=1280x720:r=30:d=10[a];color=white:s=500x500:r=30[b];[a][b]overlay=x=300+t*40:y=100:shortest=1')
        ground = cls.root / 'ground.png'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x3060a0:s=960x540', '-frames:v', '1', str(ground)], check=True)
        video = lambda name: MediaFacts(path=cls.root / name, media_type='video', width=1280, height=720, duration=10, fps=30)
        cls.facts = {1: video('v.mp4'), 2: MediaFacts(path=ground, media_type='image', width=960, height=540)}
        cls.asked = []

        def prepared(media_id, steady, backwards, portrait):
            cls.asked.append((steady, backwards, portrait is not None))
            if portrait is not None:
                return video('pull.mp4' if portrait[2] else 'portrait.mp4')
            return video({(True, True): 'back-steady.mp4', (True, False): 'steady.mp4', (False, True): 'back.mp4'}[(steady, backwards)])
        cls.prepared = staticmethod(prepared)
        cls.masks = staticmethod(lambda facts, pick: cls.root / 'mask.mp4')
        from app.services.cutout_service import helper
        with mock.patch('app.services.cutout_service.settings') as settings:
            settings.data_dir = cls.root
            cls.tool = helper(gpu_render.SOURCE)

    @classmethod
    def tearDownClass(cls):
        if not os.environ.get('GPU_KEEP'):
            shutil.rmtree(cls.root, ignore_errors=True)
        else:
            print('kept', cls.root)

    def test_the_engine_draws_them_as_the_export_does(self):
        work = timeline()
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        ffmpeg_out, gpu_out = self.root / 'ffmpeg.mp4', self.root / 'gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, prepared=self.prepared, masks=self.masks)
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, prepared=self.prepared, masks=self.masks)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        self.assertEqual(len(values), 14 * FPS)
        for clip in work.layers[1].items:
            part = values[round(clip.start * FPS):round((clip.start + clip.length) * FPS)]
            print(f'\n{clip.id}: worst {min(part):.1f} dB, average {sum(part) / len(part):.1f} dB')
            self.assertGreater(min(part), 34, clip.id)
            self.assertGreater(sum(part) / len(part), 38, clip.id)

    def test_without_a_prepared_copy_it_says_so(self):
        with self.assertRaises(ValueError):
            gpu_render.plan(timeline(), self.facts.__getitem__, self.root / 'x.mp4', 1, self.root, masks=self.masks)

    def test_a_shape_is_planned_in_frame_pixels(self):
        work = gpu_render.plan(timeline(), self.facts.__getitem__, self.root / 'x.mp4', 1, self.root, masks=self.masks, prepared=self.prepared)
        shaped = work['items'][6]
        self.assertEqual(shaped['shape']['points'][1], [480.0, 43.2])
        self.assertAlmostEqual(shaped['shape']['feather'], 5.4)
        held = work['items'][5]
        self.assertEqual(set(held['times']), {2.5})
        self.assertTrue(held['mask_path'].endswith('mask.mp4'))
        backwards = work['items'][1]
        self.assertAlmostEqual(backwards['source_in'], 7)  # in 1..3 of a 10 s source, read from the reversed copy's 7 s.


if __name__ == '__main__':
    unittest.main()
