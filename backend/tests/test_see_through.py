"""A video with a see-through background (ProRes 4444): the preview copy keeps it, and the GPU engine lays it as the
ffmpeg export does, half-clear parts included."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from app.services import asset_service, gpu_render
from app.services.media_probe import MediaFacts, probe_video
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('swiftc'), 'needs ffmpeg and Swift')
class SeeThrough(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        cls.clip = cls.root / 'birds.mov'
        # Orange, clear at the left, half clear in the middle and solid at the right.
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0xe08020:s=640x360:r=30:d=1,format=rgba,geq=r=224:g=128:b=32:a=if(lt(X\\,213)\\,0\\,if(lt(X\\,426)\\,128\\,255))',
                        '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le', '-c:v', 'prores_ks', '-profile:v', '4444', '-colorspace', 'bt709', '-color_primaries', 'bt709',
                        '-color_trc', 'bt709', str(cls.clip)], check=True)
        ground = cls.root / 'ground.png'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x3060a0:s=640x360', '-frames:v', '1', str(ground)], check=True)
        cls.facts = {1: probe_video(cls.clip), 2: MediaFacts(path=ground, media_type='image', width=640, height=360)}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def pixel(self, path, x, *before):
        raw = subprocess.run(['ffmpeg', '-v', 'error', *before, '-i', str(path), '-frames:v', '1', '-vf', f'format=rgba,crop=8:8:{x}:170', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 4).mean(0)

    def test_it_is_known_by_its_pixels(self):
        self.assertTrue(self.facts[1].has_alpha)

    def test_the_preview_copy_keeps_it(self):
        with mock.patch('app.services.asset_service.settings') as settings:
            settings.data_dir = self.root / 'data'
            asset_service.prepare_assets(self.facts[1], 'birds', lambda _: None, lambda: False)
            copy = asset_service.folder_for('birds') / asset_service.SEE_THROUGH_PROXY
        for share, alpha in ((.1, 0), (.5, 128), (.9, 255)):
            self.assertAlmostEqual(self.pixel(copy, round(share * 1280), '-c:v', 'libvpx-vp9')[3], alpha, delta=4)

    def test_an_ordinary_video_gets_no_such_copy(self):
        plain = self.root / 'plain.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=320x180:d=1', '-pix_fmt', 'yuv420p', str(plain)], check=True)
        facts = probe_video(plain)
        self.assertFalse(facts.has_alpha)
        with mock.patch('app.services.asset_service.settings') as settings:
            settings.data_dir = self.root / 'data'
            asset_service.prepare_assets(facts, 'plain', lambda _: None, lambda: False)
            self.assertFalse((asset_service.folder_for('plain') / asset_service.SEE_THROUGH_PROXY).exists())

    def test_the_engine_lays_it_as_the_export_does(self):
        from app.services.cutout_service import helper
        with mock.patch('app.services.cutout_service.settings') as settings:
            settings.data_dir = self.root
            tool = helper(gpu_render.SOURCE)
        work = Timeline.model_validate({'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'bg', 'media_id': 2, 'start': 0, 'in': 0, 'out': 1}]},
            {'id': 'over', 'kind': 'video', 'items': [{'id': 'birds', 'media_id': 1, 'start': 0, 'in': 0, 'out': 1}]}]})
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        cpu, gpu = self.root / 'cpu.mp4', self.root / 'gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, cpu, lambda _: None)
        with mock.patch('app.services.asset_service.settings') as settings:
            settings.data_dir = self.root / 'data'
            gpu_render.render(work, self.facts.__getitem__, gpu, tool=tool)
        for x, want in ((60, (48, 96, 160)), (320, (136, 112, 96)), (560, (224, 128, 32))):
            np.testing.assert_allclose(self.pixel(gpu, x)[:3], want, atol=5)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(cpu), '-i', str(gpu), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'], capture_output=True, text=True).stdout
        self.assertGreater(min(float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)), 34)


if __name__ == '__main__':
    unittest.main()
