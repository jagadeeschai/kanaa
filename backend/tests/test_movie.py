"""Clips to movie: which moments are chosen, in what order and how long, and its routes. The clips are notes written by
hand, so what is good and what isn't is known; one test looks at real small clips with the Mac's own helper."""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.services import movie_plan as plans

FRONTEND = Path(__file__).resolve().parents[2] / 'frontend'
FACE = [0.4, 0.3, 0.15, 0.25, 0.6, 0.0]


def pressed(seed: int, like: np.ndarray | None = None, much: float = 0.0) -> str:
    row = np.random.default_rng(seed).normal(size=64)
    row = row / np.linalg.norm(row)
    if like is not None:
        row = much * like + (1 - much) * row
    return base64.b64encode(np.clip(np.round(row / np.abs(row).max() * 127), -127, 127).astype(np.int8).tobytes()).decode()


def notes(seconds=8.0, *, light=120.0, shake=0.0, beauty=0.3, faces=(), people=(), look=1, who=(), heard=(), loud=-22.0, stir=0.02):
    steps = [round(n / 10, 2) for n in range(int(seconds * 10))]
    jolts = [shake * (1 if n % 2 else -1) for n in range(len(steps))]
    looks = [{'t': round(n * 0.4, 2), 'beauty': beauty, 'plain': False, 'faces': [list(face) for face in faces], 'who': [list(each) for each in who], 'people': [list(each) for each in people], 'print': pressed(look)} for n in range(max(1, int(seconds / 0.4)))]
    return {'seconds': seconds, 'steps': steps, 'across': jolts, 'down': [0.0] * len(steps), 'stir': [stir] * len(steps), 'light': [light] * len(steps), 'sharp': [90.0] * len(steps),
            'looks': looks, 'heard': list(heard), 'loud': [loud] * len(steps)}


def clip(media: int, at: float | None = None, *, kind='video', fps=30.0, size=(1920, 1080), **said) -> plans.Clip:
    return plans.Clip(media, kind, notes(look=media, **said) if kind == 'video' else {**notes(look=media, **said), 'seconds': 0.0, 'steps': [0.0], 'across': [0.0], 'down': [0.0], 'stir': [0.0], 'light': [said.get('light', 120.0)], 'loud': []},
                      width=size[0], height=size[1], fps=fps, at=media * 60.0 if at is None else at)


SONG = {'beats': [round(n * 0.5, 3) for n in range(400)], 'bpm': 120, 'level': [0.2 if n < 160 else 0.9 for n in range(400)], 'seconds': 200.0, 'loud': [-14.0] * 2000}


class Plan(unittest.TestCase):
    def test_a_film_as_long_as_asked_cut_on_the_beat_in_the_order_filmed(self):
        film = plans.plan([clip(n, faces=[FACE] if n % 3 == 0 else ()) for n in range(1, 21)], SONG, feel='lively', seconds=30)
        self.assertAlmostEqual(film['seconds'], 30, delta=2)
        beats = np.array(film['song']['beats'])
        at = 0.0
        for shot in film['shots']:
            self.assertAlmostEqual(shot['start'], at, places=3)
            at = shot['start'] + shot['length']
            self.assertLess(np.abs(beats - at).min(), 0.01)
        middle = [shot['media_id'] for shot in film['shots'][1:-1]]
        self.assertEqual(middle, sorted(middle))

    def test_dark_shaky_and_short_clips_are_left_out_and_said_so(self):
        good = [clip(n) for n in range(1, 9)]
        film = plans.plan([*good, clip(20, light=8), clip(21, shake=0.6), clip(22, seconds=0.5)], SONG, feel='romantic', seconds=20)
        why = {each['media_id']: each['why'] for each in film['left']}
        self.assertEqual((why[20], why[21], why[22]), ('dark', 'shaky', 'short'))

    def test_no_moment_is_shown_twice(self):
        for version in range(4):
            film = plans.plan([clip(1, seconds=30), clip(2, seconds=30), clip(3, seconds=30)], SONG, feel='lively', seconds=30, version=version)
            seen: dict[int, list] = {}
            for shot in film['shots']:
                self.assertFalse(any(shot['in'] < b - 1e-3 and a < shot['out'] - 1e-3 for a, b in seen.get(shot['media_id'], [])), film['shots'])
                seen.setdefault(shot['media_id'], []).append((shot['in'], shot['out']))

    def test_it_opens_on_a_view_and_ends_on_the_people(self):
        clips = [clip(1, faces=[FACE]), clip(2, beauty=0.6), *[clip(n) for n in range(3, 10)], clip(10, faces=[FACE]), clip(11)]
        film = plans.plan(clips, SONG, feel='grand', seconds=30)
        self.assertEqual((film['shots'][0]['media_id'], film['shots'][-1]['media_id']), (2, 10))
        self.assertGreaterEqual(film['shots'][0]['length'], 4.5)  # Long enough for the title to be made and read.
        self.assertLess(plans.plan(clips, SONG, feel='grand', seconds=30, titled=False)['shots'][0]['length'], 4.5)

    def test_what_the_person_wants_is_in_and_what_they_turned_down_is_not(self):
        clips = [*[clip(n) for n in range(1, 13)], clip(30, beauty=-0.4)]
        self.assertNotIn(30, [shot['media_id'] for shot in plans.plan(clips, SONG, feel='romantic', seconds=20)['shots']])
        film = plans.plan(clips, SONG, feel='romantic', seconds=20, must={30}, without={5, 6})
        shown = [shot['media_id'] for shot in film['shots']]
        self.assertIn(30, shown)
        self.assertFalse({5, 6} & set(shown))
        self.assertEqual({each['media_id']: each['why'] for each in film['left']}[5], 'asked')

    def test_somebody_speaking_to_the_camera_is_heard_and_a_lone_second_of_laughter_is_not_believed(self):
        speech = [{'t': round(2 + n * 0.5, 2), 'is': {'speech': 0.95}} for n in range(5)]
        lone = [{'t': 3.0, 'is': {'laughter': 0.9}}]
        clips = [*[clip(n) for n in range(1, 8)], clip(8, faces=[FACE], heard=speech), clip(9, heard=lone), clip(10, faces=[[0.4, 0.3, 0.15, 0.25, 0.95, 0.0]], beauty=0.6)]
        film = plans.plan(clips, SONG, feel='calm', seconds=40)
        heard = {shot['media_id']: (shot['heard'], shot['in'], shot['out']) for shot in film['shots'] if shot['sound']}
        self.assertEqual(list(heard), [8])
        self.assertEqual(heard[8][0], 'talk')
        self.assertLess(heard[8][1], 2.6)
        self.assertFalse(any(shot['sound'] for shot in plans.plan(clips, SONG, feel='calm', seconds=40, voices=False)['shots']))

    def test_only_a_clip_with_the_frames_for_it_plays_at_half_speed(self):
        people = [clip(n, fps=60.0 if n % 2 else 30.0, people=[[0.2, 0.2, 0.2, 0.7], [0.6, 0.2, 0.2, 0.7]], stir=0.09) for n in range(1, 13)]
        slow = {shot['media_id'] for shot in plans.plan(people, SONG, feel='romantic', seconds=40)['shots'] if shot['speed'] < 1}
        self.assertTrue(slow)
        self.assertTrue(all(media % 2 for media in slow))

    def test_the_same_clips_give_the_same_film_and_another_version_another(self):
        clips = [clip(n) for n in range(1, 25)]
        made = [json.dumps(plans.plan(clips, SONG, feel='grand', seconds=30, version=version)) for version in (0, 0, 1)]
        self.assertEqual(made[0], made[1])
        self.assertNotEqual(made[0], made[2])

    def test_too_few_clips_make_a_shorter_film_and_photos_stay_still(self):
        film = plans.plan([clip(1, kind='image'), clip(2, kind='image'), clip(3, seconds=5)], None, feel='calm', seconds=60)
        self.assertLess(film['seconds'], 30)
        for shot in film['shots']:
            if shot['kind'] == 'image':
                self.assertEqual((shot['in'], shot['speed']), (0.0, 1.0))
                self.assertAlmostEqual(shot['out'], shot['length'])

    def test_nothing_usable_is_said_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, 'too dark, too shaky or too short'):
            plans.plan([clip(1, light=3), clip(2, light=4)], SONG, feel='calm', seconds=30)

    def test_the_order_comes_from_the_dates_and_else_from_the_names(self):
        files = [{'name': 'IMG_10.MOV', 'at': 50.0}, {'name': 'IMG_9.MOV', 'at': 20.0}, {'name': 'IMG_11.MOV', 'at': None}, {'name': 'IMG_12.MOV', 'at': 60.0}]
        self.assertEqual([each['name'] for each in plans.in_order(files)], ['IMG_9.MOV', 'IMG_10.MOV', 'IMG_11.MOV', 'IMG_12.MOV'])


class Framing(unittest.TestCase):
    """What a frame narrower than the picture shows."""

    def shown(self, faces, shape=9 / 16):
        across = shape * 1080 / 1920
        pan = clip(1, faces=faces).pan(1.0, 4.0, shape)
        return None if pan is None else [(middle - across / 2, middle + across / 2) for middle in pan]

    def test_a_wide_frame_needs_none(self):
        self.assertIsNone(self.shown([FACE], 16 / 9))

    def test_of_two_people_far_apart_one_is_whole_rather_than_both_halved(self):
        left, right = [0.12, 0.3, 0.1, 0.18, 0.6, 0.0], [0.72, 0.3, 0.13, 0.22, 0.6, 0.0]
        (a, b), _ = self.shown([left, right])
        whole = [a <= x and x + w <= b for x, _, w, *_ in (left, right)]
        self.assertEqual(whole, [False, True])  # The nearer one.

    def test_two_close_together_are_both_in(self):
        pair = [[0.55, 0.3, 0.08, 0.14, 0.6, 0.0], [0.68, 0.3, 0.08, 0.14, 0.6, 0.0]]
        for a, b in self.shown(pair):
            self.assertTrue(all(a <= x and x + w <= b for x, _, w, *_ in pair))

    def test_it_goes_along_with_somebody_who_walks(self):
        walker = clip(1, faces=[FACE])
        for n, look in enumerate(walker.notes['looks']):
            look['faces'] = [[0.2 + 0.025 * n, 0.3, 0.08, 0.14, 0.6, 0.0]]
        first, last = walker.pan(0.4, 7.4, 9 / 16)
        self.assertGreater(last - first, 0.15)


class Service(unittest.TestCase):
    """The routes, over clips whose notes are already there."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self.folder.name)
        env = patch.dict(os.environ, {'WIDEANGLE_MOTION_DATA_DIR': str(root)}); env.start(); self.addCleanup(env.stop); self.addCleanup(self.folder.cleanup)
        from app.core.config import settings
        for name, value in {'data_dir': root}.items():
            change = patch.object(settings, name, value); change.start(); self.addCleanup(change.stop)
        from app.services import clip_eye, movie_service
        self.service, self.eye, self.rows = movie_service, clip_eye, {}
        for media in range(1, 7):
            path = root / f'IMG_{media}.mov'
            path.write_bytes(bytes([media]) * 4000)
            self.rows[media] = {'id': media, 'filename': path.name, 'absolute_path': str(path), 'media_type': 'video', 'duration': 8.0}
            for file, value in ((clip_eye.notes_file(path), notes(look=media)), (clip_eye.notes_of(path) / 'filmed-1.json', {'at': 7000.0 - media, 'width': 1920, 'height': 1080, 'fps': 30.0, 'seconds': 8.0})):
                file.parent.mkdir(parents=True, exist_ok=True); file.write_text(json.dumps(value))
        for target in ('app.services.movie_service.get_media', 'app.api.movie_routes.get_media'):
            change = patch(target, self.rows.__getitem__); change.start(); self.addCleanup(change.stop)
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.api.movie_routes import router
        app = FastAPI(); app.include_router(router, prefix='/api')
        self.client = TestClient(app)

    def test_a_plan_from_the_notes_in_the_order_filmed(self):
        film = self.client.post('/api/movie/plan', json={'media_ids': [1, 2, 3, 4, 5, 6], 'feel': 'calm', 'seconds': 20}).json()
        middle = [shot['media_id'] for shot in film['shots'][1:-1]]
        self.assertEqual(middle, sorted(middle, reverse=True))  # Filmed in the opposite order of their numbers.
        self.assertEqual(film['filmed'], 6994.0)
        self.assertIsNone(film['song'])

    def test_a_clip_that_was_never_looked_at_is_left_out_and_none_at_all_is_refused(self):
        self.eye.notes_file(Path(self.rows[2]['absolute_path'])).unlink()
        film = self.client.post('/api/movie/plan', json={'media_ids': [1, 2, 3], 'seconds': 15}).json()
        self.assertEqual([each['why'] for each in film['left'] if each['media_id'] == 2], ['unread'])
        answer = self.client.post('/api/movie/plan', json={'media_ids': [2], 'seconds': 15})
        self.assertEqual(answer.status_code, 400)

    def test_looking_goes_on_past_a_broken_file_and_stops_when_asked(self):
        from app.services.job_service import JobCancelled
        def study(path, kind, should_cancel=None):
            if path.name == 'IMG_3.mov':
                raise ValueError('This clip could not be read.')
            return {}
        told = []
        with patch.object(self.eye, 'study', study):
            found = self.service.look([1, 2, 3, 4], lambda **values: told.append(values['progress']), lambda: False)
            self.assertEqual((sorted(found['seen']), found['unread']), ([1, 2, 4], {3: 'This clip could not be read.'}))
            self.assertEqual(told, [25, 50, 75, 99])
            with self.assertRaises(JobCancelled):
                self.service.look([1, 2], lambda **values: None, lambda: True)

    def test_the_notes_outlive_the_clips_own_folder(self):
        """Making a clip's preview copy again empties its folder; pruning takes whole folders."""
        from app.services import asset_service
        path = Path(self.rows[1]['absolute_path'])
        self.assertNotIn(asset_service.folder_for(asset_service.content_key(path)), self.eye.notes_file(path).parents)
        asset_service.prune_cache(limit=0)
        self.assertTrue(self.eye.notes_file(path).is_file())

    def test_a_clip_that_is_gone_and_too_many_are_refused(self):
        with patch('app.api.movie_routes.get_media', side_effect=LookupError):
            self.assertEqual(self.client.post('/api/movie/plan', json={'media_ids': [99]}).status_code, 400)
        self.assertEqual(self.client.post('/api/movie/look', json={'media_ids': list(range(1, 90))}).status_code, 422)

    def test_looking_may_be_over_before_its_number_is_given_back(self):
        told = []
        def at_once(kind, label, target, reserve=None, **initial):
            if reserve:
                reserve('n1')
            told.append(target(lambda: False))
            return 'n1'
        with patch('app.api.movie_routes.enqueue_render', at_once), patch('app.api.movie_routes.update_job', lambda job, **values: told.append((job, values['progress']))):
            self.assertEqual(self.client.post('/api/movie/look', json={'media_ids': [1, 2]}).json(), {'job_id': 'n1'})
        self.assertEqual(told[:2], [('n1', 50), ('n1', 99)])
        self.assertEqual(sorted(told[2]['seen']), [1, 2])

    def test_looking_has_the_lane_somebody_waits_for(self):
        from app.services.render_queue_service import lane_of
        self.assertEqual(lane_of('movie_look'), 'ask')


class Film(unittest.TestCase):
    """The timeline the page builds from a plan, held to the schema the export reads."""

    def test_the_built_film_is_a_timeline_kanaa_takes(self):
        from app.services.gpu_render import unsupported
        from app.services.media_probe import MediaFacts
        from app.services.timeline_schema import Timeline
        facts = MediaFacts(path=Path('x.mov'), media_type='video', duration=8, width=1920, height=1080, fps=30, has_audio=True)
        plan = plans.plan([*[clip(n, faces=[FACE] if n % 4 == 0 else (), light=70 if n == 5 else 120) for n in range(1, 16)], clip(16, kind='image')], SONG, feel='grand', seconds=60, shape=9 / 16)
        sources = [{'media_id': n, 'media_type': 'image' if n == 16 else 'video', 'duration': 8, 'width': 1920, 'height': 1080} for n in range(1, 17)]
        for feel in ('calm', 'romantic', 'grand', 'lively'):
            said = json.dumps({'plan': plan, 'feel': feel, 'format': {'width': 1080, 'height': 1920, 'fps': 30}, 'title': 'எங்கள் நாள்', 'subtitle': '15 August 2026', 'sources': sources,
                               'song': {'asset_id': 'a' * 32, 'name': 'Song', 'seconds': 200.0}, 'movie': {'media_ids': list(range(1, 17)), 'seconds': 60, 'version': 0, 'voices': True, 'must': [], 'without': [], 'song': None, 'title': '', 'dated': True}})
            made = subprocess.run(['node', 'scripts/movie-timeline.mjs'], cwd=FRONTEND, input=said, capture_output=True, text=True)
            self.assertEqual(made.returncode, 0, made.stderr[-800:])
            timeline = Timeline.model_validate(json.loads(made.stdout))
            self.assertEqual(len(timeline.layers[0].items), len(plan['shots']))
            self.assertAlmostEqual(timeline.duration, plan['seconds'], delta=0.05)
            self.assertFalse(unsupported(timeline, lambda media: facts), feel)


@unittest.skipUnless(sys.platform == 'darwin' and shutil.which('swiftc'), 'Looking through clips needs macOS and its developer tools.')
class RealClips(unittest.TestCase):
    def test_a_steady_bright_clip_a_dark_one_and_a_thrown_about_one_are_told_apart(self):
        from app.services import clip_eye
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            root = Path(folder)
            still = root / 'scene.png'
            from PIL import Image
            rough = np.random.default_rng(4).integers(40, 240, (60, 90, 3), np.uint8)
            Image.fromarray(rough).resize((1800, 1200), Image.BICUBIC).save(still)
            looks = {'steady': "crop=960:540:x='300+20*t':y=300", 'dark': "crop=960:540:x=300:y=300,eq=brightness=-0.75", 'thrown': "crop=960:540:x='400+380*sin(t*23)':y='330+300*sin(t*19)'"}
            made = {}
            for name, moves in looks.items():
                made[name] = root / f'{name}.mp4'
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-loop', '1', '-framerate', '30', '-t', '3', '-i', str(still), '-vf', moves, '-pix_fmt', 'yuv420p', str(made[name])], check=True)
            clips = {name: plans.Clip(n, 'video', clip_eye.look(path, 'video'), width=960, height=540, fps=30) for n, (name, path) in enumerate(made.items())}
        self.assertAlmostEqual(clips['steady'].seconds, 3, delta=0.15)
        self.assertGreater(clips['steady'].good.mean(), 0.6)
        self.assertLess(clips['steady'].speed.mean(), 0.06)
        self.assertEqual(clips['dark'].trouble(), 'dark')
        self.assertEqual(clips['thrown'].trouble(), 'shaky')


if __name__ == '__main__':
    unittest.main()
