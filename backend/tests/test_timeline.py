"""Joining clips, frame rates, colour, sound, layers and the timeline API, in real exports."""
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from app.core.config import settings
from app.main import app
from app.services import asset_service, render_queue_service, stem_service, transcript_service
from app.services.asset_service import make_proxy
from app.services.job_service import JobCancelled, get_job
from app.services.media_probe import MediaFacts, probe_video
from app.services.timeline_schema import Timeline, Transform, value_at
from app.services.video_edit_service import resolve_audio_asset
from app.services.timeline_service import atempo_chain, property_expression, render_timeline, upgrade_edit_recipe
from app.services.video_service import _run_ffprobe
from tests.timeline_cases import FFMPEG, run, Clips, has_stream, probe_frames, _expression_to_python


class FrameRates(Clips):
    def test_every_project_frame_rate_exports_at_that_rate_with_the_same_timing(self):
        for fps in (24, 25, 30, 50, 60):
            data = {'format': {'width': 426, 'height': 240, 'fps': fps}, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [
                {'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 1},
                {'id': 'b', 'media_id': 3, 'start': 1, 'in': 0, 'out': 1, 'transition_in': {'kind': 'crossfade', 'duration': 0.4}}]}]}
            path = self.render(data, f'rate-{fps}.mp4')
            stream = self.video(path)
            self.assertEqual(stream['r_frame_rate'], f'{fps}/1', fps)
            self.assertEqual(self.frame_count(path), 2 * fps, fps)

    def test_short_clips_start_on_their_own_frame_without_drifting(self):
        # 0.36 s clips are 11 frames each at 30 fps, but their rounded starts are only 10-11 frames apart, so a clip
        # overlaps the last one by a frame now and then. Each must still start on round(start * fps), as the preview.
        colours = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255), (255, 0, 255), (255, 255, 255), (255, 128, 0)]
        items = []
        for number, colour in enumerate(colours):
            image = self.root / f'drift-{number}.png'
            Image.new('RGB', (320, 180), colour).save(image)
            self.facts[70 + number] = MediaFacts(path=image, media_type='image', width=320, height=180)
            items.append({'id': f'c{number}', 'media_id': 70 + number, 'start': round(number * 0.36, 6), 'in': 0, 'out': 0.36})
        data = {'format': {'width': 426, 'height': 240, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': items}]}
        path = self.render(data, 'drift.mp4')
        for number, colour in enumerate(colours):
            first = round(number * 0.36 * 30)
            got = self.frame(path, first, (426, 240))[120, 213]
            self.assertLess(np.abs(got - colour).max(), 40, f'clip {number + 1} shows on its own first frame {first}: {got}')
        self.assertEqual(self.frame_count(path), round(len(colours) * 0.36 * 30))

    def test_a_one_frame_gap_does_not_pull_later_clips_a_frame_early(self):
        colours = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
        for number, colour in enumerate(colours):
            image = self.root / f'gap-{number}.png'
            Image.new('RGB', (320, 180), colour).save(image)
            self.facts[80 + number] = MediaFacts(path=image, media_type='image', width=320, height=180)
        # Frames 0-29, then one empty frame (30), then 31-45 and 46-75.
        items = [{'id': 'a', 'media_id': 80, 'start': 0, 'in': 0, 'out': 1.0}, {'id': 'b', 'media_id': 81, 'start': 31 / 30, 'in': 0, 'out': 0.5},
                 {'id': 'c', 'media_id': 82, 'start': 46 / 30, 'in': 0, 'out': 1.0}]
        path = self.render({'format': {'width': 426, 'height': 240, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': items}]}, 'gap.mp4')
        for number, want in ((30, (0, 0, 0)), (31, colours[1]), (45, colours[1]), (46, colours[2])):
            got = self.frame(path, number, (426, 240))[120, 213]
            self.assertLess(np.abs(got - want).max(), 40, f'frame {number}: {got}')
        self.assertEqual(self.frame_count(path), 76)

    def test_a_clip_after_a_chain_of_transitions_keeps_its_own_frames(self):
        # As in கற்கண்டு at 107 s, in a slice: a cross blur, then a crossfade into a beat-pulsing clip. The crossfade's
        # offset (in seconds, six places) could land just after its frame, so the clip and its beats came a frame late.
        rng = np.random.default_rng(5)
        detail = self.root / 'chain-detail.png'
        Image.fromarray(np.kron(rng.integers(0, 255, (24, 36, 3)), np.ones((20, 20, 1))).astype(np.uint8)).save(detail)
        self.facts[85] = MediaFacts(path=detail, media_type='image', width=720, height=480)
        starts = [0, 3.9617, 8.7687, 13.5977, 15.9617, 18.4047, 24.2367, 31.3097]
        kinds = [None, 'cross-blur', 'cross-blur', 'cross-blur', None, 'cross-blur', 'crossfade']
        items = [{'id': f'k{n}', 'media_id': 6 if n < 6 else 85, 'start': start, 'in': 0, 'out': round(starts[n + 1] - start, 4),
                  **({'transition_in': {'kind': kinds[n], 'duration': 0.8}} if kinds[n] else {}),
                  **({'beat_pulse': {'strength': 0.6, 'size': 0.04, 'bpm': 120, 'offset': 0}} if n == 6 else {})} for n, start in enumerate(starts[:-1])]
        path = self.render({'format': {'width': 426, 'height': 240, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': items}]}, 'chain.mp4')
        first = math.floor(24.2367 * 30 + 0.5)  # The pulsing clip's own first frame (727); a beat each 15 frames.
        for beat in (first + 30, first + 45):
            before, on = self.frame(path, beat - 1, (426, 240)), self.frame(path, beat, (426, 240))
            after = self.frame(path, beat + 1, (426, 240))
            self.assertGreater(np.abs(on - before).mean(), 3 * np.abs(after - on).mean(), f'the beat jumps in on frame {beat}, not later')

    def test_clips_that_meet_in_seconds_meet_in_frames_and_keep_their_transition(self):
        # As in கற்கண்டு: 32.885 + 10.693 = 43.578 s, but round(10.693 s) is 321 frames from frame 987, one past 43.578's
        # frame 1307. The clips still meet, so there is no black frame and the cross-blur between them is kept.
        from app.services.gpu_render import _halves
        from app.services.timeline_schema import Timeline, clip_frames
        first = {'id': 'a', 'media_id': 6, 'start': 32.885, 'in': 0, 'out': 10.693}
        second = {'id': 'b', 'media_id': 6, 'start': 43.578, 'in': 0, 'out': 10.692, 'transition_in': {'kind': 'cross-blur', 'duration': 0.8}}
        clips = Timeline.model_validate({'format': {'width': 426, 'height': 240, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [first, second]}]}).layers[0].items
        (start_a, frames_a), (start_b, _) = clip_frames(clips[0], 30), clip_frames(clips[1], 30)
        self.assertEqual((start_a, start_a + frames_a, start_b), (987, 1307, 1307))
        self.assertEqual(_halves(clips, 30), [0, 12], 'the GPU engine keeps the transition')
        # Halves round up, as Math.round in the preview: 1.75 s at 30 fps is frame 53, not Python's 52.
        self.assertEqual(clip_frames(clips[0].model_copy(update={'start': 1.75}), 30)[0], 53)
        # As in தமிழும் நானும்: the sum is a hair under 23.85 s, which is halfway between two frames.
        before, after = clips[0].model_copy(update={'start': 20.825, 'out': 3.025}), clips[1].model_copy(update={'start': 23.85, 'out': 11.25})
        self.assertLess(before.start + before.length, 23.85)
        self.assertEqual(sum(clip_frames(before, 30)), clip_frames(after, 30)[0])
        self.assertEqual(_halves([before, after], 30), [0, 12])


class Join(Clips):
    FORMAT = {'width': 1280, 'height': 720, 'fps': 30}

    def clip(self, media_id, start, **extra):
        return {'id': f'c{media_id}-{start}', 'media_id': media_id, 'start': start, 'in': 0.5, 'out': 1.5, **extra}

    def test_mixed_sources_join_in_order_with_their_own_sound(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [self.clip(media, index) for index, media in enumerate((1, 2, 3, 4, 5))]}]}
        output = self.render(data)
        video = self.video(output)
        self.assertEqual((video['width'], video['height'], video['pix_fmt'], video['color_space'], video['color_transfer']), (1280, 720, 'yuv420p', 'bt709', 'bt709'))
        self.assertEqual(self.frame_count(output), 150)
        center = lambda number: self.frame(output, number)[340:380, 620:660].mean(axis=(0, 1))
        self.assertGreater(center(15)[0], 200)  # red
        self.assertGreater(center(45)[1], 100)  # green
        self.assertGreater(center(75)[2], 200)  # blue
        self.assertGreater(center(105)[0], 200); self.assertGreater(center(105)[1], 200)  # yellow
        self.assertLess(np.ptp(center(135)), 25)  # HDR gray stays neutral
        # Cuts land on the exact frame.
        self.assertGreater(center(29)[0], 200)
        self.assertGreater(center(30)[1], 100); self.assertLess(center(30)[0], 60)
        # The rotated phone clip stays upright and fits inside the frame, with black beside it.
        rotated = self.frame(output, 45)
        self.assertLess(rotated[360, 100].max(), 30)
        self.assertGreater(rotated[100:620, 640, 1].min(), 80)
        # Each clip keeps its own sound; the silent clip stays silent.
        self.assertAlmostEqual(self.tone(output, 0.2, 0.6)[0], 300, delta=10)
        self.assertAlmostEqual(self.tone(output, 1.2, 0.6)[0], 600, delta=10)
        self.assertLess(self.tone(output, 2.2, 0.6)[1], 0.001)
        self.assertAlmostEqual(self.tone(output, 3.2, 0.6)[0], 900, delta=10)

    def test_sound_changes_on_the_cut(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [self.clip(1, 0), self.clip(2, 1)]}]}
        output = self.render(data)
        self.assertAlmostEqual(self.tone(output, 0.9, 0.09)[0], 300, delta=30)
        self.assertAlmostEqual(self.tone(output, 1.01, 0.09)[0], 600, delta=30)

    def test_gaps_are_black_and_photos_work(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [self.clip(1, 0), {'id': 'p', 'media_id': 6, 'start': 2, 'in': 0, 'out': 1}]}]}
        output = self.render(data)
        self.assertEqual(self.frame_count(output), 90)
        self.assertLess(self.frame(output, 45).max(), 25)
        self.assertGreater(self.frame(output, 75)[360, 640, 0], 200)

    def test_speed_changes_length_and_keeps_pitch(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2, 'speed': 2}]}]}
        output = self.render(data)
        self.assertEqual(self.frame_count(output), 30)
        self.assertAlmostEqual(float(_run_ffprobe(output)['format']['duration']), 1, delta=0.08)
        self.assertAlmostEqual(self.tone(output, 0.2, 0.6)[0], 300, delta=10)

    def test_muted_clip_and_hidden_layer(self):
        data = {'format': self.FORMAT, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [self.clip(1, 0, muted=True)]},
            {'id': 'top', 'kind': 'video', 'hidden': True, 'items': [self.clip(3, 0)]}]}
        output = self.render(data)
        self.assertFalse(any(s['codec_type'] == 'audio' for s in _run_ffprobe(output)['streams']))
        self.assertGreater(self.frame(output, 15)[360, 640, 0], 200)

    def test_inactive_clip_stays_timed_but_is_absent_with_its_sound(self):
        data = {'format': self.FORMAT, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [self.clip(1, 0, muted=True)]},
            {'id': 'angle', 'kind': 'video', 'items': [{**self.clip(2, 0), 'enabled': False}]}]}
        output = self.render(data)
        self.assertEqual(self.frame_count(output), 30)
        self.assertGreater(self.frame(output, 15)[360, 640, 0], 200)
        self.assertFalse(any(stream['codec_type'] == 'audio' for stream in _run_ffprobe(output)['streams']))

    def test_keyframed_layer_lands_where_the_shared_math_says(self):
        transform = {'x': 0.2, 'y': 0.5, 'scale': 0.25, 'keyframes': {'x': [{'t': 0, 'v': 0.2, 'ease': 'easeInOut'}, {'t': 1.8, 'v': 0.8}]}}
        data = {'format': self.FORMAT, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'b', 'media_id': 3, 'start': 0, 'in': 0, 'out': 2}]},
            {'id': 'top', 'kind': 'video', 'items': [{'id': 'm', 'media_id': 1, 'start': 0.2, 'in': 0, 'out': 2, 'transform': transform}]}]}
        output = self.render(data)
        expected = Transform.model_validate(transform)
        for t in (0.5, 1.0, 1.5):
            image = self.frame(output, round(t * 30))
            mask = (image[..., 0] > 180) & (image[..., 1] < 80) & (image[..., 2] < 80)
            found = (np.where(mask.any(axis=0))[0][[0, -1]].sum()) / 2
            self.assertAlmostEqual(found, 1280 * value_at(expected, 'x', t - 0.2), delta=2.5)

    def test_tamil_text_is_shaped_and_timed(self):
        data = {'format': self.FORMAT, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [self.clip(3, 0)]},
            {'id': 'text', 'kind': 'text', 'items': [{'id': 't', 'start': 0.2, 'length': 0.4, 'text': 'கொஞ்சம் தமிழ்', 'style': 'band', 'position': 'center', 'size': 28}]}]}
        output = self.render(data)
        white = lambda number: int((self.frame(output, number)[250:470].min(axis=2) > 200).sum())
        self.assertLess(white(2), 50)
        self.assertGreater(white(12), 1000)
        self.assertLess(white(25), 50)

    def test_song_layer_fades_and_mixes(self):
        song = self.root / 'song.wav'
        run('-f', 'lavfi', '-i', 'sine=frequency=1200:sample_rate=48000', '-t', '3', str(song))
        data = {'format': self.FORMAT, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [self.clip(3, 0), self.clip(3, 1)]},
            {'id': 'a', 'kind': 'audio', 'items': [{'id': 's', 'asset_id': 'a' * 32, 'start': 0, 'in': 0, 'out': 2, 'fade_out': 1}]}]}
        timeline = Timeline.model_validate(data)
        target = self.out / 'mix.mp4'
        render_timeline(timeline, self.facts.__getitem__, lambda _: song, target, lambda _: None)
        self.assertAlmostEqual(self.tone(target, 0.2, 0.5)[0], 1200, delta=10)
        self.assertLess(self.tone(target, 1.8, 0.15)[1], self.tone(target, 0.2, 0.5)[1] * 0.5)

    def test_cancel_stops_and_leaves_nothing(self):
        data = {'format': {'width': 1920, 'height': 1080, 'fps': 60}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': f'c{i}', 'media_id': 1, 'start': i * 2, 'in': 0, 'out': 2} for i in range(30)]}]}
        cancel = threading.Event()
        threading.Timer(0.4, cancel.set).start()
        with self.assertRaises(JobCancelled):
            self.render(data, should_cancel=cancel.is_set)
        self.assertFalse(list(self.out.iterdir()))


class Color(Clips):
    GREEN = (0, 192, 0)

    def tagged_clip(self, matrix):
        path = self.out / f'{matrix}.mp4'
        run('-f', 'lavfi', '-i', f'color=c=0x00C000:s=1280x720:r=30:d=1,scale=out_color_matrix={matrix}:out_range=tv,format=yuv420p',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-colorspace', matrix, str(path))
        return probe_video(path)

    def assert_color(self, frame, expected):
        for measured, wanted in zip(frame[frame.shape[0] // 2, frame.shape[1] // 2], expected):
            self.assertAlmostEqual(int(measured), wanted, delta=6)

    def exported(self, media_id, name):
        return self.render({'format': {'width': 1280, 'height': 720, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
            {'id': 'c', 'media_id': media_id, 'start': 0, 'in': 0, 'out': 1}]}]}, f'{name}.mp4')

    def test_export_keeps_sd_and_hd_colors(self):
        for matrix in ('bt470bg', 'bt709'):
            with self.subTest(matrix=matrix):
                self.facts[20] = self.tagged_clip(matrix)
                self.assert_color(self.frame(self.exported(20, f'export-{matrix}'), 5), self.GREEN)

    def test_export_keeps_image_color(self):
        self.assert_color(self.frame(self.exported(6, 'image'), 5), (255, 0, 255))

    def test_export_applies_a_project_lut_at_its_strength(self):
        # An inverting LUT, in a file name with a space and an apostrophe, as LUT packs have.
        from unittest.mock import patch
        from app.services import lut_service
        pack = self.out / 'pack'; pack.mkdir()
        rows = [f'{1 - r} {1 - g} {1 - b}' for b in (0, 1) for g in (0, 1) for r in (0, 1)]
        (pack / "Night's Film 01.CUBE").write_text('TITLE "Invert"\nLUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n' + '\n'.join(rows) + '\n')
        with patch.object(lut_service, 'SOURCE', pack):
            lut = lut_service.library()[0]['id']
            for amount, expected in ((1, (0, 255, 0)), (0.5, (128, 128, 128))):
                with self.subTest(amount=amount):
                    data = {'format': {'width': 1280, 'height': 720, 'fps': 30}, 'lut': lut, 'lut_amount': amount, 'layers': [{'id': 'main', 'kind': 'video', 'items': [
                        {'id': 'c', 'media_id': 6, 'start': 0, 'in': 0, 'out': 1}]}]}
                    self.assert_color(self.frame(self.render(data, f'lut-{amount}.mp4'), 5), expected)

    def test_proxy_keeps_sd_and_hd_colors(self):
        for matrix in ('bt470bg', 'bt709'):
            with self.subTest(matrix=matrix):
                target = self.out / f'proxy-{matrix}.mp4'
                make_proxy(self.tagged_clip(matrix), target, lambda: False)
                self.assert_color(self.frame(target, 5), self.GREEN)


class Sounds(Clips):
    """Each test measures the exported file, not the graph."""
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.song = cls.root / 'song.wav'
        run('-f', 'lavfi', '-i', 'sine=f=1200:d=6', '-af', 'volume=0.5', str(cls.song))

    def timeline(self, sounds, clips=None, **extra):
        clips = clips or [{'id': 'c', 'media_id': 3, 'start': 0, 'in': 0, 'out': 2, 'muted': True}]
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': clips}, {'id': 'a', 'kind': 'audio', 'items': sounds}], **extra}

    def render_song(self, data, name='out.mp4'):
        target = self.out / name
        render_timeline(Timeline.model_validate(data), self.facts.__getitem__, lambda _: self.song, target, lambda _: None)
        return target

    def test_detached_sound_moves_independently_of_its_clip(self):
        # Clip 1 is red, with a 300 Hz tone. Its sound now plays a full second late.
        target = self.render({'format': self.FORMAT, 'layers': [
            {'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2, 'muted': True}]},
            {'id': 'a', 'kind': 'audio', 'items': [{'id': 's', 'media_id': 1, 'start': 1, 'in': 0, 'out': 1}]}]})
        self.assertLess(self.tone(target, 0.2, 0.6)[1], 0.001)
        self.assertAlmostEqual(self.tone(target, 1.2, 0.6)[0], 300, delta=10)

    def test_sound_speed_changes_pitch_free_length(self):
        target = self.render_song(self.timeline([{'id': 's', 'asset_id': 'a' * 32, 'start': 0, 'in': 0, 'out': 2, 'speed': 2}]))
        self.assertAlmostEqual(self.tone(target, 0.2, 0.6)[0], 1200, delta=15)
        self.assertLess(self.tone(target, 1.2, 0.6)[1], 0.001)

    def test_fades_follow_the_item(self):
        target = self.render_song(self.timeline([{'id': 's', 'asset_id': 'a' * 32, 'start': 0, 'in': 0, 'out': 2, 'fade_in': 1, 'fade_out': 0.5}]))
        start, middle, end = (self.tone(target, at, 0.1)[1] for at in (0.05, 1.2, 1.85))
        self.assertLess(start, middle * 0.25)
        self.assertLess(end, middle * 0.5)

    def test_overlong_fades_share_the_length(self):
        target = self.render_song(self.timeline([{'id': 's', 'asset_id': 'a' * 32, 'start': 0, 'in': 0, 'out': 2, 'fade_in': 5, 'fade_out': 5}]))
        self.assertGreater(self.tone(target, 0.95, 0.1)[1], 0.03)

    def test_clip_fade_out(self):
        target = self.render({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2, 'fade_out': 1}]}]})
        self.assertLess(self.tone(target, 1.85, 0.1)[1], self.tone(target, 0.3, 0.3)[1] * 0.4)

    def test_muted_sound_and_muted_layer_are_silent(self):
        sound = {'id': 's', 'asset_id': 'a' * 32, 'start': 0, 'in': 0, 'out': 2, 'muted': True}
        self.assertFalse(has_stream(self.render_song(self.timeline([sound]), 'a.mp4'), 'audio'))
        data = self.timeline([{**sound, 'muted': False}])
        data['layers'][1]['muted'] = True
        self.assertFalse(has_stream(self.render_song(data, 'b.mp4'), 'audio'))

    def test_music_dips_under_other_sound(self):
        # Clip 1 has a tone for its 2 seconds; the music then runs on alone.
        data = self.timeline([{'id': 's', 'asset_id': 'a' * 32, 'start': 0, 'in': 0, 'out': 4, 'duck': True}],
                             [{'id': 'c', 'media_id': 1, 'start': 0, 'in': 0, 'out': 2}, {'id': 'd', 'media_id': 3, 'start': 2, 'in': 0, 'out': 2, 'muted': True}])
        target = self.render_song(data)
        under = self.band(target, 1200, 0.5, 1.2)
        alone = self.band(target, 1200, 3.0, 0.8)
        self.assertLess(under, alone * 0.6)
        self.assertGreater(under, alone * 0.05)

    def test_loudness_is_normalized_without_changing_length(self):
        data = self.timeline([{'id': 's', 'asset_id': 'a' * 32, 'start': 0, 'in': 0, 'out': 4, 'volume': 0.1}],
                             [{'id': 'c', 'media_id': 3, 'start': 0, 'in': 0, 'out': 4, 'muted': True}], normalize_audio=True)
        target = self.render_song(data)
        measured = subprocess.run([FFMPEG, '-hide_banner', '-i', str(target), '-af', 'ebur128=framelog=quiet', '-f', 'null', '-'], capture_output=True, text=True, timeout=60)
        loudness = float(re.findall(r'I:\s+(-?[\d.]+) LUFS', measured.stderr)[-1])
        self.assertAlmostEqual(loudness, -14, delta=1.5)
        self.assertAlmostEqual(probe_video(target).duration, 4, delta=0.05)

    def band(self, path, frequency, start, seconds):
        data = subprocess.run([FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, check=True, timeout=60)
        samples = np.frombuffer(data.stdout, dtype=np.float32)[round(start * 16000):round((start + seconds) * 16000)]
        phase = np.exp(-2j * np.pi * frequency * np.arange(len(samples)) / 16000)
        return float(abs((samples * phase).mean()) * 2)


class Stems(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.patch = patch.object(settings, 'data_dir', self.root)
        self.patch.start()
        self.source = self.root / 'song.wav'
        run('-f', 'lavfi', '-i', 'sine=f=440:d=1', str(self.source))

    def tearDown(self):
        self.patch.stop()
        self.folder.cleanup()

    def fake_demucs(self, calls):
        def fake(source, output, device, on_progress, should_cancel):
            calls.append(device)
            if device == 'mps':
                return 1, 'mps refused'
            folder = output / 'htdemucs' / 'song'
            folder.mkdir(parents=True)
            for name in stem_service.STEM_FILES.values():
                (folder / name).write_bytes(b'stem')
            return 0, ''
        return fake

    def test_reports_a_plain_message_when_not_installed(self):
        with patch.object(stem_service, 'stems_available', return_value=False), self.assertRaisesRegex(ValueError, 'install-stems'):
            stem_service.separate(self.source, lambda _: None, lambda: False)

    def test_falls_back_to_cpu_and_keeps_the_result(self):
        calls = []
        with patch.object(stem_service, 'stems_available', return_value=True), patch.object(stem_service, 'run_demucs', self.fake_demucs(calls)):
            first = stem_service.separate(self.source, lambda _: None, lambda: False)
            second = stem_service.separate(self.source, lambda _: None, lambda: False)
        self.assertEqual(calls, ['mps', 'cpu'])
        self.assertEqual(first, second)
        self.assertTrue(resolve_audio_asset(first['music']).is_file())
        self.assertFalse(list(self.root.glob('.stems-*')))


class Retention(unittest.TestCase):
    def test_old_song_stays_while_an_edit_project_uses_it(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(settings, 'data_dir', Path(folder)):
            songs = Path(folder) / 'video_audio'
            songs.mkdir()
            kept, unused = songs / ('a' * 32), songs / ('b' * 32)
            for song in (kept, unused):
                song.write_bytes(b'x')
                os.utime(song, (1, 1))
            class Rows:
                def execute(self, sql, *_):
                    return self
                def fetchall(self):
                    return [{'recipe': json.dumps({'layers': [{'items': [{'asset_id': 'a' * 32}]}]})}]
                def commit(self):
                    pass
                def __enter__(self):
                    return self
                def __exit__(self, *_):
                    return False
            with patch.object(render_queue_service, 'get_connection', Rows):
                render_queue_service.recover_after_restart()
            self.assertTrue(kept.exists())
            self.assertFalse(unused.exists())


class Layers(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name, color in (('under', (200, 100, 50)), ('top', (60, 180, 220))):
            path = cls.root / f'{name}.png'
            Image.new('RGB', (640, 360), color).save(path)
            cls.facts[20 if name == 'under' else 21] = MediaFacts(path=path, media_type='image', width=640, height=360)

    def stack(self, **top):
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 20, 'start': 0, 'in': 0, 'out': 1}]},
                                                  {'id': 'up', 'kind': 'video', **top, 'items': [{'id': 'b', 'media_id': 21, 'start': 0, 'in': 0, 'out': 1, 'transform': {'scale': 0.5}}]}]}

    def test_blend_modes_follow_their_formulas(self):
        b, s = np.array([200, 100, 50]) / 255, np.array([60, 180, 220]) / 255
        wanted = {'multiply': b * s, 'screen': 1 - (1 - b) * (1 - s), 'overlay': np.where(b < 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s)), 'darken': np.minimum(b, s), 'lighten': np.maximum(b, s)}
        for mode, color in wanted.items():
            with self.subTest(mode=mode):
                frame = self.frame(self.render(self.stack(blend=mode), f'{mode}.mp4'), 5, (640, 360))
                for got, want in zip(frame[180, 320], color * 255):
                    self.assertAlmostEqual(int(got), float(want), delta=6)
                for got, want in zip(frame[20, 20], (200, 100, 50)):  # Outside the layer's shape, nothing changes.
                    self.assertAlmostEqual(int(got), want, delta=6)

    def test_hidden_layer_is_absent_with_its_sound(self):
        data = self.stack(hidden=True)
        data['layers'][1]['items'] = [{'id': 'b', 'media_id': 1, 'start': 0, 'in': 0, 'out': 1}]
        target = self.render(data)
        for got, want in zip(self.frame(target, 5, (640, 360))[180, 320], (200, 100, 50)):
            self.assertAlmostEqual(int(got), want, delta=6)
        self.assertFalse(has_stream(target, 'audio'))

    def test_layer_order_decides_what_is_in_front(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 20, 'start': 0, 'in': 0, 'out': 1}]},
                                                  {'id': 'one', 'kind': 'video', 'items': [{'id': 'b', 'media_id': 21, 'start': 0, 'in': 0, 'out': 1, 'transform': {'scale': 0.5}}]},
                                                  {'id': 'two', 'kind': 'video', 'items': [{'id': 'c', 'media_id': 20, 'start': 0, 'in': 0, 'out': 1, 'transform': {'scale': 0.25}}]}]}
        self.assertLess(self.frame(self.render(data), 5, (640, 360))[180, 320, 2], 90)

    def test_six_layers_export_at_the_limit(self):
        layers = [{'id': f'l{n}', 'kind': 'video', 'blend': 'screen' if n == 3 else 'normal', 'items': [{'id': f'c{n}', 'media_id': 1 + n % 3, 'start': 0, 'in': 0, 'out': 1, 'transform': {'scale': 1 - n * 0.1}}]} for n in range(6)]
        self.assertEqual(probe_frames(self.render({'format': self.FORMAT, 'layers': layers})), 30)

    def test_a_ninth_layer_is_refused_in_plain_words(self):
        layers = [{'id': f'l{n}', 'kind': 'video', 'items': []} for n in range(9)]
        with self.assertRaisesRegex(ValidationError, 'up to 8 video layers'):
            Timeline.model_validate({'layers': layers})

    def test_draft_is_the_same_length(self):
        data = self.stack()
        final, draft = self.out / 'final.mp4', self.out / 'draft.mp4'
        render_timeline(Timeline.model_validate(data), self.facts.__getitem__, lambda asset: self.root / asset, final, lambda _: None)
        render_timeline(Timeline.model_validate(data), self.facts.__getitem__, lambda asset: self.root / asset, draft, lambda _: None, draft=True)
        self.assertEqual(probe_frames(final), probe_frames(draft))


class Rules(unittest.TestCase):
    def test_overlapping_items_are_refused(self):
        with self.assertRaisesRegex(ValidationError, 'overlap'):
            Timeline.model_validate({'layers': [{'id': 'm', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 1, 'start': 0, 'out': 3}, {'id': 'b', 'media_id': 1, 'start': 2, 'out': 3}]}]})

    def test_layer_limit_and_unique_ids(self):
        with self.assertRaisesRegex(ValidationError, 'video layers'):
            Timeline.model_validate({'layers': [{'id': str(i), 'kind': 'video'} for i in range(9)]})
        with self.assertRaisesRegex(ValidationError, 'own id'):
            Timeline.model_validate({'layers': [{'id': 'a', 'kind': 'video'}, {'id': 'a', 'kind': 'audio'}]})

    def test_expression_matches_reference_math(self):
        fixture = json.loads((Path(__file__).parents[2] / 'timeline/fixtures/keyframes.json').read_text())
        transform = Transform.model_validate(fixture['transform'])
        expression = property_expression(transform, 'x')
        python = expression.replace('pow', 'POW')
        functions = {'POW': pow, 'lt': lambda a, b: a < b, 'lte': lambda a, b: a <= b}
        python = _expression_to_python(python)
        for t in fixture['samples']:
            self.assertAlmostEqual(eval(python, {**functions, 't': t}), value_at(transform, 'x', t), places=9)

    def test_expression_with_many_keys_stays_shallow_and_exact(self):
        rng = np.random.default_rng(7)
        times = np.cumsum(rng.uniform(0.01, 0.06, 900)).round(4)
        keys = [{'t': float(t), 'v': float(v), 'ease': ease} for t, v, ease in zip(times, rng.uniform(-0.2, 1.2, 900).round(5), rng.choice(['linear', 'easeOut', 'easeInOut'], 900))]
        transform = Transform.model_validate({'keyframes': {'x': keys}})
        expression = property_expression(transform, 'x')
        depth = deepest = 0
        for character in expression:
            depth += {'(': 1, ')': -1}.get(character, 0)
            deepest = max(deepest, depth)
        self.assertLess(deepest, 60, 'ffmpeg stops parsing at about a hundred nested levels')
        python = _expression_to_python(expression.replace('pow', 'POW'))
        functions = {'POW': pow, 'lt': lambda a, b: a < b, 'lte': lambda a, b: a <= b}
        samples = [0, float(times[0]), float(times[-1]), float(times[-1]) + 1, *map(float, times[::37]), *rng.uniform(0, float(times[-1]) + 0.5, 300)]
        for t in samples:
            self.assertAlmostEqual(eval(python, {**functions, 't': t}), value_at(transform, 'x', t), places=9)

    def test_atempo_stays_in_range(self):
        self.assertEqual(atempo_chain(1), [])
        self.assertEqual(atempo_chain(4), ['atempo=2.0', 'atempo=2.0'])
        self.assertEqual(atempo_chain(0.25), ['atempo=0.5', 'atempo=0.5'])

    def test_old_recipes_upgrade(self):
        old = {'version': 1, 'clips': [{'photo_id': 7, 'in': 1.5, 'out': None}], 'settings': {'rotation': 90, 'brightness': 1.2, 'mute': True, 'volume': 0.5}}
        upgraded = Timeline.model_validate(upgrade_edit_recipe(old, 7, 10, 1920, 1080))
        clip = upgraded.layers[0].items[0]
        self.assertEqual((clip.media_id, clip.in_, clip.out, clip.muted, clip.adjust.rotation, clip.adjust.brightness), (7, 1.5, 10, True, 90, 1.2))
        self.assertEqual((upgraded.format.width, upgraded.format.height), (1080, 1920))
        self.assertEqual(upgrade_edit_recipe({'version': 2, 'layers': []}, 1, 1, 1, 1), {'version': 2, 'layers': []})
        self.assertEqual(Timeline.model_validate(upgrade_edit_recipe(None, 3, 5, 1921, 1081)).format.width, 1920)


class Assets(Clips):
    def setUp(self):
        super().setUp()
        self.patches = [patch.object(settings, 'data_dir', self.out)]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        super().tearDown()

    def wait(self, job_id):
        for _ in range(600):
            job = get_job(job_id)
            if job and job['done']:
                return job
            time.sleep(0.05)
        self.fail('job did not finish')

    def prepared(self, name):
        path = self.root / f'{name}.mp4'
        first = asset_service.request_assets(path, name)
        self.assertEqual(first['status'], 'preparing')
        job = self.wait(first['job_id'])
        self.assertEqual(job['status'], 'done', job.get('error'))
        return path, asset_service.request_assets(path, name)

    def test_proxy_filmstrip_and_peaks(self):
        path, ready = self.prepared('red')
        self.assertEqual(ready['status'], 'ready')
        folder = asset_service.folder_for(ready['key'])
        proxy = self.video(folder / 'proxy.mp4')
        self.assertEqual((proxy['codec_name'], proxy['height'], proxy['color_space']), ('h264', 720, 'bt709'))
        self.assertAlmostEqual(float(_run_ffprobe(folder / 'proxy.mp4')['format']['duration']), 2.2, delta=0.1)
        with Image.open(folder / 'filmstrip.jpg') as sprite:
            self.assertEqual(sprite.size, (ready['filmstrip']['tiles'] * ready['filmstrip']['tile_width'], 90))
        peaks = json.loads((folder / 'peaks.json').read_text())
        self.assertEqual(peaks['peaks_per_second'], 20)
        self.assertAlmostEqual(len(peaks['peaks']), 44, delta=2)
        self.assertGreater(max(peaks['peaks']), 10)

    def test_rotated_hdr_and_silent_clips_prepare(self):
        _, green = self.prepared('green')
        proxy = self.video(asset_service.folder_for(green['key']) / 'proxy.mp4')
        self.assertLess(int(proxy.get('width')) if not proxy.get('side_data_list') else 0, 1280)
        _, hdr = self.prepared('hdr')
        proxy = self.video(asset_service.folder_for(hdr['key']) / 'proxy.mp4')
        self.assertEqual((proxy['pix_fmt'], proxy['color_transfer']), ('yuv420p', 'bt709'))
        self.assertEqual(json.loads((asset_service.folder_for(hdr['key']) / 'peaks.json').read_text())['peaks'], [])

    def test_a_second_request_joins_the_running_job(self):
        release = threading.Event()
        blocker = render_queue_service.enqueue_render('test', 'hold', lambda _: release.wait(10) and {})
        path = self.root / 'blue.mp4'
        first = asset_service.request_assets(path, 'blue')
        second = asset_service.request_assets(path, 'blue')
        self.assertEqual(first['job_id'], second['job_id'])
        release.set()
        self.wait(blocker)
        self.wait(first['job_id'])

    def test_exports_run_before_background_preparation(self):
        release = threading.Event()
        order = []
        blocker = render_queue_service.enqueue_render('test', 'hold', lambda _: release.wait(10) and {})
        low = render_queue_service.enqueue_render('test', 'low', lambda _: order.append('low') or {}, priority=render_queue_service.BACKGROUND_PRIORITY)
        high = render_queue_service.enqueue_render('test', 'high', lambda _: order.append('high') or {})
        release.set()
        self.wait(blocker); self.wait(low); self.wait(high)
        self.assertEqual(order, ['high', 'low'])

    def test_cache_drops_least_recently_used_first(self):
        import os
        for index, name in enumerate(('old', 'new')):
            folder = asset_service.folder_for(name)
            folder.mkdir(parents=True)
            (folder / 'proxy.mp4').write_bytes(b'x' * 1000)
            os.utime(folder, (1000 + index, 1000 + index))
        asset_service.prune_cache(limit=1500)
        self.assertFalse(asset_service.folder_for('old').exists())
        self.assertTrue(asset_service.folder_for('new').exists())


class Transcripts(unittest.TestCase):
    def test_words_are_trimmed_and_always_move_forward(self):
        words = [{'word': ' Hello', 'start': 0.0, 'end': 0.4}, {'word': ' ', 'start': 0.4, 'end': 0.5}, {'word': 'there', 'start': 0.3, 'end': 0.8}, {'word': 'lost', 'start': 0.9, 'end': 0.9}]
        self.assertEqual(transcript_service.clean_words(words), [{'w': 'Hello', 's': 0.0, 'e': 0.4}, {'w': 'there', 's': 0.4, 'e': 0.8}])


class Api(Clips):
    def add_video(self):
        with open(self.root / 'red.mp4', 'rb') as file:
            return self.client.post('/api/media', files={'file': ('talk.mp4', file.read())}).json()

    def test_transcript_is_saved_and_kept_per_language(self):
        media = self.add_video()
        self.assertIsNone(self.client.get(f"/api/photos/{media['id']}/words?language=ta").json()['words'])
        target = transcript_service.transcript_file(Path(media['absolute_path']), 'ta')
        # A full suite prunes the cache in other tests; a prune can evict this fresh folder between the write and the
        # read, so rewrite and re-check a few times instead of racing it.
        words = None
        for attempt in range(5):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps([{'w': 'வணக்கம்', 's': 0, 'e': 0.5}]), encoding='utf-8')
            found = self.client.get(f"/api/photos/{media['id']}/words?language=ta").json()['words']
            if found:
                words = found
                break
            time.sleep(0.2)
        self.assertEqual(words[0]['w'], 'வணக்கம்')
        self.assertIsNone(self.client.get(f"/api/photos/{media['id']}/words?language=en").json()['words'])

    def test_transcripts_refuse_photos_and_unknown_languages(self):
        media = self.add_media()
        self.assertEqual(self.client.get(f"/api/photos/{media['id']}/words").status_code, 400)
        video = self.add_video()
        self.assertEqual(self.client.post(f"/api/photos/{video['id']}/words?language=xx").status_code, 400)

    def add_media(self, name='clip.png'):
        picture = io.BytesIO()
        Image.new('RGB', (64, 64), (10, 20, 30)).save(picture, 'PNG')
        return self.client.post('/api/media', files={'file': (name, picture.getvalue())}).json()

    def test_template_creation_saves_a_new_editable_recipe(self):
        photo = self.add_media()
        timeline = self.timeline_with(photo['id'])['recipe']
        data = {'name': 'Offer', 'kind': 'edit', 'media_ids': [photo['id']], 'template_timeline': timeline}
        project = self.client.post('/api/projects', json=data).json()
        saved = self.client.get(f"/api/projects/{project['id']}").json()
        self.assertEqual(saved['recipe'], timeline)
        data['template_timeline'] = {'version': 99}
        self.assertEqual(self.client.post('/api/projects', json=data).status_code, 422)
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()['recipe'], timeline)

    def add_project(self, cover):
        video = shutil.copy(self.root / 'red.mp4', self.out / 'cover.mp4')
        with open(video, 'rb') as file:
            first = self.client.post('/api/media', files={'file': ('cover.mp4', file.read())}).json()
        return first, self.client.post('/api/projects', json={'name': 'Trip', 'kind': 'edit', 'media_id': first['id'], 'media_ids': [first['id']]}).json()

    def timeline_with(self, *ids):
        return {'recipe': {'version': 2, 'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': f'c{i}', 'media_id': i, 'start': 0, 'in': 0, 'out': 1} for i in ids]}]}}

    def test_folder_is_saved_and_cleared(self):
        media = self.add_media()
        self.assertEqual(self.client.patch(f"/api/photos/{media['id']}", json={'folder': '  Parade '}).json()['folder'], 'Parade')
        self.assertEqual(self.client.get(f"/api/photos/{media['id']}").json()['folder'], 'Parade')
        self.assertIsNone(self.client.patch(f"/api/photos/{media['id']}", json={'folder': ' '}).json()['folder'])

    def test_unused_media_is_deleted_with_its_file(self):
        media = self.add_media()
        path = Path(media['absolute_path'])
        self.assertTrue(path.exists())
        self.assertEqual(self.client.delete(f"/api/photos/{media['id']}").status_code, 200)
        self.assertFalse(path.exists())
        self.assertEqual(self.client.get(f"/api/photos/{media['id']}").status_code, 404)

    def test_media_on_a_timeline_cannot_be_deleted(self):
        media = self.add_media()
        _, project = self.add_project(media)
        self.client.put(f"/api/projects/{project['id']}/recipe", json=self.timeline_with(media['id']))
        response = self.client.delete(f"/api/photos/{media['id']}")
        self.assertEqual(response.status_code, 409)
        self.assertIn('Trip', response.json()['detail'])
        self.assertTrue(Path(media['absolute_path']).exists())

    def test_cover_moves_on_when_only_the_cover_uses_it(self):
        other = self.add_media()
        cover, project = self.add_project(other)
        self.client.put(f"/api/projects/{project['id']}/recipe", json=self.timeline_with(other['id']))
        self.assertEqual(self.client.delete(f"/api/photos/{cover['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/projects/{project['id']}").json()['media_id'], other['id'])

    def test_a_projects_only_media_cannot_be_deleted(self):
        cover, _ = self.add_project(None)
        self.assertEqual(self.client.delete(f"/api/photos/{cover['id']}").status_code, 409)

    def test_built_page_is_served_without_leaving_its_folder(self):
        dist = self.out / 'dist'
        dist.mkdir()
        (dist / 'index.html').write_text('app page')
        (dist / 'logo.txt').write_text('logo')
        (self.out / 'secret.txt').write_text('secret')
        with patch('app.main.FRONTEND', dist):
            self.assertEqual(self.client.get('/').text, 'app page')
            self.assertEqual(self.client.get('/logo.txt').text, 'logo')
            self.assertEqual(self.client.get('/projects/5').text, 'app page')
            self.assertEqual(self.client.get('/..%2Fsecret.txt').text, 'app page')
            self.assertEqual(self.client.get('/api/nothing').status_code, 404)

    def test_transparent_picture_previews_with_its_transparency(self):
        logo = self.out / 'logo.png'
        Image.new('RGBA', (64, 64), (0, 255, 0, 0)).save(logo)
        with patch('app.api.routes.get_media', return_value={'media_type': 'image', 'absolute_path': str(logo)}):
            response = self.client.get('/api/photos/1/image')
        self.assertEqual(response.headers['content-type'], 'image/png')
        with Image.open(io.BytesIO(response.content)) as picture:
            self.assertEqual(picture.convert('RGBA').getpixel((5, 5))[3], 0)

    def setUp(self):
        super().setUp()
        self.patches = [patch.object(settings, 'data_dir', self.out / 'data'), patch.object(settings, 'edit_workspace_dir', self.out / 'data' / 'exports'), patch.object(settings, 'thumbnail_dir', self.out / 'data' / 'thumbnails')]
        for item in self.patches:
            item.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        for item in reversed(self.patches):
            item.stop()
        super().tearDown()

    def upload(self, name):
        return self.client.post('/api/media', files={'file': (f'{name}.mp4', (self.root / f'{name}.mp4').read_bytes(), 'video/mp4')}).json()

    def test_project_timeline_exports_two_clips(self):
        red, blue = self.upload('red'), self.upload('blue')
        project = self.client.post('/api/projects', json={'name': 'Two clips', 'kind': 'edit', 'media_id': red['id']}).json()
        timeline = self.client.get(f"/api/projects/{project['id']}/timeline").json()
        self.assertEqual(timeline['version'], 2)
        timeline['layers'][0]['items'][0].update({'in': 0, 'out': 1})
        timeline['layers'][0]['items'].append({'id': 'clip-2', 'media_id': blue['id'], 'start': 1, 'in': 0, 'out': 1})
        job_id = self.client.post(f"/api/projects/{project['id']}/export", json=timeline).json()['job_id']
        for _ in range(2400):  # It also builds the GPU engine for this test's folder: over 20 s in a full, busy run.
            job = self.client.get(f'/api/jobs/{job_id}/status').json()
            if job['done']:
                break
            time.sleep(0.05)
        self.assertEqual(job['status'], 'done', job.get('error'))
        output = self.client.get(f"/api/photos/{job['output_photo_id']}").json()
        self.assertAlmostEqual(output['duration'], 2, delta=0.1)
        self.assertEqual(self.client.get('/api/photos?collection=workspace').json()['total'], 1)

    def test_invalid_timeline_and_lyric_project_are_refused(self):
        red = self.upload('red')
        project = self.client.post('/api/projects', json={'name': 'P', 'kind': 'edit', 'media_id': red['id']}).json()
        bad = {'layers': [{'id': 'm', 'kind': 'video', 'items': [{'id': 'a', 'media_id': red['id'], 'start': 0, 'out': 3}, {'id': 'b', 'media_id': red['id'], 'start': 1, 'out': 3}]}]}
        response = self.client.post(f"/api/projects/{project['id']}/export", json=bad)
        self.assertEqual(response.status_code, 400)
        self.assertIn('overlap', response.json()['detail'])
        self.assertEqual(self.client.post(f"/api/projects/{project['id']}/export", json={'layers': []}).status_code, 400)
        self.assertEqual(self.client.get('/api/photos/999/assets').status_code, 404)


class NewVideoProjects(Clips):
    def setUp(self):
        super().setUp()
        self.patches = [patch.object(settings, 'data_dir', self.out / 'data'), patch.object(settings, 'edit_workspace_dir', self.out / 'data' / 'exports'), patch.object(settings, 'thumbnail_dir', self.out / 'data' / 'thumbnails')]
        for item in self.patches:
            item.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        for item in reversed(self.patches):
            item.stop()
        super().tearDown()

    def upload(self, name, data, kind):
        return self.client.post('/api/media', files={'file': (name, data, kind)}).json()

    def test_a_video_project_can_start_blank_or_with_clips_and_photos_in_order(self):
        blank = self.client.post('/api/projects', json={'name': 'Empty', 'kind': 'edit'})
        self.assertEqual(blank.status_code, 200, blank.text)
        timeline = self.client.get(f"/api/projects/{blank.json()['id']}/timeline").json()
        self.assertEqual(timeline['layers'][0]['items'], [])
        self.assertNotIn('fresh', timeline)
        self.assertTrue(self.client.get(f"/api/projects/{blank.json()['id']}").json()['recipe']['fresh'])
        again = self.client.post('/api/projects', json={'name': 'Empty 2', 'kind': 'edit'}).json()
        self.assertEqual(again['media_id'], blank.json()['media_id'])  # One shared stand-in, not a new canvas each time.

        video = self.upload('red.mp4', (self.root / 'red.mp4').read_bytes(), 'video/mp4')
        picture = io.BytesIO()
        Image.new('RGB', (640, 360), (0, 0, 255)).save(picture, 'PNG')
        photo = self.upload('blue.png', picture.getvalue(), 'image/png')
        mixed = self.client.post('/api/projects', json={'name': 'Mixed', 'kind': 'edit', 'media_id': photo['id'], 'media_ids': [photo['id'], video['id']]}).json()
        timeline = self.client.get(f"/api/projects/{mixed['id']}/timeline").json()
        items = timeline['layers'][0]['items']
        self.assertEqual([item['media_id'] for item in items], [photo['id'], video['id']])
        self.assertEqual([item['start'] for item in items], [0, 5])
        self.assertEqual(items[0]['out'], 5)
        self.assertAlmostEqual(items[1]['out'], video['duration'], delta=0.05)
        self.assertEqual((timeline['format']['width'], timeline['format']['height']), (640, 360))
        Timeline.model_validate(timeline)  # A valid timeline, ready to edit and export.


class ThreadBudget(unittest.TestCase):
    def test_a_short_video_keeps_every_thread(self):
        from app.services.timeline_service import Compiled, fit_threads
        small = Compiled(args=['-i', 'a.mp4', '-i', 'b.mp4'], graph="[0:v]scale=w='max(2,iw*2)':h=ih[a];[a]format=gbrp[b]", duration=4, audio_args=[], audio_graph='')
        self.assertEqual(fit_threads(small, cores=8), (small.args, small.graph, []))

    def test_a_big_graph_gives_decoders_and_scales_few_threads(self):
        from app.services.timeline_service import Compiled, FEW_THREADS, THREAD_BUDGET, fit_threads
        graph = ';'.join([f"[{i}:v]scale=w='max(2,trunc(iw*1.5,2))':h=ih:eval=frame,format=gbrp[s{i}]" for i in range(160)] * 3)
        big = Compiled(args=sum((['-loop', '1', '-i', f'{i}.png'] for i in range(160)), []), graph=graph, duration=200, audio_args=[], audio_graph='')
        args, limited, extra = fit_threads(big, cores=8)
        self.assertEqual(args.count('-threads'), 160)
        self.assertEqual(args[args.index('-i') - 2:args.index('-i')], ['-threads', str(FEW_THREADS)])
        self.assertEqual(limited.count(f':threads={FEW_THREADS}'), 480)
        self.assertIn("scale=w='max(2,trunc(iw*1.5,2))':h=ih:eval=frame:threads=2,format=gbrp", limited, 'quoted commas left whole')
        threads = int(extra[1]) if extra else 8
        self.assertLessEqual(160 * (FEW_THREADS + 2) + 480 * FEW_THREADS + 480 * threads, THREAD_BUDGET)


if __name__ == '__main__':
    unittest.main()
