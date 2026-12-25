"""Teleport (teleport.py): where the ring is at every frame, what is seen through it, and a made video in which somebody is taken
by it and somebody is brought. The scene is test_video_magic's: magenta walks right along a wall the camera pans over."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

from fastapi.testclient import TestClient

from app.main import app
from app.services import teleport
from app.services import video_magic_service as magic
from app.services.media_probe import MediaFacts
from tests import test_video_magic as film

FPS, SIZE = 30, (1920, 1080)
X, Y, HIGH, SLIM, ON, OPEN, DRAWN, SIDE, PAST, POWER = range(10)
STILL = np.stack([np.eye(3)] * 150)


def walking(speed: float = 0.0, count: int = 150, left: float = 900.0) -> np.ndarray:
    """Somebody 200 wide and 600 tall, `speed` pixels a frame to the right."""
    return np.array([[left + speed * k, 300, left + 200 + speed * k, 900] for k in range(count)], np.float32)


def outside(ring: np.ndarray, side: int, left: float = 900, right: float = 1100) -> float:
    """How much of somebody is outside the ring, on the side it has yet to pass (-1: they are seen there) or has passed (1: they
    are not): the renderer's rule, at the height of its middle."""
    x = np.linspace(left, right, 201)
    return float(((np.abs(x - ring[X]) > ring[HIGH] * ring[SLIM]) & ((x - ring[X]) * ring[SIDE] * side > 0)).mean())


class Plan(unittest.TestCase):
    def test_it_leaves_time_before_the_end_and_a_short_part_gets_a_quicker_one(self):
        self.assertEqual(teleport.progress(False, 0, 5), 0)
        self.assertAlmostEqual(teleport.progress(False, 5 - .35, 5), 1)
        self.assertAlmostEqual(teleport.progress(False, 5 - .35 - 2.7, 5), 0)
        self.assertEqual(teleport.progress(True, 0.3, 5), 0)
        self.assertAlmostEqual(teleport.progress(True, .35 + 1.35, 5), .5)
        self.assertEqual([teleport.progress(False, at, 1.5) for at in (0, 1.5)], [0, 1])

    def test_it_passes_all_the_way_over_whoever_leaves_and_they_are_behind_it_then(self):
        rings = teleport.plan(walking(), STILL, FPS, SIZE, False)
        self.assertEqual(rings.shape, (150, teleport.NUMBERS))
        self.assertEqual((rings[0, ON], rings[0, PAST]), (0, 0))  # Whole, and no ring yet.
        self.assertEqual((rings[-1, ON], rings[-1, PAST]), (0, 2))  # Gone, and it has closed.
        begins, ends = np.flatnonzero(rings[:, PAST] == 1)[[0, -1]]
        side = rings[begins, SIDE]
        first, last = rings[begins], rings[ends]
        # Beside them when it starts to pass, its middle past their far side when it has.
        self.assertGreater(side * (first[X] - (1100 if side > 0 else 900)), 0)
        self.assertLess(side * (last[X] - (900 if side > 0 else 1100)), 0)
        self.assertEqual(outside(first, 1), 0)  # Nothing of them vanishes as it begins,
        self.assertEqual(outside(last, -1), 0)  # and nothing of them vanishes as `past` goes on to 2.
        self.assertGreater(first[HIGH] * 2, 600)  # Past their head and their feet.
        self.assertTrue((np.diff(side * rings[begins:ends + 1, X]) <= 1e-3).all(), 'it never turns back')

    def test_whoever_arrives_is_only_seen_through_it_at_first_and_stands_clear_of_it_after(self):
        rings = teleport.plan(walking(), STILL, FPS, SIZE, True)
        self.assertEqual((rings[0, ON], rings[0, PAST]), (0, 2))  # Nobody there before it comes.
        self.assertEqual((rings[-1, ON], rings[-1, PAST]), (0, 0))
        begins, ends = np.flatnonzero(rings[:, PAST] == 1)[[0, -1]]
        self.assertEqual((outside(rings[begins], -1), outside(rings[ends], 1)), (0, 0))
        self.assertGreater(rings[ends, SIDE] * (rings[ends, X] - 1000), 100)  # They stand on the side it leaves them on.

    def test_they_walk_into_it_and_out_of_it(self):
        for speed in (6, -6):
            boxes = walking(speed, left=900 if speed > 0 else 1000)
            way = np.sign(speed)
            for arrives, side in ((False, way), (True, -way)):
                rings = teleport.plan(boxes, STILL, FPS, SIZE, arrives)
                self.assertEqual(rings[rings[:, ON] > 0][0, SIDE], side, (speed, arrives))
        near_the_edge = teleport.plan(walking(left=1650), STILL, FPS, SIZE, False)
        self.assertEqual(near_the_edge[near_the_edge[:, ON] > 0][0, SIDE], -1)  # Where there is room for it.

    def test_before_and_after_it_passes_it_stands_still_in_the_place_while_the_camera_turns(self):
        camera = np.stack([np.array([[1, 0, -0.002 * k], [0, 1, 0], [0, 0, 1.0]]) for k in range(150)])  # The scene goes left, 3.84 pixels a frame.
        rings = teleport.plan(walking(-3.84), camera, FPS, SIZE, False)
        there = np.flatnonzero(rings[:, ON] > 0)
        before = there[rings[there, PAST] == 0]
        self.assertGreater(len(before), 20)
        np.testing.assert_allclose(np.diff(rings[before, X]), -3.84, atol=.02)
        after = there[rings[there, PAST] == 2]
        np.testing.assert_allclose(np.diff(rings[after, X]), -3.84, atol=.02)

    def test_the_light_round_them_goes_as_they_do(self):
        going, coming = (teleport.plan(walking(), STILL, FPS, SIZE, arrives) for arrives in (False, True))
        left = lambda rings: rings[rings[:, ON] > 0][:, ON] - 1  # noqa: E731
        self.assertAlmostEqual(left(going)[0], 1, places=3)
        self.assertLess(left(going)[-1], .01)
        self.assertLess(left(coming)[0], .01)
        self.assertAlmostEqual(left(coming)[-1], 1, places=3)

    def test_it_does_not_jump_from_frame_to_frame(self):
        shaky = walking(2)
        shaky[:, [0, 2]] += np.random.default_rng(4).normal(0, 8, (150, 1))  # A cut-out's edge is never quite still.
        turns = lambda boxes: np.abs(np.diff((rings := teleport.plan(boxes, STILL, FPS, SIZE, False))[rings[:, ON] > 0][:, X], 2)).max()  # noqa: E731
        self.assertLess(turns(shaky), turns(walking(2)) + 3)


class OtherPlace(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'there.png'
        self.scene = np.full((300, 500, 3), (40, 120, 200), np.uint8)
        (Path(folder.name) / 'finder.py').write_text(film.FINDER)
        self.finder = [sys.executable, str(Path(folder.name) / 'finder.py')]

    def seen(self, scene: np.ndarray, run=None) -> np.ndarray:
        Image.fromarray(scene).save(self.path)
        return teleport.other_place(MediaFacts(path=self.path, media_type='image', width=500, height=300, duration=None, fps=None), 0, self.finder, run)

    def test_whoever_was_there_is_painted_out(self):
        self.scene[100:250, 200:260] = (225, 30, 225)
        with patch('app.services.local_fill.fill', side_effect=lambda picture, mask, run: Image.fromarray(np.where(np.asarray(mask)[..., None] > 0, np.uint8([40, 120, 200]), np.asarray(picture)))) as fill:
            found = self.seen(self.scene, run=lambda *_: None)
        self.assertEqual(found.shape, (300, 500, 3))
        self.assertLess(np.abs(found.astype(int) - (40, 120, 200)).max(), 3)
        hidden = np.asarray(fill.call_args.args[1])
        self.assertTrue(hidden[95:255, 195:265].all() and not hidden[:, :150].any())

    def test_an_empty_place_is_left_as_it_is_and_a_crowded_one_gives_only_its_light(self):
        with patch('app.services.local_fill.fill', side_effect=AssertionError('nothing to fill')):
            np.testing.assert_array_equal(self.seen(self.scene), self.scene)
            self.scene[:, 100:450] = (225, 30, 225)
            crowd = self.seen(self.scene, run=lambda *_: None)
        self.assertLess(np.abs(np.diff(crowd.astype(int), axis=1)).max(), 12)  # No edge of anybody left in it.

    def test_a_light_place_lights_them_and_a_dark_one_dims_them(self):
        bright, dark = (teleport.light_of_place(np.full((9, 9, 3), each, np.uint8)) for each in ((250, 240, 220), (20, 20, 40)))
        self.assertGreater(min(bright), 1)
        self.assertLess(max(dark), .5)
        self.assertGreater(dark[2], dark[0])


class Asked(unittest.TestCase):
    ring = dict(weather='none', amount=0.6, energy='none', to_dust='away-ring')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.facts = {}
        for n, name in ((7, 'walk.mp4'), (8, 'hill.mp4')):
            path = Path(folder.name) / name
            path.write_bytes(name.encode())
            self.facts[n] = MediaFacts(path=path, media_type='video', width=1920, height=1080, duration=20, fps=30)

    def test_a_ring_that_shows_another_place_is_another_video(self):
        source, there = self.facts[7].path, self.facts[8]
        name = lambda place=None, **more: magic.target_path(source, 1, 5, **{**self.ring, **more}, place=place).name  # noqa: E731
        self.assertEqual(len({name(), name((there, 1.0)), name((there, 4.0)), name(to_dust='form-ring'), name(to_dust='away')}), 5)
        self.assertEqual(name((there, 1.0), to_dust='away'), name(to_dust='away'))  # Dust shows no other place.

    def test_it_is_refused_where_there_is_no_time_for_it(self):
        with self.assertRaisesRegex(ValueError, 'second and a half'):
            magic.check(**self.ring, seconds=1.2)
        magic.check(**self.ring, seconds=1.5)
        magic.check(**{**self.ring, 'to_dust': 'away'}, seconds=1.2)

    def test_the_route_takes_the_other_place(self):
        client = TestClient(app)
        with patch('app.api.timeline_routes.media_facts', side_effect=lambda n: self.facts[n]), patch.object(magic, 'available', return_value=True), \
                patch.object(magic, 'target_path', wraps=magic.target_path) as named, patch('app.services.render_queue_service.enqueue_render', return_value='job-1'):
            ask = lambda **more: client.post('/api/photos/7/magic', json={'start': 1, 'end': 5, **self.ring, **more})  # noqa: E731
            self.assertEqual(ask(place=[8, 2.5]).json(), {'status': 'preparing', 'job_id': 'job-1'})
            self.assertEqual(named.call_args.args[-1], (self.facts[8], 2.5))
            self.assertEqual(ask().status_code, 200)
            self.assertIsNone(named.call_args.args[-1])
            ask(place=[8, 2.5], to_dust='away')
            self.assertIsNone(named.call_args.args[-1])
            for bad in ([8], 'x', [8, 'soon']):
                self.assertEqual(ask(place=bad).status_code, 400, bad)


@unittest.skipUnless(film.shutil.which('swiftc') and film.shutil.which('ffmpeg'), 'Needs the Mac command line tools and FFmpeg.')
class Made(unittest.TestCase):
    """The very video, drawn by the GPU."""
    setUpClass = classmethod(film.Film.setUpClass.__func__)
    tearDownClass = classmethod(film.Film.tearDownClass.__func__)
    made, frames = film.Film.made, film.Film.frames
    TEAL = (20, 160, 150)

    def ringed(self, to_dust: str) -> np.ndarray:
        path = self.place / 'there.png'
        Image.fromarray(np.full((360, 640, 3), self.TEAL, np.uint8)).save(path)
        return self.made(to_dust=to_dust, place=(MediaFacts(path=path, media_type='image', width=640, height=360, duration=None, fps=None), 0.0))

    def test_they_go_through_it_and_the_wall_is_left_and_the_other_way_round(self):
        magenta = lambda frame: float(((frame[..., 0] > 140) & (frame[..., 1] < 110) & (frame[..., 2] > 140)).mean())  # noqa: E731
        plain, whole = self.frames(self.source), 240 * 90 / (film.WIDTH * film.HEIGHT)
        for to_dust, gone, there in (('away-ring', -2, 5), ('form-ring', 2, -4)):
            with self.subTest(to_dust):
                found = self.ringed(to_dust)
                self.assertEqual(len(found), len(plain))
                self.assertLess(np.abs(found[there].astype(int) - plain[there]).mean(), 2.5)  # As it was filmed.
                self.assertLess(magenta(found[gone]), .02 * whole)
                index = gone % len(plain)
                empty, where = film.scene(index)[1].astype(int), np.s_[95:325, 250 + index + 5:250 + index + 85]
                self.assertLess(np.abs(found[gone][where].astype(int) - empty[where]).mean(), 9)  # The wall that was behind them.
                middle = found[[k for k in range(len(found)) if .5 < teleport.progress(to_dust == 'form-ring', k / film.FPS, film.SECONDS) < .62]].astype(int)
                teal = (np.abs(middle - self.TEAL).max(axis=3) < 40).mean()
                fire = ((middle[..., 0] > 235) & (middle[..., 1] > 150)).mean()
                self.assertGreater(teal, .02, 'the other place is seen through the ring')
                self.assertGreater(fire, .01, 'the ring burns')
                self.assertGreater(np.mean([magenta(frame) for frame in middle]), .2 * whole)


if __name__ == '__main__':
    unittest.main()
