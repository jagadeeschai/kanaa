"""Clothes in another colour: what counts as the cloth, whose it is, and what the engine draws."""
import json
import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from app.core.config import settings
from app.services import dye_service as dye

SKIN, NAVY, CREAM, MUSTARD, HAIR, GRASS = ([.80, .53, .34], [.22, .18, .25], [.89, .75, .60], [.67, .42, .03], [.10, .08, .07], [.35, .55, .15])


def person(wide=400, high=600) -> tuple[np.ndarray, dict]:
    """Somebody in a navy shirt over cream, a mustard border on it, with a gold ring on a bare arm. And where each is."""
    picture, where = np.zeros((high, wide, 3), np.float32) + GRASS, {}
    for name, colour, (x0, y0, x1, y1) in (('hair', HAIR, (150, 40, 250, 90)), ('face', SKIN, (160, 90, 240, 170)), ('shirt', NAVY, (100, 180, 300, 340)), ('arm', SKIN, (60, 190, 98, 400)),
                                           ('ring', MUSTARD, (72, 380, 84, 386)), ('sari', CREAM, (100, 340, 300, 580)), ('border', MUSTARD, (100, 560, 300, 580))):
        picture[y0:y1, x0:x1] = colour
        where[name] = (slice(y0 + 3, y1 - 3), slice(x0 + 3, x1 - 3)) if name != 'ring' else (slice(y0, y1), slice(x0, x1))
    return picture, where


def looked_at(folder: Path, picture: np.ndarray, figures=((.13, .05, .64, .93),), name='photo.png') -> dict:
    path = folder / name
    Image.fromarray((picture * 255).round().astype(np.uint8)).save(path)
    return {'path': path, 'image': Image.open(path).convert('RGB'), 'small': np.asarray(Image.open(path).convert('RGB'), np.float32) / 255, 'figures': list(figures), 'faces': [[.40, .15, .20, .133]]}


def outline(cloths):
    """Stands for the outline model: the whole figure round a tap, arms and all, as it often answers."""
    def picked(path, image, taps, figures, size, folder, like=None):
        found = np.zeros((size[1], size[0]), bool)
        if taps and like is None:
            found[round(.3 * size[1]):round(.97 * size[1]), round(.13 * size[0]):round(.77 * size[0])] = True
        return found
    return picked


class Colours(unittest.TestCase):
    def test_shade_and_sun_are_the_same_cloth_and_skin_is_not(self):
        at = lambda *colours: dye.apart(np.array([colours], np.float32), CREAM)[0]
        shade, sun, skin, mustard = at([.61, .45, .27], [1.0, .88, .76], SKIN, MUSTARD)
        self.assertLess(max(shade, sun), .2)
        self.assertGreater(mustard, .4)
        shaded = np.array([[[.61, .45, .27]]], np.float32)  # As deep as skin is, yet the cloth's own colour.
        self.assertGreater(dye.likeness(shaded, CREAM, [SKIN], .3)[0, 0], .5)
        self.assertLess(dye.likeness(np.array([[SKIN]], np.float32), CREAM, [SKIN], .3)[0, 0], .1)

    def test_black_hair_is_no_cream_sari(self):
        hair = np.array([[HAIR]], np.float32)
        self.assertLess(dye.likeness(hair, CREAM, [], .3, mid=.75)[0, 0], .1)


class ThePlan(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.picture, self.where = person()
        self.looked = looked_at(self.folder, self.picture)
        whole = (self.picture != np.array(GRASS, np.float32)).any(axis=2)
        for name, stand_in in (('_picked', outline(None)), ('_persons', lambda looked: looked.get('persons', [whole]))):
            patcher = patch.object(dye, name, stand_in)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tap(self, name, colour='#c43a68', **more):
        rows, across = self.where[name]
        return {'taps': [{'x': (across.start + across.stop) / 2 / 400, 'y': (rows.start + rows.stop) / 2 / 600, 'keep': True}], 'colour': colour, **more}

    def test_only_the_tapped_cloth_is_taken_though_the_outline_has_the_arm_too(self):
        made, = dye.planned(self.looked, [self.tap('shirt')], self.folder)
        like = made['like']
        self.assertGreater(like[self.where['shirt']].mean(), .98)
        for other in ('arm', 'sari', 'face', 'hair'):
            self.assertLess(like[self.where[other]].mean(), .02, other)
        self.assertEqual(Image.open(made['mask']).size, (400, 600))

    def test_all_over_her_takes_the_border_and_leaves_the_jewellery(self):
        made, = dye.planned(self.looked, [self.tap('border', everywhere=True)], self.folder)
        mask = np.asarray(Image.open(made['mask']).convert('RGB'))[..., 0]
        self.assertGreater(mask[self.where['border']].min(), 200)
        self.assertLess(mask[self.where['ring']].max(), 130)

    def test_the_lit_edge_of_a_sleeve_goes_to_the_sleeve_that_of_an_arm_stays_and_a_butterfly_keeps_its_wings(self):
        empty = lambda: np.zeros((600, 400), bool)
        whole, sleeve, arm, sari, butterfly, wing = (empty() for _ in range(6))
        whole[180:580, 96:300], sleeve[180:300, 96:180], arm[300:400, 96:140], sari[300:580, 140:300], butterfly[400:420, 200:220], wing[405:415, 205:215] = (True,) * 6
        small = np.zeros((600, 400, 3), np.float32) + GRASS
        for where, colour in ((sari, CREAM), (sleeve, MUSTARD), (arm, SKIN), (butterfly, MUSTARD), (wing, [.95, .83, .68])):
            small[where] = colour
        small[180:400, 96:100] = [1, .88, .58]  # The sun along the sleeve and on down the arm.
        edge = empty()
        edge[180:296, 96:100] = True
        cream, mustard = (sari | edge | wing) & ~(butterfly & ~wing), (sleeve & ~edge) | (butterfly & ~wing)
        made = [{'where': [cream, empty(), cream.copy()], 'rather': ~cream}, {'where': [mustard, empty(), mustard.copy()], 'rather': ~mustard & ~edge}]
        dye._sunlit(made, small, whole)
        self.assertGreater(made[1]['where'][1][edge].mean(), .97)
        self.assertFalse(made[0]['where'][2][edge & made[1]['where'][1]].any())
        self.assertFalse(made[1]['where'][1][310:400, 96:100].any())
        self.assertTrue(made[0]['where'][2][wing].all())

    def test_the_lit_edge_of_a_sari_is_not_lost_to_the_strip_of_ground_beside_it(self):
        empty = lambda: np.zeros((600, 400), bool)
        whole, sari, edge = empty(), empty(), empty()
        whole[180:580, 96:304], sari[180:580, 96:300], edge[184:576, 295:300] = True, True, True  # Their outline is taken a little wide.
        small = np.zeros((600, 400, 3), np.float32) + GRASS
        small[sari], small[edge] = CREAM, [1, .95, .85]
        made = [{'where': [sari.copy(), empty(), sari & ~edge], 'rather': ~sari}]
        dye._sunlit(made, small, whole)
        self.assertGreater((made[0]['where'][0] & made[0]['where'][1])[edge].mean(), .97)

    def test_nothing_there_is_said_plainly(self):
        with self.assertRaisesRegex(ValueError, 'Nothing of that colour'):
            dye.render(self.looked['path'], [{'cloth': [.1, .2, .9], 'colour': '#ffffff'}], self.folder / 'out.jpg', looked=self.looked)

    def test_the_same_clothes_are_found_on_whoever_wears_them_all(self):
        parts = [self.tap('sari', '#f0bcc8'), self.tap('border', everywhere=True)]
        clothes = dye.clothes_of(self.looked, parts, dye.planned(self.looked, parts, self.folder))
        self.assertEqual([each['who'] for each in clothes], [0, 0])
        # Two people side by side: one in cream alone, and then the one who has the border as well.
        plain = self.picture.copy()
        plain[self.where['border'][0].start - 3:self.where['border'][0].stop + 3, 100:300] = CREAM
        plain[380:386, 72:84] = SKIN
        both = looked_at(self.folder, np.hstack([plain, self.picture]), name='two.png')
        first, second = np.zeros((600, 800), bool), np.zeros((600, 800), bool)
        whole = (self.picture != np.array(GRASS, np.float32)).any(axis=2)
        first[:, :400], second[:, 400:] = whole, whole
        both['persons'], both['faces'] = [first, second], [[.20, .15, .10, .133], [.70, .15, .10, .133]]
        found = dye.same_clothes(both, clothes)
        self.assertEqual(len(found), 2)
        self.assertTrue(all((each['area'] == second).all() for each in found))
        # Somebody in other clothes altogether is left alone.
        other = looked_at(self.folder, np.where((np.abs(self.picture - np.array(MUSTARD)) < .01).all(axis=2, keepdims=True), np.array(NAVY, np.float32), self.picture).astype(np.float32), name='other.png')
        with patch.object(dye, '_small_ones', lambda *_: []):
            self.assertEqual(dye.same_clothes(other, clothes), [])


@unittest.skipUnless(shutil.which('swiftc'), 'needs the Mac')
class TheEngine(unittest.TestCase):
    def test_the_cloth_takes_the_colour_and_keeps_its_folds_and_all_else_stays(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        picture, where = person()
        folds = 1 + .25 * np.sin(np.arange(400) / 9)[None, :, None]
        rows = slice(180, 340)
        picture[rows, 100:300] *= folds[:, 100:300]
        looked = looked_at(folder, picture)
        with patch.object(dye, '_picked', outline(None)):
            dye.render(looked['path'], [{'taps': [{'x': .5, 'y': .43, 'keep': True}], 'colour': '#b2885e'}], folder / 'out.png', looked=looked)
        made = np.asarray(Image.open(folder / 'out.png').convert('RGB'), np.float32) / 255
        shirt = made[where['shirt']]
        np.testing.assert_allclose(np.median(shirt.reshape(-1, 3), axis=0), [.698, .533, .369], atol=.05)
        self.assertGreater(np.corrcoef((shirt @ dye.BRIGHT).ravel(), (looked['small'][where['shirt']] @ dye.BRIGHT).ravel())[0, 1], .97)
        for other in ('arm', 'sari', 'face', 'hair'):
            self.assertLess(np.abs(made[where[other]] - looked['small'][where[other]]).max(), .012, other)


class TheRoutes(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app)
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        from app.services.media_service import index_media
        target = settings.data_dir / 'media' / f'{uuid.uuid4().hex}.png'
        target.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray((person()[0] * 255).astype(np.uint8)).save(target)
        self.photo = index_media(target, 'dye-test.png')['id']

    def test_a_change_needs_a_tap_and_a_colour_and_only_what_was_made_is_served(self):
        part = {'taps': [{'x': .5, 'y': .5}], 'colour': '#aa3355'}
        with patch('app.services.click_select.available', lambda: True):
            address = f'/api/photos/{self.photo}/clothes/preview'
            self.assertEqual(self.client.post(address, json={'parts': []}).status_code, 422)
            self.assertEqual(self.client.post(address, json={'parts': [{**part, 'colour': 'red'}]}).status_code, 422)
            self.assertEqual(self.client.post(address, json={'parts': [{**part, 'taps': [{'x': .5, 'y': .5, 'keep': False}]}]}).status_code, 400)
        with patch('app.services.click_select.available', lambda: False):
            self.assertEqual(self.client.post(address, json={'parts': [part]}).status_code, 409)
        self.assertEqual(self.client.get('/api/clothes/..%2F..%2Fmotion.db').status_code, 404)
        self.assertEqual(self.client.get('/api/clothes/' + 'a' * 20).status_code, 404)

    def test_what_is_kept_becomes_a_picture_of_its_own(self):
        token = 'b' * 20
        made = dye.made_path(token)
        made.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (40, 30), '#c43a68').save(made)
        answer = self.client.post('/api/clothes/keep', json={'pictures': {self.photo: token}})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(self.client.post('/api/clothes/keep', json={'pictures': {self.photo: token}}).json(), answer.json())  # Asked for again after an undo.
        new = answer.json()['made'][str(self.photo)]
        self.assertNotEqual(new['id'], self.photo)
        self.assertEqual(new['filename'], 'dye-test (new colours).jpg')
        self.assertEqual(self.client.post('/api/clothes/keep', json={'pictures': {self.photo: 'c' * 20}}).status_code, 409)


if __name__ == '__main__':
    unittest.main()
