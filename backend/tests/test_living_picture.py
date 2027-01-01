"""Living pictures: layers that hold together, and a GPU camera that moves near things past far ones."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.services import living_picture_service as living

FACTS = {'width': 320, 'height': 180, 'pivot': 0.6, 'centre': [0.5, 0.4], 'light': [1.0, 0.8, 0.5]}


def camera(raw: bytes) -> np.ndarray:
    return np.frombuffer(raw, '<f4').reshape(-1, 32)


class Camera(unittest.TestCase):
    def test_moves_start_and_end_gently_and_go_the_right_way(self):
        right, left = camera(living.frames(living.MOVES['orbit-right'], 60, 30, FACTS)), camera(living.frames(living.MOVES['orbit-left'], 60, 30, FACTS))
        self.assertAlmostEqual(float(right[0, 0]), -float(right[-1, 0]), places=3)
        self.assertGreater(right[-1, 0], 0)
        self.assertLess(left[-1, 0], 0)
        self.assertLess(right[1, 0] - right[0, 0], right[30, 0] - right[29, 0])
        push, pull = camera(living.frames(living.MOVES['push-in'], 60, 30, FACTS)), camera(living.frames(living.MOVES['pull-out'], 60, 30, FACTS))
        self.assertAlmostEqual(float(push[0, 2]), 0)
        np.testing.assert_allclose(push[:, 2], pull[::-1, 2], atol=1e-6)

    def test_no_edge_of_the_picture_ever_shows(self):
        # Where each corner's far, near and pivot things come from must stay inside the picture, at any strength.
        for name, move in living.MOVES.items():
            for strength in living.STRENGTH:
                for c in camera(living.frames(move, 20, 30, FACTS, strength)):
                    for near in (0.0, 0.6, 1.0):
                        weight = c[7] + (1 - c[7]) * near
                        swing = weight - (c[7] + (1 - c[7]) * c[6] if c[6] else 0)
                        for p, middle, shift, size in ((0, c[4], c[0], 320), (320, c[4], c[0], 320), (0, c[5], c[1], 180), (180, c[5], c[1], 180)):
                            q = (p - middle - shift * swing) / (c[3] * (1 + c[2] * weight)) + middle
                            self.assertTrue(-0.01 <= q <= size + 0.01, f'{name} at {strength}: {q} of {size}')


class Layers(unittest.TestCase):
    def test_a_thing_cut_along_a_ruler_is_one_again(self):
        # A globe on somebody's back: its top was outside the box they were looked at in.
        ys, xs = np.mgrid[:540, :960].astype(np.float32)
        rgb = np.full((540, 960, 3), (90, 150, 90), np.uint8)
        globe, tree = np.hypot(xs - 480, ys - 230) < 130, (np.abs(xs - 800) < 60) & (ys < 330)
        rgb[globe], rgb[tree] = (40, 90, 200), (120, 80, 40)
        near = np.where(globe | tree, 0.8, 0.3).astype(np.float32)
        whole = (globe | (np.abs(xs - 480) < 60) & (ys > 300) & (ys < 500)).astype(np.float32)
        cut = whole * (ys > 170)
        with patch.object(living, 'things_of', return_value=(near > 0.5).astype(np.float32)):
            joined = np.maximum(cut, living.cut_straight(rgb, near, cut))
            self.assertGreater((joined[globe] > 0.5).mean(), 0.99)
            self.assertEqual((joined[tree] > 0.5).sum(), 0)
            rgb[globe & (ys <= 170)] = (230, 220, 60)  # Another thing altogether, which only happens to end level.
            self.assertEqual(living.cut_straight(rgb, near, cut).max(), 0)

    def test_people_keep_an_almost_flat_nearness(self):
        near = np.tile(np.linspace(0.2, 0.8, 300, dtype=np.float32), (200, 1))
        core = np.zeros((200, 300), bool)
        core[40:180, 100:200] = True
        flat = living.calm(near, core)
        self.assertLess(np.ptp(flat[core]), 0.4 * np.ptp(near[core]))

    def test_an_arm_the_person_finder_missed_is_put_back_and_far_things_are_not(self):
        near = np.full((400, 640), 0.05, np.float32)
        near[100:380, 280:340] = 0.6  # A body,
        near[180:200, 200:280] = 0.6  # and its arm.
        near[100:380, 345:350] = 0.3  # Something beside them, farther off.
        found = np.zeros((400, 640), bool)
        found[100:380, 280:340] = True
        found[180:200, 200:262] = True
        whole = living.whole_people(near, found)
        self.assertTrue(whole[185:195, 205:279].all())
        self.assertFalse(whole[200:300, 347:350].any())

    def test_a_persons_edge_is_the_finders_own_not_redrawn_from_brightness(self):
        seen = np.zeros((1280, 1920), np.float32)
        seen[200:1000, 600:1000] = 1
        seen[200:1000, 1000:1003] = (0.75, 0.5, 0.25)  # Vision's soft line of a face.
        whole = seen > 0.5
        whole[200:1000, 1000:1006] = True  # What depth added in a thin rim is scene, not face.
        whole[400:600, 500:600] = True  # What it added in a broad piece (an arm) is kept,
        seen[600:700, 700:760] = 0.3  # as is a gap inside the person (flowers in the hair).
        edge = living.people_edge(seen, whole)
        self.assertLess(edge[800, 1004:].max(), 0.02)
        self.assertGreater(edge[800, 995], 0.99)
        self.assertGreater(edge[500, 520:600].min(), 0.95)
        self.assertGreater(edge[650, 730], 0.95)

    def test_someone_small_is_found_by_looking_closer(self):
        picture = np.zeros((400, 640, 3), np.uint8)
        picture[200:280, 300:320] = 255  # Too small to be seen in the whole picture.
        looks = []

        def outlined(rgb):
            looks.append(rgb.shape[:2])
            return np.zeros(rgb.shape[:2], np.float32) if len(looks) == 1 else (rgb[..., 0] > 0).astype(np.float32)
        with patch.object(living, 'outlined', side_effect=outlined), patch.object(living, 'figures_in', return_value=[(300 / 640, 0.5, 320 / 640, 0.7)]):
            seen = living.people(picture)
        self.assertEqual(looks[0], (400, 640))
        self.assertLess(looks[1][1], 60)
        np.testing.assert_array_equal(seen > 0.5, picture[..., 0] > 0)

    def test_the_same_person_seen_at_two_sizes_counts_once(self):
        found = iter([[(0.1, 0.1, 0.2, 0.5, 0.9)], [(0.11, 0.1, 0.2, 0.5, 0.8), (0.7, 0.2, 0.1, 0.4, 0.5)]])
        with patch('app.services.focus_service.figures', side_effect=lambda bgr: next(found)):
            boxes = living.figures_in(np.zeros((200, 300, 3), np.uint8))
        self.assertEqual([round(box[0], 2) for box in boxes], [0.1, 0.7])

    def test_a_thing_is_cut_out_whole_and_solid_to_its_own_outline(self):
        picture = np.full((640, 960, 3), (30, 50, 90), np.uint8)
        picture[200:400, 400:480] = (20, 15, 10)
        picture[250:350, 420:460] = (250, 200, 90)  # A lantern: a dark frame round a bright light.
        rough = np.zeros((640, 960), np.float32)
        rough[202:398, 403:478] = 1  # Its nearness is only roughly its shape.
        cover = living.edged(picture, rough)
        self.assertGreater(cover[206:394, 406:474].min(), 0.97)
        self.assertLess(cover[:, 490:].max(), 0.02)
        self.assertLess(((cover > 0.05) & (cover < 0.95)).sum(axis=1)[300], 12)

    def test_the_fainter_half_of_a_thing_belongs_to_it_but_not_a_surface_going_on(self):
        near = np.full((800, 1280), 0.1, np.float32)
        near[300:500, 630:640], near[300:500, 640:680] = 0.17, 0.3  # One side of it falls just short of standing out.
        on = living.standing(near)
        self.assertTrue(on[330:470, 632:676].all())
        self.assertFalse(on[:, :620].any() or on[:, 690:].any())
        slope = np.tile(np.linspace(0, 1, 800, dtype=np.float32)[:, None], (1, 1280))
        self.assertFalse(living.steps(slope, 10).any())
        self.assertTrue(living.steps(near, 4)[400, 628])

    def test_bright_specks_in_a_filled_part_go_and_texture_stays(self):
        rng = np.random.default_rng(1)
        sky = np.clip(rng.normal(60, 4, (640, 960, 1)) + np.zeros((1, 1, 3)), 0, 255).astype(np.uint8)
        hole = np.zeros((640, 960), bool)
        hole[200:440, 300:600] = True
        speck = sky.copy()
        speck[300:308, 400:408] = 240
        self.assertLess(living.quiet(speck, hole, 0.5)[300:308, 400:408].max(), 80)
        paving = sky.copy()
        paving[::4] = 130
        np.testing.assert_allclose(living.quiet(paving, hole, 0.5), paving, atol=1)

    def test_someone_left_behind_or_not_found_is_noticed(self):
        cover = np.zeros((100, 100), np.float32)
        cover[20:80, 20:40] = 1
        him, her = (0.2, 0.2, 0.4, 0.8), (0.6, 0.2, 0.8, 0.8)
        for seen, still, expected in (([him], [], False), ([him, her], [], True), ([him], [him], True), ([him], [(0.7, 0.7, 0.9, 0.9)], False)):
            with patch.object(living, 'figures_in', side_effect=[seen, still]):
                self.assertIs(living.missed(np.zeros((100, 100, 3), np.uint8), cover, np.zeros((100, 100, 3), np.uint8)), expected)

    def test_a_build_of_many_refuses_a_picture_it_cannot_cut_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            photo, layers = Path(folder) / 'photo.jpg', Path(folder) / 'layers'
            photo.write_bytes(b'a photo')
            layers.mkdir()
            (layers / 'facts.json').write_text(json.dumps({**FACTS, 'rough': True}))
            with patch.object(living, 'layers_folder', return_value=layers), patch.object(living, 'target_path', return_value=Path(folder) / 'made.mp4'), patch.object(living, 'render') as draw:
                self.assertTrue(living.rough(photo))
                with self.assertRaisesRegex(ValueError, 'plain zoom'):
                    living.make(photo, 3, clean_only=True)
                draw.assert_not_called()
                living.make(photo, 3)  # Someone who asks for this one picture gets it.
                draw.assert_called_once()

    def test_a_small_picture_is_enlarged_for_close_shots(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            Image.new('RGB', (1536, 1024), (90, 120, 160)).save(f'{folder}/a.png')
            self.assertEqual(living.read_picture(Path(folder) / 'a.png').shape, (1706, 2560, 3))

    def test_layers_fill_in_behind_what_stands_in_front(self):
        picture = np.full((180, 320, 3), (90, 140, 200), np.uint8)
        picture[60:170, 140:180] = (200, 40, 30)
        near = np.full((180, 320), 0.1, np.float32)
        near[60:170, 140:180] = 0.8
        fill = lambda image, mask: __import__('PIL.Image', fromlist=['Image']).fromarray(np.full((180, 320, 3), (90, 140, 200), np.uint8))
        with patch.object(living, 'nearness', side_effect=lambda rgb: near if (rgb[100, 160] == (200, 40, 30)).all() else np.full_like(near, 0.1)), \
                patch.object(living, 'people', return_value=(near > 0.5).astype(np.float32)), patch.object(living.local_fill, 'fill', side_effect=fill):
            made = living.layers(picture)
        self.assertGreater(made['front'][1][110, 160], 0.95)
        self.assertLess(made['middle'][1].max(), 0.05)
        np.testing.assert_allclose(made['back'][0][110, 160], (90, 140, 200), atol=2)
        self.assertLess(made['back'][2][110, 160], 0.2)

    def test_what_the_cut_painted_over_is_put_back(self):
        rng = np.random.default_rng(3)
        picture = np.full((540, 960, 3), 60, np.uint8)
        picture[200:500, 300:480] = 180  # Somebody,
        picture[196:200, 480:700] = 230  # a thin blade reaching away from them,
        picture[190:200, 360:420] = 240  # and a crown close on top.
        cover = np.zeros((540, 960), np.float32)
        cover[200:500, 300:480] = 1
        plate = np.full_like(picture, 60)  # Filled in as if there were neither.
        colour, mended, behind = living.mended(picture, picture.copy(), cover, plate)
        together = colour * mended[..., None] + behind * (1 - mended[..., None])
        self.assertLess(np.abs(together - picture).max(), living.LOST + 6, 'the layers give the picture again')
        self.assertGreater(behind[197, 600].min(), 215, 'far from them the blade stays in the scene')
        self.assertGreater(mended[195, 390], 0.9, 'the crown goes with them')
        self.assertLess(behind[350, 390].max(), 70, 'and nobody is left in the scene behind them')
        faint = np.clip(picture + rng.integers(-4, 5, picture.shape), 0, 255).astype(np.uint8)  # Grain is no loss.
        again = living.mended(faint, colour, mended, behind)
        self.assertTrue(np.array_equal(again[1], mended))

    def test_only_people_cut_out_whole_leave_the_scene(self):
        whole, torn, behind = (60, 60, 100, 110), (200, 60, 240, 110), (280, 60, 310, 100)
        cover = np.zeros((180, 320), np.float32)
        cover[40:170, 40:120] = 1
        cover[40:170, 180:218] = 1  # The cut goes down the middle of the second face.
        cover[40:170, 218:222] = 0.2
        kept = living.whole_only(cover, [whole, torn, behind])
        self.assertTrue((kept[40:170, 40:120] == 1).all(), 'somebody cut out whole still has a layer of their own')
        self.assertEqual(kept[:, 170:].max(), 0, 'half a face goes back to the other half, its soft edge with it')
        self.assertIs(living.whole_only(kept, [whole, behind]), kept)
        self.assertEqual(living.whole_only(kept, [whole], any_face=True).max(), 0, 'nobody is moved as a thing')

    def test_nobody_is_cut_out_without_their_arms(self):
        cover = np.zeros((400, 700), np.float32)
        cover[100:380, 60:160] = 1  # Somebody whole, and somebody whose raised arm stayed in the scene.
        cover[100:380, 400:500] = 1
        whole = {'body': [(110, 150), (110, 300)], 'left': [(150, 200), (150, 260)], 'right': []}
        torn = {'body': [(450, 150), (450, 300)], 'left': [(520, 60), (560, 20)], 'right': [(410, 200)]}
        kept, left = living.with_arms(cover, [whole, torn])
        self.assertTrue((kept[100:380, 60:160] == 1).all())
        self.assertEqual(kept[:, 380:].max(), 0, 'they stay in the scene with their hands')
        self.assertIn((520, 60), left)
        self.assertNotIn((110, 150), left)
        out_of_it = {**whole, 'left': [(150, 200), (-30, 260)]}
        self.assertEqual(living.with_arms(cover, [out_of_it])[0][:, 60:160].max(), 1, 'a hand outside the picture is not missed')
        self.assertIs(living.with_arms(cover, [])[0], cover)

    def test_nobody_is_cut_out_without_a_leg(self):
        cover = np.zeros((400, 700), np.float32)
        cover[100:300, 60:160] = cover[300:380, 60:100] = 1  # The right leg stayed in the scene.
        body = {'body': [(110, 150), (110, 250)], 'left': [], 'right': [], 'knee': [(80, 310), (150, 305)], 'ankle': [(80, 370), (150, 370)]}
        self.assertEqual(living.with_arms(cover, [body])[0].max(), 0)
        cover[300:380, 60:160] = 1
        self.assertEqual(living.with_arms(cover, [body])[0].max(), 1)
        self.assertEqual(living.with_arms(cover, [{**body, 'ankle': [(80, 395)]}])[0].max(), 1, 'a reflection below their feet is no leg')

    def test_a_narrow_outline_round_a_whole_face_is_not_a_torn_face(self):
        face = (60, 60, 100, 110)
        cover, near = np.zeros((180, 320), np.float32), np.full((180, 320), 0.1, np.float32)
        cover[40:170, 62:98] = 1  # The oval of the head is wider than theirs: beside it is only sky.
        near[40:170, 62:98] = 0.8
        self.assertEqual(living.whole_only(cover, [face]).max(), 0)
        self.assertEqual(living.whole_only(cover, [face], near=near).max(), 1)
        near[40:170, 40:120] = 0.8  # Now the rest of it is as near as they are: it is theirs.
        self.assertEqual(living.whole_only(cover, [face], near=near).max(), 0)

    def test_small_people_far_behind_stay_whole_in_the_scene(self):
        cover, near = np.zeros((400, 700), np.float32), np.full((400, 700), 0.2, np.float32)
        cover[60:380, 60:200] = cover[100:180, 400:440] = cover[250:330, 600:640] = 1
        near[60:380, 60:200] = near[250:330, 600:640] = 0.8
        kept, small = living.without_the_far(cover, near)
        self.assertEqual((kept[200, 100], kept[140, 420], kept[290, 620]), (1, 0, 1), 'a child as near as the others is not far behind them')
        self.assertTrue(small[140, 420] and not small[200, 100])
        [(x, y)] = living.middles(small)
        self.assertTrue(410 < x < 430 and 110 < y < 170)
        picture = np.zeros((400, 700, 3), np.uint8)
        with patch.object(living, 'figures_in', side_effect=[[(400 / 700, .25, 440 / 700, .45)], [], [(400 / 700, .25, 440 / 700, .45)]]):
            self.assertFalse(living.missed(picture, kept, picture, small.astype(np.float32)), 'left there on purpose')
            self.assertTrue(living.missed(picture, kept, picture))

    def test_what_somebody_sits_on_goes_with_them_whole(self):
        rgb, near = np.full((540, 960, 3), 120, np.uint8), np.full((540, 960), 0.3, np.float32)
        person, cart, wall = np.zeros((540, 960), bool), np.zeros((540, 960), bool), np.zeros((540, 960), bool)
        person[100:330, 400:500] = cart[300:380, 350:600] = wall[250:400, 0:399] = True
        cart &= ~wall & ~person
        near[person | cart] = 0.8
        things = lambda *_: (cart | person).astype(np.float32)
        from app.services import click_select
        with patch.object(living, 'things_of', side_effect=things), patch.object(click_select, 'available', return_value=False):
            found = living.kept_with(rgb, near, person.astype(np.float32))
            self.assertGreater((found[cart] > 0.5).mean(), 0.97)
            near[cart] = 0.6  # A thing behind them,
            self.assertEqual(living.kept_with(rgb, near, person.astype(np.float32)).max(), 0)
        near[wall] = 0.8  # and a wall that goes on out of the picture.
        with patch.object(living, 'things_of', return_value=(wall | person).astype(np.float32)), patch.object(click_select, 'available', return_value=False):
            self.assertEqual(living.kept_with(rgb, near, person.astype(np.float32)).max(), 0)
        with patch.object(click_select, 'available', return_value=True), patch.object(click_select, 'mask_at', side_effect=lambda place, clicks: np.ones((50, 50), bool)):
            self.assertIsNone(living.whole_thing(rgb, cart, person), 'the model sees the whole road there, not a cart')

    def test_a_small_thing_does_not_stand_alone_in_the_air(self):
        cover = np.zeros((400, 700), np.float32)
        cover[100:130, 300:330] = cover[200:230, 0:30] = cover[200:330, 400:500] = 1
        kept = living.without_scraps(cover)
        self.assertEqual((kept[115, 315], kept[215, 10], kept[260, 450]), (0, 1, 1))

    def test_a_thing_that_holds_an_arm_of_somebody_in_the_scene_stays_with_them(self):
        cover = np.zeros((200, 300), np.float32)
        cover[20:80, 20:80] = cover[20:80, 200:280] = 1
        kept = living.without(cover, [(240, 50)])
        self.assertEqual((kept[50, 50], kept[:, 190:].max()), (1, 0))
        self.assertIs(living.without(cover, []), cover)

    def test_only_the_chosen_leave_the_scene(self):
        picture = np.random.default_rng(5).integers(60, 120, (180, 320, 3)).astype(np.uint8)
        near, mine = np.full((180, 320), 0.1, np.float32), np.zeros((180, 320), np.float32)
        near[40:170, 40:220] = 0.8
        mine[40:170, 40:100] = 1
        with patch.object(living, 'nearness', return_value=near), patch.object(living, 'people', side_effect=AssertionError('nobody else is looked for')), \
                patch.object(living.local_fill, 'fill', side_effect=lambda image, mask: image), patch.object(living, 'chosen', return_value=mine), \
                patch.object(living, 'faces_in', return_value=[]), patch.object(living, 'joints_in', return_value=[]):
            made = living.layers(picture, who=((0.2, 0.5),))
        self.assertGreater(made['front'][1][100, 70], 0.9)
        self.assertEqual(made['front'][1][:, 130:].max(), 0)

    def test_somebody_left_in_the_scene_is_held_at_one_distance_with_what_they_hold(self):
        picture, near = np.full((400, 800, 3), 90, np.uint8), np.tile(np.linspace(0, 1, 800, dtype=np.float32), (400, 1))
        body = {'body': [(400, 130), (400, 210), (370, 130), (430, 130)], 'left': [(330, 170)], 'right': [(470, 170)]}
        cover = np.zeros((400, 800), np.float32)
        cover[180:190, 440:560] = 1  # The chain in their hand,
        cover[20:120, 700:760] = 1  # and somebody else.
        with patch.object(living, 'figures_in', return_value=[]):  # Bent over, not found whole: their trunk says how tall.
            held = living.left_whole(picture, cover, [body])
        self.assertEqual(len(held), 1)
        (left, top, right, bottom), _ = held[0]
        self.assertTrue(left <= 330 and right >= 470 and top < 130 and bottom > 300)
        kept = living.not_theirs(cover, held)
        self.assertEqual(kept[185, 500], 0)
        self.assertEqual(kept[60, 730], 1)
        still = living.steady_bodies(near, held)
        self.assertLess(np.ptp(still[140:200, 335:465]), 1e-4)
        self.assertAlmostEqual(float(still[10, 795]), float(near[10, 795]), places=4)
        self.assertLess(np.abs(np.diff(still, axis=1)).max(), 0.02, 'no step anywhere, or it is drawn twice')
        cover[100:320, 340:460] = 1  # Cut out after all: nothing to hold.
        with patch.object(living, 'figures_in', return_value=[]):
            self.assertEqual(living.left_whole(picture, cover, [body]), [])

    def test_a_tap_means_the_whole_person_round_it(self):
        from app.services import click_select
        picture = np.full((400, 800, 3), 90, np.uint8)
        looks = iter(['[]', '[[0.1, 0.2, 0.43, 0.6, 0.9], [0.45, 0.2, 0.12, 0.6, 0.9]]'])  # Too small from afar; from closer by, two side by side.
        asked = []

        def run(command, **_):
            asked.append(command)
            return type('Done', (), {'stdout': next(looks)})()
        with tempfile.TemporaryDirectory() as folder, patch.object(living, 'helper', return_value='finder'), patch.object(living.subprocess, 'run', side_effect=run):
            left, top, right, bottom = living.around(picture, 0.5, 0.5, Path(folder))
        self.assertEqual(len(asked), 2)
        self.assertEqual([round(value) for value in (left, top, right, bottom)], [382, 146, 425, 254], 'the one whose middle was tapped')
        seen = {}

        def mask_at(_, points, box=None):
            seen.update(box=box, points=points)
            return np.ones((10, 10), bool)
        with patch.object(click_select, 'available', return_value=True), patch.object(click_select, 'mask_at', side_effect=mask_at), \
                patch.object(living, 'around', return_value=(300, 100, 400, 300)), patch.object(living, 'outlined', side_effect=lambda near: np.zeros(near.shape[:2], np.float32)):
            cover = living.chosen(picture, ((0.44, 0.3),))
        self.assertIsNotNone(seen['box'])
        self.assertGreater(cover[200, 350], 0.9)
        self.assertEqual(cover[:, 600:].max(), 0)

    def test_places_on_people_are_checked(self):
        self.assertEqual(living.picked([[0.12345, 0.5]]), ((0.123, 0.5),))
        self.assertEqual(living.picked(None), ())
        for wrong in ([[1.2, 0.5]], [[0.5]], 'me', [[0.1, 0.1]] * 9):
            with self.assertRaises(ValueError):
                living.picked(wrong)

    def test_a_face_in_a_crowd_moves_as_one_solid_thing(self):
        near = np.full((360, 640), 0.2, np.float32)
        near[:, 330:] = 0.8  # The depth steps right through the first face, and between the two.
        first, second = (300, 100, 360, 170), (420, 110, 480, 180)
        steady = living.steady_heads(near, [first, second])
        for left, top, right, bottom in (first, second):
            face = steady[top:bottom, left:right]
            self.assertLess(face.max() - face.min(), 0.03)
        self.assertLess(np.abs(np.diff(steady[90:190, 280:500], axis=1)).max(), 0.03, 'and nothing tears between them')
        np.testing.assert_allclose(steady[300:, 20:120], 0.2, atol=1e-3)
        self.assertIs(living.steady_heads(near, []), near)

    def test_a_torn_crowd_stays_in_the_scene_and_keeps_its_faces(self):
        rng = np.random.default_rng(5)
        picture = rng.integers(60, 120, (180, 320, 3)).astype(np.uint8)
        near = np.full((180, 320), 0.1, np.float32)
        near[40:170, 100:220] = 0.8
        seen = np.zeros((180, 320), np.float32)
        seen[40:170, 100:160] = 1  # The finder saw one and a half of the two.
        fill = lambda image, mask: image
        with patch.object(living, 'nearness', return_value=near), patch.object(living, 'people', return_value=seen), patch.object(living.local_fill, 'fill', side_effect=fill), \
                patch.object(living, 'missed', return_value=False), patch.object(living, 'faces_in', return_value=[(140, 60, 180, 110)]), patch.object(living, 'joints_in', return_value=[]):
            made = living.layers(picture)
        self.assertEqual(made['front'][1].max(), 0)
        self.assertEqual(made['middle'][1].max(), 0)
        face = made['back'][2][65:105, 145:175]
        self.assertLess(face.max() - face.min(), 0.03)
        np.testing.assert_array_equal(made['back'][0], picture)

    def test_pictures_it_cannot_use_are_refused_in_plain_words(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            clear = Path(folder) / 'logo.png'
            Image.new('RGBA', (300, 200), (255, 0, 0, 0)).save(clear)
            with self.assertRaisesRegex(ValueError, 'see-through'):
                living.read_picture(clear)
            broken = Path(folder) / 'broken.jpg'
            broken.write_bytes(b'not a picture')
            with self.assertRaisesRegex(ValueError, 'Could not read'):
                living.read_picture(broken)


def write_layers(folder: Path) -> None:
    """A far grey scene with a white line down it, a near red block and a green one between: easy to measure."""
    import cv2
    back = np.full((180, 320, 4), (90, 90, 90, 255), np.uint8)
    back[:, 60:64, :3] = 255
    back[..., 3] = 0
    front, middle = np.zeros((180, 320, 4), np.uint8), np.zeros((180, 320, 4), np.uint8)
    front[60:140, 150:170] = (0, 0, 255, 255)
    middle[60:140, 240:260] = (0, 255, 0, 255)
    for name, pixels, near in (('back', back, 0.0), ('middle', middle, 1.0), ('front', front, 0.6)):
        cv2.imwrite(str(folder / f'{name}.png'), pixels)
        cv2.imwrite(str(folder / f'{name}-near.png'), np.full((180, 320), round(near * 65535), np.uint16))
    (folder / 'facts.json').write_text(json.dumps(FACTS))


@unittest.skipUnless(shutil.which('swiftc') and shutil.which('ffmpeg'), 'needs Swift and ffmpeg')
class Gpu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.root.name)
        write_layers(cls.folder)
        # What the model would fill in here: the plain grey of the scene.
        cls.filled = patch.object(living.local_fill, 'fill', lambda picture, mask: Image.composite(Image.new('RGB', picture.size, (90, 90, 90)), picture, mask))
        cls.filled.start()

    @classmethod
    def tearDownClass(cls):
        cls.filled.stop()
        cls.root.cleanup()

    def shot(self, move, mask=None, **more) -> np.ndarray:
        target = self.folder / 'shot.mp4'
        living.render(self.folder, living.frames(living.MOVES[move], 20, 30, FACTS, **more), 30, target, mask=mask)
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(target), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 180, 320, 3).astype(np.int32)

    def middle_of(self, on: np.ndarray) -> float:
        return float(np.nonzero(on)[1].mean())

    def test_an_orbit_holds_the_person_while_near_and_far_go_opposite_ways(self):
        mask = self.folder / 'mask.mp4'
        shot = self.shot('orbit-right', mask)
        self.assertEqual(len(shot), 20)
        first, last = shot[0], shot[-1]
        moved = lambda pick: self.middle_of(pick(last)) - self.middle_of(pick(first))
        red = moved(lambda f: (f[..., 0] > 150) & (f[..., 1] < 100))
        green = moved(lambda f: (f[..., 1] > 150) & (f[..., 0] < 100))
        line = moved(lambda f: f.min(axis=2) > 200)
        self.assertLess(abs(red), 1.5)
        self.assertGreater(green, 5)
        self.assertLess(line, -5)
        covered = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', str(mask), '-frames:v', '1', '-vf', 'scale=320:180', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True).stdout, np.uint8).reshape(180, 320)
        self.assertGreater(covered[100, 160], 200)
        self.assertLess(covered[20, 20], 40)
        self.assertLess(covered[100, 250], 40, 'a thing not marked for it does not cover words')

    def test_dust_and_mist_are_off_unless_asked_for(self):
        plain, dusty, misty = self.shot('push-in'), self.shot('push-in', dust=1.0), self.shot('push-in', mist=1.0)
        self.assertLess(np.abs(plain[0, 5:50, 100:300] - 90).max(), 6)
        self.assertGreater((dusty - plain).max(), 25)
        self.assertGreater(np.abs(misty - plain).mean(), 1)

    def test_weather_falls_behind_the_person_and_in_front_of_them(self):
        plain = self.shot('still')
        for weather in living.WEATHERS[1:]:
            changed = np.abs(self.shot('still', weather=weather, amount=1.0) - plain).max(axis=3)
            self.assertGreater((changed[:, 10:170, 70:148] > 12).mean(), 0.0005, weather)
        # Rain dulls the whole picture a little, so its drops are what stands out from the usual change there.
        rain = np.abs(self.shot('still', weather='rain', amount=1.0) - plain).max(axis=3)
        streaks = lambda part: float((part > np.median(part) + 12).mean())  # noqa: E731
        person, scene = streaks(rain[:, 62:138, 152:168]), streaks(rain[:, 62:138, 90:140])
        self.assertGreater(person, 0.0005, 'near drops pass in front of them')
        self.assertGreater(scene, 1.3 * person, 'far ones stay behind')

    def test_no_weather_draws_exactly_what_was_drawn_before(self):
        self.assertEqual(np.abs(self.shot('push-in') - self.shot('push-in', weather='rain', amount=0.0)).max(), 0)

    def test_the_person_blows_away_and_the_scene_is_left_whole(self):
        import cv2
        red = lambda frame: (frame[..., 0] > frame[..., 1] + 40)  # noqa: E731
        with patch.object(living, 'DUST_REST', 0.1), patch.dict(FACTS, box=living.people_box(self.folder)):
            mask = self.folder / 'gone.mp4'
            away, form = self.shot('still', mask, to_dust='away'), self.shot('still', to_dust='form')
        self.assertGreater(red(away[0]).sum(), 1200)
        self.assertGreater(red(away[10])[:, 175:].sum(), 20, 'grains are carried on the wind')
        self.assertLess(np.abs(away[-1][65:135, 152:168] - 90).max(), 12, 'and nothing of them is left')
        self.assertLess(red(form[0]).sum(), 5)
        self.assertGreater(red(form[-1]).sum(), 1200)
        film = cv2.VideoCapture(str(mask))
        covers = []
        while (read := film.read())[0]:
            covers.append(float((read[1][..., 0] > 127).mean()))
        self.assertGreater(covers[0], 0.02)
        self.assertLess(covers[-1], 0.001, 'words behind them come clear as they go')

    def test_the_light_round_them_goes_with_them(self):
        import cv2
        with tempfile.TemporaryDirectory() as other:
            here = Path(other)
            write_layers(here)
            back, middle = (cv2.imread(str(here / f'{name}.png'), cv2.IMREAD_UNCHANGED) for name in ('back', 'middle'))
            back[55:145, 146:174, :3] = (40, 190, 255)  # Sun in their hair, kept in the scene behind them.
            middle[80:120, 154:166] = (200, 40, 40, 255)  # And a piece of the filled part taken for a thing.
            cv2.imwrite(str(here / 'back.png'), back)
            cv2.imwrite(str(here / 'middle.png'), middle)
            with patch.object(self, 'folder', here), patch.object(living, 'DUST_REST', 0.1), patch.dict(FACTS, box=living.people_box(here)):
                away, whole = self.shot('still', to_dust='away-gold'), self.shot('still')
            self.assertGreater(whole[0][100, 147, 0], 200, 'while they stand there it is theirs')
            self.assertGreater(away[0][100, 147, 0], 200)
            self.assertLess(np.abs(away[-1][50:150, 140:180] - 90).max(), 12, 'no outline of nobody is left')
            self.assertGreater(away[-1][100, 250, 1], 150, 'what stands beside them stays')

    def test_light_flies_behind_the_person_and_in_front_of_them(self):
        plain = self.shot('still')
        with patch.dict(FACTS, box=living.people_box(self.folder, main=True)), patch.object(living, 'MOVES', {'still': living.MOVES['still']}):
            cameras = living.frames(living.MOVES['still'], 90, 30, FACTS, energy='ribbons-gold')
            target = self.folder / 'ribbons.mp4'
            living.render(self.folder, cameras, 30, target)
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(target), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
        lit = np.frombuffer(raw, np.uint8).reshape(-1, 180, 320, 3).astype(np.int32) - plain[0]
        self.assertLess(np.abs(lit[0]).max(), 25, 'it starts from nothing, so a cut into it is clean')
        beside, over, face = lit[30:, 62:150, 125:148], lit[30:, 95:138, 152:168], lit[30:, 60:80, 152:168]
        self.assertGreater((beside[..., 0] > 25).mean(), 0.01)
        self.assertGreater(beside[..., 0].sum(), 1.5 * beside[..., 2].sum(), 'gold is gold')
        self.assertGreater((over[..., 1] > 25).mean(), 0.003, 'it crosses in front of them')
        self.assertLess((face[..., 1] > 25).mean(), 0.002, 'and never over a face')

    def test_energy_burns_round_the_person_and_goes_when_they_do(self):
        with patch.object(living, 'DUST_REST', 0.1), patch.dict(FACTS, box=living.people_box(self.folder)):
            plain, lit = self.shot('still'), self.shot('still', energy='energy-blue')
            gone = self.shot('still', to_dust='away', energy='energy-blue')
        changed = (lit - plain)[-1]
        self.assertGreater(changed[90:110, 143:149, 2].mean(), 20)
        self.assertGreater(changed[90:110, 143:149, 2].mean(), changed[90:110, 143:149, 0].mean())
        self.assertLess(np.abs(changed[90:110, 10:50]).max(), 8, 'far from them nothing changes')
        self.assertLess(np.abs(gone[-1][65:135, 140:180] - 90).max(), 14, 'no shape of light is left where they stood')

    def test_the_light_goes_to_the_largest_group(self):
        import cv2
        with tempfile.TemporaryDirectory() as folder:
            people = np.zeros((800, 1600, 4), np.uint8)
            people[200:700, 200:400] = people[250:700, 420:560] = people[100:200, 1400:1450] = 255
            cv2.imwrite(str(Path(folder) / 'front.png'), people)
            self.assertEqual(living.people_box(Path(folder)), (200, 100, 1450, 700))
            self.assertEqual(living.people_box(Path(folder), main=True), (200, 200, 560, 700), 'two close together are one')

    def test_a_picture_with_nobody_in_it_says_so(self):
        import cv2
        with tempfile.TemporaryDirectory() as folder:
            cv2.imwrite(str(Path(folder) / 'front.png'), np.zeros((180, 320, 4), np.uint8))
            with self.assertRaisesRegex(ValueError, 'no person'):
                living.people_box(Path(folder))

    def test_a_cancelled_move_leaves_nothing_behind(self):
        target = self.folder / 'cancelled.mp4'
        with self.assertRaises(living.JobCancelled):
            living.render(self.folder, living.frames(living.MOVES['rise'], 20, 30, FACTS), 30, target, should_cancel=lambda: True)
        self.assertEqual(list(self.folder.glob('cancelled*')), [])

    def test_the_people_alone_can_be_asked_for_without_the_picture(self):
        import cv2
        with tempfile.TemporaryDirectory() as other:
            folder = Path(other)
            write_layers(folder)
            back = cv2.imread(str(folder / 'back.png'), cv2.IMREAD_UNCHANGED)
            back[..., 3] = 255  # The green block stands in front of words too.
            cv2.imwrite(str(folder / 'back.png'), back)
            seen = {}
            for people_only in (False, True):
                mask = folder / f'mask-{people_only}.mp4'
                living.render(folder, living.frames(living.MOVES['push-in'], 10, 30, FACTS, people_only=people_only), 30, None, mask=mask)
                raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(mask), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], capture_output=True, check=True).stdout
                first = np.frombuffer(raw, np.uint8).reshape(10, -1)[0]
                width = round((first.size * 320 / 180) ** 0.5)
                first = first.reshape(-1, width)
                seen[people_only] = [int(first[first.shape[0] // 2, round(width * x)]) for x in (0.5, 0.78, 0.1)]
            self.assertTrue(seen[False][0] > 200 and seen[False][1] > 200 and seen[False][2] < 30, seen)
            self.assertTrue(seen[True][0] > 200 and seen[True][1] < 30, seen)
            self.assertEqual([item.name for item in folder.glob('*.tmp.mp4')], [])


class Recipe(unittest.TestCase):
    def test_a_figure_nobody_recognised_counts_but_not_the_ground(self):
        import cv2
        with tempfile.TemporaryDirectory() as other:
            folder = Path(other)
            write_layers(folder)
            self.assertIsNone(living.figures(folder))  # Somebody was found: the people layer has them.
            cv2.imwrite(str(folder / 'front.png'), np.zeros((180, 320, 4), np.uint8))
            back = cv2.imread(str(folder / 'back.png'), cv2.IMREAD_UNCHANGED)
            back[..., 3] = 255
            cv2.imwrite(str(folder / 'back.png'), back)
            middle = cv2.imread(str(folder / 'middle.png'), cv2.IMREAD_UNCHANGED)
            middle[120:, 20:60] = 255
            cv2.imwrite(str(folder / 'middle.png'), middle)
            marks = living.figures(folder)
            self.assertEqual((marks[100, 250], marks[170, 40]), (255, 0))

    def test_a_living_picture_is_recognised_only_by_the_link_that_made_it(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as folder:
            photo = Path(folder) / 'photo.jpg'
            photo.write_bytes(b'a photo')
            video = living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0)
            link = lambda move: {'layers': [{'items': [{'living': {'original_media_id': 7, 'move': move, 'strength': 1.3, 'dust': 0, 'mist': 0}}]}]}  # noqa: E731

            def found(*recipes):
                conn = mock.MagicMock()
                conn.__enter__.return_value.execute.return_value = [(json.dumps(recipe),) for recipe in recipes]
                with mock.patch('app.db.database.get_connection', return_value=conn), mock.patch('app.services.media_service.get_media', return_value={'absolute_path': str(photo)}):
                    return living.recipe_of(video, 5.3667, 30)
            self.assertEqual(found(link('rise'), link('push-in')), {'picture': photo, 'move': 'push-in', 'strength': 1.3, 'to_dust': 'none', 'fly': '', 'who': (), 'act': '', 'version': living.LAYERS})
            rainy = link('push-in')
            rainy['layers'][0]['items'][0]['living'].update(weather='rain', weather_amount=0.6)
            self.assertIsNone(found(rainy), 'the same move in the rain is another video')
            dry, video = video, living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0, 'rain', 0.6)
            self.assertIsNone(found(link('push-in')))
            self.assertEqual(found(link('push-in'), rainy)['move'], 'push-in')
            lit = link('push-in')
            lit['layers'][0]['items'][0]['living'].update(energy='ribbons-rose')
            video = living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0, energy='ribbons-rose')
            self.assertIsNone(found(link('push-in')))
            self.assertEqual(found(lit)['move'], 'push-in')
            self.assertEqual(dry, living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0, energy='none'), 'videos from before keep their names')
            some = link('push-in')
            some['layers'][0]['items'][0]['living'].update(to_dust='away', who=[[0.2, 0.5]])
            everyone = living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0, to_dust='away')
            video = living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0, to_dust='away', who=((0.2, 0.5),))
            self.assertNotEqual(everyone, video)
            self.assertEqual(found(some)['who'], ((0.2, 0.5),))
            video = living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0, to_dust='away', who=((0.2, 0.5),), outlined=True)
            self.assertEqual(found(some)['who'], ((0.2, 0.5),), 'and the one made before their light went with them')
            self.assertNotEqual(living.layers_folder(photo, who=((0.2, 0.5),)), living.layers_folder(photo))
            video = dry
            older = living.target_path(photo, 5.38, 30, 'push-in', 1.3, 0.0, 0.0, version=2)  # Made before the layers got better.
            self.assertNotEqual(older, video)
            video = older
            self.assertEqual(found(link('push-in'))['version'], 2)
            self.assertIsNone(found(link('rise')))
            self.assertIsNone(found())


if __name__ == '__main__':
    unittest.main()
