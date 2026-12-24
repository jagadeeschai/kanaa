"""Movie title sequence: every name can be read, the camera only ever goes on, and it comes out exactly into the scene."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from app.services import title_sequence_service as titles
from app.services.timeline_schema import Timeline

ROLES = [{'label': 'பாடல் வரிகள்', 'name': 'கவின்'}, {'label': 'Music', 'name': 'Suno'}, {'label': '', 'name': 'Kavin Tamil'}]
TITLE = 'வா வா வெண்ணிலவே'
CLIP = {'id': 'a', 'media_id': 1, 'start': 0, 'in': 0, 'out': 12, 'speed': 1}
TIMELINE = {'version': 2, 'format': {'width': 640, 'height': 360, 'fps': 30}, 'layers': [
    {'id': 'main', 'kind': 'video', 'magnetic': True, 'items': [CLIP]},
    {'id': 'words', 'kind': 'text', 'items': [{'id': 't', 'start': 0, 'length': 3, 'text': 'x'}]}]}


class Plan(unittest.TestCase):
    def test_the_camera_never_turns_back_and_each_name_is_near_long_enough_to_read(self):
        for size in ((1920, 1080), (1080, 1920), (1080, 1080)):
            for seconds in (5.0, 7.5, 10.0, 16.0):
                plan = titles.plan(TITLE, ROLES * 2, seconds, 30, *size)
                z = np.array([frame['cameras'][len(frame['cameras']) // 2][2] for frame in plan['frames']])
                self.assertEqual(len(z), round(seconds * 30))
                self.assertTrue((np.diff(z) > -1e-4).all(), (size, seconds))
                self.assertEqual(len(plan['cards']), titles.fits(6, seconds) + 1)
                for card in plan['cards']:
                    ahead = card['at'][2] - z
                    self.assertGreater(((ahead > 1.6) & (ahead < 3.0)).sum() / 30, 0.95, (size, seconds, card['lines']))

    def test_a_name_is_on_the_frame_while_it_is_read(self):
        for width, height in ((1920, 1080), (1080, 1920)):
            plan = titles.plan(TITLE, [*ROLES[:2], {'label': 'Produced by', 'name': 'Kavin Tamil Originals'}], 10, 30, width, height)
            for card in plan['cards']:
                for frame in plan['frames']:
                    x, y, z, _ = frame['cameras'][0]
                    ahead = card['at'][2] - z
                    if titles.CLOSE - 0.1 < ahead < titles.AWAY:
                        half = min(card['wide'], 0.28 * max(len(line['text']) for line in card['lines'])) / 2
                        self.assertLess((abs(card['at'][0] - x) + half) / (ahead / 2 * width / height), 0.98, card['lines'])
                        self.assertLess((abs(card['at'][1] - y) + 0.25) / (ahead / 2), 1.0)

    def test_it_ends_as_the_plain_scene(self):
        last = titles.plan(TITLE, ROLES, 9, 30, 1920, 1080)['frames'][-1]
        self.assertEqual(last['scene'], titles.out_frames(30) - 1)
        self.assertEqual([last['dark'], last['soft'], last['near'], last['light'], last['lens'], last['fade']], [0, 0, 1, 0, 0, 1])
        self.assertLess(last['burst'], 0.02)

    def test_a_long_name_stands_in_two_lines_and_a_short_one_in_one(self):
        self.assertEqual(titles.rows(TITLE), ['வா வா', 'வெண்ணிலவே'])
        self.assertEqual(titles.rows('கண்ணே'), ['கண்ணே'])
        self.assertEqual(titles.rows('The Moon Of June'), ['The Moon', 'Of June'])

    def test_what_cannot_be_made_is_refused(self):
        for given in (('  ', 8, 'gold'), (TITLE, 4, 'gold'), (TITLE, 21, 'gold'), (TITLE, 8, 'blue')):
            with self.assertRaises(ValueError):
                titles.plan(given[0], ROLES, given[1], 30, 1920, 1080, given[2])

    def test_other_words_or_another_scene_have_a_video_of_their_own(self):
        name = lambda title=TITLE, style='gold', timeline=TIMELINE, at=8: titles.target_path(title, ROLES, 8, 30, 640, 360, style, titles.scene_key(timeline, at)).name  # noqa: E731
        other = {**TIMELINE, 'layers': [{**TIMELINE['layers'][0], 'items': [{**CLIP, 'media_id': 2}]}]}
        self.assertEqual(name(), name(timeline={**TIMELINE, 'layers': TIMELINE['layers'][:1]}), 'the words over it are not in it')
        self.assertEqual(len({name(), name('வேறு'), name(style='moon'), name(timeline=other)}), 4)

    def test_the_link_is_kept_on_the_clip(self):
        link = {'title': TITLE, 'roles': ROLES, 'style': 'ember'}
        kept = Timeline.model_validate({**TIMELINE, 'layers': [{**TIMELINE['layers'][0], 'items': [{**CLIP, 'title_sequence': link}]}]})
        self.assertEqual(kept.model_dump(by_alias=True)['layers'][0]['items'][0]['title_sequence'], link)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('swiftc'), 'needs FFmpeg and Swift')
class Drawn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import cv2
        cls.folder = tempfile.TemporaryDirectory()
        cls.at = Path(cls.folder.name)
        y, x = np.mgrid[0:360, 0:640]
        cls.scene = np.dstack([x * 0.25 + 40, y * 0.4 + 30, 200 - x * 0.2]).astype(np.uint8)
        cv2.rectangle(cls.scene, (400, 90), (470, 300), (30, 60, 220), -1)
        cv2.imwrite(str(cls.at / 'scene.png'), cls.scene)
        cv2.imwrite(str(cls.at / 'before.png'), cls.scene // 2)  # The scene moves on: only its last frame is the last.
        cls.made = titles.make(cls.at / 'titles.mp4', [cls.at / 'before.png'] * 26 + [cls.at / 'scene.png'], TITLE, ROLES[:1], 6, 30, 640, 360)
        raw = subprocess.run([shutil.which('ffmpeg'), '-v', 'error', '-i', str(cls.made), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, check=True).stdout
        cls.frames = np.frombuffer(raw, np.uint8).reshape(-1, 360, 640, 3).astype(float)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_every_frame_is_there_and_the_last_is_the_scene_itself(self):
        self.assertEqual(len(self.frames), 180)
        self.assertLess(np.abs(self.frames[-1] - self.scene).mean(), 2.5)

    def test_it_opens_dark_and_the_names_and_title_are_seen(self):
        self.assertLess(self.frames[0].mean(), 12)
        # The brightest letters stand well out of the air behind them: the name on the left, then the title in the middle.
        name, title = self.frames[50].max(axis=2), self.frames[140].max(axis=2)
        self.assertGreater(np.percentile(name[90:290, 40:330], 99.5), 190)
        self.assertGreater(np.percentile(title[110:250, 120:520], 99), 190)
        self.assertLess(np.median(title), 110)

    def test_stopping_leaves_nothing(self):
        from app.services.job_service import JobCancelled
        with self.assertRaises(JobCancelled):
            titles.make(self.at / 'stopped.mp4', [self.at / 'scene.png'], TITLE, [], 5, 30, 640, 360, should_cancel=lambda: True)
        self.assertEqual([path.name for path in self.at.glob('stopped*')], [])


class Route(unittest.TestCase):
    def setUp(self):
        from app.main import app
        self.client = TestClient(app)

    def test_what_is_missing_is_said_plainly(self):
        whole = {'timeline': TIMELINE, 'title': TITLE, 'roles': ROLES, 'start': 0, 'length': 8}
        for wrong in ({'title': ' '}, {'length': 3}, {'length': 30}, {'style': 'blue'}, {'timeline': {}}, {'start': -1}):
            self.assertEqual(self.client.post('/api/title-sequence', json={**whole, **wrong}).status_code, 400, wrong)

    def test_a_good_one_becomes_a_job(self):
        with patch('app.services.render_queue_service.enqueue_render', return_value='job-1'), patch('app.api.timeline_routes.enqueue_render', return_value='job-1') as asked:
            made = self.client.post('/api/title-sequence', json={'timeline': TIMELINE, 'title': TITLE, 'roles': ROLES, 'start': 0, 'length': 8})
        self.assertEqual((made.status_code, made.json()), (200, {'status': 'preparing', 'job_id': 'job-1'}))
        self.assertEqual(asked.call_args.args[0], 'title_sequence')


@unittest.skipUnless(shutil.which('node'), 'needs Node.js')
class Agents(unittest.TestCase):
    def test_the_page_and_the_maker_count_the_names_alike(self):
        from kanaa_mcp import film_credits
        for first in (6.2, 8.0, 9.6, 11.3, 14.0, 22.0):
            timeline = {**TIMELINE, 'layers': [{**TIMELINE['layers'][0], 'items': [{**CLIP, 'out': 60}]}, {'id': 'lyric-titles', 'kind': 'text', 'items': [{'id': 'lyric-line-1', 'start': first, 'length': 3, 'text': 'x'}]}]}
            plan = film_credits.place(timeline, {'title': TITLE, 'roles': ROLES * 3, 'rights': ''}, kind='plan-sequence', style='gold')['plan']
            self.assertEqual(titles.fits(9, plan['length']), len(plan['roles']), first)

    def test_it_is_made_and_laid_over_the_opening(self):
        from kanaa_mcp import film_credits

        class Kanaa:
            def post(self, path, body):
                self.asked = (path, body)
                return {'status': 'ready', 'media_id': 77}
        api = Kanaa()
        timeline = {**TIMELINE, 'layers': [{**TIMELINE['layers'][0], 'items': [{**CLIP, 'out': 60}]}]}
        after, plan = film_credits.sequence(api, timeline, TITLE, ROLES, 'moon')
        self.assertEqual((api.asked[0], api.asked[1]['length']), ('/title-sequence', plan['length']))
        laid = next(layer for layer in after['layers'] if layer['id'] == 'credits-sequence')['items'][0]
        self.assertEqual((laid['media_id'], laid['title_sequence']['style']), (77, 'moon'))
        with self.assertRaises(ValueError):
            film_credits.sequence(api, {**timeline, 'layers': [{**timeline['layers'][0], 'items': [{**CLIP, 'out': 4}]}]}, TITLE, ROLES)


if __name__ == '__main__':
    unittest.main()
