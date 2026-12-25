"""Time that stands still round somebody (time_stop.py): which moment the world is at every frame, how it goes along with the
camera, and a made video. Its scene is test_video_magic's, with a green ball that rolls along the wall."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from app.services import time_stop
from app.services import video_magic_service as magic
from app.services.media_probe import MediaFacts, probe_video
from tests import test_video_magic as film

FPS = 30


class Times(unittest.TestCase):
    def test_it_slows_to_a_stand_holds_and_runs_again(self):
        times = time_stop.world(300, FPS, 90, 88, 2.0)
        self.assertEqual((times.first, times.runs), (80, 160))  # Slowing for 0.7 s about the moment chosen (to an even number of frames), then two seconds.
        np.testing.assert_array_equal(times.moment[:81], np.arange(81))
        np.testing.assert_array_equal(times.moment[100:160], 88)
        np.testing.assert_array_equal(times.moment[185:], np.arange(185, 300))
        self.assertTrue((times.calm[100:160] == 1).all() and times.calm[80] == 0 and times.calm[-1] == 0)
        self.assertTrue((np.diff(times.clock) >= -1e-9).all(), 'what falls never rises')
        self.assertLess(times.clock[159] - times.clock[100], 1e-6)  # It hangs in the air,
        self.assertAlmostEqual(times.clock[299] - times.clock[298], 1)  # and falls as before.

    def test_it_never_runs_back_or_on_whichever_moment_it_stands_at(self):
        for at in (0, 3, 9, 10, 90):
            for stands in time_stop.near(300, FPS, at):
                times = time_stop.world(300, FPS, at, int(stands), 1.0)
                self.assertTrue((np.diff(times.moment[:times.runs]) >= 0).all(), (at, stands))
                self.assertTrue((times.moment <= np.arange(300)).all(), (at, stands))
                self.assertEqual(times.moment[times.runs - 1], stands)
                self.assertEqual((times.first, times.runs), time_stop.world(300, FPS, at, at, 1.0)[3:])  # The sounds land where they were told to.

    def test_with_little_left_it_stands_to_the_end(self):
        for seconds in (4.0, 20.0):
            times = time_stop.world(150, FPS, 60, 60, seconds)
            self.assertEqual(times.runs, 150)
            self.assertEqual((times.moment[-1], times.calm[-1]), (60, 1))

    def test_it_stops_a_second_before_the_end_at_the_latest(self):
        known = {'frames': 150, 'fps': FPS}
        self.assertEqual([time_stop.frame_of(known, at) for at in (0, 2, 4.9, 60)], [0, 60, 119, 119])

    def test_a_clear_moment_is_stood_at_with_nobody_close_behind_them(self):
        sharp, crowded, may = np.ones(200), np.zeros(200), np.arange(96, 105)
        self.assertEqual(time_stop.best(sharp, crowded, may, 100), 100)
        sharp[98:103] = .5
        self.assertEqual(time_stop.best(sharp, crowded, may, 100), 97)
        crowded[97] = 1
        self.assertEqual(time_stop.best(sharp, crowded, may, 100), 103)

    def test_the_editor_knows_the_same_times(self):
        page = (Path(__file__).parents[2] / 'frontend/src/timeline/video-magic.ts').read_text()
        said = {key: float(value) for key, value in re.findall(r'(\w+): ([\d.]+)', re.search(r'export const STOP = \{(.*?)\}', page)[1])}
        self.assertEqual(said, {'stopping': time_stop.STOPPING, 'back': time_stop.BACK, 'room': time_stop.ROOM, 'least': time_stop.LEAST, 'end': time_stop.TO_END})
        holds = [float(each) for each in re.findall(r': ([\d.]+)', re.search(r'const HOLDS: .*? = \{(.*?)\}', page)[1])]
        self.assertTrue(all(time_stop.HOLDS[0] <= each <= time_stop.HOLDS[1] for each in holds) and max(holds) == time_stop.HOLDS[1], holds)


class Camera(unittest.TestCase):
    def test_a_walking_camera_is_found_though_a_quarter_of_the_places_say_something_else(self):
        luck = np.random.default_rng(4)
        x, y, near = luck.uniform(-.5, .5, 3000), luck.uniform(-.28, .28, 3000), luck.uniform(0, 1, 3000)
        true = np.array([.01, .004, 0, -.02, 0, .004, .03, .01, .08, 0, 0])
        moved = (time_stop.terms(x, y, near) @ true).T
        said = moved + luck.normal(0, .0004, moved.shape)
        said[:750] += (.05, -.03)
        found = time_stop.camera_move(x, y, near, said, 1920)
        off = np.hypot(*(time_stop.terms(x, y, near) @ found - moved.T)) * 1920
        self.assertLess(off.max(), 3)
        self.assertIsNone(time_stop.camera_move(x[:30], y[:30], near[:30], said[:30], 1920))

    def test_the_way_back_undoes_the_way_there(self):
        across, down = time_stop.places(30, 50)
        there = np.stack([1.5 + .03 * across, -.8 + .02 * down], -1).astype(np.float32)
        back = time_stop.undone(there, there)
        self.assertLess(np.abs(back)[3:-3, 3:-3].max(), .02)

    def test_only_those_who_stand_near_are_somebody_of_their_own(self):
        alone = np.zeros((200, 300), np.uint8)
        alone[60:160, 40:70], alone[20:44, 200:210] = 255, 255
        _, near, far = time_stop.figures(alone)
        self.assertEqual((len(near), len(far)), (1, 1))


class Held(unittest.TestCase):
    def test_a_far_patch_beside_them_is_ground_and_not_something_they_hold(self):
        own, sharp, near = np.zeros((360, 640), np.uint8), np.zeros((360, 640), np.uint8), np.full((180, 320), 60, np.uint8)
        own[100:360, 200:300] = sharp[100:360, 200:300] = 255
        near[50:180, 100:150] = 220
        them = own.copy()
        them[150:300, 300:360] = 255  # The floor behind them.
        them[60:220, 190:195] = 255  # A stick, too thin for the distances to tell.
        them[250:320, 140:200] = 255  # A bag at their side, as near as they are.
        near[125:160, 70:100] = 215
        them[40:100, 240:270] = sharp[40:100, 240:270] = 255  # An arm that is taken for far.
        found = magic.without_ground(them, own, sharp, near, 220.0, (640, 360)) > 127
        self.assertFalse(found[160:290, 312:355].any())
        for name, place in (('they', np.s_[110:360, 200:300]), ('stick', np.s_[60:220, 190:195]), ('bag', np.s_[255:315, 145:200]), ('arm', np.s_[45:100, 240:270])):
            self.assertTrue(found[place].all(), name)


class Asked(unittest.TestCase):
    plain = dict(weather='none', amount=0.6, energy='none', to_dust='none')

    def test_it_is_enough_by_itself_and_refused_in_plain_words_where_it_cannot_be(self):
        magic.check(**self.plain, seconds=4, freeze=(1, 2))
        for more, says in ((dict(seconds=1.2, freeze=(.2, 1)), 'second and a half'), (dict(seconds=4, freeze=(1, .1)), 'twenty seconds'), (dict(seconds=4, freeze=(1, 30)), 'twenty seconds'),
                           (dict(seconds=4, freeze=(1, 2), to_dust='away'), 'vanish or appear')):
            with self.assertRaisesRegex(ValueError, says):
                magic.check(**{**self.plain, **more})

    def test_another_moment_is_another_video_and_the_route_counts_from_the_part(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'walk.mp4'
            path.write_bytes(b'video')
            name = lambda freeze=None: magic.target_path(path, 1, 5, **self.plain, freeze=freeze).name  # noqa: E731
            self.assertEqual(len({name(), name((1, 2)), name((1.5, 2)), name((1, 3))}), 4)
            facts = MediaFacts(path=path, media_type='video', width=1920, height=1080, duration=20, fps=30)
            with patch('app.api.timeline_routes.media_facts', return_value=facts), patch.object(magic, 'available', return_value=True), \
                    patch.object(magic, 'target_path', wraps=magic.target_path) as named, patch('app.services.render_queue_service.enqueue_render', return_value='job-1'):
                ask = lambda freeze: TestClient(app).post('/api/photos/7/magic', json={'start': 1, 'end': 5, **self.plain, 'freeze': freeze})  # noqa: E731
                self.assertEqual(ask([2.5, 1.5]).status_code, 200)
                self.assertEqual(named.call_args.args[-1], (1.5, 1.5))
                for bad in ([2.5], 'x', [2.5, 'long'], [2.5, 0], None):
                    self.assertEqual(ask(bad).status_code, 400, bad)


@unittest.skipUnless(film.shutil.which('swiftc') and film.shutil.which('ffmpeg'), 'Needs the Mac command line tools and FFmpeg.')
class Made(unittest.TestCase):
    """The very video, drawn by the GPU."""
    tearDownClass = classmethod(film.Film.tearDownClass.__func__)
    made, frames = film.Film.made, film.Film.frames
    AT, HOLDS = 1.2, 1.2

    @staticmethod
    def ball(index: int, now: int) -> tuple[float, float]:
        """Where the ball of the moment `index` lies in the frame `now`: it rolls on along the wall, the camera pans."""
        return 440 + 1.5 * index - 2 * now, 55 - round(6 * np.sin(now / 9))

    @classmethod
    def setUpClass(cls):
        film.Film.setUpClass.__func__(cls)
        down, across = np.mgrid[:film.HEIGHT, :film.WIDTH]
        cls.source = cls.place / 'ball.mp4'
        write = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{film.WIDTH}x{film.HEIGHT}', '-r', str(film.FPS), '-i', '-', '-f', 'lavfi', '-i', f'sine=440:d={film.SECONDS}',
                                  '-shortest', '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264', '-crf', '8', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', str(cls.source)], stdin=subprocess.PIPE)
        for index in range(film.FPS * film.SECONDS):
            frame, (x, y) = film.scene(index)[0], cls.ball(index, index)
            frame[(across - x) ** 2 + (down - y) ** 2 < 14 ** 2] = (30, 220, 40)
            write.stdin.write(frame.tobytes())
        write.stdin.close()
        write.wait()
        cls.facts = probe_video(cls.source)

    def loud(self, video: Path) -> np.ndarray:
        """How loud every quarter of a second is."""
        raw = np.frombuffer(subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(video), '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True).stdout, np.float32)
        return np.sqrt((raw[:len(raw) // 4000 * 4000].reshape(-1, 4000) ** 2).mean(axis=1))

    def test_the_ball_stands_on_the_wall_while_they_walk_on_and_then_it_all_goes_on(self):
        found, plain = self.made(freeze=(self.AT, self.HOLDS)), self.frames(self.source)
        self.assertEqual(len(found), len(plain))
        times = time_stop.world(len(plain), film.FPS, round(self.AT * film.FPS), round(self.AT * film.FPS), self.HOLDS)
        self.assertLess(np.abs(found[5].astype(int) - plain[5]).mean(), 2.5)
        self.assertLess(np.abs(found[-3].astype(int) - plain[-3]).mean(), 2.5)

        def lies(frame: np.ndarray, wanted) -> tuple[float, float, int]:
            down, across = np.nonzero(wanted(frame.astype(int)))
            return float(across.mean()), float(down.mean()), len(down)
        green, magenta = (lambda f: (f[..., 1] > 130) & (f[..., 0] < 110) & (f[..., 2] < 130)), (lambda f: (f[..., 0] > 140) & (f[..., 1] < 100) & (f[..., 2] > 140))
        may = time_stop.near(len(plain), film.FPS, round(self.AT * film.FPS))
        stood = []
        for now in (times.first + 20, times.runs - 12, times.runs - 1):
            x, y, many = lies(found[now], green)
            stood.append((x - 440 + 2 * now) / 1.5)  # The moment it lies at.
            self.assertTrue(may[0] - 1.5 <= stood[-1] <= may[-1] + 1.5, (now, stood))
            self.assertAlmostEqual(y, self.ball(0, now)[1], delta=1.5)
            self.assertAlmostEqual(many, np.pi * 14 ** 2, delta=110)
            x, y, many = lies(found[now], magenta)
            self.assertAlmostEqual(x, 250 + now + 44.5, delta=2)  # They have walked on.
            self.assertGreater(many, .93 * 240 * 90)
            self.assertLess(many, 1.05 * 240 * 90)
        self.assertLess(max(stood) - min(stood), 1.5)

        before, after = self.loud(self.source), self.loud(self.video)
        self.assertLess((after / before)[7:10].max(), .5)
        self.assertGreater((after / before)[[0, 1, -2]].min(), .9)  # It is all back 0.8 s after time runs again.
        self.assertLess((after / before).max(), 1.1)


if __name__ == '__main__':
    unittest.main()
