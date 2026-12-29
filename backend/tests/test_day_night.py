"""Day to night: evening falls over a living picture, its sky goes to stars and its lamps come on."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.services import day_night_service as evening
from app.services import living_picture_service as living

WIDTH, HEIGHT = 480, 270
FACTS = {'width': WIDTH, 'height': HEIGHT, 'pivot': 0.6, 'centre': [0.5, 0.5], 'light': [1.0, 0.9, 0.7], 'rough': False}


def scene(folder: Path, bright: float = 1.0) -> np.ndarray:
    """A blue sky, a line of houses, sand in front, and somebody standing on it. Gives the nearness of the scene."""
    import cv2
    near = np.zeros((HEIGHT, WIDTH), np.float32)
    back = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    back[:] = (225, 180, 120)
    ground = np.linspace(.03, 1, HEIGHT - 120)[:, None]
    near[120:] = ground
    back[120:] = (110, 160, 190)
    luck = np.random.default_rng(3)
    for x in range(10, WIDTH - 20, 24):  # Houses, each a little nearer or farther than the next.
        back[92:140, x:x + 16] = luck.integers(40, 230, (48, 16, 1))
        near[92:140, x:x + 16] = .08 + .10 * luck.random()
    front, alpha = np.full((HEIGHT, WIDTH, 3), 90, np.uint8), np.zeros((HEIGHT, WIDTH), np.uint8)
    front[:] = (60, 60, 170)
    alpha[70:230, 225:255] = 255
    empty = np.zeros((HEIGHT, WIDTH), np.uint8)
    for name, picture, cover, depth in (('back', back, np.full_like(empty, 255), near), ('middle', back, empty, near), ('front', front, alpha, np.full_like(near, .6))):
        cv2.imwrite(str(folder / f'{name}.png'), np.dstack([(picture * bright).astype(np.uint8), cover]))
        cv2.imwrite(str(folder / f'{name}-near.png'), (depth * 65535).astype(np.uint16))
    (folder / 'facts.json').write_text(json.dumps(FACTS))
    return near


class Plan(unittest.TestCase):
    def test_night_falls_gently_and_the_lamps_come_after_it_begins(self):
        self.assertEqual(evening.night('none', .5), (0.0, 0.0))
        self.assertEqual(evening.night('night', 0), (1.0, 1.0))
        falling = [evening.night('to-night', n / 40) for n in range(41)]
        self.assertEqual((falling[0], falling[-1]), ((0.0, 0.0), (1.0, 1.0)))
        self.assertEqual(falling, sorted(falling))
        self.assertGreater(next(dark for dark, lit in falling if lit > 0), .4, 'no lamp is lit in daylight')
        for n in range(41):
            np.testing.assert_allclose(evening.night('to-day', n / 40), falling[40 - n], atol=1e-9)

    def test_it_finds_the_sky_the_houses_and_the_ground_by_their_feet(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(living, 'nearness', side_effect=lambda _: near):
            near = scene(Path(folder))
            facts = json.loads(evening.prepare(Path(folder)).read_text())
            import cv2
            sky = cv2.imread(str(Path(folder) / f'night-{evening.VERSION}.png'))[..., 2] / 255
            self.assertGreater(sky[:85].mean(), .97)
            self.assertLess(sky[145:].max(), .05)
            self.assertFalse(facts['dark'])
            x, y, size = facts['moon']
            self.assertTrue(size and y < .4 and not .45 < x < .55, 'a moon in the open sky, not behind their head')
            kinds = {kind: [lamp for lamp in facts['lamps'] if lamp[5] == kind] for kind in (evening.AFAR, evening.OIL, evening.BULB)}
            self.assertTrue(kinds[evening.AFAR] and kinds[evening.OIL] and not kinds[evening.BULB])
            self.assertLessEqual(len(facts['lamps']), evening.MOST)
            for x, y, *_ in kinds[evening.AFAR]:
                self.assertTrue(.3 < y < .6, f'lights belong to the houses, not the sand: {y}')
            for x, y, *_ in kinds[evening.OIL]:
                self.assertFalse(225 <= x * WIDTH < 255 and y * HEIGHT < 230, 'never on the person')
                self.assertGreater(y, .6)

    def test_a_picture_that_is_dark_already_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(living, 'nearness', side_effect=lambda _: near):
            near = scene(Path(folder), .15)
            with self.assertRaisesRegex(ValueError, 'already dark'):
                evening.check(Path(folder))

    def test_moonlight_is_night_and_shade_is_not(self):
        shade, moon = np.zeros((200, 300, 3), np.uint8), np.zeros((200, 300, 3), np.uint8)
        shade[:], moon[:] = (90, 60, 30), (45, 60, 100)  # Under trees with the sun behind them, and by a lake at night.
        self.assertFalse(evening.dark(shade))
        self.assertTrue(evening.dark(moon))

    def test_the_time_of_day_is_part_of_the_name_only_when_there_is_one(self):
        with tempfile.NamedTemporaryFile(suffix='.png') as photo:
            name = lambda **more: living.target_path(Path(photo.name), 5, 30, 'still', 1, 0, 0, **more)  # noqa: E731
            self.assertEqual(name(), name(day='none'))
            self.assertEqual(len({name(day=day) for day in evening.DAYS}), len(evening.DAYS))
        self.assertEqual(living.choice_of({'move': 'still', 'strength': 1, 'dust': 0, 'mist': 0, 'day': 'to-night'})[9], 'to-night')


@unittest.skipUnless(shutil.which('swiftc'), 'needs the Mac GPU')
class Drawn(unittest.TestCase):
    def test_the_day_goes_and_the_person_can_still_be_seen(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(living, 'nearness', side_effect=lambda _: near):
            folder = Path(folder)
            near = scene(folder)
            def film(day):
                target = folder / f'{day}.mp4'
                living.render(folder, living.frames(living.MOVES['still'], 45, 30, FACTS, day=day), 30, target)
                raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(target), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
                return np.frombuffer(raw, np.uint8).reshape(-1, HEIGHT, WIDTH, 3).astype(np.float32)
            plain, dusk, dawn, dark = (film(day) for day in ('none', 'to-night', 'to-day', 'night'))
            lamps = json.loads(evening.prepare(folder).read_text())['lamps']
        self.assertLess(np.abs(dusk[0] - plain[0]).mean(), 1.5, 'it starts as the photo is')
        self.assertLess(dusk[-1][:60].mean(), .35 * plain[-1][:60].mean(), 'the sky ends dark')
        self.assertGreater(dusk[-1][:60, :, 2].mean(), dusk[-1][:60, :, 0].mean(), 'and blue')
        steps = [frame.mean() for frame in dusk[::6]]
        self.assertTrue(all(after < before + 1.5 for before, after in zip(steps, steps[1:])), steps)
        self.assertGreater(dusk[-1][90:220, 230:250].mean(), 1.2 * dusk[-1][200:220, 20:60].mean() * .5, 'the person is not lost')
        oil = [lamp for lamp in lamps if lamp[5] == evening.OIL]
        self.assertGreater(np.mean([dusk[-1][int(y * HEIGHT) - 6:int(y * HEIGHT) + 2, max(0, int(x * WIDTH) - 3):int(x * WIDTH) + 4, 0].max() for x, y, *_ in oil]), 170, 'flames burn')
        self.assertLess(np.abs(dawn[0] - dark[0]).mean(), 2.5)
        self.assertLess(np.abs(dawn[-1] - plain[-1]).mean(), 1.5, 'morning ends as the photo is')


if __name__ == '__main__':
    unittest.main()
