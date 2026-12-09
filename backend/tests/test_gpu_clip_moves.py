"""Clips given a title-only entrance or exit (rise behind, push through, the picture and letter tricks) on the GPU,
against the ffmpeg export, which moves a clip only by what pose() has an expression for: such a clip keeps their fade."""
import unittest

from app.services import gpu_render
from app.services.timeline_schema import Animation
from tests import test_gpu_render as base
from tests.test_gpu_render import timeline

TITLE_ONLY = ('rise-behind', 'push-through', 'ink-reveal', 'smoke-reveal', 'ember-reveal', 'reveal', 'soft-edge', 'line', 'chromatic', 'prism',
              'echo', 'pop-letters', 'gravity', 'split', 'expand', 'blur-sideways', 'word-rise', 'word-pop', 'word-fade')


class Accepted(unittest.TestCase):
    def test_every_clip_entrance_and_exit_stays_on_the_gpu(self):
        from types import SimpleNamespace
        facts = lambda _: SimpleNamespace(is_hdr=False, media_type='video', rotation=0)
        for preset in Animation.model_fields['preset'].annotation.__args__:
            if preset in ('fly-reveal', 'fly-through-3d'):
                continue  # Titles only (the schema refuses them on a clip).
            work = timeline(12)
            work.layers[1].items[0].enter = Animation(preset=preset, duration=.8)
            work.layers[1].items[0].exit = Animation(preset=preset, duration=.6)
            self.assertEqual(gpu_render.unsupported(work, facts), [], preset)

    def test_a_clip_takes_only_their_fade(self):
        for preset in TITLE_ONLY:
            for p in (0, .3, .7, 1):
                look = gpu_render._clip_look(preset, p)
                self.assertEqual((look['dx'], look['dy'], look['scale'], look['blur']), (0.0, 0.0, 1.0, 0.0), preset)
        self.assertNotEqual(gpu_render._clip_look('slide-up', .3)['dy'], 0)
        self.assertNotEqual(gpu_render._clip_look('pop', .3)['scale'], 1)


class ClipMovesMatchFfmpeg(base.WhipZoomAndFinish):
    test_whip_and_cross_zoom_match_ffmpeg = test_finish_matches_ffmpeg = test_finish_grain_is_as_strong = None
    test_add_blend_matches_ffmpeg = test_colour_wheels_match_ffmpeg = test_film_grain_and_grade_match_ffmpeg = None
    test_a_title_placed_in_the_scene_follows_the_camera_as_ffmpeg_draws_it = test_scratches_dust_and_weave_stay_on_ffmpeg = None
    test_same_picture_and_faster = None

    def test_title_only_moves_on_clips_match_ffmpeg(self):
        # The same timeline without the moves sets the bar: its stills and testsrc video already measure about 38 dB
        # between the two encoders, so the moves must cost nothing on top.
        plain, *_ = self.compare(timeline(12), 'clipplain')
        work = timeline(12)
        main, pip, logo = work.layers[0].items[0], work.layers[1].items[0], work.layers[2].items[0]
        main.enter, main.exit = Animation(preset='rise-behind', duration=1.2), None
        pip.enter, pip.exit = Animation(preset='push-through', duration=1.0), Animation(preset='echo', duration=.8)
        logo.enter, logo.exit = Animation(preset='chromatic', duration=1.0), Animation(preset='blur-sideways', duration=1.0)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'clipmoves')
        average, base_average = sum(values) / len(values), sum(plain) / len(plain)
        print(f'\ntitle-only moves on clips PSNR: average {average:.1f} dB, worst {min(values):.1f} dB '
              f'(the same timeline without them: {base_average:.1f} dB, worst {min(plain):.1f} dB)')
        self.assertGreater(average, base_average - 1)
        self.assertGreater(min(values), min(plain) - 2)
        moving = values[:36]  # The first 1.2 s, where the main clip, the picture in picture and the logo all come in.
        self.assertGreater(sum(moving) / len(moving), 33)

if __name__ == '__main__':
    unittest.main()
