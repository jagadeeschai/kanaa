"""The sounds of the film effects: made in code, heard in both ears, landing when they say."""
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import effect_sounds
from app.services.timeline_schema import Timeline

RATE = effect_sounds.RATE
# kind -> (seconds, when it lands)
ORDERS = {'titles': (8.0, 5.05), 'flight': (3.0, 1.7), 'glass': (2.4, 0.33), 'gather': (1.6, 0), 'shimmer': (2.0, 0), 'sand': (2.6, 0), 'ribbons': (5, 0),
          'energy': (5, 0), 'rain': (4, 0), 'breeze': (4, 0), 'night': (4, 0), 'page': (1.5, 0), 'shut': (3.5, 2.4), 'pour': (2.4, 0), 'thunder': (4.0, 1.06), 'petals': (2.4, 0), 'portal': (2.6, 1.33), 'teleport': (3.3, 1.59), 'halt': (2.5, 0.5), 'resume': (2.0, 0.5)}


def loudness(sound: np.ndarray, width: float = .05) -> np.ndarray:
    size = int(width * RATE)
    return np.sqrt(np.convolve((sound ** 2).mean(axis=1), np.ones(size) / size, 'same'))


class EffectSounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.heard = {kind: effect_sounds.KINDS[kind](*ORDERS[kind]) for kind in effect_sounds.KINDS}

    def test_every_kind_is_stereo_clean_and_as_long_as_asked(self):
        self.assertEqual(set(ORDERS), set(effect_sounds.KINDS))
        for kind, sound in self.heard.items():
            with self.subTest(kind):
                self.assertEqual(sound.shape[1], 2)
                self.assertTrue(np.isfinite(sound).all())
                self.assertLessEqual(np.abs(sound).max(), 1)
                self.assertGreater(np.sqrt((sound ** 2).mean()), .02, 'too quiet to be heard')
                self.assertLess(max(np.abs(sound[0]).max(), np.abs(sound[-1]).max()), .02, 'a click at an end')
                self.assertLess(np.abs(sound.mean(axis=0)).max(), .01)
                self.assertGreater(np.abs(sound[:, 0] - sound[:, 1]).max(), .01, 'the same in both ears')
                self.assertGreaterEqual(len(sound) / RATE, ORDERS[kind][0] - .01)

    def test_what_lands_is_loudest_when_it_lands(self):
        for kind, seconds, lands in (('titles', 8.0, 5.05), ('titles', 6.0, 3.05), ('flight', 3.0, 1.7), ('flight', 2.4, 1.05), ('glass', 2.4, .33), ('glass', 2.2, .15), ('thunder', 4.2, 1.19), ('thunder', 2.65, .05), ('shut', 3.5, 2.4), ('shut', 2.6, 1.3), ('portal', 2.6, 1.33), ('portal', 2.0, .89), ('teleport', 3.3, 1.59), ('teleport', 1.8, .71), ('halt', 2.5, .5), ('halt', 2.1, .1), ('resume', 2.0, .5)):
            with self.subTest(kind, lands=lands):
                self.assertAlmostEqual(np.argmax(loudness(effect_sounds.KINDS[kind](seconds, lands))) / RATE, lands, delta=.12)

    def test_steady_ones_are_steady_and_long_ones_never_stop(self):
        for kind in ('ribbons', 'energy', 'rain', 'breeze', 'night'):
            with self.subTest(kind):
                level = loudness(self.heard[kind], .5)[RATE // 2:-RATE // 2]
                self.assertGreater(level.min(), level.max() * .2)

    def test_pieces_come_together_louder_as_they_near(self):
        level = loudness(self.heard['gather'], .2)
        self.assertGreater(level[int(1.3 * RATE)], 2 * level[int(.3 * RATE)])


class Kept(unittest.TestCase):
    def test_a_sound_is_made_once_and_bad_orders_are_refused(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(settings, 'data_dir', Path(folder)):
            client = TestClient(app)
            order = {'sounds': [{'kind': 'glass', 'seconds': 2.2, 'lands': .33}, {'kind': 'rain', 'seconds': 2}, {'kind': 'glass', 'seconds': 2.2, 'lands': .33}]}
            first = client.post('/api/effect-sounds', json=order).json()['sounds']
            self.assertEqual(first[0], first[2])
            self.assertNotEqual(first[0]['asset_id'], first[1]['asset_id'])
            files = list((Path(folder) / 'video_audio').iterdir())
            self.assertEqual({file.name for file in files}, {sound['asset_id'] for sound in first})
            with wave.open(str(Path(folder) / 'video_audio' / first[0]['asset_id'])) as sound:
                self.assertEqual((sound.getnchannels(), sound.getframerate(), round(sound.getnframes() / RATE, 3)), (2, RATE, first[0]['duration']))
            with patch.dict(effect_sounds.KINDS, {'glass': None, 'rain': None}):  # Not made again.
                self.assertEqual(client.post('/api/effect-sounds', json=order).json()['sounds'], first)
            for bad in ({'kind': 'thunderclap', 'seconds': 2}, {'kind': 'rain'}, {'kind': 'rain', 'seconds': 'long'}):
                self.assertEqual(client.post('/api/effect-sounds', json={'sounds': [bad]}).status_code, 422)

    def test_the_timeline_keeps_which_effects_have_one(self):
        timeline = {'format': {'width': 1280, 'height': 720, 'fps': 30}, 'layers': [{'id': 'main', 'kind': 'video', 'items': []}]}
        self.assertIsNone(Timeline.model_validate(timeline).effect_sounds)
        self.assertEqual(Timeline.model_validate({**timeline, 'effect_sounds': ['fx-rain-a']}).model_dump()['effect_sounds'], ['fx-rain-a'])


if __name__ == '__main__':
    unittest.main()
