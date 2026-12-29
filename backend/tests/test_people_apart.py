"""Who is who in a video, and effects for one of them (people_apart, video_magic_service): a made scene where two walk past each
other along a wall, one in magenta with a stick in the hand, one in green. A small script stands in for Apple's finder."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from fastapi.testclient import TestClient

from app.main import app
from app.services import people_apart as apart
from app.services import video_magic_service as magic
from app.services.media_probe import MediaFacts, probe_video
from app.services.timeline_schema import MagicLink
from tests.test_video_magic import wall

WIDTH, HEIGHT, FPS, SECONDS = 640, 360, 24, 4
WALL = wall(5)
MAGENTA, GREEN = (225, 30, 225), (30, 200, 40)
# Numbered afresh in every frame, as Vision does: whoever is further left is first. `apart` gives each, `all` everyone at once.
FINDER = """import sys
import numpy as np
w, h, apart = int(sys.argv[1]), int(sys.argv[2]), 'apart' in sys.argv
while len(data := sys.stdin.buffer.read(w * h * 3)) == w * h * 3:
    p = np.frombuffer(data, np.uint8).reshape(h, w, 3).astype(int)
    one = (p[..., 0] > 150) & (p[..., 1] < 90) & (p[..., 2] > 150)
    two = (p[..., 0] < 90) & (p[..., 1] > 140) & (p[..., 2] < 100)
    if apart:
        found = sorted((each for each in (one, two) if each.sum() > 20), key=lambda each: np.flatnonzero(each.any(axis=0))[0])
        if len(found) == 2 and np.flatnonzero(found[0].any(axis=0))[-1] >= np.flatnonzero(found[1].any(axis=0))[0] - 2:
            found = [one | two]  # Close together they are taken for one.
        sys.stdout.buffer.write(bytes([len(found)]) + b''.join((each * 255).astype(np.uint8).tobytes() for each in found))
    else:
        sys.stdout.buffer.write(((one | two) * 255).astype(np.uint8).tobytes())
    sys.stdout.buffer.flush()
"""


def scene(index: int, magenta: bool = True, green: bool = True) -> np.ndarray:
    frame = WALL[50:50 + HEIGHT, 100:100 + WIDTH].copy()
    if green:
        x = 440 - 3 * index
        frame[130:330, x:x + 60] = GREEN
    if magenta:  # In front as they pass.
        x = 90 + 3 * index
        frame[110:330, x:x + 70] = MAGENTA
        frame[40:140, x + 70:x + 76] = (12, 12, 14)  # The stick, which no finder sees.
    return frame


def film(path: Path, **who) -> MediaFacts:
    write = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{WIDTH}x{HEIGHT}', '-r', str(FPS), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv',
                              '-c:v', 'libx264', '-crf', '8', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', str(path)], stdin=subprocess.PIPE)
    for index in range(FPS * SECONDS):
        write.stdin.write(scene(index, **who).tobytes())
    write.stdin.close()
    write.wait()
    return probe_video(path)


class Choice(unittest.TestCase):
    def test_a_choice_is_places_on_people(self):
        self.assertIsNone(apart.parse(None))
        self.assertIsNone(apart.parse([]))
        self.assertEqual(apart.parse([[2, 0.5, 0.25], [1.00049, 0.1, 0.2]]), [[1.0, 0.1, 0.2], [2.0, 0.5, 0.25]])
        for bad in ('one', [[1, 2]], [[1, 1.2, 0.5]], [[-1, 0.5, 0.5]], [['a', 0, 0]], [[0, 0.5, 0.5]] * 9):
            with self.assertRaisesRegex(ValueError, 'Choose the people again'):
                apart.parse(bad)

    def test_a_place_just_beside_somebody_is_still_theirs(self):
        labels = np.zeros((2, 50, 100), np.uint8)
        labels[1, 10:40, 20:30], labels[1, 10:40, 60:70] = 1, 2
        on = lambda *who: apart.numbers_of(labels, [list(each) for each in who], 5.0, 3, 30.0)  # noqa: E731
        self.assertEqual(on((5.1, 0.25, 0.5)), {1})
        self.assertEqual(on((5.1, 0.72, 0.5), (5.1, 0.25, 0.5)), {1, 2})
        self.assertEqual(on((5.1, 0.45, 0.5)), set())  # Between them: nobody.

    def test_the_project_file_keeps_it(self):
        link = {'original_media_id': 4, 'original_in': 2, 'original_out': 6, 'to_dust': 'away', 'who': [[2.5, 0.4, 0.6]]}
        self.assertEqual([list(each) for each in MagicLink(**link).who], link['who'])
        with self.assertRaises(ValueError):
            MagicLink(**{**link, 'who': [[2.5, 0.4]]})


class TellingApart(unittest.TestCase):
    def looks(self, places):
        """Each look a dict of name → (left, colour) for figures 8 wide, on a grey wall with texture."""
        rng = np.random.default_rng(1)
        ground = np.repeat(rng.integers(90, 160, (40, 90, 1), np.uint8), 3, axis=2)
        out, cuts = [], []
        for here in places:
            look, found = ground.copy(), []
            for left, colour in here.values():
                look[8:36, left:left + 8] = colour
                mask = np.zeros((40, 90), bool)
                mask[8:36, left:left + 8] = True
                found.append(mask)
            out.append(look)
            cuts.append(found)
        return np.stack(out), cuts

    def test_somebody_who_leaves_and_comes_back_is_the_same(self):
        red, blue = (90, 200, 170), (70, 130, 60)
        looks, cuts = self.looks([{'a': (10 + k, red), 'b': (60, blue)} if k < 8 or k > 14 else {'b': (60, blue)} for k in range(24)])
        labels, seen = apart.tell_apart(looks, cuts, 3)
        self.assertEqual(len(seen), 2)
        self.assertEqual(labels[2, 20, 16], labels[20, 20, 34])
        self.assertNotEqual(labels[2, 20, 16], labels[2, 20, 64])
        self.assertEqual(labels[11, 20, 24], 0)

    def test_raised_arms_seen_apart_for_a_moment_are_part_of_them(self):
        looks, cuts = self.looks([{'a': (20, (90, 200, 170)), 'b': (60, (70, 130, 60))} for _ in range(20)])
        for index in (9, 10):
            arm = np.zeros((40, 90), bool)
            arm[2:20, 28:34] = True
            looks[index][arm] = (220, 128, 128)
            cuts[index].append(arm)
        labels, seen = apart.tell_apart(looks, cuts, 3, short=4)
        self.assertEqual(len(seen), 2)
        self.assertEqual(labels[10, 10, 31], labels[10, 20, 24])

    def test_no_piece_of_them_is_left_behind(self):
        everyone, others, region = np.zeros((60, 90), bool), np.zeros((60, 90), bool), np.zeros((60, 90), np.uint8)
        everyone[5:55, 20:32] = True  # Them, of whom the finder saw all but the feet.
        region[2:40, 16:40] = 255
        everyone[5:55, 60:72] = others[5:55, 60:72] = True  # Somebody else.
        everyone[45:55, 80:86] = True  # Something by itself, nobody's.
        whole = apart.with_the_rest(region, everyone, others) > 127
        self.assertTrue(whole[5:55, 20:32].all())
        self.assertFalse(whole[:, 58:].any())
        region[8:], region[:8, 20:32] = 0, 255  # Only the hair is in reach: it may well be somebody else.
        self.assertTrue(np.array_equal(apart.with_the_rest(region, everyone, others), region))

    def test_nobody_is_nobody(self):
        labels, seen = apart.tell_apart(np.zeros((3, 20, 20, 3), np.uint8), [[], [], []], 3)
        self.assertEqual((labels.max(), seen), (0, {}))


class Passing(unittest.TestCase):
    """One walks across in front of another who stands still, farther off: 1 in front, 2 behind, each with a cloth of their own."""
    COUNT, SIZE = 16, (180, 320)

    def setUp(self):
        import cv2
        rng = np.random.default_rng(3)
        cloth = lambda low, high, size: cv2.GaussianBlur(rng.integers(low, high, size, np.uint8), (0, 0), 1.2)  # noqa: E731
        ground, one, two = cloth(60, 200, self.SIZE), cloth(150, 255, (130, 60)), cloth(0, 110, (120, 60))
        self.greys, self.near, self.truth = (np.zeros((self.COUNT, *self.SIZE), np.uint8) for _ in range(3))
        for index in range(self.COUNT):
            left = 70 + 7 * index  # From beside them, across, to their other side.
            self.greys[index], self.near[index] = ground, 60
            for number, place, texture, near in ((2, np.s_[40:160, 130:190], two, 120), (1, np.s_[50:180, left:left + 60], one, 210)):
                self.greys[index][place], self.near[index][place], self.truth[index][place] = texture, near, number

    def right(self, labels, looks, number=2):
        """How much of somebody is theirs, and how much of what is theirs is them."""
        there, truth = labels[looks] == number, self.truth[looks] == number
        both = np.count_nonzero(there & truth)
        return both / np.count_nonzero(truth), both / max(1, np.count_nonzero(there))

    def test_somebody_lost_behind_another_is_carried_in(self):
        labels = self.truth.copy()
        labels[5:8][labels[5:8] == 2] = 0  # The finder sees only the one in front.
        apart.carried_in(labels, self.greys, 25)
        self.assertTrue(all((labels[index] == 2).any() for index in range(5, 8)))
        self.assertGreater(min(self.right(labels, slice(5, 8))), 0.85)
        self.assertGreater(min(self.right(labels, slice(5, 8), 1)), 0.9)

    def test_nobody_is_carried_into_another_scene(self):
        labels = self.truth.copy()
        labels[5:] = 0
        self.greys[5:] = 255 - self.greys[5:]
        apart.carried_in(labels, self.greys, 25)
        self.assertEqual(labels[5:].max(), 0)

    def test_two_taken_for_one_are_parted_by_how_near_they_are(self):
        labels = self.truth.copy()
        merged = slice(4, 13)
        labels[merged][labels[merged] == 2] = 1
        before = self.right(labels, merged, 1)[1]
        apart.parted(labels, self.greys, self.near, 25)
        self.assertLess(before, 0.8)  # A fifth of it was the other.
        self.assertGreater(min(self.right(labels, merged, 1)), 0.93)
        self.assertGreater(min(self.right(labels, merged)), 0.8)

    def test_two_just_as_near_are_left_as_they_were_found(self):
        labels = self.truth.copy()
        labels[4:13][labels[4:13] == 2] = 1
        found = labels.copy()
        apart.parted(labels, self.greys, np.where(self.near > 100, 200, 60).astype(np.uint8), 25)
        np.testing.assert_array_equal(labels, found)

    def test_whom_the_finder_of_whole_people_missed_is_cut_out_too(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            (place / 'people.json').write_text(json.dumps({'every': 2, 'fps': 20, 'people': []}))
            np.savez(place / 'labels.npz', labels=self.truth, greys=self.greys)
            masks = np.repeat(np.repeat(np.repeat((self.truth > 0).astype(np.uint8) * 255, 2, axis=0), 2, axis=1), 2, axis=2)
            whole = masks.copy()
            masks[2][:, 240:] = 0  # The one who stands still, but for a strip.
            masks[4][whole[4] > 0] = 255
            masks[4][:84] = 0  # Two rows less of their heads: a rim is not somebody.
            apart.with_the_missed(masks, place)
            self.assertGreater((masks[2] > 127)[whole[2] > 0].mean(), 0.95)
            self.assertLess((masks[2] > 127)[whole[2] == 0].mean(), 0.02)
            self.assertEqual(masks[4][:82].max(), 0)
            np.testing.assert_array_equal(masks[8], whole[8])


@unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'Needs the Mac command line tools and FFmpeg.')
class Film(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.place = Path(cls.folder.name)
        data = patch.object(magic.settings, 'data_dir', cls.place / 'data')
        data.start()
        cls.addClassCleanup(data.stop)
        (cls.place / 'finder.py').write_text(FINDER)
        cls.finder = [sys.executable, str(cls.place / 'finder.py')]
        cls.facts = film(cls.place / 'two.mp4')
        apart.find(cls.facts, 0, SECONDS, finder=cls.finder)
        cls.people = apart.found(cls.facts.path, 0, SECONDS)
        cls.magenta, cls.green = (next(each for each in cls.people if (scene(round(each['at'] * FPS))[int(each['y'] * HEIGHT), int(each['x'] * WIDTH)] == colour).all()) for colour in (MAGENTA, GREEN))

    def made(self, *people, **choices) -> np.ndarray:
        flat = lambda rgb: np.tile(np.linspace(0, 1, rgb.shape[0], dtype=np.float32)[:, None], (1, rgb.shape[1]))  # noqa: E731
        who = apart.parse([[each['at'], each['x'], each['y']] for each in people])
        video = magic.make(self.facts, 0, SECONDS, finder=self.finder, model=flat, who=who, apart=self.finder, **choices)
        raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(video), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, HEIGHT, WIDTH, 3).astype(int)

    def test_two_who_pass_each_other_are_told_apart_and_each_has_a_picture(self):
        self.assertEqual(len(self.people), 2)
        self.assertEqual(sorted(self.people, key=lambda each: each['x']), self.people)
        with np.load(apart.folder(self.facts.path, 0, SECONDS) / 'labels.npz') as file:
            labels = file['labels']
        every = round(FPS / apart.LOOKS)
        for index in (0, len(labels) - 1):  # Each keeps their number, though they changed places.
            frame, half = index * every, labels.shape[1] / HEIGHT
            self.assertEqual(labels[index, int(200 * half), int((90 + 3 * frame + 35) * half)], self.magenta['id'])
            self.assertEqual(labels[index, int(200 * half), int((440 - 3 * frame + 30) * half)], self.green['id'])
        for each in self.people:
            self.assertGreater(apart.portrait_path(self.facts.path, 0, SECONDS, each['id']).stat().st_size, 500)

    def test_only_the_one_chosen_blows_away_with_what_they_hold(self):
        found = self.made(self.magenta, to_dust='away')
        last = FPS * SECONDS - 3
        wanted = scene(last, magenta=False).astype(int)
        x = 90 + 3 * last
        self.assertLess(np.abs(found[last][115:325, x + 5:x + 65] - wanted[115:325, x + 5:x + 65]).mean(), 7)  # Gone.
        self.assertLess(np.abs(found[last][45:135, x + 70:x + 76] - wanted[45:135, x + 70:x + 76]).mean(), 8)  # The stick too.
        green = 440 - 3 * last
        self.assertLess(np.abs(found[last][140:325, green + 5:green + 55] - wanted[140:325, green + 5:green + 55]).mean(), 4)  # Still there.

    def test_light_goes_round_the_one_chosen(self):
        plain = self.made(self.green, energy='energy-blue')
        change = np.abs(plain[30] - scene(30).astype(int)).max(axis=2) > 40
        near = lambda left, wide: change[90:340, left - 25:left + wide + 25].mean()  # noqa: E731
        self.assertGreater(near(440 - 90, 60), 0.02)
        self.assertLess(near(90 + 90, 70), 0.004)

    def test_each_choice_is_a_video_of_its_own_and_everyone_keeps_the_old_name(self):
        name = lambda who, **choices: magic.target_path(self.facts.path, 0, SECONDS, **{'weather': 'none', 'amount': 0.0, 'energy': 'none', 'to_dust': 'none', **choices}, who=who).name  # noqa: E731
        one, two = ([[each['at'], each['x'], each['y']]] for each in (self.magenta, self.green))
        self.assertEqual(len({name(who, energy='energy-blue') for who in (None, one, two)}), 3)
        self.assertEqual(name(None, weather='snow', amount=0.6), name(one, weather='snow', amount=0.6))  # Snow falls on everyone.

    def test_a_choice_that_is_on_nobody_says_so(self):
        with self.assertRaisesRegex(ValueError, 'person'):
            self.made({'at': 0.0, 'x': 0.97, 'y': 0.03}, energy='energy-blue')


class Route(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'two.mp4'
        self.path.write_bytes(b'video')
        self.facts = MediaFacts(path=self.path, media_type='video', width=1920, height=1080, duration=20, fps=30)
        for each in (patch.object(magic.settings, 'data_dir', Path(folder.name) / 'data'), patch('app.api.timeline_routes.media_facts', side_effect=lambda _: self.facts), patch('app.api.timeline_routes.get_media', return_value={'filename': 'two.mp4'})):
            each.start()
            self.addCleanup(each.stop)

    def test_who_is_there_is_looked_for_once_and_then_known(self):
        with patch('app.services.instance_service.enqueue_render', return_value='job-1') as asked:
            reply = self.client.post('/api/photos/7/who', json={'start': 1, 'end': 5})
        self.assertEqual((reply.status_code, reply.json()['status']), (200, 'preparing'))
        asked.assert_called_once()
        place = apart.folder(self.path, 1, 5)
        place.mkdir(parents=True)
        (place / 'people.json').write_text('{"every": 3, "fps": 30, "people": [{"id": 2, "at": 1.5, "x": 0.4, "y": 0.5, "share": 0.1}]}')
        (place / 'person-2.jpg').write_bytes(b'\xff\xd8picture')
        reply = self.client.post('/api/photos/7/who', json={'start': 1, 'end': 5})
        self.assertEqual((reply.json()['status'], reply.json()['people'][0]['id']), ('ready', 2))
        self.assertEqual(self.client.get('/api/photos/7/who/2?start=1&end=5').content, b'\xff\xd8picture')
        self.assertEqual(self.client.get('/api/photos/7/who/3?start=1&end=5').status_code, 404)

    def test_nonsense_is_refused_in_plain_words(self):
        for part, says in (({'start': 1}, 'valid'), ({'start': 1, 'end': 1.1}, 'half a second'), ({'start': 5, 'end': 1}, 'part')):
            reply = self.client.post('/api/photos/7/who', json=part)
            self.assertEqual(reply.status_code, 400)
            self.assertIn(says, reply.json()['detail'])
        with patch.object(magic, 'available', return_value=True):
            reply = self.client.post('/api/photos/7/magic', json={'start': 1, 'end': 5, 'weather': 'none', 'amount': 0, 'energy': 'energy-blue', 'to_dust': 'none', 'who': [[1, 7, 7]]})
        self.assertEqual((reply.status_code, reply.json()['detail']), (400, 'Choose the people again.'))


if __name__ == '__main__':
    unittest.main()
