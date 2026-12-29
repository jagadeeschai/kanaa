"""Song to video: the scenes written on this Mac, lines settled at their times, pictures paid for once, and the three jobs."""
import json
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import lyric_image_service as pictures, render_queue_service, song_story_service as story, song_video_service as service
from app.services.ai_settings_service import save_settings
from app.services.media_service import get_media, index_media

ASSET = 'c' * 32
TAMIL = ['வா வா வெண்ணிலவே', 'மயிலே ஆடி வா', 'நிலவே வா வா', 'பூவே புன்னகை வா', 'கடலில் ஓடம்', 'நிலவே நில்லு', 'கண்ணே கேளு', 'மீண்டும் வா வா']
CUES = [{'text': text, 'start': 5.0 + 12 * n, 'end': 10.0 + 12 * n} for n, text in enumerate(TAMIL)]


class Story(unittest.TestCase):
    def test_words_show_what_they_name_in_both_languages(self):
        self.assertIn(('time', 'a full silver moon in a clear night sky'), story.shown_by('வா வா வெண்ணிலவே'))
        self.assertIn(('thing', 'a peacock with its tail open nearby'), story.shown_by('மயிலே ஆடி வா'))
        self.assertIn(('time', 'soft monsoon rain with wet, shining ground'), story.shown_by('Dancing in the rain'))
        self.assertIn('sea', story.shown_by('கடலில் ஓடம்')[0][1])
        self.assertEqual(story.shown_by('train brains மானம்'), [])

    def test_a_plan_covers_every_line_once_and_is_english(self):
        for who in story.CAST:
            for feel in story.MOODS:
                plan = story.write(CUES, 110, feel, who, '', 'ta')
                self.assertEqual([scene['first'] for scene in plan['scenes']], [0, *[scene['end'] for scene in plan['scenes']][:-1]])
                self.assertEqual(plan['scenes'][-1]['end'], len(CUES))
                self.assertEqual(len({scene['visual'] for scene in plan['scenes']}), len(plan['scenes']))
                for text in (plan['bible'], *(scene['visual'] for scene in plan['scenes'])):
                    pictures.require_english_visual_prompt(text)
                self.assertLessEqual(len(plan['bible']), 1500)

    def test_the_song_sets_place_and_light_unless_told_otherwise(self):
        plan = story.write(CUES, 110, 'romantic', 'couple', '', 'ta')
        self.assertIn('silver moon', plan['bible'])
        self.assertIn('seashore', plan['bible'])
        self.assertIn('temple', story.write(CUES, 110, 'romantic', 'couple', '', 'ta', 'temple')['bible'])
        self.assertNotIn('couple', json.dumps(story.write(CUES, 110, 'calm', 'nobody', '', 'ta')))

    def test_any_number_of_scenes_can_be_asked_for(self):
        for count in (1, 5, 8):
            self.assertEqual(len(story.write(CUES, 110, 'calm', 'man', '', 'ta', count=count)['scenes']), count)
        self.assertEqual(len(story.write(CUES[:2], 110, 'calm', 'man', '', 'ta', count=9)['scenes']), 2)
        self.assertEqual([story.how_many(seconds, 40) for seconds in (30, 160, 240, 600)], [3, 6, 8, 8])


class Settling(unittest.TestCase):
    def found(self, starts, sure):
        return {'shift': 0, 'lines': [{'start': start, 'end': start + 2, 'sure': yes} for start, yes in zip(starts, sure)]}

    def test_sure_lines_go_where_they_were_heard_and_the_rest_stay_between_them(self):
        rough = [{'text': str(n), 'start': start, 'end': start + 3} for n, start in enumerate((1, 9, 9.5, 20))]
        lines = service.settled(rough, self.found((2, 50, 60, 8), (True, False, False, True)), 30)
        self.assertEqual([line['review'] for line in lines], [False, True, True, False])
        starts = [line['start'] for line in lines]
        self.assertEqual((starts[0], starts[3]), (2, 8))
        self.assertEqual(starts, sorted(starts))
        for line, after in zip(lines, lines[1:]):
            self.assertLessEqual(line['end'], after['start'])
            self.assertGreater(line['end'], line['start'])

    def test_the_words_of_sure_lines_keep_the_times_they_were_heard(self):
        from app.api.song_video_routes import Cue, in_order
        rough, found = [{'text': 'ஒன்று இரண்டு', 'start': n * 5, 'end': n * 5 + 3} for n in range(3)], self.found((0, 5, 10), (True, False, True))
        for line, words in zip(found['lines'], ([0.0, 1.3], [0.0, 1.1], [0.0])):
            line['words'] = words
        lines = service.settled(rough, found, 30)
        self.assertEqual([line.get('words') for line in lines], [[0.0, 1.3], None, None], 'not for a line that is unsure, nor when the words do not match')
        self.assertEqual(in_order([Cue(**line) for line in lines]), lines, 'they reach the builder through the page')


def written() -> None:
    """A job is done in memory a moment before that is written to the database: a test's folder goes after the write."""
    deadline = time.monotonic() + 10
    while any(render_queue_service._running.values()) and time.monotonic() < deadline:
        time.sleep(0.01)


class Jobs(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        for name, value in {'data_dir': Path(self.folder.name)}.items():
            was = getattr(settings, name)
            setattr(settings, name, value)
            self.addCleanup(setattr, settings, name, was)
        self.addCleanup(written)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        (settings.data_dir / 'video_audio').mkdir(parents=True, exist_ok=True)
        (settings.data_dir / 'video_audio' / ASSET).write_bytes(b'song')
        self.asked, self.lock = [], threading.Lock()

    def key(self):
        save_settings('test-only', 'http://127.0.0.1:9/v1', 'pretend')

    def photo(self, name='mine.png'):
        path = settings.data_dir / 'media' / f'{len(list((settings.data_dir / "media").glob("*")))}{name}'
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=96x64', '-frames:v', '1', '-y', str(path)], check=True)
        return index_media(path, name)['id']

    def drawing(self, fail=()):
        """The provider: every request is written down as (prompt, whether a picture was shown to it)."""
        art = Path(get_media(self.photo())['absolute_path']).read_bytes()

        def answer(prompt, shown):
            with self.lock:
                n = len(self.asked)
                self.asked.append((prompt, shown))
            if n in fail:
                raise ValueError('The provider limit was reached.')
            return art

        async def with_shown(config, prompt, size, quality, references, should_cancel):
            return answer(prompt, len(references))

        async def alone(config, prompt, *rest):
            return answer(prompt, 0)
        return patch.object(service, 'request_image_with_references', with_shown), patch.object(pictures, 'request_image', alone)

    def done(self, job, state='done'):
        for _ in range(400):
            now = self.client.get(f'/api/jobs/{job}/status').json()
            if now.get('done') or now.get('status') in ('done', 'failed', 'cancelled'):
                self.assertEqual(now['status'], state, now)
                return now
            time.sleep(0.02)
        self.fail('The job did not end.')

    def body(self, media, **more):
        plan = self.client.post('/api/song-video/plan', json={'cues': CUES, 'seconds': 110, 'feel': 'calm', 'who': 'man'}).json()
        scenes = [{'start': scene['start'], 'visual': scene['visual'], 'media_id': media[n] if n < len(media) else None} for n, scene in enumerate(plan['scenes'])]
        return {'name': 'நிலவே', 'asset_id': ASSET, 'seconds': 110, 'cues': CUES, 'scenes': scenes, **more}

    def draw(self, pictures_to_make, state='done', media=(), **more):
        body = self.body(list(media), pictures_to_make=pictures_to_make, bible='A man in a blue shirt.', **more)
        answer = self.client.post('/api/song-video/pictures', json=body)
        self.assertEqual(answer.status_code, 200, answer.text)
        return self.done(answer.json()['job_id'], state), answer.json()['job_id']

    def make(self, body, state='done', **mocks):
        built = {}

        def build(api, *helpers, **params):
            built.update(params)
            return {'project_id': 7, 'living': None}
        with patch('kanaa_mcp.lyric_builder.build_lyric_video', build):
            answer = self.client.post('/api/song-video/make', json=body)
            self.assertEqual(answer.status_code, 200, answer.text)
            return self.done(answer.json()['job_id'], state), built, answer.json()['job_id']

    def test_listening_checks_given_times_and_finds_missing_ones(self):
        heard = {'shift': 0, 'voice': True, 'lines': [{'start': 6.0 + 12 * n, 'end': 9.0 + 12 * n, 'sure': n != 3, 'near': [40.0, 43.0]} for n in range(8)]}
        with patch.object(service.lyric_timing_service, 'find_lines', return_value=heard) as find, patch.object(service, 'sync_lyrics') as sync:
            job = self.client.post('/api/song-video/listen', json={'asset_id': ASSET, 'seconds': 110, 'cues': CUES}).json()['job_id']
            answer = self.done(job)['heard']
            sync.assert_not_called()
            self.assertFalse(find.call_args.args[-1])
            self.assertEqual((answer['language'], answer['unsure'], answer['cues'][0]['start'], answer['cues'][3]['start']), ('ta', 1, 6.0, 41.0))
            sync.return_value = ([{**cue, 'review': True} for cue in CUES], 0.5)
            with patch.object(service.lyric_timing_service, 'voice_of', return_value=(Path('voice'), True)):
                job = self.client.post('/api/song-video/listen', json={'asset_id': ASSET, 'seconds': 110, 'lines': TAMIL}).json()['job_id']
                answer = self.done(job)['heard']
            self.assertTrue(find.call_args.args[-1])
            self.assertEqual((answer['coverage'], answer['cues'][3]['start'], answer['cues'][3]['review']), (0.5, 40.0, True))
        self.assertEqual(self.client.post('/api/song-video/listen', json={'asset_id': ASSET, 'seconds': 110, 'lines': ['  ']}).status_code, 400)

    def test_own_photos_cost_nothing_and_reach_the_builder(self):
        self.key()
        media = [self.photo() for _ in range(4)]
        first, second = self.drawing()
        with first, second:
            self.assertEqual(self.client.post('/api/song-video/pictures', json={**self.body(media), 'pictures_to_make': 1}).status_code, 400)
            now, built, _ = self.make(self.body(media, build={'look': 'calm', 'song_by': 'Kavin', 'project_id': 3}))
        self.assertEqual((now['project_id'], self.asked), (7, []))
        self.assertEqual([scene['media_id'] for scene in built['scenes']], media)
        self.assertEqual((built['look'], built['song_by'], built['house_style'], built['canvas']), ('calm', 'Kavin', True, 'landscape'))
        self.assertNotIn('project_id', built)  # It is always a new project.

    def test_only_as_many_pictures_as_agreed_and_never_without_a_key(self):
        body = self.body([])
        ask = lambda **more: self.client.post('/api/song-video/pictures', json={**body, **more}).status_code
        self.assertEqual(ask(pictures_to_make=4), 400)
        self.key()
        self.assertEqual((ask(pictures_to_make=3), ask(), ask(pictures_to_make=0)), (400, 422, 422))
        self.assertEqual(self.client.post('/api/song-video/make', json=body).status_code, 400, 'the video is built of pictures that are here')

    def test_the_first_picture_shows_the_others_who_everyone_is(self):
        self.key()
        first, second = self.drawing()
        with first, second:
            now, _ = self.draw(4)
        self.assertEqual([shown for _, shown in self.asked], [0, 1, 1, 1])
        self.assertEqual((len(set(now['shown'])), now['pictures']), (4, {str(n): media for n, media in enumerate(now['shown'])}))
        self.assertEqual(get_media(now['shown'][0])['folder'], service.song_folder('நிலவே'))
        self.assertFalse(any('\u0b80' <= letter <= '\u0bff' for prompt, _ in self.asked for letter in prompt))

    def test_a_provider_that_takes_no_pictures_draws_without_them(self):
        self.key()
        first, second = self.drawing()

        async def refuse(*rest):
            raise service.NoReferences('Try without references.')
        with first, second, patch.object(service, 'request_image_with_references', refuse):
            self.draw(4)
        self.assertEqual([shown for _, shown in self.asked], [0, 0, 0, 0])

    def test_running_it_again_pays_only_for_what_is_missing(self):
        self.key()
        first, second = self.drawing(fail=(2,))
        with first, second:
            now, job = self.draw(4, 'failed')
            self.assertIn('limit', now['error'])
            kept, before = len(now['pictures']), len(self.asked)
            self.assertGreaterEqual(kept, 2)
            self.assertEqual(self.client.post(f'/api/jobs/{job}/retry').status_code, 200)
            time.sleep(0.1)
            self.assertEqual(len(set(self.done(job)['shown'])), 4)
            self.assertEqual(len(self.asked) - before, 4 - kept)
            self.assertTrue(all(shown == 1 for _, shown in self.asked[before:]))

    def test_a_picture_turned_down_is_made_again_alone_like_the_others(self):
        self.key()
        first, second = self.drawing()
        with first, second:
            shown = self.draw(4)[0]['shown']
            before = len(self.asked)
            body = {**self.body([]), 'bible': '', 'pictures_to_make': 1}
            for n, scene in enumerate(body['scenes']):
                scene.update({'visual': 'he walks home at dusk'} if n == 1 else {'media_id': shown[n], 'drawn': True})
            now = self.done(self.client.post('/api/song-video/pictures', json=body).json()['job_id'])
        self.assertEqual([now['shown'][n] == shown[n] for n in range(4)], [True, False, True, True])
        self.assertEqual([seen for _, seen in self.asked[before:]], [1], 'one more is paid for, and it is shown who everyone is')
        self.assertIn('he walks home at dusk', self.asked[-1][0])

    def test_the_words_go_to_the_ai_only_when_asked(self):
        from app.services import lyric_director_service as director
        body = {'cues': CUES, 'seconds': 110, 'feel': 'calm', 'who': 'woman'}
        with patch.object(director, 'direct', side_effect=ValueError('No text model is set.')) as direct:
            self.assertEqual(self.client.post('/api/song-video/plan', json=body).json()['by'], 'kanaa')
            direct.assert_not_called()
            plan = self.client.post('/api/song-video/plan', json={**body, 'use_ai': True}).json()
            self.assertEqual((plan['by'], plan['note'], len(plan['scenes'])), ('kanaa', 'No text model is set.', 4))
        self.assertEqual(plan['scenes'][0]['start'], 0)


if __name__ == '__main__':
    unittest.main()
