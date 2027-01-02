"""The people of a living picture moving by themselves: the plan is numbers, so most of this needs no GPU."""
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from app.services import living_picture_service as living, people_moves as moves
from app.services.timeline_schema import LivingLink

W, H = 640, 360
FACTS = {'width': W, 'height': H, 'pivot': 0.6, 'centre': [0.5, 0.5], 'light': [1.0, 0.9, 0.7], 'rough': False}
PERSON = {'foot': [320, 330], 'root': [320, 210], 'neck': [320, 110], 'head': [320, 78], 'far': 32.0, 'tall': 220.0, 'arms': [[[360, 150], [400, 180]], [[280, 150], [240, 180]]],
          'feet': [[340, 330], [300, 330]], 'front': 1.0, 'cloth': 0.0, 'eyes': []}


def layers(folder: Path, person: dict = PERSON) -> None:
    """A striped scene with somebody in front of it, and what the finder would say of them."""
    back = np.full((H, W, 4), 255, np.uint8)
    back[..., :3] = 60
    back[:, ::20, :3] = 200
    front = np.zeros((H, W, 4), np.uint8)
    cv2.rectangle(front, (290, 110), (350, 330), (40, 80, 220, 255), -1)
    cv2.circle(front, (320, 78), 30, (90, 160, 230, 255), -1)
    for name, picture in (('back', back), ('middle', np.zeros((H, W, 4), np.uint8)), ('front', front)):
        cv2.imwrite(str(folder / f'{name}.png'), picture)
        cv2.imwrite(str(folder / f'{name}-near.png'), np.full((H, W), 20000 if name == 'back' else 45000, np.uint16))
    (folder / 'facts.json').write_text(json.dumps(FACTS))
    (folder / f'people-{moves.VERSION}.json').write_text(json.dumps([person]))


class Asking(unittest.TestCase):
    def test_what_may_be_asked(self):
        self.assertIsNone(moves.checked(None))
        self.assertEqual(moves.checked({'style': 'gentle', 'beats': [1, 2]})['beats'], [], 'gentle people hear no beat, so it makes no other video')
        self.assertFalse(moves.checked({'style': 'beat', 'light': True})['light'], 'nothing held, nothing strikes')
        for wrong in ({'style': 'fly'}, {'style': 'beat', 'amount': 9}, {'style': 'beat', 'holds': [[2, 0]]}, {'style': 'beat', 'holds': [[.1, .1]] * 5}, {'amount': 1}, 'beat'):
            with self.assertRaises(ValueError):
                moves.checked(wrong)

    def test_older_videos_keep_their_names(self):
        with tempfile.NamedTemporaryFile(suffix='.png') as photo:
            photo.write(b'a photo')
            photo.flush()
            name = lambda act=None: living.target_path(Path(photo.name), 4, 30, 'still', 1.0, 0.0, 0.0, act=living.act_of(act)).name  # noqa: E731
            self.assertEqual(name(), living.target_path(Path(photo.name), 4, 30, 'still', 1.0, 0.0, 0.0).name)
            self.assertEqual(len({name(), name({'style': 'gentle'}), name({'style': 'beat', 'beats': [1.0]}), name({'style': 'beat', 'beats': [1.1]})}), 4)
            link = LivingLink(original_media_id=1, move='still', act={'style': 'beat', 'beats': [1.0]}).model_dump()
            self.assertEqual(living.target_path(Path(photo.name), 4, 30, *living.choice_of(link)).name, name({'style': 'beat', 'beats': [1.0]}), 'the timeline says how it was made')


class Planning(unittest.TestCase):
    def plan(self, style='beat', beats=(0.5, 1.0, 1.5, 2.0), held=(), light=False, amount=1.0):
        return moves.plan([PERSON], list(held), style, amount, list(beats), 75, 30, light)

    def test_steady_beats_reach_past_both_ends(self):
        beats = moves.steady_beats([1.0, 1.5, 2.0], 4.0)
        self.assertLess(beats[0], 0)
        self.assertGreater(beats[-1], 4)
        self.assertLess(np.abs(np.diff(beats) - 0.5).max(), 0.01)
        self.assertGreater(len(moves.steady_beats([], 3.0)), 5, 'without a song they keep time by themselves')

    def test_they_move_with_the_song(self):
        drives, hits = self.plan()
        self.assertEqual((drives.shape, hits.shape), ((75, 1, 10), (75, 4)))
        self.assertTrue(np.isfinite(drives).all() and np.isfinite(hits).all())
        bounce = drives[15:60, 0, 0]
        self.assertGreater(np.ptp(bounce), 1.0)
        self.assertLess(np.abs(bounce[:15] - bounce[15:30]).max(), 0.35 * np.ptp(bounce), 'every beat is much like the one before')
        self.assertGreater(np.ptp(self.plan(amount=1.5)[0][15:60, 0, 0]), np.ptp(bounce))

    def test_nobody_leaps_from_frame_to_frame(self):
        for style in ('eyes', 'gentle', 'beat', 'pull'):
            drives, _ = self.plan(style)
            self.assertLess(np.abs(np.diff(drives[:, 0, 0])).max(), 0.03 * PERSON['tall'], style)
            self.assertLess(np.abs(np.diff(drives[:, 0, 1:3], axis=0)).max(), 0.05, style)

    def test_only_their_eyes_leaves_the_head_still(self):
        seeing = {**PERSON, 'eyes': [[310, 75, 8, 4, 0], [330, 75, 8, 4, 0]], 'irises': [[310, 75, 3], [330, 75, 3]]}
        drives, _ = moves.plan([seeing], [], 'eyes', 1, [0.5, 1.0], 300, 30, False)
        self.assertEqual(np.abs(drives[:, 0, [0, 1, 2, 3, 4, 7]]).max(), 0, 'nothing bends, and there is no wind')
        self.assertLess(np.abs(drives[:, 0, 5]).max(), 0.002 * PERSON['tall'])
        self.assertEqual(drives[:, 0, 6].max(), 0, 'nobody blinks')
        self.assertGreater(np.abs(drives[:, 0, 8]).max(), 0.5)
        self.assertEqual(moves.checked({'style': 'eyes', 'beats': [1]})['beats'], [])

    def test_two_eyes_look_about_together_or_not_at_all(self):
        light = np.full((200, 400), 225, np.uint8)
        for x in (100, 260):
            cv2.circle(light, (x + 8, 100), 11, 40, -1)
        eye = lambda x, iris: {'eye': (float(x), 100.0, 30.0, 14.0, 0.0), 'iris': iris, 'dark': 40.0}  # noqa: E731
        found = [eye(100, (108.0, 100.0, 11.0)), eye(260, None)]
        moves.paired(light, found)
        self.assertLess(abs(found[1]['iris'][0] - 268), 4)
        blank = [eye(100, (108.0, 100.0, 11.0)), eye(180, None)]
        moves.paired(light, blank)
        self.assertEqual([one['iris'] for one in blank], [None, None])

    def test_their_eyes_rest_and_glance_aside(self):
        times = np.arange(300) / 30
        where = moves.glances(times, 0)
        self.assertLessEqual(np.abs(where).max(), 1)
        self.assertGreater(np.abs(where[:, 0]).max(), 0.5, 'they look aside')
        self.assertGreater((np.abs(where[:, 0]) < 0.1).mean(), 0.4, 'and mostly rest on what they look at')
        self.assertFalse(np.allclose(where, moves.glances(times, 1)), 'not everybody at the same moment')
        self.assertEqual(np.abs(self.plan('gentle')[0][:, 0, 8:]).max(), 0, 'nobody whose eyes are not seen')
        drives, _ = moves.plan([{**PERSON, 'eyes': [[310, 75, 8, 4, 0]], 'irises': [[310, 75, 3]]}], [], 'gentle', 1, [], 300, 30, False)
        self.assertGreater(np.abs(drives[:, 0, 8]).max(), 0.5)

    def test_an_eye_is_measured_from_its_outline(self):
        light = np.full((200, 300), 150, np.uint8)
        outline = [(150 + 40 * np.cos(a), 100 + 16 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 16, endpoint=False)]
        cv2.fillPoly(light, [np.int32(outline)], 235)
        cv2.circle(light, (160, 100), 14, 30, -1)
        eye = moves.eye_of(light, outline, moves.OPEN)
        self.assertLess(np.hypot(eye['iris'][0] - 160, eye['iris'][1] - 100), 3)
        self.assertLess(abs(eye['iris'][2] - 14), 4)
        shut = [(x, 100 + (y - 100) * 0.3) for x, y in outline]
        self.assertIsNone(moves.eye_of(light, shut, moves.OPEN), 'eyes that look down are left alone')

    def test_a_close_up_is_somebody_too(self):
        close = moves.person_of({'nose': [(320, 120)], 'neck': [(320, 230)]}, (W, H))
        self.assertIsNotNone(close, 'head and shoulders fill the picture')
        self.assertLess(close['root'][1], close['foot'][1])

    def test_a_stick_strikes_on_the_beat(self):
        stick = {'person': 0, 'side': 0, 'layer': 2, 'strikes': True, 'tip': [430, 190]}
        drives, _ = self.plan(held=[stick], light=True)
        arm = np.abs(drives[:, 0, 3])
        self.assertGreater(arm.max(), 0.05)
        for beat in (0.5, 1.0, 1.5):
            self.assertLess(arm[round(beat * 30)], 0.25 * arm.max(), 'down on the beat')


class Drawing(unittest.TestCase):
    def film(self, folder: Path, act: dict, mask: Path | None = None, **more) -> np.ndarray:
        cameras, onward, acts = living.shot(folder, 1.5, 30, 'still', 1, act=living.act_of(act), **more)
        target = folder / 'a.mp4'
        living.render(folder, cameras, 30, target, mask=mask, onward=onward, acts=acts)
        return self.frames(target)

    def frames(self, path: Path) -> np.ndarray:
        reader, out = cv2.VideoCapture(str(path)), []
        while (got := reader.read())[0]:
            out.append(got[1].astype(np.float32))
        return np.stack(out)

    def test_their_heads_move_and_the_ground_does_not(self):
        with tempfile.TemporaryDirectory() as place:
            folder, mask = Path(place), Path(place) / 'mask.mp4'
            layers(folder)
            act = {'style': 'beat', 'amount': 1.6, 'beats': [0.2, 0.7, 1.2]}
            film, still = self.film(folder, act, mask), self.film(folder, None)
            at = film.shape[2] / W
            box = lambda x0, y0, x1, y1: np.abs(film - still)[5:, round(y0 * at):round(y1 * at), round(x0 * at):round(x1 * at)].mean()  # noqa: E731
            self.assertGreater(box(285, 40, 355, 110), 1.0, 'the head moves')
            self.assertLess(box(290, 322, 350, 334), 1.5, 'the feet stay')
            self.assertLess(box(20, 20, 200, 340), 1.0, 'and so does the scene')
            masks = self.frames(mask)[..., 0]
            self.assertEqual(len(masks), len(film))
            tops = [int(np.argmax(frame.max(axis=1) > 128)) for frame in masks]
            self.assertGreater(max(tops) - min(tops), 1, 'their cut-out goes with them')

    def test_their_eyes_turn_and_stay_open(self):
        with tempfile.TemporaryDirectory() as place:
            folder = Path(place)
            layers(folder, {**PERSON, 'eyes': [[320, 78, 14, 7, 0]], 'irises': [[320, 78, 5]]})
            front = cv2.imread(str(folder / 'front.png'), cv2.IMREAD_UNCHANGED)
            cv2.ellipse(front, (320, 78), (14, 7), 0, 0, 360, (245, 245, 245, 255), -1)
            cv2.circle(front, (320, 78), 5, (20, 20, 20, 255), -1)
            cv2.imwrite(str(folder / 'front.png'), front)
            cameras, onward, acts = living.shot(folder, 4, 30, 'still', 1, act=living.act_of({'style': 'gentle'}))
            living.render(folder, cameras, 30, folder / 'a.mp4', onward=onward, acts=acts)
            film = self.frames(folder / 'a.mp4').mean(axis=-1)
            at = film.shape[2] / W
            eye = film[:, round(68 * at):round(88 * at), round(304 * at):round(336 * at)]
            dark = [np.nonzero(frame < 70)[1].mean() if (frame < 70).sum() > 20 else np.nan for frame in eye]
            self.assertGreater(np.nanmax(dark) - np.nanmin(dark), 1.0, 'the iris goes aside')
            white = (eye > 215).sum(axis=(1, 2))
            self.assertGreater(white.min(), 0.6 * np.median(white), 'no lid comes over them')

    def test_nobody_to_move_is_said_in_plain_words(self):
        with tempfile.TemporaryDirectory() as place:
            layers(Path(place))
            (Path(place) / f'people-{moves.VERSION}.json').write_text('[]')
            with self.assertRaisesRegex(ValueError, 'nobody large enough'):
                self.film(Path(place), {'style': 'gentle'})


if __name__ == '__main__':
    unittest.main()
