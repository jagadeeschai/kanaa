"""Several songs overnight: every song heard, planned and drawn, looked at in one sitting, then built; trouble stays with its song and nothing is paid for twice."""
import threading
import time
import unittest
from unittest.mock import patch

from app.core.config import settings
from app.services import song_batch_service as batches, song_video_service as service
from tests import test_song_video as one_song

ASSET, CUES = one_song.ASSET, one_song.CUES
LIKE = {'mood': 'energetic', 'credits': {'brand_intro': False}}


class SeveralSongs(unittest.TestCase):
    key, photo, drawing = one_song.Jobs.key, one_song.Jobs.photo, one_song.Jobs.drawing

    def setUp(self):
        one_song.Jobs.setUp(self)
        self.built, self.refused = [], set()
        heard = {'cues': [{**cue, 'review': n == 3} for n, cue in enumerate(CUES)], 'language': 'ta', 'coverage': 1, 'unsure': 1, 'voice': True}
        self.listen = patch.object(service, 'listen', side_effect=lambda *a, **k: heard).start()

        def build(api, *helpers, **params):
            if params['name'] in self.refused:
                raise ValueError('This one could not be built.')
            self.built.append(params)
            return {'project_id': 100 + len(self.built), 'living': None}
        patch('kanaa_mcp.lyric_builder.build_lyric_video', build).start()
        self.room = patch.object(batches, 'room', return_value={'free': 900 * 10 ** 9, 'spare': batches.SPARE, 'a_second': batches.BYTES_A_SECOND}).start()
        patch.object(batches, 'EVERY', 0.02).start()
        self.addCleanup(patch.stopall)
        self.addCleanup(self.rest)

    def rest(self):
        batches.stop()
        if batches._thread:
            batches._thread.join(10)

    def song(self, name, **more):
        return {'name': name, 'asset_id': ASSET, 'seconds': 110, 'cues': CUES, 'feel': 'calm', **more}

    def ask(self, path='', status=200, **body):
        answer = self.client.post(f'/api/song-batch{path}', json=body)
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()

    def now(self):
        return self.client.get('/api/song-batch').json()['batch']

    def settled(self, state):
        for _ in range(600):
            now = self.now()
            if now['state'] != 'working':
                self.assertEqual(now['state'], state, now)
                return now
            time.sleep(0.02)
        self.fail('The songs did not end.')

    def test_own_photos_go_straight_through(self):
        mine = [self.photo() for _ in range(2)]
        many = [self.photo() for _ in range(6)]
        self.ask(songs=[self.song('one', photos=mine, credits={'singers': 'Kavin'}), self.song('two', photos=many)], ai=False, build={'singers': 'Priya', 'music': 'Raja'})
        now = self.settled('finished')
        self.assertEqual([(song['state'], song['project_id'], song['unsure']) for song in now['songs']], [('done', 101, 1), ('done', 102, 1)])
        self.assertEqual([[scene['media_id'] for scene in made['scenes']] for made in self.built], [mine * 2, many], 'photos come again when there are few, and each is used when there are many')
        self.assertEqual([(made['singers'], made['music'], made['look']) for made in self.built], [('Kavin', 'Raja', 'calm'), ('Priya', 'Raja', 'calm')])
        self.assertEqual(self.client.delete('/api/song-batch').status_code, 200)
        self.assertIsNone(self.now())

    def test_ai_pictures_wait_for_one_look_over_all_the_songs(self):
        self.key()
        first, second = self.drawing()
        with first, second:
            songs = [self.song('one'), self.song('two')]
            self.ask(songs=songs, ai=True, pictures_to_make=7, status=400)
            self.assertEqual(self.asked, [])
            self.ask(songs=songs, ai=True, pictures_to_make=8)
            now = self.settled('look')
            self.assertEqual((len(self.asked), self.built), (8, []), 'nothing is built before the person has looked')
            one, two = now['songs']
            self.assertTrue(all(scene['media_id'] and scene['drawn'] and scene['lines'] for song in now['songs'] for scene in song['scenes']))
            self.ask(songs=songs, ai=True, pictures_to_make=8, status=400)  # The pictures paid for are not thrown away.
            mine = self.photo()
            looks = {one['id']: {'swapped': {0: mine}, 'again': {2: 'he walks home at dusk'}}}
            self.ask('/go-on', looks=looks, pictures_to_make=0, status=400)
            self.ask('/go-on', looks=looks, pictures_to_make=1)
            after = self.settled('look')
            self.assertEqual(len(self.asked), 9)
            self.assertIn('he walks home at dusk', self.asked[-1][0])
            self.assertEqual([a['media_id'] == b['media_id'] for a, b in zip(one['scenes'], after['songs'][0]['scenes'])], [False, True, False, True])
            self.assertEqual([scene['drawn'] for scene in after['songs'][0]['scenes']], [False, True, True, True])
            self.assertEqual(after['songs'][1]['scenes'], two['scenes'])
            self.ask('/go-on')
            self.settled('finished')
        self.assertEqual((len(self.asked), [made['name'] for made in self.built], self.built[0]['scenes'][0]['media_id']), (9, ['one', 'two'], mine))

    def test_one_songs_trouble_does_not_stop_the_others(self):
        mine = [self.photo()]
        self.refused = {'two'}
        self.ask(songs=[self.song(name, photos=mine) for name in ('one', 'two', 'three')], ai=False)
        now = self.settled('finished')
        self.assertEqual([(song['state'], song['note']) for song in now['songs']], [('done', None), ('failed', 'This one could not be built.'), ('done', None)])
        heard, self.refused = self.listen.call_count, set()
        self.ask('/try-again')
        self.assertEqual([song['state'] for song in self.settled('finished')['songs']], ['done'] * 3)
        self.assertEqual((self.listen.call_count, len(self.built)), (heard, 3), 'it carries on from where it was')
        self.ask('/try-again', status=400)

    def test_a_video_the_person_ran_again_themselves_is_not_made_twice(self):
        self.refused = {'one'}
        self.ask(songs=[self.song('one', photos=[self.photo()])], ai=False)
        self.settled('finished')
        self.refused = set()
        job = batches._read()['songs'][0]['job_id']
        self.assertEqual(self.client.post(f'/api/jobs/{job}/retry').status_code, 200)
        one_song.Jobs.done(self, job)
        self.ask('/try-again')
        self.assertEqual((self.settled('finished')['songs'][0]['project_id'], len(self.built)), (101, 1))

    def test_a_picture_that_fails_costs_only_the_rest(self):
        self.key()
        first, second = self.drawing(fail=(2,))
        with first, second:
            self.ask(songs=[self.song('one')], ai=True, pictures_to_make=4)
            song = self.settled('finished')['songs'][0]
            kept, left = 4 - song['missing'], song['missing']
            self.assertEqual((song['state'], 'limit' in song['note'], kept >= 2), ('failed', True, True))
            before = len(self.asked)
            self.ask('/try-again', pictures_to_make=left - 1, status=400)
            self.ask('/try-again', pictures_to_make=left)
            self.settled('look')
            self.assertEqual(len(self.asked) - before, left)

    def test_stopping_keeps_what_is_done_and_a_restart_can_be_carried_on(self):
        mine, going, go = [self.photo()], threading.Event(), threading.Event()
        usual = self.listen.side_effect

        def slow(*rest, **more):
            going.set()
            go.wait(10)
            return usual()
        self.ask(songs=[self.song('one', photos=mine), self.song('two', photos=mine)], ai=False)
        self.settled('finished')
        self.listen.side_effect = slow
        self.ask(songs=[self.song('three', photos=mine), self.song('four', photos=mine)], ai=False)
        self.assertTrue(going.wait(10))
        self.assertEqual(self.client.delete('/api/song-batch').status_code, 400)
        self.assertTrue(self.ask('/stop')['success'])
        now = self.settled('finished')
        go.set()
        self.assertEqual([song['state'] for song in now['songs']], ['stopped', 'stopped'])
        batches._set(now['songs'][0]['id'], state='working')
        batches.recover_after_restart()
        self.assertEqual((self.now()['songs'][0]['state'], self.now()['songs'][0]['note']), ('stopped', batches.INTERRUPTED))
        self.listen.side_effect = usual
        self.ask('/try-again')
        self.assertEqual([song['state'] for song in self.settled('finished')['songs']], ['done', 'done'])

    def test_what_a_song_lacks_is_said_before_anything_starts(self):
        mine = [self.photo()]
        for songs, ai in (([self.song('one')], False), ([self.song('one')], True), ([self.song('one', photos=mine, asset_id='d' * 32)], False), ([self.song('one', photos=[999])], False), ([self.song('one', photos=mine, cues=[], lines=[' '])], False)):
            self.ask(songs=songs, ai=ai, pictures_to_make=8, status=400)
        self.room.return_value = {**self.room.return_value, 'free': batches.SPARE + 100 * batches.BYTES_A_SECOND}
        self.assertIn('space', self.ask(songs=[self.song('one', photos=mine)], ai=False, status=400)['detail'])
        self.assertIsNone(self.now())

    def test_space_running_out_overnight_stops_only_what_does_not_fit(self):
        mine = [self.photo()]
        roomy, full = self.room.return_value, {**self.room.return_value, 'free': batches.SPARE}
        self.room.side_effect = lambda: full if self.built else roomy
        self.ask(songs=[self.song('one', photos=mine), self.song('two', photos=mine)], ai=False)
        now = self.settled('finished')
        self.assertEqual([(song['state'], song['note']) for song in now['songs']], [('done', None), ('failed', batches.NO_ROOM)])

    def test_a_songs_own_style_sets_its_mood(self):
        from app.services import song_style_service as styles
        from kanaa_mcp import song_style
        mine = [self.photo()]
        with patch.object(styles, 'find', return_value=LIKE), patch.object(song_style, 'choices', return_value={'karaoke': True}):
            self.ask(songs=[self.song('one', photos=mine, like={'style_id': 'fire'}), self.song('two', photos=mine)], ai=False)
            self.settled('finished')
        self.assertEqual([(made['look'], 'style' in made) for made in self.built], [('energetic', True), ('calm', False)])
        self.assertTrue((settings.data_dir / 'song-batch.json').is_file())


if __name__ == '__main__':
    unittest.main()
