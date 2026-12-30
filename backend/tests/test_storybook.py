"""Storybook: every photo is seen flat, whole and sharp on its page, the pages turn between them, and the photos keep their colours."""
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from app.db.database import init_db
from app.services import storybook_service as book

SHAPES = [(1536, 1024), (1000, 1500), (1200, 1200), (3000, 1000), (900, 2000)]
WIDE, TALL, SQUARE = (1920, 1080), (1080, 1920), (1080, 1080)


def photos(count: int) -> list[dict]:
    return [{'path': f'/p/{n}.jpg', 'width': SHAPES[n % 5][0], 'height': SHAPES[n % 5][1]} for n in range(count)]


def on_frame(point, camera, aspect):
    """Where a point is on the frame (-1 to 1 each way), as `toCamera` and `seen` in storybook.swift."""
    x, y, z, yaw, pitch, _ = camera
    dx, dy, dz = point[0] - x, point[1] - y, point[2] - z
    across, on = dx * math.cos(yaw) - dz * math.sin(yaw), dx * math.sin(yaw) + dz * math.cos(yaw)
    up, ahead = dy * math.cos(pitch) - on * math.sin(pitch), dy * math.sin(pitch) + on * math.cos(pitch)
    return 2 * across / ahead / aspect, 2 * up / ahead, ahead


class Plan(unittest.TestCase):
    def test_every_photo_is_seen_whole_sharp_large_and_on_a_page_that_lies_flat(self):
        for size in (WIDE, TALL, SQUARE):
            for count, each in ((3, 2.2), (4, 3.4), (7, 6.0)):
                seconds, aspect = book.length_for(count, True, each), size[0] / size[1]
                plan = book.plan(photos(count), 'நாம்', seconds, 30, *size, captions=['x'] * count)
                self.assertEqual(len(plan['frames']), round(seconds * 30))
                wide, _ = plan['page']
                for n, page in enumerate(plan['pages']):
                    side, seen = 1 if n % 2 == 0 else -1, 0
                    corners = [(side * wide / 2 + a * page['wide'] / 2, .06, page['up'] + b * page['tall'] / 2) for a in (-1, 1) for b in (-1, 1)]
                    corners += [(side * wide / 2, .06, page['up'] - page['tall'] / 2 - plan['foot'])]
                    for frame in plan['frames']:
                        turned = frame['turns'][0]
                        if turned[0] < 1 or any(value != (1 if sheet < (n + 1) // 2 else 0) for sheet, value in enumerate(turned[1:])):
                            continue
                        spots = [on_frame(corner, frame['cameras'][0], aspect) for corner in corners]
                        whole = all(abs(x) <= 1 and abs(y) <= 1 for x, y, _ in spots)
                        large = max(max(abs(x), abs(y)) for x, y, _ in spots) > .5  # A panorama is as wide as its page allows.
                        middle = on_frame((side * wide / 2, .06, 0), frame['cameras'][0], aspect)[2]
                        seen += whole and large and abs(frame['focus'] - middle) < .15
                    self.assertGreater(seen / 30, each * .38, (size, count, n))

    def test_it_begins_and_ends_closed_and_nothing_jumps(self):
        for count in (3, 4, 20):
            plan = book.plan(photos(count), '', book.length_for(count, False), 30, *WIDE)
            turns = np.array([frame['turns'][0] for frame in plan['frames']])
            track = np.array([frame['cameras'][0] for frame in plan['frames']])
            self.assertEqual(turns.shape[1], 1 + count // 2)
            self.assertFalse(turns[0].any() or turns[-30:].any())
            self.assertTrue((turns.max(axis=0) == 1).all())
            self.assertLess(np.abs(np.diff(turns, axis=0)).max(), .09)
            self.assertLess(np.abs(np.diff(np.diff(track, axis=0) * 30, axis=0)).max(), 1.2)
            # A sheet never lies over one that comes after it, nor turns before the cover is open.
            self.assertTrue((np.diff(turns[:, 1:], axis=1) <= 1e-9).all())
            self.assertFalse(turns[turns[:, 0] < .6, 1:].any())

    def test_what_cannot_be_made_is_refused(self):
        for count, seconds, style in ((2, 20, 'classic'), (21, 90, 'classic'), (4, 8, 'classic'), (4, 60, 'classic'), (4, 20, 'lamps')):
            with self.assertRaises(ValueError):
                book.plan(photos(count), '', seconds, 30, *WIDE, style)

    def test_what_is_different_has_a_video_of_its_own(self):
        name = lambda photos=('a', 'b', 'c'), words='', style='classic', width=1920, captions=None: book.target_path(list(photos), words, 18, 30, width, 1080, style, captions).name  # noqa: E731
        self.assertEqual(name(), name(words='  ', captions=['', ' ']))
        self.assertEqual(len({name(), name(('b', 'a', 'c')), name(words='x'), name(style='playful'), name(width=1080), name(captions=['x']), name(captions=['', 'x'])}), 7)
        self.assertTrue(name().startswith('storybook-'), 'Media keeps it with what Kanaa makes')


@unittest.skipUnless(shutil.which('node'), 'needs Node.js')
class Alike(unittest.TestCase):
    def test_the_page_and_the_maker_agree_on_the_lengths_and_when_the_pages_turn(self):
        page = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'gallery.ts'
        code = f"const g = await import('{page.as_uri()}'); const out = []; for (const n of [3, 8]) for (const w of ['', 'x']) {{ const long = g.galleryLength(n, w, 3, 'book'), b = g.bookTimes({{ photos: Array(n).fill(1), words: w }}, long); out.push(long, g.eachIn(n, w, 40, 'book'), b.lasts, b.back, b.closed, ...b.turns); }} console.log(JSON.stringify(out))"
        said = [float(value) for value in subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, check=True).stdout.strip().strip('[]').split(',')]
        ours = []
        for count in (3, 8):
            for words in (False, True):
                begin = book.OPENING_WORDS if words else book.OPENING
                turned = book.turning(count, begin, 3)
                fine = np.arange(0, book.length_for(count, words, 3), .001)
                turns = np.array([turned(when) for when in fine])
                starts = [fine[np.argmax(turns[:, 1 + sheet] > 0)] for sheet in range(count // 2)]
                lasts = fine[np.argmax(turns[:, 1] >= 1)] - starts[0]
                back = fine[len(fine) - 1 - np.argmax(turns[::-1, count // 2] >= 1)]
                closed = fine[len(fine) - 1 - np.argmax(turns[::-1, 0] > 0)]
                ours += [book.length_for(count, words, 3), book.each_for(count, words, 40), lasts, back, closed, *starts]
        np.testing.assert_allclose(said, ours, atol=.06)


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
        cls.seconds = book.length_for(3, False, 2.4)
        cls.made = book.make(cls.at / 'book.mp4', cls.photos, '', cls.seconds, 30, 640, 360, 'playful')
        raw = subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-i', str(cls.made), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, check=True).stdout
        cls.frames = np.frombuffer(raw, np.uint8).reshape(-1, 360, 640, 3).astype(float)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_each_photo_is_shown_in_its_own_colours(self):
        self.assertEqual(len(self.frames), round(self.seconds * 30))
        for n, colour in enumerate(self.colours):
            when = book.OPENING + 2.4 * n + 2.4 * book.LOOKS * .75
            middle = np.median(self.frames[round(when * 30)][120:220, 250:390], axis=(0, 1))
            np.testing.assert_allclose(middle, colour, atol=16, err_msg=str(n))

    def test_a_page_that_begins_to_lift_never_shows_the_one_under_it(self):
        # What has not left the pile yet lies on it, over the next photo.
        first = round((book.OPENING + 2.4 * book.LOOKS - .1) * 30)
        for frame in self.frames[first:first + 8]:
            middle = np.median(frame[120:220, 230:330], axis=(0, 1))
            self.assertGreater(middle[2], middle[0] + 60, 'still the red one')

    def test_it_comes_out_of_the_dark_and_goes_back(self):
        self.assertLess(self.frames[0].mean(), 5)
        self.assertLess(self.frames[-1].mean(), 5)


class Route(unittest.TestCase):
    def test_its_style_makes_it_a_book_and_the_captions_go_along(self):
        from app.main import app
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'a.jpg'
            path.write_bytes(b'photo')
            whole = {'photos': [1, 2, 3], 'words': 'நாம்', 'style': 'wedding', 'captions': ['2019'], 'seconds': 20, 'format': {'width': 1280, 'height': 720, 'fps': 30}}
            with patch('app.api.timeline_routes.get_media', side_effect=lambda media_id: {'id': media_id, 'media_type': 'image', 'absolute_path': str(path), 'width': 600, 'height': 400}), \
                    patch('app.api.timeline_routes.enqueue_render', return_value='job-1') as asked, patch('app.api.timeline_routes.index_media', return_value={'id': 8}), \
                    patch.object(book, 'make', return_value=path) as made:
                init_db()
                client = TestClient(app)
                self.assertEqual(client.post('/api/memory-gallery', json=whole).json(), {'status': 'preparing', 'job_id': 'job-1'})
                self.assertEqual(asked.call_args.args[1], 'நாம் (storybook)')
                self.assertEqual(asked.call_args.args[2](lambda: False)['media_id'], 8)
                self.assertEqual(made.call_args.args[-1], ['2019'])
                self.assertTrue(made.call_args.args[0].name.startswith('storybook-'))
                self.assertIn('storybook', client.post('/api/memory-gallery', json={**whole, 'seconds': 9}).json()['detail'])


if __name__ == '__main__':
    unittest.main()
