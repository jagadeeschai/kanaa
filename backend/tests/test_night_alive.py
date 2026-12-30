"""Night comes alive: a picture's own stars, moon and flames, found and drawn moving; and the space between a title's lines."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.services import living_picture_service as living
from app.services import night_alive_service as alive

WIDTH, HEIGHT = 960, 540
MOON, FLAME = (700, 110, 34), (240, 420)
FACTS = {'width': WIDTH, 'height': HEIGHT, 'pivot': 0.6, 'centre': [0.5, 0.5], 'light': [1.0, 0.9, 0.7], 'rough': False}


def scene(folder: Path, bright: float = 1.0, moon: bool = True, flame: bool = True, bulb: bool = False, sky: tuple = (70, 38, 20)) -> np.ndarray:
    """A night sky with a moon over dark ground, an oil lamp burning on it. Gives the nearness of the scene."""
    import cv2
    near = np.zeros((HEIGHT, WIDTH), np.float32)
    near[330:] = np.linspace(.03, 1, HEIGHT - 330)[:, None]
    back = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
    back[:330] = sky
    back[330:] = (26, 24, 22)
    if moon:
        cv2.circle(back, MOON[:2], MOON[2], (215, 235, 245), -1, cv2.LINE_AA)
    if flame:
        x, y = FLAME
        ys, xs = np.mgrid[:HEIGHT, :WIDTH]
        glow = np.exp(-np.hypot(xs - x, ys - y) / 26)[..., None]
        back = np.clip(back + glow * np.array([20, 80, 170]), 0, 255).astype(np.uint8)
        for grown, colour in ((1.45, (60, 150, 250)), (1.0, (240, 252, 255))):  # Widest low down, a point at the top.
            side = [(x + way * grown * 8 * np.sin(np.pi * at ** 1.9) ** .8, y + grown * (at * 44 - 26)) for way in (-1, 1) for at in np.linspace(0, 1, 40)[::way]]
            cv2.fillPoly(back, [np.round(np.array(side) * 16).astype(np.int32)], colour, cv2.LINE_AA, 4)
    if bulb:
        x, y = FLAME
        cv2.ellipse(back, (x, y), (22, 28), 0, 0, 360, (70, 160, 225), -1, cv2.LINE_AA)
        cv2.ellipse(back, (x, y), (8, 16), 0, 0, 360, (240, 252, 255), -1, cv2.LINE_AA)
    empty = np.zeros((HEIGHT, WIDTH), np.uint8)
    for name, cover, depth in (('back', np.full_like(empty, 255), near), ('middle', empty, near), ('front', empty, near)):
        cv2.imwrite(str(folder / f'{name}.png'), np.dstack([(back * bright).clip(0, 255).astype(np.uint8), cover]))
        cv2.imwrite(str(folder / f'{name}-near.png'), (depth * 65535).astype(np.uint16))
    (folder / 'facts.json').write_text(json.dumps(FACTS))
    return near


def studied(folder: str, **how) -> dict:
    near = scene(Path(folder), **how)
    with patch.object(living, 'nearness', side_effect=lambda _: near):
        return alive.study(Path(folder))


class Finds(unittest.TestCase):
    def test_a_dark_wall_gets_no_stars(self):
        said = lambda **labels: type('Done', (), {'stdout': json.dumps({'labels': list(labels.items())})})()
        for labels, inside in (({'structure': .49}, True), ({'structure': .49, 'night_sky': .1}, False), ({'structure': .1}, False), ({}, False)):
            with patch('app.services.cutout_service.helper', return_value='finder'), patch.object(alive.subprocess, 'run', return_value=said(**labels)):
                self.assertEqual(alive.indoors(np.zeros((9, 9, 3), np.uint8)), inside)
        with tempfile.TemporaryDirectory() as folder, patch.object(alive, 'indoors', return_value=True):
            facts = studied(folder)
        self.assertFalse(facts['stars'])
        self.assertTrue(facts['lights'], 'its lamp still burns')

    def test_the_stars_the_moon_and_the_flame(self):
        with tempfile.TemporaryDirectory() as folder:
            facts = studied(folder)
        self.assertTrue(facts['stars'])
        np.testing.assert_allclose(facts['moon'], [MOON[0] / WIDTH, MOON[1] / HEIGHT, MOON[2] / WIDTH], atol=.006)
        self.assertEqual(len(facts['lights']), 1, facts['lights'])
        x, y, _, tall, kind, _, layer = facts['lights'][0]
        self.assertLess(abs(x * WIDTH - FLAME[0]) + abs(y * HEIGHT - FLAME[1]), 8)
        self.assertGreater(tall, 1.4)
        self.assertEqual((kind, layer), (alive.FLAME, 0))

    def test_a_bulb_is_no_flame(self):
        """It may flicker, but its glass never bends."""
        with tempfile.TemporaryDirectory() as folder:
            facts = studied(folder, flame=False, bulb=True)
        self.assertEqual(facts['lights'], [])
        self.assertGreater(facts['warm'], 0)

    def test_the_moon_plays_only_on_water(self):
        light = np.full((100, 200), .05)
        self.assertFalse(alive.on_water(light, [.5, .2, .03], .6))
        light[60:, 96:104] = .4
        self.assertTrue(alive.on_water(light, [.5, .2, .03], .6))

    def test_a_picture_by_daylight_has_none_and_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            facts = studied(folder, bright=3.6, moon=False, flame=False)
            self.assertFalse(facts['stars'] or facts['moon'] or facts['lights'])
            with self.assertRaisesRegex(ValueError, 'night sky'):
                alive.check(Path(folder))

    def test_a_lamp_burns_under_a_grey_sky_but_not_before_a_sunset(self):
        with tempfile.TemporaryDirectory() as folder:
            facts = studied(folder, moon=False, sky=(86, 83, 81))
            self.assertFalse(facts['stars'])
            self.assertEqual(len(facts['lights']), 1)
            alive.check(Path(folder))
        with tempfile.TemporaryDirectory() as folder:
            facts = studied(folder, moon=False, sky=(30, 78, 150))
            self.assertEqual((facts['lights'], facts['warm']), ([], 0.0))

    def test_its_video_has_a_name_of_its_own(self):
        with tempfile.TemporaryDirectory() as folder:
            photo = Path(folder) / 'a.jpg'
            photo.write_bytes(b'a')
            names = {living.target_path(photo, 5, 30, 'push-in', 1, 0, 0, day=day).name for day in ('none', 'night', 'alive')}
            self.assertEqual(len(names), 3)
            rain = ('push-in', 1.0, 0.0, 0.0, 'rain', .5, 'none', '', 'none', 'alive', ())
            before, now = (living.target_path(photo, 5.0, 30, *rain, starry_rain=old) for old in (True, False))
            self.assertNotEqual(before, now, 'made again without stars')
            for video in (before, now):
                self.assertEqual(living.version_of(video, photo, 5, 30, rain), living.LAYERS, 'both are known for what they are')


@unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'needs the GPU helper')
class Drawn(unittest.TestCase):
    def test_the_sky_and_the_flame_move_and_the_rest_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            studied(folder)
            shots = {}
            for day in ('none', 'alive'):
                cameras, _, _ = living.shot(Path(folder), 1.5, 30, 'still', 1, day=day)
                target = Path(folder) / f'{day}.mp4'
                living.render(Path(folder), cameras, 30, target)
                raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(target), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
                shots[day] = np.frombuffer(raw, np.uint8).reshape(-1, HEIGHT, WIDTH, 3).astype(np.float32)
        moves = {day: frames.std(axis=0).mean(axis=2) for day, frames in shots.items()}
        flame = np.s_[FLAME[1] - 40:FLAME[1] + 24, FLAME[0] - 24:FLAME[0] + 24]
        self.assertGreater(moves['alive'][flame].mean(), 5 * moves['none'][flame].mean() + 1)
        sky = shots['alive'][:, 20:200, 20:560].max(axis=(0, 3)) - shots['none'][:, 20:200, 20:560].max(axis=(0, 3))
        self.assertGreater((sky > 40).sum(), 60, 'stars are seen')
        ground = np.s_[:, 440:530, 560:940]
        self.assertLess(np.abs(shots['alive'][ground] - shots['none'][ground]).mean(), 2.5, 'dark ground stays as it is')


class LinesOfATitle(unittest.TestCase):
    def test_they_come_closer_and_other_titles_keep_their_place(self):
        from app.services import ass_masks
        from app.services.timeline_schema import Format, Text
        from app.services.timeline_service import render_text_image
        from PIL import Image
        if not ass_masks.available():
            self.skipTest('needs libass')
        frame, rows = Format(width=960, height=540, fps=30), {}
        with tempfile.TemporaryDirectory() as folder:
            for gap in (0, -40, 30):
                item = Text(id='a', start=0, length=2, text='வெண்ணிலா\nவானம்', style='plain', position='center', size=60, line_spacing=gap)
                render_text_image(item, frame, Path(folder) / 'a.png')
                used = np.flatnonzero(np.asarray(Image.open(Path(folder) / 'a.png'))[..., 3].max(axis=1))
                rows[gap] = used[-1] - used[0]
        size = 60 * 960 / 720
        self.assertAlmostEqual(rows[0] - rows[-40], .4 * size, delta=2)
        self.assertAlmostEqual(rows[30] - rows[0], .3 * size, delta=2)

    def test_no_star_is_seen_in_the_rain(self):
        with tempfile.TemporaryDirectory() as folder:
            studied(folder)
            stars = {}
            for weather, amount in (('none', 0.0), ('rain', .5), ('rain', 0.0), ('snow', .5), ('fireflies', .5)):
                cameras, _, _ = living.shot(Path(folder), .2, 30, 'still', 1, weather=weather, amount=amount, day='alive')
                with patch.object(alive, 'write', wraps=alive.write) as written:
                    living.render(Path(folder), cameras, 30, Path(folder) / 'a.mp4')
                stars[weather, amount] = not written.call_args.kwargs['clouds']
        self.assertEqual(stars, {('none', 0.0): True, ('rain', .5): False, ('rain', 0.0): True, ('snow', .5): False, ('fireflies', .5): True})


if __name__ == '__main__':
    unittest.main()
