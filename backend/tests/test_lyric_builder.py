"""Building film credits must not discard lyrics sharing the old credit layer."""
import shutil
import unittest
from unittest.mock import Mock

from kanaa_mcp.lyric_builder import build_lyric_video
from app.services.timeline_schema import Timeline


@unittest.skipUnless(shutil.which('node'), 'node builds the lyric timeline')
class CreditReplacement(unittest.TestCase):
    def build(self, song_details=True, song_by='Poet'):
        api = Mock()
        api.post.return_value = {'id': 42}
        media = Mock(return_value={'width': 640, 'height': 360})
        result = build_lyric_video(api, media, Mock(), Mock(), Mock(), Mock(), Mock(),
                                  name='Song', song_asset_id='a'*32, song_seconds=30,
                                  cues=[{'text': 'First lyric', 'start': 1, 'end': 6}, {'text': 'Second lyric', 'start': 12, 'end': 18, 'review': True}],
                                  scenes=[{'media_id': 1, 'start': 0}], lyric_motion='plain',
                                  lights=False, shots=False, night_sky=False, lamp_glow=False,
                                  song_details=song_details, song_by=song_by, music='Composer')
        recipe = api.put.call_args.args[1]['recipe']
        Timeline.model_validate(recipe)
        return recipe, result

    def test_film_credits_keep_every_lyric_on_the_shared_layer(self):
        recipe, result = self.build()
        text = [item for layer in recipe['layers'] if layer['kind'] == 'text' for item in layer['items']]
        lyrics = [item for item in text if item['id'].startswith('lyric-line-')]
        self.assertEqual([item['text'] for item in lyrics], ['First lyric', 'Second lyric'])
        self.assertFalse(any(item['id'].startswith(('opening-', 'closing-')) for item in text))
        self.assertTrue(any(item['id'] == 'credit-end-names' for item in text))
        self.assertEqual(result['project_id'], 42)
        self.assertEqual(['ask:timing' in (item.get('own') or []) for item in lyrics], [False, True])  # The person is asked about the one Kanaa was not sure of.

    def test_the_plain_credit_cards_still_keep_the_lyrics_when_film_credits_are_off(self):
        recipe, _ = self.build(song_details=False)
        ids = [item['id'] for layer in recipe['layers'] if layer['kind'] == 'text' for item in layer['items']]
        self.assertEqual(sum(id.startswith('lyric-line-') for id in ids), 2)
        self.assertIn('opening-3', ids)


def shot(name, picture, start, length, **more):
    return {'id': name, 'media_id': picture, 'start': start, 'in': 0, 'out': length, 'speed': 1, 'transform': {'x': 0.5, 'y': 0.5, 'scale': 1.2, 'opacity': 1, 'rotation': 0}, **more}


class LivingShots(unittest.TestCase):
    def test_each_shot_keeps_its_place_and_framing_and_the_chorus_moves_more(self):
        from kanaa_mcp import living_shots
        zoom = {'x': 0.6, 'y': 0.5, 'scale': 1.6, 'opacity': 1, 'rotation': -1, 'keyframes': {'scale': [{'t': 0, 'v': 1.6}, {'t': 8, 'v': 1.8}], 'rotation': [{'t': 0, 'v': -1}, {'t': 8, 'v': 1}], 'opacity': [{'t': 0, 'v': 0}, {'t': 1, 'v': 1}]}}
        items = [shot('brand-intro', 9, 0, 5.5), shot('lyric-scene-1', 1, 5.5, 8, transform=zoom), shot('lyric-scene-1-2', 1, 13.5, 6.123), shot('lyric-scene-2', 7, 19.623, 9)]
        timeline = {'layers': [{'items': [dict(item) for item in items]}]}
        asked, told = [], []

        def make(picture, seconds, move, strength):
            asked.append((picture, seconds, move, strength))
            return 100 + len(asked)
        result = living_shots.add(timeline, lambda media: media < 7, make, [(13, 20)], lambda done, total: told.append((done, total)))
        now = timeline['layers'][0]['items']
        self.assertEqual([(clip['id'], clip['start'], round(clip['out'] - clip['in'], 6)) for clip in now], [(clip['id'], clip['start'], round(clip['out'] - clip['in'], 6)) for clip in items])
        self.assertEqual([(picture, seconds, strength) for picture, seconds, _, strength in asked], [(1, 9.2, living_shots.VERSE), (1, 7.32, living_shots.CHORUS)])
        self.assertNotEqual(asked[0][2], asked[1][2])
        self.assertEqual(now[1]['transform'], {'x': 0.6, 'y': 0.5, 'scale': 1.7, 'opacity': 1, 'rotation': 0, 'keyframes': {'opacity': zoom['keyframes']['opacity']}})
        self.assertEqual(now[1]['living']['original_media_id'], 1)
        self.assertEqual(now[3], items[3])  # A video stays as it is.
        self.assertEqual((result, told), ({'made': [101, 102], 'shots': 2, 'still': 0, 'why': None}, [(0, 2), (1, 2)]))

    def test_a_picture_that_cannot_be_made_keeps_its_zoom_but_stopping_stops(self):
        from app.services.job_service import JobCancelled
        from kanaa_mcp import living_shots
        timeline = {'layers': [{'items': [shot('lyric-scene-1', 1, 0, 8), shot('lyric-scene-2', 2, 8, 8)]}]}
        before = dict(timeline['layers'][0]['items'][0])
        result = living_shots.add(timeline, lambda media: True, Mock(side_effect=[RuntimeError('no models'), 50]))
        self.assertEqual(timeline['layers'][0]['items'][0], before)
        self.assertEqual((result['shots'], result['still'], result['why']), (1, 1, 'no models'))
        with self.assertRaises(JobCancelled):
            living_shots.add(timeline, lambda media: True, Mock(), on_shot=Mock(side_effect=JobCancelled()))


@unittest.skipUnless(shutil.which('node'), 'node builds the lyric timeline')
class LivingBuild(unittest.TestCase):
    def build(self, **more):
        api = Mock()
        api.post.side_effect = lambda path, body=None: {'status': 'ready', 'output_photo_id': 77} if path.endswith(('/living', '/lights')) else {'id': 42}
        media = Mock(return_value={'width': 640, 'height': 360, 'media_type': 'image'})
        progress = Mock()
        result = build_lyric_video(api, media, Mock(), Mock(), Mock(), Mock(), Mock(), name='Song', song_asset_id='a' * 32, song_seconds=30, cues=[{'text': 'First lyric', 'start': 1, 'end': 6}],
                                   scenes=[{'media_id': 1, 'start': 0}, {'media_id': 2, 'start': 14}], lyric_motion='plain', lights=False, shots=False, song_details=False, progress=progress, **more)
        recipe = api.put.call_args.args[1]['recipe']
        Timeline.model_validate(recipe)
        return recipe, result, [call.args[0] for call in api.post.call_args_list], progress

    def test_new_lyric_videos_are_living_without_the_flat_lights(self):
        recipe, result, posts, progress = self.build()
        scenes = [clip for clip in recipe['layers'][0]['items'] if clip['id'].startswith('lyric-scene-')]
        self.assertTrue(scenes and all(clip['media_id'] == 77 and clip['living'] for clip in scenes))
        self.assertGreaterEqual(result['living']['shots'], 2)
        self.assertFalse(any(path.endswith('/lights') for path in posts))
        progress.assert_called()

    def test_switched_off_the_pictures_pan_and_the_lights_come_back(self):
        recipe, result, posts, _ = self.build(living=False)
        self.assertFalse(any(clip.get('living') for clip in recipe['layers'][0]['items']))
        self.assertTrue(any(path.endswith('/lights') for path in posts))
        self.assertIsNone(result['living'])


class PaintedFaces(unittest.TestCase):
    def test_oil_keeps_the_fine_drawing_of_a_face(self):
        import tempfile
        from pathlib import Path
        import cv2
        import numpy as np
        from kanaa_mcp import scene_motion
        with tempfile.TemporaryDirectory() as folder:
            face = np.full((400, 600, 3), (120, 150, 200), np.uint8)
            cv2.line(face, (280, 200), (320, 200), (40, 40, 60), 3)  # A closed eye.
            cv2.imwrite(f'{folder}/a.png', face)
            painted = scene_motion.paint(Path(folder) / 'a.png', 'oil').astype(int)
            self.assertGreater(painted[190, 300].sum() - painted[200, 300].sum(), 90, 'the eye is still drawn')


class CopiesFoundAgain(unittest.TestCase):
    def test_a_painting_is_never_another_songs_picture_of_the_same_name(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        from kanaa_mcp.lyric_builder import painting
        library = []

        def upload(path, file):
            library.append({'id': len(library) + 1, 'filename': file.name})
            return library[-1]
        api = Mock(upload=Mock(side_effect=upload))
        listed = lambda **asked: [item for item in library if asked['query'] in item['filename']]
        with tempfile.TemporaryDirectory() as folder:
            songs = []
            for number, colour in enumerate([(200, 40, 40), (40, 40, 200)]):
                songs.append(Path(folder) / str(number) / 'AI scene 5.png')
                songs[-1].parent.mkdir()
                Image.new('RGB', (96, 64), colour).save(songs[-1])
            first, second, again = (painting(api, listed, picture, 'AI scene 5', 'dream') for picture in (*songs, songs[0]))
        self.assertNotEqual(first, second)
        self.assertEqual(first, again)
