"""GPU render engine: what it accepts, its plan, and a real render compared frame by frame with the ffmpeg export."""
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from app.services import gpu_render
from app.services.media_probe import MediaFacts
from app.services.timeline_schema import Timeline
from app.services.timeline_service import render_timeline

FPS = 30


def timeline(seconds=30, width=1920, height=1080, **extra_clip):
    main = []
    for k in range(int(seconds // 6)):
        length = 6.0
        moves = {'x': [{'t': 0, 'v': 0.47, 'ease': 'easeInOut'}, {'t': length, 'v': 0.53, 'ease': 'easeInOut'}],
                 'scale': [{'t': 0, 'v': 1.05}, {'t': length, 'v': 1.18}]}
        joins = {} if not k else {'transition_in': {'kind': ('cross-blur', 'crossfade', 'dip', 'flash')[(k - 1) % 4], 'duration': 0.8}}
        main.append({'id': f'm{k}', 'media_id': 1 + k % 3, 'start': k * length, 'in': 0, 'out': length, 'transform': {'scale': 1.05, 'keyframes': moves}, **joins, **extra_clip})
    pip = [{'id': 'pip', 'media_id': 4, 'start': 2, 'in': 0.5, 'out': 0.5 + seconds - 6, 'transform': {'x': 0.75, 'y': 0.3, 'scale': 0.35,
            'keyframes': {'opacity': [{'t': 0, 'v': 1}, {'t': seconds / 2, 'v': 0.6}]}}, 'enter': {'preset': 'fade', 'duration': 0.8}, 'exit': {'preset': 'fade', 'duration': 1}}]
    logo = [{'id': 'logo', 'media_id': 5, 'start': 0, 'in': 0, 'out': seconds, 'transform': {'x': 0.9, 'y': 0.88, 'scale': 0.12, 'opacity': 0.8}}]
    return Timeline.model_validate({'format': {'width': width, 'height': height, 'fps': FPS}, 'layers': [
        {'id': 'main', 'kind': 'video', 'items': main}, {'id': 'pip-layer', 'kind': 'video', 'items': pip}, {'id': 'logo-layer', 'kind': 'video', 'items': logo},
        {'id': 'words', 'kind': 'text', 'items': titles(seconds)[:-1]}, {'id': 'brand', 'kind': 'text', 'items': titles(seconds)[-1:]}]})


def titles(seconds):
    """Tamil karaoke lines with fades, and an English outline title that drifts."""
    lines = [{'id': f'line{n}', 'start': 1 + n * 5, 'length': 4.5, 'text': 'கற்கண்டு போல இனிக்கும் பாடல்', 'style': 'shadow', 'size': 48,
              'enter': {'preset': 'fade', 'duration': 0.5}, 'exit': {'preset': 'fade', 'duration': 0.5}, 'karaoke': {'color': '#ffd54a', 'words': [0.3, 1.2, 2.1, 3.0]}}
             for n in range(int(seconds // 5) - 1)]
    return lines + [{'id': 'name', 'start': 0.5, 'length': min(8, seconds - 1), 'text': 'KavinTamil Originals', 'style': 'outline', 'position': 'top', 'size': 40,
                     'transform': {'keyframes': {'y': [{'t': 0, 'v': 0.5}, {'t': 6, 'v': 0.55, 'ease': 'easeOut'}]}}, 'enter': {'preset': 'fade', 'duration': 1}}]


class Accepts(unittest.TestCase):
    facts = staticmethod(lambda _: MediaFacts(path=Path('x.png'), media_type='image', width=640, height=360))

    def test_moves_size_opacity_and_fades_are_drawn(self):
        self.assertEqual(gpu_render.unsupported(timeline(), self.facts), [])

    def test_colour_plan_combines_look_and_adjustments_before_pose(self):
        work = timeline(look='warm', adjust={'brightness': 1.1, 'temperature': 1.2, 'tint': .9, 'gamma': 2, 'fade': .1})
        with mock.patch('app.services.timeline_service.render_text_image'):
            item = gpu_render.plan(work, self.facts, Path('out.mp4'), 1, Path('/tmp'))['items'][0]
        self.assertEqual(item['colour']['tint'], [1.4256, .99, .792])
        self.assertEqual(item['colour']['power'], .5)
        self.assertEqual(item['colour']['fade'], .1)
        self.assertEqual(gpu_render.unsupported(work, self.facts), [])

    def test_glow_softens_in_canvas_pixels_like_the_export(self):
        """The export softens after fitting the picture into its canvas, so a small source needs a smaller radius in its
        own pixels, and a large one a bigger radius."""
        glowing = timeline(dreamy_glow={'intensity': 0.45, 'softness': 0.5, 'warmth': 0.2})
        radius = lambda width, height: gpu_render.plan(glowing, lambda _: MediaFacts(path=Path('x.png'), media_type='image', width=width, height=height),
                                                      Path('out.mp4'), 1, Path('/tmp'))['items'][0]['glow']['radius']
        with mock.patch('app.services.timeline_service.render_text_image'):
            canvas = radius(1920, 1080)  # Fills the canvas at a scale of 1 (the clip zooms to 1.18 within a 1080p source).
            small, large = radius(768, 432), radius(3840, 2160)
        self.assertLess(small, canvas)
        self.assertGreater(large, canvas)

    def test_turns_are_drawn(self):
        self.assertEqual(gpu_render.unsupported(timeline(adjust={'flip_horizontal': True, 'rotation': 90}), self.facts), [])

    def test_zero_second_freeze_and_hdr_are_drawn(self):
        self.assertEqual(gpu_render.unsupported(timeline(freeze=0), self.facts), [])
        hdr = lambda _: MediaFacts(path=Path('hdr.mp4'), media_type='video', width=640, height=360, color_transfer='smpte2084')
        self.assertEqual(gpu_render.unsupported(timeline(), hdr), [])  # Tone mapped by the engine (tests/test_gpu_geometry.py).

    def test_mask_blend_rotation_pulse_and_zoom_blur_reach_the_plan(self):
        from app.services.timeline_schema import BeatPulse, ZoomBlur
        work = timeline()
        clip = work.layers[1].items[0]
        clip.cutout = 'remove'
        clip.transform.rotation = 12
        clip.beat_pulse = BeatPulse()
        clip.zoom_blur = ZoomBlur(intensity=.3)
        work.layers[1].blend = 'screen'
        mask = mock.Mock(return_value=Path('mask.mp4'))
        with mock.patch('app.services.timeline_service.render_text_image'):
            item = gpu_render.plan(work, self.facts, Path('out.mp4'), 1, Path('/tmp'), masks=mask)['items'][5]
        self.assertEqual(item['mask_path'], 'mask.mp4')
        mask.assert_called_once()
        self.assertEqual(item['blend'], 'screen')
        self.assertEqual(item['rotation'][0], 12)
        self.assertEqual(len(item['zoom_blur']['scales']), 8)
        self.assertAlmostEqual(item['scale'][0], .35 * 1.024, places=5)  # On the beat (its clock nudged by BEAT_SLACK).
        self.assertEqual(gpu_render.unsupported(work, self.facts), [])

    def test_cancellation_terminates_a_blocked_helper(self):
        from app.services.job_service import JobCancelled
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            helper = root / 'helper'
            helper.write_text('#!/bin/sh\nexec sleep 10\n')
            helper.chmod(0o755)
            began = time.monotonic()
            with mock.patch.object(gpu_render, 'unsupported', return_value=[]), mock.patch.object(gpu_render, 'plan', return_value={'frames': 300}):
                with self.assertRaises(JobCancelled):
                    gpu_render.render(timeline(), self.facts, root / 'out.mp4', tool=helper, should_cancel=lambda: time.monotonic() - began > .05)
            self.assertLess(time.monotonic() - began, 3)

    def test_glow_constants_and_disabled_glow(self):
        from app.services.timeline_schema import DreamyGlow
        self.assertIsNone(gpu_render.glow_constants(DreamyGlow(intensity=0)))
        constants = gpu_render.glow_constants(DreamyGlow(intensity=.5, softness=.5, warmth=.5))
        self.assertAlmostEqual(constants['amount'], .7)
        self.assertEqual(constants['red'], .0112)
        self.assertEqual(constants['blue'], -.0063)

    def test_slide_moves_the_full_posed_frame(self):
        from app.services.timeline_schema import Animation, Transform
        sampled = gpu_render._frames(Transform(), Animation(preset='slide-right', duration=1), None, 2, 60, 30)
        self.assertEqual(sampled['dx'][0], -1)
        self.assertEqual(sampled['dx'][30], 0)
        self.assertEqual(sampled['x'][0], .5)
        self.assertEqual(sampled['opacity'][0], 1)

    def test_anything_else_is_named_so_ffmpeg_keeps_it(self):
        # Every transition is drawn now (tests/test_gpu_transitions.py); a clip effect the engine lacks is still named.
        self.assertEqual(gpu_render.unsupported(timeline(look='warm', transition_in={'kind': 'zoom', 'duration': 0.6}), self.facts), [])
        self.assertEqual(gpu_render.unsupported(timeline(look='warm', mirror={}), self.facts), [])  # Drawn (tests/test_gpu_fx.py).
        with mock.patch.object(gpu_render, 'DRAWN', ()):
            self.assertEqual(gpu_render.unsupported(timeline(look='warm', mirror={}), self.facts), ['mirror'])

    def test_a_transition_is_centred_on_the_cut(self):
        with mock.patch('app.services.timeline_service.render_text_image'):
            work = gpu_render.plan(timeline(), self.facts, Path('out.mp4'), 1, Path('/tmp'))
        before, after = work['items'][0], work['items'][1]
        self.assertEqual((before['start'], before['frames']), (0, 6 * FPS + 12))  # Plays on 12 frames into the cross blur.
        self.assertEqual((after['start'], after['frames']), (6 * FPS - 12, 6 * FPS + 24))  # Starts 12 early; the next join too.
        mix = after['transition']
        self.assertEqual(mix['frames'], 24)
        self.assertEqual(mix['weights'][0], [1, 0, 0])
        self.assertGreater(mix['blur'][12], mix['blur'][1])  # Blur peaks halfway.
        dip = work['items'][3]['transition']['weights'][12]
        self.assertEqual(dip[0], 0)  # Halfway through a dip the clip before is gone, mostly black, the next one showing.
        self.assertGreater(dip[2], dip[1])
        self.assertAlmostEqual(sum(dip), 1, places=5)

    def test_titles_kept_clear_of_people_are_drawn(self):
        from app.services.timeline_schema import KeepClear, StayWith, Keyframe
        work = timeline(12)
        a, b = work.layers[3].items[0], work.layers[4].items[0]
        a.keep_clear = KeepClear()
        a.transform.keyframes['x'] = [Keyframe(t=0, v=.5), Keyframe(t=1, v=.7)]
        b.stay_with = StayWith(at=0)
        b.transform.keyframes['scale'] = [Keyframe(t=0, v=1), Keyframe(t=2, v=1.4)]
        self.assertEqual(gpu_render.unsupported(work, self.facts), [])

    def test_titles_that_need_more_stay_with_ffmpeg(self):
        data = timeline().model_dump(by_alias=True, mode='json')
        # Letter tricks and depth are drawn now (their frames, by the title renderer); a pinned title follows the camera.
        data['layers'][3]['items'][0]['enter'] = {'preset': 'prism', 'duration': 0.5}
        self.assertEqual(gpu_render.unsupported(Timeline.model_validate(data), self.facts), [])
        data['layers'][3]['items'][0]['pin'] = {'clip_id': 'm0', 'at': 1.0}
        self.assertEqual(gpu_render.unsupported(Timeline.model_validate(data), self.facts), [])

    def test_plan_matches_the_schema_maths(self):
        with mock.patch('app.services.timeline_service.render_text_image'):
            work = gpu_render.plan(timeline(), self.facts, Path('out.mp4'), 1, Path('/tmp'))
        self.assertEqual(work['frames'], 30 * FPS)
        pip = work['items'][5]
        self.assertEqual(pip['start'], 2 * FPS)
        self.assertEqual(pip['opacity'][0], 0)  # Fading in.
        self.assertAlmostEqual(pip['opacity'][24], 0.979, places=2)  # Faded in; the opacity keys are easing it down.
        self.assertEqual(pip['opacity'][-1] < 0.05, True)  # Faded out.
        line = work['items'][7]
        self.assertEqual(len(line.get('ass_states') or line['paths']), 5)  # Nothing sung, then four words (libass masks, or pictures without libass).
        self.assertEqual([line['shown'][k] for k in (0, 8, 9, 36, 89, 134)], [0, 0, 1, 2, 3, 4])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('swiftc'), 'needs ffmpeg and Swift')
class MatchesFfmpeg(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        cls.facts = {}
        for n, source in enumerate(['testsrc2=s=1920x1080', 'smptehdbars=s=1920x1080', 'mandelbrot=s=1280x720'], start=1):
            path = cls.root / f'p{n}.png'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', source, '-frames:v', '1', str(path)], check=True)
            cls.facts[n] = MediaFacts(path=path, media_type='image', width=1920 if n < 3 else 1280, height=1080 if n < 3 else 720)
        video = cls.root / 'v.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=1280x720:r=30:d=40', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '30', str(video)], check=True)
        cls.facts[4] = MediaFacts(path=video, media_type='video', width=1280, height=720, duration=40, fps=30)
        logo = cls.root / 'logo.png'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=orange:s=400x400', '-frames:v', '1', str(logo)], check=True)
        cls.facts[5] = MediaFacts(path=logo, media_type='image', width=400, height=400)
        cls.mask = cls.root / 'mask.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=1280x720:r=30:d=40,drawbox=x=300:y=100:w=500:h=500:color=white:t=fill',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(cls.mask)], check=True)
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

    def test_same_picture_and_faster(self):
        work = timeline(int(os.environ.get('GPU_BENCH_SECONDS', '30')), look='warm', dreamy_glow={'intensity': .5, 'softness': .5, 'warmth': .5},
                        adjust={'brightness': 1.03, 'gamma': 1.1, 'fade': 0.03, 'contrast': 1.04, 'saturation': 1.08, 'temperature': 1.02, 'tint': 0.98})
        presets = os.environ.get('GPU_ANIMATION_PRESETS', 'slide-right,pop,blur,blast,particle-form').split(',')
        for item, preset in zip(work.layers[3].items, presets):
            from app.services.timeline_schema import Animation
            item.enter = Animation(preset=preset, duration=.6)
        if os.environ.get('GPU_EXTRA_EFFECTS') == '1':
            from app.services.timeline_schema import BeatPulse, ZoomBlur
            clip = work.layers[1].items[0]
            clip.cutout = 'remove'
            clip.transform.rotation = 12
            clip.beat_pulse = BeatPulse()
            clip.zoom_blur = ZoomBlur(intensity=.3)
            work.layers[2].blend = 'screen'
        ffmpeg_out, gpu_out = self.root / 'ffmpeg.mp4', self.root / 'gpu.mp4'
        began = time.monotonic()
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, masks=lambda *_: self.mask)
        ffmpeg_seconds = time.monotonic() - began
        began = time.monotonic()
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, masks=lambda *_: self.mask)
        gpu_seconds = time.monotonic() - began
        frames = lambda path: int(subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v', '-show_entries', 'stream=nb_read_frames',
                                                  '-of', 'csv=p=0', str(path)], capture_output=True, text=True).stdout.strip())
        self.assertEqual(frames(gpu_out), frames(ffmpeg_out))
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        print(f'\nffmpeg {ffmpeg_seconds:.1f}s, GPU {gpu_seconds:.1f}s ({ffmpeg_seconds / gpu_seconds:.1f}x); PSNR worst {min(values):.1f} dB, average {sum(values) / len(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        # Only the frame where a karaoke line's first word lights may differ: the ffmpeg export lights it a frame late
        # (its concat timing), the GPU engine on the word's own frame, as the preview does.
        from app.services.particle_frames import has_particles
        words = work.layers[3].items
        karaoke_frames = {round((item.start + item.karaoke.words[0]) * FPS) + 1 for item in words
                          if item.karaoke and item.karaoke.words and not has_particles(item)}
        unexpected = []
        for number, value in enumerate(values, start=1):
            if value >= 30 or number in karaoke_frames:
                continue
            # The handoff permits Core Image/bicubic edge differences. During a moving/scaled title's entrance,
            # those thin glyph edges can lower full-frame PSNR by up to two further dB; never exempt severe errors.
            t = (number - 1) / FPS
            moving_edges = value >= 28 and any(item.enter and item.enter.preset != 'fade' and
                item.start <= t <= item.start + item.enter.duration for item in words)
            # Particle entrances scatter cells by a sin() hash that rounds differently on the GPU (see LyricParticles).
            scattering = value >= 18 and any(has_particles(item) and item.enter and
                item.start <= t <= item.start + item.enter.duration for item in words)
            if not (moving_edges or scattering):
                unexpected.append((number, round(t, 3), value))
        self.assertEqual(unexpected, [], f'Unexpected low-PSNR frames: {unexpected[:20]}')
        self.assertLess(gpu_seconds, ffmpeg_seconds)

    def test_add_blend_matches_ffmpeg(self):
        """F1: an "Add (bright light)" layer looks the same on the GPU as in the ffmpeg export, and differs from Screen."""
        work = timeline(12)
        work.layers[2].blend = 'add'
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        ffmpeg_out, gpu_out = self.root / 'add-ffmpeg.mp4', self.root / 'add-gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, masks=lambda *_: self.mask)
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, masks=lambda *_: self.mask)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        self.assertTrue(values)
        self.assertGreater(sum(values) / len(values), 35)
        work.layers[2].blend = 'screen'
        screen_out = self.root / 'screen-ffmpeg.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, screen_out, lambda _: None, masks=lambda *_: self.mask)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(screen_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        brighter = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        self.assertLess(min(brighter), 60)  # Add is not quietly drawn as Screen.

    def test_colour_wheels_match_ffmpeg(self):
        """F3: colour wheels on clips look the same on the GPU as in the ffmpeg export."""
        from app.services.timeline_schema import ColourWheels
        work = timeline(12)
        wheels = ColourWheels.model_validate({'shadows': {'hue': 190, 'amount': .55}, 'midtones': {'hue': 40, 'amount': .3, 'brightness': .1}, 'highlights': {'hue': 30, 'amount': .45}})
        for clip in work.layers[0].items:
            clip.wheels = wheels
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        ffmpeg_out, gpu_out = self.root / 'wheels-ffmpeg.mp4', self.root / 'wheels-gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, masks=lambda *_: self.mask)
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, masks=lambda *_: self.mask)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        self.assertTrue(values)
        print(f'\nwheels PSNR average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)


    def test_a_title_placed_in_the_scene_follows_the_camera_as_ffmpeg_draws_it(self):
        """Put it in the scene: a tilted title pinned to the scene, the camera moving under it, on the GPU as in ffmpeg."""
        work = Timeline.model_validate({'format': {'width': 1280, 'height': 720, 'fps': FPS}, 'layers': [
            {'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'm0', 'media_id': 4, 'start': 0, 'in': 0, 'out': 3}]},
            {'id': 'words', 'kind': 'text', 'items': [{'id': 'placed', 'start': 0, 'length': 3, 'text': 'KANAA', 'style': 'plain', 'position': 'center', 'color': '#ffd54a', 'size': 90,
                                                      'transform': {'x': 0.5, 'y': 0.6, 'tilt_x': 38, 'rotation': -6}, 'pin': {'clip_id': 'm0', 'at': 1.0, 'region': [0.5, 0.6], 'surface': 'floor'}}]}]})
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        # The camera pans: the scene, and so the title, slides left 60 pixels a second from the pin moment.
        moving = lambda *_: (lambda seconds: [[1, 0, -60 * (seconds - 1.0)], [0, 1, 0], [0, 0, 1]])
        ffmpeg_out, gpu_out = self.root / 'pinned-ffmpeg.mp4', self.root / 'pinned-gpu.mp4'
        with mock.patch('app.services.timeline_service.pin_for', side_effect=moving):
            with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
                render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, masks=lambda *_: self.mask)
            gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, masks=lambda *_: self.mask)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        self.assertTrue(values)
        print(f'\npinned title PSNR average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(min(values), 30)
        # And it did move: the first and last frames' titles are in different places.
        grab = lambda at: subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(at), '-i', str(gpu_out), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True).stdout
        self.assertNotEqual(grab(0.1), grab(2.8))

    def test_film_grain_and_grade_match_ffmpeg(self):
        """Old film stock on the GPU: the channel mix exactly, grain of the same strength (both random, so not equal)."""
        from app.services.timeline_schema import OldFilm
        import numpy as np
        work = timeline(12)
        for clip in work.layers[0].items:
            clip.look = 'film'; clip.old_film = OldFilm(intensity=.22, grain=.35, scratches=0, dust=0, weave=0)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        ffmpeg_out, gpu_out = self.root / 'film-ffmpeg.mp4', self.root / 'film-gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, masks=lambda *_: self.mask)
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, masks=lambda *_: self.mask)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        values = [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)]
        print(f'\nfilm grain PSNR average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        def grain(path):   # how much each frame differs from the next where the picture is still: the grain's strength
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '7', '-i', str(path), '-frames:v', '2', '-vf', 'crop=200:200:100:100', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                                 capture_output=True, check=True).stdout
            a, b = np.frombuffer(raw, np.uint8).reshape(2, 200, 200).astype(float)
            return float(np.std(a - b))
        cpu, gpu = grain(ffmpeg_out), grain(gpu_out)
        print(f'grain: ffmpeg {cpu:.2f}, GPU {gpu:.2f}')
        self.assertGreater(gpu, cpu * .75); self.assertLess(gpu, cpu * 1.33)

    def test_scratches_dust_and_weave_on_the_gpu(self):
        from app.services.timeline_schema import OldFilm
        work = timeline(12)
        work.layers[0].items[0].old_film = OldFilm(intensity=.5, grain=.3, scratches=.4, dust=0, weave=0)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])  # Matched in tests/test_gpu_fx.py.


if __name__ == '__main__':
    unittest.main()


class WhipZoomAndFinish(MatchesFfmpeg):
    """The whip and cross-zoom transitions and the cinematic finish on the GPU, against the ffmpeg export frame by frame
    (AGENTS.md: every feature renders on the GPU). Grain is random in both, so it is compared by strength."""

    def compare(self, work, name):
        ffmpeg_out, gpu_out = self.root / f'{name}-ffmpeg.mp4', self.root / f'{name}-gpu.mp4'
        with mock.patch.dict(os.environ, {'KANAA_PARALLEL_EXPORT': '0', 'KANAA_GPU_RENDER': '0'}):
            render_timeline(work, self.facts.__getitem__, lambda _: None, ffmpeg_out, lambda _: None, masks=lambda *_: self.mask)
        gpu_render.render(work, self.facts.__getitem__, gpu_out, tool=self.tool, masks=lambda *_: self.mask)
        log = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(ffmpeg_out), '-i', str(gpu_out), '-lavfi', 'psnr=stats_file=-', '-f', 'null', '-'],
                             capture_output=True, text=True).stdout
        return [float(v) for v in re.findall(r'psnr_avg:([0-9.]+)', log)], ffmpeg_out, gpu_out

    def test_whip_and_cross_zoom_match_ffmpeg(self):
        from app.services.timeline_schema import Transition
        work = timeline(18)
        for clip, kind in zip(work.layers[0].items[1:], ('whip', 'cross-zoom')):
            clip.transition_in = Transition(kind=kind, duration=0.8)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'moves')
        cuts = [(clip.start - 0.4, clip.start + 0.4) for clip in work.layers[0].items[1:]]
        during = [v for n, v in enumerate(values) if any(a <= n / FPS <= b for a, b in cuts)]
        print(f'\nwhip/cross-zoom PSNR: average {sum(values) / len(values):.1f} dB, during the transitions {sum(during) / len(during):.1f} dB, worst {min(during):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        self.assertGreater(sum(during) / len(during), 26)  # Blur and resampling differ a little mid-move; the motion is the same.

    def test_finish_matches_ffmpeg(self):
        from app.services.timeline_schema import Finish
        work = timeline(12)
        work.finish = Finish(letterbox=True, grade=0.6, glow=0.4, vignette=0.45, grain=0)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'finish')
        print(f'\nfinish PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 33)

    def test_finish_grain_is_as_strong(self):
        import numpy as np
        from app.services.timeline_schema import Finish
        work = timeline(12)
        work.finish = Finish(grade=0, glow=0, vignette=0, grain=0.4)
        _, ffmpeg_out, gpu_out = self.compare(work, 'grain')
        def grain(path):
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', '7', '-i', str(path), '-frames:v', '2', '-vf', 'crop=200:200:100:100', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                                 capture_output=True, check=True).stdout
            a, b = np.frombuffer(raw, np.uint8).reshape(2, 200, 200).astype(float)
            return float(np.std(a - b))
        cpu, gpu = grain(ffmpeg_out), grain(gpu_out)
        print(f'finish grain: ffmpeg {cpu:.2f}, GPU {gpu:.2f}')
        self.assertGreater(gpu, cpu * .7); self.assertLess(gpu, cpu * 1.4)

    test_same_picture_and_faster = None  # Not again here.


class LyricParticles(WhipZoomAndFinish):
    """Particle-form, magic and write-on lyric entrances and exits drawn by the engine's own shaders (no per-frame
    pictures from NumPy), against the ffmpeg export, which draws them with particle_frames."""
    test_whip_and_cross_zoom_match_ffmpeg = test_finish_matches_ffmpeg = test_finish_grain_is_as_strong = None
    test_add_blend_matches_ffmpeg = test_colour_wheels_match_ffmpeg = test_film_grain_and_grade_match_ffmpeg = None
    test_a_title_placed_in_the_scene_follows_the_camera_as_ffmpeg_draws_it = test_scratches_dust_and_weave_stay_on_ffmpeg = None

    def test_particle_entrances_and_exits_match_ffmpeg(self):
        from app.services.timeline_schema import Animation
        work = timeline(25)
        moves = [('particle-form', 'magic-vanish'), ('magic-form', 'particle-form'), ('write-on', 'magic-vanish'), ('write-on', None)]
        self.assertEqual(len(work.layers[3].items), 4)
        for item, (enter, exit) in zip(work.layers[3].items, moves):
            item.enter = Animation(preset=enter, duration=.8)
            item.exit = Animation(preset=exit, duration=.6) if exit else None
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        with tempfile.TemporaryDirectory() as folder:
            made = gpu_render.plan(work, self.facts.__getitem__, Path(folder) / 'x.mp4', 8_000_000, folder=Path(folder))
            self.assertFalse(list(Path(folder).glob('*particle*')))  # Nothing drawn on the CPU.
            self.assertTrue(any(item.get('particles') for item in made['items']))
        values, *_ = self.compare(work, 'particles')
        print(f'\nparticle lyrics PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        # Mid-flight the GPU's sin() hash (as the preview's WebGL one) sends some cells from other places than NumPy's
        # float hash; the same effect, scattered differently. At rest both are the same picture.
        self.assertGreater(min(values), 18)
        self.assertGreater(sorted(values)[len(values) // 2], 35)


    def test_3d_titles_match_ffmpeg(self):
        from app.services.timeline_schema import Animation, TitleDepth as Depth
        from app.services import gpu_title, title3d
        work = timeline(25)
        items = work.layers[3].items
        items[0].enter = Animation(preset='rise-behind', duration=1.2)
        items[1].enter = Animation(preset='push-through', duration=1.0)
        items[2].depth = Depth(amount=.5)
        items[3].transform.tilt_x = 20
        items[3].glint = True
        for item in items[:4]:
            self.assertTrue(title3d.is_3d(item) and gpu_title.supported(item))
        with tempfile.TemporaryDirectory() as folder:
            made = gpu_render.plan(work, self.facts.__getitem__, Path(folder) / 'x.mp4', 8_000_000, folder=Path(folder))
            self.assertFalse(list(Path(folder).glob('*-frame*')))  # No title3d_render pictures.
        values, *_ = self.compare(work, 'titles3d')
        print(f'\n3D titles PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 33)
        self.assertGreater(min(values), 25)


    def test_caption_layers_match_ffmpeg(self):
        """A captions layer (libass, karaoke highlight, one caption moved to the top) on the GPU as the export draws it."""
        from app.services.timeline_schema import CaptionLayer
        work = timeline(12)
        words = lambda text: [{'s': i * .6, 'w': w} for i, w in enumerate(text.split())]
        layer = CaptionLayer.model_validate({'id': 'cap', 'kind': 'captions', 'style': 'band', 'items': [
            {'id': 'c1', 'start': 1, 'length': 4, 'words': words('வணக்கம் தமிழ் உலகம் இன்று')},
            {'id': 'c2', 'start': 6, 'length': 4, 'position': 'top', 'words': words('Rise with the morning light')}]})
        work.layers.append(layer)
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'captions')
        print(f'\ncaptions PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        self.assertGreater(min(values), 28)


    def test_diagram_matches_ffmpeg(self):
        """A diagram (boxes, arrows drawing on, data flowing) on the GPU as the export draws it."""
        import json
        from app.services.timeline_schema import Text
        from tests.diagram_sample import SAMPLE
        work = timeline(12)
        diagram = json.loads(json.dumps(SAMPLE))
        diagram.update(start=1, length=10)
        work.layers[3].items = [Text.model_validate(diagram)]
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'diagram')
        print(f'\ndiagram PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        self.assertGreater(min(values), 28)


    def test_code_matches_ffmpeg(self):
        """Code typed in with syntax colours, on the GPU as the export draws it."""
        import json
        from app.services.timeline_schema import Text
        from tests.test_code_graphics import SAMPLE
        work = timeline(12)
        code = json.loads(json.dumps(SAMPLE))
        code.update(start=1, length=9)
        work.layers[3].items = [Text.model_validate(code)]
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'code')
        print(f'\ncode PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 35)
        self.assertGreater(min(values), 28)


    def test_chalkboard_matches_ffmpeg(self):
        """A step list written on a chalkboard and a diagram drawn on one, on the GPU as the export draws them."""
        import json
        from app.services.timeline_schema import Text
        from tests.diagram_sample import SAMPLE
        from tests.test_board_graphics import STEPS
        work = timeline(14)
        board_steps = json.loads(json.dumps(STEPS)); board_steps.update(start=0.5, length=6)
        board_diagram = json.loads(json.dumps(SAMPLE)); board_diagram.update(start=7, length=6.5); board_diagram['graphic']['style'] = 'chalkboard'
        work.layers[3].items = [Text.model_validate(board_steps), Text.model_validate(board_diagram)]
        self.assertEqual(gpu_render.unsupported(work, self.facts.__getitem__), [])
        values, *_ = self.compare(work, 'board')
        print(f'\nchalkboard PSNR: average {sum(values) / len(values):.1f} dB, worst {min(values):.1f} dB')
        self.assertGreater(sum(values) / len(values), 33)
        self.assertGreater(min(values), 26)


class AStretch(MatchesFfmpeg):
    """A look at one moment on the GPU starts at its own first frame (when the timeline cannot be cut to it), and shows
    exactly what the whole render shows there."""
    test_same_picture_and_faster = None

    def test_a_stretch_matches_the_whole_render_there(self):
        import numpy as np
        work = timeline(12)
        whole, stretch = self.root / 'whole.mp4', self.root / 'stretch.mp4'
        gpu_render.render(work, self.facts.__getitem__, whole, tool=self.tool, masks=lambda *_: self.mask)
        gpu_render.render(work, self.facts.__getitem__, stretch, tool=self.tool, masks=lambda *_: self.mask, since=6.0, until=9.0)
        def frames(path):
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-vf', 'scale=320:180', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
            return np.frombuffer(raw, np.uint8).reshape(-1, 180, 320, 3).astype(float)
        a, b = frames(whole)[180:270], frames(stretch)
        self.assertEqual(len(b), 90)
        self.assertLess(float(np.abs(a - b).mean()), 1.5)


class StretchOnlyItsTitles(unittest.TestCase):
    def test_a_look_at_one_moment_prepares_only_the_titles_shown_then(self):
        work = timeline(30)
        facts = {1: MediaFacts(path=Path('/x/p1.png'), media_type='image', width=1920, height=1080), 2: MediaFacts(path=Path('/x/p2.png'), media_type='image', width=1920, height=1080),
                 3: MediaFacts(path=Path('/x/p3.png'), media_type='image', width=1280, height=720), 4: MediaFacts(path=Path('/x/v.mp4'), media_type='video', width=1280, height=720, duration=40, fps=30),
                 5: MediaFacts(path=Path('/x/logo.png'), media_type='image', width=400, height=400)}
        made = []
        with mock.patch.object(gpu_render, '_title', side_effect=lambda item, *rest: made.append(item.id) or {'kind': 'image', 'path': '', 'start': 0, 'frames': 1}):
            gpu_render.plan(work, facts.__getitem__, Path('/tmp/o.mp4'), 1, Path('/tmp'), since=10.5, until=12.5)
        shown = [item.id for layer in work.layers if layer.kind == 'text' for item in layer.items if item.start < 13 and item.start + item.length > 10]
        self.assertEqual(sorted(made), sorted(shown))
        self.assertLess(len(made), sum(len(layer.items) for layer in work.layers if layer.kind == 'text'))
