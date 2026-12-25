"""Weather, light and dust in a real video (video_magic_service), on a made scene where the right answer is known: somebody in
plain magenta walks along a patterned wall while the camera pans over it. A small script stands in for Apple's person finder."""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from fastapi.testclient import TestClient

from app.main import app
from app.services import living_picture_service as living
from app.services import video_magic_service as magic
from app.services.media_probe import MediaFacts, probe_video
from app.services.timeline_schema import MagicLink

WIDTH, HEIGHT, FPS, SECONDS = 640, 360, 24, 4
FINDER = """import sys
import numpy as np
w, h = int(sys.argv[1]), int(sys.argv[2])
while len(data := sys.stdin.buffer.read(w * h * 3)) == w * h * 3:
    p = np.frombuffer(data, np.uint8).reshape(h, w, 3).astype(int)
    sys.stdout.buffer.write((((p[..., 0] > 150) & (p[..., 1] < 90) & (p[..., 2] > 150)) * 255).astype(np.uint8).tobytes())
    sys.stdout.buffer.flush()
"""


def wall(seed: int = 3) -> np.ndarray:
    """A wide wall with something to follow everywhere and nothing magenta in it."""
    import cv2
    rng = np.random.default_rng(seed)
    out = cv2.resize(rng.integers(60, 170, (12, 26, 1), np.uint8), (1040, 460), interpolation=cv2.INTER_CUBIC)
    out = np.repeat(out[..., None] if out.ndim == 2 else out, 3, axis=2).copy()
    for _ in range(260):
        x, y, r = rng.integers(0, 1040), rng.integers(0, 460), rng.integers(3, 9)
        shade = int(rng.integers(20, 230))
        cv2.circle(out, (int(x), int(y)), int(r), (shade, shade, int(shade * 0.8)), -1)
    return cv2.GaussianBlur(out, (0, 0), 0.8)


def scene(index: int) -> tuple[np.ndarray, np.ndarray]:
    """A frame as filmed, and the same without the person."""
    left, top = 60 + index * 2, 40 + round(6 * np.sin(index / 9))
    empty = WALL[top:top + HEIGHT, left:left + WIDTH]
    frame = empty.copy()
    x = 250 + index  # Walks on, over what the camera has shown before.
    frame[90:330, x:x + 90] = (225, 30, 225)
    return frame, empty


WALL = wall()


class Following(unittest.TestCase):
    def test_the_largest_figure_is_followed_past_a_smaller_one(self):
        masks = np.zeros((20, 60, 100), np.uint8)
        for k in range(20):
            masks[k, 20:50, 10 + k:22 + k] = 255  # The one it is for.
            masks[k, 30:40, 90 - k:94 - k] = 255
        found = magic.followed(masks)
        for k in range(8):
            self.assertTrue(found[k, 30, 15 + k])
            self.assertFalse(found[k, 35, 91 - k])

    def test_two_who_walk_apart_are_both_still_followed(self):
        masks = np.zeros((30, 60, 120), np.uint8)
        for k in range(30):
            masks[k, 15:50, 50 - k:60 - k] = 255
            masks[k, 15:50, 60 + k:68 + k] = 255
        found = magic.followed(masks)
        self.assertTrue(found[29, 30, 25] and found[29, 30, 92])

    def test_the_box_is_eased_and_a_gap_is_bridged(self):
        figure = np.zeros((30, 40, 40), bool)
        for k in range(30):
            if not 12 <= k <= 15:
                figure[k, 10:30, 5 + k // 2:15 + k // 2] = True
        found = magic.boxes(figure, 24)
        self.assertEqual(found.shape, (30, 4))
        self.assertLess(np.abs(np.diff(found[:, 0])).max(), 0.03)
        self.assertAlmostEqual(float(found[14, 1]), 0.25, places=2)

    def test_the_camera_is_followed_and_nothing_is_made_up_on_a_blank_wall(self):
        grey = WALL[..., 0]
        there = magic.step(grey[40:400, 60:700], grey[43:403, 65:705], np.full((360, 640), 255, np.uint8))
        self.assertAlmostEqual(there[0, 2], -5, delta=0.3)
        self.assertAlmostEqual(there[1, 2], -3, delta=0.3)
        blank = np.full((200, 300), 90, np.uint8)
        np.testing.assert_array_equal(magic.step(blank, blank, blank), np.eye(3))

    def test_what_is_painted_out_covers_them_and_spares_the_others(self):
        them, others = np.zeros((200, 300), np.uint8), np.zeros((200, 300), np.uint8)
        them[50:150, 100:140] = 255
        others[50:150, 146:180] = 255
        found = magic.hiding(them, others)
        self.assertEqual(int(found[60:140, 100:140].min()), 255)
        self.assertGreater(int(found[100, 97]), 200)
        self.assertEqual(int(found[100, 150]), 0)


class Choices(unittest.TestCase):
    def test_nothing_chosen_and_nonsense_are_refused(self):
        for bad in (('none', 0.5, 'none', 'none'), ('hail', 0.5, 'none', 'none'), ('snow', 2, 'none', 'none'), ('snow', 0.5, 'green', 'none'), ('none', 0.5, 'none', 'smoke')):
            with self.assertRaises(ValueError):
                magic.check(*bad)
        magic.check('snow', 0.6, 'none', 'none')

    def test_the_record_is_what_the_renderer_reads(self):
        self.assertEqual(magic.RECORD, 256)
        kept = {'camera': np.stack([np.eye(3), np.array([[1, 0, 0.1], [0, 1, 0], [0, 0, 1.0]])]), 'boxes': np.float32([[0.2, 0.1, 0.6, 0.9]] * 2), 'who': np.float32([0.7, 0.7])}
        table = magic.records(kept, {'frames': 2, 'fps': 24, 'light': [1, 0.9, 0.8], 'level': 0.4}, (1000, 500), 'snow', 0.6, 'ribbons-blue', 'none', 5.0)
        self.assertEqual(len(table), 2 * magic.RECORD)
        second = struct.unpack('<64f', table[magic.RECORD:])
        self.assertAlmostEqual(second[30], 100, places=3)  # The scene moved a tenth of the width to the right.
        self.assertEqual(second[16], magic.WEATHERS.index('snow'))
        self.assertEqual((second[26], second[27]), (1.0, float(living.HUES.index('blue'))))
        self.assertEqual([round(each) for each in second[22:26]], [200, 50, 600, 450])
        self.assertEqual(second[48:], (0.0,) * 16)  # No ring.
        rings = np.arange(32, dtype=np.float32).reshape(2, 16)
        ringed = magic.records(kept, {'frames': 2, 'fps': 24, 'light': [1, 0.9, 0.8], 'level': 0.4}, (1000, 500), 'none', 0.6, 'none', 'away-ring', 5.0, rings=rings)
        self.assertEqual(struct.unpack('<64f', ringed[magic.RECORD:])[48:], tuple(range(16, 32)))


@unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'Needs the Mac command line tools and FFmpeg.')
class Film(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.place = Path(cls.folder.name)
        cls.data = patch.object(magic.settings, 'data_dir', cls.place / 'data')
        cls.data.start()
        (cls.place / 'finder.py').write_text(FINDER)
        cls.finder = [sys.executable, str(cls.place / 'finder.py')]
        cls.source = cls.place / 'walk.mp4'
        write = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{WIDTH}x{HEIGHT}', '-r', str(FPS), '-i', '-', '-f', 'lavfi', '-i', f'sine=440:d={SECONDS}',
                                  '-shortest', '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264', '-crf', '8', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', str(cls.source)], stdin=subprocess.PIPE)
        for index in range(FPS * SECONDS):
            write.stdin.write(scene(index)[0].tobytes())
        write.stdin.close()
        write.wait()
        cls.facts = probe_video(cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.data.stop()
        cls.folder.cleanup()

    def made(self, **choices) -> np.ndarray:
        flat = lambda rgb: np.tile(np.linspace(0, 1, rgb.shape[0], dtype=np.float32)[:, None], (1, rgb.shape[1]))  # noqa: E731  The floor is near, the top far.
        video = magic.make(self.facts, 0, SECONDS, finder=self.finder, model=flat, **choices)
        self.video = video
        return self.frames(video)

    def frames(self, video: Path) -> np.ndarray:
        raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(video), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, HEIGHT, WIDTH, 3)

    def test_the_one_who_walks_blows_away_and_the_wall_behind_is_whole(self):
        found = self.made(to_dust='away')
        self.assertEqual(len(found), FPS * SECONDS)
        plain = self.frames(self.source)
        self.assertLess(np.abs(found[5].astype(int) - plain[5]).mean(), 2.5)  # As it was filmed, before.
        last = FPS * SECONDS - 3
        empty = scene(last)[1].astype(int)
        where = np.s_[95:325, 250 + last + 5:250 + last + 85]
        self.assertLess(np.abs(found[last][where].astype(int) - empty[where]).mean(), 9)  # The very wall that was behind them.
        middle = found[round(FPS * SECONDS * 0.5)][95:325, 250 + 48:250 + 48 + 90].astype(int)
        magenta = ((middle[..., 0] > 150) & (middle[..., 1] < 90)).mean()
        self.assertTrue(0.05 < magenta < 0.95, magenta)  # Half way through, some of them has gone.

    def test_ribbons_end_with_the_people_they_fly_round(self):
        found, alone = self.made(energy='ribbons-gold', to_dust='away'), self.made(to_dust='away')
        change = np.abs(found.astype(int) - alone).max(axis=3)
        self.assertGreater((change[30, 60:340, 200:460] > 30).mean(), 0.005)
        self.assertLess(change[-3].mean(), 1.5)

    def test_somebody_small_is_looked_for_again_close_up(self):
        asked = []
        real = subprocess.Popen

        def watch(command, *rest, **more):
            if command[:2] == self.finder:
                asked.append(tuple(int(each) for each in command[2:4]))
            return real(command, *rest, **more)
        with patch.object(magic.subprocess, 'Popen', side_effect=watch), patch.object(magic, 'CLOSE_UP', 0.9):
            folder = magic.study(self.facts, 0.5, 1.5, finder=self.finder, model=lambda rgb: np.zeros(rgb.shape[:2], np.float32) + 0.5)
        self.assertEqual(len(asked), 2)
        self.assertLess(asked[1][0] * asked[1][1], asked[0][0] * asked[0][1])
        mask = np.load(folder / 'study.npz')['masks'][6]
        where = 250 + 12 + 6  # Half a second in, and six frames.
        self.assertGreater(mask[120:300, where + 8:where + 82].mean(), 235)
        self.assertLess(mask[:, :where - 12].mean(), 3)

    def test_snow_stays_in_the_place_as_the_camera_pans_and_the_sound_is_kept(self):
        found, plain = self.made(weather='snow', amount=1.0), self.frames(self.source)
        bright = np.clip(found.astype(int) - plain, 0, 255).max(axis=3) > 40
        self.assertGreater(bright[40].mean(), 0.002)
        streams = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', str(self.video)], capture_output=True, text=True).stdout.split()
        self.assertEqual(sorted(streams), ['audio', 'video'])

    def test_light_goes_round_them_and_leaves_the_rest_alone(self):
        for energy in ('ribbons-blue', 'energy-gold'):
            found, plain = self.made(energy=energy), self.frames(self.source)
            change = np.abs(found[60].astype(int) - plain[60]).max(axis=2)
            near, far = change[60:340, 240:480], change[:, :60]
            self.assertGreater((near > 40).mean(), 0.01, energy)
            self.assertLess(far.mean(), 3, energy)

    def test_a_video_with_nobody_in_it_has_weather_but_no_light(self):
        nobody = [sys.executable, '-c', FINDER.replace('* 255', '* 0')]
        part = dict(finder=nobody, model=lambda rgb: np.zeros(rgb.shape[:2], np.float32) + 0.5)
        self.assertTrue(magic.make(self.facts, 0, 1, weather='rain', amount=0.5, **part).is_file())
        with self.assertRaisesRegex(ValueError, 'no person'):
            magic.make(self.facts, 0, 1, energy='ribbons-gold', **part)

    def test_another_choice_only_draws_again(self):
        self.made(weather='petals', amount=0.6)
        with patch.object(magic, 'followed', side_effect=AssertionError('studied again')):
            self.made(weather='leaves', amount=0.6)
        self.made(to_dust='away')
        with patch.object(magic, 'behind', side_effect=AssertionError('filled in again')):
            self.made(to_dust='away-gold', energy='energy-blue')


class Route(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'walk.mp4'
        self.path.write_bytes(b'video')

    def ask(self, facts=None, **changes):
        facts = facts or MediaFacts(path=self.path, media_type='video', width=1920, height=1080, duration=20, fps=30)
        with patch('app.api.timeline_routes.media_facts', return_value=facts), patch.object(magic, 'available', return_value=True), \
                patch('app.services.render_queue_service.enqueue_render', return_value='job-1') as asked:
            return self.client.post('/api/photos/7/magic', json={'start': 1, 'end': 5, 'weather': 'snow', 'amount': 0.6, 'energy': 'none', 'to_dust': 'none', **changes}), asked

    def test_a_part_is_put_in_the_queue(self):
        reply, asked = self.ask()
        self.assertEqual((reply.status_code, reply.json()), (200, {'status': 'preparing', 'job_id': 'job-1'}))
        self.assertEqual(asked.call_args.args[0], 'magic')

    def test_what_cannot_be_made_is_refused_in_plain_words(self):
        photo = MediaFacts(path=Path('/nowhere/a.jpg'), media_type='image', width=1920, height=1080, duration=None, fps=None)
        for changes, says in (({'end': 1.2}, 'half a second'), ({'end': 90}, None), ({'weather': 'none'}, 'Choose'), ({'weather': 'hail'}, 'Choose'), ({'start': 9}, 'part'), ({'facts': photo}, 'video')):
            reply, asked = self.ask(**changes)
            if says is None:
                self.assertEqual(reply.status_code, 200)  # Only as much as the video has.
                continue
            self.assertEqual(reply.status_code, 400, changes)
            self.assertIn(says, reply.json()['detail'])
            asked.assert_not_called()

    def test_a_project_keeps_it(self):
        link = {'original_media_id': 4, 'original_in': 2, 'original_out': 6, 'weather': 'snow', 'amount': 0.6, 'energy': 'ribbons-blue', 'to_dust': 'away-gold'}
        self.assertEqual(MagicLink(**link).model_dump(by_alias=True) | link, MagicLink(**link).model_dump(by_alias=True))
        with self.assertRaises(ValueError):
            MagicLink(**{**link, 'weather': 'hail'})
        ring = {**link, 'to_dust': 'form-ring', 'place': [9, 1.5]}
        self.assertEqual(MagicLink(**ring).model_dump(mode='json')['place'], [9, 1.5])
        self.assertIsNone(MagicLink(**link).place)


if __name__ == '__main__':
    unittest.main()
