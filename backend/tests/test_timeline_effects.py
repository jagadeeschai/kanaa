"""Clip effects, cut-outs, blur boxes and the finish in real exports."""
import io
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from pydantic import ValidationError

from app.core.config import settings
from app.services import cutout_service, instance_service, voice_service, face_service, reverse_service, stabilise_service, tracking_service
from app.services.animation import chroma_yuv
from app.services.job_service import JobCancelled
from app.services.media_probe import MediaFacts, probe_video
from app.services.timeline_schema import Chroma, Timeline
from app.services.timeline_service import chroma_filters
from tests.timeline_cases import FFMPEG, FAKE_FINDER, FAKE_INSTANCES, run, Clips, has_stream, RampClips


class ChromaKey(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        back = cls.root / 'back.png'
        Image.new('RGB', (640, 360), (200, 40, 40)).save(back)
        green = Image.new('RGB', (640, 360), (0, 177, 64))
        green.paste((230, 230, 230), (220, 100, 420, 260))
        screen = cls.root / 'screen.png'
        green.save(screen)
        cls.facts[30] = MediaFacts(path=back, media_type='image', width=640, height=360)
        cls.facts[31] = MediaFacts(path=screen, media_type='image', width=640, height=360)
        video = cls.root / 'screen.mp4'
        run('-loop', '1', '-i', str(screen), '-t', '1', '-r', '30', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '10', '-colorspace', 'bt709', str(video))
        cls.facts[32] = probe_video(video)

    def stack(self, media, chroma):
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 30, 'start': 0, 'in': 0, 'out': 1}]},
                                                  {'id': 'up', 'kind': 'video', 'items': [{'id': 'b', 'media_id': media, 'start': 0, 'in': 0, 'out': 1, 'chroma': chroma}]}]}

    def test_green_goes_and_the_subject_stays(self):
        for media in (31, 32):
            with self.subTest(media=media):
                frame = self.frame(self.render(self.stack(media, {'color': '#00b140'}), f'k{media}.mp4'), 5, (640, 360))
                for got, want in zip(frame[30, 30], (200, 40, 40)):
                    self.assertAlmostEqual(int(got), want, delta=8)
                for got in frame[180, 320]:
                    self.assertAlmostEqual(int(got), 230, delta=8)

    def test_key_colour_converts_to_limited_range_bt709(self):
        self.assertEqual(chroma_yuv('#00b140'), (129, 96, 55))

    def test_blue_screen_uses_blue_despill(self):
        self.assertIn('despill=type=blue', ','.join(chroma_filters(Chroma(color='#0047bb'), False)))

    def test_no_spill_removal_when_turned_off(self):
        self.assertNotIn('despill', ','.join(chroma_filters(Chroma(spill=0), False)))


class BlurBoxes(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Fine stripes: blurring or blocking flattens them, so what changed is easy to measure.
        stripes = np.zeros((360, 640, 3), np.uint8)
        stripes[:, ::4] = 255
        stripes[:, 1::4] = 255
        path = cls.root / 'stripes.png'
        Image.fromarray(stripes).save(path)
        cls.facts[40] = MediaFacts(path=path, media_type='image', width=640, height=360)

    def stack(self, blur):
        box = {'id': 'b', 'start': 0.5, 'length': 1, 'width': 0.3, 'height': 0.4, **blur}
        return {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 40, 'start': 0, 'in': 0, 'out': 2}]},
                                                  {'id': 'hide', 'kind': 'blur', 'items': [box]}]}

    def detail(self, frame, x, y):
        patch = frame[y - 10:y + 10, x - 10:x + 10].astype(float)
        return patch.std()

    def test_only_the_box_and_its_time_are_hidden(self):
        for style in ('blur', 'pixelate'):
            with self.subTest(style=style):
                path = self.render(self.stack({'style': style}), f'{style}.mp4')
                before, during, after = (self.frame(path, number, (640, 360)) for number in (5, 30, 55))
                self.assertGreater(self.detail(before, 320, 180), 60)
                self.assertGreater(self.detail(after, 320, 180), 60)
                self.assertLess(self.detail(during, 320, 180), 25)
                self.assertGreater(self.detail(during, 60, 60), 60)

    def test_box_follows_its_keyframes(self):
        moving = {'transform': {'x': 0.25, 'y': 0.5, 'keyframes': {'x': [{'t': 0, 'v': 0.25}, {'t': 1, 'v': 0.75}]}}}
        frame = self.frame(self.render(self.stack(moving), 'moving.mp4'), 30, (640, 360))
        # Half a second into the box, the box is centred at 0.5 of the frame and gone from where it started.
        self.assertLess(self.detail(frame, 320, 180), 25)
        self.assertGreater(self.detail(frame, 160, 180), 60)


class Tracking(unittest.TestCase):
    """A patterned disc crosses a noisy background. Halfway through the second clip it is gone."""

    @staticmethod
    def centres(frame):
        return 60 + frame * 2.0, 90 + 30 * math.sin(frame / 15)

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        rng = np.random.default_rng(3)
        background = (rng.random((45, 80, 3)) * 200).astype(np.uint8).repeat(4, 0).repeat(4, 1)
        rows, columns = np.mgrid[0:180, 0:320]
        for name, vanish in (('moving.mp4', None), ('vanishing.mp4', 30)):
            frames = []
            for frame in range(60):
                picture = background.copy()
                if vanish is None or frame < vanish:
                    x, y = cls.centres(frame)
                    distance = np.hypot(columns - x, rows - y)
                    picture[distance < 18] = (240, 240, 40)
                    picture[distance < 8] = (200, 30, 30)
                frames.append(picture)
            process = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '320x180', '-r', '30', '-i', '-', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', str(cls.root / name)], stdin=subprocess.PIPE)
            process.communicate(b''.join(picture.tobytes() for picture in frames))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def track(self, name, at):
        x, y = self.centres(round(at * 30))
        return tracking_service.track(self.root / name, (320, 180), at, (x / 320, y / 180, 40 / 320, 40 / 180), 0, 2, lambda progress: None, lambda: False)

    def test_follows_both_ways_from_the_drawn_frame(self):
        result = self.track('moving.mp4', 1.0)
        self.assertFalse(result['lost_before'] or result['lost_after'])
        self.assertEqual(len(result['points']), 60)
        for seconds, x, y, *_ in result['points']:
            want_x, want_y = self.centres(round(seconds * 30))
            self.assertLess(math.hypot(x * 320 - want_x, y * 180 - want_y), 4, seconds)

    def test_stops_where_the_subject_is_lost(self):
        result = self.track('vanishing.mp4', 0.5)
        self.assertTrue(result['lost_after'])
        self.assertLessEqual(result['points'][-1][0], 1.1)

    def test_cancel_stops_tracking(self):
        with self.assertRaises(JobCancelled):
            tracking_service.track(self.root / 'moving.mp4', (320, 180), 0, (0.2, 0.5, 0.1, 0.2), 0, 2, lambda progress: None, lambda: True)


class Faces(unittest.TestCase):
    """The linking, gaps and limits, with a stand-in detector. The real detector is checked by hand on real faces."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp())
        cls.video = cls.root / 'blank.mp4'
        run('-f', 'lavfi', '-i', 'color=c=gray:s=320x180:r=30:d=2', '-pix_fmt', 'yuv420p', str(cls.video))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def find(self, seen):
        count = [0]

        def factory(size):
            def detect(picture):
                count[0] += 1
                return seen(count[0] - 1)
            return detect
        return face_service.find_faces(self.video, (320, 180), 0, 2, lambda progress: None, lambda: False, detector_factory=factory)

    def test_two_people_stay_apart_and_a_gap_is_filled(self):
        def seen(frame):
            faces = []
            if not 20 <= frame < 26:  # Hidden for six frames.
                faces.append(((0.2 + frame * 0.005, 0.5, 0.1, 0.15), 0.9))
            faces.append(((0.8, 0.3 + frame * 0.003, 0.08, 0.12), 0.8))
            return faces
        result = self.find(seen)
        self.assertEqual(len(result['faces']), 2)
        moving = next(path for path in result['faces'] if path[0][1] < 0.5)
        self.assertEqual(len(moving), 60)
        self.assertAlmostEqual(moving[23][1], 0.2 + 23 * 0.005, delta=0.003)
        self.assertAlmostEqual(moving[23][3], 0.1 * face_service.PAD_WIDTH, delta=0.002)

    def test_brief_sightings_are_dropped_and_faces_are_capped(self):
        def seen(frame):
            flicker = [((0.5, 0.5, 0.1, 0.1), 0.7)] if frame < 3 else []
            crowd = [((0.04 + number * 0.07, 0.8, 0.03, 0.05), 0.9) for number in range(14)]
            return flicker + crowd
        result = self.find(seen)
        self.assertEqual(len(result['faces']), face_service.MAX_FACES)
        self.assertEqual(result['more'], 2)

    def test_a_half_hidden_face_keeps_its_blur_size(self):
        result = self.find(lambda frame: [((0.5, 0.5, 0.05 if 25 <= frame < 35 else 0.1, 0.15), 0.9)])
        widths = [point[3] for point in result['faces'][0]]
        self.assertGreaterEqual(min(widths), 0.1 * face_service.MIN_SIZE_SHARE * face_service.PAD_WIDTH - 0.004)

    def test_a_wrong_download_is_refused(self):
        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False
        with tempfile.TemporaryDirectory() as folder, patch.object(settings, 'model_cache_dir', Path(folder)), patch('urllib.request.urlopen', lambda *a, **k: Response(b'not a model')):
            with self.assertRaises(RuntimeError):
                face_service.model_path()
            self.assertFalse((Path(folder) / 'face' / face_service.MODEL_NAME).exists())


class QuickEffects(RampClips):
    def test_freeze_holds_one_frame_and_is_silent(self):
        # The source index is encoded in two RGB levels per frame. Keep this exact-level check on the reference
        # renderer: the native H.264 encoder can round a held image down by two levels. GPU frame selection and
        # matching are checked with a changing full-colour source in test_documentary_graphics.
        path = self.render(self.stack({'start': 0, 'in': 0, 'out': 1}, {'start': 1, 'in': 0, 'out': 1, 'freeze': 1.5, 'muted': False}), 'freeze.mp4', hardware=False)
        self.assertEqual([self.source_frame(path, number) for number in (35, 45, 58)], [45, 45, 45])
        self.assertLess(self.tone(path, 1.2, 0.6)[1], 0.01)
        self.assertGreater(self.tone(path, 0.2, 0.6)[1], 0.05)

    def test_reverse_plays_in_to_out_backwards(self):
        path = self.render(self.stack({'start': 0, 'in': 1, 'out': 3, 'reverse': True}), 'reverse.mp4', prepared=self.prepared)
        shown = [self.source_frame(path, number) for number in (0, 30, 59)]
        for got, want in zip(shown, (89, 59, 30)):
            self.assertAlmostEqual(got, want, delta=1)
        self.assertFalse(has_stream(path, 'audio'))
        self.assertTrue(reverse_service.is_ready(self.facts[60].path))

    def test_reverse_needs_its_copy(self):
        with self.assertRaises(ValueError):
            self.render(self.stack({'start': 0, 'in': 1, 'out': 3, 'reverse': True}), 'no-copy.mp4')

    def test_flash_goes_white_and_dip_goes_black_in_the_middle(self):
        for kind, check in (('flash', lambda level: self.assertGreater(level, 200)), ('dip', lambda level: self.assertLess(level, 60))):
            with self.subTest(kind=kind):
                path = self.render(self.stack({'start': 0, 'in': 0, 'out': 2}, {'start': 2, 'in': 2, 'out': 4, 'transition_in': {'kind': kind, 'duration': 1}}), f'{kind}.mp4')
                check(self.level(path, 54))

    def test_whip_blurs_sideways_only_during_the_slide(self):
        bars = self.root / 'bars.png'
        picture = np.zeros((180, 320, 3), np.uint8)
        picture[:, ::8] = 255
        Image.fromarray(picture).save(bars)
        self.facts[61] = MediaFacts(path=bars, media_type='image', width=320, height=180)
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [
            {'id': 'a', 'media_id': 61, 'start': 0, 'in': 0, 'out': 2}, {'id': 'b', 'media_id': 61, 'start': 2, 'in': 0, 'out': 2, 'transition_in': {'kind': 'whip', 'duration': 1}}]}]}
        path = self.render(data, 'whip.mp4')
        detail = lambda number: self.frame(path, number, (640, 360))[180, 80:560, 0].std()
        self.assertGreater(detail(10), 60)
        self.assertLess(detail(60), 25)
        self.assertGreater(detail(110), 60)


class Steady(Clips):
    """A slow pan across a detailed picture, with random hand shake on every frame."""
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        rng = np.random.default_rng(7)
        scene = (rng.random((60, 110, 3)) * 255).astype(np.uint8).repeat(8, 0).repeat(8, 1)
        cls.shake = rng.normal(0, 6, (90, 2))
        frames = [scene[int(40 + dy):int(40 + dy) + 360, int(60 + number * 1 + dx):int(60 + number * 1 + dx) + 640] for number, (dx, dy) in enumerate(cls.shake)]
        shaky = cls.root / 'shaky.mp4'
        process = subprocess.Popen([FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '640x360', '-r', '30', '-i', '-', '-c:v', 'libx264', '-crf', '16', '-pix_fmt', 'yuv420p', str(shaky)], stdin=subprocess.PIPE)
        process.communicate(b''.join(np.ascontiguousarray(frame).tobytes() for frame in frames))
        cls.facts[70] = probe_video(shaky)

    def setUp(self):
        super().setUp()
        self.data = patch.object(settings, 'data_dir', self.out / 'data')
        self.data.start()

    def tearDown(self):
        self.data.stop()
        super().tearDown()

    def jitter(self, path):
        """How far each frame jumps from the last, beyond the smooth pan, in pixels."""
        import cv2
        raw = subprocess.run([FFMPEG, '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True, check=True).stdout
        frames = np.frombuffer(raw, np.uint8).reshape(-1, 360, 640).astype(np.float32)
        steps = np.array([cv2.phaseCorrelate(a[60:300, 100:540], b[60:300, 100:540])[0] for a, b in zip(frames, frames[1:])])
        return float(np.abs(steps - np.median(steps, axis=0)).mean()), len(frames)

    def test_steadying_removes_most_of_the_shake_and_keeps_every_frame(self):
        steady = stabilise_service.ensure_stable(self.facts[70])
        before, count = self.jitter(self.facts[70].path)
        after, steady_count = self.jitter(steady.path)
        self.assertGreater(before, 4)
        self.assertLess(after, before * 0.4)
        self.assertEqual(steady_count, count)
        self.assertTrue(stabilise_service.is_ready(self.facts[70].path))

    def test_export_uses_the_steady_copy_and_can_reverse_it(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 70, 'start': 0, 'in': 0, 'out': 3, 'stabilise': True}]}]}
        prepared = lambda media_id, steady, backwards, portrait=False: QuickEffects.prepared(self, media_id, steady, backwards, portrait)
        path = self.render(data, 'steady.mp4', prepared=prepared)
        self.assertLess(self.jitter(path)[0], self.jitter(self.facts[70].path)[0] * 0.4)
        data['layers'][0]['items'][0]['reverse'] = True
        self.render(data, 'steady-back.mp4', prepared=prepared)
        self.assertTrue(reverse_service.is_ready(stabilise_service.stable_files(self.facts[70].path)[0]))
        with self.assertRaises(ValueError):
            self.render(data, 'unprepared.mp4')


class SpeedRamps(RampClips):
    HERO = [{'t': 0, 'v': 1.6}, {'t': 0.35, 'v': 1.6}, {'t': 0.45, 'v': 0.3}, {'t': 0.6, 'v': 0.3}, {'t': 0.7, 'v': 1.6}, {'t': 1, 'v': 1.6}]

    def test_each_frame_shows_the_moment_the_ramp_gives(self):
        from app.services.ramp import ramp_share
        from app.services.timeline_schema import RampPoint
        ramp = [RampPoint(**point) for point in self.HERO]
        path = self.render(self.stack({'start': 0, 'in': 0.5, 'out': 3.5, 'ramp': self.HERO}), 'ramp.mp4')
        self.assertEqual(self.frame_count(path), 90)
        for number in (0, 10, 30, 45, 55, 70, 89):
            want = round((0.5 + ramp_share(ramp, number / 90) * 3) * 30)
            self.assertAlmostEqual(self.source_frame(path, number), want, delta=1, msg=f'frame {number}')
        self.assertFalse(has_stream(path, 'audio'))

    def test_a_ramp_keeps_the_clip_length_and_carries_into_a_transition(self):
        data = self.stack({'start': 0, 'in': 0, 'out': 2}, {'start': 2, 'in': 1, 'out': 3, 'speed': 0.5, 'ramp': self.HERO, 'transition_in': {'kind': 'crossfade', 'duration': 0.6}})
        path = self.render(data, 'ramp-cross.mp4')
        self.assertEqual(self.frame_count(path), 180)

    def test_a_ramp_must_cover_the_whole_clip(self):
        with self.assertRaises(ValidationError):
            Timeline.model_validate(self.stack({'start': 0, 'in': 0, 'out': 2, 'ramp': [{'t': 0, 'v': 1}, {'t': 0.5, 'v': 2}]}))


class Cutout(RampClips):
    def setUp(self):
        super().setUp()
        rng = np.random.default_rng(9)
        scene = (rng.random((45, 80, 3)) * 255).astype(np.uint8).repeat(8, 0).repeat(8, 1)
        busy = self.out / 'busy.mp4'
        process = subprocess.Popen([FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '640x360', '-r', '30', '-i', '-', '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', str(busy)], stdin=subprocess.PIPE)
        process.communicate(scene.tobytes() * 60)
        self.facts[80] = probe_video(busy)
        red = self.out / 'red.png'
        Image.new('RGB', (640, 360), (220, 30, 30)).save(red)
        self.facts[81] = MediaFacts(path=red, media_type='image', width=640, height=360)

    def masks(self, facts, choice=None):
        pick = instance_service.from_choice(choice)
        if pick and not (pick.kind == 'people' and pick.ids is None):
            instance_service.prepare(facts, pick, lambda _: None, lambda: False, finder=FAKE_INSTANCES)
            return instance_service.pick_paths(facts.path, pick)[0]
        cutout_service.prepare(facts, 'remove', lambda _: None, lambda: False, finder=FAKE_FINDER)
        return cutout_service.files(facts.path)[cutout_service.MASK]

    def detail(self, frame, x, y):
        return frame[y - 15:y + 15, x - 15:x + 15].astype(float).std()

    def test_remove_shows_what_is_under_the_person(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'r', 'media_id': 81, 'start': 0, 'in': 0, 'out': 2}]},
                                                  {'id': 'top', 'kind': 'video', 'items': [{'id': 'p', 'media_id': 80, 'start': 0, 'in': 0, 'out': 2, 'cutout': 'remove'}]}]}
        frame = self.frame(self.render(data, 'cut.mp4', masks=self.masks), 20, (640, 360))
        self.assertGreater(self.detail(frame, 320, 180), 40)
        for got, want in zip(frame[20, 20], (220, 30, 30)):
            self.assertAlmostEqual(int(got), want, delta=12)
        self.assertTrue(cutout_service.is_ready(self.facts[80].path, 'remove'))

    def test_blur_keeps_the_person_sharp_and_softens_the_rest(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'p', 'media_id': 80, 'start': 0, 'in': 0, 'out': 2, 'cutout': 'blur'}]}]}
        frame = self.frame(self.render(data, 'portrait.mp4', prepared=self.prepared), 20, (640, 360))
        original = self.frame(self.facts[80].path, 20, (640, 360))
        self.assertGreater(self.detail(frame, 320, 180), self.detail(original, 320, 180) * 0.85)
        self.assertLess(self.detail(frame, 40, 40), self.detail(original, 40, 40) * 0.6)

    def test_each_one_found_keeps_its_number_and_they_read_left_to_right(self):
        facts = self.facts[80]
        instance_service.prepare(facts, instance_service.Pick('people', None), lambda _: None, lambda: False, finder=FAKE_INSTANCES, joined=False)
        found = instance_service.tracks(facts.path, 'people')
        self.assertEqual([item['label'] for item in found], [1, 2])
        self.assertLess(found[0]['centre'][0], 0.4)
        self.assertGreater(found[1]['centre'][0], 0.6)
        self.assertTrue(instance_service.picture_path(facts.path, 'people').is_file())
        # Though the finder swaps their order every frame, each mask holds one circle throughout.
        for item in found:
            mask = self.frame(instance_service.track_path(facts.path, 'people', item['id']), 31, (640, 360))
            here, there = (160, 480) if item['label'] == 1 else (480, 160)
            self.assertGreater(int(mask[180, here].mean()), 200)
            self.assertLess(int(mask[180, there].mean()), 30)

    def test_only_the_chosen_one_stays_in_front(self):
        facts = self.facts[80]
        instance_service.prepare(facts, instance_service.Pick('people', None), lambda _: None, lambda: False, finder=FAKE_INSTANCES, joined=False)
        right = instance_service.tracks(facts.path, 'people')[1]['id']
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'r', 'media_id': 81, 'start': 0, 'in': 0, 'out': 2}]},
                                                  {'id': 'top', 'kind': 'video', 'items': [{'id': 'p', 'media_id': 80, 'start': 0, 'in': 0, 'out': 2, 'cutout': 'remove', 'cutout_pick': {'kind': 'people', 'ids': [right]}}]}]}
        frame = self.frame(self.render(data, 'pick.mp4', masks=self.masks), 20, (640, 360))
        self.assertGreater(self.detail(frame, 480, 180), 40)
        # The other one is gone: plain red there, the layer underneath.
        for got, want in zip(frame[165:195, 145:175].reshape(-1, 3).mean(axis=0), (220, 30, 30)):
            self.assertAlmostEqual(float(got), want, delta=12)

    def test_choosing_who_stays_needs_the_background_removed(self):
        clip = {'id': 'p', 'media_id': 80, 'start': 0, 'in': 0, 'out': 2, 'cutout_pick': {'kind': 'people', 'ids': [0]}}
        with self.assertRaises(ValidationError):
            Timeline.model_validate({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [clip]}]})
        self.assertEqual(instance_service.parse('people-2-0'), instance_service.Pick('people', (0, 2)))
        self.assertEqual(instance_service.parse('objects-all'), instance_service.Pick('objects', None))
        for wrong in ('people', 'people-', 'cars-1', 'people-9', 'people-x'):
            self.assertIsNone(instance_service.parse(wrong))

    def test_blur_can_keep_only_the_chosen_one_sharp_and_be_stronger(self):
        facts = self.facts[80]
        instance_service.prepare(facts, instance_service.Pick('people', None), lambda _: None, lambda: False, finder=FAKE_INSTANCES, joined=False)
        right = instance_service.tracks(facts.path, 'people')[1]['id']
        original = self.frame(facts.path, 20, (640, 360))
        frames = {}
        for amount in ('subtle', 'strong'):
            clip = {'id': 'p', 'media_id': 80, 'start': 0, 'in': 0, 'out': 2, 'cutout': 'blur', 'cutout_pick': {'kind': 'people', 'ids': [right]}, 'blur_amount': amount}
            data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [clip]}]}
            frames[amount] = self.frame(self.render(data, f'focus-{amount}.mp4', prepared=self.prepared), 20, (640, 360))
        strong = frames['strong']
        self.assertGreater(self.detail(strong, 480, 180), self.detail(original, 480, 180) * 0.85)  # The chosen one stays sharp...
        self.assertLess(self.detail(strong, 160, 180), self.detail(original, 160, 180) * 0.5)  # ...the other one goes soft with the background.
        self.assertLess(self.detail(strong, 40, 40), self.detail(frames['subtle'], 40, 40))
        self.assertEqual(instance_service.parse_cutout('blur.people-1.strong'), ('blur', instance_service.Pick('people', (1,)), 'strong', None, 0))
        self.assertEqual(instance_service.parse_cutout('blur.all.subtle'), ('blur', None, 'subtle', None, 0))
        self.assertEqual(instance_service.parse_cutout('remove.gap2'), ('remove', None, 'medium', None, 2))
        self.assertEqual(instance_service.parse_cutout('objects-all.gap3'), ('remove', instance_service.Pick('objects', None), 'medium', None, 3))
        for wrong in ('blur.people-1', 'blur.people-1.huge', 'blur.cars-1.strong', 'blur..strong', 'cut'):
            self.assertIsNone(instance_service.parse_cutout(wrong))

    def test_a_focus_pull_moves_the_sharp_one_part_way_through(self):
        facts = self.facts[80]
        instance_service.prepare(facts, instance_service.Pick('people', None), lambda _: None, lambda: False, finder=FAKE_INSTANCES, joined=False)
        left, right = [item['id'] for item in instance_service.tracks(facts.path, 'people')]
        clip = {'id': 'p', 'media_id': 80, 'start': 0, 'in': 0, 'out': 2, 'cutout': 'blur', 'blur_amount': 'strong', 'cutout_pick': {'kind': 'people', 'ids': [left]},
                'focus_pull': {'to': [right], 'at': 0.8, 'length': 0.4}}
        path = self.render({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [clip]}]}, 'pull.mp4', prepared=self.prepared)
        original = self.frame(facts.path, 10, (640, 360))
        sharp = lambda frame, x: self.detail(frame, x, 180) / self.detail(original, x, 180)
        early, late = self.frame(path, 10, (640, 360)), self.frame(path, 50, (640, 360))
        self.assertGreater(sharp(early, 160), 0.85)
        self.assertLess(sharp(early, 480), 0.5)
        self.assertGreater(sharp(late, 480), 0.85)
        self.assertLess(sharp(late, 160), 0.5)
        middle = self.frame(path, 30, (640, 360))  # Half way: both partly soft.
        self.assertLess(sharp(middle, 160), sharp(early, 160))
        self.assertLess(sharp(middle, 480), sharp(late, 480))
        token = 'blur.people-0.strong.people-1@800+400'
        self.assertEqual(instance_service.parse_cutout(token), ('blur', instance_service.Pick('people', (0,)), 'strong', instance_service.Pull(instance_service.Pick('people', (1,)), 800, 400), 0))
        for wrong in ('blur.people-0.strong.people-1@800', 'blur.people-0.strong.people-1@800+50', 'blur.people-0.strong.cars@1+400', 'blur.all.strong.x.y'):
            self.assertIsNone(instance_service.parse_cutout(wrong))
        with self.assertRaises(ValidationError):
            Timeline.model_validate({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{**clip, 'cutout': 'remove'}]}]})

    def test_without_its_mask_a_cut_out_clip_is_refused(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'p', 'media_id': 80, 'start': 0, 'in': 0, 'out': 2, 'cutout': 'remove'}]}]}
        with self.assertRaises(ValueError):
            self.render(data, 'no-mask.mp4')


@unittest.skipUnless(shutil.which('say'), "needs the Mac's voice")
class CleanVoice(RampClips):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        speech = cls.root / 'speech.aiff'
        subprocess.run(['say', '-o', str(speech), 'Hello there. [[slnc 1200]] This is a test of clean voice. [[slnc 1200]] Thank you.'], check=True)
        noisy = cls.root / 'noisy-talk.mp4'
        run('-f', 'lavfi', '-i', 'color=c=gray:s=320x240:r=30:d=7', '-i', str(speech), '-f', 'lavfi', '-i', 'anoisesrc=color=pink:amplitude=0.05:d=7',
            '-filter_complex', '[1:a]aresample=48000,apad[v];[2:a]aresample=48000[n];[v][n]amix=inputs=2:normalize=0,atrim=end=6.5[a]', '-map', '0:v', '-map', '[a]', '-t', '6.5',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-b:a', '192k', str(noisy))
        cls.facts[95] = probe_video(noisy)
        cls.speech = speech

    def samples(self, path):
        raw = subprocess.run([FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.float32).astype(float)

    def test_noise_goes_down_the_voice_stays_and_nothing_moves(self):
        data = {'format': {'width': 320, 'height': 240, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 95, 'start': 0, 'in': 0, 'out': 6.5}]}]}
        before = self.samples(self.render(data, 'before.mp4'))
        data['layers'][0]['items'][0]['clean_voice'] = True
        after = self.samples(self.render(data, 'after.mp4', voices=voice_service.ensure_clean))
        voice = self.samples(self.speech)
        voice = np.pad(voice, (0, max(0, len(before) - len(voice))))[:len(before)]
        frames = len(before) // 800
        level = lambda x: np.sqrt((x[:frames * 800].reshape(frames, 800) ** 2).mean(axis=1)) + 1e-9
        talk, quiet = level(voice) > 0.02, level(voice) < 0.0005
        db = lambda x, where: 20 * np.log10(np.sqrt((level(x)[where] ** 2).mean()))
        self.assertGreater(db(before, quiet) - db(after, quiet), 12, 'the gaps between words are much quieter')
        self.assertLess(abs(db(after, talk) - db(before, talk)), 6, 'the voice keeps its level')
        corr = np.fft.irfft(np.fft.rfft(before, 2 ** 18) * np.conj(np.fft.rfft(after, 2 ** 18)))
        lag = int(np.argmax(np.concatenate([corr[-800:], corr[:800]]))) - 800
        self.assertLessEqual(abs(lag), 16, f'in sync with the picture: {lag} samples at 16 kHz')

    def test_without_its_cleaned_copy_the_clip_is_refused(self):
        data = {'format': {'width': 320, 'height': 240, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 95, 'start': 0, 'in': 0, 'out': 6.5, 'clean_voice': True}]}]}
        with self.assertRaises(ValueError):
            self.render(data, 'no-copy.mp4')


class CinematicFinish(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    def setUp(self):
        super().setUp()
        picture = np.full((360, 640, 3), 40, np.uint8)
        picture[:, 320:] = 210
        picture[160:200, 140:180] = 255  # A bright patch in the dark half, for the glow.
        path = self.root / 'finish-scene.png'
        Image.fromarray(picture).save(path)
        self.facts[95] = MediaFacts(path=path, media_type='image', width=640, height=360)

    def scene(self, finish=None):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 95, 'start': 0, 'in': 0, 'out': 1}]}]}
        if finish:
            data['finish'] = finish
        return self.frame(self.render(data, f"finish-{len(str(finish))}-{hash(str(finish)) & 0xffff}.mp4"), 10, (640, 360))

    def test_each_part_of_the_finish_does_its_job(self):
        plain = self.scene()
        bars = self.scene({'letterbox': True})
        share = round((1 - (640 / 360) / 2.39) / 2 * 360)
        self.assertLess(bars[share // 2, 480].max(), 10)
        self.assertLess(bars[360 - share // 2, 480].max(), 10)
        self.assertAlmostEqual(int(bars[180, 480].mean()), int(plain[180, 480].mean()), delta=4)
        graded = self.scene({'grade': 1})
        dark, bright = graded[100, 60], graded[100, 560]
        self.assertGreater(dark[2] - dark[0], plain[100, 60][2] - plain[100, 60][0] + 8)  # Teal in the shadows.
        self.assertGreater(bright[0] - bright[2], plain[100, 560][0] - plain[100, 560][2] + 8)  # Orange in the light.
        dimmed = self.scene({'vignette': 1})
        self.assertLess(dimmed[5, 635].mean(), plain[5, 635].mean() * 0.4)
        self.assertAlmostEqual(dimmed[180, 330].mean(), plain[180, 330].mean(), delta=4)
        glowing = self.scene({'glow': 1})
        self.assertGreater(glowing[180, 186].mean(), plain[180, 186].mean() + 15)  # Light spills past the patch's edge.
        grainy = self.scene({'grain': 1})
        self.assertGreater(grainy[20:80, 20:120].std(), plain[20:80, 20:120].std() + 3)

    def test_captions_stay_above_the_finish(self):
        data = {'format': self.FORMAT, 'finish': {'letterbox': True, 'vignette': 1},
                'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 95, 'start': 0, 'in': 0, 'out': 1}]},
                           {'id': 'subs', 'kind': 'captions', 'size': 60, 'items': [{'id': 'c', 'start': 0, 'length': 1, 'words': [{'w': 'HELLO', 's': 0}]}]}]}
        compiled_order = self.render(data, 'finish-captions.mp4')
        self.assertTrue(compiled_order.is_file())
        from app.services.timeline_service import compile_timeline
        graph = compile_timeline(Timeline.model_validate(data), self.facts.__getitem__, lambda asset: self.root / asset, self.out).graph
        self.assertLess(graph.index('blend=all_mode=multiply'), graph.index('subtitles=') if 'subtitles=' in graph else graph.index('ass='))

    def test_brand_logo_stays_above_the_bars(self):
        logo = np.zeros((60, 60, 4), np.uint8)
        logo[:, :, 0] = 255; logo[:, :, 3] = 255  # Opaque red on transparency.
        path = self.root / 'brand-logo.png'
        Image.fromarray(logo, 'RGBA').save(path)
        self.facts[96] = MediaFacts(path=path, media_type='image', width=60, height=60)
        transform = {'x': 0.5, 'y': 0.06, 'scale': 1, 'opacity': 1, 'rotation': 0}
        data = {'format': self.FORMAT, 'finish': {'letterbox': True},
                'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 95, 'start': 0, 'in': 0, 'out': 1}]},
                           {'id': 'brand', 'kind': 'video', 'items': [{'id': 'b', 'media_id': 96, 'start': 0, 'in': 0, 'out': 1, 'transform': transform}]}]}
        frame = self.frame(self.render(data, 'brand-bars.mp4'), 10, (640, 360))
        self.assertGreater(frame[5:50, 295:345, 0].mean(), 150, 'the logo shows inside the top bar')
        self.assertLess(frame[5:50, 100:140, 0].mean(), 60, 'the bar beside it stays black')
        from app.services.timeline_service import compile_timeline
        graph = compile_timeline(Timeline.model_validate(data), self.facts.__getitem__, lambda asset: self.root / asset, self.out).graph
        self.assertLess(graph.index('drawbox=x=0'), graph.rindex('overlay='), 'the finish draws before the brand')


class ColourControls(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    def setUp(self):
        super().setUp()
        picture = np.full((360, 640, 3), 128, np.uint8)
        picture[:, :320] = 10  # A dark half and a mid-tone half.
        path = self.root / 'colour-controls-scene.png'
        Image.fromarray(picture).save(path)
        self.facts[97] = MediaFacts(path=path, media_type='image', width=640, height=360)

    def scene(self, adjust):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 97, 'start': 0, 'in': 0, 'out': 1, 'adjust': adjust}]}]}
        return self.frame(self.render(data, f"adjust-{abs(hash(str(adjust))) & 0xffff}.mp4"), 10, (640, 360))

    def test_gamma_fade_temperature_and_tint_do_their_job(self):
        plain = self.scene({})
        self.assertAlmostEqual(int(plain[180, 480].mean()), 128, delta=8, msg='a neutral adjust changes nothing')
        self.assertAlmostEqual(int(plain[180, 100].mean()), 10, delta=8, msg='dark half stays dark')

        darkened = self.scene({'gamma': 0.5})
        self.assertLess(darkened[180, 480].mean(), plain[180, 480].mean() - 40, 'gamma below 1 darkens midtones')
        self.assertLess(darkened[180, 100].mean(), plain[180, 100].mean() - 5, 'gamma darkens the shadows too')

        faded = self.scene({'fade': 0.3})
        self.assertGreater(faded[180, 100].mean(), plain[180, 100].mean() + 50, 'fade lifts the blacks')

        warmed = self.scene({'temperature': 1.4})
        self.assertGreater(warmed[180, 480, 0] - warmed[180, 480, 2], 15, 'warmth raises red above blue')

        tinted = self.scene({'tint': 1.25})
        self.assertGreater(tinted[180, 480, 1] - (tinted[180, 480, 0] + tinted[180, 480, 2]) / 2, 8, 'tint raises green')


class EffectSwitches(Clips):
    FORMAT = {'width': 640, 'height': 360, 'fps': 30}

    def setUp(self):
        super().setUp()
        picture = np.zeros((360, 640, 3), np.uint8)
        picture[:, :] = (220, 40, 40)
        picture[150:210, 290:350] = (40, 200, 60)
        path = self.root / 'switch-scene.png'
        Image.fromarray(picture).save(path)
        self.facts[96] = MediaFacts(path=path, media_type='image', width=640, height=360)

    def shot(self, name, **clip):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 96, 'start': 0, 'in': 0, 'out': 1, **clip}]}]}
        return self.frame(self.render(data, name), 15, (640, 360))

    def test_picture_shaping_effects_change_the_export_and_switch_off(self):
        picture = np.zeros((360, 640, 3), np.uint8)
        picture[:, :] = (200, 60, 50)
        picture[40:120, 60:200] = (40, 190, 230)  # Off-centre, so a mirror or kaleidoscope visibly moves it.
        Image.fromarray(picture).save(self.root / 'shape-scene.png')
        self.facts[96] = MediaFacts(path=self.root / 'shape-scene.png', media_type='image', width=640, height=360)
        plain = self.shot('shape-plain.mp4')
        effects = {'mirror': {'mode': 'kaleido', 'segments': 5, 'angle': 20}, 'zoom_blur': {'intensity': 0.9, 'center_x': 0.5, 'center_y': 0.5},
                   'tilt_shift': {'focus_y': 0.1, 'band': 0.05, 'blur': 1, 'saturation': 0.5},
                   'tone_grade': {'mode': 'duotone', 'shadow': '#102040', 'highlight': '#f0d080', 'balance': 0.5, 'intensity': 1}}
        for name, settings in effects.items():
            on = self.shot(f'shape-{name}.mp4', **{name: settings})
            off = self.shot(f'shape-{name}-off.mp4', **{name: settings}, bypass=[name])
            self.assertGreater(np.abs(on.astype(int) - plain.astype(int)).mean(), 1, name)
            self.assertLess(np.abs(off.astype(int) - plain.astype(int)).mean(), 2, name)

    def test_mirror_reflects_the_left_half(self):
        picture = np.zeros((360, 640, 3), np.uint8)
        picture[:, :160] = (230, 230, 230)  # A bright strip at the far left only.
        Image.fromarray(picture).save(self.root / 'mirror.png')
        self.facts[97] = MediaFacts(path=self.root / 'mirror.png', media_type='image', width=640, height=360)
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 97, 'start': 0, 'in': 0, 'out': 1, 'mirror': {'mode': 'left'}}]}]}
        frame = self.frame(self.render(data, 'mirror.mp4'), 15, (640, 360)).astype(int)
        self.assertGreater(frame[:, 560:].mean(), 180, 'the right edge now mirrors the left')
        self.assertLess(frame[:, 250:390].mean(), 40, 'the middle stays dark')

    def test_echo_leaves_a_fading_trail_behind_movement(self):
        frames = self.root / 'moving'
        frames.mkdir()
        for n in range(30):
            picture = np.zeros((360, 640, 3), np.uint8)
            picture[150:210, 40 + n * 18:100 + n * 18] = 240
            Image.fromarray(picture).save(frames / f'{n:03d}.png')
        clip = self.root / 'moving.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', '30', '-i', str(frames / '%03d.png'), '-pix_fmt', 'yuv420p', str(clip)], check=True)
        self.facts[98] = MediaFacts(path=clip, media_type='video', width=640, height=360, duration=1.0, fps=30)
        made = lambda name, **extra: self.frame(self.render({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 98, 'start': 0, 'in': 0, 'out': 1, **extra}]}]}, name), 15, (640, 360)).astype(int)
        plain, echo = made('echo-plain.mp4'), made('echo.mp4', echo={'mode': 'echo', 'trails': 4, 'decay': 0.6})
        behind = slice(40 + 15 * 18 - 50, 40 + 15 * 18 - 5)  # Just behind where the square is now.
        self.assertLess(plain[150:210, behind].mean(), 30)
        self.assertGreater(echo[150:210, behind].mean(), 40, 'a ghost of the square lingers where it was')

    def test_a_switched_off_effect_is_left_out_of_the_export_and_kept_in_the_timeline(self):
        plain = self.shot('switch-plain.mp4')
        mono = self.shot('switch-mono.mp4', look='mono')
        off = self.shot('switch-mono-off.mp4', look='mono', bypass=['look'])
        self.assertGreater(abs(int(plain[50, 50, 0]) - int(mono[50, 50, 0])), 40)  # Mono takes the red away...
        self.assertLess(np.abs(off.astype(int) - plain.astype(int)).mean(), 2)  # ...and switched off, the clip is as it was.
        keyed = self.shot('switch-key.mp4', chroma={'color': '#28c83c', 'similarity': 0.2, 'softness': 0.05, 'spill': 0})
        unkeyed = self.shot('switch-key-off.mp4', chroma={'color': '#28c83c', 'similarity': 0.2, 'softness': 0.05, 'spill': 0}, bypass=['green_screen'])
        self.assertLess(keyed[180, 320].max(), 30)  # The green patch is keyed out to black...
        self.assertGreater(int(unkeyed[180, 320, 1]), 150)  # ...and comes back with the green screen switched off.
        moving = {'transform': {'x': 0.5, 'y': 0.5, 'scale': 1, 'opacity': 1, 'rotation': 0, 'keyframes': {'x': [{'t': 0, 'v': 0.2}, {'t': 1, 'v': 0.8}]}}}
        still = self.shot('switch-motion-off.mp4', bypass=['motion'], **moving)
        self.assertLess(np.abs(still.astype(int) - plain.astype(int)).mean(), 2)
        old_film = {'intensity': 0.8, 'grain': 0.7, 'scratches': 0.6, 'dust': 0.5, 'weave': 0.4}
        aged = self.shot('switch-old-film.mp4', old_film=old_film)
        clean_again = self.shot('switch-old-film-off.mp4', old_film=old_film, bypass=['old_film'])
        self.assertGreater(np.abs(aged.astype(int) - plain.astype(int)).mean(), 2)
        self.assertLess(np.abs(clean_again.astype(int) - plain.astype(int)).mean(), 2)
        signal = {'mode': 'vhs', 'intensity': 0.9, 'rgb_split': 0.8, 'jitter': 0.7, 'scanlines': 0.7, 'noise': 0.6}
        damaged = self.shot('switch-signal.mp4', signal_damage=signal)
        signal_off = self.shot('switch-signal-off.mp4', signal_damage=signal, bypass=['signal_damage'])
        self.assertGreater(np.abs(damaged.astype(int) - plain.astype(int)).mean(), 2)
        self.assertLess(np.abs(signal_off.astype(int) - plain.astype(int)).mean(), 2)
        lens = {'mode': 'raindrops', 'intensity': 0.9, 'amount': 0.7, 'refraction': 0.8, 'softness': 0.4}
        wet = self.shot('switch-lens.mp4', lens_surface=lens)
        dry = self.shot('switch-lens-off.mp4', lens_surface=lens, bypass=['lens_surface'])
        self.assertGreater(np.abs(wet.astype(int) - plain.astype(int)).mean(), 1)
        self.assertLess(np.abs(dry.astype(int) - plain.astype(int)).mean(), 2)
        splash = {'color': '#d52836', 'intensity': 1, 'tolerance': 0.12, 'softness': 0.08}
        selective = self.shot('switch-colour-splash.mp4', colour_splash=splash)
        splash_off = self.shot('switch-colour-splash-off.mp4', colour_splash=splash, bypass=['colour_splash'])
        self.assertGreater(np.abs(selective.astype(int) - plain.astype(int)).mean(), 1)
        self.assertLess(np.abs(splash_off.astype(int) - plain.astype(int)).mean(), 2)
        dreamy = {'intensity': 0.8, 'softness': 0.7, 'warmth': 0.5}
        glowing = self.shot('switch-dreamy-glow.mp4', dreamy_glow=dreamy)
        glow_off = self.shot('switch-dreamy-glow-off.mp4', dreamy_glow=dreamy, bypass=['dreamy_glow'])
        self.assertGreater(np.abs(glowing.astype(int) - plain.astype(int)).mean(), 1)
        self.assertLess(np.abs(glow_off.astype(int) - plain.astype(int)).mean(), 2)
        pulse = {'strength': 1, 'size': 0.12, 'bpm': 120, 'offset': 0}
        pulsing = self.shot('switch-beat-pulse.mp4', beat_pulse=pulse)
        pulse_off = self.shot('switch-beat-pulse-off.mp4', beat_pulse=pulse, bypass=['beat_pulse'])
        self.assertGreater(np.abs(pulsing.astype(int) - plain.astype(int)).mean(), 0.3)
        self.assertLess(np.abs(pulse_off.astype(int) - plain.astype(int)).mean(), 2)
        saved = Timeline.model_validate({'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'items': [{'id': 'a', 'media_id': 96, 'start': 0, 'in': 0, 'out': 1, 'look': 'mono', 'bypass': ['look']}]}]})
        self.assertEqual(saved.layers[0].items[0].look, 'mono')

    def test_a_switched_off_background_needs_no_person_mask(self):
        data = {'format': self.FORMAT, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [{'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 1, 'cutout': 'remove', 'bypass': ['background']}]}]}
        self.assertTrue(self.render(data, 'switch-background-off.mp4').is_file())  # No masks callback: it would raise if a mask were needed.


if __name__ == '__main__':
    unittest.main()
