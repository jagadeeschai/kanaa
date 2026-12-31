"""Memory gallery: the camera looks at every photo whole and long enough, wide or tall, and the photos keep their colours."""
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from app.services import memory_gallery_service as gallery
from app.services.timeline_schema import Timeline

SHAPES = [(1536, 1024), (1000, 1500), (1200, 1200), (3000, 1000), (900, 2000)]
WIDE, TALL, SQUARE = (1920, 1080), (1080, 1920), (1080, 1080)


def photos(count: int) -> list[dict]:
    return [{'path': f'/p/{n}.jpg', 'width': SHAPES[n % 5][0], 'height': SHAPES[n % 5][1]} for n in range(count)]


def on_frame(point, camera, aspect):
    """Where a point of the air is on the frame (-1 to 1 each way), as `toCamera` and `seen` in memory_gallery.swift."""
    x, y, z, yaw, pitch, _ = camera
    dx, dy, dz = point[0] - x, point[1] - y, point[2] - z
    across, on = dx * math.cos(yaw) - dz * math.sin(yaw), dx * math.sin(yaw) + dz * math.cos(yaw)
    up, ahead = dy * math.cos(pitch) - on * math.sin(pitch), dy * math.sin(pitch) + on * math.cos(pitch)
    return 2 * across / ahead / aspect, 2 * up / ahead, ahead


class Plan(unittest.TestCase):
    def test_every_photo_is_seen_whole_sharp_and_large_for_long_enough(self):
        for size in (WIDE, TALL, SQUARE):
            for count, each in ((3, 2.2), (5, 3.4), (12, 6.0)):
                seconds, aspect = gallery.length_for(count, True, each), size[0] / size[1]
                plan = gallery.plan(photos(count), 'நாம்', seconds, 30, *size)
                self.assertEqual(len(plan['frames']), round(seconds * 30))
                for n, card in enumerate(plan['prints']):
                    seen = 0
                    edge = 2 * gallery.EDGE * max(card['wide'], card['tall'])
                    corners = [[card['at'][0] + a * (card['wide'] + edge) / 2 * math.cos(card['yaw']), card['at'][1] + b * (card['tall'] + edge) / 2, card['at'][2] - a * (card['wide'] + edge) / 2 * math.sin(card['yaw'])] for a in (-1, 1) for b in (-1, 1)]
                    for frame in plan['frames']:
                        camera = frame['cameras'][len(frame['cameras']) // 2]
                        spots = [on_frame(corner, camera, aspect) for corner in corners]
                        middle = on_frame(card['at'], camera, aspect)
                        whole = all(spot[2] > 0 and abs(spot[0]) <= 1 and abs(spot[1]) <= 1 for spot in spots)
                        large = max(max(abs(spot[0]) for spot in spots), max(abs(spot[1]) for spot in spots)) > .72
                        seen += whole and large and abs(frame['focus'] - middle[2]) < .15
                    self.assertGreater(seen / 30, each * .45, (size, count, n))

    def test_nothing_stands_before_the_photo_it_looks_at(self):
        # Wide photos in a tall frame: the camera stands so far off that the photo before could be in its way.
        for size in (WIDE, TALL, SQUARE):
            for shapes in ([(3000, 1000)] * 4, [(1536, 1024)] * 4, SHAPES[:4]):
                seconds = gallery.length_for(4, False)
                plan = gallery.plan([{'path': 'x', 'width': w, 'height': h} for w, h in shapes], '', seconds, 30, *size)
                for n in range(1, 4):
                    frame = plan['frames'][round((gallery.OPENING + gallery.EACH * (n + gallery.LOOKS / 2)) * 30)]
                    camera = frame['cameras'][0]
                    own = on_frame(plan['prints'][n]['at'], camera, 1)[2]
                    for other in plan['prints'][:n] + plan['prints'][n + 1:]:
                        half = other['wide'] / 2 + gallery.EDGE * max(other['wide'], other['tall'])
                        ends = [on_frame([other['at'][0] + a * half * math.cos(other['yaw']), other['at'][1], other['at'][2] - a * half * math.sin(other['yaw'])], camera, 1)[2] for a in (-1, 1)]
                        self.assertTrue(max(ends) < .05 or min(ends) > own, (size, shapes, n))

    def test_the_camera_never_jumps(self):
        for count in (3, 20):
            plan = gallery.plan(photos(count), '', gallery.length_for(count, False), 30, *WIDE)
            track = np.array([frame['cameras'][len(frame['cameras']) // 2] for frame in plan['frames']])
            speed = np.diff(track, axis=0) * 30
            self.assertLess(np.abs(np.diff(speed[:, :3], axis=0)).max(), 1.2)
            self.assertLess(np.abs(np.diff(speed[:, 3], axis=0)).max(), .3)
            self.assertIsNone(plan['words'])

    def test_the_words_are_on_the_frame_at_the_start_and_the_end(self):
        for size in (WIDE, TALL):
            plan = gallery.plan(photos(4), 'நம் நினைவுகள்', gallery.length_for(4, True), 30, *size)
            shown = [frame for frame in plan['frames'] if frame['words'] > .9 and frame['fade'] > .9]
            self.assertGreater(sum(frame['seconds'] < 5 for frame in shown), 30)
            self.assertGreater(sum(frame['seconds'] > 10 for frame in shown), 30)
            for frame in shown:
                x, y, ahead = on_frame(plan['words']['at'], frame['cameras'][0], size[0] / size[1])
                if frame['seconds'] > 10 or frame['seconds'] < 2.1:
                    self.assertLess(abs(x) + plan['words']['wide'] / ahead / (size[0] / size[1]), 1)
                    self.assertLess(abs(y) + plan['words']['tall'] / ahead, 1)

    def test_what_cannot_be_made_is_refused(self):
        for count, seconds, style in ((2, 20, 'lamps'), (21, 90, 'lamps'), (4, 5, 'lamps'), (4, 60, 'lamps'), (4, 18, 'noon')):
            with self.assertRaises(ValueError):
                gallery.plan(photos(count), '', seconds, 30, *WIDE, style)

    def test_other_photos_another_order_or_other_words_have_a_video_of_their_own(self):
        name = lambda photos=('a', 'b', 'c'), words='', style='lamps', width=1920: gallery.target_path(list(photos), words, 18, 30, width, 1080, style).name  # noqa: E731
        self.assertEqual(name(), name(words='  '))
        self.assertEqual(len({name(), name(('b', 'a', 'c')), name(words='x'), name(style='rose'), name(width=1080)}), 5)
        self.assertTrue(name().startswith('gallery-'), 'Media keeps it with what Kanaa makes')

    def test_captions_have_paper_under_every_photo_and_are_written_as_it_is_seen(self):
        for size in (WIDE, TALL):
            seconds, aspect = gallery.length_for(5, False), size[0] / size[1]
            plan = gallery.plan(photos(5), '', seconds, 30, *size, captions=['கவின்', '', 'x' * 60])
            self.assertEqual([card['note'] for card in plan['prints']], ['கவின்', '', 'x' * gallery.CAPTION, '', ''])
            for n, card in enumerate(plan['prints']):
                edge = gallery.EDGE * max(card['wide'], card['tall'])
                frame = plan['frames'][round((gallery.OPENING + gallery.EACH * (n + gallery.LOOKS / 2)) * 30)]
                for across, up in ((-1, -1), (1, -1), (-1, 1), (1, 1)):  # The whole paper, its foot too.
                    out, high = across * (card['wide'] / 2 + edge), up * (card['tall'] / 2 + plan['foot'] * (card['tall'] if plan['foot'] < .1 else 1) / 2 + edge)
                    x, y, ahead = on_frame([card['at'][0] + out * math.cos(card['yaw']), card['at'][1] + high, card['at'][2] - out * math.sin(card['yaw'])], frame['cameras'][0], aspect)
                    self.assertTrue(ahead > 0 and abs(x) < 1 and abs(y) < 1, (size, n, x, y))
                self.assertLess(card['writes'], gallery.OPENING + gallery.EACH * (n + .3))
        bare = gallery.plan(photos(3), '', 16, 30, *WIDE, captions=['', ' '])
        self.assertEqual(bare, gallery.plan(photos(3), '', 16, 30, *WIDE), 'without any it is as it was')

    def test_without_captions_a_gallery_keeps_the_name_it_had(self):
        name = lambda *captions: gallery.target_path(['a', 'b', 'c'], '', 18, 30, 1920, 1080, 'lamps', *captions).name  # noqa: E731
        self.assertEqual({name(), name([]), name(['', ' '])}, {name(None)})
        self.assertNotEqual(name(['2019']), name())
        self.assertNotEqual(name(['2019']), name(['', '2019']))

    def test_the_link_is_kept_on_the_clip(self):
        link = {'photos': [3, 1, 2], 'words': 'நாம்', 'style': 'moon', 'captions': ['கவின்', '', '2019']}
        kept = Timeline.model_validate({'version': 2, 'format': {'width': 1920, 'height': 1080, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [
            {'id': 'a', 'media_id': 9, 'start': 0, 'in': 0, 'out': 20, 'speed': 1, 'gallery': link}]}]})
        self.assertEqual(kept.model_dump(by_alias=True)['layers'][0]['items'][0]['gallery'], link | {'beats': None, 'hold': None, 'back': None, 'over': None, 'printed': None})


@unittest.skipUnless(shutil.which('node'), 'needs Node.js')
class Alike(unittest.TestCase):
    def test_the_page_and_the_maker_agree_on_the_lengths(self):
        page = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'gallery.ts'
        code = f"const g = await import('{page.as_uri()}'); console.log(JSON.stringify([3, 8, 20].flatMap((n) => ['', 'x'].flatMap((w) => [g.galleryLength(n, w, 3.4), g.eachIn(n, w, 60)]))))"
        said = subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, check=True).stdout
        ours = [value for count in (3, 8, 20) for words in (False, True) for value in (gallery.length_for(count, words, 3.4), gallery.each_for(count, words, 60))]
        np.testing.assert_allclose([float(value) for value in said.strip().strip('[]').split(',')], ours, atol=.002)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('swiftc'), 'needs FFmpeg and Swift')
class Drawn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import cv2
        cls.folder = tempfile.TemporaryDirectory()
        cls.at = Path(cls.folder.name)
        cls.colours = [(40, 60, 200), (60, 170, 70), (190, 110, 40)]
        cls.photos = []
        for n, colour in enumerate(cls.colours):
            cv2.imwrite(str(cls.at / f'{n}.png'), np.full((400, 600, 3), colour, np.uint8))
            cls.photos.append({'path': str(cls.at / f'{n}.png'), 'width': 600, 'height': 400})
        cls.seconds = gallery.length_for(3, True, 2.4)
        cls.made = gallery.make(cls.at / 'gallery.mp4', cls.photos, 'நாம்', cls.seconds, 30, 640, 360)
        raw = subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-i', str(cls.made), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, check=True).stdout
        cls.frames = np.frombuffer(raw, np.uint8).reshape(-1, 360, 640, 3).astype(float)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_each_photo_is_shown_in_its_own_colours(self):
        self.assertEqual(len(self.frames), round(self.seconds * 30))
        for n, colour in enumerate(self.colours):
            when = gallery.OPENING_WORDS + 2.4 * n + 2.4 * gallery.LOOKS / 2
            middle = np.median(self.frames[round(when * 30)][130:230, 240:400], axis=(0, 1))
            np.testing.assert_allclose(middle, colour, atol=9, err_msg=str(n))

    def test_it_comes_out_of_the_dark_and_goes_back(self):
        self.assertLess(self.frames[0].mean(), 5)
        self.assertLess(self.frames[-1].mean(), 5)
        self.assertGreater(np.percentile(self.frames[60][20:140].max(axis=2), 99), 180, 'lamps and words')

    def test_stopping_leaves_nothing(self):
        from app.services.job_service import JobCancelled
        with self.assertRaises(JobCancelled):
            gallery.make(self.at / 'stopped.mp4', self.photos, '', gallery.length_for(3, False), 30, 640, 360, should_cancel=lambda: True)
        self.assertEqual(list(self.at.glob('stopped*')), [])


class Route(unittest.TestCase):
    def setUp(self):
        from app.main import app
        self.client = TestClient(app)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'a.jpg'
        self.path.write_bytes(b'photo')
        self.whole = {'photos': [1, 2, 3], 'words': '', 'style': 'rose', 'seconds': 16, 'format': {'width': 1280, 'height': 720, 'fps': 30}}

    def ask(self, kind='image', **changes):
        with patch('app.api.timeline_routes.get_media', side_effect=lambda media_id: {'id': media_id, 'media_type': kind, 'absolute_path': str(self.path), 'width': 600, 'height': 400}), \
                patch('app.api.timeline_routes.enqueue_render', return_value='job-1') as asked:
            return self.client.post('/api/memory-gallery', json={**self.whole, **changes}), asked

    def test_what_is_wrong_is_said_plainly(self):
        for wrong in ({'photos': [1, 2]}, {'photos': 'all'}, {'style': 'noon'}, {'seconds': 4}, {'seconds': 90}, {'format': {}}, {'words': 'x' * 81}, {'captions': ['x' * 41]}, {'captions': 'x'}):
            made, asked = self.ask(**wrong)
            if wrong == {'format': {}}:
                continue  # The usual size.
            self.assertEqual(made.status_code, 400, wrong)
            asked.assert_not_called()
        self.assertIn('not a photo', self.ask(kind='video')[0].json()['detail'])
        self.path.unlink()
        self.assertIn('missing', self.ask()[0].json()['detail'])

    def test_a_good_one_becomes_a_job(self):
        made, asked = self.ask()
        self.assertEqual((made.status_code, made.json()), (200, {'status': 'preparing', 'job_id': 'job-1'}))
        self.assertEqual(asked.call_args.args[0], 'memory_gallery')


if __name__ == '__main__':
    unittest.main()
