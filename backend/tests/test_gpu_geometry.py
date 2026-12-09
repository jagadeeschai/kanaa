"""Turned clips, a phone's turned video, HDR and turned flat titles on the GPU engine, against the ffmpeg export."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.services import gpu_render
from app.services.media_probe import MediaFacts, probe_video
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline

FPS = 30


def ffmpeg(*args):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *map(str, args)], check=True)


def work(clips, titles=(), width=640, height=360):
    return Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': FPS}, 'layers': [
        {'id': 'main', 'kind': 'video', 'items': list(clips)}, *([{'id': 'words', 'kind': 'text', 'items': list(titles)}] if titles else [])]})


def clip(media, start=0.0, length=1.0, **extra):
    return {'id': f'c{media}-{start}', 'media_id': media, 'start': start, 'in': 0, 'out': length, **extra}


class Plan(unittest.TestCase):
    image = staticmethod(lambda _: MediaFacts(path=Path('x.png'), media_type='image', width=640, height=360))

    def test_nothing_here_is_left_to_ffmpeg(self):
        turned = work([clip(1, adjust={'rotation': 90, 'flip_horizontal': True}), clip(1, 1, transform={'tilt_x': 20})],
                      [{'id': 't', 'start': 0, 'length': 1, 'text': 'Turn', 'transform': {'rotation': 15, 'keyframes': {'rotation': [{'t': 0, 'v': 0}, {'t': 1, 'v': 30}]}}}])
        self.assertEqual(gpu_render.unsupported(turned, self.image), [])
        phone = lambda _: MediaFacts(path=Path('p.mov'), media_type='video', width=360, height=640, rotation=90, color_transfer='arib-std-b67')
        self.assertEqual(gpu_render.unsupported(work([clip(1)]), phone), [])

    def test_turn_and_title_rotation_reach_the_plan(self):
        turned = work([clip(1, adjust={'rotation': 270, 'flip_vertical': True})],
                      [{'id': 't', 'start': 0, 'length': 1, 'text': 'Turn', 'transform': {'keyframes': {'rotation': [{'t': 0, 'v': 0}, {'t': 1, 'v': 30}]}}}])
        with mock.patch('app.services.timeline_service.render_text_image'):
            items = gpu_render.plan(turned, self.image, Path('out.mp4'), 1, Path(tempfile.gettempdir()))['items']
        self.assertEqual(items[0]['turn'], [270, 0, 1])
        self.assertIsNone(items[0]['hdr'])
        self.assertEqual(items[1]['rotation'][0], 0)
        self.assertAlmostEqual(items[1]['rotation'][15], 15, places=4)


@unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'needs the Mac GPU engine and ffmpeg')
class MatchesFfmpeg(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        r = cls.root
        tagged = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']  # As a camera's video is.
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=3', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '30', *tagged, r / 'v.mp4')
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=480x360', '-frames:v', '1', r / 'p.png')
        # A phone's turned video: stored sideways, its display matrix saying how to stand it up.
        for turn in (90, 180, -90):
            ffmpeg('-display_rotation', turn, '-i', r / 'v.mp4', '-c', 'copy', r / f'rot{turn % 360}.mp4')
        # HDR: the test picture's values read as PQ (with a content light level) and as HLG (with none).
        hdr = ['-c:v', 'libx265', '-pix_fmt', 'yuv420p10le', '-tag:v', 'hvc1', '-color_primaries', 'bt2020', '-colorspace', 'bt2020nc']
        source = ['-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=2,format=yuv420p10le']
        ffmpeg(*source, *hdr, '-color_trc', 'smpte2084', '-x265-params', 'log-level=error:hdr10=1:max-cll=1000,400:master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,1)', r / 'pq.mp4')
        ffmpeg(*source, *hdr, '-color_trc', 'arib-std-b67', '-x265-params', 'log-level=error', r / 'hlg.mp4')
        ffmpeg('-f', 'lavfi', '-i', 'color=black:s=640x360:r=30:d=3,drawbox=x=40:y=30:w=200:h=150:color=white:t=fill', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', *tagged, r / 'mask.mp4')
        cls.facts = {1: probe_video(r / 'v.mp4'), 2: MediaFacts(path=r / 'p.png', media_type='image', width=480, height=360),
                     3: probe_video(r / 'rot90.mp4'), 4: probe_video(r / 'rot180.mp4'), 5: probe_video(r / 'rot270.mp4'),
                     6: probe_video(r / 'pq.mp4'), 7: probe_video(r / 'hlg.mp4')}
        from app.services.cutout_service import helper
        with mock.patch('app.services.cutout_service.settings') as settings:
            settings.data_dir = r
            cls.tool = helper(gpu_render.SOURCE)

    @classmethod
    def tearDownClass(cls):
        if not os.environ.get('GPU_KEEP'):
            shutil.rmtree(cls.root, ignore_errors=True)
        else:
            print('kept', cls.root)

    def compare(self, timeline, name):
        self.assertEqual(gpu_render.unsupported(timeline, self.facts.__getitem__), [])
        reference, drawn = self.root / f'{name}-ffmpeg.mp4', self.root / f'{name}-gpu.mp4'
        masks = lambda *_: self.root / 'mask.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(timeline, self.facts.__getitem__, lambda _: None, reference, lambda _: None, masks=masks)
        gpu_render.render(timeline, self.facts.__getitem__, drawn, tool=self.tool, masks=masks)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(reference), '-i', str(drawn), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.inf]+)', log.replace('inf', '99'))]
        self.assertTrue(values)
        print(f'\n{name}: PSNR worst {min(values):.1f} dB, average {sum(values) / len(values):.1f} dB')
        return values

    def test_turned_clips(self):
        values = self.compare(work([clip(1, 0, adjust={'rotation': 90}), clip(2, 1, adjust={'rotation': 180, 'flip_horizontal': True}),
                                    clip(1, 2, adjust={'rotation': 270, 'flip_vertical': True}, cutout='remove')]), 'turned')
        # A picture is turned in RGB by both, whole pixels only: the same frame.
        self.assertGreater(min(values[30:60]), 45)
        # A video's quarter turn shrinks the stood-up picture into the frame, where Core Image's resampling and
        # ffmpeg's bicubic differ on this test pattern's hard coloured edges as much as an unturned clip shrunk by the
        # same amount (about 33 dB); ffmpeg also turns 4:2:0 chroma before it is upsampled, half a pixel off.
        self.assertGreater(min(values), 32)

    def test_phone_video_stands_upright(self):
        values = self.compare(work([clip(3, 0), clip(4, 1), clip(5, 2, adjust={'flip_horizontal': True})]), 'phone')
        self.assertGreater(min(values), 32)  # As turned clips above: the same resampling on hard edges, nothing misplaced.

    def test_hdr_is_tone_mapped(self):
        values = self.compare(work([clip(6, 0), clip(7, 1)]), 'hdr')
        # Flat colours agree within a level or two; what is left is at hard coloured edges, where ffmpeg's chain
        # subsamples the chroma a second time (to yuv420p) and the engine keeps it whole.
        self.assertGreater(min(values), 35)

    def test_a_flat_title_turns(self):
        title = {'id': 't', 'start': 0, 'length': 2, 'text': 'Turned title', 'size': 60,
                 'transform': {'rotation': 10, 'keyframes': {'rotation': [{'t': 0, 'v': -20}, {'t': 2, 'v': 25}], 'x': [{'t': 0, 'v': .4}, {'t': 2, 'v': .6}]}},
                 'enter': {'preset': 'fade', 'duration': .4}}
        values = self.compare(work([clip(1, 0, 2)], [title]), 'title')
        # The overlay puts ffmpeg's turned title on whole pixels; the engine places it exactly, so moving edges differ.
        self.assertGreater(sum(values) / len(values), 36)
        self.assertGreater(min(values), 32)


if __name__ == '__main__':
    unittest.main()
