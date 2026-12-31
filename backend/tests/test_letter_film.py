"""Scenes in the letters: the wall, the camera over it, and the title the scenes end up in."""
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
from app.services import letter_film_service as letters
from app.services.timeline_schema import GalleryLink

WIDE, TALL = (1920, 1080), (1080, 1920)


def photos(count: int) -> list[dict]:
    return [{'path': f'/p/{n}.jpg'} for n in range(count)]


class Plan(unittest.TestCase):
    def test_every_stop_fills_the_frame_when_the_camera_is_there_and_quicker_each_time(self):
        for size in (WIDE, TALL):
            for count, run in ((3, 3.0), (12, 8.0), (40, 14.0)):
                plan, at = letters.plan(photos(count), 'தமிழ்', letters.length_for(run), 30, *size), letters.arrivals(count, run)
                self.assertEqual(plan['near'], len(at))
                half, aspect = len(plan['wall']) // 2, size[0] / size[1]
                for n, when in enumerate(at):
                    until = at[n + 1] if n + 1 < len(at) else run
                    frame = plan['frames'][round((when + (until - when) * .3) * 30)]
                    x, y, away, *_ = frame['cameras'][len(frame['cameras']) // 2]
                    column, row = round(x / aspect), round(-y)
                    self.assertEqual(plan['wall'][row + half][column + half], n, (size, count, n))
                    self.assertLess(away, 1.15)
                gaps = np.diff([*at, run])
                self.assertTrue((np.diff(gaps) < 1e-3).all(), 'faster and faster')

    def test_it_keeps_the_songs_beat(self):
        beats = [.1 + .5 * n for n in range(40)]
        at = letters.arrivals(20, 9.0, beats)
        for when in at[1:]:
            self.assertLess(min(abs(when - half / 2 * .5 - .1) for half in range(90)), 1e-3)
        self.assertGreater(np.diff(at).min(), .19)
        self.assertGreater(len(at), 8)

    def test_no_photo_hangs_beside_itself(self):
        for count in (9, 24, 40):
            wall = np.array(letters.wall(count, min(count, letters.VISITS)))
            self.assertEqual(set(wall.ravel()), set(range(count)))
            for down, across in ((0, 1), (1, 0)):
                self.assertFalse((wall[down:, across:] == wall[:len(wall) - down, :len(wall) - across]).any(), count)

    def test_the_camera_never_jumps_and_ends_on_the_whole_title(self):
        plan = letters.plan(photos(30), 'உடனே விழி தமிழா!', letters.length_for(8, 6), 30, *WIDE, hold=6)
        track = np.array([frame['cameras'][len(frame['cameras']) // 2] for frame in plan['frames']])
        self.assertLess(np.abs(np.diff(track[:, 2])).max(), .25)
        self.assertLess(np.abs(np.diff(track[:, 3:], axis=0)).max(), .03)
        last = plan['frames'][-60]
        self.assertEqual((last['written'], last['turned'], last['fade']), (1, 1, 1))
        self.assertLess(abs(track[-60][3]), .01, 'seen straight on')
        self.assertLess(letters.FAR / track[-1][2] * letters.WIDE, .95, 'and not grown off the frame')
        self.assertEqual(plan['lines'], ['உடனே விழி', 'தமிழா!'])
        rush = lambda when: plan['frames'][round(when * 30)]['rush']  # noqa: E731
        self.assertEqual((rush(1), rush(7.5), rush(8 + letters.BACK / 2)), (0, 1, 0), 'photos have their own light once they stop rushing')

    def test_drawing_back_can_be_slow_past_a_portrait_painted_on_the_wall(self):
        run, slow = 5.0, 8.6
        seconds = letters.length_for(run, 3, slow)
        self.assertAlmostEqual(letters.run_for(seconds, 3, slow), run)
        plan = letters.plan(photos(30), 'தமிழ்', seconds, 30, *WIDE, hold=3, back=slow, over='/p/poet.png')
        away = [frame['cameras'][len(frame['cameras']) // 2][2] for frame in plan['frames']]
        self.assertGreater(away[round((run + 2) * 30)], 2.3, 'most of the way at once')
        self.assertLess(away[round((run + 6) * 30)], letters.FAR * .9, 'and the rest slowly')
        painted, written = [frame['painted'] for frame in plan['frames']], [frame['written'] for frame in plan['frames']]
        self.assertEqual((painted[round(run * 30)], max(painted)), (0, 1))
        self.assertLess(max(min(one, two) for one, two in zip(painted, written)), .05, 'gone before the words are lit')
        middle = plan['frames'][round((run + slow / 2) * 30)]['cameras'][0]
        x, y = letters.on_wall(middle, .5, .43, 16 / 9)
        self.assertLess(math.hypot(x - plan['overAt'][0], y - plan['overAt'][1]), .05, 'in the middle of the frame')
        self.assertFalse(any(frame['painted'] for frame in letters.plan(photos(30), 'x', seconds, 30, *WIDE, hold=3, back=slow)['frames']))
        with self.assertRaises(ValueError):
            letters.plan(photos(30), 'x', 30, 30, *WIDE, back=20)

    def test_printed_photos_get_their_border_as_the_camera_leaves_them(self):
        plan = letters.plan(photos(30), 'தமிழ்', letters.length_for(8), 30, *WIDE, printed=True)
        there = [frame['printed'] for frame in plan['frames']]
        self.assertEqual(max(there[:round(7.8 * 30)]), 0)
        self.assertEqual(min(there[round(9 * 30):]), 1)
        self.assertTrue((np.diff(there) >= 0).all())
        self.assertFalse(any(frame['printed'] for frame in letters.plan(photos(30), 'x', letters.length_for(8), 30, *WIDE)['frames']))

    def test_what_cannot_be_made_is_refused(self):
        for count, words, seconds, style in ((2, 'x', 16, 'red'), (41, 'x', 16, 'red'), (5, ' ', 16, 'red'), (5, 'x', 9, 'red'), (5, 'x', 30, 'red'), (5, 'x', 16, 'lamps')):
            with self.assertRaises(ValueError):
                letters.plan(photos(count), words, seconds, 30, *WIDE, style)
        with self.assertRaises(ValueError):
            GalleryLink(photos=list(range(21)), style='lamps')
        GalleryLink(photos=list(range(40)), style='gold', words='x', beats=[0, .5], hold=8)

    def test_each_has_a_video_of_its_own(self):
        name = lambda *more, **how: letters.target_path(['a', 'b', 'c'], 'x', 16, 30, 1920, 1080, 'red', *more, **how).name  # noqa: E731
        self.assertEqual(name(), name([], letters.HELD))
        self.assertEqual(len({name(), name([1.0]), name(None, 5.0), name(back=8.0), name(over='d'), name(printed=True)}), 6)
        self.assertTrue(name().startswith('letters-'), 'Media keeps it with what Kanaa makes')


@unittest.skipUnless(shutil.which('node'), 'needs Node.js')
class Alike(unittest.TestCase):
    def test_the_page_and_the_maker_agree_on_the_lengths(self):
        page = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'timeline' / 'gallery.ts'
        code = f"const g = await import('{page.as_uri()}'); console.log(JSON.stringify([g.galleryLength(30, 'x', 0, 'letters'), g.pullsBack({{ hold: 5, back: 4 }}, 20)]))"
        ending, back = [float(value) for value in subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, check=True).stdout.strip().strip('[]').split(',')]
        self.assertAlmostEqual(ending, letters.ENDING)
        self.assertAlmostEqual(back, letters.run_for(20, 5, 4) + 1)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('swiftc'), 'needs FFmpeg and Swift')
class Drawn(unittest.TestCase):
    def test_the_scenes_then_the_title_with_nothing_round_it(self):
        import cv2
        colours = [(40, 60, 200), (60, 170, 70), (190, 110, 40), (40, 170, 190)]
        with tempfile.TemporaryDirectory() as folder:
            at = Path(folder)
            given = []
            for n, colour in enumerate(colours):
                cv2.imwrite(str(at / f'{n}.png'), np.full((400, 600, 3), colour, np.uint8))
                given.append({'path': str(at / f'{n}.png')})
            seconds = letters.length_for(3.2)
            made = letters.make(at / 'letters.mp4', given, 'தமிழ்', seconds, 30, 640, 360)
            raw = subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-i', str(made), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, check=True).stdout
        frames = np.frombuffer(raw, np.uint8).reshape(-1, 360, 640, 3).astype(float)
        self.assertEqual(len(frames), round(seconds * 30))
        arrived = letters.arrivals(4, 3.2)
        np.testing.assert_allclose(np.median(frames[round((arrived[0] + .4) * 30)], axis=(0, 1)), colours[0], atol=8)
        for n in range(1, len(arrived)):
            middle = np.median(frames[math.ceil((arrived[n] + .12) * 30)], axis=(0, 1))
            self.assertEqual(int(np.argmax(middle)), int(np.argmax(colours[n])), n)
        title = frames[round((seconds - 1.2) * 30)]
        self.assertLess(title[:12].max(), 25, 'dark round it')
        blue, green, red = title[title.max(axis=2) > 120].mean(axis=0)
        self.assertTrue(red > 2 * green and red > 2 * blue)
        self.assertGreater((title[..., 2] > 120).mean(), .05)
        self.assertLess(frames[-1].mean(), 5)


class Route(unittest.TestCase):
    def test_it_is_asked_for_as_the_galleries_are(self):
        from app.main import app
        init_db()
        client = TestClient(app)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'a.jpg'
            path.write_bytes(b'photo')
            good = {'photos': list(range(1, 31)), 'words': 'தமிழ்', 'style': 'red', 'seconds': 16, 'beats': [0, .5, 1.0], 'format': {'width': 1280, 'height': 720, 'fps': 30}}
            with patch('app.api.timeline_routes.get_media', side_effect=lambda media_id: {'id': media_id, 'media_type': 'image', 'absolute_path': str(path), 'width': 600, 'height': 400}), \
                    patch('app.api.timeline_routes.enqueue_render', return_value='job-1') as asked:
                for wrong in ({'words': ' '}, {'seconds': 9}, {'seconds': 40}, {'beats': ['x']}, {'photos': list(range(41))}):
                    self.assertEqual(client.post('/api/memory-gallery', json={**good, **wrong}).status_code, 400, wrong)
                asked.assert_not_called()
                self.assertEqual(client.post('/api/memory-gallery', json=good).json(), {'status': 'preparing', 'job_id': 'job-1'})
                with patch('app.api.timeline_routes.photo_focus', return_value={'x': .3, 'y': .4}), patch.object(letters, 'make', return_value=path) as made, patch('app.api.timeline_routes.index_media', return_value={'id': 7}):
                    self.assertEqual(asked.call_args.args[2](lambda: False)['media_id'], 7)
                self.assertEqual(made.call_args.args[1][0]['focus'], [.3, .4])


if __name__ == '__main__':
    unittest.main()
