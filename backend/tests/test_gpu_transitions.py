"""Every moving transition on the GPU (gpu_transitions.py, movedTransition in gpu_render.swift) against the ffmpeg
export (xfade and moving_transitions.py), frame by frame through each transition."""
import os
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from app.services import gpu_render, gpu_transitions
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline
from tests import test_gpu_render as base

FPS = 30
LENGTH, JOIN = 2.0, 0.8
KINDS = [('wipe', None), ('wipe', 'right'), ('wipe', 'up'), ('wipe', 'down'), ('slide', None), ('slide', 'right'), ('slide', 'up'), ('slide', 'down'),
         ('zoom', None), ('circle-open', None), ('circle-close', None), ('spin-in', None), ('spin-out', None), ('doorway', None),
         ('puzzle-left', None), ('puzzle-right', None), ('mosaic', None), ('ripple', None), ('cube', None), ('swap', None),
         ('page-curl-left', None), ('page-curl-right', None), ('shatter', None)]


def joined(kinds, width=640, height=360):
    clips = [{'id': 'm0', 'media_id': 1, 'start': 0, 'in': 0, 'out': LENGTH}]
    for n, (kind, direction) in enumerate(kinds, start=1):
        transition = {'kind': kind, 'duration': JOIN, **({'direction': direction} if direction else {})}
        clips.append({'id': f'm{n}', 'media_id': (1, 4, 2, 3)[n % 4], 'start': n * LENGTH, 'in': 0, 'out': LENGTH, 'transition_in': transition})
    return Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': FPS}, 'layers': [{'id': 'main', 'kind': 'video', 'items': clips}]})


class Accepted(unittest.TestCase):
    def test_every_transition_is_drawn_by_the_engine(self):
        facts = lambda _: base.MediaFacts(path=Path('x.png'), media_type='image', width=640, height=360)  # noqa: E731
        self.assertEqual(gpu_render.unsupported(joined([*KINDS, ('portal', None), ('dream', None)]), facts), [])  # These two have no ffmpeg twin: test_portal, test_dream.
        self.assertEqual(set(gpu_transitions.KINDS) - gpu_render.TRANSITIONS, set())

    def test_pieces_land_on_ffmpegs_pixels(self):
        from app.services.timeline_schema import Transition
        ops = gpu_transitions.plan(Transition(kind='wipe', direction='left'), 10, 320, 180)['ops']
        self.assertEqual(ops[3][1][13], int(0.7 * 320) + 1)  # xfade wipeleft: the new clip past z = p·W.
        slide = gpu_transitions.plan(Transition(kind='slide'), 10, 320, 180)['ops'][5]
        self.assertEqual([slide[0][5], slide[1][5]], [-160, 160])


class MatchesFfmpeg(unittest.TestCase):
    # The same test pictures and engine as test_gpu_render, without running its own tests again here.
    setUpClass = classmethod(base.MatchesFfmpeg.setUpClass.__func__)
    tearDownClass = classmethod(base.MatchesFfmpeg.tearDownClass.__func__)

    def test_each_transition_matches_ffmpeg(self):
        work = joined(KINDS)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        ffmpeg_out, gpu_out = self.root / 'moves-ffmpeg.mp4', self.root / 'moves-gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None)
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        self.assertGreater(len(values), len(KINDS) * LENGTH * FPS)
        report = []
        for n, (kind, direction) in enumerate(KINDS, start=1):
            cut = n * LENGTH
            during = [v for k, v in enumerate(values) if cut - JOIN / 2 <= k / FPS < cut + JOIN / 2]
            report.append((f'{kind}{"-" + direction if direction else ""}', sum(during) / len(during), min(during)))
        print('\n' + '\n'.join(f'{name:18s} average {mean:5.1f} dB, worst {worst:5.1f} dB' for name, mean, worst in report))
        for name, mean, worst in report:
            self.assertGreater(mean, 30, name)
            if not name.startswith('page-curl'):
                self.assertGreater(worst, 22, name)
        # The ffmpeg page turn has its own glitch: every third frame or so its strip masks (colour sources slid in by
        # overlay) fall a frame out of step and part of a stripe of the old picture shows (frames 1259 and 1262 here);
        # the engine's frames between them match at 43 to 44 dB. So for page turns the typical frame is held instead.
        for n, (kind, _) in enumerate(KINDS, start=1):
            if kind.startswith('page-curl'):
                during = sorted(v for k, v in enumerate(values) if n * LENGTH - JOIN / 2 <= k / FPS < n * LENGTH + JOIN / 2)
                self.assertGreater(during[len(during) // 2], 32, kind)


if __name__ == '__main__':
    unittest.main()
