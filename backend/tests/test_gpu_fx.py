"""The stylised clip effects drawn by the GPU engine (gpu_fx.py, `stylised` in gpu_render.swift), each against the
ffmpeg export frame by frame. Random parts (scratch-free grain, signal noise) are compared by strength, not pixel."""
import os
import re
import subprocess
import unittest
from unittest import mock

from app.services import gpu_render
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline
from tests import test_gpu_render  # Not its classes by name: unittest would run their tests here too.

FPS = 30
SECONDS = 3


def single(media: int = 4, **clip) -> Timeline:
    """One clip filling a small frame, moving a little, with the effect under test; an image clip after it."""
    moves = {'scale': [{'t': 0, 'v': 1.0}, {'t': SECONDS, 'v': 1.06}]}
    return Timeline.model_validate({'format': {'width': 640, 'height': 360, 'fps': FPS}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
        {'id': 'a', 'media_id': media, 'start': 0, 'in': 1, 'out': 1 + SECONDS, 'transform': {'keyframes': moves}, **clip},
        {'id': 'b', 'media_id': 1, 'start': SECONDS, 'in': 0, 'out': 2, **clip}]}]})


CASES = {
    'plain': ({}, 31),  # The baseline: this moving, hard-edged test picture through both encoders.
    'glow-with-mirror': ({'dreamy_glow': {'intensity': .6, 'softness': .5, 'warmth': .4}, 'mirror': {'mode': 'left'}}, 30),
    'mirror-left': ({'mirror': {'mode': 'left'}}, 30),
    'mirror-quad': ({'mirror': {'mode': 'quad'}}, 30),
    'kaleidoscope': ({'mirror': {'mode': 'kaleido', 'segments': 7, 'angle': 20}}, 30),
    'tilt-shift': ({'tilt_shift': {'focus_y': .5, 'band': .2, 'blur': .8, 'saturation': .5}}, 30),
    'tone-split': ({'tone_grade': {'mode': 'split', 'intensity': .8}}, 30),
    'tone-duotone': ({'tone_grade': {'mode': 'duotone', 'intensity': .7, 'balance': .4}}, 30),
    'colour-splash': ({'colour_splash': {'color': '#d52836', 'tolerance': .15, 'softness': .1}}, 30),
    'lens-raindrops': ({'lens_surface': {'mode': 'raindrops', 'intensity': .8, 'amount': .6}}, 30),
    'lens-dirt': ({'lens_surface': {'mode': 'dirt', 'intensity': .8}}, 30),
    'echo': ({'echo': {'mode': 'echo', 'trails': 4, 'decay': .6}}, 30),
    'echo-smear': ({'echo': {'mode': 'smear', 'decay': .8}}, 30),
    # ffmpeg's drawbox works out x and y once, before the first frame (t unknown), so the export's scratches and dust
    # stand still where the engine moves them as the expressions say; only the weave is compared here.
    'film-weave': ({'old_film': {'intensity': .8, 'grain': 0, 'scratches': 0, 'dust': 0, 'weave': .8}}, 30),
    'glitch': ({'signal_damage': {'mode': 'glitch', 'intensity': .8, 'rgb_split': .6, 'jitter': .6, 'scanlines': .6, 'noise': 0}}, 30),
    'vhs': ({'signal_damage': {'mode': 'vhs', 'intensity': .7, 'rgb_split': .5, 'jitter': 0, 'scanlines': .5, 'noise': 0}}, 30),
}


class StylisedOnTheGpu(unittest.TestCase):
    # The same sources as MatchesFfmpeg, without running its own tests again.
    setUpClass = classmethod(test_gpu_render.MatchesFfmpeg.setUpClass.__func__)
    tearDownClass = classmethod(test_gpu_render.MatchesFfmpeg.tearDownClass.__func__)

    def psnr(self, work, name):
        ffmpeg_out, gpu_out = self.root / f'{name}-ffmpeg.mp4', self.root / f'{name}-gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, masks=lambda *_: self.mask)
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, masks=lambda *_: self.mask)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        return [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]

    def test_each_effect_matches_ffmpeg(self):
        only = os.environ.get('GPU_FX_ONLY')
        failures = []
        for name, (effect, floor) in CASES.items():
            if only and name not in only.split(','):
                continue
            with self.subTest(name):
                work = single(**effect)
                self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
                values = self.psnr(work, name)
                average = sum(values) / len(values)
                print(f'\n{name}: PSNR average {average:.1f} dB, worst {min(values):.1f} dB')
                if average < floor:
                    failures.append(name)
                self.assertGreater(average, floor)

    def test_adjustment_layer_glow_on_the_gpu(self):
        work = single()
        data = work.model_dump(by_alias=True)
        data['layers'].append({'id': 'adj', 'kind': 'adjust', 'items': [{'id': 'g', 'start': 0.5, 'length': 3, 'dreamy_glow': {'intensity': .6, 'softness': .5, 'warmth': .4}}]})
        work = Timeline.model_validate(data)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values = self.psnr(work, 'adjust-glow')
        print(f'\nadjustment glow: PSNR average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 31)


if __name__ == '__main__':
    unittest.main()
