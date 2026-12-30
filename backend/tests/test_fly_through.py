"""Fly through the scenes: the camera dives on into the next picture and hands over to its own shot without a jump."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.services import fly_through, living_picture_service as living
from app.services.timeline_schema import Flight, LivingLink
from tests.test_living_picture import FACTS, write_layers

ROOT = Path(__file__).resolve().parents[2]
SHOT = {'move': 'push-in', 'strength': 1.0, 'dust': 0.0, 'mist': 0.0}
FLY = {'next': {'original_media_id': 8, **SHOT}, 'length': 2.0, 'at': 1.5, 'begin': 0.6, 'lasts': 1.0, 'speed': 1.0, 'place': [1.0, 0.0, 0.0], 'view': [0.0, 0.0, 1.0, 1.0]}
STILL = {**FLY, 'next': {**FLY['next'], 'move': 'orbit-right'}}


class Link(unittest.TestCase):
    def test_a_link_with_a_flight_is_kept_and_older_ones_still_read(self):
        self.assertIsNone(LivingLink.model_validate({'original_media_id': 1, **SHOT}).fly)
        self.assertEqual(LivingLink.model_validate({'original_media_id': 1, **SHOT, 'fly': FLY}).fly.at, 1.5)
        with self.assertRaises(ValueError):
            Flight.model_validate({**FLY, 'place': [1, 0]})

    def test_the_videos_name_changes_with_the_flight_and_not_with_how_it_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            here, there = Path(folder) / 'a.jpg', Path(folder) / 'b.jpg'
            here.write_bytes(b'one')
            there.write_bytes(b'two')
            with patch('app.services.media_service.get_media', return_value={'absolute_path': str(there)}):
                name = lambda fly: living.target_path(here, 2.1, 30, 'push-in', 1, 0, 0, fly=json.dumps(fly) if fly else '').name  # noqa: E731
                self.assertEqual(name(FLY), name(Flight.model_validate(FLY).model_dump()))
                self.assertEqual(len({name(None), name(FLY), name({**FLY, 'at': 1.4}), name(STILL), name({**FLY, 'place': [1.2, 0, 0]})}), 5)
                link = {'original_media_id': 1, **SHOT, 'fly': FLY}
                video = living.target_path(here, 2.1, 30, *living.choice_of(link))
                self.assertEqual(living.version_of(video, here, 2.1, 30, living.choice_of(link)), living.LAYERS)
            there.unlink()
            with patch('app.services.media_service.get_media', return_value={'absolute_path': str(there)}):
                self.assertIsNone(living.version_of(video, here, 2.1, 30, living.choice_of(link)), 'the next picture is gone')

    @unittest.skipUnless(shutil.which('node'), 'needs Node.js')
    def test_the_page_and_the_maker_lay_the_two_pictures_alike(self):
        cases = [({'x': 0.5, 'y': 0.5, 'scale': 1.2}, {'x': 0.42, 'y': 0.55, 'scale': 1.5}, (1920, 1080), ((2560, 1706), (2560, 1440))),
                 ({'x': 0.7, 'y': 0.5, 'scale': 3.2}, {'x': 0.5, 'y': 0.5, 'scale': 1}, (1080, 1920), ((2560, 1440), (1706, 2560)))]
        script = f"""import {{ framedFor }} from {json.dumps(str(ROOT / 'frontend/src/timeline/flights.ts'))};
const size = ([width, height]) => ({{ width, height }});
console.log(JSON.stringify({json.dumps(cases)}.map(([a, b, frame, sizes]) => framedFor(a, b, size(frame), sizes.map(size)))));"""
        said = subprocess.run(['node', '--experimental-strip-types', '--no-warnings', '--input-type=module', '-e', script], capture_output=True, text=True, check=True).stdout
        for case, theirs in zip(cases, json.loads(said)):
            mine = fly_through.framed(*case)
            np.testing.assert_allclose(mine['place'], theirs['place'], atol=0.02)
            np.testing.assert_allclose(mine['view'], theirs['view'], atol=0.0002)

    def test_two_pictures_lying_alike_need_no_moving(self):
        lies, size = {'x': 0.4, 'y': 0.5, 'scale': 1.3}, (2560, 1706)
        found = fly_through.framed(lies, lies, (1920, 1080), (size, size))
        self.assertEqual(found['place'], [1.0, 0.0, 0.0])
        self.assertLess(found['view'][0], found['view'][2])


@unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'needs Swift and ffmpeg')
class Gpu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import cv2
        cls.root = tempfile.TemporaryDirectory()
        cls.here, cls.there = Path(cls.root.name) / 'here', Path(cls.root.name) / 'there'
        for folder in (cls.here, cls.there):
            folder.mkdir()
            write_layers(folder)
        blue = cv2.imread(str(cls.there / 'back.png'), cv2.IMREAD_UNCHANGED)  # The next scene is blue, with nothing standing in it.
        blue[:, :, :3] = (200, 60, 30)
        blue[:, 100:104, :3] = 255
        cv2.imwrite(str(cls.there / 'back.png'), blue)
        cv2.imwrite(str(cls.there / 'middle.png'), np.zeros((180, 320, 4), np.uint8))

    @classmethod
    def tearDownClass(cls):
        cls.root.cleanup()

    def shot(self, folder: Path, seconds: float, move: str, fly: dict | None = None, mask: Path | None = None) -> np.ndarray:
        target = self.here / 'shot.mp4'
        onto = fly and {**fly, 'choice': living.choice_of(fly['next']), 'picture': Path('next.jpg')}
        with patch.object(fly_through, 'resolved', return_value=onto), patch.object(living, 'prepare', return_value=self.there):
            cameras, onward, _ = living.shot(folder, seconds, 30, move, 1.0, fly='it flies' if fly else '', for_mask=bool(mask))
        living.render(folder, cameras, 30, target, mask=mask, onward=onward)
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(target), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 180, 320, 3).astype(np.int32)

    def test_it_is_the_same_shot_until_it_dives_and_the_next_one_where_that_takes_over(self):
        plain, flown, following = self.shot(self.here, 2.0, 'push-in'), self.shot(self.here, 2.0, 'push-in', STILL), self.shot(self.there, 2.0, 'orbit-right')
        self.assertEqual(len(flown), len(plain))
        self.assertLess(np.abs(flown[:14] - plain[:14]).mean(), 0.5)
        self.assertGreater(np.abs(flown[34] - plain[34]).mean(), 10)
        # At 1.5 s the next clip takes over, 0.6 s into its own video; the frame before it is a hair's breadth away.
        self.assertLess(np.abs(flown[45] - following[18]).mean(), 1.0)
        self.assertLess(np.abs(flown[44] - following[17]).mean(), 3.0)
        red = lambda frame: int(((frame[..., 0] > 120) & (frame[..., 1] < 90) & (frame[..., 2] < 90)).sum())  # noqa: E731
        self.assertGreater(max(red(frame) for frame in flown[24:36]), 1.4 * red(flown[10]), 'the person comes past the camera')
        blue = [float((frame[..., 2] > frame[..., 0] + 60).mean()) for frame in flown]
        self.assertLess(blue[14], 0.01)
        self.assertGreater(blue[40], 0.8)

    def test_what_covers_words_flies_on_too(self):
        import cv2
        mask = self.here / 'mask.mp4'
        self.shot(self.here, 2.0, 'push-in', STILL, mask)
        film, covers = cv2.VideoCapture(str(mask)), []
        while (read := film.read())[0]:
            covers.append(cv2.resize(read[1][..., 0], (320, 180)))
        self.assertGreater(covers[5][100, 160], 200)
        self.assertGreater(covers[50][100, 160], 200, 'the person of the next picture')
        self.assertLess(covers[50][20, 20], 40)

    def test_the_camera_heads_for_the_open_distance_in_the_part_that_shows(self):
        x, _ = fly_through.heading(self.here)
        self.assertFalse(150 / 320 < x < 170 / 320, 'not into the person')
        left = fly_through.heading(self.here, (0.0, 0.0, 0.35, 1.0))[0]
        self.assertLess(left, 0.35)


if __name__ == '__main__':
    unittest.main()
